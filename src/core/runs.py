"""Recording that a scheduled task ran.

Every periodic task writes a row here, success or failure, because the failures
that matter most produce nothing to read. A rebuild that stopped being scheduled
and a backup that stopped being taken both emit no error at all, so an alert
built on the absence of an error stays silent through precisely the two outages
it exists for. What is watched is the absence of a recent success.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import TypeVar

from django.utils import timezone

from .models import ScheduledRun

logger = logging.getLogger(__name__)

# How long each task may go without a success before it is considered broken.
# The rebuild's window is eight days rather than seven, so one missed run is not
# an alert; two are. The backup's is 26 hours for the same reason at a day's
# cadence.
#
# The two five-minute tasks are windowed at six missed ticks rather than at one.
# A single dropped tick is ordinary: Procrastinate skips a periodic job whose
# previous one is still queued or locked, so any job ahead of it on the
# maintenance queue - a backup, a sweep - drops the tick that falls under it,
# and a worker restart drops one too. Six consecutive misses is not a skipped
# tick, it is a worker that stopped, and thirty minutes is well inside the
# windows either task feeds: the degraded mark's own deadline is anchored to the
# gateway heartbeat row rather than to the time of the mark, so a mark made half
# an hour late still lapses standing at the same instant, and the plan's
# ten-minute heartbeat alert fires first and names the worker directly.
#
# The heartbeat's window is the plan's own number - "worker heartbeat silent for
# 10 minutes" - which is two missed ticks of its five-minute schedule. It is
# deliberately the tightest window here: it is the one alert that fires when the
# worker itself has died, and every other row on this list stops being written
# at the same moment without any of their windows having passed.
STALE_AFTER = {
    "weekly_rebuild": 8 * 24 * 60 * 60,
    "nightly_backup": 26 * 60 * 60,
    "membership_sweep": 12 * 60 * 60,
    "degraded_guild_sweep": 30 * 60,
    "worker_heartbeat": 10 * 60,
    # The work-zone feeds (FOLLOWUP-WORKZONES), every five minutes: past half an hour
    # the planner's zones are going stale and the worker is not refreshing them.
    "refresh_work_zones": 30 * 60,
    # DC's closures (v0.7.0), every fifteen minutes: past an hour the worker is not
    # refreshing them.
    "refresh_dc_closures": 60 * 60,
    # AlertDC (2026-11-12), every minute: past ten minutes sudden closures are going unseen.
    "refresh_alertdc": 10 * 60,
    # The closures on saved routes (v0.7.0), every fifteen minutes: past an hour riders'
    # My routes are not being told of new closures.
    "check_saved_route_closures": 60 * 60,
    # The closure agent (v0.31.0), every hour: past three hours its undated closures are
    # lapsing unextended and new ones go unread.
    "run_closure_agent": 3 * 60 * 60,
    # The re-rate agent (v0.34.0), once a night: past two days it has missed a night's run.
    "run_rerate_agent": 2 * 24 * 60 * 60,
    # Facts changed since rated, against the live map (2026-12-10), once a night: past two days
    # it has missed a night's run, and the re-rate agent's list is stale.
    "check_rated_facts": 2 * 24 * 60 * 60,
    "check_junction_facts": 2 * 24 * 60 * 60,
    # The transit timetables, a tick a night that succeeds without work for two nights after a
    # refresh: eight days is a refresh about ten days old.
    "refresh_transit_schedule": 8 * 24 * 60 * 60,
    # The zoomed-out stress tiles, every hour but one: past four hours edits are not reaching them.
    "redraw_far_tiles": 4 * 60 * 60,
    # The other missing stress tiles, every minute: past four hours none is being drawn ahead.
    "draw_missing_tiles": 4 * 60 * 60,
}

# How long a run row is kept. The five-minute tasks alone write about 105,000
# rows a year into a table nothing ever pruned, and the rows are read by exactly
# one question - "has this task succeeded lately" - which needs the newest row
# and no other. Thirty days is what the plan retains request logs for, and it is
# long enough that the morning after a bad week still has the history in it.
RUN_ROW_RETENTION_S = 30 * 24 * 60 * 60

# Finished Procrastinate jobs and their events, same reasoning and same number.
# Only terminal jobs are pruned: a row still `todo` or `doing` is live state the
# worker owns, whatever its age.
JOB_ROW_RETENTION_S = RUN_ROW_RETENTION_S
TERMINAL_JOB_STATUSES = ("succeeded", "failed", "cancelled", "aborted")


@contextmanager
def record(task: str) -> Iterator[ScheduledRun]:
    """Open a run row, close it on the way out, and let the error through.

    The failure is re-raised rather than swallowed: Procrastinate's own retry and
    dead-job handling are what should see it. This row is for the alert that
    notices nothing has succeeded lately, which is a different question from
    whether this attempt failed.

    What the row records about the failure is `failure_detail`, not `str`: the
    notes a failure carries are where this project puts the sentences an
    operator has to act on, and `str` drops them.
    """
    run = ScheduledRun.objects.create(task=task, started_at=timezone.now())
    try:
        yield run
    except Exception as error:
        run.finished_at = timezone.now()
        run.succeeded = False
        run.detail = failure_detail(error)[:4000]
        run.save(update_fields=["finished_at", "succeeded", "detail"])
        logger.exception("scheduled task %s failed", task)
        raise
    run.finished_at = timezone.now()
    run.succeeded = True
    run.save(update_fields=["finished_at", "succeeded", "detail"])


# How the pieces of a failure are separated in a run row's detail. Visible in
# the admin's table cell, where a newline would collapse into a space and the
# note would read as part of the message it is about.
DETAIL_SEPARATOR = " | "


def failure_detail(error: BaseException) -> str:
    """`Type: message`, plus every note attached anywhere down the cause chain.

    The notes are the point. `pipeline.promotion` reports what a failed undo
    could not put back with `BaseException.add_note` - "the swap's undo could
    not restore standard's tile links" - on the error it is re-raising, because
    the caller classifies on that error and a report about the undo is not what
    it classifies on. The run row then wrote `str(error)`, which does not
    include notes, so the one sentence saying this deployment is half-restored
    existed only in the container's log: not on the operations page, not in the
    detail column, not in anything an operator reads after the fact.

    The walk is over `__cause__` rather than the error alone, because by the
    time a rebuild failure reaches this context manager it has been wrapped
    twice - the note is on the error `run_rebuild` caught, that is
    `RebuildFailed.cause`, and `RebuildFailed` is in turn `RebuildAbandoned`'s
    cause. Every one of those links is an explicit `raise ... from ...`, so
    `__cause__` is the chain the code actually built; `__context__` is not
    followed, since that would drag in whatever unrelated exception happened to
    be in flight.

    Bounded by the caller's slice, and duplicate notes are dropped: the same
    sentence attached at two levels is one fact.
    """
    parts = [f"{type(error).__name__}: {error}"]
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        for note in getattr(current, "__notes__", ()):
            if note not in parts:
                parts.append(note)
        current = current.__cause__
    return DETAIL_SEPARATOR.join(parts)


def last_success(task: str):
    """The most recent successful run of a task, or None."""
    return ScheduledRun.objects.filter(task=task, succeeded=True).order_by("-started_at").first()


# The detail of the row a paused weekly rebuild writes (OWNER-DECISIONS 355). Neither a
# success nor a failure: the release re-check's S-A found that writing nothing let the
# rebuild go stale and alert eight days into a pause the owner asked for.
PAUSED_DETAIL = "paused (WEEKLY_REBUILD_PAUSED)"


def record_paused(task: str) -> ScheduledRun:
    """Write the row a paused tick leaves: finished at once, not a success, and its
    detail `PAUSED_DETAIL`, which `paused_run` reads."""
    now = timezone.now()
    return ScheduledRun.objects.create(
        task=task, started_at=now, finished_at=now, succeeded=False, detail=PAUSED_DETAIL
    )


def paused_by_setting(task: str) -> bool:
    """True for `weekly_rebuild` while WEEKLY_REBUILD_PAUSED is set (355).

    The setting itself, not only the rows its ticks write: a deployment with no
    rebuild worker (the beta) never runs the queued tick, so no paused row is ever
    written and the rebuild went stale eight days into a pause the owner set. A
    stopped worker is still named by the heartbeat's ten-minute window."""
    from django.conf import settings

    return task == "weekly_rebuild" and bool(getattr(settings, "WEEKLY_REBUILD_PAUSED", False))


