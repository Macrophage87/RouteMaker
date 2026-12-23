"""Mass Ride: how RouteMaker plans for a large group that takes the lane.
"""

from common import VERSION, Refs, page
from figures import mass_ride as fig

REFS = Refs([
    "rm_whitepaper",
    "rm_flow_calibration",
    "rm_dcbp_counts",
    "rm_flow_code",
    "rm_mass_charts",
    "rm_presets",
    "ddot_roadway_block",
    "osm",
    "usgs_3dep",
    "nacto_lane_width",
    "nchrp766",
    "guo2021",
    "guo2024",
    "wierbos2019",
    "kaths2025",
    "buch_greibe2014",
    "seriani2015",
    "yuan2019",
    "fhwa98108",
    "gavriilidou2019",
    "trenchard2012",
    "mcdowell2009",
    "auscycling2025",
    "parkin2010",
    "attalla2015",
    "cfr36_796",
])
c = REFS.c


INTRO = f"""
<p class="lead">Mass Ride plans for a big group ride, such as a Critical Mass or a DC Bike Party. A group of
hundreds takes a whole lane, so the question is not how stressful a road is, but how many riders it carries each
minute and how long the group holds each crossing.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_MASS}
<ul>
<li>A mass ride is a queueing problem, not a traffic-stress problem. The narrowest point and the
number of crossings to hold decide how it goes.</li>
<li>The headline figure is a road's <strong>carrying capacity</strong>: how many riders it carries each
minute, about 100 for each 11 ft [3.35 m] lane.</li>
<li>Only the ride's own side of a two-way street counts. Parked cars and door zones do not.</li>
<li>Three charts follow the route: riders per minute, corker load and elevation.</li>
<li>During a ride, the app can also chart riders per minute and corkers for the next 2 mi
[3.2 km] (<a href="/about/using.html#ride">Ride</a>).</li>
<li>Inside DC only: DC's Roadway Block is the only dataset with measured lane widths.</li>
<li>The evidence is thin. No study of a real mass ride was found. The model rests on our video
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
<li><a href="#video">Our video counts</a></li>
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

"""

FOR = """<h2 id="for">What Mass Ride is for</h2>
<p>Mass Ride is for rides of about 100 to 2,000 people at a slow, social pace, such as Critical Mass and DC Bike
Party. The group stays together. Volunteers called <strong>corkers</strong> hold cross traffic at busy junctions
until the last rider has passed.</p>
<p>If the light is red when the front arrives, the ride usually stops. Once the front goes through on green, the
whole group follows, even after the light changes.</p>
<p>Every other ride type asks how stressful each road is for one rider in traffic: the
<a href="/about/stress.html">Level of Traffic Stress</a> (LTS). A big group fills the lane, so drivers
wait behind it. What matters instead is capacity, pinch points, busy crossings, corkers and hills.</p>
<p>Mass Ride works inside DC only. Carrying capacity is built from each lane's width, and DC's Roadway
Block data is the only dataset here with measured lane widths, so a Mass Ride's start, stops and end must be in
the District. For a point outside it, RouteMaker offers one tap to switch to <strong>Group Ride</strong> with trails
off, with the same points. The laws for a ride that takes the roadway also differ from one jurisdiction to the
next. A re-plan during a ride is never refused, so a ride that drifts over the line can still route back.</p>
<p>A route between points in DC is chosen to leave the District as little as it can; where it still crosses the
line, the route list says "Outside DC: no figures yet". For a short summary beside the other
ride types, see <a href="/about/ride-types.html#group">Group ride types</a>.</p>

"""

PAPER = f"""<h2 id="paper">What our research found</h2>
<p>Mass Ride is built on RouteMaker's own white paper, <em>Group Riding Flow and Mass Ride Planning</em> (October
2026) {c("rm_whitepaper")}. The paper is not published, so it cannot be linked. Its figures, checked against published studies,
are in a file you can read {c("rm_flow_calibration")}.</p>
<ul>
<li>A mass ride is governed by the narrowest point on the route and the number of crossings the group
must hold, not by the stress of single streets.</li>
<li>Controlled experiments give a capacity for narrow paths and a drop in capacity once a queue forms {c("wierbos2019")}, and a
range of densities where flow holds steady {c("guo2021")}.</li>
<li>Arithmetic on relaxed group spacing gives roughly 50 to 120 riders a minute per 11 ft [3.4 m] lane at
6 to 8 mph.</li>
<li>Our video counts of DC rides show more riders a minute, and tighter packing, than that
relaxed spacing {c("rm_dcbp_counts")}. They are indicative only.</li>
<li>No peer-reviewed study of corking, group cohesion or how fast a mass ride clears a crossing was found.
The only published marshal ratio is one leader per 29 riders, the leader included {c("auscycling2025")}.</li>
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

"""

# The numbers fig-formula draws, held to the code by tests/test_about_figures_match_code.py.
# The flow formula's factors and its one-lane result (`routemaker.flow`), and riders a minute a foot.
FORMULA_DRAWN = {"utilisation": 0.7, "density_per_m2": 0.37, "pace_ms": 1.9, "lane_ft": 11, "lane_rpm": 100,
                 "rpm_per_ft": 9.0}

FLOW = f"""<h2 id="flow">Flow capacity</h2><p>A road's carrying capacity is how many riders pass a point each minute. A lane 11 ft [3.35 m] wide carries
about 100 riders a minute; two lanes about 200.</p><figure id="fig-formula" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 820 220" role="img" aria-labelledby="fig-formula-t fig-formula-d" focusable="false" style="min-width:590px">
<title id="fig-formula-t">How RouteMaker works out riders per minute</title>
<desc id="fig-formula-d">A pipeline of six steps. Start with the usable width, for example one 11 foot (3.35 meter) lane. Multiply by 0.7, because a pack bunches and uses about 7.7 feet of it. Multiply by the density, one rider per 29 square feet (0.37 per square meter). Multiply by the pace, 4.3 mph (1.9 meters a second). Multiply by 60 seconds. The result is about 100 riders a minute for one lane. The route chart then multiplies by a hill factor between 30% and 100%; the map shows the flat figure.</desc>
<defs><marker id="ah-formula" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="30" width="118" height="74" rx="6"/>
<text class="tb" x="69.0" y="55.5" text-anchor="middle">Usable width</text>
<text class="ts" x="69.0" y="71.5" text-anchor="middle">one 11 ft lane</text>
<text class="ts" x="69.0" y="87.5" text-anchor="middle">[3.35 m]</text>
<rect class="bx" x="144" y="30" width="118" height="74" rx="6"/>
<text class="tb" x="203.0" y="55.5" text-anchor="middle">× 0.7 used</text>
<text class="ts" x="203.0" y="71.5" text-anchor="middle">a pack bunches</text>
<text class="ts" x="203.0" y="87.5" text-anchor="middle">7.7 ft [2.35 m]</text>
<path class="ar" d="M129,67 L143,67" marker-end="url(#ah-formula)"/>
<rect class="bx" x="278" y="30" width="118" height="74" rx="6"/>
<text class="tb" x="337.0" y="55.5" text-anchor="middle">× density</text>
<text class="ts" x="337.0" y="71.5" text-anchor="middle">1 rider per 29 ft²</text>
<text class="ts" x="337.0" y="87.5" text-anchor="middle">[0.37 per m²]</text>
<path class="ar" d="M263,67 L277,67" marker-end="url(#ah-formula)"/>
<rect class="bx" x="412" y="30" width="118" height="74" rx="6"/>
<text class="tb" x="471.0" y="55.5" text-anchor="middle">× pace</text>
<text class="ts" x="471.0" y="71.5" text-anchor="middle">4.3 mph</text>
<text class="ts" x="471.0" y="87.5" text-anchor="middle">[1.9 m/s]</text>
<path class="ar" d="M397,67 L411,67" marker-end="url(#ah-formula)"/>
<rect class="bx" x="546" y="30" width="118" height="74" rx="6"/>
<text class="tb" x="605.0" y="55.5" text-anchor="middle">× 60</text>
<text class="ts" x="605.0" y="71.5" text-anchor="middle">seconds</text>
<text class="ts" x="605.0" y="87.5" text-anchor="middle">in a minute</text>
<path class="ar" d="M531,67 L545,67" marker-end="url(#ah-formula)"/>
<rect class="bxa" x="680" y="30" width="118" height="74" rx="6"/>
<text class="tb" x="739.0" y="55.5" text-anchor="middle">Riders a minute</text>
<text class="ts" x="739.0" y="71.5" text-anchor="middle">about 100</text>
<text class="ts" x="739.0" y="87.5" text-anchor="middle">for one lane</text>
<path class="ar" d="M665,67 L679,67" marker-end="url(#ah-formula)"/>
<path class="ar" d="M739.0,104 L739.0,146" marker-end="url(#ah-formula)"/>
<rect class="bx" x="640" y="148" width="158" height="60" rx="6"/>
<text class="tb" x="719.0" y="166.5" text-anchor="middle">× hill factor</text>
<text class="ts" x="719.0" y="182.5" text-anchor="middle">30% to 100%</text>
<text class="ts" x="719.0" y="198.5" text-anchor="middle">route chart only</text>
<rect class="bx" x="10" y="148" width="520" height="60" rx="6"/>
<text class="ts" x="270.0" y="174.5" text-anchor="middle">The map shows the flat figure. The route&#x27;s riders chart adds the hills.</text>
<text class="ts" x="270.0" y="190.5" text-anchor="middle">One 11 ft [3.35 m] lane: 3.35 × 0.7 × 0.37 × 1.9 × 60 = 98.9, about 100.</text>
<text class="tb" x="10" y="20" text-anchor="start">Riders a minute = usable width × 0.7 × density × pace × 60</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 818" role="img" aria-labelledby="fig-formula-n-t fig-formula-n-d" focusable="false">
<title id="fig-formula-n-t">How RouteMaker works out riders per minute</title>
<desc id="fig-formula-n-d">A pipeline of six steps. Start with the usable width, for example one 11 foot (3.35 meter) lane. Multiply by 0.7, because a pack bunches and uses about 7.7 feet of it. Multiply by the density, one rider per 29 square feet (0.37 per square meter). Multiply by the pace, 4.3 mph (1.9 meters a second). Multiply by 60 seconds. The result is about 100 riders a minute for one lane. The route chart then multiplies by a hill factor between 30% and 100%; the map shows the flat figure.</desc>
<defs><marker id="ah-formula-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="20" text-anchor="start">Riders a minute = usable width</text>
<text class="tb" x="10" y="40" text-anchor="start">× 0.7 × density × pace × 60</text>
<rect class="bx" x="40" y="56" width="240" height="72" rx="6"/>
<text class="tb" x="160.0" y="77.5" text-anchor="middle">Usable width</text>
<text class="ts" x="160.0" y="97.5" text-anchor="middle">one 11 ft lane</text>
<text class="ts" x="160.0" y="117.5" text-anchor="middle">[3.35 m]</text>
<path class="ar" d="M160,130 L160,146" marker-end="url(#ah-formula-n)"/>
<rect class="bx" x="40" y="148" width="240" height="72" rx="6"/>
<text class="tb" x="160.0" y="169.5" text-anchor="middle">× 0.7 used</text>
<text class="ts" x="160.0" y="189.5" text-anchor="middle">a pack bunches</text>
<text class="ts" x="160.0" y="209.5" text-anchor="middle">7.7 ft [2.35 m]</text>
<path class="ar" d="M160,222 L160,238" marker-end="url(#ah-formula-n)"/>
<rect class="bx" x="40" y="240" width="240" height="72" rx="6"/>
<text class="tb" x="160.0" y="261.5" text-anchor="middle">× density</text>
<text class="ts" x="160.0" y="281.5" text-anchor="middle">1 rider per 29 ft²</text>
<text class="ts" x="160.0" y="301.5" text-anchor="middle">[0.37 per m²]</text>
<path class="ar" d="M160,314 L160,330" marker-end="url(#ah-formula-n)"/>
<rect class="bx" x="40" y="332" width="240" height="72" rx="6"/>
<text class="tb" x="160.0" y="353.5" text-anchor="middle">× pace</text>
<text class="ts" x="160.0" y="373.5" text-anchor="middle">4.3 mph</text>
<text class="ts" x="160.0" y="393.5" text-anchor="middle">[1.9 m/s]</text>
<path class="ar" d="M160,406 L160,422" marker-end="url(#ah-formula-n)"/>
<rect class="bx" x="40" y="424" width="240" height="72" rx="6"/>
<text class="tb" x="160.0" y="445.5" text-anchor="middle">× 60</text>
<text class="ts" x="160.0" y="465.5" text-anchor="middle">seconds</text>
<text class="ts" x="160.0" y="485.5" text-anchor="middle">in a minute</text>
<path class="ar" d="M160,498 L160,514" marker-end="url(#ah-formula-n)"/>
<rect class="bxa" x="40" y="516" width="240" height="72" rx="6"/>
<text class="tb" x="160.0" y="537.5" text-anchor="middle">Riders a minute</text>
<text class="ts" x="160.0" y="557.5" text-anchor="middle">about 100</text>
<text class="ts" x="160.0" y="577.5" text-anchor="middle">for one lane</text>
<path class="ar" d="M160,590 L160,606" marker-end="url(#ah-formula-n)"/>
<rect class="bx" x="40" y="608" width="240" height="72" rx="6"/>
<text class="tb" x="160.0" y="629.5" text-anchor="middle">× hill factor</text>
<text class="ts" x="160.0" y="649.5" text-anchor="middle">30% to 100%</text>
<text class="ts" x="160.0" y="669.5" text-anchor="middle">route chart only</text>
<rect class="bx" x="10" y="694" width="300" height="116" rx="6"/>
<text class="ts" x="160.0" y="717.5" text-anchor="middle">The map shows the flat figure.</text>
<text class="ts" x="160.0" y="737.5" text-anchor="middle">The route&#x27;s riders chart adds the hills.</text>
<text class="ts" x="160.0" y="757.5" text-anchor="middle">One 11 ft [3.35 m] lane:</text>
<text class="ts" x="160.0" y="777.5" text-anchor="middle">3.35 × 0.7 × 0.37 × 1.9 × 60</text>
<text class="ts" x="160.0" y="797.5" text-anchor="middle">= 98.9, about 100.</text>
</svg>
</div>
<figcaption>Each 3.3 ft [1 m] of usable width adds about 30 riders a minute: 9.0 per foot [29.5 per meter]. {c("rm_flow_code")}</figcaption>
</figure>
<h3>What the paper found</h3>
<ul>
<li>On narrow paths, 1.6 to 4.9 ft [0.5 to 1.5 m] wide, free-flow capacity is about 0.475 + 1.11 × width
(in meters) riders a second. Once a queue forms, capacity drops by about 0.45 riders a second, about 27 a
minute (PRIMARY) {c("wierbos2019")}. The formula should not be stretched to wider roads without a check.</li>
<li>On a 10 ft [3 m] wide track, flow stays roughly level between one rider per 63 ft² and one per 22 ft²
[0.17 to 0.50 per m²] as riders form extra side-by-side lines. Looser is free flow; denser brings
stop-and-go waves {c("guo2021")}.</li>
<li>An often-quoted jam density of one rider per 15 ft² [0.7 per m²] and a speed of 11.8 mph [19 km/h]
were design assumptions of an experiment, not results {c("gavriilidou2019")}. Riders on the wide track went
at most about 9.3 mph [15 km/h] {c("guo2021")}. Both are faster than a social mass ride.</li>
<li>At 6 to 8 mph and a relaxed spacing of one rider per 63 to 108 ft² [0.10 to 0.17 per m²], the paper
works out the figures below (DERIVED). It suggests about 90 a minute per lane as a central value.</li>
</ul>
<div class="table-wrap" tabindex="0" role="region" aria-label="The white paper&#x27;s derived throughput by roadway, riders a minute (DERIVED, not measured on mass rides)">
<table>
<caption>The white paper's derived throughput by roadway, riders a minute (DERIVED, not measured on mass rides)</caption>
<thead><tr><th scope="col">Roadway</th><th scope="col">Width</th><th scope="col">At 6 mph [9.7 km/h]</th><th scope="col">At 8 mph [12.9 km/h]</th></tr></thead>
<tbody>
<tr><th scope="row">One travel lane</th><td>11 ft [3.35 m]</td><td>54 to 92</td><td>72 to 122</td></tr>
<tr><th scope="row">Two travel lanes</th><td>22 ft [6.7 m]</td><td>108 to 183</td><td>144 to 245</td></tr>
<tr><th scope="row">Wide trail</th><td>10 ft [3.0 m]</td><td>48 to 82</td><td>64 to 110</td></tr>
<tr><th scope="row">Pinch: sidepath, bridge sidewalk</th><td>5 ft [1.5 m]</td><td>24 to 41 relaxed; ceiling 109 to 128 once bunched</td><td>32 to 55 relaxed; same ceiling</td></tr>
</tbody>
</table>
</div>
<h3>What the app does</h3>
<p>RouteMaker's figure is the flow of a bunched pack, as we measured it on video at a turn. That
is the state that limits a ride: at a pinch, a turn or a signal queue. In words:</p>
<p><strong>riders a minute = usable width × 0.7 × density × pace × 60</strong></p>
<ul>
<li><strong>Usable width:</strong> the road the ride has in its own direction (see
<a href="#width">Usable width</a>).</li>
<li><strong>0.7:</strong> a pack bunches toward part of the road. It does not fill it edge to edge.</li>
<li><strong>Density:</strong> one rider per 29 ft² [2.7 m², 0.37 riders per m²].</li>
<li><strong>Pace:</strong> 4.3 mph [1.9 m/s].</li>
</ul>

<p>The same riders pass each second whether the group is bunched or spread out. So on a straight at the
cruising pace of 6 to 8 mph the group just spreads out, to about one rider per 48 ft² [4.5 m²] at 7 mph.
The road is judged by what its pinches let through {c("rm_flow_code")}. A road with two 11 ft lanes in the ride's
direction carries about 200 riders a minute; one lane, about 100. The app's 100 sits inside the paper's 50
to 120, a little above its central 90. The app takes no separate capacity drop at a queue, because its
figure already describes the bunched state {c("rm_flow_calibration")}.</p>

"""

