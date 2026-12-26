"""Every real-tile suite runs as a script in the pipeline image, which has no pytest.

scripts/check_tile_build_access.sh runs each of the four there (CI does, in the
pipeline image it builds). Here each one is run the same way with pytest made unimportable and
no Valhalla on PATH: it must start, and say what is missing with exit 2, never fail to import.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
NAMES = (
    "access",
    "median_uturns",
    "signals",
    "sidewalk_price",
    "sidewalk_routes",
    "spot_fix",
    "trace_corners",
)
SUITES = [REPO / "tests" / f"test_tile_build_{name}.py" for name in NAMES]


@pytest.mark.parametrize("suite", SUITES, ids=lambda p: p.stem)
def test_each_suite_runs_without_pytest(tmp_path: Path, suite: Path) -> None:
    (tmp_path / "pytest.py").write_text("raise ImportError('the pipeline image has no pytest')\n")
    empty = tmp_path / "bin"
    empty.mkdir()
    done = subprocess.run(
        [sys.executable, str(suite)],
        env={**os.environ, "PYTHONPATH": str(tmp_path), "PATH": str(empty)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 2, done.stdout + done.stderr
    assert "valhalla_build_tiles" in done.stdout + done.stderr


def test_the_check_script_runs_every_suite() -> None:
    script = (REPO / "scripts" / "check_tile_build_access.sh").read_text()
    listed = next(line for line in script.splitlines() if line.startswith("SUITES="))
    assert listed.split("=", 1)[1].strip('"').split() == [p.name for p in SUITES]
