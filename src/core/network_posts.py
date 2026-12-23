"""Network and advocacy: a second blog beside Featured routes (the owner, 2026-12-12: "the
infrastructure within the blog, but a separate blog for bike advocacy and network analysis. I'm
planning on doing something similar for the rest of the region").

A post is an analysis, such as which streets and crossings hold back a city's low-stress
network, built around maps, charts, ranked tables and data files rather than one route. Each is a
page at `/network/<slug>`: the title, its region and date, the summary, the figures at their
places, the sections, a Data list of files to download, and the byline. `/network/` lists the
published posts grouped by region (`NetworkPost.region`, a short label, so another region is
only a new label), and `/network/feed.xml` is their Atom feed.

The page frame, styles, states, notes and sign-in hint are Featured routes' (core.route_posts):
draft (instance admins only), published (listed), unlisted (link only, noindex) and withdrawn
(410). Bodies are plain text, escaped, with two marks (`_body`): a line "## X" is a subheading
and lines starting "- " a bulleted list. In bodies, the summary and a card's detour,
`[text](target)` is a link when the target is /network/... or https:// (`_inline`); elsewhere
only its text shows (`_words`). Each section has an anchor made from its heading (`section_ids`).

The headline map (the owner, 2026-12-13: "Have the headline show all the sections, but make it a
zoomable, clickable map that will take you to that particular section's info") and its ranked
places (the owner chose "map plus ranked cards", 2026-12-15). A section with a map shape
(`clean_shape`: a point or a line, small) or a short marker label is a place (`is_place`): a card
in the ranked list under the summary (`_card`), in the sections' order, with its level, chips,
trips and words, and, with a shape, a link to Google Street View there (`street_view_url`).
When any has a shape, the page names /post.js (frontend/src/post/networkPage.ts, placeCards.ts),
which draws every shape with its marker beside the list and makes each card a button: a tap on a
card or the map opens the place in a sheet or side panel and zooms the map to it. Without script
each card is a closed <details> holding the same words. The map is hidden from screen readers, as
the list says the same; the first figure under the summary, the link preview's picture, stands in
for it until it is drawn. Every other section is a closed fold after the list. A post with no
places keeps open sections and a list linking each ("In this post"), and no script.

Posts are written in the admin (core.admin NetworkPostAdmin), where figures and files are
described; their bytes come from the post's page (`upload`, an instance admin's form) or from an
assistant's one-time link (`link_upload`), as a Featured routes post's photos do. An instance
admin's assistant can also send a post through the site's connector (`write_draft`,
draft_network_post): it always lands as a draft. Figures keep only what draws them
(`clean_image`), and nothing of the reader is read or kept.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import struct
import zlib
from datetime import UTC
from html import escape
from itertools import pairwise

from django.http import HttpResponse, HttpResponseRedirect
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.html import json_script
from django.utils.text import slugify
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_safe

from . import ratelimit
from .route_posts import (
    BRAND,
    DRAFT_NOTE,
    SLUG_RE,
    UNLISTED_NOTE,
    WITHDRAWN,
    _date,
    _frame,
    _paragraphs,
    _plain,
    _respond,
    _text,
    clean_jpeg,
    is_admin,
    jpeg_size,
    missing,
)

INDEX_TITLE = "Network and advocacy"
INDEX_INTRO = "Analyses of the bike network: where it breaks, and the changes that would join it."
NONE_YET = "No posts yet."
NOT_FOUND = "There is no post at this address."
BLOG = "/network/"
DATA_HEADING = "Data"
FEED_PATH = "/network/feed.xml"
# The feed, named in the head of the index and of each post so a reader finds it from either.
FEED_LINK = (
    f'<link rel="alternate" type="application/atom+xml" title="{INDEX_TITLE}" href="{FEED_PATH}">'
)

# Figures: maps and charts, PNG or JPEG. A file is at most IMAGE_MAX_BYTES and FILE_MAX_BYTES;
# both fit the 5 MiB the edges let /network/ carry (Caddyfile, the beta's nginx) and Django reads.
IMAGE_MAX_BYTES = 4 * 1000 * 1000
IMAGE_MAX_EDGE = 8000
FILE_MAX_BYTES = 5 * 1000 * 1000
SECTIONS_MAX = 20
FIGURES_MAX = 20
FILES_MAX = 10
ALT_MAX, CAPTION_MAX = 300, 300
# A section's map shape: a point, a line or several lines, of at most SHAPE_POINTS_MAX positions
# (a stretch simplified to a few dozen is plenty), and its marker's label on the headline map.
SHAPE_TYPES = ("Point", "LineString", "MultiLineString")
SHAPE_POINTS_MAX = 500
MARKER_MAX = 3
# A place's card (`_card`): its level in plain words ("Very busy"), shown as given, up to CHIPS_MAX
# short facts ("4 lanes", "25 mph"), the trips a fix gains ("+423 trips") and a detour line.
LEVEL_MAX, TRIPS_MAX, DETOUR_MAX = 24, 24, 160
CHIPS_MAX, CHIP_MAX = 6, 24
CONTENTS_HEADING = "In this post"
# A figure with a view of its data (`_figure`): the switch between the live view and the picture.
VIEW_SWITCH, VIEW_LIVE, VIEW_IMAGE = "Show the figure as", "Interactive", "Image"
PLACES_HEADING = "The places, ranked"
DETOUR_LABEL = "Nearest calm detour:"
# A place's Street View link (`street_view_url`, `_card`): Google's documented Maps URLs form.
STREET_VIEW = "https://www.google.com/maps/@?api=1&map_action=pano"
STREET_VIEW_TEXT = "Street View"
# Ids the page itself uses, which a section's anchor never takes.
PAGE_IDS = frozenset(
    {
        "overview",
        "network-map",
        "network-data",
        "contents-h",
        "places-h",
        "data-h",
        "admin-h",
        "place-panel",
        "place-panel-h",
    }
)
KEY_RE = re.compile(r"[0-9a-f]{16}")
IMAGE_TYPES = {"png": "image/png", "jpeg": "image/jpeg"}
IMAGE_ENDINGS = {"png": "png", "jpeg": "jpg"}
# A data file's type, from its name's ending; what an upload may say it is.
FILE_TYPES = {
    "csv": ("text/csv; charset=utf-8", "CSV", {"text/csv", "text/plain", "application/csv"}),
    "geojson": ("application/geo+json", "GeoJSON", {"application/geo+json", "application/json"}),
    "json": ("application/json", "JSON", {"application/json"}),
}
# Characters XML 1.0 does not allow, which the feed leaves out of the text it quotes.
XML_INVALID_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
FILE_NAME_RE = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*\.(csv|geojson|json)")
# An assistant sends a described figure's or file's bytes to its own link: signed for that one
# item, good for LINK_SECONDS, used once, while the post is a draft (as route_posts' photos).
LINK_SALT = "core.network_posts.upload-link"
LINK_SECONDS = 24 * 3600
NOT_A_DRAFT = "That post is no longer a draft: change it in the admin."
SLUG_TAKEN = "A draft already has that slug: send replace to rewrite it, or another slug."

STYLE = (
    ".meta{color:var(--muted);margin:.25rem 0 1rem}"
    ".photo a{display:block}"
    ".data{padding-left:1.25rem}.data li{margin:.25rem 0}"
    ".card img{object-position:center}"
    ".region{margin-top:2rem}.card h3{margin:0;font-size:1.1rem;color:var(--accent)}"
    ".admin form{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.5rem 0}"
    ".admin input{font:inherit;min-height:44px}"
    # The headline map (frontend/src/post/networkPage.ts) and the ranked places beside it.
    ":root{--gain:#15803d}"
    "@media (prefers-color-scheme:dark){:root:not(.theme-light){--gain:#4ade80}}"
    ":root.theme-dark{--gain:#4ade80}"
    ".network-map{height:min(40vh,24rem);margin:1rem 0 .5rem;border-radius:8px;overflow:hidden;"
    "background:var(--card)}.network-map[hidden]{display:none}"
    ".network-map.map-ready~.lead{display:none}"
    ".mark{display:inline-grid;place-items:center;flex:none;min-width:1.75rem;height:1.75rem;"
    "padding:0 .35rem;margin-right:.5rem;border-radius:999px;background:var(--ink);"
    "color:var(--bg);font-size:.95rem;font-weight:700;line-height:1}"
    ".network-mark{min-width:30px;height:30px;margin:0;border:2px solid #fff;background:#1f2933;"
    "color:#fff;text-decoration:none;cursor:pointer;box-shadow:0 1px 4px #0006}"
    ".network-mark.selected{background:#c2410c;transform:scale(1.2)}"
    ".zoomed-out .network-mark.point:not(.selected){display:none}"
    ".contents ol{list-style:none;padding:0;margin:.25rem 0}.contents li{margin:.15rem 0}"
    ".contents a{display:inline-flex;align-items:center;min-height:44px}"
    ".contents h2{margin-top:1rem}"
    ".places h2{margin:1rem 0 .5rem}"
    ".place-list{list-style:none;padding:0;margin:0;display:grid;gap:.5rem}"
    ".place-btn{display:flex;align-items:flex-start;gap:.75rem;width:100%;min-height:44px;"
    "padding:.75rem;border:1px solid var(--rule);border-radius:10px;background:var(--card);"
    "color:var(--ink);font:inherit;text-align:left;cursor:pointer;list-style:none}"
    ".place-btn::-webkit-details-marker{display:none}"
    '.place-btn[aria-expanded="true"],details[open]>.place-btn{border-color:var(--accent);'
    "box-shadow:inset 0 0 0 1px var(--accent)}"
    ".place-btn:focus-visible{outline:3px solid var(--accent);outline-offset:2px}"
    ".place-btn .mark{margin:0}"
    ".place-main{flex:1;min-width:0;display:grid;gap:.35rem}"
    ".place-title{font-weight:700;line-height:1.3}"
    ".facts{display:flex;flex-wrap:wrap;gap:.3rem}"
    ".fact{padding:0 .5rem;border:1px solid var(--rule);border-radius:999px;font-size:.9rem}"
    ".fact.level{border-color:transparent;background:var(--badge);color:var(--badge-ink);"
    "font-weight:700}"
    ".trips{flex:none;font-weight:700;color:var(--gain);white-space:nowrap}"
    ".place-body{padding:.25rem .75rem .5rem}"
    ".street-view{display:inline-flex;align-items:center;min-height:44px;font-weight:700}"
    ".detour{margin:.75rem 0;padding:.35rem .75rem;border-left:4px solid var(--gain);"
    "background:var(--card)}"
    ".post-fold>summary{display:list-item;min-height:44px;margin:.5rem 0;padding:.4rem 0}"
    ".post-fold>summary h2{display:inline;margin:0 0 0 .35rem;font-size:1.15rem}"
    # The opened place: a sheet over the page's lower part on a phone, beside the map on a desk.
    ".place-panel{position:fixed;left:0;right:0;bottom:0;z-index:20;max-height:60vh;"
    "overflow:auto;overscroll-behavior:contain;padding:1rem 1rem 0;background:var(--bg);"
    "border-top:1px solid var(--rule);border-radius:16px 16px 0 0;box-shadow:0 -4px 24px #0005}"
    ".place-panel[hidden]{display:none}"
    # The sheet covers the page's lower 60vh: a link or button focused under it scrolls up clear
    # of it (WCAG 2.4.11, focus not obscured). Beside the map on a desk, nothing is covered.
    "html:has(.network-layout.open){scroll-padding-bottom:62vh}"
    ".panel-head{display:flex;align-items:flex-start;gap:.5rem}"
    ".panel-head h2{flex:1;margin:.1rem 0 0;font-size:1.2rem;line-height:1.3}"
    ".panel-head h2:focus{outline:none}"
    ".panel-head h2:focus-visible{outline:3px solid var(--accent)}"
    ".panel-close{flex:none;width:44px;height:44px;border:1px solid var(--rule);"
    "border-radius:999px;"
    "background:var(--card);color:var(--ink);font:inherit;font-size:1.2rem;cursor:pointer}"
    ".panel-facts{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem;margin:.5rem 0}"
    ".panel-nav{position:sticky;bottom:0;display:grid;grid-template-columns:1fr auto 1fr;"
    "align-items:center;gap:.5rem;padding:.5rem 0 .75rem;background:var(--bg)}"
    ".panel-nav button{min-height:44px;border:2px solid var(--accent);border-radius:8px;"
    "background:var(--bg);color:var(--accent);font:inherit;font-weight:700;cursor:pointer}"
    ".panel-nav button:disabled{opacity:.45;cursor:default}"
    ".panel-nav>span{color:var(--muted);font-size:.95rem}"
    # A figure's live view (frontend/src/post/figureView.ts) and its Image / Interactive switch.
    ".view-switch{display:inline-flex;gap:2px;margin:0 0 .5rem;padding:2px;"
    "border:1px solid var(--rule);border-radius:999px}"
    ".view-switch button{min-height:44px;padding:0 1rem;border:0;border-radius:999px;"
    "background:transparent;color:var(--ink);font:inherit;cursor:pointer}"
    '.view-switch button[aria-pressed="true"]{background:var(--accent);color:var(--bg);'
    "font-weight:700}.view-switch button:focus-visible{outline:3px solid var(--accent);"
    "outline-offset:2px}.view-switch[hidden],.figure-view[hidden],.live a[hidden]{display:none}"
    ".figure-map{height:min(60vh,26rem);border-radius:8px;overflow:hidden;background:var(--card)}"
    ".figure-bars svg{display:block;width:100%;height:auto}.figure-bars text{fill:var(--ink)}"
    ".figure-bars .bar{cursor:pointer}.figure-bars .bar:focus{outline:none}"
    ".figure-bars .bar:focus-visible rect:not(.hit),.figure-bars .bar:hover rect:not(.hit),"
    ".figure-bars .bar.on rect:not(.hit){stroke:var(--ink);stroke-width:2}"
    # A row with no bars still shows the keyboard's focus.
    ".figure-bars .bar:focus-visible rect.hit{stroke:var(--ink);stroke-width:2}"
    ".figure-legend{display:flex;flex-wrap:wrap;gap:.25rem .9rem;margin:.4rem 0;padding:0;"
    "list-style:none;font-size:.9rem}"
    ".swatch{display:inline-block;width:.9rem;height:.9rem;margin-right:.35rem;"
    "border-radius:3px;vertical-align:-2px}"
    ".figure-tip{min-height:1.5rem;margin:.35rem 0;padding:.35rem .6rem;"
    "border-left:4px solid var(--accent);background:var(--card)}"
    ".figure-numbers{margin:.35rem 0;font-size:.9rem}.figure-numbers summary{padding:.6rem 0;"
    "cursor:pointer}.figure-numbers ul{margin:0;padding-left:1.2rem}"
    "@media (min-width:64rem){main:has(.network-layout){max-width:76rem}"
    "article:has(.network-layout)>:not(.network-layout){max-width:46rem}"
    ".network-layout{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:1.5rem;"
    "align-items:start}.map-side{position:sticky;top:1rem}"
    ".network-map{height:calc(100vh - 2rem);max-height:44rem;margin:0}"
    ".network-layout.open .places{display:none}"
    ".place-panel{position:sticky;top:1rem;grid-column:2;grid-row:1;z-index:auto;"
    "max-height:calc(100vh - 2rem);border:1px solid var(--rule);border-radius:12px;"
    "box-shadow:none}html:has(.network-layout.open){scroll-padding-bottom:auto}}"
)


# ---- Figures and files ----

# What a PNG keeps: the chunks that draw it, and colour chunks that hold no words. Text, time,
# Exif, physical size, ICC profiles (a profile carries a description) and private chunks go.
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_KEPT = frozenset({b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"sRGB", b"cHRM"})


def clean_png(data: bytes) -> tuple[bytes, tuple[int, int]] | None:
    """The PNG with only PNG_KEPT chunks, and its (width, height); None when it is not one whole
    PNG (its signature, IHDR first, every chunk's length and CRC, an IDAT, IEND last)."""
    if not data.startswith(PNG_SIGNATURE):
        return None
    out, i, n, size, drawn = [PNG_SIGNATURE], len(PNG_SIGNATURE), len(data), None, False
    while i + 12 <= n:
        length = int.from_bytes(data[i : i + 4], "big")
        kind = data[i + 4 : i + 8]
        end = i + 12 + length
        if end > n or zlib.crc32(data[i + 4 : end - 4]) != int.from_bytes(
            data[end - 4 : end], "big"
        ):
            return None
        if size is None:
            if kind != b"IHDR" or length != 13:
                return None
            size = struct.unpack(">II", data[i + 8 : i + 16])
        drawn = drawn or kind == b"IDAT"
        if kind in PNG_KEPT:
            out.append(data[i:end])
        i = end
        if kind == b"IEND":
            return (b"".join(out), size) if drawn and i == n else None
    return None


def clean_image(data: bytes) -> tuple[bytes, str, tuple[int, int]] | None:
    """(cleaned bytes, kind, (width, height)) of a PNG or JPEG figure within the caps, else
    None. A JPEG keeps only what draws it (route_posts.clean_jpeg): no Exif, XMP or comment."""
    if not 0 < len(data) <= IMAGE_MAX_BYTES:
        return None
    if data.startswith(PNG_SIGNATURE):
        cleaned = clean_png(data)
        made = (cleaned[0], "png", cleaned[1]) if cleaned else None
    else:
        image = clean_jpeg(data)
        size = jpeg_size(image) if image else None
        made = (image, "jpeg", size) if size else None
    if made is None or not all(0 < side <= IMAGE_MAX_EDGE for side in made[2]):
        return None
    return made


def file_name_problem(name: str) -> str | None:
    if not isinstance(name, str) or len(name) > 80 or not FILE_NAME_RE.fullmatch(name):
        return 'name: lower-case letters, digits, "-", "_" and ".", ending .csv, .geojson or .json.'
    return None


def file_kind(name: str) -> str:
    return name.rsplit(".", 1)[-1]


def check_file(name: str, data: bytes) -> str | None:
    """Why `data` cannot be the file `name`, or None: within FILE_MAX_BYTES, UTF-8 text, and for
    .json and .geojson a JSON document (GeoJSON's an object with a type)."""
    if not 0 < len(data) <= FILE_MAX_BYTES:
        return f"Send the file, at most {FILE_MAX_BYTES // 1000 // 1000} MB."
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "Send the file as UTF-8 text."
    if "\x00" in text:
        return "Send the file as UTF-8 text."
    kind = file_kind(name)
    if kind in ("json", "geojson"):
        try:
            doc = json.loads(text)
        except ValueError:
            return "That is not JSON."
        if kind == "geojson" and not (isinstance(doc, dict) and isinstance(doc.get("type"), str)):
            return "That is not GeoJSON: an object with a type."
    return None


def figure_path(post, figure) -> str:
    return f"/network/{post.slug}/figures/{figure.key}.{IMAGE_ENDINGS[figure.kind]}"


def file_path(post, item) -> str:
    return f"/network/{post.slug}/files/{item.name}"


def link_token(item) -> str:
    """The signed part of a described figure's or file's upload link (`link_upload`)."""
    from django.core import signing

    from .models import NetworkPostFigure

    what = "figure" if isinstance(item, NetworkPostFigure) else "file"
    return signing.dumps([item.post_id, what, item.pk], salt=LINK_SALT)


def link_path(post, item) -> str:
    from .models import NetworkPostFigure

    what = "figures" if isinstance(item, NetworkPostFigure) else "files"
    return f"/network/{post.slug}/{what}/send/{link_token(item)}"


def keep_figure(figure, cleaned: bytes, kind: str, size, *, only_if=None) -> bool:
    """Give the figure its picture; with `only_if` (a query for it), only while it still matches,
    as one UPDATE. Whether it was kept."""
    figure.image, figure.kind = cleaned, kind
    figure.key = hashlib.sha256(cleaned).hexdigest()[:16]
    figure.width, figure.height = size
    fields = ("image", "kind", "key", "width", "height")
    if only_if is None:
        figure.save(update_fields=fields)
        return True
    return bool(only_if.update(**{f: getattr(figure, f) for f in fields}))


def keep_file(item, data: bytes, *, only_if=None) -> bool:
    item.data, item.size = data, len(data)
    if only_if is None:
        item.save(update_fields=("data", "size"))
        return True
    return bool(only_if.update(data=data, size=len(data)))


# ---- Sections: words, anchors and map shapes ----


# An inline link (`_inline`): `[text](target)`, the target a post's path (/network/<slug>, an
# #anchor allowed) or an https:// address, with at most one level of balanced parentheses (as
# Wikipedia's Foo_(bar)); any other is left as typed.
LINK_RE = re.compile(
    r"\[([^\[\]\n]+)\]"
    r"\((/network/[a-z0-9-]*(?:#[a-z0-9-]+)?|https://(?:[^\s()]|\([^\s()]*\))+)\)"
)


def _inline(text: str) -> str:
    """A line of plain text as HTML, escaped, with its `[text](target)` links (LINK_RE); a link
    off the site gets rel="noopener"."""
    out, at = [], 0
    for m in LINK_RE.finditer(text):
        words, target = m.groups()
        rel = ' rel="noopener"' if target.startswith("https://") else ""
        out.append(escape(text[at : m.start()]))
        out.append(f'<a href="{escape(target)}"{rel}>{escape(words)}</a>')
        at = m.end()
    return "".join(out) + escape(text[at:])


def _words(text: str) -> str:
    """Plain text with each `[text](target)` link (LINK_RE) as its text alone."""
    return LINK_RE.sub(r"\1", text)


def _body(text: str) -> str:
    """A section's plain text as HTML, escaped: a blank line ends a paragraph, a line "## X" is a
    subheading (h3, under the section's h2), lines starting "- " make a bulleted list, and any
    other single line break stays; `[text](target)` is a link (`_inline`)."""
    out: list[str] = []
    para: list[str] = []
    items: list[str] = []

    def end_para() -> None:
        if para:
            out.append("<p>" + "<br>".join(_inline(line) for line in para) + "</p>")
            para.clear()

    def end_list() -> None:
        if items:
            out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line.startswith("## ") and line[3:].strip():
            end_para()
            end_list()
            out.append(f"<h3>{_inline(line[3:].strip())}</h3>")
        elif line.startswith("- ") and line[2:].strip():
            end_para()
            items.append(line[2:].strip())
        elif line:
            end_list()
            para.append(line)
        else:
            end_para()
            end_list()
    end_para()
    end_list()
    return "".join(out)


def section_ids(sections) -> list[str]:
    """Each section's anchor, from its heading ("Calvert St NW bridge" is calvert-st-nw-bridge):
    stable while the heading stays, never one the page uses, and each once."""
    seen = set(PAGE_IDS)
    out = []
    for n, section in enumerate(sections, 1):
        base = slugify(section.heading) or f"section-{n}"
        anchor, k = base, 2
        while anchor in seen:
            anchor, k = f"{base}-{k}", k + 1
        seen.add(anchor)
        out.append(anchor)
    return out


def _position(raw) -> list[float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) not in (2, 3):
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in raw):
        return None
    try:
        lon, lat = float(raw[0]), float(raw[1])
    except OverflowError:  # an integer past a float's range
        return None
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):  # NaN fails both
        return None
    return [round(lon, 6), round(lat, 6)]


