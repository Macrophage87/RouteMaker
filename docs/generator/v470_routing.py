"""v0.47.0 docs audit fixes, area: routing (the routing page).

Accuracy fixes from the 2026-12-22 docs audit, and its writing standard: each section a short plain
paragraph, a diagram where it helps, and an expand box with full technical detail, each number
labeled (law, literature, measured, owner's choice, or our default) and numbered citations.

The page is folded before the layers run (common.fold), so a new section is written here already
folded: its first paragraph and diagram, then a <details class="more"> box. New citations are
numbered after the page's 37 (SOURCES below, from sources.REGISTRY).

Text that mapnow.py later rewrites ("From the next map update, ...") is kept word for word.
"""

import common
import sources
from common import NARROW_LH, NARROW_W, arrow, box, escape, figure, text

# New sources on this page, numbered after the 37 it lists (v430.PAGE_SOURCES).
SOURCES = ["rm_routing", "rm_junctions", "cfr_4_30", "noaa_coops", ("dc_dpw_snow", "ddot_snow"),
           "fdot_roadwatch", "rm_closure_agent", "rm_ice", "rm_scorecard"]
_N = {}
for _i, _k in enumerate(SOURCES, 38):
    for _key in (_k if isinstance(_k, tuple) else (_k,)):
        _N[_key] = _i


def c(*nums) -> str:
    """A parenthetical citation, "(n)" or "(n, m)", as v430 writes them; a key is a new source."""
    ns = sorted({n if isinstance(n, int) else _N[n] for n in nums})
    links = ", ".join(f'<a href="#ref-{n}" aria-label="Source {n}">{n}</a>' for n in ns)
    return f' <span class="cite">({links})</span>'


def more(title: str, body: str) -> str:
    return (f'<details class="more"><summary>More: {escape(title)}</summary>\n<div class="more-body">\n'
            f"{body}\n</div></details>\n")


# ---- Diagrams -----------------------------------------------------------------------------

def _engine_fig() -> str:
    fid = "engine"
    steps = [
        ("Map", "OpenStreetMap", "+ stress ratings"),
        ("Road graph", "stress written", "into each way"),
        ("Valhalla", "your ride type's", "bike options"),
        ("Calm search", "other routes,", "up to 5 rounds"),
        ("Route", "the calmest worth", "its distance"),
    ]
    w = []
    x = 10
    for i, lines in enumerate(steps):
        w.append(box(x, 20, 130, 66, list(lines), "bxa" if i == 4 else "bx"))
        if i < 4:
            w.append(arrow(fid, x + 130, 53, x + 152, 53))
        x += 152
    w.append(box(468, 120, 282, 52, ["Later look (up to 90 s)", "long trips: calm corridors first"], "bx"))
    w.append(f'<path class="ard" d="M535,86 L535,120" marker-end="url(#ah-{fid})"/>')
    w.append(f'<path class="ard" d="M690,120 L690,86" marker-end="url(#ah-{fid})"/>')
    w.append(text(682, 108, "Calmer route found", "ts", "end"))
    n = []
    y = 8
    lh = NARROW_LH
    for i, lines in enumerate(steps):
        n.append(box(40, y, 240, 62, [lines[0], f"{lines[1]} {lines[2]}"], "bxa" if i == 4 else "bx", lh=lh))
        if i < 4:
            n.append(arrow(fid + "-n", 160, y + 62, 160, y + 84))
        y += 84
    n.append(box(40, y + 6, 240, 62, ["Later look, up to 90 s", "calm corridors first"], "bx", lh=lh))
    n.append(f'<path class="ard" d="M160,{y - 22} L160,{y + 6}" marker-end="url(#ah-{fid}-n)"/>')
    return figure(
        fid, "How a route is planned",
        "Five steps from left to right. Map data from OpenStreetMap with RouteMaker's stress ratings is built "
        "into a road graph with each way's stress written in. Valhalla plans on it with the ride type's bike "
        "options. RouteMaker's calm search asks for other routes, up to five rounds, and keeps the calmest "
        "worth its distance. Where the search runs out of time, or the trip is long, a later look of up to "
        "90 seconds may find a calmer route, trying calm corridors first on long trips.",
        760, 184, "\n".join(w),
        "A plan answers at once; a later look can offer a calmer route afterwards.",
        narrow=(y + 76, "\n".join(n)),
    )


_RATED = [("2, give way", 0.08), ("2.5", 0.15), ("3", 0.30), ("3.5", 0.53), ("4", 0.76), ("4.5", 1.4), ("5", 2.0)]


def _rated_fig() -> str:
    fid = "junction-rated"
    w = []
    left, top, bar_w, scale = 150, 14, 34, 220
    for i, (lvl, mi) in enumerate(_RATED):
        y = top + i * 30
        w.append(text(left - 10, y + 16, f"Rated {lvl}", "t", "end"))
        w.append(f'<rect class="fillacc" x="{left}" y="{y + 3}" width="{mi * scale:.1f}" height="18" rx="2"/>')
        w.append(text(left + mi * scale + 8, y + 16, f"{mi:g} calm mi [{mi * 1609.344:,.0f} m]", "ts"))
    n = []
    for i, (lvl, mi) in enumerate(_RATED):
        y = 8 + i * 34
        n.append(text(10, y + 17, f"{lvl}", "t"))
        n.append(f'<rect class="fillacc" x="105" y="{y + 4}" width="{mi * 80:.1f}" height="18" rx="2"/>')
        n.append(text(112 + mi * 80, y + 18, f"{mi:g} mi", "ts"))
    return figure(
        fid, "What a rated junction movement costs",
        "Bars of the cost of a rated movement in calm miles by its rated level: 2 where you give way to traffic "
        "that does not stop, 0.08; 2.5, 0.15; 3, 0.30; 3.5, 0.53; 4, 0.76; 4.5, 1.4; 5, 2. Below 2.5 otherwise, nothing.",
        # Small text at 13, so it stays readable at the size a desktop page shows it.
        760, 230, "\n".join(w).replace('class="ts"', 'class="ts" style="font-size:13px"'),
        "A rated movement's cost by its level, before rush hour. Below 2.5 it costs nothing, but for the give-way case "
        "(our defaults, unmeasured, on the road scale" + c("rm_junctions") + ").",
        narrow=(8 + 7 * 34 + 6, "\n".join(n)),
    )


def _weather_fig() -> str:
    fid = "weather"
    w = [
        '<path class="ln" d="M20,120 C120,40 220,150 330,80 S520,40 600,110"/>',
    ]
    for x, y in ((20, 120), (150, 86), (262, 112), (380, 64), (500, 64), (600, 110)):
        w.append(f'<circle class="fillacc" cx="{x}" cy="{y}" r="6"/>')
    w.append(text(20, 156, "Points along the route, 5 mi [8 km] apart, at most 10", "ts"))
    w.append(box(650, 20, 150, 60, ["RouteMaker", "rounds to 0.01°", "(about 0.7 mi)"], "bxa"))
    w.append(arrow(fid, 600, 100, 648, 64))
    w.append(box(650, 118, 150, 44, ["Weather services", "NWS, Open-Meteo"], "bx"))
    w.append(arrow(fid, 725, 80, 725, 116))
    w.append(text(800, 186, "Only rounded points leave the server", "ts", "end"))
    n = [
        '<path class="ln" d="M20,60 C80,10 140,90 200,40 S280,20 300,60"/>',
    ]
    for x, y in ((20, 60), (110, 52), (200, 40), (300, 60)):
        n.append(f'<circle class="fillacc" cx="{x}" cy="{y}" r="6"/>')
    n.append(text(10, 100, "Points along the route", "ts"))
    n.append(box(40, 116, 240, 62, ["RouteMaker", "rounds to 0.01°"], "bxa", lh=NARROW_LH))
    n.append(arrow(fid + "-n", 160, 178, 160, 204))
    n.append(box(40, 206, 240, 62, ["Weather services", "NWS, Open-Meteo"], "bx", lh=NARROW_LH))
    return figure(
        fid, "How the weather along a route is checked",
        "A route with up to ten points along it. The app sends them to RouteMaker, which rounds each to 0.01 "
        "degree, about 0.7 mile, and only then asks the National Weather Service and Open-Meteo. The weather "
        "services never get the route or the rider's location.",
        820, 196, "\n".join(w),
        "Your browser talks only to RouteMaker; the weather services see rounded points, never your route.",
        narrow=(280, "\n".join(n)),
    )


