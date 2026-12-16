import common
from common import LTS, NARROW_W, LazyRefs, arrow, box, figure, page, path_arrow, table, text
import content
from content import nbox, ntext
import glance
import sources

R = LazyRefs(sources.ENTRIES + [
    ("martin", 'Martin, Milliken, Cobb, McCole and Coggan, "Validation of a mathematical model for road cycling power", Journal of Applied Biomechanics 14 (1998). <a href="https://doi.org/10.1123/jab.14.3.276">doi.org/10.1123/jab.14.3.276</a>'),
    ("usgs", 'U.S. Geological Survey, 3D Elevation Program, 1 arc-second elevation. <a href="https://www.usgs.gov/3d-elevation-program">usgs.gov/3d-elevation-program</a>'),
    ("fajans", 'Fajans and Curry, "Why Bicyclists Hate Stop Signs", ACCESS 18 (2001). <a href="https://www.accessmagazine.org/spring-2001/bicyclists-hate-stop-signs">accessmagazine.org</a>'),
    ("dcyield", 'Washington Area Bicyclist Association, "Bicycle Stop as Yield Arrives in DC", on the District\'s Safer Streets Amendment Act of 2022. <a href="https://waba.org/?p=54522">waba.org</a>'),
    ("hcm", 'Transportation Research Board, Highway Capacity Manual, 6th edition (2016), Exhibit 20-2: levels of service at two-way stop-controlled intersections. <a href="https://www.trb.org/Main/Blurbs/175169.aspx">trb.org</a>'),
    ("allen", 'Allen, Coggan and McGregor, Training and Racing with a Power Meter, 3rd edition (VeloPress, 2019): power training levels, Zone 2 up to 75% of FTP. <a href="https://www.simonandschuster.net/books/Training-and-Racing-with-a-Power-Meter/Hunter-Allen/9781948006101">simonandschuster.net</a>'),
    ("talktest", 'American Council on Exercise, "ACE-sponsored research: validating the talk test as a measure of exercise intensity": the talk test and the ventilatory threshold. <a href="https://acefitness.org/certifiednewsarticle/888/ace-sponsored-research-validating-the-talk-test-as-a-measure-of-exercise-intensity">acefitness.org</a>'),
    ("nws", 'National Weather Service, API Web Service: active alerts for a point (api.weather.gov), U.S. government data. <a href="https://www.weather.gov/documentation/services-web-api">weather.gov/documentation/services-web-api</a>'),
    ("deer_nps", 'National Park Service, "Record of Determination for the Temporary Closure of Certain Park Roads and Park Areas for the 2025-2026 Implementation of the Rock Creek Park White-tailed Deer Management Plan", read 2026-10-25. <a href="https://www.nps.gov/rocr/learn/management/record-of-determination-for-the-temporary-closure-of-certain-park-roads-and-park-areas-for-the-2025-2026-implementation-of-the-rock-creek-park-white-tailed-deer-management-plan.htm">nps.gov/rocr</a>'),
    ("deer_mcp", 'Montgomery Parks, "Deer Population Management Schedule &amp; Locations", Fall 2026 to Winter 2027, read 2026-10-25. <a href="https://montgomeryparks.org/deer-population-management-schedule-locations/">montgomeryparks.org</a>'),
    ("ddotadv", 'District Department of Transportation, project traffic advisories: the press releases on each DDOT project\'s site (its "Traffic Advisories" or "Construction Updates" page, or its home page), such as the Connecticut Avenue Streetscape and Deckover project\'s. <a href="https://projects.ddot.dc.gov/">projects.ddot.dc.gov</a>'),
    ("purpleline", 'Maryland Transit Administration and Purple Line Transit Partners, Purple Line construction updates and their linked notices. <a href="https://purplelinemd.com/updates">purplelinemd.com/updates</a>'),
    ("bicyclecost", 'Valhalla 3.9.1, <code>src/sif/bicyclecost.cc</code>: cycling_speed, the "average speed (kph) on smooth, flat roads", and the grade and surface speed factors. <a href="https://github.com/valhalla/valhalla/blob/3.9.1/src/sif/bicyclecost.cc">github.com/valhalla/valhalla</a>'),
    ("openmeteo", 'Open-Meteo forecast API, 15-minute precipitation (in North America from NOAA\'s HRRR model, updated hourly), data CC BY 4.0. <a href="https://open-meteo.com/en/docs">open-meteo.com/en/docs</a>'),
    ("skiba", 'Skiba, Chidnok, Vanhatalo and Jones, "Modeling the expenditure and reconstitution of work capacity above critical power", Medicine and Science in Sports and Exercise 44 (2012): critical power and W′, the work capacity above it. <a href="https://pubmed.ncbi.nlm.nih.gov/22382171/">pubmed.ncbi.nlm.nih.gov</a>'),
    ("tobler", 'Tobler, "Three Presentations on Geographical Analysis and Modeling", NCGIA Technical Report 93-1 (1993): the hiking function. <a href="https://escholarship.org/uc/item/05r820mz">escholarship.org</a>'),
    ("hillcode", 'RouteMaker\'s hill costs, in the code: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/src/routemaker/effort.py">effort.py</a>, <a href="https://github.com/Macrophage87/RouteMaker/blob/main/src/routemaker/climbs.py">climbs.py</a>, <a href="https://github.com/Macrophage87/RouteMaker/blob/main/src/routemaker/grade_stress.py">grade_stress.py</a>' + (', <a href="https://github.com/Macrophage87/RouteMaker/blob/main/src/routemaker/hill_cost.py">hill_cost.py</a>' if common.V12 else '')),
])
c = R.c
K = content.make(c)

# The calm-mile cost figure, moved here from Ride types.
exec(open(__file__.replace("routing.py", "costs_fig.txt")).read())
_PANEL_MORE = (
    'How a road gets its level: <a href="/about/stress.html">Stress ratings</a>. '
    "Each ride type's settings: <a href=\"/about/ride-types.html\">Ride types</a>."
)

# ---- Figure: what the Hills slider turns on ------------------------------------------------
F = "hills"
X0, X1, MID = 20, 740, 380
hg = []
hg.append(text(X0, 16, "Avoids hills", "tb"))
hg.append(text(MID, 16, "Fastest time", "tb", "middle"))
hg.append(text(X1, 16, "Fine with hills (Mountain Goat: Seeks hills)", "tb", "end"))
hg.append(f'<rect class="bx" x="{X0}" y="24" width="{X1 - X0}" height="12" rx="6"/>')
hg.append(f'<rect x="{MID - 2}" y="20" width="4" height="20" fill="#1c1917"/>')
rows = [
    [(X0, X1, ["Slower uphill speed, at every position", "each foot climbed adds about 12 to 31 ft of flat riding"], "bx")],
    [(X0, MID - 4, ["The engine's own hill penalty", "none at the middle, full at the left"], "bx"),
     (MID + 4, X1, ["Fine with hills: climbing charge taken off", "none at the middle, all of it at the right"], "bxa")],
    [(X0, MID - 4, ["Long climbs and brake-riding descents", "priced by grade and length together"], "bx"),
     (MID + 4, X1, ["Mountain Goat only: seeks climbs", "up to 1.5 times the direct distance"], "bxa")],
    [(X0, MID - 4, ["Effort counts as distance", "half at the halfway point, all at the left"], "bx")],
    [(X0, X1, ["Hills multiply traffic stress (the calm search)", "x 0.5 of the extra effort at the left, x 0.25 at the middle, none at the right"], "bx")],
]
for i, row in enumerate(rows):
    y = 54 + i * 50
    for a, b, lines, cls in row:
        hg.append(box(a, y, b - a, 42, lines, cls))
