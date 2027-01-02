"""The beta's staging swap (receive-data.sh db --update-data) against a real PostgreSQL.

The owner, 2026-11-02: "We've got several terabytes of extra space on the server so in the future
do the staging swap". The update restores the bundle's `live` schema beside the served one while
the beta serves, then renames it in with one short transaction, as pipeline.swap does at home.

These run the script itself, with beta-compose.sh replaced by a stand-in that runs `exec -T
postgis <command>` on this machine against the test server (PGHOST and friends, as CI sets them),
in a database of their own. They are skipped where no server answers.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "beta" / "receive-data.sh"
BETA_DB = "rm_staging_swap_beta"
HOME_DB = "rm_staging_swap_home"

STUB = r"""#!/usr/bin/env bash
# beta-compose.sh's stand-in: postgis, api and worker are "running"; exec runs here.
while [ "${1:-}" = --profile ]; do shift 2; done
case "$1" in
  ps)
    case "$*" in
      *Health*) echo healthy ;;
      *) printf 'postgis\napi\nworker\n' ;;
    esac ;;
  exec)
    shift; [ "$1" = -T ] && shift
    shift  # the service
    # docker hands the command a pipe, not the file: a dump can be read forward only
    if [ "$1" = pg_restore ]; then cat | "$@"; exit "${PIPESTATUS[1]}"; fi
    # What becomes of the packed SQL on its way in: STREAM is a filter, or nothing
    if [ -n "${STREAM:-}" ] && [[ "$*" == *"gzip -dc"* ]]; then
      bash -c "$STREAM" | "$@"; exit "${PIPESTATUS[1]}"
    fi
    exec "$@" ;;
  *) echo "stub: $*" >&2 ;;
esac
"""


def psql(db: str, sql: str, check: bool = True) -> str:
    done = subprocess.run(
        ["psql", "-d", db, "-v", "ON_ERROR_STOP=1", "-AtX", "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and done.returncode != 0:
        raise AssertionError(done.stderr)
    return done.stdout.strip()


def server_answers() -> bool:
    if not (shutil.which("psql") and shutil.which("pg_restore") and shutil.which("pg_dump")):
        return False
    try:
        return psql("postgres", "select 1", check=False) == "1"
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not server_answers(), reason="no PostgreSQL server to run against")

# The public tables the update writes, as far as it needs them (the real ones are checked against
# the head schema by tests/test_beta_update_sql.py).
PUBLIC = """
create table django_migrations (id serial primary key, app text);
create table app_user (id serial primary key, name text);
create table override (id serial primary key, kind text);
create table stress_edit (id serial primary key, override_id int references override(id));
create table stress_suggestion (id serial primary key, edit_id int references stress_edit(id));
create table review_ruling (id serial primary key, edit_id int references stress_edit(id),
    access_override_id int references override(id));
create table stress_tile_cache (id serial primary key, tile text);
create table junction_override (id serial primary key, name text);
create table avoid_junction (id serial primary key, name text);
create table junction_suggestion (id serial primary key,
    override_id int references junction_override(id), avoid_id int references avoid_junction(id));
