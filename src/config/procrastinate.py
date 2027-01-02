"""The worker app and its periodic tasks.

Procrastinate runs jobs in PostgreSQL rather than in a broker, which is why
there is no Redis in the stack: one durable store, one backup, one restore.

The app is Procrastinate's Django integration rather than a bare App with its
own connector. Three things follow from that, and the first version had none
of them: the worker's schema arrives through `migrate` like every other table
(the bare App had no schema step anywhere, and `procrastinate schema --apply`
cannot upgrade one that exists); the worker process is `manage.py procrastinate
worker`, which sets Django up before a task runs (the bare CLI never did, so
every task raised AppRegistryNotReady); and the job tables are readable through
the ORM, which is what the plan's failed-jobs admin page needs. Tasks register
on the integration's app through PROCRASTINATE_IMPORT_PATHS naming this module.

Every periodic task here writes a success row that an alert reads, rather than
relying on the absence of an error. A job that never ran produces no error at
all, and the failure modes that matter most here - a rebuild that stopped
running, a backup that stopped being taken - are exactly that shape.
"""

from __future__ import annotations

import os
import re
import time
from contextlib import suppress
from datetime import timedelta
from pathlib import Path

from django.conf import settings as django_settings
from procrastinate import RetryStrategy
from procrastinate.contrib.django import app
from procrastinate.exceptions import JobAborted

# Standard library only (no ORM), so safe at app-ready time, unlike the lazy imports below.
from pipeline.variants import RESTART_OFFROAD_ROUTER, RESTART_ROUTERS

# Cron schedules. The rebuild runs in a low-traffic window because it takes half
# the host's cores and widens the latency alerts while it does.
WEEKLY_REBUILD_CRON = "0 8 * * 2"  # Tuesday 08:00 UTC, early morning local
NIGHTLY_BACKUP_CRON = "0 7 * * *"
MEMBERSHIP_SWEEP_CRON = "0 */6 * * *"
# The degraded-guild mark is bounded by GATEWAY_ALERT_AFTER, five minutes, so it
# runs on that cadence rather than with the six-hourly sweep. A guild marked an
# hour late carries an hour of stale grants that the plan's one number - 72 hours
# from the alert - does not allow for.
DEGRADED_GUILD_SWEEP_CRON = "*/5 * * * *"

# How long each may run before it is considered stuck. The rebuild's ceiling is
# longer than its expected duration but shorter than the eight days after which
# the "no rebuild completed" alert fires, so a hung rebuild is caught by its own
# timeout rather than by the weekly alarm. Enforced: the rebuild hands its
# deadline to every binary it runs and checks it between stages; the sweep runs
# under core.runs.run_with_deadline.
#
# Eight hours by default, not the plan's original six: the fourth graph (the weekend twin,
# PUBLIC-DIALS) adds about 25 minutes to a quiet run and far more to a loaded
# one, and a six-hour run had already failed on its budget with three. The
# owner, 2026-09-28, asked "Raise the limit to 8 hours?": "Yes, 8 hours
# (Recommended)" (PLAN.md, Owner amendments).
#
# A setting since OWNER-DECISIONS 459b: `REBUILD_TIMEOUT_S` in the environment
# (config.settings: at least a minute, at most 23 hours so that a scheduled 08:00 UTC
# rebuild ends before the 07:00 UTC backup). A value outside that is the default here
# and in every other service, and `weekly_rebuild` refuses to start with it. The budget
# is per attempt: a retry that resumed from a checkpoint (459a) gets all of it again.
REBUILD_TIMEOUT_S = django_settings.REBUILD_TIMEOUT_S
SWEEP_TIMEOUT_S = 30 * 60
# The backup's ceiling, and it is the maintenance queue's bound rather than the
# backup's own convenience. `pg_dump` had no timeout at all, and the maintenance
# worker is one slot (`--concurrency` defaults to 1), so a dump blocked on a
# lock or a stalled write held that slot for as long as the process lived -
# forever, in the case the timeout exists for - while every five-minute
# degraded-guild tick under it was dropped, because Procrastinate skips a
# periodic job whose previous one is still queued or locked.
#
# Thirty minutes rather than a number derived from the dump: it is the bound the
# membership sweep already puts on the same slot, so the queue's worst case is
# unchanged by the backup existing, and a `pg_dump -Fc` of this database is
# minutes, so half an hour is a wedged process rather than a slow night. What
# this does not do on its own is restore the five-minute bound: a tick that
# falls inside a legitimate 20-minute dump is still dropped. Only a second slot
# does that, and the slot count lives in compose - see docs/OPERATIONS.md.
BACKUP_TIMEOUT_S = 30 * 60

# The worker's own heartbeat, as a periodic task that writes a run row. The plan
# alerts on "worker heartbeat silent for 10 minutes", and the cheapest honest
# form of that here is the same shape as every other alert in this file: a row
# whose absence `core.runs.stale_tasks` reports. Five minutes so that ten is two
# missed ticks rather than one.
WORKER_HEARTBEAT_CRON = "*/5 * * * *"

# The live work-zone feeds (FOLLOWUP-WORKZONES): about every five minutes, as 346 asks
# of VDOT's feed ("without overburdening the feed"). Maryland's refreshes every minute;
# five is enough for zones that last hours or days.
WORK_ZONES_CRON = "*/5 * * * *"
# Each feed has three tries of 20 s; two feeds. Well inside the queue's thirty minutes.
WORK_ZONES_TIMEOUT_S = 5 * 60

# DC's closures (v0.7.0 plan, "DC closures source"): every fifteen minutes, each source read
# when it is due (AlertDC and MPD every 15 min, NPS every 30, DDOT's permits every hour;
# `core.closure_sources.EVERY_S`). Placing new permits and advisories asks the database,
# Photon and the router. The refresh stops starting work after
# `core.closure_sources.REFRESH_BUDGET_S` (5 minutes); this hard deadline is the backstop, so
# the task holds a maintenance slot at most 6 of every 15 minutes (it was 12).
DC_CLOSURES_CRON = "*/15 * * * *"
DC_CLOSURES_TIMEOUT_S = 6 * 60
# AlertDC alone, every minute, read only where its page changed (Stephen 2026-11-12:
# core.closure_sources.refresh_fast). Its own budget is 45 seconds; this is the backstop.
ALERTDC_CRON = "* * * * *"
ALERTDC_TIMEOUT_S = 55

# The closure agent (v0.31.0, core.closure_agent): every hour, day and night (the owner,
# 2026-11-28: "why not 1 hr", "Plenty of people ride then"), at 23 past so it misses the
# quarter-hour closures' refresh and stays 18 minutes from the re-rate agent's 07:41: the two
# share a token file that takes one exchange a 10-minute refresh (core.junction_batch). Its
# pages, Claude's reading and the map look-ups are budgeted well inside this deadline.
CLOSURE_AGENT_CRON = "23 * * * *"
CLOSURE_AGENT_TIMEOUT_S = 15 * 60

# The re-rate agent (v0.34.0, core.rerate_agent): once a night, 07:41 UTC (2:41 AM in
# Washington in winter), when the closure agent and the riders are quiet. Its own budget is
# `core.rerate_agent.BUDGET_S`; this is the backstop.
RERATE_AGENT_CRON = "41 7 * * *"
RERATE_AGENT_TIMEOUT_S = 55 * 60

# Facts changed since rated, checked against the live map (core.rated_facts_live; the owner,
# 2026-12-10): once a night, 06:05 UTC, done before the 07:00 UTC backup (it ran beside it at
# 07:11 until 2026-12-23) and before the re-rate agent reads the list at 07:41.
RATED_FACTS_CHECK_CRON = "5 6 * * *"
RATED_FACTS_CHECK_TIMEOUT_S = 20 * 60
# The rated junctions' facts check (core.junction_rated_facts; 2026-12-10): some 760,000
# junctions, after the roads' check and the re-rate agent, with a budget of its own (our
# defaults, unmeasured: time it on the first night).
JUNCTION_FACTS_CHECK_CRON = "51 8 * * *"
JUNCTION_FACTS_CHECK_TIMEOUT_S = 45 * 60

# The transit timetables (core.transit_refresh): once a night, 05:17 UTC (just after midnight in
# Washington), where a tick does the work only if the last refresh is three days old. Over before
# the facts check at 06:05 and the backup at 07:00. The refresh starts no feed after 15 minutes
# (`BUDGET_S` there); this is the backstop.
TRANSIT_REFRESH_CRON = "17 5 * * *"
TRANSIT_REFRESH_TIMEOUT_S = 28 * 60

# The zoomed-out stress tiles a road edit left behind, or that are missing (core.far_tiles): every
# hour at 53 past, but not just before the 07:00 backup. An hour with none due reads nothing. Our
# defaults, unmeasured on the beta.
FAR_TILES_CRON = "53 0-5,7-23 * * *"
FAR_TILES_BUDGET_S = 15 * 60
FAR_TILES_TIMEOUT_S = 20 * 60

# The stress tiles from z12 that are missing (core.tile_cache.resume): a slice a minute, and next
# to nothing once all are there. Inside the worker's 60 s stop grace (compose.yaml), so a deploy
# seldom cuts one off. Not while one of these runs: they are as heavy, or take the whole table.
DRAW_MISSING_CRON = "* * * * *"
DRAW_MISSING_BUDGET_S = 45
DRAW_MISSING_TIMEOUT_S = 2 * 60
DRAW_MISSING_GIVES_WAY_TO = (
    "weekly_rebuild",
    "nightly_backup",
    "run_rerate_agent",
    "check_rated_facts",
    "check_junction_facts",
    "refresh_transit_schedule",
    "redraw_far_tiles",
)

# The closures on riders' saved routes (v0.7.0 closures; core.saved_route_alerts): every fifteen
# minutes, seven minutes after the closures' refresh, so it reads what that refresh stored.
SAVED_ROUTE_CLOSURES_CRON = "7-59/15 * * * *"
SAVED_ROUTE_CLOSURES_TIMEOUT_S = 5 * 60

# The plan's job rule: retried with exponential backoff, up to five times.
# Procrastinate counts an attempt when a run finishes or is scheduled for
# retry, after the retry decision, so the first failure is judged at
# attempts=0 and the sixth at attempts=5, where max_attempts stops it: one run
# and five retries. The wait before retry n is exponential_wait ** n seconds -
# 6 s, 36 s, 3.6 min, 22 min, 2.2 h - so a transient failure (a database
# restart, a download that dropped) is retried within seconds and a persistent
# one is out of retries within three hours, when the alert can name it.
RETRY = RetryStrategy(max_attempts=5, exponential_wait=6)

