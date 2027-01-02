"""`manage.py import_cloud_build`: a build made on the cloud box, swapped in here.

The swap is the real one (`pipeline.promotion.perform_swap`) against real schemas and
a real tiles directory: what the command adds is the pre-flight, and what has to hold
afterwards is that the deployment looks exactly as after a rebuild run on this host,
down to `rollback_rebuild` putting the previous build back.
"""

from __future__ import annotations

import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from config.procrastinate import app
from pipeline import tiles
from pipeline.variants import Variant

pytestmark = pytest.mark.django_db(transaction=True)

OLD = "20261006T080000Z"
NEW = "20261011T093012Z"
READ_AT = "20261004T070000Z"


@pytest.fixture(autouse=True)
def no_jobs_left_over(django_db_setup, django_db_blocker):
    """Procrastinate's tables are unmanaged, so pytest-django's flush leaves a job
    another file left behind; the in-flight refusal would read it as this test's."""

    def empty() -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "TRUNCATE procrastinate_periodic_defers, procrastinate_events, "
                "procrastinate_jobs RESTART IDENTITY CASCADE"
            )

    with django_db_blocker.unblock():
        empty()
    yield
    with django_db_blocker.unblock():
        empty()


def insert_segment(schema: str, way_id: int) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            f"""INSERT INTO {schema}.segment
                (osm_way_id, ordinal, geometry, stress_tier, stress_rule)
                VALUES (%s, 0, ST_GeomFromText('LINESTRING(-77 38.9, -77.01 38.91)', 4326),
                        2, 'test')""",
            [way_id],
        )


def count(schema: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM {schema}.segment")
        return cursor.fetchone()[0]


@pytest.fixture
def deployment(segment_schemas, tmp_path, settings):
    """A host serving OLD on every graph, with NEW's tiles installed beside it and
    NEW's segments restored as the staging schema: the state import-result.sh
    leaves before it runs the command."""
    from core.models import ValhallaUpstream
    from pipeline import tiles
    from pipeline.variants import Variant

    settings.TILES_DIR = tmp_path
    for variant in Variant:
        for build in (OLD, NEW):
            (tmp_path / variant.value / build).mkdir(parents=True)
            (tmp_path / variant.value / build / "tiles.tar").write_bytes(b"tiles " + build.encode())
        tiles.promote(tmp_path, variant, OLD)
        ValhallaUpstream.objects.create(
            variant=variant.value, url=settings.VALHALLA_UPSTREAMS[variant.value], build_id=OLD
        )
    live, staging = segment_schemas
    insert_segment(live, 1)
    for way in (1, 2, 3):
        insert_segment(staging, way)
    with connection.cursor() as cursor:
        for schema in (live, staging):
            cursor.execute(
                f"INSERT INTO {schema}.offline_way VALUES (1, '{{10,11}}',"
                " ST_GeomFromText('LINESTRING(-77.03 38.9, -77.02 38.9)', 4326), 2, 0, 0, NULL)"
            )
    return tmp_path


def run(*args: str) -> str:
    out = StringIO()
    call_command("import_cloud_build", *args, stdout=out, stderr=StringIO())
    return out.getvalue()


def serving(tiles_dir) -> set[str | None]:
    from pipeline import tiles
    from pipeline.variants import Variant

    return {tiles.promoted_build_id(tiles_dir, variant) for variant in Variant}


def test_the_dry_run_checks_and_changes_nothing(deployment) -> None:
    out = run(NEW, "--overrides-read-at", READ_AT)

    assert "dry run" in out
    assert f"standard: {OLD} -> {NEW}" in out
    assert serving(deployment) == {OLD}
    assert count("staging") == 3 and count("live") == 1


def test_a_confirmed_import_is_the_swap_a_rebuild_makes(deployment) -> None:
    from core.models import AuditLogEntry, DriftReport, ValhallaUpstream
    from pipeline import tiles
    from pipeline.variants import Variant

    out = run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert serving(deployment) == {NEW}
    assert {tiles.promoted_build_id(deployment, v, tiles.PREVIOUS) for v in Variant} == {OLD}
    assert count("live") == 3, "the box's table is the live one"
    assert count("live_old") == 1, "and this host's is retired, for a rollback"
    rows = ValhallaUpstream.objects.all()
    assert {(row.build_id, row.previous_build_id) for row in rows} == {(NEW, OLD)}
    audit = AuditLogEntry.objects.get(action="import_cloud_build")
    assert NEW in audit.detail and "2026-10-04T07:00:00+00:00" in audit.detail
    assert DriftReport.objects.filter(build_id=NEW).exists(), "RECONCILE ran, as in a rebuild"
    assert "docker compose restart" in out and "predraw_stress_tiles" in out


def test_rollback_rebuild_undoes_an_import(deployment) -> None:
    run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    call_command("rollback_rebuild", "--confirm", stdout=StringIO())

    assert serving(deployment) == {OLD}
    assert count("live") == 1


def test_a_rollback_lists_the_offline_packs_of_the_map_it_puts_back(deployment) -> None:
    """A phone with no signal must not go on routing on the map just withdrawn."""
    from core.offline_packs import manifest

    run(NEW, "--overrides-read-at", READ_AT, "--confirm")
    assert manifest()["build_id"] == NEW
    call_command("rollback_rebuild", stdout=StringIO())
    assert manifest()["build_id"] == NEW, "the dry run changes nothing"
    call_command("rollback_rebuild", "--confirm", stdout=StringIO())
    assert manifest()["build_id"] == OLD


def test_packs_that_fail_leave_the_rollback_standing(deployment, monkeypatch) -> None:
    run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    def fails(*args, **kwargs):
        raise RuntimeError("no packs")

    monkeypatch.setattr("pipeline.offline_packs.build_packs", fails)
    err = StringIO()
    call_command("rollback_rebuild", "--confirm", stdout=StringIO(), stderr=err)
    assert serving(deployment) == {OLD}
    assert "build_offline_packs" in err.getvalue()


def test_a_swap_that_fails_is_undone_and_says_so(deployment, monkeypatch) -> None:
    def fails(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr("pipeline.promotion.swap_schemas", fails)

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert "undone" in str(refused.value) and "disk full" in str(refused.value)
    assert serving(deployment) == {OLD}
    assert count("staging") == 3, "the import can be tried again"


@pytest.mark.parametrize("confirm", [(), ("--confirm",)], ids=["dry", "confirm"])
@pytest.mark.parametrize("status", ["todo", "doing"])
def test_it_is_refused_while_a_rebuild_is_in_flight(deployment, status, confirm) -> None:
    job_id = app.tasks["weekly_rebuild"].defer(timestamp=0)
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE procrastinate_jobs SET status = %s::procrastinate_job_status WHERE id = %s",
            [status, job_id],
        )

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, *confirm)

    assert f"job {job_id}" in str(refused.value)
    assert serving(deployment) == {OLD}


