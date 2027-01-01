"""Correct the levels of some roads on the live map from an override file (`manage.py spot_fix`),
by the build's own code, in one transaction with an undo file. What it does, leaves and refuses:
docs/OPERATIONS.md, "A mistake found in a finished map: stop, or spot fix".
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from pipeline import overrides, writers
from routemaker import agency_lts, sidewalks
from routemaker.facility import SHARED_SIDEWALK_PREFIX
from routemaker.stress import BESIDE_BUSY_ROAD_RULE, ESTIMATED_RULE, Stress, StressResult

from . import audit, segment_info, stress_edits
from .models import AuditLogEntry, Override, StressEdit

logger = logging.getLogger(__name__)

# More ways than this is a build to stop, not to fix. Our default, unmeasured.
MAX_WAYS = 500
METRES_PER_MILE = 1609.344
UNDO_KIND = "spot_fix undo"
# Rules the build applies after the override rows, from the roads beside a way or its own tags.
# The live row does not keep what a sidewalk's rule was decided on, so a sidewalk waits.
SIDEWALK_RULES = (sidewalks.RULE, sidewalks.LAST_RESORT_RULE)
SIDEWALK_COLUMNS = ("sidepath_name", "is_trail_class", "map_class")
AFTER_ROWS_RULES = (BESIDE_BUSY_ROAD_RULE, "closed to motor traffic: an off-road path")
# The rule of a way whose override row was taken off, where no map at hand says it.
UNKNOWN_RULE = "classifier (its rule is written by the next map build)"


class Refused(Exception):
    """Nothing was written; the message says why."""


@dataclass
class Road:
    way: int
    miles: float
    old: float
    new: float


@dataclass
class Report:
    """What a run changed, or would."""

    roads: list[Road] = field(default_factory=list)
    # {way: why the live map keeps its level}: its row, where one was loaded, is for the build.
    left: dict[int, str] = field(default_factory=dict)
    # Whether any override row was written, a live row changed or not.
    rows_changed: bool = False
    edit: int | None = None
    undo_file: Path | None = None

    @property
    def nothing(self) -> bool:
        return not self.roads and not self.rows_changed


class _Rollback(Exception):
    pass


# --- What the build would give a live row --------------------------------------------


def _held(row: dict) -> dict:
    held = row.get("stress_ratings")
    return (json.loads(held) if isinstance(held, str) else held) or {}


def state_of(row: dict, value: dict) -> dict | str:
    """The columns the build gives this live row under an override row's `value`, or why the
    live map cannot say (`Report.left`)."""
    way = 0  # any key: one way at a time
    problem = overrides.stress_value_problem(value)
    if problem:
        return f"its override row was changed by hand and cannot be read: {problem}"
    rule = str(row[stress_edits.RULE_COLUMN] or "")
    if (
        rule in SIDEWALK_RULES
        or str(row.get("sidepath_name") or "").startswith(SHARED_SIDEWALK_PREFIX)
        or (row.get("is_trail_class") and row.get("map_class") == "hidden")
    ):
        return "it is a sidewalk, whose level also depends on the road beside it"
    adjusted = stress_edits.is_adjusted(row)
    base = stress_edits.classifier_step(row)
    floor = value.get("at_least") is True
    raw = overrides.step_of(value)
    level = agency_lts.row_level(value["adjustment_id"], raw)
    held = _held(row)
    formula = held.get("formula")
    if value.get("half") and stress_edits.HALF_COLUMN not in row:
        return "the live map has no half steps yet (add_stress_half_column)"
    if base is None:
        if (
            row.get("stress_adjustment_id") == value["adjustment_id"]
            and stress_edits.current_step(row) == level
        ):
            floor = False  # already applied: the floor was above what it hides
        elif floor or (level != raw and formula is None):
            return "an earlier row hides the level the road had before it"
    later = rule.startswith(AFTER_ROWS_RULES) or (
        row.get("is_trail_class") and ESTIMATED_RULE in rule
    )
    if floor and not adjusted and later:
        return "its level was set by a later step of the build, which a floor comes before"
    before = value["tier"] if base is None else base
    results = {way: _result(row, before, stress_edits.FLOOR_MET_RULE if adjusted else rule)}
    value = value if floor or not value.get("at_least") else {**value, "at_least": False}
    overrides.apply_stress(results, [overrides.Override("stress", way, value)])
    state = _columns_of(results[way])
    if base is None:
        # What the hidden row replaced is not known, so nothing is said of it.
        for column in ("stress_computed_tier", "stress_computed_half"):
            state[column] = None
        state["stress_adjustment_direction"] = None
    return {column: v for column, v in state.items() if column in row}


def _result(row: dict, step: float, rule: str) -> StressResult:
    """The way as the build held it with no override row: at `step`, with the row's ratings."""
    held = _held(row)
    formula = held.get("formula")
    return StressResult(
        tier=Stress(int(step)),
        half=step != int(step),
        rule=rule,
        unsmoothed_tier=row.get("stress_unsmoothed_tier"),
        formula_tier=None if formula is None else Stress(formula),
        formula_rule=held.get("formula_rule"),
        formula_half=held.get("formula_half") is True,
        agency_ratings=tuple(
            agency_lts.AgencyRating(r["agency"], r["level"], r.get("read_as"), r.get("note"))
            for r in held.get("agencies", ())
        ),
    )


