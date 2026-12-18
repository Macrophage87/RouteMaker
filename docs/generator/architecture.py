from html import escape
import common

from common import NARROW_LH, NARROW_W, Refs, arrow, box, figure, page, path_arrow, table, text
import glance

# v0.12.2 (#469) retired the save-only key: only the site's connector saves.
ARCH_AI = ("""assistant can find places and plan and revise routes. Through the site's connector, after you sign
in, it can save routes to your account, and Settings lists each connected assistant with a Disconnect
button; instance admins can also have it draft Featured routes posts. Run on your own computer, the
server plans and writes GPX files only.""" if common.V122 else """assistant can find places, plan and revise routes and save them to your account with a save-only key.
From version 0.10.0 assistants can also connect to the site directly after you sign in, and Settings
lists each connected assistant with a Disconnect button.""")

# v0.12.0: Connect Garmin and Connect Wahoo keep a sign-in token on the server.
NAMES = [n for n, on in [("Garmin", common.V12), ("Wahoo", common.WAHOO)] if on]
HOSTS = [h for h, on in [("Garmin (diauth.garmin.com to sign in and renew the token, apis.garmin.com for the rest)", common.V12), ("api.wahooligan.com", common.WAHOO)] if on]
# v0.12.4: the link preview keeps the base map in Home's circle (f563a751); the app's share sheet (#516).
PREVIEW_HOME = ("Where the route starts, ends or stops near Home, its preview image leaves out the route and "
                "pins inside Home's circle and keeps the map there."
                if common.V124 else "Its preview image hides the area around Home.")
ANDROID_SHARE = (", and, from its next update, Android's own share sheet for sharing a route or ride"
                 if common.V124 else "")
WAHOO_DELETE = " Deleting your account also removes from Wahoo up to 100 routes RouteMaker sent there." if common.WAHOO else ""
DEVICE_ITEM = (f"""
<li><strong>{' and '.join(NAMES)}.</strong> When you connect {' or '.join(NAMES)} in Settings, the server
keeps that service's sign-in token, encrypted under a key that is never in the database. It contacts
{' or '.join(HOSTS)} only to send the routes you choose, read your account number once, and end the
connection when you disconnect or delete your account.{WAHOO_DELETE}</li>""" if common.V12 else "")

