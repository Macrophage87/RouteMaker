"""v0.40.0: Ride's stop card (Stephen, 2026-12-13: "Instead, have the stop have a border, like a button, that would pop
up when pressed. It would show the spot on a local map, focusing on the stop, with either a dot or an arrow with
distance for the rider. From there you can close, skip, or mark done. That way a stray press won't mess with routing.").

The Next line is a button that opens the stop's card (frontend RideStopCard.tsx, lib/rideStopSpot.ts); a stop's pin
opens the same card when held (Make next on a later stop's card puts it first). Done's check on the line and the pin's
Mark done offer are gone. A stop's details (a shopping list,
an interval set; Stephen, 2026-12-13) show on its card, are typed in Plan's stop dialog or sent by an assistant. The anchors are the text as
R_DONE leaves it (below, moved here from v390.py).

R_NPS (PR 1699): national parks close their trails and unpaved ways to bikes, as federal law (36 CFR 4.30) says
(`pipeline.restricted_areas.nps_closures`). Paved ways are left as they are; the National Park Service's National
Capital Region road data says which park roads are open to cars (`pipeline.nps_roads`); each park's own designated
routes are a table (`restricted_areas.NPS_PARK_RULES`: Shenandoah, Everglades, Big Cypress).
"""

import common

# Moved from v390.py: merged after v0.39.0 was tagged, so they are this release's. Applied first, in the order they
# were there (the anchors below are the text as they leave it).
R_V39_LATE = {
    "using": [
        # One "Go starts on" select at the top of the ride type list, not a button under every card (the owner,
        # 2026-12-12: "The extra spot for make go's default is making things more spread out").
        ("""<li><strong>Make Go's default</strong> under a ride type's card, your own too, makes it what Go starts on; the
button then reads <strong>Go's default</strong>, and pressed again, Go starts on Default. The ride summary offers Make
Go's default too, for the ride type you rode, where it is not Go's already.""",
         """<li><strong>Go starts on</strong>, at the top of the ride type list, picks what Go starts on: Default, a ride
type, or one of your own. The ride summary offers <strong>Make Go's default</strong> too, for the ride type you rode,
where it is not Go's already.""", 1),
    ],
    # The Climbs file of 2026-12-12 (Stephen: "Yes run it"): Virginia's climbs, none in Florida (#1697).
    "trails": [
        ("""<p>The climbs data built on November 9, 2026 has 3,820 climbs. Most are small: nine in ten are
Category 5. The region's hills top out at Category 2; nothing reaches Category 1 or HC.</p>""",
         """<p>The climbs data built on December 12, 2026 has 7,234 climbs. By where each starts: 3,942 around
DC and Baltimore, 3,210 beyond them in Virginia and West Virginia's eastern panhandle, and 82 just past
the map's edge. Southwest Florida has none: nothing there is long or steep enough for
Category 5. Most are small: eight in ten are Category 5. One reaches Category 1, on the Blue Ridge;
nothing reaches HC.</p>""", 1),
        ("""<tr><th scope="row">1</th><td class="num">0</td><td>None in the region</td></tr>""",
         """<tr><th scope="row">1</th><td class="num">1</td><td>Skyland Fire Road up Bushytop, Blue Ridge: 3.20 mi [5.15 km] at 12.6%, 2,136 ft [651 m]</td></tr>""", 1),
        ("""<td class="num">2</td><td>From Thurmont up Catoctin Mountain""",
         """<td class="num">40</td><td>Taylor Mountain Road, Blue Ridge: 2.85 mi [4.59 km] at 11.3%, 1,699 ft [518 m]; from Thurmont up Catoctin Mountain""", 1),
        ("""<td class="num">55</td><td>Middlepoint Road""", """<td class="num">249</td><td>Middlepoint Road""", 1),
        ("""<td class="num">385</td><td>Ilchester Road""", """<td class="num">962</td><td>Ilchester Road""", 1),
        ("""<td class="num">3,378</td>""", """<td class="num">5,982</td>""", 1),
        ("""<p>The two Category 2 climbs are both on Catoctin Mountain west of Frederick: one 7.5 mi
[12.1 km] long from Thurmont, gaining 1,207 ft [368 m] at 3.0%, and one 3.5 mi [5.7 km] long from the
west edge of Frederick, gaining 1,073 ft [327 m] at 5.7%. All 55 Category 3 climbs are in the
mountains west of Frederick and along the Blue Ridge.""",
         """<p>Three of the 40 Category 2 climbs start around DC and Baltimore, in the mountains west of
Frederick, such as the 7.5 mi [12.1 km] climb from Thurmont, gaining 1,207 ft [368 m] at 3.0%. The rest
start in Virginia and West Virginia's eastern panhandle: the Blue Ridge, Massanutten and the ridges west
of the Shenandoah Valley. Of the 249 Category 3 climbs, 62 start around DC and Baltimore, in the
mountains west of Frederick and along the Blue Ridge.""", 1),
    ],
}


