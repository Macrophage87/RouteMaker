"""`manage.py spot_fix_routers` (core.router_fix): the changed levels put in copies of the graphs,
served in their place. What is written into a tile is tests/test_tile_build_spot_fix.py's; here
the tiles are stand-ins and `graph_patch.plan` says which word to change."""

from __future__ import annotations

import io
import json
import os
import shutil
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone
from test_spot_fix import document, fix, row  # noqa: F401  (`fix` is a fixture)
from test_stress_edits import (  # noqa: F401  (`_columns` and `live` are fixtures)
    LAT,
    LON,
    OTHER_WAY,
    WAY,
    _columns,
    live,
    live_row,
    make_segment,
)

from core import router_fix, stress_edits
from core.models import (
    AuditLogEntry,
    LiveEditGeneration,
    Override,
    ScheduledRun,
    StressEdit,
    ValhallaUpstream,
)
from pipeline import checkpoint, graph_patch, promotion, tiles
from pipeline import run as pipeline_run
from pipeline.schema import create_segment_schema, drop_segment_schema
from pipeline.variants import Variant

pytestmark = pytest.mark.django_db(transaction=True)

OLD, BUILT, FIXED = "20261206T080000Z", "20261213T080000Z", "20261213T080000Z-1"
TAR = b"\x11" * 64
AT = 16


@pytest.fixture
def host(live, tmp_path, settings, monkeypatch):  # noqa: F811
    """BUILT on every graph, OLD before it, and a plan that changes every road not at LTS 3."""
    settings.TILES_DIR = tmp_path / "tiles"
    settings.REBUILD_WORK_DIR = tmp_path / "rebuild"
    settings.REBUILD_WORK_DIR.mkdir()
    settings.REBUILD_SOURCE_PBF = tmp_path / "source.osm.pbf"
    settings.REBUILD_SOURCE_PBF.write_bytes(b"osm")
    os.utime(settings.REBUILD_SOURCE_PBF, (1, 1))
    ScheduledRun.objects.create(
        task="weekly_rebuild", started_at=timezone.now(), detail=f"build {BUILT}: 13 stages"
    )
    settings.DISK_GATE_FRACTION = 1.0
    for variant in Variant:
        for build in (OLD, BUILT):
            folder = settings.TILES_DIR / variant.value / build
            folder.mkdir(parents=True)
            (folder / "tiles.tar").write_bytes(TAR)
            (folder / "admin.sqlite").write_bytes(b"admin")
            (folder / "tz_world.sqlite").write_bytes(b"tz")
            _path, config = tiles.build_config(
                settings.VALHALLA_CONFIG_DIR, settings.TILES_DIR, variant, build
            )
            (folder / "build-config.json").write_text(json.dumps(config))
            tiles.promote(settings.TILES_DIR, variant, build)
        ValhallaUpstream.objects.create(
            variant=variant.value,
            url=settings.VALHALLA_UPSTREAMS[variant.value],
            build_id=BUILT,
            previous_build_id=OLD,
        )
    asked = []

    def plan(graphs, ways, source, work, config_dir, runner):
        ways = list(ways)
        asked.append(ways)
        assert {path.parent.name for path in graphs.values()} == {BUILT}
        changed = {w.way for w in ways if w.step != 3}
        words = {AT: (int.from_bytes(TAR[:8], "little") ^ 1, 0xFF)} if changed else {}
        same = {w.way for w in ways} - changed
        return graph_patch.Plan({v: dict(words) for v in graphs}, {}, changed, same)

    monkeypatch.setattr(graph_patch, "plan", plan)
    monkeypatch.setattr(router_fix.shutil, "which", lambda name: name)
    return asked


def run(*args: str) -> str:
    out = io.StringIO()
    call_command("spot_fix_routers", *args, stdout=out)
    return out.getvalue()


