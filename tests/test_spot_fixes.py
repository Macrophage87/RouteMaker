"""Minor discrepancies are fixed or listed, not a reason to stop a build (the owner, 2026-12-25;
`pipeline.spot_fixes`): a few ways that broke a rating rule get the rule again before anything is
written, one check road of a layer that moved is listed, and both are in spot-fixes.csv however
often the build was interrupted."""

from __future__ import annotations

import csv
import json
import shutil
from dataclasses import replace
from types import SimpleNamespace

import osmium
import pytest
from django.db import connection
from rebuild_fixtures import write_reference_data
from test_rebuild_checkpoints import THROUGH_CLASSIFICATION, attempt
from test_rebuild_save_points import env, reclaimed_after, states  # noqa: F401

from pipeline import checkpoint, known_roads, run, spot_fixes
from pipeline.rebuild import Stage
from pipeline.run import ValidationFailed, assert_calm_runs, assert_long_trails
from pipeline.variants import Variant
from routemaker.agency_lts import AgencyRating
from routemaker.stress import Stress, StressAdjustment, StressResult

# Ways of the test city's quiet streets.
RURAL = (1000, 1001)  # `car_free_tier_1` leaves them at LTS 1, as it left the fire roads
RATED = 1040  # an owner row at LTS 1 on a rural road
COUNTY = 1042  # a Montgomery 5 row that lost its level
BANNED = 1044  # MDOT SHA bans it; the list of banned ways lost it
KNOWN, MOVED = 5000, 999_999


def result(tier: int, **more) -> StressResult:
    return StressResult(tier=Stress(tier), rule=more.pop("rule", "mixed traffic"), **more)


def row(adjustment_id: str, tier: int, half: bool = False, computed: int = 3) -> StressAdjustment:
    return StressAdjustment(
        adjustment_id=adjustment_id,
        tier=Stress(tier),
        computed_tier=Stress(computed),
        category="other",
        visibility="hidden",
        annotation_status="proposed",
        half=half,
    )


# --- each rule ----------------------------------------------------------------------------


def test_the_rural_floor_is_applied_again_and_too_many_ways_are_not_touched() -> None:
    tags = {w: {"highway": "residential"} for w in range(spot_fixes.MAX_WAYS + 1)}
    stress = {w: result(1) for w in tags}
    rows, problem = spot_fixes.fix_rural_floor(stress, [0, 1], tags)
    assert problem is None and [r.way for r in rows] == [0, 1]
    assert (rows[0].kind, rows[0].before, rows[0].after) == ("fixed", "LTS 1", "LTS 2")
    assert stress[0].tier is Stress.LTS2 and "rural road floor" in stress[0].rule
    stress = {w: result(1) for w in tags}
    rows, problem = spot_fixes.fix_rural_floor(stress, list(tags), tags)
    assert rows == [] and f"{len(tags)} ways" in problem and "too many" in problem
    assert all(s.tier is Stress.LTS1 for s in stress.values())


def test_a_montgomery_5_is_only_ever_raised() -> None:
    from pipeline import lts_sentinels

    stress = {
        1: result(3, adjustment=row("moco-lts5-x", 3)),
        2: result(4, adjustment=row("moco-lts5-x", 4, half=True)),
        # Avoid by our own rules, so it stays; and an owner's own row, which is his call.
        3: result(5, adjustment=row("moco-lts5-x", 5, computed=5)),
        4: result(2, adjustment=row("owner-x", 2)),
    }
    assert lts_sentinels.county_five_now(stress) == [1]
    rows, problem = spot_fixes.fix_county_five(stress, [1])
    assert problem is None and (rows[0].before, rows[0].after) == ("LTS 3", "LTS 4.5")
    assert stress[1].adjustment.step == 4.5 and stress[1].tier is Stress.LTS4
    assert lts_sentinels.county_five_now(stress) == []
    # Above 4.5 for no reason we hold: lowering it would be calmer, so it stops.
    stress[5] = result(5, adjustment=row("moco-lts5-y", 5, computed=4))
    rows, problem = spot_fixes.fix_county_five(stress, [5])
    assert rows == [] and "never makes a road calmer" in problem
    assert stress[5].tier is Stress.AVOID


def test_too_many_reopened_bans_stop() -> None:
    assert spot_fixes.closed_bans([7])[0][0].after == "closed"
    rows, problem = spot_fixes.closed_bans(range(spot_fixes.MAX_WAYS + 1))
    assert rows == [] and "MDOT SHA bans" in problem


# --- the check roads ----------------------------------------------------------------------


def long_trails(**changes) -> SimpleNamespace:
    good = {
        "unjudged_bridges": 0,
        "sentinels": {KNOWN: (3, 20_000)},
        "on_long_route": 9,
        "in_long_run": 9,
    }
    return SimpleNamespace(**{**good, **changes})


def calm_runs(**changes) -> SimpleNamespace:
    good = {"unset_named": 0, "sentinels": {1: 20_000, 2: 0}, "path_rows": 9, "street_rows": 9}
    return SimpleNamespace(**{**good, **changes})


