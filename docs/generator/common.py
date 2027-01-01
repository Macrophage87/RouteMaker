"""Shared shell and drawing helpers for the /about/ documentation pages.

Writes plain static HTML: no scripts but the maps' on rating-examples (the site's CSP is script-src 'self'), inline SVG
diagrams with a <title> and <desc> each, colors from CSS variables so both themes work.
"""
import os
import pathlib
import re
import tomllib
from html import escape

# The release the pages describe, printed in each footer and in links to the code: the repository's
# own version (pyproject.toml), so a release branch's pages name that release once
# scripts/bump_version.py has run. DOCS_RELEASE overrides it (tests only). It gates no text: a page
# says what the code does now; a change still to ship is written with next_release.
_PYPROJECT = pathlib.Path(__file__).resolve().parents[2] / "pyproject.toml"
_VERSION = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
VERSION = os.environ.get("DOCS_RELEASE", _VERSION)
RELEASE = tuple(int(p) for p in VERSION.split("."))

# The release whose map riders ride on. The map built 2026-12-27 (20261227T015857Z, from
# release/v0.53.0) ships to the beta with v0.53.0, so 0.53.0; 0.50.0 before (the 2026-12-25 map).
# Raise it (here, or with DOCS_MAP_RELEASE) once a later beta map swap is confirmed, then rebuild
# (docs/RELEASING.md).
MAP_RELEASE = tuple(int(p) for p in os.environ.get("DOCS_MAP_RELEASE", "0.53.0").split("."))


def _v(release: str) -> tuple[int, ...]:
    return tuple(int(p) for p in release.split("."))


def map_live(release: str) -> bool:
    """Whether the map built for `release` (or a later one) is in service."""
    return MAP_RELEASE >= _v(release)


def next_map(release: str, soon: str, now: str) -> str:
    """`soon` ("From the next map update, ...") until the map built for `release` is in service, then `now`.
    Every promise of a map change is written with it, so it is said plainly once that map is in."""
    return now if map_live(release) else soon


def area_map(area: str, soon: str, now: str) -> str:
    """`soon` until the coverage page's `area` is no longer planned, then `now`."""
    from coverage import AREAS  # it imports this module

    return soon if next(a for a in AREAS if a["key"] == area).get("planned") else now


def next_release(release: str, soon: str, now: str) -> str:
    """`soon` ("From v0.48.0, ...") until the pages describe `release` or later, then `now`. Every
    promise of a change in a later release is written with it."""
    return now if RELEASE >= _v(release) else soon


# Phone layouts ("The documentation diagrams don't seem to work well on phones", the owner, 2026-10-21):
# a figure may carry a second, narrow drawing, NARROW_W wide, shown instead of the wide one on a narrow
# screen, with larger type (.fig-narrow below), so it fits the width with no sideways scrolling.
NARROW_W = 320
NARROW_LH = 20

# The documentation menu, in reading order and in four groups ("ensure that the documentation is in a
# logical flow and doesn't appear overwhelming", the owner, 2026-10-20): start, how routes are chosen,
# special rides, behind the scenes. Each entry: (slug, page title, menu label).
GROUPS = [
    ("Start here", [("how-it-works", "How RouteMaker works", "Overview"),
                    ("coverage", "Where it works", "Where it works"),
                    ("using", "Using RouteMaker", "Using RouteMaker"),
                    ("accessibility", "Accessibility", "Accessibility")]),
    ("How routes are chosen", [("ride-types", "Ride types", "Ride types"),
                               ("stress", "Stress ratings", "Stress ratings"),
                               ("rating-examples", "Rating examples", "Rating examples"),
                               ("routing", "Routing", "Routing")]),
    ("Special rides", [("trails", "Mountain Bike, Mountain Goat and Gravel", "Trails and gravel"),
                       ("mass-ride", "Mass Ride", "Mass Ride")]),
    ("Behind the scenes", [("assistants", "AI assistants", "AI assistants"),
                           ("architecture", "Architecture", "Architecture"),
                           ("acknowledgements", "Acknowledgements", "Acknowledgements")]),
]
PAGES = [(s, t) for _, items in GROUPS for s, t, _ in items]


_CURRENT = ' aria-current="page"'
_NUM = ' class="num"'


def nav_items(slug: str) -> str:
    """The menu's groups, each a short label and its pages, the current page marked."""
    out = []
    for name, items in GROUPS:
        links = "".join(
            f'<li><a href="/about/{s}.html"{_CURRENT if s == slug else ""}>{escape(label)}</a></li>'
            for s, _, label in items
        )
        out.append(f'    <li><span class="group">{escape(name)}</span>\n      <ul>{links}</ul></li>')
    return "\n".join(out)


