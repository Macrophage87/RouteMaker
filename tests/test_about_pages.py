"""The rider-facing documentation under frontend/public/about/ (the owner, 2026-10-19: "a full
set of documentation that can be linked to the website", "as many graphs and diagrams as
possible with links and citations throughout").

Static pages served under the app's CSP (Caddyfile @frontend), so: no scripts (but the site's own
/post.js on the rating examples, for their maps) and nothing
loaded from another site; every diagram an image with a title and a description a screen
reader reads; every link inside the set and every citation resolves; nothing that names a
server.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ABOUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "about"
DOCS = (
    "how-it-works",
    "using",
    "accessibility",
    "routing",
    "rating-examples",
    "ride-types",
    "mass-ride",
    "trails",
    "coverage",
    "architecture",
    "assistants",
    "acknowledgements",
)
SET = (*DOCS, "stress")
# Outside the menu (the owner, 2026-10-31): the guide we send Android testers, and the welcome we
# send every new tester (backlog 2026-11-12), each with no docs menu.
GUIDES = ("android-beta", "welcome")


def read(name: str) -> str:
    return (ABOUT / f"{name}.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", (*SET, *GUIDES))
def test_each_page_is_a_plain_static_page_the_csp_allows(name: str) -> None:
    page = read(name)
    assert page.startswith('<!doctype html>\n<html lang="en">'), name
    assert len(re.findall(r"<h1>", page)) == 1
    # The rating examples' maps are the one thing a help page can't draw as still HTML.
    scripts = ['<script type="module" src="/post.js">'] if name == "rating-examples" else []
    assert re.findall(r"<script[^>]*>", page, re.I) == scripts
    # Nothing from another site: no external stylesheet, image, frame or font.
    assert not re.search(r"<(link|img|iframe|source)\b[^>]*(href|src)=\"https?:", page), name
    assert not re.search(r"url\(\s*['\"]?https?:", page), name
    assert '<a class="skip" href="#main">' in page and 'id="main"' in page


@pytest.mark.parametrize("name", SET)
def test_each_page_names_the_whole_set_and_marks_itself(name: str) -> None:
    page = read(name)
    nav = re.search(
        r'<nav class="docs" aria-label="RouteMaker documentation">(.*?)</nav>', page, re.S
    )
    assert nav, name
    hrefs = re.findall(r'href="/about/([a-z-]+)\.html"', nav.group(1))
    assert sorted(hrefs) == sorted(SET), hrefs
    assert re.findall(r'href="/about/([a-z-]+)\.html" aria-current="page"', nav.group(1)) == [name]
    # Both "Back to the map" links go to a bare "/", where the app reads the kept plan.
    assert re.findall(r"<a [^>]*>Back to the map</a>", page) == [
        '<a class="back" href="/">Back to the map</a>',
        '<a href="/">Back to the map</a>',
    ]


@pytest.mark.parametrize("name", (*SET, *GUIDES))
def test_every_link_resolves_and_leaves_the_site_only_over_https(name: str) -> None:
    page = read(name)
    ids = set(re.findall(r'\bid="([^"]+)"', page))
    for href in re.findall(r'href="([^"]+)"', page):
        if href.startswith("#"):
            assert href[1:] in ids, f"{name}: {href}"
        elif href.startswith("/about/"):
            path, _, frag = href.partition("#")
            target = ABOUT / Path(path).name
            assert target.is_file(), href
            if frag:
                assert f'id="{frag}"' in target.read_text(encoding="utf-8"), href
        elif href.startswith("/"):
            spot = name == "rating-examples" and re.fullmatch(r"/#at=-\d+\.\d+,\d+\.\d+", href)
            assert spot or href in ("/", "/favicon.svg", "/licenses.txt", "/privacy"), href
        else:
            assert href.startswith(("https://", "mailto:")), f"{name}: {href}"


@pytest.mark.parametrize("name", DOCS)
def test_every_diagram_is_an_image_with_a_title_and_a_description(name: str) -> None:
    page = read(name)
    svgs = re.findall(r"<svg\b([^>]*)>(.*?)</svg>", page, re.S)
    # The overview has one picture of the whole and links to the detail; the credits have none, and
    # the rating examples have maps.
    if name not in ("acknowledgements", "how-it-works", "rating-examples"):
        assert len(svgs) >= 4, f"{name}: diagrams"
    for attrs, inner in svgs:
        assert 'role="img"' in attrs and 'focusable="false"' in attrs, attrs
        t_id, d_id = re.search(r'aria-labelledby="(\S+) (\S+)"', attrs).groups()
        title = re.search(rf'<title id="{t_id}">([^<]+)</title>', inner)
        desc = re.search(rf'<desc id="{d_id}">([^<]+)</desc>', inner)
        assert title and desc, attrs
        # The description carries the content: a sentence or more, not a label.
        assert len(desc.group(1)) > 80, desc.group(1)
    # Each diagram sits in a scrollable figure a keyboard can reach; a phone layout, where there is
    # one, fits the width and needs no scrolling.
    narrow = page.count('<div class="fig-narrow">')
    assert page.count('<div class="fig-scroll') + narrow == len(svgs)
    assert page.count('tabindex="0" role="group" aria-label="Diagram') == len(svgs) - narrow


CITED = (
    "how-it-works",
    "using",
    "accessibility",
    "routing",
    "rating-examples",
    "ride-types",
    "mass-ride",
    "trails",
    "coverage",
    "architecture",
    "assistants",
    "stress",
)


@pytest.mark.parametrize("name", CITED)
def test_every_citation_has_its_source_and_every_source_is_cited(name: str) -> None:
    page = read(name)
    cited = {int(n) for n in re.findall(r'<a href="#ref-(\d+)"', page)}
    listed = [int(n) for n in re.findall(r'<li id="ref-(\d+)">', page)]
    assert listed == list(range(1, len(listed) + 1)) and listed, name
    if name == "stress" and len(listed) > len(cited):
        # The stress page's plain credits (data it is built on, cited nowhere in its text)
        # follow its cited sources in one numbered list (docs/generator/stress.py REFS).
        assert cited == set(range(1, len(cited) + 1)), (cited, listed)
        return
    assert cited == set(listed), (cited, listed)


def test_the_acknowledgements_credit_every_source_the_map_credits() -> None:
    page = read("acknowledgements")
    map_credits = json.loads((ABOUT.parent.parent / "src" / "lib" / "credits.json").read_text())
    names = (
        "OpenStreetMap",
        "Protomaps",
        "Open Data DC",
        "Virginia DOT",
        "Open Baltimore",
        "City of Alexandria",
        "Montgomery County Planning",
        "Maryland DOT State Highway",
        "USGS",
        "Census",
        "FDOT",
        "Florida DEP",
        "PennDOT",
        "DelDOT",
        "WVDOH",
        # The new map's (v0.53.0): New Jersey's counts and two Florida counties' speeds.
        "NJDOT",
        "Lee County",
        "Sarasota County",
        # The NCR road centerlines (v0.40.0, `pipeline.nps_roads`).
        "National Park Service",
        # The Campsites layer (v0.48.0).
        "Data Source: Recreation.gov",
        "C&amp;O",
        "Great Allegheny Passage Conservancy",
        "Montour Trail Council",
        # The Wilderness areas on the map.
        "Wilderness Connect, University of Montana",
        "Photon",
        "Capital Bikeshare",
        # POGOH's docks in Pittsburgh (v0.45.0, CC BY 4.0).
        "POGOH",
        # Indego's docks in Philadelphia (v0.53.0).
        "Indego",
        # The smaller systems' docks (v0.53.0).
        "Bureau of Transportation Statistics",
        "TOPS",
        "Metropolitan Police",
        "DDOT project traffic advisories",
        "AlertDC",
        "National Park Service",
        "Purple Line construction updates",
        "Fairfax County Park Authority",
        "Maryland Road Closure Reporter",
        "Montgomery County DOT road closures",
        "Park agency trail alerts",
        "Posted trail hours",
    )
    # One name per map credit, in the same order: a new credit fails here until it is named.
    assert len(names) == len(map_credits)
    for credit in names:
        assert credit in page, credit


@pytest.mark.parametrize("name", (*SET, *GUIDES))
def test_nothing_names_a_server(name: str) -> None:
    page = read(name)
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", page), "an IP address"
    named = r"internal-|home server|\.env\b|amazonaws\.com/(?!3d)|s3://|href=\"/(admin|review)"
    assert not re.search(named, page, re.I)


def test_the_android_guide_keeps_its_three_steps_on_the_first_screen() -> None:
    """No docs menu above the steps, so step 1 is in view on a phone; it still leads to the map."""
    page = read("android-beta")
    assert '<nav class="docs"' not in page
    assert len(re.findall(r"<li><strong>", page)) == 3
    assert '<a class="back" href="/">Back to the map</a>' in page
    assert "https://play.google.com/apps/testing/com.routemakerdc.app" in page


def test_the_welcome_page_gives_each_device_its_block_and_no_email() -> None:
    """The welcome we send every new tester (backlog 2026-11-12): no docs menu, a closed fold per
    device on the first screen (no script, so it cannot pick one; the owner, 2026-11-13: "Have each
    expandable"), the browser first, and no e-mail address, whose domain is the beta's."""
    page = read("welcome")
    assert '<nav class="docs"' not in page
    for block in ("android", "iphone", "computer", "everyone"):
        assert f'<details class="more" id="{block}">' in page, block
    assert page.index("No download needed") < page.index('<details class="more"')
    assert "mailto:" not in page and "@" not in re.sub(r"<style>.*?</style>", "", page, flags=re.S)
    assert 'href="/about/accessibility.html"' in page
    assert "Send feedback" in page and "Set battery to Unrestricted" in page