def _columns_of(result: StressResult) -> dict:
    """The columns the build writes for `result`."""
    names = [c for c in stress_edits.ADJUSTMENT_COLUMNS if c != "stress_computed_half"]
    return {
        stress_edits.TIER_COLUMN: int(result.tier),
        stress_edits.RULE_COLUMN: result.rule,
        stress_edits.HALF_COLUMN: writers._half(result),
        **dict(zip(names, writers._adjustment_columns(result), strict=True)),
        "stress_computed_half": writers._computed_half(result),
        "stress_unsmoothed_tier": writers._tier_or_none(result.unsmoothed_tier),
        "stress_ratings": writers._ratings_json(result),
        "walkers": writers._walkers(result),
    }


# --- The same on a map swapped in since ----------------------------------------------


def _live_row(way: int) -> Override | None:
    return next(iter(stress_edits._live_overrides([way])), None)


def stands(edit: StressEdit, way: int) -> bool:
    """Whether the way's live override row, or its having none, is what the edit left."""
    row = _live_row(way)
    return (row and row.pk) == next(p["override"] for p in edit.override_rows if p["way"] == way)


def _piece(states: dict, way: int, key: str) -> dict:
    """The way's piece `key`, or its first where another map cut it into fewer."""
    return states.get(key) or next(v for k, v in states.items() if k.startswith(f"{way}:"))


def replay(schema: str, edit: StressEdit, way: int) -> dict:
    """{"way:ordinal": state} that gives the way what a build with its live override row writes,
    on a map a spot fix (or its undo) was not made on (`stress_edits.reapply_since`)."""
    live = stress_edits.read_rows(schema, _read_columns(schema), [way], lock=True)
    pinned = _live_row(way)
    states = {}
    for key, row in live.items():
        made = _piece(edit.after, way, key)
        if pinned:
            state = state_of(row, pinned.value)
        else:
            state = _without_row(row, made, _piece(edit.before, way, key))
        if isinstance(state, str):
            # As it was made on the old map, but only where that raises the road, or takes off
            # an undone fix's row that this map was built with.
            if edit.action == StressEdit.Action.UNDO:
                fixed = _piece(edit.before, way, key).get("stress_adjustment_id")
                carry = fixed is not None and row.get("stress_adjustment_id") == fixed
            else:
                carry = stress_edits.current_step(made) > stress_edits.current_step(row)
            logger.warning(
                "spot fix %s on way %s, on a new map: %s; %s",
                edit.pk,
                way,
                state,
                "its level is the old map's" if carry else "left as the map has it",
            )
            if not carry:
                continue
            state = _carried(row, made)
        states[key] = state
    return states


