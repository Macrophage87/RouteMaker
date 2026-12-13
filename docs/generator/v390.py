"""v0.39.0: Network and advocacy, a second blog beside Featured routes (the owner, 2026-12-12:
"the infrastructure within the blog, but a separate blog for bike advocacy and network analysis").
Posts are analyses built around maps, charts and data files (core.network_posts), and an instance
admin's assistant can draft one (`draft_network_post`).

Ride mode watches a share bike's planned docks with live counts (frontend lib/dockWatch.ts; Stephen, 2026-12-12).
Go's party size on the share-bike ride types (frontend PartySize.tsx; Stephen, 2026-12-12).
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
         """ A route's time on a sidewalk is figured at 6 mph [10 km/h], and every ride type counts that time
    when choosing a route: a stretch of sidewalk longer than about 330 ft [100 m] costs the minutes it takes at 6 mph,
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
}


# Done (Stephen, 2026-12-13, after a 14-stop alleycat: "sometimes the actual location might differ a little from the
# point such as large areas and you'll be off that point. We should be able to mark it complete."): one button on Ride's
# Next line marks the next stop reached where you are; a stop's pin offers Mark done, out of order too. Done took the
# place of Skip this stop in More (frontend lib/rideStops.ts).
R_DONE = {
    "using": [
        ("""with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM".""",
         """with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM". At the end of the Next line, <strong>Done</strong> marks that stop reached
where you are, for a big place such as a park or a market whose pin is away from where you stopped: the next stop
becomes the following one at once, and the ride plans again from where you are through the stops left, in their
order (on a fixed route the line stays as it is). A screen reader hears it as "Mark Union Market done". Pressing a
stop's pin on the map shows its name with <strong>Mark done</strong> and Close under the Next line; Mark done on a
later stop counts it reached out of order, as staying by it does (below): the stops before it stay, and the ride
plans again at once with the stops left in the quickest order.""", 1),
        ("""hears the button as Detour with "or change stop 2" at the end; <strong>Skip this stop</strong> is in More.</li>""",
         """hears the button as Detour with "or change stop 2" at the end.</li>""", 1),
        (""" With a stop ahead, <strong>Skip this stop</strong> shows a skip mark with the
stop's number under it. These three are hidden""",
         """ These two are hidden""", 1),
        ("""such as "Less traffic: plan again from here" and "Skip stop 2, Union Market",""",
         """such as "Less traffic: plan again from here",""", 1),
        ("""Skip this stop skips the start, and if no way there is found, it says so and the ride goes
on as with Join from here.""",
         """<strong>Done</strong> on the Next line marks the start reached where you are, and the ride plans on from
there; if no way there is found, it says so and the ride goes on as with Join from here.""", 1),
    ],
    "accessibility": [
        ("""The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM".""",
         """The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM", and its Done button as "Mark Union Market done". A stop's pin on the map is a button named
for the stop ("Stop 3, Botanic Garden."); pressing it offers Mark done under the Next line.""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 39, 0):
        return html
    for old, new, n in [*FIXES.get(name, []), *R_DONE.get(name, [])]:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
