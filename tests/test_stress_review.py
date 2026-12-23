"""Review: the instance admin's queue of roads to rule on (core.stress_review; the owner,
2026-10-16: "Add a mode that will allow people with admin access the ability to look at these
roads and make a ruling").

Against a real live/staging pair. Pinned here: the rebuild's changes are precomputed correctly
from the two tables, the disagreements from every rating a road holds (a pending agency's
included, and kept off the public road panel), a ruling writes the road panel's own override and
edit (or an access override for a reopening), a batch rules on many roads, every ruling is
audited and can be undone in the window, and only an instance admin reaches any of it.
"""

from __future__ import annotations

import io
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from django.db import connection
from django.test import Client
from test_stress_edits import addr, live_row, make_segment, make_user, post, sign_in

from core import segment_info, stress_edits, stress_review
from core.management.commands.import_cloud_build import later_overrides, review_reopenings
from core.models import (
    AuditLogEntry,
    Override,
    ReviewItem,
    ReviewQueueState,
    ReviewRuling,
    StressEdit,
)
from routemaker import agency_lts, sidewalks

db = pytest.mark.django_db(transaction=True)

BUILD = "20261016T120000Z"
DROP, SAME, CLOSED, RISE, NEW_ONLY, RATED, CLOSE_RATED, NARROW = range(9001, 9009)
SIDEWALK, SIDEWALK_CLOSED = 9009, 9010
SIDEWALK_LEFT, SIDEWALK_RATED = 9011, 9012
LON, LAT = -77.0300, 38.8990
RATINGS = {
    "formula": 4,
    "formula_rule": "mixed traffic, 35 mph",
    "agencies": [{"agency": "moco", "name": "Montgomery County Planning", "level": 2}],
    "used": "moco",
}
ME = "/api/me"
ITEMS = "/api/review/items"
RULE = "/api/review/rulings"


def lon_of(way: int) -> float:
    return LON + (way - 9000) * 0.01


def seg(schema, way, tier, **columns):
    make_segment(schema, way, tier, lon=lon_of(way), lat=LAT, **columns)


@pytest.fixture(autouse=True)
def _quiet_router(monkeypatch):
    segment_info.forget_columns()

    def silent(lat, lon, costing, timeout_s=None):
        raise segment_info.RouterSilent("no router in these tests")

    monkeypatch.setattr(segment_info, "locate_edges", silent)
    yield
    segment_info.forget_columns()


@pytest.fixture
def tables(segment_schemas):
    live, staging = segment_schemas
    seg(live, DROP, 4)
    seg(staging, DROP, 2, rule="agency rating: Montgomery County Planning LTS 2")
    seg(live, SAME, 2, map_class="road")
    seg(staging, SAME, 2, map_class="road")
    seg(live, CLOSED, 3)
    seg(staging, CLOSED, 3, map_class="barred")
    seg(live, RISE, 1)
    seg(staging, RISE, 2, trail_name="Oak Street")
    seg(staging, NEW_ONLY, 4)
    for schema in (live, staging):
        seg(
            schema,
            RATED,
            2,
            rule="agency rating: Montgomery County Planning LTS 2",
            stress_ratings=json.dumps(RATINGS),
        )
        seg(
            schema,
            CLOSE_RATED,
            3,
            stress_ratings=json.dumps(
                {
                    **RATINGS,
                    "formula": 3,
                    "agencies": [
                        {"agency": "moco", "name": "Montgomery County Planning", "level": 2.5}
                    ],
                }
            ),
        )
        seg(schema, NARROW, 2, rule="mixed traffic, 25 mph, single lane, narrow rural road")
    return live, staging


def items(queue) -> dict[int, ReviewItem]:
    return {i.osm_way_id: i for i in ReviewItem.objects.filter(queue=queue)}


