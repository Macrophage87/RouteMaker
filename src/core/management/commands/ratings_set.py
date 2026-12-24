"""Numbered ratings sets (`core.ratings_set`): export one, load one into an empty database, put
one in place of a database's ratings, or compare two.
Nothing here publishes a set. See docs/OPERATIONS.md, "Ratings sets".

    python manage.py ratings_set export --set 2 --from 1 --out /data/sets --private /data/private
    python manage.py ratings_set load /data/sets/ratings-2 [--schema NAME] \\
        [--private /data/private/ratings-2-private]
    python manage.py ratings_set replace /data/sets/ratings-2 \\
        --private /data/private/ratings-2-private --lacks /data/lacks.jsonl.gz [--may-lack N]
    python manage.py ratings_set compare /data/sets/ratings-1 db --out /data/compare
"""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import ratings_set


class Command(BaseCommand):
    help = "Export, load, put in place or compare a numbered set of the road and junction ratings."

    def add_arguments(self, parser) -> None:
        tasks = parser.add_subparsers(dest="task", required=True)
        out = tasks.add_parser("export", help="write a set; the database is only read")
        out.add_argument("--set", type=int, required=True, dest="number", help="its number")
        out.add_argument(
            "--from", type=int, dest="came_from", help="the set it came from (none: the first)"
        )
        out.add_argument("--out", type=Path, required=True, help="where the public folder goes")
        out.add_argument(
            "--private", type=Path, required=True, help="where the rest goes; never public"
        )
        out.add_argument("--schema", default="public")
        into = tasks.add_parser("load", help="put a set into empty rating tables and check it")
        into.add_argument("folder", type=Path)
        into.add_argument("--schema", help="load into this new schema instead")
        into.add_argument("--private", type=Path, help="the set's private folder: give all back")
        put = tasks.add_parser("replace", help="put a whole set in place of the ratings here")
        put.add_argument("folder", type=Path)
        put.add_argument("--private", type=Path, required=True, help="the set's private folder")
        put.add_argument(
            "--lacks", type=Path, required=True, help="write the ratings the set lacks here"
        )
        put.add_argument(
            "--may-lack", type=int, default=0, help="how many it may lack [0: refuse any]"
        )
        two = tasks.add_parser("compare", help="four lists: same, only in A, only in B, different")
        for side in ("a", "b"):
            two.add_argument(side, help="a set's folder, db, db:NAME or db:NAME/SCHEMA")
        two.add_argument("--out", type=Path, required=True, help="where the four lists go")

    def handle(self, *args, task: str, **options) -> None:
        try:
            getattr(self, task)(options)
        except ratings_set.Refused as error:
            raise CommandError(str(error)) from error

    def _say(self, manifest: dict, verb: str) -> None:
        for name, table in manifest["tables"].items():
            self.stdout.write(f"  {name}: {table['rows']:,}")
        self.stdout.write(f"{verb} set {manifest['set']}, fingerprint {manifest['fingerprint']}")

    def export(self, options: dict) -> None:
        with ratings_set.connect() as conn:
            manifest = ratings_set.export(
                conn,
                options["out"],
                options["private"],
                options["number"],
                options["came_from"],
                options["schema"],
            )
        self._say(manifest, "Wrote")
        for one in manifest["withheld"]:
            self.stdout.write(f"  withheld {one['table']} {one['field']}: {one['rows']:,}")
        folder = options["private"] / f"ratings-{options['number']}-private"
        self.stdout.write(f"Read before publishing: {folder / ratings_set.READ_FIRST}")

    def load(self, options: dict) -> None:
        with ratings_set.connect() as conn:
            manifest = ratings_set.load(
                conn, options["folder"], options["schema"], options["private"]
            )
        self._say(manifest, "Loaded and checked")

    def replace(self, options: dict) -> None:
        with ratings_set.connect() as conn:
            manifest = ratings_set.replace(
                conn, options["folder"], options["private"], options["lacks"], options["may_lack"]
            )
        self._say(manifest, "Put in place and checked")
        if manifest["lacked"]:
            self.stdout.write(
                f"WARNING: {manifest['lacked']:,} ratings that were here are gone, as allowed; "
                f"they are listed in {options['lacks']}"
            )

    def compare(self, options: dict) -> None:
        sides = []
        try:
            for text in (options["a"], options["b"]):
                sides.append(ratings_set.Source.open(text))
            totals = ratings_set.compare(*sides, options["out"])
        finally:
            for side in sides:
                side.close()
        for name, counts in totals.items():
            words = ", ".join(f"{which} {n:,}" for which, n in counts.items())
            self.stdout.write(f"  {name}: {words}")
        alike = all(not n for c in totals.values() for w, n in c.items() if w != "same")
        self.stdout.write("No differences." if alike else f"The lists are in {options['out']}.")
