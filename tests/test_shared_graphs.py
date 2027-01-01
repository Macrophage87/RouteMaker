"""The routing graphs in one shared store: scripts/pack_graphs.py, valhalla/shared/ and what uses
them (docs/OPERATIONS.md, "One shared store for the routing graphs").

Small made-up graphs; the real ones were compared tile by tile and answer by answer when this was
built. The library is the committed one, loaded into Python as the router's container loads it.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import platform
import random
import shutil
import signal
import struct
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

import pytest
import yaml

from pipeline import retention

REPO = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO / "valhalla" / "shared"
BUILD = "20270101T000000Z"
PAGE = 4096

_spec = importlib.util.spec_from_file_location("pack_graphs", REPO / "scripts" / "pack_graphs.py")
packer = importlib.util.module_from_spec(_spec)
sys.modules["pack_graphs"] = packer
_spec.loader.exec_module(packer)
serve = packer.serve
_spec = importlib.util.spec_from_file_location(
    "check_beta_compose", REPO / "scripts" / "check_beta_compose.py"
)
beta_check = importlib.util.module_from_spec(_spec)
sys.modules["check_beta_compose"] = beta_check
_spec.loader.exec_module(beta_check)

needs_library = pytest.mark.skipif(
    sys.platform != "linux" or platform.machine() != "x86_64",
    reason="the library is for the router image's platform, x86-64 Linux",
)


def write_tar(path: Path, tiles: dict[int, bytes]) -> None:
    """A tiles.tar as Valhalla's tools write it, as far as anything here reads it."""
    index, body = b"", b""
    at = 512 + len(tiles) * 16
    for tile, data in tiles.items():
        at += 512  # the tile's own tar header
        index += struct.pack("<QII", at, tile, len(data))
        body += bytes(512) + data
        at += len(data)
    header = bytearray(512)
    header[:9] = b"index.bin"
    header[124:136] = b"%011o\0" % len(index)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(header) + index + body)


def make_graphs(tiles: Path, build: str = BUILD, seed: int = 1) -> dict[str, dict[int, bytes]]:
    """Four graphs: one changed in places, one the same but for a few bytes, one without a tile and
    with another whose size differs."""
    rng = random.Random(seed)
    standard = {i: rng.randbytes(rng.choice([700, PAGE * 5, PAGE * 40 + 8])) for i in range(1, 9)}
    standard[9] = rng.randbytes(PAGE * 64)
    weekend = dict(standard)
    weekend[9] = weekend[9][:5000] + b"weekend" + weekend[9][5007:]
    paved = {i: bytearray(data) for i, data in standard.items()}
    for data in paved.values():
        for at in range(0, len(data), PAGE * 30):
            data[at] ^= 1
    paved = {i: bytes(data) for i, data in paved.items()}
    no_trail = {i: data for i, data in standard.items() if i != 3}
    no_trail[9] = standard[9][:9000] + b"gone" + standard[9][9100:]
    graphs = {"no-trail": no_trail, "paved": paved, "standard": standard, "weekend": weekend}
    for name, content in graphs.items():
        write_tar(tiles / name / build / "tiles.tar", content)
        link = tiles / name / "current"
        link.unlink(missing_ok=True)
        link.symlink_to(build)
    return graphs


@pytest.fixture
def tiles(tmp_path: Path) -> Path:
    make_graphs(tmp_path / "tiles")
    return tmp_path / "tiles"


def run(*args: str) -> int:
    return packer.main([*args, "--keep-free", "0"])


@pytest.fixture
def packed(tiles: Path) -> Path:
    assert run("pack", "--tiles", str(tiles)) == 0
    return tiles / "shared" / BUILD


