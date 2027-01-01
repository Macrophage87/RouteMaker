"""`manage.py spot_fix` (core.spot_fix): an override file's levels put on the live map for just its
roads, with an undo file, against a real live segment table."""

from __future__ import annotations

import io
import json

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone
from test_stress_edits import (  # noqa: F401  (`_columns` and `live` are fixtures)
    FAR,
    LAT,
    LON,
    OTHER_WAY,
    RULE,
    WAY,
    _columns,
    edit,
    live,
    live_row,
    make_segment,
    make_user,
    rebuild_without_the_edit,
    seed_cache,
)

from core import audit, segment_info, spot_fix, stress_edits, stress_tiles, tile_cache
from core.management.commands import import_cloud_build
from core.models import AuditLogEntry, Override, StressEdit
from pipeline import overrides, writers
from pipeline.schema import create_segment_schema, drop_segment_schema
from routemaker import agency_lts, sidewalks
from routemaker.stress import BESIDE_BUSY_ROAD_RULE, ESTIMATED_RULE, Stress, StressResult

pytestmark = pytest.mark.django_db(transaction=True)

GONE = 987654


def value(tier=4, adjustment="fix-a-street", **more) -> dict:
    return {
        "tier": tier,
        "adjustment_id": adjustment,
        "category": "speed",
        "visibility": "public",
        "annotation_status": "approved",
        "display": "map",
        "public_note": "Fast traffic and no shoulder",
        **more,
    }


def row(way=WAY, kind="stress", **fields) -> dict:
    return {
        "kind": kind,
        "osm_way_id": way,
        "value": fields.pop("value", None) or value(**fields),
        "reason": "the level was wrong",
        "evidence": "re-rated",
    }


def document(*rows, **more) -> str:
    return json.dumps({"version": 1, "decided": "2026-12-25", "rows": list(rows), **more})


@pytest.fixture
def fix(live, tmp_path):  # noqa: F811
    """Run the command on a file's text; returns what it printed."""
    admin = make_user()

    def run(text: str, *, confirm=True, undo=False, name="undo.json") -> str:
        path = tmp_path / "file.json"
        path.write_text(text)
        out = io.StringIO()
        call_command(
            "spot_fix",
            str(path),
            actor=admin.discord_user_id,
            confirm=confirm,
            undo=undo,
            undo_file=None if undo else tmp_path / name,
            stdout=out,
        )
        return out.getvalue()

    run.undo_file = tmp_path / "undo.json"
    run.schema = live
    run.admin = admin
    return run


def everything(schema) -> dict:
    """Every row a spot fix may touch, but the logs of what was done."""
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT s::text FROM {schema}.segment s ORDER BY id")
        segments = cursor.fetchall()
        cursor.execute("SELECT o::text FROM override o ORDER BY id")
        rows = cursor.fetchall()
        cursor.execute("SELECT id, override_id, replaced_id FROM stress_edit ORDER BY id")
        return {"segments": segments, "overrides": rows, "links": cursor.fetchall()}


def test_the_levels_change_on_just_the_roads_in_the_file(fix) -> None:
    seed_cache(stress_tiles.etag_for(*stress_tiles.live_state()), 14, 0, 0)
    out = fix(document(row(tier=4)))
    assert f"way {WAY}: LTS 3 -> LTS 4, 0.11 mi" in out
    assert "1 ways, 0.11 mi: 1 busier, 0 CALMER" in out
    changed = live_row(fix.schema)
    assert (changed["stress_tier"], changed["stress_computed_tier"]) == (4, 3)
    assert changed["stress_adjustment_note"] == "Fast traffic and no shoulder"
    assert live_row(fix.schema, OTHER_WAY)["stress_tier"] == 2
    loaded = Override.objects.get()
    assert (loaded.source, loaded.approved, loaded.value) == ("file", True, value(4))
    made = StressEdit.objects.get()
    assert (made.osm_way_ids, made.generation) == ([WAY], 1)
    assert AuditLogEntry.objects.filter(action="spot_fix").count() == 1
    # A tile nowhere near the road is kept, under the new tag.
    assert tile_cache.cached(stress_tiles.etag_for(*stress_tiles.live_state()), 14, 0, 0)
    assert stress_edits.routing_pending(WAY)


