"""Accessibility: the settings for seeing, hearing and using RouteMaker without the map, and how to use
them ("Add an accessibility setting for documentation and how to use those settings", the owner,
2026-10-20). Labels are the app's own, from frontend/src (accessibilitySwitch.ts, accessMode.ts,
announceLevel.ts, rideOutput.ts, navigate.ts, skipLink.ts, app/Sheets.tsx, stressStyle.js)."""
from common import NARROW_LH, NARROW_W, RELEASE, V11, LTS, LazyRefs, arrow, box, figure, page, path_arrow, table, text
import glance

GH = "https://github.com/Macrophage87/RouteMaker/blob/main"
import common as _c
# v0.12.1 (#440): the ride screen's gear became More, which holds the ride settings.
RIDE_SET = ("More, then the Settings gear, during a ride" if _c.V124 else "More, during a ride") if _c.V121 else "Ride settings"
# v0.12.5 (#544): the phone's compass turns the map until the first GPS heading.
COMPASS = (""" At the start of a ride or Roam, before GPS gives a heading (it needs you moving), the map turns
to the way the phone faces, from its compass, and GPS takes over once you move. On an iPhone, pressing
Start ride or Roam asks for motion and orientation access; without it the map stays north up until you
move. The compass readings are never stored or sent.""" if _c.V125 else "")
COMPASS_MOTION = (""" At the start of a ride, the map turns to the phone's compass in a jump, at most once
a second, rather than smoothly.""" if _c.V125 else "")
R = LazyRefs([
    ("wcag", 'W3C, Web Content Accessibility Guidelines 2.2. <a href="https://www.w3.org/TR/WCAG22/">w3.org/TR/WCAG22</a>'),
    ("atkinson", 'Braille Institute, Atkinson Hyperlegible, and the Atkinson Hyperlegible Next project. <a href="https://www.brailleinstitute.org/freefont/">brailleinstitute.org/freefont</a>; <a href="https://github.com/googlefonts/atkinson-hyperlegible-next">github.com/googlefonts/atkinson-hyperlegible-next</a>'),
    ("contrast", 'The prefers-contrast and forced-colors media features, Media Queries Level 5. <a href="https://www.w3.org/TR/mediaqueries-5/#prefers-contrast">w3.org/TR/mediaqueries-5</a>'),
    ("code", f'RouteMaker\'s accessibility settings, in the code. <a href="{GH}/frontend/src/lib/accessibilitySwitch.ts">accessibilitySwitch.ts</a>, <a href="{GH}/frontend/src/lib/accessMode.ts">accessMode.ts</a>, <a href="{GH}/frontend/src/lib/announceLevel.ts">announceLevel.ts</a>, <a href="{GH}/frontend/src/lib/rideOutput.ts">rideOutput.ts</a>'),
    ("mobile", f'RouteMaker\'s Android app. <a href="{GH}/mobile/README.md">mobile/README.md</a>'),
])
c = R.c


# Phone layouts: each figure below also gets a NARROW_W-wide drawing, the same content restacked.
NW = NARROW_W - 20
NC = NARROW_W / 2


def nlines(x, y, rows, cls="ts", anchor="start"):
    return "\n".join(text(x, y + i * NARROW_LH, r, cls, anchor) for i, r in enumerate(rows))

# ---- Figure: where the settings are --------------------------------------------------------
F = "a11y-where"
g = []
g.append(box(10, 14, 220, 50, ["Plan: the last button in", "the planner's bottom bar"], "bxa"))
g.append(box(10, 84, 220, 50, ["Go: Menu", ""], "bxa"))
g.append(box(270, 14, 480, 34, ["Settings"], "bx"))
g.append(arrow(F, 232, 39, 268, 31))
g.append(arrow(F, 232, 109, 268, 39))
g.append(text(280, 72, "Riding", "tb"))
for i, s in enumerate(["Say cues with", "How much to say", "Large text during a ride"]):
    g.append(box(280, 80 + i * 36, 220, 30, [s], "bx", bold_first=False))
g.append(text(520, 72, "Display", "tb"))
for i, s in enumerate(["High contrast", "Accessibility mode", "Announcements"]):
    g.append(box(520, 80 + i * 36, 220, 30, [s], "bx", bold_first=False))
