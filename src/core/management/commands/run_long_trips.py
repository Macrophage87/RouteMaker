"""Plan the very long trips riders asked for, one at a time (`core.long_trips`): the `longtrips`
container's command.

    docker compose --profile longtrips up -d longtrips

Runs until it is told to stop; a trip it was on goes on from its last finished stretch in the next
run. With LONG_TRIPS unset it plans nothing."""

from __future__ import annotations

import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand

from core import long_trips


class Command(BaseCommand):
    help = "Plan very long trips in the background, until stopped."

    def handle(self, *args, **options) -> None:
        stop = threading.Event()
        for sent in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sent, lambda *_: stop.set())
        if not settings.LONG_TRIPS:
            self.stdout.write("LONG_TRIPS is off: no trip is planned")
        long_trips.Runner(stop).run()