def test_tiles_between_two_roads_far_apart_are_kept(fix) -> None:
    tag = stress_tiles.etag_for(*stress_tiles.live_state())
    on_road = tile_cache.tile_index(LON, LAT, 14)
    between = tile_cache.tile_index((LON + FAR[0]) / 2, (LAT + FAR[1]) / 2, 14)
    for tile in (on_road, between):
        seed_cache(tag, 14, *tile)
    fix(document(row(), row(OTHER_WAY)))
    tag = stress_tiles.etag_for(*stress_tiles.live_state())
    assert not tile_cache.cached(tag, 14, *on_road)
    assert tile_cache.cached(tag, 14, *between)


def test_a_calmer_level_is_called_out(fix) -> None:
    assert "0 busier, 1 CALMER" in fix(document(row(tier=2)), confirm=False)


def test_a_dry_run_writes_nothing_and_says_the_same(fix) -> None:
    before = everything(fix.schema)
    logged = AuditLogEntry.objects.count()
    dry = fix(document(row(tier=4)), confirm=False)
    assert everything(fix.schema) == before
    assert not StressEdit.objects.exists() and AuditLogEntry.objects.count() == logged
    assert stress_tiles.live_state()[2] == 0
    assert not fix.undo_file.exists()
    assert "dry run: nothing written" in dry
    assert dry.splitlines()[:2] == fix(document(row(tier=4))).splitlines()[:2]


def test_a_second_run_changes_nothing(fix) -> None:
    text = document(row(tier=4, half=True), row(OTHER_WAY, value=value(3, "floor", at_least=True)))
    fix(text)
    before = everything(fix.schema)
    assert "nothing to change" in fix(text, name="second.json")
    assert everything(fix.schema) == before
    assert StressEdit.objects.count() == 1
    assert not fix.undo_file.with_name("second.json").exists()


def test_a_second_run_of_a_hidden_floor_changes_nothing(fix) -> None:
    hidden = value(4, at_least=True, visibility="hidden")
    text = document(row(value=hidden))
    assert "LTS 3 -> LTS 4" in fix(text)
    out = fix(text, name="second.json")
    assert "nothing to change" in out and "left" not in out


@pytest.mark.parametrize("old", ["none", "file", "retired", "edited"])
def test_the_undo_file_puts_everything_back_exactly(fix, old) -> None:
    text = document(row(tier=4, half=True))
    if old == "file":
        fix(document(row(value=value(4, public_note="An older note"))), name="first.json")
    if old in ("retired", "edited"):
        stored = value(2, "old")
        if old == "edited":
            # The road panel's row is retired by the file, and its edit still points at it.
            stress = edit(fix.schema, fix.admin, 2).edit
            stored = stress.override.value
        else:
            Override.objects.create(
                kind="stress",
                osm_way_id=WAY,
                value=stored,
                reason="old",
                evidence="old",
                approved=True,
                approved_at=timezone.now(),
            )
        retired = {"kind": "stress", "osm_way_id": WAY, "value": stored, "reason": "wrong"}
        text = document(row(tier=4, half=True), retire=[retired])
    before = everything(fix.schema)
    fix(text)
    assert everything(fix.schema)["segments"] != before["segments"]
    undo = fix.undo_file.read_text()

    fix(undo, undo=True, confirm=False)
    assert live_row(fix.schema)["stress_half"] is True
    fix(undo, undo=True)
    after = everything(fix.schema)
    assert after["segments"] == before["segments"]
    assert after["overrides"] == before["overrides"]
    assert after["links"][: len(before["links"])] == before["links"]
    with pytest.raises(CommandError, match="changed since"):
        fix(undo, undo=True)


def test_an_undo_is_refused_once_a_road_changed_again(fix) -> None:
    fix(document(row(tier=4)))
    edit(fix.schema, fix.admin, 5)
    before = everything(fix.schema)
    with pytest.raises(CommandError, match="changed since"):
        fix(fix.undo_file.read_text(), undo=True)
    assert everything(fix.schema) == before