@db
class TestPrecompute:
    def test_the_rebuild_changes_are_the_ways_whose_level_or_access_changed(self, tables) -> None:
        live, staging = tables
        assert stress_review.compute_rebuild(BUILD, live, staging) == 3
        found = items("rebuild")
        assert set(found) == {DROP, CLOSED, RISE}
        drop = found[DROP]
        assert (drop.kind, drop.old_step, drop.new_step, drop.build_id) == ("4-2", 4, 2, BUILD)
        assert drop.length_m > 100 and drop.geometry is not None and drop.score > 0
        assert found[CLOSED].kind == "closed" and found[CLOSED].new_closed
        assert found[RISE].kind == "1-2" and found[RISE].name == "Oak Street"
        out = stress_review.item_out(drop)
        assert out["kind_label"] == "LTS 4 to LTS 2" and out["reason"] == "LTS 4 to LTS 2"
        # The words are made when shown, from the rows the item keeps.
        assert out["new_source"] == "Montgomery County Planning"
        assert out["old_source"] == "Starting estimate"
        # The queue's order: the size of the change along the road, a closure counted as 4.
        assert found[CLOSED].score > found[DROP].score > found[RISE].score
        assert out["length"].endswith("km)") and " mi (" in out["length"]
        # Computed again, the queue is replaced, not doubled.
        stress_review.compute_rebuild(BUILD, live, staging)
        assert ReviewItem.objects.filter(queue="rebuild").count() == 3

    def test_a_ridden_sidewalks_level_change_is_no_rebuild_change(self, tables) -> None:
        """The owner, 2026-10-22: the sidewalk rule moved 240,260 ways into the list."""
        live, staging = tables
        seg(live, SIDEWALK, 1)
        seg(staging, SIDEWALK, 4, rule=sidewalks.LAST_RESORT_RULE)
        seg(live, SIDEWALK_CLOSED, 1)
        seg(staging, SIDEWALK_CLOSED, 3, rule=sidewalks.RULE, map_class="barred")
        assert stress_review.compute_rebuild(BUILD, live, staging) == 4
        found = items("rebuild")
        assert SIDEWALK not in found
        # a sidewalk that closes (or opens) is still a change
        assert found[SIDEWALK_CLOSED].kind == "closed"

    def test_a_sidewalk_no_longer_ridden_is_no_rebuild_change(self, tables) -> None:
        """A calm road's sidewalk leaves the ridden set (the owner, 2026-12-10, "don't bother
        showing or routing sidewalks on calm roads"): its level falls back to the footway's,
        which is no road's change. One an override row now rates is listed."""
        live, staging = tables
        seg(live, SIDEWALK_LEFT, 4, rule=sidewalks.LAST_RESORT_RULE)
        seg(staging, SIDEWALK_LEFT, 1, rule="trail-class way")
        seg(live, SIDEWALK_RATED, 4, rule=sidewalks.LAST_RESORT_RULE)
        seg(staging, SIDEWALK_RATED, 2, rule="override", stress_adjustment_id=7)
        stress_review.compute_rebuild(BUILD, live, staging)
        found = items("rebuild")
        assert SIDEWALK_LEFT not in found
        assert SIDEWALK_RATED in found

    def test_disagreements_count_a_whole_step_and_a_pending_agency(self, tables) -> None:
        _live, staging = tables
        pending = {SAME: [("arlington", 4.0)]}
        stress_review.compute_disagreements(staging, pending=pending)
        found = items("disagreement")
        assert set(found) == {RATED, SAME}
        rated = found[RATED]
        assert rated.spread == 2 and rated.sources == ["formula", "moco"]
        same = found[SAME]
        assert same.sources == ["arlington", "formula"]
        named = {s["key"]: s for s in same.details["sources"]}
        assert named["arlington"]["name"] == "Arlington (pending permission)"
        assert named["arlington"]["pending"] is True
        # Filtered by a source in the disagreement.
        assert [r.osm_way_id for r in stress_review.items_of("disagreement", source="moco")] == [
            RATED
        ]

    def test_the_area_is_the_stress_change_reports_county(self, tables, settings, tmp_path) -> None:
        """One county source: reference/counties.geojson, as stress_changes reads it."""
        live, staging = tables
        settings.REBUILD_REFERENCE_DIR = tmp_path
        stress_review.compute_rebuild(BUILD, live, staging)
        assert {i.area for i in items("rebuild").values()} == {""}
        west = [[-77.1, 38.8], [-77.0, 38.8], [-77.0, 39.0], [-77.1, 39.0], [-77.1, 38.8]]
        (tmp_path / "counties.geojson").write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"NAMELSAD": "Montgomery County", "STATEFP": "24"},
                            "geometry": {"type": "Polygon", "coordinates": [west]},
                        }
                    ],
                }
            )
        )
        stress_review.compute_rebuild(BUILD, live, staging)
        found = items("rebuild")
        # DROP lies just east of -77.03 (inside); RISE further east (outside).
        assert lon_of(DROP) < -77.0 < lon_of(RISE)
        assert found[DROP].area == "Montgomery County, MD" and found[RISE].area == ""
        assert stress_review.page("rebuild", area="Montgomery County, MD")["total"] == 1

    def test_the_narrow_rural_roads(self, tables) -> None:
        _live, staging = tables
        assert stress_review.compute_narrow_rural(staging) == 1
        assert "25 mph (40 km/h)" in items("narrow_rural")[NARROW].reason

    def test_a_queue_with_no_report_is_left_unwired(self, tables, tmp_path) -> None:
        live, staging = tables
        (tmp_path / "override-rematch.csv").write_text(
            "kind,old_way_id,outcome,new_way_ids,name,reason\n"
            "stress,777,failed,,Elm Street,two candidates\n"
            "stress,778,rematched,9001,,\n"
        )
        (tmp_path / "use-sidepath-no-path.csv").write_text(f"osm_way_id\n{SAME}\n")
        counts = stress_review.compute_all(BUILD, live, staging, tmp_path)
        assert counts["rematch"] == 1 and counts["sidepath"] == 1
        assert counts["works_closure"] is None
        assert items("rematch")[777].name == "Elm Street"
        assert stress_review.actions(items("rematch")[777]) == ["accept"]
        # The next build sent no reports: its file queues are cleared and say so, never the
        # last build's rows shown as current.
        counts = stress_review.compute_all("20261017T120000Z", live, staging, None)
        assert counts["sidepath"] is None and items("sidepath") == {}
        summary = {q["queue"]: q for q in stress_review.queue_summary()}
        assert summary["sidepath"]["note"] == "No report from this build"
        assert summary["sidepath"]["wired"] is False and summary["sidepath"]["total"] == 0
        assert summary["disagreement"]["note"] == "" and summary["disagreement"]["wired"]

    def test_a_golf_courses_closures_join_the_industrial_list(self, tables, tmp_path) -> None:
        """The golf rule's report (owner report 2026-10-21) is read into the same list as the
        works rule's: its closed ways listed, its open ones not, each row naming its report;
        with only one of the two reports the list is still wired."""
        live, staging = tables
        header = "way_id,course,highway,name,length_m,status,why,tags\n"
        (tmp_path / "golf-closures.csv").write_text(
            header + f"{CLOSED},Woodmont Country Club,path,,80.0,closed,"
            '"closed: inside a golf course (a cart path, walkway or drive)",\n'
            f"{SAME},Woodmont Country Club,path,Creek Trail,90.0,open,open: a trail,\n"
        )
        counts = stress_review.compute_all(BUILD, live, staging, tmp_path)
        assert counts["works_closure"] == 1
        found = items("works_closure")
        assert set(found) == {CLOSED}
        assert found[CLOSED].reason.startswith("closed: inside a golf course")
        assert found[CLOSED].details["report"] == "golf-closures.csv"
        assert stress_review.actions(found[CLOSED]) == ["accept", "reject"]
        (tmp_path / "works-closures.csv").write_text(
            header.replace("course", "site") + f"{DROP},Test Park,service,,40.0,closed,closed,\n"
        )
        stress_review.compute_all(BUILD, live, staging, tmp_path)
        found = items("works_closure")
        assert set(found) == {CLOSED, DROP}
        assert found[DROP].details["report"] == "works-closures.csv"

    def test_the_painted_lane_list(self, tables, tmp_path, settings) -> None:
        """Review RL-3: the rebuild's list of painted lanes on wide two-way roads, DDOT's or
        Montgomery's level beside the formula's, and Arlington's from the admin-only pending
        file for a Virginia road the report lists for comparison, never from the report."""
        live, staging = tables
        counts = stress_review.compute_all(BUILD, live, staging, tmp_path)
        assert counts["painted_lane"] is None
        header = ",".join(agency_lts.PAINTED_LANE_COLUMNS)
        (tmp_path / agency_lts.PAINTED_LANE_REPORT_NAME).write_text(
            f"{header}\n"
            f'{RATED},Elm Street,MD,MoCo,moco,2,3,"bike lane, two-way floor",yes\n'
            f'{SAME},,VA,comparison,,,3,"bike lane, two-way floor",\n'
            f'{DROP},,VA,comparison,,,3,"bike lane, two-way floor",\n'
        )
        pending = {SAME: [("arlington", 1.5)]}
        assert stress_review.compute_painted_lane(staging, tmp_path, pending) == 2
        found = items("painted_lane")
        # A comparison road no pending agency rates is not listed.
        assert set(found) == {RATED, SAME}
        rated = found[RATED]
        assert (rated.kind, rated.spread, rated.name) == ("moco", 1, "Elm Street")
        assert rated.reason.startswith("Montgomery County Planning: ")
        same = found[SAME]
        assert same.kind == "arlington" and same.spread == 1.5
        assert same.reason.startswith("Arlington (pending permission): ")
        assert stress_review.kind_label("painted_lane", "arlington") == (
            "Arlington (pending permission) against the starting estimate"
        )
        assert stress_review.actions(rated) == ["accept", "set"]
        # Through compute_all, with no pending file on this host: the agencies' rows alone.
        settings.REVIEW_PENDING_DIR = tmp_path / "no-pending-files"
        counts = stress_review.compute_all(BUILD, live, staging, tmp_path)
        assert counts["painted_lane"] == 1
        summary = {q["queue"]: q for q in stress_review.queue_summary()}
        assert summary["painted_lane"]["wired"] and summary["painted_lane"]["total"] == 1

    def test_a_cloud_build_never_reads_this_computers_reports(self, settings, tmp_path) -> None:
        (tmp_path / "reports").mkdir()
        settings.REBUILD_WORK_DIR = tmp_path
        assert stress_review.reports_dir("") is None
        assert stress_review.reports_dir("", own=True) == tmp_path / "reports"
        assert stress_review.reports_dir("reports") == tmp_path / "reports"
        assert stress_review.reports_dir("missing") is None

    def test_after_a_swap_the_command_lists_the_build_from_live_and_the_retired(
        self, tables, tmp_path
    ) -> None:
        """After a swap the build is live and the map it replaced retired (`<live>_old`):
        `--old-schema` and `--new-schema` name them. Here staging stands for the retired."""
        from django.core.management import CommandError, call_command

        live, staging = tables
        call_command(
            "compute_review_queue",
            build_id=BUILD,
            old_schema=staging,
            new_schema=live,
            reports_dir=str(tmp_path),
            stdout=io.StringIO(),
        )
        found = items("rebuild")
        assert set(found) == {DROP, CLOSED, RISE}
        assert found[DROP].kind == "2-4" and found[CLOSED].kind == "reopened"
        with pytest.raises(CommandError):
            call_command("compute_review_queue", new_schema=live)
        for bad in ({"old_schema": "live_olld", "new_schema": live}, {"new_schema": "lvie"}):
            with pytest.raises(CommandError, match="does not exist"):
                call_command("compute_review_queue", build_id=BUILD, **bad)
        with pytest.raises(CommandError, match="same schema"):
            call_command("compute_review_queue", build_id=BUILD, old_schema=live, new_schema=live)
        assert set(items("rebuild")) == {DROP, CLOSED, RISE}

    def test_the_tables_are_compared_in_one_sort_each_and_null_safe(self) -> None:
        """DISTINCT ON (one sort of each table, never an array of every piece), and IS DISTINCT
        FROM, so a value missing on one side is still a change."""
        import inspect

        sql = stress_review._agg_sql.__doc__ or ""
        assert "DISTINCT ON" in sql
        body = inspect.getsource(stress_review.compute_rebuild)
        assert "o.step IS DISTINCT FROM n.step OR o.closed IS DISTINCT FROM n.closed" in body
        assert "array_agg" not in inspect.getsource(stress_review)

    def test_a_large_build_fills_by_batch_and_never_a_row_at_a_time(
        self, segment_schemas, settings, tmp_path, monkeypatch
    ) -> None:
        """The owner's PC, 2026-10-19: a build of about 107,000 changed ways spent over ten hours
        in one `UPDATE review_item ... FROM (the segments' aggregate)`. The rows were new in that
        transaction, the planner guessed one, and its nested loop ran the aggregate again for
        every row. Here the planner is held to nested loops (as it chose there) and each statement
        to 15 seconds: that fill takes about 40 here and runs out of it; one by batch on
        indexes takes well under a second a statement."""
        live, staging = segment_schemas
        ways = 3000
        for schema, tier in ((live, 4), (staging, 2)):
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    INSERT INTO {schema}.segment (osm_way_id, ordinal, stress_tier, stress_rule,
                                                 trail_name, geometry)
                    SELECT w, o, {tier}, 'mixed traffic', 'Way ' || w,
                           ST_MakeLine(ST_MakePoint(-77.2 + (w % 60) * 0.004 + o * 0.001,
                                                    38.8 + (w / 60) * 0.002),
                                       ST_MakePoint(-77.2 + (w % 60) * 0.004 + (o + 1) * 0.001,
                                                    38.8 + (w / 60) * 0.002))
                    FROM generate_series(1, {ways}) w, generate_series(0, 2) o
                    """
                )
                cursor.execute(f"ANALYZE {schema}.segment")
        west = [[-77.3, 38.7], [-77.0, 38.7], [-77.0, 39.0], [-77.3, 39.0], [-77.3, 38.7]]
        (tmp_path / "counties.geojson").write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"NAMELSAD": "Montgomery County", "STATEFP": "24"},
                            "geometry": {"type": "Polygon", "coordinates": [west]},
                        }
                    ],
                }
            )
        )
        settings.REBUILD_REFERENCE_DIR = tmp_path
        monkeypatch.setattr(stress_review, "CHUNK", 700)
        write_facts = stress_review._write_facts

        def held_to_nested_loops(queue, schema, build_id):
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL enable_hashjoin = off")
                cursor.execute("SET LOCAL enable_mergejoin = off")
                cursor.execute("SET LOCAL statement_timeout = '15s'")
            write_facts(queue, schema, build_id)

        monkeypatch.setattr(stress_review, "_write_facts", held_to_nested_loops)
        assert stress_review.compute_rebuild(BUILD, live, staging) == ways
        found = items("rebuild")
        assert len(found) == ways
        for way in (1, 700, 701, 1400, ways):
            item = found[way]
            assert item.name == f"Way {way}" and item.area == "Montgomery County, MD"
            assert len(item.geometry) == 3 and item.simple is not None
            assert item.geometry.distance(item.point) < 1e-9
            assert 250 < item.length_m < 270 and item.score == pytest.approx(2 * item.length_m)
        assert not ReviewItem.objects.filter(queue="rebuild", geometry__isnull=True).exists()

    def test_each_item_keeps_a_simplified_line_and_a_point_on_it(self, tables) -> None:
        live, staging = tables
        stress_review.compute_rebuild(BUILD, live, staging)
        item = ReviewItem.objects.get(queue="rebuild", osm_way_id=DROP)
        assert item.simple is not None and item.point is not None
        assert item.geometry.distance(item.point) < 1e-9
        assert ReviewQueueState.objects.get(queue="rebuild").build_id == BUILD

    def test_the_migration_gives_items_listed_before_it_the_same_line_and_point(
        self, tables
    ) -> None:
        import importlib

        live, staging = tables
        stress_review.compute_rebuild(BUILD, live, staging)
        made = {i.osm_way_id: (i.simple, i.point) for i in ReviewItem.objects.all()}
        ReviewItem.objects.update(simple=None, point=None)
        migration = importlib.import_module("core.migrations.0030_review_map_by_view").Migration
        backfill = migration.operations[-1]
        assert f"ST_SimplifyPreserveTopology(geometry, {stress_review.LOW_TOLERANCE})" in (
            backfill.sql
        )
        with connection.cursor() as cursor:
            cursor.execute(backfill.sql)
        for item in ReviewItem.objects.all():
            simple, point = made[item.osm_way_id]
            assert item.simple.equals_exact(simple, 1e-9), item.osm_way_id
            assert item.point.equals_exact(point, 1e-9), item.osm_way_id


EVERYWHERE = (-78.0, 38.0, -76.0, 40.0)
# The roads' own area: a view the endpoint draws at a street's zoom.
NEAR = (-77.1, 38.85, -76.9, 38.95)


def around(way: int, half: float = 0.004) -> tuple[float, float, float, float]:
    return (lon_of(way) - half, LAT - half, lon_of(way) + half, LAT + half)


def drawn(view: dict) -> set[int]:
    return {f["properties"]["way"] for f in view["lines"]["features"]}


@db
class TestMapView:
    def test_only_the_views_roads_simplified_below_a_streets_zoom(self, tables) -> None:
        live, staging = tables
        stress_review.compute_rebuild(BUILD, live, staging)
        whole = stress_review.map_view(["rebuild"], EVERYWHERE, 14)
        assert drawn(whole) == {DROP, CLOSED, RISE} and whole["detail"] == "high"
        assert whole["badges"]["features"] == [] and not whole["truncated"]
        assert {f["properties"]["queue"] for f in whole["lines"]["features"]} == {"rebuild"}
        near = stress_review.map_view(["rebuild"], around(DROP), 14)
        assert drawn(near) == {DROP}
        low = stress_review.map_view(["rebuild"], around(DROP), 11)
        assert drawn(low) == {DROP} and low["detail"] == "low"
        assert [d["properties"]["way"] for d in low["dots"]["features"]] == [DROP]
        assert near["dots"]["features"] == []
        assert stress_review.map_view(["disagreement"], EVERYWHERE, 14)["lines"]["features"] == []
        assert stress_review.map_view([], EVERYWHERE, 14)["lines"]["features"] == []

    def test_a_cap_a_request_the_largest_first(self, tables, monkeypatch) -> None:
        live, staging = tables
        stress_review.compute_rebuild(BUILD, live, staging)
        monkeypatch.setattr(stress_review, "MAP_CAP", 2)
        view = stress_review.map_view(["rebuild"], EVERYWHERE, 14)
        ways = [f["properties"]["way"] for f in view["lines"]["features"]]
        assert view["truncated"] and len(ways) == 2
        assert ways == [r["osm_way_id"] for r in stress_review.page("rebuild")["items"]][:2]

    def test_far_out_a_badge_counts_the_roads_and_never_covers_one(self, tables) -> None:
        live, staging = tables
        stress_review.compute_rebuild(BUILD, live, staging)
        far = stress_review.map_view(["rebuild"], EVERYWHERE, 5)
        assert drawn(far) == set()
        assert [b["properties"]["count"] for b in far["badges"]["features"]] == [3]
        # A road alone in its cell is its own line, with no badge on it.
        alone = stress_review.map_view(["rebuild"], around(DROP), 5)
        assert drawn(alone) == {DROP} and alone["badges"]["features"] == []

    def test_far_out_the_nightly_checks_roads_are_counted_too(self, tables) -> None:
        live, staging = tables
        stress_review.compute_rebuild(BUILD, live, staging)
        ReviewItem.objects.update(queue="facts_changed", build_id="live-check")
        far = stress_review.map_view(["facts_changed"], EVERYWHERE, 5)
        assert [b["properties"]["count"] for b in far["badges"]["features"]] == [3]

    def test_a_badge_beside_a_road_alone_in_its_cell(self, tables) -> None:
        # Cells are CELL_PX screen pixels square in Web Mercator: a zoom where CLOSED and RISE
        # share a cell and DROP is alone in its own.
        live, staging = tables
        stress_review.compute_rebuild(BUILD, live, staging)

        def cell_of(way: int, zoom: float) -> int:
            size = stress_review.WORLD_M / (stress_review.TILE_PX * 2**zoom) * stress_review.CELL_PX
            return round(lon_of(way) * 20037508.342789244 / 180 / size)

        zoom = next(
            z / 10
            for z in range(50, 100)
            if cell_of(CLOSED, z / 10) == cell_of(RISE, z / 10) != cell_of(DROP, z / 10)
        )
        view = stress_review.map_view(["rebuild"], EVERYWHERE, zoom)
        assert [b["properties"]["count"] for b in view["badges"]["features"]] == [2], zoom
        assert drawn(view) == {DROP}
        assert [d["properties"]["way"] for d in view["dots"]["features"]] == [DROP]

    def test_each_list_drawn_has_its_fair_share_of_the_cap(self, queued, monkeypatch) -> None:
        assert stress_review.fair_shares({"a": 5, "b": 1}, 4) == {"b": 1, "a": 3}
        assert stress_review.fair_shares({"a": 5, "b": 5, "c": 0}, 5) == {"c": 0, "a": 2, "b": 3}
        disagreements = stress_review.page("disagreement")["total"]
        assert disagreements >= 1
        monkeypatch.setattr(stress_review, "MAP_CAP", 2)
        view = stress_review.map_view(["rebuild", "disagreement"], EVERYWHERE, 14)
        queues = [f["properties"]["queue"] for f in view["lines"]["features"]]
        # The rebuild's three roads never push the disagreements off, whatever their scores.
        assert queues == ["rebuild", "disagreement"] and view["truncated"]

    def test_the_rebuilds_build_is_read_once_a_request(self, queued, monkeypatch) -> None:
        reads = []
        real = stress_review.current_build
        monkeypatch.setattr(stress_review, "current_build", lambda q: reads.append(q) or real(q))
        stress_review.map_view(["rebuild", "disagreement"], EVERYWHERE, 5)
        assert reads == ["rebuild"]

    def test_a_view_west_past_east_south_past_north_or_too_wide_is_refused(self) -> None:
        refuse = stress_review.view_refusal
        assert refuse(-77.1, 38.8, -76.9, 39.0, 12) == ""
        assert "west" in refuse(-76.9, 38.8, -77.1, 39.0, 12)
        assert "south" in refuse(-77.1, 39.0, -76.9, 38.8, 12)
        # Four wide screens at z12 is about 1.3 degrees.
        assert "too wide" in refuse(-78.0, 38.8, -76.0, 39.0, 12)
        assert refuse(-78.0, 38.8, -76.0, 39.0, 10) == ""

    def test_a_ruled_road_says_so(self, queued) -> None:
        stress_review.rule(make_user(), "rebuild", [DROP], "accept")
        lines = stress_review.map_view(["rebuild"], EVERYWHERE, 14)["lines"]["features"]
        assert {f["properties"]["way"]: f["properties"]["ruled"] for f in lines} == {
            DROP: True,
            CLOSED: False,
            RISE: False,
        }


@db
class TestNextRoad:
    def test_next_and_previous_in_the_lists_order(self, queued) -> None:
        order = [r["osm_way_id"] for r in stress_review.page("rebuild")["items"]]
        assert len(order) == 3
        step = stress_review.next_road
        assert step(["rebuild"], "rebuild", None) == {"queue": "rebuild", "osm_way_id": order[0]}
        assert step(["rebuild"], "rebuild", order[0])["osm_way_id"] == order[1]
        assert step(["rebuild"], "rebuild", order[1], direction=-1)["osm_way_id"] == order[0]
        assert step(["rebuild"], "rebuild", order[2], wrap=False) is None
        assert step(["rebuild"], "rebuild", order[2])["osm_way_id"] == order[0]

    def test_next_discrepancy_skips_ruled_roads_and_goes_on_to_the_next_list(self, queued) -> None:
        order = [r["osm_way_id"] for r in stress_review.page("rebuild")["items"]]
        stress_review.rule(make_user(), "rebuild", [order[1]], "accept")
        step = stress_review.next_road
        assert step(["rebuild"], "rebuild", order[0])["osm_way_id"] == order[2]
        assert step(["rebuild"], "rebuild", order[0], open_only=False)["osm_way_id"] == order[1]
        after = step(["rebuild", "disagreement"], "rebuild", order[2])
        assert after["queue"] == "disagreement"
        assert after["osm_way_id"] == stress_review.page("disagreement")["items"][0]["osm_way_id"]

    def test_previous_before_the_first_goes_round_to_the_last_list_drawn(self, queued) -> None:
        rebuild = [r["osm_way_id"] for r in stress_review.page("rebuild")["items"]]
        disagreement = [r["osm_way_id"] for r in stress_review.page("disagreement")["items"]]
        lists = ["rebuild", "disagreement", "narrow_rural"]
        narrow = [r["osm_way_id"] for r in stress_review.page("narrow_rural")["items"]]
        step = stress_review.next_road
        back = step(lists, "rebuild", rebuild[0], direction=-1)
        # Before the first of the first list: the last road of the last list with roads.
        if narrow:
            assert back == {"queue": "narrow_rural", "osm_way_id": narrow[-1]}
        else:
            assert back == {"queue": "disagreement", "osm_way_id": disagreement[-1]}
        assert step(lists, "rebuild", rebuild[0], direction=-1, wrap=False) is None
        # From the first of the second list, back to the last of the first.
        assert step(lists, "disagreement", disagreement[0], direction=-1) == {
            "queue": "rebuild",
            "osm_way_id": rebuild[-1],
        }


@pytest.fixture
def queued(tables):
    live, staging = tables
    stress_review.compute_all(BUILD, live, staging, None)
    return live


@db
class TestRulings:
    def test_reject_keeps_the_old_level_as_an_owner_override(self, queued) -> None:
        admin = make_user()
        made, refused = stress_review.rule(admin, "rebuild", [DROP], "reject")
        assert refused == []
        ruling = made[0]
        row = Override.objects.get(osm_way_id=DROP, kind="stress", approved=True)
        assert row.value["tier"] == 4 and row.source == Override.Source.PANEL
        assert row.evidence == stress_review.EVIDENCE
        assert row.reason.startswith("Admin review, ")
        assert ruling.edit == StressEdit.objects.get(override=row)
        assert live_row(queued, DROP)["stress_rule"].startswith("override: stress adjustment")
        assert AuditLogEntry.objects.filter(
            action="review_ruling", object_id=str(ruling.pk)
        ).exists()

    def test_change_lts_by_half_steps_and_accept_records_only(self, queued) -> None:
        admin = make_user()
        stress_review.rule(admin, "rebuild", [RISE], "set", step=2.5, reason="rode it")
        row = Override.objects.get(osm_way_id=RISE, kind="stress", approved=True)
        assert (row.value["tier"], row.value.get("half")) == (2, True)
        assert row.reason == "rode it"
        made, _ = stress_review.rule(admin, "disagreement", [RATED], "accept")
        assert made[0].edit is None
        assert not Override.objects.filter(osm_way_id=RATED).exists()

    def test_using_a_sources_level_names_it_in_the_evidence(self, queued) -> None:
        admin = make_user()
        item = ReviewItem.objects.get(queue="disagreement", osm_way_id=RATED)
        moco = next(s for s in item.details["sources"] if s["key"] == "moco")
        for wrong in ({"step": moco["level"] + 1}, {"step": moco["level"], "source": "ddot"}):
            with pytest.raises(stress_edits.Invalid):
                stress_review.rule(
                    admin, "disagreement", [RATED], "set", **{"source": "moco", **wrong}
                )
        made, refused = stress_review.rule(
            admin, "disagreement", [RATED], "set", step=moco["level"], source="moco"
        )
        assert refused == [] and len(made) == 1
        row = Override.objects.get(osm_way_id=RATED, kind="stress", approved=True)
        assert row.evidence == stress_review.evidence_using("Montgomery County Planning")
        assert "Montgomery County Planning" in row.evidence

    def test_reject_of_a_newly_closed_road_reopens_it_at_the_next_rebuild(self, queued) -> None:
        admin = make_user()
        made, _ = stress_review.rule(admin, "rebuild", [CLOSED], "reject")
        access = made[0].access_override
        assert access.kind == "access" and access.value == {"bicycle": "yes"} and access.approved
        # Told apart by its source, never its words.
        assert access.source == Override.Source.REVIEW
        # Meant for the next rebuild, so the swap does not refuse over it, but lists it.
        long_ago = datetime(2020, 1, 1, tzinfo=UTC)
        assert access.pk not in later_overrides(long_ago)
        assert review_reopenings(long_ago) == ([access.pk], [])
        Override.objects.filter(pk=access.pk).update(evidence="something else")
        assert review_reopenings(long_ago) == ([access.pk], [])
        made, refused = stress_review.rule(admin, "rebuild", [CLOSED], "set", step=2)
        assert made == [] and "not offered" in refused[0]["error"]

    def test_a_dc_no_bike_way_is_kept_closed_or_reopened(self, tables, tmp_path) -> None:
        """The rebuild's list of DC ways closed to bicycles (routemaker.bike_bans; the owner,
        2026-10-17): Keep closed records only, Reopen is a bicycle=yes access override."""
        from routemaker import bike_bans

        live, staging = tables
        rows = [
            bike_bans.Listed(CLOSED, "footway", "", 80.0, "footway"),
            bike_bans.Listed(SAME, "path", "Park Path", 120.0, "bicycle_no"),
        ]
        (tmp_path / bike_bans.REPORT_NAME).write_text(bike_bans.report_csv(rows))
        counts = stress_review.compute_all(BUILD, live, staging, tmp_path)
        assert counts["dc_no_bike"] == 2
        found = items("dc_no_bike")
        assert found[SAME].reason == "OSM: bicycle=no" and found[SAME].new_closed
        assert stress_review.actions(found[CLOSED]) == ["accept", "reject"]
        admin = make_user()
        made, refused = stress_review.rule(admin, "dc_no_bike", [CLOSED], "reject")
        assert refused == []
        assert made[0].access_override.value == {"bicycle": "yes"}
        made, _ = stress_review.rule(admin, "dc_no_bike", [SAME], "accept")
        assert made[0].access_override is None
        assert not Override.objects.filter(osm_way_id=SAME, kind="access").exists()

    def test_a_road_whose_facts_changed_since_rated_is_queued(self, tables, tmp_path) -> None:
        """The rebuild's facts-changed list (pipeline.rated_facts; the owner, 2026-11-12: "Keep
        our level, queue it for you"): read into its own queue; Accept records only."""
        from pipeline import rated_facts

        live, staging = tables
        rated = rated_facts.Rated(
            rated_facts.from_evidence(
                "Own-picks review, group G00001: secondary, urban, speed 35 posted, lanes 2, "
                "two way, 8,000-11,999, facility none; r"
            ),
            "x.json",
            "2026-11-09",
        )
        changed = [
            rated_facts.Changed(SAME, "Park Path", "secondary", 2.5, 3.0, rated, ["lanes 2 -> 4"])
        ]
        (tmp_path / f"{rated_facts.REPORT_NAME}.csv").write_text(rated_facts.report_csv(changed))
        counts = stress_review.compute_all(BUILD, live, staging, tmp_path)
        assert counts["facts_changed"] == 1
        found = items("facts_changed")
        assert found[SAME].reason == "Facts changed since rated: lanes 2 -> 4"
        assert "reject" not in stress_review.actions(found[SAME])
        made, refused = stress_review.rule(make_user(), "facts_changed", [SAME], "accept")
        assert refused == [] and made[0].access_override is None

    def test_a_batch_and_what_it_cannot_rule_on(self, queued) -> None:
        admin = make_user()
        made, refused = stress_review.rule(admin, "rebuild", [DROP, RISE, NEW_ONLY], "accept")
        assert sorted(r.osm_way_id for r in made) == [DROP, RISE]
        assert refused == [{"osm_way_id": NEW_ONLY, "error": "That road is not in this queue."}]
        unruled, total, build = stress_review.unruled_rebuild_changes()
        assert (unruled, total, build) == (1, 3, BUILD)
        assert stress_review.page("rebuild")["total"] == 1

    def test_undo_within_the_window_and_not_twice(self, queued) -> None:
        admin = make_user()
        made, _ = stress_review.rule(admin, "rebuild", [DROP], "reject")
        ruling, generation = stress_review.undo(admin, made[0].pk)
        assert ruling.undone_at is not None and generation is not None
        assert not Override.objects.filter(
            osm_way_id=DROP, kind="stress", approved=True, superseded_by__isnull=True
        ).exists()
        with pytest.raises(stress_edits.Stale):
            stress_review.undo(admin, made[0].pk)
        made, _ = stress_review.rule(admin, "rebuild", [CLOSED], "reject")
        later = made[0].at + stress_edits.UNDO_WINDOW + timedelta(seconds=1)
        with pytest.raises(stress_edits.Stale):
            stress_review.undo(admin, made[0].pk, now=later)
        read_at = made[0].at + timedelta(seconds=1)
        stress_review.undo(admin, made[0].pk, now=made[0].at + timedelta(seconds=2))
        access = Override.objects.get(pk=made[0].access_override_id)
        assert access.approved is False and access.approved_at is None
        assert AuditLogEntry.objects.filter(action="review_ruling_undo").count() == 2
        # Undone after the box's copy was read: the build has it open, and the import says so.
        assert review_reopenings(read_at) == ([], [access.pk])

    def test_a_batch_level_is_one_edit_one_generation_and_one_undo(self, queued) -> None:
        admin = make_user()
        before = StressEdit.objects.count()
        made, refused = stress_review.rule(admin, "rebuild", [DROP, RISE], "set", step=3)
        assert refused == [] and len(made) == 2
        assert StressEdit.objects.count() == before + 1
        edit = StressEdit.objects.latest("id")
        assert sorted(edit.osm_way_ids) == [DROP, RISE]
        assert {r.edit_id for r in made} == {edit.pk}
        # Undoing one undoes the batch: both rulings, both roads.
        ruling, generation = stress_review.undo(admin, made[1].pk)
        assert generation is not None
        assert ReviewRuling.objects.filter(undone_at__isnull=False).count() == 2
        assert not Override.objects.filter(
            osm_way_id__in=[DROP, RISE], kind="stress", approved=True, superseded_by__isnull=True
        ).exists()
        assert stress_review.page("rebuild")["total"] == 3

    def test_a_batch_reject_is_one_edit_a_level_it_puts_back(self, queued) -> None:
        made, _ = stress_review.rule(make_user(), "rebuild", [DROP, RISE], "reject")
        assert sorted((r.osm_way_id, r.step) for r in made) == [(DROP, 4), (RISE, 1)]
        assert len({r.edit_id for r in made}) == 2

    def test_an_accept_lapses_when_a_build_changes_what_the_road_was_listed_for(
        self, tables
    ) -> None:
        live, staging = tables
        stress_review.compute_narrow_rural(staging)
        admin = make_user()
        stress_review.rule(admin, "narrow_rural", [NARROW], "accept")
        assert stress_review.page("narrow_rural")["total"] == 0
        # Computed again from the same build: the ruling stands.
        stress_review.compute_narrow_rural(staging)
        assert stress_review.page("narrow_rural")["total"] == 0
        # A build that changes the road's level: listed again, for a new look.
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {staging}.segment SET stress_tier = 3 WHERE osm_way_id = %s", [NARROW]
            )
        stress_review.compute_narrow_rural(staging)
        assert stress_review.page("narrow_rural")["total"] == 1
        summary = {q["queue"]: q for q in stress_review.queue_summary()}
        assert summary["narrow_rural"]["reviewed"] == 0

    def test_the_road_detail_has_the_facts_and_the_history(self, queued) -> None:
        stress_review.rule(make_user(), "rebuild", [DROP], "reject")
        detail = stress_review.road_detail(DROP)
        assert any(f["label"] == "Level" for f in detail["facts"])
        assert any("Review" in h["what"] for h in detail["history"])
        assert detail["new_facts"] == []

    def test_the_history_reads_a_county_5_row_as_45(self, queued) -> None:
        rows = [
            Override.objects.create(
                kind="stress",
                osm_way_id=DROP,
                value={"tier": 5, "adjustment_id": adjustment_id},
                reason="r",
                evidence="e",
                approved=adjustment_id.startswith("owner"),
            )
            for adjustment_id in ("moco-lts5-darnestown-road", "owner-hand-set")
        ]
        Override.objects.filter(pk=rows[0].pk).update(superseded_by=rows[1])
        said = [h["what"] for h in stress_review.road_detail(DROP)["history"]]
        assert any(w.endswith(": LTS 4.5") for w in said)
        assert any(w.endswith(": Avoid") for w in said)

    def test_a_rebuild_change_shows_the_new_builds_facts_beside_lives(self, queued) -> None:
        detail = stress_review.road_detail(RISE, "rebuild")
        level = {f["label"]: f["value"] for f in detail["facts"]}["Level"]
        new_level = {f["label"]: f["value"] for f in detail["new_facts"]}["Level"]
        assert level != new_level