# Done (the owner, 2026-12-13: "sometimes the actual location might differ a little from the
# point such as large areas and you'll be off that point. We should be able to mark it complete."): one button on Ride's
# Next line marks the next stop reached where you are; a stop's pin offers Mark done, out of order too. Done took the
# place of Skip this stop in More (frontend lib/rideStops.ts). The same day ("Make sure it's not crowding out the room.
# Also skip triggers a reroute and takes a while"): Done is a small check, the pin's offer takes the Next line's place,
# and nothing waits on a new route.
R_DONE = {
    "using": [
        ("""with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM".""",
         """with no name), in your first unit only. A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM". At the end of the Next line, a small check (<strong>Done</strong>) marks
that stop reached where you are, for a big place such as a park or a market whose pin is away from where you
stopped: Next, the leg drawn at full strength and the turns move on at once to the following stop along the line you
are riding, which already goes there, so nothing waits for a new route. If you leave the line, the new route it
plans leaves that stop out. A screen reader hears the check as "Mark Union Market done". Pressing a stop's pin on the
map puts its name with <strong>Mark done</strong> and Close in the Next line's place; Mark done on a later stop
counts it reached out of order, as staying by it does (below): it is gone from the map at once and Next stays the
plan's next stop, while the ride works out the quickest order of the stops left and switches to that route when it
is ready. Either way a note says "Marked Union Market done." with <strong>Undo</strong> beside it for about 8
seconds: Undo puts the stop back ahead, and if a new route had already left it out, plans again with it back in the
plan's order.""", 1),
        ("""hears the button as Detour with "or change stop 2" at the end; <strong>Skip this stop</strong> is in More.</li>""",
         """hears the button as Detour with "or change stop 2" at the end.</li>""", 1),
        (""" With a stop ahead, <strong>Skip this stop</strong> shows a skip mark with the
stop's number under it. These three are hidden""",
         """ These two are hidden""", 1),
        ("""such as "Less traffic: plan again from here" and "Skip stop 2, Union Market",""",
         """such as "Less traffic: plan again from here",""", 1),
        ("""Skip this stop skips the start, and if no way there is found, it says so and the ride goes
on as with Join from here.""",
         """<strong>Done</strong> on the Next line marks the start reached where you are: Next moves on to stop 2, and
once you leave the line the new route goes on from where you are without the start; if no way is found, it says so
and the ride goes on as with Join from here.""", 1),
    ],
    "accessibility": [
        ("""The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM".""",
         """The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM", and its check button as "Mark Union Market done". A stop's pin on the map is a button named
for the stop ("Stop 3, Botanic Garden."); pressing it puts Mark done ("Mark Botanic Garden done") and Close in the
Next line's place, moves the focus to Mark done and says its name. When the offer closes, the focus goes back to the
Next line's check, or to Where am I? when no stop is left. The note after marking a stop holds its Undo button while
the focus is on it.""", 1),
    ],
}