_ICE = [("Slight (reduced possible)", 0.25), ("Possible", 0.5), ("Likely", 1.0), ("Expected", 2.0)]


def _ice_fig() -> str:
    fid = "ice"
    w = []
    for i, (lvl, k) in enumerate(_ICE):
        y = 14 + i * 32
        w.append(text(190, y + 16, lvl, "t", "end"))
        w.append(f'<rect class="fillacc" x="200" y="{y + 3}" width="{k * 120:.0f}" height="18" rx="2"/>')
        w.append(text(208 + k * 120, y + 16, f"× {k:g}", "ts"))
    # A level-5 report: an hour, halving each day, gone after a week.
    x0, y0, wd, ht = 520, 30, 260, 100
    w.append(f'<path class="axis" fill="none" d="M{x0},{y0} L{x0},{y0 + ht} L{x0 + wd},{y0 + ht}"/>')
    pts = " ".join(f"L{x0 + d * wd / 7:.0f},{y0 + ht - ht * 0.5 ** d:.0f}" for d in range(0, 8))
    w.append(f'<path class="ln" d="M{pts[1:]}"/>')
    w.append(text(x0, y0 + ht + 18, "day 0", "ts"))
    w.append(text(x0 + wd, y0 + ht + 18, "day 7: gone", "ts", "end"))
    w.append(text(x0, y0 - 12, "Report, level 5: 60 min, halving daily", "ts"))
    n = []
    for i, (lvl, k) in enumerate(_ICE):
        y = 8 + i * 52
        n.append(text(10, y + 16, lvl, "t"))
        n.append(f'<rect class="fillacc" x="10" y="{y + 24}" width="{k * 110:.0f}" height="18" rx="2"/>')
        n.append(text(18 + k * 110, y + 38, f"× {k:g}", "ts"))
    return figure(
        fid, "How much ice adds",
        "Bars of the weight on every ice price by level: slight, which is a reduced possible, 0.25; possible 0.5; "
        "likely 1; expected 2. Beside them, a line for a level 5 rider report: one hour at first, halving each "
        "day, and gone after seven days.",
        800, 160, "\n".join(w),
        "Ice prices by level, and how a rider's report fades (our defaults, unmeasured" + c("rm_ice") + ").",
        narrow=(8 + 4 * 52 + 8, "\n".join(n)),
    )


# ---- Section texts ------------------------------------------------------------------------

LEAD = """<p class="lead">RouteMaker gives every road, junction and closure a cost from its stress rating (Level of
Traffic Stress, LTS: 1 is calmest, 4 busiest), then picks the cheapest route for your ride type. This page lists the
costs; <a href="/about/stress.html">Stress ratings</a> explains the levels.</p>"""

GLANCE_OLD = "<li>Every stretch costs its length times its level's cost, in calm miles: a mile of quiet street counts as 1.</li>"
GLANCE_NEW = "<li>Every stretch costs its length times its level's cost.</li>"

ENGINE = lambda: f"""<h2 id="engine">The routing engine</h2>
<p>RouteMaker plans with Valhalla{c(1)}, an open source routing engine. It gives Valhalla its own road map, with
each stretch's stress level, and sets Valhalla's bike options for your ride type. Then RouteMaker's calm search
asks for other routes and keeps the calmest one worth its extra distance.</p>
{_engine_fig()}
{more("The routing engine", f'''
<ul>
<li><strong>The graphs.</strong> Valhalla's routing graphs are built from OpenStreetMap{c(12)} with each way's stress
level written in; a few ride types plan on their own graph, such as roads only for Mass Ride
(<a href="/about/architecture.html">Architecture</a>).</li>
<li><strong>Valhalla's options.</strong> Each ride type sets Valhalla's bicycle costing{c(1, 2, 3)}: the bike
(<code>bicycle_type</code>), its pace (<code>cycling_speed</code>), how far to avoid roads (<code>use_roads</code>,
the left half of the traffic slider), hills (<code>use_hills</code>) and rough surfaces
(<code>avoid_bad_surfaces</code>).</li>
<li><strong>Calm search.</strong> Past 80 on the traffic slider, RouteMaker asks Valhalla for alternatives, scores
each by its calm-mile cost, then excludes the busiest stretches and the worst crossings and asks again, up to 5 rounds
(our default){c("rm_routing")}. It runs on a trip in one piece up to 37 mi [60 km]; only Trailmaxxing at the top of
the slider is searched leg by leg past 19 mi [30 km]. An ordinary plan has about 40 seconds in all, a long calm ride
up to 90 (our defaults).</li>
<li><strong>Calmer route found.</strong> Where the search ran out of time, or did not run on a trip that long, the
route shows at once and a later look carries on at the lowest priority, for up to 90 seconds (our default). If it
finds a route calmer by the search's own ranking and no busier, the route sheet says <strong>Calmer route
found</strong> with a <strong>Use it</strong> button{c("rm_routing")}. Not on Fast, and not for a plan around roads
you marked closed. Nothing of the look is kept past two minutes from the plan, or about five where every point is a
typed or map-picked place.</li>
<li><strong>Corridors first.</strong> On a trip over 19 mi [30 km] the later look first tries a few calm corridors
through the trip's middle, such as long trails, one router call at a time, and stops asking while other riders'
plans are waiting. Plan lists up to two other corridors that work and are no busier, each named for its way through
the middle; Go takes the one route found{c("rm_routing")}.</li>
</ul>
''')}"""

ROUTE_TIME_OLD_START = '<h2 id="route-time">How a route\'s time is worked out</h2>'
ROUTE_TIME_OLD_END = "<p><strong>Grade.</strong>"
ROUTE_TIME = f"""<h2 id="route-time">How a route's time is worked out</h2>
<p>A route's time is the ride type's speed on flat, smooth road{c(2)} (11.2 mph [18 km/h] on Default), slowed for
climbs and rough surfaces, plus the waits at junctions{c(1)}. A whole ride usually averages slower. To use your own
speed, set <strong>Riding speed</strong> (Ride settings, under Advanced).</p>
<details class="more"><summary>More: How a route&#x27;s time is worked out</summary>
<div class="more-body">

<p><strong>Riding speed.</strong> From 6 to 30 mph [10 to 48 km/h]. Climbs still slow you and junction waits still
count, so the route's time, its arrival time and the ride's times to go all follow it, and Own bike + transit ranks
and times its trips at it. Mass Ride and the share bikes keep their own pace. It is kept on this device, and with your
account when you are signed in. It is never in a plan's link, so someone opening your link sees times at their own
speed; a saved route or a Featured routes post keeps the times it was planned with.</p>
"""

JUNCTION_WAIT_OLD_START = "<li><strong>Junctions.</strong> Each junction adds its wait:"
JUNCTION_WAIT_OLD_END = "<li><strong>Gates.</strong>"
WAIT_ROWS = [
    ["Road Bike, Run", "3×", "a road rider loses their pace at every stop", "our default"],
    ["Tandem", "2×", "both riders stop and start together", "our default"],
    ["Cargo Bike", "2×", "a heavy bike is slow back to speed", "our default"],
    ["Group Ride", "2×", "a red light splits the group, which waits to regroup", "our default"],
    ["Trailmaxxing, Gravel, Mountain Goat, Mountain Bike", "2×", "on a pleasure ride, time is better spent riding",
     "owner's choice; the 2 our default"],
    ["Fast", "1×", "a fast ride is about getting there soonest", "owner's choice"],
    ["Every other ride type", "1×", "the real seconds", "our default"],
]
JUNCTION_WAIT = f"""<li><strong>Junctions.</strong> Each junction adds its wait: 4 seconds at a District stop sign
ridden as a yield{c(14)}, 8 at other stops{c(13)} (at Default's 11.2 mph [18 km/h]; about a quarter second more or
less for each km/h faster or slower, so 10 on Road Bike), about 4 to 24 at a signal by place, road and ride time,
and 12 to 30 waiting for a gap in a busier road (<a href="#junctions">Junctions</a>). The time shown is the real
wait. When routes are compared, some ride types count it more:
{common.table("How much a junction wait counts when routes are compared", ["Ride type", "Counts", "Why", "Label"], WAIT_ROWS)}
Plan's <strong>Waiting at lights and stops</strong> slider, or an AI assistant, can raise a ride type's weight, up
to five times, never lower it{c(3)}.</li>
"""

