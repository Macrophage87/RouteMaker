"""v0.39.0: Network and advocacy, a second blog beside Featured routes (the owner, 2026-12-12:
"the infrastructure within the blog, but a separate blog for bike advocacy and network analysis").
Posts are analyses built around maps, charts and data files (core.network_posts), and an instance
admin's assistant can draft one (`draft_network_post`).

Ride mode watches a share bike's planned docks with live counts (frontend lib/dockWatch.ts; Stephen, 2026-12-12).
Go's party size on the share-bike ride types (frontend PartySize.tsx; Stephen, 2026-12-12).
Go starts on: one select at the top of the ride type list for Go's default (the owner, 2026-12-12).
"""

import common

_ROW = """<tr><th scope="row"><code>draft_network_post</code></th><td>Instance admins only, on the web:
writes a Network and advocacy post as a draft: an analysis with a summary, sections, maps and charts, and data
files to download (CSV, GeoJSON or JSON), for an admin to publish (see <a href="#mcp-network-posts">below</a>).</td></tr>"""

_SECTION = """<h3 id="mcp-network-posts">Network and advocacy posts, for instance admins</h3>
<p>Network and advocacy, at /network/ on the site, is the blog for analyses of the bike network, such as
which streets and crossings hold back the calm streets, grouped by region. The connector can write one as a draft
with <code>draft_network_post</code>, under the same rules as Featured routes posts: always a draft, replace to
rewrite it, and nothing once it has left draft.</p>
<ul>
<li>The assistant describes each map or chart (alt text, an optional caption, and the section it goes under) and
each data file (its name and title), and gets an upload link for each. It sends a figure as a PNG or JPEG of at most
4 MB, or a file as CSV, GeoJSON or JSON of at most 5 MB, once, within 24 hours, while the post is a draft. Text,
dates and camera details in a picture are removed.</li>
<li>A figure or file not sent waits on the draft's page, under <strong>For admins</strong>, for an admin to send
it.</li>
</ul>
"""