R_CARD = {
    "using": [
        ("""A screen reader hears both units: "Next: Union Market, 1.2 mi (1.9 km),
about 8 min, arriving about 6:42 AM". At the end of the Next line, a small check (<strong>Done</strong>) marks
that stop reached where you are, for a big place such as a park or a market whose pin is away from where you
stopped: Next, the leg drawn at full strength and the turns move on at once to the following stop along the line you
are riding, which already goes there, so nothing waits for a new route. If you leave the line, the new route it
plans leaves that stop out. A screen reader hears the check as "Mark Union Market done". Pressing a stop's pin on the
map puts its name with <strong>Mark done</strong> and Close in the Next line's place; Mark done on a later stop
counts it reached out of order, as staying by it does (below): it is gone from the map at once and Next stays the
plan's next stop, while the ride works out the quickest order of the stops left and switches to that route when it
is ready. Either way a note says "Marked Union Market done." with <strong>Undo</strong> beside it for about 8
seconds: Undo puts the stop back ahead, and if a new route had already left it out, plans again with it back in the
plan's order.""",
         """A screen reader hears the Next line as "Next stop: Union Market, 1.2 mi. Open stop", then "about 8
min, arriving about 6:42 AM", and To the end in both units.
<p>Press the Next line, or hold a stop's pin, for Close, Skip, Mark done and Make next. The Next line has a thin
border: it is a button. Holding a stop's pin on the map for about 0.6 seconds opens the same card for that stop; a
quick tap on a pin only says how, so a stray touch while riding changes nothing. The card shows the stop's name, its
details if it has any (a shopping list, an interval set), and a small map around it, north up, with the route and the
stop's pin in the middle. You are a blue dot on that map, or else an arrow at its edge pointing your way with how far
you are; under the map it says where, such as "You are 0.6 mi (1.0 km) southwest". On the Next line, a small note
mark follows the name of a stop with details.</p>
<ul>
<li><strong>Close</strong> (or a tap outside the card, or Back) changes nothing.</li>
<li><strong>Skip</strong>: you are not going there. Next moves on at once, and the route is planned again without that
stop in the background, the other stops in their order.</li>
<li><strong>Mark done</strong>: the stop is reached where you are, for a big place such as a park whose pin is away
from where you stopped. Next moves on at once along the line you are riding. On a later stop it counts as reached out
of order, as staying by it does (below), and the stops left are put in the quickest order.</li>
<li><strong>Make next</strong>, on a later stop's card only: go there first. Next names it at once, and the route is
planned again with it first and the other stops after it in their planned order.</li>
</ul>
<p>After each, a note such as "Marked Union Market done." has <strong>Undo</strong> beside it for about 8 seconds:
Undo puts things back as they were, and plans again if a new route had already changed them. Until a new route is
ready you ride the line you are on. On a route followed exactly, the line stays as it is, Next simply moves on, and
there is no Make next.</p>""", 1),
        ("""A stop's menu has <strong>Name this stop</strong> (<strong>Rename stop</strong> once
it has one), and the menu of any point between the start and the end turns a via point into a stop or
back.</li>""",
         """A stop's menu has <strong>Edit stop</strong>, which opens the same dialog for its name, its icon and its
details (<strong>Save</strong> keeps them), and the menu of any point between the start and the end turns a via
point into a stop or back.</li>
<li>The same dialog has <strong>+ Details</strong>, which opens a box of several lines for whatever you want at
that stop: a shopping list at the grocery store, the intervals to ride at the track. A stop that has details opens
with the box shown. It is optional and holds up to 500
characters. The details go with the stop in links, saved routes and GPX route points (as the point's description),
and in Ride they show on the stop's card, as plain text. A link holds about 2,400 characters of details in all
(a line break takes three); past that the dialog asks you to shorten them.</li>""", 1),
        ("""<strong>Done</strong> on the Next line marks the start reached where you are: Next moves on to stop 2, and
once you leave the line the new route goes on from where you are without the start;""",
         """<strong>Mark done</strong> on the start's card (press the Next line) marks the start reached where you
are: Next moves on to stop 2, and once you leave the line the new route goes on from where you are without the
start;""", 1),
    ],
    "assistants": [
        ("""<code>revise_route</code> take an optional name for the draft, the name Load route shows.""",
         """<code>revise_route</code> take an optional name for the draft, the name Load route shows. <code>plan_route</code>
and <code>revise_route</code> also take details for a stop (a shopping list, an interval set), which go into the
draft and its link and show on the stop's card in Ride.""", 1),
    ],
    "accessibility": [
        ("""The to-go line under the turn is read in full: "Next: Union Market, 1.2 mi (1.9 km), about 8 min,
arriving about 6:42 AM", and its check button as "Mark Union Market done". A stop's pin on the map is a button named
for the stop ("Stop 3, Botanic Garden."); pressing it puts Mark done ("Mark Botanic Garden done") and Close in the
Next line's place, moves the focus to Mark done and says its name. When the offer closes, the focus goes back to the
Next line's check, or to Where am I? when no stop is left. The note after marking a stop holds its Undo button while
the focus is on it.""",
         """The to-go line under the turn is read in full. Its Next line is a button, named "Next stop: Union Market,
1.2 mi. Open stop" and described by its time ("about 8 min, arriving about 6:42 AM"), and To the end is read in both
units ("To the end: 4.5 mi (7.2 km), about 25 min, arriving about 7:05 AM"). A stop's pin on the map is a button named
"Stop 3, Botanic Garden. Open stop", described as "Press and hold, or double-tap and hold, for stop options"; a touch opens it by holding,
and Enter or Space on the focused pin, or a screen reader's own press (its double-tap), opens it too. Either opens the stop's card, a dialog
whose heading is the stop's name; the focus moves to that heading. The card's map is a picture named "Map around the
stop", and the line under it says where you are from the stop, such as "You are 0.6 mi (1.0 km) southwest", whether the map
shows you as a dot or an arrow. Close, Escape or Back closes it and puts the focus back on the button or pin that
opened it; after Skip, Mark done or Make next (a later stop's card) the focus goes to the Next line, or to Where am I? when no stop is left. The note
after skipping or marking a stop holds its Undo button while the focus is on it; what is said ends "Undo is on the
note.", and Undo says the stop is back ("Union Market is back.").""", 1),
        ("""whose heading is the stop's name; the focus moves to that heading.""",
         """whose heading is the stop's name; the focus moves to that heading. A stop's details follow it as a
region named "Stop details", read as plain text, and the Next line's name then ends "Open stop to see its details".
Plan's stop dialog has a Details text box of several lines, where Enter starts a new line.""", 1),
    ],
}