SIDEWALKS = f"""<li><strong>Sidewalks.</strong> A ridden sidewalk longer than 330 ft [100 m] is timed at 6 mph
[9.7 km/h] (owner's choice); a shorter one is a connector, such as a cut-through between cul-de-sacs, and keeps the
ride's pace. On Fast and Group Ride, and on any ride planned faster than 15 mph [24 km/h], such a sidewalk counts as
Avoid when routes are ranked: a price, never a closure, so a route with no other way still takes it{c(3)}. The
100 m and the 15 mph are our defaults, unmeasured.</li>
<li><strong>Walking.</strong>"""

COSTS_BOX_OLD = """<details class="more"><summary>More: What each level costs</summary>
<div class="more-body">


<p>The traffic slider sets how much more."""
COSTS_BOX_NEW = f"""<details class="more"><summary>More: What each level costs</summary>
<div class="more-body">

<ul>
<li><strong>Within a level.</strong> A level's per-mile cost is a range: faster and wider roads of the same level cost
more, up to the top of the range{c(3)}. A half step (LTS 2.5, 3.5) costs halfway between its two levels.</li>
<li><strong>LTS 1 and 2</strong> cost 1 calm mile a mile, with a tiny tiebreak toward the calmer one on every ride
type; Trailmaxxing and Novice and Nervous lean further toward LTS 1.</li>
<li><strong>Avoid.</strong> Each entry onto an Avoid road costs about 2.5 calm miles [4 km] on top of its miles.</li>
<li><strong>The slider's two halves.</strong> From 0 to 80 the slider sets Valhalla's <code>use_roads</code>{c(1)},
from 1 at 0 down to 0.10 at 70 and 0 at 80. Past 80, RouteMaker's calm search accepts real extra distance for each
mile of LTS 3 it avoids: 0.6 mi at 85, 1.8 at 90, 4.4 at 95 and 10 at 100 (our defaults, unmeasured).</li>
<li><strong>Ranking at the calm end.</strong> At 100, and always on Trailmaxxing and Novice and Nervous, routes are
ranked by the least LTS 4 and Avoid first, then the least LTS 3, then distance.</li>
</ul>
<p>The traffic slider sets how much more."""

TURNS_OLD_START = "<li><strong>Turns</strong>: each change of street counts when choosing a route"
TURNS_OLD_END = "<li><strong>Stops and signals</strong>"
TURN_ROWS = [
    ["Plain turn (a change of street)", "15 s; 30 s on Group Ride, Mass Ride, Road Bike, Tandem or with Fewer turns",
     "11.5 mph [18.5 km/h]"],
    ["Slight bend", "none", "20 mph [32 km/h]"],
    ["Sharp turn", "counts as 2 turns", "8 mph [13 km/h]"],
    ["U-turn", "counts as 3 turns", "5.7 mph [9.2 km/h]"],
    ["Within 330 ft [100 m] of the turn before", "1 turn more", "-"],
]
TURNS = f"""<li><strong>Turns</strong>: each change of street counts when choosing a route, never in the time shown.
{common.table("What a turn counts when routes are compared", ["Turn", "Counts", "Corner speed"], TURN_ROWS)}
<p>The counts and corner speeds are our defaults, unmeasured; which ride types count 30 seconds, and that sharp turns
count apart from waits, are the owner's choice. <strong>Fewer turns</strong> is a switch in the Ride settings, hidden
on the four ride types that already count 30. Arriving faster than a turn's corner speed, you brake and speed up
again: a sharp turn costs about 3 seconds at 20 mph [32 km/h] and almost nothing at 11 mph [18 km/h]. Those seconds,
and the extra count for a sharp turn or U-turn, are multiplied by a sharp-turn weight: 3 on Road Bike, 2 on Tandem
and Cargo Bike, 1 elsewhere (our defaults){c(3)}. Plan's <strong>Sharp turns</strong> slider sets it from 0 to 5;
at 0 a sharp turn counts as a plain turn and braking costs nothing. A turn where you already stop or wait loses no
extra time, and a switchback on a climb counts as one plain turn. On the 38 test trips of RouteMaker's route
scorecard{c("rm_scorecard")}, counting 30 seconds cut turns by 4% at the Default setting with no more LTS 4, and by
7% at 25 on the slider for 1.7 mi more LTS 4 in all (measured). The turns shown on the route are a plain count.</p></li>
"""

JUNCTIONS_OLD_START = '<h2 id="junctions">Junctions</h2>'
JUNCTIONS_OLD_END = '<figure id="fig-junction" class="has-narrow">'
JUNCTIONS_PLAIN = f"""<h2 id="junctions">Junctions</h2>
<p>Crossing or turning onto a busy road is often the most stressful part of a ride, so each junction adds a cost in
calm miles. Every junction has been rated move by move: across, left, straight on. A busy crossing with no signal can
cost as much as 2 extra miles of quiet street. Quiet streets meeting cost nothing.</p>
"""
# The rated paragraph moves into the box; its "From the next map update" stays for mapnow.
RATED_OLD_START = "<p><strong>Rated junctions</strong> (from version 0.29.0)."
RATED_OLD_END = "own junction reading.</p>\n"

JUNCTION_CAPTION_OLD_START = "<figcaption>Base costs, then multiplied by the crossed road's speed"
JUNCTION_CAPTION_OLD_END = "</figcaption>\n</figure>\n<details class=\"more\"><summary>More: Junctions</summary>"
JUNCTION_CAPTION = """<figcaption>Base costs of a junction no rater has rated, before the multipliers below.</figcaption>
</figure>
<details class="more"><summary>More: Junctions</summary>"""

JUNCTION_BOX_OLD = """<details class="more"><summary>More: Junctions</summary>
<div class="more-body">


<p>Junctions costing at least 800 ft"""


def _junction_box(rated: str) -> str:
    rated = rated.replace("<p><strong>Rated junctions</strong> (from version 0.29.0). Every junction a bike rides"
                          " through has also\nbeen rated by our raters from the evidence,",
                          "<p>Every junction a bike rides through has been rated by RouteMaker's raters (AI agents"
                          " working to RouteMaker's written rules, see <a href=\"/about/stress.html\">Stress"
                          " ratings</a>) from the evidence,")
    assert rated.startswith("<p>Every junction"), rated[:80]
    rated = rated.replace("own junction reading.</p>", "own junction reading" + c("rm_junctions") + ".</p>")
    return f"""<details class="more"><summary>More: Junctions</summary>
<div class="more-body">

<h3>Rated junctions</h3>
{rated}{_rated_fig()}
<h3>Base costs and multipliers</h3>
<p>A junction no rater has rated, and a right turn, use the base costs in the diagram above, multiplied by the
crossed road's speed, lanes and traffic, and by the time of day{c(5, 6, 7, 8, 9, 10)}:</p>
<ul>
<li><strong>Rush hour</strong> 1.25 times, or 2 times where you give way to an LTS 4 or Avoid road that no signal
stops; then crossing, joining or turning left across it costs at least 1.86 calm mi [3.0 km], ten minutes of riding.
An LTS 3.5 road gets halfway to both.</li>
<li><strong>Weekends</strong> 0.85 times; <strong>night</strong> 0.5 times in towns.</li>
<li><strong>A median refuge</strong> cuts a crossing to 0.75 times, but not on Cargo Bike or Tandem where no signal
holds the road: a long bike does not fit the island. A marked trail crossing costs half.</li>
<li><strong>No junction</strong> costs more than 2 calm miles [3.2 km].</li>
</ul>
<p>The base costs and multipliers are derived from the crossing tables of Oregon DOT and the Mineta report{c(5, 6)}
and the route-choice studies{c(7, 8, 9, 10)} (our defaults, from the literature).</p>
<h3>Warnings and red junctions</h3>
<p>Junctions costing at least 800 ft"""


