"""The swap, whole: tiles, the settings table, then the schema.

`swap.swap_schemas` is the rename and nothing else; its docstring says the
caller repoints the upstreams first and, until this module existed, there was
no caller. This is the caller. The order is the plan's:

1. Promote each variant's dated build to `current`, so the extract the serving
   container will load on its next start is the new one.
2. Repoint the settings table the API watches, one row per variant, recording
   the build now served and the one before it.
3. Rename staging into live.

so that the inconsistency window is a live segment table describing the older
graph rather than a graph nobody is serving. Anything failing after step 1
undoes the steps already taken, in reverse, before the error is re-raised: a
half-swapped deployment is the one state this module must never leave behind.

Which is what round 4 found this module both leaving and creating, so the undo
is now built out of state captured *before* the first write rather than out of
what each step happened to return:

- the repoint is one transaction, not a loop of saves, so a failure partway
  through it repoints no row at all. It used to leave the rows already written
  naming a build that no tile directory and no schema described - and the
  rebuild's error is retryable, so the half-repoint repeated on every attempt.
- the tile undo restores the links as they were found, including "there was no
  link at all", which is every variant's state before the second rebuild ever
  runs. `demote` moves `previous` back to `current` and there is no `previous`
  on a first rebuild, so the undo used to do nothing.
- the row undo restores the whole row. It used to write
  `previous_build_id=""`, so an undone swap left the row no longer naming the
  build before the one it was serving - the only thing `rollback` reads.
- `rollback` refuses unless there is a complete previous deployment to go back
  to. Its only gate was `rollback_swap`'s "a retired schema exists", which is
  true forever after the first swap, so a rollback after the first-ever swap
  promoted the empty schema that swap had created over the served graph, in
  silence.

Round 5 found the undo itself able to leave one, and the emergency path with
no undo at all:

- every step of the undo is attempted whatever the step before it did. One
  `restore_links` raising used to skip the other two variants and the settings
  rows, so the undo left the half-swapped deployment it exists to prevent. What
  it could not put back is attached to the error being re-raised rather than
  raised in place of it.
- `rollback` captures the links and the rows before it renames anything, and a
  failure partway through its per-variant loop restores them and re-swaps the
  schemas. Before that, a rollback that died on the second variant left one
  variant on last week's tiles and two on this week's, with the schemas already
  rolled back - a state reached by the one command whose purpose is to get out
  of one.

Round 10 found that undo's re-swap losing its lock to the API's own readers, so
`rollback` now moves the tiles and the rows first and renames last: nothing it
can fail on comes after a committed rename, and its undo never renames.

What this does not do, because no phase-1 component can: start the Valhalla
processes against the promoted extract or stop the old ones. valhalla_service
does not reload tiles at runtime, so after a promotion the serving containers
are restarted by the deploy host (`docker compose restart valhalla-<variant>`,
or the host hook that watches `current`). The settings row is what tells the
API which build a restarted container is serving.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from django.db import connection, transaction
from django.utils import timezone

from . import checkpoint, tiles
from .schema import schema_exists, validate_schema_name
from .swap import SwapInsideTransaction, SwapResult, rollback_swap, swap_schemas
from .variants import Variant

logger = logging.getLogger(__name__)


@dataclass
class SwapOutcome:
    build_id: str
    promoted: dict[Variant, str | None] = field(default_factory=dict)
    schema: SwapResult | None = None
    # Rows the road panel's edits (core.stress_edits) changed in the promoted table; -1 if
    # re-applying them failed (logged; the approved rows are still read by the next rebuild).
    edits_reapplied: int = 0


@dataclass(frozen=True)
class UpstreamState:
    """One variant's settings row as it stood before the swap wrote to it.

    `existed` is False for a variant with no row at all, which is every variant
    on a first rebuild. Restoring that state removes the row the repoint
    created, rather than leaving one behind naming no build.
    """

    existed: bool
    url: str
    build_id: str
    previous_build_id: str


class RollbackUnavailable(RuntimeError):
    """There is no complete previous deployment to roll back to."""


class TilesNotWritable(RollbackUnavailable):
    """This process cannot write the promotion links a rollback moves.

    A kind of "there is nothing to roll back to *from here*": the refusal
    `api` and `worker` give, because both bind the tiles read-only. Before
    this existed the rollback there got as far as the first `demote`; see
    `rollback` for what that cost.
    """


def refuse_unwritable_tiles(tiles_dir: Path) -> None:
    """Refuse, before anything moves, where the tile links cannot be written."""
    problems = tiles.unwritable_link_dirs(tiles_dir)
    if problems:
        raise TilesNotWritable(
            "refusing to roll back: this container cannot write the promotion links "
            f"under {tiles_dir}, so nothing was moved - " + "; ".join(problems) + ". "
            "The rollback moves them, so it runs where the tiles are mounted read-write: "
            "docker compose exec -T rebuild ./manage.py rollback_rebuild"
        )


class SwapUndoIncomplete(RuntimeError):
    """The swap failed *and* its undo could not put everything back.

    A class of its own because it is the one swap failure a retry must not be
    allowed to run on top of. An ordinary `RebuildFailed` at the SWAP stage is
    retryable by design and should be: the undo ran, the deployment is back on
    the build it was serving, and the next attempt starts from the same place
    the last one did. When the undo itself could not finish, none of that is
    true - one variant is on this week's tiles and two on last week's, or the
    settings rows name a build no tile directory describes - and a retry then
    promotes over a deployment nothing has a consistent picture of, five times,
    at up to eight hours a go. `config.procrastinate.terminal_causes` names this class,
    so the rebuild is abandoned and the alert is what the operator gets.

    It carries the original failure as `cause` as well as `__cause__`: the
    rebuild's own classification reads `RebuildFailed.cause`, and what went
    wrong first is still the thing to fix. What could not be restored is in
    `failures` and in the message, because the operator has to put it back by
    hand before anything is re-run.

    The notes `_note_undo_failures` attached to the original are carried over
    rather than left behind on it. They are the same sentences, written for the
    error an operator reads, and this is now that error.

    And it says what to put back *to*: `before` is every variant's links and
    settings row as the swap found them, one line each. The undo had that state
    and nothing else did - the repoint overwrites `previous_build_id` and
    `promote` overwrites `previous` - so without it the hand repair
    docs/OPERATIONS.md describes would be reconstructing a deployment from
    directory names.
    """

    def __init__(
        self, cause: BaseException, failures: list[str], before: list[str] | None = None
    ) -> None:
        message = (
            f"the swap failed and its undo did not complete, so this deployment is "
            f"half-restored and is not retried: {cause}. Still to put back by hand: "
            + "; ".join(failures)
        )
        if before:
            message += ". As the swap found it: " + "; ".join(before)
        super().__init__(message)
        self.cause = cause
        self.failures = list(failures)
        self.before = list(before or ())
        for note in getattr(cause, "__notes__", ()):
            self.add_note(note)


def upstream_states(upstreams: Mapping[str, str]) -> dict[str, UpstreamState]:
    """What every variant's row says now, read before anything is written.

    Read separately from the repoint, and before it, because the undo needs it
    whether the repoint finished, failed partway or never ran.
    """
    from core.models import ValhallaUpstream

    rows = {row.variant: row for row in ValhallaUpstream.objects.all()}
    states: dict[str, UpstreamState] = {}
    for variant in Variant:
        row = rows.get(variant.value)
        if row is None:
            states[variant.value] = UpstreamState(
                existed=False, url=upstreams[variant.value], build_id="", previous_build_id=""
            )
        else:
            states[variant.value] = UpstreamState(
                existed=True,
                url=row.url,
                build_id=row.build_id,
                previous_build_id=row.previous_build_id,
            )
    return states


def repoint_upstreams(build_id: str, upstreams: Mapping[str, str]) -> dict[str, UpstreamState]:
    """Write the served build onto every variant's row, all of them or none.

    Returns what each row said before, keyed by variant, so a rollback needs
    nothing else. The transaction is the point: one row per variant written in
    a bare loop meant that a failure on the third left the first two naming a
    build nothing else in the deployment had promoted, in the table the API
    watches, with the swap never made.
    """
    from core.models import ValhallaUpstream

    before = upstream_states(upstreams)
    with transaction.atomic():
        for variant in Variant:
            row, _created = ValhallaUpstream.objects.get_or_create(
                variant=variant.value, defaults={"url": upstreams[variant.value]}
            )
            row.previous_build_id = row.build_id
            row.build_id = build_id
            row.url = upstreams[variant.value]
            row.save(update_fields=["previous_build_id", "build_id", "url", "updated_at"])
    return before


def restore_upstreams(before: Mapping[str, UpstreamState]) -> None:
    """Put every row back exactly as `upstream_states` found it.

    The whole row, not the build id alone. Writing `previous_build_id=""` here
    corrupted the one column `rollback` reads: after two good swaps and one
    undone one, the row no longer named the build before the one it served.
    """
    from core.models import ValhallaUpstream

    with transaction.atomic():
        for variant, state in before.items():
            if not state.existed:
                ValhallaUpstream.objects.filter(variant=variant).delete()
                continue
            updated = ValhallaUpstream.objects.filter(variant=variant).update(
                url=state.url,
                build_id=state.build_id,
                previous_build_id=state.previous_build_id,
                updated_at=timezone.now(),
            )
            if not updated:
                # A rollback that withdrew a variant on its first build deleted
                # the row, and its undo has to put it back.
                ValhallaUpstream.objects.create(
                    variant=variant,
                    url=state.url,
                    build_id=state.build_id,
                    previous_build_id=state.previous_build_id,
                )


def sync_upstreams(tiles_dir: Path, upstreams: Mapping[str, str]) -> dict[str, UpstreamState]:
    """Make every variant's row say what its tile links say, all of them or none.

    For a deployment that installs builds by moving the links itself and never runs
    `perform_swap` (the beta: `scripts/beta/receive-data.sh files`). Without it the rows
    there stayed as its first database load from home left them, with no row for a
    variant promoted later, and the API serves a twin variant (`core.routing._promoted_row`)
    only once its row exists: Mountain Bike, Gravel and Mountain Goat were planned on the
    standard graph with both trail routers up (2026-10-28).

    A variant whose `current` is a link gets `build_id` = its target and
    `previous_build_id` = `previous`'s (or empty); one with no `current` keeps no row.
    Refused (FileNotFoundError, nothing written) when the standard graph has no `current`.
    Idempotent: a row that already matches is not written. Returns the rows as they were.
    """
    from core.models import ValhallaUpstream

    found = {variant: tiles.links(tiles_dir, variant) for variant in Variant}
    if not found[Variant.STANDARD].current:
        # An unmounted or empty tiles folder, not a deployment with no graphs: syncing it would
        # delete every row, the standard graph's with them.
        raise FileNotFoundError(
            f"{tiles_dir} has no standard/current link; is the tiles folder mounted here?"
        )
    before = upstream_states(upstreams)
    with transaction.atomic():
        for variant in Variant:
            state = found[variant]
            if state.current is None:
                ValhallaUpstream.objects.filter(variant=variant.value).delete()
                continue
            wanted = {
                "url": upstreams[variant.value],
                "build_id": state.current,
                "previous_build_id": state.previous or "",
            }
            row = ValhallaUpstream.objects.filter(variant=variant.value).first()
            if row is None:
                ValhallaUpstream.objects.create(variant=variant.value, **wanted)
            elif any(getattr(row, key) != value for key, value in wanted.items()):
                for key, value in wanted.items():
                    setattr(row, key, value)
                row.save(update_fields=[*wanted, "updated_at"])
    return before


def restore_everything(
    tiles_dir: Path,
    links_before: Mapping[Variant, tiles.TileLinks],
    rows_before: Mapping[str, UpstreamState],
) -> list[str]:
    """Put the tile links and the settings rows back, every step of it.

    Returns what could not be restored, so the caller can say so on top of the
    failure it is already reporting rather than in place of it. Every variant
    the caller captured is put back, which has to be every variant there is: a
    `promote` that failed between its own two links returned nothing, so that
    variant is in neither the promoted set nor the untouched one, and its
    `previous` is the link that moved.

    Each step is attempted whatever the step before it did. Written as one
    unguarded sequence, the first `restore_links` to raise - a read-only
    volume, a link somebody had replaced with a directory - skipped the other
    two variants and the settings rows with them, which is the half-swapped
    deployment the undo exists to prevent, reached by the undo itself. A
    partial undo is worth having: two variants back on the served build is
    better than none, and the rows are what the API reads.
    """
    failures: list[str] = []
    for variant, state in links_before.items():
        try:
            tiles.restore_links(tiles_dir, variant, state)
        except Exception as error:  # noqa: BLE001 - collected, never swallowed
            failures.append(f"{variant.value}'s tile links ({error})")
            logger.exception("could not restore %s's tile links", variant.value)
    try:
        restore_upstreams(rows_before)
    except Exception as error:  # noqa: BLE001 - same
        failures.append(f"the settings rows ({error})")
        logger.exception("could not restore the settings rows")
    return failures


def _note_undo_failures(error: BaseException, failures: list[str], what: str) -> None:
    """Attach what the undo could not put back to the error being re-raised.

    The original error is what the caller classifies on - the rebuild's retry
    decision reads it, and `RebuildFailed` carries it - so it is raised as
    itself rather than replaced by a report about the undo. The note is how the
    operator finds out that this deployment needs a hand before the next
    attempt.
    """
    if not failures:
        return
    message = f"{what} could not restore " + "; ".join(failures)
    logger.error("%s", message)
    error.add_note(message)


def describe_state(
    links_before: Mapping[Variant, tiles.TileLinks],
    rows_before: Mapping[str, UpstreamState],
) -> list[str]:
    """One line per variant: its two links and its settings row, as captured.

    What a half-restored deployment has to be put back to by hand, in the
    terms the repair uses - a link's target build or "no link", a row's two
    build ids or "no row".
    """
    lines = []
    for variant in Variant:
        link = links_before[variant]
        row = rows_before[variant.value]
        if row.existed:
            described_row = (
                f"row build_id={row.build_id or '(empty)'} "
                f"previous_build_id={row.previous_build_id or '(empty)'}"
            )
        else:
            described_row = "no row"
        lines.append(
            f"{variant.value}: current -> {link.current or 'no link'}, "
            f"previous -> {link.previous or 'no link'}, {described_row}"
        )
    return lines


# The swap journal: what the swap found, on disk, for as long as the swap is the
# one thing that could leave the deployment half-moved. `SwapUndoIncomplete`
# carries the same lines in memory, and a SIGKILL between the promotion and the
# rename (a deploy, `compose up -d`, an OOM kill) runs no undo and raises
# nothing, so before the journal there was no record to repair from. It sits at
# the root of the tiles directory because that is the one place the rebuild
# writes and the `worker` service (`check_operations`, `unwedge_job`) can read.
SWAP_JOURNAL = "swap-journal.json"
SWAP_JOURNAL_FORMAT = 1
# `state` is SWAPPING from before the first write until the rename commits, and
# SWAPPED after it, naming the job that swapped: `unwedge_job` and the rebuild's
# own start read that to refuse re-running a job whose swap already happened.
SWAPPING = "swapping"
SWAPPED = "swapped"


def swap_journal_path(tiles_dir: Path) -> Path:
    return Path(tiles_dir) / SWAP_JOURNAL


def read_swap_journal(tiles_dir: Path) -> dict | None:
    """The journal, or None where there is none.

    A file that is there but cannot be read as one is returned as an interrupted
    swap with nothing recorded, never as None: it was written by a swap, and
    "no journal" is the answer that lets a rebuild run over it.
    """
    path = swap_journal_path(tiles_dir)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as error:
        return {"state": SWAPPING, "unreadable": str(error), "before": []}
    try:
        data = json.loads(text)
    except ValueError as error:
        return {"state": SWAPPING, "unreadable": str(error), "before": []}
    if not isinstance(data, dict) or data.get("state") not in (SWAPPING, SWAPPED):
        return {"state": SWAPPING, "unreadable": "not a swap journal", "before": []}
    return data


def interrupted_swap(tiles_dir: Path) -> dict | None:
    """The journal of a swap that started and neither finished nor undid itself."""
    journal = read_swap_journal(tiles_dir)
    return journal if journal is not None and journal["state"] == SWAPPING else None


def swapped_job(tiles_dir: Path) -> int | None:
    """The job id of the last swap that committed its rename, if one is recorded."""
    journal = read_swap_journal(tiles_dir)
    if journal is None or journal["state"] != SWAPPED:
        return None
    job_id = journal.get("job_id")
    return job_id if isinstance(job_id, int) else None


def describe_interrupted_swap(journal: Mapping) -> str:
    """The operator's sentence for an interrupted swap: what it was, what to put back."""
    if journal.get("unreadable"):
        found = f"its journal could not be read ({journal['unreadable']})"
    else:
        found = "as the swap found it: " + "; ".join(journal.get("before") or ["(nothing)"])
    return (
        f"a swap to build {journal.get('build_id') or '(unknown)'} (job "
        f"{journal.get('job_id') or 'unknown'}, started {journal.get('started_at') or 'unknown'}) "
        f"neither finished nor undid itself; {found}. Put the tile links and the settings rows "
        f'back by hand (docs/OPERATIONS.md, "A `SwapUndoIncomplete` alert or an interrupted '
        f'swap"), then remove '
        f"{SWAP_JOURNAL} from the tiles directory"
    )


