"""v0.47.0 docs audit fixes (2026-12-22, Stephen: "Send a team to fix all of them"), area: arch.

Accuracy fixes from the 2026-12-22 docs audit's reports and the owner's writing
standard: each section a short plain paragraph, a diagram where it helps, and an expand box with full
technical detail and numbered citations.

What changed, by page (each claim checked against the code on this branch):

architecture
- Lead and At a glance: Level of Traffic Stress spelled out; the map rebuild is weekly when
  scheduled or run by hand (config/procrastinate.py WEEKLY_REBUILD_CRON, WEEKLY_REBUILD_PAUSED);
  the web server is named in the box, not the glance; the privacy line says what is kept in
  memory and for how long (core/route_cache.py TTL_S, core/calmer_later.py), with the
  cryptography moved down to Apps.
- Each section has a plain paragraph. Planning a route: the limits as a labeled table
  (core/routing.py budgets, core/api.py MAX_POINTS = 200, STOP_ORDER_MAX_POINTS = 25), and the
  sequence figure's single "40-second budget" made exact. Drawing the map gains a box
  (core/stress_tiles.py, core/tile_cache.py). Live data: the closure agent's ~50 pages
  (core/closure_agent.py SOURCES), each feed cited, and a flow figure. Apps: sub-headings, a
  retention table, a "who sees what" figure and citations for the cryptography and sign-in.
  Accessibility and testing: counts, the browser check and the route scorecard.
assistants
- LTS spelled out; plain paragraphs shortened, version history moved out; plan_route's long cell
  split into its own table, with long trips' other corridors (mcp/routemaker_mcp.py ALTERNATIVES)
  and the at-once Busy for long trips (long_queued, QUEUE_RETRY_S); the reach figure no longer says
  it cannot change any route (it tags and archives on request); OAuth cited as the IETF draft with
  PKCE and the metadata RFCs; the gaps figure; Furth, Mekuria and Nixon (2016) and the ACS cited.
"""

import common
import sources
from common import NARROW_LH, NARROW_W, arrow, box, figure, text


def _c(*ns: int) -> str:
    """An in-text citation in the pages' own style."""
    links = ", ".join(f'<a href="#ref-{n}" aria-label="Source {n}">{n}</a>' for n in ns)
    return f'<span class="cite">({links})</span>'


# ---- Sources added to each page's numbered list, in order after the ones it has ------------
ARCH_NEW_SOURCES = [
    "nws_api", "openmeteo", "noaa_coops", "rfc5869", "nist_gcm", "webcrypto", "rfc3986", "age_spec",
    "rfc7748", "rfc2104", "oidc_core", "discord_oauth2", "wmata", "cabi_gbfs",
    ("md_wzdx", "vdot_wzdx", "wzdx_spec"), "mdclosures", ("mpd", "alertdc", "nps_alerts"), "ddot_projects",
    "purpleline", "fcpa_alerts", "tops", ("protrack", "dcwater", "wssc"), "rm_closure_agent", "rm_ride_seal",
    "rm_routing", "rm_scorecard",
]
A = {k if isinstance(k, str) else k[0]: n for n, k in enumerate(ARCH_NEW_SOURCES, 21)}

ASSIST_NEW_SOURCES = [
    "rfc7636", "rfc8414", "rfc9728", "mcp_transports", "mcp_apps", "claude_connectors", "furth2016",
    "census_acs5", "rm_gap_list",
]
S = {k: n for n, k in enumerate(ASSIST_NEW_SOURCES, 6)}


def _append_sources(html: str, last_n: int, keys) -> str:
    end = "\n</ol>"
    i = html.index('<h2 id="sources">')
    j = html.index(end, i)
    assert f'<li id="ref-{last_n}">' in html[i:j] and f'<li id="ref-{last_n + 1}">' not in html[i:j]
    items = "".join(f'\n  <li id="ref-{n}">{sources.cite_all(k)}</li>' for n, k in enumerate(keys, last_n + 1))
    return html[:j] + items + html[j:]


def _between(html: str, start: str, end: str, new: str) -> str:
    """Replace html from `start` (included) up to `end` (kept); each must occur once."""
    assert html.count(start) == 1, start[:60]
    i = html.index(start)
    j = html.index(end, i)
    return html[:i] + new + html[j:]


def _figure_block(html: str, fid: str) -> tuple[int, int]:
    i = html.index(f'<figure id="fig-{fid}"')
    j = html.index("</figure>", i) + len("</figure>")
    return i, j


# ---- New diagrams ---------------------------------------------------------------------------
def _live_flow() -> str:
    fid = "live-flow"
    w = [
        box(10, 30, 220, 92, ["Agencies' feeds", "closures, docks, transit,", "park alerts, weather"]),
        box(270, 30, 220, 92, ["RouteMaker server", "reads each on its own clock,", "45 s to 6 h; keeps any keys"], cls="bxa"),
        box(530, 30, 220, 92, ["Your browser", "asks RouteMaker only,", "never the agencies"]),
        arrow(fid, 232, 76, 266, 76),
        arrow(fid, 492, 76, 526, 76),
        text(380, 146, "Keys stay on the server; your browser never contacts an agency.", "ts", "middle"),
    ]
    n = [
        box(10, 10, 300, 86, ["Agencies' feeds", "closures, docks, transit,", "park alerts, weather"], lh=NARROW_LH),
        box(10, 130, 300, 86, ["RouteMaker server", "reads each on its own clock,", "45 s to 6 h; keeps any keys"], cls="bxa", lh=NARROW_LH),
        box(10, 250, 300, 86, ["Your browser", "asks RouteMaker only,", "never the agencies"], lh=NARROW_LH),
        arrow(fid + "-n", 160, 98, 160, 126),
        arrow(fid + "-n", 160, 218, 160, 246),
    ]
    return figure(
        fid, "How live data reaches you",
        "Agencies' feeds for closures, bikeshare docks, transit, park alerts and weather are read by the RouteMaker"
        " server, each on its own schedule from every 45 seconds to every 6 hours, and cached there with any API"
        " keys they need. Your browser asks only RouteMaker, never the agencies.",
        760, 160, "\n".join(w),
        "Your browser asks only RouteMaker; the server reads the agencies' feeds.",
        narrow=(346, "\n".join(n)),
    )


def _who_sees() -> str:
    fid = "who-sees"
    rows = [
        ("Weather services", "points rounded to 0.7 mi"),
        ("NOAA tides", "a station id"),
        ("Street photos", "a box around a road"),
        ("Garmin or Wahoo", "routes you choose to send"),
        ("Discord, Google, Apple", "your sign-in, once"),
    ]
    w = [
        text(115, 20, "Your phone or browser", "tb", "middle"),
        text(380, 20, "RouteMaker server", "tb", "middle"),
        text(645, 20, "Other services", "tb", "middle"),
        box(10, 32, 210, 100, ["Holds", "your settings, Home,", "kept routes, ride keys"]),
        box(275, 32, 210, 100, ["Sees while planning", "the points you send;", "answers in memory 2 min"], cls="bxa"),
        box(275, 142, 210, 100, ["Keeps when you ask", "saved and shared routes;", "sealed ride text 2 min"], cls="bxa"),
        arrow(fid, 222, 82, 271, 82),
    ]
    for i, (who, what) in enumerate(rows):
        y = 32 + i * 44
        w.append(box(540, y, 210, 38, [who, what], lh=15))
        w.append(arrow(fid, 487, 120, 536, y + 19))
    n = [
        text(10, 22, "Your phone or browser", "tb"),
        box(10, 32, 300, 74, ["Holds", "settings, Home, ride keys"], lh=NARROW_LH),
        arrow(fid + "-n", 160, 108, 160, 128),
        text(10, 148, "RouteMaker server", "tb"),
        box(10, 158, 300, 74, ["Sees while planning", "points; in memory 2 min"], cls="bxa", lh=NARROW_LH),
        box(10, 240, 300, 74, ["Keeps when you ask", "saved and shared routes"], cls="bxa", lh=NARROW_LH),
        arrow(fid + "-n", 160, 316, 160, 336),
        text(10, 356, "Other services", "tb"),
    ]
    for i, (who, what) in enumerate(rows):
        n.append(box(10, 366 + i * 62, 300, 56, [who, what], lh=NARROW_LH))
    return figure(
        fid, "Who sees what",
        "Your phone or browser holds your settings, Home, kept routes and ride keys. The RouteMaker server sees the"
        " points you send while it plans, and holds its answers in memory for 2 minutes (5 for a calmer look between typed places); it keeps saved and"
        " shared routes only when you ask, and sealed ride text for 2 minutes. Other services see only what the"
        " server sends: weather services get points rounded to about 0.7 mi, NOAA a tide station's id, the street"
        " photo service a box around a road, Garmin or Wahoo the routes you choose to send, and Discord, Google or"
        " Apple your sign-in.",
        760, 254, "\n".join(w),
        "What each part sees. The other services see RouteMaker's server, not you, except for sign-in, which you do"
        " in their own page.",
        narrow=(366 + 5 * 62, "\n".join(n)),
    )


