"""`manage.py rerate_drafts` - the re-rate agent's drafts (core.rerate_agent).

With no option: the week's line and the drafts of the last seven days, one a line. With
`--applied`: every draft the worker applied to the map, one a line (way, name, old -> new
level, the stress edit, when). With `--apply`: apply the agreed drafts now, as the nightly run
does (`rerate_agent.apply_agreed`; after a beta map update, to bring back what it dropped). With
`--export`: the applied drafts not yet exported, as an override file on standard output
(`fixtures/overrides/`, groups form), to be checked in with its manifest entry and loaded
at home like any other file (dry run first), so the next rebuild has them. With `--mark -` and
that file on standard input, once it is loaded: the drafts it holds are marked exported, so the
next export leaves them out (only those: a draft applied since stays for the next one).

    docker compose exec -T api python manage.py rerate_drafts
    docker compose exec -T api python manage.py rerate_drafts --applied
    docker compose exec -T api python manage.py rerate_drafts --export > rerate.json
    docker compose exec -T api python manage.py rerate_drafts --mark - < rerate.json
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import rerate_agent
from core.models import RerateDraft


class Command(BaseCommand):
    help = "List the re-rate agent's drafts, apply the agreed ones, or export the applied ones."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--export", action="store_true", help="Write the applied drafts.")
        parser.add_argument("--applied", action="store_true", help="List the applied drafts.")
        parser.add_argument("--apply", action="store_true", help="Apply the agreed drafts now.")
        parser.add_argument(
            "--mark", default="", help="An exported file ('-' for standard input): mark its drafts."
        )
        parser.add_argument("--decided", default="", help="The file's date (default today).")

    def handle(self, *args, **options) -> None:
        if options["mark"]:
            source = options["mark"]
            text = sys.stdin.read() if source == "-" else Path(source).read_text()
            try:
                ids = rerate_agent.draft_ids(json.loads(text))
            except (ValueError, TypeError, KeyError) as error:
                raise CommandError(f"not an exported file: {error}") from error
            marked = RerateDraft.objects.filter(
                pk__in=ids, status=RerateDraft.Status.APPLIED
            ).update(status=RerateDraft.Status.EXPORTED, exported_at=timezone.now())
            # An older agreed draft on the same ways was left out of the file for the newer one; a
            # draft made after the file (a higher id) stays for the next file (v0.34.0 review).
            loaded = set(
                w
                for ways in RerateDraft.objects.filter(pk__in=ids).values_list("ways", flat=True)
                for w in ways
            )
            older = [
                d.pk
                for d in RerateDraft.objects.filter(
                    status=RerateDraft.Status.APPLIED, pk__lt=max(ids, default=0)
                )
                if d.ways and set(d.ways) <= loaded
            ]
            RerateDraft.objects.filter(pk__in=older).update(status=RerateDraft.Status.SUPERSEDED)
            self.stdout.write(f"marked {marked} of {len(ids)} drafts exported")
            return
        if options["apply"]:
            self.stdout.write(rerate_agent.apply_agreed())
            return
        if options["applied"]:
            for d in RerateDraft.objects.filter(applied_at__isnull=False).order_by("applied_at"):
                old = "none" if d.old_step is None else f"{d.old_step:g}"
                self.stdout.write(
                    f"{d.pk}\t{d.status}\tway {d.osm_way_id}\t{d.name}\t{old} -> {d.level}"
                    f"\tedit {d.applied_edit}\t{d.applied_at:%Y-%m-%d %H:%M}"
                )
            return
        if not options["export"]:
            self.stdout.write(rerate_agent.week_line())
            since = timezone.now() - timedelta(days=7)
            for d in RerateDraft.objects.filter(created__gte=since).order_by("created"):
                old = "" if d.old_step is None else f"{d.old_step:g}"
                self.stdout.write(
                    f"{d.pk}\t{d.status}\tway {d.osm_way_id}\t{d.name}\t{old} -> {d.level}\t{d.why}"
                )
            return
        decided = options["decided"] or timezone.localdate().isoformat()
        drafts = list(
            RerateDraft.objects.filter(
                status=RerateDraft.Status.APPLIED, exported_at__isnull=True
            ).order_by("-created")
        )
        self.stdout.write(json.dumps(rerate_agent.export(drafts, decided), indent=1))
