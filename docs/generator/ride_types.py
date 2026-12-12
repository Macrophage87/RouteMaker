import common
from common import LTS, NARROW_W, Refs, arrow, box, figure, page, path_arrow, table, text
_TOC_WALK = (
    '<li><a href="#walk">Walk and Walk + transit</a></li>\n<li><a href="#run">Run</a></li>\n'
)
from content import nflow, ntext
import glance

R = Refs([
    ("valhalla", 'Valhalla bicycle costing options (<code>use_roads</code>, <code>use_hills</code>, <code>bicycle_type</code>, <code>avoid_bad_surfaces</code>). <a href="https://valhalla.github.io/valhalla/api/turn-by-turn/api-reference/#bicycle-costing-options">valhalla.github.io</a>'),
    ("presets", 'RouteMaker\'s ride type settings, in the code: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/src/core/presets.py">src/core/presets.py</a>; the cost figures and how they are derived: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/stress/stress-number.md">docs/stress/stress-number.md</a>'),
    ("cabi", 'Capital Bikeshare live station data, GBFS feed, under the Capital Bikeshare Data License Agreement. <a href="https://gbfs.capitalbikeshare.com/gbfs/gbfs.json">gbfs.capitalbikeshare.com</a>; <a href="https://capitalbikeshare.com/data-license-agreement">licence</a>'),
    ("wmata", 'WMATA developer API and static GTFS (rail and bus), under WMATA\'s Transit Data Terms of Use; bike rules from <a href="https://www.wmata.com/ride/guides/bikes/bikes-on-rail.html">Bikes on Metrorail</a> and <a href="https://www.wmata.com/ride/guides/bikes/bikes-on-bus.html">Bikes on Metrobus</a>. <a href="https://developer.wmata.com/">developer.wmata.com</a>'),
    ("mta", 'Maryland Transit Administration GTFS (MARC, Light RailLink, Metro SubwayLink) and bike rules. <a href="https://www.mta.maryland.gov/developer-resources">mta.maryland.gov/developer-resources</a>; <a href="https://www.mta.maryland.gov/MARCbikes">MARC bikes</a>'),
    ("vre", 'Virginia Railway Express GTFS and onboard policies. <a href="https://gtfs.vre.org/containercdngtfsupload/google_transit.zip">gtfs.vre.org</a>; <a href="https://www.vre.org/about/onboard-policies/">vre.org onboard policies</a>'),
    ("more", 'Mid-Atlantic Off-Road Enthusiasts (MORE), trail conditions. <a href="https://more-mtb.org/collections/trails">more-mtb.org</a>'),
    ("flow", 'Mass Ride capacity model: RouteMaker\'s own, from OpenStreetMap and DC Roadway Block widths, checked against the bicycle-flow literature listed in <a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/SOURCES.md">docs/SOURCES.md</a> (e.g. NCHRP Report 766, <a href="https://doi.org/10.17226/22350">doi.org/10.17226/22350</a>)'),
    ("climbs", 'Climb categories by length times grade, the scale used by Garmin and Strava; elevation from the USGS 3D Elevation Program. <a href="https://www.usgs.gov/3d-elevation-program">usgs.gov/3d-elevation-program</a>'),
])
c = R.c

# ---- Figure: where each ride type starts the slider --------------------------------------
F = "starts"
starts = [
    ("Mass Ride (locked)", 0), ("Fast", 10), ("Group Ride", 40), *([] if common.V300 else [("Gravel", 40)]), ("Mountain Goat", 40),
    *([("Road Bike", 40)] if common.V180 else []),
    ("Default", 70), *([("Gravel", 70)] if common.V300 else []), ("E-bike", 70), ("Own Bike + transit", 70), ("Cargo Bike, cargo", 70),
    ("Cargo Bike, passengers", 80), *([("Tandem", 80)] if common.V230 else []), ("Bikeshare", 80), ("Bikeshare + transit", 80), ("Rebalance Ride", 80),
    ("Mountain Bike", 80), ("Novice and Nervous", 100), ("Trailmaxxing", 100),
]
X0, X1 = 220, 780
st = []
for v in range(0, 101, 10):
    x = X0 + (X1 - X0) * v / 100
    st.append(f'<line class="grid" x1="{x}" y1="10" x2="{x}" y2="{14 + len(starts) * 22}"/>')
    st.append(text(x, 30 + len(starts) * 22, str(v), "ts", "middle"))
st.append(f'<rect x="{X0 + (X1 - X0) * 0.8}" y="10" width="{(X1 - X0) * 0.2}" height="{4 + len(starts) * 22}" fill="#57a06c" opacity="0.15"/>')
for i, (name, v) in enumerate(starts):
    y = 24 + i * 22
    st.append(text(X0 - 10, y + 4, name, "t", "end"))
    x = X0 + (X1 - X0) * v / 100
    st.append(f'<circle cx="{x}" cy="{y}" r="6" class="fillacc"/>')
