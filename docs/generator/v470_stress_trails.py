"""v0.47.0 docs audit fixes, area: stress_trails (stress.html and trails.html).

Accuracy: the dirt-trail rule covers E-bike, electric assist and weekend rides (core.routing
TRAIL_TOUCH_VARIANTS); the trails grid shows Surface's MTB levels on the everyday ride types
(core.presets EASY_MTB_PRESETS); climbs are named (climbs.json, built 2026-12-18); Gravel's traffic
slider starts at 70 (presets DEFAULT_STRESS).

Writing: each section has a short plain paragraph, a diagram where it helps, and an expand box with
the full detail, each number labeled, and numbered citations. Text moved from a plain paragraph into
its box keeps every fact; the wording a later layer (mapnow.py) retires is kept as it is.
"""

from html import escape

import common
import sources

# page name -> [(old, new, count)], applied in order after v470, before the section rewrites.
PATCHES: dict[str, list[tuple[str, str, int]]] = {}

LTS_NAME = "Level of Traffic Stress (LTS)"


def C(*nums: int) -> str:
    """An in-text citation in the pages' parenthetical style: (n) or (n, m)."""
    inner = ", ".join(f'<a href="#ref-{n}" aria-label="Source {n}">{n}</a>' for n in nums)
    return f'<span class="cite">({inner})</span>'


def _t(x, y, s, cls="t", anchor="start"):
    return common.text(x, y, s, cls, anchor)


# ---- Figures ----------------------------------------------------------------------------------

# The markers' colors, dark enough to stand out on the page (at least 3:1 on white).
ORANGE, RED = "#c2410c", "#c81e1e"
HALO = "paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round"


def _th(x, y, s, cls="t", anchor="start"):
    """A label with a halo of the page's color, so a marker line behind it does not cut through it."""
    return (f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}" style="{HALO}">'
            f"{common.escape(s)}</text>")


def _junction_fig() -> str:
    rows = [
        ("LTS 3 road, signal", 0.03), ("LTS 4 road, signal", 0.11), ("LTS 3 road, stop sign", 0.30),
        ("LTS 4 road, stop sign", 0.76), ("Hardest, no signal (cap)", 2.00),
    ]

    def chart(x0, x1, y0, row_h, label_above):
        out, scale = [], (x1 - x0) / 2.0
        top, bottom = y0 - 22, y0 + len(rows) * row_h
        # The markers first, so the bars and the haloed labels sit on top of them.
        for k, (v, colour, name) in enumerate(((0.15, ORANGE, "orange marker from 0.15"), (0.59, RED, "red marker from 0.59"))):
            x = x0 + v * scale
            ly = top - 16 + 16 * k
            out.append(f'<line x1="{x:.1f}" y1="{ly + 4}" x2="{x:.1f}" y2="{bottom}" stroke="{colour}" stroke-width="2" stroke-dasharray="5 3"/>')
            out.append(_th(x + 3, ly, name, "ts"))
        for i, (label, v) in enumerate(rows):
            y = y0 + i * row_h
            if label_above:
                out.append(_th(x0, y, label, "t"))
                by = y + 6
            else:
                out.append(_th(x0 - 10, y + 13, label, "t", "end"))
                by = y
            out.append(f'<rect class="fillacc" x="{x0}" y="{by}" width="{max(v * scale, 2):.1f}" height="16" rx="2"/>')
            out.append(_th(x0 + v * scale + 6, by + 13, f"{v:.2f}", "tb"))
        out.append(f'<line class="axis" x1="{x0}" y1="{bottom + 4}" x2="{x1}" y2="{bottom + 4}"/>')
        for v in (0, 0.5, 1.0, 1.5, 2.0):
            x = x0 + v * scale
            out.append(f'<line class="axis" x1="{x:.1f}" y1="{bottom + 4}" x2="{x:.1f}" y2="{bottom + 9}"/>')
            out.append(_t(x, bottom + 22, f"{v:g}", "ts", "middle"))
        out.append(_t((x0 + x1) / 2, bottom + 40, "calm miles", "ts", "middle"))
        return "\n".join(out)

    return common.figure(
        "junction-costs", "What a crossing costs a route",
        "Bars of the base cost of crossing a road, in calm miles of quiet street: an LTS 3 road at a signal 0.03, an "
        "LTS 4 road at a signal 0.11, an LTS 3 road from a stop sign 0.30, an LTS 4 road from a stop sign 0.76, and the "
        "hardest junctions with no signal up to 2. Dashed lines mark the orange marker from 0.15 and the red marker "
        "from 0.59.",
        640, 276, chart(220, 570, 56, 34, False),
        "A signal makes a crossing far cheaper. Faster, wider and busier roads raise these base costs; markers turn "
        "orange from 0.15 and red from 0.59 calm miles " + C(31) + ".",
        narrow=(350, chart(12, 270, 60, 46, True)),
    )


DEFAULT_STEPS = [("1", "#b3e6e0", None), ("1.5", "#50d490", None), ("2", "#57a06c", None), ("2.5", "#9fb83a", None),
                 ("3", "#f3c81a", None), ("3.5", "#f28c28", "#c81e1e"), ("4", "#e3261c", None),
                 ("4.5", "#560a0e", "#e3261c"), ("Avoid", "#d6008f", None)]
CVD = {"1": "#d2eafc", "2": "#5d99d2", "3": "#cd4b0a", "4": "#6a0a06", "Avoid": "#08081e"}
CVD_HALF = {"1.5": ("1", "2"), "2.5": ("2", "3"), "3.5": ("3", "4"), "4.5": ("4", "Avoid")}


def _half_fig() -> str:
    def strip(x0, cw, y_label, rows, lab="tb"):
        out = []
        for i, (name, _, _) in enumerate(DEFAULT_STEPS):
            out.append(_t(x0 + i * cw + cw / 2, y_label, name, lab, "middle"))
        for label_xy, y, kind in rows:
            if label_xy:
                lx, ly, anchor = label_xy
                out.append(_t(lx, ly, "Default colors" if kind == "d" else "High contrast", "t", anchor))
            for i, (name, fill, edge) in enumerate(DEFAULT_STEPS):
                x = x0 + i * cw + 2
                w = cw - 4
                if kind == "d":
                    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="26" fill="{fill}" stroke="#1c1917" stroke-width="0.8"/>')
                    if edge:
                        out.append(f'<rect x="{x}" y="{y + 20}" width="{w}" height="6" fill="{edge}"/>')
                else:
                    base, dash = (CVD_HALF[name] if name in CVD_HALF else (name, None))
                    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="26" fill="{CVD[base]}" stroke="#1c1917" stroke-width="0.8"/>')
                    if dash:
                        out.append(f'<rect x="{x + w * 0.2:.1f}" y="{y + 10}" width="{w * 0.6:.1f}" height="6" fill="{CVD[dash]}"/>')
        return "\n".join(out)

    wide = strip(140, 54, 24, [((130, 52, "end"), 34, "d"), ((130, 92, "end"), 74, "c")])
    narrow = strip(12, 32, 22, [((12, 48, "start"), 56, "d"), ((12, 112, "start"), 120, "c")], "ts")
    return common.figure(
        "half-steps", "Whole levels and half steps on the map",
        "Nine swatches from LTS 1 to Avoid. In the default colors: 1 pale aqua, 1.5 bright mint, 2 green, 2.5 yellow "
        "green, 3 yellow, 3.5 orange on red, 4 red, 4.5 dark red on red, Avoid magenta. With High contrast each half "
        "step is the level below with a dash of the next level's color.",
        640, 112, wide,
        "Half steps get their own colors from zoom 15. With High contrast, a half step is the level below with a "
        "dash of the next level's color.",
        narrow=(156, narrow),
    )