FIXES = {
    "assistants": [
        # A long ride at Trailmaxxing's top has 90 s (core/routing.py LONG_CALM_RIDE_BUDGET_S).
        ("""Each plan of a long ride can take up to a minute. On the web a request""",
         """Each plan of a long ride can take up to a minute, or a minute and a half for one at
Trailmaxxing's top. On the web a request""", 1),
        ("""instance admins get five more on the web.""",
         """instance admins get six more on the web.""", 1),
        ("""an admin's <code>draft_route_post</code> writes a draft post that only admins see.""",
         """an admin's <code>draft_route_post</code> and <code>draft_network_post</code> write draft posts that only
admins see.""", 1),
        ("""Instance admins can also have it write draft Featured routes posts.""",
         """Instance admins can also have it write draft Featured routes and Network and advocacy posts.""", 1),
        # Beside draft_route_post in What an assistant can do: the Advocacy tools read and plan only.
        ("""for an admin to publish (see <a href="#mcp-posts">below</a>).</td></tr>
""",
         """for an admin to publish (see <a href="#mcp-posts">below</a>).</td></tr>
""" + _ROW + "\n", 1),
        ("""<li>Disconnecting the assistant in Settings ends it.</li>
</ul>
<h3 id="mcp-local">""",
         """<li>Disconnecting the assistant in Settings ends it.</li>
</ul>
""" + _SECTION + """<h3 id="mcp-local">""", 1),
    ],
    # A share bike's planned docks watched with live counts (frontend lib/dockWatch.ts; Stephen, 2026-12-12).
    "using": [
        # One "Go starts on" select at the top of the ride type list, not a button under every card (the owner,
        # 2026-12-12: "The extra spot for make go's default is making things more spread out").
        ("""<li><strong>Make Go's default</strong> under a ride type's card, your own too, makes it what Go starts on; the
button then reads <strong>Go's default</strong>, and pressed again, Go starts on Default. The ride summary offers Make
Go's default too, for the ride type you rode, where it is not Go's already.""",
         """<li><strong>Go starts on</strong>, at the top of the ride type list, picks what Go starts on: Default, a ride
type, or one of your own. The ride summary offers <strong>Make Go's default</strong> too, for the ride type you rode,
where it is not Go's already.""", 1),
        ("""Stopping by a dock for a while marks the bike as docked; <strong>Restart the time</strong> starts the
count again.</li>""",
         """Stopping by a dock for a while marks the bike as docked; <strong>Restart the time</strong> starts the
count again. The ride also checks the planned docks' live counts about once a minute: on the walk to the first
dock, if it runs out of your kind of bike, the trip is planned again from a dock that has one; on the way to the
last dock, if it fills up, the ride ends at the closest dock with room instead and the walk on starts from there.
Each is said and shown once.</li>""", 1),
    ],
    # A party on share bikes (frontend PartySize.tsx, core/bikeshare.py `party`; Stephen, 2026-12-12).
    "ride-types": [
        ("""with e-bike counts.</p>""",
         """with e-bike counts.</p>
<p>Riding together: in Go, the party size (👥 and a number, with − and +; 1 to 8 people, 1 unless you change it)
shows under the ride types on Bikeshare, Bikeshare + transit and Rebalance Ride, and each tap plans again. The plan then takes a bike only from a dock with one of
your kind for each of you, and returns them only to a dock with a free slot for each; a party of two or more starts at a
dock, not at an e-bike outside one. On the ride, a planned dock left with fewer bikes or free slots than your party is
treated as an empty or full one, and Ride to the nearest dock looks for room for all of you. It travels in the route's
link.</p>""", 1),
    ],
    # The chart's junction marks in their stress colors (frontend chartParts.tsx JunctionMark; the owner, 2026-12-12:
    # "keep the true colors, basically LTS 3 and 3.5 get the triangle, LTS 4+ gets the diamond. I like the hollow.").
    "stress": [
        # Long sidewalk runs are ranked at the 6 mph they are timed at, on every ride type (core/refine.py
        # `sidewalk_time_s`; the owner, 2026-12-12: "Why doesn't default count that time, that's the point of making
        # it slower?").
        (""" A route's time on a sidewalk is figured at 6 mph [10 km/h].""",
         """ A route's time on a sidewalk is figured at 6 mph [10 km/h], and every ride type on a bike counts that time
    when choosing a route: a stretch of sidewalk longer than about 330 ft [100 m] costs the minutes it takes at 6 mph
    [10 km/h],
    so a route about as calm that gets there sooner wins, and a shorter connector costs nothing extra.""", 1),
        ("""Just
      above the stress chart, a rated junction is a small dot in its level's stress color, as on the map. A junction
      no one has rated yet keeps the old marks: an orange triangle for a higher stress junction and a red diamond for a
      very high stress junction.""",
         """Just
      above the stress chart, each marked junction is drawn in its level's stress color: a triangle for LTS 3 to 3.5
      and a diamond for LTS 4 or more. It is filled where riders rated it, and hollow where no one has yet and the
      planner estimated it. Ride's graph of the road ahead marks junctions the same way.""", 1),
    ],
    "architecture": [
        # The app's own limit for a route request (frontend lib/api.ts ROUTE_TIME_LIMIT_MS, 105 s) and gunicorn's
        # (GUNICORN_TIMEOUT in docker/api-entrypoint.sh, 100 s).
        ("""The app gives a route request 65 seconds, just over the server's own limit,""",
         """The app gives a route request 105 seconds, just over the server's own limit of 100 (a long ride at
Trailmaxxing's top may plan for a minute and a half),""", 1),
        ("""Nothing about the reader is kept:
the pages are the same for every reader.</li>""",
         """Nothing about the reader is kept:
the pages are the same for every reader.</li>
<li><strong>Network and advocacy.</strong> A second blog, at /network/, for analyses of the bike network grouped by
region, with an Atom feed at /network/feed.xml. Its pages are made whole by the server as Featured routes' are, with
no script. Each post's maps and charts are kept as PNG or JPEG with only what draws the picture, and its data files
(CSV, GeoJSON or JSON) download as they were sent.</li>""", 1),
        # A long ride at Trailmaxxing's top is refined leg by leg too (the owner, 2026-12-12:
        # Trailmaxxing is what we use for long rides).
        ("""is refined leg by leg past 19 mi [30 km]. A route can have 2 to 25""",
         """is refined leg by leg past 19 mi [30 km], long rides over 93 mi [150 km] included. A route can have
2 to 25""", 1),
    ],
    # A path beside a road takes that road's right of way (core/routing.py `beside_ranks`, routemaker/junction_delay.py
    # `delay_at`; #1686; the owner, 2026-12-12).
    "routing": [
        ("""turning onto one, or coming off a path</th>""",
         """turning onto one, or coming off a path that runs beside no road (see below)</th>""", 1),
        ("""<p>Junctions a few yards apart, such as the two halves of a divided road, count once, at the dearest.""",
         """<p>A path beside a road (a side path, a cycle track mapped as its own way, or a sidewalk ridden) takes that
road's right of way: its side streets cost what they cost a rider on the road, at a signal it waits as the road's own
traffic does, and riding straight on back into the road is no give-way (the owner, 2026-12-12: a cycle track runs
"with the same light cycle" as its road). Crossing that road, a park trail, and a path whose road RouteMaker cannot
read still give way. The seconds are the ones above; only which one applies changed.</p>
<p>Junctions a few yards apart, such as the two halves of a divided road, count once, at the dearest.""", 1),
    ],
    # Virginia trails beyond the DC area link to their land managers (routemaker/more_links.py
    # LAND_MANAGERS["virginia"]; #1690).
    # Also the Climbs file of 2026-12-12 (Stephen: "Yes run it"): Virginia's climbs, none in Florida.
    "trails": [
        ("""DC-Baltimore area, the land manager's own page (such as CREW Land &amp; Water Trust) in Florida.</li>""",
         """DC-Baltimore area, the land manager's own page (such as CREW Land &amp; Water Trust) in Florida, and in
Virginia beyond the DC area, where MORE's guide does not reach (such as Virginia State Parks or James River
Park).</li>""", 1),
        ("""In Florida, the
panel links to the trail's land manager instead, such as CREW Land &amp; Water Trust or Florida State Parks.</li>""",
         """In Florida, and in
Virginia beyond the DC area, the panel links to the trail's land manager instead, such as CREW Land &amp; Water Trust,
Florida State Parks or Virginia State Parks. A Virginia trail is matched by its name only, so one whose park the list
does not name has no link.</li>""", 1),
        ("""<p>The climbs data built on November 9, 2026 has 3,820 climbs. Most are small: nine in ten are
Category 5. The region's hills top out at Category 2; nothing reaches Category 1 or HC.</p>""",
         """<p>The climbs data built on December 12, 2026 has 7,234 climbs. By where each starts: 3,942 around
DC and Baltimore, 3,210 beyond them in Virginia and West Virginia's eastern panhandle, and 82 just past
the map's edge. Southwest Florida has none: nothing there is long or steep enough for
Category 5. Most are small: eight in ten are Category 5. One reaches Category 1, on the Blue Ridge;
nothing reaches HC.</p>""", 1),
        ("""<tr><th scope="row">1</th><td class="num">0</td><td>None in the region</td></tr>""",
         """<tr><th scope="row">1</th><td class="num">1</td><td>Skyland Fire Road up Bushytop, Blue Ridge: 3.20 mi [5.15 km] at 12.6%, 2,136 ft [651 m]</td></tr>""", 1),
        ("""<td class="num">2</td><td>From Thurmont up Catoctin Mountain""",
         """<td class="num">40</td><td>Taylor Mountain Road, Blue Ridge: 2.85 mi [4.59 km] at 11.3%, 1,699 ft [518 m]; from Thurmont up Catoctin Mountain""", 1),
        ("""<td class="num">55</td><td>Middlepoint Road""", """<td class="num">249</td><td>Middlepoint Road""", 1),
        ("""<td class="num">385</td><td>Ilchester Road""", """<td class="num">962</td><td>Ilchester Road""", 1),
        ("""<td class="num">3,378</td>""", """<td class="num">5,982</td>""", 1),
        ("""<p>The two Category 2 climbs are both on Catoctin Mountain west of Frederick: one 7.5 mi
[12.1 km] long from Thurmont, gaining 1,207 ft [368 m] at 3.0%, and one 3.5 mi [5.7 km] long from the
west edge of Frederick, gaining 1,073 ft [327 m] at 5.7%. All 55 Category 3 climbs are in the
mountains west of Frederick and along the Blue Ridge.""",
         """<p>Three of the 40 Category 2 climbs start around DC and Baltimore, in the mountains west of
Frederick, such as the 7.5 mi [12.1 km] climb from Thurmont, gaining 1,207 ft [368 m] at 3.0%. The rest
start in Virginia and West Virginia's eastern panhandle: the Blue Ridge, Massanutten and the ridges west
of the Shenandoah Valley. Of the 249 Category 3 climbs, 62 start around DC and Baltimore, in the
mountains west of Frederick and along the Blue Ridge.""", 1),
    ],
    "acknowledgements": [
        ("""<td>Links to trail descriptions and bike rules, Southwest Florida</td><td>Links only</td></tr>""",
         """<td>Links to trail descriptions and bike rules, Southwest Florida</td><td>Links only</td></tr>
<tr><th scope="row">Virginia trail land managers (<a href="https://www.dcr.virginia.gov/state-parks/">Virginia State
Parks</a>, Friends of James River Park, Albemarle County, UVA Facilities, James City County, Frederick County, the
U.S. Forest Service)</th><td>Links to trail descriptions, Virginia beyond the DC area</td><td>Links only</td></tr>""",
         1),
    ],
    # The chart's crossing marks (frontend chartParts.tsx JunctionMark): hollow, in LTS 3's and LTS 4's colors.
    "mass-ride": [
        ("""A crossing of an LTS 2.5 or 3 road gets an orange marker. A crossing
of an LTS 3.5 or higher road, Avoid included, gets a red one.""",
         """A crossing of an LTS 2.5 or 3 road gets a hollow triangle in LTS 3's color. A crossing
of an LTS 3.5 or higher road, Avoid included, gets a hollow diamond in LTS 4's color.""", 1),
    ],
}


