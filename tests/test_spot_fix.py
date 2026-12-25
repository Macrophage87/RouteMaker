"""`manage.py spot_fix` (core.spot_fix): an override file's levels put on the live map for just its
roads, with an undo file, against a real live segment table."""

from __future__ import annotations

import io
import json

import pytest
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

from core import spot_fix, stress_edits, stress_tiles, tile_cache
from core.management.commands import import_cloud_build
from core.models import AuditLogEntry, Override, StressEdit
from pipeline import overrides, writers
from routemaker import agency_lts, sidewalks
from routemaker.stress import BESIDE_BUSY_ROAD_RULE, Stress, StressResult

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


def test_a_cloud_build_made_before_the_fix_can_still_be_swapped_in(fix) -> None:
    first = document(row(value=value(2, "old")))
    fix(first, name="first.json")
    read_at = timezone.now()
    old = {"kind": "stress", "osm_way_id": WAY, "value": value(2, "old"), "reason": "wrong"}
    fix(document(row(tier=4), retire=[old]))
    later = import_cloud_build.later_overrides(read_at, panel_reapplied=True)
    assert later == []
    assert import_cloud_build.withdrawn_overrides(read_at, later) == []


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