def test_one_check_road_that_moved_or_was_rerated_is_listed() -> None:
    listed: list = []
    assert_long_trails(long_trails(), (KNOWN, MOVED), (1, 1), listed)
    assert_calm_runs(calm_runs(), (1,), (2,), (1, 1), listed)
    assert [(r.kind, r.check, r.way, r.before) for r in listed] == [
        ("listed", "long trails", MOVED, "not in the table"),
        ("listed", "calm runs", 2, "a run of 0 m"),
    ]


@pytest.mark.parametrize(
    ("check", "summary", "words"),
    [
        ("trails", long_trails(sentinels={}), "not in the segment table"),
        ("trails", long_trails(on_long_route=0), "under the floors"),
        ("trails", long_trails(unjudged_bridges=1), "did not run to the end"),
        ("calm", calm_runs(sentinels={1: 0, 2: 0}), "came out at a run of 0 m"),
        ("calm", calm_runs(street_rows=0), "under the floors"),
        ("calm", calm_runs(unset_named=1), "did not run to the end"),
    ],
)
def test_a_layer_that_did_not_come_out_still_stops(check, summary, words) -> None:
    listed: list = []
    with pytest.raises(ValidationFailed, match=words):
        if check == "trails":
            assert_long_trails(summary, (KNOWN, MOVED), (1, 1), listed)
        else:
            assert_calm_runs(summary, (1,), (2,), (1, 1), listed)
    assert listed == []


def test_a_few_lost_called_roads_are_listed_and_more_stop(monkeypatch, settings) -> None:
    def road(name: str) -> known_roads.KnownRoad:
        return known_roads.KnownRoad(name, "", 4.0, False, 0.9, "x", (((0, 0), (0, 1)),))

    roads = [road(f"Road {i}") for i in range(10)]
    lost = {"Road 0"}
    monkeypatch.setattr(known_roads, "load", lambda path: roads)
    monkeypatch.setattr(
        known_roads,
        "read",
        lambda schema, r: known_roads.KnownRoadTiers(
            r, *((0.0, 0.0) if r.road in lost else (1000.0, 1000.0)), 1000.0
        ),
    )
    settings.REBUILD_OWNER_CALLS_REFUSE = False
    listed: list = []
    assert len(run.assert_known_roads("x", "p", None, listed)) == 10
    assert [(r.check, r.way) for r in listed] == [("known roads", "Road 0")]
    lost.update(f"Road {i}" for i in range(spot_fixes.MAX_LOST_ROADS + 1))
    with pytest.raises(ValidationFailed, match="could not be checked"):
        run.assert_known_roads("x", "p", None, listed)
    assert len(listed) == 1


# --- a whole classification -----------------------------------------------------------------


@pytest.fixture
def broken(env, monkeypatch, settings):  # noqa: F811
    """The test city with a few roads that break each rating rule, an owner's row at LTS 1 on a
    rural road, and one check road the extract no longer has."""
    from django.utils import timezone

    from core.models import Override

    write_reference_data(env.root, urban=set(range(1000, 5200)) - {*RURAL, RATED})
    for way, value in ((RATED, {"tier": 1}), (COUNTY, {"tier": 3})):
        Override.objects.create(
            kind="stress",
            osm_way_id=way,
            value=value,
            reason="test",
            evidence="test",
            approved=True,
            approved_at=timezone.now(),
        )
    apply_stress, car_free = run.overrides.apply_stress, run.car_free_tier_1

    def rows_applied(stress_by_way, rows):
        found = apply_stress(stress_by_way, rows)
        county = stress_by_way[COUNTY]
        stress_by_way[COUNTY] = replace(
            county, adjustment=replace(county.adjustment, adjustment_id="moco-lts5-test")
        )
        stress_by_way[BANNED] = replace(
            stress_by_way[BANNED], agency_ratings=(AgencyRating("mdot-sha", 5.0),)
        )
        return found

    def lowered(way, stress_by_way):
        if way.osm_id in RURAL:
            stress_by_way[way.osm_id] = result(1)
        return car_free(way, stress_by_way)

    monkeypatch.setattr(run.overrides, "apply_stress", rows_applied)
    monkeypatch.setattr(run, "car_free_tier_1", lowered)
    settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS = (KNOWN, MOVED)
    settings.REBUILD_LONG_TRAIL_FLOORS = (1, 1)
    monkeypatch.setattr(
        run.trail_routes, "long_trail_summary", lambda schema, ways, run_m: long_trails()
    )
    return env


def table(settings, way: int) -> tuple:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT stress_tier, stress_half, map_class, bike_access_reason "
            f"FROM {settings.SEGMENT_SCHEMA_STAGING}.segment WHERE osm_way_id = %s",
            [way],
        )
        (found,) = cursor.fetchall()
    return found


