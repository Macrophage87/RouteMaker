"""v0.39.0: Network and advocacy, a second blog beside Featured routes (the owner, 2026-12-12:
"the infrastructure within the blog, but a separate blog for bike advocacy and network analysis").
Posts are analyses built around maps, charts and data files (core.network_posts), and an instance
admin's assistant can draft one (`draft_network_post`).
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
        ("""instance admins get five more on the web.""",
         """instance admins get six more on the web.""", 1),
        ("""an admin's <code>draft_route_post</code> writes a draft post that only admins see.""",
         """an admin's <code>draft_route_post</code> and <code>draft_network_post</code> write draft posts that only
admins see.""", 1),
        ("""Instance admins can also have it write draft Featured routes posts.""",
         """Instance admins can also have it write draft Featured routes and Network and advocacy posts.""", 1),
        ("""back. They read and plan only: nothing is saved or kept as a draft.</p>""",
         """back. They read and plan only: nothing is saved or kept as a draft. The last, for instance admins, writes
a draft post for the Network and advocacy blog.</p>""", 1),
        ("""it says that miles joined are not riders.</td></tr>
</tbody>""",
         """it says that miles joined are not riders.</td></tr>
""" + _ROW + """
</tbody>""", 1),
        ("""<li>Disconnecting the assistant in Settings ends it.</li>
</ul>
<h3 id="mcp-local">""",
         """<li>Disconnecting the assistant in Settings ends it.</li>
</ul>
""" + _SECTION + """<h3 id="mcp-local">""", 1),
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
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 39, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