def _write_swap_journal(
    tiles_dir: Path,
    build_id: str,
    job_id: int | None,
    links_before: Mapping[Variant, tiles.TileLinks],
    rows_before: Mapping[str, UpstreamState],
) -> None:
    checkpoint.atomic_write_json(
        swap_journal_path(tiles_dir),
        {
            "format": SWAP_JOURNAL_FORMAT,
            "state": SWAPPING,
            "build_id": build_id,
            "job_id": job_id,
            "started_at": timezone.now().isoformat(),
            "links": {
                variant.value: {"current": link.current, "previous": link.previous}
                for variant, link in links_before.items()
            },
            "rows": {variant: asdict(state) for variant, state in rows_before.items()},
            "before": describe_state(links_before, rows_before),
        },
    )


def _close_swap_journal(tiles_dir: Path, build_id: str, job_id: int | None) -> None:
    """Replace the journal with the record of a committed swap. Never raises: the
    swap has happened, and a journal it could not rewrite is reported, not undone."""
    try:
        checkpoint.atomic_write_json(
            swap_journal_path(tiles_dir),
            {
                "format": SWAP_JOURNAL_FORMAT,
                "state": SWAPPED,
                "build_id": build_id,
                "job_id": job_id,
                "swapped_at": timezone.now().isoformat(),
            },
        )
    except Exception:  # noqa: BLE001 - the swap stands; check_operations names the file
        logger.exception("the swap committed but its journal could not be closed")