# The phone layout: the slider drawn once at the top, then the costs grouped by where they apply, each
# group under a small copy of the slider with that part marked.
hn = []
hn.append(f'<rect class="bx" x="10" y="12" width="300" height="12" rx="6"/>')
hn.append('<rect x="158" y="8" width="4" height="20" fill="#1c1917"/>')
hn.append(text(10, 48, "Avoids hills", "tb"))
hn.append(text(310, 48, "Fine with hills", "tb", "end"))
hn.append(text(160, 70, "Fastest time (middle)", "tb", "middle"))
hn.append(text(310, 92, "(Mountain Goat: Seeks hills)", "ts", "end"))
y = 116
for head, part, boxes in [
    ("At every position", (0, 1), [(["Slower uphill speed, at every position", "each foot climbed adds about 12 to 31 ft of flat riding"], "bx")]),
    ("Left of the middle", (0, 0.5), [(["The engine's own hill penalty", "none at the middle, full at the left"], "bx"),
                                      (["Long climbs and brake-riding descents", "priced by grade and length together"], "bx"),
                                      (["Effort counts as distance", "half at the halfway point, all at the left"], "bx")]),
    ("Right of the middle", (0.5, 1), [(["Fine with hills: climbing charge taken off", "none at the middle, all of it at the right"], "bxa"),
                                       (["Mountain Goat only: seeks climbs", "up to 1.5 times the direct distance"], "bxa")]),
    ("In the calm search", (0, 1), [(["Hills multiply traffic stress (the calm search)", ["x 0.5 of the extra effort at the left,", "x 0.25 at the middle, none at the right"]], "bx")]),
]:
    hn.append(text(10, y + 14, head, "tb"))
    hn.append(f'<rect class="bx" x="10" y="{y + 24}" width="300" height="8" rx="4"/>')
    a, b = part
    hn.append(f'<rect class="fillacc" x="{10 + 300 * a}" y="{y + 24}" width="{300 * (b - a)}" height="8" rx="4"/>')
    hn.append(f'<rect x="159" y="{y + 20}" width="2" height="16" fill="#1c1917"/>')
    y += 44
    for (title, body), cls in boxes:
        sb, h = nbox(10, y, 300, title, [body], cls)
        hn.append(sb)
        y += h + 8
    y += 14
fig_hills = figure(
    F, "What the Hills slider turns on",
    "The Hills slider runs from Avoids hills on the left, through Fastest time in the middle, to Fine with "
    "hills on the right (Seeks hills on Mountain Goat). At every position the routing engine times a climb "
    "at a slower speed, so each foot climbed adds about 12 to 31 feet of flat riding. Left of the middle, "
    "three costs grow toward the left end: the engine's own hill penalty; a price on long climbs and on "
    "descents steep enough to ride the brakes, by grade and length together; and the effort of the route "
    "counting as distance. Right of the middle, the engine's climbing charge is taken off, all of it at the "
    "right end; on Mountain Goat the route instead seeks climbs, up to 1.5 times the direct distance. In the "
    "calm search, hills also multiply traffic stress: by half the extra effort at the left, a quarter at "
    "the middle, and not at all at the right.",
    760, 304, "\n".join(hg),
    "Which hill costs apply at each position of the Hills slider.",
    narrow=(y - 14, "\n".join(hn)),
)

grade_table = table(
    "What a grade costs, for a rider and bike of 198 lb [90 kg] together",
    ["Grade", "Effort: each foot ridden counts as", "Routing engine: each foot climbed adds"],
    [
        ["3%", "3.1 ft on the flat", "12 ft of flat riding"],
        ["4%", "3.7 ft", "12.5 ft"],
        ["6%", "5.1 ft", "16 ft"],
        ["8%", "6.5 ft", "20 ft"],
        ["10%", "7.8 ft", "20 ft"],
        ["15%", "11.2 ft", "31 ft"],
    ],
)

climb_table = table(
    "What a sustained climb or descent adds, at the far left of the slider",
    ["Climb or descent", "Added time"],
    [
        ["1,000 ft [300 m] up at 6%", "18 seconds"],
        ["0.62 mi [1 km] up at 5%", "about 1.5 minutes"],
        ["0.62 mi [1 km] up at 8%", "about 6 minutes, about what walking it would add"],
        ["1.24 mi [2 km] up at 6%", "about 9 minutes"],
        ["0.62 mi [1 km] down at 8%, on Default (brakes from 6%)", "about 1.5 minutes"],
    ],
)

brake_table = table(
    "Where a descent starts to cost, by ride type",
    ["Descents steeper than", "Ride types"],
    [
        ["3%", "Cargo Bike"],
        ["4%", "Mass Ride, Bikeshare, Bikeshare + transit, Novice and Nervous, Rebalance Ride"],
        ["5%", "Group Ride"],
        ["6%", "Default, Own Bike + transit, Trailmaxxing, Gravel, E-bike"],
        ["Never", "Fast, Mountain Bike, Mountain Goat"],
    ],
)

start_table = table(
    "Where each ride type starts the Hills slider",
    ["Starts at", "Ride types"],
    [
        ["Nearly the far left", "Mass Ride (95% of the way to Avoids hills)"],
        ["60% of the way left", "Bikeshare, Bikeshare + transit, Cargo Bike, Novice and Nervous, Rebalance Ride"],
        ["Halfway left", "Group Ride"],
        ["The middle, Fastest time", "Default, Own Bike + transit, Fast, Trailmaxxing, Gravel" + (", Road Bike" if common.V180 else "")],
        ["Halfway right", "E-bike, Mountain Bike"],
        ["The far right, Seeks hills", "Mountain Goat"],
    ],
)

if common.V12:
    # The Hills slider as a grade (v0.12.0, "Hill cost past LT1"): the figure, the tables and the starts.
    hg = []
    hg.append(text(X0, 16, "1%: avoids hills", "tb"))
    hg.append(text(MID, 16, "8%", "tb", "middle"))
    hg.append(text(X1, 16, "15% (Mountain Goat: Seeks hills)", "tb", "end"))
    hg.append(f'<rect class="bx" x="{X0}" y="24" width="{X1 - X0}" height="12" rx="6"/>')
    hg.append(f'<rect x="{MID - 2}" y="20" width="4" height="20" fill="#1c1917"/>')
    rows = [
        [(X0, X1, ["Every climb costs the time it takes", "at an easy pace; 5 mph [8 km/h] at the least for a standard rider"], "bx")],
        [(X0, X1, ["Past your grade, a steepness penalty; pushing the bike is a last resort",
                   "for choosing a route only: the lower the grade you set, the sooner it starts"], "bx")],
        [(X0, MID - 4, ["The engine's own hill penalty", "shapes which routes it offers; full at 1%"], "bx"),
         (MID + 4, X1, ["Mountain Goat only: seeks climbs", "up to 1.5 times the direct route"], "bxa")],
        [(X0, MID - 4, ["Brake-riding descents", "priced by grade and length; more toward 1%"], "bx")],
        [(X0, X1, ["Hills multiply traffic stress (the calm search)", "x 0.5 of the extra effort at the left, x 0.25 at the middle, none at the right"], "bx")],
    ]
    for i, row in enumerate(rows):
        y = 54 + i * 50
        for a, b, lines, cls in row:
            hg.append(box(a, y, b - a, 42, lines, cls))
    hn = []
    hn.append(f'<rect class="bx" x="10" y="12" width="300" height="12" rx="6"/>')
    hn.append('<rect x="158" y="8" width="4" height="20" fill="#1c1917"/>')
    hn.append(text(10, 48, "1%: avoids hills", "tb"))
    hn.append(text(310, 48, "15%", "tb", "end"))
    hn.append(text(160, 70, "8% (middle)", "tb", "middle"))
    hn.append(text(310, 92, "(Mountain Goat: Seeks hills)", "ts", "end"))
    y = 116
    for head, part, boxes in [
        ("At every position", (0, 1), [(["Every climb costs the time it takes", ["at an easy pace; 5 mph [8 km/h] at", "the least for a standard rider"]], "bx"),
                                      (["Past your grade, a steepness penalty", ["for choosing a route only; pushing", "the bike is a last resort"]], "bx")]),
        ("Left of the middle", (0, 0.5), [(["The engine's own hill penalty", "shapes which routes it offers"], "bx"),
                                          (["Brake-riding descents", "priced by grade and length"], "bx")]),
        ("Right of the middle", (0.5, 1), [(["Mountain Goat only: seeks climbs", "up to 1.5 times the direct route"], "bxa")]),
        ("In the calm search", (0, 1), [(["Hills multiply traffic stress (the calm search)", ["x 0.5 of the extra effort at the left,", "x 0.25 at the middle, none at the right"]], "bx")]),
    ]:
        hn.append(text(10, y + 14, head, "tb"))
        hn.append(f'<rect class="bx" x="10" y="{y + 24}" width="300" height="8" rx="4"/>')
        a, b = part
        hn.append(f'<rect class="fillacc" x="{10 + 300 * a}" y="{y + 24}" width="{300 * (b - a)}" height="8" rx="4"/>')
        hn.append(f'<rect x="159" y="{y + 20}" width="2" height="16" fill="#1c1917"/>')
        y += 44
        for (title, body), cls in boxes:
            sb, h = nbox(10, y, 300, title, [body], cls)
            hn.append(sb)
            y += h + 8
        y += 14
    fig_hills = figure(
        F, "What the Hills slider turns on",
        "The Hills slider runs from 1% on the left, through 8% in the middle, to 15% on the right (Seeks hills "
        "on Mountain Goat). At every position each climb costs the time it takes, at an easy pace, no slower "
        "than 5 mph [8 km/h] for a standard rider; past the grade you set a steepness penalty grows, for choosing a route "
        "only, and pushing the bike is a last resort. Left of the middle, the routing engine's own hill penalty "
        "shapes which routes it offers, and descents steep enough to ride the brakes are priced by grade and "
        "length, both more toward 1%. On Mountain Goat, right of the middle the route seeks climbs, up to 1.5 "
        "times the length of the router's direct route. In the calm search, hills also multiply traffic stress: by half the extra "
        "effort at the left, a quarter at the middle, and not at all at the right.",
        760, 304, "\n".join(hg),
        "Which hill costs apply at each position of the Hills slider.",
        narrow=(y - 14, "\n".join(hn)),
    )
    penalty_table = table(
        "The steepness penalty, past the endurance pace",
        ["Power a climb takes, as a share of FTP, weighed by how long it lasts", "Penalty for each second of it"],
        [["70%", "0.06 s"], ["80%", "0.24 s"], ["90%", "0.52 s"], ["100%", "1 s"], ["110%", "1.8 s"], ["120%", "3.1 s"]],
    )
    example_table = table(
        "What a climb of 0.62 mi [1 km], on its own, costs a rider and bike of 198 lb [90 kg] at 11 mph [18 km/h]",
        ["Your grade", "The climb", "Extra time over the flat", "Penalty"],
        [
            ["8%, the middle", "8%", "4.2 min", "none"],
            ["8%", "10%", "4.2 min", "1.7 min"],
            ["8%", "12%", "4.2 min", "5.2 min"],
            ["Cargo Bike's start (3.8%)", "4%", "4.2 min", "0.2 min"],
            ["Cargo Bike's start (3.8%)", "6%", "4.2 min", "6.0 min"],
            ["Cargo Bike's start (3.8%)", "10%, pushed", "19.2 min", "90.2 min"],
            ["Fast's start (10.8%)", "12%", "4.2 min", "0.6 min"],
        ],
    )
    start_table = table(
        "Where each ride type starts the Hills slider",
        ["Starts at", "Ride types"],
        [
            ["1%", "Mass Ride"],
            ["4%", "Bikeshare (classic bike), Bikeshare + transit, Cargo Bike, Novice and Nervous, Rebalance Ride"],
            ["5%", "Group Ride"],
            ["7%", "Bikeshare (e-bike)"],
            ["8%, the middle", "Default, Own Bike + transit, Trailmaxxing, Gravel" + (", Road Bike" if common.V180 else "")],
            ["11%", "Fast"],
            ["12%", "E-bike, Mountain Bike"],
            ["The far right, Seeks hills", "Mountain Goat"],
        ],
    )