# v0.12.1 (#445): weather along the route.
WEATHER_ITEM = ("""
<li><strong>Weather.</strong> For the weather along a route, your browser sends this server a few points on the
line still to ride or, in Roam, where you are. The server rounds each to 0.01 degree, about 0.7 mi [1.1 km], and asks api.weather.gov (the
National Weather Service's alerts) and api.open-meteo.com (Open-Meteo's rain forecast) about the rounded points,
so they see this server, never you. It keeps the answers 2 minutes in memory, logs no point and writes
nothing.</li>""" if common.V121 else "")
# v0.12.1 (#456): Featured routes pages.
FEATURED_ITEM = ("""
<li><strong>Featured routes.</strong> Each post, at /routes/ and its name, is a page the server makes whole, so it
reads without JavaScript and link previews see it; a script, /post.js, then draws the live map and charts and turns on
Send to Garmin and Send to Wahoo. A post's route is copied when it is written and kept permanently, owned by no
account; a route that starts, ends or stops near its author's Home is refused. For a post's link picture, an admin's
browser draws the post's map at 1200 by 630 pixels and sends it to the server. Nothing about the reader is kept:
the pages are the same for every reader.</li>""" if common.V121 else "")
R = Refs([
    ("repo", 'RouteMaker source code, MIT license. <a href="https://github.com/Macrophage87/RouteMaker">github.com/Macrophage87/RouteMaker</a>; the original specification: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/PLAN.md">PLAN.md</a>; operations guide: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/OPERATIONS.md">docs/OPERATIONS.md</a>'),
    ("valhalla", 'Valhalla routing engine, version 3.9.1. <a href="https://github.com/valhalla/valhalla">github.com/valhalla/valhalla</a>; Lua tag transform and graph build: <a href="https://valhalla.github.io/valhalla/">valhalla.github.io</a>'),
    ("geofabrik", 'Geofabrik OpenStreetMap extracts. <a href="https://download.geofabrik.de/">download.geofabrik.de</a>; OpenStreetMap data © OpenStreetMap contributors, ODbL. <a href="https://www.openstreetmap.org/copyright">openstreetmap.org/copyright</a>'),
    ("osmium", 'Osmium tool and PyOsmium, for merging, clipping and reading OpenStreetMap files. <a href="https://osmcode.org/">osmcode.org</a>'),
    ("usgs", 'USGS 3D Elevation Program. <a href="https://www.usgs.gov/3d-elevation-program">usgs.gov/3d-elevation-program</a>'),
    ("postgis", 'PostgreSQL and PostGIS, including <code>ST_AsMVT</code> for vector tiles. <a href="https://postgis.net/docs/ST_AsMVT.html">postgis.net</a>'),
    ("mvt", 'Mapbox Vector Tile specification. <a href="https://github.com/mapbox/vector-tile-spec">github.com/mapbox/vector-tile-spec</a>'),
    ("pmtiles", 'PMTiles, a single-file tile archive read with HTTP range requests, and the Protomaps base map. <a href="https://docs.protomaps.com/pmtiles/">docs.protomaps.com/pmtiles</a>; <a href="https://protomaps.com/">protomaps.com</a>'),
    ("maplibre", 'MapLibre GL JS. <a href="https://maplibre.org/">maplibre.org</a>'),
    ("django", 'Django and Django Ninja. <a href="https://www.djangoproject.com/">djangoproject.com</a>; <a href="https://django-ninja.dev/">django-ninja.dev</a>'),
    ("procrastinate", 'Procrastinate, a PostgreSQL-backed task queue. <a href="https://procrastinate.readthedocs.io/">procrastinate.readthedocs.io</a>'),
    ("caddy", 'Caddy web server. <a href="https://caddyserver.com/">caddyserver.com</a>'),
    ("photon", 'Photon geocoder by komoot. <a href="https://github.com/komoot/photon">github.com/komoot/photon</a>'),
    ("gdal", 'GDAL, including <code>gdal_contour</code>. <a href="https://gdal.org/">gdal.org</a>'),
    ("capacitor", 'Capacitor, the Android app shell. <a href="https://capacitorjs.com/">capacitorjs.com</a>'),
    ("mcp", 'Model Context Protocol. <a href="https://modelcontextprotocol.io/">modelcontextprotocol.io</a>'),
    ("wcag", 'W3C, Web Content Accessibility Guidelines 2.2. <a href="https://www.w3.org/TR/WCAG22/">w3.org/TR/WCAG22</a>'),
    ("gtfs", 'GTFS static and realtime transit data. <a href="https://gtfs.org/">gtfs.org</a>'),
    ("gbfs", 'General Bikeshare Feed Specification. <a href="https://gbfs.org/">gbfs.org</a>'),
])
c = R.c

LH = NARROW_LH


def nbox(x, y, w, h, bold, small=(), cls="bx", rx=6):
    """A narrow-layout box: some bold lines, then some small lines, centered."""
    lines = [("tb", t) for t in bold] + [("ts", t) for t in small]
    out = [f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>']
    top = y + h / 2 - (len(lines) - 1) * LH / 2 + 5.5
    for i, (c_, t) in enumerate(lines):
        out.append(f'<text class="{c_}" x="{x + w / 2}" y="{top + i * LH:.1f}" text-anchor="middle">{escape(t)}</text>')
    return "\n".join(out)


def halo(x, y, s, cls="ts", anchor="start"):
    return (f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}" '
            f'style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">{escape(s)}</text>')