def state() -> dict:
    """Everything a run may move: links, folders, rows and the journal."""
    root = Path(django_settings.TILES_DIR)
    return {
        "links": {v: tiles.links(root, v) for v in Variant},
        "folders": sorted(p.relative_to(root).as_posix() for p in root.glob("*/*")),
        "rows": sorted(
            ValhallaUpstream.objects.values_list("variant", "build_id", "previous_build_id")
        ),
        "journal": promotion.read_swap_journal(root),
    }


def graph(build: str, variant: Variant = Variant.STANDARD) -> Path:
    return tiles.build_dir(django_settings.TILES_DIR, variant, build)


def test_a_dry_run_changes_nothing(fix, host) -> None:  # noqa: F811
    assert "run spot_fix_routers" in fix(document(row(tier=4)))
    before = state()
    out = run()
    assert f"way {WAY}: the routers take LTS 4 once restarted" in out
    assert f"graphs: {BUILT} -> {FIXED}" in out and "dry run" in out
    assert state() == before
    assert host[0] == [graph_patch.Way(WAY, 3, 4)]
    assert not list(Path(django_settings.REBUILD_WORK_DIR).iterdir())


def test_a_confirmed_run_serves_copies_with_the_new_levels(fix, host) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    last = {"format": 1, "state": promotion.SWAPPED, "build_id": BUILT, "job_id": 77}
    checkpoint.atomic_write_json(promotion.swap_journal_path(django_settings.TILES_DIR), last)
    out = run("--confirm")

    assert "docker compose restart valhalla-standard" in out
    for variant in Variant:
        assert tiles.links(django_settings.TILES_DIR, variant) == tiles.TileLinks(FIXED, OLD)
        made = graph(FIXED, variant)
        assert (made / "tiles.tar").read_bytes() == TAR[:AT] + b"\x10" + TAR[AT + 1 :]
        assert (graph(BUILT, variant) / "tiles.tar").read_bytes() == TAR
        assert (made / "admin.sqlite").samefile(graph(BUILT, variant) / "admin.sqlite")
        config = json.loads((made / "build-config.json").read_text())
        assert config["mjolnir"]["tile_extract"] == str(made / "tiles.tar")
    rows = set(ValhallaUpstream.objects.values_list("build_id", "previous_build_id"))
    assert rows == {(FIXED, OLD)}
    # The job of the last whole swap is still named, and nothing reuses the build it made.
    assert promotion.read_swap_journal(django_settings.TILES_DIR) == last
    assert BUILT in checkpoint.promoted_build_ids(django_settings.TILES_DIR)
    assert AuditLogEntry.objects.filter(action="spot_fix_routers").count() == 1
    assert not stress_edits.routing_pending(WAY)
    assert "up to date" in run("--confirm")


def test_a_later_fix_starts_again_from_the_built_graphs(fix, host) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    run("--confirm")
    out = fix(document(row(way=OTHER_WAY, tier=4, adjustment="other")), name="second.json")
    assert "routers do not have the new levels of 1 of these ways" in out
    assert stress_edits.routing_pending(OTHER_WAY) and not stress_edits.routing_pending(WAY)
    run("--confirm")
    assert stress_edits.router_levels() == {WAY: 4, OTHER_WAY: 4}
    assert tiles.promoted_build_id(django_settings.TILES_DIR, Variant.MTB) == f"{BUILT}-2"
    # A third removes the first copy, which nothing serves, and takes no id used before.
    fix(fix.undo_file.read_text(), undo=True)
    run("--confirm")
    assert stress_edits.router_levels() == {OTHER_WAY: 4}
    assert graph(f"{BUILT}-3").exists()
    assert not graph(FIXED).exists() and graph(f"{BUILT}-2").exists() and graph(BUILT).exists()


def test_undoing_the_fix_gives_the_built_graphs_back(fix, host) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    run("--confirm")
    out = fix(fix.undo_file.read_text(), undo=True)
    assert "run spot_fix_routers" in out, "the routers still hold the undone level"
    assert stress_edits.routing_pending(WAY)
    run("--confirm")
    assert tiles.links(django_settings.TILES_DIR, Variant.PAVED) == tiles.TileLinks(BUILT, OLD)
    assert not stress_edits.routing_pending(WAY)