def next_link(slug: str) -> str:
    """The next page in reading order, so the set reads front to back."""
    slugs = [s for s, _ in PAGES]
    # A page outside the reading order (android-beta, sent to testers by link) links to the overview.
    if slug not in slugs:
        return '<p class="next"><a href="/about/how-it-works.html">How RouteMaker works</a></p>'
    i = slugs.index(slug)
    if i + 1 >= len(PAGES):
        return '<p class="next">That is the last page. <a href="/about/how-it-works.html">Back to the overview</a></p>'
    s, t = PAGES[i + 1]
    return f'<p class="next">Next: <a href="/about/{s}.html">{escape(t)}</a></p>'

# The map's default ("twotone") palette, frontend/src/stressStyle.js PALETTES.
LTS = {
    1: ("#b3e6e0", "#1c1917"),
    2: ("#57a06c", "#1c1917"),
    3: ("#f3c81a", "#1c1917"),
    4: ("#e3261c", "#ffffff"),
    4.5: ("#560a0e", "#ffffff"),
    5: ("#d6008f", "#ffffff"),
}

CSS = """
  :root {
    --bg: #ffffff; --fg: #1c1917; --muted: #4b5260; --line: #d6d3d1;
    --panel: #f5f5f4; --link: #1d4ed8; --focus: #1d4ed8; --accent: #1d4ed8; --accent-bg: #dbeafe;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #1c1917; --fg: #f5f5f4; --muted: #c4c7ce; --line: #57534e;
      --panel: #292524; --link: #93c5fd; --focus: #93c5fd; --accent: #93c5fd; --accent-bg: #1e3a5f;
    }
    /* Outline the stress colors in light ink so Avoid's black reads on the dark page. */
    :root:not([data-theme="light"]) svg rect[stroke="#1c1917"] { stroke: #d6d3d1; }
    :root:not([data-theme="light"]) svg line.halo { stroke: #d6d3d1; opacity: 0.9; }
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
  body {
    margin: 0; background: var(--bg); color: var(--fg);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
    font-size: 1.0625rem; line-height: 1.6; overflow-wrap: break-word;
  }
  .skip { position: absolute; left: -9999px; top: 0; }
  .skip:focus { left: 1rem; top: 1rem; background: var(--bg); padding: 0.5rem 0.75rem; border: 2px solid var(--focus); z-index: 1; }
  header, main, footer { max-width: 48rem; margin: 0 auto; padding: 0 1rem; }
  header { padding-top: 1.25rem; }
  footer { padding-bottom: 2rem; border-top: 1px solid var(--line); margin-top: 2.5rem; color: var(--muted); font-size: 0.95rem; }
  h1 { font-size: 1.75rem; line-height: 1.25; margin: 0.5rem 0 0.75rem; }
  h2 { font-size: 1.35rem; line-height: 1.3; margin: 2.5rem 0 0.5rem; padding-top: 0.5rem; border-top: 1px solid var(--line); }
  h3 { font-size: 1.1rem; margin: 1.5rem 0 0.4rem; }
  a { color: var(--link); text-underline-offset: 0.15em; }
  a:focus-visible, summary:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
  .back { display: inline-block; margin-bottom: 0.25rem; }
  .lead { font-size: 1.1rem; }
  .note { background: var(--panel); border-left: 4px solid var(--muted); padding: 0.6rem 0.9rem; margin: 1rem 0; }
  .short { background: var(--accent-bg); border-left: 4px solid var(--accent); padding: 0.6rem 0.9rem; margin: 1rem 0; }
  .short > :first-child { margin-top: 0; }
  .short > :last-child { margin-bottom: 0; }
  nav.docs > ul { list-style: none; padding: 0; margin: 0.25rem 0 0.75rem; display: grid; grid-template-columns: repeat(auto-fit, minmax(10.5rem, 1fr)); gap: 0.5rem 1.25rem; }
  nav.docs ul ul { list-style: none; padding: 0; margin: 0.1rem 0 0; }
  nav.docs ul ul li { margin: 0.1rem 0; }
  nav.docs .group { font-size: 0.85rem; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
  .next { margin-top: 2.5rem; padding-top: 1rem; border-top: 1px solid var(--line); font-weight: 600; }
  nav.docs a[aria-current="page"] { font-weight: 700; color: var(--fg); text-decoration: none; }
  nav.toc ul { padding-left: 1.25rem; margin: 0.25rem 0; }
  pre { overflow-x: auto; padding: 0.75rem; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); font-size: 0.9rem; }
  .table-wrap { overflow-x: auto; margin: 0.75rem 0; }
  .table-wrap:focus-visible { outline: 3px solid var(--focus); }
  table { border-collapse: collapse; width: 100%; font-size: 0.97rem; }
  caption { text-align: left; font-weight: 600; padding-bottom: 0.4rem; }
  th, td { border: 1px solid var(--line); padding: 0.4rem 0.5rem; text-align: left; vertical-align: top; }
  thead th { background: var(--panel); }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
  .sw { display: inline-block; width: 1.6em; height: 0.8em; border: 1px solid var(--fg); vertical-align: middle; margin-right: 0.35em; border-radius: 2px; }
  figure { margin: 1.25rem 0; padding: 0.75rem; border: 1px solid var(--line); border-radius: 6px; }
  .fig-scroll { overflow-x: auto; }
  .fig-scroll:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
  figure svg { display: block; width: 100%; height: auto; }
  figcaption { font-size: 0.95rem; color: var(--muted); margin-top: 0.5rem; }
  details { margin: 0.75rem 0; }
  summary { cursor: pointer; font-weight: 600; }
  .cite { white-space: nowrap; }
  ol.refs li { margin-bottom: 0.4rem; }
  .t { fill: var(--fg); font: 13px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .maplbl { fill: #111; stroke: #fff; stroke-width: 6px; stroke-linejoin: round; paint-order: stroke; font: 600 24px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .mapbig { font-size: 28px; font-weight: 700; }
  .mapbar { fill: #111; stroke: #fff; stroke-width: 2px; }
  .ts { fill: var(--muted); font: 11.5px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .tb { fill: var(--fg); font: 600 13px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .tk { fill: #1c1917; font: 600 12.5px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .tw { fill: #ffffff; font: 600 12.5px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .bx { fill: var(--panel); stroke: var(--line); stroke-width: 1.5; }
  .bxa { fill: var(--accent-bg); stroke: var(--accent); stroke-width: 1.5; }
  .ar { stroke: var(--muted); stroke-width: 1.6; fill: none; }
  .ard { stroke: var(--muted); stroke-width: 1.4; fill: none; stroke-dasharray: 5 4; }
  .ah { fill: var(--muted); }
  .grid { stroke: var(--line); stroke-width: 1; }
  .axis { stroke: var(--fg); stroke-width: 1.2; }
  .ln { stroke: var(--accent); stroke-width: 2.5; fill: none; }
  .ln2 { stroke: #c2410c; stroke-width: 2.5; fill: none; stroke-dasharray: 7 4; }
  .fillacc { fill: var(--accent); }
  .fig-narrow { display: none; }
  .fig-narrow .t, .fig-narrow .tb { font-size: 15.5px; }
  .fig-narrow .ts { font-size: 14px; }
  .fig-narrow .tk, .fig-narrow .tw { font-size: 14.5px; }
  @media (max-width: 37.5rem) {
    figure.has-narrow .fig-wide { display: none; }
    figure.has-narrow .fig-narrow { display: block; }
  }
  @media (max-width: 30rem) {
    body { font-size: 1rem; }
    h1 { font-size: 1.5rem; }
    th, td { padding: 0.35rem 0.4rem; }
    figure { padding: 0.25rem; }
    header, main, footer { padding-left: 0.75rem; padding-right: 0.75rem; }
  }
"""


