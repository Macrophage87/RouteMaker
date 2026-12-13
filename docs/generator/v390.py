"""v0.39.0: Network and advocacy, a second blog beside Featured routes (the owner, 2026-12-12:
"the infrastructure within the blog, but a separate blog for bike advocacy and network analysis").
Posts are analyses built around maps, charts and data files (core.network_posts), and an instance
admin's assistant can draft one (`draft_network_post`).

Ride mode watches a share bike's planned docks with live counts (frontend lib/dockWatch.ts; Stephen, 2026-12-12).
Go's party size on the share-bike ride types (frontend PartySize.tsx; Stephen, 2026-12-12).
National parks close their trails and unpaved ways to bikes, as federal law (36 CFR 4.30) says
(`pipeline.restricted_areas.nps_closures`).
"""

import common

# The National Park Service's bicycle rule, federal law (36 CFR 4.30; `pipeline.restricted_areas.nps_closures`).
_NPS = common.next_map(
    "0.39.0",
    """<p>From the next map update, national parks follow the National Park Service's bike rule. It is federal
law, not a choice of ours: 36 CFR 4.30 allows bikes in a national park only on its roads and parking areas open to
cars, and on routes the park designates for bikes. So inside a National Park Service park, such as Shenandoah, the C&amp;O
Canal, Rock Creek Park, the George Washington Memorial Parkway, Catoctin Mountain Park or Prince William Forest Park, a
trail, a fire road or another unpaved way closes and leaves the map, unless the map marks it for bikes or it is part of
a bike route. Paved park roads stay open, and so do the C&amp;O Canal towpath, the Mount Vernon Trail, the Rock Creek
Trail and the Capital Crescent Trail, which are mapped as bike paths or bike routes. An unpaved road open to cars stays
open too, except in Shenandoah, whose own rule closes every unpaved road but the Rapidan Fire Road. A short walkway that
joins a street to one of these trails is walked. The road panel names the rule on each closed way.</p>""",
    """<p>National parks follow the National Park Service's bike rule. It is federal law, not a choice of ours:
36 CFR 4.30 allows bikes in a national park only on its roads and parking areas open to cars, and on routes the park
designates for bikes. So inside a National Park Service park, such as Shenandoah, the C&amp;O Canal, Rock Creek Park,
the George Washington Memorial Parkway, Catoctin Mountain Park or Prince William Forest Park, a trail, a fire road or
another unpaved way is closed and left off the map, unless the map marks it for bikes or it is part of a bike route.
Paved park roads stay open, and so do the C&amp;O Canal towpath, the Mount Vernon Trail, the Rock Creek Trail and the
Capital Crescent Trail, which are mapped as bike paths or bike routes. An unpaved road open to cars stays open too,
except in Shenandoah, whose own rule closes every unpaved road but the Rapidan Fire Road. A short walkway that joins a
street to one of these trails is walked. The road panel names the rule on each closed way.</p>""",
)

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
    # National parks: 36 CFR 4.30 (`pipeline.restricted_areas.nps_closures`).
    "routing": [
        ("""A sidewalk leading into the
campus stays closed.</p>
""",
         """A sidewalk leading into the
campus stays closed.</p>
""" + _NPS + "\n", 1),
    ],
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


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 39, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
