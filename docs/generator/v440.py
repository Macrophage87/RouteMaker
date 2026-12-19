"""v0.44.0 docs changes.

v0.44.0 (#1759): the map reaches west to Maryland's tip. Virginia's box goes on to -79.49 north of
38.2 (Harrisonburg; src/config/areas/virginia.json), and the western Maryland area takes eastern
West Virginia down to 38.2 (Berkeley Springs, Romney, Moorefield, Seneca Rocks) with Pittsburgh's
counties (src/config/areas/western-md-pittsburgh.json). Map for no signal adds Western Maryland and
West Virginia, and Greater Pittsburgh (core/offline_packs.py JOINED_REGIONS). Said only once the beta serves the
area (common.WMD_OPEN).

v0.44.0 (#1760): PennDOT's road layers. Speed and lanes win over OpenStreetMap's on state roads;
shoulders and surfaces fill what OpenStreetMap leaves unsaid; its counts are traffic counts
(routemaker.agency_roads parse_penndot, penndot_count; docs/SOURCES.md, "PennDOT road layers").

v0.44.0 (#1763-#1765): the closure agent reads 27 more pages, each where the map reaches it
(core.closure_agent SOURCES, `served`), and every NPS unit in our areas by its alerts
(routemaker.nps_units); a road closed to motor vehicles counts unless the page lets bikes through.
Prince George's parks are read now (`pgparks`).

The map that opens the area (build 20261218T135804Z): its road segments, rebuild time and climb
counts (R_BUILD, with R_AREAS once common.WMD_OPEN).

v0.44.0 (the owner, 2026-12-18: rail "if they allow bikes and have reasonable headways", and "Do all
the busses too for the transit layer"; later, "there's options that don't require bikes, like walk
plus transit" and "It's very rare to have transit not include bikes"): the transit ride types use
about 50 more bus agencies and Pittsburgh Regional Transit's light rail and inclines;
Own Bike + transit only where the agency's rule lets a bike on, or states no rule (flagged), walk
+ transit everywhere (src/core/transitdata/systems.json; docs/SOURCES.md, "Added 2026-12-18"). The map's Rail stations
show them too, with no switch of their own: other rail stations as diamonds from mid zoom, bus stops as rings
close in, each with the station's card (GET /api/transit/stops; frontend/src/lib/transitStops.ts).
"""

import common
import sources
import v430

OLD_AREAS = "from Baltimore to Richmond and the northern Shenandoah Valley, and in Southwest Florida"
# The areas the site serves, in one phrase everywhere (pages, README, mcp/README.md, the connector).
AREAS = "from Pittsburgh and Baltimore to Richmond and the Shenandoah Valley, and in Southwest Florida"

# The stress page's source number for PennDOT: the traffic counts' slot, which holds it from v0.44.0.
_PENNDOT_N = 1 + next((i for i, (keys, _) in enumerate(v430.STRESS_CITED) if "penndot_rms" in keys), 0)

R_AREAS = {
    page: [(OLD_AREAS, AREAS, 1)] for page in ("welcome", "how-it-works", "assistants")
}
R_AREAS["using"] = [
    ("""Maryland, Central Virginia, Shenandoah Valley and Southwest Florida)""",
     """Maryland, Central Virginia, Shenandoah Valley, Western Maryland and West
Virginia, Greater Pittsburgh and Southwest Florida)""", 1),
]
R_AREAS["architecture"] = [
    ("DC, Maryland, Virginia, West Virginia and Florida.", "DC, Maryland, Virginia, West Virginia, Pennsylvania and Florida.", 2),
    ("OSM for DC, MD, VA, WV, FL", "OSM for DC, MD, VA, WV, PA, FL", 2),
]
R_AREAS["acknowledgements"] = [
    ("Daily OpenStreetMap extracts for DC, Maryland, Virginia, West Virginia and Florida<",
     "Daily OpenStreetMap extracts for DC, Maryland, Virginia, West Virginia, Pennsylvania and Florida<", 1),
]
R_AREAS["routing"] = [
    ("""<p>These sources cover DC to Baltimore and Virginia. Southwest Florida has none yet,""",
     """<p>These sources cover DC to Baltimore, Virginia and western Maryland. In Pennsylvania and West Virginia
only the closure agent's pages (below) are read: no state work-zone feed yet. Southwest Florida has none of these,""", 1),
]