def _without_row(row: dict, made: dict, fixed: dict) -> dict | str:
    """The columns of a way whose override row an undo took off: `made` is what the undo left,
    `fixed` what the row it took off had given."""
    if not stress_edits.is_adjusted(row):
        return {"walkers": None} if "walkers" in row else {}
    if row["stress_adjustment_id"] != fixed.get("stress_adjustment_id"):
        return {}  # another way's row, which the build moved here when OSM split that way
    base = stress_edits.classifier_step(row)
    if base is None:
        return "the row taken off hides the level the road had before it"
    if stress_edits.is_adjusted(made) or base < stress_edits.current_step(made):
        # A later step of the build raised it, or another row had it: not known from this map.
        return "the level under the row taken off is lower than the road had before the fix"
    same = base == stress_edits.current_step(made)
    result = _result(row, base, made[stress_edits.RULE_COLUMN] if same else UNKNOWN_RULE)
    if same:
        result = replace(result, unsmoothed_tier=made.get("stress_unsmoothed_tier"))
    return {column: v for column, v in _columns_of(result).items() if column in row}


def _carried(row: dict, made: dict) -> dict:
    """`made` on another map's row, which keeps its own agencies' and formula's ratings."""
    state = {c: v for c, v in made.items() if c in row and c != "stress_ratings"}
    held = _held(row)
    if held:
        held.pop("override", None)
        adjustment = made.get("stress_adjustment_id")
        if adjustment is None:
            held["used"] = _held(made).get("used", agency_lts.FORMULA_USED)
        else:
            used = agency_lts.adjustment_source(adjustment)
            level = stress_edits.current_step(made)
            held |= {
                "used": used,
                "override": {
                    "source": used,
                    "name": agency_lts.source_name(used),
                    "level": level,
                },
            }
        state["stress_ratings"] = json.dumps(held)
    return state


# --- The override rows, for the undo file --------------------------------------------


def _row_dict(row: Override) -> dict:
    out = {}
    for f in Override._meta.concrete_fields:
        value = getattr(row, f.attname)
        out[f.attname] = value.isoformat() if isinstance(value, datetime) else value
    return out


def _snapshot(ways: list[int]) -> list[dict]:
    rows = Override.objects.filter(kind=Override.Kind.STRESS, osm_way_id__in=ways)
    return [_row_dict(row) for row in rows.select_for_update().order_by("id")]


def _links(rows: list[dict]) -> list[list]:
    """[model, field, row id, override id] of everything that points at the rows, which deleting
    a row the file retires sets to null."""
    pks = [row["id"] for row in rows]
    return [
        [rel.related_model._meta.label, rel.field.attname, pk, target]
        for rel in Override._meta.related_objects
        if rel.related_model is not Override
        for pk, target in rel.related_model.objects.filter(
            **{f"{rel.field.attname}__in": pks}
        ).values_list("pk", rel.field.attname)
    ]


def _restore(before: list[dict], after: list[dict], links: list[list]) -> None:
    from django.apps import apps

    keep = {row["id"] for row in before}
    ids = [row["id"] for row in after]
    Override.objects.filter(pk__in=[pk for pk in ids if pk not in keep]).delete()
    # Out of the way of the one-live-row-a-way index while they are put back one at a time.
    Override.objects.filter(pk__in=ids).update(approved=False)
    for row in before:
        values = {f.attname: f.to_python(row[f.attname]) for f in Override._meta.concrete_fields}
        Override(**values).save_base(raw=True)
    for label, attname, pk, target in links:
        apps.get_model(label).objects.filter(pk=pk).update(**{attname: target})


