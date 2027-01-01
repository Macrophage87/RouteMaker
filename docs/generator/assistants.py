"""AI assistants: the MCP server and the site's /mcp connector ("Document the MCP server, towards the
end", the owner, 2026-10-20). Facts from mcp/README.md, mcp/routemaker_mcp.py and src/core/connector.py.
"""

from common import Refs, next_map, page
from figures import assistants as fig

REFS = Refs([
    "mcp",
    "rm_mcp_server",
    "rm_connector",
    "dc_metro_entrances",
    ("oauth21_draft", "rfc7591_dt"),
    "rfc7636",
    "rfc8414",
    "rfc9728",
    "mcp_transports",
    "mcp_apps",
    "claude_connectors",
    "furth2016",
    "census_acs5",
    "rm_gap_list",
])
c = REFS.c


INTRO = f"""
<p class="lead">Plan RouteMaker routes from an AI assistant such as Claude. Describe the ride in your own
words. The assistant plans it, sends a link to check it in the app, changes it when you ask, and saves it when you
say so. Roads are rated by Level of Traffic Stress (LTS): 1 is calmest, 4 busiest.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_ASSISTANTS}
<ul>
<li>Ask for a route in your own words, for example a 100 mile loop around DC on low-stress roads that
never strays more than 5 miles from Metro.</li>
<li>The assistant plans through the same route request as the app, so the route is exactly what the app
would plan.</li>
<li>Every route is a draft with a link to open it in the app. Nothing is saved until you say so; drafts are kept a
week in Load route.</li>
<li>It can add, read, tag, archive and restore your routes when you ask, but never renames or deletes them on its
own.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How the planner works: <a href="/about/routing.html">Routing</a>. How the site is built: <a href="/about/architecture.html">Architecture</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#what">What it is</a></li>
<li><a href="#asking">Asking for a route</a></li>
<li><a href="#tools">What an assistant can do</a></li>
<li><a href="#advocacy">Advocacy: making the case for a change</a></li>
<li><a href="#metro-loop">Loops near Metro</a></li>
<li><a href="#reach">What it can and cannot see</a></li>
<li><a href="#connect">Connecting an assistant</a></li>
<li><a href="#limits">Limits</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

"""

WHAT = f"""<h2 id="what">What it is</h2>
<p>RouteMaker speaks the Model Context Protocol (MCP) {c("mcp")}, an open standard that lets an AI assistant use outside
tools. Claude on the web and the phone apps connect to the site itself; assistant apps on your own computer can run
RouteMaker's server there {c("rm_mcp_server")}.</p>
{fig.MCP_PATHS}<p>Either way, the assistant goes through the same route request the app makes {c("rm_connector")}, so a route has the same
ratings, costs, closures and ride types as one planned in the app.</p>
<ul>
<li><strong>On the web</strong> the connector answers at the site's <code>/mcp</code> path over MCP's Streamable HTTP
transport {c("mcp_transports")} in its plainest form: each POST carries one JSON-RPC message and gets one JSON
answer, with no stream and no session. The same tool code runs inside the site and calls the planning API in-process
as the signed-in rider, so each rider counts against their own limits (60 plans a minute, our default), not the
assistant company's shared address. Drafts are kept in the database for a week (our default).</li>
<li><strong>On your own computer</strong> the server speaks MCP over stdio (newline-delimited JSON-RPC 2.0)
{c("mcp_transports")} and plans through the site's public API over HTTP. Its drafts live only in that process's
memory.</li>
</ul>

"""