# ---- Figure: runtime components ----------------------------------------------------------
F = "runtime"
rt = []
rt.append(box(10, 150, 150, 70, ["Your browser", "or the Android app"], "bxa"))
rt.append(box(220, 150, 140, 70, ["Web server", "Caddy: TLS, files"]))
rt.append(box(420, 150, 160, 70, ["App server", "Django + Ninja"], "bxa"))
rt.append(box(420, 20, 160, 60, ["Static files", "app, base map, contours"]))
rt.append(box(660, 20, 190, 60, ["Routers: Valhalla", "six map variants"]))
rt.append(box(660, 100, 190, 50, ["Place search", "Photon"]))
rt.append(box(660, 170, 190, 60, ["Database", "PostgreSQL + PostGIS"]))
rt.append(box(660, 250, 190, 60, ["Background worker", "closures, feeds, backups"]))
rt.append(box(420, 280, 160, 60, ["Live data", "bikeshare, transit, alerts"]))
rt.append(box(660, 330, 190, 60, ["Weekly rebuild", "new map every week"]))
rt.append(arrow(F, 162, 185, 218, 185))
rt.append(arrow(F, 362, 185, 418, 185))
rt.append(path_arrow(F, "M290,148 L290,50 L418,50"))
rt.append(path_arrow(F, "M582,165 L620,165 L620,50 L658,50"))
rt.append(arrow(F, 582, 175, 658, 125))
rt.append(arrow(F, 582, 195, 658, 200))
rt.append(arrow(F, 500, 222, 500, 278))
rt.append(arrow(F, 755, 248, 755, 232))
rt.append(path_arrow(F, "M852,360 L890,360 L890,50 L852,50", dashed=True))
rt.append(path_arrow(F, "M890,200 L852,200", dashed=True))
rt.append(text(898, 280, "new map", "ts"))


def runtime_narrow():
    N = "runtime-n"
    g = [nbox(10, 8, 300, 54, ["Your browser"], ["or the Android app"], "bxa")]
    g.append(arrow(N, 80, 62, 80, 86))
    g.append(nbox(10, 90, 140, 74, ["Web server"], ["Caddy: TLS,", "files"]))
    g.append(nbox(170, 90, 140, 74, ["Static files"], ["app, base map,", "contours"]))
    g.append(arrow(N, 150, 127, 168, 127))
    g.append(arrow(N, 80, 164, 80, 188))
    g.append(nbox(10, 192, 300, 54, ["App server"], ["Django + Ninja"], "bxa"))
    deps = [(["Routers: Valhalla"], ["six map variants"]), (["Place search"], ["Photon"]),
            (["Live data"], ["bikeshare, transit, alerts"]), (["Database"], ["PostgreSQL + PostGIS"])]
    y = 266
    mids = {}
    for bold, small in deps:
        g.append(nbox(40, y, 250, 54, bold, small))
        mids[bold[0]] = y + 27
        g.append(arrow(N, 22, y + 27, 38, y + 27))
        y += 66
    g.append(f'<path class="ar" d="M22,246 L22,{mids["Database"]}"/>')
    wy = y + 14
    g.append(nbox(40, wy, 250, 54, ["Background worker"], ["closures, feeds, backups"]))
    g.append(arrow(N, 165, wy, 165, y - 10))
    ry = wy + 54 + 34
    g.append(nbox(40, ry, 250, 54, ["Weekly rebuild"], ["new map every week"]))
    g.append(path_arrow(N, f"M290,{ry + 27} L306,{ry + 27} L306,{mids['Routers: Valhalla']} L292,{mids['Routers: Valhalla']}", dashed=True))
    g.append(path_arrow(N, f"M306,{mids['Database']} L292,{mids['Database']}", dashed=True))
    g.append(text(298, ry - 10, "new map", "ts", "end"))
    return ry + 62, "\n".join(g)


fig_runtime = figure(
    F, "The parts of the running system",
    "Your browser or the Android app talks only to the web server, Caddy. Caddy serves the app's files, "
    "the base map and the contours itself and passes everything else to the app server, Django. The app "
    "server asks the Valhalla routers for routes, Photon for place search and the PostGIS database for "
    "ratings and saved routes, and reads live data such as bikeshare and transit. A background worker "
    "keeps closures and feeds up to date in the database. A weekly rebuild writes a new database table "
    "and new router tiles.",
    960, 400, "\n".join(rt),
    "Everything runs as Docker containers on one machine. Only the web server is reachable from the "
    "internet." + c("repo"),
    narrow=runtime_narrow(),
)