def test_a_graph_missing_from_the_import_refuses_the_whole_of_it(deployment) -> None:
    (deployment / "weekend" / NEW / "tiles.tar").unlink()

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert f"weekend/{NEW}/tiles.tar" in str(refused.value)
    assert serving(deployment) == {OLD}


def test_a_result_with_packed_graphs_only_is_refused_plainly(deployment) -> None:
    store = deployment / "shared" / NEW
    store.mkdir(parents=True)
    (store / "store.bin").write_bytes(b"store")
    (store / "weekend.map").write_bytes(b"map")
    (deployment / "weekend" / NEW / "tiles.tar").unlink()

    with pytest.raises(CommandError, match="packed in the shared store.*only the beta can serve"):
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert serving(deployment) == {OLD}


def test_a_build_already_served_is_refused(deployment) -> None:
    with pytest.raises(CommandError) as refused:
        run(OLD, "--overrides-read-at", READ_AT)

    assert f"already serving {OLD}" in str(refused.value)


def test_a_build_served_as_a_spot_fixed_copy_is_refused(deployment) -> None:
    for variant in Variant:
        copy = deployment / variant.value / f"{NEW}-1"
        copy.mkdir()
        (copy / "build-config.json").write_text(json.dumps({"spot_fix": {"from": NEW}}))
        tiles._replace_symlink(deployment / variant.value / "current", copy.name)
    with pytest.raises(CommandError, match=f"already serving {NEW}"):
        run(NEW, "--overrides-read-at", READ_AT)


def test_no_staging_schema_is_refused(deployment) -> None:
    from pipeline.schema import drop_segment_schema

    drop_segment_schema("staging")

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert "no staging.segment table" in str(refused.value)
    assert serving(deployment) == {OLD}


def test_an_empty_staging_table_is_refused(deployment) -> None:
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM staging.segment")

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert "staging.segment is empty" in str(refused.value)