# The numbers fig-length draws, held to the code by tests/test_about_figures_match_code.py.
# (riders, 11 ft lanes) -> group length at the 7 mph cruise (`flow.group_length_m`): feet and
# meters at 500 riders, miles at 2,000.
LENGTH_FT_M = {(500, 2): (1560, 475), (500, 1): (3110, 949)}
LENGTH_MI = {(2000, 2): 1.18, (2000, 1): 2.36}

LENGTH = f"""<h2 id="length">Density and group length</h2><p>A bigger group, or a narrower road, makes a longer group, and a longer group holds each crossing longer. On two
lanes, 500 riders are about 1,560 ft [475 m] long.</p><figure id="fig-length" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 360" role="img" aria-labelledby="fig-length-t fig-length-d" focusable="false" style="min-width:576px">
<title id="fig-length-t">How long the group is, by ride size</title>
<desc id="fig-length-d">A line chart drawn to scale. Riders from 0 to 2,000 across, group length in miles up the side, at a cruising pace of 7 mph. On two 11 foot lanes (22 feet, 6.7 meters) 500 riders are about 1,560 feet (475 meters) long and 2,000 riders about 1.18 miles (1.9 km). On one 11 foot lane the group is twice as long: 500 riders about 3,110 feet (949 meters), 2,000 riders about 2.36 miles (3.8 km). A shaded band shows the white paper&#x27;s derived range for one lane, 1.0 to 1.9 miles per 1,000 riders; RouteMaker&#x27;s one-lane line lies inside it.</desc>
<defs><marker id="ah-length" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="100.0" y1="30" x2="100.0" y2="300"/>
<text class="ts" x="100.0" y="318" text-anchor="middle">0</text>
<line class="grid" x1="260.0" y1="30" x2="260.0" y2="300"/>
<text class="ts" x="260.0" y="318" text-anchor="middle">500</text>
<line class="grid" x1="420.0" y1="30" x2="420.0" y2="300"/>
<text class="ts" x="420.0" y="318" text-anchor="middle">1,000</text>
<line class="grid" x1="580.0" y1="30" x2="580.0" y2="300"/>
<text class="ts" x="580.0" y="318" text-anchor="middle">1,500</text>
<line class="grid" x1="740.0" y1="30" x2="740.0" y2="300"/>
<text class="ts" x="740.0" y="318" text-anchor="middle">2,000</text>
<line class="grid" x1="100" y1="300.0" x2="740" y2="300.0"/>
<text class="ts" x="92" y="304.0" text-anchor="end">0 mi [0.0 km]</text>
<line class="grid" x1="100" y1="232.5" x2="740" y2="232.5"/>
<text class="ts" x="92" y="236.5" text-anchor="end">1 mi [1.6 km]</text>
<line class="grid" x1="100" y1="165.0" x2="740" y2="165.0"/>
<text class="ts" x="92" y="169.0" text-anchor="end">2 mi [3.2 km]</text>
<line class="grid" x1="100" y1="97.5" x2="740" y2="97.5"/>
<text class="ts" x="92" y="101.5" text-anchor="end">3 mi [4.8 km]</text>
<line class="grid" x1="100" y1="30.0" x2="740" y2="30.0"/>
<text class="ts" x="92" y="34.0" text-anchor="end">4 mi [6.4 km]</text>
<polygon points="100.0,300.0 740.0,165.0 740.0,43.5" fill="#c2410c" opacity="0.15"/>
<rect x="112" y="35.9" width="22" height="14" fill="#c2410c" opacity="0.15"/>
<text class="ts" x="142" y="46.875" text-anchor="start">Shaded: the white paper&#x27;s one-lane range, 1.0 to 1.9 mi per 1,000 riders</text>
<line class="axis" x1="100" y1="300" x2="740" y2="300"/>
<line class="axis" x1="100" y1="30" x2="100" y2="300"/>
<path class="ln2" d="M100.0,300.0 L740.0,140.8"/>
<text class="ts" x="734.0" y="130.7677119381754" text-anchor="end">One 11 ft [3.35 m] lane: 2.36 mi at 2,000</text>
<circle cx="260.0" cy="260.2" r="5" class="fillacc"/>
<text class="ts" x="250.0" y="252.19192798454384" text-anchor="end">500: 3,110 ft [949 m]</text>
<path class="ln" d="M100.0,300.0 L740.0,220.4"/>
<text class="ts" x="734.0" y="210.3838559690877" text-anchor="end">Two lanes, 22 ft [6.7 m]: 1.18 mi at 2,000</text>
<circle cx="260.0" cy="280.1" r="5" class="fillacc"/>
<text class="ts" x="270.0" y="296.09596399227195" text-anchor="start">500: 1,560 ft [475 m]</text>
<text class="ts" x="420.0" y="340" text-anchor="middle">Anticipated ride size (riders); the slider runs 100 to 2,000</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 588" role="img" aria-labelledby="fig-length-n-t fig-length-n-d" focusable="false">
<title id="fig-length-n-t">How long the group is, by ride size</title>
<desc id="fig-length-n-d">A line chart drawn to scale. Riders from 0 to 2,000 across, group length in miles up the side, at a cruising pace of 7 mph. On two 11 foot lanes (22 feet, 6.7 meters) 500 riders are about 1,560 feet (475 meters) long and 2,000 riders about 1.18 miles (1.9 km). On one 11 foot lane the group is twice as long: 500 riders about 3,110 feet (949 meters), 2,000 riders about 2.36 miles (3.8 km). A shaded band shows the white paper&#x27;s derived range for one lane, 1.0 to 1.9 miles per 1,000 riders; RouteMaker&#x27;s one-lane line lies inside it.</desc>
<defs><marker id="ah-length-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="66.0" y1="20" x2="66.0" y2="330"/>
<line class="grid" x1="124.5" y1="20" x2="124.5" y2="330"/>
<line class="grid" x1="183.0" y1="20" x2="183.0" y2="330"/>
<line class="grid" x1="241.5" y1="20" x2="241.5" y2="330"/>
<line class="grid" x1="300.0" y1="20" x2="300.0" y2="330"/>
<text class="ts" x="66.0" y="350" text-anchor="middle">0</text>
<text class="ts" x="183.0" y="350" text-anchor="middle">1,000</text>
<text class="ts" x="300.0" y="350" text-anchor="end">2,000</text>
<line class="grid" x1="66" y1="330.0" x2="300" y2="330.0"/>
<text class="ts" x="58" y="328.0" text-anchor="end">0 mi</text>
<text class="ts" x="58" y="344.0" text-anchor="end">[0.0 km]</text>
<line class="grid" x1="66" y1="252.5" x2="300" y2="252.5"/>
<text class="ts" x="58" y="250.5" text-anchor="end">1 mi</text>
<text class="ts" x="58" y="266.5" text-anchor="end">[1.6 km]</text>
<line class="grid" x1="66" y1="175.0" x2="300" y2="175.0"/>
<text class="ts" x="58" y="173.0" text-anchor="end">2 mi</text>
<text class="ts" x="58" y="189.0" text-anchor="end">[3.2 km]</text>
<line class="grid" x1="66" y1="97.5" x2="300" y2="97.5"/>
<text class="ts" x="58" y="95.5" text-anchor="end">3 mi</text>
<text class="ts" x="58" y="111.5" text-anchor="end">[4.8 km]</text>
<line class="grid" x1="66" y1="20.0" x2="300" y2="20.0"/>
<text class="ts" x="58" y="18.0" text-anchor="end">4 mi</text>
<text class="ts" x="58" y="34.0" text-anchor="end">[6.4 km]</text>
<polygon points="66.0,330.0 300.0,175.0 300.0,35.5" fill="#c2410c" opacity="0.15"/>
<line class="axis" x1="66" y1="330" x2="300" y2="330"/>
<line class="axis" x1="66" y1="20" x2="66" y2="330"/>
<path class="ln2" d="M66.0,330.0 L300.0,147.2"/>
<circle cx="124.5" cy="284.3" r="5" class="fillacc"/>
<path class="ln" d="M66.0,330.0 L300.0,238.6"/>
<circle cx="124.5" cy="307.1" r="5" class="fillacc"/>
<text class="ts" x="10" y="370" text-anchor="start">Anticipated ride size (riders);</text>
<text class="ts" x="10" y="389" text-anchor="start">the slider runs 100 to 2,000</text>
<path class="ln2" d="M10,414 L46,414"/>
<text class="tb" x="56" y="419" text-anchor="start">One 11 ft [3.35 m] lane</text>
<text class="ts" x="56" y="438" text-anchor="start">2.36 mi at 2,000</text>
<text class="ts" x="56" y="457" text-anchor="start">500: 3,110 ft [949 m]</text>
<path class="ln" d="M10,484 L46,484"/>
<text class="tb" x="56" y="489" text-anchor="start">Two lanes, 22 ft [6.7 m]</text>
<text class="ts" x="56" y="508" text-anchor="start">1.18 mi at 2,000</text>
<text class="ts" x="56" y="527" text-anchor="start">500: 1,560 ft [475 m]</text>
<rect x="10" y="546" width="36" height="16" fill="#c2410c" opacity="0.15"/>
<text class="ts" x="56" y="559" text-anchor="start">Shaded: the white paper&#x27;s one-lane</text>
<text class="ts" x="56" y="578" text-anchor="start">range, 1.0 to 1.9 mi per 1,000 riders</text>
</svg>
</div>
<figcaption>Length = riders ÷ riders a second × the 7 mph [11 km/h] cruise. Halve the road and the group doubles. {c("rm_flow_code", "rm_mass_charts")}</figcaption>
</figure>
<h3>What the paper found</h3>
<p>At one rider per 5.5 to 10 ft of an 11 ft lane, a 1,000-rider group is about 1.0 to 1.9 mi [1.7 to
3.0 km] long on one lane, and half that on two. A 200-rider group is 0.2 to 0.4 mi [0.34 to 0.61 km]. Even
fully jammed at the assumed one rider per 15 ft², 1,000 riders on one lane would fill about 0.27 mi
[0.43 km] (all DERIVED).</p>
<h3>What the app does</h3>
<p>The <strong>Anticipated ride size</strong> slider runs from 100 to 2,000 riders, in steps of 50. It
starts at 500. It sets the group's length, which drives the corker load and the requirement line on the
riders chart. Moving it plans the route again, as it now helps choose the route (below) {c("rm_mass_charts")}.</p>
<p>The group's length is the riders, divided by the riders a second the road carries, times the 7 mph
[11 km/h] cruise. So the group is shorter on a wide avenue and longer on a narrow street. Where no width
is known, the route's typical figure stands in, or two 11 ft lanes. On one lane, 1,000 riders come to
about 1.18 mi [1.9 km]: inside the paper's range.</p>


"""

PELOTON = f"""<h2 id="peloton">How a big group behaves</h2>
<p>Little is known about how a big group stays together. Models of racing pelotons suggest a slow group is loose
and gappy, not single file {c("trenchard2012")}. Our videos agree: packing followed speed more than turnout {c("rm_dcbp_counts")}.</p>
<p>In the peloton models, groups putting out little power stay loose rather than stretching into single file: the
state of a social mass ride, where spreading and gaps are the problem {c("trenchard2012")}. In our videos the slowest pack was
the densest {c("rm_dcbp_counts")}.</p>
<p>The paper's advice (JUDGMENT):</p>
<ul>
<li>Avoid single-lane pinches such as sidepaths, bridge sidewalks and trail gates. If one cannot be
avoided, regroup before it, not at it, so the group enters at free flow.</li>
<li>Hold as few crossings as you can, and prefer two-lane roads.</li>
<li>Add regroup points after long or hilly sections.</li>
</ul>
<p>What the app does: Mass Ride routes on roads only, so sidepaths, trails and trail gates are left out.
The map and the riders chart show where a route narrows. RouteMaker does not place regroup points
itself; plan a regroup as a stop.</p>

"""

