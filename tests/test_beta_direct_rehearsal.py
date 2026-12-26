"""A rehearsal of a map with a new area going from the box, through S3, straight to the beta.

Everything that moves or checks data is real: ship-data.sh's bundle from one PostGIS container,
the AWS CLI against a local S3 (moto), import-result.sh --beta, receive-data.sh, rsync, and the
table swap in a second PostGIS container. The files are small and their number is real. Stand-ins:
docker compose (a wrapper round the two containers), the api, the routers and Photon.

Skipped where a tool is missing. To run it: `aws` (version 2), `moto_server` (pip install
'moto[s3,server]'), `rsync` and `docker` on PATH, the PostGIS image pulled, and
  python -m pytest tests/test_beta_direct_rehearsal.py
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import signal
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
IMAGE = re.search(r"image: *(\S*postgis/postgis\S*)", (REPO / "compose.yaml").read_text())
PG_IMAGE = IMAGE.group(1) if IMAGE else "none"
OLD, NEW = "20261225T141750Z", "20270105T080000Z"
HOME_AREAS = "dc-baltimore,virginia"
NEW_AREAS = "dc-baltimore,virginia,pennsylvania-south-jersey"
VARIANTS = ("standard no-trail ebike weekend offroad mtb paved paved-weekend").split()
URL = "s3://bucket/rebuild-checkpoints/transfer/cloud-20270105"
MIB = 1024 * 1024


def _missing() -> str:
    for tool in ("aws", "moto_server", "rsync", "docker", "git", "flock"):
        if shutil.which(tool) is None:
            return tool
    asked = subprocess.run(["docker", "image", "inspect", PG_IMAGE], capture_output=True)
    return "" if asked.returncode == 0 else f"the image {PG_IMAGE}"


pytestmark = pytest.mark.skipif(
    bool(_missing()), reason=f"the direct-to-beta rehearsal needs {_missing()}"
)

# --- stand-ins ---------------------------------------------------------------------------------

# `docker` on the box: only ship-data.sh's compose calls.
BOX_DOCKER = r"""#!/usr/bin/env bash
case "$*" in
  *" ps --status running --services"*) echo postgis; exit 0 ;;
  *" exec -T postgis "*)
    while [ "$1" != postgis ]; do shift; done; shift
    exec "$REAL_DOCKER" exec -i "$BOX_PG" "$@" ;;
esac
echo "unexpected docker $*" >&2; exit 1
"""

# scripts/beta/beta-compose.sh: postgis is real; the rest is logged and answers as if well.
BETA_COMPOSE = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$BETA_LOG"
case "$*" in
  "exec -T postgis "*) shift 3; exec "$REAL_DOCKER" exec -i "$BETA_PG" "$@" ;;
  "ps --status running --services") printf 'postgis\napi\nworker\nphoton\n' ;;
  "ps postgis "* | "ps api "*) echo healthy ;;
  "ps -q "*) echo id ;;
  "exec -T api ./manage.py"*) [ ! -e "$BETA_LOG.api-hook" ] || bash "$BETA_LOG.api-hook" "$*" ;;
  "exec -T photon curl "*)
    url=${*: -1}
    case "$url" in
      */status) echo ok ;;
      */reverse*) at=$(sed 's/.*lon=\([-0-9.]*\)&lat=\([-0-9.]*\).*/\1,\2/' <<<"$url")
        printf '{"features":[{"geometry":{"coordinates":[%s]},' "$at"
        printf '"properties":{"name":"%s"}}]}' "$at" ;;
      */api*) at=$(sed 's/.*q=\([^&]*\).*/\1/; s/%2C/,/' <<<"$url")
        printf '{"features":[{"geometry":{"coordinates":[%s]},' "$at"
        printf '"properties":{"name":"%s"}}]}' "$at" ;;
    esac ;;
esac
exit 0
"""

