"""v0.40.0: National parks close their trails and unpaved ways to bikes, as federal law (36 CFR 4.30)
says (`pipeline.restricted_areas.nps_closures`). Paved ways are left as they are; the National Park Service's
National Capital Region road data says which park roads are open to cars (`pipeline.nps_roads`); each park's own
designated routes are a table (`restricted_areas.NPS_PARK_RULES`: Shenandoah, Everglades, Big Cypress).
"""

import common

# The National Park Service's bicycle rule, federal law (36 CFR 4.30; `pipeline.restricted_areas.nps_closures`).
_RULE = """national parks follow the National Park Service's bike rule. It is federal law, not a choice of ours:
36 CFR 4.30 allows bikes in a national park only on its roads and parking areas open to cars, and on routes the park
designates for bikes."""
_WHAT = """Inside a National Park Service park, such as Shenandoah, the C&amp;O Canal, Rock Creek Park, the George
Washington Memorial Parkway, Catoctin Mountain Park, Prince William Forest Park, Everglades or Big Cypress, an
unpaved trail, a fire road or another unpaved way, or a trail with no surface on the map, {closes} unless the map marks
it for bikes, it is part of a bike route, or the park designates it for bikes. Paved roads, paths and sidewalks are
left as they were. An unpaved road open to cars stays open: in the Washington area the National Park Service's own
road records say which park roads are open to the public, and they count over the map's tags. Shenandoah's own rule
closes every unpaved road, but for about the first mile of the Rapidan Fire Road from Skyline Drive at Big Meadows.
Everglades lists the Shark Valley tram road, the Old Ingraham Highway, the Long Pine Key Nature Trail and the Snake
Bight and Rowdy Bend trails. Big Cypress National Preserve lists the Fire Prairie Trail, Bear Island Grade, Nobles
Grade, its roads and its off-road vehicle trails (its unnamed tracks among them); the Florida Trail there stays closed, but where it follows a South Florida Water Management District levee, which
is open to bikes. The C&amp;O Canal towpath, the Mount Vernon Trail, the
Rock Creek Trail and the Capital Crescent Trail stay open. A short walkway that joins a street to one of these
trails is walked. The road panel names the rule on each closed way.</p>
<p>The National Park Service has proposed a rule that would make it easier for parks to designate roads, paths and
some natural-surface trails for bikes (Federal Register 2026-17902, September 2026; not final as of December 13,
2026). It does not change the rule above, but parks may designate more routes soon; we add each one from the park's
own page.</p>"""
_NPS = common.next_map(
    "0.40.0",
    "<p>From the next map update, "
    + _RULE
    + " "
    + _WHAT.format(closes="closes and leaves the map,"),
    "<p>"
    + _RULE[0].upper()
    + _RULE[1:]
    + " "
    + _WHAT.format(closes="is closed and left off the map,"),
)

# The NPS National Capital Region's road records (`pipeline.nps_roads`), credited as every source is.
_ACK = """<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=b7f8cb2a84ee42c4bab76549a5d6ec86">National
Park Service, National Capital Region</a></th><td>Which park roads in the Washington area are open to cars, for the
national park bike rule, from its NCR Road Centerlines layer</td><td>U.S. public domain (a federal work)</td></tr>
"""

FIXES = {
    "routing": [
        (
            """A sidewalk leading into the
campus stays closed.</p>
""",
            """A sidewalk leading into the
campus stays closed.</p>
"""
            + _NPS
            + "\n",
            1,
        ),
    ],
    "acknowledgements": [
        (
            """which trails are open to bikes, from its Existing Trails layer</td><td>Florida public records, public
domain</td></tr>
""",
            """which trails are open to bikes, from its Existing Trails layer</td><td>Florida public records, public
domain</td></tr>
"""
            + _ACK,
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 40, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
