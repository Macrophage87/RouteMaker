"""v0.13.1: Plan in Spanish (#590), and the routing audit's new ride cues and U-turn rules (#594, #595, #597).
Applied to the built page after v130fix, as the other post-build fixes are."""
import common

FIXES = {
    "using": [
        # v0.13.1 (#590): most of Plan is in Spanish too.
        ("""Go, Ride, Roam, Settings, the place search and saved routes are in Spanish; Plan's
own labels and these guides are still in English.""",
         """Go, Ride, Roam, Settings, the place search and most of Plan (its ride settings, route
file, Layers, Save &amp; load, road info and the map's buttons) are in Spanish. Ride type names and descriptions,
Plan's own panel, the route's summary (the elevation chart, stress figures and the directions' controls), parts of
saved routes and these guides are still in English.""", 1),
    ],
    "accessibility": [
        # v0.13.1 (#594/#595, audit D27): Full's reassurance after a turn onto a long stretch.
        ("""<strong>Full</strong>, every turn, early and again close to it;""",
         """<strong>Full</strong>, every turn, early and again close to it, and just past a turn onto a stretch of a
mile [1.6 km] or more, how far it goes on: "Continue on Washington and Old Dominion Trail for 2 miles.";""", 1),
    ],
    "routing": [
        # v0.13.1 (#594/#595, audit D17, D21, D26, D27, D28): what else a cue says.
        ("""Cues say only the turn and the street.""",
         """Cues say the turn and the street, and a few things more. A stop gives its side of the street where the
router knows it: "You have reached stop 2, Union Market. Destination on your left." A destination on the left across a busy
(LTS 3 or more) two-way road with no bike facility is said early: "In 500 feet, the destination is across Georgia
Avenue, on your left." A painted or protected bike lane that ends on a street rated LTS 3 or calmer, with no lane
back within about 500 ft [150 m], is said at <strong>Full</strong>: "Bike lane ends on Connecticut Avenue Northwest." A turn onto an unnamed
path that leads to a named one names it: "Right onto the path to Rock Creek Trail". At <strong>Full</strong>, just
past a turn onto a stretch that runs on for a mile [1.6 km] or more, the ride says how far: "Continue on Washington
and Old Dominion Trail for 2 miles." A route that turns back on the same way, at a dead end or past a via point on
a spur, says so: "Make a U-turn on" the street in the directions, and "Make a U-turn" in the ride.""", 1),
        # The U-turn figure: no way ahead keeps a U-turn too, and after two ridden past the saving never does.
        ("""is used only if it is at least half a mile, 0.8 km, shorter, and then the first cue says Make a U-turn.""",
         """is used only if it is at least half a mile, 0.8 km, shorter, or there is no way ahead, and then the first cue
says Make a U-turn. On a busy road the U-turn is made at a traffic signal ahead instead, if one is within half a
mile; after two U-turns ridden past, the route ahead is kept whatever turning back would save.""", 2),
        ("""A U-turn is offered only when it saves at least 0.5 mi [0.8 km], and the cue says so plainly.""",
         """A U-turn is offered only when it saves at least 0.5 mi [0.8 km] or there is no way ahead (on a busy road, at a
signal ahead; after two ridden past, only when there is no way ahead), and the cue says so plainly.""", 1),
        # v0.13.1 (#595, audit S5/R1): after two ignored U-turns, the way ahead is planned first and kept.
        ("""ride on past, the third keeps your way: "New route found. Keep going ahead." If there is no way ahead, it""",
         """ride on past, the third is planned in the direction you are heading first, and that route is kept: "New route
found. Keep going ahead." If even that route turns round, because there is no way ahead, it""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V131:
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