SCHEMA = """
DROP SCHEMA IF EXISTS live CASCADE; DROP SCHEMA IF EXISTS live_next CASCADE;
DROP SCHEMA IF EXISTS live_old CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public;
CREATE EXTENSION IF NOT EXISTS postgis SCHEMA public;
CREATE TABLE django_migrations (id serial PRIMARY KEY);
CREATE TABLE app_user (id serial PRIMARY KEY, name text);
CREATE TABLE stress_suggestion (id serial PRIMARY KEY, edit_id int);
CREATE TABLE review_ruling (id serial PRIMARY KEY, edit_id int, access_override_id int);
CREATE TABLE junction_suggestion (id serial PRIMARY KEY, override_id int, avoid_id int);
CREATE TABLE stress_edit (id serial PRIMARY KEY);
CREATE TABLE stress_tile_cache (id serial PRIMARY KEY);
CREATE TABLE override (id serial PRIMARY KEY, created_by_id int, created_by_user_id int,
  approved_by_id int, approved_by_user_id int, reason text);
CREATE TABLE junction_override (id serial PRIMARY KEY, created_by_id int,
  created_by_user_id int, evidence text);
CREATE TABLE avoid_junction (id serial PRIMARY KEY, created_by_id int, created_by_user_id int,
  approved_by_id int, approved_by_user_id int, evidence text);
CREATE SCHEMA live;
CREATE TABLE live.segment (id bigint PRIMARY KEY, build text, geom geometry(LineString, 4326));
"""


class Pipe:
    """A TCP relay to S3 that can be cut: `budget` bytes go to the client, then every connection
    drops until `mend` is called."""

    def __init__(self, port: int) -> None:
        self.to, self.sent, self.budget = port, 0, None
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def cut_after(self, count: int) -> None:
        self.sent, self.budget = 0, count

    def mend(self) -> None:
        self.budget = None

    def _down(self) -> bool:
        return self.budget is not None and self.sent >= self.budget

    def _accept(self) -> None:
        while True:
            client, _ = self.server.accept()
            if self._down():
                client.close()
                continue
            up = socket.create_connection(("127.0.0.1", self.to))
            threading.Thread(target=self._copy, args=(client, up, False), daemon=True).start()
            threading.Thread(target=self._copy, args=(up, client, True), daemon=True).start()

    def _copy(self, source, sink, counted: bool) -> None:
        try:
            while data := source.recv(65536):
                if counted:
                    self.sent += len(data)
                if self._down():
                    break
                sink.sendall(data)
        except OSError:
            pass
        for end in (source, sink):
            try:
                end.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def write(path: Path, data: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)


