"""Routing: how ratings, junctions, closures and hills add up to a route's cost.
"""

from common import Refs, next_map, page
from figures import routing as fig

REFS = Refs([
    ("valhalla", "valhalla_costing"),
    "valhalla_bicyclecost",
    "rm_presets",
    "ddot_pci",
    "odot_apm",
    "mekuria",
    "broach",
    "zimmermann",
    "skov",
    "caviedes",
    "furth",
    "osm",
    "fajans",
    "dc_safer_streets",
    "de_stop_yield",
    "hcm6",
    "martin1998",
    "rm_hill_code",
    "usgs_3dep",
    "allen_coggan",
    "ace_talk",
    "skiba2012",
    "tobler1993",
    ("ddot_lts", "ddot_roadway_block"),
    ("md_wzdx", "vdot_wzdx", "wzdx_spec"),
    ("mpd", "alertdc", "nps_alerts"),
    "ddot_projects",
    "tops",
    ("protrack", "dcwater", "wssc"),
    "mdclosures",
    "purpleline",
    ("zoo_loop", "zoo_hours"),
    "deer_nps",
    "deer_mcp",
    "namacomp",
    "capitolregs",
    "nws_api",
    "openmeteo",
    "fcpa_alerts",
    "rm_routing",
    "rm_junctions",
    "cfr_4_30",
    "usc_16_1133",
    "noaa_coops",
    ("dc_dpw_snow", "ddot_snow"),
    "fdot_roadwatch",
    "rm_closure_agent",
    "rm_ice",
    "rm_scorecard",
])
c = REFS.c


INTRO = f"""
<p class="lead">RouteMaker gives every road, junction and closure a cost from its stress rating (Level of
Traffic Stress, LTS: 1 is calmest, 4 busiest), then picks the cheapest route for your ride type. This page lists the
costs; <a href="/about/stress.html">Stress ratings</a> explains the levels.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_ROUTING}
<ul>
<li>Every stretch costs its length times its level's cost.</li>
<li>Busy junctions cost extra, so a quiet street that crosses a highway at a stop sign is not treated as quiet.</li>
<li>Your ride type and the traffic slider set the costs; they never change a road's rating.</li>
<li>Real closures move a route. DC's planned-work permits never do.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How a road gets its level: <a href="/about/stress.html">Stress ratings</a>. Each ride type's settings: <a href="/about/ride-types.html">Ride types</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#engine">The routing engine</a></li>
<li><a href="#route-time">How a route's time is worked out</a></li>
<li><a href="#costs">What each level costs</a></li>
<li><a href="#penalties">Everything a route pays for</a></li>
<li><a href="#junctions">Junctions</a></li>
<li><a href="#hills">Hills</a></li>
<li><a href="#ride-types">How a ride type changes the costs</a></li>
<li><a href="#example">A worked example</a></li>
<li><a href="#closures">Closures</a></li>
<li><a href="#sensitive-areas">Routing near sensitive areas</a></li>
<li><a href="#riding">While you ride</a></li>
<li><a href="#weather">Weather</a></li>
<li><a href="#ice">Ice and snow</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

"""

ENGINE = f"""<h2 id="engine">The routing engine</h2>
<p>RouteMaker plans with Valhalla {c("valhalla")}, an open source routing engine. It gives Valhalla its own road map, with
each stretch's stress level, and sets Valhalla's bike options for your ride type. Then RouteMaker's calm search
asks for other routes and keeps the calmest one worth its extra distance.</p>
{fig.ENGINE}
<details class="more"><summary>More: The routing engine</summary>
<div class="more-body">

<ul>
<li><strong>The graphs.</strong> Valhalla's routing graphs are built from OpenStreetMap {c("osm")} with each way's stress
level written in; a few ride types plan on their own graph, such as roads only for Mass Ride
(<a href="/about/architecture.html">Architecture</a>).</li>
<li><strong>Valhalla's options.</strong> Each ride type sets Valhalla's bicycle costing {c("valhalla", "valhalla_bicyclecost", "rm_presets")}: the bike
(<code>bicycle_type</code>), its pace (<code>cycling_speed</code>), how far to avoid roads (<code>use_roads</code>,
the left half of the traffic slider), hills (<code>use_hills</code>) and rough surfaces
(<code>avoid_bad_surfaces</code>).</li>
<li><strong>Calm search.</strong> Past 80 on the traffic slider, RouteMaker asks Valhalla for alternatives, scores
each by its calm-mile cost, then excludes the busiest stretches and the worst crossings and asks again, up to 5 rounds
(our default) {c("rm_routing")}. It runs on a trip in one piece up to 37 mi [60 km]; only Trailmaxxing at the top of
the slider is searched leg by leg past 19 mi [30 km]. An ordinary plan has about 40 seconds, one over 93 mi [150 km]
or searched leg by leg 50, and one that is both up to 90. A route already found gets up to 15 more to be rated, never past 90 in all
(our defaults). At any setting, it also looks for a better turn just past a very high stress junction.</li>
<li><strong>Much faster route.</strong> On Everyday, where junctions cost 5 minutes or more, a route that saves at
least 5 minutes and 10% is taken instead. Any added steepness, at your Hills price, comes off the time saved. It may add up
to a quarter mile [400 m] of LTS 3, but no LTS 4, Avoid or red junctions, and no less LTS 1 (our defaults, unmeasured).
Only with no stops, up to 19 mi [30 km] apart, Traffic at 80 or below, Hills at 6% or 8%, All paved off,
Waiting at lights and stops, Turns at junctions and Sharp bends not raised, and not on a plan for ice {c("rm_routing")}.</li>
<li><strong>Calmer route found.</strong> Where the search ran out of time, did not run on a trip that long, or the
trip spans over 19 mi [30 km] (not a loop), the route shows at once and a later look carries on at the lowest
priority, for up to 90 seconds, or 4 minutes on a long trip whose points are all typed or map-picked places (our
defaults). If it
finds a route calmer by the search's own ranking and no busier, the route sheet says <strong>Calmer route
found</strong> with a <strong>Use it</strong> button {c("rm_routing")}. Not on Direct, and not for a plan around roads
you marked closed. What the look found is not kept past two minutes from the plan, or about five where every point is a
typed or map-picked place. The router's own answers for such a trip are kept 30 minutes.</li>
<li><strong>Corridors first.</strong> On a trip over 19 mi [30 km] the later look first tries a few calm corridors
through the trip's middle, such as long trails, one router call at a time, and stops asking while other riders'
plans are waiting. Plan lists up to two other corridors that work and are no busier, each named for its way through
the middle; Go takes the one route found {c("rm_routing")}.</li>
</ul>

</div></details>

"""

ROUTE_TIME = f"""<h2 id="route-time">How a route's time is worked out</h2>
<p>A route's time is the ride type's speed on flat, smooth road {c("valhalla_bicyclecost")} (11.2 mph [18 km/h] on Everyday), slowed for
climbs and rough surfaces, plus the waits at junctions {c("valhalla")}. A whole ride usually averages slower. To use your own
speed, set <strong>Riding speed</strong> (under the ride type in Plan, or in Ride settings under Advanced).</p>
<p><strong>Riding speed.</strong> From 6 to 30 mph [10 to 48 km/h]; until you move it, the ride type's own. It changes the
route as well as its time. The faster you ride, the more a stop or a slow turn costs beside the riding itself, so a fast
rider's route may stop less, sometimes on busier streets. Climbs still slow you and junction waits still
count, so the route's time, its arrival time and the ride's times to go all follow it, and Own Bike + transit ranks
and times its trips at it. Mass Ride and the share bikes keep their own pace. Moving it changes this trip only:
clearing the plan, opening another or reloading the page goes back to the ride type's default. Signed in, <strong>Make default for this ride type</strong>, under the slider, keeps a speed
for that ride type, in your account and on this device. A speed set before version 0.56 is every ride type's default until you make another there. It is never in a plan's link, so someone opening your link gets the route and times at
their own speed; a saved route or a Featured routes post keeps the times it was planned with.</p>

<p><strong>Grade.</strong> The engine multiplies the flat pace by a fixed factor for each stretch's
grade {c("valhalla_bicyclecost")}: slower up, faster down. On Everyday:</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Speed by grade on Everyday">
<table>
<caption>Speed by grade on Everyday</caption>
<thead><tr><th scope="col">Grade</th><th scope="col" class="num">Factor</th><th scope="col" class="num">Speed</th></tr></thead>
<tbody>
<tr><th scope="row">10% down or steeper</th><td class="num">2.2</td><td class="num">24.9 mph [40 km/h]</td></tr>
<tr><th scope="row">8% down</th><td class="num">2.0</td><td class="num">22.4 mph [36 km/h]</td></tr>
<tr><th scope="row">5% down</th><td class="num">1.7</td><td class="num">19.3 mph [31 km/h]</td></tr>
<tr><th scope="row">3% down</th><td class="num">1.4</td><td class="num">15.5 mph [25 km/h]</td></tr>
<tr><th scope="row">Flat</th><td class="num">1.0</td><td class="num">11.2 mph [18 km/h]</td></tr>
<tr><th scope="row">3% up</th><td class="num">0.85</td><td class="num">9.3 mph [15 km/h]</td></tr>
<tr><th scope="row">5% up</th><td class="num">0.75</td><td class="num">8.7 mph [14 km/h]</td></tr>
<tr><th scope="row">8% up</th><td class="num">0.55</td><td class="num">6.2 mph [10 km/h]</td></tr>
<tr><th scope="row">10% up</th><td class="num">0.5</td><td class="num">5.6 mph [9 km/h]</td></tr>
<tr><th scope="row">15% up or steeper</th><td class="num">0.3</td><td class="num">3.1 mph [5 km/h]</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>Surface.</strong> Rough surfaces are slower, by how much depending on the bike the ride type
asks the engine for {c("valhalla_bicyclecost")}. Everyday's hybrid bike rides compacted gravel at 80% of its pace,
dirt at 60% and loose gravel at 40%. The cross bike of Group Ride, Trailmaxxing, Gravel and Mountain Goat
is as quick on compacted gravel and loses less on dirt (70%) and loose gravel (50%). Mountain Bike's
mountain bike keeps its full pace on compacted gravel, 90% on dirt and 75% on loose gravel. Road Bike's
road bike, timed at 15.5 mph [25 km/h], is also slower on rough pavement (90%) and on any gravel. On every other
ride type, every way mapped plainly as gravel or fine gravel, road, track or path, counts as compacted gravel;
on Road Bike's own map, gravel, fine gravel and compacted all count as gravel. Loose gravel is pebbles, sand, plain unpaved, or a mixed value with gravel in it such as
gravel;dirt.</li>
<li><strong>Junctions.</strong> Each junction adds its wait: 4 seconds at a stop sign
ridden as a yield in DC {c("dc_safer_streets")} or Delaware {c("de_stop_yield")}, 8 at other stops {c("fajans")} (at Everyday's 11.2 mph [18 km/h]; about a quarter second more or
less for each km/h faster or slower, so 10 on Road Bike), about 4 to 24 at a signal by place, road and ride time,
and 12 to 30 waiting for a gap in a busier road (<a href="#junctions">Junctions</a>). The time shown is the real
wait. When routes are compared, some ride types count it more:
<div class="table-wrap" tabindex="0" role="region" aria-label="How much a junction wait counts when routes are compared">
<table>
<caption>How much a junction wait counts when routes are compared</caption>
<thead><tr><th scope="col">Ride type</th><th scope="col">Counts</th><th scope="col">Why</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Road Bike, Run</th><td>3×</td><td>a road rider loses their pace at every stop</td><td>our default</td></tr>
<tr><th scope="row">Tandem</th><td>2×</td><td>both riders stop and start together</td><td>our default</td></tr>
<tr><th scope="row">Cargo</th><td>2×</td><td>a heavy bike is slow back to speed</td><td>our default</td></tr>
<tr><th scope="row">Group Ride</th><td>2×</td><td>a red light splits the group, which waits to regroup</td><td>our default</td></tr>
<tr><th scope="row">Trailmaxxing, Gravel, Mountain Goat, Mountain Bike</th><td>2×</td><td>on a pleasure ride, time is better spent riding</td><td>owner's choice; the 2 our default</td></tr>
<tr><th scope="row">Direct</th><td>1×</td><td>a fast ride is about getting there soonest</td><td>owner's choice</td></tr>
<tr><th scope="row">Every other ride type</th><td>1×</td><td>the real seconds</td><td>our default</td></tr>
</tbody>
</table>
</div>
Plan's <strong>Waiting at lights and stops</strong> slider, or an AI assistant, can raise a ride type's weight, up
to five times, never lower it {c("rm_presets")}.</li>
<li><strong>Gates.</strong> The engine adds a wait at a gate whose access isn't marked {c("valhalla")}:
30 seconds on every ride type. On Cargo and Tandem a gate, cycle barrier or narrow bollard counts about
15 minutes when choosing a route, though only the 30 seconds shows in the time, so their routes keep out of them
where there is another way. A plain gate costs nothing on any ride type (the owner's
choice) if it is open to bikes, has no tag for motor vehicles, is not locked, has no opening hours and is not mapped
narrower than 4.9 ft [1.5 m]. Cargo and Tandem can then use trails such as the Riverwalk, and narrow gaps keep
their charge.</li>
<li id="barriers"><strong>Barriers on Cargo and Tandem.</strong> A
Cargo or Tandem route that crosses a stile, kissing gate, turnstile, steps or a gap mapped narrower than 3.3 ft
[1.0 m] is planned again round it, up to 4 times (our default), even where the way round is busier or longer. One
within about 80 ft [25 m] of the start, a stop or the end stays. If one is still in the way the route says so ("No way
round found: stile on this route. A cargo bike or tandem may not get through."); otherwise it lists the barriers it
crosses ("On this route: gate, bollard ×2 (width not mapped)."). A width that isn't mapped is said as not mapped, never
as clear. The map marks each with an octagon: red where a cargo bike or tandem cannot pass, amber otherwise. Only these
two ride types show the line and the marks (the owner's choice). Tap an amber mark for its card ("It
may be too narrow for your bike." or "Check it fits your bike.") and <strong>Go around</strong>, which plans the route
again round it (up to 20 a plan, our default). It then shows as a hollow octagon with <strong>Undo: go through
it</strong>, or stays red with "No way round found." The choice is for this plan only, never in a link.</li>
<li><strong>Sidewalks.</strong> A ridden sidewalk longer than 330 ft [100 m] is timed at 6 mph
[9.7 km/h] (owner's choice); a shorter one is a connector, such as a cut-through between cul-de-sacs, and keeps the
ride's pace. On Direct and Group Ride, and on any ride planned faster than 15 mph [24 km/h], such a sidewalk counts as
Avoid when routes are ranked: a price, never a closure, so a route with no other way still takes it {c("rm_presets")}. The
100 m and the 15 mph are our defaults, unmeasured.</li>
<li><strong>Walking.</strong> Where a way is marked walk your bike, the engine times it at walking
pace, 3.1 mph [5 km/h] {c("valhalla_bicyclecost")}. Where Calm suggests walking on the sidewalk past a
busy road, that stretch is timed at walking pace.</li>
<li><strong>Singletrack.</strong> Mountain Bike times singletrack at no more than 6.2 mph [10 km/h], and Gravel and
Mountain Goat time mountain-bike trails the same way (our default, the same for every terrain).</li>
<li><strong>Walkers.</strong> A park walk open to bikes is timed at no more than 8 mph [13 km/h].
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
<p>Without a Riding speed, Cargo's Electric assist switch times the trip at 11.2 mph
[18 km/h]; My e-bike with transit is timed at 15 mph [24 km/h], and the Bikeshare e-bike ride types
at 12.4 mph [20 km/h]. Your weight in Settings and
the Hills slider change which route is chosen, never the time shown: the climbing time in
<a href="#hills">Hills</a> is used only to compare routes. On a ride, the time to go starts from this,
with each climb and junction wait counted where it is along the route, and then follows your own pace (<a href="/about/using.html#ride">On the ride screen</a>).</p>

"""