@db
class TestPendingAgenciesStayPrivate:
    def test_no_pending_agency_can_decide_or_is_confirmed(self) -> None:
        for agency in agency_lts.PENDING_AGENCIES:
            assert agency not in agency_lts.AGENCIES
        # Arlington has not answered; Alexandria confirmed CC0 on 2026-10-16.
        assert agency_lts.public_use_confirmed("arlington") is False
        assert agency_lts.public_use_confirmed("alexandria") is True
        assert agency_lts.public_use_confirmed("moco") is True

    def test_one_switch_confirms_an_agencys_public_use(self, monkeypatch) -> None:
        monkeypatch.setitem(agency_lts.PUBLIC_USE_CONFIRMED, "alexandria", True)
        assert agency_lts.review_name("alexandria") == "Alexandria"
        assert agency_lts.review_name("arlington") == "Arlington (pending permission)"
        sources = stress_review.rating_sources(
            {"step": 2.0}, pending=[("alexandria", 4.0), ("arlington", 4.0)]
        )
        pending = {s["key"]: s["pending"] for s in sources}
        assert pending == {"formula": False, "alexandria": False, "arlington": True}

    def test_a_county_5_counts_as_45_in_the_spread_and_use_this_level(self) -> None:
        # Montgomery's 5 is our 4.5: half a step from the formula's LTS 4 is no disagreement,
        # and "Use this level" offers the 4.5 the map would use, naming the county's 5.
        sources = stress_review.rating_sources(
            {"step": 4.0, "ratings": {"formula": 4.0, "agencies": [{"agency": "moco", "level": 5}]}}
        )
        moco = next(s for s in sources if s["key"] == "moco")
        assert moco["level"] == 4.5
        assert moco["name"] == "Montgomery County Planning (rated LTS 5)"
        assert stress_review.disagreement(sources) is None
        item = type("Item", (), {"details": {"sources": sources}})()
        assert stress_review._evidence_of("moco", stress_review.Decision.SET, 4.5, [item])
        with pytest.raises(stress_review.stress_edits.Invalid):
            stress_review._evidence_of("moco", stress_review.Decision.SET, 5, [item])
        assert stress_review.painted_lane_levels(
            {"agency": "moco", "agency_level": "5", "formula_level": "4"}
        ) == ("moco", 4.5, 4.0)

    def test_the_public_road_panel_never_names_them(self, queued, client, tmp_path) -> None:
        (tmp_path / "arlington-ratings.csv").write_text(f"osm_way_id,level\n{SAME},4\n")
        assert stress_review.pending_ratings(tmp_path) == {SAME: [("arlington", 4.0)]}
        stress_review.compute_disagreements(queued, pending=stress_review.pending_ratings(tmp_path))
        r = client.get("/api/segment-info", {"lat": LAT, "lon": lon_of(SAME) + 0.001}, **addr())
        assert r.status_code == 200 and r.json()["osm_way_id"] == SAME
        assert "rlington" not in r.content.decode()
        assert "pending" not in r.content.decode()