def _record_restored(actor, label: str, rows_now: list[dict], before: list[dict]) -> None:
    """An audit entry for each override row the undo took off or put back, as every other change
    of one has: a cloud build that copied the rows between the fix and its undo is told by them
    (`import_cloud_build.withdrawn_overrides`, which takes `add` for a row no copy held, so a
    row put back is a `change`)."""
    from .management.commands.load_access_overrides import LEVEL_UNCHANGED, level_change

    was, back = {r["id"]: r for r in rows_now}, {r["id"]: r for r in before}
    for pk in sorted(was.keys() | back.keys()):
        old, new = was.get(pk), back.get(pk)
        if old == new:
            continue
        if new is None:
            what = f"taken off; {json.dumps(old['value'])}"
        elif old is None:
            what = f"put back; {json.dumps(new['value'])}"
        else:
            what = (
                f"value, reason, evidence; {json.dumps(old['value'])} -> "
                f"{json.dumps(new['value'])}; "
                f"{level_change(old['value'], new['value']) or LEVEL_UNCHANGED}"
            )
        detail = f"way {(new or old)['osm_way_id']}; {what}; spot_fix undo of {label}"
        allowed = AuditLogEntry.Outcome.ALLOWED
        # Each action by name: account deletion sorts them (test_account_deletion.py).
        if new is None:
            audit.record(actor, "delete", "override", pk, allowed, detail=detail)
        else:
            audit.record(actor, "change", "override", pk, allowed, detail=detail)


# --- Reading the file and the live table ---------------------------------------------


def _parsed(label: str, text: str) -> list[dict]:
    """The file's stress rows; Refused for what only a build can do."""
    from .management.commands.load_access_overrides import parse_file, parse_retired

    rows, retired = parse_file(text, label), parse_retired(text, label)
    if any(row["kind"] != "stress" for row in [*rows, *retired]):
        raise Refused(
            "the file opens or closes roads to bikes (access rows), which the routers obey only "
            "after a map build: load it with load_overrides"
        )
    if not rows and not retired:
        raise Refused("the file has no level rows")
    ways = {row["osm_way_id"] for row in rows}
    bare = sorted({row["osm_way_id"] for row in retired} - ways)
    if bare:
        raise Refused(
            f"the file takes a row off way(s) {bare[:10]} and puts none in its place: the live "
            "map does not keep the level under it, so load it with load_overrides for the next "
            "build"
        )
    if len(ways) > MAX_WAYS:
        raise Refused(
            f"the file names {len(ways)} ways, over the limit of {MAX_WAYS} (our default, "
            "unmeasured): that many wrong roads is a map to build again"
        )
    return rows


def _read_columns(schema: str) -> list[str]:
    have = segment_info.live_columns(schema)
    columns = stress_edits.spot_fix_columns(schema)
    return [*columns, *(c for c in SIDEWALK_COLUMNS if c in have)]


def _live() -> tuple[str, int, list[str]]:
    """The live map now: read it once the ways are locked, or a swap can come between."""
    schema = stress_edits.live_schema()
    oid = stress_edits.live_oid(schema)
    columns = stress_edits.spot_fix_columns(schema)
    if oid is None or not columns:
        raise Refused("there is no live map to fix")
    return schema, oid, columns


def _miles(schema: str, ways: list[int]) -> dict[int, float]:
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT osm_way_id, sum(ST_Length(geometry::geography)) FROM {schema}.segment "
            "WHERE osm_way_id = ANY(%s) GROUP BY 1",
            [ways],
        )
        return {int(way): metres / METRES_PER_MILE for way, metres in cursor.fetchall()}


def _roads(schema: str, ways: list[int], old: dict, new: dict) -> list[Road]:
    """Each way with its highest piece's level in `old` and, for the same pieces, in `new`."""
    miles = _miles(schema, ways)
    roads = []
    for way in ways:
        keys = [k for k in old if k.startswith(f"{way}:")]
        levels = (max(stress_edits.current_step(rows[k]) for k in keys) for rows in (old, new))
        roads.append(Road(way, miles[way], *levels))
    return roads


def _asked_for(live: dict, row: dict) -> bool:
    """Whether the way's live override row is the one the file asks for."""
    from .management.commands.load_access_overrides import same_value

    if overrides.walkers_only(row["value"]):
        return live.get("walkers") == row["value"]["walkers"]
    return same_value(live, row["value"])


