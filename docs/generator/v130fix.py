"""v0.13.0: Spanish and the Language setting (#562), the offline map's one note and trail names over street-side
names (#564), Send alert and the rider count inside Broadcast (#566), and Go's When control named as the app names
it, state and county lines on the base map (#584), re-route
rules (#582), Spanish route sentences (#583) and the route card's count (#587). Applied to the built page after bcastfix, as livemap, sharefix and bcastfix are."""
import common

FIXES = {
    "using": [
        # v0.13.0 (#584): state and county lines on the base map.
        ("""<h3>Finding things on the map</h3>
<ul>
""",
         """<h3>Finding things on the map</h3>
<ul>
<li><strong>State and county lines</strong> are always on the map, under the stress lines: a darker, wider
grey dash for a state line (the District of Columbia's too) and a lighter, thinner one for a county line
(an independent city's too, such as Alexandria or Baltimore). Other lines, such as town lines, keep the base
map's faint dash. All are kept thin, so they stay behind the stress lines. They come from
OpenStreetMap.</li>
""", 1),
        # v0.13.0 (#577): the rider's own riding speed.
        ("""and its <strong>traffic</strong> and <strong>hills</strong> sliders:
<a href="/about/ride-types.html">Ride types</a>.</li>""",
         """and its <strong>traffic</strong> and <strong>hills</strong> sliders:
<a href="/about/ride-types.html">Ride types</a>.</li>
<li><strong>Riding speed</strong>, under the Hills slider: <strong>Ride type's speed</strong> (the default) or your
own pace on the flat, 8 to 30 mph [13 to 48 km/h]. Route times, the arrival time and the ride's times to go follow
it; hills and junction waits still count. Not on Mass Ride or the share-bike types, which keep their own pace. Kept on
this device, and with your account when you are signed in; never in a shared link (see
<a href="/about/routing.html#route-time">how a route's time is worked out</a>).</li>""", 1),
        (">Ride time</text>", ">When</text>", 2),
        (">Weekend, rush, off-hours, night</text>", ">Now, weekend, rush, off-hours, night</text>", 2),
        ("the ride time (weekend, weekday rush, weekday off-hours or night)",
         "When (now, weekend, weekday rush, weekday off-hours or night)", 2),
        ("""<li><strong>Ride time:</strong> Weekend, Weekday rush, Weekday off-hours, or Night, 9 PM to 7 AM. Rush""",
         """<li><strong>When:</strong> <strong>Now</strong>, the default, which names the time it is, such as "Now
(Weekday rush)"; or Weekend, Weekday rush, Weekday off-hours, or Night, 9 PM to 7 AM. Rush""", 1),
        ("""ends. Only map tiles are kept, never where you were.</li>""",
         """ends. Only map tiles are kept, never where you were. If none of it could be kept, a line in the panel at
the bottom of the screen says "Map not saved offline: it needs a signal." (shown, not said); the route line and the cues work
without it.</li>""", 1),
        ("""someone else's link that names no leader (a Share route link, say), or once you have arrived.</li>""",
         """someone else's link that names no leader (a Share route link, say), or once you have arrived.</li>
<li>On a Share ride or Broadcast link, <strong>Broadcast</strong> also shows how many are on the ride, the leader
included, and a screen reader hears it, such as "3 riders on the route". <strong>More</strong> then has
<strong>Riders</strong>, which opens who is where, Show me as a dot and your role, with its own Close. Roam, Plan
and rides without Broadcast keep the riders count as a button of its own: a person icon and the number, which
a screen reader hears in words.</li>""", 1),
        ("Tap the riders count and turn on", "Tap the riders count (on a ride with Broadcast, More, then Riders) and turn on", 1),
        ("(tap the riders count)", "(tap the riders count, or on a ride with Broadcast, More, then Riders)", 1),
        ("<li><strong>Alert</strong> sends one tap", "<li><strong>Send alert</strong>, a large yellow button, sends one tap", 1),
        ("<li>In Alert, Other,", "<li>In Send alert, Other,", 1),
        ("Riders, Alert)", "Riders, Send alert)", 1),
        ("Alert's Other", "Send alert's Other", 1),
        ("Alert's Send to everyone?", "Send alert's Send to everyone?", 1),
        ("""contrast and the rest, on <a href="/about/accessibility.html">Accessibility</a>.</li>""",
         """contrast and the rest, on <a href="/about/accessibility.html">Accessibility</a>.</li>
<li><strong>Language</strong> (Display): <strong>Phone's language</strong>, the default, <strong>English</strong>
or <strong>Español</strong>, kept on this device. It changes the app's words and the voice (Spanish cues are said
in US Spanish). The route's own sentences come in Spanish too, in Go and Plan: the <strong>Directions</strong>, hazard
and work-zone lines, steep grades, climbs, Novice and Nervous walk-your-bike lines and Avoid-rated junction
notices. Street, trail and place names and agency notices stay as
written, and miles stay first. Go, Ride, Roam, Settings, the place search and saved routes are in Spanish; Plan's
own labels and these guides are still in English. Choosing a different language reloads the page.</li>""", 1),
        # v0.13.0 (#587): the route card counts stops and via points apart.
        ("shows the start, the number of stops and the destination;",
         'shows the start, the stops and via points between, counted apart ("1 stop · 3 via points"), and the destination;', 1),
        # v0.13.0 (#582): a re-route may leave out the next via point; a chosen route is rejoined first.
        ("""<li><strong>Off the route</strong>, RouteMaker plans again from where you are.""",
         """<li><strong>Off the route</strong>, RouteMaker plans again from where you are. On a route you picked over the top-ranked
one (another line from the routes to choose from, or Go's More direct or Trailmaxxed), it first looks for a way back to that route ahead and
shows (and, by your voice setting, says) "New route found. It rejoins your
route ahead."; only with no way back does it plan again to the end.""", 1),
        ("""ahead is dropped, so you are never sent back to touch
it.""",
         """ahead is dropped, so you are never sent back to touch
it. If the next point ahead is a via point and reaching it would take more than about 5 minutes longer than the
planned route would have from where you are (past a closed road, say), it is left out too and the ride shows (and,
by your voice setting, says) "Skipping via point. New route found." Only that one via point is ever left out this
way, never a later one or a stop, and not on a Detour, Less traffic, Fewer hills or when you start again part
way.""", 1),
    ],
    "architecture": [
        # v0.13.0 (#582): the shared answer cache and cancelling a replaced plan.
        ("""points; very long plans over 93 mi [150 km] ask for confirmation when signed out.</p>""",
         """points; very long plans over 93 mi [150 km] ask for confirmation when signed out.</p>
<p>A plan's answer is kept for up to 10 minutes (not for Bikeshare or transit, whose answers are live), so asking
for the same route again (Undo, or opening it again) is answered at once. On the beta server the app server's workers share these answers through a small
memcached kept only in memory (16 MB of answers); if it is down or slow, the route is simply planned again. When
you change a plan in Go after its first route is shown but while its full plan is still being worked out, the app
cancels that full plan (<code>/api/route/cancel</code>): the server stops it at its next call to the router, and
the new plan goes without waiting for it to finish.</p>""", 1),
    ],
    "ride-types": [
        # v0.13.0 (#576, needs the next map update): walkways at rail platforms are walked.
        ("""escalators are closed to bikes.</li>""",
         """escalators are closed to bikes. From the next map update, an unnamed walkway that OpenStreetMap opens to bikes
(<code>bicycle=yes</code> or <code>permissive</code>, not <code>designated</code>), at most 500 ft [150 m] long,
that reaches a rail platform in service is walked too, not ridden as a bike path, and is no longer drawn as one:
at Kensington's MARC station, the ramp to the platform, the crossing over the tracks and the walkways by the
station building.</li>""", 1),
        # v0.13.0 (#577): the rider's own riding speed.
        ("""<p>Paces are speeds on smooth, flat roads, only for estimating times.""",
         """<p>Paces are speeds on smooth, flat roads, only for estimating times. <strong>Riding speed</strong>, in the
ride settings under the Hills slider, puts your own pace in place of the ride type's: <strong>Ride type's
speed</strong> (the default) or 8 to 30 mph [13 to 48 km/h]. Mass Ride, Bikeshare, Rebalance and Bikeshare + Transit
keep their own pace and don't show it.""", 1),
    ],
    "stress": [
        # v0.13.0 (#569, needs the next map update): an owner's access override closes a dirt path.
        ("""closed way can be reopened by hand when there is evidence that bikes may use it.""",
         """closed way can be reopened by hand when there is evidence that bikes may use it, and an open one closed
    by hand when the owner sees on the ground that it is not a way to ride. Such a closure is loaded by hand
    and takes effect at the map update after that. The first is a 360 ft [110 m] dirt path between houses in
    Silver Spring, from Elkhart Street to the Grace Church Road crossing at 3rd Avenue, which OpenStreetMap maps
    only as a path: it is closed, and no longer drawn as a trail.""", 1),
    ],
    "routing": [
        # v0.13.0 (#577): the rider's own riding speed.
        ("""whole ride averages slower.</p>
<details class="more"><summary>More: How a route""",
         """whole ride averages slower. Set <strong>Riding speed</strong> (in the ride settings, under the Hills slider)
and the route is timed at your pace instead, from 8 to 30 mph [13 to 48 km/h]: climbs still slow you and junction
waits still count, so the route's time, its arrival time and the ride's times to go all follow it, and Own bike +
transit ranks and times its trips at it. Mass Ride and the share bikes keep their own pace. It is kept on this
device, and with your account when you are signed in; it is never in a plan's link, so someone opening your link
sees times at their own speed, while a saved route or a Featured routes post keeps the times it was planned
with.</p>
<details class="more"><summary>More: How a route""", 1),
        ("""said once you are past the turn before. You choose screen""",
         """said once you are past the turn before. A stretch of a long trail (longer than a quarter mile [400 m]; not a
national route such as the East Coast Greenway) that the map leaves unnamed is called by the trail's name, as the map labels it, before the name of the street it runs beside: the Metropolitan Branch
Trail beside Blair Road is "Metropolitan Branch Trail", not "Blair Road Northwest bike lane". You choose screen""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V130:
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