RED_OLD = """is worth up to that much riding. Riders have told us that bad junctions were priced too low: before, a red junction
counted 10 minutes from Prefers quiet up. The 25 minutes is our pick within the owner's range of 20 to 30; the
straight line between the two ends is our default, not measured.</p>"""
RED_NEW = """is worth up to that much riding. The 25 minutes is our pick within the owner's range of 20 to 30; the
straight line between the two ends is our default, not measured.</p>
<h3>Half steps</h3>"""

READ_OLD = """<p>Every road at a junction (the roads you cross, join or turn off, and your own road, which decides"""
READ_NEW = """<h3>Reading a road by its traffic</h3>
<p>Every road at a junction (the roads you cross, join or turn off, and your own road, which decides"""
READ_ROWS = [
    ["2 or more each way (3 or more one-way)", "over 20 mph [32 km/h]", "any", "LTS 3"],
    ["2 or more each way (3 or more one-way)", "30 mph [48 km/h] or more", "over 8,000 a day, or 35 mph [56 km/h] or more", "LTS 4"],
    ["1 each way, or a one-way of 1 or 2", "20 mph [32 km/h] or less", "1,500 a day or fewer / more", "LTS 1 / 2"],
    ["1 each way, or a one-way of 1 or 2", "25 mph [40 km/h]", "-", "LTS 2 (2.5 from 5,000 a day)"],
    ["1 each way, or a one-way of 1 or 2", "30 mph [48 km/h]", "-", "LTS 3 (3.5 from 12,000, LTS 4 from 20,000 a day, two-way in a town)"],
    ["1 each way, or a one-way of 1 or 2", "35 mph [56 km/h] or more", "-", "LTS 4"],
]
READ_TABLE_OLD = """<p>A narrower road with no posted speed, a road with no speed mapped, a road closed to cars at your ride's"""
READ_TABLE_NEW = (
    "<p>In short (Furth's tables" + c(11) + "; a traffic count of 1,500 a day or fewer makes a 1-lane road a level "
    "calmer, 8,000 or more a level busier):</p>\n"
    + common.table("A junction's roads, read by lanes, speed and traffic", ["Through lanes", "Speed", "Traffic", "Read as"],
                   READ_ROWS)
    + "\n" + READ_TABLE_OLD
)
NO_LONGER_OLD = "And an agency's or the owner's low rating of a road for riding along it no longer makes its junctions cheaper."
NO_LONGER_NEW = "An agency's or the owner's low rating of a road for riding along it does not make its junctions cheaper."
SIGNALS_OLD = "<p>The control at a junction (a signal, a stop sign or none) comes from OpenStreetMap"
SIGNALS_NEW = "<h3>Signals and flashing lights</h3>\n" + SIGNALS_OLD

JT_OLD = """<p>The routing engine times a junction at about a second, whatever controls it, so a route through a
grid of stop signs used to be timed as quick as a trail of the same length. From version 0.10.0, route
times and the choice between routes also count the time a rider loses at each junction on the
route:</p>"""
JT_NEW = f"""<p>The routing engine times a junction at about a second, whatever controls it. So route times and the
choice between routes also count the time a rider loses at each junction on the route. Signal waits were measured on
the project owner's own rides, summarized in RouteMaker's junction notes{c("rm_junctions")}; the 8 seconds of a full
stop follows the energy cost of stopping{c(13)} at Default's pace (derived):</p>"""
MEASURED_OLD = "the wait at a red instead, also measured on the owner's rides:"
MEASURED_NEW = "the wait at a red instead, also measured on the owner's rides" + c("rm_junctions") + ":"
UTURN_OLD = """<p>A route no longer U-turns round the end of a median. Where a road with
a median is mapped as two one-way carriageways of the same name meeting at the median's nose, the router once took
the U-turn from one onto the other as an ordinary turn, across the oncoming lanes; each such U-turn is now closed
to it, except where it is the only way on, or where a carriageway is open to bikes both ways.</p>"""
UTURN_NEW = """<p>A route does not U-turn around the end of a median. Where a road with a median is mapped as two one-way
roadways of the same name meeting at the median's nose, the U-turn from one onto the other, across the oncoming
lanes, is closed to the router, except where it is the only way on, or where a roadway is open to bikes both
ways.</p>"""
SIDEPATH_OLD = """traffic does, and riding straight on back into the road is no give-way (the owner, 2026-12-12: a cycle track runs
"with the same light cycle" as its road). Crossing that road, a park trail, and a path whose road RouteMaker cannot
read still give way. The seconds are the ones above; only which one applies changed.</p>"""
SIDEPATH_NEW = """traffic does, since a cycle track runs on the same light cycle as its road, and riding straight on back into the
road is no give-way (owner's choice). Crossing that road, a park trail, and a path whose road RouteMaker cannot read
still give way, at the seconds above.</p>"""

HILLS_OLD_START = """<p>Hills count in the same calm miles as traffic."""
HILLS_OLD_END = """<figure id="fig-hills" class="has-narrow">"""
HILLS_PLAIN = """<p>The Hills slider is the steepest grade you can climb for a few minutes without gasping (1% to 15%). Every
climb costs its time. A climb steeper than your grade also costs a penalty, used only to choose the route. Avoiding
hills never makes a route busier. Not sure? Leave the slider where your ride type puts it.</p>
"""

# The rest of the old plain paragraph, kept as a subsection of the box.
STEEP_PITCHES = """<h3 id="steep-pitches">Very steep pitches</h3>
<p><strong>Asked to go around.</strong> Where the Hills slider is at about 5% or lower (where Cargo Bike, Tandem, Group Ride,
Novice and Nervous and Bikeshare's classic bike start; not on a Mass Ride), a route that still climbs a very steep
pitch, past 8% for 330 ft [100 m] or more, is asked around up to three times. The way around is taken where it climbs
less of such pitch, is worth its length at your hill cost, and is no busier. A pitch at the very start or end of a
trip is asked around too, to within 160 ft [50 m] of the point: a place on a hill can often be reached from its other
side. The 5%, the three tries and the 160 ft are our defaults, not measured.</p>
<p><strong>Steep descents.</strong> On Cargo Bike, Tandem, E-bike and Novice and Nervous, a very steep descent of 10%
or more is asked around the same way, at any Hills setting: those bikes brake hard on one. Where a very steep climb
comes within about 0.9 mi [1.5 km] after a descent that dropped at least half its height, the descent and the low
street between are kept out too, so the way around stays high.</p>
<p><strong>Near the start or end.</strong> Where the pitch is within 1,000 ft [300 m] of the start or the end, a way
around that starts or ends up to 1,000 ft [300 m] away is taken, its walk counted at walking pace, and you walk the
rest. Where a pitch that close has no way around, the route is asked for once more to anywhere within 1,000 ft [300 m]
of that point, and taken where it is better with its walk counted and the walk does not itself climb at more than 5%.
Where a way around loses only because it crosses a very high stress junction your route does not, it is asked for
once more without that junction too. A very steep stretch still on the route is said with the route's notes. The 10%,
0.9 mi, half and 1,000 ft are our defaults, not measured.</p>
<p><strong>Pushing a cargo bike.</strong> On Cargo Bike without a motor, a very steep climb the rider cannot hold at
5 mph [8 km/h] for as long as it lasts, at the bike's loaded weight and your Hills setting, counts as pushed when a
way around it is weighed: its time on foot beside the bike, and four seconds more for each second pushed, the price
pushing has everywhere else. So 850 ft [258 m] at 11% with passengers counts about 21 minutes, and a level way around
wins unless it is far longer or crosses a very high stress junction. A way around may then be busier, by as much LTS 3
as the pushing it saves is worth in flat riding. The pitch counts in part from where it is just past the rider and in
full where it takes half again what the rider can hold; that half, and counting it on Cargo Bike only, are our
defaults, not measured.</p>
"""
HILLS_BOX_OLD = """<details class="more"><summary>More: Hills</summary>
<div class="more-body">
"""