@pytest.mark.parametrize(
    "build_id", ["latest", "20261011T093012Z; drop schema live", "../20261011T093012Z"]
)
def test_a_build_id_no_rebuild_writes_is_refused(deployment, build_id) -> None:
    with pytest.raises(CommandError) as refused:
        run(build_id, "--overrides-read-at", READ_AT)

    assert "not a build id" in str(refused.value)


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("2026-10-04T07:00:00", "no time zone"),
        ("2999-01-01T00:00:00Z", "in the future"),
        ("29990101T000000Z", "in the future"),
        ("yesterday", "not a time"),
    ],
)
def test_a_read_at_that_is_not_a_past_utc_instant_is_refused(deployment, value, reason) -> None:
    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", value)

    assert reason in str(refused.value)


@pytest.mark.parametrize(
    "value", ["20261004T070000Z", "2026-10-04T07:00:00Z", "2026-10-04T03:00:00-04:00"]
)
def test_the_backups_name_and_iso_times_read_the_same(value) -> None:
    from datetime import UTC, datetime

    from core.management.commands.import_cloud_build import parse_read_at

    assert parse_read_at(value) == datetime(2026, 10, 4, 7, 0, tzinfo=UTC)


def test_where_the_swap_re_applies_panel_edits_it_is_given_the_backups_time(
    deployment, monkeypatch
) -> None:
    """From v0.4.0 (the stress editor) `perform_swap` re-applies the road panel's edits
    made after `overrides_read_at`; the box's copy of the database is the backup, so
    that is the backup's time. Before it there is no such parameter to pass."""
    from datetime import UTC, datetime

    from pipeline import promotion

    seen: dict = {}

    def perform_swap(tiles_dir, build_id, upstreams, overrides_read_at=None):
        seen["read_at"] = overrides_read_at
        return promotion.SwapOutcome(build_id=build_id)

    monkeypatch.setattr(promotion, "perform_swap", perform_swap)
    monkeypatch.setattr(
        "core.management.commands.import_cloud_build.reconcile.drift_report", lambda *a: None
    )

    out = run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert seen["read_at"] == datetime(2026, 10, 4, 7, 0, tzinfo=UTC)
    assert "re-applied" in out


def test_where_the_links_cannot_be_written_nothing_is_imported(deployment, monkeypatch) -> None:
    monkeypatch.setattr(
        "pipeline.tiles.unwritable_link_dirs", lambda tiles_dir: ["standard: read-only"]
    )

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert "cannot write the promotion links" in str(refused.value)
    assert serving(deployment) == {OLD}


def test_an_undo_that_did_not_finish_points_at_its_alert(deployment, monkeypatch) -> None:
    from pipeline import promotion

    def half_done(*args, **kwargs):
        raise promotion.SwapUndoIncomplete(
            RuntimeError("disk full"), ["standard still on the new build"]
        )

    monkeypatch.setattr(promotion, "perform_swap", half_done)

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    assert "A SwapUndoIncomplete alert" in str(refused.value)
    assert "was undone" not in str(refused.value)


def approve_override(at: str) -> int:
    from datetime import datetime

    from core.models import Override

    return Override.objects.create(
        kind=Override.Kind.ACCESS,
        osm_way_id=42,
        value={"bicycle": "no"},
        reason="closed",
        evidence="test",
        approved=True,
        approved_at=datetime.fromisoformat(at),
    ).id


def test_an_override_approved_after_the_copy_refuses_the_swap(deployment) -> None:
    approve_override("2026-10-03T12:00:00+00:00")
    later = approve_override("2026-10-05T12:00:00+00:00")

    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "1 access override(s) approved after 2026-10-04 07:00:00 UTC" in out
    assert f"ids {later})" in out and "--confirm alone will refuse" in out

    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")
    assert "--accept-later-overrides" in str(refused.value)
    assert serving(deployment) == {OLD}

    run(NEW, "--overrides-read-at", READ_AT, "--accept-later-overrides", "--confirm")
    assert serving(deployment) == {NEW}


def audited(action: str, row: int, at: str, detail: str = "") -> None:
    from datetime import datetime

    from core.audit import record
    from core.models import AuditLogEntry

    record(None, action, "override", row, AuditLogEntry.Outcome.ALLOWED, detail=detail)
    AuditLogEntry.objects.filter(pk=AuditLogEntry.objects.latest("id").pk).update(
        at=datetime.fromisoformat(at)
    )


