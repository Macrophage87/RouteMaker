"""`manage.py store_junction_facts` - store the facts each junction rating was made on.

    python manage.py store_junction_facts <items.jsonl[.gz]> [<items> ...] --rated 2026-11-14
    # read what it would do, then the same with --confirm

Each file is a junction run's rater input, one junction a line as its raters were given it (the
2026-11-14 export `junctions-all-20261114.jsonl.gz`, the Florida run's, a re-rate's
`items.jsonl` from `scripts/analysis/junction_rerate_input.py` or `junction_rerate_items`): its
id, control and roads (`legs`, each with its `arms`). Files are read in order, and a later
file's junction replaces an earlier one's (a re-rate's facts replace the run's). Only junctions
`JunctionRater` holds are stored; the rest are counted. `--rated` is the day the raters were
given these facts (one for all files; run it once per run with a different day).

Writes only `JunctionRatedFacts` (`core.junction_rated_facts`), never a rating: the ratings and
the map stay as they are. Dry unless `--confirm`: it says how many junctions it would store,
how many legs lack each fact, and which ids it does not know. The input files stay where they
are (the PC's run folders); nothing here reads OpenStreetMap.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import junction_rated_facts as jrf

BATCH = 5000


class Command(BaseCommand):
    help = "Store each rated junction's facts from its raters' input. Dry unless --confirm."

    def add_arguments(self, parser):
        parser.add_argument("items", nargs="+", help="rater input files (jsonl, may be .gz)")
        parser.add_argument("--rated", required=True, help="the day rated, YYYY-MM-DD")
        parser.add_argument("--confirm", action="store_true", help="write the rows")

    def handle(self, *args, **options):
        from core.models import JunctionRatedFacts, JunctionRater

        rated = options["rated"]
        if len(rated) != 10 or rated[4] != "-" or rated[7] != "-":
            raise CommandError("--rated is a day, YYYY-MM-DD")
        known = set(
            JunctionRater.objects.filter(by_model=False)
            .values_list("junction", flat=True)
            .distinct()
        )
        found: dict[str, tuple[dict, str]] = {}
        counts: Counter = Counter()
        for name in options["items"]:
            path = Path(name)
            if not path.is_file():
                raise CommandError(f"no such file: {path}")
            for item in jrf.read_items(path):
                junction = str(item.get("id") or item.get("junction") or "")
                if not junction:
                    counts["item with no id"] += 1
                    continue
                if junction not in known:
                    counts["junction not rated"] += 1
                    continue
                facts = jrf.facts_of(item)
                if not facts["legs"]:
                    counts["junction with no roads"] += 1
                for leg in facts["legs"]:
                    counts["legs"] += 1
                    for key, value in zip(jrf.LEG_KEYS, leg, strict=True):
                        if value is None:
                            counts[f"legs with no {key}"] += 1
                found[junction] = (facts, path.name[:120])
        self.stdout.write(
            f"{len(found):,} of {len(known):,} rated junctions have facts in these files "
            f"({counts['legs']:,} roads)"
        )
        for reason, n in sorted(counts.items()):
            if reason != "legs":
                self.stdout.write(f"  {reason}: {n:,}")
        if not options["confirm"]:
            self.stdout.write("Dry run: nothing written. The same with --confirm stores them.")
            return
        rows = [
            JunctionRatedFacts(junction=j, facts=f, rated=rated, source=s)
            for j, (f, s) in found.items()
        ]
        with transaction.atomic():
            JunctionRatedFacts.objects.filter(junction__in=list(found)).delete()
            JunctionRatedFacts.objects.bulk_create(rows, batch_size=BATCH)
        self.stdout.write(f"Stored the facts of {len(rows):,} junctions (rated {rated}).")
