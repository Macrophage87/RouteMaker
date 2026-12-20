"""Using RouteMaker: a guide to Go, Plan, the ride screen, Layers, Save and load, Settings, Suggest and ride
links ("For docs, see what features are missing and add them", the owner, 2026-10-20). Labels are the
app's own, from frontend/src (app/Go.tsx, app/Planner.tsx, app/Sheets.tsx, RideMode.tsx, GpxPanel.tsx,
lib/dials.ts, lib/neighbours.ts, lib/routeChoice.ts, lib/sharedRoutes.ts, lib/shareCard.ts,
lib/deviceProfiles.ts, lib/offlineRoutes.ts, lib/savedRoutes.ts, lib/corridor.ts, lib/lightTimes.ts,
lib/rideDock.ts, lib/rideGroup.ts)."""
import common
from common import NARROW_LH, NARROW_W, V11, LazyRefs, arrow, box, figure, page, text
import glance

GH = "https://github.com/Macrophage87/RouteMaker/blob/main"
R = LazyRefs([
    ("noaa", 'NOAA Global Monitoring Laboratory, Solar Calculator and its formulas (after Meeus, Astronomical Algorithms). <a href="https://gml.noaa.gov/grad/solcalc/">gml.noaa.gov/grad/solcalc</a>'),
    ("garmin", 'Garmin, FIT SDK: courses and course points. <a href="https://developer.garmin.com/fit/">developer.garmin.com/fit</a>'),
    ("gpx", 'TopoGrafix, GPX 1.1 schema. <a href="https://www.topografix.com/GPX/1/1/">topografix.com/GPX/1/1</a>'),
    ("dc311", 'DC 311 online. <a href="https://311.dc.gov/citizen/s/">311.dc.gov</a>'),
    ("code", f'RouteMaker\'s screens, in the code. <a href="{GH}/frontend/src/app/Go.tsx">Go.tsx</a>, <a href="{GH}/frontend/src/app/Planner.tsx">Planner.tsx</a>, <a href="{GH}/frontend/src/RideMode.tsx">RideMode.tsx</a>, <a href="{GH}/frontend/src/GpxPanel.tsx">GpxPanel.tsx</a>, <a href="{GH}/frontend/src/app/Sheets.tsx">Sheets.tsx</a>'),
    ("mobile", f'RouteMaker\'s Android app. <a href="{GH}/mobile/README.md">mobile/README.md</a>'),
])
c = R.c


# Phone layouts: each figure below also gets a NARROW_W-wide drawing, the same content restacked.
NW = NARROW_W - 20
NC = NARROW_W / 2


def nlines(x, y, rows, cls="ts", anchor="start"):
    return "\n".join(text(x, y + i * NARROW_LH, r, cls, anchor) for i, r in enumerate(rows))


def nsplit(s, n):
    """s on one line if it has n characters or fewer, else on two lines split near the middle."""
    if len(s) <= n:
        return [s]
    words = s.split()

    def score(i):  # both halves fit, then a break after a comma or semicolon, then the most even
        a, b = " ".join(words[:i]), " ".join(words[i:])
        return (max(len(a), len(b)) > n, words[i - 1][-1] not in ",;", abs(len(a) - len(b)))
    best = min(range(1, len(words)), key=score)
    return [" ".join(words[:best]), " ".join(words[best:])]

# ---- Figure: Go, three steps ------------------------------------------------------------------
F = "use-go"
g = []
steps = [("Where to?", "a place, or Home, Food,", "Water, Restroom"), ("Choose a line", "Your route, More direct,", "Trailmaxxed"),
         ("Start ride", "cues, re-routes,", "Road closed")]
for i, (a, b, c2) in enumerate(steps):
    x = 10 + i * 252
    g.append(box(x, 14, 228, 74, [a, b, c2], "bxa" if i == 2 else "bx"))
    if i < 2:
        g.append(arrow(F, x + 230, 51, x + 250, 51))
lines = [("Your route", "#1d4ed8", None), ("More direct", "#1f2937", None), ("Trailmaxxed", "#0f766e", None)]
for i, (name, col, _) in enumerate(lines):
    y = 116 + i * 24
    g.append(f'<line x1="262" y1="{y}" x2="400" y2="{y}" stroke="#ffffff" stroke-width="10" stroke-linecap="round"/>')
    g.append(f'<line x1="262" y1="{y}" x2="400" y2="{y}" stroke="{col}" stroke-width="6" stroke-linecap="round"/>')
    g.append(text(410, y + 5, name, "t"))
g.append(text(262, 196, "Each a different color, named on the map.", "ts"))
n = []
y = 8
for i, (a, b, c2) in enumerate(steps):
    n.append(box(10, y, NW, 74, [a, b, c2], "bxa" if i == 2 else "bx", lh=NARROW_LH))
    y += 74
    if i < 2:
        n.append(arrow(F + "-n", NC, y + 2, NC, y + 22))
        y += 26
y += 30
for i, (name, col, _) in enumerate(lines):
    yy = y + i * 30
    n.append(f'<line x1="20" y1="{yy}" x2="130" y2="{yy}" stroke="#ffffff" stroke-width="10" stroke-linecap="round"/>')
    n.append(f'<line x1="20" y1="{yy}" x2="130" y2="{yy}" stroke="{col}" stroke-width="6" stroke-linecap="round"/>')
    n.append(text(146, yy + 5, name, "t"))
y += 3 * 30 + 6
n.append(nlines(10, y, nsplit("Each a different color, named on the map.", 36)))
go_narrow = (y + 32, "\n".join(n))
fig_go = figure(
    F, "Go in three steps",
    "Go has three steps. Type a place in Where to?, or press Home, Food, Water or Restroom. Choose a line: "
    "your route in blue, More direct in near-black, Trailmaxxed in teal, each named on the map. Then press "
    "Start ride for turn cues, re-routes and the Road closed button.",
    760, 206, "\n".join(g),
    "Go is the phone's short way to a route; everything else is in Plan.",
    narrow=go_narrow,
)

# ---- Figure: Plan's points --------------------------------------------------------------------
F = "use-plan"
g = []
rows = [("From", "your start"), ("Stop 1", "drag the grip to reorder"), ("Stop 2", ""), ("To", "your finish")]
for i, (a, b) in enumerate(rows):
    y = 14 + i * 40
    g.append(box(10, y, 150, 32, [a], "bxa" if i in (0, 3) else "bx"))
    if b:
        g.append(text(172, y + 21, b, "ts"))
g.append(box(10, 180, 150, 32, ["Add a stop"], "bx"))
g.append(box(172, 180, 130, 32, ["Best order"], "bx"))
g.append(text(400, 22, "Then choose", "tb"))
for i, (a, b) in enumerate([("Ride type", "and its two sliders"), ("Ride time", "Weekend, rush, off-hours, night"),
                            (("Loop", "on at first for most ride types") if V11 else ("Make it a loop", "start and finish the same")), ("Undo and Redo", "every change to the points")]):
    y = 34 + i * 46
    g.append(box(400, y, 350, 38, [a, b], "bx"))
n = []
y = 8
for i, (a, b) in enumerate(rows):
    n.append(box(10, y, 110, 36, [a], "bxa" if i in (0, 3) else "bx", lh=NARROW_LH))
    if b:
        n.append(text(132, y + 24, b, "ts"))
    y += 44
n.append(box(10, y, 145, 36, ["Add a stop"], "bx", lh=NARROW_LH))
n.append(box(165, y, 145, 36, ["Best order"], "bx", lh=NARROW_LH))
y += 70
n.append(text(10, y, "Then choose", "tb"))
y += 12
for a, b in [("Ride type", "and its two sliders"), ("Ride time", "Weekend, rush, off-hours, night"),
             (("Loop", "on at first for most ride types") if V11 else ("Make it a loop", "start and finish the same")), ("Undo and Redo", "every change to the points")]:
    n.append(box(10, y, NW, 54, [a, b], "bx", lh=NARROW_LH))
    y += 62
plan_narrow = (y, "\n".join(n))
fig_plan = figure(
    F, "Plan's points and choices",
    "Plan lists the points: From, any stops, and To, with Add a stop and Best order under them. A stop's grip "
    "drags it to a new place in the order. Then choose the ride type and its two sliders, the ride time "
    "(weekend, weekday rush, weekday off-hours or night), " + ("Loop, which most ride types start with on until you set an end" if V11 else "Make it a loop") + ", and Undo or Redo for any change to "
    "the points.",
    760, 222, "\n".join(g),
    "Up to 25 points. Points can also be added by tapping the map.",
    narrow=plan_narrow,
)

# v0.12.2 (#469): the assistant key is retired; Settings lists connected apps only.
AI_SETTING = ("""<li><strong>Account &gt; AI assistants</strong> lists the assistant apps you connected, each with
Disconnect, and links to <a href="/about/assistants.html">AI assistants</a> for how to connect one.</li>"""
              if common.V122 else """<li><strong>AI assistant</strong> keys and connected apps: <a href="/about/assistants.html">AI
assistants</a>.</li>""")
# v0.12.2 (#479): street and path names along the route line, in Plan, Go and rides.
ROUTE_NAMED = (" On the map, the route line carries the name of each street or path it follows, in Plan, Go and\nrides." if common.V122 else "")
# v0.12.4 (#496): the shared link's preview draws the route on the base map.
PREVIEW = ("""the route's line
on a map of the streets, parks and water around it, with its distance and climb beside the RouteMaker
icon. Where the route starts, ends or stops near Home, the part of it inside Home's circle and any pin
there are left out, and the map stays.""" if common.V124 else """the route's line,
distance and climb beside the RouteMaker icon.""")
RIDE_BUTTONS = (["Where am I?", "Large text", "Broadcast", "Detour", "311", "More"] if common.V121
                else ["Where am I?", "Large text", "Calmer", "Flatter", "Detour", "311", "Settings (gear)"] if common.V12
                else ["Where am I?", "Large text", "Detour", "311", "Settings (gear)"])