def admin_client(admin=True):
    client = Client(enforce_csrf_checks=True)
    sign_in(client, make_user(admin=admin))
    client.get(ME, **addr())
    # The short form's ticket sets the token for anyone, so a refusal below is the account's.
    client.get("/api/stress-suggestions/ticket", {"way": DROP}, **addr())
    return client, client.cookies["csrftoken"].value


@db
class TestEndpoints:
    def test_only_an_instance_admin(self, queued) -> None:
        signed_out = Client().get(ITEMS, **addr())
        assert signed_out.status_code == 401
        assert signed_out.json()["error"] == "Sign in to use Review."
        rider, csrf = admin_client(admin=False)
        for url in (ITEMS, "/api/review/queues", f"/api/review/road/{DROP}", "/api/review/rulings"):
            refused = rider.get(url, **addr())
            assert refused.status_code == 403, url
            assert refused.json()["error"] == "Only an instance admin can use Review."
        for url in (
            "/api/review/map?west=-78&south=38&east=-76&north=40&zoom=14",
            "/api/review/next",
            "/api/review/street-photo?lon=-77&lat=38.9",
        ):
            assert rider.get(url, **addr()).status_code == 403, url
        r = post(
            rider, RULE, {"queue": "rebuild", "osm_way_ids": [DROP], "decision": "accept"}, csrf
        )
        assert r.status_code == 403
        assert not ReviewRuling.objects.exists()
        made, _ = stress_review.rule(make_user(), "rebuild", [DROP], "accept")
        assert post(rider, f"{RULE}/{made[0].pk}/undo", {}, csrf).status_code == 403
        assert ReviewRuling.objects.get(pk=made[0].pk).undone_at is None

    def test_a_write_without_the_csrf_token_is_refused(self, queued) -> None:
        client, _csrf = admin_client()
        body = {"queue": "rebuild", "osm_way_ids": [DROP], "decision": "accept"}
        r = client.post(RULE, json.dumps(body), content_type="application/json", **addr())
        assert r.status_code == 403
        assert not ReviewRuling.objects.exists()
        made, _ = stress_review.rule(make_user(), "rebuild", [DROP], "accept")
        r = client.post(
            f"{RULE}/{made[0].pk}/undo", "{}", content_type="application/json", **addr()
        )
        assert r.status_code == 403
        assert ReviewRuling.objects.get(pk=made[0].pk).undone_at is None

    def test_reviews_reads_and_writes_have_their_own_counts(self) -> None:
        from core import api, ratelimit

        assert ratelimit.REVIEW_READS.scope not in {
            ratelimit.STRESS_EDIT_CLIENT.scope,
            ratelimit.STREET_PHOTO.scope,
            ratelimit.SEGMENT_INFO.scope,
        }
        assert ratelimit.REVIEW_READS.requests >= 600
        names = {getattr(g, "__qualname__", "") for g in api.REVIEW_READ + api.REVIEW_RULING_WRITE}
        assert names  # the guards are decorators
        source = Path(api.__file__).read_text()
        review = source[source.index("# ---- Review: the instance admin's queue") :]
        assert "STRESS_EDIT_CLIENT" not in review and "REVIEW_WRITE)" not in review
        assert "ratelimit.REVIEW_READS" in review and "ratelimit.REVIEW_RULINGS)" in review

    def test_list_rule_and_undo(self, queued) -> None:
        client, csrf = admin_client()
        queues = {
            q["queue"]: q for q in client.get("/api/review/queues", **addr()).json()["queues"]
        }
        assert queues["rebuild"]["total"] == 3 and queues["rebuild"]["reviewed"] == 0
        assert {k["kind"] for k in queues["rebuild"]["kinds"]} == {"4-2", "closed", "1-2"}
        body = client.get(ITEMS, {"queue": "rebuild", "kind": "4-2"}, **addr()).json()
        assert [i["osm_way_id"] for i in body["items"]] == [DROP]
        assert body["items"][0]["actions"] == ["accept", "reject", "set"]
        assert r_cache(client.get(ITEMS, **addr())) == "no-store"
        r = post(
            client,
            RULE,
            {"queue": "rebuild", "osm_way_ids": [DROP, RISE], "decision": "set", "step": 3.0},
            csrf,
        )
        assert r.status_code == 200, r.content
        assert r.json()["message"] == "2 roads ruled."
        ruling = r.json()["rulings"][0]
        assert ruling["can_undo"] and ruling["summary"] == "Set to LTS 3"
        r = post(client, f"{RULE}/{ruling['id']}/undo", {}, csrf)
        assert r.status_code == 200 and r.json()["ruling"]["undone"]
        r = post(client, RULE, {"queue": "rebuild", "osm_way_ids": [DROP], "decision": "set"}, csrf)
        assert r.status_code == 400
        view = dict(zip(("west", "south", "east", "north"), NEAR, strict=True))
        r = client.get(
            "/api/review/map", {"queues": "rebuild,nonsense", **view, "zoom": 14}, **addr()
        )
        assert r.status_code == 200, r.content
        assert r_cache(r) == "no-store"
        features = r.json()["lines"]["features"]
        assert {f["properties"]["way"] for f in features} == {DROP, CLOSED, RISE}
        assert {f["properties"]["queue"] for f in features} == {"rebuild"}
        far = client.get("/api/review/map", {"queues": "rebuild", **view, "zoom": 5}, **addr())
        assert far.json()["badges"]["features"][0]["properties"]["count"] == 3
        assert client.get("/api/review/map", {**view, "zoom": 30}, **addr()).status_code == 400
        west, south, east, north = NEAR
        for box, why in (
            ((east, south, west, north), "west"),
            ((west, north, east, south), "south"),
            ((-80.0, south, -74.0, north), "too wide"),
        ):
            bad = dict(zip(("west", "south", "east", "north"), box, strict=True))
            r = client.get("/api/review/map", {**bad, "zoom": 14}, **addr())
            assert r.status_code == 400 and why in r.json()["error"], box
        first = stress_review.page("rebuild")["items"][0]["osm_way_id"]
        r = client.get("/api/review/next", {"lists": "rebuild", "queue": "rebuild"}, **addr())
        assert r.json()["next"] == {"queue": "rebuild", "osm_way_id": first}
        assert r_cache(r) == "no-store"
        detail = client.get(f"/api/review/road/{RISE}", {"queue": "rebuild"}, **addr()).json()
        assert detail["new_facts"]