def paused_run(task: str, window_s: float, now=None):
    """The newest run row of `task` if it is a pause that is inside the task's window,
    else None. A pause counts only while its ticks keep coming: a worker that stopped
    ticking during a pause is stale again a window after the last paused tick (once
    the setting is cleared; while it is set, `paused_by_setting` holds)."""
    now = now or timezone.now()
    row = ScheduledRun.objects.filter(task=task).order_by("-started_at").first()
    if row is None or row.detail != PAUSED_DETAIL:
        return None
    return row if (now - row.started_at).total_seconds() < window_s else None


def paused_task_details(now=None) -> list[dict]:
    """The tasks that are paused rather than stale (only `weekly_rebuild` can be, 355),
    for `check_operations` and the operations page to report as paused, not as an alert."""
    now = now or timezone.now()
    out = []
    for task, window in STALE_AFTER.items():
        row = paused_run(task, window, now)
        if row is not None or paused_by_setting(task):
            run = last_success(task)
            if row is None:
                row = (
                    ScheduledRun.objects.filter(task=task, detail=PAUSED_DETAIL)
                    .order_by("-started_at")
                    .first()
                )
            out.append(
                {
                    "task": task,
                    "paused_at": None if row is None else row.started_at,
                    "last_success_at": None if run is None else run.started_at,
                }
            )
    return out


def first_run_at():
    """When this deployment first recorded a scheduled run, or None.

    The oldest `ScheduledRun` row of any task and any outcome. It is half of
    `deployment_epoch`, and the half that only exists once something has run.
    """
    row = ScheduledRun.objects.order_by("started_at").first()
    return None if row is None else row.started_at


def migrations_applied_at():
    """When this deployment last applied a migration, or None.

    `MAX(django_migrations.applied)`, which is written by `migrate` and by
    nothing else. Every deployment procedure in docs/DEPLOYMENT.md runs
    `migrate` before it starts a worker, so this row exists on a stack where no
    job has ever been dequeued - which is the case the run-row epoch could not
    see. Nothing in this project prunes `django_migrations`, so unlike the run
    rows it does not move once written.

    Read with SQL rather than through `MigrationRecorder`, which would build a
    model and a table check on a path that runs on every alert tick.
    """
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT MAX(applied) FROM django_migrations")
        row = cursor.fetchone()
    return None if row is None else row[0]


def deployment_epoch():
    """The moment every never-succeeded task's window is measured from.

    The earlier of the deployment's first run row and its last migration, and
    None only when there is neither - which on a database Django can read
    cannot happen, because `migrate` is what created the table this query runs
    against.

    Two reasons it is not `first_run_at` alone, and both are outages the old
    predicate reported as "ok":

    - **A worker that never dequeued anything writes no run row at all.** A
      `--queues` typo, a crash loop, a maintenance container that never came
      up: jobs pile up `todo`, no row is ever written, `first_run_at` is None,
      and with no epoch nothing is ever stale. `check_operations` printed "ok"
      for ever on a deployment whose scheduler had never run once - the exact
      deployment the ten-minute heartbeat alert exists for. The migration row
      exists from the first `migrate`, so the heartbeat's window starts when the
      deployment does rather than when its first job finishes.
    - **The run-row epoch drifts.** `prune_run_rows` keeps the newest row per
      task and drops the rest past `RUN_ROW_RETENTION_S`, so on a deployment
      older than that retention `first_run_at` is not "when this stack started
      running", it is "thirty days ago", and it walks forward every night. The
      migration timestamp is written once and pruned by nothing, so taking the
      earlier of the two pins the epoch to it on any deployment older than the
      retention and the alert's own reference stops moving.

    A fresh deployment still does not page in its first minute: `migrate` ran a
    moment ago, no run row is older, so the epoch is a moment ago and every
    window is still open. A task *newly added* to an old deployment is measured
    from its own first sighting instead (`first_seen_at`).
    """
    candidates = [moment for moment in (first_run_at(), migrations_applied_at()) if moment]
    return min(candidates) if candidates else None