R_AREAS["stress"] = [
    ("""roads only. Virginia publishes no stress ratings RouteMaker can use, so a Virginia road's level rests on
    OpenStreetMap, traffic counts and riders' input.</p>""",
     """roads only. Virginia, Pennsylvania and West Virginia publish no stress ratings RouteMaker can use, so a road's
    level there rests on OpenStreetMap, traffic counts and riders' input. In Pennsylvania, PennDOT's speed limits and
    lane counts win over the map's on state roads, and its shoulders and surfaces fill what the map leaves out.</p>""", 1),
    ("""<td>VDOT</td><td>VDOT work zones</td><td></td></tr>""",
     f"""<td>VDOT</td><td>VDOT work zones</td><td></td></tr>
<tr><th scope="row">Pennsylvania (Pittsburgh's counties)</th><td>None</td><td>OpenStreetMap, with PennDOT's speeds and lanes on state roads, and its shoulders and surfaces where the map has none <span class="cite">(<a href="#ref-{_PENNDOT_N}" aria-label="Source {_PENNDOT_N}">{_PENNDOT_N}</a>)</span></td><td>PennDOT</td><td>Trail alerts (Great Allegheny Passage, Montour Trail) read by the closure agent</td><td></td></tr>
<tr><th scope="row">West Virginia</th><td>None</td><td>OpenStreetMap</td><td>None</td><td>WV511 travel delays and Monongahela National Forest alerts, read by the closure agent</td><td></td></tr>""", 1),
]

_VDOT_ROW = """<td>Open; signals as provided, without guarantee; SmarterRoads use agreement</td></tr>"""
R_PENNDOT = {
    "acknowledgements": [
        (_VDOT_ROW, _VDOT_ROW + """
<tr><th scope="row"><a href="https://gis.penndot.gov/arcgis/rest/services/opendata">PennDOT</a></th><td>Speed limits, lanes, shoulders,
surfaces and traffic counts in Pennsylvania</td><td>PennDOT Open Data (no terms published)</td></tr>""", 1),
    ],
}

R_AGENT = {
    "routing": [
        ("""Arlington
and Prince George's have no page the agent reads yet.""",
         """The agent also reads Prince George's
parks, more county road closures, park and trail pages in Virginia and Southwest Florida (and in western Maryland,
Pittsburgh and West Virginia once mapped), and every National Park Service unit's alerts. Arlington has no page the
agent reads yet.""", 1),
        ("""traffic, or only posted no parking, is not closed.</li>""",
         """traffic, or only posted no parking, is not closed; a road closed to motor vehicles is, unless the page lets
bikes through.</li>""", 1),
    ],
    "acknowledgements": [
        ("""(its trail status line and each stream valley park's page)</th>""",
         """(its trail status line and each stream valley park's page), and <a
href="https://github.com/Macrophage87/RouteMaker/blob/v0.44.0/docs/SOURCES.md">27 more county, state, trail and
forest pages</a>, each read once the map reaches it</th>""", 1),
        ("""<td>Park alerts, shown as notes</td>""",
         """<td>Park alerts, shown as notes; the closure agent also reads every park's alerts in the map's areas each hour</td>""", 1),
    ],
    "architecture": [
        ("""<tr><th scope="row">National Park Service alerts</th><td>Every 30 minutes</td><td>Park notes</td></tr>""",
         """<tr><th scope="row">National Park Service alerts</th><td>Every 30 minutes, and hourly by the closure agent</td><td>Park notes; closures the agent can place</td></tr>""", 1),
    ],
}
# R_AGENT's "once mapped" is said plainly once the beta serves the area (applied after R_AGENT).
R_AREAS["routing"].append(
    ("""(and in western Maryland,
Pittsburgh and West Virginia once mapped)""", """(and in western Maryland,
Pittsburgh and West Virginia)""", 1),
)

# The facts of the map that opens the area: build 20261218T135804Z (commit 6050dc34),
# measured on the cloud box, the PC and in S3. The rebuild bar's stages are in architecture.py.
R_BUILD = {
    "architecture": [
        ("""About 1.36 million road segments on 1.34 million OpenStreetMap ways. Each router graph is about 1.1 GB on disk.""",
         """About 2.74 million road segments on 2.7 million OpenStreetMap ways (the December 18, 2026 map, a 5 h 23 min
rebuild). Each router graph is about 2.2 GB on disk, 17.2 GB for all eight.""", 1),
    ],
    "using": [
        ("""Arrows mark one that holds one way only.""",
         """Arrows mark one that holds one way only. There are 28,232 stretches in all (December 18, 2026).""", 1),
    ],
    "trails": [
        ("""<p>The climbs data built on December 14, 2026 has 7,202 climbs. By where each starts: 3,939 around
DC and Baltimore, 3,182 beyond them in Virginia and West Virginia's eastern panhandle, and 81 just past
the map's edge. Southwest Florida has none: nothing there is long or steep enough for
Category 5. Most are small: eight in ten are Category 5. Nothing reaches Category 1 or HC.""",
         """<p>The climbs data built on December 18, 2026 has 23,968 climbs, from Pittsburgh and western
Maryland to Richmond and the Shenandoah Valley. Southwest Florida has none: nothing there is long or
steep enough for Category 5. Most are small: seven in ten are Category 5. Three reach
Category 1, on both sides of the Virginia and West Virginia line; nothing reaches HC.""", 1),
        ("""<tr><th scope="row">1</th><td class="num">0</td><td>None in the region</td></tr>""",
         """<tr><th scope="row">1</th><td class="num">3</td><td>Smith Creek Road and Robs Road up Kile Knob, Pendleton County, WV:
8.7 mi [14.1 km] at 5.6%, 2,589 ft [789 m]; Maple Springs Trail up
Dundore Mountain, Virginia, unpaved: 4.8 mi [7.7 km] at 8.8%, 2,224 ft [678 m]</td></tr>""", 1),
        ("""<td class="num">38</td><td>Taylor Mountain Road""",
         """<td class="num">192</td><td>Taylor Mountain Road""", 1),
        ("""<td class="num">246</td><td>Middlepoint Road""",
         """<td class="num">985</td><td>Middlepoint Road""", 1),
        ("""<td class="num">951</td><td>Ilchester Road""",
         """<td class="num">5,573</td><td>Ilchester Road""", 1),
        ("""<td class="num">5,967</td>""", """<td class="num">17,215</td>""", 1),
        ("""<p>Three of the 38 Category 2 climbs start around DC and Baltimore, in the mountains west of
Frederick, such as the 7.5 mi [12.1 km] climb from Thurmont, gaining 1,207 ft [368 m] at 3.0%. The rest
start in Virginia and West Virginia's eastern panhandle: the Blue Ridge, Massanutten and the ridges west
of the Shenandoah Valley. Of the 246 Category 3 climbs, 61 start around DC and Baltimore, in the
mountains west of Frederick and along the Blue Ridge. In and around DC""",
         """<p>Around DC and Baltimore, the Category 2 and 3 climbs are in the mountains west of Frederick,
such as the 7.5 mi [12.1 km] climb from Thurmont, gaining 1,207 ft [368 m] at 3.0%, and along the Blue
Ridge. In and around DC""", 1),
    ],
}