def _line(raw) -> list[list[float]] | None:
    if not isinstance(raw, list) or len(raw) < 2:
        return None
    points = [_position(p) for p in raw]
    return None if any(p is None for p in points) else points


def clean_shape(raw) -> tuple[dict | None, str | None]:
    """A section's map shape as GeoJSON geometry kept to its type and coordinates (lon, lat,
    rounded to 6 places, a height dropped), or why not: a Point, a LineString or a
    MultiLineString of at most SHAPE_POINTS_MAX positions in all."""
    if raw is None:
        return None, None
    why = (
        "shape: a GeoJSON Point, LineString or MultiLineString in longitude and latitude, at"
        f" most {SHAPE_POINTS_MAX} positions."
    )
    if not isinstance(raw, dict) or raw.get("type") not in SHAPE_TYPES:
        return None, why
    kind, coords = raw["type"], raw.get("coordinates")
    if kind == "Point":
        point = _position(coords)
        return ({"type": kind, "coordinates": point}, None) if point else (None, why)
    lines = [coords] if kind == "LineString" else coords
    if not isinstance(lines, list) or not lines:
        return None, why
    if sum(len(line) if isinstance(line, list) else 0 for line in lines) > SHAPE_POINTS_MAX:
        return None, why
    made = [_line(line) for line in lines]
    if any(line is None for line in made):
        return None, why
    return {"type": kind, "coordinates": made[0] if kind == "LineString" else made}, None


