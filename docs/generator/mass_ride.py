from html import escape

import common
from common import VERSION, NARROW_LH, NARROW_W, Refs, arrow, box, figure, page, table, text
import glance

GH = "https://github.com/Macrophage87/RouteMaker/blob/main"

R = Refs([
    ("paper", 'RouteMaker, <em>Group Riding Flow and Mass Ride Planning</em>, white paper, October 2026. Each figure in it is graded PRIMARY, SECONDARY, DERIVED or JUDGEMENT.'),
    ("calib", f'RouteMaker, "The Mass Ride flow model against the literature": each constant checked, with its range and a recommendation. <a href="{GH}/docs/FLOW-CALIBRATION.md">docs/FLOW-CALIBRATION.md</a>'),
    ("owner", f'The project owner\'s counts of three DC Bike Party rides from video (rider counts reliable; speeds and densities a reuse, good to about ±25%), recorded in RouteMaker\'s plan and source list. <a href="{GH}/PLAN.md">PLAN.md</a>; <a href="{GH}/docs/SOURCES.md">docs/SOURCES.md</a>'),
    ("code", f'RouteMaker\'s flow model and usable width rules, in the code: <a href="{GH}/src/routemaker/flow.py">src/routemaker/flow.py</a> and <a href="{GH}/src/routemaker/massflow.py">src/routemaker/massflow.py</a>'),
    ("charts", f'RouteMaker\'s Mass Ride route charts, corker load and ride size: <a href="{GH}/frontend/src/lib/profileChart.ts">frontend/src/lib/profileChart.ts</a>; how they work: <a href="{GH}/docs/DEVELOPMENT.md">docs/DEVELOPMENT.md</a>'),
    ("presets", f'RouteMaker\'s ride type settings: <a href="{GH}/src/core/presets.py">src/core/presets.py</a>'),
    ("roadway", 'District Department of Transportation, Roadway Block (lanes, lane widths, bike lanes and parking by block), Open Data DC, CC BY 4.0, adapted. <a href="https://opendata.dc.gov/">opendata.dc.gov</a>'),
    ("osm", 'OpenStreetMap contributors, map data under the Open Database License 1.0. <a href="https://www.openstreetmap.org/copyright">openstreetmap.org/copyright</a>'),
    ("usgs", 'U.S. Geological Survey, 3D Elevation Program (elevation for the hill figures). <a href="https://www.usgs.gov/3d-elevation-program">usgs.gov/3d-elevation-program</a>'),
    ("nacto", 'National Association of City Transportation Officials, Urban Street Design Guide, "Lane Width". <a href="https://nacto.org/publication/urban-street-design-guide/street-design-elements/lane-width/">nacto.org</a>'),
    ("nchrp", 'National Cooperative Highway Research Program, Recommended Bicycle Lane Widths for Various Roadway Characteristics, NCHRP Report 766 (2014). <a href="https://doi.org/10.17226/22350">doi.org/10.17226/22350</a>'),
    ("guo21", 'Guo, Jiang, Wong, Hao, Xue and Hu, "Bicycle flow dynamics on wide roads: Experiments and simulation", Transportation Research Part C 125 (2021). <a href="https://doi.org/10.1016/j.trc.2021.103012">doi.org/10.1016/j.trc.2021.103012</a>'),
    ("guo24", 'Guo, Wong, Jiang, Wong, Hao and Wu, "Bicycle Flow Dynamics of Cyclist Loading and Unloading Processes at Bottlenecks", Transportation Science 58(2) (2024). <a href="https://doi.org/10.1287/trsc.2023.0193">doi.org/10.1287/trsc.2023.0193</a>'),
    ("wierbos", 'Wierbos, Knoop, Hänseler and Hoogendoorn, "Capacity, Capacity Drop, and Relation of Capacity to the Path Width in Bicycle Traffic", Transportation Research Record 2673(5) (2019). <a href="https://doi.org/10.1177/0361198119840347">doi.org/10.1177/0361198119840347</a>'),
    ("kaths", 'Kaths, Roosta, Fischer, Kathmann and Pušica, "Mapping Bicycle Traffic Flow Across the Width of a Bicycle Path to Inform Facility Design", Transportation Research Record (2025). <a href="https://doi.org/10.1177/03611981251353715">doi.org/10.1177/03611981251353715</a>'),
    ("buch", 'Buch and Greibe, Bredde af cykelstier: Analyse af adfærd og kapacitet (Width of cycle tracks: analysis of behavior and capacity), Trafitec (2014). <a href="https://trafitec.dk/wp-content/uploads/2023/05/183-Bredde-af-cykelstier-Analyse-af-adfaerd-og-kapacitet-Baggrundsrapport.pdf">trafitec.dk (PDF)</a>'),
    ("seriani", 'Seriani, Fernández and Hermosilla, "Experimental study for estimating capacity of cycle lanes", Transportation Research Procedia 8 (2015). <a href="https://doi.org/10.1016/j.trpro.2015.06.054">doi.org/10.1016/j.trpro.2015.06.054</a>'),
    ("yuan", 'Yuan, Goñi-Ros, Poppe, Daamen and Hoogendoorn, "Analysis of Bicycle Headway Distribution, Saturation Flow and Capacity at a Signalized Intersection using Empirical Trajectory Data", Transportation Research Record 2673(6) (2019). <a href="https://doi.org/10.1177/0361198119839976">doi.org/10.1177/0361198119839976</a>'),
    ("fhwa", 'Federal Highway Administration, Capacity Analysis of Pedestrian and Bicycle Facilities, FHWA-RD-98-108 (1998). <a href="https://www.fhwa.dot.gov/publications/research/safety/pedbike/98108/chapter2.cfm">fhwa.dot.gov</a>'),
    ("gavriilidou", 'Gavriilidou, Wierbos, Daamen and others, "Large-Scale Bicycle Flow Experiment: Setup and Implementation", Transportation Research Record 2673(5) (2019). <a href="https://doi.org/10.1177/0361198119839974">doi.org/10.1177/0361198119839974</a>'),
    ("trenchard", 'Trenchard, "The Complex Dynamics of Bicycle Pelotons" (2012). <a href="https://doi.org/10.48550/arXiv.1206.0816">doi.org/10.48550/arXiv.1206.0816</a>'),
    ("mcdowell", 'McDowell, "The Controversy of \'Corking\' at Critical Mass", OnMilwaukee (2009). <a href="https://onmilwaukee.com/articles/criticalmasscorking">onmilwaukee.com</a>'),
    ("auscycling", 'AusCycling, Group Ride Guidelines, version 1.0 (August 2025). <a href="https://admin.platform.auscycling.org.au/uploads/auscycling-group-rides-guide-august-2025.pdf">auscycling.org.au (PDF)</a>'),
    ("parkin", 'Parkin and Rotheram, "Design speeds and acceleration characteristics of bicycle traffic for use in planning, design and appraisal", Transport Policy 17(5) (2010). <a href="https://uwe-repository.worktribe.com/OutputFile/987474">uwe-repository.worktribe.com</a>'),
    ("attalla", 'Attalla, Robertson and Kodsi, "Cyclist\'s Choice of Speed, Radius and Lateral Acceleration While Negotiating a Curve: A Closed Course Pilot Study", Accident Reconstruction Journal (2015). <a href="https://jsheld.com/uploads/Cyclists-Choice-of-Speed-Radius-and-Lateral-Acceleration-While-Negotiating-a-Curve.pdf">jsheld.com (PDF)</a>'),
])
c = R.c

LH = NARROW_LH
HALO = "paint-order:stroke;stroke:var(--bg);stroke-width:4px"


def nbox(x, y, w, h, bold, small=(), cls="bx", rx=6):
    """A narrow-layout box: some bold lines, then some small lines, centered."""
    lines = [("tb", t) for t in bold] + [("ts", t) for t in small]
    out = [f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>']
    top = y + h / 2 - (len(lines) - 1) * LH / 2 + 5.5
    for i, (c_, t) in enumerate(lines):
        out.append(f'<text class="{c_}" x="{x + w / 2}" y="{top + i * LH:.1f}" text-anchor="middle">{escape(t)}</text>')
    return "\n".join(out)


def htext(x, y, s, cls="ts", anchor="start"):
    return f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}" style="{HALO}">{escape(s)}</text>'


def lines_at(x, y, lines, cls="ts", anchor="start", lh=19):
    return "\n".join(text(x, y + i * lh, t, cls, anchor) for i, t in enumerate(lines))

# ---- The model's constants (src/routemaker/flow.py) --------------------------------------
DENSITY = 0.37          # riders per square meter, at a pinch or turn
UTIL = 0.7              # share of the usable width a pack fills
PACE = 1.9              # m/s, the pace that density was seen at
CRUISE = 7 * 0.44704    # m/s, 7 mph, the middle of the 6 to 8 mph cruise
LANE_M = 3.35           # 11 ft lane
FT = 0.3048
PER_M = 60 * DENSITY * UTIL * PACE        # 29.5 riders a minute per meter of usable width


def rpm(width_m):
    return PER_M * width_m


def group_m(riders, width_m):
    return riders / (rpm(width_m) / 60) * CRUISE


def hold_min(riders, width_m):
    return riders / rpm(width_m)


def climb(g):
    return 1.0 if g <= 0.01 else max(1 / (1 + 12 * (g - 0.01)), 0.3)


def descent(g):
    return 1.0 if g <= 0.04 else max(1 / (1 + 5 * (g - 0.04)), 0.6)


# ---- Figure: the formula as a pipeline -----------------------------------------------------
F = "formula"
fm = []
steps = [
    (["Usable width", "one 11 ft lane", "[3.35 m]"], "bx"),
    (["× 0.7 used", "a pack bunches", "7.7 ft [2.35 m]"], "bx"),
    (["× density", "1 rider per 29 ft²", "[0.37 per m²]"], "bx"),
    (["× pace", "4.3 mph", "[1.9 m/s]"], "bx"),
    (["× 60", "seconds", "in a minute"], "bx"),
    (["Riders a minute", "about 100", "for one lane"], "bxa"),
]
W, G = 118, 16
for i, (lines, cls) in enumerate(steps):
    x = 10 + i * (W + G)
    fm.append(box(x, 30, W, 74, lines, cls))
    if i:
        fm.append(arrow(F, x - G + 1, 67, x - 1, 67))
last_x = 10 + 5 * (W + G)
fm.append(arrow(F, last_x + W / 2, 104, last_x + W / 2, 146))
fm.append(box(last_x - 40, 148, W + 40, 60, ["× hill factor", "30% to 100%", "route chart only"]))
fm.append(box(10, 148, 520, 60, ["The map shows the flat figure. The route's riders chart adds the hills.",
                                  "One 11 ft [3.35 m] lane: 3.35 × 0.7 × 0.37 × 1.9 × 60 = 98.9, about 100."], "bx", False))
fm.append(text(10, 20, "Riders a minute = usable width × 0.7 × density × pace × 60", "tb"))

def formula_narrow():
    N = "formula-n"
    g = [text(10, 20, "Riders a minute = usable width", "tb"), text(10, 40, "× 0.7 × density × pace × 60", "tb")]
    y = 56
    for i, (lines, cls) in enumerate(steps):
        if i:
            g.append(arrow(N, 160, y - 18, 160, y - 2))
        g.append(nbox(40, y, 240, 72, lines[:1], lines[1:], cls))
        y += 72 + 20
    g.append(arrow(N, 160, y - 18, 160, y - 2))
    g.append(nbox(40, y, 240, 72, ["× hill factor"], ["30% to 100%", "route chart only"]))
    y += 72 + 14
    note = ["The map shows the flat figure.", "The route's riders chart adds the hills.", "One 11 ft [3.35 m] lane:",
            "3.35 × 0.7 × 0.37 × 1.9 × 60", "= 98.9, about 100."]
    g.append(nbox(10, y, 300, 16 + 20 * len(note), [], note))
    return y + 16 + 20 * len(note) + 8, "\n".join(g)

fig_formula = figure(
    F, "How RouteMaker works out riders per minute",
    "A pipeline of six steps. Start with the usable width, for example one 11 foot (3.35 meter) lane. Multiply "
    "by 0.7, because a pack bunches and uses about 7.7 feet of it. Multiply by the density, one rider per 29 "
    "square feet (0.37 per square meter). Multiply by the pace, 4.3 mph (1.9 meters a second). Multiply by 60 "
    "seconds. The result is about 100 riders a minute for one lane. The route chart then multiplies by a hill "
    "factor between 30% and 100%; the map shows the flat figure.",
    820, 220, "\n".join(fm),
    "Each 3.3 ft [1 m] of usable width adds about 30 riders a minute: 9.0 per foot [29.5 per meter]."
    + c("code"),
    narrow=formula_narrow(),
)