def _discard_swap_journal(tiles_dir: Path) -> None:
    """Remove the journal of a swap that undid itself completely."""
    try:
        swap_journal_path(tiles_dir).unlink(missing_ok=True)
    except OSError:
        logger.exception("the swap undid itself but its journal could not be removed")


def _undo_swap(
    error: BaseException,
    tiles_dir: Path,
    links_before: Mapping[Variant, tiles.TileLinks],
    rows_before: Mapping[str, UpstreamState],
) -> None:
    """Put the links and rows back after `error`; `SwapUndoIncomplete` where that fails."""
    failures = restore_everything(tiles_dir, links_before, rows_before)
    _note_undo_failures(error, failures, "the swap's undo")
    if failures:
        # Not the original error, and this is the one place that is right.
        # Everything downstream classifies on the exception it is handed -
        # `terminal_causes` asks what `RebuildFailed.cause` is - and an
        # undo that did not finish changes the answer whatever the original
        # failure was: there is no consistent deployment left for a retry
        # to start from. The original is `cause` and `__cause__`, so the
        # message still names what went wrong first and the traceback still
        # shows it.
        raise SwapUndoIncomplete(
            error, failures, describe_state(links_before, rows_before)
        ) from error


def perform_swap(
    tiles_dir: Path,
    build_id: str,
    upstreams: Mapping[str, str],
    overrides_read_at: datetime | None = None,
    job_id: int | None = None,
) -> SwapOutcome:
    """Promote, repoint, rename - and undo whatever was done if a later step fails.

    The state the undo restores is also written to the swap journal before the
    first write, so a process killed partway leaves the record the undo would
    have used. A swap that commits closes the journal as SWAPPED, naming `job_id`;
    one that undoes itself completely removes it; one whose undo did not finish
    leaves it, and the next rebuild refuses until an operator has put things back.

    Once the new table is live, the road panel's edits made after `overrides_read_at` (when
    the rebuild read the approved overrides) are re-applied to it, so an edit an admin made
    while the rebuild ran is not lost (`core.stress_edits.after_promotion`). That step never
    undoes or fails the promotion.
    """
    outcome = SwapOutcome(build_id=build_id)
    links_before = {variant: tiles.links(tiles_dir, variant) for variant in Variant}
    rows_before = upstream_states(upstreams)
    # Before anything moves, and outside the `try`: a journal that cannot be
    # written refuses the swap with nothing to undo.
    _write_swap_journal(tiles_dir, build_id, job_id, links_before, rows_before)
    try:
        for variant in Variant:
            outcome.promoted[variant] = tiles.promote(tiles_dir, variant, build_id)
        repoint_upstreams(build_id, upstreams)
        outcome.schema = swap_schemas()
    except Exception as error:
        logger.error("swap failed after promoting %s; undoing", list(outcome.promoted))
        # Every variant, not only the ones `promote` returned for: a promotion
        # that failed between its own two links is in neither set, and its
        # `previous` is the link that moved.
        _undo_swap(error, tiles_dir, links_before, rows_before)
        _discard_swap_journal(tiles_dir)
        raise
    _close_swap_journal(tiles_dir, build_id, job_id)
    from core import segment_info, stress_edits

    # Another table is live: none of its columns are taken from the one it replaced (CH-1).
    segment_info.forget_columns()
    outcome.edits_reapplied = stress_edits.after_promotion(overrides_read_at)
    return outcome