@pytest.mark.parametrize("action", ["change", "delete"])
def test_an_override_changed_or_deleted_after_the_copy_refuses_the_swap(deployment, action) -> None:
    """The box's map still has the row as it was, so the swap would put it back."""
    from core.models import Override

    before, after = "2026-10-03T12:00:00+00:00", "2026-10-05T12:00:00+00:00"
    row = approve_override(before)
    audited(action, approve_override(before), before)  # in the box's copy already
    if action == "delete":
        Override.objects.filter(pk=row).delete()
    audited(action, row, after)

    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "1 override(s) changed or deleted after 2026-10-04 07:00:00 UTC" in out
    assert f"ids {row})" in out and "--confirm alone will refuse" in out
    with pytest.raises(CommandError, match="--accept-later-overrides"):
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")
    assert serving(deployment) == {OLD}
    run(NEW, "--overrides-read-at", READ_AT, "--accept-later-overrides", "--confirm")
    assert serving(deployment) == {NEW}


def test_a_row_added_and_deleted_after_the_copy_holds_nothing(deployment) -> None:
    from core.models import Override

    row = approve_override("2026-10-05T11:00:00+00:00")
    audited("add", row, "2026-10-05T11:00:00+00:00")
    Override.objects.filter(pk=row).delete()
    audited("delete", row, "2026-10-05T12:00:00+00:00")
    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "changed or deleted" not in out and "will refuse" not in out


def test_a_later_override_is_named_by_its_kind(deployment) -> None:
    from core.models import Override

    row = approve_override("2026-10-05T12:00:00+00:00")
    Override.objects.filter(pk=row).update(kind=Override.Kind.SURFACE)
    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "1 surface override(s) approved after" in out


@pytest.mark.parametrize("note_only", [True, False])
def test_a_level_a_file_changed_in_place_after_the_copy_refuses_the_swap(
    deployment, tmp_path, note_only
) -> None:
    """A half step added to a row keeps the row; a new note or walkers alone do not hold the
    swap."""
    import json
    from datetime import datetime

    from core.models import Override, User

    admin = User.objects.create(discord_user_id=881001, is_instance_admin=True)
    value = {
        "tier": 2,
        "adjustment_id": "a-stretch",
        "category": "other",
        "visibility": "public",
        "annotation_status": "approved",
        "display": "map",
        "public_note": "Quiet street.",
    }
    row = Override.objects.create(
        kind=Override.Kind.STRESS,
        osm_way_id=42,
        value=value,
        reason="rated",
        evidence="facts",
        approved=True,
        approved_at=datetime.fromisoformat("2026-10-03T12:00:00+00:00"),
    )

    def load(value: dict) -> None:
        rows = [{"kind": "stress", "osm_way_id": 42, "value": value, "reason": "r"}]
        path = tmp_path / "rows.json"
        path.write_text(json.dumps({"version": 1, "rows": [{**rows[0], "evidence": "e"}]}))
        actor = str(admin.discord_user_id)
        call_command(
            "load_access_overrides", str(path), "--actor", actor, "--confirm", stdout=StringIO()
        )

    load({**value, "public_note": "Quiet street, 25 mph.", "walkers": "few"})
    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "approved after" not in out and "--confirm alone will refuse" not in out

    if note_only:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")
        assert serving(deployment) == {NEW}
        return

    load({**value, "half": True})
    row.refresh_from_db()
    assert row.value["half"] is True
    with pytest.raises(CommandError) as refused:
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")
    assert "--accept-later-overrides" in str(refused.value)
    assert serving(deployment) == {OLD}


def test_where_panel_edits_are_re_applied_a_later_admin_override_still_refuses(
    deployment, monkeypatch
) -> None:
    """Re-applying the road panel's edits covers only the rows those edits wrote (a named
    stretch's every way included); an access override approved in the admin after the
    box's copy is still missing from the build, so it still refuses."""
    from datetime import datetime

    from core.models import StressEdit
    from pipeline import promotion

    def perform_swap(tiles_dir, build_id, upstreams, overrides_read_at=None):
        return promotion.SwapOutcome(build_id=build_id)

    monkeypatch.setattr(promotion, "perform_swap", perform_swap)
    monkeypatch.setattr(
        "core.management.commands.import_cloud_build.reconcile.drift_report", lambda *a: None
    )
    first = approve_override("2026-10-05T12:00:00+00:00")
    second = approve_override("2026-10-05T12:00:00+00:00")
    StressEdit.objects.create(
        at=datetime.fromisoformat("2026-10-05T12:00:00+00:00"),
        action=StressEdit.Action.SET,
        override_id=first,
        override_rows=[{"way": 42, "override": first}, {"way": 43, "override": second}],
        osm_way_ids=[42, 43],
    )

    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "re-applied" in out and "access override(s)" not in out

    admin = approve_override("2026-10-05T13:00:00+00:00")
    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "1 access override(s) approved after" in out and f"ids {admin})" in out
    with pytest.raises(CommandError):
        run(NEW, "--overrides-read-at", READ_AT, "--confirm")
    assert serving(deployment) == {OLD}