# v0.12.0 (#388): the closures in force show on the map with no route.
# v0.17.0 (#856): only a sure GPS fix counts toward off route.
OFF_ROUTE_TAIL = ("""for three readings over 8 seconds. Only readings accurate to 65 ft [20 m] count, so a rough GPS fix, at the
start or between tall buildings, never re-routes you on its own; Re-plan from here still works. Readings less
accurate than 160 ft [50 m] are not used for cues.""" if common.V170 else """(more when GPS is poor, up to 330 ft [100 m]) for three readings over 8 seconds. Readings less accurate
than 160 ft [50 m] are not used.""")
# v0.17.0 (#857): Maryland's county and town closures from MDOT SHA's Road Closure Reporter, routed round.
MD_CLOSURES = (f"""
<li><strong>Maryland's county and town closures</strong>, posted to the state's Road Closure Reporter{c('mdclosures')},
are routed around from each one's posted start to its posted end, at the ride's time, including closures posted
ahead. A road closed, or open to emergency vehicles only, is closed. One marked local traffic only, with every lane
closed, costs about 10 minutes and gets a warning, as a state work zone that does not mention bikes does. A lane
closed costs a little. A closure posted for one direction only counts one step lighter: a road closed one way counts
as every lane closed, and every lane closed one way as a lane closed. Montgomery County, Howard County and Baltimore
City do not post there.</li>""" if common.V170 else "")
# v0.17.0 (#853): the permits layer is Potential closures, and it also holds planned work.
PERMITS_LAYER = "Potential closures layer" if common.V170 else "DC permits layer"
PLANNED_WORK = (f"""
<li><strong>Planned work</strong>{c('plannedwork')} is treated the same way: DDOT capital projects under
construction and not past their estimated completion, DC Water work zones, and WSSC Water mains under
construction in Montgomery and Prince George's. It is read every 6 hours. From DDOT's projects, work that leaves the road open,
such as sidewalk, alley or streetlight work, is left out. On the Potential closures layer, a permit or planned work
alike is a dashed line, marked by a barrier on a dashed ring with a question mark, so it never looks like a closure
in force.</li>""" if common.V170 else "")
CLOSURES_MAP = ("""<li><strong>On the map</strong>, from zoom 11, the closures in force now show even with no route (a
route's own closures show at any zoom): red where a way is closed, orange where a bike lane is blocked or a work zone can be ridden past. Each
leaves the map once past its end.</li>
""" if common.V12 else "")
ROAD_CLOSED_DIRT = (" On ride types that skip dirt trails, Road closed on a dirt trail is taken as a sign\nthe trails are in bad shape: the rest of that ride's re-routes stay off dirt trails, even to a stop on one,\nand a new plan opts back in. A road that only crosses a dirt trail does not count.") if common.V11 else ""