# ---- Figure: rebuild pipeline -------------------------------------------------------------
F = "rebuild"
rb = []
stages = [
    ("1. Fetch", "OSM for DC, MD, VA, WV"),
    ("2. Reference", "counts, agency ratings"),
    ("3. Elevation", "USGS 3DEP heights"),
    ("4. Rate", "traffic counts, then LTS"),
    ("5. Corrections", "approved overrides"),
    ("6. Tag", "stress into the map"),
    ("7. Segments", "write and check"),
    ("8. Router tiles", "seven Valhalla graphs" if common.V180 else "six Valhalla graphs"),
    ("9. Swap", "go live, keep the old"),
]
for i, (a, b) in enumerate(stages):
    col, row = i % 3, i // 3
    x = 10 + col * 300
    y = 10 + row * 90
    rb.append(box(x, y, 240, 58, [a, b], "bxa" if i in (3, 8) else "bx"))
    if col < 2:
        rb.append(arrow(F, x + 240, y + 29, x + 298, y + 29))
    elif row < 2:
        rb.append(path_arrow(F, f"M{x + 120},{y + 58} L{x + 120},{y + 74} L130,{y + 74} L130,{y + 88}"))
rb.append(text(450, 296, "A change report by county is checked before the swap; the previous map is kept for rollback.", "ts", "middle"))


def rebuild_narrow():
    N = "rebuild-n"
    g = []
    y = 8
    for i, (a, b) in enumerate(stages):
        g.append(nbox(10, y, 300, 50, [a], [b], "bxa" if i in (3, 8) else "bx"))
        if i < len(stages) - 1:
            g.append(arrow(N, 160, y + 50, 160, y + 64))
        y += 66
    for i, line in enumerate(("A change report by county is checked", "before the swap; the previous map is",
                              "kept for rollback.")):
        g.append(text(160, y + 14 + i * 19, line, "ts", "middle"))
    return y + 14 + 2 * 19 + 10, "\n".join(g)


fig_rebuild = figure(
    F, "The weekly map rebuild",
    "Nine stages in order. 1 Fetch OpenStreetMap for DC, Maryland, Virginia and West Virginia. 2 Load "
    "reference data: traffic counts and agency ratings. 3 Elevation from USGS 3DEP. 4 Rate every road: "
    "traffic counts, then LTS. 5 Apply approved corrections. 6 Tag the stress levels into the map data. "
    "7 Write and check road segments. 8 Build tiles for " + ("seven" if common.V180 else "six") + " Valhalla graphs. 9 Swap the new map live, "
    "keeping the old one. A change report by county is checked before the swap.",
    900, 310, "\n".join(rb),
    "The rebuild runs weekly, or on a rented cloud machine when needed" + c("repo", "geofabrik", "osmium", "usgs", "valhalla") + ".",
    narrow=rebuild_narrow(),
)

# ---- Figure: rebuild time ----------------------------------------------------------------
F = "time"
tm = []
parts = [("Preparing data and rating roads", 157), ("Building router tiles", 75), ("Checking", 27)]
if common.V440 and common.WMD_OPEN:
    # Build 20261218T135804Z stage-timings.json: fetch, volumes, stress and tags 113.6 min;
    # write_segments 137.6; tiles, export, beta bundle and upload about 72 (5 h 23 min in all).
    # Whole minutes (114 up, 137 down), rounded so the three add up to the measured 323 min total.
    parts = [("Preparing data and rating roads", 114), ("Writing and checking road segments", 137),
             ("Router tiles and upload", 72)]
TOTAL = sum(m for _, m in parts)
x = 20
scale = 820 / TOTAL
for name, mins in parts:
    w = mins * scale
    tm.append(f'<rect class="bx" x="{x:.1f}" y="20" width="{w:.1f}" height="40"/>')
    tm.append(text(x + w / 2, 45, f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} min", "tb", "middle"))
    tm.append(text(x + 4, 80, name, "ts"))
    x += w


def time_narrow():
    g = []
    x = 10
    sc = 300 / TOTAL
    for i, (name, mins) in enumerate(parts):
        w = mins * sc
        g.append(f'<rect class="bx" x="{x:.1f}" y="8" width="{w:.1f}" height="40"/>')
        g.append(text(x + w / 2, 34, str(i + 1), "tb", "middle"))
        x += w
    y = 80
    for i, (name, mins) in enumerate(parts):
        dur = f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} min"
        g.append(text(10, y, f"{i + 1}. {dur}", "tb"))
        g.append(text(28, y + 19, name, "ts"))
        y += 48
    return y - 18, "\n".join(g)