# Seven buttons fit the phone frame only closer together.
RB_STEP, RB_R, RB_NSTEP, RB_NTOP = (24, 10, 30, 150) if common.V12 else (36, 14, 40, 160)
# ---- Figure: the ride screen -------------------------------------------------------------------
F = "use-ride"
g = []
g.append(f'<rect x="250" y="8" width="260" height="300" rx="18" class="bx"/>')
g.append(box(262, 20, 236, 30, ["End ride  |  Road closed"], "bxa"))
g.append(box(262, 58, 236, 56, ["Next turn", "0.2 mi, Left onto R St NW"], "bx"))
g.append(text(380, 170, "the map, along your route", "ts", "middle"))
for i, lab in enumerate(RIDE_BUTTONS):
    y = 132 + i * RB_STEP
    g.append(f'<circle cx="480" cy="{y}" r="{RB_R}" class="fillacc"/>')
    g.append(text(530, y + 5, lab, "t"))
    g.append(arrow(F, 524, y, 498, y))
g.append(text(10, 32, "Top: two big buttons", "tb"))
g.append(text(10, 52, "End ride is a slider,", "ts"))
g.append(text(10, 70, "so a stray tap won't end it.", "ts"))
g.append(text(10, 96, "The turn card: the next", "ts"))
g.append(text(10, 114, "turn and how far.", "ts"))
g.append(text(10, 280, "Light times: Sunset 6:22 PM (22 min)", "ts"))
n = []
n.append(f'<rect x="10" y="8" width="{NW}" height="370" rx="18" class="bx"/>')
n.append(box(22, 22, NW - 24, 38, ["End ride  |  Road closed"], "bxa", lh=NARROW_LH))
n.append(box(22, 68, NW - 24, 56, ["Next turn", "0.2 mi, Left onto R St NW"], "bx", lh=NARROW_LH))
for i, lab in enumerate(RIDE_BUTTONS):
    y = RB_NTOP + i * RB_NSTEP
    n.append(f'<circle cx="282" cy="{y}" r="{RB_R}" class="fillacc"/>')
    n.append(text(238, y + 5, lab, "t", "end"))
    n.append(arrow(F + "-n", 244, y, 264, y))
n.append(text(NC, 362, "the map, along your route", "ts", "middle"))
n.append(text(10, 410, "Top: two big buttons", "tb"))
n.append(nlines(10, 434, ["End ride is a slider,", "so a stray tap won't end it.", "The turn card: the next", "turn and how far."]))
n.append(text(10, 528, "Light times: Sunset 6:22 PM (22 min)", "ts"))
ride_narrow = (542, "\n".join(n))
fig_ride = figure(
    F, "The ride screen",
    "The ride screen has End ride and Road closed across the top; End ride is a slider so a stray tap won't "
    "end it. Below them is the turn card with the next turn and how far it is. Round buttons on the map's "
    "right edge are " + ("Where am I?, Large text, Broadcast, Detour, 311 and More" if common.V121 else "Where am I?, Large text, " + ("Calmer, Flatter, " if common.V12 else "") + "Detour, 311 and a Settings gear") + ". Near sunrise or sunset, a line gives the time "
    "and how long until it.",
    760, 316, "\n".join(g),
    "What each button does is in the list below.",
    narrow=ride_narrow,
)

# ---- Figure: Layers --------------------------------------------------------------------------
F = "use-layers"
g = []
secs = [("Traffic stress", "the stress map, lanes on busy roads, junctions, hazards"),
        ("Water and restrooms", "fountains, restrooms, repair stands, racks" if common.V170 else "fountains, taps, restrooms, repair stands"),
        ("Rail stations", "Rail and bus stops; closures and elevator outages" if common.V440
         else "Metro and MARC; closures and elevator outages"),
        ("Bikeshare and e-bikes", "Capital Bikeshare docks, bikes and room"),
        ("Places to see", "museums, gardens, viewpoints"),
        ("Trails and terrain", "trail ratings, climbs, topo lines")]
for i, (a, b) in enumerate(secs):
    y = 12 + i * 40
    g.append(box(10, y, 230, 32, [a], "bxa" if i == 0 else "bx"))
    g.append(f'<rect x="252" y="{y + 8}" width="30" height="16" rx="8" class="fillacc"/>')
    g.append(text(296, y + 21, b, "ts"))
n = []
y = 8
for i, (a, b) in enumerate(secs):
    n.append(box(10, y, 240, 36, [a], "bxa" if i == 0 else "bx", lh=NARROW_LH))
    n.append(f'<rect x="266" y="{y + 9}" width="36" height="18" rx="9" class="fillacc"/>')
    d = nsplit(b, 36)
    n.append(nlines(14, y + 58, d))
    y += 36 + 14 + len(d) * NARROW_LH + 10
layers_narrow = (y, "\n".join(n))
fig_layers = figure(
    F, "The Layers sheet",
    "Layers has one row per section, each with one switch and its own key inside: Traffic stress, Water and "
    "restrooms, Rail stations, Bikeshare and e-bikes, Places to see, and Trails and terrain. Plan also has "
    "Scenic and " + ("Potential closures" if common.V170 else "DC permits") + ", and Mass Ride has federal land.",
    760, 256, "\n".join(g),
    "Each section's key is inside it; open a section to see its layers one by one.",
    narrow=layers_narrow,
)

# ---- Figure: Save and load ---------------------------------------------------------------------
F = "use-save"
g = []
outs = [("Save route", "My routes, up to 200, with versions"),
        ("Keep for offline", "up to 10, on this device"),
        ("Share", "a link, a ride link, or an image"),
        ("Export", "GPX, FIT, TCX, PDF, lock-screen image"),
        ("Send to Garmin", "straight to Garmin Connect")] + ([("Send to Wahoo", "straight to your Wahoo app")] if common.WAHOO else [])
MORE = (len(outs) - 5) * 23
g.append(box(10, 92 + MORE, 150, 50, ["Your route"], "bxa"))
for i, (a, b) in enumerate(outs):
    y = 8 + i * 46
    g.append(arrow(F, 162, 117 + MORE, 238, y + 19))
    g.append(box(240, y, 170, 38, [a], "bx"))
    g.append(text(422, y + 24, b, "ts"))
n = []
n.append(box(10, 8, NW, 40, ["Your route"], "bxa", lh=NARROW_LH))
y = 70
n.append(f'<path class="ar" d="M24,48 L24,{y + (len(outs) - 1) * 82 + 37}"/>')
for a, b in outs:
    d = nsplit(b, 32)
    n.append(box(42, y, NARROW_W - 52, 74, [a] + d, "bx", lh=NARROW_LH))
    n.append(arrow(F + "-n", 24, y + 37, 40, y + 37))
    y += 82
save_narrow = (y, "\n".join(n))
fig_save = figure(
    F, "Where a route can go",
    "From a route you can: Save route, to My routes, up to 200 with versions; Keep for offline, up to 10 on "
    "this device; Share it as a link, a ride link or an image; Export it as GPX, FIT, TCX, a PDF or a "
    "lock-screen image; or Send to Garmin" + (" or Send to Wahoo." if common.WAHOO else "."),
    760, 240 + 2 * MORE, "\n".join(g),
    "All of these are in Save and load, and Share is under the route too.",
    narrow=save_narrow,
)


# v0.10.2 (#339): the Suggest sheet is called Reports; 311 in a ride is one tap; the checklist has times,
# archives old entries by itself and is pointed to after End ride.
R102 = common.RELEASE >= (0, 10, 2)
SHEET = "Reports" if R102 else "Suggest"
SHEET_IN = "Reports" if R102 else "the Suggest sheet"
# Days an unchecked 311 entry stays open before it is archived (frontend/src/lib/report311Log.ts STALE_DAYS).
STALE_DAYS = 30
SUGGEST_HEAD = "Reports and ride links" if R102 else "Suggest, 311 and ride links"
SUGGEST_INTRO = ("""<p><strong>Reports</strong> holds your 311 checklist, for problems on the street you report to
the city, and the ways to suggest a correction to the map's admins. Ride links let a group see each other
on the route.</p>""" if R102 else """<p>Suggest sends a correction to the map's admins; 311 logs a problem on the street for you to report;
ride links let a group see each other on the route.</p>""")
LOG_311_START = ("""<li>During a ride, the <strong>311</strong> button shows all six problems at once: Pothole, Downed tree,
Vehicle parked in a bike lane, Roadway or bikeway obstructed, Streetlight out and Something else. One tap
logs it where you are, with no note to type. Where RouteMaker can send DC reports itself, a DC
problem is sent at once and goes straight to Archived. In Plan, the map's right-click or long-press menu has
<strong>Log for 311</strong>.</li>
""" if R102 else """<li>During a ride, the <strong>311</strong> button logs a problem where you are; in Plan, the map's
right-click or long-press menu has <strong>Log for 311</strong>.</li>
""")
LOG_311_TIMES = " Each entry says when it was logged, and once checked off, when it was reported." if R102 else ""
LOG_311_MORE = (f"""
<li>An entry left unchecked for {STALE_DAYS} days moves to <strong>Archived</strong> by itself, marked not
reported. It is kept there, and checking it off there still records it as reported.</li>
<li>When you end a ride with problems still to report, the ride summary says how many and that Reports is
in Go's Menu and Plan's bottom bar, with an <strong>Open Reports</strong> button.</li>""" if R102 else "")

