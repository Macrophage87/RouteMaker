"""Ride types: what each ride type and the traffic slider change.
"""

from common import VERSION, Refs, Text, area_map, page
from figures import ride_types as fig

REFS = Refs([
    "valhalla_costing",
    "rm_presets",
    "cabi_gbfs",
    "wmata",
    "mta",
    "vre",
    "more",
    "rm_flow_calibration",
    Text("strava_climbs", """Strava. <a href="https://support.strava.com/en-us/articles/15402015-how-does-strava-categorize-climbs">How does Strava categorize climbs?</a>"""),
    "usgs_3dep",
    "mekuria",
    "broach",
    "osm_mtb_imba",
    "ace_talk",
    "rm_mcp_server",
])
c = REFS.c


INTRO = f"""
<p class="lead">A ride type tells RouteMaker what kind of trip you are making. Each one sets how much
extra distance a calmer road is worth, how it treats hills and unpaved surfaces, and how fast you are
likely to ride. All of them use the same <a href="/about/stress.html#levels">stress
ratings</a>.</p>
<p>Roads are rated by Level of Traffic Stress (LTS): 1 is calmest, 4 busiest {c("mekuria")}.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_RIDE_TYPES}
<ul>
<li><strong>Transportation:</strong> Everyday, Calm, E-bike, Cargo, Bikeshare, Rebalance
Ride, Own Bike + transit, Bikeshare + transit, Walk, Walk + transit. Bikeshare, Rebalance Ride, Own Bike + transit and
Bikeshare + transit each have an e-bike ride type beside them.</li>
<li><strong>Adventure:</strong> Direct, Road Bike, Tandem, Trailmaxxing, Gravel, Mountain Goat, Mountain Bike, Run.</li>
<li><strong>Group:</strong> Group Ride and Mass Ride.</li>
<li>In Go, <strong>Ride type</strong> opens the common ones on one screen; <strong>More rides</strong> has the rest, and
<strong>Settings</strong> the sliders. Plan opens on common planned rides; <strong>More rides</strong> has the rest.</li>
<li>Bikeshare ride types show only where there is a bikeshare, and transit ones only near a stop RouteMaker has a
timetable for, judged where the trip starts. The one you are using always shows.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How the costs work: <a href="/about/routing.html">Routing</a>. The off-road ride types in depth: <a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>. Big group rides: <a href="/about/mass-ride.html">Mass Ride</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#compare">Ride types compared</a></li>
<li><a href="#bike-transit">Bike + transit</a></li>
<li><a href="#walk">Walk and Walk + transit</a></li>
<li><a href="#run">Run</a></li>
<li><a href="#costs">How much a busy road costs</a></li>
<li><a href="#transportation">Transportation ride types</a></li>
<li><a href="#transit">Bikeshare</a></li>
<li><a href="#adventure">Adventure ride types</a></li>
<li><a href="#group">Group ride types</a></li>
<li><a href="#options">Options for any ride type</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

"""

COMPARE = f"""<h2 id="compare">Ride types compared</h2>
<figure id="fig-starts" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 456" role="img" aria-labelledby="fig-starts-t fig-starts-d" focusable="false" style="min-width:576px">
<title id="fig-starts-t">Where each ride type starts the traffic slider</title>
<desc id="fig-starts-d">A dot chart of starting slider positions. Mass Ride 0, locked. Direct 10. Group Ride, Mountain Goat and Road Bike 40. Everyday, Gravel, E-bike, Own Bike plus transit and Cargo carrying cargo 70. Cargo with passengers, Tandem, Bikeshare, Bikeshare plus transit, Rebalance Ride and Mountain Bike 80. Calm and Trailmaxxing 100. From 80 up, RouteMaker&#x27;s own calm search runs.</desc>
<defs><marker id="ah-starts" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="220.0" y1="10" x2="220.0" y2="410"/>
<text class="ts" x="220.0" y="426" text-anchor="middle">0</text>
<line class="grid" x1="276.0" y1="10" x2="276.0" y2="410"/>
<text class="ts" x="276.0" y="426" text-anchor="middle">10</text>
<line class="grid" x1="332.0" y1="10" x2="332.0" y2="410"/>
<text class="ts" x="332.0" y="426" text-anchor="middle">20</text>
<line class="grid" x1="388.0" y1="10" x2="388.0" y2="410"/>
<text class="ts" x="388.0" y="426" text-anchor="middle">30</text>
<line class="grid" x1="444.0" y1="10" x2="444.0" y2="410"/>
<text class="ts" x="444.0" y="426" text-anchor="middle">40</text>
<line class="grid" x1="500.0" y1="10" x2="500.0" y2="410"/>
<text class="ts" x="500.0" y="426" text-anchor="middle">50</text>
<line class="grid" x1="556.0" y1="10" x2="556.0" y2="410"/>
<text class="ts" x="556.0" y="426" text-anchor="middle">60</text>
<line class="grid" x1="612.0" y1="10" x2="612.0" y2="410"/>
<text class="ts" x="612.0" y="426" text-anchor="middle">70</text>
<line class="grid" x1="668.0" y1="10" x2="668.0" y2="410"/>
<text class="ts" x="668.0" y="426" text-anchor="middle">80</text>
<line class="grid" x1="724.0" y1="10" x2="724.0" y2="410"/>
<text class="ts" x="724.0" y="426" text-anchor="middle">90</text>
<line class="grid" x1="780.0" y1="10" x2="780.0" y2="410"/>
<text class="ts" x="780.0" y="426" text-anchor="middle">100</text>
<rect x="668.0" y="10" width="112.0" height="400" fill="#57a06c" opacity="0.15"/>
<text class="t" x="210" y="28" text-anchor="end">Mass Ride (locked)</text>
<circle cx="220.0" cy="24" r="6" class="fillacc"/>
<text class="t" x="210" y="50" text-anchor="end">Direct</text>
<circle cx="276.0" cy="46" r="6" class="fillacc"/>
<text class="t" x="210" y="72" text-anchor="end">Group Ride</text>
<circle cx="444.0" cy="68" r="6" class="fillacc"/>
<text class="t" x="210" y="94" text-anchor="end">Mountain Goat</text>
<circle cx="444.0" cy="90" r="6" class="fillacc"/>
<text class="t" x="210" y="116" text-anchor="end">Road Bike</text>
<circle cx="444.0" cy="112" r="6" class="fillacc"/>
<text class="t" x="210" y="138" text-anchor="end">Everyday</text>
<circle cx="612.0" cy="134" r="6" class="fillacc"/>
<text class="t" x="210" y="160" text-anchor="end">Gravel</text>
<circle cx="612.0" cy="156" r="6" class="fillacc"/>
<text class="t" x="210" y="182" text-anchor="end">E-bike</text>
<circle cx="612.0" cy="178" r="6" class="fillacc"/>
<text class="t" x="210" y="204" text-anchor="end">Own Bike + transit</text>
<circle cx="612.0" cy="200" r="6" class="fillacc"/>
<text class="t" x="210" y="226" text-anchor="end">Cargo, cargo</text>
<circle cx="612.0" cy="222" r="6" class="fillacc"/>
<text class="t" x="210" y="248" text-anchor="end">Cargo, passengers</text>
<circle cx="668.0" cy="244" r="6" class="fillacc"/>
<text class="t" x="210" y="270" text-anchor="end">Tandem</text>
<circle cx="668.0" cy="266" r="6" class="fillacc"/>
<text class="t" x="210" y="292" text-anchor="end">Bikeshare</text>
<circle cx="668.0" cy="288" r="6" class="fillacc"/>
<text class="t" x="210" y="314" text-anchor="end">Bikeshare + transit</text>
<circle cx="668.0" cy="310" r="6" class="fillacc"/>
<text class="t" x="210" y="336" text-anchor="end">Rebalance Ride</text>
<circle cx="668.0" cy="332" r="6" class="fillacc"/>
<text class="t" x="210" y="358" text-anchor="end">Mountain Bike</text>
<circle cx="668.0" cy="354" r="6" class="fillacc"/>
<text class="t" x="210" y="380" text-anchor="end">Calm</text>
<circle cx="780.0" cy="376" r="6" class="fillacc"/>
<text class="t" x="210" y="402" text-anchor="end">Trailmaxxing</text>
<circle cx="780.0" cy="398" r="6" class="fillacc"/>
<text class="ts" x="500.0" y="446" text-anchor="middle">Traffic slider: 0 = direct, 100 = calmest. Shaded: RouteMaker&#x27;s calm search runs.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 604" role="img" aria-labelledby="fig-starts-n-t fig-starts-n-d" focusable="false">
<title id="fig-starts-n-t">Where each ride type starts the traffic slider</title>
<desc id="fig-starts-n-d">A dot chart of starting slider positions. Mass Ride 0, locked. Direct 10. Group Ride, Mountain Goat and Road Bike 40. Everyday, Gravel, E-bike, Own Bike plus transit and Cargo carrying cargo 70. Cargo with passengers, Tandem, Bikeshare, Bikeshare plus transit, Rebalance Ride and Mountain Bike 80. Calm and Trailmaxxing 100. From 80 up, RouteMaker&#x27;s own calm search runs.</desc>
<defs><marker id="ah-starts-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect x="242.8" y="10" width="57.2" height="508" fill="#57a06c" opacity="0.15"/>
<line class="grid" x1="14.0" y1="10" x2="14.0" y2="518"/>
<text class="ts" x="14.0" y="538" text-anchor="middle">0</text>
<line class="grid" x1="71.2" y1="10" x2="71.2" y2="518"/>
<text class="ts" x="71.2" y="538" text-anchor="middle">20</text>
<line class="grid" x1="128.4" y1="10" x2="128.4" y2="518"/>
<text class="ts" x="128.4" y="538" text-anchor="middle">40</text>
<line class="grid" x1="185.6" y1="10" x2="185.6" y2="518"/>
<text class="ts" x="185.6" y="538" text-anchor="middle">60</text>
<line class="grid" x1="242.8" y1="10" x2="242.8" y2="518"/>
<text class="ts" x="242.8" y="538" text-anchor="middle">80</text>
<line class="grid" x1="300.0" y1="10" x2="300.0" y2="518"/>
<text class="ts" x="300.0" y="538" text-anchor="middle">100</text>
<circle cx="14.0" cy="26" r="6" class="fillacc"/>
<text class="t" x="26.0" y="31" text-anchor="start">Mass Ride (locked)</text>
<circle cx="42.6" cy="54" r="6" class="fillacc"/>
<text class="t" x="54.6" y="59" text-anchor="start">Direct</text>
<circle cx="128.4" cy="82" r="6" class="fillacc"/>
<text class="t" x="140.4" y="87" text-anchor="start">Group Ride</text>
<circle cx="128.4" cy="110" r="6" class="fillacc"/>
<text class="t" x="140.4" y="115" text-anchor="start">Mountain Goat</text>
<circle cx="128.4" cy="138" r="6" class="fillacc"/>
<text class="t" x="140.4" y="143" text-anchor="start">Road Bike</text>
<circle cx="214.2" cy="166" r="6" class="fillacc"/>
<text class="t" x="202.2" y="171" text-anchor="end">Everyday</text>
<circle cx="214.2" cy="194" r="6" class="fillacc"/>
<text class="t" x="202.2" y="199" text-anchor="end">Gravel</text>
<circle cx="214.2" cy="222" r="6" class="fillacc"/>
<text class="t" x="202.2" y="227" text-anchor="end">E-bike</text>
<circle cx="214.2" cy="250" r="6" class="fillacc"/>
<text class="t" x="202.2" y="255" text-anchor="end">Own Bike + transit</text>
<circle cx="214.2" cy="278" r="6" class="fillacc"/>
<text class="t" x="202.2" y="283" text-anchor="end">Cargo, cargo</text>
<circle cx="242.8" cy="306" r="6" class="fillacc"/>
<text class="t" x="230.8" y="311" text-anchor="end">Cargo, passengers</text>
<circle cx="242.8" cy="334" r="6" class="fillacc"/>
<text class="t" x="230.8" y="339" text-anchor="end">Tandem</text>
<circle cx="242.8" cy="362" r="6" class="fillacc"/>
<text class="t" x="230.8" y="367" text-anchor="end">Bikeshare</text>
<circle cx="242.8" cy="390" r="6" class="fillacc"/>
<text class="t" x="230.8" y="395" text-anchor="end">Bikeshare + transit</text>
<circle cx="242.8" cy="418" r="6" class="fillacc"/>
<text class="t" x="230.8" y="423" text-anchor="end">Rebalance Ride</text>
<circle cx="242.8" cy="446" r="6" class="fillacc"/>
<text class="t" x="230.8" y="451" text-anchor="end">Mountain Bike</text>
<circle cx="300.0" cy="474" r="6" class="fillacc"/>
<text class="t" x="288.0" y="479" text-anchor="end">Calm</text>
<circle cx="300.0" cy="502" r="6" class="fillacc"/>
<text class="t" x="288.0" y="507" text-anchor="end">Trailmaxxing</text>
<text class="ts" x="10" y="564" text-anchor="start">Traffic slider: 0 = direct, 100 = calmest.</text>
<text class="ts" x="10" y="584" text-anchor="start">Shaded: RouteMaker&#x27;s calm search runs.</text>
</svg>
</div>
<figcaption>You can move the slider on every ride type except Mass Ride, Walk, Walk + transit and Run. {c("rm_presets")}</figcaption>
</figure><div class="table-wrap" tabindex="0" role="region" aria-label="Ride types compared">
<table>
<caption>Ride types compared</caption>
<thead><tr><th scope="col">Ride type</th><th scope="col">Traffic slider starts</th><th scope="col">Hills slider starts</th><th scope="col">Surfaces</th><th scope="col">Flat-road pace (for times)</th><th scope="col">Map used</th></tr></thead>
<tbody>
<tr><th scope="row">Everyday</th><td>70</td><td>6%</td><td>Prefers pavement a little</td><td>11.2 mph [18 km/h], Valhalla's hybrid bike</td><td>Standard</td></tr>
<tr><th scope="row">Calm</th><td>100, every road read one level busier</td><td>4%</td><td>Prefers pavement a little</td><td>11.2 mph [18 km/h]</td><td>Standard</td></tr>
<tr><th scope="row">E-bike</th><td>70</td><td>12%</td><td>Prefers pavement a little</td><td>15 mph [24 km/h]</td><td>E-bike (leaves out ways closed to e-bikes)</td></tr>
<tr><th scope="row">Cargo</th><td>70 carrying cargo, 80 with passengers</td><td>4%</td><td>Avoids rough surfaces</td><td>8.7 mph [14 km/h]; assist 11.2 mph [18 km/h]</td><td>Standard (e-bike with assist)</td></tr>
<tr><th scope="row">Direct</th><td>10</td><td>11%</td><td>Strongly prefers pavement; winding trails count as LTS 3</td><td>11.2 mph [18 km/h]</td><td>Standard</td></tr>
<tr><th scope="row">Road Bike</th><td>40</td><td>8%</td><td>Keeps off gravel, dirt and winding trails</td><td>15.5 mph [25 km/h], Valhalla's road bike</td><td>Paved (gravel and winding trails cost more)</td></tr>
<tr><th scope="row">Tandem</th><td>80</td><td>5%</td><td>Avoids rough surfaces</td><td>13 mph [21 km/h]</td><td>Standard</td></tr>
<tr><th scope="row">Group Ride</th><td>40</td><td>5%</td><td>Prefers pavement a little; winding trails count as LTS 3</td><td>12.4 mph [20 km/h]</td><td>Standard</td></tr>
<tr><th scope="row">Mass Ride</th><td>0, locked</td><td>1%</td><td>Prefers pavement a little</td><td>6 mph [9.7 km/h]</td><td>Roads only, no trails</td></tr>
<tr><th scope="row">Trailmaxxing</th><td>100</td><td>8%</td><td>Gravel is fine</td><td>12.4 mph [20 km/h]</td><td>Standard</td></tr>
<tr><th scope="row">Gravel</th><td>70</td><td>8%</td><td>Unpaved costs nothing extra</td><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails</td><td>Off-road</td></tr>
<tr><th scope="row">Mountain Goat</th><td>40</td><td>Seeks climbs</td><td>Gravel is fine</td><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails</td><td>Off-road</td></tr>
<tr><th scope="row">Mountain Bike</th><td>80</td><td>12%</td><td>Unpaved costs nothing extra</td><td>9.9 mph [16 km/h]; 6.2 mph [10 km/h] on singletrack</td><td>Mountain-bike trails</td></tr>
<tr><th scope="row">Bikeshare</th><td>80</td><td>4% classic bike, 7% e-bike</td><td>Avoids rough surfaces</td><td>8.1 mph [13 km/h] classic; 12.4 mph [20 km/h] e-bike</td><td>Standard (e-bike for an e-bike)</td></tr>
<tr><th scope="row">Rebalance Ride</th><td>80</td><td>4% classic bike, 7% e-bike</td><td>Avoids rough surfaces</td><td>As Bikeshare</td><td>Standard (e-bike for an e-bike)</td></tr>
<tr><th scope="row">Own Bike + transit</th><td>70</td><td>6%; 12% on an e-bike</td><td>Prefers pavement a little</td><td>11.2 mph [18 km/h]; e-bike 15 mph [24 km/h]</td><td>Standard (e-bike for an e-bike)</td></tr>
<tr><th scope="row">Bikeshare + transit</th><td>80</td><td>4% classic bike, 7% e-bike</td><td>Avoids rough surfaces</td><td>8.1 mph [13 km/h] classic; 12.4 mph [20 km/h] e-bike</td><td>Standard (e-bike for an e-bike)</td></tr>
<tr><th scope="row">Walk</th><td>Not used</td><td>Not used</td><td>Sidewalks, paths and crosswalks</td><td>3 mph [4.8 km/h], walking</td><td>Standard (on foot)</td></tr>
<tr><th scope="row">Walk + transit</th><td>Not used</td><td>Not used</td><td>Sidewalks, paths and crosswalks</td><td>3 mph [4.8 km/h], walking</td><td>Standard (on foot)</td></tr>
<tr><th scope="row">Run</th><td>Not used</td><td>Middle (does not mind hills)</td><td>Packed gravel and dirt are fine</td><td>6 mph [9.7 km/h], running; you set 4 to 10 mph [6.4 to 16 km/h]</td><td>Standard (on foot)</td></tr>
</tbody>
</table>
</div>
<p>On a day with possible ice or snow, every bike ride type, share bikes, a trip's bike legs, runs and walks
are adjusted for ice (<a href="/about/routing.html#ice">Ice and snow</a>); climb search and Mass Ride count the ice in their own
choice of route and look for no way round after it.</p>
<p>Paces are speeds on smooth, flat roads. They set a route's time, and a faster one makes each stop cost more when
routes are compared. <strong>Riding speed</strong>, under the ride type in Plan and in the ride settings under
Advanced, starts at the ride type's pace; move it to your own, 6 to 30 mph [10 to 48 km/h]. Mass Ride, Bikeshare, Rebalance and Bikeshare + Transit
keep their own pace and don't show it. A whole ride averages
slower: climbs, rough surfaces and waits at junctions all add time (<a href="/about/routing.html#route-time">How
a route's time is worked out</a>). The Hills column is the grade the Hills slider starts at (our defaults, not measured): the steepest you climb
comfortably (<a href="/about/routing.html#hills">Hills</a>). "Surfaces" describes Valhalla's bike costing
settings {c("valhalla_costing")} that each ride type sends {c("rm_presets")}.</p>


"""