# Tables whose data is excluded from the nightly dump. The membership cache
# because who organizes with whom is the sensitive part of this deployment and
# it is rebuildable from the bot's backfill; the session tables (the app's own and
# Django's, which holds the cookie's key) because a dump that sits on disk for
# months must not carry live sessions. The rate-limit
# table because it keys on client addresses, which PLAN's Privacy and retention
# drops within 30 days, and a dump outlives that; its counts are worthless after
# a restore anyway.
BACKUP_EXCLUDED_TABLES = (
    "cached_membership",
    "app_session",
    "django_session",
    "rate_limit_window",
    "stress_tile_cache",
    "bikeshare_feed_cache",
    # Salted daily hashes of signed-out suggesters' addresses, v0.7.0: kept 24 hours.
    "signed_out_send",
    # Survey spots' one-answer-a-day codes and each day's salt (core.survey_spots): kept until
    # their day is over, so never in a dump that outlives it.
    "survey_answer_code",
    "survey_day_salt",
    # Riders' Garmin tokens (core.models.GarminLink): encrypted, and still a credential; a restore
    # asks riders to connect again rather than keeping a week of them in every dump.
    "garmin_link",
    # Riders' Wahoo tokens (core.models.WahooLink), for the same reason.
    "wahoo_link",
)

# How many dumps stay on the data volume. This task sends them nowhere (on the beta
# scripts/beta/backup-s3.sh copies each to S3, and can be set to delete the older ones here
# once S3 has them), and they land on the
# volume the rebuild's disk gate measures, so an unbounded series of them would
# eventually refuse every rebuild with "grow the volume" as the only remedy.
# Seven: a week of nightly dumps, so corruption noticed over a weekend still has
# a local copy to restore from, at a bounded cost in gigabytes rather than a
# year's worth.
BACKUP_KEEP = 7
# And none older than this, whatever the count: the privacy page and the delete-account page
# promise that deleted data leaves the backups within a week (core.privacy_policy,
# core.account_deletion.KEPT). The count alone does not keep that promise, because a night
# whose dump fails prunes nothing to make room, so a week of failed dumps kept the old ones
# for as long as the failures lasted. Six and a half days rather than seven so that a run
# that starts late one night and on time a week later still drops the week-old dump. The
# newest dump is kept whatever its age (pipeline.retention.prune_backups), and the plain
# pre-update dumps in the same folder to SNAPSHOT_MAX_AGE (prune_snapshots).
BACKUP_MAX_AGE = timedelta(days=6, hours=12)
# The plain pre-update dumps in the same folder, at the nightly sweep. They are taken at any
# hour, not at the dump's 07:00, and are otherwise pruned only when the next one is written, so
# the sweep, once a day, drops them a day early: one that turns six days old just after a sweep
# goes at the next, under seven days old, as the privacy page promises.
SNAPSHOT_MAX_AGE = timedelta(days=6)


class RebuildAbandoned(RuntimeError):
    """A rebuild failed for a reason a retry cannot fix, and is not retried.

    Validation, missing reference data, the disk gate and a stage with no
    handler are all the same on the fifth attempt as on the first; retrying
    them is thirty hours of CPU for the same alert. Only a failure whose cause
    is not one of these - a database hiccup, a download that dropped - goes
    back to Procrastinate as a plain RebuildFailed and is retried.
    """


# What a finished swap leaves the operator to do, in one place because it is
# said twice - once in the success detail and once in the message a failure
# after the swap is abandoned with - and the two must not drift. The abandoned
# message used to say "the new build is being served", which is the one thing
# that is not true until somebody restarts the routers: the schema swap is
# instant, the tile directories are not, so an operator reading that alert
# concluded there was nothing to do and left three routers serving last week's
# graph against this week's segment rows.
ROUTER_RESTART_NOTICE = (
    f"The routers serve the previous build until they are restarted: `{RESTART_ROUTERS}`; "
    "where the off-road router runs (compose profile `offroad`), also "
    f"`{RESTART_OFFROAD_ROUTER}`."
)

# What a job killed after its swap left undone, for the two places that refuse to
# run it again (the rebuild's own start and `unwedge_job`).
AFTER_SWAP_BY_HAND = (
    "What it had left to do after the swap is finished by hand: "
    "`manage.py predraw_stress_tiles` draws the stress tiles, and next week's rebuild "
    "writes the next drift report."
)


class RebuildAlreadyRunning(JobAborted):
    """Another `weekly_rebuild` job is already `doing`, so this one will not start.

    Not retried: the reason this job cannot run is that another one is running,
    and by the time a retry came round the thing to do would be to look at that
    one rather than to start a third. `RebuildAbandoned` carries the same
    meaning for every other terminal cause; this is a class of its own so that
    the message reads as what it is - and so that the job lands in a status
    that reads as what it is.

    That is what `JobAborted` buys, and it is not cosmetic. A task body that
    raises anything else is finished `failed` by the worker
    (`procrastinate.worker.Worker._process_job`), and `failed` is what both
    alert surfaces count: a Tuesday tick that correctly declined to start a
    second rebuild left a failed job on the operations page and a non-zero
    `check_operations` for the thirty days `prune_job_rows` keeps it, with
    nothing an operator could do to clear it and nothing wrong. `JobAborted`
    finishes the job `aborted` instead - a terminal status, pruned on the same
    schedule, counted by neither alert - and the worker deliberately computes no
    retry decision for it, so "not retried" is the class's own doing rather than
    a line in the retry strategy.
    """


def rebuild_max_attempts() -> int | None:
    """`REBUILD_MAX_ATTEMPTS`, the most runs one rebuild job gets, the first among them
    (the cloud box sets 2: one retry for a blip). Unset, `RETRY`'s count stands; a value
    that is not a whole number of at least 1 is logged and ignored."""
    raw = os.environ.get("REBUILD_MAX_ATTEMPTS", "").strip()
    if not raw:
        return None
    if raw.isdigit() and int(raw) >= 1:
        return int(raw)
    import logging

    logging.getLogger(__name__).warning(
        "REBUILD_MAX_ATTEMPTS=%r is not a whole number of at least 1; ignored", raw
    )
    return None


class RebuildRetry(RetryStrategy):
    """`RETRY` for the rebuild, cut to `REBUILD_MAX_ATTEMPTS` runs when it is set. The cap
    also ends the retries a timed-out run earns by its progress (owner decision 459a). Read
    at each decision, so the box's environment is what counts, not the import's."""

    def get_retry_decision(self, *, exception, job):  # type: ignore[override]
        most = rebuild_max_attempts()
        if most is not None and job.attempts + 1 >= most:
            return None
        return super().get_retry_decision(exception=exception, job=job)


