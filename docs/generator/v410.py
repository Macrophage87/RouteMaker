"""v0.41.0: a Network and advocacy post's headline map (the owner, 2026-12-13: "Have the headline show all the
sections, but make it a zoomable, clickable map that will take you to that particular section's info. Also, use
proper section headings and the like."). A section can carry a map shape and a marker (core.network_posts
clean_shape; frontend/src/post/networkPage.ts), its body takes "## " subheadings and "- " bullets, and
`drop_figures` lets a replace move figures already sent.

The backup for no signal (the owner, 2026-12-14, after a ride's no-signal way back drew a calm sidewalk path red: "Then
we need a way to refresh our backup"): a kept map for no signal is checked in the background and downloaded again when
the map was rebuilt, and the rough way back is drawn stretch by stretch, a sidewalk as concrete.

The ride in a corner window (Android app): with a ride going, leaving the app shrinks it to a small window showing the
turn card's words (mobile/android/.../RidePip.java, frontend/src/RidePip.tsx); on transit, the card and the window show
the minutes to the next train or bus, then when to get off (Stephen, 2026-12-14; frontend/src/lib/transitCard.ts).

Permit spots (the owner, 2026-12-14): a long DDOT permit that allows closing a road is a survey spot
asking "Is this road closed?" (core.survey_spots).
"""

import common

R_NETWORK_MAP = {
    "assistants": [
        ("""<li>A figure or file not sent waits on the draft's page, under <strong>For admins</strong>, for an admin to send
it.</li>
</ul>""",
         """<li>A figure or file not sent waits on the draft's page, under <strong>For admins</strong>, for an admin to send
it.</li>
<li>A section's text is plain: a blank line starts a paragraph, a line starting <code>## </code> a subheading, and lines
starting <code>- </code> a bulleted list. Each section's link comes from its heading.</li>
<li>A section can name the place it is about, as a point or a line, with a short marker such as 1 or A. The post then
opens with a map you can zoom, showing every such place with its marker; choosing one goes to its section. The list
of sections under the map has the same links, for keyboards, screen readers and pages without JavaScript.</li>
<li>Rewriting a draft keeps figures already sent where they were. To move or remove one, the assistant sends
<code>drop_figures</code> with the rewrite: every figure is deleted, and each is described and sent again.</li>
</ul>""", 1),
    ],
}

R_PERMIT_SPOTS = {
    "using": [
        ("""Layers shows. Layers also has <strong>List spots near the map's centre</strong>, and after a ride the summary offers
the spots you passed and have not answered.</li>""",
         """Layers shows. Layers also has <strong>List spots near the map's centre</strong>, and after a ride the summary offers
the spots you passed and have not answered.</li>
<li>A long DDOT road-closure permit shows as a spot asking <strong>Is this road closed?</strong> (Yes or No); an
admin confirms a Yes before routes change.</li>""", 1),
    ],
    "routing": [
        ("""coming month. They never move a route, in Go, Plan or anywhere else, and they raise no warnings. Plan
has a Potential closures layer, off by default, for anyone who wants to look.</li>""",
         """coming month. They never move a route, in Go, Plan or anywhere else, and they raise no warnings. Plan
has a Potential closures layer, off by default, for anyone who wants to look. A permit that allows closing the road
for 30 days or more (our default, not measured) is also a survey spot asking <strong>Is this road closed?</strong>
A Yes from an admin makes it a reviewer closure until the permit ends, with the permit as its source; anyone
else's Yes is a closure report for an admin to confirm.</li>""", 1),
    ],
    "assistants": [
        ("""far away it is. An assistant can plan a route through them as via points; you answer in the app, on the spot's
card.</td></tr>""",
         """far away it is. A long DDOT permit that allows closing a road is a spot too: it asks only whether the road is
closed, and gives the permit's link and last day. An assistant can plan a route through them as via points; you
answer in the app, on the spot's card.</td></tr>""", 1),
    ],
}

R_OFFLINE_BACKUP = {
    "using": [
        ("""area's streets and named places. Each updates when the map does.""",
         """area's streets and named places. Each is downloaded again when the map is rebuilt: with a signal, the phone checks
in the background about twice a day (our default), and downloads only an area that changed; never on mobile data or
with a data saver on, where the browser says so, though opening Settings still updates them.""", 1),
        ("""offline."); it is planned again properly once the signal returns.""",
         """offline."); it is planned again properly once the signal returns. The rough way back is drawn stretch by stretch
in each one's stress color, so a calm path stays calm up to a busy crossing, and """
         + common.next_map("0.41.0", "from the next map update ", "")
         + """a sidewalk ridden as one is drawn as gray concrete, as on a planned route.""", 1),
    ],
}