def through_library(folder: Path, variant: str, tmp_path: Path, size: int, code: str):
    """Python with the library loaded, its stand-in an empty file of `size`."""
    standin = tmp_path / f"{variant}-standin"
    with open(standin, "wb") as handle:
        handle.truncate(size)
    return subprocess.run(
        [sys.executable, "-I", "-c", code, str(standin)],
        env={
            "LD_PRELOAD": str(SHARED_DIR / "sharedgraph.so"),
            "RM_GRAPH_FILE": str(standin),
            "RM_GRAPH_MAP": str(folder / f"{variant}.map"),
            "RM_GRAPH_STORE": str(folder / "store.bin"),
        },
        capture_output=True,
        timeout=60,
        check=False,
    )


DUMP = """
import mmap, sys
f = open(sys.argv[1], "rb")
one = mmap.mmap(f.fileno(), 0, mmap.MAP_SHARED, mmap.PROT_READ)
count = len(open("/proc/self/maps").readlines())
two = mmap.mmap(f.fileno(), 0, mmap.MAP_SHARED, mmap.PROT_READ)
assert len(open("/proc/self/maps").readlines()) == count, "a second mapping was made"
one.close()
sys.stdout.buffer.write(two[:])
"""


@needs_library
def test_the_library_shows_each_graph_its_own_tiles(packed, tiles, tmp_path):
    graphs = make_graphs(tmp_path / "again")
    for name, content in graphs.items():
        graph = serve.read_map(packed, name)
        done = through_library(packed, name, tmp_path, graph.pages * PAGE, DUMP)
        assert done.returncode == 0, done.stderr
        view = done.stdout
        size = int(view[124:135], 8)
        index = list(struct.iter_unpack("<QII", view[512 : 512 + size]))
        assert {tile: view[at : at + length] for at, tile, length in index} == content
        assert all(at % PAGE == 0 for at, _, _ in index)
    store = (packed / "store.bin").stat().st_size
    plain = sum((tiles / name / BUILD / "tiles.tar").stat().st_size for name in graphs)
    assert store < plain / 2


def cost_of(runs, count) -> int:
    assert [r[0] for r in runs] == [0, *(r[1] for r in runs[:-1])]
    assert runs[-1][1] == count
    return sum(3 + (end - start if shift is None else 0) for start, end, shift in runs)


def test_choosing_sources_is_right_and_the_cheapest():
    rng = random.Random(5)
    for _ in range(300):
        count = rng.randint(1, 25)
        pages = [bytes([rng.randint(0, 2)]) for _ in range(count)]
        earlier, held = [], {}
        for g in range(rng.randint(0, 3)):
            other = [p if rng.random() < 0.8 else b"x" for p in pages][: rng.randint(1, count)]
            cuts = sorted({0, len(other), *(rng.randint(0, len(other)) for _ in range(2))})
            runs = [(a, b, 1000 * g + 100 * i) for i, (a, b) in enumerate(pairwise(cuts))]
            for a, b, shift in runs:
                for page in range(a, b):
                    held[shift + page] = other[page]
            earlier.append((other, runs))
        answer = packer.choose(pages, earlier, 3)
        for start, end, shift in answer:
            if shift is not None:
                assert all(held[shift + page] == pages[page] for page in range(start, end))
        # Page by page, every source at every page: the least any answer can cost.
        sources = {shift for _, runs in earlier for _, _, shift in runs}
        costs = {None: 0, **dict.fromkeys(sources, 0)}
        for at, page in enumerate(pages):
            best = min(costs.values()) if at else 0
            usable = {s for s in sources if held.get(s + at) == page}
            costs = {
                s: min(best + 3, costs[s] if at else 10**9) + (1 if s is None else 0)
                if s is None or s in usable
                else 10**9
                for s in costs
            }
        assert cost_of(answer, count) == min(costs.values())


def test_packing_twice_gives_the_same_bytes(packed, tiles):
    first = {p.name: p.read_bytes() for p in packed.iterdir()}
    assert run("pack", "--tiles", str(tiles)) == 1  # there already
    shutil.rmtree(packed)
    assert run("pack", "--tiles", str(tiles)) == 0
    assert {p.name: p.read_bytes() for p in packed.iterdir()} == first


