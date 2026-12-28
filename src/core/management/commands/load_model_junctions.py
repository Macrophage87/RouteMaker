"""`manage.py load_model_junctions` - the rating model's estimates for junctions no rater has rated.

    python scripts/rating_model/rating_model.py rate junctions --items junctions-to-rate.jsonl.gz \\
        --out model-junctions.jsonl
    python manage.py load_model_junctions model-junctions.jsonl junctions-to-rate.jsonl.gz \\
        junction-nodes.tsv
    # read what it would do, then the same with --confirm

The items and nodes are `junction_export --unrated`'s, from the map being served. Without a row a
junction is priced by the formula; the model came nearer the raters' levels in places it had not
learned from (docs/stress/rating-model.md). Each row is marked `by_model`. A junction with a node a
rater rated is never written, and a load replaces only the model's earlier rows.

Left to the formula: `along`, which the model does not rate; a move the model says nobody can make;
and a crossing it calls easy with some doubt (`DOUBT`), as the formula calls fewer hard crossings
easy. No seconds are written, so waits stay the delay model's own.
"""

from __future__ import annotations

import json
from collections import Counter
from itertools import groupby
from operator import itemgetter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from .load_junction_raters import BATCH, _open, read_nodes

# A crossing rated EASY or less with at least this `cross_too_calm` keeps the formula's price. Of
# 7,206 crossings in Florida, hidden from the model, that leaves 1% to the formula and cuts the hard
# ones called easy from 59 to 30 of 2,049. Chosen on that test: our default.
EASY, DOUBT = 2.5, 0.1


def _rows(path: Path):
    with _open(path) as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


def levels(row: dict) -> tuple[float | None, float | None]:
    """The levels to load of a junction the model rated: across, and turning left."""
    cross = row.get("cross")
    if cross is not None and cross <= EASY and row["cross_too_calm"] >= DOUBT:
        cross = None
    return cross, row.get("left")


class Command(BaseCommand):
    help = "Load the rating model's junction estimates where no rater has rated. Dry by default."

    def add_arguments(self, parser):
        parser.add_argument("rated", help="rating_model.py rate junctions' output")
        parser.add_argument("items", help="the items it rated (junction_export --unrated)")
        parser.add_argument("nodes", help="junction-nodes.tsv (each junction's nodes)")
        parser.add_argument("--confirm", action="store_true", help="write the rows")

    def handle(self, *args, **options):
        from django.contrib.gis.geos import Point

        from core.models import JunctionRater
        from routemaker.junction_items import control_tagged

        counts: Counter = Counter()
        found: dict[str, tuple] = {}
        for row in _rows(Path(options["rated"])):
            if row.get("rated_by") != "model":
                raise CommandError("that is not rating_model.py's output (rated_by is not model)")
            both = levels(row)
            counts["doubtful"] += both[0] is None and row.get("cross") is not None
            if both != (None, None):
                found[row["id"]] = both
        controls = {
            item["id"]: control_tagged(item)[:24]
            for item in _rows(Path(options["items"]))
            if item["id"] in found
        }
        if len(controls) < len(found):
            raise CommandError(
                "the items file lacks junctions the model rated: not the same export"
            )
        nodes = JunctionRater.objects.filter(by_model=False).values_list("node", flat=True)
        seen = set(nodes.iterator(chunk_size=20_000))
        now, batch, written = timezone.now(), [], 0
        with transaction.atomic(), _open(Path(options["nodes"])) as lines:
            if options["confirm"]:
                JunctionRater.objects.filter(by_model=True).delete()
            # The export writes a junction's nodes together.
            for junction, rows in groupby(read_nodes(lines), key=itemgetter(0)):
                if junction not in found:
                    continue
                spots = list(rows)
                if any(node in seen for _, node, _, _ in spots):
                    counts["rated"] += 1
                    continue
                counts["junctions"] += 1
                cross, left = found[junction]
                for _, node, lon, lat in spots:
                    seen.add(node)
                    written += 1
                    if options["confirm"]:
                        batch.append(
                            JunctionRater(
                                junction=junction,
                                node=node,
                                location=Point(lon, lat, srid=4326),
                                control=controls[junction],
                                cross_stress=cross,
                                left_stress=left,
                                loaded_at=now,
                                by_model=True,
                            )
                        )
                if len(batch) >= BATCH:
                    JunctionRater.objects.bulk_create(batch)
                    batch.clear()
            JunctionRater.objects.bulk_create(batch)
        self.stdout.write(f"{counts['junctions']:,} junctions at {written:,} nodes")
        self.stdout.write(f"  {counts['rated']:,} junctions left alone: a rater rated them")
        self.stdout.write(f"  {counts['doubtful']:,} doubtful easy crossings left to the formula")
        if not options["confirm"]:
            self.stdout.write("Dry run: nothing written. The same with --confirm loads it.")
            return
        self.stdout.write("Loaded (the model's earlier estimates replaced, the raters' kept).")
        self.stdout.write("Next: manage.py mark_all_way_stops asks about the new stop signs.")