# ---- Figure: a street's cross-section and its usable width -------------------------------
F = "width"
S = 14  # pixels a foot
X = 64
strips = [  # (name, feet, kind)
    ("Parked cars", 8, "park"), ("Bike lane", 5, "bike"), ("Travel lane", 11, "lane"),
    ("Travel lane", 11, "lane"), ("Bike lane", 5, "bike"), ("Parked cars", 8, "park"),
]
ws = ['<defs><pattern id="hatch-width" width="8" height="8" patternUnits="userSpaceOnUse" '
      'patternTransform="rotate(45)"><path class="ar" d="M0,0 L0,8"/></pattern></defs>']
TOP, BOT = 70, 170
x = X
edges = []
for i, (name, feet, kind) in enumerate(strips):
    w = feet * S
    cls = "bxa" if i in (3,) else "bx"
    ws.append(f'<rect class="{cls}" x="{x}" y="{TOP}" width="{w}" height="{BOT - TOP}" rx="0"/>')
    if kind == "park":
        ws.append(f'<rect class="bx" x="{x + 14}" y="{TOP + 18}" width="{w - 28}" height="64" rx="10"/>')
        ws.append(text(x + w / 2, TOP + 54, "car", "ts", "middle"))
    edges.append((x, w, name, feet, kind))
    x += w
# The ride's own side is the right half (looking ahead). Its bike lane's usable part is accent too.
bx_, bw, *_ = edges[4]
door = 3.5 * S
ws.append(f'<rect class="bxa" x="{bx_}" y="{TOP}" width="{bw - door}" height="{BOT - TOP}" rx="0"/>')
ws.append(f'<rect x="{bx_ + bw - door}" y="{TOP}" width="{door}" height="{BOT - TOP}" fill="url(#hatch-width)" stroke="none"/>')
lx_, lw, *_ = edges[1]
ws.append(f'<rect x="{lx_}" y="{TOP}" width="{door}" height="{BOT - TOP}" fill="url(#hatch-width)" stroke="none"/>')
# The oncoming half, hatched: not planned.
ox, ow, *_ = edges[2]
ws.append(f'<rect x="{edges[1][0] + door}" y="{TOP}" width="{ox + ow - edges[1][0] - door}" height="{BOT - TOP}" fill="url(#hatch-width)" stroke="none" opacity="0.5"/>')
mid = edges[3][0]
ws.append(f'<path class="ard" d="M{mid},{TOP} L{mid},{BOT}"/>')
for (sx, sw, name, feet, kind) in edges:
    ws.append(text(sx + sw / 2, TOP - 22, name, "ts", "middle"))
    ws.append(text(sx + sw / 2, TOP - 8, f"{feet} ft [{feet * FT:.1f} m]", "ts", "middle"))
ws.append(text(bx_ + bw - door / 2, BOT + 16, "door zone", "ts", "middle"))
ws.append(text(bx_ + bw - door / 2, BOT + 30, "3.5 ft [1.07 m]", "ts", "middle"))
ws.append(text(lx_ + door / 2, BOT + 16, "door zone", "ts", "middle"))
ws.append(text((edges[1][0] + edges[2][0] + edges[2][1]) / 2 + 10, TOP + 54, "Oncoming side: not planned", "tb", "middle"))
ws.append(text(mid + 10, TOP + 54, "The ride's side", "tb"))
ws.append(text(mid + 10, TOP + 72, "(looking ahead)", "ts"))
u0, u1 = mid, bx_ + bw - door
ws.append(f'<path class="axis" d="M{u0},{BOT + 44} L{u0},{BOT + 56} L{u1},{BOT + 56} L{u1},{BOT + 44}"/>')
usable_m = LANE_M + 1.5 - round(3.5 * FT, 3)
ws.append(text((u0 + u1) / 2, BOT + 74, f"Usable: about {usable_m / FT:.1f} ft [{usable_m:.2f} m]", "tb", "middle"))
ws.append(text((u0 + u1) / 2, BOT + 90, f"about {round(rpm(usable_m))} riders a minute", "ts", "middle"))
ws.append(text(X, BOT + 74, "Not usable: parked cars, the door zone,", "ts"))
ws.append(text(X, BOT + 90, "the oncoming lanes, protected bike lanes.", "ts"))

def width_narrow():
    Sn = 9           # units a foot, top to bottom
    L, R_ = 40, 130  # the section, drawn sideways: the left edge first
    T = 30
    g = ['<defs><pattern id="hatch-width-n" width="8" height="8" patternUnits="userSpaceOnUse" '
         'patternTransform="rotate(45)"><path class="ar" d="M0,0 L0,8"/></pattern></defs>']
    g.append(text(10, 18, "Across the street, side to side", "ts"))
    ys = []
    y = T
    for i, (name, feet, kind) in enumerate(strips):
        h = feet * Sn
        g.append(f'<rect class="{"bxa" if i == 3 else "bx"}" x="{L}" y="{y}" width="{R_ - L}" height="{h}" rx="0"/>')
        if kind == "park":
            g.append(f'<rect class="bx" x="{L + 16}" y="{y + 10}" width="{R_ - L - 32}" height="{h - 20}" rx="10"/>')
            g.append(text((L + R_) / 2, y + h / 2 + 5, "car", "ts", "middle"))
        ys.append((y, h))
        y += h
    B = y
    door = 3.5 * Sn
    by, bh = ys[4]
    g.append(f'<rect class="bxa" x="{L}" y="{by}" width="{R_ - L}" height="{bh - door}" rx="0"/>')
    g.append(f'<rect x="{L}" y="{by + bh - door}" width="{R_ - L}" height="{door}" fill="url(#hatch-width-n)" stroke="none"/>')
    ly, lh_ = ys[1]
    g.append(f'<rect x="{L}" y="{ly}" width="{R_ - L}" height="{door}" fill="url(#hatch-width-n)" stroke="none"/>')
    oy, oh = ys[2]
    g.append(f'<rect x="{L}" y="{ly + door}" width="{R_ - L}" height="{oy + oh - ly - door}" fill="url(#hatch-width-n)" stroke="none" opacity="0.5"/>')
    mid = ys[3][0]
    g.append(f'<path class="ard" d="M{L},{mid} L{R_},{mid}"/>')
    g.append(htext((L + R_) / 2, ly + door / 2 + 5, "door zone", "ts", "middle"))
    g.append(htext((L + R_) / 2, by + bh - door / 2 + 5, "door zone", "ts", "middle"))
    # Labels to the right, each at its strip's middle; leader lines where a label sits off it.
    labels = [
        (ys[0][0] + ys[0][1] / 2, [("ts", "Parked cars"), ("ts", "8 ft [2.4 m]")]),
        (ys[1][0] + ys[1][1] / 2, [("ts", "Bike lane"), ("ts", "5 ft [1.5 m]")]),
        (ys[2][0] + ys[2][1] / 2, [("ts", "Travel lane"), ("ts", "11 ft [3.4 m]"), ("tb", "Oncoming side:"), ("tb", "not planned")]),
        (ys[3][0] + ys[3][1] / 2, [("ts", "Travel lane"), ("ts", "11 ft [3.4 m]"), ("tb", "The ride's side"), ("ts", "(looking ahead)")]),
        (by + (bh - door) / 2, [("ts", "Bike lane"), ("ts", "5 ft [1.5 m]")]),
        (by + bh - door / 2, [("ts", "door zone"), ("ts", "3.5 ft [1.07 m]")]),
        (ys[5][0] + ys[5][1] / 2, [("ts", "Parked cars"), ("ts", "8 ft [2.4 m]")]),
    ]
    last = 0
    for cy, ls in labels:
        hgt = 18 * len(ls)
        top = max(cy - hgt / 2, last + 4)
        lc = top + hgt / 2
        g.append(f'<path class="grid" fill="none" d="M{R_ + 2},{cy:.1f} L{R_ + 10},{cy:.1f} L{R_ + 16},{lc:.1f} L{R_ + 20},{lc:.1f}"/>')
        for k, (cl, t) in enumerate(ls):
            g.append(text(R_ + 24, top + 13 + k * 18, t, cl))
        last = top + hgt
    # The usable width, bracketed on the left.
    u0, u1 = mid, by + bh - door
    g.append(f'<path class="axis" fill="none" d="M{L - 4},{u0} L{L - 14},{u0} L{L - 14},{u1} L{L - 4},{u1}"/>')
    g.append(f'<text class="tb" x="{L - 20}" y="{(u0 + u1) / 2:.1f}" text-anchor="middle" transform="rotate(-90 {L - 20} {(u0 + u1) / 2:.1f})">Usable</text>')
    usable_m = LANE_M + 1.5 - round(3.5 * FT, 3)
    y = max(B, last) + 30
    g.append(text(10, y, f"Usable: about {usable_m / FT:.1f} ft [{usable_m:.2f} m]", "tb"))
    g.append(text(10, y + 19, f"about {round(rpm(usable_m))} riders a minute", "ts"))
    g.append(lines_at(10, y + 46, ["Not usable: parked cars, the door zone,", "the oncoming lanes, protected bike", "lanes."]))
    return y + 46 + 38 + 12, "\n".join(g)

fig_width = figure(
    F, "Usable width on a two-way street with parking and bike lanes",
    "A cross-section of a 48 foot two-way street, left to right: 8 feet of parked cars, a 5 foot bike lane, "
    "an 11 foot travel lane, the center line, an 11 foot travel lane, a 5 foot bike lane and 8 feet of parked "
    "cars. The ride plans only on its own side. Its usable width is its travel lane plus the part of its bike "
    "lane outside the 3.5 foot (1.07 meter) door zone: about 12.4 feet (3.78 meters), about 112 riders a "
    "minute. Parked cars, the door zone and the oncoming lanes are not counted.",
    800, 290, "\n".join(ws),
    "A segment is drawn once for both directions, so the map shows the narrower direction's figure."
    + c("code"),
    narrow=width_narrow(),
)

# ---- Figure: group length against ride size, to scale --------------------------------------
F = "length"
X0, X1, Y0, Y1 = 100, 740, 300, 30
MAXR, MAXMI = 2000, 4
sx = lambda r: X0 + (X1 - X0) * r / MAXR
sy = lambda mi: Y0 - (Y0 - Y1) * mi / MAXMI
gl = []
for r in range(0, MAXR + 1, 500):
    gl.append(f'<line class="grid" x1="{sx(r):.1f}" y1="{Y1}" x2="{sx(r):.1f}" y2="{Y0}"/>')
    gl.append(text(sx(r), Y0 + 18, f"{r:,}", "ts", "middle"))
for mi in (0, 1, 2, 3, 4):
    gl.append(f'<line class="grid" x1="{X0}" y1="{sy(mi):.1f}" x2="{X1}" y2="{sy(mi):.1f}"/>')
    gl.append(text(X0 - 8, sy(mi) + 4, f"{mi:g} mi [{mi * 1.609344:.1f} km]", "ts", "end"))
# The white paper's derived one-lane range: 1.0 to 1.9 mi per 1,000 riders.
gl.append(f'<polygon points="{sx(0)},{sy(0)} {sx(MAXR):.1f},{sy(2.0):.1f} {sx(MAXR):.1f},{sy(3.8):.1f}" fill="#c2410c" opacity="0.15"/>')
gl.append(f'<rect x="{X0 + 12}" y="{sy(3.75) - 11:.1f}" width="22" height="14" fill="#c2410c" opacity="0.15"/>')
gl.append(text(X0 + 42, sy(3.75), "Shaded: the white paper's one-lane range, 1.0 to 1.9 mi per 1,000 riders", "ts"))
gl.append(f'<line class="axis" x1="{X0}" y1="{Y0}" x2="{X1}" y2="{Y0}"/>')
gl.append(f'<line class="axis" x1="{X0}" y1="{Y1}" x2="{X0}" y2="{Y0}"/>')
for width, cls, label in ((LANE_M, "ln2", "One 11 ft [3.35 m] lane"), (2 * LANE_M, "ln", "Two lanes, 22 ft [6.7 m]")):
    end_mi = group_m(MAXR, width) / 1609.344
    gl.append(f'<path class="{cls}" d="M{sx(0)},{sy(0)} L{sx(MAXR):.1f},{sy(end_mi):.1f}"/>')
    gl.append(text(sx(MAXR) - 6, sy(end_mi) - 10, f"{label}: {end_mi:.2f} mi at 2,000", "ts", "end"))
    l500 = group_m(500, width)
    gl.append(f'<circle cx="{sx(500):.1f}" cy="{sy(l500 / 1609.344):.1f}" r="5" class="fillacc"/>')
    if cls == "ln2":
        gl.append(text(sx(500) - 10, sy(l500 / 1609.344) - 8, f"500: {round(l500 / FT, -1):,.0f} ft [{l500:.0f} m]", "ts", "end"))
    else:
        gl.append(text(sx(500) + 10, sy(l500 / 1609.344) + 16, f"500: {round(l500 / FT, -1):,.0f} ft [{l500:.0f} m]", "ts"))
