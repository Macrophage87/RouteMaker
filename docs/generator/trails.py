"""Mountain Bike, Mountain Goat and Gravel: trail ratings, climbs and unpaved roads.
"""

from common import Refs, Text, next_map, page
from figures import trails as fig

REFS = Refs([
    "osm_mtb_scale",
    Text("osm_mtb_imba", """OpenStreetMap wiki. <a href="https://wiki.openstreetmap.org/wiki/Key:mtb:scale:imba">Key:mtb:scale:imba</a>. CC BY-SA 2.0."""),
    "osm_trail_keys",
    "osm_name_keys",
    "osm_conditional",
    "more",
    "usgs_3dep",
    "strava_climbs",
    "tdf_mountains",
    "opentopomap",
    "valhalla_costing",
    ("rm_mtb_plan", "rm_presets"),
    "imba_trail_solutions",
])
c = REFS.c


INTRO = f"""
<p class="lead">Three of RouteMaker's ride types leave the pavement: Gravel, Mountain Goat and Mountain
Bike. Each plans differently from the everyday ride types. This page covers the trails they use, how
trails are rated, the Climbs and topo layers, and what a tap on a trail tells you. For every other ride
type, see <a href="/about/ride-types.html">Ride types</a>.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_TRAILS}
<ul>
<li><strong>Mountain Bike</strong> is for riding mountain-bike trails. It looks for them, up to the
hardest level you choose, and links them with calm roads.</li>
<li><strong>Mountain Goat</strong> is for climbing. It looks for categorized climbs near your line.</li>
<li><strong>Gravel</strong> is for mixed surfaces. Unpaved roads and paths cost nothing extra, so they
compete with pavement.</li>
<li>Gravel and Mountain Goat also ride unrated and Green trails. Other ride types stay off trails unless you
turn on Surface's <a href="#easy-mtb">Easy MTB trails</a> or MTB trails up to Level 2, 3 or 4.</li>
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

"""

MTB = f"""<h2 id="mtb">Mountain Bike: for trails</h2>
<p>Mountain Bike's job is to put you on mountain-bike trails. It is the only ride type that goes
looking for them, and it plans on its own map, where mountain-bike trails are open.</p><h3>Trail levels and trail seeking</h3>

<ul>
<li><strong>Hardest trail level:</strong> Ride settings' Surface, Easy MTB trails (1) or MTB trails up to Level
2 (the default), 3 or 4; Paved and gravel or Paved only rides no mountain-bike trail. Routes skip trails above it. If a
route cannot avoid one, RouteMaker still shows it and warns you.</li>
<li><strong>Preferred trail level:</strong> 1 to 4, default 2, never above the hardest level. Trails
near it are favored. Not shown with Paved and gravel or Paved only.</li>
<li><strong>Trail seeking:</strong> a mile of mountain-bike trail counts as half a mile of road when routes
are compared. A mile at your preferred level counts as 0.4, and one level away as 0.45. A mile of unpaved path that
is not a mountain-bike trail, such as a gravel towpath, counts as 0.75, so singletrack at your level wins over a
gravel path beside it (0.75 is our default, not measured). Between two points, and on a loop's
way out and its way back, it also asks for routes through the mountain-bike trails near the line, up to your
hardest level, and compares them the same way, on a plan for ice too. It asks only for trail that could be worth
its extra distance by that count. A loop's way back that rides a trail it went looking for is kept as it is. Such
a route may be up to half again as long as the direct one (1.5 times; our
default, not measured). A stretch of trail counts as already on your route only where the route is on it
(within 50 ft [15 m]), not beside it, so singletrack next to a path you already ride is still asked for. A route
through one stretch of trail that comes back too long is asked again through less of the stretch, sized from how far
over it came back (twice at most), and a route that rides back over its own way is
allowed a tenth of the trail it asks for more than the direct route does, for the shared way in and out of a
trail park's loops. A route that does not ride at least a quarter mile [0.4 km] more of the stretch it was asked
through is dropped; a route of no use is replaced by the next stretch, up to six asks. On a plan for ice, a route
found this way is compared with its ice counted. These figures are our defaults, not measured.</li>
</ul>
<h3>Roads between trails</h3>
<ul>
<li><strong>Connecting roads:</strong> Level of Traffic Stress (LTS) 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km]; a short LTS 4 stretch in the middle of a busy road does not split it into two gaps. LTS 4 and Avoid only where no route without them exists (160 ft [50 m] of either, a crossing,
does not decide it). Where every route rides more of them than that, none is without, and they are a price like the
long LTS 3 run: each mile of LTS 4 or Avoid counts as 7 miles of road, so a much longer way round is not taken to
ride a little less of them (the 7 is our default, not measured). A longer LTS 3 run is a price when routes are compared, not a bar: each mile of LTS 3 in a
run of half a mile or more counts as 4 miles of road, so a way round is taken where it is not that much longer,
and no longer at any length. Where the route still has such a road, or LTS 4 or Avoid, the router is asked once
more for a way round it, and the better of the two is kept. LTS 4 and Avoid are counted as ridden: where
the route starts with a short walk past its own beginning, what is on the stretch walked does not count. The 4
and the 160 ft are our defaults, not measured. See
<a href="/about/stress.html">stress ratings in detail</a>.</li>
</ul>
<h3>Loops, wet trails and ending early</h3>
<ul>
<li><strong>Loop:</strong> plans a loop from your start, unless you turn the loop off.</li>
<li><strong>Unrated trails</strong> count as level 2.</li>
<li><strong>ATV trails</strong> (Plan's Ride settings, off unless you turn it on):
{next_map("0.50.0", "from the next map update, trails", "trails")} shared with ATVs and dirt bikes are used only by
Mountain Bike routes with this switch on, at level 2 (owner's choice). A route on one warns you: "Shared with ATVs and
dirt bikes. A trail permit may be required."</li>
<li><strong>Wet trails:</strong> a trail mapped as closed when wet {c("osm_conditional")} is never used. RouteMaker
cannot know today's ground, so the trail panel links to the trail's page: MORE's {c("more")} in the
DC-Baltimore area, and elsewhere the land manager's own page (such as CREW Land &amp; Water Trust or Allegheny County
Parks).</li>
<li>One-way trails are ridden one way only.</li>
<li><strong>End MTB</strong>, beside Go round during a ride, plans the rest of the ride off mountain-bike
trails. From on a trail, the way off may ride it or an easier or shorter trail joined to it, never a harder one.</li>
</ul>
<h3>How trails look</h3>
<p>In Mountain Bike, trails up to your hardest level are drawn as lines to ride. Harder ones keep
their level's look.</p>
<p>{next_map("0.50.0", "From the next map update, mountain-bike", "Mountain-bike")} trails shared with ATVs and dirt bikes have a
yellow edge instead of white, in Mountain Bike too.</p>
<p>On any ride type, where a route follows a mountain-bike trail its line takes the trail's map color (green, blue,
black or red, and brown for an unrated trail), with the map's trail signs along it, in Plan and in Ride. The ride's
stress ribbon shows the same colors, with stones along both edges, brown where the trail has no blaze. An Avoid stretch keeps its magenta.</p>
<p>{next_map("0.46.0", "From the next map update, a blazed trail on your route has its blaze color around the line, except beside bike lanes. A white blaze has dark edges; no blaze is plain white. The ribbon's stones take the blaze color too.", "A blazed trail on your route has its blaze color around the line, except beside bike lanes. A white blaze has dark edges; no blaze is plain white. The ribbon's stones take the blaze color too.")}</p>

"""

GOAT = f"""<h2 id="goat">Mountain Goat: for climbs</h2><p>Mountain Goat looks for climbs. It compares the direct route with routes through nearby categorized
climbs, and picks the one whose climbing is worth the extra distance, up to half again as long. It avoids busy
roads where a calmer route climbs nearly as much.</p>{fig.GOAT_BUDGET}
<div class="table-wrap" tabindex="0" role="region" aria-label="Mountain Goat's climb search">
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
LTS 4 and Avoid are the two busiest levels (see <a href="/about/stress.html#levels">Stress ratings</a>).</p>

<p>Start and end in one place with no stop between, and it adds no climb routes: they would only go up
a climb and back down. Rough surfaces cost very little. It may ride unrated trails and Green trails, as Gravel does.</p>


"""

GRAVEL = f"""<h2 id="gravel">Gravel: for mixed surfaces</h2>
<p>Gravel mixes pavement with gravel and dirt. Unpaved roads cost nothing extra, and it will go up to a
quarter longer to ride more of them, but never onto busier roads.</p><ul>
<li><strong>Bike:</strong> it plans with the router's cyclocross bike type {c("valhalla_costing")}, which takes gravel in its stride. Unpaved roads and paths cost nothing extra, so a gravel road competes with pavement on distance and traffic alone.</li>
<li><strong>Search:</strong> between two points, and on a loop's way out and back, it looks for gravel roads, towpaths and dirt paths near the line and keeps the route with the largest unpaved share, up to 1.25 times as long as the direct one.</li>
<li><strong>Limits:</strong> it does not ask for a stretch that would add under a quarter mile [0.4 km] of dirt. It leaves the direct route only for at least a quarter mile [0.4 km] more unpaved, at least as much as the extra distance, and never for busier roads. These figures are our defaults, not measured.</li>
<li><strong>Trails:</strong> it may ride unrated trails and Green trails.</li>
<li><strong>Traffic slider:</strong> starts at 70, as on Everyday.</li>
</ul>

"""