def test_undo_serves_the_built_graphs_and_leaves_the_map(fix, host) -> None:  # noqa: F811
    with pytest.raises(CommandError, match="no spot fix to undo"):
        run("--undo")
    fix(document(row(tier=4)))
    before = state()
    run("--confirm")
    fixed = state()
    assert "dry run" in run("--undo")
    assert state() == fixed
    run("--undo", "--confirm")
    after = state()
    assert (after["links"], after["rows"]) == (before["links"], before["rows"])
    assert stress_edits.routing_pending(WAY)


@pytest.mark.parametrize("step", ["write", "links", "rows"])
def test_a_failure_leaves_everything_as_it_was(fix, host, monkeypatch, step) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    before = state()
    calls = []

    def fail_on(number, real):
        def wrapped(*args, **kwargs):
            calls.append(1)
            if len(calls) == number:
                raise OSError("the disk said no")
            return real(*args, **kwargs)

        return wrapped

    if step == "write":
        monkeypatch.setattr(graph_patch, "write_graph", fail_on(3, graph_patch.write_graph))
    elif step == "links":
        monkeypatch.setattr(tiles, "_replace_symlink", fail_on(3, tiles._replace_symlink))
    else:
        monkeypatch.setattr(promotion.timezone, "now", fail_on(2, timezone.now))
    with pytest.raises(CommandError, match="nothing served was changed: the disk said no"):
        run("--confirm")
    assert len(calls) >= 2 and state() == before


def test_graphs_already_served_are_never_removed(fix, host, monkeypatch) -> None:  # noqa: F811
    fix(document(row(tier=4)))

    def broken(*args, **kwargs):
        raise OSError("no audit row")

    monkeypatch.setattr(router_fix.audit, "record", broken)
    with pytest.raises(CommandError, match=f"now {FIXED}, but a later step failed: no audit row"):
        run("--confirm")
    assert (tiles.current_dir(django_settings.TILES_DIR, Variant.MTB) / "tiles.tar").is_file()
    assert not stress_edits.routing_pending(WAY)


def test_an_undo_that_fails_keeps_the_journal_and_the_graphs(fix, host, monkeypatch) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    real = tiles._replace_symlink
    calls = []

    def broken(link, target):
        calls.append(target)
        if len(calls) > 2:
            raise OSError("read-only now")
        real(link, target)

    monkeypatch.setattr(tiles, "_replace_symlink", broken)
    with pytest.raises(CommandError, match="half-restored"):
        run("--confirm")
    assert graph(FIXED).is_dir()
    assert promotion.interrupted_swap(django_settings.TILES_DIR)
    with pytest.raises(CommandError, match="neither finished nor undid itself"):
        run("--confirm")


def test_a_rollback_after_it_goes_to_the_build_before(fix, host) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    run("--confirm")
    retired = django_settings.SEGMENT_SCHEMA_RETIRED
    try:
        create_segment_schema(retired)
        make_segment(retired, OTHER_WAY, tier=1)
        call_command("rollback_rebuild", "--confirm", stdout=io.StringIO())
        assert live_row(fix.schema, OTHER_WAY)["stress_tier"] == 1, "the older table is live"
    finally:
        drop_segment_schema(retired)
        drop_segment_schema(django_settings.SEGMENT_SCHEMA_STAGING)
    assert tiles.links(django_settings.TILES_DIR, Variant.STANDARD) == tiles.TileLinks(OLD, None)
    assert set(ValhallaUpstream.objects.values_list("build_id", flat=True)) == {OLD}


