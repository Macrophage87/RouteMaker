"""The pipeline, wired and run end to end.

Until this existed, every module in `pipeline/` was called only from its own
unit test: there was no OSM reader, no writer, no handler set, and the stage
ordering tests asserted an enum against itself. This runs a real PBF through
the real stages into a real staging schema, and then through the real swap
into the live one.

Only the binaries are stood in for. The handler set is the production one,
built with nothing injected but the command runner, the 3DEP fetch and the
disk measurement - so the samplers that read the built tiles back, the dated
tile directory, the promotion, the settings table and the drift report all run
as the weekly task runs them.
"""

from __future__ import annotations

import csv
import datetime
import json
import logging
import os
import shutil
import tempfile
import time
from pathlib import Path

import osmium
import pytest
from django.conf import settings
from django.db import connection
from rebuild_fixtures import (
    ALPHA_BRIDGE_ID,
    ALPHA_EAST_ID,
    ALPHA_WEST_ID,
    BARE_PATH_ID,
    BARE_PATH_NEXT_ID,
    BASE_CYCLEWAY_ID,
    BESIDE_TRAIL_ID,
    CAPITOL_SIDEWALK_ID,
    CAPITOL_WALK_ID,
    CBD_CYCLE_TRACK_ID,
    CBD_SIDEWALK_ID,
    CIRCLE_CROSSING_ID,
    CIRCLE_WALKWAY_ID,
    CONTRAFLOW_ONE_WAY_ID,
    CONTRAFLOW_ROUNDABOUT_ID,
    CONTRAFLOW_TWO_WAY_ID,
    DIVIDED_NORTH_ID,
    DIVIDED_SOUTH_ID,
    GIB,
    GOLF_CART_PATH_ID,
    GOLF_DRIVE_ID,
    GOLF_OUTSIDE_ID,
    GOLF_STREET_ID,
    GOLF_TRAIL_ID,
    INDUSTRIAL_DC_STREET_ID,
    INDUSTRIAL_DC_STREET_LINE,
    INDUSTRIAL_DRIVE_ID,
    INDUSTRIAL_STREET_ID,
    LUA_LOADED_LOG,
    MALL_MEMORIAL_ID,
    MALL_OFF_GROUNDS_ID,
    MALL_WALK_ID,
    MOUNTAIN_BIKE_ID,
    NAMED_ROAD_ON_ID,
    NAMED_STREET_EAST_ID,
    NAMED_STREET_ID,
    NATIONAL_MTB_ID,
    ONE_WAY_ID,
    OUTSIDE_ROAD_ID,
    PARALLEL_COUNT,
    QUARRY_OPEN_TRACK_ID,
    QUARRY_TRACK_ID,
    REGIONAL_ROUTE_ID,
    REPO,
    ROADSIDE_PATH_ID,
    SECURED_AND_BASE_ID,
    SECURED_ROAD_ID,
    SEPARATE_ROAD_ID,
    SINGLETRACK_ID,
    SUBURBAN_SIDEWALK_ID,
    TOWPATH_ABOVE_ID,
    TOWPATH_BELOW_ID,
    TRACK_GRADE1_ID,
    TRACK_NO_SURFACE_ID,
    TUNNEL_WALK_ID,
    WEEKEND_CLOSED_ID,
    WORKS_OUTSIDE_ID,
    FakeBinaries,
    box,
    build_contraflow_extract,
    build_dials_extract,
    build_golf_extract,
    build_long_trails_extract,
    build_named_bridge_extract,
    build_parallel_extract,
    build_secured_extract,
    build_split_street_extract,
    build_toy_extract,
    build_works_extract,
    extract_header,
    fake_fetch,
    install_source_extract,
    roomy_disk,
    state_polygons,
    write_reference_data,
)

from pipeline.borders import SyntheticNodeIds
from pipeline.extract import close_writer
from pipeline.rebuild import RebuildFailed, Stage, run_rebuild
from pipeline.run import RebuildContext, build_handlers
from pipeline.variants import Variant
from routemaker import unnamed
from routemaker.agency_lts import FORMULA_USED
from routemaker.stress import classify

pytestmark = pytest.mark.django_db(transaction=True)

NOT_SWAPPED = frozenset({Stage.SWAP, Stage.RECONCILE})


@pytest.fixture
def states():
    yield from state_polygons()


# The scratch directories the tests below make for themselves (a second extract
# beside the workspace's), removed after each test (combined correctness review,
# SF3: eight `mkdtemp` calls were never cleaned up, 2.4 GB of one run's 3.7 GB
# left under TMPDIR on a shared host).
_SCRATCH_DIRS: list[Path] = []


def _scratch_dir() -> Path:
    directory = Path(tempfile.mkdtemp())
    _SCRATCH_DIRS.append(directory)
    return directory


@pytest.fixture(autouse=True)
def _remove_scratch_dirs():
    yield
    while _SCRATCH_DIRS:
        shutil.rmtree(_SCRATCH_DIRS.pop(), ignore_errors=True)


@pytest.fixture
def estimates():
    """Asked for by a test that wants the trained model's level on streets no rater has read."""


@pytest.fixture(autouse=True)
def _formula_alone(request, monkeypatch):
    """These tests check that a road's facts reach the formula, whose levels are exact; the
    model's estimates, which stand over them on the map, have tests/test_street_estimates.py
    and the one test here that asks for `estimates`."""
    if "estimates" not in request.fixturenames:
        monkeypatch.setattr("pipeline.run.street_estimates.apply", lambda *args: 0)


@pytest.fixture
def workspace(segment_schemas):
    """A deployment that already has this week's extract on disk.

    Both files, under the names FETCH_EXTRACT produces them under, so the
    freshness rule reuses them: these tests are about the stages after the
    extract, and the ones about the extract itself start from an empty
    directory.
    """
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        yield install_source_extract(root), root


def count(schema: str, table: str = "segment") -> int:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM {schema}.{table}")
        return cursor.fetchone()[0]


def run_pipeline(
    source: Path,
    root: Path,
    *,
    binaries: FakeBinaries | None = None,
    urban=(100, 200, 300, 400, 500),
    sidepath=(),
    volume=(),
    roadway=(),
    pavement=(),
    bus_lanes=(),
    legality=(),
    crossings=(),
    agency_lts=(),
    skip: frozenset[Stage] = frozenset(),
    build_id: str | None = None,
    disk_usage=roomy_disk,
    release: bool = False,
):
    """The weekly task's call, with the binaries stood in for. `release`: let go of the
    classification's data as the worker does (`release_after_classification`)."""
    reference = write_reference_data(
        root,
        urban=urban,
        sidepath=sidepath,
        volume=volume,
        roadway=roadway,
        pavement=pavement,
        legality=legality,
        crossings=crossings,
        agency_lts=agency_lts,
    )
    if bus_lanes:
        (reference / "ddot-bus-lanes.json").write_text(json.dumps(list(bus_lanes)))
    context = RebuildContext(
        source_pbf=source,
        work_dir=root / "work",
        reference_dir=reference,
        tiles_dir=root / "tiles",
        elevation_dir=root / "elevation",
        release_after_classification=release,
        **({"build_id": build_id} if build_id else {}),
    )
    handlers = build_handlers(
        context,
        run=binaries or FakeBinaries(),
        fetch_elevation=fake_fetch,
        disk_usage=disk_usage,
    )
    report = run_rebuild(handlers, skip=skip)
    return context, report


# --- The source extract ---------------------------------------------------------


@pytest.fixture
def fresh_deployment(segment_schemas):
    """A box that has never run a rebuild: a data root with no extract in it.

    Which is the state the first rebuild used to fail in. FETCH_EXTRACT checked
    that `<DATA_ROOT>/extracts/source.osm.pbf` existed, nothing anywhere made
    that file, and no document said how to; the rebuild stopped at stage one
    with ReferenceDataMissing and the deployment could not proceed at all.
    """
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        yield root / "extracts" / "source.osm.pbf", root


def test_a_first_rebuild_downloads_merges_and_clips_its_own_extract(
    fresh_deployment, states
) -> None:
    """The whole of B-1, through the real stage: four Geofabrik downloads, one
    merge, one clip, both files kept, and the rebuild carries on to populate
    staging from what it produced."""
    source, root = fresh_deployment
    binaries = FakeBinaries()
    context, report = run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)

    assert report.completed, "the rebuild ran rather than stopping at stage one"
    downloads = [c for c in binaries.commands("curl") if not c[-1].endswith(".md5")]
    assert [c[-1] for c in downloads] == [
        "https://download.geofabrik.de/north-america/us/district-of-columbia/district-of-columbia-latest.osm.pbf",
        "https://download.geofabrik.de/north-america/us/maryland/maryland-latest.osm.pbf",
        "https://download.geofabrik.de/north-america/us/virginia/virginia-latest.osm.pbf",
        "https://download.geofabrik.de/north-america/us/west-virginia/west-virginia-latest.osm.pbf",
    ]
    osmium = binaries.commands("osmium")
    assert [c[1] for c in osmium] == ["merge", "extract"], "merged, then clipped"
    assert osmium[1][osmium[1].index("-s") + 1 : osmium[1].index("-s") + 4] == [
        "smart",
        "-S",
        "types=boundary,multipolygon",
    ], "PLAN:13's strategy, so boundary relations survive the clip and route relations do not"

    merged = root / "extracts" / "merged.osm.pbf"
    assert merged.is_file(), "the file valhalla_build_admins reads is kept"
    assert source.is_file(), "and the clip the rest of the rebuild reads"
    assert not list((root / "extracts").glob("*.part")), "nothing partial is left behind"
    assert count(settings.SEGMENT_SCHEMA_STAGING) == 5, "the extract it produced is the one it read"

    # The admin database is built from the merged file, which is the half of
    # PLAN:13 that was being read backwards: the clipped extract was handed to
    # valhalla_build_admins with a comment citing the plan as endorsing it.
    admins = binaries.commands("valhalla_build_admins")
    assert {c[-1] for c in admins} == {str(merged)}
    assert str(source) not in {c[-1] for c in admins}


def test_an_extract_from_earlier_in_the_week_is_not_downloaded_again(workspace, states) -> None:
    """1-2 GB per rebuild, and a rebuild is retried. The freshness rule is what
    makes a second run in the same week start at the tile build's speed rather
    than the network's."""
    source, root = workspace
    binaries = FakeBinaries()
    run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)

    assert binaries.commands("curl") == [], "a fresh extract is reused"
    assert binaries.commands("osmium") == []


def test_an_extract_older_than_the_limit_is_rebuilt(workspace, states) -> None:
    """The other half of the same rule, and the one that decides whether the
    weekly refresh refreshes anything: with no age check every rebuild after the
    first re-derived the whole map from one frozen snapshot."""
    source, root = workspace
    eight_days_ago = time.time() - 8 * 24 * 3600
    for name in ("source.osm.pbf", "merged.osm.pbf"):
        os.utime(root / name, (eight_days_ago, eight_days_ago))

    binaries = FakeBinaries()
    run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)

    assert len(binaries.commands("curl")) == 8, "the four states again, each with its MD5"
    assert source.stat().st_mtime > eight_days_ago, "and this week's clip replaced it"


def test_a_partial_download_left_behind_is_never_read_as_the_extract(
    fresh_deployment, states
) -> None:
    """A killed container leaves a `.part` holding an unknown amount of a real
    extract. Nothing downstream can tell a truncated PBF from a small region -
    osmium reads what is there - so it is neither renamed into place nor
    resumed."""
    source, root = fresh_deployment
    (root / "extracts").mkdir(parents=True)
    partials = {
        root / "extracts" / "source.osm.pbf.part": b"half of last week's clip",
        root / "extracts" / "district-of-columbia-latest.osm.pbf.part": b"half of the District",
    }
    for path, content in partials.items():
        path.write_bytes(content)

    binaries = FakeBinaries()
    run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)

    assert len(binaries.commands("curl")) == 8, "the partial file is not a download"
    for path in partials:
        assert not path.exists(), f"{path.name} was left behind"
    assert source.read_bytes() != partials[root / "extracts" / "source.osm.pbf.part"]
    assert count(settings.SEGMENT_SCHEMA_STAGING) == 5, "a readable extract was built"


def test_the_disk_gate_refuses_before_the_extract_is_downloaded(fresh_deployment, states) -> None:
    """The gate runs before the download, not after it.

    The extract is the largest thing this rebuild puts on the data volume - the
    four state files, the merge, then the clip, all under <DATA_ROOT>/extracts,
    which is the volume the gate measures - so a gate that ran once the extract
    was on disk would be a gate on a volume the rebuild had already filled.
    With no extract to measure it is sized from `source.ESTIMATED_BYTES`.
    """
    from pipeline.tiles import DiskGateRefused

    source, root = fresh_deployment

    def nearly_full(path):
        return shutil._ntuple_diskusage(total=200 * GIB, used=170 * GIB, free=30 * GIB)

    binaries = FakeBinaries()
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=binaries, disk_usage=nearly_full)

    assert caught.value.stage is Stage.FETCH_EXTRACT
    assert isinstance(caught.value.cause, DiskGateRefused)
    assert binaries.commands("curl") == [], "nothing was downloaded onto a full volume"
    assert not (root / "extracts").exists() or not list((root / "extracts").iterdir())


def test_a_deployment_configured_for_an_extract_nothing_writes_is_refused(
    fresh_deployment, states
) -> None:
    """The stage produces `source.osm.pbf` beside the merged file, under that
    name. A REBUILD_SOURCE_PBF naming anything else is a deployment reading a
    file no stage writes, which is the failure this check still exists for -
    and it says what was produced instead rather than only what is missing."""
    _source, root = fresh_deployment
    elsewhere = root / "extracts" / "last-years.osm.pbf"

    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(elsewhere, root, skip=NOT_SWAPPED)

    assert caught.value.stage is Stage.FETCH_EXTRACT
    assert "source extract missing" in str(caught.value.cause)
    assert "source.osm.pbf" in str(caught.value.cause), "it names what was produced"


# --- The pre-swap stages -------------------------------------------------------


def test_a_full_rebuild_populates_the_staging_schema(workspace, states) -> None:
    source, root = workspace
    _live, staging = settings.SEGMENT_SCHEMA_LIVE, settings.SEGMENT_SCHEMA_STAGING
    context, report = run_pipeline(source, root, skip=NOT_SWAPPED)

    assert report.completed, "stages must have run"
    assert count(staging) == 5, "one segment per way"
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT osm_way_id, stress_tier FROM {staging}.segment ORDER BY osm_way_id")
        tiers = dict(cursor.fetchall())

    assert tiers[200] == 1, "a trail is lowest stress"
    assert tiers[300] == 1, "a gravel farm track is a low-stress choice, not a hazard"
    # `>= 3` was exactly weak enough to let the classifier's 35 -> 45 mph
    # boundary mutation through: 35 mph is the LTS3/LTS4 boundary and the most
    # common arterial posting in the region, and a tier-3 reading here would be
    # the boundary having moved. Beginner's "zero top-tier distance" invariant
    # and the road-exposure report both key on LTS4, so the difference between
    # 3 and 4 is the difference between routing a beginner onto this road and
    # not.
    assert tiers[100] == 4, "a 35 mph secondary with no facility is top-tier stress"


def test_a_street_no_rater_has_read_has_the_models_level_on_the_map_and_the_routers(
    workspace, states, estimates
) -> None:
    from pipeline.extract import read_ways
    from routemaker.stress import ESTIMATED_RULE

    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT osm_way_id, stress_tier, stress_rule, estimate_miss "
            f"FROM {settings.SEGMENT_SCHEMA_STAGING}.segment WHERE osm_way_id IN (100, 200)"
        )
        rows = {way: rest for way, *rest in cursor.fetchall()}
    tier, rule, miss = rows[100]
    assert ESTIMATED_RULE in rule and miss > 0
    assert ESTIMATED_RULE not in rows[200][1] and rows[200][2] is None, "a trail is not a street"
    tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert tags[100]["rm:stress_tier"] == str(tier)


def test_the_border_node_reaches_the_staged_crossings_table(workspace, states) -> None:
    """The node ids are reassigned each rebuild, so the table is what records
    what each one means - and before the swap it is in staging, not live."""
    source, root = workspace
    staging = settings.SEGMENT_SCHEMA_STAGING
    run_pipeline(source, root, skip=NOT_SWAPPED)

    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT node_id, osm_way_id, state_a, state_b FROM {staging}.border_crossing"
        )
        rows = cursor.fetchall()
    assert len(rows) == 1
    node_id, way_id, state_a, state_b = rows[0]
    assert {state_a, state_b} == {"DC", "VA"}
    assert way_id == 100
    assert SyntheticNodeIds.is_synthetic(node_id)
    assert count(settings.SEGMENT_SCHEMA_LIVE, "border_crossing") == 0, "live is not written"


def test_the_written_extract_carries_the_border_node_in_the_way(workspace, states) -> None:
    """Round-tripped through a real PBF: a minted node id has to survive the
    write, which nothing verified before."""
    from pipeline.extract import read_ways

    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    ways = {w.osm_id: w for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert any(SyntheticNodeIds.is_synthetic(node_id) for node_id in ways[100].node_ids)
    assert 200 in ways, "the standard variant keeps trails"


def test_the_written_extract_keeps_its_node_block_sorted(workspace, states) -> None:
    """valhalla_build_tiles rejects an unsorted file outright.

    It reads node ids as unsigned and requires ascending order, so it aborts with
    "Detected unsorted input data" before writing a tile. The first version
    minted negative ids - which arrive as values near 2**64 - and wrote them
    ahead of the source nodes, so every tile build would have failed on the first
    block. Neither half was checked: the assertions were that the id was negative
    and that it came back out of the file again.
    """
    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    class Order(osmium.SimpleHandler):
        def __init__(self) -> None:
            super().__init__()
            self.node_ids: list[int] = []

        def node(self, n) -> None:  # noqa: N802
            self.node_ids.append(n.id)

    for variant in Variant:
        order = Order()
        order.apply_file(str(context.variant_pbf(variant)))
        assert order.node_ids == sorted(order.node_ids), f"{variant.value} node block is unsorted"
        minted = [i for i in order.node_ids if SyntheticNodeIds.is_synthetic(i)]
        source_ids = [i for i in order.node_ids if not SyntheticNodeIds.is_synthetic(i)]
        assert minted, f"{variant.value} carries no minted node"
        assert min(minted) > max(source_ids), "minted nodes must append, not interleave"


def test_the_no_trail_variant_drops_the_trail(workspace, states) -> None:
    from pipeline.extract import read_ways

    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    ways = {w.osm_id for w in read_ways(context.variant_pbf(Variant.NO_TRAIL))}
    assert 200 not in ways, "a mass ride cannot use an eight-foot path"
    assert 100 in ways


def test_the_ebike_variant_is_not_a_copy_of_standard(workspace, states) -> None:
    """inject()'s result was computed and discarded, so the e-bike extract was
    byte-identical to standard and an e-bike route could run where e-bikes are
    barred - the app asserting a legality it has no basis for."""
    from pipeline.extract import read_ways

    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    ebike = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.EBIKE))}
    standard = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert ebike[400].get("bicycle") == "no", "an e-bike-barred way must be barred here"
    assert standard[400].get("bicycle") != "no", "and not on the standard variant"


def test_stress_reaches_the_extract_the_tiles_are_built_from(workspace, states) -> None:
    """Classification ran after the tiles were built, so the tag transform read
    a tier that did not exist yet and the graph carried no stress at all.

    The value is asserted, not its presence. `rm:stress_tier` is what
    `lua/graph.lua` turns into the cycleway write and what every preset's
    use_roads dial is reasoned against, so a tier that is merely *there* is not
    the check: writing a constant 1 onto every way - the whole District read as
    a quiet residential street - left the earlier version of this test green.
    35 mph secondary with no facility is LTS4, and the difference between 3 and
    4 is the difference between routing a beginner onto this road and not.

    Checked on all three variant extracts, because each is written from its own
    per-way tag set and the tiles are built from all three.
    """
    from pipeline.extract import read_ways

    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    # The classifier's own answer for each way, from the run that just happened.
    expected = {way_id: str(int(stress.tier)) for way_id, stress in context.stress_by_way.items()}
    assert expected[100] == "4", "a 35 mph secondary with no facility is top-tier stress"
    assert expected[200] == "1", "and a trail is lowest"

    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        for way_id, tier in sorted(expected.items()):
            if way_id not in tags:
                continue  # dropped from this variant; test_the_no_trail_... covers that
            assert tags[way_id].get("rm:stress_tier") == tier, (
                f"{variant.value}: way {way_id} carries "
                f"{tags[way_id].get('rm:stress_tier')!r}, not the classifier's {tier!r}"
            )
        assert len(set(tags[w].get("rm:stress_tier") for w in tags)) > 1, (
            f"{variant.value}: every way carries the same tier, which is not a classification"
        )

    tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert tags[200].get("rm:trail_class") == "yes"


def test_the_facility_class_reaches_the_extracts_and_the_segment_table(workspace, states) -> None:
    """One source of truth (routemaker.facility): the class the rebuild computes
    is the one the transform routes on and the one the segment table stores.
    Mass Ride's variant carries no class at all, only the neutral marker, so no
    facility makes a street cheaper for it (the owner, 2026-09-27)."""
    from django.db import connection

    from pipeline.extract import read_ways
    from routemaker.facility import facility

    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    classes = context.facility_by_way
    assert classes, "the rebuild classified no facility"
    # The trail is a path; the 35 mph secondary with no facility is none.
    assert classes[200] == "path"
    assert classes[100] == "none"
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        for way_id, way_tags in tags.items():
            if way_id not in classes:
                continue
            if variant is Variant.NO_TRAIL:
                assert way_tags.get("rm:facility") is None, (variant.value, way_id)
                assert way_tags.get("rm:facility_neutral") == "yes", (variant.value, way_id)
            else:
                assert way_tags.get("rm:facility") == classes[way_id], (variant.value, way_id)
                assert way_tags.get("rm:facility_neutral") is None, (variant.value, way_id)

    staging = context.staging_schema
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT DISTINCT osm_way_id, facility FROM {staging}.segment")
        stored = dict(cursor.fetchall())
    assert stored == {way_id: classes[way_id] for way_id in stored}
    # And the class is the pure function's answer for the way's tags (the
    # fixture has no road that maps its facility separately).
    for way in context.ways:
        if way.osm_id in stored:
            assert stored[way.osm_id] == facility(way.tags).value, way.osm_id


def run_dials_extract(tmp_path, **kwargs):
    source = install_source_extract(tmp_path, build_dials_extract, **kwargs)
    ids = (
        WEEKEND_CLOSED_ID,
        SEPARATE_ROAD_ID,
        BESIDE_TRAIL_ID,
        CBD_SIDEWALK_ID,
        CBD_CYCLE_TRACK_ID,
        SINGLETRACK_ID,
        TOWPATH_ABOVE_ID,
        TOWPATH_BELOW_ID,
        DIVIDED_NORTH_ID,
        DIVIDED_SOUTH_ID,
        ONE_WAY_ID,
    )
    context, _ = run_pipeline(source, tmp_path, urban=ids, skip=NOT_SWAPPED)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT osm_way_id, facility, car_free_when "
            f"FROM {context.staging_schema}.segment"
        )
        stored = {way_id: (kind, set(when)) for way_id, kind, when in cursor.fetchall()}
    return context, stored


def stored_map_class(context) -> dict[int, str]:
    """Each way's map class as the rebuild wrote it to the segment table."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT osm_way_id, map_class FROM {context.staging_schema}.segment"
        )
        return dict(cursor.fetchall())


def test_a_road_closed_every_weekend_is_a_path_on_the_weekend_graphs_only(
    tmp_path, segment_schemas, states
) -> None:
    """Through the rebuild, from the map's own conditional tag: the segment
    table records the closure, and the weekend extracts - the standard graph's
    weekend twin and Road Bike's (the owner, 2026-11-08, "New weekend graph") -
    alone carry the road as a tier-1 path (mutation review r1, P1, P4 and W4:
    each cut the closure off with the suite green)."""
    from pipeline.extract import read_ways

    context, stored = run_dials_extract(tmp_path)
    assert stored[WEEKEND_CLOSED_ID] == ("none", {"weekend"})
    assert stored[SEPARATE_ROAD_ID][1] == set()
    tier = int(context.stress_by_way[WEEKEND_CLOSED_ID].tier)
    assert tier > 1, "the fixture's road is busier than a path, or the check shows nothing"
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}[
            WEEKEND_CLOSED_ID
        ]
        if variant in (Variant.WEEKEND, Variant.PAVED_WEEKEND):
            assert (tags.get("rm:facility"), tags.get("rm:stress_tier")) == ("path", "1")
        else:
            assert tags.get("rm:stress_tier") == str(tier), variant.value
            assert tags.get("rm:facility") != "path", variant.value


def test_a_circle_parks_walkway_and_its_crossing_open_to_bicycles(
    tmp_path, segment_schemas, states
) -> None:
    """The owner, 2026-10-17: the circle parks are open to bikes. An untagged footway
    inside Dupont Circle, and the crossing from it to the street, carry bicycle=yes into
    every graph that keeps footways, and no closure puts them back."""
    from pipeline.extract import read_ways

    context, _stored = run_dials_extract(tmp_path)
    assert context.circle_park_ways == {CIRCLE_WALKWAY_ID, CIRCLE_CROSSING_ID}
    seen = 0
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        for way_id in (CIRCLE_WALKWAY_ID, CIRCLE_CROSSING_ID):
            if way_id in tags:
                seen += 1
                assert tags[way_id].get("bicycle") == "yes", (variant.value, way_id)
                assert tags[way_id].get("rm:no_bicycle") is None, (variant.value, way_id)
    assert seen
    assert CIRCLE_WALKWAY_ID not in context.no_bicycle


def test_a_capitol_grounds_walk_opens_and_its_sidewalk_keeps_the_sidewalk_rule(
    tmp_path, segment_schemas, states
) -> None:
    """The owner, 2026-10-21: "The paths on the capitol complex are legal for use and are
    common routes." An untagged walk on the West Front lawn carries bicycle=yes into every
    graph that keeps footways; a sidewalk on the grounds is not opened outright and is
    ridden at the sidewalk rule's price instead (the CBD's ban does not reach it)."""
    from pipeline.extract import read_ways

    context, _stored = run_dials_extract(tmp_path)
    assert context.capitol_ways == {CAPITOL_WALK_ID}
    assert CAPITOL_WALK_ID not in context.no_bicycle
    assert CAPITOL_SIDEWALK_ID not in context.no_bicycle
    assert CAPITOL_SIDEWALK_ID in context.sidewalk_rides
    seen = 0
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if CAPITOL_WALK_ID in tags:
            seen += 1
            assert tags[CAPITOL_WALK_ID].get("bicycle") == "yes", variant.value
            assert tags[CAPITOL_WALK_ID].get("rm:no_bicycle") is None, variant.value
        if CAPITOL_SIDEWALK_ID in tags:
            assert tags[CAPITOL_SIDEWALK_ID].get("bicycle") is None, variant.value
    assert seen


def test_a_monument_grounds_walk_opens_and_a_memorial_walk_stays_closed(
    tmp_path, segment_schemas, states
) -> None:
    """The owner, 2026-10-25: the Washington Monument grounds' paths "are available for
    bicycling", and at the Vietnam Veterans Memorial "Some parts here are closed, such
    as the memorial itself, but not the path to it." An untagged walk on the grounds
    carries bicycle=yes into every graph that keeps footways; the walk along the wall,
    and a walk off the grounds, get nothing written."""
    from pipeline.extract import read_ways

    context, _stored = run_dials_extract(tmp_path)
    assert context.mall_ways == {MALL_WALK_ID}
    assert MALL_WALK_ID not in context.no_bicycle
    seen = 0
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if MALL_WALK_ID in tags:
            seen += 1
            assert tags[MALL_WALK_ID].get("bicycle") == "yes", variant.value
            assert tags[MALL_WALK_ID].get("rm:no_bicycle") is None, variant.value
        for closed in (MALL_MEMORIAL_ID, MALL_OFF_GROUNDS_ID):
            if closed in tags:
                assert tags[closed].get("bicycle") is None, (variant.value, closed)
    assert seen


def test_a_roadless_sidewalk_is_ridden_as_a_link_but_not_on_mass_rides(
    tmp_path, segment_schemas, states
) -> None:
    """The owner, 2026-10-20: "Bikes can go on sidewalks". An untagged sidewalk outside
    downtown carries `rm:sidewalk` into every graph but Mass Ride's, the e-bike one and Road Bike's;
    the downtown one stays barred and the circle park's crossing stays plainly open."""
    from pipeline.extract import read_ways
    from pipeline.run import NO_SIDEWALK_VARIANTS

    context, _stored = run_dials_extract(tmp_path)
    assert SUBURBAN_SIDEWALK_ID in context.sidewalk_rides
    assert CBD_SIDEWALK_ID not in context.sidewalk_rides
    assert CIRCLE_CROSSING_ID not in context.sidewalk_rides, "the circle parks open it outright"
    # Beside no road at all (the fixture draws none near it): a connector, priced as a link
    # rather than a last resort (#1447, Briggs Road in Glenmont).
    assert SUBURBAN_SIDEWALK_ID not in context.sidewalk_last_resort
    assert int(context.stress_by_way[SUBURBAN_SIDEWALK_ID].tier) == 3
    seen = set()
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if SUBURBAN_SIDEWALK_ID not in tags:
            continue
        seen.add(variant)
        # Nor on the e-bike and Road Bike graphs (the owner, 2026-11-14: "road bikes probably
        # never. Ebikes are typically prohibited from sidewalks").
        unridden = variant is Variant.NO_TRAIL or variant in NO_SIDEWALK_VARIANTS
        # A connector (the owner, 2026-12-10: "Make sure not to skip connectors"): priced as
        # a link and traced as the footway it is (`sidewalks.CONNECTOR`).
        expected = None if unridden else "connector"
        assert tags[SUBURBAN_SIDEWALK_ID].get("rm:sidewalk") == expected, variant.value
    assert Variant.STANDARD in seen


def test_a_long_tunnel_walk_is_kept_at_a_sidewalks_price(tmp_path, segment_schemas, states) -> None:
    """Stephen, 2027-01-02, of the sidewalk beside Beach Drive under the Zoo: "too narrow for
    through traffic". It is walked, and takes a sidewalk's price, so a way to ride round it
    wins."""
    from pipeline.extract import read_ways

    context, _stored = run_dials_extract(tmp_path)
    assert TUNNEL_WALK_ID in context.walk_bike and TUNNEL_WALK_ID not in context.no_bicycle
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT walk_bike, map_class FROM {context.staging_schema}.segment "
            "WHERE osm_way_id = %s",
            [TUNNEL_WALK_ID],
        )
        assert cursor.fetchall() == [(True, "road")]
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if variant is Variant.STANDARD:
            assert TUNNEL_WALK_ID in tags
        if TUNNEL_WALK_ID in tags:
            assert tags[TUNNEL_WALK_ID]["bicycle"] == "dismount", variant.value
            assert tags[TUNNEL_WALK_ID]["footway"] == "sidewalk", variant.value
            assert "rm:no_bicycle" not in tags[TUNNEL_WALK_ID], variant.value