def clean_chips(raw) -> tuple[list[str], str | None]:
    """A card's chips: at most CHIPS_MAX strings of 1 to CHIP_MAX characters, trimmed, or why
    not. None is none."""
    if raw is None:
        return [], None
    why = f"chips: a list of at most {CHIPS_MAX} short texts, each at most {CHIP_MAX} characters."
    if not isinstance(raw, list) or len(raw) > CHIPS_MAX:
        return [], why
    out = []
    for chip in raw:
        if not isinstance(chip, str) or not chip.strip() or len(chip.strip()) > CHIP_MAX:
            return [], why
        out.append(chip.strip())
    return out, None


# ---- A figure's interactive view ----

# A figure may name one of the post's data files and a view of it (`clean_view`): the page then
# draws it live (frontend/src/post/figureView.ts) with an Image / Interactive switch, and the
# picture stays as the fallback and the Image choice. "areas" and "points" read a GeoJSON
# FeatureCollection (.geojson or .json); "bars" a table (.csv with a header row, or .json, a list
# of objects). The caps below are our default (unmeasured): enough for a legend a phone can show.
VIEW_KINDS = {"areas": ("geojson", "json"), "points": ("geojson", "json"), "bars": ("csv", "json")}
VIEW_BINS_MAX = 8
VIEW_SERIES_MAX = 8
VIEW_EXTRA_MAX = 4
VIEW_NAME_MAX = 40
VIEW_LABEL_MAX = 40
VIEW_UNIT_MAX = 16
HEX_RE = re.compile(r"#[0-9a-fA-F]{6}")