# v0.12.5 (#539): steep grades on Mass Ride and Novice and Nervous, marked and priced either way.
STEEP_SECTION = ("""
<h3 id="steep">Steep grades on Mass Ride and Novice and Nervous</h3>
<p>On these two ride types, a stretch of the route steeper than 5%, uphill or downhill, is a steep grade,
and one steeper than 8% a very steep grade. The grade is read in the direction you ride, the way the
elevation chart reads it (across about 400 ft [120 m]), and a stretch shorter than 330 ft [100 m], about a
city block, is left out, so a driveway ramp or a noisy elevation sample is not marked. A very steep pitch
shorter than that stays part of its steep stretch, whose label then says at most 8%. Each steep grade costs
route choice about 5 minutes for every 1,000 ft [300 m] of it (1 second a meter), and a very steep one about
20 minutes (4 seconds a meter), on top of whatever the Hills setting charges for climbs and
descents, at any Hills setting and in the calm search. Like the hill penalty, it never shows in a time.
The map marks each one (<a href="/about/using.html#layers">Layers</a>), and the route's announcement says how
many there are and names the steepest. No other ride type is changed.</p>""" if common.STEEP else "")
hills_section = lambda: f"""<h2 id="hills">Hills</h2>
<p>Hills count in the same calm miles as traffic. The Hills slider is a grade: the steepest you can climb
for several minutes in your lowest gears without labored breathing, from 1% to 15%, with 8% in the middle.
Every climb costs the time it takes. Past your grade a climb also costs a penalty: grades past yours count
for more the harder and longer they get, and a short steep pitch you can power up counts for little. Having to push the bike is a last resort. The penalty only helps choose a route: no time
you see includes it. Avoiding hills never makes a route busier. Not sure of your grade? Leave the slider
where your ride type starts it: a rough guess plans much the same routes.</p>
{fig_hills}
<h3>Time, always</h3>
<p>RouteMaker works a climb out with the standard cycling power model{c('martin')}{c('hillcode')}. Grades are read over at least 1,000 ft [300 m], because the
elevation data{c('usgs')}, sampled every 98 ft [30 m], is too noisy for steeper pitches over a shorter
distance to be trusted, and a short kick averages out. On each rise a standard rider and bike of 198 lb
[90 kg] climb at an easy endurance pace, 65% of FTP, never faster than the ride's speed on the flat and never
slower than 5 mph [8 km/h]. The extra seconds over the flat cost what the same seconds of flat riding do.
Your weight in Settings moves at that same power, so a loaded bike climbs slower, down to walking pace; the
penalty below does not change with weight, since loaded bikes usually have low gears.{HILLS_TIME_NOTE}</p>
<h3>Past your grade</h3>
<p>The penalty follows a power curve, though you set only the grade: your grade is where holding 5 mph
[8 km/h] in a low gear takes the top of Zone 2, 75% of FTP{c('allen')}, about where breathing starts to
get harder{c('talktest')}. Where a climb's effort, weighed by how long it lasts (below), is more than the endurance pace, each second of it adds a
penalty that grows quickly with the power past that pace:</p>
{penalty_table}
<p><strong>How long a climb lasts.</strong> You can hold more power for two minutes than for twenty,
so each stretch is weighed as the steady effort it equals over the whole climb, by the critical power
model{c('skiba')}, with FTP taken as critical power: the power it takes divided by 1 plus (70 seconds ÷
the climb's riding time). A 2-minute pitch weighs a little over a third less, a 20-minute climb about 5%
less. Your own grade costs nothing past its time for up to about 7 minutes, 0.62 mi [1 km], and only a
little more on a longer climb: about 1 minute over 1.2 mi [2 km]. A climb runs until the road drops more
than 10 ft [3 m] below its top or runs level for about 2,000 ft [600 m], so small bumps in the elevation data and the points you add
do not split it into short pitches. At 3%, a 1,000 ft [300 m] pitch at 6% costs 1.2 minutes of extra
time and 1.0 minute of penalty.</p>
<p><strong>Pushing.</strong> Where riding a stretch would cost more than pushing the bike up it, it is
pushed, at three quarters of the standard hiking speed{c('tobler')}: 1.9 mph [3.1 km/h] at 6%, 1.7 mph
[2.7 km/h] at 10% and 1.4 mph [2.2 km/h] at 15%. Each second pushed costs its time plus 4 seconds of
penalty, so a route you would have to push loses to almost any you can ride.</p>
{example_table}
<h3>Choosing among routes</h3>
<p>Away from the middle of the slider, RouteMaker asks the routing engine{c('valhalla')} for a few
routes, for a start and an end up to 16 mi [25 km] apart. Left of the middle the engine's own hill
penalty, full at 1%, shapes which ones it offers. RouteMaker then takes the engine's climbing charge off
each route, puts your hill cost in its place, and keeps the best; left of the middle, descents steep enough
to ride the brakes count there too, more toward 1%. In the calm search, at any setting, the distance a
route is charged for counts its climbing as the flat riding it is worth.</p>
{brake_table}{STEEP_SECTION}
<h3>Hills and traffic together</h3>
<p>In the calm search, a busy stretch counts more when it climbs: each stretch's busy riding is
multiplied by a hill factor of 1 plus a share of the stretch's extra effort. The share is 0.25 at the
middle of the slider, 0.5 at the far left and none at the far right. Climbs count from 3%, and descents
past the ride type's braking grade count too. A 0.62 mi [1 km] climb at 4% on an LTS 3 road has a factor
of about 1.7, so it counts as about 0.43 mi [0.69 km] more LTS 3 riding than the same road on the flat;
at 6%, about 2.0 and 0.64 mi [1.03 km]. On LTS 4, which weighs twice as much, it counts twice that. The
map's colors and the ratings do not change.</p>
<h3>Mountain Goat</h3>
<p>Mountain Goat's slider keeps its own scale: right of the middle it <strong>seeks hills</strong>. The route
that climbs most wins, within a distance budget of up to 1.25 times the length of the router's direct route
halfway right and 1.5 times at the far right. At the top of the Traffic slider the calm search decides
instead, and among equally calm routes the one that climbs more ranks first. See
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</p>
<h3>Traffic wins</h3>
<p>If your grade would give a busier route than the middle of the slider gives, the middle's route
is kept. Every ride type starts the slider somewhere, and you can move it:</p>
{start_table}
""" if common.V12 else f"""<h2 id="hills">Hills</h2>
<p>Hills count in the same calm miles as traffic. Climbing always costs something, because the routing
engine slows you down uphill. The Hills slider adds to that: left of the middle, steep and long climbs,
descents where you ride the brakes and the effort of climbing all count more; right of the middle,
climbing is forgiven, or on Mountain Goat sought out. Avoiding hills never makes a route busier.</p>
{fig_hills}
<h3>How hard a grade is</h3>
<p>RouteMaker measures a grade by the effort it takes, from the standard cycling power model{c('martin')}:
the force of rolling, air and climbing at a steady 12.4 mph [20 km/h]{c('hillcode')}. The first column
below is that effort, as distance on the flat. A heavier rider and bike pay more for a climb: the weight
saved in Settings is used, from 55 to 1,543 lb [25 to 700 kg]. A descent never counts as less than the
flat, so it can never pay for a climb. Grades are read over at least 1,000 ft [300 m], because the
elevation data{c('usgs')}, sampled every 98 ft [30 m], is too noisy for steeper pitches over a shorter
distance to be trusted.</p>
{grade_table}
<p>The second column is what the routing engine{c('valhalla')} charges at the middle of the slider,
measured on RouteMaker's own router: it times a climb at a slower speed, so each foot climbed costs as
much as some feet of flat riding. That charge applies at every position of the slider.</p>
<h3>Left of the middle: avoiding hills</h3>
<p>Three costs grow from nothing at the middle to their full size at the far left:</p>
<ul>
<li><strong>The engine's own hill penalty</strong>{c('valhalla')}, which grows steeply with grade. It
prices each street on its own, so it cannot tell a short kick from a long climb.</li>
<li><strong>Long climbs and descents.</strong> RouteMaker reads each route's elevation as a series of
sustained climbs and descents and prices each by grade and length together. The first 500 ft [150 m] of a
climb is free, since you can sprint a short kick. Grades up to 3% are free, since you can ride them
seated all day. Past 3% the cost grows faster than the grade: per foot climbed, a 10% climb costs 3.5
times a 5% one. And a long climb costs more than in proportion: the price per foot doubles 0.62 mi [1 km]
past the first 500 ft and triples at 1.24 mi [2 km]. A descent steeper than the ride type's braking grade costs
the same way, since you are riding the brakes. The engine offers a few routes, and one of its others
wins only when what it saves here outweighs its other costs.</li>
<li><strong>Effort as distance.</strong> In the calm search, the distance a route is charged for becomes a
blend of the real distance and the effort distance: half each at the halfway point, all effort at the far
left.</li>
</ul>
{climb_table}
{brake_table}{STEEP_SECTION}
<h3>Hills and traffic together</h3>
<p>In the calm search, a busy stretch counts more when it climbs: each stretch's busy riding is
multiplied by a hill factor of 1 plus a share of the stretch's extra effort. The share is 0.25 at the
middle of the slider, 0.5 at the far left and none at the far right. Climbs count from 3%, and descents
past the ride type's braking grade count too. A 0.62 mi [1 km] climb at 4% on an LTS 3 road has a factor
of about 1.7, so it counts as about 0.43 mi [0.69 km] more LTS 3 riding than the same road on the flat;
at 6%, about 2.0 and 0.64 mi [1.03 km]. On LTS 4, which weighs twice as much, it counts twice that. The
map's colors and the ratings do not change.</p>
<h3>Right of the middle</h3>
<ul>
<li><strong>Fine with hills</strong>, on every ride type but Mountain Goat: part of the engine's
climbing charge is taken off, all of it at the far right, where a climb costs what the same distance on
the flat would. So the shorter route wins even when it climbs more. No more than the engine charged is
ever taken off, so climbing never earns a route a credit.</li>
<li><strong>Seeks hills</strong>, on Mountain Goat: the route that climbs most wins, within a distance
budget of up to 1.25 times the direct route halfway right and 1.5 times at the far right. Among equally
calm routes, the one that climbs more ranks first. See
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</li>
</ul>
<h3>Traffic wins</h3>
<p>If avoiding hills would give a busier route than the middle of the slider gives, the middle's route
is kept. Every ride type starts the slider somewhere, and you can move it:</p>
{start_table}
"""

