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

Snow by tire (the round-7 panel of 2026-12-11, group C): Road Bike, Fast and Group Ride pay twice
the snow price and read a snowed trail or side path as LTS 3 in the Traffic-wins guards
(`presets.snow_scale`, `presets.snow_path_exposure`, `refine.snow_exposure_m`); the ice rounds and
the level rounds' guard let a way round be busier by what the snow it leaves pays for
(`refine.ice_busier`, `refine.level_round_refusal`); a long snowed trail run is asked round once
on those types (`refine._ice_trail`); added dirt on a snow plan must pay for its snow
(`refine.snow_dirt_unpaid`); the snow rounds say both routes' figures and `same_route`.

Round 8 (the r7 panel of 2026-12-11, group B): the 8% rule is a price, not a veto. On a plan for
ice a route with more very steep descent pays the ice price for it wherever routes are compared
(`refine.better`, `routing._guard_worth`, the first choice, `presets.fast_direct_reading`); dry,
on Cargo, Tandem and E-bike, a very steep descent costs the worth rule's distance what its grade
is past 8% (`refine.dry_descent_s`). The steep round says why each way round was refused, asks
once more without a red junction a refused way round rode (`red_crossings.exclude_both`), asks
an end near a pitch once as anywhere within 300 m (`steep_round.walk_end_request`), and what is
left is said in the route's notes (`steep_round.left_of`, the app's `steepRoundNote`).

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
walk from a point on a hill (`core.steep_round`); the direct guard weighs very steep descent on those
ride types on a dry plan too (`refine.dry_descent_s`; a veto until round 8); a walk-in is drawn only where it is worth walking, and a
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