def _flow(w, qx, qw, ox, ow, row_h, stacked, fid):
    lh = common.NARROW_LH if stacked else 16
    steps = [
        (["May bikes legally ride it?"], "No, or unclear", ["Closed to bikes:", "never routed"]),
        (["A sidewalk with no bike tag?"], "Yes", ["Last resort: LTS 3 beside a", "4.5 or Avoid road, else LTS 4"]),
        (["Rated Avoid?"], "Yes", ["Avoid: a charge each time", "a route enters it"]),
    ]
    out, y = [], 10
    for q, ans, res in steps:
        out.append(common.box(qx, y, qw, 40, q, lh=lh))
        if stacked:
            out.append(common.path_arrow(fid, f"M{qx + 14},{y + 40} L{qx + 14},{y + 88} L{ox - 4},{y + 88}"))
            out.append(_t(qx + 22, y + 58, ans, "ts"))
            out.append(common.box(ox, y + 66, ow, 44, res, cls="bxa", bold_first=False, lh=17))
            out.append(common.arrow(fid, qx + qw - 18, y + 40, qx + qw - 18, y + row_h))
            out.append(_t(qx + qw - 24, y + row_h - 8, "No" if ans == "Yes" else "Yes", "ts", "end"))
        else:
            out.append(common.arrow(fid, qx + qw, y + 20, ox - 4, y + 20, label=ans, ly=y + 14))
            out.append(common.box(ox, y, ow, 40, res, cls="bxa", bold_first=False))
            out.append(common.arrow(fid, qx + qw / 2, y + 40, qx + qw / 2, y + row_h))
            out.append(_t(qx + qw / 2 + 6, y + row_h - 8, "No" if ans == "Yes" else "Yes", "ts"))
        y += row_h
    out.append(common.box(qx, y, qw, 40, ["Priced by its level"], lh=lh))
    return "\n".join(out), y + 50


def _avoid_fig() -> str:
    wide, wh = _flow(640, 20, 240, 390, 240, 64, False, "avoid-flow")
    narrow, nh = _flow(320, 10, 300, 40, 228, 130, True, "avoid-flow-n")
    return common.figure(
        "avoid-flow", "How a way is treated, from closed to Avoid",
        "A decision flow. If bikes may not legally ride a way, or it is unclear, it is closed and never routed. If it "
        "is a sidewalk with no bike tag, it is a last resort: LTS 3 beside a 4.5 or Avoid road, otherwise LTS 4. If it "
        "is rated Avoid, a route pays a charge each time it enters it. Otherwise the way is priced by its level.",
        640, wh, wide, "Closed means never routed; Avoid means legal, but a route pays extra to use it.",
        narrow=(nh, narrow),
    )


def _goat_fig() -> str:
    def draw(fid, w, ax, bx, base, peak, cls_lab):
        mid = (ax + bx) / 2
        out = [
            f'<path class="ln2" d="M{ax},{base} L{bx},{base}"/>',
            f'<path class="ln" d="M{ax},{base} C{ax + (mid - ax) * 0.5},{base - 20} {mid - 60},{peak} {mid},{peak} '
            f'S{bx - (bx - mid) * 0.5},{base - 20} {bx},{base}"/>',
            f'<polygon points="{mid - 26},{peak + 30} {mid},{peak - 8} {mid + 26},{peak + 30}" fill="none" stroke="var(--fg)" stroke-width="1.5"/>',
            f'<circle cx="{ax}" cy="{base}" r="6" fill="var(--fg)"/>',
            f'<circle cx="{bx}" cy="{base}" r="6" fill="var(--fg)"/>',
            _t(ax, base + 22, "Start", "tb", "middle"),
            _t(bx, base + 22, "End", "tb", "middle"),
            _t(mid, base - 8, "Direct: 10 mi", cls_lab, "middle"),
            _t(mid, peak - 16, "Via a climb: 13 mi", "tb", "middle"),
        ]
        return out

    wide = draw("goat", 640, 60, 580, 150, 60, "ts") + [
        _t(320, 200, "3 extra miles must add at least 237 ft of sustained climbing (79 ft a mile).", "ts", "middle"),
        _t(320, 220, "Longest route allowed: 15 mi (1.5 times the direct one, hills slider at 100).", "ts", "middle"),
    ]
    narrow = draw("goat-n", 320, 30, 290, 150, 64, "ts") + [
        _t(10, 200, "3 extra miles must add at least", "ts"), _t(10, 218, "237 ft of sustained climbing.", "ts"),
        _t(10, 242, "Longest allowed: 15 mi (1.5 times).", "ts"),
    ]
    return common.figure(
        "goat-budget", "When Mountain Goat takes a detour to a climb",
        "A direct route of 10 miles and a 13-mile route over a climb. The detour is taken only if its 3 extra miles add "
        "at least 237 ft of sustained climbing, 79 ft for each extra mile, and no route may be longer than 15 miles, "
        "1.5 times the direct one.",
        640, 232, "\n".join(wide),
        "A detour must earn its extra miles in climbing. The figures are our defaults, not measured.",
        narrow=(254, "\n".join(narrow)),
    )


COST_ROWS = [("Fast", 1.4, 2.3), ("Group Ride, Mountain Goat", 2.9, 6.3), ("Default, Gravel, E-bike, Cargo", 5.8, 16),
             ("Cargo with passengers, Tandem", 6.8, 19), ("Trailmaxxing, Novice and Nervous", 6, 11), ("Mass Ride", 1, 1)]


def _cost_fig() -> str:
    # Each bar is labeled with its level as well as its color: the top bar of a pair is LTS 3, the bottom LTS 4.
    def chart(x0, x1, y0, row_h, above, pitch):
        out, scale = [], (x1 - x0) / 20.0
        for i, (name, l3, l4) in enumerate(COST_ROWS):
            y = y0 + i * row_h
            if above:
                out.append(_t(x0, y, name, "t"))
                y += 6
            else:
                out.append(_t(x0 - 10, y + 16, name, "t", "end"))
            for j, (v, lvl) in enumerate(((l3, 3), (l4, 4))):
                fill = common.LTS[lvl][0]
                by = y + j * pitch
                out.append(f'<rect x="{x0}" y="{by}" width="{v * scale:.1f}" height="11" fill="{fill}" stroke="#1c1917" stroke-width="0.6"/>')
                out.append(_t(x0 + v * scale + 5, by + 10, f"LTS {lvl}: {v:g}", "ts"))
        bottom = y0 + len(COST_ROWS) * row_h + (6 if above else 0)
        out.append(f'<line class="axis" x1="{x0}" y1="{bottom}" x2="{x1}" y2="{bottom}"/>')
        for v in (0, 5, 10, 15, 20):
            x = x0 + v * scale
            out.append(_t(x, bottom + 16, f"{v}", "ts", "middle"))
        if above:
            out.append(_t(12, y0 - 40, "Top bar: LTS 3 (yellow).", "ts"))
            out.append(_t(12, y0 - 22, "Bottom bar: LTS 4 (red). Calm miles a mile.", "ts"))
        else:
            out.append(_t(20, y0 - 18, "Top bar: LTS 3 (yellow). Bottom bar: LTS 4 (red). Calm miles a mile, top of each range.", "ts"))
        return "\n".join(out)

    narrow = chart(12, 240, 66, 60, True, 17)
    return common.figure(
        "ride-costs", "What a mile of busy road costs on each ride type",
        "Bars of calm miles per mile at each ride type's starting slider, the top of each range: Fast 1.4 for LTS 3 "
        "and 2.3 for LTS 4; Group Ride and Mountain Goat 2.9 and 6.3; Default, Gravel, E-bike and Cargo 5.8 and 16; "
        "Cargo with passengers and Tandem 6.8 and 19; Trailmaxxing and Novice and Nervous 6 and 11; Mass Ride 1 and 1.",
        640, 270, chart(250, 570, 40, 34, False, 13),
        "The calmer the ride type, the more a busy mile costs, so the longer the way around it will take.",
        narrow=(462, narrow),
    )


# ---- Section rewrites -------------------------------------------------------------------------


def _section(html: str, hid: str) -> tuple[int, int]:
    h = f'<h2 id="{hid}">'
    assert html.count(h) == 1, hid
    start = html.index(h)
    ends = [i for i in (html.find("<h2 ", start + 1), html.find("</section>", start)) if i >= 0]
    return start, min(ends)


def restructure(html, hid, title, plain, box_top="", box_end="", fig=""):
    """Give section `hid` the plain paragraph `plain` (and a figure `fig` after it), and put `box_top` at
    the top of its expand box and `box_end` at its foot; a section with no box gets one."""
    start, end = _section(html, hid)
    h_end = html.index("</h2>", start) + len("</h2>\n")
    sec = html[h_end:end]
    stops = [i for i in (sec.find("<figure"), sec.find('<details class="more">')) if i >= 0]
    p_end = min(stops) if stops else len(sec.rstrip()) if sec.rstrip().endswith("</p>") else len(sec)
    if not stops:
        p_end = len(sec)
        tail = "\n  " if html[end:end + 10] == "</section>" else ""
    else:
        tail = ""
    rest = sec[p_end:]
    if box_top or box_end:
        if '<details class="more">' in rest:
            mb = '<div class="more-body">\n'
            i = rest.index(mb) + len(mb)
            rest = rest[:i] + box_top + "\n" + rest[i:]
            j = rest.rindex("</div></details>")
            rest = rest[:j] + box_end + "\n" + rest[j:]
        else:
            rest = (rest + f'<details class="more"><summary>More: {escape(title)}</summary>\n<div class="more-body">\n'
                    + box_top + "\n" + box_end + "\n</div></details>\n")
    new = plain + "\n" + (fig + "\n" if fig else "") + rest + tail
    return html[:h_end] + new + html[end:]


