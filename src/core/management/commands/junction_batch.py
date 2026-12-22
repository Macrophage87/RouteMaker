"""`manage.py junction_batch` - junction ratings through the Claude API (`core.junction_batch`).

    python manage.py junction_batch run      --dir <folder> [--tier 1] [--limit N] [--cap USD]
    python manage.py junction_batch estimate --dir <folder> [--pass first] [--tier 1] [--limit N]
    python manage.py junction_batch submit   --dir <folder> [--pass first] [--tier 1] [--limit N]
    python manage.py junction_batch status   --dir <folder>
    python manage.py junction_batch collect  --dir <folder>
    python manage.py junction_batch export   --dir <folder> [--out <folder>/export]
    python manage.py junction_batch compare  --dir <folder> --pilot junction-pilot-stress-delay.csv
    python manage.py junction_batch take     --dir <folder> --limit N --out <slice> [--tier 3]
                                              [--from-top]
    python manage.py junction_batch import   --dir <folder> --answers <file> [--note TEXT]
    python manage.py junction_batch release  --dir <folder> --slice <slice>

`run` does every pass with one client, start to end (it may run hours): the first pass, the
review and the tie-break, each submitted, waited on and collected, failures asked again, then the
spend; the one client because beta's token file can be exchanged only once a refresh
(`core.junction_batch.Caller`). The other actions are its steps, one at a time.
`estimate` builds the requests and prices them without sending anything (`--count` asks the API
to count the first request of each model, which bills nothing). `submit` refuses past the month
cap. `collect` reads the batches that have ended; run it again until none is running, then
`submit --pass review`, collect, `submit --pass tiebreak`, collect. `export` writes the loader's
files merged with every rating already loaded; loading them is the owner's step
(`load_junction_raters`, dry first). Run by hand, never on a schedule.

`take`, `import` and `release` are for rating in interactive sessions (no API): `take` hands out
junctions from the end of the priority order (`--from-top`: from its top) and the API skips
them; `import` keeps the answers that pass the checks; `release` gives a slice's junctions not
imported back. `status` prints the running total from `ledger.tsv` and the answers, by tier and
by way of rating.
"""

from __future__ import annotations

import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import junction_batch as jb


def _client():
    from core import closure_agent

    if not closure_agent.credentials():
        raise CommandError(
            "no Claude credentials here (closure_agent.credentials): run it on the worker"
        )
    import anthropic

    return anthropic.Anthropic(timeout=600.0, max_retries=2)


def _caller(log) -> jb.Caller:
    """A `Caller` making `_client`s; it watches the identity token file where the worker uses
    workload identity (an API key, an auth token or a profile outranks it in the SDK)."""
    from core import closure_agent

    if not closure_agent.credentials():
        raise CommandError(
            "no Claude credentials here (closure_agent.credentials): run it on the worker"
        )
    token = None
    outrank = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")
    if not any(os.environ.get(n, "").strip() for n in outrank):
        token = os.environ.get("ANTHROPIC_IDENTITY_TOKEN_FILE", "").strip() or None
    return jb.Caller(_client, token_file=token, log=log)


