"""Measure what very long trips cost the standard router, before they are offered to riders.

    docker compose exec -T api ./manage.py long_trip_probe

Builds and rates a trip's whole ways one after another (`core.long_ways.search`: six searches
where nothing is left out, and one or more again for a ferry), on three trips of growing length.
It prints seconds and miles only, never a place, and writes nothing. The router's memory is read
on the host: see the lines it prints last. Run it cold (just after the router restarts), then
again."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from core import long_ways, presets, routing

# About 390, 590 and 990 straight miles on the Virginia-to-Maine map, each from a city's middle.
TRIPS = (
    ((-77.0063, 38.8977), (-71.0560, 42.3520)),
    ((-77.0063, 38.8977), (-68.7712, 44.8016)),
    ((-82.1887, 36.5951), (-67.8403, 46.1262)),
)
# What a search may take and what the router may reach (the design's pass line).
PASS_S = 100.0
PASS_GIB = 2.7


class Command(BaseCommand):
    help = "Time very long trips' whole searches on the standard router."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--trip",
            type=int,
            choices=range(1, len(TRIPS) + 1),
            help="one trip only, 1 the shortest (default: all, in turn)",
        )
        parser.add_argument("--preset", default="default", help="the ride type (default: default)")

    def handle(self, *args, **options) -> None:
        preset, dials = options["preset"], routing.Dials()
        if preset not in presets.PRESETS or not long_ways.rides(preset, dials):
            raise CommandError(f"{preset} is not planned this far")
        slowest = 0.0
        for number in [options["trip"]] if options["trip"] else range(1, len(TRIPS) + 1):
            start, end = TRIPS[number - 1]
            straight = routing.straight_span_m([start, end]) / long_ways.MI
            self.stdout.write(f"trip {number}: {straight:.0f} straight mi")
            asked: list[str] = []
            try:
                for count, found in enumerate(
                    long_ways.search([start, end], preset, dials, asked.append), 1
                ):
                    slowest = max(slowest, *found.searches)
                    self.stdout.write(
                        f"  way {count}: {found.way.distance_m / long_ways.MI:.0f} mi, searches "
                        + " + ".join(f"{s:.1f}" for s in found.searches)
                        + f" s, rating {found.rate_s:.1f} s"
                    )
            except (
                routing.NoRoute,
                routing.TooLong,
                routing.RouterUnavailable,
                routing.DeadlineExceeded,
            ) as error:
                self.stdout.write(f"  stopped: {type(error).__name__}")
            self.stdout.write(f"  {len(asked)} ways asked for")
        self.stdout.write(
            f"slowest search {slowest:.1f} s (pass: under {PASS_S:.0f} s)\n"
            f"Now read the router's memory on the host (pass: peak under {PASS_GIB} GiB), in bytes,"
            " the most since it started, then now:\n"
            "  docker compose exec -T valhalla-standard"
            " cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.current"
        )