# Stop names on the map and a stop's card when viewing a route (Stephen, 2026-12-13: "add the functionality to press
# the stop and get more details. Also, the stop name should always show up on the map, both when viewing and on the
# ride"; frontend lib/stopLabels.ts, RideStopCard.tsx). The anchors are the text R_CARD leaves.
R_LABELS = {
    "using": [
        ("""<p>Press the Next line, or hold a stop's pin, for Close, Skip, Mark done and Make next.""",
         """<p>Each stop's name, and the end's, shows beside its pin on the map in Plan, Go and a shared link. In a ride
the names of the stops still ahead show, in larger letters; the end's name does not. A long name is shortened, and
where it would cover a street name the street name gives way. In Go and on a shared link, a tap on a stop's pin opens
its card to read: its name, its details and how far along the route it is, with Close only. In a ride, within about
500 feet of the next stop its details open in full under the Next line, without covering more than a third of the
screen, and stay open until that stop is reached, marked done or skipped, or another stop is made next.</p>
<p>Press the Next line, or hold a stop's pin, for Close, Skip, Mark done and Make next.""", 1),
    ],
    "accessibility": [
        ("""whose heading is the stop's name; the focus moves to that heading. A stop's details""",
         """whose heading is the stop's name; the focus moves to that heading. In Go and on a shared link, a stop's
pin is a button named "Stop 2, Union Market. Open stop" that opens a read-only card the same way, with Close only;
Close puts the focus back on the pin. A stop's details""", 1),
    ],
}


# Six more Virginia trail systems link to their land managers (the owner, 2026-12-12: Ragged
# Mountain, Massanutten Resort, Chippokes, Big Schloss and the Tuscarora, and Belle Isle State Park
# placed by a box; routemaker/more_links.py LAND_MANAGERS["virginia"], #1692).
R_VA_TRAILS = {
    "trails": [
        ("""A Virginia trail is matched by its name only, so one whose park the list
does not name has no link.</li>""",
         """A Virginia trail is matched by its name, or by a box around its trail system
where a name is shared (Belle Isle) or a long trail leaves the land manager's ground (the Tuscarora),
so one whose park the list does not name has no link.</li>""", 1),
    ],
    "acknowledgements": [
        ("""Parks</a>, Friends of James River Park, Albemarle County, UVA Facilities, James City County, Frederick County, the
U.S. Forest Service)</th>""",
         """Parks</a>, Friends of James River Park, Albemarle County, the City of Charlottesville, UVA Facilities, James City
County, Frederick County, the U.S. Forest Service, Massanutten Resort)</th>""", 1),
    ],
}