def _new_states(rows: list[dict], live: dict, report: Report) -> dict:
    """{"way:ordinal": state} of the live rows that differ from what the build would give."""
    way_rows: dict[int, dict] = {}
    for key, row in live.items():
        way_rows.setdefault(int(key.split(":")[0]), {})[key] = row
    pinned = {
        o.osm_way_id: o for o in stress_edits._live_overrides([r["osm_way_id"] for r in rows])
    }
    after: dict[str, dict] = {}
    for row in rows:
        way = row["osm_way_id"]
        if way not in way_rows:
            report.left[way] = "it is not on the live map"
            continue
        if way not in pinned or not _asked_for(pinned[way].value, row):
            report.left[way] = "a later change of its level stands"
            continue
        states = {k: state_of(r, pinned[way].value) for k, r in way_rows[way].items()}
        why = next((s for s in states.values() if isinstance(s, str)), None)
        if why is not None:
            report.left[way] = why
            continue
        after.update(states)
    return after


# --- The runs ------------------------------------------------------------------------


def default_undo_file(now: datetime) -> Path:
    work = Path(settings.REBUILD_WORK_DIR)
    if not work.is_dir():
        raise Refused(
            f"there is no {work} here to keep the undo file in. At home, run it in the rebuild "
            "service; on the beta, in the worker with --undo-file "
            "/data/backups/spot-fix-<date>.json (never in the api, whose folder is on the web)"
        )
    return work / "spot-fix" / f"{now.astimezone(UTC):%Y%m%dT%H%M%S%fZ}.json"


def _write_undo(path: Path, document: dict) -> None:
    """Write the undo file, readable by this account alone (it holds private reasons), never
    over another."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as error:
        raise Refused(f"{path} is already there") from error
    with open(descriptor, "w", encoding="utf-8") as handle:
        json.dump(document, handle)
        handle.flush()
        os.fsync(handle.fileno())


def run(
    label: str, text: str, actor_id: int, *, confirm: bool, undo_file: Path | None = None
) -> Report:
    """Fix the live map from the file, or (without `confirm`) say what that would do."""
    from .management.commands.load_access_overrides import Command as Loader
    from .management.commands.load_access_overrides import resolve_actor

    rows = _parsed(label, text)
    actor = resolve_actor(actor_id, attempt=confirm)
    ways = sorted(row["osm_way_id"] for row in rows)
    report = Report()
    written: Path | None = None
    try:
        with transaction.atomic():
            stress_edits._lock_ways(ways)
            schema, oid, _columns = _live()
            read = _read_columns(schema)
            rows_before = _snapshot(ways)
            links = _links(rows_before)
            live = stress_edits.read_rows(schema, read, ways, lock=True)
            Loader(stdout=StringIO()).load(label, text, actor_id, True)
            rows_after = _snapshot(ways)
            report.rows_changed = rows_after != rows_before
            after = _new_states(rows, live, report)
            stress_edits.write_rows(schema, after)
            now_live = stress_edits.read_rows(schema, read, ways)
            changed = sorted({int(k.split(":")[0]) for k in after if now_live[k] != live[k]})
            report.roads = _roads(schema, changed, {k: live[k] for k in after}, now_live)
            if not confirm or report.nothing:
                raise _Rollback
            mine = [k for k in after if int(k.split(":")[0]) in set(changed)]
            before = {k: {c: live[k][c] for c in after[k]} for k in mine}
            after = {k: {c: now_live[k][c] for c in after[k]} for k in mine}
            now = timezone.now()
            if changed:
                edit = StressEdit.objects.create(
                    at=now,
                    action=StressEdit.Action.SET,
                    override_rows=_pairs(changed, rows_before, rows_after),
                    osm_way_ids=changed,
                    before=before,
                    after=after,
                    applied_to=oid,
                    generation=stress_edits.bump_generation(schema, changed),
                    **stress_edits._actor_fields(actor),
                )
                report.edit = edit.pk
            audit.record(
                actor,
                "spot_fix",
                "stress_edit",
                report.edit or "",
                AuditLogEntry.Outcome.ALLOWED,
                detail=f"{label}: {stress_edits._summary(before, after)}",
            )
            # On disk before anything it undoes takes effect: the commit follows it.
            path = undo_file or default_undo_file(now)
            _write_undo(
                path,
                {
                    "version": 1,
                    "kind": UNDO_KIND,
                    "file": label,
                    "table": oid,
                    "edit": report.edit,
                    "ways": ways,
                    "overrides_before": rows_before,
                    "overrides_after": rows_after,
                    "links": links,
                    "live_before": before,
                    "live_after": after,
                },
            )
            written = report.undo_file = path
    except _Rollback:
        report.edit = None
    except BaseException:
        if written is not None:
            written.unlink(missing_ok=True)
        raise
    return report


def _live_ids(rows: list[dict]) -> dict[int, int]:
    return {
        r["osm_way_id"]: r["id"] for r in rows if r["approved"] and r["superseded_by_id"] is None
    }


def _pairs(ways: list[int], before: list[dict], after: list[dict]) -> list[dict]:
    """`StressEdit.override_rows`, marked a spot fix's (`stress_edits.is_spot_fix`)."""
    was, now = _live_ids(before), _live_ids(after)
    return [
        {"way": w, "override": now.get(w), "replaced": was.get(w), "spot_fix": True} for w in ways
    ]