BIKE_TRANSIT = f"""<h2 id="bike-transit">Bike + transit</h2>
<p>Two ride types mix a bike with trains and buses. <strong>Own Bike + transit</strong> takes your bike on
board; <strong>Bikeshare + transit</strong> docks a shared bike first. Each plan compares riding the whole way
with the quickest transit trips.</p>
<p>On an e-bike, pick its own ride type: under <strong>With transit</strong>, <strong>My e-bike</strong>, or
<strong>Bikeshare e-bike</strong>, which picks docks with e-bikes and always ends at a dock. Where an
agency's own page bans or limits e-bikes aboard, the trip stays and says so.</p>
<p>Walk, transit and Bikeshare trips can stop at up to 3 places on the way. Each part is planned when you
reach its stop, with the trains and bikes there then.</p>
<figure id="fig-transit" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 920 160" role="img" aria-labelledby="fig-transit-t fig-transit-d" focusable="false" style="min-width:600px">
<title id="fig-transit-t">A transit trip</title>
<desc id="fig-transit-d">A trip in five steps: start at your door, ride or walk up to 5 miles [8 km] to a station, take a train or bus at the next predicted departure where WMATA predicts one, else at scheduled times, ride or walk to the end, finish. At most two transit legs. Every Metro station takes a bike. On Bikeshare plus transit the bike is docked before boarding.</desc>
<defs><marker id="ah-transit" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="40" width="130" height="56" rx="6"/>
<text class="tb" x="75.0" y="64.5" text-anchor="middle">Start</text>
<text class="ts" x="75.0" y="80.5" text-anchor="middle">your door</text>
<rect class="bx" x="190" y="40" width="150" height="56" rx="6"/>
<text class="tb" x="265.0" y="64.5" text-anchor="middle">Ride or walk</text>
<text class="ts" x="265.0" y="80.5" text-anchor="middle">up to 5 mi to a station</text>
<rect class="bxa" x="390" y="40" width="160" height="56" rx="6"/>
<text class="tb" x="470.0" y="64.5" text-anchor="middle">Train or bus</text>
<text class="ts" x="470.0" y="80.5" text-anchor="middle">live where predicted</text>
<rect class="bx" x="600" y="40" width="150" height="56" rx="6"/>
<text class="tb" x="675.0" y="64.5" text-anchor="middle">Ride or walk</text>
<text class="ts" x="675.0" y="80.5" text-anchor="middle">to the end</text>
<rect class="bx" x="800" y="40" width="110" height="56" rx="6"/>
<text class="tb" x="855.0" y="72.5" text-anchor="middle">Finish</text>
<path class="ar" d="M140,68 L188,68" marker-end="url(#ah-transit)"/>
<path class="ar" d="M340,68 L388,68" marker-end="url(#ah-transit)"/>
<path class="ar" d="M550,68 L598,68" marker-end="url(#ah-transit)"/>
<path class="ar" d="M750,68 L798,68" marker-end="url(#ah-transit)"/>
<text class="ts" x="470" y="130" text-anchor="middle">At most two transit legs. Every Metro station takes a bike.</text>
<text class="ts" x="470" y="147" text-anchor="middle">Bikeshare + transit docks the bike before boarding.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 498" role="img" aria-labelledby="fig-transit-n-t fig-transit-n-d" focusable="false">
<title id="fig-transit-n-t">A transit trip</title>
<desc id="fig-transit-n-d">A trip in five steps: start at your door, ride or walk up to 5 miles [8 km] to a station, take a train or bus at the next predicted departure where WMATA predicts one, else at scheduled times, ride or walk to the end, finish. At most two transit legs. Every Metro station takes a bike. On Bikeshare plus transit the bike is docked before boarding.</desc>
<defs><marker id="ah-transit-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="8" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="33" text-anchor="middle">Start</text>
<text class="ts" x="160.0" y="53" text-anchor="middle">your door</text>
<path class="ar" d="M160.0,70 L160.0,89" marker-end="url(#ah-transit-n)"/>
<rect class="bx" x="10" y="92" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="117" text-anchor="middle">Ride or walk</text>
<text class="ts" x="160.0" y="137" text-anchor="middle">up to 5 mi to a station</text>
<path class="ar" d="M160.0,154 L160.0,173" marker-end="url(#ah-transit-n)"/>
<rect class="bxa" x="10" y="176" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="201" text-anchor="middle">Train or bus</text>
<text class="ts" x="160.0" y="221" text-anchor="middle">live where predicted</text>
<path class="ar" d="M160.0,238 L160.0,257" marker-end="url(#ah-transit-n)"/>
<rect class="bx" x="10" y="260" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="285" text-anchor="middle">Ride or walk</text>
<text class="ts" x="160.0" y="305" text-anchor="middle">to the end</text>
<path class="ar" d="M160.0,322 L160.0,341" marker-end="url(#ah-transit-n)"/>
<rect class="bx" x="10" y="344" width="300" height="40" rx="6"/>
<text class="tb" x="160.0" y="369" text-anchor="middle">Finish</text><text class="ts" x="10" y="412" text-anchor="start">At most two transit legs. Every Metro</text>
<text class="ts" x="10" y="432" text-anchor="start">station takes a bike.</text><text class="ts" x="10" y="458" text-anchor="start">Bikeshare + transit docks the bike before</text>
<text class="ts" x="10" y="478" text-anchor="start">boarding.</text>
</svg>
</div>
<figcaption>Transit ride types compare riding the whole way with the quickest transit trips {c("wmata", "mta", "vre")}.</figcaption>
</figure>
<details class="more"><summary>More: Bike + transit</summary>
<div class="more-body">
<h3>Stops on the way</h3>
<ul>
<li>Walk, Walk + transit, both bike + transit ride types and Bikeshare take up to 3 stops between the start
and the end, and no via points.</li>
<li>Each leg is planned as a trip of its own, leaving as you reach the stop before it. At a stop, once that leg
is done, <strong>Start the next leg</strong> plans the rest again from where you are, leaving then.</li>
<li>On Bikeshare you return the bike at each stop. The map and the route are the trip to stop 1; <strong>Bikeshare
plan</strong> lists each later trip's steps under <strong>From stop 2</strong> and so on, planned again at that stop with
the bikes and docks free then. Its totals read <strong>To stop 1, not counting breaks</strong> and <strong>Whole
trip, not counting breaks</strong>. A later trip that can't be planned now is noted, to be planned at its stop.</li>
<li>With stops there are no pick-up and drop-off choices and no route options.</li>
<li>AI assistants plan these ride types (Bikeshare, Rebalance Ride, both bike + transit types, Walk and Walk +
transit) from a start and an end only {c("rm_mcp_server")}. Rebalance Ride takes a start alone (<a href="#transit">Bikeshare</a>).</li>
</ul>
<h3>Systems, limits and live data</h3>
<ul>
<li>Systems: Metro and Metrobus {c("wmata")}, MARC, Light RailLink and Metro SubwayLink {c("mta")},
VRE {c("vre")}, Pittsburgh's light rail and inclines, Norfolk's Tide, SEPTA, PATCO and NJ TRANSIT, and the buses of over 200 more
agencies across the map{area_map("new-york-city", "; New York's, New England's and northern Pennsylvania's come with their map", ", New York's and New England's among them")} (<a href="https://github.com/Macrophage87/RouteMaker/blob/v{VERSION}/docs/SOURCES.md#transit-timetables-gtfs-and-bike-rules-transit-assist">the list</a>). Where a system bars bikes, Own Bike + transit uses it only
on a trip that parks yours first; where an agency states no rule, the plan says "Ask the driver about bikes."</li>
<li>On a trip leaving now, each Metro step boards the next train WMATA predicts in its
direction that you can reach the station in time for, of any line on the same tracks to your stop: the Silver Line as well as the Orange. Metrobus steps on the chosen trip board their
next predicted bus. Those departures say "live"; the time on board stays the timetable's. A step with
no prediction you can catch keeps its timetable time and says "scheduled". Every other system is
always scheduled. The plan's total reads "Door-to-door time, with live departures".</li>
<li>In Go, the trip's first screen has a row for each leg, such as "Red Line to Metro Center, every 6 min", the first
train's with WMATA's next departures where it has them. Where the next one is another line's, its line is named. How it compares with riding the whole way shows there only where riding is quicker.</li>
<li>Live Metro data also changes which trips are offered and their order. With Own Bike + transit, a trip that takes your bike
through a station WMATA reports closed is dropped, unless every trip would be. A street elevator out at a station with no working spare, or a platform elevator out,
moves the trip down the list as if it took 15 minutes longer (owner's choice), without changing its time, and the trip
shows an elevator-out icon. Elevators in a station's parking garage or lot are ignored. Live arrivals, incidents and elevator
outages are shown beside the plan. An elevator outage is a warning, never a reason to skip a
station.</li>
<li>Limits: walk up to 1 mi [1.6 km] to a station or 0.4 mi [0.6 km] to a bus stop; ride up to
5 mi [8 km] to a station, or up to a third of the whole ride on a longer trip. These limits are our defaults, not measured. A trip under 1 mi [1.6 km] is offered as walking.</li>
<li>A train or bus more than an hour off (our default) is not offered, except with your own bike where riding the whole way takes
longer than the wait (up to three hours) and the trip still gets there first. Each change of train or bus counts as 5 minutes
more when trips are ranked, without changing its time, so a short bus hop to a station or leaving a through train to
save a few minutes does not come first. The third and the 5 minutes are our defaults, not measured.</li>
<li>Frequent trains and buses: the wait is half the time between them. Commuter rail and the day's first departure: the
actual wait.</li>
<li>While you ride a transit trip, until you board its first train or bus, RouteMaker plans it again from
where you are every 2 minutes, stopping about a minute before the departure at your stop. If another trip is now at
least 3 minutes quicker, or yours can no longer be caught, the ride changes to it and says so; a delay of 3 minutes or
more is said with the new arrival time. The 2 and 3 minutes are our defaults, not measured. Bikeshare + transit is checked only on the walk to its first dock.</li>
<li>Trips are ranked by when you get there, with time on busy roads and waiting at junctions
counting against a trip, and ranked again once the chosen trip is routed, with its real riding time counted in every trip that shares
that ride. If the ride passes within 0.25 mi [400 m] of another stop on your train or bus, you get on or off there instead
where that saves a minute or more (both are our defaults, not measured). Each trip says how far you
would ride on busy roads, which is why the list is not always in strict time order.</li>
<li>Every Metro station takes a bike; steps say "by the elevator" only where an elevator is known.
On days when bikes are not allowed on Metro, such as July 4, the bike is not taken on it.</li>
<li>Where a train or bus takes no bike, one trip may park yours at the station, marked "No bikes on this train". You walk
or take a bikeshare bike at the other end. It shows only when quicker than trips that take the bike, and ranks as if 10
minutes longer.</li>
<li>With a bike, a start, stop or end you put at a Metro or MARC station moves to the station's elevator, or where none is known its entrance,
quickest to ride to from where that leg comes from, not the far side of the tracks. If that moves your
point, the app says so, and Undo puts it back. An elevator you tap on the map stays where you put it.</li>
<li>Routes walk into Metro and MARC stations: the walking tunnels and the last
footways between a station's entrances or elevator and the nearest road or bike path are walk-your-bike
links, at most about 800 ft [250 m], and the directions say "walk your bike here", and
escalators are closed to bikes. An unnamed walkway that OpenStreetMap opens to bikes
(<code>bicycle=yes</code> or <code>permissive</code>, not <code>designated</code>), at most 500 ft [150 m] long,
that reaches a rail platform in service is walked too, not ridden or drawn as a bike path:
at Kensington's MARC station, the ramp to the platform, the crossing over the tracks and the walkways by the
station building.</li>
<li>Own Bike + transit takes the bike all the way, unless a trip says to park it. Bikeshare + transit docks the shared bike before you
board.</li>
</ul>
</div></details>
"""