@app.periodic(cron=WEEKLY_REBUILD_CRON)
@app.task(
    name="weekly_rebuild",
    queue="rebuild",
    queueing_lock="weekly_rebuild",
    pass_context=True,
    retry=RebuildRetry(
        max_attempts=RETRY.max_attempts,
        exponential_wait=RETRY.exponential_wait,
        retry_exceptions=[],  # filled below, once the exception class is importable
    ),
)
def weekly_rebuild(
    context=None, *, timestamp: int, manual: bool = False, run_key: str | None = None
) -> None:
    """Build into staging and a dated tile directory, validate, swap, reconcile.

    Paused (OWNER-DECISIONS 355): with `WEEKLY_REBUILD_PAUSED` set, the scheduled
    run logs "weekly rebuild paused (WEEKLY_REBUILD_PAUSED)", writes one run row marked
    paused (`core.runs.record_paused`), and returns - no prune, no build. The job ends
    `succeeded`, and the staleness check reports the rebuild as paused, not stale
    (`core.runs.paused_task_details`; the release re-check's S-A). `manual` is set by
    `run_rebuild_now`: a rebuild fired by hand runs whatever the switch says. The tick
    itself still fires; the
    schedule (`WEEKLY_REBUILD_CRON`) is unchanged.

    `run_key` is set by `run_rebuild_now --run-key` (the cloud box passes its run's
    name): the job may then resume a checkpoint an earlier job of the same run key
    left, if every input it depends on is unchanged (`checkpoint.same_run`). The
    Tuesday tick passes none, so a scheduled job resumes only its own, as before.

    Queued under a lock because two concurrent rebuilds would write the same
    staging schema and the same tile directory. It gets its own queue so the
    eight-hour build does not sit in front of the sweep - and so that the
    container with the Valhalla binaries and the data mounts is the one that
    runs it: compose's `rebuild` service is a worker on this queue alone.

    The lock is not the whole of that guarantee and was read as if it were.
    Procrastinate's queueing-lock index is partial on `WHERE status = 'todo'`,
    so it deduplicates *queued* rebuilds and permits the tick to queue one
    behind a rebuild that is `doing`. What has been serialising those in
    practice is `--concurrency=1` on the rebuild service: the second job waits
    because there is one slot, not because anything refused it. So the pre-flight
    below refuses to *start* while another `weekly_rebuild` is `doing`, which is
    the guarantee the docstring claimed - it holds for a second rebuild worker,
    for a slot count somebody raises, and for the hand-fired job that
    `run_rebuild_now` queues, where the tick is the second caller rather than
    the first.

    `context` is Procrastinate's job context, which is how this job knows its
    own id and does not refuse itself. It defaults to None so the task body
    stays callable directly, which is how the suite runs it.

    Retention brackets the run rather than following it: once before the disk
    gate, which is terminal and would otherwise refuse every week on a volume
    the prune could have made room on, and once in a `finally`, so the
    directory a failed rebuild wrote does not sit on the volume until the
    second following success.
    """
    import logging

    from django.conf import settings

    if settings.WEEKLY_REBUILD_PAUSED and not manual:
        from core.runs import record_paused

        logging.getLogger(__name__).warning("weekly rebuild paused (WEEKLY_REBUILD_PAUSED)")
        record_paused("weekly_rebuild")
        return

    from core.runs import jobs_in_flight, record
    from pipeline import checkpoint
    from pipeline.rebuild import run_rebuild
    from pipeline.run import RebuildContext, build_handlers

    # Before the run row is opened, so a duplicate that never starts does not
    # write a failure row for a rebuild that is running perfectly well.
    job_id = getattr(getattr(context, "job", None), "id", None)
    running = jobs_in_flight("weekly_rebuild", statuses=("doing",), exclude_id=job_id)
    if running:
        other = running[0]
        raise RebuildAlreadyRunning(
            f"refusing to start: job {other.id} is already running a weekly_rebuild on the "
            f"{other.queue_name} queue, and two at once write the same staging schema and "
            "the same tile directory. Watch that one, or look at the operations page."
        )

    with record("weekly_rebuild") as run:
        # A budget the settings could not read is refused here, in the rebuild alone
        # (the other services fell back to the default; config.settings says why).
        if settings.REBUILD_TIMEOUT_INVALID is not None:
            raise RebuildAbandoned(
                f"REBUILD_TIMEOUT_S={settings.REBUILD_TIMEOUT_INVALID!r} is not "
                f"{settings.REBUILD_TIMEOUT_RULE}, so the rebuild did not start. Fix it in "
                ".env and recreate the services (docs/OPERATIONS.md, \"The rebuild's own "
                'budget").'
            )
        # A swap a kill or an incomplete undo left half-done is repaired by hand
        # first: this run would promote over links that no longer say what is
        # served, and its first stage drops the staging schema. And a job whose swap
        # already committed is not run again (an `unwedge_job` requeue after a kill
        # past the swap): it would rebuild for hours and swap a second time,
        # dropping the retired schema a rollback needs.
        from pipeline import promotion

        interrupted = promotion.interrupted_swap(settings.TILES_DIR)
        if interrupted is not None:
            raise RebuildAbandoned(
                "refusing to start: " + promotion.describe_interrupted_swap(interrupted) + "."
            )
        if job_id is not None and promotion.swapped_job(settings.TILES_DIR) == job_id:
            raise RebuildAbandoned(
                f"refusing to start: job {job_id} already swapped its build in, so it is not "
                f"run again. {ROUTER_RESTART_NOTICE} {AFTER_SWAP_BY_HAND}"
            )
        # A checkpoint left by an earlier attempt of THIS job is resumed (its
        # retries and an `unwedge_job` requeue keep the job id), or by an earlier job
        # queued with this job's run key; any other new job's first stage deletes it.
        # `SOURCE_EXTRACT_FORCE_REFRESH=1` and `REBUILD_CHECKPOINTS=0` both mean a
        # fresh start.
        _kept, resumable = checkpoint.find_resumable(
            settings.REBUILD_WORK_DIR,
            job_id,
            run_key=run_key,
            enabled=settings.REBUILD_CHECKPOINTS,
            force_fresh=settings.SOURCE_EXTRACT_FORCE_REFRESH,
        )
        context = RebuildContext(
            source_pbf=settings.REBUILD_SOURCE_PBF,
            work_dir=settings.REBUILD_WORK_DIR,
            reference_dir=settings.REBUILD_REFERENCE_DIR,
            checked_in_crossings=settings.REBUILD_CROSSINGS_FIXTURE,
            require_agency_lts=not settings.REBUILD_ALLOW_NO_AGENCY_LTS,
            require_ncr_roads=not settings.REBUILD_ALLOW_NO_NCR,
            min_volume_rows=settings.REBUILD_VOLUME_MIN_ROWS,
            deadline=time.monotonic() + REBUILD_TIMEOUT_S,
            job_id=job_id,
            run_key=run_key,
            checkpoints=settings.REBUILD_CHECKPOINTS,
            resume=resumable,
            build_id=resumable["build_id"] if resumable is not None else "",
            # The tile build gets the memory the classification held (pipeline.run).
            release_after_classification=True,
        )
        # Before the disk gate, which is the first thing the first stage runs.
        # Pruning only after a successful run put the whole of retention
        # downstream of a gate that is terminal: once the volume was too full
        # for a second tile set the gate refused every week, and the one
        # mechanism that could have freed the space never ran again, however
        # many prunable builds were sitting on the volume. It is safe here by
        # construction - `prune_builds` never removes what `current` or
        # `previous` points at, which is the served graph and the rollback
        # target, and this rebuild has written nothing yet.
        #
        # Nothing is kept by age (`keep=0`): what survives is `current`, `previous`
        # and the build this job's own classification checkpoint names, which is the
        # graphs this attempt is about to resume. Any other failed build - another
        # job's, or this job's that is not resumable - is of no use to this attempt
        # and goes, so it is not a third tile set in front of the gate this prune
        # exists to make room for. (With `KEEP_BUILDS` here the newest failed build
        # always survived into the next job's gate.) A checkpoint that FETCH_EXTRACT
        # then refuses has its build deleted there, before the fresh gate.
        reclaimed = _prune_tile_builds(
            context.tiles_dir,
            0,
            "before the disk gate",
            protect=[resumable["build_id"]] if resumable is not None else (),
        )
        try:
            report = _run_and_classify(context, run_rebuild, build_handlers)
        except Exception as failure:
            # What the attempt kept, on the red row: whether the next attempt resumes
            # (and from which build) or starts fresh is what the operator decides on.
            failure.add_note(_checkpoint_note(context, failure))
            raise
        finally:
            # On every path, not only the successful one. A rebuild that died
            # after BUILD_TILES left a third tile set on the volume that
            # nothing removed until the *second* following success, because
            # the prune ran after `run_rebuild` returned and a failure never
            # returns. What survives here is what the promotion symlinks name -
            # the served graph and the rollback target - plus this run's own
            # build, which is `current` if it swapped and something to look at
            # (and, with a checkpoint, the retry's graphs) if it did not.
            # Everything else goes now rather than a week from now, so a second
            # failed week does not leave a fourth tile set.
            reclaimed += _prune_tile_builds(
                context.tiles_dir, 0, "after the run", protect=[context.build_id]
            )
        # The override report rides on the row an operator reads first. It was
        # computed every week and read by nothing, so whether a reviewed
        # correction was in force - or had matched no way in this week's
        # extract - was findable only in the log.
        override_text = (
            context.override_report.summary()
            if context.override_report is not None
            else context.override_summary
        )
        overridden = f" {override_text}." if override_text else ""
        saved = (
            f" Checkpoints: {context.checkpoint_summary()}." if context.checkpoint_summary() else ""
        )
        # A resumed attempt's count includes the stages its checkpoint stood in for.
        kept = " (those the checkpoint stood in for among them)" if context.resumed else ""
        run.detail = (
            f"build {context.build_id}: {len(report.completed)} stages completed{kept}, "
            f"pruned {reclaimed} old build directories.{overridden}{saved} "
            f"{_predraw_stress_tiles(context.deadline)} {ROUTER_RESTART_NOTICE}"
        )
        run.save(update_fields=["detail"])


def _checkpoint_note(context, failure: BaseException | None = None) -> str:
    """One sentence for a failed attempt's run row: what it kept and what happens to it.

    Only a plain `RebuildFailed` is retried (the retry strategy). Anything else - a
    `RebuildAbandoned`, a refusal, an unexpected error - ends the job, and a failed job
    cannot be requeued by `unwedge_job` either, so the sentence must not promise a
    "next attempt" for it: only a new job comes, and it starts fresh.
    """
    from django.conf import settings

    from pipeline import checkpoint
    from pipeline.rebuild import RebuildFailed

    try:
        _kept, resumable = checkpoint.find_resumable(
            context.work_dir,
            context.job_id,
            run_key=getattr(context, "run_key", None),
            force_fresh=settings.SOURCE_EXTRACT_FORCE_REFRESH,
        )
    except Exception:  # noqa: BLE001 - a note must not replace the failure it is on
        resumable = None
    retried = isinstance(failure, RebuildFailed) and not isinstance(failure, RebuildAbandoned)
    if not settings.REBUILD_CHECKPOINTS:
        then = (
            "checkpoints are off (REBUILD_CHECKPOINTS=0), so "
            + ("a retry" if retried else "a new job")
            + " starts fresh"
        )
    elif (
        not retried
        and resumable is not None
        and checkpoint.is_run_key(getattr(context, "run_key", None))
    ):
        then = (
            "this failure is final, so the job is not retried; a new job queued with the "
            f"same run key (`manage.py run_rebuild_now --run-key {context.run_key}`, which "
            f"the cloud box's `--refire` does) resumes build {resumable['build_id']} if its "
            "inputs are unchanged, and `--fresh` starts over"
        )
    elif not retried:
        kept = f"; build {resumable['build_id']} is kept until then" if resumable else ""
        then = (
            "this failure is final, so the job is not retried and nothing resumes it "
            "(a new job, `manage.py run_rebuild_now`, starts fresh and removes the old "
            f"build{kept})"
        )
    elif resumable is not None:
        then = (
            f"the next attempt of job {context.job_id} (a retry, or an `unwedge_job` "
            f"requeue) resumes build {resumable['build_id']} if its inputs are unchanged "
            "(no deploy and no newly approved override in between)"
        )
    else:
        then = "no checkpoint is kept, so a retry starts fresh"
    summary = context.checkpoint_summary()
    written = getattr(context, "checkpoints_written", 0)
    return (
        f"Checkpoints: {summary + '; ' if summary else ''}{written} written by this "
        f"attempt; {then}."
    )