CORKERS = f"""<h2 id="corkers">Corking and marshals</h2>
<p>Corkers are riders who block cross traffic at a busy junction so the whole ride passes together.
RouteMaker finds the junctions that need them, works out how many each needs and how many are held at
once, and gives the ride a headline of about twice that peak, since corkers leapfrog ahead.</p>
<figure id="fig-corkers" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 254" role="img" aria-labelledby="fig-corkers-t fig-corkers-d" focusable="false" style="min-width:547px">
<title id="fig-corkers-t">Where corkers stand</title>
<desc id="fig-corkers-d">Two sketches of a ride crossing a four-lane, two-way road, two lanes each way. With no signal, one corker stands in each approach lane: 4 corkers. At a signal, the red light holds the lanes, so one corker stands at each approach: 2 corkers. Each junction is held from when the head of the ride reaches it until the tail passes; then its corkers ride ahead to a later junction. The ride&#x27;s headline is the most junctions held at once, times their corkers, times 2.</desc>
<defs><marker id="ah-corkers" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="20" y="80" width="300" height="40"/>
<rect class="bx" x="130" y="10" width="80" height="180"/>
<line class="grid" x1="170" y1="10" x2="170" y2="80"/>
<line class="grid" x1="170" y1="120" x2="170" y2="190"/>
<path class="ar" d="M30,100 L120,100" marker-end="url(#ah-corkers)"/><text class="ts" x="65" y="94" text-anchor="middle">Ride</text>
<circle cx="140" cy="62" r="8" class="fillacc"/>
<circle cx="160" cy="62" r="8" class="fillacc"/>
<circle cx="180" cy="138" r="8" class="fillacc"/>
<circle cx="200" cy="138" r="8" class="fillacc"/>
<text class="tb" x="170" y="210" text-anchor="middle">No signal: 1 per lane = 4</text>
<rect class="bx" x="420" y="80" width="300" height="40"/>
<rect class="bx" x="530" y="10" width="80" height="180"/>
<line class="grid" x1="570" y1="10" x2="570" y2="80"/>
<line class="grid" x1="570" y1="120" x2="570" y2="190"/>
<path class="ar" d="M430,100 L520,100" marker-end="url(#ah-corkers)"/><text class="ts" x="465" y="94" text-anchor="middle">Ride</text>
<rect class="axis" x="616" y="50" width="12" height="26" rx="3" fill="none"/>
<text class="ts" x="634" y="68" text-anchor="start">signal</text>
<circle cx="550" cy="62" r="8" class="fillacc"/>
<circle cx="590" cy="138" r="8" class="fillacc"/>
<text class="tb" x="570" y="210" text-anchor="middle">At a signal: 1 per approach = 2</text>
<text class="ts" x="380" y="244" text-anchor="middle">Held head to tail, then corkers leapfrog ahead. Headline: the peak held at once × 2.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 490" role="img" aria-labelledby="fig-corkers-n-t fig-corkers-n-d" focusable="false">
<title id="fig-corkers-n-t">Where corkers stand</title>
<desc id="fig-corkers-n-d">Two sketches of a ride crossing a four-lane, two-way road, two lanes each way. With no signal, one corker stands in each approach lane: 4 corkers. At a signal, the red light holds the lanes, so one corker stands at each approach: 2 corkers. Each junction is held from when the head of the ride reaches it until the tail passes; then its corkers ride ahead to a later junction. The ride&#x27;s headline is the most junctions held at once, times their corkers, times 2.</desc>
<defs><marker id="ah-corkers-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="80" width="300" height="40"/>
<rect class="bx" x="120" y="10" width="80" height="180"/>
<line class="grid" x1="160" y1="10" x2="160" y2="80"/>
<line class="grid" x1="160" y1="120" x2="160" y2="190"/>
<path class="ar" d="M20,100 L110,100" marker-end="url(#ah-corkers-n)"/><text class="ts" x="55" y="94" text-anchor="middle">Ride</text>
<circle cx="130" cy="62" r="8" class="fillacc"/>
<circle cx="150" cy="62" r="8" class="fillacc"/>
<circle cx="170" cy="138" r="8" class="fillacc"/>
<circle cx="190" cy="138" r="8" class="fillacc"/>
<text class="tb" x="160" y="214" text-anchor="middle">No signal: 1 per lane = 4</text>
<rect class="bx" x="10" y="300" width="300" height="40"/>
<rect class="bx" x="120" y="230" width="80" height="180"/>
<line class="grid" x1="160" y1="230" x2="160" y2="300"/>
<line class="grid" x1="160" y1="340" x2="160" y2="410"/>
<path class="ar" d="M20,320 L110,320" marker-end="url(#ah-corkers-n)"/><text class="ts" x="55" y="314" text-anchor="middle">Ride</text>
<rect class="axis" x="206" y="270" width="12" height="26" rx="3" fill="none"/>
<text class="ts" x="224" y="288" text-anchor="start">signal</text>
<circle cx="140" cy="282" r="8" class="fillacc"/>
<circle cx="180" cy="358" r="8" class="fillacc"/>
<text class="tb" x="160" y="434" text-anchor="middle">At a signal: 1 per approach = 2</text>
<text class="ts" x="160" y="460" text-anchor="middle">Held head to tail, then corkers</text>
<text class="ts" x="160" y="480" text-anchor="middle">leapfrog. Headline: peak × 2.</text>
</svg>
</div>
<figcaption>Dots are corkers. One per approach lane, or one per approach at a signal, is our default, not measured; the factor of 2 is a proposal {c("rm_mass_charts")}.</figcaption>
</figure><h3>What the paper found</h3>
<p>Corking is well described by riders and journalists: a few riders block cross traffic so the mass can
pass through together {c("mcdowell2009")}. No peer-reviewed study of corker numbers exists. The only verified
ratio is AusCycling's: at most one ride leader per 29 riders, with fewer riders per leader in rain, on
hills or with novices (PRIMARY) {c("auscycling2025")}. The paper suggests at least one corker per conflicting
approach at each held crossing, plus spares to leapfrog (JUDGMENT).</p>
<h3>What the app does</h3>
<p>RouteMaker estimates corkers from the route {c("rm_mass_charts")}. It does not use a marshal ratio.</p>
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
<li>These counts are our defaults, not measured. Examples: a four-lane two-way road with no signal needs 4. The same road at a signal needs 2. A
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

"""

# The numbers fig-hold draws, held to the code by tests/test_about_figures_match_code.py.
# (riders, lanes) -> minutes one junction is held (`flow.group_length_m` at `flow.CRUISE_PACE_MS`),
# and the proposed longest hold (`mass_route.HOLD_MINUTES`).
HOLD_DRAWN = {(100, 2): 0.5, (500, 2): 2.5, (500, 1): 5.1, (2000, 2): 10.1}
HOLD_MAX_MIN = 5

CLEARANCE = f"""<h2 id="clearance">Crossing clearance</h2>
<p>A crossing stays held until the last rider is through: about 2 minutes for 200 riders on one lane, about 10 for
1,000. That is several light cycles, which is why big rides cork.</p>
<figure id="fig-hold" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 270" role="img" aria-labelledby="fig-hold-t fig-hold-d" focusable="false" style="min-width:576px">
<title id="fig-hold-t">How long the group holds a junction</title>
<desc id="fig-hold-d">A bar chart of how long one junction is held, from the moment the head of the ride arrives until the tail passes, at 7 mph on 11 foot lanes. 100 riders on two lanes: 0.5 minutes. 500 riders on two lanes: 2.5 minutes. 500 riders on one lane: 5.1 minutes. 2,000 riders on two lanes: 10.1 minutes. A dashed line marks the proposed 5 minute longest hold.</desc>
<defs><marker id="ah-hold" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="ts" x="10" y="20" text-anchor="start">Head reaches the junction: corkers step out and hold cross traffic.</text>
<text class="ts" x="10" y="36" text-anchor="start">Tail passes: corkers are released and ride up past the group to a junction ahead.</text>
<line class="grid" x1="260.0" y1="56" x2="260.0" y2="216"/>
<text class="ts" x="260.0" y="234" text-anchor="middle">0</text>
<line class="grid" x1="306.4" y1="56" x2="306.4" y2="216"/>
<text class="ts" x="306.3636363636364" y="234" text-anchor="middle">1</text>
<line class="grid" x1="352.7" y1="56" x2="352.7" y2="216"/>
<text class="ts" x="352.72727272727275" y="234" text-anchor="middle">2</text>
<line class="grid" x1="399.1" y1="56" x2="399.1" y2="216"/>
<text class="ts" x="399.0909090909091" y="234" text-anchor="middle">3</text>
<line class="grid" x1="445.5" y1="56" x2="445.5" y2="216"/>
<text class="ts" x="445.4545454545455" y="234" text-anchor="middle">4</text>
<line class="grid" x1="491.8" y1="56" x2="491.8" y2="216"/>
<text class="ts" x="491.8181818181818" y="234" text-anchor="middle">5</text>
<line class="grid" x1="538.2" y1="56" x2="538.2" y2="216"/>
<text class="ts" x="538.1818181818182" y="234" text-anchor="middle">6</text>
<line class="grid" x1="584.5" y1="56" x2="584.5" y2="216"/>
<text class="ts" x="584.5454545454545" y="234" text-anchor="middle">7</text>
<line class="grid" x1="630.9" y1="56" x2="630.9" y2="216"/>
<text class="ts" x="630.909090909091" y="234" text-anchor="middle">8</text>
<line class="grid" x1="677.3" y1="56" x2="677.3" y2="216"/>
<text class="ts" x="677.2727272727273" y="234" text-anchor="middle">9</text>
<line class="grid" x1="723.6" y1="56" x2="723.6" y2="216"/>
<text class="ts" x="723.6363636363636" y="234" text-anchor="middle">10</text>
<line class="grid" x1="770.0" y1="56" x2="770.0" y2="216"/>
<text class="ts" x="770.0" y="234" text-anchor="middle">11</text>
<text class="t" x="250" y="81" text-anchor="end">100 riders, two lanes</text>
<rect x="260" y="66" width="23.4" height="20" class="fillacc"/>
<circle cx="260" cy="76" r="5" class="ah"/>
<text class="ts" x="291.4367869874547" y="81" text-anchor="start">0.5 min</text>
<text class="t" x="250" y="121" text-anchor="end">500 riders, two lanes</text>
<rect x="260" y="106" width="117.2" height="20" class="fillacc"/>
<circle cx="260" cy="116" r="5" class="ah"/>
<text class="ts" x="385.18393493727353" y="121" text-anchor="start">2.5 min</text>
<text class="t" x="250" y="161" text-anchor="end">500 riders, one lane</text>
<rect x="260" y="146" width="234.4" height="20" class="fillacc"/>
<circle cx="260" cy="156" r="5" class="ah"/>
<text class="ts" x="502.36786987454707" y="161" text-anchor="start">5.1 min</text>
<text class="t" x="250" y="201" text-anchor="end">2,000 riders, two lanes</text>
<rect x="260" y="186" width="468.7" height="20" class="fillacc"/>
<circle cx="260" cy="196" r="5" class="ah"/>
<text class="ts" x="736.7357397490941" y="201" text-anchor="start">10.1 min</text>
<path class="ln2" d="M491.8,52 L491.8,220"/>
<text class="ts" x="497.8181818181818" y="50" text-anchor="start">5 min (proposed)</text>
<text class="ts" x="515.0" y="256" text-anchor="middle">Minutes from the head&#x27;s arrival until the tail passes</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 416" role="img" aria-labelledby="fig-hold-n-t fig-hold-n-d" focusable="false">
<title id="fig-hold-n-t">How long the group holds a junction</title>
<desc id="fig-hold-n-d">A bar chart of how long one junction is held, from the moment the head of the ride arrives until the tail passes, at 7 mph on 11 foot lanes. 100 riders on two lanes: 0.5 minutes. 500 riders on two lanes: 2.5 minutes. 500 riders on one lane: 5.1 minutes. 2,000 riders on two lanes: 10.1 minutes. A dashed line marks the proposed 5 minute longest hold.</desc>
<defs><marker id="ah-hold-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="ts" x="10" y="18" text-anchor="start">Head reaches the junction: corkers step</text>
<text class="ts" x="10" y="37" text-anchor="start">out and hold cross traffic.</text>
<text class="ts" x="10" y="56" text-anchor="start">Tail passes: corkers are released and</text>
<text class="ts" x="10" y="75" text-anchor="start">ride up past the group to a junction</text>
<text class="ts" x="10" y="94" text-anchor="start">ahead.</text>
<line class="grid" x1="14.0" y1="124" x2="14.0" y2="348"/>
<line class="grid" x1="35.5" y1="124" x2="35.5" y2="348"/>
<line class="grid" x1="56.9" y1="124" x2="56.9" y2="348"/>
<line class="grid" x1="78.4" y1="124" x2="78.4" y2="348"/>
<line class="grid" x1="99.8" y1="124" x2="99.8" y2="348"/>
<line class="grid" x1="121.3" y1="124" x2="121.3" y2="348"/>
<line class="grid" x1="142.7" y1="124" x2="142.7" y2="348"/>
<line class="grid" x1="164.2" y1="124" x2="164.2" y2="348"/>
<line class="grid" x1="185.6" y1="124" x2="185.6" y2="348"/>
<line class="grid" x1="207.1" y1="124" x2="207.1" y2="348"/>
<line class="grid" x1="228.5" y1="124" x2="228.5" y2="348"/>
<line class="grid" x1="250.0" y1="124" x2="250.0" y2="348"/>
<text class="ts" x="14.0" y="366" text-anchor="middle">0</text>
<text class="ts" x="56.90909090909091" y="366" text-anchor="middle">2</text>
<text class="ts" x="99.81818181818181" y="366" text-anchor="middle">4</text>
<text class="ts" x="142.72727272727272" y="366" text-anchor="middle">6</text>
<text class="ts" x="185.63636363636363" y="366" text-anchor="middle">8</text>
<text class="ts" x="228.54545454545453" y="366" text-anchor="middle">10</text>
<path class="ln2" d="M121.3,146 L121.3,174 M121.3,258 L121.3,286 M121.3,314 L121.3,342"/>
<text class="t" x="14" y="142" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">100 riders, two lanes</text>
<rect x="14" y="150" width="10.8" height="20" class="fillacc"/>
<circle cx="14" cy="160" r="5" class="ah"/>
<text class="ts" x="32.8" y="165" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">0.5 min</text>
<text class="t" x="14" y="198" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">500 riders, two lanes</text>
<rect x="14" y="206" width="54.2" height="20" class="fillacc"/>
<circle cx="14" cy="216" r="5" class="ah"/>
<text class="ts" x="76.2" y="221" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">2.5 min</text>
<text class="t" x="14" y="254" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">500 riders, one lane</text>
<rect x="14" y="262" width="108.5" height="20" class="fillacc"/>
<circle cx="14" cy="272" r="5" class="ah"/>
<text class="ts" x="130.5" y="277" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">5.1 min</text>
<text class="t" x="14" y="310" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">2,000 riders, two lanes</text>
<rect x="14" y="318" width="216.9" height="20" class="fillacc"/>
<circle cx="14" cy="328" r="5" class="ah"/>
<text class="ts" x="238.9" y="333" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">10.1 min</text>
<text class="ts" x="127.3" y="116" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">5 min (proposed)</text>
<text class="ts" x="160" y="388" text-anchor="middle">Minutes from the head&#x27;s arrival</text>
<text class="ts" x="160" y="407" text-anchor="middle">until the tail passes</text>
</svg>
</div>
<figcaption>Hold time = riders ÷ riders a minute. The 5 minute line is a proposal, not yet confirmed. {c("rm_mass_charts")}</figcaption>
</figure><p>The time to clear a crossing is the riders divided by the flow. The paper, at its central 90 riders a
minute on one lane, gets about 2, 6 and 11 minutes for 200, 500 and 1,000 riders, and 8 to 19 minutes for 1,000
riders across its whole one-lane range (DERIVED).</p>
<p>The app uses the same rule with its own flow. On one 11 ft lane that is about 2.0, 5.1 and 10.1 minutes
for 200, 500 and 1,000 riders. On the riders chart, a dashed line shows what the ride size needs if no
crossing is held longer than 5 minutes: riders ÷ 5 a minute. That is 100 for 500 riders, 20 for 100 and
400 for 2,000. The 5 minutes is a proposal {c("rm_mass_charts")}.</p>


"""

VIDEO = f"""<h2 id="video">Our video counts</h2>
<p>We counted riders in three DC Bike Party clips {c("rm_dcbp_counts")}. The counts of riders passing a point are the reliable
part. Speeds and densities were read from the same clips at turns, so they are rougher. Treat every figure as about
±25%.</p>
<p>Two clips were filmed from curb level and one from a mast about 10 ft [3 m] up. They were filmed to count riders;
the speeds and densities reuse the same video, taken where the pack slowed for a turn, on different evenings and in
different places.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Our video counts of three DC Bike Party clips (indicative, about ±25%)">
<table>
<caption>Our video counts of three DC Bike Party clips (indicative, about ±25%)</caption>
<thead><tr><th scope="col">Clip</th><th scope="col">Riders past a line</th><th scope="col">Pack speed</th><th scope="col">Road per rider, all lanes</th></tr></thead>
<tbody>
<tr><th scope="row">Clip 1</th><td>1.79 a second (107 a minute)</td><td>4.7 mph [2.1 m/s]</td><td>3.9 ft [1.19 m]</td></tr>
<tr><th scope="row">Clip 2 (August)</th><td>2.10 a second (126 a minute)</td><td>6.5 mph [2.9 m/s]</td><td>4.6 ft [1.41 m]</td></tr>
<tr><th scope="row">Clip 3 (September, overhead)</th><td>2.72 a second (163 a minute)</td><td>4.3 mph [1.9 m/s]</td><td>2.3 ft [0.70 m]</td></tr>
</tbody>
</table>
</div>
<ul>
<li>Peak flow was about 216 riders a minute, over 5 seconds.</li>
<li>In the overhead clip, area per rider averaged about 29 ft² [2.7 m²] and was 24 ft² [2.2 m²] at the
tightest. "Packed solid" is about 16 ft² [1.5 m²], our estimate, not a measurement.</li>
<li>The pack used about 0.7 of the road in view: about 12.8 ft of 18.4 ft [3.9 m of 5.6 m].</li>
<li>These densities are two to four times the paper's relaxed spacing, and still looser than a jam.</li>
<li>The usual cruise, 6 to 8 mph, is our riding experience. The video speeds describe the bunched state
at a turn, not cruising.</li>
</ul>
<p>The paper judged that its lower, relaxed figures were the cautious choice for clearance time, because
the counts cover a wider road than one lane and were taken at a turn (JUDGMENT). We
then chose the measured counts as the working model, and the app is built on them {c("rm_dcbp_counts")}.</p>

"""

