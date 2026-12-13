"""v0.40.0: six more Virginia trail systems link to their land managers (the owner, 2026-12-12:
Ragged Mountain, Massanutten Resort, Chippokes, Big Schloss and the Tuscarora, and Belle Isle
State Park placed by a box; routemaker/more_links.py LAND_MANAGERS["virginia"], #1692).
"""

import common

FIXES = {
    "trails": [
        ("""A Virginia trail is matched by its name only, so one whose park the list
does not name has no link.</li>""",
         """A Virginia trail is matched by its name, or by a box around its trail system
where a name is shared (Belle Isle) or a long trail leaves the land manager's ground (the Tuscarora),
so one whose park the list does not name has no link.</li>""", 1),
    ],
    "acknowledgements": [
        ("""Parks</a>, Friends of James River Park, Albemarle County, UVA Facilities, James City County, Frederick County, the
U.S. Forest Service)</th>""",
         """Parks</a>, Friends of James River Park, Albemarle County, the City of Charlottesville, UVA Facilities, James City
County, Frederick County, the U.S. Forest Service, Massanutten Resort)</th>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 40, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