def scheduled_task_names() -> set[str]:
    """The tasks the worker's schedule queues (`@app.periodic`). Imported lazily, like
    `job_budgets`: `config.procrastinate` imports this module back."""
    from config.procrastinate import app

    return {name for name, _ in app.periodic_registry.periodic_tasks}


def first_seen_at(task: str):
    """When `task` was first seen here: its oldest run row or queued job, or None.

    A scheduled task is queued at its first tick, so a task added in a release has
    nothing here until that tick comes (2026-12-23: `refresh_transit_schedule`, new
    that day, was named stale before its first 05:17 run)."""
    from django.db.models import Min
    from procrastinate.contrib.django.models import ProcrastinateEvent

    seen = [
        ScheduledRun.objects.filter(task=task).aggregate(at=Min("started_at"))["at"],
        ProcrastinateEvent.objects.filter(job__task_name=task).aggregate(at=Min("at"))["at"],
    ]
    seen = [moment for moment in seen if moment]
    return min(seen) if seen else None


def stale_tasks(now=None) -> list[str]:
    """Tasks with no success inside their window. What the alert reads."""
    return [entry["task"] for entry in stale_task_details(now)]


def stale_task_details(now=None) -> list[dict]:
    """The same answer with its evidence attached, for the surfaces that show it.

    One predicate, used by both, because two copies of "is this task stale"
    drift: an operations page that disagrees with the alert about which task is
    broken is worse than not having the page.

    Two cases, and the second is the one that used to be wrong:

    - A task that has succeeded is stale once that success is older than its
      window. Unchanged, and it is the whole of the steady-state rule.
    - A task that has never succeeded is stale once its window has elapsed
      *since this deployment's epoch* - not immediately. "Never" and "not yet"
      are the same absence of a row and they are not the same condition: every
      window on this list is measured from a moment, and on a minute-old
      deployment no moment has passed. The old predicate called all five stale
      from the first `up`, so `check_operations` - the documented cron entry -
      exited 1 on a deployment where nothing at all was wrong, and a monitor
      that pages on the first morning of every install is a monitor that gets
      muted.

    The epoch is `deployment_epoch`, and it used to be the first run row alone.
    That reads None on a deployment whose worker never dequeued a single job -
    a `--queues` typo, a crash loop - so nothing was ever stale and this
    function returned an empty list for ever on exactly the outage the
    ten-minute heartbeat window exists to name. See `deployment_epoch` for what
    replaced it and why it does not drift.

    A task whose newest row is a pause inside its window (`paused_run`; the weekly
    rebuild while WEEKLY_REBUILD_PAUSED is set, OWNER-DECISIONS 355) is not stale: it is
    reported as paused by `paused_task_details`, and is stale again a window after its
    last paused tick, so a pause cannot hide a worker that stopped. While the setting is
    set the rebuild is paused whatever its rows say (`paused_by_setting`): the beta runs
    no rebuild worker, so its tick never runs and writes no row.

    A task that has never succeeded is measured from its first sighting (`first_seen_at`),
    so a task added in a release is not stale before its own window has passed; one on
    the schedule and never seen has not had its first tick, and is not stale. The cost: a
    worker still running code without the task never queues it, and nothing says so.

    What this does not do is excuse a task that is never registered at all. The
    windows keep running from the epoch, so a task missing from the worker's
    schedule is stale as soon as its own window has passed - eight days for the
    rebuild, ten minutes for the heartbeat - which is the same lateness any
    other silent failure gets. Nor a deployment where nothing has ever run: every
    task is measured from the epoch there.
    """
    now = now or timezone.now()
    started = deployment_epoch()
    ran_here = first_run_at() is not None
    scheduled = None
    stale = []
    for task, window in STALE_AFTER.items():
        # Paused first (355), so the success/epoch branches below stay one if/else
        # (the ops confirm review: the check sat between them and took their `else`).
        if paused_run(task, window, now) is not None or paused_by_setting(task):
            continue
        run = last_success(task)
        if run is not None:
            age = (now - run.started_at).total_seconds()
            if age < window:
                continue
        else:
            age = None
            seen = first_seen_at(task)
            if seen is None and ran_here:
                if scheduled is None:
                    scheduled = scheduled_task_names()
                if task in scheduled:
                    continue  # its first tick has not come yet
            since = max(filter(None, (seen, started)), default=None)
            if since is None or (now - since).total_seconds() < window:
                continue
        stale.append(
            {
                "task": task,
                "window_s": window,
                "last_success_at": None if run is None else run.started_at,
                "age_s": age,
            }
        )
    return stale


T = TypeVar("T")


class TaskTimedOut(RuntimeError):
    """A scheduled task ran past its budget and was abandoned."""


# How long the caller waits, after cancelling the abandoned thread's query, for
# that thread to unwind and close its own connection properly. Past it the
# caller closes the socket itself. Short because it is only ever paid on the
# timeout path, and long enough for a cancelled statement to raise and a
# `finally` to run.
ABANDON_GRACE_S = 0.5


