"""v0.44.0 docs changes.

v0.44.0 (the owner, 2026-12-18: rail "if they allow bikes and have reasonable headways", and "Do all
the busses too for the transit layer"): the transit ride types use 19 more bus agencies and
Pittsburgh Regional Transit's light rail and inclines, each where its own rule lets a bike on
(src/core/transitdata/systems.json; docs/SOURCES.md, "Added 2026-12-18").
"""

import common

SOURCES_MD = "https://github.com/Macrophage87/RouteMaker/blob/main/docs/SOURCES.md"
_VRE = '<span class="cite">(<a href="#ref-6" aria-label="Source 6">6</a>)</span>'

R_TRANSIT = {
    "ride-types": [
        (
            f"""and VRE {_VRE}.</li>""",
            f"""VRE {_VRE}, Pittsburgh's light rail and inclines, and the buses of 19 more agencies, Baltimore to
Richmond, Pittsburgh and Southwest Florida, that carry bikes (<a href="{SOURCES_MD}">the list</a>).</li>""",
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
