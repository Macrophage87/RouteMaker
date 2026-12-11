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
at another node of its junction not taken for the turn made (`core.novice_walks`, `routemaker.intersections`).

The seeks of the 2026-12-11 residual panel (round 6, group C). Mountain Goat ranks the climbs it asks
for by what they are worth for their extra distance, asks only those with room in the budget, replaces a route of
no use with the next climb, and seeks on a loop or a plan with stops leg by leg (`core.hillseek`). Mountain Bike
counts an unpaved path that is not a mountain-bike trail at 0.75 of a road mile (the owner's call of 2026-12-11:
singletrack at your level weighs less than a gravel path), seeks a loop's way back and on a plan for ice, and asks
a run cut back where its route came back too long (`routemaker.mtbmode`, `core.dirtseek`). Group Ride's path rule
asks the roads-only route too, prices unpaved above an LTS 3 street, and leaves street cycletracks at their rating
(`core.winding_round`).

Steep grades and route ends (the r5 residual panel of 2026-12-11, group D). The steep round looks
round very steep descents on the ride types warned of them, keeps a climb's dip out with it, and may end a short
walk from a point on a hill (`core.steep_round`); the direct guard does not swap in more very steep descent on those
ride types on a dry plan either (`refine.steeper_swap`); a walk-in is drawn only where it is worth walking, and a
route that passes near its end and rides on round to it stops at the pass where walking in is quicker
(`routing.walk_worth_it`, `routing.pass_walk_end`); a Mass Ride prices its climbing by its own flow model and is
offered a route round its steep grades (`routing.mass_hill_s`, `routing.steep_candidate`).

v0.38.0: a Novice and Nervous route that still rides a stretch busier than the ride type accepts, after its walks,
is flagged in one line with the warnings, in Plan and in Go: the busy road and its length, and in Plan on tap why it stays
(no calmer way, or a calmer way too far past the rider's target distance) and that transit can skip it (Stephen
2026-12-11: "If there's no other way, it should be clearly flagged"). The answer's `novice.over_ceiling` is true only
where a busy stretch is kept for that ceiling, never on a calm route (the 2026-12-10 route review, R5 Novice panel).