# v0.12.1 (#450): no U-turn round a median's end; (#454) a far-side bike lane's cue says the crossing.
MEDIAN_UTURN = ("""<p>From the next map update, a route no longer U-turns round the end of a median. Where a road with
a median is mapped as two one-way carriageways of the same name meeting at the median's nose, the router once took
the U-turn from one onto the other as an ordinary turn, across the oncoming lanes; each such U-turn is now closed
to it, except where it is the only way on, or where a carriageway is open to bikes both ways.</p>
""" if common.V121 else "")
FAR_SIDE = (""" Where the path you turn onto starts on the far side of a road you go straight across just before, the
cue says the crossing first: "Cross Saint Paul Street, then right onto Saint Paul Street bike lane"; the
directions also name the crossing's control, such as "at a signal".""" if common.V121 else "")
# v0.28.0: a left off a road rated LTS 3 or higher is first said earlier (frontend navigate.ts HARD_LEFT_*).
HARD_LEFT = (""" When riding, a left or bear left off a road rated LTS 3 or higher is first said about 40 seconds out, never closer than 800 ft
[250 m], to leave time to look back and move over.""" if common.V280 else "")
# v0.12.5 (#541): turns in quick succession, one arrow, each its own "now".
JOG = (""" Turns in quick succession, each within 330 ft [100 m] of the one before, are said together early,
up to three of them: "Right onto 6th Street, then immediately bear left onto Rhode Island Avenue". Each turn
still gets its own "now", said once you are past the turn before.""" if common.V125 else "")
# v0.12.5 (#538): a multi-lane road the rider gives way to is read by its traffic. A lambda so its
# citation numbers where the text uses it.
GIVE_WAY_LANES = (lambda: f"""<p>Where you give way to a road with two or more through lanes each way (three or
more on a one-way), at a stop sign on your side or where nothing is mapped and your road is no busier, the
junction reads that road by its traffic, not by its bike lane: a painted lane does nothing for a rider waiting
for a gap. It is read as LTS 3 above 20 mph [32 km/h] and LTS 4 from 30 mph [48 km/h], from Furth's table for
sharing the lane{c('furth')}, unless a traffic count shows 8,000 vehicles a day or fewer and its speed is under
35 mph [56 km/h], which keeps it at LTS 3.
This only ever raises a junction's cost. Signals, all-way stops, a road closed to cars at your ride's time, the
two-lane halves of a divided road and Mass Ride are read as before, and riding straight on along such a road is not
giving way to it. The warning still names the road's level on the map, and gives its lanes and speed:
"Crossing a 4-lane 30 mph (48 km/h) road, stop sign on your side".</p>
""") if common.V125 else (lambda: "")
# v0.16.0 (#821): every road at a junction is read by its traffic, at every control.
if common.V153:
    GIVE_WAY_LANES = lambda: f"""<p>Every road at a junction (the roads you cross, join or turn off, and your own road, which decides
who has the right of way) is read by its traffic, not by its bike lane: a painted or protected lane does nothing
for a rider waiting for a gap in the traffic beside it. Where that reading is busier than the road's level
on the map, the junction uses it, at every control, signals and all-way stops included. It never makes a
road calmer.</p>
<ul>
<li>A road with two or more through lanes each way (three or more on a one-way) is read as LTS 3 above
20 mph [32 km/h] and LTS 4 from 30 mph [48 km/h], from Furth's table for sharing the lane{c('furth')}, unless a
traffic count shows 8,000 vehicles a day or fewer and its speed is under 35 mph [56 km/h], which keeps it at
LTS 3.</li>
<li>A road with one lane each way, or a one-way of one or two lanes, is read as the map rates riding in
its traffic with no bike lane: LTS 1 at 20 mph [32 km/h] or less, 2 at 25 mph [40 km/h], 3 at 30 mph
[48 km/h] and 4 from 35 mph [56 km/h]. A traffic count of 1,500 vehicles a day or fewer makes it a level
calmer (up to 35 mph [56 km/h]), more than 1,500 makes a 20 mph [32 km/h] road LTS 2, and 8,000 or more
makes it a level busier. An LTS 2 road is 2.5 from 5,000 a day, and a two-way LTS 3 road in a town is 3.5
from 12,000 and LTS 4 from 20,000.</li>
</ul>
<p>A narrower road with no posted speed, a road with no speed mapped, a road closed to cars at your ride's
time and Mass Ride keep the map's level. Where your own road keeps its map level that way and nothing is mapped at the
junction, a tie for the right of way goes to you if the other road reached your level only through its traffic (its
bike lane gave it a lower level on the map). A road whose traffic makes it busier than yours still has the right of
way over you. A divided road's carriageway is read as a one-way road of its own lanes, with the whole road's traffic
count: unlike the map's rating, which treats it as two-way, the steps for a busy two-way road in a town (3.5 from
12,000 vehicles a day, LTS 4 from 20,000) do not apply to it. A protected lane mapped as a way of its own is a path:
it keeps its map level, and the road beside it, which gets no credit for the lane, is read by its traffic. A
protected lane mapped as part of a busy road is not a path: a left turn off it costs what the same left off the road
does. And an agency's or the owner's low rating of a road for riding along it no longer makes its junctions cheaper. The
warning still names the road's level on the map, and gives its lanes and speed: "Crossing a 4-lane 30 mph
(48 km/h) road, stop sign on your side".</p>
"""
# v0.12.1 (#445): weather along the route. A lambda so its citations number where the text uses them.
WEATHER_HOW = lambda: f"""<li id="weather"><strong>Weather.</strong> With a route on screen (checked again every 10 minutes), and
as a ride starts and every 5 minutes during it, the app sends points along the line still to ride, at least 5 mi
[8 km] apart and at most 10, each with when you will reach it at the route's pace if you go now (a plan set for another time is not checked
before Start); Roam sends where you are, for now and every 15 minutes up to an hour. The server rounds each
point to 0.01 degree, about 0.7 mi [1.1 km], before it asks the National Weather Service for the alerts in force
there{c('nws')} and Open-Meteo for the 15-minute rain forecast{c('openmeteo')}, so neither learns where you are; it
keeps the answers 2 minutes in memory, logs no point and writes nothing, and your browser talks only to RouteMaker.
Shown: every alert the NWS rates Extreme or Severe, and the heat, wind, fog and smoke, winter, ice and cold, flood,
air-quality and blowing-dust advisories and Special Weather Statements, while they overlap that time; never marine,
beach, frost or freeze alerts. Rain is the first point where at least 0.01 in [0.25 mm] is forecast in the 15 minutes
you reach it, up to 4 hours ahead; 0.1 in [2.5 mm] or more in 15 minutes is heavy.</li>
"""
# v0.12.2 (#466, #468, #470): work zones given by their ends follow the road; zones on roads bikes
# can't use are dropped.
WZ_PLACE = (""" A zone the feed gives only by its two ends is drawn along the road between
them, kept only when that way is close to the straight line and at least half on the road the feed
names. One that cannot be placed is drawn straight if under a quarter mile [400 m]; a longer one shows
on the map as a marker at its first end, with no line. Zones on roads bikes may not use are dropped:
those the feed names only as Interstates, and those that lie mostly along roads the map bars to
bikes.""" if common.V122 else "")
# v0.12.4 (#500): the project advisories in the District's mix of closure sources.
DDOT_MIX = (f""" DDOT's traffic advisories for its big projects{c('ddotadv')}, which a RouteMaker reviewer
reads and maps by hand;""" if common.DDOT_ADV else "")
# v0.12.4 (#500): DDOT's project advisories, read by hand.
DDOT_ADV = (lambda: f"""
<li><strong>DDOT project advisories</strong>{c('ddotadv')}: DDOT posts traffic advisories for its big
projects, such as the Connecticut Avenue Streetscape and Deckover. A RouteMaker reviewer reads each one,
and what it closes to bikes is routed around from the start of its first day to the end of its last, then
drops out by itself.</li>""")() if common.DDOT_ADV else ""
# v0.13.0 (#570): the Purple Line's construction closures, read by hand.
PURPLE_ADV = (lambda: f"""
<li><strong>Purple Line construction updates</strong>{c('purpleline')}: Maryland's work-zone feed covers state roads
only, and the Purple Line's builders post its street closures only as updates and notices in words. A RouteMaker
reviewer reads them, and what a closure shuts to bikes is routed around and drawn red on the map, from the start
of its first day to the end of its last, then drops out by itself. The first is Bonifant Street in Silver
Spring, Ramsey Avenue to Georgia Avenue.</li>""")() if common.PURPLE else ""
# v0.12.3 (#488): the parks' deer-management closures, shown as Check before you go notices.
DEER = (lambda: f"""
<li><strong>Deer-management closures</strong> are shown as a <strong>Check before you go</strong> notice,
never routed round. In Rock Creek Park, Bingham Drive, Sherrill Drive and three car-free stretches of
Beach Drive may be closed to bikes from 6:45 pm to 4 am, November 10 to March 31{c('deer_nps')}; the
2026-27 dates are taken to be the same and said as expected until the Park Service posts them.
Montgomery Parks closes its sharpshooting parks from sunset to sunrise, Monday to Friday nights, January
15 to March 31, and its firearms-hunt parks all day on each hunt date{c('deer_mcp')}. A notice shows only
when the route runs along at least 330 ft [100 m] of the closed roads or trails and the ride time
falls inside the window or up to an hour before it opens: as a marker on the route's map, in the PDF cue
sheet's warnings, in the Check before you go dialog at Start and in an AI assistant's answer.</li>""")() if common.V123 else ""
# v0.12.4: how places near cemeteries, memorials, bases and the like are routed (the owner, 2026-10-25:
# "Have a \"routing near sensitive areas\" part of the documentation that explains how we arrive at
# these conclusions").
FS = "sensitive"
OUTCOMES = [
    (["Closed", "bases, quarries, airfields, golf courses"], "Are bikes barred from all of it,", "or is access unclear?"),
    (["Walk in", "route to the edge, walk the last bit:", "memorials, Tidal Basin walks"], "Does the rule say", "walk your bike?"),
    (["Into, not through", "routed only to a point inside:", "cemeteries, the Zoo"], "Would riding across be", "disrespectful, or go", "past an entrance?"),
    (["Ridden through", "circle parks, Capitol grounds,", "the Mall grounds' walks"], None),
]
_sv = []
for i, (out, q1, *q2) in enumerate(OUTCOMES):
    y = 14 + i * 86
    _sv.append(box(440, y, 320, 66, out, "bxa" if i == 3 else "bx"))
    if q1:
        _sv.append(box(10, y + 4, 300, 58, [q1, *q2], bold_first=False, text_cls="t"))
        _sv.append(arrow(FS, 312, y + 33, 437, y + 33, label="Yes"))
        if i < 2:
            _sv.append(arrow(FS, 160, y + 63, 160, y + 89, label="No", lx=176, ly=y + 80))
        else:
            _sv.append(path_arrow(FS, f"M160,{y + 63} L160,{y + 119} L437,{y + 119}"))
            _sv.append(text(176, y + 80, "No", "ts"))