def _run_and_classify(context, run_rebuild, build_handlers):
    """Run the rebuild and turn its failure into the retry decision: a plain
    `RebuildFailed` is retried, a `RebuildAbandoned` is not."""
    import logging

    from django.conf import settings

    from pipeline import checkpoint, stage_timing
    from pipeline.rebuild import RebuildFailed, RebuildTimedOut

    try:
        try:
            report = run_rebuild(
                build_handlers(context),
                deadline=context.deadline,
                timings_path=Path(context.work_dir) / "reports" / stage_timing.TIMINGS_NAME,
                timings_label={"job_id": context.job_id},
            )
        except RebuildTimedOut as timed_out:
            # The between-stages door, reshaped into the one the stages
            # themselves come through. Both are "this rebuild stopped at
            # stage X", and the classification below turns on nothing but
            # the stage - so a budget that lapsed at the SWAP -> RECONCILE
            # boundary used to be abandoned with "the time budget ran out"
            # and no mention that the schema had already been renamed, while
            # the identical failure from inside the reconcile handler got the
            # swap-completed message and the router-restart notice. One
            # classification, both doors.
            if timed_out.stage is None:
                raise
            raise RebuildFailed(timed_out.stage, timed_out) from timed_out
    except RebuildFailed as error:
        if error.stage in stages_after_swap():
            # The swap completed, so `live_old` is now the schema a
            # rollback would put back - and a retry re-runs SWAP, whose
            # `DROP SCHEMA live_old CASCADE` destroys it. The reconcile is
            # a report rather than a promotion, so the deployment is
            # serving the new build correctly and what is missing is the
            # drift row; that is worth an alert and a hand-run, not five
            # more swaps.
            raise RebuildAbandoned(
                f"{error}. The swap completed, so this rebuild is not retried: a retry "
                f"would re-run the swap and drop the {settings.SEGMENT_SCHEMA_RETIRED} "
                f"schema a rollback needs. {ROUTER_RESTART_NOTICE} Re-run the "
                "reconciliation by hand, or let next week's rebuild write the next "
                "drift report."
            ) from error
        if isinstance(error.cause, terminal_causes()):
            if timed_out_with_progress(error.cause, context):
                # OWNER-DECISIONS 459a: "Yes, let it increase." A timeout before the
                # swap is retried when this attempt finished at least one new
                # checkpoint that builds on the job's earlier work, because the
                # next attempt then starts from it and has less to do in a whole
                # new budget. `live_old` is not at risk before the swap. Bounded
                # twice: an attempt whose resume was refused made no progress on
                # the job (`timed_out_with_progress`), and at most
                # `MAX_TIMEOUT_RETRIES` timeouts of one job are retried at all.
                try:
                    retried = checkpoint.timeout_retries(settings.REBUILD_WORK_DIR, context.job_id)
                    if retried < checkpoint.MAX_TIMEOUT_RETRIES:
                        retried = checkpoint.record_timeout_retry(
                            settings.REBUILD_WORK_DIR, context.job_id
                        )
                    else:
                        retried = None
                except Exception:  # noqa: BLE001 - an uncounted retry is not made
                    logging.getLogger(__name__).exception("could not count the timeout retry")
                    retried = None
                if retried is not None:
                    logging.getLogger(__name__).warning(
                        "%s - %d checkpoint(s) written by this attempt, so it is retried "
                        "and resumes from them (timeout retry %d of at most %d for job %s)",
                        error,
                        context.checkpoints_written,
                        retried,
                        checkpoint.MAX_TIMEOUT_RETRIES,
                        context.job_id,
                    )
                    raise
                raise RebuildAbandoned(
                    f"{error}. This job's timeout retries are used up (at most "
                    f"{checkpoint.MAX_TIMEOUT_RETRIES} per job, or they could not be "
                    "counted), so it is not retried again: find out why it is this slow, "
                    "then queue a new one (`manage.py run_rebuild_now`)."
                ) from error
            if is_timeout(error.cause) and not is_budget_timeout(error.cause):
                raise RebuildAbandoned(
                    f"{error}. That was one command's own time limit (the closure gate's "
                    "read), not the attempt's budget, so it is not retried: a wedged "
                    "read is not a slow rebuild."
                ) from error
            if is_timeout(error.cause):
                raise RebuildAbandoned(
                    f"{error}. This attempt wrote no new checkpoint that builds on the "
                    "job's earlier work, so a retry would repeat the same work inside "
                    "the same budget and is not made."
                ) from error
            raise RebuildAbandoned(str(error)) from error
        # Only where the attempts are capped (the cloud box): elsewhere every failure keeps its
        # retries, as before.
        final = final_reason(error.cause) if rebuild_max_attempts() is not None else None
        if final is not None:
            raise RebuildAbandoned(f"{error}. Not retried: {final}.") from error
        raise
    except RebuildTimedOut as error:
        # Only a timeout that names no stage reaches this, which `run_rebuild`
        # does not raise today. Kept so that the class is terminal however it
        # arrives rather than retried by default.
        #
        # It is therefore unreachable defensive code, deliberately, and it is
        # written down here because the suite cannot say so: no test can
        # construct the call that lands in this arm, so deleting the arm
        # breaks nothing and a mutation that removes it cannot be killed.
        # The line it costs is the price of `RebuildTimedOut` staying
        # terminal if `run_rebuild` ever raises one without a stage.
        raise RebuildAbandoned(str(error)) from error
    return report


def _predraw_stress_tiles(deadline: float | None = None) -> str:
    """Draw the new table's z7-14 stress tiles - every tile the map asks for
    - into the cache, after the swap.

    Until they are drawn a tile is drawn on its first request, through the api's
    one draw slot and under its short draw timeout, and a street-level screen
    took 20-30 s that way (OWNER-DECISIONS 63). A failure here is logged and reported on
    the run row and does not fail the rebuild: the build is promoted and
    serving, and the worker (`draw_missing_tiles`) or `manage.py predraw_stress_tiles`
    finishes the job.

    Its budget is the pre-draw's own, cut to what is left of the rebuild's
    (`deadline`, REBUILD_TIMEOUT_S from the start), so a rebuild that ran long
    is not kept past its limit - where the operations page would call it
    wedged - by drawing tiles. A pre-draw cut short says so on the row.
    """
    import logging

    from core import tile_cache

    budget = tile_cache.PREDRAW_BUDGET_S
    if deadline is not None:
        budget = max(0.0, min(budget, deadline - time.monotonic()))
    try:
        result = tile_cache.predraw(budget_s=budget)
    except Exception as error:  # noqa: BLE001 - the promotion stands whatever this does
        logging.getLogger(__name__).exception("the stress tile pre-draw failed")
        return (
            f"The stress tile pre-draw failed ({type(error).__name__}); "
            "run manage.py predraw_stress_tiles."
        )
    note = f"Stress tile cache pre-drawn: {result.summary()}."
    if result.left or result.timed_out:
        note += " Run manage.py predraw_stress_tiles to finish it."
    return note


def _prune_tile_builds(tiles_dir, keep: int, what: str, protect=()) -> int:
    """`retention.prune_tile_builds`, counted, and never the reason a rebuild fails.

    It runs in a `finally` that is on the path of every failure the rebuild can
    have, so an error raised here would replace the error being reported - the
    rebuild's own, which is the one the alert and the run row need to name. A
    prune that cannot run is logged and left to the next attempt; the disk gate
    is what notices if it never runs at all.
    """
    import logging

    from pipeline import promotion, retention

    try:
        # Nothing goes while a swap is unrepaired: the links no longer say which
        # build is the rollback target, and the journal's list of them is only as
        # good as the journal (review 2026-10-29).
        interrupted = promotion.interrupted_swap(tiles_dir)
        if interrupted is not None:
            logging.getLogger(__name__).warning(
                "not pruning old build directories %s: %s",
                what,
                promotion.describe_interrupted_swap(interrupted),
            )
            return 0
        pruned = retention.prune_tile_builds(tiles_dir, keep=keep, protect=protect)
    except Exception:  # noqa: BLE001 - cleanup must not replace the failure it follows
        logging.getLogger(__name__).exception("could not prune old build directories %s", what)
        return 0
    return sum(len(builds) for builds in pruned.values())


def stages_after_swap() -> frozenset:
    """Stages that run once the schema rename has been made.

    A failure in one of them is terminal however ordinary its cause. The
    retry strategy retries a plain `RebuildFailed`, and a retried rebuild
    runs the whole thing again including SWAP - whose `DROP SCHEMA live_old
    CASCADE` destroys the schema a rollback would put back. So the first
    `RECONCILE` failure, a reconciliation that hit a database hiccup, would
    have dismantled the rollback target on its way to reporting the same
    error five more times.

    Derived from the stage order rather than written out, so a stage added
    after the swap is terminal on the day it is added. Imported lazily for the
    same reason `terminal_causes` is: this module is imported at Django
    app-ready time and the pipeline imports the ORM.
    """
    from pipeline.rebuild import Stage, stages_before

    return frozenset(Stage) - set(stages_before(Stage.SWAP)) - {Stage.SWAP}


def timeout_causes() -> tuple[type[Exception], ...]:
    """The two shapes of 'the attempt ran out of its budget': the stage boundary's
    `RebuildTimedOut` and a binary killed by `subprocess.TimeoutExpired`."""
    import subprocess

    from pipeline.rebuild import RebuildTimedOut

    return (RebuildTimedOut, subprocess.TimeoutExpired)


def is_timeout(cause: BaseException) -> bool:
    return isinstance(cause, timeout_causes())


def is_budget_timeout(cause: BaseException) -> bool:
    """A timeout that is the attempt's budget running out, not a command's own shorter
    limit: `pipeline.run._run_command` marks a `TimeoutExpired` it raised with
    `budget_exhausted`, and the closure gate's two-minute read is False there."""
    return is_timeout(cause) and getattr(cause, "budget_exhausted", True)


def timed_out_with_progress(cause: BaseException, context) -> bool:
    """Whether a pre-swap timeout is worth a retry: the attempt ran out of its budget
    and wrote a checkpoint that builds on the job's earlier work.

    Progress is a checkpoint written by an attempt that was not offered one to
    resume, or that resumed it. An attempt whose resume was refused (an input moved
    since the checkpoint) started fresh and timed out again: what it wrote is the
    same work the last attempt did, not more of it. The callers have already sent a
    stage after the swap down the terminal path, so this is only asked of timeouts
    before it. With checkpoints off nothing is ever written: terminal, as before.
    """
    return (
        is_budget_timeout(cause)
        and getattr(context, "checkpoints_written", 0) > 0
        and not getattr(context, "resume_refused", False)
    )