def test_the_dry_run_fills_reviews_queue_and_says_what_it_did(
    deployment, settings, tmp_path
) -> None:
    """Review's queue is precomputed against the build in staging, and the queues read from a
    report say so when the build sent none: this computer's own reports are never read as the
    cloud build's (a report under REBUILD_WORK_DIR/reports here is ignored)."""
    work = tmp_path / "work"
    (work / "reports").mkdir(parents=True)
    (work / "reports" / "use-sidepath-no-path.csv").write_text("osm_way_id\n1\n")
    settings.REBUILD_WORK_DIR = work
    with connection.cursor() as cursor:
        cursor.execute("UPDATE staging.segment SET stress_tier = 4 WHERE osm_way_id = 1")

    out = run(NEW, "--overrides-read-at", READ_AT)
    assert (
        "review queue, in roads (whole ways; the stress changes above count segments): 1 rebuild,"
        in out
    )
    # The two reports agree on the one road that changed.
    assert "stress changes, live -> staging: 1 segments" in out
    assert "no report from this build for: sidepath, works closure, rematch" in out
    assert (
        f"review: 1 of 1 changed roads in build {NEW} have no ruling yet (Review mode, "
        "Rebuild changes); this does not block the swap"
    ) in out

    # Given the build's own reports, they are read.
    reports = tmp_path / "cloud" / "reports"
    reports.mkdir(parents=True)
    (reports / "works-closures.csv").write_text("way_id,status\n2,closed\n")
    out = run(NEW, "--overrides-read-at", READ_AT, "--review-reports-dir", str(reports))
    assert "1 works closure" in out and "for: sidepath, rematch" in out


def test_reviews_reopenings_are_listed_apart_and_do_not_hold_the_swap(deployment) -> None:
    from datetime import datetime

    from core.models import Override, ReviewRuling

    def reopening(at: str) -> Override:
        return Override.objects.create(
            kind=Override.Kind.ACCESS,
            osm_way_id=7,
            value={"bicycle": "yes"},
            reason="Admin review, Oct 2026",
            evidence="any words at all",
            approved=True,
            approved_at=datetime.fromisoformat(at),
            source=Override.Source.REVIEW,
        )

    later = reopening("2026-10-05T12:00:00+00:00")
    out = run(NEW, "--overrides-read-at", READ_AT)
    assert (
        "1 Review reopening(s) approved after 2026-10-04 07:00:00 UTC are not in this build "
        f"(access override ids {later.pk}); they take effect at the next rebuild"
    ) in out
    assert "--confirm alone will refuse" not in out

    # One made before the box's copy and undone after it: still open in this build.
    earlier = reopening("2026-10-03T12:00:00+00:00")
    ReviewRuling.objects.create(
        queue="rebuild",
        osm_way_id=7,
        decision="reject",
        at=datetime.fromisoformat("2026-10-03T12:00:00+00:00"),
        access_override=earlier,
        undone_at=datetime.fromisoformat("2026-10-05T12:00:00+00:00"),
    )
    Override.objects.filter(pk=earlier.pk).update(approved=False, approved_at=None)
    out = run(NEW, "--overrides-read-at", READ_AT)
    assert (
        "warning: 1 Review reopening(s) undone after 2026-10-04 07:00:00 UTC are still open to "
        f"bicycles in this build (access override ids {earlier.pk})"
    ) in out


def test_the_dry_run_reports_stress_changes_by_county(deployment, settings, tmp_path) -> None:
    """The owner's review before promotion (2026-10-16): what changed, totals by county,
    from reference/counties.geojson (the jurisdiction table has no county layer)."""
    import json

    with connection.cursor() as cursor:
        cursor.execute("UPDATE staging.segment SET stress_tier = 3 WHERE osm_way_id = 1")
    reference = tmp_path / "reference"
    reference.mkdir()
    settings.REBUILD_REFERENCE_DIR = reference

    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "stress changes, live -> staging: 1 segments" in out
    assert "LTS 2 -> 3: 1 segments" in out
    assert "no county totals" in out and "--counties" in out

    ring = [[-77.1, 38.8], [-76.9, 38.8], [-76.9, 39.0], [-77.1, 39.0], [-77.1, 38.8]]
    (reference / "counties.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"NAMELSAD": "District of Columbia", "STATEFP": "11"},
                        "geometry": {"type": "Polygon", "coordinates": [ring]},
                    }
                ],
            }
        )
    )
    out = run(NEW, "--overrides-read-at", READ_AT)
    assert "  District of Columbia, DC: 1 segments" in out and "2->3 1" in out
    assert serving(deployment) == {OLD}