def stamp(areas: str) -> str:
    out = subprocess.run(
        ["sh", str(REPO / "scripts/fetch_basemap.sh"), "--print-stamps"],
        env={"PATH": os.environ["PATH"], "RM_COVERAGE_AREAS": areas},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return out.splitlines()[0].removeprefix(".region.source ")


def graphs(data: Path, build: str, big: int) -> None:
    for variant in VARIANTS:
        folder = data / "tiles" / variant / build
        write(folder / "tiles.tar", os.urandom(big if variant == "standard" else 200_000))
        for name in ("admin.sqlite", "tz_world.sqlite", "build-config.json"):
            write(folder / name, f"{variant} {build} {name}")
        (data / "tiles" / variant / "current").symlink_to(build)


def base_map(data: Path, areas: str, word: str) -> None:
    write(data / "basemap/region.pmtiles", f"{word} region")
    write(data / "basemap/.region.source", stamp(areas) + "\n")
    write(data / "basemap/.assets.source", "assets\n")
    for stack in ("Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic"):
        for n in range(256):
            write(data / f"basemap/fonts/{stack}/{n * 256}-{n * 256 + 255}.pbf", f"{word} {n}")
    write(data / "basemap/sprites/README.md", word)


class Rig:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.tag = uuid.uuid4().hex[:8]
        self.pg = {}
        self.moto = None
        self.logs = 0

    def start(self) -> None:
        bin_ = self.root / "bin"
        write(bin_ / "docker", BOX_DOCKER)
        (bin_ / "docker").chmod(0o755)
        for side in ("box", "beta"):
            name = f"rm-rehearsal-{side}-{self.tag}"
            subprocess.run(
                ["docker", "run", "-d", "--rm", "--network", "none", "--name", name]
                + ["--memory", "1g", "--shm-size", "128m"]
                + ["-e", "POSTGRES_PASSWORD=x", "-e", "POSTGRES_USER=routemaker"]
                + ["-e", "POSTGRES_DB=routemaker", PG_IMAGE],
                check=True,
                capture_output=True,
            )
            self.pg[side] = name
        for side in self.pg:
            for _ in range(120):
                # The image restarts the server once after its first set-up.
                log = subprocess.run(["docker", "logs", self.pg[side]], capture_output=True)
                if (log.stdout + log.stderr).count(b"ready to accept connections") >= 2:
                    break
                time.sleep(0.5)
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        self.moto = subprocess.Popen(
            ["moto_server", "-H", "127.0.0.1", "-p", str(port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.2)
        self.direct = f"http://127.0.0.1:{port}"
        self.pipe = Pipe(port)
        self.aws("s3", "mb", "s3://bucket")
        self.site()

    def stop(self) -> None:
        for name in self.pg.values():
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        if self.moto:
            self.moto.terminate()

    def env(self, through: str | None = None) -> dict[str, str]:
        return {
            "PATH": os.environ["PATH"],
            "HOME": str(self.root / "home"),
            "AWS_ENDPOINT_URL": through or self.direct,
            "AWS_ACCESS_KEY_ID": "x",
            "AWS_SECRET_ACCESS_KEY": "x",
            "AWS_DEFAULT_REGION": "us-west-2",
            "AWS_MAX_ATTEMPTS": "2",
            "REAL_DOCKER": shutil.which("docker"),
            "BOX_PG": self.pg.get("box", ""),
            "BETA_PG": self.pg.get("beta", ""),
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }

    def aws(self, *args: str) -> str:
        return subprocess.run(
            ["aws", *args], env=self.env(), check=True, capture_output=True, text=True
        ).stdout

    def sql(self, side: str, text: str) -> str:
        done = subprocess.run(
            ["docker", "exec", "-i", self.pg[side], "psql", "-U", "routemaker", "-d", "routemaker"]
            + ["-AtqX", "-v", "ON_ERROR_STOP=1"],
            input=text,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def rows(self, side: str, build: str, count: int) -> None:
        self.sql(
            side,
            f"INSERT INTO live.segment SELECT g, '{build}', ST_SetSRID(ST_MakeLine("
            f"ST_MakePoint(-77 + g * 1e-6, 39), ST_MakePoint(-77, 39.1)), 4326) "
            f"FROM generate_series(1, {count}) g; CREATE INDEX ON live.segment USING gist (geom);"
            f"INSERT INTO override (reason) VALUES ('{build}');",
        )

    def site(self) -> None:
        """One release: the scripts, the areas and the compose files, with the wrapper replaced."""
        site = self.root / "site"
        for folder in ("scripts", "src/config"):
            shutil.copytree(REPO / folder, site / folder, dirs_exist_ok=True)
        shutil.copy(REPO / "compose.yaml", site / "compose.yaml")
        write(site / "scripts/beta/beta-compose.sh", BETA_COMPOSE)
        (site / "scripts/beta/beta-compose.sh").chmod(0o755)
        write(site / ".gitignore", ".env\n__pycache__/\n")
        self.git(site, "init", "-q")
        self.git(site, "add", "-A")
        self.git(site, "commit", "-qm", "release")

    @staticmethod
    def git(where: Path, *args: str) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        return subprocess.run(
            ["git", "-C", str(where), *who, *args], check=True, capture_output=True, text=True
        ).stdout.strip()

    def build_and_send(self) -> None:
        """What box-rebuild.sh's steps beta, export and upload do, with its own options."""
        box, data = self.root / "box", self.root / "box-data"
        shutil.copytree(self.root / "site", box)
        write(box / ".env", f"DATA_ROOT={data}\nRM_COVERAGE_AREAS={NEW_AREAS}\n")
        graphs(data, NEW, 48 * MIB)
        for lon in range(74, 81):
            for lat in range(37, 43):
                write(data / f"elevation/N{lat}/N{lat}W0{lon}.hgt", os.urandom(20_000))
        base_map(data, NEW_AREAS, "new")
        # A copy of the site on the box put its topo lines here: they must not go in the bundle.
        write(data / "basemap/contours.pmtiles", "the box's own copy")
        packs = data / "tiles/offline-packs" / f"packs-{NEW}"
        squares = [f"{x}_{y}" for x in range(50) for y in range(40)]
        for square in squares:
            write(packs / f"sq-{square}.json.gz", square)
        write(packs / "squares.json", "{}")
        lines = "".join(f' "{s}": {{\n }},\n' for s in squares)
        write(
            packs.parent / "manifest.json",
            f'{{\n "v": 2,\n "dir": "packs-{NEW}",\n{lines} "end": 0\n}}\n',
        )
        self.sql("box", SCHEMA)
        self.rows("box", NEW, 60_000)
        text = (REPO / "scripts/cloud/box-rebuild.sh").read_text()
        without = re.search(r"bundle_without=\((.*)\)", text).group(1).split()
        env = self.env()
        env["PATH"] = f"{self.root / 'bin'}:{env['PATH']}"
        done = subprocess.run(
            [str(box / "scripts/beta/ship-data.sh"), "--live-dir", str(box)]
            + ["--stage", str(self.root / "stage"), "--no-transfer", *without],
            env=env,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        self.shipped = done.stderr
        stage = self.root / "stage"
        last = ("SHA256SUMS", "MANIFEST.txt")
        self.aws("s3", "cp", f"{stage}/", f"{URL}/beta/", "--recursive", "--only-show-errors")
        for name in last:
            self.aws("s3", "cp", str(stage / name), f"{URL}/beta/{name}", "--only-show-errors")
        out = self.root / "out"
        index = self.root / "index"
        write(index / "photon_data/node_1/segments", "new index")
        write(out / "contours.pmtiles", "new topo")
        subprocess.run(["tar", "-C", index, "-cf", out / "photon.tar", "."], check=True)
        photon = [str(box / "scripts/import_photon.sh")]
        ask = {**self.env(), "RM_COVERAGE_AREAS": NEW_AREAS}
        run = lambda what: subprocess.run(  # noqa: E731
            ["bash", *photon, what], env=ask, check=True, capture_output=True, text=True
        ).stdout.split()
        write(
            out / "MANIFEST.txt",
            "extras=contours.pmtiles photon.tar\n"
            f"photon_image={run('--print-image')[0]}\n"
            f"photon_boxes={' '.join(run('--print-boxes'))}\n",
        )
        sums = "".join(
            f"{hashlib.sha256((out / n).read_bytes()).hexdigest()}  {n}\n"
            for n in ("contours.pmtiles", "photon.tar", "MANIFEST.txt")
        )
        write(out / "SHA256SUMS", sums)
        self.aws("s3", "cp", f"{out}/", f"{URL}/out/", "--recursive", "--only-show-errors")
        write(self.root / "in.txt", f"run=x\nareas={NEW_AREAS}\n")
        self.aws("s3", "cp", str(self.root / "in.txt"), f"{URL}/in/MANIFEST.txt")
        both = (stage / "MANIFEST.txt").read_bytes() + (stage / "SHA256SUMS").read_bytes()
        self.code = hashlib.sha256(both).hexdigest()[:12]

    def beta(self, incoming: Path | None = None) -> Beta:
        self.logs += 1
        return Beta(self, self.root / f"beta{self.logs}", incoming)


class Beta:
    """A beta serving the map before: its checkout, DATA_ROOT, state and database."""

    def __init__(self, rig: Rig, root: Path, incoming: Path | None) -> None:
        self.rig, self.root = rig, root
        self.live, self.data, self.state = root / "src", root / "data", root / "state"
        self.incoming = incoming or root / "incoming"
        self.log, self.root_dir = root / "compose.log", root / "root-part"
        shutil.copytree(rig.root / "site", self.live)
        write(
            self.live / ".env",
            f"COMPOSE_PROJECT_NAME=t\nDATA_ROOT={self.data}\nRM_COVERAGE_AREAS={HOME_AREAS}\nTAG=1\n",
        )
        graphs(self.data, OLD, 100_000)
        write(self.data / "elevation/N38/N38W077.hgt", "old")
        write(self.data / "elevation/N25/N25W081.hgt", "a tile the bundle has not")
        base_map(self.data, HOME_AREAS, "old")
        write(self.data / "basemap/contours.pmtiles", "old topo")
        write(self.data / "photon/photon_data/node_1/segments", "old index")
        write(self.data / "tiles/transit/transit-schedule.json", "the beta's own timetable")
        (self.data / "backups").mkdir()
        self.state.mkdir()
        rig.sql("beta", SCHEMA)
        rig.rows("beta", OLD, 20_000)
        rig.sql("beta", "INSERT INTO app_user (name) VALUES ('a'), ('b')")

    def command(self, *args: str) -> list[str]:
        script = str(self.live / "scripts/cloud/import-result.sh")
        where = ["--live-dir", str(self.live), "--state", str(self.state)]
        return ["bash", script, "--beta", *where, "--incoming", str(self.incoming), *args, URL]

    def env(self, through: str | None = None, **more: str) -> dict[str, str]:
        return {
            **self.rig.env(through),
            "BETA_LOG": str(self.log),
            "CLOUD_SUDO": "",
            "CLOUD_SMOKE": "/bin/true",
            "CLOUD_WARM": "/none",
            "CLOUD_PREDRAW": "/none",
            "CLOUD_ROUTER_WAIT_S": "0",
            "CLOUD_NOW_HM": "1500",
            "CLOUD_SYNC_WAIT_S": "1",
            "CLOUD_ROOT_DIR": str(self.root_dir),
            "RM_CD_PAVED_MIN_MIB": "0",
            **more,
        }

    def run(self, *args: str, through: str | None = None, as_user=(), **more: str):
        done = subprocess.run(
            [*as_user, *self.command(*args)],
            env=self.env(through, **more),
            capture_output=True,
            text=True,
            timeout=300,
        )
        done.said = done.stdout + done.stderr
        return done

    @property
    def go(self) -> tuple[str, ...]:
        return ("--go", self.rig.code, "--accept-later-overrides")

    def tree(self) -> dict[str, str]:
        """DATA_ROOT as served: every file's sha256, and the links."""
        seen = {}
        for path in sorted(self.data.rglob("*")):
            name = str(path.relative_to(self.data))
            if path.is_symlink():
                seen[name] = os.readlink(path)
            elif path.is_file():
                seen[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        return seen

    def map_served(self) -> str:
        return self.rig.sql("beta", "SELECT DISTINCT build FROM live.segment")

    def areas(self) -> str:
        return re.search(r"^RM_COVERAGE_AREAS=(.*)$", (self.live / ".env").read_text(), re.M)[1]

    def untouched(self, before: dict[str, str]) -> bool:
        return self.tree() == before and self.map_served() == OLD and self.areas() == HOME_AREAS

    def is_new(self) -> None:
        """The new map whole, and nothing of the beta's own lost."""
        assert self.map_served() == NEW
        assert self.rig.sql("beta", "SELECT count(*) FROM live.segment") == "60000"
        assert self.rig.sql("beta", "SELECT DISTINCT build FROM live_old.segment") == OLD
        assert self.rig.sql("beta", "SELECT count(*) FROM app_user") == "2"
        for variant in VARIANTS:
            assert os.readlink(self.data / "tiles" / variant / "current") == NEW
            assert os.readlink(self.data / "tiles" / variant / "previous") == OLD
        read = lambda name: (self.data / name).read_text()  # noqa: E731
        assert read("basemap/region.pmtiles") == "new region"
        assert read("basemap/contours.pmtiles") == "new topo"
        assert read("contours.pmtiles.previous") == "old topo"
        assert read("photon/photon_data/node_1/segments") == "new index"
        assert read("tiles/transit/transit-schedule.json") == "the beta's own timetable"
        assert read("elevation/N25/N25W081.hgt") == "a tile the bundle has not"
        assert (self.data / "elevation/N41/N41W077.hgt").stat().st_size == 20_000
        assert len(list((self.data / "tiles/offline-packs").glob("packs-*/sq-*"))) == 2000
        assert self.areas() == NEW_AREAS
        assert "TAG=1" in (self.live / ".env").read_text()
        kept = (self.state / "map-areas").read_text().splitlines()
        assert kept == [f"{OLD} {HOME_AREAS}", f"{NEW} {NEW_AREAS}"]


@pytest.fixture(scope="module")
def rig(tmp_path_factory):
    # Under / rather than pytest's own 0700 folder, so another user can reach it (--no-sudo).
    root = Path(f"/tmp/rm-rehearsal-{uuid.uuid4().hex[:8]}")
    root.mkdir(mode=0o755)
    rig = Rig(root)
    try:
        rig.start()
        rig.build_and_send()
        yield rig
    finally:
        rig.stop()
        shutil.rmtree(root, ignore_errors=True)


# --- the download ------------------------------------------------------------------------------


def test_the_bundle_carries_what_a_new_area_needs_and_nothing_of_the_betas_own(rig) -> None:
    listed = rig.aws("s3", "ls", "--recursive", f"{URL}/beta/")
    for name in ("elevation/N41/N41W077.hgt", "basemap/region.pmtiles", "basemap/.region.source"):
        assert f"/beta/{name}" in listed
    assert "contours" not in listed and "transit" not in listed and "photon" not in listed
    assert len(listed.splitlines()) > 2800, "about as many files as a real map"


def test_a_download_that_drops_carries_on_and_changes_nothing_served(rig) -> None:
    beta = rig.beta()
    before = beta.tree()
    rig.pipe.cut_after(20 * MIB)

    def back_later() -> None:
        while not rig.pipe._down():
            time.sleep(0.1)
        time.sleep(4)
        rig.pipe.mend()

    threading.Thread(target=back_later, daemon=True).start()

    done = beta.run(through=f"http://127.0.0.1:{rig.pipe.port}")

    assert done.returncode == 0, done.said
    assert "the download stopped; carrying on" in done.stdout
    assert "Test 4 of 4" in done.stdout and "import-result: PASSED" in done.stdout
    assert "MB/s" in done.stdout and "verified in" in done.stdout
    assert "add --set-areas" in done.stdout, "the new area is said before the swap"
    assert beta.untouched(before)


def test_a_killed_download_keeps_its_finished_files(rig) -> None:
    beta = rig.beta()
    rig.pipe.cut_after(1 << 40)
    through = f"http://127.0.0.1:{rig.pipe.port}"
    job = subprocess.Popen(
        beta.command(),
        env=beta.env(through),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(600):
        if len(list(beta.incoming.rglob("*"))) > 1500:
            break
        time.sleep(0.05)
    os.killpg(job.pid, signal.SIGKILL)
    job.wait()
    kept = sum(1 for p in beta.incoming.rglob("*") if p.is_file())
    refused = beta.run("--swap", *beta.go)
    assert refused.returncode == 2 and "does not hold this run's bundle" in refused.said
    whole = {
        p: p.stat().st_ino
        for p in beta.incoming.rglob("*")
        if p.is_file() and p.suffix in (".gz", ".pbf", ".hgt")
    }

    done = beta.run(through=through)

    rig.pipe.mend()
    assert done.returncode == 0, done.said
    again = sum(1 for p, inode in whole.items() if not p.exists() or p.stat().st_ino != inode)
    assert kept > 1000 and again <= 20, f"{again} of {len(whole)} finished files fetched again"


def test_a_file_damaged_here_is_fetched_again_and_one_damaged_in_the_bucket_refused(rig) -> None:
    beta = rig.beta()
    assert beta.run().returncode == 0
    tile = beta.incoming / "tiles/standard" / NEW / "tiles.tar"
    was = tile.stat()
    with tile.open("r+b") as out:
        out.seek(1000)
        out.write(b"\0" * 64)
    os.utime(tile, ns=(was.st_atime_ns, was.st_mtime_ns))

    done = beta.run()

    assert done.returncode == 0, done.said
    assert "1 file(s) failed their checksum; fetching them once more" in done.stdout

    key = f"{URL}/beta/tiles/ebike/{NEW}/tiles.tar"
    write(rig.root / "bad", os.urandom(200_000))
    rig.aws("s3", "cp", str(rig.root / "bad"), key)
    try:
        done = beta.run()
        assert done.returncode == 2 and "the copy in the bucket is damaged" in done.said
        assert "FAILED" in done.stderr.splitlines()[-1]
        assert beta.run("--swap", *beta.go).returncode == 2
    finally:
        rig.aws("s3", "cp", str(rig.root / "stage/tiles/ebike" / NEW / "tiles.tar"), key)


def test_a_disk_too_small_is_refused_before_the_download_and_a_full_one_keeps_its_files(
    rig,
) -> None:
    small = rig.root / "small"
    small.mkdir()
    mounted = subprocess.run(["mount", "-t", "tmpfs", "-o", "size=70m", "tmpfs", str(small)])
    if mounted.returncode != 0:
        pytest.skip("the direct-to-beta rehearsal needs to mount a small disk")
    try:
        beta = rig.beta(incoming=small / "incoming")
        write(small / "incoming/MANIFEST.txt", "created_utc=2026-12-25T00:00:00Z\n")
        write(small / "incoming/tiles/standard/old/tiles.tar", "the earlier bundle")
        write(small / "other", os.urandom(30 * MIB))
        refused = beta.run()
        assert refused.returncode == 2
        assert "GB free and needs" in refused.said and "Nothing was downloaded" in refused.said
        assert (small / "incoming/tiles/standard/old/tiles.tar").exists()

        # Room at the check, then something else fills the disk while it downloads.
        (small / "other").unlink()
        filler = threading.Thread(target=self_fill, args=(small,))
        filler.start()
        stopped = beta.run(CLOUD_SYNC_TRIES="2")
        filler.join()
        assert stopped.returncode == 2, stopped.said
        assert "the download stopped 2 times; finished files are kept" in stopped.said
        (small / "other").unlink()
        done = beta.run()
        assert done.returncode == 0, done.said
        assert not (small / "incoming/tiles/standard/old").joinpath("tiles.tar").exists()
    finally:
        subprocess.run(["umount", str(small)], check=True)


def self_fill(small: Path) -> None:
    """Fill the disk once the download has begun."""
    while not list((small / "incoming").rglob("sq-*")):
        time.sleep(0.02)
    with (small / "other").open("wb") as out:
        try:
            while True:
                out.write(b"\0" * 65536)
                out.flush()
        except OSError:
            pass


def test_another_releases_map_is_refused_before_the_download(rig) -> None:
    beta = rig.beta()
    write(beta.live / "docs.md", "x")
    rig.git(beta.live, "add", "docs.md")
    rig.git(beta.live, "commit", "-qm", "another release")

    refused = beta.run()

    assert refused.returncode == 2
    assert "Ship that release first" in refused.stderr
    assert not (beta.incoming / "tiles").exists()


# --- the swap ----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ready(rig):
    """A beta with the bundle downloaded, for the refusals: each leaves it as it was."""
    beta = rig.beta()
    done = beta.run("--set-areas")
    assert done.returncode == 0, done.said
    return beta


def test_what_the_swap_refuses_changes_nothing(rig, ready) -> None:
    before = ready.tree()
    swap = lambda *a, **e: ready.run("--swap", *a, **e)  # noqa: E731

    assert "is not for the map" in swap("--go", "0" * 12, "--set-areas").stderr
    assert "no owner's go" in swap("--set-areas").stderr
    assert "add --set-areas" in swap(*ready.go).stderr
    assert "nightly backup" in swap(*ready.go, "--set-areas", CLOUD_NOW_HM="0610").stderr

    env = ready.live / ".env"
    text = env.read_text()
    env.write_text(text.replace(HOME_AREAS, f"{HOME_AREAS},west-virginia"))
    assert "it has no west-virginia" in swap(*ready.go, "--set-areas").stderr
    env.write_text(text)

    known = ready.live / "src/config/areas/pennsylvania-south-jersey.json"
    known.rename(known.with_suffix(".away"))
    assert "this release does not know the area" in swap(*ready.go, "--set-areas").stderr
    known.with_suffix(".away").rename(known)

    link = ready.data / "tiles/standard/current"
    link.unlink()
    link.symlink_to("20270201T000000Z")
    assert "is older than the one the beta serves" in swap(*ready.go, "--set-areas").stderr
    link.unlink()
    link.symlink_to(OLD)

    assert ready.untouched(before)


def test_a_swap_stopped_twice_is_finished_by_the_same_command(rig, ready) -> None:
    before = ready.tree()
    held = subprocess.Popen(
        ready.command("--set-areas", *ready.go, "--swap"),
        env=ready.env(),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(1200):
        if "routemaker_stage" in rig.sql("beta", "SELECT datname FROM pg_database"):
            break
        time.sleep(0.05)
    os.killpg(held.pid, signal.SIGKILL)
    held.wait()
    assert ready.untouched(before), "stopped while staging: the old map is served whole"

    # The table rename cannot get its locks (a reader holds a table): the graphs are in, not it.
    reader = subprocess.Popen(
        ["docker", "exec", "-i", rig.pg["beta"], "psql", "-U", "routemaker", "-d", "routemaker"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        text=True,
    )
    reader.stdin.write("BEGIN; SELECT count(*) FROM live.segment;\n")
    reader.stdin.flush()
    time.sleep(1)
    half = ready.run(
        "--set-areas", *ready.go, "--swap",
        RECEIVE_DATA_LOCK_TIMEOUT_MS="200", RECEIVE_DATA_SWAP_TRIES="2",
    )  # fmt: skip
    reader.communicate("COMMIT;\n")
    assert half.returncode == 2 and "db --update-data failed" in half.stderr, half.said
    assert ready.map_served() == OLD and ready.areas() == HOME_AREAS
    assert "place search: 10 of 10" in half.stdout, "one search in each box of the new areas"

    # Whatever the hour: the graphs are in, so waiting for the backup would be worse.
    done = ready.run("--set-areas", *ready.go, "--swap", CLOUD_NOW_HM="0610")

    assert done.returncode == 0, done.said
    ready.is_new()
    calls = ready.log.read_text()
    assert calls.index("restart valhalla-weekend") < calls.index("up -d api worker")
    assert calls.index("up -d api worker") < calls.index("predraw_stress_tiles")

    # Run once more by mistake: the same map again, with nothing lost.
    assert ready.run("--set-areas", *ready.go, "--swap").returncode == 0
    assert ready.map_served() == NEW and ready.areas() == NEW_AREAS


def test_an_api_that_does_not_take_the_new_areas_gets_the_old_ones_back(rig) -> None:
    beta = rig.beta()
    assert beta.run("--set-areas").returncode == 0
    wrapper = beta.live / "scripts/beta/beta-compose.sh"
    # The api is well only with the old areas.
    known = f'grep -q "^RM_COVERAGE_AREAS={HOME_AREAS}$" "{beta.live}/.env"'
    text = wrapper.read_text().replace(
        '"ps postgis "* | "ps api "*)',
        f'"ps api "*) {known} && echo healthy ;;\n  "ps postgis "*)',
    )
    wrapper.write_text(text)

    done = beta.run("--set-areas", *beta.go, "--swap", CLOUD_API_WAIT_S="1")

    assert done.returncode == 1, done.said
    assert "is served with the old areas" in done.stdout and "installed. Wait" not in done.stdout
    assert beta.map_served() == NEW and beta.areas() == HOME_AREAS


def test_the_owners_one_sudo_then_a_swap_that_needs_none(rig) -> None:
    if os.geteuid() != 0:
        pytest.skip("the direct-to-beta rehearsal needs root to try another user")
    beta = rig.beta()
    docker_group = Path("/var/run/docker.sock").stat().st_gid
    login = ["setpriv", "--reuid", "12345", "--regid", "12345", "--groups", str(docker_group)]
    home = rig.root / "home"
    home.mkdir(exist_ok=True)
    home.chmod(0o777)
    beta.incoming.mkdir()
    beta.log.touch()
    for path in (beta.incoming, beta.state, beta.live, beta.log, beta.root):
        subprocess.run(["chown", "-R" if path != beta.root else "-h", "12345", path], check=True)
    down = beta.run("--set-areas", as_user=login)
    assert down.returncode == 0, down.said
    line = next(s for s in down.stdout.splitlines() if "the owner first pastes: sudo " in s)
    assert "--root-wait" in line and "--set-areas" in line
    before = beta.tree()

    none = beta.run("--no-sudo", "--set-areas", *beta.go, "--swap", as_user=login)
    assert none.returncode == 2 and "no job is waiting" in none.stderr
    assert beta.untouched(before)

    # The owner starts it, thinks better of it, and starts it again.
    assert beta.run("--root-wait", "--set-areas").returncode == 0
    second = beta.run("--root-wait", "--set-areas")
    assert second.returncode == 2 and "waiting or running already" in second.stderr
    (beta.state / "map-files.go").write_text("stop\n")
    for _ in range(50):
        if (beta.root_dir / "rc").exists():
            break
        time.sleep(0.1)
    assert (beta.root_dir / "rc").read_text() == "99\n" and beta.untouched(before)
    (beta.state / "map-files.go").unlink()
    started = beta.run("--root-wait", "--set-areas")
    assert started.returncode == 0 and "You can close this window" in started.stdout

    done = beta.run("--no-sudo", "--set-areas", *beta.go, "--swap", as_user=login)

    assert done.returncode == 0, done.said + (beta.root_dir / "log").read_text()
    beta.is_new()
    dumps = list((beta.state / "cd/backups").glob("pre-update-*.dump"))
    assert len(dumps) == 1 and dumps[0].stat().st_uid == 12345
    assert not (beta.root_dir / "ready").exists()
