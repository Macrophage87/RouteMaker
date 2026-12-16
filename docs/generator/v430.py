"""v0.43.0 docs changes.

v0.43.0: a trail way OSM gives no surface takes the hard one its Florida Office of
Greenways and Trails record names (routemaker.trail_uses FL_OGT_SURFACES; Lakes Regional Park's
paths drew as "surface unknown").

v0.43.0: in a national park, a road's `bicycle=yes` no longer opens it (only designated
does), and a way leading into a park (an end inside) counts at 100 m inside, not only at half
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

# The NPS rule's two fixes (`restricted_areas.NPS_ROAD_OPEN_BICYCLE`, `NPS_INSIDE_MIN_M`), said
# as the next map's until the 0.43.0 map is in service (mapnow.py).
_NPS_INSIDE = """A way leading into the park counts once 330 ft [100 m] of it is inside; a
public road mostly outside does not."""
_NPS_LEFT = """Paved roads, paths and sidewalks are
left as they were."""
R_NPS = {
    "routing": common.next_map(
        "0.43.0",
        [
            (
                _NPS_LEFT,
                _NPS_LEFT
                + """ From the next map update, a road opens only where the map designates
it for bikes, and a way leading into the park counts once 330 ft [100 m] of it is inside; a
public road mostly outside does not.""",
                1,
            ),
        ],
        [
            (
                """unless the map marks
it for bikes, it is part of a bike route""",
                """unless the map opens a
trail to bikes or designates a road for them, it is part of a bike route""",
                1,
            ),
            (_NPS_LEFT, _NPS_LEFT + " " + _NPS_INSIDE, 1),
        ],
    ),
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 43, 0):
        return html
    for old, new, n in R_TRAIL_SURFACE.get(name, []) + R_NPS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