RATINGS = f"""<h2 id="ratings">Trail ratings and who may ride them</h2><p>OpenStreetMap mappers rate trails on two scales. RouteMaker merges them into four levels, Green to Red, and takes the harder one when they differ. A trail with no rating is drawn brown.</p><figure id="fig-scales" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 830 424" role="img" aria-labelledby="fig-scales-t fig-scales-d" focusable="false" style="min-width:597px">
<title id="fig-scales-t">How two OpenStreetMap difficulty scales become one trail level</title>
<desc id="fig-scales-d">Two scales feed one RouteMaker level. On mtb:scale, S0 is no level (an ordinary unpaved path), S1 is level 1 Green, S2 is level 2 Blue, S3 is level 3 Black, and S4, S5 and S6 are all level 4 Red. On the IMBA scale, 0 is no level, 1 is Green, 2 is Blue, 3 is Black and 4 is Red. When a trail has both ratings the harder level wins. With neither, the trail is Not rated.</desc>
<defs><marker id="ah-scales" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="105.0" y="22" text-anchor="middle">mtb:scale (S0 to S6)</text>
<text class="tb" x="400" y="22" text-anchor="middle">RouteMaker level</text>
<text class="tb" x="715.0" y="22" text-anchor="middle">mtb:scale:imba (0 to 4)</text>
<rect class="bx" x="330" y="50" width="140" height="40" rx="6"/>
<text class="tb" x="400.0" y="66.5" text-anchor="middle">No level</text>
<text class="ts" x="400.0" y="82.5" text-anchor="middle">ordinary unpaved path</text>
<rect x="330" y="112" width="140" height="40" rx="6" fill="#28702c" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="400" y="137" text-anchor="middle">1 Green</text>
<rect x="330" y="174" width="140" height="40" rx="6" fill="#1565c0" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="400" y="199" text-anchor="middle">2 Blue</text>
<rect x="330" y="236" width="140" height="40" rx="6" fill="#1c1917" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="400" y="261" text-anchor="middle">3 Black</text>
<rect x="330" y="329" width="140" height="40" rx="6" fill="#c62828" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="400" y="354" text-anchor="middle">4 Red</text>
<rect class="bx" x="30" y="40" width="150" height="30" rx="6"/>
<text class="tb" x="105.0" y="59.5" text-anchor="middle">S0</text>
<path class="ar" d="M180,55 L326,70" marker-end="url(#ah-scales)"/>
<rect class="bx" x="30" y="102" width="150" height="30" rx="6"/>
<text class="tb" x="105.0" y="121.5" text-anchor="middle">S1</text>
<path class="ar" d="M180,117 L326,132" marker-end="url(#ah-scales)"/>
<rect class="bx" x="30" y="164" width="150" height="30" rx="6"/>
<text class="tb" x="105.0" y="183.5" text-anchor="middle">S2</text>
<path class="ar" d="M180,179 L326,194" marker-end="url(#ah-scales)"/>
<rect class="bx" x="30" y="226" width="150" height="30" rx="6"/>
<text class="tb" x="105.0" y="245.5" text-anchor="middle">S3</text>
<path class="ar" d="M180,241 L326,256" marker-end="url(#ah-scales)"/>
<rect class="bx" x="30" y="271" width="150" height="30" rx="6"/>
<text class="tb" x="105.0" y="290.5" text-anchor="middle">S4</text>
<path class="ar" d="M180,286 L326,349" marker-end="url(#ah-scales)"/>
<rect class="bx" x="30" y="311" width="150" height="30" rx="6"/>
<text class="tb" x="105.0" y="330.5" text-anchor="middle">S5</text>
<path class="ar" d="M180,326 L326,349" marker-end="url(#ah-scales)"/>
<rect class="bx" x="30" y="351" width="150" height="30" rx="6"/>
<text class="tb" x="105.0" y="370.5" text-anchor="middle">S6</text>
<path class="ar" d="M180,366 L326,349" marker-end="url(#ah-scales)"/>
<rect class="bx" x="640" y="40" width="150" height="30" rx="6"/>
<text class="tb" x="715.0" y="59.5" text-anchor="middle">IMBA 0</text>
<path class="ar" d="M640,55 L474,70" marker-end="url(#ah-scales)"/>
<rect class="bx" x="640" y="102" width="150" height="30" rx="6"/>
<text class="tb" x="715.0" y="121.5" text-anchor="middle">IMBA 1</text>
<path class="ar" d="M640,117 L474,132" marker-end="url(#ah-scales)"/>
<rect class="bx" x="640" y="164" width="150" height="30" rx="6"/>
<text class="tb" x="715.0" y="183.5" text-anchor="middle">IMBA 2</text>
<path class="ar" d="M640,179 L474,194" marker-end="url(#ah-scales)"/>
<rect class="bx" x="640" y="226" width="150" height="30" rx="6"/>
<text class="tb" x="715.0" y="245.5" text-anchor="middle">IMBA 3</text>
<path class="ar" d="M640,241 L474,256" marker-end="url(#ah-scales)"/>
<rect class="bx" x="640" y="311" width="150" height="30" rx="6"/>
<text class="tb" x="715.0" y="330.5" text-anchor="middle">IMBA 4</text>
<path class="ar" d="M640,326 L474,349" marker-end="url(#ah-scales)"/>
<text class="ts" x="470" y="410" text-anchor="middle">Both tagged: the harder level wins. Neither tagged: Not rated.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 716" role="img" aria-labelledby="fig-scales-n-t fig-scales-n-d" focusable="false">
<title id="fig-scales-n-t">How two OpenStreetMap difficulty scales become one trail level</title>
<desc id="fig-scales-n-d">Two scales feed one RouteMaker level. On mtb:scale, S0 is no level (an ordinary unpaved path), S1 is level 1 Green, S2 is level 2 Blue, S3 is level 3 Black, and S4, S5 and S6 are all level 4 Red. On the IMBA scale, 0 is no level, 1 is Green, 2 is Blue, 3 is Black and 4 is Red. When a trail has both ratings the harder level wins. With neither, the trail is Not rated.</desc>
<defs><marker id="ah-scales-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="20" text-anchor="start">mtb:scale (S0 to S6)</text>
<text class="ts" x="310" y="20" text-anchor="end">RouteMaker level</text>
<rect class="bx" x="10" y="43.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="63.5" text-anchor="middle">S0</text>
<path class="ar" d="M100,58.0 L146,58.0" marker-end="url(#ah-scales-n)"/>
<rect class="bx" x="150" y="27" width="160" height="62" rx="6"/>
<text class="tb" x="230.0" y="43.5" text-anchor="middle">No level</text>
<text class="ts" x="230.0" y="63.5" text-anchor="middle">ordinary unpaved</text>
<text class="ts" x="230.0" y="83.5" text-anchor="middle">path</text>
<rect class="bx" x="10" y="99.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="119.5" text-anchor="middle">S1</text>
<path class="ar" d="M100,114.0 L146,114.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="96.0" width="160" height="36" rx="6" fill="#28702c" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="119.0" text-anchor="middle">1 Green</text>
<rect class="bx" x="10" y="149.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="169.5" text-anchor="middle">S2</text>
<path class="ar" d="M100,164.0 L146,164.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="146.0" width="160" height="36" rx="6" fill="#1565c0" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="169.0" text-anchor="middle">2 Blue</text>
<rect class="bx" x="10" y="199.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="219.5" text-anchor="middle">S3</text>
<path class="ar" d="M100,214.0 L146,214.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="196.0" width="160" height="36" rx="6" fill="#1c1917" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="219.0" text-anchor="middle">3 Black</text>
<rect class="bx" x="10" y="247.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="267.5" text-anchor="middle">S4</text>
<path class="ar" d="M100,262.0 L146,298.0" marker-end="url(#ah-scales-n)"/>
<rect class="bx" x="10" y="283.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="303.5" text-anchor="middle">S5</text>
<path class="ar" d="M100,298.0 L146,298.0" marker-end="url(#ah-scales-n)"/>
<rect class="bx" x="10" y="319.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="339.5" text-anchor="middle">S6</text>
<path class="ar" d="M100,334.0 L146,298.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="280.0" width="160" height="36" rx="6" fill="#c62828" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="303.0" text-anchor="middle">4 Red</text>
<text class="tb" x="10" y="396" text-anchor="start">mtb:scale:imba (0 to 4)</text>
<text class="ts" x="310" y="396" text-anchor="end">RouteMaker level</text>
<rect class="bx" x="10" y="419.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="439.5" text-anchor="middle">IMBA 0</text>
<path class="ar" d="M100,434.0 L146,434.0" marker-end="url(#ah-scales-n)"/>
<rect class="bx" x="150" y="403" width="160" height="62" rx="6"/>
<text class="tb" x="230.0" y="419.5" text-anchor="middle">No level</text>
<text class="ts" x="230.0" y="439.5" text-anchor="middle">ordinary unpaved</text>
<text class="ts" x="230.0" y="459.5" text-anchor="middle">path</text>
<rect class="bx" x="10" y="475.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="495.5" text-anchor="middle">IMBA 1</text>
<path class="ar" d="M100,490.0 L146,490.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="472.0" width="160" height="36" rx="6" fill="#28702c" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="495.0" text-anchor="middle">1 Green</text>
<rect class="bx" x="10" y="525.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="545.5" text-anchor="middle">IMBA 2</text>
<path class="ar" d="M100,540.0 L146,540.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="522.0" width="160" height="36" rx="6" fill="#1565c0" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="545.0" text-anchor="middle">2 Blue</text>
<rect class="bx" x="10" y="575.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="595.5" text-anchor="middle">IMBA 3</text>
<path class="ar" d="M100,590.0 L146,590.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="572.0" width="160" height="36" rx="6" fill="#1c1917" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="595.0" text-anchor="middle">3 Black</text>
<rect class="bx" x="10" y="625.0" width="90" height="30" rx="6"/>
<text class="tb" x="55.0" y="645.5" text-anchor="middle">IMBA 4</text>
<path class="ar" d="M100,640.0 L146,640.0" marker-end="url(#ah-scales-n)"/>
<rect x="150" y="622.0" width="160" height="36" rx="6" fill="#c62828" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="230" y="645.0" text-anchor="middle">4 Red</text>
<text class="ts" x="10" y="690" text-anchor="start">Both tagged: the harder level wins.</text>
<text class="ts" x="10" y="709" text-anchor="start">Neither tagged: Not rated.</text>
</svg>
</div>
<figcaption>S1 matches IMBA 1, S2 matches IMBA 2, and so on; the steepest three steps of mtb:scale share level 4 {c("osm_mtb_scale", "osm_mtb_imba", "rm_mtb_plan")}.</figcaption>
</figure>
<h3>Where the ratings come from</h3>
<p>RouteMaker does not rate trails itself. It reads the ratings mappers give trails in
OpenStreetMap. Two tags rate how hard a trail is to ride:</p>
<ul>
<li><strong>mtb:scale</strong>, from S0 (easy) to S6 (hardest), describes the trail's technical
difficulty {c("osm_mtb_scale")}.</li>
<li><strong>mtb:scale:imba</strong>, from 0 to 4, follows the International Mountain Bicycling
Association's trail difficulty ratings, the green, blue and black symbols seen at
trailheads {c("osm_mtb_imba")}.</li>
</ul>
<h3 id="two-scales">Why there are two scales, and why they are merged</h3>
<p>The two scales were made for different jobs:</p>
<ul>
<li><strong>mtb:scale</strong> comes from the Singletrail-Skala, a European scale for alpine
singletrack {c("osm_mtb_scale")}. It rates only how technical the riding surface is in dry weather: S0 is a
smooth gravel or dirt path, S1 has roots and loose stones, S2 bigger roots, steps and tight turns, and
S3 to S6 are blocky, steep or exposed ground that few riders can ride. It says nothing about a trail's
length, climbing or how easy it is to get lost.</li>
<li><strong>The IMBA rating</strong> is the American trailhead system, borrowed from ski slopes: a
green circle (easy), a blue square (more difficult), a black diamond (very difficult) and a double
black diamond (extremely difficult) {c("osm_mtb_imba", "imba_trail_solutions")}. It rates the whole trail as a ride, taking in its
width, grade, surface and obstacles. It is what the signs at local trail systems show.</li>
</ul>
<p>Mappers around here use one tag, the other, or both, and they do not always agree. A route needs one
answer to "is this trail within the hardest level I chose?", and the map needs one color per trail. So
RouteMaker reads both onto one four-step scale, and when they disagree it takes the harder one, so a
trail is never shown easier than a mapper rated it.</p>
<p>The two scales overlap step for step at the easy end. The project compared them and set S0 equal
to IMBA 0, S1 to IMBA 1, and so on up to S4 and IMBA 4. mtb:scale has two harder steps, S5 and S6,
which IMBA does not, so S4 to S6 all become level 4.</p>

<div class="table-wrap" tabindex="0" role="region" aria-label="The crosswalk from OpenStreetMap ratings to RouteMaker levels">
<table>
<caption>The crosswalk from OpenStreetMap ratings to RouteMaker levels</caption>
<thead><tr><th scope="col">RouteMaker level</th><th scope="col">mtb:scale</th><th scope="col">mtb:scale:imba</th><th scope="col">On the map</th></tr></thead>
<tbody>
<tr><th scope="row">No level</th><td>S0</td><td>0</td><td>An ordinary unpaved path, not a mountain-bike trail</td></tr>
<tr><th scope="row">1, Green</th><td>S1</td><td>1</td><td>Green, circle sign</td></tr>
<tr><th scope="row">2, Blue</th><td>S2</td><td>2</td><td>Blue, square sign</td></tr>
<tr><th scope="row">3, Black</th><td>S3</td><td>3</td><td>Black, diamond sign</td></tr>
<tr><th scope="row">4, Red</th><td>S4, S5 or S6</td><td>4</td><td>Red, double diamond sign</td></tr>
<tr><th scope="row">Not rated</th><td>none</td><td>none</td><td>Brown, ring sign</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>One tag only:</strong> its level is used.</li>
<li><strong>Both tags, and they disagree:</strong> the harder one wins, so a trail is never shown
easier than a mapper rated it.</li>
<li><strong>A range or a plus sign:</strong> "1-2" counts as 2, "2+" as 2. A number past the top of a
scale counts as level 4.</li>
<li><strong>A rating of 0:</strong> the trail is an easy gravel or dirt trail, not a mountain-bike
level. If the other tag says 1 or more, that level is used.</li>
<li><strong>Neither tag:</strong> the trail is Not rated. It is drawn in brown with a ring sign, and its panel
says "Not rated: no difficulty is mapped for this trail."</li>
<li>A paved trail is never treated as singletrack, even if it carries a rating.</li>
</ul>
<p>Other tags do not change the level. The hiking scale (sac_scale) and how easy a trail is to follow
(trail_visibility) help decide whether bikes may use a trail at all. A trail with a demanding hiking
grade counts as a mountain-bike trail. A trail with a hiking grade or a faint line and no sign that
bikes are allowed is closed. The panel shows both, where mapped {c("osm_trail_keys")}.</p>
<h3>Who may ride each level</h3>
<figure id="fig-access" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 834 390" role="img" aria-labelledby="fig-access-t fig-access-d" focusable="false" style="min-width:600px">
<title id="fig-access-t">Which mountain-bike trails each ride type may use</title>
<desc id="fig-access-d">A grid of ride types against trail ratings. Mountain Bike: unrated trails yes, counted as level 2; level 1 Green yes; level 2 Blue yes, the default limit; level 3 Black only if you allow level 3; level 4 Red only if you allow level 4. Gravel and Mountain Goat: unrated yes, Green yes, Blue, Black and Red no. Everyday, Trailmaxxing, Group Ride, Direct, Cargo, Calm and Tandem with Surface's Easy MTB trails: unrated and Green yes; with MTB trails up to Level 2, 3 or 4, also every trail up to that level. Every other ride type: an unrated trail only to reach a point on it, or once you are riding one or your route uses one (not Road Bike or Mass Ride), and no rated trail. Trails closed to bikes, or where access is unclear, are closed to every ride type.</desc>
<defs><marker id="ah-access" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="248.0" y="22" text-anchor="middle">Unrated</text>
<line x1="210" y1="44" x2="286" y2="44" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="210" y1="44" x2="286" y2="44" stroke="#7a5536" stroke-width="3.5"/><circle cx="248.0" cy="44" r="5" fill="none" stroke="#ffffff" stroke-width="6.5"/><circle cx="248.0" cy="44" r="5" fill="none" stroke="#7a5536" stroke-width="2.5"/>
<text class="tb" x="352.0" y="22" text-anchor="middle">1 Green</text>
<line x1="314" y1="44" x2="390" y2="44" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="314" y1="44" x2="390" y2="44" stroke="#28702c" stroke-width="3.5"/><circle cx="352.0" cy="44" r="7" fill="#28702c" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="tb" x="456.0" y="22" text-anchor="middle">2 Blue</text>
<line x1="418" y1="44" x2="494" y2="44" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="418" y1="44" x2="494" y2="44" stroke="#1565c0" stroke-width="3.5"/><rect x="449.75" y="37.75" width="12.5" height="12.5" fill="#1565c0" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="tb" x="560.0" y="22" text-anchor="middle">3 Black</text>
<line x1="522" y1="44" x2="598" y2="44" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="522" y1="44" x2="598" y2="44" stroke="#1c1917" stroke-width="3.5"/><polygon points="560.0,36 568.0,44 560.0,52 552.0,44" fill="#1c1917" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="tb" x="664.0" y="22" text-anchor="middle">4 Red</text>
<line x1="626" y1="44" x2="702" y2="44" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="626" y1="44" x2="702" y2="44" stroke="#c62828" stroke-width="3.5"/><polygon points="657.0,36 665.0,44 657.0,52 649.0,44" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="671.0,36 679.0,44 671.0,52 663.0,44" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="657.0,36 665.0,44 657.0,52 649.0,44" fill="#c62828"/><polygon points="671.0,36 679.0,44 671.0,52 663.0,44" fill="#c62828"/>
<text class="tb" x="768.0" y="22" text-anchor="middle">Closed to bikes</text>
<text class="ts" x="768.0" y="48" text-anchor="middle">or unclear access</text>
<text class="tb" x="188" y="104.0" text-anchor="end">Mountain Bike</text>
<rect class="bxa" x="200" y="74" width="96" height="50" rx="6"/>
<text class="tb" x="248.0" y="95.5" text-anchor="middle">Yes, counts</text>
<text class="ts" x="248.0" y="111.5" text-anchor="middle">as level 2</text>
<rect class="bxa" x="304" y="74" width="96" height="50" rx="6"/>
<text class="tb" x="352.0" y="103.5" text-anchor="middle">Yes</text>
<rect class="bxa" x="408" y="74" width="96" height="50" rx="6"/>
<text class="tb" x="456.0" y="95.5" text-anchor="middle">Yes, the</text>
<text class="ts" x="456.0" y="111.5" text-anchor="middle">default limit</text>
<rect class="bxa" x="512" y="74" width="96" height="50" rx="6"/>
<text class="tb" x="560.0" y="95.5" text-anchor="middle">If you</text>
<text class="ts" x="560.0" y="111.5" text-anchor="middle">allow 3</text>
<rect class="bxa" x="616" y="74" width="96" height="50" rx="6"/>
<text class="tb" x="664.0" y="95.5" text-anchor="middle">If you</text>
<text class="ts" x="664.0" y="111.5" text-anchor="middle">allow 4</text>
<rect class="bx" x="720" y="74" width="96" height="50" rx="6"/>
<text class="tb" x="768.0" y="103.5" text-anchor="middle">No</text>
<text class="tb" x="188" y="162.0" text-anchor="end">Gravel</text>
<rect class="bxa" x="200" y="132" width="96" height="50" rx="6"/>
<text class="tb" x="248.0" y="161.5" text-anchor="middle">Yes</text>
<rect class="bxa" x="304" y="132" width="96" height="50" rx="6"/>
<text class="tb" x="352.0" y="161.5" text-anchor="middle">Yes</text>
<rect class="bx" x="408" y="132" width="96" height="50" rx="6"/>
<text class="tb" x="456.0" y="161.5" text-anchor="middle">No</text>
<rect class="bx" x="512" y="132" width="96" height="50" rx="6"/>
<text class="tb" x="560.0" y="161.5" text-anchor="middle">No</text>
<rect class="bx" x="616" y="132" width="96" height="50" rx="6"/>
<text class="tb" x="664.0" y="161.5" text-anchor="middle">No</text>
<rect class="bx" x="720" y="132" width="96" height="50" rx="6"/>
<text class="tb" x="768.0" y="161.5" text-anchor="middle">No</text>
<text class="tb" x="188" y="220.0" text-anchor="end">Mountain Goat</text>
<rect class="bxa" x="200" y="190" width="96" height="50" rx="6"/>
<text class="tb" x="248.0" y="219.5" text-anchor="middle">Yes</text>
<rect class="bxa" x="304" y="190" width="96" height="50" rx="6"/>
<text class="tb" x="352.0" y="219.5" text-anchor="middle">Yes</text>
<rect class="bx" x="408" y="190" width="96" height="50" rx="6"/>
<text class="tb" x="456.0" y="219.5" text-anchor="middle">No</text>
<rect class="bx" x="512" y="190" width="96" height="50" rx="6"/>
<text class="tb" x="560.0" y="219.5" text-anchor="middle">No</text>
<rect class="bx" x="616" y="190" width="96" height="50" rx="6"/>
<text class="tb" x="664.0" y="219.5" text-anchor="middle">No</text>
<rect class="bx" x="720" y="190" width="96" height="50" rx="6"/>
<text class="tb" x="768.0" y="219.5" text-anchor="middle">No</text>
<text class="tb" x="188" y="278.0" text-anchor="end">Surface MTB choices</text>
<rect class="bxa" x="200" y="248" width="96" height="50" rx="6"/>
<text class="tb" x="248.0" y="277.5" text-anchor="middle">Yes</text>
<rect class="bxa" x="304" y="248" width="96" height="50" rx="6"/>
<text class="tb" x="352.0" y="277.5" text-anchor="middle">Yes</text>
<rect class="bx" x="408" y="248" width="96" height="50" rx="6"/>
<text class="tb" x="456.0" y="277.5" text-anchor="middle">With level 2+</text>
<rect class="bx" x="512" y="248" width="96" height="50" rx="6"/>
<text class="tb" x="560.0" y="277.5" text-anchor="middle">With level 3+</text>
<rect class="bx" x="616" y="248" width="96" height="50" rx="6"/>
<text class="tb" x="664.0" y="277.5" text-anchor="middle">With level 4</text>
<rect class="bx" x="720" y="248" width="96" height="50" rx="6"/>
<text class="tb" x="768.0" y="277.5" text-anchor="middle">No</text>
<text class="tb" x="188" y="336.0" text-anchor="end">Every other ride type</text>
<rect class="bxa" x="200" y="306" width="96" height="50" rx="6"/>
<text class="tb" x="248.0" y="327.5" text-anchor="middle">To a point</text>
<text class="ts" x="248.0" y="343.5" text-anchor="middle">on it</text>
<rect class="bx" x="304" y="306" width="96" height="50" rx="6"/>
<text class="tb" x="352.0" y="335.5" text-anchor="middle">No</text>
<rect class="bx" x="408" y="306" width="96" height="50" rx="6"/>
<text class="tb" x="456.0" y="335.5" text-anchor="middle">No</text>
<rect class="bx" x="512" y="306" width="96" height="50" rx="6"/>
<text class="tb" x="560.0" y="335.5" text-anchor="middle">No</text>
<rect class="bx" x="616" y="306" width="96" height="50" rx="6"/>
<text class="tb" x="664.0" y="335.5" text-anchor="middle">No</text>
<rect class="bx" x="720" y="306" width="96" height="50" rx="6"/>
<text class="tb" x="768.0" y="335.5" text-anchor="middle">No</text>
<text class="ts" x="508" y="378" text-anchor="middle">Unrated and Green: the off-road ride types and Easy MTB trails. Blue, Black, Red: Mountain Bike, or Surface's MTB levels.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 1350" role="img" aria-labelledby="fig-access-n-t fig-access-n-d" focusable="false">
<title id="fig-access-n-t">Which mountain-bike trails each ride type may use</title>
<desc id="fig-access-n-d">A grid of ride types against trail ratings. Mountain Bike: unrated trails yes, counted as level 2; level 1 Green yes; level 2 Blue yes, the default limit; level 3 Black only if you allow level 3; level 4 Red only if you allow level 4. Gravel and Mountain Goat: unrated yes, Green yes, Blue, Black and Red no. Everyday, Trailmaxxing, Group Ride, Direct, Cargo, Calm and Tandem with Surface's Easy MTB trails: unrated and Green yes; with MTB trails up to Level 2, 3 or 4, also every trail up to that level. Every other ride type: an unrated trail only to reach a point on it, or once you are riding one or your route uses one (not Road Bike or Mass Ride), and no rated trail. Trails closed to bikes, or where access is unclear, are closed to every ride type.</desc>
<defs><marker id="ah-access-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="20" text-anchor="start">Mountain Bike</text>
<line x1="12" y1="58.0" x2="52" y2="58.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="58.0" x2="52" y2="58.0" stroke="#7a5536" stroke-width="3.5"/><circle cx="32.0" cy="58.0" r="5" fill="none" stroke="#ffffff" stroke-width="6.5"/><circle cx="32.0" cy="58.0" r="5" fill="none" stroke="#7a5536" stroke-width="2.5"/>
<text class="t" x="62" y="63.0" text-anchor="start">Unrated</text>
<rect class="bxa" x="170" y="30" width="140" height="56" rx="6"/>
<text class="tb" x="240.0" y="53.5" text-anchor="middle">Yes, counts</text>
<text class="ts" x="240.0" y="73.5" text-anchor="middle">as level 2</text>
<line x1="12" y1="107.0" x2="52" y2="107.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="107.0" x2="52" y2="107.0" stroke="#28702c" stroke-width="3.5"/><circle cx="32.0" cy="107.0" r="7" fill="#28702c" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="112.0" text-anchor="start">1 Green</text>
<rect class="bxa" x="170" y="92" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="112.5" text-anchor="middle">Yes</text>
<line x1="12" y1="156.0" x2="52" y2="156.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="156.0" x2="52" y2="156.0" stroke="#1565c0" stroke-width="3.5"/><rect x="25.75" y="149.75" width="12.5" height="12.5" fill="#1565c0" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="161.0" text-anchor="start">2 Blue</text>
<rect class="bxa" x="170" y="128" width="140" height="56" rx="6"/>
<text class="tb" x="240.0" y="151.5" text-anchor="middle">Yes, the</text>
<text class="ts" x="240.0" y="171.5" text-anchor="middle">default limit</text>
<line x1="12" y1="218.0" x2="52" y2="218.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="218.0" x2="52" y2="218.0" stroke="#1c1917" stroke-width="3.5"/><polygon points="32.0,210.0 40.0,218.0 32.0,226.0 24.0,218.0" fill="#1c1917" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="223.0" text-anchor="start">3 Black</text>
<rect class="bxa" x="170" y="190" width="140" height="56" rx="6"/>
<text class="tb" x="240.0" y="213.5" text-anchor="middle">If you</text>
<text class="ts" x="240.0" y="233.5" text-anchor="middle">allow 3</text>
<line x1="12" y1="280.0" x2="52" y2="280.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="280.0" x2="52" y2="280.0" stroke="#c62828" stroke-width="3.5"/><polygon points="25.0,272.0 33.0,280.0 25.0,288.0 17.0,280.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="39.0,272.0 47.0,280.0 39.0,288.0 31.0,280.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="25.0,272.0 33.0,280.0 25.0,288.0 17.0,280.0" fill="#c62828"/><polygon points="39.0,272.0 47.0,280.0 39.0,288.0 31.0,280.0" fill="#c62828"/>
<text class="t" x="62" y="285.0" text-anchor="start">4 Red</text>
<rect class="bxa" x="170" y="252" width="140" height="56" rx="6"/>
<text class="tb" x="240.0" y="275.5" text-anchor="middle">If you</text>
<text class="ts" x="240.0" y="295.5" text-anchor="middle">allow 4</text>
<text class="t" x="12" y="332.0" text-anchor="start">Closed to bikes</text>
<text class="ts" x="12" y="350.0" text-anchor="start">or unclear access</text>
<rect class="bx" x="170" y="314" width="140" height="42" rx="6"/>
<text class="tb" x="240.0" y="340.5" text-anchor="middle">No</text>
<text class="tb" x="10" y="396" text-anchor="start">Gravel</text>
<line x1="12" y1="421.0" x2="52" y2="421.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="421.0" x2="52" y2="421.0" stroke="#7a5536" stroke-width="3.5"/><circle cx="32.0" cy="421.0" r="5" fill="none" stroke="#ffffff" stroke-width="6.5"/><circle cx="32.0" cy="421.0" r="5" fill="none" stroke="#7a5536" stroke-width="2.5"/>
<text class="t" x="62" y="426.0" text-anchor="start">Unrated</text>
<rect class="bxa" x="170" y="406" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="426.5" text-anchor="middle">Yes</text>
<line x1="12" y1="457.0" x2="52" y2="457.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="457.0" x2="52" y2="457.0" stroke="#28702c" stroke-width="3.5"/><circle cx="32.0" cy="457.0" r="7" fill="#28702c" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="462.0" text-anchor="start">1 Green</text>
<rect class="bxa" x="170" y="442" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="462.5" text-anchor="middle">Yes</text>
<line x1="12" y1="493.0" x2="52" y2="493.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="493.0" x2="52" y2="493.0" stroke="#1565c0" stroke-width="3.5"/><rect x="25.75" y="486.75" width="12.5" height="12.5" fill="#1565c0" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="498.0" text-anchor="start">2 Blue</text>
<rect class="bx" x="170" y="478" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="498.5" text-anchor="middle">No</text>
<line x1="12" y1="529.0" x2="52" y2="529.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="529.0" x2="52" y2="529.0" stroke="#1c1917" stroke-width="3.5"/><polygon points="32.0,521.0 40.0,529.0 32.0,537.0 24.0,529.0" fill="#1c1917" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="534.0" text-anchor="start">3 Black</text>
<rect class="bx" x="170" y="514" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="534.5" text-anchor="middle">No</text>
<line x1="12" y1="565.0" x2="52" y2="565.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="565.0" x2="52" y2="565.0" stroke="#c62828" stroke-width="3.5"/><polygon points="25.0,557.0 33.0,565.0 25.0,573.0 17.0,565.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="39.0,557.0 47.0,565.0 39.0,573.0 31.0,565.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="25.0,557.0 33.0,565.0 25.0,573.0 17.0,565.0" fill="#c62828"/><polygon points="39.0,557.0 47.0,565.0 39.0,573.0 31.0,565.0" fill="#c62828"/>
<text class="t" x="62" y="570.0" text-anchor="start">4 Red</text>
<rect class="bx" x="170" y="550" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="570.5" text-anchor="middle">No</text>
<text class="t" x="12" y="604.0" text-anchor="start">Closed to bikes</text>
<text class="ts" x="12" y="622.0" text-anchor="start">or unclear access</text>
<rect class="bx" x="170" y="586" width="140" height="42" rx="6"/>
<text class="tb" x="240.0" y="612.5" text-anchor="middle">No</text>
<text class="tb" x="10" y="668" text-anchor="start">Mountain Goat</text>
<line x1="12" y1="693.0" x2="52" y2="693.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="693.0" x2="52" y2="693.0" stroke="#7a5536" stroke-width="3.5"/><circle cx="32.0" cy="693.0" r="5" fill="none" stroke="#ffffff" stroke-width="6.5"/><circle cx="32.0" cy="693.0" r="5" fill="none" stroke="#7a5536" stroke-width="2.5"/>
<text class="t" x="62" y="698.0" text-anchor="start">Unrated</text>
<rect class="bxa" x="170" y="678" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="698.5" text-anchor="middle">Yes</text>
<line x1="12" y1="729.0" x2="52" y2="729.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="729.0" x2="52" y2="729.0" stroke="#28702c" stroke-width="3.5"/><circle cx="32.0" cy="729.0" r="7" fill="#28702c" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="734.0" text-anchor="start">1 Green</text>
<rect class="bxa" x="170" y="714" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="734.5" text-anchor="middle">Yes</text>
<line x1="12" y1="765.0" x2="52" y2="765.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="765.0" x2="52" y2="765.0" stroke="#1565c0" stroke-width="3.5"/><rect x="25.75" y="758.75" width="12.5" height="12.5" fill="#1565c0" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="770.0" text-anchor="start">2 Blue</text>
<rect class="bx" x="170" y="750" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="770.5" text-anchor="middle">No</text>
<line x1="12" y1="801.0" x2="52" y2="801.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="801.0" x2="52" y2="801.0" stroke="#1c1917" stroke-width="3.5"/><polygon points="32.0,793.0 40.0,801.0 32.0,809.0 24.0,801.0" fill="#1c1917" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="806.0" text-anchor="start">3 Black</text>
<rect class="bx" x="170" y="786" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="806.5" text-anchor="middle">No</text>
<line x1="12" y1="837.0" x2="52" y2="837.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="837.0" x2="52" y2="837.0" stroke="#c62828" stroke-width="3.5"/><polygon points="25.0,829.0 33.0,837.0 25.0,845.0 17.0,837.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="39.0,829.0 47.0,837.0 39.0,845.0 31.0,837.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="25.0,829.0 33.0,837.0 25.0,845.0 17.0,837.0" fill="#c62828"/><polygon points="39.0,829.0 47.0,837.0 39.0,845.0 31.0,837.0" fill="#c62828"/>
<text class="t" x="62" y="842.0" text-anchor="start">4 Red</text>
<rect class="bx" x="170" y="822" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="842.5" text-anchor="middle">No</text>
<text class="t" x="12" y="876.0" text-anchor="start">Closed to bikes</text>
<text class="ts" x="12" y="894.0" text-anchor="start">or unclear access</text>
<rect class="bx" x="170" y="858" width="140" height="42" rx="6"/>
<text class="tb" x="240.0" y="884.5" text-anchor="middle">No</text>
<text class="tb" x="10" y="940" text-anchor="start">Surface MTB choices</text>
<line x1="12" y1="965.0" x2="52" y2="965.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="965.0" x2="52" y2="965.0" stroke="#7a5536" stroke-width="3.5"/><circle cx="32.0" cy="965.0" r="5" fill="none" stroke="#ffffff" stroke-width="6.5"/><circle cx="32.0" cy="965.0" r="5" fill="none" stroke="#7a5536" stroke-width="2.5"/>
<text class="t" x="62" y="970.0" text-anchor="start">Unrated</text>
<rect class="bxa" x="170" y="950" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="970.5" text-anchor="middle">Yes</text>
<line x1="12" y1="1001.0" x2="52" y2="1001.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="1001.0" x2="52" y2="1001.0" stroke="#28702c" stroke-width="3.5"/><circle cx="32.0" cy="1001.0" r="7" fill="#28702c" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="1006.0" text-anchor="start">1 Green</text>
<rect class="bxa" x="170" y="986" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="1006.5" text-anchor="middle">Yes</text>
<line x1="12" y1="1037.0" x2="52" y2="1037.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="1037.0" x2="52" y2="1037.0" stroke="#1565c0" stroke-width="3.5"/><rect x="25.75" y="1030.75" width="12.5" height="12.5" fill="#1565c0" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="1042.0" text-anchor="start">2 Blue</text>
<rect class="bx" x="170" y="1022" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="1042.5" text-anchor="middle">With level 2+</text>
<line x1="12" y1="1073.0" x2="52" y2="1073.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="1073.0" x2="52" y2="1073.0" stroke="#1c1917" stroke-width="3.5"/><polygon points="32.0,1065.0 40.0,1073.0 32.0,1081.0 24.0,1073.0" fill="#1c1917" stroke="#ffffff" stroke-width="4" paint-order="stroke"/>
<text class="t" x="62" y="1078.0" text-anchor="start">3 Black</text>
<rect class="bx" x="170" y="1058" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="1078.5" text-anchor="middle">With level 3+</text>
<line x1="12" y1="1109.0" x2="52" y2="1109.0" stroke="#ffffff" stroke-width="7" stroke-linecap="butt"/><line x1="12" y1="1109.0" x2="52" y2="1109.0" stroke="#c62828" stroke-width="3.5"/><polygon points="25.0,1101.0 33.0,1109.0 25.0,1117.0 17.0,1109.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="39.0,1101.0 47.0,1109.0 39.0,1117.0 31.0,1109.0" fill="#ffffff" stroke="#ffffff" stroke-width="4" paint-order="stroke"/><polygon points="25.0,1101.0 33.0,1109.0 25.0,1117.0 17.0,1109.0" fill="#c62828"/><polygon points="39.0,1101.0 47.0,1109.0 39.0,1117.0 31.0,1109.0" fill="#c62828"/>
<text class="t" x="62" y="1114.0" text-anchor="start">4 Red</text>
<rect class="bx" x="170" y="1094" width="140" height="30" rx="6"/>
<text class="tb" x="240.0" y="1114.5" text-anchor="middle">With level 4</text>
<text class="t" x="12" y="1148.0" text-anchor="start">Closed to bikes</text>
<text class="ts" x="12" y="1166.0" text-anchor="start">or unclear access</text>
<rect class="bx" x="170" y="1130" width="140" height="42" rx="6"/>
<text class="tb" x="240.0" y="1156.5" text-anchor="middle">No</text>
<text class="tb" x="10" y="1212" text-anchor="start">Every other ride type</text>
<rect class="bxa" x="10" y="1222" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="1244.5" text-anchor="middle">Unrated: to a point on it</text>
<text class="ts" x="160.0" y="1264.5" text-anchor="middle">Rated: no, at every level</text>
<text class="ts" x="10" y="1302" text-anchor="start">Unrated and Green: off-road ride types</text>
<text class="ts" x="10" y="1321" text-anchor="start">and Easy MTB trails. Blue, Black, Red:</text>
<text class="ts" x="10" y="1340" text-anchor="start">Mountain Bike, or Surface's MTB levels.</text>
</svg>
</div>
<figcaption>Each level has its own color and its own trail sign along the line, so color is never the only cue. A rating comes from OpenStreetMap's mtb:scale {c("osm_mtb_scale")} or IMBA rating {c("osm_mtb_imba")}, whichever is harder. Surface's MTB choices are on Everyday, Trailmaxxing, Group Ride, Direct, Cargo, Calm and Tandem: Easy MTB trails opens unrated and Green trails, and MTB trails up to Level 2, 3 or 4 every trail up to that level. {c("rm_mtb_plan")}</figcaption>
</figure>
<p>Some trails stay closed to every ride type:</p>
<ul>
<li>trails signed no bicycles, private trails, hiking-only trails and park paths closed to bikes;</li>
<li>dirt paths with no rating and no sign that bikes may use them. When it is unclear whether bikes
are allowed, RouteMaker treats the way as closed.</li>
<li>unpaved trails and ways in a National Park Service park that the park does not designate for bikes (see
<a href="/about/routing.html#nps-bikes">Routing</a>);</li>
<li>{next_map("0.50.0", "from the next map update, trails", "trails")} and tracks mostly inside a federal wilderness (see
<a href="/about/routing.html#wilderness-bikes">Routing</a>).</li>
</ul>
<p>A path open to bikes with nothing mapped about its surface, smoothness, grade, width or difficulty,
inside a park or nature reserve or on a hiking route, is an unrated mountain-bike trail, not a calm path: open to
Mountain Bike, Gravel, Mountain Goat and Easy MTB trails, and off the other ride types. Such paths are most often
narrow dirt trails. In a National Park Service park such a path is closed to every ride type instead, unless the park
designates it for bikes (above).</p>
<p>Gravel and Mountain Goat also skip a Green trail mapped as closed when wet. "Keep to roads, not
trails" takes any ride type off trails. The mountain-bike trail layer draws only trails a bike may
use, and names them along the line from zoom 15. Major trails are named along the line from
zoom 10, and from zoom 15 every other path too. {next_map("0.46.0", "From the next map update, trail names show in their blaze color, directions and cue sheets show the blaze beside the name, and unnamed blazed ways show as Unnamed Trail, Path or Road.", "Trail names show in their blaze color, directions and cue sheets show the blaze beside the name, and unnamed blazed ways show as Unnamed Trail, Path or Road.")}</p>

<h3 id="dirt-default">A dirt trail on other ride types</h3>
<p>Everyday and the other ride types that skip dirt trails never plan onto one by themselves. But a stop, via point or end you put on a dirt trail is routed to along it, and along the dirt
trails joined to it. Starting on one is not enough, as whether it is rideable depends on the weather.
Once you are riding a dirt trail, or your route takes you onto one, every re-route on that ride may
use any dirt trail.
Pressing Go round on a dirt trail during a ride keeps that ride's re-routes off dirt trails, even
to a stop on one, until you plan again; a road that only crosses a dirt trail does not count. Rated singletrack (Green and up) stays closed to
them. This is not on Road Bike or Mass Ride, or with "Keep to roads, not trails" on.</p>

<h3 id="easy-mtb">Easy MTB trails</h3>
<p>On Everyday, Trailmaxxing, Group Ride, Direct, Cargo, Calm and Tandem,
<strong>Easy MTB trails</strong>, a choice of Ride settings' Surface (Paved and gravel at
first), opens
mountain-bike trails rated Green (0 or 1) and unrated ones. The route is planned on Gravel's map with the ride
type's own costs, and timed at no more than 6.2 mph [10 km/h] on those trails, as Mountain Bike times them. A
harder trail is kept out; where a route cannot avoid one, Plan says so. <strong>MTB trails up to Level 2, 3 or
4</strong> plans on Mountain Bike's map instead and keeps out trails above that level. Links, saved routes and AI assistants
keep the choice, and "Keep to roads, not trails" overrides it. With electric assist the route is planned on the
e-bike map, where no mountain-bike trail is open, so Easy MTB trails are not used and Plan says so.</p>

"""