COMPARE = f"""<h2 id="compare">The paper and the app side by side</h2>
<p>The app follows the white paper's method but uses our video counts for flow, so its figures sit inside the paper's ranges, a little above the paper's central value for one lane.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="The white paper&#x27;s planning figures and what RouteMaker {VERSION} does">
<table>
<caption>The white paper's planning figures and what RouteMaker {VERSION} does</caption>
<thead><tr><th scope="col">Topic</th><th scope="col">White paper (grade)</th><th scope="col">RouteMaker {VERSION}</th></tr></thead>
<tbody>
<tr><th scope="row">One 11 ft [3.35 m] lane</th><td>About 50 to 120 riders a minute at 6 to 8 mph; 90 as the central value (DERIVED)</td><td>About 100 a minute, from our counts of the bunched state</td></tr>
<tr><th scope="row">Two lanes, 22 ft [6.7 m]</th><td>About 110 to 245 (DERIVED; not validated)</td><td>About 200</td></tr>
<tr><th scope="row">A 5 ft [1.5 m] pinch</th><td>Ceiling about 110 to 130, then about 27 fewer once a queue forms (PRIMARY formula; DERIVED use)</td><td>Paths and sidepaths are not routed. No road reads under 5 ft [1.5 m], about 44 a minute. No separate queue drop: the figure is already the bunched state</td></tr>
<tr><th scope="row">1,000 riders on one lane</th><td>1.0 to 1.9 mi [1.7 to 3.0 km] long (DERIVED)</td><td>About 1.18 mi [1.9 km] at 7 mph</td></tr>
<tr><th scope="row">Time to clear a crossing, one lane</th><td>About 2, 6 and 11 minutes for 200, 500 and 1,000 riders (DERIVED)</td><td>About 2.0, 5.1 and 10.1 minutes</td></tr>
<tr><th scope="row">Corkers</th><td>At least one per conflicting approach, plus spares to leapfrog (JUDGMENT)</td><td>One per approach lane, or one per approach at a signal; the peak held at once × 2</td></tr>
<tr><th scope="row">Marshals</th><td>At most 1 leader per 29 riders, fewer in rain, on hills or with novices (PRIMARY, AusCycling)</td><td>Not used</td></tr>
<tr><th scope="row">Regroup points</th><td>After long or hilly sections; before a pinch, not at it (JUDGMENT)</td><td>Not placed by RouteMaker. Plan a regroup as a stop</td></tr>
<tr><th scope="row">Report length and clearance</th><td>For the expected turnout (JUDGMENT)</td><td>Group length in the corker load chart; a dashed line for what the ride size needs on the riders chart</td></tr>
</tbody>
</table>
</div>

"""

# The numbers fig-need draws, held to the code by tests/test_about_figures_match_code.py.
# Ride size -> riders a minute needed (`mass_route.need_per_min`); what one and two lanes carry
# (`flow.level_riders_per_min`), and the ride size past which each costs extra.
NEED_DRAWN = {100: 20, 2000: 400}
NEED_LANES = {1: (100, 500), 2: (200, 1000)}

ROUTING = f"""<h2 id="routing">How the routing differs</h2>
<p>Mass Ride keeps to roads, never rides against traffic, avoids hills and turns, and judges each road by how many
riders it carries for your ride size, not by how busy it is {c("rm_flow_code", "rm_presets")}.</p>
<figure id="fig-need" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 254" role="img" aria-labelledby="fig-need-t fig-need-d" focusable="false" style="min-width:547px">
<title id="fig-need-t">When a road costs a Mass Ride extra</title>
<desc id="fig-need-d">A line chart. Across: the ride size, 100 to 2,000 riders. Up: riders a minute. A rising line shows what the ride needs so no crossing is held over 5 minutes: riders divided by 5, from 20 a minute for 100 riders to 400 for 2,000. Two flat lines show what roads carry: about 100 a minute for one 11 foot lane and 200 for two. Where the need line is above a road&#x27;s line, that road costs extra time: one lane costs extra past 500 riders, two lanes past 1,000.</desc>
<defs><marker id="ah-need" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="70" y1="210.0" x2="710" y2="210.0"/>
<text class="ts" x="64" y="214.0" text-anchor="end">0</text>
<line class="grid" x1="70" y1="167.1" x2="710" y2="167.1"/>
<text class="ts" x="64" y="171.14285714285714" text-anchor="end">100</text>
<line class="grid" x1="70" y1="124.3" x2="710" y2="124.3"/>
<text class="ts" x="64" y="128.28571428571428" text-anchor="end">200</text>
<line class="grid" x1="70" y1="81.4" x2="710" y2="81.4"/>
<text class="ts" x="64" y="85.42857142857142" text-anchor="end">300</text>
<line class="grid" x1="70" y1="38.6" x2="710" y2="38.6"/>
<text class="ts" x="64" y="42.571428571428584" text-anchor="end">400</text>
<text class="ts" x="70.0" y="228" text-anchor="middle">0</text>
<text class="ts" x="230.0" y="228" text-anchor="middle">500</text>
<text class="ts" x="390.0" y="228" text-anchor="middle">1,000</text>
<text class="ts" x="550.0" y="228" text-anchor="middle">1,500</text>
<text class="ts" x="710.0" y="228" text-anchor="middle">2,000</text>
<text class="ts" x="70" y="22" text-anchor="start">Riders a minute</text>
<line class="axis" x1="70" y1="210" x2="710" y2="210"/>
<line class="axis" x1="70" y1="30" x2="70" y2="210"/>
<path class="ln2" d="M70,167.1 L710,167.1"/>
<path class="ln2" d="M70,124.3 L710,124.3"/>
<text class="ts" x="706" y="161.14285714285714" text-anchor="end">One 11 ft lane carries 100</text>
<text class="ts" x="706" y="118.28571428571429" text-anchor="end">Two lanes carry 200</text>
<path class="ln" d="M102.0,201.4 L710.0,38.6"/>
<text class="tb" x="470.0" y="68.57142857142858" text-anchor="end">Needed: riders ÷ 5</text>
<text class="ts" x="390" y="248" text-anchor="middle">Ride size (riders)</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 300" role="img" aria-labelledby="fig-need-n-t fig-need-n-d" focusable="false">
<title id="fig-need-n-t">When a road costs a Mass Ride extra</title>
<desc id="fig-need-n-d">A line chart. Across: the ride size, 100 to 2,000 riders. Up: riders a minute. A rising line shows what the ride needs so no crossing is held over 5 minutes: riders divided by 5, from 20 a minute for 100 riders to 400 for 2,000. Two flat lines show what roads carry: about 100 a minute for one 11 foot lane and 200 for two. Where the need line is above a road&#x27;s line, that road costs extra time: one lane costs extra past 500 riders, two lanes past 1,000.</desc>
<defs><marker id="ah-need-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="46" y1="250.0" x2="296" y2="250.0"/>
<text class="ts" x="40" y="254.0" text-anchor="end">0</text>
<line class="grid" x1="46" y1="197.6" x2="296" y2="197.6"/>
<text class="ts" x="40" y="201.61904761904762" text-anchor="end">100</text>
<line class="grid" x1="46" y1="145.2" x2="296" y2="145.2"/>
<text class="ts" x="40" y="149.23809523809524" text-anchor="end">200</text>
<line class="grid" x1="46" y1="92.9" x2="296" y2="92.9"/>
<text class="ts" x="40" y="96.85714285714286" text-anchor="end">300</text>
<line class="grid" x1="46" y1="40.5" x2="296" y2="40.5"/>
<text class="ts" x="40" y="44.47619047619048" text-anchor="end">400</text>
<text class="ts" x="46.0" y="268" text-anchor="middle">0</text>
<text class="ts" x="108.5" y="268" text-anchor="middle">500</text>
<text class="ts" x="171.0" y="268" text-anchor="middle">1k</text>
<text class="ts" x="233.5" y="268" text-anchor="middle">1.5k</text>
<text class="ts" x="296.0" y="268" text-anchor="middle">2k</text>
<text class="ts" x="46" y="22" text-anchor="start">Riders a minute</text>
<line class="axis" x1="46" y1="250" x2="296" y2="250"/>
<line class="axis" x1="46" y1="30" x2="46" y2="250"/>
<path class="ln2" d="M46,197.6 L296,197.6"/>
<path class="ln2" d="M46,145.2 L296,145.2"/>
<text class="ts" x="292" y="191.61904761904762" text-anchor="end">1 lane: 100</text>
<text class="ts" x="292" y="139.23809523809524" text-anchor="end">2 lanes: 200</text>
<path class="ln" d="M58.5,239.5 L296.0,40.5"/>
<text class="tb" x="177.25" y="56.190476190476204" text-anchor="end">Needed: riders ÷ 5</text>
<text class="ts" x="171" y="296" text-anchor="middle">Ride size (riders)</text>
</svg>
</div>
<figcaption>Above a road's line, it costs extra time, up to three times its riding time. The 5 minutes is a proposal {c("rm_flow_code", "rm_mass_charts")}.</figcaption>
</figure><ul>
<li><strong>Roads only.</strong> No trails or paths. Protected and painted bike lanes do not make a
street cheaper: a group of hundreds uses the general roadway.</li>
<li><strong>Never against traffic.</strong> Contraflow lanes are left out, so a route never rides
a one-way street the wrong way.</li>
<li><strong>Off streetcar rails.</strong> Streets with rails in the roadway, such as H Street and Benning Road NE,
are left out, though the route may cross them at a cross street. A start, stop or end on one moves to the nearest
cross street. Only where there is no way without them does the route use them.</li>
<li><strong>The traffic slider is locked at 0</strong>, the direct end. A mile of LTS 3 or LTS 4
costs the same as a mile of quiet street. Roads rated Avoid still carry a large one-off charge to enter,
as on every ride type.</li>
<li><strong>Few turns.</strong> Each change of street costs 30 seconds, against 15 on most ride types (our default, not measured).</li>
<li><strong>Hills are avoided strongly.</strong> Choosing among routes, a climb is priced by the group's
own flow model (see <a href="#hills">Hills</a>): the time the group loses slowing on it, and, where the grade lowers a
road below what the ride size needs, the hold that adds, with the steep-grade price on top. So a steady 3% costs
little and an 8% pitch a lot. Where every route found has a steep grade, one more is asked for with those stretches
left out and weighed with the rest. The hill factors are the model's, not measured.</li>
<li><strong>Pace for times:</strong> 6 mph [9.7 km/h], a parade pace.</li>
<li><strong>Junctions rated Avoid</strong> are skipped where a way round adds no new LTS 4 or Avoid
road and is at most 1 mi [1.6 km] or 25% longer, whichever is more (our default, not measured).</li>
<li>RouteMaker's own search for calmer routes does not run. More on that search is on
<a href="/about/routing.html">Routing</a>.</li>
</ul>
<p>Junction markers work differently too. A crossing of an LTS 2.5 or 3 road gets a hollow triangle in LTS 3's color. A crossing
of an LTS 3.5 or higher road, Avoid included, gets a hollow diamond in LTS 4's color. Signalized crossings within 0.25 mi [402 m] of
each other are listed as one group, such as "6 signalized crossings" (our default).</p>
<p>The riders-per-minute figures help choose the route, for the ride size you set {c("rm_flow_code")}. A road
needs a fifth of the riders a minute (the riders chart's dashed line, a 5-minute hold, a proposal). Where it
carries less, it costs extra time in proportion to the shortfall, up to three times its riding time (our default, not measured), and an Avoid road always costs
the most, so the same road is free for 100 riders and costly for 1,500. Stepping down to a narrower
road, or back up, costs time too, more for a bigger group, as it tends to scatter the group: up to 60 seconds stepping down and 30 back up, by the square of the change, times the ride size over 500 riders (from half to three times). Small
changes, under 15%, do not count. These are our defaults, not measured. An alley, service road, parking aisle or driveway ridden through, more than
330 ft [100 m] from a start, stop or end, counts as an Avoid road here: hundreds of riders through an alley meet
delivery trucks and blind garage exits (the way into a station parking lot or a park road at an end still counts at its
width; the 330 ft is our default, not measured). The extra time a narrow road costs is weighed as the router weighs
riding time (about 2.2 times its seconds, measured on the router), so it counts as much as the time a longer way
adds. RouteMaker weighs each of the router's routes this way and keeps
the one that leaves DC least, then the cheapest; the router's own route stays unless another saves more than 5
seconds. Busier roads are not held
against a Mass Ride's choice, as a corked ride is judged by what a road carries.</p>
<p>The router offers other routes only between two points up to 15.5 mi [25 km] apart, or 31 mi [50 km]
when the Hills slider seeks climbs. With stops, or on a loop, each leg between two of your points is asked for and chosen
this way by itself, and the legs joined. With a via point, or a longer ride or leg, the route is the router's
own, and the app only reports what the ride size needs and where the route falls short.</p>
<p>A route that comes back onto a street while its own tail is still there also pays for it: where it rides a
stretch a second time within the group's own length of the first pass, it is charged the time the tail takes to
clear at cruise, and the answer the assistants read says where. The group's length is read back along the streets
it has just ridden, each holding what its width holds, so a lap on narrow streets counts as the long group it is
even where the block ridden twice is wide. With stops, each leg is weighed joined to the legs chosen before it, so
a lap that starts before a stop and ends after it counts too. A stop on a one-way street can send a ride round
the block and back onto its tail; moving the stop to the far side of the street fixes it. Pricing that wait at
its own time is our default, not measured.</p>
<p class="note">Planned, and not built: a time charge for crossing busy roads, sized to the group; a
capacity drop for signal waits, sharp turns and poor pavement; Avoid marks for Mass Ride alone; and
flagging narrow roads on the map.</p>

"""

