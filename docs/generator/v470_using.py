"""v0.47.0 docs audit fixes, area: using (frontend/public/about/using.html).

From the 2026-12-22 docs audit (accuracy and writing quality). Each section gets a short plain
paragraph, a diagram where one helps, and a More box with the full detail, its numbers labeled
and its sources numbered.

Accuracy: the Android app's share sheet and its Garmin and Wahoo sign-in are described as they are
now; Plan's Other routes lists a long trip's other calm corridors (core/calmer_later.py); a long trip
waits its turn when the planner is busy (lib/routeScheduler.ts QUEUE_PATIENCE_S); the Layers figure
names Survey spots; Map for no signal names no count of areas (offline_packs.py REGIONS grows as areas
open); the store app carries its own site address (mobile SetupActivity.java); a survey's finished spots
are kept on the device, and the account keeps only two counts (answered, and answered Today); one answer per spot a
day is checked with a one-way daily code (core.survey_spots).

New sources go after the page's six (v430.PAGE_SOURCES["using"]), numbered 7 on, in NEW_SOURCES order.
"""

import common
import sources
from common import NARROW_LH, NARROW_W, arrow, box, figure, text

# The page's sources after its first six, in the order they are numbered (7, 8, ...).
NEW_SOURCES = [
    "olc_spec", "nws_api", "openmeteo", "rm_place_privacy", "rm_calmer_later", "census", "mapillary_api",
    ("protrack", "dcwater", "wssc"), ("cabi_gbfs", "pogoh_gbfs"), "osm", "garmin_courses", "wahoo_api",
    "rfc9110", "nist_gcm", "webcrypto", "rm_ride_seal", "rm_feedback",
]


def _n(key) -> int:
    for i, k in enumerate(NEW_SOURCES):
        if k == key or (isinstance(k, tuple) and key in k):
            return 7 + i
    raise KeyError(key)


def c(*keys: str) -> str:
    """The page's own citation style: (7) or (7, 8)."""
    nums = sorted({_n(k) for k in keys})
    links = ", ".join(f'<a href="#ref-{n}" aria-label="Source {n}">{n}</a>' for n in nums)
    return f' <span class="cite">({links})</span>'


def _rows(x, y, rows, cls="ts", anchor="middle", lh=NARROW_LH):
    return "\n".join(text(x, y + i * lh, r, cls, anchor) for i, r in enumerate(rows))


# ---- Figure: ride links, end to end (Reports and ride links) -----------------------------------------
def _ride_link_fig() -> str:
    f = "use-ridelink"
    g = [
        box(10, 40, 200, 84, ["Leader's phone", "seals dot, path, alerts", "with the key from the link"], "bxa"),
        box(280, 40, 200, 84, ["RouteMaker server", "passes on sealed text", "memory only, 2 minutes"]),
        box(550, 40, 200, 84, ["Rider's phone", "opens it with the", "same key"], "bxa"),
        arrow(f, 210, 82, 278, 82, label="sealed"),
        arrow(f, 480, 82, 548, 82, label="sealed"),
        text(380, 22, "Cannot read it: no key", "ts", "middle"),
        '<path class="ard" d="M110,124 L110,170 L650,170 L650,126" marker-end="url(#ah-use-ridelink)"/>',
        text(380, 188, "The link's secret after # goes phone to phone (share sheet, QR code);", "ts", "middle"),
        text(380, 205, "browsers leave it out of what they send to a server.", "ts", "middle"),
        box(150, 222, 460, 36, ["Not for a Featured route's ride link or one an AI assistant planned:",
                                "the server keeps those secrets, so it can read those rides."], "bx",
            bold_first=False),
    ]
    n = [
        box(10, 6, 300, 62, ["Leader's phone", "seals dot, path, alerts"], "bxa", lh=NARROW_LH),
        arrow(f + "-n", 160, 68, 160, 96, label=None),
        box(10, 98, 300, 82, ["RouteMaker server", "passes on sealed text", "memory only, 2 minutes"],
            lh=NARROW_LH),
        arrow(f + "-n", 160, 180, 160, 208),
        box(10, 210, 300, 62, ["Rider's phone", "opens it with the same key"], "bxa", lh=NARROW_LH),
        _rows(160, 298, ["The key comes from the secret", "after # in the link, which goes", "phone to phone,",
                         "never to the server."]),
        _rows(160, 388, ["Featured route and AI-planned", "ride links: the server keeps", "the secret."], "tb"),
    ]
    return figure(
        f, "A ride link, end to end",
        "The leader's phone seals its dot, path and alerts with a key made from the secret after the # in the"
        " link. The server passes the sealed text on and keeps it in memory for 2 minutes, but cannot read it."
        " A rider's phone opens the link and reads it with the same key. The secret goes phone to phone, never"
        " to the server, except for a Featured route's ride link or one an AI assistant planned, whose secret"
        " the server keeps.",
        760, 266, "\n".join(g),
        "Ride links are sealed on the phones; the server only passes them on.",
        narrow=(440, "\n".join(n)),
    )


