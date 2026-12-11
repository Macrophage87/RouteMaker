"""v0.38.0: the residual panel of 2026-12-11 (r5). Snow (group A): the snow on a way the
plows do not clear is waived against a busier route only for a trail or side path, never
for an unpaved way, and only up to what the calmer route's stress saving buys
(`refine.snow_waived_m`, `routing._snow_waived_s`); a long unpaved snow run is asked round
once on the same map leaning to pavement (`refine._ice_paved`); a way round the ice counts
the orange and red junctions it rides (`refine.ICE_JUNCTION_S`); Fast's more direct route
pays the plan's ice price and keeps to the 8% rule (`presets.fast_direct_reading`); a red
crossing held only for an 8% descent is asked round once more without it
(`red_crossings.held_steep`)."""

import common

FIXES = {
    "routing": [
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
        ("""its busy road costs is used (the owner's ask: direct, "with some reduction for LTS 4+"; the figures are our defaults,
unmeasured).""",
         """its busy road costs is used (the owner's ask: direct, "with some reduction for LTS 4+"; the figures are our defaults,
unmeasured). On a plan for ice, the more direct route's extra ice cost comes off the time it saves, and it is not
used where it has more descent of 8% or more than Fast's own.""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