COSTS = f"""<h2 id="costs">What each level costs</h2>
<p>A route's cost is counted in <strong>calm miles</strong>: a mile of quiet street counts as 1, and a busier
mile counts as if it were longer. On Everyday a mile of LTS 3 counts about 3 to 6 calm miles, and a mile of LTS 4
about 13 to 16.</p>
<figure id="fig-costs" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 410" role="img" aria-labelledby="fig-costs-t fig-costs-d" focusable="false" style="min-width:576px">
<title id="fig-costs-t">What a mile of busy road costs, by ride type</title>
<desc id="fig-costs-d">Range bars of calm miles per mile at each ride type&#x27;s starting slider. Mass Ride: LTS 3 and LTS 4 both 1. Direct: LTS 3 1.21 to 1.36, LTS 4 2.11 to 2.34. Group Ride and Mountain Goat: 1.93 to 2.85 and 5.38 to 6.25. Road Bike: the same. Everyday, Gravel, E-bike and Cargo carrying cargo: 2.88 to 5.79 and 12.85 to 15.83. Cargo with passengers and Tandem: 3.16 to 6.84 and 15.61 to 19.42. Trailmaxxing with no target distance: 6 and 11.</desc>
<defs><marker id="ah-costs" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="280.0" y1="8" x2="280.0" y2="364"/>
<text class="ts" x="280.0" y="380" text-anchor="middle">0</text>
<line class="grid" x1="370.0" y1="8" x2="370.0" y2="364"/>
<text class="ts" x="370.0" y="380" text-anchor="middle">5</text>
<line class="grid" x1="460.0" y1="8" x2="460.0" y2="364"/>
<text class="ts" x="460.0" y="380" text-anchor="middle">10</text>
<line class="grid" x1="550.0" y1="8" x2="550.0" y2="364"/>
<text class="ts" x="550.0" y="380" text-anchor="middle">15</text>
<line class="grid" x1="640.0" y1="8" x2="640.0" y2="364"/>
<text class="ts" x="640.0" y="380" text-anchor="middle">20</text>
<text class="t" x="270" y="36" text-anchor="end">Mass Ride</text>
<rect x="295.0" y="18" width="6.0" height="14" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="306.0" y="29" text-anchor="start">LTS 3: 1</text>
<rect x="295.0" y="38" width="6.0" height="14" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="306.0" y="49" text-anchor="start">LTS 4: 1</text>
<text class="t" x="270" y="86" text-anchor="end">Direct</text>
<rect x="299.0" y="68" width="6.0" height="14" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="312.48" y="79" text-anchor="start">LTS 3: 1.21 to 1.36</text>
<rect x="315.0" y="88" width="6.0" height="14" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="330.12" y="99" text-anchor="start">LTS 4: 2.11 to 2.34</text>
<text class="t" x="270" y="136" text-anchor="end">Group Ride, Mountain Goat</text>
<rect x="314.7" y="118" width="16.6" height="14" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="339.3" y="129" text-anchor="start">LTS 3: 1.93 to 2.85</text>
<rect x="376.8" y="138" width="15.7" height="14" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="400.5" y="149" text-anchor="start">LTS 4: 5.38 to 6.25</text>
<text class="t" x="270" y="186" text-anchor="end">Road Bike</text>
<rect x="314.7" y="168" width="16.6" height="14" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="339.3" y="179" text-anchor="start">LTS 3: 1.93 to 2.85</text>
<rect x="376.8" y="188" width="15.7" height="14" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="400.5" y="199" text-anchor="start">LTS 4: 5.38 to 6.25</text>
<text class="t" x="270" y="236" text-anchor="end">Everyday, Gravel, E-bike, Cargo (cargo)</text>
<rect x="331.8" y="218" width="52.4" height="14" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="392.22" y="229" text-anchor="start">LTS 3: 2.88 to 5.79</text>
<rect x="511.3" y="238" width="53.6" height="14" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="572.94" y="249" text-anchor="start">LTS 4: 12.85 to 15.83</text>
<text class="t" x="270" y="286" text-anchor="end">Cargo with passengers, Tandem</text>
<rect x="336.9" y="268" width="66.2" height="14" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="411.12" y="279" text-anchor="start">LTS 3: 3.16 to 6.84</text>
<rect x="561.0" y="288" width="68.6" height="14" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="637.5600000000001" y="299" text-anchor="start">LTS 4: 15.61 to 19.42</text>
<text class="t" x="270" y="336" text-anchor="end">Trailmaxxing (no target)</text>
<rect x="385.0" y="318" width="6.0" height="14" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="396.0" y="329" text-anchor="start">LTS 3: 6</text>
<rect x="475.0" y="338" width="6.0" height="14" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="486.0" y="349" text-anchor="start">LTS 4: 11</text>
<text class="ts" x="460.0" y="400" text-anchor="middle">Calm miles per mile ridden (a quiet street = 1)</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 620" role="img" aria-labelledby="fig-costs-n-t fig-costs-n-d" focusable="false">
<title id="fig-costs-n-t">What a mile of busy road costs, by ride type</title>
<desc id="fig-costs-n-d">Range bars of calm miles per mile at each ride type&#x27;s starting slider. Mass Ride: LTS 3 and LTS 4 both 1. Direct: LTS 3 1.21 to 1.36, LTS 4 2.11 to 2.34. Group Ride and Mountain Goat: 1.93 to 2.85 and 5.38 to 6.25. Road Bike: the same. Everyday, Gravel, E-bike and Cargo carrying cargo: 2.88 to 5.79 and 12.85 to 15.83. Cargo with passengers and Tandem: 3.16 to 6.84 and 15.61 to 19.42. Trailmaxxing with no target distance: 6 and 11.</desc>
<defs><marker id="ah-costs-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="12.0" y1="8" x2="12.0" y2="540"/>
<text class="ts" x="12.0" y="560" text-anchor="middle">0</text>
<line class="grid" x1="84.0" y1="8" x2="84.0" y2="540"/>
<text class="ts" x="84.0" y="560" text-anchor="middle">5</text>
<line class="grid" x1="156.0" y1="8" x2="156.0" y2="540"/>
<text class="ts" x="156.0" y="560" text-anchor="middle">10</text>
<line class="grid" x1="228.0" y1="8" x2="228.0" y2="540"/>
<text class="ts" x="228.0" y="560" text-anchor="middle">15</text>
<line class="grid" x1="300.0" y1="8" x2="300.0" y2="540"/>
<text class="ts" x="300.0" y="560" text-anchor="middle">20</text>
<text class="t" x="10" y="26" text-anchor="start">Mass Ride</text>
<rect x="23.4" y="34" width="6.0" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="34.4" y="47" text-anchor="start">LTS 3: 1</text>
<rect x="23.4" y="56" width="6.0" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="34.4" y="69" text-anchor="start">LTS 4: 1</text>
<text class="t" x="10" y="102" text-anchor="start">Direct</text>
<rect x="26.6" y="110" width="6.0" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="39.584" y="123" text-anchor="start">LTS 3: 1.21 to 1.36</text>
<rect x="39.4" y="132" width="6.0" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="53.696" y="145" text-anchor="start">LTS 4: 2.11 to 2.34</text>
<text class="t" x="10" y="178" text-anchor="start">Group Ride, Mountain Goat</text>
<rect x="39.8" y="186" width="13.2" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="61.040000000000006" y="199" text-anchor="start">LTS 3: 1.93 to 2.85</text>
<rect x="89.5" y="208" width="12.5" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="110.0" y="221" text-anchor="start">LTS 4: 5.38 to 6.25</text>
<text class="t" x="10" y="254" text-anchor="start">Road Bike</text>
<rect x="39.8" y="262" width="13.2" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="61.040000000000006" y="275" text-anchor="start">LTS 3: 1.93 to 2.85</text>
<rect x="89.5" y="284" width="12.5" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="110.0" y="297" text-anchor="start">LTS 4: 5.38 to 6.25</text>
<text class="t" x="10" y="330" text-anchor="start">Everyday, Gravel, E-bike, Cargo (cargo)</text>
<rect x="53.5" y="338" width="41.9" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="103.376" y="351" text-anchor="start">LTS 3: 2.88 to 5.79</text>
<rect x="197.0" y="360" width="42.9" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="189.04" y="373" text-anchor="end">LTS 4: 12.85 to 15.83</text>
<text class="t" x="10" y="406" text-anchor="start">Cargo with passengers, Tandem</text>
<rect x="57.5" y="414" width="53.0" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="118.49600000000001" y="427" text-anchor="start">LTS 3: 3.16 to 6.84</text>
<rect x="236.8" y="436" width="54.9" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="228.78400000000002" y="449" text-anchor="end">LTS 4: 15.61 to 19.42</text>
<text class="t" x="10" y="482" text-anchor="start">Trailmaxxing (no target)</text>
<rect x="95.4" y="490" width="6.0" height="16" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="106.4" y="503" text-anchor="start">LTS 3: 6</text>
<rect x="167.4" y="512" width="6.0" height="16" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/>
<text class="ts" x="178.4" y="525" text-anchor="start">LTS 4: 11</text>
<text class="ts" x="160.0" y="588" text-anchor="middle">Calm miles per mile ridden</text>
<text class="ts" x="160.0" y="608" text-anchor="middle">(a quiet street = 1)</text>
</svg>
</div>
<figcaption>Each bar is a range because faster and wider roads of the same level cost more. LTS 1 and 2 cost 1 (except on the ride types below that lean toward LTS 1). Trailmaxxing and Calm also rank LTS 4 and Avoid ahead of everything else, so these figures understate how hard they avoid them. {c("rm_presets")}</figcaption>
</figure><ul>
<li><strong>Within a level.</strong> A level's per-mile cost is a range: faster and wider roads of the same level cost
more, up to the top of the range {c("rm_presets")}. A half step (LTS 2.5, 3.5) costs halfway between its two levels.</li>
<li><strong>LTS 1 and 2</strong> cost 1 calm mile a mile, with a tiny tiebreak toward the calmer one on every ride
type; Trailmaxxing and Calm lean further toward LTS 1.</li>
<li><strong>Avoid</strong> costs at least as much a mile as LTS 4.5, plus about 2.5 calm miles [4 km] each time you
enter one.</li>
<li><strong>LTS 4.5</strong> costs about 5.7 calm miles a mile more than LTS 4 on most rides, with no entry charge
(owner's choice). Below 100 on the slider, that extra adds at most a quarter to a route, or 1 mi [1.6 km] on a short
one (our defaults, unmeasured).</li>
<li><strong>The slider's two halves.</strong> From 0 to 80 the slider sets Valhalla's <code>use_roads</code> {c("valhalla")},
from 1 at 0 down to 0.10 at 70 and 0 at 80. Past 80, RouteMaker's calm search accepts real extra distance for each
mile of LTS 3 it avoids: 0.6 mi at 85, 1.8 at 90, 4.4 at 95 and 10 at 100 (our defaults, unmeasured).</li>
<li><strong>Ranking at the calm end.</strong> At 100, and always on Trailmaxxing and Calm, routes are
ranked by the least LTS 4 and Avoid first, then the least LTS 3, then distance.</li>
</ul>
<p>The traffic slider sets how much more. The ride type sets where the slider starts:</p>
<figure id="fig-slider" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 830 322" role="img" aria-labelledby="fig-slider-t fig-slider-d" focusable="false" style="min-width:597px">
<title id="fig-slider-t">What the traffic slider does</title>
<desc id="fig-slider-d">A line chart over slider positions 0 to 100. The router&#x27;s willingness to use roads falls in a straight line from 1 at position 0 to 0.10 at 70 and reaches 0 at 80. Above 80 a second line, the calm search&#x27;s rate, rises steeply from 0 to 10: at 85 it is 0.6, at 90 1.8, at 95 4.4 and at 100 10 miles of detour accepted per mile of LTS 3 avoided. Ride types start at: Direct 10, Group Ride 40, Everyday and Gravel 70, Bikeshare 80, Calm and Trailmaxxing 100.</desc>
<defs><marker id="ah-slider" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="60.0" y1="30" x2="60.0" y2="220"/>
<text class="ts" x="60.0" y="238" text-anchor="middle">0</text>
<line class="grid" x1="130.0" y1="30" x2="130.0" y2="220"/>
<text class="ts" x="130.0" y="238" text-anchor="middle">10</text>
<line class="grid" x1="200.0" y1="30" x2="200.0" y2="220"/>
<text class="ts" x="200.0" y="238" text-anchor="middle">20</text>
<line class="grid" x1="270.0" y1="30" x2="270.0" y2="220"/>
<text class="ts" x="270.0" y="238" text-anchor="middle">30</text>
<line class="grid" x1="340.0" y1="30" x2="340.0" y2="220"/>
<text class="ts" x="340.0" y="238" text-anchor="middle">40</text>
<line class="grid" x1="410.0" y1="30" x2="410.0" y2="220"/>
<text class="ts" x="410.0" y="238" text-anchor="middle">50</text>
<line class="grid" x1="480.0" y1="30" x2="480.0" y2="220"/>
<text class="ts" x="480.0" y="238" text-anchor="middle">60</text>
<line class="grid" x1="550.0" y1="30" x2="550.0" y2="220"/>
<text class="ts" x="550.0" y="238" text-anchor="middle">70</text>
<line class="grid" x1="620.0" y1="30" x2="620.0" y2="220"/>
<text class="ts" x="620.0" y="238" text-anchor="middle">80</text>
<line class="grid" x1="690.0" y1="30" x2="690.0" y2="220"/>
<text class="ts" x="690.0" y="238" text-anchor="middle">90</text>
<line class="grid" x1="760.0" y1="30" x2="760.0" y2="220"/>
<text class="ts" x="760.0" y="238" text-anchor="middle">100</text>
<line class="grid" x1="60" y1="220.0" x2="760" y2="220.0"/>
<text class="ts" x="54" y="224.0" text-anchor="end">0</text>
<line class="grid" x1="60" y1="172.5" x2="760" y2="172.5"/>
<text class="ts" x="54" y="176.5" text-anchor="end">0.25</text>
<line class="grid" x1="60" y1="125.0" x2="760" y2="125.0"/>
<text class="ts" x="54" y="129.0" text-anchor="end">0.5</text>
<line class="grid" x1="60" y1="77.5" x2="760" y2="77.5"/>
<text class="ts" x="54" y="81.5" text-anchor="end">0.75</text>
<line class="grid" x1="60" y1="30.0" x2="760" y2="30.0"/>
<text class="ts" x="54" y="34.0" text-anchor="end">1</text>
<text class="ts" x="766" y="224.0" text-anchor="start">0</text>
<text class="ts" x="766" y="129.0" text-anchor="start">5</text>
<text class="ts" x="766" y="34.0" text-anchor="start">10</text>
<line class="axis" x1="60" y1="220" x2="760" y2="220"/>
<line class="axis" x1="60" y1="30" x2="60" y2="220"/>
<path class="ln" d="M60.0,30.0 L67.0,32.4 L74.0,34.9 L81.0,37.3 L88.0,39.8 L95.0,42.2 L102.0,44.7 L109.0,47.1 L116.0,49.5 L123.0,52.0 L130.0,54.4 L137.0,56.9 L144.0,59.3 L151.0,61.8 L158.0,64.2 L165.0,66.6 L172.0,69.1 L179.0,71.5 L186.0,74.0 L193.0,76.4 L200.0,78.9 L207.0,81.3 L214.0,83.7 L221.0,86.2 L228.0,88.6 L235.0,91.1 L242.0,93.5 L249.0,96.0 L256.0,98.4 L263.0,100.8 L270.0,103.3 L277.0,105.7 L284.0,108.2 L291.0,110.6 L298.0,113.1 L305.0,115.5 L312.0,117.9 L319.0,120.4 L326.0,122.8 L333.0,125.3 L340.0,127.7 L347.0,130.2 L354.0,132.6 L361.0,135.0 L368.0,137.5 L375.0,139.9 L382.0,142.4 L389.0,144.8 L396.0,147.3 L403.0,149.7 L410.0,152.1 L417.0,154.6 L424.0,157.0 L431.0,159.5 L438.0,161.9 L445.0,164.4 L452.0,166.8 L459.0,169.2 L466.0,171.7 L473.0,174.1 L480.0,176.6 L487.0,179.0 L494.0,181.5 L501.0,183.9 L508.0,186.3 L515.0,188.8 L522.0,191.2 L529.0,193.7 L536.0,196.1 L543.0,198.6 L550.0,201.0 L557.0,202.9 L564.0,204.8 L571.0,206.7 L578.0,208.6 L585.0,210.5 L592.0,212.4 L599.0,214.3 L606.0,216.2 L613.0,218.1 L620.0,220.0 L627.0,220.0 L634.0,220.0 L641.0,220.0 L648.0,220.0 L655.0,220.0 L662.0,220.0 L669.0,220.0 L676.0,220.0 L683.0,220.0 L690.0,220.0 L697.0,220.0 L704.0,220.0 L711.0,220.0 L718.0,220.0 L725.0,220.0 L732.0,220.0 L739.0,220.0 L746.0,220.0 L753.0,220.0 L760.0,220.0"/>
<path class="ln2" d="M60.0,220.0 L67.0,220.0 L74.0,220.0 L81.0,220.0 L88.0,220.0 L95.0,220.0 L102.0,220.0 L109.0,220.0 L116.0,220.0 L123.0,220.0 L130.0,220.0 L137.0,220.0 L144.0,220.0 L151.0,220.0 L158.0,220.0 L165.0,220.0 L172.0,220.0 L179.0,220.0 L186.0,220.0 L193.0,220.0 L200.0,220.0 L207.0,220.0 L214.0,220.0 L221.0,220.0 L228.0,220.0 L235.0,220.0 L242.0,220.0 L249.0,220.0 L256.0,220.0 L263.0,220.0 L270.0,220.0 L277.0,220.0 L284.0,220.0 L291.0,220.0 L298.0,220.0 L305.0,220.0 L312.0,220.0 L319.0,220.0 L326.0,220.0 L333.0,220.0 L340.0,220.0 L347.0,220.0 L354.0,220.0 L361.0,220.0 L368.0,220.0 L375.0,220.0 L382.0,220.0 L389.0,220.0 L396.0,220.0 L403.0,220.0 L410.0,220.0 L417.0,220.0 L424.0,220.0 L431.0,220.0 L438.0,220.0 L445.0,220.0 L452.0,220.0 L459.0,220.0 L466.0,220.0 L473.0,220.0 L480.0,220.0 L487.0,220.0 L494.0,220.0 L501.0,220.0 L508.0,220.0 L515.0,220.0 L522.0,220.0 L529.0,220.0 L536.0,220.0 L543.0,220.0 L550.0,220.0 L557.0,220.0 L564.0,220.0 L571.0,220.0 L578.0,220.0 L585.0,220.0 L592.0,220.0 L599.0,220.0 L606.0,220.0 L613.0,220.0 L620.0,220.0 L627.0,218.4 L634.0,216.5 L641.0,214.3 L648.0,211.8 L655.0,208.9 L662.0,205.5 L669.0,201.5 L676.0,196.9 L683.0,191.6 L690.0,185.3 L697.0,178.1 L704.0,169.7 L711.0,160.0 L718.0,148.7 L725.0,135.5 L732.0,120.2 L739.0,102.5 L746.0,81.8 L753.0,57.9 L760.0,30.0"/>
<line class="ard" x1="130.0" y1="30" x2="130.0" y2="220"/>
<line class="ard" x1="340.0" y1="30" x2="340.0" y2="220"/>
<line class="ard" x1="550.0" y1="30" x2="550.0" y2="220"/>
<line class="ard" x1="620.0" y1="30" x2="620.0" y2="220"/>
<line class="ard" x1="760.0" y1="30" x2="760.0" y2="220"/>
<text class="ts" x="134.0" y="44" text-anchor="start">Direct</text>
<text class="ts" x="344.0" y="44" text-anchor="start">Group</text>
<text class="ts" x="546.0" y="44" text-anchor="end">Everyday, Gravel</text>
<text class="ts" x="624.0" y="44" text-anchor="start">Bikeshare</text>
<text class="ts" x="746.0" y="112" text-anchor="end">Calm,</text>
<text class="ts" x="746.0" y="126" text-anchor="end">Trailmaxxing</text>
<text class="t" x="410" y="258" text-anchor="middle">Traffic slider position (0 = direct, 100 = calmest)</text>
<path class="ln" d="M60,284 L100,284"/>
<text class="t" x="108" y="288" text-anchor="start">Router&#x27;s willingness to use roads (left scale, 0 to 1)</text>
<path class="ln2" d="M60,306 L100,306"/>
<text class="t" x="108" y="310" text-anchor="start">Calm search: miles of detour accepted per mile of LTS 3 avoided (right scale, 0 to 10)</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 498" role="img" aria-labelledby="fig-slider-n-t fig-slider-n-d" focusable="false">
<title id="fig-slider-n-t">What the traffic slider does</title>
<desc id="fig-slider-n-d">A line chart over slider positions 0 to 100. The router&#x27;s willingness to use roads falls in a straight line from 1 at position 0 to 0.10 at 70 and reaches 0 at 80. Above 80 a second line, the calm search&#x27;s rate, rises steeply from 0 to 10: at 85 it is 0.6, at 90 1.8, at 95 4.4 and at 100 10 miles of detour accepted per mile of LTS 3 avoided. Ride types start at: Direct 10, Group Ride 40, Everyday and Gravel 70, Bikeshare 80, Calm and Trailmaxxing 100.</desc>
<defs><marker id="ah-slider-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line class="grid" x1="40.0" y1="20" x2="40.0" y2="196"/>
<text class="ts" x="40.0" y="216" text-anchor="middle">0</text>
<line class="grid" x1="86.0" y1="20" x2="86.0" y2="196"/>
<text class="ts" x="86.0" y="216" text-anchor="middle">20</text>
<line class="grid" x1="132.0" y1="20" x2="132.0" y2="196"/>
<text class="ts" x="132.0" y="216" text-anchor="middle">40</text>
<line class="grid" x1="178.0" y1="20" x2="178.0" y2="196"/>
<text class="ts" x="178.0" y="216" text-anchor="middle">60</text>
<line class="grid" x1="224.0" y1="20" x2="224.0" y2="196"/>
<text class="ts" x="224.0" y="216" text-anchor="middle">80</text>
<line class="grid" x1="270.0" y1="20" x2="270.0" y2="196"/>
<text class="ts" x="270.0" y="216" text-anchor="middle">100</text>
<line class="grid" x1="40" y1="196.0" x2="270" y2="196.0"/>
<text class="ts" x="34" y="201.0" text-anchor="end">0</text>
<line class="grid" x1="40" y1="108.0" x2="270" y2="108.0"/>
<text class="ts" x="34" y="113.0" text-anchor="end">0.5</text>
<line class="grid" x1="40" y1="20.0" x2="270" y2="20.0"/>
<text class="ts" x="34" y="25.0" text-anchor="end">1</text>
<text class="ts" x="276" y="201.0" text-anchor="start">0</text>
<text class="ts" x="276" y="113.0" text-anchor="start">5</text>
<text class="ts" x="276" y="25.0" text-anchor="start">10</text>
<line class="ard" x1="63.0" y1="20" x2="63.0" y2="196"/>
<line class="ard" x1="132.0" y1="20" x2="132.0" y2="196"/>
<line class="ard" x1="201.0" y1="20" x2="201.0" y2="196"/>
<line class="ard" x1="224.0" y1="20" x2="224.0" y2="196"/>
<line class="ard" x1="270.0" y1="20" x2="270.0" y2="196"/>
<line class="axis" x1="40" y1="196" x2="270" y2="196"/>
<line class="axis" x1="40" y1="20" x2="40" y2="196"/>
<path class="ln" d="M40.0,20.0 L42.3,22.3 L44.6,24.5 L46.9,26.8 L49.2,29.1 L51.5,31.3 L53.8,33.6 L56.1,35.8 L58.4,38.1 L60.7,40.4 L63.0,42.6 L65.3,44.9 L67.6,47.2 L69.9,49.4 L72.2,51.7 L74.5,53.9 L76.8,56.2 L79.1,58.5 L81.4,60.7 L83.7,63.0 L86.0,65.3 L88.3,67.5 L90.6,69.8 L92.9,72.0 L95.2,74.3 L97.5,76.6 L99.8,78.8 L102.1,81.1 L104.4,83.4 L106.7,85.6 L109.0,87.9 L111.3,90.1 L113.6,92.4 L115.9,94.7 L118.2,96.9 L120.5,99.2 L122.8,101.5 L125.1,103.7 L127.4,106.0 L129.7,108.3 L132.0,110.5 L134.3,112.8 L136.6,115.0 L138.9,117.3 L141.2,119.6 L143.5,121.8 L145.8,124.1 L148.1,126.4 L150.4,128.6 L152.7,130.9 L155.0,133.1 L157.3,135.4 L159.6,137.7 L161.9,139.9 L164.2,142.2 L166.5,144.5 L168.8,146.7 L171.1,149.0 L173.4,151.2 L175.7,153.5 L178.0,155.8 L180.3,158.0 L182.6,160.3 L184.9,162.6 L187.2,164.8 L189.5,167.1 L191.8,169.3 L194.1,171.6 L196.4,173.9 L198.7,176.1 L201.0,178.4 L203.3,180.2 L205.6,181.9 L207.9,183.7 L210.2,185.4 L212.5,187.2 L214.8,189.0 L217.1,190.7 L219.4,192.5 L221.7,194.2 L224.0,196.0 L226.3,196.0 L228.6,196.0 L230.9,196.0 L233.2,196.0 L235.5,196.0 L237.8,196.0 L240.1,196.0 L242.4,196.0 L244.7,196.0 L247.0,196.0 L249.3,196.0 L251.6,196.0 L253.9,196.0 L256.2,196.0 L258.5,196.0 L260.8,196.0 L263.1,196.0 L265.4,196.0 L267.7,196.0 L270.0,196.0"/>
<path class="ln2" d="M40.0,196.0 L42.3,196.0 L44.6,196.0 L46.9,196.0 L49.2,196.0 L51.5,196.0 L53.8,196.0 L56.1,196.0 L58.4,196.0 L60.7,196.0 L63.0,196.0 L65.3,196.0 L67.6,196.0 L69.9,196.0 L72.2,196.0 L74.5,196.0 L76.8,196.0 L79.1,196.0 L81.4,196.0 L83.7,196.0 L86.0,196.0 L88.3,196.0 L90.6,196.0 L92.9,196.0 L95.2,196.0 L97.5,196.0 L99.8,196.0 L102.1,196.0 L104.4,196.0 L106.7,196.0 L109.0,196.0 L111.3,196.0 L113.6,196.0 L115.9,196.0 L118.2,196.0 L120.5,196.0 L122.8,196.0 L125.1,196.0 L127.4,196.0 L129.7,196.0 L132.0,196.0 L134.3,196.0 L136.6,196.0 L138.9,196.0 L141.2,196.0 L143.5,196.0 L145.8,196.0 L148.1,196.0 L150.4,196.0 L152.7,196.0 L155.0,196.0 L157.3,196.0 L159.6,196.0 L161.9,196.0 L164.2,196.0 L166.5,196.0 L168.8,196.0 L171.1,196.0 L173.4,196.0 L175.7,196.0 L178.0,196.0 L180.3,196.0 L182.6,196.0 L184.9,196.0 L187.2,196.0 L189.5,196.0 L191.8,196.0 L194.1,196.0 L196.4,196.0 L198.7,196.0 L201.0,196.0 L203.3,196.0 L205.6,196.0 L207.9,196.0 L210.2,196.0 L212.5,196.0 L214.8,196.0 L217.1,196.0 L219.4,196.0 L221.7,196.0 L224.0,196.0 L226.3,194.5 L228.6,192.8 L230.9,190.8 L233.2,188.4 L235.5,185.7 L237.8,182.5 L240.1,178.9 L242.4,174.6 L244.7,169.6 L247.0,163.9 L249.3,157.2 L251.6,149.4 L253.9,140.4 L256.2,129.9 L258.5,117.7 L260.8,103.6 L263.1,87.1 L265.4,68.0 L267.7,45.8 L270.0,20.0"/>
<text class="t" x="160.0" y="242" text-anchor="middle">Traffic slider position</text>
<text class="t" x="160.0" y="262" text-anchor="middle">(0 = direct, 100 = calmest)</text>
<path class="ln" d="M10,289 L46,289"/>
<text class="t" x="56" y="294" text-anchor="start">Router&#x27;s willingness to use roads</text>
<text class="t" x="56" y="314" text-anchor="start">(left scale, 0 to 1)</text>
<path class="ln2" d="M10,341 L46,341"/>
<text class="t" x="56" y="346" text-anchor="start">Calm search: miles of detour</text>
<text class="t" x="56" y="366" text-anchor="start">accepted per mile of LTS 3</text>
<text class="t" x="56" y="386" text-anchor="start">avoided (right scale, 0 to 10)</text>
<path class="ard" d="M10,413 L46,413"/>
<text class="t" x="56" y="418" text-anchor="start">Where ride types start: Direct 10;</text>
<text class="t" x="56" y="438" text-anchor="start">Group 40; Everyday, Gravel 70;</text>
<text class="t" x="56" y="458" text-anchor="start">Bikeshare 80; Calm,</text>
<text class="t" x="56" y="478" text-anchor="start">Trailmaxxing 100</text>
</svg>
</div>
<figcaption>The left half of the slider tunes the router itself, through Valhalla's <code>use_roads</code> {c("valhalla")}. Past 80 the router is already as calm as it goes, so RouteMaker's own calm search takes over and trades real extra distance for less traffic. At 100 it ranks routes by the least LTS 4 and Avoid first, then the least LTS 3, then distance.</figcaption>
</figure>

"""