ASKING = f"""<h2 id="asking">Asking for a route</h2>
<p>Ask in your own words, look at the draft in the app, ask for changes, and say save when it is
right. The assistant chooses the ride type and settings that fit what you ask, and you can name them yourself. For a
shorter one-way ride it can also say why the route goes the way it does.</p>
{fig.MCP_DRAFTS}<p>Assistants that offer ready-made prompts list five: <strong>Plan a commute</strong>, <strong>Family trail
ride</strong>, <strong>Loop of N miles</strong>, <strong>Bike plus Metro</strong> and <strong>Plan a mass
ride</strong>.</p>
<p><strong>Why it goes this way.</strong> A one-way bike route of up to 25 mi between its points, in straight lines
(our default), says why it goes the way it does when there is time for the extra plan: how much longer it is than
Direct's route through the same points, how many fewer busy miles, and up to three busy roads it leaves, such as "leaves
Georgia Avenue (LTS 4) for the Metropolitan Branch Trail". That plans the same points once more on the server.</p>

<p>Things you might ask:</p>
<ul>
<li>"Make me a 100 mile route that goes around DC using low-stress roads and doesn't stray more than 5
miles from a Metro station."</li>
<li>"Plan a calm ride from Union Station to the National Arboretum on a Capital Bikeshare e-bike."</li>
<li>"Go by the Capital Crescent Trail instead." "Make it calmer." "Save it as Metro century."</li>
<li>"Find good tacos near Petworth and send me there in RouteMaker."</li>
</ul>
<p>Every ride type the app has is available, bikeshare and bike plus transit included, with every setting:</p>
<ul>
<li>traffic stress, hills, target distance, ride time and departure time;</li>
<li>trails, trail levels, ATV trails (Mountain Bike only{next_map("0.50.0", "; from the next map update", "")}) and Surface (Paved only, Paved and gravel, Easy MTB trails or MTB trails up to a level);</li>
<li>rider weight, riding speed, waits at lights and stops, turns at junctions, cargo and electric assist (Cargo, and Own Bike + transit);</li>
<li>the bikeshare bike and where to end.</li>
</ul>
<p>On the traffic slider, 70 is the app's Everyday and 80 keeps to low-stress ways unless avoiding them takes much
longer; above 80 the calm search runs, which is slower on a long ride (our defaults).</p>
<p>Each answer gives the distance, time, climbing and how much of the route is on each stress level; the roads it
takes in order, with miles, stress level and designations such as Montgomery County Rustic Roads, scenic byways, the
East Coast Greenway and US Bicycle Routes; the busy stretches at LTS 3 and above, the very-high-stress junctions and
any small detours; and a link, kept for a week, that opens that exact route in the app. You can change the route in
the app yourself and paste the page's address back: the assistant picks it up as a new draft.</p>
<p>A place you name is looked for near the route's points that are already known (coordinates, Metro
stations or places found before it), so "Moore Road" means the one near your ride. If a name matches
places far apart and none is near those points, the assistant asks you which one you mean; with
nothing yet to go by, it takes the search's first match and says what else the name could have been.
Where the route would reach a via point by riding out and back 0.2 mi [0.3 km] or more (our default), the point is
moved to where that spur leaves the road and the route is planned again, and the new plan is kept if
it comes out shorter (and no farther from Metro when you set a Metro limit). When planning or revising
a route you can ask to keep the points where they are.</p>
<p>The answer also says where each via point, the start, each stop and the finish sits: the point as sent, where the
route reaches it and how far apart they are, and the way it rides there (sidewalk, path, road, road with a bike lane
or road with a protected bike lane) with its stress level. So an assistant can see a point that landed on the
sidewalk beside the trail it meant, and move it.</p>

"""