def run_with_deadline(function: Callable[[], T], timeout_s: float, name: str = "task") -> T:
    """Run a task body with a hard time budget.

    The body runs in its own thread with its own database connection, and the
    caller waits at most `timeout_s`. Past that the caller raises and the job
    fails - which is what lets Procrastinate retry it and the alert see it -
    while the abandoned body is left to finish or die with the process. This is
    the enforcement for the sweep, which is pure Python and SQL and cannot be
    given a subprocess timeout the way the rebuild's binaries can.

    "Left to finish" used to include the connection it had opened. Django's
    connections are per-thread, so the `finally` below runs on the thread that
    owns the connection and is the only place that can close it politely - and
    it does not run at all while the body is still going. A sweep abandoned at
    its deadline therefore sat on a backend for as long as it kept running,
    every five minutes, with up to six copies resident; the suite proved it by
    failing to drop its own test database afterwards.

    So the deadline now reaches into the abandoned thread. `cancel()` is
    PQcancel, which is the one libpq entry point documented as safe to call from
    another thread, and it unblocks a statement in flight so the body raises and
    closes its own connection on the way out. A body blocked in Python rather
    than in the database has nothing to cancel, so after a short grace the caller
    closes the socket itself: an abandoned thread that is going to be killed by
    the process is not a reason to hold a backend open until then.
    """
    from django.db import connections

    outcome: dict[str, object] = {}
    opened: dict[str, object] = {}

    def body() -> None:
        # Bound on this thread, where `connections["default"]` is this thread's
        # own wrapper, so the caller can reach the right one.
        opened["connection"] = connections["default"]
        try:
            outcome["result"] = function()
        except BaseException as error:  # noqa: BLE001 - re-raised on the caller's thread
            outcome["error"] = error
        finally:
            connections["default"].close()

    thread = threading.Thread(target=body, name=f"{name}-deadline", daemon=True)
    thread.start()
    thread.join(timeout_s)
    if thread.is_alive():
        _release_abandoned_connection(opened.get("connection"), thread, name)
        raise TaskTimedOut(f"{name} exceeded its {timeout_s:.0f}s budget and was abandoned")
    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]
    return outcome["result"]  # type: ignore[return-value]


def _release_abandoned_connection(wrapper, thread: threading.Thread, name: str) -> None:
    """Give an abandoned thread's database connection back to the server.

    The close at the end is the one thing here that can take the process with
    it. `close()` is PQfinish, and psycopg 3.3.5 calls it without holding the
    connection's lock, so closing while the abandoned thread is still inside
    libpq - between `PQsendQuery` and `PQgetResult`, which is where a thread
    blocked on a statement sits - frees a `PGconn` another thread is reading:
    a segfault of the whole worker, to reclaim one backend. The grace above is
    half a second, and half a second is a guess about how long a cancelled
    statement takes to raise, not a guarantee.

    So the close is gated on the connection being idle. `transaction_status`
    is read from `PGconn` itself rather than from any bookkeeping of ours, and
    ACTIVE means exactly "a command is in progress on this connection". A
    connection still ACTIVE after the grace is left to the thread's own
    `finally`, which is the only place that can close it safely, and the leak
    is logged by name so an operator reading about a wedged sweep is told the
    backend is still there.
    """
    raw = getattr(wrapper, "connection", None)
    if raw is None or getattr(raw, "closed", False):
        return
    try:
        raw.cancel()
    except Exception:  # noqa: BLE001 - nothing here may replace the timeout
        logger.exception("could not cancel the abandoned %s query", name)
    thread.join(ABANDON_GRACE_S)
    if getattr(raw, "closed", False):
        return
    if _is_busy(raw):
        logger.warning(
            "leaving the abandoned %s connection open: it is still executing a command, "
            "and closing it under the thread that owns it can take the worker down. "
            "One backend stays held until that thread unwinds or the process ends",
            name,
        )
        return
    try:
        raw.close()
    except Exception:  # noqa: BLE001 - same
        logger.exception("could not close the abandoned %s connection", name)


def _is_busy(raw) -> bool:
    """Whether libpq is in the middle of a command on this connection.

    Unreadable counts as busy. Anything that is not a psycopg connection with a
    live `PGconn` behind it is not something to call PQfinish on from another
    thread on a guess: a leaked backend is recoverable and a segfaulted worker
    is not.
    """
    from psycopg import pq

    try:
        return raw.pgconn.transaction_status == pq.TransactionStatus.ACTIVE
    except Exception:  # noqa: BLE001 - see the docstring
        logger.exception("could not read the abandoned connection's transaction status")
        return True


def prune_run_rows(now=None) -> int:
    """Drop run rows past their retention, keeping what the alert reads.

    The newest row per task survives whatever its age, and so does the newest
    *successful* row per task, because those two are the whole of what
    `stale_tasks` looks at. Pruning them would turn a task that has not run for
    a year into a task with no history, which reads the same as a task that has
    never been registered - and a retention policy that erases the alert's own
    reference is worse than no retention at all.
    """
    now = now or timezone.now()
    keep = set(
        ScheduledRun.objects.order_by("task", "-started_at")
        .distinct("task")
        .values_list("id", flat=True)
    )
    keep |= set(
        ScheduledRun.objects.filter(succeeded=True)
        .order_by("task", "-started_at")
        .distinct("task")
        .values_list("id", flat=True)
    )
    cutoff = now - timedelta(seconds=RUN_ROW_RETENTION_S)
    deleted, _ = ScheduledRun.objects.filter(started_at__lt=cutoff).exclude(id__in=keep).delete()
    return deleted


