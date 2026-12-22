"""v0.47.0 docs audit fixes (2026-12-22), area: ridetypes (ride-types.html and mass-ride.html).

Accuracy fixes from the docs audit of 2026-12-22 and the writing standard: each section a short
plain paragraph, a diagram where it helps, and an expand box with full technical detail, each
number labeled (law, literature, measured, owner's choice or our default) and cited by number.

The sections rewritten here are replaced whole, between their own h2 and the next one
(`_SECTIONS`); smaller fixes are (old, new, count) replacements (`PATCHES`). This layer runs
before mapnow.py, so text mapnow retires ("From the next map update, ...") is kept here word for
word and mapnow rewrites it as before. Figures and charts: `fig_*` below.
"""

import re

import common
import sources

# ---- helpers ----------------------------------------------------------------------------------


def c(*ns: int) -> str:
    """An in-text citation, "(n)" or "(n, m)", linking the page's numbered Sources list."""
    links = ", ".join(f'<a href="#ref-{n}" aria-label="Source {n}">{n}</a>' for n in ns)
    return f'<span class="cite">({links})</span>'


def _fig(fid, title, desc, w, h, inner, caption, nh, ninner) -> str:
    """common.figure, with the caption's citations already in the "(n)" form (this layer runs
    after v430 turned the older markers into it)."""
    return common.figure(fid, title, desc, w, h, inner, caption, narrow=(nh, ninner))


T = common.text
NL = common.NARROW_LH


def _poly(points, cls="ln") -> str:
    d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(points))
    return f'<path class="{cls}" d="{d}"/>'


# ---- ride-types figures -------------------------------------------------------------------------

def fig_detour() -> str:
    title = "When a longer, calmer route is kept"
    desc = ("A worked example. The most direct route is 4 miles and rides 1 mile of LTS 3. A calmer route is "
            "5.5 miles and rides no LTS 3: it adds 1.5 miles to avoid 1 mile of busy road. A route more than "
            "a mile longer than the most direct one must buy its extra miles. At 70 on the Traffic slider, "
            "Default's start, each mile added must avoid about a mile of LTS 3, so this route is not kept. "
            "At 80, Low-stress, a mile of LTS 3 avoided is worth up to two added miles, so it is kept.")
    fid = "detour"
    w, h = 760, 230
    lv3 = common.LTS[3][0]
    inner = "\n".join([
        f'<circle cx="50" cy="160" r="7" class="fillacc"/>', T(50, 190, "Start", "ts", "middle"),
        f'<circle cx="420" cy="160" r="7" class="fillacc"/>', T(420, 190, "End", "ts", "middle"),
        f'<path d="M57,160 L413,160" stroke="{lv3}" stroke-width="6" fill="none"/>',
        T(235, 150, "Most direct: 4 mi, 1 mi of LTS 3", "ts", "middle"),
        '<path class="ln" d="M57,156 C120,40 350,40 413,156"/>',
        T(235, 58, "Calmer: 5.5 mi, no LTS 3", "tb", "middle"),
        common.box(470, 14, 280, 62, ["Adds 1.5 mi to avoid", "1 mi of LTS 3"], "bxa"),
        common.box(470, 88, 280, 56, ["At 70 (Default): not kept", "up to 1 mi added per mile avoided"]),
        common.box(470, 156, 280, 56, ["At 80 (Low-stress): kept", "up to 2 mi added per mile avoided"]),
    ])
    n = "\n".join([
        f'<circle cx="30" cy="120" r="7" class="fillacc"/>', T(30, 146, "Start", "ts", "middle"),
        f'<circle cx="290" cy="120" r="7" class="fillacc"/>', T(290, 146, "End", "ts", "middle"),
        f'<path d="M37,120 L283,120" stroke="{lv3}" stroke-width="6" fill="none"/>',
        T(160, 110, "Direct: 4 mi, 1 mi LTS 3", "ts", "middle"),
        '<path class="ln" d="M37,116 C80,10 240,10 283,116"/>',
        T(160, 76, "Calmer: 5.5 mi, no LTS 3", "tb", "middle"),
        common.box(10, 170, 300, 60, ["Adds 1.5 mi to avoid", "1 mi of LTS 3"], "bxa", lh=NL),
        common.box(10, 240, 300, 60, ["At 70 (Default): not kept", "up to 1 mi per mile avoided"], lh=NL),
        common.box(10, 310, 300, 60, ["At 80 (Low-stress): kept", "up to 2 mi per mile avoided"], lh=NL),
    ])
    cap = (f"A simplified example; the box has the full rule. The trade-off is our default, not measured "
           f"{c(2)}.")
    return _fig(fid, title, desc, w, h, inner, cap, 380, n)


def _fast_needed_min(miles: float) -> float:
    """Minutes a route must save to add one unbroken busy stretch of `miles` (presets.fast_direct_*):
    4, 6 then 8 minutes a mile, a minute's worth (the first quarter mile) free, and a minute besides."""
    rates = (4.0, 6.0, 8.0)
    asked, left = 0.0, miles
    for i, rate in enumerate(rates):
        part = left if i == len(rates) - 1 else min(left, 1.0)
        asked += part * rate
        left -= part
        if left <= 0:
            break
    return 1.0 + max(0.0, asked - 1.0)


def _fast_chart(x0, y0, pw, ph, step_label: bool) -> str:
    mx, my = 3.0, 20.0

    def X(m):
        return x0 + m / mx * pw

    def Y(v):
        return y0 + ph - v / my * ph

    out = []
    for v in (0, 5, 10, 15, 20):
        out.append(f'<line class="grid" x1="{x0}" y1="{Y(v):.1f}" x2="{x0 + pw}" y2="{Y(v):.1f}"/>')
        out.append(T(x0 - 6, Y(v) + 4, str(v), "ts", "end"))
    for m in (0, 1, 2, 3):
        out.append(T(X(m), y0 + ph + 18, f"{m} mi", "ts", "middle"))
    out.append(f'<line class="axis" x1="{x0}" y1="{y0 + ph}" x2="{x0 + pw}" y2="{y0 + ph}"/>')
    out.append(f'<line class="axis" x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0 + ph}"/>')
    pts = [(X(i / 100), Y(_fast_needed_min(i / 100))) for i in range(0, 301, 5)]
    out.append(_poly(pts))
    for m, label in ((0.6, "4 min/mi"), (1.5, "6 min/mi"), (2.4, "8 min/mi")):
        out.append(T(X(m) + 8, Y(_fast_needed_min(m)) + 18, label, "ts", "start"))
    out.append(T(x0 + 4, Y(1) - 8, "first ¼ mi free" if step_label else "¼ mi free", "ts", "start"))
    out.append(T(x0, y0 - 8, "Minutes it must save", "ts", "start"))
    return "\n".join(out)


def fig_fast() -> str:
    title = "Time Fast must save to add a busy stretch"
    desc = ("A line chart. Across: the length of one unbroken stretch of LTS 4 a more direct route adds, 0 to 3 "
            "miles. Up: the minutes it must save door to door. 1 minute up to a quarter mile, 2 at half a mile, "
            "4 at 1 mile, 10 at 2 miles and 18 at 3 miles: 4 minutes a mile for the first mile, 6 for the second "
            "and 8 for each mile after.")
    inner = (_fast_chart(70, 30, 640, 170, True)
             + "\n" + T(390, 240, "Length of one unbroken LTS 4 stretch", "ts", "middle"))
    n = (_fast_chart(46, 30, 250, 210, False)
         + "\n" + T(171, 290, "One unbroken LTS 4 stretch", "ts", "middle"))
    cap = f"LTS 4.5 counts a quarter more and Avoid half more. Our defaults, not measured {c(2)}."
    return _fig("fast-busy", title, desc, 760, 250, inner, cap, 300, n)


def _run_star(cx, cy, r, fid) -> str:
    import math
    out = []
    for i, b in enumerate((0, 60, 120, 180, 240, 300)):
        a = math.radians(b)
        x, y = cx + r * math.sin(a), cy - r * math.cos(a)
        out.append(common.arrow(fid, cx, cy, round(x, 1), round(y, 1)))
    # One triangle, heading 0 (north): the start and two corners, sides the same length.
    s = r * 1.15
    p1 = (cx, cy - s)
    p2 = (cx + s * math.sin(math.radians(60)), cy - s * math.cos(math.radians(60)))
    out.append(_poly([(cx, cy), p1, p2, (cx, cy)], "ard"))
    out.append(f'<circle cx="{cx}" cy="{cy}" r="7" class="fillacc"/>')
    return "\n".join(out)


def fig_run_loop() -> str:
    title = "How Run finds a loop of a set length"
    desc = ("From the start, Run tries a loop in each of six directions, 60 degrees apart. Each try is a "
            "triangle sized to the target distance, as the dashed one is. Among the loops within 25% of the "
            "target it prefers one that repeats no way, then the most trail and the fewest lights. The loop "
            "chosen is sized again, up to three times, to within about 12% of the target where it can.")
    inner = "\n".join([
        _run_star(130, 120, 85, "run-loop"),
        T(130, 230, "Start", "ts", "middle"),
        common.box(280, 14, 470, 44, ["1. Try a loop in each of 6 directions"], "bxa"),
        common.box(280, 66, 470, 44, ["2. Keep loops within 25% of the target"]),
        common.box(280, 118, 470, 44, ["3. Prefer no repeats, then most trail, fewest lights"]),
        common.box(280, 170, 470, 44, ["4. Resize up to 3 times, toward 12% of the target"]),
    ])
    n = "\n".join([
        _run_star(160, 110, 70, "run-loop-n"),
        T(160, 205, "Start", "ts", "middle"),
        common.box(10, 220, 300, 44, ["1. Try 6 directions"], "bxa", lh=NL),
        common.box(10, 272, 300, 44, ["2. Keep loops within 25%"], lh=NL),
        common.box(10, 324, 300, 56, ["3. No repeats, then most", "trail and fewest lights"], lh=NL),
        common.box(10, 388, 300, 56, ["4. Resize up to 3 times,", "toward 12% of the target"], lh=NL),
    ])
    cap = f"The 25% and 12% are our defaults, not measured {c(2)}."
    return _fig("run-loop", title, desc, 760, 240, inner, cap, 452, n)