def test_the_panels_undo_leaves_a_spot_fix_to_its_file(fix) -> None:
    fix(document(row(tier=4)))
    made = StressEdit.objects.get()
    assert not stress_edits.can_undo(made, timezone.now())
    with pytest.raises(stress_edits.Invalid, match="undo file"):
        stress_edits.undo(fix.admin, made.pk)


def test_over_the_limit_nothing_is_written(fix, monkeypatch) -> None:
    monkeypatch.setattr(spot_fix, "MAX_WAYS", 1)
    before = everything(fix.schema)
    with pytest.raises(CommandError, match="over the limit of 1"):
        fix(document(row(), row(OTHER_WAY)))
    assert everything(fix.schema) == before


def test_opening_or_closing_a_road_is_refused(fix) -> None:
    closed = row(kind="access", value={"bicycle": "no"})
    with pytest.raises(CommandError, match="only after a map build"):
        fix(document(closed))
    assert not Override.objects.exists()


def test_taking_a_row_off_alone_is_refused(fix) -> None:
    retired = {"kind": "stress", "osm_way_id": WAY, "value": value(4), "reason": "wrong"}
    with pytest.raises(CommandError, match="none in its place"):
        fix(document(retire=[retired]))


def test_half_steps_go_up_and_down(fix) -> None:
    fix(document(row(tier=3, half=True)))
    assert (live_row(fix.schema)["stress_tier"], live_row(fix.schema)["stress_half"]) == (3, True)
    out = fix(document(row(value=value(3))), name="second.json")
    assert "LTS 3.5 -> LTS 3" in out
    changed = live_row(fix.schema)
    assert (changed["stress_tier"], changed["stress_half"]) == (3, False)


def test_a_way_not_on_the_live_map_is_named_and_the_rest_are_fixed(fix) -> None:
    out = fix(document(row(), row(GONE)))
    assert f"way {GONE}: left as it is: it is not on the live map" in out
    assert live_row(fix.schema)["stress_tier"] == 4
    # Its row is loaded, for the build to find the way again.
    assert Override.objects.filter(osm_way_id=GONE, approved=True).exists()
    assert StressEdit.objects.get().osm_way_ids == [WAY]


def test_a_road_panel_level_is_never_replaced(fix) -> None:
    edit(fix.schema, fix.admin, 5)
    before = everything(fix.schema)
    with pytest.raises(CommandError, match="changed in the road panel"):
        fix(document(row(tier=2), row(OTHER_WAY, adjustment="another")))
    assert everything(fix.schema) == before


@pytest.mark.parametrize(
    ("columns", "fields", "why"),
    [
        ({"stress_rule": sidewalks.LAST_RESORT_RULE}, {}, "sidewalk"),
        ({"is_trail_class": True, "map_class": "hidden"}, {}, "sidewalk"),
        ({"stress_adjustment_id": "older"}, {"at_least": True}, "hides the level"),
        ({"stress_rule": f"{BESIDE_BUSY_ROAD_RULE} (x)"}, {"at_least": True}, "later step"),
        (
            {"stress_rule": f"trail-class way, {ESTIMATED_RULE}", "is_trail_class": True},
            {"at_least": True},
            "later step",
        ),
    ],
)
def test_a_level_the_live_map_cannot_work_out_waits_for_the_build(
    fix, columns, fields, why
) -> None:
    make_segment(fix.schema, 77, 1, **{"rule": columns.pop("stress_rule", RULE), **columns})
    out = fix(document(row(77, value=value(2, **fields))))
    assert why in out
    assert live_row(fix.schema, 77)["stress_tier"] == 1
    assert Override.objects.filter(osm_way_id=77, approved=True).exists()


def test_a_later_promotion_replays_it_and_replays_its_undo(fix) -> None:
    read_at = timezone.now()
    fix(document(row(tier=4)))
    fixed = live_row(fix.schema)
    rebuild_without_the_edit(fix.schema)
    assert live_row(fix.schema)["stress_tier"] == 3
    stress_edits.after_promotion(read_at)
    again = live_row(fix.schema)
    assert {c: again[c] for c in stress_edits.EDIT_COLUMNS} == {
        c: fixed[c] for c in stress_edits.EDIT_COLUMNS
    }


