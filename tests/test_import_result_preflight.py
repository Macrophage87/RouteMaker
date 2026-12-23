"""scripts/cloud/import-result.sh: --preflight-only, and one room check per disk.

Against the fakes of tests/test_cloud_scripts.py (aws, docker, sudo, git): nothing here reaches
AWS or Docker.
"""

from __future__ import annotations

import os
from pathlib import Path

from test_cloud_scripts import IMPORT, fake, home, result  # noqa: F401 - fixtures

GB = 1024**3
VARIANTS = ("standard", "no-trail", "ebike", "weekend", "offroad", "mtb", "paved", "paved-weekend")


def importing(fake, home, *extra: str, **env: str):  # noqa: F811
    live, _ = home
    return fake.run(IMPORT, "--live-dir", str(live), *extra, fake.url, **env)


def disk_with(fake, free: int) -> str:  # noqa: F811
    """A PATH whose `df` says every disk has `free` bytes available."""
    bin_dir = fake.root / "df-bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "df").write_text(f"#!/bin/sh\necho Avail\necho {free}\n")
    (bin_dir / "df").chmod(0o755)
    return f"{bin_dir}:{os.environ['PATH']}"


def stage_of(fake) -> Path:  # noqa: F811
    return fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out"


def test_the_preflight_runs_every_check_and_changes_nothing(fake, result) -> None:  # noqa: F811
    done = importing(fake, result, "--preflight-only")

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    tests = [line for line in lines if line.startswith("Test ")]
    assert [t.split(":")[0] for t in tests] == [f"Test {n} of 6" for n in range(1, 7)]
    assert all(t.endswith(" ... PASS") for t in tests)
    assert lines[-1].startswith("import-result: PASSED. Log: ")
    calls = fake.calls()
    assert "s3 sync" not in calls and "pg_dump" not in calls and "pg_restore" not in calls
    assert "import_cloud_build" not in calls
    assert not stage_of(fake).exists(), "nothing written to --stage"
    _, data = result
    assert not list((data / "tiles").glob("*/*"))


def test_the_preflight_fails_like_the_import_does(fake, result) -> None:  # noqa: F811
    (fake.dir / "head").write_text("b" * 40 + "\n")

    done = importing(fake, result, "--preflight-only")

    assert done.returncode == 2
    assert "Test 2 of 6: this checkout is on the commit the box built ... FAIL" in done.stderr
    assert "import-result: FAILED. Log: " in done.stderr


def test_the_preflight_is_not_a_swap(fake, result) -> None:  # noqa: F811
    done = importing(fake, result, "--preflight-only", "--swap")

    assert done.returncode == 2 and "--preflight-only" in done.stderr
    assert "s3" not in fake.calls()


def test_the_download_and_the_graphs_on_one_disk_are_summed(fake, result) -> None:  # noqa: F811
    """Each fits alone on a 100 GB disk; together (WSL: --stage and DATA_ROOT on one disk)
    they do not, and that is found before the download."""
    for variant in VARIANTS:
        (fake.dir / f"s3_size_tiles-{variant}.tar").write_text(f"{7 * GB}\n")

    done = importing(fake, result, "--no-safety-dump", PATH=disk_with(fake, 100 * GB))

    assert done.returncode == 2
    assert "Test 5 of 6: room on disk for the download" in done.stderr
    assert "... FAIL" in done.stderr
    assert "download 56 GB, graphs 56 GB" in done.stderr
    assert "s3 sync" not in fake.calls()

    roomy = disk_with(fake, 200 * GB)
    assert importing(fake, result, "--no-safety-dump", PATH=roomy).returncode == 0


def test_the_safety_dump_is_counted_and_can_be_left_out(fake, result) -> None:  # noqa: F811
    """Sized from the last safety dump, which lands in --stage."""
    earlier = fake.root / "home" / "cloud-runs" / "cloud-20261009" / "out"
    earlier.mkdir(parents=True)
    with open(earlier / "before-import-20261009T000000Z.dump", "wb") as dump:
        dump.truncate(150 * GB)  # sparse: the size, not the bytes

    done = importing(fake, result, "--preflight-only", PATH=disk_with(fake, 100 * GB))

    assert done.returncode == 2
    assert "safety dump 150 GB" in done.stderr and "--no-safety-dump" in done.stderr

    done = importing(
        fake, result, "--preflight-only", "--no-safety-dump", PATH=disk_with(fake, 100 * GB)
    )
    assert done.returncode == 0, done.stdout + done.stderr
