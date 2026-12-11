"""`manage.py mark_all_way_stops` - store which stop-signed junctions are all-way stops.

    python manage.py mark_all_way_stops            # asks what is not yet asked, then stops
    python manage.py mark_all_way_stops --again    # after a map rebuild: asks every one again

The owner, 2026-12-11: "Rated 3+ plus signals, all-way stops" from the map's first dot zoom. The
junction run tags a stop sign without saying which approaches stop, so an all-way stop is told
apart only by asking the router at the junction's stop nodes (`core.junction_facts.all_way_at`,
the card's own reading: every road approach within the router's 8 m stops, and there are at least
three). That is far too slow for a map view, so this asks it once for every junction of
`JunctionRater` with a stop sign and no signal, and keeps the answer in `JunctionAllWay`, which
the map's view reads (`core.junction_raters.in_box`).

Checks first, each a numbered "Test N of 4" line; then the junctions in batches of BATCH, each
batch's spots asked of the router LOCATE_MANY at a time and its answers written before the next,
so a run stopped part way loses at most one batch, and the same command again goes on where it
stopped. A junction is asked again when its ratings were loaded after it was asked (a reload of
`load_junction_raters`); `--again` asks every one again (after a map rebuild: the router's stop
signs are the map's). A junction the router does not answer is left for the next run, and the
run ends FAILED saying so. Junctions no longer stop-signed (or no longer rated) lose their rows.
A progress line every tenth. The last line says PASSED or FAILED and names the log, a copy of
everything printed (`--log`; in the container's /tmp unless given). Asks nothing on the way.
"""

from __future__ import annotations

import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from core import junction_facts
from core import segment_info as info

NAME = "mark_all_way_stops"
# Junctions read and written at once (our default): a stopped run loses at most this many.
BATCH = 500
# The costing the card asks with (core.junction_facts._edges_at).
COSTING = "bicycle"
# A router request that fails is asked again once after this many seconds; this many failing
# requests in a row stop the run (our defaults, unmeasured).
RETRY_AFTER_S = 2.0
FAILS_TO_STOP = 3
# Each request waits at most this long: a request asks LOCATE_MANY spots (our default).
TIMEOUT_S = 15.0
TESTS = 4

# A junction to ask: one with a stop sign at a node and no signal (a signal is shown anyway and
# is never an all-way stop), whose answer is missing, older than its ratings' load, or older
# than `before` (`--again`). In junction order, from `after`, so a run goes on where it was.
_TODO_SQL = """
SELECT t.junction,
       array_agg(ST_X(t.location) ORDER BY t.node),
       array_agg(ST_Y(t.location) ORDER BY t.node),
       array_agg(t.control ORDER BY t.node)
FROM {rater} AS t
LEFT JOIN {all_way} AS a ON a.junction = t.junction
WHERE t.junction > %(after)s
GROUP BY t.junction
HAVING bool_or(lower(btrim(t.control)) = 'stop')
   AND NOT bool_or(lower(btrim(t.control)) = 'signal')
   AND (MAX(a.checked_at) IS NULL OR MAX(a.checked_at) < MAX(t.loaded_at)
        OR MAX(a.checked_at) < %(before)s)
ORDER BY t.junction
LIMIT %(limit)s
"""
_COUNT_SQL = """
SELECT count(*), count(*) FILTER (WHERE todo)
FROM (
    SELECT (MAX(a.checked_at) IS NULL OR MAX(a.checked_at) < MAX(t.loaded_at)
            OR MAX(a.checked_at) < %(before)s) AS todo
    FROM {rater} AS t
    LEFT JOIN {all_way} AS a ON a.junction = t.junction
    GROUP BY t.junction
    HAVING bool_or(lower(btrim(t.control)) = 'stop')
       AND NOT bool_or(lower(btrim(t.control)) = 'signal')
) AS s
"""
# The rows of junctions no longer stop-signed, or no longer rated.
_PRUNE_SQL = """
DELETE FROM {all_way} AS a
WHERE NOT EXISTS (
    SELECT 1 FROM {rater} AS t
    WHERE t.junction = a.junction AND lower(btrim(t.control)) = 'stop'
) OR EXISTS (
    SELECT 1 FROM {rater} AS t
    WHERE t.junction = a.junction AND lower(btrim(t.control)) = 'signal'
)
"""