def prune_job_rows(now=None) -> int:
    """Drop finished Procrastinate jobs past their retention, events with them.

    Age is the time of a job's last event rather than `scheduled_at`, which is
    null for anything deferred immediately - the same reading Procrastinate's
    own `delete_old_jobs` takes. Events go by the foreign key's ON DELETE
    CASCADE. A job still referenced by a periodic-defer row is left alone: that
    reference is how the scheduler knows it has already fired this tick, and
    deleting it violates the constraint rather than tidying anything.
    """
    from django.db import connection

    now = now or timezone.now()
    cutoff = now - timedelta(seconds=JOB_ROW_RETENTION_S)
    with connection.cursor() as cursor:
        cursor.execute(
            """
            DELETE FROM procrastinate_jobs
            WHERE id IN (
                SELECT aged.id FROM (
                    SELECT DISTINCT ON (job.id) job.id, job.status, event.at AS latest_at
                      FROM procrastinate_jobs job
                      JOIN procrastinate_events event ON job.id = event.job_id
                     ORDER BY job.id, event.at DESC
                ) AS aged
                WHERE aged.status = ANY(%s::procrastinate_job_status[])
                  AND aged.latest_at < %s
            )
            AND id NOT IN (
                SELECT job_id FROM procrastinate_periodic_defers WHERE job_id IS NOT NULL
            )
            """,
            [list(TERMINAL_JOB_STATUSES), cutoff],
        )
        return cursor.rowcount


# Statuses a job holds while Procrastinate still has work to do with it. The
# queueing lock is not this set: Procrastinate's partial unique index is
# `WHERE status = 'todo'` (procrastinate/sql/schema.sql), so it deduplicates
# *queued* jobs and has no opinion at all about one that is running. Everything
# that wants "is this task in flight" has to ask for both.
IN_FLIGHT_JOB_STATUSES = ("todo", "doing")


def jobs_in_flight(
    task_name: str,
    statuses: tuple[str, ...] = IN_FLIGHT_JOB_STATUSES,
    exclude_id: int | None = None,
) -> list:
    """Jobs of one task that Procrastinate has not finished with, oldest first.

    The one reader of this that matters is the pre-flight in `run_rebuild_now`.
    The command relied on the queueing lock alone and documented it as covering
    "queued or running", which is half true and dangerous in the half that is
    not: with a rebuild `doing`, the index is empty, the second deferral
    succeeds, and when the running job hits a transient failure
    `procrastinate_retry_job` sets it back to `todo` - straight onto the row the
    second deferral put there. The retry becomes a unique violation inside the
    job-finishing path, so a rebuild that should have been retried is a worker
    error instead.

    `exclude_id` is for a caller that is itself one of the jobs being counted.
    """
    from django.db.models import Max
    from procrastinate.contrib.django.models import ProcrastinateJob

    jobs = ProcrastinateJob.objects.filter(task_name=task_name, status__in=list(statuses))
    if exclude_id is not None:
        jobs = jobs.exclude(id=exclude_id)
    return list(jobs.annotate(last_event_at=Max("procrastinateevent__at")).order_by("id"))


def at_work(task_names: tuple[str, ...]) -> str | None:
    """One of these tasks that a live worker is running now, or None. A job whose worker was
    killed stays `doing` (`wedged_jobs`) and does not count."""
    from procrastinate.contrib.django.models import ProcrastinateJob

    from core.management.commands.unwedge_job import STALLED_WORKER_TIMEOUT_S

    alive = timezone.now() - timedelta(seconds=STALLED_WORKER_TIMEOUT_S)
    return (
        ProcrastinateJob.objects.filter(
            task_name__in=task_names, status="doing", worker__last_heartbeat__gte=alive
        )
        .values_list("task_name", flat=True)
        .first()
    )


# A queued rebuild nothing picked up in this long will not start by itself: a rebuild worker takes
# one within seconds, and only another rebuild, itself `doing`, keeps it waiting. Our default.
NEVER_STARTED_AFTER = timedelta(days=1)


def rebuilds_going(now=None) -> list:
    """The rebuilds running or about to, oldest first: not one queued long ago that no worker took,
    which would refuse every spot fix."""
    now = now or timezone.now()
    return [
        job
        for job in jobs_in_flight("weekly_rebuild")
        if job.status != "todo"
        or job.last_event_at is None
        or now - job.last_event_at < NEVER_STARTED_AFTER
    ]


# How long a job may sit in `doing` before it is wedged rather than slow, per
# task, in one place. Every number here is the budget the task enforces on
# itself, so a job that has outlived it is a job whose enforcement did not
# happen - a worker killed mid-run, an abandoned thread, a container OOMed -
# rather than a long one.
#
# The two five-minute tasks enforce no budget of their own; they get the
# maintenance queue's bound, which is what every other task on that queue is
# held to and is 360 times their cadence. Anything not named gets it too.
DEFAULT_JOB_BUDGET_S = 30 * 60


def job_budgets() -> dict[str, float]:
    """The budget table, read from the constants the tasks themselves use.

    Imported lazily and not at module scope: `config.procrastinate` is imported
    at Django app-ready time and imports this module back, inside its task
    bodies.
    """
    from config.procrastinate import BACKUP_TIMEOUT_S, REBUILD_TIMEOUT_S, SWEEP_TIMEOUT_S

    return {
        "weekly_rebuild": REBUILD_TIMEOUT_S,
        "nightly_backup": BACKUP_TIMEOUT_S,
        "membership_sweep": SWEEP_TIMEOUT_S,
        "degraded_guild_sweep": DEFAULT_JOB_BUDGET_S,
        "worker_heartbeat": DEFAULT_JOB_BUDGET_S,
    }


# What an operator does about a wedged job, named here rather than in each
# surface's own string: the page, the command and the runbook must all send the
# operator to the same place, and the whole point of the row is that there is
# something to do about it.
WEDGED_JOB_REMEDY = (
    "if its worker is gone, `manage.py unwedge_job <id>` puts the job back on the queue"
)