n = []
BW, BX = NARROW_W - 58, NARROW_W - 26
n.append(box(10, 8, BW, 54, ["Plan: the last button in", "the planner's bottom bar"], "bxa", lh=NARROW_LH))
n.append(box(10, 72, BW, 36, ["Go: Menu"], "bxa", lh=NARROW_LH))
n.append(f'<path class="ar" d="M{10 + BW},35 L{BX},35"/>')
n.append(f'<path class="ar" d="M{10 + BW},90 L{BX},90"/>')
n.append(path_arrow(F + "-n", f"M{BX},35 L{BX},126"))
n.append(box(10, 130, NW, 36, ["Settings"], "bx", lh=NARROW_LH))
y = 196
for head, items in [("Riding", ["Say cues with", "How much to say", "Large text during a ride"]),
                    ("Display", ["High contrast", "Accessibility mode", "Announcements"])]:
    n.append(text(10, y, head, "tb"))
    y += 10
    for s_ in items:
        n.append(box(10, y, NW, 34, [s_], "bx", bold_first=False, lh=NARROW_LH))
        y += 40
    y += 28
where_narrow = (y - 20, "\n".join(n))
fig_where = figure(
    F, "Where the accessibility settings are",
    "In Plan, Settings is the last button in the bar at the bottom of the planner; in Go, it is the Menu. The Settings page has "
    "a Riding section with Say cues with, How much to say and Large text during a ride, and a Display section "
    "with High contrast, Accessibility mode and Announcements.",
    760, 196, "\n".join(g),
    "Six settings in two sections of one page.",
    narrow=where_narrow,
)

# ---- Figure: the stress map without colour --------------------------------------------------
F = "a11y-dashes"
g = []
rows = [(1, "LTS 1", "solid, thinnest", None, 2.5), (2, "LTS 2", "dashed", "16 4", 3.25),
        (3, "LTS 3", "short dashes", "8 1.6", 4.25), (4, "LTS 4", "long dashes", "32 4", 5),
        (5, "Avoid", "dash and dot, thickest", "18 5 3 5", 6.5)]
for i, (lv, name, words, dash, w) in enumerate(rows):
    y = 26 + i * 38
    fill, _ = LTS[lv]
    d = f' stroke-dasharray="{dash}"' if dash else ""
    g.append(text(10, y + 5, name, "tb"))
    g.append(f'<line x1="110" y1="{y}" x2="430" y2="{y}" class="halo" stroke="#1c1917" stroke-width="{w * 2 + 2}"{d} stroke-linecap="butt" opacity="0.25"/>')
    g.append(f'<line x1="110" y1="{y}" x2="430" y2="{y}" stroke="{fill}" stroke-width="{w * 2}"{d} stroke-linecap="butt"/>')
    g.append(text(450, y + 5, words, "ts"))
n = []
for i, (lv, name, words, dash, w) in enumerate(rows):
    y = 24 + i * 62
    fill, _ = LTS[lv]
    d = f' stroke-dasharray="{dash}"' if dash else ""
    n.append(text(10, y, name, "tb"))
    n.append(text(84, y, words, "ts"))
    ly = y + 22
    n.append(f'<line x1="10" y1="{ly}" x2="310" y2="{ly}" class="halo" stroke="#1c1917" stroke-width="{w * 2 + 2}"{d} stroke-linecap="butt" opacity="0.25"/>')
    n.append(f'<line x1="10" y1="{ly}" x2="310" y2="{ly}" stroke="{fill}" stroke-width="{w * 2}"{d} stroke-linecap="butt"/>')
dashes_narrow = (24 + 4 * 62 + 40, "\n".join(n))
fig_dashes = figure(
    F, "Each stress level has its own line, not only its own color",
    "The stress map draws each level with its own dash pattern and width, so it can be read without color. "
    "LTS 1 is a solid line, the thinnest. LTS 2 is dashed. LTS 3 has short dashes. LTS 4 has long dashes. "
    "Avoid is a dash and dot, the thickest. High contrast keeps these patterns and changes only the colors "
    "and the weight.",
    760, 214, "\n".join(g),
    "The map's own dash patterns, drawn larger here. Each road's level is also said in words in its road panel.",
    narrow=dashes_narrow,
)