# Pinned to the release's tag and its section, as every other RouteMaker link on the pages is.
SOURCES_MD = sources.repo("docs/SOURCES.md") + "#added-2026-12-18-the-bus-agencies-and-pittsburghs-rail"
_VRE = '<span class="cite">(<a href="#ref-6" aria-label="Source 6">6</a>)</span>'
# Name an area only once the pages say it is served (common.WMD_OPEN, common.SWFL_OPEN).
_PGH = common.WMD_OPEN
_PLACES = ["Baltimore to Richmond"] + (["Pittsburgh"] if _PGH else []) + (["Southwest Florida"] if common.SWFL_OPEN else [])
_WHERE = " and ".join([", ".join(_PLACES[:-1]), _PLACES[-1]]) if len(_PLACES) > 1 else _PLACES[0]

R_TRANSIT = {
    "ride-types": [
        (
            f"""and VRE {_VRE}.</li>""",
            f"""VRE {_VRE}, {"Pittsburgh's light rail and inclines, " if _PGH else ""}and the buses of about 50 more agencies,
{_WHERE} (<a href="{SOURCES_MD}">the list</a>). Own Bike + transit skips systems that bar bikes; where an agency
states no rule, the plan says "Ask the driver about bikes."</li>""",
            1,
        ),
        (
            """says "scheduled". MARC, Light RailLink and
VRE are always scheduled.""",
            """says "scheduled". Every other system is
always scheduled.""",
            1,
        ),
        (
            """with Metro, MARC, VRE, Light RailLink, Metro SubwayLink or a bus
""",
            f"""with Metro, MARC, VRE, Light RailLink, Metro SubwayLink{", Pittsburgh's light rail, its inclines" if _PGH else ""} or a bus
""",
            1,
        ),
    ],
    "using": [
        (
            """<li><strong>Rail stations</strong>: Metro and MARC, with closed""",
            """<li><strong>Rail stations</strong>: Metro, MARC, the other rail systems' stations and, close in, bus stops, with closed""",
            1,
        ),
        (
            """names its line, such as Penn Line.</li>""",
            """names its line, such as Penn Line. Other rail stations are diamonds; close in, bus stops are rings.
Tap one for its times and whether bikes may board (bus stops: with a transit ride type).</li>""",
            1,
        ),
    ],
    "acknowledgements": [
        (
            """<td>MARC, Light RailLink and Metro SubwayLink timetables</td>""",
            """<td>MARC, Light RailLink, Metro SubwayLink, LocalLink and Commuter Bus timetables</td>""",
            1,
        ),
        (
            """<td>VRE timetables</td><td>VRE developer terms</td></tr>""",
            f"""<td>VRE timetables</td><td>VRE developer terms</td></tr>
<tr><th scope="row"><a href="{SOURCES_MD}">Bus agencies and Pittsburgh Regional Transit</a></th><td>Bus, light rail
and incline timetables and bike rules; each plan names its agency</td><td>Each agency's own; not yet read one by one</td></tr>""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V440:
        return html
    layers = (R_PENNDOT, R_AGENT, R_TRANSIT) + ((R_AREAS, R_BUILD) if common.WMD_OPEN else ())
    for old, new, n in [r for layer in layers for r in layer.get(name, [])]:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
