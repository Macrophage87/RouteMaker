"""Measure what very long trips cost the standard router, before they are offered to riders.

    docker compose exec -T api ./manage.py long_trip_probe

Builds and rates a trip's whole ways one after another (`core.long_ways.search`: six searches
where nothing is left out, and one or more again for a ferry), on three trips of growing length.
It prints seconds and miles only, never a place, and writes nothing. The router's memory is read
on the host, by a command to run beside it, which it prints first. Run it cold (just after the
router restarts), then again."""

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
# The router's own memory, each new most of it. Not the container's `memory.peak`, which counts the
# map's pages too: it reads the cap on any long trip, though those are given back when asked for.
WATCH = (
    "docker compose exec -T valhalla-standard sh -c 'm=0; while sleep 1; do"
    ' a=$(sed -n "s/^anon //p" /sys/fs/cgroup/memory.stat);'
    ' [ "$a" -gt "$m" ] && m=$a && echo "$((m / 1048576)) MiB"; done\''
)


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
        self.stdout.write(
            f"In another window, watch the router's memory (pass: under {PASS_GIB * 1024:.0f} MiB;"
            f" Ctrl-C ends it):\n  {WATCH}"
        )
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
            "Was the router killed for memory? (pass: oom_kill 0)\n"
            "  docker compose exec -T valhalla-standard grep oom_kill /sys/fs/cgroup/memory.events"
        )