STEEP_OLD_START = """<h3 id="steep">Steep grades</h3>"""
STEEP_OLD_END = """<h3>Hills and traffic together</h3>"""
STEEP_NEW = f"""<h3 id="steep">Steep grades</h3>
<p>On Mass Ride and Novice and Nervous, a stretch of the route steeper than 5%, uphill or downhill, is a steep grade,
and one steeper than 8% a very steep grade{c(17)}. The grade is read in the direction you ride, the way the elevation
chart reads it (across about 400 ft [120 m]); a stretch shorter than 330 ft [100 m], about a city block, is left out,
so a driveway ramp or a noisy elevation sample is not marked. A very steep pitch shorter than that stays part of its
steep stretch, whose label then says at most 8%. The map marks each one (<a href="/about/using.html#layers">Layers</a>),
and the route's announcement says how many there are and names the steepest.</p>
<p><strong>Climbs and descents on those two.</strong> Each steep grade costs route choice about 5 minutes for every
1,000 ft [300 m] of it (1 second a meter), and a very steep one about 20 minutes (4 seconds a meter), on top of the
Hills setting's own price, at any Hills setting and in the calm search. Like the hill penalty, it never shows in a
time.</p>
<p><strong>Other ride types.</strong> Cargo Bike and Tandem get the same marks, uphill and downhill, and E-bike on
descents only, but none of the three adds this price: their climbs and descents are already priced through weight,
assist and braking grade. On those three a very steep descent also counts when two routes are weighed for their
distance: nothing at 8%, rising to about 0.46 seconds of flat riding per foot [1.5 s per meter] at 11% and beyond, so
700 ft [210 m] at 12% counts like about 1.3 mi [2.1 km] more on an E-bike, and two short pitches at 8% count for
almost nothing. A price, never a rule: a route with such a descent is still chosen where the way around is too far.
Which ride types, which way, and the 0.46 seconds are our defaults, not measured.</p>
"""

RIDE_TYPES_OLD_START = '<h2 id="ride-types">How a ride type changes the costs</h2>'
RIDE_TYPES_OLD_END = '<h2 id="example">A worked example</h2>'
RT_ROWS = [
    ["Default", "70", "2.9 to 5.8", "13 to 16", "1×", "15 s", "1"],
    ["Fast", "10", "1.2 to 1.4", "2.1 to 2.3", "1×", "15 s", "1"],
    ["Group Ride", "40", "1.9 to 2.9", "5.4 to 6.3", "2×", "30 s", "1"],
    ["Road Bike", "-", "1.9 to 2.9", "5.4 to 6.3", "3×", "30 s", "3"],
    ["Tandem", "-", "3.2 to 6.8", "15.6 to 19.4", "2×", "30 s", "2"],
    ["Cargo Bike (cargo)", "-", "2.9 to 5.8", "13 to 16", "2×", "15 s", "2"],
    ["Mass Ride", "-", "1", "1", "1×", "30 s", "1"],
    ["Trailmaxxing", "100", "6", "11", "2×", "15 s", "1"],
]
RIDE_TYPES = f"""<h2 id="ride-types">How a ride type changes the costs</h2>
<p>A ride type changes these costs, never the ratings{c(3)}: where the traffic slider starts, what each level costs,
your pace, and how hills, waits and turns count. Fast prices a mile of LTS 4 at about 2 calm miles, Default at 13 to
16. Novice and Nervous reads every road one level busier.</p>
{more("How a ride type changes the costs", f'''
{common.table("Some ride types side by side, at their own slider start (calm miles per mile)", ["Ride type", "Slider starts", "LTS 3", "LTS 4", "Waits count", "Turn", "Sharp-turn weight"], RT_ROWS)}
<p>"-" where the page on <a href="/about/ride-types.html">Ride types</a> gives the start. The per-mile costs are at
each ride type's starting slider; Trailmaxxing's are with no target distance. All are our defaults, unmeasured, set
in RouteMaker's ride type settings{c(3)}. <a href="/about/ride-types.html">Ride types</a> has every ride type, and some
work quite differently: <a href="/about/mass-ride.html">Mass Ride</a> and
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</p>
''')}
"""

EXAMPLE_CAPTION_OLD = """with the stress map underneath in the colors it had then (before version 0.16.0, LTS 4 was drawn orange
on red, the look LTS 3.5 has now)."""
EXAMPLE_CAPTION_NEW = """with the stress map underneath in the colors it had then (LTS 4 drawn orange on red, the look LTS 3.5 has
now)."""
EXAMPLE_PLAIN_OLD = """4.7 mi [7.5 km] instead.</p>"""
EXAMPLE_PLAIN_NEW = """4.7 mi [7.5 km] instead (planned on 19 October 2026).</p>"""
EXAMPLE_COST_OLD = """1,000 seconds of riding, under Default's costs and Trailmaxxing's alike."""
EXAMPLE_COST_NEW = """1,000 seconds of riding, about 3 calm miles [5 km] at Default's 11.2 mph [18 km/h], under Default's costs
and Trailmaxxing's alike."""
EXAMPLE_NOW_OLD = """kept that 3, so the same request may now
go the shorter way.</li>"""
EXAMPLE_NOW_NEW = """kept that 3, so the same request may now
go the shorter way: the example shows how the costs work, not today's route.</li>"""

CLOSURES_OLD_START = '<h2 id="closures">Closures</h2>'
CLOSURES_OLD_END = '<figure id="fig-closures" class="has-narrow">'
CLOSURES_PLAIN = """<h2 id="closures">Closures</h2>
<p>RouteMaker routes around closures in force from state work-zone feeds, county and police alerts, park and trail
pages, and closures checked by a reviewer. DC's street-work permits only say a street <em>may</em> be occupied, so
they never move a route. Coverage differs by area.</p>
"""
CLOSURES_BOX_OLD = """<details class="more"><summary>More: Closures</summary>
<div class="more-body">


<ul>"""
COVER_ROWS = [
    ["DC to Baltimore, Virginia, western Maryland",
     "Maryland's and Virginia's work-zone feeds" + c(24) + " (Virginia's where an access key is set up); Maryland's "
     "Road Closure Reporter" + c(29) + "; Montgomery County's copy, every 15 minutes; AlertDC, every minute; DDOT planned "
     "work" + c(28) + ", every 6 hours",
     "about 25 agency and park pages, and the alerts of about 40 National Park Service units, every hour" + c("rm_closure_agent")],
    ["Pennsylvania and West Virginia", "none", "the agency and park pages for the area, every hour"],
    ["Southwest Florida", "none",
     "FDOT District One's RoadWatch for Sarasota, Manatee, Charlotte, Lee and Collier counties" + c("fdot_roadwatch")
     + ", the South Florida Water Management District, Charlotte County and Sanibel, and the alerts of 3 National "
     "Park Service units, every hour" + c("rm_closure_agent")],
    ["Everywhere", "closures a RouteMaker reviewer entered or confirmed", "-"],
]


def _closures_box() -> str:
    return f"""<details class="more"><summary>More: Closures</summary>
<div class="more-body">

<h3>Where closures come from</h3>
<p>Only Maryland and Virginia publish work-zone feeds in the national Work Zone Data Exchange format{c(24)}: dated,
mapped closures in force, with whether bikes can pass. The District publishes no such feed. It has police traffic
advisories and AlertDC emergency closures{c(25)}, which name streets in words and are matched to the map; DDOT's
traffic advisories for its big projects{c(26)}, which a RouteMaker reviewer reads and maps by hand; DDOT's TOPS
permits{c(27)}, which say a street may be occupied some time in the coming month, not that it is closed now; and
National Park Service alerts. So a District closure is usually known from an advisory or a reviewer, and planned
roadwork there can be missing until someone reports it.</p>
{common.table("Closure sources by area", ["Area", "Feeds", "Pages read by the closure agent"], COVER_ROWS)}
<p>Where an area has only the agent's pages, as Southwest Florida does, a route says: "Closures here come only from
agency and park websites, checked hourly." An area with no source at
all says closures are not checked there.</p>
<h3>Each source</h3>
<ul>"""