# ---- Figure: keys ---------------------------------------------------------------------------
F = "a11y-keys"
g = []
keys = [("Arrows", "move the map"), ("+  and  -", "zoom in and out"), ("I", "road info at the map center"),
        ("Ctrl+Z", "undo a change to the points"), ("Ctrl+Shift+Z", "redo (or Ctrl+Y)"), ("A to Z", "pick a lettered place")]
for i, (k, what) in enumerate(keys):
    col, row = divmod(i, 3)
    x, y = 10 + col * 380, 14 + row * 50
    g.append(box(x, y, 130, 38, [k], "bxa"))
    g.append(text(x + 142, y + 24, what, "t"))
g.append(text(10, 182, "In the ride panel:", "tb"))
for i, (k, what) in enumerate([("W or C", "Where am I?"), ("T", "large text on or off")]):
    x = 140 + i * 250
    g.append(box(x, 164, 80, 30, [k], "bxa"))
    g.append(text(x + 92, 184, what, "t"))
n = []
y = 8
KEY_ROWS = [("Arrows", ["move the map"]), ("+  and  -", ["zoom in and out"]), ("I", ["road info at the", "map center"]),
            ("Ctrl+Z", ["undo a change to", "the points"]), ("Ctrl+Shift+Z", ["redo (or Ctrl+Y)"]), ("A to Z", ["pick a lettered", "place"])]
for k, what in KEY_ROWS:
    h = 38 if len(what) == 1 else 50
    n.append(box(10, y, 130, h, [k], "bxa", lh=NARROW_LH))
    n.append(nlines(154, y + h / 2 + 5.5 - (len(what) - 1) * NARROW_LH / 2, what, "t"))
    y += h + 10
y += 22
n.append(text(10, y, "In the ride panel:", "tb"))
y += 12
for k, what in [("W or C", "Where am I?"), ("T", "large text on or off")]:
    n.append(box(10, y, 130, 38, [k], "bxa", lh=NARROW_LH))
    n.append(text(154, y + 24.5, what, "t"))
    y += 48
keys_narrow = (y, "\n".join(n))
fig_keys = figure(
    F, "Keys on the map",
    "With the map focused: the arrow keys move the map, plus and minus zoom, I gives road info at the map "
    "center, Ctrl+Z undoes a change to the points and Ctrl+Shift+Z or Ctrl+Y redoes it, and a letter picks a lettered "
    "place. During a ride, with focus in the ride panel, W or C says where you are and centers the map on you, and T turns large text on or off.",
    760, 208, "\n".join(g),
    "These keys work whether Accessibility mode is on or off.",
    narrow=keys_narrow,
)

# ---- Figure: how much a ride says ----------------------------------------------------------
F = "a11y-cues"
g = []
X0, X1 = 170, 740
g.append(text(10, 22, "Approaching a turn:", "tb"))
for x, lab in ((X0, "well before"), (480, "close to it"), (X1 - 20, "at the turn")):
    g.append(text(x, 22, lab, "ts", "middle" if x != X0 else "start"))
rows = [("Full", [(X0 + 40, "early cue"), (480, "again"), (X1 - 20, "now")]),
        ("Stoker", [(X0 + 40, "once ahead"), (X1 - 20, "as it happens")]),
        ("Quiet", [])]
for i, (name, marks) in enumerate(rows):
    y = 52 + i * 44
    g.append(text(10, y + 5, name, "tb"))
    g.append(f'<line class="axis" x1="{X0}" y1="{y}" x2="{X1}" y2="{y}"/>')
    for x, lab in marks:
        g.append(f'<circle cx="{x}" cy="{y}" r="7" class="fillacc"/>')
        g.append(text(x, y - 12, lab, "ts", "middle"))
    if not marks:
        g.append(text((X0 + X1) / 2, y - 8, "nothing until you arrive; ask Where am I? any time", "ts", "middle"))
n = []
N0, N1 = 10, 310
COLS = {"well before": 55, "close to it": 160, "at the turn": 265}
n.append(text(10, 22, "Approaching a turn:", "tb"))
for lab, x in COLS.items():
    n.append(text(x, 48, lab, "ts", "middle"))