def test_a_downtown_sidewalk_is_barred_to_bicycles_in_every_graph(
    tmp_path, segment_schemas, states
) -> None:
    """OWNER-DECISIONS 104: no sidewalk riding in the Central Business
    District. The sidewalk is marked on every variant's extract; the cycle track
    beside it, signed bicycle=designated, is not."""
    from pipeline.extract import read_ways

    context, _stored = run_dials_extract(tmp_path)
    assert context.cbd_sidewalks == {CBD_SIDEWALK_ID}
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if CBD_SIDEWALK_ID in tags:
            assert tags[CBD_SIDEWALK_ID].get("rm:no_bicycle") == "cbd_sidewalk", variant.value
        if CBD_CYCLE_TRACK_ID in tags:
            assert tags[CBD_CYCLE_TRACK_ID].get("rm:no_bicycle") is None, variant.value
    # The map agrees (integration of calibration and tiles-zoom): the barred
    # sidewalk is left to the base map, the cycle track is drawn.
    drawn = stored_map_class(context)
    assert drawn[CBD_SIDEWALK_ID] == "barred"
    assert drawn[CBD_CYCLE_TRACK_ID] == "road"


def test_a_business_district_sidewalk_is_barred_where_the_state_law_says_so(
    tmp_path, segment_schemas, states, monkeypatch
) -> None:
    """The rule wired through the rebuild (`pipeline.business_districts`): in
    Pennsylvania a sidewalk past business land is closed on every graph and left off the
    stress map."""
    from pipeline import business_districts
    from pipeline import states as state_places
    from pipeline.extract import read_ways

    placed = state_places.way_states
    monkeypatch.setattr(
        state_places,
        "way_states",
        lambda *args, **kwargs: {**placed(*args, **kwargs), SUBURBAN_SIDEWALK_ID: "PA"},
    )

    def business_land_along(frontages, _pbf) -> None:
        (lon1, lat1), (lon2, lat2) = frontages.sidewalks[SUBURBAN_SIDEWALK_ID]
        west, east = min(lon1, lon2) - 0.005, max(lon1, lon2) + 0.005
        south, north = min(lat1, lat2) - 0.005, max(lat1, lat2) + 0.005
        frontages.outlines.append(
            [(west, south), (east, south), (east, north), (west, north), (west, south)]
        )

    monkeypatch.setattr(business_districts.Frontages, "read_points", business_land_along)
    context, _stored = run_dials_extract(tmp_path)
    assert context.no_bicycle[SUBURBAN_SIDEWALK_ID] == "business_sidewalk"
    assert context.no_bicycle[CBD_SIDEWALK_ID] == "cbd_sidewalk", "the District's own rule first"
    assert SUBURBAN_SIDEWALK_ID not in context.sidewalk_rides
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if SUBURBAN_SIDEWALK_ID in tags:
            assert tags[SUBURBAN_SIDEWALK_ID].get("rm:no_bicycle") == "business_sidewalk"
            assert tags[SUBURBAN_SIDEWALK_ID].get("rm:sidewalk") is None, variant.value
    assert stored_map_class(context)[SUBURBAN_SIDEWALK_ID] == "barred"


def test_a_sidewalk_is_barred_where_the_law_bars_riding_on_them_all(
    tmp_path, segment_schemas, states, monkeypatch
) -> None:
    from pipeline import states as state_places
    from pipeline.extract import read_ways

    placed = state_places.way_states
    monkeypatch.setattr(
        state_places,
        "way_states",
        lambda *args, **kwargs: {**placed(*args, **kwargs), SUBURBAN_SIDEWALK_ID: "NH"},
    )
    context, _stored = run_dials_extract(tmp_path)
    assert context.no_bicycle[SUBURBAN_SIDEWALK_ID] == "banned_sidewalk"
    assert SUBURBAN_SIDEWALK_ID not in context.sidewalk_rides
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if SUBURBAN_SIDEWALK_ID in tags:
            assert tags[SUBURBAN_SIDEWALK_ID].get("rm:no_bicycle") == "banned_sidewalk"
    assert stored_map_class(context)[SUBURBAN_SIDEWALK_ID] == "barred"


def test_a_footway_opened_to_its_destination_stays_in_the_no_signal_map(
    tmp_path, segment_schemas, states, monkeypatch
) -> None:
    """The Zoo's spur: the graph opens it, though its own tags say nothing of bicycles."""
    from routemaker import zoo

    monkeypatch.setattr(zoo, "spur_ways", lambda: frozenset({SUBURBAN_SIDEWALK_ID}))
    context, _stored = run_dials_extract(tmp_path)
    assert context.destination_only == {SUBURBAN_SIDEWALK_ID}
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT osm_way_id FROM {context.staging_schema}.offline_way")
        assert SUBURBAN_SIDEWALK_ID in {way for (way,) in cursor.fetchall()}


def test_singletrack_is_closed_and_the_towpath_is_a_path_either_side_of_lock_21(
    tmp_path, segment_schemas, states
) -> None:
    """OWNER-DECISIONS 111 and 93, through the rebuild."""
    from pipeline.extract import read_ways

    context, stored = run_dials_extract(tmp_path)
    assert context.singletracks == {SINGLETRACK_ID}
    for way_id in (TOWPATH_ABOVE_ID, TOWPATH_BELOW_ID):
        assert stored[way_id][0] == "path", way_id
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if SINGLETRACK_ID in tags:
            # Rated, so open on the Mountain Bike graph though it has no bicycle tag (the
            # owner's choice of 2026-10-19, "Rated, MTB and Gravel"); level 2 is above the
            # off-road graph's cap (green), so Gravel's stays closed like every other.
            want = None if variant is Variant.MTB else "singletrack"
            assert tags[SINGLETRACK_ID].get("rm:no_bicycle") == want, variant.value
        for way_id in (TOWPATH_ABOVE_ID, TOWPATH_BELOW_ID):
            if way_id in tags:
                assert tags[way_id].get("rm:no_bicycle") is None, (variant.value, way_id)
    # The map agrees: the singletrack is drawn on the mountain-bike layer alone (its rating
    # is all that closes it, since the natural-surface rule yields to a rating), and the
    # towpath either side of lock 21 is an ordinary way.
    drawn = stored_map_class(context)
    assert context.drawn_singletracks == {SINGLETRACK_ID}
    assert context.offroad_singletracks == set()
    assert drawn[SINGLETRACK_ID] == "road"
    assert drawn[TOWPATH_ABOVE_ID] == drawn[TOWPATH_BELOW_ID] == "road"
    # Its level is written all the same (`mtb:scale` 2, level 2), and the towpath, rated
    # IMBA 0, a gravel trail (456b), has none.
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT osm_way_id, mtb_level FROM {context.staging_schema}.segment "
            "WHERE osm_way_id = ANY(%s)",
            [[SINGLETRACK_ID, TOWPATH_ABOVE_ID, TOWPATH_BELOW_ID]],
        )
        levels = dict(cursor.fetchall())
    assert levels == {SINGLETRACK_ID: 2, TOWPATH_ABOVE_ID: None, TOWPATH_BELOW_ID: None}


def test_rated_singletrack_open_but_for_its_rating_is_drawn_on_the_mtb_layer_with_its_level(
    tmp_path, segment_schemas, states
) -> None:
    """OWNER-DECISIONS 456 (docs/MTB-TOPO-PLAN.md, slice 2), through the rebuild: singletrack
    with a bicycle tag, which nothing but its rating closes, is drawn (map class road) as a
    mountain-bike-only way with its level and no path rail, so only the mountain-bike layer
    draws it; every graph but Mountain Bike's still closes it (that graph keeps it open and
    the plan-time level gate in core.mtb holds a rider to their hardest level)."""
    from pipeline.extract import read_ways

    tags = {
        "highway": "path",
        "bicycle": "yes",
        "surface": "dirt",
        "mtb:scale": "5",
        "ref": "Loop 3",
        "trailblazed:colour": "orange",
    }
    context, stored = run_dials_extract(tmp_path, singletrack_tags=tags)
    assert context.singletracks == context.drawn_singletracks == {SINGLETRACK_ID}
    for variant in Variant:
        found = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if SINGLETRACK_ID in found:
            want = None if variant is Variant.MTB else "singletrack"
            assert found[SINGLETRACK_ID].get("rm:no_bicycle") == want, variant.value
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT map_class, mtb_only, mtb_level, facility, trail_route, mtb_name "
            f"FROM {context.staging_schema}.segment WHERE osm_way_id = %s",
            [SINGLETRACK_ID],
        )
        rows = cursor.fetchall()
    # S5 is level 4 (S4-S6); no `name`, so its `ref` names it (2026-10-10).
    assert rows == [("road", True, 4, "none", 0, "Loop 3")]
    # And its blaze, which the map draws the name in (Stephen, 2026-12-21).
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT trail_blaze FROM {context.staging_schema}.segment "
            "WHERE osm_way_id = %s",
            [SINGLETRACK_ID],
        )
        assert cursor.fetchall() == [("orange",)]


@pytest.mark.parametrize(
    ("tags", "name"),
    [
        # The mountain-bike class, as those paths are in a preserve (tests/test_trailaccess.py).
        ({"highway": "path", "bicycle": "yes", "mtb:scale": "2"}, "Unnamed Trail"),
        ({"highway": "track"}, "Unnamed Trail"),
        ({"highway": "path", "bicycle": "yes"}, "Unnamed Path"),
    ],
)
def test_a_blazed_way_with_no_name_keeps_its_blaze_and_is_stored_with_no_name(
    tmp_path, segment_schemas, states, tags, name
) -> None:
    """Stephen, 2026-12-22, the blue-blazed shortcuts at CREW Flint Pen Strand: the rebuild writes
    the blaze and leaves the name empty; "Unnamed Trail" is made up only when shown
    (`routemaker.unnamed`)."""
    tags = {**tags, "trailblazed": "yes", "trailblazed:colour": "blue"}
    context, _ = run_dials_extract(tmp_path, singletrack_tags=tags)
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT trail_name, mtb_name, trail_blaze, {unnamed.UNNAMED_NAME_SQL} "
            f"FROM {context.staging_schema}.segment s WHERE osm_way_id = %s",
            [SINGLETRACK_ID],
        )
        [(trail_name, mtb_name, blaze, shown)] = cursor.fetchall()
    assert (trail_name, mtb_name, blaze) == (None, None, "blue")
    assert shown == name


def test_a_secured_compound_is_closed_reported_and_left_off_the_map_through_the_rebuild(
    tmp_path, segment_schemas, states, monkeypatch
) -> None:
    """The secured-compound rule wired through the rebuild (owner report 2026-10-06;
    final-review mutants M2): its closures reach the no-bicycle reasons and every
    graph, the military rule's ways are skipped, the report lists it, the through
    check counts its ways as inside, and its closed road is not drawn."""
    from pipeline import restricted_areas
    from pipeline.extract import read_ways
    from pipeline.run import DISCREPANCY_REPORT_DIR, SECURED_REPORT_NAME

    calls = []
    real_through = restricted_areas.through_networks

    def spy(found, node_ids, outside_open, *args, **kwargs):
        calls.append(({m.way_id for m in found}, set(outside_open)))
        return real_through(found, node_ids, outside_open, *args, **kwargs)

    monkeypatch.setattr(restricted_areas, "through_networks", spy)
    source = install_source_extract(tmp_path, build_secured_extract)
    context, report = run_pipeline(source, tmp_path, skip=NOT_SWAPPED)

    assert Stage.VALIDATE_TILES in report.completed
    secured = {m.way_id: m for m in context.secured_ways}
    military = {m.way_id: m for m in context.military_ways}
    assert secured[SECURED_ROAD_ID].closed
    assert secured[SECURED_ROAD_ID].installation == "Test Compound"
    # A way inside both outlines is the base's alone.
    assert SECURED_AND_BASE_ID in military and SECURED_AND_BASE_ID not in secured
    assert not military[BASE_CYCLEWAY_ID].closed
    assert context.no_bicycle[SECURED_ROAD_ID] == restricted_areas.SECURED_NO_BICYCLE
    assert context.no_bicycle[SECURED_AND_BASE_ID] == restricted_areas.MILITARY_NO_BICYCLE
    assert OUTSIDE_ROAD_ID not in context.no_bicycle
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if SECURED_ROAD_ID in tags:
            assert tags[SECURED_ROAD_ID].get("rm:no_bicycle") == "secured", variant.value
    # The report lists it under its compound.
    rows = list(
        csv.DictReader((context.work_dir / DISCREPANCY_REPORT_DIR / SECURED_REPORT_NAME).open())
    )
    assert [(int(r["way_id"]), r["facility"], r["status"]) for r in rows] == [
        (SECURED_ROAD_ID, "Test Compound", "closed")
    ]
    # The base's through check counts the compound's ways as inside, never as the
    # public network a route through the base could join.
    (base_call,) = [c for c in calls if BASE_CYCLEWAY_ID in c[0]]
    assert SECURED_ROAD_ID not in base_call[1]
    assert context.military_through == [] and context.secured_through == []
    # The closed compound road is left off the map; the public street is drawn.
    drawn = stored_map_class(context)
    assert drawn[SECURED_ROAD_ID] == "hidden"
    assert drawn[OUTSIDE_ROAD_ID] == "road"
    # And the map's road panel can say why (OWNER-DECISIONS 441a; segment.bike_access_reason).
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT osm_way_id, bike_access_reason FROM {context.staging_schema}.segment"
        )
        reasons = dict(cursor.fetchall())
    assert reasons[SECURED_ROAD_ID] == "secured"
    assert reasons[SECURED_AND_BASE_ID] == "military"
    assert reasons[OUTSIDE_ROAD_ID] is None


def test_a_quarry_and_an_industrial_area_close_their_own_ways_through_the_rebuild(
    tmp_path, segment_schemas, states
) -> None:
    """The works rule wired through the rebuild (owner report 2026-10-12: a Cat 4 climb on
    the Travilah quarry's haul roads, `highway=track` and nothing else). A quarry's track
    closes on every graph, is left off the map and says why; one its own `bicycle=yes`
    opens stays; an industrial area's unnamed drive closes and its named street stays; and
    a service road DDOT's Roadway Block records hold stays open, as a public street (DC
    data wins over OSM, OWNER-DECISIONS 190)."""
    from pipeline import restricted_areas
    from pipeline.extract import read_ways
    from pipeline.run import DISCREPANCY_REPORT_DIR, WORKS_REPORT_NAME

    source = install_source_extract(tmp_path, build_works_extract)
    block = {
        "id": "dc-plant",
        "coordinates": INDUSTRIAL_DC_STREET_LINE,
        "facts": {"agency": "dc-roadway-block", "name": "Plant Drive"},
    }
    context, report = run_pipeline(source, tmp_path, roadway=[block], skip=NOT_SWAPPED)

    assert Stage.VALIDATE_TILES in report.completed
    works = {m.way_id: m for m in context.works_ways}
    assert works[QUARRY_TRACK_ID].closed
    assert works[QUARRY_TRACK_ID].installation == "Test Quarry (quarry)"
    assert not works[QUARRY_OPEN_TRACK_ID].closed
    assert works[INDUSTRIAL_DRIVE_ID].closed
    assert not works[INDUSTRIAL_STREET_ID].closed
    assert WORKS_OUTSIDE_ID not in works
    assert context.road_facts_by_way[INDUSTRIAL_DC_STREET_ID].agency == "dc-roadway-block"
    assert not works[INDUSTRIAL_DC_STREET_ID].closed
    assert works[INDUSTRIAL_DC_STREET_ID].why == restricted_areas.WHY_WORKS_DC_STREET
    assert context.no_bicycle[QUARRY_TRACK_ID] == restricted_areas.WORKS_NO_BICYCLE
    assert context.no_bicycle[INDUSTRIAL_DRIVE_ID] == restricted_areas.WORKS_NO_BICYCLE
    for way_id in (
        QUARRY_OPEN_TRACK_ID,
        INDUSTRIAL_STREET_ID,
        INDUSTRIAL_DC_STREET_ID,
        WORKS_OUTSIDE_ID,
    ):
        assert way_id not in context.no_bicycle
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if QUARRY_TRACK_ID in tags:
            assert tags[QUARRY_TRACK_ID].get("rm:no_bicycle") == "works", variant.value
    rows = list(
        csv.DictReader((context.work_dir / DISCREPANCY_REPORT_DIR / WORKS_REPORT_NAME).open())
    )
    assert {(int(r["way_id"]), r["status"]) for r in rows} == {
        (QUARRY_TRACK_ID, "closed"),
        (QUARRY_OPEN_TRACK_ID, "open"),
        (INDUSTRIAL_DRIVE_ID, "closed"),
        (INDUSTRIAL_STREET_ID, "open"),
        (INDUSTRIAL_DC_STREET_ID, "open"),
    }
    drawn = stored_map_class(context)
    assert drawn[QUARRY_TRACK_ID] == "hidden"
    assert drawn[INDUSTRIAL_DRIVE_ID] == "hidden"
    assert drawn[QUARRY_OPEN_TRACK_ID] == "road"
    assert drawn[INDUSTRIAL_STREET_ID] == "road"
    assert drawn[INDUSTRIAL_DC_STREET_ID] == "road"
    assert drawn[WORKS_OUTSIDE_ID] == "road"
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT osm_way_id, bike_access_reason FROM {context.staging_schema}.segment"
        )
        reasons = dict(cursor.fetchall())
    assert reasons[QUARRY_TRACK_ID] == "works"
    assert reasons[WORKS_OUTSIDE_ID] is None


def test_a_golf_courses_cart_paths_close_through_the_rebuild(
    tmp_path, segment_schemas, states
) -> None:
    """The golf rule wired through the rebuild (owner report 2026-10-21: Woodmont Country
    Club's cart paths, plain `highway=path`, drawn as bike paths). The cart path closes on
    every graph and is left to the base map, the clubhouse drive closes and is hidden, and
    the public street and the named trail across the course stay drawn and open."""
    from pipeline import restricted_areas
    from pipeline.extract import read_ways
    from pipeline.run import DISCREPANCY_REPORT_DIR, GOLF_REPORT_NAME

    source = install_source_extract(tmp_path, build_golf_extract)
    context, report = run_pipeline(source, tmp_path, skip=NOT_SWAPPED)

    assert Stage.VALIDATE_TILES in report.completed
    golf = {m.way_id: m for m in context.golf_ways}
    assert golf[GOLF_CART_PATH_ID].closed
    assert golf[GOLF_CART_PATH_ID].installation == "Test Country Club"
    assert golf[GOLF_DRIVE_ID].closed
    assert not golf[GOLF_STREET_ID].closed
    assert not golf[GOLF_TRAIL_ID].closed
    assert GOLF_OUTSIDE_ID not in golf
    for way_id in (GOLF_CART_PATH_ID, GOLF_DRIVE_ID):
        assert context.no_bicycle[way_id] == restricted_areas.GOLF_NO_BICYCLE
    for way_id in (GOLF_STREET_ID, GOLF_TRAIL_ID, GOLF_OUTSIDE_ID):
        assert way_id not in context.no_bicycle
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if GOLF_CART_PATH_ID in tags:
            assert tags[GOLF_CART_PATH_ID].get("rm:no_bicycle") == "golf", variant.value
    rows = list(
        csv.DictReader((context.work_dir / DISCREPANCY_REPORT_DIR / GOLF_REPORT_NAME).open())
    )
    assert {(int(r["way_id"]), r["status"]) for r in rows} == {
        (GOLF_CART_PATH_ID, "closed"),
        (GOLF_DRIVE_ID, "closed"),
        (GOLF_STREET_ID, "open"),
        (GOLF_TRAIL_ID, "open"),
    }
    drawn = stored_map_class(context)
    assert drawn[GOLF_CART_PATH_ID] == "barred"
    assert drawn[GOLF_DRIVE_ID] == "hidden"
    assert drawn[GOLF_STREET_ID] == "road"
    assert drawn[GOLF_TRAIL_ID] == "road"
    assert drawn[GOLF_OUTSIDE_ID] == "road"


def test_a_farm_track_closes_through_the_rebuild(tmp_path, segment_schemas, states) -> None:
    """The track rule wired through the rebuild (owner report 2026-10-21: rural farm
    tracks around Dickerson "likely private roads that we can't legally use"). A bare
    `highway=track` closes on every graph, is listed, and is hidden from the map; the
    trails beside it are not tracks and are not judged."""
    from pipeline import restricted_areas
    from pipeline.extract import read_ways
    from pipeline.run import DISCREPANCY_REPORT_DIR, TRACK_REPORT_NAME

    source = install_source_extract(tmp_path, build=build_long_trails_extract)
    context, report = run_pipeline(source, tmp_path, skip=NOT_SWAPPED)

    assert report.completed
    tracks = {m.way_id: m for m in context.track_ways}
    for way_id in (TRACK_NO_SURFACE_ID, TRACK_GRADE1_ID):
        assert tracks[way_id].closed
        assert context.no_bicycle[way_id] == restricted_areas.TRACK_NO_BICYCLE
    assert BARE_PATH_ID not in tracks and BARE_PATH_ID not in context.no_bicycle
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if TRACK_NO_SURFACE_ID in tags:
            assert tags[TRACK_NO_SURFACE_ID].get("rm:no_bicycle") == "track", variant.value
    rows = list(
        csv.DictReader((context.work_dir / DISCREPANCY_REPORT_DIR / TRACK_REPORT_NAME).open())
    )
    assert {(int(r["way_id"]), r["status"]) for r in rows} == {
        (TRACK_NO_SURFACE_ID, "closed"),
        (TRACK_GRADE1_ID, "closed"),
    }
    drawn = stored_map_class(context)
    assert drawn[TRACK_NO_SURFACE_ID] == "hidden"
    assert drawn[BARE_PATH_ID] == "road"


def test_a_wilderness_closes_its_trails_through_the_rebuild(
    tmp_path, segment_schemas, states, monkeypatch
) -> None:
    """The wilderness rule wired through the rebuild (16 U.S.C. 1133(c)): a track inside one is
    this rule's and not the track rule's, and a path closes though its tag says `bicycle=yes`,
    on every graph; the track outside stays the track rule's."""
    from pipeline import restricted_areas
    from pipeline.extract import read_ways
    from pipeline.run import DISCREPANCY_REPORT_DIR, WILDERNESS_REPORT_NAME

    def wild(west, south, east, north):
        ring = [(west, south), (east, south), (east, north), (west, north)]
        area = restricted_areas.named_area(((west, south, east, north), [ring], []), "Test Wild")
        area.agency = "FS"
        return area

    areas = [wild(-77.021, 38.919, -77.009, 38.921), wild(-77.096, 38.899, -77.089, 38.901)]
    monkeypatch.setattr(restricted_areas, "wilderness_areas", lambda: areas)
    source = install_source_extract(tmp_path, build=build_long_trails_extract)
    context, report = run_pipeline(source, tmp_path, skip=NOT_SWAPPED)

    assert report.completed
    inside = {TRACK_NO_SURFACE_ID, BARE_PATH_ID}
    assert {m.way_id for m in context.wilderness_ways if m.closed} == inside
    assert [m.way_id for m in context.track_ways] == [TRACK_GRADE1_ID]
    for way_id in inside:
        assert context.no_bicycle[way_id] == restricted_areas.WILDERNESS_NO_BICYCLE
    for variant in Variant:
        for way in read_ways(context.variant_pbf(variant)):
            if way.osm_id in inside:
                assert way.tags.get("rm:no_bicycle") == "wilderness", variant.value
    rows = list(
        csv.DictReader((context.work_dir / DISCREPANCY_REPORT_DIR / WILDERNESS_REPORT_NAME).open())
    )
    assert {(int(r["way_id"]), r["area"], r["status"]) for r in rows} == {
        (way_id, "Test Wild", "closed") for way_id in inside
    }
    drawn = stored_map_class(context)
    assert drawn[TRACK_NO_SURFACE_ID] == "hidden"
    assert drawn[BARE_PATH_ID] == "barred"


DIALS_IDS = (
    WEEKEND_CLOSED_ID,
    SEPARATE_ROAD_ID,
    BESIDE_TRAIL_ID,
    CBD_SIDEWALK_ID,
    CBD_CYCLE_TRACK_ID,
    SINGLETRACK_ID,
    TOWPATH_ABOVE_ID,
    TOWPATH_BELOW_ID,
    DIVIDED_NORTH_ID,
    DIVIDED_SOUTH_ID,
    ONE_WAY_ID,
)


def test_validate_reads_singletrack_back_from_every_graph_before_the_swap(
    tmp_path, segment_schemas, states
) -> None:
    """The bicycle-closure gate (SINGLETRACK-review-r0, finding 2a), through the
    rebuild: one pedestrian locate per staged graph, the singletrack among the
    probes, and the probes left where the post-swap check reads them."""
    from pipeline.run import CLOSURE_PROBES_REPORT, DISCREPANCY_REPORT_DIR, SINGLETRACK_REPORT

    # bicycle=no: closed on every graph, so every graph is held to it (a rated trail with no
    # bicycle tag is open on the Mountain Bike graph since 2026-10-19, and not probed there).
    closed = {"highway": "path", "mtb:scale": "2", "surface": "dirt", "bicycle": "no"}
    source = install_source_extract(
        tmp_path, lambda path: build_dials_extract(path, singletrack_tags=closed)
    )
    binaries = FakeBinaries()
    context, report = run_pipeline(
        source, tmp_path, binaries=binaries, urban=DIALS_IDS, skip=NOT_SWAPPED
    )

    assert Stage.VALIDATE_TILES in report.completed
    reads = [c for c in binaries.commands("valhalla_service") if c[2] == "locate"]
    assert sorted(c[1] for c in reads) == sorted(str(p) for p in context.build_configs.values())
    for command in reads:
        request = json.loads(command[3])
        assert request["costing"] == "pedestrian"
        assert len(request["locations"]) == 1, "the fixture has one singletrack way"
    reports = context.work_dir / DISCREPANCY_REPORT_DIR
    assert (reports / SINGLETRACK_REPORT).read_text() == f"{SINGLETRACK_ID}\n"
    assert (
        (reports / CLOSURE_PROBES_REPORT)
        .read_text()
        .splitlines()[1]
        .startswith(f"{SINGLETRACK_ID},")
    )


def test_a_graph_that_reopens_singletrack_is_not_swapped_in(
    tmp_path, segment_schemas, states
) -> None:
    """What the 2026-10-03 build did: every Lua check passed and Valhalla's
    parser reopened the singletrack from its rating. The rebuild now stops at
    VALIDATE, names the way, and the swap never runs."""
    source = install_source_extract(tmp_path, build_dials_extract)
    binaries = FakeBinaries(reopened=frozenset({SINGLETRACK_ID}))

    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, tmp_path, binaries=binaries, urban=DIALS_IDS)

    assert caught.value.stage is Stage.VALIDATE_TILES
    assert f"way {SINGLETRACK_ID}" in str(caught.value.cause)
    assert not any((tmp_path / "tiles").glob("*/current")), "nothing was promoted"


def test_the_district_default_and_a_divided_road_reach_the_classifier(
    tmp_path, segment_schemas, states
) -> None:
    """OWNER-DECISIONS 108 and 109, through the rebuild: an unposted District
    way is read at 20 mph from the state layer, a two-lane one-way street on
    the single-lane row, and a carriageway of a divided road as the two-way
    road it is."""
    context, _stored = run_dials_extract(tmp_path)
    traits = _segment_traits(context.staging_schema)
    for way_id in (DIVIDED_NORTH_ID, DIVIDED_SOUTH_ID):
        stress = context.stress_by_way[way_id]
        assert stress.rule == "mixed traffic, 20 mph or below, urban multilane, two-way floor"
        assert int(stress.tier) == 3, way_id
        # Two-way for the tier (item 109), one-way for the junction model: the
        # segment row says the graph's direction (correctness re-check of
        # 2b0cf00, blocker 1: the refuge credit was lost on every carriageway).
        assert (stress.oneway, stress.graph_oneway) == (False, True), way_id
        assert traits[way_id][2] is True, way_id
    one_way = context.stress_by_way[ONE_WAY_ID]
    assert one_way.rule == "mixed traffic, 20 mph or below, urban multilane"
    assert int(one_way.tier) == 1
    # OWNER-DECISIONS 141: the secondary whose lane is mapped as the trail 5 m
    # beside it has bike infrastructure, so the arterial floor passes it by.
    beside = context.stress_by_way[SEPARATE_ROAD_ID]
    assert "arterial floor" not in beside.rule
    assert int(beside.tier) == 2


@pytest.mark.django_db(transaction=True)
def test_the_states_come_from_the_extract_not_the_jurisdiction_table(
    tmp_path, segment_schemas
) -> None:
    """Review r1, B1 (OWNER-DECISIONS 137): with the admin's jurisdiction table
    empty, as it is on live, the District's 20 mph still applies, from the
    merged extract's own admin_level=4 boundary."""
    from core.models import Jurisdiction

    assert not Jurisdiction.objects.exists()
    context, _stored = run_dials_extract(tmp_path)
    assert context.stress_by_way[ONE_WAY_ID].rule.startswith("mixed traffic, 20 mph or below")


@pytest.mark.django_db(transaction=True)
def test_a_required_state_missing_from_the_extract_stops_the_rebuild(
    tmp_path, segment_schemas, monkeypatch
) -> None:
    """The toy region has no Maryland road; required, Maryland stops it."""
    from pipeline import states

    monkeypatch.setattr(states, "REQUIRED_STATES", ("DC", "MD", "VA"))
    with pytest.raises(RebuildFailed) as caught:
        run_dials_extract(tmp_path)
    assert "no way placed in MD" in str(caught.value)
    assert caught.value.stage is Stage.CLASSIFY_STRESS
    # Terminal, not retried: the rebuild's ValidationFailed, not a bare error.
    from pipeline.run import ValidationFailed

    assert isinstance(caught.value.cause, ValidationFailed)


def test_a_curated_speed_limit_reaches_the_classifier(
    tmp_path, segment_schemas, states, monkeypatch
) -> None:
    """OWNER-DECISIONS 131, through the rebuild: a speed file's row sets the
    speed an unposted way is classified at, and a posted speed wins over it."""
    from routemaker import speed_corrections

    speeds = tmp_path / "speed"
    speeds.mkdir()
    rows = [
        {"osm_way_id": way, "maxspeed": "25 mph", "reason": "test", "evidence": "test"}
        for way in (ONE_WAY_ID, WEEKEND_CLOSED_ID)  # the second is posted 30 mph
    ]
    (speeds / "test.json").write_text(json.dumps({"version": 1, "rows": rows}))
    monkeypatch.setattr(speed_corrections, "SPEED_DIR", speeds)
    context, _stored = run_dials_extract(tmp_path)
    assert context.speed_corrected == {ONE_WAY_ID}
    one_way = context.stress_by_way[ONE_WAY_ID]
    assert one_way.rule == "mixed traffic, 25 mph, urban multilane"
    assert int(one_way.tier) == 2
    assert context.stress_by_way[WEEKEND_CLOSED_ID].rule.startswith("mixed traffic, 30 mph")


