"""v0.38.0: a Novice and Nervous route that still rides a stretch busier than the ride type accepts, after its walks,
is flagged in one line with the warnings, in Plan and in Go: the busy road and its length, and in Plan on tap why it stays
(no calmer way, or the calmer way is too long for the ride type) and that transit can skip it (Stephen 2026-12-11:
"If there's no other way, it should be clearly flagged"). The answer's `novice.over_ceiling` is true only where a busy
stretch is kept for the ride type's ceiling, never on a calm route (the 2026-12-10 route review, R5 Novice panel)."""

import common

_NOVICE_FLAG = (
    " A busy stretch still on the route is flagged in one line above the offer, with the road and its length, and is\n"
    "counted with the alerts when Go's sheet is pulled down to the totals; in Plan, tap it for why it stays: no calmer way was found, or the\n"
    "calmer way is too long for this ride type."
)

FIXES = {
    "using": [
        ("""appear beside the route,
each naming the busy stretch it avoids.</li>""",
         """appear beside the route,
each naming the busy stretch it avoids.""" + _NOVICE_FLAG + "</li>", 1),
    ],
    "ride-types": [
        ("""or the route is more than 1.5 times the most direct one, RouteMaker offers transit and bikeshare
instead.""",
         """or the route is more than 1.5 times the most direct one, RouteMaker offers transit and bikeshare
instead. A busy stretch left on the route is flagged in one line, with the road and its length.""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