# A give-way crossing rated 2 costs a little; an all-way stop is timed as one stop (the owner, of Fairfax Rd's
# zebra crossing of Wilson Ln beside Glenbrook Rd's all-way stop: "a 4 way stop is well protected").
_RATED_2_OLD = """movement rated below 2.5 costs nothing (the owner's choice). From 2.5 up"""
_RATED_2_NEW = """movement rated below 2.5 costs nothing (the owner's choice), except a crossing or left rated 2 where you give way to
traffic that does not stop: a stop sign or nothing on your side, a crosswalk alone included. That costs about 0.08 calm
mi [400 ft], half a 2.5 (our default, unmeasured), so a signal or an all-way stop nearby can be worth a short way
round. From 2.5 up"""
R_RATED_GIVE_WAY = {
    "routing": [
        (_RATED_2_OLD, _RATED_2_NEW, 1),
        ("""<p>Junctions a few yards apart, such as the two halves of a divided road, count once, at the dearest.""",
         """<p>At an all-way stop everyone stops, so crossing a busier road there is one stop, 8 seconds, not the wait for a
gap. Junctions a few yards apart, such as the two halves of a divided road, count once, at the dearest.""", 1),
    ],
    "stress": [(_RATED_2_OLD, _RATED_2_NEW, 1)],
}

# A start, stop, via or end by a last-resort sidewalk goes to a bike way first (the owner, 2026-12-14: "We should prefer
# the bike infrastructure, but there needs to be a mechanism to force a point"; for vias, "Exact spot to pin, given that
# there's now an override"; core.street_front.kerb_point, `exact_points`).
R_BIKE_WAY_FIRST = {
    "routing": [
        ("""In the same way a stop, the end or the start whose nearest way is a
sidewalk ridden only as a last resort is reached from the street beside it, within about 150 ft [45 m], and you walk
the last few steps; a sidewalk priced as a link (beside no road, or the only link between two trails), or one with
a bike way nearer than the street, keeps the point.""",
         """In the same way a stop, a via point, the end or the start whose nearest way is a
sidewalk ridden only as a last resort is reached from a bike way within about 150 ft [45 m], such as a trail, a
cycle track or a pedestrian street open to bikes, or else from the street beside it, and you walk the last few steps; a
sidewalk priced as a link (beside no road, or the only link between two trails) keeps the point. A via point on a road
stays on that road. A point moved this way shows an <strong>Exact spot</strong> box on its row in Plan; tick it to keep the
point where you put it.""", 1),
    ],
}

# A short corner sidewalk between a crosswalk and a trail is part of the trail's crossing (the Capitol grounds, where
# 1 to 10 m sidewalk pieces left trail crossings at LTS 4; routemaker.sidewalks.trail_crossings).
R_CORNER_SIDEWALK = {
    "stress": [
        ("""crosswalk at its corner.""",
         """crosswalk at its corner. """
         + common.next_map("0.41.0", "From the next map update, a", "A")
         + """ few feet of sidewalk with no bike tag (up to 33 ft
[10 m] in all) between a crosswalk and a trail or a sidewalk open to bikes is part of the trail's crossing, so it and
the crosswalk are rated LTS 3, not LTS 4. A longer sidewalk stays a last resort.""", 1),
    ],
}

R_CORNER_WINDOW = {
    "accessibility": [
        ("""update. Off route it says "Off the planned route."</li>""",
         """update. Off route it says "Off the planned route."</li>
<li>With a ride going, leaving the app with Home (Android 8 or later, in an updated app) shrinks it to a small window
in a corner that shows the same next turn; tap it to come back. Android's Picture-in-picture setting for RouteMaker
turns it off.</li>
<li>On a train or bus trip, the lock screen's card and the corner window show the minutes to the next train or bus while
you wait, then the time and stops to the stop to get off, and "Get off at next stop".</li>""", 1),
    ],
}