PENALTIES = f"""<h2 id="penalties">Everything a route pays for</h2>
<p>A route pays for every stretch by its stress level, every junction it crosses, each entry onto an Avoid road, cobblestones and rails, repeated roads, hills, surface and turns. All of it is counted in calm miles.</p>
<ul>
<li><strong>Each stretch</strong>, by its stress level: the calm-mile costs above. Faster and wider
roads of the same level cost more. A half step costs halfway between its two levels.</li>
<li><strong>Each junction</strong>, by what you cross or turn across and what controls it: see
<a href="#junctions">Junctions</a>.</li>
<li><strong>Each entry onto an Avoid road</strong>: about 2.5 calm miles [4 km] more.</li>
<li><strong>Cobblestones and rails in the road</strong>, such as Georgetown's
O and P Streets NW or the streetcar tracks on H Street NE: priced as heavily as a very busy road, so a route uses one only when the
way round is as bad. Not on Mass Ride, and not on paths. See
<a href="/about/stress.html#hazards">Cobblestones and rails</a>.</li>
<li><strong>Riding the same road twice</strong>: a repeated stretch counts 1.5 times, but never at the
price of more busy road.</li>
<li><strong>Hills</strong>, by the Hills slider (see <a href="#hills">Hills</a>), and <strong>surface</strong>, by the ride type: rough DC
pavement {c("ddot_pci")} costs a little more, and each ride type has its own view of gravel and trails.</li>
<li><strong>Turns</strong>: each change of street counts when choosing a route, never in the time shown.
<div class="table-wrap" tabindex="0" role="region" aria-label="What a turn counts when routes are compared">
<table>
<caption>What a turn counts when routes are compared</caption>
<thead><tr><th scope="col">Turn</th><th scope="col">Counts</th><th scope="col">Corner speed</th></tr></thead>
<tbody>
<tr><th scope="row">Plain turn (a change of street)</th><td>15 s; 30 s on Group Ride, Mass Ride, Road Bike, Tandem or with the Fewer turns option</td><td>11.5 mph [18.5 km/h]</td></tr>
<tr><th scope="row">Slight bend</th><td>none</td><td>20 mph [32 km/h]</td></tr>
<tr><th scope="row">Sharp turn</th><td>counts as 2 turns</td><td>8 mph [13 km/h]</td></tr>
<tr><th scope="row">U-turn</th><td>counts as 3 turns</td><td>5.7 mph [9.2 km/h]</td></tr>
<tr><th scope="row">Within 330 ft [100 m] of the turn before</th><td>1 turn more</td><td>-</td></tr>
</tbody>
</table>
</div>
<p>The counts and corner speeds are our defaults, unmeasured; which ride types count 30 seconds, and that sharp turns
count apart from waits, are the owner's choice. Plan's <strong>Turns at junctions</strong> slider sets a
plain turn from 0 to 60 seconds, and everything else a turn counts moves in step; at 0 turns cost nothing. Arriving faster than a turn's corner speed, you brake and speed up
again: a sharp turn costs about 3 seconds at 20 mph [32 km/h] and almost nothing at 11 mph [18 km/h]. Those seconds,
and the extra count for a sharp turn or U-turn, are multiplied by a sharp-turn weight: 3 on Road Bike, 2 on Tandem
and Cargo, 1 elsewhere (our defaults) {c("rm_presets")}. A bend with no junction, on a road or a trail, is not
a turn: it counts only with Plan's <strong>Sharp bends</strong> slider, off on every ride type. That counts each second lost
slowing for a bend too tight to ride at speed up to 5 times, and looks once for a way round the worst, with traffic
still first. At 12 mph [19 km/h] a bend tighter than about 36 ft [11 m] in radius slows you, at 20 mph [32 km/h] about
100 ft [30 m] (at a 15° lean, our default, unmeasured). A turn where you already stop or wait loses no
extra time, and a switchback on a climb counts as one plain turn. On the 38 test trips of RouteMaker's route
scorecard {c("rm_scorecard")}, counting 30 seconds cut turns by 4% at the Everyday setting with no more LTS 4, and by
7% at 25 on the slider for 1.7 mi more LTS 4 in all (measured). The turns shown on the route are a plain count.</p></li>
<li><strong>Stops and signals</strong>: the time a rider loses at each junction they give way at or wait
at, counted as that much quiet riding: see <a href="#junction-time">Time lost at junctions</a>.</li>
<li><strong>Crossings along a side path</strong>: on every ride type and at every slider position, each
driveway, side street or road a side path or a sidewalk beside a road crosses counts as quiet riding, for the
chance of a driver turning across it: 5 seconds for a driveway, alley or parking entrance, 15 for a neighborhood
street, 30 for a busier road, and half that where a signal holds the crossing. A junction with its own cost (see
<a href="#junctions">Junctions</a>) is not counted again, and a trail crossing a road away from one is left to the junction's own cost. From a one-way cycle track, a
side street quieter than the track's road is crossed on that road's right of way and costs nothing; driveways, and
side paths ridden both ways, keep their price. The order is
the owner's (driveways least, busy roads most); the seconds are our defaults, not measured.</li>
<li><strong>Closures</strong>: see <a href="#closures">Closures</a>.</li>
<li><strong>Exposure to busy roads</strong>, above 80 on the slider: a second search weighs each
route's riding on LTS 3, LTS 4 and Avoid, and accepts a longer route for less of it, up to a limit.
<a href="/about/ride-types.html#costs">Ride types</a> shows how heavily each ride type counts it.</li>
</ul>
<p>None of these change a road's rating: they change only what a route through it costs.</p>

"""

