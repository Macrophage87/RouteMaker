"""v0.35.0: what riders see change in this release.

The advocacy toolkit (the owner, 2026-12-04, #1523): connector tools for making the case that a
proposed change to bike infrastructure would help the network, in a section of their own.
"""

import common

# The advocacy tools, each a row as it lands (the owner, 2026-12-04: "Make sure this goes in the
# documentation as well", then "Maybe separate them into sections, one for route planning,
# another for advocacy").
ADVOCACY_ROWS = """<tr><th scope="row"><code>what_if</code></th><td>Tests a proposed change before you argue for
it: a street made calmer between two points (a protected lane), a new link that is not there today (a bridge, a
trail connector), or an intersection made calm to cross (a signal, a beacon, a refuge island), with the raters'
reading of that intersection today. For 1 to 3 trips it gives today's calm route and the best calm route through the
change, with the change rated at the level you give (stress level 1 unless you say otherwise) and every other street
as today: miles, minutes, miles on stress level 3 and up and on 4 and up, before and after. It also says what the
stretch rates today, and what the numbers do not show. It is the best case by design: the change's own junctions are
taken as crossable at its level. A trip the change does not help says so. Asked for, it also draws one picture
to share or print (on the web): the change in green, each trip's calm route today in grey and with the change in
blue (dashed grey and solid blue, so they read apart in black and white), a line of figures a trip, and the
best-case caveat. Nothing is kept as a draft.</td></tr>
<tr><th scope="row"><code>corridor_report</code></th><td>Reads a street block by block, in each direction: the
road, its stress level and the bike facility you have on it (none, lane, protected or path), counting a one-way
street's contraflow lane when you ride against the traffic, and any protected lane or path mapped as a way of its own
beside the road. It lists the gaps with no facility on or beside the road, every signal, stop sign and busy crossing
with its mile and position, and miles by facility, signals a mile and signals close together. The positions let
your assistant match your own stops from your ride data, which stays with you. It marks the blocks whose rating rests
on an assumed speed or traffic count.</td></tr>
<tr><th scope="row"><code>studies</code></th><td>Published studies to cite on kinds of street and facility:
protected lanes and injury risk, intersection designs and drivers turning across riders, signals and stops, who would
ride, and networks of calm streets. Each comes with its citation and link, how it was done, what it found, and its
weak spot, to say alongside it. Studies of kinds of street only, never crash records of one particular
road.</td></tr>
<tr><th scope="row"><code>who_lives_along</code></th><td>The Census Bureau's figures for the census tracts
along a street or corridor, next to their county, state and the whole US: people, how workers get to work (drive,
transit, bike, walk, work from home), households with no car, and median household income (for the tracts, their
medians averaged by households, which is not a true median). Figures only, nothing said about a neighborhood, and
with what they cannot show, such as that few car commutes come with density and transit as much as with bike
lanes. US only.</td></tr>
<tr><th scope="row"><code>gaps_near</code></th><td>The gaps that split the calm streets (LTS 2 or calmer)
near a spot into islands: an intersection that is hard to cross (a busy road with no calm crossing, or a junction
of quiet streets the raters found hard), or a short busy stretch (up to about a third of a mile) between two
islands. A street ridden straight on through a junction is not split there. Each gap gives the intersections at it as
the raters found them: its control, and the level and wait to cross, to turn
left and to go along. Ranked by the calm miles fixing each would join for each mile of fix, after Furth,
Mekuria and Nixon's 2016 study of calm islands. Each gap names its busy roads and their level, counts the homes and
jobs within half a mile of it, and gives the line of the fix, which <code>what_if</code> can then test with real
trips. Roads only, nothing said about a neighborhood; it says that miles joined are not riders.</td></tr>"""
ADVOCACY_COUNT = "five"

