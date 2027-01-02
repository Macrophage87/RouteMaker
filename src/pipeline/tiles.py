"""The tile directories: where a build lands, how it is promoted, how it is read.

Layout, per variant, under TILES_DIR (which is /data/tiles inside both the
rebuild container and the serving containers, so one path means one file):

    <variant>/<build id>/tiles/        the tile directory valhalla_build_tiles wrote
    <variant>/<build id>/tiles.tar     the extract the service actually serves
    <variant>/<build id>/build-config.json
    <variant>/current -> <build id>    what the serving container mounts
    <variant>/previous -> <build id>   what rollback puts back

The checked-in serving configs name the `current` paths. A build cannot write
there - the serving container has it mounted read-only and, more to the point,
it is the graph being served - so the build stage derives a build config with
every `current` replaced by the dated directory, and promotion is one symlink
replaced atomically per variant. The old build is not deleted by promotion; it
is what `previous` points at, and the disk gate is what makes room for it.
"""

from __future__ import annotations

import argparse
import functools
import json
import logging
import os
import shlex
import shutil
import sqlite3
import struct
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from .variants import Variant

logger = logging.getLogger(__name__)

CURRENT = "current"
PREVIOUS = "previous"

# Config keys that name something inside the tile directory. Anything else in
# the config - the Lua script, the elevation directory - is shared between
# builds and is left as the checked-in config has it.
TILE_PATH_KEYS = (
    ("mjolnir", "tile_dir"),
    ("mjolnir", "tile_extract"),
    ("mjolnir", "admin"),
    ("mjolnir", "timezone"),
)

# The serving configs' tile cache is small because the routers read tiles.tar through an mmap,
# where a tile counts as 1 KB. A build reads loose tiles at their full size, so it keeps
# upstream's default: a smaller cache only re-reads tiles, and builds are not to change.
BUILD_MAX_CACHE_SIZE = 1_000_000_000

# The table `valhalla_build_timezones` fills, which the build validation also
# counts (`pipeline.run.ADMIN_AND_TIMEZONE_TABLES` reads it from here).
TIMEZONE_TABLE = "tz_world"

# Run against the timezone script's `.part` output before it is moved into
# place: the file must open as SQLite, carry the table, and have a row in it.
# Standalone, with nothing imported from this project, because it runs in a
# fresh interpreter whose working directory is the build directory; it is run
# with this process's own interpreter, so it needs nothing the rebuild image
# does not already have.
TIMEZONE_PART_CHECK = f"""\
import pathlib, sqlite3, sys
part = pathlib.Path(sys.argv[1]).resolve()
try:
    connection = sqlite3.connect(part.as_uri() + "?mode=ro", uri=True)
    rows = connection.execute("SELECT count(*) FROM {TIMEZONE_TABLE}").fetchone()[0]
except sqlite3.Error as error:
    sys.exit(f"valhalla_build_timezones wrote {{part}}, not a timezone database: {{error}}")
if rows <= 0:
    sys.exit(f"valhalla_build_timezones wrote {{part}} with no {TIMEZONE_TABLE} rows in it")
"""


class TilePathsNotPerVariant(ValueError):
    """A serving config names a tile path outside its own variant's directory."""


class BuildDirectoryExists(FileExistsError):
    """A build id names a directory that is already there.

    Build ids are second-resolution (`pipeline.run.new_build_id`), so two
    rebuilds starting inside one second take the same id. The second one then
    wrote its tiles into the directory the first had already promoted - the
    graph being served - and promoting it again pointed `current` and
    `previous` at the same directory, leaving nothing to roll back to.
    """


def serving_config_path(config_dir: Path, variant: Variant) -> Path:
    return Path(config_dir) / f"valhalla-{variant.value}.json"


def current_dir(tiles_dir: Path, variant: Variant) -> Path:
    return Path(tiles_dir) / variant.value / CURRENT


def build_dir(tiles_dir: Path, variant: Variant, build_id: str) -> Path:
    return Path(tiles_dir) / variant.value / build_id


def build_config(
    config_dir: Path,
    tiles_dir: Path,
    variant: Variant,
    build_id: str,
    *,
    concurrency: int | None = None,
) -> tuple[Path, dict]:
    """The config a tile build runs with: the serving config, retargeted.

    Every tile path in the serving config must sit under this variant's
    `current` directory as the container sees it (`/data/tiles/<variant>/current`);
    each is rewritten to the same relative location under the dated build
    directory as this process sees it. The serving config's own container path
    and this process's path for the same directory differ only when the tests
    run outside a container, which is why the rewrite is by suffix rather than
    by prefix.

    `concurrency`, when given, replaces `mjolnir.concurrency` - the number of
    threads valhalla_build_tiles builds with. It is a build setting and not a
    serving one (REBUILD_TILE_CONCURRENCY, docs/OPERATIONS.md "Tile build
    threads"): fewer threads is less memory and a slower build.
    """
    if concurrency is not None and concurrency < 1:
        raise ValueError(f"tile build concurrency must be at least 1, not {concurrency!r}")
    serving = json.loads(serving_config_path(config_dir, variant).read_text())
    container_current = f"/data/tiles/{variant.value}/{CURRENT}"
    destination = build_dir(tiles_dir, variant, build_id)

    config = json.loads(json.dumps(serving))
    for section, key in TILE_PATH_KEYS:
        value = config[section][key]
        if not value.startswith(container_current + "/"):
            raise TilePathsNotPerVariant(
                f"{variant.value}: {section}.{key} = {value!r} is not under {container_current}; "
                "a build writing there would overwrite another variant's graph"
            )
        config[section][key] = str(destination / value[len(container_current) + 1 :])
    config["mjolnir"]["max_cache_size"] = BUILD_MAX_CACHE_SIZE
    if concurrency is not None:
        config["mjolnir"]["concurrency"] = concurrency

    path = destination / "build-config.json"
    return path, config


