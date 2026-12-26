"""`manage.py build_offline_packs` - cut the no-signal squares from the live map.

A rebuild run on this host cuts them after its swap, and `import_cloud_build` does since
2026-11-15. This is for a map that went live without them (one whose cut failed, or with whole
packs from before 2026-12-25): it cuts the build the standard graph serves, from the live
`offline_way` table, into `TILES_DIR/offline-packs/`, and then writes the manifest that names them.
It writes only there; a build already cut is not cut again. It prints each map the build offers,
with its size, and the squares in none.
"""

from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.offline_packs import packs_dir
from pipeline import offline_packs, tiles
from pipeline.variants import Variant


class Command(BaseCommand):
    help = "Cut the no-signal squares from the live map (the build the standard graph serves)."

    def handle(self, *args, **options) -> None:
        build_id = tiles.promoted_build_id(settings.TILES_DIR, Variant.STANDARD)
        if not build_id:
            raise CommandError(f"no build is served from {settings.TILES_DIR}; nothing to cut")
        found = offline_packs.build_packs(settings.SEGMENT_SCHEMA_LIVE, packs_dir(), build_id)
        for line in offline_packs.map_report(found["squares"]):
            self.stdout.write(line)
        self.stdout.write(f"built: {found['dir']} for build {build_id}")