st.append(text((X0 + X1) / 2, 50 + len(starts) * 22, "Traffic slider: 0 = direct, 100 = calmest. Shaded: RouteMaker's calm search runs.", "ts", "middle"))
# The phone layout: one row per ride type, its name beside its dot, on whichever side has room.
N0, N1, RH = 14, 300, 28
sn = []
bottom = 14 + len(starts) * RH
sn.append(f'<rect x="{N0 + (N1 - N0) * 0.8}" y="10" width="{(N1 - N0) * 0.2}" height="{bottom - 10}" fill="#57a06c" opacity="0.15"/>')
for v in range(0, 101, 20):
    x = N0 + (N1 - N0) * v / 100
    sn.append(f'<line class="grid" x1="{x}" y1="10" x2="{x}" y2="{bottom}"/>')
    sn.append(text(x, bottom + 20, str(v), "ts", "middle"))
for i, (name, v) in enumerate(starts):
    y = 26 + i * RH
    x = N0 + (N1 - N0) * v / 100
    sn.append(f'<circle cx="{x}" cy="{y}" r="6" class="fillacc"/>')
    sn.append(text(x + 12, y + 5, name, "t") if v <= 50 else text(x - 12, y + 5, name, "t", "end"))
sb, ny = ntext(10, bottom + 46, "Traffic slider: 0 = direct, 100 = calmest. Shaded: RouteMaker's calm search runs.", "ts")
sn.append(sb)
fig_starts = figure(
    F, "Where each ride type starts the traffic slider",
    "A dot chart of starting slider positions. Mass Ride 0, locked. Fast 10. Group Ride, Gravel" + (
    ", Mountain Goat and Road Bike 40." if common.V180 else " and Mountain Goat 40.") + " Default, E-bike, Own Bike plus transit and Cargo Bike carrying cargo 70. Cargo Bike "
    "with passengers, Bikeshare, Bikeshare plus transit, Rebalance Ride and Mountain Bike 80. Novice and "
    "Nervous and Trailmaxxing 100. From 80 up, RouteMaker's own calm search runs.",
    800, 60 + len(starts) * 22, "\n".join(st),
    "You can move the slider on every ride type except Mass Ride" + (", Walk, Walk + transit and Run." if common.V180 else ".") + c("presets"),
    narrow=(ny, "\n".join(sn)),
)

# ---- Figure: exposure weights -------------------------------------------------------------
F = "weights"
groups = [
    # v0.27.1 (#1290): LTS 2 at a tiebreak share (0.03 of LTS 3) on every ride that does not weigh it for itself.
    ("Standard: most ride types", {2: 0.03 if common.V271 else 0, 3: 1, 4: 2, 5: 3}),
    ("Stress-averse: Bikeshare, Rebalance, Mountain Bike", {2: 0.03 if common.V271 else 0, 3: 1, 4: 8, 5: 16}),
    ("Not in control: Trailmaxxing, Cargo with passengers" + (", Tandem" if common.V230 else ""), {2: 0.25, 3: 1, 4: 8, 5: 16}),
]
X0, X1, MAXV = 360, 780, 16
wg = []
for v in (0, 4, 8, 12, 16):
    x = X0 + (X1 - X0) * v / MAXV
    wg.append(f'<line class="grid" x1="{x}" y1="8" x2="{x}" y2="{14 + len(groups) * 92}"/>')
    wg.append(text(x, 30 + len(groups) * 92, str(v), "ts", "middle"))
for i, (name, ws) in enumerate(groups):
    y = 14 + i * 92
    wg.append(text(10, y + 12, name, "tb"))
    for j, lvl in enumerate((2, 3, 4, 5)):
        yy = y + 20 + j * 16
        wv = ws[lvl]
        w = (X1 - X0) * wv / MAXV
        wg.append(text(X0 - 8, yy + 11, "Avoid" if lvl == 5 else f"LTS {lvl}", "ts", "end"))
        if wv:
            wg.append(f'<rect x="{X0}" y="{yy}" width="{max(w, 2):.1f}" height="13" fill="{LTS[lvl][0]}" stroke="#1c1917" stroke-width="0.8"/>')
        wg.append(text(X0 + max(w, 0) + 6, yy + 11, f"{wv:g}", "ts"))
wg.append(text((X0 + X1) / 2, 50 + len(groups) * 92, "How much each metre counts against a route, LTS 3 = 1", "ts", "middle"))
# The phone layout: each set's name over its own four bars.
N0, N1 = 74, 270
wn = []
ny = 8
for name, ws in groups:
    sb, ny = ntext(10, ny + 18, name, "tb")
    wn.append(sb)
    for j, lvl in enumerate((2, 3, 4, 5)):
        yy = ny - 8 + j * 22
        wv = ws[lvl]
        w = (N1 - N0) * wv / MAXV
        wn.append(text(N0 - 8, yy + 13, "Avoid" if lvl == 5 else f"LTS {lvl}", "ts", "end"))
        if wv:
            wn.append(f'<rect x="{N0}" y="{yy}" width="{max(w, 2):.1f}" height="16" fill="{LTS[lvl][0]}" stroke="#1c1917" stroke-width="0.8"/>')
        wn.append(text(N0 + max(w, 0) + 6, yy + 13, f"{wv:g}", "ts"))
    ny += 4 * 22 + 6
for v in (0, 8, 16):
    x = N0 + (N1 - N0) * v / MAXV
    wn.append(f'<line class="grid" x1="{x}" y1="{ny - 4}" x2="{x}" y2="{ny + 2}"/>')
    wn.append(text(x, ny + 18, str(v), "ts", "middle"))