insert into app_user (name) values ('beta rider'), ('beta admin');
insert into override (kind) values ('beta''s own');
insert into stress_tile_cache (tile) values ('stale');
"""


def live_schema_sql(names: list[str]) -> str:
    rows = ", ".join(f"('{n}')" for n in names)
    return (
        "create schema live;"
        "create table live.segment (id serial primary key, name text);"
        "create index segment_name on live.segment (name);"
        f"insert into live.segment (name) values {rows};"
        # a second table, read beside segment (the swap must hold both)
        "create table live.node (id int);"
        f"insert into live.node values ({len(names)});"
    )


@pytest.fixture
def beta(tmp_path: Path):
    for db in (BETA_DB, HOME_DB, f"{BETA_DB}_stage"):
        psql("postgres", f"drop database if exists {db}")
    psql("postgres", f"create database {BETA_DB}")
    psql("postgres", f"create database {HOME_DB}")
    psql(BETA_DB, PUBLIC + live_schema_sql(["old road"]))
    psql(HOME_DB, live_schema_sql(["new road", "newer road", "newest road"]))

    bundle = tmp_path / "incoming"
    (bundle / "db" / "blanked").mkdir(parents=True)
    dump = bundle / "db" / "routemaker.dump"
    subprocess.run(["pg_dump", "-d", HOME_DB, "--format=custom", "-f", str(dump)], check=True)
    (bundle / "db" / "row-counts.tsv").write_text("live.segment\t3\npublic.override\t2\n")
    (bundle / "db" / "blanked" / "override.copy").write_text("id\tkind\n7\thome\n8\thome too\n")
    sums = ""
    for f in sorted(p for p in (bundle / "db").rglob("*") if p.is_file()):
        sums += f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(bundle)}\n"
    (bundle / "SHA256SUMS").write_text(sums)
    (bundle / "MANIFEST.txt").write_text(
        "bundle_format=1\nparts=db\ngit_sha=elsewhere\nlive_schema=live\nfiles=3\nbytes=1\n"
    )

    checkout = tmp_path / "checkout"
    (checkout / "scripts" / "beta").mkdir(parents=True)
    stub = checkout / "scripts" / "beta" / "beta-compose.sh"
    stub.write_text(STUB)
    stub.chmod(0o755)
    data = tmp_path / "data"
    (data / "backups").mkdir(parents=True)
    env = checkout / ".env"
    user = os.environ.get("PGUSER") or psql("postgres", "select current_user")
    env.write_text(f"DATA_ROOT={data}\nPGDATABASE={BETA_DB}\nPGUSER={user}\n")

    def run(*args: str, **more: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SCRIPT), "--bundle", str(bundle), "--env-file", str(env),
             "--allow-sha-mismatch", "db", "--update-data", *args],
            capture_output=True, text=True, check=False, timeout=300,
            env={**os.environ, "RECEIVE_DATA_REPO": str(checkout), **more},
        )  # fmt: skip

    yield run
    for db in (BETA_DB, HOME_DB, f"{BETA_DB}_stage"):
        psql("postgres", f"drop database if exists {db} with (force)", check=False)


def segments(schema: str) -> list[str]:
    return psql(BETA_DB, f"select name from {schema}.segment order by id").splitlines()


def schemas() -> set[str]:
    return set(psql(BETA_DB, "select nspname from pg_namespace where nspname like 'live%'").split())


def test_the_update_stages_beside_the_served_tables_and_renames_them_in(beta) -> None:
    done = beta()

    assert done.returncode == 0, done.stderr
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert segments("live_old") == ["old road"]  # the replaced tables, kept until the next update
    assert schemas() == {"live", "live_old"}
    # its indexes came with it, and the scratch database is gone
    assert psql(BETA_DB, "select count(*) from pg_indexes where schemaname = 'live'") == "2"
    scratch = f"select count(*) from pg_database where datname = '{BETA_DB}_stage'"
    assert psql("postgres", scratch) == "0"
    # the public tables from home replaced, the beta's own left alone
    kinds = psql(BETA_DB, "select string_agg(kind, ',' order by id) from override")
    assert kinds == "home,home too"
    assert psql(BETA_DB, "select count(*) from stress_tile_cache") == "0"
    assert psql(BETA_DB, "select count(*) from app_user") == "2"
    assert "beta accounts untouched: 2" in done.stderr
    assert "the swap is committed" in done.stderr
    # never asked the app to stop
    assert "stop api worker" not in done.stderr


def test_stage_only_renames_nothing_and_the_update_reuses_it(beta) -> None:
    done = beta("--stage-only")

    assert done.returncode == 0, done.stderr
    assert segments("live") == ["old road"]
    assert segments("live_next") == ["new road", "newer road", "newest road"]
    assert psql(BETA_DB, "select count(*) from override") == "1"

    done = beta()

    assert done.returncode == 0, done.stderr
    assert "reusing live_next" in done.stderr
    assert segments("live") == ["new road", "newer road", "newest road"]
    # the bundle mark does not follow it into live, so a later bundle never mistakes live for staged
    assert psql(BETA_DB, "select coalesce(obj_description('live'::regnamespace), '')") == ""


HOLDER = "rm-staging-swap-reader"


def until(sql: str, ready, what: str, limit_s: float = 60.0) -> str:
    """Poll `sql` on the beta database until `ready(its answer)`; the answer."""
    ends = time.monotonic() + limit_s
    while True:
        got = psql(BETA_DB, sql)
        if ready(got):
            return got
        assert time.monotonic() < ends, what
        time.sleep(0.02)


class Reader:
    """An open transaction that has read `table` and keeps its lock until `release`. Made once
    the server shows the lock held, however long psql took to get there; released by the test,
    never by a clock, so a slow machine cannot end it before the rename has met it."""

    def __init__(self, table: str) -> None:
        sql = f"begin; select count(*) from {table}; select pg_sleep(600); commit;"
        self.proc = subprocess.Popen(
            ["psql", "-d", BETA_DB, "-Atq", "-c", sql],
            env={**os.environ, "PGAPPNAME": HOLDER},
            stderr=subprocess.DEVNULL,
        )
        holding = (
            "select count(*) from pg_locks l join pg_stat_activity a using (pid)"
            f" where a.application_name = '{HOLDER}' and l.relation = '{table}'::regclass"
            " and l.mode = 'AccessShareLock' and l.granted"
        )

        def held(count: str) -> bool:
            assert self.proc.poll() is None, f"the reader of {table} ended before it held it"
            return count == "1"

        until(holding, held, f"the reader never held {table}")

    def release(self) -> None:
        mine = f"from pg_stat_activity where application_name = '{HOLDER}'"
        psql(BETA_DB, f"select pg_cancel_backend(pid) {mine}")
        self.proc.wait(timeout=30)


def waiting_for(table: str, other_than: str = "") -> str:
    """The server process of a lock request on `table` still waiting (another than `other_than`):
    an attempt of the rename, met by the reader."""
    waiting = (
        "select coalesce(string_agg(pid::text, ' '), '') from pg_locks"
        f" where relation = '{table}'::regclass and not granted"
    )
    pids = until(
        waiting,
        lambda got: any(pid != other_than for pid in got.split()),
        f"no attempt of the rename waited for {table}",
    )
    return next(pid for pid in pids.split() if pid != other_than)


@pytest.mark.parametrize("table", ["live.segment", "live.node"])
def test_a_reader_holding_a_served_table_delays_the_rename_but_does_not_fail_it(
    beta, table: str
) -> None:
    assert beta("--stage-only").returncode == 0
    # A long reader holds a lock the rename's ACCESS EXCLUSIVE waits for; lock_timeout makes
    # that an attempt, tried again. Every live table is locked, not segment alone: a join that
    # opened node first would otherwise read the old node beside the new segment.
    reader = Reader(table)
    ran: dict = {}
    swap = threading.Thread(target=lambda: ran.update(done=beta()))
    swap.start()
    try:
        # The reader goes once a second attempt is waiting for it: the first has given up.
        waiting_for(table, other_than=waiting_for(table))
    finally:
        reader.release()
        swap.join(120)
    done = ran["done"]

    assert done.returncode == 0, done.stderr
    assert "trying again" in done.stderr
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert psql(BETA_DB, "select id from live.node") == "3"


def test_when_every_attempt_waits_too_long_nothing_changes(beta) -> None:
    assert beta("--stage-only").returncode == 0
    reader = Reader("live.segment")
    try:
        done = beta(RECEIVE_DATA_SWAP_TRIES="2", RECEIVE_DATA_LOCK_TIMEOUT_MS="500")
    finally:
        reader.release()

    assert done.returncode == 2 and "still serves the old live" in done.stderr
    assert segments("live") == ["old road"]
    assert segments("live_next") == ["new road", "newer road", "newest road"]
    assert psql(BETA_DB, "select count(*) from override") == "1"
    # and the next try reuses what was staged
    done = beta()
    assert done.returncode == 0 and "reusing live_next" in done.stderr, done.stderr


def test_a_second_update_retires_the_first(beta) -> None:
    assert beta().returncode == 0
    # the next bundle (the same rows here; a different dump, so it stages afresh)
    psql(BETA_DB, "comment on schema live_old is 'a mark that must not matter'")
    psql(BETA_DB, "create schema live_next; comment on schema live_next is 'bundle 0000'")

    done = beta()

    assert done.returncode == 0, done.stderr
    assert "reusing" not in done.stderr
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert segments("live_old") == ["new road", "newer road", "newest road"]  # the first update's
    assert schemas() == {"live", "live_old"}


def test_two_updates_at_once_are_refused(beta, tmp_path: Path) -> None:
    # another run holding the lock, DATA_ROOT itself (flock(1) takes the kind of lock the
    # script does); nothing in /tmp another user could make or hold
    held = subprocess.Popen(["flock", "--shared", str(tmp_path / "data"), "sleep", "3"])
    time.sleep(0.5)
    done = beta("--stage-only")
    held.wait()

    assert done.returncode == 2 and "another receive-data.sh" in done.stderr
    assert schemas() == {"live"}


def test_a_road_panel_edit_during_the_swap_is_not_deadlocked(beta) -> None:
    """A road panel edit writes live.segment, then the stress tile cache (core.stress_edits
    and core.tile_cache). The swap takes its locks in that order, so the two queue rather
    than deadlock: both finish, the edit first."""
    assert beta("--stage-only").returncode == 0
    sql = (
        "begin; update live.segment set name = name; select pg_sleep(2);"
        " insert into stress_tile_cache (tile) values ('edit'); commit;"
    )
    edit = subprocess.Popen(
        ["psql", "-d", BETA_DB, "-Atq", "-v", "ON_ERROR_STOP=1", "-c", sql],
        stderr=subprocess.PIPE, text=True,
    )  # fmt: skip
    time.sleep(0.5)
    done = beta()
    _, edit_err = edit.communicate(timeout=60)

    assert edit.returncode == 0 and "deadlock" not in edit_err, edit_err
    assert done.returncode == 0 and "deadlock" not in done.stderr, done.stderr
    assert segments("live") == ["new road", "newer road", "newest road"]


def test_a_short_staged_table_is_refused_before_anything_is_renamed(beta, tmp_path: Path) -> None:
    counts = tmp_path / "incoming" / "db" / "row-counts.tsv"
    counts.write_text("live.segment\t4\npublic.override\t2\n")
    sums = tmp_path / "incoming" / "SHA256SUMS"
    digest = hashlib.sha256(counts.read_bytes()).hexdigest()
    sums.write_text(
        "\n".join(
            f"{digest}  db/row-counts.tsv" if line.endswith("row-counts.tsv") else line
            for line in sums.read_text().splitlines()
        )
        + "\n"
    )

    done = beta()

    assert done.returncode == 2 and "MISMATCH live_next.segment" in done.stderr
    assert segments("live") == ["old road"]
    assert psql(BETA_DB, "select count(*) from override") == "1"


# The release review of v0.18.0 (S6): the ways the update fails, each leaving the beta serving
# what it served.


def resum(tmp_path: Path) -> None:
    """The bundle's SHA256SUMS written again after a test changed a file in it."""
    bundle = tmp_path / "incoming"
    sums = ""
    for f in sorted(p for p in (bundle / "db").rglob("*") if p.is_file()):
        sums += f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(bundle)}\n"
    (bundle / "SHA256SUMS").write_text(sums)


