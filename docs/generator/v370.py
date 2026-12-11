"""v0.37.0: Always light is kept on the bike too: a ride or Roam no longer turns the map dark from sunset to
sunrise when the rider chose Always light (the owner, 2026-12-08). DC's plowed streets count as clear on a plan for
ice (the owner, 2026-12-09, `routemaker.plowed`). A first route past 1.5 times the most direct one is weighed
against it, on Novice and Nervous at Default's ratio, and so is every route the search finds after it, up to the
ride type's own ceiling; sidewalks count as Avoid there; an off-road ride is exempt by the unpaved metres it rides
(the 2026-12-10 route review, its residual and the all-types review, `routing._direct_guard`,
`routing._over_direct`)."""

import common

# The owner, 2026-12-10: "don't bother showing or routing sidewalks on calm roads", then of
# the National Mall: "It tends to route me too much onto sidewalks along the mall ... The
# roads are often fine." (`pipeline.run.calm_road_bike_sidewalks`).
_CALM_SIDEWALKS = common.next_map(
    "0.37.0",
    " From the next map update, a sidewalk beside calm roads only, rated below LTS 3, is priced above an LTS 4 road:\n"
    "    the route keeps to the calm road, where drivers turning at driveways look for traffic, and rides that sidewalk\n"
    "    only where nothing else connects. That holds where a rating calls the sidewalk a side path; where the map lets\n"
    "    bikes use it, it is priced as a sidewalk, and the calm road still wins. Connectors, such as a walk between two cul-de-sacs or where a trail meets a sidewalk, keep\n"
    "    a link's price, not the last resort's. Road Bike and E-bike ride no sidewalk: where a trail ends on one, they\n"
    "    walk it to the street, and they walk a connector.",
    " A sidewalk beside calm roads only, rated below LTS 3, is priced above an LTS 4 road: the route keeps to the calm\n"
    "    road, where drivers turning at driveways look for traffic, and rides that sidewalk only where nothing else\n"
    "    connects. That holds where a rating calls the sidewalk a side path; where the map lets bikes use it,\n"
    "    it is priced as a sidewalk, and the calm road still wins.\n"
    "    Connectors, such as a walk between two cul-de-sacs or where a trail meets a sidewalk, keep a link's price, not\n"
    "    the last resort's. Road Bike and E-bike ride no sidewalk: where a trail ends on one, they walk it to the street,\n"
    "    and they walk a connector.",
)

# The owner, 2026-12-10: "Let's lower sidewalks to 6 mph", and fast and group rides keep off
# sidewalks, "Make sure not to skip connectors" (`routemaker.sidewalks`, `core.presets.sidewalk_weight`).
_SIDEWALK_SPEED = (
    " A route's time on a sidewalk is figured at 6 mph [10 km/h]. Fast, Group Ride and any ride planned faster than\n"
    "    15 mph [24 km/h] weigh a stretch of sidewalk longer than about 330 ft [100 m], crosswalks included, as they\n"
    "    weigh an Avoid road when\n"
    "    choosing a route, so they take one only where nothing better goes; shorter connectors are not counted. The sidewalk\n"
    "    speed is the owner's figure; the length and the speed cut-off are our defaults, not measured."
)

# The owner, 2026-12-11: "Fix those crossings" (`routemaker.sidepath_crossings`).
_SIDEPATH_CROSSINGS = """
<li><strong>Crossings along a side path</strong>: on every ride type and at every slider position, each
driveway, side street or road a side path or a sidewalk beside a road crosses counts as quiet riding, for the
chance of a driver turning across it: 5 seconds for a driveway, alley or parking entrance, 15 for a neighborhood
street, 30 for a busier road, and half that where a signal holds the crossing. A junction with its own cost (see
<a href="#junctions">Junctions</a>) is not counted again, and a trail crossing a road away from one is left to the junction's own cost. The order is
the owner's (driveways least, busy roads most); the seconds are our defaults, not measured.</li>"""