wn.append(f'<line class="axis" x1="{N0}" y1="{ny - 4}" x2="{N1}" y2="{ny - 4}"/>')
sb, ny = ntext(10, ny + 44, "How much each metre counts against a route, LTS 3 = 1", "ts")
wn.append(sb)
fig_weights = figure(
    F, "How heavily each ride type counts busy roads",
    "Three sets of weights used when RouteMaker compares routes. Standard, for most ride types: LTS 2 0, "
    "LTS 3 1, LTS 4 2, Avoid 3. Stress-averse, for Bikeshare, Rebalance Ride, Bikeshare plus transit and "
    "Mountain Bike: LTS 3 1, LTS 4 8, Avoid 16. Not in control, for Trailmaxxing and Cargo Bike with "
    "passengers: the same plus LTS 2 at 0.25.",
    800, 60 + len(groups) * 92, "\n".join(wg),
    "Stress-averse and not-in-control ride types also never accept more LTS 4 or Avoid than the router's own "
    "first route. Novice and Nervous uses the not-in-control weights and reads every road and junction one "
    "level busier than it is." + c("presets"),
    narrow=(ny, "\n".join(wn)),
)

# ---- Figure: transit trip ---------------------------------------------------------------
F = "transit"
V102 = common.RELEASE >= (0, 10, 2)
# v0.12.1 (#453, #455): Baltimore Penn Station's point is its front doors.
OR_ENTRANCE = ", or where none is known its entrance," if common.V121 else ""
METRO_RULE = "Every Metro station takes a bike." if V102 else "Metro only through stations with elevators."
tr = []
tr.append(box(10, 40, 130, 56, ["Start", "your door"]))
tr.append(box(190, 40, 150, 56, ["Ride or walk", "up to 5 mi to a station"]))
tr.append(box(390, 40, 160, 56, ["Train or bus", "live where predicted"], "bxa"))
tr.append(box(600, 40, 150, 56, ["Ride or walk", "to the end"]))
tr.append(box(800, 40, 110, 56, ["Finish"]))
tr.append(arrow(F, 140, 68, 188, 68))
tr.append(arrow(F, 340, 68, 388, 68))
tr.append(arrow(F, 550, 68, 598, 68))
tr.append(arrow(F, 750, 68, 798, 68))
tr.append(text(470, 130, "At most two transit legs. " + METRO_RULE, "ts", "middle"))
tr.append(text(470, 147, "Bikeshare + transit docks the bike before boarding.", "ts", "middle"))
tn, ny = nflow(F + "-n", [("Start", ["your door"], "bx"), ("Ride or walk", ["up to 5 mi to a station"], "bx"),
                          ("Train or bus", ["live where predicted"], "bxa"), ("Ride or walk", ["to the end"], "bx"),
                          ("Finish", [], "bx")], gap=24)
sb, ny = ntext(10, ny + 28, "At most two transit legs. " + METRO_RULE, "ts")
tn += sb
sb, ny = ntext(10, ny + 6, "Bikeshare + transit docks the bike before boarding.", "ts")
tn += sb
fig_transit = figure(
    F, "A transit trip",
    "A trip in five steps: start at your door, ride or walk up to 5 miles [8 km] to a station, take a train or bus "
    "at the next predicted departure where WMATA predicts one, else at scheduled times, ride or walk to the end, finish. At most two transit legs. " + METRO_RULE + " On Bikeshare plus transit the bike is docked before boarding.",
    920, 160, "\n".join(tr),
    "Transit ride types compare riding the whole way with the quickest transit trips" + c("wmata", "mta", "vre") + ".",
    narrow=(ny, tn),
)

# ---- Figure: bikeshare trip -------------------------------------------------------------
F = "bikeshare"
bs = []
bs.append(box(10, 30, 120, 50, ["Start"]))
bs.append(box(180, 30, 170, 50, ["Walk", "to a dock with a bike"]))
bs.append(box(400, 30, 170, 50, ["Ride", "dock to dock, calm streets"], "bxa"))
bs.append(box(620, 30, 170, 50, ["Walk", "from a dock with space"]))
bs.append(box(840, 30, 80, 50, ["Finish"]))
for a, b in ((130, 178), (350, 398), (570, 618), (790, 838)):
    bs.append(arrow(F, a, 55, b, 55))
bs.append(text(465, 112, "Docks ranked by walking time plus extra riding, from live availability.", "ts", "middle"))
bn, ny = nflow(F + "-n", [("Start", [], "bx"), ("Walk", ["to a dock with a bike"], "bx"),
                          ("Ride", ["dock to dock, calm streets"], "bxa"), ("Walk", ["from a dock with space"], "bx"),
                          ("Finish", [], "bx")], gap=24)
sb, ny = ntext(10, ny + 28, "Docks ranked by walking time plus extra riding, from live availability.", "ts")
bn += sb
fig_bikeshare = figure(
    F, "A bikeshare trip",
    "Start, walk to a dock with a bike, ride dock to dock on calm streets, walk from a dock with space, "
    "finish. Docks are ranked by walking time plus extra riding, from live availability.",
    930, 125, "\n".join(bs),
    "Capital Bikeshare's live station feed" + c("cabi") + ". The e-bike option can end outside a dock where "
    "that is allowed.",
    narrow=(ny, bn),
)