def test_what_it_refuses(fix, host, settings, monkeypatch) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    before = state()

    def refused(match: str) -> None:
        for args in ((), ("--confirm",)):
            with pytest.raises(CommandError, match=match):
                run(*args)
        assert state() == before

    with monkeypatch.context() as patch:
        job = type("Job", (), {"id": 5, "status": "doing"})
        patch.setattr("core.runs.jobs_in_flight", lambda task: [job])
        refused("a rebuild is doing")
    with monkeypatch.context() as patch:
        patch.setattr(tiles, "unwritable_link_dirs", lambda root: ["standard (read-only)"])
        refused("run it at home")
    with monkeypatch.context() as patch:
        usage = type(shutil.disk_usage("/"))
        patch.setattr(router_fix.shutil, "disk_usage", lambda path: usage(1000, 900, 100))
        refused("needs")
    with monkeypatch.context() as patch:
        patch.setattr(router_fix.shutil, "which", lambda name: None)
        refused("valhalla_build_tiles is not here")
    with router_fix._alone():
        refused("another spot_fix_routers is running")
    os.utime(settings.REBUILD_SOURCE_PBF)
    os.utime(graph(BUILT) / "build-config.json", (5, 5))
    refused("was replaced since")
    # The build is another computer's, so the extract here is not known to be its own.
    os.utime(settings.REBUILD_SOURCE_PBF, (1, 1))
    ScheduledRun.objects.all().delete()
    refused("its OSM extract is not known")
    # A cloud build's own extract is kept by its build id.
    cloud = settings.REBUILD_WORK_DIR / "cloud-extracts" / BUILT
    cloud.mkdir(parents=True)
    (cloud / "source.osm.pbf").write_bytes(b"osm")
    run()
    moved = graph(BUILT, Variant.MTB) / "tiles.tar"
    moved.rename(moved.with_name("gone"))
    refused("graphs are gone for mtb")
    tiles._replace_symlink(settings.TILES_DIR / "mtb" / "current", OLD)
    with pytest.raises(CommandError, match="not all on one build"):
        run()


def columns(schema, way: int, **values) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {schema}.segment SET {', '.join(f'{c} = %s' for c in values)} "
            "WHERE osm_way_id = %s",
            [*values.values(), way],
        )


FACTS = {"facility": "lane", "hazard": "osm:rails", "car_free_when": ["weekend"]}


@pytest.mark.parametrize(
    ("case", "taken"),
    [
        ("facts", {**dict(facility="lane", hazard=True), "car_free": frozenset(["weekend"])}),
        ("pavement", {"surveyed": True}),
        ("hazard on one piece", "only part of it has a hazard"),
        ("levels", "more than one level"),
        ("access row", "who may ride it"),
        ("another map", "changed on another map"),
        ("gone", "not on the live map"),
        ("undone", None),
    ],
)
def test_how_a_changed_road_is_taken(fix, host, case, taken) -> None:  # noqa: F811
    """As a way to fix with what the table says of it, left for the build, or not at all."""
    if case in ("hazard on one piece", "levels"):
        make_segment(fix.schema, WAY, 3, ordinal=1)
    fix(document(row(tier=4)))
    if case == "facts":
        columns(fix.schema, WAY, **FACTS)
    elif case == "pavement":
        columns(fix.schema, WAY, pavement_pci=50)
    elif case == "hazard on one piece":
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {fix.schema}.segment SET hazard = 'osm:rails' WHERE osm_way_id = %s "
                "AND ordinal = 1",
                [WAY],
            )
    elif case == "levels":
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {fix.schema}.segment SET stress_tier = 2 WHERE ordinal = 1")
    elif case == "access row":
        # In force or not: it may have been when the graphs were built.
        Override.objects.create(kind="access", osm_way_id=WAY, value={"bicycle": "yes"})
    elif case == "another map":
        StressEdit.objects.update(applied_to=1)
    elif case == "gone":
        with connection.cursor() as cursor:
            cursor.execute(f"DELETE FROM {fix.schema}.segment WHERE osm_way_id = %s", [WAY])
    elif case == "undone":
        fix(fix.undo_file.read_text(), undo=True)
    out = run()
    if isinstance(taken, dict):
        assert host == [[graph_patch.Way(WAY, 3, 4, **taken)]]
    else:
        assert host == [[]] and "up to date" in out
        assert (f"way {WAY}: left for the next build" in out) == bool(taken)
        assert (taken or "") in out