def terminal_causes() -> tuple[type[Exception], ...]:
    """Failures a retry cannot fix. Imported lazily: this module is imported
    at Django app-ready time and the pipeline imports the ORM.

    The two timeouts are here for a harder reason than the others. A rebuild
    killed by its own deadline - `RebuildTimedOut` from the stage boundary
    check, `subprocess.TimeoutExpired` from a binary handed the remaining
    budget - is not going to finish inside eight hours on the next attempt
    either; the budget is the same and the work is the same. Left retryable it
    was retried five times, and a retry re-runs the whole rebuild including
    SWAP, whose `DROP SCHEMA live_old` destroys the very schema a rollback
    would put back. The first timed-out rebuild would have spent thirty hours
    of CPU dismantling its own rollback target one attempt at a time.

    They are terminal *unless* the attempt wrote a checkpoint and had not reached the
    swap: `timed_out_with_progress` exempts that case at the one place that raises
    `RebuildAbandoned` (OWNER-DECISIONS 459a), because the next attempt resumes from
    what was written and so is not the same work in the same budget.

    Both doors arrive here as a `RebuildFailed.cause` now: the one a handler's
    own `_run_command` comes through when it finds no budget left, and the
    between-stages check, which carries the stage it was about to start and is
    wrapped into the same `RebuildFailed` by the task body. That is what makes
    the stage-after-swap branch cover a timeout as well, so a budget that lapses
    at the SWAP -> RECONCILE boundary is abandoned with the router-restart
    notice rather than with "the time budget ran out" and nothing else.

    `SwapUndoIncomplete` is here for a third reason again, and it is about what
    a retry would be running *on*. A swap that failed and undid itself is
    retryable and should be - the deployment is back on the build it was
    serving. A swap whose undo did not finish leaves one variant on this week's
    tiles and two on last week's, or settings rows naming a build no tile
    directory describes, and the stage is SWAP rather than after it, so nothing
    else in this function's sight made it terminal: the ordinary shape of that
    failure, a symlink write refused by a read-only volume, was retried five
    times over a deployment no component had a consistent picture of. The undo
    reporting a failure is the signal, not the cause of the original error.
    """
    import subprocess

    from pipeline.agency_ratings import AgencyRatingsInvalid, AgencyRatingsMissing
    from pipeline.checkpoint import CheckpointRefused
    from pipeline.elevation import ElevationTileInvalid
    from pipeline.promotion import SwapUndoIncomplete
    from pipeline.rebuild import RebuildTimedOut, StageNotImplemented
    from pipeline.run import ReferenceDataMissing, ValidationFailed
    from pipeline.tiles import DiskGateRefused, TilePathsNotPerVariant
    from routemaker.corridors import CorridorRefused
    from routemaker.lane_overrides import LaneOverrideRefused

    return (
        ValidationFailed,
        ReferenceDataMissing,
        DiskGateRefused,
        StageNotImplemented,
        ElevationTileInvalid,
        TilePathsNotPerVariant,
        RebuildTimedOut,
        subprocess.TimeoutExpired,
        SwapUndoIncomplete,
        # A checkpoint cleanup that would have touched a promoted build or a name that
        # is not this rebuild's: the same refusal on every attempt.
        CheckpointRefused,
        # A broken corridor or lane-override fixture is in the image: a retry
        # re-runs about 2 h of work to meet the same file (operations review nit).
        CorridorRefused,
        LaneOverrideRefused,
        # `reference/agency-lts.json` absent, empty, short an approved agency or naming
        # an unusable level (`pipeline.agency_ratings`): the installed file is the same
        # on every attempt, so a retry would re-fetch the extract to meet it again.
        AgencyRatingsMissing,
        AgencyRatingsInvalid,
    )


# What a failure's text says when a download found nothing at its address: the same address
# answers the same on the next attempt (curl -f's words, urllib's, and the status line's).
_NOT_FOUND = re.compile(r"returned error: 404|HTTP Error 404|\b404 Not Found\b")
# A child killed by SIGKILL, which on the box is the kernel's or the container's OOM killer.
_KILLED = (-9, 137)


def _chain(cause: BaseException):
    """The cause and what it was raised from or during, each once."""
    seen: set[int] = set()
    while cause is not None and id(cause) not in seen:
        seen.add(id(cause))
        yield cause
        cause = cause.__cause__ or cause.__context__


# A bug in the code: the same on every attempt.
_CODE_ERRORS = (TypeError, AttributeError, NameError, LookupError)


def final_reason(cause: BaseException) -> str | None:
    """Why a failure outside `terminal_causes` is not worth a retry on the cloud box, or None.

    A retry re-runs hours of classification (no checkpoint exists before VALIDATE_SEGMENTS).
    Only what is known to repeat is named here: out of memory, an address that answers 404, a
    full disk and a bug. Anything else is retried, a download that failed its checksum or was
    cut short among them."""
    import concurrent.futures.process
    import errno
    import subprocess
    import urllib.error

    from pipeline.run import CommandFailed

    commands = (CommandFailed, subprocess.CalledProcessError)
    for link in _chain(cause):
        if isinstance(link, MemoryError):
            return "out of memory; raise --rebuild-memory"
        if isinstance(link, concurrent.futures.process.BrokenProcessPool) or (
            isinstance(link, RuntimeError) and "process died" in str(link)
        ):
            return (
                "a worker process died, most likely out of memory; raise --rebuild-memory "
                "or lower --extract-writers / --conflation-workers"
            )
        code = getattr(link, "returncode", None)
        if isinstance(link, commands) and code in _KILLED:
            return f"a command was killed (exit {code}), most likely out of memory"
        if isinstance(link, urllib.error.HTTPError) and link.code == 404:
            return f"HTTP 404 from {link.url}"
        if isinstance(link, (*commands, urllib.error.URLError)):
            if _NOT_FOUND.search(f"{link} {getattr(link, 'stderr', '') or ''}"):
                return "a download answered HTTP 404"
        if isinstance(link, OSError) and link.errno == errno.ENOSPC:
            return "the disk is full"
    if all(isinstance(link, _CODE_ERRORS) for link in _chain(cause)):
        return f"{type(cause).__name__} is a code error, the same on every attempt"
    return None


def _retry_only_rebuild_failures() -> None:
    from pipeline.rebuild import RebuildFailed

    weekly_rebuild.retry_strategy.retry_exceptions = [RebuildFailed]


_retry_only_rebuild_failures()


class BackupTimedOut(RuntimeError):
    """The dump ran past its budget and was killed. Not retried."""


class RetryUnlessTimedOut(RetryStrategy):
    """`RETRY`, except for a job that ran out of its own time budget.

    A dump killed at thirty minutes is not a transient failure: the budget is
    the same on the next attempt and so is the lock or the stalled write that
    consumed it. Retried, it would hold the single-slot maintenance queue for
    thirty minutes five more times - two and a half hours of exactly the
    starvation the timeout was added to end. The nightly schedule is the retry,
    and the 26-hour alert window is what notices if that one fails too.
    """

    def get_retry_decision(self, *, exception, job):  # type: ignore[override]
        if isinstance(exception, BackupTimedOut):
            return None
        return super().get_retry_decision(exception=exception, job=job)


@app.periodic(cron=NIGHTLY_BACKUP_CRON)
@app.task(
    name="nightly_backup",
    queue="maintenance",
    queueing_lock="nightly_backup",
    retry=RetryUnlessTimedOut(
        max_attempts=RETRY.max_attempts, exponential_wait=RETRY.exponential_wait
    ),
)
def nightly_backup(timestamp: int) -> None:
    """Dump the database, encrypted to the owner's public key and excluding the
    membership cache and the sessions, then prune what the dump and the run
    history leave behind.

    The cache is excluded rather than dumped and protected. Who organizes with
    whom is the sensitive part of this deployment, and the cache is rebuildable
    from the bot's backfill, so the copy that sits on disk for months is the one
    worth not having.

    The pruning rides here rather than on a schedule of its own for the same
    reason the session sweep rides with the membership sweep: it is the same
    shape of work, it is cheap, and a second schedule is a second thing to
    notice had stopped.

    It runs in a `finally`, which is the difference between "rides here" and
    "rides on the dump succeeding". Every prune was downstream of `pg_dump`, so
    a dump that failed - a lock, a full volume, the thirty-minute timeout -
    stopped the run-row and job-row pruning as well, and those two are what
    keep `procrastinate_jobs` and `scheduled_run` from growing without bound.
    The one failure mode that fills a volume therefore also switched off the
    mechanism that reclaims space on it, and it stayed off for as many nights
    as the dump kept failing. Only the *dump* retention is still conditional,
    and only in the direction that is safe: `prune_backups` runs on the failure
    path too, but with nothing new written it has one fewer dump to count, so a
    failed night keeps the oldest dump it would otherwise have dropped - unless
    that dump is past `BACKUP_MAX_AGE`, which goes either way, because deleted
    accounts are promised to leave the backups within a week. The newest dump is
    the exception: it is never removed for its age, since after a run of failed
    nights it is the only backup left.
    """
    from django.conf import settings

    from core import shared_routes, signed_out_suggestions, survey_spots, winter_reports
    from core.runs import prune_job_rows, prune_run_rows, record
    from pipeline import retention

    with record("nightly_backup") as run:
        try:
            destination = perform_backup()
        finally:
            # Counted into locals rather than into the f-string below, because
            # the f-string is on the success path and these have to run on
            # both. `record` re-raises whatever `perform_backup` raised, so a
            # failed night still fails - it just fails having pruned.
            pruned_dumps = retention.prune_backups(
                settings.BACKUP_DIR, keep=BACKUP_KEEP, max_age=BACKUP_MAX_AGE
            )
            pruned_snapshots = retention.prune_snapshots(settings.BACKUP_DIR, SNAPSHOT_MAX_AGE)
            pruned_runs = prune_run_rows()
            pruned_jobs = prune_job_rows()
            # Rows that are otherwise dropped only when someone shares, opens or sends
            # (core.shared_routes, core.signed_out_suggestions): a quiet server drops them too.
            pruned_shared = shared_routes.prune()
            pruned_sends = signed_out_suggestions.prune()
            # Snow and ice reports past the two winters a plan reads (core.winter_reports).
            pruned_winter = winter_reports.prune()
            # Survey spots' one-answer-a-day codes and salts of days gone by (core.survey_spots).
            pruned_codes = survey_spots.prune()
        run.detail = (
            f"{destination}; pruned {len(pruned_dumps)} old dumps, "
            f"{len(pruned_snapshots)} pre-update dumps, "
            f"{pruned_runs} run rows, {pruned_jobs} finished job rows, "
            f"{pruned_shared} shared routes, {pruned_sends} signed-out send rows, "
            f"{pruned_winter} snow and ice reports, {pruned_codes} survey answer codes"
        )
        run.save(update_fields=["detail"])


