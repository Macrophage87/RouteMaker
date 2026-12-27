"""scripts/cloud/box-test.sh, the test box's session, against stand-ins.

Nothing here touches Docker, Tailscale, the firewall, AWS or this machine's power. The fake `docker`
keeps the database's schemas in a file and answers the few questions the script asks; `tailscale`,
`iptables`, `shutdown` and the rest record what they were told. The locks are real. What a real
Docker, PostGIS, Caddy and iptables did with the same script is in docs/OPERATIONS.md, "The test
box".
"""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import subprocess
import time
from contextlib import suppress
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
BOX_TEST = REPO / "scripts" / "cloud" / "box-test.sh"
REBUILD = REPO / "scripts" / "cloud" / "box-rebuild.sh"
FETCH_BASEMAP = REPO / "scripts" / "fetch_basemap.sh"
RUN = "cloud-20261223"
URL = f"s3://bucket/rebuild-checkpoints/transfer/{RUN}"
BUILD = "20261223T101010Z"
COMMIT = "a" * 40
NAME = "spare.tail1234.ts.net"
VARIANTS = ("standard", "no-trail", "ebike", "weekend", "offroad", "mtb", "paved", "paved-weekend")

pytestmark = [
    pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash"),
    pytest.mark.skipif(not Path("/proc/locks").exists(), reason="needs Linux's /proc/locks"),
]

LOG = '#!/usr/bin/env bash\nprintf \'%s %s\\n\' "$(basename "$0")" "$*" >>"$FAKE_DIR/calls.log"\n'
FAKE_DOCKER = (
    LOG
    + r"""
all="$*"
if [ "$1" = run ]; then
  # npm ci, and the front end's build into the folder mounted at /out
  for a in "$@"; do case "$a" in
    *:/out) [ ! -e "$FAKE_DIR/front_fails" ] || { echo "vite: no" >&2; exit 1; }
      mkdir -p "${a%:/out}/assets"; echo 'x routemaker-test-map' >"${a%:/out}/assets/App.js"
      echo '<html><head><title>x</title></head></html>' >"${a%:/out}/index.html" ;;
    *:/app) mkdir -p "${a%:/app}/node_modules" ;;
    *:/fetch_basemap.sh:ro) [ ! -e "$FAKE_DIR/slow_base_map" ] || sleep 300
      [ ! -e "$FAKE_DIR/base_map_fails" ] || exit 1
      d=$(sed 's/.*DATA_ROOT=\([^ ]*\) .*/\1/' <<<"$all")/basemap
      areas=$(sed 's/.*RM_COVERAGE_AREAS=\([^ ]*\) .*/\1/' <<<"$all")
      RM_COVERAGE_AREAS=$areas sh "${a%:/fetch*}" --print-stamps |
        sed -n 's/^.region.source //p' >"$d/.region.source"
      echo assets >"$d/.assets.source"; echo new >"$d/region.pmtiles" ;;
  esac; done
  exit 0
fi
[ "$1" != network ] || { echo 0123456789abcdef0123; exit 0; }
if [ -e "$FAKE_DIR/db_down" ]; then # nothing answers before the database is started
  case "$all" in
    *" up -d --wait "*postgis*) [ -e "$FAKE_DIR/db_broken" ] && exit 1; rm "$FAKE_DIR/db_down" ;;
    *" exec "*psql*) exit 1 ;;
  esac
fi
s="$FAKE_DIR/schemas"
has() { grep -qw "$1" "$s" && echo "$2" || echo "$3"; }
case "$all" in
  *"compose"*" run "*route_scorecard.py\ http*)
    out=$(sed 's/.*-v \([^ ]*\):\/out.*/\1/' <<<"$all")
    echo '{"rows": {"a": {"status": 200}, "b": {"status": 503}}}' >"$out/routes.json" ;;
  *"compose"*" run "*route_scorecard.py\ report*)
    out=$(sed 's/.*-v \([^ ]*\):\/out.*/\1/' <<<"$all"); echo "the report" >"$out/report.md" ;;
  *"RENAME TO staging"*) sed -i 's/\blive\b/staging/' "$s" ;;
  *"RENAME TO live"*) sed -i 's/\bstaging\b/live/' "$s" ;;
  *"IS NOT NULL AND to_regnamespace"*) [ "$(has live 1 0)$(has staging 1 0)" = 10 ] && echo t ||
    echo f ;;
  *"(to_regnamespace"*) echo "$(has live 1 0) $(has staging 1 0) $(has old 1 0)" ;;
  *valhalla_upstream*) cat "$FAKE_DIR/served" ;;
  *169.254.169.254*) cat "$FAKE_DIR/reached" 2>/dev/null; echo tried ;;
esac
exit 0
"""
)
FAKES = {
    "docker": FAKE_DOCKER,
    "sudo": '#!/usr/bin/env bash\nexec "$@"\n',
    "aws": LOG
    + 'd="$FAKE_DIR/s3/${4#s3://}"; [ "$2" = cp ] || exit 0\n'
    + '[ ! -e "$FAKE_DIR/s3_down" ] || exit 1\n'
    + 'case "$*" in *--recursive*) mkdir -p "$d"; cp -r "$3". "$d"; rm -f "$d/SHA256SUMS" ;;\n'
    + '*) cp "$3" "$d" ;; esac\n',
    "git": f"#!/bin/sh\necho {COMMIT}\n",
    "tailscale": LOG
    + 'case "$1" in\n'
    + '  up) [ ! -e "$FAKE_DIR/signed_out" ] || { echo "https://login.ts/a/x"; exit 1; } ;;\n'
    + '  status) [ ! -e "$FAKE_DIR/no_https" ] && c=\'["x"]\' || c=null\n'
    + f'    echo \'{{"Self": {{"DNSName": "{NAME}.", "TailscaleIPs": ["fd7a::1", "100.64.0.1"]}},\''
    + ' "\\"CertDomains\\": $c}" ;;\n'
    + "esac\n",
    "iptables": LOG
    + 'case "$*" in *"-nvxL RM-TEST-IN"*) echo Chain; echo pkts\n'
    + '  cat "$FAKE_DIR/packets" 2>/dev/null || echo "5 9" ;; esac\n',
    "ip6tables": LOG,
    "curl": LOG
    + 'case "$*" in\n'
    + '  *instance-action*) [ -e "$FAKE_DIR/spot_notice" ] ;;\n'
    + '  *api/token*) [ -e "$FAKE_DIR/spot_notice" ] && echo token ;;\n'
    + '  *ts.net*) cat "$HOME/cloud-runs/.box-test/site/index.html" ;;\n'
    + '  *.gpg) echo KEY ;; *keyring.list) echo "deb x" ;;\n'
    + "esac\n",
    "crontab": '#!/bin/sh\ncat "$FAKE_DIR/crontab" 2>/dev/null\n',
    "pgrep": '#!/bin/sh\n[ -e "$FAKE_DIR/ssm" ]\n',
    "shutdown": LOG
    + '[ "$1" = -c ] && rm -f "$FAKE_DIR/scheduled"\n'
    + 'at=$(( ($(date +%s) + 10#0$(tr -dc 0-9 <<<"$2") * 60) * 1000000 ))\n'
    + '[ "$1" = -P ] && echo "USEC=$at" >"$FAKE_DIR/scheduled"\nexit 0\n',
    "systemctl": LOG,
    "poweroff": LOG,
    "apt-get": LOG,
    "df": '#!/bin/sh\necho Avail\ncat "$FAKE_DIR/avail" 2>/dev/null || echo 107374182400\n',
}


