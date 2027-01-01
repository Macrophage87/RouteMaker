"""The beta routers' one shared memory limit: router-limit.sh, compose.beta.routers.yaml, the
wrapper's switch between the two sets of caps, and the checker's second mode.

systemd, Docker and the kernel are stubs here, as files in a temporary folder. That the kernel
enforces the limit was tried by hand in a virtual machine (the pull request)."""

from __future__ import annotations

import copy
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import check_beta_compose as beta  # noqa: E402

SCRIPT = (REPO / "scripts" / "beta" / "router-limit.sh").read_text()
ROUTERS_FILE = yaml.safe_load((REPO / "compose.beta.routers.yaml").read_text())
SLICE = beta.SHARED_SLICE
LIMIT = beta.SHARED_ROUTERS_MB * 1024**2
needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="docker is not installed")

# `docker info` and compose's calls; each `up`, with the caps file or without, moves the routers.
STUB_DOCKER = """#!/bin/bash
echo "docker $*" >> "$T/calls"
case "$*" in
  info*) cat "$T/driver" ;;
  "ps -q") ;;
  "ps -aq --no-trunc") echo c1 ;;
  compose*" ps -a --services"*|compose*" ps "*"--services"*) echo valhalla-standard ;;
  compose*" ps "*) echo c1 ;;
  compose*" up "*)
    [ ! -e "$T/up-fails" ] || exit 1
    case "$*" in *compose.beta.routers.yaml*) p=@SLICE@ ;; *) p= ;; esac
    echo "$p" > "$T/parent"
    echo "0::/system.slice/${p:+$p/}docker-c1.scope" > "$T/proc/7/cgroup"
    mkdir -p "$T/cg/system.slice/${p:+$p/}docker-c1.scope"
    echo "anon 1048576" > "$T/cg/system.slice/${p:+$p/}docker-c1.scope/memory.stat" ;;
  *"{{.HostConfig.CgroupParent}} {{.State.Pid}}"*) echo "$(cat "$T/parent") 7 /r" ;;
  *"{{.HostConfig.CgroupParent}}"*) echo "$(cat "$T/parent") /r" ;;
  *"{{.State.Pid}}"*) echo 7 ;;
esac
exit 0
""".replace("@SLICE@", SLICE)
# systemctl acted out on the folders; `-v` is the password prompt.
STUB_SUDO = """#!/bin/bash
echo "sudo $*" >> "$T/calls"
link="$T/units/slices.target.wants/@SLICE@"; g="$T/cg/system.slice/@SLICE@"
case "$*" in
  "systemctl enable"*) mkdir -p "${link%/*}"; ln -sf ../@SLICE@ "$link" ;;
  "systemctl disable"*) [ -e "$T/units/@SLICE@" ] || exit 1; rm -f "$link" ;;
  "systemctl start"*) mkdir -p "$g"
    sed -n 's/^MemoryMax=//p' "$T/units/@SLICE@" > "$g/memory.max"
    sed -n 's/^MemorySwapMax=//p' "$T/units/@SLICE@" > "$g/memory.swap.max" ;;
  "systemctl stop"*) rm -rf "$g" ;;
  systemctl*|*-v) ;;
  *) "$@" ;;
esac
""".replace("@SLICE@", SLICE)