@app.periodic(cron=MEMBERSHIP_SWEEP_CRON)
@app.task(
    name="membership_sweep", queue="maintenance", queueing_lock="membership_sweep", retry=RETRY
)
def membership_sweep(timestamp: int) -> None:
    """The backstop for what the gateway missed, and the privacy purge.

    Revocation lands in seconds through the gateway; this catches a disconnect.
    It also drops rows for people who have never signed in, so the cache does not
    quietly accumulate a roster of a guild's membership, and rows for accounts
    that have been deleted or ban-tombstoned, which go on sight.

    The session sweep runs here too, for the same reason the membership purge
    does: both hold rows naming who was signed in, or who organizes with whom,
    for people who may have asked to be forgotten. So does the rate-limit purge,
    which holds keyed client addresses that PLAN's Privacy and retention drops
    within 30 days; rows idle a day go on the next sweep.
    """
    from core.connector import sweep_connector
    from core.membership import sweep_memberships
    from core.models import apply_due_instance_admin_removals
    from core.ratelimit import purge_expired
    from core.revocation import sweep_sessions
    from core.runs import record, run_with_deadline

    def sweep() -> tuple[int, int, int, int, int, int]:
        # The session sweep rides here rather than on a cron of its own: it is
        # the same shape of work (rows nothing will ever accept again, for
        # people who may have asked to be forgotten), it is cheap, and a second
        # schedule would be a second thing to notice had stopped. Inside the
        # same deadline, so the budget covers the task rather than half of it.
        # Due instance-admin removals ride here too, as a backstop rather than
        # as the applier. The applier is the five-minute degraded sweep: at this
        # task's `0 */6 * * *` the plan's one-hour delay was really one to seven
        # hours, depending on where in the cycle the removal was requested. It is
        # kept here as well because it is one indexed query on a table that is
        # almost always empty, and because this is the sweep whose absence the
        # operations alerts already notice - so if the five-minute task stops,
        # removals are late rather than never. On a healthy deployment this
        # reports zero, which is the honest number.
        purged, departed = sweep_memberships()
        return (
            purged,
            departed,
            sweep_sessions(),
            apply_due_instance_admin_removals(),
            purge_expired(),
            sweep_connector(),
        )

    with record("membership_sweep") as run:
        purged, departed, sessions, removals, idle_clients, connector = run_with_deadline(
            sweep, SWEEP_TIMEOUT_S, "membership_sweep"
        )
        # "never-signed-in" was the whole of the purge once and is not any more:
        # the count now also carries rows dropped for deleted and tombstoned
        # accounts, which go on sight rather than after thirty days.
        run.detail = (
            f"purged {purged} forgotten and never-signed-in rows, "
            f"dropped {departed} departed rows and {sessions} session rows, "
            f"applied {removals} due instance-admin removals, "
            f"purged {idle_clients} idle rate-limit rows, "
            f"cleared {connector} spent assistant-app rows"
        )
        run.save(update_fields=["detail"])


@app.periodic(cron=DEGRADED_GUILD_SWEEP_CRON)
@app.task(
    name="degraded_guild_sweep",
    queue="maintenance",
    queueing_lock="degraded_guild_sweep",
)
def degraded_guild_sweep(timestamp: int) -> None:
    """Mark guilds degraded while the gateway is silent, and restore them after.

    Gated on the gateway having ever reported, and the gate is not a nicety.
    `mark_degraded_guilds` reads the deployment-wide gateway clock from a
    `ScheduledRun(task="gateway_heartbeat")` row and fails *closed* when there
    is none: it marks every active guild degraded, and standing lapses 72 hours
    later. That is the correct reading for a bot that has gone quiet, and it is
    catastrophic here, because on this deployment nothing writes that heartbeat
    at all - the bot is phase-1 work that has not been built (see the handoff's
    "no bot" item). Ungated, the first tick after deploy would revoke the whole
    deployment's standing on a schedule, for an outage that has not happened.

    So the transition arms itself: until one heartbeat row exists this logs that
    it is waiting for the gateway and touches nothing. The moment the bot writes
    its first heartbeat the task is live, with no deploy step to remember.

    Not retried. It is idempotent and runs every five minutes, so the next tick
    is the retry - and a retry schedule would hold the queueing lock through
    several ticks, which is the opposite of what a five-minute bound wants.

    It also applies due instance-admin removals and drops assistant-app drafts past
    `ConnectorDraft.KEPT` (7 days), and those run whatever the gateway gate says.

    PLAN.md:212 makes the removal of a peer take effect "after a delay,
    configurable and defaulting to an hour". The only thing that applied one was
    the membership sweep on `0 */6 * * *`, so an hour's delay was in fact between
    one and seven hours depending on where in the six-hour cycle the removal was
    requested - a removed admin kept every power for most of a working day. This
    is the five-minute task, so the delay becomes the plan's hour plus at most
    five minutes.

    Outside the gate deliberately. The gate exists because `mark_degraded_guilds`
    fails closed on a deployment whose bot has never reported and would revoke
    every guild's standing for an outage that has not happened. Applying a
    removal whose clock has already run out depends on no gateway, no bot and no
    heartbeat; holding it behind that gate would mean that on this deployment -
    where nothing writes a heartbeat at all, because the bot is unbuilt - the
    five-minute path applied nothing and the effective delay was still six hours.
    """
    import logging

    from core.connector import drop_stale_drafts
    from core.models import apply_due_instance_admin_removals
    from core.revocation import gateway_has_ever_reported, mark_degraded_guilds
    from core.runs import record

    with record("degraded_guild_sweep") as run:
        if not gateway_has_ever_reported():
            logging.getLogger(__name__).info(
                "no gateway heartbeat has ever been recorded, so the degraded mark is "
                "held: this would otherwise degrade every guild on a deployment whose "
                "bot has not been built yet"
            )
            detail = "waiting for the gateway: no heartbeat has ever been recorded"
        else:
            marked, restored = mark_degraded_guilds()
            detail = f"marked {marked} guilds degraded, restored {restored} to active"
        removals = apply_due_instance_admin_removals()
        # Assistant-app drafts past `ConnectorDraft.KEPT` (core.connector), with their links:
        # they hold route points, often a rider's door, so they go within minutes, not at the
        # next six-hourly membership sweep. Outside the gate too.
        drafts = drop_stale_drafts()
        run.detail = (
            f"{detail}; applied {removals} due instance-admin removals; "
            f"dropped {drafts} assistant-app drafts"
        )
        run.save(update_fields=["detail"])


@app.periodic(cron=WORKER_HEARTBEAT_CRON)
@app.task(name="worker_heartbeat", queue="maintenance", queueing_lock="worker_heartbeat")
def worker_heartbeat(timestamp: int) -> None:
    """Write a row saying the worker is still running jobs.

    The plan's health check for the worker, and the one alert on the list that
    fires when the component that writes every *other* alert row has died: a
    stalled worker stops writing the backup row and the sweep rows too, but
    their windows are 26 and 12 hours, so without this the deployment would take
    half a day to notice. This is the cheapest honest form - the row is written
    by the same machinery as every other periodic task, so "the worker is dead"
    becomes a stale row like everything else rather than a second mechanism.

    Honest about what it measures: it reports that the worker dequeued and
    finished a job, not that its process is alive. On a one-slot maintenance
    worker a job holding the slot past the window shows up here as a gap, which
    is a true statement about a worker that is running nothing else - and the
    reason every task on this queue has a bounded timeout.

    Not retried, for the same reason the degraded-guild sweep is not: the next
    tick is the retry, and a retry schedule would hold the queueing lock across
    several ticks of the bound it exists to keep.
    """
    import logging

    from core.runs import close_orphaned_jobs, record, requeue_killed_backup

    with record("worker_heartbeat") as run:
        # Tonight's backup, killed with its worker, runs again once (core.runs).
        try:
            requeued = requeue_killed_backup()
        except Exception:  # noqa: BLE001 - logged; the row stays on the wedged list
            logging.getLogger(__name__).exception("requeueing a killed backup failed")
            requeued = None
        # Rows a SIGKILLed worker left `doing` (a recreate mid-run): closed here, so
        # they leave the wedged-job alert by themselves (core.runs.close_orphaned_jobs).
        # Never at the heartbeat's cost: a failure here must not read as a dead worker.
        try:
            closed = close_orphaned_jobs()
        except Exception:  # noqa: BLE001 - logged; the rows stay on the wedged list
            logging.getLogger(__name__).exception("closing dead jobs failed")
            closed = []
        run.detail = f"worker alive, pid {os.getpid()}"
        if requeued:
            run.detail += f"; requeued killed backup {requeued['id']}"
        if closed:
            run.detail += "; closed dead jobs " + ", ".join(
                f"{entry['id']} {entry['task']}" for entry in closed
            )
        run.save(update_fields=["detail"])


@app.periodic(cron=WORK_ZONES_CRON)
@app.task(name="refresh_work_zones", queue="maintenance", queueing_lock="refresh_work_zones")
def refresh_work_zones(timestamp: int) -> None:
    """Read the WZDx work-zone feeds and replace the planner's shared copy (core.workzones).

    Not retried, as the heartbeat is not: the next tick is the retry, and a feed that
    fails keeps its last good zones until they are two hours old, when the planner
    says it could not check them. A feed with no good read for twenty minutes fails the
    run (after the copy is saved), so a feed that is down for good turns the task stale on
    the operations page. Virginia's feed is read only where the environment
    holds `SMARTERROADS_TOKEN`, and the key is never written to the run row or the log.
    """
    from core.runs import record, run_with_deadline
    from core.workzones import refresh

    with record("refresh_work_zones") as run:
        run.detail = run_with_deadline(refresh, WORK_ZONES_TIMEOUT_S, "refresh_work_zones")
        run.save(update_fields=["detail"])


@app.periodic(cron=DC_CLOSURES_CRON)
@app.task(name="refresh_dc_closures", queue="maintenance", queueing_lock="refresh_dc_closures")
def refresh_dc_closures(timestamp: int) -> None:
    """Read DC's closure sources that are due and replace the planner's shared copy
    (core.closure_sources): DDOT's TOPS permits, MPD's traffic advisories, AlertDC's traffic
    items and, where the environment holds `NPS_API_KEY`, the NPS alerts. Not retried: the
    next tick is the retry, and a source that fails keeps its last good copy. The key is
    never written to the run row or the log.
    """
    from core.closure_sources import refresh
    from core.runs import record, run_with_deadline

    with record("refresh_dc_closures") as run:
        run.detail = run_with_deadline(refresh, DC_CLOSURES_TIMEOUT_S, "refresh_dc_closures")
        run.save(update_fields=["detail"])