# Which rating wins, as the code has it since 2026-11-13 (routemaker.agency_lts COMPARISON_ONLY; chosen() drops
# them): community input, else the formula. The agencies' levels are read and shown beside ours on the road panel,
# never used as the level (the owner, 2026-11-13: "If the only row in why is agency, it's not a valid rating"); MDOT
# SHA's 5, a ban, still closes the road. The figures are content.py's and glance.py's (common.V410).
_RATING_SOURCE = """A road's level comes from community input: corrections approved by hand, and the 2026 review of
every road. Where neither rates a road, RouteMaker's own formula does. Montgomery County's, DDOT's and Maryland SHA's
ratings are read and shown beside ours on the road panel, but never used as the level; a road Maryland SHA rates 5
(bicycles prohibited) is still closed to bikes."""
R_WHICH_RATING = {
    "how-it-works": [
        ("""<p>A road's level comes from the first of these that rates it: community corrections, approved by hand;
a local agency (Montgomery County or the District); a state agency (Maryland's State Highway
Administration); then RouteMaker's own formula. DDOT's 2020 rating gives way to the formula where a bike lane or path
is mapped and DDOT rated the road busier (a painted lane there is read by the traffic beside it). Every place publishes""",
         "<p>" + _RATING_SOURCE + " Every place publishes", 1),
        ("""reviewers. Agency ratings are evidence, not the final word, and where we keep a different level the road panel
says why""",
         """reviewers. Where an agency rates a road differently, the road panel shows both and says why""", 1),
    ],
    "stress": [
        ("""<li>The first source that rates a road wins: an approved correction, then a local agency, then the state
agency, then RouteMaker's own formula. Corrections include the owner's review's own reasoned ratings, so where one
is approved it outranks the agency's level.</li>""",
         """<li>A road's level is an approved correction's, the 2026 review of every road included, or else RouteMaker's
own formula's. The agencies' ratings are shown beside ours on the road panel, never used as the level; Maryland SHA's
5 (bicycles prohibited) still closes the road.</li>""", 1),
        ("""<p>A road's level comes from the first of these that rates it: an approved
    correction from the community (see <a href="#corrections">Corrections</a>); a local
    agency's rating (Montgomery County Planning, or DDOT in the District); a state
    agency's rating (Maryland DOT State Highway Administration); and otherwise
    RouteMaker's own formula. Montgomery County's level 5 is
    read as LTS 4.5, and a road Maryland rates 5 (bicycles prohibited) is closed to bikes. The page""",
         """<p>A road's level comes from community input: an approved correction (see
    <a href="#corrections">Corrections</a>), the 2026 review of every road included. Where neither
    rates a road, RouteMaker's own formula does. Montgomery County's, DDOT's and Maryland SHA's
    ratings are read and shown beside ours on the road panel, never used as the level; a road
    Maryland SHA rates 5 (bicycles prohibited) is still closed to bikes. The page""", 1),
        ("""<li><strong>Local agency ratings.</strong> Montgomery County Planning's Bicycle Level of Traffic
      Stress<sup class="cite"><a href="#ref-2" aria-label="source 2">[2]</a></sup> and DDOT's Bicycle Level of Traffic Stress in the District<sup class="cite"><a href="#ref-3" aria-label="source 3">[3]</a></sup>. A county
      knows its roads better than a state does. DDOT's ratings date from 2020, before many of
      the District's newer bike lanes, so where a bike lane or path is
      mapped and DDOT rated the road busier than the formula does, the formula's rating is used.
      On a painted lane, DDOT's rating is read again by the traffic beside the lane, since paint on
      a busy road may still be stressful (the table below). The road panel says which rating is used
      and why.</li>
      <li><strong>State agency ratings.</strong> Maryland DOT State Highway Administration's statewide
      ratings<sup class="cite"><a href="#ref-4" aria-label="source 4">[4]</a></sup>, read from its adjusted score.</li>
      """, "", 1),
        ("""<a href="#review">2026 review of every road</a>, which outranks the agencies below.</li>""",
         """<a href="#review">2026 review of every road</a>.</li>""", 1),
        ("""      state line.</li>
    </ol>
    <div class="table-wrap" tabindex="0" role="region" aria-label="How each agency&#x27;s levels are read">""",
         """      state line.</li>
    </ol>
    <p>Montgomery County Planning's Bicycle Level of Traffic
    Stress<sup class="cite"><a href="#ref-2" aria-label="source 2">[2]</a></sup>, DDOT's Bicycle Level of Traffic Stress in the
    District<sup class="cite"><a href="#ref-3" aria-label="source 3">[3]</a></sup> and Maryland DOT State Highway
    Administration's statewide ratings<sup class="cite"><a href="#ref-4" aria-label="source 4">[4]</a></sup> are read and
    shown beside ours on the road panel, for comparison; none of them sets a road's level (the owner, 13 November
    2026, after finding some badly off: Maryland SHA rated a 50 mph [80 km/h] road with 20,000 cars a day LTS 1). The one exception is
    Maryland SHA's 5, which says bicycles are prohibited: that is about access, not stress, and closes the road. The
    table shows how each agency's level is read for the panel.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="How each agency&#x27;s levels are read">""", 1),
        ("""<td>Maryland state roads outside Montgomery County (inside it, the county's rating wins)</td>""",
         """<td>Maryland state roads</td>""", 1),
        ("""<h3 id="local-wins">Why the local agency wins</h3>
    <p>Inside Montgomery County both the county and the state rate many of the same roads. They mostly
    agree, but where they differ the county is usually the stricter one, and usually closer to how the
    road feels:</p>""",
         """<h3 id="local-wins">Where the county and the state differ</h3>
    <p>Inside Montgomery County both the county and the state rate many of the same roads. They mostly
    agree, but where they differ the county is usually the stricter one, and usually closer to how the
    road feels. Neither sets the level; both show on the road panel:</p>""", 1),
        ("""<li>Where Maryland is stricter, as on Beach Drive (Maryland 4, the county 2), the county's rating
      still wins, and both show in the road panel.</li>""",
         """<li>Maryland is sometimes the stricter, as on Beach Drive (Maryland 4, the county 2).</li>""", 1),
        ("""The two are not independent. Where
    Montgomery County, DDOT or Maryland SHA rates a road, the map uses the first of those that does, unless a
    correction or one of the DDOT rules comes first (<a href="#which-rating">Which rating wins</a>), so much of the
    agreement on those three charts is the map using the agency's level. Where they differ, the map's level
    came from a correction, a DDOT rule or the formula. """,
         """On the charts' date the two were
    not independent: where Montgomery County, DDOT or Maryland SHA rated a road, the map used the first of those that
    did, unless a correction or one of the DDOT rules came first, so much of the agreement on those three charts is
    the map using the agency's level, and where they differed, the map's level came from a correction, a DDOT rule or
    the formula. Since 13 November 2026 no agency's level is used (<a href="#which-rating">Which rating wins</a>). """, 1),
        ("""not method. Inside the county the county's level is used in every case.</p>""",
         """not method. Neither agency's level is used on the map; the road panel shows both.</p>""", 1),
    ],
}