# Round 8 (the r7 panel of 2026-12-11, group G). Fast's quarter mile of Avoid reads Avoid road only: a long
# sidewalk rated LTS 4 stays in the time asked, and each route used with over a quarter mile of it is planned once
# more off it (`presets.fast_direct_reading`, `routing._fast_direct`). Novice's flag counts the busy stretches and
# says their whole length, and Plan names each (`routing.busy_stretches`). A Mass Ride with stops is chosen by
# capacity leg by leg, and a ride that comes back onto its own tail is priced and reported
# (`routing.mass_legs_by_capacity`, `mass_route.self_overlap`). A route that rides away from its start and back
# past it begins at the pass where walking there is quicker (`routing.pass_walk_start`).
#
# Round 9 (the r8 panel of 2026-12-11, group U). Cargo Bike's steep round prices a very steep climb the rider
# cannot hold as pushed, and weighs "busier" against that price (`steep_round.push_s`, `steep_round.push_buys`,
# `hill_cost.push_extra_s`); its walk-end ask keeps off the red its other ask left out. A Mass Ride's own tail is
# read along the streets just ridden, and a leg is scored joined to the legs before it (`mass_route._group_back_m`,
# `routing.mass_legs_by_capacity`); `hills_avoid` says the group's hill price in its two parts.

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
    "calmer way is too far past your target distance. Where the route has more than one busy stretch, the line says\n"
    "their length in all and how many there are, and in Plan the tap lists each by its road, level and length, the\n"
    "worst first. A stretch no longer than a crossing, about 260 ft [80 m], is not listed."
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
        # Snow by tire (the round-7 panel of 2026-12-11, C): chained on the entry above.
        ("""8% or more, once more without that descent. The 1.2 mi and the half minute are our defaults, not measured.""",
         """8% or more, once more without that descent. The 1.2 mi and the half minute are our defaults, not measured.
Narrow tires pay more for snow: on Road Bike, Fast and Group Ride every snow price is doubled, and a trail or side
path under snow counts as busy as an LTS 3 street when a way round it is weighed, so a plowed LTS 3 street beside a
snowed trail is not turned down as the busier route; LTS 4, Avoid and worse junctions still count in full. On
those three, where a route rides more than about 1.2 mi [2 km] of off-street trail under snow, a route that keeps
off that trail is asked for once and taken only where it is the better route with the snow counted. On every ride
type that pays for snow, a way round an unpaved stretch under snow may be busier by no more than that stretch's
snow price, and a route that would add an unpaved stretch under snow is taken only where the busy road and
junctions it removes, with any distance it saves, are worth at least that snow price. Snow is still a price and
never closes a way, and Mountain Bike still pays none. The doubling and the LTS 3 count are our defaults, not
measured.""", 1),
        # Round 9, group R (the r8 panel of 2026-12-11): chained on the entry above
        # (`refine.snow_waived_m`, `refine.worth_it`'s `ice_at_par`, `refine.snow_buys_busier`,
        # `refine._ice_trail_again`).
        ("""never closes a way, and Mountain Bike still pays none. The doubling and the LTS 3 count are our defaults, not
measured.""",
         """never closes a way, and Mountain Bike still pays none. The doubling and the LTS 3 count are our defaults, not
measured. Novice and Nervous reads every street one level busier than it is rated, but a trail's snow is set aside
only against a street that is busier by its real rating: an LTS 2 street is about as calm as the trail, so against
it the snow counts in full. At the calm end of the Traffic slider, the ice and snow a longer route adds must be
matched by the busy road it takes off, foot for foot, as at Low-stress and below; before v0.38.0 they were counted
there as extra distance, at a fifth of their cost. A red junction a route takes off still buys its own price in
riding there, about 25 minutes, in ice and snow as in distance. On
Road Bike, Fast and Group Ride, where the route that keeps off a snowed trail is turned down, one more is asked for
that also keeps off the busy road, or the further snowed trail, that the first one came back on; and once a route
has left a snowed trail, a later way round a steep descent may still be as much busier as that trail's snow pays
for. These add no new figures.""", 1),
        # The steep round (`core.steep_round`; the r5 panel, Cargo 1 and 5, E-bike 2).
        ("""and the 160 ft are our defaults, not measured.""",
         """and the 160 ft are our defaults, not measured. On Cargo Bike, Tandem, E-bike and Novice and Nervous, a
very steep descent of 10% or more is asked round the same way, at any Hills setting: those bikes brake hard on one.
Where a very steep climb comes within about 0.9 mi [1.5 km] after a descent that dropped at least half its height,
the descent and the low street between are kept out too, so the way round stays high. Where the pitch is within
1,000 ft [300 m] of the start or the end, a way round that starts or ends up to 1,000 ft [300 m] away is taken, its
walk counted at walking pace, and you walk the rest. Where a pitch that close to the start or the end has no way
round, the route is asked for once more to anywhere within 1,000 ft [300 m] of that point, and taken where it is
better with its walk counted and the walk does not itself climb at more than 5%. Where a way round loses only
because it crosses a very high stress junction your route does not, it is asked for once more without that
junction too. A very steep stretch that is still on the route is said with the route's notes. The 10%, 0.9 mi,
half and 1,000 ft are our defaults, not measured. On Cargo Bike without a motor, a very steep climb the rider cannot
hold at 5 mph [8 km/h] for as long as it lasts, at the bike's loaded weight and your Hills setting, is counted as
pushed when a way round it is weighed: its time on foot beside the bike, and four seconds more for each second
pushed, the same price pushing has everywhere else. So 850 ft [258 m] at 11% with passengers counts about 21 minutes
more than it did, and a level way round wins unless it is far longer or crosses a very high stress junction. A way
round may then be busier too, by as much LTS 3 as the pushing it saves is worth in flat riding, where before a
busier way round was always turned down. The pitch counts in part from where it is just past the rider and in full
where it takes half again what the rider can hold; that half, and counting it on Cargo Bike only, are our defaults,
not measured.""", 1),
        # The dry descent price (`refine.dry_descent_s`; the r5 panel, E-bike 2; a veto until
        # round 8, the r7 panel, B).
        ("""Which ride types, and which way, are our defaults, unmeasured.""",
         """Which ride types, and which way, are our defaults, unmeasured. On Cargo Bike, Tandem and E-bike a very
steep descent also counts when two routes are weighed for their distance: nothing at 8%, rising to about 0.46 seconds of
flat riding per foot [1.5 s per meter] at 11% and beyond, so 700 ft [210 m] at 12% counts like about 1.3 mi [2.1 km] more on an E-bike,
and two short pitches at 8% count for almost nothing. A price, never a rule: a route with such a descent is still
chosen where the way round it is too far. The 0.46 seconds is our default, not measured.""", 1),
        # The ice hold is the ice price (round 8, the r7 panel, B).
        ("""On a plan for ice, on every ride type but
Mountain Bike, a route is never swapped for one with more descent of 8% or more; the route the plan starts from stays,
whatever it rides, so nothing is closed (our default, not measured).""",
         """On a plan for ice a descent of 8% or more is paid for in that ice cost,
by its grade and by how likely the ice is, wherever two routes are compared; a route with more of it is no longer
ruled out for that alone (until v0.38.0 it was, which sent some rides onto a busy road to miss a short pitch).
Nothing is closed.""", 1),
        # Walk-ins worth walking, and stopping at a pass (`routing.walk_worth_it`,
        # `routing.pass_walk_end`; the r5 panel, Cargo 4 and E-bike 4).
        ("""200 ft to half a mile [60 to 800 m] away the walk is drawn on the map beside the route.""",
         """200 ft to half a mile [60 to 800 m] away the walk is drawn on the map beside the route. A walk is drawn
only where it is worth walking: no longer than three times the straight gap plus 330 ft [100 m], and ending at least
half that gap nearer the point. Where a route passes within 1,000 ft [300 m] of its end and then rides on round, at
least three times as far, to reach it, it stops at the pass where walking in from there is quicker (not on a loop or
a Mass Ride). The start is weighed the same way: where a route rides away from its start and comes back within
1,000 ft [300 m] of it, as from a one-way station road whose exit turns the wrong way, it begins at that pass where
walking there is quicker than riding round. These figures are our defaults, not measured.""", 1),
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
ranks routes: it is charged in the time a route must save, half more than the road beside it. It is not in the
quarter mile, which is for Avoid roads, so a route that saves the time is not refused for a sidewalk the rider would
leave for the road. Where a route used has more than a quarter mile [0.4 km] of such sidewalk, the same route is
planned once more with that sidewalk left out, so it rides the road beside it, and whichever saves more beyond what
its busy road costs is kept. The
time saved counts the crossings along a side path each route leaves too (see
<a href="/about/routing.html#junction-time">Routing</a>), so a road beside a side path broken by driveways can win.""", 1),
        ("""its busy road costs is used (the owner's ask: direct, "with some reduction for LTS 4+"; the figures are our defaults,
unmeasured).""",
         """its busy road costs is used (the owner's ask: direct, "with some reduction for LTS 4+"; the figures are our defaults,
unmeasured). On a plan for ice, the more direct route's extra ice cost comes off the time it saves; a descent of 8%
or more is in that cost, by its grade and by how likely the ice is, and does not rule the route out by itself.""", 1),
        ("""so a long way round with no dirt or trail is held like any other.""",
         """so a long way round with no dirt or trail is held like any other. On Mountain Bike the limit is
