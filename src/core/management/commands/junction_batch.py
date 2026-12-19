"""`manage.py junction_batch` - junction ratings through the Claude API (`core.junction_batch`).

    python manage.py junction_batch run      --dir <folder> [--tier 1] [--limit N] [--cap USD]
    python manage.py junction_batch estimate --dir <folder> [--pass first] [--tier 1] [--limit N]
    python manage.py junction_batch submit   --dir <folder> [--pass first] [--tier 1] [--limit N]
    python manage.py junction_batch status   --dir <folder>
    python manage.py junction_batch collect  --dir <folder>
    python manage.py junction_batch export   --dir <folder> [--out <folder>/export]
    python manage.py junction_batch compare  --dir <folder> --pilot junction-pilot-stress-delay.csv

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
            choices=["run", "estimate", "submit", "status", "collect", "export", "compare"],
        )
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
        parser.add_argument("--out", help="export: the folder to write (default <dir>/export)")
        parser.add_argument("--pilot", help="compare: the pilot's stress-delay CSV")

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        action = options["action"]
        if action == "run":
            return self._run(folder, options)
        if action in ("estimate", "submit"):
            return self._asks(folder, options, send=action == "submit")
        if action == "status":
            return self._status(folder)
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
            "(measured on the 2026-12-19 canary)"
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

    def _spent(self, cap: float = jb.MONTH_CAP_USD) -> None:
        found = jb.state()
        self.stdout.write(
            f"Spent ${float(found['spent_usd']):.2f} in {found['month']} of ${cap:.2f}; about "
            f"${jb.outstanding_usd(found):.2f} in batches still out."
        )
