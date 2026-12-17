"""`manage.py junction_rerate_items` - the raters' input for junctions whose roads moved.

    python manage.py junction_rerate_items --ids changed.tsv --out items.jsonl \\
        <items.jsonl[.gz]> [<items> ...]

The junctions in `--ids` (the first column of `junction_facts_changed`'s list; a header line is
skipped) are read from the run's own input files (the same files `store_junction_facts` read,
later files first-come), and each road's facts the live map now holds replace the ones the
raters were given: its level, through lanes a direction, speed, count and bike facility
(`core.junction_rated_facts.live_legs`). Everything else stays as the raters saw it (names,
classes, bearings, the control tags), so a re-rate reads the same item with today's roads. A
road the live map no longer has is kept as it was and marked `not_on_live_map`. Each item gains
`refreshed` (the day), `changed` (what moved, from the nightly check) and `gap_wait_s` (the wait
for a gap across its busiest road, `routemaker.gap_wait`).

Then `scripts/analysis/junction_rerate_input.py --export items.jsonl` adds the turn lanes and
splits chained junctions, and the raters rate the result with the lean junction brief
(docs/stress/briefs/JUNCTION-BRIEF-LEAN.md). Read only: writes the one file.
"""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import junction_rated_facts as jrf
from core import stress_edits
from routemaker.gap_wait import item_gap_wait_s


def _key(arm: dict, fact: str) -> str:
    """The key this arm gives `fact` under, or the first one the runs use."""
    for key in jrf.ARM_KEYS[fact]:
        if key in arm:
            return key
    return jrf.ARM_KEYS[fact][0]


def refresh(item: dict, live: dict[int, dict]) -> dict:
    for leg in item.get("legs") or []:
        arms = leg.get("arms") if isinstance(leg, dict) and "arms" in leg else [leg]
        for arm in arms or []:
            if not isinstance(arm, dict):
                continue
            stored = jrf.leg_of(arm)
            pieces = live.get(stored[0]) if stored else None
            if not pieces:
                arm["not_on_live_map"] = True
                continue
            # The piece closest to what the raters were given (the one at the junction, as
            # near as the table can tell).
            now = min(pieces, key=lambda p: len(jrf.changes(stored, p)))
            for fact in ("level", "lanes_each_way", "speed_mph", "count", "facility"):
                key = _key(arm, fact)
                value = now[fact]
                if fact == "facility":
                    if value is None or jrf._facility(arm.get(key)) == value:
                        continue  # a path's (the map's), or the same class: kept as written
                if fact == "count" and isinstance(arm.get(key), dict):
                    value = None if value is None else {"min": value, "max": value}
                arm[key] = value
    item["gap_wait_s"] = item_gap_wait_s(item)
    return item


class Command(BaseCommand):
    help = "Write the raters' input for junctions whose roads moved, with today's road facts."

    def add_arguments(self, parser):
        parser.add_argument("items", nargs="+", help="the run's rater input files")
        parser.add_argument("--ids", required=True, help="junction ids, first column")
        parser.add_argument("--out", required=True)

    def handle(self, *args, **options):
        from core.models import JunctionRatedFacts

        wanted: list[str] = []
        for line in Path(options["ids"]).read_text().splitlines():
            first = line.split("\t")[0].strip()
            if first and first != "junction":
                wanted.append(first)
        if not wanted:
            raise CommandError("no junction ids in --ids")
        want = set(wanted)
        found: dict[str, dict] = {}
        for name in options["items"]:
            for item in jrf.read_items(Path(name)):
                junction = str(item.get("id") or item.get("junction") or "")
                if junction in want and junction not in found:
                    found[junction] = item
        changed = dict(
            JunctionRatedFacts.objects.filter(junction__in=list(found)).values_list(
                "junction", "changed"
            )
        )
        ways = sorted({leg[0] for i in found.values() for leg in jrf.facts_of(i)["legs"]})
        live = jrf.live_legs(stress_edits.live_schema(), ways)
        day = timezone.now().date().isoformat()
        with open(options["out"], "w") as out:
            for junction in wanted:
                item = found.get(junction)
                if item is None:
                    continue
                item = refresh(item, live)
                item["refreshed"] = day
                item["changed"] = changed.get(junction, "")
                out.write(json.dumps(item) + "\n")
        self.stdout.write(
            f"{len(found):,} of {len(want):,} junctions written to {options['out']} "
            f"({len(want) - len(found):,} not in the input files)"
        )