def span(html, start, end, new):
    """Replace the text from `start` through the first `end` after it (each must be unique)."""
    assert html.count(start) == 1, (start[:60], html.count(start))
    i = html.index(start)
    j = html.index(end, i) + len(end)
    return html[:i] + new + html[j:]


def rep(html, old, new, n=1):
    assert html.count(old) == n, (old[:70], html.count(old))
    return html.replace(old, new)


# ---- stress.html -------------------------------------------------------------------------------

LITERATURE = sources.repo("docs/stress/literature.md")


def _stress(html: str) -> str:
    # Who may suggest, and when ratings change (the review of 2026-12-22).
    html = rep(html, "<p>Ratings are updated with each weekly map data update.</p>",
               "<p>Ratings change in routes with each map update; re-rated roads change on the map overnight.</p>")
    html = rep(html, """<p>Signed-in riders can suggest a rating from the road panel, with Suggest a
    change. Suggestions are reviewed and never applied automatically.</p>""",
               """<p>Anyone, signed in or not, can suggest a rating from the road panel, with Suggest a
    change. A person reviews each suggestion; none is applied automatically.</p>""")
    html = rep(html, """<strong>The data is right but the rating feels wrong</strong>: if you are
      signed in, use <strong>Suggest a change</strong> in the road panel. Otherwise, tell the
      person who gave you access to RouteMaker, or use the Discord link in the beta
      notice""", """<strong>The data is right but the rating feels wrong</strong>: use
      <strong>Suggest a change</strong> in the road panel, signed in or not, or use the Discord link in the beta
      notice""")
    # At a glance: LTS spelled out once; two bullets trimmed.
    html = rep(html, "<li>Six levels: LTS 1, which suits children,",
               f"<li>Six levels of traffic stress, on the {LTS_NAME} scale: LTS 1, which suits children,")
    html = span(html, "<li>A road's level is our raters' call from all its data,", "still closes the road.</li>",
                "<li>A road's level is set by our raters from all its data, riders' input included. Roads not yet "
                "rated are estimated from the LTS tables. Agencies' ratings are shown for comparison only.</li>")
    html = span(html, "any level that differed from an agency's, the estimate or the map was checked",
                "(<a href=\"#review\">The 2026 review</a>).</li>",
                "where a new level differed from an agency's, a second reviewer checked it "
                "(<a href=\"#review\">The 2026 review</a>).</li>")

    # The levels: cite the method; the map's surface and sidewalk look moves here from the rating box.
    html = rep(html, "a widely used four-level scale for\n    bike riding,",
               f"a widely used four-level scale for\n    bike riding {C(24, 16)},")
    html = span(html, "On the map, gravel and other unpaved surfaces not mapped\n      as rough are gray.",
                "and the route's legend lists it as Sidewalk.</li>", "</li>")
    html = rep(html, "The dash patterns stay the same.</p>", """The dash patterns stay the same.</p>
    <h3>Surfaces and sidewalks on the map</h3>
    <p>Gravel and other unpaved surfaces not mapped as rough are gray. Dirt, grass and other natural surfaces,
    and rutted tracks, are earth-toned. Both are darker when busier and have a dotted center line. The legend
    has a Gravel row and a Dirt row. Your route's line and its elevation chart use the same colors, and the
    route's sections say gravel or dirt in words.</p>
    <p>A paved path has a solid line along each side; an unpaved trail has none. A trail with no surface mapped
    may be either: it has short dashes and no side lines, unless it runs beside a road or was built for bikes,
    which shows as paved. A short bridge is drawn like its trail; tap it for its own surface.</p>
    <p>Most sidewalks show only on a route that rides them, or where one is the only link between trails;
    routes still count its level. On your route's line, a sidewalk ridden as a last resort, or one beside a
    street, is light gray with short dark breaks, like concrete slabs, not its level's color, and the route's
    legend lists it as Sidewalk.</p>""")

    html = rep(html, "takes a level from that street (the owner: fine", "takes a level from that street (owner's choice: fine")
    html = rep(html, "speed is the owner's figure;", "speed is the owner's choice;")

    # Popular corridors.
    html = restructure(
        html, "popular", "Popular corridors",
        f"""<p>The busiest bike corridors, modeled from a year of Capital Bikeshare trips {C(1)}, are drawn bolder
    than other streets, so the routes riders use most stand out. A corridor never changes a rating or a
    route.</p>""",
        box_top="""    <h3>How "busiest" is set</h3>
    <p>Each pair of docks with trips between them is routed over the map's roads and paths with a plain bike
    cost: a meter costs 1.0 at LTS 1, 1.15 at LTS 2, 1.5 at LTS 3, 2.2 at LTS 4 and 4.0 at Avoid, and 0.9 on a
    traffic-free path. Every piece of road on the way takes that pair's trips a day. A dock is placed at the
    nearest junction within 820 ft [250 m]. A street's class is set by the most trips a day any piece of it
    carries: class 1 from 25, class 2 from 75 and class 3 from 200. All of these figures are our defaults, not
    measured. The year of trips has about 11,900 trips a day over 870 docks.</p>
    <h3>How they are drawn</h3>
    <p>In a city the map builds up as a road map does for cars: the busier corridors are among the first
    lines drawn, at zoom 12, the others join at zoom 13, and every corridor is drawn over the plain streets of
    its level. The well-known corridors, such as Q Street, R Street and Pennsylvania Avenue, are named at zoom
    10 and 11 as the long trails are (closer in, the base map names them).</p>""")

    # How a road gets its rating.
    html = restructure(
        html, "rating", "How a road gets its rating",
        f"""<p>AI raters set each road's level by following our written guideline, which starts from the
published LTS tables {C(16)}. They weigh speed, lanes, bike lanes, traffic and road type. The road panel's
Why line gives their reasons. Roads not yet rated are estimated from the same tables.</p>""",
        box_top="""    <p>The raters use all the data held for a road: OpenStreetMap, traffic counts, speeds, lanes, bike
    facilities and riders' input. They may depart from the published criteria, saying why; big departures get a
    second, skeptical review. Montgomery County's, the District Department of Transportation's (DDOT) and the
    Maryland State Highway Administration's (SHA) ratings are shown beside ours on the road panel, never used as
    the level, and the raters don't see them. A road Maryland SHA rates 5 (bicycles prohibited) is still closed
    to bikes. <a href="#which-rating">Which rating wins</a> gives the order, with a diagram.</p>""",
        box_end=f"""    <p>In the District, DDOT's bus lane layer {C(34)} is shown on the road panel and given to the raters as
    information only; it never sets a level by itself.</p>""")
    html = rep(html, "The guideline starts from the published LTS method (Furth's definitions and tables), the same",
               f"The guideline starts from the published LTS method (Furth's definitions and tables {C(16)}), the same")
    html = rep(html, "legal default in the District, 20 mph [32 km/h].",
               f"legal default in the District, 20 mph [32 km/h] {C(12)}.")
    html = rep(html, "it uses Maryland DOT's estimates by road type, 25 to\n      35 mph",
               f"it uses Maryland DOT's estimates by road type {C(4)}, 25 to\n      35 mph")
    html = rep(html, "shows as one-way stays one-way unless the owner has confirmed it is two-way",
               "shows as one-way stays one-way unless it has been confirmed two-way")

    # Which rating wins: a shorter caption; Arlington's method cited; no dated attribution.
    html = span(html, "<figcaption>The first source that rates a road decides its level. Montgomery County's,",
                "</figcaption>",
                "<figcaption>The first source that rates a road decides its level. Agencies' ratings are shown "
                "for comparison only.</figcaption>")
    html = rep(html, "and its unrated streets and trails are left out.</figcaption>",
               f"and its unrated streets and trails are left out {C(33)}.</figcaption>")
    html = rep(html, "none of them sets a road's level (the owner, 13 November\n    2026, after finding some badly off:",
               "none of them sets a road's level (since 13 November\n    2026; some were badly off:")
    html = rep(html, "and the owner's own corrections.</li>", "and corrections made by hand.</li>")
    html = rep(html, "though some of the owner's corrections there cite it,", "though some corrections there cite it,")
    html = rep(html, "where the owner's review rates an Arlington street", "where our review rates an Arlington street")

    # The 2026 review.
    html = restructure(
        html, "review", "The 2026 review of every road",
        """<p>In November 2026 every road open to bikes, about 78,900 miles [127,000 km], was rated again from all
    the data we hold. Where a new level differed from an agency's, the estimate or the map, a second reviewer
    checked it. Each state's results were approved before they were loaded.</p>""",
        box_top="""    <p>The first review began on 1 November 2026. Each road was rated from everything RouteMaker holds about
    it: its posted or default speed, lanes, traffic count, bike lane or path, road type, and every agency rating
    that covers it. Roads with the same evidence were rated together, on the full scale with half steps.
    Skeptical reviewers checked every level that differed, looking for a fact that would put it higher or lower.
    AI agents did the rating and the checks, working to RouteMaker's written rules.</p>""")
    html = rep(html, "Quiet residential streets stay at LTS 1, and the owner\n    chose to rate alleys",
               "Quiet residential streets stay at LTS 1, and alleys")
    html = rep(html, "and other service roads at LTS 1.5 (see", "and other service roads are LTS 1.5 (owner's choice; see")
    html = rep(html, "<p>A second review, on 9 November 2026, rates every road again",
               "<h3>The second review</h3>\n    <p>A second review, on 9 November 2026, rates every road again")
    html = rep(html, "and a change needs a concrete fact. This review",
               "and a change needs a concrete fact.</p>\n    <p>This review")
    html = rep(html, "behind ours. A residential or minor street with no traffic count",
               "behind ours.</p>\n    <p>A residential or minor street with no traffic count")
    html = rep(html, "raise a side street (the owner's choice, 12 November 2026):", "raise a side street (owner's choice):")
    html = rep(html, "default and have not been measured. The review's results take effect as corrections from the next\n"
               "    map update after the owner approves them. Country roads",
               "default and have not been measured. The review's results are loaded as corrections once approved.\n"
               "    Country roads")

    # What each place tells us.
    html = restructure(
        html, "places", "What each place tells us",
        """<p>Each place publishes different data, so the evidence behind a rating changes when you cross a line.
    The District publishes the most; Virginia, Pennsylvania and West Virginia publish no stress ratings we can
    use.</p>""",
        box_top="""    <p>The District publishes its own stress ratings, street-by-street records of speed, lanes and bike lanes,
    traffic counts, pavement condition and its own closure feeds. Montgomery County publishes its own ratings.
    The rest of Maryland has the state's ratings on state roads only. In Virginia, Pennsylvania and West
    Virginia a road's level rests on OpenStreetMap, traffic counts and riders' input. In Pennsylvania,
    PennDOT's speed limits and lane counts win over the map's on state roads, and its shoulders and surfaces
    fill what the map leaves out.</p>""")
    html = rep(html, "Arlington's Bike Comfort Index cited in the owner's review notes;",
               "Arlington's Bike Comfort Index cited in our review notes;")

    # Special cases: a short plain paragraph; Oregon's table read correctly and cited.
    html = restructure(
        html, "special", "Special cases",
        """<p>A few kinds of road have a rule of their own: country roads, fast highways, motorways, roads with a
    side path, service roads and some DC park paths. Open the box for each rule.</p>""",
        box_top="""    <p>In short: rural roads are never LTS 1; rural expressways, fast multilane highways and busy two-lane
    rural highways are LTS 4.5; motorways and some side-path roads are Avoid; and some DC park paths are open to
    bikes.</p>""")
    html = span(html, "The table is the Oregon Department of Transportation's rural one (Analysis Procedures Manual, chapter",
                "That choice is the owner's.</li>",
                f"""The bands start from the Oregon Department of Transportation's rural table (Analysis Procedures
      Manual, chapter 14, Exhibit 14-17) {C(25)} and are set calmer on purpose. For a shoulder under 4 ft
      [1.2 m], Oregon gives R2 under 400 cars a day, R3 at 400 to 1,500 and R4 above 1,500 (literature). Ours is
      the same under 400, a half step calmer at 400 to 1,500, a full step calmer at 1,500 to 3,000, and the same
      above 3,000. The 3,000 split is not in Oregon's table (owner's choice). Oregon takes one level off for a
      4 to 6 ft [1.2 to 1.8 m] shoulder and up to two for 6 ft [1.8 m] or more; we take one off for any shoulder
      of 4 ft or more (our default). Why calmer: an agency rates country roads to find the ones that need a
      shoulder or a bike lane. RouteMaker chooses among the country roads a rider takes because they want to be
      out in the country, so it has to set the quietest apart from the busier ones (owner's choice).</li>""")
    html = rep(html, "because bikes are plainly allowed on it (the owner's ruling: the tag is a mapping error).",
               "because bikes are plainly allowed on it (owner's choice: the tag is then a mapping error).")

    # Avoid and closed: a flow diagram and a summary table; the wall split; the trail rule linked, not repeated.
    html = restructure(
        html, "avoid", "Avoid, and roads closed to bikes",
        """<p><strong>Avoid</strong> roads are legal for bikes. Routes stay off them unless
    there is no reasonable other way. Every ride type adds a charge each time a route
    enters an Avoid road. On Default, the charge is about as much as 2.5 extra miles
    [4 km] of quiet street. <strong>Closed</strong> ways are never routed.</p>""",
        fig=_avoid_fig(),
        box_top="""    <div class="table-wrap" tabindex="0" role="region" aria-label="How each kind of way is treated">
<table>
<caption>How each kind of way is treated</caption>
<thead><tr><th scope="col">Kind of way</th><th scope="col">Counted as</th><th scope="col">Limits</th></tr></thead>
<tbody>
<tr><th scope="row">Avoid road (legal, but no place to send anyone)</th><td>Avoid, with a charge on entry</td><td>Used only where there is no reasonable other way</td></tr>
<tr><th scope="row">Closed to bikes, or access unclear</th><td>Not routed</td><td>Reopened only with evidence that bikes may use it</td></tr>
<tr><th scope="row">Sidewalk with no bike tag, beside a 4.5 or Avoid road</th><td>LTS 3</td><td>Last resort; not on Road Bike, E-bike or Mass Ride</td></tr>
<tr><th scope="row">Sidewalk with no bike tag, beside a calmer road</th><td>LTS 4</td><td>Only where nothing else connects</td></tr>
<tr><th scope="row">Short footway, crosswalk or link joining bike ways</th><td>LTS 3</td><td>Up to 33 ft to 500 ft [10 to 150 m] by kind (below)</td></tr>
<tr><th scope="row">Informal path of 160 ft [50 m] or less joining dead ends</th><td>Walked</td><td>Directions say to walk your bike</td></tr>
</tbody>
</table>
</div>
    <h3>Closed to bikes</h3>""")
    html = rep(html, "open one closed\n    by hand when the owner sees on the ground that it is not a way to ride.",
               "open one closed\n    by hand when it is seen on the ground not to be a way to ride.")
    html = rep(html, "Zip-line courses (<code>highway=via_ferrata</code>)",
               "Zip-line courses (OpenStreetMap tag <code>highway=via_ferrata</code>)")
    html = rep(html, "<p>Sidewalks are the exception. A sidewalk or crosswalk with no bike",
               "<h3>Sidewalks and short links</h3>\n    <p>Sidewalks are the exception. A sidewalk or crosswalk with no bike")
    html = rep(html, "it is priced as a sidewalk, and the calm road still wins.\n    Connectors,",
               "it is priced as a sidewalk, and the calm road still wins.</p>\n    <p>Connectors,")
    html = rep(html, "not measured. Where a bike path stops up to about 160 ft [50 m] short",
               "not measured.</p>\n    <p>Where a bike path stops up to about 160 ft [50 m] short")
    html = rep(html, " (the owner's\nask, 2026-11-20: \"This happens a lot.\")", "")
    html = rep(html, "crosswalk at its corner. A few feet of sidewalk with no bike tag",
               "crosswalk at its corner.</p>\n    <p>A few feet of sidewalk with no bike tag")
    html = span(html, "<p>Mountain-bike trails are closed on most ride types. Mountain Bike rides all of",
                "\"Keep to roads, not trails\" on.</p>",
                """<h3>Mountain-bike and dirt trails</h3>
    <p>Mountain-bike trails are closed on most ride types. Mountain Bike rides them up to the hardest level you
    choose, and so do the everyday ride types with one of Surface's MTB trail choices. Gravel and Mountain Goat ride
    unrated and Green (level 1) ones. A trail signed no bicycles stays closed on every ride type. A stop, via point
    or end you put on an unrated dirt trail opens it on most other ride types: see
    <a href="/about/trails.html#dirt-default">A dirt trail on other ride types</a>.</p>""")
    html = rep(html, "<p>From the next map update, a short link of 500 ft [150 m] or less that the trail rules alone close",
               "<h3>Short links the trail rules close</h3>\n    <p>From the next map update, a short link of 500 ft [150 m] or less that the trail rules alone close")

    # Cobblestones and rails.
    html = restructure(
        html, "hazards", "Cobblestones and rails in the road",
        """<p>Some roads have cobblestones or old rails set in the road, such as Georgetown's O and P Streets NW
    or H Street NE. Routes price them like a busy LTS 4 road, so they use one only when the way around is as
    bad. The road keeps its own stress rating.</p>""",
        box_top="""    <ul>
      <li><strong>What counts:</strong> cobbles are OpenStreetMap's <code>surface=sett</code>,
      <code>cobblestone</code>, <code>cobblestone:flattened</code> or <code>unhewn_cobblestone</code>. Rails are a
      street-running tram line (<code>railway=tram</code>, an embedded railway, or a disused tram line whose rails
      remain) along the road, or a road tagged <code>embedded_rails</code>.</li>
      <li><strong>The reviewed list</strong> adds what the map misses: O and P Streets NW from Wisconsin Avenue to
      35th Street (setts and old trolley tracks), and the old DC Streetcar rails on H Street NE and Benning Road
      NE.</li>
      <li><strong>The price:</strong> the road is priced as LTS 4 for every ride type, whatever its own level
      (owner's choice). A path is never priced this way: a path with a hazard is marked when a route uses it,
      not avoided.</li>
      <li><strong>Mass Ride</strong> counts every level alike, so it leaves the rail streets out instead: it
      crosses rails only square on, at a cross street, and moves a point on a rail street to the nearest cross
      street. Where no route exists without them, it rides them and marks them.</li>
    </ul>""")
    html = rep(html, "<p>From then, when a route does ride one, a dark circle", "<p>When a route does ride one, a dark circle")

    # Corrections.
    html = restructure(
        html, "corrections", "Corrections",
        """<p>Map data is not always right. A road is rated again when its facts change or riders answer a
    survey spot on it, and its rating can also be corrected by hand. Where a correction has a published note, a
    route that uses that road says why.</p>""",
        box_top="""    <ul>
      <li><strong>Survey spots</strong> are roads whose rating was a low-confidence call. The Survey spots layer
      shows them, and a rider can tap one, or answer the ones a ride passed, to say what it is like there.</li>
      <li><strong>A hand correction</strong> can move a road's level up or down, or set a minimum ("at least this
      level"). A minimum only raises: the road gets the higher of its own level and the minimum, so a 3.5 minimum
      raises a 3 road to 3.5 and leaves a 4 road as it is.</li>
      <li><strong>Reasons</strong> include fast drivers, poor sightlines, a dangerous merge, or one road being the
      better choice among similar ones. Most corrections are hidden. Notes describe the road and its traffic,
      never a neighborhood or its people.</li>
    </ul>""")

    # Ride types and the slider: a chart, and what each slider position does.
    html = restructure(
        html, "routes", "How ride types and the slider use the ratings",
        """<p>A route is chosen by adding up the cost of every stretch it rides. The
    yardstick is a quiet street: a mile of quiet street counts as 1 calm mile. A
    busier stretch costs more, as if it were longer.</p>""",
        fig=_cost_fig(),
        box_end="""    <h3>What each slider position does</h3>
    <div class="table-wrap" tabindex="0" role="region" aria-label="The traffic slider's positions">
<table>
<caption>The traffic slider's positions</caption>
<thead><tr><th scope="col">Position</th><th scope="col">What changes</th></tr></thead>
<tbody>
<tr><th scope="row">0 to 70</th><td>The router's road weight (Valhalla's <code>use_roads</code>) falls in a straight line from 1.0 to 0.10, so busy roads cost more and more. Default starts at 70.</td></tr>
<tr><th scope="row">70 to 80</th><td><code>use_roads</code> falls on from 0.10 to 0, the router's strongest setting.</td></tr>
<tr><th scope="row">80 to 100</th><td>A calm search of RouteMaker's own adds distance to skip busy roads: the detour accepted for each mile of LTS 3 avoided rises from 0 to about 0.6 mi at 85, 1.8 at 90, 4.4 at 95 and 8.5 at 99. LTS 4 counts twice and Avoid three times. The route stays within 1.6 times the router's quickest route (and at least 1 mi [1.6 km] more), or, with a target distance, 1.6 times the target; Novice and Nervous have no such limit. The route says how much longer it is.</td></tr>
<tr><th scope="row">100</th><td>Routes are ranked by stress first, as described above.</td></tr>
</tbody>
</table>
</div>
    <p>The positions and rates are our defaults, not measured.</p>""")
    html = rep(html, "it goes round a busy road (the owner's rule).", "it goes around a busy road (owner's choice).")

    # Junction warnings: a short plain paragraph and a chart; the detail moves to the box as tables.
    junction_box = f"""    <h3>The cost model</h3>
    <p>Each crossing and turn is priced in calm miles, the extra distance of quiet street it is worth. The base
    costs follow the published route-choice studies {C(27, 28)}, set at the top of their ranges (owner's choice).
    Faster, wider or busier roads, and rural stop signs (x1.25), cost more again. The full model is in
    our junction notes {C(31)}.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Base junction costs">
<table>
<caption>Base junction costs, before speed, lanes and traffic</caption>
<thead><tr><th scope="col">Movement</th><th scope="col" class="num">Calm miles</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Cross an LTS 3 road from a stop sign</th><td class="num">0.30 [0.49 km; 1,600 ft]</td><td>Literature (top of range)</td></tr>
<tr><th scope="row">Cross an LTS 4 road from a stop sign</th><td class="num">0.76 [1.22 km; 4,000 ft]</td><td>Owner's choice (a little above the range)</td></tr>
<tr><th scope="row">Cross at a signal</th><td class="num">0.03 to 0.11 [150 to 600 ft]</td><td>Our default</td></tr>
<tr><th scope="row">Left turn at a signal, at most</th><td class="num">0.14 [0.23 km; 750 ft]</td><td>Our default: a two-stage turn</td></tr>
<tr><th scope="row">Hardest junction, LTS 4, no signal, at most</th><td class="num">2.00 [3.22 km; 10,560 ft]</td><td>Owner's choice</td></tr>
<tr><th scope="row">Quiet street meets quiet street</th><td class="num">almost nothing</td><td>Owner's choice</td></tr>
</tbody>
</table>
</div>
    <p>Left turns cost more than right turns, and changing lanes to reach a left turn costs more on busier and
    faster roads.</p>
    <h3>Rated junctions</h3>
    <p>Our raters have also rated every junction a bike rides through, movement by movement: straight across the
    busiest road, a left off or onto it, and straight on along it. Each movement has a stress level on the road
    scale and the seconds a rider loses there. The movement your route makes sets the junction's cost in place of
    the model's; a right turn keeps the model's. Raters also get a computed wait for a gap where the busiest road
    does not stop, after Furth et al. {C(20)}, as a starting point for its seconds. A junction rating a rider
    suggested and a reviewer approved still comes first, and Mass Ride keeps its own junction reading. A divided
    road's crossing counts once, not at each half.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="What a rated movement costs">
<table>
<caption>What a rated movement costs</caption>
<thead><tr><th scope="col">Rated level</th><th scope="col" class="num">Calm miles</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Below 2.5</th><td class="num">0</td><td>Owner's choice</td></tr>
<tr><th scope="row">2, giving way to traffic that does not stop</th><td class="num">0.08 [400 ft]</td><td>Our default, unmeasured (half a 2.5)</td></tr>
<tr><th scope="row">2.5</th><td class="num">0.15 [800 ft]</td><td>Our default (halfway)</td></tr>
<tr><th scope="row">3</th><td class="num">0.30</td><td>As the model's LTS 3 crossing</td></tr>
<tr><th scope="row">3.5</th><td class="num">0.53</td><td>Our default (halfway)</td></tr>
<tr><th scope="row">4</th><td class="num">0.76</td><td>As the model's LTS 4 crossing</td></tr>
<tr><th scope="row">4.5</th><td class="num">about 1.4</td><td>Our default, unmeasured (halfway)</td></tr>
<tr><th scope="row">5</th><td class="num">2</td><td>Owner's choice</td></tr>
</tbody>
</table>
</div>
    <p>"Giving way" means a stop sign or nothing on your side, a crosswalk alone included, so a signal or an
    all-way stop nearby can be worth a short way around.</p>
    <h3>Time of day</h3>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Junction costs by ride time">
<table>
<caption>Junction costs with a busy road, by ride time</caption>
<thead><tr><th scope="col">Ride time</th><th scope="col" class="num">Multiplier</th></tr></thead>
<tbody>
<tr><th scope="row">Weekday rush, 7 to 10 AM and 4 to 7 PM</th><td class="num">x1.25</td></tr>
<tr><th scope="row">Weekday rush, crossing or left onto an LTS 4 or Avoid road with no signal</th><td class="num">x2, at least 1.86 calm mi</td></tr>
<tr><th scope="row">Other weekday hours to 9 PM</th><td class="num">x1.0</td></tr>
<tr><th scope="row">Weekend daytime</th><td class="num">x0.85</td></tr>
<tr><th scope="row">Night, 9 PM to 7 AM, in a city or suburb</th><td class="num">x0.5</td></tr>
<tr><th scope="row">Night, outside them</th><td class="num">x0.85</td></tr>
</tbody>
</table>
</div>
    <p>The direction comes from a small sensor study {C(30)}, which found peak stress about 1.75 times off-peak;
    the sizes are the owner's choice, milder because that sample is small. The night factors are our own
    judgment. Quiet-street stops are not scaled.</p>
    <h3>On the map and the junction card</h3>
    <p>A rated junction shows as a small dot in its level's stress color. Along your route, each junction the
    route marks is a dot in the color of the movement the route makes there. On the map, the junctions rated 3
    or more, every junction with a traffic signal and every all-way stop show from zoom 17, and every rated
    junction only at the closest zoom. A junction shows only where a road meets: where only paths and sidewalks
    join, as in a park, there is no dot. A junction on the route that the route does not mark keeps the map's
    dot, in the color of its hardest movement. On a ride, the turn card at a movement rated 3 or more has a border
    in that movement's color.</p>
    <p>A tap on a dot opens a card in the middle of the screen, with the map dimmed; a tap beside it closes it.
    Under its title it says how the junction is controlled (a traffic signal, an all-way stop, a stop or yield
    sign, a crosswalk with neither, or none), marked "estimated" where the map has none, and it names each
    movement by its road, such as "Straight across Rhode Island Ave NE". It lists each movement that can be made
    there, with its level and its wait, the route's own movement marked.</p>
    <p>The card also draws the junction: its roads at their real directions with their names, a compass rose,
    and a dot on each way in; ways in that meet close together share one dot. Tap a dot to see the movements from
    that way in, each an arrow in its level's color. A movement a one-way rules out is a gray dashed arrow ending
    in a cross; if no way in allows it, the list says it is not possible. An unrated movement is not drawn, but
    the planner still prices it. On a route, the card opens on the route's own way in with its maneuver drawn
    bold; elsewhere, on the way in of its hardest movement. Each movement is rated once, for its hardest
    approach, so it has the same color from every direction.</p>
    <p>At the foot of the card, "What the rating rests on" lists what the raters were given: the signal or sign
    mapped there and each road's speed limit, traffic and lanes, as in a road's own panel. A value from a record
    shows its source; one inferred is marked "estimated". The card also says what no map holds (signal timing,
    which approaches stop, sight lines), which the raters took as the ordinary case.</p>
    <h3>Speeds and warnings</h3>"""
    html = restructure(
        html, "junctions", "Junction warnings",
        """<p>Crossings and turns add to a route's cost. Crossing a busy road from a stop sign costs about as much
    as a third of a mile of quiet street; a signal makes it far cheaper. The hardest junctions cost up to 2
    miles. Orange and red markers flag the hard ones; tap one to see each move there.</p>""",
        fig=_junction_fig(), box_top=junction_box)
    html = rep(html, "the District, Maryland, Virginia or West Virginia (see <a href=\"#sources\">Sources</a>).</p>",
               f"the District, Maryland, Virginia or West Virginia {C(12, 21, 22, 23)}.</p>")
    html = rep(html, """    <p>The ride time you choose matters too. Junctions with a busy road count for
    more at weekday rush hours (7 to 10 AM and 4 to 7 PM), a little less on weekend
    days, and less at night (9 PM to 7 AM, every day). Traffic is usually calmer at
    night, but not always.</p>
""", "")

    # The stress chart: the scale's formula.
    html = rep(html, """<li>The scale is squeezed toward the top, so a stretch at 1.4 and a spike at 14
      both show. 1 to 2 takes as much height as 5 to 10.</li>""",
               """<li>The scale is logarithmic, from 0.5 at the bottom (lower values sit on it) to a top of 2, 5,
      10, 20, 50 and so on: the first above the route's highest value and at least 1.15 times the LTS 4 line.
      So a stretch at 1.4 and a spike at 14 both show, and 1 to 2 takes as much height as 5 to 10.</li>""")

    # Mass Ride.
    html = restructure(
        html, "mass-ride", "Mass Ride",
        """<p>Mass Ride plans for a large group that takes the whole lane, so traffic stress hardly matters to it.
    Its map shows how many riders each road can carry instead. <a href="/about/mass-ride.html">Mass Ride</a>
    explains its method.</p>""",
        box_top=f"""    <ul>
      <li>Its traffic slider is fixed at the most direct end. LTS 3 and LTS 4 cost nothing extra, and only Avoid
      roads are charged.</li>
      <li>Its map shows riders per minute each road can carry, in the District only, instead of stress levels.
      Avoid roads show the word "AVOID".</li>
      <li>Its junction markers are orange for a crossing of an LTS 3 road and red for LTS 4 or Avoid.</li>
      <li>Above its elevation chart it shows riders per minute and the corker load (how many riders must hold
      cross traffic at the junctions ahead) instead of the stress chart {C(32)}.</li>
    </ul>""")

    # Half steps.
    html = restructure(
        html, "planned", "Half steps",
        """<p>Some roads fall between two levels, so they get a half step: 1.5, 2.5, 3.5 or 4.5. A half step counts
    as halfway between its two levels. On the map it gets its own color when you zoom in close.</p>""",
        fig=_half_fig(),
        box_top=f"""    <p>Each road's level is a number, 1 to 5 (5 is Avoid). A half step costs halfway between its two levels,
    in routing and in the stress chart. 4.5 is never treated as Avoid. The idea follows Montgomery County's
    2.5 {C(26)}; the published LTS scale has no half steps.</p>
    <p>On the map, a half step looks like the level below it until zoom 15. From zoom 15 a paved half step has
    colors of its own over the lower level's pattern: 1.5 a bright mint green, 2.5 a yellow green, 3.5 orange on
    red with a black edge, and 4.5 dark red on red with a black edge. An unpaved one keeps its level's brown or
    gray. A route, its stress bar and its legend show half steps in the same colors, and a screen reader names
    them, such as "LTS 3.5" (an older saved route's bar shows whole levels only). With High contrast on, whose
    map colors don't rely on red and green, a half step keeps the level below's look with a dash in the next
    level's color, on the route and the bar too.</p>""")

    # Why our ratings differ.
    html = restructure(
        html, "why-differ", "Why our ratings differ from the studies",
        f"""<p>Our levels come from the {LTS_NAME} method {C(24, 16)} and from studies of where riders choose to
    ride. We differ on purpose in a few places, mostly to steer people toward calmer streets.</p>""",
        box_top=f"""    <div class="table-wrap" tabindex="0" role="region" aria-label="Where we differ from the studies">
<table>
<caption>Where we differ from the studies</caption>
<thead><tr><th scope="col">Topic</th><th scope="col">The studies</th><th scope="col">RouteMaker</th><th scope="col">Why</th></tr></thead>
<tbody>
<tr><th scope="row">Levels</th><td>LTS 1 to 4 {C(24, 16)}</td><td>Adds Avoid and half steps</td><td>A legal road nobody should be sent onto needs its own level; half steps follow Montgomery County's 2.5 {C(26)} (owner's choice)</td></tr>
<tr><th scope="row">Unclear access</th><td>Not covered</td><td>Treated as closed</td><td>Never send a rider where bikes may be banned (owner's choice)</td></tr>
<tr><th scope="row">Busy roads</th><td>Riders in Portland weighed LTS 3 and 4 roads mildly {C(27)}</td><td>At Default a mile of LTS 3 costs 2.9 to 5.8 calm miles, LTS 4 13 to 16</td><td>Most people should be sent on trails and calm streets (owner's choice)</td></tr>
<tr><th scope="row">Paths</th><td>A path felt 16% to 26% shorter {C(27)}</td><td>A meter of path counts as about 0.55</td><td>A deeper discount, our own figure</td></tr>
<tr><th scope="row">Crossings</th><td>About 0.15 to 0.62 mi each {C(27, 28)}</td><td>0.30 for LTS 3, 0.76 for LTS 4, up to 2 for the worst</td><td>Top of the range, and higher for the worst (owner's choice)</td></tr>
<tr><th scope="row">Left versus right</th><td>Alike in Eugene {C(28)}; a left about 2.5 times a right in Copenhagen {C(29)}</td><td>A left onto a busy road x1.5, a right x0.1</td><td>Follows Copenhagen, widened for fast traffic</td></tr>
<tr><th scope="row">Refuge island</th><td>One level lower in Oregon {C(25)}</td><td>Cost x0.75</td><td>A milder credit, so a crossing of a divided LTS 4 road stays red (owner's choice)</td></tr>
<tr><th scope="row">Rush hour</th><td>Peak stress about 1.75 times off-peak, a small sample {C(30)}</td><td>x1.25</td><td>Milder, because the sample is small (owner's choice)</td></tr>
<tr><th scope="row">Night</th><td>Not studied</td><td>x0.5 in cities, x0.85 outside</td><td>Our own judgment</td></tr>
</tbody>
</table>
</div>
    <p>The full list, with a link to each source and the reason for each difference, is in
    <a href="{LITERATURE}">Traffic stress: our sources and where we differ</a> (on GitHub).</p>""")
    html = rep(html, """<p>The scale is Level of Traffic Stress (LTS), a widely used four-level scale for
    bike riding""", """<p>The scale is Level of Traffic Stress (LTS), a widely used four-level scale""")
    html = rep(html, """, plus a fifth level of RouteMaker's own called Avoid. Each level below
    gives the words the road panel and the map legend use.
    On the map, each level also has its own line width and dash pattern, so the
    levels can be told apart without color.</p>""", """, plus RouteMaker's own fifth level, Avoid. Below are the words
    the road panel and legend use. On the map each level also has its own line width and dash, so it reads without
    color.</p>""")
    return html