def no_scratch() -> bool:
    scratch = f"select count(*) from pg_database where datname = '{BETA_DB}_stage'"
    return psql("postgres", scratch) == "0"


def test_a_step_failing_inside_the_swap_rolls_the_rename_back_and_is_not_tried_again(
    beta, tmp_path: Path
) -> None:
    """'Rolls back cleanly if a step fails': a bad override row fails the one transaction
    after the rename; only lock contention is tried again."""
    assert beta("--stage-only").returncode == 0
    (tmp_path / "incoming" / "db" / "blanked" / "override.copy").write_text(
        "id\tkind\nnot-a-number\thome\n"
    )
    resum(tmp_path)

    done = beta()

    assert done.returncode != 0
    assert "the swap failed and was rolled back" in done.stderr
    assert "trying again" not in done.stderr
    assert "the swap is committed" not in done.stderr
    assert segments("live") == ["old road"]
    assert segments("live_next") == ["new road", "newer road", "newest road"]
    assert schemas() == {"live", "live_next"}
    assert psql(BETA_DB, "select string_agg(kind, ',') from override") == "beta's own"
    assert psql(BETA_DB, "select count(*) from stress_tile_cache") == "1"


ROWS = 30_000


@pytest.fixture
def many(beta, tmp_path: Path):
    """The update with enough override rows that a stream cut half way has whole ones before it."""
    copy = tmp_path / "incoming" / "db" / "blanked" / "override.copy"
    rows = "".join(
        f"{n}\t{hashlib.sha256(str(n).encode()).hexdigest()}\n" for n in range(1, ROWS + 1)
    )
    copy.write_text("id\tkind\n" + rows)
    resum(tmp_path)
    assert beta("--stage-only").returncode == 0
    return beta