def page(slug: str, title: str, description: str, body: str, refs: "Refs | None" = None) -> str:
    nav = nav_items(slug)
    refs_html = ""
    if refs:
        refs_html = f'<h2 id="sources">Sources</h2>\n<ol class="refs">\n{refs.html()}\n</ol>\n'
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="description" content="{escape(description)}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<title>{escape(title)} - RouteMaker</title>
<style>{CSS}{FOLD_CSS}{GLANCE_CSS}</style>
</head>
<body>
<a class="skip" href="#main">Skip to the content</a>
<header>
  <p><a class="back" href="/">Back to the map</a></p>
  <nav class="docs" aria-label="RouteMaker documentation">
  <ul>
{nav}
  </ul>
  </nav>
  <h1>{escape(title)}</h1>
</header>
<main id="main">
{fold(body + chr(10) + refs_html)}{next_link(slug)}
</main>
<footer>
  <p>Part of RouteMaker's documentation. It describes version {VERSION}. The code is
  open source under the MIT license:
  <a href="https://github.com/Macrophage87/RouteMaker">github.com/Macrophage87/RouteMaker</a>.</p>
  <p><a href="/">Back to the map</a></p>
</footer>
</body>
</html>
"""


def figure(fid: str, title: str, desc: str, w: int, h: int, inner: str, caption: str,
           narrow: tuple[int, str] | None = None) -> str:
    """A diagram. `narrow` is (height, inner) of a phone layout NARROW_W wide, drawn with arrows marked
    for f"{fid}-n" (its own marker); a narrow screen shows it instead of the wide drawing."""
    wide = f"""<div class="fig-scroll" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="fig-{fid}-t fig-{fid}-d" focusable="false" style="min-width:{min(int(w * 0.72), 600)}px">