WALK = """<h2 id="walk">Walk and Walk + transit</h2>
<p><strong>Walk</strong> goes on foot the whole way, on sidewalks, paths and crosswalks. <strong>Walk +
transit</strong> adds a train or bus between walks. Both take up to 3 stops and give turn-by-turn directions.</p><ul>
<li><strong>Pace:</strong> 3 mph [4.8 km/h] on foot (our default, not measured).</li>
<li><strong>Walk + transit</strong> walks at each end with any train, light rail, incline or bus RouteMaker has a timetable
for between, and walks the whole way where that is quickest or the
trip is short. Walks are said turn by turn (<a href="/about/using.html#ride">Ride</a>).
With a train or bus, it shows the door-to-door time, with no distance.</li>
<li>Walks have no stress bar: the levels are for riding.</li>
<li>The traffic and hills sliders are for riding, so they are not shown.</li>
<li><strong>Crossings:</strong> walks prefer a signal where they cross a busy road. An unsignaled crossing of a
main road counts as 2 extra minutes, 4 on a highway, and a minute more with no crosswalk. An unsignaled slip lane
counts a minute more. Walking along a main road with no sidewalk mapped counts more the busier the road is. A quiet
street is crossed anywhere. These are our defaults, not measured. Each crosswalk and busy crossing is said, such as
"Cross Pratt Street at the signal."</li>
<li><strong>Avoid stairs on walks</strong>, in Settings and in the settings of these two ride types and Run, keeps
walks off flights of steps where a step-free way, such as a ramp or an elevator, is near. It works on Walk, Walk +
transit, Run and the walks of Bikeshare and transit trips; a walk beside your own bike always avoids steps. Off
unless you turn it on; kept on this device.</li>
</ul>
"""

RUN = f"""<h2 id="run">Run</h2><p><strong>Run</strong> plans a route on foot at your running pace, a 10:00 mile unless you change it. It prefers
trails and quiet streets, leans to lit ways after dark, and can make a loop of a set length.</p><figure id="fig-run-loop" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 240" role="img" aria-labelledby="fig-run-loop-t fig-run-loop-d" focusable="false" style="min-width:547px">
<title id="fig-run-loop-t">How Run finds a loop of a set length</title>
<desc id="fig-run-loop-d">From the start, Run tries a loop in each of six directions, 60 degrees apart. Each try is a triangle sized to the target distance, as the dashed one is. Among the loops within 25% of the target it prefers one that repeats no way, then the most trail and the fewest lights. The loop chosen is sized again, up to three times, to within about 12% of the target where it can.</desc>
<defs><marker id="ah-run-loop" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<path class="ar" d="M130,120 L130.0,35.0" marker-end="url(#ah-run-loop)"/>
<path class="ar" d="M130,120 L203.6,77.5" marker-end="url(#ah-run-loop)"/>
<path class="ar" d="M130,120 L203.6,162.5" marker-end="url(#ah-run-loop)"/>
<path class="ar" d="M130,120 L130.0,205.0" marker-end="url(#ah-run-loop)"/>
<path class="ar" d="M130,120 L56.4,162.5" marker-end="url(#ah-run-loop)"/>
<path class="ar" d="M130,120 L56.4,77.5" marker-end="url(#ah-run-loop)"/>
<path class="ard" d="M130.0,120.0 L130.0,22.3 L214.7,71.1 L130.0,120.0"/>
<circle cx="130" cy="120" r="7" class="fillacc"/>
<text class="ts" x="130" y="230" text-anchor="middle">Start</text>
<rect class="bxa" x="280" y="14" width="470" height="44" rx="6"/>
<text class="tb" x="515.0" y="40.5" text-anchor="middle">1. Try a loop in each of 6 directions</text>
<rect class="bx" x="280" y="66" width="470" height="44" rx="6"/>
<text class="tb" x="515.0" y="92.5" text-anchor="middle">2. Keep loops within 25% of the target</text>
<rect class="bx" x="280" y="118" width="470" height="44" rx="6"/>
<text class="tb" x="515.0" y="144.5" text-anchor="middle">3. Prefer no repeats, then most trail, fewest lights</text>
<rect class="bx" x="280" y="170" width="470" height="44" rx="6"/>
<text class="tb" x="515.0" y="196.5" text-anchor="middle">4. Resize up to 3 times, toward 12% of the target</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 452" role="img" aria-labelledby="fig-run-loop-n-t fig-run-loop-n-d" focusable="false">
<title id="fig-run-loop-n-t">How Run finds a loop of a set length</title>
<desc id="fig-run-loop-n-d">From the start, Run tries a loop in each of six directions, 60 degrees apart. Each try is a triangle sized to the target distance, as the dashed one is. Among the loops within 25% of the target it prefers one that repeats no way, then the most trail and the fewest lights. The loop chosen is sized again, up to three times, to within about 12% of the target where it can.</desc>
<defs><marker id="ah-run-loop-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<path class="ar" d="M160,110 L160.0,40.0" marker-end="url(#ah-run-loop-n)"/>
<path class="ar" d="M160,110 L220.6,75.0" marker-end="url(#ah-run-loop-n)"/>
<path class="ar" d="M160,110 L220.6,145.0" marker-end="url(#ah-run-loop-n)"/>
<path class="ar" d="M160,110 L160.0,180.0" marker-end="url(#ah-run-loop-n)"/>
<path class="ar" d="M160,110 L99.4,145.0" marker-end="url(#ah-run-loop-n)"/>
<path class="ar" d="M160,110 L99.4,75.0" marker-end="url(#ah-run-loop-n)"/>
<path class="ard" d="M160.0,110.0 L160.0,29.5 L229.7,69.8 L160.0,110.0"/>
<circle cx="160" cy="110" r="7" class="fillacc"/>
<text class="ts" x="160" y="205" text-anchor="middle">Start</text>
<rect class="bxa" x="10" y="220" width="300" height="44" rx="6"/>
<text class="tb" x="160.0" y="247.5" text-anchor="middle">1. Try 6 directions</text>
<rect class="bx" x="10" y="272" width="300" height="44" rx="6"/>
<text class="tb" x="160.0" y="299.5" text-anchor="middle">2. Keep loops within 25%</text>
<rect class="bx" x="10" y="324" width="300" height="56" rx="6"/>
<text class="tb" x="160.0" y="347.5" text-anchor="middle">3. No repeats, then most</text>
<text class="ts" x="160.0" y="367.5" text-anchor="middle">trail and fewest lights</text>
<rect class="bx" x="10" y="388" width="300" height="56" rx="6"/>
<text class="tb" x="160.0" y="411.5" text-anchor="middle">4. Resize up to 3 times,</text>
<text class="ts" x="160.0" y="431.5" text-anchor="middle">toward 12% of the target</text>
</svg>
</div>
<figcaption>The 25% and 12% are our defaults, not measured {c("rm_presets")}.</figcaption>
</figure>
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
"""