def test_a_trail_beside_a_road_that_maps_its_lane_separately_is_protected(
    tmp_path, segment_schemas, states
) -> None:
    """The cycleway 5 m from a `cycleway:right=separate` road is that road's
    protected lane, not an off-road path - in the segment table and in the
    extracts routing reads (P2: with the geometry cut off, DC's separately
    mapped protected lanes all became paths)."""
    from pipeline.extract import read_ways

    context, stored = run_dials_extract(tmp_path)
    assert stored[BESIDE_TRAIL_ID][0] == "protected"
    assert context.facility_by_way[BESIDE_TRAIL_ID] == "protected"
    tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert tags[BESIDE_TRAIL_ID].get("rm:facility") == "protected"


def test_a_sidepath_only_bridge_is_dropped_from_the_no_trail_variant(workspace, states) -> None:
    """The id set was plumbed and never populated, and the lookup read a tag no
    real way carries - so the router could hand a thousand-person field a bridge
    sidewalk with no way off it mid-span."""
    from pipeline.extract import read_ways

    source, root = workspace
    context, _ = run_pipeline(source, root, sidepath=(500,), skip=NOT_SWAPPED)

    no_trail = {w.osm_id for w in read_ways(context.variant_pbf(Variant.NO_TRAIL))}
    standard = {w.osm_id for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert 500 in standard
    assert 500 not in no_trail


def test_volume_reaches_the_classifier(workspace, states) -> None:
    """conflate() was called only from its own test, so aadt was None for every
    way and the input the plan spends pages on never reached the map."""
    source, root = workspace
    volume = [
        {
            "id": "count-1",
            "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
            "aadt": 900,
            "source": "state",
            "agency": "vdot",
            "year": 2025,
        }
    ]
    context, _ = run_pipeline(source, root, volume=volume, skip=NOT_SWAPPED)
    match = context.aadt_by_way.get(100)
    assert match is not None
    assert (match.aadt, match.source, match.agency, match.year) == (900, "state", "vdot", 2025)
    # The agency, not the precedence tier: "state" is how `conflate` ranked this
    # count against a locality's, and it is not who published it.
    assert context.stress_by_way[100].volume_source == "vdot"
    assert context.stress_by_way[100].volume_aadt == 900
    assert context.stress_by_way[100].volume_year == 2025


def test_agency_ratings_are_kept_and_the_formula_sets_the_tier(workspace, states) -> None:
    """Every agency's rating is kept for the road panel in `stress_ratings`. Since #1278 (the
    owner's re-rate, 2026-11-14) Montgomery's and MDOT SHA's levels are comparison only
    (`agency_lts.COMPARISON_ONLY`): the formula sets the tier. It was v0.7.0's order (the
    county's rating over the state's over the formula, 2026-10-13) until then."""
    source, root = workspace
    staging = settings.SEGMENT_SCHEMA_STAGING
    line = [[-77.02, 38.90], [-76.98, 38.90]]
    agency_lts = [
        {
            "id": "moco-1-0",
            "agency": "moco",
            "level": 2.5,
            "name": "Test Road",
            "coordinates": line,
        },
        {
            "id": "sha-1-0",
            "agency": "mdot-sha",
            "level": 4,
            "name": "Test Road",
            "coordinates": line,
        },
    ]
    context, _ = run_pipeline(source, root, agency_lts=agency_lts, skip=NOT_SWAPPED)
    stress = context.stress_by_way[100]
    # The formula's level (4 for this road), not Montgomery's 2.5.
    assert (int(stress.tier), stress.half) == (4, False)
    assert (int(stress.formula_tier), stress.formula_half) == (4, False)
    assert not stress.rule.startswith("agency rating")
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT stress_tier, stress_half, stress_ratings FROM {staging}.segment "
            "WHERE osm_way_id = 100"
        )
        tier, half, held = cursor.fetchone()
    held = json.loads(held) if isinstance(held, str) else held
    assert (tier, half) == (int(stress.tier), stress.half)
    assert held["used"] == FORMULA_USED
    assert [a["agency"] for a in held["agencies"]] == ["moco", "mdot-sha"]
    assert held["formula"] == tier
    # A way no agency rates keeps the formula and records nothing.
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT count(*) FROM {staging}.segment "
            "WHERE osm_way_id <> 100 AND stress_ratings IS NOT NULL"
        )
        assert cursor.fetchone()[0] == 0


def test_the_agency_and_year_of_a_count_reach_the_segment_table(workspace, states) -> None:
    """Read back out of the staging schema, which is the published artefact.

    `volume_source` held the precedence *tier* - "locality" or "state" - which
    is the vocabulary `conflate` ranks two counts with and says nothing about
    who published the winner. So every state layer wrote the same string and a
    Maryland iMAP count was indistinguishable from a VDOT one in the only table
    the derivative is built from, while `write_segments` and `StressResult` both
    claimed the derivative could tell which segments a conditionally licensed
    source had touched. `Match.year` was dropped at the same assignment and the
    table had no column for the count either.

    Two agencies at two different tiers here, and a third agency at the *same*
    tier as one of them further down, because a column that merely happened to
    differ between a locality and a state would pass a one-agency test while
    still collapsing MDOT SHA onto VDOT.
    """
    source, root = workspace
    staging = settings.SEGMENT_SCHEMA_STAGING
    volume = [
        {
            "id": "ddot-1",
            "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
            "aadt": 9100,
            "source": "locality",
            "agency": "ddot",
            "year": 2024,
        },
        {
            "id": "mdot-sha-1",
            "coordinates": [[-77.045, 38.92], [-77.035, 38.92]],
            "aadt": 3300,
            "source": "state",
            "agency": "mdot-sha",
            "year": 2019,
        },
    ]
    run_pipeline(source, root, volume=volume, skip=NOT_SWAPPED)

    with connection.cursor() as cursor:
        cursor.execute(
            f"""SELECT osm_way_id, volume_source, volume_aadt, volume_year
                FROM {staging}.segment WHERE volume_source IS NOT NULL
                ORDER BY osm_way_id"""
        )
        counted = cursor.fetchall()

    by_agency = {row[1]: row for row in counted}
    assert set(by_agency) == {"ddot", "mdot-sha"}, "the agency, not its precedence tier"
    assert by_agency["ddot"][0] == 100
    assert by_agency["ddot"][2:] == (9100, 2024)
    assert by_agency["mdot-sha"][2:] == (3300, 2019)
    # And nothing wrote a tier into the column the agency belongs in.
    assert not {"locality", "state", "osm"} & set(by_agency)


def test_two_agencies_at_one_precedence_tier_stay_distinguishable(workspace, states) -> None:
    """The half a locality-versus-state case cannot reach. VDOT and MDOT SHA
    both rank at "state" - that is what the tier is for - so a segment table
    that recorded the tier lost the distinction PLAN:31-34 is about: Maryland's
    iMAP layer is conditionally licensed and Virginia's is not, and the
    published derivative has to be able to name the segments one of them
    influenced. Same tier, different agency, different row."""
    source, root = workspace
    staging = settings.SEGMENT_SCHEMA_STAGING
    volume = [
        {
            "id": "vdot-1",
            "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
            "aadt": 9100,
            "source": "state",
            "agency": "vdot",
            "year": 2024,
        },
        {
            "id": "mdot-sha-1",
            "coordinates": [[-77.045, 38.92], [-77.035, 38.92]],
            "aadt": 3300,
            "source": "state",
            "agency": "mdot-sha",
            "year": 2019,
        },
    ]
    run_pipeline(source, root, volume=volume, skip=NOT_SWAPPED)

    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT volume_source FROM {staging}.segment WHERE volume_source IS NOT NULL"
        )
        agencies = {row[0] for row in cursor.fetchall()}

    assert agencies == {"vdot", "mdot-sha"}


@pytest.mark.parametrize(
    ("road_id", "trail_id"),
    [(100, 200), (200, 100)],
    ids=["road-first", "trail-first"],
)
def test_a_trail_alongside_a_road_cannot_take_the_roads_count(
    tmp_path, segment_schemas, states, road_id, trail_id
) -> None:
    """Through the real `conflate_volume` handler, not `conflate()`.

    A motor-vehicle AADT is not an attribute of a shared-use path. With the
    Mount Vernon Trail 15 m from the GW Parkway - well inside
    `MAX_SEPARATION_M` - a trail left in the candidate set out-ranks the
    roadway whenever the survey line is drawn nearer the path than the
    centreline, and exclusivity then denies the count to the roadway too. So
    the count reaches neither way and the arterial is classified as if it were
    uncounted.

    `conflation.conflate` grew the trail-class flag and defaults it to False,
    so the fix was inert until this handler passed it. Asserted in both input
    orders because the ordering was the tie-break the previous defect turned
    on.
    """
    source = install_source_extract(
        tmp_path, build_parallel_extract, road_id=road_id, trail_id=trail_id
    )
    context, _ = run_pipeline(
        source,
        tmp_path,
        urban=(road_id, trail_id),
        volume=[{**PARALLEL_COUNT, "agency": "vdot"}],
        skip=NOT_SWAPPED,
    )

    matched = context.aadt_by_way.get(road_id)
    assert matched is not None and matched.aadt == 24000, "the count belongs to the road"
    assert trail_id not in context.aadt_by_way, "a path carries no motor traffic"
    assert context.stress_by_way[road_id].volume_source == "vdot"


def test_a_split_residential_street_is_counted_on_both_sides_and_a_bare_square_is_said(
    tmp_path, segment_schemas, states, monkeypatch, caplog
) -> None:
    """Through the real handlers: `divided.count_sides` in `conflate_volume`, and the
    `states.uncounted_squares` warning for the main road no count reaches."""
    monkeypatch.setattr("pipeline.states.COUNT_SQUARE_MIN_WAYS", 1)
    source = install_source_extract(tmp_path, build_split_street_extract)
    line = {
        **PARALLEL_COUNT,
        "agency": "ddot",
        "coordinates": [[-77.021, 38.90005], [-77.001, 38.90005]],
    }
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        context, _ = run_pipeline(
            source, tmp_path, urban=(1, 2, 3), volume=[line], skip=NOT_SWAPPED
        )
    assert {way: m.aadt for way, m in context.aadt_by_way.items()} == {1: 24000, 2: 24000}
    assert "no traffic count on any main road in 1 map square(s) of VA, from 38.75,-77.25" in (
        caplog.text
    )


def test_a_bridge_barred_to_bicycles_is_tagged_so_on_every_variant(workspace, states) -> None:
    """`resolve_bridge_bicycle_legality` existed and nothing called it, so the
    tag `graph.lua` reads (`derived.bridge_bicycle_legal`) was emitted by no
    stage at all and the remap's bicycle=no branch was unreachable in
    production.

    On every variant, because whether OSM's `bicycle` tag bars a bridge's
    roadway outright is a legal fact rather than a request-time dial. Read back
    from the written PBF, which is the only thing the tile build ever sees.
    """
    from pipeline.extract import read_ways

    source, root = workspace
    # Way 500 is the trunk bridge; way 100 the road the fixture says is legal.
    context, _ = run_pipeline(source, root, legality={500: False, 100: True}, skip=NOT_SWAPPED)

    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        assert tags[500].get("rm:bridge_bicycle") == "no", variant.value
        assert tags[100].get("rm:bridge_bicycle") == "yes", variant.value
        assert "rm:bridge_bicycle" not in tags[300], "no opinion means no claim"


def test_the_shared_use_path_on_a_bridge_is_not_barred_by_the_roadways_row(
    tmp_path, segment_schemas, states
) -> None:
    """The crossings fixture's legality column describes the *roadway*, and
    nothing stopped it matching the path.

    A shared-use path on a bridge is mapped as a `highway=cycleway` way tagged
    `bridge=yes` and named after the structure - that is the ordinary OSM shape,
    and it is what the Woodrow Wilson path, the 14th Street path and the Key
    Bridge sidewalk all look like. `resolve_bridge_bicycle_legality` matched by
    name over any bridge-tagged way, so the path resolved False, `inject_tags`
    emitted `rm:bridge_bicycle=no` on it on every variant, and
    `routemaker_remap` turns that into `bicycle=no`: the only bicycle crossing
    of the Potomac at that point, deleted from all three graphs by a column that
    says nothing about it.

    Driven through the real pipeline and read back from the written PBF, which
    is the only thing the tile build ever sees.
    """
    from pipeline.extract import read_ways

    source = install_source_extract(
        tmp_path,
        build_named_bridge_extract,
        roadway_id=700,
        sidepath_id=701,
        name="Woodrow Wilson Memorial Bridge",
    )
    row = {
        "name": "Woodrow Wilson Bridge path",
        "osm_way_id": 0,
        "osm_names": ["Woodrow Wilson Memorial Bridge"],
        "roadway_bicycle_legal": False,
        "sidepath_only": True,
    }
    context, _ = run_pipeline(source, tmp_path, urban=(700, 701), crossings=[row], skip=NOT_SWAPPED)

    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if variant is Variant.NO_TRAIL:
            # Both ways are gone from this one, by the two separate rules that
            # each exist for it: the path because it is trail class, the roadway
            # because the row is `sidepath_only` and a mass ride cannot use it.
            assert 701 not in tags and 700 not in tags
            continue
        assert "rm:bridge_bicycle" not in tags[701], (
            f"the path was barred on the {variant.value} variant by the roadway's row"
        )
        # The roadway's own row still bites.
        assert tags[700].get("rm:bridge_bicycle") == "no", variant.value


@pytest.mark.parametrize(
    ("label", "osm_name", "roadway_tags"),
    [
        # Key Bridge: a trunk roadway OSM tags `bicycle=no`, which the fixture's
        # legality row overrides.
        (
            "Key Bridge",
            "Francis Scott Key Bridge",
            {"highway": "trunk", "bicycle": "no", "foot": "no"},
        ),
        # Arlington Memorial Bridge: a primary roadway with no bicycle tag at
        # all. Nothing of OSM's own bars it, so only the bar `inject` writes
        # keeps ordinary riders off - the shape on which a pipeline that never
        # passed the mass-ride-only ids to `inject` would still pass the Key
        # case above, OSM's own `bicycle=no` standing in for the missing bar.
        ("Arlington Memorial Bridge", "Arlington Memorial Bridge", {"highway": "primary"}),
        # And one OSM edit away from either: a painted lane, which upstream's
        # transform grants bicycle access from over a plain `bicycle=no`. Only
        # the written extract shows whether the bar's answer to it survived.
        (
            "Arlington Memorial Bridge",
            "Arlington Memorial Bridge",
            {"highway": "primary", "cycleway:both": "lane", "vehicle:forward": "yes"},
        ),
    ],
    ids=["key-bridge-shape", "memorial-bridge-shape", "memorial-with-a-painted-lane"],
)
def test_a_mass_ride_only_roadway_is_barred_everywhere_but_no_trail(
    tmp_path, segment_schemas, states, label, osm_name, roadway_tags
) -> None:
    """Owner, 2026-09-26, on Key Bridge and Memorial Bridge: "I wouldn't route
    someone onto that outside of a mass ride." and "Same with memorial bridge.",
    then "No, allow them" for a trails-off Group Ride and, on 2026-09-26,
    "Every type, roadways ok" for every other trails-off ride, all of which read
    the same no-trail tiles. So no trails-on ride's variant carries the roadway. Driven
    through the real pipeline, on each bridge's own roadway shape beside a
    bike-designated path named after the same structure, and read back from the
    written PBFs.

    The legality tag is what makes this more than an `inject` change: the
    transform writes `bicycle=yes` wherever `rm:bridge_bicycle=yes` arrives, so
    emitted on the standard and e-bike extracts it would grant straight back
    the roadway those variants bar.
    """
    from pipeline.extract import read_ways

    source = install_source_extract(
        tmp_path,
        build_named_bridge_extract,
        roadway_id=710,
        sidepath_id=711,
        name=osm_name,
        roadway_tags=roadway_tags,
    )
    row = {
        "name": label,
        "osm_way_id": 0,
        "osm_names": [osm_name],
        "roadway_bicycle_legal": True,
        "sidepath_only": False,
        "roadway_mass_ride_only": True,
    }
    context, _ = run_pipeline(source, tmp_path, urban=(710, 711), crossings=[row], skip=NOT_SWAPPED)
    assert context.reference.mass_ride_only_bridge_ids == frozenset({710})

    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if variant is Variant.NO_TRAIL:
            # The roadway stays, with the legality the transform turns into
            # `bicycle=yes`; the sidewalk goes, as every trail-class way does.
            assert tags[710].get("rm:bridge_bicycle") == "yes"
            assert 711 not in tags
            continue
        assert tags[710].get("bicycle") == "no", variant.value
        for key in ("cycleway:both", "vehicle:forward"):
            if key in roadway_tags:
                assert tags[710][key] == "no", f"{variant.value}: {key} reopens the roadway"
        assert "rm:bridge_bicycle" not in tags[710], (
            f"the {variant.value} extract would have its bar granted back by the transform"
        )
        # The sidewalk is how an ordinary rider crosses, and nothing touched it.
        assert tags[711].get("bicycle") != "no", variant.value
        assert "rm:bridge_bicycle" not in tags[711], variant.value


def test_a_way_clipping_an_authority_by_a_sliver_is_not_tagged_with_it(workspace, states) -> None:
    """assign_way returns every authority a way touches with the share inside
    each and says the caller decides. The caller did not decide: a road that
    clipped a park boundary by a metre was tagged with the park agency, and the
    permit list for a ride that never entered the park named it.

    The trail (way 200) runs from -77.04 to -77.03. One park covers its western
    2 percent, another its eastern 40 percent."""
    from core.models import Jurisdiction

    Jurisdiction.objects.create(
        layer="manager", name="Sliver Park", state="DC", geometry=box(-77.05, -77.0398)
    )
    Jurisdiction.objects.create(
        layer="manager", name="Big Park", state="DC", geometry=box(-77.034, -77.02)
    )
    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    tagged = set(context.ways_by_id[200].tags["_jurisdictions"].split(","))
    assert "Big Park" in tagged
    assert "Sliver Park" not in tagged
    assert "MPD" in tagged, "the dominant authority on every layer is always kept"


# --- Validation, and what a failed rebuild leaves behind ------------------------------


def test_a_silent_lua_fallback_fails_the_build(workspace, states) -> None:
    """Valhalla logs nothing when it cannot load the configured script and uses
    its built-in transform instead, dropping every derived tag."""
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(log="tiles built, 0 errors"))
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert "built-in transform" in str(caught.value.cause)


def test_the_wrong_lua_script_fails_the_build(workspace, states) -> None:
    source, root = workspace
    with pytest.raises(RebuildFailed):
        run_pipeline(
            source,
            root,
            binaries=FakeBinaries(log="Using LUA script: /usr/share/valhalla/graph.lua"),
        )


class PerVariantLog(FakeBinaries):
    """A fake whose tile build logs the Lua line for one variant only.

    Which is the shape the joined-log check could not see: `.search` over the
    three variants' logs concatenated is satisfied by the first match, so two
    variants could have fallen back to Valhalla's compiled-in transform - and
    dropped every derived tag - with validation still passing.
    """

    def __init__(self, logged_for: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.logged_for = logged_for

    def __call__(self, command):
        from pipeline.tiles import CommandOutput

        command = list(command)
        output = super().__call__(command)
        if Path(command[0]).name == "valhalla_build_tiles":
            # Answered per call, not through `self.log`: graphs may build at once
            # (REBUILD_GRAPH_PARALLELISM), and a shared attribute would race.
            config = json.loads(Path(command[2]).read_text())
            variant = Path(config["mjolnir"]["tile_dir"]).parents[1].name
            log = LUA_LOADED_LOG if variant == self.logged_for else "tiles built, 0 errors"
            return CommandOutput(log, output.stderr)
        return output


def test_a_variant_that_fell_back_is_caught_even_when_another_logged_the_script(
    workspace, states
) -> None:
    """Every variant is checked against its own build log."""
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=PerVariantLog(logged_for="standard"), build_id="one")
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert "built-in transform" in str(caught.value.cause)
    # And the message says which variant, since two of the three are fine.
    assert "no-trail" in str(caught.value.cause) or "ebike" in str(caught.value.cause)

    # The same fake with every variant logging the line passes, so the failure
    # above is the per-variant check and not the fake.
    run_pipeline(source, root, binaries=FakeBinaries(), skip=NOT_SWAPPED, build_id="all")


class AbortsOnce(FakeBinaries):
    """A fake whose tile build for one variant dies once with SIGABRT.

    What Valhalla 3.5.1's thread-exit race did (valhalla/valhalla#5005), fixed
    in 3.6.0; the pinned 3.9.1 has the fix, so an abort is no longer retried
    (FOLLOWUP-VALHALLA-36-LEFTOVERS, item 4).
    """

    def __init__(self, variant: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.variant = variant
        self.aborted = False

    def __call__(self, command):
        import signal

        from pipeline.run import CommandFailed
        from pipeline.tiles import CommandOutput

        command = list(command)
        if Path(command[0]).name == "valhalla_build_tiles" and not self.aborted:
            config = json.loads(Path(command[2]).read_text())
            if Path(config["mjolnir"]["tile_dir"]).parents[1].name == self.variant:
                self.aborted = True
                self.calls.append(command)
                raise CommandFailed(
                    command,
                    -signal.SIGABRT,
                    CommandOutput("", "double free or corruption (fasttop)\n"),
                )
        return super().__call__(command)


def test_a_graph_whose_tile_build_aborts_fails_the_rebuild_at_once(workspace, states) -> None:
    """The abort retry is retired (FOLLOWUP-VALHALLA-36-LEFTOVERS, item 4): the
    crashed graph's valhalla_build_tiles runs once, the stage fails, and the
    message carries no retry. Every build used the build thread count."""
    source, root = workspace
    binaries = AbortsOnce("offroad")
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=binaries, build_id="aborted")
    assert caught.value.stage is Stage.BUILD_TILES
    assert "valhalla_build_tiles exited -6: " in str(caught.value.cause)
    assert "retry" not in str(caught.value.cause)
    builds = [c for c in binaries.calls if Path(c[0]).name == "valhalla_build_tiles"]
    assert len([c for c in builds if "/offroad/" in c[2]]) == 1, "not run again"
    for command in builds:
        mjolnir = json.loads(Path(command[2]).read_text())["mjolnir"]
        assert mjolnir["concurrency"] == settings.REBUILD_TILE_CONCURRENCY


class PerVariantGrade(FakeBinaries):
    """A fake whose tiles report a real grade for every variant but one.

    The shape a "did elevation reach the tiles" check that took the *largest*
    grade across the variants could not see. Each variant is built by its own
    `valhalla_build_tiles` run against its own config, and the elevation
    directory is read per build, so one variant built without it is one graph
    where `use_hills` is inert, Mass Ride's grade cap has no max_grade to read
    and the Recovery and Mountain Goat invariants tie at zero - while the other
    two report 5.5 percent on the same edge and the answer looks fine.
    """

    def __init__(self, zero_for: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.zero_for = zero_for
        self.built_grade = self.grade

    def __call__(self, command):
        command = list(command)
        if Path(command[0]).name == "valhalla_service":
            config = json.loads(Path(command[1]).read_text())
            variant = Path(config["mjolnir"]["tile_dir"]).parents[1].name
            self.grade = 0.0 if variant == self.zero_for else self.built_grade
        return super().__call__(command)


def test_a_variant_built_without_elevation_is_caught_even_when_the_others_have_it(
    workspace, states
) -> None:
    """Every variant's build has to have baked elevation, so the check is the
    smallest grade any of them reports on the known steep edge rather than the
    largest. With the largest, two variants could have been built with no
    elevation directory at all and validation would still have passed on the
    third one's answer."""
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=PerVariantGrade(zero_for="ebike"), build_id="flat")
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert "elevation directory" in str(caught.value.cause)

    # The same fake with every variant reporting a grade passes, so the failure
    # above is the per-variant check and not the fake.
    run_pipeline(source, root, binaries=FakeBinaries(), skip=NOT_SWAPPED, build_id="hilly")


def test_a_transform_rule_violation_in_the_parse_log_fails_the_build(workspace, states) -> None:
    """`lua/routemaker_remap.lua` and `lua/graph.lua` both say this stage greps
    the parse log for ROUTEMAKER-VIOLATION, and until now nothing did.

    The transform cannot refuse an element - lua_pcall failure returns an empty
    tag map, which deletes it - so a violated rule is a change dropped, a line
    on stderr, and a build that reports success. A graph built around a rule
    this project states it does not break was promoted with nobody told.
    """
    source, root = workspace
    violation = (
        "ROUTEMAKER-VIOLATION: the remap attempted to write 'highway', which is never permitted\n"
    )
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(violations=violation), build_id="bad")
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert "ROUTEMAKER-VIOLATION" in str(caught.value.cause)
    assert "never permitted" in str(caught.value.cause), "the offending line is quoted"

    # Without the line the same rebuild passes, so the check is the violation
    # and not the stage.
    run_pipeline(source, root, binaries=FakeBinaries(), skip=NOT_SWAPPED, build_id="clean")


def test_the_violation_prefix_is_searched_on_the_streams_the_lua_writes_to(
    workspace, states
) -> None:
    """The remap writes its violations with `io.stderr:write`, while Valhalla's
    own lines go to stdout under the top-level `logging.type: std_out`. The build log
    has to be both streams or the check reads a log the violation is not in."""
    from pipeline.run import VIOLATION_LOG_PREFIX, assert_no_rule_violations
    from pipeline.tiles import CommandOutput

    assert VIOLATION_LOG_PREFIX == "ROUTEMAKER-VIOLATION"
    output = CommandOutput("Using LUA script: /conf/lua/graph.lua", f"{VIOLATION_LOG_PREFIX}: x")
    with pytest.raises(Exception, match=VIOLATION_LOG_PREFIX):
        assert_no_rule_violations(output.log, "standard")


def test_the_violation_report_says_and_more_only_when_there_is_more() -> None:
    """The boundary of the quote, which is the count that actually happens.

    A systematic violation writes one line per element and there is no sense
    putting a million in an exception, so five are quoted and the rest are
    counted. At exactly five there is no rest: `< REPORTED_VIOLATIONS` instead
    of `<=` appends "(and 0 more)" to a message that has already quoted every
    line there was, which sends an operator looking through a build log for
    lines that are all in front of them.
    """
    from pipeline.run import REPORTED_VIOLATIONS, VIOLATION_LOG_PREFIX, assert_no_rule_violations

    assert REPORTED_VIOLATIONS == 5

    def message_for(count: int) -> str:
        log = "\n".join(f"{VIOLATION_LOG_PREFIX}: way {n} wrote highway" for n in range(count))
        with pytest.raises(Exception) as caught:
            assert_no_rule_violations(log, "standard")
        return str(caught.value)

    exactly = message_for(REPORTED_VIOLATIONS)
    assert "more)" not in exactly, "every line is quoted, so there is nothing more to count"
    assert f"logged {REPORTED_VIOLATIONS} {VIOLATION_LOG_PREFIX} line(s)" in exactly
    assert "way 4 wrote highway" in exactly, "the fifth line is one of the quoted ones"

    assert "(and 1 more)" in message_for(REPORTED_VIOLATIONS + 1)
    assert "more)" not in message_for(REPORTED_VIOLATIONS - 1)


def test_a_build_that_leaves_no_admin_database_fails_the_build(workspace, states) -> None:
    """PLAN:13 commits to valhalla_build_admins and valhalla_build_timezones and
    nothing ran either. Both paths are retargeted into the dated build directory
    with every other tile path, and Valhalla warns and carries on without them
    (src/mjolnir/graphbuilder.cc:431-444 at 3.5.1, 479-500 at 3.6.3), so the graph silently has no
    timezone and `date_time.type: 3` evaluates nothing."""
    source, root = workspace
    # Distinct build ids: the dated directory is named to the second, so two
    # rebuilds in the same second would share one and the second would find the
    # first's databases already sitting there.
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(admin="missing"), build_id="no-admin")
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert "mjolnir.admin" in str(caught.value.cause)

    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(timezone="missing"), build_id="no-tz")
    assert "mjolnir.timezone" in str(caught.value.cause)


@pytest.mark.parametrize(
    ("kwargs", "named"),
    [
        ({"admin": "empty-file"}, "mjolnir.admin"),
        ({"timezone": "empty-file"}, "mjolnir.timezone"),
        ({"admin": "no-rows"}, "mjolnir.admin"),
        ({"timezone": "no-rows"}, "mjolnir.timezone"),
    ],
    ids=["admin-zero-bytes", "timezone-zero-bytes", "admin-no-admins", "timezone-no-tz-world"],
)
def test_a_database_that_is_there_but_holds_nothing_fails_the_build(
    workspace, states, kwargs, named
) -> None:
    """A file at the configured path is a weak claim, and both of these shapes
    read back as a graph with no admin or timezone information.

    Zero bytes is what `valhalla_build_timezones` leaves when the shell script
    the pipeline redirects dies partway: `>` has already created the file. An
    empty table is what an admin build over an extract carrying no boundary
    relations leaves - which is the direction building admins from the *clipped*
    extract tends in - a perfectly valid SQLite database with nothing in
    `admins`. So the check queries each database rather than weighing it.
    """
    source, root = workspace
    build_id = "-".join(f"{k}-{v}" for k, v in kwargs.items())
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(**kwargs), build_id=build_id)
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert named in str(caught.value.cause)


def test_every_variant_gets_an_admin_and_a_timezone_database_where_its_config_says(
    workspace, states
) -> None:
    """And the timezone database is fetched once and copied, because it is a
    function of the world rather than of the extract."""
    source, root = workspace
    binaries = FakeBinaries()
    context, _ = run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)

    for variant, config_path in context.build_configs.items():
        config = json.loads(Path(config_path).read_text())
        for key in ("admin", "timezone"):
            path = Path(config["mjolnir"][key])
            assert path.is_file() and path.stat().st_size, f"{variant.value}: {key}"
            assert context.build_id in path.parts, (
                "written into the dated build, not the served one"
            )

    admins = binaries.commands("valhalla_build_admins")
    assert len(admins) == 1, (
        "the merged extract is parsed once per rebuild, not once per variant: the command's "
        "only inputs are the config and the merged PBF, so three runs wrote three identical "
        "databases"
    )
    # The merged extract, not the clipped one. PLAN:13 builds admin data from
    # the merged file before clipping, because the clip cuts boundary relations
    # at the coverage edge and an admin polygon with a false edge in it is a
    # country-crossing cost charged where no boundary is.
    merged = source.with_name("merged.osm.pbf")
    assert {c[-1] for c in admins} == {str(merged)}, "built from the merged extract"
    assert str(source) not in {c[-1] for c in admins}, "and not from the clipped one"

    downloads = [c for c in binaries.calls if c[0] == "sh"]
    copies = [c for c in binaries.calls if c[0] == "cp"]
    assert len(downloads) == 1, "a hundred megabytes, fetched once"
    # Every variant after the first copies the timezone database and the admin
    # one, each from the first variant's build directory into its own - which
    # is what the per-variant file assertions above have already read back.
    assert len(copies) == 2 * (len(Variant) - 1)

    def named(variant, key):
        return json.loads(Path(context.build_configs[variant]).read_text())["mjolnir"][key]

    first, *rest = list(context.build_configs)
    assert sorted(c[1:] for c in copies) == sorted(
        [named(first, key), named(variant, key)]
        for variant in rest
        for key in ("admin", "timezone")
    ), "each of the other two variants copies the first variant's two databases into its own"
    assert admins[0][2] == str(context.build_configs[first]), "and the first is the one that built"


