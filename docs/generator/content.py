import math
from html import escape
import textwrap
import common
# v0.12.4 (#500): DDOT's project advisories are closures in force too, read by hand.
ALERTS_SUB = "MPD, AlertDC, DDOT projects" if common.DDOT_ADV else "MPD, AlertDC"
DC_PROJECTS = "DDOT project advisories' closures, " if common.DDOT_ADV else ""
# v0.13.0 (#570): Purple Line construction closures, in Montgomery and Prince George's.
PURPLE_CELL = "; Purple Line construction closures" if common.PURPLE else ""
# v0.17.0 (#853): WSSC Water planned work on the Potential closures layer.
WSSC_CELL = "; WSSC Water planned work (Plan's Potential closures layer only)"
from common import NARROW_W, arrow, box, figure, lts_cell, path_arrow, swatch, table, text


# ---- Phone layouts: helpers for the narrow drawings (NARROW_W wide, larger type) --------------
# Roughly how many characters fit a line, per unit of width, at the narrow sizes: bold 15.5 px, plain
# 15.5 px and small 14 px.
NCH = {"tb": 8.3, "t": 7.6, "ts": 7.0}


def nwrap(s, w, cls="ts"):
    """Split s into lines that fit w units at the narrow size of cls."""
    return textwrap.wrap(s, max(8, int(w / NCH[cls]))) or [""]


def ntext(x, y, s, cls="ts", anchor="start", w=NARROW_W - 20, lh=20):
    """Wrapped text from baseline y; returns (svg, the baseline after the last line)."""
    lines = s if isinstance(s, list) else nwrap(s, w, cls)
    out = [text(x, y + i * lh, line, cls, anchor) for i, line in enumerate(lines)]
    return "\n".join(out), y + len(lines) * lh