def glance_fig() -> str:
    F = "glance-using"
    g = []
    cols = [("Go", ["Where to?", "Start ride"]), ("Plan", ["Points, ride type", "Directions"]),
            ("Bars and Menu", ["Layers, Save and load", SHEET + ", Settings"])]
    for i, (a, items) in enumerate(cols):
        x = 10 + i * 252
        g.append(box(x, 12, 236, 40, [a], "bxa"))
        g.append(arrow(F, x + 118, 54, x + 118, 70))
        g.append(box(x, 72, 236, 64, items, "bx", bold_first=False))
    g.append(text(380, 160, "Go and Plan share one route: switch at any time.", "ts", "middle"))
    n = []
    y = 8
    for a, items in cols:
        n.append(box(10, y, NW, 36, [a], "bxa", lh=NARROW_LH))
        n.append(arrow(F + "-n", NC, y + 38, NC, y + 54))
        n.append(box(10, y + 56, NW, 56, items, "bx", bold_first=False, lh=NARROW_LH))
        y += 128
    n.append(nlines(NC, y + 8, ["Go and Plan share one route: switch", "at any time."], "ts", "middle"))
    return figure(
        F, "Using RouteMaker at a glance",
        "Three places. Go: Where to? and Start ride, for a quick trip on a phone. Plan: the points, the ride type "
        "and the directions, for building a route. Layers is on Go's top bar; Save and load, " + SHEET + " and "
        "Settings are in Go's Menu. In Plan, all of them are on the bottom bar. Go and Plan share one route, and you can switch at any time.",
        760, 172, "\n".join(g),
        "Where each thing is.",
        narrow=(y + 40, "\n".join(n)),
    )


# What v0.11.0 adds to Plan (loop by default, Set as end, plan lines, Start at current location).
FOLD_ONE = ", and opening one of them closes the one that was open" if V11 else ""
WIDE_PLAN = """
On a screen at least 1200 px wide, the route's results (its totals, Start ride, GPX, Link and these folds)
sit in their own card on the right of the map, and the planner on the left keeps the points, the ride type,
its settings and the Route button.""" if V11 else ""
MY_ROUTE_ROW = ("a <strong>More</strong> button that opens its GPX, Rename, Versions (in Plan) and Delete"
                if common.V12 else "Rename, Versions, GPX and Delete")
SAME_CHOICE = (" Load route's <strong>Snap to roads</strong> and <strong>Exactly as drawn</strong> are the same"
               " choice, made before the file opens." if common.V12 else "")
MY_GO = ("""<strong>Home</strong> (once set, one line with <strong>Change</strong>) and
<strong>Go's ride type</strong>""" if common.V12 else
"""<strong>Home</strong>, <strong>Go's ride type</strong>, and <strong>Open
in</strong> (Go, Plan, or by screen size: a phone opens in Go, even from a shared link, which it shows
in Go; a wider screen opens in Plan)""")
OPENS_IN = (""" The app opens in Go on a phone and in Plan on a computer, a shared route
included; a tab keeps the view it was last in, and pressing Go or Plan counts for that tab only.""" if common.V12 else "")
# v0.12.0 (#392): Calmer and Flatter on the ride screen.
# v0.12.4 (#513): the clock time you should arrive at the next stop and the end.
# v0.12.5 (#544): the compass turns the map before the first GPS heading.
COMPASS_START = (""" Until GPS knows which way you are going, which needs you moving, the map turns to
the way the phone faces, from its compass; on an iPhone, Start ride or Roam asks for motion and orientation
access first.""" if common.V125 else "")
# v0.12.5 (#541): a jog's turns as one arrow.
JOG_CARD = ("""
<li>Turns in quick succession, each within 330 ft [100 m] of the one before, are said together early, up to
three of them: "Right onto 6th Street, then immediately bear left onto Rhode Island Avenue". The turn card
draws them as one arrow, except through a U-turn or a traffic circle (which keeps its ring) or where the turns
wind back on themselves. Each turn still gets its own "now", said once you are past the turn before.</li>""" if common.V125 else "")
# v0.13.0 (#565): the arrival time, leaving now, beside the route's time in Go and Plan.
ARRIVE_NOW = ("""<li><strong>Arrival time:</strong> beside the route's time, Go's route sheet and Plan's totals give when
you would arrive if you left now, such as "1 h 48 min · arrive 8:27 AM" (in your device's 12- or 24-hour clock), kept up to date each minute. A screen
reader hears "arriving about 8:27 AM if you leave now". It isn't shown for a transit or bikeshare trip, on Mass
Ride, or when the <strong>When</strong> chosen isn't the time it is now, such as Weekend on a Tuesday
(<strong>Now</strong> always is).</li>
""" if common.V130 else "")
ARRIVAL = ("""<li><strong>To go</strong>: under the turn, a line gives the distance and time to the next stop, if
there is one, and to the end, and the clock time you should get there, in the usual clock for your phone's
language and region (6:42 AM or 18:42): "To stop 2: 1.2 mi (1.9 km), 8 min · 6:42 AM". A screen reader
hears "To stop 2, 1.2 mi (1.9 km), about 8 min, arriving about 6:42 AM". With Large text, To the end may
give way on a crowded screen; a screen reader still reads it. The times start from the route's own time
(<a href="/about/routing.html#route-time">How a route's time is worked out</a>), taken where it falls along
the route: a climb or a run of traffic signals still ahead counts where it is, not spread over the whole
ride. A route saved before v0.12.4 and the way back to a route you left spread the time evenly instead.
From half a mile [800 m] they shift toward your own pace against the plan for the same stretch, so a climb
taken at the pace the plan expects is not counted against you, fully by 3.1 mi [5 km], and never more than
twice as fast or as slow. A stop counts as at most 90 seconds, so a long stop doesn't slow your estimate,
and time off the route, paused or walking is left out.</li>
""" if common.V124 else "")
GPS_MARK = ("""
<li><strong>Screenshots in the beta</strong> show your GPS position in small print at the bottom left, so
a problem report says where it was taken. It is worked out on your phone and sent nowhere, but a
screenshot you post shows that spot.</li>""" if common.V310 else "")
WHERE_ARRIVE = (''' It also says how far the next stop and the end are and when you should
reach them: "1.2 miles to stop 2, arriving about 6:42 AM."''' if common.V124 else "")
EASE_V12 = """
<li><strong>Calmer</strong> (a car with a down arrow) and <strong>Flatter</strong> (a mountain with a down
arrow) plan again from where you are, with the way ahead first: Calmer moves the ride's traffic slider one step toward Calmest, Flatter its hills slider one step
toward avoiding hills. If the new route keeps to your line, you hear "Same route: no calmer way from
here." (or "no less steep way"). Press again for the next step; at the last one you hear "Already the calmest
route." or "Already the flattest route." (On a Mass Ride, whose traffic level is set, Calmer always
says so.) The steps last for this ride only, Plan's sliders stay as they
were, and a step that finds no route, or only one leading back to the old line, is undone. They are hidden on a shared or fixed route and once you
have arrived. A screen reader hears each one in full, such as "Calmer: less traffic, plan again from
here".</li>""" if common.V12 else ""
# v0.12.1 (#440): Broadcast on the ride screen; More holds Less traffic, Fewer hills, Skip this stop and the settings.
EASE = """
<li><strong>Broadcast</strong>, where your device has a share sheet, sends a <strong>Share ride</strong> link, as
Broadcast beside Start does, and once it has gone makes you the ride's leader; your ride carries on. It is not on
Ride the rest, a Roam detour, a ride you opened from someone else's link, or once you have arrived.</li>""" if common.V121 else EASE_V12
MORE_PANEL = """
<li><strong>More</strong> opens, under the top row, <strong>Change the route</strong>: <strong>Less traffic</strong>
(a car with a down arrow) and <strong>Fewer hills</strong> (a mountain with a down arrow) plan again from where you
are, with the way ahead first. Less traffic moves the ride's traffic slider one step toward Calmest, Fewer hills its
hills slider one step toward avoiding hills. If the new route keeps to your line, you hear "Same route: no calmer way
from here." (or "no less steep way"). Press again for the next step; at the last one you hear "Already the calmest
route." or "Already the flattest route." (On a Mass Ride, whose traffic level is set, Less traffic always says so.)
The steps last for this ride only, Plan's sliders stay as they were, and a step that finds no route, or only one
leading back to the old line, is undone. With a stop ahead, a line names it (such as "Next stop: Stop 2, Union
Market") above <strong>Skip this stop</strong>. These are hidden on a shared or fixed route and once you have
arrived, and pressing one closes the panel. Below them are the ride's settings: who says the cues and how much, and
<strong>Turn the map to my heading</strong>. Escape also closes the panel. A screen reader hears each in full, such as "Less traffic: plan again from here", and the button as "More: change the route, and ride
settings".</li>""" if common.V121 else """
<li>The <strong>Settings</strong> gear opens Ride settings: who says the cues and how much, and
<strong>Turn the map to my heading</strong>.</li>"""
# v0.12.5 (#535): a Topo lines bubble, just before the gear, always shown.
TOPO_BUBBLE = (""" <strong>Topo lines</strong> (the contour icon), just before the gear, is always there. It
turns the map's contour lines on or off, the same switch as Topo lines in Map layers, and says "Topo lines on."
or "Topo lines off.", and like those it closes the row; a screen reader hears its name and whether it is on. Where the server has no contours it
says they are not available, and with no signal it says it needs a connection.""" if common.V125 else "")
MORE_NAME = ("More: change the route or the map, and ride settings" if common.V125
             else "More: change the route, and ride settings")