def test_a_lit_value_upstream_reads_as_lit_survives_the_whole_pipeline(workspace, states) -> None:
    """`lit=24/7` is a lit street. The derivation was `tags["lit"] == "yes"`,
    which called it - and `automatic`, `dusk-dawn` and `sunset-sunrise` - unlit,
    and then wrote `lit=no` over the way's own tag, so the graph disagreed with
    OSM in the one direction the "Prefer lit streets" preference reads.

    Checked where it takes effect, on both sides: the tag through the real
    transform under LuaJIT, which is the interpreter valhalla_build_tiles links
    against, and the segment column the preference reads.
    """
    from test_lua_remap import _lua_driver

    from pipeline.extract import read_ways

    source, root = workspace
    staging = settings.SEGMENT_SCHEMA_STAGING
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert tags[100]["lit"] == "24/7", "the source tag is left alone"
    assert tags[100]["rm:lit"] == "yes"
    assert tags[200]["rm:lit"] == "no", "and `disused` is not lit"

    # Through lua/graph.lua and Valhalla's own transform, from the tags the
    # build would actually read out of this extract.
    entries = ", ".join(f"[{json.dumps(k)}] = {json.dumps(v)}" for k, v in tags[100].items())
    result = _lua_driver(
        'dofile("lua/graph.lua")\n'
        f"local kv = {{{entries}}}\n"
        f"local _, out = ways_proc(kv, {len(tags[100])})\n"
        'io.stdout:write(tostring(out.lit), "\\n")\n'
    )
    assert result.returncode == 0, result.stderr
    # Upstream's own `lit` table maps the value it is handed onto "true"/"false"
    # (lua/vendor/graph_upstream.lua:414-423, applied at :1480), and
    # src/mjolnir/pbfgraphparser.cc:1909 reads the result.
    assert result.stdout.strip() == "true"

    with connection.cursor() as cursor:
        cursor.execute(f"SELECT osm_way_id, lit FROM {staging}.segment ORDER BY osm_way_id")
        lit = dict(cursor.fetchall())
    assert lit[100] is True, "the column the preference reads"
    assert lit[200] is False
    assert lit[300] is None, "an untagged way asserts nothing either way"


def test_a_tile_build_without_elevation_fails_the_build(workspace, states) -> None:
    """Caching the HGT data is not the same as using it: with no elevation
    directory every hills dial is inert and the grade cap has nothing to read."""
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(grade=0.0))
    assert "elevation directory" in str(caught.value.cause)


def test_a_transform_that_loads_but_does_nothing_fails_the_build(workspace, states) -> None:
    """The log line proves a script was loaded; it does not prove the script did
    anything. Only reading a known edge back proves the derived tags survived:
    a plain street reporting no cycle lane is the transform having done
    nothing, whatever the log said."""
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(cycle_lane="none"))
    assert "produced nothing usable" in str(caught.value.cause)


def test_validation_reads_every_variant_back_through_its_own_build_config(
    workspace, states
) -> None:
    """The samplers are not injected in production; they ask valhalla_service,
    in one-shot mode, against the build config of the dated directory each
    variant was just built into. If they read anything else - the serving
    config, a shared directory - they would be validating last week's graph."""
    source, root = workspace
    binaries = FakeBinaries()
    context, _ = run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)

    reads = binaries.commands("valhalla_service")
    read_configs = {Path(c[1]) for c in reads}
    assert read_configs == set(context.build_configs.values())
    assert len(read_configs) == len(Variant), "every variant's build must be read back"
    for config_path in read_configs:
        assert context.build_id in config_path.parts, "the read targets the dated build"

    builds = binaries.commands("valhalla_build_tiles")
    assert {Path(c[2]) for c in builds} == read_configs, "read what was built"
    for c in builds:
        config = json.loads(Path(c[2]).read_text())
        assert config["mjolnir"]["graph_lua_name"] == "/conf/lua/graph.lua"
        assert config["additional_data"]["elevation"] == "/data/elevation"


def test_validation_failure_leaves_live_untouched(workspace, states) -> None:
    """Everything before the swap writes only to staging and the dated tile
    directory, so a failed rebuild must leave the served schema - segments and
    crossings both - the served tiles and the settings table exactly as they
    were. The crossings assertion is the one that would have caught the live
    table being rewritten at stage seven."""
    from core.models import ValhallaUpstream

    live = settings.SEGMENT_SCHEMA_LIVE
    source, root = workspace
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {live}.segment "
            "(osm_way_id, ordinal, geometry, stress_tier, stress_rule) VALUES "
            "(999, 0, ST_GeomFromText('LINESTRING(-77 38.9,-77.01 38.91)',4326), 2, 'old')"
        )
        cursor.execute(
            f"INSERT INTO {live}.border_crossing "
            "(node_id, location, osm_way_id, state_a, state_b) VALUES "
            "(4242, ST_SetSRID(ST_MakePoint(-77, 38.9), 4326), 999, 'DC', 'MD')"
        )
    ValhallaUpstream.objects.create(variant="standard", url="http://old:8002", build_id="old")
    current = root / "tiles" / "standard" / "current"
    current.parent.mkdir(parents=True)
    os.symlink("old", current)

    with pytest.raises(RebuildFailed):
        run_pipeline(source, root, binaries=FakeBinaries(grade=0.0))

    with connection.cursor() as cursor:
        cursor.execute(f"SELECT osm_way_id FROM {live}.segment")
        assert cursor.fetchall() == [(999,)]
        cursor.execute(f"SELECT node_id, osm_way_id FROM {live}.border_crossing")
        assert cursor.fetchall() == [(4242, 999)], "the served graph's crossings must survive"
    assert os.readlink(current) == "old", "the served tiles must survive"
    assert ValhallaUpstream.objects.get(variant="standard").build_id == "old"


def test_the_disk_gate_refuses_before_anything_is_written(workspace, states) -> None:
    """A rebuild that cannot fit a second full tile set refuses to start rather
    than filling the volume partway through. Nothing is reset or written first:
    last week's staging rows are still there afterwards."""
    from rebuild_fixtures import GIB

    from pipeline.tiles import DiskGateRefused

    staging = settings.SEGMENT_SCHEMA_STAGING
    source, root = workspace
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {staging}.segment "
            "(osm_way_id, ordinal, geometry, stress_tier, stress_rule) VALUES "
            "(777, 0, ST_GeomFromText('LINESTRING(-77 38.9,-77.01 38.91)',4326), 2, 'old')"
        )

    def nearly_full(path):
        import shutil

        return shutil._ntuple_diskusage(total=200 * GIB, used=170 * GIB, free=30 * GIB)

    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, disk_usage=nearly_full)
    assert caught.value.stage is Stage.FETCH_EXTRACT
    assert isinstance(caught.value.cause, DiskGateRefused)
    assert "80%" in str(caught.value.cause)
    assert count(staging) == 1, "the gate runs before the staging schema is reset"


def test_the_disk_gate_refuses_on_free_space_a_huge_volume_makes_look_small(tmp_path) -> None:
    """Two clauses, and the percentage one alone is not a gate.

    A volume big enough makes any absolute shortfall disappear into the
    fraction: 2 GiB free on a 10 TiB filesystem is a build that cannot write
    its tiles, and `(used + required) / total` reads 1 percent. The free-space
    clause is what refuses it, and the fraction is what refuses the volume that
    has room today and would be at 90 percent tomorrow.
    """
    import shutil

    from rebuild_fixtures import GIB

    from pipeline.tiles import DiskGateRefused, check_disk_gate

    def huge_and_nearly_empty(path):
        return shutil._ntuple_diskusage(total=10_000 * GIB, used=100 * GIB, free=2 * GIB)

    with pytest.raises(DiskGateRefused) as refused:
        check_disk_gate(
            tmp_path / "tiles",
            source_bytes=0,
            minimum_free=8 * GIB,
            fraction=0.80,
            disk_usage=huge_and_nearly_empty,
        )
    assert "2.0 GiB free" in str(refused.value)
    assert "1%" in str(refused.value), "the fraction is nowhere near the gate"

    # And the same volume with the room it says it needs is allowed through.
    gate = check_disk_gate(
        tmp_path / "tiles",
        source_bytes=0,
        minimum_free=1 * GIB,
        fraction=0.80,
        disk_usage=huge_and_nearly_empty,
    )
    assert gate.required == 1 * GIB


def test_elevation_tiles_land_where_the_configs_say_the_build_reads(workspace, states) -> None:
    """The stage writes HGT tiles into the elevation directory, in the reader's
    band layout, for every one-degree cell the coverage box touches. And that
    directory is the one the generated configs name, through the rebuild
    container's mount: settings derive it from DATA_ROOT, the container mounts
    DATA_ROOT at /data, and the config says /data/elevation."""
    import yaml

    from pipeline.elevation import tiles_covering

    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)

    expected = {root / "elevation" / t.path() for t in tiles_covering(*context.coverage_bbox)}
    assert expected, "the coverage box must touch at least one tile"
    assert set(context.elevation_tiles) == expected
    for tile in expected:
        # The one grid skadi reads (sample.cc:27), not merely a plausible one:
        # a 1201-square tile passes this module's own writer and is then dropped
        # by the reader with a warning, which is a cell with no elevation.
        assert tile.stat().st_size == 3601 * 3601 * 2, "a valid HGT grid, not a short file"
    assert (root / "elevation" / "N38" / "N38W078.hgt") in expected, "the District's own cell"

    configured = json.loads((REPO / "valhalla" / "valhalla-standard.json").read_text())
    container_path = configured["additional_data"]["elevation"]
    compose = yaml.safe_load((REPO / "compose.yaml").read_text())
    mounts = dict(m.split(":")[1::-1] for m in compose["services"]["rebuild"]["volumes"])
    assert container_path.startswith("/data/")
    # The rebuild binds the five directories it writes rather than the whole
    # volume, so the mount that covers this path is the elevation one. Found by
    # longest prefix, which is how the container resolves it too.
    covering = max(
        (c for c in mounts if container_path == c or container_path.startswith(c + "/")),
        key=len,
        default=None,
    )
    assert covering, f"no mount in the rebuild container covers {container_path}: {mounts}"
    on_host = Path(mounts[covering] + container_path[len(covering) :])
    assert on_host == Path("${DATA_ROOT}") / settings.ELEVATION_DIR.relative_to(settings.DATA_ROOT)


# --- The swap and what follows it --------------------------------------------------


def test_the_full_rebuild_swaps_and_reconciles(workspace, states) -> None:
    """The production call shape, every stage: build, validate, promote the
    tiles, repoint the settings table, rename the schema, report drift."""
    from core.models import BorderCrossing, DriftReport, Segment, ValhallaUpstream

    live = settings.SEGMENT_SCHEMA_LIVE
    source, root = workspace
    context, report = run_pipeline(source, root, build_id="20260917T080000Z")

    assert report.succeeded
    assert report.completed == list(Stage)

    # The schema, through the ORM: the unmanaged models resolve through the
    # search path to what was just promoted.
    assert count(live) == 5 and Segment.objects.count() == 5
    assert count(live, "border_crossing") == 1 and BorderCrossing.objects.count() == 1
    assert count(settings.SEGMENT_SCHEMA_RETIRED) == 0, "the empty first live was retired"

    # The tiles: each variant's `current` points at this build's dated directory,
    # and that directory holds the extract the serving config names.
    for variant in Variant:
        current = root / "tiles" / variant.value / "current"
        assert os.readlink(current) == "20260917T080000Z"
        assert (current / "tiles.tar").is_file()
        assert not (root / "tiles" / variant.value / "previous").exists(), "nothing to retire"

    # The settings table the API watches: one row per variant, at the compose
    # service's URL, naming the build now served.
    rows = {row.variant: row for row in ValhallaUpstream.objects.all()}
    assert set(rows) == {variant.value for variant in Variant}
    for variant, row in rows.items():
        assert row.build_id == "20260917T080000Z"
        assert row.url == settings.VALHALLA_UPSTREAMS[variant]
        assert row.previous_build_id == ""

    # The drift report, against the retired schema.
    drift = DriftReport.objects.get()
    assert drift.build_id == "20260917T080000Z"
    assert (drift.segments_before, drift.segments_after) == (0, 5)
    assert (drift.segments_lost, drift.segments_added, drift.segments_regraded) == (0, 5, 0)
    assert drift.unresolved_anchors is None, "anchors are phase 2; zero would be a claim"


def test_the_second_rebuild_retires_the_first_and_reports_what_changed(workspace, states) -> None:
    """Next week's map has lost the farm track and re-signed the road. The
    drift report says so, the retired schema is last week's, `previous` is
    last week's tiles, and the settings row remembers the build it replaced."""
    from core.models import DriftReport, ValhallaUpstream

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")
    build_toy_extract(source, changed=True)
    context, report = run_pipeline(source, root, build_id="20260917T080000Z")

    assert report.succeeded
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4
    assert count(settings.SEGMENT_SCHEMA_RETIRED) == 5

    drift = DriftReport.objects.get(build_id="20260917T080000Z")
    assert (drift.segments_before, drift.segments_after) == (5, 4)
    assert drift.segments_lost == 1, "the farm track"
    assert drift.segments_added == 0
    assert drift.segments_regraded == 1, "the road, 35 mph secondary to 20 mph residential"
    assert (drift.crossings_before, drift.crossings_after) == (1, 1)

    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260917T080000Z"
        assert os.readlink(variant_dir / "previous") == "20260910T080000Z"
        assert (variant_dir / "20260910T080000Z" / "tiles.tar").is_file(), "kept for rollback"
    row = ValhallaUpstream.objects.get(variant="standard")
    assert (row.build_id, row.previous_build_id) == ("20260917T080000Z", "20260910T080000Z")


def test_a_swap_that_fails_after_promoting_undoes_the_promotion(
    workspace, states, monkeypatch
) -> None:
    """The order is tiles, settings table, schema. If the rename fails, the
    first two are undone before the error leaves, because a deployment whose
    settings table names a build its schema does not describe is the one state
    the swap must never leave behind."""
    from core.models import ValhallaUpstream
    from pipeline import promotion
    from pipeline.swap import SwapLockTimeout

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")

    def rename_refused(*args, **kwargs):
        raise SwapLockTimeout("could not take the swap lock in 5 attempts")

    monkeypatch.setattr(promotion, "swap_schemas", rename_refused)
    build_toy_extract(source, changed=True)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260917T080000Z")
    assert caught.value.stage is Stage.SWAP

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5, "last week's graph is still served"
    for variant in Variant:
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260910T080000Z"
    row = ValhallaUpstream.objects.get(variant="standard")
    assert row.build_id == "20260910T080000Z"


def test_rollback_puts_the_previous_build_back_everywhere(workspace, states) -> None:
    """The operator's undo: schema, tiles and settings table, together."""
    from core.models import ValhallaUpstream
    from pipeline.promotion import rollback

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")
    build_toy_extract(source, changed=True)
    run_pipeline(source, root, build_id="20260917T080000Z")
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4

    rollback(root / "tiles")

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5
    for variant in Variant:
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260910T080000Z"
    assert ValhallaUpstream.objects.get(variant="ebike").build_id == "20260910T080000Z"


def _as_three_variants(root) -> None:
    """The deployment before PUBLIC-DIALS: no weekend graph, no weekend row."""
    import shutil

    from core.models import ValhallaUpstream

    shutil.rmtree(root / "tiles" / "weekend")
    ValhallaUpstream.objects.filter(variant="weekend").delete()


def test_rollback_after_the_first_four_variant_rebuild_withdraws_the_weekend_graph(
    workspace, states
) -> None:
    """The upgrade from three variants to four (OPS review, 2026-09-28): the
    weekend graph's first build has nothing to go back to, and refusing the
    whole rollback for it left the rebuild that changed everyone's routing
    with no undo. The other three go back; weekend is withdrawn - no tiles
    served, no row - which is the deployment before that rebuild."""
    from core.models import ValhallaUpstream
    from pipeline.promotion import rollback, rollback_target

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")
    _as_three_variants(root)
    build_toy_extract(source, changed=True)
    run_pipeline(source, root, build_id="20260917T080000Z")
    weekend = root / "tiles" / "weekend"
    assert os.readlink(weekend / "current") == "20260917T080000Z"
    assert not (weekend / "previous").is_symlink()

    target = rollback_target(root / "tiles")
    assert target[Variant.WEEKEND] is None
    assert target[Variant.STANDARD] == "20260910T080000Z"

    rollback(root / "tiles")

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5
    for variant in Variant:
        if variant is Variant.WEEKEND:
            continue
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260910T080000Z"
    assert not (weekend / "current").is_symlink(), "the weekend graph is withdrawn"
    assert (weekend / "20260917T080000Z").is_dir(), "its build is kept for retention"
    assert not ValhallaUpstream.objects.filter(variant="weekend").exists()
    assert ValhallaUpstream.objects.get(variant="standard").build_id == "20260910T080000Z"


def test_a_variant_without_a_previous_build_is_not_withdrawn_on_its_own(workspace, states) -> None:
    """Only a variant promoted with the build the others serve counts as on its
    first build; one whose row names another build is a broken deployment,
    and the rollback is refused as before."""
    from core.models import ValhallaUpstream
    from pipeline.promotion import RollbackUnavailable, rollback_target

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")
    _as_three_variants(root)
    build_toy_extract(source, changed=True)
    run_pipeline(source, root, build_id="20260917T080000Z")
    ValhallaUpstream.objects.filter(variant="weekend").update(build_id="20260903T080000Z")
    with pytest.raises(RollbackUnavailable, match="weekend"):
        rollback_target(root / "tiles")


def refusing_swap(*args, **kwargs):
    """`swap_schemas`, as it behaves when the rename cannot be made."""
    from pipeline.swap import SwapLockTimeout

    raise SwapLockTimeout("could not take the swap lock in 5 attempts")


def test_a_settings_write_that_fails_partway_repoints_no_row_at_all(
    workspace, states, monkeypatch
) -> None:
    """The repoint is one write per variant, and the third one failing used to
    leave the first two naming a build that nothing else in the deployment had
    promoted: no tile directory, no schema, and the rebuild's own error
    retryable, so the half-repoint repeated on every attempt. The rows are
    written in one transaction, and the undo has the before-state whether the
    repoint finished or not.
    """
    from core.models import ValhallaUpstream

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")

    real_save = ValhallaUpstream.save
    saves = 0

    def save_that_drops_on_the_third(self, *args, **kwargs):
        nonlocal saves
        saves += 1
        if saves == 3:
            raise RuntimeError("the connection dropped mid-repoint")
        return real_save(self, *args, **kwargs)

    monkeypatch.setattr(ValhallaUpstream, "save", save_that_drops_on_the_third)
    build_toy_extract(source, changed=True)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260917T080000Z")
    assert caught.value.stage is Stage.SWAP
    assert saves == 3, "the third variant's write is the one that failed"
    assert "the connection dropped mid-repoint" in str(caught.value.cause), (
        "the undo must report the failure it is undoing, not one of its own: with the "
        "before-state read only on the repoint's full success, the undo has nothing to "
        "work from and fails over the top of it"
    )

    rows = {row.variant: row for row in ValhallaUpstream.objects.all()}
    assert set(rows) == {variant.value for variant in Variant}
    for variant, row in rows.items():
        assert (row.build_id, row.previous_build_id) == ("20260910T080000Z", ""), variant
    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260910T080000Z"
        assert not (variant_dir / "previous").exists(), "the promotion was undone whole"
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5, "last week's graph is still served"


def test_a_repoint_that_dies_partway_leaves_no_row_half_written(
    workspace, states, monkeypatch
) -> None:
    """The transaction, on its own terms: a worker killed mid-repoint runs no
    undo at all.

    Procrastinate restarts a worker whose job died, and the rebuild's error is
    retryable, so the repoint is re-entered - against a settings table that
    nothing has repaired, because the process that would have repaired it is
    gone. Only the database can leave that table consistent, which is what
    writing every variant in one transaction is for. The undo is stubbed out
    here to stand in for the process not being there to run it.
    """
    from core.models import ValhallaUpstream
    from pipeline import promotion

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")

    real_save = ValhallaUpstream.save
    saves = 0

    def save_that_drops_on_the_third(self, *args, **kwargs):
        nonlocal saves
        saves += 1
        if saves == 3:
            raise RuntimeError("the worker was killed mid-repoint")
        return real_save(self, *args, **kwargs)

    monkeypatch.setattr(ValhallaUpstream, "save", save_that_drops_on_the_third)
    monkeypatch.setattr(promotion, "restore_upstreams", lambda before: None)
    build_toy_extract(source, changed=True)
    with pytest.raises(RebuildFailed):
        run_pipeline(source, root, build_id="20260917T080000Z")

    for row in ValhallaUpstream.objects.all():
        assert (row.build_id, row.previous_build_id) == ("20260910T080000Z", ""), (
            f"{row.variant} names a build that no tile directory and no schema describes"
        )


def test_a_first_rebuild_whose_swap_fails_promotes_nothing(workspace, states, monkeypatch) -> None:
    """The undo on a first-ever rebuild, where there is no build to go back to.

    `demote` put `previous` back as `current`, and before the second rebuild
    ever runs there is no `previous` - so the undo did nothing at all and left
    `current` pointing at a build the schema swap never promoted, while the
    settings rows had been reset. The undo has to remove what the promotion
    created, not only move it back.
    """
    from core.models import ValhallaUpstream
    from pipeline import promotion

    source, root = workspace
    monkeypatch.setattr(promotion, "swap_schemas", refusing_swap)

    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260917T080000Z")
    assert caught.value.stage is Stage.SWAP

    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert not (variant_dir / "current").exists(), f"{variant.value} is serving a failed build"
        assert not (variant_dir / "current").is_symlink()
        assert not (variant_dir / "previous").exists()
        assert (variant_dir / "20260917T080000Z" / "tiles.tar").is_file(), "the build itself stays"
    assert ValhallaUpstream.objects.count() == 0, "no row was there before, so none is left"
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 0, "the empty live schema was not promoted over"


def test_an_undone_swap_leaves_the_row_naming_the_build_before_the_one_served(
    workspace, states, monkeypatch
) -> None:
    """The undo restores the whole row, not the build id alone.

    `restore_upstreams` wrote `previous_build_id=""` unconditionally, so after
    two good swaps and one undone one the row no longer named the build before
    the one it was serving - and that column is the only thing `rollback()`
    reads. Asserted by rolling back afterwards, which is what the column is
    for, and with the failed rebuild's staging schema still on the disk.
    """
    from core.models import ValhallaUpstream
    from pipeline import promotion
    from pipeline.promotion import rollback
    from pipeline.schema import schema_exists

    source, root = workspace
    run_pipeline(source, root, build_id="20260903T080000Z")
    build_toy_extract(source, changed=True)
    run_pipeline(source, root, build_id="20260910T080000Z")

    monkeypatch.setattr(promotion, "swap_schemas", refusing_swap)
    with pytest.raises(RebuildFailed):
        run_pipeline(source, root, build_id="20260917T080000Z")

    for row in ValhallaUpstream.objects.all():
        assert (row.build_id, row.previous_build_id) == (
            "20260910T080000Z",
            "20260903T080000Z",
        ), row.variant
        assert row.url == settings.VALHALLA_UPSTREAMS[row.variant]
    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260910T080000Z"
        assert os.readlink(variant_dir / "previous") == "20260903T080000Z"
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4
    assert schema_exists(settings.SEGMENT_SCHEMA_STAGING), "the failed rebuild left its staging"

    # And the operator's rollback, which reads exactly what the undo restored,
    # works - over the staging schema the failed rebuild left behind, which the
    # rename needs the name of.
    rollback(root / "tiles")

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5, "the build before the one served is back"
    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260903T080000Z"
        assert not (variant_dir / "previous").exists(), "there is nothing before it any more"
    row = ValhallaUpstream.objects.get(variant="ebike")
    assert (row.build_id, row.previous_build_id) == ("20260903T080000Z", "")


def test_rollback_after_the_first_ever_swap_is_refused(workspace, states) -> None:
    """There is no previous build after the first rebuild, and the schema the
    first swap retired is the empty one it created on its way past. Rolling
    back to it promoted that empty schema over the served graph - five segments
    to zero, every settings row blanked, the tiles left where they were - and
    reported nothing at all.
    """
    from core.models import ValhallaUpstream
    from pipeline.promotion import RollbackUnavailable, rollback
    from pipeline.schema import schema_exists

    source, root = workspace
    run_pipeline(source, root, build_id="20260917T080000Z")

    with pytest.raises(RollbackUnavailable) as caught:
        rollback(root / "tiles")
    assert "previous" in str(caught.value)

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5, "the served graph must be untouched"
    assert schema_exists(settings.SEGMENT_SCHEMA_RETIRED), "and the schemas left as they were"
    for variant in Variant:
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260917T080000Z"
    row = ValhallaUpstream.objects.get(variant="standard")
    assert (row.build_id, row.previous_build_id) == ("20260917T080000Z", "")


def test_rollback_after_a_rebuild_that_failed_at_the_swap_is_refused(
    workspace, states, monkeypatch
) -> None:
    """The undone swap left nothing to roll back to either, and the failed
    rebuild's staging schema is still holding the name the rename needs. The
    only gate was `schema_exists(retired)`, true forever after the first swap,
    so this died on a raw ProgrammingError from the middle of the rename.
    """
    from core.models import ValhallaUpstream
    from pipeline import promotion
    from pipeline.promotion import RollbackUnavailable, rollback

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")
    monkeypatch.setattr(promotion, "swap_schemas", refusing_swap)
    build_toy_extract(source, changed=True)
    with pytest.raises(RebuildFailed):
        run_pipeline(source, root, build_id="20260917T080000Z")

    with pytest.raises(RollbackUnavailable):
        rollback(root / "tiles")

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5
    for variant in Variant:
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260910T080000Z"
    assert ValhallaUpstream.objects.get(variant="ebike").build_id == "20260910T080000Z"


def two_rebuilds(source: Path, root: Path) -> None:
    """Two weeks of rebuilds, which is the least a rollback needs behind it."""
    run_pipeline(source, root, build_id="20260910T080000Z")
    build_toy_extract(source, changed=True)
    run_pipeline(source, root, build_id="20260917T080000Z")


def test_an_undo_that_fails_on_one_variant_still_undoes_the_others(
    workspace, states, monkeypatch
) -> None:
    """The undo used to be one unguarded sequence, so the first step to raise
    skipped every step after it - the other two variants and the settings rows
    with them. That is the half-swapped deployment the undo exists to prevent,
    reached by the undo itself, and on a retryable error it would have been
    reached again on every attempt."""
    from core.models import ValhallaUpstream
    from pipeline import promotion, tiles

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")

    real_restore = tiles.restore_links

    def restore_that_fails_on_the_first_variant(tiles_dir, variant, state):
        if variant is Variant.STANDARD:
            raise OSError("the data volume is read-only")
        return real_restore(tiles_dir, variant, state)

    monkeypatch.setattr(promotion, "swap_schemas", refusing_swap)
    monkeypatch.setattr(tiles, "restore_links", restore_that_fails_on_the_first_variant)
    build_toy_extract(source, changed=True)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260917T080000Z")
    assert "could not take the swap lock" in str(caught.value.cause), (
        "the swap's own failure is what the rebuild reports, not the undo's"
    )
    assert any("standard's tile links" in note for note in caught.value.cause.__notes__), (
        "what the undo could not put back is on the error an operator reads"
    )

    for variant in (Variant.NO_TRAIL, Variant.EBIKE):
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260910T080000Z", (
            f"{variant.value} was left on a build the swap never completed"
        )
        assert not (variant_dir / "previous").exists()
    for row in ValhallaUpstream.objects.all():
        assert (row.build_id, row.previous_build_id) == ("20260910T080000Z", ""), row.variant
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5, "last week's graph is still served"


def test_a_half_restored_swap_says_what_to_put_back(workspace, states, monkeypatch) -> None:
    """`SwapUndoIncomplete` is the one swap failure an operator repairs by hand,
    and the state to repair it to was held only by the undo: the repoint
    overwrites `previous_build_id` and `promote` overwrites `previous`. So the
    error carries every variant's links and row as the swap found them - here
    a third build over two, where both links and both row columns are set and
    none of them is the build that failed."""
    from pipeline import promotion, tiles
    from pipeline.promotion import SwapUndoIncomplete

    source, root = workspace
    two_rebuilds(source, root)

    real_restore = tiles.restore_links

    def restore_that_fails_on_the_first_variant(tiles_dir, variant, state):
        if variant is Variant.STANDARD:
            raise OSError("the data volume is read-only")
        return real_restore(tiles_dir, variant, state)

    monkeypatch.setattr(promotion, "swap_schemas", refusing_swap)
    monkeypatch.setattr(tiles, "restore_links", restore_that_fails_on_the_first_variant)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260924T080000Z")

    undo = caught.value.cause
    assert isinstance(undo, SwapUndoIncomplete), type(undo)
    assert len(undo.before) == len(Variant)
    for variant, line in zip(Variant, undo.before, strict=True):
        assert line.startswith(variant.value), line
        # Which build is in which field, not how often each appears: the
        # runbook has the operator write these back one field at a time.
        assert described_fields(line) == {
            "current": "20260917T080000Z",
            "previous": "20260910T080000Z",
            "build_id": "20260917T080000Z",
            "previous_build_id": "20260910T080000Z",
        }, line
        assert "20260924T080000Z" not in line, f"the failed build is not the target: {line}"
        assert line in str(undo), "and it is on the message the run row records"
    # What the undo did put back agrees with what it says it found.
    variant_dir = root / "tiles" / Variant.EBIKE.value
    assert os.readlink(variant_dir / "current") == "20260917T080000Z"
    assert os.readlink(variant_dir / "previous") == "20260910T080000Z"


def described_fields(line: str) -> dict[str, str | None]:
    """The four fields of one `SwapUndoIncomplete.before` line, by name.

    A link or a row column that was not there reads as None, so a test can
    say which field holds which build without depending on the wording around
    them.
    """
    import re

    fields: dict[str, str | None] = {}
    for name, pattern in {
        "current": r"\bcurrent -> (\S+?),",
        "previous": r"\bprevious -> (\S+?),",
        "build_id": r"\bbuild_id=(\S+)",
        "previous_build_id": r"\bprevious_build_id=(\S+)",
    }.items():
        match = re.search(pattern, line)
        fields[name] = match.group(1) if match and match.group(1) != "no" else None
    return fields


