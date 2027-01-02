"""Warming the routers after a start, a restart or a map swap: scripts/beta/warm-routers.sh and
its callers (the routing-speed review of 2026-12-13, item 9).

Each running router's tiles.tar is read on the host, then it gets one short route. Warming may
never fail what calls it: a deploy, a map swap or the restart hook. Run against stub compose, so
nothing here touches a server.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
WARM = REPO / "scripts" / "beta" / "warm-routers.sh"
HOOK = REPO / "scripts" / "beta" / "restart-routers.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")

# ps -q --status running NAME prints an id when $STUB_DIR/running/NAME exists (and never answers
# when $STUB_DIR/ps-hangs exists); exec logs the router it asks and fails when
# $STUB_DIR/route-fails exists, or, asked which graph it serves, prints $STUB_DIR/graph; restart
# logs the router.
STUB_COMPOSE = """#!/bin/sh
echo "$*" >> "$STUB_DIR/compose.log"
[ "$1" = --profile ] && shift 2
case "$1" in
  ps) [ -f "$STUB_DIR/ps-hangs" ] && exec sleep 100
      name=$(eval echo "\\${$#}"); cat "$STUB_DIR/running/$name" 2>/dev/null; exit 0 ;;
  restart) echo "$2" >> "$STUB_DIR/restarted"; exit 0 ;;
  exec) case "$*" in *routemaker-shared-graph*) cat "$STUB_DIR/graph" 2>/dev/null; exit 0 ;; esac
        [ -f "$STUB_DIR/route-fails" ] && exit 1
        for a in "$@"; do case "$a" in http://*) echo "$a" >> "$STUB_DIR/routes" ;; esac; done
        exit 0 ;;