JUNCTIONS = f"""<h2 id="junctions">Junctions</h2>
<p>Crossing or turning onto a busy road is often the most stressful part of a ride, so each junction adds a cost in
calm miles. From DC to Baltimore and in Southwest Florida, every junction has been rated move by move: across, left,
straight on; elsewhere it is estimated (<a href="/about/coverage.html">Where it works</a>). A busy crossing with no signal can
cost as much as 2 extra miles of quiet street. Quiet streets meeting cost nothing.</p>
{fig.JUNCTION}<h3>Rated junctions</h3>
<p>There, every junction a bike rides through has been rated by RouteMaker's raters (AI agents working to RouteMaker's written rules, see <a href="/about/stress.html">Stress ratings</a>) from the evidence, movement by movement: straight across the busiest road, a left off or onto it,
and straight on along it. Each movement has a stress level on the road scale and the seconds a rider loses there.
The movement your route makes sets the junction's cost in place of the figures here; a right turn keeps them.
A left counts only where it turns off or onto the busiest road, and straight on counts as
crossing it only where it does: a left off a side path beside a busy road is not that road's left. A
movement rated below 2.5 costs nothing (the owner's choice), except a crossing or left rated 2 where you give way to
traffic that does not stop: a stop sign or nothing on your side, a crosswalk alone included. That costs about 0.08 calm
mi [400 ft], half a 2.5 (our default, unmeasured), so a signal or an all-way stop nearby can be worth a short way
round. From 2.5 up it follows the same scale: about 0.15 calm
mi [800 ft] at 2.5, 0.30 at 3, 0.53 at 3.5, 0.76 at 4 and 2 calm mi at 5; 4.5 sits halfway, about 1.4 calm mi (our
default, unmeasured). Rush hour multiplies it as it does any junction. A divided road's crossing counts once, not at
each half. A junction rating a rider suggested and a reviewer approved still comes first, and Mass Ride keeps its
own junction reading {c("rm_junctions")}.</p>
<figure id="fig-junction-rated" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 230" role="img" aria-labelledby="fig-junction-rated-t fig-junction-rated-d" focusable="false" style="min-width:547px">
<title id="fig-junction-rated-t">What a rated junction movement costs</title>
<desc id="fig-junction-rated-d">Bars of the cost of a rated movement in calm miles by its rated level: 2 where you give way to traffic that does not stop, 0.08; 2.5, 0.15; 3, 0.30; 3.5, 0.53; 4, 0.76; 4.5, 1.4; 5, 2. Below 2.5 otherwise, nothing.</desc>
<defs><marker id="ah-junction-rated" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="t" x="140" y="30" text-anchor="end">Rated 2, give way</text>
<rect class="fillacc" x="150" y="17" width="17.6" height="18" rx="2"/>
<text class="ts" style="font-size:13px" x="175.6" y="30" text-anchor="start">0.08 calm mi [129 m]</text>
<text class="t" x="140" y="60" text-anchor="end">Rated 2.5</text>
<rect class="fillacc" x="150" y="47" width="33.0" height="18" rx="2"/>
<text class="ts" style="font-size:13px" x="191.0" y="60" text-anchor="start">0.15 calm mi [241 m]</text>
<text class="t" x="140" y="90" text-anchor="end">Rated 3</text>
<rect class="fillacc" x="150" y="77" width="66.0" height="18" rx="2"/>
<text class="ts" style="font-size:13px" x="224.0" y="90" text-anchor="start">0.3 calm mi [483 m]</text>
<text class="t" x="140" y="120" text-anchor="end">Rated 3.5</text>
<rect class="fillacc" x="150" y="107" width="116.6" height="18" rx="2"/>
<text class="ts" style="font-size:13px" x="274.6" y="120" text-anchor="start">0.53 calm mi [853 m]</text>
<text class="t" x="140" y="150" text-anchor="end">Rated 4</text>
<rect class="fillacc" x="150" y="137" width="167.2" height="18" rx="2"/>
<text class="ts" style="font-size:13px" x="325.2" y="150" text-anchor="start">0.76 calm mi [1,223 m]</text>
<text class="t" x="140" y="180" text-anchor="end">Rated 4.5</text>
<rect class="fillacc" x="150" y="167" width="308.0" height="18" rx="2"/>
<text class="ts" style="font-size:13px" x="466.0" y="180" text-anchor="start">1.4 calm mi [2,253 m]</text>
<text class="t" x="140" y="210" text-anchor="end">Rated 5</text>
<rect class="fillacc" x="150" y="197" width="440.0" height="18" rx="2"/>
<text class="ts" style="font-size:13px" x="598.0" y="210" text-anchor="start">2 calm mi [3,219 m]</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 252" role="img" aria-labelledby="fig-junction-rated-n-t fig-junction-rated-n-d" focusable="false">
<title id="fig-junction-rated-n-t">What a rated junction movement costs</title>
<desc id="fig-junction-rated-n-d">Bars of the cost of a rated movement in calm miles by its rated level: 2 where you give way to traffic that does not stop, 0.08; 2.5, 0.15; 3, 0.30; 3.5, 0.53; 4, 0.76; 4.5, 1.4; 5, 2. Below 2.5 otherwise, nothing.</desc>
<defs><marker id="ah-junction-rated-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="t" x="10" y="25" text-anchor="start">2, give way</text>
<rect class="fillacc" x="105" y="12" width="6.4" height="18" rx="2"/>
<text class="ts" x="118.4" y="26" text-anchor="start">0.08 mi</text>
<text class="t" x="10" y="59" text-anchor="start">2.5</text>
<rect class="fillacc" x="105" y="46" width="12.0" height="18" rx="2"/>
<text class="ts" x="124.0" y="60" text-anchor="start">0.15 mi</text>
<text class="t" x="10" y="93" text-anchor="start">3</text>
<rect class="fillacc" x="105" y="80" width="24.0" height="18" rx="2"/>
<text class="ts" x="136.0" y="94" text-anchor="start">0.3 mi</text>
<text class="t" x="10" y="127" text-anchor="start">3.5</text>
<rect class="fillacc" x="105" y="114" width="42.4" height="18" rx="2"/>
<text class="ts" x="154.4" y="128" text-anchor="start">0.53 mi</text>
<text class="t" x="10" y="161" text-anchor="start">4</text>
<rect class="fillacc" x="105" y="148" width="60.8" height="18" rx="2"/>
<text class="ts" x="172.8" y="162" text-anchor="start">0.76 mi</text>
<text class="t" x="10" y="195" text-anchor="start">4.5</text>
<rect class="fillacc" x="105" y="182" width="112.0" height="18" rx="2"/>
<text class="ts" x="224.0" y="196" text-anchor="start">1.4 mi</text>
<text class="t" x="10" y="229" text-anchor="start">5</text>
<rect class="fillacc" x="105" y="216" width="160.0" height="18" rx="2"/>
<text class="ts" x="272.0" y="230" text-anchor="start">2 mi</text>
</svg>
</div>
<figcaption>A rated movement's cost by its level, before rush hour. Below 2.5 it costs nothing, but for the give-way case (our defaults, unmeasured, on the road scale {c("rm_junctions")}).</figcaption>
</figure>
<h3>Base costs and multipliers</h3>
<p>At a junction no rater has rated, a crossing or left turn takes our trained model's estimate where there is one. Anything else there, and any right turn, uses the base costs in the diagram above, multiplied by the
crossed road's speed, lanes and traffic, and by the time of day {c("odot_apm", "mekuria", "broach", "zimmermann", "skov", "caviedes")}:</p>
<ul>
<li><strong>Rush hour</strong> 1.25 times, or 2 times where you give way to an LTS 4 or Avoid road that no signal
stops; then crossing, joining or turning left across it costs at least 1.86 calm mi [3.0 km], ten minutes of riding.
An LTS 3.5 road gets halfway to both.</li>
<li><strong>Weekends</strong> 0.85 times; <strong>night</strong> 0.5 times in towns.</li>
<li><strong>A median refuge</strong> cuts a crossing to 0.75 times, but not on Cargo or Tandem where no signal
holds the road: a long bike does not fit the island. A marked trail crossing costs half.</li>
<li><strong>No junction</strong> costs more than 2 calm miles [3.2 km].</li>
</ul>
<p>The base costs and multipliers are derived from the crossing tables of Oregon DOT and the Mineta report {c("odot_apm", "mekuria")}
and the route-choice studies {c("broach", "zimmermann", "skov", "caviedes")} (our defaults, from the literature).</p>
<h3>Warnings and red junctions</h3>
<p>Junctions costing at least 800 ft [244 m] are marked orange in the route description, and
those costing at least 3,100 ft [945 m] are marked red. On long routes, red then orange junctions are asked round; a way round
is kept if it adds no red and makes busy crossings cheaper. Each warning describes the road, the
movement and the control in words.</p>
<p>When routes are compared, a junction marked red also counts as extra riding on top of its cost, more the calmer
the traffic slider is set: 25 minutes at the calm end, about 20 at Low-stress, 18 at Prefers quiet, and 2.5 at the
traffic-tolerant end. A longer way round one must still be worth its extra distance, and each red junction it avoids
is worth up to that much riding. The 25 minutes is our pick within the owner's range of 20 to 30; the
straight line between the two ends is our default, not measured.</p>
<h3>Half steps</h3>
<p>Where the road you cross, join or turn across is at a half step, LTS 2.5 or 3.5 (on the map,
or by its traffic as below), the junction costs halfway between what it would cost with that road a level calmer and a level
busier, at every hour, rush hour included, just as a stretch of such a road costs halfway
between its two levels. So rush hour's doubling and its 1.86 calm mi [3.0 km] floor for giving
way to an LTS 4 road reach an LTS 3.5 road halfway. LTS 2 costs nothing at a junction, so a
2.5 road costs half of what an LTS 3 road would, even at an all-way stop. If your own road is
at the same half step, it is read the same way, so neither road gains the right of way. A 4.5
road is priced as LTS 4. The route description gives the road's half step on the map after its name, as in
"(LTS 3.5)". The time lost at the junction (see
<a href="#junction-time">Time lost at junctions</a>) is not split.</p>
<h3>Reading a road by its traffic</h3>
<p>Every road at a junction (the roads you cross, join or turn off, and your own road, which decides
who has the right of way) is read by its traffic, not by its bike lane: a painted or protected lane does nothing
for a rider waiting for a gap in the traffic beside it. Where that reading is busier than the road's level
on the map, the junction uses it, at every control, signals and all-way stops included. It never makes a
road calmer.</p>
<ul>
<li>A road with two or more through lanes each way (three or more on a one-way) is read as LTS 3 above
20 mph [32 km/h] and LTS 4 from 30 mph [48 km/h], from Furth's table for sharing the lane {c("furth")}, unless a
traffic count shows 8,000 vehicles a day or fewer and its speed is under 35 mph [56 km/h], which keeps it at
LTS 3.</li>
<li>A road with one lane each way, or a one-way of one or two lanes, is read as the map rates riding in
its traffic with no bike lane: LTS 1 at 20 mph [32 km/h] or less, 2 at 25 mph [40 km/h], 3 at 30 mph
[48 km/h] and 4 from 35 mph [56 km/h]. A traffic count of 1,500 vehicles a day or fewer makes it a level
calmer (up to 35 mph [56 km/h]), more than 1,500 makes a 20 mph [32 km/h] road LTS 2, and 8,000 or more
makes it a level busier. An LTS 2 road is 2.5 from 5,000 a day, and a two-way LTS 3 road in a town is 3.5
from 12,000 and LTS 4 from 20,000.</li>
</ul>
<p>In short (Furth's tables {c("furth")}; a traffic count of 1,500 a day or fewer makes a 1-lane road a level calmer, 8,000 or more a level busier):</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="A junction&#x27;s roads, read by lanes, speed and traffic">
<table>
<caption>A junction's roads, read by lanes, speed and traffic</caption>
<thead><tr><th scope="col">Through lanes</th><th scope="col">Speed</th><th scope="col">Traffic</th><th scope="col">Read as</th></tr></thead>
<tbody>
<tr><th scope="row">2 or more each way (3 or more one-way)</th><td>over 20 mph [32 km/h]</td><td>any</td><td>LTS 3</td></tr>
<tr><th scope="row">2 or more each way (3 or more one-way)</th><td>30 mph [48 km/h] or more</td><td>over 8,000 a day, or 35 mph [56 km/h] or more</td><td>LTS 4</td></tr>
<tr><th scope="row">1 each way, or a one-way of 1 or 2</th><td>20 mph [32 km/h] or less</td><td>1,500 a day or fewer / more</td><td>LTS 1 / 2</td></tr>
<tr><th scope="row">1 each way, or a one-way of 1 or 2</th><td>25 mph [40 km/h]</td><td>-</td><td>LTS 2 (2.5 from 5,000 a day)</td></tr>
<tr><th scope="row">1 each way, or a one-way of 1 or 2</th><td>30 mph [48 km/h]</td><td>-</td><td>LTS 3 (3.5 from 12,000, LTS 4 from 20,000 a day, two-way in a town)</td></tr>
<tr><th scope="row">1 each way, or a one-way of 1 or 2</th><td>35 mph [56 km/h] or more</td><td>-</td><td>LTS 4</td></tr>
</tbody>
</table>
</div>
<p>A narrower road with no posted speed, a road with no speed mapped, a road closed to cars at your ride's
time and Mass Ride keep the map's level. Where your own road keeps its map level that way and nothing is mapped at the
junction, a tie for the right of way goes to you if the other road reached your level only through its traffic (its
bike lane gave it a lower level on the map). A road whose traffic makes it busier than yours still has the right of
way over you. A divided road's carriageway is read as a one-way road of its own lanes, with the whole road's traffic
count: unlike the map's rating, which treats it as two-way, the steps for a busy two-way road in a town (3.5 from
12,000 vehicles a day, LTS 4 from 20,000) do not apply to it. A protected lane mapped as a way of its own is a path:
it keeps its map level, and the road beside it, which gets no credit for the lane, is read by its traffic. A
protected lane mapped as part of a busy road is not a path: a left turn off it costs what the same left off the road
does. An agency's or the owner's low rating of a road for riding along it does not make its junctions cheaper. The
warning still names the road's level on the map, and gives its lanes and speed: "Crossing a 4-lane 30 mph
(48 km/h) road, stop sign on your side".</p>
<h3>Signals and flashing lights</h3>
<p>The control at a junction (a signal, a stop sign or none) comes from OpenStreetMap {c("osm")}.
The traffic signal lists of the District, Maryland's State Highway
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
<p>The routing engine times a junction at about a second, whatever controls it. So route times and the
choice between routes also count the time a rider loses at each junction on the route. Signal waits were measured on
the project owner's own rides, summarized in RouteMaker's junction notes {c("rm_junctions")}; the 8 seconds of a full
stop follows the energy cost of stopping {c("fajans")} at Everyday's pace (derived):</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Time lost at a junction">
<table>
<caption>Time lost at a junction</caption>
<thead><tr><th scope="col">At the junction</th><th scope="col">Time added</th></tr></thead>
<tbody>
<tr><th scope="row">A traffic signal</th><td>The average wait per pass, green lights included, measured on the
project owner's rides. In big, dense cities (100,000 people and 3,500 per square mile or more, our default; DC, Baltimore, Arlington, Richmond, Philadelphia, New York and Boston among them): 17, 13 or 9 seconds crossing or
turning onto the busiest road there where it is big, secondary or other, and 8, 6 or 9 riding along it; times 0.68 at
night, 1.14 at weekday rush, 1.15 weekday off-hours and 1.01 at weekends. Elsewhere: 24, 15 or 10, at any
time</td></tr>
<tr><th scope="row">Giving way to a neighborhood street: crossing one as busy as yours, turning onto one, or coming off a path that runs beside no road (see below)</th><td>8 seconds, one stop and back up to speed {c("fajans")}</td></tr>
<tr><th scope="row">The same in DC and Delaware</th><td>4 seconds: the law lets riders treat a stop sign as a yield {c("dc_safer_streets")} {c("de_stop_yield")}; inferred</td></tr>
<tr><th scope="row">Giving way to a busier road that does not stop</th><td>12, 20 or 30 seconds, waiting for a gap, by how busy the road is {c("hcm6")}; inferred</td></tr>
<tr><th scope="row">You are on the busier road, turn off onto a quieter street, or only pass driveways, alleys and side streets</th><td>Nothing</td></tr>
</tbody>
</table>
</div>
<p>At a rated junction the wait keeps these measured figures, scaled by how slow the raters found it against
others of its kind, from half to twice (our default, unmeasured): their raw seconds ran about twice the measured
ones, such as 30 seconds against 13.5 crossing at a signal, so the measured figures set the level and the ratings
rank junctions within it.</p>
<p>A big road is a trunk or primary road, or one with 4 or more lanes or a speed limit of 40 mph [64 km/h] or
more. The city limits come from the Census Bureau's 2023 boundaries, and DC's from OpenStreetMap. When routes are compared, a signal counts
the wait at a red instead, also measured on the owner's rides {c("rm_junctions")}: in the cities 29, 21 or 20 seconds crossing or
turning onto a big, secondary or other road and 25, 20 or 20 riding along it, by the same ride-time factors; outside them 45 seconds crossing or turning onto a big road and 30 at any other, counted
twice, because a long light is a pain (the owner's choice). A light where you may need to press a button is ranked
as an ordinary signal on every ride type (the owner's choice, as most of them run on a timer). On
Road Bike, which counts its waits three times, and on the ride types that count them twice, a wait counts at most five times the wait at a
red (the owner's choice), and a signal never more than the stop sign across the same road (our default).</p>
<p>A route does not U-turn around the end of a median. Where a road with a median is mapped as two one-way
roadways of the same name meeting at the median's nose, the U-turn from one onto the other, across the oncoming
lanes, is closed to the router, except where it is the only way on, or where a roadway is open to bikes both
ways.</p>
<p>A path beside a road (a side path, a cycle track mapped as its own way, or a sidewalk ridden) takes that
road's right of way: its side streets cost what they cost a rider on the road, at a signal it waits as the road's own
traffic does, since a cycle track runs on the same light cycle as its road, and riding straight on back into the
road is no give-way (owner's choice). Crossing that road, a park trail, and a path whose road RouteMaker cannot read
still give way, at the seconds above.</p>
<p>At an all-way stop everyone stops, so crossing a busier road there is one stop, 8 seconds, not the wait for a
gap. Junctions a few yards apart, such as the two halves of a divided road, count once, at the dearest.
A flashing light is priced by who gives way, not as a signal, so crossing a busier road at one costs the
wait for a gap, 12, 20 or 30 seconds by how busy that road is, rather than a signal's wait. This is time, not
stress: a junction's cost for traffic is still the one above. The same time is shown in the route's time and
counted in the route search as that much quiet riding, so of two equally calm routes about the same
length, the one with fewer stops is preferred.</p>

"""