NOTCHES = ((10, "Traffic tolerant"), (25, "Direct"), (40, "Balanced"), (70, "Prefers quiet"),
           (80, "Low-stress"), (90, "Calm"), (100, "Calm at any cost"))


def fig_notches() -> str:
    title = "The Traffic slider's named notches"
    desc = ("The Traffic slider runs from 0, the most direct route, to 100, the calmest. Its named notches: "
            "Traffic tolerant at 10, Direct at 25, Balanced at 40, Prefers quiet at 70 (where Default starts), "
            "Low-stress at 80, Calm at 90 and Calm at any cost at 100. From 80 up, RouteMaker's own search "
            "for calmer routes runs as well.")
    x0, pw, y = 50, 610, 110

    def X(v):
        return x0 + v / 100 * pw

    out = [f'<line class="axis" x1="{x0}" y1="{y}" x2="{x0 + pw}" y2="{y}"/>',
           f'<rect class="bxa" x="{X(80):.1f}" y="{y - 6}" width="{X(100) - X(80):.1f}" height="12"/>',
           T(X(0), y + 30, "0 Most direct", "ts", "start")]
    for i, (v, name) in enumerate(NOTCHES):
        up = i % 2 == 0
        out.append(f'<line class="axis" x1="{X(v):.1f}" y1="{y - 10}" x2="{X(v):.1f}" y2="{y + 10}"/>')
        ty = y - 40 if up else y + 50
        out.append(T(X(v), ty, f"{v}", "tb", "middle"))
        out.append(T(X(v), ty + 16, name, "ts", "middle"))
    out.append(T(X(70), y - 82, "Default starts here", "ts", "middle"))
    out.append(common.arrow("notches", X(70), y - 76, X(70), y - 14))
    out.append(T(X(100), y + 100, "From 80: RouteMaker's own calm search", "ts", "end"))
    inner = "\n".join(out)
    n = [f'<line class="axis" x1="60" y1="20" x2="60" y2="420"/>']
    for v, name in ((0, "Most direct"),) + NOTCHES:
        yy = 20 + v / 100 * 400
        n.append(f'<line class="axis" x1="52" y1="{yy:.1f}" x2="68" y2="{yy:.1f}"/>')
        n.append(T(46, yy + 5, str(v), "tb", "end"))
        label = name + (" (Default)" if v == 70 else "")
        n.append(T(80, yy + 5, label, "ts", "start"))
    n.append(f'<rect class="bxa" x="54" y="{20 + 0.8 * 400:.1f}" width="12" height="80"/>')
    n.append(T(80, 460, "From 80: the calm search runs", "ts", "start"))
    cap = f"Each ride type starts the slider at its own notch (Ride types compared, above) {c(2)}."
    return _fig("notches", title, desc, 760, 230, inner, cap, 480, "\n".join(n))


# ---- mass-ride figures --------------------------------------------------------------------------

def _need_chart(x0, y0, pw, ph, narrow: bool) -> str:
    def X(r):
        return x0 + (r - 0) / 2000 * pw

    def Y(v):
        return y0 + ph - v / 420 * ph

    out = []
    for v in (0, 100, 200, 300, 400):
        out.append(f'<line class="grid" x1="{x0}" y1="{Y(v):.1f}" x2="{x0 + pw}" y2="{Y(v):.1f}"/>')
        out.append(T(x0 - 6, Y(v) + 4, str(v), "ts", "end"))
    for r in (0, 500, 1000, 1500, 2000):
        out.append(T(X(r), y0 + ph + 18, f"{r:,}" if not narrow or r < 1000 else f"{r // 1000}k" if r % 1000 == 0 else "1.5k", "ts", "middle"))
    out.append(T(x0, y0 - 8, "Riders a minute", "ts", "start"))
    out.append(f'<line class="axis" x1="{x0}" y1="{y0 + ph}" x2="{x0 + pw}" y2="{y0 + ph}"/>')
    out.append(f'<line class="axis" x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0 + ph}"/>')
    out.append(f'<path class="ln2" d="M{x0},{Y(100):.1f} L{x0 + pw},{Y(100):.1f}"/>')
    out.append(f'<path class="ln2" d="M{x0},{Y(200):.1f} L{x0 + pw},{Y(200):.1f}"/>')
    out.append(T(x0 + pw - 4, Y(100) - 6, "1 lane: 100" if narrow else "One 11 ft lane carries 100", "ts", "end"))
    out.append(T(x0 + pw - 4, Y(200) - 6, "2 lanes: 200" if narrow else "Two lanes carry 200", "ts", "end"))
    out.append(_poly([(X(100), Y(20)), (X(2000), Y(400))]))
    lx = X(1250) if not narrow else X(1050)
    out.append(T(lx, Y(330) if not narrow else Y(370), "Needed: riders ÷ 5", "tb", "end"))
    return "\n".join(out)


def fig_need() -> str:
    title = "When a road costs a Mass Ride extra"
    desc = ("A line chart. Across: the ride size, 100 to 2,000 riders. Up: riders a minute. A rising line shows "
            "what the ride needs so no crossing is held over 5 minutes: riders divided by 5, from 20 a minute "
            "for 100 riders to 400 for 2,000. Two flat lines show what roads carry: about 100 a minute for one "
            "11 foot lane and 200 for two. Where the need line is above a road's line, that road costs extra "
            "time: one lane costs extra past 500 riders, two lanes past 1,000.")
    inner = (_need_chart(70, 30, 640, 180, False) + "\n" + T(390, 248, "Ride size (riders)", "ts", "middle"))
    n = (_need_chart(46, 30, 250, 220, True) + "\n" + T(171, 296, "Ride size (riders)", "ts", "middle"))
    cap = (f"Above a road's line, it costs extra time, up to three times its riding time. The 5 minutes is a "
           f"proposal {c(4, 5)}.")
    return _fig("need", title, desc, 760, 254, inner, cap, 300, n)


def _junction(x, y, fid, signal: bool, lh: int) -> str:
    """A route street (across) meeting a four-lane two-way road (up and down), with corkers."""
    out = [
        f'<rect class="bx" x="{x}" y="{y + 70}" width="300" height="40"/>',
        f'<rect class="bx" x="{x + 110}" y="{y}" width="80" height="180"/>',
        f'<line class="grid" x1="{x + 150}" y1="{y}" x2="{x + 150}" y2="{y + 70}"/>',
        f'<line class="grid" x1="{x + 150}" y1="{y + 110}" x2="{x + 150}" y2="{y + 180}"/>',
        common.arrow(fid, x + 10, y + 90, x + 100, y + 90, label="Ride", lx=x + 45, ly=y + 84),
    ]
    if signal:
        spots = [(x + 130, y + 52), (x + 170, y + 128)]
        out.append(f'<rect class="axis" x="{x + 196}" y="{y + 40}" width="12" height="26" rx="3" fill="none"/>')
        out.append(T(x + 214, y + 58, "signal", "ts", "start"))
    else:
        spots = [(x + 120, y + 52), (x + 140, y + 52), (x + 160, y + 128), (x + 180, y + 128)]
    for sx, sy in spots:
        out.append(f'<circle cx="{sx}" cy="{sy}" r="8" class="fillacc"/>')
    head = "At a signal: 1 per approach = 2" if signal else "No signal: 1 per lane = 4"
    out.append(T(x + 150, y + 180 + lh + 4, head, "tb", "middle"))
    return "\n".join(out)


def fig_corkers() -> str:
    title = "Where corkers stand"
    desc = ("Two sketches of a ride crossing a four-lane, two-way road, two lanes each way. With no signal, one "
            "corker stands in each approach lane: 4 corkers. At a signal, the red light holds the lanes, so one "
            "corker stands at each approach: 2 corkers. Each junction is held from when the head of the ride "
            "reaches it until the tail passes; then its corkers ride ahead to a later junction. The ride's "
            "headline is the most junctions held at once, times their corkers, times 2.")
    inner = "\n".join([
        _junction(20, 10, "corkers", False, 16), _junction(420, 10, "corkers", True, 16),
        T(380, 244, "Held head to tail, then corkers leapfrog ahead. Headline: the peak held at once × 2.",
          "ts", "middle"),
    ])
    n = "\n".join([
        _junction(10, 10, "corkers-n", False, NL), _junction(10, 230, "corkers-n", True, NL),
        T(160, 460, "Held head to tail, then corkers", "ts", "middle"),
        T(160, 480, "leapfrog. Headline: peak × 2.", "ts", "middle"),
    ])
    cap = (f"Dots are corkers. One per approach lane, or one per approach at a signal, is our default, not "
           f"measured; the factor of 2 is a proposal {c(5)}.")
    return _fig("corkers", title, desc, 760, 254, inner, cap, 490, n)


# ---- ride-types page ----------------------------------------------------------------------------

_MTB_LINK = '<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>'

RT_BIKE_TRANSIT = f"""<h2 id="bike-transit">Bike + transit</h2>
<p>Two ride types mix a bike with trains and buses. <strong>Own Bike + transit</strong> takes your bike on
board; <strong>Bikeshare + transit</strong> docks a shared bike first. Each plan compares riding the whole way
with the quickest transit trips.</p>
<p>Walk, transit and Bikeshare trips can stop at up to 3 places on the way. Each part is planned when you
reach its stop, with the trains and bikes there then.</p>
{{FIG_TRANSIT}}
<details class="more"><summary>More: Bike + transit</summary>
<div class="more-body">
<h3>Stops on the way</h3>
<ul>
<li>Walk, Walk + transit, both bike + transit ride types and Bikeshare take up to 3 stops between the start
and the end, and no via points.</li>
<li>Each leg is planned as a trip of its own, leaving as you reach the stop before it. At a stop, once that leg
is done, <strong>Start the next leg</strong> plans the rest again from where you are, leaving then.</li>
<li>On Bikeshare you return the bike at each stop. The map and the route are the trip to stop 1; the Bikeshare
panel lists each later trip's steps under <strong>From stop 2</strong> and so on, planned again at that stop with
the bikes and docks free then. Its totals read <strong>To stop 1, not counting breaks</strong> and <strong>Whole
trip, not counting breaks</strong>. A later trip that can't be planned now is noted, to be planned at its stop.</li>
<li>With stops there are no pick-up and drop-off choices and no route options.</li>
<li>AI assistants plan these ride types (Bikeshare, Rebalance Ride, both bike + transit types, Walk and Walk +
transit) from a start and an end only {c(15)}. Rebalance Ride takes a start alone (<a href="#transit">Bikeshare</a>).</li>
</ul>
<h3>Systems, limits and live data</h3>
{{TRANSIT_LIST}}
</div></details>
"""

