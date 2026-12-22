"""Draw the z7-14 stress tiles of the live table into the tile cache: every
tile the map asks for.

The weekly rebuild does this after every promotion (config.procrastinate); run
it by hand on a deployment whose live table was promoted before the cache
existed, and after `rollback_rebuild`, which puts back a table whose tiles the
last pre-draw cleared. It is safe to run at any time and to re-run: tiles
already cached are skipped. See docs/OPERATIONS.md, "The stress tiles".

`--tile Z/X/Y` draws just that tile (repeatable) and fails unless each is drawn or
already cached: the deploy's smoke test warms its z12 tile this way after a tile
FORMAT_VERSION change, when every tile is cold (v0.46.0's deploy was rolled back for it).
"""

from __future__ import annotations

import argparse
import time

from django.core.management.base import BaseCommand, CommandError

from core import tile_cache


class Command(BaseCommand):
    help = "Draw the z7-14 stress tiles of the live table into the tile cache."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--budget-s",
            type=float,
            default=tile_cache.PREDRAW_BUDGET_S,
            help="Stop after this many seconds; what is left is drawn on first request.",
        )
        parser.add_argument(
            "--tile",
            action="append",
            type=_tile,
            metavar="Z/X/Y",
            help="Draw only this tile (repeatable); fails unless it is drawn or cached.",
        )

    def handle(self, *args, budget_s: float, tile: list | None, **options) -> None:
        started = time.monotonic()
        result = tile_cache.predraw(budget_s=budget_s, workers=1 if tile else None, only=tile)
        self.stdout.write(
            f"stress tiles: {result.summary()}, in {time.monotonic() - started:.0f} s"
        )
        if tile and result.drawn + result.cached < len(tile):
            raise CommandError("not every tile asked for was drawn")


def _tile(text: str) -> tuple[int, int, int]:
    try:
        z, x, y = (int(part) for part in text.split("/"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a Z/X/Y tile: {text}") from None
    return z, x, y