NROWS = [("Full", [(55, "early cue"), (160, "again"), (265, "now")]),
         ("Stoker", [(55, "once ahead"), (265, "as it happens")]),
         ("Quiet", [])]
y = 84
for name, marks in NROWS:
    n.append(text(10, y, name, "tb"))
    ay = y + 22
    n.append(f'<line class="axis" x1="{N0}" y1="{ay}" x2="{N1}" y2="{ay}"/>')
    for x, lab in marks:
        n.append(f'<circle cx="{x}" cy="{ay}" r="7" class="fillacc"/>')
        n.append(text(x, ay + 28, lab, "ts", "middle"))
    if not marks:
        n.append(nlines(NC, ay + 28, ["nothing until you arrive; ask", "Where am I? any time"], "ts", "middle"))
    y += 90
cues_narrow = (y - 12, "\n".join(n))
fig_cues = figure(
    F, "How much each setting says at a turn",
    "On Full, a turn is said well before it, again close to it, and at the turn. On Stoker, each turn is said "
    "once ahead and as it happens, with busy crossings and stops. On Quiet, nothing is said until you "
    "arrive, and you can ask Where am I? at any time.",
    760, 176, "\n".join(g),
    "The three choices of How much to say. Say cues with picks whose voice says them.",
    narrow=cues_narrow,
)

summary = table(
    "Every accessibility setting",
    ["Setting", "Where", "What it does", "Kept"],
    [
        ["High contrast", "Settings, Display", "Bolder map lines, stronger borders and text, darker street names, and map colors that don't rely on red and green. Off unless your device asks for more contrast.", "On this device"],
        ["Accessibility mode", "Settings, Display; also the first button on every page", "Adds Map tools by the map's zoom buttons, to add a point, set a destination or get road info at the map center.", "On this device"],
        ["Announcements", "Settings, Display", "Brief: the route, guidance and errors. Full: also what the app is doing. Unset, Go is brief and Plan is full.", "On this device"],
    ] + ([
        ["Language", "Settings, Display", "Phone's language, English or Español: the app's words, the route's sentences and the voice. Street names and agency notices stay as written. Choosing a different language reloads the page. Phone's language unless you choose.", "On this device"],
    ] if _c.V130 else []) + [
        ["Say cues with", "Settings, Riding; " + RIDE_SET, "My screen reader, RouteMaker's voice, Both, or Neither (on screen only). RouteMaker's voice unless you choose.", "On this device"],
        ["How much to say", "Settings, Riding; " + RIDE_SET, "Full, Stoker or Quiet (below). Full unless you choose.", "On this device"],
        ["Large text during a ride", "Settings, Riding; the Large text button during a ride", "The next turn as big as it fits on the top half of the screen, with the map below and larger street names, for bright sun or near sight. Off unless you turn it on.", "On this device"],
        ["Turn the map to my heading", RIDE_SET[0].upper() + RIDE_SET[1:], "The map turns with you during a ride" + (", from the phone's compass until GPS gives a heading" if _c.V125 else "") + ". On unless you turn it off.", "On this device"],
    ],
)