def flip(path: Path, at: int) -> None:
    with open(path, "r+b") as handle:
        handle.seek(at)
        byte = handle.read(1)[0]
        handle.seek(at)
        handle.write(bytes([byte ^ 1]))


@pytest.mark.parametrize("name", ["store.bin", "paved.map"])
def test_verify_finds_one_wrong_byte(packed, tiles, capsys, name):
    assert run("verify", "--tiles", str(tiles)) == 0
    flip(packed / name, (packed / name).stat().st_size - 5)
    assert run("verify", "--tiles", str(tiles)) == 1
    assert "damaged" in capsys.readouterr().err


def test_verify_finds_a_tile_that_is_not_the_plain_files(packed, tiles, capsys):
    plain = tiles / "paved" / BUILD / "tiles.tar"
    flip(plain, plain.stat().st_size - 5)
    assert run("verify", "--tiles", str(tiles)) == 1
    assert "paved: tile 9 differs" in capsys.readouterr().err


def test_a_pack_that_fails_leaves_nothing(tiles, monkeypatch, capsys):
    monkeypatch.setattr(packer, "MAX_MAPPINGS", 3)
    assert run("pack", "--tiles", str(tiles)) == 1
    assert "mappings, over the 3 we allow" in capsys.readouterr().err
    assert list((tiles / "shared").iterdir()) == []


def test_a_pack_cut_off_leaves_nothing(tiles, monkeypatch):
    """A dropped SSH connection, mid-pack; and what a run killed outright left is cleared."""
    left = tiles / "shared" / ".20261201T000000Z.part"
    left.mkdir(parents=True)
    old = [signal.getsignal(n) for n in (signal.SIGHUP, signal.SIGTERM)]
    monkeypatch.setattr(packer, "verify_folder", lambda *_: signal.raise_signal(signal.SIGHUP))
    try:
        with pytest.raises(SystemExit):
            run("pack", "--tiles", str(tiles))
    finally:
        for number, handler in zip((signal.SIGHUP, signal.SIGTERM), old, strict=True):
            signal.signal(number, handler)
    assert list((tiles / "shared").iterdir()) == []


def test_a_pack_needs_room(tiles, capsys):
    assert packer.main(["pack", "--tiles", str(tiles), "--keep-free", "1e9"]) == 1
    assert "too little room" in capsys.readouterr().err
    assert not (tiles / "shared").exists()


def test_a_second_pack_or_prune_waits_its_turn(tiles, monkeypatch, capsys):
    """Without the lock the second emptied the folder the first then gave its final name."""
    whole, seen = packer.verify_folder, []

    def while_verifying(folder, *rest):
        whole(folder, *rest)
        seen.append(run("pack", "--tiles", str(tiles)))
        seen.append(run("prune", "--tiles", str(tiles)))

    monkeypatch.setattr(packer, "verify_folder", while_verifying)
    assert run("pack", "--tiles", str(tiles)) == 0
    assert seen == [1, 1]
    assert "another pack or prune is at work" in capsys.readouterr().err
    monkeypatch.undo()
    assert run("verify", "--tiles", str(tiles)) == 0


def test_prune_removes_what_a_killed_pack_left(packed, tiles):
    left = packed.with_name(".20261231T000000Z.part")
    left.mkdir()
    (left / "store.bin").write_bytes(b"half")
    assert packer.prune(tiles, dry_run=True) == [left.name]
    assert packer.prune(tiles) == [left.name]
    assert list(packed.parent.iterdir()) == [packed]


def test_a_store_can_be_read_by_other_users_whatever_the_umask(tiles):
    before = os.umask(0o077)
    try:
        assert run("pack", "--tiles", str(tiles)) == 0
    finally:
        os.umask(before)
    folder = tiles / "shared" / BUILD
    assert [p.stat().st_mode & 0o777 for p in (folder.parent, folder)] == [0o755, 0o755]
    assert {p.stat().st_mode & 0o777 for p in folder.iterdir()} == {0o644}