class Host:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.src = tmp / "src"
        shutil.copytree(REPO / "scripts" / "lib", self.src / "scripts" / "lib")
        (self.src / "scripts" / "beta").mkdir()
        for name in ("router-limit.sh", "beta-compose.sh"):
            shutil.copy(REPO / "scripts" / "beta" / name, self.src / "scripts" / "beta" / name)
        for name in ("compose.yaml", "compose.beta.yaml", "compose.beta.routers.yaml"):
            shutil.copy(REPO / name, self.src / name)
        (self.src / ".env").write_text("COMPOSE_PROJECT_NAME=routemaker-beta\n")
        (self.src / "scripts" / "check_beta_compose.py").write_text("print('beta compose: ok')\n")
        self.script("warm-routers.sh", "#!/bin/sh\n")
        self.script("smoke-test.sh", "#!/bin/sh\n")
        for folder in ("units", "proc/7", "cg/system.slice", "state/cd"):
            (tmp / folder).mkdir(parents=True)
        (tmp / "cg" / "cgroup.controllers").write_text("cpu memory pids\n")
        (tmp / "proc" / "meminfo").write_text(f"MemAvailable: {6000 * 1024} kB\n")
        (tmp / "driver").write_text("2 systemd\n")
        for name, text in (("docker", STUB_DOCKER), ("sudo", STUB_SUDO)):
            (tmp / name).write_text(text)
            (tmp / name).chmod(0o755)
        (tmp / "vars.sh").write_text(
            f"export RM_STATE={tmp}/state RM_SRC={self.src} RM_DATA={tmp}\n"
        )
        self.compose("up", "-d", "valhalla-standard")

    def script(self, name: str, text: str) -> None:
        path = self.src / "scripts" / "beta" / name
        path.write_text(text)
        path.chmod(0o755)

    def env(self) -> dict[str, str]:
        return {
            "PATH": os.environ["PATH"],
            "HOME": str(self.tmp),
            "T": str(self.tmp),
            "DOCKER": str(self.tmp / "docker"),
            "SUDO": str(self.tmp / "sudo"),
            "RM_VARS": str(self.tmp / "vars.sh"),
            "RM_LIMIT_UNITS": str(self.tmp / "units"),
            "RM_LIMIT_CGROUP": str(self.tmp / "cg"),
            "RM_LIMIT_PROC": str(self.tmp / "proc"),
            "RM_LIMIT_SYSTEMD": str(self.tmp),
            "RM_LIMIT_SMOKE_TRIES": "1",
            "RM_LIMIT_LOCK_WAIT_S": "0",
        }

    def _run(self, name: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(self.src / "scripts" / "beta" / name), *args],
            env=self.env(),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def limit(self, *args: str) -> subprocess.CompletedProcess:
        return self._run("router-limit.sh", *args)

    def compose(self, *args: str) -> subprocess.CompletedProcess:
        # compose runs under env -i, so the stub finds its folder by its own line.
        (self.tmp / "docker").write_text(
            STUB_DOCKER.replace("#!/bin/bash\n", f"#!/bin/bash\nT={self.tmp}\n", 1)
        )
        return self._run("beta-compose.sh", *args)

    def calls(self) -> str:
        return (self.tmp / "calls").read_text()

    def parent(self) -> str:
        return (self.tmp / "parent").read_text().strip()

    def as_before(self) -> bool:
        gone = not (self.tmp / "units" / SLICE).exists()
        return gone and self.parent() == "" and self.limit("check").returncode == 1


@pytest.fixture
def host(tmp_path: Path) -> Host:
    return Host(tmp_path)


def test_the_script_and_the_checker_hold_one_figure() -> None:
    assert re.search(r"(?m)^LIMIT=(\d+)", SCRIPT)[1] == str(LIMIT)
    assert re.search(r"(?m)^SLICE=(\S+)", SCRIPT)[1] == SLICE
    # Inside system.slice by its name, where the other sites' services are, not beside it.
    assert SLICE.startswith("system-") and SLICE.count("-") == 1


def test_the_larger_caps_file_changes_only_the_caps_and_the_slice() -> None:
    services = ROUTERS_FILE["services"]
    overlay = (REPO / "compose.beta.yaml").read_text()
    assert set(services) == set(re.findall(r"(?m)^  (valhalla-[a-z-]+):", overlay))
    workers = {"valhalla-standard": 3}
    workers |= dict.fromkeys(("valhalla-offroad", "valhalla-mtb", "valhalla-paved-weekend"), 1)
    for name, service in services.items():
        cap = f"{workers.get(name, 2) * 1024}M"
        assert service == {
            "cgroup_parent": SLICE,
            "memswap_limit": cap,
            "deploy": {"resources": {"limits": {"memory": cap}}},
        }


def test_a_host_without_the_limit_keeps_the_smaller_caps(host: Host) -> None:
    done = host.limit("check")
    assert done.returncode == 1 and "not set up" in done.stdout
    up = host.compose("up", "-d", "valhalla-standard")
    assert up.returncode == 0 and up.stderr == ""
    assert "compose.beta.routers.yaml" not in host.calls()


def test_install_moves_the_routers_and_undo_brings_them_back(host: Host) -> None:
    done = host.limit("install")
    assert done.returncode == 0, done.stdout + done.stderr
    lines = re.findall(r"Test (\d+) of 12: .* \.\.\. PASS", done.stdout)
    assert lines == [str(n) for n in range(1, 13)]
    assert done.stdout.rstrip().splitlines()[-1].startswith("router-limit.sh install: PASSED")
    assert host.limit("check").returncode == 0 and host.parent() == SLICE
    undo = host.limit("undo")
    assert undo.returncode == 0, undo.stdout + undo.stderr
    assert host.as_before()
    # The limit goes only after the routers have left it.
    calls = host.calls()
    assert calls.rindex(" up -d ") < calls.index("sudo systemctl stop")


@pytest.mark.parametrize("driver", ["1 systemd", "2 cgroupfs", "1 cgroupfs", ""])
def test_an_unsupported_docker_is_refused_before_anything_changes(host: Host, driver: str) -> None:
    (host.tmp / "driver").write_text(driver + "\n")
    done = host.limit("install")
    assert done.returncode != 0 and "'2 systemd' is needed" in done.stderr
    assert "install: FAILED" in done.stderr
    assert "sudo" not in host.calls() and host.as_before()