def test_a_half_restored_first_swap_says_there_was_nothing_to_put_back(
    workspace, states, monkeypatch
) -> None:
    """Before the first-ever swap no variant has a link or a settings row, and
    the runbook reads that off these lines: remove the link, delete the row.
    Described as a row with empty build ids instead, the hand repair would
    leave a row naming no build for the API to read."""
    from core.models import ValhallaUpstream
    from pipeline import promotion, tiles
    from pipeline.promotion import SwapUndoIncomplete

    source, root = workspace
    real_restore = tiles.restore_links

    def restore_that_fails_on_the_first_variant(tiles_dir, variant, state):
        if variant is Variant.STANDARD:
            raise OSError("the data volume is read-only")
        return real_restore(tiles_dir, variant, state)

    monkeypatch.setattr(promotion, "swap_schemas", refusing_swap)
    monkeypatch.setattr(tiles, "restore_links", restore_that_fails_on_the_first_variant)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260910T080000Z")

    undo = caught.value.cause
    assert isinstance(undo, SwapUndoIncomplete), type(undo)
    for variant, line in zip(Variant, undo.before, strict=True):
        assert line.startswith(variant.value), line
        assert described_fields(line) == dict.fromkeys(
            ("current", "previous", "build_id", "previous_build_id")
        ), line
        assert "no row" in line, f"the row that was not there is said not to be: {line}"
    assert ValhallaUpstream.objects.count() == 0, "and the undo deleted the rows it had written"


def test_a_promotion_that_dies_between_its_own_two_links_is_undone(
    workspace, states, monkeypatch
) -> None:
    """`promote` moves `previous` and then `current`, and a failure between
    them returns nothing - so the variant is in neither the promoted set nor
    the untouched one. An undo that walked the promoted set left that variant's
    `previous` naming the build still being served, which is the one piece of
    state claiming there is something to roll back to."""
    from pipeline import promotion, tiles

    source, root = workspace
    run_pipeline(source, root, build_id="20260910T080000Z")

    real_promote = tiles.promote

    def promote_that_dies_between_its_links(tiles_dir, variant, build_id):
        if variant is not Variant.NO_TRAIL:
            return real_promote(tiles_dir, variant, build_id)
        variant_dir = Path(tiles_dir) / variant.value
        before = tiles.promoted_build_id(tiles_dir, variant)
        tiles._replace_symlink(variant_dir / tiles.PREVIOUS, before)
        raise OSError("the volume filled between the two links")

    monkeypatch.setattr(promotion.tiles, "promote", promote_that_dies_between_its_links)
    build_toy_extract(source, changed=True)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260917T080000Z")
    assert caught.value.stage is Stage.SWAP

    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260910T080000Z", variant.value
        assert not (variant_dir / "previous").exists(), (
            f"{variant.value} still claims there is a build to roll back to"
        )


def test_a_rollback_that_fails_partway_puts_the_deployment_back(
    workspace, states, monkeypatch
) -> None:
    """The emergency path had no undo at all.

    `rollback_swap` had already renamed the schemas when the per-variant loop
    began, so a `demote` that raised on the second variant left the schemas
    rolled back, one variant on last week's tiles and two on this week's, and
    one settings row rewritten - a state no rebuild and no rollback can reason
    about, reached by the one command whose purpose is to get out of one.
    """
    from core.models import ValhallaUpstream
    from pipeline import promotion, tiles
    from pipeline.schema import schema_exists

    source, root = workspace
    two_rebuilds(source, root)

    real_demote = tiles.demote

    def demote_that_fails_on_the_second_variant(tiles_dir, variant):
        if variant is Variant.NO_TRAIL:
            raise OSError("the data volume went read-only")
        return real_demote(tiles_dir, variant)

    monkeypatch.setattr(promotion.tiles, "demote", demote_that_fails_on_the_second_variant)

    with pytest.raises(OSError, match="read-only"):
        promotion.rollback(root / "tiles")

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4, "the newer graph is served again"
    assert schema_exists(settings.SEGMENT_SCHEMA_RETIRED), "and the rollback target is back"
    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260917T080000Z", variant.value
        assert os.readlink(variant_dir / "previous") == "20260910T080000Z", variant.value
    for row in ValhallaUpstream.objects.all():
        assert (row.build_id, row.previous_build_id) == (
            "20260917T080000Z",
            "20260910T080000Z",
        ), row.variant

    # And the deployment is one an operator can still act on: with the volume
    # writable again, the rollback the command was run for goes through.
    monkeypatch.setattr(promotion.tiles, "demote", real_demote)
    promotion.rollback(root / "tiles")
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5
    for variant in Variant:
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260910T080000Z"


def refuse_rollback_row_writes(monkeypatch, on_call: int) -> list[dict]:
    """Make the rollback's `on_call`-th settings-row write raise (0: none do).

    The rollback's writes are the only `ValhallaUpstream` updates that blank
    `previous_build_id`; the undo's writes put a build id back, so they go
    through. Returns the list the rollback's writes are recorded in.
    """
    from django.db.models import QuerySet

    from core.models import ValhallaUpstream

    real_update = QuerySet.update
    calls = []

    def update(self, **kwargs):
        if self.model is ValhallaUpstream and kwargs.get("previous_build_id") == "":
            calls.append(kwargs)
            if len(calls) == on_call:
                raise RuntimeError("row write refused")
        return real_update(self, **kwargs)

    monkeypatch.setattr(QuerySet, "update", update)
    return calls


def test_a_rollback_refused_by_the_tiles_writes_no_row(workspace, states, monkeypatch) -> None:
    """The tiles move before the rows: the tile links are the step a mount
    refuses, and refused there the rollback has written nothing the API reads,
    so the rows never name last week's build even for the length of the undo."""
    from pipeline import promotion, tiles

    source, root = workspace
    two_rebuilds(source, root)
    row_writes = refuse_rollback_row_writes(monkeypatch, on_call=0)

    real_demote = tiles.demote

    def demote_that_fails_on_the_last_variant(tiles_dir, variant):
        if variant is list(Variant)[-1]:
            raise OSError("the data volume went read-only")
        return real_demote(tiles_dir, variant)

    monkeypatch.setattr(tiles, "demote", demote_that_fails_on_the_last_variant)
    with pytest.raises(OSError, match="went read-only"):
        promotion.rollback(root / "tiles")
    assert row_writes == [], f"the rows were rewritten before the tiles moved: {row_writes}"
    assert_served_as_the_second_rebuild_left_it(root)


def test_a_rollback_whose_row_write_is_refused_renames_no_schema(
    workspace, states, monkeypatch
) -> None:
    """The other half of the order: the rows are written before the rename,
    not after. A row write refused after a committed rename left the schemas
    rolled back under restored tiles and rows - round 10's end state, reached
    from the other step - because the undo never renames a schema."""
    from pipeline import promotion

    source, root = workspace
    two_rebuilds(source, root)
    refuse_rollback_row_writes(monkeypatch, on_call=1)

    with pytest.raises(RuntimeError, match="row write refused"):
        promotion.rollback(root / "tiles")
    assert_served_as_the_second_rebuild_left_it(root)


def test_a_rollback_whose_undo_fails_says_what_it_could_not_put_back(
    workspace, states, monkeypatch
) -> None:
    """The rollback re-raises its own failure, so what its undo could not
    restore is attached to that error; without the note the operator reads a
    `demote` error and is not told a variant's links are still moved."""
    from pipeline import promotion, tiles

    source, root = workspace
    two_rebuilds(source, root)

    real_demote = tiles.demote

    def demote_that_fails_on_the_second_variant(tiles_dir, variant):
        if variant is Variant.NO_TRAIL:
            raise OSError("the data volume went read-only")
        return real_demote(tiles_dir, variant)

    def restore_that_fails_on_the_first_variant(tiles_dir, variant, state):
        if variant is Variant.STANDARD:
            raise OSError("the data volume is read-only")
        return real_restore(tiles_dir, variant, state)

    real_restore = tiles.restore_links
    monkeypatch.setattr(tiles, "demote", demote_that_fails_on_the_second_variant)
    monkeypatch.setattr(tiles, "restore_links", restore_that_fails_on_the_first_variant)

    with pytest.raises(OSError, match="went read-only") as caught:
        promotion.rollback(root / "tiles")
    notes = getattr(caught.value, "__notes__", [])
    assert any(Variant.STANDARD.value in note for note in notes), notes
    assert not any(Variant.EBIKE.value in note for note in notes), (
        f"a variant the undo did put back is not reported: {notes}"
    )
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4, "no schema moved"


def test_a_rollback_rewrites_every_row_or_none(workspace, states, monkeypatch) -> None:
    """The rows are rewritten in one transaction. That matters when the undo
    cannot put rows back: a refusal on the second variant's row must not leave
    the first variant's row naming last week's build under this week's graph."""
    from core.models import ValhallaUpstream
    from pipeline import promotion

    source, root = workspace
    two_rebuilds(source, root)
    refuse_rollback_row_writes(monkeypatch, on_call=2)

    def restore_upstreams_that_fails(before):
        raise RuntimeError("the settings rows could not be restored")

    monkeypatch.setattr(promotion, "restore_upstreams", restore_upstreams_that_fails)

    with pytest.raises(RuntimeError, match="row write refused") as caught:
        promotion.rollback(root / "tiles")
    assert any("settings rows" in note for note in caught.value.__notes__)
    for row in ValhallaUpstream.objects.all():
        assert (row.build_id, row.previous_build_id) == (
            "20260917T080000Z",
            "20260910T080000Z",
        ), row.variant
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4, "no schema moved"


def assert_served_as_the_second_rebuild_left_it(root: Path) -> None:
    """Every part of the deployment `two_rebuilds` leaves, read back.

    The newer graph live, the older one retired, no staging schema, every
    variant's `current` on the newer build with `previous` on the older, and
    every settings row saying the same. A rollback that refused or undid
    itself has to leave exactly this.
    """
    from core.models import ValhallaUpstream
    from pipeline.schema import schema_exists

    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4, "the newer graph is live"
    assert count(settings.SEGMENT_SCHEMA_RETIRED) == 5, "the rollback target is retired"
    assert not schema_exists(settings.SEGMENT_SCHEMA_STAGING), "and nothing sits in staging"
    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260917T080000Z", variant.value
        assert os.readlink(variant_dir / "previous") == "20260910T080000Z", variant.value
    rows = {row.variant: row for row in ValhallaUpstream.objects.all()}
    assert set(rows) == {variant.value for variant in Variant}
    for variant, row in rows.items():
        assert (row.build_id, row.previous_build_id) == (
            "20260917T080000Z",
            "20260910T080000Z",
        ), variant


def a_reader():
    """A separate backend, standing in for the API process reading segments.

    Django's test connection is the one the rollback runs on, so a lock taken
    through it would conflict with nothing.
    """
    from psycopg2 import connect

    db = connection.settings_dict
    return connect(
        host=db["HOST"] or "127.0.0.1",
        port=db["PORT"] or 5432,
        dbname=db["NAME"],
        user=db["USER"],
        password=db["PASSWORD"],
    )


def quick_lock_attempts(monkeypatch) -> None:
    """Both renames, as `promotion` calls them, giving up in a fraction of a
    second instead of the thirty-odd the defaults take to lose to a reader."""
    import functools

    from pipeline import promotion, swap

    quick = {"lock_timeout_ms": 150, "attempts": 2, "backoff_s": 0.0}
    monkeypatch.setattr(promotion, "swap_schemas", functools.partial(swap.swap_schemas, **quick))
    monkeypatch.setattr(promotion, "rollback_swap", functools.partial(swap.rollback_swap, **quick))


def test_a_rollback_refused_by_the_tiles_renames_no_schema_even_with_a_reader(
    workspace, states, monkeypatch
) -> None:
    """Round 10's blocker, as the reviewer ran it.

    The tiles are read-only where `api` and `worker` mount them. `rollback` used
    to rename the schemas first, fail on the first `demote`, and then have to
    rename them back - taking ACCESS EXCLUSIVE on the segment table an ordinary
    API reader holds ACCESS SHARE on all day. The re-swap lost its attempts,
    raised, and left last week's rows live under this week's tiles with the
    served build's rows in `staging`. Here a reader takes its lock the moment
    the tiles refuse, which is the interleaving that produced it: nothing may
    need that lock to put the deployment back.
    """
    from pipeline import promotion, tiles

    source, root = workspace
    two_rebuilds(source, root)
    quick_lock_attempts(monkeypatch)

    holder = a_reader()
    real_demote = tiles.demote

    def demote_on_a_read_only_mount(tiles_dir, variant):
        if variant is Variant.NO_TRAIL:
            with holder.cursor() as cursor:
                cursor.execute(
                    f"LOCK TABLE {settings.SEGMENT_SCHEMA_LIVE}.segment IN ACCESS SHARE MODE"
                )
            raise OSError(30, "Read-only file system")
        return real_demote(tiles_dir, variant)

    monkeypatch.setattr(promotion.tiles, "demote", demote_on_a_read_only_mount)
    try:
        with pytest.raises(OSError, match="Read-only"):
            promotion.rollback(root / "tiles")
    finally:
        holder.rollback()
        holder.close()

    assert_served_as_the_second_rebuild_left_it(root)


def test_a_rollback_whose_rename_loses_to_a_reader_puts_the_tiles_and_rows_back(
    workspace, states, monkeypatch
) -> None:
    """The rename is the last step now, so it is the one a reader can still
    refuse - and by then the tiles and the rows have moved. Its refusal has to
    put both back: one transaction renamed nothing, so the links and the rows
    are the whole of the undo. Then, with the reader gone, the same rollback
    goes through, which is what an operator will do next."""
    from pipeline import promotion
    from pipeline.swap import SwapLockTimeout

    source, root = workspace
    two_rebuilds(source, root)
    quick_lock_attempts(monkeypatch)

    holder = a_reader()
    try:
        with holder.cursor() as cursor:
            cursor.execute(
                f"LOCK TABLE {settings.SEGMENT_SCHEMA_LIVE}.segment IN ACCESS SHARE MODE"
            )
        with pytest.raises(SwapLockTimeout):
            promotion.rollback(root / "tiles")
        assert_served_as_the_second_rebuild_left_it(root)
    finally:
        holder.rollback()
        holder.close()

    promotion.rollback(root / "tiles")
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5
    for variant in Variant:
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260910T080000Z"


def test_a_rollback_inside_a_transaction_is_refused_before_anything_moves(
    workspace, states, monkeypatch
) -> None:
    """`rollback_swap` refuses an enclosing transaction, and it used to be the
    first thing `rollback` ran. It is the last now, so the refusal is made up
    front - otherwise the tiles and the rows would move and be put back for a
    refusal that was always going to happen."""
    from django.db import transaction

    from pipeline import promotion
    from pipeline.swap import SwapInsideTransaction

    source, root = workspace
    two_rebuilds(source, root)

    moved: list[Variant] = []
    real_demote = promotion.tiles.demote

    def watched_demote(tiles_dir, variant):
        moved.append(variant)
        return real_demote(tiles_dir, variant)

    monkeypatch.setattr(promotion.tiles, "demote", watched_demote)
    with pytest.raises(SwapInsideTransaction), transaction.atomic():
        promotion.rollback(root / "tiles")
    assert not moved, f"the tiles moved before the refusal: {moved}"
    assert_served_as_the_second_rebuild_left_it(root)


needs_permissions = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root writes through a read-only mode bit; the container proof covers a :ro mount",
)


