"""v0.42.0.

The default palette's LTS 1 a pale aqua (#b3e6e0, #9ed3ac before) and 1.5 a brighter
mint (#50d490), and the protected lane's rails dark teal blocks (#115e59, #22b8cf on the dark map; a violet-magenta before):
a beta tester, 2026-12-15, "the LTS 1 and LTS 1.5 are pretty dang similar. The purple dash on the
protected routes is not intuitive, either" (frontend/src/stressStyle.js PALETTES, HALF_PALETTES,
FACILITIES). common.LTS carries LTS 1's swatch.

The closure agent reads Montgomery Parks' park pages (core.closure_agent SOURCES). Its
rainout line gives only weather status; a trail's construction closures are posted on the park's own page, so the
Rock Creek Trail bridge between Randolph Hills Park and Dewey Park (September to mid-December 2026) was missed.
"""

import common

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
}


def apply(name: str, html: str) -> str:
    edits = list(R_MCPARKS_PAGES.get(name, []))
    if common.V420:
        edits += R_STRESS_COLOURS.get(name, [])
    for old, new, n in edits:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
