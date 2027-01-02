"""How RouteMaker works: a short overview that links to the detail on the other pages.
"""

from common import Refs, next_map, page
from figures import how_it_works as fig

REFS = Refs([
    "mekuria",
    "furth",
    "cabi_trips",
    "rm_sources",
    "rm_presets",
    "rm_junctions",
    "rm_rerate_agent",
    "rm_closure_agent",
    ("wzdx_spec", "md_wzdx", "vdot_wzdx"),
    "rm_ride_seal",
    "rm_suggestions",
])
c = REFS.c


INTRO = f"""
<p class="lead">RouteMaker plans bike routes in DC, Maryland, Delaware, Virginia, West Virginia, most of Pennsylvania, South Jersey and Southwest Florida. Its routes keep
you away from heavy traffic. It rates every road and path for how stressful its traffic feels on a bike,
then looks for the route with the least stress for the kind of ride you chose.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.OVERVIEW}
<ul>
<li><strong>Start here:</strong> <a href="/about/using.html">Using RouteMaker</a>, how to use Go, Plan, the
ride screen and the rest; <a href="/about/coverage.html">Where it works</a>, the areas the map covers and what
each has; <a href="/about/accessibility.html">Accessibility</a>, for screen readers, the
keyboard, high contrast and spoken cues.</li>
<li><strong>How routes are chosen:</strong> <a href="/about/ride-types.html">Ride types</a>, then
<a href="/about/stress.html">Stress ratings</a> and <a href="/about/routing.html">Routing</a> for the
detail; <a href="/about/rating-examples.html">Rating examples</a>, where ratings go wrong.</li>
<li><strong>Special rides:</strong> <a href="/about/trails.html">Mountain Bike, Mountain Goat and
Gravel</a>; <a href="/about/mass-ride.html">Mass Ride</a>.</li>
<li><strong>Behind the scenes:</strong> <a href="/about/assistants.html">AI assistants</a>,
<a href="/about/architecture.html">Architecture</a> and <a href="/about/acknowledgements.html">Acknowledgements</a>.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> The sections below give each part in a few lines, with links to the detail.</p>
</div>

"""

RATINGS = f"""<h2 id="ratings">Every road gets a stress level</h2>
<p>RouteMaker uses Level of Traffic Stress (LTS), a four-level scale for bike riding developed by
Mekuria, Furth and Nixon {c("mekuria")} and refined by Furth {c("furth")}. LTS 1 suits children and LTS 4
only the most traffic-tolerant riders. RouteMaker adds LTS 4.5 and Avoid for the worst roads, and half
steps for roads between two levels.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="The levels, their words and their map colors">
<table>
<caption>The levels, their words and their map colors</caption>
<thead><tr><th scope="col">Level</th><th scope="col">What it means</th><th scope="col">Examples</th></tr></thead>
<tbody>
<tr><th scope="row"><span class="sw" style="background:#b3e6e0" aria-hidden="true"></span>LTS 1</th><td>Comfortable for everyone, including children</td><td>Trails, protected bike lanes with a curb, parked cars or a barrier, very quiet slow streets</td></tr>
<tr><th scope="row"><span class="sw" style="background:#57a06c" aria-hidden="true"></span>LTS 2</th><td>Fine for adults</td><td>Quiet streets; slower streets with a good bike lane; rural roads open to cars at best</td></tr>
<tr><th scope="row"><span class="sw" style="background:#f3c81a" aria-hidden="true"></span>LTS 3</th><td>For experienced cyclists</td><td>Busier or faster streets; most main roads with a painted lane</td></tr>
<tr><th scope="row"><span class="sw" style="background:#e3261c" aria-hidden="true"></span>LTS 4</th><td>High stress: busy, fast traffic</td><td>Multi-lane roads at 35 to 50 mph [56 to 80 km/h]</td></tr>
<tr><th scope="row"><span class="sw" style="background:#560a0e" aria-hidden="true"></span>LTS 4.5</th><td>A very high-stress road</td><td>Rural expressways, where often there is no way around, multilane highways posted 55 mph [89 km/h] or more, and two-lane rural highways with no bike lane or shoulder carrying 18,000 vehicles a day or more</td></tr>
<tr><th scope="row"><span class="sw" style="background:#d6008f" aria-hidden="true"></span>Avoid</th><td>Technically legal, but not a real option</td><td>Expressways in towns and suburbs; motorways that allow bikes</td></tr>
<tr><th scope="row">Closed</th><td>Bikes not allowed, or not clearly allowed</td><td>Not drawn, never routed (see below)</td></tr>
</tbody>
</table>
</div>
<p>LTS 1 to 4 come from the research {c("mekuria", "furth")}. LTS 4.5, Avoid and the half steps are RouteMaker's own
(owner's choice), and so are the 4.5 limits of 55 mph and 18,000 vehicles a day.</p>
<p>More: <a href="/about/stress.html#levels">the levels and how they look on the map</a>,
<a href="/about/stress.html#rating">how a road gets its rating</a>,
<a href="/about/stress.html#formula">the starting tables in detail</a> and
<a href="/about/stress.html#special">special cases</a>.</p>
<p>The map also brings out the busiest bike corridors, modeled from a year of Capital Bikeshare
trips {c("cabi_trips")}, plus the region's well-known routes: in a city the busier ones are among the first lines drawn as
you zoom in, and every corridor is drawn over the plain streets of its level. A corridor never changes a rating or a
route. More: <a href="/about/stress.html#popular">popular corridors</a>.</p>

"""