WIDTH = f"""<h2 id="width">Usable width</h2>
<p>Only the road on the ride's own side counts: its travel lanes, and a painted bike lane outside the door zone.
Parked cars, protected bike lanes and the oncoming lanes do not {c("rm_flow_code")}.</p>
<figure id="fig-width" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 290" role="img" aria-labelledby="fig-width-t fig-width-d" focusable="false" style="min-width:576px">
<title id="fig-width-t">Usable width on a two-way street with parking and bike lanes</title>
<desc id="fig-width-d">A cross-section of a 48 foot two-way street, left to right: 8 feet of parked cars, a 5 foot bike lane, an 11 foot travel lane, the center line, an 11 foot travel lane, a 5 foot bike lane and 8 feet of parked cars. The ride plans only on its own side. Its usable width is its travel lane plus the part of its bike lane outside the 3.5 foot (1.07 meter) door zone: about 12.4 feet (3.78 meters), about 112 riders a minute. Parked cars, the door zone and the oncoming lanes are not counted.</desc>
<defs><marker id="ah-width" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<defs><pattern id="hatch-width" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path class="ar" d="M0,0 L0,8"/></pattern></defs>
<rect class="bx" x="64" y="70" width="112" height="100" rx="0"/>
<rect class="bx" x="78" y="88" width="84" height="64" rx="10"/>
<text class="ts" x="120.0" y="124" text-anchor="middle">car</text>
<rect class="bx" x="176" y="70" width="70" height="100" rx="0"/>
<rect class="bx" x="246" y="70" width="154" height="100" rx="0"/>
<rect class="bxa" x="400" y="70" width="154" height="100" rx="0"/>
<rect class="bx" x="554" y="70" width="70" height="100" rx="0"/>
<rect class="bx" x="624" y="70" width="112" height="100" rx="0"/>
<rect class="bx" x="638" y="88" width="84" height="64" rx="10"/>
<text class="ts" x="680.0" y="124" text-anchor="middle">car</text>
<rect class="bxa" x="554" y="70" width="21.0" height="100" rx="0"/>
<rect x="575.0" y="70" width="49.0" height="100" fill="url(#hatch-width)" stroke="none"/>
<rect x="176" y="70" width="49.0" height="100" fill="url(#hatch-width)" stroke="none"/>
<rect x="225.0" y="70" width="175.0" height="100" fill="url(#hatch-width)" stroke="none" opacity="0.5"/>
<path class="ard" d="M400,70 L400,170"/>
<text class="ts" x="120.0" y="48" text-anchor="middle">Parked cars</text>
<text class="ts" x="120.0" y="62" text-anchor="middle">8 ft [2.4 m]</text>
<text class="ts" x="211.0" y="48" text-anchor="middle">Bike lane</text>
<text class="ts" x="211.0" y="62" text-anchor="middle">5 ft [1.5 m]</text>
<text class="ts" x="323.0" y="48" text-anchor="middle">Travel lane</text>
<text class="ts" x="323.0" y="62" text-anchor="middle">11 ft [3.4 m]</text>
<text class="ts" x="477.0" y="48" text-anchor="middle">Travel lane</text>
<text class="ts" x="477.0" y="62" text-anchor="middle">11 ft [3.4 m]</text>
<text class="ts" x="589.0" y="48" text-anchor="middle">Bike lane</text>
<text class="ts" x="589.0" y="62" text-anchor="middle">5 ft [1.5 m]</text>
<text class="ts" x="680.0" y="48" text-anchor="middle">Parked cars</text>
<text class="ts" x="680.0" y="62" text-anchor="middle">8 ft [2.4 m]</text>
<text class="ts" x="599.5" y="186" text-anchor="middle">door zone</text>
<text class="ts" x="599.5" y="200" text-anchor="middle">3.5 ft [1.07 m]</text>
<text class="ts" x="200.5" y="186" text-anchor="middle">door zone</text>
<text class="tb" x="298.0" y="124" text-anchor="middle">Oncoming side: not planned</text>
<text class="tb" x="410" y="124" text-anchor="start">The ride&#x27;s side</text>
<text class="ts" x="410" y="142" text-anchor="start">(looking ahead)</text>
<path class="axis" d="M400,214 L400,226 L575.0,226 L575.0,214"/>
<text class="tb" x="487.5" y="244" text-anchor="middle">Usable: about 12.4 ft [3.78 m]</text>
<text class="ts" x="487.5" y="260" text-anchor="middle">about 112 riders a minute</text>
<text class="ts" x="64" y="244" text-anchor="start">Not usable: parked cars, the door zone,</text>
<text class="ts" x="64" y="260" text-anchor="start">the oncoming lanes, protected bike lanes.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 588" role="img" aria-labelledby="fig-width-n-t fig-width-n-d" focusable="false">
<title id="fig-width-n-t">Usable width on a two-way street with parking and bike lanes</title>
<desc id="fig-width-n-d">A cross-section of a 48 foot two-way street, left to right: 8 feet of parked cars, a 5 foot bike lane, an 11 foot travel lane, the center line, an 11 foot travel lane, a 5 foot bike lane and 8 feet of parked cars. The ride plans only on its own side. Its usable width is its travel lane plus the part of its bike lane outside the 3.5 foot (1.07 meter) door zone: about 12.4 feet (3.78 meters), about 112 riders a minute. Parked cars, the door zone and the oncoming lanes are not counted.</desc>
<defs><marker id="ah-width-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<defs><pattern id="hatch-width-n" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path class="ar" d="M0,0 L0,8"/></pattern></defs>
<text class="ts" x="10" y="18" text-anchor="start">Across the street, side to side</text>
<rect class="bx" x="40" y="30" width="90" height="72" rx="0"/>
<rect class="bx" x="56" y="40" width="58" height="52" rx="10"/>
<text class="ts" x="85.0" y="71.0" text-anchor="middle">car</text>
<rect class="bx" x="40" y="102" width="90" height="45" rx="0"/>
<rect class="bx" x="40" y="147" width="90" height="99" rx="0"/>
<rect class="bxa" x="40" y="246" width="90" height="99" rx="0"/>
<rect class="bx" x="40" y="345" width="90" height="45" rx="0"/>
<rect class="bx" x="40" y="390" width="90" height="72" rx="0"/>
<rect class="bx" x="56" y="400" width="58" height="52" rx="10"/>
<text class="ts" x="85.0" y="431.0" text-anchor="middle">car</text>
<rect class="bxa" x="40" y="345" width="90" height="13.5" rx="0"/>
<rect x="40" y="358.5" width="90" height="31.5" fill="url(#hatch-width-n)" stroke="none"/>
<rect x="40" y="102" width="90" height="31.5" fill="url(#hatch-width-n)" stroke="none"/>
<rect x="40" y="133.5" width="90" height="112.5" fill="url(#hatch-width-n)" stroke="none" opacity="0.5"/>
<path class="ard" d="M40,246 L130,246"/>
<text class="ts" x="85.0" y="122.75" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">door zone</text>
<text class="ts" x="85.0" y="379.25" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">door zone</text>
<path class="grid" fill="none" d="M132,66.0 L140,66.0 L146,66.0 L150,66.0"/>
<text class="ts" x="154" y="61.0" text-anchor="start">Parked cars</text>
<text class="ts" x="154" y="79.0" text-anchor="start">8 ft [2.4 m]</text>
<path class="grid" fill="none" d="M132,124.5 L140,124.5 L146,124.5 L150,124.5"/>
<text class="ts" x="154" y="119.5" text-anchor="start">Bike lane</text>
<text class="ts" x="154" y="137.5" text-anchor="start">5 ft [1.5 m]</text>
<path class="grid" fill="none" d="M132,196.5 L140,196.5 L146,196.5 L150,196.5"/>
<text class="ts" x="154" y="173.5" text-anchor="start">Travel lane</text>
<text class="ts" x="154" y="191.5" text-anchor="start">11 ft [3.4 m]</text>
<text class="tb" x="154" y="209.5" text-anchor="start">Oncoming side:</text>
<text class="tb" x="154" y="227.5" text-anchor="start">not planned</text>
<path class="grid" fill="none" d="M132,295.5 L140,295.5 L146,295.5 L150,295.5"/>
<text class="ts" x="154" y="272.5" text-anchor="start">Travel lane</text>
<text class="ts" x="154" y="290.5" text-anchor="start">11 ft [3.4 m]</text>
<text class="tb" x="154" y="308.5" text-anchor="start">The ride&#x27;s side</text>
<text class="ts" x="154" y="326.5" text-anchor="start">(looking ahead)</text>
<path class="grid" fill="none" d="M132,351.8 L140,351.8 L146,353.5 L150,353.5"/>
<text class="ts" x="154" y="348.5" text-anchor="start">Bike lane</text>
<text class="ts" x="154" y="366.5" text-anchor="start">5 ft [1.5 m]</text>
<path class="grid" fill="none" d="M132,374.2 L140,374.2 L146,393.5 L150,393.5"/>
<text class="ts" x="154" y="388.5" text-anchor="start">door zone</text>
<text class="ts" x="154" y="406.5" text-anchor="start">3.5 ft [1.07 m]</text>
<path class="grid" fill="none" d="M132,426.0 L140,426.0 L146,433.5 L150,433.5"/>
<text class="ts" x="154" y="428.5" text-anchor="start">Parked cars</text>
<text class="ts" x="154" y="446.5" text-anchor="start">8 ft [2.4 m]</text>
<path class="axis" fill="none" d="M36,246 L26,246 L26,358.5 L36,358.5"/>
<text class="tb" x="20" y="302.2" text-anchor="middle" transform="rotate(-90 20 302.2)">Usable</text>
<text class="tb" x="10" y="492" text-anchor="start">Usable: about 12.4 ft [3.78 m]</text>
<text class="ts" x="10" y="511" text-anchor="start">about 112 riders a minute</text>
<text class="ts" x="10" y="538" text-anchor="start">Not usable: parked cars, the door zone,</text>
<text class="ts" x="10" y="557" text-anchor="start">the oncoming lanes, protected bike</text>
<text class="ts" x="10" y="576" text-anchor="start">lanes.</text>
</svg>
</div>
<figcaption>A segment is drawn once for both directions, so the map shows the narrower direction's figure. {c("rm_flow_code")}</figcaption>
</figure><ul>
<li><strong>Own side only.</strong> Corkers hold the cross streets, not the oncoming traffic. So on a
two-way street the ride has its own travel lanes and the painted bike lane on its side. It never counts
the oncoming lanes or a shared center turn lane.</li>
<li><strong>The narrower direction.</strong> The map does not know which way a ride will go, so a
two-way segment shows its narrower direction.</li>
<li><strong>One-way streets</strong> give every travel lane and every painted bike lane that runs with
traffic. A contraflow lane is not counted.</li>
<li><strong>Parked cars are never usable.</strong> Where OpenStreetMap shows parking but no width, a
parallel parking lane takes 8 ft [2.4 m] a side (our default, in line with design guides {c("nacto_lane_width", "nchrp766")}).</li>
<li><strong>Door zone.</strong> A painted bike lane beside parked cars loses 3.5 ft [1.07 m], the swing of
an opened car door. A painted lane with no width given counts as 5 ft [1.5 m].</li>
<li><strong>Protected bike lanes are never usable.</strong></li>
<li><strong>A lane with no width given</strong> counts as 11 ft [3.35 m] (our default; the top of current guidance {c("nacto_lane_width")}). A street with no lane count
is read by its road class: one lane each way on most streets, two each way on a main road (primary, trunk or motorway), and one lane in all on a service road or track.</li>
<li><strong>In DC</strong>, the District's own Roadway Block data comes first {c("ddot_roadway_block")}: lanes by
direction, lane widths, bike lanes and parking. A way along several blocks takes its narrowest block.
Bus lanes count.</li>
<li><strong>Reversible lanes count as zero</strong> until each one is checked against current
conditions. Connecticut Avenue NW's ended in 2020, though the data still lists them.</li>
<li><strong>Very wide lanes.</strong> A DC block that records lanes of 16 ft [4.9 m] or more and no
parking is read at 11 ft a lane. Such a "lane" is most likely shared by parked and moving cars.</li>
<li>Outside DC, and where the District's data has no plausible lane width (under 6 ft or over 20 ft),
the width comes from OpenStreetMap {c("osm")}.</li>
</ul>


"""

MAP = f"""<h2 id="map">The map and its bands</h2>
<p>When Mass Ride is chosen, the map colors roads by riders per minute instead of traffic stress. Color
is never the only cue: each band also has its own line width and dash.</p>
{fig.MASSMAP}
<div class="table-wrap" tabindex="0" role="region" aria-label="The four bands on the Mass Ride map">
<table>
<caption>The four bands on the Mass Ride map</caption>
<thead><tr><th scope="col">Riders a minute</th><th scope="col">Band</th><th scope="col">How it is drawn</th></tr></thead>
<tbody>
<tr><th scope="row"><span class="sw" style="background:#d7191c" aria-hidden="true"></span>Under 60</th><td>Bottleneck</td><td>Red, thinnest, short dashes</td></tr>
<tr><th scope="row"><span class="sw" style="background:#f28e2b" aria-hidden="true"></span>60 to 120</th><td>Tight</td><td>Orange, long dashes</td></tr>
<tr><th scope="row"><span class="sw" style="background:#1a9850" aria-hidden="true"></span>120 to 200</th><td>Good</td><td>Green, solid, wider</td></tr>
<tr><th scope="row"><span class="sw" style="background:#6a3d9a" aria-hidden="true"></span>200 and up</th><td>Wide open</td><td>Purple, solid, widest</td></tr>
</tbody>
</table>
</div>
<ul>
<li>The map shows the flat figure, before hills.</li>
<li>At zoom 10 and 11 it shows only wide open roads that run for 0.5 mi [0.8 km] or more. At zoom 12
and 13 it adds good roads. From zoom 14 it shows every road.</li>
<li>Trails, paths, protected bike lanes, painted bike lanes and alleys are not drawn.</li>
<li>A stretch rated Avoid shows only the word "AVOID", with no capacity, at every zoom.</li>
<li>Reviewed hazard reports are drawn as near-black rails beside the road (see
<a href="#hazards">Hazard reports</a>).</li>
<li>On the route, grades past 5% either way have an orange mark and grades past 8% a red one, and routes
avoid them where they can (<a href="/about/routing.html#steep">Steep grades</a>).</li>
<li>The map also shades federal land. If the start, the end or a stop is on federal land, the route
says to check permit requirements for gathering there. In National Park Service areas of the National Capital Region, a demonstration of more than 25 people, or a special event, needs a permit {c("cfr36_796")}. This is information, not legal advice.</li>
</ul>

"""

CHARTS = f"""<h2 id="charts">The three route charts</h2>
<p>A planned Mass Ride shows three charts on one distance axis: riders per minute, corkers needed, and elevation.
Moving along one chart moves the others and the marker on the map {c("rm_mass_charts")}.</p>
{fig.CHARTS}
<p>An AI assistant's connector shows the same flow and corkers in the chat; see <a href="/about/assistants.html#tools">AI assistants</a>.</p>
<ol>
<li><strong>Riders per minute.</strong> The figure along the route, with hills included, filled in the
band colors, with dotted guides at 60, 120 and 200. The narrowest point is marked, and the route reports
it twice: on the flat and with the hills, both read from the same samples, so the figure with the hills is never
above the flat one. Go's route sheet gives a Mass Ride one line, its narrowest point and corkers, adding "Figures cover
DC only." where part of the route is outside DC, and the figures under <strong>Details</strong>. A dashed line shows what the ride size needs (see
<a href="#clearance">Crossing clearance</a>). Stretches rated Avoid show "Avoid", not a number.</li>
<li><strong>Corker load.</strong> Each junction's card, and the Junctions fold, says how many it takes:
"Cork this junction: 2 corkers". The chart shows how many corkers are holding junctions at once, with the front of the
ride at each point, and a tick at each junction that needs corkers. Stretches not checked for junctions
are hatched and labeled "NOT CHECKED". The chart never shows zero where it does not know.</li>
<li><strong>Elevation.</strong> The elevation line {c("usgs_3dep")}, with grades of 5% to 8% and of 8% or more
marked in amber.</li>
</ol>
<p>Under the charts, a fold holds tables of the climbs, the bottlenecks and the junctions, with the
corker load at each.</p>

"""