WHEN = ["When bikes are barred from all of it, or access is unclear.", "When the rule says walk your bike.",
        "When riding across would be disrespectful, or go past an entrance.", "Otherwise."]
NEX = ["Bases, quarries, airfields, golf courses", "Route to the edge, walk the last bit: memorials, Tidal Basin walks",
       "Routed only to a point inside: cemeteries, the Zoo", "Circle parks, Capitol grounds, the Mall grounds' walks"]
_nv = []
_ny = 8
for i, (out, q1, *q2) in enumerate(OUTCOMES):
    if i:
        _nv.append(arrow(FS + "-n", 160, _ny + 2, 160, _ny + 25, label="If not", lx=196, ly=_ny + 18))
        _ny += 28
    sb, h = nbox(10, _ny, 300, out[0], [WHEN[i], NEX[i]], "bxa" if i == 3 else "bx")
    _nv.append(sb)
    _ny += h
fig_sensitive = figure(
    FS, "Routing near sensitive areas",
    "Three questions in turn. Are bikes barred from all of it, or is access unclear? If so the place is closed: "
    "bases, quarries, airfields, golf courses. If not, does the rule say walk your bike? If so a route takes you to "
    "the edge and you walk the last bit: memorials, the Tidal Basin walks. If not, would riding across be "
    "disrespectful, or go past an entrance? If so the place is routed into but not through, only "
    "to a point inside: cemeteries, the Zoo. Otherwise it is ridden through: the circle parks, the Capitol "
    "grounds and the Mall grounds' walks.",
    770, 360, "\n".join(_sv),
    "Each place gets the first answer that fits. Where a rule is posted it decides; where none is, the call "
    "is RouteMaker's owner's.",
    narrow=(_ny + 8, "\n".join(_nv)),
)
# v0.12.4: the time a route shows, in one place (the owner, 2026-10-25: "Make sure this is accurately
# explained in documentation"; and "Those speeds aren't on flat though ... my measured speeds"). The
# grade factors are Valhalla 3.9.1's kGradeBasedSpeedFactor, worked on Default's 18 km/h.
TIME_TOC = '<li><a href="#route-time">How a route\'s time is worked out</a></li>\n' if common.V124 else ""
GRADE_SPEEDS = [(-10, 2.2), (-8, 2.0), (-5, 1.7), (-3, 1.4), (0, 1.0), (3, 0.85), (5, 0.75), (8, 0.55), (10, 0.5), (15, 0.3)]
def _grade_row(g, f):
    # The engine times each stretch at a whole number of km/h (bicyclecost.cc rounds).
    kmh = int(18 * f + 0.5)
    where = "Flat" if g == 0 else (f"{g}% up" if g > 0 else f"{-g}% down")
    where = {-10: "10% down or steeper", 15: "15% up or steeper"}.get(g, where)
    fs = f"{f:.2f}"
    return [where, fs[:-1] if fs.endswith("0") else fs, f"{kmh / 1.609344:.1f} mph [{kmh} km/h]"]