TAP = f"""<h2 id="tap">Tapping a trail</h2><p>Tap a trail to see what it is like: its surface, its difficulty and what that is based on, an
elevation profile, and which ride types may use it. Trails show with Layers, Choose layers,
Trails and terrain, Mountain-bike trails.</p><figure id="fig-tap" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 770 240" role="img" aria-labelledby="fig-tap-t fig-tap-d" focusable="false" style="min-width:554px">
<title id="fig-tap-t">What a tap on a mountain-bike trail shows</title>
<desc id="fig-tap-d">Tapping a trail opens a panel with three parts: what the trail is like (its surface, smoothness, width and how easy it is to follow), an elevation profile of the section (length, height up and down, steepest grade), and who can ride it (its rating, or Not rated). If your ride type uses the trail, a Route through this trail button adds a via point on it. The panel shows no traffic stress.</desc>
<defs><marker id="ah-tap" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="50" width="150" height="64" rx="6"/>
<text class="tb" x="85.0" y="78.5" text-anchor="middle">Tap a trail</text>
<text class="ts" x="85.0" y="94.5" text-anchor="middle">on the map</text>
<rect class="bxa" x="220" y="6" width="250" height="56" rx="6"/>
<text class="tb" x="345.0" y="30.5" text-anchor="middle">What it is like</text>
<text class="ts" x="345.0" y="46.5" text-anchor="middle">surface, smoothness, width, visibility</text>
<rect class="bxa" x="220" y="74" width="250" height="56" rx="6"/>
<text class="tb" x="345.0" y="98.5" text-anchor="middle">Elevation profile</text>
<text class="ts" x="345.0" y="114.5" text-anchor="middle">length, up, down, steepest grade</text>
<rect class="bxa" x="220" y="142" width="250" height="56" rx="6"/>
<text class="tb" x="345.0" y="166.5" text-anchor="middle">Who can ride it</text>
<text class="ts" x="345.0" y="182.5" text-anchor="middle">its rating, or Not rated</text>
<rect class="bx" x="530" y="74" width="230" height="56" rx="6"/>
<text class="tb" x="645.0" y="98.5" text-anchor="middle">Route through this trail</text>
<text class="ts" x="645.0" y="114.5" text-anchor="middle">if your ride type uses it</text>
<path class="ar" d="M160,70 L218,34" marker-end="url(#ah-tap)"/>
<path class="ar" d="M160,82 L218,102" marker-end="url(#ah-tap)"/>
<path class="ar" d="M160,94 L218,170" marker-end="url(#ah-tap)"/>
<path class="ar" d="M470,102 L528,102" marker-end="url(#ah-tap)"/>
<text class="ts" x="385" y="226" text-anchor="middle">No traffic stress lines: a trail has no traffic to rate.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 430" role="img" aria-labelledby="fig-tap-n-t fig-tap-n-d" focusable="false">
<title id="fig-tap-n-t">What a tap on a mountain-bike trail shows</title>
<desc id="fig-tap-n-d">Tapping a trail opens a panel with three parts: what the trail is like (its surface, smoothness, width and how easy it is to follow), an elevation profile of the section (length, height up and down, steepest grade), and who can ride it (its rating, or Not rated). If your ride type uses the trail, a Route through this trail button adds a via point on it. The panel shows no traffic stress.</desc>
<defs><marker id="ah-tap-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="8" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="30.5" text-anchor="middle">Tap a trail</text>
<text class="ts" x="160.0" y="50.5" text-anchor="middle">on the map</text>
<rect class="bxa" x="40" y="80" width="270" height="70" rx="6"/>
<text class="tb" x="175.0" y="100.5" text-anchor="middle">What it is like</text>
<text class="ts" x="175.0" y="120.5" text-anchor="middle">surface, smoothness,</text>
<text class="ts" x="175.0" y="140.5" text-anchor="middle">width, visibility</text>
<path class="ar" d="M22,115.0 L38,115.0" marker-end="url(#ah-tap-n)"/>
<rect class="bxa" x="40" y="162" width="270" height="70" rx="6"/>
<text class="tb" x="175.0" y="182.5" text-anchor="middle">Elevation profile</text>
<text class="ts" x="175.0" y="202.5" text-anchor="middle">length, up, down,</text>
<text class="ts" x="175.0" y="222.5" text-anchor="middle">steepest grade</text>
<path class="ar" d="M22,197.0 L38,197.0" marker-end="url(#ah-tap-n)"/>
<rect class="bxa" x="40" y="244" width="270" height="50" rx="6"/>
<text class="tb" x="175.0" y="264.5" text-anchor="middle">Who can ride it</text>
<text class="ts" x="175.0" y="284.5" text-anchor="middle">its rating, or Not rated</text>
<path class="ar" d="M22,269.0 L38,269.0" marker-end="url(#ah-tap-n)"/>
<path class="ar" d="M22,62 L22,269.0"/>
<path class="ar" d="M175,294 L175,318" marker-end="url(#ah-tap-n)"/>
<rect class="bx" x="40" y="322" width="270" height="54" rx="6"/>
<text class="tb" x="175.0" y="344.5" text-anchor="middle">Route through this trail</text>
<text class="ts" x="175.0" y="364.5" text-anchor="middle">if your ride type uses it</text>
<text class="ts" x="10" y="402" text-anchor="start">No traffic stress lines: a trail has no</text>
<text class="ts" x="10" y="421" text-anchor="start">traffic to rate.</text>
</svg>
</div>
<figcaption>A detail the trail's mappers did not record is left out, never guessed {c("osm_trail_keys")}.</figcaption>
</figure>
<h3>When trails show</h3>
<p>Trails show from zoom 12; farther out, each trail area has a badge (park name, miles, a bar by difficulty):
tap it to zoom in. In the Mountain Bike ride type they show at every zoom: below zoom 12 each is one thin solid
line in its level's color (Not rated in dark brown), with no white edge or trail signs. While they show, a small
key under the zoom buttons lists each look: Unrated, 1 Green, 2 Blue, 3 Black and 4 Red. The key is not shown in
Go; the Layers sheet has it there.</p>
<h3>What the panel shows</h3>


<ul>
<li><strong>What it is like:</strong> the surface as mapped (dirt, rock, gravel), smoothness, width,
how easy the trail is to follow, its climbing rating and its hiking scale, where mapped {c("osm_trail_keys")}.</li>
<li><strong>Difficulty:</strong> its level and the scale that set it, such as "S2", "IMBA 2", "S2 and IMBA 2
(rated on both scales)" or "IMBA 3 (also rated S2, easier)", or "Not rated: no difficulty is mapped for this trail."</li>
<li><strong>Elevation profile:</strong> heights every 98 ft [30 m] along this section (further
apart on a long one), from USGS elevation data {c("usgs_3dep")}. It gives the length, the height gained and lost, and the steepest grade.
Each end is marked, on the map and on the chart, by a round marker with its compass point in it (N ... S); a
loop's ends stay plain dots. The profile reads from north to south, or from west to east, whichever way the trail
mostly runs, and a screen reader hears it, such as "Runs north to south." A one-way trail's profile runs the way it
is ridden instead, even south to north or east to west, and says so, such as "One way: ridden south to north."; its
panel has a One way line saying to ride it as the chart runs, left to right. A climb's profile still reads bottom to
top.</li>
<li><strong>With a mouse,</strong> hovering a trail or a climb shows a small card, as a Metro station does:
the trail's name, its difficulty and what that is based on, or the climb's length, gain and grade, with
its elevation profile. A click opens the full panel.</li>
<li><strong>Route through this trail:</strong> adds a via point on the trail. It is offered only when
your ride type uses the trail. Otherwise the panel says which ride types do.</li>
<li><strong>No traffic stress:</strong> a trail has no traffic, so its panel has no stress level and
no way to suggest one.</li>
<li>Where MORE has a page for the trail system, the panel links to it {c("more")}. Elsewhere, the panel links to the trail's land manager instead, such as CREW Land &amp; Water Trust,
Florida State Parks or Virginia State Parks. A trail is placed by its name or by the park or forest it lies in; one outside them all has no
link.</li>
</ul>


"""

