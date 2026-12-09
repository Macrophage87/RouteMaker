"""How RouteMaker works: a short overview that links to the detail on the other pages."""
from common import LazyRefs, page
import content
import glance
import sources

R = LazyRefs(sources.ENTRIES)
c = R.c
K = content.make(c)

import common
# The sheet with the 311 checklist: Suggest until v0.10.2 renamed it Reports (#339).
SHEET = "Reports" if common.RELEASE >= (0, 10, 2) else "Suggest"

# v0.11.0 (#352): DDOT's 2020 layer gives way where a bike facility is mapped; the popular corridors' band.
DDOT_NEWER = (" From the next map update, DDOT's 2020 rating gives way to the formula where a bike lane or path\n"
              "is mapped and DDOT rated the road busier (a painted lane there is never rated calmer than LTS 2.5).") if common.V11 else ""
POPULAR = (f"""
<p>The map also brings out the busiest bike corridors, modelled from a year of Capital Bikeshare
trips{c('cabitrips')}, plus the region's well-known routes: in a city the busier ones are among the first lines drawn as
you zoom in, and every corridor is drawn over the plain streets of its level. A corridor never changes a rating or a
route. More: <a href="/about/stress.html#popular">popular corridors</a>.</p>""") if common.V12 else (f"""
<p>From the next map update, the map also marks the busiest bike corridors with a soft cyan band,
modelled from a year of Capital Bikeshare trips{c('cabitrips')}, plus the region's well-known routes. The band
never changes a rating or a route. More: <a href="/about/stress.html#popular">popular corridors</a>.</p>""") if common.V11 else ""

# v0.12.4 (#500): DDOT's project advisories move a route too.
HIW_DDOT = (" DDOT's project advisories," if common.DDOT_ADV else "") + (" Purple Line construction updates," if common.PURPLE else "") + (" Maryland's county and town closures," if common.V170 else "")
body = f"""
<p class="lead">RouteMaker plans bike routes between Washington, DC and Baltimore{", and in Southwest Florida," if common.SWFL_OPEN else ""} that keep you
away from heavy traffic. It rates every road and path for how stressful its traffic feels on a bike,
then looks for the route with the least stress for the kind of ride you chose.</p>

{glance.panel(K["fig_overview"], '''<ul>
<li><strong>Start here:</strong> <a href="/about/using.html">Using RouteMaker</a>, how to use Go, Plan, the
ride screen and the rest; <a href="/about/accessibility.html">Accessibility</a>, for screen readers, the
keyboard, high contrast and spoken cues.</li>
<li><strong>How routes are chosen:</strong> <a href="/about/ride-types.html">Ride types</a>, then
<a href="/about/stress.html">Stress ratings</a> and <a href="/about/routing.html">Routing</a> for the
detail.</li>
<li><strong>Special rides:</strong> <a href="/about/trails.html">Mountain Bike, Mountain Goat and
Gravel</a>; <a href="/about/mass-ride.html">Mass Ride</a>.</li>
<li><strong>Behind the scenes:</strong> <a href="/about/assistants.html">AI assistants</a>,
<a href="/about/architecture.html">Architecture</a> and <a href="/about/acknowledgements.html">Acknowledgements</a>.</li>
</ul>''', "The sections below give each part in a few lines, with links to the detail.")}

<h2 id="ratings">Every road gets a stress level</h2>
<p>RouteMaker uses Level of Traffic Stress (LTS), a four-level scale for bike riding developed by
Mekuria, Furth and Nixon{c('mekuria')} and refined by Furth{c('furth')}. LTS 1 suits children and LTS 4
only the most traffic-tolerant riders. RouteMaker adds LTS 4.5 and Avoid for the worst roads, and half
steps for roads between two levels.</p>
{K["levels"]}
<p>More: <a href="/about/stress.html#levels">the levels and how they look on the map</a>,
<a href="/about/stress.html#rating">how a road gets its rating</a>,
<a href="/about/stress.html#formula">the formula in detail</a> and
<a href="/about/stress.html#special">special cases</a>.</p>{POPULAR}

<h2 id="which-rating">Which rating wins</h2>
<p>A road's level comes from the first of these that rates it: community corrections, approved by hand;
a local agency (Montgomery County or the District); a state agency (Maryland's State Highway
Administration); then RouteMaker's own formula.{DDOT_NEWER} Every place publishes different data, so the evidence
behind a rating changes when you cross a county or state line. More:
<a href="/about/stress.html#which-rating">which rating wins and why</a> and
<a href="/about/stress.html#places">what each place tells us</a>.</p>

<h2 id="routing">From ratings to a route</h2>
<p>A route is chosen by adding up what every stretch, junction and closure costs, in calm miles: a mile
of quiet street counts as 1, and a busier mile counts as more, as if it were longer. Busy junctions cost
extra too, so a quiet street that crosses a highway at a stop sign is not treated as quiet. More:
<a href="/about/routing.html#costs">what each level costs</a>,
<a href="/about/routing.html#penalties">everything a route pays for</a>,
<a href="/about/routing.html#junctions">junctions</a> and
<a href="/about/routing.html#example">a worked example</a>.</p>

<h2 id="ride-types">Ride types</h2>
<p>Your ride type and the traffic slider decide how much extra distance a calmer road is worth, how fast
you are assumed to ride, and how hills and surfaces count. They change the costs, never the ratings.
More: <a href="/about/ride-types.html">every ride type compared</a>. Three ride types use methods of
their own:</p>
<ul>
<li><a href="/about/mass-ride.html">Mass Ride</a>, for a large group that takes the lane, plans by how
many riders a road can carry and where corkers are needed, not by traffic stress.</li>
<li><a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a> seek trails, climbs or
unpaved roads, using trail ratings and elevation.</li>
</ul>

<h2 id="closures">Closures</h2>
<p>Real closures move a route: state work zones, police and city alerts,{HIW_DDOT} and closures a reviewer has
confirmed. DC's planned-work permits never do. More: <a href="/about/routing.html#closures">closures</a>.</p>

<h2 id="riding">While you ride</h2>
<p>Turn cues come before each turn, and if you leave the route RouteMaker plans on from where you are,
in the direction you are heading. The 311 button, and Log for 311 when you right-click a road, add a
problem to your 311 checklist in {SHEET}, under the website that takes it. More: <a
href="/about/routing.html#riding">while you ride</a>.</p>

<h2 id="corrections">Corrections and community input</h2>
<p>Map data is not always right. Riders who are signed in can suggest a level from the road panel.
Every suggestion is reviewed and never applied automatically. Each weekly map rebuild produces a report
of every rating that changed, by county, before the new map goes live. More:
<a href="/about/stress.html#corrections">corrections</a> and
<a href="/about/stress.html#report">reporting a wrong rating</a>.</p>

<h2 id="more">How it is built, and who made it possible</h2>
<p><a href="/about/architecture.html">Architecture</a> describes the app, the router and the weekly map
build. <a href="/about/assistants.html">AI assistants</a> explains how to plan routes from Claude or
another assistant. <a href="/about/acknowledgements.html">Acknowledgements</a> credits every data
source and open source project. The developer notes, with every threshold and the reasons for each, are
in the repository{c('sources')}.</p>
"""

body, refs = R.finish(body)
html = page(
    "how-it-works", "How RouteMaker works",
    "An overview of how RouteMaker rates roads for traffic stress and plans routes, with links to the detail.",
    body, refs,
)
