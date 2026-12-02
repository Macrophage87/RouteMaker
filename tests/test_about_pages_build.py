"""The help pages under frontend/public/about/ are built by docs/generator/build.py, never edited
by hand (review 2026-12-02, D1): rebuilding every page for the repository's own release gives
exactly the committed files, and the generator builds every page there is.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ABOUT = ROOT / "frontend" / "public" / "about"
BUILD = ROOT / "docs" / "generator" / "build.py"


def test_rebuilding_every_page_gives_the_committed_pages(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "DOCS_RELEASE"}
    subprocess.run(
        [sys.executable, "-B", str(BUILD), str(tmp_path)],
        check=True,
        capture_output=True,
        env=env,
        timeout=300,
    )
    built = sorted(p.name for p in tmp_path.glob("*.html"))
    committed = sorted(p.name for p in ABOUT.glob("*.html"))
    assert built == committed
    stale = [n for n in built if (tmp_path / n).read_bytes() != (ABOUT / n).read_bytes()]
    assert stale == [], f"rebuild with: python3 docs/generator/build.py ({stale})"