def graph_tags(env, way: int) -> dict:  # noqa: F811
    path = env.work / f"{Variant.STANDARD.value}.osm.pbf"
    for found in osmium.FileProcessor(str(path), osmium.osm.WAY):
        if found.id == way:
            return dict(found.tags)
    raise AssertionError(f"way {way} is not in the extract")


def report(env) -> list[dict]:  # noqa: F811
    with (env.work / "reports" / spot_fixes.REPORT_NAME).open(newline="") as handle:
        return list(csv.DictReader(handle))


EXPECTED = {
    ("fixed", "rural floor", "1000", "LTS 1", "LTS 2"),
    ("fixed", "rural floor", "1001", "LTS 1", "LTS 2"),
    ("fixed", "Montgomery 5", str(COUNTY), "LTS 3", "LTS 4.5"),
    ("fixed", "MDOT SHA ban", str(BANNED), "open", "closed"),
    ("listed", "long trails", str(MOVED), "not in the table", "not changed"),
}


def said(env) -> set:  # noqa: F811
    rows = report(env)
    assert all(r["why"] for r in rows) and len(rows) == len(EXPECTED)
    return {(r["kind"], r["check"], r["way"], r["before"], r["after"]) for r in rows}


@pytest.mark.django_db(transaction=True)
def test_a_few_bad_ways_are_fixed_in_the_table_and_in_the_extracts(broken, settings) -> None:
    outcome = attempt(broken, skip=THROUGH_CLASSIFICATION)
    assert outcome.error is None, outcome.error
    for way in RURAL:
        assert table(settings, way)[:2] == (2, False)
        assert graph_tags(broken, way)["rm:stress_tier"] == "2"
    assert table(settings, COUNTY)[:2] == (4, True)
    tags = graph_tags(broken, COUNTY)
    assert tags["rm:stress_tier"] == "4" and tags["rm:stress_half"]
    assert table(settings, BANNED)[2:] == ("barred", "mdot_prohibited")
    assert graph_tags(broken, BANNED)["rm:no_bicycle"] == "mdot_prohibited"
    # The owner's row on a rural road stands, in both.
    assert table(settings, RATED)[0] == 1
    assert graph_tags(broken, RATED)["rm:stress_tier"] == "1"
    assert said(broken) == EXPECTED
    kept = checkpoint.read_classification(broken.work)["spot_fixes"]
    assert len(kept) == len(EXPECTED)


@pytest.mark.django_db(transaction=True)
def test_more_than_the_limit_stops_the_build_with_the_count(broken, monkeypatch) -> None:
    monkeypatch.setattr(spot_fixes, "MAX_WAYS", 1)
    outcome = attempt(broken, skip=THROUGH_CLASSIFICATION)
    assert outcome.error.stage is Stage.INJECT_TAGS, "before the extracts are written"
    words = str(outcome.error.cause)
    assert "2 ways (1000, 1001) on a rural road" in words and "too many to spot fix" in words
    # What was fixed before it stopped is in the report.
    assert {r["check"] for r in report(broken)} == {"Montgomery 5", "MDOT SHA ban"}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("stage", "point"),
    [
        (Stage.INSERT_BORDER_NODES, checkpoint.OVERRIDES),
        (Stage.INJECT_TAGS, checkpoint.FACILITIES),
        (Stage.WRITE_SEGMENTS, checkpoint.SEGMENTS),
        (Stage.VALIDATE_SEGMENTS, checkpoint.CLASSIFIED),
    ],
)
def test_the_report_is_whole_after_a_resume_on_another_machine(
    broken, monkeypatch, stage, point
) -> None:
    reclaimed_after(broken, monkeypatch, stage)
    shutil.rmtree(broken.work / "reports", ignore_errors=True)
    second = attempt(broken, build_id=None, skip=THROUGH_CLASSIFICATION)
    assert second.error is None, second.error
    assert second.context.resumed_from == point
    assert said(broken) == EXPECTED


@pytest.mark.django_db(transaction=True)
def test_checks_run_again_with_new_numbers_replace_what_they_listed(broken, settings) -> None:
    assert attempt(broken, skip=THROUGH_CLASSIFICATION).error is None
    settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS = (KNOWN,)
    second = attempt(broken, build_id=None, skip=THROUGH_CLASSIFICATION)
    assert second.error is None and second.context.revalidate_staging
    assert {r["kind"] for r in report(broken)} == {"fixed"}
    kept = checkpoint.read_classification(broken.work)["spot_fixes"]
    assert {r[0] for r in kept} == {"fixed"}


def test_a_row_reads_back_from_a_manifest_and_is_kept_once() -> None:
    fix = spot_fixes.SpotFix("listed", "Zoo spur", 7, "a", "b", 'why, "quoted"')
    assert spot_fixes.from_json(json.loads(json.dumps(spot_fixes.to_json([fix])))) == [fix]
    context = SimpleNamespace(spot_fixes=[])
    spot_fixes.add(context, fix, fix)
    spot_fixes.add(context, fix)
    assert context.spot_fixes == [fix]