def _mcp_reach() -> str:
    fid = "mcp-reach"
    can = [
        "Search places and Metro stations",
        "Plan and revise routes, any ride type",
        "Open a RouteMaker link you paste",
        "Read My routes on the web, when you ask",
        "Save, tag or archive routes, when you ask",
        "Give a route as GPX",
    ]
    cannot = [
        "Rename a route, or delete one on its own",
        "Sign in to the site as you",
        "Change your account or settings",
        "See anything about other riders",
    ]
    w = [text(185, 20, "Can", "tb", "middle"), text(575, 20, "Cannot", "tb", "middle")]
    for i, s in enumerate(can):
        w.append(box(10, 32 + i * 40, 350, 32, [s], cls="bxa", bold_first=False))
    for i, s in enumerate(cannot):
        w.append(box(400, 32 + i * 40, 350, 32, [s], bold_first=False))
    n = [text(10, 26, "Can", "tb")]
    y = 38
    for s in can:
        n.append(box(10, y, 300, 40, [s], cls="bxa", bold_first=False, lh=NARROW_LH))
        y += 46
    y += 32
    n.append(text(10, y - 10, "Cannot", "tb"))
    for s in cannot:
        n.append(box(10, y, 300, 40, [s], bold_first=False, lh=NARROW_LH))
        y += 46
    return figure(
        fid, "What an assistant can and cannot do",
        "An assistant connected to RouteMaker can search places and Metro stations, plan and revise routes on any"
        " ride type, open a RouteMaker link you paste, read your saved routes on the web when you ask, save, tag or"
        " archive routes in My routes when you ask (on your own computer it writes a GPX file instead), and give a"
        " route as GPX. It cannot rename a route, delete one of its own accord, sign in to the site as you, change"
        " your account or settings, or see anything about other riders.",
        760, 276, "\n".join(w),
        "For riders, the connection can add to My routes, read it, and tag or archive routes in it, but never rename"
        " or delete one of its own accord.",
        narrow=(y + 4, "\n".join(n)),
    )


def _gaps() -> str:
    fid = "gaps"

    def island(x0, y0, label, sub):
        # A small grid of calm streets.
        lines = []
        for k in range(3):
            lines.append(f'<path class="ln" d="M{x0},{y0 + 20 + k * 30} L{x0 + 180},{y0 + 20 + k * 30}"/>')
            lines.append(f'<path class="ln" d="M{x0 + 30 + k * 60},{y0 + 10} L{x0 + 30 + k * 60},{y0 + 90}"/>')
        lines.append(text(x0 + 90, y0 + 118, label, "tb", "middle"))
        lines.append(text(x0 + 90, y0 + 134, sub, "ts", "middle"))
        return "\n".join(lines)

    w = [
        island(20, 30, "Calm island A", "streets at LTS 1 or 2"),
        island(560, 30, "Calm island B", "streets at LTS 1 or 2"),
        text(380, 14, "The gap: a hard crossing, or a busy stretch up to about 1/3 mi", "tb", "middle"),
        '<path class="ard" d="M380,28 L380,150"/>',
        '<path class="ln" d="M200,80 L560,80" style="stroke-width:5"/>',
        text(380, 168, "Busy road, LTS 3 or 4", "ts", "middle"),
        text(380, 200, "Rank = calm miles of the smaller island joined, per mile of fix", "ts", "middle"),
    ]
    n = [
        island(40, 10, "Calm island A", "streets at LTS 1 or 2"),
        '<path class="ard" d="M10,190 L310,190"/>',
        text(10, 212, "Busy road, LTS 3 or 4", "ts"),
        '<path class="ln" d="M190,152 L190,290" style="stroke-width:5"/>',
        text(200, 172, "The gap", "tb"),
        island(40, 270, "Calm island B", "streets at LTS 1 or 2"),
        text(160, 440, "Rank = calm miles joined", "ts", "middle"),
        text(160, 460, "per mile of fix", "ts", "middle"),
    ]
    return figure(
        fid, "What gaps_near looks for",
        "Two islands of calm streets, rated LTS 1 or 2, sit on either side of a busy road rated LTS 3 or 4. The gap"
        " between them is a crossing that is hard to make, or a busy stretch of up to about a third of a mile. Each"
        " gap is ranked by the calm miles of the smaller island it would join, per mile of fix.",
        760, 220, "\n".join(w),
        "A gap splits calm streets into islands; fixing it joins them.",
        narrow=(470, "\n".join(n)),
    )


# ---- architecture -------------------------------------------------------------------------
ARCH_LEAD = f"""<p class="lead">RouteMaker is a web app on one server. A regular map rebuild turns OpenStreetMap
and agency data into rated roads and routing graphs; the server plans routes on them and adds live data such as
closures, bikeshare and transit. Roads are rated by Level of Traffic Stress (LTS): 1 is calmest, 4 busiest. It is all
open source {_c(1)}.</p>

"""

ARCH_GLANCE = """<ul>
<li><strong>Front end:</strong> React and MapLibre in the browser, installable as an app, plus a thin
Android shell.</li>
<li><strong>Back end:</strong> Django on PostgreSQL with PostGIS, Valhalla for routing and Photon for place
search, behind one web server.</li>
<li><strong>Data:</strong> a map rebuilt from OpenStreetMap and agency data, weekly when scheduled or by hand;
live feeds read every few minutes.</li>
<li><strong>Privacy:</strong> a plan made in the app is held in memory for 2 minutes, or 5 while it looks for a
calmer route between typed places, and never written to
disk unless you save or share it. Sign-in keeps no password or token. Live ride sharing is end-to-end encrypted
(<a href="#apps">how</a>). More: the <a href="/privacy">privacy page</a>.</li>
</ul>
"""

ARCH_RUNTIME_PLAIN = """<p>RouteMaker runs on one computer. A web server answers your browser, an app server plans
routes, a database holds the map's ratings and your saved routes, and a background worker keeps closures and feeds up
to date.</p>
"""

ARCH_RUNTIME_BOX = f"""<details class="more"><summary>More: The running system</summary>
<div class="more-body">

<ul>
<li><strong>Web server:</strong> Caddy {_c(12)} (2.10) in the standard setup (the beta uses nginx). It handles encryption (TLS),
serves the app's files and the map archives, and passes everything else to the app server. It refuses to be framed
by other sites and sends a strict content security policy.</li>
<li><strong>App server:</strong> Django and Django Ninja {_c(10)} under gunicorn: 7 worker processes unless set
(our default), each request ended at 100 seconds. It holds the planning API, accounts, saved and shared routes, and
the stress tiles.</li>
<li><strong>Routers:</strong> Valhalla 3.9.1 {_c(2)}, one process per graph (table below). Each graph is about
2.2 GB on disk.</li>
<li><strong>Database:</strong> PostgreSQL 16 with PostGIS 3.4 {_c(6)}: every rated road segment, accounts,
saved routes, closures and the job queue.</li>
<li><strong>Background worker:</strong> Procrastinate {_c(11)}, a job queue kept in the same database, for
closures, feeds, alerts on saved routes and backups (4 jobs at once; the rebuild has a worker of its own, one job
at a time).</li>
<li><strong>Place search:</strong> a self-hosted Photon {_c(13)} (2.4.0) index of the region, so searches never
leave the server.</li>
</ul>
"""

ARCH_REBUILD_H2 = """<h2 id="rebuild">The map rebuild</h2>
<p>The map is rebuilt from a fresh copy of OpenStreetMap: every road is rated again and new routing maps are made. A
person checks what changed before the new map goes live, and the one before it is kept in case it must be put
back.</p>
"""

ARCH_REBUILD_BOX_HEAD = f"""<details class="more"><summary>More: The map rebuild</summary>
<div class="more-body">

<p>The rebuild downloads OpenStreetMap extracts {_c(3)}, merges and clips them to the coverage
area with Osmium {_c(4)}, and converts USGS elevation {_c(5)} into the height files Valhalla
reads. It then rates every road (see <a href="/about/stress.html#which-rating">Which rating
wins</a>), writes the levels into the map data with a Lua script that Valhalla's graph builder runs, and
builds each router graph.</p>
<ul>
<li><strong>When.</strong> Scheduled, it runs each Tuesday at 08:00 UTC (our default). The schedule can be paused
and the rebuild run by hand instead, for example on a rented cloud machine, with the finished map copied in.</li>
<li><strong>Checks that stop it.</strong> Before the swap, automatic checks fail the build if a reference busy
street no longer rates LTS 4, if roads closed to the public (military, secured, works) open, if a rating rule is
broken, or if the router tiles cannot be read back. Then a report of every rating that changed, totaled by county,
is read by a person; that report has no automatic threshold.</li>
<li><strong>Rollback.</strong> Two full map sets are kept: the live one and the one before it (our default), so a
bad build can be put back.</li>
</ul>
"""