# v0.10.2 (brought forward from v0.11.0): station names larger than street names, and the place names.
import common
# v0.12.1 (#434): in a ride, street and major-trail names are placed before shops, place names and icons.
# v0.12.1 (#451): cards and menus close after 30 s untouched, except in accessibility mode.
IDLE_CLOSE = ("""
<li>During a ride or Roam, map cards, the road info and the side menus close after 30 seconds with no touch, wheel
or key, and the map goes back to you. In accessibility mode nothing closes on its own, since a screen reader's
reading touches nothing. A menu that closes with the focus in it hands the focus to its button; a map card hands
it to the map.</li>""" if common.V121 else "")
RIDE_NAMES = ("""
<li>In a ride, street and major-trail names are placed before shop and neighbourhood names and the water,
restroom and repair icons, which give way to them, and are drawn over the route, so the streets around you,
your route's own included, keep their names. Station names and hazard marks still come first.</li>""" if common.V121 else "")
# v0.12.2 (#479): the route line carries the names of the streets and paths it follows.
ROUTE_LINE_NAMES = ("""
<li>The route line itself is named: each named street or path it follows is labelled along the line, in
the street names' type and white outline (15 px, or 20 px and shortened in a ride), with paths in the
major-trail names' purple, and darker in accessibility mode like the other names. A stretch with no
name is left unlabelled. In a ride the route's names come before the other street names, so the street
you are on keeps its name. The labels are drawn on the map only; <strong>Directions</strong> with
<strong>Full detail</strong> says every name in words, so a screen reader hears them there.</li>""" if common.V122 else "")
CUE_CHOICE = ("""Start ride starts at once, in Plan and Go, with RouteMaker's
voice saying every turn until you change them in Settings, Riding, or in """ + ("More, then the Settings gear," if common.V124 else "More") + """ during a ride.""" if common.V121 else
"""The first Start ride in Plan asks both (Go never asks);
you can change them later in Settings, Riding, or in Ride settings during a ride.""")
DCA = (" National Airport's station is labelled National Airport (DCA), and the base map's own airport\nnames are left off near the airport stations." if common.V12 else "")
INTERSTATE = (" Interstate names and route shields wait for zoom 14, where every road is drawn at full strength;\nUS and state route numbers show as the base map has them." if V11 else "")
STATION_NAMES = ' Metro and MARC station names are drawn larger than street names (18 px, 24 px while riding)\nand on top of the map\'s pins and route, from city zoom in. Where names crowd, the station with the\nmost lines keeps its name. Town names are in extra-bold type, and neighborhood names in\nextra-bold small capitals, both on the same white outline. Every other name on the map (parks, water,\ntrails, scenic spots, route numbers) is in the street names\' type and outline too.' if RELEASE >= (0, 10, 2) else ""

