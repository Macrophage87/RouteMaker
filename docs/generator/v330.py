"""v0.33.0: what riders see change in this release (review 2026-12-02, D8, and its fixes).

The map: bike-allowed paths with no surface in a reserve are mountain-bike trails (#1504), a gated
area holding a public place is not gated, beaches are off the map (#1509). The app: one Share per
route in Go and Plan, Go's Save signed out, route requests that give up, links asked about during a
ride, group alerts said by the ride voice, the weak-GPS note far from the line, long rides rated, All
paved and Fewer turns kept by Best order and the rest, and no closure source in Southwest Florida.
"""

import common

_MTB_NO_SURFACE = common.next_map(
    "0.33.0",
    "From the next map update, a path",
    "A path",
) + """ open to bikes with nothing mapped about its surface, smoothness, grade, width or difficulty,
inside a park or nature reserve or on a hiking route, is an unrated mountain-bike trail, not a calm path: open to
Mountain Bike, Gravel, Mountain Goat and Easy MTB trails, and off the other ride types. Such paths are most often
narrow dirt trails.</p>"""

_SWFL_CLOSURES = (
    "Southwest Florida has none yet" if common.SWFL_OPEN else "Southwest Florida, once it opens, has none yet"
) + """, so a route there says "Road closures are not
checked in this area: RouteMaker has no closure source here.\""""

FIXES = {
    "trails": [
        ("""keep the choice, and "Keep to roads, not trails" overrides it.</p>""",
         """keep the choice, and "Keep to roads, not trails" overrides it. With electric assist the route is planned on the
e-bike map, where no mountain-bike trail is open, so Easy MTB trails are not used and Plan says so.</p>""", 1),
        ("""are allowed, RouteMaker treats the way as closed.</li>
</ul>
""",
         """are allowed, RouteMaker treats the way as closed.</li>
</ul>
<p>""" + _MTB_NO_SURFACE + "\n", 1),
    ],
    "routing": [
        ("""<p>You can't set your own speed. Cargo Bike's Electric assist switch""",
         """<p>Riding speed, under Advanced in Ride settings, sets your own speed. Otherwise Cargo Bike's Electric assist switch""", 1),
        ("""too, and a start, stop or end inside one goes to its gate. On a golf""",
         """too, and a start, stop or end inside one goes to its gate. A gated area with a shop or bike rack inside is no
longer shaded, and a stop there is not moved to its gate. On a
golf""", 1),
        ("""where one is set up.</p>
<figure id="fig-closures\"""",
         """where one is set up.</p>
<p>These sources cover DC to Baltimore. """ + _SWFL_CLOSURES + """</p>
<figure id="fig-closures\"""", 1),
    ],
    "architecture": [
        ("""very long plans over 93 mi [150 km] ask for confirmation when signed out.</p>""",
         """very long plans over 93 mi [150 km] ask for confirmation when signed out. A long leg is rated along its whole
length where the router can trace it; a part it cannot read is said under the route ("... of this route could not
be read for traffic stress"). The app gives a route request 65 seconds, just over the server's own limit, then says "The request did
not get through. Check your connection and try again."; Cancel stops it at once. During a ride, a Detour search,
the dock list and the search box give up after 20 seconds the same way.</p>""", 1),
    ],
    "acknowledgements": [
        ("""<td>Low tide
times, kept in the app</td>""",
         """<td>Low tide
times, kept in the app for beach paths, which are off the map for now</td>""", 1),
    ],
    "accessibility": [
        ("""Group Ride alerts buzz and are
said at once.</li>""",
         """Group Ride and Mass Ride alerts buzz and are
said at once. Riding, the ride voice says them too, after the sentence it is saying, in your language; in the phone
app they are said with the screen locked.</li>""", 1),
    ],
    "using": [
        # Go: one Share (Send link, Share live); Save signed out.
        ("""<li><strong>The route sheet</strong> ends with <strong>Start ride</strong> and <strong>Share live</strong>,""",
         """<li><strong>The route sheet</strong> ends with <strong>Start ride</strong> and <strong>Share</strong>
(<strong>Send link</strong> or <strong>Share live</strong>),""", 1),
        ("""Ride settings (Fewer turns, and
Surface's Paved only), kept in a link.""",
         """Ride settings (Fewer turns, and
Surface's Paved only), kept in a link. Best order, the nearest places, Reach and loop shapes plan with them too.""", 1),
        ("""Not
signed in, Save keeps the route on this device, as Keep for offline does, and says so with <strong>Sign in to
sync</strong> beside it. Once a save from Plan's Save or Go's Save chip has gone, the line that says
so offers <strong>Share route</strong>. A route""",
         """Not
signed in, Save, in Plan and in Go, keeps the route on this device, as Keep for offline does, and says so with
<strong>Sign in to sync</strong> beside it. A route""", 1),
        ("""<li><strong>Keep for offline</strong> keeps a planned route on this device, up to 10, so it opens""",
         """<li><strong>Keep for offline</strong> (signed in; signed out, Save does it) keeps a planned route on this
device, up to 10, so it opens""", 1),
        ("""<li><strong>Copy link</strong> and <strong>Share</strong> give a link to the route. <strong>Share
route</strong>: others can look it over, change it, or ride it their own way. <strong>Share
ride</strong>: everyone rides this exact route, never re-routed, and each can choose to show where
they are (see <a href="#suggest">ride links</a>). Share route and Share ride open your device's share sheet, as on
phones. With no share sheet, or where the sheet fails, they copy the link and say "Link copied."; if the copy fails
too, the link shows in a box to select and copy. Copy link shows the same box when its copy fails.</li>
<li><strong>Keep shared link</strong>: 1 year after last opened, Permanently, or Until a date;
Permanently and Until a date need you to be signed in.""",
         """<li><strong>Share</strong>, beside Start ride, holds every way to share the route. In Go:
<strong>Send link</strong> and <strong>Share live</strong>. In Plan: <strong>Share route</strong>,
<strong>Share ride</strong>, <strong>Share live</strong> and <strong>Share as image</strong>.</li>
<li><strong>Send link</strong> and <strong>Share route</strong>: others can look the route over, change it, or ride
it their own way. <strong>Share ride</strong>: everyone rides this exact route, never re-routed, with you leading,
and each can choose to show where they are (see <a href="#suggest">ride links</a>). They open your device's share
sheet; with none, or where it fails, they copy the link and say "Link copied."; if the copy fails too, the link
shows in a box to select and copy.</li>
<li><strong>Keep shared link</strong>, under Plan's Share when signed in: 1 year after last opened, Permanently, or
Until a date.""", 1),
        ("""<li><strong>Share as image</strong> draws the route""", """<li><strong>Share as image</strong> (Plan) draws the route""", 1),
        ("""<li><strong>Share live</strong>, a small button beside Start ride in Plan and Go, opens your phone's""",
         """<li><strong>Share live</strong>, a choice of <strong>Share</strong> beside Start ride in Plan and Go, opens your phone's""", 1),
        ("""press Shift+F10 (beside Start, on the ride screen or in Roam)""",
         """press Shift+F10 (in Share's list, on the ride screen or in Roam)""", 1),
        ("""sends a <strong>Share ride</strong> link, as Share live beside Start does""",
         """sends a <strong>Share ride</strong> link, as Share live in Share's list does""", 1),
        # Plan's edited route card: Link is now Share.
        ("""shows <strong>Update route</strong> where Start ride was, with no GPX or Link until the route is planned again.</p>""",
         """shows <strong>Update route</strong> where Start ride was, with no GPX or Share until the route is planned again.</p>""", 1),
        # Display: the most used first (U6).
        ("""<strong>Riding</strong> (My Go first), <strong>Display</strong> and""",
         """<strong>Riding</strong> (My Go first), <strong>Display</strong> (Language, Units and Colors
first) and""", 1),
        # Gated areas that hold a public place (f6924b0).
        ("""goes to its gate. Every named green place is named on""",
         """goes to its gate. A gated area with a shop or bike rack inside is no longer shaded, and a stop there is not
moved to its gate. Every named green place is named on""", 1),
        # Weak GPS far from the line; links during a ride.
        ("""again on its own: off the line it shows the way back to it, and <strong>Reroute</strong> still plans again when you
tap it.</li>""",
         """again on its own: off the line it shows the way back to it, and <strong>Reroute</strong> still plans again when you
tap it. Far from the line while the GPS fixes are rough, the ride never plans again by itself; after about 15
seconds it says "GPS is weak: turn cues paused." once and shows Reroute.</li>
<li><strong>A link opened during a ride</strong> asks "Leave your ride to open this link?" first; yes ends the
ride and opens the link. A link to a spot only moves the map.</li>""", 1),
        # Group and Mass Ride alerts said by the ride voice.
        ("""and Other. Crash and Medical ask first and offer to call 911.</li>""",
         """and Other. Crash and Medical ask first and offer to call 911. An alert from another rider is shown, buzzes
and, while you ride, is said by the ride voice after the sentence it is saying.</li>""", 1),
    ],
}