HILLS = f"""<h2 id="hills">Hills</h2><p>The Hills slider is the steepest grade you can climb for a few minutes without gasping (1% to 15%). Every
climb costs its time. A climb steeper than your grade also costs a penalty, used only to choose the route. Avoiding
hills never makes a route busier. Not sure? Leave the slider where your ride type puts it.</p>{fig.HILLS}
<h3 id="steep-pitches">Very steep pitches</h3>
<p><strong>Asked to go around.</strong> Where the Hills slider is at about 5% or lower (where Cargo, Tandem, Group Ride,
Calm and Bikeshare's classic bike start; not on a Mass Ride), a route that still climbs a very steep
pitch, past 8% for 330 ft [100 m] or more, is asked around up to three times. The way around is taken where it climbs
less of such pitch, is worth its length at your hill cost, and is no busier. A pitch at the very start or end of a
trip is asked around too, to within 160 ft [50 m] of the point: a place on a hill can often be reached from its other
side. The 5%, the three tries and the 160 ft are our defaults, not measured.</p>
<p><strong>Steep descents.</strong> On Cargo, Tandem, E-bike and Calm, a very steep descent of 10%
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
<p><strong>Pushing a cargo bike.</strong> On Cargo without a motor, a very steep climb the rider cannot hold at
5 mph [8 km/h] for as long as it lasts, at the bike's loaded weight and your Hills setting, counts as pushed when a
way around it is weighed: its time on foot beside the bike, and four seconds more for each second pushed, the price
pushing has everywhere else. So 850 ft [258 m] at 11% with passengers counts about 21 minutes, and a level way around
wins unless it is far longer or crosses a very high stress junction. A way around may then be busier, by as much LTS 3
as the pushing it saves is worth in flat riding. The pitch counts in part from where it is just past the rider and in
full where it takes half again what the rider can hold; that half, and counting it on Cargo only, are our
defaults, not measured.</p>


<h3>Time, always</h3>
<p>RouteMaker works a climb out with the standard cycling power model {c("martin1998", "rm_hill_code")}. Grades are read over at least 1,000 ft [300 m], because the
elevation data {c("usgs_3dep")}, sampled every 98 ft [30 m], is too noisy for steeper pitches over a shorter
distance to be trusted, and a short kick averages out. On each rise a standard rider and bike of 198 lb
[90 kg] climb at an easy endurance pace, 65% of FTP, never faster than the ride's speed on the flat and never
slower than 5 mph [8 km/h]. The extra seconds over the flat cost what the same seconds of flat riding do.
Your weight in Settings moves at that same power, so a loaded bike climbs slower, down to walking pace; the
penalty below does not change with weight on a bike without a motor, since loaded bikes usually have low gears. This climbing time is used only to choose between routes. The time a route
shows on a climb is the engine's (<a href="#route-time">How a route's time is worked out</a>).</p>
<h3>Past your grade</h3>
<p>The penalty follows a power curve, though you set only the grade: your grade is where holding 5 mph
[8 km/h] in a low gear takes the top of Zone 2, 75% of FTP {c("allen_coggan")}, about where breathing starts to
get harder {c("ace_talk")}. Where a climb's effort, weighed by how long it lasts (below), is more than the endurance pace, each second of it adds a
penalty that grows quickly with the power past that pace:</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="The steepness penalty, past the endurance pace">
<table>
<caption>The steepness penalty, past the endurance pace</caption>
<thead><tr><th scope="col">Power a climb takes, as a share of FTP, weighed by how long it lasts</th><th scope="col">Penalty for each second of it</th></tr></thead>
<tbody>
<tr><th scope="row">70%</th><td>0.06 s</td></tr>
<tr><th scope="row">80%</th><td>0.23 s</td></tr>
<tr><th scope="row">90%</th><td>0.52 s</td></tr>
<tr><th scope="row">100%</th><td>1 s</td></tr>
<tr><th scope="row">110%</th><td>1.8 s</td></tr>
<tr><th scope="row">120%</th><td>3.1 s</td></tr>
</tbody>
</table>
</div>
<p><strong>How long a climb lasts.</strong> You can hold more power for two minutes than for twenty,
so each stretch is weighed as the steady effort it equals over the whole climb, by the critical power
model {c("skiba2012")}, with FTP taken as critical power: the power it takes divided by 1 plus (70 seconds ÷
the climb's riding time). A 2-minute pitch weighs a little over a third less, a 20-minute climb about 5%
less. Your own grade adds no steepness penalty for up to about 7 minutes, 0.62 mi [1 km], and under a minute
over 1.2 mi [2 km]. A steeper climb never costs less than the same rise at a gentler grade, and that floor adds a
little to each penalty, as in the table below. A climb runs until the road drops more
than 10 ft [3 m] below its top or runs level for about 2,000 ft [600 m], so small bumps in the elevation data and the points you add
do not split it into short pitches. At 3%, a 1,000 ft [300 m] pitch at 6% costs 1.2 minutes of extra
time and 1.7 minutes of penalty.</p>
<p><strong>Pushing.</strong> Where riding a stretch would cost more than pushing the bike up it, it is
pushed, at three quarters of the standard hiking speed {c("tobler1993")}: 1.9 mph [3.1 km/h] at 6%, 1.7 mph
[2.7 km/h] at 10% and 1.4 mph [2.2 km/h] at 15%. Each second pushed costs its time plus 4 seconds of
penalty, so a route you would have to push loses to almost any you can ride.</p>
<p><strong>With a motor.</strong> We add 250 watts to yours (our default). A climb takes less time, its penalty shrinks with it, and
you push only where you and the motor cannot hold 5 mph [8 km/h].</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="What a climb of 0.62 mi [1 km], on its own, costs a rider and bike of 198 lb [90 kg] at 11 mph [18 km/h]">
<table>
<caption>What a climb of 0.62 mi [1 km], on its own, costs a rider and bike of 198 lb [90 kg] at 11 mph [18 km/h]</caption>
<thead><tr><th scope="col">Your grade</th><th scope="col">The climb</th><th scope="col">Extra time over the flat</th><th scope="col">Penalty</th></tr></thead>
<tbody>
<tr><th scope="row">8%, the middle</th><td>8%</td><td>4.2 min</td><td>0.7 min</td></tr>
<tr><th scope="row">8%</th><td>10%</td><td>4.2 min</td><td>1.9 min</td></tr>
<tr><th scope="row">8%</th><td>12%</td><td>4.2 min</td><td>5.3 min</td></tr>
<tr><th scope="row">Cargo's start (3.8%)</th><td>4%</td><td>4.2 min</td><td>1.0 min</td></tr>
<tr><th scope="row">Cargo's start (3.8%)</th><td>6%</td><td>4.2 min</td><td>6.0 min</td></tr>
<tr><th scope="row">Cargo's start (3.8%)</th><td>10%, pushed</td><td>19.2 min</td><td>92.3 min</td></tr>
<tr><th scope="row">Direct's start (10.8%)</th><td>12%</td><td>4.2 min</td><td>1.2 min</td></tr>
</tbody>
</table>
</div>
<h3>Choosing among routes</h3>
<p>Away from the middle of the slider, RouteMaker asks the routing engine {c("valhalla")} for a few
routes, for a start and an end up to 16 mi [25 km] apart. Left of the middle the engine's own hill
penalty, full at 1%, shapes which ones it offers. RouteMaker then takes the engine's climbing charge off
each route, puts your hill cost in its place, and keeps the best; left of the middle, descents steep enough
to ride the brakes count there too, more toward 1%. In the calm search, at any setting, the distance a
route is charged for counts its climbing as the flat riding it is worth.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Where a descent starts to cost, by ride type">
<table>
<caption>Where a descent starts to cost, by ride type</caption>
<thead><tr><th scope="col">Descents steeper than</th><th scope="col">Ride types</th></tr></thead>
<tbody>
<tr><th scope="row">3%</th><td>Cargo</td></tr>
<tr><th scope="row">4%</th><td>Mass Ride, Bikeshare, Bikeshare + transit, Calm, Rebalance Ride</td></tr>
<tr><th scope="row">5%</th><td>Group Ride, Tandem</td></tr>
<tr><th scope="row">6%</th><td>Everyday, Own Bike + transit, Trailmaxxing, Gravel, E-bike</td></tr>
<tr><th scope="row">Never</th><td>Direct, Road Bike, Mountain Bike, Mountain Goat</td></tr>
</tbody>
</table>
</div>
<h3 id="steep">Steep grades</h3>
<p>On Mass Ride and Calm, a stretch of the route steeper than 5%, uphill or downhill, is a steep grade,
and one steeper than 8% a very steep grade {c("rm_hill_code")}. The grade is read in the direction you ride, the way the elevation
chart reads it (across about 400 ft [120 m]); a stretch shorter than 330 ft [100 m], about a city block, is left out,
so a driveway ramp or a noisy elevation sample is not marked. A very steep pitch shorter than that stays part of its
steep stretch, whose label then says at most 8%. The map marks each one (<a href="/about/using.html#layers">Layers</a>),
and the route's announcement says how many there are and names the steepest.</p>
<p><strong>Climbs and descents on those two.</strong> Each steep grade costs route choice about 5 minutes for every
1,000 ft [300 m] of it (1 second a meter), and a very steep one about 20 minutes (4 seconds a meter), on top of the
Hills setting's own price, at any Hills setting and in the calm search. Like the hill penalty, it never shows in a
time.</p>
<p><strong>Other ride types.</strong> Cargo and Tandem get the same marks, uphill and downhill, and E-bike on
descents only, but none of the three adds this price: their climbs and descents are already priced through weight,
assist and braking grade. On those three a very steep descent also counts when two routes are weighed for their
distance: nothing at 8%, rising to about 0.46 seconds of flat riding per foot [1.5 s per meter] at 11% and beyond, so
700 ft [210 m] at 12% counts like about 1.3 mi [2.1 km] more on an E-bike, and two short pitches at 8% count for
almost nothing. A price, never a rule: a route with such a descent is still chosen where the way around is too far.
Which ride types, which way, and the 0.46 seconds are our defaults, not measured.</p>
<h3>Hills and traffic together</h3>
<p>In the calm search, a busy stretch counts more when it climbs: each stretch's busy riding is
multiplied by a hill factor of 1 plus a share of the stretch's extra effort. The share is 0.25 at the
middle of the slider, 0.5 at the far left and none at the far right. Climbs count from 3%, and descents
past the ride type's braking grade count too. At the middle, a 0.62 mi [1 km] climb at 4% on an LTS 3 road has a factor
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
<div class="table-wrap" tabindex="0" role="region" aria-label="Where each ride type starts the Hills slider">
<table>
<caption>Where each ride type starts the Hills slider</caption>
<thead><tr><th scope="col">Starts at</th><th scope="col">Ride types</th></tr></thead>
<tbody>
<tr><th scope="row">1%</th><td>Mass Ride</td></tr>
<tr><th scope="row">4%</th><td>Bikeshare, Bikeshare + transit and Rebalance Ride (classic bike), Cargo, Calm</td></tr>
<tr><th scope="row">5%</th><td>Group Ride, Tandem</td></tr>
<tr><th scope="row">6%</th><td>Everyday, Own Bike + transit (no motor)</td></tr>
<tr><th scope="row">7%</th><td>Bikeshare, Bikeshare + transit and Rebalance Ride (e-bike)</td></tr>
<tr><th scope="row">8%, the middle</th><td>Trailmaxxing, Gravel, Road Bike</td></tr>
<tr><th scope="row">11%</th><td>Direct</td></tr>
<tr><th scope="row">12%</th><td>E-bike, Own Bike + transit (e-bike), Mountain Bike</td></tr>
<tr><th scope="row">The far right, Seeks hills</th><td>Mountain Goat</td></tr>
</tbody>
</table>
</div>

"""

RIDE_TYPES = f"""<h2 id="ride-types">How a ride type changes the costs</h2>
<p>A ride type changes these costs, never the ratings {c("rm_presets")}: where the traffic slider starts, what each level costs,
your pace, and how hills, waits and turns count. Direct prices a mile of LTS 4 at about 2 calm miles, Everyday at 13 to
16. Calm reads every road one level busier.</p>
<details class="more"><summary>More: How a ride type changes the costs</summary>
<div class="more-body">

<div class="table-wrap" tabindex="0" role="region" aria-label="Some ride types side by side, at their own slider start (calm miles per mile)">
<table>
<caption>Some ride types side by side, at their own slider start (calm miles per mile)</caption>
<thead><tr><th scope="col">Ride type</th><th scope="col">Slider starts</th><th scope="col">LTS 3</th><th scope="col">LTS 4</th><th scope="col">Waits count</th><th scope="col">Turn</th><th scope="col">Sharp-turn weight</th></tr></thead>
<tbody>
<tr><th scope="row">Everyday</th><td>70</td><td>2.9 to 5.8</td><td>13 to 16</td><td>1×</td><td>15 s</td><td>1</td></tr>
<tr><th scope="row">Direct</th><td>10</td><td>1.2 to 1.4</td><td>2.1 to 2.3</td><td>1×</td><td>15 s</td><td>1</td></tr>
<tr><th scope="row">Group Ride</th><td>40</td><td>1.9 to 2.8</td><td>5.4 to 6.3</td><td>2×</td><td>30 s</td><td>1</td></tr>
<tr><th scope="row">Road Bike</th><td>-</td><td>1.9 to 2.8</td><td>5.4 to 6.3</td><td>3×</td><td>30 s</td><td>3</td></tr>
<tr><th scope="row">Tandem</th><td>-</td><td>3.2 to 6.8</td><td>15.6 to 19.4</td><td>2×</td><td>30 s</td><td>2</td></tr>
<tr><th scope="row">Cargo (cargo)</th><td>-</td><td>2.9 to 5.8</td><td>13 to 16</td><td>2×</td><td>15 s</td><td>2</td></tr>
<tr><th scope="row">Mass Ride</th><td>-</td><td>1</td><td>1</td><td>1×</td><td>30 s</td><td>1</td></tr>
<tr><th scope="row">Trailmaxxing</th><td>100</td><td>6</td><td>11</td><td>2×</td><td>15 s</td><td>1</td></tr>
</tbody>
</table>
</div>
<p>"-" where the page on <a href="/about/ride-types.html">Ride types</a> gives the start. The per-mile costs are at
each ride type's starting slider; Trailmaxxing's are with no target distance. All are our defaults, unmeasured, set
in RouteMaker's ride type settings {c("rm_presets")}. <a href="/about/ride-types.html">Ride types</a> has every ride type, and some
work quite differently: <a href="/about/mass-ride.html">Mass Ride</a> and
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</p>

</div></details>


"""

