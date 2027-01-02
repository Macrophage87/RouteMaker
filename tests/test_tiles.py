"""The tile directories: dated builds, promotion, and the disk gate."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from rebuild_fixtures import write_sqlite_database

from pipeline import tiles
from pipeline.variants import Variant

REPO = Path(__file__).resolve().parents[1]
GIB = 1024**3


def test_the_build_config_retargets_every_tile_path_to_the_dated_directory(tmp_path) -> None:
    """The serving config names the graph being served, which is mounted
    read-only and is not where a build may write. The build config is the same
    file with each tile path moved under the dated directory, and nothing else
    changed."""
    path, config = tiles.build_config(
        REPO / "valhalla", tmp_path / "tiles", Variant.NO_TRAIL, "20260917T080000Z"
    )
    build = tmp_path / "tiles" / "no-trail" / "20260917T080000Z"
    assert path == build / "build-config.json"
    assert config["mjolnir"]["tile_dir"] == str(build / "tiles")
    assert config["mjolnir"]["tile_extract"] == str(build / "tiles.tar")
    assert config["mjolnir"]["admin"] == str(build / "admin.sqlite")
    assert config["mjolnir"]["timezone"] == str(build / "tz_world.sqlite")

    serving = json.loads((REPO / "valhalla" / "valhalla-no-trail.json").read_text())
    for section in serving:
        if section == "mjolnir":
            continue
        assert config[section] == serving[section], f"{section} must be untouched"
    assert config["mjolnir"]["graph_lua_name"] == serving["mjolnir"]["graph_lua_name"]


def test_the_build_keeps_upstreams_tile_cache(tmp_path) -> None:
    """The serving cache is sized for tiles read from tiles.tar (1 KB each). A build reads
    loose tiles at full size, so a cache that small would only make it re-read them."""
    _, config = tiles.build_config(REPO / "valhalla", tmp_path / "tiles", Variant.STANDARD, "b1")
    assert config["mjolnir"]["max_cache_size"] == 1_000_000_000


def test_a_config_whose_tile_paths_are_not_its_own_variants_is_refused(tmp_path) -> None:
    """Three configs naming one directory are three builds overwriting each
    other, and only the last variant's graph survives. The retarget refuses to
    proceed from such a config rather than building somewhere shared."""
    shared = tmp_path / "conf"
    shared.mkdir()
    config = json.loads((REPO / "valhalla" / "valhalla-ebike.json").read_text())
    config["mjolnir"]["tile_dir"] = "/data/valhalla"
    (shared / "valhalla-ebike.json").write_text(json.dumps(config))
    with pytest.raises(tiles.TilePathsNotPerVariant, match="another variant"):
        tiles.build_config(shared, tmp_path / "tiles", Variant.EBIKE, "b1")


def make_build(root: Path, variant: Variant, build_id: str) -> Path:
    build = root / variant.value / build_id
    build.mkdir(parents=True)
    (build / "tiles.tar").write_bytes(b"tar")
    return build


def test_promotion_replaces_current_atomically_and_keeps_the_previous(tmp_path) -> None:
    make_build(tmp_path, Variant.STANDARD, "b1")
    make_build(tmp_path, Variant.STANDARD, "b2")

    assert tiles.promote(tmp_path, Variant.STANDARD, "b1") is None
    assert os.readlink(tmp_path / "standard" / "current") == "b1"
    assert not (tmp_path / "standard" / "previous").exists()

    assert tiles.promote(tmp_path, Variant.STANDARD, "b2") == "b1"
    assert os.readlink(tmp_path / "standard" / "current") == "b2"
    assert os.readlink(tmp_path / "standard" / "previous") == "b1"
    assert not (tmp_path / "standard" / "current.new").exists(), "the temporary link is gone"

    assert tiles.demote(tmp_path, Variant.STANDARD) == "b1"
    assert os.readlink(tmp_path / "standard" / "current") == "b1"
    assert not (tmp_path / "standard" / "previous").exists(), (
        "after a rollback there is no build before the one served, and the settings row says so too"
    )


def test_a_build_without_an_extract_cannot_be_promoted(tmp_path) -> None:
    (tmp_path / "ebike" / "b1").mkdir(parents=True)
    with pytest.raises(FileNotFoundError, match="tiles.tar"):
        tiles.promote(tmp_path, Variant.EBIKE, "b1")


def test_a_build_that_is_only_packed_cannot_be_promoted_and_is_still_a_graph(tmp_path) -> None:
    (tmp_path / "ebike" / "b1").mkdir(parents=True)
    store = tmp_path / "shared" / "b1"
    store.mkdir(parents=True)
    (store / "ebike.map").write_bytes(b"map")
    assert not tiles.has_graph(tmp_path, "ebike", "b1"), "a map with no store is no graph"
    (store / "store.bin").write_bytes(b"store")
    assert tiles.has_graph(tmp_path, "ebike", "b1")
    with pytest.raises(FileNotFoundError, match="pack_graphs.py unpack --build b1"):
        tiles.promote(tmp_path, Variant.EBIKE, "b1")
    assert not (tmp_path / "ebike" / "current").exists()


def test_the_empty_directory_docker_creates_for_a_missing_mount_is_replaced(tmp_path) -> None:
    """A bind mount of a path that does not exist yet makes Docker create an
    empty directory there, so on a first deploy `current` is a real directory.
    Promotion has to get past that; a non-empty one is not ours to remove."""
    make_build(tmp_path, Variant.STANDARD, "b1")
    (tmp_path / "standard" / "current").mkdir()
    tiles.promote(tmp_path, Variant.STANDARD, "b1")
    assert os.readlink(tmp_path / "standard" / "current") == "b1"

    make_build(tmp_path, Variant.EBIKE, "b1")
    (tmp_path / "ebike" / "current").mkdir()
    (tmp_path / "ebike" / "current" / "something").write_text("x")
    with pytest.raises(FileExistsError):
        tiles.promote(tmp_path, Variant.EBIKE, "b1")


def usage(total: int, used: int):
    return lambda path: shutil._ntuple_diskusage(total=total, used=used, free=total - used)


def test_the_gate_sizes_a_second_set_from_the_served_one(tmp_path) -> None:
    """Two full sets: the served tiles again, plus the variant extracts the
    build writes from the source and the source once more for scratch."""
    for variant in Variant:
        build = make_build(tmp_path, variant, "b1")
        (build / "tiles.tar").write_bytes(b"\0" * (3 * GIB // 1024))  # 3 MiB each
        tiles.promote(tmp_path, variant, "b1")
    served = tiles.current_set_bytes(tmp_path)
    assert served == len(Variant) * 3 * GIB // 1024

    gate = tiles.check_disk_gate(
        tmp_path,
        source_bytes=GIB,
        minimum_free=0,
        fraction=0.8,
        disk_usage=usage(100 * GIB, 10 * GIB),
    )
    # Eight variant extracts (the weekend twin, the off-road, Mountain Bike and Road Bike graphs
    # and Road Bike's weekend twin among them) and scratch: nine times the source (OPS review,
    # 2026-09-28; slice 6; Road Bike's weekend graph, 2026-11-08; Road
    # Bike, 2026-11-02).
    assert gate.required == served + 9 * GIB
    assert gate.fraction_after == pytest.approx((10 * GIB + served + 9 * GIB) / (100 * GIB))


def test_the_floor_applies_until_a_first_set_has_been_measured(tmp_path) -> None:
    gate = tiles.check_disk_gate(
        tmp_path,
        source_bytes=GIB,
        minimum_free=20 * GIB,
        fraction=0.8,
        disk_usage=usage(100 * GIB, 10 * GIB),
    )
    assert gate.required == 20 * GIB


def test_the_gate_is_the_eighty_percent_alert_made_hard(tmp_path) -> None:
    """Enough free space in absolute terms, but the build would take the volume
    past the alert threshold: refused, with the remedy named."""
    with pytest.raises(tiles.DiskGateRefused, match="online resize"):
        tiles.check_disk_gate(
            tmp_path,
            source_bytes=GIB,
            minimum_free=20 * GIB,
            fraction=0.8,
            disk_usage=usage(100 * GIB, 65 * GIB),
        )
    # And refused outright when the set simply does not fit.
    with pytest.raises(tiles.DiskGateRefused):
        tiles.check_disk_gate(
            tmp_path,
            source_bytes=GIB,
            minimum_free=20 * GIB,
            fraction=1.0,
            disk_usage=usage(100 * GIB, 90 * GIB),
        )
    # Passes when both hold.
    tiles.check_disk_gate(
        tmp_path,
        source_bytes=GIB,
        minimum_free=20 * GIB,
        fraction=0.8,
        disk_usage=usage(100 * GIB, 50 * GIB),
    )


def test_a_build_landing_exactly_on_the_gate_is_allowed(tmp_path) -> None:
    """The boundary itself, which the cases above stand a long way from.

    "The build may not take the volume *past* it" - so a build that would leave
    the volume at exactly the configured fraction is inside the gate and runs,
    and the comparison is `>` rather than `>=`. The difference is not academic:
    the gate is configured at the alert threshold, so the two readings that
    matter most are the one at it and the one a byte over it, and between them
    lies "the rebuild refuses to start" against "the rebuild starts and the
    alert fires when it finishes".

    Chosen so the arithmetic is exact rather than nearly so: a 100 GiB volume
    8 GiB used, and a required 72 GiB (nine times an 8 GiB source), is 80
    percent after, in floating point as well as on paper.
    """
    at_the_gate = tiles.check_disk_gate(
        tmp_path,
        source_bytes=8 * GIB,
        minimum_free=0,
        fraction=0.8,
        disk_usage=usage(100 * GIB, 8 * GIB),
    )
    assert at_the_gate.required == 72 * GIB
    assert at_the_gate.fraction_after == 0.8, "the case is the boundary, not near it"

    # And a byte past it is past it.
    with pytest.raises(tiles.DiskGateRefused):
        tiles.check_disk_gate(
            tmp_path,
            source_bytes=8 * GIB,
            minimum_free=0,
            fraction=0.8,
            disk_usage=usage(100 * GIB, 8 * GIB + 1),
        )


def test_the_gate_reserves_the_set_a_cloud_box_deleted(tmp_path) -> None:
    """A box deletes the last run's graphs at restore, so nothing is served and
    the gate fell to its floor - 20 GiB for a set that is 35 - and the disk ran
    out hours later. The size the box records stands in for the served set."""
    roomy = usage(150 * GIB, 30 * GIB)
    assert tiles.check_disk_gate(tmp_path, GIB, 20 * GIB, 0.8, roomy).required == 20 * GIB

    (tmp_path / tiles.DELETED_SET_FILE).write_text(f"{35 * GIB}\n")
    gate = tiles.check_disk_gate(tmp_path, GIB, 20 * GIB, 0.8, roomy)
    assert gate.required == 35 * GIB + 9 * GIB
    with pytest.raises(tiles.DiskGateRefused):
        tiles.check_disk_gate(tmp_path, GIB, 20 * GIB, 0.8, usage(150 * GIB, 80 * GIB))

    # A resume with nothing served sizes each graph still to build as its share of it.
    resume = tiles.check_resume_disk_gate(tmp_path, [Variant.MTB], GIB, 20 * GIB, 0.8, roomy)
    assert resume.required == 35 * GIB // len(Variant) + GIB

    # What a box records before it deletes: the served set only, not `previous` too.
    for variant in Variant:
        (make_build(tmp_path, variant, "old") / "tiles.tar").write_bytes(b"\0" * 100)
        (make_build(tmp_path, variant, "new") / "tiles.tar").write_bytes(b"\0" * 1000)
        tiles.promote(tmp_path, variant, "old")
        tiles.promote(tmp_path, variant, "new")
    done = subprocess.run(
        [sys.executable, "-m", "pipeline.tiles", "set-bytes", str(tmp_path)],
        cwd=REPO / "src", capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert int(done.stdout) == len(Variant) * 1000

    # Unreadable, it is not there.
    (tmp_path / tiles.DELETED_SET_FILE).write_text("lots")
    assert tiles.check_disk_gate(tmp_path, GIB, 20 * GIB, 0.8, roomy).required == 20 * GIB


def test_the_gate_on_numbers_alone_is_what_the_box_preflight_asks(tmp_path) -> None:
    """Last night's numbers, which refused at minute 12: projected instead, they
    refuse before the box has fetched anything; the same box with its clean-up
    counted passes."""
    numbers = {"total": 150 * GIB, "set_bytes": 0, "source_bytes": 2 * GIB}
    with pytest.raises(tiles.DiskGateRefused, match="online resize"):
        tiles.disk_gate(
            **numbers, used=110 * GIB, free=40 * GIB, minimum_free=34 * GIB, fraction=0.8
        )
    gate = tiles.disk_gate(
        **numbers, used=60 * GIB, free=90 * GIB, minimum_free=34 * GIB, fraction=0.8
    )
    assert gate.required == 34 * GIB

    def cli(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "pipeline.tiles", *args],
            cwd=REPO / "src",
            capture_output=True,
            text=True,
        )

    def gate_cli(used: int) -> subprocess.CompletedProcess:
        free = 150 * GIB - used
        return cli(
            "gate", f"--total={150 * GIB}", f"--used={used}", f"--free={free}", "--set=0",
            f"--source={2 * GIB}", f"--min-free={34 * GIB}", "--fraction=0.8",
        )  # fmt: skip

    refused = gate_cli(110 * GIB)
    assert refused.returncode == 1 and "over the 80% gate" in refused.stdout
    passed = gate_cli(60 * GIB)
    assert passed.returncode == 0 and "needs 34.0 GiB" in passed.stdout


def test_the_cloud_scripts_entry_imports_nothing_outside_the_standard_library() -> None:
    """A box runs `python3 -m pipeline.tiles` with the host's python3, before any
    image is pulled: with Django (or anything else installed) out of reach, it
    still runs."""
    script = (
        "import sys; sys.path[:0] = [sys.argv[1]]\n"
        "import importlib.abc\n"
        "OURS = ('pipeline', 'routemaker')\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path, target=None):\n"
        "        top = name.split('.')[0]\n"
        "        if top not in sys.stdlib_module_names and top[0] != '_' and top not in OURS:\n"
        "            raise ImportError(name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "import pipeline.tiles; sys.exit(pipeline.tiles.main(['gate', '--total=10', '--used=1',"
        " '--free=9', '--set=0', '--source=0', '--min-free=1']))\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", script, str(REPO / "src")], capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr


def test_the_export_room_counts_the_build_directories(tmp_path) -> None:
    for variant in Variant:
        (make_build(tmp_path / "tiles", variant, "b1") / "tiles.tar").write_bytes(b"\0" * 1000)
    extract = tmp_path / "source.osm.pbf"
    extract.write_bytes(b"\0" * 500)
    assert tiles.export_bytes(tmp_path / "tiles", "b1", [extract, tmp_path / "gone"]) == (
        len(Variant) * 1000 + 500
    )

    def room(free: int) -> int:
        real = shutil.disk_usage
        shutil.disk_usage = lambda path: shutil._ntuple_diskusage(10**15, 10**15 - free, free)
        try:
            return tiles.main(["export-room", str(tmp_path / "tiles"), "b1", str(tmp_path)])
        finally:
            shutil.disk_usage = real

    assert room(2 * GIB) == 0
    assert room(GIB) == 1, "a GiB is the margin for the dump; there is none left for the graphs"


def test_a_fetched_timezone_database_is_what_every_graph_copies(tmp_path) -> None:
    assert tiles.cached_timezone_db(tmp_path) is None
    cached = tmp_path / tiles.TIMEZONE_CACHE
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"")  # what a failed redirect leaves
    assert tiles.cached_timezone_db(tmp_path) is None
    write_sqlite_database(cached, tiles.TIMEZONE_TABLE, rows=False)
    assert tiles.cached_timezone_db(tmp_path) is None
    write_sqlite_database(cached, tiles.TIMEZONE_TABLE)
    assert tiles.cached_timezone_db(tmp_path) == cached

    commands = tiles.tile_build_commands(
        tmp_path / "c.json",
        tmp_path / "v.pbf",
        admin_pbf=tmp_path / "m.pbf",
        admin_db=tmp_path / "admin.sqlite",
        timezone_db=tmp_path / "tz.sqlite",
        timezone_source=tiles.cached_timezone_db(tmp_path),
    )
    assert commands[1] == ["cp", str(cached), str(tmp_path / "tz.sqlite")]


def test_the_timezone_fetch_is_tried_again_and_then_fails(tmp_path) -> None:
    destination = tmp_path / "cache" / "tz_world.sqlite"
    calls: list[list[str]] = []
    waits: list[float] = []

    def flaky(command: list[str]) -> None:
        calls.append(command)
        if len(calls) < 3:
            raise subprocess.CalledProcessError(1, command)
        write_sqlite_database(destination, tiles.TIMEZONE_TABLE)

    tiles.fetch_timezone_db(destination, attempts=3, wait_s=10, run=flaky, sleep=waits.append)
    assert len(calls) == 3 and waits == [10, 20]
    assert "valhalla_build_timezones" in calls[0][-1]

    # A good one already there is kept.
    tiles.fetch_timezone_db(destination, run=flaky, sleep=waits.append)
    assert len(calls) == 3

    destination.unlink()

    def down(command: list[str]) -> None:
        raise subprocess.CalledProcessError(6, command)

    with pytest.raises(subprocess.CalledProcessError):
        tiles.fetch_timezone_db(destination, attempts=2, run=down, sleep=waits.append)


def test_the_timezone_fetch_from_the_command_line(tmp_path) -> None:
    """`python -m pipeline.tiles fetch-timezones`, as a box runs it in the rebuild
    image, with a stand-in valhalla_build_timezones on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "valhalla_build_timezones"
    fake.write_text(
        "#!/bin/sh\n"
        f'{sys.executable} -c "import sqlite3,sys,tempfile,os; p=tempfile.mktemp(); '
        f"c=sqlite3.connect(p); c.execute('CREATE TABLE {tiles.TIMEZONE_TABLE} (n)'); "
        "c.execute('INSERT INTO tz_world VALUES (1)'); c.commit(); c.close(); "
        "sys.stdout.buffer.write(open(p,'rb').read()); os.unlink(p)\"\n"
    )
    fake.chmod(0o755)
    destination = tmp_path / "rebuild" / "cache" / "tz_world.sqlite"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}

    done = subprocess.run(
        [sys.executable, "-m", "pipeline.tiles", "fetch-timezones", str(destination)],
        cwd=REPO / "src", env=env, capture_output=True, text=True,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    assert tiles.cached_timezone_db(tmp_path / "rebuild") == destination

    fake.write_text("#!/bin/sh\nexit 6\n")
    destination.unlink()
    done = subprocess.run(
        [sys.executable, "-m", "pipeline.tiles", "fetch-timezones", "--attempts=1",
         str(destination)],
        cwd=REPO / "src", env=env, capture_output=True, text=True,
    )  # fmt: skip
    assert done.returncode == 1 and "could not fetch the timezone database" in done.stdout


def test_trace_attributes_parses_stdout_and_never_the_log_on_stderr(tmp_path) -> None:
    """`valhalla_service <config> <action> <json>` answers one request without
    starting the server, and in that mode it forces logging to stderr so that
    "the program output goes only to stdout" (src/valhalla_service.cc:42-44).
    The response is stdout; stderr is log and must not reach the parser.

    The earlier version of this test returned the log *before* the JSON on one
    combined string, which is an ordering one-shot mode cannot produce, and so
    it passed a parse that raised "Extra data" against every real build - at
    VALIDATE, the first stage that reads a build back, so nothing could ever
    have promoted.
    """
    seen = []

    def run(command):
        seen.append(list(command))
        return tiles.CommandOutput(
            json.dumps(
                {"edges": [{"weighted_grade": -4.5, "cycle_lane": "separated", "way_id": 100}]}
            ),
            # Never empty on a successful read: the extract's tile count
            # (src/baldr/graphreader.cc:110) and the two warnings about the
            # traffic extract every generated config names (:121-159).
            "2026/09/17 [INFO] Tile extract successfully loaded with tile count: 12\n"
            "2026/09/17 [WARN] Traffic tile extract could not be loaded\n",
        )

    config = tmp_path / "build-config.json"
    edge = ((-77.10, 38.93), (-77.11, 38.94))
    assert tiles.sample_grade(run, config, edge) == 4.5
    assert tiles.sample_cycle_lane(run, config, edge) == "separated"

    for command in seen:
        assert command[:3] == ["valhalla_service", str(config), "trace_attributes"]
        request = json.loads(command[3])
        assert request["shape_match"] == "map_snap"
        assert request["costing"] == "bicycle"
        assert request["shape"] == [{"lon": -77.10, "lat": 38.93}, {"lon": -77.11, "lat": 38.94}]
    assert "edge.weighted_grade" in json.loads(seen[0][3])["filters"]["attributes"]
    assert "edge.cycle_lane" in json.loads(seen[1][3])["filters"]["attributes"]


def test_a_line_after_the_response_on_stdout_does_not_break_the_parse(tmp_path) -> None:
    """The response is bounded rather than read to the end of the stream, so
    anything that did not honour the logging configuration cannot turn a good
    answer into a parse error."""

    def run(command):
        return tiles.CommandOutput(
            json.dumps({"edges": [{"weighted_grade": 7.25}]}) + "\nsomething trailing\n",
            "",
        )

    assert tiles.sample_grade(run, tmp_path / "c.json", ((0, 0), (1, 1))) == 7.25


def test_a_response_that_is_only_log_is_an_error_rather_than_an_empty_answer(tmp_path) -> None:
    """A read that answered nothing must not read as an edge with no grade,
    which is the same value a graph built without elevation reports."""

    def run(command):
        return tiles.CommandOutput("", "2026/09/17 [ERROR] failed to parse request\n")

    with pytest.raises(ValueError, match="no JSON on stdout"):
        tiles.sample_grade(run, tmp_path / "c.json", ((0, 0), (1, 1)))

    def truncated(command):
        return tiles.CommandOutput('{"edges": [{"weighted_gra', "")

    with pytest.raises(ValueError, match="not a JSON response"):
        tiles.sample_grade(truncated, tmp_path / "c.json", ((0, 0), (1, 1)))


def test_an_edge_with_no_grade_reads_as_zero_not_as_missing(tmp_path) -> None:
    """The validation compares against zero; a graph built without elevation
    reports no grade key at all, which must read as zero and fail, not as an
    exception in the sampler."""

    def run(command):
        return tiles.CommandOutput(json.dumps({"edges": [{"way_id": 100}]}), "")

    assert tiles.sample_grade(run, tmp_path / "c.json", ((0, 0), (1, 1))) == 0.0
    assert tiles.sample_cycle_lane(run, tmp_path / "c.json", ((0, 0), (1, 1))) is None


# --- The build commands ----------------------------------------------------------


def write_config(tmp_path: Path) -> tuple[Path, dict]:
    path = tiles.write_build_config(
        REPO / "valhalla", tmp_path / "tiles", Variant.STANDARD, "20260917T080000Z"
    )
    return path, json.loads(path.read_text())


def test_the_admin_and_timezone_databases_are_built_before_the_tiles(tmp_path) -> None:
    """`mjolnir.admin` and `mjolnir.timezone` are retargeted into the dated
    build directory with every other tile path, and only these commands ever
    write there. Without them Valhalla (3.5.1 to 3.9.1) warns and carries on
    (src/mjolnir/graphbuilder.cc:431-444 at 3.5.1, 479-500 at 3.6.3), so the
    graph has no timezone and every `date_time` request - which PLAN:82 builds
    the request design on - evaluates its conditional restrictions against nothing.
    """
    config_path, config = write_config(tmp_path)
    commands = tiles.tile_build_commands(
        config_path,
        tmp_path / "standard.osm.pbf",
        admin_pbf=tmp_path / "merged.osm.pbf",
        admin_db=Path(config["mjolnir"]["admin"]),
        timezone_db=Path(config["mjolnir"]["timezone"]),
    )
    programs = [Path(c[0]).name for c in commands]
    assert programs.index("valhalla_build_admins") < programs.index("valhalla_build_tiles")
    assert programs.index("sh") < programs.index("valhalla_build_tiles")

    # -c <config> plus the PBFs positionally: valhalla_build_admins.cc:31-37.
    # The output path is not on the command line at all - adminbuilder.cc:373
    # reads `admin` out of the config's mjolnir subtree - so the config it is
    # given has to be the retargeted one.
    admins = commands[programs.index("valhalla_build_admins")]
    assert admins == [
        "valhalla_build_admins",
        "-c",
        str(config_path),
        str(tmp_path / "merged.osm.pbf"),
    ]
    # And the *merged* extract, which is neither the variant's nor the clip.
    # Not the variant's, because a variant drops ways and a dropped boundary
    # member is a broken admin polygon; not the clip, because the clip cuts
    # boundary relations at the coverage edge, which PLAN:13 says in as many
    # words by building admin data from the merged extract before clipping.
    assert str(tmp_path / "standard.osm.pbf") not in admins


def test_the_admin_database_is_built_once_and_copied(tmp_path) -> None:
    """Three variants used to mean three `valhalla_build_admins` runs, and all
    three were the same run: the command's only inputs are `-c <config>` and the
    merged PBF, the merged PBF is one file for the whole rebuild (it is read
    *because* admin polygons are a fact about the region rather than about which
    ways a variant keeps), and the configs differ only in which `mjolnir.admin`
    path they name. So the pipeline parsed 1-2 GB of OSM and rebuilt the same
    boundary polygons three times to write three identical databases, inside a
    rebuild that is killed at eight hours.

    The same shape the timezone database already had: the first variant builds
    it, the rest copy the file.
    """
    config_path, config = write_config(tmp_path)
    first = tmp_path / "standard" / "admin.sqlite"
    commands = tiles.tile_build_commands(
        config_path,
        tmp_path / "ebike.osm.pbf",
        admin_pbf=tmp_path / "merged.osm.pbf",
        admin_db=Path(config["mjolnir"]["admin"]),
        timezone_db=Path(config["mjolnir"]["timezone"]),
        admin_source=first,
        timezone_source=tmp_path / "standard-tz.sqlite",
    )

    assert not any(Path(c[0]).name == "valhalla_build_admins" for c in commands), (
        "the merged extract is parsed again for a database the first variant already wrote"
    )
    assert ["cp", str(first), config["mjolnir"]["admin"]] in commands
    # And the copy still lands before the tiles that read it.
    programs = [Path(c[0]).name for c in commands]
    copy_index = commands.index(["cp", str(first), config["mjolnir"]["admin"]])
    assert copy_index < programs.index("valhalla_build_tiles")


def test_the_timezone_script_writes_to_stdout_so_the_pipeline_redirects_it(tmp_path) -> None:
    """valhalla_build_timezones takes no arguments and `cat`s the finished
    SQLite database to stdout (scripts/valhalla_build_timezones:44 at 3.9.1), so the
    redirect is the only thing that names its output. It also `rm -rf dist` and
    unzips into the working directory (:21-22, :28), so it is given one of its
    own.

    Run for real against a stub on PATH, because the thing that can be wrong
    here is the shell, not the pipeline: a quoting or ordering mistake would
    leave the database somewhere else and be invisible to a fake that only
    matched on the program name.
    """
    config_path, config = write_config(tmp_path)
    timezone_db = Path(config["mjolnir"]["timezone"])
    commands = tiles.tile_build_commands(
        config_path,
        tmp_path / "standard.osm.pbf",
        admin_pbf=tmp_path / "source.osm.pbf",
        admin_db=Path(config["mjolnir"]["admin"]),
        timezone_db=timezone_db,
    )
    shell = next(c for c in commands if c[0] == "sh")

    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "valhalla_build_timezones"
    built = tmp_path / "built-tz.sqlite"
    write_sqlite_database(built, tiles.TIMEZONE_TABLE)
    stub.write_text(
        "#!/bin/sh\n"
        'echo "downloading timezone polygon file." 1>&2\n'
        "touch ./dist-marker\n"
        f"cat {built}\n"
    )
    stub.chmod(0o755)

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    subprocess.run(
        shell,
        check=True,
        cwd=elsewhere,
        env={**os.environ, "PATH": f"{stub_dir}:{os.environ['PATH']}"},
    )

    assert timezone_db.read_bytes() == built.read_bytes()
    assert not (timezone_db.parent / f"{timezone_db.name}.part").exists(), "moved, not left behind"
    assert (timezone_db.parent / "dist-marker").exists(), "the script ran in the build directory"
    assert not (elsewhere / "dist-marker").exists(), "and not in the rebuild's own directory"


def test_a_failed_timezone_build_leaves_no_database_behind(tmp_path) -> None:
    """`>` truncates before the script runs, so a redirect straight onto the
    configured path would leave an empty file exactly where the build config
    says the database is - which Valhalla (3.5.1 to 3.9.1) opens, finds unusable, and carries on
    from."""
    config_path, config = write_config(tmp_path)
    timezone_db = Path(config["mjolnir"]["timezone"])
    timezone_db.write_bytes(b"")
    timezone_db.unlink()
    shell = next(
        c
        for c in tiles.tile_build_commands(
            config_path,
            tmp_path / "standard.osm.pbf",
            admin_pbf=tmp_path / "source.osm.pbf",
            admin_db=Path(config["mjolnir"]["admin"]),
            timezone_db=timezone_db,
        )
        if c[0] == "sh"
    )

    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "valhalla_build_timezones"
    stub.write_text("#!/bin/sh\necho 'error: curl failed' 1>&2\nexit 1\n")
    stub.chmod(0o755)

    result = subprocess.run(
        shell, cwd=tmp_path, env={**os.environ, "PATH": f"{stub_dir}:{os.environ['PATH']}"}
    )
    assert result.returncode != 0, "the rebuild has to see this fail"
    assert not timezone_db.exists()


def _timezone_shell(tmp_path: Path) -> tuple[list[str], Path]:
    config_path, config = write_config(tmp_path)
    timezone_db = Path(config["mjolnir"]["timezone"])
    commands = tiles.tile_build_commands(
        config_path,
        tmp_path / "standard.osm.pbf",
        admin_pbf=tmp_path / "source.osm.pbf",
        admin_db=Path(config["mjolnir"]["admin"]),
        timezone_db=timezone_db,
    )
    return next(c for c in commands if c[0] == "sh"), timezone_db


def _unusable_output(tmp_path: Path, kind: str) -> str:
    """The stub's stdout line, for each way the output can be wrong while the
    script still exits 0."""
    if kind == "nothing":
        return ""
    if kind == "not a database":
        return "printf 'curl: (22) The requested URL returned error: 404'\n"
    database = tmp_path / "output.sqlite"
    if kind == "no tz_world table":
        write_sqlite_database(database, "admins")
    else:
        write_sqlite_database(database, tiles.TIMEZONE_TABLE, rows=False)
    return f"cat {database}\n"


@pytest.mark.parametrize(
    "kind", ["nothing", "not a database", "no tz_world table", "an empty tz_world table"]
)
def test_a_timezone_script_that_exits_0_over_unusable_output_is_not_promoted(
    tmp_path, kind
) -> None:
    """The 3.5.1 to 3.9.1 script's `error_exit` exits only when GEOS is 3.9, so on any
    other version a failed download or import runs on to `cat` whatever is
    there and exits 0. The exit status alone let `&& mv` put an empty or broken
    file where the build config names the database, and the build validation
    found it only after all three tile builds. Each output here is wrong in one
    way and the script exits 0 over all of them: the command must fail, and
    nothing must be at the configured path."""
    shell, timezone_db = _timezone_shell(tmp_path)
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "valhalla_build_timezones"
    stub.write_text("#!/bin/sh\n" + _unusable_output(tmp_path, kind) + "exit 0\n")
    stub.chmod(0o755)

    result = subprocess.run(
        shell,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": f"{stub_dir}:{os.environ['PATH']}"},
    )
    assert result.returncode != 0, f"{kind}: the unusable output was accepted"
    assert not timezone_db.exists(), f"{kind}: and moved into place"
    assert timezone_db.name in result.stderr, (
        f"{kind}: the failure names the file it refused: {result.stderr}"
    )


def test_the_part_check_only_reads_the_file_it_checks(tmp_path) -> None:
    """The check opens the part file read-only: it never creates one where the
    build left none, and it leaves a good one byte for byte as it found it."""
    check = [sys.executable, "-c", tiles.TIMEZONE_PART_CHECK]

    missing = tmp_path / "missing.sqlite.part"
    result = subprocess.run([*check, str(missing)], capture_output=True, text=True)
    assert result.returncode != 0, "a part file that is not there is not a database"
    assert not missing.exists(), "and checking it did not create one"

    good = tmp_path / "good.sqlite.part"
    write_sqlite_database(good, tiles.TIMEZONE_TABLE)
    before = good.read_bytes()
    result = subprocess.run([*check, str(good)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert good.read_bytes() == before


def test_the_timezone_database_is_downloaded_once_and_copied(tmp_path) -> None:
    """It is a function of the world rather than of the extract, and building it
    downloads about a hundred megabytes, so the second and third variants of a
    rebuild copy the first's rather than fetching it twice more."""
    config_path, config = write_config(tmp_path)
    commands = tiles.tile_build_commands(
        config_path,
        tmp_path / "ebike.osm.pbf",
        admin_pbf=tmp_path / "source.osm.pbf",
        admin_db=Path(config["mjolnir"]["admin"]),
        timezone_db=Path(config["mjolnir"]["timezone"]),
        timezone_source=tmp_path / "standard-tz.sqlite",
    )
    assert not any(c[0] == "sh" for c in commands), "nothing is downloaded a second time"
    assert ["cp", str(tmp_path / "standard-tz.sqlite"), config["mjolnir"]["timezone"]] in commands


def test_the_links_a_promotion_found_are_what_restoring_puts_back(tmp_path) -> None:
    """The undo of a promotion, which is not the same thing as a demotion.

    `demote` puts `previous` back as `current`, and before a second rebuild has
    ever run there is no `previous` at all - so undoing a first-ever promotion
    that way did nothing and left `current` pointing at a build the rest of the
    swap never completed. Restoring takes the links as they were found, and
    "there was no link" is one of the states it has to be able to put back.
    """
    make_build(tmp_path, Variant.STANDARD, "b1")
    make_build(tmp_path, Variant.STANDARD, "b2")

    fresh = tiles.links(tmp_path, Variant.STANDARD)
    assert (fresh.current, fresh.previous) == (None, None)

    tiles.promote(tmp_path, Variant.STANDARD, "b1")
    tiles.restore_links(tmp_path, Variant.STANDARD, fresh)
    assert not (tmp_path / "standard" / "current").exists(), "nothing is served again"
    assert not (tmp_path / "standard" / "previous").exists()

    tiles.promote(tmp_path, Variant.STANDARD, "b1")
    one_build = tiles.links(tmp_path, Variant.STANDARD)
    assert (one_build.current, one_build.previous) == ("b1", None)

    tiles.promote(tmp_path, Variant.STANDARD, "b2")
    tiles.restore_links(tmp_path, Variant.STANDARD, one_build)
    assert os.readlink(tmp_path / "standard" / "current") == "b1"
    assert not (tmp_path / "standard" / "previous").exists(), "b1 was never anyone's previous"


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes through a read-only mode bit")
def test_restoring_links_nothing_moved_writes_nothing(tmp_path) -> None:
    """The undo runs over every variant, including the ones the failure never
    reached - on the volume that has just refused a write. Links already as
    they were are left alone, so that undo reports nothing it could not do."""
    for build in ("b1", "b2"):
        (tmp_path / "standard" / build).mkdir(parents=True)
        (tmp_path / "standard" / build / "tiles.tar").write_bytes(b"")
        tiles.promote(tmp_path, Variant.STANDARD, build)
    state = tiles.links(tmp_path, Variant.STANDARD)

    (tmp_path / "standard").chmod(0o555)
    try:
        tiles.restore_links(tmp_path, Variant.STANDARD, state)
    finally:
        (tmp_path / "standard").chmod(0o755)
    assert tiles.links(tmp_path, Variant.STANDARD) == state


def test_the_write_probe_reports_a_variant_directory_that_is_not_there(tmp_path) -> None:
    """Every variant is probed, and one with no directory at all cannot take a
    link either: reported, by path, alongside the ones that can."""
    for variant in (
        Variant.STANDARD,
        Variant.EBIKE,
        Variant.WEEKEND,
        Variant.OFFROAD,
        Variant.MTB,
        Variant.PAVED,
        Variant.PAVED_WEEKEND,
    ):
        (tmp_path / variant.value).mkdir()
    problems = tiles.unwritable_link_dirs(tmp_path)
    assert len(problems) == 1, problems
    assert str(tmp_path / Variant.NO_TRAIL.value) in problems[0]
    assert sorted(path.name for path in (tmp_path / "standard").iterdir()) == []


def test_the_write_probe_reports_every_directory_it_cannot_write(tmp_path) -> None:
    """Not just the first: an operator told about one directory fixes that one
    and meets the next refusal. The first and the last variant are missing,
    so a probe that stopped at its first failure would name only one."""
    (tmp_path / Variant.NO_TRAIL.value).mkdir()
    problems = tiles.unwritable_link_dirs(tmp_path)
    for variant in (Variant.STANDARD, Variant.EBIKE):
        assert any(str(tmp_path / variant.value) in problem for problem in problems), (
            variant.value,
            problems,
        )
    assert not any(str(tmp_path / Variant.NO_TRAIL.value) in problem for problem in problems)


def test_the_write_probe_reports_a_probe_it_could_not_remove(tmp_path, monkeypatch) -> None:
    """A directory that takes a link but will not give it back is reported
    too: `demote` replaces links, so the rollback would fail there."""
    for variant in Variant:
        (tmp_path / variant.value).mkdir()
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.parent.name == Variant.EBIKE.value and self.name.startswith(tiles.WRITE_PROBE):
            raise PermissionError("unlink refused")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    problems = tiles.unwritable_link_dirs(tmp_path)
    assert len(problems) == 1, problems
    assert str(tmp_path / Variant.EBIKE.value) in problems[0]


def test_a_build_refuses_to_write_into_a_build_directory_that_exists(tmp_path) -> None:
    """Build ids are second-resolution. Two fires inside one second took the
    same id, and the second build wrote its tiles into the directory the first
    had already promoted - the graph being served - leaving `current` and
    `previous` pointing at the same directory. The second build refuses instead,
    before it has written anything.
    """
    written = tiles.write_build_config(REPO / "valhalla", tmp_path, Variant.EBIKE, "b1")
    assert written.is_file()

    with pytest.raises(tiles.BuildDirectoryExists, match="b1"):
        tiles.write_build_config(REPO / "valhalla", tmp_path, Variant.EBIKE, "b1")

    # A different variant of the same build is a different directory, and a
    # different build id on the same variant is fine.
    tiles.write_build_config(REPO / "valhalla", tmp_path, Variant.STANDARD, "b1")
    tiles.write_build_config(REPO / "valhalla", tmp_path, Variant.EBIKE, "b2")


def test_the_tail_of_a_run_quotes_the_end_of_both_streams_and_says_which() -> None:
    """What a failed command's report is built from.

    Both streams, because which one carries the diagnosis is the command's
    business: osmium and curl write theirs to stderr, while a Valhalla binary
    under the top-level `logging.type: std_out` puts its last words on stdout. The
    end of each, because these are unbounded - a six-hour tile build, a
    retried 1-2 GB transfer - and the reason a command stopped is the last
    thing it wrote. And an empty stream says so, rather than leaving a blank
    the reader has to interpret as "nothing" or as "this was dropped".
    """
    output = tiles.CommandOutput(stdout="", stderr="\n".join(f"line {n}" for n in range(1, 51)))

    tail = output.tail(3)

    assert "line 50" in tail and "line 48" in tail, "the end of the stream"
    assert "line 47" not in tail, "and no more of it than was asked for"
    assert "the last 3 lines of stderr" in tail and "the last 3 lines of stdout" in tail
    assert tail.index("stderr") < tail.index("stdout"), "the diagnosing stream first"
    assert "(nothing)" in tail, "an empty stream is said rather than left blank"


def test_blank_lines_do_not_spend_the_tails_budget() -> None:
    """The budget is for what a command said, and a blank line says nothing.

    Commands end on blank lines routinely - a progress bar's final newline, a
    shell's own trailing output, a redirect that flushed - and there are only
    ever a handful of lines to spend. Counted, four trailing newlines are
    enough to push the sentence that says why a six-hour tile build stopped out
    of the exception, the log record and the job row, and what the reader gets
    instead is blank space under a heading promising three lines.
    """
    output = tiles.CommandOutput(
        stdout="",
        stderr="opening the extract\nreading the transform\nthe reason it stopped\n\n\n\n",
    )

    tail = output.tail(3)

    assert "the reason it stopped" in tail, "the diagnosis is not spent on the trailing newlines"
    assert "opening the extract" in tail, "and the budget still reaches back three real lines"


# --- Which edge answers the sentinel read ----------------------------------------

SENTINEL_WAY = 4242
SENTINEL_EDGE = ((-77.0247, 38.9455), (-77.0247, 38.9468))


def trace_returning(edges, stdout=None):
    """A `valhalla_service` one-shot read that answers with these edges."""

    def run(command):
        body = stdout if stdout is not None else json.dumps({"edges": list(edges)})
        return tiles.CommandOutput(
            body,
            "2026/09/17 [INFO] Tile extract successfully loaded with tile count: 12\n",
        )

    return run


def test_only_the_sentinel_ways_edges_answer_the_cycle_lane_read(tmp_path) -> None:
    """`edge.way_id` was asked for and then thrown away.

    A map-snapped trace along a two-point shape returns every edge it matched,
    so a neighbouring way's own OSM-tagged separated lane - a real facility this
    project derived nothing for - answered for the sentinel, and the check that
    exists to prove the transform ran passed over a build where it had not.
    """
    run = trace_returning(
        [
            {"way_id": 999, "cycle_lane": "separated"},
            {"way_id": SENTINEL_WAY, "cycle_lane": "shared"},
        ]
    )
    assert (
        tiles.sample_cycle_lane(run, tmp_path / "c.json", SENTINEL_EDGE, SENTINEL_WAY) == "shared"
    ), "the neighbour's lane answered for the sentinel"


def test_two_ways_that_agree_about_the_lane_still_answer_nothing(tmp_path) -> None:
    """Without the way id, the trace has to lie along one way for the answer to
    belong to the sentinel at all. A trace that also snapped onto a neighbouring
    way carrying its own OSM `cycleway=track` agrees with a transformed
    sentinel, and agreement is no evidence that the transform ran: the lane may
    be the neighbour's alone. The edges here differ only in their way ids, so
    the one-way guard is the only thing that can refuse them."""
    config = tmp_path / "c.json"
    spanning = trace_returning(
        [{"way_id": 1, "cycle_lane": "separated"}, {"way_id": 2, "cycle_lane": "separated"}]
    )
    assert tiles.sample_cycle_lane(spanning, config, SENTINEL_EDGE) is None
    # The same two edges on one way are an answer, so it is the second way id
    # and nothing else in the input that the refusal above turns on.
    one_way = trace_returning(
        [{"way_id": 1, "cycle_lane": "separated"}, {"way_id": 1, "cycle_lane": "separated"}]
    )
    assert tiles.sample_cycle_lane(one_way, config, SENTINEL_EDGE) == "separated"


def test_a_cycle_lane_read_that_cannot_be_attributed_to_one_way_answers_nothing(tmp_path) -> None:
    """Two more ways of not knowing, both of which used to produce a value.

    An edge with no way id means the attribute was not asked for or the build
    does not carry it, and every edge then looks alike; and edges of one way
    that disagree mean the transform reached part of the block, which is
    exactly the failure this read exists to catch and not a tie to be broken by
    taking the first or the last.
    """
    config = tmp_path / "c.json"

    # What dropping "edge.way_id" from the request produces: Valhalla answers
    # with the attributes it was asked for and no others.
    unidentified = trace_returning([{"cycle_lane": "separated"}, {"cycle_lane": "separated"}])
    assert tiles.sample_cycle_lane(unidentified, config, SENTINEL_EDGE) is None
    assert tiles.sample_cycle_lane(unidentified, config, SENTINEL_EDGE, SENTINEL_WAY) is None

    disagreeing = trace_returning(
        [
            {"way_id": SENTINEL_WAY, "cycle_lane": "separated"},
            {"way_id": SENTINEL_WAY, "cycle_lane": "shared"},
        ]
    )
    assert tiles.sample_cycle_lane(disagreeing, config, SENTINEL_EDGE, SENTINEL_WAY) is None
    # And the same way, read twice, agreeing, is one answer rather than none.
    agreeing = trace_returning(
        [
            {"way_id": SENTINEL_WAY, "cycle_lane": "separated"},
            {"way_id": SENTINEL_WAY, "cycle_lane": "separated"},
        ]
    )
    assert tiles.sample_cycle_lane(agreeing, config, SENTINEL_EDGE, SENTINEL_WAY) == "separated"


def test_no_cycle_lane_reads_as_no_lane_rather_than_as_a_value(tmp_path) -> None:
    """Valhalla reports `none` for an edge with no cycle lane
    (baldr::CycleLane::kNone), and a non-empty string is truthy: a graph built
    with the transform's derived tags missing answered the sentinel read with
    "none", which is a value, and only the comparison against "separated" stood
    between that and a promoted graph."""
    run = trace_returning([{"way_id": SENTINEL_WAY, "cycle_lane": tiles.NO_CYCLE_LANE}])
    assert tiles.sample_cycle_lane(run, tmp_path / "c.json", SENTINEL_EDGE, SENTINEL_WAY) is None


def test_a_half_transformed_block_answers_nothing(tmp_path) -> None:
    """Agreement is over every edge on the way, `none` included.

    Reading `none` as no lane before asking whether the edges agree dropped the
    edges the transform had not reached, so a block with a derived lane on one
    edge and nothing on the next answered "separated" - the half-done transform
    this read exists to refuse. An edge that carries no cycle_lane attribute at
    all says no more than `none` does and is not dropped either. Every edge
    here is on the sentinel's way and carries its id, so disagreement is the
    only reason left to refuse; and each is checked with and without the way id
    the deployment may pass.
    """
    config = tmp_path / "c.json"
    for other in ({"cycle_lane": tiles.NO_CYCLE_LANE}, {}):
        for order in (1, -1):
            half = [
                {"way_id": SENTINEL_WAY, "cycle_lane": "separated"},
                {"way_id": SENTINEL_WAY, **other},
            ]
            run = trace_returning(half[::order])
            assert tiles.sample_cycle_lane(run, config, SENTINEL_EDGE) is None, (other, order)
            assert tiles.sample_cycle_lane(run, config, SENTINEL_EDGE, SENTINEL_WAY) is None, (
                other,
                order,
            )
    # Two edges with no lane, one saying so and one silent, agree: no lane.
    neither = trace_returning(
        [{"way_id": SENTINEL_WAY, "cycle_lane": tiles.NO_CYCLE_LANE}, {"way_id": SENTINEL_WAY}]
    )
    assert tiles.sample_cycle_lane(neither, config, SENTINEL_EDGE, SENTINEL_WAY) is None
    # And an empty or missing lane on its own is no lane, not a value.
    for silent in ({"cycle_lane": ""}, {"cycle_lane": None}, {}):
        run = trace_returning([{"way_id": SENTINEL_WAY, **silent}])
        assert tiles.sample_cycle_lane(run, config, SENTINEL_EDGE, SENTINEL_WAY) is None, silent


def test_the_request_asks_for_the_way_id_the_filter_needs(tmp_path) -> None:
    """The filter is only as good as the attribute list: an answer with no way
    ids in it cannot be narrowed to anything."""
    seen: list[list[str]] = []

    def run(command):
        seen.append(list(command))
        return tiles.CommandOutput(
            json.dumps({"edges": [{"way_id": SENTINEL_WAY, "cycle_lane": "separated"}]}), ""
        )

    tiles.sample_cycle_lane(run, tmp_path / "c.json", SENTINEL_EDGE, SENTINEL_WAY)
    attributes = json.loads(seen[0][3])["filters"]["attributes"]
    assert "edge.way_id" in attributes and "edge.cycle_lane" in attributes


def test_a_refusal_by_the_service_is_told_from_a_failure_of_the_command() -> None:
    """One-shot mode serialises the exception a request raised to stdout and
    exits 1, so "no edge near this location" reaches the runner as the same
    non-zero status a dropped download does. The body is what tells them
    apart; `run.py` is what turns the one into a terminal failure."""
    refusal = json.dumps(
        {
            "error_code": 171,
            "error": "No suitable edges near location",
            "status_code": 400,
            "status": "Bad Request",
        }
    )
    assert tiles.valhalla_exception(refusal)["error_code"] == 171
    assert tiles.valhalla_exception("2026/09/17 [ERROR] could not load config\n") is None
    assert tiles.valhalla_exception("") is None
    # A JSON body that is not an exception - a truncated response, an answer
    # from a build that failed for another reason - is not a refusal either.
    assert tiles.valhalla_exception(json.dumps({"edges": []})) is None
    assert tiles.valhalla_exception('{"error_code": 17') is None


@pytest.mark.parametrize(
    "leading",
    [
        "2026/09/24 12:00:00.000 [WARN] a line that ignored the logging configuration\n",
        "warning: {} is deprecated\n",
        '{"edges": []}\n',
        '{"truncated": \n',
    ],
    ids=["plain line", "a brace in a log line", "another object", "a broken object"],
)
def test_a_refusal_behind_leading_output_is_still_a_refusal(leading) -> None:
    """The body is not always the first thing on stdout. Whatever precedes it -
    a plain line, a line with a brace in it, an object that is not an exception,
    or one that does not parse - must not hide it, or the refusal is retried
    five times as an ordinary failure."""
    refusal = json.dumps({"error_code": 171, "error": "No suitable edges near location"})
    body = tiles.valhalla_exception(leading + refusal + "\n")
    assert body is not None and body["error_code"] == 171, leading


def test_an_error_code_inside_an_ordinary_response_is_not_a_refusal() -> None:
    """Stepped over whole: a key nested in a response that is not an exception
    body does not make the response one."""
    response = json.dumps({"edges": [{"way_id": 1, "error_code": 171}]})
    assert tiles.valhalla_exception(response) is None


def test_the_tile_extract_is_packed_verbosely(tmp_path) -> None:
    """`-v` is a log level and nothing else (valhalla_build_extract's own
    argument parsing), and it is the only record of which tiles went into the
    tar: the packer writes one file and says nothing about what it contains
    unless asked. A rebuild that has to be diagnosed after the fact has the
    build log and nothing else."""
    path, config = write_config(tmp_path)
    commands = tiles.tile_build_commands(
        path,
        tmp_path / "standard.osm.pbf",
        admin_pbf=tmp_path / "merged.osm.pbf",
        admin_db=Path(config["mjolnir"]["admin"]),
        timezone_db=Path(config["mjolnir"]["timezone"]),
    )
    packer = [c for c in commands if Path(c[0]).name == "valhalla_build_extract"]
    assert packer == [["valhalla_build_extract", "-c", str(path), "-v"]]