# Done (the owner, 2026-12-13: "sometimes the actual location might differ a little from the
# point such as large areas and you'll be off that point. We should be able to mark it complete."): one button on Ride's
# Next line marks the next stop reached where you are; a stop's pin offers Mark done, out of order too. Done took the
# place of Skip this stop in More (frontend lib/rideStops.ts). The same day ("Make sure it's not crowding out the room.
# Also skip triggers a reroute and takes a while"): Done is a small check, the pin's offer takes the Next line's place,
# and nothing waits on a new route.
R_DONE = {
    "using": [
        ("""with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM".""",
         """with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM". At the end of the Next line, a small check (<strong>Done</strong>) marks
that stop reached where you are, for a big place such as a park or a market whose pin is away from where you
stopped: Next, the leg drawn at full strength and the turns move on at once to the following stop along the line you
are riding, which already goes there, so nothing waits for a new route. If you leave the line, the new route it
plans leaves that stop out. A screen reader hears the check as "Mark Union Market done". Pressing a stop's pin on the
map puts its name with <strong>Mark done</strong> and Close in the Next line's place; Mark done on a later stop
counts it reached out of order, as staying by it does (below): it is gone from the map at once and Next stays the
plan's next stop, while the ride works out the quickest order of the stops left and switches to that route when it
is ready. Either way a note says "Marked Union Market done." with <strong>Undo</strong> beside it for about 8
seconds: Undo puts the stop back ahead, and if a new route had already left it out, plans again with it back in the
plan's order.""", 1),
        ("""hears the button as Detour with "or change stop 2" at the end; <strong>Skip this stop</strong> is in More.</li>""",
         """hears the button as Detour with "or change stop 2" at the end.</li>""", 1),
        (""" With a stop ahead, <strong>Skip this stop</strong> shows a skip mark with the
stop's number under it. These three are hidden""",
         """ These two are hidden""", 1),
        ("""such as "Less traffic: plan again from here" and "Skip stop 2, Union Market",""",
         """such as "Less traffic: plan again from here",""", 1),
        ("""Skip this stop skips the start, and if no way there is found, it says so and the ride goes
on as with Join from here.""",
         """<strong>Done</strong> on the Next line marks the start reached where you are: Next moves on to stop 2, and
once you leave the line the new route goes on from where you are without the start; if no way is found, it says so
and the ride goes on as with Join from here.""", 1),
    ],
    "accessibility": [
        ("""The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM".""",
         """The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM", and its check button as "Mark Union Market done". A stop's pin on the map is a button named
for the stop ("Stop 3, Botanic Garden."); pressing it puts Mark done ("Mark Botanic Garden done") and Close in the
Next line's place, moves the focus to Mark done and says its name. When the offer closes, the focus goes back to the
Next line's check, or to Where am I? when no stop is left. The note after marking a stop holds its Undo button while
the focus is on it.""", 1),
    ],
}