# v0.12.4 (#513): arrival times, spoken.
A_WHERE = (''', and how far the next stop and the end are and when you should reach them: "1.2 miles
to stop 2, arriving about 6:42 AM"''' if common.V124 else "")
A_ARRIVE = (""" The to-go line under the turn is read in full: "To stop 2, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM".""" if common.V124 else "")
body = f"""
<p class="lead">RouteMaker is built to be used without seeing the map: with a screen reader, a keyboard,
large text or high contrast. This page lists every accessibility setting, where it is, and how to use
it.</p>

{glance.panel(glance.accessibility(), '''<ul>
<li>All the settings are on the Settings page: in Plan, the last button in the bar at the bottom of the
planner; in Go, the Menu.</li>
<li><strong>High contrast</strong> for stronger lines, text and colors; <strong>Accessibility
mode</strong> for keyboard and screen reader map tools; <strong>Announcements</strong> for how much a
screen reader is told.</li>
<li>For rides: <strong>Say cues with</strong>, <strong>How much to say</strong> and <strong>Large text
during a ride</strong>.</li>
<li>Every setting is kept on the device you set it on.</li>
</ul>''', 'What the stress levels mean: <a href="/about/stress.html">Stress ratings</a>. Turn cues and leaving the route: <a href="/about/routing.html#riding">While you ride</a>.')}

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#where">Where the settings are</a></li>
<li><a href="#seeing">Seeing the map</a></li>
<li><a href="#screen-reader">With a screen reader or keyboard</a></li>
<li><a href="#riding">During a ride</a></li>
<li><a href="#android">In the Android app</a></li>
<li><a href="#standards">What RouteMaker aims for</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="where">Where the settings are</h2>
<p>Open Settings: in Plan it is the last button in the bar at the bottom of the planner, and in Go it is
the Menu. The
riding settings are under Riding and the rest under Display. Each is kept on the device you set it on,
not in your account, so set them once on each phone or computer you use{c('code')}.</p>
{fig_where}
{summary}

<h2 id="seeing">Seeing the map</h2>
<p>High contrast makes the map and the panels stronger, and the stress map never relies on color
alone: each level has its own dash pattern and width.</p>
{fig_dashes}
<ul>
<li><strong>High contrast</strong> (Settings, Display) draws the stress lines and their outlines
bolder, makes the panel's borders and grey text stronger, darkens the street names on the map, and
switches the stress map to colors that don't rely on red and green. The dash patterns stay the same.
It turns on by itself when your device asks for more contrast{c('contrast')} and you haven't chosen,
and then says so; you can turn it off there. Map layers says where it is.</li>
<li><strong>Fonts.</strong> The app is set in Atkinson Hyperlegible, and the street names on the map in
Atkinson Hyperlegible Next, typefaces designed by the Braille Institute for low-vision
readers{c('atkinson')}. Street names sit on a white outline so they stay readable over the colored
lines. Major trails are named along the line in purple, from the zoom where every street appears: a
trail on a regional or longer bike route (or, if paved, a long walking route), or a named trail at least
2.5 mi [4 km] long (5 mi [8 km] if unpaved). Close in, every path's name is purple too.{STATION_NAMES}{DCA}{INTERSTATE}</li>
<li><strong>Text size.</strong> Panels follow your browser's or phone's zoom. During a ride, the
<strong>Large text</strong> button (Aa) makes the next turn as big as it fits on the top half of the
screen, with no ride text under 16 pt, and makes the map's street names larger.</li>
<li><strong>Dark mode</strong> follows your device for the panels; the map stays light, so the stress
colors read the same. Windows' contrast themes are supported{c('contrast')}.</li>
<li><strong>Less motion.</strong> When your device asks for reduced motion, the turning section arrows
and the sliding of points as you reorder them are turned off.{COMPASS_MOTION}</li>
</ul>

<h2 id="screen-reader">With a screen reader or keyboard</h2>
<p>Everything you can do on the map can also be done without it. Turn on <strong>Accessibility
mode</strong> for Map tools, choose how much you are told with <strong>Announcements</strong>, and use
the directions and junction lists to read a route.</p>
{fig_keys}
<h3>Getting started</h3>
<ol>
<li>Press Tab once: the first button on the page is <strong>Accessibility mode</strong>. Turn it on,
and focus moves to Map tools, by the map's zoom buttons. It is also in Settings, Display. With it on,
Plan's panel says how to use Map tools.</li>
<li>Press Tab again for <strong>Skip to the route planner</strong> (<strong>Skip to ride mode</strong>
during a ride). The planner is a landmark named Route planner.</li>
<li>Type places into From, To and Add a stop in the planner. Stops can be put in another order with the
keyboard, or removed, there too, without the map.</li>
</ol>
<h3>Map tools</h3>
<p>With Accessibility mode on, <strong>Map tools</strong> by the zoom buttons offers <strong>Add point
at map center</strong> (in Go, <strong>Set destination at map center</strong>) and <strong>Road info at
map center</strong>. Move the map with the arrow keys, then choose one. Escape closes Map tools and
returns focus to its button. The keys above work whether Accessibility mode is on or off; with NVDA or
JAWS, the map's keys need focus mode.</p>
<h3>Announcements</h3>
<p>Announcements in Settings, Display, sets what screen readers are told. <strong>Brief</strong> says
the route, guidance and errors. <strong>Full</strong> also says what the app is doing, such as "Finding
your location" and "Planning a route". If you leave it unset, Go is brief and Plan is full. Routes,
guidance and errors are always said.</p>
<h3>Reading a route</h3>
<ul>
<li><strong>Directions</strong> is the route as a numbered list, with each road's stress level and each
warning in words. <strong>Full detail</strong> adds more, and the list can be copied or downloaded as
text.</li>
<li><strong>The junction list</strong> in the route summary names each stressful junction and how far
along it is; each row opens the same card as the marker on the map.</li>
<li><strong>Road info</strong> says a road's name, level and why, in words: street names on the map
itself are pictures a screen reader can't reach.</li>
<li><strong>Manual mode</strong> in Plan says when it turns on and off, and a label under the map's bar
says it is on.</li>
</ul>

<h2 id="riding">During a ride</h2>
<p>Choose who says the cues and how much they say. {CUE_CHOICE}</p>
{fig_cues}
<ul>
<li><strong>Say cues with</strong>: <strong>My screen reader</strong>, <strong>RouteMaker's
voice</strong>, <strong>Both</strong>, or <strong>Neither (on screen only)</strong>. Cues never move
focus.</li>
<li><strong>How much to say</strong>: <strong>Full</strong>, every turn, early and again close to it;
<strong>Stoker</strong>, each turn once ahead and as it happens, with busy crossings and stops, made for
a blind stoker on a tandem; <strong>Quiet</strong>, only arrival.</li>
<li><strong>Where am I?</strong> says where you are at any time and centers the map on you again{A_WHERE}; on a
keyboard, press W or C while focus is in the ride panel.{A_ARRIVE}</li>
<li>Cues say when the route goes onto a <strong>service road</strong>, alley or parking aisle, and name
the main road beside it: "Left onto the service road beside East-West Highway."</li>
<li>At a <strong>traffic circle</strong> the cue counts the exits: "Take the 3rd exit onto P Street NW
at Dupont Circle". Only streets are counted, not slip lanes, service lanes or paths. Where the turn card
draws an unusual junction as a picture, the cue says the same as it would with a plain arrow.</li>
<li>A short path across a road between two turns is said as the crossing, with a straight-on arrow:
"Cross Redland Road, then left onto Redland Road bike lane". A trail fork whose branches both lean off
(a Y) gets its own cue, such as "Bear left to stay on Rock Creek Trail", and a hairpin, such as a ramp
curling up onto a bridge, is said on the side you actually turn.</li>
<li>A trail's or climb's elevation profile names the compass direction at each end, and a screen reader
hears it, such as "Runs north to south."</li>
<li>The <strong>Large text</strong> button (T on a keyboard, in the ride panel) turns large text on and off; a screen
reader hears whether it is pressed, and each press says "Large text on" or "off".</li>
<li>With <strong>Say cues with</strong> set to <strong>My screen reader</strong>, the map is hidden from
the screen reader during a ride, so swiping goes from the next turn straight to the ride's buttons.</li>
<li><strong>Turn the map to my heading</strong>, in {RIDE_SET}, turns the map with you; turn it off
to keep north up.{COMPASS}</li>
<li>In a ride the map's street names are larger and shortened (R St NW), and the turn card uses fewer
words (0.2 mi, not In 0.2 mi; 20 min, not about 20 min) so its type and arrow can be larger. A screen
reader still hears the whole sentence, including "about".</li>{RIDE_NAMES}{ROUTE_LINE_NAMES}{IDLE_CLOSE}
<li><strong>End ride</strong> is a slider, so it isn't ended by a stray tap; the arrow keys or End move
it too.</li>
<li><strong>End ride</strong> and <strong>Road closed</strong> have larger text, and stay on one line on
the narrowest phones.</li>
<li>When a ride ends, "Ride ended." is said and the focus goes to <strong>Done</strong>; the figures
follow on the <strong>ride summary</strong> card. The elevation chart and the stress bar each have a text
version beside them. The summary stays until you choose Done or Undo. It is always in
large text, one figure to a line, with nothing smaller than 16 pt.</li>
</ul>

<h2 id="android">In the Android app</h2>
<p>The Android app keeps cues going with the screen locked{c('mobile')}.</p>
<ul>
<li>Cues are said with the phone's own text-to-speech, and location keeps working with the screen
locked, shown by a "Riding with RouteMaker" notification. It never asks for location all the time.</li>
<li>The latest cue is shown in a silent notification, so TalkBack doesn't say each cue twice.</li>
<li>A short buzz confirms when a long press picks up the route line, and Group Ride alerts buzz and are
said at once.</li>
<li>In a browser, RouteMaker asks to keep the screen on during a ride and says so if it can't.</li>
</ul>

<h2 id="standards">What RouteMaker aims for</h2>
<p>The aim is WCAG 2.2 level AA{c('wcag')} for everything outside the map itself, with nothing shown by
color alone and a non-map way to do every action. Screen reader users and blind stokers on tandems are
part of the intended audience, and each release is checked in a real browser for focus order, contrast
and screen reader names.</p>
"""

body, refs = R.finish(body)
html = page(
    "accessibility", "Accessibility",
    "RouteMaker's accessibility settings, where they are and how to use them: high contrast, accessibility mode, announcements and ride cues.",
    body, refs,
)