gl.append(text((X0 + X1) / 2, Y0 + 40, "Anticipated ride size (riders); the slider runs 100 to 2,000", "ts", "middle"))

def length_narrow():
    A0, A1, B, T = 66, 300, 330, 20
    nx = lambda r: A0 + (A1 - A0) * r / MAXR
    ny = lambda mi: B - (B - T) * mi / MAXMI
    g = []
    for r in range(0, MAXR + 1, 500):
        g.append(f'<line class="grid" x1="{nx(r):.1f}" y1="{T}" x2="{nx(r):.1f}" y2="{B}"/>')
    for r in (0, 1000, 2000):
        g.append(text(nx(r), B + 20, f"{r:,}", "ts", "middle" if r < MAXR else "end"))
    for mi in (0, 1, 2, 3, 4):
        g.append(f'<line class="grid" x1="{A0}" y1="{ny(mi):.1f}" x2="{A1}" y2="{ny(mi):.1f}"/>')
        g.append(text(A0 - 8, ny(mi) - 2, f"{mi:g} mi", "ts", "end"))
        g.append(text(A0 - 8, ny(mi) + 14, f"[{mi * 1.609344:.1f} km]", "ts", "end"))
    g.append(f'<polygon points="{nx(0)},{ny(0)} {nx(MAXR):.1f},{ny(2.0):.1f} {nx(MAXR):.1f},{ny(3.8):.1f}" fill="#c2410c" opacity="0.15"/>')
    g.append(f'<line class="axis" x1="{A0}" y1="{B}" x2="{A1}" y2="{B}"/>')
    g.append(f'<line class="axis" x1="{A0}" y1="{T}" x2="{A0}" y2="{B}"/>')
    legend = []
    for width, cls, label in ((LANE_M, "ln2", "One 11 ft [3.35 m] lane"), (2 * LANE_M, "ln", "Two lanes, 22 ft [6.7 m]")):
        end_mi = group_m(MAXR, width) / 1609.344
        g.append(f'<path class="{cls}" d="M{nx(0)},{ny(0)} L{nx(MAXR):.1f},{ny(end_mi):.1f}"/>')
        l500 = group_m(500, width)
        g.append(f'<circle cx="{nx(500):.1f}" cy="{ny(l500 / 1609.344):.1f}" r="5" class="fillacc"/>')
        legend.append((cls, [label, f"{end_mi:.2f} mi at 2,000", f"500: {round(l500 / FT, -1):,.0f} ft [{l500:.0f} m]"]))
    y = B + 40
    g.append(text(10, y, "Anticipated ride size (riders);", "ts"))
    g.append(text(10, y + 19, "the slider runs 100 to 2,000", "ts"))
    y += 44
    for cls, ls in legend:
        g.append(f'<path class="{cls}" d="M10,{y} L46,{y}"/>')
        g.append(text(56, y + 5, ls[0], "tb"))
        g.append(lines_at(56, y + 24, ls[1:]))
        y += 70
    g.append(f'<rect x="10" y="{y - 8}" width="36" height="16" fill="#c2410c" opacity="0.15"/>')
    g.append(lines_at(56, y + 5, ["Shaded: the white paper's one-lane", "range, 1.0 to 1.9 mi per 1,000 riders"]))
    return y + 34, "\n".join(g)

fig_length = figure(
    F, "How long the group is, by ride size",
    "A line chart drawn to scale. Riders from 0 to 2,000 across, group length in miles up the side, at a "
    "cruising pace of 7 mph. On two 11 foot lanes (22 feet, 6.7 meters) 500 riders are about 1,560 feet "
    "(475 meters) long and 2,000 riders about 1.18 miles (1.9 km). On one 11 foot lane the group is twice as "
    "long: 500 riders about 3,110 feet (949 meters), 2,000 riders about 2.36 miles (3.8 km). A shaded band shows "
    "the white paper's derived range for one lane, 1.0 to 1.9 miles per 1,000 riders; RouteMaker's one-lane "
    "line lies inside it.",
    800, 360, "\n".join(gl),
    "Length = riders ÷ riders a second × the 7 mph [11 km/h] cruise. Halve the road and the group doubles."
    + c("code", "charts"),
    narrow=length_narrow(),
)

# ---- Figure: how long a junction is held --------------------------------------------------
F = "hold"
X0, X1, MAXMIN = 260, 770, 11
tx = lambda mnt: X0 + (X1 - X0) * mnt / MAXMIN
hd = []
cases = [
    ("100 riders, two lanes", 100, 2 * LANE_M),
    ("500 riders, two lanes", 500, 2 * LANE_M),
    ("500 riders, one lane", 500, LANE_M),
    ("2,000 riders, two lanes", 2000, 2 * LANE_M),
]
hd.append(text(10, 20, "Head reaches the junction: corkers step out and hold cross traffic.", "ts"))
hd.append(text(10, 36, "Tail passes: corkers are released and ride up past the group to a junction ahead.", "ts"))
TOPY = 56
for m in range(0, MAXMIN + 1):
    hd.append(f'<line class="grid" x1="{tx(m):.1f}" y1="{TOPY}" x2="{tx(m):.1f}" y2="{TOPY + len(cases) * 40}"/>')
    hd.append(text(tx(m), TOPY + len(cases) * 40 + 18, str(m), "ts", "middle"))
for i, (label, riders, width) in enumerate(cases):
    y = TOPY + 10 + i * 40
    h = hold_min(riders, width)
    hd.append(text(X0 - 10, y + 15, label, "t", "end"))
    hd.append(f'<rect x="{X0}" y="{y}" width="{tx(min(h, MAXMIN)) - X0:.1f}" height="20" class="fillacc"/>')
    hd.append(f'<circle cx="{X0}" cy="{y + 10}" r="5" class="ah"/>')
    hd.append(text(tx(min(h, MAXMIN)) + 8, y + 15, f"{h:.1f} min", "ts"))
hd.append(f'<path class="ln2" d="M{tx(5):.1f},{TOPY - 4} L{tx(5):.1f},{TOPY + len(cases) * 40 + 4}"/>')
hd.append(text(tx(5) + 6, TOPY - 6, "5 min (proposed)", "ts"))
hd.append(text((X0 + X1) / 2, TOPY + len(cases) * 40 + 40, "Minutes from the head's arrival until the tail passes", "ts", "middle"))

def hold_narrow():
    A0, A1 = 14, 250
    nx = lambda mnt: A0 + (A1 - A0) * mnt / MAXMIN
    g = [lines_at(10, 18, ["Head reaches the junction: corkers step", "out and hold cross traffic.",
                           "Tail passes: corkers are released and", "ride up past the group to a junction", "ahead."])]
    TP = 124
    rows = len(cases) * 56
    for m in range(0, MAXMIN + 1):
        g.append(f'<line class="grid" x1="{nx(m):.1f}" y1="{TP}" x2="{nx(m):.1f}" y2="{TP + rows}"/>')
    for m in (0, 2, 4, 6, 8, 10):
        g.append(text(nx(m), TP + rows + 18, str(m), "ts", "middle"))
    # The proposed limit crosses the bars only, so it never runs through a row's label,
    # and skips a row whose minutes label sits where it would cross.
    def clear(riders, width):
        h = min(hold_min(riders, width), MAXMIN)
        return not nx(h) + 4 < nx(5) < nx(h) + 70
    g.append('<path class="ln2" d="' + " ".join(f"M{nx(5):.1f},{TP + i * 56 + 22} L{nx(5):.1f},{TP + i * 56 + 50}"
                                               for i, (_, r, w) in enumerate(cases) if clear(r, w)) + '"/>')
    for i, (label, riders, width) in enumerate(cases):
        y = TP + i * 56
        h = hold_min(riders, width)
        g.append(htext(A0, y + 18, label, "t"))
        g.append(f'<rect x="{A0}" y="{y + 26}" width="{nx(min(h, MAXMIN)) - A0:.1f}" height="20" class="fillacc"/>')
        g.append(f'<circle cx="{A0}" cy="{y + 36}" r="5" class="ah"/>')
        g.append(htext(round(nx(min(h, MAXMIN)) + 8, 1), y + 41, f"{h:.1f} min", "ts"))
    g.append(htext(round(nx(5) + 6, 1), TP - 8, "5 min (proposed)", "ts"))
    g.append(text(160, TP + rows + 40, "Minutes from the head's arrival", "ts", "middle"))
    g.append(text(160, TP + rows + 59, "until the tail passes", "ts", "middle"))
    return TP + rows + 68, "\n".join(g)

fig_hold = figure(
    F, "How long the group holds a junction",
    "A bar chart of how long one junction is held, from the moment the head of the ride arrives until the tail "
    "passes, at 7 mph on 11 foot lanes. 100 riders on two lanes: 0.5 minutes. 500 riders on two lanes: 2.5 "
    "minutes. 500 riders on one lane: 5.1 minutes. 2,000 riders on two lanes: 10.1 minutes. A dashed line marks "
    "the proposed 5 minute longest hold.",
    800, TOPY + len(cases) * 40 + 54, "\n".join(hd),
    "Hold time = riders ÷ riders a minute. The 5 minute line is a proposal, not yet confirmed." + c("charts"),
    narrow=hold_narrow(),
)

# v0.12.5 (#539): steep grades on the route, marked and priced.
MASS_STEEP = ("""
<li>On the route, grades past 5% either way have an orange mark and grades past 8% a red one, and routes
avoid them where they can (<a href="/about/routing.html#steep">Steep grades</a>).</li>""" if common.STEEP else "")
# ---- Figure: the hill factors -----------------------------------------------------------
F = "hills"
X0, X1, Y0, Y1 = 90, 770, 270, 30
gx = lambda g: X0 + (X1 - X0) * (g + 20) / 40
gy = lambda f: Y0 - (Y0 - Y1) * f
hl = []
for g in range(-20, 21, 5):
    hl.append(f'<line class="grid" x1="{gx(g):.1f}" y1="{Y1}" x2="{gx(g):.1f}" y2="{Y0}"/>')
    hl.append(text(gx(g), Y0 + 18, f"{g}%", "ts", "middle"))
for f in (0, 0.25, 0.5, 0.75, 1):
    hl.append(f'<line class="grid" x1="{X0}" y1="{gy(f):.1f}" x2="{X1}" y2="{gy(f):.1f}"/>')
    hl.append(text(X0 - 8, gy(f) + 4, f"{int(f * 100)}%", "ts", "end"))
hl.append(f'<line class="axis" x1="{X0}" y1="{Y0}" x2="{X1}" y2="{Y0}"/>')
hl.append(f'<line class="axis" x1="{gx(0):.1f}" y1="{Y1}" x2="{gx(0):.1f}" y2="{Y0}"/>')
pts = []
for i in range(-200, 201):
    g = i / 1000
    f = climb(g) if g >= 0 else descent(-g)
    pts.append(f"{'M' if not pts else 'L'}{gx(g * 100):.1f},{gy(f):.1f}")
hl.append(f'<path class="ln" d="{" ".join(pts)}"/>')
pr = " ".join(f"{'M' if i == 0 else 'L'}{gx(i / 10):.1f},{gy(1 - 0.4002 * (i / 10) / 6.01):.1f}" for i in range(0, 101))
hl.append(f'<path class="ln2" d="{pr}"/>')
for g, lbl in ((3, "81%"), (6, "62.5%"), (8, "54%")):
    hl.append(f'<circle cx="{gx(g):.1f}" cy="{gy(climb(g / 100)):.1f}" r="4" class="fillacc"/>')
    hl.append(text(gx(g) + 6, gy(climb(g / 100)) - 8, f"{g}%: {lbl}", "ts"))
hl.append(f'<circle cx="{gx(-8):.1f}" cy="{gy(descent(0.08)):.1f}" r="4" class="fillacc"/>')
hl.append(text(gx(-8), gy(descent(0.08)) + 20, "-8%: 83%", "ts", "middle"))
hl.append(text(gx(19), gy(0.3) + 16, "floor 30%", "ts", "end"))
hl.append(text(gx(-19), gy(0.6) - 8, "floor 60%", "ts"))
hl.append(text(gx(-10), Y1 + 14, "Downhill: riders space out", "tb", "middle"))
hl.append(text(gx(10), Y1 + 14, "Uphill: the group slows", "tb", "middle"))
hl.append('<path class="ln" d="M100,316 L140,316"/>')
hl.append(text(148, 320, "RouteMaker's factor (full, after 490 ft [150 m] of climb)", "ts"))
hl.append('<path class="ln2" d="M480,316 L520,316"/>')
hl.append(text(528, 320, "Commuters, Parkin and Rotheram (2010)", "ts"))
hl.append(text((X0 + X1) / 2, Y0 + 30, "Grade, in the direction ridden", "ts", "middle"))