WHICH_RATING = f"""<h2 id="which-rating">Which rating wins</h2>
<p>AI raters set each road's level from all the data we hold: the map, traffic counts, speeds, lanes, bike
lanes and riders' input. They start from the published LTS tables and explain any change. Big changes get a
second, skeptical review. County and state ratings are shown beside ours but never used.</p>
{fig.RATING_FLOW}
<details class="more"><summary>More: Which rating wins</summary>
<div class="more-body">
<ul>
<li>The raters are Claude, an AI model made by Anthropic. The road panel's Why line gives each rater's reasons.
A road not yet rated takes {next_map("0.56.0", "the LTS tables' level", "our trained model's estimate or, where the model can't read it, the LTS tables' level")} {c("mekuria", "furth")}.</li>
<li>Montgomery County's, DDOT's and Maryland SHA's ratings (<a href="/about/acknowledgements.html#data">sources</a>)
are shown beside ours on the road panel, but never used as the level, and the raters don't see them. One
exception: a road Maryland SHA rates 5 (bicycles prohibited) stays closed to bikes.</li>
<li>Each night a rater looks at up to 150 roads (our default, unmeasured): bike lanes and side paths nobody has rated{next_map("0.56.0", " beside busy roads", " and streets our trained model is least sure of")}, and roads whose facts changed, likeliest to change level first. A second rater
checks each answer. They are also shown what is along the road, such as a school or shops, which can explain a
busy count. Where the two agree, the new level goes on the live map that night or the next, and into routes
with the map's following update, and the change is logged. A road whose OpenStreetMap way was edited in the last 14 days waits, so a mistaken edit can be put
right first (our default, unmeasured) {c("rm_rerate_agent")}.</li>
<li>Every place publishes different data, so the evidence behind a rating changes when you cross a county or state line:
<a href="/about/stress.html#which-rating">which rating wins and why</a>,
<a href="/about/stress.html#places">what each place tells us</a>.</li>
</ul>
<p>Every road in the region has also been rated again from all the data RouteMaker
holds, and each rating that differed from an agency's, the tables' estimate or the map was checked by skeptical
reviewers. Where an agency rates a road differently, the road panel shows both and says why: <a href="/about/stress.html#review">the 2026 review of every road</a>.</p>
</div></details>

"""