# Trip chaining (#1683; the owner: "Ideally we should focus mainly on the next point and put the other routes as
# lower alpha. The next point should be named."): Ride names the next stop on its to-go line, draws the leg to it over
# the faded rest, counts a later stop lingered at, and puts the stops left in the quickest order after one was jumped.
# Applied first in this release: the anchors are the text as v380's layers leave it.
R13_N = {
    "using": [
        ("""gives its name large, with "Stop 2." under it.</li>""",
         """gives its name large, with "Stop 2." under it.</li>
<li>On a route with stops, the map draws the way to the next stop at full strength and the rest of the route
faded (our default), with the next stop's pin ringed and the later ones faded. A ride to one place looks as
before.</li>""", 1),
        ("""(6:42 AM or 18:42): "To stop 2: 1.2 mi, 8 min · 6:42 AM", in your first unit only. A screen
reader hears both units: "To stop 2, 1.2 mi (1.9 km), about 8 min, arriving about 6:42 AM".""",
         """(6:42 AM or 18:42): "Next: Union Market · 1.2 mi, 8 min · 6:42 AM" ("Next: Stop 2 of 5" for a stop
with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM".""", 1),
        ("""seconds it says "GPS is weak: turn cues paused." once and shows Reroute.</li>""",
         """seconds it says "GPS is weak: turn cues paused." once and shows Reroute.</li>
<li><strong>Stops out of order:</strong> stay about 30 seconds at a later stop and it counts; the rest go in the
quickest order. It counts within 165 ft [50 m] of the stop and off the route's line only (our default, unmeasured):
not riding past it, a rest on the line (an interval's rest, a red light), or a stop on the next 0.3 mi [500 m] of the
line. The route is planned again from there at once, the stops you jumped kept and the end kept last (not on Mass
Ride).</li>""", 1),
        ("""(Ride's To stop and To the end show your first unit only)""",
         """(Ride's Next and To the end show your first unit only)""", 1),
    ],
    "accessibility": [
        ("""The to-go line under the turn is read in full: "To stop 2, 1.2 mi (1.9 km), about 8 min,""",
         """The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,""", 1),
        ("""Ride's To stop and To the end in the first unit""",
         """Ride's Next and To the end in the first unit""", 1),
    ],
}



def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 39, 0):
        return html
    for old, new, n in [entry for layer in (R13_N, FIXES, R_DONE) for entry in layer.get(name, [])]:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