HILLS = f"""<h2 id="hills">Hills</h2>
<p>Hills slow a group, so a road carries fewer riders a minute on a climb, and a little fewer on a steep descent
{c("rm_flow_code")}.</p>
<figure id="fig-hills" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 334" role="img" aria-labelledby="fig-hills-t fig-hills-d" focusable="false" style="min-width:576px">
<title id="fig-hills-t">How hills lower riders per minute</title>
<desc id="fig-hills-d">A line chart of the share of the flat figure a road keeps, by grade. Uphill past 1%, the group slows: 81% at 3%, 62.5% at 6%, 54% at 8%, never under 30%. Downhill past 4%, riders space out: 83% at 8% down, never under 60%. A dashed comparison line for commuters riding alone (Parkin and Rotheram) falls from 100% at 0% to about 33% at 10%, close to RouteMaker&#x27;s factor up to about 6% and steeper above it.</desc>
<defs><marker id="ah-hills" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="90.0" y1="30" x2="90.0" y2="270"/>
<text class="ts" x="90.0" y="288" text-anchor="middle">-20%</text>
<line class="grid" x1="175.0" y1="30" x2="175.0" y2="270"/>
<text class="ts" x="175.0" y="288" text-anchor="middle">-15%</text>
<line class="grid" x1="260.0" y1="30" x2="260.0" y2="270"/>
<text class="ts" x="260.0" y="288" text-anchor="middle">-10%</text>
<line class="grid" x1="345.0" y1="30" x2="345.0" y2="270"/>
<text class="ts" x="345.0" y="288" text-anchor="middle">-5%</text>
<line class="grid" x1="430.0" y1="30" x2="430.0" y2="270"/>
<text class="ts" x="430.0" y="288" text-anchor="middle">0%</text>
<line class="grid" x1="515.0" y1="30" x2="515.0" y2="270"/>
<text class="ts" x="515.0" y="288" text-anchor="middle">5%</text>
<line class="grid" x1="600.0" y1="30" x2="600.0" y2="270"/>
<text class="ts" x="600.0" y="288" text-anchor="middle">10%</text>
<line class="grid" x1="685.0" y1="30" x2="685.0" y2="270"/>
<text class="ts" x="685.0" y="288" text-anchor="middle">15%</text>
<line class="grid" x1="770.0" y1="30" x2="770.0" y2="270"/>
<text class="ts" x="770.0" y="288" text-anchor="middle">20%</text>
<line class="grid" x1="90" y1="270.0" x2="770" y2="270.0"/>
<text class="ts" x="82" y="274" text-anchor="end">0%</text>
<line class="grid" x1="90" y1="210.0" x2="770" y2="210.0"/>
<text class="ts" x="82" y="214.0" text-anchor="end">25%</text>
<line class="grid" x1="90" y1="150.0" x2="770" y2="150.0"/>
<text class="ts" x="82" y="154.0" text-anchor="end">50%</text>
<line class="grid" x1="90" y1="90.0" x2="770" y2="90.0"/>
<text class="ts" x="82" y="94.0" text-anchor="end">75%</text>
<line class="grid" x1="90" y1="30.0" x2="770" y2="30.0"/>
<text class="ts" x="82" y="34" text-anchor="end">100%</text>
<line class="axis" x1="90" y1="270" x2="770" y2="270"/>
<line class="axis" x1="430.0" y1="30" x2="430.0" y2="270"/>
<path class="ln" d="M90.0,126.0 L91.7,126.0 L93.4,126.0 L95.1,126.0 L96.8,126.0 L98.5,126.0 L100.2,126.0 L101.9,126.0 L103.6,126.0 L105.3,126.0 L107.0,126.0 L108.7,126.0 L110.4,126.0 L112.1,126.0 L113.8,126.0 L115.5,126.0 L117.2,126.0 L118.9,126.0 L120.6,126.0 L122.3,126.0 L124.0,126.0 L125.7,126.0 L127.4,126.0 L129.1,126.0 L130.8,126.0 L132.5,126.0 L134.2,126.0 L135.9,125.9 L137.6,125.4 L139.3,125.0 L141.0,124.5 L142.7,124.1 L144.4,123.7 L146.1,123.2 L147.8,122.8 L149.5,122.3 L151.2,121.9 L152.9,121.4 L154.6,120.9 L156.3,120.5 L158.0,120.0 L159.7,119.5 L161.4,119.1 L163.1,118.6 L164.8,118.1 L166.5,117.6 L168.2,117.1 L169.9,116.6 L171.6,116.2 L173.3,115.7 L175.0,115.2 L176.7,114.7 L178.4,114.2 L180.1,113.6 L181.8,113.1 L183.5,112.6 L185.2,112.1 L186.9,111.6 L188.6,111.1 L190.3,110.5 L192.0,110.0 L193.7,109.5 L195.4,108.9 L197.1,108.4 L198.8,107.8 L200.5,107.3 L202.2,106.7 L203.9,106.2 L205.6,105.6 L207.3,105.1 L209.0,104.5 L210.7,103.9 L212.4,103.3 L214.1,102.8 L215.8,102.2 L217.5,101.6 L219.2,101.0 L220.9,100.4 L222.6,99.8 L224.3,99.2 L226.0,98.6 L227.7,98.0 L229.4,97.3 L231.1,96.7 L232.8,96.1 L234.5,95.5 L236.2,94.8 L237.9,94.2 L239.6,93.5 L241.3,92.9 L243.0,92.2 L244.7,91.6 L246.4,90.9 L248.1,90.2 L249.8,89.5 L251.5,88.9 L253.2,88.2 L254.9,87.5 L256.6,86.8 L258.3,86.1 L260.0,85.4 L261.7,84.7 L263.4,84.0 L265.1,83.2 L266.8,82.5 L268.5,81.8 L270.2,81.0 L271.9,80.3 L273.6,79.5 L275.3,78.8 L277.0,78.0 L278.7,77.2 L280.4,76.5 L282.1,75.7 L283.8,74.9 L285.5,74.1 L287.2,73.3 L288.9,72.5 L290.6,71.7 L292.3,70.8 L294.0,70.0 L295.7,69.2 L297.4,68.3 L299.1,67.5 L300.8,66.6 L302.5,65.7 L304.2,64.9 L305.9,64.0 L307.6,63.1 L309.3,62.2 L311.0,61.3 L312.7,60.4 L314.4,59.5 L316.1,58.5 L317.8,57.6 L319.5,56.7 L321.2,55.7 L322.9,54.8 L324.6,53.8 L326.3,52.8 L328.0,51.8 L329.7,50.8 L331.4,49.8 L333.1,48.8 L334.8,47.8 L336.5,46.7 L338.2,45.7 L339.9,44.6 L341.6,43.6 L343.3,42.5 L345.0,41.4 L346.7,40.3 L348.4,39.2 L350.1,38.1 L351.8,37.0 L353.5,35.9 L355.2,34.7 L356.9,33.5 L358.6,32.4 L360.3,31.2 L362.0,30.0 L363.7,30.0 L365.4,30.0 L367.1,30.0 L368.8,30.0 L370.5,30.0 L372.2,30.0 L373.9,30.0 L375.6,30.0 L377.3,30.0 L379.0,30.0 L380.7,30.0 L382.4,30.0 L384.1,30.0 L385.8,30.0 L387.5,30.0 L389.2,30.0 L390.9,30.0 L392.6,30.0 L394.3,30.0 L396.0,30.0 L397.7,30.0 L399.4,30.0 L401.1,30.0 L402.8,30.0 L404.5,30.0 L406.2,30.0 L407.9,30.0 L409.6,30.0 L411.3,30.0 L413.0,30.0 L414.7,30.0 L416.4,30.0 L418.1,30.0 L419.8,30.0 L421.5,30.0 L423.2,30.0 L424.9,30.0 L426.6,30.0 L428.3,30.0 L430.0,30.0 L431.7,30.0 L433.4,30.0 L435.1,30.0 L436.8,30.0 L438.5,30.0 L440.2,30.0 L441.9,30.0 L443.6,30.0 L445.3,30.0 L447.0,30.0 L448.7,32.8 L450.4,35.6 L452.1,38.3 L453.8,41.0 L455.5,43.6 L457.2,46.1 L458.9,48.6 L460.6,51.0 L462.3,53.4 L464.0,55.7 L465.7,58.0 L467.4,60.2 L469.1,62.4 L470.8,64.5 L472.5,66.6 L474.2,68.7 L475.9,70.7 L477.6,72.6 L479.3,74.6 L481.0,76.5 L482.7,78.3 L484.4,80.1 L486.1,81.9 L487.8,83.7 L489.5,85.4 L491.2,87.1 L492.9,88.7 L494.6,90.4 L496.3,92.0 L498.0,93.5 L499.7,95.1 L501.4,96.6 L503.1,98.1 L504.8,99.5 L506.5,101.0 L508.2,102.4 L509.9,103.8 L511.6,105.2 L513.3,106.5 L515.0,107.8 L516.7,109.1 L518.4,110.4 L520.1,111.7 L521.8,112.9 L523.5,114.2 L525.2,115.4 L526.9,116.5 L528.6,117.7 L530.3,118.9 L532.0,120.0 L533.7,121.1 L535.4,122.2 L537.1,123.3 L538.8,124.4 L540.5,125.4 L542.2,126.5 L543.9,127.5 L545.6,128.5 L547.3,129.5 L549.0,130.5 L550.7,131.4 L552.4,132.4 L554.1,133.3 L555.8,134.3 L557.5,135.2 L559.2,136.1 L560.9,137.0 L562.6,137.8 L564.3,138.7 L566.0,139.6 L567.7,140.4 L569.4,141.2 L571.1,142.1 L572.8,142.9 L574.5,143.7 L576.2,144.5 L577.9,145.3 L579.6,146.0 L581.3,146.8 L583.0,147.6 L584.7,148.3 L586.4,149.0 L588.1,149.8 L589.8,150.5 L591.5,151.2 L593.2,151.9 L594.9,152.6 L596.6,153.3 L598.3,153.9 L600.0,154.6 L601.7,155.3 L603.4,155.9 L605.1,156.6 L606.8,157.2 L608.5,157.9 L610.2,158.5 L611.9,159.1 L613.6,159.7 L615.3,160.3 L617.0,160.9 L618.7,161.5 L620.4,162.1 L622.1,162.7 L623.8,163.2 L625.5,163.8 L627.2,164.4 L628.9,164.9 L630.6,165.5 L632.3,166.0 L634.0,166.6 L635.7,167.1 L637.4,167.6 L639.1,168.1 L640.8,168.6 L642.5,169.2 L644.2,169.7 L645.9,170.2 L647.6,170.7 L649.3,171.2 L651.0,171.6 L652.7,172.1 L654.4,172.6 L656.1,173.1 L657.8,173.5 L659.5,174.0 L661.2,174.5 L662.9,174.9 L664.6,175.4 L666.3,175.8 L668.0,176.2 L669.7,176.7 L671.4,177.1 L673.1,177.6 L674.8,178.0 L676.5,178.4 L678.2,178.8 L679.9,179.2 L681.6,179.6 L683.3,180.0 L685.0,180.4 L686.7,180.8 L688.4,181.2 L690.1,181.6 L691.8,182.0 L693.5,182.4 L695.2,182.8 L696.9,183.2 L698.6,183.5 L700.3,183.9 L702.0,184.3 L703.7,184.7 L705.4,185.0 L707.1,185.4 L708.8,185.7 L710.5,186.1 L712.2,186.4 L713.9,186.8 L715.6,187.1 L717.3,187.5 L719.0,187.8 L720.7,188.1 L722.4,188.5 L724.1,188.8 L725.8,189.1 L727.5,189.5 L729.2,189.8 L730.9,190.1 L732.6,190.4 L734.3,190.7 L736.0,191.1 L737.7,191.4 L739.4,191.7 L741.1,192.0 L742.8,192.3 L744.5,192.6 L746.2,192.9 L747.9,193.2 L749.6,193.5 L751.3,193.8 L753.0,194.1 L754.7,194.3 L756.4,194.6 L758.1,194.9 L759.8,195.2 L761.5,195.5 L763.2,195.7 L764.9,196.0 L766.6,196.3 L768.3,196.6 L770.0,196.8"/>
<path class="ln2" d="M430.0,30.0 L431.7,31.6 L433.4,33.2 L435.1,34.8 L436.8,36.4 L438.5,38.0 L440.2,39.6 L441.9,41.2 L443.6,42.8 L445.3,44.4 L447.0,46.0 L448.7,47.6 L450.4,49.2 L452.1,50.8 L453.8,52.4 L455.5,54.0 L457.2,55.6 L458.9,57.2 L460.6,58.8 L462.3,60.4 L464.0,62.0 L465.7,63.6 L467.4,65.2 L469.1,66.8 L470.8,68.4 L472.5,70.0 L474.2,71.6 L475.9,73.1 L477.6,74.7 L479.3,76.3 L481.0,77.9 L482.7,79.5 L484.4,81.1 L486.1,82.7 L487.8,84.3 L489.5,85.9 L491.2,87.5 L492.9,89.1 L494.6,90.7 L496.3,92.3 L498.0,93.9 L499.7,95.5 L501.4,97.1 L503.1,98.7 L504.8,100.3 L506.5,101.9 L508.2,103.5 L509.9,105.1 L511.6,106.7 L513.3,108.3 L515.0,109.9 L516.7,111.5 L518.4,113.1 L520.1,114.7 L521.8,116.3 L523.5,117.9 L525.2,119.5 L526.9,121.1 L528.6,122.7 L530.3,124.3 L532.0,125.9 L533.7,127.5 L535.4,129.1 L537.1,130.7 L538.8,132.3 L540.5,133.9 L542.2,135.5 L543.9,137.1 L545.6,138.7 L547.3,140.3 L549.0,141.9 L550.7,143.5 L552.4,145.1 L554.1,146.7 L555.8,148.3 L557.5,149.9 L559.2,151.5 L560.9,153.1 L562.6,154.7 L564.3,156.3 L566.0,157.9 L567.7,159.4 L569.4,161.0 L571.1,162.6 L572.8,164.2 L574.5,165.8 L576.2,167.4 L577.9,169.0 L579.6,170.6 L581.3,172.2 L583.0,173.8 L584.7,175.4 L586.4,177.0 L588.1,178.6 L589.8,180.2 L591.5,181.8 L593.2,183.4 L594.9,185.0 L596.6,186.6 L598.3,188.2 L600.0,189.8"/>
<circle cx="481.0" cy="76.5" r="4" class="fillacc"/>
<text class="ts" x="487.0" y="68.4516129032258" text-anchor="start">3%: 81%</text>
<circle cx="532.0" cy="120.0" r="4" class="fillacc"/>
<text class="ts" x="538.0" y="112.0" text-anchor="start">6%: 62.5%</text>
<circle cx="566.0" cy="139.6" r="4" class="fillacc"/>
<text class="ts" x="572.0" y="131.56521739130434" text-anchor="start">8%: 54%</text>
<circle cx="294.0" cy="70.0" r="4" class="fillacc"/>
<text class="ts" x="294.0" y="90.0" text-anchor="middle">-8%: 83%</text>
<text class="ts" x="753.0" y="214.0" text-anchor="end">floor 30%</text>
<text class="ts" x="107.0" y="118.0" text-anchor="start">floor 60%</text>
<text class="tb" x="260.0" y="44" text-anchor="middle">Downhill: riders space out</text>
<text class="tb" x="600.0" y="44" text-anchor="middle">Uphill: the group slows</text>
<path class="ln" d="M100,316 L140,316"/>
<text class="ts" x="148" y="320" text-anchor="start">RouteMaker&#x27;s factor (full, after 490 ft [150 m] of climb)</text>
<path class="ln2" d="M480,316 L520,316"/>
<text class="ts" x="528" y="320" text-anchor="start">Commuters, Parkin and Rotheram (2010)</text>
<text class="ts" x="430.0" y="300" text-anchor="middle">Grade, in the direction ridden</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 498" role="img" aria-labelledby="fig-hills-n-t fig-hills-n-d" focusable="false">
<title id="fig-hills-n-t">How hills lower riders per minute</title>
<desc id="fig-hills-n-d">A line chart of the share of the flat figure a road keeps, by grade. Uphill past 1%, the group slows: 81% at 3%, 62.5% at 6%, 54% at 8%, never under 30%. Downhill past 4%, riders space out: 83% at 8% down, never under 60%. A dashed comparison line for commuters riding alone (Parkin and Rotheram) falls from 100% at 0% to about 33% at 10%, close to RouteMaker&#x27;s factor up to about 6% and steeper above it.</desc>
<defs><marker id="ah-hills-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="50.0" y1="70" x2="50.0" y2="340"/>
<text class="ts" x="50.0" y="360" text-anchor="start">-20%</text>
<line class="grid" x1="113.5" y1="70" x2="113.5" y2="340"/>
<text class="ts" x="113.5" y="360" text-anchor="middle">-10%</text>
<line class="grid" x1="177.0" y1="70" x2="177.0" y2="340"/>
<text class="ts" x="177.0" y="360" text-anchor="middle">0%</text>
<line class="grid" x1="240.5" y1="70" x2="240.5" y2="340"/>
<text class="ts" x="240.5" y="360" text-anchor="middle">10%</text>
<line class="grid" x1="304.0" y1="70" x2="304.0" y2="340"/>
<text class="ts" x="304.0" y="360" text-anchor="end">20%</text>
<line class="grid" x1="50" y1="340.0" x2="304" y2="340.0"/>
<line class="grid" x1="50" y1="272.5" x2="304" y2="272.5"/>
<line class="grid" x1="50" y1="205.0" x2="304" y2="205.0"/>
<line class="grid" x1="50" y1="137.5" x2="304" y2="137.5"/>
<line class="grid" x1="50" y1="70.0" x2="304" y2="70.0"/>
<text class="ts" x="42" y="345" text-anchor="end">0%</text>
<text class="ts" x="42" y="210.0" text-anchor="end">50%</text>
<text class="ts" x="42" y="75" text-anchor="end">100%</text>
<line class="axis" x1="50" y1="340" x2="304" y2="340"/>
<line class="axis" x1="177.0" y1="70" x2="177.0" y2="340"/>
<path class="ln" d="M50.0,178.0 L50.6,178.0 L51.3,178.0 L51.9,178.0 L52.5,178.0 L53.2,178.0 L53.8,178.0 L54.4,178.0 L55.1,178.0 L55.7,178.0 L56.4,178.0 L57.0,178.0 L57.6,178.0 L58.3,178.0 L58.9,178.0 L59.5,178.0 L60.2,178.0 L60.8,178.0 L61.4,178.0 L62.1,178.0 L62.7,178.0 L63.3,178.0 L64.0,178.0 L64.6,178.0 L65.2,178.0 L65.9,178.0 L66.5,178.0 L67.1,177.8 L67.8,177.3 L68.4,176.9 L69.0,176.4 L69.7,175.9 L70.3,175.4 L71.0,174.9 L71.6,174.4 L72.2,173.8 L72.9,173.3 L73.5,172.8 L74.1,172.3 L74.8,171.8 L75.4,171.2 L76.0,170.7 L76.7,170.2 L77.3,169.7 L77.9,169.1 L78.6,168.6 L79.2,168.0 L79.8,167.5 L80.5,166.9 L81.1,166.4 L81.8,165.8 L82.4,165.2 L83.0,164.7 L83.7,164.1 L84.3,163.5 L84.9,163.0 L85.6,162.4 L86.2,161.8 L86.8,161.2 L87.5,160.6 L88.1,160.0 L88.7,159.4 L89.4,158.8 L90.0,158.2 L90.6,157.6 L91.3,156.9 L91.9,156.3 L92.5,155.7 L93.2,155.1 L93.8,154.4 L94.5,153.8 L95.1,153.1 L95.7,152.5 L96.4,151.8 L97.0,151.2 L97.6,150.5 L98.3,149.9 L98.9,149.2 L99.5,148.5 L100.2,147.8 L100.8,147.1 L101.4,146.5 L102.1,145.8 L102.7,145.1 L103.3,144.3 L104.0,143.6 L104.6,142.9 L105.2,142.2 L105.9,141.5 L106.5,140.7 L107.2,140.0 L107.8,139.3 L108.4,138.5 L109.1,137.8 L109.7,137.0 L110.3,136.2 L111.0,135.5 L111.6,134.7 L112.2,133.9 L112.9,133.1 L113.5,132.3 L114.1,131.5 L114.8,130.7 L115.4,129.9 L116.0,129.1 L116.7,128.2 L117.3,127.4 L117.9,126.6 L118.6,125.7 L119.2,124.9 L119.8,124.0 L120.5,123.1 L121.1,122.3 L121.8,121.4 L122.4,120.5 L123.0,119.6 L123.7,118.7 L124.3,117.8 L124.9,116.9 L125.6,115.9 L126.2,115.0 L126.8,114.1 L127.5,113.1 L128.1,112.2 L128.7,111.2 L129.4,110.2 L130.0,109.2 L130.6,108.2 L131.3,107.2 L131.9,106.2 L132.6,105.2 L133.2,104.2 L133.8,103.2 L134.5,102.1 L135.1,101.1 L135.7,100.0 L136.4,98.9 L137.0,97.8 L137.6,96.8 L138.3,95.7 L138.9,94.5 L139.5,93.4 L140.2,92.3 L140.8,91.2 L141.4,90.0 L142.1,88.8 L142.7,87.7 L143.3,86.5 L144.0,85.3 L144.6,84.1 L145.2,82.9 L145.9,81.6 L146.5,80.4 L147.2,79.1 L147.8,77.9 L148.4,76.6 L149.1,75.3 L149.7,74.0 L150.3,72.7 L151.0,71.3 L151.6,70.0 L152.2,70.0 L152.9,70.0 L153.5,70.0 L154.1,70.0 L154.8,70.0 L155.4,70.0 L156.0,70.0 L156.7,70.0 L157.3,70.0 L157.9,70.0 L158.6,70.0 L159.2,70.0 L159.9,70.0 L160.5,70.0 L161.1,70.0 L161.8,70.0 L162.4,70.0 L163.0,70.0 L163.7,70.0 L164.3,70.0 L164.9,70.0 L165.6,70.0 L166.2,70.0 L166.8,70.0 L167.5,70.0 L168.1,70.0 L168.7,70.0 L169.4,70.0 L170.0,70.0 L170.7,70.0 L171.3,70.0 L171.9,70.0 L172.6,70.0 L173.2,70.0 L173.8,70.0 L174.5,70.0 L175.1,70.0 L175.7,70.0 L176.4,70.0 L177.0,70.0 L177.6,70.0 L178.3,70.0 L178.9,70.0 L179.5,70.0 L180.2,70.0 L180.8,70.0 L181.4,70.0 L182.1,70.0 L182.7,70.0 L183.3,70.0 L184.0,73.2 L184.6,76.3 L185.3,79.4 L185.9,82.4 L186.5,85.3 L187.2,88.1 L187.8,90.9 L188.4,93.6 L189.1,96.3 L189.7,98.9 L190.3,101.5 L191.0,104.0 L191.6,106.4 L192.2,108.8 L192.9,111.2 L193.5,113.5 L194.1,115.7 L194.8,118.0 L195.4,120.1 L196.1,122.3 L196.7,124.3 L197.3,126.4 L198.0,128.4 L198.6,130.4 L199.2,132.3 L199.9,134.2 L200.5,136.1 L201.1,137.9 L201.8,139.7 L202.4,141.5 L203.0,143.2 L203.7,144.9 L204.3,146.6 L204.9,148.2 L205.6,149.9 L206.2,151.5 L206.8,153.0 L207.5,154.6 L208.1,156.1 L208.8,157.6 L209.4,159.0 L210.0,160.5 L210.7,161.9 L211.3,163.3 L211.9,164.7 L212.6,166.0 L213.2,167.4 L213.8,168.7 L214.5,170.0 L215.1,171.2 L215.7,172.5 L216.4,173.7 L217.0,175.0 L217.6,176.2 L218.3,177.3 L218.9,178.5 L219.5,179.7 L220.2,180.8 L220.8,181.9 L221.4,183.0 L222.1,184.1 L222.7,185.2 L223.4,186.2 L224.0,187.3 L224.6,188.3 L225.3,189.3 L225.9,190.3 L226.5,191.3 L227.2,192.3 L227.8,193.3 L228.4,194.2 L229.1,195.2 L229.7,196.1 L230.3,197.0 L231.0,197.9 L231.6,198.8 L232.2,199.7 L232.9,200.5 L233.5,201.4 L234.2,202.2 L234.8,203.1 L235.4,203.9 L236.1,204.7 L236.7,205.5 L237.3,206.3 L238.0,207.1 L238.6,207.9 L239.2,208.7 L239.9,209.4 L240.5,210.2 L241.1,210.9 L241.8,211.7 L242.4,212.4 L243.0,213.1 L243.7,213.8 L244.3,214.5 L244.9,215.2 L245.6,215.9 L246.2,216.6 L246.8,217.3 L247.5,217.9 L248.1,218.6 L248.8,219.2 L249.4,219.9 L250.0,220.5 L250.7,221.2 L251.3,221.8 L251.9,222.4 L252.6,223.0 L253.2,223.6 L253.8,224.2 L254.5,224.8 L255.1,225.4 L255.7,226.0 L256.4,226.6 L257.0,227.1 L257.6,227.7 L258.3,228.2 L258.9,228.8 L259.6,229.3 L260.2,229.9 L260.8,230.4 L261.5,231.0 L262.1,231.5 L262.7,232.0 L263.4,232.5 L264.0,233.0 L264.6,233.5 L265.3,234.0 L265.9,234.5 L266.5,235.0 L267.2,235.5 L267.8,236.0 L268.4,236.5 L269.1,236.9 L269.7,237.4 L270.3,237.9 L271.0,238.3 L271.6,238.8 L272.2,239.3 L272.9,239.7 L273.5,240.1 L274.2,240.6 L274.8,241.0 L275.4,241.5 L276.1,241.9 L276.7,242.3 L277.3,242.7 L278.0,243.2 L278.6,243.6 L279.2,244.0 L279.9,244.4 L280.5,244.8 L281.1,245.2 L281.8,245.6 L282.4,246.0 L283.0,246.4 L283.7,246.8 L284.3,247.2 L284.9,247.5 L285.6,247.9 L286.2,248.3 L286.9,248.7 L287.5,249.0 L288.1,249.4 L288.8,249.8 L289.4,250.1 L290.0,250.5 L290.7,250.8 L291.3,251.2 L291.9,251.5 L292.6,251.9 L293.2,252.2 L293.8,252.6 L294.5,252.9 L295.1,253.2 L295.7,253.6 L296.4,253.9 L297.0,254.2 L297.6,254.6 L298.3,254.9 L298.9,255.2 L299.6,255.5 L300.2,255.8 L300.8,256.1 L301.5,256.5 L302.1,256.8 L302.7,257.1 L303.4,257.4 L304.0,257.7"/>
<path class="ln2" d="M177.0,70.0 L177.6,71.8 L178.3,73.6 L178.9,75.4 L179.5,77.2 L180.2,79.0 L180.8,80.8 L181.4,82.6 L182.1,84.4 L182.7,86.2 L183.3,88.0 L184.0,89.8 L184.6,91.6 L185.3,93.4 L185.9,95.2 L186.5,97.0 L187.2,98.8 L187.8,100.6 L188.4,102.4 L189.1,104.2 L189.7,106.0 L190.3,107.8 L191.0,109.6 L191.6,111.4 L192.2,113.1 L192.9,114.9 L193.5,116.7 L194.1,118.5 L194.8,120.3 L195.4,122.1 L196.1,123.9 L196.7,125.7 L197.3,127.5 L198.0,129.3 L198.6,131.1 L199.2,132.9 L199.9,134.7 L200.5,136.5 L201.1,138.3 L201.8,140.1 L202.4,141.9 L203.0,143.7 L203.7,145.5 L204.3,147.3 L204.9,149.1 L205.6,150.9 L206.2,152.7 L206.8,154.5 L207.5,156.3 L208.1,158.1 L208.8,159.9 L209.4,161.7 L210.0,163.5 L210.7,165.3 L211.3,167.1 L211.9,168.9 L212.6,170.7 L213.2,172.5 L213.8,174.3 L214.5,176.1 L215.1,177.9 L215.7,179.7 L216.4,181.5 L217.0,183.3 L217.6,185.1 L218.3,186.9 L218.9,188.7 L219.5,190.5 L220.2,192.3 L220.8,194.1 L221.4,195.9 L222.1,197.7 L222.7,199.4 L223.4,201.2 L224.0,203.0 L224.6,204.8 L225.3,206.6 L225.9,208.4 L226.5,210.2 L227.2,212.0 L227.8,213.8 L228.4,215.6 L229.1,217.4 L229.7,219.2 L230.3,221.0 L231.0,222.8 L231.6,224.6 L232.2,226.4 L232.9,228.2 L233.5,230.0 L234.2,231.8 L234.8,233.6 L235.4,235.4 L236.1,237.2 L236.7,239.0 L237.3,240.8 L238.0,242.6 L238.6,244.4 L239.2,246.2 L239.9,248.0 L240.5,249.8"/>
<circle cx="196.1" cy="122.3" r="4" class="fillacc"/>
<text class="ts" x="203.1" y="115.3" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">3%: 81%</text>
<circle cx="215.1" cy="171.2" r="4" class="fillacc"/>
<text class="ts" x="222.1" y="164.2" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">6%: 62.5%</text>
<circle cx="227.8" cy="193.3" r="4" class="fillacc"/>
<text class="ts" x="234.8" y="186.3" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">8%: 54%</text>
<circle cx="126.2" cy="115.0" r="4" class="fillacc"/>
<text class="ts" x="118.2" y="107.0" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">-8%: 83%</text>
<text class="ts" x="297.6" y="279.0" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">floor 30%</text>
<text class="ts" x="56.4" y="200.0" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">floor 60%</text>
<text class="tb" x="113.5" y="22" text-anchor="middle">Downhill:</text>
<text class="ts" x="113.5" y="42" text-anchor="middle">riders space out</text>
<text class="tb" x="240.5" y="22" text-anchor="middle">Uphill:</text>
<text class="ts" x="240.5" y="42" text-anchor="middle">the group slows</text>
<text class="ts" x="160" y="386" text-anchor="middle">Grade, in the direction ridden</text>
<path class="ln" d="M10,416 L46,416"/>
<text class="ts" x="56" y="421" text-anchor="start">RouteMaker&#x27;s factor (full, after</text>
<text class="ts" x="56" y="440" text-anchor="start">490 ft [150 m] of climb)</text>
<path class="ln2" d="M10,466 L46,466"/>
<text class="ts" x="56" y="471" text-anchor="start">Commuters, Parkin and</text>
<text class="ts" x="56" y="490" text-anchor="start">Rotheram (2010)</text>
</svg>
</div>
<figcaption>The climb factor builds up over the first 490 ft [150 m] of a climb, so a short ramp costs little. {c("rm_flow_code", "parkin2010")}</figcaption>
</figure><ul>
<li><strong>Climbing</strong> past 1%, the group slows. The factor is 1 ÷ (1 + 12 × (grade − 1%)): 81% at
3%, 62.5% at 6%, 54% at 8%, and never under 30%. It builds up over the first 490 ft [150 m] of a climb,
so a short ramp costs little and a long climb costs the full amount.</li>
<li><strong>Descending</strong> past 4%, riders brake and leave more room. The factor is
1 ÷ (1 + 5 × (grade − 4%)): 83% at 8% down, and never under 60%. The pace is not raised.</li>
</ul>

<p>Neither factor comes from a measurement. The climb factor agrees with a study of commuters up to about
6%, and is gentler above that {c("parkin2010")}. No study of spacing on descents was found.</p>

"""