ARCH_REBUILD_BOX_TAIL = f"""
<p>The base map, contour lines, place search index and transit timetables are refreshed on their own,
less often. Contours are drawn every 20 to 1,000 ft [6 to 305 m], by zoom (our default), from USGS 1/3 arc-second
elevation with GDAL {_c(14)}.</p>

</div></details>
"""

ARCH_REQUEST_PLAIN = """<p>When you ask for a route, the server asks the router for a path, looks up how stressful
each road on it is, and, for a calm ride, tries again around the worst parts. The answer is held in memory for a
couple of minutes, so Undo is instant, and never written to disk.</p>
"""

ARCH_REQUEST_BOX = f"""<details class="more"><summary>More: Planning a route</summary>
<div class="more-body">

<p>Each request has a time budget, a rate limit and a cap on plans in flight, so one busy rider cannot slow
everyone else {_c(A["rm_routing"])}.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Planning limits">
<table>
<caption>Planning limits</caption>
<thead><tr><th scope="col">Limit</th><th scope="col">Value</th><th scope="col">Source of the number</th></tr></thead>
<tbody>
<tr><th scope="row">Points in a route</th><td>2 to 200 (Best order up to 25)</td><td>Our default: a guard against
abuse; what binds a rider is the span below</td></tr>
<tr><th scope="row">Span</th><td>124 mi [200 km] of straight lines between points; over 93 mi [150 km] asks to
confirm when signed out</td><td>Our default</td></tr>
<tr><th scope="row">Plan budget</th><td>40 s; 50 s past 93 mi [150 km]; 90 s for Trailmaxxing at the top of the
traffic slider past 93 mi</td><td>40 s our default; 50 s owner's choice; 90 s our default, unmeasured</td></tr>
<tr><th scope="row">One router call</th><td>35 s at most (45 s on a long ride)</td><td>Measured: a loaded host's
longest calls took 21 to 44 s</td></tr>
<tr><th scope="row">Server's hard stop</th><td>100 s (gunicorn), ten seconds past the longest budget</td><td>Our
default</td></tr>
<tr><th scope="row">Calm search</th><td>Up to five rounds; on a trip in one piece up to 37 mi [60 km]; leg by leg
past 19 mi [30 km] only for Trailmaxxing at the top of the slider</td><td>Our default</td></tr>
<tr><th scope="row">Plans</th><td>60 a minute per account, or per address when signed out; a request of more than 25 points counts as one plan per 25;
one long ride at a time on the whole server</td><td>Our default</td></tr>
<tr><th scope="row">App's wait</th><td>105 s for a plan, then "The request did not get through. Check your
connection and try again."; 20 s for a Detour, the dock list and search during a ride</td><td>Our default</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>Later look.</strong> If the calm search runs out of time or skips a long trip, the route shows at once
and the search goes on when the planner is free; a calmer route found is offered with one button. On a trip over
about 19 mi [30 km] it first tries a few calm corridors, such as long trails, and stops while others are planning.
Plan lists any other corridor that works to choose from. When the planner is busy, a long trip waits behind shorter
ones.</li>
<li><strong>What is kept, and where.</strong> A plan's answer is held in memory for 2 minutes (5 for the
later look when every point is a searched or picked place, not your location or Home), so asking again (Undo, or
opening it again) is answered at once. Bikeshare, transit, Walk and Run answers are not kept at all. The workers
share these answers through a small memory-only cache (48 MB); if it is down, the route is planned again. Each
worker also keeps the router's own answers, up to 8 MB for 2 minutes, in its memory only. Nothing of a plan is
written to disk unless you save or share it.</li>
<li><strong>Reading the stress.</strong> The app server matches the router's line to road ids (Valhalla's
trace_attributes {_c(2)}) and reads each road's level from the database. A part it cannot match is said under the
route ("... of this route could not be read for traffic stress").</li>
<li><strong>Cancel.</strong> When you change a plan in Go while its full plan is still being worked out, the app
cancels that plan (<code>/api/route/cancel</code>): the server stops it at its next call to the router.</li>
</ul>

</div></details>
"""

ARCH_MAP_PLAIN = """<p>The map is drawn in your browser in layers: a base map, contour lines, roads colored by
stress, live closures and docks, and your route on top.</p>
"""

ARCH_MAP_BOX = f"""<details class="more"><summary>More: Drawing the map</summary>
<div class="more-body">

<ul>
<li><strong>Stress tiles</strong> are Mapbox Vector Tiles {_c(7)} with one layer, drawn by PostGIS's ST_AsMVT
{_c(6)} for zooms 7 to 16. Zooms 7 to 11 hold only the long traffic-free trails; from 12 every road is drawn,
merged one feature per class; from 14 one feature per segment (our defaults). The map asks for nothing past zoom
14 and draws 15 and 16 from it.</li>
<li><strong>Caching.</strong> A tile's ETag is the live road table's identity, which a rebuild replaces, so a
browser that has a tile gets "not modified" until the map is rebuilt. Every tile from zoom 7 to 14 over the region is drawn
ahead after each new map and kept in the database; tiles past 14, asked for only by other clients, are drawn on
request and kept up to 256 MB, oldest out first (our default).</li>
<li><strong>Trail names.</strong> Each stress tile holds a second layer of the long trails' names, one joined and
smoothed line per name, so a name has room to fit along it.</li>
<li><strong>Base map and contours</strong> are single PMTiles archives {_c(8)} read a piece at a time with HTTP range
requests, served by the web server.</li>
</ul>

</div></details>
"""

ARCH_LIVE_ROWS_OLD = {
    """<tr><th scope="row">Capital Bikeshare (GBFS) <span class="cite">(<a href="#ref-19" aria-label="Source 19">19</a>)</span></th>""":
    f"""<tr><th scope="row">Capital Bikeshare (GBFS) {_c(A["cabi_gbfs"], 19)}</th>""",
    """<tr><th scope="row">WMATA <span class="cite">(<a href="#ref-18" aria-label="Source 18">18</a>)</span></th>""":
    f"""<tr><th scope="row">WMATA {_c(A["wmata"], 18)}</th>""",
    """<tr><th scope="row">Maryland and Virginia work zones (WZDx)</th>""":
    f"""<tr><th scope="row">Maryland and Virginia work zones (WZDx) {_c(A["md_wzdx"])}</th>""",
    """<tr><th scope="row">Maryland Road Closure Reporter</th>""":
    f"""<tr><th scope="row">Maryland Road Closure Reporter {_c(A["mdclosures"])}</th>""",
    """<tr><th scope="row">MPD</th>""":
    f"""<tr><th scope="row">Metropolitan Police Department (MPD) {_c(A["mpd"])}</th>""",
    """<tr><th scope="row">AlertDC</th>""":
    f"""<tr><th scope="row">AlertDC {_c(A["mpd"])}</th>""",
    """<tr><th scope="row">DDOT project advisories</th>""":
    f"""<tr><th scope="row">DDOT project advisories {_c(A["ddot_projects"])}</th>""",
    """<tr><th scope="row">Purple Line construction updates</th>""":
    f"""<tr><th scope="row">Purple Line construction updates {_c(A["purpleline"])}</th>""",
    """<tr><th scope="row">Fairfax County Park Authority park alerts</th>""":
    f"""<tr><th scope="row">Fairfax County Park Authority park alerts {_c(A["fcpa_alerts"])}</th>""",
    """<tr><th scope="row">DDOT TOPS permits</th>""":
    f"""<tr><th scope="row">DDOT TOPS permits {_c(A["tops"])}</th>""",
    """<tr><th scope="row">DDOT ProTrack+ capital projects</th>""":
    f"""<tr><th scope="row">DDOT ProTrack+ capital projects {_c(A["protrack"])}</th>""",
    """<tr><th scope="row">DC Water active work zones</th>""":
    f"""<tr><th scope="row">DC Water active work zones {_c(A["protrack"])}</th>""",
    """<tr><th scope="row">WSSC Water main construction</th>""":
    f"""<tr><th scope="row">WSSC Water main construction {_c(A["protrack"])}</th>""",
    """<tr><th scope="row">National Park Service alerts</th>""":
    f"""<tr><th scope="row">National Park Service alerts {_c(A["mpd"])}</th>""",
    """<tr><th scope="row">NOVA Parks, the C&amp;O Canal and Anne Arundel trail alerts</th><td>Every hour, day and night, a scheduled agent reads every item and closes on the live site the stretches it
can place, a day at a time, extended while the alert stays and ended when it goes; what it cannot place goes to the
owner</td><td>Trail closures in those parks</td></tr>""":
    f"""<tr><th scope="row">About 50 park, trail and county alert pages {_c(A["rm_closure_agent"])}</th><td>Every
hour, day and night, a scheduled agent reads every item and closes on the live site the stretches it can place, a
day at a time, extended while the alert stays and ended when it goes; what it cannot place goes to a reviewer. A page
is read only while its area is served.</td><td>Trail and park closures, from NOVA Parks, the C&amp;O Canal and
Montgomery Parks to the Great Allegheny Passage and Southwest Florida's parks</td></tr>""",
}