def test_a_host_short_of_memory_is_refused(host: Host) -> None:
    (host.tmp / "proc" / "meminfo").write_text(f"MemAvailable: {5518 * 1024} kB\n")
    done = host.limit("install")  # 5518 + the 1 MiB held, of 5520
    assert done.returncode != 0 and "under 5520 MiB" in done.stderr
    assert "sudo" not in host.calls()


@pytest.mark.parametrize("breaks", ["smoke", "up"])
def test_a_failed_install_puts_everything_back(host: Host, breaks: str) -> None:
    if breaks == "smoke":
        host.script("smoke-test.sh", f'#!/bin/sh\n[ "$(cat {host.tmp}/parent)" = "" ]\n')
    else:
        # the move into the slice fails; the move back does not
        text = (host.tmp / "docker").read_text()
        text = text.replace('[ ! -e "$T/up-fails" ]', '! [[ "$*" == *routers.yaml* ]]')
        (host.tmp / "docker").write_text(text)
    done = host.limit("install")
    assert done.returncode != 0
    assert "the slice is gone" in done.stdout, done.stdout + done.stderr
    assert host.as_before()


# Two routers that are up or down by a file each: the move into the slice takes both down, then does
# @THEN@; any other `up` starts the ones it names.
STUB_SWAP = """
case "$*" in
  compose*" ps "*"--status running"*) cd "$T/up" && ls; exit ;;
  compose*" ps "*"--services"*) printf '%s\\n' valhalla-ebike valhalla-standard; exit ;;
  compose*routers.yaml*" up "*)
    rm -f "$T"/up/*
    touch "$T/swapping"
    @THEN@ ;;
esac
case "$*" in compose*" up "*)
  for a in "$@"; do case "$a" in valhalla-*) touch "$T/up/$a" ;; esac; done ;;
esac
"""
BOTH_UP = ["valhalla-ebike", "valhalla-standard"]


def two_routers(host: Host, then: str) -> None:
    (host.tmp / "up").mkdir()
    for name in BOTH_UP:
        (host.tmp / "up" / name).touch()
    first = f"#!/bin/bash\nT={host.tmp}\n"
    text = (host.tmp / "docker").read_text()
    assert text.startswith(first)
    swap = STUB_SWAP.replace("@THEN@", then)
    (host.tmp / "docker").write_text(text.replace(first, first + swap, 1))


def came_back(host: Host, out: str) -> None:
    assert sorted(p.name for p in (host.tmp / "up").iterdir()) == BOTH_UP, out
    assert "the routers have their own smaller caps again and the slice is gone" in out
    assert "install: FAILED" in out
    log = (host.tmp / "state" / "router-limit.log").read_text()
    assert "smaller caps again" in log and "install: FAILED" in log
    assert host.as_before()
    assert not (host.tmp / "state" / "router-limit.running").exists()


def test_a_swap_that_fails_half_way_starts_every_router_again(host: Host) -> None:
    two_routers(host, then='touch "$T/up/valhalla-ebike"; exit 1')
    done = host.limit("install")
    assert done.returncode != 0
    came_back(host, done.stdout + done.stderr)