def swap_graphs(tiles_dir: Path, build_id: str, upstreams: Mapping[str, str]) -> None:
    """Serve `build_id`'s graphs over the live table as it is (`core.router_fix`).

    Only `current` and the rows' `build_id` move. `previous` and `previous_build_id` go on
    naming the build that the retired schema is of, so `rollback` still finds one deployment
    to go back to. Journal and undo are `perform_swap`'s; a journal naming the job of the
    last whole swap is put back as it was, since `unwedge_job` reads it.
    """
    from core.models import ValhallaUpstream

    if interrupted := interrupted_swap(tiles_dir):
        raise RuntimeError(describe_interrupted_swap(interrupted))
    last = read_swap_journal(tiles_dir)
    links_before = {variant: tiles.links(tiles_dir, variant) for variant in Variant}
    rows_before = upstream_states(upstreams)
    _write_swap_journal(tiles_dir, build_id, None, links_before, rows_before)
    try:
        for variant, link in links_before.items():
            tiles.restore_links(tiles_dir, variant, tiles.TileLinks(build_id, link.previous))
        ValhallaUpstream.objects.filter(variant__in=[v.value for v in Variant]).update(
            build_id=build_id, updated_at=timezone.now()
        )
    except Exception as error:
        _undo_swap(error, tiles_dir, links_before, rows_before)
        _put_back_journal(tiles_dir, last)
        raise
    _put_back_journal(tiles_dir, last)