# v0.12.4 (#515): More opens round bubble buttons beside it, not a panel; its gear opens the settings.
if common.V124:
    MORE_PANEL = """
<li><strong>More</strong> opens a row of round buttons to its left. <strong>Less traffic</strong> (a car with a
down arrow) and <strong>Fewer hills</strong> (a mountain with a down arrow) plan again from where you are, with the
way ahead first. Less traffic moves the ride's traffic slider one step toward Calmest, Fewer hills its hills slider
one step toward avoiding hills. If the new route keeps to your line, you hear "Same route: no calmer way from
here." (or "no less steep way"). Press again for the next step; at the last one you hear "Already the calmest
route." or "Already the flattest route." (On a Mass Ride, whose traffic level is set, Less traffic always says so.)
The steps last for this ride only, Plan's sliders stay as they were, and a step that finds no route, or only one
leading back to the old line, is undone. With a stop ahead, <strong>Skip this stop</strong> shows a skip mark with the
stop's number under it. These three are hidden on a shared or fixed route and once you have arrived, and pressing one closes
the row.""" + TOPO_BUBBLE + """ The <strong>Settings</strong> gear opens the ride's settings under the top row: who says the cues and how
much, and <strong>Turn the map to my heading</strong>.""" + COMPASS_START + """ Pressing More again closes the row and the settings. Escape
in the settings closes just them; Escape on the row closes both. Opening Detour, a dock list or 311 closes them too.
A screen reader hears each in full, such as "Less traffic: plan again from here" and "Skip stop 2, Union Market",
the gear as "Ride settings", and the button as \"""" + MORE_NAME + '''".</li>'''
LOAD_OPENS = """opens a short list. Not signed in, <strong>Sign in with Discord</strong> comes first (where
available). Then <strong>Open GPX file</strong> asks the ride type and whether to <strong>Snap to roads</strong>
(streets and paths bikes may ride; the default) or keep it <strong>Exactly as drawn</strong> (even where bikes may not ride), then
<strong>Choose file</strong>. Below are your saved routes, then the routes kept on this device; one tap opens one.
A search box appears once there are more than six.""" if common.V12 else "opens Save and load."
SAVE_ON_MAP = (f""" In Plan, once the route is up to date and you've picked it (when there is more than one line
to choose from), the big button at the top of the map, where <strong>Update route</strong> sits, becomes <strong>Save route</strong>, with <strong>Start ride</strong>
beside it (on a phone they read Save and Start). That Save also has <strong>Download GPX</strong>, and not
signed in it offers <strong>Sign in with Discord</strong> (where available; your plan is kept) or
Download GPX. A route someone sent you by link can be saved the same way. Any change to the plan brings
Update route back. With nothing planned yet, that button is <strong>Load route</strong>, which
{LOAD_OPENS}""") if R102 else ""
FIND_CHIP = """<li>Plan's map has a <strong>Find</strong> button that opens <strong>Food</strong>,
<strong>Water</strong> and <strong>Places to see</strong>.""" if R102 else """<li>Plan's map has <strong>Food</strong>, <strong>Water</strong> and <strong>Places to see</strong>
buttons."""
ON_COMPUTER = """ Start ride is made for a phone on your bike, so on a computer it first asks
(<strong>This looks like a computer</strong>): <strong>Go back</strong>, or <strong>Start anyway</strong>,
which isn't asked again in that tab.""" if R102 else ""
START_HERE = " With no points yet, <strong>Start at current location</strong> (in the\n<strong>Route</strong> button's place) sets your start where you are." if V11 else ""
LOOP_BULLETS = ("<li>On most ride types, Plan starts as a <strong>loop</strong>: the first point is the start and finish, each later tap is a\nstop, and the ride comes back. Untick <strong>Loop</strong> for a ride that ends somewhere else, or\nright-click the map (press and hold on a phone) and choose <strong>Set as end</strong>, choose\n<strong>Make this the destination</strong> on a search result, or <strong>End here</strong> on a station's card.\nEach ends the ride there and turns the loop off.\n<strong>Reverse</strong> rides the stops the other way round.</li>\n<li>While you plan, bold lines with arrows join your points in the order you'll ride them. A loop also\nshows its way back to the start. Drag a line to add a via point in that leg, the same as on a planned\nroute.</li>" if V11 else
                """<li><strong>Make it a loop</strong> makes the first point the start and the finish; Reverse rides the
stops the other way round.</li>""")
MANUAL_LOOP = ("""; turning it on during a loop turns the loop off. See
<a href="/about/routing.html">Routing</a>.</li>""" if V11 else
               """; see <a href="/about/routing.html">Routing</a>.</li>""")

ZOOMED_OUT_12 = """ At zoom 11 and further out, the stress map draws only the long trails, such as
the Capital Crescent, the Metropolitan Branch Trail and the W&amp;OD, and roads closed to cars at set
times. They show from the map's widest zoom, drawn above its main roads. From the next map update the
busiest bike corridors and long calm streets show there too, the long trails are named from zoom 10,
and the well-known corridors at zoom 10 and 11. From zoom 12 the other paths and roads join them, with busy roads drawn faint until zoom 14.
In a city the map builds up as a road map does for cars. Off-road paths, protected lanes, the busier
<a href="/about/stress.html#popular">popular bike corridors</a> and long calm streets come first, at zoom 12.
Painted lanes and the other corridors follow at zoom 13. Every other street, sidewalk and busy road waits for
zoom 14, and the base map still shows the streets until then.
From the next map update the network also joins up. At zoom 10 and 11 the calmest streets between the
trails, and the minor trails that join them, show with the long trails, and stray bits under a mile long that
join nothing are left off at zoom 11 and below. From zoom 12 a short street or two (up to about 650 ft [200 m]) linking two bike
lanes or paths, a calm street joining a short bit of lane or path to the rest, and a single busy block (up to
about 820 ft [250 m]) in a street drawn at zoom 12 or 13 show from zoom 12, while a short bit that joins
nothing and a dead end such as a cul-de-sac wait for zoom 14. On- and off-ramps wait for zoom 14 everywhere
unless they have a bike lane or path or are a popular corridor.
Where lines cross, the calmer way is drawn on top."""
SEND_GARMIN = ("""<strong>Send to Garmin</strong> sends the course to Garmin Connect. With
<a href="#settings">Garmin connected in Settings</a> it adds the course to Garmin Connect directly, under the
route's saved name (or its file name when it is not saved), and sending a saved route again updates that course
instead of adding a copy; your Garmin picks it up at its next sync. Without a connection the course goes as a FIT
file, as before, and so it does if Garmin turns the course down or cannot be reached: the line under the button
gives the reason first.""" if common.V12 else
    "<strong>Send to Garmin</strong> sends the course to Garmin Connect.")
ANDROID_GARMIN = ("""<strong>Send to Garmin</strong> hands the course to the Garmin Connect app, or adds it to
Garmin Connect directly once Garmin is connected. Connecting works in the app from its next update; until
then, connect on the website and the connection works in the app too.""" if common.V12 else
    "<strong>Send to Garmin</strong> hands the course to Garmin Connect.")