# The Hills column: the slider's starting grade from v0.12.0 ("Hill cost past LT1").
HG = (lambda old, new: new if common.V12 else old)
PACES_HEAD = ("""The Hills column is the grade the Hills slider starts at: the steepest you climb
comfortably (<a href="/about/routing.html#hills">Hills</a>). "Surfaces" describes""" if common.V12 else
    '"Hills" and "Surfaces" describe')
EBIKE_HILLS = ("starts the Hills slider at 12%, so a more direct route over a hill wins where it is quicker"
               if common.V12 else "starts fine with hills (the more direct route wins)")
HILLS_OPTION = ("""the steepest grade you can climb for several minutes in your lowest gears without
labored breathing, 1% to 15%. Every climb counts as the time it takes, and grades past yours count for more.
Mountain Goat alone keeps its right half to seek climbs. A route never gets busier just because you set a
lower grade.""" if common.V12 else """left of centre avoids hills more; right of centre is fine with
hills. Mountain Goat alone uses the right half to seek climbs. A route never gets busier just because
you asked it to avoid hills.""")
# v0.12.4: the paces are flat-road speeds (Valhalla's cycling_speed, "on smooth, flat roads"), each
# given to one decimal of a mile an hour as 12.4 and 8.7 already were.
PACE_COL = "Flat-road pace (for times)" if common.V124 else "Pace (for times)"
P = (lambda new, old: new) if common.V124 else (lambda new, old: old)
PACES_LEAD = ("""Paces are speeds on smooth, flat roads, only for estimating times. A whole ride averages
slower: climbs, rough surfaces and waits at junctions all add time (<a href="/about/routing.html#route-time">How
a route's time is worked out</a>).""" if common.V124 else "Paces are only for estimating times.")
compare = table(
    "Ride types compared",
    ["Ride type", "Traffic slider starts", HG("Hills", "Hills slider starts"), "Surfaces", PACE_COL, "Map used"],
    [
        ["Default", "70", HG("Neutral", "8%"), "Prefers pavement a little", P("11.2 mph [18 km/h], Valhalla's hybrid bike", "Valhalla's hybrid bike, 11 mph [18 km/h]"), "Standard"],
        ["Novice and Nervous", "100, every road read one level busier", HG("Avoids hills", "4%"), "Prefers pavement a little", P("11.2 mph [18 km/h]", "11 mph [18 km/h]"), "Standard"],
        ["E-bike", "70", HG("Fine with hills", "12%"), "Prefers pavement a little", "15 mph [24 km/h]", "E-bike (leaves out ways closed to e-bikes)"],
        ["Cargo Bike", "70 carrying cargo, 80 with passengers", HG("Avoids hills", "4%"), "Avoids rough surfaces", P("8.7 mph [14 km/h]; assist 11.2 mph [18 km/h]", "8.7 mph [14 km/h]; assist 11 mph [18 km/h]"), "Standard (e-bike with assist)"],
        ["Fast", "10", HG("Neutral", "11%"), "Strongly prefers pavement", P("11.2 mph [18 km/h]", "11 mph [18 km/h]"), "Standard"],
        *([["Road Bike", "40", HG("Neutral", "8%"), "Keeps off gravel, dirt and winding trails", "15.5 mph [25 km/h], Valhalla's road bike", "Paved (gravel and winding trails cost more)"]] if common.V180 else []),
        *([["Tandem", "80", HG("Avoids hills somewhat", "5%"), "Avoids rough surfaces", "13 mph [21 km/h]", "Standard"]] if common.V230 else []),
        ["Group Ride", "40", HG("Avoids hills somewhat", "5%"), "Prefers pavement a little", "12.4 mph [20 km/h]", "Standard"],
        ["Mass Ride", "0, locked", HG("Avoids hills strongly", "1%"), "Prefers pavement a little", "6 mph [9.7 km/h]", "Roads only, no trails"],
        ["Trailmaxxing", "100", HG("Neutral", "8%"), "Gravel is fine", "12.4 mph [20 km/h]", "Standard"],
        # The text as first released. Gravel has started at 70 since 2026-11-20 (presets "gravel",
        # DEFAULT_STRESS): v153fix's later layer gives the page 70, as tests/test_about_pages_build.py
        # holds against the code (the R5 panel read 40 here).
        ["Gravel", "40", HG("Neutral", "8%"), "Unpaved costs nothing extra", "12.4 mph [20 km/h]", "Off-road"],
        ["Mountain Goat", "40", "Seeks climbs", "Gravel is fine", "12.4 mph [20 km/h]", "Off-road"],
        ["Mountain Bike", "80", HG("Fine with hills", "12%"), "Unpaved costs nothing extra", P("9.9 mph [16 km/h]; 6.2 mph [10 km/h] on singletrack", "10 mph [16 km/h]; 6.2 mph [10 km/h] on singletrack"), "Mountain-bike trails"],
        ["Bikeshare", "80", HG("Avoids hills (classic bike)", "4% classic bike, 7% e-bike"), "Avoids rough surfaces", P("8.1 mph [13 km/h] classic; 12.4 mph [20 km/h] e-bike", "8 mph [13 km/h] classic; 12.4 mph [20 km/h] e-bike"), "Standard"],
        ["Rebalance Ride", "80", HG("Avoids hills", "4%"), "Avoids rough surfaces", "As Bikeshare", "Standard"],
        ["Own Bike + transit", "70", HG("Neutral", "8%"), "Prefers pavement a little", P("11.2 mph [18 km/h]", "11 mph [18 km/h]"), "Standard"],
        ["Bikeshare + transit", "80", HG("Avoids hills", "4%"), "Avoids rough surfaces", P("8.1 mph [13 km/h]", "8 mph [13 km/h]"), "Standard"],
        *([["Walk", "Not used", "Not used", "Sidewalks, paths and crosswalks", "3 mph [4.8 km/h], walking", "Standard (on foot)"],
           ["Walk + transit", "Not used", "Not used", "Sidewalks, paths and crosswalks", "3 mph [4.8 km/h], walking", "Standard (on foot)"],
           ["Run", "Not used", "Middle (does not mind hills)", "Packed gravel and dirt are fine", "6 mph [9.7 km/h], running; you set 4 to 10 mph [6.4 to 16 km/h]", "Standard (on foot)"]] if common.V180 else []),
    ],
)