COSTS = f"""<h2 id="costs">How much a busy road costs</h2>
<p>RouteMaker compares routes in calm miles: a mile of quiet street counts as 1, and a busier mile
counts as more, as if it were longer. The traffic slider and the ride type together decide how
much more. <a href="/about/routing.html#costs">Routing</a> has the cost of each level on every ride
type, and everything else a route pays for.</p>
<figure id="fig-weights" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 336" role="img" aria-labelledby="fig-weights-t fig-weights-d" focusable="false" style="min-width:576px">
<title id="fig-weights-t">How heavily each ride type counts busy roads</title>
<desc id="fig-weights-d">Three sets of weights used when RouteMaker compares routes. Standard, for most ride types: LTS 2 0.03, LTS 3 1, LTS 4 2, Avoid 3. Stress-averse, for Bikeshare, Rebalance Ride, Bikeshare plus transit and Mountain Bike: LTS 2 0.03, LTS 3 1, LTS 4 8, Avoid 16. Not in control, for Trailmaxxing, Cargo with passengers and Tandem: the same plus LTS 2 at 0.25.</desc>
<defs><marker id="ah-weights" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="360.0" y1="8" x2="360.0" y2="290"/>
<text class="ts" x="360.0" y="306" text-anchor="middle">0</text>
<line class="grid" x1="465.0" y1="8" x2="465.0" y2="290"/>
<text class="ts" x="465.0" y="306" text-anchor="middle">4</text>
<line class="grid" x1="570.0" y1="8" x2="570.0" y2="290"/>
<text class="ts" x="570.0" y="306" text-anchor="middle">8</text>
<line class="grid" x1="675.0" y1="8" x2="675.0" y2="290"/>
<text class="ts" x="675.0" y="306" text-anchor="middle">12</text>
<line class="grid" x1="780.0" y1="8" x2="780.0" y2="290"/>
<text class="ts" x="780.0" y="306" text-anchor="middle">16</text>
<text class="tb" x="10" y="26" text-anchor="start">Standard: most ride types</text>
<text class="ts" x="352" y="45" text-anchor="end">LTS 2</text>
<rect x="360" y="34" width="2.0" height="13" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="366.7875" y="45" text-anchor="start">0.03</text>
<text class="ts" x="352" y="61" text-anchor="end">LTS 3</text>
<rect x="360" y="50" width="26.2" height="13" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="392.25" y="61" text-anchor="start">1</text>
<text class="ts" x="352" y="77" text-anchor="end">LTS 4</text>
<rect x="360" y="66" width="52.5" height="13" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="418.5" y="77" text-anchor="start">2</text>
<text class="ts" x="352" y="93" text-anchor="end">Avoid</text>
<rect x="360" y="82" width="78.8" height="13" fill="#d6008f" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="444.75" y="93" text-anchor="start">3</text>
<text class="tb" x="10" y="118" text-anchor="start">Stress-averse: Bikeshare, Rebalance, Mountain Bike</text>
<text class="ts" x="352" y="137" text-anchor="end">LTS 2</text>
<rect x="360" y="126" width="2.0" height="13" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="366.7875" y="137" text-anchor="start">0.03</text>
<text class="ts" x="352" y="153" text-anchor="end">LTS 3</text>
<rect x="360" y="142" width="26.2" height="13" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="392.25" y="153" text-anchor="start">1</text>
<text class="ts" x="352" y="169" text-anchor="end">LTS 4</text>
<rect x="360" y="158" width="210.0" height="13" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="576.0" y="169" text-anchor="start">8</text>
<text class="ts" x="352" y="185" text-anchor="end">Avoid</text>
<rect x="360" y="174" width="420.0" height="13" fill="#d6008f" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="786.0" y="185" text-anchor="start">16</text>
<text class="tb" x="10" y="210" text-anchor="start">Not in control: Trailmaxxing, Cargo with passengers, Tandem</text>
<text class="ts" x="352" y="229" text-anchor="end">LTS 2</text>
<rect x="360" y="218" width="6.6" height="13" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="372.5625" y="229" text-anchor="start">0.25</text>
<text class="ts" x="352" y="245" text-anchor="end">LTS 3</text>
<rect x="360" y="234" width="26.2" height="13" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="392.25" y="245" text-anchor="start">1</text>
<text class="ts" x="352" y="261" text-anchor="end">LTS 4</text>
<rect x="360" y="250" width="210.0" height="13" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="576.0" y="261" text-anchor="start">8</text>
<text class="ts" x="352" y="277" text-anchor="end">Avoid</text>
<rect x="360" y="266" width="420.0" height="13" fill="#d6008f" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="786.0" y="277" text-anchor="start">16</text>
<text class="ts" x="570.0" y="326" text-anchor="middle">How much each meter counts against a route, LTS 3 = 1</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 528" role="img" aria-labelledby="fig-weights-n-t fig-weights-n-d" focusable="false">
<title id="fig-weights-n-t">How heavily each ride type counts busy roads</title>
<desc id="fig-weights-n-d">Three sets of weights used when RouteMaker compares routes. Standard, for most ride types: LTS 2 0.03, LTS 3 1, LTS 4 2, Avoid 3. Stress-averse, for Bikeshare, Rebalance Ride, Bikeshare plus transit and Mountain Bike: LTS 2 0.03, LTS 3 1, LTS 4 8, Avoid 16. Not in control, for Trailmaxxing, Cargo with passengers and Tandem: the same plus LTS 2 at 0.25.</desc>
<defs><marker id="ah-weights-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="26" text-anchor="start">Standard: most ride types</text>
<text class="ts" x="66" y="51" text-anchor="end">LTS 2</text>
<rect x="74" y="38" width="2.0" height="16" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="80.3675" y="51" text-anchor="start">0.03</text>
<text class="ts" x="66" y="73" text-anchor="end">LTS 3</text>
<rect x="74" y="60" width="12.2" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="92.25" y="73" text-anchor="start">1</text>
<text class="ts" x="66" y="95" text-anchor="end">LTS 4</text>
<rect x="74" y="82" width="24.5" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="104.5" y="95" text-anchor="start">2</text>
<text class="ts" x="66" y="117" text-anchor="end">Avoid</text>
<rect x="74" y="104" width="36.8" height="16" fill="#d6008f" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="116.75" y="117" text-anchor="start">3</text>
<text class="tb" x="10" y="158" text-anchor="start">Stress-averse: Bikeshare, Rebalance,</text>
<text class="tb" x="10" y="178" text-anchor="start">Mountain Bike</text>
<text class="ts" x="66" y="203" text-anchor="end">LTS 2</text>
<rect x="74" y="190" width="2.0" height="16" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="80.3675" y="203" text-anchor="start">0.03</text>
<text class="ts" x="66" y="225" text-anchor="end">LTS 3</text>
<rect x="74" y="212" width="12.2" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="92.25" y="225" text-anchor="start">1</text>
<text class="ts" x="66" y="247" text-anchor="end">LTS 4</text>
<rect x="74" y="234" width="98.0" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="178.0" y="247" text-anchor="start">8</text>
<text class="ts" x="66" y="269" text-anchor="end">Avoid</text>
<rect x="74" y="256" width="196.0" height="16" fill="#d6008f" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="276.0" y="269" text-anchor="start">16</text>
<text class="tb" x="10" y="310" text-anchor="start">Not in control: Trailmaxxing, Cargo</text>
<text class="tb" x="10" y="330" text-anchor="start">with passengers, Tandem</text>
<text class="ts" x="66" y="355" text-anchor="end">LTS 2</text>
<rect x="74" y="342" width="3.1" height="16" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="83.0625" y="355" text-anchor="start">0.25</text>
<text class="ts" x="66" y="377" text-anchor="end">LTS 3</text>
<rect x="74" y="364" width="12.2" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="92.25" y="377" text-anchor="start">1</text>
<text class="ts" x="66" y="399" text-anchor="end">LTS 4</text>
<rect x="74" y="386" width="98.0" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="178.0" y="399" text-anchor="start">8</text>
<text class="ts" x="66" y="421" text-anchor="end">Avoid</text>
<rect x="74" y="408" width="196.0" height="16" fill="#d6008f" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="276.0" y="421" text-anchor="start">16</text>
<line class="grid" x1="74.0" y1="440" x2="74.0" y2="446"/>
<text class="ts" x="74.0" y="462" text-anchor="middle">0</text>
<line class="grid" x1="172.0" y1="440" x2="172.0" y2="446"/>
<text class="ts" x="172.0" y="462" text-anchor="middle">8</text>
<line class="grid" x1="270.0" y1="440" x2="270.0" y2="446"/>
<text class="ts" x="270.0" y="462" text-anchor="middle">16</text>
<line class="axis" x1="74" y1="440" x2="270" y2="440"/>
<text class="ts" x="10" y="488" text-anchor="start">How much each meter counts against a</text>
<text class="ts" x="10" y="508" text-anchor="start">route, LTS 3 = 1</text>
</svg>
</div>
<figcaption>On the calm ride types, the second and third sets, the search also never takes more LTS 4 or Avoid than the router's own first route. Calm uses the third set and reads every road and junction one level busier than it is. {c("rm_presets")}</figcaption>
</figure><p>From 80 on the slider up, RouteMaker's own search for calmer routes also weighs each route's exposure to busy
roads. Each meter of a level counts as this many meters of LTS 3 {c("rm_presets")}:</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Exposure weights by set">
<table>
<caption>Exposure weights by set, in meters of LTS 3</caption>
<thead><tr><th scope="col">Set</th><th scope="col">Ride types</th><th scope="col">LTS 2</th><th scope="col">LTS 3</th><th scope="col">LTS 4</th><th scope="col">Avoid</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Standard</th><td>Most ride types</td><td>0.03</td><td>1</td><td>2</td><td>3</td><td>Our default, not measured; LTS 2 only breaks ties</td></tr>
<tr><th scope="row">Stress-averse</th><td>Bikeshare, Rebalance Ride, Bikeshare + transit, Mountain Bike</td><td>0.03</td><td>1</td><td>8</td><td>16</td><td>Owner's choice; never more LTS 4 and Avoid than the router's first route</td></tr>
<tr><th scope="row">Not in control</th><td>Trailmaxxing, Cargo with passengers, Tandem</td><td>0.25</td><td>1</td><td>8</td><td>16</td><td>Owner's choice, as Stress-averse, with LTS 2 at a quarter</td></tr>
<tr><th scope="row">One level up</th><td>Calm</td><td colspan="4">The Not in control set, with every road read one level up: real LTS 2 counts 1, real LTS 3 counts 8, and real LTS 4 and up count as Avoid</td><td>Owner's choice</td></tr>
</tbody>
</table>
</div>
<p>Below 80 the router's own costing decides: at Everyday's 70, a mile of LTS 3 costs about 3 to 6 calm miles and
a mile of LTS 4 about 13 to 16 (<a href="/about/routing.html#costs">Routing</a>).</p>

"""