GARMIN_SETTING = ("""
<li><strong>Garmin</strong> (signed in, where offered): <strong>Connect Garmin</strong> takes
you to Garmin's page to allow it and brings you back to Settings, which says whether it worked. RouteMaker only
sends the courses you choose and reads nothing from Garmin but your account number. It keeps Garmin's sign-in
token, encrypted, that number, which course each saved route was sent as, and when you connected and last sent
one. <strong>Disconnect</strong> asks first, and Send to Garmin then goes back to
the file. More: the <a href="/privacy">privacy page</a>.</li>""" if common.V12 else "")
# v0.17.0 (#853): Plan's DC permits layer is now Potential closures.
PERMITS_NAME = "Potential closures" if common.V170 else "DC permits"
# v0.12.0 (#388): closures on the map with no route.
CLOSURES_ON_MAP = ("""
<li><strong>Closures</strong> in force now show on the map from zoom 11 even with no route (a route's own
closures show at any zoom): red where a road or path is closed, orange where a bike lane is blocked or construction can be ridden past. Each leaves the map
once it ends. """ + ("""DDOT's permits and planned work by DDOT, DC Water and WSSC Water show only with
Potential closures on, as a dashed line marked by a barrier on a dashed ring with a question mark.""" if common.V170 else
"DDOT's permits show only with DC permits on.") + """ More:
<a href="/about/routing.html#closures">Closures</a>.</li>""" if common.V12 else "")
FIRST_RIDE = ("""<li><strong>Start ride starts at once</strong>, in Plan as in Go, with the cues set in Settings,
Riding (RouteMaker's voice, saying every turn, until you change them)""" if common.V121 else
"""<li><strong>Before the first ride from Plan</strong> RouteMaker asks who says the cues and how much (Go
never asks; it uses your Settings)""")
# v0.12.1 (#436): stops and via points kept apart; stop names; stops on the ride map; re-routes; imports.
V121 = common.V121
STOPS_VIAS = ("""
<li>Once there is a start and an end, a tap or click on the map adds a <strong>via point</strong> (in a loop, a tap adds a stop), a small
hollow ring that only shapes the route: it has no number and is never a cue on the ride.
<strong>Ctrl+click</strong> (Cmd+click on a Mac), or <strong>Add as stop</strong> in the road panel, adds a
<strong>stop</strong>, a numbered blue pin, and asks for a name, which you can leave blank. Add as stop on a
food, water, sight or station card names the stop after the place without asking, and a place you pick in
Add a stop is a stop too. A stop's menu has <strong>Name this stop</strong> (<strong>Rename stop</strong> once
it has one), and the menu of any point between the start and the end turns a via point into a stop or
back.</li>
<li>A stop's name, the one you gave it or the place's when you added it from a search, a card or a list, goes with it: in links and saved
routes, in GPX route points, in FIT and TCX course points, to Garmin and Wahoo, and in the ride's cues
("You have reached stop 2, Union Market.").</li>""" if V121 else "")
# v0.12.5 (#529): signed in, Go's Home chip is Favorites, a popout of saved places.
FAVORITES = (""" Signed in, Home is <strong>Favorites</strong> instead. It pops out Home (or Set Home),
Work (or Set Work), then your other saved places in the order you added them, and one tap rides to one.
Favorites hold 20 places besides Home, Work among them; a spot outside the area the map covers can't be
saved. <strong>Add a place</strong> searches for one, and <strong>Edit</strong> has Change Home and
Remove, so More leaves out Change home. Favorites are kept with your account only, never on the device or in a log, and are deleted with it;
riding to one puts it in that plan's link, as any destination is.""" if common.V125 else "")
SAVE_SPOT = " and, signed in, <strong>Save to Favorites</strong>" if common.V125 else ""
SUMMARY_SAVE = (" Signed in, the summary offers <strong>Save to Favorites</strong> for the ride's destination, unless it"
                " is Home or already saved."
                if common.V125 else "")
# v0.12.5 (#532): Go's More has Saved routes, the list Plan's Load route opens.
SAVED_CHIP = ", <strong>Saved routes</strong>" if common.V125 else ""
SAVED_GO = (""" <strong>Saved routes</strong> opens the same list as Plan's <strong>Load route</strong>
(<strong>Sign in with Discord</strong> first when you are signed out, <strong>Open GPX file</strong>, then your
saved routes and the routes kept on this device); one tap opens a route in Go, ready for <strong>Start ride</strong>.
In Go a file always keeps to streets and paths bikes may ride: <strong>Exactly as drawn</strong> applies in Plan
only."""
            if common.V125 else "")
# v0.12.5 (#539): steep grade marks on a Mass Ride's or a Novice ride's route, keyed under Traffic stress.
STEEP_KEY = (""" On Mass Ride, where this section is titled "Riders per minute at 6 to 8 mph (10 to 13 km/h)", and on Novice and Nervous, this section's key also has the route's <strong>steep grade</strong>
marks: a rounded orange square where the grade is over 5% and a red one over 8%, uphill or downhill, with a
ramp that rises left to right for uphill and falls for downhill in the direction you ride. From zoom 13 the
grade shows beside it, such as "+9%" or "-6%" (<a href="/about/routing.html#steep">Steep grades</a>).""" if common.STEEP else "")
USE_SPOT = ("<strong>Set as start</strong>, <strong>Add as stop</strong> (it asks for a name) or <strong>Set as end</strong>"
            if V121 else "start, stop or finish here")
# v0.12.1 (#442): Detour has Water, Restroom, Food and Repair, and a Search box, in Ride and Roam alike.
DETOUR_SEARCH = """ four buttons, <strong>Water</strong>, <strong>Restroom</strong>, <strong>Food</strong> and
<strong>Repair</strong> (repair stands and bike shops), each listing the three nearest by bike, and a
<strong>Search</strong> box for anything else. What you type there, at least 3 letters, is matched against Find
food's places to eat by cuisine or name ("pizza", "coffee"), and is also sent to the place search, as Where to? does,
for any name, shop or address ("grocery", "bike shop"), with your position rounded to a grid about 0.6 mile [1 km]
across. The matches from both are measured by bike together and the three nearest are listed. A word for one of the
buttons ("bathroom", "pump", "lunch") does that button's search instead"""
RIDE_DETOUR = ("has" + DETOUR_SEARCH + ". <strong>Detour here</strong> on a place it lists") if common.V121 else """lists the nearest <strong>Water</strong> or <strong>Restroom</strong>;
choosing one"""
ROAM_DETOUR = ("has" + DETOUR_SEARCH) if common.V121 else """finds the three nearest <strong>Water</strong>, <strong>Restroom</strong>
or <strong>Food</strong> places by bike"""
ROAM_TYPED = (" (a typed search also sends your words, with the rounded position, to the place search), for the"
              " weather check every 5 minutes (rounded on the server to about 0.7 mi [1.1 km] before anyone else is"
              " asked)") if common.V121 else ""
DETOUR_STOPS = (""" With a stop ahead, except on a shared or fixed route, each place it
lists has <strong>Instead of stop 2</strong> (with that stop's number) to go there in its place, and a screen reader
hears the button as Detour with "or change stop 2" at the end; <strong>Skip this stop</strong> is in More.""" if V121 else "")
REROUTE_VIAS = (""" Whenever the ride plans again (off the route,
Re-plan from here, Road closed, Less traffic, Fewer hills or a Detour), it keeps every stop still ahead but treats via
points as guides: one less than half a mile [800 m] ahead is dropped, so you are never sent back to touch
it.""" if V121 else "")
GPX_KINDS = (""" A file's points without a name, and the points added to fit a track,
become via points. Named points become stops and keep their names; a name that only says what the point is,
such as Stop 2 or Start, is dropped, and a point named Via point, as RouteMaker writes them, stays a via
point.""" if V121 else "")
RIDE_STOPS = ("""<li>The stops still ahead are drawn on the ride's map with their numbers and names; via
points are not.</li>
""" if V121 else "")
# v0.12.1 (#445): weather along the route, before Start, in a ride and in Roam.
WEATHER_ROUTE = ("""
<p><strong>Weather.</strong> In Go and Plan, the route's warnings include any National
Weather Service alert in force along it while you would ride it, leaving now (a plan set for another time is
not checked), each with an <strong>NWS notice</strong> link to the
NWS's page for the place, and a rain line such as "Rain expected in about 20 min, near mile 5.0 (8.0 km)." with
<strong>Forecast: Open-Meteo</strong> beside it. Start ride never waits for this. See
<a href="/about/routing.html#weather">Weather</a> for which alerts are shown.</p>""" if V121 else "")
WEATHER_RIDE = ("""<li><strong>Weather</strong> is checked once the ride knows where you are on the route, and every 5 minutes, along the rest of
the route. A new alert is said once ("Weather alert: Severe Thunderstorm Warning until 6:45 PM.", with "until" only where
the NWS gives the end time), and again only if the NWS changes its end time or severity, interrupting
for an Extreme alert or a Severe warning; rain is said when it is first forecast, when it comes within 15 minutes,
and when it turns heavy. Both stay in the bottom panel until you press the big <strong>Dismiss</strong> button (an X) beside them; an alert you have not dismissed, or rain
coming within 15 minutes or turning heavy, brings them back.</li>
""" if V121 else "")
WEATHER_ROAM = ("""
<li><strong>Weather</strong> where you are is checked every 5 minutes, for alerts and for rain in the next hour
("Rain expected in about 45 min, where you are."), said and shown as in a ride.</li>""" if V121 else "")
# v0.12.1 (#433, #451): the map goes back to the rider, and cards and menus close, after 30 s untouched.
RIDE_IDLE = ("""<li><strong>Left alone.</strong> During a ride or Roam, if you have moved the map by hand, 30 seconds
with no touch, wheel or key and nothing open puts it back on you, following at the ride's zoom (<strong>Where am
I?</strong> does it at once). The same 30 seconds closes a map card (a stop, place, station, closure or climb), the
road info and the side menus (Detour, More, the dock, 311, Riders, Alert), and the map then goes back to you. Kept
open: a menu you are typing or speaking in (a Detour search, Alert's Other, its microphone) and anything asking you
something (Alert's Send to everyone?, Already done?, a stop's name, the group's question, Resume your ride?). In
accessibility mode nothing closes on its own. A map card's close button (X) is 44 px across.</li>
""" if V121 else "")
# v0.12.4 (#511): photos in a post.
FEATURED_PHOTOS = (""" A post can carry up to 20 photos, under About this ride or under a highlight, each
with alt text and sometimes a caption. An admin adds them on the post's page, under <strong>For
admins</strong>, <strong>Photos</strong>: alt text saying what the photo shows is required, the caption is
optional, and <strong>Where</strong> picks the section. The browser makes the photo smaller and saves it
again as a JPEG, so its location, date and camera details don't go with it; the site removes anything
that's left. If the browser can't open a photo (some phone formats), save it as a JPEG or PNG first. To
change a photo's alt text, caption, section or order, or to delete it, use the admin. A photo keeps its
highlight's number, so after removing or reordering highlights check where each photo sits; one numbered
past the last highlight shows under About this ride.""" if common.V124 else "")
# v0.12.4 (#496): until then the link's picture is the route's line on the base map.
FEATURED_LINE = ("the route's line on a map of the streets around it until then." if common.V124
                 else "the route's line until then.")