<title id="fig-{fid}-t">{escape(title)}</title>
<desc id="fig-{fid}-d">{escape(desc)}</desc>
{marker(fid)}
{inner}
</svg>
</div>"""
    if narrow is None:
        return f"""<figure id="fig-{fid}">
{wide}
<figcaption>{caption}</figcaption>
</figure>"""
    nh, ninner = narrow
    return f"""<figure id="fig-{fid}" class="has-narrow">
{wide.replace('<div class="fig-scroll"', '<div class="fig-scroll fig-wide"', 1)}
<div class="fig-narrow">
<svg viewBox="0 0 {NARROW_W} {nh}" role="img" aria-labelledby="fig-{fid}-n-t fig-{fid}-n-d" focusable="false">
<title id="fig-{fid}-n-t">{escape(title)}</title>
<desc id="fig-{fid}-n-d">{escape(desc)}</desc>
{marker(fid + "-n")}
{ninner}
</svg>
</div>
<figcaption>{caption}</figcaption>
</figure>"""


def marker(fid: str) -> str:
    return f'<defs><marker id="ah-{fid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>'


def box(x, y, w, h, lines, cls="bx", bold_first=True, rx=6, text_cls=None, lh=16):
    """A box with centered lines; a narrow layout passes lh=NARROW_LH for its larger type."""
    out = [f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>']
    n = len(lines)
    top = y + h / 2 - (n - 1) * lh / 2 + (5.5 if lh > 16 else 4.5)
    for i, line in enumerate(lines):
        c = text_cls or ("tb" if (i == 0 and bold_first) else "ts")
        out.append(f'<text class="{c}" x="{x + w / 2}" y="{top + i * lh:.1f}" text-anchor="middle">{escape(line)}</text>')
    return "\n".join(out)


def arrow(fid, x1, y1, x2, y2, dashed=False, label=None, lx=None, ly=None):
    s = f'<path class="{"ard" if dashed else "ar"}" d="M{x1},{y1} L{x2},{y2}" marker-end="url(#ah-{fid})"/>'
    if label:
        s += f'<text class="ts" x="{lx if lx is not None else (x1 + x2) / 2}" y="{ly if ly is not None else (y1 + y2) / 2 - 4}" text-anchor="middle">{escape(label)}</text>'
    return s


def path_arrow(fid, d, dashed=False):
    return f'<path class="{"ard" if dashed else "ar"}" d="{d}" marker-end="url(#ah-{fid})"/>'


def text(x, y, s, cls="t", anchor="start"):
    return f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}">{escape(s)}</text>'


def lts_cell(x, y, w, h, level, label=None):
    fill, ink = LTS[level]
    cls = "tw" if ink == "#ffffff" else "tk"
    label = label or (f"LTS {level}" if level != 5 else "Avoid")
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="#1c1917" stroke-width="0.8"/>'
        f'<text class="{cls}" x="{x + w / 2}" y="{y + h / 2 + 4.5}" text-anchor="middle">{escape(label)}</text>'
    )


def table(caption, head, rows, num_cols=()):
    th = "".join(f'<th scope="col"{_NUM if i in num_cols else ""}>{h}</th>' for i, h in enumerate(head))
    trs = []
    for r in rows:
        tds = []
        for i, c in enumerate(r):
            if i == 0:
                tds.append(f'<th scope="row">{c}</th>')
            else:
                tds.append(f'<td{_NUM if i in num_cols else ""}>{c}</td>')
        trs.append("<tr>" + "".join(tds) + "</tr>")
    body = "\n".join(trs)
    return f"""<div class="table-wrap" tabindex="0" role="region" aria-label="{escape(caption)}">
