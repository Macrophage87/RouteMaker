"""The rebuild's save points before the classification checkpoint (the owner, 2026-12-24:
"make sure that we make these large builds spot capable, so we can redo if anything gets
taken back"; docs/OPERATIONS.md, "Rebuild checkpoints").

The rebuild's machine is taken back at a chosen moment (`Reclaimed`, which no handler
catches, or a real SIGKILL) and the job's next attempt must end with the staging tables and
the variant extracts of an attempt nobody interrupted, having repeated only what the last
save point does not hold. The map is a small street grid over the District line
(`build_city_extract`), so every derive step has rows to change.
"""

from __future__ import annotations

import dataclasses
import json
import os
import signal
import tempfile
from collections.abc import Callable
from pathlib import Path

import osmium
import pytest
import test_rebuild_checkpoints as base
from django.conf import settings
from django.db import connection
from rebuild_fixtures import (
    extract_header,
    install_source_extract,
    roomy_disk,
    state_polygons,
    write_reference_data,
)
from test_rebuild_checkpoints import FIRST, JOB, THROUGH_CLASSIFICATION, Env, attempt

from pipeline import checkpoint, context_store, extract, tiles
from pipeline.checkpoint import CLASSIFIED, FACILITIES, OVERRIDES, SAVE_POINTS, SEGMENTS
from pipeline.extract import close_writer
from pipeline.rebuild import Stage
from pipeline.variants import Variant

pytestmark = pytest.mark.django_db(transaction=True)

SIDE = 12
STEP = 0.0022  # about 210 yards north-south
SOUTH, WEST = 38.890, -77.018  # the grid spans the line at -77.00
NOTHING_MORE = frozenset(set(Stage) - {Stage.FETCH_EXTRACT})
# The staging tables the served map is made of; `rebuild_step` is the rebuild's own.
TABLES = (
    "segment",
    "offline_way",
    "offline_place",
    "offline_barred",
    "offline_sign",
    "border_crossing",
)


class Reclaimed(BaseException):
    """The machine is gone: no `except Exception` sees it, and a transaction it interrupts
    never commits."""


def node_at(row: int, column: int) -> int:
    return 1 + row * SIDE + column


def build_city_extract(path: Path) -> None:
    """A street grid with busy and calm streets, painted and separate bike lanes, sidewalks,
    a named trail in pieces with a bridge, a route relation, stubs, ramps and places."""
    Path(path).unlink(missing_ok=True)
    writer = osmium.SimpleWriter(str(path), header=extract_header())
    mutable = osmium.osm.mutable
    nodes: dict[int, tuple[float, float, dict]] = {}
    ways: dict[int, tuple[list[int], dict]] = {}
    for row in range(SIDE):
        for column in range(SIDE):
            tags = {"name": f"Place {row}", "place": "neighbourhood"} if row == column else {}
            nodes[node_at(row, column)] = (WEST + column * STEP, SOUTH + row * STEP, tags)
    classes = ("residential", "secondary", "residential", "tertiary", "primary", "residential")
    speeds = {"secondary": "35 mph", "tertiary": "30 mph", "primary": "40 mph"}
    # Two lanes, one broken over two blocks and one over a single short one, which is joined.
    lanes = {(2, b) for b in range(SIDE - 1) if b not in (4, 5)}
    lanes |= {(7, b) for b in range(SIDE - 1) if b != 8}
    for line in range(SIDE):
        highway = classes[line % len(classes)]
        for block in range(SIDE - 1):
            for along, offset in ((True, 1000), (False, 3000)):
                ends = (
                    [node_at(line, block), node_at(line, block + 1)]
                    if along
                    else [node_at(block, line), node_at(block + 1, line)]
                )
                tags = {"highway": highway, "name": f"{'Street' if along else 'Avenue'} {line}"}
                if highway in speeds:
                    tags |= {"maxspeed": speeds[highway], "lanes": "4"}
                if along and (line, block) in lanes:
                    tags["cycleway"] = "lane"
                if not along and line == 5 and block % 5 != 4:
                    tags["cycleway:right"] = "track"
                if along and line == 9 and block < 2:
                    tags["highway"] = "primary_link"
                ways[offset + line * 20 + block] = (ends, tags)
    # A trail 12 yards north of a street, in five pieces, one a bridge; two ends join the grid.
    trail = [500 + i for i in range(6)]
    for i, node in enumerate(trail):
        nodes[node] = (WEST + i * 2 * STEP, SOUTH + 3 * STEP + 0.0001, {})
    trail[-1] = node_at(3, 10)
    for i in range(5):
        tags = {"highway": "cycleway", "surface": "asphalt", "name": "Grid Trail"}
        if i == 2:
            tags["bridge"] = "yes"
        else:
            tags["osmc:symbol"] = "blue:white:blue_bar"  # the bridge takes it (derive_blazes)
        ways[5000 + i] = (trail[i : i + 2], tags)
    # A short unnamed path off by itself, a sidewalk, a footway, and a mountain-bike trail.
    for i in range(8):
        nodes[520 + i] = (WEST + i * STEP, SOUTH + (SIDE + 1) * STEP, {})
    ways[5100] = ([520, 521], {"highway": "path", "bicycle": "yes"})
    ways[5101] = ([522, 523], {"highway": "path", "mtb:scale": "2", "surface": "dirt"})
    ways[5102] = ([523, 524, 525], {"highway": "cycleway"})
    ways[5103] = ([node_at(0, 0), 520], {"highway": "footway", "footway": "sidewalk"})
    ways[5104] = ([525, node_at(SIDE - 1, 6)], {"highway": "residential", "name": "Join Lane"})
    # A ring street on its own: no dead end, and drawn alone at zoom 12-13 (mark_street_strays).
    for i, (dx, dy) in enumerate(((0, 0), (1, 0), (1, 1))):
        nodes[540 + i] = (WEST + dx * STEP, SOUTH + (SIDE + 3 + dy) * STEP, {})
    ways[5105] = ([540, 541, 542, 540], {"highway": "residential", "name": "Ring Court"})
    try:
        for node_id in sorted(nodes):
            lon, lat, tags = nodes[node_id]
            writer.add_node(mutable.Node(id=node_id, location=(lon, lat), tags=tags, version=1))
        for way_id in sorted(ways):
            ends, tags = ways[way_id]
            writer.add_way(mutable.Way(id=way_id, nodes=ends, tags=tags, version=1))
        writer.add_relation(
            mutable.Relation(
                id=1,
                members=[("w", 5000 + i, "") for i in range(5)],
                tags={"type": "route", "route": "bicycle", "network": "rcn", "name": "Grid Route"},
                version=1,
            )
        )
    finally:
        close_writer(writer)