# v0.33.1: Fairfax's park alerts are read by the closure agent (since v0.31.0; these pages still said by hand),
# and a closed trail bridge, boardwalk, underpass or ford at one place is drawn.
_V331 = {
    "routing": [
        ("""alerts page. A RouteMaker reviewer reads them and the owner confirms each one; what it closes is routed around for
whole days, from its first day to its last, then drops out by itself.</li>""",
         """alerts page. The scheduled agent described next reads them every hour too.</li>""", 1),
        ("""closes each stretch it can place on
the map.""",
         """closes each stretch it can place on
the map, and each closed trail bridge, boardwalk, underpass or ford named at one place, where the map shows just one
there.""", 1),
    ],
    "architecture": [
        ("""<td>By hand: a reviewer reads each alert, the owner confirms it, and its closures ship in the next release</td><td>Trail and bridge closures in Fairfax County's parks</td>""",
         """<td>Every hour, by the scheduled agent in the next row</td><td>Trail and bridge closures in Fairfax County's parks</td>""", 1),
    ],
    "acknowledgements": [
        ("""Trail and bridge closures in Fairfax County's parks, read by hand from its alerts""",
         """Trail and bridge closures in Fairfax County's parks, read every hour from its alerts by a scheduled agent""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 33, 0):
        return html
    fixes = FIXES.get(name, []) + (_V331.get(name, []) if common.RELEASE >= (0, 33, 1) else [])
    for old, new, n in fixes:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