longer by what its trail saves when routes are compared, not by the whole trail distance: about half a mile for a
mile of mountain-bike trail and a quarter for a mile of unpaved path or track. Below the top of the slider a route more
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
instead. A busy stretch left on the route is flagged in one line, with the road and its length; where there is more
than one, the line says their length in all and how many there are, and in Plan a tap lists each by its road, the
worst first (heavy traffic before a longer busy road).""", 1),
        # Novice and Nervous: no distance ceiling (Stephen 2026-12-11, "No cap"). After the flag's, which
        # anchors on the sentence's end.
        ("""Detours are kept shorter than on Trailmaxxing (at most
1.4 times the length of the router's quickest route, or of 1.5 times the most direct route if that is shorter,
and more than 1.5 times the most direct route or a mile
more only where the extra miles avoid at least as much busy road). Where a route still has to use real LTS 3 or worse, the detour
limit is reached, or the route is more than""",
         """There is no limit on how far a route may go
round a busy road (the owner's rule: unlike Trailmaxxing, this ride type is for people who can't accept busier
stretches): the calm search keeps looking for a calmer way for as long as the plan's time
allows. Heavy-traffic roads (real LTS 4, 4.5) count as Avoid roads do (the owner's rule; real LTS 3 keeps its own
price): a way round them is always taken, however much longer, and each time a route turns
onto one and rides it, it pays the same large charge as entering an Avoid road. Nothing is closed: where
there is no other way the road is still used, and flagged. A longer way round a busy road (real LTS 3) is taken
only where the busy road it avoids is worth the extra miles, by the same rule as Trailmaxxing. It still suggests
walking the bike past a short busy stretch, and still offers transit. A target distance you set still holds it to 1.25
times that. Where a route still has to use real LTS 3
or worse, or the route is more than""", 1),
        # The r7 panel of 2026-12-11, group A (`routing._run_weight_m`, `routing._guard_ratio`,
        # `routing._held_lts4_credit_m`; Default 1 and 4, Tandem 2.1 and 2.2). After the r6 guard
        # sentence, which it anchors on.
        ("""of LTS 3), not as 2, so a shorter route is not kept for a long run beside fast traffic.""",
         """of LTS 3), not as 2, so a shorter route is not kept for a long run beside fast traffic. A long unbroken busy
stretch counts for more than its length in this comparison: each foot past 1 mi [1.6 km] of LTS 3 or worse in one
run, and past 0.25 mi [400 m] of LTS 4 or worse in one run, counts twice, so a longer route can be worth going round
one long run where it would not be for the same length in short pieces. From Default's Traffic setting up to low
stress (70 to 80 on the slider) the extra distance a route may add for each mile of busy road it avoids rises from
one mile to two. A sidewalk beside a busy road counts once, as Avoid, on Tandem as on the other calm ride types,
not as the road beside it as well. Where a busier route is kept and it still has such a run, the route says so in
one line, with the run's length. The 1 mi, the 0.25 mi, the twice and the two miles are our defaults, not
measured.""", 1),
        # Round 9 (the r8 panel of 2026-12-11, group P: `routing._run_lts3_share`,
        # `routing._guard_calmer`, `routing._guard_verdict`). Anchors on the sentence above.
        ("""The 1 mi, the 0.25 mi, the twice and the two miles are our defaults, not