def test_an_undone_fix_is_not_brought_back_by_a_promotion(fix) -> None:
    read_at = timezone.now()
    fix(document(row(tier=4)))
    fix(fix.undo_file.read_text(), undo=True)
    rebuild_without_the_edit(fix.schema)
    stress_edits.after_promotion(read_at)
    assert live_row(fix.schema)["stress_tier"] == 3


def test_an_undo_file_from_before_a_new_map_is_refused(fix) -> None:
    fix(document(row(tier=4)))
    rebuild_without_the_edit(fix.schema)
    with pytest.raises(CommandError, match="new map"):
        fix(fix.undo_file.read_text(), undo=True)


def not_in_a_build_from(read_at) -> list[int]:
    """The override rows `import_cloud_build` says a build copied at `read_at` lacks."""
    later = import_cloud_build.later_overrides(read_at, panel_reapplied=True)
    return sorted(later + import_cloud_build.withdrawn_overrides(read_at, later))


def retire(stored, way=WAY) -> list[dict]:
    return [{"kind": "stress", "osm_way_id": way, "value": stored, "reason": "wrong"}]


def delete_in_the_admin(fix) -> int:
    row = Override.objects.get()
    pk = row.pk
    row.delete()
    audit.record(fix.admin, "delete", "override", pk, AuditLogEntry.Outcome.ALLOWED)
    return pk


def test_a_cloud_build_made_before_the_fixes_can_still_be_swapped_in(fix) -> None:
    fix(document(row(value=value(2, "old"))), name="first.json")
    read_at = timezone.now()
    fix(document(row(tier=4), retire=retire(value(2, "old"))))
    assert not_in_a_build_from(read_at) == []
    fix(document(row(value=value(5, "new")), retire=retire(value(4))), name="third.json")
    assert not_in_a_build_from(read_at) == []


def test_a_fixed_row_deleted_since_is_not_in_a_cloud_build(fix) -> None:
    fix(document(row(tier=4)), name="first.json")
    read_at = timezone.now()
    fix(document(row(tier=4, half=True)))
    assert not_in_a_build_from(read_at) == []
    deleted = delete_in_the_admin(fix)
    assert not_in_a_build_from(read_at) == [deleted]


def test_a_row_a_fix_retired_is_told_of_once_the_fixs_own_is_deleted(fix) -> None:
    fix(document(row(value=value(2, "old"))), name="first.json")
    retired = Override.objects.get().pk
    read_at = timezone.now()
    fix(document(row(tier=4), retire=retire(value(2, "old"))))
    delete_in_the_admin(fix)
    assert not_in_a_build_from(read_at) == [retired]


def test_an_undo_tells_a_cloud_build_of_the_rows_of_ways_it_left(fix) -> None:
    """A sidewalk's row is loaded and its live level left, so no edit replays the undo."""
    make_segment(fix.schema, 77, 1, rule=sidewalks.LAST_RESORT_RULE)
    old = Override.objects.create(
        kind="stress",
        osm_way_id=77,
        value=value(2, "old"),
        reason="old",
        evidence="old",
        approved=True,
        approved_at=timezone.now(),
    )
    fix(document(row(), row(77, value=value(3, "side")), retire=retire(value(2, "old"), 77)))
    loaded = Override.objects.get(osm_way_id=77).pk
    read_at = timezone.now()
    fix(fix.undo_file.read_text(), undo=True)
    assert not_in_a_build_from(read_at) == sorted([old.pk, loaded])


def test_a_map_swapped_in_while_the_fix_waits_for_its_locks_is_the_one_fixed(
    fix, monkeypatch
) -> None:
    lock = stress_edits._lock_ways
    swaps = [True]

    def swapped(ways) -> None:
        lock(ways)
        if swaps.pop() if swaps else False:
            rebuild_without_the_edit(fix.schema)

    monkeypatch.setattr(stress_edits, "_lock_ways", swapped)
    fix(document(row(tier=4)))
    assert StressEdit.objects.get().applied_to == stress_edits.live_oid(fix.schema)
    swaps.append(True)
    with pytest.raises(CommandError, match="new map"):
        fix(fix.undo_file.read_text(), undo=True)