TOOLS = f"""<h2 id="tools">What an assistant can do</h2>
<p>The assistant has about two dozen tools: find places, plan and change routes, check closures,
weather and climbs, and save to My routes when you ask. Five more help make the case for a street change
(<a href="#advocacy">below</a>). It changes your saved routes only when you ask, and never renames or deletes one by
itself.</p>
<p>In Claude and other apps that show MCP Apps {c("mcp_apps")}, a planned route appears right in the chat: a map
colored by traffic stress and an elevation chart, with buttons to open it, get its GPX file or save it.</p>
<details class="more"><summary>More: What an assistant can do</summary>
<div class="more-body">

<p>Only <code>save_route</code> adds to My routes and only <code>organize_route</code> tags, archives or
restores a saved route, each only when you ask; <code>archive_draft</code> only hides the assistant's own drafts.
Site admins get six more tools on the web: <code>draft_route_post</code> and <code>draft_network_post</code> write
draft posts that only admins see, and four tools serve the park-closure agent. In an app that shows MCP Apps, the
route's card also offers a picture on the web, and on a Mass Ride the map and graphs show rider flow and the corkers
needed, with the junctions to cork marked. Other assistant apps get the same answer as text.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Route planning tools">
<table>
<caption>Route planning tools</caption>
<thead><tr><th scope="col">Tool</th><th scope="col">What it does</th></tr></thead>
<tbody>
<tr><th scope="row"><code>find_place</code></th><td>Searches RouteMaker's place search for a place, address or street, or a kind of place ("pharmacy", "coffee in Bethesda"), around a point if given. Each match comes with a link that opens it in Go.</td></tr>
<tr><th scope="row"><code>metro_stations</code></th><td>Lists the 98 Metrorail stations, or those near a point, with miles and direction.</td></tr>
<tr><th scope="row"><code>scenic_roads_near</code></th><td>Lists the Montgomery County Rustic Roads, scenic byways, East Coast Greenway and US Bicycle Routes within 5 mi [8 km] of a point, or up to 15 mi [24 km] if asked, nearest first and at most 25, each with its miles in reach, its miles on each stress level and a point on it to route through. So a ride on rustic roads can be asked for in words alone.</td></tr>
<tr><th scope="row"><code>climbs_near</code></th><td>Lists the categorized climbs near a point, with name, miles, gain, grade and surface. For interval training it keeps those long enough for one effort, steepest first, and plans up the first few to check that an effort fits with no stop, signal, busy crossing or sharp turn: hill repeats, up for the effort and down to recover.</td></tr>
<tr><th scope="row"><code>intervals_near</code></th><td>Lists the Interval stretches near a point (3 mi [5 km]
unless asked, up to 15 mi [24 km]): unbroken stretches of 3 minutes or more at 18 mph (less ground up a climb), flat or uphill, quiet and paved unless
asked otherwise, with each one's minutes at a pace (18 mph unless asked) and the bollards it rides through
(<code>no_bollards</code> leaves those out); with a length of effort, those long enough for it, longest first.</td></tr>
<tr><th scope="row"><code>survey_spots_near</code></th><td>Lists the survey spots near a point, nearest first,
the same list for everyone: each one's road, county, its level now as a range, the questions it asks and how
far away it is. A long DDOT permit that allows closing a road is a spot too: it asks only whether the road is
closed, and gives the permit's link and last day. An assistant can plan a route through them as via points; you
answer in the app, on the spot's card.</td></tr>
<tr><th scope="row"><code>closures_near</code></th><td>Lists the trail and road closures and construction in force now near a point, nearest first: what is closed, until when, how far away, the source and its link. So an assistant can check a park or trail before suggesting a ride there.</td></tr>
<tr><th scope="row"><code>plan_route</code></th><td>Plans a route through 2 to 200 points on
any ride type and setting, and reports what it rides; see <a href="#plan-route">plan_route in detail</a>
below.</td></tr>
<tr><th scope="row"><code>reach</code></th><td>Says where you can get to in 15, 30, 45 and 60 minutes (or other
minutes, 5 to 60) from or to one to five places, by a bike ride type, Walk or Run: each ring's area and the Metro
stations, bike racks, places to eat and places to see inside, by default the same at Low-stress too, and a link that
opens the rings in Plan's Reach. Several places combine as any, all (somewhere every one reaches, such as a place to
meet) or each. The transit ride types have no rings yet.</td></tr>
<tr><th scope="row"><code>compare_places</code></th><td>Compares 2 to 6 places to start from, such as a hotel or an
office, against 1 to 3 places you ride to, each with an optional limit in minutes: riding minutes and miles to each,
at your traffic setting and at Low-stress, and whether each limit is met, best first, each with a link to its
rings. The times are the router's, not full routes; plan_route plans the one you choose. Bike ride types
only.</td></tr>
<tr><th scope="row"><code>revise_route</code></th><td>Changes a draft (add, move or remove points; another ride type or setting; roads to avoid, by name, by a stretch of miles or as a line) and plans it again as a new draft. The old one stays. Its answer gives each figure before and after (miles, minutes, climb, miles on stress level 3 and up and on 4 and up, unpaved miles, junctions and junction waits), so the assistant can tell whether a change helped.</td></tr>
<tr><th scope="row"><code>route_notes</code></th><td>Puts notes on a draft's route: a caution (a dangerous intersection) or a point of interest, each at a spot, a place or a mile along, in a few of your words, with an icon if you like. A note within 200 ft [60 m] of the route (our default) is a cue on the app's cue sheets and phone images, and Ride says it; one up to 0.25 mi [400 m] off is moved onto the route. Notes travel in the link.</td></tr>
<tr><th scope="row"><code>route_segments</code></th><td>Reads a draft stretch by stretch: miles, road, stress level, bike facility, surface, average and steepest grade, climb, one-way, miles on bridges and minutes, plus every higher- and very-high-stress junction with its reason, steep grades and hazards. A long ride is read a page at a time.</td></tr>
<tr><th scope="row"><code>ride_conditions</code></th><td>Says whether it is light or dark at the start and the finish of a ride at a given time (by civil dawn and dusk, as the app's Dawn and Dusk), when you arrive, and, within 48 hours, the National Weather Service alerts along the route and where rain, a thunderstorm or a gale is first forecast, through the site's own weather check (points rounded to about 0.7 mi; answers held in memory 2 minutes, never written to disk).</td></tr>
<tr><th scope="row"><code>my_routes</code></th><td>Through the connector on the web: lists your saved routes with their tags and whether each is fixed (narrowed by a tag or by words in the name, tags or streets, or the archived ones instead), or opens one by name ("my commute") as a draft to read or revise (a fixed route with closures on its line comes
with the suggestion to plan it again around them); opening one counts as opening it in the app. It never changes My routes. A connection allowed before this tool existed cannot read them until you disconnect and connect again. On your own computer the site refuses it.</td></tr>
<tr><th scope="row"><code>my_drafts</code></th><td>Lists the routes the assistant planned for you and you have not saved, the newest version of each, newest first: name, miles, ride type, when it was made, days left and link, narrowed by words in the name if you ask, or the archived ones instead. So a recent one-off ("the sandwich shop loop from Tuesday") can be found again. <code>plan_route</code>, <code>plan_metro_loop</code> and <code>revise_route</code> take an optional name for the draft, the name Load route shows. <code>plan_route</code>
and <code>revise_route</code> also take details for a stop (a shopping list, an interval set), which go into the
draft and its link and show on the stop's card in Ride.</td></tr>
<tr><th scope="row"><code>archive_draft</code></th><td>Archives a draft and every revision of its route: it leaves the app's Load route and <code>my_drafts</code>, and still goes a week after it was made (our default). Asked with archived false, it restores one. It never touches My routes. <code>plan_route</code>, <code>plan_metro_loop</code> and <code>open_link</code> take <code>test: true</code> for a plan that only checks RouteMaker, not one you asked for: its draft is archived as it is made, and its revisions stay archived.</td></tr>
<tr><th scope="row"><code>open_link</code></th><td>Picks up a route from a RouteMaker link you paste: the app's address after you changed a route, a saved route opened in the app, or a shared route's link.</td></tr>
<tr><th scope="row"><code>save_route</code></th><td>On the web, saves a draft to My routes, with tags if you give them, and, when it replaces a saved route you name, archives that one once the new one is saved; on your own computer, writes it as a GPX file. Only when you say so. When your account is full, the save deletes the route archived longest and the assistant tells you which; with none archived, it offers to archive the route you have gone longest without opening, and deletes nothing itself. Asked for a fixed route, it saves the exact line: never re-routed, though a closure
on its line offers Update route. Otherwise it saves the route by its via points (our default).</td></tr>
<tr><th scope="row"><code>organize_route</code></th><td>Through the connector on the web: tags, archives or restores one of your saved routes. It never renames or deletes one. Only when you say so.</td></tr>
<tr><th scope="row"><code>gpx_route</code></th><td>Gives a draft as a GPX track: a file on your computer, or a download link on the web.</td></tr>
<tr><th scope="row"><code>route_picture</code></th><td>Through the connector on the web, when you ask for a picture: the draft's map and graphs (on a Mass Ride, its flow and corkers too) as one image, with a link to share that works while the draft is kept.</td></tr>
<tr><th scope="row"><code>cue_cards</code></th><td>Through the connector on the web, when you ask for turn cues as images: phone-sized images, as Plan's cue sheet image, each row the miles, an arrow, the turn and the road, with stops by number or by the names you give. Dark images for a night ride if you ask. A long route takes several images, Part 1 of N; the last holds the credits.</td></tr>
<tr><th scope="row"><code>draft_route_post</code></th><td>Site admins only, on the web: writes a Featured routes post as a draft around a draft route or a line to follow, for an admin to publish (see <a href="#mcp-posts">below</a>).</td></tr>
<tr><th scope="row"><code>draft_network_post</code></th><td>Site admins only, on the web:
writes a Network and advocacy post as a draft: an analysis with a summary, sections, maps and charts, and data
files to download (CSV, GeoJSON or JSON), for an admin to publish (see <a href="#mcp-network-posts">below</a>).</td></tr>
<tr><th scope="row"><code>mark_closed</code>, <code>extend_closure</code>, <code>end_closure</code> and
<code>agent_closures</code></th><td>Site admins only, on the web, for the park-closure agent: close a stretch
named in a park agency's alert, extend it a day while the alert stays, end it once the alert is gone, and list the
agent's closures in force or to come. They extend, end and list only the agent's own closures.</td></tr>
<tr><th scope="row"><code>plan_metro_loop</code></th><td>Builds a loop of about a target length, 5 to 200 mi [8 to 322 km], that stays within a set distance of a Metro station, 5 mi [8 km] unless you say otherwise.</td></tr>
</tbody>
</table>
</div>
<div class="table-wrap" tabindex="0" role="region" aria-label="plan_route in detail">
<table id="plan-route">
<caption>plan_route in detail</caption>
<thead><tr><th scope="col">Part</th><th scope="col">What it does</th></tr></thead>
<tbody>
<tr><th scope="row">Points</th><td>2 to 200 places, station names or coordinates. A Rebalance Ride or a loop of a set length takes the start alone; Rebalance Ride
finds the crowded dock and one that needs bikes. Bikeshare, Walk and the transit ride types take a start and an end, with no
stops or via points. A town typed by name, such as "Leesburg, VA", is found ahead
of same-named streets and shops; with its state, at any distance (our default). <code>exact_points</code> ("start", "end", "vias" or a point's number)
keeps those points exactly where they are, as Plan's Exact spot box does.</td></tr>
<tr><th scope="row">Loops</th><td>As a loop if asked, or as one of about a length you name, 3 to 100 mi [5 to 161 km], from the start alone
(<code>loop_miles</code>, not on Run); on Mountain Goat, as hilly as that length allows. Not on Bikeshare, Rebalance Ride, Mass
Ride, Walk or the transit ride types.</td></tr>
<tr><th scope="row">Figures</th><td>Distance, time, climbing and the share on each stress level; the bikeshare or
transit plan on those ride types; the unpaved miles; the minutes waiting at signals and stop signs; the miles,
minutes, climb and busy miles between stops (for food, water or an overnight stop); and where the steep grades and
hazards such as cobbles, rails and ferries are.</td></tr>
<tr><th scope="row">What it rides</th><td>Its roads in order with miles, stress level and any scenic designation;
where it is at LTS 3 or above (leaving out a busy bit of 0.1 mi [160 m] or less at a Metro station end, our default);
its very-high-stress junctions; and small detours where it leaves a road and comes back to it.</td></tr>
<tr><th scope="row">Closures and notices</th><td>The closures on and around the route, with a warning whenever the
route rides through one (a blocked bike lane is listed, not warned about), naming any stop or via point on a closed
stretch; the notices to check at the ride's time, such as park alerts and deer-management closures; and the permits
and planned work along it (DDOT permits, DDOT ProTrack+, DC Water, WSSC Water) that may close the road or bike lane in
their window, with miles, source and link. Those are never routed around.</td></tr>
<tr><th scope="row">Metro</th><td>Can check the distance from Metro and add stations where the route strays.</td></tr>
<tr><th scope="row">Training</th><td>Where efforts can run with no stop, signal, busy crossing, sharp turn, descent or
LTS 4 road; how many sets fit in one session; and which climbs suit up-and-back repeats.</td></tr>
<tr><th scope="row">Errands</th><td>For an alleycat or errands, keeps the start and finish and rides the checkpoints
between in the quickest order.</td></tr>
<tr><th scope="row">Mass Ride</th><td>Takes the ride size; says what that size needs, the narrowest point, the narrow
stretches by street and the corkers, so an assistant can move a via point onto a wider street and plan again.</td></tr>
<tr><th scope="row">Options</th><td>Time the route at your own pace; weigh waits at lights and stop signs more than
the ride type does (up to five times); set how many seconds of riding each turn counts as (0 to 60); leave out a road; follow a line you already have.</td></tr>
<tr><th scope="row">Alternatives</th><td>Up to 3 other routes its search found at the same settings, each as its own
draft with its extra miles and minutes against the chosen route; <code>revise_route</code> offers them too. Past 19 mi
[30 km] in straight lines, the other calm corridors through the trip's middle instead, each named by its way there,
found in the time left after the plan. When none is found, the answer says no other route was found.</td></tr>
<tr><th scope="row"><code>think</code></th><td>For a trip that can wait, looks longer for a calmer route; the assistant
asks again later. A calmer route it finds comes with any other calm corridors as alternatives. Not with Alternatives
or the best order of stops.</td></tr>
</tbody>
</table>
</div>

</div></details>
"""