measured.""",
         """The 1 mi, the 0.25 mi, the twice and the two miles are our defaults, not
measured. The long-run count for LTS 3 follows the Traffic slider: nothing at Default's setting and below (a Road
Bike or a Group Ride goes out to ride miles of LTS 3 country road), all of it at low stress, and a straight line
between (our default, not measured). The count for a long run of LTS 4 is the same at every setting. A long run of LTS 4
is weighed against a very high stress junction on the other route, in the same figure, so neither wins unweighed;
and what a route saves by leaving a long run, less anything it loses by the mile for it (that junction), also pays
for the climbing it adds, not only for its length.""", 1),
        # The r7 panel, Novice 2.1 and 2.2 (`novice_walks.junctions_worth`, `novice_walks.adds_unwalked`).
        ("""a busier crossing on the way round counts against the busy road it takes off, at twice that road's weight, and only a
very high stress or Avoid-rated junction rules it out.""",
         """a busier crossing on the way round counts against the busy road it takes off, at twice that road's weight plus,
for each stretch no longer ridden, the charge for entering an Avoid road (as the route search itself counts such a
road), and only a very high stress or Avoid-rated junction rules it out. A way round a very high stress crossing that
is looked for after this is not taken where, after its own walks, it leaves more such road to ride.""", 1),
        # The r7 panel, Novice 2.3 (`novice_walks.direct_instead`). After the no-cap paragraph.
        ("""A target distance you set still holds it to 1.25
times that.""",
         """A target distance you set still holds it to 1.25
times that. Where the calm route comes out more than 1.5 times the most direct one, the direct route is read too,
with its walks: it is used where it leaves no heavy-traffic road to ride and the busy road (LTS 3) the longer route
avoids is not worth its extra miles by that same rule. This is not a limit: a direct route with heavy-traffic road
that cannot be walked is never used, however long the calm one is.""", 1),
    ],
    "stress": [
        ("""is, so it strongly prefers paths and LTS 1 streets, with shorter detours than
      Trailmaxxing.</li>""",
         """is, so it strongly prefers paths and LTS 1 streets, and has no limit on how far
      it goes round a busy road (the owner's rule). Heavy-traffic roads (LTS 4 and 4.5) count as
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
delivery trucks and blind garage exits (the way into a station parking lot or a park road at an end still counts at its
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
        # Leg by leg with stops, and the ride's own tail (`routing.mass_legs_by_capacity`,
        # `mass_route.self_overlap`; the r7 panel of 2026-12-11, Mass Ride 1 and 2).
        ("""With stops or
via points, or a longer ride, the route is the router's own, and the app only reports what the ride
size needs and where the route falls short.</p>""",
         """With stops, or on a loop, each leg between two of your points is asked for and chosen
this way by itself, and the legs joined. With a via point, or a longer ride or leg, the route is the router's
own, and the app only reports what the ride size needs and where the route falls short.</p>
<p>A route that comes back onto a street while its own tail is still there also pays for it: where it rides a
stretch a second time within the group's own length of the first pass, it is charged the time the tail takes to
clear at cruise, and the answer the assistants read says where. The group's length is read back along the streets
it has just ridden, each holding what its width holds, so a lap on narrow streets counts as the long group it is
even where the block ridden twice is wide. With stops, each leg is weighed joined to the legs chosen before it, so
a lap that starts before a stop and ends after it counts too. A stop on a one-way street can send a ride round
the block and back onto its tail; moving the stop to the far side of the street fixes it. Pricing that wait at
its own time is our default, not measured.</p>""", 1),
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
its extra distance by that count. A loop's way back that rides a trail it went looking for is kept as it is. Such
a route may be up to half again as long as the direct one (1.5 times; our
default, not measured). A stretch of trail counts as already on your route only where the route is on it
(within 50 ft [15 m]), not beside it, so singletrack next to a path you already ride is still asked for. A route
through one stretch of trail that comes back too long is asked again through less of the stretch, sized from how far
over it came back (twice at most), and a route that rides back over its own way is
allowed a tenth of the trail it asks for more than the direct route does, for the shared way in and out of a
trail park's loops. A route that does not ride at least a quarter mile [0.4 km] more of the stretch it was asked
through is dropped; a route of no use is replaced by the next stretch, up to six asks. On a plan for ice, a route
found this way is compared with its ice counted. These figures are our defaults, not measured.</li>""",
            1,
        ),
        (
            """<li><strong>Connecting roads:</strong> LTS 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km].""",
            """<li><strong>Connecting roads:</strong> LTS 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km]; a short LTS 4 stretch in the middle of a busy road does not split it into two gaps.""",
            1,
        ),
        # r7 panel 2026-12-11, Mountain Bike 2.3 and 2.7 (`mtbmode.LONG_LTS3_EXTRA`, `LTS4_EXTRA`,
        # `mtb.settle`'s road round). After the entry above, which anchors on the sentence before.
        # r8 panel 2026-12-11, Mountain Bike 1 (`mtbmode.lts4_decides`): the price between two
        # routes that both ride LTS 4.
        (
            """LTS 4 and Avoid only where no route without them exists.""",
            """LTS 4 and Avoid only where no route without them exists (160 ft [50 m] of either, a crossing,
does not decide it). Where every route rides more of them than that, none is without, and they are a price like the
long LTS 3 run: each mile of LTS 4 or Avoid counts as 7 miles of road, so a much longer way round is not taken to
ride a little less of them (the owner, 2026-12-11; the 7 is our default, not measured). A longer LTS 3 run is a price when routes are compared, not a bar: each mile of LTS 3 in a
run of half a mile or more counts as 4 miles of road, so a way round is taken where it is not that much longer,
and no longer at any length. Where the route still has such a road, or LTS 4 or Avoid, the router is asked once
more for a way round it, and the better of the two is kept. The 4 and the 160 ft are our defaults, not
measured.""",
            1,
        ),
        (
            """you get the direct one. The 40 ft and the 79 ft a mile are our defaults, not measured.</p>""",
            """you get the direct one. The 40 ft and the 79 ft a mile are our defaults, not measured. A shorter rise counts