HAZARDS = """<h2 id="hazards">Hazard reports</h2>
<p>Riders can mark stretches where rides have had problems. These reports are for Mass Ride only.</p>
<ul>
<li>A signed-in rider who is allowed to suggest changes picks a level and says what happened, in up to
500 characters (our default).</li>
<li><strong>Caution:</strong> riders have had problems here; take care. Drawn as a dotted rail.</li>
<li><strong>Warning:</strong> riders have had serious problems here. Drawn as a dash-dot rail.</li>
<li>Nothing shows until a reviewer approves it. A reviewer can also delete it, or put it to the
community as a poll.</li>
<li>Both levels stay routable. They warn; they do not steer the route. Only Avoid takes a stretch out.</li>
<li>A stretch already rated Avoid cannot be reported: the map shows only "AVOID" there.</li>
<li>Approved hazards are named in the legend, the road panel and the route's directions.</li>
<li>Privacy: what you write is shown publicly once a reviewer approves it, beside the road on the map, and it may be posted in a public poll on RouteMaker's Discord. Your name and account are never shown. The report is kept by road: the spot you clicked is checked to be within 98 ft [30 m] of
the road, then dropped. Each rider can have at most 20 open reports, and one per road piece (our defaults). More: the <a href="/privacy">privacy page</a>.</li>
</ul>

"""

