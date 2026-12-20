"""v0.45.0 docs changes.

v0.45.0 (the owner, 2026-12-19: POGOH's feed "It's CC-BY 4.0"): Pittsburgh's POGOH docks show on
the map with Capital Bikeshare's, under the Layers sheet's one Bikeshare and e-bikes switch and with
its defaults. Map display only: the Bikeshare ride types still plan with Capital Bikeshare alone
(core.micromobility; docs/SOURCES.md, "POGOH").

v0.45.0 (the owner, 2026-12-19: "Add the timetables and next train for the commuter rail stops"): a
commuter rail station's card (MARC, VRE) has a Timetable button listing the rest of today's trains.

v0.45.0 (the owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those
colors"): the other rail systems' diamonds, and their cards' lines, take their lines' colours from
the agency's feed.

The acknowledgements row (R_CREDIT) is not gated on the release: it ships with the map's
"POGOH (CC BY 4.0)" credit (frontend/src/lib/credits.json), which the map shows at once.
"""

import common
import sources

_POGOH = sources.REGISTRY["pogoh_gbfs"]
_CC_BY = "https://creativecommons.org/licenses/by/4.0/"
_GBFS_REF = """  <li id="ref-19">MobilityData. <a href="https://gbfs.org/">General Bikeshare Feed Specification</a>.</li>"""
_CABI_ARCH = """<tr><th scope="row">Capital Bikeshare (GBFS) <span class="cite">(<a href="#ref-19" aria-label="Source 19">19</a>)</span></th><td>About every minute</td><td>Docks, bikes and e-bikes available</td></tr>"""

# The CC BY credit: with the map's own (credits.json), whatever the release.
R_CREDIT = {
    "acknowledgements": [
        (
            """<td><a href="https://capitalbikeshare.com/data-license-agreement">Data License Agreement</a></td></tr>""",
            f"""<td><a href="https://capitalbikeshare.com/data-license-agreement">Data License Agreement</a></td></tr>
<tr><th scope="row"><a href="https://pogoh.com/">POGOH</a></th><td>Live docks and bikes in Pittsburgh
(<a href="{_POGOH.url}">GBFS feed</a>)</td><td><a href="{_CC_BY}">CC BY 4.0</a></td></tr>""",
            1,
        ),
    ],
}

R_POGOH = {
    "architecture": [
        (
            _CABI_ARCH,
            _CABI_ARCH
            + """
<tr><th scope="row">POGOH, Pittsburgh (GBFS) <span class="cite">(<a href="#ref-20" aria-label="Source 20">20</a>)</span></th><td>About every minute, when shown</td><td>Docks, bikes and e-bikes</td></tr>""",
            1,
        ),
        # Its feed (sources.REGISTRY "pogoh_gbfs") as a source of its own, after the GBFS spec.
        (
            _GBFS_REF,
            _GBFS_REF + f"""
  <li id="ref-20">{sources.cite("pogoh_gbfs")}</li>""",
            1,
        ),
    ],
    "using": [
        (
            """<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each.</li>""",
            """<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each, and POGOH's in Pittsburgh.</li>""",
            1,
        ),
    ],
}

# The calmer-route search's later look (core/calmer_later.py; the owner, 2026-12-19: "Keep looking after showing
# route"): its budget (calmer_later.BUDGET_S, 90 s) and the two minutes nothing of it outlives (KEEP_S), or
# five where every point is a picked place (KEEP_TYPED_S; the owner, 2026-12-19: "Longer for typed places").
R_CALMER = {
    "architecture": [
        (
            """long rides over 93 mi [150 km] included. A route can have""",
            """long rides over 93 mi [150 km] included. If the calmer-route search runs
out of time or skips a long trip, the route shows at once and the search goes on when the planner is free; a calmer route
found is offered with one button. Nothing is kept past 2 minutes (5 when every point is a searched or picked place, not
your location or Home). A route can have""",
            1,
        ),
    ],
    # plan_route's `think` (the owner, 2026-12-19: "Especially on the MCP server, we should offer a
    # 'time to think' option"): the same later look, for a trip that can wait.
    "assistants": [
        (
            """points exactly where they are, as Plan's Exact spot box does.</td></tr>""",
            """points exactly where they are, as Plan's Exact spot box does. For a trip that can wait,
<code>think</code> looks longer for a calmer route; the assistant asks again later.</td></tr>""",
            1,
        ),
    ],
}


_CARD = """(bus stops: with a transit ride type)."""
R_TIMETABLE = {
    "using": [
        (
            _CARD,
            _CARD + """ MARC and VRE cards have a <strong>Timetable</strong> of today's
remaining trains.""",
            1,
        )
    ],
}

# The owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those colors": a
# station's diamond and its card in its lines' colours, from the agency's feed (route_color).
_DIAMONDS = """Other rail stations are diamonds;"""
# Then "Each line should have a color": every rail line has one.
_COLOURED = (
    """Other rail stations are diamonds in their lines' colors;"""
)
R_COLOURS = {
    "using": [
        (
            _DIAMONDS,
            _COLOURED,
            1,
        )
    ],
}