def _property(spec: dict, key: str, *, required: bool) -> tuple[str | None, str | None]:
    value = spec.get(key)
    if value is None and not required:
        return None, None
    if not isinstance(value, str) or not value.strip() or len(value) > VIEW_NAME_MAX:
        return None, f"view: {key} is a property's name, at most {VIEW_NAME_MAX} characters."
    return value, None


def _labels(raw, n: int, key: str) -> tuple[list[str] | None, str | None]:
    if raw is None:
        return None, None
    if (
        not isinstance(raw, list)
        or len(raw) != n
        or not all(isinstance(v, str) and 0 < len(v.strip()) <= VIEW_LABEL_MAX for v in raw)
    ):
        return None, f"view: {key}, one short text for each, at most {VIEW_LABEL_MAX} characters."
    return [v.strip() for v in raw], None


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def clean_view(raw, data_file: str) -> tuple[dict | None, str | None]:
    """A figure's view of its data file kept to what draws it, or why not. With neither, none.

    areas, points: `value` (a numeric property) colored by `bins` (ascending lower edges, at most
    VIEW_BINS_MAX: a value takes the color of the last edge it reaches, below the first the
    first's) and `colors` (#rrggbb, one per bin), `name` (the property a tap shows first),
    optionally `labels` (the legend's words, one per bin), `extra` (up to VIEW_EXTRA_MAX more
    properties a tap shows) and `unit`; points also `size`, a numeric property sizing each dot.
    bars: `category` (the column naming each row) and `series` ([{key, label, color}], at most
    VIEW_SERIES_MAX), optionally `unit`."""
    if raw is None and not data_file:
        return None, None
    if not data_file or raw is None:
        return None, "A figure's data_file and view come together."
    problem = file_name_problem(data_file)
    if problem:
        return None, f"data_file: {problem.removeprefix('name: ')}"
    if not isinstance(raw, dict) or raw.get("kind") not in VIEW_KINDS:
        return None, "view: kind is areas, points or bars."
    kind = raw["kind"]
    if file_kind(data_file) not in VIEW_KINDS[kind]:
        endings = " or ".join(f".{e}" for e in VIEW_KINDS[kind])
        return None, f"view: {kind} reads a {endings} file."
    out: dict = {"kind": kind}
    unit = raw.get("unit")
    if unit is not None:
        if not isinstance(unit, str) or len(unit.strip()) > VIEW_UNIT_MAX:
            return None, f"view: unit, at most {VIEW_UNIT_MAX} characters."
        if unit.strip():
            out["unit"] = unit.strip()
    if kind == "bars":
        out["category"], problem = _property(raw, "category", required=True)
        if problem:
            return None, problem
        series = raw.get("series")
        if not isinstance(series, list) or not 0 < len(series) <= VIEW_SERIES_MAX:
            return None, f"view: series, a list of 1 to {VIEW_SERIES_MAX}."
        out["series"] = []
        for n, item in enumerate(series, 1):
            if not isinstance(item, dict):
                return None, f"view: series {n}, an object."
            key, problem = _property(item, "key", required=True)
            label = item.get("label", key)
            color = item.get("color")
            if problem:
                return None, f"view: series {n}, key is a column's name."
            if not isinstance(label, str) or not 0 < len(label.strip()) <= VIEW_LABEL_MAX:
                return None, f"view: series {n}, label at most {VIEW_LABEL_MAX} characters."
            if not isinstance(color, str) or not HEX_RE.fullmatch(color):
                return None, f'view: series {n}, color as "#rrggbb".'
            out["series"].append({"key": key, "label": label.strip(), "color": color.lower()})
        return out, None
    for key in ("name", "value"):
        out[key], problem = _property(raw, key, required=True)
        if problem:
            return None, problem
    if kind == "points":
        size, problem = _property(raw, "size", required=False)
        if problem:
            return None, problem
        if size:
            out["size"] = size
    bins, colors = raw.get("bins"), raw.get("colors")
    if (
        not isinstance(bins, list)
        or not 0 < len(bins) <= VIEW_BINS_MAX
        or not all(_number(v) for v in bins)
        or any(b <= a for a, b in pairwise(bins))
    ):
        return None, f"view: bins, 1 to {VIEW_BINS_MAX} numbers, ascending."
    if (
        not isinstance(colors, list)
        or len(colors) != len(bins)
        or not all(isinstance(c, str) and HEX_RE.fullmatch(c) for c in colors)
    ):
        return None, 'view: colors, one "#rrggbb" for each bin.'
    out["bins"], out["colors"] = bins, [c.lower() for c in colors]
    labels, problem = _labels(raw.get("labels"), len(bins), "labels")
    if problem:
        return None, problem
    if labels:
        out["labels"] = labels
    extra = raw.get("extra")
    if extra is not None:
        if (
            not isinstance(extra, list)
            or len(extra) > VIEW_EXTRA_MAX
            or not all(isinstance(e, str) and 0 < len(e) <= VIEW_NAME_MAX for e in extra)
        ):
            return None, f"view: extra, at most {VIEW_EXTRA_MAX} properties' names."
        if extra:
            out["extra"] = extra
    return out, None


def is_place(section) -> bool:
    """Whether a section is about a place (a marker or a shape): a card in the ranked list."""
    return bool(section.marker or section.shape)


def _midway(shape: dict) -> tuple[list[float], tuple[list[float], list[float]] | None]:
    """A point's own place, or halfway along a shape's longest line with the step it falls on (at
    a corner, the step after it). Lengths are on the ground: a degree of longitude is shortened by
    the cosine of the line's latitude."""
    if shape["type"] == "Point":
        return shape["coordinates"], None
    lines = [shape["coordinates"]] if shape["type"] == "LineString" else shape["coordinates"]

    def steps(line):
        wide = math.cos(math.radians(sum(p[1] for p in line) / len(line)))
        return [math.hypot((b[0] - a[0]) * wide, b[1] - a[1]) for a, b in pairwise(line)]

    line = max(lines, key=lambda one: sum(steps(one)))
    left, last = sum(steps(line)) / 2, None
    for (a, b), step in zip(pairwise(line), steps(line), strict=True):
        if step > left:
            t = left / step
            return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], (a, b)
        left -= step
        last = (a, b) if step > 0 else last
    # Rounding left halfway at the very end, or a line of one place repeated.
    return (last[1], last) if last else (line[0], None)