at half: one of 2% or more over at least 500 ft [150 m] that gains 16 ft [5 m] or more, so rolling country
earns something and humps still nothing (the 2% and the half are our defaults, not measured). It asks first for
the climbs worth most for their extra distance by that same rule; a climb that turns back from your end is
counted with its own length again, since it is ridden back down. It asks only for a climb whose estimated route
leaves room in the budget (at most 85% of it), single climbs before a pair, three at once, and replaces a route
that comes back too long or doubling back with the next climb, up to twelve asks inside the search's 8 seconds.
On a loop, or with stops, it looks along each leg between your points,
within that leg's share of the budget, and asks the best of each leg together too; it also asks the router for
other routes along each leg, up to three legs, since the router offers those only between two points. A loop's
way back that rides a climb it went looking for is kept as it is. A route that adds more than 160 ft [50 m] of
LTS 4 or Avoid road over the direct one, on the climb or on the way to it, gives way to a calmer route that
climbs at least 80% as much, where there is one. Such a route is also weighed by its sustained climbs alone: the
half credit for shorter rises does not count for it, so rolling road is not a reason to ride a heavy-traffic one.
The 85%, the twelve asks and the 160 ft are our defaults, not measured.</p>""",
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

# Round 8 (the r7 panel of 2026-12-11), group E: the winding round's LTS 4 trade and its asks
# (`core.winding_round`), the fit round's two holds (`core.fit_round`: worth its miles, less of the
# kind) and the half step in the longer-route comparison (`refine.stress_saved_m`). Applied after
# FIXES: the anchors are its text.
R8_E = {
    "ride-types": [
        # `refine.stress_saved_m`: LTS 3.5's half is netted against LTS 3 (E-bike 2).
        ("""not as 2, so a shorter route is not kept for a long run beside fast traffic.""",
         """not as 2, so a shorter route is not kept for a long run beside fast traffic. A road at a half
step, LTS 3.5, counts half as LTS 3 and half as LTS 4 wherever a longer route is weighed; what a longer route
saves of it is set against any LTS 3 it adds, so a route does not go miles round a road at LTS 3.5 only to ride
more plain LTS 3. LTS 4, Avoid roads and very high stress junctions it avoids still count in full.""", 1),
        # `fit_round.worth_swap`, `fit_round.kind_fell` (Gravel 2.1, Tandem 2.3).
        ("""from 0.25 mi [400 m]. The 12.4 mph is the router's own pace for a gravel bike; the twice is our default, not
measured.</p>""",
         """from 0.25 mi [400 m]. The 12.4 mph is the router's own pace for a gravel bike; the twice is our default, not
measured. A way round any of these is kept only where the route then rides less of what it was planned round, by
0.25 mi [400 m] or by half (our default, not measured); where the first way round only moves to the next such
stretch, the route is planned once more without both. A longer way round must also be worth its extra miles, as
every longer route must: the busy road it avoids weighed against the distance it adds, the 10 minutes of a private
drive counting as about that much riding already paid for. So one private drive cannot add miles to a route
unless the way round is also calmer by enough.</p>""", 1),
        # `winding_round.ROAD_LTS4_PER_M`, ROAD_ROUNDS (Road Bike 2).
        ("""The route is then planned once more without it, and the better of the
