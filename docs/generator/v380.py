"""v0.38.0: the crossings along a side path or a sidewalk are priced on every ride type
(`routemaker.sidepath_crossings`; the owner, 2026-12-11: "Fix those crossings"). Fast asks a more
direct route once more off the long sidewalk it brought, where the quarter mile of Avoid refused it
only for that sidewalk (the R5 residual panel of 2026-12-11, Fast finding 1, `routing._fast_direct`).
A Mass Ride's choice prices an alley or service road ridden through as Avoid, and counts the
capacity price in the same units as the rest of the choice (Mass Ride findings 4 and 5,
`routing.choose_by_capacity`, `routing._mid_service`)."""

import common

# The owner, 2026-12-11: "Fix those crossings" (`routemaker.sidepath_crossings`).
_SIDEPATH_CROSSINGS = """
<li><strong>Crossings along a side path</strong>: on every ride type and at every slider position, each
driveway, side street or road a side path or a sidewalk beside a road crosses counts as quiet riding, for the
chance of a driver turning across it: 5 seconds for a driveway, alley or parking entrance, 15 for a neighborhood
street, 30 for a busier road, and half that where a signal holds the crossing. A junction with its own cost (see
<a href="#junctions">Junctions</a>) is not counted again, and a trail crossing a road away from one is left to the junction's own cost. The order is
the owner's (driveways least, busy roads most); the seconds are our defaults, not measured.</li>"""

FIXES = {
    "routing": [
        ("""at, counted as that much quiet riding: see <a href="#junction-time">Time lost at junctions</a>.</li>""",
         """at, counted as that much quiet riding: see <a href="#junction-time">Time lost at junctions</a>.</li>"""
         + _SIDEPATH_CROSSINGS, 1),
    ],
    "ride-types": [
        ("""A
sidewalk rated LTS 4, in a stretch of sidewalk longer than 330 ft [100 m], counts as Avoid here, as it does when Fast
ranks routes.""",
         """A
sidewalk rated LTS 4, in a stretch of sidewalk longer than 330 ft [100 m], counts as Avoid here, as it does when Fast
ranks routes. Where that sidewalk is all that puts a route that saves enough time over the quarter mile of Avoid, the
same route is planned once more with that sidewalk left out, so it rides the road beside it, and weighed again. The
time saved counts the crossings along a side path each route leaves too (see
<a href="/about/routing.html#junction-time">Routing</a>), so a road beside a side path broken by driveways can win.""", 1),
    ],
    "mass-ride": [
        ("""RouteMaker weighs each of the router's routes this way and keeps
the one that leaves DC least, then the cheapest;""",
         """An alley, service road, parking aisle or driveway ridden through, more than
330 ft [100 m] from a start, stop or end, counts as an Avoid road here: hundreds of riders through an alley meet
delivery trucks and blind garage exits (the way into a station car park or a park road at an end still counts at its
width; the 330 ft is our default, not measured). The extra time a narrow road costs is weighed as the router weighs
riding time (about 2.2 times its seconds, measured on the router), so it counts as much as the time a longer way
adds. RouteMaker weighs each of the router's routes this way and keeps
the one that leaves DC least, then the cheapest;""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