def write_build_config(
    config_dir: Path,
    tiles_dir: Path,
    variant: Variant,
    build_id: str,
    *,
    concurrency: int | None = None,
) -> Path:
    """Write the build config, claiming this variant's build directory.

    The claim is what makes a build id mean one build: the directory must not
    exist yet. A rebuild that takes an id already on disk refuses here, before
    it has written a byte, rather than building into a directory that may be
    the one being served.
    """
    destination = build_dir(tiles_dir, variant, build_id)
    if destination.exists():
        raise BuildDirectoryExists(
            f"{destination} already exists; the build id {build_id!r} has been used. "
            "A second build writing there would write into the directory the first "
            "one promoted, which is the graph being served."
        )
    path, config = build_config(config_dir, tiles_dir, variant, build_id, concurrency=concurrency)
    path.parent.mkdir(parents=True, exist_ok=True)
    Path(config["mjolnir"]["tile_dir"]).mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
    return path


def tile_build_commands(
    config_path: Path,
    pbf: Path,
    *,
    admin_pbf: Path,
    admin_db: Path,
    timezone_db: Path,
    admin_source: Path | None = None,
    timezone_source: Path | None = None,
) -> list[list[str]]:
    """The binaries a variant's build runs, in order.

    valhalla_build_tiles writes the tile directory; valhalla_build_extract packs
    it into the tar the service reads (tile_extract), which is what the serving
    config names. None of these has been run in this environment.

    Four commands, not two, and the two additions are the ones nothing ran.
    `mjolnir.admin` and `mjolnir.timezone` are in TILE_PATH_KEYS, so they are
    retargeted into this dated build directory along with every other tile path
    - and only these commands ever put a file there. Valhalla (3.5.1 to 3.9.1) does not refuse a
    build without them, it warns and carries on
    (src/mjolnir/graphbuilder.cc:431-444 at 3.5.1, 479-500 at 3.6.3, for both
    databases, and src/mjolnir/graphenhancer.cc:1293-1296 at 3.5.1 again for the admin one), so the
    graph comes out with no timezone at all and every `date_time.type: 3`
    request - which PLAN:82 builds the whole request design on - evaluates its
    conditional restrictions against nothing. PLAN:13 commits to running both.

    valhalla_build_admins takes `-c <config>` and the PBFs positionally
    (src/mjolnir/valhalla_build_admins.cc:31-37) and writes the database named
    by `mjolnir.admin`, which it reads out of the config's mjolnir subtree
    (src/mjolnir/adminbuilder.cc:373, opened for write at :403). `admin_pbf` is
    the *merged, unclipped* extract - `pipeline.source`'s `merged.osm.pbf`, the
    three state files put together before the clip - which is what PLAN:13 says
    in as many words: "Admin data is built with valhalla_build_admins from the
    merged extract before clipping."

    Two separate things are being kept out. Not this variant's extract: boundary
    relations are copied into every variant extract, but a variant also drops
    ways, and a dropped way that is a member of a boundary relation is a broken
    admin polygon and a country-crossing cost charged in the wrong place. And
    not the clipped source extract either, which is what this stage was handed
    before `pipeline.source` existed and what this comment used to describe as
    agreeing with PLAN:13: the clip cuts at the coverage boundary, so the admin
    polygons built from it stop where the region does and every edge near that
    line is graded against an administrative area with a false edge in it. Which
    administrative area a point is in is a fact about the region, not about which
    trails a variant keeps or where this deployment drew its box.

    valhalla_build_timezones is a POSIX shell script, not a binary. It takes no
    arguments, writes its progress to stderr, and writes the finished SQLite
    database to *stdout* (scripts/valhalla_build_timezones:44 at 3.9.1,
    `cat "${tz_file}"`; :38 at 3.6.3)
    - so a redirect is the only way to name its output, and the command runner
    cannot be the thing that captures it, since the runner decodes as text and
    this is a SQLite file. It is also written to run in a scratch directory: it
    begins `rm -rf dist` and `rm -f ./timezones-with-oceans-1970.shapefile.zip` (the
    name from 3.6.0 on; 3.5.1's had no `-1970`) and
    unzips into the working directory (:21-22, :28), so it is given the build
    directory as its cwd rather than whatever the rebuild happens to be in. The
    redirect goes to a `.part` name that is moved into place only on success,
    because `>` truncates before the script runs and a failed run would
    otherwise leave an empty file where the build config says the database is.

    And the move waits on the `.part` being a timezone database, not only on the
    script's exit status. The 3.5.1 to 3.9.1 scripts' `error_exit` decides whether to
    exit from `pkg-config geos --modversion | grep -cvF 3.9`, and it exits only
    when that count is 0: when GEOS is 3.9, or when there is no pkg-config to
    ask. Measured in ghcr.io/valhalla/valhalla:3.5.1 with the network cut off:
    as shipped (no pkg-config) the failed download exits 1; with a pkg-config
    reporting GEOS 3.12 on PATH the same failure runs on, the shapefile import
    fails, and the script exits 0 having written a 7 MB SpatiaLite file with no
    `tz_world` table in it - which the `&& mv` promoted into place, and which
    nothing noticed until the build validation counted rows after all three
    variants' tile builds. So the exit status is not the contract, and neither
    is the size. `TIMEZONE_PART_CHECK` opens the part file read-only and
    requires a row in the table; anything else stops the command here, before
    `valhalla_build_tiles` is started against it.

    It also downloads roughly a hundred megabytes from GitHub each time, and the
    database is identical for every variant - it is a function of the
    world, not of the extract. So the first variant of a rebuild builds it and
    the others copy that file (`timezone_source`): one download per rebuild
    rather than three, and two fewer chances for the fetch to fail.

    The admin database is copied the same way, for the same reason and with one
    more of its own. Every variant's admin build ran `valhalla_build_admins` over
    `admin_pbf`, and `admin_pbf` is the *merged* extract - the same file for all
    three, by construction, since the whole point of reading the merged one is
    that admin polygons are a fact about the region and not about which ways a
    variant keeps. The three runs differed only in which `mjolnir.admin` path
    the config named, so the rebuild parsed a 1-2 GB PBF and rebuilt the same
    boundary polygons three times to write three byte-identical databases. Now
    the first variant builds it and the other two `cp` it (`admin_source`).

    The extra reason is that this one is not just slow: three parses of the
    merged extract inside the same rebuild are three chances to be killed by
    the rebuild's eight-hour budget at a stage that has already succeeded once.
    """
    if admin_source is not None:
        admins = ["cp", str(admin_source), str(admin_db)]
    else:
        admins = ["valhalla_build_admins", "-c", str(config_path), str(admin_pbf)]

    if timezone_source is not None:
        timezone = ["cp", str(timezone_source), str(timezone_db)]
    else:
        timezone = timezone_command(timezone_db)
    return [
        admins,
        timezone,
        ["valhalla_build_tiles", "-c", str(config_path), str(pbf)],
        ["valhalla_build_extract", "-c", str(config_path), "-v"],
    ]


