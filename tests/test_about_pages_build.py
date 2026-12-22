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
BUILD = ROOT / "docs" / "generator" / "build.py"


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
    every map in service no page still promises one (docs/generator/mapnow.py, common.next_map)."""
    build(tmp_path, DOCS_MAP_RELEASE="99.0.0", DOCS_SWFL_OPEN="1")
    promise = re.compile(
        r"next\s+map\s+(update|rebuild)(?!\s+after)|until\s+the\s+next\s+map|once\s+it\s+opens|same\s+update",
        re.I,
    )
    left = {p.name: promise.findall(p.read_text(encoding="utf-8")) for p in tmp_path.glob("*.html")}
    assert {name: found for name, found in sorted(left.items()) if found} == {}


def test_the_ride_types_page_gives_the_codes_slider_start_and_gate_price() -> None:
    """The R5 residual panel (2026-12-11) read Gravel's slider start as 40 and Cargo's gate as
    "about 5 minutes" in docs/generator/ride_types.py, text a later layer replaces: the page as
    built must give the code's own figures (`presets.stress_start`, the gate charges)."""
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


def test_from_v0_43_0_citations_are_parenthetical_numbers_linking_their_sources(
    tmp_path: Path,
) -> None:
    """The owner, 2026-12-16: "The numbered list with parenthetical citations." From v0.43.0 a
    citation reads "(3)" or "(3, 7)", each number a link to its item in the numbered Sources list
    named "Source n"; no superscript "[n]" is left (docs/generator/v430.py)."""
    build(tmp_path, DOCS_RELEASE="0.43.0")
    one = r'<a href="#ref-(\d+)" aria-label="Source \1">\1</a>'
    marker = re.compile(rf'<span class="cite">\({one}(?:, {one.replace("1", "2")})*\)</span>')
    cited_pages = 0
    for p in sorted(tmp_path.glob("*.html")):
        page = p.read_text(encoding="utf-8")
        assert '<sup class="cite">' not in page and not re.search(r">\[\d+\]</a>", page), p.name
        spans = re.findall(r'<span class="cite">.*?</span>', page)
        odd = [s for s in spans if not marker.fullmatch(s)]
        assert odd == [], (p.name, odd[:1])
        listed = set(re.findall(r'<li id="ref-(\d+)">', page))
        assert set(re.findall(r'href="#ref-(\d+)"', page)) <= listed, p.name
        cited_pages += bool(spans)
    assert cited_pages >= 9


def test_the_v0_47_0_pages_build_and_keep_their_promises(tmp_path: Path) -> None:
    """The v0.47.0 layers (docs/generator/v470_*.py) apply only from that release and each asserts
    the text it replaces, so a later edit that breaks one is seen here, not at the release bump.
    Built for 0.47.0, every page is written, every citation links its source, and with every map
    in service no page still promises a next map."""
    built = tmp_path / "pages"
    built.mkdir()
    build(built, DOCS_RELEASE="0.47.0")
    names = sorted(p.name for p in built.glob("*.html"))
    assert names == sorted(p.name for p in ABOUT.glob("*.html")) and len(names) == 13
    for p in built.glob("*.html"):
        page = p.read_text(encoding="utf-8")
        listed = set(re.findall(r'<li id="ref-(\d+)">', page))
        assert set(re.findall(r'href="#ref-(\d+)"', page)) <= listed, p.name
    from core import presets

    stress = (built / "stress.html").read_text(encoding="utf-8")
    assert f"{presets.calm_rate_for(95):.1f} at 95" in stress
    assert f"{presets.DEFAULT_CEILING_RATIO:g} times the router" in stress

    later = tmp_path / "later"
    later.mkdir()
    build(later, DOCS_RELEASE="0.47.0", DOCS_MAP_RELEASE="99.0.0", DOCS_SWFL_OPEN="1")
    promise = re.compile(
        r"next\s+map\s+(update|rebuild)(?!\s+after)|until\s+the\s+next\s+map|once\s+it\s+opens|same\s+update",
        re.I,
    )
    left = {p.name: promise.findall(p.read_text(encoding="utf-8")) for p in later.glob("*.html")}
    assert {name: found for name, found in sorted(left.items()) if found} == {}
