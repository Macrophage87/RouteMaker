"""The help pages under frontend/public/about/ are built by docs/generator/build.py, never edited
by hand (review 2026-12-02, D1): rebuilding every page for the repository's own release gives
exactly the committed files, and the generator builds every page there is.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ABOUT = ROOT / "frontend" / "public" / "about"
GENERATOR = ROOT / "docs" / "generator"
BUILD = GENERATOR / "build.py"


def build(out: Path, **extra: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DOCS_")}
    subprocess.run(
        [sys.executable, "-B", str(BUILD), str(out)],
        check=True,
        capture_output=True,
        env={**env, **extra},
        timeout=300,
    )


def test_rebuilding_every_page_gives_the_committed_pages(tmp_path: Path) -> None:
    build(tmp_path)
    built = sorted(p.name for p in tmp_path.glob("*.html"))
    committed = sorted(p.name for p in ABOUT.glob("*.html"))
    assert built == committed
    stale = [n for n in built if (tmp_path / n).read_bytes() != (ABOUT / n).read_bytes()]
    assert stale == [], f"rebuild with: python3 docs/generator/build.py ({stale})"


def test_every_next_map_promise_is_retired_once_that_map_is_in_service(tmp_path: Path) -> None:
    """D6: "From the next map update" is said only until that release's map is the one ridden; with
    every map in service no page still promises one (common.next_map)."""
    build(tmp_path, DOCS_MAP_RELEASE="99.0.0")
    promise = re.compile(
        r"next\s+map\s+(update|rebuild)(?!\s+after)|until\s+the\s+next\s+map|once\s+it\s+opens|same\s+update",
        re.I,
    )
    left = {p.name: promise.findall(p.read_text(encoding="utf-8")) for p in tmp_path.glob("*.html")}
    assert {name: found for name, found in sorted(left.items()) if found} == {}


def test_the_ride_types_page_gives_the_codes_slider_start_and_gate_price() -> None:
    """The R5 residual panel (2026-12-11) read Gravel's slider start as 40 and Cargo's gate as
    "about 5 minutes": the page must give the code's own figures (`presets.stress_start`, the
    gate charges)."""
    from core import presets

    page = (ABOUT / "ride-types.html").read_text(encoding="utf-8")
    gravel = presets.stress_start("gravel")
    assert f'<tr><th scope="row">Gravel</th><td>{gravel}</td>' in page
    starts = re.search(r'<desc id="fig-starts-d">(.*?)</desc>', page, re.S).group(1)
    assert re.search(rf"Default, Gravel,[^.]* {gravel}\.", starts)
    gate_min = (presets.CARGO_GATE_COST_S + presets.CARGO_GATE_PENALTY_S) / 60
    assert gate_min == 15
    assert re.search(rf"few gates or barriers \(each counts about {gate_min:.0f} minutes", page)
    assert "about 5 minutes, against 30" not in page


def test_citations_are_parenthetical_numbers_linking_their_sources() -> None:
    """The owner, 2026-12-16: "The numbered list with parenthetical citations." A citation reads
    "(3)" or "(3, 7)", each number a link to its item in the numbered Sources list named "Source
    n"; no superscript "[n]" is left (common.Refs)."""
    one = r'<a href="#ref-(\d+)" aria-label="Source \1">\1</a>'
    marker = re.compile(rf'<span class="cite">\({one}(?:, {one.replace("1", "2")})*\)</span>')
    cited_pages = 0
    for p in sorted(ABOUT.glob("*.html")):
        page = p.read_text(encoding="utf-8")
        assert '<sup class="cite">' not in page and not re.search(r">\[\d+\]</a>", page), p.name
        spans = re.findall(r'<span class="cite">.*?</span>', page)
        odd = [s for s in spans if not marker.fullmatch(s)]
        assert odd == [], (p.name, odd[:1])
        listed = set(re.findall(r'<li id="ref-(\d+)">', page))
        assert set(re.findall(r'href="#ref-(\d+)"', page)) <= listed, p.name
        cited_pages += bool(spans)
    assert cited_pages >= 9


def test_the_stress_page_gives_the_codes_calm_rates() -> None:
    from core import presets

    stress = (ABOUT / "stress.html").read_text(encoding="utf-8")
    assert f"{presets.calm_rate_for(95):.1f} at 95" in stress
    assert f"{presets.DEFAULT_CEILING_RATIO:g} times the router" in stress


def test_each_page_is_written_in_one_module_with_no_version_layers() -> None:
    """The 2026-12-23 drift report: fixes landed in one release layer while old wording lived on
    in another, and new layers restated it. Each page is now one module, edited in place
    (docs/generator/README.md); no layer module, LAYERS list or release gate may come back.
    A change still to ship is written with common.next_map."""
    files = sorted(GENERATOR.rglob("*.py"))
    layers = [p.name for p in files if re.fullmatch(r"v\d.*\.py|.*fix\.py|mapnow\.py", p.name)]
    assert layers == []
    gate = re.compile(r"\bLAYERS\b|\bRELEASE\s*[<>]|\bV\d{2,3}\b|^def apply\(", re.M)
    found = {
        p.name: gate.findall(p.read_text(encoding="utf-8"))
        for p in files + [GENERATOR / "README.md"]
    }
    assert {name: hits for name, hits in found.items() if hits} == {}