Novice and Nervous has no distance ceiling (Stephen 2026-12-11: "No cap. Unlike Trailmaxxing, this is intended for
people who can't accept busier stretches."): not its 1.4 times the router's own route, nor the direct guard's 1.5 times
the most direct route at the top of the slider (`presets.Preset.ceiling_ratio` None, `routing._direct_guard` below
the top only). Its calm search is bounded by its time, each longer way still bought by the busy road it avoids.

Novice and Nervous prices real LTS 4, 4.5 and Avoid as Avoid (Stephen 2026-12-11: "Only for LTS3, treat LTS4+ like
Avoid for Novice"): Avoid's entry charge for each stretch of real LTS 4 ridden, and a way round real LTS 4 and up
always worth its miles in the calm search, the direct guard and the fit round (`presets.EXPOSURE_NOVICE`,
`refine.avoid_removed`). Real LTS 3 keeps the worth rule's trade.

Round 8, group H (Stephen's calls of 2026-12-11 on the r7 panel's four open questions). Trailmaxxing's
ceiling is measured from the rider's target distance where one is set, 1.6 times it in place of 1.25
(`presets.target_ceiling_m`), and a heavy-traffic stretch it could not get round is flagged
(`core.held_busy`). Gravel keeps riding level 1 and unrated mountain-bike trails at a gravel path's
price, and a stretch on one says "natural-surface trail" (`core.trail_words`). A red junction's price
rises with the slider to 25 minutes at the calm end (`refine.red_detour_s_for`). Cargo Bike and Tandem
take no median-refuge credit where no signal holds the road (`intersections.refuge_factor`).
"""

import common

# The owner, 2026-12-11: "Fix those crossings" (`routemaker.sidepath_crossings`).
_SIDEPATH_CROSSINGS = """
<li><strong>Crossings along a side path</strong>: on every ride type and at every slider position, each
driveway, side street or road a side path or a sidewalk beside a road crosses counts as quiet riding, for the
chance of a driver turning across it: 5 seconds for a driveway, alley or parking entrance, 15 for a neighborhood
street, 30 for a busier road, and half that where a signal holds the crossing. A junction with its own cost (see
<a href="#junctions">Junctions</a>) is not counted again, and a trail crossing a road away from one is left to the junction's own cost. The order is
the owner's (driveways least, busy roads most); the seconds are our defaults, not measured.</li>"""

_NOVICE_FLAG = (
    " A busy stretch still on the route is flagged in one line above the offer, with the road and its length, and is\n"
    "counted with the alerts when Go's sheet is pulled down to the totals; in Plan, tap it for why it stays: no calmer way was found, or a\n"
    "calmer way is too far past your target distance."
)

# Round 8, group H: Stephen's four calls of 2026-12-11.
_LONG_BIKE = (
    " At a divided road that no signal holds, it gets no credit for the median: a long bike does not fit the island,\n"
    "so the crossing counts in full (see <a href=\"/about/routing.html#junctions\">Junctions</a>)."
)
_RED_PRICE = """
<p>When routes are compared, a junction marked red also counts as extra riding on top of its cost, more the calmer
the traffic slider is set: 25 minutes at the calm end, about 20 at Low-stress, 18 at Prefers quiet, and 2.5 at the
traffic-tolerant end. A longer way round one must still be worth its extra distance, and each red junction it avoids
is worth up to that much riding. Riders have told us that bad junctions were priced too low: before, a red junction
counted 10 minutes from Prefers quiet up. The 25 minutes is our pick within the owner's range of 20 to 30; the
straight line between the two ends is our default, not measured.</p>"""

FIXES = {
    "using": [
        ("""appear beside the route,
each naming the busy stretch it avoids.</li>""",
         """appear beside the route,
each naming the busy stretch it avoids.""" + _NOVICE_FLAG + "</li>", 1),
    ],
    "routing": [
        ("""A median refuge cuts a crossing to 0.75 times and a marked trail crossing to half.""",
         """A median refuge cuts a crossing to 0.75 times (not on Cargo Bike or Tandem where no signal holds the road: a long bike does not fit the island, so the crossing counts in full) and a marked trail crossing to half.""", 1),
        ("""those costing at least 3,100 ft [945 m] are marked red. Each warning describes the road, the
movement and the control in words.</p>""",
         """those costing at least 3,100 ft [945 m] are marked red. Each warning describes the road, the
movement and the control in words.</p>""" + _RED_PRICE, 1),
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
    "ride-types": [
        # Round 8, group H: Stephen's calls of 2026-12-11.
        ("""buy a real cut in stress, never past 1.25 times the target. With no target it stays within 1.6 times the
router's quickest route (and at least 1 mi [1.6 km] more).""",
         """buy a real cut in stress, never past 1.6 times the target: the limit is measured from the distance you mean
to ride, so a long ride between two near points is not held to the direct route. With no target it stays within 1.6
times the router's quickest route (and at least 1 mi [1.6 km] more). Where the route still rides more than 330 ft
[100 m] of heavy-traffic road (LTS 4 or Avoid) that it could not get round, it is flagged in one line with the
warnings, naming the road and its length (the 330 ft is our default, not measured).""", 1),
        ("""<p>Unpaved roads and trails cost nothing extra. It does not yet seek them out.""",
         """<p>Unpaved roads and trails cost nothing extra. It does not yet seek them out. It rides mountain-bike trails
rated Green (0 or 1) and unrated ones, which are mostly natural-surface trails within a gravel bike's range, at the
same cost as a gravel path; harder trails stay Mountain Bike's. A stretch that is mostly on one reads "natural-surface trail" in the
directions, on every ride type but Mountain Bike.""", 1),
        ("""<h3>Cargo Bike</h3>
<p>A long, heavy bike.""",
         """<h3>Cargo Bike</h3>
<p>A long, heavy bike.""" + _LONG_BIKE, 1),
        ("""<h3>Tandem</h3>
<p>For a bicycle built for two.""",
         """<h3>Tandem</h3>
<p>For a bicycle built for two.""" + _LONG_BIKE, 1),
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
        # R5 panel cross-cutting 5 (`core.fit_round`, UNPAVED_PATH_KMH, UNPAVED_PATH_FACTOR).
        # Anchored on the paragraph's last sentence: #1642's worth-rule sentence goes before it.
        ("""The 0.2 mi, 0.25 mi and LTS 2.5
are our defaults, not measured.</p>""",
         """The 0.2 mi, 0.25 mi and LTS 2.5
are our defaults, not measured. A ride planned faster than 12.4 mph [20 km/h] (E-bike, Tandem, or your own speed
set above it) or on a bike that minds its surface (Fast, Cargo Bike, Tandem, Bikeshare, or All paved on) also counts
each stretch of unpaved path the map knows of, gravel included, as twice its length, and plans once more without it
from 0.25 mi [400 m]. The 12.4 mph is the router's own pace for a gravel bike; the twice is our default, not
measured.</p>""", 1),
        # R5 panel Road Bike 6 (`fit_round.say_unmapped`).
        ("""always available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and
the better of the two kept.""",
         """always available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and
the better of the two kept. Where the route still rides such a road of unknown surface, its directions say "surface
not mapped".""", 1),
        # R5 panel Novice 2 and 3 (`novice_walks.ALONG_MIN_M`, `novice_walks.junctions_worth`).
        ("""a way round that stretch and takes it where it rides at least a block less of such road and is no worse otherwise;
where there is none, a road with no sidewalk is still ridden.""",
         """a way round that stretch and takes it where it rides at least a block less of such road and is no worse otherwise;
a busier crossing on the way round counts against the busy road it takes off, at twice that road's weight, and only a
very high stress or Avoid-rated junction rules it out. A stretch ridden along the busy road itself counts from about
80 ft [25 m]; a shorter one, or one that only crosses the road, is a crossing. The 80 ft is our default, not measured.
Where there is no way round, a road with no sidewalk is still ridden.""", 1),
        (
            """On Group Ride so does every path shared with people on foot and every unpaved
stretch: a group riding two abreast does not fit a shared path, so the route moves to a road where one is no
busier than LTS 3.""",
            """On Group Ride so does every path shared with people on foot and every unpaved
stretch: a group riding two abreast does not fit a shared path, so the route moves to a road where one is no
busier than LTS 3. A street cycletrack, a bike way beside a road that people on foot do not share, keeps its own
rating. An unpaved stretch counts more than an LTS 3 street: half the step from LTS 3 to LTS 4 more, and a rough
one the whole step, since road tires do not fit dirt (our defaults, not measured). Beside its first ask it also
asks for the route that keeps to roads (as Keep to roads, not trails plans it) and takes it by the same
rules.""",
            1,
        ),
        # Novice flag (#1645).
        ("""or the route is more than 1.5 times the most direct one, RouteMaker offers transit and bikeshare
instead.""",
         """or the route is more than 1.5 times the most direct one, RouteMaker offers transit and bikeshare
instead. A busy stretch left on the route is flagged in one line, with the road and its length.""", 1),
        # Novice and Nervous: no distance ceiling (Stephen 2026-12-11, "No cap"). After the flag's, which
        # anchors on the sentence's end.
        ("""Detours are kept shorter than on Trailmaxxing (at most
1.4 times the length of the router's quickest route, or of 1.5 times the most direct route if that is shorter,
and more than 1.5 times the most direct route or a mile
more only where the extra miles avoid at least as much busy road). Where a route still has to use real LTS 3 or worse, the detour
limit is reached, or the route is more than""",
         """There is no limit on how far a route may go
round a busy road (Stephen, 2026-12-11: "No cap. Unlike Trailmaxxing, this is intended for people who
can't accept busier stretches"): the calm search keeps looking for a calmer way for as long as the plan's time
allows. Heavy-traffic roads (real LTS 4, 4.5) count as Avoid roads do (Stephen, 2026-12-11: "Only for LTS3, treat
LTS4+ like Avoid for Novice"): a way round them is always taken, however much longer, and each time a route turns
onto one and rides it, it pays the same large charge as entering an Avoid road. Nothing is closed: where
there is no other way the road is still used, and flagged. A longer way round a busy road (real LTS 3) is taken
only where the busy road it avoids is worth the extra miles, by the same rule as Trailmaxxing. Walking the bike
past a short busy stretch, and the transit offer, are as before. A target distance you set still holds it to 1.25
times that. Where a route still has to use real LTS 3
or worse, or the route is more than""", 1),
    ],
    "stress": [
        ("""is, so it strongly prefers paths and LTS 1 streets, with shorter detours than
      Trailmaxxing.</li>""",
         """is, so it strongly prefers paths and LTS 1 streets, and has no limit on how far
      it goes round a busy road (Stephen, 2026-12-11: "No cap"). Heavy-traffic roads (LTS 4 and 4.5) count as
      Avoid: a way round them is always taken, however long; a way round an LTS 3 road must be worth its extra
      miles.</li>""", 1),
        # Junction dots before the closest zoom (`core.junction_raters.BOX_ALWAYS`; Stephen, 2026-12-11: "Rated 3+
        # plus signals, all-way stops"). An all-way stop is the router's reading, stored by `mark_all_way_stops`.
        ("""On the map, the junctions
rated 3 or more show from zoom 17, and every rated junction only at the closest zoom, the route's own junctions
included.""",
         """On the map, the junctions
rated 3 or more, every junction with a traffic signal and every all-way stop show from zoom 17, and every rated
junction only at the closest zoom, the route's own junctions included.""", 1),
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
        # The group's hill price and its steep candidate (`routing.mass_hill_s`, `routing.steep_candidate`; the r5
        # panel, Mass Ride 1 and 2).
        ("""<li><strong>Hills are avoided strongly.</strong></li>""",
         """<li><strong>Hills are avoided strongly.</strong> Choosing among routes, a climb is priced by the group's
own flow model (see <a href="#hills">Hills</a>): the time the group loses slowing on it, and, where the grade lowers a
road below what the ride size needs, the hold that adds, with the steep-grade price on top. So a steady 3% costs
little and an 8% pitch a lot. Where every route found has a steep grade, one more is asked for with those stretches
left out and weighed with the rest. The hill factors are the model's, not measured.</li>""", 1),
    ],
    "trails": [
        (
            """<li><strong>Trail seeking:</strong> a mile of trail counts as half a mile of road when routes are
compared. A mile at your preferred level counts as 0.4, and one level away as 0.45. Between two points,
and on a loop's way out, it also asks for routes through the mountain-bike trails near the line, up to
your hardest level, and compares them the same way. It asks only for trail that could be worth its extra
distance by that count. Such a route may be up to half again as long as the direct one (1.5 times; our
default, not measured).</li>""",
            """<li><strong>Trail seeking:</strong> a mile of mountain-bike trail counts as half a mile of road when routes
are compared. A mile at your preferred level counts as 0.4, and one level away as 0.45. A mile of unpaved path that
is not a mountain-bike trail, such as a gravel towpath, counts as 0.75, so singletrack at your level wins over a
gravel path beside it (the owner's call; 0.75 is our default, not measured). Between two points, and on a loop's
way out and its way back, it also asks for routes through the mountain-bike trails near the line, up to your
hardest level, and compares them the same way, on a plan for ice too. It asks only for trail that could be worth
its extra distance by that count. Such a route may be up to half again as long as the direct one (1.5 times; our
default, not measured). A route through one stretch of trail that comes back too long is asked once more through
the stretch cut back by one and a half times the overshoot, and a route that rides back over its own way is
allowed a tenth of the trail it asks for more than the direct route does, for the shared way in and out of a
trail park's loops; a route of no use is replaced by the next stretch, up to six asks. These figures are our
defaults, not measured.</li>""",
            1,
        ),
        (
            """<li><strong>Connecting roads:</strong> LTS 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km].""",
            """<li><strong>Connecting roads:</strong> LTS 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km]; a short LTS 4 stretch in the middle of a busy road does not split it into two gaps.""",
            1,
        ),
        (
            """you get the direct one. The 40 ft and the 79 ft a mile are our defaults, not measured.</p>""",
            """you get the direct one. The 40 ft and the 79 ft a mile are our defaults, not measured. It asks first for
the climbs worth most for their extra distance by that same rule, and for one that leads on toward your end
before one that turns back; it asks only for a climb whose estimated route leaves room in the budget (at most 85%
of it), single climbs before a pair, three at once, and replaces a route that comes back too long or doubling
back with the next climb, up to six asks. On a loop, or with stops, it looks along each leg between your points,
within that leg's share of the budget, and asks the best of each leg together too; a loop's way back that
rides a climb it went looking for is kept as it is. The 85% and the six asks are our defaults, not
measured.</p>""",
            1,
        ),
        (
            """<p>It does not add climb routes to a loop, which would only go up a climb and back down. Rough
surfaces cost very little.""",
            """<p>Start and end in one place with no stop between, and it adds no climb routes: they would only go up
a climb and back down. Rough surfaces cost very little.""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