class Failed(Exception):
    """The run stops: the open check, or the run itself, failed for this reason."""

    said = False


def _tables() -> dict[str, str]:
    from core.models import JunctionAllWay, JunctionRater

    return {"rater": JunctionRater._meta.db_table, "all_way": JunctionAllWay._meta.db_table}


def _minutes(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.0f} s"
    return f"{seconds / 60:.0f} min"


class Command(BaseCommand):
    help = "Store which stop-signed rated junctions are all-way stops, asking the router."

    def add_arguments(self, parser):
        parser.add_argument(
            "--again", action="store_true", help="ask every junction again (after a map rebuild)"
        )
        parser.add_argument("--log", help="the log's path (default: /tmp/mark_all_way_stops-*.log)")

    # --- output -----------------------------------------------------------------------------

    def _say(self, line: str, err: bool = False) -> None:
        (self.stderr if err else self.stdout).write(line)
        if self._log is not None:
            self._log.write(line + "\n")
            self._log.flush()

    def _test(self, n: int, what: str, check) -> object:
        try:
            found = check()
        except Failed as error:
            self._say(f"Test {n} of {TESTS}: {what} ... FAIL", err=True)
            self._say(f"  {error}", err=True)
            error.said = True
            raise
        detail = f" ({found[1]})" if isinstance(found, tuple) else ""
        self._say(f"Test {n} of {TESTS}: {what}{detail} ... PASS")
        return found[0] if isinstance(found, tuple) else found

    # --- the run ----------------------------------------------------------------------------

    def handle(self, *args, **options):
        self._log = None
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        self._log_path = Path(options["log"] or f"/tmp/{NAME}-{stamp}.log")  # noqa: S108 - the container's own
        # Answers from before this run are asked again with --again; a resumed --again asks
        # them all again too (a run takes minutes).
        self._before = timezone.now() if options["again"] else datetime(1970, 1, 1, tzinfo=UTC)
        try:
            self._run()
        except Failed as error:
            if not error.said:
                self._say(str(error), err=True)
            self._say(f"{NAME}: FAILED. Log: {self._log_path}", err=True)
            self._close()
            sys.exit(1)
        except Exception as error:
            # Anything unforeseen still ends on the one line; the traceback follows it.
            self._say(f"stopped by {type(error).__name__}: {error}", err=True)
            self._say(f"{NAME}: FAILED. Log: {self._log_path}", err=True)
            self._close()
            raise
        self._say(f"{NAME}: PASSED. Log: {self._log_path}")
        self._close()

    def _close(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None

    def _open_log(self):
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = self._log_path.open("a", encoding="utf-8")
        except OSError as error:
            raise Failed(f"cannot write {self._log_path}: {error}") from error
        return True, str(self._log_path)

    def _table_check(self):
        from core.models import JunctionAllWay

        try:
            JunctionAllWay.objects.exists()
        except DatabaseError as error:
            raise Failed(f"the table is missing; run manage.py migrate first ({error})") from error
        return True

    def _count(self):
        try:
            with connection.cursor() as cursor:
                cursor.execute(_COUNT_SQL.format(**_tables()), {"before": self._before})
                stops, todo = cursor.fetchone()
        except DatabaseError as error:
            raise Failed(f"the junction ratings could not be read: {error}") from error
        if not stops:
            raise Failed("no stop-signed junction is loaded (manage.py load_junction_raters)")
        return (stops, todo), f"{stops:,} stop-signed, {todo:,} to ask"

    def _probe(self, todo: int):
        """One full request at the first junctions to ask, timed for the run's estimate."""
        batch = self._todo("", info.LOCATE_MANY)
        spots = [
            s for _j, nodes, controls in batch for s in junction_facts.stop_nodes(nodes, controls)
        ]
        spots = spots[: info.LOCATE_MANY] or [(-77.0365, 38.8977)]
        start = time.monotonic()
        try:
            info.locate_edges_many(spots, COSTING, TIMEOUT_S)
        except info.RouterSilent as error:
            raise Failed(f"the router did not answer /locate: {error}") from error
        took = time.monotonic() - start
        each = took / len(spots)
        # About 1.1 stop nodes a junction (a divided road's two), asked with the rows' own time.
        guess = todo * 1.1 * each + todo / BATCH * 0.05
        return True, f"{len(spots)} spots in {took * 1000:.0f} ms; about {_minutes(guess)} to go"

    def _run(self) -> None:
        self._test(1, "the log can be written", self._open_log)
        self._test(2, "the all-way table is in the database", self._table_check)
        stops, todo = self._test(3, "stop-signed junctions are loaded", self._count)
        self._test(4, "the router answers", lambda: self._probe(todo))

        start = time.monotonic()
        after, asked, found, left, fails = "", 0, 0, 0, 0
        tenth = max(todo // 10, 1)
        next_say = tenth
        while True:
            batch = self._todo(after, BATCH)
            if not batch:
                break
            after = batch[-1][0]
            answers, silent, fails = self._ask(batch, fails)
            self._write(answers)
            asked += len(answers)
            found += sum(answers.values())
            left += silent
            if asked + left >= next_say:
                next_say += tenth
                share = min(100, 100 * (asked + left) // max(todo, 1))
                self._say(
                    f"  {asked + left:,} of {todo:,} read ({share}%), {found:,} all-way stops "
                    f"so far, {_minutes(time.monotonic() - start)}"
                )
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(_PRUNE_SQL.format(**_tables()))
            pruned = cursor.rowcount
        from core.models import JunctionAllWay

        total = JunctionAllWay.objects.filter(all_way=True).count()
        self._say(
            f"Asked {asked:,} junctions in {_minutes(time.monotonic() - start)}: {found:,} all-way "
            f"stops. {total:,} of {stops:,} stop-signed junctions are stored as all-way stops"
            + (f"; {pruned:,} rows of junctions no longer stop-signed removed." if pruned else ".")
        )
        if left:
            raise Failed(
                f"The router did not answer for {left:,} junctions; run the same again to ask them."
            )

    def _todo(self, after: str, limit: int) -> list[tuple[str, list, list]]:
        with connection.cursor() as cursor:
            cursor.execute(
                _TODO_SQL.format(**_tables()),
                {"after": after, "before": self._before, "limit": limit},
            )
            rows = cursor.fetchall()
        return [
            (junction, list(zip(xs, ys, strict=True)), [c or "" for c in controls])
            for junction, xs, ys, controls in rows
        ]

    def _ask(self, batch, fails: int) -> tuple[dict[str, bool], int, int]:
        """Each junction's answer (`junction_facts.all_way_at`), its stop nodes' edges asked
        LOCATE_MANY at a time; those whose request failed twice are left out and counted."""
        spots = sorted(
            {s for _j, nodes, controls in batch for s in junction_facts.stop_nodes(nodes, controls)}
        )
        located: dict = {}
        for start in range(0, len(spots), info.LOCATE_MANY):
            chunk = spots[start : start + info.LOCATE_MANY]
            for attempt in (1, 2):
                try:
                    edges = info.locate_edges_many(chunk, COSTING, TIMEOUT_S)
                except info.RouterSilent as error:
                    if attempt == 1:
                        time.sleep(RETRY_AFTER_S)
                        continue
                    fails += 1
                    self._say(f"  the router did not answer {len(chunk)} spots: {error}", err=True)
                    if fails >= FAILS_TO_STOP:
                        raise Failed(
                            f"The router failed {fails} requests in a row; nothing more was "
                            "asked. Run the same again once it answers: it goes on from here."
                        ) from error
                    break
                fails = 0
                located.update(zip(chunk, edges, strict=True))
                break
        answers: dict[str, bool] = {}
        silent = 0
        for junction, nodes, controls in batch:
            if not all(s in located for s in junction_facts.stop_nodes(nodes, controls)):
                silent += 1
                continue
            answers[junction] = junction_facts.all_way_at(nodes, controls, located)
        return answers, silent, fails

    def _write(self, answers: dict[str, bool]) -> None:
        from core.models import JunctionAllWay

        if not answers:
            return
        now = timezone.now()
        JunctionAllWay.objects.bulk_create(
            [JunctionAllWay(junction=j, all_way=a, checked_at=now) for j, a in answers.items()],
            update_conflicts=True,
            unique_fields=["junction"],
            update_fields=["all_way", "checked_at"],
        )
