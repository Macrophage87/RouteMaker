"""`manage.py spot_fix` - correct the levels of some roads on the live map from an override file,
without a build (`core.spot_fix`; docs/OPERATIONS.md, "A mistake found in a finished map").

Dry unless --confirm. At home, in the rebuild service, which has the undo file's folder (on the
beta, in the worker with --undo-file; the docs give the command):

    docker compose exec -T rebuild ./manage.py spot_fix - --actor <discord user id> < FILE.json
    docker compose exec -T rebuild ./manage.py spot_fix - --actor <id> --confirm < FILE.json
    docker compose exec -T rebuild ./manage.py spot_fix UNDO.json --undo --actor <id> --confirm
"""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import spot_fix, stress_edits
from core.management.commands.load_access_overrides import read_file


def level(step: float) -> str:
    return "Avoid" if step == 5 else f"LTS {step:g}"


class Command(BaseCommand):
    help = (
        "Correct the levels of the roads in an override file on the live map, with an undo file. "
        "Dry unless --confirm. Then give the routers the new levels with spot_fix_routers."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("path", help="The override file (load_overrides' format), or -.")
        parser.add_argument(
            "--actor",
            type=int,
            required=True,
            help="Discord user id of the instance admin it is attributed to, as load_overrides.",
        )
        parser.add_argument("--undo", action="store_true", help="The file is an undo file.")
        parser.add_argument("--undo-file", type=Path, help="Where to write the undo file.")
        parser.add_argument("--confirm", action="store_true", help="Actually write.")

    def handle(self, *args, **options) -> None:
        label, text = read_file(options["path"])
        confirm = options["confirm"]
        try:
            if options["undo"]:
                report = spot_fix.undo(text, options["actor"], confirm=confirm)
            else:
                report = spot_fix.run(
                    label,
                    text,
                    options["actor"],
                    confirm=confirm,
                    undo_file=options["undo_file"],
                )
        except spot_fix.Refused as refused:
            raise CommandError(f"nothing written: {refused}") from refused
        self.show(report, confirm)

    def show(self, report: spot_fix.Report, confirm: bool) -> None:
        say = self.stdout.write
        for road in report.roads:
            say(f"way {road.way}: {level(road.old)} -> {level(road.new)}, {road.miles:.2f} mi")
        for way, why in sorted(report.left.items()):
            say(f"way {way}: left as it is: {why}")
        up = [r for r in report.roads if r.new > r.old]
        down = [r for r in report.roads if r.new < r.old]
        same = len(report.roads) - len(up) - len(down)
        say(
            f"{len(report.roads)} ways, {sum(r.miles for r in report.roads):.2f} mi: "
            f"{len(up)} busier, {len(down)} CALMER, {same} the same level with other words"
        )
        if report.left:
            say(f"{len(report.left)} ways left as they are: only a build can change them")
        if report.nothing:
            say("nothing to change")
            return
        if not confirm:
            say("dry run: nothing written; pass --confirm to write")
            return
        if report.undo_file:
            say(f"undo file: {report.undo_file}")
        waiting = [r.way for r in report.roads if stress_edits.routing_pending(r.way)]
        if waiting:
            say(
                f"the routers do not have the new levels of {len(waiting)} of these ways yet: run "
                "spot_fix_routers at home (on the beta they come with the next data update)"
            )
        elif report.roads:
            say("the routers' graphs already have these levels (a router has them once restarted)")