CLIMBS = f"""<h2 id="climbs">The Climbs layer</h2>
<p>The Climbs layer marks every categorized climb a bike may ride, with a symbol at its top. The number
is its category, from 5 (smallest) to 1, then HC (the biggest). The shape shows how steep it is, and the color what
it is ridden on. Mountain Goat turns the layer on and uses the same climbs.</p>
<figure id="fig-climbs" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 276" role="img" aria-labelledby="fig-climbs-t fig-climbs-d" focusable="false" style="min-width:576px">
<title id="fig-climbs-t">How the Climbs layer draws a climb</title>
<desc id="fig-climbs-d">Each climb has a marker at its summit with its category number inside. The marker&#x27;s shape is its average grade: a circle under 4%, a square from 4 to 7.9%, a diamond for 8% or more, so a diamond means steep. The marker&#x27;s color is what most of the climb is ridden on: dark pink for a road, teal for a paved path with no traffic, brown for gravel or dirt, purple for a mountain-bike trail.</desc>
<defs><marker id="ah-climbs" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="20" y="24" text-anchor="start">Shape: the climb&#x27;s average grade</text>
<circle cx="50" cy="66" r="15" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><circle cx="50" cy="66" r="16.6" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="50" y="70.5" text-anchor="middle">4</text>
<text class="t" x="78" y="71" text-anchor="start">Gentle: under 4%</text>
<rect x="287.1" y="53.1" width="25.8" height="25.8" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><rect x="285.5" y="51.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="300" y="70.5" text-anchor="middle">3</text>
<text class="t" x="328" y="71" text-anchor="start">Moderate: 4 to 7.9%</text>
<polygon points="550,48.3 567.7,66 550,83.7 532.3,66" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><text class="tw" x="550" y="70.5" text-anchor="middle">2</text>
<text class="t" x="578" y="71" text-anchor="start">Steep: 8% or more</text>
<text class="tb" x="20" y="124" text-anchor="start">Color: what most of the climb is ridden on</text>
<rect x="37.1" y="151.1" width="25.8" height="25.8" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><rect x="35.5" y="149.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="50" y="168.5" text-anchor="middle">4</text>
<text class="t" x="78" y="169" text-anchor="start">Road</text>
<rect x="417.1" y="151.1" width="25.8" height="25.8" fill="#0f766e" stroke="#ffffff" stroke-width="2.5"/><rect x="415.5" y="149.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="430" y="168.5" text-anchor="middle">4</text>
<text class="t" x="458" y="169" text-anchor="start">Paved path, no traffic</text>
<rect x="37.1" y="201.1" width="25.8" height="25.8" fill="#8a4b08" stroke="#ffffff" stroke-width="2.5"/><rect x="35.5" y="199.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="50" y="218.5" text-anchor="middle">4</text>
<text class="t" x="78" y="219" text-anchor="start">Gravel or dirt</text>
<rect x="417.1" y="201.1" width="25.8" height="25.8" fill="#5b21b6" stroke="#ffffff" stroke-width="2.5"/><rect x="415.5" y="199.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="430" y="218.5" text-anchor="middle">4</text>
<text class="t" x="458" y="219" text-anchor="start">Mountain-bike trail</text>
<text class="ts" x="20" y="262" text-anchor="start">The number is the climb&#x27;s category: 5 (smallest) to 1, then HC.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 458" role="img" aria-labelledby="fig-climbs-n-t fig-climbs-n-d" focusable="false">
<title id="fig-climbs-n-t">How the Climbs layer draws a climb</title>
<desc id="fig-climbs-n-d">Each climb has a marker at its summit with its category number inside. The marker&#x27;s shape is its average grade: a circle under 4%, a square from 4 to 7.9%, a diamond for 8% or more, so a diamond means steep. The marker&#x27;s color is what most of the climb is ridden on: dark pink for a road, teal for a paved path with no traffic, brown for gravel or dirt, purple for a mountain-bike trail.</desc>
<defs><marker id="ah-climbs-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="22" text-anchor="start">Shape: the climb&#x27;s average grade</text>
<circle cx="34" cy="58" r="15" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><circle cx="34" cy="58" r="16.6" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="34" y="62.5" text-anchor="middle">4</text>
<text class="t" x="64" y="63" text-anchor="start">Gentle: under 4%</text>
<rect x="21.1" y="89.1" width="25.8" height="25.8" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><rect x="19.5" y="87.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="34" y="106.5" text-anchor="middle">3</text>
<text class="t" x="64" y="107" text-anchor="start">Moderate: 4 to 7.9%</text>
<polygon points="34,128.3 51.7,146 34,163.7 16.3,146" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><text class="tw" x="34" y="150.5" text-anchor="middle">2</text>
<text class="t" x="64" y="151" text-anchor="start">Steep: 8% or more</text>
<text class="tb" x="10" y="194" text-anchor="start">Color: what most of the climb</text>
<text class="tb" x="10" y="214" text-anchor="start">is ridden on</text>
<rect x="21.1" y="237.1" width="25.8" height="25.8" fill="#9d174d" stroke="#ffffff" stroke-width="2.5"/><rect x="19.5" y="235.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="34" y="254.5" text-anchor="middle">4</text>
<text class="t" x="64" y="255" text-anchor="start">Road</text>
<rect x="21.1" y="281.1" width="25.8" height="25.8" fill="#0f766e" stroke="#ffffff" stroke-width="2.5"/><rect x="19.5" y="279.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="34" y="298.5" text-anchor="middle">4</text>
<text class="t" x="64" y="299" text-anchor="start">Paved path, no traffic</text>
<rect x="21.1" y="325.1" width="25.8" height="25.8" fill="#8a4b08" stroke="#ffffff" stroke-width="2.5"/><rect x="19.5" y="323.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="34" y="342.5" text-anchor="middle">4</text>
<text class="t" x="64" y="343" text-anchor="start">Gravel or dirt</text>
<rect x="21.1" y="369.1" width="25.8" height="25.8" fill="#5b21b6" stroke="#ffffff" stroke-width="2.5"/><rect x="19.5" y="367.5" width="29.0" height="29.0" fill="none" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="34" y="386.5" text-anchor="middle">4</text>
<text class="t" x="64" y="387" text-anchor="start">Mountain-bike trail</text>
<text class="ts" x="10" y="428" text-anchor="start">The number is the climb&#x27;s category:</text>
<text class="ts" x="10" y="447" text-anchor="start">5 (smallest) to 1, then HC.</text>
</svg>
</div>
<figcaption>The climb card and the list of climbs on your route say the surface and the steepness in words too. {c("strava_climbs", "rm_mtb_plan")}</figcaption>
</figure>
<h3 id="climb-symbols">The symbols in detail</h3>
<ul>
<li><strong>Number:</strong> the category. 5 is a short rise you notice; 3 is a real mountain climb
for this region.</li>
<li><strong>Circle, square or diamond:</strong> the average grade over the whole climb. A circle is gentle (under 4%), a square moderate (4% to 7.9%) and a diamond steep (8% or more). A long gentle
climb and a short steep one can share a category, so the shape tells them apart.</li>
<li><strong>Color by surface:</strong> what more than half the climb is ridden on. A mountain-bike
trail is checked first, then gravel or dirt, then a paved path with no traffic. Anything else is a
road. The color says what bike suits it; it never changes the category.</li>
<li><strong>The dashed line</strong> from zoom 12 is the climb itself, from its start to the top, in
the same color.</li>
<li><strong>Zoomed out:</strong> HC climbs show from zoom 7, the widest. Each smaller category starts
one zoom further in, to Category 5 at 12.</li>
</ul>
<h3 id="climb-names">How a climb is named</h3>
<p>Each climb is named from OpenStreetMap {c("osm_name_keys")}: by its
roads and, where it has one, the named hill or gap it climbs.</p>
<ul>
<li><strong>Roads:</strong> any named road (or route number, such as MD 77) that carries at least a
quarter of the climb, in the order you ride them, at most two: "Snider Lane", "Hoover Hollow Road and
Pinnacle Road".</li>
<li><strong>The hill:</strong> a named gap, peak, hill or ridge the climb runs up, when its top is near
the climb and the climb gets at least half way up to it. A gap wins over a peak, and a peak over a
ridge.</li>
<li><strong>Put together:</strong> "Park Central Road up Catoctin Mountain", or "Gapland Road to Crampton
Gap" for a gap. The hill is left off when the road's name already says it.</li>
<li><strong>Without a road name:</strong> "Sugarloaf Mountain climb", else "Climb near Catoctin Furnace" for
the nearest town within 3 mi [5 km], else just its category, such as "Category 4 climb".</li>
</ul>
<h3 id="climb-counts">How many there are, with examples</h3>
<p>The climbs data built on December 25, 2026 has 56,615 climbs. Southwest Florida has none: nothing there is long or
steep enough for Category 5. Most are small: two in three are Category 5. Nine reach
Category 1, in the mountains of Virginia and West Virginia, and one is HC. Climbs on ways the National Park Service's bike rule closes (see
<a href="/about/routing.html#nps-bikes">Routing</a>), such as fire roads in Shenandoah, are not in the list.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Climbs by category, with an example of each">
<table>
<caption>Climbs by category, with an example of each</caption>
<thead><tr><th scope="col">Category</th><th scope="col" class="num">Climbs</th><th scope="col">Example</th></tr></thead>
<tbody>
<tr><th scope="row">HC</th><td class="num">1</td><td>Blue Ridge Parkway up Apple Orchard Mountain, Virginia: 12.5 mi [20.1 km] at 5.0%, 3,297 ft [1,005 m]</td></tr>
<tr><th scope="row">1</th><td class="num">9</td><td>Smith Creek Road and Robs Road up Kile Knob, Pendleton County, WV:
8.7 mi [14.1 km] at 5.6%, 2,589 ft [789 m]; Maple Springs Trail up
Dundore Mountain, Virginia, unpaved: 4.8 mi [7.7 km] at 8.8%, 2,224 ft [678 m]</td></tr>
<tr><th scope="row">2</th><td class="num">542</td><td>Taylor Mountain Road, Blue Ridge: 2.40 mi [3.86 km] at 12.1%, 1,532 ft [467 m]; from Thurmont up Catoctin Mountain: 7.5 mi [12.1 km] at 3.0%, 1,207 ft [368 m] gained</td></tr>
<tr><th scope="row">3</th><td class="num">3,502</td><td>Middlepoint Road, Catoctin Mountain: 1.45 mi [2.34 km] at 9.9%, 758 ft [231 m]; Morgans Mill Road up the Blue Ridge, Loudoun County, a gravel climb: 2.46 mi [3.96 km] at 7.6%, 988 ft [301 m]</td></tr>
<tr><th scope="row">4</th><td class="num">15,437</td><td>Ilchester Road out of the Patapsco valley: 1.08 mi [1.74 km] at 6.8%, 390 ft [119 m]; Porter Street NW out of Rock Creek, DC: 1.23 mi [1.98 km] at 5.0%, 322 ft [98 m]</td></tr>
<tr><th scope="row">5</th><td class="num">37,124</td><td>Most climbs out of Rock Creek Park in DC: typically 0.5 to 1.3 mi [0.8 to 2.1 km], gaining 130 to 260 ft [40 to 80 m]</td></tr>
</tbody>
</table>
</div>
<p>Around DC and Baltimore, the Category 2 and 3 climbs are in the mountains west of Frederick,
such as the 7.5 mi [12.1 km] climb from Thurmont, gaining 1,207 ft [368 m] at 3.0%, and along the Blue
Ridge. In and around DC there are about 150 climbs,
nearly all Category 5, many of them short climbs out of Rock Creek Park.</p>
<h3>How a climb is found</h3>
<ul>
<li><strong>Heights:</strong> every way is sampled every 98 ft [30 m] on USGS 1 arc-second elevation
data {c("usgs_3dep")}. Each way is read in both directions, and a climb against a one-way street is
dropped.</li>
<li><strong>Breaks, not tops:</strong> a short dip or a flat stretch does not end a climb. A dip ends
it only past a fifth of the height gained so far (at least 33 ft [10 m], at most 165 ft [50 m]). A
flat or downhill stretch ends it only past a quarter of the length so far (at least 0.25 mi [400 m],
at most 1 mi [1.6 km]).</li>
<li><strong>Gentle ends trimmed:</strong> a near-flat approach is cut off, so a short wall after a long
flat is listed as the wall.</li>
<li><strong>Minimums:</strong> at least 0.31 mi [500 m] long, as Garmin's ClimbPro {c("strava_climbs")}, and at least 1% on average (owner's choice; Garmin's minimum grade is 3%), so rail trails can count.</li>
</ul>
<h3>How a climb is rated</h3>
<p>Climb categories come from bike racing. The Tour de France ranks the climbs on each stage,
from Category 4, the smallest, to Category 1, and above those "hors catégorie" (HC), French for beyond
category {c("tdf_mountains")}. Race organizers choose each climb's category by judgment. Strava and Garmin turned
the idea into a formula, so that any climb anywhere can be categorized the same way, and RouteMaker
uses their formula.</p>
<p>A climb's score is its length in meters times its average grade in percent. This is the scale
Strava and Garmin use; RouteMaker adds a Category 5 {c("strava_climbs")}. Length times grade comes to 100
times the height gained in meters, so the category depends on the net gain. A climb scoring under
4,000 is not a climb. For example, a climb of 1 mi [1.6 km] at 5% scores about 8,050: Category 4.</p>
<figure id="fig-cats" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 840 142" role="img" aria-labelledby="fig-cats-t fig-cats-d" focusable="false" style="min-width:600px">
<title id="fig-cats-t">Climb categories by score, drawn to scale</title>
<desc id="fig-cats-d">A bar from a score of 0 to 90,000, drawn to scale. Under 4,000 is not a climb. Category 5 runs from 4,000 to 8,000 (131 to 262 feet gained), Category 4 from 8,000 to 16,000 (to 525 feet), Category 3 from 16,000 to 32,000 (to 1,050 feet), Category 2 from 32,000 to 64,000 (to 2,100 feet), Category 1 from 64,000 to 80,000 (to 2,625 feet), and Hors Categorie above 80,000.</desc>
<defs><marker id="ah-cats" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect x="40.0" y="40" width="33.8" height="44" fill="none" stroke="#1c1917" stroke-width="0.8" stroke-dasharray="3 3"/>
<rect x="73.8" y="40" width="33.8" height="44" fill="#e7e5e4" stroke="#1c1917" stroke-width="0.8"/>
<text class="tk" x="90.7" y="67" text-anchor="middle">5</text>
<rect x="107.6" y="40" width="67.6" height="44" fill="#d6d3d1" stroke="#1c1917" stroke-width="0.8"/>
<text class="tk" x="141.3" y="67" text-anchor="middle">Cat 4</text>
<rect x="175.1" y="40" width="135.1" height="44" fill="#a8a29e" stroke="#1c1917" stroke-width="0.8"/>
<text class="tk" x="242.7" y="67" text-anchor="middle">Cat 3</text>
<rect x="310.2" y="40" width="270.2" height="44" fill="#78716c" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="445.3" y="67" text-anchor="middle">Cat 2</text>
<rect x="580.4" y="40" width="135.1" height="44" fill="#57534e" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="648.0" y="67" text-anchor="middle">Cat 1</text>
<rect x="715.6" y="40" width="84.4" height="44" fill="#292524" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="757.8" y="67" text-anchor="middle">HC</text>
<line class="axis" x1="73.8" y1="84" x2="73.8" y2="92"/>
<line class="axis" x1="73.8" y1="32" x2="73.8" y2="40"/>
<text class="ts" x="71.77777777777777" y="106" text-anchor="end">4,000</text>
<text class="ts" x="71.77777777777777" y="26" text-anchor="end">131 ft</text>
<line class="axis" x1="107.6" y1="84" x2="107.6" y2="92"/>
<line class="axis" x1="107.6" y1="32" x2="107.6" y2="40"/>
<text class="ts" x="109.55555555555556" y="106" text-anchor="start">8,000</text>
<text class="ts" x="109.55555555555556" y="26" text-anchor="start">262 ft</text>
<line class="axis" x1="175.1" y1="84" x2="175.1" y2="92"/>
<line class="axis" x1="175.1" y1="32" x2="175.1" y2="40"/>
<text class="ts" x="175.11111111111111" y="106" text-anchor="middle">16,000</text>
<text class="ts" x="175.11111111111111" y="26" text-anchor="middle">525 ft</text>
<line class="axis" x1="310.2" y1="84" x2="310.2" y2="92"/>
<line class="axis" x1="310.2" y1="32" x2="310.2" y2="40"/>
<text class="ts" x="310.22222222222223" y="106" text-anchor="middle">32,000</text>
<text class="ts" x="310.22222222222223" y="26" text-anchor="middle">1,050 ft</text>
<line class="axis" x1="580.4" y1="84" x2="580.4" y2="92"/>
<line class="axis" x1="580.4" y1="32" x2="580.4" y2="40"/>
<text class="ts" x="580.4444444444445" y="106" text-anchor="middle">64,000</text>
<text class="ts" x="580.4444444444445" y="26" text-anchor="middle">2,100 ft</text>
<line class="axis" x1="715.6" y1="84" x2="715.6" y2="92"/>
<line class="axis" x1="715.6" y1="32" x2="715.6" y2="40"/>
<text class="ts" x="715.5555555555555" y="106" text-anchor="middle">80,000</text>
<text class="ts" x="715.5555555555555" y="26" text-anchor="middle">2,625 ft</text>
<text class="ts" x="42.0" y="67" text-anchor="start">none</text>
<text class="ts" x="420.0" y="130" text-anchor="middle">Bottom: score = length in meters x average grade in percent. Top: height gained.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 600" role="img" aria-labelledby="fig-cats-n-t fig-cats-n-d" focusable="false">
<title id="fig-cats-n-t">Climb categories by score, drawn to scale</title>
<desc id="fig-cats-n-d">A bar from a score of 0 to 90,000, drawn to scale. Under 4,000 is not a climb. Category 5 runs from 4,000 to 8,000 (131 to 262 feet gained), Category 4 from 8,000 to 16,000 (to 525 feet), Category 3 from 16,000 to 32,000 (to 1,050 feet), Category 2 from 32,000 to 64,000 (to 2,100 feet), Category 1 from 64,000 to 80,000 (to 2,625 feet), and Hors Categorie above 80,000.</desc>
<defs><marker id="ah-cats-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="100" y="22" text-anchor="end">Score</text>
<text class="tb" x="204" y="22" text-anchor="start">Height gained</text>
<rect x="108" y="502.7" width="88" height="21.3" fill="none" stroke="#1c1917" stroke-width="0.8" stroke-dasharray="3 3"/>
<text class="ts" x="152.0" y="518.3333333333334" text-anchor="middle">none</text>
<rect x="108" y="481.3" width="88" height="21.3" fill="#e7e5e4" stroke="#1c1917" stroke-width="0.8"/>
<text class="tk" x="152.0" y="497.0" text-anchor="middle">5</text>
<rect x="108" y="438.7" width="88" height="42.7" fill="#d6d3d1" stroke="#1c1917" stroke-width="0.8"/>
<text class="tk" x="152.0" y="465.0" text-anchor="middle">Cat 4</text>
<rect x="108" y="353.3" width="88" height="85.3" fill="#a8a29e" stroke="#1c1917" stroke-width="0.8"/>
<text class="tk" x="152.0" y="401.0" text-anchor="middle">Cat 3</text>
<rect x="108" y="182.7" width="88" height="170.7" fill="#78716c" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="152.0" y="273.0" text-anchor="middle">Cat 2</text>
<rect x="108" y="97.3" width="88" height="85.3" fill="#57534e" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="152.0" y="145.0" text-anchor="middle">Cat 1</text>
<rect x="108" y="44.0" width="88" height="53.3" fill="#292524" stroke="#1c1917" stroke-width="0.8"/>
<text class="tw" x="152.0" y="75.7" text-anchor="middle">HC</text>
<line class="axis" x1="102" y1="502.7" x2="108" y2="502.7"/>
<line class="axis" x1="196" y1="502.7" x2="202" y2="502.7"/>
<text class="ts" x="98" y="508.6666666666667" text-anchor="end">4,000</text>
<text class="ts" x="206" y="508.6666666666667" text-anchor="start">131 ft</text>
<line class="axis" x1="102" y1="481.3" x2="108" y2="481.3"/>
<line class="axis" x1="196" y1="481.3" x2="202" y2="481.3"/>
<text class="ts" x="98" y="480.3333333333333" text-anchor="end">8,000</text>
<text class="ts" x="206" y="480.3333333333333" text-anchor="start">262 ft</text>
<line class="axis" x1="102" y1="438.7" x2="108" y2="438.7"/>
<line class="axis" x1="196" y1="438.7" x2="202" y2="438.7"/>
<text class="ts" x="98" y="443.6666666666667" text-anchor="end">16,000</text>
<text class="ts" x="206" y="443.6666666666667" text-anchor="start">525 ft</text>
<line class="axis" x1="102" y1="353.3" x2="108" y2="353.3"/>
<line class="axis" x1="196" y1="353.3" x2="202" y2="353.3"/>
<text class="ts" x="98" y="358.33333333333337" text-anchor="end">32,000</text>
<text class="ts" x="206" y="358.33333333333337" text-anchor="start">1,050 ft</text>
<line class="axis" x1="102" y1="182.7" x2="108" y2="182.7"/>
<line class="axis" x1="196" y1="182.7" x2="202" y2="182.7"/>
<text class="ts" x="98" y="187.66666666666669" text-anchor="end">64,000</text>
<text class="ts" x="206" y="187.66666666666669" text-anchor="start">2,100 ft</text>
<line class="axis" x1="102" y1="97.3" x2="108" y2="97.3"/>
<line class="axis" x1="196" y1="97.3" x2="202" y2="97.3"/>
<text class="ts" x="98" y="102.33333333333331" text-anchor="end">80,000</text>
<text class="ts" x="206" y="102.33333333333331" text-anchor="start">2,625 ft</text>
<text class="ts" x="10" y="554" text-anchor="start">Left: score = length in meters x</text>
<text class="ts" x="10" y="573" text-anchor="start">average grade in percent.</text>
<text class="ts" x="10" y="592" text-anchor="start">Right: height gained.</text>
</svg>
</div>
<figcaption>Each category needs double the score of the one below it, except HC, which starts at 80,000. The dashed box is too small to be a climb {c("strava_climbs")}.</figcaption>
</figure>
<div class="table-wrap" tabindex="0" role="region" aria-label="Climb categories">
<table>
<caption>Climb categories</caption>
<thead><tr><th scope="col">Category</th><th scope="col" class="num">Score over</th><th scope="col" class="num">Height gained, over</th></tr></thead>
<tbody>
<tr><th scope="row">5</th><td class="num">4,000</td><td class="num">131 ft [40 m]</td></tr>
<tr><th scope="row">4</th><td class="num">8,000</td><td class="num">262 ft [80 m]</td></tr>
<tr><th scope="row">3</th><td class="num">16,000</td><td class="num">525 ft [160 m]</td></tr>
<tr><th scope="row">2</th><td class="num">32,000</td><td class="num">1,050 ft [320 m]</td></tr>
<tr><th scope="row">1</th><td class="num">64,000</td><td class="num">2,100 ft [640 m]</td></tr>
<tr><th scope="row">HC (hors catégorie)</th><td class="num">80,000</td><td class="num">2,625 ft [800 m]</td></tr>
</tbody>
</table>
</div>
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

"""