# v0.12.1 (#456): Featured routes, posts around one exact route, listed at /routes/.
FEATURED_CHIP = ", <strong>Featured routes</strong>" if V121 else ""
FEATURED = ("""
<li><strong>Featured routes</strong>, behind <strong>More</strong>, opens the list of featured routes: rides
written up around one exact route, those in season first, and those out of season in a closed <strong>Out of
season</strong> fold. Each is a page of its own you can share, with, where the post has them, the title and its
season, a row of figures (distance, climbing, descent, riding time and ride type), the map, <strong>Open in
RouteMaker</strong>, <strong>Download GPX</strong>, <strong>Send to Garmin</strong> and <strong>Send to
Wahoo</strong>, Plan's elevation and traffic stress charts, then <strong>About this ride</strong>, <strong>Who it's
for</strong> and <strong>Highlights</strong>; a highlight whose stretch the post marks has a small map of it. The route is a copy kept as it was when the post was written, so a
map update or an edit of the saved route does not change it. Only the site's admins write them. A link to a post
shows its map as the picture once an admin has set it, and """ + FEATURED_LINE + FEATURED_PHOTOS + "</li>" if V121 else "")
# v0.12.1 (#458): a MARC station's card gives each way's next train.
MARC_CARD = (""" A MARC station's card gives the next scheduled train each way, and from the next timetable update
names its line, such as Penn Line.""" if V121 else "")
# v0.12.1 (#444): restarting part way asks which stops are done; a ride left going can be resumed.
RIDE_RESUME = ("""<li><strong>Already done?</strong> If the ride finds you already past one of its stops, as when you
start again part way along or resume a ride, it lists the route's stops with the ones behind you ticked ("Ticked stops
are skipped. Untick one to go back to it."). <strong>Continue</strong> rides the rest. Untick a stop and the ride plans
a way back to it; tick one ahead to skip it. Escape is Continue with the ticks as they are. It is not asked after Undo
on the ride summary or on a Bikeshare or transit leg.</li>
<li><strong>Resume your ride?</strong> Start ride keeps the ride's route and stops on this device only, never on the
server: no track, times or distances, only what was planned. Each new plan during the ride replaces it, and End ride
removes it. If the app closes during a ride, opening it again within 12 hours of the route's last change offers
<strong>Resume ride</strong>, which starts the ride again from where you are, or <strong>Not now</strong>, which
forgets it; Escape only puts the question off until the app next opens. Roam, Ride the rest, a Roam detour and
Bikeshare or transit legs cannot be resumed yet.</li>
""" if V121 else "")
WAHOO = common.WAHOO
SEND_WAHOO = ("""
<li><strong>Send to Wahoo</strong> appears once you are signed in and <a href="#settings">Wahoo is connected
in Settings</a>. It adds
the route to your Wahoo app as a FIT course with turn cues, fitted to a Wahoo ELEMNT, and the app sends it to
your ELEMNT. Sending a saved route again updates it. If Wahoo turns it down, cannot be reached or is no longer
connected, the FIT course is saved instead, for the Wahoo app to open, and the line under the button gives the
reason first.</li>""" if WAHOO else "")
WAHOO_SETTING = ("""
<li><strong>Wahoo</strong> (signed in, where offered): <strong>Connect Wahoo</strong> works as Connect Garmin
does, through Wahoo's page. RouteMaker only sends the routes you choose and reads nothing from Wahoo but your
account number. It keeps Wahoo's sign-in token, encrypted, that number, which routes it sent, and when you
connected and last sent one. <strong>Disconnect</strong> asks first, and the routes already sent stay in your
Wahoo app. Deleting your account also removes from Wahoo up to 100 routes sent through your current
connection; any it cannot reach stay in the Wahoo app.</li>""" if WAHOO else "")
ANDROID_WAHOO = ("""
<li><strong>Send to Wahoo</strong> works the same way once Wahoo is connected; connecting it in the app works
from the app's next update.</li>""" if WAHOO else "")
ZOOMED_OUT = ZOOMED_OUT_12 if common.V12 else """ At zoom 11 and further out, the stress map draws only the long trails, such as
the Capital Crescent, the Metropolitan Branch Trail and the W&amp;OD, and roads closed to cars at set
times. They show from the map's widest zoom, drawn above its main roads. From the next map update the
busiest bike corridors and long calm streets show there too, and the long trails are named from zoom 10.
From zoom 12 the other paths and roads join them. A soft cyan band marks the
<a href="/about/stress.html#popular">popular bike corridors</a>, and where lines cross the calmer way is
drawn on top.""" if V11 else ""

# v0.12.0 (#365): Broadcast, the ride leader, following, dots on or off the route, Lost and Wait up, Speak, 2 minutes.
GROUP_LINKS = ('''<li><strong>Broadcast</strong>, a small button beside Start ride in Plan and Go where your browser can
share, opens your phone's share sheet with a link to the route. Once you send it, your ride starts and
you are its leader. If the route isn't ready or the share fails, it says so beside the button and nothing
starts. <strong>Share ride</strong> makes you the leader too; sharing the same route again, without
leaving the page, keeps you the leader of both links.</li>
<li>Everyone who opens the same link is on the same ride, and sees the others as dots, with no names.</li>
<li>Opening a Share ride or Broadcast link <strong>follows the leader</strong>: the map moves with the
leader's dot, which has a wide ring round it. You see it at once, before you answer whether to show
yourself. A link opened in Plan follows the leader too, so someone at home can watch the ride.</li>
<li>While the leader rides with the app open, their phone sends the route it is riding (dashed, so a
re-route shows) and the path it has taken so far (solid), about every 2 minutes and whenever the route
changes, so someone who opens the link late sees where the ride has been. The start of the path is left
out until it is 650 ft [200 m] from where it began, as rides often start at home.</li>
<li>Moving or zooming the map stops following. Tap the riders count and turn on <strong>Follow the
leader</strong> to follow again. While you ride yourself, the map follows you instead.</li>
<li>When the link opens, it asks once whether to <strong>show me as a dot</strong>, and your role:
<strong>Participant</strong>, <strong>Lead line</strong>, <strong>Sweep</strong> or
<strong>Corker</strong>. Your dot is sent only while the app is open, and only within a quarter mile
[400 m] of the route. On a Share ride or Broadcast link, while you ride, it is shown on or off the
route, so the leader and riders who get separated can find each other. It stops when you turn it off
(tap the riders count), close the app, are off the route for 10 minutes (not counted while you ride a
Share ride or Broadcast link), or 12 hours after the start.</li>
<li><strong>Alert</strong> sends one tap to everyone on the link with your location. A Group Ride has
Rider off the back; Crash; Mechanical or flat, stopping; Wrong turn; Lost, separated from the group;
Wait up, regroup; and Other. A Mass Ride has Extensive rider spread; Emergency vehicle coming through;
Aggressive person; Medical emergency or crash; Rerouting, road closed; Lost, separated from the ride;
and Other. Crash and Medical ask first and offer to call 911.</li>
<li>In Alert, Other, on the website where your browser supports it (it does not work in the Android app),
<strong>Speak</strong> fills the box from what you say; check it, then tap Send. It needs a connection: your browser's maker (such as Google for Chrome or
Apple for Safari) turns the recording into text.</li>
<li>The server keeps dots, the leader's route and path, and alerts in memory only, for 2 minutes. A
phone's random ride code and its alert counts are forgotten 2 minutes after it last checked in.</li>
''' if common.V12 else '''<li>Everyone who opens the same <strong>Share ride</strong> link is on the same ride, and sees the
others as dots, with no names.</li>
<li>When the link opens, it asks once whether to <strong>show me as a dot</strong>, and your role:
<strong>Participant</strong>, <strong>Lead line</strong>, <strong>Sweep</strong> or
<strong>Corker</strong>. Your dot is sent only while the app is open and you are within a quarter mile
[400 m] of the route, and stops when you turn it off, close the app, are off the route for 10 minutes,
or 12 hours after the start. The server keeps a dot for 2 minutes, in memory only.</li>
<li><strong>Alert</strong> sends one tap to everyone on the link with your location. A Group Ride has
Rider off the back, Crash, Mechanical or flat, Wrong turn and Other; a Mass Ride has Extensive rider
spread, Emergency vehicle coming through, Aggressive person, Medical emergency or crash, Rerouting and
Other. Crash and Medical ask first and offer to call 911.</li>
''')

