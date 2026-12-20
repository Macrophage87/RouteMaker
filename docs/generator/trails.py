import common
from html import escape

from common import V11, LTS, NARROW_LH, NARROW_W, Refs, arrow, box, figure, page, table, text
import glance

R = Refs([
    ("mtbscale", 'OpenStreetMap wiki, Key:mtb:scale, the mountain-bike difficulty scale S0 to S6. <a href="https://wiki.openstreetmap.org/wiki/Key:mtb:scale">wiki.openstreetmap.org</a>'),
    ("imba", 'OpenStreetMap wiki, Key:mtb:scale:imba, the International Mountain Bicycling Association (IMBA) trail difficulty rating as mapped in OpenStreetMap. <a href="https://wiki.openstreetmap.org/wiki/Key:mtb:scale:imba">wiki.openstreetmap.org</a>; IMBA: <a href="https://www.imba.com/">imba.com</a>'),
    ("osmkeys", 'OpenStreetMap wiki pages for the trail details RouteMaker reads: <a href="https://wiki.openstreetmap.org/wiki/Key:surface">surface</a>, <a href="https://wiki.openstreetmap.org/wiki/Key:smoothness">smoothness</a>, <a href="https://wiki.openstreetmap.org/wiki/Key:width">width</a>, <a href="https://wiki.openstreetmap.org/wiki/Key:trail_visibility">trail_visibility</a>, <a href="https://wiki.openstreetmap.org/wiki/Key:mtb:scale">mtb:scale:uphill</a> and <a href="https://wiki.openstreetmap.org/wiki/Key:sac_scale">sac_scale</a>'),
    ("osmnames", 'OpenStreetMap wiki pages for the names climbs are given: <a href="https://wiki.openstreetmap.org/wiki/Key:natural">natural</a> (peaks, hills, ridges and gaps), <a href="https://wiki.openstreetmap.org/wiki/Key:mountain_pass">mountain_pass</a> and <a href="https://wiki.openstreetmap.org/wiki/Key:place">place</a>'),
    ("wet", 'OpenStreetMap wiki, Conditional restrictions (for example <code>bicycle:conditional=no @ wet</code>). <a href="https://wiki.openstreetmap.org/wiki/Conditional_restrictions">wiki.openstreetmap.org</a>'),
    ("more", 'Mid-Atlantic Off-Road Enthusiasts (MORE), trail guide and trail conditions. <a href="https://more-mtb.org/collections/trails">more-mtb.org</a>'),
    ("usgs", 'U.S. Geological Survey, 3D Elevation Program (3DEP), public domain. Route and trail heights and climbs use the 1 arc-second tiles; the topo lines use the 1/3 arc-second tiles. <a href="https://www.usgs.gov/3d-elevation-program">usgs.gov/3d-elevation-program</a>'),
    ("climbcat", 'Climb categories by length times grade, the scale Strava and Garmin ClimbPro use, with a Category 5 added. <a href="https://support.strava.com/hc/en-us/articles/216917057-Climb-Categorization">Strava: Climb Categorization</a>; <a href="https://www8.garmin.com/manuals/webhelp/GUID-08ACA9FC-DEE6-4C8D-8A95-F62181C512E9/EN-US/GUID-EBAEC138-B55A-4730-8C10-DF21A40302A9.html">Garmin ClimbPro manual</a>'),
    ("tdf", 'Mountains classification in the Tour de France, and hors catégorie, Wikipedia. <a href="https://en.wikipedia.org/wiki/Mountains_classification_in_the_Tour_de_France">en.wikipedia.org</a>; <a href="https://en.wikipedia.org/wiki/Hors_cat%C3%A9gorie">en.wikipedia.org</a>'),
    ("opentopo", 'OpenTopoMap, the look the topo lines follow (brown contours, heavier index lines). Nothing of its style code is copied. <a href="https://opentopomap.org/">opentopomap.org</a>'),
    ("valhalla", 'Valhalla bicycle costing options (<code>bicycle_type</code>, <code>use_roads</code>, <code>use_hills</code>, <code>avoid_bad_surfaces</code>). <a href="https://valhalla.github.io/valhalla/api/turn-by-turn/api-reference/#bicycle-costing-options">valhalla.github.io</a>'),
    ("code", 'RouteMaker\'s plan and code for mountain biking, topo and climbs: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/MTB-TOPO-PLAN.md">docs/MTB-TOPO-PLAN.md</a>; ride type settings in <a href="https://github.com/Macrophage87/RouteMaker/blob/main/src/core/presets.py">src/core/presets.py</a>'),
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


def lines_at(x, y, lines, cls="ts", anchor="start", lh=19):
    return "\n".join(text(x, y + i * lh, t, cls, anchor) for i, t in enumerate(lines))

# Trail looks on the map (frontend/src/stressStyle.js MTB_TRAIL and MTB_LEVELS).
LEVELS = [
    ("Unrated", "#5f6368", "6 3"),
    ("1 Green", "#28702c", "18 4.5"),
    ("2 Blue", "#1565c0", "9 4.5"),
    ("3 Black", "#1c1917", "12 4.5 3 4.5"),
    ("4 Red", "#c62828", "12 4.5 3 4.5 3 4.5"),
]


# v0.45.0 (the owner, 2026-12-20: "The dashes in the mtb trails look a bit clunky"): a solid line with a trail
# sign along it (frontend/src/stressStyle.js MTB_SIGN), by level: none (a ring), circle, square, diamond, double diamond.
SIGNS = {"Unrated": "ring", "1 Green": "circle", "2 Blue": "square", "3 Black": "diamond", "4 Red": "double"}


def _sign(cx, y, colour, kind):
    """A level's trail sign as the map draws it, in a white outline."""
    o = 'stroke="#ffffff" stroke-width="4" paint-order="stroke"'
    d = lambda x: f'{x},{y - 8} {x + 8},{y} {x},{y + 8} {x - 8},{y}'
    if kind == "ring":
        return (f'<circle cx="{cx}" cy="{y}" r="5" fill="none" stroke="#ffffff" stroke-width="6.5"/>'
                f'<circle cx="{cx}" cy="{y}" r="5" fill="none" stroke="{colour}" stroke-width="2.5"/>')
    if kind == "circle":
        return f'<circle cx="{cx}" cy="{y}" r="7" fill="{colour}" {o}/>'
    if kind == "square":
        return f'<rect x="{cx - 6.25}" y="{y - 6.25}" width="12.5" height="12.5" fill="{colour}" {o}/>'
    if kind == "diamond":
        return f'<polygon points="{d(cx)}" fill="{colour}" {o}/>'
    return "".join(f'<polygon points="{d(x)}" fill="#ffffff" {o}/>' for x in (cx - 7, cx + 7)) + "".join(
        f'<polygon points="{d(x)}" fill="{colour}"/>' for x in (cx - 7, cx + 7))


def trail_sample(x, y, w, colour, dash, name=None):
    """A short trail line as the map draws it: a white edge, then the line in its colour (dashed before v0.45.0;
    solid with its trail sign since)."""
    if common.V450 and name in SIGNS:
        # The unrated trails are brown on the map (frontend/src/stressStyle.js MTB_TRAIL), no longer gray.
        colour = "#7a5536" if name == "Unrated" else colour
        return (
            f'<line x1="{x}" y1="{y}" x2="{x + w}" y2="{y}" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/>'
            f'<line x1="{x}" y1="{y}" x2="{x + w}" y2="{y}" stroke="{colour}" stroke-width="3.5"/>'
            + _sign(x + w / 2, y, colour, SIGNS[name])
        )
    return (
        f'<line x1="{x}" y1="{y}" x2="{x + w}" y2="{y}" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/>'
        f'<line x1="{x}" y1="{y}" x2="{x + w}" y2="{y}" stroke="{colour}" stroke-width="3.5" stroke-dasharray="{dash}"/>'
        f'<rect x="{x}" y="{y - 3.5}" width="{w}" height="7" fill="none" stroke="#1c1917" stroke-width="0.6"/>'
    )


# ---- Figure: two OpenStreetMap scales onto one level ---------------------------------------
F = "scales"
LX, MX, RX = 30, 330, 640
BW, BH = 150, 30
cw = []
cw.append(text(LX + BW / 2, 22, "mtb:scale (S0 to S6)", "tb", "middle"))
cw.append(text(MX + 70, 22, "RouteMaker level", "tb", "middle"))
cw.append(text(RX + BW / 2, 22, "mtb:scale:imba (0 to 4)", "tb", "middle"))
level_y = {}
LV = [
    (None, "No level", "ordinary unpaved path", None),
    (1, "1 Green", "", "#28702c"),
    (2, "2 Blue", "", "#1565c0"),
    (3, "3 Black", "", "#1c1917"),
    (4, "4 Red", "", "#c62828"),
]
for i, (lv, name, sub, colour) in enumerate(LV):
    y = 50 + i * 62 + (0 if lv != 4 else 31)
    level_y[lv] = y + 20
    if colour:
        cw.append(f'<rect x="{MX}" y="{y}" width="140" height="40" rx="6" fill="{colour}" stroke="#1c1917" stroke-width="0.8"/>')
        cw.append(f'<text class="tw" x="{MX + 70}" y="{y + 25}" text-anchor="middle">{name}</text>')
    else:
        cw.append(box(MX, y, 140, 40, [name, sub]))
for g in range(7):
    y = [55, 117, 179, 241, 286, 326, 366][g]
    cw.append(box(LX, y - 15, BW, BH, [f"S{g}"], bold_first=True))
    target = None if g == 0 else min(g, 4)
    cw.append(arrow(F, LX + BW, y, MX - 4, level_y[target]))
for g in range(5):
    y = [55, 117, 179, 241, 326][g]
    cw.append(box(RX, y - 15, BW, BH, [f"IMBA {g}"], bold_first=True))
    target = None if g == 0 else g
    cw.append(arrow(F, RX, y, MX + 144, level_y[target]))
cw.append(text(470, 410, "Both tagged: the harder level wins. Neither tagged: Not rated.", "ts", "middle"))

def scales_narrow():
    N = "scales-n"
    g = []
    y = 0
    for title, rows in (
        ("mtb:scale (S0 to S6)", [(["S0"], None), (["S1"], 1), (["S2"], 2), (["S3"], 3), (["S4", "S5", "S6"], 4)]),
        ("mtb:scale:imba (0 to 4)", [(["IMBA 0"], None), (["IMBA 1"], 1), (["IMBA 2"], 2), (["IMBA 3"], 3), (["IMBA 4"], 4)]),
    ):
        g.append(text(10, y + 20, title, "tb"))
        g.append(text(310, y + 20, "RouteMaker level", "ts", "end"))
        y += 34
        for names, lv in rows:
            n = len(names)
            rh = 48 if lv is None else max(36, n * 36 - 4)
            for k, nm in enumerate(names):
                cy = y + rh / 2 + (k - (n - 1) / 2) * 36
                g.append(nbox(10, cy - 15, 90, 30, [nm]))
                g.append(arrow(N, 100, cy, 146, y + rh / 2))
            if lv is None:
                g.append(nbox(150, y - 7, 160, 62, ["No level"], ["ordinary unpaved", "path"]))
            else:
                name, colour = LV[lv][1], LV[lv][3]
                g.append(f'<rect x="150" y="{y + rh / 2 - 18}" width="160" height="36" rx="6" fill="{colour}" stroke="#1c1917" stroke-width="0.8"/>')
                g.append(f'<text class="tw" x="230" y="{y + rh / 2 + 5}" text-anchor="middle">{name}</text>')
            y += rh + 14
        y += 12
    g.append(lines_at(10, y + 6, ["Both tagged: the harder level wins.", "Neither tagged: Not rated."]))
    return y + 32, "\n".join(g)

fig_scales = figure(
    F, "How two OpenStreetMap difficulty scales become one trail level",
    "Two scales feed one RouteMaker level. On mtb:scale, S0 is no level (an ordinary unpaved path), S1 is "
    "level 1 Green, S2 is level 2 Blue, S3 is level 3 Black, and S4, S5 and S6 are all level 4 Red. On the "
    "IMBA scale, 0 is no level, 1 is Green, 2 is Blue, 3 is Black and 4 is Red. When a trail has both "
    "ratings the harder level wins. With neither, the trail is Not rated.",
    830, 424, "\n".join(cw),
    "S1 matches IMBA 1, S2 matches IMBA 2, and so on; the steepest three steps of mtb:scale share level 4"
    + c("mtbscale", "imba", "code") + ".",
    narrow=scales_narrow(),
)

# ---- Figure: which trails each ride type may use ----------------------------------------
F = "access"
X0, CW, RH, Y0 = 200, 104, 50, 74
cols = LEVELS + [("Closed to bikes", None, None)]
rows = [
    ("Mountain Bike", ["Yes, counts", "Yes", "Yes, the", "If you", "If you", "No"],
     ["as level 2", "", "default limit", "allow 3", "allow 4", ""]),
    ("Gravel", ["Yes", "Yes", "No", "No", "No", "No"], [""] * 6),
    ("Mountain Goat", ["Yes", "Yes", "No", "No", "No", "No"], [""] * 6),
    # v0.23.0 (#1085): the Easy MTB trails switch on Default and Trailmaxxing.
    *([("Easy MTB trails on", ["Yes", "Yes", "No", "No", "No", "No"], [""] * 6)] if common.V230 else []),
    ("Every other ride type", ["To a point", "No", "No", "No", "No", "No"] if V11 else ["Only if", "No", "No", "No", "No", "No"],
     ["on it", "", "", "", "", ""] if V11 else ["you're on it", "", "", "", "", ""]),
]
ac = []
for i, (name, colour, dash) in enumerate(cols):
    x = X0 + i * CW
    ac.append(text(x + CW / 2 - 4, 22, name, "tb", "middle"))
    if colour:
        ac.append(trail_sample(x + 10, 44, CW - 28, colour, dash, name))
    else:
        ac.append(text(x + CW / 2 - 4, 48, "or unclear access", "ts", "middle"))
for r, (name, first, second) in enumerate(rows):
    y = Y0 + r * (RH + 8)
    ac.append(text(X0 - 12, y + RH / 2 + 5, name, "tb", "end"))
    for i in range(len(cols)):
        x = X0 + i * CW
        yes = first[i] != "No"
        lines = [first[i]] + ([second[i]] if second[i] else [])
        ac.append(box(x, y, CW - 8, RH, lines, "bxa" if yes else "bx", bold_first=True))
ac.append(text(X0 + 3 * CW - 4, Y0 + len(rows) * (RH + 8) + 14, ("Unrated and Green trails: open to the off-road ride types and Easy MTB trails. Blue, Black, Red: Mountain Bike only." if common.V230 else "Unrated and Green trails: open to all three off-road ride types. Blue, Black, Red: Mountain Bike only."), "ts", "middle"))
H_ACCESS = Y0 + len(rows) * (RH + 8) + 26

def access_narrow():
    g = []
    y = 0
    panels = [
        ("Mountain Bike", [["Yes, counts", "as level 2"], ["Yes"], ["Yes, the", "default limit"], ["If you", "allow 3"], ["If you", "allow 4"], ["No"]]),
        ("Gravel", [["Yes"], ["Yes"], ["No"], ["No"], ["No"], ["No"]]),
        ("Mountain Goat", [["Yes"], ["Yes"], ["No"], ["No"], ["No"], ["No"]]),
        *([("Easy MTB trails on", [["Yes"], ["Yes"], ["No"], ["No"], ["No"], ["No"]])] if common.V230 else []),
    ]
    for name, answers in panels:
        g.append(text(10, y + 20, name, "tb"))
        y += 30
        for (lvname, colour, dash), ans in zip(cols, answers):
            h = 30 + 20 * (len(ans) - 1) + (6 if len(ans) > 1 else 0)
            h = max(h, 42) if colour is None else h
            mid = y + h / 2
            if colour:
                g.append(trail_sample(12, mid, 40, colour, dash, lvname))
                g.append(text(62, mid + 5, lvname, "t"))
            else:
                g.append(text(12, mid - 3, "Closed to bikes", "t"))
                g.append(text(12, mid + 15, "or unclear access", "ts"))
            yes = ans[0] != "No"
            g.append(nbox(170, y, 140, h, ans[:1], ans[1:], "bxa" if yes else "bx"))
            y += h + 6
        y += 14
    g.append(text(10, y + 20, "Every other ride type", "tb"))
    g.append(nbox(10, y + 30, 300, 54, ["Unrated: to a point on it" if V11 else "Unrated: only if you're on it"], ["Rated: no, at every level"], "bxa"))
    y += 30 + 54 + 26
    g.append(lines_at(10, y, ["Unrated and Green trails: open to the", "off-road ride types and Easy MTB trails.", "Blue, Black, Red: Mountain Bike only."] if common.V230 else
                      ["Unrated and Green trails: open to all", "three off-road ride types. Blue, Black,", "Red: Mountain Bike only."]))
    return y + 48, "\n".join(g)

# v0.11.0 (#352): long trails are named from zoom 10 once the tiles carry their names there.
MAJOR_NAMED = ("zoom 12 (zoom 10 from the next map update)" if V11
               else "zoom 12, the zoom every street appears at")
DIRT_RULE = ("But a stop, via point or end you put on a dirt trail is routed to along it, and along the dirt\n"
             "trails joined to it. Starting on one is not enough, as whether it is rideable depends on the weather.\n"
             "Once you are riding a dirt trail, or your route takes you onto one, every re-route on that ride may\n"
             "use any dirt trail.\n"
             "Pressing Road closed on a dirt trail during a ride keeps that ride's re-routes off dirt trails, even\nto a stop on one, until you plan again; a road that only crosses a dirt trail does not count." if V11 else
             "But a dirt\ntrail you are riding, or put a stop or via point on, is routed along, and so are the dirt trails joined\n"
             "to it, so a re-route no longer turns you back off it.")
fig_access = figure(
    F, "Which mountain-bike trails each ride type may use",
    "A grid of ride types against trail ratings. Mountain Bike: unrated trails yes, counted as level 2; "
    "level 1 Green yes; level 2 Blue yes, the default limit; level 3 Black only if you allow level 3; "
    "level 4 Red only if you allow level 4. Gravel and Mountain Goat: unrated yes, Green yes, Blue, Black "
    "and Red no. " + ("Default and Trailmaxxing with Easy MTB trails on: unrated yes, Green yes, Blue, Black and Red no. " if common.V230 else "")
    + "Every other ride type: an unrated trail only " + ("to reach a point on it, or once you are riding one or your route uses one" if V11 else "if you are on it or put a point on it") + " (not "
    "E-bike, " + ("Road Bike, " if common.V180 else "") + "Mass Ride, electric assist or weekends), and no rated trail. Trails closed to bikes, or where access is "
    "unclear, are closed to every ride type.",
    X0 + 6 * CW + 10, H_ACCESS, "\n".join(ac),
    ("Each level has its own color and its own trail sign along the line, so color is never the only cue. A rating "
     if common.V450 else "Each level has its own color and its own dash pattern, so color is never the only cue. A rating ")
    + "comes from OpenStreetMap's mtb:scale" + c("mtbscale") + " or IMBA rating" + c("imba") + ", whichever "
    "is harder." + c("code"),
    narrow=access_narrow(),
)

# ---- Figure: how the three ride types weigh traffic, hills and surface --------------------
F = "weigh"
X0, X1 = 230, 760
scales = [
    ("Traffic slider start", "0 direct", "100 calmest", 0, 100,
     [("Gravel", 70 if common.V300 else 40), ("Mountain Goat", 40), ("Mountain Bike", 80)]),
    ("Hills slider start", "-100 avoid hills (1%)" if common.V12 else "-100 avoid hills", "+100 (15%)" if common.V12 else "+100", -100, 100,
     [("Gravel", 0), ("Mountain Goat", 100), ("Mountain Bike", 50)]),
    ("Rough-surface avoidance", "0 none", "1 strong", 0, 1,
     [("Mountain Goat", 0.1), ("Gravel", 0.0), ("Mountain Bike", 0.0)]),
]
MARK = {"Gravel": ("#8a4b08", "G"), "Mountain Goat": ("#9d174d", "MG"), "Mountain Bike": ("#5b21b6", "MB")}
wg = []
for i, (label, lo, hi, vmin, vmax, pts) in enumerate(scales):
    y = 90 + i * 110
    wg.append(text(X0 - 14, y + 5, label, "tb", "end"))
    wg.append(f'<line class="axis" x1="{X0}" y1="{y}" x2="{X1}" y2="{y}"/>')
    wg.append(text(X0, y + 24, lo, "ts", "start"))
    wg.append(text(X1, y + 24, hi, "ts", "end"))
    placed = []
    for stack, (name, v) in enumerate(pts):
        x = X0 + (X1 - X0) * (v - vmin) / (vmax - vmin)
        colour, short = MARK[name]
        cy = y - 14 - stack * 26
        placed.append((name, v, x, cy, colour, short))
        wg.append(f'<line x1="{x:.1f}" y1="{y}" x2="{x:.1f}" y2="{cy:.1f}" stroke="{colour}" stroke-width="1.5"/>')
    for name, v, x, cy, colour, short in placed:
        wg.append(f'<circle cx="{x:.1f}" cy="{cy:.1f}" r="12" fill="{colour}" stroke="#ffffff" stroke-width="1.5"/>')
        wg.append(f'<text class="tw" x="{x:.1f}" y="{cy + 4:.1f}" text-anchor="middle" style="font-size:10.5px">{short}</text>')
        # Gravel 70 (#1378) sits under Mountain Bike's stem, so its label goes on the left.
        if x > X1 - 120 or (common.V300 and i == 0 and name == "Gravel"):
            wg.append(text(x - 16, cy + 4, f"{name} {v:g}", "ts", "end"))
        else:
            wg.append(text(x + 16, cy + 4, f"{name} {v:g}", "ts"))
    if i == 1:
        x0 = X0 + (X1 - X0) * 0.5
        wg.append(f'<line class="grid" x1="{x0}" y1="{y - 6}" x2="{x0}" y2="{y + 6}"/>')
        wg.append(text(x0, y + 24, "0", "ts", "middle"))

def weigh_narrow():
    A0, A1 = 22, 298
    g = []
    y0 = 0
    for i, (label, lo, hi, vmin, vmax, pts) in enumerate(scales):
        g.append(text(10, y0 + 20, label, "tb"))
        y = y0 + 30 + 3 * 30 + 6
        g.append(f'<line class="axis" x1="{A0}" y1="{y}" x2="{A1}" y2="{y}"/>')
        g.append(text(A0 - 6, y + 24, lo, "ts", "start"))
        g.append(text(A1 + 6, y + 24, hi, "ts", "end"))
        if i == 1:
            x0 = (A0 + A1) / 2
            g.append(f'<line class="grid" x1="{x0}" y1="{y - 6}" x2="{x0}" y2="{y + 6}"/>')
            g.append(text(x0, y + 24, "0", "ts", "middle"))
        placed = []
        for stack, (name, v) in enumerate(pts):
            x = A0 + (A1 - A0) * (v - vmin) / (vmax - vmin)
            colour, short = MARK[name]
            cy = y - 18 - stack * 30
            placed.append((name, v, x, cy, colour, short))
            g.append(f'<line x1="{x:.1f}" y1="{y}" x2="{x:.1f}" y2="{cy:.1f}" stroke="{colour}" stroke-width="1.5"/>')
        for name, v, x, cy, colour, short in placed:
            g.append(f'<circle cx="{x:.1f}" cy="{cy:.1f}" r="14" fill="{colour}" stroke="#ffffff" stroke-width="1.5"/>')
            g.append(f'<text class="tw" x="{x:.1f}" y="{cy + 4.5:.1f}" text-anchor="middle" style="font-size:12px">{short}</text>')
        for name, v, x, cy, colour, short in placed:
            right = x <= 170
            g.append(f'<text class="ts" x="{x + (19 if right else -19):.1f}" y="{cy + 5:.1f}" text-anchor="{"start" if right else "end"}" '
                     f'style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">{escape(name)} {v:g}</text>')
        y0 = y + 44
    return y0 - 6, "\n".join(g)

fig_weigh = figure(
    F, "How Gravel, Mountain Goat and Mountain Bike weigh traffic, hills and surface",
    "Three scales with a dot for each ride type. Traffic slider start, from 0 direct to 100 calmest: Gravel "
    "40, Mountain Goat 40, Mountain Bike 80. Hills slider start, from minus 100 (avoid hills) to plus 100: "
    + ("Gravel 0 (an 8% grade), Mountain Goat 100 (seek climbs), Mountain Bike 50 (a 12% grade). " if common.V12 else
       "Gravel 0, Mountain Goat 100 (seek climbs), Mountain Bike 50 (fine with hills). ") + "Rough-surface "
    "avoidance, from 0 to 1: Gravel 0, Mountain Goat 0.1, Mountain Bike 0.",
    800, 350, "\n".join(wg),
    "Where each ride type starts. You can move both sliders. Gravel and Mountain Goat plan as a cyclocross "
    "bike, which takes gravel in its stride; Mountain Bike plans as a mountain bike, which takes every "
    "surface" + c("valhalla", "code") + ".",
    narrow=weigh_narrow(),
)

# ---- Figure: how climbs are colored and shaped -------------------------------------------
F = "climbs"
SURF = [
    ("#9d174d", "Road"),
    ("#0f766e", "Paved path, no traffic"),
    ("#8a4b08", "Gravel or dirt"),
    ("#5b21b6", "Mountain-bike trail"),
]


def marker(shape, cx, cy, colour, num):
    r = 15
    if shape == "circle":
        s = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{colour}" stroke="#ffffff" stroke-width="2.5"/>'
    elif shape == "square":
        q = r * 0.86
        s = f'<rect x="{cx - q}" y="{cy - q}" width="{2 * q}" height="{2 * q}" fill="{colour}" stroke="#ffffff" stroke-width="2.5"/>'
    else:
        d = r * 1.18
        s = f'<polygon points="{cx},{cy - d} {cx + d},{cy} {cx},{cy + d} {cx - d},{cy}" fill="{colour}" stroke="#ffffff" stroke-width="2.5"/>'
    outline = {
        "circle": f'<circle cx="{cx}" cy="{cy}" r="{r + 1.6}" fill="none" stroke="#1c1917" stroke-width="0.8"/>',
        "square": f'<rect x="{cx - r * 0.86 - 1.6}" y="{cy - r * 0.86 - 1.6}" width="{2 * r * 0.86 + 3.2}" height="{2 * r * 0.86 + 3.2}" fill="none" stroke="#1c1917" stroke-width="0.8"/>',
        "diamond": "",
    }[shape]
    return s + outline + f'<text class="tw" x="{cx}" y="{cy + 4.5}" text-anchor="middle">{num}</text>'


cl = []
cl.append(text(20, 24, "Shape: the climb's average grade", "tb"))
for i, (shape, words, num) in enumerate((("circle", "Gentle: under 4%", "4"), ("square", "Moderate: 4 to 7.9%", "3"), ("diamond", "Steep: 8% or more", "2"))):
    x = 50 + i * 250
    cl.append(marker(shape, x, 66, "#9d174d", num))
    cl.append(text(x + 28, 71, words, "t"))
cl.append(text(20, 124, "Color: what most of the climb is ridden on", "tb"))
for i, (colour, words) in enumerate(SURF):
    x = 50 + (i % 2) * 380
    y = 164 + (i // 2) * 50
    cl.append(marker("square", x, y, colour, "4"))
    cl.append(text(x + 28, y + 5, words, "t"))
cl.append(text(20, 262, "The number is the climb's category: 5 (smallest) to 1, then HC.", "ts"))

def climbs_narrow():
    g = [text(10, 22, "Shape: the climb's average grade", "tb")]
    y = 58
    for shape, words, num in (("circle", "Gentle: under 4%", "4"), ("square", "Moderate: 4 to 7.9%", "3"), ("diamond", "Steep: 8% or more", "2")):
        g.append(marker(shape, 34, y, "#9d174d", num))
        g.append(text(64, y + 5, words, "t"))
        y += 44
    g.append(text(10, y + 4, "Color: what most of the climb", "tb"))
    g.append(text(10, y + 24, "is ridden on", "tb"))
    y += 60
    for colour, words in SURF:
        g.append(marker("square", 34, y, colour, "4"))
        g.append(text(64, y + 5, words, "t"))
        y += 44
    g.append(lines_at(10, y + 2, ["The number is the climb's category:", "5 (smallest) to 1, then HC."]))
    return y + 32, "\n".join(g)

fig_climbs = figure(
    F, "How the Climbs layer draws a climb",
    "Each climb has a marker at its summit with its category number inside. The marker's shape is its "
    "average grade: a circle under 4%, a square from 4 to 7.9%, a diamond for 8% or more, so a diamond "
    "means steep. The marker's color is what most of the climb is ridden on: dark pink for a road, teal "
    "for a paved path with no traffic, brown for gravel or dirt, purple for a mountain-bike trail.",
    800, 276, "\n".join(cl),
    "The climb card and the list of climbs on your route say the surface and the steepness in words "
    "too." + c("climbcat", "code"),
    narrow=climbs_narrow(),
)

# ---- Figure: climb category thresholds, to scale ------------------------------------------
F = "cats"
X0, X1, MAXS = 40, 800, 90_000
CAT = [("5", 4_000, 8_000), ("4", 8_000, 16_000), ("3", 16_000, 32_000), ("2", 32_000, 64_000), ("1", 64_000, 80_000), ("HC", 80_000, 90_000)]
SHADE = ["#e7e5e4", "#d6d3d1", "#a8a29e", "#78716c", "#57534e", "#292524"]
ct = []
sx = lambda v: X0 + (X1 - X0) * v / MAXS
ct.append(f'<rect x="{sx(0)}" y="40" width="{sx(4000) - sx(0):.1f}" height="44" fill="none" stroke="#1c1917" stroke-width="0.8" stroke-dasharray="3 3"/>')
for i, (name, lo, hi) in enumerate(CAT):
    ink = "tk" if i < 3 else "tw"
    ct.append(f'<rect x="{sx(lo):.1f}" y="40" width="{sx(hi) - sx(lo):.1f}" height="44" fill="{SHADE[i]}" stroke="#1c1917" stroke-width="0.8"/>')
    label = name if name == "HC" else (name if i == 0 else f"Cat {name}")
    ct.append(f'<text class="{ink}" x="{(sx(lo) + sx(hi)) / 2:.1f}" y="67" text-anchor="middle">{label}</text>')
for v, gain in ((4_000, "131 ft"), (8_000, "262 ft"), (16_000, "525 ft"), (32_000, "1,050 ft"), (64_000, "2,100 ft"), (80_000, "2,625 ft")):
    x = sx(v)
    ct.append(f'<line class="axis" x1="{x:.1f}" y1="84" x2="{x:.1f}" y2="92"/>')
    anchor = "end" if v == 4_000 else ("start" if v == 8_000 else "middle")
    dx = -2 if v == 4_000 else (2 if v == 8_000 else 0)
    ct.append(f'<line class="axis" x1="{x:.1f}" y1="32" x2="{x:.1f}" y2="40"/>')
    ct.append(text(x + dx, 106, f"{v:,}", "ts", anchor))
    ct.append(text(x + dx, 26, gain, "ts", anchor))
ct.append(text(sx(0) + 2, 67, "none", "ts", "start"))
ct.append(text((X0 + X1) / 2, 130, "Bottom: score = length in meters x average grade in percent. Top: height gained.", "ts", "middle"))

def cats_narrow():
    T, B = 44, 524
    vy = lambda v: B - (B - T) * v / MAXS
    L, R_ = 108, 196
    g = [text(L - 8, 22, "Score", "tb", "end"), text(R_ + 8, 22, "Height gained", "tb")]
    g.append(f'<rect x="{L}" y="{vy(4000):.1f}" width="{R_ - L}" height="{vy(0) - vy(4000):.1f}" fill="none" stroke="#1c1917" stroke-width="0.8" stroke-dasharray="3 3"/>')
    g.append(text((L + R_) / 2, vy(2000) + 5, "none", "ts", "middle"))
    for i, (name, lo, hi) in enumerate(CAT):
        ink = "tk" if i < 3 else "tw"
        g.append(f'<rect x="{L}" y="{vy(hi):.1f}" width="{R_ - L}" height="{vy(lo) - vy(hi):.1f}" fill="{SHADE[i]}" stroke="#1c1917" stroke-width="0.8"/>')
        label = name if name == "HC" else (name if i == 0 else f"Cat {name}")
        g.append(f'<text class="{ink}" x="{(L + R_) / 2}" y="{(vy(lo) + vy(hi)) / 2 + 5:.1f}" text-anchor="middle">{label}</text>')
    for v, gain in ((4_000, "131 ft"), (8_000, "262 ft"), (16_000, "525 ft"), (32_000, "1,050 ft"), (64_000, "2,100 ft"), (80_000, "2,625 ft")):
        y = vy(v)
        dy = 6 if v == 4_000 else (-1 if v == 8_000 else 5)
        g.append(f'<line class="axis" x1="{L - 6}" y1="{y:.1f}" x2="{L}" y2="{y:.1f}"/>')
        g.append(f'<line class="axis" x1="{R_}" y1="{y:.1f}" x2="{R_ + 6}" y2="{y:.1f}"/>')
        g.append(text(L - 10, y + dy, f"{v:,}", "ts", "end"))
        g.append(text(R_ + 10, y + dy, gain, "ts"))
    g.append(lines_at(10, B + 30, ["Left: score = length in meters x", "average grade in percent.", "Right: height gained."]))
    return B + 76, "\n".join(g)

fig_cats = figure(
    F, "Climb categories by score, drawn to scale",
    "A bar from a score of 0 to 90,000, drawn to scale. Under 4,000 is not a climb. Category 5 runs from "
    "4,000 to 8,000 (131 to 262 feet gained), Category 4 from 8,000 to 16,000 (to 525 feet), Category 3 "
    "from 16,000 to 32,000 (to 1,050 feet), Category 2 from 32,000 to 64,000 (to 2,100 feet), Category 1 "
    "from 64,000 to 80,000 (to 2,625 feet), and Hors Categorie above 80,000.",
    840, 142, "\n".join(ct),
    "Each category needs double the score of the one below it, except HC, which starts at 80,000. The "
    "dashed box is too small to be a climb" + c("climbcat") + ".",
    narrow=cats_narrow(),
)

# ---- Figure: layers each ride type turns on -----------------------------------------------
F = "layers"
X0, CW = 250, 170
lay_cols = ["Mountain-bike trails", "Topo lines", "Climbs"]
lay_rows = [
    ("Gravel", [True, True, False]),
    ("Mountain Bike", [True, True, False]),
    ("Mountain Goat", [False, True, True]),
    ("Every other ride type", [False, False, False]),
]
ly = []
for i, name in enumerate(lay_cols):
    ly.append(text(X0 + i * CW + (CW - 10) / 2, 24, name, "tb", "middle"))
for r, (name, on) in enumerate(lay_rows):
    y = 40 + r * 48
    ly.append(text(X0 - 14, y + 25, name, "tb", "end"))
    for i, v in enumerate(on):
        x = X0 + i * CW
        ly.append(box(x, y, CW - 10, 38, ["Turned on" if v else "Off until you turn it on"], "bxa" if v else "bx", bold_first=v))

def layers_narrow():
    CWn = 100
    g = []
    heads = [["Mountain-", "bike trails"], ["Topo lines"], ["Climbs"]]
    for i, hl in enumerate(heads):
        for k, t in enumerate(hl):
            g.append(text(10 + i * CWn + (CWn - 6) / 2, 20 + k * 19 + (19 if len(hl) == 1 else 0), t, "tb", "middle"))
    y = 54
    for name, on in lay_rows:
        g.append(text(10, y + 18, name, "tb"))
        y += 26
        for i, v in enumerate(on):
            x = 10 + i * CWn
            g.append(nbox(x, y, CWn - 6, 36, ["Turned on"] if v else [], [] if v else ["Off"], "bxa" if v else "bx"))
        y += 48
    g.append(lines_at(10, y + 8, ["Off: off until you turn it on."]))
    return y + 20, "\n".join(g)

fig_layers = figure(
    F, "The map layers each ride type turns on",
    "A grid of ride types against three map layers. Gravel and Mountain Bike turn on the mountain-bike "
    "trails and the topo lines. Mountain Goat turns on the topo lines and the climbs. Every other ride type "
    "turns on none of them; each layer stays off until you turn it on in Layers, Trails and terrain.",
    X0 + 3 * CW, 40 + 4 * 48 + 6, "\n".join(ly),
    "A ride type turns a layer on when you switch to it from a ride type that does not. You can still turn "
    "the layer off, and RouteMaker does not save that as your own choice." + c("code"),
    narrow=layers_narrow(),
)

# ---- Figure: tapping a trail ------------------------------------------------------------
F = "tap"
tp = []
tp.append(box(10, 50, 150, 64, ["Tap a trail", "on the map"]))
tp.append(box(220, 6, 250, 56, ["What it is like", "surface, smoothness, width, visibility"], "bxa"))
tp.append(box(220, 74, 250, 56, ["Elevation profile", "length, up, down, steepest grade"], "bxa"))
tp.append(box(220, 142, 250, 56, ["Who can ride it", "its rating, or Not rated"], "bxa"))
tp.append(box(530, 74, 230, 56, ["Route through this trail", "if your ride type uses it"]))
tp.append(arrow(F, 160, 70, 218, 34))
tp.append(arrow(F, 160, 82, 218, 102))
tp.append(arrow(F, 160, 94, 218, 170))
tp.append(arrow(F, 470, 102, 528, 102))
tp.append(text(385, 226, "No traffic stress lines: a trail has no traffic to rate.", "ts", "middle"))

def tap_narrow():
    N = "tap-n"
    g = [nbox(10, 8, 300, 54, ["Tap a trail"], ["on the map"])]
    y = 80
    mids = []
    for bold, small in ((["What it is like"], ["surface, smoothness,", "width, visibility"]),
                        (["Elevation profile"], ["length, up, down,", "steepest grade"]),
                        (["Who can ride it"], ["its rating, or Not rated"])):
        h = 30 + LH * len(small)
        g.append(nbox(40, y, 270, h, bold, small, "bxa"))
        mids.append(y + h / 2)
        g.append(arrow(N, 22, y + h / 2, 38, y + h / 2))
        y += h + 12
    g.append(f'<path class="ar" d="M22,62 L22,{mids[-1]}"/>')
    g.append(arrow(N, 175, y - 12, 175, y + 12))
    y += 16
    g.append(nbox(40, y, 270, 54, ["Route through this trail"], ["if your ride type uses it"]))
    y += 54
    g.append(lines_at(10, y + 26, ["No traffic stress lines: a trail has no", "traffic to rate."]))
    return y + 54, "\n".join(g)

fig_tap = figure(
    F, "What a tap on a mountain-bike trail shows",
    "Tapping a trail opens a panel with three parts: what the trail is like (its surface, smoothness, width "
    "and how easy it is to follow), an elevation profile of the section (length, height up and down, "
    "steepest grade), and who can ride it (its rating, or Not rated). If your ride type uses the trail, a "
    "Route through this trail button adds a via point on it. The panel shows no traffic stress.",
    770, 240, "\n".join(tp),
    "A detail the trail's mappers did not record is left out, never guessed" + c("osmkeys") + ".",
    narrow=tap_narrow(),
)

# ---- Tables ---------------------------------------------------------------------------------
compare = table(
    "The three off-road ride types compared",
    ["", "Gravel", "Mountain Goat", "Mountain Bike"],
    [
        ["Aims for", "Mixed roads and gravel", "Climbs", "Mountain-bike trails"],
        ["Traffic slider starts", "40", "40", "80"],
        ["Hills slider starts", "8%" if common.V12 else "0, neutral", "100, seeks climbs", "12%" if common.V12 else "50, fine with hills"],
        ["Unpaved surfaces", "Cost nothing extra", "Cost very little", "Cost nothing extra"],
        ["Trails it may use", "Unrated and Green", "Unrated and Green", "Unrated (as level 2) up to your hardest level"],
        ["Pace for times", "12.4 mph [20 km/h]", "12.4 mph [20 km/h]", "About 10 mph [16 km/h]; 6.2 mph [10 km/h] on trails"],
        ["Layers turned on", "Trails, topo", "Topo, climbs", "Trails, topo"],
    ],
)

crosswalk = table(
    "The crosswalk from OpenStreetMap ratings to RouteMaker levels",
    ["RouteMaker level", "mtb:scale", "mtb:scale:imba", "On the map"],
    [
        ["No level", "S0", "0", "An ordinary unpaved path, not a mountain-bike trail"],
        ["1, Green", "S1", "1", "Green, circle sign" if common.V450 else "Green, long dashes"],
        ["2, Blue", "S2", "2", "Blue, square sign" if common.V450 else "Blue, short dashes"],
        ["3, Black", "S3", "3", "Black, diamond sign" if common.V450 else "Black, dash-dot"],
        ["4, Red", "S4, S5 or S6", "4", "Red, double diamond sign" if common.V450 else "Red, dash-dot-dot"],
        ["Not rated", "none", "none", "Brown, ring sign" if common.V450 else "Earth-toned dashes" if V11 else "Gray dashes"],
    ],
)

cats = table(
    "Climb categories",
    ["Category", "Score over", "Height gained, over"],
    [
        ["5", "4,000", "131 ft [40 m]"],
        ["4", "8,000", "262 ft [80 m]"],
        ["3", "16,000", "525 ft [160 m]"],
        ["2", "32,000", "1,050 ft [320 m]"],
        ["1", "64,000", "2,100 ft [640 m]"],
        ["HC (hors catégorie)", "80,000", "2,625 ft [800 m]"],
    ],
    num_cols=(1, 2),
)

climb_counts = table(
    "Climbs by category, with an example of each",
    ["Category", "Climbs", "Example"],
    [
        ["HC", "0", "None in the region"],
        ["1", "0", "None in the region"],
        ["2", "2", "From Thurmont up Catoctin Mountain: 7.5 mi [12.1 km] at 3.0%, 1,207 ft [368 m] gained"],
        ["3", "54", "Middlepoint Road, Catoctin Mountain: 1.45 mi [2.34 km] at 9.9%, 758 ft [231 m]; Snider Lane, Loudoun Heights: 0.99 mi [1.59 km] at 13.7%, 715 ft [218 m]"],
        ["4", "367", "Ilchester Road out of the Patapsco valley: 1.10 mi [1.77 km] at 6.8%, 397 ft [121 m]; Porter Street NW out of Rock Creek, DC: 1.29 mi [2.07 km] at 5.0%, 341 ft [104 m]"],
        ["5", "3,327", "Most climbs out of Rock Creek Park in DC: typically 0.5 to 1.3 mi [0.8 to 2.1 km], gaining 130 to 260 ft [40 to 80 m]"],
    ],
    num_cols=(1,),
)

body = f"""
<p class="lead">Three of RouteMaker's ride types leave the pavement: Gravel, Mountain Goat and Mountain
Bike. Each plans differently from the everyday ride types. This page covers the trails they use, how
trails are rated, the Climbs and topo layers, and what a tap on a trail tells you. For every other ride
type, see <a href="/about/ride-types.html#adventure">Adventure ride types</a>.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{glance.trails()}
<ul>
<li><strong>Mountain Bike</strong> is for riding mountain-bike trails. It looks for them, up to the
hardest level you choose, and links them with calm roads.</li>
<li><strong>Mountain Goat</strong> is for climbing. It looks for categorized climbs near your line.</li>
<li><strong>Gravel</strong> is for mixed surfaces. Unpaved roads and paths cost nothing extra, so they
compete with pavement.</li>
<li>Gravel and Mountain Goat may also ride unrated trails and the easiest rated ones (Green). Other
ride types never plan onto a trail, and most {"route to a point you put on an unrated dirt trail" if V11 else "keep to an unrated dirt trail you are on or put a point on"}.</li>
<li>Tap a trail for its surface, an elevation profile and who can ride it. Tap a climb's marker for its
profile.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> Every other ride type:
<a href="/about/ride-types.html">Ride types</a>. How roads between trails are rated:
<a href="/about/stress.html">Stress ratings</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#mtb">Mountain Bike: for trails</a></li>
<li><a href="#goat">Mountain Goat: for climbs</a></li>
<li><a href="#gravel">Gravel: for mixed surfaces</a></li>
<li><a href="#ratings">Trail ratings: where they come from and who may ride them</a></li>
<li><a href="#tap">Tapping a trail</a></li>
<li><a href="#climbs">The Climbs layer</a></li>
<li><a href="#topo">Topo lines</a></li>
<li><a href="#layers">Layers each ride type turns on</a></li>
<li><a href="#settings">Starting settings and sliders</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="mtb">Mountain Bike: for trails</h2>
<p>Mountain Bike's job is to put you on mountain-bike trails. It is the only ride type that goes
looking for them, and it plans on its own map, where mountain-bike trails are open.</p>
<ul>
<li><strong>Hardest trail level:</strong> 1 to 4, default 2 (Blue). Routes skip trails above it. If a
route cannot avoid one, RouteMaker still shows it and warns you.</li>
<li><strong>Preferred trail level:</strong> 1 to 4, default 2, never above the hardest level. Trails
near it are favored.</li>
<li><strong>Trail seeking:</strong> a mile of trail counts as half a mile of road when routes are
compared. A mile at your preferred level counts as 0.4, and one level away as 0.45.</li>
<li><strong>Connecting roads:</strong> LTS 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km]. LTS 4 and Avoid only where no route without them exists. See
<a href="/about/stress.html">stress ratings in detail</a>.</li>
<li><strong>Loop:</strong> plans a loop from your start, unless you turn the loop off.</li>
<li><strong>Unrated trails</strong> count as level 2.</li>
<li><strong>Wet trails:</strong> a trail mapped as closed when wet{c('wet')} is never used. RouteMaker
cannot know today's ground, so the trail panel links to the trail's page: MORE's{c('more')} in the
DC-Baltimore area, the land manager's own page (such as CREW Land &amp; Water Trust) in Florida.</li>
<li>One-way trails are ridden one way only.</li>
</ul>
<p>In Mountain Bike, trails up to your hardest level are drawn as lines to ride. Harder ones keep
their level's look.</p>

<h2 id="goat">Mountain Goat: for climbs</h2>
<p>Mountain Goat's job is to find climbs. It starts the hills slider at the top, where it seeks climbs. It asks the router for
routes, adds routes through categorized climbs near your line, and picks the one that climbs most. A
route may be up to half again as long as the most direct one (1.5 times). Lower on the slider the
allowance shrinks: at 50 it is 1.25 times.</p>
<p>It does not add climb routes to a loop, which would only go up a climb and back down. Rough
surfaces cost very little. It may ride unrated trails and Green trails, as Gravel does.</p>

<h2 id="gravel">Gravel: for mixed surfaces</h2>
<p>Gravel's job is a ride that mixes pavement with gravel and dirt. It plans as a cyclocross bike. Unpaved roads and paths cost nothing extra, so a gravel road
competes with pavement on distance and traffic alone. It does not yet look for unpaved roads on
purpose. It may ride unrated trails and Green trails. The traffic slider starts at 40, so it accepts
busier roads than Default.</p>

<h2 id="ratings">Trail ratings and who may ride them</h2>
<h3>Where the ratings come from</h3>
<p>RouteMaker does not rate trails itself. It reads the ratings mappers give trails in
OpenStreetMap. Two tags rate how hard a trail is to ride:</p>
<ul>
<li><strong>mtb:scale</strong>, from S0 (easy) to S6 (hardest), describes the trail's technical
difficulty{c('mtbscale')}.</li>
<li><strong>mtb:scale:imba</strong>, from 0 to 4, follows the International Mountain Bicycling
Association's trail difficulty ratings, the green, blue and black symbols seen at
trailheads{c('imba')}.</li>
</ul>
<h3 id="two-scales">Why there are two scales, and why they are merged</h3>
<p>The two scales were made for different jobs:</p>
<ul>
<li><strong>mtb:scale</strong> comes from the Singletrail-Skala, a European scale for alpine
singletrack{c('mtbscale')}. It rates only how technical the riding surface is in dry weather: S0 is a
smooth gravel or dirt path, S1 has roots and loose stones, S2 bigger roots, steps and tight turns, and
S3 to S6 are blocky, steep or exposed ground that few riders can ride. It says nothing about a trail's
length, climbing or how easy it is to get lost.</li>
<li><strong>The IMBA rating</strong> is the American trailhead system, borrowed from ski slopes: a
green circle (easy), a blue square (more difficult), a black diamond (very difficult) and a double
black diamond (extremely difficult){c('imba')}. It rates the whole trail as a ride, taking in its
width, grade, surface and obstacles. It is what the signs at local trail systems show.</li>
</ul>
<p>Mappers around here use one tag, the other, or both, and they do not always agree. A route needs one
answer to "is this trail within the hardest level I chose?", and the map needs one color per trail. So
RouteMaker reads both onto one four-step scale, and when they disagree it takes the harder one, so a
trail is never shown easier than a mapper rated it.</p>
<p>The two scales overlap step for step at the easy end. The project compared them and set S0 equal
to IMBA 0, S1 to IMBA 1, and so on up to S4 and IMBA 4. mtb:scale has two harder steps, S5 and S6,
which IMBA does not, so S4 to S6 all become level 4.</p>
{fig_scales}
{crosswalk}
<ul>
<li><strong>One tag only:</strong> its level is used.</li>
<li><strong>Both tags, and they disagree:</strong> the harder one wins, so a trail is never shown
easier than a mapper rated it.</li>
<li><strong>A range or a plus sign:</strong> "1-2" counts as 2, "2+" as 2. A number past the top of a
scale counts as level 4.</li>
<li><strong>A rating of 0:</strong> the trail is an easy gravel or dirt trail, not a mountain-bike
level. If the other tag says 1 or more, that level is used.</li>
<li><strong>Neither tag:</strong> the trail is Not rated. It is drawn {"in brown with a ring sign" if common.V450 else "in earth-toned dashes" if V11 else "in gray dashes"}, and its panel
says "Not rated: no difficulty is mapped for this trail."</li>
<li>A paved trail is never treated as singletrack, even if it carries a rating.</li>
</ul>
<p>Other tags do not change the level. The hiking scale (sac_scale) and how easy a trail is to follow
(trail_visibility) help decide whether bikes may use a trail at all. A trail with a demanding hiking
grade counts as a mountain-bike trail. A trail with a hiking grade or a faint line and no sign that
bikes are allowed is closed. The panel shows both, where mapped{c('osmkeys')}.</p>
<h3>Who may ride each level</h3>
{fig_access}
<p>Some trails stay closed to every ride type:</p>
<ul>
<li>trails signed no bicycles, private trails, hiking-only trails and park paths closed to bikes;</li>
<li>dirt paths with no rating and no sign that bikes may use them. When it is unclear whether bikes
are allowed, RouteMaker treats the way as closed.</li>
</ul>
<p>Gravel and Mountain Goat also skip a Green trail mapped as closed when wet. "Keep to roads, not
trails" takes any ride type off trails. The mountain-bike trail layer draws only trails a bike may
use, and names them along the line from zoom 15. Major trails are named along the line in purple from
{MAJOR_NAMED}, and from zoom 15 every other path's name is purple too.</p>

<h3 id="dirt-default">A dirt trail on other ride types</h3>
<p>Default and the other ride types that skip dirt trails never plan onto one by themselves. {DIRT_RULE} Rated singletrack (Green and up) stays closed to
them. This is not on E-bike{", Road Bike" if common.V180 else ""} or Mass Ride, with electric assist or "Keep to roads, not trails" on, or yet on weekend rides.</p>

<h2 id="tap">Tapping a trail</h2>
<p>Turn on Layers, Trails and terrain, Mountain-bike trails. Trails show from zoom 12. While they
show, a small key under the zoom buttons lists each look: Unrated, 1 Green, 2 Blue, 3 Black and
4 Red. The key is not shown in Go; the Layers sheet has it there.</p>
{fig_tap}
<ul>
<li><strong>What it is like:</strong> the surface as mapped (dirt, rock, gravel), smoothness, width,
how easy the trail is to follow, its climbing rating and its hiking scale, where mapped{c('osmkeys')}.</li>
<li><strong>Difficulty:</strong> its level, or "Not rated: no difficulty is mapped for this trail."</li>
<li><strong>Elevation profile:</strong> heights every 98 ft [30 m] along this section (further
apart on a long one), from USGS elevation data{c('usgs')}. It gives the length, the height gained and lost, and the steepest grade.
Each end is marked with its compass direction (N ... S), and a screen reader hears it, such as "Runs north
to south."</li>
<li><strong>With a mouse,</strong> hovering a trail or a climb shows a small card, as a Metro station does:
the trail's name, its difficulty and what that is based on, or the climb's length, gain and grade, with
its elevation profile. A click opens the full panel.</li>
<li><strong>Route through this trail:</strong> adds a via point on the trail. It is offered only when
your ride type uses the trail. Otherwise the panel says which ride types do.</li>
<li><strong>No traffic stress:</strong> a trail has no traffic, so its panel has no stress level and
no way to suggest one.</li>
<li>Where MORE has a page for the trail system, the panel links to it{c('more')}. In Florida, the
panel links to the trail's land manager instead, such as CREW Land &amp; Water Trust or Florida State Parks.</li>
</ul>

<h2 id="climbs">The Climbs layer</h2>
<p>The Climbs layer marks every categorized climb on the roads, paths and trails a bike may use, with a
symbol at its top. The number in the symbol is the climb's category, from 5 (smallest) to 1, then HC
(the biggest). The shape is how steep it is on average: a circle is gentle (under 4%), a square
moderate (4% to 7.9%) and a diamond steep (8% or more). The color is what most of the climb is ridden
on: a road, a paved path with no traffic, gravel or dirt, or a mountain-bike trail. Mountain Goat turns
the layer on, and its climb search uses the same climbs.</p>
{fig_climbs}
<h3 id="climb-symbols">The symbols in detail</h3>
<ul>
<li><strong>Number:</strong> the category. 5 is a short rise you notice; 3 is a real mountain climb
for this region.</li>
<li><strong>Circle, square or diamond:</strong> the average grade over the whole climb. A long gentle
climb and a short steep one can share a category, so the shape tells them apart.</li>
<li><strong>Color by surface:</strong> what more than half the climb is ridden on. A mountain-bike
trail is checked first, then gravel or dirt, then a paved path with no traffic. Anything else is a
road. The color says what bike suits it; it never changes the category.</li>
<li><strong>The dashed line</strong> from zoom 12 is the climb itself, from its start to the top, in
the same color. Summit symbols show from zoom 9.</li>
</ul>
<h3 id="climb-names">How a climb is named</h3>
<p>From the next map update, each climb is named from OpenStreetMap{c('osmnames')} when the map is built: by its
roads and, where it has one, the named hill or gap it climbs.</p>
<ul>
<li><strong>Roads:</strong> any named road (or route number, such as MD 77) that carries at least a
quarter of the climb, in the order you ride them, at most two: "Snider Lane", "Hollow Road and Ridge
Road".</li>
<li><strong>The hill:</strong> a named gap, peak, hill or ridge the climb runs up, when its top is near
the climb and the climb gets at least half way up to it. A gap wins over a peak, and a peak over a
ridge.</li>
<li><strong>Put together:</strong> "Foxville Road up Catoctin Mountain", or "Gapland Road to Crampton
Gap" for a gap. The hill is left off when the road's name already says it.</li>
<li><strong>Without a road name:</strong> "Sugarloaf Mountain climb", else "Climb near Thurmont" for
the nearest town within 3 mi [5 km], else just its category, such as "Category 4 climb".</li>
</ul>
<h3 id="climb-counts">How many there are, with examples</h3>
<p>The climbs data built on October 12, 2026 has 3,750 climbs. Most are small: nine in ten are
Category 5. The region's hills top out at Category 2; nothing reaches Category 1 or HC.</p>
{climb_counts}
<p>The two Category 2 climbs are both on Catoctin Mountain west of Frederick: one 7.5 mi
[12.1 km] long from Thurmont, gaining 1,207 ft [368 m] at 3.0%, and one 3.5 mi [5.7 km] long from the
west edge of Frederick, gaining 1,073 ft [327 m] at 5.7%. All 54 Category 3 climbs are in the
mountains west of Frederick and along the Blue Ridge. In and around DC there are about 150 climbs,
nearly all Category 5, many of them short climbs out of Rock Creek Park.</p>
<h3>How a climb is found</h3>
<ul>
<li><strong>Heights:</strong> every way is sampled every 98 ft [30 m] on USGS 1 arc-second elevation
data{c('usgs')}. Each way is read in both directions, and a climb against a one-way street is
dropped.</li>
<li><strong>Breaks, not tops:</strong> a short dip or a flat stretch does not end a climb. A dip ends
it only past a fifth of the height gained so far (at least 33 ft [10 m], at most 165 ft [50 m]). A
flat or downhill stretch ends it only past a quarter of the length so far (at least 0.25 mi [400 m],
at most 1 mi [1.6 km]).</li>
<li><strong>Gentle ends trimmed:</strong> a near-flat approach is cut off, so a short wall after a long
flat is listed as the wall.</li>
<li><strong>Minimums:</strong> at least 0.31 mi [500 m] long and at least 1% on average. Rail trails
can count. Garmin's minimum grade is 3%.</li>
</ul>
<h3>How a climb is rated</h3>
<p>Climb categories come from bike racing. The Tour de France ranks the climbs on each stage,
from Category 4, the smallest, to Category 1, and above those "hors catégorie" (HC), French for beyond
category{c('tdf')}. Race organizers choose each climb's category by judgment. Strava and Garmin turned
the idea into a formula, so that any climb anywhere can be categorized the same way, and RouteMaker
uses their formula.</p>
<p>A climb's score is its length in meters times its average grade in percent. This is the scale
Strava and Garmin use; RouteMaker adds a Category 5{c('climbcat')}. Length times grade comes to 100
times the height gained in meters, so the category depends on the net gain. A climb scoring under
4,000 is not a climb. For example, a climb of 1 mi [1.6 km] at 5% scores about 8,050: Category 4.</p>
{fig_cats}
{cats}
<h3>Which climbs show</h3>
<ul>
<li><strong>Show climbs from:</strong> Category 4 by default, which shows Category 4, 3, 2, 1 and HC
and hides Category 5. Category 5 climbs are many and small. Choose 5 to show every climb.</li>
<li><strong>Hide climbs on busy roads:</strong> on by default. It hides a climb when more than half of
it is on roads rated LTS 3 or higher. Paths and trails never count as busy.</li>
<li>A climb on a mountain-bike trail shows only while the map draws trails: with the trail layer
on, or on Mountain Bike.</li>
<li>Tap a climb's marker or its line for a card with its profile and "Ride this climb".</li>
</ul>

<h2 id="topo">Topo lines</h2>
<p>Topo lines are contour lines over the map, from USGS 1/3 arc-second elevation{c('usgs')}. They
show from zoom 10. The spacing follows the zoom:</p>
<ul>
<li>every 100 ft [30 m] up to zoom 12;</li>
<li>every 40 ft [12 m] at zoom 13;</li>
<li>every 20 ft [6 m] from zoom 14.</li>
</ul>
<p>Every fifth line is a heavier index line, labeled in feet with meters in brackets. The brown look follows
OpenTopoMap{c('opentopo')}.</p>

<h2 id="layers">Layers each ride type turns on</h2>
{fig_layers}
<p>All three layers are under Layers, Trails and terrain, for every ride type. Each has its key
under its switch.</p>

<h2 id="settings">Starting settings and sliders</h2>
<p>Each of the three starts the traffic and hills sliders where its job needs them. You can move both;
the roles above stay the same.</p>
{fig_weigh}
{compare}
<p>Paces are only for estimating times.</p>

<div class="short">
<p><strong>Note on map data</strong></p>
<p>Some of this comes with the next map update. Until then, Green trails stay closed to Gravel and
Mountain Goat, the trail panel shows only paved or unpaved, every climb draws in the road color, and
climbs have no names.</p>
</div>
"""

html = page(
    "trails", "Mountain Bike, Mountain Goat and Gravel",
    "How RouteMaker's off-road ride types use mountain-bike trails, climbs and topo lines, and how trails are rated.",
    body, R.items(),
)
