"""The help pages under frontend/public/about/ are built by docs/generator/build.py, never edited
by hand (review 2026-12-02, D1): rebuilding every page for the repository's own release gives
exactly the committed files, and the generator builds every page there is.
"""

from __future__ import annotations

import json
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


# Time-bound promises: what a later map or app release will change. Each must be written with
# common.next_map or common.next_release, so it reads as done once that release is in service
# (docs/generator/README.md). The 2026-12-23 drift report found ones that never expired.
PROMISE = re.compile(
    r"next\s+map\s+(update|rebuild)(?!\s+after)"
    r"|\b(from|after|until)\s+(the\s+|its\s+)?(app's\s+)?next\s+(map|app|update|rebuild|release|version)"
    r"|\b(with|in)\s+the\s+(app's\s+)?next\s+(map|app|update|rebuild)"
    r"|\bthe\s+app's\s+next\s+update"
    r"|\bonce\s+[\w'\s]{0,40}?\bis\s+(next\s+)?(filled\s+in|rebuilt|loaded)"
    r"|\bwaits?\s+for\s+[\w'\s]{0,40}?\bto\s+be\s+(rebuilt|filled\s+in|loaded)"
    r"|\bonce\s+it\s+opens|\bcoming\s+soon\b|\bsame\s+update\b"
    r"|\b(from|in|with)\s+v\d+\.\d+(\.\d+)?\b"
    r"|\b(in|with)\s+the\s+next\s+(release|update|version),"
    r"|\b(in|with)\s+a\s+(future|later)\s+(release|update|version)",
    re.I,
)


def test_the_promise_check_catches_a_promise() -> None:
    for line in (
        "From the next map update, trail names show in their blaze color.",
        "Send to Wahoo comes with the app's next update.",
        "Once RouteMaker's list of barriers is filled in, a route avoids them.",
        "Once the climb list is next rebuilt, each climb is named.",
        "Some of this waits for the climb list to be rebuilt.",
        "Climb counts change after the next rebuild.",
        "The app shows a share sheet from its next update.",
        "Coming soon: an iPhone app.",
        "From v0.48.0, Go shows the ice card.",
        "In the next release, Plan keeps your stops.",
        "Saved routes sync in a future update.",
    ):
        assert PROMISE.search(line), line


def test_no_page_still_promises_once_every_release_is_in_service(tmp_path: Path) -> None:
    """With every map and app release in service, no page may still say something is coming: a
    promise not written with next_map or next_release never expires."""
    build(tmp_path, DOCS_RELEASE="99.0.0", DOCS_MAP_RELEASE="99.0.0")
    left = {}
    for p in sorted(tmp_path.glob("*.html")):
        text = " ".join(re.sub(r"<[^>]+>", " ", p.read_text(encoding="utf-8")).split())
        found = [text[max(0, m.start() - 60) : m.end() + 20] for m in PROMISE.finditer(text)]
        if found:
            left[p.name] = found
    assert left == {}


def test_the_ride_types_page_gives_the_codes_slider_start_and_gate_price() -> None:
    """The R5 residual panel (2026-12-11) read Gravel's slider start as 40 and Cargo's gate as
    "about 5 minutes": the page must give the code's own figures (`presets.stress_start`, the
    gate charges)."""
    from core import presets

    page = (ABOUT / "ride-types.html").read_text(encoding="utf-8")
    gravel = presets.stress_start("gravel")
    assert f'<tr><th scope="row">Gravel</th><td>{gravel}</td>' in page
    starts = re.search(r'<desc id="fig-starts-d">(.*?)</desc>', page, re.S).group(1)
    assert re.search(rf"Everyday, Gravel,[^.]* {gravel}\.", starts)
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
    A change still to ship is written with common.next_release or common.next_map."""
    files = sorted(GENERATOR.rglob("*.py"))
    layers = [p.name for p in files if re.fullmatch(r"v\d.*\.py|.*fix\.py|mapnow\.py", p.name)]
    assert layers == []
    gate = re.compile(r"\bLAYERS\b|\bRELEASE\s*[<>]|\bV\d{2,3}\b|^def apply\(", re.M)
    allowed = "return now if RELEASE >= _v(release) else soon"
    found = {
        p.name: gate.findall(p.read_text(encoding="utf-8").replace(allowed, ""))
        for p in files + [GENERATOR / "README.md"]
    }
    assert {name: hits for name, hits in found.items() if hits} == {}


def test_the_coverage_map_names_the_planned_pieces() -> None:
    """The long-term map's numbers and names are those of the build plan's list."""
    plan = json.loads((ROOT / "docs" / "chunked-build" / "pieces.json").read_text("utf-8"))
    drawn = json.loads((GENERATOR / "coverage-map.json").read_text("utf-8"))["us"]["names"]
    assert [p["number"] for p in plan["pieces"]] == list(range(1, len(drawn) + 1))
    assert [p["name"].replace("\u2013", " to ") for p in plan["pieces"]] == drawn


def test_new_yorks_wilderness_waits_for_its_map() -> None:
    """Neither the layer's list nor its credit says it is on the map while upstate is planned."""
    sys.path.insert(0, str(GENERATOR))
    try:
        from coverage import AREAS
    finally:
        sys.path.remove(str(GENERATOR))
    area = next(a for a in AREAS if a["key"] == "upstate-new-york")
    using, credit = (
        (ABOUT / f"{n}.html").read_text("utf-8") for n in ("using", "acknowledgements")
    )
    assert ("Catskill wilderness" in using) != bool(area.get("planned"))
    waits = "wilderness in the Adirondacks and Catskills, once the map reaches" in credit
    assert waits == bool(area.get("planned"))