# v0.12.0 (#369): Roam, a ride with no destination from Go.
ROAM = (f"""
<h3 id="roam">Roam</h3>
<p>With nothing planned in Go (no start or destination), on any ride type but Mass Ride, the big
button is <strong>Roam</strong>: a ride with nowhere set.</p>
<ul>
<li>The map follows you, and the card names the road you are on and, once you are moving, up to three roads ahead, within
about half a mile [800 m], each with how far it is in a straight line and its stress level. They are
read from the map already on your phone, so nothing is sent.</li>
<li><strong>Detour</strong> {ROAM_DETOUR}. <strong>Ride here</strong> starts an ordinary ride there, and
ending that ride brings you back to roaming.</li>{WEATHER_ROAM}
<li><strong>Broadcast</strong>, a round button, shares a link others can follow your dot and the way you
ride with, while your app is open (see <a href="#suggest">ride links</a>).</li>
<li>The next sunrise and sunset show in the corner, with the minutes left once it is within the
hour.</li>
<li><strong>End roam</strong> is slid, like End ride, so a bump does not end it.</li>
<li>Your position stays on your phone, except when you search for a Detour or ride to one{ROAM_TYPED}, and while
you broadcast, when the server keeps it for 2 minutes.</li>
</ul>
""" if common.V12 else "")

CROWDED = """ Where they would crowd each other, as downtown, some wait until you zoom in. The route's
list names all the water and restrooms near your route, and Repair, in Go's More, lists the nearest
stands.""" if V11 else ""