# The docs review of v0.41.0, each checked against the code.
R_DOCS_REVIEW = {
    # Signal waits as routemaker.junction_delay has them (CITY_PASS_S, CITY_RED_S, CITY_HOUR_FACTOR): the
    # shortest shown is about 4 s (riding along a secondary road at night, 6.4 x 0.68), the longest 24 s
    # (SUBURBAN_PASS_S).
    "routing": [
        ("""2 to 24 at a signal by place, road and ride time""", """about 4 to 24 at a signal by place, road and ride time""", 1),
        ("""In the District, Baltimore City, Alexandria and Arlington: 12, 5 or 4 seconds where the
busiest road there is big, secondary or other; at night 9, 4 or 2, at weekday rush 15, 6 or 6, weekday off-hours
14, 6 or 4, and weekends 11, 4 or 4. Elsewhere: 24, 15 or 10, at any time</td></tr>""",
         """In the District, Baltimore City, Alexandria and Arlington: 17, 13 or 9 seconds crossing or
turning onto the busiest road there where it is big, secondary or other, and 8, 6 or 9 riding along it; times 0.68 at
night, 1.14 at weekday rush, 1.15 weekday off-hours and 1.01 at weekends. Elsewhere: 24, 15 or 10, at any
time</td></tr>""", 1),
        ("""in the cities 30, 15 or 20 seconds at a big,
secondary or other road;""",
         """in the cities 29, 21 or 20 seconds crossing or
turning onto a big, secondary or other road and 25, 20 or 20 riding along it, by the same ride-time factors;""", 1),
        # #1708 (routemaker.sidepath_crossings): from a one-way track, a side street quieter than its road is not priced.
        ("""and a trail crossing a road away from one is left to the junction's own cost.""",
         """and a trail crossing a road away from one is left to the junction's own cost. From a one-way cycle track, a
side street quieter than the track's road is crossed on that road's right of way and costs nothing; driveways, and
side paths ridden both ways, keep their price.""", 1),
    ],
    "acknowledgements": [
        # The bridge-sidewalk re-rates (#1709) read the FHWA National Bridge Inventory's sidewalk widths (docs/SOURCES.md).
        ("""<td>Elevation, climbs, the Hills slider, contour lines</td><td>U.S. public domain</td></tr>""",
         """<td>Elevation, climbs, the Hills slider, contour lines</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www.fhwa.dot.gov/bridge/nbi.cfm">FHWA National Bridge Inventory</a></th><td>Sidewalk widths on bridges, for reviewed bridge sidewalk ratings</td><td>U.S. public domain</td></tr>""", 1),
        ("""DDOT TOPS permits</a></th><td>Plan's Potential closures layer</td>""",
         """DDOT TOPS permits</a></th><td>Plan's Potential closures layer; a long permit that may close a road is a survey spot, "Is this road closed?"</td>""", 1),
    ],
    "using": [
        ("""point into a stop or back.</li>""",
         """point into a stop or back. A point Plan moves to a nearby bike way or street, off a sidewalk or an alley, shows an
<strong>Exact spot</strong> box on its row in Plan; tick it to keep the point where you put it.</li>""", 1),
    ],
    "assistants": [
        ("""answer the other routes its search found at the same settings, each as its own draft with its extra miles and
minutes against the chosen route.</td></tr>""",
         """answer the other routes its search found at the same settings, each as its own draft with its extra miles and
minutes against the chosen route. <code>exact_points</code> ("start", "end", "vias" or a point's number) keeps those
points exactly where they are, as Plan's Exact spot box does.</td></tr>""", 1),
    ],
}


