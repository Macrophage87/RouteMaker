"""`manage.py junction_export` - the junction raters' input from the live map.

    python manage.py junction_export --pbf <the build's source.osm.pbf> --out <folder> \\
        [--area virginia[,west-virginia] | --box west,south,east,north] [--unrated] \\
        [--states-pbf <merged.osm.pbf>] [--rated]

Writes `items.jsonl.gz` (one junction a line, the 2026-11-14 export's shape:
`routemaker.junction_items`) and `junction-nodes.tsv` (`junction`, `node`, `lon`, `lat`) for
every junction of the live map in the boxes (every map area's by default), or only those none of
whose nodes is rated yet (`--unrated`). With `--rated`, only `rated-junctions.jsonl.gz`: some of
those our raters have rated, with their levels, for the rating model to learn from.
Read only (`core.junction_export` says what it reads).
On the build host, under the heavy-job lock: it reads the whole extract once.
"""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import junction_export as je


def _box(text: str) -> tuple[float, float, float, float]:
    parts = [float(v) for v in text.split(",")]
    if len(parts) != 4 or not (parts[0] < parts[2] and parts[1] < parts[3]):
        raise CommandError("--box is west,south,east,north")
    return tuple(parts)  # type: ignore[return-value]


class Command(BaseCommand):
    help = "Write the junction raters' input (items.jsonl.gz) from the live map. Read only."

    def add_arguments(self, parser):
        parser.add_argument("--pbf", required=True, help="the extract the live map was built from")
        parser.add_argument("--out", required=True, help="the work folder to write to")
        parser.add_argument("--area", help="map areas (routemaker.coverage), comma-separated")
        parser.add_argument("--box", help="west,south,east,north")
        parser.add_argument("--unrated", action="store_true", help="only junctions not rated")
        parser.add_argument(
            "--rated", action="store_true", help="a share of the rated ones, with their levels"
        )
        parser.add_argument("--states-pbf", help="the unclipped merged extract, for each state")

    def handle(self, *args, **options):
        from routemaker import coverage

        pbf = Path(options["pbf"])
        if not pbf.is_file():
            raise CommandError(f"no such extract: {pbf}")
        if options["box"]:
            boxes = [_box(options["box"])]
        elif options["area"]:
            boxes = []
            for area in options["area"].split(","):
                found = coverage.joined().get(area) or coverage.area_boxes().get(area)
                if not found:
                    raise CommandError(f"no map area {area!r}: {', '.join(coverage.areas())}")
                boxes.extend(found)
        else:
            boxes = coverage.boxes()
        placer = je.Placer()
        if options["states_pbf"]:
            from pipeline.states import state_polygons

            placer.polygons = state_polygons(Path(options["states_pbf"]))
        self.stdout.write(f"Reading {pbf} ...")
        read = je.load_extract(pbf)
        self.stdout.write("  " + ", ".join(f"{n:,} {what}" for what, n in read.items()))
        if options["rated"]:
            found = je.export_rated(Path(options["out"]), boxes, say=self.stdout.write)
            if not found:
                raise CommandError("the map has no junction our raters have rated there")
            self.stdout.write(f"{found:,} rated junctions written to {options['out']}")
            return
        counts = je.export(
            Path(options["out"]), boxes, placer, options["unrated"], say=self.stdout.write
        )
        self.stdout.write(
            f"{counts.pop('junctions'):,} junctions written to {options['out']}"
            + "".join(f"; {n:,} {what}" for what, n in counts.items())
        )