ARCH_LIVE_TAIL_OLD = """<p>Feeds are read by the server and cached, so your browser contacts only RouteMaker. Feeds that need a
key keep it on the server. Street photos from Mapillary are fetched through the server too.</p>"""
ARCH_LIVE_TAIL_NEW = """<p>Feeds are read by the server and cached, so your browser contacts only RouteMaker. Feeds that need a
key keep it on the server. Street photos from Mapillary are fetched through the server too. "When asked" and "when
shown" mean the server reads the feed only while someone is looking at it.</p>"""

ARCH_APPS_PLAIN = """<p>RouteMaker installs as an app, with a thin Android shell for rides. Sign-in goes through
Discord, Google or Apple and keeps no token. Your data is kept only when you ask, and other services see the server,
not you.</p>
"""


def _arch_apps_box(seal_figure: str) -> str:
    return f"""<details class="more"><summary>More: Apps, accounts and AI assistants</summary>
<div class="more-body">

<h3 id="apps-app">The app</h3>
<ul>
<li><strong>Installable app.</strong> The site installs as an app. Its service worker keeps the app's own files for
offline starts but never caches routes, tiles or account data unless you choose Keep for offline on a planned route
(up to 10).</li>
<li><strong>Ride on first use.</strong> Ride mode's code loads when a ride starts, or in the background once the page
is idle, and is then kept with the app's other files, so rides start offline. With neither, Start says the ride
needs a connection.</li>
<li><strong>Android app.</strong> A thin Capacitor {_c(15)} shell around the site that adds background location, a
screen wake lock and spoken cues during a ride, a picture-in-picture ride view, a turn card on the lock screen, and
Android's own share sheet for sharing a route or ride.</li>
</ul>
<h3 id="apps-accounts">Accounts and sign-in</h3>
<ul>
<li><strong>Discord</strong> sign-in asks only for the <code>identify</code> scope, your user id
{_c(A["discord_oauth2"])}. <strong>Google or Apple</strong>, where set up, use OpenID Connect {_c(A["oidc_core"])},
asking for nothing past the sign-in itself (Google's <code>openid</code> scope; no scope for Apple).</li>
<li>RouteMaker trades the sign-in code once (for Google at oauth2.googleapis.com, for Apple at appleid.apple.com)
and keeps no token. From Google or Apple it keeps only the account's subject identifier, keyed with HMAC
{_c(A["rfc2104"])}, so the stored value is not the provider's id. Sign-in methods links them to one account.</li>
<li><strong>Usage totals.</strong> The server adds one to a daily count per tool used (routes planned, searches,
rides started, connector tools): each row is a day, a tool's name and a number, with no route, place, account,
internet address or time of day. Connector calls marked as tests and ride links are not counted.</li>
</ul>
<h3 id="apps-kept">What the server keeps, and for how long</h3>
{_who_sees()}
<div class="table-wrap" tabindex="0" role="region" aria-label="What the server keeps">
<table>
<caption>What the server keeps</caption>
<thead><tr><th scope="col">What</th><th scope="col">Where</th><th scope="col">How long</th><th scope="col">Source of the number</th></tr></thead>
<tbody>
<tr><th scope="row">A plan's answer</th><td>Memory only</td><td>2 min (5 for the later look between typed places);
Bikeshare, transit, Walk and Run not at all</td><td>Owner's choice</td></tr>
<tr><th scope="row">Weather and street-photo answers</th><td>Memory only, by rounded point or road</td><td>2 min</td><td>Owner's choice</td></tr>
<tr><th scope="row">Live ride dots, alerts and paths, sealed</th><td>Memory only</td><td>2 min</td><td>Owner's choice</td></tr>
<tr><th scope="row">Tide stations and tides</th><td>Memory, by station</td><td>Station list a day; tides 6 h</td><td>Our default</td></tr>
<tr><th scope="row">An AI assistant's drafts</th><td>Database</td><td>7 days</td><td>Our default</td></tr>
<tr><th scope="row">Shared route</th><td>Database</td><td>1 year after last opened, unless a signed-in sharer picks
Permanently or a date</td><td>Owner's choice</td></tr>
<tr><th scope="row">Saved routes and settings</th><td>Database</td><td>Until you delete them or your account</td><td>Your choice</td></tr>
<tr><th scope="row">Snow and ice reports</th><td>Database, no account</td><td>730 days</td><td>Our default</td></tr>
<tr><th scope="row">Nightly backups</th><td>Server and the operator's own computer, encrypted</td><td>Newest 7</td><td>Our default</td></tr>
<tr><th scope="row">Copies taken just before an update</th><td>Server, not encrypted</td><td>At most 6.5 days</td><td>Our default</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>Snow and ice reports.</strong> A report from Ride (POST /api/winter-reports) is a row of spot (to 5
decimal places, about 3 ft), day and level, with no account, address or time; 30 an hour per address. The map reads
the last week's reports by box, spots to 4 places (about 36 ft).</li>
<li><strong>Backups</strong> are encrypted with age {_c(A["age_spec"])} to the site operator's X25519
{_c(A["rfc7748"])} public key. The private key is kept off the server, so the server can write a backup but never
read one.</li>
</ul>
<h3 id="apps-others">Other services the server contacts</h3>
<ul>
<li><strong>Weather.</strong> For the weather along a route, your browser sends this server a few points on the line
still to ride or, in Roam, where you are. The server rounds each to 0.01 degree, about 0.7 mi [1.1 km], and asks the
National Weather Service {_c(A["nws_api"])} (api.weather.gov: alerts, and for Ride weather its point and gridpoint
forecasts for heat and thunder) and Open-Meteo {_c(A["openmeteo"])} (rain, thunderstorms and wind) about the rounded
points, so they see this server, never you. It holds the answers 2 minutes in memory, logs no point and writes
nothing. For Ride weather it also gets the line every 0.25 mi [400 m] and asks NOAA CO-OPS {_c(A["noaa_coops"])} for
the nearest station's tides by station id only, and leaves tides out if NOAA takes over 3 seconds.</li>
<li><strong>Garmin and Wahoo.</strong> When you connect one in Settings, Account, the server keeps that service's
sign-in token, encrypted under a key that is never in the database. It contacts Garmin (diauth.garmin.com to sign in
and renew the token, apis.garmin.com for the rest) or api.wahooligan.com only to send the routes you choose, read your
account number once, and end the connection when you disconnect or delete your account. Deleting your account also
removes from Wahoo up to 100 routes RouteMaker sent there.</li>
<li><strong>Street photos</strong> from Mapillary are fetched through the server by a box around the road, so
Mapillary sees the server, not you.</li>
</ul>
<h3 id="apps-pages">Featured routes, Network and advocacy, sharing</h3>
<ul>
<li><strong>Featured routes.</strong> Each post, at /routes/ and its name, is a page the server makes whole, so it
reads without JavaScript and link previews see it; a script, /post.js, then draws the live map and charts and turns on
Send to Garmin and Send to Wahoo. A post's route is copied when it is written and kept permanently, owned by no
account; a route that starts, ends or stops near its author's Home is refused. For a post's link picture, an admin's
browser draws the post's map at 1200 by 630 pixels and sends it to the server. Nothing about the reader is kept: the
pages are the same for every reader.</li>
<li><strong>Network and advocacy.</strong> A second blog, at /network/, for analyses of the bike network grouped by
region, with an Atom feed at /network/feed.xml. Its pages are made whole by the server and read without JavaScript;
a script then draws the headline map and turns the places into cards. Each post's maps and charts are kept as PNG or
JPEG with only what draws the picture; a figure can also be drawn live from one of the post's data files, with a
switch back to the picture. Data files (CSV, GeoJSON or JSON) download as they were sent.</li>
<li><strong>Sharing.</strong> A shared route stores the exact line under a random link. Where the route starts, ends
or stops near Home, its preview image leaves out the route and pins inside Home's circle and keeps the map
there.</li>
</ul>
<h3 id="apps-ride">Live ride sharing</h3>
<p>Share ride, Share live, Group Ride and Mass Ride links from the app are end-to-end encrypted: the server passes on
sealed dots, alerts and the leader's path and, except where it keeps the key (below), cannot read them. Nothing about
the method is secret; only the key is {_c(A["rm_ride_seal"])}.</p>
{seal_figure}
<ul>
<li><strong>The key</strong> is 16 random bytes from the browser's cryptographic random source
(<code>crypto.getRandomValues</code> {_c(A["webcrypto"])}), or from the server's (Python's <code>secrets</code>
module) for a ride post's link, written as 22 base64url characters in the link's fragment as <code>k=</code>. An
older link's 32-byte, 43-character key still works. A browser never sends the fragment, the part after #, to any
server {_c(A["rfc3986"])}.</li>
<li><strong>Derivation.</strong> HKDF with SHA-256 {_c(A["rfc5869"])} (salt "routemaker ride seal v1") derives two
things from the key: with info "ride id", 256 bits written as 64 hex digits, the name the server knows the live ride
by; with info "ride key", a 256-bit AES-GCM key that the browser keeps non-extractable (Web Crypto
{_c(A["webcrypto"])}). The ride id cannot be turned back into the key.</li>
<li><strong>Sealing.</strong> Each dot, alert and leader path is written as JSON and padded with spaces to a whole
number of 128 bytes (a dot), 512 bytes (an alert) or 4,096 bytes (a path), so its size gives away neither a role, an
alert's kind nor the length of its words. It is then encrypted with AES-256-GCM {_c(A["nist_gcm"])} under a fresh
random 12-byte nonce, with its kind and the ride id bound in as associated data, so a dot cannot pass as an alert,
nor one ride's data as another's. What is sent is the nonce, the ciphertext and GCM's 128-bit tag, in base64url.</li>
<li><strong>Positions.</strong> Each phone sends its position as its GPS measures it, to 6 decimal places of a degree
(about 4 in [0.1 m]), sealed, and an alert's spot the same way; a leader's route and ridden path go to 5 decimal
places (about 3 ft [1 m]), at most 600 points each. A phone sends nothing outside the map's area. The server refuses
a position or alert that is not sealed, and holds sealed text for 2 minutes, in memory only.</li>
<li><strong>Who is who.</strong> Each phone posts under its own random code for the ride (16 random bytes). A
leader's link also carries <code>lead=</code>, the first 16 bytes of the SHA-256 of the leader's code as 22 base64url
characters, so riders can tell which dot is the leader's; only the leader's phone, which holds the code, can post as
that dot.</li>
<li><strong>What the server still sees:</strong> the ride id, each phone's random code, when and how often phones
send and ask, the padded sizes, each dot's age and which one is the leader's, and the internet address a request
comes from, as for any page. It cannot read a dot, an alert or the leader's live path, except on a ride whose key it
made or was given and keeps: a ride post's Group or Mass Ride link, and a ride link an AI assistant app planned or
opened (kept with that app's draft). A Share ride link, or Share live from a ride (not from Roam), is also a shared
route, so its planned line is kept on the server like any shared link.</li>
</ul>
<h3 id="apps-ai">AI assistants</h3>
<p>RouteMaker has a Model Context Protocol {_c(16)} server, so an AI assistant can find places and plan and revise
routes. Through the site's connector, after you sign in, it can save routes to your account, and Settings, Account,
lists each connected assistant with a Disconnect button; site admins can also have it draft posts. Run on your own
computer, the server plans and writes GPX files only. See <a href="/about/assistants.html">AI assistants</a>.</p>

</div></details>
"""