def _put_back_journal(tiles_dir: Path, last: dict | None) -> None:
    """Never raises: the links and rows are whole, moved or put back, whatever this does."""
    if last is None:
        _discard_swap_journal(tiles_dir)
        return
    try:
        checkpoint.atomic_write_json(swap_journal_path(tiles_dir), last)
    except Exception:  # noqa: BLE001 - as `_close_swap_journal`
        logger.exception(
            "every graph link and settings row is in place, but the swap journal could not be "
            "put back, so this swap reads as an interrupted one: make %s say %s",
            swap_journal_path(tiles_dir),
            json.dumps(last),
        )


def _retired_holds_a_graph(retired: str) -> bool:
    """Whether the retired schema is a graph or the empty one a swap created.

    `swap_schemas` creates an empty live schema on a fresh deployment so that
    the first rename has something to move out of the way, and that empty
    schema is what the first swap retires. Rolling back to it is how a
    five-segment live table became a zero-segment one with nothing raised.
    """
    validate_schema_name(retired)
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", [f"{retired}.segment"])
        if cursor.fetchone()[0] is None:
            return False
        # Whether there is a row, not how many: counting a retired graph is a
        # sequential scan over a few million rows to answer a question the
        # first one settles.
        cursor.execute(f"SELECT EXISTS (SELECT 1 FROM {retired}.segment LIMIT 1)")
        return cursor.fetchone()[0]


