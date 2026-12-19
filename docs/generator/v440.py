"""v0.44.0 docs changes.

v0.44.0 (the owner, 2026-12-18: rail "if they allow bikes and have reasonable headways", and "Do all
the busses too for the transit layer"; later, "there's options that don't require bikes, like walk
plus transit" and "It's very rare to have transit not include bikes"): the transit ride types use
about 50 more bus agencies, Pittsburgh Regional Transit's light rail and inclines and HRT's Tide;
Own Bike + transit only where the agency's rule lets a bike on, or states no rule (flagged), walk
+ transit everywhere (src/core/transitdata/systems.json; docs/SOURCES.md, "Added 2026-12-18"). The map's Rail stations
show them too, with no switch of their own: other rail stations as diamonds from mid zoom, bus stops as rings
close in, each with the station's card (GET /api/transit/stops; frontend/src/lib/transitStops.ts).
"""

import common

SOURCES_MD = "https://github.com/Macrophage87/RouteMaker/blob/main/docs/SOURCES.md"
_VRE = '<span class="cite">(<a href="#ref-6" aria-label="Source 6">6</a>)</span>'

R_TRANSIT = {
    "ride-types": [
        (
            f"""and VRE {_VRE}.</li>""",
            f"""VRE {_VRE}, Pittsburgh's light rail and inclines, and the buses of about 50 more agencies, Baltimore
to Richmond, Pittsburgh and Southwest Florida (<a href="{SOURCES_MD}">the list</a>). Own Bike + transit takes only
those that carry bikes; the others are for walking.</li>""",
            1,
        ),
    ],
    "using": [
        (
            """names its line, such as Penn Line.</li>""",
            """names its line, such as Penn Line. Other rail stations show as diamonds, and bus stops as rings when zoomed
in close; tap one for its card and next times. A card says "No bikes" where a bike may not board, and "Bike rule
unclear" where the agency states none.</li>""",
            1,
        ),
    ],
    "acknowledgements": [
        (
            """<td>VRE timetables</td><td>VRE developer terms</td></tr>""",
            f"""<td>VRE timetables</td><td>VRE developer terms</td></tr>
<tr><th scope="row"><a href="{SOURCES_MD}">Bus agencies and Pittsburgh Regional Transit</a></th><td>Bus, light rail
and incline timetables and bike rules</td><td>Each agency's terms</td></tr>""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V440:
        return html
    for old, new, n in R_TRANSIT.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
