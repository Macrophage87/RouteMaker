"""v0.41.0: a Network and advocacy post's headline map (the owner, 2026-12-13: "Have the headline show all the
sections, but make it a zoomable, clickable map that will take you to that particular section's info. Also, use
proper section headings and the like."). A section can carry a map shape and a marker (core.network_posts
clean_shape; frontend/src/post/networkPage.ts), its body takes "## " subheadings and "- " bullets, and
`drop_figures` lets a replace move figures already sent.
"""

import common

R_NETWORK_MAP = {
    "assistants": [
        ("""<li>A figure or file not sent waits on the draft's page, under <strong>For admins</strong>, for an admin to send
it.</li>
</ul>""",
         """<li>A figure or file not sent waits on the draft's page, under <strong>For admins</strong>, for an admin to send
it.</li>
<li>A section's text is plain: a blank line starts a paragraph, a line starting <code>## </code> a subheading, and lines
starting <code>- </code> a bulleted list. Each section's link comes from its heading.</li>
<li>A section can name the place it is about, as a point or a line, with a short marker such as 1 or A. The post then
opens with a map you can zoom, showing every such place with its marker; choosing one goes to its section. The list
of sections under the map has the same links, for keyboards, screen readers and pages without JavaScript.</li>
<li>Rewriting a draft keeps figures already sent where they were. To move or remove one, the assistant sends
<code>drop_figures</code> with the rewrite: every figure is deleted, and each is described and sent again.</li>
</ul>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 41, 0):
        return html
    for old, new, n in R_NETWORK_MAP.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