RATING = agency_lts.AgencyRating("mdot-sha", 4)
BASES = {
    "plain": StressResult(Stress.LTS3, RULE, volume_aadt=9000),
    "half": StressResult(Stress.LTS2, RULE, half=True),
    "smoothed": StressResult(Stress.LTS2, RULE, unsmoothed_tier=Stress.LTS4),
    "rated": StressResult(
        Stress.LTS4,
        "MDOT SHA",
        agency_ratings=(RATING,),
        formula_tier=Stress.LTS3,
        formula_rule=RULE,
    ),
    "avoid": StressResult(Stress.AVOID, "legal but avoid"),
    "rated 5": StressResult(
        Stress.LTS4,
        "Montgomery County",
        half=True,
        agency_ratings=(agency_lts.AgencyRating("moco", 5.0), RATING),
        formula_tier=Stress.LTS2,
        formula_rule="another rule",
        formula_half=True,
    ),
}
VALUES = {
    "up": value(5),
    "down": value(1, half=True),
    "floor met": value(1, at_least=True),
    "floor": value(4, at_least=True, half=True),
    "hidden": value(3, visibility="hidden"),
    "proposed": value(3, annotation_status="proposed"),
    "the county's 5": value(5, "moco-lts5-a-road"),
    "walkers": value(1, at_least=True, walkers="crowded"),
}


@pytest.mark.parametrize("base", BASES)
@pytest.mark.parametrize("changed", VALUES)
def test_a_fixed_row_is_the_row_the_build_writes(fix, segment_schemas, base, changed) -> None:
    _live, staging = segment_schemas
    line = [(LON, LAT), (LON + 0.002, LAT)]
    with_row = {61: BASES[base]}
    overrides.apply_stress(with_row, [overrides.Override("stress", 61, VALUES[changed])])
    writers.write_segments(
        staging,
        [
            writers.segment_row(60, 0, line, BASES[base]),
            writers.segment_row(61, 0, line, with_row[61]),
        ],
    )
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {fix.schema}.segment")
        cursor.execute(
            f"INSERT INTO {fix.schema}.segment SELECT * FROM {staging}.segment "
            "WHERE osm_way_id = 60"
        )
    fix(document(row(60, value=VALUES[changed])))
    built, fixed = live_row(staging, 61), live_row(fix.schema, 60)
    for each in (built, fixed):
        each.pop("id"), each.pop("osm_way_id")
    assert fixed == built


LINE = [(LON, LAT), (LON + 0.002, LAT)]


def with_row(base: StressResult, stored: dict | None) -> StressResult:
    held = {60: base}
    if stored is not None:
        overrides.apply_stress(held, [overrides.Override("stress", 60, stored)])
    return held[60]


def swap_in(schema, result: StressResult, pieces: int = 1) -> None:
    """The live map replaced by another, with way 60 as the build writes `result`."""
    staging = settings.SEGMENT_SCHEMA_STAGING
    for each in (schema, staging):
        drop_segment_schema(each)
        create_segment_schema(each)
    segment_info.forget_columns()
    writers.write_segments(
        staging, [writers.segment_row(60, n, LINE, result) for n in range(pieces)]
    )
    with connection.cursor() as cursor:
        cursor.execute(f"INSERT INTO {schema}.segment SELECT * FROM {staging}.segment")


def on_the_map(schema) -> list[dict]:
    columns = [c for c in segment_info.live_columns(schema) if c not in ("id", "osm_way_id")]
    return list(stress_edits.read_rows(schema, sorted(columns), [60]).values())