TOPO = f"""<h2 id="topo">Topo lines</h2>
<p>Topo lines are contour lines over the map, from USGS 1/3 arc-second elevation {c("usgs_3dep")}. They
show at every zoom. The spacing follows the zoom:</p>
<ul>
<li>every 1,000 ft [305 m] at zoom 7, 500 ft [152 m] at zoom 8 and 200 ft [61 m] at zoom 9;</li>
<li>every 100 ft [30 m] from zoom 10 to 12;</li>
<li>every 40 ft [12 m] at zoom 13;</li>
<li>every 20 ft [6 m] from zoom 14.</li>
</ul>
<p>Every fifth line (every 1,000 ft [305 m] at zooms 7 and 8) is a heavier index line, labeled in feet with meters in brackets, or meters first with Units set to Kilometers and meters. The brown look follows
OpenTopoMap {c("opentopomap")}.</p>

"""

MAP_LAYERS = f"""<h2 id="layers">Layers each ride type turns on</h2><!--open-->
<figure id="fig-layers" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 238" role="img" aria-labelledby="fig-layers-t fig-layers-d" focusable="false" style="min-width:547px">
<title id="fig-layers-t">The map layers each ride type turns on</title>
<desc id="fig-layers-d">A grid of ride types against three map layers. Gravel and Mountain Bike turn on the mountain-bike trails and the topo lines. Mountain Goat turns on the topo lines and the climbs. Every other ride type turns on none of them by itself; the Trails and Training choices under Layers turn some on, and each has a switch under Layers, Choose layers.</desc>
<defs><marker id="ah-layers" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="330.0" y="24" text-anchor="middle">Mountain-bike trails</text>
<text class="tb" x="500.0" y="24" text-anchor="middle">Topo lines</text>
<text class="tb" x="670.0" y="24" text-anchor="middle">Climbs</text>
<text class="tb" x="236" y="65" text-anchor="end">Gravel</text>
<rect class="bxa" x="250" y="40" width="160" height="38" rx="6"/>
<text class="tb" x="330.0" y="63.5" text-anchor="middle">Turned on</text>
<rect class="bxa" x="420" y="40" width="160" height="38" rx="6"/>
<text class="tb" x="500.0" y="63.5" text-anchor="middle">Turned on</text>
<rect class="bx" x="590" y="40" width="160" height="38" rx="6"/>
<text class="ts" x="670.0" y="63.5" text-anchor="middle">Off until you turn it on</text>
<text class="tb" x="236" y="113" text-anchor="end">Mountain Bike</text>
<rect class="bxa" x="250" y="88" width="160" height="38" rx="6"/>
<text class="tb" x="330.0" y="111.5" text-anchor="middle">Turned on</text>
<rect class="bxa" x="420" y="88" width="160" height="38" rx="6"/>
<text class="tb" x="500.0" y="111.5" text-anchor="middle">Turned on</text>
<rect class="bx" x="590" y="88" width="160" height="38" rx="6"/>
<text class="ts" x="670.0" y="111.5" text-anchor="middle">Off until you turn it on</text>
<text class="tb" x="236" y="161" text-anchor="end">Mountain Goat</text>
<rect class="bx" x="250" y="136" width="160" height="38" rx="6"/>
<text class="ts" x="330.0" y="159.5" text-anchor="middle">Off until you turn it on</text>
<rect class="bxa" x="420" y="136" width="160" height="38" rx="6"/>
<text class="tb" x="500.0" y="159.5" text-anchor="middle">Turned on</text>
<rect class="bxa" x="590" y="136" width="160" height="38" rx="6"/>
<text class="tb" x="670.0" y="159.5" text-anchor="middle">Turned on</text>
<text class="tb" x="236" y="209" text-anchor="end">Every other ride type</text>
<rect class="bx" x="250" y="184" width="160" height="38" rx="6"/>
<text class="ts" x="330.0" y="207.5" text-anchor="middle">Off until you turn it on</text>
<rect class="bx" x="420" y="184" width="160" height="38" rx="6"/>
<text class="ts" x="500.0" y="207.5" text-anchor="middle">Off until you turn it on</text>
<rect class="bx" x="590" y="184" width="160" height="38" rx="6"/>
<text class="ts" x="670.0" y="207.5" text-anchor="middle">Off until you turn it on</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 370" role="img" aria-labelledby="fig-layers-n-t fig-layers-n-d" focusable="false">
<title id="fig-layers-n-t">The map layers each ride type turns on</title>
<desc id="fig-layers-n-d">A grid of ride types against three map layers. Gravel and Mountain Bike turn on the mountain-bike trails and the topo lines. Mountain Goat turns on the topo lines and the climbs. Every other ride type turns on none of them by itself; the Trails and Training choices under Layers turn some on, and each has a switch under Layers, Choose layers.</desc>
<defs><marker id="ah-layers-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="57.0" y="20" text-anchor="middle">Mountain-</text>
<text class="tb" x="57.0" y="39" text-anchor="middle">bike trails</text>
<text class="tb" x="157.0" y="39" text-anchor="middle">Topo lines</text>
<text class="tb" x="257.0" y="39" text-anchor="middle">Climbs</text>
<text class="tb" x="10" y="72" text-anchor="start">Gravel</text>
<rect class="bxa" x="10" y="80" width="94" height="36" rx="6"/>
<text class="tb" x="57.0" y="103.5" text-anchor="middle">Turned on</text>
<rect class="bxa" x="110" y="80" width="94" height="36" rx="6"/>
<text class="tb" x="157.0" y="103.5" text-anchor="middle">Turned on</text>
<rect class="bx" x="210" y="80" width="94" height="36" rx="6"/>
<text class="ts" x="257.0" y="103.5" text-anchor="middle">Off</text>
<text class="tb" x="10" y="146" text-anchor="start">Mountain Bike</text>
<rect class="bxa" x="10" y="154" width="94" height="36" rx="6"/>
<text class="tb" x="57.0" y="177.5" text-anchor="middle">Turned on</text>
<rect class="bxa" x="110" y="154" width="94" height="36" rx="6"/>
<text class="tb" x="157.0" y="177.5" text-anchor="middle">Turned on</text>
<rect class="bx" x="210" y="154" width="94" height="36" rx="6"/>
<text class="ts" x="257.0" y="177.5" text-anchor="middle">Off</text>
<text class="tb" x="10" y="220" text-anchor="start">Mountain Goat</text>
<rect class="bx" x="10" y="228" width="94" height="36" rx="6"/>
<text class="ts" x="57.0" y="251.5" text-anchor="middle">Off</text>
<rect class="bxa" x="110" y="228" width="94" height="36" rx="6"/>
<text class="tb" x="157.0" y="251.5" text-anchor="middle">Turned on</text>
<rect class="bxa" x="210" y="228" width="94" height="36" rx="6"/>
<text class="tb" x="257.0" y="251.5" text-anchor="middle">Turned on</text>
<text class="tb" x="10" y="294" text-anchor="start">Every other ride type</text>
<rect class="bx" x="10" y="302" width="94" height="36" rx="6"/>
<text class="ts" x="57.0" y="325.5" text-anchor="middle">Off</text>
<rect class="bx" x="110" y="302" width="94" height="36" rx="6"/>
<text class="ts" x="157.0" y="325.5" text-anchor="middle">Off</text>
<rect class="bx" x="210" y="302" width="94" height="36" rx="6"/>
<text class="ts" x="257.0" y="325.5" text-anchor="middle">Off</text>
<text class="ts" x="10" y="358" text-anchor="start">Off: off until you turn it on.</text>
</svg>
</div>
<figcaption>With Standard chosen under Show on the map, your ride type turns its layers on, and off again when you change ride type. Turn one off and your mix becomes My map, which no ride type changes. {c("rm_mtb_plan")}</figcaption>
</figure>
<p>All three layers are under Layers, Choose layers, Trails and terrain (in Go and Plan, Trails, terrain and training, where
Interval stretches sits beside Climbs), for every ride type. Each has its key
under its switch.</p>

"""