body = f"""
<p class="lead">How to use RouteMaker, screen by screen. Each section starts with the short version;
open More for the detail.</p>

{glance.panel(glance_fig(), '''<ul>
<li><strong>Go</strong>, for a quick trip: say where, choose a line, Start ride.</li>
<li><strong>Plan</strong>, for building a route: points, ride type, directions.</li>
<li>Both show the same route; the switch at the top changes between them.</li>
<li><strong>Layers</strong> is on Go's top bar, and <strong>Save and load</strong> is in Go's Menu. In Plan,
both are on the bottom bar.</li>
</ul>''', 'How routes are chosen: <a href="/about/routing.html">Routing</a>. The ride types: <a href="/about/ride-types.html">Ride types</a>. Screen reader and keyboard use: <a href="/about/accessibility.html">Accessibility</a>.')}

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#go">Go</a></li>
<li><a href="#plan">Plan</a></li>
<li><a href="#ride">On the ride screen</a></li>
<li><a href="#layers">Layers and the road panel</a></li>
<li><a href="#save">Save, share and export</a></li>
<li><a href="#settings">Settings and your account</a></li>
<li><a href="#suggest">{SUGGEST_HEAD}</a></li>
<li><a href="#android">The Android app</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="go">Go</h2>
<p>Type where you are going in <strong>Where to?</strong>, or press a place button, then choose one of
the lines on the map and press <strong>Start ride</strong>{c('code')}.</p>
{fig_go}
<ul>
<li><strong>Where to?</strong> starts finding the route while you are still looking at the top result.
Tapping the empty box lists the places you picked recently, once there are some.</li>
<li><strong>Place buttons:</strong> <strong>Home</strong>, <strong>Food</strong>,
<strong>Water</strong> and <strong>Restroom</strong>; <strong>More</strong> adds
<strong>Metro</strong> (the three nearest stations, closed ones marked), <strong>Repair</strong>,
<strong>Sights</strong>{SAVED_CHIP}{FEATURED_CHIP} and Change home. The first press of Home asks where home is: search for it or
tap the map.{FAVORITES}{SAVED_GO}</li>
<li><strong>The route card</strong> shows the start, the number of stops and the destination; Edit
opens the points. <strong>Add a stop</strong> under it puts a place where it adds the least distance,
and <strong>Best order</strong> appears with two or more stops. Undo takes a stop back out.</li>
<li><strong>Route choice:</strong> beside your route, Go can draw <strong>More direct</strong> and
<strong>Trailmaxxed</strong>, each with how much time or busy riding it saves or adds. More direct is
up to two notches more tolerant of traffic and is shown only when it saves at least a minute.
Trailmaxxed is planned at the top of the traffic slider and is shown only when it takes at least
250 ft [80 m] off busy riding. Press a line, or its row, to choose it; your own setting doesn't
change.</li>
{ARRIVE_NOW}<li><strong>Transit offer:</strong> on Novice and Nervous, when the only way through is a busy road,
<strong>Own bike + transit</strong> and <strong>Bikeshare + transit</strong> appear beside the route,
each naming the busy stretch it avoids.</li>
<li><strong>Ride types:</strong> Go shows the commuting types as buttons; <strong>More ride
types</strong> lists every type in groups, with a search box. A star puts a type you use first, and is
kept with your account when you are signed in.</li>
<li><strong>Shared places:</strong> a location shared from another app (a map pin or a link) opens in
RouteMaker as the destination.</li>{FEATURED}
</ul>
{ROAM}
<h2 id="plan">Plan</h2>
<p>Plan is the full planner: build the route point by point, choose how it should ride, and read its
directions, elevation and junctions before you go.</p>
{fig_plan}
<h3>Points</h3>
<ul>
<li><strong>How to start:</strong> <strong>Help</strong>, the (i) button by the map's credits on every
screen, opens a short how-to, the four-line summary of how RouteMaker works, links to these pages, and the
map's credits. It starts closed.{START_HERE}</li>
<li>Type places into <strong>From</strong>, <strong>To</strong> and <strong>Add a stop</strong>, or tap
the map. Up to 25 points in all.</li>{STOPS_VIAS}
<li>Drag a stop's grip to move it, or use <strong>Best order</strong> to put the stops in the order that
rides best; the start and the finish stay where they are.</li>
{LOOP_BULLETS}
<li><strong>Undo</strong> and <strong>Redo</strong> cover every change to the points (Ctrl+Z, and
Ctrl+Shift+Z or Ctrl+Y). <strong>More</strong> has Reset and Clear.</li>
<li><strong>Manual mode</strong> draws straight lines between points you place, for a stretch the
router won't take{MANUAL_LOOP}
</ul>
<h3>How it rides</h3>
<ul>
<li><strong>Ride type</strong> and its <strong>traffic</strong> and <strong>hills</strong> sliders:
<a href="/about/ride-types.html">Ride types</a>.</li>
<li><strong>Ride time:</strong> Weekend, Weekday rush, Weekday off-hours, or Night, 9 PM to 7 AM. Rush
hour and night change how busy roads are taken to be; weekends open roads closed to cars at
weekends.</li>
<li><strong>Cargo Bike</strong> asks what you carry: Carrying cargo, or Cargo with passengers.</li>
<li><strong>Rider and bike weight</strong> (Settings, Riding) makes climbs cost what they cost you;
it is kept private.</li>
<li><strong>Show bike lanes on high-stress roads</strong> (Layers, Traffic stress) draws the painted
lanes on LTS 4 and Avoid roads and counts them in the route's totals. Off unless you turn it on.</li>
<li>When you are not signed in, a plan whose points are more than about 93 mi [150 km] apart asks
you to confirm before it is planned.</li>
</ul>
<h3>Reading the route</h3>
<p>Under the route are its folds: <strong>Elevation and climbs</strong>, <strong>Stress and
facilities</strong>, <strong>Directions</strong> (with <strong>Full detail</strong>, and a copy or
download as text), <strong>Junctions to watch</strong>, <strong>Other routes</strong> (up to three
more at the top of the traffic slider) and <strong>Water and restrooms</strong> along the way. Each
starts closed{FOLD_ONE}. A line under the time gives sunrise or sunset when it falls during the ride or within
about an hour of arriving, worked out on your device{c('noaa')}.{WIDE_PLAN}{ROUTE_NAMED}</p>{WEATHER_ROUTE}

<h2 id="ride">On the ride screen</h2>
<p>Start ride follows you along the route with turn cues, re-plans if you leave it, and keeps the map
for the route in case you lose signal.{ON_COMPUTER}</p>
{fig_ride}
<ul>
{FIRST_RIDE}; see
<a href="/about/accessibility.html#riding">Accessibility</a>. The screen is kept on while you
ride.</li>
<li>At an unusual junction, such as a five-way or a left onto a service road, the turn card draws the
junction instead of a plain arrow. Your way is solid with its arrowhead, the other roads are dashed,
and a service road's main road is drawn where it lies: behind the turn when you cross it first, ahead
when you turn short of it. At a traffic circle the card draws the ring with your exit's number in it,
and the cue counts the exits, for example "Take the 3rd exit onto P Street NW at Dupont Circle". Only
streets are counted, not slip lanes, service lanes or paths. Ordinary crossroads keep the plain
arrow.</li>
<li>A short path across a road between two turns is said as the crossing, with a straight-on arrow:
"Cross Redland Road, then left onto Redland Road bike lane". A trail fork whose branches both lean off
(a Y) gets its own cue, such as "Bear left to stay on Rock Creek Trail", and a hairpin, such as a ramp
curling up onto a bridge, is said on the side you actually turn.</li>{JOG_CARD}
{ARRIVAL}<li><strong>Where am I?</strong> says where you are and centers the map on you again.{WHERE_ARRIVE}
<strong>Large text</strong> makes the next turn as big as it fits.</li>{EASE}
<li><strong>Detour</strong> {RIDE_DETOUR} re-plans the ride through it and on along the rest of the route.{DETOUR_STOPS}</li>
<li><strong>Road closed</strong> plans a way round from where you are: "Road closed. Finding a way
round."</li>
<li><strong>311</strong> logs a problem where you are, for reporting later; see
<a href="#suggest">below</a>.</li>{MORE_PANEL}
{RIDE_STOPS}{RIDE_RESUME}{WEATHER_RIDE}{RIDE_IDLE}<li><strong>Off the route</strong>, RouteMaker plans again from where you are.{REROUTE_VIAS} <strong>Keep the planned
route</strong> stops that until you are back on it, and shows the way back instead.</li>
<li><strong>No signal:</strong> at Start ride, the map within about 1,000 ft [300 m] either side of the
route is kept on your device, so dead spots still show the stress lines. It is cleared when the ride
ends. Only map tiles are kept, never where you were.</li>
<li><strong>In the background:</strong> after 10 minutes with the page out of sight, the ride pauses to
save battery and stops using your location; <strong>Resume</strong> carries on.</li>
<li><strong>Back gesture:</strong> swiping back during a ride does nothing, so a glove or a bump
can't leave the ride.</li>{GPS_MARK}
<li><strong>Bikeshare rides</strong> show the time since you undocked, counting up, and <strong>Ride to
the nearest dock</strong> finds the closest dock with room, or the one that adds least to the ride.
Stopping by a dock for a while marks the bike as docked; <strong>Restart the time</strong> starts the
count again.</li>
<li><strong>Waiting for a train or bus</strong>, the ride shows where the next one is and when it is
due. Times say whether they are live or scheduled, and a countdown shows when there are under
five minutes to spare.</li>
<li><strong>End ride</strong> shows the ride summary; <strong>Undo</strong> picks the ride back up,
keeping the figures recorded so far.{SUMMARY_SAVE} See <a href="/about/routing.html#riding">While you
ride</a>.</li>
</ul>

<h2 id="layers">Layers and the road panel</h2>
<p>Layers turns the map's extras on and off, one switch per section, with each section's key inside
it. Pressing and holding a road, or right-clicking it, opens the road panel.</p>
{fig_layers}
<h3>The layers</h3>
<ul>
<li><strong>Traffic stress</strong>: the stress map, Show bike lanes on high-stress roads, the
junction markers and, from the next map update, the route's hazard marks. The levels: <a href="/about/stress.html">Stress
ratings</a>.{ZOOMED_OUT}{STEEP_KEY}</li>
<li><strong>Water and restrooms</strong>: drinking fountains and taps (with untreated water marked),
flush and portable restrooms, and bike repair stands, from street zoom.{CROWDED}</li>
<li><strong>Rail stations</strong>: Metro and MARC, with closed stations struck through and elevator
outages on the station icons.{MARC_CARD}</li>
<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each.</li>
<li><strong>Places to see</strong>: museums, gardens, viewpoints and more. Off unless you turn it
on.</li>
<li><strong>Trails and terrain</strong>: trail ratings, climbs and topo lines; see
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</li>
<li>In Plan, also <strong>Scenic</strong> and <strong>{PERMITS_NAME}</strong>, both off by default. Neither
changes the route.</li>{CLOSURES_ON_MAP}
</ul>
<h3>Finding things on the map</h3>
<ul>
{FIND_CHIP} <strong>Find food</strong>
has Crab, Coffee, Pizza, Tacos, Ice cream and Farm stands, near you or in the map's view.</li>
<li><strong>Repair stands and bike shops</strong> (Go's More, Repair) lists the nearest.</li>
<li>On towpaths and long trails, <strong>trail mile markers</strong> are shown on the map, in the road
panel and in Where am I?. Zoomed in, a mile with no post is marked too, measured along the trail.</li>
</ul>
<h3>The road panel</h3>
<ul>
<li>The road's name, its stress level and why, in words.</li>
<li><strong>Use this spot:</strong> {USE_SPOT}, or <strong>Set as Home</strong>{SAVE_SPOT}.</li>
<li><strong>Street View</strong>, the newest Mapillary photo facing along the road where there is one, and <strong>Edit in
OSM</strong> to fix the map itself.</li>
<li><strong>Suggest a change…</strong>: a road's level, a junction, or a hazard on a Mass Ride.</li>
</ul>

<h2 id="save">Save, share and export</h2>
<p>Save and load, on Plan's bottom bar or in Go's Menu, keeps, shares and exports routes, and opens files from other apps.</p>
{fig_save}
<h3>Keep</h3>
<ul>
<li><strong>Save route</strong> (signed in) puts the route in <strong>My routes</strong>, up to 200,
each with {MY_ROUTE_ROW}. A search box finds a route by name.{SAVE_ON_MAP}</li>
<li><strong>Keep for offline</strong> keeps a planned route on this device, up to 10, so it opens
without signal, in the installed app or a browser tab. The last ride is kept too.</li>
<li>Before a route is exported or kept, RouteMaker warns if it goes through a closure.</li>
</ul>
<h3>Share</h3>
<ul>
<li><strong>Copy link</strong> and <strong>Share</strong> give a link to the route. <strong>Share
route</strong>: others can look it over, change it, or ride it their own way. <strong>Share
ride</strong>: everyone rides this exact route, never re-routed, and each can choose to show where
they are (see <a href="#suggest">ride links</a>).</li>
<li><strong>Keep shared link</strong>: 1 year after last opened, Permanently, or Until a date. Shared
links are listed in Save and load, where you can turn one off.</li>
<li><strong>Share as image</strong> draws the route as a picture: Square 1080 × 1080, Portrait 1080 ×
1350, Story 1080 × 1920 or Landscape 1200 × 630, with a QR code if you want one.</li>
<li>A shared link shows a preview in text messages, Discord and other chat apps: {PREVIEW}</li>
</ul>
<h3>Export</h3>
<ul>
<li><strong>GPX track</strong>{c('gpx')}; <strong>FIT course</strong> and <strong>TCX course</strong>,
with turn cues{c('garmin')}; <strong>PDF cue sheet</strong> and <strong>PDF handlebar strip</strong> to
print; and a <strong>cue sheet image</strong> for a phone's lock screen.</li>
<li>Choose your bike computer (Any, Garmin Edge, Wahoo ELEMNT or Hammerhead Karoo) so the cues and the
course fit what it can hold.</li>
<li>{SEND_GARMIN}</li>{SEND_WAHOO}
</ul>
<h3>Open a file</h3>
<ul>
<li><strong>Open GPX…</strong> reads a file in your browser; it is never uploaded. Up to 20 MB and
100,000 points.{GPX_KINDS}</li>
<li>In Plan, <strong>Snap to the map's streets</strong> turns the track into a plan you can change, or
<strong>Follow the file exactly</strong> rides it as drawn, for a road closed for an event.{SAME_CHOICE}</li>
</ul>

<h2 id="settings">Settings and your account</h2>
<p>Settings holds My Go, the riding and display settings, the app install, and your account. Sign in to
keep your settings and routes on every device.</p>
<ul>
<li><strong>My Go:</strong> {MY_GO}. Kept with your account when you are signed in, otherwise on
this device.{OPENS_IN}</li>
<li><strong>Riding</strong> and <strong>Display:</strong> cues, large text, rider and bike weight, high
contrast and the rest, on <a href="/about/accessibility.html">Accessibility</a>.</li>
<li><strong>Install RouteMaker</strong> adds it to your home screen when the browser offers it. When a
new version is ready, a line says so with Reload; it never interrupts a ride.</li>
<li><strong>Account:</strong> <strong>Sign in with Discord</strong> keeps My Go, starred ride types and
saved routes with your account. <strong>Delete account</strong> says what is deleted and what is kept,
and asks once.</li>
{AI_SETTING}{GARMIN_SETTING}{WAHOO_SETTING}
</ul>

<h2 id="suggest">{SUGGEST_HEAD}</h2>
{SUGGEST_INTRO}
<h3>Suggest a change</h3>
<ul>
<li>Press and hold a road (or right-click it), then <strong>Suggest a change…</strong>: a road's
traffic stress, a junction, or a hazard on a Mass Ride. <strong>The road at the map's center</strong>
in {SHEET_IN} does the same without the map.</li>
<li>Nothing changes until an admin reviews it. Admins work through suggestions, closures and hazards in
<strong>Review</strong>, beside Go and Plan.</li>
</ul>
<h3>311</h3>
<ul>
{LOG_311_START}<li>The log is a checklist in {SHEET}, grouped by the 311 website for each place (DC 311{c('dc311')},
Montgomery County, Prince George's County, Baltimore and others). Report each one there, then check it
off.{LOG_311_TIMES} The log is kept with your account.</li>{LOG_311_MORE}
</ul>
<h3>Group Ride and Mass Ride links</h3>
<ul>
{GROUP_LINKS}<li>Planning a Mass Ride: <a href="/about/mass-ride.html">Mass Ride</a>.</li>
</ul>

<h2 id="android">The Android app</h2>
<p>The Android app is RouteMaker with cues that keep going when the screen is locked{c('mobile')}.</p>
<ul>
<li>On first launch it asks for the site's address.</li>
<li>RouteMaker links shared to the app open in it.</li>
<li>{ANDROID_GARMIN}</li>{ANDROID_WAHOO}
<li>Locked-screen cues, the ride notification and the buzzes: <a href="/about/accessibility.html#android">Accessibility</a>.</li>
</ul>
"""

body, refs = R.finish(body)
html = page(
    "using", "Using RouteMaker",
    "How to use RouteMaker: Go, Plan, the ride screen, layers, saving, sharing and exporting routes, settings, " + ("reports" if R102 else "suggestions") + " and ride links.",
    body, refs,
)