# v0.18.0 (#884): Road Bike replaces the Avoid gravel box (core.presets ROAD_BIKE, Variant.PAVED, routemaker.winding).
ROAD_BIKE = ("""<h3>Road Bike</h3>
<p>For a road bike: keeps off gravel, dirt and winding trails where there is a paved way round, makes fewer
turns, and times the ride at a road bike's pace, 15.5 mph [25 km/h]. It plans on its own map, where gravel,
fine gravel and compacted surfaces cost a road bike about seventeen times a paved path, and a trail that
bends through a total of 40 degrees or more per 330 ft [100 m], such as Sligo Creek Trail's bending stretches, costs as much
as an LTS 3 street. Each change of street costs 30 seconds, as on Fast
and Group Ride, and it avoids gates and bollards as Group Ride does. When it chooses between routes, a wait at a junction,
such as a signal or stop sign, counts three times over, so a route with fewer lights can win; the time shown is still the
real wait. The
traffic slider starts at 40, Balanced, and the hills slider in the middle. Its search for calm trails
leaves winding trails out too. With "Keep to roads, not trails" on it plans on the roads-only map, where gravel
counts as compacted gravel, as on other ride types. It replaces the Avoid gravel box:
an older link with that box ticked on Default, Fast, Trailmaxxing, Novice and Nervous, Gravel or Mountain Goat
opens as Road Bike.</p>
""" if common.V180 else "")
# v0.18.0: the groups as the picker shows them (lib/rideTypeGroups.ts): Rebalance Ride is in Transportation.
GROUP_LIST = ("""<li><strong>Transportation:</strong> Default, Novice and Nervous, E-bike, Cargo Bike, Bikeshare, Rebalance
Ride, Own Bike + transit, Bikeshare + transit, Walk, Walk + transit.</li>
<li><strong>Adventure:</strong> Fast, Road Bike, Trailmaxxing, Gravel, Mountain Goat, Mountain Bike, Run.</li>""" if common.V180 else
"""<li><strong>Transportation:</strong> Default, Novice and Nervous, E-bike, Cargo Bike, Bikeshare, Own
Bike + transit, Bikeshare + transit.</li>
<li><strong>Adventure:</strong> Fast, Trailmaxxing, Gravel, Mountain Goat, Mountain Bike, Rebalance
Ride.</li>""")
# v0.18.0 (#893): a transit trip is checked again while it is ridden (lib/tripCheck.ts).
TRIP_CHECK = ("""<li>While you ride a transit trip, until you board its first train or bus, RouteMaker plans it again from
where you are every 2 minutes, stopping about a minute before the departure at your stop. If another trip is now at
least 3 minutes quicker, or yours can no longer be caught, the ride changes to it and says so; a delay of 3 minutes or
more is said with the new arrival time. Bikeshare + transit is checked only on the walk to its first dock.</li>
""" if common.V180 else "")
# v0.18.0 (#886-#889): Walk and Walk + transit, Avoid stairs, walk pricing (presets.ts, walk_pricing.py, avoidStairs.ts).
WALK_SECTION = ("""<h2 id="walk">Walk and Walk + transit</h2>
<p><strong>Walk</strong> goes on foot the whole way, on sidewalks, paths and crosswalks, at 3 mph [4.8 km/h].
<strong>Walk + transit</strong> walks at each end with Metro, MARC, VRE, Light RailLink, Metro SubwayLink or a bus
between, and walks the whole way where that is quickest or the trip is short. Both take a start and an end, and their
walks are said turn by turn (<a href="/about/using.html#ride">Ride</a>). The traffic and hills sliders are for riding,
so they are not shown.</p>
<ul>
<li>Walks prefer a signal where they cross a busy road: an unsignalled crossing of a main road counts as 2 extra
minutes, 4 on a highway, and a minute more with no crosswalk. An unsignalled slip lane counts a minute more. Walking
along a main road with no sidewalk mapped counts more the busier the road is. A quiet street is crossed anywhere. Each
crosswalk and busy crossing is said, such as "Cross Pratt Street at the signal."</li>
<li><strong>Avoid stairs on walks</strong>, in Settings and in the settings of these two ride types and Run, keeps walks off
flights of steps where a step-free way, such as a ramp or an elevator, is near. It works on Walk, Walk + transit, Run and
the walks of Bikeshare and transit trips; a walk beside your own bike always avoids steps. Off unless you turn it on;
kept on this device.</li>
</ul>
<h2 id="run">Run</h2>
<p><strong>Run</strong> goes on foot on Walk's map, with Walk's crossing rules, at your running pace: 6 mph [9.7
km/h], a 10:00 mile, unless you pick another from 4 to 10 mph [6.4 to 16 km/h] in its settings. The pace is for
the flat; climbs still slow it. It is kept on this device and never put in a link. Run has no traffic slider; its
hills slider runs from the middle, not minding hills, to the left, keeping off climbs where a flatter way is near.
Avoid stairs on walks works on Run too. It takes stops and Make it a loop, and is followed turn by turn on foot, as
a walk is; its button reads Start run.</p>
<ul>
<li>Among the ways the router finds, a second on a trail, park path or track (packed gravel and dirt are fine) counts
as 0.7 of a second on a busier street, and a second on a quiet street as 0.85. Time in an unbroken stretch of trail or
quiet street at least 0.5 mi [800 m] long counts 10% less again; a stretch ends where it crosses or runs along a
busier road, or crosses at a traffic light. Each traffic light counts 15 seconds of waiting three times, as Road Bike's waits do, so a run through
fewer lights wins.</li>
<li>After dark, from civil dusk to civil dawn or with the Night ride time, an unlit way counts about twice its time,
and a way not mapped as lit counts as unlit, so the run leans to lit ways without refusing the rest.</li>
<li>A loop runs the way back off the way out where another way exists, as a ride's loop does.</li>
<li><strong>Target distance:</strong> with only the start placed and Make it a loop on, the run tries a loop in each
of six directions from your start, sized to the target. It keeps one within about 12% of the target where it can (sizing the best again once where
none is), preferring one that runs no way twice, then the one with the most trail and fewest lights for its length. The
target can be up to 31 mi [50 km]. With stops placed, it works as Trailmaxxing's: each part of the run gets its share,
and the way with the most trail and fewest traffic lights at or under it is taken.</li>
</ul>
""" if common.V180 else "")
AVOID_GRAVEL = "" if common.V180 else "<li><strong>Avoid gravel</strong> strongly prefers pavement on any ride type.</li>\n"
ELEVATOR = ("""A street elevator out at a station with no working spare, or a platform elevator out,
moves the trip down the list as if it took 15 minutes longer, without changing its time, and the trip
shows an elevator-out icon. Elevators in a station's parking garage or lot are ignored.""" if V102 else
            """Each broken elevator on
a trip moves it down the list, as if it took 2 minutes longer.""")
METRO_DAYS = ("""<li>Trips are ranked by when you get there, with time on busy roads and waiting at junctions
counting against a trip, and ranked again once the chosen trip is routed. Each trip says how far you
would ride on busy roads, which is why the list is not always in strict time order.</li>
<li>Every Metro station takes a bike; steps say "by the elevator" only where an elevator is known.
Metro is not used on days when bikes are not allowed on trains, such as July 4.</li>""" if V102 else
              """<li>Metro is used only through stations with elevators, and not on days when bikes are not allowed on
trains, such as July 4.</li>""")