EXAMPLE = f"""<h2 id="example">A worked example</h2>
<p>A short busy block can outweigh a shorter route. From Dupont Circle to Nationals Park, a route of
4.4 mi [7.0 km] starts with one LTS 4 block, so both Everyday and Trailmaxxing take a calmer route of
4.7 mi [7.5 km] instead (planned on 19 October 2026).</p>
{fig.EXAMPLE}
<div class="table-wrap" tabindex="0" role="region" aria-label="Dupont Circle to Nationals Park: the two routes">
<table>
<caption>Dupont Circle to Nationals Park: the two routes</caption>
<thead><tr><th scope="col"></th><th scope="col">Longer route (solid blue)</th><th scope="col">Shorter route (dashed orange)</th></tr></thead>
<tbody>
<tr><th scope="row">Distance</th><td>4.7 mi [7.5 km]</td><td>4.4 mi [7.0 km]</td></tr>
<tr><th scope="row">Way</th><td>18th St north, Q St, 15th St cycle track, 9th St</td><td>18th St south, 17th St, L St, 11th St</td></tr>
<tr><th scope="row">LTS 4</th><td>none</td><td>one block of 18th St NW, about 400 ft [120 m]</td></tr>
<tr><th scope="row">LTS 3</th><td>5.5% of the way</td><td>7.1% of the way</td></tr>
<tr><th scope="row">Chosen by</th><td>Everyday and Trailmaxxing</td><td>Neither</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>The block.</strong> The shorter route starts down 18th Street NW from Massachusetts Avenue
to N Street: about 400 ft [120 m] of three-lane road with no bike lane, which DDOT rates
LTS 4 {c("ddot_lts")}. On that day RouteMaker kept the agency's rating. The map has since read DDOT's 4 there again as LTS 3,
by DC's latest count of about 10,000 cars a day on two through lanes, and the
<a href="/about/stress.html#review">2026 review of every road</a> kept that 3, so the same request may now
go the shorter way: the example shows how the costs work, not today's route.</li>
<li><strong>What it costs.</strong> In the routing engine's own cost, that one block counts for about
1,000 seconds of riding, about 3 calm miles [5 km] at Everyday's 11.2 mph [18 km/h], under Everyday's costs
and Trailmaxxing's alike. That is far more than the shorter
route saves, so the longer route wins. Nothing else on the shorter route, such as its gates, bollards or
short path links, costs much.</li>
<li><strong>Not calmer elsewhere either.</strong> Past that block, the shorter route has more LTS 3
than the longer one: 7.1% of the way against 5.5%.</li>
<li><strong>The lesson.</strong> The cheapest route is not always the shortest: one short stretch on a
busy road can be worth a detour of a third of a mile [half a kilometer] or more.</li>
</ul>

"""

CLOSURES = f"""<h2 id="closures">Closures</h2>
<p>RouteMaker routes around closures in force from state work-zone feeds, county and police alerts, park and trail
pages, and closures checked by a reviewer. DC's street-work permits only say a street <em>may</em> be occupied, so
they never move a route. Coverage differs by area.</p>
<figure id="fig-closures" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 445" role="img" aria-labelledby="fig-closures-t fig-closures-d" focusable="false" style="min-width:576px">
<title id="fig-closures-t">Which closures change a route</title>
<desc id="fig-closures-d">Two groups. Routes go around closures from state work-zone feeds, Maryland&#x27;s county and town closures, police and city alerts, closures confirmed by a RouteMaker reviewer, and the Go round button (road closed ahead) during a ride. These never steer a route: DDOT TOPS permits and planned work by DDOT, DC Water and WSSC Water, shown only on Plan&#x27;s Potential closures layer, which is off by default; National Park Service alerts, which are notes; and the parks&#x27; deer-management closures, a Check before you go notice when the ride time falls in its window.</desc>
<defs><marker id="ah-closures" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="10" width="250" height="50" rx="6"/>
<text class="tb" x="135.0" y="31.5" text-anchor="middle">Work zones, Maryland closures</text>
<text class="ts" x="135.0" y="47.5" text-anchor="middle">state feeds, counties and towns</text>
<rect class="bx" x="10" y="70" width="250" height="50" rx="6"/>
<text class="tb" x="135.0" y="91.5" text-anchor="middle">Police and city alerts</text>
<text class="ts" x="135.0" y="107.5" text-anchor="middle">MPD, AlertDC, DDOT projects</text>
<rect class="bx" x="10" y="130" width="250" height="50" rx="6"/>
<text class="tb" x="135.0" y="151.5" text-anchor="middle">Reviewed closures</text>
<text class="ts" x="135.0" y="167.5" text-anchor="middle">confirmed by a RouteMaker reviewer</text>
<rect class="bx" x="10" y="190" width="250" height="50" rx="6"/>
<text class="tb" x="135.0" y="211.5" text-anchor="middle">Go round (in a ride)</text>
<text class="ts" x="135.0" y="227.5" text-anchor="middle">for that ride only</text>
<rect class="bx" x="10" y="262" width="250" height="50" rx="6"/>
<text class="tb" x="135.0" y="283.5" text-anchor="middle">Permits and planned work</text>
<text class="ts" x="135.0" y="299.5" text-anchor="middle">may close a road some day</text>
<rect class="bx" x="10" y="322" width="250" height="50" rx="6"/>
<text class="tb" x="135.0" y="343.5" text-anchor="middle">National Park Service alerts</text>
<text class="ts" x="135.0" y="359.5" text-anchor="middle">park-wide notices</text>
<rect class="bx" x="10" y="382" width="250" height="50" rx="6"/>
<text class="tb" x="135.0" y="403.5" text-anchor="middle">Deer-management closures</text>
<text class="ts" x="135.0" y="419.5" text-anchor="middle">Rock Creek Park, Montgomery Parks</text>
<rect class="bxa" x="360" y="95" width="210" height="60" rx="6"/>
<text class="tb" x="465.0" y="121.5" text-anchor="middle">Routes go around</text>
<text class="ts" x="465.0" y="137.5" text-anchor="middle">in Go, Plan and rides</text>
<rect class="bx" x="360" y="310" width="210" height="60" rx="6"/>
<text class="tb" x="465.0" y="336.5" text-anchor="middle">Never steer a route</text>
<text class="ts" x="465.0" y="352.5" text-anchor="middle">shown, never routed round</text>
<path class="ar" d="M262,35 L358,125" marker-end="url(#ah-closures)"/>
<path class="ar" d="M262,95 L358,125" marker-end="url(#ah-closures)"/>
<path class="ar" d="M262,155 L358,125" marker-end="url(#ah-closures)"/>
<path class="ar" d="M262,215 L358,125" marker-end="url(#ah-closures)"/>
<path class="ar" d="M262,287 L358,340" marker-end="url(#ah-closures)"/>
<path class="ar" d="M262,347 L358,340" marker-end="url(#ah-closures)"/>
<path class="ar" d="M262,407 L358,340" marker-end="url(#ah-closures)"/>
<text class="ts" x="590" y="330" text-anchor="start">Permits, planned work:</text>
<text class="ts" x="590" y="346" text-anchor="start">Plan&#x27;s Potential closures</text>
<text class="ts" x="590" y="362" text-anchor="start">layer, off by default</text>
<text class="ts" x="590" y="382" text-anchor="start">NPS: a note on the route</text>
<text class="ts" x="590" y="402" text-anchor="start">Deer: Check before you go,</text>
<text class="ts" x="590" y="418" text-anchor="start">at a ride time in the window</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 810" role="img" aria-labelledby="fig-closures-n-t fig-closures-n-d" focusable="false">
<title id="fig-closures-n-t">Which closures change a route</title>
<desc id="fig-closures-n-d">Two groups. Routes go around closures from state work-zone feeds, Maryland&#x27;s county and town closures, police and city alerts, closures confirmed by a RouteMaker reviewer, and the Go round button (road closed ahead) during a ride. These never steer a route: DDOT TOPS permits and planned work by DDOT, DC Water and WSSC Water, shown only on Plan&#x27;s Potential closures layer, which is off by default; National Park Service alerts, which are notes; and the parks&#x27; deer-management closures, a Check before you go notice when the ride time falls in its window.</desc>
<defs><marker id="ah-closures-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="8" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="33" text-anchor="middle">Work zones, Maryland closures</text>
<text class="ts" x="160.0" y="53" text-anchor="middle">state feeds, counties and towns</text>
<rect class="bx" x="10" y="76" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="101" text-anchor="middle">Police and city alerts</text>
<text class="ts" x="160.0" y="121" text-anchor="middle">MPD, AlertDC, DDOT projects</text>
<rect class="bx" x="10" y="144" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="169" text-anchor="middle">Reviewed closures</text>
<text class="ts" x="160.0" y="189" text-anchor="middle">confirmed by a RouteMaker reviewer</text>
<rect class="bx" x="10" y="212" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="237" text-anchor="middle">Go round (in a ride)</text>
<text class="ts" x="160.0" y="257" text-anchor="middle">for that ride only</text>
<path class="ar" d="M160,274 L160,300" marker-end="url(#ah-closures-n)"/>
<rect class="bxa" x="10" y="304" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="329" text-anchor="middle">Routes go around</text>
<text class="ts" x="160.0" y="349" text-anchor="middle">in Go, Plan and rides</text>
<rect class="bx" x="10" y="396" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="421" text-anchor="middle">Permits and planned work</text>
<text class="ts" x="160.0" y="441" text-anchor="middle">may close a road some day</text>
<rect class="bx" x="10" y="464" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="489" text-anchor="middle">National Park Service alerts</text>
<text class="ts" x="160.0" y="509" text-anchor="middle">park-wide notices</text>
<rect class="bx" x="10" y="532" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="557" text-anchor="middle">Deer-management closures</text>
<text class="ts" x="160.0" y="577" text-anchor="middle">Rock Creek Park, Montgomery Parks</text>
<path class="ar" d="M160,594 L160,620" marker-end="url(#ah-closures-n)"/>
<rect class="bx" x="10" y="624" width="300" height="60" rx="6"/>
<text class="tb" x="160.0" y="649" text-anchor="middle">Never steer a route</text>
<text class="ts" x="160.0" y="669" text-anchor="middle">shown, never routed round</text>
<text class="ts" x="10" y="710" text-anchor="start">Permits, planned work: Plan&#x27;s</text>
<text class="ts" x="10" y="730" text-anchor="start">Potential closures layer, off by default</text>
<text class="ts" x="10" y="750" text-anchor="start">NPS: a note on the route</text>
<text class="ts" x="10" y="770" text-anchor="start">Deer: Check before you go,</text>
<text class="ts" x="10" y="790" text-anchor="start">at a ride time in the window</text>
</svg>
</div>
<figcaption>DDOT permits {c("tops")} and planned work {c("protrack")} are listed apart because they are not closures in force. The other feeds describe closures in force or posted with their dates {c("md_wzdx", "mpd", "ddot_projects", "mdclosures")}.</figcaption>
</figure><h3>Where closures come from</h3>
<p>Maryland, Virginia and Delaware publish work-zone feeds in the national Work Zone Data Exchange format {c("md_wzdx")}: dated,
mapped closures in force, with whether bikes can pass. The District publishes no such feed. It has police traffic
advisories and AlertDC emergency closures {c("mpd")}, which name streets in words and are matched to the map; DDOT's
traffic advisories for its big projects {c("ddot_projects")}, which a RouteMaker reviewer reads and maps by hand; DDOT's TOPS
permits {c("tops")}, which say a street may be occupied some time in the coming month, not that it is closed now; and
National Park Service alerts. So a District closure is usually known from an advisory or a reviewer, and planned
roadwork there can be missing until someone reports it.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Closure sources by area">
<table>
<caption>Closure sources by area</caption>
<thead><tr><th scope="col">Area</th><th scope="col">Feeds</th><th scope="col">Pages read by the closure agent</th></tr></thead>
<tbody>
<tr><th scope="row">DC, Maryland and Virginia</th><td>Maryland's and Virginia's work-zone feeds {c("md_wzdx")} (Virginia's where an access key is set up); Maryland's Road Closure Reporter {c("mdclosures")}; Montgomery County's copy, every 15 minutes; AlertDC, every minute; DDOT planned work {c("protrack")}, every 6 hours</td><td>about 50 agency and park pages, and the alerts of about 60 National Park Service units, every hour {c("rm_closure_agent")}</td></tr>
<tr><th scope="row">Delaware</th><td>Delaware's work-zone feed</td><td>the agency and park pages for the area, every hour</td></tr>
<tr><th scope="row">Pennsylvania, New Jersey, New York, New England and West Virginia</th><td>none</td><td>the agency and park pages for the area, every hour</td></tr>
<tr><th scope="row">Southwest Florida</th><td>none</td><td>FDOT District One's RoadWatch for Sarasota, Manatee, Charlotte, Lee and Collier counties {c("fdot_roadwatch")}, the South Florida Water Management District, Charlotte County and Sanibel, and the alerts of 2 National Park Service units, every hour {c("rm_closure_agent")}</td></tr>
<tr><th scope="row">Everywhere</th><td>closures a RouteMaker reviewer entered or confirmed</td><td>-</td></tr>
</tbody>
</table>
</div>
<p>Where an area has only the agent's pages, as Southwest Florida does, a route says: "Closures here come only from
agency and park websites, checked hourly." An area with no source at
all says closures are not checked there.</p>
<h3>Each source</h3>
<ul>
<li><strong>State work zones</strong> from Maryland's, Virginia's and Delaware's feeds {c("md_wzdx")}: a road closed to
bikes is left out; a closure that does not mention bikes costs about 10 minutes and gets a warning;
lane and shoulder work cost a little. A zone the feed gives only by its two ends is drawn along the road between
them, kept only when that way is close to the straight line and at least half on the road the feed
names. One that cannot be placed is drawn straight if under 0.25 mi [400 m]; a longer one shows
on the map as a marker at its first end, with no line. Zones on roads bikes may not use are dropped:
those the feed names only as Interstates, and those that lie mostly along roads the map bars to
bikes.</li>
<li><strong>Maryland's county and town closures</strong>, posted to the state's Road Closure Reporter {c("mdclosures")},
are routed around from each one's posted start to its posted end, at the ride's time, including closures posted
ahead. A road closed, or open to emergency vehicles only, is closed. One marked local traffic only, with every lane
closed, costs about 10 minutes and gets a warning, as a state work zone that does not mention bikes does. A lane
closed costs a little. A closure posted for one direction only counts one step lighter: a road closed one way counts
as every lane closed, and every lane closed one way as a lane closed. Howard County and Baltimore City do not post there.
Montgomery County keeps its own copy, with the same fields, which is read every 15 minutes and routed around the
same way.</li>
<li><strong>Police and city alerts</strong> (MPD traffic advisories and AlertDC) {c("mpd")} are
matched to the streets they name and routed around. AlertDC is checked every minute. A road closure for police
activity is read for its closed streets only: nothing else of the alert is kept or shown, and the closure says, for
example, "Police activity: streets closed near 15th St &amp; P St NW". Routes keep about 1,000 ft [300 m] from all of
its corners (our default, not measured); a route that starts or ends inside that ring is warned instead, and still
goes round the closed junctions. One with no end of its own drops off after 3 hours (our default) or when an update
reopens the roads. A crash or fire that closes one junction closes the junction itself. A closure for a protest, march, rally or
vigil, with no word of violence, is an ordinary closure: its streets are avoided with no ring round it (the owner's
choice). Like a police item, one with no end of its own still drops off after 3 hours.</li>
<li><strong>DDOT project advisories</strong> {c("ddot_projects")}: DDOT posts traffic advisories for its big
projects, such as the Connecticut Avenue Streetscape and Deckover. A RouteMaker reviewer reads each one,
and what it closes to bikes is routed around from the start of its first day to the end of its last, then
drops out by itself.</li>
<li><strong>Purple Line construction updates</strong> {c("purpleline")}: Maryland's work-zone feed covers state roads
only, and the Purple Line's builders post its street closures only as updates and notices in words. A RouteMaker
reviewer reads them, and what a closure shuts to bikes is routed around and drawn red on the map, from the start
of its first day to the end of its last, then drops out by itself. The first is Bonifant Street in Silver
Spring, Ramsey Avenue to Georgia Avenue.</li>
<li><strong>Posted trail hours</strong> {c("zoo_loop")}: a trail its agency shuts at set hours is a closure outside
them, on foot too. Routes go round it if it is shut when you would get there: your start time plus 1.3 times the
straight line to it, at 10 mph [16 km/h] (both our defaults, unmeasured). It is red on the map only while shut, with
the violet clock sign in its last hour. The first is the Zoo Loop Trail in Rock Creek Park, open 7 am to 5 pm from
September 15 to March 14 and 7 am to 7 pm the rest of the year. The Zoo's page does not say it opens on December 25,
so it is closed then.</li>
<li><strong>Fairfax County Park Authority park alerts</strong> {c("fcpa_alerts")}: the Park
Authority posts its trail and bridge closures, such as those on the Cross County Trail, only as words on its park
alerts page. The scheduled agent described next reads them every hour too.</li>
<li><strong>The closure agent</strong> {c("rm_closure_agent")}: many agencies post closures only as
words on a web page: NOVA Parks (the W&amp;OD Trail), the C&amp;O Canal National Historical Park (by towpath
milepost), Anne Arundel County Recreation and Parks (the B&amp;A Trail), Montgomery Parks (Rock Creek, Sligo Creek,
Northwest Branch, Paint Branch, Cabin John and Little Falls), more county road pages, the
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
closed; a road closed to motor vehicles is, unless the page lets bikes through;</li>
<li>also reads the notices RouteMaker's owner forwards to our Discord, and the pages they link to. With no last day, a
downed tree, ice or high water lasts through the next day; anything else, up to two weeks.</li>
</ul></li>
<li><strong>Reviewed closures</strong>, entered or confirmed by a RouteMaker reviewer, are routed
around and credited to the site their source link names, or to the reviewer without one. Routes saved to your account get an alert in My routes when one affects them.</li>
<li><strong>Go round</strong> in a ride marks the road ahead closed for that ride only. Where a
route detours round a closure, the standard way is shown too, and you are followed on whichever you
take (a fixed route stays on its own). On ride types that skip dirt trails, Go round on a dirt trail is taken as a sign
the trails are in bad shape: the rest of that ride's re-routes stay off dirt trails, even to a stop on one,
and a new plan opts back in. A road that only crosses a dirt trail does not count.</li>
<li><strong>On foot</strong> (Run, Walk and Walk + transit), a route goes round the roads you marked closed and only
those closures whose source says the way is closed to people on foot too (a reviewer's closure counts as closed
on foot unless the reviewer says otherwise, our default), such as a work zone whose sidewalk is
closed. A closure to traffic whose source says nothing of people on foot is a warning on the route instead ("closed
to traffic; the source does not say whether people on foot can pass"), and one that keeps a walkway open is left
out. Where there is no way round, the route goes through, with each closure warned of. DDOT permits and deer notices
are never routed round, as for a ride.</li>
<li><strong>On the map</strong>, from zoom 12, the closures in force now show even with no route (a
route's own closures show at any zoom): red where a way is closed, orange where a bike lane is blocked or a work zone can be ridden past. Signs
within 32 px of each other on the screen (44 px with High contrast; our defaults) join into one with a count. Each
leaves the map once past its end. One that starts later today or tomorrow has a violet clock sign, with the day and
any hour the source gives, and a dashed line; routes go round it only if your ride is then. A way closed only for winter has a snowflake sign and
shows from zoom 14 (our default, unmeasured), or at any zoom if it changes your route. Routes still go round it.</li>
<li><strong>DDOT TOPS permits</strong> {c("tops")} are permission to occupy a street some time in the
coming month. They never move a route, in Go, Plan or anywhere else, and they raise no warnings. Plan
has a Potential closures layer, off by default, for anyone who wants to look. A permit that allows closing the road
for 30 days or more (our default, not measured) is also a survey spot asking <strong>Is this road closed?</strong>
It has four answers: "Fully open", "Debris, no delays", "Open, with delays" or "Fully closed". Only
"Fully closed" counts as closed: from an admin it makes a reviewer closure until the permit ends, with the permit as its
source; from anyone else it is a closure report for an admin to confirm.</li>
<li><strong>Planned work</strong> {c("protrack")} is treated the same way: DDOT capital projects under
construction and not past their estimated completion, DC Water work zones, and WSSC Water mains under
construction in Montgomery and Prince George's. It is read every 6 hours. From DDOT's projects, work that leaves the road open,
such as sidewalk, alley or streetlight work, is left out. On the Potential closures layer, a permit or planned work
alike is a dashed line, marked by a barrier on a dashed ring with a question mark, so it never looks like a closure
in force.</li>
<li><strong>National Park Service alerts</strong> {c("mpd")} are park-wide notices, shown as a note
on a route through the park. Where the hourly closure agent can place a closure an alert names, that stretch is closed
like any other.</li>
<li><strong>Deer-management closures</strong> are shown as a <strong>Check before you go</strong> notice,
never routed round. In Rock Creek Park, Bingham Drive, Sherrill Drive and three car-free stretches of
Beach Drive were closed to bikes from 6:45 pm to 4 am, November 10, 2025 to March 31, 2026 {c("deer_nps")}.
The Park Service has posted no 2026-27 dates, and a deer notice says a road may close, not that it will, so no
Rock Creek notice is given this winter; a season the Park Service posts later will be added.
Montgomery Parks closes its sharpshooting parks from sunset to sunrise, Monday to Friday nights, January
15 to March 31, and its firearms-hunt parks all day on each hunt date {c("deer_mcp")}. A notice shows only
when the route runs along at least 330 ft [100 m] of the closed roads or trails and the ride time
falls inside the window or up to an hour before it opens: as a marker on the route's map, in the PDF cue
sheet's warnings, in the Check before you go dialog at Start and in an AI assistant's answer.</li>
</ul>

"""

