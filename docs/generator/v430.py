"""v0.43.0 docs changes.

v0.43.0: a trail way OSM gives no surface takes the hard one its Florida Office of
Greenways and Trails record names (routemaker.trail_uses FL_OGT_SURFACES; Lakes Regional Park's
paths drew as "surface unknown").

v0.43.0 (stale-docs audit, 2026-12-16): Virginia is a map area. Its boxes join the home map
(src/config/areas/virginia.json: Richmond, Charlottesville, Winchester, Luray), live on the beta
with map build 20261214T001441Z (#1735). The pages named only DC to Baltimore and Southwest
Florida. The connector keeps out only points in no known area; the site refuses the rest
(mcp/routemaker_mcp.py COVERAGE_AREAS). Map for no signal adds Central Virginia and the
Shenandoah Valley (core/offline_packs.py JOINED_REGIONS) and Southwest Florida (AREA_PACK_NAMES).
The home area's closure sources cover Virginia's boxes too (core/workzones.py SOURCE_AREAS).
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

# The home map with Virginia: Baltimore through DC to Richmond, Charlottesville and the Shenandoah Valley.
_HOME = "Baltimore through DC to Richmond, Charlottesville and the Shenandoah Valley"

R_VIRGINIA = {
    "welcome": [
        ("""RouteMaker plans calm bike routes from DC to Baltimore and in Southwest Florida, and talks you through
them.""",
         f"""RouteMaker plans calm bike routes from {_HOME}, and in Southwest Florida, and talks you
through them.""", 1),
    ],
    "how-it-works": [
        ("""RouteMaker plans bike routes between Washington, DC and Baltimore, and in Southwest Florida, that keep you
away from heavy traffic.""",
         f"""RouteMaker plans bike routes from {_HOME}, and in Southwest Florida, that keep
you away from heavy traffic.""", 1),
    ],
    "assistants": [
        ("""The planner covers DC to Baltimore and Southwest Florida (one area per route)""",
         f"""The planner covers {_HOME}, and Southwest Florida (one area per route)""", 1),
        ("""Points outside the DC to Baltimore area and Southwest Florida are refused.""",
         """Points outside the areas the site serves are refused.""", 1),
    ],
    "using": [
        ("""(Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, Southern
Maryland)""",
         """(Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, Southern
Maryland, Central Virginia, Shenandoah Valley and Southwest Florida)""", 1),
    ],
    "routing": [
        ("""<p>These sources cover DC to Baltimore. Southwest Florida""",
         """<p>These sources cover DC to Baltimore and Virginia. Southwest Florida""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V430:
        return html
    for old, new, n in R_TRAIL_SURFACE.get(name, []) + R_VIRGINIA.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