class read_only:
    """One directory made unwritable for the length of a `with` block.

    Mode bits rather than a mount, which a test cannot make: the symlink call
    fails with the same `OSError` either way, and a real `:ro` bind is proved
    in the running stack instead (docs/OPERATIONS.md, "Rolling back a
    rebuild").
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> Path:
        self.mode = self.path.stat().st_mode
        self.path.chmod(0o555)
        return self.path

    def __exit__(self, *exc) -> None:
        self.path.chmod(self.mode)


@needs_permissions
@pytest.mark.parametrize("variant", list(Variant), ids=lambda variant: variant.value)
@pytest.mark.parametrize("confirm", [False, True], ids=["dry-run", "confirm"])
def test_the_rollback_command_refuses_where_it_cannot_write_the_tiles(
    workspace, states, monkeypatch, variant, confirm
) -> None:
    """`api` and `worker` bind the tiles read-only, and in either the command
    used to get as far as the first `demote`. A deployment with a complete
    rollback target, so the directory it cannot write is the only reason to
    refuse; each variant in turn, because a probe of the first directory alone
    would miss a mount that is read-only for the last."""
    from django.core.management import call_command
    from django.core.management.base import CommandError

    source, root = workspace
    monkeypatch.setattr(settings, "TILES_DIR", root / "tiles")
    two_rebuilds(source, root)

    args = ["--confirm"] if confirm else []
    with read_only(root / "tiles" / variant.value) as blocked:
        with pytest.raises(CommandError) as refused:
            call_command("rollback_rebuild", *args)
    message = str(refused.value)
    assert str(blocked) in message, f"the refusal does not name the directory: {message}"
    assert "exec -T rebuild " in message, f"the refusal does not name where to run it: {message}"
    assert_served_as_the_second_rebuild_left_it(root)


@needs_permissions
def test_nothing_to_go_back_to_is_said_before_the_tiles_are_probed(
    workspace, states, monkeypatch
) -> None:
    """Both refusals at once: a first-ever rebuild, so there is no previous
    build, in a container that cannot write the tiles. The missing target is
    the one to report, because it is true in every container - an operator
    told to move to `rebuild` would get there and be refused again for a
    different reason."""
    from django.core.management import call_command
    from django.core.management.base import CommandError

    source, root = workspace
    monkeypatch.setattr(settings, "TILES_DIR", root / "tiles")
    run_pipeline(source, root, build_id="20260917T080000Z")

    with read_only(root / "tiles" / Variant.EBIKE.value) as blocked:
        with pytest.raises(CommandError) as refused:
            call_command("rollback_rebuild")
    message = str(refused.value)
    assert "previous" in message, (
        f"the refusal does not say there is nothing to go back to: {message}"
    )
    assert str(blocked) not in message, f"the tile probe answered first: {message}"


@needs_permissions
def test_rollback_itself_refuses_where_it_cannot_write_the_tiles(workspace, states) -> None:
    """The same refusal from the function, for a caller that is not the
    command - a shell, the acceptance checklist. Nothing moves, so nothing has
    to be put back and no undo note is attached.

    Nor is anything written back. A refusal that ran the undo would rewrite
    every settings row to the values it already had - the same builds, a new
    `updated_at` on the table the API watches - so the rows are compared
    whole, timestamp included."""
    from core.models import ValhallaUpstream
    from pipeline.promotion import TilesNotWritable, rollback

    source, root = workspace
    two_rebuilds(source, root)
    rows_before = list(ValhallaUpstream.objects.order_by("variant").values())

    with read_only(root / "tiles" / Variant.EBIKE.value):
        with pytest.raises(TilesNotWritable) as refused:
            rollback(root / "tiles")
    assert list(ValhallaUpstream.objects.order_by("variant").values()) == rows_before
    assert not getattr(refused.value, "__notes__", None), refused.value.__notes__
    assert_served_as_the_second_rebuild_left_it(root)


def test_the_write_probe_leaves_nothing_behind(workspace, states, monkeypatch) -> None:
    """A dry run in `rebuild` writes and removes one link per variant; what the
    tile directories hold afterwards is exactly what they held before."""
    from io import StringIO

    from django.core.management import call_command

    source, root = workspace
    monkeypatch.setattr(settings, "TILES_DIR", root / "tiles")
    two_rebuilds(source, root)

    def held(tiles: Path) -> dict:
        # The tiles directory itself also holds files (the swap journal), not only the
        # variants' directories.
        return {
            path: sorted(path.iterdir()) if path.is_dir() else path.read_bytes()
            for path in tiles.iterdir()
        }

    before = held(root / "tiles")

    call_command("rollback_rebuild", stdout=StringIO())

    assert held(root / "tiles") == before


def test_the_rollback_command_is_dry_until_it_is_confirmed(workspace, states, monkeypatch) -> None:
    """`promotion.rollback` had no caller: the one procedure the plan names for
    a bad promotion could only be run by importing the module in a shell. It is
    dry by default because it is destructive in the direction nobody wants
    twice - it retires the graph being served."""
    from io import StringIO

    from django.core.management import call_command

    from core.models import ValhallaUpstream

    source, root = workspace
    monkeypatch.setattr(settings, "TILES_DIR", root / "tiles")
    two_rebuilds(source, root)

    out = StringIO()
    call_command("rollback_rebuild", stdout=out)
    printed = out.getvalue()

    assert "standard: would go back to build 20260910T080000Z" in printed
    assert "dry run: nothing was changed" in printed
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 4, "the newer graph is still being served"
    assert ValhallaUpstream.objects.get(variant="ebike").build_id == "20260917T080000Z"

    out = StringIO()
    call_command("rollback_rebuild", "--confirm", stdout=out)
    printed = out.getvalue()

    assert "ebike: serving build 20260910T080000Z" in printed
    assert "docker compose restart valhalla-standard" in printed, (
        "the routers do not reload tiles, so the rollback is not finished without a restart"
    )
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5
    for variant in Variant:
        assert os.readlink(root / "tiles" / variant.value / "current") == "20260910T080000Z"
    assert ValhallaUpstream.objects.get(variant="ebike").build_id == "20260910T080000Z"


def test_the_rollback_command_refuses_on_a_deployment_with_nothing_behind_it(
    workspace, monkeypatch
) -> None:
    """A fresh database, which is the state an operator is most likely to try
    this in by mistake. It exits non-zero with the refusal on it rather than
    promoting the empty schema the first swap creates."""
    from django.core.management import call_command
    from django.core.management.base import CommandError

    _source, root = workspace
    monkeypatch.setattr(settings, "TILES_DIR", root / "tiles")

    with pytest.raises(CommandError) as refused:
        call_command("rollback_rebuild")
    assert "refusing to roll back" in str(refused.value)
    assert "has no settings row" in str(refused.value)


# --- `rollback_target`, one clause at a time ----------------------------------------
#
# All four preconditions are read before anything is renamed or moved, and each
# one is the only thing standing between some half-built deployment and a
# rollback that promotes it. The two refusal tests above are satisfied by
# whichever clause fires first, so each clause gets a test that satisfies the
# other three.


def test_rollback_is_refused_when_a_settings_row_names_no_previous_build(workspace, states) -> None:
    """The row is the only record of which build was being served before this
    one. Without it there is nothing to repoint the upstreams to, and the
    rollback would have blanked them."""
    from core.models import ValhallaUpstream
    from pipeline.promotion import RollbackUnavailable, rollback_target

    source, root = workspace
    two_rebuilds(source, root)

    ValhallaUpstream.objects.filter(variant="ebike").update(previous_build_id="")

    with pytest.raises(RollbackUnavailable, match="ebike's settings row names no previous build"):
        rollback_target(root / "tiles")


def test_rollback_is_refused_when_the_tiles_and_the_row_disagree(workspace, states) -> None:
    """`previous` and `previous_build_id` name the same build on a deployment
    that swapped cleanly. When they disagree, one of them is from a rebuild
    that did not finish, and a rollback would put a graph and an extract from
    different weeks together."""
    from pipeline import tiles
    from pipeline.promotion import RollbackUnavailable, rollback_target

    source, root = workspace
    two_rebuilds(source, root)

    tiles._replace_symlink(root / "tiles" / "ebike" / "previous", "20260101T080000Z")

    with pytest.raises(RollbackUnavailable, match="ebike's previous tiles are 20260101T080000Z"):
        rollback_target(root / "tiles")


def test_rollback_is_refused_when_the_retired_schema_holds_no_segments(workspace, states) -> None:
    """A retired schema exists forever after the first swap, and an empty one
    is what the first swap retires: `swap_schemas` creates an empty live schema
    on a fresh deployment so the first rename has something to move out of the
    way. Promoting that over the served graph took a five-segment live table to
    zero with nothing raised."""
    from pipeline.promotion import RollbackUnavailable, rollback_target

    source, root = workspace
    two_rebuilds(source, root)
    rollback_target(root / "tiles")  # everything else about this deployment is fine

    with connection.cursor() as cursor:
        cursor.execute(f"TRUNCATE {settings.SEGMENT_SCHEMA_RETIRED}.segment CASCADE")

    with pytest.raises(RollbackUnavailable, match="holds no segments"):
        rollback_target(root / "tiles")


def test_a_rebuild_cannot_build_into_a_build_id_already_on_disk(workspace, states) -> None:
    """Build ids are second-resolution, and two fires inside one second wrote
    the second build into the directory the first one had already promoted -
    the graph being served - ending with `current` and `previous` both pointing
    at it. The second build refuses before it writes anything.
    """
    from core.models import ValhallaUpstream

    source, root = workspace
    run_pipeline(source, root, build_id="20260917T080000Z")

    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, build_id="20260917T080000Z")
    assert caught.value.stage is Stage.BUILD_TILES
    assert "20260917T080000Z" in str(caught.value.cause)

    for variant in Variant:
        variant_dir = root / "tiles" / variant.value
        assert os.readlink(variant_dir / "current") == "20260917T080000Z"
        assert not (variant_dir / "previous").exists(), "the served build is not its own previous"
    assert count(settings.SEGMENT_SCHEMA_LIVE) == 5
    assert ValhallaUpstream.objects.get(variant="standard").build_id == "20260917T080000Z"


@pytest.fixture
def renamed_schemas(monkeypatch):
    """A deployment whose schema names come from the environment."""
    from pipeline.schema import create_segment_schema, drop_segment_schema

    names = ("live_x", "staging_x", "live_x_old", "live", "staging", "live_old")
    monkeypatch.setattr(settings, "SEGMENT_SCHEMA_LIVE", "live_x")
    monkeypatch.setattr(settings, "SEGMENT_SCHEMA_STAGING", "staging_x")
    monkeypatch.setattr(settings, "SEGMENT_SCHEMA_RETIRED", "live_x_old")
    for name in names:
        drop_segment_schema(name)
    create_segment_schema("live_x")
    create_segment_schema("staging_x")
    yield
    for name in names:
        drop_segment_schema(name)


def test_the_rebuild_writes_to_the_configured_staging_schema(renamed_schemas, states) -> None:
    """With ROUTEMAKER_*_SCHEMA set, the rebuild wrote its rows into a literal
    "staging" while the swap promoted settings.SEGMENT_SCHEMA_STAGING - an
    empty schema - so the live table was silently emptied. Every schema name
    the rebuild uses has to be the configured one."""
    from pipeline.schema import schema_exists

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        context, report = run_pipeline(install_source_extract(root), root)

    assert report.succeeded
    assert context.staging_schema == "staging_x"
    assert count("live_x") == 5, "the promoted schema carries this build's rows"
    assert count("live_x", "border_crossing") == 1
    assert not schema_exists("staging"), "nothing touched the literal name"
    assert not schema_exists("live")


# --- The handler set itself ----------------------------------------------------------


def test_the_production_handler_set_covers_every_stage(tmp_path) -> None:
    """The weekly task calls build_handlers(context) with nothing injected.
    That shape once returned eleven handlers for thirteen stages, so the job
    raised StageNotImplemented on every fire - after building the tiles."""
    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
    )
    handlers = build_handlers(context)
    assert set(handlers) | frozenset() == set(Stage)


def test_a_rebuild_without_reference_data_refuses_to_run(workspace, states) -> None:
    """Every one of these inputs had an empty default, so the rebuild ran to
    completion and produced a plausible wrong map: the District graded against
    rural speeds, no volume anywhere, the e-bike variant a copy of standard.
    Nothing raised. Failing here is the point."""
    source, root = workspace
    context = RebuildContext(
        source_pbf=source,
        work_dir=root / "work",
        reference_dir=root / "absent",
        tiles_dir=root / "tiles",
        elevation_dir=root / "elevation",
    )
    handlers = build_handlers(
        context, run=FakeBinaries(), fetch_elevation=fake_fetch, disk_usage=roomy_disk
    )
    with pytest.raises(RebuildFailed) as caught:
        run_rebuild(handlers)
    assert caught.value.stage is Stage.LOAD_REFERENCE_DATA


def _census_files(directory: Path, states=("DC", "MD", "VA", "WV")) -> Path:
    """Each state's Census blocks and jobs files, as box-rebuild.sh --census downloads them:
    one block of 120 people and 60 homes beside Test Road, 30 jobs in it."""
    import gzip
    import zipfile

    from test_setting import FIELDS, dbf

    from pipeline.chunks import STATE_FIPS
    from routemaker import setting

    directory.mkdir(parents=True, exist_ok=True)
    for state in states:
        geoid = f"{STATE_FIPS[state]:02d}0010001001000"
        rows = [(geoid, "+38.9010000", "-077.0000000", 120, 60)] if state == "DC" else []
        with zipfile.ZipFile(directory / setting.blocks_file_name(STATE_FIPS[state]), "w") as out:
            out.writestr("blocks.dbf", dbf(FIELDS, rows))
        with gzip.open(directory / setting.wac_file_name(state), "wt") as out:
            out.write(f"w_geocode,C000\n{geoid},30\n")
    return directory


def _reference_stages_only(workspace, census_dir):
    source, root = workspace
    reference = write_reference_data(root, urban=(100, 200, 300, 400, 500))
    # The installed file the PC sent: one stale count, for a way of its own extract.
    (reference / "setting.json").write_text(json.dumps({"100": [1, 1, 1, 0.5]}))
    context = RebuildContext(
        source_pbf=source,
        work_dir=root / "work",
        reference_dir=reference,
        tiles_dir=root / "tiles",
        elevation_dir=root / "elevation",
        census_dir=census_dir,
    )
    handlers = build_handlers(
        context, run=FakeBinaries(), fetch_elevation=fake_fetch, disk_usage=roomy_disk
    )
    keep = {Stage.FETCH_EXTRACT, Stage.LOAD_REFERENCE_DATA}
    report = run_rebuild(handlers, skip=frozenset(s for s in Stage if s not in keep))
    assert report.completed
    return context, root


def test_the_rebuild_counts_its_own_roads_setting_from_the_census_files(
    workspace, states, caplog
) -> None:
    """box-rebuild.sh --census counted the PC's old extract, the home box alone, so every
    road of the other areas had no Setting (Triumph Rd, Greene County PA). The rebuild now
    counts the ways it read from its own extract of every area, before LOAD_REFERENCE_DATA."""
    census = _census_files(workspace[1] / "census")
    with caplog.at_level(logging.INFO, logger="pipeline.census_setting"):
        context, root = _reference_stages_only(workspace, census)

    counted = context.reference.setting_by_way
    assert counted[100][:3] == [120, 60, 30], "this run's count, not the installed file's"
    assert 300 in counted, "the farm track is a road"
    assert 200 not in counted, "the trail has no Setting line"
    written = json.loads((root / "work" / "setting.json").read_text())
    assert written == {str(k): v for k, v in counted.items()}, "for the box to send home"
    assert not (root / "work" / "reports" / "census-failed.txt").exists()
    roads = len(counted)
    assert f"dc-baltimore: {roads} of {roads} roads counted, 1 with people, homes or jobs" in (
        caplog.text
    )


def test_a_census_folder_missing_a_state_is_a_warning_and_the_installed_file_is_read(
    workspace, states, caplog
) -> None:
    census = _census_files(workspace[1] / "census", states=("DC", "MD", "VA"))
    (workspace[1] / "work").mkdir(parents=True, exist_ok=True)
    (workspace[1] / "work" / "setting.json").write_text('{"9": [0, 0, 0, 1]}')
    with caplog.at_level(logging.WARNING, logger="pipeline.census_setting"):
        context, root = _reference_stages_only(workspace, census)

    assert context.reference.setting_by_way == {100: [1, 1, 1, 0.5]}
    assert "tl_2020_54_tabblock20.zip, wv_wac_S000_JT00_2023.csv.gz missing" in caplog.text
    assert not (root / "work" / "setting.json").exists(), "last run's file never goes home"
    # --census asked for the counts: the build went on, and says so for the box's FAIL line.
    failed = (root / "work" / "reports" / "census-failed.txt").read_text()
    assert failed.startswith("census setting not made: tl_2020_54_tabblock20.zip")


def test_a_census_count_that_raises_is_written_down_for_the_box(
    workspace, states, monkeypatch
) -> None:
    from pipeline import census_setting

    def broken(*args, **kwargs):
        raise ValueError("a zip with two .dbf files")

    monkeypatch.setattr(census_setting, "make", broken)
    census = _census_files(workspace[1] / "census")
    context, root = _reference_stages_only(workspace, census)
    assert context.reference.setting_by_way == {100: [1, 1, 1, 0.5]}, "the build went on"
    assert (root / "work" / "reports" / "census-failed.txt").read_text() == (
        "census setting not made: ValueError: a zip with two .dbf files\n"
    )


def test_failing_area_shapes_still_keep_the_counts_and_setting_json(
    workspace, states, caplog, monkeypatch
) -> None:
    """The areas feed the per-area report alone: their error is a warning, and the counts
    and the file the box sends home are kept."""
    from pipeline import census_setting

    def broken(*args, **kwargs):
        raise ValueError("a bad outline")

    monkeypatch.setattr(census_setting, "area_shapes", broken)
    census = _census_files(workspace[1] / "census")
    with caplog.at_level(logging.WARNING):
        context, root = _reference_stages_only(workspace, census)

    counted = context.reference.setting_by_way
    assert counted[100][:3] == [120, 60, 30]
    written = json.loads((root / "work" / "setting.json").read_text())
    assert written == {str(k): v for k, v in counted.items()}
    assert "no per-area report" in caplog.text


def test_the_command_runner_hands_back_both_streams_kept_apart() -> None:
    """Run for real, against a shell, because this is the one function in the
    pipeline that nothing can fake for itself.

    `valhalla_service` in one-shot mode forces its logging to stderr and writes
    the response to stdout (src/valhalla_service.cc:42-44), so a runner that
    returned `CommandOutput(stdout, "")` would throw away every line the build
    log is read for - "Using LUA script:", and the transform's own
    ROUTEMAKER-VIOLATION lines, which `io.stderr:write` puts on stderr while
    Valhalla's go to stdout. The Lua-fallback check and the violation check are
    both read off `.log`, which is the two concatenated, so dropping stderr
    silently disarms the violation guard while every test that fakes the runner
    keeps passing.
    """
    from pipeline.run import _run_command

    output = _run_command(["sh", "-c", "echo out; echo err 1>&2"])

    assert output.stdout == "out\n"
    assert output.stderr == "err\n", "the stream the transform's refusals arrive on"
    assert output.log == "out\nerr\n", "and the log is both, in that order"


def test_a_command_that_exits_non_zero_reports_what_it_said(caplog, tmp_path) -> None:
    """The other half of the runner, and the one every first rebuild meets.

    `subprocess.run(check=True)` raises a `CalledProcessError` whose message is
    the argv and the exit status; it carries the captured streams on the
    exception object and nothing read them. So a curl that got a 404, an
    `osmium merge` that could not detect a file format, a gdalwarp that could
    not read an HGT, and a `valhalla_build_tiles` that died six hours in were
    all reported as a command and a number - while the tool's own account of
    why it stopped sat in an attribute on the exception and was collected.

    Run against a real shell for the same reason the test above is: this is the
    one function nothing can fake for itself.
    """
    from pipeline.run import CommandFailed, _run_command

    # The script is a file rather than `sh -c <text>` so that what it prints is
    # nowhere in the argv: the argv is in the message already, and a test whose
    # expected line is quoted there passes against a runner that reports only
    # the command it ran, which is the defect being fixed.
    script = tmp_path / "failing-command.sh"
    script.write_text(
        "echo 'reading /data/extracts/merged.osm.pbf.part'\n"
        "echo 'Could not detect file format for filename' 1>&2\n"
        "exit 3\n"
    )

    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        with pytest.raises(CommandFailed) as caught:
            _run_command(["sh", str(script)])

    message = str(caught.value)
    assert str(script) in message, "the argv is still reported"
    assert "Could not detect file format for filename" in message, (
        "the reason the command gave is what the message is for"
    )
    assert "merged.osm.pbf.part" in message, "and stdout, for the binaries that diagnose there"
    assert "exited 3" in message, "with the exit status, which is a different fact"
    assert caught.value.returncode == 3
    # And an operator watching the rebuild's log at the moment it failed sees
    # the same thing, rather than having to wait for the job row.
    assert "Could not detect file format for filename" in caplog.text
    assert [r.levelname for r in caplog.records] == ["WARNING"]


def test_a_failed_commands_output_is_quoted_from_the_end_and_bounded(caplog, tmp_path) -> None:
    """A tail, because `valhalla_build_tiles` writes progress for six hours and
    this text goes into an exception, a log record and the job row - and because
    what says why a command stopped is the last thing it wrote."""
    from pipeline.run import COMMAND_OUTPUT_TAIL_LINES, CommandFailed, _run_command

    script = tmp_path / "chatty-command.sh"
    script.write_text("seq 1 500 1>&2\necho 'the reason it stopped' 1>&2\nexit 1\n")

    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        with pytest.raises(CommandFailed) as caught:
            _run_command(["sh", str(script)])

    message = str(caught.value)
    assert "the reason it stopped" in message, "the end of the stream is the part kept"
    assert "\n1\n" not in message, "and the beginning of 500 progress lines is not"
    quoted = [line for line in message.splitlines() if line.strip().isdigit()]
    assert len(quoted) == COMMAND_OUTPUT_TAIL_LINES - 1, (
        "the quote is bounded by the constant that says why it is bounded"
    )
    # And the constant itself, because everything above holds for any value of
    # it. What is being rescued is the diagnosis a tool prints just before it
    # stops - osmium's "Could not detect file format for filename", curl's "The
    # requested URL returned error: 404", the merge's multiple-version warning -
    # and each of those is a line or two with a little context around it. Three
    # would cut the context off; a hundred would put a screen of progress in
    # front of every reader of an exception, a log record and a job row.
    assert COMMAND_OUTPUT_TAIL_LINES == 20


def test_the_lua_check_reads_the_script_out_of_the_config_the_build_was_given(tmp_path) -> None:
    """N-3: `mjolnir.graph_lua_name` in the config handed to
    `valhalla_build_tiles` is the instruction Valhalla was given, so it is what
    its log has to be held to.

    Against a constant in `pipeline/run.py`, the path lived in two files - here
    and in `scripts/build_valhalla_configs.py` - and the pair that had to agree
    were never compared. A generator retargeted at another script would then
    produce builds that loaded exactly what they were told to and failed
    validation against a path nothing had used since.
    """
    from pipeline.run import ValidationFailed, assert_lua_script_was_loaded

    log = "... Using LUA script: /conf/lua/graph.lua ..."
    config = tmp_path / "valhalla.json"

    config.write_text(json.dumps({"mjolnir": {"graph_lua_name": "/conf/lua/elsewhere.lua"}}))
    with pytest.raises(ValidationFailed) as caught:
        assert_lua_script_was_loaded(log, config, "standard")
    assert "/conf/lua/elsewhere.lua" in str(caught.value), "the message names what was asked for"

    # The same log against a config that names that script passes, so the
    # failure above is the comparison and not the log.
    config.write_text(json.dumps({"mjolnir": {"graph_lua_name": "/conf/lua/graph.lua"}}))
    assert_lua_script_was_loaded(log, config, "standard")


def test_the_lua_check_refuses_a_config_that_names_no_script(tmp_path) -> None:
    """A build config with no `mjolnir.graph_lua_name` was never told which
    transform to load, so there is no question to ask of its log and the answer
    is not "it passed"."""
    from pipeline.run import ValidationFailed, assert_lua_script_was_loaded

    config = tmp_path / "valhalla.json"
    config.write_text(json.dumps({"mjolnir": {"tile_dir": "/data/tiles/standard/x"}}))
    with pytest.raises(ValidationFailed, match="graph_lua_name"):
        assert_lua_script_was_loaded("Using LUA script: /conf/lua/graph.lua", config, "standard")


def test_validate_refuses_when_a_variant_produced_no_build_log(tmp_path) -> None:
    """The guard before the guards. Every per-variant check reads
    `context.build_logs[variant]`, so a variant that produced no log at all is a
    variant nothing is asked about - and iterating the logs that are there would
    have passed a rebuild in which only one variant was ever built.
    """
    from pipeline.run import ValidationFailed

    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
        tiles_dir=tmp_path / "tiles",
    )
    handlers = build_handlers(
        context, run=FakeBinaries(), fetch_elevation=fake_fetch, disk_usage=roomy_disk
    )
    context.build_logs = {
        Variant.STANDARD: LUA_LOADED_LOG,
        Variant.NO_TRAIL: LUA_LOADED_LOG,
    }

    with pytest.raises(ValidationFailed) as caught:
        handlers[Stage.VALIDATE_TILES]()

    assert "not every variant produced a build log" in str(caught.value)
    assert "'no-trail', 'standard'" in str(caught.value), "it says which it has"


def test_validate_refuses_when_a_variant_has_no_build_config(workspace, states) -> None:
    """The same guard, one field over. The elevation check reads back every
    variant's build through that variant's own config, and it iterated the
    configs that were there - so a rebuild in which two variants never got a
    config was a rebuild in which the grade of one graph stood in for three,
    and the two unchecked ones could have been built with no elevation at all.

    Run against a real, completed build so every other VALIDATE check has its
    artefacts; the only thing taken away is the other two configs.
    """
    from pipeline.run import ValidationFailed, _least_grade_across_variants

    source, root = workspace
    binaries = FakeBinaries()
    context, _ = run_pipeline(source, root, binaries=binaries, skip=NOT_SWAPPED)
    assert set(context.build_configs) == set(Variant), "the build really produced all three"

    context.build_configs = {Variant.STANDARD: context.build_configs[Variant.STANDARD]}
    handlers = build_handlers(
        context, run=binaries, fetch_elevation=fake_fetch, disk_usage=roomy_disk
    )

    with pytest.raises(ValidationFailed) as caught:
        handlers[Stage.VALIDATE_TILES]()
    # The guard's own words, not merely "a ValidationFailed came out". Skipped
    # rather than raised, the loop simply passes over the two variants it
    # cannot check and the elevation read-back below raises a few lines later,
    # which is a message about grades on a rebuild whose transform was never
    # checked at all - so a test satisfied by any refusal mentioning a build
    # config is satisfied by the guard not being there.
    message = str(caught.value)
    assert "produced a build log and no build config" in message
    assert Variant.NO_TRAIL.value in message, "and it names the variant it stopped on"

    # And the elevation read-back refuses on its own account, not only because
    # the admin-database check happens to run first and notice the same gap.
    # Left to `min()` over whatever configs were present, two variants built
    # with no elevation at all would have been validated by the third's grade.
    with pytest.raises(ValidationFailed, match="not every variant has a build config"):
        _least_grade_across_variants(context, binaries)


def test_a_missing_handler_is_refused_before_any_stage_runs() -> None:
    """Silently continuing made an omitted stage indistinguishable from a
    deliberate one. Raising when the gap is reached was better and still not
    right: the gap was the swap, after hours of building."""
    from pipeline.rebuild import StageNotImplemented

    ran: list[Stage] = []
    with pytest.raises(StageNotImplemented, match="swap"):
        run_rebuild({Stage.FETCH_EXTRACT: lambda: ran.append(Stage.FETCH_EXTRACT)})
    assert ran == [], "nothing runs until every stage is accounted for"


# --- The e-bike bar against the crossings fixture --------------------------------

EBIKE_BARRED_BRIDGE = 800
ORDINARY_BRIDGE = 801
RESTRICTED_BRIDGE = 802


def _write_ebike_bridge_extract(path: Path) -> None:
    """Two bike-legal bridge roadways, one of which bars electric bicycles.

    `electric_bicycle=no` on a roadway is what the e-bike variant is built from:
    `variants.inject` writes `bicycle=no` onto those ways, because Valhalla's
    bicycle costing is what reads the bicycle tag and there is no e-bike access
    mask to write to. The other two are controls: the same structure with no
    e-bike restriction, and one tagged `electric_bicycle=private`, which
    restricts who may ride rather than what may - the variant does not bar it,
    so nothing may be withheld on it either. A suppression that is not scoped to
    the bar shows up as the fixture's row going missing on one of them.
    """
    Path(path).unlink(missing_ok=True)  # osmium refuses to overwrite
    writer = osmium.SimpleWriter(str(path), header=extract_header())
    try:
        nodes = {
            1: (-77.045, 38.905),
            2: (-77.030, 38.905),
            3: (-77.045, 38.9060),
            4: (-77.030, 38.9060),
            5: (-77.045, 38.9070),
            6: (-77.030, 38.9070),
        }
        for node_id, (lon, lat) in nodes.items():
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=(lon, lat), tags={}, version=1)
            )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=EBIKE_BARRED_BRIDGE,
                nodes=[1, 2],
                version=1,
                tags={
                    "highway": "trunk",
                    "bridge": "yes",
                    "name": "E-bike Barred Bridge",
                    "electric_bicycle": "no",
                },
            )
        )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=ORDINARY_BRIDGE,
                nodes=[3, 4],
                version=1,
                tags={"highway": "trunk", "bridge": "yes", "name": "Ordinary Bridge"},
            )
        )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=RESTRICTED_BRIDGE,
                nodes=[5, 6],
                version=1,
                tags={
                    "highway": "trunk",
                    "bridge": "yes",
                    "name": "Restricted Bridge",
                    "electric_bicycle": "private",
                },
            )
        )
    finally:
        close_writer(writer)


def test_the_ebike_bar_is_not_granted_back_by_the_crossings_fixture(
    tmp_path, segment_schemas, states
) -> None:
    """The e-bike variant's own decision, and the one class of way the transform
    is allowed to widen.

    The variant bars this bridge by writing `bicycle=no`. The transform then
    reads the fixture's `rm:bridge_bicycle=yes` over the same extract, sees a
    roadway whose `bicycle=no` looks exactly like OSM's own tagging on a barred
    bridge, and grants `bicycle=yes` back: the variant's whole decision reverted.

    Declined here rather than in the Lua, and only here, because this loop knows
    which variant it is writing and the transform cannot: one script serves all
    three extracts, so the guard it can write reads the `electric_bicycle` tag
    and therefore declines the fixture's row on the standard and no-trail
    variants too, where no e-bike rule applies and the row should stand. Read
    back from the written PBFs, which are the only thing the tile build sees.
    """
    from pipeline.extract import read_ways

    source = install_source_extract(tmp_path, _write_ebike_bridge_extract)
    context, _ = run_pipeline(
        source,
        tmp_path,
        urban=(EBIKE_BARRED_BRIDGE, ORDINARY_BRIDGE, RESTRICTED_BRIDGE),
        legality={EBIKE_BARRED_BRIDGE: True, ORDINARY_BRIDGE: True, RESTRICTED_BRIDGE: True},
        skip=NOT_SWAPPED,
    )

    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        for control in (ORDINARY_BRIDGE, RESTRICTED_BRIDGE):
            assert tags[control].get("rm:bridge_bicycle") == "yes", (
                f"the {variant.value} variant lost a legality row on way {control}, which "
                "the e-bike bar does not cover"
            )
            assert "bicycle" not in tags[control], f"and nothing bars way {control}"
        if variant is Variant.EBIKE:
            assert "rm:bridge_bicycle" not in tags[EBIKE_BARRED_BRIDGE], (
                "the transform is handed the fixture's grant over the e-bike bar"
            )
            assert tags[EBIKE_BARRED_BRIDGE]["bicycle"] == "no", "and the bar itself is there"
        else:
            assert tags[EBIKE_BARRED_BRIDGE].get("rm:bridge_bicycle") == "yes", (
                f"the {variant.value} variant, where no e-bike rule applies, lost the "
                "fixture's row to a way tagged for a restriction it does not enforce"
            )
            assert "bicycle" not in tags[EBIKE_BARRED_BRIDGE], "and nothing bars it here"


def test_a_weekend_graph_derived_like_the_standard_one_is_refused(workspace, states) -> None:
    """OPS review, 2026-09-28: VALIDATE read the derived sentinel from the
    standard graph only, so a weekend graph that came out a copy of it (no
    car-free roads as paths) would have promoted. Its own sentinel, Sligo
    Creek Parkway, reads "separated" only on a real weekend twin."""
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(weekend_cycle_lane="none"))
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert "weekend graph" in str(caught.value.cause)
    assert "Sligo Creek" in str(caught.value.cause)


def test_a_paved_weekend_graph_derived_like_the_paved_one_is_refused(workspace, states) -> None:
    """Review of "Road Bike's weekend graph": Road Bike's weekend graph reads the weekend
    sentinel too, so one that came out a copy of the paved graph (the parkways roads with cars)
    does not promote."""
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, binaries=FakeBinaries(paved_weekend_cycle_lane="none"))
    assert caught.value.stage is Stage.VALIDATE_TILES
    assert "paved-weekend graph" in str(caught.value.cause)
    assert "Sligo Creek" in str(caught.value.cause)


# --- Agency street blocks (DC Roadway Block, Baltimore centerline) ---------------


def street_block(block_id: str, facts: dict, coordinates=None) -> dict:
    """A row of `roadway.json`: the toy road's way 100 runs (-77.02, 38.90) to
    (-76.98, 38.90), so a block along it by default."""
    return {
        "id": block_id,
        "coordinates": coordinates or [[-77.02, 38.90], [-76.98, 38.90]],
        "facts": {"agency": "dc-roadway-block", "name": "Test Road", **facts},
    }


def test_an_agency_street_block_overrides_the_ways_own_tags_at_classify(workspace, states) -> None:
    """Way 100 is a 35 mph secondary with no lane. The block says 20 mph, one lane
    each way and a protected track both ways, and the tier and rule follow the
    block, and say where each input came from."""
    source, root = workspace
    bare, _ = run_pipeline(source, root, skip=NOT_SWAPPED)
    block = street_block(
        "dc-1",
        {
            "speed_mph": {"ob": 20},
            "lanes": {"ib": 1, "ob": 1},
            "bike": {"ib": 3, "ob": 3},
            "parking_lanes": 0,
        },
    )
    with tempfile.TemporaryDirectory() as other:
        context, _ = run_pipeline(
            install_source_extract(Path(other)), Path(other), roadway=[block], skip=NOT_SWAPPED
        )
    before, after = bare.stress_by_way[100], context.stress_by_way[100]
    assert after.tier < before.tier
    assert "20 mph" in after.rule or after.rule.startswith("separated track")
    sources = dict(after.attr_sources)
    assert sources["maxspeed"] == "dc-roadway-block"
    assert sources["lanes"] == "dc-roadway-block"
    assert sources["bike"] == "dc-roadway-block"
    assert sources["parking"] == "dc-roadway-block"
    assert ("blocks", "dc-1") in after.attr_sources
    assert before.attr_sources == ()
    # The graph's own tags are not what the block changed.
    assert context.ways_by_id[100].tags["maxspeed"] == "35 mph"
    assert "cycleway:both" not in context.ways_by_id[100].tags


def test_the_facility_class_is_read_from_the_tags_the_tier_was_scored_on(workspace, states) -> None:
    """A protected track the block records is a protected facility on the map as
    well as LTS 1 in the tier; otherwise the two disagree."""
    source, root = workspace
    block = street_block("dc-1", {"bike": {"ib": 3, "ob": 3}})
    context, _ = run_pipeline(source, root, roadway=[block], skip=NOT_SWAPPED)
    assert context.facility_by_way[100] == "protected"
    unchanged, _ = run_pipeline(*_fresh_workspace(), skip=NOT_SWAPPED)
    assert unchanged.facility_by_way[100] == "none"


def _fresh_workspace():
    directory = _scratch_dir()
    return install_source_extract(directory), directory


def test_the_input_provenance_reaches_the_segment_table(workspace, states) -> None:
    source, root = workspace
    staging = settings.SEGMENT_SCHEMA_STAGING
    block = street_block("dc-1", {"speed_mph": {"ob": 25}, "way": "both"})
    run_pipeline(source, root, roadway=[block], skip=NOT_SWAPPED)
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT osm_way_id, attr_sources FROM {staging}.segment ORDER BY osm_way_id"
        )
        # A raw cursor hands jsonb back as text.
        stored = {
            way: (json.loads(sources) if sources else None) for way, sources in cursor.fetchall()
        }
    assert stored[100]["maxspeed"] == "dc-roadway-block"
    assert stored[100]["lanes"] == "default"
    assert stored[100]["blocks"] == ["dc-1"]
    # A way no block reached carries no provenance rather than an empty object.
    assert stored[200] is None


def pci_block(block_id: str, pci: float, surveyed: str = "2026-02-27") -> dict:
    """A row of `pavement.json` along the toy road's way 100 (DC-PCI)."""
    return {
        "id": block_id,
        "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
        "pci": pci,
        "name": "TEST ROAD",
        "surveyed": surveyed,
    }


def test_a_poor_pci_reaches_the_graph_as_its_band(workspace, states, monkeypatch) -> None:
    """DDOT's PCI under 55 on a street reaches the variant extract as `rm:pci=poor`,
    which lua/routemaker_remap.lua prices as the compacted class, and the
    per-way report records it (once the owner has confirmed the licence)."""
    from pipeline.extract import read_ways
    from pipeline.run import DISCREPANCY_REPORT_DIR, PAVEMENT_REPORT_NAME
    from routemaker import pavement

    monkeypatch.setattr(pavement, "LICENCE_CONFIRMED", True)
    source, root = workspace
    context, _ = run_pipeline(source, root, pavement=[pci_block("p-1", 41.5)], skip=NOT_SWAPPED)
    assert context.pci_by_way[100].applied == "poor"
    tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}
    assert tags[100]["rm:pci"] == "poor"
    assert all("rm:pci" not in t for way_id, t in tags.items() if way_id != 100)
    report = (context.work_dir / DISCREPANCY_REPORT_DIR / PAVEMENT_REPORT_NAME).read_text()
    assert "\n100,41.5,poor,pci,2026-02-27,p-1\n" in report


def test_a_traffic_estimate_reaches_its_own_column_and_changes_nothing_else(
    workspace, states, monkeypatch
) -> None:
    """An HPMS line along the toy road's way 100 (`pipeline.traffic_estimates`) is written to
    `volume_estimate`, never `volume_aadt`; every other column of the table and the graph's tags
    are the same with it, without it, and where the estimate fails."""
    import gzip

    from pipeline import traffic_estimates
    from pipeline.extract import read_ways
    from routemaker import hpms

    staging = settings.SEGMENT_SCHEMA_STAGING

    def built(source, root):
        context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT osm_way_id, volume_estimate, volume_aadt FROM {staging}.segment"
            )
            stored = {way: (value, count) for way, value, count in cursor.fetchall()}
            cursor.execute(
                f"SELECT (to_jsonb(s) - 'id' - 'volume_estimate')::text FROM {staging}.segment s "
                "ORDER BY osm_way_id, ordinal"
            )
            rest = cursor.fetchall()
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}
        return stored, rest, tags

    source, root = workspace
    (root / "reference").mkdir(exist_ok=True)
    line = {
        "id": "hpms-0", "state": 11, "aadt": 7000, "year": 2023, "class": 5, "name": "TEST ROAD",
        "ref": None, "average": False, "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
    }  # fmt: skip
    with gzip.open(root / "reference" / hpms.FILE_NAME, "wt") as out:
        out.write(json.dumps(line) + "\n")
    stored, rest, tags = built(source, root)
    value, count = stored[100]
    assert json.loads(value) == {"aadt": 7000, "source": "hpms", "year": 2023}
    assert count is None

    without, rest_without, tags_without = built(*_fresh_workspace())
    assert all(value is None for value, _count in without.values())
    assert (rest_without, tags_without) == (rest, tags)

    def broken(*_args, **_kwargs):
        raise RuntimeError("no estimates")

    monkeypatch.setattr(traffic_estimates, "make", broken)
    failed, rest_failed, _tags = built(*_fresh_workspace())
    assert all(value is None for value, _count in failed.values()) and rest_failed == rest


def test_a_ddot_bus_lane_reaches_the_segment_table_and_nothing_else(workspace, states) -> None:
    """DDOT's bus lane record along the toy road's way 100 (`pipeline.bus_lanes`) is written to
    its row's `ddot_bus_lane` for the road panel and the raters, with what OSM maps there; the
    level and the graph are the same as without it."""
    from pipeline.extract import read_ways

    source, root = workspace
    staging = settings.SEGMENT_SCHEMA_STAGING
    lane = {
        "id": "bus-lane-1",
        "corridor": "TEST ROAD",
        "extents": "A St to B St",
        "hours": "7 am - 7 pm; Mon - Sat",
        "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
    }
    context, _ = run_pipeline(source, root, bus_lanes=[lane], skip=NOT_SWAPPED)
    assert set(context.bus_lane_by_way) == {100}
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT osm_way_id, ddot_bus_lane, stress_tier FROM {staging}.segment "
            "ORDER BY osm_way_id, ordinal"
        )
        rows = cursor.fetchall()
    stored = {way: json.loads(value) if isinstance(value, str) else value for way, value, _ in rows}
    assert stored[100] == {
        "lanes": [
            {
                "corridor": "TEST ROAD",
                "extents": "A St to B St",
                "hours": lane["hours"],
                "direction": None,
            }
        ],
        "bikes": "yes",
        "osm": "none",
    }
    assert all(value is None for way, value in stored.items() if way != 100)
    tiers = [(way, tier) for way, _, tier in rows]
    tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))}

    without, _ = run_pipeline(*_fresh_workspace(), skip=NOT_SWAPPED)
    assert without.bus_lane_by_way == {}
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT osm_way_id, stress_tier FROM {staging}.segment ORDER BY osm_way_id, ordinal"
        )
        assert cursor.fetchall() == tiers
    assert {w.osm_id: w.tags for w in read_ways(without.variant_pbf(Variant.STANDARD))} == tags


def test_without_pci_blocks_the_rebuild_warns_and_tags_nothing(workspace, states, caplog) -> None:
    from pipeline.extract import read_ways

    source, root = workspace
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)
    assert "pavement.json" in caplog.text
    assert context.pci_by_way == {}
    tags = [w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))]
    assert all("rm:pci" not in t for t in tags)


def test_an_installed_pci_file_is_not_read_until_the_licence_is_confirmed(
    workspace, states, caplog, monkeypatch
) -> None:
    """The guard (DC-PCI): while `pavement.LICENCE_CONFIRMED` is False an installed
    `pavement.json` changes nothing in the graph. The owner confirmed the licence on
    2026-10-16, so the shipped value is True."""
    from pipeline.extract import read_ways
    from routemaker import pavement

    assert pavement.LICENCE_CONFIRMED is True
    monkeypatch.setattr(pavement, "LICENCE_CONFIRMED", False)
    source, root = workspace
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        context, _ = run_pipeline(source, root, pavement=[pci_block("p-1", 41.5)], skip=NOT_SWAPPED)
    assert "installed but not read" in caplog.text
    assert context.pci_by_way == {}
    tags = [w.tags for w in read_ways(context.variant_pbf(Variant.STANDARD))]
    assert all("rm:pci" not in t for t in tags)


def test_without_street_blocks_the_rebuild_warns_and_classifies_from_osm(
    workspace, states, caplog
) -> None:
    source, root = workspace
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)
    assert "roadway.json" in caplog.text
    assert context.road_facts_by_way == {}
    assert all(result.attr_sources == () for result in context.stress_by_way.values())


def test_a_block_count_ranks_below_the_districts_own_count_layer(workspace, states) -> None:
    """DDOT's 2024 counts are the newer survey; the inventory's 2020 AADT fills
    where no count layer reached, and loses where one did."""
    source, root = workspace
    block = street_block("dc-1", {"aadt": 4000, "aadt_year": 2020})
    context, _ = run_pipeline(source, root, roadway=[block], skip=NOT_SWAPPED)
    match = context.aadt_by_way[100]
    assert (match.aadt, match.source, match.agency, match.year) == (
        4000,
        "inventory",
        "dc-roadway-block",
        2020,
    )
    assert context.stress_by_way[100].volume_source == "dc-roadway-block"

    ddot = {
        "id": "ddot-1",
        "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
        "aadt": 9100,
        "source": "locality",
        "agency": "ddot",
        "year": 2024,
    }
    with tempfile.TemporaryDirectory() as other:
        both, _ = run_pipeline(
            install_source_extract(Path(other)),
            Path(other),
            roadway=[block],
            volume=[ddot],
            skip=NOT_SWAPPED,
        )
    assert (both.aadt_by_way[100].aadt, both.aadt_by_way[100].agency) == (9100, "ddot")
    # Review r1, blocker 2: the provenance names the count the classifier read, not
    # the block that also had one.
    assert dict(context.stress_by_way[100].attr_sources)["aadt"] == "dc-roadway-block"
    assert dict(both.stress_by_way[100].attr_sources)["aadt"] == "ddot"


def test_a_trail_does_not_take_a_streets_speed(workspace, states) -> None:
    """Way 200 is the toy trail; a block drawn along it must not reach it."""
    source, root = workspace
    block = street_block(
        "dc-trail", {"speed_mph": {"ob": 30}}, coordinates=[[-77.04, 38.91], [-77.03, 38.91]]
    )
    context, _ = run_pipeline(source, root, roadway=[block], skip=NOT_SWAPPED)
    assert 200 not in context.road_facts_by_way


def test_the_parking_lane_width_reaches_the_bike_lane_criterion(workspace, states) -> None:
    """Furth measures a lane beside parking by its reach, the lane plus the parking
    lane (15 ft, MTI 11-19 Table 2): a 7.5 ft lane the block records beside eight
    feet of parking passes, and the same block without the parking width is read
    against the lane alone. M36 (review r1): the width reaches the classifier in
    metres, not feet."""
    source, root = workspace
    lane = {
        "speed_mph": {"ob": 25},
        "lanes": {"ib": 1, "ob": 1},
        "bike": {"ib": 1, "ob": 1},
        "bike_width_ft": 7.5,
        "bike_beside_parking": ["ib", "ob"],
        "parking_lanes": 2,
    }
    with_width, _ = run_pipeline(
        source,
        root,
        roadway=[street_block("dc-1", {**lane, "parking_width_ft": 8.0})],
        skip=NOT_SWAPPED,
    )
    with tempfile.TemporaryDirectory() as other:
        without, _ = run_pipeline(
            install_source_extract(Path(other)),
            Path(other),
            roadway=[street_block("dc-1", lane)],
            skip=NOT_SWAPPED,
        )
    assert int(with_width.stress_by_way[100].tier) < int(without.stress_by_way[100].tier)
    assert "adequate width" in with_width.stress_by_way[100].rule
    # A five-foot lane beside eight feet of parking is a 13 ft reach, a door zone.
    # Eight feet read as eight metres would clear the 15 ft criterion twice over.
    with tempfile.TemporaryDirectory() as other:
        narrow, _ = run_pipeline(
            install_source_extract(Path(other)),
            Path(other),
            roadway=[street_block("dc-1", {**lane, "bike_width_ft": 5.0, "parking_width_ft": 8.0})],
            skip=NOT_SWAPPED,
        )
    assert "narrow" in narrow.stress_by_way[100].rule