def wedged_jobs(now=None) -> list[dict]:
    """Jobs still `doing` long past the budget of the task they are running, or
    whose worker is gone.

    The gap this closes is the one a killed rebuild fell into. Both surfaces
    read `status="failed"`, and a worker that dies mid-job never writes that
    status: the row stays `doing` forever, because the process that would have
    finished it is gone. So a rebuild killed at hour three was on no alert at
    all until `weekly_rebuild` went stale - eight days later - and in the
    meantime the operations page said nothing was wrong while the job holding
    the rebuild queue's only slot was never going to move.

    Age is measured from the job's last event, which for a `doing` job is the
    `started` event Procrastinate writes when it picks the job up. There is no
    `started_at` column to read; `scheduled_at` is the fallback and is null for
    anything deferred immediately, and a job with neither is left alone rather
    than reported on a timestamp that was guessed.

    And a job whose worker is gone is wedged at once, whatever its age: no
    worker row, or one silent for longer than `STALLED_WORKER_TIMEOUT_S`. That
    is the test `unwedge_job` applies before it requeues, so the page and the
    command agree, and a rebuild killed at hour three is on the page at hour
    three - which, with checkpoints, is hours of work an early requeue keeps -
    rather than at hour eight (or 23, with the longest budget).
    """
    from django.db.models import Max
    from procrastinate.contrib.django.models import ProcrastinateJob

    from core.management.commands.unwedge_job import STALLED_WORKER_TIMEOUT_S

    now = now or timezone.now()
    budgets = job_budgets()
    wedged = []
    running = (
        ProcrastinateJob.objects.filter(status="doing")
        .select_related("worker")
        .annotate(last_event_at=Max("procrastinateevent__at"))
        .order_by("id")
    )
    for job in running:
        started = job.last_event_at or job.scheduled_at
        if started is None:
            continue
        budget = budgets.get(job.task_name, DEFAULT_JOB_BUDGET_S)
        age = (now - started).total_seconds()
        worker = job.worker
        worker_gone = (
            worker is None
            or worker.last_heartbeat is None
            or (now - worker.last_heartbeat).total_seconds() > STALLED_WORKER_TIMEOUT_S
        )
        if age >= budget or worker_gone:
            wedged.append(
                {
                    "id": job.id,
                    "task": job.task_name,
                    "queue": job.queue_name,
                    "budget_s": budget,
                    "age_s": age,
                    "started_at": started,
                    # Why it is on the list: "worker gone" is the stronger of the
                    # two, and the one `unwedge_job` will act on straight away.
                    "worker_gone": worker_gone,
                    # Carried on the row rather than composed by each surface,
                    # so the page and the command cannot end up naming
                    # different remedies - and so that a report of a wedged job
                    # is never just a statement that something is broken.
                    "remedy": WEDGED_JOB_REMEDY,
                }
            )
    return wedged


# Maintenance-queue tasks whose dead rows are left for the operator rather than closed by
# `close_orphaned_jobs`: a killed backup is worth running again tonight rather than
# tomorrow, which is a requeue (`requeue_killed_backup` once a night, then `unwedge_job`),
# not a close.
KEEP_ORPHANED_FOR_OPERATOR = frozenset({"nightly_backup"})

# How long a worker must be silent before its jobs are closed automatically: one
# heartbeat-cron interval, ten times the stalled-worker test the alert uses.
ORPHAN_CLOSE_AFTER_S = 5 * 60


