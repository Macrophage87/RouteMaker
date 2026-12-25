"""`manage.py spot_fix_routers` - give the routers the levels a spot fix (or the road panel) put
on the live map, without a build (`core.router_fix`; docs/OPERATIONS.md, "Give the routers a spot
fix"). At home, in the rebuild service. Dry unless --confirm:

    docker compose exec -T rebuild ./manage.py spot_fix_routers
    docker compose exec -T rebuild ./manage.py spot_fix_routers --confirm
    docker compose exec -T rebuild ./manage.py spot_fix_routers --undo --confirm
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from core import router_fix
from core.management.commands.spot_fix import level
from pipeline import promotion
from pipeline.variants import RESTART_OFFROAD_WHERE_IT_RUNS, RESTART_ROUTERS


class Command(BaseCommand):
    help = (
        "Give the routers the levels changed on the live map since it was built, in copies of "
        "their graphs. Dry unless --confirm."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--undo", action="store_true", help="Serve the graphs as built.")
        parser.add_argument("--confirm", action="store_true", help="Actually write.")

    def handle(self, *args, **options) -> None:
        confirm = options["confirm"]
        try:
            report = (router_fix.undo if options["undo"] else router_fix.fix)(confirm=confirm)
        except promotion.SwapUndoIncomplete as error:
            raise CommandError(str(error)) from error
        except router_fix.Refused as refused:
            raise CommandError(f"nothing changed: {refused}") from refused
        self.show(report, confirm)

    def show(self, report: router_fix.Report, confirm: bool) -> None:
        say = self.stdout.write
        for way in sorted(report.changed & report.levels.keys()):
            say(f"way {way}: the routers take {level(report.levels[way])}")
        for way, why in sorted(report.left.items()):
            say(f"way {way}: left for the next build: {why}")
        if report.beside:
            shown = ", ".join(map(str, report.beside[: router_fix.BESIDE_SHOWN]))
            more = len(report.beside) - router_fix.BESIDE_SHOWN
            say(
                f"{len(report.beside)} sidewalks and side paths beside these roads keep their old "
                f"price until the next build: {shown}{f' and {more} more' if more > 0 else ''}"
            )
        if report.build is None:
            say(f"nothing to change: the routers' graphs ({report.serving}) are up to date")
            return
        say(f"{len(report.changed)} ways changed, {len(report.left)} left; access is untouched")
        say(f"graphs: {report.serving} -> {report.build}")
        if not confirm:
            say("dry run: nothing changed; pass --confirm to make and serve these graphs")
            return
        say(
            "The routers keep the graphs they started with, so finish on the deploy host: "
            f"{RESTART_ROUTERS}; {RESTART_OFFROAD_WHERE_IT_RUNS}"
        )