RT_WALK = f"""<h2 id="walk">Walk and Walk + transit</h2>
<p><strong>Walk</strong> goes on foot the whole way, on sidewalks, paths and crosswalks. <strong>Walk +
transit</strong> adds a train or bus between walks. Both take up to 3 stops and give turn-by-turn directions.</p>
<details class="more"><summary>More: Walk and Walk + transit</summary>
<div class="more-body">
<ul>
<li><strong>Pace:</strong> 3 mph [4.8 km/h] on foot (our default, not measured).</li>
<li><strong>Walk + transit</strong> walks at each end with Metro, MARC, VRE, Light RailLink, Metro SubwayLink,
Pittsburgh's light rail, its inclines or a bus between, and walks the whole way where that is quickest or the
trip is short. Walks are said turn by turn (<a href="/about/using.html#ride">Ride</a>).</li>
<li>The traffic and hills sliders are for riding, so they are not shown.</li>
<li><strong>Crossings:</strong> walks prefer a signal where they cross a busy road. An unsignalled crossing of a
main road counts as 2 extra minutes, 4 on a highway, and a minute more with no crosswalk. An unsignalled slip lane
counts a minute more. Walking along a main road with no sidewalk mapped counts more the busier the road is. A quiet
street is crossed anywhere. These are our defaults, not measured. Each crosswalk and busy crossing is said, such as
"Cross Pratt Street at the signal."</li>
<li><strong>Avoid stairs on walks</strong>, in Settings and in the settings of these two ride types and Run, keeps
walks off flights of steps where a step-free way, such as a ramp or an elevator, is near. It works on Walk, Walk +
transit, Run and the walks of Bikeshare and transit trips; a walk beside your own bike always avoids steps. Off
unless you turn it on; kept on this device.</li>
</ul>
</div></details>
"""

RT_RUN = f"""<h2 id="run">Run</h2>
<p><strong>Run</strong> plans a route on foot at your running pace, a 10:00 mile unless you change it. It prefers
trails and quiet streets, leans to lit ways after dark, and can make a loop of a set length.</p>
{fig_run_loop()}
<details class="more"><summary>More: Run</summary>
<div class="more-body">
<ul>
<li><strong>Pace:</strong> 6 mph [9.7 km/h], a 10:00 mile, unless you pick another from 4 to 10 mph [6.4 to 16
km/h] in its settings. The pace is for the flat; climbs still slow it. It is kept on this device and never put in a
link.</li>
<li><strong>Map and sliders:</strong> Run goes on foot on Walk's map, with Walk's crossing rules. It has no traffic
slider; its hills slider runs from the middle, not minding hills, to the left, keeping off climbs where a flatter
way is near. Avoid stairs on walks works on Run too. It takes stops and Make it a loop, and is followed turn by turn
on foot, as a walk is; its button reads Start run.</li>
<li><strong>Trails first:</strong> among the ways the router finds, a second on a trail, park path or track (packed
gravel and dirt are fine) counts as 0.7 of a second on a busier street, and a second on a quiet street as 0.85. Time
in an unbroken stretch of trail or quiet street at least 0.5 mi [800 m] long counts 10% less again; a stretch ends
where it crosses or runs along a busier road, or crosses at a traffic light. These are our defaults, not measured.</li>
<li><strong>Lights:</strong> each traffic light counts 15 seconds of waiting three times, as Road Bike's waits do, so
a run through fewer lights wins (our default, not measured).</li>
<li><strong>After dark</strong>, from civil dusk to civil dawn or with the Night ride time, and on a run expected to
finish after dusk, an unlit way counts about twice its time (the router's <code>use_lit</code> at 0.5, our default),
and a way not mapped as lit counts as unlit, so the run leans to lit ways without refusing the rest. A residential
street with no lighting mapped counts as lit, since street lights are the norm there and few are mapped; a trail,
park path or track with none mapped still counts as unlit.</li>
<li>A loop runs the way back off the way out where another way exists, as a ride's loop does.</li>
<li><strong>Target distance:</strong> with only the start placed and Make it a loop on, the run tries a loop in each
of six directions from your start, sized to the target, each from how much longer than its straight sides the ones
before it ran. Among the loops within about 25% of the target it prefers one that runs no way twice, then the one
with the most trail and the fewest lights and busy crossings for its length, a loop more than 12% off counting a
little worse the further off it is. The loop chosen is then sized again from what it ran, up to three times, to
within about 12% of the target where it can. Where none is within 25%, the nearest is taken. The 25% and 12% are
our defaults, not measured. The target can be up to 31 mi [50 km]. With stops placed, it works as Trailmaxxing's:
each part of the run gets its share, and the way with the most trail and fewest traffic lights at or under it is
taken.</li>
</ul>
</div></details>
"""

RT_COSTS_CAPTION = (
    f"<figcaption>On the calm ride types, the second and third sets, the search also never takes more LTS 4 or Avoid "
    f"than the router's own first route. Novice and Nervous uses the third set and reads every road and junction "
    f"one level busier than it is. {c(2)}</figcaption>")

RT_COSTS_BOX = f"""<details class="more"><summary>More: How much a busy road costs</summary>
<div class="more-body">

<p>From 80 on the slider up, RouteMaker's own search for calmer routes also weighs each route's exposure to busy
roads. Each meter of a level counts as this many meters of LTS 3 {c(2)}:</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Exposure weights by set">
<table>
<caption>Exposure weights by set, in meters of LTS 3</caption>
<thead><tr><th scope="col">Set</th><th scope="col">Ride types</th><th scope="col">LTS 2</th><th scope="col">LTS 3</th><th scope="col">LTS 4</th><th scope="col">Avoid</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Standard</th><td>Most ride types</td><td>0.03</td><td>1</td><td>2</td><td>3</td><td>Our default, not measured; LTS 2 only breaks ties</td></tr>
<tr><th scope="row">Calm</th><td>Bikeshare, Rebalance Ride, Bikeshare + transit, Mountain Bike</td><td>0.03</td><td>1</td><td>8</td><td>16</td><td>Owner's choice; never more LTS 4 and Avoid than the router's first route</td></tr>
<tr><th scope="row">Passenger and calmest</th><td>Trailmaxxing, Cargo Bike with passengers, Tandem</td><td>0.25</td><td>1</td><td>8</td><td>16</td><td>Owner's choice, as Calm, with LTS 2 at a quarter</td></tr>
<tr><th scope="row">Novice and Nervous</th><td>Novice and Nervous</td><td colspan="4">The passenger set, with every road read one level up: real LTS 2 counts 1, real LTS 3 counts 8, and real LTS 4 and up count as Avoid</td><td>Owner's choice</td></tr>
</tbody>
</table>
</div>
<p>Below 80 the router's own costing decides: at Default's 70, a mile of LTS 3 costs about 3 to 6 calm miles and
a mile of LTS 4 about 13 to 16 (<a href="/about/routing.html#costs">Routing</a>).</p>

</div></details>
"""

RT_TRANSPORTATION_PLAIN = f"""<h2 id="transportation">Transportation ride types</h2>
<p>For getting somewhere. Bikeshare and Bike + transit have their own sections.</p>
<ul>
<li><strong>Default:</strong> everyday riding. It prefers paths and quiet streets, even when a busier road is
faster.</li>
<li><strong>Novice and Nervous:</strong> for riders new to traffic. It treats every road as one level busier and
goes far round busy roads.</li>
<li><strong>E-bike:</strong> for assisted riding. It times trips at 15 mph and minds hills less.</li>
<li><strong>Cargo Bike:</strong> for a long, heavy bike. It keeps to gentle grades and smooth surfaces and plans
round narrow gaps.</li>
</ul>
{fig_detour()}
"""