FIXES = {
    "stress": [
        # The owner, 2026-12-10: "Maybe make it grey with dashes, so it looks like concrete?"
        ("""or where it is the only link between trails; routes still count its level.</li>""",
         """or where it is the only link between trails; routes still count its level. On your route's
      line a sidewalk ridden as a last resort, or one beside a street, is light gray with short dark breaks, like
      concrete slabs, not its level's color, and the route's legend lists it as Sidewalk.</li>""", 1),
        ("""bikes ride it, is priced as a path.""", """bikes ride it, is priced as a path.""" + _CALM_SIDEWALKS
         + _SIDEWALK_SPEED, 1),
    ],
    "routing": [
        ("""at, counted as that much quiet riding: see <a href="#junction-time">Time lost at junctions</a>.</li>""",
         """at, counted as that much quiet riding: see <a href="#junction-time">Time lost at junctions</a>.</li>"""
         + _SIDEPATH_CROSSINGS, 1),
        # Ends and starts by a last-resort sidewalk (#1582, `core.street_front`).
        ("""a point on the alley itself stays.""",
         """a point on the alley itself stays. In the same way a stop, the end or the start whose nearest way is a
sidewalk ridden only as a last resort is reached from the street beside it, within about 150 ft [45 m], and you walk
the last few steps; a sidewalk priced as a link (beside no road, or the only link between two trails), or one with
a bike way nearer than the street, keeps the point.""", 1),
        ("""Avoiding hills never makes a route busier.""",
         """Avoiding hills never makes a route busier. Where the Hills slider is at about 5% or lower (where Cargo
Bike, Tandem, Group Ride, Novice and Nervous and Bikeshare's classic bike start; not on a Mass Ride), a route that still climbs a very steep pitch, past 8% for 330 ft
[100 m] or more, is asked round up to three times; the way round is taken where it climbs less of such pitch, is worth
its length at your hill cost, and is no busier. A pitch at the very start or end of a trip is asked round too, to
within 160 ft [50 m] of the point: a place on a hill can often be reached from its other side. The 5%, the three tries
and the 160 ft are our defaults, not measured.""", 1),
        ("""figure here is our default, not measured. Climb search and Mass Ride are not adjusted; they show the warning
only.</li>""",
         """figure here is our default, not measured. Every step that chooses between routes weighs the same ice cost:
descents, bridges, riders' reports and, from likely up, snow on the ground (a trail or an unpaved way costs more than a
street, which plows and tires clear; never on Mountain Bike, since fat bikes ride snow). Snow moves a route off a trail,
side path or unpaved way only onto streets about as calm: against a busier route, by your own stress setting, the trail's snow is not
counted, since the street's own snow costs nothing here. On a plan for ice, on every ride type but
Mountain Bike, a route is never swapped for one with more descent of 8% or more; the route the plan starts from stays,
whatever it rides, so nothing is closed (our default, not measured). A Mass Ride counts the ice cost when it chooses among routes by road capacity, and climb search
when it weighs a climb against the descent that comes with it; neither looks for a way round after that. Two reports of one spot in a day from the app, while it stays open, count as one. A descent costs more the steeper it is, up to four times as much at 11% and beyond. In DC during a snow storm
the plows go out for (not salting or training alone), and for two days after it, a steep descent on a street the city's plows
have finished costs nothing; a bridge still costs, since a plowed deck can still be icy. Plowed means a street on a DPW plow route at least 95% done (from the plow trucks' GPS), or on a
block a DDOT inspector saw clear in the last day; a block an inspector saw snowy or icy still costs. A street costs
nothing extra for being unplowed: that price waits until a real storm has shown the plow data fills in. Busy
roads keep their usual stress level, and riders' reports always count. The plow data is read in the background, so
the first plan after a quiet spell is priced without it. The 95%, two days and one day are our
defaults, not measured.</li>""", 1),
        # The route-fitness review's Fast findings (2026-12-10).
        ("""ridden as a yield, 8 at other stops, 2 to 24 at a signal""",
         """ridden as a yield, 8 at other stops (at Default's 11.2 mph [18 km/h]; a faster ride loses more at each full stop
and a slower one less, about a quarter second for each km/h, so 10 on Road Bike), 2 to 24 at a signal""", 1),
        ("""opening them is the owner's call. <a href="/about/stress.html#special">Stress ratings</a> has the full list of DC
park paths.</p>""",
         """opening them is the owner's call. These walks, and the circle parks', are shared with people on foot, so a ride
is timed on them at no more than 8 mph [13 km/h] (our default, not measured), and a route across them is ranked by
that time. <a href="/about/stress.html#special">Stress ratings</a> has the full list of DC
park paths.</p>""", 1),
    ],
    "ride-types": [
        # The all-types panel of 2026-12-10 (B6): Mass Ride and climb search price the ice in their own choice.
        ("""(<a href="/about/routing.html#ice">Ice and snow</a>); climb search and Mass Ride are not.</p>""",
         """(<a href="/about/routing.html#ice">Ice and snow</a>); climb search and Mass Ride count the ice in their own
choice of route and look for no way round after it.</p>""", 1),
        ("""and that route is used where it is at least a minute quicker door to door, riding and waits together, and adds
no more than a quarter mile [0.4 km] of LTS 4 and Avoid (the owner's ask; the minute and the quarter mile are our
defaults, unmeasured).""",
         """and that route is used where the time it saves door to door, riding and waits together, is worth the LTS 4 and
Avoid it adds: at least a minute, and for each unbroken busy stretch it adds, 4 minutes for the first mile, 6 for
the second and 8 for each mile after [2.5, 3.7 and 5 minutes per km], with the first quarter mile [0.4 km] free. LTS
4.5 counts a quarter more than LTS 4 and Avoid half more, and the route never adds over a quarter mile of Avoid. A
sidewalk rated LTS 4, in a stretch of sidewalk longer than 330 ft [100 m], counts as Avoid here, as it does when Fast
ranks routes. So a few busy blocks are ridden to save a few minutes, and a route that is mostly one long arterial is
not. A route halfway between the most direct one and Fast's own is weighed the same way, where the most direct route
is not used and where it is used only by paying for busy road; of two that pass, the one that saves more beyond what
its busy road costs is used (the owner's ask: direct, "with some reduction for LTS 4+"; the figures are our defaults,
unmeasured). A way round a very high
stress junction is kept on Fast only where it adds no more than a minute, or 3% of the trip, and on every ride type,
up to 80 on the slider, only where it adds no more than 330 ft [100 m] of LTS 4 (our defaults). The stress-averse
ride types (Trailmaxxing and those like it) keep their own rule instead: LTS 4 only in trade for such a junction.""", 1),
        ("""A
road with no sidewalk is still ridden.""",
         """A busy
stretch and the next one less than a block on are walked as one. Where no walk can be made, the plan looks once for
a way round that stretch and takes it where it rides at least a block less of such road and is no worse otherwise;
where there is none, a road with no sidewalk is still ridden.""", 1),
        ("""ride up to
5 mi [8 km] to a station. A trip under 1 mi [1.6 km] is offered as walking.</li>""",
         """ride up to
5 mi [8 km] to a station, or up to a third of the whole ride on a longer trip. A trip under 1 mi [1.6 km] is offered as walking.</li>
<li>A train or bus more than an hour off is not offered, except with your own bike where riding the whole way takes
longer than the wait (up to three hours) and the trip still gets there first. With your own bike each change of train or bus counts as 5 minutes
more when trips are ranked, without changing its time, so a short bus hop to a station or leaving a through train to
save a few minutes does not come first. The third and the 5 minutes are our defaults, not measured.</li>""", 1),
        ("""and a way not mapped as lit counts as unlit, so the run leans to lit ways without refusing the rest.</li>""",
         """and a way not mapped as lit counts as unlit, so the run leans to lit ways without refusing the rest. """
         + common.next_map("0.37.0",
                           """From the next map update, a residential street with no lighting mapped counts as lit,""",
                           """A residential street with no lighting mapped counts as lit,""")
         + """ since street lights are the norm there and few are mapped; a trail, park path or track with none mapped still
counts as unlit.</li>""", 1),
        ("""It keeps one within
about 12% of the target, preferring one that runs no way twice, then the one with the most trail and fewest lights for
its length; where none is that near, it takes the nearest and sizes it again from what it ran, up to three times.""",
         """Among the loops within about 25% of the target it prefers one that runs no way twice, then the one with the most
trail and the fewest lights and busy crossings for its length, a loop more than 12% off counting a little worse the
further off it is; the loop chosen is then sized again from what it ran, up to three times, to within about 12% of
the target where it can. Where none is within 25%, the nearest is taken. The 25% is our default, not measured.""", 1),
        ("""even when a busier road would be faster.""",
         """even when a busier road would be faster. Where the route would be more than 1.5 times as long as
the most direct one (and over a mile longer), it is kept only if the extra miles avoid enough busy road: a mile added
must save about a mile of LTS 3 at Default, less as the Traffic slider goes up. A route the search finds after
that is weighed the same way, and is never more than 1.6 times that limit. In this comparison a sidewalk longer than a short connector counts as an Avoid road on every ride
type. This holds on every ride type below the top of the slider. On Gravel, Mountain Goat and Mountain Bike the
limit is longer by the unpaved distance the route rides (on Mountain Bike, by its trail distance where that is more),
so a long way round with no dirt or trail is held like any other.
The 1.5 times is from studies of how far riders go out of their way; the mile and the unpaved allowance are our
defaults, not measured.""", 1),
        ("""(at most
1.4 times the length of the router's quickest route). Where a route still has to use real LTS 3 or worse, or the detour
limit is reached, RouteMaker offers transit and bikeshare instead.""",
         """(at most
1.4 times the length of the router's quickest route, or of 1.5 times the most direct route if that is shorter,
and more than 1.5 times the most direct route or a mile
more only where the extra miles avoid at least as much busy road). Where a route still has to use real LTS 3 or worse, the detour
limit is reached, or the route is more than 1.5 times the most direct one, RouteMaker offers transit and bikeshare
instead.""", 1),
        ("""<p>Looks for climbs: picks the hilliest of a few alternative routes, up to half again as long. Climbs""",
         """<p>Looks for climbs: among a few alternative routes up to half again as long, picks the one that adds the
most sustained climbing for its extra miles, turns, waits and busy roads, or the direct route where none adds
enough. Climbs""", 1),
        ("""Winding trails count as an LTS 3 street, as on Fast (see Fast for the 0.25 mi [400 m]
minimum and the one re-plan).</p>""",
         """Winding trails count as an LTS 3 street, as on Fast (see Fast for the 0.25 mi [400 m]
minimum and the one re-plan). On Group Ride so does every path shared with people on foot and every unpaved
stretch: a group riding two abreast does not fit a shared path, so the route moves to a road where one is no
busier than LTS 3. It may add a short stretch of LTS 4 road, up to a tenth of the path and unpaved distance
it takes off the route (our default, not measured), and never an Avoid road. Where the first way round
still rides over half of those paths and unpaved stretches it is asked once more from there, and where it
cannot leave every path it is asked once more to leave the unpaved ones. Turns count in that choice too. The map has no path widths, so
wide and narrow paths count alike. With a dirt surface turned on, unpaved stretches are not counted.</p>""", 1),
        # The route-fitness review of 2026-12-10 (`core.fit_round`, `core.winding_round`).
        ("""trails up to Level 2, 3 or 4 any trail up to that level, on Mountain Bike's map); see
<a href="/about/trails.html#easy-mtb">Easy MTB trails</a>.</p>""",
         """trails up to Level 2, 3 or 4 any trail up to that level, on Mountain Bike's map); see
<a href="/about/trails.html#easy-mtb">Easy MTB trails</a>.</p>
<p>On every ride type, a driveway or an unnamed service road ridden from end to end for 0.2 mi [320 m] or more,
with none of your points on it, is treated as a private drive: it costs 10 minutes more, as a school's grounds do, and
the route is planned once more without it and the better of the two kept. A climb search and a loop's way back do not
add one. On every ride type but Gravel, Mountain Bike and Mountain Goat, and unless Surface is set to Easy MTB trails
or harder, a rough unpaved path (dirt, grass and the like) counts as about LTS 2.5; where a route rides 0.25 mi
[400 m] or more of it, the route is planned once more without it and the better kept. The 0.2 mi, 0.25 mi and LTS 2.5
are our defaults, not measured.</p>""", 1),
        ("""such as Sligo Creek Trail's bending stretches, costs as much
as an LTS 3 street.""",
         """such as Sligo Creek Trail's bending stretches, costs as much
as an LTS 3 street on that map, and half a level more (LTS 3.5, our default) when the route is chosen: where the route
rides 0.25 mi [400 m] or more of winding trail it is planned once more without it, so a road bike takes the LTS 3 street
beside a winding trail. A service road, driveway or track of 0.2 mi [320 m] or more whose surface the map does not
know costs a road bike three times a paved one, as packed gravel does on other maps (it used to count as paved).
So does every stretch the map knows is unpaved, on whichever map the route was planned (Road Bike's own map is not
always available): where a route rides 0.25 mi [400 m] or more of it, the route is planned once more without it and
the better of the two kept.""", 1),
        ("""sidewalk rated LTS 4, in a stretch of sidewalk longer than 330 ft [100 m], counts as Avoid here, as it does when Fast
ranks routes.""",
         """sidewalk rated LTS 4, in a stretch of sidewalk longer than 330 ft [100 m], counts as Avoid here, as it does when Fast
ranks routes. The time saved counts the crossings along a side path each route leaves too (see
<a href="/about/routing.html#junction-time">Routing</a>), so a road beside a side path broken by driveways can win.""", 1),
    ],
    "using": [
        ("""the level and its age. Details: <a href="/about/routing.html#ice">Ice and snow</a>.</p>""",
         """the level and its age. In DC during a snow storm, the city's plow routes show on the map, with
their stress colors still showing: a soft gray shadow under every street DC tracks, white snowflakes scattered along a
street that is partly plowed, and dense snowflakes where plows have not started or a DDOT inspector saw snow or ice.
A neighborhood plowed as one area has a faint shade, darker the less it is plowed. While riders' reports or plow
marks are on the map, a small key in its lower corner says what they mean.
Details: <a href="/about/routing.html#ice">Ice and snow</a>.</p>""", 1),
    ],
    "architecture": [
        ("""<tr><th scope="row">DDOT TOPS permits</th><td>Every hour</td>""",
         """<tr><th scope="row">DC plow routes (DPW) and block conditions (DDOT)</th><td>Every 10 minutes, only when
a plan for ice asks; between storms only the storm list</td><td>Descents on plowed DC streets count as
clear</td></tr>
<tr><th scope="row">DDOT TOPS permits</th><td>Every hour</td>""", 1),
    ],
    "acknowledgements": [
        ("""<tr><th scope="row"><a href="https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops">DDOT TOPS permits</a></th>""",
         """<tr><th scope="row"><a href="https://snow.dc.gov/">DC DPW plow routes and DDOT snow conditions</a></th><td>Which
DC streets the plows have finished in a storm</td><td>Public map service, no license stated</td></tr>
<tr><th scope="row"><a href="https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops">DDOT TOPS permits</a></th>""", 1),
    ],
    # The dirt seek (`core.dirtseek`; the route-fitness review of 2026-12-10, 04-1 and 04-5).
    # Route fitness review, 2026-12-10: what a climb is worth on Mountain Goat, Group Ride's
    # path rule.
    "trails": [
        ("""<li><strong>Trail seeking:</strong> a mile of trail counts as half a mile of road when routes are
compared. A mile at your preferred level counts as 0.4, and one level away as 0.45.</li>""",
         """<li><strong>Trail seeking:</strong> a mile of trail counts as half a mile of road when routes are
compared. A mile at your preferred level counts as 0.4, and one level away as 0.45. Between two points,
and on a loop's way out, it also asks for routes through the mountain-bike trails near the line, up to
your hardest level, and compares them the same way. It asks only for trail that could be worth its extra
distance by that count. Such a route may be up to half again as long as the direct one (1.5 times; our
default, not measured).</li>""", 1),
        ("""It does not yet look for unpaved roads on
purpose.""",
         """Between two points, and on a loop's way out, it looks for gravel roads, towpaths and dirt paths
near the line and keeps the route with the largest unpaved share, up to a quarter longer than the direct
one (1.25 times). It does not ask for a stretch that would add under a quarter mile [0.4 km] of dirt to the
route you already have. It leaves the direct route only for at least a quarter mile [0.4 km] more unpaved, at
least as much as the extra distance, and never for busier roads. These figures are our defaults, not
measured.""", 1),
        ("""routes, adds routes through categorized climbs near your line, and picks the one that climbs most. A
route may be up to half again as long as the most direct one (1.5 times). Lower on the slider the
allowance shrinks: at 50 it is 1.25 times.</p>""",
         """routes, adds routes through categorized climbs near your line and the plain road route between the
same two points, and picks the one whose climbing is worth most. A route may be up to half again as long as the most direct one (1.5 times). Lower on the slider the
allowance shrinks: at 50 it is 1.25 times. Only sustained climbs count (a 3% grade or more that gains at least
40 ft [12 m]), not humps and rollers. A longer route must add at least 79 ft of sustained climbing for each
extra mile [15 m a km] over the direct route (half of a 3% grade, since a detour to a hill rides up and back
down), and its extra turns, junction waits and busy roads count as extra miles too; where no route earns that,
you get the direct one. The 40 ft and the 79 ft a mile are our defaults, not measured.</p>""", 1),
    ],
    "accessibility": [
        ("""During a ride or Roam the map is also dark
from sunset to sunrise, whichever you choose, and in a tunnel""",
         """During a ride or Roam the map is also dark
from sunset to sunrise unless you chose Always light, and in a tunnel""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 37, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
