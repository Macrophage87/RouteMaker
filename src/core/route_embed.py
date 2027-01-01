"""A shared route's map for other websites (the owner, 2026-12-26: "Can our drawn maps be embedded
in other websites?").

Plan's Share, "Copy embed code", keeps the exact line as Share does (core.shared_routes) and copies
an <iframe> of `/embed/<id>`: this page, which holds the route's line, its start, finish and stops
on a map to move and zoom, its distance and climb, and a link to open it in RouteMaker. The map is
drawn by /post.js (frontend/src/post/embedMap.ts); without WebGL or JavaScript the link preview's
picture stands in.

It is the only page of the site another site may show in a frame (`frame-ancestors *`, and no
X-Frame-Options). Everything else keeps refusing, so nobody can lay the app, a sign-in or the admin
under a page of their own. Nothing here acts for a rider: no form, no session read, no cookie set.

`?layers=stress,mtb,topo` adds those of the app's layers, the ones on in the rider's map when they
copied the code; the page's script reads it (frontend/src/post/embedLayers.ts).

Home: the page names the shared link's id, which opens the whole line, so cutting Home out of the
map would hide nothing. A route that starts, ends or stops in its owner's Home circle, or whose
sharer's page said it does (`preview_image` False), has no map here at all, as a Featured routes
post refuses one. The app refuses to copy the code for such a route; this holds for an address
typed by hand. The page says the same words as for a link long gone, so it does not say why.

A view counts as an open, so a link kept "a year after last opened" lasts while a site shows it.
The page is in Spanish where the reader's browser asks for it (core.page_language).

Kept by the browser for five minutes: a link turned off can still show for that long.
"""

from __future__ import annotations

import math
from html import escape
from urllib.parse import parse_qs

from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import json_script
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_safe

from routemaker import lang

from . import ratelimit, share_preview, shared_routes
from .page_language import page_language

BRAND = share_preview.BRAND
# The page's data for frontend/src/post/embedMap.ts.
DATA_ID = "embed-data"
# The most points sent (our default): a planned 100 miles is under this, so it is sent whole.
MAX_POINTS = 10_000
# Five decimals of a degree is about 3 ft.
PLACES = 5
CACHE = "public, max-age=300"

# The app's own policy (Caddyfile @frontend), but any site may frame this page, and it has no form.
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' "
    "data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self' blob:; child-src 'self' "
    "blob:; object-src 'none'; base-uri 'none'; frame-ancestors *; form-action 'none'"
)

STYLE = (
    ":root{color-scheme:light}html,body{height:100%;margin:0}"
    "body{display:flex;flex-direction:column;background:#fff;color:#111827;"
    'font:16px/1.4 "Atkinson Hyperlegible",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}'
    "#embed-map{flex:1;min-height:0;position:relative;overflow:hidden}"
    "#embed-map>img{width:100%;height:100%;object-fit:contain}"
    ".bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;"
    "gap:0 1rem;padding:0 .75rem;border-top:1px solid #d1d5db}"
    ".bar p{margin:.35rem 0}"
    ".bar a{display:inline-flex;align-items:center;min-height:44px;color:#1d4ed8;font-weight:700}"
    ".key{display:flex;flex-wrap:wrap;gap:0 .75rem;margin:0;padding:.35rem .75rem;"
    "font-size:.875rem;border-top:1px solid #d1d5db}"
    ".key span{white-space:nowrap}"
    ".key i{display:inline-block;width:1.25rem;height:.5rem;margin-right:.3rem;border:2px solid;"
    "forced-color-adjust:none;vertical-align:middle}"
    ".gone{margin:auto;padding:1rem;text-align:center}"
)


def _coords(points) -> list[list[float]]:
    return [[round(float(p[0]), PLACES), round(float(p[1]), PLACES)] for p in points]


def _line(line) -> list[list[float]]:
    """The line as sent: at most about MAX_POINTS points, both ends kept."""
    step = max(1, math.ceil(len(line) / MAX_POINTS))
    kept = line[::step]
    if (len(line) - 1) % step:
        kept = [*kept, line[-1]]
    return _coords(kept)


# What the line's look reads of the route's answer (frontend/src/post/embedLayers.ts), and no more.
# Not a Mass Ride's `rpm`: its capacity colors would not match the page's key, which is for stress.
LOOK = {
    "stress_spans": (
        "from_m",
        "to_m",
        "tier",
        "half",
        "unpaved",
        "rough",
        "facility",
        "sidewalk",
    ),
    "trail_levels": ("from_m", "to_m", "level"),
    "trail_blazes": ("from_m", "to_m", "blaze"),
    "road_hazards": ("from_m", "to_m", "kinds"),
}
NEEDED = {
    "stress_spans": {"from_m", "to_m", "tier"},
    "trail_levels": {"from_m", "to_m", "level"},
    "trail_blazes": {"from_m", "to_m", "blaze"},
    "road_hazards": {"from_m", "to_m", "kinds"},
}


