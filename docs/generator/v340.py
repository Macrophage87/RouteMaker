"""v0.34.0: what riders see change in this release.

Go with no signal (#1517): with a map for no signal downloaded, Go plans a new route on the phone when the
planner cannot be reached, shown as an Offline route, and plans it again on the server once there is a signal.
Saved places and search with no signal: Home, Work and favorites kept on the phone while signed in, and each map for
no signal carries its named places, so Go's search finds them offline.
"""

import common

FIXES = {
    "using": [
        ("""With no signal, a ride finds its way back to the route
anywhere in a downloaded area. Each updates when the map does.""",
         """With no signal, a ride finds its way back to the route
anywhere in a downloaded area, and Go plans a new route there too, shown as an <strong>Offline route</strong>: planned
on the phone, it does not know closures or traffic lights (our phone router prices only each stretch's stress), and it
is planned again on the server once there is a signal. Go plans it only when the planner cannot be reached, for a bike
of your own from place to place (not transit, a share bike, a loop or a set distance). With no signal, the search finds
Home, Work, favorites and recent places (kept on the phone while signed in, cleared on sign-out) and the downloaded
area's streets and named places. Each updates when the map does.""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 34, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
