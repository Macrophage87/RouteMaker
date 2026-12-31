"""`manage.py ensure_live_indexes` - give the live map the indexes a newer release reads it by.

Every rebuild makes them with the tables (`pipeline.schema.SEGMENT_INDEX_DDL`), but a map built
before them is served until the next one. This makes the missing ones on the live tables, now those
of the crossing search (`pipeline.schema.CORNER_INDEXES`; docs/OPERATIONS.md, "The crossing
search's indexes"). The release agent runs it on every deploy; running it again does nothing.

    docker compose run --rm --no-deps migrate ./manage.py ensure_live_indexes

Each is built CONCURRENTLY: riders and plans read the table throughout. Only another change of the
same table (a map swap, a vacuum) waits for it. One that fails leaves an invalid index of its name,
which no query uses; the next run drops that and builds it again.
"""

from __future__ import annotations

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection

from pipeline.schema import CORNER_INDEXES, validate_schema_name

# One run at a time: a second would take the first's unfinished index for a failed one. Any number
# no other advisory lock here uses.
LOCK = 20261230
# The longest a build waits for the table, or for a transaction older than it (a nightly dump).
LOCK_TIMEOUT = "120s"


class Command(BaseCommand):
    help = "Build the live map tables' missing indexes in place, without blocking their readers."

    def handle(self, *args, **options) -> None:
        schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK])
            if not cursor.fetchone()[0]:
                raise CommandError("another run is building them")
            try:
                cursor.execute(f"SET lock_timeout = '{LOCK_TIMEOUT}'")
                # In one process: parallel workers would take the processors the plans need.
                cursor.execute("SET max_parallel_maintenance_workers = 0")
                for name, (table, on) in CORNER_INDEXES.items():
                    self.ensure(cursor, schema, name, table, on)
            except DatabaseError as error:
                raise CommandError(f"not built; run this again: {error}") from error
            finally:
                cursor.execute("RESET lock_timeout")
                cursor.execute("RESET max_parallel_maintenance_workers")
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK])

    def ensure(self, cursor, schema: str, name: str, table: str, on: str) -> None:
        cursor.execute(
            "SELECT to_regclass(%s) IS NOT NULL,"
            " (SELECT indisvalid FROM pg_index WHERE indexrelid = to_regclass(%s))",
            [f"{schema}.{table}", f"{schema}.{name}"],
        )
        there, valid = cursor.fetchone()
        if not there:
            self.stdout.write(f"{schema}.{table} is not there yet: the next rebuild makes both")
            return
        if valid:
            self.stdout.write(f"{schema}.{name} is there")
            return
        if valid is False:
            cursor.execute(f"DROP INDEX CONCURRENTLY {schema}.{name}")
        started = time.monotonic()
        cursor.execute(f"CREATE INDEX CONCURRENTLY {name} ON {schema}.{table} {on}")
        # The planner knows nothing of an index on an expression until the table is analyzed.
        cursor.execute(f"ANALYZE {schema}.{table}")
        self.stdout.write(f"built {schema}.{name} in {time.monotonic() - started:.0f} s")