TRANSPORTATION = f"""<h2 id="transportation">Transportation ride types</h2>
<p>For getting somewhere. Bikeshare and Bike + transit have their own sections.</p>
<ul>
<li><strong>Everyday:</strong> everyday riding. It prefers paths and quiet streets, even when a busier road is
a little faster.</li>
<li><strong>Calm:</strong> for riders new to traffic. It treats every road as one level busier and
goes far around busy roads.</li>
<li><strong>E-bike:</strong> for assisted riding. It times trips at 15 mph and minds hills less.</li>
<li><strong>Cargo:</strong> for a long, heavy bike. It keeps to gentle grades and smooth surfaces and plans
around narrow gaps.</li>
</ul>
<figure id="fig-detour" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 230" role="img" aria-labelledby="fig-detour-t fig-detour-d" focusable="false" style="min-width:547px">
<title id="fig-detour-t">When a longer, calmer route is kept</title>
<desc id="fig-detour-d">A worked example. The most direct route is 4 miles and rides 1 mile of LTS 3. A calmer route is 5.5 miles and rides no LTS 3: it adds 1.5 miles to avoid 1 mile of busy road. A route more than a mile longer than the most direct one must buy its extra miles. At 70 on the Traffic slider, Everyday&#x27;s start, each mile added must avoid about a mile of LTS 3, so this route is not kept. At 80, Low-stress, a mile of LTS 3 avoided is worth up to two added miles, so it is kept.</desc>
<defs><marker id="ah-detour" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<circle cx="50" cy="160" r="7" class="fillacc"/>
<text class="ts" x="50" y="190" text-anchor="middle">Start</text>
<circle cx="420" cy="160" r="7" class="fillacc"/>
<text class="ts" x="420" y="190" text-anchor="middle">End</text>
<path d="M57,160 L413,160" stroke="#f3c81a" stroke-width="6" fill="none"/>
<text class="ts" x="235" y="150" text-anchor="middle">Most direct: 4 mi, 1 mi of LTS 3</text>
<path class="ln" d="M57,156 C120,40 350,40 413,156"/>
<text class="tb" x="235" y="58" text-anchor="middle">Calmer: 5.5 mi, no LTS 3</text>
<rect class="bxa" x="470" y="14" width="280" height="62" rx="6"/>
<text class="tb" x="610.0" y="41.5" text-anchor="middle">Adds 1.5 mi to avoid</text>
<text class="ts" x="610.0" y="57.5" text-anchor="middle">1 mi of LTS 3</text>
<rect class="bx" x="470" y="88" width="280" height="56" rx="6"/>
<text class="tb" x="610.0" y="112.5" text-anchor="middle">At 70 (Everyday): not kept</text>
<text class="ts" x="610.0" y="128.5" text-anchor="middle">up to 1 mi added per mile avoided</text>
<rect class="bx" x="470" y="156" width="280" height="56" rx="6"/>
<text class="tb" x="610.0" y="180.5" text-anchor="middle">At 80 (Low-stress): kept</text>
<text class="ts" x="610.0" y="196.5" text-anchor="middle">up to 2 mi added per mile avoided</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 380" role="img" aria-labelledby="fig-detour-n-t fig-detour-n-d" focusable="false">
<title id="fig-detour-n-t">When a longer, calmer route is kept</title>
<desc id="fig-detour-n-d">A worked example. The most direct route is 4 miles and rides 1 mile of LTS 3. A calmer route is 5.5 miles and rides no LTS 3: it adds 1.5 miles to avoid 1 mile of busy road. A route more than a mile longer than the most direct one must buy its extra miles. At 70 on the Traffic slider, Everyday&#x27;s start, each mile added must avoid about a mile of LTS 3, so this route is not kept. At 80, Low-stress, a mile of LTS 3 avoided is worth up to two added miles, so it is kept.</desc>
<defs><marker id="ah-detour-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<circle cx="30" cy="120" r="7" class="fillacc"/>
<text class="ts" x="30" y="146" text-anchor="middle">Start</text>
<circle cx="290" cy="120" r="7" class="fillacc"/>
<text class="ts" x="290" y="146" text-anchor="middle">End</text>
<path d="M37,120 L283,120" stroke="#f3c81a" stroke-width="6" fill="none"/>
<text class="ts" x="160" y="110" text-anchor="middle">Direct: 4 mi, 1 mi LTS 3</text>
<path class="ln" d="M37,116 C80,10 240,10 283,116"/>
<text class="tb" x="160" y="76" text-anchor="middle">Calmer: 5.5 mi, no LTS 3</text>
<rect class="bxa" x="10" y="170" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="195.5" text-anchor="middle">Adds 1.5 mi to avoid</text>
<text class="ts" x="160.0" y="215.5" text-anchor="middle">1 mi of LTS 3</text>
<rect class="bx" x="10" y="240" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="265.5" text-anchor="middle">At 70 (Everyday): not kept</text>
<text class="ts" x="160.0" y="285.5" text-anchor="middle">up to 1 mi per mile avoided</text>
<rect class="bx" x="10" y="310" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="335.5" text-anchor="middle">At 80 (Low-stress): kept</text>
<text class="ts" x="160.0" y="355.5" text-anchor="middle">up to 2 mi per mile avoided</text>
</svg>
</div>
<figcaption>A simplified example; the box has the full rule. The trade-off is our default, not measured {c("rm_presets")}.</figcaption>
</figure>
<details class="more"><summary>More: Transportation ride types</summary>
<div class="more-body">

<h3>Everyday</h3>
<p>Everyday riding that prefers paths and quiet streets, even when a busier road would be a little faster. It takes a much
faster way where that adds only a little LTS 3 (<a href="/about/routing.html">Much faster route</a>). The slider starts
at 70: a mile of LTS 3 costs about 3 to 6 calm miles and a mile of LTS 4 about 13 to 16. Traffic-free paths and
protected bike lanes count for a little less than a quiet street, so routes lean toward them.</p>
<p><strong>When a longer route is kept.</strong> These rules hold on every ride type below the top of the slider:</p>
<ul>
<li>Where the route would be more than 1.5 times as long as the most direct one (and over a mile longer), it is kept
only if the extra miles avoid enough busy road: a mile added must save about a mile of LTS 3 at Everyday, less as the
Traffic slider goes up. From 70 to 80 on the slider the extra distance a route may add for each mile of busy road it
avoids rises from one mile to two.</li>
<li>The 1.5 times is from the literature: in Portland, 95% of observed bike trips were less than 50% longer than the
shortest path {c("broach")}. The mile, the one-to-two miles and the unpaved allowance are our defaults, not measured.</li>
<li>A route more than a mile longer than the most direct one is weighed the same way even within 1.5 times it, so
a few yards either side of that line do not decide the route. A route the search finds after that is weighed the
same way, and is never more than 1.6 times that limit.</li>
<li>In this comparison a sidewalk longer than a short connector counts as an Avoid road on every ride type. A
sidewalk beside a busy road counts once, as Avoid, on Tandem as on the other calm ride types, not as the road
beside it as well. A footpath beside a busy road that the map does not mark as a sidewalk counts once too, at its
own rating, and is not part of a long run.</li>
<li>On Gravel, Mountain Goat and Mountain Bike the limit is longer by the unpaved distance the route rides (on
Mountain Bike, by what its trail saves when routes are compared: about half a mile for a mile of mountain-bike trail
and a quarter for a mile of unpaved path or track), so a long way around with no dirt or trail is held like any
other.</li>
<li>On Tandem, Cargo with passengers and Calm each mile of LTS 4 or Avoid a longer route avoids
counts as those ride types count it when choosing a route (as 8 miles of LTS 3), not as 2, so a shorter route is
not kept for a long run beside fast traffic.</li>
<li><strong>Half steps:</strong> a road at LTS 3.5 counts half as LTS 3 and half as LTS 4 wherever a longer route
is weighed; what a longer route saves of it is set against any LTS 3 it adds, so a route does not go miles around a
road at LTS 3.5 only to ride more plain LTS 3. LTS 4, Avoid roads and very high stress junctions it avoids still
count in full.</li>
<li><strong>Long runs:</strong> each foot past 1 mi [1.6 km] of LTS 3 or worse in one unbroken run, and past 0.25
mi [400 m] of LTS 4 or worse, counts twice, so a longer route can be worth going around one long run where it would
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
weighed with the others by the same rule, so a street route between a busy direct road and a long way around is not
missed. Not on Gravel, Mountain Goat or Mountain Bike. The half mile is our default, not measured.</li>
<li><strong>Easy MTB trails:</strong> with Surface set to <strong>Easy MTB trails</strong> (it starts at Paved and
gravel), routes may also use mountain-bike trails rated Green (IMBA 0 or 1 {c("osm_mtb_imba")}) and unrated ones, timed at no
more than 6.2 mph [10 km/h] there (MTB trails up to Level 2, 3 or 4 any trail up to that level, on Mountain Bike's
map); see <a href="/about/trails.html#easy-mtb">Easy MTB trails</a>.</li>
<li>Private drives and rough unpaved paths are planned around on every ride type
(<a href="#options">Options for any ride type</a>).</li>
</ul>
<h3>Calm</h3>
<ul>
<li><strong>Read one level busier:</strong> every road and junction is read one level busier than it is, so LTS 3
is treated as LTS 4, and busy roads are avoided hard.</li>
<li><strong>No distance limit:</strong> there is no limit on how far a route may go around a busy road (owner's
choice: unlike Trailmaxxing, this ride type is for riders who can't accept busier stretches). The calm search keeps
looking for a calmer way for as long as the plan's time allows. A target distance you set still holds it to 1.25
times that.</li>
<li><strong>Heavy traffic as Avoid:</strong> real LTS 4 and 4.5 roads count as Avoid roads do (owner's choice; real
LTS 3 keeps its own price): a way around them is always taken, however much longer, and each time a route turns onto
one and rides it, it pays the same large charge as entering an Avoid road. Nothing is closed: where there is no
other way the road is still used, and flagged. A longer way around a busy road (real LTS 3) is taken only where the
busy road it avoids is worth the extra miles, by the same rule as Trailmaxxing.</li>
<li><strong>The direct route, read too:</strong> where the calm route comes out more than 1.5 times the most direct
one, the direct route is read too, with its walks. It is used where it leaves no heavy-traffic road to ride and the
busy road (LTS 3) the longer route avoids is not worth its extra miles by that same rule. This is not a limit: a
direct route with heavy-traffic road that cannot be walked is never used, however long the calm one is. Where the
direct route is not used, one route between the two is read the same way: the calmest route the ride type finds at a
busier Traffic setting that is no more than 1.5 times the direct one.</li>
<li><strong>Transit offered:</strong> where a route still has to use real LTS 3 or worse, or is more than 1.5 times
the most direct one, RouteMaker offers transit and bikeshare instead, where there are any. Its Own Bike + transit and Bikeshare + transit
offers also try riding to a station or stop near where the busiest stretch begins, taking the train or bus past it
and riding on; that trip's row says "skips the busy stretch".</li>
<li><strong>Busy stretches flagged:</strong> a busy stretch left on the route is flagged in one line, with the road
and its length; where there is more than one, the line says their length in all and how many there are, and in Plan
a tap lists each by its road, the worst first (a stretch with more than a block, 260 ft [80 m], of heavy traffic
before any busy road without, however long).</li>
<li><strong>Walk the bike:</strong> where a route still rides a road rated LTS 4 or worse for up to about 0.5 mi
[800 m] and a sidewalk or path runs beside it, the directions say to walk your bike on the sidewalk there, the ride
says so ahead, the walk is drawn on the map, and the route's time counts it at walking pace. A busy stretch and the
next one less than about 80 ft [25 m] on are walked as one. A stretch ridden along the busy road itself counts from about 80 ft
[25 m]; a shorter one, or one that only crosses the road, is a crossing. The 80 ft is our default, not measured.</li>
<li><strong>Where no walk can be made</strong>, the plan looks once for a way around that stretch and takes it where it
rides at least a block less of such road and is no worse otherwise. A busier crossing on the way around counts
against the busy road it takes off, at twice that road's weight plus, for each stretch no longer ridden, the charge
for entering an Avoid road. No junction rules a way around out by itself: a very high stress junction it adds counts
for what such a junction costs on this ride (about 25 minutes of quiet riding; owner's choice, from a range of 20 to
30), and an Avoid-rated one for its 30 minutes, each against that same charge. A way around a very high stress
crossing that is looked for after this is not taken where, after its own walks, it leaves more such road to ride.
Where there is no way around, a road with no sidewalk is still ridden.</li>
<li><strong>Steep grades:</strong> grades past 5%, uphill or downhill, are marked on the map and avoided where they
can be, as on Mass Ride (<a href="/about/routing.html#steep">Steep grades</a>).</li>
</ul>
<h3>E-bike</h3>
<p>Leaves out ways mapped as closed to e-bikes, starts the Hills slider at 12%, so a more direct route over a hill wins where it is quicker, and
times trips at an assisted 15 mph [24 km/h]. Descents past 5% are marked on the map, not avoided
(<a href="/about/routing.html#steep">Steep grades</a>).</p>
<h3>Cargo</h3>
<ul>
<li><strong>Junctions:</strong> at a divided road that no signal holds, it gets no credit for the median: a long bike
does not fit the island, so the crossing counts in full (see <a href="/about/routing.html#junctions">Junctions</a>).</li>
<li><strong>Grades:</strong> gentle grades; grades past 5%, uphill or downhill, are marked on the map, not avoided
(<a href="/about/routing.html#steep">Steep grades</a>).</li>
<li><strong>Gates:</strong> few gates or barriers (each counts about 15 minutes when choosing a route, though only
30 seconds of it shows in the time; a plain, open gate not mapped narrower than 4.9 ft [1.5 m] costs nothing), and stronger avoidance of rough surfaces. It plans around stiles, kissing gates, turnstiles, steps and gaps too
narrow to pass, and marks them on the map
(<a href="/about/routing.html#barriers">Barriers</a>).</li>
<li><strong>Load:</strong> choose carrying cargo or with passengers; passengers start the slider at 80 and count
LTS 2 streets a little, so routes lean toward LTS 1. Electric assist switches to the e-bike map and a faster pace,
but hills still count: a loaded cargo bike's motor rarely makes a climb easy. We count a 250-watt
motor, off both the climb's time and its steepness cost. With a stronger one, move the hills slider toward Fastest.</li>
<li><strong>Waits and turns:</strong> when it chooses between routes, a wait at a junction counts twice, and so do a
sharp turn's extra and the time lost braking for a turn, because a heavy bike swings wide and is slow back to speed
(our defaults, unmeasured); the time shown is still the real wait.</li>
</ul>

</div></details>
"""

