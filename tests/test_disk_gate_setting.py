"""DISK_GATE_FRACTION from the environment: a bad value is the default, never no gate."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("raw", "want"), [("", 0.8), ("0.9", 0.9), ("1", 1.0), ("80", 0.8), ("0", 0.8), ("80%", 0.8)]
)
def test_a_bad_fraction_is_the_default(raw, want) -> None:
    done = subprocess.run(
        [sys.executable, "-c", "from config import settings; print(settings.DISK_GATE_FRACTION)"],
        env={**os.environ, "DISK_GATE_FRACTION": raw, "PYTHONPATH": str(REPO / "src")},
        capture_output=True,
        text=True,
    )

    assert done.returncode == 0, done.stderr
    assert float(done.stdout) == want