RT_DEFAULT = f"""<h3>Default</h3>
<p>Everyday riding that prefers paths and quiet streets, even when a busier road would be faster. The slider starts
at 70: a mile of LTS 3 costs about 3 to 6 calm miles and a mile of LTS 4 about 13 to 16. Traffic-free paths and
protected bike lanes count for a little less than a quiet street, so routes lean toward them.</p>
<p><strong>When a longer route is kept.</strong> These rules hold on every ride type below the top of the slider:</p>
<ul>
<li>Where the route would be more than 1.5 times as long as the most direct one (and over a mile longer), it is kept
only if the extra miles avoid enough busy road: a mile added must save about a mile of LTS 3 at Default, less as the
Traffic slider goes up. From 70 to 80 on the slider the extra distance a route may add for each mile of busy road it
avoids rises from one mile to two.</li>
<li>The 1.5 times is from the literature: in Portland, 95% of observed bike trips were less than 50% longer than the
shortest path {c(12)}. The mile, the one-to-two miles and the unpaved allowance are our defaults, not measured.</li>
<li>A route more than a mile longer than the most direct one is weighed the same way even within 1.5 times it, so
a few yards either side of that line do not decide the route. A route the search finds after that is weighed the
same way, and is never more than 1.6 times that limit.</li>
<li>In this comparison a sidewalk longer than a short connector counts as an Avoid road on every ride type. A
sidewalk beside a busy road counts once, as Avoid, on Tandem as on the other calm ride types, not as the road
beside it as well. A footpath beside a busy road that the map does not mark as a sidewalk counts once too, at its
own rating, and is not part of a long run.</li>
<li>On Gravel, Mountain Goat and Mountain Bike the limit is longer by the unpaved distance the route rides (on
Mountain Bike, by what its trail saves when routes are compared: about half a mile for a mile of mountain-bike trail
and a quarter for a mile of unpaved path or track), so a long way round with no dirt or trail is held like any
other.</li>
<li>On Tandem, Cargo Bike with passengers and Novice and Nervous each mile of LTS 4 or Avoid a longer route avoids
counts as those ride types count it when choosing a route (as 8 miles of LTS 3), not as 2, so a shorter route is
not kept for a long run beside fast traffic.</li>
<li><strong>Half steps:</strong> a road at LTS 3.5 counts half as LTS 3 and half as LTS 4 wherever a longer route
is weighed; what a longer route saves of it is set against any LTS 3 it adds, so a route does not go miles round a
road at LTS 3.5 only to ride more plain LTS 3. LTS 4, Avoid roads and very high stress junctions it avoids still
count in full.</li>
<li><strong>Long runs:</strong> each foot past 1 mi [1.6 km] of LTS 3 or worse in one unbroken run, and past 0.25
mi [400 m] of LTS 4 or worse, counts twice, so a longer route can be worth going round one long run where it would
not be for the same length in short pieces. The long-run count for LTS 3 follows the slider: nothing at 70 and
below (a Road Bike or a Group Ride goes out to ride miles of LTS 3 country road), all of it at 80 and up, and a
straight line between; the count for LTS 4 is the same at every setting. A long run of LTS 4 is weighed against a
very high stress junction on the other route, in the same figure, and what a route saves by leaving a long run,
less anything it loses by the mile for it, also pays for the climbing it adds. Where a busier route is kept and it
still has such a run, the route says so in one line, with the run's length. The 1 mi, the 0.25 mi and the twice
are our defaults, not measured.</li>
<li><strong>Trails:</strong> a paved trail or shared-use path (not a sidewalk) counts in this comparison as shorter
than it is by what the ride type's own routing already saves on it against a quiet street: about 0.3 mi for each
mile of trail at 70, a little more at 80, 0.1 at 40, nothing toward the direct end, with "Keep to roads" on, or on
Road Bike, whose own routing prices trails by how they wind and how often they turn. So between two routes as calm
as each other the trail route can be the longer one; a busier route is never kept for its trail. These figures are
the router's own costing, not new numbers.</li>
<li><strong>One more look:</strong> where the router's own longer route is kept and the nearest shorter route found
is half a mile [800 m] or more shorter, the route is planned once more with the longer route's detour left out, and
weighed with the others by the same rule, so a street route between a busy direct road and a long way round is not
missed. Not on Gravel, Mountain Goat or Mountain Bike. The half mile is our default, not measured.</li>
<li><strong>Easy MTB trails:</strong> with Surface set to <strong>Easy MTB trails</strong> (it starts at Paved and
gravel), routes may also use mountain-bike trails rated Green (IMBA 0 or 1 {c(13)}) and unrated ones, timed at no
more than 6.2 mph [10 km/h] there (MTB trails up to Level 2, 3 or 4 any trail up to that level, on Mountain Bike's
map); see <a href="/about/trails.html#easy-mtb">Easy MTB trails</a>.</li>
<li>Private drives and rough unpaved paths are planned round on every ride type
(<a href="#options">Options for any ride type</a>).</li>
</ul>
"""

RT_NOVICE = f"""<h3>Novice and Nervous</h3>
<ul>
<li><strong>Read one level busier:</strong> every road and junction is read one level busier than it is, so LTS 3
is treated as LTS 4, and busy roads are avoided hard.</li>
<li><strong>No distance limit:</strong> there is no limit on how far a route may go round a busy road (owner's
choice: unlike Trailmaxxing, this ride type is for riders who can't accept busier stretches). The calm search keeps
looking for a calmer way for as long as the plan's time allows. A target distance you set still holds it to 1.25
times that.</li>
<li><strong>Heavy traffic as Avoid:</strong> real LTS 4 and 4.5 roads count as Avoid roads do (owner's choice; real
LTS 3 keeps its own price): a way round them is always taken, however much longer, and each time a route turns onto
one and rides it, it pays the same large charge as entering an Avoid road. Nothing is closed: where there is no
other way the road is still used, and flagged. A longer way round a busy road (real LTS 3) is taken only where the
busy road it avoids is worth the extra miles, by the same rule as Trailmaxxing.</li>
<li><strong>The direct route, read too:</strong> where the calm route comes out more than 1.5 times the most direct
one, the direct route is read too, with its walks. It is used where it leaves no heavy-traffic road to ride and the
busy road (LTS 3) the longer route avoids is not worth its extra miles by that same rule. This is not a limit: a
direct route with heavy-traffic road that cannot be walked is never used, however long the calm one is. Where the
direct route is not used, one route between the two is read the same way: the calmest route the ride type finds at a
busier Traffic setting that is no more than 1.5 times the direct one.</li>
<li><strong>Transit offered:</strong> where a route still has to use real LTS 3 or worse, or is more than 1.5 times
the most direct one, RouteMaker offers transit and bikeshare instead. Its Own Bike + transit and Bikeshare + transit
offers also try riding to a station or stop near where the busiest stretch begins, taking the train or bus past it
and riding on; that trip's row says "skips the busy stretch".</li>
<li><strong>Busy stretches flagged:</strong> a busy stretch left on the route is flagged in one line, with the road
and its length; where there is more than one, the line says their length in all and how many there are, and in Plan
a tap lists each by its road, the worst first (a stretch with more than a block, 260 ft [80 m], of heavy traffic
before any busy road without, however long).</li>
<li><strong>Walk the bike:</strong> where a route still rides a road rated LTS 4 or worse for up to about 0.5 mi
[800 m] and a sidewalk or path runs beside it, the directions say to walk your bike on the sidewalk there, the ride
says so ahead, the walk is drawn on the map, and the route's time counts it at walking pace. A busy stretch and the
next one less than a block on are walked as one. A stretch ridden along the busy road itself counts from about 80 ft
[25 m]; a shorter one, or one that only crosses the road, is a crossing. The 80 ft is our default, not measured.</li>
<li><strong>Where no walk can be made</strong>, the plan looks once for a way round that stretch and takes it where it
rides at least a block less of such road and is no worse otherwise. A busier crossing on the way round counts
against the busy road it takes off, at twice that road's weight plus, for each stretch no longer ridden, the charge
for entering an Avoid road. No junction rules a way round out by itself: a very high stress junction it adds counts
for what such a junction costs on this ride (about 25 minutes of quiet riding; owner's choice, from a range of 20 to
30), and an Avoid-rated one for its 30 minutes, each against that same charge. A way round a very high stress
crossing that is looked for after this is not taken where, after its own walks, it leaves more such road to ride.
Where there is no way round, a road with no sidewalk is still ridden.</li>
<li><strong>Steep grades:</strong> grades past 5%, uphill or downhill, are marked on the map and avoided where they
can be, as on Mass Ride (<a href="/about/routing.html#steep">Steep grades</a>).</li>
</ul>
"""

RT_EBIKE_CARGO = """<h3>E-bike</h3>
<p>Leaves out ways mapped as closed to e-bikes, starts the Hills slider at 12%, so a more direct route over a hill wins where it is quicker, and
times trips at an assisted 15 mph [24 km/h]. Descents past 5% are marked on the map, not avoided
(<a href="/about/routing.html#steep">Steep grades</a>).</p>
<h3>Cargo Bike</h3>
<ul>
<li><strong>Junctions:</strong> at a divided road that no signal holds, it gets no credit for the median: a long bike
does not fit the island, so the crossing counts in full (see <a href="/about/routing.html#junctions">Junctions</a>).</li>
<li><strong>Grades:</strong> gentle grades; grades past 5%, uphill or downhill, are marked on the map, not avoided
(<a href="/about/routing.html#steep">Steep grades</a>).</li>
<li><strong>Gates:</strong> few gates or barriers (each counts about 15 minutes when choosing a route, though only
30 seconds of it shows in the time; from the next map update a plain, open gate not mapped narrower than 4.9 ft [1.5 m] costs nothing), and stronger avoidance of rough surfaces. It plans round stiles, kissing gates, turnstiles, steps and gaps too
narrow to pass, and marks them on the map, once the list of barriers is filled in
(<a href="/about/routing.html#barriers">Barriers</a>).</li>
<li><strong>Load:</strong> choose carrying cargo or with passengers; passengers start the slider at 80 and count
LTS 2 streets a little, so routes lean toward LTS 1. Electric assist switches to the e-bike map and a faster pace,
but hills still count: a loaded cargo bike's motor rarely makes a climb easy. With a strong motor, move the hills
slider toward Fastest yourself.</li>
<li><strong>Waits and turns:</strong> when it chooses between routes, a wait at a junction counts twice, and so do a
sharp turn's extra and the time lost braking for a turn, because a heavy bike swings wide and is slow back to speed
(our defaults, unmeasured); the time shown is still the real wait.</li>
</ul>
"""

RT_ADVENTURE_PLAIN = f"""<h2 id="adventure">Adventure ride types</h2>
<p>For riding for its own sake:</p>
<ul>
<li><strong>Fast:</strong> the most direct route, taking some busy road to save time.</li>
<li><strong>Road Bike:</strong> pavement only where it can, with fewer turns.</li>
<li><strong>Tandem:</strong> a bike built for two: calm roads, few gates and gentle descents.</li>
<li><strong>Trailmaxxing:</strong> the calmest route, aimed at your target distance.</li>
<li><strong>Gravel, Mountain Goat and Mountain Bike:</strong> off the pavement, seeking climbs, or on mountain-bike
trails.</li>
</ul>
{fig_fast()}
"""