def hills_narrow():
    A0, A1, B, T = 50, 304, 340, 70
    nx = lambda g_: A0 + (A1 - A0) * (g_ + 20) / 40
    ny = lambda f: B - (B - T) * f
    g = []
    for gr in range(-20, 21, 10):
        g.append(f'<line class="grid" x1="{nx(gr):.1f}" y1="{T}" x2="{nx(gr):.1f}" y2="{B}"/>')
        g.append(text(nx(gr), B + 20, f"{gr}%", "ts", "middle" if abs(gr) < 20 else ("start" if gr < 0 else "end")))
    for f in (0, 0.25, 0.5, 0.75, 1):
        g.append(f'<line class="grid" x1="{A0}" y1="{ny(f):.1f}" x2="{A1}" y2="{ny(f):.1f}"/>')
    for f in (0, 0.5, 1):
        g.append(text(A0 - 8, ny(f) + 5, f"{int(f * 100)}%", "ts", "end"))
    g.append(f'<line class="axis" x1="{A0}" y1="{B}" x2="{A1}" y2="{B}"/>')
    g.append(f'<line class="axis" x1="{nx(0):.1f}" y1="{T}" x2="{nx(0):.1f}" y2="{B}"/>')
    pts = []
    for i in range(-200, 201):
        gg = i / 1000
        f = climb(gg) if gg >= 0 else descent(-gg)
        pts.append(f"{'M' if not pts else 'L'}{nx(gg * 100):.1f},{ny(f):.1f}")
    g.append(f'<path class="ln" d="{" ".join(pts)}"/>')
    pr = " ".join(f"{'M' if i == 0 else 'L'}{nx(i / 10):.1f},{ny(1 - 0.4002 * (i / 10) / 6.01):.1f}" for i in range(0, 101))
    g.append(f'<path class="ln2" d="{pr}"/>')
    for gr, lbl in ((3, "81%"), (6, "62.5%"), (8, "54%")):
        g.append(f'<circle cx="{nx(gr):.1f}" cy="{ny(climb(gr / 100)):.1f}" r="4" class="fillacc"/>')
        g.append(htext(round(nx(gr) + 7, 1), round(ny(climb(gr / 100)) - 7, 1), f"{gr}%: {lbl}"))
    g.append(f'<circle cx="{nx(-8):.1f}" cy="{ny(descent(0.08)):.1f}" r="4" class="fillacc"/>')
    g.append(htext(round(nx(-8) - 8, 1), round(ny(descent(0.08)) - 8, 1), "-8%: 83%", "ts", "end"))
    g.append(htext(round(nx(19), 1), round(ny(0.3) + 20, 1), "floor 30%", "ts", "end"))
    g.append(htext(round(nx(-19), 1), round(ny(0.6) + 22, 1), "floor 60%", "ts"))
    g.append(text(nx(-10), 22, "Downhill:", "tb", "middle"))
    g.append(text(nx(-10), 42, "riders space out", "ts", "middle"))
    g.append(text(nx(10), 22, "Uphill:", "tb", "middle"))
    g.append(text(nx(10), 42, "the group slows", "ts", "middle"))
    y = B + 46
    g.append(text(160, y, "Grade, in the direction ridden", "ts", "middle"))
    y += 30
    g.append(f'<path class="ln" d="M10,{y} L46,{y}"/>')
    g.append(lines_at(56, y + 5, ["RouteMaker's factor (full, after", "490 ft [150 m] of climb)"]))
    y += 50
    g.append(f'<path class="ln2" d="M10,{y} L46,{y}"/>')
    g.append(lines_at(56, y + 5, ["Commuters, Parkin and", "Rotheram (2010)"]))
    return y + 32, "\n".join(g)

fig_hills = figure(
    F, "How hills lower riders per minute",
    "A line chart of the share of the flat figure a road keeps, by grade. Uphill past 1%, the group slows: "
    "81% at 3%, 62.5% at 6%, 54% at 8%, never under 30%. Downhill past 4%, riders space out: 83% at 8% down, "
    "never under 60%. A dashed comparison line for commuters riding alone (Parkin and Rotheram) falls from "
    "100% at 0% to about 33% at 10%, close to RouteMaker's factor up to about 6% and steeper above it.",
    800, 334, "\n".join(hl),
    "The climb factor builds up over the first 490 ft [150 m] of a climb, so a short ramp costs little."
    + c("code", "parkin"),
    narrow=hills_narrow(),
)

# ---- Figure: the model against the literature -------------------------------------------
F = "evidence"
rows = [
    ("FHWA 1998, signal queues", 5.6, 8.3, "field", "fhwa"),
    ("Buch and Greibe 2014, Copenhagen", 7.6, 7.6, "field", "buch"),
    ("Kaths 2025, field counts tabled", 7.6, 7.8, "field", "kaths"),
    ("Guo 2021, wide track", 9.1, 9.1, "exp", "guo21"),
    ("Seriani 2015, Santiago", 10.5, 11.8, "field", "seriani"),
    ("Yuan 2019, Amsterdam signal", 11.1, 11.8, "field", "yuan"),
    ("Guo 2024, bottleneck", 14.0, 15.8, "exp", "guo24"),
    ("Kaths 2025, experiments tabled", 18.3, 22.9, "exp", "kaths"),
    ("Wierbos 2019, extra width", 20.3, 20.3, "exp", "wierbos"),
    ("Seriani 2015, London", 21.9, 21.9, "field", "seriani"),
]
X0, X1, MAXV = 300, 770, 24
ex = lambda v: X0 + (X1 - X0) * v / MAXV
ev = []
for v in range(0, MAXV + 1, 4):
    ev.append(f'<line class="grid" x1="{ex(v):.1f}" y1="8" x2="{ex(v):.1f}" y2="{14 + len(rows) * 26}"/>')
    ev.append(text(ex(v), 30 + len(rows) * 26, str(v), "ts", "middle"))
for i, (name, lo, hi, kind, _k) in enumerate(rows):
    y = 14 + i * 26
    ev.append(text(X0 - 10, y + 13, name, "t", "end"))
    w = max(ex(hi) - ex(lo), 6)
    x0 = ex(lo) - (3 if w == 6 else 0)
    if kind == "field":
        ev.append(f'<rect x="{x0:.1f}" y="{y + 2}" width="{w:.1f}" height="14" class="fillacc"/>')
    else:
        ev.append(f'<rect x="{x0:.1f}" y="{y + 2}" width="{w:.1f}" height="14" class="bxa"/>')
    words = f"{lo:g}" + (f" to {hi:g}" if hi != lo else "") + (" (experiment)" if kind == "exp" else "")
    if hi > 16:
        ev.append(text(x0 - 8, y + 13, words, "ts", "end"))
    else:
        ev.append(text(ex(hi) + 8, y + 13, words, "ts"))
ev.append(f'<path class="ln2" d="M{ex(9.0):.1f},4 L{ex(9.0):.1f},{18 + len(rows) * 26}"/>')
ev.append(text(ex(9.0) + 4, 46 + len(rows) * 26, "RouteMaker: 9.0", "tb"))
ev.append(text((X0 + X1) / 2, 84 + len(rows) * 26, "Riders a minute per foot of width (× 3.28 for per meter)", "ts", "middle"))

def evidence_narrow():
    A0, A1 = 12, 300
    nx = lambda v: A0 + (A1 - A0) * v / MAXV
    RH = 50
    bottom = 10 + len(rows) * RH
    g = []
    for v in range(0, MAXV + 1, 4):
        g.append(f'<line class="grid" x1="{nx(v):.1f}" y1="8" x2="{nx(v):.1f}" y2="{bottom}"/>')
        g.append(text(nx(v), bottom + 18, str(v), "ts", "middle"))
    g.append(f'<path class="ln2" d="M{nx(9.0):.1f},4 L{nx(9.0):.1f},{bottom + 4}"/>')
    for i, (name, lo, hi, kind, _k) in enumerate(rows):
        y = 10 + i * RH
        g.append(htext(A0, y + 16, name, "t"))
        w = max(nx(hi) - nx(lo), 6)
        x0 = nx(lo) - (3 if w == 6 else 0)
        cls = "fillacc" if kind == "field" else "bxa"
        g.append(f'<rect x="{x0:.1f}" y="{y + 24}" width="{w:.1f}" height="16" class="{cls}"/>')
        words = f"{lo:g}" + (f" to {hi:g}" if hi != lo else "") + (" (experiment)" if kind == "exp" else "")
        if hi > 14:
            g.append(htext(round(x0 - 7, 1), y + 37, words, "ts", "end"))
        else:
            g.append(htext(round(nx(hi) + 7, 1), y + 37, words, "ts"))
    g.append(text(nx(9.0) + 4, bottom + 42, "RouteMaker: 9.0", "tb"))
    g.append(text(160, bottom + 68, "Riders a minute per foot of width", "ts", "middle"))
    g.append(text(160, bottom + 87, "(× 3.28 for per meter)", "ts", "middle"))
    return bottom + 96, "\n".join(g)

fig_evidence = figure(
    F, "RouteMaker's figure against published bicycle flows",
    "Range bars of riders a minute per foot of width from ten published results. Field counts: FHWA 1998 signal "
    "queues 5.6 to 8.3; Buch and Greibe 2014 7.6; field counts tabled by Kaths 2025 7.6 to 7.8; Seriani 2015 "
    "Santiago 10.5 to 11.8; Yuan 2019 11.1 to 11.8; Seriani 2015 London 21.9. Experiments: Guo 2021 9.1; "
    "Guo 2024 14.0 to 15.8; experiments tabled by Kaths 2025 18.3 to 22.9; Wierbos 2019 20.3. RouteMaker's "
    "figure, 9.0 per foot (29.5 per meter), is marked with a dashed line, in the lower half of the field "
    "counts and below every experiment.",
    800, 96 + len(rows) * 26, "\n".join(ev),
    "Solid bars are counts of real traffic; outlined bars are experiments on closed tracks. None of them is a "
    "mass ride: no such study was found." + c("calib"),
    narrow=evidence_narrow(),
)


# ---- Figure: a sketch of the Mass Ride map ----------------------------------------------
F = "massmap"
BANDS = [("#d7191c", 4, "6 4", "Under 60: bottleneck"), ("#f28e2b", 5.5, "14 4", "60 to 120: tight"),
         ("#1a9850", 7, None, "120 to 200: good"), ("#6a3d9a", 8.5, None, "200 and up: wide open")]
mm = ['<rect x="0" y="0" width="520" height="300" fill="#efece6" stroke="#1c1917" stroke-width="0.8"/>',
      '<rect x="330" y="190" width="190" height="110" fill="#d9ead3"/>',
      '<text class="tk" x="370" y="290" text-anchor="middle" style="font-weight:400;font-size:11px">Federal land</text>']
for x in (60, 170, 280, 410):
    mm.append(f'<line x1="{x}" y1="0" x2="{x}" y2="300" stroke="#ffffff" stroke-width="6"/>')
for y in (60, 150, 240):
    mm.append(f'<line x1="0" y1="{y}" x2="520" y2="{y}" stroke="#ffffff" stroke-width="6"/>')
def road(x1, y1, x2, y2, b):
    colour, w, dash, _ = BANDS[b]
    halo = "#ffffff" if b == 3 else "#1c1917"
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{halo}" stroke-width="{w + 2}"/>'
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colour}" stroke-width="{w}"{d}/>')
mm.append(road(0, 150, 520, 150, 3))
mm.append(road(170, 0, 170, 300, 2))
mm.append(road(280, 0, 280, 150, 1))
mm.append(road(0, 60, 170, 60, 1))
mm.append(road(280, 60, 520, 60, 0))
mm.append(road(60, 150, 60, 300, 2))
mm.append(road(410, 150, 410, 300, 1))
# Avoid stretch, and a hazard rail
mm.append('<line x1="170" y1="240" x2="410" y2="240" stroke="#ee3b2c" stroke-width="9"/>'
          '<line x1="170" y1="240" x2="410" y2="240" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/>'
          '<text x="290" y="231" text-anchor="middle" style="font:700 12px system-ui,sans-serif" fill="#14040a" stroke="#ffffff" stroke-width="3" paint-order="stroke">AVOID</text>')