@pytest.mark.parametrize("base", BASES)
@pytest.mark.parametrize("changed", VALUES)
def test_a_fix_replayed_on_another_map_is_the_row_that_map_would_have(fix, base, changed) -> None:
    """The new map's own agencies, formula and level stand under the row, not the old map's."""
    if changed == "floor met":  # on no live row, so no edit to replay
        old = StressResult(Stress.LTS1, RULE)
        stored = value(1, half=True, at_least=True)
    else:
        old, stored = BASES["plain"], VALUES[changed]
    swap_in(fix.schema, old)
    fix(document(row(60, value=stored)))
    assert StressEdit.objects.exists()
    new = BASES[base]
    swap_in(fix.schema, with_row(new, stored), pieces=2)
    wanted = on_the_map(fix.schema)
    swap_in(fix.schema, new, pieces=2)
    stress_edits.reapply_since(None)
    assert on_the_map(fix.schema) == wanted
    assert stress_edits.reapply_since(None) == 0


@pytest.mark.parametrize("base", BASES)
@pytest.mark.parametrize("before", [None, "down", "hidden"])
@pytest.mark.parametrize("built", ["before", "between"])
def test_an_undo_replayed_on_another_map_is_the_row_that_map_would_have(
    fix, base, before, built
) -> None:
    new, fixed = BASES[base], value(4, half=True, at_least=base == "plain")
    first = VALUES.get(before)
    swap_in(fix.schema, with_row(new, first))
    if first:
        Override.objects.create(
            kind="stress",
            osm_way_id=60,
            value=first,
            reason="old",
            evidence="old",
            approved=True,
            approved_at=timezone.now(),
        )
    if first == VALUES["hidden"]:
        fixed = value(4, half=True)
    text = document(row(60, value=fixed), **({"retire": retire(first, 60)} if first else {}))
    fix(text)
    if not StressEdit.objects.exists():
        pytest.skip("the fix changed nothing here")
    fix(fix.undo_file.read_text(), undo=True)
    swap_in(fix.schema, with_row(new, first))
    wanted = on_the_map(fix.schema)
    if built == "between":
        swap_in(fix.schema, with_row(new, fixed))
    stress_edits.reapply_since(None)
    assert on_the_map(fix.schema) == wanted


def test_a_rollback_to_the_map_a_fix_was_made_on_puts_it_back_exactly(fix) -> None:
    swap_in(fix.schema, BASES["rated"])
    fix(document(row(60, value=VALUES["down"])))
    fixed = on_the_map(fix.schema)
    made = StressEdit.objects.get()
    stress_edits.write_rows(fix.schema, made.before)
    assert on_the_map(fix.schema) != fixed
    stress_edits.after_rollback()
    assert on_the_map(fix.schema) == fixed


@pytest.mark.parametrize(("level", "after"), [(2, 4), (5, 5)])
def test_a_floor_a_new_map_cannot_work_out_only_ever_raises(fix, caplog, level, after) -> None:
    """The new map set the level by a step the build takes after the override rows."""
    swap_in(fix.schema, BASES["plain"])
    fix(document(row(60, value=value(4, at_least=True))))
    swap_in(
        fix.schema, StressResult(Stress(level), BESIDE_BUSY_ROAD_RULE, agency_ratings=(RATING,))
    )
    stress_edits.reapply_since(None)
    (found,) = on_the_map(fix.schema)
    assert found["stress_tier"] == after
    assert json.loads(found["stress_ratings"])["agencies"][0]["level"] == 4
    assert "later step of the build" in caplog.text


def test_an_undo_never_lowers_a_map_that_was_built_without_the_fix(fix) -> None:
    floor = value(3, "old", at_least=True)
    swap_in(fix.schema, StressResult(Stress.LTS3, RULE))
    Override.objects.create(
        kind="stress",
        osm_way_id=60,
        value=floor,
        reason="old",
        evidence="old",
        approved=True,
        approved_at=timezone.now(),
    )
    fix(document(row(60), retire=retire(floor, 60)))
    fix(fix.undo_file.read_text(), undo=True)
    swap_in(fix.schema, StressResult(Stress.AVOID, BESIDE_BUSY_ROAD_RULE))
    built = on_the_map(fix.schema)
    stress_edits.reapply_since(None)
    assert on_the_map(fix.schema) == built