# The owner, 2026-12-20: "The new areas still point to MORE, which isn't correct. Try to find a land
# manager or some relevant map every time you add a mountain trail." Western Maryland, Pittsburgh
# and West Virginia trails link to their land managers (src/core/geodata/
# land-managers-western-md-pittsburgh.json), placed by the outline of the park or forest they lie in;
# Virginia's trails too (land-managers-virginia.json).
R_WMP_TRAILS = {
    "trails": [
        ("""the land manager's own page (such as CREW Land &amp; Water Trust) in Florida, and in
Virginia beyond the DC area, where MORE's guide does not reach (such as Virginia State Parks or James River
Park).</li>""",
         """and elsewhere the land manager's own page (such as CREW Land &amp; Water Trust or Allegheny County
Parks).</li>""", 1),
        ("""In Florida, and in
Virginia beyond the DC area, the panel links""",
         """Elsewhere, the panel links""", 1),
        ("""A Virginia trail is matched by its name, or by a box around its trail system
where a name is shared (Belle Isle) or a long trail leaves the land manager's ground (the Tuscarora),
so one whose park the list does not name has no link.</li>""",
         """A trail is placed by its name or by the park or forest it lies in; one outside them all has no
link.</li>""", 1),
    ],
    "acknowledgements": [
        ("""<td>Links to trail descriptions, Virginia beyond the DC area</td><td>Links only</td></tr>""",
         """<td>Links to trail descriptions, Virginia beyond the DC area</td><td>Links only</td></tr>
<tr><th scope="row">Western Maryland, Pittsburgh, West Virginia and more Virginia trail land managers</th><td>Links
to trail descriptions</td><td>Links only</td></tr>""", 1),
    ],
}

# The closure agent's pages added 2026-12-20 (core/closure_agent.py SOURCES: PennDOT District 9's detours, Ross
# Township and the Butler Freeport Community Trail), three more than the 27 added from 2026-12-18 on, and its GAP
# closures by trail mile and tunnels (#1797).
R_AGENT = {
    "acknowledgements": [
        ("""href="https://github.com/Macrophage87/RouteMaker/blob/v0.44.0/docs/SOURCES.md">27 more county, state, trail and
forest pages</a>""",
         f"""href="https://github.com/Macrophage87/RouteMaker/blob/v{common.VERSION}/docs/SOURCES.md">30 more county, state, trail and
forest pages</a>""", 1),
    ],
    "stress": [
        ("""<td>Trail alerts (Great Allegheny Passage, Montour Trail) read by the closure agent</td>""",
         """<td>Trail alerts (Great Allegheny Passage, Montour Trail, Butler Freeport Community Trail), PennDOT District 9
detours and Ross Township notices, read by the closure agent</td>""", 1),
    ],
    "routing": [
        ("""each closed trail bridge, boardwalk, underpass or ford named at one place, where the map shows just one
there.""",
         """each closed trail bridge, boardwalk, underpass, ford or tunnel named at one place, where the map shows just
one there, and a Great Allegheny Passage closure by its trail miles.""", 1),
    ],
    # The later look's offer in Go (core/calmer_later.py; frontend app/RoutePanel.tsx).
    "using": [
        ("""Clear says "Route cleared".</li>""",
         """Clear says "Route cleared". If the calmer-route search runs out of time or skips a long trip, it keeps
looking after the route shows; a calmer route found comes with a <strong>Use it</strong> button.</li>""", 1),
    ],
    # The mountain-bike trails' signs in place of dashes (#1808).
    "trails": [
        ("""with no white edge or dashes. While they""", """with no white edge or trail signs. While they""", 1),
    ],
}

# Map for no signal's larger areas (core/offline_packs.py REGIONS; the owner, 2026-12-20: "We might want to use larger
# chunks"): six packs in place of eleven, no whole-map pack; Download all takes every area.
R_PACKS = {
    "using": [
        ("""opens a map of the areas (Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, Southern
Maryland, Central Virginia, Shenandoah Valley, Western Maryland and West
Virginia, Greater Pittsburgh and Southwest Florida), where you download or delete one area or all of them.""",
         """opens a map of the six areas, where you download, update or delete one area or all of them.""", 1),
        # Updating by itself on Wi-Fi, asking elsewhere (the owner, 2026-12-20: "We should automatically update over
        # wifi, or at least prompt for an update if out of date"; frontend/src/lib/regionPack.ts packUpdateWay).
        ("""in the background about twice a day (our default), and downloads only an area that changed; never on mobile data or
with a data saver on, where the browser says so, though opening Settings still updates them.""",
         """in the background about twice a day (our default), and downloads only an area that changed, on Wi-Fi or a computer.
On mobile data, with a data saver on, or on an iPhone (which does not say how it is connected), Go and Plan say
<strong>Map for no signal is out of date</strong> instead, with Update and its size; closing it hides it until a
newer map comes.""", 1),
    ],
}



def _replace(name: str, html: str, table: dict) -> str:
    for old, new, n in table.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html


def apply(name: str, html: str) -> str:
    html = _replace(name, html, R_CREDIT)
    if not common.V450:
        return html
    html = _replace(name, html, R_POGOH)
    html = _replace(name, html, R_TIMETABLE)
    html = _replace(name, html, R_COLOURS)
    html = _replace(name, html, R_WMP_TRAILS)
    html = _replace(name, html, R_PACKS)
    html = _replace(name, html, R_AGENT)
    return _replace(name, html, R_CALMER)