RT_FAST = f"""<h3>Fast</h3>
<p>As direct as possible: the most direct route, with some reduction for busy road (owner's choice). The slider
starts at 10, so a mile of LTS 4 costs only about 2 calm miles. The slider still shows 10.</p>
<ul>
<li><strong>A second plan at 0:</strong> left at 10, the ride is planned a second time at 0, the most direct end.
That route is used where the time it saves door to door, riding and waits together, is worth the busy road it adds,
by the table below. So a few busy blocks are ridden to save a few minutes, and a route that is mostly one long
arterial is not.</li>
</ul>
<div class="table-wrap" tabindex="0" role="region" aria-label="What Fast's more direct route must save">
<table>
<caption>What Fast's more direct route must save (our defaults, not measured)</caption>
<thead><tr><th scope="col">Rule</th><th scope="col">Value</th></tr></thead>
<tbody>
<tr><th scope="row">Always</th><td>At least 1 minute saved</td></tr>
<tr><th scope="row">Each unbroken busy stretch added</th><td>4 minutes for the first mile, 6 for the second, 8 for each mile after [2.5, 3.7 and 5 minutes per km]</td></tr>
<tr><th scope="row">Free</th><td>The first quarter mile [0.4 km] in all</td></tr>
<tr><th scope="row">LTS 4.5</th><td>Counts a quarter more than LTS 4</td></tr>
<tr><th scope="row">Avoid</th><td>Counts half more than LTS 4, and the route never adds over a quarter mile of Avoid</td></tr>
<tr><th scope="row">LTS 4 sidewalk in a run over 330 ft [100 m]</th><td>Counts as Avoid in the time asked, not in the quarter-mile cap</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>Sidewalks:</strong> a sidewalk rated LTS 4, in a stretch of sidewalk longer than 330 ft [100 m], counts as
Avoid here, as it does when Fast ranks routes: it is charged in the time a route must save, half more than the road
beside it. It is not in the quarter mile, which is for Avoid roads, so a route that saves the time is not refused for
a sidewalk the rider would leave for the road. Where a route used has more than a quarter mile [0.4 km] of such
sidewalk, the same route is planned once more with that sidewalk left out, so it rides the road beside it, and
whichever saves more beyond what its busy road costs is kept.</li>
<li><strong>Side paths:</strong> the time saved counts the crossings along a side path each route leaves too (see
<a href="/about/routing.html#junction-time">Routing</a>), so a road beside a side path broken by driveways can win.</li>
<li><strong>Halfway:</strong> a route halfway between the most direct one and Fast's own is weighed the same way,
where the most direct route is not used and where it is used only by paying for busy road; of two that pass, the
one that saves more beyond what its busy road costs is used.</li>
<li><strong>Ice:</strong> on a plan for ice, the more direct route's extra ice cost comes off the time it saves; a
descent of 8% or more is in that cost, by its grade and by how likely the ice is, and does not rule the route out by
itself.</li>
<li><strong>Very high stress junctions:</strong> a way round one is kept on Fast only where it adds no more than a
minute, or 3% of the trip, and on every ride type, up to 80 on the slider, only where it adds no more than 330 ft
[100 m] of LTS 4 (our defaults). The stress-averse ride types (Trailmaxxing and those like it) keep their own rule
instead: LTS 4 only in trade for such a junction.</li>
<li>A moved slider, Go's quick first route and a followed line are planned once.</li>
<li><strong>Winding trails:</strong> where the route rides 0.25 mi [400 m] or more of winding trail (our default),
that trail counts as an LTS 3 street, as on Road Bike. A winding trail bends through a total of 40 degrees or more
per 330 ft [100 m]. The route is then planned once more without it, and the better of the two is kept. The way round
may add a short stretch of LTS 4 road, up to a twentieth of the winding trail it takes off the route (our default,
not measured), and never an Avoid road. Where the way round every winding trail on the route is refused, the
longest winding stretch is planned round once more by itself.</li>
<li><strong>Waits and turns:</strong> a wait at a junction counts as the real seconds it is, and each change of
street 15 seconds, as on Default, plus the time lost braking for it, so a fast ride is chosen as close to real time
as it can be (owner's choice) (<a href="/about/routing.html#route-time">How a route's time is worked out</a>).</li>
</ul>
"""

RT_ROAD = """<h3>Road Bike</h3>
<p>For a road bike: keeps off gravel, dirt and winding trails where there is a paved way round, makes fewer turns,
and times the ride at a road bike's pace, 15.5 mph [25 km/h]. The traffic slider starts at 40, Balanced, and the
hills slider in the middle.</p>
<ul>
<li><strong>Its own map:</strong> gravel, fine gravel and compacted surfaces cost a road bike about seventeen times a
paved path, and a trail that bends through a total of 40 degrees or more per 330 ft [100 m], such as Sligo Creek
Trail's bending stretches, costs as much as an LTS 3 street on that map, and half a level more (LTS 3.5, our
default) when the route is chosen.</li>
<li><strong>Winding trails:</strong> where the route rides 0.25 mi [400 m] or more of winding trail it is planned
once more without it, so a road bike takes the LTS 3 street beside a winding trail, and may add LTS 4 road up to a
twentieth of the winding trail taken off, as on Fast. Its search for calm trails leaves winding trails out too.</li>
<li><strong>Unknown surfaces:</strong> a service road, driveway or track of 0.2 mi [320 m] or more whose surface the
map does not know costs a road bike three times a paved one, as packed gravel does on other maps. So does every
stretch the map knows is unpaved, on whichever map the route was planned (Road Bike's own map is not always
available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and the
better of the two kept. Where the route still rides such a road of unknown surface, its directions say "surface not
mapped".</li>
<li><strong>Turns and waits:</strong> each change of street costs 30 seconds, as on Group Ride and Tandem, and a
sharp turn's extra and the time lost braking for a turn count three times over (our default, unmeasured). When it
chooses between routes, a wait at a junction, such as a signal or stop sign, counts three times over, at most five
times the wait at a red (owner's choice); the time shown is still the real wait.</li>
<li><strong>Weekends:</strong> From the next map update, at the weekend it rides Beach Drive and the other parkways closed to cars as
paths; when that weekend map is down, Plan says "There is no weekend road bike map right now, so this route counts
parkways like Beach Drive as roads with cars."</li>
<li><strong>Keep to roads:</strong> with "Keep to roads, not trails" on it plans on the roads-only map, where gravel
counts as compacted gravel, as on other ride types.</li>
<li>It replaces the Avoid gravel box: an older link with that box ticked on Default, Fast, Gravel or Mountain Goat
opens as Road Bike. On Novice and Nervous or Trailmaxxing it keeps its own ride type and drops the box.</li>
</ul>
"""

RT_TANDEM = """<h3>Tandem</h3>
<p>For a bicycle built for two. The rider behind does not steer, so the traffic slider starts at 80, as for Cargo
Bike with passengers, and LTS 2 streets count a little, so routes lean toward LTS 1. Times are at a tandem's pace,
13 mph [21 km/h] on the flat.</p>
<ul>
<li><strong>Junctions:</strong> at a divided road that no signal holds, it gets no credit for the median: a long bike
does not fit the island, so the crossing counts in full (see <a href="/about/routing.html#junctions">Junctions</a>).</li>
<li><strong>Grades:</strong> two riders are quick on the flat and slow up a climb, so the hills slider starts at 5%,
as on Group Ride, and descents steeper than 5% cost too, with two riders' weight on one set of brakes. Grades past
5%, uphill or downhill, are marked on the map, not avoided, as on Cargo Bike
(<a href="/about/routing.html#steep">Steep grades</a>).</li>
<li><strong>Gates:</strong> a tandem is long and cannot thread a narrow gap, so a gate, cycle barrier or narrow bollard
counts about 15 minutes when RouteMaker chooses a route, though only 30 seconds of it shows in the time, and its
routes keep out of them where there is another way. From the next map update a plain, open gate
not mapped narrower than 4.9 ft [1.5 m] costs nothing, so a tandem route can use a trail with one. Like Cargo Bike,
it plans round stiles, kissing gates, turnstiles, steps and gaps too narrow to pass, and marks them on the map, once
the list of barriers is filled in (<a href="/about/routing.html#barriers">Barriers</a>).</li>
<li><strong>Turns, surfaces and waits:</strong> each change of street costs 30 seconds, as on Road Bike, because a
long bike swings wide at every corner. Rough surfaces cost as much as on Cargo Bike. When it chooses between routes,
a wait at a junction counts twice, because both riders stop and start together, and a sharp turn's extra and the
time lost braking for a turn count twice (our default, unmeasured); the time shown is still the real wait.</li>
</ul>
"""

RT_TRAIL_OFFROAD = f"""<h3>Trailmaxxing</h3>
<ul>
<li>The calmest route, aimed at your target distance: paths, protected lanes and quiet streets, with busy streets only
where there is no other way. It finds the least stressful route, not the most trail, so it may add miles.</li>
<li><strong>Distance:</strong> with a target distance it aims at or under it and goes over only where the extra miles
buy a real cut in stress, never past 1.6 times the target (owner's choice): the limit is measured from the distance
you mean to ride, so a long ride between two near points is not held to the direct route. With no target it stays
within 1.6 times the router's quickest route (and at least 1 mi [1.6 km] more).</li>
<li><strong>Long trips:</strong> on a trip over about 19 mi [30 km], the later, longer look first tries a few calm
corridors through the trip's middle, such as long trails, and Plan lists any other corridor that works to choose
from (<a href="/about/architecture.html">Architecture</a>).</li>
<li><strong>Busy road left:</strong> where the route still rides more than 330 ft [100 m] of heavy-traffic road (LTS
4 or Avoid) that it could not get round, it is flagged in one line with the warnings, naming the road and its length
(the 330 ft is our default, not measured).</li>
<li>Surface set to Easy MTB trails lets it use Green and unrated mountain-bike trails too, as on Default, and MTB
trails up to Level 2, 3 or 4 harder ones.</li>
<li><strong>Waits:</strong> when it chooses between routes, a wait at a junction counts twice, because on a pleasure
ride the time is better spent riding than waiting at a light (owner's choice; the 2 is our default, unmeasured); the
time shown is still the real wait.</li>
</ul>
<h3>Gravel</h3>
<p>Unpaved roads and trails cost nothing extra. It does not yet seek them out. It rides mountain-bike trails rated
Green (IMBA 0 or 1 {c(13)}) and unrated ones, which are mostly natural-surface trails within a gravel bike's range,
at the same cost as a gravel path; harder trails stay Mountain Bike's. A stretch that is mostly on one reads
"natural-surface trail" in the directions, on every ride type but Mountain Bike. A wait at a junction counts twice
when it chooses between routes, as on Trailmaxxing.</p>
<h3>Mountain Goat</h3>
<p>Looks for climbs: among a few alternative routes up to half again as long, picks the one that adds the most
sustained climbing for its extra miles, turns, waits and busy roads, or the direct route where none adds enough.
Climbs are categorized by length times grade, on elevation from the USGS 3D Elevation Program {c(10)}: Strava's
Category 4 to Hors Catégorie {c(9)}, plus a Category 5 of our own for smaller climbs (a score over 4,000, owner's
choice). A wait at a junction counts twice when it chooses between routes, as on Trailmaxxing.</p>
<h3>Mountain Bike</h3>
<p>Seeks mountain-bike trails up to the level you choose (1 to 4 on the OpenStreetMap IMBA scale {c(13)}, default 2;
unrated trails count as 2), joined by calm roads: LTS 2 freely, LTS 3 only for gaps under 0.5 mi [0.8 km]. A trail
mile counts as half a road mile, or 0.4 at your preferred level. It plans a loop from your start unless you turn the
loop off, never uses trails closed to bikes or mapped closed when wet, and links to MORE's trail conditions {c(7)}. A
wait at a junction counts twice when it chooses between routes, as on Trailmaxxing.</p>
<p>Mountain Bike, Mountain Goat and Gravel each work differently from the road ride types: {_MTB_LINK} explains
how.</p>
"""