fig_time = figure(
    F, "How long a rebuild takes",
    "A stacked bar of about 4.3 hours with four threads: 2 hours 37 minutes preparing data and rating "
    "roads, 1 hour 15 minutes building router tiles, 27 minutes checking."
    if TOTAL == 259 else
    "A stacked bar of about 5.4 hours: 1 hour 54 minutes preparing data and rating roads, 2 hours "
    "17 minutes writing and checking road segments, 1 hour 12 minutes building router tiles and "
    "uploading.",
    860, 95, "\n".join(tm),
    "About 1.36 million road segments on 1.34 million OpenStreetMap ways. Each router graph is about "
    "1.1 GB on disk.",
    narrow=time_narrow(),
)

# ---- Figure: route request ---------------------------------------------------------------
F = "request"
rq = []
lanes = [("You", 60), ("Web server", 230), ("App server", 420), ("Valhalla", 620), ("Database", 800)]
for name, x in lanes:
    rq.append(text(x, 22, name, "tb", "middle"))
    rq.append(f'<line class="grid" x1="{x}" y1="32" x2="{x}" y2="470"/>')
msgs = [
    (60, 230, 55, "Plan this route"),
    (230, 420, 80, "passes it on"),
    (420, 620, 110, "1. route, with this ride type's costing"),
    (620, 420, 135, "a line and alternatives"),
    (420, 620, 165, "2. which roads did it use?"),
    (620, 420, 190, "map-matched road ids"),
    (420, 800, 220, "3. stress of those roads"),
    (800, 420, 245, "levels, facilities, junctions"),
    (420, 620, 285, "4. calm search: ask again, avoiding the worst"),
    (620, 420, 310, "up to five rounds"),
    (420, 420, 345, "5. score, pick, write cues"),
    (420, 230, 395, "route, stress breakdown, cues"),
    (230, 60, 420, "shown on the map"),
]
for x1, x2, y, lab in msgs:
    if x1 == x2:
        rq.append(box(x1 - 120, y - 16, 240, 30, [lab], "bxa", text_cls="t"))
    else:
        rq.append(arrow(F, x1, y, x2 + (-4 if x2 > x1 else 4), y, dashed=x2 < x1, label=lab))
rq.append(text(430, 460, "A 40-second budget for the whole plan; an answer is cached for 10 minutes.", "ts", "middle"))


def request_narrow():
    N = "request-n"
    lx = {60: 26, 230: 86, 420: 150, 620: 214, 800: 278}
    g = []
    for (name, _), (row, x) in zip(lanes, [(0, 26), (1, 86), (0, 150), (1, 214), (0, 278)]):
        g.append(text(x, 18 + row * 20, name, "tb", "middle"))
    split = {
        "1. route, with this ride type's costing": ["1. route, with this ride type's", "costing"],
        "4. calm search: ask again, avoiding the worst": ["4. calm search: ask again,", "avoiding the worst"],
    }
    y = 70
    body = []
    for x1, x2, _, lab in msgs:
        a, b = lx[x1], lx[x2]
        if a == b:
            body.append(nbox(a - 115, y, 230, 32, [], [], "bxa"))
            body.append(text(a, y + 21, lab, "t", "middle"))
            y += 44
            continue
        lines = split.get(lab, [lab])
        for i, line in enumerate(lines):
            half = len(line) * 3.6
            cx = min(max((a + b) / 2, 8 + half), 312 - half)
            body.append(halo(round(cx, 1), y + 12 + i * 18, line, "ts", "middle"))
        ay = y + 12 + (len(lines) - 1) * 18 + 12
        body.append(arrow(N, a, ay, b + (-4 if b > a else 4), ay, dashed=b < a))
        y = ay + 18
    for (name, x), row in zip(lanes, (0, 1, 0, 1, 0)):
        g.append(f'<line class="grid" x1="{lx[x]}" y1="{25 + row * 20}" x2="{lx[x]}" y2="{y}"/>')
    g += body
    g.append(text(160, y + 20, "A 40-second budget for the whole plan;", "ts", "middle"))
    g.append(text(160, y + 39, "an answer is cached for 10 minutes.", "ts", "middle"))
    return y + 50, "\n".join(g)


