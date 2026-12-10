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
        # The route review of 2026-12-10: a crossing priced once, short bridges, snow on the ground,
        # and a way round the ice held to less ice (`routemaker.ice_spots`, `core.refine.ice_way_ok`).
        ("""and bridges of 100 ft [30 m] or more cost more. Possible is""",
         """and bridges of 33 ft [10 m] or more cost more. A bridge is priced once, on its first 200 ft [60 m] of deck,
so a long bridge costs no more than a short one. From likely up, snow on the ground is priced too, by who clears the
way: a street costs nothing extra, a side path or protected lane a little, an off-street trail more and an unpaved way
the most (a trail then counts as about one and a half times its length, twice when expected). That price never closes
a way, the Mountain Bike ride type does not pay it (fat bikes ride snow), and <strong>Off</strong> on the card removes
it with the rest. The search for the calm route runs as it does with no ice, and a way round ice or snow is then taken
only where it has less of it, no added very steep descent, no added unpaved way (except on Mountain Bike) and no
busier road. The time shown is not slowed for ice or snow. Possible is""", 1),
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