mm.append('<line x1="300" y1="140" x2="400" y2="140" stroke="#ffffff" stroke-width="5"/>'
          '<line x1="300" y1="140" x2="400" y2="140" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>')
mm.append('<text x="350" y="130" text-anchor="middle" style="font:600 11px system-ui,sans-serif" fill="#111" stroke="#fff" stroke-width="3" paint-order="stroke">hazard rail</text>')
for i, (colour, w, dash, words) in enumerate(BANDS):
    y = 26 + i * 40
    halo = "#ffffff" if i == 3 else "#1c1917"
    d = f' stroke-dasharray="{dash}"' if dash else ""
    mm.append(f'<line x1="550" y1="{y}" x2="610" y2="{y}" stroke="{halo}" stroke-width="{w + 2}"/>'
              f'<line x1="550" y1="{y}" x2="610" y2="{y}" stroke="{colour}" stroke-width="{w}"{d}/>')
    mm.append(text(620, y + 4, words, "t"))
mm.append('<line x1="550" y1="186" x2="610" y2="186" stroke="#ee3b2c" stroke-width="9"/><line x1="550" y1="186" x2="610" y2="186" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/>')
mm.append(text(620, 190, "Avoid: no figure, the word AVOID", "t"))
mm.append('<line x1="550" y1="226" x2="610" y2="226" stroke="#ffffff" stroke-width="5"/><line x1="550" y1="226" x2="610" y2="226" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>')
mm.append(text(620, 230, "Reviewed hazard, beside the road", "t"))

def massmap_narrow():
    MW, MH = 300, 220
    sx_ = lambda x: 10 + x * MW / 520
    sy_ = lambda y: 10 + y * MH / 300

    def nroad(x1, y1, x2, y2, b):
        return road(round(sx_(x1), 1), round(sy_(y1), 1), round(sx_(x2), 1), round(sy_(y2), 1), b)

    g = [f'<rect x="10" y="10" width="{MW}" height="{MH}" fill="#efece6" stroke="#1c1917" stroke-width="0.8"/>',
         f'<rect x="{sx_(330):.1f}" y="{sy_(190):.1f}" width="{sx_(520) - sx_(330):.1f}" height="{sy_(300) - sy_(190):.1f}" fill="#d9ead3"/>',
         f'<text class="tk" x="{(sx_(410) + sx_(520)) / 2 + 2:.1f}" y="{sy_(300) - 26:.1f}" text-anchor="middle" style="font-weight:400;font-size:12px">Federal</text>',
         f'<text class="tk" x="{(sx_(410) + sx_(520)) / 2 + 2:.1f}" y="{sy_(300) - 10:.1f}" text-anchor="middle" style="font-weight:400;font-size:12px">land</text>']
    for x in (60, 170, 280, 410):
        g.append(f'<line x1="{sx_(x):.1f}" y1="10" x2="{sx_(x):.1f}" y2="{10 + MH}" stroke="#ffffff" stroke-width="5"/>')
    for y in (60, 150, 240):
        g.append(f'<line x1="10" y1="{sy_(y):.1f}" x2="{10 + MW}" y2="{sy_(y):.1f}" stroke="#ffffff" stroke-width="5"/>')
    g.append(nroad(0, 150, 520, 150, 3))
    g.append(nroad(170, 0, 170, 300, 2))
    g.append(nroad(280, 0, 280, 150, 1))
    g.append(nroad(0, 60, 170, 60, 1))
    g.append(nroad(280, 60, 520, 60, 0))
    g.append(nroad(60, 150, 60, 300, 2))
    g.append(nroad(410, 150, 410, 300, 1))
    ay, a0, a1 = sy_(240), sx_(170), sx_(410)
    g.append(f'<line x1="{a0:.1f}" y1="{ay:.1f}" x2="{a1:.1f}" y2="{ay:.1f}" stroke="#ee3b2c" stroke-width="9"/>'
             f'<line x1="{a0:.1f}" y1="{ay:.1f}" x2="{a1:.1f}" y2="{ay:.1f}" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/>'
             f'<text x="{(a0 + a1) / 2:.1f}" y="{ay - 10:.1f}" text-anchor="middle" style="font:700 13px system-ui,sans-serif" fill="#14040a" stroke="#ffffff" stroke-width="3" paint-order="stroke">AVOID</text>')
    hy, h0, h1 = sy_(150) - 13, sx_(300), sx_(400)
    g.append(f'<line x1="{h0:.1f}" y1="{hy:.1f}" x2="{h1:.1f}" y2="{hy:.1f}" stroke="#ffffff" stroke-width="5"/>'
             f'<line x1="{h0:.1f}" y1="{hy:.1f}" x2="{h1:.1f}" y2="{hy:.1f}" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>')
    g.append(f'<text x="{(h0 + h1) / 2 + 6:.1f}" y="{hy - 9:.1f}" text-anchor="middle" style="font:600 12px system-ui,sans-serif" fill="#111" stroke="#fff" stroke-width="3" paint-order="stroke">hazard rail</text>')
    y = 10 + MH + 30
    for i, (colour, w, dash, words) in enumerate(BANDS):
        halo_ = "#ffffff" if i == 3 else "#1c1917"
        d = f' stroke-dasharray="{dash}"' if dash else ""
        g.append(f'<line x1="10" y1="{y}" x2="66" y2="{y}" stroke="{halo_}" stroke-width="{w + 2}"/>'
                 f'<line x1="10" y1="{y}" x2="66" y2="{y}" stroke="{colour}" stroke-width="{w}"{d}/>')
        g.append(text(78, y + 5, words, "t"))
        y += 34
    g.append(f'<line x1="10" y1="{y}" x2="66" y2="{y}" stroke="#ee3b2c" stroke-width="9"/><line x1="10" y1="{y}" x2="66" y2="{y}" stroke="#14040a" stroke-width="6.5" stroke-dasharray="5 1 0.5 1"/>')
    g.append(lines_at(78, y + 5, ["Avoid: no figure,", "the word AVOID"], "t", lh=20))
    y += 50
    g.append(f'<line x1="10" y1="{y}" x2="66" y2="{y}" stroke="#ffffff" stroke-width="5"/><line x1="10" y1="{y}" x2="66" y2="{y}" stroke="#111111" stroke-width="3.5" stroke-dasharray="10.5 4.2 3.5 4.2"/>')
    g.append(lines_at(78, y + 5, ["Reviewed hazard,", "beside the road"], "t", lh=20))
    return y + 34, "\n".join(g)

fig_massmap = figure(
    F, "What the Mass Ride map looks like",
    "A sketch of a street grid on the Mass Ride map. Each road is drawn in its riders-per-minute band: a wide "
    "purple solid line for 200 and up (wide open), a green solid line for 120 to 200 (good), an orange long-dashed "
    "line for 60 to 120 (tight) and a thin red short-dashed line for under 60 (bottleneck). One stretch rated "
    "Avoid is a dark dash-dot line on a red casing with the word AVOID and no figure. A reviewed hazard is a "
    "near-black dash-dot rail beside a road. A corner of federal land is shaded. A key beside the sketch repeats "
    "each look.",
    880, 300, "\n".join(mm),
    "A sketch, not a real place. Wider and solid means more riders a minute; color is never the only cue.",
    narrow=massmap_narrow(),
)

# ---- Figure: the three route charts ------------------------------------------------------
F = "charts"
X0, X1 = 140, 860
def cx(mi): return X0 + (X1 - X0) * mi / 10
ch = []
# 1. Riders per minute
top, h = 20, 120
ch.append(text(10, top + 14, "1. Riders", "tb")); ch.append(text(10, top + 30, "per minute", "tb"))
def ry(v): return top + h - h * v / 260
for v in (60, 120, 200):
    ch.append(f'<line x1="{X0}" y1="{ry(v):.1f}" x2="{X1}" y2="{ry(v):.1f}" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>')
    ch.append(text(X0 - 6, ry(v) + 4, str(v), "ts", "end"))
segs = [(0, 1.5, 210), (1.5, 3, 160), (3, 4.2, 99), (4.2, 4.8, 48), (4.8, 6.5, 150), (6.5, 8, 230), (8, 10, 110)]
col = lambda v: "#d7191c" if v < 60 else "#f28e2b" if v < 120 else "#1a9850" if v < 200 else "#6a3d9a"
for a, b, v in segs:
    ch.append(f'<rect x="{cx(a):.1f}" y="{ry(v):.1f}" width="{cx(b) - cx(a):.1f}" height="{top + h - ry(v):.1f}" fill="{col(v)}" opacity="0.85"/>')
ch.append(f'<line x1="{X0}" y1="{ry(80):.1f}" x2="{X1}" y2="{ry(80):.1f}" class="ln2"/>')
ch.append(text(X1 - 4, ry(80) - 5, "what the ride size needs", "ts", "end"))
ch.append(f'<path class="ar" d="M{cx(4.5):.1f},{top + 8} L{cx(4.5):.1f},{ry(48) - 4:.1f}" marker-end="url(#ah-{F})"/>')
ch.append(text(cx(4.5) + 6, top + 14, "narrowest point, 48", "ts"))
ch.append(f'<line class="axis" x1="{X0}" y1="{top + h}" x2="{X1}" y2="{top + h}"/>')
# 2. Corker load
top2 = top + h + 30
h2 = 80
ch.append(text(10, top2 + 14, "2. Corker", "tb")); ch.append(text(10, top2 + 30, "load", "tb"))
def ky(v): return top2 + h2 - h2 * v / 8
load = [(0, 1, 2), (1, 2.5, 4), (2.5, 4, 6), (4, 5.5, 3), (5.5, 6.5, 5)]
dpath = f"M{cx(0):.1f},{ky(0):.1f}"
for a, b, v in load:
    dpath += f" L{cx(a):.1f},{ky(v):.1f} L{cx(b):.1f},{ky(v):.1f}"
ch.append(f'<path class="ln" d="{dpath}"/>')
for mi in (0.4, 1.2, 2.0, 2.8, 3.6, 4.4, 5.1, 5.9):
    ch.append(f'<line x1="{cx(mi):.1f}" y1="{top2 + h2}" x2="{cx(mi):.1f}" y2="{top2 + h2 - 8}" stroke="var(--fg)" stroke-width="1.5"/>')
ch.append(f'<defs><pattern id="hatch-{F}" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="var(--muted)" stroke-width="2"/></pattern></defs>')
ch.append(f'<rect x="{cx(6.5):.1f}" y="{top2}" width="{cx(10) - cx(6.5):.1f}" height="{h2}" fill="url(#hatch-{F})" stroke="var(--muted)"/>')
ch.append(f'<text class="tb" x="{cx(8.25):.1f}" y="{top2 + h2 / 2 + 5}" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">NOT CHECKED</text>')
for v in (0, 4, 8):
    ch.append(text(X0 - 6, ky(v) + 4, str(v), "ts", "end"))
ch.append(f'<line class="axis" x1="{X0}" y1="{top2 + h2}" x2="{X1}" y2="{top2 + h2}"/>')
# 3. Elevation
top3 = top2 + h2 + 30
h3 = 80
ch.append(text(10, top3 + 14, "3. Elevation", "tb"))
elev = [(0, 60), (1, 70), (2, 65), (3, 90), (3.6, 120), (4.5, 135), (5.5, 110), (6.5, 100), (7.4, 150), (8, 160), (9, 120), (10, 110)]
def ey(v): return top3 + h3 - h3 * (v - 40) / 140
dp = "M" + " L".join(f"{cx(a):.1f},{ey(v):.1f}" for a, v in elev)
ch.append(f'<path class="ln" d="{dp}"/>')
for a, b in ((3, 3.6), (6.5, 7.4)):
    va = dict(elev)[a]; vb = dict(elev)[b]
    ch.append(f'<path d="M{cx(a):.1f},{ey(va):.1f} L{cx(b):.1f},{ey(vb):.1f}" stroke="#d97706" stroke-width="6" stroke-opacity="0.6" fill="none"/>')
ch.append(text(cx(7.0), ey(150) - 12, "steep grades in amber", "ts", "middle"))
ch.append(f'<line class="axis" x1="{X0}" y1="{top3 + h3}" x2="{X1}" y2="{top3 + h3}"/>')
for mi in range(0, 11, 2):
    ch.append(text(cx(mi), top3 + h3 + 16, f"{mi} mi", "ts", "middle"))
ch.append(f'<line x1="{cx(4.5):.1f}" y1="{top}" x2="{cx(4.5):.1f}" y2="{top3 + h3}" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="4 3"/>')
ch.append(text(cx(4.5) + 4, top3 + h3 + 32, "one marker, on all three charts and the map", "ts"))

