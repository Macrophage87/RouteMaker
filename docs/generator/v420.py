"""v0.42.0: a Network and advocacy post's places are ranked cards beside its map (the owner chose "map plus ranked
cards", 2026-12-15; core/network_posts.py, frontend/src/post/placeCards.ts). A place with a shape opens with a
Google Street View link there (the owner, 2026-12-15: "add links to Google Streetview for each of these locations";
network_posts.street_view_url, from the shape alone).

v0.42.0: the closure agent reads Montgomery Parks' park pages (core.closure_agent SOURCES). Its
rainout line gives only weather status; a trail's construction closures are posted on the park's own page, so the
Rock Creek Trail bridge between Randolph Hills Park and Dewey Park (September to mid-December 2026) was missed.
"""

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
}


R_PLACE_CARDS = {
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
    for old, new, n in R_MCPARKS_PAGES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