ARCH_QUALITY = f"""<h2 id="quality">Accessibility and testing</h2>
<p>Accessibility is a requirement: WCAG 2.2 AA, the web's accessibility standard, outside the map, and a non-map way
to do everything. Thousands of automated tests guard each release.</p>
<details class="more"><summary>More: Accessibility and testing</summary>
<div class="more-body">

<ul>
<li><strong>Accessibility</strong> is a requirement, not an extra: WCAG 2.2 AA {_c(17)} for everything outside the
map canvas, nothing shown by color alone, and a non-map way to do every route-shaping action. Screen-reader users and
blind stokers on tandems are part of the intended audience. Accessibility mode adds keyboard map tools.</li>
<li><strong>Tests</strong> (counted on this release's code): about 14,000 Python tests, run against a real PostGIS
database, and about 5,000 front-end tests in some 450 files, run in Node. A browser check drives the app in Chromium
(through Playwright, offline, with the API mocked) for focus order, contrast and screen-reader names.</li>
<li><strong>Route quality.</strong> A route scorecard plans the same 38 trips between public landmarks at each
release and each map rebuild, scores them and compares them with the last run {_c(A["rm_scorecard"])}. It reports;
it does not block a release on its own.</li>
<li><strong>Releases</strong> ship on release branches, are tested as a whole, and are tagged. Each release has
short rider-facing notes.</li>
</ul>

</div></details>
"""

ARCH_PATCHES: list[tuple[str, str, int]] = [
    ("the weekly map rebuild, how a route", "the map rebuild, how a route", 1),
    ('<li><a href="#rebuild">The weekly rebuild</a></li>', '<li><a href="#rebuild">The map rebuild</a></li>', 1),
    # Figures: the rebuild is weekly when scheduled, or run by hand; the web server is not named in them.
    (">Weekly rebuild<", ">Map rebuild<", 4),
    (">Caddy, Django, PostGIS,<", ">Web server, Django, PostGIS,<", 2),
    ("feed a weekly rebuild", "feed a map rebuild", 2),
    ("The server runs Caddy, Django", "The server runs a web server, Django", 2),
    (">Caddy: TLS, files<", ">TLS, files<", 1),
    (">Caddy: TLS,<", ">TLS and<", 1),
    (">new map every week<", ">weekly, or by hand<", 2),
    ("the web server, Caddy. Caddy serves", "the web server. It serves", 2),
    ("A weekly rebuild writes", "A map rebuild writes", 2),
    ("The weekly map rebuild", "The map rebuild", 2),
    # The plan figure: budgets 40 / 50 / 90 s, answers held in memory.
    ("The whole plan has a 40-second budget and an answer is cached for 2 minutes.",
     "An ordinary plan has a 40-second budget (50 to 90 seconds for long rides), and its answer is held in memory"
     " for 2 minutes (5 for a calmer look between typed places).", 2),
    (">A 40-second budget for the whole plan; an answer is cached for 2 minutes.<",
     ">A 40 s budget (up to 90 s on long rides); answers held in memory 2 min.<", 1),
    (">A 40-second budget for the whole plan;<", ">A 40 s budget (90 s for long rides);<", 1),
    (">an answer is cached for 2 minutes.<", ">answers held in memory 2 minutes.<", 1),
    ("Solid arrows are requests; dashed arrows are answers. Signed-out plans are never stored.",
     "Solid arrows are requests; dashed arrows are answers. A plan is held in memory for 2 minutes (5 for a calmer"
     " look between typed places) and never"
     " written to disk unless you save or share it.", 1),
    (ARCH_LIVE_TAIL_OLD, ARCH_LIVE_TAIL_NEW, 1),
    (">The rebuild runs weekly, or on a rented cloud machine when needed",
     ">The rebuild runs weekly when scheduled, or by hand, for example on a rented cloud machine", 1),
    *[(old, new, 1) for old, new in ARCH_LIVE_ROWS_OLD.items()],
]


def _architecture(html: str) -> str:
    for old, new, n in ARCH_PATCHES:
        assert html.count(old) == n, ("architecture", old[:60], html.count(old))
        html = html.replace(old, new)
    html = _between(html, '<p class="lead">', '<div class="glance">', ARCH_LEAD)
    html = _between(html, "<ul>\n<li><strong>Front end:</strong>", '<p class="find">', ARCH_GLANCE)
    html = html.replace('<h2 id="runtime">The running system</h2>\n',
                        '<h2 id="runtime">The running system</h2>\n' + ARCH_RUNTIME_PLAIN, 1)
    html = _between(html, "<details class=\"more\"><summary>More: The running system</summary>",
                    '<div class="table-wrap" tabindex="0" role="region" aria-label="The eight router graphs">',
                    ARCH_RUNTIME_BOX)
    html = html.replace("<caption>The eight router graphs</caption>",
                        "<caption>The eight router graphs (LTS: Level of Traffic Stress)</caption>", 1)
    html = _between(html, '<h2 id="rebuild">The weekly rebuild</h2>\n', '<figure id="fig-rebuild"', ARCH_REBUILD_H2)
    html = _between(html, "<details class=\"more\"><summary>More: The weekly rebuild</summary>",
                    '<figure id="fig-time"', ARCH_REBUILD_BOX_HEAD)
    i, j = _figure_block(html, "time")
    html = html[:j] + _between(html[j:], "\n<p>The base map, contour lines", '<h2 id="request">', ARCH_REBUILD_BOX_TAIL)
    html = html.replace('<h2 id="request">Planning a route</h2>\n',
                        '<h2 id="request">Planning a route</h2>\n' + ARCH_REQUEST_PLAIN, 1)
    html = _between(html, "<details class=\"more\"><summary>More: Planning a route</summary>", '<h2 id="map">',
                    ARCH_REQUEST_BOX)
    html = html.replace('<h2 id="map">Drawing the map</h2>\n', '<h2 id="map">Drawing the map</h2>\n' + ARCH_MAP_PLAIN, 1)
    i, j = _figure_block(html, "layers")
    html = html[:j] + "\n" + ARCH_MAP_BOX + html[j:].lstrip("\n").replace("<h2 id=\"live\">", "\n<h2 id=\"live\">", 1)
    live_p = ("<p>Closures, bikeshare docks, transit and park alerts are read by the server, from every 45 seconds to"
              " every 6 hours, and cached, so your browser talks only to RouteMaker.</p>\n")
    assert html.count(live_p) == 1
    html = html.replace(live_p, live_p + _live_flow() + "\n", 1)
    i, j = _figure_block(html, "ride-seal")
    seal = html[i:j]
    html = _between(html, '<p>RouteMaker installs as an app, has a thin Android shell', '<h2 id="quality">',
                    ARCH_APPS_PLAIN + _arch_apps_box(seal))
    html = _between(html, '<h2 id="quality">', '<h2 id="sources">', ARCH_QUALITY)
    return _append_sources(html, 20, ARCH_NEW_SOURCES)