CHECK = f"""<h2 id="check">The literature check</h2>
<p>After the app was built, each of its constants was checked against published bicycle flow studies {c("rm_flow_calibration")}. They
all study everyday traffic, not mass rides, and their capacities vary about threefold. So they show whether a figure
is plausible, not its exact value.</p>
<figure id="fig-evidence" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 356" role="img" aria-labelledby="fig-evidence-t fig-evidence-d" focusable="false" style="min-width:576px">
<title id="fig-evidence-t">RouteMaker&#x27;s figure against published bicycle flows</title>
<desc id="fig-evidence-d">Range bars of riders a minute per foot of width from ten published results. Field counts: FHWA 1998 signal queues 5.6 to 8.3; Buch and Greibe 2014 7.6; field counts tabled by Kaths 2025 7.6 to 7.8; Seriani 2015 Santiago 10.5 to 11.8; Yuan 2019 11.1 to 11.8; Seriani 2015 London 21.9. Experiments: Guo 2021 9.1; Guo 2024 14.0 to 15.8; experiments tabled by Kaths 2025 18.3 to 22.9; Wierbos 2019 20.3. RouteMaker&#x27;s figure, 9.0 per foot (29.5 per meter), is marked with a dashed line, in the lower half of the field counts and below every experiment.</desc>
<defs><marker id="ah-evidence" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="300.0" y1="8" x2="300.0" y2="274"/>
<text class="ts" x="300.0" y="290" text-anchor="middle">0</text>
<line class="grid" x1="378.3" y1="8" x2="378.3" y2="274"/>
<text class="ts" x="378.3333333333333" y="290" text-anchor="middle">4</text>
<line class="grid" x1="456.7" y1="8" x2="456.7" y2="274"/>
<text class="ts" x="456.66666666666663" y="290" text-anchor="middle">8</text>
<line class="grid" x1="535.0" y1="8" x2="535.0" y2="274"/>
<text class="ts" x="535.0" y="290" text-anchor="middle">12</text>
<line class="grid" x1="613.3" y1="8" x2="613.3" y2="274"/>
<text class="ts" x="613.3333333333333" y="290" text-anchor="middle">16</text>
<line class="grid" x1="691.7" y1="8" x2="691.7" y2="274"/>
<text class="ts" x="691.6666666666667" y="290" text-anchor="middle">20</text>
<line class="grid" x1="770.0" y1="8" x2="770.0" y2="274"/>
<text class="ts" x="770.0" y="290" text-anchor="middle">24</text>
<text class="t" x="290" y="27" text-anchor="end">FHWA 1998, signal queues</text>
<rect x="409.7" y="16" width="52.9" height="14" class="fillacc"/>
<text class="ts" x="470.5416666666667" y="27" text-anchor="start">5.6 to 8.3</text>
<text class="t" x="290" y="53" text-anchor="end">Buch and Greibe 2014, Copenhagen</text>
<rect x="445.8" y="42" width="6.0" height="14" class="fillacc"/>
<text class="ts" x="456.83333333333337" y="53" text-anchor="start">7.6</text>
<text class="t" x="290" y="79" text-anchor="end">Kaths 2025, field counts tabled</text>
<rect x="445.8" y="68" width="6.0" height="14" class="fillacc"/>
<text class="ts" x="460.75" y="79" text-anchor="start">7.6 to 7.8</text>
<text class="t" x="290" y="105" text-anchor="end">Guo 2021, wide track</text>
<rect x="475.2" y="94" width="6.0" height="14" class="bxa"/>
<text class="ts" x="486.20833333333337" y="105" text-anchor="start">9.1 (experiment)</text>
<text class="t" x="290" y="131" text-anchor="end">Seriani 2015, Santiago</text>
<rect x="505.6" y="120" width="25.5" height="14" class="fillacc"/>
<text class="ts" x="539.0833333333334" y="131" text-anchor="start">10.5 to 11.8</text>
<text class="t" x="290" y="157" text-anchor="end">Yuan 2019, Amsterdam signal</text>
<rect x="517.4" y="146" width="13.7" height="14" class="fillacc"/>
<text class="ts" x="539.0833333333334" y="157" text-anchor="start">11.1 to 11.8</text>
<text class="t" x="290" y="183" text-anchor="end">Guo 2024, bottleneck</text>
<rect x="574.2" y="172" width="35.2" height="14" class="bxa"/>
<text class="ts" x="617.4166666666667" y="183" text-anchor="start">14 to 15.8 (experiment)</text>
<text class="t" x="290" y="209" text-anchor="end">Kaths 2025, experiments tabled</text>
<rect x="658.4" y="198" width="90.1" height="14" class="bxa"/>
<text class="ts" x="650.375" y="209" text-anchor="end">18.3 to 22.9 (experiment)</text>
<text class="t" x="290" y="235" text-anchor="end">Wierbos 2019, extra width</text>
<rect x="694.5" y="224" width="6.0" height="14" class="bxa"/>
<text class="ts" x="686.5416666666667" y="235" text-anchor="end">20.3 (experiment)</text>
<text class="t" x="290" y="261" text-anchor="end">Seriani 2015, London</text>
<rect x="725.9" y="250" width="6.0" height="14" class="fillacc"/>
<text class="ts" x="717.875" y="261" text-anchor="end">21.9</text>
<path class="ln2" d="M476.2,4 L476.2,278"/>
<text class="tb" x="480.25" y="306" text-anchor="start">RouteMaker: 9.0</text>
<text class="ts" x="535.0" y="344" text-anchor="middle">Riders a minute per foot of width (× 3.28 for per meter)</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 606" role="img" aria-labelledby="fig-evidence-n-t fig-evidence-n-d" focusable="false">
<title id="fig-evidence-n-t">RouteMaker&#x27;s figure against published bicycle flows</title>
<desc id="fig-evidence-n-d">Range bars of riders a minute per foot of width from ten published results. Field counts: FHWA 1998 signal queues 5.6 to 8.3; Buch and Greibe 2014 7.6; field counts tabled by Kaths 2025 7.6 to 7.8; Seriani 2015 Santiago 10.5 to 11.8; Yuan 2019 11.1 to 11.8; Seriani 2015 London 21.9. Experiments: Guo 2021 9.1; Guo 2024 14.0 to 15.8; experiments tabled by Kaths 2025 18.3 to 22.9; Wierbos 2019 20.3. RouteMaker&#x27;s figure, 9.0 per foot (29.5 per meter), is marked with a dashed line, in the lower half of the field counts and below every experiment.</desc>
<defs><marker id="ah-evidence-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="12.0" y1="8" x2="12.0" y2="510"/>
<text class="ts" x="12.0" y="528" text-anchor="middle">0</text>
<line class="grid" x1="60.0" y1="8" x2="60.0" y2="510"/>
<text class="ts" x="60.0" y="528" text-anchor="middle">4</text>
<line class="grid" x1="108.0" y1="8" x2="108.0" y2="510"/>
<text class="ts" x="108.0" y="528" text-anchor="middle">8</text>
<line class="grid" x1="156.0" y1="8" x2="156.0" y2="510"/>
<text class="ts" x="156.0" y="528" text-anchor="middle">12</text>
<line class="grid" x1="204.0" y1="8" x2="204.0" y2="510"/>
<text class="ts" x="204.0" y="528" text-anchor="middle">16</text>
<line class="grid" x1="252.0" y1="8" x2="252.0" y2="510"/>
<text class="ts" x="252.0" y="528" text-anchor="middle">20</text>
<line class="grid" x1="300.0" y1="8" x2="300.0" y2="510"/>
<text class="ts" x="300.0" y="528" text-anchor="middle">24</text>
<path class="ln2" d="M120.0,4 L120.0,514"/>
<text class="t" x="12" y="26" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">FHWA 1998, signal queues</text>
<rect x="79.2" y="34" width="32.4" height="16" class="fillacc"/>
<text class="ts" x="118.6" y="47" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">5.6 to 8.3</text>
<text class="t" x="12" y="76" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Buch and Greibe 2014, Copenhagen</text>
<rect x="100.2" y="84" width="6.0" height="16" class="fillacc"/>
<text class="ts" x="110.2" y="97" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">7.6</text>
<text class="t" x="12" y="126" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Kaths 2025, field counts tabled</text>
<rect x="100.2" y="134" width="6.0" height="16" class="fillacc"/>
<text class="ts" x="112.6" y="147" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">7.6 to 7.8</text>
<text class="t" x="12" y="176" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Guo 2021, wide track</text>
<rect x="118.2" y="184" width="6.0" height="16" class="bxa"/>
<text class="ts" x="128.2" y="197" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">9.1 (experiment)</text>
<text class="t" x="12" y="226" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Seriani 2015, Santiago</text>
<rect x="138.0" y="234" width="15.6" height="16" class="fillacc"/>
<text class="ts" x="160.6" y="247" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">10.5 to 11.8</text>
<text class="t" x="12" y="276" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Yuan 2019, Amsterdam signal</text>
<rect x="145.2" y="284" width="8.4" height="16" class="fillacc"/>
<text class="ts" x="160.6" y="297" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">11.1 to 11.8</text>
<text class="t" x="12" y="326" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Guo 2024, bottleneck</text>
<rect x="180.0" y="334" width="21.6" height="16" class="bxa"/>
<text class="ts" x="173.0" y="347" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">14 to 15.8 (experiment)</text>
<text class="t" x="12" y="376" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Kaths 2025, experiments tabled</text>
<rect x="231.6" y="384" width="55.2" height="16" class="bxa"/>
<text class="ts" x="224.6" y="397" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">18.3 to 22.9 (experiment)</text>
<text class="t" x="12" y="426" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Wierbos 2019, extra width</text>
<rect x="252.6" y="434" width="6.0" height="16" class="bxa"/>
<text class="ts" x="245.6" y="447" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">20.3 (experiment)</text>
<text class="t" x="12" y="476" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Seriani 2015, London</text>
<rect x="271.8" y="484" width="6.0" height="16" class="fillacc"/>
<text class="ts" x="264.8" y="497" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">21.9</text>
<text class="tb" x="124.0" y="552" text-anchor="start">RouteMaker: 9.0</text>
<text class="ts" x="160" y="578" text-anchor="middle">Riders a minute per foot of width</text>
<text class="ts" x="160" y="597" text-anchor="middle">(× 3.28 for per meter)</text>
</svg>
</div>
<figcaption>Solid bars are counts of real traffic; outlined bars are experiments on closed tracks. None of them is a mass ride: no such study was found. {c("rm_flow_calibration")}</figcaption>
</figure>
<p>What the check concluded:</p>
<ul>
<li><strong>The flat figure</strong>, 9.0 riders a minute per foot [29.5 per meter]: <em>supported</em>.
Field counts run from about 5.6 to 22 per foot {c("kaths2025", "buch_greibe2014", "seriani2015", "yuan2019", "fhwa98108")}. The model
is in the lower half, and below every experiment {c("guo2024", "wierbos2019")}. Its closest match is the 10 ft
[3 m] wide track at high density {c("guo2021")}.</li>
<li><strong>Density</strong>, one rider per 29 ft²: <em>supported</em>. Over the full width it is one rider
per 42 ft², inside the range where flow holds steady and looser than a jam {c("guo2021")}.</li>
<li><strong>Share of width used</strong>, 0.7: <em>partly supported, and probably low</em>. Cycle tracks
suggest about 0.75 to 0.9 {c("kaths2025", "buch_greibe2014")}. If video of wide streets shows 0.8 or more, their figures
would rise by about 14%.</li>
<li><strong>Pace</strong>, 4.3 mph: <em>supported</em> as the speed of a dense, moving flow, between about
1.8 and 4.3 mph {c("guo2021", "guo2024")}. Turning alone does not slow a rider that much: riders on their own
took tight turns at about 6.6 mph [10.6 km/h] {c("attalla2015")}. The slowing at a turn is the group's own.</li>
<li><strong>Hills</strong>: the climb factor is <em>supported</em> up to about 6% {c("parkin2010")}. The descent
factor is <em>not checked</em>: no study was found.</li>
<li><strong>Width rules</strong>: an 11 ft lane is the top of current guidance (10 ft is typical in
cities), so untagged streets may be read a little wide {c("nacto_lane_width")}. An 8 ft parking lane and a 3.5 ft
door zone are <em>supported</em> {c("nacto_lane_width", "nchrp766")}.</li>
</ul>
<p>No constant has been changed.</p>

"""

STATUS = f"""<h2 id="status">How solid each figure is</h2>
<p>Only our counts of riders passing a point are measured and reliable. Most other figures are derived arithmetic, assumptions checked against design guides, or proposals still to be confirmed.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="How solid each figure is">
<table>
<caption>How solid each figure is</caption>
<thead><tr><th scope="col">Figure</th><th scope="col">Value</th><th scope="col">Kind of evidence</th></tr></thead>
<tbody>
<tr><th scope="row">Riders past a point</th><td>107 to 163 a minute; peak about 216</td><td>Measured by us. The reliable part {c("rm_dcbp_counts")}.</td></tr>
<tr><th scope="row">Density when bunched</th><td>1 rider per 29 ft² [0.37 per m²]</td><td>Measured by us at a turn. Indicative, ±25% or worse.</td></tr>
<tr><th scope="row">Pace when bunched</th><td>4.3 mph [1.9 m/s]</td><td>Measured by us at a turn. Indicative.</td></tr>
<tr><th scope="row">Share of width used</th><td>0.7</td><td>Measured by us in one clip. Probably low.</td></tr>
<tr><th scope="row">Cruising pace</th><td>7 mph [11 km/h], from 6 to 8</td><td>Our riding experience. Not measured.</td></tr>
<tr><th scope="row">Free-flow capacity of a narrow path</th><td>0.475 + 1.11 × width (m) a second</td><td>PRIMARY (Wierbos 2019) {c("wierbos2019")}. Not used by the app.</td></tr>
<tr><th scope="row">Relaxed throughput per lane</th><td>About 50 to 120 a minute</td><td>DERIVED in the white paper. Superseded in the app by our counts.</td></tr>
<tr><th scope="row">Group length, clearance time</th><td>Riders ÷ flow</td><td>DERIVED arithmetic, in both the paper and the app.</td></tr>
<tr><th scope="row">Lane, parking, door zone</th><td>11 ft, 8 ft, 3.5 ft [3.35, 2.4, 1.07 m]</td><td>Assumed; checked against design guides. Provisional.</td></tr>
<tr><th scope="row">Climb and descent factors</th><td>From 1% up and 4% down</td><td>Assumed. The climb agrees with one study to about 6% {c("parkin2010")}.</td></tr>
<tr><th scope="row">Corkers per junction</th><td>Per approach lane; per approach at a signal</td><td>JUDGMENT. No published corker ratio exists; the only marshal ratio is AusCycling's {c("auscycling2025")}.</td></tr>
<tr><th scope="row">Longest hold</th><td>5 minutes</td><td>A proposal, not yet confirmed.</td></tr>
<tr><th scope="row">Rotation factor</th><td>2</td><td>A proposal, not yet confirmed.</td></tr>
<tr><th scope="row">Default ride size</th><td>500 riders</td><td>A proposal. The range, 100 to 2,000, is the owner's choice.</td></tr>
<tr><th scope="row">Unknowns at a junction</th><td>2 approaches; 1 lane each</td><td>Our defaults, not measured.</td></tr>
</tbody>
</table>
</div>
<div class="table-wrap" tabindex="0" role="region" aria-label="What is still missing">
<table>
<caption>What is still missing</caption>
<thead><tr><th scope="col">Gap</th><th scope="col">Why it matters</th></tr></thead>
<tbody>
<tr><th scope="row">No peer-reviewed study of mass-ride corking, cohesion or crossing clearance</th><td>Every throughput and corker figure for a mass ride is arithmetic or practice</td></tr>
<tr><th scope="row">Bicycle capacity wider than 4.9 ft [1.5 m], and at 6 to 8 mph</th><td>Lane-width figures are extrapolated</td></tr>
<tr><th scope="row">Flow and density on a straight at cruising pace, with the road width noted</th><td>Our counts were taken at turns, and filmed to count riders</td></tr>
<tr><th scope="row">The share of width used on streets of different widths</th><td>The 0.7 may be low on wide streets</td></tr>
<tr><th scope="row">Pace on climbs of 6% or more, and spacing on descents</th><td>The hill factors are not measured</td></tr>
</tbody>
</table>
</div>
<p>RouteMaker can still be useful here by doing honest arithmetic in the open. Counts of real DC rides on
straight sections, with the road width noted, would be the first real data on how fast a large group
clears a crossing.</p>
"""

html = page(
    "mass-ride",
    "Mass Ride",
    "How RouteMaker plans a large group ride in DC by carrying capacity (riders per minute), group length, corkers and crossing clearance, and the evidence behind it.",
    "".join([
        INTRO,
        FOR,
        PAPER,
        FLOW,
        LENGTH,
        PELOTON,
        CORKERS,
        CLEARANCE,
        VIDEO,
        COMPARE,
        ROUTING,
        WIDTH,
        MAP,
        CHARTS,
        HILLS,
        HAZARDS,
        CHECK,
        STATUS,
    ]),
    REFS,
)