TRANSIT = f"""<h2 id="transit">Bikeshare</h2>
<figure id="fig-bikeshare" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 930 125" role="img" aria-labelledby="fig-bikeshare-t fig-bikeshare-d" focusable="false" style="min-width:600px">
<title id="fig-bikeshare-t">A bikeshare trip</title>
<desc id="fig-bikeshare-d">Start, walk to a dock with a bike, ride dock to dock on calm streets, walk from a dock with space, finish. Docks are ranked by walking time plus extra riding, from live availability.</desc>
<defs><marker id="ah-bikeshare" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="30" width="120" height="50" rx="6"/>
<text class="tb" x="70.0" y="59.5" text-anchor="middle">Start</text>
<rect class="bx" x="180" y="30" width="170" height="50" rx="6"/>
<text class="tb" x="265.0" y="51.5" text-anchor="middle">Walk</text>
<text class="ts" x="265.0" y="67.5" text-anchor="middle">to a dock with a bike</text>
<rect class="bxa" x="400" y="30" width="170" height="50" rx="6"/>
<text class="tb" x="485.0" y="51.5" text-anchor="middle">Ride</text>
<text class="ts" x="485.0" y="67.5" text-anchor="middle">dock to dock, calm streets</text>
<rect class="bx" x="620" y="30" width="170" height="50" rx="6"/>
<text class="tb" x="705.0" y="51.5" text-anchor="middle">Walk</text>
<text class="ts" x="705.0" y="67.5" text-anchor="middle">from a dock with space</text>
<rect class="bx" x="840" y="30" width="80" height="50" rx="6"/>
<text class="tb" x="880.0" y="59.5" text-anchor="middle">Finish</text>
<path class="ar" d="M130,55 L178,55" marker-end="url(#ah-bikeshare)"/>
<path class="ar" d="M350,55 L398,55" marker-end="url(#ah-bikeshare)"/>
<path class="ar" d="M570,55 L618,55" marker-end="url(#ah-bikeshare)"/>
<path class="ar" d="M790,55 L838,55" marker-end="url(#ah-bikeshare)"/>
<text class="ts" x="465" y="112" text-anchor="middle">Docks ranked by walking time plus extra riding, from live availability.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 432" role="img" aria-labelledby="fig-bikeshare-n-t fig-bikeshare-n-d" focusable="false">
<title id="fig-bikeshare-n-t">A bikeshare trip</title>
<desc id="fig-bikeshare-n-d">Start, walk to a dock with a bike, ride dock to dock on calm streets, walk from a dock with space, finish. Docks are ranked by walking time plus extra riding, from live availability.</desc>
<defs><marker id="ah-bikeshare-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="8" width="300" height="40" rx="6"/>
<text class="tb" x="160.0" y="33" text-anchor="middle">Start</text>
<path class="ar" d="M160.0,50 L160.0,69" marker-end="url(#ah-bikeshare-n)"/>
<rect class="bx" x="10" y="72" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="97" text-anchor="middle">Walk</text>
<text class="ts" x="160.0" y="117" text-anchor="middle">to a dock with a bike</text>
<path class="ar" d="M160.0,134 L160.0,153" marker-end="url(#ah-bikeshare-n)"/>
<rect class="bxa" x="10" y="156" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="181" text-anchor="middle">Ride</text>
<text class="ts" x="160.0" y="201" text-anchor="middle">dock to dock, calm streets</text>
<path class="ar" d="M160.0,218 L160.0,237" marker-end="url(#ah-bikeshare-n)"/>
<rect class="bx" x="10" y="240" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="265" text-anchor="middle">Walk</text>
<text class="ts" x="160.0" y="285" text-anchor="middle">from a dock with space</text>
<path class="ar" d="M160.0,302 L160.0,321" marker-end="url(#ah-bikeshare-n)"/>
<rect class="bx" x="10" y="324" width="300" height="40" rx="6"/>
<text class="tb" x="160.0" y="349" text-anchor="middle">Finish</text><text class="ts" x="10" y="392" text-anchor="start">Docks ranked by walking time plus extra</text>
<text class="ts" x="10" y="412" text-anchor="start">riding, from live availability.</text>
</svg>
</div>
<figcaption>Each system's live station feed, such as Capital Bikeshare's {c("cabi_gbfs")}.</figcaption>
</figure><h3>Bikeshare</h3>

<p><strong>Bikeshare</strong> is a classic bike (slower, avoids hills); <strong>Bikeshare e-bike</strong> is an e-bike.
Both use the bikeshare where you start, except one closed for the winter.</p>
<p><strong>No bike or no space?</strong> Press <strong>Dock not working</strong> for the next closest dock. Some systems have
no live counts here. For Richmond's, tap <strong>Live map</strong> on the planned trip, before you start.</p>
<p><strong>Leaving an e-bike outside a dock</strong> (Capital Bikeshare only, extra fee): lock it to a public bike rack at
your destination. Pick it in <strong>Bikeshare options</strong> in Go, or <strong>Where the ride ends</strong> in Plan's <strong>Bikeshare plan</strong>. Not
offered in DC's no-parking zones or more than about half a mile [800 m] from a dock.</p>
<p>Walking speed is
3 mph [4.8 km/h]. Every Bikeshare time also counts 60 seconds to take the bike and 30 seconds to return it, the
defaults of another trip planner, OpenTripPlanner, not measured here. Stations that have not reported for 30 minutes are ignored. A dock that adds less than
165 ft [50 m] of riding counts as "on your way". Of docks within a minute of the quickest, the plan takes the ones with
more bikes and free slots to spare (our default). The station lists always show the three best stations,
with e-bike counts.</p>
<p>Riding together: in Go, the party size (👥 and a number, with − and +; 1 to 8 people, 1 unless you change it)
shows under <strong>Ride type</strong> on Bikeshare, Bikeshare + transit and Rebalance Ride, and each tap plans again. The plan then takes a bike only from a dock with one of
your kind for each of you, and returns them only to a dock with a free slot for each; a party of two or more starts at a
dock, not at an e-bike outside one. On the ride, a planned dock left with fewer bikes or free slots than your party is
treated as an empty or full one, and Ride to the nearest dock looks for room for all of you. It travels in the route's
link.</p>
<h3>Rebalance Ride</h3>
<p>Moves a bikeshare bike from a crowded station to one that needs bikes. Rides like this can earn
reward points (Bike Angels in the Capital Bikeshare app); the points show there, not in RouteMaker.</p>
<p>Only around Washington, Pittsburgh, Philadelphia, New York, Stony Brook, Boston and Buffalo, which have live counts. It takes a start only: no destination, stops or route options. The plan walks to the crowded dock (at least
three quarters full) with the quickest walk among the 3 nearest, which are its 3 pick-up options, and the station list
shows pick-up stations only. Its end is a guess: as you reach the dock, Ride holds and asks <strong>Where to dock?</strong>,
with up to 3 docks that need bikes (at most a quarter full) from the live counts, nearest first. The ride goes to the one
you pick and ends by itself there; if the page reloads on the way, Resume rides on to that dock. With no list (no signal, or none needing bikes), <strong>Try again</strong> or ride to
the plan's own dock. The end screen shows <strong>Today's Rebalance Rides</strong>: trips, walking, riding and total time
since midnight, kept on this device only. <strong>Do another trip</strong> plans the next from where you are, and
<strong>Finish session</strong> ends.</p>
"""