ADVOCACY = f"""<h2 id="advocacy">Advocacy: making the case for a change</h2>
<p>These tools help you show how a proposed change to a street or trail would help riders, with numbers from
RouteMaker's own ratings and each answer's weak points said alongside them, so the case holds up when someone pushes
back. They read and plan only: nothing is saved or kept as a draft.</p>
{fig.GAPS}
<details class="more"><summary>More: Advocacy tools</summary>
<div class="more-body">

<div class="table-wrap" tabindex="0" role="region" aria-label="Advocacy tools">
<table>
<caption>Advocacy tools</caption>
<thead><tr><th scope="col">Tool</th><th scope="col">What it does</th></tr></thead>
<tbody>
<tr><th scope="row"><code>what_if</code></th><td>Tests a proposed change before you argue for
it: a street made calmer between two points (a protected lane), a new link that is not there today (a bridge, a
trail connector), or an intersection made calm to cross (a signal, a beacon, a refuge island), with that
intersection's level today, rated by our raters or estimated by our trained model. For 1 to 3 trips it gives today's calm route and the best calm route through the
change, with the change rated at the level you give (stress level 1 unless you say otherwise) and every other street
as today: miles, minutes, miles on stress level 3 and up and on 4 and up, before and after. It also says what the
stretch rates today, and what the numbers do not show. It is the best case by design: the change's own junctions are
taken as crossable at its level. A trip the change does not help says so. Asked for, it also draws one picture
to share or print (on the web): the change in green, each trip's calm route today in gray and with the change in
blue (dashed gray and solid blue, so they read apart in black and white), a line of figures a trip, and the
best-case caveat. Nothing is kept as a draft.</td></tr>
<tr><th scope="row"><code>corridor_report</code></th><td>Reads a street block by block, in each direction: the
road, its stress level and the bike facility you have on it (none, lane, protected or path), counting a one-way
street's contraflow lane when you ride against the traffic, and any protected lane or path mapped as a way of its own
beside the road. It lists the gaps with no facility on or beside the road, every signal, stop sign and busy crossing
with its mile and position, and miles by facility, signals a mile and signals close together. The positions let
your assistant match your own stops from your ride data, which stays with you. It marks the blocks whose rating rests
on an assumed speed or traffic count.</td></tr>
<tr><th scope="row"><code>studies</code></th><td>Published studies to cite on kinds of street and facility:
protected lanes and injury risk, intersection designs and drivers turning across riders, signals and stops, who would
ride, and networks of calm streets. Each comes with its citation and link, how it was done, what it found, and its
weak spot, to say alongside it. Studies of kinds of street only, never crash records of one particular
road.</td></tr>
<tr><th scope="row"><code>who_lives_along</code></th><td>The Census Bureau's American Community Survey
2020-2024 five-year figures {c("census_acs5")} for the census tracts within 0.25 mi (up to 1 mi if asked) of a
street or corridor given as 2 to 20 points, next to their county, state and the whole US: people, how workers get to work (drive,
transit, bike, walk, work from home), households with no car, and median household income (for the tracts, their
medians averaged by households, which is not a true median). Figures only, nothing said about a neighborhood, and
with what they cannot show, such as that few car commutes come with density and transit as much as with bike
lanes. US only.</td></tr>
<tr><th scope="row"><code>gaps_near</code></th><td>The gaps that split the calm streets (LTS 2 or calmer)
near a spot into islands: an intersection that is hard to cross (a busy road with no calm crossing, or a junction
of quiet streets rated or estimated hard), or a short busy stretch (up to about a third of a mile, our default) between two
islands. A street ridden straight on through a junction is not split there. Each gap gives the intersections at it as
our raters rated them (control, and the level and wait to cross, to turn left and to go along) or our trained model
estimated them (no waits, and no level to go along). Ranked by the calm miles of the smaller island it would join, per mile of fix, with a crossing
counted as 0.05 mi of fix and islands under a quarter mile left out (our defaults, unmeasured), after Furth, Mekuria
and Nixon's study of calm islands {c("furth2016", "rm_gap_list")}. Each gap names its busy roads and their level, counts the homes and
jobs within half a mile of it, and gives the line of the fix, which <code>what_if</code> can then test with real
trips. Roads only, nothing said about a neighborhood; it says that miles joined are not riders.</td></tr>
</tbody>
</table>
</div>

</div></details>
"""

