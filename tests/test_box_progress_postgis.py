"""A rebuild's progress moved to another box for real: a failed attempt of the real handlers, its
staging schema through pg_dump and pg_restore, its files through scripts/cloud/box_progress.py,
and the pipeline itself deciding whether a job on the other box may resume it.

Only the bucket (a folder), Docker (its `compose exec -T postgis` runs the command here) and the
rebuild's own binaries are stood in for. The scripts around it: tests/test_cloud_progress.py.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest
from django.db import connection
from rebuild_fixtures import FakeBinaries, state_polygons
from test_cloud_scripts import FAKE_AWS
from test_rebuild_checkpoints import (
    FIRST,
    LAST,
    ORDER,
    Env,
    attempt,
    built,
    env,
    first_attempt_fails_at,
    one_graph_at_a_time,
    reset_calls,
    sql,
    staging_comment,
    states,
)

from pipeline import checkpoint, schema

__all__ = ["env", "one_graph_at_a_time", "reset_calls", "state_polygons", "states"]

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(
        shutil.which("pg_dump") is None or shutil.which("pg_restore") is None,
        reason="needs the PostgreSQL client",
    ),
]

REPO = Path(__file__).resolve().parents[1]
RUN = "cloud-20261011"
_spec = importlib.util.spec_from_file_location(
    "box_progress", REPO / "scripts" / "cloud" / "box_progress.py"
)
box_progress = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(box_progress)

DOCKER = """#!/usr/bin/env bash
# compose exec -T postgis COMMAND...
shift 4
args=()
for a in "$@"; do args+=("${a/#\\/cloud-in/$CLOUD_IN}"); done
exec "${args[@]}"
"""


class Box(Env):
    """A box's DATA_ROOT, laid out as the rebuild's."""

    @property
    def work(self) -> Path:
        return self.root / "rebuild"


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    """`run(action, box, name)`: box_progress.py on that box's DATA_ROOT and this database."""
    for name, body in (("aws", FAKE_AWS), ("docker", DOCKER)):
        path = tmp_path / name
        path.write_text(body)
        path.chmod(0o755)
    for folder in ("fake", "s3", "in", "scratch", "records"):
        (tmp_path / folder).mkdir()
    # Home sent no elevation, so every tile the rebuild fetched has this box's own time.
    tarfile.open(tmp_path / "elevation.tar", "w").close()
    db = connection.settings_dict
    for key, value in (
        ("FAKE_DIR", tmp_path / "fake"),
        ("FAKE_S3", tmp_path / "s3"),
        ("CLOUD_IN", tmp_path / "in"),
        ("PGHOST", db["HOST"]),
        ("PGPORT", db["PORT"]),
        ("PGPASSWORD", db["PASSWORD"]),
    ):
        monkeypatch.setenv(key, str(value))

    def run(action: str, box: Env, name: str) -> int:
        options = {
            "run-url": f"s3://bucket/rebuild-checkpoints/transfer/{RUN}",
            "data-root": box.root,
            "record": tmp_path / "records" / f"{name}.json",
            "box": name,
            "aws": tmp_path / "aws",
            "docker": tmp_path / "docker",
            "build-dir": tmp_path,
            "pguser": db["USER"],
            "pgdb": db["NAME"],
            "elevation-tar": tmp_path / "elevation.tar",
            "dump-dir": tmp_path / "in",
            "scratch": tmp_path / "scratch",
            "jobs": 2,
            "min-free": 0,
            "retry-s": 0,
        }
        return box_progress.main([action, *(f"--{k}={v}" for k, v in options.items())])

    run.bucket = tmp_path / "s3" / "bucket" / "rebuild-checkpoints" / "transfer" / RUN
    return run


def another_box(first: Env, root: Path) -> Box:
    """A box given the same inputs: whole trees as tar unpacks them, the same times on both. The
    progress brings the rest."""
    root.mkdir()
    for path in (first.source.parent, first.reference, first.root / "code"):
        shutil.copytree(path, root / path.relative_to(first.root))
    return Box(
        root / first.source.relative_to(first.root),
        root,
        root / first.reference.relative_to(first.root),
        {name: root / path.relative_to(first.root) for name, path in first.code_roots.items()},
    )


def fresh_database() -> None:
    """The staging schema as a box new to the run has it: made by migrate, empty."""
    schema.drop_segment_schema("staging")
    schema.create_segment_schema("staging")


def rows(table: str) -> list:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT md5(t::text) FROM staging.{table} t ORDER BY 1")
        return cursor.fetchall()


