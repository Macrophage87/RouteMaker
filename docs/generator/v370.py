"""v0.37.0: Always light is kept on the bike too: a ride or Roam no longer turns the map dark from sunset to
sunrise when the rider chose Always light (the owner, 2026-12-08). DC's plowed streets count as clear on a plan for
ice (the owner, 2026-12-09, `routemaker.plowed`)."""

import common

# The owner, 2026-12-10: "don't bother showing or routing sidewalks on calm roads", then of
# the National Mall: "It tends to route me too much onto sidewalks along the mall ... The
# roads are often fine." (`pipeline.run.calm_road_bike_sidewalks`).
_CALM_SIDEWALKS = common.next_map(
    "0.37.0",
    " From the next map update, a sidewalk that runs only beside calm roads, rated below LTS 3, is not ridden at all:\n"
    "    the route keeps to the road, where drivers turning at driveways look for traffic. Links where a trail meets a\n"
    "    sidewalk, and sidewalks beside no road, still are. Where the map lets bikes use such a sidewalk, it stays open\n"
    "    but is priced as a sidewalk, not a path, so the calm road beside it wins.",
    " A sidewalk that runs only beside calm roads, rated below LTS 3, is not ridden at all: the route keeps to the\n"
    "    road, where drivers turning at driveways look for traffic. Links where a trail meets a sidewalk, and sidewalks\n"
    "    beside no road, still are. Where the map lets bikes use such a sidewalk, it stays open but is priced as a\n"
    "    sidewalk, not a path, so the calm road beside it wins.",
)

FIXES = {
    "stress": [
        # The owner, 2026-12-10: "Maybe make it grey with dashes, so it looks like concrete?"
        ("""or where it is the only link between trails; routes still count its level.</li>""",
         """or where it is the only link between trails; routes still count its level. On your route's
      line a sidewalk ridden as a last resort, or one beside a street, is light gray with short dark breaks, like
      concrete slabs, not its level's color, and the route's legend lists it as Sidewalk.</li>""", 1),
        ("""bikes ride it, is priced as a path.""", """bikes ride it, is priced as a path.""" + _CALM_SIDEWALKS, 1),
    ],
    "routing": [
        ("""figure here is our default, not measured. Climb search and Mass Ride are not adjusted; they show the warning
only.</li>""",
         """figure here is our default, not measured. Climb search and Mass Ride are not adjusted; they show the warning
only. Two reports of one spot in a day from the app, while it stays open, count as one. A descent costs more the steeper it is, up to four times as much at 11% and beyond. In DC during a snow storm
the plows go out for (not salting or training alone), and for two days after it, a steep descent on a street the city's plows
have finished costs nothing; a bridge still costs, since a plowed deck can still be icy. Plowed means a street on a DPW plow route at least 95% done (from the plow trucks' GPS), or on a
block a DDOT inspector saw clear in the last day; a block an inspector saw snowy or icy still costs. A street costs
nothing extra for being unplowed: that price waits until a real storm has shown the plow data fills in. Busy
roads keep their usual stress level, and riders' reports always count. The plow data is read in the background, so
the first plan after a quiet spell is priced without it. The 95%, two days and one day are our
defaults, not measured.</li>""", 1),
    ],
    "using": [
        ("""the level and its age. Details: <a href="/about/routing.html#ice">Ice and snow</a>.</p>""",
         """the level and its age. In DC during a snow storm, the city's plow routes show on the map, with
their stress colors still showing: a soft gray shadow under every street DC tracks, white snowflakes scattered along a
street that is partly plowed, and dense snowflakes where plows have not started or a DDOT inspector saw snow or ice.
A neighborhood plowed as one area has a faint shade, darker the less it is plowed.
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
DC streets the plows have finished in a storm</td><td>Public map service, no licence stated</td></tr>
<tr><th scope="row"><a href="https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops">DDOT TOPS permits</a></th>""", 1),
    ],
    # Route fitness review, 2026-12-10: what a climb is worth on Mountain Goat, Group Ride's
    # path rule.
    "trails": [
        ("""routes, adds routes through categorized climbs near your line, and picks the one that climbs most. A
route may be up to half again as long as the most direct one (1.5 times). Lower on the slider the
allowance shrinks: at 50 it is 1.25 times.</p>""",
         """routes, adds routes through categorized climbs near your line, and picks the one whose climbing is worth
most. A route may be up to half again as long as the most direct one (1.5 times). Lower on the slider the
allowance shrinks: at 50 it is 1.25 times. Only sustained climbs count (a 3% grade or more that gains at least
40 ft [12 m]), not humps and rollers. A longer route must add at least 150 ft of sustained climbing for each
extra mile [28 m a km] over the direct route, and its extra turns, junction waits and busy roads count as extra
miles too; where no route earns that, you get the direct one. The 40 ft and the 150 ft a mile are our defaults,
not measured.</p>""", 1),
    ],
    "ride-types": [
        ("""<p>Looks for climbs: picks the hilliest of a few alternative routes, up to half again as long. Climbs""",
         """<p>Looks for climbs: among a few alternative routes up to half again as long, picks the one that adds the
most sustained climbing for its extra miles, turns, waits and busy roads, or the direct route where none adds
enough. Climbs""", 1),
        ("""Winding trails count as an LTS 3 street, as on Fast (see Fast for the 0.25 mi [400 m]
minimum and the one re-plan).</p>""",
         """Winding trails count as an LTS 3 street, as on Fast (see Fast for the 0.25 mi [400 m]
minimum and the one re-plan). On Group Ride so does every path shared with people on foot and every unpaved
stretch: a group riding two abreast does not fit a shared path, so the route moves to a road where one is no
busier than LTS 3 and never to an LTS 4 road. Turns count in that choice too. The map has no path widths, so
wide and narrow paths count alike. With a dirt surface turned on, unpaved stretches are not counted.</p>""", 1),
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