ADVENTURE = f"""<h2 id="adventure">Adventure ride types</h2>
<p>For riding for its own sake:</p>
<ul>
<li><strong>Direct:</strong> the most direct route, taking some busy road to save time.</li>
<li><strong>Road Bike:</strong> pavement only where it can, with fewer turns.</li>
<li><strong>Tandem:</strong> a bike built for two: calm roads, few gates and gentle descents.</li>
<li><strong>Trailmaxxing:</strong> the calmest route, aimed at your target distance.</li>
<li><strong>Gravel, Mountain Goat and Mountain Bike:</strong> off the pavement, seeking climbs, or on mountain-bike
trails.</li>
</ul>
<figure id="fig-fast-busy" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 250" role="img" aria-labelledby="fig-fast-busy-t fig-fast-busy-d" focusable="false" style="min-width:547px">
<title id="fig-fast-busy-t">Time Direct must save to add a busy stretch</title>
<desc id="fig-fast-busy-d">A line chart. Across: the length of one unbroken stretch of LTS 4 a more direct route adds, 0 to 3 miles. Up: the minutes it must save door to door. 1 minute up to a quarter mile, 2 at half a mile, 4 at 1 mile, 10 at 2 miles and 18 at 3 miles: 4 minutes a mile for the first mile, 6 for the second and 8 for each mile after.</desc>
<defs><marker id="ah-fast-busy" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="70" y1="200.0" x2="710" y2="200.0"/>
<text class="ts" x="64" y="204.0" text-anchor="end">0</text>
<line class="grid" x1="70" y1="157.5" x2="710" y2="157.5"/>
<text class="ts" x="64" y="161.5" text-anchor="end">5</text>
<line class="grid" x1="70" y1="115.0" x2="710" y2="115.0"/>
<text class="ts" x="64" y="119.0" text-anchor="end">10</text>
<line class="grid" x1="70" y1="72.5" x2="710" y2="72.5"/>
<text class="ts" x="64" y="76.5" text-anchor="end">15</text>
<line class="grid" x1="70" y1="30.0" x2="710" y2="30.0"/>
<text class="ts" x="64" y="34.0" text-anchor="end">20</text>
<text class="ts" x="70.0" y="218" text-anchor="middle">0 mi</text>
<text class="ts" x="283.3333333333333" y="218" text-anchor="middle">1 mi</text>
<text class="ts" x="496.66666666666663" y="218" text-anchor="middle">2 mi</text>
<text class="ts" x="710.0" y="218" text-anchor="middle">3 mi</text>
<line class="axis" x1="70" y1="200" x2="710" y2="200"/>
<line class="axis" x1="70" y1="30" x2="70" y2="200"/>
<path class="ln" d="M70.0,191.5 L80.7,191.5 L91.3,191.5 L102.0,191.5 L112.7,191.5 L123.3,191.5 L134.0,189.8 L144.7,188.1 L155.3,186.4 L166.0,184.7 L176.7,183.0 L187.3,181.3 L198.0,179.6 L208.7,177.9 L219.3,176.2 L230.0,174.5 L240.7,172.8 L251.3,171.1 L262.0,169.4 L272.7,167.7 L283.3,166.0 L294.0,163.4 L304.7,160.9 L315.3,158.4 L326.0,155.8 L336.7,153.2 L347.3,150.7 L358.0,148.1 L368.7,145.6 L379.3,143.1 L390.0,140.5 L400.7,137.9 L411.3,135.4 L422.0,132.9 L432.7,130.3 L443.3,127.8 L454.0,125.2 L464.7,122.6 L475.3,120.1 L486.0,117.5 L496.7,115.0 L507.3,111.6 L518.0,108.2 L528.7,104.8 L539.3,101.4 L550.0,98.0 L560.7,94.6 L571.3,91.2 L582.0,87.8 L592.7,84.4 L603.3,81.0 L614.0,77.6 L624.7,74.2 L635.3,70.8 L646.0,67.4 L656.7,64.0 L667.3,60.6 L678.0,57.2 L688.7,53.8 L699.3,50.4 L710.0,47.0"/>
<text class="ts" x="206.0" y="197.6" text-anchor="start">4 min/mi</text>
<text class="ts" x="398.0" y="158.5" text-anchor="start">6 min/mi</text>
<text class="ts" x="590.0" y="105.80000000000001" text-anchor="start">8 min/mi</text>
<text class="ts" x="74" y="183.5" text-anchor="start">first ¼ mi free</text>
<text class="ts" x="70" y="22" text-anchor="start">Minutes it must save</text>
<text class="ts" x="390" y="240" text-anchor="middle">Length of one unbroken LTS 4 stretch</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 300" role="img" aria-labelledby="fig-fast-busy-n-t fig-fast-busy-n-d" focusable="false">
<title id="fig-fast-busy-n-t">Time Direct must save to add a busy stretch</title>
<desc id="fig-fast-busy-n-d">A line chart. Across: the length of one unbroken stretch of LTS 4 a more direct route adds, 0 to 3 miles. Up: the minutes it must save door to door. 1 minute up to a quarter mile, 2 at half a mile, 4 at 1 mile, 10 at 2 miles and 18 at 3 miles: 4 minutes a mile for the first mile, 6 for the second and 8 for each mile after.</desc>
<defs><marker id="ah-fast-busy-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="46" y1="240.0" x2="296" y2="240.0"/>
<text class="ts" x="40" y="244.0" text-anchor="end">0</text>
<line class="grid" x1="46" y1="187.5" x2="296" y2="187.5"/>
<text class="ts" x="40" y="191.5" text-anchor="end">5</text>
<line class="grid" x1="46" y1="135.0" x2="296" y2="135.0"/>
<text class="ts" x="40" y="139.0" text-anchor="end">10</text>
<line class="grid" x1="46" y1="82.5" x2="296" y2="82.5"/>
<text class="ts" x="40" y="86.5" text-anchor="end">15</text>
<line class="grid" x1="46" y1="30.0" x2="296" y2="30.0"/>
<text class="ts" x="40" y="34.0" text-anchor="end">20</text>
<text class="ts" x="46.0" y="258" text-anchor="middle">0 mi</text>
<text class="ts" x="129.33333333333331" y="258" text-anchor="middle">1 mi</text>
<text class="ts" x="212.66666666666666" y="258" text-anchor="middle">2 mi</text>
<text class="ts" x="296.0" y="258" text-anchor="middle">3 mi</text>
<line class="axis" x1="46" y1="240" x2="296" y2="240"/>
<line class="axis" x1="46" y1="30" x2="46" y2="240"/>
<path class="ln" d="M46.0,229.5 L50.2,229.5 L54.3,229.5 L58.5,229.5 L62.7,229.5 L66.8,229.5 L71.0,227.4 L75.2,225.3 L79.3,223.2 L83.5,221.1 L87.7,219.0 L91.8,216.9 L96.0,214.8 L100.2,212.7 L104.3,210.6 L108.5,208.5 L112.7,206.4 L116.8,204.3 L121.0,202.2 L125.2,200.1 L129.3,198.0 L133.5,194.8 L137.7,191.7 L141.8,188.6 L146.0,185.4 L150.2,182.2 L154.3,179.1 L158.5,175.9 L162.7,172.8 L166.8,169.7 L171.0,166.5 L175.2,163.3 L179.3,160.2 L183.5,157.1 L187.7,153.9 L191.8,150.8 L196.0,147.6 L200.2,144.4 L204.3,141.3 L208.5,138.2 L212.7,135.0 L216.8,130.8 L221.0,126.6 L225.2,122.4 L229.3,118.2 L233.5,114.0 L237.7,109.8 L241.8,105.6 L246.0,101.4 L250.2,97.2 L254.3,93.0 L258.5,88.8 L262.7,84.6 L266.8,80.4 L271.0,76.2 L275.2,72.0 L279.3,67.8 L283.5,63.6 L287.7,59.4 L291.8,55.2 L296.0,51.0"/>
<text class="ts" x="104.0" y="232.8" text-anchor="start">4 min/mi</text>
<text class="ts" x="179.0" y="184.5" text-anchor="start">6 min/mi</text>
<text class="ts" x="253.99999999999997" y="119.4" text-anchor="start">8 min/mi</text>
<text class="ts" x="50" y="221.5" text-anchor="start">¼ mi free</text>
<text class="ts" x="46" y="22" text-anchor="start">Minutes it must save</text>
<text class="ts" x="171" y="290" text-anchor="middle">One unbroken LTS 4 stretch</text>
</svg>
</div>
<figcaption>LTS 4.5 counts a quarter more and Avoid half more. Our defaults, not measured {c("rm_presets")}.</figcaption>
</figure>
<details class="more"><summary>More: Adventure ride types</summary>
<div class="more-body">

<h3>Direct</h3>
<p>As direct as possible: the most direct route, with some reduction for busy road (owner's choice). The slider
starts at 10, so a mile of LTS 4 costs only about 2 calm miles. The slider still shows 10.</p>
<ul>
<li><strong>A second plan at 0:</strong> left at 10, the ride is planned a second time at 0, the most direct end.
That route is used where the time it saves door to door, riding and waits together, is worth the busy road it adds,
by the table below. So a few busy blocks are ridden to save a few minutes, and a route that is mostly one long
arterial is not.</li>
</ul>
<div class="table-wrap" tabindex="0" role="region" aria-label="What Direct's more direct route must save">
<table>
<caption>What Direct's more direct route must save (our defaults, not measured)</caption>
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
Avoid here, as it does when Direct ranks routes: it is charged in the time a route must save, half more than the road
beside it. It is not in the quarter mile, which is for Avoid roads, so a route that saves the time is not refused for
a sidewalk the rider would leave for the road. Where a route used has more than a quarter mile [0.4 km] of such
sidewalk, the same route is planned once more with that sidewalk left out, so it rides the road beside it, and
whichever saves more beyond what its busy road costs is kept.</li>
<li><strong>Side paths:</strong> the time saved counts the crossings along a side path each route leaves too (see
<a href="/about/routing.html#junction-time">Routing</a>), so a road beside a side path broken by driveways can win.</li>
<li><strong>Halfway:</strong> a route halfway between the most direct one and Direct's own is weighed the same way,
where the most direct route is not used and where it is used only by paying for busy road; of two that pass, the
one that saves more beyond what its busy road costs is used.</li>
<li><strong>Ice:</strong> on a plan for ice, the more direct route's extra ice cost comes off the time it saves; a
descent of 8% or more is in that cost, by its grade and by how likely the ice is, and does not rule the route out by
itself.</li>
<li><strong>Very high stress junctions:</strong> a way around one is kept on Direct only where it adds no more than a
minute, or 3% of the trip, and on every ride type, up to 80 on the slider, only where it adds no more than 330 ft
[100 m] of LTS 4 (our defaults). The stress-averse ride types (Trailmaxxing and those like it) keep their own rule
instead: LTS 4 only in trade for such a junction.</li>
<li>A moved slider, Go's quick first route and a followed line are planned once.</li>
<li><strong>Winding trails:</strong> where the route rides 0.25 mi [400 m] or more of winding trail (our default),
that trail counts as an LTS 3 street, as on Road Bike. A winding trail bends through a total of 40 degrees or more
per 330 ft [100 m]. The route is then planned once more without it, and the better of the two is kept. The way around
may add a short stretch of LTS 4 road, up to a twentieth of the winding trail it takes off the route (our default,
not measured), and never an Avoid road. Where the way around every winding trail on the route is refused, the
longest winding stretch is planned around once more by itself.</li>
<li><strong>Waits and turns:</strong> a wait at a junction counts as the real seconds it is, and each change of
street 15 seconds, as on Everyday, plus the time lost braking for it, so a fast ride is chosen as close to real time
as it can be (owner's choice) (<a href="/about/routing.html#route-time">How a route's time is worked out</a>).</li>
</ul>
<h3>Road Bike</h3>
<p>For a road bike: keeps off gravel, dirt and winding trails where there is a paved way around, makes fewer turns,
and times the ride at a road bike's pace, 15.5 mph [25 km/h]. The traffic slider starts at 40, Balanced, and the
hills slider in the middle.</p>
<ul>
<li><strong>Its own map:</strong> gravel, fine gravel and compacted surfaces cost a road bike about eleven times a
paved path at its own settings, and a trail that bends through a total of 40 degrees or more per 330 ft [100 m], such as Sligo Creek
Trail's bending stretches, costs as much as an LTS 3 street on that map, and half a level more (LTS 3.5, our
default) when the route is chosen.</li>
<li><strong>Winding trails:</strong> where the route rides 0.25 mi [400 m] or more of winding trail it is planned
once more without it, so a road bike takes the LTS 3 street beside a winding trail, and may add LTS 4 road up to a
twentieth of the winding trail taken off, as on Direct. Its search for calm trails leaves winding trails out too.</li>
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
<li><strong>Weekends:</strong> At the weekend it rides Beach Drive and the other parkways closed to cars as
paths; when that weekend map is down, Plan says "There is no weekend road bike map right now, so this route counts
parkways like Beach Drive as roads with cars."</li>
<li><strong>Keep to roads:</strong> with "Keep to roads, not trails" on it plans on the roads-only map, where gravel
counts as compacted gravel, as on other ride types.</li>
<li>It replaces the Avoid gravel box: an older link with that box ticked on Everyday, Direct, Gravel or Mountain Goat
opens as Road Bike. On Calm or Trailmaxxing it keeps its own ride type and drops the box.</li>
</ul>
<h3>Tandem</h3>
<p>For a bicycle built for two. The rider behind does not steer, so the traffic slider starts at 80, as for Cargo
Bike with passengers, and LTS 2 streets count a little, so routes lean toward LTS 1. Times are at a tandem's pace,
13 mph [21 km/h] on the flat.</p>
<ul>
<li><strong>Junctions:</strong> at a divided road that no signal holds, it gets no credit for the median: a long bike
does not fit the island, so the crossing counts in full (see <a href="/about/routing.html#junctions">Junctions</a>).</li>
<li><strong>Grades:</strong> two riders are quick on the flat and slow up a climb, so the hills slider starts at 5%,
as on Group Ride, and descents steeper than 5% cost too, with two riders' weight on one set of brakes. Grades past
5%, uphill or downhill, are marked on the map, not avoided, as on Cargo
(<a href="/about/routing.html#steep">Steep grades</a>).</li>
<li><strong>Gates:</strong> a tandem is long and cannot thread a narrow gap, so a gate, cycle barrier or narrow bollard
counts about 15 minutes when RouteMaker chooses a route, though only 30 seconds of it shows in the time, and its
routes keep out of them where there is another way. A plain, open gate
not mapped narrower than 4.9 ft [1.5 m] costs nothing, so a tandem route can use a trail with one. Like Cargo,
it plans around stiles, kissing gates, turnstiles, steps and gaps too narrow to pass, and marks them on the map
(<a href="/about/routing.html#barriers">Barriers</a>).</li>
<li><strong>Turns, surfaces and waits:</strong> each change of street costs 30 seconds, as on Road Bike, because a
long bike swings wide at every corner. Rough surfaces cost as much as on Cargo. When it chooses between routes,
a wait at a junction counts twice, because both riders stop and start together, and a sharp turn's extra and the
time lost braking for a turn count twice (our default, unmeasured); the time shown is still the real wait.</li>
</ul>
<h3>Trailmaxxing</h3>
<ul>
<li>The calmest route, aimed at your target distance: paths, protected lanes and quiet streets, with busy streets only
where there is no other way. It finds the least stressful route, not the most trail, so it may add miles.</li>
<li><strong>Distance:</strong> with a target distance it aims at or under it and goes over only where the extra miles
buy a real cut in stress, never past 1.6 times the target (owner's choice): the limit is measured from the distance
you mean to ride, so a long ride between two near points is not held to the direct route. With no target it stays
within 1.6 times the router's quickest route (and at least 1 mi [1.6 km] more).</li>
<li><strong>Long trips:</strong> on a trip over about 19 mi [30 km], the later, longer look first tries a few calm
corridors through the trip's middle, such as long trails, and Plan lists any other corridor that works to choose
from (<a href="/about/architecture.html#request">Architecture</a>).</li>
<li><strong>Busy road left:</strong> where the route still rides more than 330 ft [100 m] of heavy-traffic road (LTS
4 or Avoid) that it could not get around, it is flagged in one line with the warnings, naming the road and its length
(the 330 ft is our default, not measured).</li>
<li>Surface set to Easy MTB trails lets it use Green and unrated mountain-bike trails too, as on Everyday, and MTB
trails up to Level 2, 3 or 4 harder ones.</li>
<li><strong>Waits:</strong> when it chooses between routes, a wait at a junction counts twice, because on a pleasure
ride the time is better spent riding than waiting at a light (owner's choice; the 2 is our default, unmeasured); the
time shown is still the real wait.</li>
</ul>
<h3>Gravel</h3>
<p>Unpaved roads and trails cost nothing extra, and it looks for gravel roads and dirt paths near the line, up to 1.25 times as long. It rides mountain-bike trails rated
Green (IMBA 0 or 1 {c("osm_mtb_imba")}) and unrated ones, which are mostly natural-surface trails within a gravel bike's range,
at the same cost as a gravel path; harder trails stay Mountain Bike's. A stretch that is mostly on one reads
"natural-surface trail" in the directions, on every ride type but Mountain Bike. A wait at a junction counts twice
when it chooses between routes, as on Trailmaxxing.</p>
<h3>Mountain Goat</h3>
<p>Looks for climbs: among a few alternative routes up to half again as long, picks the one that adds the most
sustained climbing for its extra miles, turns, waits and busy roads, or the direct route where none adds enough.
Climbs are categorized by length times grade, on elevation from the USGS 3D Elevation Program {c("usgs_3dep")}: Strava's
Category 4 to Hors Catégorie {c("strava_climbs")}, plus a Category 5 of our own for smaller climbs (a score over 4,000, owner's
choice). A wait at a junction counts twice when it chooses between routes, as on Trailmaxxing.</p>
<h3>Mountain Bike</h3>
<p>Seeks mountain-bike trails up to the level you choose (1 to 4 on the OpenStreetMap IMBA scale {c("osm_mtb_imba")}, default 2;
unrated trails count as 2), joined by calm roads: LTS 2 freely, LTS 3 freely for gaps under 0.5 mi [0.8 km] and priced beyond. A trail
mile counts as half a road mile, or 0.4 at your preferred level. It plans a loop from your start unless you turn the
loop off, never uses trails closed to bikes or mapped closed when wet, and links to MORE's trail conditions {c("more")} in
the DC-Baltimore area, and elsewhere to the land manager's page where there is one. A
wait at a junction counts twice when it chooses between routes, as on Trailmaxxing.</p>
<p>Mountain Bike, Mountain Goat and Gravel each work differently from the road ride types: <a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a> explains
how.</p>

</div></details>
"""