# ---- assistants ---------------------------------------------------------------------------
# The whole lead, shorter (the simplicity review, 2026-12-22).
AS_LEAD = """<p class="lead">Plan RouteMaker routes from an AI assistant such as Claude. Describe the ride in your own
words. The assistant plans it, sends a link to check it in the app, changes it when you ask, and saves it when you
say so. Roads are rated by Level of Traffic Stress (LTS): 1 is calmest, 4 busiest.</p>"""
# At a glance: rider bullets only; test plans and admin posts are under "What it can and cannot see".
AS_GLANCE_START = "<li>Ask for a route in your own words"
AS_GLANCE = """<li>Ask for a route in your own words, for example a 100 mile loop around DC on low-stress roads that
never strays more than 5 miles from Metro.</li>
<li>The assistant plans through the same route request as the app, so the route is exactly what the app
would plan.</li>
<li>Every route is a draft with a link to open it in the app. Nothing is saved until you say so; drafts are kept a
week in Load route.</li>
<li>It can add, read, tag, archive and restore your routes when you ask, but never renames or deletes them on its
own.</li>
"""


AS_GLANCE_ADMIN_OLD = "Instance admins can also have it write draft Featured routes and Network and advocacy posts.</li>"
AS_GLANCE_ADMIN_NEW = "Site admins can also have it write draft posts for the site's two blogs.</li>"

AS_WHAT = f"""<h2 id="what">What it is</h2>
<p>RouteMaker speaks the Model Context Protocol (MCP) {_c(1)}, an open standard that lets an AI assistant use outside
tools. Claude on the web and the phone apps connect to the site itself; assistant apps on your own computer can run
RouteMaker's server there {_c(2)}.</p>
"""

AS_WHAT_BOX = f"""<details class="more"><summary>More: What it is</summary>
<div class="more-body">

<p>Either way, the assistant goes through the same route request the app makes {_c(3)}, so a route has the same
ratings, costs, closures and ride types as one planned in the app.</p>
<ul>
<li><strong>On the web</strong> the connector answers at the site's <code>/mcp</code> path over MCP's Streamable HTTP
transport {_c(S["mcp_transports"])} in its plainest form: each POST carries one JSON-RPC message and gets one JSON
answer, with no stream and no session. The same tool code runs inside the site and calls the planning API in-process
as the signed-in rider, so each rider counts against their own limits (60 plans a minute, our default), not the
assistant company's shared address. Drafts are kept in the database for a week (our default).</li>
<li><strong>On your own computer</strong> the server speaks MCP over stdio (newline-delimited JSON-RPC 2.0)
{_c(S["mcp_transports"])} and plans through the site's public API over HTTP. Its drafts live only in that process's
memory.</li>
</ul>

</div></details>
"""

AS_ASKING_PLAIN_OLD_START = "<p>Ask in your own words, look at the draft in the app, ask for changes, and say save when it is right."
AS_ASKING_PLAIN = """<p>Ask in your own words, look at the draft in the app, ask for changes, and say save when it is
right. The assistant chooses the ride type and settings that fit what you ask, and you can name them yourself. For a
shorter one-way ride it can also say why the route goes the way it does.</p>
"""

AS_ASKING_BOX_HEAD = """<details class="more"><summary>More: Asking for a route</summary>
<div class="more-body">

<p>Assistants that offer ready-made prompts list five: <strong>Plan a commute</strong>, <strong>Family trail
ride</strong>, <strong>Loop of N miles</strong>, <strong>Bike plus Metro</strong> and <strong>Plan a mass
ride</strong>.</p>
<p><strong>Why it goes this way.</strong> A one-way bike route of up to 25 mi between its points, in straight lines
(our default), says why it goes the way it does when there is time for the extra plan: how much longer it is than
Fast's route through the same points, how many fewer busy miles, and up to three busy roads it leaves, such as "leaves
Georgia Avenue (LTS 4) for the Metropolitan Branch Trail". That plans the same points once more on the server.</p>
"""

AS_SETTINGS_OLD = """<p>Every ride type the app has is available, bikeshare and bike plus transit included, with every
setting: traffic stress, hills, target distance, ride time, trails, Surface (Paved only, Paved and gravel, Easy MTB trails or MTB trails up to a level), rider weight, riding speed, cargo,
trail levels, the bikeshare bike and where to end, and departure time. Each answer gives the distance,
time, climbing and how much of the route is on each stress level, the roads it takes in order (with miles, stress
level and designations such as Montgomery County Rustic Roads, scenic byways, the East Coast Greenway
and US Bicycle Routes), the busy stretches on stress level 3 and above, the very-high-stress junctions
and any small detours, so the assistant can tell you the busy parts before you open the route, and a link, kept for a week, that opens
that exact route in the app. You can change the route in the app yourself and paste the
page's address back: the assistant picks it up as a new draft. On the traffic slider, 70 is the app's
Default and 80 keeps to low-stress ways unless avoiding them takes much longer; above 80 the calm
search runs, which is slower on a long ride.</p>"""
AS_SETTINGS_NEW = """<p>Every ride type the app has is available, bikeshare and bike plus transit included, with every setting:</p>
<ul>
<li>traffic stress, hills, target distance, ride time and departure time;</li>
<li>trails, trail levels and Surface (Paved only, Paved and gravel, Easy MTB trails or MTB trails up to a level);</li>
<li>rider weight, riding speed and cargo;</li>
<li>the bikeshare bike and where to end.</li>
</ul>
<p>On the traffic slider, 70 is the app's Default and 80 keeps to low-stress ways unless avoiding them takes much
longer; above 80 the calm search runs, which is slower on a long ride (our defaults).</p>
<p>Each answer gives the distance, time, climbing and how much of the route is on each stress level; the roads it
takes in order, with miles, stress level and designations such as Montgomery County Rustic Roads, scenic byways, the
East Coast Greenway and US Bicycle Routes; the busy stretches at LTS 3 and above, the very-high-stress junctions and
any small detours; and a link, kept for a week, that opens that exact route in the app. You can change the route in
the app yourself and paste the page's address back: the assistant picks it up as a new draft.</p>"""

AS_SPUR_OLD = "Where the route would reach a via point by riding out and back 0.2 mi [0.3 km] or more, the point is"
AS_SPUR_NEW = "Where the route would reach a via point by riding out and back 0.2 mi [0.3 km] or more (our default), the point is"

AS_TOOLS_PLAIN = f"""<p>The assistant has about two dozen tools: find places, plan and change routes, check closures,
weather and climbs, and save to My routes when you ask. Five more help make the case for a street change
(<a href="#advocacy">below</a>). It changes your saved routes only when you ask, and never renames or deletes one by
itself.</p>
<p>In Claude and other apps that show MCP Apps {_c(S["mcp_apps"])}, a planned route appears right in the chat: a map
colored by traffic stress and an elevation chart, with buttons to open it, get its GPX file or save it.</p>
"""

AS_TOOLS_BOX_EXTRA = """<p>Only <code>save_route</code> adds to My routes and only <code>organize_route</code> tags, archives or
restores a saved route, each only when you ask; <code>archive_draft</code> only hides the assistant's own drafts.
Site admins get six more tools on the web: <code>draft_route_post</code> and <code>draft_network_post</code> write
draft posts that only admins see, and four tools serve the park-closure agent. In an app that shows MCP Apps, the
route's card also offers a picture on the web, and on a Mass Ride the map and graphs show rider flow and the corkers
needed, with the junctions to cork marked. Other assistant apps get the same answer as text.</p>
"""