def charts_narrow():
    N = "charts-n"
    A0, A1 = 44, 306
    nx = lambda mi: A0 + (A1 - A0) * mi / 10
    g = []
    t1, h1 = 30, 150
    g.append(text(10, 18, "1. Riders per minute", "tb"))
    r_ = lambda v: t1 + h1 - h1 * v / 260
    for v in (60, 120, 200):
        g.append(f'<line x1="{A0}" y1="{r_(v):.1f}" x2="{A1}" y2="{r_(v):.1f}" stroke="var(--muted)" stroke-width="1" stroke-dasharray="1 3"/>')
        g.append(text(A0 - 6, r_(v) + 5, str(v), "ts", "end"))
    for a, b, v in segs:
        g.append(f'<rect x="{nx(a):.1f}" y="{r_(v):.1f}" width="{nx(b) - nx(a):.1f}" height="{t1 + h1 - r_(v):.1f}" fill="{col(v)}" opacity="0.85"/>')
    g.append(f'<line x1="{A0}" y1="{r_(80):.1f}" x2="{A1}" y2="{r_(80):.1f}" class="ln2"/>')
    ky = t1 + h1 + 20
    g.append(f'<line x1="{A0}" y1="{ky - 5}" x2="{A0 + 28}" y2="{ky - 5}" class="ln2"/>')
    g.append(htext(A0 + 36, ky, "what the ride size needs", "ts"))
    g.append(f'<path class="ar" d="M{nx(4.5):.1f},{t1 + 4} L{nx(4.5):.1f},{r_(48) - 4:.1f}" marker-end="url(#ah-{N})"/>')
    g.append(htext(round(nx(4.5) + 6, 1), t1 + 14, "narrowest point, 48", "ts"))
    g.append(f'<line class="axis" x1="{A0}" y1="{t1 + h1}" x2="{A1}" y2="{t1 + h1}"/>')
    t2, h2 = t1 + h1 + 58, 110
    g.append(text(10, t2 - 12, "2. Corker load", "tb"))
    k_ = lambda v: t2 + h2 - h2 * v / 8
    dpath = f"M{nx(0):.1f},{k_(0):.1f}"
    for a, b, v in load:
        dpath += f" L{nx(a):.1f},{k_(v):.1f} L{nx(b):.1f},{k_(v):.1f}"
    g.append(f'<path class="ln" d="{dpath}"/>')
    for mi in (0.4, 1.2, 2.0, 2.8, 3.6, 4.4, 5.1, 5.9):
        g.append(f'<line x1="{nx(mi):.1f}" y1="{t2 + h2}" x2="{nx(mi):.1f}" y2="{t2 + h2 - 9}" stroke="var(--fg)" stroke-width="1.5"/>')
    g.append(f'<defs><pattern id="hatch-{N}" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="var(--muted)" stroke-width="2"/></pattern></defs>')
    g.append(f'<rect x="{nx(6.5):.1f}" y="{t2}" width="{nx(10) - nx(6.5):.1f}" height="{h2}" fill="url(#hatch-{N})" stroke="var(--muted)"/>')
    for k, word in enumerate(("NOT", "CHECKED")):
        g.append(f'<text class="tb" x="{nx(8.25):.1f}" y="{t2 + h2 / 2 - 4 + k * 20:.1f}" text-anchor="middle" style="{HALO}">{word}</text>')
    for v in (0, 4, 8):
        g.append(text(A0 - 6, k_(v) + 5, str(v), "ts", "end"))
    g.append(f'<line class="axis" x1="{A0}" y1="{t2 + h2}" x2="{A1}" y2="{t2 + h2}"/>')
    t3, h3 = t2 + h2 + 40, 110
    g.append(text(10, t3 - 12, "3. Elevation", "tb"))
    e_ = lambda v: t3 + h3 - h3 * (v - 40) / 140
    _d = "M" + " L".join(f"{nx(a):.1f},{e_(v):.1f}" for a, v in elev)
    g.append(f'<path class="ln" d="{_d}"/>')
    for a, b in ((3, 3.6), (6.5, 7.4)):
        va = dict(elev)[a]; vb = dict(elev)[b]
        g.append(f'<path d="M{nx(a):.1f},{e_(va):.1f} L{nx(b):.1f},{e_(vb):.1f}" stroke="#d97706" stroke-width="6" stroke-opacity="0.6" fill="none"/>')
    g.append(htext(A1 - 2, round(e_(150) - 14, 1), "steep grades in amber", "ts", "end"))
    g.append(f'<line class="axis" x1="{A0}" y1="{t3 + h3}" x2="{A1}" y2="{t3 + h3}"/>')
    for mi in (0, 5, 10):
        g.append(text(nx(mi), t3 + h3 + 20, f"{mi} mi", "ts", "middle" if mi < 10 else "end"))
    # The marker runs through each chart but not across the labels between them.
    for y0, y1 in ((t1, t1 + h1), (t2, t2 + h2), (t3 + 14, t3 + h3)):
        g.append(f'<line x1="{nx(4.5):.1f}" y1="{y0}" x2="{nx(4.5):.1f}" y2="{y1}" stroke="var(--accent)" stroke-width="1.2" stroke-dasharray="4 3"/>')
    g.append(text(160, t3 + h3 + 46, "one marker, on all three charts", "ts", "middle"))
    g.append(text(160, t3 + h3 + 65, "and the map", "ts", "middle"))
    return t3 + h3 + 74, "\n".join(g)

fig_charts = figure(
    F, "The three route charts of a planned Mass Ride",
    "Three charts stacked on one shared distance axis, 0 to 10 miles. First, riders per minute: bars filled in the "
    "band colors, with dotted guides at 60, 120 and 200, a dashed line for what the ride size needs, and an arrow "
    "at the narrowest point, 48 a minute. Second, corker load: a stepped line of how many corkers are holding "
    "junctions at once, with a tick at each junction that needs corkers, and a hatched stretch labeled NOT CHECKED "
    "where junctions were not checked. Third, elevation: the height line, with steep grades marked in amber. A "
    "dashed vertical marker crosses all three at the same mile.",
    880, top3 + h3 + 40, "\n".join(ch),
    "An example route, not a real ride. Moving along one chart moves the others and the marker on the map.",
    narrow=charts_narrow(),
)

# ---- Tables -----------------------------------------------------------------------------
band_rows = [
    ['<span class="sw" style="background:#d7191c" aria-hidden="true"></span>Under 60', "Bottleneck", "Red, thinnest, short dashes"],
    ['<span class="sw" style="background:#f28e2b" aria-hidden="true"></span>60 to 120', "Tight", "Orange, long dashes"],
    ['<span class="sw" style="background:#1a9850" aria-hidden="true"></span>120 to 200', "Good", "Green, solid, wider"],
    ['<span class="sw" style="background:#6a3d9a" aria-hidden="true"></span>200 and up', "Wide open", "Purple, solid, widest"],
]
bands = table("The four bands on the Mass Ride map", ["Riders a minute", "Band", "How it is drawn"], band_rows)

paper_flow = table(
    "The white paper's derived throughput by roadway, riders a minute (DERIVED, not measured on mass rides)",
    ["Roadway", "Width", "At 6 mph [9.7 km/h]", "At 8 mph [12.9 km/h]"],
    [
        ["One travel lane", "11 ft [3.35 m]", "54 to 92", "72 to 122"],
        ["Two travel lanes", "22 ft [6.7 m]", "108 to 183", "144 to 245"],
        ["Wide trail", "10 ft [3.0 m]", "48 to 82", "64 to 110"],
        ["Pinch: sidepath, bridge sidewalk", "5 ft [1.5 m]", "24 to 41 relaxed; ceiling 109 to 128 once bunched", "32 to 55 relaxed; same ceiling"],
    ],
)

compare = table(
    f"The white paper's planning figures and what RouteMaker {VERSION} does",
    ["Topic", "White paper (grade)", f"RouteMaker {VERSION}"],
    [
        ["One 11 ft [3.35 m] lane", "About 50 to 120 riders a minute at 6 to 8 mph; 90 as the central value (DERIVED)",
         "About 100 a minute, from the owner's counts of the bunched state"],
        ["Two lanes, 22 ft [6.7 m]", "About 110 to 245 (DERIVED; not validated)", "About 200"],
        ["A 5 ft [1.5 m] pinch", "Ceiling about 110 to 130, then about 27 fewer once a queue forms (PRIMARY formula; DERIVED use)",
         "Paths and sidepaths are not routed. No road reads under 5 ft [1.5 m], about 44 a minute. No separate queue drop: the figure is already the bunched state"],
        ["1,000 riders on one lane", "1.0 to 1.9 mi [1.7 to 3.0 km] long (DERIVED)", "About 1.18 mi [1.9 km] at 7 mph"],
        ["Time to clear a crossing, one lane", "About 2, 6 and 11 minutes for 200, 500 and 1,000 riders (DERIVED)",
         "About 2.0, 5.1 and 10.1 minutes"],
        ["Corkers", "At least one per conflicting approach, plus spares to leapfrog (JUDGEMENT)",
         "One per approach lane, or one per approach at a signal; the peak held at once × 2"],
        ["Marshals", "At most 1 leader per 29 riders, fewer in rain, on hills or with novices (PRIMARY, AusCycling)",
         "Not used"],
        ["Regroup points", "After long or hilly sections; before a pinch, not at it (JUDGEMENT)",
         "Not placed by RouteMaker. Plan a regroup as a stop"],
        ["Report length and clearance", "For the expected turnout (JUDGEMENT)",
         "Group length in the corker load chart; a dashed line for what the ride size needs on the riders chart"],
    ],
)

video = table(
    "The owner's video counts of three DC Bike Party clips (indicative, about ±25%)",
    ["Clip", "Riders past a line", "Pack speed", "Road per rider, all lanes"],
    [
        ["Clip 1", "1.79 a second (107 a minute)", "4.7 mph [2.1 m/s]", "3.9 ft [1.19 m]"],
        ["Clip 2 (August)", "2.10 a second (126 a minute)", "6.5 mph [2.9 m/s]", "4.6 ft [1.41 m]"],
        ["Clip 3 (September, overhead)", "2.72 a second (163 a minute)", "4.3 mph [1.9 m/s]", "2.3 ft [0.70 m]"],
    ],
)

status = table(
    "How solid each figure is",
    ["Figure", "Value", "Kind of evidence"],
    [
        ["Riders past a point", "107 to 163 a minute; peak about 216", "Measured by the owner. The reliable part."],
        ["Density when bunched", "1 rider per 29 ft² [0.37 per m²]", "Measured by the owner at a turn. Indicative, ±25% or worse."],
        ["Pace when bunched", "4.3 mph [1.9 m/s]", "Measured by the owner at a turn. Indicative."],
        ["Share of width used", "0.7", "Measured by the owner in one clip. Probably low."],
        ["Cruising pace", "7 mph [11 km/h], from 6 to 8", "The owner's experience. Not measured."],
        ["Free-flow capacity of a narrow path", "0.475 + 1.11 × width (m) a second", "PRIMARY (Wierbos 2019). Not used by the app."],
        ["Relaxed throughput per lane", "About 50 to 120 a minute", "DERIVED in the white paper. Superseded in the app by the owner's counts."],
        ["Group length, clearance time", "Riders ÷ flow", "DERIVED arithmetic, in both the paper and the app."],
        ["Lane, parking, door zone", "11 ft, 8 ft, 3.5 ft [3.35, 2.4, 1.07 m]", "Assumed; checked against design guides. Provisional."],
        ["Climb and descent factors", "From 1% up and 4% down", "Assumed. The climb agrees with one study to about 6%."],
        ["Corkers per junction", "Per approach lane; per approach at a signal", "JUDGEMENT. No published ratio exists."],
        ["Longest hold", "5 minutes", "A proposal, not yet confirmed."],
        ["Rotation factor", "2", "A proposal, not yet confirmed."],
        ["Default ride size", "500 riders", "A proposal. The range, 100 to 2,000, is the owner's."],
        ["Unknowns at a junction", "2 approaches; 1 lane each", "Defaults, open for the owner."],
    ],
)

gaps = table(
    "What is still missing",
    ["Gap", "Why it matters"],
    [
        ["No peer-reviewed study of mass-ride corking, cohesion or crossing clearance",
         "Every throughput and corker figure for a mass ride is arithmetic or practice"],
        ["Bicycle capacity wider than 4.9 ft [1.5 m], and at 6 to 8 mph", "Lane-width figures are extrapolated"],
        ["Flow and density on a straight at cruising pace, with the road width noted",
         "The owner's counts were taken at turns, and filmed to count riders"],
        ["The share of width used on streets of different widths", "The 0.7 may be low on wide streets"],
        ["Pace on climbs of 6% or more, and spacing on descents", "The hill factors are not measured"],
    ],
)