def test_a_road_left_after_an_earlier_fix_is_said_to_go_back(fix, host) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    run("--confirm")
    Override.objects.create(kind="access", osm_way_id=WAY, value={"bicycle": "yes"})
    assert "the routers go back to the level it was built with" in run()


@pytest.mark.parametrize(
    ("built", "now", "listed"),
    [
        ((3, False), (4, False), True),
        ((3, False), (3, True), False),
        ((1, False), (2, False), False),
        ((3, False), (2, True), True),
        ((4, False), (4, True), True),
    ],
)
def test_the_sidewalks_a_build_might_price_anew_are_listed(
    fix,  # noqa: F811
    host,
    built,
    now,
    listed,
) -> None:
    """Only beside a road that crossed a level the build decides on them at."""
    beside = {
        555: {"map_class": "hidden"},
        556: {"facility": "none"},  # bicycle=yes and segregated=no, say
        557: {"facility": "protected", "sidepath_name": "Side path along X"},
        558: {"facility": "path"},  # a trail
    }
    for way, values in beside.items():
        values = {"facility": "path", "is_trail_class": True, **values}
        make_segment(fix.schema, way, 1, lat=LAT + 0.0001, **values)
    make_segment(fix.schema, 559, 1, lat=LAT + 0.01, is_trail_class=True, facility="none")
    make_segment(fix.schema, 560, 1, lat=LAT + 0.0001, facility="none")
    columns(fix.schema, WAY, stress_tier=built[0], stress_half=built[1])
    fix(document(row(tier=now[0], **({"half": True} if now[1] else {}))))
    out = run()
    assert ("next build: 555, 556, 557. Others farther along may too" in out) == listed
    assert ("sidewalks and side paths" in out) == listed
    # Nothing is decided on a trail's level.
    columns(fix.schema, WAY, is_trail_class=True)
    assert "sidewalks and side paths" not in run()


@pytest.mark.parametrize("case", ["new map", "graphs swapped"])
def test_a_map_that_moves_while_it_runs_stops_it(fix, host, monkeypatch, case) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    real = graph_patch.write_graph

    def write(*args):
        real(*args)
        if case == "new map":
            monkeypatch.setattr(stress_edits, "live_oid", lambda schema: 1)
        else:
            for variant in Variant:
                tiles._replace_symlink(
                    django_settings.TILES_DIR / variant.value / tiles.CURRENT, OLD
                )

    monkeypatch.setattr(graph_patch, "write_graph", write)
    with pytest.raises(CommandError, match="nothing changed: .*swapped.* while this ran"):
        run("--confirm")
    assert not graph(FIXED).exists()


def test_an_id_is_never_used_twice(fix, host) -> None:  # noqa: F811
    """A router not restarted since may still run on the graphs that had it."""
    fix(document(row(tier=4)))
    run("--confirm")
    run("--undo", "--confirm")
    for variant in Variant:
        shutil.rmtree(graph(FIXED, variant))
    assert f"{BUILT} -> {BUILT}-2" in run()
    AuditLogEntry.objects.all().delete()
    for variant in Variant:  # a link to a folder that is gone counts too
        tiles._replace_symlink(
            django_settings.TILES_DIR / variant.value / tiles.PREVIOUS, f"{BUILT}-6"
        )
    assert f"{BUILT} -> {BUILT}-7" in run()


def test_a_journal_that_cannot_be_put_back_is_explained(fix, host, monkeypatch, caplog) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    last = {"format": 1, "state": promotion.SWAPPED, "build_id": BUILT, "job_id": 77}
    checkpoint.atomic_write_json(promotion.swap_journal_path(django_settings.TILES_DIR), last)
    real = checkpoint.atomic_write_json

    def write(path, payload):
        if payload == last:
            raise OSError("the disk said no")
        real(path, payload)

    monkeypatch.setattr(checkpoint, "atomic_write_json", write)
    assert f"{BUILT} -> {FIXED}" in run("--confirm")
    assert tiles.promoted_build_id(django_settings.TILES_DIR, Variant.MTB) == FIXED
    assert "every graph link and settings row is in place" in caplog.text
    assert '"job_id": 77' in caplog.text