SETTINGS = f"""<h2 id="settings">Starting settings and sliders</h2>
<p>Each of the three starts the traffic and hills sliders where its job needs them. You can move both;
the roles above stay the same.</p>
<figure id="fig-weigh" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 800 350" role="img" aria-labelledby="fig-weigh-t fig-weigh-d" focusable="false" style="min-width:576px">
<title id="fig-weigh-t">How Gravel, Mountain Goat and Mountain Bike weigh traffic, hills and surface</title>
<desc id="fig-weigh-d">Three scales with a dot for each ride type. Traffic slider start, from 0 direct to 100 calmest: Gravel 70, Mountain Goat 40, Mountain Bike 80. Hills slider start, from minus 100 (avoid hills) to plus 100: Gravel 0 (an 8% grade), Mountain Goat 100 (seek climbs), Mountain Bike 50 (about an 11.5% grade). Rough-surface avoidance, from 0 to 1: Gravel 0, Mountain Goat 0.1, Mountain Bike 0.</desc>
<defs><marker id="ah-weigh" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="216" y="95" text-anchor="end">Traffic slider start</text>
<line class="axis" x1="230" y1="90" x2="760" y2="90"/>
<text class="ts" x="230" y="114" text-anchor="start">0 direct</text>
<text class="ts" x="760" y="114" text-anchor="end">100 calmest</text>
<line x1="601.0" y1="90" x2="601.0" y2="76.0" stroke="#8a4b08" stroke-width="1.5"/>
<line x1="442.0" y1="90" x2="442.0" y2="50.0" stroke="#9d174d" stroke-width="1.5"/>
<line x1="654.0" y1="90" x2="654.0" y2="24.0" stroke="#5b21b6" stroke-width="1.5"/>
<circle cx="601.0" cy="76.0" r="12" fill="#8a4b08" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="601.0" y="80.0" text-anchor="middle" style="font-size:10.5px">G</text>
<text class="ts" x="585.0" y="80" text-anchor="end">Gravel 70</text>
<circle cx="442.0" cy="50.0" r="12" fill="#9d174d" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="442.0" y="54.0" text-anchor="middle" style="font-size:10.5px">MG</text>
<text class="ts" x="458.0" y="54" text-anchor="start">Mountain Goat 40</text>
<circle cx="654.0" cy="24.0" r="12" fill="#5b21b6" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="654.0" y="28.0" text-anchor="middle" style="font-size:10.5px">MB</text>
<text class="ts" x="638.0" y="28" text-anchor="end">Mountain Bike 80</text>
<text class="tb" x="216" y="205" text-anchor="end">Hills slider start</text>
<line class="axis" x1="230" y1="200" x2="760" y2="200"/>
<text class="ts" x="230" y="224" text-anchor="start">-100 avoid hills (1%)</text>
<text class="ts" x="760" y="224" text-anchor="end">+100 (15%)</text>
<line x1="495.0" y1="200" x2="495.0" y2="186.0" stroke="#8a4b08" stroke-width="1.5"/>
<line x1="760.0" y1="200" x2="760.0" y2="160.0" stroke="#9d174d" stroke-width="1.5"/>
<line x1="627.5" y1="200" x2="627.5" y2="134.0" stroke="#5b21b6" stroke-width="1.5"/>
<circle cx="495.0" cy="186.0" r="12" fill="#8a4b08" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="495.0" y="190.0" text-anchor="middle" style="font-size:10.5px">G</text>
<text class="ts" x="511.0" y="190" text-anchor="start">Gravel 0</text>
<circle cx="760.0" cy="160.0" r="12" fill="#9d174d" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="760.0" y="164.0" text-anchor="middle" style="font-size:10.5px">MG</text>
<text class="ts" x="744.0" y="164" text-anchor="end">Mountain Goat 100</text>
<circle cx="627.5" cy="134.0" r="12" fill="#5b21b6" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="627.5" y="138.0" text-anchor="middle" style="font-size:10.5px">MB</text>
<text class="ts" x="643.5" y="138" text-anchor="start">Mountain Bike 50</text>
<line class="grid" x1="495.0" y1="194" x2="495.0" y2="206"/>
<text class="ts" x="495.0" y="224" text-anchor="middle">0</text>
<text class="tb" x="216" y="315" text-anchor="end">Rough-surface avoidance</text>
<line class="axis" x1="230" y1="310" x2="760" y2="310"/>
<text class="ts" x="230" y="334" text-anchor="start">0 none</text>
<text class="ts" x="760" y="334" text-anchor="end">1 strong</text>
<line x1="283.0" y1="310" x2="283.0" y2="296.0" stroke="#9d174d" stroke-width="1.5"/>
<line x1="230.0" y1="310" x2="230.0" y2="270.0" stroke="#8a4b08" stroke-width="1.5"/>
<line x1="230.0" y1="310" x2="230.0" y2="244.0" stroke="#5b21b6" stroke-width="1.5"/>
<circle cx="283.0" cy="296.0" r="12" fill="#9d174d" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="283.0" y="300.0" text-anchor="middle" style="font-size:10.5px">MG</text>
<text class="ts" x="299.0" y="300" text-anchor="start">Mountain Goat 0.1</text>
<circle cx="230.0" cy="270.0" r="12" fill="#8a4b08" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="230.0" y="274.0" text-anchor="middle" style="font-size:10.5px">G</text>
<text class="ts" x="246.0" y="274" text-anchor="start">Gravel 0</text>
<circle cx="230.0" cy="244.0" r="12" fill="#5b21b6" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="230.0" y="248.0" text-anchor="middle" style="font-size:10.5px">MB</text>
<text class="ts" x="246.0" y="248" text-anchor="start">Mountain Bike 0</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 504" role="img" aria-labelledby="fig-weigh-n-t fig-weigh-n-d" focusable="false">
<title id="fig-weigh-n-t">How Gravel, Mountain Goat and Mountain Bike weigh traffic, hills and surface</title>
<desc id="fig-weigh-n-d">Three scales with a dot for each ride type. Traffic slider start, from 0 direct to 100 calmest: Gravel 70, Mountain Goat 40, Mountain Bike 80. Hills slider start, from minus 100 (avoid hills) to plus 100: Gravel 0 (an 8% grade), Mountain Goat 100 (seek climbs), Mountain Bike 50 (about an 11.5% grade). Rough-surface avoidance, from 0 to 1: Gravel 0, Mountain Goat 0.1, Mountain Bike 0.</desc>
<defs><marker id="ah-weigh-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="20" text-anchor="start">Traffic slider start</text>
<line class="axis" x1="22" y1="126" x2="298" y2="126"/>
<text class="ts" x="16" y="150" text-anchor="start">0 direct</text>
<text class="ts" x="304" y="150" text-anchor="end">100 calmest</text>
<line x1="215.2" y1="126" x2="215.2" y2="108.0" stroke="#8a4b08" stroke-width="1.5"/>
<line x1="132.4" y1="126" x2="132.4" y2="78.0" stroke="#9d174d" stroke-width="1.5"/>
<line x1="242.8" y1="126" x2="242.8" y2="48.0" stroke="#5b21b6" stroke-width="1.5"/>
<circle cx="215.2" cy="108.0" r="14" fill="#8a4b08" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="215.2" y="112.5" text-anchor="middle" style="font-size:12px">G</text>
<circle cx="132.4" cy="78.0" r="14" fill="#9d174d" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="132.4" y="82.5" text-anchor="middle" style="font-size:12px">MG</text>
<circle cx="242.8" cy="48.0" r="14" fill="#5b21b6" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="242.8" y="52.5" text-anchor="middle" style="font-size:12px">MB</text>
<text class="ts" x="196.2" y="113.0" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Gravel 70</text>
<text class="ts" x="151.4" y="83.0" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Mountain Goat 40</text>
<text class="ts" x="223.8" y="53.0" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Mountain Bike 80</text>
<text class="tb" x="10" y="190" text-anchor="start">Hills slider start</text>
<line class="axis" x1="22" y1="296" x2="298" y2="296"/>
<text class="ts" x="16" y="320" text-anchor="start">-100 avoid hills (1%)</text>
<text class="ts" x="304" y="320" text-anchor="end">+100 (15%)</text>
<line class="grid" x1="160.0" y1="290" x2="160.0" y2="302"/>
<text class="ts" x="160.0" y="320" text-anchor="middle">0</text>
<line x1="160.0" y1="296" x2="160.0" y2="278.0" stroke="#8a4b08" stroke-width="1.5"/>
<line x1="298.0" y1="296" x2="298.0" y2="248.0" stroke="#9d174d" stroke-width="1.5"/>
<line x1="229.0" y1="296" x2="229.0" y2="218.0" stroke="#5b21b6" stroke-width="1.5"/>
<circle cx="160.0" cy="278.0" r="14" fill="#8a4b08" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="160.0" y="282.5" text-anchor="middle" style="font-size:12px">G</text>
<circle cx="298.0" cy="248.0" r="14" fill="#9d174d" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="298.0" y="252.5" text-anchor="middle" style="font-size:12px">MG</text>
<circle cx="229.0" cy="218.0" r="14" fill="#5b21b6" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="229.0" y="222.5" text-anchor="middle" style="font-size:12px">MB</text>
<text class="ts" x="179.0" y="283.0" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Gravel 0</text>
<text class="ts" x="279.0" y="253.0" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Mountain Goat 100</text>
<text class="ts" x="210.0" y="223.0" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Mountain Bike 50</text>
<text class="tb" x="10" y="360" text-anchor="start">Rough-surface avoidance</text>
<line class="axis" x1="22" y1="466" x2="298" y2="466"/>
<text class="ts" x="16" y="490" text-anchor="start">0 none</text>
<text class="ts" x="304" y="490" text-anchor="end">1 strong</text>
<line x1="49.6" y1="466" x2="49.6" y2="448.0" stroke="#9d174d" stroke-width="1.5"/>
<line x1="22.0" y1="466" x2="22.0" y2="418.0" stroke="#8a4b08" stroke-width="1.5"/>
<line x1="22.0" y1="466" x2="22.0" y2="388.0" stroke="#5b21b6" stroke-width="1.5"/>
<circle cx="49.6" cy="448.0" r="14" fill="#9d174d" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="49.6" y="452.5" text-anchor="middle" style="font-size:12px">MG</text>
<circle cx="22.0" cy="418.0" r="14" fill="#8a4b08" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="22.0" y="422.5" text-anchor="middle" style="font-size:12px">G</text>
<circle cx="22.0" cy="388.0" r="14" fill="#5b21b6" stroke="#ffffff" stroke-width="1.5"/>
<text class="tw" x="22.0" y="392.5" text-anchor="middle" style="font-size:12px">MB</text>
<text class="ts" x="68.6" y="453.0" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Mountain Goat 0.1</text>
<text class="ts" x="41.0" y="423.0" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Gravel 0</text>
<text class="ts" x="41.0" y="393.0" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:5px">Mountain Bike 0</text>
</svg>
</div>
<figcaption>Where each ride type starts. You can move both sliders. Gravel and Mountain Goat plan as a cyclocross bike, which takes gravel in its stride; Mountain Bike plans as a mountain bike, which takes every surface {c("valhalla_costing", "rm_mtb_plan")}.</figcaption>
</figure>
<div class="table-wrap" tabindex="0" role="region" aria-label="The three off-road ride types compared">
<table>
<caption>The three off-road ride types compared</caption>
<thead><tr><th scope="col"></th><th scope="col">Gravel</th><th scope="col">Mountain Goat</th><th scope="col">Mountain Bike</th></tr></thead>
<tbody>
<tr><th scope="row">Aims for</th><td>Mixed roads and gravel</td><td>Climbs</td><td>Mountain-bike trails</td></tr>
<tr><th scope="row">Traffic slider starts</th><td>70</td><td>40</td><td>80</td></tr>
<tr><th scope="row">Hills slider starts</th><td>0: climbs cost extra above 8%</td><td>100: seeks climbs</td><td>50: climbs cost extra above about 11.5%</td></tr>
<tr><th scope="row">Unpaved surfaces</th><td>Cost nothing extra</td><td>Cost very little</td><td>Cost nothing extra</td></tr>
<tr><th scope="row">Trails it may use</th><td>Unrated and Green</td><td>Unrated and Green</td><td>Unrated (as level 2) up to your hardest level</td></tr>
<tr><th scope="row">Pace for times</th><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails (our default)</td><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails (our default)</td><td>About 10 mph [16 km/h]; 6.2 mph [10 km/h] on trails</td></tr>
<tr><th scope="row">Layers turned on</th><td>Trails, topo</td><td>Topo, climbs</td><td>Trails, topo</td></tr>
</tbody>
</table>
</div>
<p>Paces are only for estimating times. The hills slider sets the grade past which a climb costs extra effort, in a straight line from 1% at −100 through 8% at 0 to 15% at 100 (owner's choice); on Mountain Goat its right half seeks climbs instead.</p>

"""

html = page(
    "trails",
    "Mountain Bike, Mountain Goat and Gravel",
    "How RouteMaker's off-road ride types use mountain-bike trails, climbs and topo lines, and how trails are rated.",
    "".join([
        INTRO,
        MTB,
        GOAT,
        GRAVEL,
        RATINGS,
        TAP,
        CLIMBS,
        TOPO,
        MAP_LAYERS,
        SETTINGS,
    ]),
    REFS,
)