SENSITIVE_AREAS = f"""<h2 id="sensitive-areas">Routing near sensitive areas</h2>
<p>Some places can be reached by bike but should not be ridden across. RouteMaker sorts them four ways:
<strong>closed</strong> (bikes barred, or access unclear), <strong>walk in</strong> (walk your bike),
<strong>into, not through</strong> (riding across would be disrespectful), and <strong>ridden through</strong> (riding
allowed, or common with no rule against it).</p>
{fig.SENSITIVE}
<h3>Closed</h3>
<h4>Bases, secured sites, industry and gated land</h4>
<p>Where bike access is unclear, RouteMaker takes the way as closed: these closures are RouteMaker's rule (owner's
choice), not a posted ban, except where a land manager's rule is named. Every road and path on a military
base or a secured federal compound, such as Joint Base Anacostia-Bolling, the Pentagon or the Secret Service's
training center, is closed and
left off the map. Numbered public roads through a base stay open, such as US 1 through Fort Belvoir and
MD 198 at Fort Meade, as do ways signed for bikes and the Pentagon's public streets and walkways.
{next_map("0.50.0", "From the next map update, prison grounds close too", "Prison grounds close too")}, except named public streets.
Quarries, landfills and the service roads of industrial sites close the same way, and so
do an airport's airfield roads; public streets and the trails past them stay open. The
streets of a gated community behind a closed gate, and its private paths, close on every ride type
too, and a start, stop or end inside one goes to its gate. A gated area with a shop or bike rack inside is no
longer shaded, and a stop there is not moved to its gate. On a
golf
course the cart paths, walkways and drives close; public streets and their sidewalks,
numbered roads, bike routes and named trails through the course stay open. A short
crossing that is open to bikes by its own tags and joins two open paths inside a secured compound stays open, up to
about 160 ft [50 m] long (our default), so a side path along a campus edge, such as the Rockville Pike side path at NIH by the Medical
Center Metro, is not cut into pieces (owner's choice). A sidewalk leading into the campus stays closed.</p>
<h4>National parks</h4>
<p id="nps-bikes">National parks follow the National Park Service's bike rule. It is federal law, not a choice of ours:
36 CFR 4.30 {c("cfr_4_30")} allows bikes in a national park only on its roads and parking areas open to cars, and on routes
the park designates for bikes. Inside a National Park Service park, such as Shenandoah, the C&amp;O Canal, Rock Creek Park, the George
Washington Memorial Parkway, Catoctin Mountain Park, Prince William Forest Park, Everglades or Big Cypress, an
unpaved trail, a fire road or another unpaved way, or a trail with no surface on the map, is closed and left off the map, unless the map opens a
trail to bikes or designates a road for them, it is part of a bike route, or the park designates it for bikes. Paved roads, paths and sidewalks are
left as they were. A way leading into the park counts once 330 ft [100 m] of it is inside; a
public road mostly outside does not. An unpaved road stays open where it is open to the public's cars: in the Washington area the
National Park Service's own road records say so, and they count over the map's tags; elsewhere, or where a record
says nothing, the road's own map tags must show it open to cars. Otherwise it closes. Shenandoah's own rule allows
bikes on its paved areas only, so every unpaved road and parking area there closes, but for about the first mile of
the Rapidan Fire Road from Skyline Drive at Big Meadows. Everglades lists the Shark Valley tram road, the Old
Ingraham Highway, the Long Pine Key Nature Trail and the Snake Bight and Rowdy Bend trails. Big Cypress National
Preserve lists the Fire Prairie Trail, Bear Island Grade, Nobles Grade, its roads and its off-road vehicle trails
(its unnamed tracks among them). In both Everglades and Big Cypress, the South Florida Water Management District's
levees are open to bikes; the Florida Trail in Big Cypress stays closed, but where it follows one of those levees.
On the Appalachian Trail's corridor only the trail itself is the park's: the state park, national forest and other
land around it is left as it was. The C&amp;O Canal towpath, the Mount Vernon Trail, the
Rock Creek Trail and the Capital Crescent Trail stay open. A short walkway that joins a street to one of these
trails is walked. The road panel names the rule on each closed way.</p>
<p>The National Park Service has proposed a rule that would make it easier for parks to designate roads, paths and
some natural-surface trails for bikes (Federal Register 2026-17902, September 2026; not final as of December 13,
2026). It does not change the rule above; each route a park designates is added from the park's own page.</p>
<h4>Federal wilderness</h4>
<p id="wilderness-bikes">{next_map("0.50.0", "From the next map update, trails", "Trails")} and tracks mostly inside a federal
wilderness, such as Ramseys Draft in Virginia, are closed to bikes, whatever the map's tags say, because the Wilderness
Act bars bikes there {c("usc_16_1133")}; routes a national park itself opens stay open.</p>
<h4>On the map, and points inside</h4>
<p>The map shades these sites gray, with a hatch and a dashed edge, and, zoomed in, names each piece of
one: a piece of about 0.1 sq mi [0.25 km²] or more from about a neighborhood's view, with "No public access" under it
one step closer, and a smaller piece, such as the Marine Barracks' blocks, only close in (our defaults). Zoomed out
to the whole city, the hatch alone shows them. A start, stop or end inside one, more than about 330 ft
[100 m] from a way in it that stays open (our default), goes to the site's nearest gate, where a closed road meets
one open to bikes, and the route says "Restricted site. Route ends at the gate." ("starts at" or "goes to" for a start
or a stop). Hand-drawn closed areas have no gates, so a point inside one is routed as before.
The part of the Patuxent Research Refuge's North Tract that the refuge closed
on 7 June 2026 is closed and shaded too, and the southern stretch of Whip-poor-will Way, which the refuge's map marks
for biking, opens.</p>
<h4>Roads open at set times, and private ends</h4>
<p>Some roads are open to bikes only at certain times, such as a highway open to bikes on weekend days.
A route uses such a road only inside its window, at the ride time you chose
(When: Now, a weekday or the weekend). A window tied to dawn or dusk is read as a fixed time that falls inside
it on every day of the year. A grant whose time the router cannot read, such as "when wet", stays closed, as
does one that applies only on public holidays.</p>
<p>A stop or the end can be on a road not open to the public: private, military, restricted, permit-only or of
unknown access. Where a leg ends on such a road, the route says so with the moved points: "This end point
is not typically open to the public, make sure you're authorized to go here."</p>
<h3>Walk in</h3>
<p>The National Mall's rules have riders walk their bikes through the memorials and along the Tidal
Basin walks, bar bikes from the steps, colonnades and chambers of the DC War Memorial, the Lincoln and
Jefferson Memorials and the Washington Monument, and ask that bikes be parked in each memorial's
racks {c("namacomp")}. So a route takes you to a memorial by its paths and you walk in.
The Washington Monument's plaza, the Vietnam Veterans Memorial wall, the Three Soldiers, the
Vietnam Women's Memorial, the 56 Signers' island, a band along the Tidal Basin's shore and any walk that
runs into one of them stay closed, while the paths that only lead to them open.</p>
<p>Where the start or destination you put can't be ridden to the door, as at the Martin Luther King Jr.
and Franklin Delano Roosevelt memorials, the ride starts or ends as near as it can, and when that is
200 ft to half a mile [60 to 800 m] away the walk is drawn on the map beside the route. A walk is drawn
only where it is worth walking: no longer than three times the straight gap plus 330 ft [100 m], and ending at least
half that gap nearer the point. Where a route passes within 1,000 ft [300 m] of its end and then rides on round, at
least three times as far, to reach it, it stops at the pass where walking in from there is quicker (not on a loop or
a Mass Ride). The start is weighed the same way: where a route rides away from its start and comes back within
1,000 ft [300 m] of it, as from a one-way station road whose exit turns the wrong way, it begins at that pass where
walking there is quicker than riding round. The ride is timed as the router timed that stretch, turn by turn,
and the walk must take fewer seconds than that: the charge a turn has where routes are ranked is not time, so it is
not counted here. These figures are our defaults, not measured.</p>
<h3>Into, not through</h3>
<p>Roads and paths inside a cemetery, such as Arlington National, Congressional or Rock Creek Cemetery,
are left off the map and used only by a route that starts or ends inside it. Many could be ridden, but
RouteMaker's owner decided against encouraging a cut-through, as disrespectful; this is the owner's
decision, not a cemetery's posted rule. A trail signed for bikes keeps its place, and a trail that runs
along a cemetery outside its grounds is not affected.</p>
<p>The service roads of schools, hospitals, fire and police stations, places of worship
and filling stations are the same: a route uses them only to start, stop or pass a via point there, never as a
cut-through (the owner's decision). People do go to these places, so they stay open for that. Universities are not
included.</p>
<p>Nothing routes through the National Zoo. The streets along its edge, the Rock Creek Trail's edge
pieces and the Zoo Loop Trail stay open, and a route to the Zoo ends at its bike racks by a short spur
from the Harvard Street NW entrance that no route passes over. This too is the owner's decision.</p>
<h3>Ridden through</h3>
<p>Paths in DC's circle parks, such as Dupont and Logan, are open: no rule clearly bars bikes, and
riding there is common. The walks, paths and plazas on the US Capitol grounds are open as the Capitol
Police Board's rules allow {c("capitolregs")}, and so are the walks on the Washington Monument grounds and
in Constitution Gardens: the National Mall's rules allow bikes on sidewalks
beside roads and on multi-use trails, and name no ban on the grounds' other walks {c("namacomp")}, so
opening them is the owner's choice. These walks, and the circle parks', are shared with people on foot, so a ride
is timed on them at no more than 8 mph [13 km/h] (our default, not measured), and a route across them is ranked by
that time. <a href="/about/stress.html#special">Stress ratings</a> has the full list of DC
park paths.</p>

"""