def close_orphaned_jobs(now=None) -> list[dict]:
    """Finish, as `aborted`, the maintenance-queue jobs whose worker is gone.

    The rows beta's alert listed for weeks (refresh_dc_closures jobs 16729, 16829,
    17281, "started 2026-10-19"): a `docker compose up -d` that recreated `worker`
    SIGKILLed it at the end of its 60-second grace while a refresh was running, and
    nothing ever writes a terminal status for that job (Wedged jobs, docs/OPERATIONS.md).
    The task itself was fine - the next tick ran it, and nothing on the stale list said
    otherwise - but the dead row stayed `doing` and on every alert, with `unwedge_job`
    as the only way off it, one id at a time.

    Every task on this queue but the backup is periodic and its next tick is the retry
    (`draw_share_preview` is not, and the first fetch of the link draws its picture), so
    a dead run is closed rather than requeued: a requeue would run a tick that is
    days old, and two dead rows of the same task would fight over its queueing lock.
    Closed only when the worker row is missing or silent for `ORPHAN_CLOSE_AFTER_S`,
    wider than the 30 s `wedged_jobs` and `unwedge_job` use: those only list a row for a
    person, and a busy four-slot worker can miss three 10 s beats while its job is alive.
    A job whose worker still beats is a live thread and is left on the wedged list.
    `aborted` rather than `failed`: the job did not fail, its process was taken
    away, and the failed-job alert is for jobs that did.
    """
    from django.db import connection

    from core.audit import record as audit
    from core.models import AuditLogEntry

    now = now or timezone.now()
    silent_since = now - timedelta(seconds=ORPHAN_CLOSE_AFTER_S)
    closed = []
    for entry in wedged_jobs(now):
        if (
            not entry["worker_gone"]
            or entry["queue"] != "maintenance"
            or entry["task"] in KEEP_ORPHANED_FOR_OPERATOR
        ):
            continue
        # Procrastinate's own finish (the worker's), on a row locked first and checked
        # again under the lock: still `doing`, worker row missing or silent long enough.
        # A worker that finished it in the meantime makes the lock's recheck drop the row.
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT procrastinate_finish_job_v1(job.id, 'aborted', false)
                    FROM (
                        SELECT j.id FROM procrastinate_jobs j
                        LEFT JOIN procrastinate_workers w ON w.id = j.worker_id
                        WHERE j.id = %s AND j.status = 'doing'
                          AND (w.id IS NULL OR w.last_heartbeat IS NULL
                               OR w.last_heartbeat < %s)
                        FOR UPDATE OF j
                    ) job
                    """,
                    [entry["id"], silent_since],
                )
                if cursor.fetchone() is None:
                    continue
        except Exception:  # noqa: BLE001 - one row's race must not stop the others
            logger.warning("could not close dead job %s; it stays on the wedged list", entry["id"])
            continue
        audit(
            None,
            "close_orphaned_job",
            "procrastinatejob",
            entry["id"],
            AuditLogEntry.Outcome.ALLOWED,
            detail=(
                f"job {entry['id']} ({entry['task']} on the {entry['queue']} queue) was doing "
                f"with no live worker since {entry['started_at']} and is now aborted"
            ),
        )
        closed.append(entry)
    return closed


# A nightly backup killed mid-dump (the worker OOM-killed at 07:00:36 on 2026-12-23) left a
# whole day with no dump. Two answers, both our defaults and unmeasured: `check_operations` says
# so once the dump is 45 minutes late, and the heartbeat requeues a killed one once a night
# while it is under two hours late (09:00 UTC for the 07:00 backup).
BACKUP_MISSING_AFTER = timedelta(minutes=45)
BACKUP_REQUEUE_WITHIN = timedelta(hours=2)
BACKUP_REQUEUE_ACTION = "requeue_killed_backup"


def backup_tick(now=None, late_by: timedelta = timedelta(0)):
    """The newest `NIGHTLY_BACKUP_CRON` time (UTC) at least `late_by` before `now`."""
    from datetime import UTC

    from config.procrastinate import NIGHTLY_BACKUP_CRON

    minute, hour = (int(part) for part in NIGHTLY_BACKUP_CRON.split()[:2])
    now = (now or timezone.now()).astimezone(UTC)
    tick = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return tick - timedelta(days=1) if tick > now - late_by else tick


def backup_succeeded_since(tick) -> bool:
    return ScheduledRun.objects.filter(
        task="nightly_backup", succeeded=True, started_at__gte=tick
    ).exists()


def missing_backup(now=None):
    """The backup time (UTC) with no successful nightly_backup since, once it is
    `BACKUP_MISSING_AFTER` late; None when one has succeeded or the deployment is newer."""
    tick = backup_tick(now, BACKUP_MISSING_AFTER)
    epoch = deployment_epoch()
    if epoch is None or epoch > tick or backup_succeeded_since(tick):
        return None
    return tick


def requeue_killed_backup(now=None) -> dict | None:
    """Put tonight's killed nightly_backup back on the queue, once; returns its row.

    Only a job started since tonight's backup time whose worker is missing or silent for
    `ORPHAN_CLOSE_AFTER_S` (checked again under a row lock), inside `BACKUP_REQUEUE_WITHIN`,
    while no backup has succeeded since and no requeue (this one's or `unwedge_job`'s) is
    audited since. A second death is left on the wedged list for the operator.
    """
    from django.db import connection, transaction

    from core.audit import record as audit
    from core.models import AuditLogEntry

    now = now or timezone.now()
    tick = backup_tick(now)
    if now - tick >= BACKUP_REQUEUE_WITHIN or backup_succeeded_since(tick):
        return None
    if (
        AuditLogEntry.objects.filter(
            at__gte=tick, model="procrastinatejob", detail__contains="nightly_backup"
        )
        .filter(action__in=[BACKUP_REQUEUE_ACTION, "unwedge_job"])
        .exists()
    ):
        return None
    silent_since = now - timedelta(seconds=ORPHAN_CLOSE_AFTER_S)
    for entry in wedged_jobs(now):
        if entry["task"] != "nightly_backup" or not entry["worker_gone"]:
            continue
        if entry["started_at"] < tick:
            continue
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT j.id FROM procrastinate_jobs j
                    LEFT JOIN procrastinate_workers w ON w.id = j.worker_id
                    WHERE j.id = %s AND j.status = 'doing' AND NOT j.abort_requested
                      AND (w.id IS NULL OR w.last_heartbeat IS NULL
                           OR w.last_heartbeat < %s)
                      AND NOT EXISTS (
                          SELECT 1 FROM procrastinate_jobs q
                          WHERE q.queueing_lock = j.queueing_lock AND q.status = 'todo')
                    FOR UPDATE OF j
                    """,
                    [entry["id"], silent_since],
                )
                if cursor.fetchone() is None:
                    continue
                cursor.execute(
                    "SELECT procrastinate_retry_job_v2(%s, %s, NULL, NULL, NULL)",
                    [entry["id"], now],
                )
                # In the same transaction: the audit row is the "once", so no requeue without it.
                audit(
                    None,
                    BACKUP_REQUEUE_ACTION,
                    "procrastinatejob",
                    entry["id"],
                    AuditLogEntry.Outcome.ALLOWED,
                    detail=(
                        f"job {entry['id']} (nightly_backup) was doing with no live worker "
                        f"since {entry['started_at']} and is queued again, once tonight"
                    ),
                )
        except Exception:  # noqa: BLE001 - left on the wedged list for the operator
            logger.warning("could not requeue killed backup %s", entry["id"])
            continue
        return entry
    return None


def _failed_job_rows(current: bool):
    """Failed jobs; with `current`, only those whose task has not succeeded since.

    A periodic task's next tick is its retry, so a failure it has succeeded after
    is history: the operations page still lists it, the alert does not (2026-12-23:
    eight old `refresh_dc_closures` failures in an alert about a lost backup)."""
    from django.db.models import Exists, OuterRef, Subquery
    from procrastinate.contrib.django.models import ProcrastinateEvent, ProcrastinateJob

    rows = ProcrastinateJob.objects.filter(status="failed")
    if not current:
        return rows
    failed_at = ProcrastinateEvent.objects.filter(job=OuterRef("pk")).order_by("-at").values("at")
    later = ScheduledRun.objects.filter(
        task=OuterRef("task_name"), succeeded=True, started_at__gt=OuterRef("failed_at")
    )
    return rows.annotate(failed_at=Subquery(failed_at[:1])).exclude(Exists(later))