def test_an_undone_hidden_floor_goes_back_to_the_old_level(fix) -> None:
    hidden = value(4, at_least=True, visibility="hidden")
    swap_in(fix.schema, BASES["plain"])
    fix(document(row(60, value=hidden)))
    fix(fix.undo_file.read_text(), undo=True)
    swap_in(fix.schema, with_row(BASES["plain"], hidden))
    stress_edits.reapply_since(None)
    (found,) = on_the_map(fix.schema)
    assert (found["stress_tier"], found["stress_adjustment_id"]) == (3, None)


def test_a_row_edited_past_reading_does_not_stop_the_other_replays(fix) -> None:
    fix(document(row(tier=4), row(OTHER_WAY, tier=4)))
    Override.objects.filter(osm_way_id=WAY).update(value={"tier": 9})
    rebuild_without_the_edit(fix.schema)
    assert stress_edits.reapply_since(None) == 2
    assert live_row(fix.schema, OTHER_WAY)["stress_tier"] == 4


def test_the_panels_undo_over_a_fix_replays_the_fix_as_the_new_map_has_it(fix) -> None:
    floor = value(4, at_least=True)
    fix(document(row(value=floor)))
    made = edit(fix.schema, fix.admin, 2).edit
    stress_edits.undo(fix.admin, made.pk)
    rebuild_without_the_edit(fix.schema)
    with connection.cursor() as cursor:
        cursor.execute(f"UPDATE {fix.schema}.segment SET stress_tier = 5 WHERE osm_way_id = {WAY}")
    stress_edits.reapply_since(None)
    assert live_row(fix.schema)["stress_tier"] == 5


def undone(fix, *rows) -> None:
    fix(document(*rows))
    fix(fix.undo_file.read_text(), undo=True)


@pytest.mark.parametrize("built", ["before", "between"])
def test_an_undo_keeps_a_row_the_build_moved_here_from_another_way(fix, built) -> None:
    """OSM split a way: its row is on this one's segment, with no override row of its own."""
    moved, fixed = value(4, "moved"), value(5, "ours")
    base = StressResult(Stress.LTS2, RULE, half=True)
    swap_in(fix.schema, with_row(base, moved))
    undone(fix, row(60, value=fixed))
    swap_in(fix.schema, with_row(base, moved if built == "before" else fixed))
    stress_edits.reapply_since(None)
    (found,) = on_the_map(fix.schema)
    assert (found["stress_tier"], found["stress_adjustment_id"]) == (4, "moved")


def test_an_undo_beside_a_busy_road_is_not_calmer_than_before_the_fix(fix) -> None:
    """The build raises such a path after the override rows, and not where a row holds it."""
    fixed = value(4, half=True)
    swap_in(fix.schema, StressResult(Stress.LTS2, BESIDE_BUSY_ROAD_RULE))
    undone(fix, row(60, value=fixed))
    swap_in(fix.schema, with_row(StressResult(Stress.LTS1, RULE), fixed))
    stress_edits.reapply_since(None)
    (found,) = on_the_map(fix.schema)
    assert (found["stress_tier"], found["stress_half"]) == (2, False)
    assert found["stress_adjustment_id"] is None


def test_one_road_that_fails_does_not_cost_the_others_their_replay(fix, monkeypatch) -> None:
    fix(document(row(tier=4), row(OTHER_WAY, tier=4)))
    rebuild_without_the_edit(fix.schema)
    replay = spot_fix.replay

    def failing(schema, made, way):
        if way == WAY:
            raise ZeroDivisionError
        return replay(schema, made, way)

    monkeypatch.setattr(spot_fix, "replay", failing)
    stress_edits.reapply_since(None)
    assert live_row(fix.schema)["stress_tier"] == 3
    assert live_row(fix.schema, OTHER_WAY)["stress_tier"] == 4


def test_a_fixed_row_the_panel_replaced_does_not_hold_a_cloud_build(fix) -> None:
    fix(document(row(tier=4)), name="first.json")
    read_at = timezone.now()
    fix(document(row(tier=4, half=True)))
    edit(fix.schema, fix.admin, 5)
    later = import_cloud_build.later_overrides(read_at, panel_reapplied=True)
    assert import_cloud_build.withdrawn_overrides(read_at, later) == []