RIDING = f"""<h2 id="riding">While you ride</h2><p>During a ride, RouteMaker says each turn ahead of time, notices when you leave the route, and plans on from where
you are, the way you're heading.</p>{fig.UTURN}
<ul>
<li><strong>Cues.</strong> The first cue comes about 27 seconds before a turn, the second about 10
seconds before, and "now" at the turn. You choose screen reader, App voice, both or neither.
<ul>
<li><strong>Turning off a busy road.</strong> When riding, a left or bear left off a road rated LTS 3 or higher is first said about 40 seconds out, never closer than 800 ft
[250 m], to leave time to look back and move over.</li>
<li><strong>Stops and the end.</strong> Cues say the turn and the street, and a few things more. A stop gives its side of the street where the
router knows it: "You have reached stop 2, Union Market. Destination on your left." A stop or the end whose
nearest way is an unnamed alley behind its building is reached from the street the building fronts, within about
150 ft [45 m]; a point on the alley itself stays. In the same way a stop, a via point, the end or the start whose nearest way is a
sidewalk ridden only as a last resort is reached from a bike way within about 150 ft [45 m], such as a trail, a
cycle track or a pedestrian street open to bikes, or else from the street beside it, and you walk the last few steps; a
sidewalk priced as a link (beside no road, or the only link between two trails) keeps the point. A via point on a road
stays on that road. A point moved this way shows an <strong>Exact spot</strong> box on its row in Plan; tick it to keep the
point where you put it. A destination on the left across a busy
(LTS 3 or more) two-way road with no bike facility is said early: "In 500 feet, the destination is across Georgia
Avenue, on your left."</li>
<li><strong>Bike lanes and paths.</strong> A painted or protected bike lane that ends on a street rated LTS 3 or calmer, with no lane
back within about 500 ft [150 m], is said at <strong>Full</strong>: "Bike lane ends on Connecticut Avenue Northwest." A turn onto an unnamed
path that leads to a named one names it: "Right onto the path to Rock Creek Trail".</li>
<li><strong>Long stretches and U-turns.</strong> At <strong>Full</strong>, just
past a turn, a change of name, a busy junction or a stop you turn back at, where the way runs on for a mile [1.6 km] or
more, the ride says how far: "Continue on Washington
and Old Dominion Trail for 2 miles." A route that turns back on the same way, at a dead end or past a via point on
a spur, says so: "Make a U-turn on" the street in the directions, and "Make a U-turn" in the ride.</li>
<li><strong>Steep downhills.</strong> On a bike, Ride says once, "In 500 feet, steep downhill.", where the route drops 10% or
more on average over about 400 ft [120 m] (the owner's choice). Not at Quiet, nor on a named trail of 1.9 mi [3 km] or
more (our default, unmeasured). On routes over about 40 mi [60 km] it misses some.</li>
<li><strong>Crossings.</strong> Where you turn just past a busy road crossed straight over on a path, whatever the way turned onto, the
cue says the crossing first: "Cross Saint Paul Street, then right onto Saint Paul Street bike lane"; the
directions also name the crossing's control, such as "at a signal". A busy road a path crosses straight over with
no turn is said once at <strong>Full</strong>, about 10 seconds ahead: "In 150 feet, cross Layhill Road.", with a cross
arrow on the card within about 330 ft [100 m]; where another cue within 100 ft [30 m] names that road, that cue says it
instead.</li>
<li><strong>Turns close together.</strong> Along a trail, a turn of more than 45 degrees within about 115 ft [35 m] of a busy road it crosses is said
even where there is no other way to take, and a turn spread over two path junctions under 50 ft [15 m] apart, adding
up to more than 60 degrees, is said as one. A sideways step along one trail, right then left within about 50 to 130 ft
[15 to 40 m], is said as its two turns even where no other way meets it (the Metropolitan Branch Trail at Aspen
Street). It needs a straight step between the two corners and the trail running on beside where it was, so a tight
S-bend is not said. Turns in quick succession, each within 330 ft [100 m] of the one before, are said together early,
up to three of them: "Right onto 6th Street, then immediately bear left onto Rhode Island Avenue" (just
"then" from 130 ft [40 m] apart). Each turn
still gets its own "now", said once you are past the turn before.</li>
<li><strong>Trail names.</strong> A stretch of a long trail (longer than 0.25 mi [400 m]; not a
national route such as the East Coast Greenway) that the map leaves unnamed is called by the trail's name, as the map labels it, before the name of the street it runs beside: the Metropolitan Branch
Trail beside Blair Road is "Metropolitan Branch Trail", not "Blair Road Northwest bike lane".</li>
<li><strong>Short hops.</strong> A hop of under 50 ft [15 m] between two turns, such as onto a
cycle track that begins just up a cross street, or across a corner's crosswalks, is said as the one move you make
there: straight on, or the one turn, not "Right, then left". A crosswalk onto a path is still said as the crossing, except a left off a road onto its own crosswalk to a
path running on along the far side, which is said as its two turns (left, then right).</li>
</ul></li>
<li><strong>Off route.</strong> You are off route when you are more than 100 ft [30 m] from the line
for three readings over 8 seconds. Only readings accurate to 65 ft [20 m] count, so a rough GPS fix, at the
start or between tall buildings, never re-routes you on its own; Re-plan from here still works. Readings less
accurate than 160 ft [50 m] are not used for cues. Riding back along the route about 650 ft [200 m] behind
the farthest point you reached is off route too, said once, so the app plans again; three readings in a row going
forward along the route put you back on it.</li>
<li><strong>A parallel way.</strong> Riding a path or road beside the route, within about 500 ft [150 m] of it and
going its way (within 30 degrees; both our defaults, not measured), is not off route: Ride never re-routes you
back. Turned onto from the route, it says "Off the planned route." once. Turns are not called while you ride
beside the route (one you pass is dropped); stops and the end still are. Turn cues pick up again where the two
ways meet.</li>
<li><strong>Starting part way along.</strong> A ride started away from its start (Resume, Undo after End ride, or Start
pressed part way along) on a route that passes the same spot twice, such as an out-and-back, waits quietly until it
knows which way you are going: your heading once you ride at 4.5 mph [2 m/s] or more, or the way you have moved
once you have gone 65 ft [20 m]. A loop started on its last street, riding toward the start, waits until the start. A
ride that starts within 330 ft [100 m] of its end arrives only after you ride on.</li>
<li><strong>Re-routing</strong> plans on the way you're heading, from the street you took. It sends you
back only to save about half a mile [800 m]; to save distance on a busy road, it turns you round only at a signal
ahead.</li>
<li><strong>A U-turn you keep riding past.</strong> After two "Make a U-turn" re-routes in a row that you
ride on past, the third is planned in the direction you are heading first, and that route is kept: "New route
found. Keep going ahead." If even that route turns round, because there is no way ahead, it
says "No route found ahead. Make a U-turn." once and leaves that route up, then checks quietly about once
a minute for a way ahead and speaks only if it finds one. Turning round as asked, or
a re-route without a U-turn, starts the count again.</li>
<li><strong>Stops.</strong> Tapping a stop for food, water, repair or a place to see, or a lettered stop, opens a card
with what is there, whether it is open now (where its mapped hours can be read), how far it is or the
detour, and a Website link when one is mapped. A tap never changes the route: only Ride here or Add as
stop does. Stops come from OpenStreetMap, so check a repair stand works before you count on it.</li>
<li><strong>End of a ride.</strong> When you end a ride you see its summary: distance, moving time,
average speed, total time, climbing, an elevation chart, and the share of the ride on each traffic
stress level. Done clears Go for your next trip; in Plan the plan stays so you can adjust it. Keep riding picks
the ride back up, keeping the figures recorded so far. Nothing about the ride is saved or sent, unless you
send the roads you marked closed for review.</li>
<li><strong>Where the summary's figures come from.</strong> Distance and times come from the ride's own
GPS readings; wander under 25 ft [8 m] and impossible jumps are ignored. Climbing, elevation and stress
come from the planned route, along the parts you actually rode on it, so a detour adds distance but no
climbing.</li>
</ul>


"""

WEATHER = f"""<h2 id="weather">Weather</h2>
<p>Before and during a ride, RouteMaker checks the weather along the route: alerts, rain, storms and strong wind as
you reach each part, and high tides by the water. Your browser asks only RouteMaker, which rounds the points before it
asks the weather services, so they never learn where you are.</p>
{fig.WEATHER}
<details class="more"><summary>More: Weather</summary>
<div class="more-body">

<h3>What is sent, and when</h3>
<p>With a route on screen (checked again every 10 minutes), and as a ride starts and every 5 minutes during it, the
app sends points along the line still to ride, at least 5 mi [8 km] apart and at most 10, each with when you will
reach it at the route's pace if you go now (before Start, a plan's own start time up to 40 hours ahead). Roam sends
where you are, for now and every 15 minutes up to an hour. The server rounds each point to 0.01 degree, about 0.7 mi
[1.1 km], before it asks the National Weather Service for the alerts in force there {c("nws_api")} and Open-Meteo for the
15-minute rain, thunderstorm and wind forecast {c("openmeteo")}. It keeps the answers 2 minutes in memory, logs no point and
writes nothing.</p>
<h3>What is shown</h3>
<ul>
<li><strong>Alerts:</strong> every alert the NWS rates Extreme or Severe, and the heat, wind, fog and smoke, winter,
ice and cold, flood, air-quality and blowing-dust advisories and Special Weather Statements, while they overlap your
time there; never marine, beach, frost or freeze alerts.</li>
<li><strong>Rain:</strong> the first point where at least 0.01 in [0.25 mm] is forecast in the 15 minutes you reach
it, up to 4 hours ahead; 0.1 in [2.5 mm] or more in 15 minutes is heavy. Snow is named as snow.</li>
<li><strong>Storm:</strong> the first point with a thunderstorm forecast as you reach it. <strong>Gale:</strong> the
first with wind of 31 mph [50 km/h] or gusts of 46 mph [74 km/h].</li>
</ul>
<h3>The Ride weather sheet</h3>
<p>It asks for each route shown, and again every 10 minutes while it shows, for up to 10 points along it rounded the
same way, and gets their hours from the day before to two days ahead: Open-Meteo's temperature, dew point, wind and
gusts, rain and its chance, new snow and snow depth, weather code and visibility, and, for at most 6 of them, the NWS's forecast
Wet Bulb Globe Temperature and chance of thunder (its 2.5 km gridded forecast). Where the NWS does not answer, the
heat line says it is not available rather than guessing. Open-Meteo's hours also carry each hour's drying (reference
evapotranspiration, how fast open ground dries): rain in the 24 hours before you leave, less each hour's drying, is
the water left. With 0.1 in [2.5 mm] or more left, the sheet says standing water is likely (spray, fenders, soft dirt
trails); with 0.1 in [2.5 mm] or more fallen but dried off, that dirt trails may still be soft, since paved roads dry
first. Both amounts are our defaults, not measured.</p>
<h3>Tides</h3>
<p>The page also sends the line every 0.25 mi [400 m] (at most 300 points), rounded to about 36 ft [11 m]. The server
finds the nearest NOAA tide station within about 1 mi [1.5 km] and asks NOAA's tide predictions for that station's
highs and lows by its id only {c("noaa_coops")}, so NOAA never learns the route; it keeps them 6 hours in memory. A
high tide within 90 minutes of when you pass the station is the last issue, such as "High tide 3:40 PM, near mile 4.2
(6.8 km)". The line is kept 2 minutes in memory; nothing is logged or written.</p>

</div></details>

"""

ICE = f"""<h2 id="ice">Ice and snow</h2>
<p>When ice or snow is likely, or riders reported it on the route, RouteMaker plans for ice: steep descents, bridges
and reported spots cost more, and a snowy trail may lose to a plowed street. Nothing is closed. The ice card lets you
keep the full adjustment, halve it, or turn it off. Ride warns you once, ahead, of a spot riders reported, never of the
cold alone.</p>
<figure id="fig-ice" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 160" role="img" aria-labelledby="fig-ice-t fig-ice-d" focusable="false" style="min-width:576px">
<title id="fig-ice-t">How much ice adds</title>
<desc id="fig-ice-d">Bars of the weight on every ice price by level: slight, which is a reduced possible, 0.25; possible 0.5; likely 1; expected 2. Beside them, a line for a level 5 rider report: one hour at first, halving each day, and gone after seven days.</desc>
<defs><marker id="ah-ice" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="t" x="190" y="30" text-anchor="end">Slight (reduced possible)</text>
<rect class="fillacc" x="200" y="17" width="30" height="18" rx="2"/>
<text class="ts" x="238.0" y="30" text-anchor="start">× 0.25</text>
<text class="t" x="190" y="62" text-anchor="end">Possible</text>
<rect class="fillacc" x="200" y="49" width="60" height="18" rx="2"/>
<text class="ts" x="268.0" y="62" text-anchor="start">× 0.5</text>
<text class="t" x="190" y="94" text-anchor="end">Likely</text>
<rect class="fillacc" x="200" y="81" width="120" height="18" rx="2"/>
<text class="ts" x="328.0" y="94" text-anchor="start">× 1</text>
<text class="t" x="190" y="126" text-anchor="end">Expected</text>
<rect class="fillacc" x="200" y="113" width="240" height="18" rx="2"/>
<text class="ts" x="448.0" y="126" text-anchor="start">× 2</text>
<path class="axis" fill="none" d="M520,30 L520,130 L780,130"/>
<path class="ln" d="M520,30 L557,80 L594,105 L631,118 L669,124 L706,127 L743,128 L780,129"/>
<text class="ts" x="520" y="148" text-anchor="start">day 0</text>
<text class="ts" x="780" y="148" text-anchor="end">day 7: gone</text>
<text class="ts" x="520" y="18" text-anchor="start">Report, level 5: 60 min, halving daily</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 224" role="img" aria-labelledby="fig-ice-n-t fig-ice-n-d" focusable="false">
<title id="fig-ice-n-t">How much ice adds</title>
<desc id="fig-ice-n-d">Bars of the weight on every ice price by level: slight, which is a reduced possible, 0.25; possible 0.5; likely 1; expected 2. Beside them, a line for a level 5 rider report: one hour at first, halving each day, and gone after seven days.</desc>
<defs><marker id="ah-ice-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="t" x="10" y="24" text-anchor="start">Slight (reduced possible)</text>
<rect class="fillacc" x="10" y="32" width="28" height="18" rx="2"/>
<text class="ts" x="45.5" y="46" text-anchor="start">× 0.25</text>
<text class="t" x="10" y="76" text-anchor="start">Possible</text>
<rect class="fillacc" x="10" y="84" width="55" height="18" rx="2"/>
<text class="ts" x="73.0" y="98" text-anchor="start">× 0.5</text>
<text class="t" x="10" y="128" text-anchor="start">Likely</text>
<rect class="fillacc" x="10" y="136" width="110" height="18" rx="2"/>
<text class="ts" x="128.0" y="150" text-anchor="start">× 1</text>
<text class="t" x="10" y="180" text-anchor="start">Expected</text>
<rect class="fillacc" x="10" y="188" width="220" height="18" rx="2"/>
<text class="ts" x="238.0" y="202" text-anchor="start">× 2</text>
</svg>
</div>
<figcaption>Ice prices by level, and how a rider's report fades (our defaults, unmeasured {c("rm_ice")}).</figcaption>
</figure><h3>Levels</h3>
<p>A plan is for ice when the ride's weather says ice or snow is possible, likely or expected, or riders reported
snow or ice on the route today or yesterday {c("rm_ice")}. In Plan, a route of about 10 mi [16 km] or more asks
before it starts, and is not planned again for ice found later unless you ask on the card. Then steep descents (past 5%) and bridges of 33 ft [10 m]
or more cost more, a descent more the steeper it is, up to four times as much at 11% and beyond.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Ice levels">
<table>
<caption>Ice levels</caption>
<thead><tr><th scope="col">Level</th><th scope="col">When</th><th scope="col">Weight on every ice price</th></tr></thead>
<tbody>
<tr><th scope="row">Possible</th><td>near freezing after rain, snow, melt or frost</td><td>× 0.5</td></tr>
<tr><th scope="row">Likely</th><td>32 °F [0 °C] or colder after them, or snow on the ground</td><td>× 1</td></tr>
<tr><th scope="row">Expected</th><td>freezing rain, or an NWS ice or winter storm alert</td><td>× 2</td></tr>
<tr><th scope="row">Slight</th><td>possible, with the ice card at Reduced</td><td>× 0.25</td></tr>
</tbody>
</table>
</div>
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
<li>Calm reads every street one level busier, but a trail's snow is set aside only against a street
busier by its real rating: against an LTS 2 street the snow counts in full.</li>
<li>At the calm end of the traffic slider, the ice and snow a longer route adds must be matched by the busy road it
takes off, foot for foot.</li>
</ul>
<h3>Narrow tires: Road Bike, Direct and Group Ride</h3>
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
inspector saw clear in the last day {c("dc_dpw_snow")}; a block an inspector saw snowy or icy still costs. A street
costs nothing extra for being unplowed until a real storm has shown the plow data fills in. Busy roads keep their
usual stress level, and riders' reports always count. The plow data is read in the background, so the first plan
after a quiet spell is priced without it. The 95%, two days and one day are our defaults, not measured.</p>
"""

html = page(
    "routing",
    "Routing",
    "How RouteMaker turns stress ratings into a route: what each level, junction and closure costs, and how each ride type changes it.",
    "".join([
        INTRO,
        ENGINE,
        ROUTE_TIME,
        COSTS,
        PENALTIES,
        JUNCTIONS,
        HILLS,
        RIDE_TYPES,
        EXAMPLE,
        CLOSURES,
        SENSITIVE_AREAS,
        RIDING,
        WEATHER,
        ICE,
    ]),
    REFS,
)