def undo(text: str, actor_id: int, *, confirm: bool) -> Report:
    """Put back the override rows and live rows an undo file holds, exactly; Refused where any
    of them changed since, or a new map was swapped in."""
    from .management.commands.load_access_overrides import resolve_actor

    try:
        saved = json.loads(text)
    except ValueError as error:
        raise Refused("that is not an undo file") from error
    if not isinstance(saved, dict) or saved.get("kind") != UNDO_KIND or saved.get("version") != 1:
        raise Refused("that is not an undo file")
    actor = resolve_actor(actor_id, attempt=confirm)
    ways = [int(w) for w in saved["ways"]]
    before, after = saved["live_before"], saved["live_after"]
    report = Report(rows_changed=True)
    try:
        with transaction.atomic():
            stress_edits._lock_ways(ways)
            schema, oid, columns = _live()
            if oid != saved["table"]:
                raise Refused(
                    "a new map was swapped in since: make a new file with the levels you want"
                )
            live = stress_edits.read_rows(schema, columns, ways, lock=True)
            held = {k: {c: live.get(k, {}).get(c) for c in after[k]} for k in after}
            rows_now = _snapshot(ways)
            if held != after or rows_now != saved["overrides_after"]:
                raise Refused("some of these roads were changed since, so nothing was undone")
            _restore(saved["overrides_before"], rows_now, saved["links"])
            _record_restored(actor, saved["file"], rows_now, saved["overrides_before"])
            stress_edits.write_rows(schema, before)
            changed = sorted({int(k.split(":")[0]) for k in before})
            report.roads = _roads(schema, changed, after, before)
            if not confirm:
                raise _Rollback
            if changed:
                # Replayed after the fix's own edit by a later promotion or rollback.
                edit = StressEdit.objects.create(
                    action=StressEdit.Action.UNDO,
                    undoes_id=saved["edit"],
                    override_rows=_pairs(changed, rows_now, saved["overrides_before"]),
                    osm_way_ids=changed,
                    before=after,
                    after=before,
                    applied_to=oid,
                    generation=stress_edits.bump_generation(schema, changed),
                    **stress_edits._actor_fields(actor),
                )
                report.edit = edit.pk
            audit.record(
                actor,
                "spot_fix_undo",
                "stress_edit",
                report.edit or "",
                AuditLogEntry.Outcome.ALLOWED,
                detail=f"{saved['file']}: {stress_edits._summary(after, before)}",
            )
    except _Rollback:
        pass
    return report