def rollback_target(tiles_dir: Path) -> dict[Variant, str | None]:
    """The build each variant would go back to, or a refusal naming what is missing.

    `rollback_swap`'s own gate is that a retired schema exists, which is true
    forever after the first swap and says nothing about whether that schema,
    those tiles and those rows describe one deployment that was once served. So
    this checks all three parts of a previous build - the settings rows, the
    `previous` tile links, and a retired schema with a graph in it - and
    refuses before anything has been renamed or moved.

    A variant on its first build maps to None: it has no row naming a previous
    build and no `previous` link, and it was promoted with the build every
    other variant is serving - the weekend graph, after the first rebuild that
    built four (PUBLIC-DIALS). Its rollback withdraws it (no `current`, no
    settings row), which is the deployment as it was before that rebuild; the
    API plans a weekend ride on the standard graph when its router does not
    answer. Only when every other variant has something to go back to: a
    deployment where none does is the first-ever swap, refused as before.
    """
    from django.conf import settings

    from core.models import ValhallaUpstream

    rows = {row.variant: row for row in ValhallaUpstream.objects.all()}
    target: dict[Variant, str | None] = {}
    missing: list[str] = []
    first_builds: list = []
    for variant in Variant:
        row = rows.get(variant.value)
        if row is None:
            missing.append(f"{variant.value} has no settings row")
            continue
        if not row.previous_build_id:
            if tiles.promoted_build_id(tiles_dir, variant, tiles.PREVIOUS) is None:
                first_builds.append((variant, row))
            else:
                missing.append(f"{variant.value}'s settings row names no previous build")
            continue
        link = tiles.promoted_build_id(tiles_dir, variant, tiles.PREVIOUS)
        if link is None:
            missing.append(f"{variant.value} has no previous tile directory")
            continue
        if link != row.previous_build_id:
            missing.append(
                f"{variant.value}'s previous tiles are {link} and its settings row "
                f"names {row.previous_build_id}"
            )
            continue
        target[variant] = row.previous_build_id

    served = {rows[variant.value].build_id for variant in target}
    for variant, row in first_builds:
        if target and not missing and served == {row.build_id}:
            target[variant] = None
        else:
            missing.append(f"{variant.value}'s settings row names no previous build")

    retired = settings.SEGMENT_SCHEMA_RETIRED
    if not schema_exists(retired):
        missing.append(f"there is no {retired} schema")
    elif not _retired_holds_a_graph(retired):
        missing.append(f"{retired} holds no segments")

    if missing:
        raise RollbackUnavailable(
            "refusing to roll back: there is no previous build to go back to - "
            + "; ".join(missing)
        )
    return target