# The National Park Service's bicycle rule, federal law (36 CFR 4.30; `pipeline.restricted_areas.nps_closures`).
_RULE = """national parks follow the National Park Service's bike rule. It is federal law, not a choice of ours:
36 CFR 4.30 allows bikes in a national park only on its roads and parking areas open to cars, and on routes the park
designates for bikes."""
_WHAT = """Inside a National Park Service park, such as Shenandoah, the C&amp;O Canal, Rock Creek Park, the George
Washington Memorial Parkway, Catoctin Mountain Park, Prince William Forest Park, Everglades or Big Cypress, an
unpaved trail, a fire road or another unpaved way, or a trail with no surface on the map, {closes} unless the map marks
it for bikes, it is part of a bike route, or the park designates it for bikes. Paved roads, paths and sidewalks are
left as they were. An unpaved road stays open where it is open to the public's cars: in the Washington area the
National Park Service's own road records say so, and they count over the map's tags; elsewhere, or where a record
says nothing, the road's own map tags must show it open to cars. Otherwise it closes. Shenandoah's own rule allows
bikes on its paved areas only, so every unpaved road and parking area there closes, but for about the first mile of
the Rapidan Fire Road from Skyline Drive at Big Meadows. Everglades lists the Shark Valley tram road, the Old
Ingraham Highway, the Long Pine Key Nature Trail and the Snake Bight and Rowdy Bend trails. Big Cypress National
Preserve lists the Fire Prairie Trail, Bear Island Grade, Nobles Grade, its roads and its off-road vehicle trails
(its unnamed tracks among them). In both Everglades and Big Cypress, the South Florida Water Management District's
levees are open to bikes; the Florida Trail in Big Cypress stays closed, but where it follows one of those levees.
On the Appalachian Trail's corridor only the trail itself is the park's: the state park, national forest and other
land around it is left as it was. The C&amp;O Canal towpath, the Mount Vernon Trail, the
Rock Creek Trail and the Capital Crescent Trail stay open. A short walkway that joins a street to one of these
trails is walked. The road panel names the rule on each closed way.</p>
<p>The National Park Service has proposed a rule that would make it easier for parks to designate roads, paths and
some natural-surface trails for bikes (Federal Register 2026-17902, September 2026; not final as of December 13,
2026). It does not change the rule above, but parks may designate more routes soon; we add each one from the park's
own page.</p>"""
_NPS = common.next_map(
    "0.40.0",
    '<p id="nps-bikes">From the next map update, '
    + _RULE
    + " "
    + _WHAT.format(closes="closes and leaves the map,"),
    '<p id="nps-bikes">'
    + _RULE[0].upper()
    + _RULE[1:]
    + " "
    + _WHAT.format(closes="is closed and left off the map,"),
)

# The NPS National Capital Region's road records (`pipeline.nps_roads`), credited as every source is.
_ACK = """<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=b7f8cb2a84ee42c4bab76549a5d6ec86">National
Park Service, National Capital Region</a></th><td>Which park roads in the Washington area are open to cars, for the
national park bike rule, from its NCR Road Centerlines layer</td><td>U.S. public domain (a federal work)</td></tr>
"""

R_NPS = {
    "routing": [
        (
            """A sidewalk leading into the
campus stays closed.</p>
""",
            """A sidewalk leading into the
campus stays closed.</p>
"""
            + _NPS
            + "\n",
            1,
        ),
    ],
    "acknowledgements": [
        (
            """which trails are open to bikes, from its Existing Trails layer</td><td>Florida public records, public
domain</td></tr>
""",
            """which trails are open to bikes, from its Existing Trails layer</td><td>Florida public records, public
domain</td></tr>
"""
            + _ACK,
            1,
        ),
    ],
}