METRO_LOOP = f"""<h2 id="metro-loop">Loops near Metro</h2>
<p>One tool builds a loop of about the length you ask for that stays near Metro, so you can bail out
by train. Distances to Metro are in a straight line, from the same station file the map uses {c("dc_metro_entrances")}.</p>
{fig.MCP_LOOP}
<ul>
<li>The loop is centered on DC unless you name another center or a start.</li>
<li>On Everyday it plans at traffic slider 80, low stress, unless you ask otherwise; other ride types
keep their own starting setting. Mass Ride and the two-point ride types do not plan loops.</li>
<li>The site plans at most 124 mi [200 km] of straight lines between points (our default), so past about 150 mi
[241 km] the ring is kept smaller and the loop comes out short. The answer says so.</li>
<li>A point the loop reaches only by going out and back is moved to where the spur leaves the loop.</li>
</ul>

"""

REACH = f"""<h2 id="reach">What it can and cannot see</h2>
<p>On the web, the assistant can plan routes, save the ones you ask for, and read, tag or archive your saved routes
when you ask. It never renames a route or deletes one by itself. Run on your own computer, it can only plan and write
GPX files.</p>
{fig.MCP_REACH}<ul>
<li><strong>Sign-in on the web.</strong> The connection uses OAuth 2.1 {c("oauth21_draft")}, still an IETF draft, with PKCE
{c("rfc7636")}: your assistant app finds the sign-in through the metadata at
<code>/.well-known/oauth-protected-resource</code> {c("rfc9728")} and
<code>/.well-known/oauth-authorization-server</code> {c("rfc8414")}, registers itself at
<code>/oauth/register</code> (dynamic client registration {c("oauth21_draft")}), sends you to <code>/oauth/authorize</code>, where
you sign in to RouteMaker as usual and choose Allow, and trades the code at <code>/oauth/token</code>. Only the
authorization-code and refresh-token grants are offered, the PKCE method must be S256, and the one scope is
<code>routes</code>.</li>
<li><strong>Tokens.</strong> RouteMaker keeps only SHA-256 fingerprints of the code and the tokens, never the
tokens themselves. A sign-in code lasts 5 minutes and an access token an hour; the refresh token is replaced at each
use and lasts 30 days from then, so a connection unused for 30 days has to be connected again (our defaults). A
refresh token used twice within a minute (two chats at once) gets the same new pair; used again later, it ends the
connection.</li>
<li><strong>What a connection may do</strong> was widened twice, and a connection keeps what it was allowed when you
chose Allow: one allowed before the connector could read routes cannot read them, and an older one cannot tag,
archive or replace them (a save to a full account is then refused rather than deleting an archived route), until you
disconnect it and connect again.</li>
<li><strong>On your own computer</strong>, the server does not sign in, so it cannot save to My routes: it plans
and writes GPX files. To keep a route, open its link and press Save in the app.</li>
<li><strong>Test plans.</strong> Plans an assistant makes only to test the app are archived and left out of Load
route.</li>
<li><strong>Site admins</strong> can also have the connector write a Featured routes post, always as a draft that
only admins see. Publishing it is still an admin's choice in the admin, and the connector cannot change a post once
it has left draft.</li>
<li><strong>Your conversation</strong> is between you and your assistant app, under that app's own terms.
RouteMaker sees the routes it is asked to plan, as it does for the app.</li>
</ul>

"""