def marker_at(shape: dict) -> list[float]:
    """Where a shape's marker sits: a point's own place, else halfway along its longest line."""
    at, _ = _midway(shape)
    return [round(at[0], 6), round(at[1], 6)]


def street_view_url(shape: dict) -> str:
    """Google Street View at a place (Google's Maps URLs, map_action=pano): at a point, or where
    its marker sits on a line (`marker_at`), looking along the line there. Only the shape goes
    in it."""
    (lon, lat), step = _midway(shape)
    url = f"{STREET_VIEW}&viewpoint={lat:.5f},{lon:.5f}"
    if step:
        (lon1, lat1), (lon2, lat2) = (map(math.radians, p) for p in step)
        bearing = math.degrees(
            math.atan2(
                math.sin(lon2 - lon1) * math.cos(lat2),
                math.cos(lat1) * math.sin(lat2)
                - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1),
            )
        )
        url += f"&heading={round(bearing) % 360}"
    return url


def map_data(sections, ids) -> dict | None:
    """What the headline map draws (frontend/src/post/networkPage.ts): each section with a shape,
    its anchor, heading, marker and the marker's place; None when no section has one."""
    shown = [
        {
            "id": anchor,
            "heading": s.heading,
            "marker": s.marker,
            "at": marker_at(s.shape),
            "shape": s.shape,
        }
        for s, anchor in zip(sections, ids, strict=True)
        if s.shape
    ]
    return {"sections": shown} if shown else None


# ---- Drafts sent by an assistant ----


def _items(raw, label: str, most: int, fields) -> tuple[list[dict], str | None]:
    """A list of objects with string `fields` ((key, limit, required)), or why not."""
    if raw is None:
        return [], None
    if not isinstance(raw, list) or len(raw) > most:
        return [], f"{label}s: a list of at most {most}."
    out = []
    for n, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            return [], f"{label} {n}: an object."
        values = {}
        for key, limit, required in fields:
            values[key], problem = _text(item, key, limit, required=required)
            if problem:
                return [], f"{label} {n}, {problem}"
        out.append(values)
    return out, None


def write_draft(author, fields: dict):
    """Make or rewrite a draft post from what an assistant sent: (post, None) or (None, why).

    `fields`: slug, title, summary, region, and optionally byline, sections ([{heading, body,
    shape, marker, level, chips, trips, detour}]: `clean_shape`, a label of at most MARKER_MAX
    characters, a place card's short texts and `clean_chips`), figures ([{place, alt_text,
    caption, data_file, view}]: `clean_view`, data_file one of the post's files) and files
    ([{name, title}]), each waiting for its bytes, and replace (true to rewrite the draft at the
    slug: sections are replaced; figures and files still waiting are described again, those with
    their bytes stay, unless drop_figures is true too, which deletes every figure first so each
    can be sent again at a new place)."""
    from django.db import IntegrityError, transaction

    from .audit import record
    from .models import NetworkPost, NetworkPostFigure, NetworkPostFile, NetworkPostSection

    if not getattr(author, "is_instance_admin", False):
        return None, "Only an instance admin can write Network and advocacy posts."
    if not isinstance(fields, dict):
        return None, "Send the post as an object."
    values = {}
    for key, limit, required, default in (
        ("slug", 80, True, ""),
        ("title", 120, True, ""),
        ("summary", 0, True, ""),
        ("region", 60, True, ""),
        ("byline", 60, False, "RouteMaker"),
    ):
        values[key], problem = _text(fields, key, limit, required=required, default=default)
        if problem:
            return None, problem
    values["byline"] = values["byline"] or "RouteMaker"
    slug = values.pop("slug")
    if not SLUG_RE.fullmatch(slug):
        return None, "slug: lower-case letters, digits and hyphens."
    sections, problem = _items(
        fields.get("sections"),
        "section",
        SECTIONS_MAX,
        (
            ("heading", 120, True),
            ("body", 0, False),
            ("marker", MARKER_MAX, False),
            ("level", LEVEL_MAX, False),
            ("trips", TRIPS_MAX, False),
            ("detour", DETOUR_MAX, False),
        ),
    )
    if problem:
        return None, problem
    for n, (item, raw) in enumerate(zip(sections, fields.get("sections") or [], strict=True), 1):
        item["shape"], problem = clean_shape(raw.get("shape"))
        if not problem:
            item["chips"], problem = clean_chips(raw.get("chips"))
        if problem:
            return None, f"section {n}, {problem}"
    drop_figures = fields.get("drop_figures") is True
    figures, problem = _items(
        fields.get("figures"),
        "figure",
        FIGURES_MAX,
        (("alt_text", ALT_MAX, True), ("caption", CAPTION_MAX, False)),
    )
    if problem:
        return None, problem
    for n, (item, raw) in enumerate(zip(figures, fields.get("figures") or [], strict=True), 1):
        place = raw.get("place", 0)
        if not isinstance(place, int) or isinstance(place, bool) or not 0 <= place <= len(sections):
            return None, f"figure {n}: place is 0 (under the summary) or 1 to {len(sections)}."
        item["place"] = place
        data_file = raw.get("data_file") or ""
        if not isinstance(data_file, str):
            return None, f"figure {n}, data_file: a file's name."
        item["view"], problem = clean_view(raw.get("view"), data_file)
        if problem:
            return None, f"figure {n}, {problem}"
        item["data_file"] = data_file if item["view"] else ""
    files, problem = _items(
        fields.get("files"), "file", FILES_MAX, (("name", 80, True), ("title", 120, False))
    )
    if problem:
        return None, problem
    for n, item in enumerate(files, 1):
        problem = file_name_problem(item["name"])
        if problem:
            return None, f"file {n}, {problem}"
    if len({item["name"] for item in files}) != len(files):
        return None, "files: each name once."
    with transaction.atomic():
        post = NetworkPost.objects.select_for_update().filter(slug=slug).first()
        if post is not None and post.status != NetworkPost.Status.DRAFT:
            return None, NOT_A_DRAFT
        if post is not None and fields.get("replace") is not True:
            return None, SLUG_TAKEN
        # drop_figures deletes them only once every check below has passed.
        kept_figures = (
            post.figures.filter(image__isnull=False).count() if post and not drop_figures else 0
        )
        if fields.get("figures") is not None and kept_figures + len(figures) > FIGURES_MAX:
            return None, f"A post has at most {FIGURES_MAX} figures; this one has {kept_figures}."
        kept_files = set(
            post.files.filter(data__isnull=False).values_list("name", flat=True) if post else ()
        )
        if fields.get("files") is not None:
            if len(kept_files) + len(files) > FILES_MAX:
                return (
                    None,
                    f"A post has at most {FILES_MAX} files; this one has {len(kept_files)}.",
                )
            for item in files:
                if item["name"] in kept_files:
                    return None, (
                        f"{item['name']} already has its data: leave it out to keep it, or"
                        " delete it in the admin to send it again."
                    )
        named = {item["name"] for item in files} | kept_files
        if fields.get("files") is None and post is not None:
            named = set(post.files.values_list("name", flat=True))
        for n, item in enumerate(figures, 1):
            if item["data_file"] and item["data_file"] not in named:
                return None, f"figure {n}, data_file: {item['data_file']} is not one of the files."
        made = post is None
        if made:
            post = NetworkPost(slug=slug, author=author, status=NetworkPost.Status.DRAFT)
        for key, value in values.items():
            setattr(post, key, value)
        if made:
            # Two first drafts for one slug at once: the row lock above finds nothing for
            # either, and the second insert meets the first's unique slug.
            try:
                with transaction.atomic():
                    post.save()
            except IntegrityError:
                return None, SLUG_TAKEN
        else:
            post.save()
        post.sections.all().delete()
        NetworkPostSection.objects.bulk_create(
            NetworkPostSection(post=post, position=n, **item) for n, item in enumerate(sections, 1)
        )
        if drop_figures:
            post.figures.all().delete()
        if fields.get("figures") is not None:
            post.figures.filter(image__isnull=True).delete()
            NetworkPostFigure.objects.bulk_create(
                NetworkPostFigure(post=post, position=kept_figures + n, **item)
                for n, item in enumerate(figures, 1)
            )
        if fields.get("files") is not None:
            post.files.filter(data__isnull=True).delete()
            NetworkPostFile.objects.bulk_create(
                NetworkPostFile(post=post, position=len(kept_files) + n, **item)
                for n, item in enumerate(files, 1)
            )
        record(
            author,
            "network_post.draft",
            "NetworkPost",
            post.pk,
            "allowed",
            "made by an assistant" if made else "rewritten by an assistant",
        )
    return post, None