def test_ctrl_c_during_the_swap_starts_every_router_again_and_says_so(host: Host) -> None:
    two_routers(host, then='ps -o sid= -p $$ > "$T/session"; sleep 2')
    run = subprocess.Popen(
        [str(host.src / "scripts" / "beta" / "router-limit.sh"), "install"],
        env=host.env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        for _ in range(300):
            if (host.tmp / "swapping").exists():
                break
            time.sleep(0.1)
        # Ctrl-C reaches everything in the terminal's foreground group: the log's tee as well.
        os.killpg(run.pid, signal.SIGINT)
        out, _ = run.communicate(timeout=60)
    finally:
        run.kill()
    assert run.returncode == 130, out
    # Compose stops on Ctrl-C even where it is ignored, so it must not be in that group at all.
    assert int((host.tmp / "session").read_text()) != run.pid
    came_back(host, out)


def test_an_undo_that_cannot_move_the_routers_keeps_the_limit(host: Host) -> None:
    assert host.limit("install").returncode == 0
    (host.tmp / "up-fails").touch()
    done = host.limit("undo")
    assert done.returncode != 0 and "not finished" in done.stderr
    assert (host.tmp / "cg" / "system.slice" / SLICE / "memory.max").exists()
    assert (host.tmp / "units" / SLICE).exists()
    (host.tmp / "up-fails").unlink()
    assert host.limit("undo").returncode == 0 and host.as_before()


def test_undo_starts_the_routers_an_install_left_stopped_before_it_wrote_the_slice(
    host: Host,
) -> None:
    left = host.tmp / "state" / "router-limit.running"
    left.write_text("valhalla-standard\n")
    done = host.limit("undo")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing to undo" not in done.stdout and host.as_before() and not left.exists()


def test_undo_still_works_when_the_slice_file_was_removed_by_hand(host: Host) -> None:
    """The one way to larger caps with no limit: the alert then says to run undo."""
    assert host.limit("undo").returncode == 0 and "sudo" not in host.calls()
    assert host.limit("install").returncode == 0
    (host.tmp / "units" / SLICE).unlink()
    (host.tmp / "cg" / "system.slice" / SLICE / "memory.max").write_text("max\n")
    done = host.limit("undo")
    assert done.returncode == 0, done.stdout + done.stderr
    assert host.parent() == "" and host.as_before()


@pytest.mark.parametrize(
    "broken",
    ["raised", "no limit", "swap", "gone", "not at boot", "other figure", "driver", "cgroup v1"],
)
def test_the_larger_caps_go_as_soon_as_the_limit_is_not_enforced(host: Host, broken: str) -> None:
    assert host.limit("install").returncode == 0
    group = host.tmp / "cg" / "system.slice" / SLICE
    unit = host.tmp / "units" / SLICE
    match broken:
        case "raised":
            (group / "memory.max").write_text(f"{LIMIT * 2}\n")
        case "no limit":
            (group / "memory.max").write_text("max\n")
        case "swap":
            (group / "memory.swap.max").write_text("max\n")
        case "gone":
            shutil.rmtree(group)
        case "not at boot":
            (host.tmp / "units" / "slices.target.wants" / SLICE).unlink()
        case "other figure":
            unit.write_text(unit.read_text().replace(str(LIMIT), str(LIMIT * 2)))
        case "driver":
            (host.tmp / "driver").write_text("2 cgroupfs\n")
        case "cgroup v1":
            (host.tmp / "cg" / "cgroup.controllers").unlink()
    done = host.limit("check")
    assert done.returncode == 1 and "not in force" in done.stdout
    (host.tmp / "calls").write_text("")
    up = host.compose("up", "-d", "valhalla-standard")
    assert up.returncode == 0 and "its own smaller cap" in up.stderr
    assert "compose.beta.routers.yaml" not in host.calls() and host.parent() == ""


# --- the checker's second mode ---


@pytest.fixture(scope="module")
def shared() -> dict:
    if shutil.which("docker") is None:
        pytest.skip("docker is not installed")
    return beta.render(offroad=True, shared=True)["services"]


def test_the_routers_count_as_5_gib_under_the_same_ceiling(shared: dict) -> None:
    assert (
        beta.check({"services": shared}, beta.DUMMY_ENV["DATA_ROOT"], beta.bind_semantics()) == []
    )
    assert beta.resident_bytes(shared) == 9856 * 1024**2  # compose.beta.yaml's header
    assert beta.map_room_bytes(shared) == 0
    assert beta.peak_bytes(shared) == 10112 * 1024**2
    assert beta.MAX_RESIDENT_GB == 11.4
    for name, service in shared.items():
        assert service["cpu_shares"] == 512 and service["oom_score_adj"] == 500, name
    over = copy.deepcopy(shared)
    over["api"]["deploy"]["resources"]["limits"]["memory"] = "3900M"  # 1852M more: over 11.4 GiB
    assert any("resident total" in p for p in beta.check_budget(over))


def test_the_larger_caps_without_the_slice_are_refused(shared: dict) -> None:
    bare = copy.deepcopy(shared)
    for service in bare.values():
        service.pop("cgroup_parent", None)
    assert any("resident total" in p for p in beta.check({"services": bare}))


def test_a_router_left_out_and_anything_else_in_the_slice_are_refused(shared: dict) -> None:
    mixed = copy.deepcopy(shared)
    del mixed["valhalla-mtb"]["cgroup_parent"]
    mixed["photon"]["cgroup_parent"] = SLICE
    mixed["valhalla-ebike"]["cgroup_parent"] = "other.slice"
    found = "\n".join(beta.check_shared_limit(mixed))
    assert "valhalla-mtb: outside" in found and "valhalla-ebike: outside" in found
    assert "photon: cgroup_parent" in found and "'other.slice'" in found


def test_the_slice_belongs_to_the_larger_caps_file_alone(tmp_path: Path) -> None:
    assert beta.check_source_limit() == []
    (tmp_path / "compose.beta.yaml").write_text(
        f"services:\n  valhalla-mtb:\n    cgroup_parent: {SLICE}\n"
    )
    assert "valhalla-mtb: cgroup_parent belongs" in beta.check_source_limit(tmp_path)[0]