GROUP = f"""<h2 id="group">Group ride types</h2>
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
Everyday. A wait at a junction counts twice when it chooses between routes, because a red light splits the group,
which then waits to regroup (our default, unmeasured).</li>
<li><strong>Avoid junctions:</strong> like Mass Ride, it skips a junction rated Avoid where a way around adds no new
LTS 4 or Avoid road and is at most 1 mi [1.6 km] or 25% longer, whichever is more (our default, not measured).</li>
<li><strong>Shared paths and dirt:</strong> winding trails count as an LTS 3 street, as on Direct (see Direct for the 0.25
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
<li>Where the first way around still rides over half of those paths and unpaved stretches it is asked once more from
there, and where it cannot leave every path it is asked once more to leave the unpaved ones. Where the first way
around is taken and still rides 0.25 mi [400 m] or more of unpaved way, the second ask is for that unpaved way first.
Where an earlier step had already changed the route, the way around is checked against that route with its paths and
unpaved stretches counted at these same prices, not as calm trail (Road Bike and Direct: its winding trails). Turns
count in that choice too.</li>
<li>The map has no path widths, so wide and narrow paths count alike. With a dirt surface turned on, unpaved
stretches are not counted.</li>
</ul>
<h3>Mass Ride</h3>
<p>A large group taking the roadway, such as a bike party: roads only, no trails, no bike-lane preference, never
against a one-way street's traffic, few turns, at a parade pace of 6 mph [9.7 km/h]. No loops. The slider is locked
at 0, because a group of hundreds controls its lane. Its map shows how many riders a minute each road can carry
instead of traffic stress, for a ride of 100 to 2,000 riders {c("rm_flow_calibration")}, along with notes on federal land and reviewed
hazard reports. It works inside DC only, as DC is the only place with measured lane widths to work out that capacity
from; for a point outside DC, the app offers Group Ride with trails off. Its method is unlike any other ride type's:
<a href="/about/mass-ride.html">Mass Ride</a> explains it.</p>

</div></details>
"""

OPTIONS = f"""<h2 id="options">Options for any ride type</h2>
<p>Two sliders and a few switches work on any ride type: how much traffic you accept, how you feel about hills, and
whether to keep to roads. Under Advanced, Riding speed (also under the ride type in Plan), Waiting at lights and
stops and Turns at junctions are on most ride types.</p>
<figure id="fig-notches" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 230" role="img" aria-labelledby="fig-notches-t fig-notches-d" focusable="false" style="min-width:547px">
<title id="fig-notches-t">The Traffic slider&#x27;s named notches</title>
<desc id="fig-notches-d">The Traffic slider runs from 0, the most direct route, to 100, the calmest. Its named notches: Traffic tolerant at 10, Direct at 25, Balanced at 40, Prefers quiet at 70 (where Everyday starts), Low-stress at 80, Calm at 90 and Calm at any cost at 100. From 80 up, RouteMaker&#x27;s own search for calmer routes runs as well.</desc>
<defs><marker id="ah-notches" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="axis" x1="50" y1="110" x2="660" y2="110"/>
<rect class="bxa" x="538.0" y="104" width="122.0" height="12"/>
<text class="ts" x="50.0" y="140" text-anchor="start">0 Most direct</text>
<line class="axis" x1="111.0" y1="100" x2="111.0" y2="120"/>
<text class="tb" x="111.0" y="70" text-anchor="middle">10</text>
<text class="ts" x="111.0" y="86" text-anchor="middle">Traffic tolerant</text>
<line class="axis" x1="202.5" y1="100" x2="202.5" y2="120"/>
<text class="tb" x="202.5" y="160" text-anchor="middle">25</text>
<text class="ts" x="202.5" y="176" text-anchor="middle">Direct</text>
<line class="axis" x1="294.0" y1="100" x2="294.0" y2="120"/>
<text class="tb" x="294.0" y="70" text-anchor="middle">40</text>
<text class="ts" x="294.0" y="86" text-anchor="middle">Balanced</text>
<line class="axis" x1="477.0" y1="100" x2="477.0" y2="120"/>
<text class="tb" x="477.0" y="160" text-anchor="middle">70</text>
<text class="ts" x="477.0" y="176" text-anchor="middle">Prefers quiet</text>
<line class="axis" x1="538.0" y1="100" x2="538.0" y2="120"/>
<text class="tb" x="538.0" y="70" text-anchor="middle">80</text>
<text class="ts" x="538.0" y="86" text-anchor="middle">Low-stress</text>
<line class="axis" x1="599.0" y1="100" x2="599.0" y2="120"/>
<text class="tb" x="599.0" y="160" text-anchor="middle">90</text>
<text class="ts" x="599.0" y="176" text-anchor="middle">Calm</text>
<line class="axis" x1="660.0" y1="100" x2="660.0" y2="120"/>
<text class="tb" x="660.0" y="70" text-anchor="middle">100</text>
<text class="ts" x="660.0" y="86" text-anchor="middle">Calm at any cost</text>
<text class="ts" x="477.0" y="28" text-anchor="middle">Everyday starts here</text>
<path class="ar" d="M477.0,34 L477.0,96" marker-end="url(#ah-notches)"/>
<text class="ts" x="660.0" y="210" text-anchor="end">From 80: RouteMaker&#x27;s own calm search</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 480" role="img" aria-labelledby="fig-notches-n-t fig-notches-n-d" focusable="false">
<title id="fig-notches-n-t">The Traffic slider&#x27;s named notches</title>
<desc id="fig-notches-n-d">The Traffic slider runs from 0, the most direct route, to 100, the calmest. Its named notches: Traffic tolerant at 10, Direct at 25, Balanced at 40, Prefers quiet at 70 (where Everyday starts), Low-stress at 80, Calm at 90 and Calm at any cost at 100. From 80 up, RouteMaker&#x27;s own search for calmer routes runs as well.</desc>
<defs><marker id="ah-notches-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="axis" x1="60" y1="20" x2="60" y2="420"/>
<line class="axis" x1="52" y1="20.0" x2="68" y2="20.0"/>
<text class="tb" x="46" y="25.0" text-anchor="end">0</text>
<text class="ts" x="80" y="25.0" text-anchor="start">Most direct</text>
<line class="axis" x1="52" y1="60.0" x2="68" y2="60.0"/>
<text class="tb" x="46" y="65.0" text-anchor="end">10</text>
<text class="ts" x="80" y="65.0" text-anchor="start">Traffic tolerant</text>
<line class="axis" x1="52" y1="120.0" x2="68" y2="120.0"/>
<text class="tb" x="46" y="125.0" text-anchor="end">25</text>
<text class="ts" x="80" y="125.0" text-anchor="start">Direct</text>
<line class="axis" x1="52" y1="180.0" x2="68" y2="180.0"/>
<text class="tb" x="46" y="185.0" text-anchor="end">40</text>
<text class="ts" x="80" y="185.0" text-anchor="start">Balanced</text>
<line class="axis" x1="52" y1="300.0" x2="68" y2="300.0"/>
<text class="tb" x="46" y="305.0" text-anchor="end">70</text>
<text class="ts" x="80" y="305.0" text-anchor="start">Prefers quiet (Everyday)</text>
<line class="axis" x1="52" y1="340.0" x2="68" y2="340.0"/>
<text class="tb" x="46" y="345.0" text-anchor="end">80</text>
<text class="ts" x="80" y="345.0" text-anchor="start">Low-stress</text>
<line class="axis" x1="52" y1="380.0" x2="68" y2="380.0"/>
<text class="tb" x="46" y="385.0" text-anchor="end">90</text>
<text class="ts" x="80" y="385.0" text-anchor="start">Calm</text>
<line class="axis" x1="52" y1="420.0" x2="68" y2="420.0"/>
<text class="tb" x="46" y="425.0" text-anchor="end">100</text>
<text class="ts" x="80" y="425.0" text-anchor="start">Calm at any cost</text>
<rect class="bxa" x="54" y="340.0" width="12" height="80"/>
<text class="ts" x="80" y="460" text-anchor="start">From 80: the calm search runs</text>
</svg>
</div>
<figcaption>Each ride type starts the slider at its own notch (Ride types compared, above) {c("rm_presets")}.</figcaption>
</figure><ul>
<li><strong>Traffic slider:</strong> named notches from Traffic tolerant (10) through Direct (25), Balanced (40),
Prefers quiet (70), Low-stress (80) and Calm (90) to Calm at any cost (100), the right end's label.</li>
<li><strong>Hills slider:</strong> the steepest grade you can climb for several minutes in your lowest gears without
labored breathing, that is, while you could still talk (the talk test {c("ace_talk")}), 1% to 15%. Every climb counts as the
time it takes, and grades past yours count for more. Mountain Goat alone keeps its right half to seek climbs. A
route never gets busier just because you set a lower grade.</li>
<li><strong>Keep to roads, not trails</strong> uses the roads-only map.</li>
<li><strong>Weekend rides</strong> treat roads closed to cars at weekends, such as Beach Drive, as paths. The
weekend is Saturday and Sunday by day, until 6 PM on Sunday (the app's own window); a weekday federal holiday plans
as Weekday off-hours. Road Bike does this on its own map. A weekend Gravel, Mountain Goat, Mountain Bike, Easy
MTB trails or e-bike ride near such a road is planned both ways, and the better route is kept.</li>
<li><strong>Go's route choice</strong> draws up to two more routes beside yours, on ride types other than the
transit and walking ones, Run, Rebalance Ride and Mass Ride: <strong>More direct</strong>, up to two notches more
tolerant of traffic, shown only when it saves at least a minute, and <strong>Calmer</strong>, planned at the top of
the traffic slider, shown only when it takes at least 250 ft [80 m] off busy riding. Direct offers no Calmer. In Go,
press an option above Start ride, such as <strong>Calmer</strong> or <strong>Less waiting</strong>, to ride it at
once; each shows what it changes, such as "−0.9 mi busy, +3 min". Or press its line on the map to choose it; your
own setting stays as it was.</li>
</ul>
<h3>Private drives and rough paths</h3>
<ul>
<li><strong>Private drives:</strong> on every ride type, a driveway or an unnamed service road ridden from end to end
for 0.2 mi [320 m] or more, with none of your points on it, is treated as a private drive, closed where a way around
exists. The route is planned once more without it, and a way around that rides no such drive is ridden even where it
is busier, slower or longer (the answer says how much), up to the ride's own distance limit; where the way around
only moves to the next drive along, the route is planned once more without both. Only where neither finds a way
without one is the drive ridden, at 10 minutes more, as a school's grounds cost, and the answer says so. No way around
anything else adds one. A climb search does not add one. A loop's way back that adds one is not ridden, not even to
avoid an out-and-back: the way back is planned once more without it, and where that finds none, the route comes back
by a way without it, even if that is the way it went.</li>
<li><strong>Rough paths:</strong> on every ride type but Gravel, Mountain Bike and Mountain Goat, and unless Surface
is set to Easy MTB trails or harder, a rough unpaved path (dirt, grass and the like) counts as about LTS 2.5; where a
route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and the better kept. The way
around is also kept where it avoids as much busy road and rough path as it adds in miles, a very high stress junction
counted once at the weight the longer-route comparison gives it.</li>
<li><strong>Any unpaved path, at speed:</strong> a ride planned faster than 12.4 mph [20 km/h] (E-bike, Tandem, or
your own speed set above it) or on a bike that minds its surface (Direct, Cargo, Tandem, Bikeshare, or All paved
on) also counts each stretch of unpaved path the map knows of, gravel included, as twice its length, and plans once
more without it from 0.25 mi [400 m]. The 12.4 mph is the router's own pace for a gravel bike.</li>
<li>A way around any of these is kept only where the route then rides less of what it was planned around, by 0.25 mi
[400 m] or by half; where the first way around only moves to the next such stretch, the route is planned once more
without both. A longer way around must also be worth its extra miles, as every longer route must: the busy road it
avoids weighed against the distance it adds, the 10 minutes of a private drive counting as about that much riding
already paid for.</li>
<li>The 0.2 mi, the 0.25 mi, LTS 2.5, the twice and the half are our defaults, not measured.</li>
</ul>
"""

html = page(
    "ride-types",
    "Ride types",
    "How each RouteMaker ride type treats traffic, hills, surfaces and pace, with the cost figures behind them.",
    "".join([
        INTRO,
        COMPARE,
        BIKE_TRANSIT,
        WALK,
        RUN,
        COSTS,
        TRANSPORTATION,
        TRANSIT,
        ADVENTURE,
        GROUP,
        OPTIONS,
    ]),
    REFS,
)