AGENT_OLD_START = "<li><strong>Other park agencies' trail alerts</strong>:"
AGENT_OLD_END = "<li><strong>Reviewed closures</strong>"
AGENT_NEW = f"""<li><strong>The closure agent</strong>{c("rm_closure_agent")}: many agencies post closures only as
words on a web page: NOVA Parks (the W&amp;OD Trail), the C&amp;O Canal National Historical Park (by towpath
milepost), Anne Arundel County Recreation and Parks (the B&amp;A Trail), Montgomery Parks (Rock Creek, Sligo Creek,
Northwest Branch, Paint Branch, Cabin John and Little Falls), Prince George's parks, more county road pages, the
Great Allegheny Passage (by trail mile), FDOT District One's RoadWatch, and the areas in the table above. Arlington
has no page the agent reads yet. Every hour, day and night, a scheduled agent reads each page and:
<ul>
<li>closes each stretch it can place on the map, and each closed trail bridge, boardwalk, underpass, ford or tunnel
named at one place where the map shows just one there;</li>
<li>gives a closure with no last day the day, extends it each day while the alert stays up (closed "at least
through" that day), and ends it once the alert is gone;</li>
<li>names the agency and links its alert on the route;</li>
<li>sends what it cannot place, such as a whole park or work that may leave the trail open, to a reviewer, and reads
that page again each hour, so a fix to the map shows within the hour; a closure already drawn stays while the map is
unclear;</li>
<li>reads MPD's traffic advisories hourly too: a street open to local traffic, or only posted no parking, is not
closed; a road closed to motor vehicles is, unless the page lets bikes through.</li>
</ul></li>
"""

FED_OLD = """(Federal Register 2026-17902, September 2026; not final as of December 13,
2026). It does not change the rule above, but parks may designate more routes soon; we add each one from the park's
own page.</p>"""
FED_NEW = """(Federal Register 2026-17902, September 2026; not final as of December 13,
2026). It does not change the rule above; each route a park designates is added from the park's own page.</p>"""
NPS_OLD = """36 CFR 4.30 allows bikes in a national park only on its roads and parking areas open to cars, and on routes the park
designates for bikes."""
NPS_NEW = f"""36 CFR 4.30{c("cfr_4_30")} allows bikes in a national park only on its roads and parking areas open to cars, and on routes
the park designates for bikes."""
NPS_H_OLD = '<p id="nps-bikes">'
NPS_H_NEW = '<h4>National parks</h4>\n<p id="nps-bikes">'
NIH_OLD = """so a side path along a campus edge is not cut into pieces, as the Rockville
Pike side path at NIH, by the Medical Center Metro, was before (the owner's ask, 2026-11-20). A sidewalk leading into the
campus stays closed.</p>"""
NIH_NEW = """so a side path along a campus edge, such as the Rockville Pike side path at NIH by the Medical
Center Metro, is not cut into pieces (owner's choice). A sidewalk leading into the campus stays closed.</p>"""
CLOSED_OLD = """<h3>Closed</h3>
<p>Where bike access is unclear, RouteMaker takes the way as closed."""
CLOSED_NEW = """<h3>Closed</h3>
<h4>Bases, secured sites, industry and gated land</h4>
<p>Where bike access is unclear, RouteMaker takes the way as closed: these closures are RouteMaker's rule (owner's
choice), not a posted ban, except where a land manager's rule is named."""
SHADE_OLD = "<p>The map shades these sites gray"
SHADE_NEW = "<h4>On the map, and points inside</h4>\n<p>The map shades these sites gray"
COSTS_PLAIN_OLD = """<p>A route is chosen by adding up the cost of every stretch it rides, in <strong>calm miles</strong>. A
mile of quiet street counts as 1. A busier stretch costs more, as if it were longer. On the Default ride
type a mile of LTS 3 costs about 2.9 to 5.8 calm miles and a mile of LTS 4 about 13 to 16; faster and
wider roads of the same level cost more.</p>"""
COSTS_PLAIN_NEW = """<p>A route's cost is counted in <strong>calm miles</strong>: a mile of quiet street counts as 1, and a busier
mile counts as if it were longer. On Default a mile of LTS 3 counts about 3 to 6 calm miles, and a mile of LTS 4
about 13 to 16.</p>"""
SENS_PLAIN_OLD = """<p>Some places can be reached by bike but should not be ridden across. RouteMaker sorts them four ways:
<strong>closed</strong> where bikes are barred from all of it or access is unclear; <strong>walk in</strong> where the
rule is to walk your bike; <strong>into, not through</strong> where riding across would be disrespectful
or riders should go no further than an entrance; and <strong>ridden through</strong> where the land manager allows riding,
or posts no rule against it and riding there is common.</p>"""
SENS_PLAIN_NEW = """<p>Some places can be reached by bike but should not be ridden across. RouteMaker sorts them four ways:
<strong>closed</strong> (bikes barred, or access unclear), <strong>walk in</strong> (walk your bike),
<strong>into, not through</strong> (riding across would be disrespectful), and <strong>ridden through</strong> (riding
allowed, or common with no rule against it).</p>"""
TIMED_OLD = "<p>Some roads are open to bikes only at certain times"
TIMED_NEW = "<h4>Roads open at set times, and private ends</h4>\n<p>Some roads are open to bikes only at certain times"
GROUNDS_OLD = """name no ban on the grounds' other walks <span class="cite">(<a href="#ref-33" aria-label="Source 33">33</a>)</span>, so
opening them is the owner's call."""
GROUNDS_NEW = """name no ban on the grounds' other walks <span class="cite">(<a href="#ref-33" aria-label="Source 33">33</a>)</span>, so
opening them is the owner's choice."""

RIDING_OLD_START = '<h2 id="riding">While you ride</h2>\n<figure id="fig-uturn"'
RIDING_PLAIN = """<h2 id="riding">While you ride</h2>
<p>During a ride, RouteMaker says each turn ahead of time, notices when you leave the route, and plans on from where
you are, the way you're heading.</p>
<figure id="fig-uturn\""""
WEATHER_OLD_START = '<li id="weather"><strong>Weather.</strong>'
WEATHER_OLD_END = '<li><strong>End of a ride.</strong>'
END_OLD = """the ride back up, keeping the figures recorded so far. Nothing about the ride is saved or sent.</li>"""
END_NEW = """the ride back up, keeping the figures recorded so far. Nothing about the ride is saved or sent, unless you
send the roads you marked closed for review.</li>"""
RIDING_END_OLD = """climbing.</li>
</ul>


</div></details>
<h2 id="sources">Sources</h2>"""