def _base_map_stamp(areas: str) -> str:
    said = subprocess.run(
        ["sh", str(FETCH_BASEMAP), "--print-stamps"],
        env={**os.environ, "RM_COVERAGE_AREAS": areas},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return said.splitlines()[0].removeprefix(".region.source ")


@pytest.fixture
def box(tmp_path):
    fake, bin_dir, home = tmp_path / "fake", tmp_path / "bin", tmp_path / "home"
    for d in (fake / "s3", bin_dir):
        d.mkdir(parents=True)
    for name, body in FAKES.items():
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    runs, build, data = home / "cloud-runs", home / "rm-build", tmp_path / "data"
    run = runs / RUN
    for d in (run / "in", run / "out", run / "state", run / "report", build / "frontend", data):
        d.mkdir(parents=True)
    (run / "in" / "MANIFEST.txt").write_text(f"commit={COMMIT}\nareas=dc-baltimore\n")
    (run / "out" / "MANIFEST.txt").write_text(f"build={BUILD}\n")
    (run / "state" / "upload.done").touch()
    (data / ".cloud-run").write_text(URL + "\n")
    (data / "basemap").mkdir()
    (data / "basemap" / "region.pmtiles").write_text("map")
    (data / "basemap" / ".region.source").write_text(_base_map_stamp("dc-baltimore") + "\n")
    (build / "scripts").mkdir()
    shutil.copy(FETCH_BASEMAP, build / "scripts")
    for v in VARIANTS:
        (data / "tiles" / v / BUILD).mkdir(parents=True)
        (data / "tiles" / v / BUILD / "tiles.tar").write_text("t")
        (data / "tiles" / v / "current").symlink_to(BUILD)
    (build / ".env").write_text(f"TAG=cloud\nDATA_ROOT={data}\nCOMPOSE_PROJECT_NAME=routemaker\n")
    (build / "compose.override.yaml").write_text("services: {}\n")
    shutil.copy(REPO / "Caddyfile", build / "Caddyfile")
    for name in ("package.json", "package-lock.json"):
        (build / "frontend" / name).write_text("{}")
    (fake / "schemas").write_text("staging old\n")
    (fake / "served").write_text(f"1 {BUILD}\n")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(home),
        "FAKE_DIR": str(fake),
        "TZ": "UTC",
        "CLOUD_POWEROFF": "poweroff",
        "CLOUD_SHUTDOWN_SCHEDULED": str(fake / "scheduled"),
        "CLOUD_IDLE_WATCH_FILE": str(tmp_path / "idle-stop.watch"),
        "CLOUD_IDLE_ROOT": str(tmp_path / "root"),
        "CLOUD_TEST_ROOT": str(tmp_path / "root"),
        "CLOUD_TEST_POLL_S": "0.2",
        "CLOUD_TEST_GRACE_S": "0",
        "CLOUD_TEST_CUT_S": "2",
        "DOCKER": "docker",
    }
    for name in ("SF_LOG", "SUDO", "AWS_REGION", "AWS_DEFAULT_REGION"):
        env.pop(name, None)
    # box-test.sh starts copies of itself; its own folder may get a simulation of a test's.
    scripts = tmp_path / "scripts"
    shutil.copytree(REPO / "scripts" / "cloud", scripts / "cloud")
    shutil.copytree(REPO / "scripts" / "lib", scripts / "lib")
    (scripts / "beta").mkdir()
    shutil.copy(REPO / "scripts" / "beta" / "frontend-build.sh", scripts / "beta")

    class Box:
        dir, home_dir, session = fake, home, runs / ".box-test"
        root, data_root, run_dir, build_dir = tmp_path / "root", data, runs / RUN, build
        sims = scripts / "cloud" / "sims"

        def run(self, *args: str, **more: str):
            return subprocess.run(
                ["bash", str(scripts / "cloud" / "box-test.sh"), *args],
                env={**env, **more},
                capture_output=True,
                text=True,
                timeout=60,
            )

        def calls(self) -> list[str]:
            log = fake / "calls.log"
            return log.read_text().splitlines() if log.exists() else []

        def did(self, part: str) -> bool:
            return any(part in line for line in self.calls())

        def schemas(self) -> str:
            return (fake / "schemas").read_text().strip()

        def up(self) -> bool:
            return "off by" in self.run("status").stdout

        def start_slowly(self) -> subprocess.Popen:
            """A start that is held up in its base map, one of its long steps."""
            (fake / "slow_base_map").touch()
            (data / "basemap" / ".region.source").unlink()
            (data / "basemap" / "region.pmtiles").unlink()
            going = subprocess.Popen(
                ["bash", str(scripts / "cloud" / "box-test.sh"), "start"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            assert self.wait(lambda: self.did("fetch_basemap.sh:ro"))
            return going

        def wait(self, what, seconds: float = 20) -> bool:
            until = time.time() + seconds
            while time.time() < until:
                if what():
                    return True
                time.sleep(0.1)
            return False

        def lock(self, name: str):
            """Holds a lock file as another process of the box would."""
            f = open(runs / name, "a")
            fcntl.flock(f, fcntl.LOCK_EX)
            return f

    b = Box()
    b.env, b.scripts = env, scripts
    yield b
    if (b.session / "session").exists():
        b.run("stop", "--no-power-off")
    pid = re.search(r"^pid=(\d+)$", _read(b.session / "session"), re.M)
    if pid:
        with suppress(ProcessLookupError):
            os.kill(int(pid.group(1)), 9)


def _read(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def test_start_serves_the_map_and_stop_leaves_the_box_as_the_build_did(box) -> None:
    env_before = (box.build_dir / ".env").read_text()

    done = box.run("start", "--hours", "3")

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"site: https://{NAME}/" in done.stdout
    status = box.run("status").stdout.splitlines()
    assert status[0] == f"site: https://{NAME}/" and len(status) == 3
    assert re.fullmatch(rf"off by \d+:\d\d [AP]M E[SD]T, sooner if unused\. Map: {RUN}", status[1])
    assert status[2] == "missing: topo lines, place search"
    assert "Test 11 of 11" in done.stdout and "box-test: PASSED. Log: " in done.stdout
    calls = box.calls()
    assert calls[0].startswith("shutdown -P +180 "), "the hard power-off is set before anything"
    assert box.schemas() == "live old", "the new map is served, and the one it replaced is kept"
    up = [c for c in calls if " up -d" in c]
    assert not [c for c in up if re.search(r"\b(worker|rebuild)\b", c)], "no job runs"
    assert all(any(f"valhalla-{v}" in c for c in up) for v in VARIANTS)
    # The page says what it is, and only the served copy does.
    page = (box.session / "site" / "index.html").read_text()
    assert re.search(rf'<meta name="routemaker-test-map" content="{BUILD};\d{{10}}">', page)
    assert "routemaker-test-map" not in _read(box.session / "front" / COMMIT / "index.html")
    # The firewall is there before a container that could use the network answers.
    assert next(
        i for i, c in enumerate(calls) if "RM-TEST -d 169.254.169.254/32 -j REJECT" in c
    ) < (next(i for i, c in enumerate(calls) if " up -d --no-deps api" in c))
    assert box.did("-A RM-TEST-OUT -m conntrack --ctstate NEW -j DROP")
    # A second start is the same session.
    again = box.run("start")
    assert again.returncode == 0 and "a session is up already" in again.stdout

    stopped = box.run("stop")

    assert stopped.returncode == 0, stopped.stdout + stopped.stderr
    assert stopped.stdout.splitlines()[-1].endswith(f"Log: {box.session}/box-test.log")
    assert box.schemas() == "staging old"
    assert box.calls()[-1].startswith("poweroff")
    assert (
        box.did("down --remove-orphans") and not box.did("--volumes") and box.did("tailscale down")
    )
    assert not box.up()
    assert (box.build_dir / ".env").read_text() == env_before


def test_the_session_s_compose_file_publishes_one_port_and_hands_on_no_key(box) -> None:
    assert box.run("start").returncode == 0
    text = (box.session / "compose.test.yaml").read_text()
    services = yaml.load(text.replace("!override", ""), Loader=yaml.SafeLoader)["services"]

    assert {s for s, v in services.items() if "ports" in v} == {"caddy"}
    assert services["caddy"]["ports"] == ["100.64.0.1:443:443"]
    assert "ports: !override" in text, "in place of compose.yaml's, not beside them"
    assert all(v["restart"] == "no" for v in services.values())
    whole = yaml.safe_load((REPO / "compose.yaml").read_text())["services"]
    assert set(whole) - set(services) == {"migrate", "renderer", "bot"}
    api = services["api"]["environment"]
    assert api["DJANGO_ALLOWED_HOSTS"] == f"localhost,{NAME}"
    assert api["DJANGO_CSRF_TRUSTED_ORIGINS"] == f"https://{NAME}"
    # Every variable compose.yaml hands the api with no value of its own is blanked, or is here.
    harmless = {
        # the box's own database and secrets, made on the box
        *("DJANGO_SECRET_KEY", "KEY_ENCRYPTION_KEY", "PGPASSWORD"),
        # set by the session
        *("DJANGO_ALLOWED_HOSTS", "DJANGO_CSRF_TRUSTED_ORIGINS", "ROUTE_CACHE_LOCATION"),
        # words in the privacy policy, and the build's own limits
        *("PRIVACY_CONTACT", "PRIVACY_HOSTING", "PRIVACY_OPERATOR"),
        *("REBUILD_TIMEOUT_S", "REBUILD_ON_CLOUD_BOX"),
    }
    unset = {
        k for k, v in whole["api"]["environment"].items() if re.fullmatch(r"\$\{\w+(:-)?\}", str(v))
    }
    blank = {k for k, v in api.items() if v == ""}
    assert unset - harmless == blank


def test_the_caddyfile_is_the_run_s_own_with_the_certificate_s_line(box) -> None:
    assert box.run("start").returncode == 0
    ours = (box.session / "Caddyfile").read_text().splitlines()
    theirs = (REPO / "Caddyfile").read_text().splitlines()
    at = ours.index("\ttls /tls/site.crt /tls/site.key")
    assert ours[at - 1] == "{$CADDY_SITE_ADDRESS} {"
    assert ours[:at] + ours[at + 1 :] == theirs


def test_the_page_names_the_live_site_only_once_it_is_set_and_only_an_origin(box) -> None:
    for bad in (
        "http://live.example.org",
        "https://live.example.org/x",
        'https://a.b"><x',
        "https://a.b|c",
    ):
        done = box.run("live", bad)
        assert done.returncode != 0 and "usage: box-test.sh live" in done.stderr
    assert box.run("start").returncode == 0
    page = box.session / "site" / "index.html"
    assert "routemaker-live-site" not in page.read_text()
    box.run("stop", "--no-power-off")

    assert (
        "links back to https://live.example.org"
        in box.run("live", "https://live.example.org/").stdout
    )
    assert box.run("start").returncode == 0
    assert (
        '<meta name="routemaker-live-site" content="https://live.example.org">' in page.read_text()
    )
    assert "routemaker-test-map" in page.read_text()


def test_a_build_on_the_box_is_never_touched(box) -> None:
    held = box.lock(".box-rebuild.lock")
    done = box.run("start")
    held.close()
    assert done.returncode != 0 and "BUILD IN PROGRESS" in done.stderr
    (box.dir / "crontab").write_text("@reboot x # rm-box-rebuild\n")
    waits = box.run("start")
    assert waits.returncode != 0 and "BUILD IN PROGRESS" in waits.stderr
    # Not even when an earlier session left its file: its power was cut.
    (box.session / "session").write_text("pid=1\nstate=ready\n")
    assert box.run("start").returncode != 0
    assert not box.calls(), "nothing at all was run: the build's own power-off stands too"
    (box.session / "session").unlink()


@pytest.mark.parametrize(
    ("break_it", "says"),
    [
        (lambda b: (b.run_dir / "state" / "upload.done").unlink(), "not uploaded yet"),
        (lambda b: (b.dir / "served").write_text("1 20261001T000000Z\n"), "does not serve build"),
        (lambda b: (b.dir / "served").write_text(f"2 {BUILD}\n"), "does not serve build"),
        (lambda b: (b.dir / "schemas").write_text("live staging old\n"), "one of them"),
        (lambda b: (b.dir / "schemas").write_text("old\n"), "one of them"),
        (lambda b: (b.dir / "avail").write_text("9000000000\n"), "8 GB are free"),
        (lambda b: (b.data_root / ".cloud-run").unlink(), "whose map it holds"),
        (lambda b: (b.data_root / "tiles/mtb/current").unlink(), "mtb serves another build"),
        (lambda b: (b.dir / "reached").write_text("reached 1.1.1.1\n"), "firewall does not hold"),
        (lambda b: (b.dir / "signed_out").touch(), "run box-test.sh setup"),
        (lambda b: (b.dir / "front_fails").touch(), "it did not build"),
    ],
)
def test_a_start_that_cannot_go_on_says_why_and_puts_everything_back(box, break_it, says) -> None:
    break_it(box)
    before = box.schemas()

    done = box.run("start")

    assert done.returncode != 0 and says in done.stderr, done.stdout + done.stderr
    assert "... FAIL" in done.stderr and "box-test: FAILED" in done.stderr
    assert box.schemas() == before
    assert not box.up() and box.did("down --remove-orphans")
    assert not box.did("poweroff"), "the hard power-off and the idle stop end it"


def test_another_run_than_the_box_holds_is_refused(box) -> None:
    done = box.run("start", "cloud-20260101")
    assert done.returncode != 0 and f"the box holds the map of run {RUN}" in done.stderr
    assert box.run("start", "--no-serve", RUN).returncode == 0


def test_a_session_the_power_cut_off_is_taken_up_by_the_next(box) -> None:
    (box.dir / "schemas").write_text("live old\n")
    assert box.run("start", "--no-serve").returncode == 0
    assert box.schemas() == "live old" and not box.did("RENAME")


def test_with_no_site_neither_tailscale_nor_the_edge_is_started(box) -> None:
    done = box.run("start", "--no-serve")
    assert done.returncode == 0 and "site: not up" in done.stdout
    assert not box.did("tailscale up") and not box.did("tailscale cert")
    assert not [c for c in box.calls() if " up -d" in c and "caddy" in c]


def test_the_session_ends_when_nothing_is_asked_of_it(box) -> None:
    assert box.run("start", CLOUD_TEST_IDLE_S="3").returncode == 0
    for n in range(8):  # the phone's packets, counted by the firewall
        (box.dir / "packets").write_text(f"{100 + n} 9\n")
        time.sleep(0.6)
    assert not box.did("poweroff"), "kept up while the phone asks"
    assert box.wait(lambda: box.did("poweroff"))
    assert box.schemas() == "staging old"


def test_a_build_that_starts_without_asking_ends_the_session_and_keeps_the_box(box) -> None:
    assert box.run("start").returncode == 0
    held = box.lock(".box-rebuild.lock")
    assert box.wait(lambda: not box.up())
    held.close()
    assert not box.did("poweroff") and box.did("shutdown -c"), "its power-off would cut the build"
    assert box.schemas() == "staging old"


def test_yield_ends_a_session_but_not_a_simulation(box) -> None:
    assert box.run("yield", URL).returncode == 0, "no session: nothing to do"
    assert box.run("start").returncode == 0
    check = box.run("yield", "--check", URL)
    assert check.returncode == 0 and box.up(), "--check changes nothing"
    held = box.lock(".box-test.sim.lock")
    assert (
        box.run("yield", URL).returncode == 1 and box.run("yield", "--check", URL).returncode == 1
    )
    assert box.up()
    held.close()

    assert box.run("yield", URL).returncode == 0
    assert not box.up() and box.schemas() == "staging old" and not box.did("poweroff")


def test_yield_leaves_a_launcher_s_power_off_in_place(box) -> None:
    assert box.run("start").returncode == 0
    (box.dir / "scheduled").write_text(f"USEC={(int(time.time()) + 31 * 3600) * 1_000_000}\n")
    assert box.run("yield", URL).returncode == 0
    assert not box.did("shutdown -c")


def _type_a_start(box) -> tuple[subprocess.Popen, int]:
    """`start` typed at a shell in a window of its own; the window's other end."""
    ours, theirs = os.openpty()
    shell = subprocess.Popen(
        ["setsid", "--ctty", "bash", "--norc", "-i"],
        env=box.env,
        stdin=theirs,
        stdout=theirs,
        stderr=theirs,
    )
    os.close(theirs)
    os.write(ours, f"bash {box.scripts}/cloud/box-test.sh start\n".encode())
    assert box.wait(lambda: "state=starting" in _read(box.session / "session"))
    return shell, ours


def test_a_start_goes_on_when_its_window_closes(box) -> None:
    shell, window = _type_a_start(box)
    os.close(window)

    assert box.wait(lambda: "box-test: PASSED" in _read(box.session / "box-test.log"), 60)
    assert box.up()
    shell.wait(10)


def test_a_start_stopped_with_ctrl_c_puts_everything_back(box) -> None:
    (box.dir / "slow_base_map").touch()
    (box.data_root / "basemap" / ".region.source").unlink()
    shell, window = _type_a_start(box)
    assert box.wait(lambda: box.did("fetch_basemap.sh:ro"))
    os.write(window, b"\x03")

    assert box.wait(lambda: "box-test: FAILED" in _read(box.session / "box-test.log"), 30)
    assert box.schemas() == "staging old" and not box.up()
    os.close(window)
    shell.wait(10)


def test_yield_ends_a_session_that_is_still_starting_at_once(box) -> None:
    going = box.start_slowly()
    began = time.time()

    done = box.run("yield", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert time.time() - began < 30, "not when the long step has ended"
    assert going.wait(10) != 0
    assert box.schemas() == "staging old" and not box.up() and not box.did("poweroff")
    assert not (box.dir / "scheduled").exists(), "the session's power-off would cut the build"
    assert box.did("rm -f rm-box-basemap"), "docker leaves that one running"


@pytest.mark.parametrize("left_by", ["stop", "failed start", "dead keeper"])
@pytest.mark.parametrize("url", [URL, URL + "-next"])
def test_a_later_build_is_not_cut_by_the_power_off_a_session_left(box, left_by, url) -> None:
    if left_by == "failed start":
        (box.dir / "front_fails").touch()
        assert box.run("start").returncode != 0
    else:
        assert box.run("start").returncode == 0
        if left_by == "stop":
            assert box.run("stop", "--no-power-off").returncode == 0
        else:
            pid = re.search(r"^pid=(\d+)$", _read(box.session / "session"), re.M)
            os.kill(int(pid.group(1)), 9)
            assert box.wait(lambda: not box.up())
    assert (box.dir / "scheduled").exists()
    assert box.run("yield", "--check", url).returncode == 0
    assert (box.dir / "scheduled").exists(), "--check changes nothing"

    done = box.run("yield", url)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not (box.dir / "scheduled").exists()
    assert box.schemas() == "staging old" and not (box.session / "session").exists()
    downs = [c for c in box.calls() if "down --remove-orphans" in c]
    assert len(downs) == 1, "torn down once, by whoever came last"


def test_a_power_off_set_after_the_session_s_is_never_taken_back(box) -> None:
    assert box.run("start").returncode == 0
    assert box.run("stop", "--no-power-off").returncode == 0
    usec = int(_read(box.dir / "scheduled").removeprefix("USEC="))
    (box.dir / "scheduled").write_text(f"USEC={usec + 30_000_000}\n")  # a build's, near it
    assert box.run("yield", URL).returncode == 0
    assert not box.did("shutdown -c")


def test_a_box_never_powers_off_under_a_build_that_began_while_a_session_ended(box) -> None:
    assert box.run("start").returncode == 0
    # The build takes its lock while stop is taking the containers down.
    real = Path(shutil.which("docker", path=box.env["PATH"]))
    real.write_text(
        real.read_text().replace(
            LOG, LOG + '[[ "$*" != *"stop --timeout"* ]] || { touch "$FAKE_DIR/down"; sleep 2; }\n'
        )
    )
    going = subprocess.Popen(
        ["bash", str(box.scripts / "cloud" / "box-test.sh"), "stop"],
        env=box.env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert box.wait(lambda: (box.dir / "down").exists())
    held = box.lock(".box-rebuild.lock")
    assert going.wait(30) == 0
    held.close()
    assert not box.did("poweroff") and not (box.dir / "scheduled").exists()


def test_the_map_s_name_is_put_back_after_a_power_cut_and_a_failed_start(box) -> None:
    assert box.run("start").returncode == 0
    pid = re.search(r"^pid=(\d+)$", _read(box.session / "session"), re.M)
    os.kill(int(pid.group(1)), 9)  # the power is cut
    assert box.wait(lambda: not box.up())
    (box.dir / "db_down").touch()
    assert box.schemas() == "live old"
    (box.dir / "avail").write_text("9000000000\n")
    assert box.run("start").returncode != 0, "before the database is started"
    assert box.schemas() == "live old"

    done = box.run("yield", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert box.schemas() == "staging old"


def test_a_database_that_does_not_start_holds_up_only_its_own_run(box) -> None:
    assert box.run("start").returncode == 0
    (box.dir / "db_down").touch()
    (box.dir / "db_broken").touch()
    same = box.run("yield", URL)
    assert same.returncode == 1 and "database did not start" in same.stderr
    assert not (box.dir / "scheduled").exists()
    assert box.run("yield", URL + "-next").returncode == 0
    # From here the database is the next run's, whose own schema is live for a while.
    (box.dir / "db_down").unlink()
    assert box.run("yield", URL + "-next").returncode == 0 and box.schemas() == "live old"


def test_a_start_refused_before_the_database_leaves_a_build_s_schemas_alone(box) -> None:
    """A run that failed before its upload: live is the old map, and staging is not made yet."""
    (box.run_dir / "state" / "upload.done").unlink()
    (box.dir / "schemas").write_text("live\n")
    assert "not uploaded yet" in box.run("start").stderr
    assert box.schemas() == "live"


def test_without_the_build_s_folder_the_plain_actions_still_answer(box) -> None:
    shutil.rmtree(box.build_dir)
    for args in (["--help"], ["status"], ["yield", URL], ["yield", "--check", URL]):
        done = box.run(*args)
        assert done.returncode == 0, (args, done.stdout + done.stderr)
    assert box.run("status").stdout == "site: not up\n"
    done = box.run("setup")
    assert done.returncode == 0, done.stdout + done.stderr


def test_an_earlier_run_s_base_map_and_topo_lines_are_not_called_this_one_s(box) -> None:
    contours = box.data_root / "basemap" / "contours.pmtiles"
    made = box.run_dir / "extras" / "contours" / "contours.pmtiles"
    made.parent.mkdir(parents=True)
    made.write_text("lines")
    assert box.run("start").returncode == 0
    assert contours.read_text() == "lines"
    assert box.run("status").stdout.splitlines()[-1] == "missing: place search"
    assert not box.did("rm-box-basemap"), "the base map is this run's already"
    assert box.run("stop", "--no-power-off").returncode == 0

    # The next run covers more, made no topo lines, and its base map cannot be fetched.
    made.unlink()
    (box.data_root / ".cloud-run").write_text(URL + "-next\n")
    box.run_dir.rename(box.run_dir.with_name(RUN + "-next"))
    manifest = box.run_dir.with_name(RUN + "-next") / "in" / "MANIFEST.txt"
    manifest.write_text(f"commit={COMMIT}\nareas=dc-baltimore,virginia\n")
    (box.dir / "base_map_fails").touch()
    assert box.run("start").returncode == 0
    said = box.run("status").stdout.splitlines()[-1]
    assert said == "missing: base map, topo lines, place search"
    assert not contours.exists()
    assert box.run("stop", "--no-power-off").returncode == 0

    (box.dir / "base_map_fails").unlink()
    assert box.run("start").returncode == 0
    assert (box.data_root / "basemap" / "region.pmtiles").read_text() == "new\n"
    said = box.run("status").stdout.splitlines()[-1]
    assert said == "missing: topo lines, place search"


def test_box_rebuild_asks_the_test_box_first(box) -> None:
    """Its pre-flight and its real run both refuse while a simulation runs, with nothing changed."""
    box.session.mkdir()
    held = box.lock(".box-test.sim.lock")
    for extra in (["--preflight-only"], []):
        done = subprocess.run(
            ["bash", str(REBUILD), *extra, URL],
            env={
                **box.env,
                "CLOUD_BOX_ID": "i-0aaaaaaaaaaaaaaaa",
                "CLOUD_IMDS": "http://127.0.0.1:9",
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert done.returncode != 0 and "the test box is in use" in done.stderr, done.stderr
    held.close()
    assert not box.did("compose down") and not box.did("poweroff")
    assert (box.data_root / ".cloud-run").read_text() == URL + "\n"


SLEEPER = """#!/usr/bin/env bash
# SIM-NEEDS: api routers
echo "$SIM_SCHEMA|$SIM_OLD_SCHEMA|$SIM_RUN|$1|$2|${*:4}"
[ "$SIM_CPUS" -ge 1 ] && [ "$SIM_MEM_MIB" -ge 1024 ] || exit 9
echo "# so far" >"$3/SUMMARY.md"
[ "${4:-}" != long ] || sleep 60
"""


def test_a_simulation_gets_its_inputs_and_sends_its_result_checksums_last(box) -> None:
    (box.sims / "probe.sh").write_text(SLEEPER)

    done = box.run("sim", "probe", "a", "b/c", CLOUD_TEST_SIM_IDLE_S="60")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "site: not up" in done.stdout, "a session of its own, with no site"
    (sent,) = (box.dir / f"s3/bucket/rebuild-checkpoints/transfer/{RUN}/sims").iterdir()
    assert re.fullmatch(r"probe-\d{8}T\d{6}Z", sent.name)
    assert (sent / "log.txt").read_text() == (
        f"live|live_old|{RUN}|{box.build_dir}|{box.data_root}|a b/c\n"
    )
    assert "exit=0" in (sent / "MANIFEST.txt").read_text()
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=sent).returncode == 0
    copies = [c for c in box.calls() if c.startswith("aws s3 cp")]
    assert "--exclude SHA256SUMS" in copies[0] and copies[-1].split()[3].endswith("SHA256SUMS")
    assert box.run("summary").stdout == (
        f"simulation: probe ended, exit 0; sent: {RUN}/sims/{sent.name}\n# so far\n"
    )


def test_a_simulation_cut_off_says_so_in_what_it_sends(box) -> None:
    (box.sims / "probe.sh").write_text(SLEEPER)
    assert box.run("sim", "--detach", "probe", "long").returncode == 0
    assert "simulation: probe running since" in box.run("summary").stdout
    assert "Simulation probe is running" in box.run("status").stdout
    second = box.run("sim", "probe")
    assert second.returncode != 0 and "running already" in second.stderr

    assert box.run("stop", "--no-power-off").returncode == 0

    (sent,) = (box.dir / f"s3/bucket/rebuild-checkpoints/transfer/{RUN}/sims").iterdir()
    summary = (sent / "SUMMARY.md").read_text()
    assert summary.startswith("# probe: CUT OFF\n") and "stopped by hand" in summary
    assert "# so far" in summary and (sent / "SHA256SUMS").exists()
    assert not box.did("poweroff") and box.schemas() == "staging old"


def test_a_running_simulation_keeps_the_box_up_and_the_box_goes_after_it(box) -> None:
    (box.sims / "probe.sh").write_text("#!/bin/sh\nsleep 4\necho '# done' >\"$3/SUMMARY.md\"\n")
    done = box.run("sim", "probe", CLOUD_TEST_SIM_IDLE_S="2")
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.wait(lambda: box.did("poweroff"))
    calls = box.calls()
    sent = max(i for i, c in enumerate(calls) if c.startswith("aws s3 cp"))
    assert sent < next(i for i, c in enumerate(calls) if c.startswith("poweroff"))


@pytest.mark.parametrize(
    "args", [["../x"], ["none-such"], ["scorecard", "a;b"], ["scorecard", "$x"]]
)
def test_a_simulation_s_name_and_arguments_are_checked_first(box, args) -> None:
    assert box.run("sim", *args).returncode != 0
    assert not box.calls()


def test_the_scorecard_counts_what_was_planned_and_compares_with_the_old_map(box) -> None:
    (box.run_dir / "report" / "old-routes.json").write_text("{}")
    done = box.run("sim", "scorecard", "--only", "mall", CLOUD_TEST_SIM_IDLE_S="60")
    assert done.returncode == 0, done.stdout + done.stderr
    summary = box.run("summary").stdout
    assert "1 of 2 plans were answered" in summary and "the report" in summary
    ran = [c for c in box.calls() if "route_scorecard.py" in c]
    assert "--base-url http://api:8000 --host localhost" in ran[0] and "--only mall" in ran[0]
    assert "--against /out/old-routes.json" in ran[1]


def test_at_boot_the_site_comes_up_only_on_a_box_nobody_else_wants(box) -> None:
    def quiet(word: str) -> None:
        done = box.run("boot")
        assert done.returncode == 0 and word in done.stdout, done.stdout + done.stderr
        assert not box.up()

    (box.dir / "crontab").write_text("@reboot x # rm-box-rebuild\n")
    quiet("a build is to be carried on")
    (box.dir / "crontab").unlink()
    (box.dir / "ssm").touch()
    box.env["CLOUD_TEST_GRACE_S"] = "5"
    quiet("someone is sending this box commands")
    (box.dir / "ssm").unlink()
    box.env["CLOUD_TEST_GRACE_S"] = "0"
    assert not box.calls()

    done = box.run("boot")
    assert done.returncode == 0 and f"site: https://{NAME}/" in done.stdout


def test_a_spot_box_aws_started_again_powers_off_once(box) -> None:
    assert box.run("start").returncode == 0
    (box.dir / "spot_notice").touch()
    assert box.wait(lambda: (box.session / "reclaimed").exists())
    (box.dir / "spot_notice").unlink()
    assert box.run("stop", "--no-power-off").returncode == 0

    done = box.run("boot")
    assert "nobody asked for it" in done.stdout and box.did("poweroff") and not box.up()
    assert f"site: https://{NAME}/" in box.run("boot").stdout, "the next start is the owner's"


def test_setup_signs_in_and_has_the_site_start_at_boot(box) -> None:
    (box.root / "etc").mkdir(parents=True)
    (box.root / "etc" / "os-release").write_text("NAME=Ubuntu\nVERSION_CODENAME=noble\n")
    # Not installed yet: its command is not found, then apt brings it.
    real = Path(shutil.which("tailscale", path=box.env["PATH"]))
    hidden = real.with_name("tailscale.apt")
    real.rename(hidden)
    apt = real.with_name("apt-get")
    apt.write_text(f'{LOG}[ "$1" != install ] || cp {hidden} {real}\n')

    done = box.run("setup")

    assert done.returncode == 0, done.stdout + done.stderr
    assert box.did("curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg")
    assert _read(box.root / "etc/apt/sources.list.d/tailscale.list") == "deb x\n"
    assert box.did(
        "tailscale up --hostname=spare --accept-dns=false --accept-routes=false --ssh=false"
    )
    unit = _read(box.root / "etc/systemd/system/routemaker-box-test.service")
    assert "box-test.sh boot\n" in unit and "KillMode=process" in unit
    assert box.did("systemctl enable routemaker-box-test.service")
    assert done.stdout.splitlines()[-1] == (f"box-test: PASSED. Log: {box.session}/box-test.log")
    # Again: nothing is installed twice.
    n = sum(c.startswith("apt-get install") for c in box.calls())
    assert box.run("setup").returncode == 0
    assert sum(c.startswith("apt-get install") for c in box.calls()) == n == 1

    (box.dir / "no_https").touch()
    done = box.run("setup")
    assert done.returncode != 0 and "Enable HTTPS" in done.stderr
    assert "box-test: FAILED. Log: " in done.stderr