CONNECT = fr"""<h2 id="connect">Connecting an assistant</h2>
<p>Most riders want the connector: add RouteMaker on claude.ai or the Claude app, sign in, and it
plans routes and saves the ones you ask for. Running the server yourself plans the same routes but only writes GPX
files. The table compares the two.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="The two ways to connect, compared">
<table>
<caption>The two ways to connect, compared</caption>
<thead><tr><th scope="col"></th><th scope="col">On the web (claude.ai and phone apps)</th><th scope="col">On your own computer</th></tr></thead>
<tbody>
<tr><th scope="row">What you need</th><td>A RouteMaker account</td><td>A copy of the code and Python 3.11 or later</td></tr>
<tr><th scope="row">How it signs in</th><td>RouteMaker's sign-in, then Allow</td><td>It does not sign in</td></tr>
<tr><th scope="row">Saving to My routes</th><td>Yes, when you ask</td><td>No: GPX files only. Open the route's link and press Save in the app</td></tr>
<tr><th scope="row">Time per request</th><td>About a minute; a long loop may stop after fewer plans</td><td>As long as your assistant waits; a long loop can take a few minutes</td></tr>
<tr><th scope="row">Drafts kept</th><td>A week (our default), listed in the app's Load route</td><td>While the assistant's session lasts</td></tr>
<tr><th scope="row">GPX</th><td>A download link, while the draft is kept</td><td>A file on your computer</td></tr>
<tr><th scope="row">Turning it off</th><td>Settings &gt; Account &gt; AI assistants &gt; Disconnect</td><td>Remove the server from your assistant</td></tr>
</tbody>
</table>
</div>
<h3 id="mcp-web">On claude.ai and the Claude phone apps</h3>
<ol>
<li>In Claude, open the <strong>Connectors</strong> page, choose <strong>+ Add</strong>, then
<strong>Add custom connector</strong> {c("claude_connectors")}.</li>
<li>Name it RouteMaker and give the address you open RouteMaker at, followed by <code>/mcp</code>
(for example <code>https://routes.example.org/mcp</code>).</li>
<li>Choose <strong>Connect</strong>. RouteMaker's sign-in opens: sign in as usual and
choose <strong>Allow</strong>.</li>
</ol>
<p>Settings &gt; Account &gt; AI assistants lists each connected assistant with a Disconnect
button.</p>
<p>The assistant can then plan routes and save the ones you ask for to My routes.</p>
<h3 id="mcp-posts">Featured routes posts, for site admins</h3>
<p>Signed in as a site admin, the connector also lets you ask the assistant to write a Featured
routes post (title, about, who it is for, season, and highlighted sections with their miles) and send
it to the site {c("rm_connector")}. The post always lands as a draft: only admins see its page, and you
publish it yourself in the admin under <strong>Status &gt; Published</strong>, where you can change
anything first.</p>
<ul>
<li>The route is a draft the assistant planned or opened from a link, or a line to follow, such as a
ride's GPX track, planned the way the app plans an opened file.</li>
<li>The admin's own checks apply: the route needs its planned figures, and one that starts, ends or
stops in your Home circle is refused.</li>
<li>Asking again with the same post address (the end of its <code>/routes/</code> link) and replace
rewrites that draft. Without replace, a draft
already there, such as one you started in the admin, is left alone. Once a post has left draft, the
connector cannot change it.</li>
<li>Photos: up to 20, each described with alt text, an optional caption and its section.</li>
<li>Each photo gets an upload link: a JPEG of at most 2048 px a side and 900 KB, sent once, within 24 hours, while the
post is a draft, with the spot it was taken when the file has none.</li>
<li>A photo not sent waits on the draft's page, under <strong>For admins</strong>, <strong>Photos</strong>, for an
admin to add its file. Asking again with replace swaps the photos still waiting for the new descriptions; photos
already added stay.</li>
<li>Disconnecting the assistant in Settings ends it.</li>
</ul>
<h3 id="mcp-network-posts">Network and advocacy posts, for site admins</h3>
<p>Network and advocacy, at /network/ on the site, is the blog for analyses of the bike network, such as
which streets and crossings hold back the calm streets, grouped by region. The connector can write one as a draft
with <code>draft_network_post</code>, under the same rules as Featured routes posts: always a draft, replace to
rewrite it, and nothing once it has left draft.</p>
<ul>
<li>The assistant describes each map or chart (alt text, an optional caption, and the section it goes under) and
each data file (its name and title), and gets an upload link for each. It sends a figure as a PNG or JPEG of at most
4 MB, or a file as CSV, GeoJSON or JSON of at most 5 MB, once, within 24 hours, while the post is a draft. Text,
dates and camera details in a picture are removed.</li>
<li>A figure can also name one of the post's data files and a view of it (areas or points on a map, or bars), so
the page draws it live, with a switch back to the picture.</li>
<li>A figure or file not sent waits on the draft's page, under <strong>For admins</strong>, for an admin to send
it.</li>
<li>A section's text is plain: a blank line starts a paragraph, a line starting <code>## </code> a subheading, and lines
starting <code>- </code> a bulleted list; <code>[text](/network/slug)</code> or
<code>[text](https://...)</code> is a link. Each section's link comes from its heading.</li>
<li>A section can name the place it is about, as a point or a line, with a short marker such as 1 or A. The post then
opens with a map you can zoom, showing every such place with its marker, and beside it the places ranked, each a
card with its level, a few short facts and the trips a fix gains. Choosing one zooms the map to it and opens its
words and a Google Street View link; other sections are folds after the list.</li>
<li>Rewriting a draft keeps figures already sent where they were. To move or remove one, the assistant sends
<code>drop_figures</code> with the rewrite: every figure is deleted, and each is described and sent again.</li>
</ul>
<h3 id="mcp-local">On your own computer (Claude Desktop, Claude Code and others)</h3>
<p>The server needs Python 3.11 or later and a copy of the repository; it uses nothing beyond Python
itself. Add the server to your assistant with these settings:</p>
<ul>
<li><code>ROUTEMAKER_BASE_URL</code>: the address you open RouteMaker at. Route links are built from
it.</li>
<li><code>ROUTEMAKER_ROUTES_DIR</code> (optional): where GPX files go, <code>~/RouteMaker-routes</code>
unless set.</li>
<li><code>ROUTEMAKER_BASIC_AUTH</code> (optional): <code>user:password</code> for a site behind a
password.</li>
</ul>
<p>For Claude Code the command is:</p>
<pre><code>claude mcp add routemaker \
  -e ROUTEMAKER_BASE_URL=https://routes.example.org \
  -- python3 /path/to/RouteMaker/mcp/routemaker_mcp.py</code></pre>
<p>Claude Desktop and other apps take the same command, path and settings in their own configuration.
The <a href="https://github.com/Macrophage87/RouteMaker/blob/main/mcp/README.md">server's README</a> {c("rm_mcp_server")} has a Claude Desktop example, including
Windows with the copy in WSL.</p>

"""