def test_the_rebuild_logs_what_the_street_blocks_reached(workspace, states, caplog) -> None:
    source, root = workspace
    with caplog.at_level(logging.INFO, logger="pipeline.run"):
        run_pipeline(
            source,
            root,
            roadway=[street_block("dc-1", {"speed_mph": {"ob": 25}, "way": "both"})],
            skip=NOT_SWAPPED,
        )
    assert (
        "agency street blocks: 1 of 1 blocks matched ways (dc-roadway-block 1), 1 ways matched"
        in caplog.text
    )
    assert "agency street blocks classified 1 ways" in caplog.text


def _all_in_the_district(monkeypatch) -> None:
    """Way 100's middle vertex is in the toy Virginia; the report is the District's."""
    from pipeline import states as states_module

    monkeypatch.setattr(
        states_module,
        "way_states",
        lambda ways, polygons, required=None: dict.fromkeys((way.osm_id for way in ways), "DC"),
    )


def test_each_rebuild_writes_the_dc_osm_discrepancy_report(
    workspace, states, caplog, monkeypatch
) -> None:
    """OWNER-DECISIONS 191, "Each rebuild produces a DC-vs-OSM discrepancy report
    for the owner" (review r3: it was regenerated by hand). Way 100 is posted 35
    mph; the block says 20."""
    _all_in_the_district(monkeypatch)
    source, root = workspace
    block = street_block("dc-1", {"speed_mph": {"ob": 20}, "way": "both"})
    with caplog.at_level(logging.INFO, logger="pipeline.run"):
        context, _ = run_pipeline(source, root, roadway=[block], skip=NOT_SWAPPED)
    reports = context.work_dir / "reports"
    text = (reports / "dc-osm-discrepancies.md").read_text()
    assert "Written by the rebuild" in text
    with (reports / "dc-osm-discrepancies.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert [(r["type"], r["osm_way_id"], r["osm_value"], r["dc_value"]) for r in rows] == [
        ("speed", "100", "35 mph", "20 mph")
    ]
    assert rows[0]["applied"] == "1"
    assert "DC-against-OSM discrepancy report: 1 items on 1 ways" in caplog.text
    assert rows[0]["tier_with_dc"] == str(int(context.stress_by_way[100].tier))


def test_the_report_s_osm_only_tier_takes_no_block_count(states, monkeypatch) -> None:
    """The report's "tier with OSM's tags alone" is the tier the rebuild gives the
    way with no block: a block's count (the inventory's) is the District's
    record, not OSM's, and at 30,000 a day it moves this street from LTS 2 to 3."""
    _all_in_the_district(monkeypatch)
    tags = {"maxspeed": "25 mph", "lanes": "2"}

    def extract() -> Path:
        return install_source_extract(
            _scratch_dir(),
            build=build_one_road_extract,
            highway="residential",
            name="Test Road",
            extra=tags,
        )

    block = street_block(
        "dc-1", {"speed_mph": {"ob": 20}, "way": "both", "aadt": 30000, "aadt_year": 2020}
    )
    clipped = extract()
    context, _ = run_pipeline(clipped, clipped.parent, roadway=[block], skip=NOT_SWAPPED)
    assert context.aadt_by_way[100].source == "inventory"
    plain = extract()
    bare, _ = run_pipeline(plain, plain.parent, skip=NOT_SWAPPED)
    with (context.work_dir / "reports" / "dc-osm-discrepancies.csv").open() as handle:
        speed = next(r for r in csv.DictReader(handle) if r["type"] == "speed")
    assert speed["tier_osm_only"] == str(int(bare.stress_by_way[100].tier))
    # The count would have moved it, so the test can tell.
    counted = classify(
        {"highway": "residential", **tags},
        aadt=30000,
        aadt_source="dc-roadway-block",
        aadt_year=2020,
        jurisdiction="DC",
    )
    assert int(counted.tier) != int(bare.stress_by_way[100].tier)


def _one_road(highway: str = "residential", name: str = "Test Road", **tags) -> Path:
    return install_source_extract(
        _scratch_dir(),
        build=build_one_road_extract,
        highway=highway,
        name=name,
        extra=tags,
    )


def test_a_rebuild_flags_a_dc_way_osm_edited_after_the_record_and_keeps_the_record(
    states, caplog, monkeypatch
) -> None:
    """Hunt D6; the owner, 2026-11-08: "If there's a newer OSM rating, then on a rebuild
    it should flag it and I can make the call." Way 100, posted 35 mph in OSM and last
    edited after the record's date, keeps the block's 20 mph and is listed for the owner,
    with its edit date only and a fingerprinted stress row; the same way edited before it
    is not. Once the owner's stress row for it is approved, the list (written after the
    approved rows are read) has it as decided, not open."""
    from core.models import Override as Row
    from pipeline import dc_osm_newer
    from routemaker import agency_roads

    _all_in_the_district(monkeypatch)
    block = street_block("dc-1", {"speed_mph": {"ob": 20}, "way": "both"})
    after = datetime.datetime(2026, 11, 1, 15, 30, tzinfo=datetime.UTC)
    before = datetime.datetime(2026, 9, 1, 15, 30, tzinfo=datetime.UTC)
    assert before.date() < agency_roads.DC_RECORD_AS_OF < after.date()
    listed = {}
    for case, edited in (("after", after), ("before", before), ("decided", after)):
        if case == "decided":
            Row.objects.create(
                kind="stress", osm_way_id=100, reason="r", evidence="e", approved=True,
                value=json.loads(listed["after"][0]["take_osm_override"])["value"],
            )  # fmt: skip
        extract = install_source_extract(
            _scratch_dir(),
            build=build_one_road_extract,
            highway="residential",
            name="Test Road",
            extra={"maxspeed": "35 mph"},
            edited=edited,
        )
        with caplog.at_level(logging.INFO, logger="pipeline.run"):
            context, _ = run_pipeline(extract, extract.parent, roadway=[block], skip=NOT_SWAPPED)
        assert context.class_tags_by_way[100]["maxspeed"] == "20 mph"
        reports = context.work_dir / "reports"
        with (reports / dc_osm_newer.CSV_NAME).open() as handle:
            listed[case] = list(csv.DictReader(handle))
    [flag] = listed["after"]
    assert (flag["status"], flag["osm_way_id"], flag["street"], flag["osm_edited"]) == (
        dc_osm_newer.OPEN,
        "100",
        "Test Road",
        "2026-11-01",
    )
    assert (flag["dc_applies"], flag["osm_says"]) == ("20 mph", "35 mph")
    suggested = json.loads(flag["take_osm_override"])
    assert suggested["osm_way_id"] == 100 and suggested["fingerprint"]["name"] == "Test Road"
    assert listed["before"] == []
    [decided] = listed["decided"]
    assert decided["status"] == dc_osm_newer.TOOK_OSM
    assert "way-100-osm-newer" in decided["decided"]
    assert "for the owner's call: 1 open, 0 decided" in caplog.text
    assert "for the owner's call: 0 open, 1 decided" in caplog.text


def _report_rows(context) -> list[dict]:
    with (context.work_dir / "reports" / "dc-osm-discrepancies.csv").open() as handle:
        return list(csv.DictReader(handle))


def test_the_report_s_osm_only_tier_reads_the_divided_road_flag(states, monkeypatch) -> None:
    """G9 of the gate review: the "tier with OSM's tags alone" is the rebuild's
    tier with no block, and on a carriageway of a divided road that is read as
    the two-way road it is, not a one-way street (item 109)."""
    from routemaker import divided

    _all_in_the_district(monkeypatch)
    monkeypatch.setattr(divided, "carriageways", lambda ways: {100})
    tags = {"oneway": "yes", "lanes": "2", "maxspeed": "25 mph"}
    block = street_block("dc-1", {"speed_mph": {"ob": 20}, "way": "both"})
    clipped = _one_road(**tags)
    context, _ = run_pipeline(clipped, clipped.parent, roadway=[block], skip=NOT_SWAPPED)
    plain = _one_road(**tags)
    bare, _ = run_pipeline(plain, plain.parent, skip=NOT_SWAPPED)
    speed = next(r for r in _report_rows(context) if r["type"] == "speed")
    assert speed["tier_osm_only"] == str(int(bare.stress_by_way[100].tier))
    # The flag moves this street's tier, so the test can tell.
    osm = {"highway": "residential", **tags}
    assert int(classify(osm, jurisdiction="DC", urban=True).tier) != int(
        bare.stress_by_way[100].tier
    )


def test_the_report_s_osm_only_tier_reads_the_curated_speed(tmp_path, states, monkeypatch) -> None:
    """G10 of the gate review: an unposted way's curated speed limit (OWNER-
    DECISIONS 131) is part of what the rebuild classifies it with before any
    block, so the report's OSM-only tier reads it too."""
    from routemaker import speed_corrections

    _all_in_the_district(monkeypatch)
    speeds = tmp_path / "speed"
    speeds.mkdir()
    row = {"osm_way_id": 100, "maxspeed": "35 mph", "reason": "test", "evidence": "test"}
    (speeds / "test.json").write_text(json.dumps({"version": 1, "rows": [row]}))
    monkeypatch.setattr(speed_corrections, "SPEED_DIR", speeds)
    block = street_block("dc-1", {"lanes": {"ib": 2, "ob": 2}, "way": "both"})
    clipped = _one_road(lanes="2")
    context, _ = run_pipeline(clipped, clipped.parent, roadway=[block], skip=NOT_SWAPPED)
    plain = _one_road(lanes="2")
    bare, _ = run_pipeline(plain, plain.parent, skip=NOT_SWAPPED)
    assert bare.speed_corrected == {100}
    lanes = next(r for r in _report_rows(context) if r["type"] == "lanes")
    assert lanes["tier_osm_only"] == str(int(bare.stress_by_way[100].tier))
    unposted = {"highway": "residential", "lanes": "2"}
    assert int(classify(unposted, jurisdiction="DC", urban=True).tier) != int(
        bare.stress_by_way[100].tier
    )


def test_the_report_makes_no_row_for_a_way_that_is_not_a_road(states, monkeypatch) -> None:
    """G11 of the gate review: a way under construction takes its block (only a
    proposed one does not), and the report, like `data_before_after.py`, makes
    no row for it (`discrepancies.NOT_ROADS`)."""
    _all_in_the_district(monkeypatch)
    block = street_block("dc-1", {"speed_mph": {"ob": 20}, "way": "both"})
    clipped = _one_road("construction", maxspeed="35 mph")
    context, _ = run_pipeline(clipped, clipped.parent, roadway=[block], skip=NOT_SWAPPED)
    assert 100 in context.road_facts_by_way
    assert _report_rows(context) == []
    road = _one_road("residential", maxspeed="35 mph")
    context, _ = run_pipeline(road, road.parent, roadway=[block], skip=NOT_SWAPPED)
    assert [r["osm_way_id"] for r in _report_rows(context)] == ["100"]


CANAL_KEY = "4f9821f03241db278696e8732dc5c2a7"


def test_the_rebuild_warns_of_an_owner_s_block_correction_it_cannot_find(
    states, caplog, monkeypatch
) -> None:
    """Gate review, should-fix 1: the owner's correction names DC's block by its
    BLOCKKEY; a reinstalled layer without it, or without the block, would
    silently give Canal Road back DC's 20 mph. The rebuild says so, like the
    curated speed limits it could not apply; where the block is installed under
    any id, its speed is withheld and nothing is said of it."""
    _all_in_the_district(monkeypatch)
    canal = {"speed_mph": {"ob": 20}, "way": "both", "name": "CANAL RD NW"}
    keyless = street_block("dc-4633425-0", canal)
    road = _one_road("trunk", name="Canal Road Northwest", maxspeed="35 mph")
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        context, _ = run_pipeline(road, road.parent, roadway=[keyless], skip=NOT_SWAPPED)
    warned = [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and "block correction not applied" in r.getMessage()
    ]
    assert any(
        f"block {CANAL_KEY} (CANAL RD NW) is not among the installed agency street blocks" in m
        for m in warned
    )
    assert dict(context.stress_by_way[100].attr_sources)["maxspeed"] == "dc-roadway-block"

    caplog.clear()
    renumbered = street_block("dc-7777777-0", {**canal, "block_key": CANAL_KEY})
    road = _one_road("trunk", name="Canal Road Northwest", maxspeed="35 mph")
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        context, _ = run_pipeline(road, road.parent, roadway=[renumbered], skip=NOT_SWAPPED)
    assert CANAL_KEY not in caplog.text
    assert dict(context.stress_by_way[100].attr_sources)["maxspeed"] == "osm"
    assert context.road_facts_by_way[100].speed_withheld_mph == 20


def test_a_discrepancy_report_that_fails_never_fails_the_rebuild(
    workspace, states, caplog, monkeypatch
) -> None:
    from pipeline import discrepancies

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(discrepancies, "write_report", broken)
    _all_in_the_district(monkeypatch)
    source, root = workspace
    block = street_block("dc-1", {"speed_mph": {"ob": 20}, "way": "both"})
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        context, _ = run_pipeline(source, root, roadway=[block], skip=NOT_SWAPPED)
    assert "discrepancy report not written" in caplog.text
    assert context.stress_by_way[100].attr_sources


def build_one_road_extract(
    path: Path,
    *,
    highway: str,
    name: str = "Frontage Road",
    extra: dict | None = None,
    edited: datetime.datetime | None = None,
) -> None:
    """The toy extract with way 100 of the class and name given, last edited at
    `edited` (no timestamp where None). Everything else is the toy's, because the
    rebuild refuses a region with no way in a state."""
    Path(path).unlink(missing_ok=True)
    writer = osmium.SimpleWriter(str(path), header=extract_header())
    try:
        nodes = {
            1: (-77.02, 38.90),
            2: (-76.98, 38.90),
            3: (-77.04, 38.91),
            4: (-77.03, 38.91),
            5: (-77.045, 38.92),
            6: (-77.035, 38.92),
        }
        for node_id, (lon, lat) in nodes.items():
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=(lon, lat), tags={}, version=1)
            )
        tags = {"highway": highway, **({"name": name} if name else {}), **(extra or {})}
        stamp = {"timestamp": edited} if edited else {}
        writer.add_way(osmium.osm.mutable.Way(id=100, nodes=[1, 2], version=1, tags=tags, **stamp))
        for way_id, way_nodes, way_tags in (
            (200, [3, 4], {"highway": "cycleway", "name": "Test Trail"}),
            (300, [5, 6], {"highway": "track", "surface": "gravel"}),
            (400, [3, 4], {"highway": "path"}),
            (500, [5, 6], {"highway": "trunk", "bridge": "yes", "name": "Sidepath Bridge"}),
        ):
            writer.add_way(
                osmium.osm.mutable.Way(id=way_id, nodes=way_nodes, version=1, tags=way_tags)
            )
    finally:
        close_writer(writer)


@pytest.mark.parametrize(
    ("highway", "reaches"),
    [
        ("residential", False),
        ("tertiary", False),
        # Review r1: primary and secondary roads took a neighbour's block when they
        # were free of the veto (North Capitol Street, Clermont Drive's).
        ("primary", False),
        ("secondary", False),
        ("service", False),
        ("motorway", True),
        ("trunk", True),
        # Review r2: a freeway-class way takes a differently named block only where
        # the block is itself a freeway (Canal Road NW took M Street NW's).
        ("motorway-arterial", False),
        ("trunk-arterial", False),
    ],
)
def test_a_frontage_road_does_not_take_the_arterial_beside_it_but_a_freeway_may(
    highway, reaches, workspace, states
) -> None:
    """36th Place NE lies beside New York Avenue and took its 45 mph, three lanes
    and count (LTS 1 to LTS 4). A way whose name is a different street's is vetoed
    unless it is of a class agencies and OSM name differently - an interstate is
    'Anacostia Freeway' to OSM and 'INTERSTATE 295' to DC - and the block is a
    freeway by DC's functional class."""
    _source, root = workspace
    highway, _, arterial = highway.partition("-")
    clipped = install_source_extract(_scratch_dir(), build=build_one_road_extract, highway=highway)
    block = street_block("dc-1", {"speed_mph": {"ob": 45}, "lanes": {"ib": 3, "ob": 3}})
    block["facts"]["name"] = "NEW YORK AVE NE"
    block["facts"]["functional_class"] = "3" if arterial else "1"
    context, _ = run_pipeline(clipped, clipped.parent, roadway=[block], skip=NOT_SWAPPED)
    assert (100 in context.road_facts_by_way) is reaches


def test_a_way_with_no_name_is_not_vetoed(workspace, states) -> None:
    """Nothing contradicts it: a block with a name and a way with none match on
    geometry, as a way and a block with the same name do."""
    clipped = install_source_extract(
        _scratch_dir(), build=build_one_road_extract, highway="residential", name=""
    )
    block = street_block("dc-1", {"speed_mph": {"ob": 25}})
    context, _ = run_pipeline(clipped, clipped.parent, roadway=[block], skip=NOT_SWAPPED)
    assert 100 in context.road_facts_by_way


def test_an_unnamed_service_way_does_not_take_the_street_beside_it(workspace, states) -> None:
    """M38 (review r1): the rebuild requires a service way's name to agree, so a
    parking aisle or alley beside a street keeps its own tags (Baltimore's unnamed
    service ways took 118 mi of the street's 25 mph without it). An unnamed
    residential way, which the requirement does not cover, still matches."""
    block = street_block("dc-1", {"speed_mph": {"ob": 25}})
    service = install_source_extract(
        _scratch_dir(), build=build_one_road_extract, highway="service", name=""
    )
    context, _ = run_pipeline(service, service.parent, roadway=[block], skip=NOT_SWAPPED)
    assert 100 not in context.road_facts_by_way


def test_a_track_osm_maps_as_its_own_way_is_never_written_onto_the_road(workspace, states) -> None:
    """Review r1, blocker 1: the block's protected lane is the separate way OSM maps
    beside the road. Writing it onto the road rated the motor lanes LTS 1 (15th
    Street NW) and drew the carriageway as a track."""
    clipped = install_source_extract(
        _scratch_dir(),
        build=build_one_road_extract,
        highway="primary",
        name="Test Road",
        extra={"maxspeed": "30 mph", "lanes": "4", "cycleway:left": "separate"},
    )
    block = street_block("dc-1", {"bike": {"ib": 3, "ob": 3}, "lanes": {"ib": 2, "ob": 2}})
    context, _ = run_pipeline(clipped, clipped.parent, roadway=[block], skip=NOT_SWAPPED)
    assert 100 in context.road_facts_by_way
    read = context.class_tags_by_way[100]
    assert read["cycleway:left"] == "separate"
    assert "track" not in {v for k, v in read.items() if k.startswith("cycleway")}
    assert dict(context.stress_by_way[100].attr_sources)["bike"] == "osm"
    assert int(context.stress_by_way[100].tier) > 1
    assert context.facility_by_way[100] != "protected"


def test_the_no_trail_graph_closes_contraflow_and_nothing_else_moves(workspace) -> None:
    """Owner, 2026-10-02 (items 192, 193): the no-trail graph, which Mass Ride and
    every ride with trails off use, has no contraflow; the standard, weekend and
    e-bike graphs keep it, so a Group Ride with trails on may use it.

    And the closure is only the routing tags: the stress tier and the facility
    class every variant carries, and the segment table's rows (what the tiles and
    the map layers read), are the same for the one-way whether its contraflow is
    open or closed."""
    from pipeline.extract import read_ways

    root = _scratch_dir()
    try:
        source = install_source_extract(root, build_contraflow_extract)
        ids = (CONTRAFLOW_ONE_WAY_ID, CONTRAFLOW_TWO_WAY_ID, CONTRAFLOW_ROUNDABOUT_ID)
        context, _ = run_pipeline(source, root, urban=ids, skip=NOT_SWAPPED)

        tags = {
            variant: {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
            for variant in Variant
        }
        one_way = CONTRAFLOW_ONE_WAY_ID
        for variant in (Variant.STANDARD, Variant.WEEKEND, Variant.EBIKE):
            assert tags[variant][one_way]["oneway:bicycle"] == "no", variant.value
            assert tags[variant][one_way]["cycleway:left"] == "lane", variant.value
        closed = tags[Variant.NO_TRAIL][one_way]
        assert closed["oneway:bicycle"] == "yes"
        assert closed["cycleway:left"] == "no"
        assert closed["cycleway:right"] == "shared_lane"

        # A two-way street is the same on every variant, `opposite_lane` and all.
        for variant in Variant:
            assert tags[variant][CONTRAFLOW_TWO_WAY_ID]["cycleway:left"] == "opposite_lane"
            assert tags[variant][CONTRAFLOW_TWO_WAY_ID]["oneway:bicycle"] == "no"
            # Review RL-5: the bare `maxspeed=25` reaches every variant's extract, the
            # one the router is built from, as the mph the classifier read it as.
            assert tags[variant][CONTRAFLOW_TWO_WAY_ID]["maxspeed"] == "25 mph", variant.value
        # A roundabout is one-way whatever it says.
        assert tags[Variant.STANDARD][CONTRAFLOW_ROUNDABOUT_ID]["cycleway:left"] == "opposite_lane"
        assert tags[Variant.NO_TRAIL][CONTRAFLOW_ROUNDABOUT_ID]["cycleway:left"] == "no"

        # Stress and facility: one answer, from the way's own tags, on every variant.
        # The lane runs against the traffic only (`cycleway:left:oneway=-1`), so the
        # rider with the traffic has none (review RL-2), as with `opposite_lane`.
        tiers = {variant: way_tags[one_way]["rm:stress_tier"] for variant, way_tags in tags.items()}
        assert len(set(tiers.values())) == 1, tiers
        assert int(tiers[Variant.STANDARD]) == int(context.stress_by_way[one_way].tier)
        assert context.facility_by_way[one_way] == "none"
        for variant in (Variant.STANDARD, Variant.WEEKEND, Variant.EBIKE):
            assert tags[variant][one_way]["rm:facility"] == "none", variant.value
        assert tags[Variant.NO_TRAIL][one_way]["rm:facility_neutral"] == "yes"

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT DISTINCT osm_way_id, facility, facility_shown, bike_space, stress_tier "
                f"FROM {context.staging_schema}.segment WHERE osm_way_id = %s",
                [one_way],
            )
            # The map draws the contraflow lane (`facility_shown`, one direction
            # only); the routing price above stays on the rider with the traffic.
            assert cursor.fetchall() == [
                (one_way, "none", "lane", "sharrows", int(context.stress_by_way[one_way].tier))
            ]
    finally:
        shutil.rmtree(root, ignore_errors=True)


# --- The District's direction in the graph (OWNER-DECISIONS 216) -----------------