# ---- Figure: the 311 log -----------------------------------------------------------------------------------
def _log311_fig() -> str:
    f = "use-311"
    g = [
        box(10, 30, 180, 56, ["Logged", "one tap on the ride"], "bxa"),
        box(300, 30, 180, 56, ["Reported", "you checked it off"]),
        box(300, 120, 180, 56, ["Archived", "marked not reported"]),
        arrow(f, 190, 58, 298, 58, label="you report it"),
        arrow(f, 120, 86, 298, 148, label="30 days unchecked", lx=160, ly=150),
        arrow(f, 390, 120, 390, 88, label="check it off", lx=440, ly=108),
    ]
    n = [
        box(10, 6, 300, 52, ["Logged", "one tap on the ride"], "bxa", lh=NARROW_LH),
        arrow(f + "-n", 80, 58, 80, 120),
        text(90, 94, "you report it", "ts"),
        arrow(f + "-n", 240, 58, 240, 196),
        text(232, 150, "30 days", "ts", "end"),
        box(10, 122, 140, 56, ["Reported", "checked off"], lh=NARROW_LH),
        box(170, 198, 140, 56, ["Archived", "not reported"], lh=NARROW_LH),
        '<path class="ar" d="M170,226 L80,226 L80,180" marker-end="url(#ah-use-311-n)"/>',
        text(90, 244, "check it off", "ts"),
    ]
    return figure(
        f, "The 311 log",
        "A problem is logged with one tap on the ride. When you have reported it to the city's 311 site, you check"
        " it off and it is Reported. Left unchecked for 30 days it moves to Archived, marked not reported; checking"
        " it off there still records it as reported.",
        500, 190, "\n".join(g), "What happens to a 311 entry.", narrow=(262, "\n".join(n)),
    )


# ---- Figure: Settings' three tabs ---------------------------------------------------------------------------
def _settings_fig() -> str:
    f = "use-settings"
    tabs = [
        ("Riding", ["My Go: Home, first ride type", "voice cues", "rider and bike weight", "Map for no signal",
                    "avoid stairs on walks"]),
        ("Display", ["Language (21)", "Units", "Colors, high contrast", "map sign pictures",
                     "screen reader detail"]),
        ("Account", ["Sign in, sign out", "AI assistants", "Garmin, Wahoo", "install the app",
                     "About, Send feedback"]),
    ]
    g, n = [], []
    for i, (name, items) in enumerate(tabs):
        g.append(box(10 + i * 250, 10, 240, 128, [name] + items, "bxa" if i == 0 else "bx"))
        n.append(box(10, 6 + i * 146, 300, 138, [name] + items[:5], "bxa" if i == 0 else "bx", lh=NARROW_LH))
    return figure(
        f, "Settings' three tabs",
        "Settings has three tabs. Riding: My Go (Home and the ride type Go opens in), the voice cues, rider and bike"
        " weight, Map for no signal and avoiding stairs on walks. Display: the language, units, colors and high"
        " contrast, map sign pictures and screen reader detail. Account: signing in and out, AI assistants, Garmin"
        " and Wahoo, installing the app, About and Send feedback.",
        760, 148, "\n".join(g), "What each Settings tab holds.", narrow=(444, "\n".join(n)),
    )