@pytest.mark.parametrize("size", [b"", b"00000000021", b"00000003100"])
def test_a_tar_that_is_not_whole_is_refused(tiles, capsys, size):
    """Empty; an index that is not whole entries; an index longer than the file."""
    header = (b"index.bin".ljust(124, b"\0") + size).ljust(512, b"\0") + bytes(64)
    (tiles / "paved" / BUILD / "tiles.tar").write_bytes(header if size else b"")
    assert run("pack", "--tiles", str(tiles)) == 1
    assert "FAILED" in capsys.readouterr().err
    assert list((tiles / "shared").iterdir()) == []


class Router:
    """serve.py's main, with the folders of a container in tmp_path and the router not started."""

    def __init__(self, tmp_path: Path, tiles: Path, monkeypatch) -> None:
        self.tar = tiles / "paved" / "current" / "tiles.tar"
        self.config = tmp_path / "valhalla-paved.json"
        self.config.write_text(json.dumps({"mjolnir": {"tile_extract": str(self.tar)}, "x": 1e-05}))
        self.run = tmp_path / "run"
        monkeypatch.setattr(serve, "SHARED", tiles / "shared")
        monkeypatch.setattr(serve, "RUN_DIR", self.run)
        monkeypatch.setattr(serve.os, "execvpe", self.execvpe)
        self.started = None

    def execvpe(self, command, argv, environment) -> None:
        self.started = (command, argv, environment)

    def start(self) -> int | None:
        self.started = None
        return serve.main(["valhalla_service", str(self.config), "2"])

    def served(self) -> str:
        assert self.started is not None
        command, argv, environment = self.started
        assert command == argv[0] == "valhalla_service"
        assert argv[2] == "2"
        config = json.loads(Path(argv[1]).read_text())
        assert config["x"] == 1e-05
        if config["mjolnir"]["tile_extract"] == str(self.tar):
            assert "LD_PRELOAD" not in environment
            assert not self.run.exists()
            return "plain"
        assert environment["LD_PRELOAD"] == str(SHARED_DIR / "sharedgraph.so")
        assert Path(config["mjolnir"]["tile_extract"]) == self.run / BUILD / "tiles.tar"
        return "shared"


@pytest.fixture
def router(tmp_path, tiles, monkeypatch) -> Router:
    return Router(tmp_path, tiles, monkeypatch)


@needs_library
def test_a_router_takes_the_store_and_reports_the_plain_files_time(packed, router):
    os.utime(router.tar, (1_790_000_000, 1_790_000_000))
    router.start()
    assert router.served() == "shared"
    assert (router.run / BUILD / "tiles.tar").stat().st_mtime == 1_790_000_000
    router.start()  # a container that restarts keeps its /tmp
    assert router.served() == "shared"


@needs_library
def test_a_router_can_run_without_its_tiles_tar(packed, router):
    wanted = router.tar.stat().st_mtime_ns
    router.tar.unlink()
    router.start()
    assert router.served() == "shared"
    assert (router.run / BUILD / "tiles.tar").stat().st_mtime_ns == wanted


def test_a_router_with_no_store_for_its_build_serves_the_plain_file(packed, router):
    packed.rename(packed.with_name("20261231T000000Z"))
    router.start()
    assert router.served() == "plain"


def other_build(tmp_path: Path) -> Path:
    make_graphs(tmp_path / "other", seed=2)
    assert run("pack", "--tiles", str(tmp_path / "other")) == 0
    return tmp_path / "other" / "shared" / BUILD