PLAN_ROUTE_CELL_START = '<tr><th scope="row"><code>plan_route</code></th><td>Plans through 2 to 200 points'
PLAN_ROUTE_CELL_NEW = """<tr><th scope="row"><code>plan_route</code></th><td>Plans a route through 2 to 200 points on
any ride type and setting, and reports what it rides; see <a href="#plan-route">plan_route in detail</a>
below.</td></tr>
"""

PLAN_ROUTE_TABLE = """<div class="table-wrap" tabindex="0" role="region" aria-label="plan_route in detail">
<table id="plan-route">
<caption>plan_route in detail</caption>
<thead><tr><th scope="col">Part</th><th scope="col">What it does</th></tr></thead>
<tbody>
<tr><th scope="row">Points</th><td>2 to 200 places, station names or coordinates. Rebalance Ride takes the start alone
and finds the crowded dock and one that needs bikes; Walk and the transit ride types take a start, up to 3 stops and
an end, with no via points; Bikeshare a start and an end. A town typed by name, such as "Leesburg, VA", is found ahead
of same-named streets and shops (our default). <code>exact_points</code> ("start", "end", "vias" or a point's number)
keeps those points exactly where they are, as Plan's Exact spot box does.</td></tr>
<tr><th scope="row">Loops</th><td>As a loop if asked, except on Bikeshare, Rebalance Ride, Mass Ride, Walk and the
transit ride types.</td></tr>
<tr><th scope="row">Figures</th><td>Distance, time, climbing and the share on each stress level; the bikeshare or
transit plan on those ride types; the unpaved miles; the minutes waiting at signals and stop signs; the miles,
minutes, climb and busy miles between stops (for food, water or an overnight stop); and where the steep grades and
hazards such as cobbles and rails are.</td></tr>
<tr><th scope="row">What it rides</th><td>Its roads in order with miles, stress level and any scenic designation;
where it is at LTS 3 or above (leaving out a busy bit of 0.1 mi [160 m] or less at a Metro station end, our default);
its very-high-stress junctions; and small detours where it leaves a road and comes back to it.</td></tr>
<tr><th scope="row">Closures and notices</th><td>The closures on and around the route, with a warning whenever the
route rides through one (a blocked bike lane is listed, not warned about), naming any stop or via point on a closed
stretch; the notices to check at the ride's time, such as park alerts and deer-management closures; and the permits
and planned work along it (DDOT permits, DDOT ProTrack+, DC Water, WSSC Water) that may close the road or bike lane in
their window, with miles, source and link. Those are never routed around.</td></tr>
<tr><th scope="row">Metro</th><td>Can check the distance from Metro and add stations where the route strays.</td></tr>
<tr><th scope="row">Training</th><td>Where efforts can run with no stop, signal, busy crossing, sharp turn, descent or
LTS 4 road; how many sets fit in one session; and which climbs suit up-and-back repeats.</td></tr>
<tr><th scope="row">Errands</th><td>For an alleycat or errands, keeps the start and finish and rides the checkpoints
between in the quickest order.</td></tr>
<tr><th scope="row">Mass Ride</th><td>Takes the ride size; says what that size needs, the narrowest point, the narrow
stretches by street and the corkers, so an assistant can move a via point onto a wider street and plan again.</td></tr>
<tr><th scope="row">Options</th><td>Time the route at your own pace; weigh waits at lights and stop signs more than
the ride type does (up to five times); leave out a road; follow a line you already have.</td></tr>
<tr><th scope="row">Alternatives</th><td>The other routes its search found at the same settings, each as its own draft
with its extra miles and minutes against the chosen route. Past 19 mi [30 km], other named calm corridors through the
trip's middle instead.</td></tr>
<tr><th scope="row"><code>think</code></th><td>For a trip that can wait, looks longer for a calmer route; the assistant
asks again later.</td></tr>
</tbody>
</table>
</div>
"""

AS_ADVOCACY_TOOLS_OLD = "of fix, after Furth,\nMekuria and Nixon's 2016 study of calm islands."
AS_ADVOCACY_PATCHES = [
    ("""<tr><th scope="row"><code>who_lives_along</code></th><td>The Census Bureau's figures for the census tracts
along a street or corridor,""",
     f"""<tr><th scope="row"><code>who_lives_along</code></th><td>The Census Bureau's American Community Survey
2020-2024 five-year figures {_c(S["census_acs5"])} for the census tracts within 0.25 mi (up to 1 mi if asked) of a
street or corridor given as 2 to 20 points,""", 1),
    ("""Each gap gives the intersections at it as
the raters found them: its control, and the level and wait to cross, to turn
left and to go along. Ranked by the calm miles fixing each would join for each mile of fix, after Furth,
Mekuria and Nixon's 2016 study of calm islands.""",
     f"""Each gap gives the intersections at it as
the raters found them: its control, and the level and wait to cross, to turn
left and to go along. Ranked by the calm miles of the smaller island it would join, per mile of fix, with a crossing
counted as 0.05 mi of fix and islands under a quarter mile left out (our defaults, unmeasured), after Furth, Mekuria
and Nixon's study of calm islands {_c(S["furth2016"], S["rm_gap_list"])}.""", 1),
    ("or a short busy stretch (up to about a third of a mile) between two\nislands.",
     "or a short busy stretch (up to about a third of a mile, our default) between two\nislands.", 1),
]

AS_ADVOCACY_PLAIN_OLD_END = "They read and plan only: nothing is saved or kept as a draft.</p>\n"

AS_REACH = f"""<h2 id="reach">What it can and cannot see</h2>
<p>On the web, the assistant can plan routes, save the ones you ask for, and read, tag or archive your saved routes
when you ask. It never renames a route or deletes one by itself. Run on your own computer, it can only plan and write
GPX files.</p>
"""

AS_REACH_BOX = f"""<details class="more"><summary>More: What it can and cannot see</summary>
<div class="more-body">

<ul>
<li><strong>Sign-in on the web.</strong> The connection uses OAuth 2.1 {_c(5)}, still an IETF draft, with PKCE
{_c(S["rfc7636"])}: your assistant app finds the sign-in through the metadata at
<code>/.well-known/oauth-protected-resource</code> {_c(S["rfc9728"])} and
<code>/.well-known/oauth-authorization-server</code> {_c(S["rfc8414"])}, registers itself at
<code>/oauth/register</code> (dynamic client registration {_c(5)}), sends you to <code>/oauth/authorize</code>, where
you sign in to RouteMaker as usual and choose Allow, and trades the code at <code>/oauth/token</code>. Only the
authorization-code and refresh-token grants are offered, the PKCE method must be S256, and the one scope is
<code>routes</code>.</li>
<li><strong>Tokens.</strong> RouteMaker keeps only SHA-256 fingerprints of the code and the tokens, never the
tokens themselves. A sign-in code lasts 5 minutes and an access token an hour; the refresh token is replaced at each
use and lasts 30 days from then, so a connection unused for 30 days has to be connected again (our defaults). A
refresh token used twice within a minute (two chats at once) gets the same new pair; used again later, it ends the
connection.</li>
<li><strong>What a connection may do</strong> was widened twice, and a connection keeps what it was allowed when you
chose Allow: one allowed before the connector could read routes cannot read them, and an older one cannot tag,
archive or replace them (a save to a full account is then refused rather than deleting an archived route), until you
disconnect it and connect again.</li>
<li><strong>On your own computer</strong>, the server does not sign in, so it cannot save to My routes: it plans
and writes GPX files. To keep a route, open its link and press Save in the app.</li>
<li><strong>Test plans.</strong> Plans an assistant makes only to test the app are archived and left out of Load
route.</li>
<li><strong>Site admins</strong> can also have the connector write a Featured routes post, always as a draft that
only admins see. Publishing it is still an admin's choice in the admin, and the connector cannot change a post once
it has left draft.</li>
<li><strong>Your conversation</strong> is between you and your assistant app, under that app's own terms.
RouteMaker sees the routes it is asked to plan, as it does for the app.</li>
</ul>

</div></details>
"""

AS_CONNECT_STEPS_OLD = """<li>In Claude, open <strong>Settings &gt; Connectors &gt; Add custom connector</strong>.</li>"""
AS_CONNECT_STEPS_NEW = f"""<li>In Claude, open the <strong>Connectors</strong> page, choose <strong>+ Add</strong>, then
<strong>Add custom connector</strong> {_c(S["claude_connectors"])}.</li>"""