def timezone_command(timezone_db: Path) -> list[str]:
    """`valhalla_build_timezones` into `timezone_db`, through a checked `.part`
    (tile_build_commands says why each piece is there)."""
    partial = f"{timezone_db}.part"
    return [
        "sh",
        "-c",
        f"cd {shlex.quote(str(timezone_db.parent))} && "
        f"valhalla_build_timezones > {shlex.quote(partial)} && "
        f"{shlex.quote(sys.executable)} -c {shlex.quote(TIMEZONE_PART_CHECK)} "
        f"{shlex.quote(partial)} && "
        f"mv {shlex.quote(partial)} {shlex.quote(str(timezone_db))}",
    ]


# The timezone database fetched before a rebuild starts, under the rebuild's work directory
# (REBUILD_WORK_DIR). `valhalla_build_timezones` downloads about 100 MB from GitHub, and at
# BUILD_TILES that is hours into the rebuild; a cloud box fetches it first instead
# (`python -m pipeline.tiles fetch-timezones`), so a GitHub outage fails in minute one, and the
# build copies the file like any other variant's copy (`cached_timezone_db`).
TIMEZONE_CACHE = Path("cache") / "tz_world.sqlite"


def timezone_db_problem(path: Path) -> str | None:
    """Why `path` is not a timezone database with rows in it, or None when it is."""
    try:
        connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            rows = connection.execute(f"SELECT count(*) FROM {TIMEZONE_TABLE}").fetchone()[0]
        finally:
            connection.close()
    except sqlite3.Error as error:
        return f"{path} is not a timezone database: {error}"
    return None if rows > 0 else f"{path} has no {TIMEZONE_TABLE} rows"


def cached_timezone_db(work_dir: Path) -> Path | None:
    """The fetched timezone database under `work_dir`, when there is a good one."""
    path = Path(work_dir) / TIMEZONE_CACHE
    if not path.is_file():
        return None
    problem = timezone_db_problem(path)
    if problem is not None:
        logger.warning("not using the fetched timezone database: %s", problem)
        return None
    return path