RT_GROUP = f"""<h2 id="group">Group ride types</h2>
<p>For riding together:</p>
<ul>
<li><strong>Group Ride:</strong> a group riding with traffic, on quiet roads with few turns.</li>
<li><strong>Mass Ride:</strong> a large group, hundreds of riders, that takes the whole lane.</li>
</ul>
<details class="more"><summary>More: Group ride types</summary>
<div class="more-body">

<h3>Group Ride</h3>
<ul>
<li><strong>Turns and waits:</strong> each change of street counts 30 seconds when choosing a route, against 15 on
Default. A wait at a junction counts twice when it chooses between routes, because a red light splits the group,
which then waits to regroup (our default, unmeasured).</li>
<li><strong>Avoid junctions:</strong> like Mass Ride, it skips a junction rated Avoid where a way round adds no new
LTS 4 or Avoid road and is at most 1 mi [1.6 km] or 25% longer, whichever is more (our default, not measured).</li>
<li><strong>Shared paths and dirt:</strong> winding trails count as an LTS 3 street, as on Fast (see Fast for the 0.25
mi [400 m] minimum and the one re-plan). On Group Ride so does every path shared with people on foot and every
unpaved stretch: a group riding two abreast does not fit a shared path, so the route moves to a road where one is no
busier than LTS 3. A street cycletrack, a bike way beside a road that people on foot do not share, keeps its own
rating. An unpaved stretch counts more than an LTS 3 street: half the step from LTS 3 to LTS 4 more, and a rough one
the whole step, since road tires do not fit dirt (our defaults, not measured).</li>
<li><strong>The road route, asked too:</strong> beside its first ask it also asks for the route that keeps to roads
(as Keep to roads, not trails plans it, at your own Traffic slider position even where the route was fitted at a
busier one) and takes it by the same rules. It may add a short stretch of LTS 4 road, up to a tenth of the path and
unpaved distance it takes off the route (our default, not measured), and never an Avoid road. A road at LTS 3.5 is
not counted as LTS 4 in that trade; it is weighed with the rest of the route.</li>
<li>Where the first way round still rides over half of those paths and unpaved stretches it is asked once more from
there, and where it cannot leave every path it is asked once more to leave the unpaved ones. Where the first way
round is taken and still rides 0.25 mi [400 m] or more of unpaved way, the second ask is for that unpaved way first.
Where an earlier step had already changed the route, the way round is checked against that route with its paths and
unpaved stretches counted at these same prices, not as calm trail (Road Bike and Fast: its winding trails). Turns
count in that choice too.</li>
<li>The map has no path widths, so wide and narrow paths count alike. With a dirt surface turned on, unpaved
stretches are not counted.</li>
</ul>
<h3>Mass Ride</h3>
<p>A large group taking the roadway, such as a bike party: roads only, no trails, no bike-lane preference, never
against a one-way street's traffic, few turns, at a parade pace of 6 mph [9.7 km/h]. No loops. The slider is locked
at 0, because a group of hundreds controls its lane. Its map shows how many riders a minute each road can carry
instead of traffic stress, for a ride of 100 to 2,000 riders {c(8)}, along with notes on federal land and reviewed
hazard reports. It works inside DC only, as DC is the only place with measured lane widths to work out that capacity
from; for a point outside DC, the app offers Group Ride with trails off. Its method is unlike any other ride type's:
<a href="/about/mass-ride.html">Mass Ride</a> explains it.</p>

</div></details>
"""

RT_OPTIONS = f"""<h2 id="options">Options for any ride type</h2>
<p>Two sliders and a few switches work on any ride type: how much traffic you accept, how you feel about hills, and
whether to keep to roads.</p>
{fig_notches()}
<details class="more"><summary>More: Options for any ride type</summary>
<div class="more-body">

<ul>
<li><strong>Traffic slider:</strong> named notches from Traffic tolerant (10) through Direct (25), Balanced (40),
Prefers quiet (70), Low-stress (80) and Calm (90) to Calm at any cost (100), the right end's label.</li>
<li><strong>Hills slider:</strong> the steepest grade you can climb for several minutes in your lowest gears without
labored breathing, that is, while you could still talk (the talk test {c(14)}), 1% to 15%. Every climb counts as the
time it takes, and grades past yours count for more. Mountain Goat alone keeps its right half to seek climbs. A
route never gets busier just because you set a lower grade.</li>
<li><strong>Keep to roads, not trails</strong> uses the roads-only map.</li>
<li><strong>Weekend rides</strong> treat roads closed to cars at weekends, such as Beach Drive, as paths. The
weekend is Saturday and Sunday by day, until 6 PM on Sunday (the app's own window); a weekday federal holiday plans
as Weekday off-hours. Road Bike does this on its own map from the next map update. A weekend Gravel, Mountain Goat, Mountain Bike, Easy
MTB trails or e-bike ride near such a road is planned both ways, and the better route is kept.</li>
<li><strong>Go's route choice</strong> draws up to two more routes beside yours, on ride types other than the
transit and walking ones, Run, Rebalance Ride and Mass Ride: <strong>More direct</strong>, up to two notches more
tolerant of traffic, shown only when it saves at least a minute, and <strong>Calmer</strong>, planned at the top of
the traffic slider, shown only when it takes at least 250 ft [80 m] off busy riding. Fast offers no Calmer. In Go,
press an option above Start ride, such as <strong>Calmer</strong> or <strong>Less waiting</strong>, to ride it at
once; each shows what it changes, such as "−0.9 mi busy, +3 min". Or press its line on the map to choose it; your
own setting stays as it was.</li>
</ul>
<h3>Private drives and rough paths</h3>
<ul>
<li><strong>Private drives:</strong> on every ride type, a driveway or an unnamed service road ridden from end to end
for 0.2 mi [320 m] or more, with none of your points on it, is treated as a private drive, closed where a way round
exists. The route is planned once more without it, and a way round that rides no such drive is ridden even where it
is busier, slower or longer (the answer says how much), up to the ride's own distance limit; where the way round
only moves to the next drive along, the route is planned once more without both. Only where neither finds a way
without one is the drive ridden, at 10 minutes more, as a school's grounds cost, and the answer says so. No way round
anything else adds one. A climb search does not add one. A loop's way back that adds one is not ridden, not even to
avoid an out-and-back: the way back is planned once more without it, and where that finds none, the route comes back
by a way without it, even if that is the way it went.</li>
<li><strong>Rough paths:</strong> on every ride type but Gravel, Mountain Bike and Mountain Goat, and unless Surface
is set to Easy MTB trails or harder, a rough unpaved path (dirt, grass and the like) counts as about LTS 2.5; where a
route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and the better kept. The way
round is also kept where it avoids as much busy road and rough path as it adds in miles, a very high stress junction
counted once at the weight the longer-route comparison gives it.</li>
<li><strong>Any unpaved path, at speed:</strong> a ride planned faster than 12.4 mph [20 km/h] (E-bike, Tandem, or
your own speed set above it) or on a bike that minds its surface (Fast, Cargo Bike, Tandem, Bikeshare, or All paved
on) also counts each stretch of unpaved path the map knows of, gravel included, as twice its length, and plans once
more without it from 0.25 mi [400 m]. The 12.4 mph is the router's own pace for a gravel bike.</li>
<li>A way round any of these is kept only where the route then rides less of what it was planned round, by 0.25 mi
[400 m] or by half; where the first way round only moves to the next such stretch, the route is planned once more
without both. A longer way round must also be worth its extra miles, as every longer route must: the busy road it
avoids weighed against the distance it adds, the 10 minutes of a private drive counting as about that much riding
already paid for.</li>
<li>The 0.2 mi, the 0.25 mi, LTS 2.5, the twice and the half are our defaults, not measured.</li>
</ul>

</div></details>
"""


def _rt_sources() -> list[tuple[str, str, int]]:
    """Sources 8 and 9 split, so each number names one source; new sources from 10."""
    strava = sources.REGISTRY["strava_climbs"]
    flow = sources.cite("rm_flow_calibration")
    new = [
        ("usgs_3dep", 10), ("mekuria", 11), ("broach", 12), ("osm_mtb_imba", 13), ("ace_talk", 14),
        ("rm_mcp_server", 15),
    ]
    items = "".join(f'\n  <li id="ref-{n}">{sources.cite(k)}</li>' for k, n in new)
    return [
        (re.compile(r'  <li id="ref-8">.*?</li>', re.S), f'  <li id="ref-8">{flow}</li>', 1),
        (re.compile(r'  <li id="ref-9">.*?</li>', re.S),
         f'  <li id="ref-9">{strava.author}. <a href="{strava.url}">{strava.title}</a></li>{items}', 1),
    ]