<table>
<caption>{caption}</caption>
<thead><tr>{th}</tr></thead>
<tbody>
{body}
</tbody>
</table>
</div>"""


def swatch(level):
    return f'<span class="sw" style="background:{LTS[level][0]}" aria-hidden="true"></span>'


class Text:
    """A Sources item written out by hand rather than drawn from sources.REGISTRY; cited by `key`."""

    def __init__(self, key: str, html: str):
        self.key, self.text = key, html


class Refs:
    """A page's numbered Sources list. Each item is a sources.REGISTRY key, a tuple of keys cited
    together, or a Text. c("key") cites an item by its number, "(3)" or "(3, 7)", each number a
    link to its item ("The numbered list with parenthetical citations", the owner, 2026-12-16)."""

    def __init__(self, items: list):
        self.items = items
        self.num: dict[str, int] = {}
        for n, item in enumerate(items, 1):
            keys = [item.key] if isinstance(item, Text) else [item] if isinstance(item, str) else list(item)
            for k in keys:
                assert k not in self.num, k
                self.num[k] = n

    def c(self, *keys: str) -> str:
        links = ", ".join(f'<a href="#ref-{self.num[k]}" aria-label="Source {self.num[k]}">{self.num[k]}</a>' for k in keys)
        return f'<span class="cite">({links})</span>'

    def html(self) -> str:
        """The list's items, one <li> a line."""
        import sources

        return "\n".join(
            f'  <li id="ref-{n}">{item.text if isinstance(item, Text) else sources.cite_all(item)}</li>'
            for n, item in enumerate(self.items, 1)
        )


FOLD_CSS = """
  details.more { margin: 0.5rem 0 1rem; border: 1px solid var(--line); border-radius: 6px; }
  details.more > summary { cursor: pointer; padding: 0.55rem 0.8rem; font-weight: 600; color: var(--link); }
  details.more > summary:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
  details.more[open] > summary { border-bottom: 1px solid var(--line); }
  details.more > .more-body { padding: 0 0.8rem 0.4rem; }
"""


GLANCE_CSS = """
  .glance { background: var(--accent-bg); border: 2px solid var(--accent); border-radius: 8px; padding: 0.25rem 1rem 0.75rem; margin: 1rem 0 1.5rem; }
  .glance > h2 { border-top: 0; margin: 0.5rem 0 0.25rem; padding-top: 0; }
  .glance figure { background: var(--bg); }
  .glance ul { padding-left: 1.25rem; }
  .glance .find { margin-bottom: 0; }
  @media (max-width: 30rem) {
    .glance { padding: 0.25rem 0.5rem 0.5rem; }
    details.more > .more-body { padding: 0 0.25rem 0.4rem; }
  }
"""


# Written right after a section's <h2>, keeps the whole section open (fold leaves it unfolded).
OPEN = "<!--open-->"


def fold(html: str) -> str:
    """Each h2 section keeps its first paragraph and its first diagram in view; the rest goes in a
    <details> the reader opens ("short paragraph, the diagram, and all the rest behind an
    expandable", the owner, 2026-10-19). No script: <details> opens by itself, and a link to
    anything inside it opens it too."""
    out = []
    pos = 0
    for m in re.finditer(r'<h2 id="([^"]+)">(.*?)</h2>', html):
        if m.group(1) in ("contents-heading", "glance", "bike-transit"):
            continue
        start = m.end()
        nxt = re.search(r"<h2[\s>]|</section>|</main>", html[start:])
        end = start + (nxt.start() if nxt else len(html) - start)
        chunk = html[start:end]
        # A section that already folds its own detail (<details class="more">), or is marked
        # OPEN, is left as written.
        if '<details class="more">' in chunk or OPEN in chunk:
            continue
        keep = []
        rest = chunk
        p = re.search(r"<p[\s>].*?</p>", rest, re.S)
        if p and not rest[: p.start()].strip():
            keep.append(p.group(0))
            rest = rest[: p.start()] + rest[p.end():]
        f = re.search(r"<figure\b.*?</figure>", rest, re.S)
        if f:
            keep.append(f.group(0))
            rest = rest[: f.start()] + rest[f.end():]
        size = len(re.sub(r"<[^>]+>|\s", "", rest))
        # A section that opens with a list or a table folds whole once it is long; the heading says
        # what is inside. The sources list stays open, as citations link into it.
        if (keep and size < 120) or (not keep and (size < 400 or m.group(1) == "sources")):
            continue
        title = re.sub(r"<[^>]+>", "", m.group(2))
        label = "More" if keep else "Show"
        folded = (
            "\n" + "\n".join(keep) + "\n"
            f'<details class="more"><summary>{label}: {escape(title)}</summary>\n<div class="more-body">'
            + rest + "</div></details>\n"
        )
        out.append(html[pos:start] + folded)
        pos = end
    out.append(html[pos:])
    return "".join(out).replace(OPEN, "")