esac
exit 3
"""


class Host:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.data = tmp / "data"
        (tmp / "running").mkdir()
        (tmp / "compose").write_text(STUB_COMPOSE)
        (tmp / "compose").chmod(0o755)

    def tiles(self, variant: str, text: str = "graph") -> Path:
        build = self.data / "tiles" / variant / "20261213T080000Z"
        build.mkdir(parents=True, exist_ok=True)
        (build / "tiles.tar").write_text(text)
        link = self.data / "tiles" / variant / "current"
        if not link.is_symlink():
            link.symlink_to(build.name)
        return build / "tiles.tar"

    def running(self, *names: str) -> None:
        for name in names:
            (self.tmp / "running" / name).write_text(f"id-{name}\n")

    def env(self, **extra: str) -> dict:
        return {
            "PATH": os.environ["PATH"],
            "HOME": str(self.tmp),
            "STUB_DIR": str(self.tmp),
            "RM_WARM_COMPOSE": str(self.tmp / "compose"),
            **extra,
        }

    def warm(self, *args: str, **extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(WARM), *args],
            capture_output=True,
            text=True,
            env=self.env(**extra),
            check=False,
            timeout=60,
        )

    def routes(self) -> list[str]:
        path = self.tmp / "routes"
        return path.read_text().split() if path.exists() else []


@pytest.fixture
def host(tmp_path: Path) -> Host:
    return Host(tmp_path)


def test_each_running_router_is_read_and_sent_one_route(host: Host) -> None:
    host.tiles("standard")
    host.tiles("mtb")
    host.running("valhalla-standard", "valhalla-mtb")

    done = host.warm("--data", str(host.data), "valhalla-standard", "valhalla-mtb")

    assert done.returncode == 0, done.stderr
    assert host.routes() == [
        "http://valhalla-standard:8002/route",
        "http://valhalla-mtb:8002/route",
    ]
    assert "valhalla-standard: read its tiles.tar" in done.stdout
    assert "WARNING" not in done.stdout


def test_a_router_named_twice_is_warmed_once_and_one_not_running_is_skipped(host: Host) -> None:
    host.tiles("standard")
    host.tiles("paved")
    host.running("valhalla-standard")

    done = host.warm(
        "--data", str(host.data), "valhalla-standard", "valhalla-paved", "valhalla-standard"
    )

    assert done.returncode == 0, done.stderr
    assert host.routes() == ["http://valhalla-standard:8002/route"]
    assert "valhalla-paved is not running (or docker did not answer in 30s); skipped" in done.stdout


@pytest.mark.parametrize(
    "case",
    ["route-fails", "no-tiles", "bad-budget", "no-data", "out-of-time", "not-a-router"],
)
def test_warming_never_fails(host: Host, case: str) -> None:
    """Every problem is a WARNING line and the exit status stays 0: a deploy, a swap or the
    restart hook never stops or rolls back for a router that was not warmed."""
    host.running("valhalla-standard")
    args = ["--data", str(host.data), "valhalla-standard"]
    extra: dict = {}
    if case != "no-tiles":
        host.tiles("standard")
    if case == "route-fails":
        (host.tmp / "route-fails").write_text("")
    elif case == "bad-budget":
        extra["RM_WARM_S"] = "soon"
    elif case == "no-data":
        args = ["valhalla-standard"]
    elif case == "out-of-time":
        extra["RM_WARM_S"] = "0"
    elif case == "not-a-router":
        args = ["--data", str(host.data), "photon; rm -rf /"]

    done = host.warm(*args, **extra)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING" in done.stdout


def test_rm_warm_0_turns_it_off(host: Host) -> None:
    host.tiles("standard")
    host.running("valhalla-standard")

    done = host.warm("--data", str(host.data), "valhalla-standard", RM_WARM="0")

    assert done.returncode == 0 and host.routes() == []


def test_the_tiles_are_read_on_the_host_not_in_a_container() -> None:
    """The point of the read: the pages are charged to the host's cgroup, not to the router's
    small cap. So the tar is read with a plain host `cat`, never through compose or docker."""
    text = WARM.read_text()
    read = next(line for line in text.splitlines() if "cat -- " in line)
    assert "compose" not in read and "docker" not in read
    assert "tiles/$variant/current/tiles.tar" in text


# --- the restart hook warms what it restarted, and a warming failure fails nothing ---


def _restart_host(tmp: Path, *, warm_exits: int) -> tuple[Host, dict]:
    host = Host(tmp)
    state = tmp / "state"
    state.mkdir()
    # RM_SRC holds the warm step: a stub that logs its arguments and exits warm_exits.
    warm = tmp / "src" / "scripts" / "beta" / "warm-routers.sh"
    warm.parent.mkdir(parents=True)
    warm.write_text(f'#!/bin/sh\necho "$*" >> "{tmp}/warmed"\nexit {warm_exits}\n')
    warm.chmod(0o755)
    vars_sh = state / "vars.sh"
    vars_sh.write_text(
        f"export RM_STATE={state}\nexport RM_SRC={tmp / 'src'}\nexport RM_DATA={host.data}\n"
    )
    vars_sh.chmod(0o600)
    host.tiles("standard")
    link = host.data / "tiles" / "standard" / "current"
    when = time.time() - 600
    os.utime(link, (when, when), follow_symlinks=False)
    host.running("valhalla-standard")
    (tmp / "started").mkdir()
    started = datetime.fromtimestamp(time.time() - 7200, UTC)
    (tmp / "started" / "id-valhalla-standard").write_text(
        started.strftime("%Y-%m-%dT%H:%M:%S.123456789Z") + "\n"
    )
    docker = tmp / "docker"
    docker.write_text('#!/bin/sh\n[ "$1" = inspect ] || exit 3\ncat "$STUB_DIR/started/$4"\n')
    docker.chmod(0o755)
    env = host.env(RM_VARS=str(vars_sh), RM_ROUTER_COMPOSE=str(tmp / "compose"), DOCKER=str(docker))
    return host, env


@pytest.mark.parametrize("warm_exits", [0, 1])
def test_the_restart_hook_warms_the_routers_it_restarted(tmp_path: Path, warm_exits: int) -> None:
    if shutil.which("flock") is None:
        pytest.skip("needs flock")
    host, env = _restart_host(tmp_path, warm_exits=warm_exits)

    done = subprocess.run(
        ["bash", str(HOOK), "check"], capture_output=True, text=True, env=env, check=False
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "restarted").read_text().split() == ["valhalla-standard"]
    assert (tmp_path / "warmed").read_text().split() == [
        "--data",
        str(host.data),
        "valhalla-standard",
    ]


def test_the_restart_hook_without_the_warm_step_still_restarts(tmp_path: Path) -> None:
    """A checkout from before warm-routers.sh: the pass restarts and says it did not warm."""
    if shutil.which("flock") is None:
        pytest.skip("needs flock")
    _, env = _restart_host(tmp_path, warm_exits=0)
    (tmp_path / "src" / "scripts" / "beta" / "warm-routers.sh").unlink()

    done = subprocess.run(
        ["bash", str(HOOK), "check"], capture_output=True, text=True, env=env, check=False
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "restarted").read_text().split() == ["valhalla-standard"]
    assert "not warmed" in done.stdout


def test_a_docker_that_does_not_answer_is_a_router_skipped_not_a_hung_pass(host: Host) -> None:
    host.tiles("standard")
    host.running("valhalla-standard")
    (host.tmp / "ps-hangs").write_text("")
    started = time.monotonic()

    done = host.warm("--data", str(host.data), "valhalla-standard", RM_WARM_S="2")

    assert done.returncode == 0, done.stderr
    assert time.monotonic() - started < 20
    assert "valhalla-standard is not running (or docker did not answer in 2s)" in done.stdout
    assert host.routes() == []


def test_the_shared_store_is_read_once_for_all_the_routers_on_it(host: Host) -> None:
    names = ("valhalla-standard", "valhalla-paved")
    for variant in ("standard", "paved"):
        host.tiles(variant)
    store = host.data / "tiles" / "shared" / "20261213T080000Z" / "store.bin"
    store.parent.mkdir(parents=True)
    store.write_text("store")
    host.running(*names)
    (host.tmp / "graph").write_text("shared\n")
    done = host.warm("--data", str(host.data), *names)
    assert done.returncode == 0
    assert "valhalla-standard: read its store.bin" in done.stdout
    assert "valhalla-paved: its graph is in the shared store, read already" in done.stdout
    assert len(host.routes()) == 2
    # Switched on, and the router went back to its own file: said, and that file is read.
    (host.tmp / "graph").write_text("plain\n")
    done = host.warm("--data", str(host.data), *names)
    assert done.stdout.count("WARNING") == 2
    assert "valhalla-paved: serves its tiles.tar, not the shared store" in done.stdout
    assert done.stdout.count("read its tiles.tar") == 2
    # Switched off with a store still there: nothing to say.
    (host.tmp / "graph").unlink()
    done = host.warm("--data", str(host.data), *names)
    assert "WARNING" not in done.stdout
    assert done.stdout.count("read its tiles.tar") == 2


def test_a_map_shipped_packed_has_its_store_read_whatever_the_router_says(host: Host) -> None:
    for variant in ("standard", "paved"):
        host.tiles(variant)
        (host.data / "tiles" / variant / "current" / "tiles.tar").unlink()
    store = host.data / "tiles" / "shared" / "20261213T080000Z" / "store.bin"
    store.parent.mkdir(parents=True)
    store.write_text("store")
    host.running("valhalla-standard", "valhalla-paved")
    done = host.warm("--data", str(host.data), "valhalla-standard", "valhalla-paved")
    assert "WARNING" not in done.stdout
    assert done.stdout.count("read its store.bin") == 1