def bikeshare_trips(reference: Path) -> None:
    corners = [(0, 0), (0, SIDE - 1), (SIDE - 1, 0), (SIDE - 1, SIDE - 1), (5, 2), (2, 9)]
    docks = [
        [str(i), WEST + column * STEP, SOUTH + row * STEP]
        for i, (row, column) in enumerate(corners)
    ]
    pairs = [[i, j, 900 + 300 * i + 100 * j] for i in range(6) for j in range(i + 1, 6)]
    (reference / "bikeshare-trips.json").write_text(
        json.dumps({"stations": docks, "pairs": pairs, "days": 30})
    )


@pytest.fixture
def states():
    yield from state_polygons()


@pytest.fixture
def env(segment_schemas, states):
    from django.utils import timezone

    from core.models import Override

    Override.objects.create(
        kind="stress",
        osm_way_id=1025,
        value={"tier": 2},
        reason="test",
        evidence="test",
        approved=True,
        approved_at=timezone.now(),
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = install_source_extract(root / "extracts", build=build_city_extract)
        volume = [
            {
                "id": "a",
                "coordinates": [[WEST, SOUTH + STEP], [WEST + 5 * STEP, SOUTH + STEP]],
                "aadt": 14000,
                "source": "ddot",
                "agency": "ddot",
                "year": 2024,
            }
        ]
        reference = write_reference_data(root, urban=range(1000, 5200), volume=volume)
        bikeshare_trips(reference)
        code_roots = {}
        for name in ("src", "fixtures", "lua", "valhalla"):
            code_roots[name] = root / "code" / name
            code_roots[name].mkdir(parents=True)
            (code_roots[name] / "a.txt").write_text(f"{name} v1")
        yield Env(source, root, reference, code_roots)


def staging_tables() -> dict[str, list[str]]:
    """Every row of every staging table as text, its ids among them, sorted."""
    found = {}
    with connection.cursor() as cursor:
        for table in TABLES:
            cursor.execute(
                f"SELECT t::text FROM {settings.SEGMENT_SCHEMA_STAGING}.{table} AS t ORDER BY 1"
            )
            found[table] = [row[0] for row in cursor.fetchall()]
    return found


def extracts(env: Env) -> dict[str, str]:
    return {v.value: checkpoint.sha256_file(env.work / f"{v.value}.osm.pbf") for v in Variant}


def written(env: Env) -> list[str]:
    """The save points on disk, by their manifests, and that no other's files are left."""
    directory = env.work / "checkpoint"
    names = [name for name in SAVE_POINTS if (directory / f"{name}.json").is_file()]
    folders = {path.name for path in directory.iterdir() if path.is_dir()}
    assert folders <= set(names), f"files with no manifest: {folders - set(names)}"
    return names


def wrap_handlers(monkeypatch, change: Callable[[object, dict], None]) -> None:
    """Have `attempt` run its handlers as `change(context, handlers)` leaves them."""
    real = base.build_handlers

    def building(context, **kwargs):
        handlers = real(context, **kwargs)
        change(context, handlers)
        return handlers

    monkeypatch.setattr(base, "build_handlers", building)


def reclaimed_after(env: Env, monkeypatch, stage: Stage) -> list:
    """An attempt whose machine goes the moment `stage` has finished; its context."""
    seen = []

    def change(context, handlers) -> None:
        seen.append(context)
        handler = handlers[stage]

        def last() -> None:
            handler()
            raise Reclaimed

        handlers[stage] = last

    with monkeypatch.context() as patch:
        wrap_handlers(patch, change)
        with pytest.raises(Reclaimed):
            outcome = attempt(env, skip=THROUGH_CLASSIFICATION)
            pytest.fail(f"not reclaimed: {outcome.error}")
    return seen


@pytest.fixture
def stages_run(monkeypatch):
    """The work done, by name, from here on: what a resumed attempt repeated."""
    from pipeline import run

    done: list[str] = []
    for owner, name in (
        (run.source_read, "read_source"),
        (run.conflation, "conflate"),
        (run.rematch, "resolve"),
        (run.restricted_areas, "restricted_areas"),
        (run.extract.ExtractWriters, "submit"),
        (run.writers.SegmentWriter, "close"),
        *DERIVE,
    ):
        real = getattr(owner, name)

        def counting(*args, _real=real, _name=name, **kwargs):
            done.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(owner, name, counting)
    return done


def _derive_steps() -> list[tuple[object, str]]:
    from pipeline import (
        bike_network,
        bikeshare_corridors,
        commuter_streets,
        major_corridors,
        trail_routes,
    )

    return [
        (trail_routes, "derive_trail_runs"),
        (trail_routes, "derive_blazes"),
        (trail_routes, "derive_calm_runs"),
        (trail_routes, "derive_roadside"),
        (major_corridors, "apply"),
        (bikeshare_corridors, "derive"),
        (bikeshare_corridors, "tidy"),
        (bike_network, "connect"),
        (bike_network, "mark"),
        (bike_network, "mark_main"),
        (commuter_streets, "apply"),
        (bike_network, "mark_strays"),
        (bike_network, "mark_street_strays"),
    ]


DERIVE = _derive_steps()
DERIVE_NAMES = [name for _, name in DERIVE]


@pytest.fixture
def uninterrupted(env):
    """The staging tables and extracts of an attempt nobody interrupted, then a clean slate."""
    whole = attempt(env, skip=THROUGH_CLASSIFICATION)
    assert whole.error is None, whole.error
    assert written(env) == [CLASSIFIED]
    answer = staging_tables(), extracts(env)
    assert len(answer[0]["segment"]) > 250 and answer[0]["border_crossing"]
    assert answer[0]["offline_way"] and answer[0]["offline_place"]
    checkpoint.reset_checkpoints(env.work)
    for variant in Variant:
        (env.work / f"{variant.value}.osm.pbf").unlink()
    return answer


def finish(env: Env, answer, resumed_from: str | None, *, build: str = FIRST):
    """The job's next attempt, from `resumed_from`, ends where the uninterrupted one did."""
    second = attempt(env, build_id=None, skip=THROUGH_CLASSIFICATION)
    assert second.error is None, second.error
    assert second.context.resumed_from == resumed_from
    if resumed_from is not None:
        assert second.context.build_id == build
        assert not second.context.resume_refused
    tables, pbfs = staging_tables(), extracts(env)
    for table in TABLES:
        assert tables[table] == answer[0][table], table
    assert pbfs == answer[1]
    assert written(env) == [CLASSIFIED], "each save point went when the next was written"
    return second


# --- The derive steps have something to do ------------------------------------------------


def test_the_city_gives_every_derive_step_rows_to_change(env) -> None:
    """A kill inside a step that changes nothing would prove nothing."""
    from pipeline import commuter_streets, run

    changed: dict[str, bool] = {}
    with pytest.MonkeyPatch.context() as patch:
        for owner, name in DERIVE:
            real = getattr(owner, name)

            def watched(*args, _real=real, _name=name, **kwargs):
                before = staging_tables()["segment"]
                result = _real(*args, **kwargs)
                changed[_name] = staging_tables()["segment"] != before
                return result

            patch.setattr(owner, name, watched)
        corridors = lambda ways, *_: ({1020: "Street 1", 1021: "Street 1"}, {})  # noqa: E731
        patch.setattr(run.major_corridors, "way_ids", corridors)
        # The checked-in lists are of real ways, none of them in this city.
        shown = commuter_streets.Streets({10: frozenset({1022})}, {})
        patch.setattr(commuter_streets, "load", lambda: shown)
        assert attempt(env, skip=THROUGH_CLASSIFICATION).error is None
    assert changed == dict.fromkeys(DERIVE_NAMES, True)


# --- A reclaim at each stage --------------------------------------------------------------

BEFORE_ANY = (
    Stage.FETCH_EXTRACT,
    Stage.LOAD_REFERENCE_DATA,
    Stage.CONFLATE_VOLUME,
    Stage.CLASSIFY_STRESS,
    Stage.TAG_JURISDICTIONS,
    Stage.APPLY_OVERRIDES,
)
KEPT_AFTER = {
    Stage.INSERT_BORDER_NODES: OVERRIDES,
    Stage.INJECT_TAGS: FACILITIES,
    Stage.WRITE_SEGMENTS: SEGMENTS,
    Stage.VALIDATE_SEGMENTS: CLASSIFIED,
}
REPEATED = {
    OVERRIDES: ["restricted_areas", "submit", "close", *DERIVE_NAMES],
    FACILITIES: ["submit", "close", *DERIVE_NAMES],
    SEGMENTS: [],
    CLASSIFIED: [],
}


@pytest.mark.parametrize("stage", BEFORE_ANY, ids=lambda stage: stage.value)
def test_a_reclaim_before_the_first_save_point_starts_over(
    env, uninterrupted, monkeypatch, stage
) -> None:
    reclaimed_after(env, monkeypatch, stage)
    assert written(env) == [] if (env.work / "checkpoint").is_dir() else True
    finish(env, uninterrupted, None)


@pytest.mark.parametrize("stage", KEPT_AFTER, ids=lambda stage: stage.value)
def test_a_reclaim_after_a_stage_repeats_only_what_no_save_point_holds(
    env, uninterrupted, monkeypatch, stages_run, stage
) -> None:
    kept = KEPT_AFTER[stage]
    reclaimed_after(env, monkeypatch, stage)
    assert written(env) == [kept]
    stages_run.clear()
    finish(env, uninterrupted, kept)
    assert list(dict.fromkeys(stages_run)) == REPEATED[kept]


@pytest.mark.parametrize(
    ("owner", "name", "kept"),
    [
        ("extract.ExtractWriters", "submit", FACILITIES),
        ("writers.SegmentWriter", "close", FACILITIES),
        ("writers", "mark_links", FACILITIES),
        ("", "closure_probes", FACILITIES),
        ("mass_capacity", "capacity_summary", SEGMENTS),
    ],
)
def test_a_reclaim_in_the_middle_of_a_stage(
    env, uninterrupted, monkeypatch, owner, name, kept
) -> None:
    """The staging schema and the extracts are then half written, or of the stage after the
    save point: a resume makes them again."""
    from pipeline import run

    for part in owner.split(".") if owner else ():
        run = getattr(run, part)
    real = getattr(run, name)

    def dies(*args, **kwargs):
        real(*args, **kwargs)
        raise Reclaimed

    with monkeypatch.context() as patch:
        patch.setattr(run, name, dies)
        with pytest.raises(Reclaimed):
            attempt(env, skip=THROUGH_CLASSIFICATION)
    assert written(env) == [kept]
    finish(env, uninterrupted, kept)


# --- A reclaim in each derive step --------------------------------------------------------


@pytest.mark.parametrize("step", range(len(DERIVE)), ids=DERIVE_NAMES)
def test_a_reclaim_in_a_derive_step_repeats_that_step_and_the_ones_after(
    env, uninterrupted, monkeypatch, stages_run, step
) -> None:
    """The step has written its rows and not committed them: they are gone, and the steps
    before it, each committed with its record, are not run again."""
    owner, name = DERIVE[step]
    real = getattr(owner, name)

    def dies(*args, **kwargs):
        real(*args, **kwargs)
        raise Reclaimed

    with monkeypatch.context() as patch:
        patch.setattr(owner, name, dies)
        with pytest.raises(Reclaimed):
            attempt(env, skip=THROUGH_CLASSIFICATION)
    stages_run.clear()
    finish(env, uninterrupted, SEGMENTS)
    assert stages_run == DERIVE_NAMES[step:]


def test_a_killed_process_in_a_derive_step_leaves_what_a_resume_needs(
    env, uninterrupted, monkeypatch
) -> None:
    """The same with a real SIGKILL: no `finally`, no rollback sent, no buffer flushed."""
    from pipeline import bike_network

    real = bike_network.mark

    def killed(schema: str):
        real(schema)
        os.kill(os.getpid(), signal.SIGKILL)

    connection.close()
    child = os.fork()
    if child == 0:
        try:
            monkeypatch.setattr(bike_network, "mark", killed)
            attempt(env, skip=THROUGH_CLASSIFICATION)
        finally:
            os._exit(1)
    _, status = os.waitpid(child, 0)
    assert os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGKILL
    assert written(env) == [SEGMENTS]
    finish(env, uninterrupted, SEGMENTS)


def test_a_reclaim_between_the_token_and_the_classification_manifest_keeps_the_segments(
    env, uninterrupted, monkeypatch
) -> None:
    """The classification is stamped with the segments' own token, so the save point it
    replaces still matches the staging schema until its manifest is written."""
    real = checkpoint.atomic_write_json

    def dies(path, payload):
        if Path(path).name == "classification.json":
            raise Reclaimed
        real(path, payload)

    with monkeypatch.context() as patch:
        patch.setattr(checkpoint, "atomic_write_json", dies)
        with pytest.raises(Reclaimed):
            attempt(env, skip=THROUGH_CLASSIFICATION)
    assert written(env) == [SEGMENTS]
    finish(env, uninterrupted, SEGMENTS)


@pytest.mark.parametrize("name", [OVERRIDES, FACILITIES])
def test_a_reclaim_while_a_save_point_is_written_leaves_the_one_before(
    env, uninterrupted, monkeypatch, name
) -> None:
    real = checkpoint.atomic_write_json

    def dies(path, payload):
        if Path(path).name == f"{name}.json":
            raise Reclaimed
        real(path, payload)

    with monkeypatch.context() as patch:
        patch.setattr(checkpoint, "atomic_write_json", dies)
        with pytest.raises(Reclaimed):
            attempt(env, skip=THROUGH_CLASSIFICATION)
    before = [OVERRIDES] if name == FACILITIES else []
    assert [n for n in SAVE_POINTS if checkpoint.read_save_point(env.work, n)] == before
    finish(env, uninterrupted, before[0] if before else None)


def test_two_reclaims_in_one_build(env, uninterrupted, monkeypatch) -> None:
    reclaimed_after(env, monkeypatch, Stage.INSERT_BORDER_NODES)
    (context,) = reclaimed_after(env, monkeypatch, Stage.INJECT_TAGS)
    assert context.resumed_from == OVERRIDES and written(env) == [FACILITIES]
    (context,) = reclaimed_after(env, monkeypatch, Stage.WRITE_SEGMENTS)
    assert context.resumed_from == FACILITIES and written(env) == [SEGMENTS]
    finish(env, uninterrupted, SEGMENTS)


def test_a_resume_on_a_machine_with_no_staging_schema(env, uninterrupted, monkeypatch) -> None:
    """The in-memory save points name no staging schema and bring back what it held."""
    reclaimed_after(env, monkeypatch, Stage.INJECT_TAGS)
    assert checkpoint.read_save_point(env.work, FACILITIES)["staging"] is None
    base.sql(f"DROP SCHEMA {settings.SEGMENT_SCHEMA_STAGING} CASCADE")
    finish(env, uninterrupted, FACILITIES)


def test_a_resumed_build_goes_on_to_the_swap_without_the_step_record(env, monkeypatch) -> None:
    reclaimed_after(env, monkeypatch, Stage.WRITE_SEGMENTS)
    second = attempt(env, build_id=None, skip=frozenset())
    assert second.error is None and second.report.succeeded
    assert not checkpoint.has_step_table(settings.SEGMENT_SCHEMA_LIVE)
    assert not list((env.work / "checkpoint").iterdir())


# --- What the manifests say ---------------------------------------------------------------


@pytest.mark.parametrize("stage", KEPT_AFTER, ids=lambda stage: stage.value)
def test_a_manifest_names_every_file_a_copy_would_need(env, monkeypatch, stage) -> None:
    """The contract the copy to S3 reads (each `<name>.json` in `rebuild/checkpoint`)."""
    name = KEPT_AFTER[stage]
    (context,) = reclaimed_after(env, monkeypatch, stage)
    manifest = json.loads((env.work / "checkpoint" / f"{name}.json").read_text())
    assert manifest["format"] == checkpoint.FORMAT and manifest["build_id"] == FIRST
    assert manifest["job_id"] == JOB and manifest["run_key"] is None and manifest["written_at"]
    listed = manifest["files"]
    for relative, facts in listed.items():
        path = env.root / relative
        assert facts == {
            "size": path.stat().st_size,
            "sha256": checkpoint.sha256_file(path),
            "mtime_ns": path.stat().st_mtime_ns,
        }
    own = {f"work/{v.value}.osm.pbf" for v in Variant}
    if name in (OVERRIDES, FACILITIES):
        own = {f"work/checkpoint/{name}/{f}" for f in ("context.pickle.gz", "offline-place.copy")}
        assert manifest["staging"] is None
    else:
        assert set(manifest["staging"]) == {
            "schema",
            "segment_rows",
            "border_crossing_rows",
            "token",
        }
        assert base.staging_comment().endswith(manifest["staging"]["token"])
    if name == SEGMENTS:
        own.add("work/checkpoint/segments/state.json")
    assert set(listed) == own


def test_the_census_counts_go_with_every_save_point(env, monkeypatch) -> None:
    """The box sends `setting.json` home after the build, and only LOAD_REFERENCE_DATA makes
    it."""

    def change(context, handlers) -> None:
        load = handlers[Stage.LOAD_REFERENCE_DATA]

        def counted() -> None:
            load()
            if not context.resumed:
                (env.work / "setting.json").write_text("{}")

        handlers[Stage.LOAD_REFERENCE_DATA] = counted

    env.work.mkdir()
    wrap_handlers(monkeypatch, change)
    for stage, name in KEPT_AFTER.items():
        reclaimed_after(env, monkeypatch, stage)
        assert "work/setting.json" in checkpoint.read_save_point(env.work, name)["files"]


def test_a_manifest_follows_a_synchronous_commit(env, monkeypatch) -> None:
    """The cloud box runs with synchronous_commit off, so the stamp before a manifest
    commits synchronously, which makes every commit before it durable too."""
    order: list[str] = []
    real_write = checkpoint.atomic_write_json

    def write(path, payload):
        order.append(Path(path).name)
        real_write(path, payload)

    def watch(execute, sql, params, many, context):
        if "synchronous_commit" in sql or "COMMENT ON SCHEMA" in sql:
            order.append("synchronous" if "synchronous" in sql else "stamp")
        return execute(sql, params, many, context)

    monkeypatch.setattr(checkpoint, "atomic_write_json", write)
    with connection.execute_wrapper(watch):
        assert attempt(env, skip=THROUGH_CLASSIFICATION).error is None
    assert order[-6:] == [
        "synchronous",
        "stamp",
        "segments.json",
        "synchronous",
        "stamp",
        "classification.json",
    ]


# --- What refuses a save point ------------------------------------------------------------

STAGE_OF = {name: stage for stage, name in KEPT_AFTER.items() if name != CLASSIFIED}


@pytest.mark.parametrize("name", STAGE_OF)
@pytest.mark.parametrize(
    "change",
    [base.change_file("src"), base.change_reference, base.new_override, base.change_extract],
)
def test_a_changed_input_refuses_it(env, monkeypatch, name, change) -> None:
    reclaimed_after(env, monkeypatch, STAGE_OF[name])
    change(env)
    loads = []
    monkeypatch.setattr(context_store, "load", lambda *args: loads.append(args))
    second = attempt(env, build_id=None, skip=NOTHING_MORE)
    assert second.error is None and not second.context.resumed
    assert second.context.resume_refused and second.context.build_id != FIRST
    assert "these inputs changed" in second.context.resume_note
    assert loads == [], "nothing is unpickled once an input differs"
    assert not list((env.work / "checkpoint").iterdir())


def cut(path: Path) -> None:
    path.write_bytes(path.read_bytes()[:-1])


def flip(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF
    path.write_bytes(bytes(data))


@pytest.mark.parametrize("damage", [cut, flip, Path.unlink], ids=["truncated", "flipped", "gone"])
@pytest.mark.parametrize(
    ("name", "file"),
    [
        (OVERRIDES, "checkpoint/overrides/context.pickle.gz"),
        (OVERRIDES, "checkpoint/overrides/offline-place.copy"),
        (FACILITIES, "checkpoint/facilities/context.pickle.gz"),
        (SEGMENTS, "checkpoint/segments/state.json"),
        (SEGMENTS, "mtb.osm.pbf"),
    ],
)
def test_a_damaged_file_refuses_it(env, monkeypatch, name, file, damage) -> None:
    reclaimed_after(env, monkeypatch, STAGE_OF[name])
    damage(env.work / file)
    loads = []
    monkeypatch.setattr(context_store, "load", lambda *args: loads.append(args))
    second = attempt(env, build_id=None, skip=NOTHING_MORE)
    assert second.error is None and not second.context.resumed and loads == []
    assert Path(file).name in second.context.resume_note


@pytest.mark.parametrize(
    "damage",
    [
        base.break_token,
        base.lose_a_segment,
        base.drop_staging,
        lambda env: checkpoint.drop_step_table(settings.SEGMENT_SCHEMA_STAGING),
    ],
    ids=["token", "row", "schema", "step record"],
)
def test_a_staging_schema_that_is_not_the_segments_refuses_it(env, monkeypatch, damage) -> None:
    reclaimed_after(env, monkeypatch, Stage.WRITE_SEGMENTS)
    damage(env)
    second = attempt(env, build_id=None, skip=NOTHING_MORE)
    assert second.error is None and not second.context.resumed


def test_another_job_does_not_resume_it_and_the_same_run_does(env, monkeypatch) -> None:
    reclaimed_after(env, monkeypatch, Stage.INSERT_BORDER_NODES)
    other = attempt(env, job_id=JOB + 1, build_id=None, skip=NOTHING_MORE)
    assert not other.context.resumed and not list((env.work / "checkpoint").iterdir())
    with monkeypatch.context() as patch:

        def change(context, handlers) -> None:
            def gone() -> None:
                raise Reclaimed

            handlers[Stage.INJECT_TAGS] = gone

        wrap_handlers(patch, change)
        with pytest.raises(Reclaimed):
            attempt(env, run_key="map-1", skip=THROUGH_CLASSIFICATION)
    refired = attempt(env, job_id=JOB + 1, run_key="map-1", build_id=None, skip=NOTHING_MORE)
    assert refired.context.resumed_from == OVERRIDES
    assert "written by job" in refired.context.resume_note


def test_a_refused_save_point_falls_back_to_an_earlier_one_still_there(env, monkeypatch) -> None:
    """The machine went after the segments' manifest and before the facilities' was deleted."""
    with monkeypatch.context() as patch:
        real = checkpoint.discard_save_points

        def dies(work_dir, names=SAVE_POINTS):
            if tuple(names) == checkpoint.before(SEGMENTS):
                raise Reclaimed
            return real(work_dir, names)

        patch.setattr(checkpoint, "discard_save_points", dies)
        with pytest.raises(Reclaimed):
            attempt(env, skip=THROUGH_CLASSIFICATION)
    assert written(env) == [SEGMENTS, FACILITIES]
    base.break_token(env)
    second = attempt(env, build_id=None, skip=THROUGH_CLASSIFICATION)
    assert second.error is None and second.context.resumed_from == FACILITIES
    assert not second.context.resume_refused


# --- Best effort, switched off, and the disk ----------------------------------------------


def test_checkpoints_off_writes_no_save_point_and_gives_the_same_tables(env, uninterrupted) -> None:
    off = attempt(env, enabled=False, skip=THROUGH_CLASSIFICATION)
    assert off.error is None and off.context.checkpoints_written == 0
    assert not (env.work / "checkpoint").exists() or written(env) == []
    assert not checkpoint.has_step_table(settings.SEGMENT_SCHEMA_STAGING)
    assert (staging_tables(), extracts(env)) == uninterrupted


@pytest.mark.parametrize("what", ["context_store.save", "checkpoint.create_step_table"])
def test_a_save_point_that_cannot_be_written_does_not_fail_the_rebuild(
    env, uninterrupted, monkeypatch, what
) -> None:
    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(f"pipeline.{what}", full)
    outcome = attempt(env, skip=THROUGH_CLASSIFICATION)
    assert outcome.error is None, outcome.error
    assert written(env) == [CLASSIFIED], "the later checkpoints are still written"
    assert (staging_tables(), extracts(env)) == uninterrupted


def test_a_full_disk_stops_a_save_point_and_not_the_rebuild(env, monkeypatch) -> None:
    """It leaves the room the variant extracts and the source's scratch need."""
    need = (len(Variant) + 1) * env.source.stat().st_size
    seen = []

    def tight(path):
        seen.append(path)
        return roomy_disk(path)._replace(free=need - 1)

    real = base.build_handlers
    monkeypatch.setattr(tiles, "check_disk_gate", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        base, "build_handlers", lambda context, **kw: real(context, **{**kw, "disk_usage": tight})
    )
    with monkeypatch.context() as patch:
        wrap_handlers(
            patch,
            lambda context, handlers: handlers.update(
                {Stage.INJECT_TAGS: lambda: (_ for _ in ()).throw(Reclaimed())}
            ),
        )
        with pytest.raises(Reclaimed):
            attempt(env, skip=THROUGH_CLASSIFICATION)
    assert seen and not list((env.work / "checkpoint").rglob("*.json*"))
    assert not list((env.work / "checkpoint").rglob("*.tmp"))


def test_a_failed_check_leaves_no_segments_save_point_and_is_raised_at_validation(
    env, monkeypatch
) -> None:
    """The checks that read memory run before the save point, so it never stands for rows
    they refused; the failure is still VALIDATE_SEGMENTS's, with the others found there."""
    from pipeline import run

    def refuses(*args):
        raise run.ValidationFailed("the rating rules do not hold")

    def also(*args, **kwargs):
        raise run.ValidationFailed("the capacity is wrong")

    monkeypatch.setattr(run, "assert_rating_rules", refuses)
    monkeypatch.setattr(run, "assert_mass_capacity", also)
    outcome = attempt(env, skip=THROUGH_CLASSIFICATION)
    assert outcome.error.stage is Stage.VALIDATE_SEGMENTS
    assert "the rating rules do not hold" in str(outcome.error.cause)
    assert "the capacity is wrong" in str(outcome.error.cause)
    assert SEGMENTS not in written(env) and CLASSIFIED not in written(env)


def test_the_checks_a_resume_can_still_run_are_run(env, monkeypatch) -> None:
    """From the segments' save point the staging checks run in full, with the formula's
    levels the lost attempt had in memory."""
    from pipeline import run

    reclaimed_after(env, monkeypatch, Stage.WRITE_SEGMENTS)
    given = []
    monkeypatch.setattr(run, "assert_known_roads", lambda *args: given.append(args[2]))
    second = attempt(env, build_id=None, skip=THROUGH_CLASSIFICATION)
    assert second.error is None
    ((formula,),) = [given]
    assert set(formula) == {1025} and formula[1025] > 2, "the level before the owner's row"


def test_the_resume_gate_asks_for_the_extracts_and_not_for_the_save_points_own_room(
    env, monkeypatch
) -> None:
    reclaimed_after(env, monkeypatch, Stage.INSERT_BORDER_NODES)
    asked = []
    real = tiles.check_resume_disk_gate

    def spy(*args, **kwargs):
        asked.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(tiles, "check_resume_disk_gate", spy)
    own = tiles.directory_bytes(env.work / "checkpoint" / OVERRIDES)
    assert attempt(env, build_id=None, skip=NOTHING_MORE).context.resumed_from == OVERRIDES
    assert asked[0]["still_to_write"] == len(Variant) * env.source.stat().st_size
    assert asked[0]["freed_first"] == own > 0


def test_the_resume_gates_new_terms(tmp_path) -> None:
    usage = roomy_disk(str(tmp_path))

    def ask(**more) -> int:
        gate = tiles.check_resume_disk_gate(
            tmp_path, [], 100, 0, 0.99, disk_usage=lambda path: usage, **more
        )
        return gate.required

    assert ask() == 100
    assert ask(still_to_write=50, freed_first=30) == 120
    assert ask(freed_first=1000) == 0


# --- The context, saved and loaded --------------------------------------------------------


def differs(a, b, at: str = "context") -> str | None:
    """Where two values differ, by type, order and every field (a `Way`'s and a result's
    comparison leave some out), or None."""
    if type(a) is not type(b):
        return f"{at}: {type(a).__name__} and {type(b).__name__}"
    if isinstance(a, dict):
        if list(a) != list(b):
            return f"{at}: keys"
        pairs = ((f"{at}[{key!r}]", a[key], b[key]) for key in a)
    elif isinstance(a, (list, tuple)):
        if len(a) != len(b):
            return f"{at}: {len(a)} and {len(b)} items"
        pairs = ((f"{at}[{i}]", x, y) for i, (x, y) in enumerate(zip(a, b, strict=True)))
    elif dataclasses.is_dataclass(a):
        names = [f.name for f in dataclasses.fields(a)]
        pairs = ((f"{at}.{name}", getattr(a, name), getattr(b, name)) for name in names)
    else:
        return None if a == b and repr(a) == repr(b) or isinstance(a, set) and a == b else at
    return next((found for name, x, y in pairs if (found := differs(x, y, name))), None)


@pytest.mark.parametrize("stage", [Stage.INSERT_BORDER_NODES, Stage.INJECT_TAGS])
@pytest.mark.parametrize("chunk", [7, 10_000])
def test_the_context_comes_back_as_it_was(env, monkeypatch, stage, chunk) -> None:
    """Every saved field, in chunks and whole, with the objects it shared shared."""
    monkeypatch.setattr(context_store, "WAYS", chunk)
    monkeypatch.setattr(context_store, "ENTRIES", chunk)
    seen: list = []

    def change(context, handlers) -> None:
        # What was saved, not what the stage went on to do with it.
        real = context_store.save

        def saving(given, path, room=None):
            facts = real(given, path, room)
            seen.append((given, context_store))
            context_store.load(loaded := dataclasses.replace(given), path)
            names = ["ways", *context_store._fields(given)]
            found = {n: differs(getattr(given, n), getattr(loaded, n), n) for n in names}
            seen[-1] = (given, loaded, found)
            return facts

        monkeypatch.setattr(context_store, "save", saving)

    wrap_handlers(monkeypatch, change)
    reclaimed_after(env, monkeypatch, stage)
    given, loaded, found = seen[-1]
    assert {name: why for name, why in found.items() if why} == {}
    assert loaded.ways is not given.ways and len(loaded.ways) > 250
    assert all(loaded.ways_by_id[way.osm_id] is way for way in loaded.ways)
    assert list(loaded.ways_by_id) == list(given.ways_by_id)
    for was, now in zip(given.ways, loaded.ways, strict=True):
        assert was.source_tags == now.source_tags and type(now.source_tags) is extract.SourceTags
    snapshots = {id(way.source_tags) for way in given.ways}
    assert len({id(way.source_tags) for way in loaded.ways}) <= len(snapshots)
    if stage is Stage.INJECT_TAGS:
        assert loaded.facility_by_way and loaded.sidewalk_sets is not None