AS_PHOTO_OLD = """<li>The assistant can describe up to 20 photos you showed it, each with alt text, an optional
caption and the section it goes under, and gets an upload link for each, where it can send the photo itself
as a JPEG (at most 2048 px a side and 900 KB), once, within 24 hours and only while the post is a draft, with the
spot it was taken when the file has none. A described photo it does not send waits on the draft's page, under
<strong>For admins</strong>, <strong>Photos</strong>, for an admin to add its file. Asking again with replace swaps the photos still waiting for their file for the new descriptions;
photos already added stay.</li>"""
AS_PHOTO_NEW = """<li>Photos: up to 20, each described with alt text, an optional caption and its section.</li>
<li>Each photo gets an upload link: a JPEG of at most 2048 px a side and 900 KB, sent once, within 24 hours, while the
post is a draft, with the spot it was taken when the file has none.</li>
<li>A photo not sent waits on the draft's page, under <strong>For admins</strong>, <strong>Photos</strong>, for an
admin to add its file. Asking again with replace swaps the photos still waiting for the new descriptions; photos
already added stay.</li>"""

AS_LIMITS = f"""<h2 id="limits">Limits</h2>
<p>The planner works from Pittsburgh and Baltimore to Richmond and the northern Shenandoah Valley, and in Southwest
Florida (one area per route). A long loop can take a while: up to a minute per request on the web, a few minutes on
your own computer.</p>
<details class="more"><summary>More: Limits</summary>
<div class="more-body">

<ul>
<li><strong>Coverage.</strong> Points outside the areas the site serves are refused.</li>
<li><strong>Time on the web.</strong> One tool call may spend 55 seconds, and leaves 15 of them for saving and drawing
after a long plan (our defaults). A long loop may be planned in fewer rounds; the answer says when it stopped early,
and asking for a revision can still fix it. Each plan of a long ride can take up to 50 seconds, or 90 for one at
Trailmaxxing's top {_c(3)}.</li>
<li><strong>Time on your own computer.</strong> One route request may wait 120 seconds (our default). If the
assistant gives up first, raise its tool timeout (Claude Code: <code>MCP_TOOL_TIMEOUT=600000</code>, in
milliseconds) or ask for fewer plans.</li>
<li><strong>Calls sent together.</strong> Their place searches wait their turn, about 4 seconds in all per request
(our default). A busy route planner is waited out once, for the time it asks and at most 30 seconds; past that the
assistant is told to try again shortly. A long trip the planner puts behind shorter ones is told at once to ask again
in 15 seconds (our default); after 90 seconds of waiting it is planned however busy the planner is.</li>
<li><strong>Changes in between.</strong> If closures or the map change between planning and opening the route in
the app, a route planned again may differ a little. A saved route keeps the line exactly as planned.</li>
</ul>

</div></details>
"""

AS_RIDE_CONDITIONS_OLD = "through the site's own weather check (points rounded, nothing kept).</td></tr>"
AS_RIDE_CONDITIONS_NEW = ("through the site's own weather check (points rounded to about 0.7 mi; answers held in"
                          " memory 2 minutes, never written to disk).</td></tr>")

AS_PATCHES: list[tuple[str, str, int]] = [
    ("""<p>Most riders want the connector: on claude.ai or a Claude phone app, add RouteMaker as a
connector and sign in, and it plans routes and saves the ones you ask for to My routes. Running the
server on your own computer, from a copy of the code, plans the same routes but only writes GPX files.
The table compares the two.</p>""", """<p>Most riders want the connector: add RouteMaker on claude.ai or the Claude app, sign in, and it
plans routes and saves the ones you ask for. Running the server yourself plans the same routes but only writes GPX
files. The table compares the two.</p>""", 1),
    # The list is the same for everyone: the app leaves out the spots answered on that device.
    ("""Lists the survey spots near a point, nearest first,
leaving out those you have answered: each one's road,""", """Lists the survey spots near a point, nearest first,
the same list for everyone: each one's road,""", 1),
    ("Lists the categorised climbs near a point", "Lists the categorized climbs near a point", 1),
    (AS_GLANCE_ADMIN_OLD, AS_GLANCE_ADMIN_NEW, 1),
    (AS_SETTINGS_OLD, AS_SETTINGS_NEW, 1),
    (AS_SPUR_OLD, AS_SPUR_NEW, 1),
    (AS_CONNECT_STEPS_OLD, AS_CONNECT_STEPS_NEW, 1),
    (AS_PHOTO_OLD, AS_PHOTO_NEW, 1),
    (AS_RIDE_CONDITIONS_OLD, AS_RIDE_CONDITIONS_NEW, 1),
    *AS_ADVOCACY_PATCHES,
    ("rescales the ring once if the loop is more than 12% off the target length",
     "rescales the ring once if the loop is more than 12% off the target length (our default)", 2),
    ("It makes up to 4 plans by default, 6 at most,", "It makes up to 4 plans by default, 6 at most (our defaults),", 2),
    ("<li>The site plans at most 124 mi [200 km] of straight lines between points,",
     "<li>The site plans at most 124 mi [200 km] of straight lines between points (our default),", 1),
    ("<h3 id=\"mcp-posts\">Featured routes posts, for instance admins</h3>",
     "<h3 id=\"mcp-posts\">Featured routes posts, for site admins</h3>", 1),
    ("<h3 id=\"mcp-network-posts\">Network and advocacy posts, for instance admins</h3>",
     "<h3 id=\"mcp-network-posts\">Network and advocacy posts, for site admins</h3>", 1),
    ("<p>Signed in as an instance admin, the connector", "<p>Signed in as a site admin, the connector", 1),
    ("<td>Instance admins only, on the web", "<td>Site admins only, on the web", 3),
    ('<li id="ref-5">' + sources.cite_all("oauth21") + "</li>",
     '<li id="ref-5">' + sources.cite_all(("oauth21_draft", "rfc7591_dt")) + "</li>", 1),
]


def _assistants(html: str) -> str:
    for old, new, n in AS_PATCHES:
        assert html.count(old) == n, ("assistants", old[:60], html.count(old))
        html = html.replace(old, new)
    html = _between(html, '<p class="lead">', '\n\n<div class="glance">', AS_LEAD)
    html = _between(html, AS_GLANCE_START, '</ul>\n<p class="find">', AS_GLANCE)
    html = _between(html, '<h2 id="what">What it is</h2>', '<figure id="fig-mcp-paths"', AS_WHAT)
    html = _between(html, "<details class=\"more\"><summary>More: What it is</summary>", '<h2 id="asking">', AS_WHAT_BOX)
    html = _between(html, AS_ASKING_PLAIN_OLD_START, '<figure id="fig-mcp-drafts"', AS_ASKING_PLAIN)
    html = _between(html, "<details class=\"more\"><summary>More: Asking for a route</summary>", "\n<p>Things you might ask:</p>",
                    AS_ASKING_BOX_HEAD)
    html = _between(html, '<p>The assistant has twenty-four tools for planning routes', '<details class="more"><summary>More: What an assistant can do</summary>',
                    AS_TOOLS_PLAIN)
    html = html.replace('<details class="more"><summary>More: What an assistant can do</summary>\n<div class="more-body">\n\n',
                        '<details class="more"><summary>More: What an assistant can do</summary>\n<div class="more-body">\n\n'
                        + AS_TOOLS_BOX_EXTRA, 1)
    html = _between(html, PLAN_ROUTE_CELL_START, '<tr><th scope="row"><code>reach</code></th>', PLAN_ROUTE_CELL_NEW)
    i = html.index('<h2 id="advocacy">')
    tools_end = html.rindex("</table>\n</div>\n", 0, i) + len("</table>\n</div>\n")
    html = html[:tools_end] + PLAN_ROUTE_TABLE + html[tools_end:]
    assert html.count(AS_ADVOCACY_PLAIN_OLD_END) == 1
    html = html.replace(AS_ADVOCACY_PLAIN_OLD_END, AS_ADVOCACY_PLAIN_OLD_END + _gaps() + "\n", 1)
    html = _between(html, '<h2 id="reach">', '<figure id="fig-mcp-reach"', AS_REACH)
    i, j = _figure_block(html, "mcp-reach")
    html = html[:i] + _mcp_reach() + html[j:]
    html = _between(html, "<details class=\"more\"><summary>More: What it can and cannot see</summary>", '<h2 id="connect">',
                    AS_REACH_BOX)
    html = _between(html, '<h2 id="limits">', '<h2 id="sources">', AS_LIMITS)
    return _append_sources(html, 5, ASSIST_NEW_SOURCES)


# page name -> [(old, new, count)], applied in order after v470 (the whole-section rewrites are in
# _architecture and _assistants, each asserted the same way).
PATCHES: dict[str, list[tuple[str, str, int]]] = {"architecture": ARCH_PATCHES, "assistants": AS_PATCHES}


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    if name == "architecture":
        return _architecture(html)
    if name == "assistants":
        return _assistants(html)
    return html