# The release review's documentation fixes (2026-12-13).
_NPS_TRAILS = common.next_map(
    "0.40.0",
    """<li>from the next map update, unpaved trails and ways in a National Park Service park that the park does not
designate for bikes (see <a href="/about/routing.html#nps-bikes">Routing</a>).</li>""",
    """<li>unpaved trails and ways in a National Park Service park that the park does not designate for bikes (see
<a href="/about/routing.html#nps-bikes">Routing</a>).</li>""",
)
R_FIXES = {
    "architecture": [
        # The rebuild fetches Florida too, for Southwest Florida (pipeline/source.py AREA_STATES).
        ("""OSM for DC, MD, VA, WV<""", """OSM for DC, MD, VA, WV, FL<""", 2),
        ("""1 Fetch OpenStreetMap for DC, Maryland, Virginia and West Virginia.""",
         """1 Fetch OpenStreetMap for DC, Maryland, Virginia, West Virginia and Florida.""", 2),
        # compose.beta.yaml runs memcached at -m 48; and each worker's router memo (core/router_memo.py, #1704).
        ("""memcached kept only in memory (16 MB of answers); if it is down or slow, the route is simply planned again.""",
         """memcached kept only in memory (48 MB of answers); if it is down or slow, the route is simply planned again.
Each worker also keeps the router's own answers to the questions a plan asks it, up to 8 MB for 2 minutes, in its
memory only and never on disk, so a repeat plan (a slider nudge, Undo, Go's full plan after its quick one) asks the
router less.""", 1),
    ],
    "trails": [
        ("""<li>dirt paths with no rating and no sign that bikes may use them. When it is unclear whether bikes
are allowed, RouteMaker treats the way as closed.</li>
</ul>""",
         """<li>dirt paths with no rating and no sign that bikes may use them. When it is unclear whether bikes
are allowed, RouteMaker treats the way as closed.</li>
""" + _NPS_TRAILS + """
</ul>""", 1),
        # The unrated park path paragraph (v330.py) is open to the off-road types, but not in a national park.
        ("""Mountain Bike, Gravel, Mountain Goat and Easy MTB trails, and off the other ride types. Such paths are most often
narrow dirt trails.</p>""",
         """Mountain Bike, Gravel, Mountain Goat and Easy MTB trails, and off the other ride types. Such paths are most often
narrow dirt trails. In a National Park Service park such a path is closed to every ride type instead, unless the park
designates it for bikes (above).</p>""", 1),
        # Skyland Fire Road is an unpaved way in Shenandoah, closed by the NPS rule (R_NPS).
        ("""One reaches Category 1, on the Blue Ridge;
nothing reaches HC.</p>""",
         """One reaches Category 1, on the Blue Ridge;
nothing reaches HC. Climbs on ways the National Park Service's bike rule closes (see
<a href="/about/routing.html#nps-bikes">Routing</a>), such as Skyland Fire Road
in Shenandoah, leave the list when the climbs are next rebuilt.</p>""", 1),
    ],
    # The documentation check of 2026-12-13, on drift from before this release.
    # A U-turn's cornering speed: sqrt(g x 2.5 m x tan 15 degrees), 9.2 km/h (core/refine.py TURN_RADIUS_M).
    "routing": [
        ("""6 mph [9 km/h] for a U-turn (our defaults).""",
         """5.7 mph [9.2 km/h] for a U-turn (our defaults).""", 1),
    ],
    # The rebuild fetches Florida too, for Southwest Florida (pipeline/source.py AREA_STATES).
    "acknowledgements": [
        ("""Daily OpenStreetMap extracts for DC, Maryland, Virginia and West Virginia<""",
         """Daily OpenStreetMap extracts for DC, Maryland, Virginia, West Virginia and Florida<""", 1),
        # The DC bridge-sidewalk re-rate (fixtures/overrides/2026-12-12-dc-bridge-sidewalk-rerate.json, #1682)
        # read DC's 2023 planimetric sidewalks and traffic barriers for width and railings (docs/SOURCES.md).
        ("""metro stations, public bike racks<""",
         """metro stations, public bike racks, and the 2023 planimetric sidewalks and traffic barriers (widths and
railings for reviewed sidewalk ratings)<""", 1),
    ],
    "stress": [
        # Ways in close together share one dot (frontend lib/junctionFacts.ts junctionWays).
        ("""compass rose, and a dot on each way in. Tap a dot to see the movements from that way in,""",
         """compass rose, and a dot on each way in; ways in that meet close together share one dot, which shows the
movements from all of them. Tap a dot to see the movements from that way in,""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 40, 0):
        return html
    layers = (R_V39_LATE, R_DONE, R_CARD, R_LABELS, R_VA_TRAILS, R_NPS, R_FIXES)
    for old, new, n in [e for layer in layers for e in layer.get(name, [])]:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