@app.periodic(cron=ALERTDC_CRON)
@app.task(name="refresh_alertdc", queue="maintenance", queueing_lock="refresh_alertdc")
def refresh_alertdc(timestamp: int) -> None:
    """Read AlertDC's list and, where it changed, its road closures (crashes, fires, police
    activity) into the planner's shared copy (core.closure_sources.refresh_fast). Not retried:
    the next minute is the retry, and a failed read keeps the last good copy."""
    from core.closure_sources import refresh_fast
    from core.runs import record, run_with_deadline

    with record("refresh_alertdc") as run:
        run.detail = run_with_deadline(refresh_fast, ALERTDC_TIMEOUT_S, "refresh_alertdc")
        run.save(update_fields=["detail"])


@app.periodic(cron=CLOSURE_AGENT_CRON)
@app.task(name="run_closure_agent", queue="maintenance", queueing_lock="run_closure_agent")
def run_closure_agent(timestamp: int) -> None:
    """Read the agencies' closure pages, have Claude list the closures on the ones that changed,
    and enter, extend or end the agent's closures to match (core.closure_agent). Off, with a
    run row that says so, where the worker has never had Claude credentials. The run fails (its
    work saved first) where it lost them, at the third run in a row with no page read or every
    ask failed or given up, while a page has gone unread through for a day, and for over the
    task's stale window after it held back new closures past its caps, so the operations alert
    says so. Not retried: the next hour is the retry. No credential is written to the run row or
    the log."""
    from core.closure_agent import run
    from core.runs import record, run_with_deadline

    with record("run_closure_agent") as row:
        row.detail = run_with_deadline(run, CLOSURE_AGENT_TIMEOUT_S, "run_closure_agent")
        row.save(update_fields=["detail"])


@app.periodic(cron=RERATE_AGENT_CRON)
@app.task(name="run_rerate_agent", queue="maintenance", queueing_lock="run_rerate_agent")
def run_rerate_agent(timestamp: int) -> None:
    """Rate again, with Claude, the pinned roads whose facts changed and the survey spots riders
    answered, keep each answer as a draft, and apply the agreed ones to the map, logged
    (core.rerate_agent). Off, with a run row that says so, where the worker has no Claude
    credentials (agreed drafts are still applied). Not retried: the next night is the retry. No
    credential is written to the run row or the log."""
    from core.rerate_agent import run
    from core.runs import record, run_with_deadline

    with record("run_rerate_agent") as row:
        row.detail = run_with_deadline(run, RERATE_AGENT_TIMEOUT_S, "run_rerate_agent")
        row.save(update_fields=["detail"])


def facts_check_off(switch: str = "RATED_FACTS_CHECK_OFF") -> bool:
    """A nightly facts check turned off by its switch. The beta runs the road check, which feeds
    its re-rate agent (the owner, 2026-12-22: agreed drafts go on the map that night), and sets
    JUNCTION_FACTS_CHECK_OFF=1 (compose.beta.yaml): junction re-rates are run at home."""
    return os.environ.get(switch, "") == "1"


@app.periodic(cron=RATED_FACTS_CHECK_CRON)
@app.task(name="check_rated_facts", queue="maintenance", queueing_lock="check_rated_facts")
def check_rated_facts(timestamp: int) -> None:
    """List in Review the pinned roads whose facts moved since they were rated, from the live
    map, for the re-rate agent to answer that night (core.rated_facts_live). Not retried: the
    next night is the retry."""
    from core.rated_facts_live import check
    from core.runs import record, run_with_deadline

    with record("check_rated_facts") as row:
        if facts_check_off():
            row.detail = {"off": "RATED_FACTS_CHECK_OFF"}
            row.save(update_fields=["detail"])
            return
        row.detail = run_with_deadline(check, RATED_FACTS_CHECK_TIMEOUT_S, "check_rated_facts")
        row.save(update_fields=["detail"])


@app.periodic(cron=JUNCTION_FACTS_CHECK_CRON)
@app.task(name="check_junction_facts", queue="maintenance", queueing_lock="check_junction_facts")
def check_junction_facts(timestamp: int) -> None:
    """Mark the rated junctions whose roads moved since they were rated, from the live map
    (core.junction_rated_facts), for `manage.py junction_facts_changed`. Not retried: the next
    night is the retry."""
    from core.junction_rated_facts import check
    from core.runs import record, run_with_deadline

    with record("check_junction_facts") as row:
        if facts_check_off("JUNCTION_FACTS_CHECK_OFF"):
            row.detail = {"off": "junction re-rates run at home"}
            row.save(update_fields=["detail"])
            return
        row.detail = run_with_deadline(
            check, JUNCTION_FACTS_CHECK_TIMEOUT_S, "check_junction_facts"
        )
        row.save(update_fields=["detail"])


@app.periodic(cron=TRANSIT_REFRESH_CRON)
@app.task(
    name="refresh_transit_schedule",
    queue="maintenance",
    queueing_lock="refresh_transit_schedule",
)
def refresh_transit_schedule(timestamp: int) -> None:
    """Fetch the agencies' timetables and store the schedule built from them, if the last refresh
    is three days old or there is none (core.transit_refresh). An agency whose feed fails keeps
    its timetable, and the run row says why. Not retried: the next night is the retry, and a
    night with nothing fetched fails, so it is tried again and, past a week, alerted."""
    from core.runs import record, run_with_deadline
    from core.transit_refresh import refresh_if_due

    with record("refresh_transit_schedule") as run:
        run.detail = run_with_deadline(
            refresh_if_due, TRANSIT_REFRESH_TIMEOUT_S, "refresh_transit_schedule"
        )
        run.save(update_fields=["detail"])


@app.periodic(cron=FAR_TILES_CRON)
@app.task(name="redraw_far_tiles", queue="maintenance", queueing_lock="redraw_far_tiles")
def redraw_far_tiles(timestamp: int) -> None:
    """Draw again the zoomed-out stress tiles a road edit left behind, and any missing one
    (core.far_tiles). Not retried: the next hour is the retry."""
    from core import far_tiles
    from core.runs import record, run_with_deadline

    # A run that draws nothing is a failed run row, not a failed job, which alerts at once: the old
    # tiles stay up, and STALE_AFTER alerts when hours of runs draw nothing.
    with suppress(far_tiles.NotDrawn), record("redraw_far_tiles") as run:
        result = run_with_deadline(
            lambda: far_tiles.redraw(time.monotonic() + FAR_TILES_BUDGET_S),
            FAR_TILES_TIMEOUT_S,
            "redraw_far_tiles",
        )
        run.detail = (
            f"Zoomed-out stress tiles: {result.drawn} drawn, {result.cached} already there, "
            f"{result.timed_out} timed out, {result.left} left."
        )
        run.save(update_fields=["detail"])
        if not result.drawn and (result.timed_out or result.left):
            raise far_tiles.NotDrawn(run.detail, result.timed_out + result.left)


@app.periodic(cron=DRAW_MISSING_CRON)
@app.task(name="draw_missing_tiles", queue="maintenance", queueing_lock="draw_missing_tiles")
def draw_missing_tiles(timestamp: int) -> None:
    """Draw the next of the stress tiles the pre-draw did not reach, or an edit took away
    (core.tile_cache.resume). Not retried: the next minute is the retry."""
    from core import tile_cache
    from core.runs import at_work, record, run_with_deadline

    with record("draw_missing_tiles") as run:
        if busy := at_work(DRAW_MISSING_GIVES_WAY_TO):
            run.detail = f"Waiting for {busy}."
        else:
            result = run_with_deadline(
                lambda: tile_cache.resume(DRAW_MISSING_BUDGET_S),
                DRAW_MISSING_TIMEOUT_S,
                "draw_missing_tiles",
            )
            run.detail = (
                f"Stress tiles: {result.summary()}." if result else "No stress tile to draw."
            )
        run.save(update_fields=["detail"])


@app.periodic(cron=SAVED_ROUTE_CLOSURES_CRON)
@app.task(
    name="check_saved_route_closures",
    queue="maintenance",
    queueing_lock="check_saved_route_closures",
)
def check_saved_route_closures(timestamp: int) -> None:
    """Check every saved route against the closures in force now (feeds' and reviewers') and
    keep each one's alerts for My routes (core.saved_route_alerts). Not retried: the next tick
    is the retry."""
    from core.runs import record, run_with_deadline
    from core.saved_route_alerts import refresh_all

    with record("check_saved_route_closures") as run:
        run.detail = run_with_deadline(
            refresh_all, SAVED_ROUTE_CLOSURES_TIMEOUT_S, "check_saved_route_closures"
        )
        run.save(update_fields=["detail"])


@app.task(name="draw_share_preview", queue="maintenance")
def draw_share_preview(route_id: str) -> None:
    """Draw a shared link's preview image and keep it on the link (core.share_preview), queued
    when the link is made (the owner, 2026-10-29: "let's do that"), so a chat app's first fetch
    finds it drawn. A few seconds at most (the drawing is bounded). Not retried, and no run row:
    an image not drawn here is drawn by the first fetch that asks for it."""
    from core.share_preview import draw_now

    draw_now(route_id)


class BackupVerificationFailed(RuntimeError):
    """The dump on disk is not the dump the task promised."""


class BackupRecipientsMissing(RuntimeError):
    """There is no usable public key to encrypt the dump to, so no dump is taken."""


# What reads the archive's table of contents back. pg_restore reads it from the start of the
# stream, so it sees the same bytes `age` encrypts, and the plain archive never touches disk.
LIST_ARCHIVE = ("pg_restore", "--list")
# How much of pg_dump's output is handed on at a time.
_CHUNK = 1 << 20


