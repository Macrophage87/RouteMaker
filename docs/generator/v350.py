"""v0.35.0: what riders see change in this release.

The advocacy toolkit (the owner, 2026-12-04, #1523): connector tools for making the case that a
proposed change to bike infrastructure would help the network. what_if first.
"""

import common

FIXES = {
    "assistants": [
        ("""rings. The times are the router's, not full routes; plan_route plans the one you choose. Bike ride types
only.</td></tr>""",
         """rings. The times are the router's, not full routes; plan_route plans the one you choose. Bike ride types
only.</td></tr>
<tr><th scope="row"><code>what_if</code></th><td>Tests a proposed change before you argue for it: a street made
calmer between two points (a protected lane, a calmed crossing) or a new link that is not there today (a bridge, a
trail connector). For 1 to 3 trips it gives today's calm route and the best calm route through the change, with the
change rated at the level you give (stress level 1 unless you say otherwise) and every other street as today: miles,
minutes, miles on stress level 3 and up and on 4 and up, before and after. It also says what the stretch rates today,
and what the numbers do not show. It is the best case by design: the change's own junctions are taken as crossable at
its level. A trip the change does not help says so. Nothing is kept as a draft.</td></tr>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 35, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