def _ride_types(html: str) -> str:
    fig_transit = re.search(r'<figure id="fig-transit".*?</figure>', html, re.S).group(0)
    old_bt = _between(html, '<h2 id="bike-transit">', '<h2 id="walk">')
    transit_list = re.search(r"<ul>\n<li>Systems:.*?</ul>", old_bt, re.S).group(0)
    transit_list = _sub(transit_list, [
        ("ride up to\n5 mi [8 km] to a station, or up to a third of the whole ride on a longer trip.",
         "ride up to\n5 mi [8 km] to a station, or up to a third of the whole ride on a longer trip. These limits are our"
         " defaults, not measured.", 1),
        ("A train or bus more than an hour off is not offered,", "A train or bus more than an hour off (our default) is"
         " not offered,", 1),
        ("as if it took 15 minutes longer,", "as if it took 15 minutes longer (owner's choice),", 1),
        ("a delay of 3 minutes or\nmore is said with the new arrival time.",
         "a delay of 3 minutes or\nmore is said with the new arrival time. The 2 and 3 minutes are our defaults, not"
         " measured.", 1),
        ("is walked too, not ridden as a bike path, and is no longer drawn as one:",
         "is walked too, not ridden or drawn as a bike path:", 1),
    ])
    bt = RT_BIKE_TRANSIT.replace("{FIG_TRANSIT}", fig_transit).replace("{TRANSIT_LIST}", transit_list)
    html = _replace(html, '<h2 id="bike-transit">', '<h2 id="walk">', bt)
    html = _replace(html, '<h2 id="walk">', '<h2 id="run">', RT_WALK)
    html = _replace(html, '<h2 id="run">', '<h2 id="costs">', RT_RUN)
    # How much a busy road costs: the caption in plain words, and the weights in the box.
    html = _sub(html, [(re.compile(r"<figcaption>Stress-averse and not-in-control.*?</figcaption>", re.S),
                        RT_COSTS_CAPTION, 1)])
    costs = _between(html, '<h2 id="costs">', '<h2 id="transportation">')
    box = re.search(r'<details class="more"><summary>More: How much a busy road costs.*?</details>\n', costs, re.S)
    html = html.replace(costs, costs.replace(box.group(0), RT_COSTS_BOX), 1)
    # Transportation: a plain line for each ride type, the detour figure, the rules as lists.
    trans = (RT_TRANSPORTATION_PLAIN + '<details class="more"><summary>More: Transportation ride types</summary>\n'
             '<div class="more-body">\n\n' + RT_DEFAULT + RT_NOVICE + RT_EBIKE_CARGO + "\n</div></details>\n")
    html = _replace(html, '<h2 id="transportation">', '<h2 id="transit">', trans)
    adv = (RT_ADVENTURE_PLAIN + '<details class="more"><summary>More: Adventure ride types</summary>\n'
           '<div class="more-body">\n\n' + RT_FAST + RT_ROAD + RT_TANDEM + RT_TRAIL_OFFROAD + "\n</div></details>\n")
    html = _replace(html, '<h2 id="adventure">', '<h2 id="group">', adv)
    html = _replace(html, '<h2 id="group">', '<h2 id="options">', RT_GROUP)
    html = _replace(html, '<h2 id="options">', '<h2 id="sources">', RT_OPTIONS)
    return _sub(html, PATCHES["ride-types"] + _rt_sources())


# ---- mass-ride page -----------------------------------------------------------------------------

MR_FOR = """<h2 id="for">What Mass Ride is for</h2>
<p>Mass Ride is for rides of about 100 to 2,000 people at a slow, social pace, such as Critical Mass and DC Bike
Party. The group stays together. Volunteers called <strong>corkers</strong> hold cross traffic at busy junctions
until the last rider has passed.</p>
<details class="more"><summary>More: What Mass Ride is for</summary>
<div class="more-body">

<p>If the light is red when the front arrives, the ride usually stops. Once the front goes through on green, the
whole group follows, even after the light changes.</p>
"""

MR_PAPER = f"""<h2 id="paper">What our research found</h2>
<p>Mass Ride is built on RouteMaker's own white paper, <em>Group Riding Flow and Mass Ride Planning</em> (October
2026) {c(1)}. The paper is not published, so it cannot be linked. Its figures, checked against published studies,
are in a file you can read {c(2)}.</p>
<details class="more"><summary>More: What our research found</summary>
<div class="more-body">

<ul>
<li>A mass ride is governed by the narrowest point on the route and the number of crossings the group
must hold, not by the stress of single streets.</li>
<li>Controlled experiments give a capacity for narrow paths and a drop in capacity once a queue forms {c(14)}, and a
range of densities where flow holds steady {c(12)}.</li>
<li>Arithmetic on relaxed group spacing gives roughly 50 to 120 riders a minute per 11 ft [3.4 m] lane at
6 to 8 mph.</li>
<li>Our video counts of DC rides show more riders a minute, and tighter packing, than that
relaxed spacing {c(3)}. They are indicative only.</li>
<li>No peer-reviewed study of corking, group cohesion or how fast a mass ride clears a crossing was found.
The only published marshal ratio is one leader per 29 riders, the leader included {c(23)}.</li>
</ul>
<p>The paper grades every figure, and this page keeps those grades:</p>
<ul>
<li><strong>PRIMARY:</strong> read in the source itself (literature).</li>
<li><strong>SECONDARY:</strong> from a summary or a third-party document (literature, at second hand).</li>
<li><strong>DERIVED:</strong> arithmetic on published figures.</li>
<li><strong>JUDGMENT:</strong> a recommendation with no direct source, like our defaults elsewhere.</li>
</ul>
<p>The app was built from the paper. It uses our counts in place of the paper's relaxed spacing, so some of its
figures differ. Each section below says what the paper found, then what the app does.</p>

</div></details>
"""

MR_FLOW_PLAIN = """<h2 id="flow">Flow capacity</h2>
<p>A road's carrying capacity is how many riders pass a point each minute. A lane 11 ft [3.35 m] wide carries
about 100 riders a minute; two lanes about 200.</p>
"""

MR_LENGTH_PLAIN = """<h2 id="length">Density and group length</h2>
<p>A bigger group, or a narrower road, makes a longer group, and a longer group holds each crossing longer. On two
lanes, 500 riders are about 1,560 ft [475 m] long.</p>
"""

MR_PELOTON_PLAIN = f"""<h2 id="peloton">How a big group behaves</h2>
<p>Little is known about how a big group stays together. Models of racing pelotons suggest a slow group is loose
and gappy, not single file {c(21)}. Our videos agree: packing followed speed more than turnout {c(3)}.</p>
<details class="more"><summary>More: How a big group behaves</summary>
<div class="more-body">

<p>In the peloton models, groups putting out little power stay loose rather than stretching into single file: the
state of a social mass ride, where spreading and gaps are the problem {c(21)}. In our videos the slowest pack was
the densest {c(3)}.</p>
"""

MR_CLEARANCE_PLAIN = """<h2 id="clearance">Crossing clearance</h2>
<p>A crossing stays held until the last rider is through: about 2 minutes for 200 riders on one lane, about 10 for
1,000. That is several light cycles, which is why big rides cork.</p>
"""

MR_CLEARANCE_BOX_LEAD = """<p>The time to clear a crossing is the riders divided by the flow. The paper, at its central 90 riders a
minute on one lane, gets about 2, 6 and 11 minutes for 200, 500 and 1,000 riders, and 8 to 19 minutes for 1,000
riders across its whole one-lane range (DERIVED).</p>
"""

MR_VIDEO_PLAIN = f"""<h2 id="video">Our video counts</h2>
<p>We counted riders in three DC Bike Party clips {c(3)}. The counts of riders passing a point are the reliable
part. Speeds and densities were read from the same clips at turns, so they are rougher. Treat every figure as about
±25%.</p>
<details class="more"><summary>More: Our video counts</summary>
<div class="more-body">

<p>Two clips were filmed from curb level and one from a mast about 10 ft [3 m] up. They were filmed to count riders;
the speeds and densities reuse the same video, taken where the pack slowed for a turn, on different evenings and in
different places.</p>
"""

MR_ROUTING_PLAIN = f"""<h2 id="routing">How the routing differs</h2>
<p>Mass Ride keeps to roads, never rides against traffic, avoids hills and turns, and judges each road by how many
riders it carries for your ride size, not by how busy it is {c(4, 6)}.</p>
{fig_need()}
"""

MR_WIDTH_PLAIN = f"""<h2 id="width">Usable width</h2>
<p>Only the road on the ride's own side counts: its travel lanes, and a painted bike lane outside the door zone.
Parked cars, protected bike lanes and the oncoming lanes do not {c(4)}.</p>
"""

MR_CHARTS_PLAIN = f"""<h2 id="charts">The three route charts</h2>
<p>A planned Mass Ride shows three charts on one distance axis: riders per minute, corkers needed, and elevation.
Moving along one chart moves the others and the marker on the map {c(5)}.</p>
"""

MR_HILLS_PLAIN = f"""<h2 id="hills">Hills</h2>
<p>Hills slow a group, so a road carries fewer riders a minute on a climb, and a little fewer on a steep descent
{c(4)}.</p>
"""

MR_CHECK_PLAIN = f"""<h2 id="check">The literature check</h2>
<p>After the app was built, each of its constants was checked against published bicycle flow studies {c(2)}. They
all study everyday traffic, not mass rides, and their capacities vary about threefold. So they show whether a figure
is plausible, not its exact value.</p>
"""


def _mass_ride(html: str) -> str:
    # What Mass Ride is for: a short plain paragraph; the red-light detail into the box.
    html = _sub(html, [(re.compile(r'<h2 id="for">.*?<div class="more-body">\n\n', re.S), MR_FOR, 1)])
    html = _replace(html, '<h2 id="paper">', '<h2 id="flow">', MR_PAPER)
    html = _sub(html, [
        ('<h2 id="flow">Flow capacity</h2>\n', MR_FLOW_PLAIN, 1),
        ('<h2 id="length">Density and group length</h2>\n', MR_LENGTH_PLAIN, 1),
        (re.compile(r'<h2 id="peloton">.*?<div class="more-body">\n\n', re.S), MR_PELOTON_PLAIN, 1),
        (re.compile(r'<h2 id="clearance">.*?</p>\n', re.S), MR_CLEARANCE_PLAIN, 1),
        ('<p>The app uses the same rule with its own flow.',
         MR_CLEARANCE_BOX_LEAD + '<p>The app uses the same rule with its own flow.', 1),
        (re.compile(r'<h2 id="video">.*?<div class="more-body">\n\n', re.S), MR_VIDEO_PLAIN, 1),
        (re.compile(r'<h2 id="routing">.*?</p>\n', re.S), MR_ROUTING_PLAIN, 1),
        (re.compile(r'<h2 id="width">.*?</p>\n', re.S), MR_WIDTH_PLAIN, 1),
        (re.compile(r'<h2 id="charts">.*?</p>\n', re.S), MR_CHARTS_PLAIN, 1),
        (re.compile(r'<h2 id="hills">.*?</p>\n', re.S), MR_HILLS_PLAIN, 1),
        (re.compile(r'<h2 id="check">.*?</p>\n', re.S), MR_CHECK_PLAIN, 1),
    ])
    # The corker figure, after the section's plain paragraph.
    corkers = _between(html, '<h2 id="corkers">', '<details class="more"><summary>More: Corking')
    html = html.replace(corkers, corkers + fig_corkers() + "\n", 1)
    return _sub(html, PATCHES["mass-ride"] + _mr_sources())