# ---- Who may see what ----


def visible(post, request) -> bool:
    from .models import NetworkPost

    if post.status in (NetworkPost.Status.PUBLISHED, NetworkPost.Status.UNLISTED):
        return True
    return post.status == NetworkPost.Status.DRAFT and is_admin(request)


def _shown(post) -> bool:
    return post.status in ("published", "unlisted")


def _post(slug: str):
    from .models import NetworkPost

    return NetworkPost.objects.filter(slug=slug).first()


def listed():
    from .models import NetworkPost

    return list(NetworkPost.objects.filter(status=NetworkPost.Status.PUBLISHED))


def first_figures(posts) -> dict[int, object]:
    """Each post's first figure with its picture (by place, then position), without the bytes."""
    from .models import NetworkPostFigure

    out: dict[int, object] = {}
    rows = NetworkPostFigure.objects.filter(
        post__in=[p.pk for p in posts], image__isnull=False
    ).defer("image")
    for figure in rows:
        out.setdefault(figure.post_id, figure)
    return out


def by_region(posts) -> list[tuple[str, list]]:
    """The posts grouped by region, regions in the order their first post comes."""
    groups: dict[str, list] = {}
    for post in posts:
        groups.setdefault(post.region.strip() or "Other", []).append(post)
    return list(groups.items())


def summary_line(post) -> str:
    """The summary's first line, for the list, the link preview and the feed."""
    line = next((s.strip() for s in (post.summary or "").splitlines() if s.strip()), "")
    line = _words(line)
    return line if len(line) <= 200 else line[:199].rstrip() + "…"


def date_line(post) -> str:
    when = post.published_at or post.updated_at or post.created_at
    parts = [post.region.strip(), _date(timezone.localdate(when)) if when else ""]
    return " · ".join(p for p in parts if p)


# ---- Pages ----


def _is_live(figure, ready) -> bool:
    return bool(figure.view) and figure.data_file in ready


def _figure(post, figure, lead: bool = False, ready=frozenset()) -> str:
    """A figure: its picture, linked to itself, and its caption. With a view of a data file
    that has its data (`ready`, the names of those), also the Image / Interactive switch and the
    view's place, both hidden till frontend/src/post/figureView.ts draws it, and the view's
    data; the picture is what shows without script and on Image."""
    src = escape(figure_path(post, figure))
    caption = f"<figcaption>{escape(figure.caption)}</figcaption>" if figure.caption else ""
    picture = (
        f'<a href="{src}"><img src="{src}" alt="{escape(figure.alt_text)}"'
        f' width="{figure.width}" height="{figure.height}" loading="lazy" decoding="async"></a>'
    )
    if lead or not _is_live(figure, ready):
        return f'<figure class="photo{" lead" if lead else ""}">{picture}{caption}</figure>'
    data_id = f"figure-data-{figure.pk}"
    data = {"view": figure.view, "data": f"/network/{post.slug}/files/{figure.data_file}"}
    switch = "".join(
        f'<button type="button" aria-pressed="{pressed}">{words}</button>'
        for words, pressed in ((VIEW_LIVE, "true"), (VIEW_IMAGE, "false"))
    )
    return (
        f'<figure class="photo live" data-view="{data_id}">'
        f'<div class="view-switch" role="group" aria-label="{VIEW_SWITCH}" hidden>{switch}</div>'
        f'<div class="figure-view" hidden></div>{picture}{caption}'
        f"{json_script(data, data_id)}</figure>"
    )


def _size(n: int) -> str:
    if n >= 1000 * 1000:
        return f"{n / 1000 / 1000:.1f} MB"
    return f"{max(1, round(n / 1000))} KB"


def _tags(request, post, figure) -> str:
    url = request.build_absolute_uri(post.get_absolute_url())
    words = summary_line(post)
    props = [
        ("og:type", "article"),
        ("og:site_name", BRAND),
        ("og:title", post.title),
        ("og:description", words),
        ("og:url", url),
    ]
    names = [("description", words), ("twitter:title", post.title)]
    if figure is not None:
        image = request.build_absolute_uri(figure_path(post, figure))
        props += [
            ("og:image", image),
            ("og:image:type", IMAGE_TYPES[figure.kind]),
            ("og:image:width", str(figure.width)),
            ("og:image:height", str(figure.height)),
            ("og:image:alt", figure.alt_text),
        ]
        names += [("twitter:card", "summary_large_image"), ("twitter:image", image)]
    else:
        names.append(("twitter:card", "summary"))
    robots = "" if post.status == "published" else '<meta name="robots" content="noindex">'
    return (
        "".join(f'<meta property="{k}" content="{escape(v)}">' for k, v in props)
        + "".join(f'<meta name="{k}" content="{escape(v)}">' for k, v in names)
        + f'<link rel="canonical" href="{escape(url)}">{FEED_LINK}{robots}<style>{STYLE}</style>'
    )


def _admin(request, post, figures, files) -> str:
    """For an instance admin on the page: send each figure's picture or each file's data (new,
    or in place of the one it has). Figures and files are described in the admin."""
    token = escape(get_token(request))
    action = escape(f"/network/{post.slug}/upload")

    def form(item: str, words: str, accept: str) -> str:
        return (
            f'<form method="post" action="{action}" enctype="multipart/form-data">'
            f'<input type="hidden" name="csrfmiddlewaretoken" value="{token}">'
            f'<input type="hidden" name="item" value="{item}">'
            f'<label>{escape(words)} <input type="file" name="upload" accept="{accept}" required>'
            '</label><button type="submit">Send</button></form>'
        )

    rows = "".join(
        form(
            f"figure-{f.pk}",
            f"{'Replace' if f.key else 'Waiting'}: figure, {f.alt_text}",
            "image/png,image/jpeg",
        )
        for f in figures
    ) + "".join(
        form(
            f"file-{f.pk}",
            f"{'Replace' if f.size else 'Waiting'}: {f.name}",
            f".{file_kind(f.name)}",
        )
        for f in files
    )
    return (
        '<section class="admin" aria-labelledby="admin-h"><h2 id="admin-h">For admins</h2>'
        "<p>Describe figures and files in the admin, then send each one here: a PNG or JPEG up to "
        f"{IMAGE_MAX_BYTES // 1000 // 1000} MB (kept with nothing but the picture), a CSV, GeoJSON "
        f"or JSON file up to {FILE_MAX_BYTES // 1000 // 1000} MB.</p>"
        f"{rows or '<p>Nothing described yet.</p>'}</section>"
    )


