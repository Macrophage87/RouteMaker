"""v0.43.0 docs changes.

v0.43.0: a trail way OSM gives no surface takes the hard one its Florida Office of
Greenways and Trails record names (routemaker.trail_uses FL_OGT_SURFACES; Lakes Regional Park's
paths drew as "surface unknown").
"""

import common

R_TRAIL_SURFACE = {
    "acknowledgements": [
        (
            """which trails are open to bikes, from its Existing Trails layer</td>""",
            """which trails are open to bikes, and paved surfaces OpenStreetMap lacks, from its
Existing Trails layer</td>""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 43, 0):
        return html
    for old, new, n in R_TRAIL_SURFACE.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