class Command(BaseCommand):
    help = "Junction ratings through Claude Message Batches (estimate, submit, collect, export)."

    def add_arguments(self, parser):
        parser.add_argument(
            "action",
            choices=[
                "run", "estimate", "submit", "status", "collect", "export", "compare",
                "take", "import", "release",
            ],
        )  # fmt: skip
        parser.add_argument("--dir", required=True, help="the work folder")
        parser.add_argument("--pass", dest="pass_", choices=jb.PASSES, default="first")
        parser.add_argument(
            "--tier",
            action="append",
            choices=["1", "2", "3"],
            help="only these tiers of priority.tsv (repeat; default all)",
        )
        parser.add_argument("--limit", type=int, help="at most this many junctions")
        parser.add_argument("--per-request", type=int, default=jb.PER_REQUEST)
        parser.add_argument(
            "--cap",
            type=float,
            default=jb.MONTH_CAP_USD,
            help=f"the month cap in dollars (default {jb.MONTH_CAP_USD:g})",
        )
        parser.add_argument(
            "--count",
            action="store_true",
            help="estimate: count the first request of each model with the API",
        )
        parser.add_argument(
            "--out",
            help="export: the folder to write (default <dir>/export); take: the slice file",
        )
        parser.add_argument(
            "--from-top",
            action="store_true",
            help="take: from the top of the priority order, not its end",
        )
        parser.add_argument("--pilot", help="compare: the pilot's stress-delay CSV")
        parser.add_argument("--answers", help="import: the interactive session's answers")
        parser.add_argument("--slice", help="release: the slice file's name")
        parser.add_argument("--note", default="", help="import: a note for the ledger line")

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        action = options["action"]
        if action == "run":
            return self._run(folder, options)
        if action in ("estimate", "submit"):
            return self._asks(folder, options, send=action == "submit")
        if action == "status":
            return self._status(folder)
        if action in ("take", "import", "release"):
            return self._interactive(folder, action, options)
        if action == "collect":
            done = jb.collect(_caller(self._log), folder)
            self.stdout.write(done.line())
            self._spent()
            return
        if action == "export":
            out = Path(options["out"] or folder / "export")
            counts = jb.export(folder, out)
            self.stdout.write(
                f"Wrote {out}/junctions-stress-delay.csv.gz, junction-nodes.tsv and "
                "items.jsonl.gz: " + ", ".join(f"{n:,} {what}" for what, n in counts.items())
            )
            self.stdout.write(
                "Nothing is loaded. Read `load_junction_raters <csv.gz> <tsv>` (dry) first; "
                "--confirm only once the owner has confirmed this export."
            )
            return
        if not options["pilot"]:
            raise CommandError("compare needs --pilot")
        for move, row in jb.compare(folder, Path(options["pilot"])).items():
            self.stdout.write(
                f"{move}: {row['junctions']} junctions, {row['both rate']} rated by both, "
                f"{row['within half a level']:.1%} within half a level, "
                f"{row['agree it exists']:.1%} agree whether it can be made"
            )

    def _asks(self, folder: Path, options, send: bool) -> None:
        found = jb.state()
        chosen = jb.candidates(
            folder, options["pass_"], found, jb.read_answers(folder),
            options["tier"] or ("1", "2", "3"), options["limit"],
        )  # fmt: skip
        requests = jb.asks(chosen, options["pass_"], options["per_request"])
        total, _ = jb.estimate(requests)
        models = ", ".join(f"{n:,} on {m}" for m, n in total.by_model.items()) or "none"
        self.stdout.write(
            f"{options['pass_']} pass: {total.junctions:,} junctions in {total.requests:,} "
            f"requests ({models}); about {total.input_tokens:,} input and "
            f"{total.output_tokens:,} output tokens, ${total.usd:.2f} at batch prices "
            "(measured on the 5.5 models, 2026-12-19 canary)"
        )
        if options["count"] and requests:
            caller = _caller(self._log)
            for model in total.by_model:
                ask = next(a for a in requests if a.model == model)
                p = ask.params()
                counted = caller.call(
                    lambda c, p=p, model=model: c.messages.count_tokens(
                        model=model, system=p["system"], messages=p["messages"],
                        output_config=p["output_config"],
                    )
                ).input_tokens  # fmt: skip
                self.stdout.write(
                    f"  {model}: one request of {len(ask.items)} counts {counted:,} input tokens"
                )
        if not send:
            self.stdout.write("Estimate only: nothing sent.")
            return
        if not requests:
            self.stdout.write("Nothing to submit.")
            return
        try:
            made = jb.submit(_caller(self._log), folder, requests, options["cap"])
        except jb.OverCap as why:
            raise CommandError(str(why)) from why
        self.stdout.write(f"Submitted {len(made)} batch(es): {', '.join(made)}")
        self._spent(options["cap"])

    def _interactive(self, folder: Path, action: str, options) -> None:
        if action == "take":
            if not options["limit"] or not options["out"]:
                raise CommandError("take needs --limit N and --out <slice>.jsonl.gz")
            out = Path(options["out"])
            if out.exists():
                raise CommandError(f"{out} exists: name a new slice")
            if not out.parent.is_dir():
                raise CommandError(f"{out.parent} is not a folder: make it, or name another")
            try:
                chosen = jb.take(
                    folder,
                    jb.state(),
                    options["limit"],
                    out,
                    options["tier"] or ("1", "2", "3"),
                    from_top=options["from_top"],
                )
            except ValueError as why:
                raise CommandError(str(why)) from why
            where = "top" if options["from_top"] else "end"
            self.stdout.write(
                f"Took {len(chosen):,} junctions into {out} (from the {where} of the priority "
                f"order; recorded in {jb.TAKEN}, so the API skips them). Rate them as "
                "docs/stress/briefs/JUNCTION-INTERACTIVE.md says, then `import --answers`."
            )
        elif action == "import":
            if not options["answers"]:
                raise CommandError("import needs --answers <file>")
            if not Path(options["answers"]).is_file():
                raise CommandError(f"{options['answers']} is not a file")
            try:
                done = jb.import_answers(
                    folder, Path(options["answers"]), jb.state(), options["note"]
                )
            except ValueError as why:
                raise CommandError(str(why)) from why
            self.stdout.write(
                f"Imported {len(done.accepted):,} first answers (model interactive); "
                f"{len(done.rejected):,} refused:"
            )
            for junction, why in done.rejected:
                self.stdout.write(f"  {junction}: {why}")
            left = len(jb.read_taken(folder))
            self.stdout.write(f"{left:,} junctions still taken ({jb.TAKEN}).")
        else:
            if not options["slice"]:
                raise CommandError("release needs --slice <slice file name>")
            n = jb.release(folder, options["slice"])
            self.stdout.write(f"Released {n:,} junctions of {options['slice']} back to the API.")

    def _log(self, line: str) -> None:
        self.stdout.write(f"{jb.timezone.now():%Y-%m-%d %H:%M} UTC  {line}")
        self.stdout.flush()

    def _run(self, folder: Path, options) -> None:
        caller = _caller(self._log)
        self._log(
            f"run: one client for every pass; a look at running batches every "
            f"{jb.POLL_S // 60} min (our default)"
        )
        try:
            total = jb.run(
                caller, folder, options["tier"] or ("1", "2", "3"), options["limit"],
                options["cap"], options["per_request"],
            )  # fmt: skip
        except jb.OverCap as why:
            raise CommandError(str(why)) from why
        self._log(f"run done ({caller.clients} client(s)): {total.line()}")
        self._status(folder, caller, options["cap"])
        self.stdout.write("Next: `junction_batch export` (no API).")

    def _status(
        self, folder: Path, caller: jb.Caller | None = None, cap: float = jb.MONTH_CAP_USD
    ) -> None:
        found = jb.state()
        if (folder / "requests" / "next.json").exists():
            self.stdout.write(
                "WARNING: requests/next.json is left from a submit that stopped mid-way: a batch "
                "may be billed but untracked. Check the Console's batches before submitting."
            )
        answers = jb.read_answers(folder)
        for pass_ in jb.PASSES:
            n = sum(1 for a in answers.values() if pass_ in a)
            self.stdout.write(f"{pass_}: {n:,} junctions answered")
        self._totals(folder, found)
        spent = sum(1 for n in found["tries"].values() if n >= jb.TRIES)
        self.stdout.write(f"{spent:,} junction passes tried {jb.TRIES} times (not asked again)")
        out = [b for b in found["batches"].items() if not b[1]["collected"]]
        if out:
            caller = caller or _caller(self._log)
            for batch_id, batch in out:
                got = caller.call(lambda c, b=batch_id: c.messages.batches.retrieve(b))
                self.stdout.write(
                    f"  {batch_id} ({batch['pass']}, {batch['junctions']:,} junctions, about "
                    f"${batch['estimate_usd']:.2f}): {got.processing_status}"
                )
        self._spent(cap)

    def _totals(self, folder: Path, found: dict) -> None:
        jb.ensure_ledger(folder, found)
        got = jb.totals(folder, found)
        self.stdout.write("Running total of first answers, by tier (a quiet group counts once):")
        for tier, n in sorted(got["tiers"].items()):
            self.stdout.write(
                f"  tier {tier}: {n['to rate']:,} to rate; {n['api']:,} by API, "
                f"{n['interactive']:,} interactive; {n['left']:,} left ({n['out']:,} in batches "
                f"out, {n['taken']:,} taken for interactive work; left counts any tried "
                f"{jb.TRIES} times)"
            )
        if got["unlisted"]:
            self.stdout.write(
                f"  and {got['unlisted']:,} answered junctions the list no longer sends"
            )
        ledger = got["ledger"]
        api = ledger.get("api", {"junctions": 0, "usd": 0.0})
        mine = ledger.get(jb.INTERACTIVE, {"junctions": 0, "lines": 0})
        self.stdout.write(
            f"All time ({jb.LEDGER}): ${api['usd']:.2f} through the API for "
            f"{int(api['junctions']):,} answers of every pass; {int(mine['junctions']):,} "
            f"interactive answers in {int(mine['lines']):,} import(s), $0."
        )

    def _spent(self, cap: float = jb.MONTH_CAP_USD) -> None:
        found = jb.state()
        self.stdout.write(
            f"Spent ${float(found['spent_usd']):.2f} in {found['month']} of ${cap:.2f}; about "
            f"${jb.outstanding_usd(found):.2f} in batches still out."
        )
