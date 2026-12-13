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
and lines starting "- " a bulleted list. Each section has an anchor made from its heading
(`section_ids`).

The headline map (the owner, 2026-12-13: "Have the headline show all the sections, but make it a
zoomable, clickable map that will take you to that particular section's info"): a section may
carry a map shape (`clean_shape`: a point or a line, small) and a short marker label. When any
does, the page names /post.js (frontend/src/post/networkPage.ts), which draws every shape with its
marker on the site's own map under the summary; a click or tap goes to that section, which
`:target` highlights. The list of sections under it ("In this post") holds the same links for
keyboards, screen readers and pages without script, and the first figure under the summary, the
link preview's picture, stands in for the map until it is drawn. A section with a shape and no
figure of its own also gets a small still map of it; figures under a section (place n) are its
own maps. Without a shape the page has no script and follows the phone's own theme.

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
CONTENTS_HEADING = "In this post"
MAP_LABEL = "Map of the places in this post. The list under it links the same sections."
BACK_TO_MAP = "Back to the map"
# Ids the page itself uses, which a section's anchor never takes.
PAGE_IDS = frozenset({"overview", "network-map", "network-data", "contents-h", "data-h", "admin-h"})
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
    # The headline map (frontend/src/post/networkPage.ts) and the list of sections under it.
    ".network-map{height:min(65vh,26rem);margin:1rem 0 .5rem;border-radius:8px;overflow:hidden;"
    "background:var(--card)}.network-map[hidden]{display:none}"
    ".network-map.map-ready~.lead{display:none}"
    ".mark{display:inline-grid;place-items:center;min-width:1.75rem;height:1.75rem;"
    "padding:0 .35rem;margin-right:.5rem;border-radius:999px;background:var(--ink);"
    "color:var(--bg);font-size:.95rem;font-weight:700;line-height:1}"
    ".network-mark{min-width:30px;height:30px;margin:0;border:2px solid #fff;background:#1f2933;"
    "color:#fff;text-decoration:none;cursor:pointer;box-shadow:0 1px 4px #0006}"
    ".zoomed-out .network-mark.point{display:none}"
    ".contents ol{list-style:none;padding:0;margin:.25rem 0}.contents li{margin:.15rem 0}"
    ".contents a{display:inline-flex;align-items:center;min-height:44px}"
    ".contents h2{margin-top:1rem}"
    "section[id]{scroll-margin-top:.5rem}section[id]:target{outline:3px solid var(--accent);"
    "outline-offset:.5rem;border-radius:4px}"
    "@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}"
    ".back{font-size:.95rem}"
    # Shown, at its full size so the page does not jump, once the page's script runs.
    ".section-inset{display:none}.maps-on .section-inset{display:block;aspect-ratio:16/9;"
    "margin:.75rem 0;border-radius:8px;overflow:hidden;background:var(--card)}"
    ".maps-on .section-inset[hidden]{display:none}"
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


def _body(text: str) -> str:
    """A section's plain text as HTML, escaped: a blank line ends a paragraph, a line "## X" is a
    subheading (h3, under the section's h2), lines starting "- " make a bulleted list, and any
    other single line break stays."""
    out: list[str] = []
    para: list[str] = []
    items: list[str] = []

    def end_para() -> None:
        if para:
            out.append("<p>" + "<br>".join(escape(line) for line in para) + "</p>")
            para.clear()

    def end_list() -> None:
        if items:
            out.append("<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line.startswith("## ") and line[3:].strip():
            end_para()
            end_list()
            out.append(f"<h3>{escape(line[3:].strip())}</h3>")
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


def marker_at(shape: dict) -> list[float]:
    """Where a shape's marker sits: a point's own place, else halfway along its longest line."""
    if shape["type"] == "Point":
        return shape["coordinates"]
    lines = [shape["coordinates"]] if shape["type"] == "LineString" else shape["coordinates"]

    def steps(line):
        return [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in pairwise(line)]

    line = max(lines, key=lambda one: sum(steps(one)))
    left = sum(steps(line)) / 2
    for (a, b), step in zip(pairwise(line), steps(line), strict=True):
        if step >= left and step > 0:
            t = left / step
            return [round(a[0] + (b[0] - a[0]) * t, 6), round(a[1] + (b[1] - a[1]) * t, 6)]
        left -= step
    return line[0]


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
    shape, marker}]: `clean_shape`, a label of at most MARKER_MAX characters), figures ([{place,
    alt_text, caption}]) and files ([{name, title}]), each waiting for its bytes, and replace
    (true to rewrite the draft at the slug: sections are replaced; figures and files still waiting
    are described again, those with their bytes stay, unless drop_figures is true too, which
    deletes every figure first so each can be sent again at a new place)."""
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
        (("heading", 120, True), ("body", 0, False), ("marker", MARKER_MAX, False)),
    )
    if problem:
        return None, problem
    for n, (item, raw) in enumerate(zip(sections, fields.get("sections") or [], strict=True), 1):
        item["shape"], problem = clean_shape(raw.get("shape"))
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
    return line if len(line) <= 200 else line[:199].rstrip() + "…"


def date_line(post) -> str:
    when = post.published_at or post.updated_at or post.created_at
    parts = [post.region.strip(), _date(timezone.localdate(when)) if when else ""]
    return " · ".join(p for p in parts if p)


# ---- Pages ----


def _figure(post, figure, lead: bool = False) -> str:
    src = escape(figure_path(post, figure))
    caption = f"<figcaption>{escape(figure.caption)}</figcaption>" if figure.caption else ""
    return (
        f'<figure class="photo{" lead" if lead else ""}"><a href="{src}">'
        f'<img src="{src}" alt="{escape(figure.alt_text)}"'
        f' width="{figure.width}" height="{figure.height}" loading="lazy" decoding="async"></a>'
        f"{caption}</figure>"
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
    for figure in figures:
        if figure.key:
            place = figure.place if figure.place <= len(sections) else 0
            # The first under the summary stands in for the headline map till it is drawn.
            lead = bool(shapes) and place == 0 and 0 not in by_place
            by_place[place] = by_place.get(place, "") + _figure(post, figure, lead)
    back = f'<p class="back"><a href="#overview">{BACK_TO_MAP}</a></p>'
    body, shaped = "", 0
    for n, (s, anchor) in enumerate(zip(sections, ids, strict=True), 1):
        maps = by_place.get(n, "")
        if s.shape:
            # A section with a shape and no figure of its own gets a small map of it, drawn by
            # the page's script (networkPage.ts showInset; `data-section` is its place in
            # map_data), and a way back to the headline map.
            if not maps:
                maps = (
                    f'<div class="section-inset" data-section="{shaped}" aria-hidden="true"></div>'
                )
            maps, shaped = maps + back, shaped + 1
        body += (
            f'<section id="{anchor}"><h2>{_mark(s.marker)}{escape(s.heading)}</h2>'
            f"{_body(s.body)}{maps}</section>"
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
        f"{_paragraphs(post.summary)}{_overview(sections, ids, shapes, by_place.get(0, ''))}"
        f"{body}{data}{byline}{admin}</article>"
    )
    if shapes:
        html += json_script(shapes, "network-data")
    return _frame(
        f"{post.title} · {BRAND}",
        html,
        head=_tags(request, post, first),
        blog=BLOG,
        script=bool(shapes),
    )


def _mark(marker: str) -> str:
    return f'<span class="mark">{escape(marker)}</span>' if marker else ""


def _overview(sections, ids, shapes, lead_figures: str) -> str:
    """Under the summary: the headline map's place (shown by its script, `hidden` till then), the
    figures under the summary, and the list of sections (two or more), which is the map's
    equivalent for a keyboard, a screen reader or a page without script."""
    host = (
        f'<div id="network-map" class="network-map" role="region" aria-label="{MAP_LABEL}" hidden>'
        "</div>"
        if shapes
        else ""
    )
    nav = ""
    if len(sections) >= 2:
        items = "".join(
            f'<li><a href="#{anchor}">{_mark(s.marker)}{escape(s.heading)}</a></li>'
            for s, anchor in zip(sections, ids, strict=True)
        )
        nav = (
            '<nav class="contents" aria-labelledby="contents-h">'
            f'<h2 id="contents-h">{CONTENTS_HEADING}</h2><ol>{items}</ol></nav>'
        )
    if not host and not nav:
        return lead_figures
    return f'<div id="overview">{host}{lead_figures}{nav}</div>'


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