body = f"""
<p class="lead">Mass Ride is RouteMaker's ride type for a big group ride, such as a Critical Mass or
a DC Bike Party. A group of hundreds takes a whole lane, so it plans in a different way from every
other ride type. The question is not "how stressful is this road?" but "how many riders can this road
carry each minute, and how long will the group hold each crossing?"</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{glance.mass_ride()}
<ul>
<li>A mass ride is a queueing problem, not a traffic-stress problem. The narrowest point and the
number of crossings to hold decide how it goes.</li>
<li>The headline figure is <strong>riders per minute</strong>: about 100 for each 11 ft [3.35 m]
lane.</li>
<li>Only the ride's own side of a two-way street counts. Parked cars and door zones do not.</li>
<li>Three charts follow the route: riders per minute, corker load and elevation.</li>
<li>The figures in this version are for the District of Columbia only.</li>
<li>The evidence is thin. No study of a real mass ride was found. The model rests on the owner's video
counts and agrees with published bicycle flow studies. Treat it as about ±25%.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How every other ride type plans: <a href="/about/routing.html">Routing</a>. All ride types compared: <a href="/about/ride-types.html">Ride types</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#for">What Mass Ride is for</a></li>
<li><a href="#paper">What our research found</a></li>
<li><a href="#flow">Flow capacity</a></li>
<li><a href="#length">Density and group length</a></li>
<li><a href="#peloton">How a big group behaves</a></li>
<li><a href="#corkers">Corking and marshals</a></li>
<li><a href="#clearance">Crossing clearance</a></li>
<li><a href="#video">The owner's video counts</a></li>
<li><a href="#compare">The paper and the app side by side</a></li>
<li><a href="#routing">How the routing differs</a></li>
<li><a href="#width">Usable width</a></li>
<li><a href="#map">The map and its bands</a></li>
<li><a href="#charts">The three route charts</a></li>
<li><a href="#hills">Hills</a></li>
<li><a href="#hazards">Hazard reports</a></li>
<li><a href="#check">The literature check</a></li>
<li><a href="#status">How solid each figure is</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="for">What Mass Ride is for</h2>
<p>Mass Ride is for rides of about 100 to 2,000 people that ride together through the city at a
slow, social pace. Critical Mass and DC Bike Party are examples. The group stays together. If the light
is red when the front arrives, the ride usually stops. Once the front goes through on green, the whole
group follows, even after the light changes. Volunteers called <strong>corkers</strong> stand at busy
junctions and hold cross traffic until the last rider has passed.</p>
<p>Every other ride type asks how stressful each road is for one rider in traffic: the
<a href="/about/stress.html">Level of Traffic Stress</a> (LTS). A big group fills the lane, so drivers
wait behind it. What matters instead is capacity, pinch points, busy crossings, corkers and hills.</p>
<p>The figures in this version are for the District of Columbia only. Outside DC the route still
plans, but the route list says "Outside DC: no figures yet". For a short summary beside the other
ride types, see <a href="/about/ride-types.html#group">Group ride types</a>.</p>

<h2 id="paper">What our research found</h2>
<p>Mass Ride is built on RouteMaker's own research, the white paper <em>Group Riding Flow and Mass Ride
Planning</em> (October 2026){c('paper')}. Its findings in brief:</p>
<ul>
<li>A mass ride is governed by the narrowest point on the route and the number of crossings the group
must hold, not by the stress of single streets.</li>
<li>Controlled experiments give a capacity for narrow paths, a drop in capacity once a queue forms, and a
range of densities where flow holds steady.</li>
<li>Arithmetic on relaxed group spacing gives roughly 50 to 120 riders a minute per 11 ft [3.4 m] lane at
6 to 8 mph.</li>
<li>The owner's video counts of DC rides show more riders a minute, and tighter packing, than that
relaxed spacing. They are indicative only.</li>
<li>No peer-reviewed study of corking, group cohesion or how fast a mass ride clears a crossing was found.
The only published marshal ratio is one leader per 29 riders.</li>
</ul>
<p>The paper grades every figure, and this page keeps those grades:</p>
<ul>
<li><strong>PRIMARY:</strong> read in the source itself.</li>
<li><strong>SECONDARY:</strong> from a summary or a third-party document.</li>
<li><strong>DERIVED:</strong> arithmetic on published figures.</li>
<li><strong>JUDGEMENT:</strong> a recommendation with no direct source.</li>
</ul>
<p>The app was built from the paper. It uses the owner's counts in place of the paper's relaxed
spacing, so some of its figures differ. Each section below says what the paper found, then what the app
does.</p>

<h2 id="flow">Flow capacity</h2>
<h3>What the paper found</h3>
<ul>
<li>On narrow paths, 1.6 to 4.9 ft [0.5 to 1.5 m] wide, free-flow capacity is about 0.475 + 1.11 × width
(in meters) riders a second. Once a queue forms, capacity drops by about 0.45 riders a second, about 27 a
minute (PRIMARY){c('wierbos')}. The formula should not be stretched to wider roads without a check.</li>
<li>On a 10 ft [3 m] wide track, flow stays roughly level between one rider per 63 ft² and one per 22 ft²
[0.17 to 0.50 per m²] as riders form extra side-by-side lines. Looser is free flow; denser brings
stop-and-go waves{c('guo21')}.</li>
<li>An often-quoted jam density of one rider per 15 ft² [0.7 per m²] and a speed of 11.8 mph [19 km/h]
were design assumptions of an experiment, not results{c('gavriilidou')}. Riders on the wide track went
at most about 9.3 mph [15 km/h]{c('guo21')}. Both are faster than a social mass ride.</li>
<li>At 6 to 8 mph and a relaxed spacing of one rider per 63 to 108 ft² [0.10 to 0.17 per m²], the paper
works out the figures below (DERIVED). It suggests about 90 a minute per lane as a central value.</li>
</ul>
{paper_flow}
<h3>What the app does</h3>
<p>RouteMaker's figure is the flow of a bunched pack, as the owner measured it on video at a turn. That
is the state that limits a ride: at a pinch, a turn or a signal queue. In words:</p>
<p><strong>riders a minute = usable width × 0.7 × density × pace × 60</strong></p>
<ul>
<li><strong>Usable width:</strong> the road the ride has in its own direction (see
<a href="#width">Usable width</a>).</li>
<li><strong>0.7:</strong> a pack bunches toward part of the road. It does not fill it edge to edge.</li>
<li><strong>Density:</strong> one rider per 29 ft² [2.7 m², 0.37 riders per m²].</li>
<li><strong>Pace:</strong> 4.3 mph [1.9 m/s].</li>
</ul>
{fig_formula}
<p>The same riders pass each second whether the group is bunched or spread out. So on a straight at the
cruising pace of 6 to 8 mph the group just spreads out, to about one rider per 48 ft² [4.5 m²] at 7 mph.
The road is judged by what its pinches let through{c('code')}. A road with two 11 ft lanes in the ride's
direction carries about 200 riders a minute; one lane, about 100. The app's 100 sits inside the paper's 50
to 120, a little above its central 90. The app takes no separate capacity drop at a queue, because its
figure already describes the bunched state{c('calib')}.</p>

<h2 id="length">Density and group length</h2>
<h3>What the paper found</h3>
<p>At one rider per 5.5 to 10 ft of an 11 ft lane, a 1,000-rider group is about 1.0 to 1.9 mi [1.7 to
3.0 km] long on one lane, and half that on two. A 200-rider group is 0.2 to 0.4 mi [0.34 to 0.61 km]. Even
fully jammed at the assumed one rider per 15 ft², 1,000 riders on one lane would fill about 0.27 mi
[0.43 km] (all DERIVED).</p>
<h3>What the app does</h3>
<p>The <strong>Anticipated ride size</strong> slider runs from 100 to 2,000 riders, in steps of 50. It
starts at 500. It sets the group's length, which drives the corker load and the requirement line on the
riders chart. It does not change the route{c('charts')}.</p>
<p>The group's length is the riders, divided by the riders a second the road carries, times the 7 mph
[11 km/h] cruise. So the group is shorter on a wide avenue and longer on a narrow street. Where no width
is known, the route's typical figure stands in, or two 11 ft lanes. On one lane, 1,000 riders come to
about 1.18 mi [1.9 km]: inside the paper's range.</p>
{fig_length}

<h2 id="peloton">How a big group behaves</h2>
<p>The evidence on how a group stays together is thin. Models of racing pelotons show that when riders
put out little power, groups are loose and gappy rather than stretched into single file{c('trenchard')}.
That is the state of a social mass ride, where spreading and gaps are the problem. The owner's videos
agree in one way: packing followed speed more than turnout, and the slowest pack was the densest{c('owner')}.</p>
<p>The paper's advice (JUDGEMENT):</p>
<ul>
<li>Avoid single-lane pinches such as sidepaths, bridge sidewalks and trail gates. If one cannot be
avoided, regroup before it, not at it, so the group enters at free flow.</li>
<li>Hold as few crossings as you can, and prefer two-lane roads.</li>
<li>Add regroup points after long or hilly sections.</li>
</ul>
<p>What the app does: Mass Ride routes on roads only, so sidepaths, trails and trail gates are left out.
The map and the riders chart show where a route narrows. RouteMaker does not place regroup points
itself; plan a regroup as a stop.</p>

<h2 id="corkers">Corking and marshals</h2>
<p>Corkers are riders who block cross traffic at a busy junction so the whole ride passes together.
RouteMaker finds the junctions that need them, works out how many each needs and how many are held at
once, and gives the ride a headline of about twice that peak, since corkers leapfrog ahead.</p>
<h3>What the paper found</h3>
<p>Corking is well described by riders and journalists: a few riders block cross traffic so the mass can
pass through together{c('mcdowell')}. No peer-reviewed study of corker numbers exists. The only verified
ratio is AusCycling's: at most one ride leader per 29 riders, with fewer riders per leader in rain, on
hills or with novices (PRIMARY){c('auscycling')}. The paper suggests at least one corker per conflicting
approach at each held crossing, plus spares to leapfrog (JUDGEMENT).</p>
<h3>What the app does</h3>
<p>RouteMaker estimates corkers from the route{c('charts')}. It does not use a marshal ratio.</p>
<p><strong>Which junctions need corkers</strong></p>
<ul>
<li>A crossing of an LTS 3, LTS 4 or Avoid road.</li>
<li>A left <em>or</em> right turn onto such a road. A right turn needs corkers too.</li>
<li>Quiet side streets (LTS 1 and 2) need none. Driveways and alleys are not counted.</li>
</ul>
<p><strong>How many at each junction</strong></p>
<ul>
<li><strong>Approaches:</strong> 2 for a two-way road, 1 for a one-way road, 2 for a divided road, and 2
where it is not known.</li>
<li><strong>No signal:</strong> one corker for each approach lane. Lanes not known count as 1.</li>
<li><strong>At a signal:</strong> one corker per approach, whatever its lanes. The red light already
holds cross traffic, and the corker covers the change to green.</li>
<li>Examples: a four-lane two-way road with no signal needs 4. The same road at a signal needs 2. A
three-lane one-way street with no signal needs 3.</li>
</ul>
<p><strong>How many at once, and for the whole ride</strong></p>
<p>A junction is held from when the head of the ride reaches it until the tail passes. A long group can
hold several junctions at once. The most held at once, anywhere on the route, is the peak. Corkers
leapfrog: when the tail passes, they ride up past the group to a junction ahead. The ride's headline is
<strong>"about N corkers" = the peak × 2</strong>, rounded up. The factor of 2 is a proposal. Where only
some junctions could be found, it says "at least about N".</p>
<p>Example: a downtown grid with a busy cross street every 1,200 ft [370 m], each needing 2 corkers, on
22 ft [6.7 m] of road. At 500 riders the group is about 1,560 ft [475 m] long and spans at most 2 busy
junctions: 4 corkers at once, about 8 for the ride. At 2,000 riders it is about 1.18 mi [1.9 km] long
and spans at most 6: 12 at once, about 24 for the ride.</p>
<p class="note">Not built yet: a traffic circle or a diagonal avenue meeting the grid is still counted as
one road's approaches, not by all its actual approaches.</p>

<h2 id="clearance">Crossing clearance</h2>
<p>The time to clear a crossing is the riders divided by the flow. The paper, at its central 90 riders a
minute on one lane, gets about 2, 6 and 11 minutes for 200, 500 and 1,000 riders, and 8 to 19 minutes for
1,000 riders across its whole one-lane range (DERIVED). That is several signal cycles, which is the
practical reason mass rides cork.</p>
<p>The app uses the same rule with its own flow. On one 11 ft lane that is about 2.0, 5.1 and 10.1 minutes
for 200, 500 and 1,000 riders. On the riders chart, a dashed line shows what the ride size needs if no
crossing is held longer than 5 minutes: riders ÷ 5 a minute. That is 100 for 500 riders, 20 for 100 and
400 for 2,000. The 5 minutes is a proposal{c('charts')}.</p>
{fig_hold}

<h2 id="video">The owner's video counts</h2>
<p>The project owner counted riders in three DC Bike Party clips: two filmed from curb level and one from
a mast about 10 ft [3 m] up{c('owner')}. The clips were filmed to count riders. The counts are
the reliable part. The speeds and densities were a reuse of the same video, taken where the pack slowed
for a turn, on different evenings and in different places. The owner puts every figure at about ±25%.</p>
{video}
<ul>
<li>Peak flow was about 216 riders a minute, over 5 seconds.</li>
<li>In the overhead clip, area per rider averaged about 29 ft² [2.7 m²] and was 24 ft² [2.2 m²] at the
tightest. "Packed solid" is about 16 ft² [1.5 m²], the owner's estimate, not a measurement.</li>
<li>The pack used about 0.7 of the road in view: about 12.8 ft of 18.4 ft [3.9 m of 5.6 m].</li>
<li>These densities are two to four times the paper's relaxed spacing, and still looser than a jam.</li>
<li>The usual cruise, 6 to 8 mph, is the owner's experience. The video speeds describe the bunched state
at a turn, not cruising.</li>
</ul>
<p>The paper judged that its lower, relaxed figures were the cautious choice for clearance time, because
the counts cover a wider road than one lane and were taken at a turn (JUDGEMENT). The owner
then chose the measured counts as the working model, and the app is built on them{c('owner')}.</p>

<h2 id="compare">The paper and the app side by side</h2>
<p>The app follows the white paper's method but uses the owner's video counts for flow, so its figures sit inside the paper's ranges, a little above the paper's central value for one lane.</p>
{compare}

<h2 id="routing">How the routing differs</h2>
<p>Mass Ride sends the router a different set of settings{c('presets')}:</p>
<ul>
<li><strong>Roads only.</strong> No trails or paths. Protected and painted bike lanes do not make a
street cheaper: a group of hundreds uses the general roadway.</li>
<li><strong>Never against traffic.</strong> Contraflow lanes are left out, so a route never rides
a one-way street the wrong way.</li>
<li><strong>The traffic slider is locked at 0</strong>, the direct end. A mile of LTS 3 or LTS 4
costs the same as a mile of quiet street. Roads rated Avoid still carry a large one-off charge to enter,
as on every ride type.</li>
<li><strong>Few turns.</strong> Each change of street costs 30 seconds, against the router's usual 5.</li>
<li><strong>Hills are avoided strongly.</strong></li>
<li><strong>Pace for times:</strong> 6 mph [9.7 km/h], a parade pace.</li>
<li><strong>Junctions rated Avoid</strong> are skipped where a way round adds no new LTS 4 or Avoid
road and is at most 1 mi [1.6 km] or 25% longer, whichever is more.</li>
<li>RouteMaker's own search for calmer routes does not run. More on that search is on
<a href="/about/routing.html">Routing</a>.</li>
</ul>
<p>Junction markers work differently too. A crossing of an LTS 3 road gets an orange marker. A crossing
of an LTS 4 or Avoid road gets a red one. Signalized crossings within about a quarter mile [402 m] of
each other are listed as one group, such as "6 signalized crossings".</p>
<p class="note">Today the riders-per-minute figures describe a route. They do not yet choose it.
Planned, and not built: a time charge for crossing busy roads, sized to the group; flagging and
penalizing roads too narrow for the chosen ride size; a charge for changing between wide and narrow
roads; and a capacity drop for sharp turns and poor pavement.</p>

<h2 id="width">Usable width</h2>
<p>Usable width is the road a corked group has in the direction it rides. The rules{c('code')}:</p>
<ul>
<li><strong>Own side only.</strong> Corkers hold the cross streets, not the oncoming traffic. So on a
two-way street the ride has its own travel lanes and the painted bike lane on its side. It never counts
the oncoming lanes or a shared center turn lane.</li>
<li><strong>The narrower direction.</strong> The map does not know which way a ride will go, so a
two-way segment shows its narrower direction.</li>
<li><strong>One-way streets</strong> give every travel lane and every painted bike lane that runs with
traffic. A contraflow lane is not counted.</li>
<li><strong>Parked cars are never usable.</strong> Where OpenStreetMap shows parking but no width, a
parallel parking lane takes 8 ft [2.4 m] a side{c('osm')}.</li>
<li><strong>Door zone.</strong> A painted bike lane beside parked cars loses 3.5 ft [1.07 m], the swing of
an opened car door. A painted lane with no width given counts as 5 ft [1.5 m].</li>
<li><strong>Protected bike lanes are never usable.</strong></li>
<li><strong>A lane with no width given</strong> counts as 11 ft [3.35 m]. A street with no lane count
counts as a plain two-lane street: one lane each way.</li>
<li><strong>In DC</strong>, the District's own Roadway Block data comes first{c('roadway')}: lanes by
direction, lane widths, bike lanes and parking. A way along several blocks takes its narrowest block.
Bus lanes count.</li>
<li><strong>Reversible lanes count as zero</strong> until each one is checked against current
conditions. Connecticut Avenue NW's ended in 2020, though the data still lists them.</li>
<li><strong>Very wide lanes.</strong> A DC block that records lanes of 16 ft [4.9 m] or more and no
parking is read at 11 ft a lane. Such a "lane" is most likely shared by parked and moving cars.</li>
<li>Outside DC, and where the District's data has no plausible lane width (under 6 ft or over 20 ft),
the width comes from OpenStreetMap.</li>
</ul>
{fig_width}

<h2 id="map">The map and its bands</h2>
<p>When Mass Ride is chosen, the map colors roads by riders per minute instead of traffic stress. Color
is never the only cue: each band also has its own line width and dash.</p>
{fig_massmap}
{bands}
<ul>
<li>The map shows the flat figure, before hills.</li>
<li>At zoom 10 and 11 it shows only wide open roads that run for 0.5 mi [0.8 km] or more. At zoom 12
and 13 it adds good roads. From zoom 14 it shows every road.</li>
<li>Trails, paths, protected bike lanes, painted bike lanes and alleys are not drawn.</li>
<li>A stretch rated Avoid shows only the word "AVOID", with no capacity, at every zoom.</li>
<li>Reviewed hazard reports are drawn as near-black rails beside the road (see
<a href="#hazards">Hazard reports</a>).</li>{MASS_STEEP}
<li>The map also shades federal land. If the start, the end or a stop is on federal land, the route
says to check permit requirements for gathering there. This is information, not legal advice.</li>
</ul>

<h2 id="charts">The three route charts</h2>
<p>A planned Mass Ride shows three charts, one under the other, in this order. They share one distance
axis, so a mile is in the same place on all three. Moving along one chart moves the others and the
marker on the map{c('charts')}.</p>
{fig_charts}
<ol>
<li><strong>Riders per minute.</strong> The figure along the route, with hills included, filled in the
band colors, with dotted guides at 60, 120 and 200. The narrowest point is marked, and the route reports
it twice: on the flat and with the hills. A dashed line shows what the ride size needs (see
<a href="#clearance">Crossing clearance</a>). Stretches rated Avoid show "Avoid", not a number.</li>
<li><strong>Corker load.</strong> How many corkers are holding junctions at once, with the front of the
ride at each point, and a tick at each junction that needs corkers. Stretches not checked for junctions
are hatched and labeled "NOT CHECKED". The chart never shows zero where it does not know.</li>
<li><strong>Elevation.</strong> The elevation line{c('usgs')}, with grades of 5% to 8% and of 8% or more
marked in amber.</li>
</ol>
<p>Under the charts, a fold holds tables of the climbs, the bottlenecks and the junctions, with the
corker load at each.</p>

<h2 id="hills">Hills</h2>
<p>On the route's riders chart, the flat figure is lowered by the grade{c('code')}:</p>
<ul>
<li><strong>Climbing</strong> past 1%, the group slows. The factor is 1 ÷ (1 + 12 × (grade − 1%)): 81% at
3%, 62.5% at 6%, 54% at 8%, and never under 30%. It builds up over the first 490 ft [150 m] of a climb,
so a short ramp costs little and a long climb costs the full amount.</li>
<li><strong>Descending</strong> past 4%, riders brake and leave more room. The factor is
1 ÷ (1 + 5 × (grade − 4%)): 83% at 8% down, and never under 60%. The pace is not raised.</li>
</ul>
{fig_hills}
<p>Neither factor comes from a measurement. The climb factor agrees with a study of commuters up to about
6%, and is gentler above that{c('parkin')}. No study of spacing on descents was found.</p>

<h2 id="hazards">Hazard reports</h2>
<p>Riders can mark stretches where rides have had problems. These reports are for Mass Ride only.</p>
<ul>
<li>A signed-in rider who is allowed to suggest changes picks a level and says what happened, in up to
500 characters.</li>
<li><strong>Caution:</strong> riders have had problems here; take care. Drawn as a dotted rail.</li>
<li><strong>Warning:</strong> riders have had serious problems here. Drawn as a dash-dot rail.</li>
<li>Nothing shows until a reviewer approves it. A reviewer can also delete it, or put it to the
community as a poll.</li>
<li>Both levels stay routable. They warn; they do not steer the route. Only Avoid takes a stretch out.</li>
<li>A stretch already rated Avoid cannot be reported: the map shows only "AVOID" there.</li>
<li>Approved hazards are named in the legend, the road panel and the route's directions.</li>
<li>Privacy: the report is kept by road. The spot you clicked is checked to be within 98 ft [30 m] of
the road, then dropped. Each rider can have at most 20 open reports, and one per road piece.</li>
</ul>

<h2 id="check">The literature check</h2>
<p>After the app was built, each of its constants was checked against published bicycle flow
studies{c('calib')}. Every published figure comes from everyday bicycle traffic: commuters on cycle
tracks, queues at signals, or students on closed test tracks. Reported capacities vary about threefold
between studies, so the literature can show whether a figure is plausible. It cannot set it precisely.</p>
{fig_evidence}
<p>What the check concluded:</p>
<ul>
<li><strong>The flat figure</strong>, 9.0 riders a minute per foot [29.5 per meter]: <em>supported</em>.
Field counts run from about 5.6 to 22 per foot{c("fhwa", "buch", "kaths", "seriani", "yuan")}. The model
is in the lower half, and below every experiment{c("guo24", "wierbos")}. Its closest match is the 10 ft
[3 m] wide track at high density{c('guo21')}.</li>
<li><strong>Density</strong>, one rider per 29 ft²: <em>supported</em>. Over the full width it is one rider
per 42 ft², inside the range where flow holds steady and looser than a jam{c('guo21')}.</li>
<li><strong>Share of width used</strong>, 0.7: <em>partly supported, and probably low</em>. Cycle tracks
suggest about 0.75 to 0.9{c("buch", "kaths")}. If video of wide streets shows 0.8 or more, their figures
would rise by about 14%.</li>
<li><strong>Pace</strong>, 4.3 mph: <em>supported</em> as the speed of a dense, moving flow, between about
1.8 and 4.3 mph{c("guo21", "guo24")}. Turning alone does not slow a rider that much: riders on their own
took tight turns at about 6.6 mph [10.6 km/h]{c('attalla')}. The slowing at a turn is the group's own.</li>
<li><strong>Hills</strong>: the climb factor is <em>supported</em> up to about 6%{c('parkin')}. The descent
factor is <em>not checked</em>: no study was found.</li>
<li><strong>Width rules</strong>: an 11 ft lane is the top of current guidance (10 ft is typical in
cities), so untagged streets may be read a little wide{c('nacto')}. An 8 ft parking lane and a 3.5 ft
door zone are <em>supported</em>{c("nacto", "nchrp")}.</li>
</ul>
<p>No constant has been changed.</p>

<h2 id="status">How solid each figure is</h2>
<p>Only the owner's counts of riders passing a point are measured and reliable. Most other figures are derived arithmetic, assumptions checked against design guides, or proposals still to be confirmed.</p>
{status}
{gaps}
<p>RouteMaker can still be useful here by doing honest arithmetic in the open. Counts of real DC rides on
straight sections, with the road width noted, would be the first real data on how fast a large group
clears a crossing.</p>
"""

html = page(
    "mass-ride", "Mass Ride",
    "How RouteMaker plans a large group ride in DC by riders per minute, group length, corkers and crossing "
    "clearance, and the evidence behind it.",
    body, R.items(),
)