NOVICE_WALKS = """ Where a route still rides a road rated LTS 4 or worse for up to about 0.5 mi [800 m]
and a sidewalk or path runs beside it, the directions say to walk your bike on the sidewalk there, the
ride says so ahead, the walk is drawn on the map, and the route's time counts it at walking pace. A
road with no sidewalk is still ridden. Novice and Nervous's Own Bike + transit and Bikeshare + transit offers also try
riding to a station or stop near where the busiest stretch begins, taking the train or bus past it and
riding on; that trip's row says "skips the busy stretch".""" if common.V11 else ""

# v0.12.5 (#539): steep grades marked and avoided on Novice and Nervous and Mass Ride.
NOVICE_STEEP = (""" Grades past 5%, uphill or downhill, are marked on the map and avoided where they can be,
as on Mass Ride (<a href="/about/routing.html#steep">Steep grades</a>).""" if common.STEEP else "")
body = f"""
<p class="lead">A ride type tells RouteMaker what kind of trip you are making. Each one sets how much
extra distance a calmer road is worth, how it treats hills and unpaved surfaces, and how fast you are
likely to ride. All of them use the same <a href="/about/stress.html#levels">stress
ratings</a>.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{glance.ride_types()}
<ul>
{GROUP_LIST}
<li><strong>Group:</strong> Group Ride and Mass Ride.</li>
<li>Go shows the four most common first: Default, Novice and Nervous, Bikeshare, and Own Bike +
transit.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How the costs work: <a href="/about/routing.html">Routing</a>. The off-road ride types in depth: <a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>. Big group rides: <a href="/about/mass-ride.html">Mass Ride</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#compare">Ride types compared</a></li>
<li><a href="#bike-transit">Bike + transit</a></li>
{_TOC_WALK if common.V180 else ""}<li><a href="#costs">How much a busy road costs</a></li>
<li><a href="#transportation">Transportation ride types</a></li>
<li><a href="#transit">Bikeshare</a></li>
<li><a href="#adventure">Adventure ride types</a></li>
<li><a href="#group">Group ride types</a></li>
<li><a href="#options">Options for any ride type</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="compare">Ride types compared</h2>
{compare}
<p>{PACES_LEAD} {PACES_HEAD} Valhalla's bike costing
settings{c('valhalla')} that each ride type sends{c('presets')}.</p>
{fig_starts}

<h2 id="bike-transit">Bike + transit</h2>
<p>Two ride types combine a bike with Metro, buses or trains: <strong>Own Bike + transit</strong> takes
your bike on board, and <strong>Bikeshare + transit</strong> docks a shared bike before you board. Each plan rides
to a station or stop and takes the train or bus the rest of the way.</p>
{fig_transit}
<ul>
<li>Systems: Metro and Metrobus{c('wmata')}, MARC, Light RailLink and Metro SubwayLink{c('mta')},
and VRE{c('vre')}.</li>
<li>On a trip leaving now, each Metro step boards the next train WMATA predicts on its line and
direction that you can reach the station in time for. Metrobus steps on the chosen trip board their
next predicted bus. Those departures say "live"; the time on board stays the timetable's. A step with
no prediction you can catch keeps its timetable time and says "scheduled". MARC, Light RailLink and
VRE are always scheduled. The plan's total reads "Door-to-door time, with live departures".</li>
<li>Live Metro data also changes which trips are offered and their order. With Own Bike + transit, a trip that takes your bike
through a station WMATA reports closed is dropped, unless every trip would be. {ELEVATOR} Live arrivals, incidents and elevator
outages are shown beside the plan. An elevator outage is a warning, never a reason to skip a
station.</li>
<li>Limits: walk up to 1 mi [1.6 km] to a station or 0.4 mi [0.6 km] to a bus stop; ride up to
5 mi [8 km] to a station. A trip under 1 mi [1.6 km] is offered as walking.</li>
{TRIP_CHECK}{METRO_DAYS}
<li>With a bike, a start, stop or end you put at a Metro or MARC station moves to the station's elevator{OR_ENTRANCE}
quickest to ride to from where that leg comes from, not the far side of the tracks. If that moves your
point, the app says so, and Undo puts it back. An elevator you tap on the map stays where you put it.</li>
<li>From the next map update, routes walk into Metro and MARC stations: the walking tunnels and the last
footways between a station's entrances or elevator and the nearest road or bike path are walk-your-bike
links, at most about 800 ft [250 m], and the directions say "walk your bike here", and, from the same update,
escalators are closed to bikes.</li>
<li>Own Bike + transit never leaves the bike. Bikeshare + transit docks the shared bike before you
board.</li>
</ul>

{WALK_SECTION}<h2 id="costs">How much a busy road costs</h2>
<p>RouteMaker compares routes in calm miles: a mile of quiet street counts as 1, and a busier mile
counts as more, as if it were longer. The traffic slider and the ride type together decide how
much more. <a href="/about/routing.html#costs">Routing</a> has the cost of each level on every ride
type, and everything else a route pays for.</p>
<p>Above 80 on the slider, RouteMaker's own search also weighs each route's exposure to busy roads.
Ride types differ in how heavily they count LTS 4 and Avoid:</p>
{fig_weights}

<h2 id="transportation">Transportation ride types</h2>
<p>For getting somewhere: Default for everyday riding, Novice and Nervous for riders new to traffic, and E-bike for assisted riding and Cargo Bike for a long, heavy bike. Bikeshare and Bike + transit have their own sections.</p>
<h3>Default</h3>
<p>Everyday riding that prefers paths and quiet streets, even when a busier road would be faster. The
slider starts at 70: a mile of LTS 3 costs about 3 to 6 calm miles and a mile of LTS 4 about 13 to 16.
Traffic-free paths and protected bike lanes count for a little less than a quiet street, so routes lean
toward them.</p>
<h3>Novice and Nervous</h3>
<p>For riders new to traffic. Every road and junction is read one level busier than it is, so LTS 3 is
treated as LTS 4, and busy roads are avoided hard. Detours are kept shorter than on Trailmaxxing (at most
1.4 times the length of the router's quickest route). Where a route still has to use real LTS 3 or worse, or the detour
limit is reached, RouteMaker offers transit and bikeshare instead.{NOVICE_WALKS}{NOVICE_STEEP}</p>
<h3>E-bike</h3>
<p>Leaves out ways mapped as closed to e-bikes, {EBIKE_HILLS}, and
times trips at an assisted 15 mph [24 km/h].</p>
<h3>Cargo Bike</h3>
<p>A long, heavy bike. Gentle grades, few gates or barriers (each costs about 5 minutes, against 30
seconds on Default), and stronger avoidance of rough surfaces. Choose carrying cargo or with passengers; passengers
start the slider at 80 and count LTS 2 streets a little, so routes lean toward LTS 1. Electric assist
switches to the e-bike map and a faster pace, but hills still count.</p>

<h2 id="transit">Bikeshare</h2>
<h3>Bikeshare</h3>
{fig_bikeshare}
<p>Capital Bikeshare only. Choose a classic bike (slower, avoids hills) or an e-bike. Walking speed is
3 mph [4.8 km/h]. Stations that have not reported for 30 minutes are ignored. A dock that adds less than
165 ft [50 m] of riding counts as "on your way". The station lists always show the three best stations,
with e-bike counts.</p>
<h3>Rebalance Ride</h3>
<p>Moves a bikeshare bike from a crowded station to one that needs bikes. Rides like this can earn
reward points (Bike Angels in the Capital Bikeshare app); the points show there, not in RouteMaker.</p>
<h2 id="adventure">Adventure ride types</h2>
<p>For riding for its own sake: Fast for direct roads, {"Road Bike for pavement, " if common.V180 else ""}Trailmaxxing for the calmest route, Gravel, Mountain Goat and Mountain Bike off the pavement{"" if common.V180 else ", and Rebalance Ride for moving a bikeshare bike to a station that needs one"}.</p>
<h3>Fast</h3>
<p>Direct roads, few turns and smooth pavement, whatever the traffic. The slider starts at 10, so a mile
of LTS 4 costs only about 2 calm miles.</p>
{ROAD_BIKE}<h3>Trailmaxxing</h3>
<p>The calmest route, aimed at your target distance: paths, protected lanes and quiet streets, with busy
streets only where there is no other way. It finds the least stressful route, not the most trail, so it
may add miles. With a target distance it aims at or under it and goes over only where the extra miles
buy a real cut in stress, never past 1.25 times the target. With no target it stays within 1.6 times the
router's quickest route (and at least 1 mi [1.6 km] more).</p>
<h3>Gravel</h3>
<p>Unpaved roads and trails cost nothing extra. It does not yet seek them out.</p>
<h3>Mountain Goat</h3>
<p>Looks for climbs: picks the hilliest of a few alternative routes, up to half again as long. Climbs
are categorised by length times grade, from Category 5 to Hors Catégorie{c('climbs')}.</p>
<h3>Mountain Bike</h3>
<p>Seeks mountain-bike trails up to the level you choose (1 to 4, default 2; unrated trails count as 2),
joined by calm roads: LTS 2 freely, LTS 3 only for gaps under 0.5 mi [0.8 km]. A trail mile counts as
half a road mile, or 0.4 at your preferred level. It plans a loop from your start unless you turn the
loop off, never uses trails closed to bikes or mapped closed when wet, and links to MORE's trail
conditions{c('more')}.</p>
<p>Mountain Bike, Mountain Goat and Gravel each work differently from the road ride types:
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a> explains how.</p>

<h2 id="group">Group ride types</h2>
<p>For riding together: Group Ride for a group riding with traffic, and Mass Ride for a large group that takes the roadway.</p>
<h3>Group Ride</h3>
<p>A group riding with traffic at riding pace: quiet roads, fewer turns (each change of street costs 30
seconds, against 5 on Default) and fewer gates.</p>
<h3>Mass Ride</h3>
<p>A large group taking the roadway, such as a bike party: roads only, no trails, no bike-lane
preference, never against a one-way street's traffic, few turns, at a parade pace of 6 mph
[9.7 km/h]. No loops. The slider is locked at 0, because a group of hundreds controls its lane. Its
map shows how many riders a minute each road can carry instead of traffic stress, for a ride of 100 to
2,000 riders{c('flow')}, along with notes on federal land and reviewed hazard reports. Its method is
unlike any other ride type's: <a href="/about/mass-ride.html">Mass Ride</a> explains it.</p>

<h2 id="options">Options for any ride type</h2>
<p>Two sliders and a few switches work on any ride type: how much traffic you accept, how you feel about hills, and whether to {"keep to roads" if common.V180 else "avoid gravel or trails"}.</p>
<ul>
<li><strong>Traffic slider:</strong> named notches from Traffic tolerant (10) through Direct (25),
Balanced (40), Prefers quiet (70), Low-stress (80) and Calm (90) to Calmest (100).</li>
<li><strong>Hills slider:</strong> {HILLS_OPTION}</li>
{AVOID_GRAVEL}<li><strong>Keep to roads, not trails</strong> uses the roads-only map.</li>
<li><strong>Weekend rides</strong> treat roads closed to cars at weekends as paths.</li>
<li><strong>Go's route choice</strong> draws up to two more routes beside yours, on ride types other
than transit, Rebalance Ride and Mass Ride: <strong>More direct</strong>, up to two notches more
tolerant of traffic, shown only when it saves at least a minute, and <strong>Trailmaxxed</strong>,
planned at the top of the traffic slider, shown only when it takes at least 250 ft [80 m] off busy
riding. Press a line or its row to ride it; your own setting stays as it was.</li>
</ul>
"""

# Cargo Bike's "each costs about 5 minutes" above is the text as first released; since #1064 a gate
# costs Cargo and Tandem 15 minutes of cost (presets CARGO_GATE_COST_S + CARGO_GATE_PENALTY_S,
# 900 s), and v153fix's layer gives the page that, as tests/test_about_pages_build.py holds against
# the code (the R5 panel read 5 minutes here).
html = page(
    "ride-types", "Ride types",
    "How each RouteMaker ride type treats traffic, hills, surfaces and pace, with the cost figures behind them.",
    body, R.items(),
)
