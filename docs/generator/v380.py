"""v0.38.0: steep grades and route ends (the r5 residual panel of 2026-12-11, group D). The steep round looks
round very steep descents on the ride types warned of them, keeps a climb's dip out with it, and may end a short
walk from a point on a hill (`core.steep_round`); the direct guard does not swap in more very steep descent on those
ride types on a dry plan either (`refine.steeper_swap`); a walk-in is drawn only where it is worth walking, and a
route that passes near its end and rides on round to it stops at the pass where walking in is quicker
(`routing.walk_worth_it`, `routing.pass_walk_end`); a Mass Ride prices its climbing by its own flow model and is
offered a route round its steep grades (`routing.mass_hill_s`, `routing.steep_candidate`)."""

import common

FIXES = {
    "routing": [
        # The steep round (`core.steep_round`; the r5 panel, Cargo 1 and 5, E-bike 2).
        ("""and the 160 ft are our defaults, not measured.""",
         """and the 160 ft are our defaults, not measured. On Cargo Bike, Tandem, E-bike and Novice and Nervous, a
very steep descent of 10% or more is asked round the same way, at any Hills setting: those bikes brake hard on one.
Where a very steep climb comes within about 0.9 mi [1.5 km] after a descent that dropped at least half its height,
the descent and the low street between are kept out too, so the way round stays high. Where the pitch is within
1,000 ft [300 m] of the start or the end, a way round that starts or ends up to 1,000 ft [300 m] away is taken, its
walk counted at walking pace, and you walk the rest. The 10%, 0.9 mi, half and 1,000 ft are our defaults, not
measured.""", 1),
        # The dry descent hold (`refine.steeper_swap`; the r5 panel, E-bike 2).
        ("""Which ride types, and which way, are our defaults, unmeasured.""",
         """Which ride types, and which way, are our defaults, unmeasured. On a ride type warned of descents, ice or
no ice, a first route past 1.5 times the most direct one is never swapped for one with more descent of 8% or more;
the router's own route stays, whatever it rides.""", 1),
        # Walk-ins worth walking, and stopping at a pass (`routing.walk_worth_it`,
        # `routing.pass_walk_end`; the r5 panel, Cargo 4 and E-bike 4).
        ("""200 ft to half a mile [60 to 800 m] away the walk is drawn on the map beside the route.""",
         """200 ft to half a mile [60 to 800 m] away the walk is drawn on the map beside the route. A walk is drawn
only where it is worth walking: no longer than three times the straight gap plus 330 ft [100 m], and ending at least
half that gap nearer the point. Where a route passes within 1,000 ft [300 m] of its end and then rides on round, at
least three times as far, to reach it, it stops at the pass where walking in from there is quicker (not on a loop or
a Mass Ride). These figures are our defaults, not measured.""", 1),
    ],
    "mass-ride": [
        # The group's hill price and its steep candidate (`routing.mass_hill_s`, `routing.steep_candidate`; the r5
        # panel, Mass Ride 1 and 2).
        ("""<li><strong>Hills are avoided strongly.</strong></li>""",
         """<li><strong>Hills are avoided strongly.</strong> Choosing among routes, a climb is priced by the group's
own flow model (see <a href="#hills">Hills</a>): the time the group loses slowing on it, and, where the grade lowers a
road below what the ride size needs, the hold that adds, with the steep-grade price on top. So a steady 3% costs
little and an 8% pitch a lot. Where every route found has a steep grade, one more is asked for with those stretches
left out and weighed with the rest. The hill factors are the model's, not measured.</li>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