fig_request = figure(
    F, "What happens when you plan a route",
    "A sequence between you, the web server, the app server, Valhalla and the database. You ask for a "
    "route; the web server passes it to the app server. 1: the app server asks Valhalla for a route with "
    "this ride type's costing and gets a line and alternatives. 2: it asks which roads were used and gets "
    "map-matched road ids. 3: it asks the database for those roads' stress, facilities and junctions. 4: "
    "the calm search asks Valhalla again, avoiding the worst stretches, up to five rounds. 5: it scores the "
    "candidates, picks one and writes cues. The route, its stress breakdown and cues go back to you. The "
    "whole plan has a 40-second budget and an answer is cached for 10 minutes.",
    880, 475, "\n".join(rq),
    "Solid arrows are requests; dashed arrows are answers. Signed-out plans are never stored.",
    narrow=request_narrow(),
)

# ---- Figure: map layers -----------------------------------------------------------------
F = "layers"
ly = []
layers = [
    ("Your route and its cues", "drawn by the app"),
    ("Closures, docks, water, stations", "from the app server, live"),
    ("Traffic stress lines", "vector tiles from PostGIS, cached"),
    ("Contour lines", "PMTiles archive from USGS heights"),
    ("Base map", "Protomaps PMTiles archive"),
]
for i, (a, b) in enumerate(layers):
    y = 12 + i * 52
    x = 40 + i * 20
    ly.append(box(x, y, 520, 44, [a, b], "bxa" if i in (0, 2) else "bx"))
ly.append(text(640, 40, "Top", "tb"))
ly.append(text(640, 250, "Bottom", "tb"))
ly.append(path_arrow(F, "M652,230 L652,60"))


def layers_narrow():
    N = "layers-n"
    split = {"Closures, docks, water, stations": ["Closures, docks,", "water, stations"]}
    g = [text(310, 18, "Top", "tb", "end")]
    y = 28
    for i, (a, b) in enumerate(layers):
        bold = split.get(a, [a])
        h = 30 + LH * len(bold)
        g.append(nbox(10, y, 270, h, bold, [b], "bxa" if i in (0, 2) else "bx"))
        y += h + 8
    g.append(path_arrow(N, f"M298,{y - 8} L298,30"))
    g.append(text(310, y + 12, "Bottom", "tb", "end"))
    return y + 22, "\n".join(g)


fig_layers = figure(
    F, "How the map is layered",
    "Five layers, bottom to top: the Protomaps base map, contour lines from USGS heights, traffic stress "
    "lines as vector tiles from PostGIS, live closures, docks, water and stations from the app server, and "
    "your route and its cues drawn by the app.",
    720, 280, "\n".join(ly),
    "MapLibre draws every layer in the browser" + c("maplibre") + ". The base map and contours are single "
    "files read a piece at a time with range requests" + c("pmtiles") + "; the stress lines are vector tiles"
    + c("mvt") + " made by PostGIS" + c("postgis") + " and cached.",
    narrow=layers_narrow(),
)

variants = table(
    "The seven router graphs" if common.V180 else "The six router graphs",
    ["Graph", "What is different", "Used by"],
    [
        ["Standard", "Every legal way, with stress written in", "Most ride types"],
        ["Roads only", "No trails or paths", "Mass Ride; Keep to roads, not trails"],
        ["E-bike", "Leaves out ways closed to e-bikes", "E-bike; Cargo and Bikeshare with assist"],
        ["Weekend", "Roads closed to cars at weekends count as paths", "Weekend rides on the standard graph"],
        ["Off-road", "Unpaved roads and trails open", "Gravel, Mountain Goat; Default and similar ride types when a point is on a dirt trail"],
        ["Mountain bike", "Rated mountain-bike trails open by level", "Mountain Bike"],
        *([["Paved", "Gravel, fine gravel and compacted priced as gravel; winding trails priced as an LTS 3 street", "Road Bike"]] if common.V180 else []),
    ],
)