def _weather_ice() -> str:
    return f"""climbing.</li>
</ul>


</div></details>
<h2 id="weather">Weather</h2>
<p>Before and during a ride, RouteMaker checks the weather along the route: alerts, rain, storms and strong wind as
you reach each part, and high tides by the water. Your browser asks only RouteMaker, which rounds the points before it
asks the weather services, so they never learn where you are.</p>
{_weather_fig()}
{more("Weather", f'''
<h3>What is sent, and when</h3>
<p>With a route on screen (checked again every 10 minutes), and as a ride starts and every 5 minutes during it, the
app sends points along the line still to ride, at least 5 mi [8 km] apart and at most 10, each with when you will
reach it at the route's pace if you go now (before Start, a plan's own start time up to 40 hours ahead). Roam sends
where you are, for now and every 15 minutes up to an hour. The server rounds each point to 0.01 degree, about 0.7 mi
[1.1 km], before it asks the National Weather Service for the alerts in force there{c(35)} and Open-Meteo for the
15-minute rain, thunderstorm and wind forecast{c(36)}. It keeps the answers 2 minutes in memory, logs no point and
writes nothing.</p>
<h3>What is shown</h3>
<ul>
<li><strong>Alerts:</strong> every alert the NWS rates Extreme or Severe, and the heat, wind, fog and smoke, winter,
ice and cold, flood, air-quality and blowing-dust advisories and Special Weather Statements, while they overlap your
time there; never marine, beach, frost or freeze alerts.</li>
<li><strong>Rain:</strong> the first point where at least 0.01 in [0.25 mm] is forecast in the 15 minutes you reach
it, up to 4 hours ahead; 0.1 in [2.5 mm] or more in 15 minutes is heavy.</li>
<li><strong>Storm:</strong> the first point with a thunderstorm forecast as you reach it. <strong>Gale:</strong> the
first with wind of 31 mph [50 km/h] or gusts of 46 mph [74 km/h].</li>
</ul>
<h3>The Ride weather sheet</h3>
<p>It asks for each route shown, and again every 10 minutes while it shows, for up to 10 points along it rounded the
same way, and gets their hours from the day before to two days ahead: Open-Meteo's temperature, dew point, wind and
gusts, rain and its chance, snow depth, weather code and visibility, and, for at most 6 of them, the NWS's forecast
Wet Bulb Globe Temperature and chance of thunder (its 2.5 km gridded forecast). Where the NWS does not answer, the
heat line says it is not available rather than guessing. Open-Meteo's hours also carry each hour's drying (reference
evapotranspiration, how fast open ground dries): rain in the 24 hours before you leave, less each hour's drying, is
the water left. With 0.1 in [2.5 mm] or more left, the sheet says standing water is likely (spray, fenders, soft dirt
trails); with 0.1 in [2.5 mm] or more fallen but dried off, that dirt trails may still be soft, since paved roads dry
first. Both amounts are our defaults, not measured.</p>
<h3>Tides</h3>
<p>The page also sends the line every 0.25 mi [400 m] (at most 300 points), rounded to about 36 ft [11 m]. The server
finds the nearest NOAA tide station within about 1 mi [1.5 km] and asks NOAA's tide predictions for that station's
highs and lows by its id only{c("noaa_coops")}, so NOAA never learns the route; it keeps them 6 hours in memory. A
high tide within 90 minutes of when you pass the station is the last issue, such as "High tide 3:40 PM, near mile 4.2
(6.8 km)". The line is kept 2 minutes in memory; nothing is logged or written.</p>
''')}
<h2 id="ice">Ice and snow</h2>
<p>When ice or snow is likely, or riders reported it on the route, RouteMaker plans for ice: steep descents, bridges
and reported spots cost more, and a snowy trail may lose to a plowed street. Nothing is closed. The ice card lets you
keep the full adjustment, halve it, or turn it off.</p>
{_ice_fig()}
{more("Ice and snow", f'''
<h3>Levels</h3>
<p>A plan is for ice when the ride's weather says ice or snow is possible, likely or expected, or riders reported
snow or ice on the route today or yesterday{c("rm_ice")}. Then steep descents (past 5%) and bridges of 100 ft [30 m]
or more cost more, a descent more the steeper it is, up to four times as much at 11% and beyond.</p>
{common.table("Ice levels", ["Level", "When", "Weight on every ice price"], [
    ["Possible", "near freezing after rain, melt or frost", "× 0.5"],
    ["Likely", "32 °F [0 °C] or colder after them, or snow on the ground", "× 1"],
    ["Expected", "freezing rain, or an NWS ice or winter storm alert", "× 2"],
    ["Slight", "possible, with the ice card at Reduced", "× 0.25"],
])}
<p>The ice card's <strong>Full</strong> keeps the level, <strong>Reduced</strong> plans one level down, which halves
every price, and <strong>Off</strong> plans as on a dry day. Every figure in this section is our default, not
measured.</p>
<h3>Riders' reports</h3>
<p>A report on the route costs from 30 seconds (level 1) to an hour (level 5), halving each day, and leaves the map
after a week. One report alone adds at most 2 minutes until a second within about 160 ft [50 m] and a day agrees; two
from the app of one spot in a day, while it stays open, count as one. A spot reported on earlier days in the last two
winters costs 30 seconds more for each day it was reported, up to four days, halved or doubled as descents are.</p>
<h3>Snow on trails and unpaved ways</h3>
<p>From likely up, snow on the ground counts on trails and unpaved ways, which streets do not pay, since plows and
tires clear them; never on Mountain Bike, since fat bikes ride snow. Every step that chooses between routes weighs
the same ice cost.</p>
<ul>
<li>Snow on a trail or side path is weighed against a busier route only as far as the calmer route's stress saving is
worth extra distance; snow on an unpaved way always counts in full.</li>
<li>Where a route rides more than about 1.2 mi [2 km] of unpaved way under snow, the route that leans to pavement is
asked for once and weighed the same way; it may be a little busier where the dirt's snow pays for that.</li>
<li>A way around an unpaved stretch under snow may be busier by no more than that stretch's snow price, and a route
that adds one is taken only where the busy road and junctions it removes, with any distance saved, are worth at
least that price.</li>
<li>Novice and Nervous reads every street one level busier, but a trail's snow is set aside only against a street
busier by its real rating: against an LTS 2 street the snow counts in full.</li>
<li>At the calm end of the traffic slider, the ice and snow a longer route adds must be matched by the busy road it
takes off, foot for foot.</li>
</ul>
<h3>Narrow tires: Road Bike, Fast and Group Ride</h3>
<p>Every snow price is doubled, and a trail or side path under snow counts as busy as an LTS 3 street when a way
around it is weighed, so a plowed LTS 3 street beside a snowed trail is not turned down as the busier route; LTS 4,
Avoid and worse junctions still count in full. Where a route rides more than about 1.2 mi [2 km] of trail under
snow, a route that keeps off it is asked for once and taken only where it is better with the snow counted. If that
one is turned down, one more is asked for that also keeps off the busy road, or the further snowed trail, that the
first came back on; once a route has left a snowed trail, a later way around a steep descent may be as much busier as
that trail's snow pays for.</p>
<h3>Junctions and descents on ice</h3>
<p>A way around the ice counts each higher or very high stress junction it crosses, half a minute each at likely and a
minute at expected, since drivers stop worst there on ice. After the route is chosen, a very high stress crossing
still on it is asked around, and where the only way around has a descent of 8% or more, once more without that descent.
A descent of 8% or more is paid for in the ice cost wherever two routes are compared; it never rules a route out. A
red junction a route takes off still buys its own price, about 25 minutes. A Mass Ride counts the ice cost when it
chooses among routes by road capacity, and in climb search when it weighs a climb against its descent; neither looks
for a way around after that.</p>
<h3>Plowed streets in DC</h3>
<p>During a snow storm the city's plows go out for (not salting or training alone), and for two days after it, a
steep descent on a street the plows have finished costs nothing; a bridge still costs, since a plowed deck can still
be icy. Plowed means a street on a DPW plow route at least 95% done, from the plow trucks' GPS, or on a block a DDOT
inspector saw clear in the last day{c("dc_dpw_snow")}; a block an inspector saw snowy or icy still costs. A street
costs nothing extra for being unplowed until a real storm has shown the plow data fills in. Busy roads keep their
usual stress level, and riders' reports always count. The plow data is read in the background, so the first plan
after a quiet spell is priced without it. The 95%, two days and one day are our defaults, not measured.</p>
''')}<h2 id="sources">Sources</h2>"""


TOC_OLD = """<li><a href="#riding">While you ride</a></li>
<li><a href="#sources">Sources</a></li>"""
TOC_NEW = """<li><a href="#riding">While you ride</a></li>
<li><a href="#weather">Weather</a></li>
<li><a href="#ice">Ice and snow</a></li>
<li><a href="#sources">Sources</a></li>"""

PARK_WALK_OLD = "A park walk open to bikes is timed at no more than 8.1 mph [13 km/h]."
PARK_WALK_NEW = "A park walk open to bikes is timed at no more than 8 mph [13 km/h]."
BARRIERS_OLD = "Once RouteMaker's list of barriers is filled in, a\nCargo Bike or Tandem route"
BARRIERS_NEW = "A\nCargo Bike or Tandem route"
SPEED_OLD = "<p>Riding speed, under Advanced in Ride settings, sets your own speed. Otherwise Cargo Bike's"
SPEED_NEW = "<p>Without a Riding speed, Cargo Bike's"


def _sources_list() -> str:
    return "".join(f'\n  <li id="ref-{n}">{sources.cite_all(k)}</li>' for n, k in enumerate(SOURCES, 38))