def _segment_traits(schema: str) -> dict[int, tuple]:
    """(road_speed_mph, road_lanes, road_oneway, attr_sources) per way, as staged."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT osm_way_id, road_speed_mph, road_lanes, road_oneway, "
            f"attr_sources::text FROM {schema}.segment ORDER BY osm_way_id"
        )
        rows = cursor.fetchall()
    traits: dict[int, tuple] = {}
    for way, speed, lanes, oneway, sources in rows:
        assert way not in traits, f"way {way} has segments that disagree"
        traits[way] = (speed, lanes, oneway, json.loads(sources) if sources else None)
    return traits


def _graph_tags(context) -> dict:
    from pipeline.extract import read_ways

    return {
        variant: {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        for variant in Variant
    }


def _assert_graph_and_traits_agree(context, graph) -> None:
    """By construction: on every way, the routing graph is one-way exactly where
    the tags the classifier read are (the District's one-way decided for both at
    once), `road_oneway` is never true on a way the graph has two-way, and
    `road_lanes` is the lanes a direction of the graph's road (correctness
    review, blocker 1)."""
    from pipeline.variants import is_motor_oneway
    from routemaker import divided
    from routemaker.tags import is_oneway, lanes_per_direction

    traits = _segment_traits(context.staging_schema)
    carriageways = divided.carriageways(context.ways)
    for way in context.ways:
        read = context.class_tags_by_way.get(way.osm_id, way.tags)
        for variant in (Variant.STANDARD, Variant.WEEKEND, Variant.EBIKE):
            routed = graph[variant][way.osm_id]
            assert is_motor_oneway(routed) == is_motor_oneway(read), (way.osm_id, variant)
            assert routed.get("oneway") == read.get("oneway") or (
                "oneway" not in read and routed.get("junction") == read.get("junction")
            ), (way.osm_id, variant)
        # The no-trail graph (OWNER-DECISIONS 246): one-way where either the
        # District or OSM says so, two-way only where both do; what it drops (a
        # trail) it has no direction for.
        mass = graph[Variant.NO_TRAIL].get(way.osm_id)
        if mass is not None:
            assert is_motor_oneway(mass) == (
                is_motor_oneway(read) or is_motor_oneway(way.source_tags)
            ), (way.osm_id, "no-trail")
        speed, lanes, oneway, _sources = traits[way.osm_id]
        stress = context.stress_by_way[way.osm_id]
        assert (speed, lanes, oneway) == (
            None if stress.speed_mph is None else round(stress.speed_mph),
            stress.lanes,
            stress.graph_oneway,
        ), way.osm_id
        if oneway is not None:
            # `road_oneway` is the solo graphs' direction, carriageways included
            # (correctness re-check of 2b0cf00, blocker 1): the junction model
            # reads a divided road's carriageway as the one-way road it is.
            if oneway:
                assert is_motor_oneway(graph[Variant.STANDARD][way.osm_id]), way.osm_id
            # One reading of one-way (OWNER-DECISIONS 228): the row is one-way
            # exactly where the tags read say so, a roundabout no block reached
            # included. A trail has no road traits.
            assert oneway == is_oneway(read), way.osm_id
            # Item 109's relief reading is the classifier's alone: a carriageway
            # is not a one-way street for the tier.
            assert stress.oneway == (is_oneway(read) and way.osm_id not in carriageways), way.osm_id
        if lanes is not None:
            assert lanes == lanes_per_direction(read), way.osm_id


def _district_road(states_patch, monkeypatch, block, **tags):
    _all_in_the_district(monkeypatch)
    road = _one_road("secondary", name="Test Road", **tags)
    context, _ = run_pipeline(road, road.parent, roadway=[block], skip=NOT_SWAPPED)
    return context, _graph_tags(context)


def test_a_district_one_way_record_is_every_graph_s_direction(states, monkeypatch) -> None:
    """Row B: OSM tags way 100 two-way with two lanes each way; the District
    records it one-way, three lanes, with the line. Every variant's extract is
    one-way that way, with no contraflow (OSM's lane each side would open the
    reverse on a one-way); the classifier read the same; and the segment row
    says so (correctness review, blocker 1: `road_oneway` True while both graphs
    were two-way)."""
    block = street_block(
        "dc-1", {"way": "one", "oneway_with": True, "lanes": {"ob": 3}, "speed_mph": {"ob": 20}}
    )
    context, graph = _district_road(
        states,
        monkeypatch,
        block,
        oneway="no",
        lanes="4",
        maxspeed="35 mph",
        **{"cycleway:both": "lane"},
    )
    assert context.routing_tags_by_way[100]["oneway"] == "yes"
    for variant in Variant:
        tags = graph[variant][100]
        assert tags["oneway"] == "yes", variant.value
        assert tags["oneway:bicycle"] == "yes", variant.value
        assert tags["cycleway:both"] != "lane", variant.value
    assert context.class_tags_by_way[100]["oneway"] == "yes"
    assert context.stress_by_way[100].oneway is True
    assert _segment_traits(context.staging_schema)[100][:3] == (20, 3, True)
    _assert_graph_and_traits_agree(context, graph)


def test_a_district_two_way_record_alone_keeps_osm_s_one_way_in_every_graph(
    states, monkeypatch
) -> None:
    """Row C4: OSM's one-way, the District's two-way, and no carriageway beside
    it. Since the owner's 2026-11-01 rule (M St NE), the record alone never
    opens a one-way's other direction: without the owner's `BD` block rows every
    graph, the classifier and the segment row keep OSM's one-way, with its
    contraflow closed. (Row C4 on the owner's rows: the test after this one.)"""
    block = street_block(
        "dc-1", {"way": "both", "lanes": {"ib": 2, "ob": 2}, "speed_mph": {"ob": 25}}
    )
    context, graph = _district_road(
        states, monkeypatch, block, oneway="yes", lanes="2", maxspeed="35 mph"
    )
    for variant in Variant:
        tags = graph[variant][100]
        assert tags["oneway"] == "yes", variant.value
        assert tags.get("oneway:bicycle", "yes") == "yes", variant.value
    assert context.stress_by_way[100].oneway is True
    assert _segment_traits(context.staging_schema)[100][2] is True
    _assert_graph_and_traits_agree(context, graph)


def test_the_owner_s_two_way_block_rows_open_osm_s_one_way_on_the_solo_graphs(
    states, monkeypatch
) -> None:
    """Row C4 on the owner's `BD` block rows (owner 2026-11-01): the standard,
    weekend and e-bike graphs are two-way (`oneway=no`, rewritten, not removed:
    the source's `oneway=yes` would come back), and the segment row two-way with
    two lanes a direction. The no-trail graph keeps OSM's one-way, with its
    contraflow closed (OWNER-DECISIONS 246: "Mass Ride keeps one-way")."""
    from routemaker import agency_roads

    resolve = agency_roads.resolve_withheld

    def with_owner_two_way(*args, **kwargs):
        return resolve(*args, **kwargs)._replace(directions={"dc-1": "BD"})

    monkeypatch.setattr(agency_roads, "resolve_withheld", with_owner_two_way)
    block = street_block(
        "dc-1", {"way": "both", "lanes": {"ib": 2, "ob": 2}, "speed_mph": {"ob": 25}}
    )
    context, graph = _district_road(
        states, monkeypatch, block, oneway="yes", lanes="2", maxspeed="35 mph"
    )
    for variant in (Variant.STANDARD, Variant.WEEKEND, Variant.EBIKE):
        assert graph[variant][100]["oneway"] == "no", variant.value
    mass = graph[Variant.NO_TRAIL][100]
    assert (mass["oneway"], mass["oneway:bicycle"]) == ("yes", "yes")
    assert context.stress_by_way[100].oneway is False
    assert _segment_traits(context.staging_schema)[100][:3] == (25, 2, False)
    _assert_graph_and_traits_agree(context, graph)


def test_a_district_one_way_osm_does_not_tag_is_every_graph_s_direction(states, monkeypatch):
    """The overlay-filled one-way, against the line (`oneway=-1`)."""
    block = street_block("dc-1", {"way": "one", "oneway_with": False, "speed_mph": {"ob": 25}})
    context, graph = _district_road(states, monkeypatch, block, maxspeed="25 mph")
    for variant in Variant:
        assert graph[variant][100]["oneway"] == "-1", variant.value
    assert context.class_tags_by_way[100]["oneway"] == "-1"
    _assert_graph_and_traits_agree(context, graph)


def test_a_district_contraflow_lane_rides_on_standard_and_closes_on_no_trail(states, monkeypatch):
    """OWNER-DECISIONS 216 with 192 and 219: the District makes way 100 one-way
    and flags a contraflow lane. The standard, weekend and e-bike graphs carry
    it as OSM would (`oneway:bicycle=no`, an `opposite_lane`); the no-trail
    graph closes it."""
    block = street_block(
        "dc-1",
        {
            "way": "one",
            "oneway_with": True,
            "bike": {"ib": 1},
            "contraflow": True,
            "speed_mph": {"ob": 20},
        },
    )
    context, graph = _district_road(states, monkeypatch, block, oneway="no", maxspeed="25 mph")
    for variant in (Variant.STANDARD, Variant.WEEKEND, Variant.EBIKE):
        tags = graph[variant][100]
        assert (tags["oneway"], tags["oneway:bicycle"]) == ("yes", "no"), variant.value
        assert tags["cycleway:left"] == "opposite_lane", variant.value
    closed = graph[Variant.NO_TRAIL][100]
    assert (closed["oneway"], closed["oneway:bicycle"]) == ("yes", "yes")
    assert closed["cycleway:left"] != "opposite_lane"
    _assert_graph_and_traits_agree(context, graph)


def test_baltimore_s_one_way_and_lanes_reach_neither_graph_nor_classifier(states) -> None:
    """OWNER-DECISIONS 222 and 223: the centerline's one-way and lane count are
    never used (correctness review, blocker 1: W Cold Spring Ln and Broening Hwy
    were made one-way with 4 lanes a direction); its speed fills OSM's gap."""
    road = _one_road("primary", name="Test Road", lanes="4")
    block = street_block(
        "bal-1",
        {
            "agency": "baltimore-centerline",
            "way": "one",
            "oneway_with": True,
            "lanes": {"total": 4},
            "speed_mph": {"centerline": 30},
        },
    )
    context, _ = run_pipeline(road, road.parent, roadway=[block], skip=NOT_SWAPPED)
    graph = _graph_tags(context)
    assert 100 in context.road_facts_by_way
    assert 100 not in context.routing_tags_by_way
    for variant in Variant:
        assert "oneway" not in graph[variant][100], variant.value
    read = context.class_tags_by_way[100]
    assert "oneway" not in read and read["lanes"] == "4"
    assert read["maxspeed"] == "30 mph"
    assert _segment_traits(context.staging_schema)[100][:3] == (30, 2, False)
    assert any("not used (OWNER-DECISIONS 222)" in d for d in context.road_disagreements[100])
    _assert_graph_and_traits_agree(context, graph)


def test_the_worker_lets_go_of_what_no_later_stage_reads_and_stages_the_same_map(states) -> None:
    """The standing-set lens (2026-12-22): with the worker's release on, the counts before
    smoothing, the sources and disagreements map and the DC rows go at the end of the stage
    that last reads them, and the rest after VALIDATE_SEGMENTS; the staged rows and every
    graph's extract are the ones a run that keeps everything writes."""
    road = _one_road("primary", name="Test Road", lanes="4")
    block = street_block(
        "bal-1",
        {
            "agency": "baltimore-centerline",
            "way": "one",
            "oneway_with": True,
            "lanes": {"total": 4},
            "speed_mph": {"centerline": 30},
        },
    )
    kept, _ = run_pipeline(road, road.parent, roadway=[block], skip=NOT_SWAPPED)
    assert kept.road_disagreements and kept.road_attr_sources, "the fixture reaches them"
    traits = _segment_traits(kept.staging_schema)
    extracts = {v: kept.variant_pbf(v).read_bytes() for v in Variant}

    released, _ = run_pipeline(road, road.parent, roadway=[block], skip=NOT_SWAPPED, release=True)
    assert _segment_traits(released.staging_schema) == traits
    assert {v: released.variant_pbf(v).read_bytes() for v in Variant} == extracts
    for name in ("aadt_raw_by_way", "road_attr_sources", "road_disagreements", "formula_by_way"):
        assert getattr(released, name) == {}, name
    assert released.dc_report_rows == [] and released.ways == []


@pytest.mark.parametrize(
    ("junction", "oneway", "traits"),
    [
        ("roundabout", None, (25, 2, True)),
        ("circular", None, (25, 2, True)),
        ("roundabout", "no", (25, 1, False)),
    ],
)
def test_a_roundabout_no_block_reached_is_one_way_for_stress_and_the_segment_row(
    states, junction, oneway, traits
) -> None:
    """OWNER-DECISIONS 228: a roundabout OSM leaves untagged, with no agency block
    over it (FIX-BACKEND r0 left 21 DC and 18 Baltimore such ways two-way in the
    classifier), is one-way for the classifier and the segment row's
    `road_oneway`, and its lanes are a direction's, as the graph routes it. One
    tagged `oneway=no` is read as the mapper says."""
    extra = {"junction": junction, "lanes": "2", "maxspeed": "25 mph"}
    if oneway is not None:
        extra["oneway"] = oneway
    road = _one_road("secondary", name="Test Circle", **extra)
    context, _ = run_pipeline(road, road.parent, skip=NOT_SWAPPED)
    graph = _graph_tags(context)
    assert 100 not in context.road_facts_by_way
    stress = context.stress_by_way[100]
    assert (round(stress.speed_mph), stress.lanes, stress.oneway) == traits
    assert _segment_traits(context.staging_schema)[100][:3] == traits
    for variant in Variant:
        assert graph[variant][100]["junction"] == junction, variant.value
    _assert_graph_and_traits_agree(context, graph)


def _baltimore_count_block() -> dict:
    return street_block(
        "bal-1",
        {"agency": "baltimore-centerline", "aadt": 4000, "aadt_year": 2019, "way": "both"},
    )


def test_baltimore_s_count_fills_where_no_count_layer_reached(states) -> None:
    """OWNER-DECISIONS 227 ("Keep filling gaps"): the centerline's AADT is the
    way's count where no DDOT, MDOT or VDOT count reached it."""
    road = _one_road("primary", name="Test Road")
    context, _ = run_pipeline(
        road, road.parent, roadway=[_baltimore_count_block()], skip=NOT_SWAPPED
    )
    match = context.aadt_by_way[100]
    assert (match.aadt, match.source, match.agency, match.year) == (
        4000,
        "inventory",
        "baltimore-centerline",
        2019,
    )
    assert context.stress_by_way[100].volume_source == "baltimore-centerline"
    assert dict(context.stress_by_way[100].attr_sources)["aadt"] == "baltimore-centerline"


@pytest.mark.parametrize(
    ("agency", "source"), [("mdot-sha", "state"), ("vdot", "state"), ("ddot", "locality")]
)
def test_baltimore_s_count_never_replaces_a_count_layer_s(states, agency, source) -> None:
    """OWNER-DECISIONS 227: where a count layer reached the way, its count stands
    and the centerline's is not read, whichever agency published it."""
    road = _one_road("primary", name="Test Road")
    count = {
        "id": f"{agency}-1",
        "coordinates": [[-77.02, 38.90], [-76.98, 38.90]],
        "aadt": 9100,
        "source": source,
        "agency": agency,
        "year": 2023,
    }
    context, _ = run_pipeline(
        road, road.parent, roadway=[_baltimore_count_block()], volume=[count], skip=NOT_SWAPPED
    )
    assert 100 in context.road_facts_by_way
    match = context.aadt_by_way[100]
    assert (match.aadt, match.agency, match.year) == (9100, agency, 2023)
    assert context.stress_by_way[100].volume_source == agency
    assert dict(context.stress_by_way[100].attr_sources)["aadt"] == agency


def test_a_posted_one_way_laned_road_stores_the_classifier_s_traits(workspace, states) -> None:
    """Mutation review R6 and R7: the segment row's road_speed_mph, road_lanes and
    road_oneway are the classifier's values for the way, in that order, and not
    one another's or null. A posted, one-way, laned road with no block, and the
    same road with a block's speed and lanes over it."""
    road = _one_road("secondary", name="Test Road", oneway="yes", lanes="3", maxspeed="35 mph")
    context, _ = run_pipeline(road, road.parent, skip=NOT_SWAPPED)
    stress = context.stress_by_way[100]
    assert (stress.speed_mph, stress.lanes, stress.oneway) == (35, 3, True)
    assert _segment_traits(context.staging_schema)[100] == (35, 3, True, None)
    block = street_block(
        "dc-1", {"way": "one", "oneway_with": True, "lanes": {"ob": 2}, "speed_mph": {"ob": 25}}
    )
    road = _one_road("secondary", name="Test Road", oneway="yes", lanes="3", maxspeed="35 mph")
    overlaid, _ = run_pipeline(road, road.parent, roadway=[block], skip=NOT_SWAPPED)
    stress = overlaid.stress_by_way[100]
    assert (stress.speed_mph, stress.lanes, stress.oneway) == (25, 2, True)
    assert _segment_traits(overlaid.staging_schema)[100][:3] == (25, 2, True)


def _segment_cost_columns(schema: str) -> dict[int, tuple]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT osm_way_id, road_default_speed_mph, road_urban "
            f"FROM {schema}.segment ORDER BY osm_way_id"
        )
        return {way: (speed, urban) for way, speed, urban in cursor.fetchall()}


def test_an_unposted_road_stores_its_statutory_default_and_urban_flag(states) -> None:
    """OWNER-DECISIONS 469, 469d-e: the segment row keeps the speed the classifier
    assumed (the fixture's urban Virginia road takes the statutory 25 mph of a
    business or residence district, Code of Virginia 46.2-874) and
    whether the way is in an urban area, for the junction model; a posted road
    keeps no default."""
    road = _one_road("secondary", name="Test Road")
    context, _ = run_pipeline(road, road.parent, skip=NOT_SWAPPED)
    assert context.stress_by_way[100].default_speed_mph == 25
    assert _segment_cost_columns(context.staging_schema)[100] == (25, True)
    road = _one_road("secondary", name="Test Road", maxspeed="35 mph")
    rural, _ = run_pipeline(road, road.parent, urban=(), skip=NOT_SWAPPED)
    assert _segment_cost_columns(rural.staging_schema)[100] == (None, False)


def test_an_unposted_road_in_a_city_with_its_own_default_reads_the_citys(
    states, monkeypatch
) -> None:
    """`state_law.PLACE_LAW`: the way keeps its state for everything else."""
    from pipeline import states as states_module

    road = _one_road("secondary", name="Test Road")
    context, _ = run_pipeline(road, road.parent, skip=NOT_SWAPPED)
    assert "35 mph" in context.stress_by_way[100].rule
    monkeypatch.setattr(states_module, "way_places", lambda ways, state_of: {100: "NY-NYC"})
    placed, _ = run_pipeline(road, road.parent, skip=NOT_SWAPPED)
    assert "25 mph" in placed.stress_by_way[100].rule
    assert placed.state_by_way[100] == context.state_by_way[100]


def test_a_car_free_agency_way_keeps_its_provenance_and_every_block_to_the_cap(states) -> None:
    """Mutation review R1, R12 and W5: a road closed to motor traffic for good is
    tier 1 (`car_free_tier_1`) and keeps the attr_sources its blocks gave it
    (Beach Drive NW); a way along more than MAX_RECORDED_BLOCKS blocks records the
    first twelve, all of them, in order."""
    from pipeline.run import MAX_RECORDED_BLOCKS

    count = MAX_RECORDED_BLOCKS + 2
    step = 0.04 / count
    blocks = [
        street_block(
            f"dc-{i:02d}",
            {"speed_mph": {"ob": 25}, "way": "both"},
            coordinates=[[-77.02 + i * step, 38.90], [-77.02 + (i + 1) * step, 38.90]],
        )
        for i in range(count)
    ]
    road = _one_road("residential", name="Test Road", motor_vehicle="no", maxspeed="25 mph")
    context, _ = run_pipeline(road, road.parent, roadway=blocks, skip=NOT_SWAPPED)
    facts = context.road_facts_by_way[100]
    assert len(facts.blocks) > MAX_RECORDED_BLOCKS
    stress = context.stress_by_way[100]
    assert int(stress.tier) == 1 and stress.rule.startswith("closed to motor traffic")
    stored = _segment_traits(context.staging_schema)[100][3]
    assert stored["maxspeed"] == "dc-roadway-block"
    assert stored["blocks"] == list(facts.blocks[:MAX_RECORDED_BLOCKS])
    assert len(stored["blocks"]) == MAX_RECORDED_BLOCKS


# --- The long trails (OWNER-DECISIONS 375, 377, 378) -----------------------------


def long_trail_rows(schema: str) -> dict[int, tuple]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT osm_way_id, trail_name, trail_route, trail_run_m, trail_bridge "
            f"FROM {schema}.segment ORDER BY osm_way_id, ordinal"
        )
        return {way: (name, route, run, bridge) for way, name, route, run, bridge in cursor}


def test_the_rebuild_writes_the_long_trail_columns(
    tmp_path, segment_schemas, states, settings
) -> None:
    """The writer's wiring, through the real stages (mutation review SF1 of
    ZOOMED-TRAILS): a mountain-bike way has no name and no route, a way on a
    regional route is level 3 and takes the route's name, a named pair chains
    into one run with its bridge judged as it, and a street is never named.
    The sentinel and the floors are set to this extract's, so VALIDATE reads
    them back and passes."""
    settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS = (REGIONAL_ROUTE_ID,)
    settings.REBUILD_LONG_TRAIL_FLOORS = (1, 1)
    source = install_source_extract(tmp_path, build=build_long_trails_extract)
    _context, report = run_pipeline(source, tmp_path, skip=NOT_SWAPPED)
    assert report.completed
    rows = long_trail_rows(settings.SEGMENT_SCHEMA_STAGING)

    name, route, run, bridge = rows[MOUNTAIN_BIKE_ID]
    assert (name, route) == (None, 0), "a mountain-bike trail never qualifies (378)"
    assert run is None and bridge == 0

    # The same mountain-bike route over a trail on a national bicycle route: the national
    # route keeps it, its level and its name (the C&O towpath, the owner, 2026-10-09).
    name, route, run, bridge = rows[NATIONAL_MTB_ID]
    assert (name, route) == ("Canal Trail", 3)
    assert run == pytest.approx(865, rel=0.03)

    name, route, run, bridge = rows[REGIONAL_ROUTE_ID]
    assert (name, route) == ("Beta Route", 3), "the route's level, and its name"
    assert run == pytest.approx(13_800, rel=0.02)

    west, east, deck = rows[ALPHA_WEST_ID], rows[ALPHA_EAST_ID], rows[ALPHA_BRIDGE_ID]
    assert west[0] == "Alpha Trail" and east[0] == "alpha trail"
    assert west[2] == east[2] == deck[2], "one run, the bridge's deck in it"
    assert west[2] == pytest.approx(1730, rel=0.02)
    assert (west[3], east[3], deck[3]) == (0, 0, 1), "the wooden bridge is judged paved"

    # A street's name is written only for the ride layer's calm-street runs (391): this one is
    # LTS 1, so it has its name; test_the_rebuild_writes_the_ride_layer_and_the_track_surface.
    assert rows[NAMED_STREET_ID][0] == "Gamma Street"

    # The mountain-bike name (2026-10-10) is written on the mountain-bike-only ways alone
    # (run.py's `mtb_only` gate): a named long trail or street never carries one, so the
    # mountain-bike layer never labels a routable way.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT osm_way_id, bool_or(mtb_only), max(mtb_name) "
            f"FROM {settings.SEGMENT_SCHEMA_STAGING}.segment GROUP BY osm_way_id"
        )
        mtb = {way: (only, name) for way, only, name in cursor}
    for way in (ALPHA_WEST_ID, ALPHA_EAST_ID, ALPHA_BRIDGE_ID, NAMED_STREET_ID, NATIONAL_MTB_ID):
        assert mtb[way] == (False, None), way
    assert mtb[MOUNTAIN_BIKE_ID] == (True, "Rocky Loop")
    assert all(name is None for only, name in mtb.values() if not only)


def test_a_rebuild_that_loses_the_long_trails_is_refused(
    tmp_path, segment_schemas, states, settings
) -> None:
    """A sentinel way that comes out off its route, or short of its run, stops
    the build before the swap (operations review SF-1 of ZOOMED-TRAILS)."""
    settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS = (ALPHA_WEST_ID,)
    source = install_source_extract(tmp_path, build=build_long_trails_extract)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, tmp_path)
    assert caught.value.stage is Stage.VALIDATE_SEGMENTS
    assert f"sentinel way {ALPHA_WEST_ID}" in str(caught.value.cause)


def test_a_lost_military_outline_fails_at_inject_tags_not_hours_later(
    tmp_path, segment_schemas, states, settings
) -> None:
    """The closure sentinels read only the in-memory classification, so they run where it
    is made (build hardening, 2026-12-23): the segment write, ~2.5 h on the full map, never
    starts."""
    settings.REBUILD_SENTINEL_MILITARY_MIN_CLOSED = {"Fort Nowhere": 1}
    source = install_source_extract(tmp_path)
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, tmp_path)
    assert caught.value.stage is Stage.INJECT_TAGS
    from pipeline.run import ValidationFailed

    assert isinstance(caught.value.cause, ValidationFailed)
    assert "'Fort Nowhere': (0, 1)" in str(caught.value.cause)


def ride_rows(schema: str) -> dict[int, tuple]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT osm_way_id, stress_tier, is_unpaved, trail_name, calm_run_m, roadside "
            f"FROM {schema}.segment ORDER BY osm_way_id, ordinal"
        )
        return {way: tuple(rest) for way, *rest in cursor}


def test_the_rebuild_writes_the_ride_layer_and_the_track_surface(
    tmp_path, segment_schemas, states, settings
) -> None:
    """OWNER-DECISIONS 391, 402a, 403 and 376 C, through the real stages: a mountain-bike
    trail has no calm run, the regional route is in a long network, two unnamed paths that
    meet are one network, a street's two same-named ways and the road of another name that
    carries straight on are one calm run, a track with no surface is stored unpaved unless
    it is grade1, and a trail beside a road is roadside where one away from roads is not.
    The sentinels and floors are this extract's."""
    settings.REBUILD_SENTINEL_CALM_PATH_WAYS = (REGIONAL_ROUTE_ID,)
    settings.REBUILD_SENTINEL_CALM_STREET_WAYS = (NAMED_STREET_ID,)
    settings.REBUILD_CALM_RUN_FLOORS = (1, 1)
    source = install_source_extract(tmp_path, build=build_long_trails_extract)
    _context, report = run_pipeline(source, tmp_path, skip=NOT_SWAPPED)
    assert report.completed
    rows = ride_rows(settings.SEGMENT_SCHEMA_STAGING)

    assert rows[MOUNTAIN_BIKE_ID][3] is None, "a mountain-bike trail never has a calm run"
    assert rows[NATIONAL_MTB_ID][3] == pytest.approx(865, rel=0.03), "one on a national route has"
    assert rows[REGIONAL_ROUTE_ID][3] >= 12_875
    bare, bare_next = rows[BARE_PATH_ID], rows[BARE_PATH_NEXT_ID]
    assert bare[2] is None and bare[3] == bare_next[3] == pytest.approx(860, rel=0.05)
    west, east, on = rows[NAMED_STREET_ID], rows[NAMED_STREET_EAST_ID], rows[NAMED_ROAD_ON_ID]
    # LTS 2 at best outside an urban area (the owner's rural floor, 2026-10-13); still calm.
    assert west[0] == 2 and on[0] <= 2, "the roads are calm"
    assert west[2] == "Gamma Street" and on[2] == "Delta Road"
    assert west[3] == east[3] == on[3] == pytest.approx(3460, rel=0.03), "one run (402a)"
    assert rows[ROADSIDE_PATH_ID][4] is True, "a trail 10 m beside a road is roadside (403)"
    assert rows[ROADSIDE_PATH_ID][1] is False, "a cycleway with no surface is stored paved (448)"
    assert rows[BARE_PATH_ID][4] is False, "a trail away from roads is not"
    assert west[4] is False, "nor is a road"

    assert rows[TRACK_NO_SURFACE_ID][1] is True, "a track with no surface is inferred unpaved"
    assert rows[TRACK_GRADE1_ID][1] is None, "grade1 is not"
    assert rows[BARE_PATH_ID][1] is None, "a path with no surface stays unknown"
    assert rows[REGIONAL_ROUTE_ID][1] is False


def test_the_mass_ride_capacity_reaches_the_segment_table(workspace, states) -> None:
    """The writer's wiring through the real stages (OWNER-DECISIONS 325-327, 387): every
    row carries the usable width `routemaker.massflow` gives its way's tags, the
    classifier's lanes and its District blocks (OWNER-DECISIONS 404), and VALIDATE read
    the column back."""
    from routemaker import massflow
    from routemaker.agency_roads import DC_AGENCY

    source, root = workspace
    context, report = run_pipeline(source, root, skip=NOT_SWAPPED)
    assert report.completed
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT osm_way_id, mass_usable_width_m FROM {context.staging_schema}.segment"
        )
        stored = dict(cursor.fetchall())
    assert stored and all(rpm is not None for rpm in stored.values())
    for way in context.ways:
        if way.osm_id in stored:
            lanes = getattr(context.stress_by_way[way.osm_id], "lanes", None)
            facts = context.road_facts_by_way.get(way.osm_id)
            blocks = facts.block_facts if facts and facts.agency == DC_AGENCY else ()
            assert stored[way.osm_id] == pytest.approx(
                massflow.usable_width_rounded(way.tags, lanes, blocks), abs=0.01
            ), way.osm_id


def test_a_rebuild_that_loses_the_capacity_is_refused(workspace, states, monkeypatch) -> None:
    """The sentinel (as the long trails' is): a pass that wrote no capacity would promote
    the old Mass Ride map unannounced, since the tiles fall back without the column."""
    from routemaker import massflow

    monkeypatch.setattr(massflow, "usable_width_rounded", lambda *args, **kwargs: None)
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root)
    assert caught.value.stage is Stage.VALIDATE_SEGMENTS
    assert "carry a capacity" in str(caught.value.cause)


def test_a_rebuild_whose_median_road_is_implausible_is_refused(workspace, states, settings) -> None:
    settings.REBUILD_MASS_CAPACITY_MEDIAN_RANGE = (5000, 6000)
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root)
    assert caught.value.stage is Stage.VALIDATE_SEGMENTS
    assert "units or constants" in str(caught.value.cause)


def test_the_districts_lane_widths_reach_the_mass_ride_column(workspace, states) -> None:
    """OWNER-DECISIONS 404 (3): way 100 lies along a District block of one 10 ft lane
    each way with a 5 ft bike lane beside parking each way, so its Mass Ride width is
    the block's, 10 ft + 5 ft - the 3.5 ft door zone = 11.5 ft (3.51 m), not OSM's."""
    from routemaker import massflow

    source, root = workspace
    block = street_block(
        "dc-1",
        {
            "speed_mph": {"ob": 25},
            "lanes": {"ib": 1, "ob": 1},
            "way": "both",
            "lane_width_ft": 10.0,
            "bike": {"ib": 1, "ob": 1},
            "bike_width_ft": 5.0,
            "bike_beside_parking": ["ib", "ob"],
            "parking_lanes": 2,
            "parking_width_ft": 8.0,
        },
    )
    context, _ = run_pipeline(source, root, roadway=[block], skip=NOT_SWAPPED)
    assert context.road_facts_by_way[100].block_facts
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT mass_usable_width_m FROM {context.staging_schema}.segment "
            "WHERE osm_way_id = 100"
        )
        widths = [row[0] for row in cursor.fetchall()]
    assert widths == [pytest.approx(11.5 * 0.3048, abs=0.01)]
    osm_only = massflow.usable_width_rounded(
        next(way.tags for way in context.ways if way.osm_id == 100)
    )
    assert osm_only != pytest.approx(widths[0], abs=0.01)


def reference_road_block(speed_mph: int) -> dict:
    """Way 100's block (named as the way is, so it conflates), standing in for the owner's
    reference LTS 4 road: two lanes each way and a busy count, so 30 mph is LTS 4 and 25 mph
    LTS 3 (stress.urban_two_way_floor). The count stays under the 12,000 a day from which a
    city street held at 3 goes up (stress.busy_road_steps, the Virginia review)."""
    return street_block(
        "dc-ct",
        {
            "speed_mph": {"ob": speed_mph},
            "lanes": {"ib": 2, "ob": 2},
            "way": "both",
            "aadt": 10000,
            "aadt_year": 2020,
            "parking_lanes": 0,
        },
    )


def lts4_sentinel_on(settings) -> None:
    settings.REBUILD_SENTINEL_LTS4_STREET = "TEST ROAD"
    settings.REBUILD_SENTINEL_LTS4_NORTH_OF_LAT = 38.85


def test_the_reference_lts4_road_passes_validate_when_it_is_lts4(workspace, states, settings):
    """OWNER-DECISIONS 408, 409, through the real stages: the street's rows are found by
    their block and read back from the staging table."""
    lts4_sentinel_on(settings)
    source, root = workspace
    context, report = run_pipeline(
        source, root, roadway=[reference_road_block(30)], skip=NOT_SWAPPED
    )
    assert report.completed
    assert int(context.stress_by_way[100].tier) == 4


def test_a_rebuild_whose_reference_lts4_road_came_out_calmer_is_refused(
    workspace, states, settings
) -> None:
    lts4_sentinel_on(settings)
    settings.REBUILD_OWNER_CALLS_REFUSE = True
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, roadway=[reference_road_block(25)])
    assert caught.value.stage is Stage.VALIDATE_SEGMENTS
    assert "TEST ROAD" in str(caught.value.cause)
    assert "Most of Conn Ave is LTS4" in str(caught.value.cause)


def test_a_reference_lts4_road_that_came_out_calmer_is_listed_not_refused(
    workspace, states, settings, caplog
) -> None:
    """The owner, 2026-11-13: "Ignore my own calls"; his calls tune the method, never
    override it, so by default a gap is listed for the raters and the build goes on."""
    lts4_sentinel_on(settings)
    source, root = workspace
    with caplog.at_level("WARNING", logger="pipeline.run"):
        run_pipeline(source, root, roadway=[reference_road_block(25)], skip=NOT_SWAPPED)
    assert any(
        "owner's call not met" in r.getMessage() and "Most of Conn Ave is LTS4" in r.getMessage()
        for r in caplog.records
    )


def test_a_reference_street_the_roadway_block_does_not_have_is_refused(
    workspace, states, settings
) -> None:
    lts4_sentinel_on(settings)
    settings.REBUILD_SENTINEL_LTS4_STREET = "NOT A STREET NW"
    source, root = workspace
    with pytest.raises(RebuildFailed) as caught:
        run_pipeline(source, root, roadway=[reference_road_block(30)])
    # Read from the reference data alone, so refused when it loads, not hours later.
    assert caught.value.stage is Stage.LOAD_REFERENCE_DATA
    assert "no block named NOT A STREET NW" in str(caught.value.cause)


def test_a_reviewers_surface_penalty_reaches_every_graph_as_its_class(workspace, states) -> None:
    """An approved surface override (v0.7.0) reaches each variant extract as
    `rm:reviewer_surface`, which lua/routemaker_remap.lua `bounded_surface` prices; one taken
    off (a null value) and a superseded one reach nothing."""
    from core.models import Override as Row
    from pipeline.extract import read_ways

    old = Row.objects.create(
        kind="surface", osm_way_id=100, value={"surface": "gravel"}, reason="r", evidence="e",
        approved=True,
    )  # fmt: skip
    new = Row.objects.create(
        kind="surface", osm_way_id=100, value={"surface": "rough"}, reason="r", evidence="e",
    )  # fmt: skip
    Row.objects.filter(pk=old.pk).update(superseded_by=new)
    Row.objects.filter(pk=new.pk).update(approved=True)
    Row.objects.create(
        kind="surface", osm_way_id=200, value={"surface": None}, reason="r", evidence="e",
        approved=True,
    )  # fmt: skip
    source, root = workspace
    context, _ = run_pipeline(source, root, skip=NOT_SWAPPED)
    assert context.override_report.surface == 1
    # Way 100 is in every variant's extract, so every graph carries the penalty: none is
    # skipped for want of the way.
    carried = set()
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        if tags.get(100, {}).get("rm:reviewer_surface") == "paved_rough":
            carried.add(variant)
        assert all("rm:reviewer_surface" not in t for w, t in tags.items() if w != 100), variant
    assert carried == set(Variant)


def build_road_bike_extract(path: Path) -> None:
    """The toy extract (`build_one_road_extract`), a creek trail that zigzags 15 m either
    side of its line every 43 m or so (way 600), and tracks of fine gravel (way 700) and
    compacted (way 800), the C&O towpath's kind, beside the toy's gravel track (way 300)."""
    build_one_road_extract(path, highway="residential")
    staged = Path(path).with_suffix(".staged.osm.pbf")
    shutil.move(path, staged)
    writer = osmium.SimpleWriter(str(path), header=extract_header())
    try:
        for obj in osmium.FileProcessor(str(staged), osmium.osm.NODE):
            writer.add_node(obj)
        zigzag = range(1001, 1022)
        for i, node_id in enumerate(zigzag):
            lat = 38.905 + (15 if i % 2 else -15) / 110_540.0
            writer.add_node(
                osmium.osm.mutable.Node(
                    id=node_id, location=(-77.03 + i * 0.0005, lat), tags={}, version=1
                )
            )
        for obj in osmium.FileProcessor(str(staged), osmium.osm.WAY):
            writer.add_way(obj)
        writer.add_way(
            osmium.osm.mutable.Way(
                id=600,
                nodes=list(zigzag),
                version=1,
                tags={"highway": "cycleway", "name": "Zigzag Creek Trail"},
            )
        )
        for way_id, surface in ((700, "fine_gravel"), (800, "compacted")):
            writer.add_way(
                osmium.osm.mutable.Way(
                    id=way_id,
                    nodes=[5, 6],
                    version=1,
                    tags={"highway": "track", "surface": surface},
                )
            )
    finally:
        close_writer(writer)
        staged.unlink(missing_ok=True)


def test_only_the_road_bike_graph_prices_gravel_as_gravel_and_marks_winding_trails(
    workspace, states
) -> None:
    """The owner, 2026-11-02 (Road Bike): its graph alone carries `rm:rough_unpaved` on a
    gravel, fine gravel or compacted way (the owner: road bikes "can't handle gravel or
    dirt") and `rm:winding` on a trail that bends like Sligo Creek Trail; a paved trail
    that runs straight carries neither, and no other graph carries either tag. Its weekend
    twin carries both (the owner, 2026-11-08, "New weekend graph")."""
    from pipeline.extract import read_ways

    clipped = install_source_extract(_scratch_dir(), build=build_road_bike_extract)
    context, _ = run_pipeline(clipped, clipped.parent, skip=NOT_SWAPPED)
    for variant in Variant:
        tags = {w.osm_id: w.tags for w in read_ways(context.variant_pbf(variant))}
        road_bike = variant in (Variant.PAVED, Variant.PAVED_WEEKEND)
        for gravel in (300, 700, 800):
            way = tags.get(gravel, {})
            assert (way.get("rm:rough_unpaved") == "yes") is road_bike, (variant, gravel)
        assert (tags.get(600, {}).get("rm:winding") == "yes") is road_bike, variant
        straight = tags.get(200, {})
        assert "rm:rough_unpaved" not in straight and "rm:winding" not in straight, variant