two is kept.""",
         """The route is then planned once more without it, and the better of the
two is kept. The way round may add a short stretch of LTS 4 road, up to a twentieth of the winding trail it takes
off the route (our default, not measured), and never an Avoid road.
Where the way round every winding trail on the route is refused, the longest winding stretch is planned round
once more by itself.""", 1),
        ("""so a road bike takes the LTS 3 street
beside a winding trail.""",
         """so a road bike takes the LTS 3 street
beside a winding trail, and may add LTS 4 road up to a twentieth of the winding trail taken off, as on Fast.""", 1),
        # Group Ride: real LTS 4 in the trade, the road route at the rider's own slider position, dirt first.
        ("""(as Keep to roads, not trails plans it) and takes it by the same
rules.""",
         """(as Keep to roads, not trails plans it, at your own Traffic slider
position even where the route was fitted at a busier one) and takes it by the same
rules.""", 1),
        ("""it takes off the route (our default, not measured), and never an Avoid road.""",
         """it takes off the route (our default, not measured), and never an Avoid road. A road at LTS 3.5 is not
counted as LTS 4 in that trade; it is weighed with the rest of the route.""", 1),
        ("""cannot leave every path it is asked once more to leave the unpaved ones.""",
         """cannot leave every path it is asked once more to leave the unpaved ones. Where the first way round is