def backup_recipients_problem(path: Path | None = None) -> str | None:
    """Why the nightly dump cannot be encrypted, or None when it can.

    The file is the public half of the owner's age key pair: one `age1...` recipient a line,
    `#` comments allowed. A private key in it is refused too, because a server that holds the
    private half can read every dump it writes, which is the one thing the encryption is for.
    Read fresh on every run, so a file put in place after a deploy is used that same night.
    """
    import shutil

    from django.conf import settings

    path = Path(path or settings.BACKUP_AGE_RECIPIENTS)
    if shutil.which("age") is None:
        return "the age command is not installed, so the dump cannot be encrypted"
    try:
        text = path.read_text()
    except FileNotFoundError:
        return (
            f"{path} does not exist: put the public recipients file there "
            "(docs/OPERATIONS.md, Backups)"
        )
    except OSError as error:
        return f"{path} cannot be read ({error.strerror})"
    if "AGE-SECRET-KEY-" in text.upper():
        return f"{path} holds a private key; only the public line (age1...) belongs on the server"
    lines = [line.strip() for line in text.splitlines()]
    recipients = [line for line in lines if line and not line.startswith("#")]
    if not recipients:
        return f"{path} holds no recipient"
    other = [line for line in recipients if not line.startswith("age1")]
    if other:
        return f"{path} holds {len(other)} line(s) that are not age recipients (age1...)"
    return None


def perform_backup(now=None, timeout_s: float | None = None) -> Path:
    """pg_dump straight through `age` to the data volume, reading the archive's
    table of contents back from the same stream to prove it is what was asked
    for. Separated so the task body stays readable.

    Encrypted to the public recipients in `settings.BACKUP_AGE_RECIPIENTS` only,
    so the server writes dumps it can never read; restoring one needs the
    owner's private key, on the owner's computer (docs/OPERATIONS.md,
    "Restoring one"). The plain archive exists only in the pipes between the
    three processes. With no usable recipients file nothing is dumped and
    nothing is written: the task fails, and the 26-hour alert names it.

    All three processes run under one budget, the same way the rebuild runs its
    own: a monotonic deadline taken once, and the processes killed when it runs
    out. One budget rather than one each, because what is bounded is the
    maintenance slot the whole task holds, not any one process.

    The dump is written to `<name>.dump.age.part` and renamed to
    `<name>.dump.age` only after the verification has passed, and the part file
    is removed on every failure path. A dump under the ordinary name is
    therefore a dump that was written whole and read back, which is the only
    promise a restore procedure can act on.
    """
    import subprocess

    from django.conf import settings
    from django.utils import timezone

    # Before anything is created or run: no recipients, no dump, and no file of any kind.
    problem = backup_recipients_problem()
    if problem is not None:
        raise BackupRecipientsMissing(problem)
    now = now or timezone.now()
    deadline = time.monotonic() + (BACKUP_TIMEOUT_S if timeout_s is None else timeout_s)
    settings.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    destination = settings.BACKUP_DIR / f"routemaker-{now:%Y%m%dT%H%M%SZ}.dump.age"
    # Written under a name no restore would ever pick and renamed only once the
    # listing has been read back and accepted. Only the timeout used to clean up
    # after itself, so a `pg_dump` that exited non-zero - a wrong database name,
    # a permission error, a full volume - and a dump the verification rejected
    # both left a dump under the final name on the volume: the newest by name,
    # which is precisely the one an operator restoring "last night's" reaches
    # for. `prune_backups` matches the final name only, so a part file is never
    # mistaken for a kept dump either.
    part = destination.with_name(destination.name + ".part")
    database = settings.DATABASES["default"]
    env = {**os.environ, "PGPASSWORD": database["PASSWORD"]}
    try:
        # Encrypted, and readable by its owner only as well. Created 0600 before
        # age writes into it and set again before the rename.
        part.touch(mode=0o600)
        os.chmod(part, 0o600)
        try:
            listing = _dump_encrypted(
                [
                    "pg_dump",
                    "--format=custom",
                    f"--host={database['HOST']}",
                    f"--port={database['PORT']}",
                    f"--username={database['USER']}",
                    # Excluded, not merely unprotected. See the task docstring.
                    *(f"--exclude-table-data=*.{table}" for table in BACKUP_EXCLUDED_TABLES),
                    *(f"--exclude-schema={schema}" for schema in backup_excluded_schemas()),
                    database["NAME"],
                ],
                part,
                Path(settings.BACKUP_AGE_RECIPIENTS),
                env,
                deadline,
            )
        except subprocess.TimeoutExpired as expired:
            # The children are already killed; what is left is the half-written
            # archive, which the cleanup below removes.
            raise BackupTimedOut(
                f"the backup exceeded its {BACKUP_TIMEOUT_S:.0f}s budget and was killed "
                f"while running {expired.cmd[0]}"
            ) from expired
        verify_dump_listing(listing)
        os.chmod(part, 0o600)
        # The rename is the last thing that happens, so the ordinary name exists
        # only for an archive that was written whole and verified.
        part.replace(destination)
        _fsync_directory(destination.parent)
    except BaseException:
        # Every failure path, including the ones nothing here anticipates: what
        # must not survive is a partial or rejected archive under a name the
        # restore procedure trusts.
        part.unlink(missing_ok=True)
        raise
    return destination


def _dump_encrypted(
    dump_argv: list[str], part: Path, recipients: Path, env: dict, deadline: float
) -> str:
    """Run pg_dump into `age` (whose output is `part`) and into pg_restore --list
    at once, and return the listing. Raises CalledProcessError for a process that
    failed and TimeoutExpired, naming the stage, when the deadline ran out.

    pg_restore stops reading once it has the table of contents, which is at the
    start of a streamed custom-format archive, so its pipe closing early is the
    ordinary case and the rest goes to `age` alone.
    """
    import subprocess
    import threading

    timeout = _remaining(deadline, "pg_dump")
    stage = {"now": "pg_dump"}
    killed = threading.Event()
    processes: list[subprocess.Popen] = []

    def kill_all() -> None:
        # Only a process still running is a timeout: the timer can fire in the moment
        # after the last one exited, and a finished dump is not a killed one.
        running = [process for process in processes if process.poll() is None]
        if running:
            killed.set()
        for process in running:
            process.kill()

    listing: list[bytes] = []
    timer = None
    broken = False
    with part.open("wb") as sink:
        try:
            encrypt = subprocess.Popen(
                ["age", "--encrypt", "--recipients-file", str(recipients)],
                stdin=subprocess.PIPE,
                stdout=sink,
                env=env,
            )
            processes.append(encrypt)
            lister = subprocess.Popen(
                list(LIST_ARCHIVE), stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env
            )
            processes.append(lister)
            dump = subprocess.Popen(dump_argv, stdout=subprocess.PIPE, env=env)
            processes.append(dump)
            reader = threading.Thread(
                target=lambda: listing.append(lister.stdout.read()), daemon=True
            )
            reader.start()
            timer = threading.Timer(timeout, kill_all)
            timer.daemon = True
            timer.start()
            listening = True
            while chunk := dump.stdout.read(_CHUNK):
                encrypt.stdin.write(chunk)
                if listening:
                    try:
                        lister.stdin.write(chunk)
                    except BrokenPipeError:
                        listening = False
            encrypt.stdin.close()
            try:
                lister.stdin.close()
            except BrokenPipeError:
                pass
            for name, process in (("pg_dump", dump), ("age", encrypt), ("pg_restore", lister)):
                stage["now"] = name
                process.wait()
            reader.join()
            # On the disk before the rename makes it the dump a restore trusts.
            os.fsync(sink.fileno())
        except BrokenPipeError:
            # age went away mid-stream (a key it refused, a full volume). Its own exit
            # status says why; the other two are stopped rather than left writing.
            broken = True
        finally:
            if timer is not None:
                timer.cancel()
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.wait()
    if killed.is_set():
        raise subprocess.TimeoutExpired(cmd=[stage["now"]], timeout=timeout)
    if broken:
        raise subprocess.CalledProcessError(encrypt.returncode or 1, ["age"])
    for name, process in (("pg_dump", dump), ("age", encrypt), ("pg_restore", lister)):
        if process.returncode != 0:
            raise subprocess.CalledProcessError(process.returncode or 1, [name])
    return b"".join(listing).decode("utf-8", errors="replace")


def _fsync_directory(directory: Path) -> None:
    """Make a rename in `directory` durable."""
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _remaining(deadline: float, what: str) -> float:
    """What is left of the budget, or a refusal to start something that cannot
    finish inside it."""
    import subprocess

    left = deadline - time.monotonic()
    if left <= 0:
        raise subprocess.TimeoutExpired(cmd=[what], timeout=0)
    return left


# One entry of a custom-format archive's table of contents, as pg_restore
# --list prints it: "1234; 0 5678 TABLE DATA public app_user routemaker".
_TOC_ENTRY = re.compile(r"^\d+;\s+\d+\s+\d+\s+TABLE DATA\s+(\S+)\s+(\S+)", re.MULTILINE)


def backup_excluded_schemas() -> tuple[str, ...]:
    """The spare copies of the segment tables, left out of the nightly dump: the retired
    schema a swap keeps for its rollback (`live_old`), the rebuild's `staging` (built, or left by
    a build that did not swap; a pg_dump reading it would also hold locks a rebuild running
    across 07:00 drops and alters), the beta's staged update (`live_next`,
    scripts/beta/receive-data.sh) and the tables its rollback by rename sets aside (`live_bad`,
    docs/BETA-RUNBOOK.md), and the rated junctions staged and set aside the same way
    (`junction_next`, `junction_old`). Each is a whole copy of the live tables, so
    keeping them would double or triple every dump and its restore time, and neither is
    something a restore from a backup goes back to: a restore brings back `live`, the graph
    it was taken from. (After such a restore `rollback_rebuild` refuses, for want of a
    retired schema, rather than rolling back to nothing.)"""
    from django.conf import settings

    live = settings.SEGMENT_SCHEMA_LIVE
    return (
        settings.SEGMENT_SCHEMA_RETIRED,
        settings.SEGMENT_SCHEMA_STAGING,
        f"{live}_next",
        f"{live}_bad",
        "junction_next",
        "junction_old",
    )


def verify_dump_listing(listing: str) -> list[str]:
    """The tables whose data the archive carries, or a failure naming why not.

    An archive with no data entries at all is a dump of nothing - a wrong
    database name produces exactly that, and pg_dump exits zero. An archive
    carrying data for an excluded table is the leak the exclusion exists for.
    """
    tables = [f"{schema}.{table}" for schema, table in _TOC_ENTRY.findall(listing)]
    if not tables:
        raise BackupVerificationFailed("the archive carries no table data at all")
    leaked = [t for t in tables if t.rsplit(".", 1)[1] in BACKUP_EXCLUDED_TABLES]
    if leaked:
        raise BackupVerificationFailed(f"the archive carries data it must exclude: {leaked}")
    return tables