def _mr_sources() -> list[tuple[str, str, int]]:
    return [(re.compile(r'(  <li id="ref-25">.*?</li>)', re.S),
             r'\1' + f'\n  <li id="ref-26">{sources.cite("cfr36_796")}</li>', 1)]


# ---- the smaller fixes --------------------------------------------------------------------------

PATCHES: dict[str, list[tuple]] = {
    "ride-types": [
        ("""ratings</a>.</p>
""", f"""ratings</a>.</p>
<p>Roads are rated for Level of Traffic Stress (LTS), from 1, calm enough for most children, to 4, busy fast
traffic {c(11)}.</p>
""", 1),
        ("<li>Go shows the four most common first: Default, Novice and Nervous, Bikeshare, and Own Bike +\ntransit.</li>",
         "<li>Go lists your favorites first, then the four most common: Default, Novice and Nervous, Bikeshare, and Own"
         " Bike +\ntransit.</li>", 1),
        ("in the\nride settings under the Hills slider, puts", "in the\nride settings under Advanced, puts", 1),
        ("The Hills column is the grade the Hills slider starts at: the steepest you climb\ncomfortably",
         "The Hills column is the grade the Hills slider starts at (our defaults, not measured): the steepest you"
         " climb\ncomfortably", 1),
    ],
    "mass-ride": [
        ("""<p class="lead">Mass Ride is RouteMaker's ride type for a big group ride, such as a Critical Mass or
a DC Bike Party. A group of hundreds takes a whole lane, so it plans in a different way from every
other ride type. The question is not "how stressful is this road?" but "how many riders can this road
carry each minute, and how long will the group hold each crossing?"</p>""",
         """<p class="lead">Mass Ride plans for a big group ride, such as a Critical Mass or a DC Bike Party. A group of
hundreds takes a whole lane, so the question is not how stressful a road is, but how many riders it carries each
minute and how long the group holds each crossing.</p>""", 1),
        ("""<li>During the ride, More can show <strong>Flow</strong> and <strong>Corkers</strong> graphs of the next 2 mi
[3.2 km], beside the stress ribbon and the Elevation graph""",
         """<li>During a ride, the app can also chart riders per minute and corkers for the next 2 mi
[3.2 km]""", 1),
        ("The model rests on the owner's video\ncounts", "The model rests on our video\ncounts", 1),
        ('<li><a href="#video">The owner\'s video counts</a></li>', '<li><a href="#video">Our video counts</a></li>', 1),
        ("as the owner measured it on video at a turn.", "as we measured it on video at a turn.", 1),
        ("The owner&#x27;s video counts of three DC Bike Party clips", "Our video counts of three DC Bike Party clips", 1),
        ("<caption>The owner's video counts of three", "<caption>Our video counts of three", 1),
        ("the owner's estimate, not a measurement.", "our estimate, not a measurement.", 1),
        ("6 to 8 mph, is the owner's experience.", "6 to 8 mph, is our riding experience.", 1),
        ("(JUDGEMENT). The owner\nthen chose the measured counts", "(JUDGMENT). We\nthen chose the measured counts", 1),
        ("uses the owner's video counts for flow", "uses our video counts for flow", 1),
        ("from the owner's counts of the bunched state", "from our counts of the bunched state", 1),
        ("<p>Only the owner's counts of riders passing a point are measured and reliable.",
         "<p>Only our counts of riders passing a point are measured and reliable.", 1),
        ("<td>Measured by the owner. The reliable part.</td>", f"<td>Measured by us. The reliable part {c(3)}.</td>", 1),
        ("<td>Measured by the owner at a turn. Indicative, ±25% or worse.</td>",
         "<td>Measured by us at a turn. Indicative, ±25% or worse.</td>", 1),
        ("<td>Measured by the owner at a turn. Indicative.</td>", "<td>Measured by us at a turn. Indicative.</td>", 1),
        ("<td>Measured by the owner in one clip. Probably low.</td>",
         "<td>Measured by us in one clip. Probably low.</td>", 1),
        ("<td>The owner's experience. Not measured.</td>", "<td>Our riding experience. Not measured.</td>", 1),
        ("Superseded in the app by the owner's counts.", "Superseded in the app by our counts.", 1),
        ("A proposal. The range, 100 to 2,000, is the owner's.", "A proposal. The range, 100 to 2,000, is owner's"
         " choice.", 1),
        ("<td>Defaults, open for the owner.</td>", "<td>Our defaults, not measured.</td>", 1),
        ("<td>The owner's counts were taken at turns,", "<td>Our counts were taken at turns,", 1),
        ("<td>PRIMARY (Wierbos 2019). Not used by the app.</td>",
         f"<td>PRIMARY (Wierbos 2019) {c(14)}. Not used by the app.</td>", 1),
        ("<td>Assumed. The climb agrees with one study to about 6%.</td>",
         f"<td>Assumed. The climb agrees with one study to about 6% {c(24)}.</td>", 1),
        ("<td>JUDGEMENT. No published ratio exists.</td>",
         f"<td>JUDGMENT. No published corker ratio exists; the only marshal ratio is AusCycling's {c(23)}.</td>", 1),
        ("JUDGEMENT", "JUDGMENT", 5),
        # Corking: the counts' labels.
        ("<li>Examples: a four-lane two-way road with no signal needs 4.",
         "<li>These counts are our defaults, not measured. Examples: a four-lane two-way road with no signal needs 4.",
         1),
        # How the routing differs: labels and citations.
        ("Each change of street costs 30 seconds, against the router's usual 5.</li>",
         "Each change of street costs 30 seconds, against 15 on most ride types (our default, not measured).</li>", 1),
        ("road and is at most 1 mi [1.6 km] or 25% longer, whichever is more.</li>",
         "road and is at most 1 mi [1.6 km] or 25% longer, whichever is more (our default, not measured).</li>", 1),
        ("each other are listed as one group, such as \"6 signalized crossings\".</p>",
         "each other are listed as one group, such as \"6 signalized crossings\" (our default).</p>", 1),
        ("<p>The riders-per-minute figures now help choose the route, for the ride size you set. A road\nneeds a fifth of"
         " the riders a minute (the riders chart's dashed line, a 5-minute hold). Where it\ncarries less, it costs extra"
         " time, up to three times its riding time,",
         f"<p>The riders-per-minute figures help choose the route, for the ride size you set {c(4)}. A road\nneeds a"
         " fifth of the riders a minute (the riders chart's dashed line, a 5-minute hold, a proposal). Where it\ncarries"
         " less, it costs extra time in proportion to the shortfall, up to three times its riding time (our default,"
         " not measured),", 1),
        ("Stepping down to a narrower\nroad, or back up, costs time too, more for a bigger group, as it tends to scatter"
         " the group. Small\nchanges, under 15%, do not count.",
         "Stepping down to a narrower\nroad, or back up, costs time too, more for a bigger group, as it tends to scatter"
         " the group: up to 60 seconds stepping down and 30 back up, by the square of the change, times the ride size"
         " over 500 riders (from half to three times). Small\nchanges, under 15%, do not count. These are our defaults,"
         " not measured.", 1),
        # Usable width.
        ("a\nparallel parking lane takes 8 ft [2.4 m] a side " + c(8) + ".</li>",
         "a\nparallel parking lane takes 8 ft [2.4 m] a side (our default, in line with design guides"
         f" {c(10, 11)}).</li>", 1),
        ("<li><strong>A lane with no width given</strong> counts as 11 ft [3.35 m]. A street with no lane count\ncounts"
         " as a plain two-lane street: one lane each way.</li>",
         "<li><strong>A lane with no width given</strong> counts as 11 ft [3.35 m] (our default; the top of current"
         f" guidance {c(10)}). A street with no lane count\nis read by its road class: one lane each way on most streets,"
         " two each way on a main road (primary, trunk or motorway), and one lane in all on a service road or"
         " track.</li>", 1),
        ("the width comes from OpenStreetMap.</li>", f"the width comes from OpenStreetMap {c(8)}.</li>", 1),
        # The map: federal land, with the rule cited.
        ("says to check permit requirements for gathering there. This is information, not legal advice.</li>",
         "says to check permit requirements for gathering there. In National Park Service areas of the National Capital"
         f" Region, a demonstration of more than 25 people, or a special event, needs a permit {c(26)}. This is"
         " information, not legal advice.</li>", 1),
        # The charts: the assistants' line into the box.
        ("<ol>\n<li><strong>Riders per minute.</strong>",
         "<p>An AI assistant's connector shows the same flow and corkers in the chat; see"
         ' <a href="/about/assistants.html#tools">AI assistants</a>.</p>\n<ol>\n<li><strong>Riders per minute.</strong>',
         1),
        # Hazard reports: what is public, and the labels.
        ("<li>A signed-in rider who is allowed to suggest changes picks a level and says what happened, in up to\n500"
         " characters.</li>",
         "<li>A signed-in rider who is allowed to suggest changes picks a level and says what happened, in up to\n500"
         " characters (our default).</li>", 1),
        ("<li>Privacy: the report is kept by road. The spot you clicked is checked to be within 98 ft [30 m] of\nthe"
         " road, then dropped. Each rider can have at most 20 open reports, and one per road piece.</li>",
         "<li>Privacy: what you write is shown publicly once a reviewer approves it, beside the road on the map, and it"
         " may be posted in a public poll on RouteMaker's Discord. Your name and account are never shown. The report is"
         " kept by road: the spot you clicked is checked to be within 98 ft [30 m] of\nthe road, then dropped. Each"
         " rider can have at most 20 open reports, and one per road piece (our defaults).</li>", 1),
    ],
}


def _between(html: str, start: str, end: str) -> str:
    assert html.count(start) == 1 and html.count(end) == 1, (start, end)
    i = html.index(start)
    return html[i:html.index(end, i)]


def _replace(html: str, start: str, end: str, new: str) -> str:
    return html.replace(_between(html, start, end), new, 1)


def _sub(html: str, patches) -> str:
    for old, new, n in patches:
        if isinstance(old, re.Pattern):
            found = len(old.findall(html))
            assert found == n, (old.pattern[:60], found)
            html = old.sub(lambda m, new=new: m.expand(new) if "\\1" in new else new, html)
        else:
            assert html.count(old) == n, (old[:60], html.count(old))
            html = html.replace(old, new)
    return html


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    if name == "ride-types":
        return _ride_types(html)
    if name == "mass-ride":
        return _mass_ride(html)
    return html