# ---- Figure: off the route (On the ride screen) ---------------------------------------------------------------
def _offroute_fig() -> str:
    f = "use-offroute"
    g = [
        box(10, 10, 170, 50, ["You leave the line", "GPS fix is good"], "bxa"),
        box(220, 10, 170, 50, ["Fixed saved route?", ""]),
        box(430, 10, 320, 50, ["Yes: show the way back", "Reroute plans again only when tapped"]),
        box(220, 90, 170, 50, ["Picked another", "line than the first?"]),
        box(430, 90, 320, 50, ["Yes: look for a way back to it ahead", "none found: plan again to the end"]),
        box(220, 170, 170, 50, ["No: plan again", "from where you are"]),
        box(430, 170, 320, 50, ["Stops and via points ahead are kept", "(rules in the table above)"]),
        arrow(f, 180, 35, 218, 35),
        arrow(f, 390, 35, 428, 35),
        arrow(f, 305, 60, 305, 88, label="no", lx=320, ly=78),
        arrow(f, 390, 115, 428, 115),
        arrow(f, 305, 140, 305, 168, label="no", lx=320, ly=158),
        arrow(f, 390, 195, 428, 195),
        text(380, 244, "Keep going stops re-planning until you are back on the line; GPS rough for about"
                       " 15 s: cues pause and Reroute shows.", "ts", "middle"),
    ]
    n = [
        box(10, 6, 300, 44, ["You leave the line"], "bxa", lh=NARROW_LH),
        arrow(f + "-n", 160, 50, 160, 66),
        box(10, 68, 300, 62, ["Fixed saved route?", "yes: show the way back"], lh=NARROW_LH),
        arrow(f + "-n", 160, 130, 160, 146, ),
        box(10, 148, 300, 82, ["Picked another line?", "yes: look for a way", "back to it ahead"], lh=NARROW_LH),
        arrow(f + "-n", 160, 230, 160, 246),
        box(10, 248, 300, 62, ["Otherwise: plan again", "from where you are"], lh=NARROW_LH),
        _rows(160, 336, ["Stops and via points ahead", "are kept. Keep going stops", "re-planning."]),
    ]
    return figure(
        f, "Off the route",
        "When you leave the route with a good GPS fix: on a fixed saved route the ride shows the way back and"
        " plans again only when you tap Reroute. If you picked another line than the first, it first looks for a"
        " way back to that line ahead, and plans again to the end only if there is none. Otherwise it plans again"
        " from where you are, keeping the stops and via points still ahead. Keep going stops re-planning until you"
        " are back on the line, and with rough GPS for about 15 seconds the cues pause and Reroute shows.",
        760, 256, "\n".join(g), "What the ride does when you leave the line.", narrow=(392, "\n".join(n)),
    )


# ---- Figure: the Android app ------------------------------------------------------------------------------
def _android_fig() -> str:
    f = "use-android"
    g = [
        box(10, 20, 220, 70, ["Start ride", "a location service starts,", "with a notification"], "bxa"),
        box(270, 20, 220, 70, ["Screen locked", "GPS keeps going;", "the phone's voice says cues"]),
        box(530, 20, 220, 70, ["Lock screen", "next turn card;", "a buzz at each turn"]),
        arrow(f, 230, 55, 268, 55),
        arrow(f, 490, 55, 528, 55),
        text(380, 116, "End ride stops the service and clears the card.", "ts", "middle"),
    ]
    n = [
        box(10, 6, 300, 62, ["Start ride", "location service starts"], "bxa", lh=NARROW_LH),
        arrow(f + "-n", 160, 68, 160, 84),
        box(10, 86, 300, 62, ["Screen locked", "GPS and spoken cues go on"], lh=NARROW_LH),
        arrow(f + "-n", 160, 148, 160, 164),
        box(10, 166, 300, 62, ["Lock screen", "next turn card, buzzes"], lh=NARROW_LH),
        _rows(160, 254, ["End ride stops it all."]),
    ]
    return figure(
        f, "What the Android app adds to a ride",
        "At Start ride the Android app starts a location service with a notification. With the screen locked, GPS"
        " keeps going and the phone's own voice says the cues. The lock screen shows the next turn, and the phone"
        " buzzes at each turn. End ride stops the service and clears the card.",
        760, 128, "\n".join(g), "Why the app keeps going with the screen locked.", narrow=(266, "\n".join(n)),
    )


# ---- The ride's numbers, as a table ---------------------------------------------------------------------------
_RIDE_TABLE = common.table(
    "The ride's main thresholds",
    ["What", "Value", "Kind"],
    [
        ("First good GPS fix", "within 165 ft [50 m]", "our default"),
        ("Away from the start: asks", "more than 650 ft [200 m] from the start, off the line", "our default"),
        ("Stop reached on the way past", "within about 165 ft [50 m]", "our default"),
        ("Via point reached on the way past", "within about 0.25 mi [400 m]", "our default"),
        ("Via point dropped after a wrong turn", "adds more than about 5 min (asked) or 15 min (automatic)",
         "our default"),
        ("Stop out of order counts", "30 s within 165 ft [50 m], off the line", "our default, unmeasured"),
        ("Undo after Skip, Mark done or Make next", "about 8 s", "our default"),
        ("Map left alone goes back to you", "30 s", "our default"),
        ("Turns said together", "each within 330 ft [100 m], up to three", "our default"),
        ("Map kept for no signal", "about 1,000 ft [300 m] each side of the route", "our default"),
        ("Closures checked / asked about", "every minute / within 10 mi [16 km]", "our default / owner's choice"),
        ("Weather checked", "every 5 min", "our default"),
        ("Wind said at once", "gusts 46 mph [74 km/h], wind 31 mph [50 km/h]", "NWS Wind Advisory level"),
        ("Pause to save battery", "10 min in one place", "our default"),
        ("Resume offered / without asking", "within 12 h / within 2 h", "our default"),
    ],
)