def objects() -> list:
    """Every index, constraint and trigger of the staging schema."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indexdef FROM pg_indexes WHERE schemaname = 'staging' UNION ALL "
            "SELECT conrelid::regclass || ' ' || conname || ' ' || pg_get_constraintdef(oid) "
            "FROM pg_constraint WHERE connamespace = 'staging'::regnamespace UNION ALL "
            "SELECT pg_get_triggerdef(t.oid) FROM pg_trigger t JOIN pg_class c ON c.oid = tgrelid "
            "WHERE c.relnamespace = 'staging'::regnamespace AND NOT tgisinternal ORDER BY 1"
        )
        return cursor.fetchall()


@pytest.fixture
def moved(env, cloud, tmp_path):
    """The first box's failed attempt, copied off; the other box; and what staging held."""
    first = Box(*env)
    first_attempt_fails_at(first, run_key=RUN)
    assert cloud("push", first, "i-0a") == box_progress.SENT
    held = (staging_comment(), rows("segment"), rows("border_crossing"), objects())
    second = another_box(first, tmp_path / "second")
    fresh_database()
    return second, held


def test_the_other_boxs_job_resumes_and_builds_only_the_graph_that_was_missing(
    moved, cloud, reset_calls
) -> None:
    second, held = moved
    assert cloud("restore", second, "i-0b") == 0

    # The token, every row, index and constraint: what classification_problem asks, and more.
    assert (staging_comment(), rows("segment"), rows("border_crossing"), objects()) == held
    assert held[1], "the toy map has segments"

    outcome = attempt(second, job_id=31, run_key=RUN, build_id=None)

    assert outcome.error is None
    assert reset_calls == [], "nothing was built again before the graphs"
    assert outcome.context.build_id == FIRST
    assert built(outcome.binaries) == [LAST]


def test_the_moved_run_goes_on_to_swap(moved, cloud) -> None:
    second, _ = moved
    assert cloud("restore", second, "i-0b") == 0
    outcome = attempt(second, job_id=31, run_key=RUN, build_id=None, skip=frozenset())
    assert outcome.error is None
    for variant in ORDER:
        assert os.readlink(second.tiles / variant / "current") == FIRST


def test_a_job_of_another_run_does_not_take_it(moved, cloud, reset_calls) -> None:
    second, _ = moved
    assert cloud("restore", second, "i-0b") == 0
    kept, resumable = checkpoint.find_resumable(second.work, 31, run_key="cloud-20261012")
    assert resumable is None


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"token": "0" * 16}, "does not carry its token"),
        ({"segment_rows": 10**6}, "the checkpoint recorded 1000000"),
    ],
    ids=["token", "rows"],
)
def test_the_rebuild_refuses_a_schema_that_is_not_the_save_points(
    moved, cloud, change, said
) -> None:
    """`restore` leaves that to the rebuild, which asks before it resumes."""
    second, _ = moved
    path = cloud.bucket / "progress" / "PROGRESS.json"
    progress = json.loads(path.read_text())
    manifest = json.loads(progress["save_point"]["text"])
    manifest["staging"].update(change)
    progress["save_point"]["text"] = json.dumps(manifest)
    path.write_text(json.dumps(progress))

    assert cloud("restore", second, "i-0b") == 0
    outcome = attempt(second, job_id=31, run_key=RUN, build_id=None)

    assert outcome.error is None
    assert outcome.context.resume_refused and said in outcome.context.resume_note
    assert not outcome.context.resumed


def test_a_dump_taken_after_later_steps_wrote_to_the_schema_still_resumes(
    env, cloud, tmp_path, reset_calls
) -> None:
    """The schema goes on changing after its save point; its token and counts are those of the
    manifest all the same, and the copy is one snapshot of it."""
    first = Box(*env)
    first_attempt_fails_at(first, run_key=RUN)
    sql("CREATE TABLE staging.later_step (name text PRIMARY KEY, record jsonb)")
    sql("INSERT INTO staging.later_step VALUES ('derived', '{\"rows\": 3}')")
    assert cloud("push", first, "i-0a") == box_progress.SENT
    second = another_box(first, tmp_path / "second")
    fresh_database()
    reset_calls.clear()

    assert cloud("restore", second, "i-0b") == 0

    with connection.cursor() as cursor:
        cursor.execute("SELECT record->>'rows' FROM staging.later_step")
        assert cursor.fetchone() == ("3",)
    outcome = attempt(second, job_id=31, run_key=RUN, build_id=None, binaries=FakeBinaries())
    assert outcome.error is None and reset_calls == []


def test_tar_gives_both_boxes_the_same_times(tmp_path) -> None:
    """in/*.tar unpacked twice: whole-second times, the same on each box."""
    source = tmp_path / "home" / "elevation"
    source.mkdir(parents=True)
    (source / "a.hgt").write_text("a")
    subprocess.run(["tar", "-C", source.parent, "-cf", tmp_path / "e.tar", "elevation"], check=True)
    times = []
    for box in ("one", "two"):
        (tmp_path / box).mkdir()
        subprocess.run(["tar", "-xf", tmp_path / "e.tar", "-C", tmp_path / box], check=True)
        times.append((tmp_path / box / "elevation" / "a.hgt").stat().st_mtime_ns)
    assert times[0] == times[1] and times[0] % 10**9 == 0