def packed(tmp_path: Path) -> Path:
    return tmp_path / "incoming" / ".swap.sql.gz"


def nothing_swapped() -> bool:
    kinds = psql(BETA_DB, "select string_agg(kind, ',') from override")
    return kinds == "beta's own" and segments("live") == ["old road"] and "live_next" in schemas()


@pytest.mark.parametrize(
    "stream",
    [
        "head -c 600000",  # cut inside the rows
        "head -c -1",  # all the SQL, and its checksum not whole
        "head -c -8; printf 12345678",  # a checksum that does not match
        "true",  # nothing came
        "head -c 600000; sleep 1; kill -9 $PPID",  # the connection died
    ],
)
def test_a_broken_stream_never_commits_part_of_the_swap(many, tmp_path: Path, stream) -> None:
    done = many(STREAM=stream)

    assert done.returncode != 0
    assert "the swap is committed" not in done.stderr
    assert "trying again" not in done.stderr
    assert nothing_swapped()
    assert not packed(tmp_path).exists() or "kill" in stream

    done = many()  # and the next try, with a whole stream, is the whole swap
    assert done.returncode == 0, done.stderr
    assert psql(BETA_DB, "select count(*) from override") == str(ROWS)
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert not packed(tmp_path).exists()


def test_a_try_after_a_lock_timeout_loads_the_ratings_whole(many, tmp_path: Path) -> None:
    reader = Reader("live.segment")
    tries = tmp_path / "tries"
    log = f"echo x >>{tries}; cat"
    box: list[subprocess.CompletedProcess] = []
    update = threading.Thread(
        target=lambda: box.append(many(STREAM=log, RECEIVE_DATA_LOCK_TIMEOUT_MS="300"))
    )
    update.start()
    try:
        deadline = time.monotonic() + 60
        while not (tries.exists() and len(tries.read_text().split()) >= 2):
            assert time.monotonic() < deadline, "no second try"
            time.sleep(0.05)
    finally:
        reader.release()
    update.join()

    assert box[0].returncode == 0, box[0].stderr
    assert "trying again" in box[0].stderr and "broke off" not in box[0].stderr
    assert psql(BETA_DB, "select count(*) from override") == str(ROWS)


def test_the_ratings_are_never_written_plain_or_to_a_temporary_folder(many, tmp_path: Path) -> None:
    """Sizes as the swap runs: the temporary folder, and what is beside the bundle."""
    temp = tmp_path / "temporary"
    temp.mkdir()
    sizes = tmp_path / "sizes"
    look = f"du -sb --apparent-size {temp} {packed(tmp_path)} | cut -f1 >{sizes}; cat"
    plain = (tmp_path / "incoming" / "db" / "blanked" / "override.copy").stat().st_size
    done = many(STREAM=look, TMPDIR=str(temp))
    assert done.returncode == 0, done.stderr
    in_temp, beside = (int(n) for n in sizes.read_text().split())
    assert in_temp < 20_000 < beside < plain


def test_an_update_killed_during_the_swap_is_run_again(many, tmp_path: Path) -> None:
    started = tmp_path / "started"
    kill = f"pkill -9 -f 'receive-data[.]sh --bundle {tmp_path / 'incoming'}'"
    done = many(STREAM=f"head -c 600000; touch {started}; {kill}")
    assert started.exists() and done.returncode != 0
    assert nothing_swapped()

    done = many()
    assert done.returncode == 0, done.stderr
    assert psql(BETA_DB, "select count(*) from override") == str(ROWS)
    assert not packed(tmp_path).exists()


@pytest.mark.parametrize("stream", ["", "head -c 600000"])
def test_a_first_restore_loads_the_ratings_whole_or_not_at_all(many, tmp_path, stream) -> None:
    psql("postgres", f"drop database {BETA_DB} with (force)")
    psql("postgres", f"create database {BETA_DB}")
    psql(HOME_DB, PUBLIC)
    psql(HOME_DB, "truncate override, app_user cascade")
    dump = tmp_path / "incoming" / "db" / "routemaker.dump"
    subprocess.run(["pg_dump", "-d", HOME_DB, "--format=custom", "-f", str(dump)], check=True)
    resum(tmp_path)

    done = first_restore(tmp_path, STREAM=stream)

    assert (done.returncode == 0) is (stream == ""), done.stderr
    assert ("restore again with: db --replace-db" in done.stderr) is (stream != "")
    assert psql(BETA_DB, "select count(*) from override") == ("0" if stream else str(ROWS))
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert not packed(tmp_path).exists()


def first_restore(tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), "--bundle", str(tmp_path / "incoming"),
         "--env-file", str(tmp_path / "checkout" / ".env"), "--allow-sha-mismatch", "db"],
        capture_output=True, text=True, check=False, timeout=300,
        env={**os.environ, "RECEIVE_DATA_REPO": str(tmp_path / "checkout"), **env},
    )  # fmt: skip