_GPX_FILE = "Up to 20 MB and\n100,000 points."

PATCHES: dict[str, list[tuple[str, str, int]]] = {
    "using": [
        # ---- Lead: LTS spelled out once ----
        ("""<p class="lead">How to use RouteMaker, screen by screen. Each section starts with the short version;
open More for the detail.</p>""",
         """<p class="lead">How to use RouteMaker, screen by screen. Each section starts with the short version;
open More for the detail. Roads are rated by level of traffic stress (LTS), from LTS 1, calm enough for
anyone, to LTS 4 and Avoid (<a href="/about/stress.html">Stress ratings</a>).</p>""", 1),
        # ---- At a glance ----
        ("""<li><strong>Layers</strong> and <strong>Settings</strong> (the gear) are on Go's top bar, and <strong>Save &amp;
load</strong> and <strong>Reports</strong> are at the top of Go's Settings. In Plan, all four are on the bottom bar, after <strong>Planner</strong>, which goes back to the planner.</li>
<li>On a phone, Settings, Ride type, Layers, Save &amp; load, Reports and the lists of the nearest places open as a
popup at most one screen high, with Close at the top; Escape, or a tap on the dimmed map, closes it. On a computer
they open in the side panel.</li>""",
         """<li><strong>Layers</strong> and <strong>Settings</strong> are on Go's top bar; <strong>Save &amp;
load</strong> and <strong>Reports</strong> are in Go's Settings. In Plan, all four are on the bottom bar.</li>
<li>On a phone these open as a popup (Close, Escape or a tap on the map closes it); on a computer, in the side
panel.</li>""", 1),
        # ---- Go ----
        (" (the owner's ask);", ";", 1),
        ("""Favorites hold 20 places besides Home, Work among them;""",
         """</li>
<li><strong>Favorites</strong> hold 20 places besides Home, Work among them (our default);""", 1),
        ("""riding to one puts it in that plan's link, as any destination is. <strong>Load route</strong> opens""",
         """riding to one puts it in that plan's link, as any destination is.</li>
<li><strong>Load route</strong> (in More) opens""", 1),
        ("""Other routes; Go's routes chip lists the routes planned at the top of the traffic slider and the other
options.</li>""",
         """Other routes; Go's routes chip lists the routes planned at the top of the traffic slider and the other
options. All the thresholds here are our defaults, unmeasured.</li>""", 1),
        ("""<strong>Less
waiting</strong> (Go only) avoids""",
         """</li>
<li><strong>Less
waiting</strong> (Go only) avoids""", 1),
        ("""A plain line says how the
route rides,""",
         """</li>
<li><strong>How it rides:</strong> a plain line says how the
route rides,""", 1),
        ("""A screen reader hears every level's share, half steps included. A National Weather Service alert is one line under
the totals,""",
         """A screen reader hears every level's share, half steps included.</li>
<li><strong>Under the totals:</strong> a National Weather Service alert""" + c("nws_api") + """ is one line under
the totals,""", 1),
        ("""If the calmer-route search runs out of time or skips a long trip, it keeps
looking after the route shows; a calmer route found comes with a <strong>Use it</strong> button.</li>""",
         """</li>
<li><strong>A later, calmer look:</strong> if the calmer-route search runs out of time, or the trip is over
about 19 mi [30 km] (our default), it keeps looking after the route shows, at low priority (not on Fast); a calmer route found
comes with a <strong>Use it</strong> button""" + c("rm_calmer_later") + """.</li>""", 1),
        ("""and <strong>Highlights</strong>; a highlight whose stretch the post marks has a small map of it.""",
         """and <strong>Highlights</strong>; a highlight whose stretch the post marks has a small map of it.</li>
<li><strong>A Featured route's copy and photos:</strong>""", 1),
        ("""and plus codes (87C4VXQX+P3, or VXQX+P3 Washington). The app reads them itself;""",
         """and plus codes (87C4VXQX+P3, or VXQX+P3 Washington)""" + c("olc_spec") + """. The app reads them itself;""", 1),
        ("""for any name, shop or address ("grocery", "bike shop"), with your position rounded to a grid about 0.6 mile [1 km]
across. The matches from both are measured by bike together and the three nearest are listed. A word for one of the
buttons ("bathroom", "pump", "lunch") does that button's search instead. <strong>Ride here</strong> starts""",
         """for any name, shop or address ("grocery", "bike shop"), with your position rounded to 0.01 degree, a grid about
0.6 mile [1 km] across (our default)""" + c("rm_place_privacy") + """. The matches from both are measured by bike
together and the three nearest are listed. A word for one of the
buttons ("bathroom", "pump", "lunch") does that button's search instead. <strong>Ride here</strong> starts""", 1),
        ("""for the weather check every 5 minutes (rounded on the server to about 0.7 mi [1.1 km] before anyone else is asked)""",
         """for the weather check every 5 minutes (rounded on the server to 0.01 degree, about 0.7 mi [1.1 km], before
anyone else is asked; our default)""" + c("rm_place_privacy"), 1),
        # ---- Plan ----
        ("""<figcaption>Up to 200 points (a start, up to 3 stops and an end on Walk, the transit ride types and Bikeshare; a start alone on Rebalance Ride). Points can also be added by tapping the map.</figcaption>""",
         """<figcaption>Plan's points list, then how the route should ride.</figcaption>""", 1),
        ("""Up to 200 points in all; on Walk,""", """Up to 200 points in all (our default); on Walk,""", 1),
        ("Plan only (the owner's choice).", "Plan only (owner's choice).", 1),
        ("""its turns, waiting at lights and stops, and unpaved miles) and""",
         """its turns, waiting at lights and stops, and unpaved miles; on a trip over about 19 mi [30 km], also up to two
other calm corridors found by the later look, each named for its way through the middle, such as "via W&amp;OD
Trail", Plan only)""" + c("rm_calmer_later") + """ and""", 1),
        ("""Dawn and dusk are civil dawn and civil dusk,""", """</p>
<p>Dawn and dusk are civil dawn and civil dusk,""", 1),
        ("""On a screen at least 1200 px wide, the route's results""", """</p>
<p>On a screen at least 1200 px wide, the route's results""", 1),
        ("""On the map, the route line carries the name""", """</p>
<p>On the map, the route line carries the name""", 1),
        ("""with <strong>Forecast: Open-Meteo</strong> beside it.""",
         """with <strong>Forecast: Open-Meteo</strong> beside it""" + c("nws_api", "openmeteo") + """.""", 1),
        ("""The line opens
<strong>Ride weather</strong>, which""", """</p>
<p>The line opens
<strong>Ride weather</strong>, which""", 1),
        ("""In Ride,
a <strong>snowflake</strong> at the map's top left""", """</p>
<p>In Ride,
a <strong>snowflake</strong> at the map's top left""", 1),
        ("""opens a map of the six areas, where you""", """opens a map of the areas, where you""", 1),
        # ---- On the ride screen ----
        ("""<p>Start ride follows you along the route with turn cues, re-plans if you leave it, and keeps the map
for the route in case you lose signal. Start ride is made for a phone on your bike, so on a computer it first asks
(<strong>This looks like a computer</strong>): <strong>Go back</strong>, or <strong>Start anyway</strong>,
which isn't asked again in that tab.</p>""",
         """<p>Start ride follows you with turn-by-turn cues, finds a new way if you leave the route, and keeps the map
in case you lose signal. It's built for a phone on your handlebars.</p>""", 1),
        ("""<details class="more"><summary>More: On the ride screen</summary>
<div class="more-body">

""",
         """<details class="more"><summary>More: On the ride screen</summary>
<div class="more-body">
""" + _RIDE_TABLE + "\n" + _offroute_fig() + """
<p>On a computer, Start ride first asks (<strong>This looks like a computer</strong>): <strong>Go back</strong>,
or <strong>Start anyway</strong>, which isn't asked again in that tab.</p>
""", 1),
        ("""Then comes one bubble for each graph""", """</li>
<li><strong>More's graphs:</strong> after those comes one bubble for each graph""", 1),
        ("""<strong>Topo lines</strong> (the contour icon), before Weather and the gear, is always there.""",
         """</li>
<li><strong>More's map and settings buttons:</strong> <strong>Topo lines</strong> (the contour icon), before Weather and the gear, is always there.""", 1),
        ("""The round <strong>compass</strong> at the map's top left, under the turn
card,""", """</li>
<li>The round <strong>compass</strong> at the map's top left, under the turn
card,""", 1),
        ("""A screen reader hears each in full, such as "Less traffic: plan again from here",""",
         """A screen reader hears More's buttons in full, such as "Less traffic: plan again from here",""", 1),
        ("""(the NWS
Wind Advisory level)""", """(the NWS
Wind Advisory level""" + c("nws_api") + """)""", 1),
        ("""closure within 10 mi [16 km] along the route (the owner's choice) is said""",
         """closure within 10 mi [16 km] along the route (owner's choice) is said""", 1),
        ("""Whenever the ride plans again (off the route,""", """</li>
<li><strong>What a new route keeps.</strong> Whenever the ride plans again (off the route,""", 1),
        ("""On a fixed saved route the ride never plans
again on its own:""", """</li>
<li><strong>Fixed route and weak GPS.</strong> On a fixed saved route the ride never plans
again on its own:""", 1),
        # ---- Layers ----
        ("""<p>Layers turns the map's extras on and off, one switch per section, with each section's key inside
it. In Go it opens with a short <strong>Map key</strong> in plain words: the stress levels, from "Calm:
comfortable for everyone" to "Best avoided", and a Metro station's dot, colored by its line. Tap a level
in the key to fade it on the map so the rest stand out; tap it again or <strong>Show all</strong> to bring it back.
In Plan, stress, surface and bike facilities are separate filters, each with its own <strong>Show all</strong>. Hold a row (or Ctrl-click it) to show only that one. The mountain-bike
trails' key in Layers works the same way. It resets on reload or when a ride starts. Pressing and holding a road, or right-clicking it, opens the road panel.</p>""",
         """<p>Layers turns the map's extras on and off: traffic stress, water and restrooms, stations, bikeshare,
sights and trails. Each has its own key. Press and hold a road (or right-click it) to see why it got its stress
level.</p>""", 1),
        ("""<details class="more"><summary>More: Layers and the road panel</summary>
<div class="more-body">

""",
         """<details class="more"><summary>More: Layers and the road panel</summary>
<div class="more-body">

<h3>The map key</h3>
<p>In Go, Layers opens with a short <strong>Map key</strong> in plain words: the stress levels, from "Calm:
comfortable for everyone" to "Best avoided", and a Metro station's dot, colored by its line. Tap a level
in the key to fade it on the map so the rest stand out; tap it again or <strong>Show all</strong> to bring it back.
In Plan, stress, surface and bike facilities are separate filters, each with its own <strong>Show all</strong>.
Hold a row (or Ctrl-click it) to show only that one. The mountain-bike trails' key in Layers works the same way.
It resets on reload or when a ride starts. Zoom levels below are the map's own: zoom 12 shows a whole town,
zoom 17 a couple of blocks.</p>
""", 1),
        ("""Where lines cross, the calmer way is drawn on top. On Mass Ride,""",
         """Where lines cross, the calmer way is drawn on top.</li>
<li><strong>Steep grade marks</strong> (in the Traffic stress section): on Mass Ride,""", 1),
        ("""also has Scenic and Potential closures, and Mass Ride has federal land.""",
         """also has Scenic and Potential closures, Go and Plan have Survey spots, and Mass Ride has federal land.""", 2),
        ("""<li><strong>Open GPX…</strong> reads a file in your browser; it is never uploaded.""",
         """<li><strong>Open GPX…</strong> reads a file in your browser. It is uploaded only if you save or share the
route, and then as it came, with any times or heart rate in it.""", 1),
        ("""and from the next timetable update
names its line, such as Penn Line.""", """and names its line,
such as Penn Line.""", 1),
        ("""<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each, and POGOH's in Pittsburgh.</li>""",
         """<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each, and POGOH's in Pittsburgh, from each system's live feed""" + c("cabi_gbfs") + """.</li>""", 1),
        ("""on stretches of 3 minutes or more at 18 mph on the flat (the owner's choice;""",
         """on stretches of 3 minutes or more at 18 mph on the flat (owner's choice;""", 1),
        ("""There are 28,232 stretches in all (December 18, 2026).""",
         """There are 28,232 stretches in all (measured on the map built December 18, 2026).""", 1),
        ("""<strong>Show intervals from</strong> picks 3, 5, 8, 12 or 20 minutes,""",
         """<strong>Show intervals from</strong> picks 3, 5, 8, 12 or 20 minutes (our defaults),""", 1),
        ("""no account; your account keeps only which spots you answered and whether you said Today, for your count, which
Layers shows.""",
         """not with your account. Which spots you have answered is kept on this device, so they leave your map; your account
keeps only two counts, the spots you answered and those you answered Today (your Freezing Saddles count), which Layers
shows. One answer per spot a day: a one-way code of your account and the spot, deleted within 2 days, stops a second
one.""", 1),
        ("""DDOT's permits and planned work by DDOT, DC Water and WSSC Water show only with""",
         """DDOT's (the District Department of Transportation's) permits and planned work by DDOT, DC Water and WSSC Water
(the Washington Suburban Sanitary Commission)""" + c("protrack") + """ show only with""", 1),
        ("""draws rings on the map of where you can get to in 15, 30,
45 and 60 minutes""",
         """draws rings on the map of where you can get to in 15, 30,
45 and 60 minutes (our defaults)""", 1),
        ("""(from the 2020 Census and the
Census Bureau's job counts, once loaded). The band is a label only; whether the road is urban or rural, from Census
urban areas, is what the level reads,""",
         """(from the 2020 Census and the
Census Bureau's job counts, once loaded). The band is a label only; whether the road is urban or rural, from Census
urban areas""" + c("census") + """, is what the level reads,""", 1),
        ("""<strong>Street View</strong>, the newest Mapillary photo facing along the road where there is one, and <strong>Edit in
OSM</strong> to fix the map itself.""",
         """<strong>Street View</strong>, the newest Mapillary photo facing along the road where there is one""" + c("mapillary_api") + """, and <strong>Edit in
OSM</strong> to fix OpenStreetMap, the map itself""" + c("osm") + """.""", 1),
        # ---- Save, share and export ----
        ("""<p>Save &amp; load, on Plan's bottom bar or at the top of Go's Settings, keeps, shares and exports routes, and opens files from other apps. Its <strong>My routes</strong> button, at
the bottom, opens your saved and kept routes in a popup of their own, with <strong>Back to Save &amp; load</strong>.</p>""",
         """<p>Save &amp; load keeps your routes, shares them, sends them to a bike computer, and opens route files from
other apps. <strong>My routes</strong> lists what you have saved.</p>""", 1),
        ("""<li><strong>Save route</strong> (signed in) puts the route in <strong>My routes</strong>, up to 200.""",
         """<li><strong>Save route</strong> (signed in) puts the route in <strong>My routes</strong>, up to 200 (our default).""", 1),
        ("""In Plan, once the route is up to date and you've picked it""", """</li>
<li><strong>Saving in Plan:</strong> once the route is up to date and you've picked it""", 1),
        ("""At 200 routes a save first deletes the route archived""", """</li>
<li><strong>When My routes is full:</strong> at 200 routes a save first deletes the route archived""", 1),
        ("""With nothing planned yet, that button is <strong>Load route</strong>, which
opens a short list.""", """</li>
<li><strong>Load route:</strong> with nothing planned yet, Plan's big button is <strong>Load route</strong>, which
opens a short list.""", 1),
        ("""keeps a planned route on this
device, up to 10, so it opens""", """keeps a planned route on this
device, up to 10 (our default), so it opens""", 1),
        ("""<strong>Keep shared link</strong>, under Plan's Share when signed in: 1 year after last opened, Permanently, or
Until a date.""", """<strong>Keep shared link</strong>, under Plan's Share when signed in: 1 year after last opened (the
default), Permanently, or Until a date.""", 1),
        ("""working links: turn some off to share more.""", """working links (our defaults): turn some off to share more.""", 1),
        (_GPX_FILE, """Up to 20 MB and
100,000 points (our defaults).""", 1),
        ("""your Garmin picks it up at its next sync.""", """your Garmin picks it up at its next sync""" + c("garmin_courses") + """.""", 1),
        ("""fitted to a Wahoo ELEMNT, and the app sends it to
your ELEMNT.""", """fitted to a Wahoo ELEMNT, and the app sends it to
your ELEMNT""" + c("wahoo_api") + """.""", 1),
        ("""<strong>Use this way</strong> (the
owner's choice) puts it""", """<strong>Use this way</strong> (owner's choice) puts it""", 1),
        # ---- Settings ----
        ("""<p>Settings has three tabs: <strong>Riding</strong> (My Go first), <strong>Display</strong> (Language, Units and Colors
first) and
<strong>Account</strong> (the app install and About too). Sign in to
keep your settings and routes on every device.</p>""",
         """<p>Settings is where you choose how routes ride, how the app looks and speaks, and your account. Sign in to
keep your settings and routes on every device.</p>
""" + _settings_fig(), 1),
        ("""It goes to the owner on Discord with the app version,""",
         """It is posted to the RouteMaker team's Discord forum with the app version,""", 1),
        ("""RouteMaker's server keeps no copy.</li>""",
         """RouteMaker's server keeps no copy: the words pass through for the length of the request only""" + c("rm_feedback") + """.</li>""", 1),
        ("""It keeps Garmin's sign-in
token, encrypted,""", """It keeps Garmin's sign-in
token, encrypted on the server (AES-GCM, bound to your account),""", 1),
        ("""It keeps Wahoo's sign-in token, encrypted,""",
         """It keeps Wahoo's sign-in token, encrypted as Garmin's is (AES-GCM)""" + c("wahoo_api") + """,""", 1),
        ("""It is checked when the app opens or comes back to the front, or a
plan fails, and every minute while it shows (our default). It is not shown while you are offline.</li>""",
         """It is checked when the app opens or comes back to the front, or a
plan fails, and every minute while it shows (our default). It is not shown while you are offline. When the
planner is busy, a long trip waits its turn behind short ones: Go and Plan say "Busy; long trips wait their turn." and
keeps asking for up to 3 minutes (our default, unmeasured) before it says it could not plan.</li>""", 1),
        # ---- Reports and ride links ----
        ("""<p><strong>Reports</strong> holds your 311 checklist, for problems on the street you report to
the city, and the ways to suggest a correction to the map's admins. Ride links let a group see each other
on the route.</p>""",
         """<p><strong>Reports</strong> keeps a list of street problems to report to the city's 311 service, and lets you
suggest a fix to the map. Ride links let a group see each other on the map; what they share is locked so
only the group can read it.</p>
""" + _ride_link_fig(), 1),
        ("""<li>An entry left unchecked for 30 days moves to <strong>Archived</strong> by itself,""",
         _log311_fig() + """
<li>An entry left unchecked for 30 days (our default) moves to <strong>Archived</strong> by itself,""", 1),
        ("""and the Android app until its next update), or where""", """), or where""", 1),
        ("""and listens once; an app version from before this one shows no Speak.""", """and listens once.""", 1),
        ("""The link carries a secret after the #, which browsers never send to a server.""",
         """The link carries a secret after the #: the part of a link that browsers keep for themselves and leave out
of what they ask a server for""" + c("rfc9110") + """.""", 1),
        ("""with a key made from that secret (AES-256-GCM), so the""",
         """with a key made from that secret (AES-256-GCM, the key derived with HKDF-SHA-256 in the browser's own Web
Crypto)""" + c("nist_gcm", "webcrypto", "rm_ride_seal") + """, so the""", 1),
        ("""Every ride link
carries a secret, a Featured route post's Group or Mass Ride link and a link an AI assistant planned included;
the server keeps the secret for those two, so it can read those rides.""",
         """Every ride link
carries a secret.</li>
<li><strong>Two exceptions:</strong> a Featured route post's Group or Mass Ride link and a ride link an AI assistant
planned also carry a secret, but the server keeps that secret, so it can read those rides' dots, paths and
alerts, for the same 2 minutes as any ride.</li>
<li>""", 1),
        ("""<li>The server keeps dots, the leader's route and path, and alerts in memory only, for 2 minutes.""",
         """<li>The server keeps dots, the leader's route and path, and alerts in memory only, for 2 minutes (our default,
<code>DOT_TTL_S = 120</code>)""" + c("rm_ride_seal") + """.""", 1),
        # ---- The Android app ----
        ("""<p>The Android app is RouteMaker with cues that keep going when the screen is locked <span class="cite">(<a href="#ref-6" aria-label="Source 6">6</a>)</span>.</p>""",
         """<p>The Android app is RouteMaker with cues that keep going when the screen is locked <span class="cite">(<a href="#ref-6" aria-label="Source 6">6</a>)</span>.</p>
""" + _android_fig(), 1),
        ("""<li>On first launch it asks for the site's address.</li>""",
         """<li>The Play Store app opens RouteMaker straight away. A test build, which carries no address, asks for the
site's address once and checks it before keeping it; holding the app's icon offers <strong>Site address</strong> to
change it.</li>
<li>It runs on Android 7.0 and later. During a ride it keeps a location service running, with a "Riding with
RouteMaker" notification, so GPS and the phone's own text-to-speech go on with the screen locked; End ride stops
it. Leaving the app mid-ride shrinks the turn card to a small window (Android 8 and later).</li>""", 1),
        ("""so it needs the app's store build from after this
update.""", """so it needs the Play Store build (a test build takes no tapped links).""", 1),
        ("""From the app's next update, Share live, Share route and
Share ride open Android's own share sheet.""", """Share live, Share route and
Share ride open Android's own share sheet.""", 1),
        ("""Connecting works in the app from its next update; until
then, connect on the website and the connection works in the app too.""",
         """Connecting works in the app, and a connection made on the website works in the app too.""", 1),
        ("""connecting it in the app works
from the app's next update.""", """it connects in the app too.""", 1),
    ],
}


def _sources(html: str) -> str:
    end = "\n</ol>"
    i = html.rfind(end)
    assert '<li id="ref-6">' in html and '<li id="ref-7">' not in html
    items = "\n".join(f'  <li id="ref-{7 + k}">{sources.cite_all(key)}</li>' for k, key in enumerate(NEW_SOURCES))
    return html[:i] + "\n" + items + html[i:]


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    for old, new, n in PATCHES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    if name == "using":
        html = _sources(html)
    return html