# Go's options as Start buttons (the owner, 2026-12-14: "have a separate button for those, which state the costs and
# benefits of those"; then "Too many words. Do a "Direct <start icon>" then show - 4 min, + 4 mi busy", "make the button
# one large color. Grey for more direct, green for calmer" and "Let's do more direct and calmer to make it clearer";
# app/RoutePanel.tsx NeighbourStarts).
R_OPTION_STARTS = {
    "using": [
        ("""250 ft [80 m] off busy riding. Press a line, or its row, to choose it; your own setting doesn't
change.</li>""",
         """250 ft [80 m] off busy riding. In Go, <strong>More direct</strong> and <strong>Calmer</strong> sit above
<strong>Start ride</strong> with what each changes against your route, such as "−4 min, +0.6 mi busy"; one press
starts the ride on it. You can also press a line on the map to choose it, and Start ride then rides that line. Your
own setting doesn't change. Plan shows Fewer turns and All paved under Other routes, each with a longer line; Go's
routes chip lists the routes planned at the top of the traffic slider, and Fewer turns and All paved where they are
offered.</li>""", 1),
    ],
    "ride-types": [
        ("""riding. Press a line or its row to ride it; your own setting stays as it was.</li>""",
         """riding. In Go, press <strong>More direct</strong> or <strong>Calmer</strong> above Start ride to ride one at
once; each shows what it changes, such as "−0.9 mi busy, +3 min". Or press its line on the map to choose it; your own
setting stays as it was.</li>""", 1),
    ],
}

# The option planned at the top of the traffic slider is named Calmer where riders see it (it was Trailmaxxed; the
# owner, 2026-12-14: "Let's do more direct and calmer to make it clearer"). The Trailmaxxing ride type keeps its name.
R_CALMER_NAME = {
    "using": [
        ("More direct in near-black, Trailmaxxed in teal", "More direct in near-black, Calmer in teal", 2),
        (">Trailmaxxed</text>", ">Calmer</text>", 4),
        ("<strong>Trailmaxxed</strong>", "<strong>Calmer</strong>", 1),
        ("\nTrailmaxxed is planned at the top", "\nCalmer is planned at the top", 1),
        ("Go's More direct or Trailmaxxed)", "Go's More direct or Calmer)", 1),
    ],
    "ride-types": [
        ("<strong>Trailmaxxed</strong>", "<strong>Calmer</strong>", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 41, 0):
        return html
    for old, new, n in R_PERMIT_SPOTS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_RATED_GIVE_WAY.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_OFFLINE_BACKUP.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_CORNER_SIDEWALK.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_BIKE_WAY_FIRST.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_NETWORK_MAP.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_CORNER_WINDOW.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_OPTION_STARTS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    for old, new, n in R_DOCS_REVIEW.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    if common.V410:
        for old, new, n in R_WHICH_RATING.get(name, []):
            assert html.count(old) == n, (name, old[:60], html.count(old))
            html = html.replace(old, new)
    for old, new, n in R_CALMER_NAME.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    if name in R_CALMER_NAME:
        assert "Trailmaxxed" not in html, name
    return html