def failed_job_count(current: bool = False) -> int:
    """How many jobs are in a failed state, not how many are being shown.

    `failed_jobs` truncates, and a surface that reports the length of a
    truncated list reports its own limit: with 25 shown of 400 failed jobs the
    alert said "25 failed job(s)" every time, which reads as a number that has
    stopped moving.
    """
    return _failed_job_rows(current).count()


def failed_jobs(limit: int = 50, current: bool = False):
    """Recent Procrastinate jobs in a failed state, newest first.

    The plan's "failed jobs appear on an admin page and alert after the final
    retry": a job that has exhausted its retries is left `failed` by the worker,
    and until something displays that, the only record of a job that died five
    times is a log line nobody is reading.

    Annotated with the time of its last event, because a job row carries no
    timestamp of its own other than `scheduled_at`, which is null for anything
    deferred immediately - so "when did this fail" is otherwise unanswerable
    from the row an operator is looking at.
    """
    from django.db.models import Max

    return list(
        _failed_job_rows(current)
        .annotate(last_event_at=Max("procrastinateevent__at"))
        .order_by("-id")[:limit]
    )


# What `disk_headroom` found, as a word rather than as the presence or absence
# of a dict. The three are not two: "there is room", "there is not enough room"
# and "this container cannot see the volume at all" are different answers, and
# the last one used to be reported as the first.
DISK_OK = "ok"
DISK_SHORT = "short"
DISK_UNMEASURED = "unmeasured"


def disk_headroom(disk_usage=None) -> dict:
    """The tiles volume, measured where the rebuild's own gate measures it.

    The fourth thing the alerts watch, and the one that used to be reported by
    nothing until it was already a refusal. `pipeline.tiles.check_disk_gate` is
    a hard gate: a rebuild that cannot fit a second full tile set beside the
    served one, without taking the volume past `DISK_GATE_FRACTION`, does not
    start at all - and the only remedy it offers is "grow the volume, which is
    an online resize". An operator who learns that from a failed Tuesday
    rebuild learns it a week late, on a volume that also carries `PGDATA` and
    the nightly dumps.

    So this measures the same two things the gate does, minus the part that
    cannot be known cheaply. The gate reserves `max(current tile set + four
    times the source extract, REBUILD_MIN_FREE_BYTES)`; walking the tile tree
    on every alert tick is not something to do from a health probe, so what is
    checked here is the floor alone:

    - free space below `REBUILD_MIN_FREE_BYTES`, and
    - the volume already past `DISK_GATE_FRACTION` full once that floor is
      added to what is used.

    Both are weaker than the gate by construction - the gate's reservation is
    never smaller than the floor - so this is the alert that fires *before* the
    refusal rather than with it.

    The return is always a dict and its `status` is the whole answer. It used
    to be a dict or None, "None" meaning "nothing to say", and the surfaces
    turned that into "the tiles volume has room for the next rebuild" - a
    positive claim about a filesystem the container may never have mounted.
    `settings.TILES_DIR` is `DATA_ROOT / "tiles"` and `DATA_ROOT` falls back to
    a path inside the image, so in a container with no data volume the
    directory simply does not exist; the probe used to walk up to the nearest
    existing ancestor, land on `/`, measure the container's own root
    filesystem, find it roomy and report that the tiles volume was fine. The
    number was about the wrong filesystem and the reassurance was about no
    filesystem at all.

    So the walk is gone and its case is named instead: `DISK_UNMEASURED` when
    `TILES_DIR` itself is not there, carrying the path that is missing, and
    `DISK_OK` / `DISK_SHORT` carry the path that was measured and what was
    found on it. Nothing infers the volume's state from the shape of this
    value any more, and no surface can say "there is room" without a free-byte
    figure and the path it came from beside it.
    """
    import shutil
    from pathlib import Path

    from django.conf import settings

    disk_usage = disk_usage or shutil.disk_usage
    tiles_dir = Path(settings.TILES_DIR)
    # Paused (355), no rebuild is coming to reserve the floor: a plain free-space check,
    # the volume past the gate fraction as it stands.
    minimum_free = 0 if paused_by_setting("weekly_rebuild") else settings.REBUILD_MIN_FREE_BYTES
    fraction = settings.DISK_GATE_FRACTION
    if not tiles_dir.exists():
        return {
            "status": DISK_UNMEASURED,
            "alert": True,
            "tiles_dir": str(tiles_dir),
            "path": None,
            "minimum_free_bytes": minimum_free,
            "fraction": fraction,
            "fraction_pct": fraction * 100,
        }
    usage = disk_usage(str(tiles_dir))
    fraction_after = (usage.used + minimum_free) / usage.total if usage.total else 1.0
    short = usage.free < minimum_free or fraction_after > fraction
    return {
        "status": DISK_SHORT if short else DISK_OK,
        "alert": short,
        "tiles_dir": str(tiles_dir),
        "path": str(tiles_dir),
        "free_bytes": usage.free,
        "total_bytes": usage.total,
        "minimum_free_bytes": minimum_free,
        "fraction": fraction,
        "fraction_after": fraction_after,
        # Percentages as well as ratios, because the template renders these and
        # Django's `floatformat` cannot turn 0.8 into 80 without arithmetic in
        # the page. One conversion, in the one place that knows what the
        # numbers mean.
        "fraction_pct": fraction * 100,
        "fraction_after_pct": fraction_after * 100,
    }


def unmeasured_disk_message(headroom: dict) -> str:
    """What a container that cannot see the volume says, in one place.

    Written here rather than in each surface: the page and the command must
    name the same missing path and offer the same remedy, and this is the
    sentence that replaced a reassurance.
    """
    return (
        f"not measured: {headroom['tiles_dir']} is not present in this container, so the "
        "free space the rebuild's disk gate will refuse on was not checked. Run this "
        "where the tiles volume is mounted, or mount it here."
    )