def post_html(request, post) -> str:
    from .models import NetworkPost

    notes = ""
    if post.status == NetworkPost.Status.DRAFT:
        notes = f'<p class="note">{escape(DRAFT_NOTE)}</p>'
    elif post.status == NetworkPost.Status.UNLISTED:
        notes = f'<p class="note">{escape(UNLISTED_NOTE)}</p>'
    sections = list(post.sections.all())
    ids = section_ids(sections)
    shapes = map_data(sections, ids)
    figures = list(post.figures.defer("image"))
    files = list(post.files.defer("data"))
    by_place: dict[int, str] = {}
    lead = ""
    ready_names = frozenset(f.name for f in files if f.size)
    live = False
    for figure in figures:
        if figure.key:
            place = figure.place if figure.place <= len(sections) else 0
            if shapes and place == 0 and not lead:
                # The first under the summary stands in for the headline map till it is drawn.
                lead = _figure(post, figure, True)
            else:
                live = live or _is_live(figure, ready_names)
                by_place[place] = by_place.get(place, "") + _figure(post, figure, ready=ready_names)
    places = [
        (n, s, a) for n, (s, a) in enumerate(zip(sections, ids, strict=True), 1) if is_place(s)
    ]
    body = ""
    for n, (s, anchor) in enumerate(zip(sections, ids, strict=True), 1):
        words = f"{_body(s.body)}{by_place.get(n, '')}"
        if not places:
            body += f'<section id="{anchor}"><h2>{escape(s.heading)}</h2>{words}</section>'
        elif not is_place(s):
            # Beside the ranked places, every other section (the method, the caveats) is a
            # closed fold after the list, so the places come first.
            body += (
                f'<details class="post-fold" id="{anchor}"><summary><h2>{escape(s.heading)}</h2>'
                f"</summary>{words}</details>"
            )
    ready = [f for f in files if f.size]
    data = ""
    if ready:
        items = "".join(
            f'<li><a href="{escape(file_path(post, f))}" download>{escape(f.title or f.name)}</a>'
            f" ({FILE_TYPES[file_kind(f.name)][1]}, {_size(f.size)})</li>"
            for f in ready
        )
        data = (
            f'<section aria-labelledby="data-h"><h2 id="data-h">{DATA_HEADING}</h2>'
            f'<ul class="data">{items}</ul></section>'
        )
    byline = f'<p class="byline">By {escape(post.byline)}</p>' if post.byline else ""
    admin = _admin(request, post, figures, files) if is_admin(request) else ""
    first = next((f for f in figures if f.key), None)
    html = (
        f"<article>{notes}<h1>{escape(post.title)}</h1>"
        f'<p class="meta">{escape(date_line(post))}</p>'
        f"{_paragraphs(post.summary, line=_inline)}"
        f"{_overview(sections, ids, shapes, places, by_place, lead)}"
        f"{body}{data}{byline}{admin}</article>"
    )
    if shapes:
        html += json_script(shapes, "network-data")
    return _frame(
        f"{post.title} · {BRAND}",
        html,
        head=_tags(request, post, first),
        blog=BLOG,
        script=bool(shapes) or live,
    )


def _mark(marker: str) -> str:
    return f'<span class="mark">{escape(marker)}</span>' if marker else ""


def _card(section, anchor: str, words: str) -> str:
    """A place's card in the ranked list: its marker, heading, level, chips and trips, and under
    them its words, then its detour, then a Street View link when it has a shape. A closed
    <details> as the server draws it, which works without script; networkPage.ts makes each a
    button that opens the place beside the map. The parts are
    spaced, as a screen reader runs a button's words together otherwise ("1Florida Ave")."""
    chips = [f'<span class="fact level">{escape(section.level)}</span>'] if section.level else []
    chips += [f'<span class="fact">{escape(chip)}</span>' for chip in section.chips or ()]
    parts = [
        _mark(section.marker),
        '<span class="place-main"><span class="place-title">'
        + escape(section.heading)
        + "</span>"
        + (f' <span class="facts">{" ".join(chips)}</span>' if chips else "")
        + "</span>",
        f'<span class="trips">{escape(section.trips)}</span>' if section.trips else "",
    ]
    detour = (
        f'<p class="detour"><strong>{DETOUR_LABEL}</strong> {_inline(section.detour)}</p>'
        if section.detour
        else ""
    )
    look = (
        f'<p><a class="street-view" href="{escape(street_view_url(section.shape))}"'
        ' target="_blank" rel="noopener noreferrer"'
        f' aria-label="{STREET_VIEW_TEXT} of {escape(section.heading)}'
        ' (Google, opens in a new tab)">'
        f"{STREET_VIEW_TEXT}</a></p>"
        if section.shape
        else ""
    )
    return (
        f'<li class="place" id="{anchor}"><details><summary class="place-btn">'
        f"{' '.join(p for p in parts if p)}</summary>"
        f'<div class="place-body">{words}{detour}{look}</div></details></li>'
    )


def _overview(sections, ids, shapes, places, by_place, lead: str) -> str:
    """Under the summary. With places: the headline map's place (shown by its script, `hidden`
    till then, and hidden from screen readers, as the list beside it says the same) with the
    figure standing in for it, the ranked list of places, each a card (`_card`), then the other
    figures under the summary. Without: those figures, and a list of the sections (two or more)
    linking each."""
    others = by_place.get(0, "")
    if places:
        cards = "".join(
            _card(s, anchor, f"{_body(s.body)}{by_place.get(n, '')}") for n, s, anchor in places
        )
        listed = (
            f'<section class="places" aria-labelledby="places-h">'
            f'<h2 id="places-h">{PLACES_HEADING}</h2><ol class="place-list">{cards}</ol></section>'
        )
        if not shapes:  # no map to sit beside: the list alone, as wide as the words
            return f'<div id="overview">{listed}</div>{others}'
        return (
            '<div id="overview" class="network-layout"><div class="map-side">'
            '<div id="network-map" class="network-map" aria-hidden="true" hidden></div>'
            f"{lead}</div>{listed}</div>{others}"
        )
    if len(sections) < 2:
        return others
    items = "".join(
        f'<li><a href="#{anchor}">{escape(s.heading)}</a></li>'
        for s, anchor in zip(sections, ids, strict=True)
    )
    return (
        f'<div id="overview">{others}<nav class="contents" aria-labelledby="contents-h">'
        f'<h2 id="contents-h">{CONTENTS_HEADING}</h2><ol>{items}</ol></nav></div>'
    )


# ---- Views ----


@require_safe
@ratelimit.rate_limited(ratelimit.SHARE_PREVIEWS)
def index(request):
    """GET /network/: the published posts, grouped by region."""
    posts = listed()
    pictures = first_figures(posts)

    def card(post) -> str:
        figure = pictures.get(post.pk)
        img = (
            f'<img src="{escape(figure_path(post, figure))}" alt="" loading="lazy"'
            f' width="{figure.width}" height="{figure.height}">'
            if figure
            else ""
        )
        when = _date(timezone.localdate(post.published_at)) if post.published_at else ""
        return (
            f'<li class="card"><a href="{escape(post.get_absolute_url())}">{img}'
            f"<div><h3>{escape(post.title)}</h3><p>{escape(summary_line(post))}</p>"
            f'<p class="meta">{escape(when)}</p></div></a></li>'
        )

    body = f"<h1>{INDEX_TITLE}</h1><p>{escape(INDEX_INTRO)}</p>"
    groups = by_region(posts)
    for region, rows in groups:
        body += (
            f'<section class="region"><h2>{escape(region)}</h2><ul class="cards">'
            + "".join(card(p) for p in rows)
            + "</ul></section>"
        )
    if not groups:
        body += f"<p>{escape(NONE_YET)}</p>"
    head = (
        f'<meta name="description" content="{escape(INDEX_INTRO)}">'
        f'<meta property="og:title" content="{INDEX_TITLE}">'
        f'<meta property="og:site_name" content="{BRAND}">'
        f'<meta property="og:description" content="{escape(INDEX_INTRO)}">'
        f'<link rel="canonical" href="{escape(request.build_absolute_uri(BLOG))}">'
        f"{FEED_LINK}<style>{STYLE}</style>"
    )
    return _respond(_frame(f"{INDEX_TITLE} · {BRAND}", body, head=head, blog=BLOG, index=True))


@require_safe
@ratelimit.rate_limited(ratelimit.SHARE_PREVIEWS)
def page(request, slug: str):
    """GET /network/<slug>: the post."""
    post = _post(slug)
    if post is not None and post.status == "withdrawn":
        return _plain(410, WITHDRAWN, title=INDEX_TITLE, blog=BLOG)
    if post is None or not visible(post, request):
        return missing(request, f"/network/{slug}", title=INDEX_TITLE, words=NOT_FOUND, blog=BLOG)
    cache = "no-store" if post.status == "draft" or is_admin(request) else "no-cache"
    response = _respond(post_html(request, post), cache=cache)
    if post.status != "published":
        response["X-Robots-Tag"] = "noindex"
    return response