def _slice(html: str, start: str, end: str, new: str) -> str:
    """Replace html from `start` (included) up to `end` (left in place)."""
    assert html.count(start) == 1, ("start", start[:60], html.count(start))
    i = html.index(start)
    j = html.index(end, i)
    return html[:i] + new + html[j:]


def _patches() -> list[tuple[str, str, int]]:
    return [
        (GLANCE_OLD, GLANCE_NEW, 1),
        (TOC_OLD, TOC_NEW, 1),
        (PARK_WALK_OLD, PARK_WALK_NEW, 1),
        (BARRIERS_OLD, BARRIERS_NEW, 1),
        (SPEED_OLD, SPEED_NEW, 1),
        ("<li><strong>Walking.</strong>", SIDEWALKS, 1),
        (COSTS_BOX_OLD, COSTS_BOX_NEW, 1),
        (RED_OLD, RED_NEW, 1),
        (READ_OLD, READ_NEW, 1),
        (READ_TABLE_OLD, READ_TABLE_NEW, 1),
        (NO_LONGER_OLD, NO_LONGER_NEW, 1),
        (SIGNALS_OLD, SIGNALS_NEW, 1),
        (JT_OLD, JT_NEW, 1),
        (MEASURED_OLD, MEASURED_NEW, 1),
        (UTURN_OLD, UTURN_NEW, 1),
        (SIDEPATH_OLD, SIDEPATH_NEW, 1),
        (HILLS_BOX_OLD, HILLS_BOX_OLD + STEEP_PITCHES, 1),
        (EXAMPLE_CAPTION_OLD, EXAMPLE_CAPTION_NEW, 1),
        (EXAMPLE_PLAIN_OLD, EXAMPLE_PLAIN_NEW, 1),
        (EXAMPLE_COST_OLD, EXAMPLE_COST_NEW, 1),
        (EXAMPLE_NOW_OLD, EXAMPLE_NOW_NEW, 1),
        (FED_OLD, FED_NEW, 1),
        (NPS_OLD, NPS_NEW, 1),
        (NPS_H_OLD, NPS_H_NEW, 1),
        (NIH_OLD, NIH_NEW, 1),
        (CLOSED_OLD, CLOSED_NEW, 1),
        (SHADE_OLD, SHADE_NEW, 1),
        (TIMED_OLD, TIMED_NEW, 1),
        (COSTS_PLAIN_OLD, COSTS_PLAIN_NEW, 1),
        (SENS_PLAIN_OLD, SENS_PLAIN_NEW, 1),
        (GROUNDS_OLD, GROUNDS_NEW, 1),
        (END_OLD, END_NEW, 1),
        (RIDING_END_OLD, _weather_ice(), 1),
        ("\n</ol>\n</main>", _sources_list() + "\n</ol>\n</main>", 0),
    ]


def _routing(html: str) -> str:
    # Sections rewritten whole, in page order.
    html = _slice(html, '<h2 id="engine">The routing engine</h2>', ROUTE_TIME_OLD_START, ENGINE() + "\n")
    html = _slice(html, ROUTE_TIME_OLD_START, ROUTE_TIME_OLD_END, ROUTE_TIME + "\n")
    html = _slice(html, JUNCTION_WAIT_OLD_START, JUNCTION_WAIT_OLD_END, JUNCTION_WAIT)
    html = _slice(html, TURNS_OLD_START, TURNS_OLD_END, TURNS)
    # Junctions: the plain paragraph; the rated paragraph moves into the box.
    i = html.index(RATED_OLD_START)
    rated = html[i: html.index(RATED_OLD_END, i) + len(RATED_OLD_END)]
    html = html.replace(rated, "", 1)
    html = _slice(html, JUNCTIONS_OLD_START, JUNCTIONS_OLD_END, JUNCTIONS_PLAIN)
    html = _slice(html, JUNCTION_CAPTION_OLD_START, JUNCTION_CAPTION_OLD_END, "")
    html = html.replace(JUNCTION_CAPTION_OLD_END, JUNCTION_CAPTION, 1)
    assert html.count(JUNCTION_BOX_OLD.replace("<details class=\"more\"><summary>More: Junctions</summary>\n", "")) >= 1
    jb = JUNCTION_BOX_OLD
    assert html.count(jb) == 1, html.count(jb)
    html = html.replace(jb, _junction_box(rated), 1)
    html = _slice(html, HILLS_OLD_START, HILLS_OLD_END, HILLS_PLAIN)
    html = _slice(html, '<p class="lead">', "\n\n<div class=\"glance\">", LEAD)
    html = _slice(html, STEEP_OLD_START, STEEP_OLD_END, STEEP_NEW)
    html = _slice(html, RIDE_TYPES_OLD_START, RIDE_TYPES_OLD_END, RIDE_TYPES + "\n")
    html = _slice(html, CLOSURES_OLD_START, CLOSURES_OLD_END, CLOSURES_PLAIN)
    assert html.count(CLOSURES_BOX_OLD) == 1
    html = html.replace(CLOSURES_BOX_OLD, _closures_box(), 1)
    html = _slice(html, AGENT_OLD_START, AGENT_OLD_END, AGENT_NEW)
    html = _slice(html, RIDING_OLD_START, '" class="has-narrow">', RIDING_PLAIN)
    # Weather and ice leave While you ride for their own sections (written in _weather_ice).
    html = _slice(html, WEATHER_OLD_START, WEATHER_OLD_END, "")
    for old, new, n in _patches():
        if n == 0:  # the Sources list's end
            assert html.count('<h2 id="sources">Sources</h2>') == 1
            i = html.index('<h2 id="sources">Sources</h2>')
            j = html.index("\n</ol>", i)
            html = html[:j] + _sources_list() + html[j:]
            continue
        assert html.count(old) == n, ("routing", old[:60], html.count(old))
        html = html.replace(old, new)
    return html


# The Cues item, one long paragraph, as sub-bullets by topic (the simplicity review, 2026-12-22): the
# same sentences, split where each topic starts.
CUES_START = "<li><strong>Cues.</strong> "
CUES_END = "You choose screen\nreader, App voice, both or neither.</li>"
CUES_GROUPS = [
    ("Turning off a busy road", "When riding, a left or bear left off a road rated LTS 3"),
    ("Stops and the end", "Cues say the turn and the street, and a few things more."),
    ("Bike lanes and paths", "A painted or protected bike lane that ends"),
    ("Long stretches and U-turns", "At <strong>Full</strong>, just\npast a turn onto a stretch"),
    ("Crossings", "Where you turn just past a busy road crossed straight over"),
    ("Turns close together", "Along a trail, a turn of more than 45 degrees"),
    ("Trail names", "A stretch of a long trail (longer than 0.25 mi"),
    ("Short hops", "A hop of under 50 ft [15 m] between two turns"),
]


def _cues(html: str) -> str:
    assert html.count(CUES_START) == 1
    i = html.index(CUES_START)
    j = html.index(CUES_END, i)
    body = html[i + len(CUES_START):j]
    cuts = [body.index(start) for _, start in CUES_GROUPS]
    assert cuts == sorted(cuts), cuts
    lead = body[: cuts[0]].strip()
    items = []
    for k, (name, _) in enumerate(CUES_GROUPS):
        end = cuts[k + 1] if k + 1 < len(CUES_GROUPS) else len(body)
        items.append(f"<li><strong>{name}.</strong> {body[cuts[k]:end].strip()}</li>")
    new = (CUES_START + lead + " You choose screen reader, App voice, both or neither.\n<ul>\n"
           + "\n".join(items) + "\n</ul></li>")
    return html[:i] + new + html[j + len(CUES_END):]


# page name -> [(old, new, count)], applied in order after v470 (the routing page's are in `_routing`).
PATCHES: dict[str, list[tuple[str, str, int]]] = {
    "routing": [
        ("""are park-wide notices, shown as a note
on a route through the park, never as closures.</li>""", """are park-wide notices, shown as a note
on a route through the park. Where the hourly closure agent can place a closure an alert names, that stretch is closed
like any other.</li>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    if name == "routing":
        html = _routing(html)
        html = _cues(html)
    for old, new, n in PATCHES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