LIMITS = f"""<h2 id="limits">Limits</h2>
<p>The planner works in DC, Maryland, Delaware, Virginia, West Virginia, most of Pennsylvania, South Jersey
and Southwest Florida (not joined to the rest, so no route goes between). A long loop can take a while: up to a minute per request on the web, a few minutes on
your own computer.</p>
<ul>
<li><strong>Coverage.</strong> Points outside the areas the site serves are refused.</li>
<li><strong>Time on the web.</strong> One tool call aims to end within 55 seconds (our default). A long loop may be planned in fewer rounds; the answer says when it stopped early,
and asking for a revision can still fix it. A plan of a long ride has up to 50 seconds, and up to 5 more to rate
the route it found {c("rm_connector")}.</li>
<li><strong>Time on your own computer.</strong> One route request may wait 120 seconds (our default), and a long ride at
Trailmaxxing's top may plan for 90. If the
assistant gives up first, raise its tool timeout (Claude Code: <code>MCP_TOOL_TIMEOUT=600000</code>, in
milliseconds) or ask for fewer plans.</li>
<li><strong>Calls sent together.</strong> Their place searches wait their turn, about 4 seconds in all per request
(our default). A busy route planner is waited out once, for the time it asks, at most 3 seconds on the web and 30 on
your own computer; past that the assistant is told to try again shortly. When the planner is busy, a trip over 19 mi
[30 km] in straight lines waits behind shorter ones: the assistant is told at once to ask again in 15 seconds. After
90 seconds of waiting it no longer gives way to shorter plans, though a ride over 93 mi [150 km], or a long one at
Trailmaxxing's top, still waits for the site's one long-ride slot (our defaults).</li>
<li><strong>Changes in between.</strong> If closures or the map change between planning and opening the route in
the app, a route planned again may differ a little. A saved route keeps the line exactly as planned.</li>
</ul>
"""

html = page(
    "assistants",
    "AI assistants",
    "How to plan, revise and save RouteMaker routes from an AI assistant such as Claude, through the Model Context Protocol.",
    "".join([
        INTRO,
        WHAT,
        ASKING,
        TOOLS,
        ADVOCACY,
        METRO_LOOP,
        REACH,
        CONNECT,
        LIMITS,
    ]),
    REFS,
)