def test_a_model_graph_that_does_not_build_changes_nothing(fix, host, monkeypatch) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    before = state()

    def broken(*args):
        output = tiles.CommandOutput("", "out of memory")
        raise pipeline_run.CommandFailed(["valhalla_build_tiles"], 137, output)

    monkeypatch.setattr(graph_patch, "plan", broken)
    with pytest.raises(CommandError, match="(?s)nothing served was changed: .*out of memory"):
        run("--confirm")
    assert state() == before


def test_every_change_of_level_since_the_build_is_taken(fix, host) -> None:  # noqa: F811
    """The road panel's as well, but none from before the table's build read the rows."""
    fix(document(row(tier=4)))
    StressEdit.objects.update(at=timezone.now() - timezone.timedelta(days=9))
    LiveEditGeneration.objects.update(overrides_read_at=timezone.now())
    assert "up to date" in run("--confirm")
    assert host == [[]]


def test_the_tile_layout_is_the_vendored_valhallas() -> None:
    pinned = (django_settings.BASE_DIR / "valhalla" / "vendor" / "VERSION").read_text().strip()
    assert graph_patch.LAYOUT == pinned


def test_a_bit_outside_the_levels_is_refused(tmp_path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.write_bytes(bytes(64))
    new.write_bytes(bytes(16) + b"\x02" + bytes(47))
    assert graph_patch.differences(old, new, {16: 0xFF}) == 1
    for allowed in ({}, {16: 0x01}, {8: 0xFF}):
        with pytest.raises(graph_patch.Refused, match="outside the levels' bits"):
            graph_patch.differences(old, new, allowed)


CALM, BUSY, OTHER = 25, 140, 60  # speeds, the first byte of an edge's word 2


@pytest.mark.parametrize(
    ("built", "new", "found"),
    [
        ({None: CALM}, {None: BUSY}, BUSY),
        ({None: BUSY}, {None: BUSY}, "do not explain"),
        ({None: CALM | 1 << 40}, {None: BUSY}, "do not explain"),
        ({None: None}, {None: BUSY}, "do not explain"),
        ({None: CALM}, {None: BUSY | 1 << 40}, "Avoid"),
        ({None: CALM, "poor": CALM}, {None: BUSY, "poor": BUSY}, BUSY),
        ({None: CALM, "poor": CALM}, {None: BUSY, "poor": OTHER}, "two ways"),
        ({None: CALM, "poor": BUSY}, {None: BUSY, "poor": OTHER}, BUSY),
    ],
)
def test_an_edge_is_changed_only_from_the_copy_it_equals(built, new, found) -> None:
    def words(second):
        return None if second is None else (0, 0, second, 0, 0, 0)

    made = graph_patch._new_words(
        graph_patch.Edge(WAY, 0, words(CALM), False),
        lambda step, band: words((built if step == 2 else new)[band]),
        list(built),
        graph_patch.Way(WAY, 2, 4),
    )
    assert found in made if isinstance(found, str) else made == words(found)


def test_a_map_that_is_only_packed_is_refused_with_the_way_out(fix, host, settings) -> None:  # noqa: F811
    fix(document(row(tier=4)))
    store = settings.TILES_DIR / "shared" / BUILT
    store.mkdir(parents=True)
    (store / "store.bin").write_bytes(b"store")
    for variant in Variant:
        (store / f"{variant.value}.map").write_bytes(b"map")
        (graph(BUILT, variant) / "tiles.tar").unlink()
    before = state()
    for args in ((), ("--confirm",)):
        with pytest.raises(CommandError, match=f"pack_graphs.py unpack --build {BUILT}"):
            run(*args)
    assert state() == before