ROUTING = f"""<h2 id="routing">From ratings to a route</h2>
<p>A route is chosen by adding up costs in "calm miles". A mile of quiet street counts as 1. A busier
mile counts as more, as if it were longer. Busy junctions cost extra too. The route with the fewest calm miles
wins.</p>
{fig.CALM_MILES}
<details class="more"><summary>More: From ratings to a route</summary>
<div class="more-body">
<ul>
<li><strong>Per mile, by level</strong> (Everyday ride type, at its starting slider): LTS 1 costs 1, LTS 3 about
2.9 to 5.8, LTS 4 about 13 to 16 calm miles. Faster and wider roads of a level cost more within its range. These are
our figures, set from route-choice studies, not measured on riders here {c("rm_presets")}.</li>
<li><strong>Junctions</strong>: each movement through a junction (across, a left, straight on along the busiest road)
is rated on the same scale. Below 2.5 it costs nothing (owner's choice), except a crossing or left rated 2 where you
give way to traffic that does not stop: about 0.08 calm mi [400 ft]. From 2.5: about 0.15 calm mi at 2.5, 0.30 at 3,
0.53 at 3.5, 0.76 at 4, 1.4 at 4.5 and 2 at 5 (our defaults, unmeasured). Rush hour multiplies these {c("rm_junctions")}.</li>
<li><strong>Ice and snow</strong>: on icy days, descents, bridges and riders' snow and ice reports cost more
(<a href="/about/routing.html#ice">Ice and snow</a>).</li>
<li>More: <a href="/about/routing.html#costs">what each level costs</a>,
<a href="/about/routing.html#penalties">everything a route pays for</a>,
<a href="/about/routing.html#junctions">junctions</a> and
<a href="/about/routing.html#example">a worked example</a>.</li>
</ul>
</div></details>

"""

RIDE_TYPES = f"""<h2 id="ride-types">Ride types</h2>
<p>Your ride type and the traffic slider decide how much extra distance a calmer road is worth, how fast
you are assumed to ride, and how hills and surfaces count. They change the costs, never the ratings.
More: <a href="/about/ride-types.html">every ride type compared</a>.</p>
<details class="more"><summary>More: Ride types</summary>
<div class="more-body">
<ul>
<li>A mile of LTS 4 costs about 2.1 to 2.3 calm miles on Direct, 5.4 to 6.3 on Road Bike and Group Ride, 13 to 16 on
Everyday, Gravel and E-bike, and 16 to 19 on Tandem and Cargo with passengers. The slider moves these up or
down {c("rm_presets")}.</li>
<li>Four ride types use methods of their own. <a href="/about/mass-ride.html">Mass Ride</a>, for a large group that
takes the lane, plans by how many riders a road can carry and where corkers are needed, not by traffic stress.
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a> seek trails, climbs or unpaved roads, using
trail ratings and elevation.</li>
</ul>
</div></details>

"""

CLOSURES = f"""<h2 id="closures">Closures</h2>
<p>Real closures move a route: Maryland, Virginia and Delaware work zones, police and city alerts, county and town closures,
and road and trail alerts from parks and agencies. Closures a reviewer confirms count too. DC's planned-work
permits never move a route.</p>
<details class="more"><summary>More: Closures</summary>
<div class="more-body">
<ul>
<li><strong>Feeds</strong>: Maryland's, Virginia's and Delaware's work zones, in the national Work Zone Data Exchange format,
read every 5 minutes {c("wzdx_spec")}; Maryland's county and town closures and Montgomery County's own road closures, every
15 minutes; DC police advisories and AlertDC; DDOT's project advisories and Purple Line construction updates, mapped
by a reviewer; and the posted hours of trails that close at night, such as the Zoo Loop Trail.</li>
<li><strong>Pages with no feed</strong>: an AI agent (Claude) reads park, county and state pages every hour, such as
the Fairfax County Park Authority's park alerts, county public works pages, FDOT District One RoadWatch in Southwest
Florida, WV511 and PennDOT District 9 detours. Only a page whose text changed is read again. Each closure it finds is
placed on the map with OpenStreetMap's place search; one it cannot place is left out, never guessed {c("rm_closure_agent")}.</li>
<li><strong>Never move a route</strong>: DC's TOPS permits and planned work (Plan's Potential closures layer), and
National Park Service alerts, shown as park-wide notes. Where the hourly agent can place a closure an alert names,
that stretch is closed like any other.</li>
<li>Closed sites, such as military bases and secured federal compounds, are shaded on the map and marked "No public
access". A route to a point inside one goes to the site's nearest gate.</li>
<li>More: <a href="/about/routing.html#closures">closures</a>.</li>
</ul>
</div></details>

"""