def cut_store(packed: Path, tmp_path: Path) -> None:
    os.truncate(packed / "store.bin", (packed / "store.bin").stat().st_size // 2)


def cut_map(packed: Path, tmp_path: Path) -> None:
    os.truncate(packed / "paved.map", 60)


def damaged_map(packed: Path, tmp_path: Path) -> None:
    flip(packed / "paved.map", 130)


def another_graphs_map(packed: Path, tmp_path: Path) -> None:
    shutil.copy(packed / "weekend.map", packed / "paved.map")


def no_store(packed: Path, tmp_path: Path) -> None:
    (packed / "store.bin").unlink()


def no_map(packed: Path, tmp_path: Path) -> None:
    (packed / "paved.map").unlink()


def another_maps_store(packed: Path, tmp_path: Path) -> None:
    shutil.copy(other_build(tmp_path) / "store.bin", packed / "store.bin")


def another_maps_pages(packed: Path, tmp_path: Path) -> None:
    """The right header and size, other pages behind it."""
    path = packed / "store.bin"
    raw = path.read_bytes()
    path.write_bytes(raw[:PAGE] + raw[PAGE * 2 :] + raw[PAGE : PAGE * 2])


def no_library(packed: Path, tmp_path: Path) -> None:
    pass


@pytest.mark.parametrize(
    "harm",
    [
        cut_store,
        cut_map,
        damaged_map,
        another_graphs_map,
        no_store,
        no_map,
        another_maps_store,
        another_maps_pages,
        no_library,
    ],
)
def test_a_store_that_fails_its_checks_is_never_served(
    packed, router, harm, tmp_path, monkeypatch, capfd
):
    harm(packed, tmp_path)
    if harm is no_library:
        monkeypatch.setattr(serve, "LIBRARY", tmp_path / "missing.so")
    router.start()
    assert router.served() == "plain"
    assert "WARNING" in capfd.readouterr().err
    router.tar.unlink()
    assert router.start() == 1
    assert router.started is None


@needs_library
def test_running_out_of_mappings_ends_the_process(tmp_path):
    limit = int(Path("/proc/sys/vm/max_map_count").read_text())
    if limit > 1_100_000:
        pytest.skip(f"this kernel allows {limit} mappings")
    runs = [(1 + i % 2 * 2, 1) for i in range(limit + 10)]
    (tmp_path / "x.map").write_bytes(
        serve.GraphMap(len(runs), 4, 0, bytes(32), runs, []).to_bytes("x")
    )
    (tmp_path / "store.bin").write_bytes(bytes(4 * PAGE))
    done = through_library(tmp_path, "x", tmp_path, len(runs) * PAGE, DUMP)
    assert done.returncode == 70
    assert b"more mappings than the kernel allows" in done.stderr


@needs_library
def test_a_run_outside_the_store_ends_the_process(tmp_path):
    (tmp_path / "x.map").write_bytes(serve.GraphMap(2, 4, 0, bytes(32), [(3, 2)], []).to_bytes("x"))
    (tmp_path / "store.bin").write_bytes(bytes(4 * PAGE))
    done = through_library(tmp_path, "x", tmp_path, 2 * PAGE, DUMP)
    assert done.returncode == 70
    assert b"outside the store" in done.stderr


def test_the_committed_library_is_built_from_this_source():
    """Fails when sharedgraph.c changed: run scripts/build_shared_graph_library.sh."""
    source = hashlib.sha256((SHARED_DIR / "sharedgraph.c").read_bytes()).hexdigest()
    assert f"sharedgraph-source:{source}".encode() in (SHARED_DIR / "sharedgraph.so").read_bytes()


def test_a_store_goes_only_after_the_last_graph_of_its_build(tmp_path):
    tiles = tmp_path / "tiles"
    old, served, new = "20261201T000000Z", "20261208T000000Z", "20261215T000000Z"
    for build in (old, served, new):
        for variant in ("standard", "paved"):
            (tiles / variant / build).mkdir(parents=True)
        (tiles / "shared" / build).mkdir(parents=True)
    for variant in ("standard", "paved"):
        (tiles / variant / "current").symlink_to(served)
    (tiles / "standard" / "previous").symlink_to(old)  # a rollback target for one of them
    assert packer.prune(tiles) == []
    pruned = retention.prune_tile_builds(tiles, keep=1)
    assert pruned == {"standard": [], "paved": [old], "shared": []}
    (tiles / "standard" / "previous").unlink()
    assert retention.prune_tile_builds(tiles, keep=1)["shared"] == [old]
    shutil.rmtree(tiles / "standard" / new)
    shutil.rmtree(tiles / "paved" / new)
    assert packer.prune(tiles, dry_run=True) == [new]
    assert packer.prune(tiles) == [new]
    assert [p.name for p in (tiles / "shared").iterdir()] == [served]
    assert retention.taken_build_ids(tiles) == {served}


OVERLAY = REPO / "compose.beta.shared-graphs.yaml"


def compose_arguments(tmp_path: Path, line: str) -> tuple[int, str]:
    env_file = tmp_path / "env"
    env_file.write_text(f"COMPOSE_PROJECT_NAME=test\n{line}\n")
    stub = tmp_path / "docker"
    stub.write_text('#!/bin/sh\necho "$*"\n')
    stub.chmod(0o755)
    done = subprocess.run(
        ["sh", str(REPO / "scripts" / "beta" / "beta-compose.sh"), "up", "-d", "valhalla-standard"],
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "BETA_ENV_FILE": str(env_file),
            "DOCKER": str(stub),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize(
    ("line", "code", "used"),
    [
        ("", 0, False),
        ("# BETA_SHARED_GRAPHS=1", 0, False),
        ("BETA_SHARED_GRAPHS=", 0, False),
        ("BETA_SHARED_GRAPHS=0", 0, False),
        ("BETA_SHARED_GRAPHS=1", 0, True),
        ("BETA_SHARED_GRAPHS=yes", 2, False),
    ],
)
def test_the_switch_is_off_unless_env_says_1(tmp_path, line, code, used):
    returncode, text = compose_arguments(tmp_path, line)
    assert returncode == code, text
    assert (f"-f {OVERLAY.name}" in text) is used
    if code == 0:
        assert text.rstrip().endswith("up -d valhalla-standard")


def test_switched_on_every_router_starts_through_serve_and_nothing_else_changes():
    overlay = yaml.safe_load(OVERLAY.read_text())["services"]
    base = yaml.safe_load((REPO / "compose.yaml").read_text())["services"]
    assert set(overlay) == {name for name in base if name.startswith("valhalla-")}
    for service in overlay.values():
        assert set(service) == {"entrypoint", "volumes"}
        assert service["entrypoint"][-1] == "/conf/shared/serve.py"
        (volume,) = service["volumes"]
        assert volume["read_only"] is True
        assert volume["bind"] == {"create_host_path": False}
        assert volume["target"] == str(serve.SHARED.parent)


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker compose renders the files")
@pytest.mark.parametrize("limit", [False, True])
def test_rendered_it_only_adds_to_each_router_with_or_without_the_shared_limit(limit):
    """Beside compose.beta.routers.yaml too, whichever comes first."""

    def rendered(*files: str) -> dict:
        command = ["docker", "compose", "-f", "compose.yaml", "-f", "compose.beta.yaml"]
        command += [part for name in files for part in ("-f", name)]
        command += ["--env-file", "/dev/null", "--profile", "offroad", "config"]
        done = subprocess.run(
            command,
            cwd=REPO,
            env={"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], **beta_check.DUMMY_ENV},
            capture_output=True,
            text=True,
            check=True,
        )
        return yaml.safe_load(done.stdout)

    others = ["compose.beta.routers.yaml"] if limit else []
    plain = rendered(*others)
    shared = rendered(*others, OVERLAY.name)
    assert shared["services"] == rendered(OVERLAY.name, *others)["services"]
    assert beta_check.check(shared, beta_check.DUMMY_ENV["DATA_ROOT"]) == []
    for name, service in shared["services"].items():
        if name.startswith("valhalla-"):
            assert service.pop("entrypoint")[-1] == "/conf/shared/serve.py"
            assert service["volumes"].pop()["target"] == str(serve.SHARED.parent)
            plain["services"][name].pop("entrypoint", None)
    assert shared["services"] == plain["services"]