def _look(row) -> dict:
    """The route's ratings along its line, for its colors. Empty for an opened file's: its line is
    the file's own, and its answer's ratings are along the route followed, which may differ."""
    answer = row.answer if row.source == "plan" and isinstance(row.answer, dict) else {}
    # A share's answer is the browser's own: anything not of the expected shape is left out.
    look = {
        name: [
            {key: span[key] for key in keys if key in span}
            for span in (answer.get(name) if isinstance(answer.get(name), list) else [])
            if isinstance(span, dict) and NEEDED[name] <= span.keys()
        ]
        for name, keys in LOOK.items()
    }
    return {"distance_m": row.distance_m, **look} if look["stress_spans"] else {}


def _stops(row) -> list:
    """The stops between the ends, without the line's via points (its link's `via=1,3`: frontend
    planHash.ts), as the app numbers them. A link that marks none has stops alone."""
    said = parse_qs(str((row.inputs or {}).get("hash") or "").lstrip("#")).get("via", [""])[0]
    vias = set(said.split(","))
    between = list(enumerate(share_preview.route_points(row)))[1:-1]
    return [point for index, point in between if str(index) not in vias]


def embeddable(row) -> bool:
    """Whether the route may show on another site: it has a line, and is not known to start, end
    or stop at its sharer's Home."""
    if not row.preview_image or len(row.line or []) < 2:
        return False
    zone = share_preview.row_zone(row)
    return not share_preview.at_home(row.line, share_preview.route_points(row), zone)


def _page(title: str, body: str, status: int, cache: str) -> HttpResponse:
    html = (
        f'<!doctype html><html lang="{lang.language()}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex">'
        # Every link, the map's credits too, opens outside the frame: other pages refuse one.
        '<base target="_blank">'
        f"<title>{escape(title)}</title><style>{STYLE}</style></head><body>{body}</body></html>"
    )
    response = HttpResponse(html, status=status, content_type="text/html; charset=utf-8")
    response["Cache-Control"] = cache
    response["Vary"] = "Accept-Language"
    response["Content-Security-Policy"] = CSP
    # The base map is served to this site's own pages, told by their Referer (Caddyfile /basemap/*).
    response["Referrer-Policy"] = "same-origin"
    response["Permissions-Policy"] = "geolocation=(), camera=(), microphone=(), payment=(), usb=()"
    response["X-Robots-Tag"] = "noindex"
    return response


@xframe_options_exempt
@require_safe
@ratelimit.rate_limited(ratelimit.EMBEDS)
def embed_page(request, route_id: str) -> HttpResponse:
    """GET /embed/<id>: the route's map, to show in another site's frame."""
    with lang.speaking(page_language(request)):
        return _embed(route_id)


def _embed(route_id: str) -> HttpResponse:
    from .models import SharedRoute

    row, status = share_preview._live_row(route_id)
    if row is None or not embeddable(row):
        words = (
            lang.es(shared_routes.REVOKED)
            if status == 410
            else lang.es("This map is no longer available.")
        )
        body = f'<p class="gone">{escape(words)}</p>'
        return _page(BRAND, body, 410 if status == 410 else 404, "no-store")
    now = timezone.now()
    if row.last_opened_at < now - shared_routes.TOUCH_EVERY:
        SharedRoute.objects.filter(pk=row.pk).update(last_opened_at=now)
    line = _line(row.line)
    data = {
        "line": line,
        "stops": _coords(_stops(row)),
        "route": _look(row),
        "picture": f"/s/{row.pk}/preview.png",
    }
    title = share_preview.title(row)
    alt = lang.es("Map of the route")
    picture = f'<img src="{data["picture"]}" alt="{escape(alt)}">'
    open_label = lang.es("Open in {app}", app=BRAND)
    body = (
        f'<div id="embed-map"><noscript>{picture}</noscript></div>'
        f'<div class="bar"><p>{escape(share_preview.stats_line(row))}</p>'
        f'<a href="/s/{row.pk}" rel="noopener">{escape(open_label)}</a></div>'
        f"{json_script(data, DATA_ID)}"
        '<script type="module" src="/post.js"></script>'
    )
    return _page(f"{title} | {BRAND}", body, 200, CACHE)