RIDING = f"""<h2 id="riding">While you ride</h2>
<p>Turn cues come before each turn. If you leave the route, RouteMaker plans on from where you are, in the
direction you are heading. Sharing a ride live from the app is end-to-end encrypted: see
<a href="/privacy">Privacy</a>.</p>
<details class="more"><summary>More: While you ride</summary>
<div class="more-body">
<ul>
<li><strong>Cues</strong>: the first about 27 seconds before a turn (40 for a left off a busy road), the second about 10 seconds before, and "now" at
the turn. More: <a href="/about/routing.html#riding">while you ride</a>.</li>
<li><strong>Live sharing</strong> (Share ride, Share live, Group Ride and Mass Ride): the link carries a 128-bit
secret after the #, which a browser never sends to a server. Each phone derives an AES-GCM 256-bit key from it
(HKDF, SHA-256) and seals its position, alerts and the leader's path before sending. The server passes on only the
sealed text, keeps it in memory, never on disk or in a log, and drops it after 2 minutes {c("rm_ride_seal")}.</li>
<li>A ride link from a ride post, or one an AI assistant planned or opened, has a key the server keeps, so the
server can read that ride: <a href="/privacy">Privacy</a> has the detail.</li>
</ul>
</div></details>

"""

CORRECTIONS = f"""<h2 id="corrections">Corrections and community input</h2>
<p>Map data is not always right. Anyone can suggest a level from the road panel, signed in or not. A person
reviews every suggestion before it changes the map. The 311 button helps you report a street problem to the city.</p>
<details class="more"><summary>More: Corrections and community input</summary>
<div class="more-body">
<ul>
<li>A suggestion from someone not signed in keeps no account, address or location trail; each device may send
up to 10 a day and one per road, and e-mail addresses and phone numbers are taken out of its words {c("rm_suggestions")}. See
<a href="/privacy">Privacy</a>.</li>
<li>The nightly re-rates (above) change a level only where two AI raters agree, and each change is logged.</li>
<li>Each map update comes with a report of every rating that changed, by county, before the new map goes live.</li>
<li>The 311 button, and Log for 311 under More when you right-click a road, add a problem to your 311 checklist in Reports,
under the website that takes it.</li>
<li>More: <a href="/about/stress.html#corrections">corrections</a> and
<a href="/about/stress.html#report">reporting a wrong rating</a>.</li>
</ul>
</div></details>


"""

MORE = f"""<h2 id="more">How it is built, and who made it possible</h2>
<p><a href="/about/architecture.html">Architecture</a> describes the app, the router and how the map is
built. <a href="/about/assistants.html">AI assistants</a> explains how to plan routes from Claude or
another assistant. <a href="/about/acknowledgements.html">Acknowledgements</a> credits every data
source and open source project. The developer notes, with every threshold and the reasons for each, are
in the repository {c("rm_sources")}.</p>
"""

html = page(
    "how-it-works",
    "How RouteMaker works",
    "An overview of how RouteMaker rates roads for traffic stress and plans routes, with links to the detail.",
    "".join([
        INTRO,
        RATINGS,
        WHICH_RATING,
        ROUTING,
        RIDE_TYPES,
        CLOSURES,
        RIDING,
        CORRECTIONS,
        MORE,
    ]),
    REFS,
)
