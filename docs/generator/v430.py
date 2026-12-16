"""v0.43.0 docs changes.

v0.43.0: a trail way OSM gives no surface takes the hard one its Florida Office of
Greenways and Trails record names (routemaker.trail_uses FL_OGT_SURFACES; Lakes Regional Park's
paths drew as "surface unknown").

v0.43.0: in a national park, a road's `bicycle=yes` no longer opens it (only designated
does), and a way counts as inside at 100 m inside, not only at half
(`pipeline.restricted_areas.nps_closures`; Shenandoah's Red Gate and Fork Mountain fire roads).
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

# The NPS rule's two fixes (`restricted_areas.NPS_ROAD_OPEN_BICYCLE`, `NPS_INSIDE_MIN_M`).
R_NPS = {
    "routing": [
        (
            """unless the map marks
it for bikes, it is part of a bike route""",
            """unless the map marks
it for bikes (a road must be marked designated), it is part of a bike route""",
            1,
        ),
        (
            """Paved roads, paths and sidewalks are
left as they were.""",
            """Paved roads, paths and sidewalks are
left as they were. A way counts as in the park when half of it, or 330 ft [100 m], lies
inside; a public road mostly outside does not.""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 43, 0):
        return html
    for old, new, n in R_TRAIL_SURFACE.get(name, []) + R_NPS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