FIXES = {
    "assistants": [
        ("""<p>The assistant has twenty-four tools, and instance admins get five more on the web.""",
         f"""<p>The assistant has twenty-four tools for planning routes, described here, and {ADVOCACY_COUNT} for advocacy
(<a href="#advocacy">below</a>); instance admins get five more on the web.""", 1),
        ("""<li><a href="#tools">What an assistant can do</a></li>""",
         """<li><a href="#tools">What an assistant can do</a></li>
<li><a href="#advocacy">Advocacy: making the case for a change</a></li>""", 1),
        ("""<div class="table-wrap" tabindex="0" role="region" aria-label="What an assistant can do">
<table>
<caption>What an assistant can do</caption>""",
         """<div class="table-wrap" tabindex="0" role="region" aria-label="Route planning tools">
<table>
<caption>Route planning tools</caption>""", 1),
        ("""</div></details>
<h2 id="metro-loop">Loops near Metro</h2>""",
         f"""</div></details>
<h2 id="advocacy">Advocacy: making the case for a change</h2>
<p>These tools help you show how a proposed change to a street or trail would help riders, with numbers from
RouteMaker's own ratings and each answer's weak points said alongside them, so the case holds up when someone pushes
back. They read and plan only: nothing is saved or kept as a draft.</p>
<details class="more"><summary>More: Advocacy tools</summary>
<div class="more-body">

<div class="table-wrap" tabindex="0" role="region" aria-label="Advocacy tools">
<table>
<caption>Advocacy tools</caption>
<thead><tr><th scope="col">Tool</th><th scope="col">What it does</th></tr></thead>
<tbody>
{ADVOCACY_ROWS}
</tbody>
</table>
</div>

</div></details>
<h2 id="metro-loop">Loops near Metro</h2>""", 1),
    ],
}

# The release review (v0.35.0): pages brought in line with #1526 (gated shading from zoom 14), #1528 (a storm or
# gale said in Ride and Roam) and #1522 (a stop or end behind a building reached from the street it fronts).
FIXES["using"] = [
    ("""and when it turns heavy. Both stay in the bottom panel""",
     """and when it turns heavy. A thunderstorm, or gusts of 46 mph [74 km/h] or wind of 31 mph [50 km/h] (the NWS
Wind Advisory level), forecast where you will be is said at once ("Thunderstorm in about 30 min, near mile 9.0
(14.5 km). Find shelter."), and again when it comes within 15 minutes. They stay in the bottom panel""", 1),
    ("""for alerts and for rain in the next hour""",
     """for alerts, for rain, and for a thunderstorm or strong gusts in the next hour""", 1),
    ("""gated communities are shaded warm brown, and""",
     """gated communities are shaded warm brown from zoom 14, and""", 1),
]
FIXES["routing"] = [
    ("""Open-Meteo for the 15-minute rain forecast""",
     """Open-Meteo for the 15-minute rain, thunderstorm and wind forecast""", 1),
    ("""0.1 in [2.5 mm] or more in 15 minutes is heavy.""",
     """0.1 in [2.5 mm] or more in 15 minutes is heavy. A storm is the first point with a thunderstorm forecast as you
reach it; a gale, the first with wind of 31 mph [50 km/h] or gusts of 46 mph [74 km/h].""", 1),
    ("""15-minute precipitation (in North America""",
     """15-minute precipitation, weather code, wind and gusts (in North America""", 1),
]
FIXES["routing"].append((
    """router knows it: "You have reached stop 2, Union Market. Destination on your left." """,
    """router knows it: "You have reached stop 2, Union Market. Destination on your left." A stop or the end whose
nearest way is an unnamed alley behind its building is reached from the street the building fronts, within about
150 ft [45 m]; a point on the alley itself stays. """, 1))
FIXES["acknowledgements"] = [
    ("""Rain forecast along a route, in 15-minute steps from NOAA's HRRR model""",
     """Rain, thunderstorm and wind forecast along a route, in 15-minute steps from NOAA's models""", 1),
]
FIXES["architecture"] = [
    ("""(Open-Meteo's rain forecast)""", """(Open-Meteo's rain, thunderstorm and wind forecast)""", 1),
]


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 35, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