ROUTE_TIME = (lambda: f"""
<h2 id="route-time">How a route's time is worked out</h2>
<p>A route's time is the routing engine's time{c('valhalla')} for the ride type's pace, plus the waits at
its junctions. The pace in <a href="/about/ride-types.html#compare">Ride types compared</a> is a speed on
smooth, flat roads{c('bicyclecost')}, not an average for a ride: on Default, 11.2 mph [18 km/h]. A
whole ride averages slower.</p>
<p><strong>Grade.</strong> The engine multiplies the flat pace by a fixed factor for each stretch's
grade{c('bicyclecost')}: slower up, faster down. On Default:</p>
{table("Speed by grade on Default", ["Grade", "Factor", "Speed"], [_grade_row(g, f) for g, f in GRADE_SPEEDS], num_cols=(1, 2))}
<ul>
<li><strong>Surface.</strong> Rough surfaces are slower, by how much depending on the bike the ride type
asks the engine for{c('bicyclecost')}. Default's hybrid bike rides compacted gravel at 80% of its pace,
dirt at 60% and loose gravel at 40%. The cross bike of Group Ride, Trailmaxxing, Gravel and Mountain Goat
is as quick on compacted gravel and loses less on dirt (70%) and loose gravel (50%). Mountain Bike's
mountain bike keeps its full pace on compacted gravel, 90% on dirt and 75% on loose gravel. With Avoid
gravel on, the engine is asked for a road bike at the same pace, which is also slower on rough pavement
(90%) and on any gravel.</li>
<li><strong>Junctions.</strong> Each junction adds its wait: 4 seconds at a District stop sign
ridden as a yield, 8 at other stops, 15 at a signal and 12 to 30 waiting for a gap in a busier road
(<a href="#junctions">Junctions</a>).</li>
<li><strong>Gates.</strong> The engine adds a wait at a gate whose access isn't marked{c('valhalla')}:
30 seconds, 2 minutes on Group Ride, and 5 minutes on Cargo Bike and the bikeshare ride types.</li>
<li><strong>Walking.</strong> Where a way is marked walk your bike, the engine times it at walking
pace, 3.1 mph [5 km/h]{c('bicyclecost')}. Where Novice and Nervous suggests walking on the sidewalk past a
busy road, that stretch is timed at walking pace.</li>
<li><strong>Singletrack.</strong> Mountain Bike times singletrack at no more than 6.2 mph [10 km/h].</li>
<li><strong>Walkers.</strong> A park walk open to bikes is timed at no more than 8.1 mph [13 km/h].
Where our raters found walkers on a shared path, it is timed at no more than 10 mph [16 km/h] with
steady foot traffic and 6 mph [9.7 km/h] where walkers fill it (a tourist waterfront, a station
plaza). These are our own figures, not measured. A faster ride loses more time there, and that time
counts when routes are compared: the planner also looks for a way around such a path when your
speed is over its limit, and takes it only where it ranks better overall. Raters record the daytime
crowd; before 9 AM or after 9 PM on a weekday, and before 11 AM or after 9 PM on a weekend, each such
path counts as having few walkers, with no slowing, by your start time
where you set one, else now or the ride time you chose. Those hours are our own guess, not measured.
Walkers don't change a path's traffic stress or its color on the map.</li>
</ul>
<p>You can't set your own speed. Cargo Bike's Electric assist switch times the trip at 11.2 mph
[18 km/h]; on Bikeshare, choosing an e-bike times it at 12.4 mph [20 km/h]. Your weight in Settings and
the Hills slider change which route is chosen, never the time shown: the climbing time in
<a href="#hills">Hills</a> is used only to compare routes. On a ride, the time to go starts from this,
with each climb and junction wait counted where it is along the route, and then follows your own pace (<a href="/about/using.html#ride">On the ride screen</a>).</p>
""")() if common.V124 else ""
HILLS_TIME_NOTE = (""" This climbing time is used only to choose between routes. The time a route
shows on a climb is the engine's (<a href="#route-time">How a route's time is worked out</a>).""" if common.V124 else "")
SENS_TOC = '<li><a href="#sensitive-areas">Routing near sensitive areas</a></li>\n' if common.V124 else ""
SENSITIVE = (lambda: f"""
<h2 id="sensitive-areas">Routing near sensitive areas</h2>
<p>Some places can be reached by bike but should not be ridden across. RouteMaker sorts them four ways:
<strong>closed</strong> where bikes are barred from all of it or access is unclear; <strong>walk in</strong> where the
rule is to walk your bike; <strong>into, not through</strong> where riding across would be disrespectful
or riders should go no further than an entrance; and <strong>ridden through</strong> where the land manager allows riding,
or posts no rule against it and riding there is common.</p>
{fig_sensitive}
<h3>Closed</h3>
<p>Where bike access is unclear, RouteMaker takes the way as closed. Every road and path on a military
base or a secured federal compound, such as Joint Base Anacostia-Bolling, the Pentagon or the Secret Service's
training center, is closed and
left off the map. Numbered public roads through a base stay open, such as US 1 through Fort Belvoir and
MD 198 at Fort Meade, as do ways signed for bikes and the Pentagon's public streets and walkways.
Quarries, landfills and the service roads of industrial sites close the same way, and from the next map
update so do an airport's airfield roads; public streets and the trails past them stay open. On a golf
course the cart paths, walkways and drives close; public streets and their sidewalks,
numbered roads, bike routes and named trails through the course stay open.</p>
<h3>Walk in</h3>
<p>The National Mall's rules have riders walk their bikes through the memorials and along the Tidal
Basin walks, bar bikes from the steps, colonnades and chambers of the DC War Memorial, the Lincoln and
Jefferson Memorials and the Washington Monument, and ask that bikes be parked in each memorial's
racks{c('namacomp')}. So a route takes you to a memorial by its paths and you walk in. From the next map
update, the Washington Monument's plaza, the Vietnam Veterans Memorial wall, the Three Soldiers, the
Vietnam Women's Memorial, the 56 Signers' island, a band along the Tidal Basin's shore and any walk that
runs into one of them stay closed, while the paths that only lead to them open.</p>
<p>Where the start or destination you put can't be ridden to the door, as at the Martin Luther King Jr.
and Franklin Delano Roosevelt memorials, the ride starts or ends as near as it can, and when that is
200 ft to half a mile [60 to 800 m] away the walk is drawn on the map beside the route.</p>
<h3>Into, not through</h3>
<p>Roads and paths inside a cemetery, such as Arlington National, Congressional or Rock Creek Cemetery,
are left off the map and used only by a route that starts or ends inside it. Many could be ridden, but
RouteMaker's owner decided against encouraging a cut-through, as disrespectful; this is the owner's
decision, not a cemetery's posted rule. A trail signed for bikes keeps its place, and a trail that runs
along a cemetery outside its grounds is not affected.</p>
<p>Nothing routes through the National Zoo. The streets along its edge, the Rock Creek Trail's edge
pieces and the Zoo Loop Trail stay open, and a route to the Zoo ends at its bike racks by a short spur
from the Harvard Street NW entrance that no route passes over. This too is the owner's decision.</p>
<h3>Ridden through</h3>
<p>Paths in DC's circle parks, such as Dupont and Logan, are open: no rule clearly bars bikes, and
riding there is common. The walks, paths and plazas on the US Capitol grounds are open as the Capitol
Police Board's rules allow{c('capitolregs')}, and so do the walks on the Washington Monument grounds and
in Constitution Gardens: the National Mall's rules allow bikes on sidewalks
beside roads and on multi-use trails, and name no ban on the grounds' other walks{c('namacomp')}, so
opening them is the owner's call. <a href="/about/stress.html#special">Stress ratings</a> has the full list of DC
park paths.</p>
""")() if common.V124 else ""
body = f"""
<p class="lead">RouteMaker turns the stress ratings into a route by giving every stretch of road, every
junction and every closure a cost, then finding the route that costs least for the ride type you chose.
This page lists those costs and how each ride type changes them. How a road gets its level is on
<a href="/about/stress.html">Stress ratings</a>.</p>

{glance.panel(glance.routing(), '''<ul>
<li>Every stretch costs its length times its level's cost, in calm miles: a mile of quiet street counts as 1.</li>
<li>Busy junctions cost extra, so a quiet street that crosses a highway at a stop sign is not treated as quiet.</li>
<li>Your ride type and the traffic slider set the costs; they never change a road's rating.</li>
<li>Real closures move a route. DC's planned-work permits never do.</li>
</ul>''', _PANEL_MORE)}

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#engine">The routing engine</a></li>
{TIME_TOC}<li><a href="#costs">What each level costs</a></li>
<li><a href="#penalties">Everything a route pays for</a></li>
<li><a href="#junctions">Junctions</a></li>
<li><a href="#hills">Hills</a></li>
<li><a href="#ride-types">How a ride type changes the costs</a></li>
<li><a href="#example">A worked example</a></li>
<li><a href="#closures">Closures</a></li>
{SENS_TOC}<li><a href="#riding">While you ride</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="engine">The routing engine</h2>
<p>The routing engine is Valhalla{c('valhalla')}, an open source router. RouteMaker builds its own
copy of Valhalla's road graph each week with the stress levels written in, then tunes Valhalla's bike
costing for each ride type. On top of that sits RouteMaker's own search, which asks Valhalla for
alternatives, excludes busy stretches and bad crossings, and asks again, up to five rounds.</p>
{ROUTE_TIME}
<h2 id="costs">What each level costs</h2>
<p>A route is chosen by adding up the cost of every stretch it rides, in <strong>calm miles</strong>. A
mile of quiet street counts as 1. A busier stretch costs more, as if it were longer. On the Default ride
type a mile of LTS 3 costs about 2.9 to 5.8 calm miles and a mile of LTS 4 about 13 to 16; faster and
wider roads of the same level cost more.</p>
{fig_costs}
<p>The traffic slider sets how much more. The ride type sets where the slider starts:</p>
{K["fig_slider"]}

<h2 id="penalties">Everything a route pays for</h2>
<p>A route pays for every stretch by its stress level, every junction it crosses, each entry onto an Avoid road, cobblestones and rails (from the next map update), repeated roads, hills, surface and turns. All of it is counted in calm miles.</p>
<ul>
<li><strong>Each stretch</strong>, by its stress level: the calm-mile costs above. Faster and wider
roads of the same level cost more. A half step costs halfway between its two levels.</li>
<li><strong>Each junction</strong>, by what you cross or turn across and what controls it: see
<a href="#junctions">Junctions</a>.</li>
<li><strong>Each entry onto an Avoid road</strong>: about 2.5 calm miles [4 km] more.</li>
<li><strong>Cobblestones and rails in the road</strong>, from the next map update, such as Georgetown's
O and P Streets NW or the streetcar tracks on H Street NE: priced as heavily as a very busy road, so a route uses one only when the
way round is as bad. Not on Mass Ride, and not on paths. See
<a href="/about/stress.html#hazards">Cobblestones and rails</a>.</li>
<li><strong>Riding the same road twice</strong>: a repeated stretch counts 1.5 times, but never at the
price of more busy road.</li>
<li><strong>Hills</strong>, by the Hills slider (see <a href="#hills">Hills</a>), and <strong>surface</strong>, by the ride type: rough DC
pavement{c('pci')} costs a little more, and each ride type has its own view of gravel and trails.</li>
<li><strong>Turns</strong>: each change of street costs time, 5 seconds on Default and 30 on Group Ride.</li>
<li><strong>Stops and signals</strong>: the time a rider loses at each junction they give way at or wait
at, counted as that much quiet riding: see <a href="#junction-time">Time lost at junctions</a>.</li>
<li><strong>Closures</strong>: see <a href="#closures">Closures</a>.</li>
<li><strong>Exposure to busy roads</strong>, above 80 on the slider: a second search weighs each
route's riding on LTS 3, LTS 4 and Avoid, and accepts a longer route for less of it, up to a limit.
<a href="/about/ride-types.html#costs">Ride types</a> shows how heavily each ride type counts it.</li>
</ul>
<p>None of these change a road's rating: they change only what a route through it costs.</p>

<h2 id="junctions">Junctions</h2>
<p>Crossing or turning onto a busy road is often the most stressful part of a ride, so junctions have a
cost of their own, measured in calm miles: the extra distance of quiet street a junction is worth.
Quiet streets meeting quiet streets cost almost nothing.</p>
{K["fig_junction"]}
<p>Junctions costing at least 800 ft [244 m] are marked orange in the route description, and
those costing at least 3,100 ft [945 m] are marked red. Each warning describes the road, the
movement and the control in words.</p>
{GIVE_WAY_LANES()}<p>The control at a junction (a signal, a stop sign or none) comes from OpenStreetMap{c('osm')}. From
the next map update, the traffic signal lists of the District, Maryland's State Highway
Administration and Alexandria fill the gaps: a junction where the agency lists a signal and
OpenStreetMap maps none is treated as signalled. Virginia's DOT list, a snapshot from October 2023, is
used only for comparison and never marks a junction.</p>
<p>Some junctions OpenStreetMap maps with a signal really have a flashing light. Where Maryland's State
Highway Administration lists one as a warning beacon or an intersection control beacon (it lists
about 900 beacons), or RouteMaker's owner has marked it, the junction is not treated as signalled, and the route
description says "flashing light, not a signal". Between roads of similar stress the light is taken
as flashing red both ways, an all-way stop. Where a quieter road crosses a busier one, the busier road
keeps going, and crossing it is priced as stopping and waiting for a gap (see
<a href="#junction-time">Time lost at junctions</a>).</p>
<h3 id="junction-time">Time lost at junctions</h3>
<p>The routing engine times a junction at about a second, whatever controls it, so a route through a
grid of stop signs used to be timed as quick as a trail of the same length. From version 0.10.0, route
times and the choice between routes also count the time a rider loses at each junction on the
route:</p>
{table(
    "Time lost at a junction",
    ["At the junction", "Time added"],
    [
        ["A traffic signal", "15 seconds, an average wait plus half a stop; inferred"],
        ["Giving way to a neighborhood street: crossing one as busy as yours, turning onto one, or coming off a path", "8 seconds, one stop and back up to speed" + c("fajans")],
        ["The same in the District", "4 seconds: DC lets a rider take a stop sign as a yield" + c("dcyield") + ", so it is a slow-and-roll; inferred"],
        ["Giving way to a busier road that does not stop", "12, 20 or 30 seconds, waiting for a gap, by how busy the road is" + c("hcm") + "; inferred"],
        ["You are on the busier road, turn off onto a quieter street, or only pass driveways, alleys and side streets", "Nothing"],
    ],
)}
{MEDIAN_UTURN}<p>Junctions a few yards apart, such as the two halves of a divided road, count once, at the dearest.
A flashing light is priced by who gives way, not as a signal, so crossing a busier road at one costs the
wait for a gap, 12, 20 or 30 seconds by how busy that road is, rather than the 15 seconds of a signal. This is time, not
stress: a junction's cost for traffic is still the one above. The same time is shown in the route's time and
counted in the route search as that much quiet riding, so of two equally calm routes about the same
length, the one with fewer stops is preferred.</p>

{hills_section()}
<h2 id="ride-types">How a ride type changes the costs</h2>
<p>Choosing a ride type changes these numbers, not the ratings. It sets where the traffic slider
starts, how much each level costs per mile, how fast you are assumed to ride, how hills and surfaces
count, and for some types which ways are left out{c('presets')}. Novice and Nervous reads every road and
junction one level busier. Fast, at the other end of the slider, prices a mile of LTS 4 at only about
2.1 to 2.3 calm miles against Default's 13 to 16, so where a shorter way runs on busy roads, Fast takes it
and Default does not. <a href="/about/ride-types.html">Ride types</a> has every ride type, and three of
them work quite differently: <a href="/about/mass-ride.html">Mass Ride</a> and
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</p>

<h2 id="example">A worked example</h2>
<p>A short busy block can outweigh a shorter route. From Dupont Circle to Nationals Park, a route of
4.4 mi [7.0 km] starts with one LTS 4 block, so both Default and Trailmaxxing take a calmer route of
4.7 mi [7.5 km] instead.</p>
{K["fig_example"]}
{K["example_table"]}
<ul>
<li><strong>The block.</strong> The shorter route starts down 18th Street NW from Massachusetts Avenue
to N Street: about 400 ft [120 m] of three-lane road with no bike lane, which DDOT rates
LTS 4{c('ddot')}. RouteMaker keeps the agency's rating, since an agency's data outranks the formula and a
rating is lowered only with a clear reason.</li>
<li><strong>What it costs.</strong> In the routing engine's own cost, that one block counts for about
1,000 seconds of riding, under Default's costs and Trailmaxxing's alike. That is far more than the shorter
route saves, so the longer route wins. Nothing else on the shorter route, such as its gates, bollards or
short path links, costs much.</li>
<li><strong>Not calmer elsewhere either.</strong> Past that block, the shorter route has more LTS 3
than the longer one: 7.1% of the way against 5.5%.</li>
<li><strong>The lesson.</strong> The cheapest route is not always the shortest: one short stretch on a
busy road can be worth a detour of a third of a mile [half a kilometer] or more.</li>
</ul>

<h2 id="closures">Closures</h2>
<p>Only Maryland and Virginia publish work-zone feeds in the national Work Zone Data Exchange
format{c('wzdx')}: dated, mapped closures in force, with whether bikes can pass. The District publishes
no such feed. What it has instead is a mix: police traffic advisories and AlertDC emergency
closures{c('dcalerts')}, which name streets in words and are matched to the map;{DDOT_MIX} DDOT's TOPS permits{c('tops')},
which say a street may be occupied some time in the coming month, not that it is closed now; and
National Park Service alerts for the parks. So a closure in the District is usually known from an
advisory or a reviewer, not from an official work-zone record, and planned roadwork in the District
can be missing until someone reports it. Virginia's feed also needs an access key, so it is read only
where one is set up.</p>
{K["fig_closures"]}
<ul>
<li><strong>State work zones</strong> from Maryland's and Virginia's feeds{c('wzdx')}: a road closed to
bikes is left out; a closure that does not mention bikes costs about 10 minutes and gets a warning;
lane and shoulder work cost a little.{WZ_PLACE}</li>{MD_CLOSURES}
<li><strong>Police and city alerts</strong> (MPD traffic advisories and AlertDC){c('dcalerts')} are
matched to the streets they name and routed around.</li>{DDOT_ADV}{PURPLE_ADV}
<li><strong>Reviewed closures</strong>, entered or confirmed by a RouteMaker reviewer, are routed
around and credited to the site their source link names, or to the reviewer without one. Saved routes get an alert when one affects them.</li>
<li><strong>Road closed</strong> in a ride marks the road ahead closed for that ride only. Where a
route detours round a closure, the standard way is shown too, and you are followed on whichever you
take.{ROAD_CLOSED_DIRT}</li>
{CLOSURES_MAP}<li><strong>DDOT TOPS permits</strong>{c('tops')} are permission to occupy a street some time in the
coming month. They never move a route, in Go, Plan or anywhere else, and they raise no warnings. Plan
has a {PERMITS_LAYER}, off by default, for anyone who wants to look.</li>{PLANNED_WORK}
<li><strong>National Park Service alerts</strong>{c('dcalerts')} are park-wide notices, shown as a note
on a route through the park, never as closures.</li>{DEER}
</ul>
{SENSITIVE}
<h2 id="riding">While you ride</h2>
<ul>
<li><strong>Cues.</strong> The first cue comes about 27 seconds before a turn, the second about 10
seconds before, and "now" at the turn.{HARD_LEFT} Cues say only the turn and the street.{FAR_SIDE}{JOG} You choose screen
reader, RouteMaker's voice, both or neither.</li>
<li><strong>Off route.</strong> You are off route when you are more than 100 ft [30 m] from the line
{OFF_ROUTE_TAIL}</li>
<li><strong>Re-routing</strong> plans on from where you are, in the direction you are heading, and on a busy road
turns you round only at a traffic signal ahead, within half a mile [800 m], or where there is no way ahead. Turn off the route and the new one goes on from the street you took, not back round the block, unless that saves
about half a mile [800 m].</li>
<li><strong>A U-turn you keep riding past.</strong> After two "Make a U-turn" re-routes in a row that you
ride on past, the third keeps your way: "New route found. Keep going ahead." If there is no way ahead, it
says "No route found ahead. Make a U-turn." once and leaves that route up, then checks quietly about once
a minute for a way ahead and speaks only if it finds one. Turning round as asked, or
a re-route without a U-turn, starts the count again.</li>
<li><strong>Stops.</strong> Tapping a food, sight, repair or water stop, or a lettered stop, opens a card
with what is there, whether it is open now (where its mapped hours can be read), how far it is or the
detour, and a Website link when one is mapped. A tap never changes the route: only Route here or Add as
stop does. Stops come from OpenStreetMap, so check a repair stand works before you count on it.</li>
{WEATHER_HOW() if common.V121 else ""}<li><strong>End of a ride.</strong> When you end a ride you see its summary: distance, moving time,
average speed, total time, climbing, an elevation chart, and the share of the ride on each traffic
stress level. Done clears Go for your next trip; in Plan the plan stays so you can adjust it. Undo picks
the ride back up, keeping the figures recorded so far. Nothing about the ride is saved or sent.</li>
<li><strong>Where the summary's figures come from.</strong> Distance and times come from the ride's own
GPS readings; wander under 25 ft [8 m] and impossible jumps are ignored. Climbing, elevation and stress
come from the planned route, along the parts you actually rode on it, so a detour adds distance but no
climbing.</li>
</ul>
{K["fig_uturn"]}
"""

body, refs = R.finish(body)
html = page(
    "routing", "Routing",
    "How RouteMaker turns stress ratings into a route: what each level, junction and closure costs, and how each ride type changes it.",
    body, refs,
)