# ---- trails.html -------------------------------------------------------------------------------

IMBA_N = 13


def _trails(html: str) -> str:
    html = rep(html, """<li>Gravel and Mountain Goat may also ride unrated trails and the easiest rated ones (Green). So do Default, Trailmaxxing and the other ride types with
Surface's <a href="#easy-mtb">Easy MTB trails</a>, and up to a harder level with MTB trails up to Level 2, 3 or 4. Other ride types never plan onto a trail, and most route to a point you put on an unrated dirt trail.</li>""",
               """<li>Gravel and Mountain Goat also ride unrated and Green trails. Other ride types stay off trails unless you
turn on Surface's <a href="#easy-mtb">Easy MTB trails</a> or MTB trails up to Level 2, 3 or 4.</li>""")
    html = rep(html, 'type, see <a href="/about/ride-types.html#adventure">Adventure ride types</a>.</p>',
               'type, see <a href="/about/ride-types.html">Ride types</a>.</p>')

    # Accuracy: the dirt-trail rule and the grid.
    html = rep(html, 'This is not on E-bike, Road Bike or Mass Ride, with electric assist or "Keep to roads, not trails" on.',
               'This is not on Road Bike or Mass Ride, or with "Keep to roads, not trails" on.')
    html = rep(html, "Default and Trailmaxxing with Easy MTB trails on: unrated yes, Green yes, Blue, Black and Red no.",
               "Default, Trailmaxxing, Group Ride, Fast, Cargo Bike, Novice and Tandem with Surface's Easy MTB trails:"
               " unrated and Green yes; with MTB trails up to Level 2, 3 or 4, also every trail up to that level.", 2)
    html = rep(html, "(not E-bike, Road Bike, Mass Ride, electric assist or weekends)", "(not Road Bike or Mass Ride)", 2)
    html = rep(html, '<text class="tb" x="188" y="278.0" text-anchor="end">Easy MTB trails on</text>',
               '<text class="tb" x="188" y="278.0" text-anchor="end">Surface MTB choices</text>')
    for x, lvl in (("456.0", "2+"), ("560.0", "3+"), ("664.0", "4")):
        html = rep(html, f'<text class="tb" x="{x}" y="277.5" text-anchor="middle">No</text>',
                   f'<text class="tb" x="{x}" y="277.5" text-anchor="middle">With level {lvl}</text>')
    html = rep(html, "Unrated and Green trails: open to the off-road ride types and Easy MTB trails. Blue, Black, Red: Mountain Bike only.",
               "Unrated and Green: the off-road ride types and Easy MTB trails. Blue, Black, Red: Mountain Bike, or Surface's MTB levels.")
    html = rep(html, '<text class="tb" x="10" y="940" text-anchor="start">Easy MTB trails on</text>',
               '<text class="tb" x="10" y="940" text-anchor="start">Surface MTB choices</text>')
    for y, lvl in (("1042.5", "2+"), ("1078.5", "3+"), ("1114.5", "4")):
        html = rep(html, f'<text class="tb" x="240.0" y="{y}" text-anchor="middle">No</text>',
                   f'<text class="tb" x="240.0" y="{y}" text-anchor="middle">With level {lvl}</text>')
    html = rep(html, '<text class="ts" x="10" y="1302" text-anchor="start">Unrated and Green trails: open to the</text>\n'
               '<text class="ts" x="10" y="1321" text-anchor="start">off-road ride types and Easy MTB trails.</text>\n'
               '<text class="ts" x="10" y="1340" text-anchor="start">Blue, Black, Red: Mountain Bike only.</text>',
               '<text class="ts" x="10" y="1302" text-anchor="start">Unrated and Green: off-road ride types</text>\n'
               '<text class="ts" x="10" y="1321" text-anchor="start">and Easy MTB trails. Blue, Black, Red:</text>\n'
               '<text class="ts" x="10" y="1340" text-anchor="start">Mountain Bike, or Surface\'s MTB levels.</text>')
    html = rep(html, ", whichever is harder. <span class=\"cite\">",
               ", whichever is harder. Surface's MTB choices are on Default, Trailmaxxing, Group Ride, Fast, Cargo"
               " Bike, Novice and Tandem: Easy MTB trails opens unrated and Green trails, and MTB trails up to Level 2,"
               " 3 or 4 every trail up to that level. <span class=\"cite\">")

    # Mountain Bike: subheads, no dated attribution, the UI's label.
    html = rep(html, "4; Gravel and Paved only ride no mountain-bike trail.",
               "4; Paved and gravel or Paved only rides no mountain-bike trail.")
    html = rep(html, "Not shown with Gravel or Paved only.", "Not shown with Paved and gravel or Paved only.")
    html = rep(html, "(the owner's call; 0.75 is our default, not measured)", "(0.75 is our default, not measured)")
    html = rep(html, "(the owner, 2026-12-11; the 7 is our default, not measured)", "(the 7 is our default, not measured)")
    start = html.index('<h2 id="mtb">')
    body = html.index('<div class="more-body">\n', start) + len('<div class="more-body">\n')
    html = html[:body] + "<h3>Trail levels and trail seeking</h3>\n" + html[body:]
    html = rep(html, "<li><strong>Connecting roads:</strong> LTS 1 and 2 freely.",
               "</ul>\n<h3>Roads between trails</h3>\n<ul>\n<li><strong>Connecting roads:</strong> Level of Traffic Stress"
               " (LTS) 1 and 2 freely.")
    html = rep(html, "<li><strong>Loop:</strong> plans a loop from your start,",
               "</ul>\n<h3>Loops, wet trails and ending early</h3>\n<ul>\n<li><strong>Loop:</strong> plans a loop from your start,")
    html = rep(html, "<p>In Mountain Bike, trails up to your hardest level are drawn",
               "<h3>How trails look</h3>\n<p>In Mountain Bike, trails up to your hardest level are drawn")

    # Mountain Goat.
    goat_box = """<div class="table-wrap" tabindex="0" role="region" aria-label="Mountain Goat's climb search">
<table>
<caption>Mountain Goat's climb search</caption>
<thead><tr><th scope="col">Rule</th><th scope="col">Value</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Longest route, hills slider at 100 (its start)</th><td>1.5 times the most direct one</td><td>Our default</td></tr>
<tr><th scope="row">Longest route, hills slider at 50</th><td>1.25 times</td><td>Our default</td></tr>
<tr><th scope="row">A sustained climb</th><td>3% or more, gaining at least 40 ft [12 m]</td><td>Our default, not measured</td></tr>
<tr><th scope="row">Climbing an extra mile must add</th><td>79 ft [15 m a km], half of a 3% grade</td><td>Our default, not measured</td></tr>
<tr><th scope="row">A shorter rise, counted at half</th><td>2% or more over at least 500 ft [150 m], gaining 16 ft [5 m] or more</td><td>Our default, not measured</td></tr>
<tr><th scope="row">A climb is asked for only if its estimated route uses</th><td>at most 85% of the budget</td><td>Our default, not measured</td></tr>
<tr><th scope="row">Asks</th><td>up to twelve, three at once, within 8 seconds</td><td>Our default, not measured</td></tr>
<tr><th scope="row">Busy-road limit</th><td>more than 160 ft [50 m] of extra LTS 4 or Avoid gives way to a calmer route that climbs at least 80% as much</td><td>Our default, not measured</td></tr>
</tbody>
</table>
</div>
<p>It asks the router for routes, adds routes through categorized climbs near your line and the plain road route
between the same two points, and picks the one whose climbing is worth most. A route's extra turns, junction waits
and busy roads count as extra miles too; where no route earns its extra miles, you get the direct one. It asks first
for the climbs worth most for their extra distance; a climb that turns back from your end is counted with its own
length again, since it is ridden back down. It asks single climbs before a pair, and replaces a route that comes back
too long or doubling back with the next climb.</p>
<p>On a loop, or with stops, it looks along each leg between your points, within that leg's share of the budget,
and asks the best of each leg together too; it also asks the router for other routes along each leg, up to three
legs, since the router offers those only between two points. A loop's way back that rides a climb it went looking
for is kept as it is. A route weighed against the busy-road limit counts its sustained climbs alone: the half
credit for shorter rises does not count for it, so rolling road is not a reason to ride a heavy-traffic one.
LTS 4 and Avoid are the two busiest levels (see <a href="/about/stress.html#levels">Stress ratings</a>).</p>"""
    html = restructure(
        html, "goat", "Mountain Goat: for climbs",
        """<p>Mountain Goat looks for climbs. It compares the direct route with routes through nearby categorized
climbs, and picks the one whose climbing is worth the extra distance, up to half again as long. It avoids busy
roads where a calmer route climbs nearly as much.</p>""",
        fig=_goat_fig(), box_top=goat_box)

    # Gravel.
    html = restructure(
        html, "gravel", "Gravel: for mixed surfaces",
        """<p>Gravel mixes pavement with gravel and dirt. Unpaved roads cost nothing extra, and it will go up to a
quarter longer to ride more of them, but never onto busier roads.</p>""",
        box_top="""<ul>
<li><strong>Bike:</strong> it plans with the router's cyclocross bike type <span class="cite">(<a href="#ref-11" aria-label="Source 11">11</a>)</span>, which takes gravel in its stride. Unpaved roads and paths cost nothing extra, so a gravel road competes with pavement on distance and traffic alone.</li>
<li><strong>Search:</strong> between two points, and on a loop's way out, it looks for gravel roads, towpaths and dirt paths near the line and keeps the route with the largest unpaved share, up to 1.25 times as long as the direct one.</li>
<li><strong>Limits:</strong> it does not ask for a stretch that would add under a quarter mile [0.4 km] of dirt. It leaves the direct route only for at least a quarter mile [0.4 km] more unpaved, at least as much as the extra distance, and never for busier roads. These figures are our defaults, not measured.</li>
<li><strong>Trails:</strong> it may ride unrated trails and Green trails.</li>
<li><strong>Traffic slider:</strong> starts at 70, as on Default.</li>
</ul>""")

    # Trail ratings: a plain paragraph first; IMBA's own rating system cited.
    html = rep(html, '<h2 id="ratings">Trail ratings and who may ride them</h2>\n',
               '<h2 id="ratings">Trail ratings and who may ride them</h2>\n'
               "<p>OpenStreetMap mappers rate trails on two scales. RouteMaker merges them into four levels, Green to"
               " Red, and takes the harder one when they differ. A trail with no rating is drawn brown.</p>\n")
    html = rep(html, "black diamond (extremely difficult) <span class=\"cite\">(<a href=\"#ref-2\" aria-label=\"Source 2\">2</a>)</span>.",
               f"black diamond (extremely difficult) {C(2, IMBA_N)}.")
    html = rep(html, '. Also: <a href="https://www.imba.com/">IMBA</a>.</li>', ".</li>")
    html = rep(html, "</ol>\n<p class=\"next\">", f'  <li id="ref-{IMBA_N}">{sources.cite("imba_trail_solutions")}</li>\n</ol>\n<p class="next">')

    # Tapping a trail: lead with what the panel shows.
    html = restructure(
        html, "tap", "Tapping a trail",
        """<p>Tap a trail to see what it is like: its surface, its difficulty and what that is based on, an
elevation profile, and which ride types may use it. Trails show with Layers, Trails and terrain,
Mountain-bike trails.</p>""",
        box_top="""<h3>When trails show</h3>
<p>Trails show from zoom 12; farther out, each trail area has a badge (park name, miles, a bar by difficulty):
tap it to zoom in. In the Mountain Bike ride type they show at every zoom: below zoom 12 each is one thin solid
line in its level's color (Not rated in dark brown), with no white edge or trail signs. While they show, a small
key under the zoom buttons lists each look: Unrated, 1 Green, 2 Blue, 3 Black and 4 Red. The key is not shown in
Go; the Layers sheet has it there.</p>
<h3>What the panel shows</h3>""")

    # The Climbs layer.
    html = restructure(
        html, "climbs", "The Climbs layer",
        """<p>The Climbs layer marks every categorized climb a bike may ride, with a symbol at its top. The number
is its category, from 5 (smallest) to 1, then HC (the biggest). The shape shows how steep it is, and the color what
it is ridden on. Mountain Goat turns the layer on and uses the same climbs.</p>""")
    html = rep(html, "A long gentle\nclimb and a short steep one can share a category, so the shape tells them apart.</li>",
               "A circle is gentle (under 4%), a square moderate (4% to 7.9%) and a diamond steep (8% or more). A long"
               " gentle\nclimb and a short steep one can share a category, so the shape tells them apart.</li>")
    html = rep(html, "<p>Once the climb list is next rebuilt, each climb is named from OpenStreetMap",
               "<p>Each climb is named from OpenStreetMap")
    html = rep(html, "<li><strong>Minimums:</strong> at least 0.31 mi [500 m] long and at least 1% on average. Rail trails\n"
               "can count. Garmin's minimum grade is 3%.</li>",
               "<li><strong>Minimums:</strong> at least 0.31 mi [500 m] long, as Garmin's ClimbPro <span class=\"cite\">"
               "(<a href=\"#ref-8\" aria-label=\"Source 8\">8</a>)</span>, and at least 1% on average (owner's choice;"
               " Garmin's minimum grade is 3%), so rail trails can count.</li>")

    # Starting settings: Gravel's traffic start, and the hills row in slider positions.
    html = rep(html, "<tr><th scope=\"row\">Traffic slider starts</th><td>40</td><td>40</td><td>80</td></tr>",
               "<tr><th scope=\"row\">Traffic slider starts</th><td>70</td><td>40</td><td>80</td></tr>")
    html = rep(html, "<tr><th scope=\"row\">Hills slider starts</th><td>8%</td><td>100, seeks climbs</td><td>12%</td></tr>",
               "<tr><th scope=\"row\">Hills slider starts</th><td>0: climbs cost extra above 8%</td><td>100: seeks climbs</td>"
               "<td>50: climbs cost extra above about 11.5%</td></tr>")
    html = rep(html, "<p>Paces are only for estimating times.</p>",
               "<p>Paces are only for estimating times. The hills slider sets the grade past which a climb costs extra"
               " effort, in a straight line from 1% at −100 through 8% at 0 to 15% at 100 (owner's choice); on Mountain"
               " Goat its right half seeks climbs instead.</p>")
    html = span(html, '<div class="short">\n<p><strong>Note on map data</strong></p>', "</div>\n", "")
    return html


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    for old, new, n in PATCHES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    if name == "stress":
        html = _stress(html)
    elif name == "trails":
        html = _trails(html)
    return html
