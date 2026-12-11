"""v0.38.0: the crossings along a side path or a sidewalk are priced on every ride type
(`routemaker.sidepath_crossings`; the owner, 2026-12-11: "Fix those crossings"). Fast asks a more
direct route once more off the long sidewalk it brought, where the quarter mile of Avoid refused it
only for that sidewalk (the R5 residual panel of 2026-12-11, Fast finding 1, `routing._fast_direct`).
A Mass Ride's choice prices an alley or service road ridden through as Avoid, and counts the
capacity price in the same units as the rest of the choice (Mass Ride findings 4 and 5,
`routing.choose_by_capacity`, `routing._mid_service`).

The residual panel of 2026-12-11 (r5). Snow (group A): the snow on a way the
plows do not clear is waived against a busier route only for a trail or side path, never
for an unpaved way, and only up to what the calmer route's stress saving buys
(`refine.snow_waived_m`, `routing._snow_waived_s`); a long unpaved snow run is asked round
once on the same map leaning to pavement (`refine._ice_paved`); a way round the ice counts
the orange and red junctions it rides (`refine.ICE_JUNCTION_S`); Fast's more direct route
pays the plan's ice price and keeps to the 8% rule (`presets.fast_direct_reading`); a red
crossing held only for an 8% descent is asked round once more without it
(`red_crossings.held_steep`).

v0.38.0 (round 6 residuals, the r5 panel of 2026-12-11), the direct guard and its neighbours:
below the top of the slider a first route more than a mile past the most direct one is weighed,
not only one past 1.5 times it (`routing._direct_guard`'s `from_floor`); a ride that holds LTS 4
weighs it at its own weight there (`routing._held_lts4_credit_m`); a way round rough path is
also taken by the worth rule (`fit_round.worth_round`). Tandem stays with the calm types on
sidewalks (the owner, 2026-12-11), so the Stress page is unchanged.

The r6 fixes from the residual panel of 2026-12-11 (reports/route-fitness-2026-12-10/r5-panel).
Group E: unpaved path priced for rides planned at speed or minding their surface (`core.fit_round`), Road Bike's
unmapped surface said, Novice's short runs along a busy road walked, its junction trade weighed, and a rating read
at another node of its junction not taken for the turn made (`core.novice_walks`, `routemaker.intersections`)."""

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
        ("""Snow moves a route off a trail,
side path or unpaved way only onto streets about as calm: against a busier route, by your own stress setting, the trail's snow is not
counted, since the street's own snow costs nothing here.""",
         """Snow on a trail or side path is weighed
against a busier route only as far as the calmer route's stress saving is worth extra distance (the same rule that
says how far a calmer route may go round), since the street's own snow costs nothing here; snow on an unpaved way
always counts in full. Where a route rides more than about 1.2 mi [2 km] of unpaved way under snow, the route that
leans to pavement is asked for once and weighed the same way, and it may be a little busier where the dirt's snow
pays for that. A way round the ice also counts each higher or very high stress junction it crosses, half a minute
each at likely and a minute at expected, since drivers stop worst there on ice. After the route is chosen, a very
high stress crossing still on it is asked round on a plan for ice too, and where the only way round has a descent of
8% or more, once more without that descent. The 1.2 mi and the half minute are our defaults, not measured.""", 1),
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
        ("""its busy road costs is used (the owner's ask: direct, "with some reduction for LTS 4+"; the figures are our defaults,
unmeasured).""",
         """its busy road costs is used (the owner's ask: direct, "with some reduction for LTS 4+"; the figures are our defaults,
unmeasured). On a plan for ice, the more direct route's extra ice cost comes off the time it saves, and it is not
used where it has more descent of 8% or more than Fast's own.""", 1),
        ("""so a long way round with no dirt or trail is held like any other.""",
         """so a long way round with no dirt or trail is held like any other. Below the top of the slider a route more
than a mile longer than the most direct one is weighed the same way even within 1.5 times it, so a few yards either
side of that line no longer decide the route. On Tandem, Cargo Bike with passengers and Novice and Nervous each
mile of LTS 4 or Avoid a longer route avoids counts as those ride types count it when choosing a route (as 8 miles
of LTS 3), not as 2, so a shorter route is not kept for a long run beside fast traffic.""", 1),
        ("""[400 m] or more of it, the route is planned once more without it and the better kept.""",
         """[400 m] or more of it, the route is planned once more without it and the better kept. The way round is also
kept where it avoids as much busy road and rough path as it adds in miles, a very high stress junction counted once
at the weight the longer-route comparison gives it.""", 1),
        # Anchored on the paragraph's last sentence: #1642's worth-rule sentence goes in before it.
        ("""The 0.2 mi, 0.25 mi and LTS 2.5
are our defaults, not measured.</p>""",
         """The 0.2 mi, 0.25 mi and LTS 2.5
are our defaults, not measured. A ride planned faster than 12.4 mph [20 km/h] (E-bike, Tandem, or your own speed
set above it) or on a bike that minds its surface (Fast, Cargo Bike, Tandem, Bikeshare, or All paved on) also counts
each stretch of unpaved path the map knows of, gravel included, as twice its length, and plans once more without it
from 0.25 mi [400 m]. The 12.4 mph is the router's own pace for a gravel bike; the twice is our default, not
measured.</p>""", 1),
        ("""always available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and
the better of the two kept.""",
         """always available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and
the better of the two kept. Where the route still rides such a road of unknown surface, its directions say "surface
not mapped".""", 1),
        ("""a way round that stretch and takes it where it rides at least a block less of such road and is no worse otherwise;
where there is none, a road with no sidewalk is still ridden.""",
         """a way round that stretch and takes it where it rides at least a block less of such road and is no worse otherwise;
a busier crossing on the way round counts against the busy road it takes off, at twice that road's weight, and only a
very high stress or Avoid-rated junction rules it out. A stretch ridden along the busy road itself counts from about
80 ft [25 m]; a shorter one, or one that only crosses the road, is a crossing. The 80 ft is our default, not measured.
Where there is no way round, a road with no sidewalk is still ridden.""", 1),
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