taken and still rides 0.25 mi [400 m] or more of unpaved way, the second ask is for that unpaved way first.""", 1),
    ],
}

# Round 9 (the r8 panel of 2026-12-11), group S: Novice's way round weighs an added junction as a
# price (`novice_walks.junctions_worth`), a middle route is read where the direct one is refused
# (`novice_walks.direct_instead`), and the flag leads with heavy traffic (`routing.busy_stretches`).
# Applied after R8_E: the anchors are FIXES' text.
R9_S = {
    "ride-types": [
        ("""(as the route search itself counts such a
road), and only a very high stress or Avoid-rated junction rules it out.""",
         """(as the route search itself counts such a
road). No junction rules a way round out by itself: a very high stress junction it adds counts for what such a
junction costs on this ride (about 25 minutes of quiet riding; the owner's range is 20 to 30), and an Avoid-rated
one for its 30 minutes, each against that same charge.""", 1),
        ("""This is not a limit: a direct route with heavy-traffic road
that cannot be walked is never used, however long the calm one is.""",
         """This is not a limit: a direct route with heavy-traffic road
that cannot be walked is never used, however long the calm one is. Where the direct route is not used, one route
between the two is read the same way: the calmest route the ride type finds at a busier Traffic setting that is no
more than 1.5 times the direct one.""", 1),
        ("""worst first (heavy traffic before a longer busy road)""",
         """worst first (a stretch with more than a block, 260 ft [80 m], of heavy traffic before
any busy road without, however long)""", 1),
    ],
}


# Round 9 (the r8 panel of 2026-12-11), group T: the direct guard's middle route
# (`routing._middle_route`), the start's pass timed as ridden (`routing.pass_walk_start`,
# `routing._head_s`) and the level rounds' further test read at the round's own prices
# (`refine.searched_kept`). Applied after R8_E: the anchors are its text.
R9_T = {
    "ride-types": [
        ("""The 1.5 times is from studies of how far riders go out of their way;""",
         """Where the router's own longer route is kept and the nearest shorter route found is half a mile [800 m] or more
shorter, the route is planned once more with the longer route's detour left out, and that route is weighed with the
others by the same rule, so a street route between a busy direct road and a long way round is not missed. Not on
Gravel, Mountain Goat or Mountain Bike. The half mile is our default, not measured.
The 1.5 times is from studies of how far riders go out of their way;""", 1),
        ("""taken and still rides 0.25 mi [400 m] or more of unpaved way, the second ask is for that unpaved way first.""",
         """taken and still rides 0.25 mi [400 m] or more of unpaved way, the second ask is for that unpaved way first.
Where an earlier step had already changed the route, the way round is checked against that route with its paths and
unpaved stretches counted at these same prices, not as calm trail (Road Bike and Fast: its winding trails).""", 1),
    ],
    "routing": [
        ("""walking there is quicker than riding round. These figures are our defaults, not measured.""",
         """walking there is quicker than riding round. The ride is timed as the router timed that stretch, turn by turn,
and each turn on it counts at the plan's own turn charge, a sharp turn twice and a U-turn three times, as turns
count wherever routes are ranked. These figures are our defaults, not measured.""", 1),
    ],
}


# Round 10 (the r9 panel of 2026-12-11), group Y: the start's pass compares seconds with seconds
# (`routing._head_s`, no turn charge); and a short stretch of heavy traffic ridden on the road
# itself is listed (`routing.busy_stretches`' `on_road_lts4_m`). Applied after R9_T and R9_S:
# the anchors are their text.
R10_Y = {
    "routing": [
        ("""The ride is timed as the router timed that stretch, turn by turn,
and each turn on it counts at the plan's own turn charge, a sharp turn twice and a U-turn three times, as turns
count wherever routes are ranked. These figures are our defaults, not measured.""",
         """The ride is timed as the router timed that stretch, turn by turn,
and the walk must take fewer seconds than that: the charge a turn has where routes are ranked is not time, so it is
not counted here. These figures are our defaults, not measured.""", 1),
    ],
    "using": [
        (""" A stretch no longer than a crossing, about 260 ft [80 m], is not listed.""",
         """ A stretch no longer than a crossing, about 260 ft [80 m], is not listed, unless some of it is heavy
traffic ridden on the road itself rather than across it; that is listed at any length.""", 1),
    ],
}


# Round 10 (the r9 panel of 2026-12-11), group X: a footway beside a road is read as a sidewalk
# where a route is weighed against the direct one (`routing._foot_beside_road`). Applied after
# R8_E: the anchor is its text.
R10_X = {
    "ride-types": [
        ("""A sidewalk beside a busy road counts once, as Avoid, on Tandem as on the other calm ride types,
not as the road beside it as well.""",
         """A sidewalk beside a busy road counts once, as Avoid, on Tandem as on the other calm ride types,
not as the road beside it as well. A footpath beside a busy road that the map does not mark as a sidewalk counts
once too, at its own rating as on the other calm ride types, and is not part of a long run.""", 1),
    ],
}


# Round 10 (the r9 panel of 2026-12-11), group V, the seeks, bug fixes only. Mountain Bike: LTS 4
# read as ridden, past the start's pass rule's cut (`routing.dirt_choice`, `mtb.lts4_after`).
# Applied after the layers above: the anchors are their text.
R10_V = {
    "trails": [
        ("""more for a way round it, and the better of the two is kept. The 4 and the 160 ft are our defaults, not
measured.""",
         """more for a way round it, and the better of the two is kept. LTS 4 and Avoid are counted as ridden: where
the route starts with a short walk past its own beginning, what is on the stretch walked does not count. The 4
and the 160 ft are our defaults, not measured.""", 1),
    ],
}


# Round 11 (the fresh-trip judge of 2026-12-11, group pattern 1): a loop's way back by a private
# drive is still never ridden (the router's own way back, out-and-back or not, is a way without
# it), but the way back is now asked for once more without the drive (`refine._loop_drive_ask`).
# The anchor is v370's text.
R11_L = {
    "ride-types": [
        ("""A climb search and a loop's way back do not
add one.""",
         """A climb search does not add one. A loop's way back
that adds one is not ridden, not even to avoid an out-and-back: the way back is planned once more without it, and
where that finds none, the route comes back by a way without it, even if that is the way it went.""", 1),
    ],
}


# Round 11 (the held-out fresh trips of 2026-12-11), group P: the direct guard credits paved
# off-road trail at what the ride's own costing saves on it (`routing._trail_credit_m`).
# Applied after R10_X: the anchor is its text.
R11_P = {
    "ride-types": [
        ("""once too, at its own rating as on the other calm ride types, and is not part of a long run.""",
         """once too, at its own rating as on the other calm ride types, and is not part of a long run. A paved trail or
shared-use path (not a sidewalk) counts in this comparison as shorter than it is by what the ride type's own
routing already saves on it against a quiet street: about 0.3 mi for each mile of trail at Default's Traffic
setting, a little more at low stress, 0.1 at 40, nothing toward the direct end, with "Keep to roads" on, or on
Road Bike, whose own routing prices trails by how they wind and how often they turn. So between
two routes as calm as each other the trail route can be the longer one, and a calmer trail route counts its trail
toward its extra miles; a busier route is never kept for its trail. These figures are the router's own costing,
not new numbers.""", 1),
    ],
}


# Round 12 (Stephen, 2026-12-11: "Closed when a way round exists"; the fresh-trip judge, offroad
# pattern B): a private drive ridden through is closed where the fit round finds a way round that
# rides none, whatever its stress, score or worth (`fit_round.closed_refusal`, `adds_drive`).
# Applied after R8_E and R11_L: the anchors are v370's text and R8_E's.
R12_D = {
    "ride-types": [
        ("""is treated as a private drive: it costs 10 minutes more, as a school's grounds do, and
the route is planned once more without it and the better of the two kept.""",
         """is treated as a private drive, closed where a way round exists:
the route is planned once more without it, and a way round that rides no such drive is ridden even where it is
busier, slower or longer (the answer says how much); where the way round only moves to the next drive along, the
route is planned once more without both. Only where neither finds a way without one is the drive ridden, at 10
minutes more, as a school's grounds cost, and the answer says so. No way round anything else adds one.""", 1),
        ("""the 10 minutes of a private
drive counting as about that much riding already paid for. So one private drive cannot add miles to a route
unless the way round is also calmer by enough.</p>""",
         """the 10 minutes of a private
drive counting as about that much riding already paid for. A way round a private drive that rides none is the
exception: it is ridden whatever its extra miles, up to the ride's own distance limit.</p>""", 1),
    ],
}