def nbox(x, y, w, head, body=(), cls="bx", hcls="tb", bcls="ts", min_h=0):
    """A box for a narrow drawing: a wrapped heading and wrapped body lines, centred; returns (svg, height).
    head and each body item may be a string (wrapped) or a list of lines (kept as given)."""
    lines = []
    for item, c in ([(head, hcls)] if head else []) + [(b, bcls) for b in body]:
        for line in (item if isinstance(item, list) else nwrap(item, w - 20, c)):
            lines.append((line, c))
    h = max(20 * len(lines) + 20, min_h)
    top = y + 25 + (h - 20 * len(lines) - 20) / 2
    out = [f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="6"/>']
    for i, (line, c) in enumerate(lines):
        out.append(f'<text class="{c}" x="{x + w / 2}" y="{top + i * 20:g}" text-anchor="middle">{escape(line)}</text>')
    return "\n".join(out), h


def nflow(fid, items, y=8, x=10, w=NARROW_W - 20, gap=28):
    """Boxes stacked top to bottom with an arrow between each; items are (head, body, cls).
    Returns (svg, the y below the last box)."""
    out = []
    for i, (head, body, cls) in enumerate(items):
        if i:
            out.append(arrow(fid, x + w / 2, y + 2, x + w / 2, y + gap - 3))
            y += gap
        s, h = nbox(x, y, w, head, body, cls)
        out.append(s)
        y += h
    return "\n".join(out), y

def make(c):
    # ---- Figure: overview --------------------------------------------------------------------
    F = "overview"
    ov = []
    ov.append(box(10, 20, 170, 58, ["Map data", "OpenStreetMap"]))
    ov.append(box(10, 92, 170, 58, ["Agency ratings", "MoCo, DDOT, MDOT SHA"]))
    ov.append(box(10, 164, 170, 58, ["Street facts", "speeds, counts, lanes"]))
    ov.append(box(232, 78, 170, 86, ["Weekly rebuild", "rates every road", "LTS 1 to 4, 4.5, Avoid"], "bxa"))
    ov.append(box(454, 40, 170, 58, ["Stress map", "colours and dashes"]))
    ov.append(box(454, 144, 170, 58, ["Routing graph", "Valhalla"]))
    ov.append(box(454, 248, 170, 58, ["Live closures", "work zones, police"]))
    ov.append(box(676, 144, 150, 58, ["Your route", "Go, Plan, Ride"], "bxa"))
    for y in (49, 121, 193):
        ov.append(arrow(F, 182, y, 230, 121))
    ov.append(arrow(F, 404, 110, 452, 72))
    ov.append(arrow(F, 404, 130, 452, 172))
    ov.append(arrow(F, 626, 173, 674, 173))
    ov.append(path_arrow(F, "M626,277 L650,277 L650,190 L674,190"))
    ov.append(box(10, 248, 170, 58, ["Corrections", "approved by hand"], "bxa"))
    ov.append(path_arrow(F, "M182,277 L317,277 L317,166", dashed=True))
    ov.append(text(250, 296, "win over everything", "ts", "middle"))
    # Phone layout: inputs on a line down the left into the rebuild, then its two products, then the route.
    Fn = F + "-n"
    n = []
    for i, (a, b) in enumerate([("Map data", "OpenStreetMap"), ("Agency ratings", "MoCo, DDOT, MDOT SHA"),
                                ("Street facts", "speeds, counts, lanes")]):
        y = 8 + i * 62
        n.append(box(42, y, 268, 54, [a, b], lh=20))
        n.append(f'<path class="ar" d="M42,{y + 27} L24,{y + 27}"/>')
    n.append(box(42, 194, 268, 54, ["Corrections", "approved by hand"], "bxa", lh=20))
    n.append(path_arrow(Fn, "M24,35 L24,286"))
    n.append(path_arrow(Fn, "M150,250 L150,286", dashed=True))
    n.append(text(162, 274, "win over everything", "ts"))
    n.append(box(10, 290, 300, 74, ["Weekly rebuild", "rates every road", "LTS 1 to 4, 4.5, Avoid"], "bxa", lh=20))
    n.append('<path class="ar" d="M24,366 L24,473"/>')
    n.append(box(42, 384, 268, 54, ["Stress map", "colours and dashes"], lh=20))
    n.append(arrow(Fn, 24, 411, 40, 411))
    n.append(box(42, 446, 268, 54, ["Routing graph", "Valhalla"], lh=20))
    n.append(arrow(Fn, 24, 473, 40, 473))
    n.append(arrow(Fn, 90, 502, 90, 590))
    n.append(box(150, 516, 160, 54, ["Live closures", "work zones, police"], lh=20))
    n.append(arrow(Fn, 230, 572, 230, 590))
    n.append(box(10, 594, 300, 54, ["Your route", "Go, Plan, Ride"], "bxa", lh=20))
    narrow_overview = (656, "\n".join(n))
    fig_overview = figure(
        F, "From map data to your route",
        "Three kinds of input, OpenStreetMap map data, agency stress ratings and street facts such as "
        "speeds and traffic counts, feed a weekly rebuild that rates every road LTS 1 to 4, 4.5 or Avoid. "
        "Community corrections, approved by hand, feed the same rebuild and win over everything. The "
        "rebuild produces the stress map and the routing graph. The routing graph, together with live "
        "closures, produces your route in Go, Plan or a ride.",
        840, 330, "\n".join(ov),
        "The whole system in one picture. The <a href=\"/about/architecture.html\">architecture page</a> has the detail.",
        narrow=narrow_overview,
    )

    # ---- Figure: priority ladder -------------------------------------------------------------
    F = "priority"
    pr = []
    # Since 2026-11-13 no agency's level sets a road's (agency_lts.COMPARISON_ONLY); the pages say so
    # from v0.41.0, with the agencies off the ladder.
    steps = [
        ("1. Community input", "Approved corrections, and the 2026 review of every road"),
        ("2. The LTS formula", "RouteMaker's own reading of the published LTS tables"),
    ] if common.V410 else [
        ("1. Community input", "Corrections from riders and the owner, each approved by hand"),
        ("2. Local agency rating", "Montgomery County Planning; DDOT in the District"),
        ("3. State agency rating", "Maryland DOT State Highway Administration"),
        ("4. The LTS formula", "RouteMaker's own reading of the published LTS tables"),
    ]
    for i, (a, b) in enumerate(steps):
        y = 14 + i * 70
        x = 20 + i * 36
        pr.append(box(x, y, 500, 52, [a, b], "bxa" if i == 0 else "bx"))
        if i < len(steps) - 1:
            pr.append(arrow(F, x + 250, y + 52, x + 250, y + 68))
    pr.append(text(660, 40, "Wins", "tb"))
    bottom = 10 + len(steps) * 70
    pr.append(path_arrow(F, f"M672,50 L672,{bottom - 75}"))
    pr.append(text(660, bottom - 50, "Used only when", "ts"))
    pr.append(text(660, bottom - 35, "nothing above it", "ts"))
    pr.append(text(660, bottom - 20, "rates the road", "ts"))
    n = [text(10, 22, "Wins", "tb")]
    y = 34
    for i, (a, b) in enumerate(steps):
        if i:
            n.append(arrow(F + "-n", 177, y + 2, 177, y + 25))
            y += 28
        sb, h = nbox(44, y, 266, a, [b], "bxa" if i == 0 else "bx")
        n.append(sb)
        y += h
    n.append(path_arrow(F + "-n", f"M22,32 L22,{y - 4}"))
    sb, y = ntext(10, y + 24, ["Used only when nothing above it", "rates the road"], "ts")
    n.append(sb)
    narrow_priority = (y, "\n".join(n))
    fig_priority = figure(
        F, "Which rating wins",
        "Two sources of a rating, in order. First, community input: approved corrections, and the 2026 "
        "review of every road. Second, RouteMaker's own formula from the published LTS tables, used only "
        "when no community input rates the road." if common.V410 else
        "Four sources of a rating, in order. First, community input: corrections from riders and the owner, "
        "each approved by hand. Second, a local agency's rating: Montgomery County Planning, or DDOT in the "
        "District. Third, a state agency's rating: Maryland DOT State Highway Administration. Fourth, "
        "RouteMaker's own formula from the published LTS tables. A source lower down is used only when "
        "nothing above it rates the road.",
        770, bottom, "\n".join(pr),
        ("The first source that rates a road decides its level. Montgomery County's, DDOT's and Maryland "
         "SHA's ratings are shown beside ours on the road panel, never used as the level; a road Maryland SHA "
         "rates 5 (bicycles prohibited) is closed to bikes. " if common.V410 else
         "The first source that rates a road decides its level. The road panel lists every rating a road has "
         "and says which one is used. ") + (
            ("Two rules sit above the formula: " if common.V410 else
             "Two rules sit above the agency ratings and the formula: ") + "a rural road open to cars is at least LTS 2, "
            "and an alley or other service road open to cars is at least LTS 1.5, unless a correction for that "
            "road sets its level." if common.V170 else
            "One rule sits above them all: a rural road open to cars is at least LTS 2, "
            "whichever source rates it."),
        narrow=narrow_priority,
    )

    # ---- Figure: mixed traffic grid ----------------------------------------------------------
    F = "mixed"
    mx = []
    speeds = ["20 mph [32 km/h] or less", "25 mph [40 km/h]", "30 mph [48 km/h]", "35 mph [56 km/h] or more"]
    grid = [(1, 2), (2, 3), (3, 4), (4, 4)]
    mx.append(text(300, 20, "One lane each way", "tb", "middle"))
    mx.append(text(470, 20, "Two or more lanes each way", "tb", "middle"))
    for i, (sp, (a, b)) in enumerate(zip(speeds, grid)):
        y = 32 + i * 44
        mx.append(text(210, y + 26, sp, "t", "end"))
        mx.append(lts_cell(220, y, 160, 40, a))
        mx.append(lts_cell(390, y, 160, 40, b))
    def ngrid(title, cols, rows):
        n = []
        sb, y = ntext(10, 22, title, "tb")
        n.append(sb)
        for j, col in enumerate(cols):
            for k, line in enumerate(col):
                n.append(text(85 + j * 155, y + 6 + k * 20, line, "tb", "middle"))
        y += 6 + len(cols[0]) * 20
        for lab, a, b in rows:
            n.append(text(10, y + 10, lab, "t"))
            n.append(lts_cell(10, y + 20, 145, 40, a))
            n.append(lts_cell(165, y + 20, 145, 40, b))
            y += 76
        return y, "\n".join(n)

    fig_mixed = figure(
        F, "Streets with no bike lane: speed and lanes",
        "A grid of the level for a street with no bike facility. At 20 mph [32 km/h] or less: LTS 1 with one lane each "
        "way, LTS 2 with more. At 25 mph [40 km/h]: LTS 2 and LTS 3. At 30 mph [48 km/h]: LTS 3 and LTS 4. At 35 mph [56 km/h] or more: "
        "LTS 4 either way.",
        570, 250, text(10, 20, "Table A. No bike lane: you ride in the traffic lane", "tb") + '<g transform="translate(0,34)">' + "\n".join(mx) + "</g>",
        "Table A is for a street where you share the lane with cars, from Furth's tables" + c("furth") + ". Traffic volume then moves a two-lane road "
        "one level (below). Inside an urban area a multi-lane street is read on the one-lane row, but never "
        "below LTS 3.",
        narrow=ngrid("Table A. No bike lane: you ride in the traffic lane",
                     [["One lane", "each way"], ["Two or more", "lanes each way"]],
                     [(sp, a, b) for sp, (a, b) in zip(speeds, grid)]),
    )

    # ---- Figure: bike lane grid --------------------------------------------------------------
    F = "lane"
    ln = []
    rows = [
        ("Under 30 mph [48 km/h], one lane", 1, 2),
        ("30 mph [48 km/h], or 2+ lanes", 2, 3),
        ("35 mph [56 km/h]", 3, 3),
        ("40 mph [64 km/h] or more", 4, 4),
    ]
    if common.V150:
        # A decent lane, or a paved shoulder of 5 ft or more, at 40 mph is LTS 3 (stress.py DECENT_LANE_MAX_MPH; #630).
        rows[-1:] = [("40 mph [64 km/h]", 3, 3), ("45 mph [72 km/h] or more", 4, 4)]
    ln.append(text(345, 20, "Adequate lane", "tb", "middle"))
    ln.append(text(515, 20, "Narrow lane", "tb", "middle"))
    for i, (lab, a, b) in enumerate(rows):
        y = 32 + i * 44
        ln.append(text(255, y + 26, lab, "t", "end"))
        ln.append(lts_cell(265, y, 160, 40, a))
        ln.append(lts_cell(435, y, 160, 40, b))
    fig_lane = figure(
        F, "Streets with a painted bike lane",
        "A grid of the level for a street with a painted bike lane. Under 30 mph [48 km/h] with one lane: LTS 1 if the "
        "lane is adequate, LTS 2 if narrow. At 30 mph [48 km/h], or with two or more lanes each way: LTS 2 and LTS 3. At 35 mph [56 km/h]: LTS 3 "
        "either way. " + ("At 40 mph [64 km/h], with fewer than three lanes each way: LTS 3 either way, unless the lane is "
                          "mapped narrower than 5 ft [1.5 m]. At 45 mph [72 km/h] or more: LTS 4 either way."
                          if common.V150 else "At 40 mph [64 km/h] or more: LTS 4 either way."),
        605, 294 if common.V150 else 250, text(10, 20, "Table B. A painted bike lane: you ride beside the traffic", "tb") + '<g transform="translate(0,34)">' + "\n".join(ln) + "</g>",
        "Table B is for a street with a painted bike lane" + c("furth") + ". The lane gives you your own space, so the same speed rates calmer than in Table A. Adequate means at least 15 ft [4.6 m] of lane and parking together "
        "beside parked cars, or at least 5.6 ft [1.7 m] with no parking. When the width or the parking is not "
        "mapped, RouteMaker assumes the worse case. A protected bike lane or a trail is LTS 1."
        + (" At 40 mph [64 km/h] a lane earns LTS 3 only on a road with fewer than three through lanes each way, and "
           "only if it is buffered or not mapped narrower than 5 ft [1.5 m]; otherwise it is LTS 4. A paved shoulder at "
           "least 5 ft [1.5 m] wide earns the same LTS 3 at 40 mph [64 km/h] on a road with fewer than three through lanes each way. From 45 mph [72 km/h] a lane or shoulder earns nothing."
           if common.V150 else ""),
        narrow=ngrid("Table B. A painted bike lane: you ride beside the traffic",
                     [["Adequate lane"], ["Narrow lane"]], rows),
    )

    # ---- Figure: formula steps ---------------------------------------------------------------
    F = "steps"
    st = []
    labels = [
        ("Trail, path or protected lane?", "LTS 1"),
        ("Speed", "posted limit, else a cautious default"),
        ("Bike lane or shoulder?", "lane table; else mixed-traffic table"),
        ("Traffic volume", "quiet: one level down; busy: one up"),
        ("Road type floors", "main roads at least LTS 3"),
        (("Rural and service floors", "rural roads at least LTS 2; service roads 1.5") if common.V170 else
         ("Rural floor", "rural roads open to cars at least LTS 2")),
        ("Surface", "dirt, grass or rough: not LTS 1"),
    ]
    for i, (a, b) in enumerate(labels):
        y = 10 + i * 58
        st.append(box(10, y, 420, 44, [a, b]))
        if i < len(labels) - 1:
            st.append(arrow(F, 220, y + 44, 220, y + 56))
    fig_steps = figure(
        F, "The formula, step by step",
        "Seven steps in order. One: a trail, path or protected bike lane (a curb, parked cars or a barrier) is LTS 1. Two: speed, the posted "
        "limit or else a cautious default. Three: a bike lane or shoulder is read on the bike-lane table, "
        "otherwise the mixed-traffic table. Four: traffic volume moves a quiet road one level down and a busy "
        "one level up. Five: road-type floors keep main roads at LTS 3 or above. Six: rural roads open to cars "
        "are at least LTS 2" + (", and alleys and other service roads open to cars at least LTS 1.5" if common.V170 else "")
        + ". Seven: a rough surface keeps a road out of LTS 1.",
        440, 412, "\n".join(st),
        "Where a fact is missing, every step assumes the more stressful answer and records that it did.",
        narrow=(lambda sb, y: (y + 8, sb))(*nflow(F + "-n", [(a, [b], "bx") for a, b in labels], gap=24)),
    )

    def nbars(items, top):
        """A bar chart for a narrow drawing: each item's label, its value, then its bar, full width."""
        n = []
        y = 8
        for lab, val, v in items:
            sb, y = ntext(18, y + 16, lab, "t", w=294)
            n.append(sb)
            n.append(text(18, y - 2, val, "ts"))
            n.append(f'<rect class="fillacc" x="11" y="{y + 6}" width="{max(v * 296 / top, 2):.1f}" height="16" rx="2"/>')
            y += 34
        n.append(f'<line class="axis" x1="10" y1="4" x2="10" y2="{y}"/>')
        return y + 8, "\n".join(n)

    # ---- Figure: junction bars ---------------------------------------------------------------
    F = "junction"
    jb = []
    bars = [
        ("Cross LTS 4 from a stop sign", 4000),
        ("Cross LTS 3 from a stop sign", 1600),
        ("Left turn across LTS 4 traffic", 4000),
        ("Left turn across LTS 3 traffic", 800),
        ("Cross LTS 4 at a signal", 600),
        ("Cross LTS 3 at a signal", 150),
        ("All-way stop", 75),
    ]
    scale = 330 / 4000
    for i, (lab, ft) in enumerate(bars):
        y = 14 + i * 34
        jb.append(text(250, y + 18, lab, "t", "end"))
        w = max(ft * scale, 2)
        jb.append(f'<rect class="fillacc" x="260" y="{y + 4}" width="{w:.1f}" height="20" rx="2"/>')
        mi = ft / 5280
        jb.append(text(266 + w, y + 19, f"{ft:,} ft [{ft * 0.3048:,.0f} m], {mi:.2f} calm mi", "ts"))
    jb.append(f'<line class="axis" x1="260" y1="8" x2="260" y2="{14 + len(bars) * 34}"/>')
    RUSH = ("(rush hour 1.25 times, or 2 times where you give way to an LTS 4 or Avoid road that no signal "
            "stops, and then crossing, joining or turning left across it costs at least 1.86 calm mi [3.0 km], ten "
            "minutes of riding; weekends 0.85, night 0.5 in towns)." if common.V12 else
            "(rush hour 1.25 times, weekends 0.85, night 0.5 in towns).")
    fig_junction = figure(
        F, "What a junction costs, before adjustments",
        "Horizontal bars of the base cost of junctions in feet of quiet street. Crossing an LTS 4 road from "
        "a stop sign: 4,000 ft [1,219 m], 0.76 calm miles. Crossing LTS 3 from a stop sign: 1,600 ft [488 m]. A left turn "
        "across LTS 4 traffic: 4,000 ft [1,219 m]; across LTS 3: 800 ft [244 m]. Crossing LTS 4 at a signal: "
        "600 ft [183 m]; LTS 3 at a signal: 150 ft [46 m]. An all-way stop: 75 ft [23 m].",
        840, 14 + len(bars) * 34 + 8, "\n".join(jb),
        "Base costs, then multiplied by the crossed road's speed, lanes and traffic, and by the time of day "
        + RUSH + " A median refuge cuts a crossing to 0.75 "
        "times and a marked trail crossing to half. No junction costs more than 2 calm miles [3.2 km]. "
        "Derived from the crossing tables of Oregon DOT and the Mineta report" + c("odot", "mekuria")
        + " and the route-choice studies" + c("broach", "zimmermann", "skov", "caviedes") + ".",
        narrow=nbars([(lab, f"{ft:,} ft [{ft * 0.3048:,.0f} m], {ft / 5280:.2f} calm mi", ft) for lab, ft in bars], 4000),
    )

    # ---- Figure: slider -----------------------------------------------------------------------
    F = "slider"
    sl = []
    X0, X1, Y0, Y1 = 60, 760, 220, 30


    def sx(v):
        return X0 + (X1 - X0) * v / 100


    def sy(v, top):
        return Y0 - (Y0 - Y1) * v / top


    for v in range(0, 101, 10):
        sl.append(f'<line class="grid" x1="{sx(v)}" y1="{Y1}" x2="{sx(v)}" y2="{Y0}"/>')
        sl.append(text(sx(v), Y0 + 18, str(v), "ts", "middle"))
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        sl.append(f'<line class="grid" x1="{X0}" y1="{sy(v, 1):.1f}" x2="{X1}" y2="{sy(v, 1):.1f}"/>')
        sl.append(text(X0 - 6, sy(v, 1) + 4, f"{v:g}", "ts", "end"))
    for v in (0, 5, 10):
        sl.append(text(X1 + 6, sy(v, 10) + 4, str(v), "ts"))
    sl.append(f'<line class="axis" x1="{X0}" y1="{Y0}" x2="{X1}" y2="{Y0}"/>')
    sl.append(f'<line class="axis" x1="{X0}" y1="{Y1}" x2="{X0}" y2="{Y0}"/>')
    use_roads = [(s, (1 - (s * 90 / 70) / 100) if s <= 70 else (1 - (90 + s - 70) / 100) if s <= 80 else 0.0) for s in range(0, 101)]
    import math
    calm = [(s, 0.0 if s <= 80 else 10 * math.expm1(3 * (s - 80) / 20) / math.expm1(3)) for s in range(0, 101)]
    sl.append('<path class="ln" d="' + " ".join(f"{'M' if i == 0 else 'L'}{sx(s):.1f},{sy(u, 1):.1f}" for i, (s, u) in enumerate(use_roads)) + '"/>')
    sl.append('<path class="ln2" d="' + " ".join(f"{'M' if i == 0 else 'L'}{sx(s):.1f},{sy(r, 10):.1f}" for i, (s, r) in enumerate(calm)) + '"/>')
    for s, lab in ((10, "Fast"), (40, "Group" if common.V300 else "Group, Gravel"), (70, "Default"), (80, "Bikeshare"), (100, "Calmest")):
        sl.append(f'<line class="ard" x1="{sx(s)}" y1="{Y1}" x2="{sx(s)}" y2="{Y0}"/>')
    sl.append(text(sx(10) + 4, 44, "Fast", "ts"))
    sl.append(text(sx(40) + 4, 44, "Group" if common.V300 else "Group, Gravel", "ts"))
    sl.append(text(sx(70) - 4, 44, "Default, Gravel" if common.V300 else "Default", "ts", "end"))
    sl.append(text(sx(80) + 4, 44, "Bikeshare", "ts"))
    sl.append(text(sx(100) - 14, 112, "Novice,", "ts", "end"))
    sl.append(text(sx(100) - 14, 126, "Trailmaxxing", "ts", "end"))
    sl.append(text(410, 258, "Traffic slider position (0 = direct, 100 = calmest)", "t", "middle"))
    sl.append('<path class="ln" d="M60,284 L100,284"/>')
    sl.append(text(108, 288, "Router's willingness to use roads (left scale, 0 to 1)", "t"))
    sl.append('<path class="ln2" d="M60,306 L100,306"/>')
    sl.append(text(108, 310, "Calm search: miles of detour accepted per mile of LTS 3 avoided (right scale, 0 to 10)", "t"))
    def narrow_slider():
        A0, A1, B0, B1 = 40, 270, 196, 20

        def nx(v):
            return A0 + (A1 - A0) * v / 100

        def ny(v, top):
            return B0 - (B0 - B1) * v / top

        n = []
        for v in range(0, 101, 20):
            n.append(f'<line class="grid" x1="{nx(v)}" y1="{B1}" x2="{nx(v)}" y2="{B0}"/>')
            n.append(text(nx(v), B0 + 20, str(v), "ts", "middle"))
        for v in (0, 0.5, 1.0):
            n.append(f'<line class="grid" x1="{A0}" y1="{ny(v, 1):.1f}" x2="{A1}" y2="{ny(v, 1):.1f}"/>')
            n.append(text(A0 - 6, ny(v, 1) + 5, f"{v:g}", "ts", "end"))
        for v in (0, 5, 10):
            n.append(text(A1 + 6, ny(v, 10) + 5, str(v), "ts"))
        for v in (10, 40, 70, 80, 100):
            n.append(f'<line class="ard" x1="{nx(v)}" y1="{B1}" x2="{nx(v)}" y2="{B0}"/>')
        n.append(f'<line class="axis" x1="{A0}" y1="{B0}" x2="{A1}" y2="{B0}"/>')
        n.append(f'<line class="axis" x1="{A0}" y1="{B1}" x2="{A0}" y2="{B0}"/>')
        n.append('<path class="ln" d="' + " ".join(f"{'M' if i == 0 else 'L'}{nx(v):.1f},{ny(u, 1):.1f}" for i, (v, u) in enumerate(use_roads)) + '"/>')
        n.append('<path class="ln2" d="' + " ".join(f"{'M' if i == 0 else 'L'}{nx(v):.1f},{ny(r, 10):.1f}" for i, (v, r) in enumerate(calm)) + '"/>')
        sb, y = ntext(NARROW_W / 2, B0 + 46, ["Traffic slider position", "(0 = direct, 100 = calmest)"], "t", "middle")
        n.append(sb)
        for cls, words in (
            ("ln", "Router's willingness to use roads (left scale, 0 to 1)"),
            ("ln2", "Calm search: miles of detour accepted per mile of LTS 3 avoided (right scale, 0 to 10)"),
            ("ard", "Where ride types start: Fast 10; Group 40; Default, Gravel 70; Bikeshare 80; Novice, Trailmaxxing 100" if common.V300 else
             "Where ride types start: Fast 10; Group, Gravel 40; Default 70; Bikeshare 80; Novice, Trailmaxxing 100"),
        ):
            y += 12
            n.append(f'<path class="{cls}" d="M10,{y - 5} L46,{y - 5}"/>')
            sb, y = ntext(56, y, s=words, cls="t", w=254)
            n.append(sb)
        return y, "\n".join(n)

    fig_slider = figure(
        F, "What the traffic slider does",
        "A line chart over slider positions 0 to 100. The router's willingness to use roads falls in a straight "
        "line from 1 at position 0 to 0.10 at 70 and reaches 0 at 80. Above 80 a second line, the calm "
        "search's rate, rises steeply from 0 to 10: at 85 it is 0.6, at 90 1.8, at 95 4.4 and at 100 10 miles "
        "of detour accepted per mile of LTS 3 avoided. Ride types start at: Fast 10, "
        + ("Group Ride 40, Default and Gravel 70," if common.V300 else "Group Ride and Gravel 40, Default 70,") + " Bikeshare 80, Novice and Trailmaxxing 100.",
        830, 322, "\n".join(sl),
        "The left half of the slider tunes the router itself (Valhalla's <code>use_roads</code>"
        + c("valhalla") + "). Past 80 the router is already as calm as it goes, so RouteMaker's own calm "
        "search takes over and trades real extra distance for less traffic. At 100 it ranks routes by the "
        "least LTS 4 and Avoid first, then the least LTS 3, then distance.",
        narrow=narrow_slider(),
    )

    # ---- Figure: closures --------------------------------------------------------------------
    F = "closures"
    cl = []
    WZ_BOX = ["Work zones, Maryland closures", "state feeds, counties and towns"] if common.V170 else ["State work zones", "Maryland and Virginia feeds"]
    cl.append(box(10, 10, 250, 50, WZ_BOX))
    cl.append(box(10, 70, 250, 50, ["Police and city alerts", ALERTS_SUB]))
    cl.append(box(10, 130, 250, 50, ["Reviewed closures", "confirmed by a RouteMaker reviewer"]))
    cl.append(box(10, 190, 250, 50, ["Road closed (in a ride)", "for that ride only"]))
    PERMITS_BOX = ["Permits and planned work", "may close a road some day"] if common.V170 else ["DDOT TOPS permits", "may close some time this month"]
    cl.append(box(10, 262, 250, 50, PERMITS_BOX))
    cl.append(box(10, 322, 250, 50, ["National Park Service alerts", "park-wide notices"]))
    # v0.12.3 (#488): the parks' deer-management closures, a Check before you go notice.
    deer = common.V123
    if deer:
        cl.append(box(10, 382, 250, 50, ["Deer-management closures", "Rock Creek Park, Montgomery Parks"]))
    cl.append(box(360, 95, 210, 60, ["Routes go around", "in Go, Plan and rides"], "bxa"))
    ny = 310 if deer else 280
    cl.append(box(360, ny, 210, 60, ["Never steer a route", "shown, never routed round"]))
    for y in (35, 95, 155, 215):
        cl.append(arrow(F, 262, y, 358, 125))
    for y in ((287, 347, 407) if deer else (287, 347)):
        cl.append(arrow(F, 262, y, 358, ny + 30))
    # v0.17.0: one more line for the Potential closures layer's longer name.
    extra = 16 if common.V170 else 0
    if common.V170:
        cl.append(text(590, ny + 20, "Permits, planned work:", "ts"))
        cl.append(text(590, ny + 36, "Plan's Potential closures", "ts"))
        cl.append(text(590, ny + 52, "layer, off by default", "ts"))
    else:
        cl.append(text(590, ny + 20, "Permits: Plan's DC permits layer,", "ts"))
        cl.append(text(590, ny + 36, "off by default", "ts"))
    cl.append(text(590, ny + 56 + extra, "NPS: a note on the route", "ts"))
    if deer:
        cl.append(text(590, ny + 76 + extra, "Deer: Check before you go,", "ts"))
        cl.append(text(590, ny + 92 + extra, "at a ride time in the window", "ts"))
    def narrow_closures():
        n = []
        y = 8
        for group, (head, sub), cls in (
            ([tuple(WZ_BOX), ("Police and city alerts", ALERTS_SUB),
              ("Reviewed closures", "confirmed by a RouteMaker reviewer"), ("Road closed (in a ride)", "for that ride only")],
             ("Routes go around", "in Go, Plan and rides"), "bxa"),
            ([tuple(PERMITS_BOX), ("National Park Service alerts", "park-wide notices")]
             + ([("Deer-management closures", "Rock Creek Park, Montgomery Parks")] if common.V123 else []),
             ("Never steer a route", "shown, never routed round"), "bx"),
        ):
            for a, b in group:
                sb, h = nbox(10, y, 300, a, [b])
                n.append(sb)
                y += h + 8
            n.append(arrow(F + "-n", 160, y - 6, 160, y + 20))
            y += 24
            sb, h = nbox(10, y, 300, head, [sub], cls)
            n.append(sb)
            y += h + 32
        y -= 6
        for line in ((("Permits, planned work: Plan's", "Potential closures layer, off by default") if common.V170
                      else ("Permits: Plan's DC permits layer,", "off by default")) + ("NPS: a note on the route",)
                     + (("Deer: Check before you go,", "at a ride time in the window") if common.V123 else ())):
            n.append(text(10, y, line, "ts"))
            y += 20
        return y, "\n".join(n)

    fig_closures = figure(
        F, "Which closures change a route",
        "Two groups. Routes go around closures from state work-zone feeds, "
        + ("Maryland's county and town closures, " if common.V170 else "") + "police and city alerts, closures "
        "confirmed by a RouteMaker reviewer, and the Road closed button during a ride. "
        + ("These never steer a route: DDOT TOPS permits and planned work by DDOT, DC Water and WSSC Water, shown only "
           "on Plan's Potential closures layer, which is off by default; National Park Service alerts, which are notes; "
           "and the parks' deer-management closures, a Check before you go notice when the ride time falls in its window."
           if common.V170 else
           "DDOT TOPS permits, National Park Service alerts and the parks' deer-management closures never steer a route: "
           "permits are shown only on Plan's DC permits layer, which is off by default, park alerts are notes, "
           "and a deer closure is a Check before you go notice when the ride time falls in its window."
           if common.V123 else
           "DDOT TOPS permits and National Park Service alerts never steer a route: permits are shown only on Plan's DC permits "
           "layer, which is off by default, and park alerts are notes."),
        800, 445 if common.V123 else 385, "\n".join(cl),
        "DDOT permits" + c("tops") + (" and planned work" + c("plannedwork") if common.V170 else "") + " are listed apart because they are not closures in force. The other feeds describe closures in force" + (" or posted with their dates" if common.V170 else "") + c(*((("wzdx", "dcalerts", "ddotadv") if common.DDOT_ADV and "ddotadv" in getattr(getattr(c, "__self__", None), "entries", {}) else ("wzdx", "dcalerts")) + (("mdclosures",) if common.V170 else ()))) + ".",
        narrow=narrow_closures(),
    )

    # ---- Figure: U-turn rule -----------------------------------------------------------------
    F = "uturn"
    ut = []
    ut.append('<path d="M60,140 L360,140" stroke="#57a06c" stroke-width="8" fill="none"/>')
    ut.append(f'<circle cx="300" cy="140" r="9" class="fillacc"/>')
    ut.append(text(300, 168, "You, heading east", "ts", "middle"))
    ut.append(path_arrow(F, "M310,140 L380,140"))
    ut.append(path_arrow(F, "M290,128 C200,90 140,90 80,110", dashed=True))
    ut.append(text(170, 72, "Route behind you: kept only if", "t", "middle"))
    ut.append(text(170, 88, "at least 0.5 mi [0.8 km] shorter", "t", "middle"))
    ut.append(path_arrow(F, "M380,140 C460,140 480,60 560,60 L700,60"))
    ut.append(text(560, 44, "Route ahead: the default", "t"))
    ut.append(text(470, 205, "A route that sets off 120 degrees or more from your heading counts as a U-turn.", "ts", "middle"))
    un = []
    un.append(text(10, 24, "Route behind you: kept only if", "t"))
    un.append(text(10, 44, "at least 0.5 mi [0.8 km] shorter", "t"))
    un.append('<path d="M14,140 L220,140" stroke="#57a06c" stroke-width="8" fill="none"/>')
    un.append(path_arrow(F + "-n", "M150,128 C110,74 70,74 24,96", dashed=True))
    un.append('<circle cx="160" cy="140" r="9" class="fillacc"/>')
    un.append(path_arrow(F + "-n", "M170,140 L230,140 C266,140 270,196 304,196"))
    un.append(text(130, 172, "You, heading east", "ts", "middle"))
    un.append(text(310, 226, "Route ahead: the default", "t", "end"))
    sb, uy = ntext(10, 266, "A route that sets off 120 degrees or more from your heading counts as a U-turn.", "ts")
    un.append(sb)
    fig_uturn = figure(
        F, "The U-turn rule when re-routing",
        "A rider heading east goes off route. RouteMaker plans on from the rider's heading, so the default new "
        "route continues ahead. A route that turns back, setting off 120 degrees or more from the heading, is "
        "used only if it is at least half a mile, 0.8 km, shorter, and then the first cue says Make a U-turn.",
        760, 220, "\n".join(ut),
        "Re-routing keeps your heading. A U-turn is offered only when it saves at least 0.5 mi [0.8 km], and the "
        "cue says so plainly.",
        narrow=(uy, "\n".join(un)),
    )

    # ---- Figure: MoCo vs MDOT ---------------------------------------------------------------
    F = "compare"
    cmp_rows = [
        ("Montgomery 2 or more levels stricter", 196, 6.8),
        ("Montgomery a half to 1.5 levels stricter", 510, 17.6),
        ("Same level", 1988, 68.7),
        ("Maryland a half to 1.5 levels stricter", 154, 5.3),
        ("Maryland 2 or more levels stricter", 45, 1.6),
    ]
    cp = []
    scale = 380 / 2000
    for i, (lab, mi, pct) in enumerate(cmp_rows):
        y = 12 + i * 34
        cp.append(text(330, y + 18, lab, "t", "end"))
        w = max(mi * scale, 2)
        cp.append(f'<rect class="fillacc" x="340" y="{y + 4}" width="{w:.1f}" height="20" rx="2"/>')
        cp.append(text(346 + w, y + 19, f"{mi:,} mi [{mi * 1.609344:,.0f} km], {pct}%", "ts"))
    cp.append(f'<line class="axis" x1="340" y1="8" x2="340" y2="{14 + len(cmp_rows) * 34}"/>')
    fig_compare = figure(
        F, "Montgomery County and Maryland ratings compared",
        "Horizontal bars over the 2,893 miles [4,656 km] of road in Montgomery County that both agencies rate. Montgomery "
        "rates 196 miles [315 km] two or more levels more stressful, 6.8 percent, and 510 miles [821 km] a half to one and a half "
        "levels more stressful, 17.6 percent. 1,988 miles [3,199 km], 68.7 percent, get the same level. Maryland rates 154 "
        "miles [248 km] a half to one and a half levels more stressful, 5.3 percent, and 45 miles [72 km] two or more levels "
        "more stressful, 1.6 percent.",
        880, 14 + len(cmp_rows) * 34 + 8, "\n".join(cp),
        "RouteMaker's own comparison, October 2026, over 2,893 mi [4,656 km] of road both agencies rate"
        + c("moco", "mdot") + ". They give the same level on 69% of it, and are within one and a half levels on 92%.",
        narrow=nbars([(lab, f"{mi:,} mi [{mi * 1.609344:,.0f} km], {pct}%", mi) for lab, mi, pct in cmp_rows], 2000),
    )


    # ---- Figures: our ratings against each agency's (v0.21.0) -------------------------------
    # The owner, 2026-11-05: "Also put comparison charts for each if the agencies in the
    # documentation". Numbers from `manage.py export_open_data` (its agency-comparison.json,
    # copied here as agency-comparison.json after a map update): over the roads both rate, the
    # agency's published level against the map's level (the owner: "I had the whole map
    # reviewed"). Arlington's comfort categories read 1 to 4 (the owner, 2026-11-05: "assuming
    # that LTS1 is "most comfortable" to LTS4 being "Not Recommended"").
    # No file, no section: the page stays as it was.
    agency_compare_section = ""
    _cmp_path = __file__.replace("content.py", "agency-comparison.json")
    import os as _os
    if common.V212 and _os.path.exists(_cmp_path):
        import json as _json
        _cmp = _json.load(open(_cmp_path))
        _labels = (
            ("agency_much_higher", "{a} 2 or more levels more stressful"),
            ("agency_higher", "{a} a half to 1.5 levels more stressful"),
            ("same", "Same level"),
            ("ours_higher", "RouteMaker a half to 1.5 levels more stressful"),
            ("ours_much_higher", "RouteMaker 2 or more levels more stressful"),
        )
        _cites = {"moco": "moco", "ddot": "ddot", "mdot-sha": "mdot"}
        _built = _cmp["built"]
        _figs = []
        for _key, _a in _cmp["agencies"].items():
            if not _a["miles"]:
                continue
            _short = {"moco": "Montgomery", "ddot": "DDOT", "mdot-sha": "Maryland SHA", "arlington": "Arlington"}.get(_key, _a["name"])
            if _key in _cites:
                _src = f"{_a['name']}'s published levels{c(_cites[_key])}"
                _note = ""
            else:
                # Named, not linked: the stress page's one external link is the sources page
                # (stressPage.test.ts); the layer's address is on Acknowledgements and in SOURCES.
                _src = "Arlington County's Bike Comfort Index ratings"
                _note = (" Arlington rates comfort, not stress: Most Comfortable, Comfortable, Less Comfortable and"
                         " Not Recommended are read as 1 to 4, and its unrated streets and trails are left out.")
            _rows = [(lab.format(a=_short), _a["buckets"][k]["miles"], _a["buckets"][k]["percent"]) for k, lab in _labels]
            _top = max(mi for _l, mi, _p in _rows) or 1
            _scale = 380 / _top
            _cp = []
            for i, (lab, mi, pct) in enumerate(_rows):
                y = 12 + i * 34
                _cp.append(text(330, y + 18, lab, "t", "end"))
                w = max(mi * _scale, 2)
                _cp.append(f'<rect class="fillacc" x="340" y="{y + 4}" width="{w:.1f}" height="20" rx="2"/>')
                _cp.append(text(346 + w, y + 19, f"{mi:,.0f} mi [{mi * 1.609344:,.0f} km], {pct}%", "ts"))
            _cp.append(f'<line class="axis" x1="340" y1="8" x2="340" y2="{14 + len(_rows) * 34}"/>')
            _same = _a["buckets"]["same"]["percent"]
            _near = round(_same + _a["buckets"]["agency_higher"]["percent"] + _a["buckets"]["ours_higher"]["percent"], 1)
            _desc = (
                f"Horizontal bars over the {_a['miles']:,.0f} miles [{_a['miles'] * 1.609344:,.0f} km] of road that "
                f"{_a['name']} and RouteMaker both rate. "
                + " ".join(f"{lab}: {mi:,.0f} miles [{mi * 1.609344:,.0f} km], {pct} percent." for lab, mi, pct in _rows)
            )
            _figs.append(figure(
                "agency-" + _key,
                f"RouteMaker's ratings and {_a['name']}'s compared" if _key in _cites
                else "RouteMaker's ratings and Arlington's comfort ratings compared", _desc,
                880, 14 + len(_rows) * 34 + 8, "\n".join(_cp),
                f"{_src} against RouteMaker's map levels, {_built}, over {_a['miles']:,.0f} mi "
                f"[{_a['miles'] * 1.609344:,.0f} km]. The same level on {_same}%; within one and a half levels on {_near}%."
                + _note,
                narrow=nbars([(lab, f"{mi:,.0f} mi [{mi * 1.609344:,.0f} km], {pct}%", mi) for lab, mi, pct in _rows], _top),
            ))
        if _figs:
            agency_compare_section = (
                '<h3 id="agency-compare">How our ratings compare with each agency\'s</h3>\n'
                "    <p>Each chart sets an agency's own published levels beside the level RouteMaker's map gave the same\n"
                "    roads on the chart's date, and counts the miles both rate. The two are not independent. Where\n"
                "    Montgomery County, DDOT or Maryland SHA rates a road, the map uses the first of those that does, unless a\n"
                "    correction or one of the DDOT rules comes first (<a href=\"#which-rating\">Which rating wins</a>), so much of the\n"
                "    agreement on those three charts is the map using the agency's level. Where they differ, the map's level\n"
                "    came from a correction, a DDOT rule or the formula. Arlington's index is not in that order at all,\n"
                "    though some of the owner's corrections there cite it, so its chart is the most independent of the four.\n"
                "    The <a href=\"#review\">2026 review</a> weighed agency ratings as evidence. RouteMaker's aim from\n"
                "    here on is to set a road's level from the best evidence without looking at the agency's rating, then\n"
                "    compare the two: a difference means a harder look, and a match supports the level.</p>\n"
                + "\n".join(_figs) + "\n    "
            )

    # ---- Figure: a real route compared ------------------------------------------------------
    # The base image is a 1200 x 1100 px render of the app's own map (Protomaps base map + the stress
    # layer) with both routes drawn on it, made on the owner's PC on 19 October 2026. Bounds W -77.05619,
    # S 38.86954, E -76.99281, N 38.91476, Web Mercator, north up; 1 mi = 352 px at this latitude.
    F = "example"


    def lbl(x, y, lines, anchor="start", big=False):
        cls = "maplbl" + (" mapbig" if big else "")
        return "\n".join(
            f'<text class="{cls}" x="{x}" y="{y + i * 30}" text-anchor="{anchor}">{escape(t)}</text>'
            for i, t in enumerate(lines)
        )


    ex = [
        '<image href="/about/route-example.webp" x="0" y="0" width="1200" height="1100"/>',
        lbl(150, 68, ["Dupont Circle (start)"], "start", True),
        lbl(928, 1020, ["Nationals Park (end)"], "end", True),
        lbl(625, 222, ["4.7 mi, solid blue:", "Q St, 15th St, 9th St"]),
        lbl(532, 352, ["4.4 mi, dashed orange: an LTS 4", "block of 18th St, then 17th St,", "L St, 11th St"], "end"),
        lbl(748, 752, ["Both: Pennsylvania Ave", "cycle track, then 4th St"]),
        '<rect x="30" y="1046" width="352" height="8" class="mapbar"/>',
        lbl(30, 1036, ["1 mi [1.6 km]"]),
        lbl(1190, 1090, ["\u00a9 OpenStreetMap contributors, Protomaps"], "end"),
    ]
    k = NARROW_W / 1200

    def pin(x, y, num):
        return (f'<circle cx="{x}" cy="{y}" r="10" fill="#ffffff" stroke="#111111" stroke-width="2"/>'
                f'<text class="tk" x="{x}" y="{y + 5}" text-anchor="middle">{num}</text>')

    en = [f'<image href="/about/route-example.webp" x="0" y="0" width="{NARROW_W}" height="{1100 * k:.1f}"/>']
    marks = [(50, 54, ["Dupont Circle (start)"]), (232, 268, ["Nationals Park (end)"]),
             (178, 82, ["4.7 mi, solid blue:", "Q St, 15th St, 9th St"]),
             (126, 104, ["4.4 mi, dashed orange: an LTS 4", "block of 18th St, then 17th St,", "L St, 11th St"]),
             (212, 200, ["Both: Pennsylvania Ave", "cycle track, then 4th St"])]
    for i, (x, y, _) in enumerate(marks):
        en.append(pin(x, y, i + 1))
    ey = 1100 * k + 30
    for i, (_, _, lines) in enumerate(marks):
        en.append(pin(20, ey - 5, i + 1))
        for j, line in enumerate(lines):
            en.append(text(40, ey + j * 20, line, "t"))
        ey += 20 * len(lines) + 12
    en.append(f'<rect x="10" y="{ey - 6}" width="{352 * k:.1f}" height="6" class="fillacc"/>')
    en.append(text(10 + 352 * k + 8, ey, "1 mi [1.6 km]", "t"))
    en.append(text(10, ey + 26, "\u00a9 OpenStreetMap contributors, Protomaps", "ts"))
    fig_example = figure(
        F, "Two routes for one trip, on the app's map",
        "A map of central Washington with two routes from Dupont Circle to Nationals Park, planned on 19 "
        "October 2026, drawn over the stress map. Both start on Massachusetts Avenue and finish on the "
        "Pennsylvania Avenue cycle track and 4th Street. The longer route, a solid blue line, goes up 18th "
        "Street to Q Street and down the 15th Street cycle track and 9th Street: 4.7 miles [7.5 km]. The shorter "
        "route, a dashed orange line, goes down one block of 18th Street rated LTS 4, then 17th Street, L Street "
        "and 11th Street: 4.4 miles [7.0 km].",
        1200, 1100, "\n".join(ex),
        "Both routes as RouteMaker's own route request planned them on 19 October 2026, drawn on the app's map of that week, "
        "with the stress map underneath in its usual colours. North is up. Routes change as the map and the "
        'ratings do. Base map &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap '
        'contributors</a>, drawn with <a href="https://protomaps.com">Protomaps</a>.',
        narrow=(ey + 36, "\n".join(en)),
    )

    # ---- Page body ---------------------------------------------------------------------------
    levels = table(
        "The levels, their words and their map colours",
        ["Level", "What it means", "Examples"],
        [
            [f"{swatch(1)}LTS 1", "Comfortable for everyone, including children", "Trails, protected bike lanes with a curb, parked cars or a barrier, very quiet slow streets"],
            [f"{swatch(2)}LTS 2", "Fine for adults", "Quiet streets; slower streets with a good bike lane; rural roads open to cars at best"],
            [f"{swatch(3)}LTS 3", "For experienced cyclists", "Busier or faster streets; most main roads with a painted lane"],
            [f"{swatch(4)}LTS 4", "High stress: busy, fast traffic", "Multi-lane roads at 35 mph [56 km/h] and more"],
            [f"{swatch(4.5)}LTS 4.5", "A very high-stress road", "Rural expressways, where often there is no way around"],
            [f"{swatch(5)}Avoid", "Technically legal, but not a real option", "Expressways in towns and suburbs; motorways that allow bikes"],
            ["Closed", "Bikes not allowed, or not clearly allowed", "Not drawn, never routed (see below)"],
        ],
    )

    halfsteps = table(
        "Half steps",
        ["Level", "Words in the road panel"],
        [
            ["1.5", "Probably comfortable for older children"],
            ["2.5", "Fine for most confident adults"],
            ["3.5", "Stressful even for experienced cyclists"],
            ["4.5", "A very high-stress road"],
        ],
    )

    extremes = table(
        "The widest disagreements, kept as test cases",
        ["Road", "Maryland", "County", "Length", "Why they differ, and what the case checks"],
        [
            ["Comus Road, Sugarloaf Mountain to Old Hundred Road", "LTS 2", "LTS 5", "1.8 mi [2.9 km]",
             "The widest real split on the same pavement. Maryland's formula scores an unstriped, "
             "low-traffic road low; the county counts its speed and the missing shoulder. Checks that the "
             "county wins and its 5 becomes 4.5, not Avoid."],
            ["Peach Tree, Partnership, Sugarland, Slidell, Watkins, Elmer School and other upcounty roads",
             "LTS 1", "LTS 3 to 4", "about 120 mi [190 km] in all",
             "The same cause on many rural roads. Checks that the county wins; the rural floor would stop "
             "an LTS 1 here even if Maryland's rating were used."],
            ["Whites Ferry Road, near Poolesville", "LTS 2", "LTS 4", "5.3 mi [8.5 km]",
             "The longest rural stretch two levels apart, for the same reason."],
            ["River Road (upper); Great Seneca Highway", "LTS 3", "LTS 5", "4.4 and 3.4 mi [7.1 and 5.5 km]",
             "Arterials the county calls very high stress. Checks they become 4.5, not Avoid."],
            ["Beach Drive; Brookeville and Gainsborough Roads", "LTS 4", "LTS 2",
             "3.9, 2.6 and 2.2 mi [6.3, 4.2 and 3.5 km]",
             "Rare cases where Maryland is stricter. Checks that the county's lower level is still used: "
             "a rating is lowered only with a clear reason, and the county's own data is one."],
            ["Short pieces of Old Columbia Pike, Veirs Mill Road, Georgia Avenue, Frederick Road and New "
             "Hampshire Avenue", "LTS 2", "LTS 5", "0.1 to 0.8 mi [0.2 to 1.3 km] each",
             "Probably not real disagreements: Maryland's 2 likely belongs to a service road, ramp or side "
             "path within the 49 ft [15 m] matching window. Inferred, not yet checked. Checks that matching "
             "never moves a side facility's rating onto the main road."],
            ["Ramps and freeways Maryland closes to bikes", "LTS 5", "Mostly 5", "16 mi [26 km] in all",
             "The two 5s mean different things. Checks that roads Maryland closes to bikes stay closed, "
             "even though the county's 5 alone would give 4.5."],
        ],
    )

    places = table(
        "What each place's data covers",
        ["Place", "Stress rating", "Street facts", "Traffic counts", "Closures", "Also"],
        [
            ["District of Columbia", "DDOT's LTS" + c("ddot"),
             "DC's street records: speed, lanes, one-way, bike lanes, parking", "DDOT" + c("counts"),
             ("DDOT permits and DDOT and DC Water planned work (Plan's Potential closures layer only), " if common.V170 else "DDOT permits (Plan layer only), ")
             + "police and AlertDC closures, " + DC_PROJECTS + "park notes" + c(*(("tops", "plannedwork", "dcalerts") if common.V170 else ("tops", "dcalerts"))),
             "Pavement condition" + c("pci") + "; 20 mph [32 km/h] default" + c("ddot20")],
            ["Montgomery County", "The county's LTS" + c("moco") + "; Maryland's on state roads, shown in the road panel",
             "OpenStreetMap" + c("osm"), "Maryland, state roads" + c("counts"), "Maryland work zones" + c("wzdx") + PURPLE_CELL + (WSSC_CELL if common.V170 else ""),
             "Rustic Roads on the Scenic layer"],
            ["Other Maryland counties, such as Prince George's, Howard and Anne Arundel",
             "Maryland's LTS on state roads" + c("mdot") + "; the formula elsewhere", "OpenStreetMap",
             "Maryland, state roads", "Maryland work zones" + (PURPLE_CELL + " (Prince George's)" if PURPLE_CELL else "") + ("; county and town closures where the county posts them (not Howard)" + c("mdclosures") if common.V170 else "") + ("; WSSC Water planned work in Prince George's (Plan's Potential closures layer only)" if common.V170 else ""), "Scenic Byways on the Scenic layer"],
            ["Baltimore City", "Maryland's LTS on state roads; the formula elsewhere",
             "OpenStreetMap, with the city's speeds, one-way streets, bike lanes and trails" + c("baltimore"),
             "Maryland, state roads", "Maryland work zones", ""],
            ["Virginia: Arlington, Fairfax and others", "The formula", "OpenStreetMap",
             "VDOT", "VDOT work zones", "Arlington's and Fairfax's maps for comparison only"],
            ["City of Alexandria", "The formula", "OpenStreetMap, with the city's recorded speed limits"
             + c("alexandria"), "VDOT", "VDOT work zones", ""],
        ],
    )

    example_table = table(
        "Dupont Circle to Nationals Park: the two routes",
        ["", "Longer route (solid blue)", "Shorter route (dashed orange)"],
        [
            ["Distance", "4.7 mi [7.5 km]", "4.4 mi [7.0 km]"],
            ["Way", "18th St north, Q St, 15th St cycle track, 9th St", "18th St south, 17th St, L St, 11th St"],
            ["LTS 4", "none", "one block of 18th St NW, about 400 ft [120 m]"],
            ["LTS 3", "5.5% of the way", "7.1% of the way"],
            ["Chosen by", "Default and Trailmaxxing", "Neither"],
        ],
    )

    agency = table(
        "How each agency's levels are read",
        ["Agency", "Area", "Their level", "Shown on the road panel as" if common.V410 else "RouteMaker reads it as"],
        [
            ["Montgomery County Planning" + c("moco"), "Montgomery County", "1 to 4, with half steps", "The same level"],
            ["Montgomery County Planning", "", "5", "LTS 4.5 (very high stress, but allowed), from the next map update; Avoid until then"],
            ["DDOT" + c("ddot"), "District of Columbia", "1 to 4", "The same level"],
            ["DDOT", "", "5", "Avoid"],
            ["DDOT", "", "100 (not rated)", "Ignored: the formula rates the road"],
            ["MDOT SHA" + c("mdot"), "Maryland state roads", "1 to 4", "The same level"],
            ["MDOT SHA", "", "5 (bicycles prohibited)", "Closed to bikes: not drawn or routed, from the next map update; Avoid until then"],
        ],
    )

    return dict(locals())