def test_a_segment_whose_ordinal_now_names_another_stretch_is_not_a_change(
    deployment, settings, tmp_path
) -> None:
    """OSM split way 1 between the builds: its ordinal 0 now starts elsewhere. Paired by
    key alone it read as a change of tier; it is two unpaired segments instead."""
    with connection.cursor() as cursor:
        cursor.execute(
            """UPDATE staging.segment SET stress_tier = 4, geometry =
                   ST_GeomFromText('LINESTRING(-77.005 38.905, -77.01 38.91)', 4326)
               WHERE osm_way_id = 1"""
        )
    settings.REBUILD_REFERENCE_DIR = tmp_path

    out = run(NEW, "--overrides-read-at", READ_AT)

    assert "stress changes, live -> staging: 0 segments" in out
    assert "LTS 2 -> 4" not in out
    # Ways 2 and 3 are new in staging, and way 1's segment is now unpaired both ways.
    assert "unpaired (a way new, gone, split or redrawn): 3 staging segments" in out
    assert "1 live segments" in out


def test_the_dry_run_counts_each_agencys_rated_segments(deployment) -> None:
    """v0.8.0 shipped with no agency rating on any road and nothing said so (2026-10-17):
    the import names how many segments carry each approved agency's rating, and warns at 0."""
    import json

    ratings = {
        1: {"agencies": [{"agency": "moco", "level": 2.5}], "used": "moco"},
        2: {
            "agencies": [{"agency": "moco", "level": 2}, {"agency": "mdot-sha", "level": 3}],
            "used": "moco",
        },
    }
    with connection.cursor() as cursor:
        for way, held in ratings.items():
            cursor.execute(
                "UPDATE staging.segment SET stress_ratings = %s WHERE osm_way_id = %s",
                [json.dumps(held), way],
            )
    out = run(NEW, "--overrides-read-at", READ_AT)

    assert (
        "agency stress ratings in staging: Montgomery County Planning on 2 segments (sets the "
        "tier on 2); DDOT on 0 segments (sets the tier on 0); MDOT SHA on 1 segments (sets the "
        "tier on 0)"
    ) in out
    assert "warning: no segment carries DDOT's rating" in out
    assert "carries Montgomery" not in out and "carries MDOT" not in out


def test_a_confirmed_import_builds_the_offline_packs_for_the_new_build(deployment) -> None:
    """Before 2026-11-15 only a rebuild run on the host built them, so a map fed from the
    cloud box offered no packs for off-grid riding."""
    import json

    run(NEW, "--overrides-read-at", READ_AT, "--confirm")

    manifest = json.loads((deployment / "offline-packs" / "manifest.json").read_text())
    assert manifest["build_id"] == NEW


def test_packs_that_fail_leave_the_swap_standing(deployment, monkeypatch) -> None:
    from pipeline import offline_packs

    def broken(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(offline_packs, "build_packs", broken)
    err = StringIO()
    call_command(
        "import_cloud_build",
        NEW,
        "--overrides-read-at",
        READ_AT,
        "--confirm",
        stdout=StringIO(),
        stderr=err,
    )

    assert serving(deployment) == {NEW}
    assert "no-signal maps were not built" in err.getvalue()
    assert "build_offline_packs" in err.getvalue()


def test_build_offline_packs_packs_the_build_now_served(deployment) -> None:
    import json

    out = StringIO()
    call_command("build_offline_packs", stdout=out)

    manifest = json.loads((deployment / "offline-packs" / "manifest.json").read_text())
    assert manifest["build_id"] == OLD
    assert f"for build {OLD}" in out.getvalue()


def test_build_offline_packs_refuses_where_no_build_is_served(settings, tmp_path) -> None:
    settings.TILES_DIR = tmp_path
    with pytest.raises(CommandError, match="no build is served"):
        call_command("build_offline_packs", stdout=StringIO())