def test_no_room_for_the_new_ratings_is_said_before_the_graphs_move(many, tmp_path: Path) -> None:
    """Asked at the staging step too, which reuses what it staged: the graphs follow it. Room for
    the text alone is not enough: indexes, WAL and the safety dump come too."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    text = (tmp_path / "incoming" / "db" / "blanked" / "override.copy").stat().st_size
    (bin_dir / "df").write_text(f"#!/usr/bin/env bash\necho Avail\necho {text * 3 // 2}\n")
    (bin_dir / "df").chmod(0o755)
    for step in (["--stage-only"], []):
        done = many(*step, PATH=f"{bin_dir}:{os.environ['PATH']}")
        assert done.returncode == 2 and "not enough room" in done.stderr, done.stderr
        assert nothing_swapped()


def test_a_dump_cut_short_is_refused_and_nothing_is_staged(beta, tmp_path: Path) -> None:
    dump = tmp_path / "incoming" / "db" / "routemaker.dump"
    data = dump.read_bytes()
    dump.write_bytes(data[: len(data) - 200])
    resum(tmp_path)

    done = beta()

    assert done.returncode != 0
    assert segments("live") == ["old road"]
    assert schemas() == {"live"}
    assert no_scratch()
    assert psql(BETA_DB, "select count(*) from override") == "1"


def test_a_restore_that_fails_partway_leaves_no_scratch_database(beta, tmp_path: Path) -> None:
    """A dump whose table of contents reads but whose restore fails (a column of a type the
    dump's live entries do not carry): the scratch database is dropped on the way out."""
    psql(HOME_DB, "create type public.mood as enum ('calm')")
    psql(HOME_DB, "alter table live.node add m public.mood")
    dump = tmp_path / "incoming" / "db" / "routemaker.dump"
    subprocess.run(["pg_dump", "-d", HOME_DB, "--format=custom", "-f", str(dump)], check=True)
    resum(tmp_path)

    done = beta()

    assert done.returncode != 0
    assert "staging failed (above) and was discarded" in done.stderr
    assert no_scratch()
    assert segments("live") == ["old road"]
    assert schemas() == {"live"}
    assert psql(BETA_DB, "select count(*) from override") == "1"


def test_not_enough_room_to_stage_is_refused_and_changes_nothing(beta, tmp_path: Path) -> None:
    # df's stand-in: the data disk is full.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    df = bin_dir / "df"
    df.write_text("#!/usr/bin/env bash\necho Avail\necho 0\n")
    df.chmod(0o755)

    done = beta(PATH=f"{bin_dir}:{os.environ['PATH']}")

    assert done.returncode == 2 and "not enough room" in done.stderr, done.stderr
    assert segments("live") == ["old road"]
    assert schemas() == {"live"}
    assert no_scratch()
    assert psql(BETA_DB, "select count(*) from override") == "1"


def test_the_room_asked_for_is_the_new_maps_not_the_served_ones(beta, tmp_path: Path) -> None:
    """The bundle says how large its tables are (ship-data.sh); the served map may be smaller."""
    manifest = tmp_path / "incoming" / "MANIFEST.txt"
    manifest.write_text(manifest.read_text() + f"live_bytes={10**15}\n")

    done = beta()

    assert done.returncode == 2, done.stderr
    assert f"need about {3 * 10**15 // 2**20} MiB" in done.stderr
    assert segments("live") == ["old road"]
    assert schemas() == {"live"}


def test_the_bundle_says_how_large_its_maps_tables_are(beta) -> None:
    ship = (REPO / "scripts" / "beta" / "ship-data.sh").read_text()
    sql = re.search(r'live_bytes=\$\(dc exec .* -c "(.+)"\)', ship).group(1)
    assert 'echo "live_bytes=$live_bytes"' in ship
    said = psql(HOME_DB, sql.replace("$live_schema", "live"))
    sizes = "pg_total_relation_size('live.segment') + pg_total_relation_size('live.node')"
    assert int(said) == int(psql(HOME_DB, f"select {sizes}")) > 0


# The rated junctions (--junction-ratings; 2026-12-23): off unless asked for, switched in with the
# map in its one transaction, the replaced ones kept to go back to. As Django makes the tables
# (the real ones: tests/test_beta_update_sql.py).
JUNCTION_TABLES = """
create table core_junctionrater (id bigint generated by default as identity primary key,
    junction varchar(32) not null, node bigint not null unique, loaded_at timestamptz not null);
create index core_junctionrater_junction_bf775dc5 on core_junctionrater (junction);
create table core_junctionallway (id bigint generated by default as identity primary key,
    junction varchar(32) not null unique, all_way boolean not null);
create index core_jallway_true_idx on core_junctionallway (junction) where all_way;
create table core_junctionratedfacts (id bigint generated by default as identity primary key,
    junction varchar(32) not null unique, facts jsonb not null);
"""
OLD, NEW = "2026-12-05", "2026-12-22"


def rate(db: str, junctions: list[str], loaded: str) -> None:
    rows = ", ".join(f"('{j}', {n}, '{loaded}')" for n, j in enumerate(junctions, 1))
    psql(db, f"insert into core_junctionrater (junction, node, loaded_at) values {rows}")


def rebundle(tmp_path: Path) -> None:
    """The bundle made again from the home database as it is now, as ship-data.sh counts it."""
    db = tmp_path / "incoming" / "db"
    subprocess.run(
        ["pg_dump", "-d", HOME_DB, "--format=custom", "-f", str(db / "routemaker.dump")], check=True
    )
    counts = "live.segment\t3\npublic.override\t2\n"
    for table in psql(
        HOME_DB, "select tablename from pg_tables where tablename like 'core_j%' order by 1"
    ).split():
        counts += f"public.{table}\t{psql(HOME_DB, f'select count(*) from {table}')}\n"
    (db / "row-counts.tsv").write_text(counts)
    resum(tmp_path)


@pytest.fixture
def rated(beta, tmp_path: Path):
    for db in (BETA_DB, HOME_DB):
        psql(db, JUNCTION_TABLES)
    rate(BETA_DB, ["old1"], OLD)
    psql(BETA_DB, "insert into core_junctionallway (junction, all_way) values ('old1', true)")
    rate(HOME_DB, ["j1", "j2", "j3"], NEW)
    psql(HOME_DB, "insert into core_junctionratedfacts (junction, facts) values ('j1', '{}')")
    rebundle(tmp_path)
    return beta


def junctions(schema: str = "public") -> str:
    sql = f"select string_agg(junction, ',' order by node) from {schema}.core_junctionrater"
    return psql(BETA_DB, sql)


def junction_schemas() -> set[str]:
    sql = "select nspname from pg_namespace where nspname like 'junction%'"
    return set(psql(BETA_DB, sql).split())


def on_the_beta(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    """receive-data.sh with no bundle, on the fixture's beta."""
    checkout = tmp_path / "checkout"
    return subprocess.run(
        ["bash", str(SCRIPT), "--env-file", str(checkout / ".env"), *args],
        capture_output=True, text=True, check=False, timeout=120,
        env={**os.environ, "RECEIVE_DATA_REPO": str(checkout)},
    )  # fmt: skip


def rollback_map(*args: str, fails: bool = False, break_after_graphs: str = "") -> list[str]:
    """`auto-release.sh rollback-map` with its own functions against the fixture's database; the
    links' moves are recorded, not made, and the routers left out. The graphs it moved, in order."""
    text = (REPO / "scripts" / "beta" / "auto-release.sh").read_text()
    body = ""
    for name in ("has_live_old", "map_db", "swap_tables", "rollback_map_pass"):
        body += re.search(rf"^{name}\(\) {{.*?^}}$", text, re.S | re.M).group(0) + "\n"
    user = os.environ.get("PGUSER") or psql("postgres", "select current_user")
    stubs = (
        f"env_value() {{ case $1 in PGUSER) echo {user} ;; *) echo {BETA_DB} ;; esac; }}\n"
        'step() { shift; "$@"; }\nbc() { shift 3; "$@"; }\nsay() { echo "$*" >&2; }\n'
        'finish() { say "$*"; }\nleftover() { echo none; }\nmap_variants() { echo standard; }\n'
        f'swap_links() {{ echo "moved $1"; {break_after_graphs or ":"}; }}\n'
        "for f in sync_rows routers predraw map_areas_back wait_healthy smoke deployed_tag; do"
        ' eval "$f() { :; }"; done\n'
        "cd_dir=$(mktemp -d); run_log=/dev/null; report=/dev/null; RM_DATA=/nowhere; map_moved=\n"
    )
    opts = f"0 {int('--graphs-only' in args)} {int('--keep-ratings' in args)}"
    done = subprocess.run(
        ["bash", "-uc", stubs + body + "rollback_map_pass " + opts],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert (done.returncode != 0) == fails, done.stderr
    return re.findall(r"^moved (\S+)$", done.stdout, re.M)


def test_the_rated_junctions_stay_the_betas_own_unless_asked_for(rated) -> None:
    done = rated()

    assert done.returncode == 0, done.stderr
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert junctions() == "old1" and junction_schemas() == set()
    assert "also carries 3 rated junction nodes" in done.stderr


def test_all_three_junction_tables_come_out_of_a_dump_read_once(rated, tmp_path) -> None:
    """The dump is piped in, so pg_restore can only go forward: its list must keep the dump's order.
    It was not on beta, 2026-12-27: "could not find block ID 5577 in archive"."""
    psql(HOME_DB, "insert into core_junctionallway (junction, all_way) values ('j2', true)")
    rebundle(tmp_path)

    done = rated("--junction-ratings", "--stage-only")

    assert done.returncode == 0, done.stderr
    assert junctions("junction_next") == "j1,j2,j3"
    for table, junction in (("core_junctionallway", "j2"), ("core_junctionratedfacts", "j1")):
        assert psql(BETA_DB, f"select junction from junction_next.{table}") == junction


def test_a_bundle_without_rated_junctions_is_refused_only_when_they_are_asked_for(beta) -> None:
    psql(BETA_DB, JUNCTION_TABLES)
    done = beta("--junction-ratings")
    assert done.returncode == 2 and "carries no junction ratings" in done.stderr
    assert schemas() == {"live"}
    assert beta().returncode == 0


def test_the_rated_junctions_switch_with_the_map_and_go_back_with_it(rated, tmp_path) -> None:
    shape = (
        "select string_agg(indexdef, ';' order by indexname) from pg_indexes"
        " where schemaname = 'public' and tablename like 'core_j%'"
    )
    before = psql(BETA_DB, shape)
    done = rated("--junction-ratings", "--stage-only")
    assert done.returncode == 0, done.stderr
    assert junctions() == "old1" and junctions("junction_next") == "j1,j2,j3"

    done = rated("--junction-ratings")

    assert done.returncode == 0, done.stderr
    assert "reusing junction_next" in done.stderr
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert junctions() == "j1,j2,j3" and junctions("junction_old") == "old1"
    assert junction_schemas() == {"junction_old"}
    # every index under its own name, and the ids carry on after home's
    assert psql(BETA_DB, shape) == before
    new_id = "insert into core_junctionrater (junction, node, loaded_at) values ('x', 99, now())"
    assert psql(BETA_DB, new_id + " returning id").splitlines()[0] == "4"
    psql(BETA_DB, "delete from core_junctionrater where node = 99")
    # a table home has no rows of is left as the beta's
    assert psql(BETA_DB, "select junction from core_junctionallway") == "old1"
    assert psql(BETA_DB, "select junction from core_junctionratedfacts") == "j1"

    rollback_map()
    assert segments("live") == ["old road"] and junctions() == "old1"
    assert psql(BETA_DB, "select count(*) from core_junctionratedfacts") == "0"
    rollback_map()  # and forward again
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert junctions() == "j1,j2,j3" and psql(BETA_DB, shape) == before

    # The next update without them: what is kept is only ever the last update's.
    assert rated().returncode == 0
    assert junctions() == "j1,j2,j3" and junction_schemas() == set()
    rollback_map()
    assert junctions() == "j1,j2,j3"


def test_the_rated_junctions_alone_on_a_server_already_on_the_map(rated, tmp_path) -> None:
    done = rated("--junction-ratings-only")
    assert done.returncode != 0  # --update-data beside it: two paths
    alone = ("--bundle", str(tmp_path / "incoming"), "--allow-sha-mismatch", "db")
    done = on_the_beta(tmp_path, *alone, "--junction-ratings-only")
    assert done.returncode == 2 and "is not on this bundle's map" in done.stderr
    assert junctions() == "old1"
    assert rated().returncode == 0

    done = on_the_beta(tmp_path, *alone, "--junction-ratings-only")

    assert done.returncode == 0, done.stderr
    assert junctions() == "j1,j2,j3" and segments("live_old") == ["old road"]
    # not the map's: a map rollback leaves them, and they have a way back of their own
    rollback_map()
    assert segments("live") == ["old road"] and junctions() == "j1,j2,j3"
    done = on_the_beta(tmp_path, "trade-junction-ratings")
    assert done.returncode == 0 and junctions() == "old1", done.stderr
    assert on_the_beta(tmp_path, "trade-junction-ratings").returncode == 0
    assert junctions() == "j1,j2,j3"


@pytest.mark.parametrize(
    ("home_sql", "says"),
    [
        ("alter table core_junctionrater add extra int", "columns and indexes"),
        ("drop index core_junctionrater_junction_bf775dc5", "columns and indexes"),
        ("update core_junctionrater set loaded_at = '2026-11-01'", "are older than the beta's"),
    ],
)
def test_rated_junctions_that_do_not_fit_are_refused_and_nothing_changes(
    rated, tmp_path, home_sql, says
) -> None:
    psql(HOME_DB, home_sql)
    rebundle(tmp_path)
    done = rated("--junction-ratings", "--stage-only")
    assert done.returncode == 2 and says in done.stderr, done.stderr
    assert junctions() == "old1" and segments("live") == ["old road"]
    # the map alone still goes in
    assert rated().returncode == 0
    assert junctions() == "old1" and junction_schemas() == set()


def test_a_short_rated_table_is_refused(rated, tmp_path: Path) -> None:
    counts = tmp_path / "incoming" / "db" / "row-counts.tsv"
    counts.write_text(counts.read_text().replace("junctionrater\t3", "junctionrater\t4"))
    resum(tmp_path)
    done = rated("--junction-ratings")
    assert done.returncode == 2
    assert "MISMATCH junction_next.core_junctionrater" in done.stderr
    assert junctions() == "old1" and segments("live") == ["old road"]


def test_a_reader_of_the_rated_junctions_delays_the_switch_and_keeps_it_whole(rated) -> None:
    assert rated("--junction-ratings", "--stage-only").returncode == 0
    reader = Reader("core_junctionrater")
    try:
        done = rated(
            "--junction-ratings", RECEIVE_DATA_SWAP_TRIES="2", RECEIVE_DATA_LOCK_TIMEOUT_MS="500"
        )
    finally:
        reader.release()
    assert done.returncode == 2 and "trying again" in done.stderr
    assert junctions() == "old1" and segments("live") == ["old road"]
    assert junction_schemas() == {"junction_next"}
    done = rated("--junction-ratings")
    assert done.returncode == 0 and junctions() == "j1,j2,j3", done.stderr


def test_putting_the_ratings_back_is_refused_once_a_release_changed_the_table(
    rated, tmp_path: Path
) -> None:
    assert on_the_beta(tmp_path, "trade-junction-ratings").returncode == 2  # none kept yet
    assert rated("--junction-ratings").returncode == 0
    psql(BETA_DB, "alter table core_junctionrater add extra int")
    done = on_the_beta(tmp_path, "trade-junction-ratings")
    assert done.returncode == 2 and "other columns or indexes than the served" in done.stderr
    assert junctions() == "j1,j2,j3" and junction_schemas() == {"junction_old"}


@pytest.mark.parametrize(
    "change",
    [
        "alter table core_junctionrater add extra int",
        "drop index core_junctionrater_junction_bf775dc5",
    ],
)
def test_a_map_rollback_moves_nothing_once_a_release_changed_the_rated_tables(
    rated, tmp_path: Path, change: str
) -> None:
    assert rated("--junction-ratings").returncode == 0
    psql(BETA_DB, change)

    assert rollback_map(fails=True) == []  # asked before the graphs, not after them
    assert on_the_beta(tmp_path, "trade-junction-ratings").returncode == 2
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert junctions() == "j1,j2,j3"

    # the map alone still goes back, and forward again, the ratings staying throughout
    assert rollback_map("--keep-ratings") == ["standard"]
    assert segments("live") == ["old road"] and junctions() == "j1,j2,j3"
    assert rollback_map() == ["standard"]
    assert segments("live") == ["new road", "newer road", "newest road"]
    assert junctions() == "j1,j2,j3" and junctions("junction_old") == "old1"


def test_a_map_rollback_that_fails_partway_leaves_one_whole_map_with_its_ratings(rated) -> None:
    """The tables' transaction fails after the ratings have traded in it, the graphs already
    moved: the ratings and tables roll back together, and the graphs go back to them."""
    assert rated("--junction-ratings").returncode == 0
    breaks = f"psql -qd {BETA_DB} -c 'alter table if exists stress_tile_cache rename to gone'"

    assert rollback_map(fails=True, break_after_graphs=breaks) == ["standard", "standard"]

    assert segments("live") == ["new road", "newer road", "newest road"]
    assert segments("live_old") == ["old road"]
    assert junctions() == "j1,j2,j3" and junctions("junction_old") == "old1"
    assert junction_schemas() == {"junction_old"}
    psql(BETA_DB, "alter table gone rename to stress_tile_cache")
    assert rollback_map() == ["standard"]
    assert segments("live") == ["old road"] and junctions() == "old1"


def test_ratings_traded_twice_are_in_step_with_the_map_again(rated, tmp_path: Path) -> None:
    assert rated("--junction-ratings").returncode == 0
    assert on_the_beta(tmp_path, "trade-junction-ratings").returncode == 0
    assert junctions() == "old1"
    rollback_map()  # traded back on their own already: the old map has its own ratings
    assert segments("live") == ["old road"] and junctions() == "old1"
    rollback_map()
    assert segments("live") == ["new road", "newer road", "newest road"] and junctions() == "old1"

    assert on_the_beta(tmp_path, "trade-junction-ratings").returncode == 0
    assert junctions() == "j1,j2,j3"
    rollback_map()
    assert segments("live") == ["old road"] and junctions() == "old1"


def test_loading_the_same_ratings_twice_keeps_the_way_back(rated, tmp_path: Path) -> None:
    assert rated("--junction-ratings").returncode == 0
    alone = ("--bundle", str(tmp_path / "incoming"), "--allow-sha-mismatch", "db")
    done = on_the_beta(tmp_path, *alone, "--junction-ratings-only")
    assert done.returncode == 0 and "already serves this bundle's" in done.stderr, done.stderr
    assert junctions() == "j1,j2,j3" and junctions("junction_old") == "old1"
    assert junction_schemas() == {"junction_old"}

    # with the map as well, staged first as import-result.sh does
    assert rated("--junction-ratings", "--stage-only").returncode == 0
    done = rated("--junction-ratings")
    assert done.returncode == 0 and "reusing junction_next" in done.stderr, done.stderr
    assert junctions() == "j1,j2,j3" and junctions("junction_old") == "old1"
    assert junction_schemas() == {"junction_old"}
    rollback_map()  # the map before this one had these ratings too
    assert junctions() == "j1,j2,j3"
    assert on_the_beta(tmp_path, "trade-junction-ratings").returncode == 0
    assert junctions() == "old1"


def test_a_nightly_backup_restores_though_the_extensions_made_their_schemas(
    beta, tmp_path: Path
) -> None:
    """A nightly backup is a dump of the whole database, so it creates the extensions' schemas
    (topology; tiger on the server). The fresh database has them already: the restore stopped at
    "schema already exists" and gave nothing back (found 2026-12-29 by a trial restore)."""
    psql(BETA_DB, "create extension postgis; create extension postgis_topology")
    nightly = tmp_path / "nightly.dump"
    subprocess.run(["pg_dump", "-d", BETA_DB, "--format=custom", "-f", str(nightly)], check=True)
    psql(
        BETA_DB,
        "insert into app_user (name) values ('after the backup');"
        "create table long_trip (id serial primary key, plan text);"
        "create table long_trip_stretch (id serial primary key, trip_id int references long_trip);"
        "insert into long_trip (plan) values ('home'); insert into long_trip_stretch (trip_id)"
        " values (1)",
    )
    stub = tmp_path / "checkout" / "scripts" / "beta" / "beta-compose.sh"
    stub.write_text(STUB.replace(r"postgis\napi\nworker\n", r"postgis\n"))  # the app is stopped
    try:
        done = subprocess.run(
            ["bash", str(SCRIPT), "--env-file", str(tmp_path / "checkout" / ".env"),
             "restore-dump", str(nightly)],
            capture_output=True, text=True, check=False, timeout=300,
            env={**os.environ, "RECEIVE_DATA_REPO": str(tmp_path / "checkout")},
        )  # fmt: skip
        assert done.returncode == 0, done.stderr
        assert psql(BETA_DB, "select string_agg(name, ',' order by id) from app_user") == (
            "beta rider,beta admin"
        )
        assert segments("live") == ["old road"] and "WARNING" not in done.stderr
        # The copy set aside is whole, but holds no rider's very long trips.
        aside = psql(
            "postgres",
            f"select datname from pg_database where datname like '{BETA_DB}\\_before\\_%'",
        )
        assert psql(aside, "select count(*) from app_user") == "3"
        for table in ("long_trip", "long_trip_stretch"):
            assert psql(aside, f"select count(*) from {table}") == "0"
        # Put back in its turn: a database from before those tables is set aside without a word.
        done = subprocess.run(
            ["bash", str(SCRIPT), "--env-file", str(tmp_path / "checkout" / ".env"),
             "restore-dump", str(nightly)],
            capture_output=True, text=True, check=False, timeout=300,
            env={**os.environ, "RECEIVE_DATA_REPO": str(tmp_path / "checkout")},
        )  # fmt: skip
        assert done.returncode == 0 and "WARNING" not in done.stderr, done.stderr
    finally:
        kept = psql(
            "postgres",
            f"select datname from pg_database where datname like '{BETA_DB}\\_before\\_%'"
            f" or datname = '{BETA_DB}_restore'",
        )
        for db in kept.split():
            psql("postgres", f"drop database {db}")