def rollback(tiles_dir: Path) -> None:
    """The operator's undo for a completed swap: the reverse of every step.

    Refuses unless every part of a previous deployment is there to go back to,
    and refuses before touching anything. Without that check its only gate was
    `rollback_swap`'s retired schema, so a rollback after the first-ever swap
    promoted that swap's empty schema over the served graph - live went from
    five segments to none, every settings row was blanked, the tiles were left
    where they were, and nothing was raised - while a rollback after a rebuild
    that failed at the swap died halfway through the rename.

    The tiles move first and the schema last - round 10's blocker was the
    other order. This used to run `rollback_swap` first, on the argument that
    the rename is the step most likely to be refused and being refused there
    leaves everything consistent. True of the rename, and it made every later
    failure the expensive kind: a `demote` refused by a read-only tiles mount
    (the `api` and `worker` services bind them `:ro`) came after both renames
    had committed, so the undo had to re-swap the schemas - and that re-swap
    takes `ACCESS EXCLUSIVE` on the segment table the API reads all day. It
    lost five attempts to an ordinary reader, raised `SwapLockTimeout`, and
    left last week's rows live under this week's tiles, with the served build's
    rows in `staging` for the next rebuild's first stage to drop.

    So the writes that can be undone without a lock go first: every variant's
    links, then the settings rows in one transaction, then the rename. A
    failure before the rename leaves the schemas untouched and puts the links
    and rows back from state captured before the first write; the rename
    itself is one transaction, so a refused rename moved no schema and the same
    undo is the whole of the repair. There is no path left on which this has to
    rename a schema to undo itself. The inconsistency window is the forward
    path's in reverse - tiles naming last week's build over a live table still
    describing this week's - and the routers go on serving what they started
    against until they are restarted either way.

    The enclosing-transaction refusal `rollback_swap` makes is made here too,
    before anything moves: it used to be the first thing that ran, and after
    the reorder the tiles would have moved before it could refuse.

    And a tiles directory it cannot write is refused before anything moves,
    by a real write probe of every variant's directory. The reorder makes that
    failure cheap; the probe makes it a refusal, naming the container, rather
    than an undo.
    """
    from django.conf import settings

    from core.models import ValhallaUpstream

    if connection.in_atomic_block:
        raise SwapInsideTransaction("rollback must not run inside an enclosing transaction")
    target = rollback_target(tiles_dir)
    refuse_unwritable_tiles(tiles_dir)
    links_before = {variant: tiles.links(tiles_dir, variant) for variant in Variant}
    rows_before = upstream_states(settings.VALHALLA_UPSTREAMS)
    try:
        for variant in Variant:
            if target[variant] is None:
                tiles.withdraw(tiles_dir, variant)
            else:
                tiles.demote(tiles_dir, variant)
        with transaction.atomic():
            for variant in Variant:
                if target[variant] is None:
                    ValhallaUpstream.objects.filter(variant=variant.value).delete()
                    continue
                ValhallaUpstream.objects.filter(variant=variant.value).update(
                    build_id=target[variant], previous_build_id="", updated_at=timezone.now()
                )
        rollback_swap()
    except Exception as error:
        logger.error("the rollback failed before its rename committed; putting the deployment back")
        # No schema to put back: `rollback_swap` is the last step and its rename
        # is one transaction, so if anything here raised, it renamed nothing.
        failures = restore_everything(tiles_dir, links_before, rows_before)
        _note_undo_failures(error, failures, "the rollback's undo")
        raise

    # The older table is live again. It predates edits an admin made in the road panel since
    # it was built; re-apply them (never raising: the rollback stands whatever this does).
    from core import segment_info, stress_edits

    # The older table may lack columns the retired one had (review CH-1).
    segment_info.forget_columns()
    stress_edits.after_rollback()