@db
def test_no_street_photo_is_not_kept(queued, monkeypatch) -> None:
    from core import street_photo

    monkeypatch.setattr(street_photo.client, "photo", lambda lon, lat, way_id=None: None)
    client, _ = admin_client()
    r = client.get("/api/review/street-photo", {"lon": -77.0, "lat": 38.9}, **addr())
    assert r.status_code == 204 and r_cache(r) == "no-store"


def r_cache(response) -> str:
    return response["Cache-Control"]


REPO = Path(__file__).resolve().parents[1]
# Every module that may read Review's tables: the review itself, its endpoints and commands, the
# models and migrations, and the import that reports on it. Nothing that draws a tile, writes an
# export, a share card or a link preview, or answers a rider.
REVIEW_READERS = {
    "src/core/models.py",
    "src/core/stress_review.py",
    "src/core/api.py",
    "src/core/management/commands/import_cloud_build.py",
    "src/core/management/commands/compute_review_queue.py",
    # The nightly re-rate agent (v0.34.0): reads the facts-changed queue and its rulings as Review
    # does, to pick the roads to re-rate; it writes only its own RerateDraft rows.
    "src/core/rerate_agent.py",
    # The nightly facts-changed check against the live map (2026-12-10): writes the
    # facts-changed queue's own listings beside the rebuild's, for the re-rate agent.
    "src/core/rated_facts_live.py",
    # The cloud box's change report for the owner (2026-12-23): the rebuild's changes alone,
    # computed there from the two maps and rolled back.
    "src/core/change_report.py",
    "src/core/management/commands/change_report.py",
}


# What reads Review's tables in code: its models, their tables by name, or the module itself.
READS_REVIEW = re.compile(
    r"\b(ReviewItem|ReviewRuling|ReviewQueueState)\b|['\"]review_(item|ruling|queue_state)\b"
    r"|import stress_review|stress_review import|stress_review\.\w+\("
)


def test_only_reviews_own_code_reads_its_tables() -> None:
    readers = set()
    for path in (REPO / "src").rglob("*.py"):
        relative = str(path.relative_to(REPO))
        if "/migrations/" not in relative and READS_REVIEW.search(path.read_text()):
            readers.add(relative)
    assert readers == REVIEW_READERS, readers ^ REVIEW_READERS
    # In the API, only Review's own section reads them: not the tiles, exports, share cards,
    # link previews, or the road panel above it.
    source = (REPO / "src" / "core" / "api.py").read_text()
    head = source[: source.index("# ---- Review: the instance admin's queue")]
    assert not READS_REVIEW.search(head)