# The v0.38.0 release review (2026-12-12): the ice card on a loaded route (#1667, #1668), the junction card as a
# popup on the screen (#1675) and its control line and movement names, and Tab held in the card. Applied after the
# layers above: the anchors are v360's, v153fix's and their text.
R_REVIEW = {
    "using": [
        ("""<strong>Off</strong> plans again.""",
         """<strong>Off</strong> plans again. On a saved route, a fixed route or an opened GPX file, the card says
<strong>Possible ice or snow: route not adjusted</strong>, with Off pressed. Full or Reduced plans it again through
its own points, and Off brings back the route as loaded. Not on a shared group ride or during a ride.""", 1),
    ],
    "stress": [
        ("""(the route's own movement marked).""",
         """(the route's own movement marked). The card opens in the middle of the screen with the map dimmed; a tap
beside it closes it. Under its title it says how the junction is controlled (a traffic signal, an all-way stop, a
stop or yield sign, a crosswalk with neither, or none), marked "estimated" where the map has none, and it names each
movement by its road, such as "Straight across Rhode Island Ave NE".""", 1),
    ],
    "accessibility": [
        ("""puts focus back on the
dot.""",
         """puts focus back on the
dot. Tab stays inside the card while it is open.""", 1),
    ],
}


# Trip chaining (Stephen, 2026-12-12, a 14-stop alleycat ridden in his own order: "Ideally we should focus mainly on the
# next point and put the other routes as lower alpha. The next point should be named."): Ride names the next stop on
# its to-go line, draws the leg to it over the faded rest, counts a later stop lingered at, and puts the stops left in
# the quickest order after one was jumped. Applied last: the anchors are the text as the layers before leave it.
R13_N = {
    "using": [
        ("""gives its name large, with "Stop 2." under it.</li>""",
         """gives its name large, with "Stop 2." under it.</li>
<li>On a route with stops, the map draws the way to the next stop at full strength and the rest of the route
faded (our default), with the next stop's pin ringed and the later ones faded. A ride to one place looks as
before.</li>""", 1),
        ("""(6:42 AM or 18:42): "To stop 2: 1.2 mi, 8 min · 6:42 AM", in your first unit only. A screen
reader hears both units: "To stop 2, 1.2 mi (1.9 km), about 8 min, arriving about 6:42 AM".""",
         """(6:42 AM or 18:42): "Next: Union Market · 1.2 mi, 8 min · 6:42 AM" ("Next: Stop 2 of 5" for a stop
with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM".""", 1),
        ("""or for a via point off it too, so a cafe across a creek that the route reaches later by a bridge is
kept.""",
         """or for a via point off it too, so a cafe across a creek that the route reaches later by a bridge is
kept. A later stop counts too, out of order, once you stay within 165 ft [50 m] of it for about 30 seconds (our
default, unmeasured), off the route's line only; riding past it does not, and neither does a rest on the line (an
interval's rest, a red light) by a stop the route reaches later, nor a stop on the next 0.3 mi [500 m] of the line. The stops you jumped stay: once a later stop is reached this way, the route is
planned again from there at once, without it, and the stops left go in the quickest order, as Best order would, the
end kept last (not on Mass Ride).""", 1),
        ("""(Ride's To stop and To the end show your first unit only)""",
         """(Ride's Next and To the end show your first unit only)""", 1),
    ],
    "accessibility": [
        ("""The to-go line under the turn is read in full: "To stop 2, 1.2 mi (1.9 km), about 8 min,""",
         """The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,""", 1),
        ("""Ride's To stop and To the end in the first unit""",
         """Ride's Next and To the end in the first unit""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    layers = (FIXES, R8_E, R9_T, R9_S, R10_Y, R10_X, R10_V, R11_L, R11_P, R12_D, R_REVIEW, R13_N)
    for old, new, n in [entry for layer in layers for entry in layer.get(name, [])]:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