live = table(
    "Live data and how often it is read",
    ["Feed", "Read", "Used for"],
    [
        ["Capital Bikeshare (GBFS)" + c("gbfs"), "About every minute", "Docks, bikes and e-bikes available"],
        ["WMATA" + c("gtfs"), "Every 45 seconds, when asked", "Live departures in transit plans; next trains and buses, incidents, elevator outages"],
        ["Maryland and Virginia work zones (WZDx)", "Every 5 minutes", "Closures and lane closures"],
    ] + ([["Maryland Road Closure Reporter", "Every 15 minutes", "Closures posted by Maryland's counties and towns"]] if common.V170 else []) + [
        ["MPD and AlertDC", "Every 15 minutes", "Closures in the District"],
    ] + ([["DDOT project advisories", "By hand: each week a script lists new advisories, a reviewer reads each one, and its closures ship in the next release", "Closures on DDOT's big projects"]] if common.DDOT_ADV else []) + ([
        # v0.13.0 (#570): the Purple Line's construction updates, read by hand.
        ["Purple Line construction updates", "By hand: a reviewer reads each update and notice, and its closures ship in the next release", "Closures for Purple Line construction"]] if common.PURPLE else []) + [
        ["DDOT TOPS permits", "Every hour", "Plan's Potential closures layer only" if common.V170 else "Plan's DC permits layer only"],
    ] + ([
        # v0.17.0 (#853): planned work for the Potential closures layer.
        ["DDOT ProTrack+ capital projects", "Every 6 hours", "Plan's Potential closures layer only"],
        ["DC Water active work zones", "Every 6 hours", "Plan's Potential closures layer only"],
        ["WSSC Water main construction", "Every 6 hours", "Plan's Potential closures layer only"],
    ] if common.V170 else []) + [
        ["National Park Service alerts", "Every 30 minutes", "Park notes"],
        ["Transit timetables (GTFS)", "Refreshed about every 45 days", "Scheduled transit times"],
    ],
)

