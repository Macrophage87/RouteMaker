"""v0.42.0 docs changes.

v0.42.0: a Network and advocacy post's places are ranked cards beside its map (the owner chose "map plus ranked
cards", 2026-12-15; core/network_posts.py, frontend/src/post/placeCards.ts). A place with a shape opens with a
Google Street View link there (the owner, 2026-12-15: "add links to Google Streetview for each of these locations";
network_posts.street_view_url, from the shape alone).

v0.42.0: the closure agent reads Montgomery Parks' park pages (core.closure_agent SOURCES). Its
rainout line gives only weather status; a trail's construction closures are posted on the park's own page, so the
Rock Creek Trail bridge between Randolph Hills Park and Dewey Park (September to mid-December 2026) was missed.

v0.42.0: the map key as a filter (beta feedback, 2026-12-15: a toggle for the LTS levels, to see only the protected
routes). Each level in Go's Map key and in Plan's Traffic stress key, and each bike facility in Plan's, fades or shows
that level (with its half step) or facility on the map (the owner, 2026-12-15: "Instead of hidden, reduce the alpha so
the rest pop out"); a hold or Ctrl-click shows only that one, the rest faded (the owner, 2026-12-15); Show all brings
everything back. The mountain-bike trails' legend under their switch in Layers too (the owner, 2026-12-15: "Do this
for MTB trails"): each difficulty fades or shows its trails; the map's corner key stays a passive key. For this visit
only, and each ride starts with everything shown (frontend/src/stressStyle.js mapLevelFilter, FADED_OPACITY).

v0.42.0: the default palette's LTS 1 a pale aqua (#b3e6e0, #9ed3ac before) and 1.5 a brighter
mint (#50d490), and the protected lane's rails dark teal blocks (#115e59, #22b8cf on the dark map; a violet-magenta before):
a beta tester, 2026-12-15, "the LTS 1 and LTS 1.5 are pretty dang similar. The purple dash on the
protected routes is not intuitive, either" (frontend/src/stressStyle.js PALETTES, HALF_PALETTES,
FACILITIES). common.LTS carries LTS 1's swatch.
"""

import common

R_KEY_FILTER = {
    "using": [
        ("""comfortable for everyone" to "Best avoided", and a Metro station's dot, colored by its line.""",
         """comfortable for everyone" to "Best avoided", and a Metro station's dot, colored by its line. Tap a level in
the key, in Go or in Plan's Traffic stress key, to fade it on the map (in Plan, a bike facility too, such as
protected lanes), so the rest stand out, and tap it again or <strong>Show all</strong> to bring it back. Hold a row (or
Ctrl-click it) to show only that one, such as only the protected lanes, with the rest faded, and do it again to show
everything. The mountain-bike trails' key works the same way, under their switch in Layers: tap a difficulty, such as
Level 4 (red), to fade those trails, or hold one to show only that difficulty. It all resets when you reload the page
or start a ride.""", 1),
    ],
    "accessibility": [
        ("""compass shows only while the map is turned away from north.</p>
<h3>Screen-reader detail</h3>""",
         """compass shows only while the map is turned away from north.</p>
<p>Each level in the map key is a button you can press to fade or show it; Shift+Enter shows only that one. A faded
row is dimmed and set in italics, not only recolored.</p>
<h3>Screen-reader detail</h3>""", 1),
    ],
}

R_STRESS_COLOURS = {
    "stress": [
        (
            'stroke="#9ed3ac" stroke-width="3"/></svg>',
            'stroke="#b3e6e0" stroke-width="3"/></svg>',
            1,
        ),
        (
            "On the map: a thin, solid light green line with a dark green edge.",
            "On the map: a thin, solid pale aqua line with a dark green edge.",
            1,
        ),
        ("1.5 a mid green, 2.5 a yellow green", "1.5 a bright mint green, 2.5 a yellow green", 1),
    ],
    "using": [
        (
            "solid purple for a trail, posts for a protected bike lane",
            "solid purple for a trail, teal blocks for a protected bike lane",
            1,
        ),
    ],
}

R_MCPARKS_PAGES = {
    "routing": [
        ("""<li><strong>Other park agencies' trail alerts</strong>: NOVA Parks (the W&amp;OD Trail), the C&amp;O Canal National
Historical Park (by towpath milepost) and Anne Arundel County Recreation and Parks (the B&amp;A Trail) post trail
closures only as words.""",
         """<li><strong>Other park agencies' trail alerts</strong>: NOVA Parks (the W&amp;OD Trail), the C&amp;O Canal National
Historical Park (by towpath milepost), Anne Arundel County Recreation and Parks (the B&amp;A Trail) and Montgomery
Parks (on each park's own page: Rock Creek, Sligo Creek, Northwest Branch, Paint Branch, Cabin John and Little
Falls) post trail closures only as words.""", 1),
        ("""fix to the map shows within the hour, and a closure already drawn stays while the map is unclear. Montgomery
Parks, Arlington and Prince George's have no page a script can read yet.</li>""",
         """fix to the map shows within the hour, and a closure already drawn stays while the map is unclear. Arlington
and Prince George's have no page the agent reads yet.</li>""", 1),
    ],
    # The Acknowledgements' park alerts row (v153fix.py) names the agency the agent now reads too.
    "acknowledgements": [
        ("""C&amp;O Canal towpath conditions</a> and <a href="https://www.aacounty.org/recreation-parks/about-us/closings-cancellations">Anne Arundel County Recreation and Parks</a></th>""",
         """C&amp;O Canal towpath conditions</a>, <a href="https://www.aacounty.org/recreation-parks/about-us/closings-cancellations">Anne Arundel County Recreation and Parks</a> and <a href="https://www.montgomeryparks.org/parks-and-trails/">Montgomery Parks</a> (its trail status line and each stream valley park's page)</th>""", 1),
    ],
}


R_PLACE_CARDS = {
    # v390.py said the Network and advocacy pages have no script; the headline map and the cards are one.
    "architecture": [
        ("""Its pages are made whole by the server as Featured routes' are, with
no script.""",
         """Its pages are made whole by the server as Featured routes' are and read
without JavaScript; a script then draws the headline map and turns the places into cards that open beside it.""", 1),
    ],
    "assistants": [
        ("""opens with a map you can zoom, showing every such place with its marker; choosing one goes to its section. The list
of sections under the map has the same links, for keyboards, screen readers and pages without JavaScript.</li>""",
         """opens with a map you can zoom, showing every such place with its marker, and beside it the places ranked in the
order sent, each a card with its level, up to six short facts (lanes, speed, cars a day) and the trips a fix gains.
Choosing a card or a marker zooms the map to that place and opens its words, with a link to Google Street View
there; other sections are closed folds after the list.</li>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    for old, new, n in R_PLACE_CARDS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    # Montgomery Parks pages: on the live pages already (#1727).
    for old, new, n in R_MCPARKS_PAGES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    if common.RELEASE < (0, 42, 0):
        return html
    for old, new, n in R_KEY_FILTER.get(name, []) + R_STRESS_COLOURS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