def fetch_timezone_db(
    destination: Path,
    attempts: int = 3,
    wait_s: float = 30,
    run: Callable[[list[str]], object] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Fetch the timezone database to `destination`, trying `attempts` times.

    A good one already there is kept. Raises the last attempt's
    SubprocessError when every attempt fails.
    """
    run = run or functools.partial(subprocess.run, check=True, timeout=1800)
    destination = Path(destination)
    if destination.is_file() and timezone_db_problem(destination) is None:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, attempts + 1):
        try:
            run(timezone_command(destination))
            return
        except subprocess.SubprocessError:  # a failure, or 30 minutes with no end
            if attempt == attempts:
                raise
            sleep(wait_s * attempt)


# --- Promotion ----------------------------------------------------------------


def _replace_symlink(link: Path, target: str) -> None:
    """Point `link` at `target` atomically.

    A bind mount of a path that does not exist yet makes Docker create an empty
    directory there, so on a first deploy `current` may be a real, empty
    directory rather than a symlink. That is removed; anything else in the way
    is not ours and is an error.
    """
    if link.is_dir() and not link.is_symlink():
        if any(link.iterdir()):
            raise FileExistsError(f"{link} is a non-empty directory, not a promotion symlink")
        link.rmdir()
    staging = link.with_name(link.name + ".new")
    if staging.is_symlink() or staging.exists():
        staging.unlink()
    os.symlink(target, staging)
    os.replace(staging, link)


def promoted_build_id(tiles_dir: Path, variant: Variant, link: str = CURRENT) -> str | None:
    path = Path(tiles_dir) / variant.value / link
    if not path.is_symlink():
        return None
    return os.readlink(path)


# The levels lua/routemaker_remap.lua writes nothing different for.
SAME_PRICE = ({1, 1.5, 2}, {4, 4.5})


# A map's graphs may also be packed in one store, with or without a tiles.tar each
# (scripts/pack_graphs.py). Only the beta serves a graph that has no tiles.tar.
SHARED_STORE = "shared"
# Where a packed graph's map file keeps its tiles.tar's time, in ns (valhalla/shared/serve.py's
# HEADER).
MAP_MTIME = struct.Struct("<40xQ")


def packed_graph(tiles_dir: Path, variant: str, build_id: str) -> Path | None:
    """The map file of a graph in its build's shared store, or None where it is not packed."""
    folder = Path(tiles_dir) / SHARED_STORE / build_id
    path = folder / f"{variant}.map"
    return path if path.is_file() and (folder / "store.bin").is_file() else None


def has_graph(tiles_dir: Path, variant: str, build_id: str) -> bool:
    """Whether a build's graph is there, as a tiles.tar or packed."""
    return (Path(tiles_dir) / variant / build_id / "tiles.tar").is_file() or packed_graph(
        tiles_dir, variant, build_id
    ) is not None


def no_tar_reason(tiles_dir: Path, variant: str, build_id: str) -> str:
    """Why a graph without a tiles.tar cannot be used here."""
    if packed_graph(tiles_dir, variant, build_id) is None:
        return "holds no tiles.tar"
    return (
        "is packed in the shared store and has no tiles.tar, which only the beta can serve; "
        f"make the files again first: scripts/pack_graphs.py unpack --build {build_id}"
    )


def served_graph_mtime(tiles_dir: Path, variant: str) -> float:
    """The time a router reports for the graph `current` names: its tiles.tar's, which a packed
    graph's map file keeps. Raises OSError where neither can be read."""
    current = Path(tiles_dir) / variant / CURRENT
    try:
        return os.stat(current / "tiles.tar").st_mtime
    except FileNotFoundError:
        packed = packed_graph(tiles_dir, variant, os.path.basename(os.readlink(current)))
        if packed is None:
            raise
        with open(packed, "rb") as handle:
            head = handle.read(MAP_MTIME.size)
        if len(head) < MAP_MTIME.size:
            raise OSError(f"{packed} is cut short") from None
        return MAP_MTIME.unpack(head)[0] / 1e9


def same_price(one: float, other: float) -> bool:
    """Whether the routers price a road the same at both levels."""
    return one == other or any({one, other} <= alike for alike in SAME_PRICE)


def spot_fix_of(graph: Path) -> dict:
    """What `manage.py spot_fix_routers` recorded in the graph directory it made
    (`pipeline.graph_patch`): the build it copied (`from`) and the levels it put in. {} for a
    graph as it was built, or none."""
    try:
        return json.loads((graph / "build-config.json").read_text()).get("spot_fix") or {}
    except (OSError, ValueError):
        return {}


def built_as(graph: Path) -> str:
    """The build a graph directory, or a promotion link to one, is of: for a spot fixed copy, the
    build it was copied from."""
    name = os.path.basename(os.readlink(graph)) if graph.is_symlink() else graph.name
    return spot_fix_of(graph).get("from", name)


def builds_in_use(variant_root: Path) -> set[str]:
    """The builds under one variant that must stay: what `current` and `previous` name, and the
    one a spot fixed `current` was copied from (its undo, and what the next fix copies)."""
    links = [link for name in (CURRENT, PREVIOUS) if (link := variant_root / name).is_symlink()]
    names = {os.path.basename(os.readlink(link)) for link in links}
    return names | {built_as(link) for link in links if link.name == CURRENT}


@dataclass(frozen=True)
class TileLinks:
    """What a variant's two links said at one moment. `None` means no link."""

    current: str | None
    previous: str | None


def links(tiles_dir: Path, variant: Variant) -> TileLinks:
    """Both links as they stand, for a caller that may have to put them back."""
    return TileLinks(
        current=promoted_build_id(tiles_dir, variant, CURRENT),
        previous=promoted_build_id(tiles_dir, variant, PREVIOUS),
    )


def _remove_link(link: Path) -> None:
    """Remove a promotion symlink. Anything that is not one is not ours."""
    if link.is_symlink():
        link.unlink()


def restore_links(tiles_dir: Path, variant: Variant, state: TileLinks) -> None:
    """Put both links back as `state` found them, removing what was not there.

    This is the undo of a promotion, which is not a demotion: before the second
    rebuild ever runs there is no `previous`, so `demote` had nothing to move
    back and a failed first swap left `current` pointing at a build the rest of
    the swap never completed. "There was no link" is a state this has to be
    able to restore, and removing the link is how.

    A `current` that was a real empty directory - what Docker leaves when it
    bind-mounts a path that does not exist yet - is not recreated. It carries
    no information: `promote` removes it and the serving container makes it
    again on its next start.
    """
    variant_dir = Path(tiles_dir) / variant.value
    for name, target in ((CURRENT, state.current), (PREVIOUS, state.previous)):
        if promoted_build_id(tiles_dir, variant, name) == target:
            # Already as it was, which is every link a failure never reached.
            # Rewriting it anyway was a write on the volume that had just
            # refused one, so an undo with nothing to undo reported that it
            # could not restore links nothing had moved.
            continue
        if target is None:
            _remove_link(variant_dir / name)
        else:
            _replace_symlink(variant_dir / name, target)


def promote(tiles_dir: Path, variant: Variant, build_id: str) -> str | None:
    """Make a dated build the served one. Returns the build it replaced.

    `previous` is written before `current`, so that a crash between the two
    leaves the build that is still being served also named as the rollback
    target - a duplicate, which a rollback survives. The other order would
    leave the new build served with `previous` still naming the build before
    the one it replaced, which is a rollback target one build too old.
    """
    variant_dir = Path(tiles_dir) / variant.value
    target = variant_dir / build_id
    if not (target / "tiles.tar").is_file():
        reason = no_tar_reason(tiles_dir, variant.value, build_id)
        raise FileNotFoundError(f"{target} {reason}; nothing to promote")
    before = promoted_build_id(tiles_dir, variant)
    if before is not None:
        _replace_symlink(variant_dir / PREVIOUS, before)
    _replace_symlink(variant_dir / CURRENT, build_id)
    return before


def demote(tiles_dir: Path, variant: Variant) -> str | None:
    """Put `previous` back as `current`, and leave no `previous` behind.

    The operator's rollback, per variant. After it there is no build before the
    one being served - the retired schema has gone back to being live and the
    settings row's `previous_build_id` is cleared - so leaving `previous`
    pointing at the build now current would be the one piece of state claiming
    there is still something to roll back to.

    Returns the build now served, or None when there was no previous to put
    back. `promotion.rollback` refuses before calling this rather than relying
    on that None; undoing a *failed* swap is `restore_links`, not this.
    """
    variant_dir = Path(tiles_dir) / variant.value
    previous = promoted_build_id(tiles_dir, variant, PREVIOUS)
    if previous is None:
        return None
    _replace_symlink(variant_dir / CURRENT, previous)
    _remove_link(variant_dir / PREVIOUS)
    return previous


def withdraw(tiles_dir: Path, variant: Variant) -> None:
    """Take a variant on its first build out of service: no `current`, no
    `previous`. The rollback of the rebuild that introduced it (the weekend
    graph, PUBLIC-DIALS); the build directory itself stays for retention."""
    variant_dir = Path(tiles_dir) / variant.value
    _remove_link(variant_dir / PREVIOUS)
    _remove_link(variant_dir / CURRENT)


# A name no build id can take (`retention.BUILD_ID`) and no link is called, so a
# probe left behind by a process killed between its two syscalls is never read
# as a build or a promotion link.
WRITE_PROBE = ".write-probe"


def unwritable_link_dirs(tiles_dir: Path) -> list[str]:
    """Every variant directory this process cannot write a promotion link in.

    A real write - a symlink made and removed where `demote` would make its
    own - rather than `os.access`, which answers for the permission bits and
    the mount flags as this process sees them and not for what the filesystem
    will do. Every variant, not the first: a mount that is read-only for one
    of them fails the rollback on that one, with the others already moved.
    Returns one line per directory, naming it and the error; empty when every
    link can be written.
    """
    problems: list[str] = []
    for variant in Variant:
        variant_dir = Path(tiles_dir) / variant.value
        probe = variant_dir / f"{WRITE_PROBE}-{os.getpid()}"
        try:
            os.symlink(CURRENT, probe)
        except OSError as error:
            problems.append(f"{variant_dir} ({error.strerror or error})")
            continue
        try:
            probe.unlink()
        except OSError as error:
            problems.append(f"{variant_dir}: its write probe could not be removed ({error})")
    return problems


# --- Reading a build back -------------------------------------------------------


def trace_attributes_request(edge: Sequence[Sequence[float]], attributes: Sequence[str]) -> dict:
    """A map-snapped trace along one known edge, asking for named attributes."""
    return {
        "shape": [{"lon": lon, "lat": lat} for lon, lat in edge],
        "costing": "bicycle",
        "shape_match": "map_snap",
        "filters": {"attributes": list(attributes), "action": "include"},
    }


class CommandOutput(NamedTuple):
    """One command's two streams, kept apart.

    The pipeline's command runner returns this rather than one string, because
    for valhalla_service in one-shot mode the stream a line arrived on is the
    difference between a parsed response and an exception.
    src/valhalla_service.cc:42-44: with `argc == 4` it configures logging to
    `std_err` - the comment there is "because we want the program output to go
    only to stdout we force any logging to be stderr" - and writes the response
    to stdout. Concatenating the two therefore produces the response *first*
    and the log after it, which is the opposite of what an earlier version of
    this module assumed, and `json.loads` on the whole thing raises "Extra
    data" every time.

    And stderr is never empty on a successful one-shot read.
    src/baldr/graphreader.cc:110 logs "Tile extract successfully loaded with
    tile count:" whenever `mjolnir.tile_extract` loads, which every generated
    config names, and :121-159 logs two more warnings because every generated
    config also names a `mjolnir.traffic_extract` that does not exist, so the
    tar constructor throws and the handler emits `LOG_WARN(e.what())` and
    "Traffic tile extract could not be loaded". None of that is an error and
    none of it may reach the JSON parser.
    """

    stdout: str
    stderr: str

    @property
    def log(self) -> str:
        """Both streams, for the callers that want the whole record of a run.

        A tile build's log is genuinely both: the top-level `logging.type` is
        `std_out`, so Valhalla's own lines - "Using LUA script:" among them -
        come back on stdout, while the transform's `io.stderr:write` violations
        come back on stderr.
        """
        return self.stdout + self.stderr

    def tail(self, lines: int) -> str:
        """The end of each stream, labelled, for the report of a failed command.

        The end rather than the whole of it because these streams are unbounded:
        `valhalla_build_tiles` writes progress for hours, `curl` retries a
        1-2 GB transfer three times, and this text goes into an exception
        message, a log record and a Procrastinate job row. What says why a
        command stopped is at the end of what it wrote - osmium's "Could not
        detect file format", curl's "The requested URL returned error: 404",
        gdalwarp's "not recognized as a supported file format" - so the tail is
        the part worth carrying and the rest is what would make it unread.

        Both streams, because which one carries the diagnosis is the command's
        business: osmium and curl write theirs to stderr, while a Valhalla
        binary configured with `logging.type: std_out` puts its last words on
        stdout. Each is labelled so a reader knows which is which, and an empty
        one says so rather than leaving a blank the reader has to interpret.
        """
        return "\n".join(
            f"the last {lines} lines of {name}:\n{_last_lines(stream, lines)}"
            for name, stream in (("stderr", self.stderr), ("stdout", self.stdout))
        )


def _last_lines(stream: str, lines: int) -> str:
    kept = [line for line in stream.splitlines() if line.strip()][-lines:]
    return "\n".join(kept) if kept else "(nothing)"


def valhalla_exception(stdout: str) -> dict | None:
    """The `valhalla_exception_t` body a failed one-shot read writes, if that is
    what this stdout is.

    `valhalla_service` in one-shot mode catches the exception a request raises,
    serialises it to stdout as `{"error_code": ..., "error": ..., ...}` and
    exits 1 (src/valhalla_service.cc). The exit status is all the command runner
    sees, so "map matching found no edge near the sentinel" arrived as the same
    `CommandFailed` a mirror timing out does - retryable, and the weekly rebuild
    spent five full attempts on a sentinel that had moved, each one rebuilding
    every tile first. The body is what tells the two apart, and it is on stdout
    for the same reason the response is: one-shot mode forces logging to stderr.

    None when the stream carries no such body, which is the ordinary failure -
    a binary that is not installed, a config it cannot read, a kill - and must
    stay retryable.

    The body is looked for after whatever precedes it rather than only at the
    first brace. One-shot mode forces logging to stderr, but anything that does
    not honour that - a library warning, a line from the shell - lands on
    stdout ahead of the body, and a brace in such a line (a JSON-ish log field,
    a `{}` placeholder) used to be where decoding started and stopped: the
    refusal behind it read as an ordinary, retryable failure. So every brace is
    a candidate until one decodes to an exception body; a candidate that
    decodes to some other object is stepped over whole, so a key inside an
    ordinary response is never mistaken for a refusal.
    """
    decoder = json.JSONDecoder()
    position = 0
    while (start := stdout.find("{", position)) >= 0:
        try:
            body, end = decoder.raw_decode(stdout, start)
        except json.JSONDecodeError:
            position = start + 1
            continue
        if isinstance(body, dict) and "error_code" in body:
            return body
        position = end
    return None


def trace_attributes(
    run: Callable[[Sequence[str]], CommandOutput], config_path: Path, request: dict
) -> list[dict]:
    """Ask valhalla_service, in one-shot mode, what the built tiles say.

    `valhalla_service <config> <action> <json>` answers a single request and
    exits without starting the HTTP server, which is what lets validation read
    a build before anything serves it and without a second container.

    The response is stdout and stdout alone (src/valhalla_service.cc:42-44; see
    CommandOutput), so that is the only stream parsed here. Within stdout the
    response is bounded with `raw_decode` rather than read to the end of the
    string: a trailing line from anything that did not honour the logging
    configuration would otherwise turn a good response into "Extra data".

    NOT EXECUTED AGAINST A REAL BUILD: no Valhalla binary exists in this
    environment. The one-shot invocation form and the attribute names are from
    the 3.5.1 source and documentation, re-read at 3.6.3; the first real
    rebuild is what confirms the attribute names. (A 3.6.3 `trace_attributes`
    over a Baltimore extract, with the pyvalhalla 3.6.3 binaries, answered with
    the edge attributes `core.routing` asks for: reports/valhalla-3.6/README.md.
    The same held at 3.9.1: reports/valhalla-3.9/README.md.)
    """
    output = run(["valhalla_service", str(config_path), "trace_attributes", json.dumps(request)])
    start = output.stdout.find("{")
    if start < 0:
        raise ValueError(f"valhalla_service returned no JSON on stdout: {output.stdout[:200]!r}")
    try:
        response, _end = json.JSONDecoder().raw_decode(output.stdout[start:])
    except json.JSONDecodeError as error:
        raise ValueError(
            f"valhalla_service's stdout is not a JSON response: {output.stdout[start:][:200]!r}"
        ) from error
    return response.get("edges", [])


def sample_grade(
    run: Callable[[Sequence[str]], CommandOutput],
    config_path: Path,
    steep_edge: Sequence[Sequence[float]],
) -> float:
    """The largest weighted grade along the known steep edge, in percent."""
    edges = trace_attributes(
        run,
        config_path,
        trace_attributes_request(steep_edge, ["edge.weighted_grade", "edge.max_upward_grade"]),
    )
    grades = [abs(float(e.get("weighted_grade") or 0.0)) for e in edges]
    grades += [abs(float(e.get("max_upward_grade") or 0.0)) for e in edges]
    return max(grades, default=0.0)


# What Valhalla reports for an edge with no cycle lane at all
# (baldr::CycleLane::kNone). A string, and therefore truthy, which is the whole
# reason it is named here: `if e.get("cycle_lane")` counts it as a lane, so a
# graph built with no derived tags on it answers the sentinel read with a value
# rather than with nothing.
NO_CYCLE_LANE = "none"


def sample_cycle_lane(
    run: Callable[[Sequence[str]], CommandOutput],
    config_path: Path,
    edge: Sequence[Sequence[float]],
    way_id: int | None = None,
) -> str | None:
    """What the tiles say about the cycle lane on a known street.

    The facility remap moves a plainly tagged painted lane (`cycleway=lane`,
    which upstream stores as dedicated) to upstream's shared class, so the
    sentinel street (`pipeline.run.DERIVED_SENTINEL_WAY_ID`) reads back
    "shared" only if this project's transform ran and its derived tags
    survived into the graph.

    Which edge answers is the whole of the check's worth, and until this it was
    whichever one the trace happened to return first. `edge.way_id` was
    requested and then ignored: a map-snapped trace along a two-point shape
    returns every edge it matched, so a neighbouring way's own `cycleway=track`
    - a real separated lane, tagged in OSM, that this project derived nothing
    for - answered for the sentinel and the transform could have produced
    nothing at all.

    So the edges are narrowed to the sentinel's way and the answer has to be
    unambiguous. `way_id` names that way when the deployment knows it; with no
    id the fallback is that every edge in the trace must belong to one and the
    same way, which is what a shape lying along a single block should match. A
    trace spanning several ways, an edge with no way id (the attribute was not
    asked for, or the build does not carry it) and a set of edges that disagree
    about the lane all read as "nothing to attribute to the sentinel" and come
    back as None, which VALIDATE_TILES turns into a refusal. Disagreement is not a
    tie to be broken by position: the sentinel is one block, and a transform
    that reached half of it is the failure this read exists to catch. So
    agreement is checked over all of the way's edges, `none` and absent
    included, before `none` is read as no lane.
    """
    edges = trace_attributes(
        run, config_path, trace_attributes_request(edge, ["edge.cycle_lane", "edge.way_id"])
    )
    if way_id is not None:
        edges = [e for e in edges if e.get("way_id") == way_id]
    way_ids = {e.get("way_id") for e in edges}
    if len(way_ids) != 1 or None in way_ids:
        return None
    # Agreement is taken over every edge on the way, and only then is "no lane"
    # read as nothing. Filtering `none` first let a block the transform reached
    # half of - one edge "separated", the next "none" - answer "separated". An
    # edge with no cycle_lane attribute at all says no more than `none` does,
    # so it counts as `none` here: it disagrees with a lane rather than being
    # dropped.
    lanes = {e.get("cycle_lane") or NO_CYCLE_LANE for e in edges}
    if len(lanes) != 1:
        return None
    lane = lanes.pop()
    return None if lane == NO_CYCLE_LANE else lane


# --- Bicycle closures, read back ------------------------------------------------

# How near a probe point a way's edge must lie. The point is a vertex-to-vertex
# midpoint of the way's own geometry, so its edge passes within centimetres; the
# answer is narrowed to that way's id in any case, so a neighbour inside the
# radius cannot answer for it.
CLOSURE_LOCATE_RADIUS_M = 5


@dataclass(frozen=True)
class ClosureProbe:
    """A point on a way the graph must keep closed to bicycles."""

    way_id: int
    lon: float
    lat: float
    # Why the way is closed (`rm:no_bicycle`), where the gate knows: the
    # off-road graph reopens `mtb` on purpose and is not held to those probes.
    reason: str = ""


@dataclass(frozen=True)
class ClosureReadback:
    """What one graph says about a set of closure probes.

    `open_to_bicycles` is every probed way with an edge, in either direction,
    that a bicycle may use. `found` counts the probed ways the pedestrian
    locate found an edge of at all: a way with no edge is closed to bicycles
    too (upstream's transform dropped it, as it does a `foot=no` way nothing
    else may use), but a read in which nothing was found has tested nothing.
    """

    probed: int
    found: int
    open_to_bicycles: tuple[int, ...]


def closure_locate_request(probes: Sequence[ClosureProbe]) -> dict:
    """One `/locate` for every probe, with pedestrian costing.

    Pedestrian, not bicycle: a bicycle locate finds no edge on a way closed to
    bicycles, which a missed snap also produces, so it cannot tell the closure
    from a probe in the wrong place. A pedestrian locate finds the way's edges
    whatever their bicycle access, and `edge.access.bicycle` then says what a
    bicycle may do on each (SINGLETRACK-review-r0, finding 7).
    """
    return {
        "locations": [
            {"lon": probe.lon, "lat": probe.lat, "radius": CLOSURE_LOCATE_RADIUS_M}
            for probe in probes
        ],
        "costing": "pedestrian",
        "verbose": True,
    }


def _locate_response(stdout: str) -> list:
    """The `/locate` answer on a one-shot stdout: the first JSON array in it.

    Every bracket is a candidate until one decodes to an array, as in
    `valhalla_exception`, so a stray line ahead of the answer with a brace or a
    bracket in it is stepped over rather than mistaken for it.
    """
    decoder = json.JSONDecoder()
    position = 0
    while (start := stdout.find("[", position)) >= 0:
        try:
            response, _end = decoder.raw_decode(stdout, start)
        except json.JSONDecodeError:
            position = start + 1
            continue
        if isinstance(response, list):
            return response
        position = start + 1
    raise ValueError(f"valhalla_service returned no locate answer on stdout: {stdout[:200]!r}")


def read_closures(
    run: Callable[[Sequence[str]], CommandOutput],
    config_path: Path,
    probes: Sequence[ClosureProbe],
) -> ClosureReadback:
    """Ask a built graph, in one one-shot `locate`, whether any probe is open.

    One call per graph whatever the number of probes, so the cost is one
    service start and a tile read per probe: a second or two. The caller bounds
    the number of probes and the command's time.
    """
    if not probes:
        return ClosureReadback(probed=0, found=0, open_to_bicycles=())
    request = closure_locate_request(probes)
    output = run(["valhalla_service", str(config_path), "locate", json.dumps(request)])
    return closure_readback(probes, _locate_response(output.stdout))


def closure_readback(probes: Sequence[ClosureProbe], response: list) -> ClosureReadback:
    """Read a `/locate` answer to `closure_locate_request(probes)`.

    Shared by the gate and by the post-swap probe, which asks the serving
    routers the same question over HTTP (scripts/probe_bicycle_closures.py).
    Each probe is answered by its own way's edges only, so a neighbour inside
    the radius cannot answer for it.
    """
    if len(response) != len(probes):
        raise ValueError(f"valhalla answered {len(probes)} locations with {len(response)}")
    found = 0
    open_ways: list[int] = []
    for probe, answer in zip(probes, response, strict=True):
        # From 3.7.0 a locate also lists the edges a heading, side or layer
        # filter set aside, as `filtered_edges` (valhalla/valhalla#5987). This
        # request sends none of those, so the list is empty today; read it
        # anyway, so a filter added later cannot hide a probed way's edges and
        # pass the gate on a probe it never read.
        candidates = ((answer or {}).get("edges") or []) + (
            (answer or {}).get("filtered_edges") or []
        )
        edges = [
            edge
            for edge in candidates
            if (edge.get("edge_info") or {}).get("way_id") == probe.way_id
        ]
        if not edges:
            continue
        found += 1
        if any(((edge.get("edge") or {}).get("access") or {}).get("bicycle") for edge in edges):
            open_ways.append(probe.way_id)
    return ClosureReadback(probed=len(probes), found=found, open_to_bicycles=tuple(open_ways))


# --- The disk gate ---------------------------------------------------------------


@dataclass(frozen=True)
class DiskGate:
    total: int
    used: int
    free: int
    required: int
    fraction_after: float


class DiskGateRefused(RuntimeError):
    """A second full tile set would not fit; the rebuild does not start."""


# A file beside the variant directories naming, in bytes, the tile set a cloud box deleted to
# make room (scripts/cloud/box-rebuild.sh, at restore). The next build writes a set of about
# that size, so the gate reserves it as if it were still served; without it the gate falls to
# its floor and the box runs out of disk hours later, at the tile build or the export.
DELETED_SET_FILE = "deleted-set-bytes"


def directory_bytes(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:  # pragma: no cover - a file vanishing mid-walk
                continue
    return total


def current_set_bytes(tiles_dir: Path) -> int:
    """The size of the tile set being served, across every variant."""
    total = 0
    for variant in Variant:
        build_id = promoted_build_id(tiles_dir, variant)
        if build_id is not None:
            total += directory_bytes(build_dir(tiles_dir, variant, build_id))
    return total


def deleted_set_bytes(tiles_dir: Path) -> int:
    """The size DELETED_SET_FILE records; 0 when there is none or it is not a number."""
    try:
        return max(int((Path(tiles_dir) / DELETED_SET_FILE).read_text().strip()), 0)
    except (OSError, ValueError):
        return 0


def disk_gate(
    *,
    total: int,
    used: int,
    free: int,
    set_bytes: int,
    source_bytes: int,
    minimum_free: int,
    fraction: float,
) -> DiskGate:
    """The gate's arithmetic alone, on numbers: no disk is read.

    `check_disk_gate` hands it the volume as it is; a box's pre-flight
    (`python3 -m pipeline.tiles gate ...`) hands it the volume as it will be
    once the box's own clean-up has run, so the refusal comes before the box
    has spent anything. Raises DiskGateRefused, or returns the gate.
    """
    required = max(set_bytes + (len(Variant) + 1) * source_bytes, minimum_free)
    fraction_after = (used + required) / total if total else 1.0
    gate = DiskGate(total, used, free, required, fraction_after)
    if free < required or fraction_after > fraction:
        raise DiskGateRefused(
            f"a second tile set needs {required / 1024**3:.1f} GiB; the data volume has "
            f"{free / 1024**3:.1f} GiB free and would be {fraction_after:.0%} full, "
            f"over the {fraction:.0%} gate. Grow the volume, which is an online resize."
        )
    return gate


def check_disk_gate(
    tiles_dir: Path,
    source_bytes: int,
    minimum_free: int,
    fraction: float,
    disk_usage: Callable[[str], os.statvfs_result | shutil._ntuple_diskusage] = shutil.disk_usage,
) -> DiskGate:
    """Refuse a rebuild that cannot fit a second full set on the data volume.

    A second set is the served tiles again (or the set a cloud box deleted to
    make room, DELETED_SET_FILE, when that is larger), plus the variant extracts
    the build writes from the source (the weekend twin among them), plus the
    source once more for scratch. With
    no served set yet there is nothing to measure, so the configured floor
    stands in until the first build has been sized. The gate is the plan's
    80 percent alert made hard: the build may not take the volume past it.
    """
    tiles_dir = Path(tiles_dir)
    tiles_dir.mkdir(parents=True, exist_ok=True)
    usage = disk_usage(str(tiles_dir))
    return disk_gate(
        total=usage.total,
        used=usage.used,
        free=usage.free,
        set_bytes=max(current_set_bytes(tiles_dir), deleted_set_bytes(tiles_dir)),
        source_bytes=source_bytes,
        minimum_free=minimum_free,
        fraction=fraction,
    )


def check_resume_disk_gate(
    tiles_dir: Path,
    to_build: Iterable[Variant],
    source_bytes: int,
    minimum_free: int,
    fraction: float,
    disk_usage: Callable[[str], os.statvfs_result | shutil._ntuple_diskusage] = shutil.disk_usage,
    still_to_write: int = 0,
    freed_first: int = 0,
) -> DiskGate:
    """`check_disk_gate` for a resumed attempt (pipeline.checkpoint): room for the
    graphs still to build, plus the source once for scratch, plus `still_to_write` bytes of
    variant extracts not written yet, less `freed_first`, the save point's own files, which
    are deleted before the first graph is built.

    The variant extracts and the graphs this job finished are on the volume
    already, so `used` counts them; reserving them again would refuse - and the
    refusal is terminal - the resume that needs one graph's room, on exactly the
    volume where keeping the rest mattered. Each graph still to build is sized as
    its variant's served graph; with none served yet, as its share of the floor
    (or of the set a cloud box deleted, DELETED_SET_FILE, when that is larger).
    """
    tiles_dir = Path(tiles_dir)
    tiles_dir.mkdir(parents=True, exist_ok=True)
    to_build = list(to_build)
    usage = disk_usage(str(tiles_dir))
    graphs = 0
    for variant in to_build:
        build_id = promoted_build_id(tiles_dir, variant)
        if build_id is not None:
            graphs += directory_bytes(build_dir(tiles_dir, variant, build_id))
        else:
            graphs += max(minimum_free, deleted_set_bytes(tiles_dir)) // len(Variant)
    required = max(0, graphs + source_bytes + still_to_write - freed_first)
    fraction_after = (usage.used + required) / usage.total if usage.total else 1.0
    gate = DiskGate(usage.total, usage.used, usage.free, required, fraction_after)
    if usage.free < required or fraction_after > fraction:
        names = ", ".join(variant.value for variant in to_build) or "none"
        raise DiskGateRefused(
            f"the resumed rebuild still has to build {names}, which needs "
            f"{required / 1024**3:.1f} GiB; the data volume has {usage.free / 1024**3:.1f} "
            f"GiB free and would be {fraction_after:.0%} full, over the {fraction:.0%} gate. "
            "Grow the volume, which is an online resize."
        )
    return gate


# --- The export's room ------------------------------------------------------------


def export_bytes(tiles_dir: Path, build_id: str, extras: Iterable[Path] = ()) -> int:
    """What a cloud box's export copies: every variant's build directory, plus `extras`."""
    total = sum(directory_bytes(build_dir(tiles_dir, v, build_id)) for v in Variant)
    for path in map(Path, extras):
        if path.is_dir():
            total += directory_bytes(path)
        elif path.exists():
            total += path.stat().st_size
    return total


def export_need(tiles_dir: Path, build_id: str, extras: Iterable[Path] = ()) -> int:
    """The room an export asks for: what it copies, a margin, and the database dump beside it."""
    need = export_bytes(tiles_dir, build_id, extras)
    return need + need // 20 + GIB


# --- Called from the cloud scripts (python -m pipeline.tiles ...) ---------------------
# Standard library only, as is everything this module imports, so a box runs it with the
# host's python3 and PYTHONPATH=<checkout>/src before any image is pulled.

GIB = 1024**3


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.tiles")
    commands = parser.add_subparsers(dest="command", required=True)
    gate = commands.add_parser("gate", help="the disk gate on given numbers, in bytes")
    for name in ("total", "used", "free", "set", "source", "min-free"):
        gate.add_argument(f"--{name}", type=int, required=True)
    gate.add_argument("--fraction", type=float, default=0.8)
    room = commands.add_parser("export-room", help="room under OUT for the export of BUILD")
    room.add_argument("tiles_dir", type=Path)
    room.add_argument("build_id")
    room.add_argument("out", type=Path)
    room.add_argument("extras", type=Path, nargs="*")
    asked = commands.add_parser("export-need", help="that room, in whole GB (10^9 bytes)")
    asked.add_argument("tiles_dir", type=Path)
    asked.add_argument("build_id")
    asked.add_argument("extras", type=Path, nargs="*")
    sized = commands.add_parser("set-bytes", help="the size of the set TILES_DIR serves")
    sized.add_argument("tiles_dir", type=Path)
    fetch = commands.add_parser("fetch-timezones", help="the timezone database, to DEST")
    fetch.add_argument("destination", type=Path)
    fetch.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args(argv)

    if args.command == "gate":
        try:
            verdict = disk_gate(
                total=args.total,
                used=args.used,
                free=args.free,
                set_bytes=args.set,
                source_bytes=args.source,
                minimum_free=args.min_free,
                fraction=args.fraction,
            )
        except DiskGateRefused as refused:
            print(refused)
            return 1
        print(
            f"a second tile set needs {verdict.required / GIB:.1f} GiB and leaves the volume "
            f"{verdict.fraction_after:.0%} full (gate {args.fraction:.0%})"
        )
        return 0
    if args.command == "set-bytes":
        print(current_set_bytes(args.tiles_dir))
        return 0
    if args.command == "export-need":
        print(-(-export_need(args.tiles_dir, args.build_id, args.extras) // 10**9))
        return 0
    if args.command == "export-room":
        need = export_need(args.tiles_dir, args.build_id, args.extras)
        free = shutil.disk_usage(args.out).free
        if free < need:
            print(
                f"the export needs {need / GIB:.1f} GiB and {args.out} has {free / GIB:.1f} GiB "
                "free. Grow the volume (an online resize), then run the same command again: "
                "it carries on at the export"
            )
            return 1
        print(f"the export needs {need / GIB:.1f} GiB; {free / GIB:.1f} GiB free")
        return 0
    try:
        fetch_timezone_db(args.destination, attempts=args.attempts)
    except subprocess.SubprocessError as error:
        print(f"could not fetch the timezone database ({error}); GitHub may be down, try later")
        return 1
    print(f"timezone database: {args.destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