body = f"""
<p class="lead">RouteMaker is a web app backed by one server. A weekly rebuild turns OpenStreetMap and
public agency data into a rated road network and routing graphs; the app server plans routes on them
and adds live data such as closures, bikeshare and transit. Everything is open source{c('repo')}.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{glance.architecture()}
<ul>
<li><strong>Front end:</strong> React and MapLibre in the browser, installable as an app, plus a thin
Android shell.</li>
<li><strong>Back end:</strong> Django on PostgreSQL with PostGIS, Valhalla for routing, Photon for place
search, all behind one Caddy web server.</li>
<li><strong>Data:</strong> rebuilt weekly from OpenStreetMap and agency data; live feeds read every
few minutes.</li>
<li><strong>Privacy:</strong> signed-out plans are never stored; sign-in is through Discord and keeps no
Discord token.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How roads are rated: <a href="/about/stress.html">Stress ratings</a>. Planning from Claude or another assistant: <a href="/about/assistants.html">AI assistants</a>. Every data source and license: <a href="/about/acknowledgements.html">Acknowledgements</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#runtime">The running system</a></li>
<li><a href="#rebuild">The weekly rebuild</a></li>
<li><a href="#request">Planning a route</a></li>
<li><a href="#map">Drawing the map</a></li>
<li><a href="#live">Live data</a></li>
<li><a href="#apps">Apps, accounts and AI assistants</a></li>
<li><a href="#quality">Accessibility and testing</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="runtime">The running system</h2>
{fig_runtime}
<ul>
<li><strong>Web server:</strong> Caddy{c('caddy')} handles encryption, serves the app's files and
the map archives, and passes everything else to the app server. It refuses to be framed by other
sites and sends a strict content security policy.</li>
<li><strong>App server:</strong> Django and Django Ninja{c('django')}, the planning API, accounts,
saved and shared routes, and the stress tiles.</li>
<li><strong>Routers:</strong> one Valhalla{c('valhalla')} process per graph variant (below).</li>
<li><strong>Database:</strong> PostgreSQL with PostGIS{c('postgis')}: every rated road segment,
accounts, saved routes, closures and the job queue.</li>
<li><strong>Background worker:</strong> Procrastinate{c('procrastinate')}, a job queue kept in the same
database, for closures, feeds, alerts on saved routes and backups.</li>
<li><strong>Place search:</strong> a self-hosted Photon{c('photon')} index of the region, so searches
never leave the server.</li>
</ul>
{variants}

<h2 id="rebuild">The weekly rebuild</h2>
{fig_rebuild}
<p>The rebuild downloads OpenStreetMap extracts{c('geofabrik')}, merges and clips them to the coverage
area with Osmium{c('osmium')}, and converts USGS elevation{c('usgs')} into the height files Valhalla
reads. It then rates every road (see <a href="/about/stress.html#which-rating">Which rating
wins</a>), writes the levels into the map data with a Lua script that Valhalla's graph builder runs, and
builds each router graph. A new map goes live only after a report of every rating that changed, by
county, has been checked; the old map is kept so a bad build can be rolled back.</p>
{fig_time}
<p>The base map, contour lines, place search index and transit timetables are refreshed on their own,
less often. Contours are drawn at 20, 40 and 100 ft [6, 12 and 30 m] from USGS 1/3 arc-second
elevation with GDAL{c('gdal')}.</p>

<h2 id="request">Planning a route</h2>
{fig_request}
<p>Each request has a time budget, a rate limit and a cap on plans in flight, so one busy rider cannot
slow everyone else. Trips over about 19 mi [30 km] are refined leg by leg. A route can have 2 to 25
points; very long plans over 93 mi [150 km] ask for confirmation when signed out.</p>

<h2 id="map">Drawing the map</h2>
{fig_layers}

<h2 id="live">Live data</h2>
<p>Closures, bikeshare docks, transit and park alerts are read by the server, from every 45 seconds to every {"6 hours" if common.V170 else "hour"}, and cached, so your browser talks only to RouteMaker.</p>
{live}
<p>Feeds are read by the server and cached, so your browser contacts only RouteMaker. Feeds that need a
key keep it on the server. Street photos from Mapillary are fetched through the server too.</p>

<h2 id="apps">Apps, accounts and AI assistants</h2>
<p>RouteMaker installs as an app, has a thin Android shell for rides, signs in through Discord without keeping a token, and keeps your data only when you ask it to.</p>
<ul>
<li><strong>Installable app.</strong> The site installs as an app. Its service worker keeps the app's
own files for offline starts but never caches routes, tiles or account data unless you choose Keep for
offline on a planned route (up to 10).</li>
<li><strong>Android app.</strong> A thin Capacitor{c('capacitor')} shell around the site that adds
background location, a screen wake lock and spoken cues during a ride{ANDROID_SHARE}.</li>
<li><strong>Accounts.</strong> Sign-in uses Discord with the narrowest permission (your user id).
RouteMaker exchanges the sign-in code once and keeps no Discord token.</li>{DEVICE_ITEM}{WEATHER_ITEM}{FEATURED_ITEM}
<li><strong>Sharing.</strong> A shared route stores the exact line under a random link, kept for a year
after it was last opened. {PREVIEW_HOME}</li>
<li><strong>AI assistants.</strong> RouteMaker has a Model Context Protocol{c('mcp')} server, so an AI
{ARCH_AI} See <a href="/about/assistants.html">AI
assistants</a>.</li>
</ul>

<h2 id="quality">Accessibility and testing</h2>
<p>Accessibility is a requirement: WCAG 2.2 AA outside the map and a non-map way to do everything. Thousands of automated tests and reference routes guard each release.</p>
<ul>
<li><strong>Accessibility</strong> is a requirement, not an extra: WCAG 2.2 AA{c('wcag')} for
everything outside the map canvas, nothing shown by color alone, and a non-map way to do every
route-shaping action. Screen-reader users and blind stokers on tandems are part of the intended
audience. Accessibility mode adds keyboard map tools.</li>
<li><strong>Tests:</strong> thousands of Python tests run against a real PostGIS database, frontend
tests run in Node, and a browser check drives the app in Chromium for focus order, contrast and
screen-reader names. Reference routes are the quality bar for routing changes.</li>
<li><strong>Releases</strong> ship on release branches, are tested as a whole, and are tagged. Each
release has short rider-facing notes.</li>
</ul>
"""

html = page(
    "architecture", "Architecture",
    "How RouteMaker is built: the running system, the weekly map rebuild, how a route is planned and how the map is drawn.",
    body, R.items(),
)