def _served(post, body: bytes, content_type: str) -> HttpResponse:
    response = HttpResponse(body, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Cache-Control"] = "public, max-age=3600" if _shown(post) else "private, no-store"
    return response


@require_safe
@ratelimit.rate_limited(ratelimit.SHARE_PREVIEWS)
def figure(request, slug: str, name: str):
    """GET /network/<slug>/figures/<key>.png|jpg: one of the post's figures. The address changes
    with the picture, so a shown post's may be kept an hour."""
    post = _post(slug)
    key, _, ending = name.partition(".")
    if post is None or not visible(post, request) or not KEY_RE.fullmatch(key):
        return HttpResponse(status=404)
    found = post.figures.filter(key=key, image__isnull=False).first()
    if found is None or IMAGE_ENDINGS.get(found.kind) != ending:
        return HttpResponse(status=404)
    return _served(post, bytes(found.image), IMAGE_TYPES[found.kind])


@require_safe
@ratelimit.rate_limited(ratelimit.SHARE_PREVIEWS)
def data_file(request, slug: str, name: str):
    """GET /network/<slug>/files/<name>: one of the post's data files, as a download."""
    post = _post(slug)
    if post is None or not visible(post, request) or not FILE_NAME_RE.fullmatch(name):
        return HttpResponse(status=404)
    found = post.files.filter(name=name, data__isnull=False).first()
    if found is None:
        return HttpResponse(status=404)
    response = _served(post, bytes(found.data), FILE_TYPES[file_kind(name)][0])
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    # A file's address stays when its data is sent again: asked again each time.
    if _shown(post):
        response["Cache-Control"] = "no-cache"
    return response


@require_safe
@ratelimit.rate_limited(ratelimit.SHARE_PREVIEWS)
def feed(request):
    """GET /network/feed.xml: the published posts as an Atom feed."""
    posts = listed()
    home = request.build_absolute_uri(BLOG)

    def stamp(when) -> str:
        return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def text(value: str) -> str:
        # XML 1.0 has no place for most control characters, even escaped: a feed with one fails.
        return escape(XML_INVALID_RE.sub("", value))

    def entry(post) -> str:
        url = escape(request.build_absolute_uri(post.get_absolute_url()))
        return (
            f'<entry><title>{text(post.title)}</title><link href="{url}"/><id>{url}</id>'
            f"<updated>{stamp(post.updated_at)}</updated>"
            + (f"<published>{stamp(post.published_at)}</published>" if post.published_at else "")
            + f"<author><name>{text(post.byline or BRAND)}</name></author>"
            f"<summary>{text(summary_line(post))}</summary></entry>"
        )

    updated = max((p.updated_at for p in posts), default=timezone.now())
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom">'
        f"<title>{escape(INDEX_TITLE)} · {BRAND}</title>"
        f'<link href="{escape(home)}"/>'
        f'<link rel="self" href="{escape(request.build_absolute_uri(FEED_PATH))}"/>'
        f"<id>{escape(home)}</id><updated>{stamp(updated)}</updated>"
        + "".join(entry(p) for p in posts)
        + "</feed>\n"
    )
    response = HttpResponse(xml, content_type="application/atom+xml; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _fill(post, item, data: bytes, content_type: str | None, *, only_if=None):
    """Give a figure or file its bytes: None, or why not. `content_type`, when given, must be
    one the item takes."""
    from .models import NetworkPostFigure

    if isinstance(item, NetworkPostFigure):
        made = clean_image(data)
        if made is None or (content_type is not None and content_type != IMAGE_TYPES[made[1]]):
            return (
                f"Send the figure as image/png or image/jpeg, at most "
                f"{IMAGE_MAX_BYTES // 1000 // 1000} MB and {IMAGE_MAX_EDGE} pixels a side."
            )
        kept = keep_figure(item, *made, only_if=only_if)
    else:
        kind = file_kind(item.name)
        if content_type is not None and content_type not in FILE_TYPES[kind][2]:
            return f"Send {item.name} as {' or '.join(sorted(FILE_TYPES[kind][2]))}."
        problem = check_file(item.name, data)
        if problem:
            return problem
        kept = keep_file(item, data, only_if=only_if)
    return None if kept else "That one already has its bytes."


@require_http_methods(["POST"])
@ratelimit.rate_limited(ratelimit.SHARE_PREVIEWS)
def upload(request, slug: str):
    """POST /network/<slug>/upload: an instance admin's form on the post's page sends a
    described figure's picture or file's data (`item` "figure-<id>" or "file-<id>", `upload`
    the file), new or in place of the one it has. CSRF-checked like every form; back to the
    page."""
    from .audit import record

    if not is_admin(request):
        return HttpResponse(status=404)
    post = _post(slug)
    if post is None:
        return HttpResponse(status=404)
    found = re.fullmatch(r"(figure|file)-([0-9]{1,9})", request.POST.get("item", ""))
    rows = post.figures if found and found.group(1) == "figure" else post.files
    item = rows.filter(pk=int(found.group(2))).first() if found else None
    upload = request.FILES.get("upload")
    if item is None or upload is None:
        return _plain(400, "Pick a figure or file and send it.", title=INDEX_TITLE, blog=BLOG)
    cap = IMAGE_MAX_BYTES if found.group(1) == "figure" else FILE_MAX_BYTES
    problem = _fill(post, item, upload.read(cap + 1), None)
    action = f"network_post.{found.group(1)}"
    if problem:
        record(request.user, action, "NetworkPost", post.pk, "refused", "page")
        return _plain(400, problem, title=INDEX_TITLE, blog=BLOG)
    record(request.user, action, "NetworkPost", post.pk, "allowed", "page")
    response = HttpResponseRedirect(f"{post.get_absolute_url()}#admin-h", status=303)
    response["Cache-Control"] = "no-store"
    return response


@csrf_exempt
@require_http_methods(["POST"])
@ratelimit.rate_limited(ratelimit.SHARE_PREVIEWS)
def link_upload(request, slug: str, what: str, token: str):
    """POST /network/<slug>/figures/send/<token> or /files/send/<token>: the bytes of a figure
    or file an assistant described, sent to the link draft_network_post answered (`link_path`).
    The body is the file itself, with its type (image/png or image/jpeg; text/csv, text/plain or
    application/csv; application/geo+json or application/json). The signed link, not a session,
    lets it in, so it is CSRF-exempt; it fills that one item once, within LINK_SECONDS, while
    the post is a draft and its author an active instance admin."""
    from django.core import signing

    from .audit import record
    from .models import NetworkPostFigure, NetworkPostFile

    try:
        post_pk, kind, item_pk = signing.loads(token, salt=LINK_SALT, max_age=LINK_SECONDS)
    except (signing.BadSignature, TypeError, ValueError):
        return HttpResponse(status=404)
    post = _post(slug)
    if post is None or post.pk != post_pk or post.status != "draft" or f"{kind}s" != what:
        return HttpResponse(status=404)
    # The link speaks for the post's author: once they are no longer an active instance admin,
    # it is refused like an expired one.
    author = post.author
    if not (
        author is not None and author.is_active and getattr(author, "is_instance_admin", False)
    ):
        return HttpResponse(status=404)
    model = NetworkPostFigure if kind == "figure" else NetworkPostFile
    field = "image" if kind == "figure" else "data"
    item = model.objects.filter(pk=item_pk, post=post).defer(field).first()
    if item is None:
        return HttpResponse(status=404)
    waiting = model.objects.filter(pk=item.pk, **{f"{field}__isnull": True})
    if not waiting.exists():
        return HttpResponse(
            "That one already has its bytes.", status=409, content_type="text/plain"
        )
    problem = _fill(post, item, request.body, request.content_type, only_if=waiting)
    if problem == "That one already has its bytes.":
        return HttpResponse(problem, status=409, content_type="text/plain")
    if problem:
        record(
            post.author, f"network_post.{kind}", "NetworkPost", post.pk, "refused", "upload link"
        )
        return HttpResponse(problem, status=400, content_type="text/plain")
    record(post.author, f"network_post.{kind}", "NetworkPost", post.pk, "allowed", "upload link")
    url = figure_path(post, item) if kind == "figure" else file_path(post, item)
    response = HttpResponse(json.dumps({"url": url}), status=201, content_type="application/json")
    response["Cache-Control"] = "no-store"
    return response
