"""Using RouteMaker: a guide to Go, Plan, the ride screen, Layers, Save and load, Settings, Suggest and ride
links ("For docs, see what features are missing and add them", the owner, 2026-10-20). Labels are the
app's own, from frontend/src (app/Go.tsx, app/Planner.tsx, app/Sheets.tsx, RideMode.tsx, GpxPanel.tsx,
lib/dials.ts, lib/neighbours.ts, lib/routeChoice.ts, lib/sharedRoutes.ts, lib/shareCard.ts,
lib/deviceProfiles.ts, lib/offlineRoutes.ts, lib/savedRoutes.ts, lib/corridor.ts, lib/lightTimes.ts,
lib/rideDock.ts, lib/rideGroup.ts).
"""

from common import Refs, area_map, next_map, page
from figures import using as fig

# Out here because Python 3.11, which CI runs, takes no nested quotes in an f-string.
NEW_YORK_WILDERNESS = area_map("upstate-new-york", "", """ New
York State bars them in its Adirondack and Catskill wilderness too.""")

REFS = Refs([
    "rm_screens",
    "noaa_solcalc",
    "gpx11",
    "garmin_fit",
    "dc311",
    "rm_android",
    "olc_spec",
    "nws_api",
    "openmeteo",
    "rm_place_privacy",
    "rm_calmer_later",
    "census",
    "mapillary_api",
    ("protrack", "dcwater", "wssc"),
    ("cabi_gbfs", "pogoh_gbfs", "indego_gbfs"),
    ("ridb", "choh_campsites"),
    "osm",
    "garmin_courses",
    "wahoo_api",
    "rfc9110",
    "nist_gcm",
    "webcrypto",
    "rm_ride_seal",
    "rm_feedback",
])
c = REFS.c


INTRO = f"""
<p class="lead">How to use RouteMaker, screen by screen. Each section starts with the short version;
open More for the detail. Roads are rated by level of traffic stress (LTS), from LTS 1, calm enough for
anyone, to LTS 4 and Avoid (<a href="/about/stress.html">Stress ratings</a>).</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_USING}
<ul>
<li><strong>Go</strong>, for a quick trip: say where, choose a line, Start ride.</li>
<li><strong>Plan</strong>, for building a route: points, ride type, directions.</li>
<li>Both show the same route; the switch at the top changes between them.</li>
<li><strong>Layers</strong> and <strong>Settings</strong> are on Go's top bar; <strong>Save &amp;
load</strong> and <strong>Reports</strong> are in Go's Settings. In Plan, all four are on the bottom bar.</li>
<li>On a phone these open as a popup (Close, Escape or a tap on the map closes it); on a computer, in the side
panel.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How routes are chosen: <a href="/about/routing.html">Routing</a>. The ride types: <a href="/about/ride-types.html">Ride types</a>. Screen reader and keyboard use: <a href="/about/accessibility.html">Accessibility</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#go">Go</a></li>
<li><a href="#plan">Plan</a></li>
<li><a href="#ride">On the ride screen</a></li>
<li><a href="#layers">Layers and the road panel</a></li>
<li><a href="#save">Save, share and export</a></li>
<li><a href="#settings">Settings and your account</a></li>
<li><a href="#suggest">Reports and ride links</a></li>
<li><a href="#android">The Android app</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

"""

GO = f"""<h2 id="go">Go</h2>
<p>Type where you are going in <strong>Where to?</strong>, or press a place button, then choose one of
the lines on the map and press <strong>Start ride</strong> {c("rm_screens")}.</p>
{fig.USE_GO}
<ul>
<li><strong>Where to?</strong> starts finding the route while you are still looking at the top result.
Tapping the empty box lists your Home, Work and first 3 favorites (our default, not measured), then the places
you picked recently. The best match comes first, or
the nearest branch of a business, then the others nearest the route's start (those whose names match your words before the rest), each with its area and how far it is in a
straight line: "Dupont Circle, Washington · 0.3 mi (0.5 km)". A kind of place, such as "coffee", "nearest pharmacy",
"baño" or "library in Bethesda", lists the five nearest first, then places with that name (for
restrooms, water and repair, only those on RouteMaker's map). "14th and U" finds where two streets cross, "C&amp;O mile 14" a mile on a trail, and "Capital Crescent Trail at Bethesda" the trail's nearest point to a town. An address keeps the order the search gives it. Your Home, Work and favorites come before the places found when your
words name them; the start of a name ("Joe" for Joe's Bikes) is enough. Said into the microphone, "home", "work" or a
favorite's whole name routes there at once. They are never added to your recent places.</li>
<li><strong>Say where to:</strong> tap the microphone in Where to? and say a place to search for it. In English
and Spanish the places found are lettered A, B, C: say a letter, its spelling-alphabet word (Alfa, Bravo) or the
place's name to route there (the website listens again by itself; in the Android app, tap the microphone again).
Anything else keeps the list and says no letter was heard. In other languages, tap a place. It shows only where speech input works, needs a connection, and is hidden in Haitian Creole,
Pashto and Tigrinya.</li>
<li><strong>A rough first location</strong>, such as one from Wi-Fi or a cell tower more than 0.6 mi [1 km] out, shows
a big circle around your dot. Go looks again every 20 seconds, up to six times, and moves the map to you once it is sure, if the rough dot is still on screen. The start line says how rough, such as "Start: your location,
within about 2 mi (3 km)", and a screen reader hears it. It stops once you pick a destination.</li>
<li><strong>A tap on the map</strong> opens a card for that spot, marked by a big red pin: <strong>Ride here</strong> at the top, which
plans a route there in place of any destination before it, then the spot's address (the nearest house number
within 130 ft [40 m], else the street), its area and how far away it is,
and a line such as "5 places nearby, shown on the map". A few places within a mile [1.6 km], the nearest of each kind
first (food, water, restrooms, repair, Metro and places to see), are pins on the map: a named place, such as a restaurant, bike shop, place to see
or station, carries its name, and water, restrooms and repair stands an icon only. A pin opens the place's own card,
never a route by itself. The three nearest bike racks within 500 ft [152 m] are pins too, and
<strong>Ride to the bike rack</strong>, under Ride here, says how far the nearest is and rides there instead; it is
not offered when the spot is already at a rack. <strong>List</strong> shows the same places as buttons, for a screen reader or the keyboard,
with <strong>Road info</strong> under them; pressing and holding the map still opens the road card. The map stays live
behind the card, so another tap moves it, and Escape or Close closes it.</li>
<li>With a route on the map, the card asks about the route instead. It leads with <strong>On your route</strong>: how
far the spot is from the start and about how long it takes to get there, how far it is to the end, and the street
there with its level and bike lane or path. A tap off the route says how far from your route it is. Ride here moves
to the foot of the card as <strong>Ride here instead</strong>, Ride to the bike rack is not offered, and the card
opens with Close ready. A trip by Metro or bikeshare keeps the card as it is without a route.</li>
<li>With a route on screen, the X (<strong>New destination</strong>) clears it, goes back to Where to? and keeps a
start you picked; a screen reader hears "Route cleared. Undo brings it back." <strong>Undo</strong> brings the route
back, or on a route takes back your last change.</li>
<li><strong>Locate</strong> is under the map's + and − buttons (at the top in accessibility mode).</li>
<li><strong>Place buttons:</strong> <strong>Home</strong>, <strong>Eat</strong>,
<strong>Water</strong> and <strong>Restroom</strong>; <strong>More</strong> adds
<strong>Roam</strong> (with nothing planned), <strong>Metro</strong> (the three nearest stations, closed ones marked), <strong>Repair</strong>,
<strong>Places to see</strong> and Change home. The first press of Home asks where home is: search for it or
tap the map; once it is set, the route home is planned too. Signed in, Home is <strong>Favorites</strong> instead. It pops out Home (or Set Home),
Work (or Set Work), then your other saved places in the order you set, and one tap rides to one.
</li>
<li><strong>Favorites</strong> hold 20 places besides Home, Work among them (our default); a spot outside the area the map covers can't be
saved. <strong>Add a place</strong> searches for one, and <strong>Edit</strong> has Change Home and
Remove, so More leaves out Change home, and <strong>Move up</strong> and <strong>Move down</strong> for each place
after Work (Home and Work stay first); the new order is kept with your account. Favorites are kept with your account, never in a log, and are deleted with it; while you are signed in a copy is
kept on this phone or computer for searching with no signal, and removed when you sign out;
riding to one puts it in that plan's link, as any destination is.</li>
<li><strong>The start line:</strong> tap it to type another start, or to open <strong>Featured routes</strong> or one of
the three saved routes you used last. With location off, the box, <strong>Load route</strong> and <strong>Featured routes</strong> are already open.</li>
<li><strong>Load route</strong>, by the start line, opens the same popup as <a href="#save">in Plan</a>
(signed out: the routes kept on this device, <strong>Sign in</strong> and <strong>Open GPX file</strong>); one tap opens a route in Go, ready for <strong>Start ride</strong>.
In Go a file always keeps to streets and paths bikes may ride: <strong>Exactly as drawn</strong> applies in Plan
only.</li>
<li><strong>The route card</strong> shows the start, the stops and via points between, counted apart ("1 stop · 3 via points"), and the destination; <strong>Edit route</strong>
opens the points. In Go the line and pins stay put on the map until it is open, so a stray drag or tap
changes nothing; a tap on a pin then says "Route locked. Open Edit route to change it." <strong>+ Stop</strong> beside it puts a place where it adds the least distance,
and <strong>Best order</strong> appears with two or more stops. Undo takes a stop back out. With a route to
a place, the three nearest bike racks within 500 ft [152 m] of its end are pins. (Not on foot, nor on a share bike you leave at a dock.) For a destination you picked or pressed in Go,
<strong>End at the bike rack</strong> under the card moves the end to the nearest in one change, so Undo puts it back; <strong>Ride here</strong> on a rack's card
does the same. When the end is already at a rack, the button reads <strong>Rack full? Next one</strong> instead,
with how far that rack is from the first: each press moves the end to the nearest rack not yet tried, within 1,000 ft
[305 m] of the first rack, and the button goes once none is left. A route opened from a link, a saved route, a
file or Plan shows the pins but not the button.</li>
<li><strong>Route choice:</strong> beside your route, Go can draw <strong>More direct</strong> and
<strong>Calmer</strong>, and after them <strong>Fewer turns</strong> and <strong>All paved</strong> (Plan shows
only these two, under Other routes), each with how much time or busy riding it saves or adds. Fewer turns is
looked for when a route has 6 or more turns and shown only when it has at least 3 and a quarter fewer; All paved is
shown only when it takes at least 0.1 mi [160 m] of unpaved riding off (both our defaults). Neither is offered on
transit ride types, Bikeshare, Mass Ride, Rebalance Ride or Run, nor Fewer turns where turns already count 30
seconds, nor All paved on Road Bike. Picking one keeps it for that ride's re-plans; the same two can be set in Ride settings (Turns at junctions, and
Surface's Paved only), kept in a link. Best order, the nearest places, Reach and loop shapes plan with them too. More direct is
up to two notches more tolerant of traffic and is shown only when it saves at least a minute.
Calmer is planned at the top of the traffic slider and is shown only when it takes at least
250 ft [80 m] off busy riding. In Go, the two options that gain the most for what they cost sit above <strong>Start ride</strong>,
with what each changes, such as "−4 min, +0.6 mi busy"; one press starts the ride on it. </li>
<li><strong>Less
waiting</strong> (Go only) avoids lights and stop signs where it can. You can also press a line on the map to choose
it, and Start ride then rides that line. Your own setting doesn't change. Plan shows Fewer turns and All paved under
Other routes; Go's routes chip lists the routes planned at the top of the traffic slider and the other
options. All the thresholds here are our defaults, unmeasured.</li>
<li><strong>Arrival time:</strong> beside the route's time, Go's route sheet and Plan's totals give when
you would arrive if you left now, such as "1 h 48 min · arrive 8:27 AM" (in the app's language, with your device's 12- or 24-hour clock when the device is set to that language), kept up to date each minute. A screen
reader hears "arriving about 8:27 AM if you leave now". A transit trip shows it too, door to door with the waits, from when the trip was planned. A
Bikeshare trip's time and arrival are door to door, its walks included. The arrival isn't shown when the <strong>When</strong> chosen isn't the time it is now, such as Weekend on a Tuesday
(<strong>Now</strong> always is). With Plan's <strong>Leave at</strong> it is for leaving then, and a screen reader
hears that day and time too.</li>
<li><strong>The route sheet</strong> ends with <strong>Start ride</strong>, <strong>Save</strong> and <strong>Share</strong>
(<strong>Send link</strong> or <strong>Share live</strong>),
kept at its bottom edge however far the sheet is pulled up. Ride settings also ends with a <strong>Start ride</strong>. From the top, it shows the
time and distance, the stress bar, any warnings, the route card with <strong>+ Stop</strong> beside it and the bike rack
button under it, then <strong>Ride type</strong>.</li>
<li><strong>How it rides:</strong> a plain line says how the
route rides, such as "Mostly calm · 1.1 mi on paths and protected lanes · busy road for 0.2 mi", with the gravel
and dirt miles added where it has 0.05 mi [80 m] or more of unpaved riding (Plan's line too), over a bar of its
stress levels, half steps ridden in their own colors, and a slim strip for its traffic-free paths and protected lanes; a tap on the bar flies the map to the
route's worst stretch (LTS 3 or more), and the line names its street, as in "busy road for 0.2 mi, worst on K
Street". A trip with two bike rides, before and after a train, has a bar and a line in each ride's row. The color key is in Layers. A screen reader hears every level's share, half steps included.</li>
<li><strong>Under the totals:</strong> a National Weather Service alert {c("nws_api")} is one line under
the totals, red for a Severe or Extreme one. <strong>Details</strong> has the rest, with the sources behind
<strong>Data sources</strong>. The time and distance come first, then a Bikeshare trip's rows (the walk to the dock,
the ride, the walk after) and the stress bar, before any Bikeshare stations; Go's
Bikeshare fold and its routes list start closed (the routes chip opens it), so the half sheet fits one phone screen.</li>
<li><strong>A later, calmer look:</strong> if the calmer-route search runs out of time, or the trip is over
about 19 mi [30 km] (our default), it keeps looking after the route shows, at low priority (not on Direct); a calmer route found
comes with a <strong>Use it</strong> button {c("rm_calmer_later")}. If Go can't finish the plan, it says "Couldn't finish
looking for a calmer route. This is the first one found." and stops looking.</li>
<li><strong>Transit offer:</strong> on Calm, near transit or bikeshare, when the only way through is a busy road,
<strong>Own bike + transit</strong> and <strong>Bikeshare + transit</strong> appear beside the route,
each naming the busy stretch it avoids. A busy stretch still on the route is flagged in one line above the offer, with the road and its length, and is
counted with the alerts when Go's sheet is pulled down to the totals; in Plan, tap it for why it stays: no calmer way was found, or a
calmer way is too far past your target distance. Where the route has more than one busy stretch, the line says
their length in all and how many there are, and in Plan the tap lists each by its road, level and length, the
worst first. A stretch no longer than a crossing, about 260 ft [80 m], is not listed, unless some of it is heavy
traffic ridden on the road itself rather than across it; that is listed at any length.</li>
<li><strong>A transit trip</strong> shows when you would arrive, then a row for each leg: its icon, where it takes
you, such as "Red Line to Metro Center", and its minutes, how often it runs or when it leaves. Parking your bike at the
station, where the train takes none, is a row too. Plan also says when to leave for a timed train or bus.</li>
<li><strong>What may change a transit trip</strong> is above its rows: an elevator out, no bikes on the train, the hours the
system bars bikes (on a day it does), a departure you are cutting close, and live alerts. An alert is one line, such as "Red Line: single tracking"; tap it for the agency's
whole text. A sentence that says a station is closed or service is cut always shows.</li>
<li><strong>The rest of a transit trip</strong> is folded shut: <strong>Trips</strong> (the other ways, with their
lines and minutes) and <strong>All steps</strong> (the waits, stops and turns).</li>
<li><strong>Bikeshare options in Go</strong> are the docks to start from, lettered as on the map: each has its total time,
the walk with the bikes there now, and the ride's time and distance. Where we have no live counts, a note says so instead. On an e-bike, Capital
Bikeshare may add one that leaves the bike at your destination, outside a dock, for an extra fee
(<a href="/about/ride-types.html#transit">Bikeshare</a>). "Estimate" marks one not yet routed; tap it to
plan it. Walking being quicker, bike counts that may be out of date and a long walk are said above the options.</li>
<li><strong>Ride types:</strong> <strong>Ride type</strong> in Go opens the everyday types and your starred ones on one
screen; tap one to use it. <strong>More rides</strong> has the rest, search and the stars. <strong>Settings</strong> has the
sliders and <strong>Go starts on</strong>. Plan opens on common planned rides, such as Road Bike and Gravel; <strong>More rides</strong> has the rest. In Plan, a tile's (i) shows what it rides on, its weights for traffic, hills, pavement, turns and waits, and what else it does, and <strong>Change settings</strong> adjusts them; the (i) on a weight graphs what it costs, lets you move most of them and see the graph change, and says where the numbers come from (this needs a connection); on Mountain Goat, Seeking climbs' (i) sets how much distance it may add; <strong>Use this</strong> keeps the change and, with a route planned, plans it again; <strong>Compare</strong>, on a computer, sets two ride types side by side; <strong>What each does</strong> lists every type. An e-bike has tiles of its own: E-bike, Bikeshare e-bike and, with transit, My e-bike and Bikeshare e-bike; in Go, Rebalance e-bike is under More rides. Bikeshare and transit types show only when you start near bikeshare or transit.
The route's climb figure opens the ride settings at the Hills slider. After
a change, a short line says what it did to the route, such as "Re-planned: flatter, 3 min less."</li>
<li><strong>Shared places:</strong> a location shared from another app (a map pin or a link) opens in
RouteMaker as the destination.</li>
<li><strong>Coordinates and plus codes:</strong> every place box (Where to?, the start and stops,
Plan's From, To and Add a stop, Home and favorites) also takes coordinates (38.8893, -77.0023 or
38°53'21.5"N 77°00'08.3"W) and plus codes (87C4VXQX+P3, or VXQX+P3 Washington) {c("olc_spec")}. The app reads them itself;
nothing is sent to a search. A short plus code is placed nearest the route's start, else your location or the
map's view; the town after it is ignored, so use the full code for a place far away.</li>
<li><strong>When something goes wrong</strong>, Go keeps the trip on screen and says what to do next: "No route to
Union Station with this ride type. Try another ride type." With location blocked, the start line says "Location off.
Type a start, or allow location in site settings." Once you have picked a destination, that line sits beside the
start box, which takes the focus. Offline, the last route stays, with "Offline: showing your last
route.", and is planned again once you are back online.</li>
<li><strong>Location in an iPhone Home Screen app:</strong> an app added to the Home Screen has its own location
permission, which the iPhone can refuse without asking. Go, Plan, Roam and the ride then say "Your location is blocked
for this Home Screen app. Check Location in iPhone Settings, or search for a place.", with a <strong>How to turn
location on</strong> fold: four steps in the Settings app, then "Still blocked?": delete the app's icon, open the
site in Safari and add it to the Home Screen again.</li>
<li><strong>Featured routes</strong>, under the start line, opens the list of featured routes: rides
written up around one exact route, those in season first, and those out of season in a closed <strong>Out of
season</strong> fold. Each is a page of its own you can share, with, where the post has them, the title and its
season, a row of figures (distance, climbing, descent, riding time and ride type), the map, <strong>Open in
RouteMaker</strong>, <strong>Download GPX</strong>, <strong>Send to Garmin</strong> and <strong>Send to
Wahoo</strong>, Plan's elevation and traffic stress charts, then <strong>About this ride</strong>, <strong>Who it's
for</strong> and <strong>Highlights</strong>; a highlight whose stretch the post marks has a small map of it.</li>
<li><strong>A Featured route's copy and photos:</strong> The route is a copy kept as it was when the post was written, so a
map update or an edit of the saved route does not change it. Only the site's admins write them, and a draft's link shows only to admins who are signed in: signed out, it
says there is no post there and offers <strong>Sign in</strong>. A link to a post
shows its map as the picture once an admin has set it, and the route's line on a map of the streets around it until then. A post can carry up to 20 photos, under About this ride or under a highlight, each
with alt text and sometimes a caption. An admin adds them on the post's page, under <strong>For
admins</strong>, <strong>Photos</strong>: alt text saying what the photo shows is required, the caption is
optional, and <strong>Where</strong> picks the section. The browser makes the photo smaller and saves it
again as a JPEG, so its date and camera details don't go with it; the site removes anything that's left.
Where it was taken is kept: the caption gets a <strong>Where it was taken</strong> link to that spot on the map, and
the photo's file carries it too, except inside the author's or the sender's Home circle, where the spot is dropped and the photo
stays. Each photo with a spot is also a round thumbnail on the post's route map, which opens the photo and its
caption in a pop-out (Enter opens it, Escape closes it), and a small thumbnail pointing to the spot on any highlight
map that shows it. An AI assistant can also send a draft's photos itself. If the browser can't open a photo (some phone formats), save it as a JPEG or PNG first. To
change a photo's alt text, caption, section or order, or to delete it, use the admin. A photo keeps its
highlight's number, so after removing or reordering highlights check where each photo sits; one numbered
past the last highlight shows under About this ride.</li>
</ul>

<h3 id="roam">Roam</h3>
<p>With nothing planned in Go (no start or destination), on any ride type but Mass Ride,
<strong>Roam</strong> is first under the place buttons' <strong>More</strong>: a ride with nowhere set.</p>
<ul>
<li>The map follows you, and the card names the road you are on and, once you are moving, up to three roads ahead, within
about half a mile [800 m], each on one line with how far it is in a straight line, such as "13th St NW · 0.1 mi
(0.2 km)", and its stress level as a color swatch (in words for a screen reader). Railways and tunnels are left
out. They are
read from the map already on your phone, so nothing is sent.</li>
<li><strong>Nearby</strong> (the Detour button) has five buttons, <strong>Water</strong>, <strong>Restroom</strong>, <strong>Eat</strong>,
<strong>Repair</strong> (repair stands and bike shops) and <strong>Campsite</strong>, each listing the three nearest by bike, and a
<strong>Search</strong> box for anything else. What you type there, at least 3 letters, is matched against the
Eat sheet's places to eat by cuisine or name ("pizza", "coffee"), and is also sent to the place search, as Where to? does,
for any kind of place, name or address ("pharmacy", "bike shop"), with your position rounded to 0.01 degree, a grid about
0.6 mile [1 km] across (our default) {c("rm_place_privacy")}. The matches from both are measured by bike
together and the three nearest are listed. A word for one of the
buttons ("bathroom", "pump", "lunch") does that button's search instead. <strong>Campsite</strong> leaves out
groups-only sites. One that needs booking or a permit, or is closed for the season, counts as 10 miles [16 km] farther (our
default). <strong>Ride here</strong> starts an ordinary ride there, and
ending that ride brings you back to roaming.</li>
<li><strong>Large text</strong> and <strong>311</strong> work as they do in a ride; Roam's 311 logs the road you are
on, the next one when it is close, and the spot.</li>
<li><strong>Weather</strong> where you are is checked every 5 minutes, for alerts, for rain, and for a thunderstorm or strong gusts in the next hour
("Rain expected in about 45 min, where you are."), said and shown as in a ride.</li>
<li><strong>Share live</strong>, a round button, shares a link others can follow your dot and the way you
ride with, while your app is open (see <a href="#suggest">ride links</a>). With no share sheet, or where the sheet fails, it
copies the link instead, and says so, or says it could not. To show the link as a QR code,
hold it, right-click it or press Shift+F10. Following someone's Share live link from Roam, it passes it on.</li>
<li>The next sunrise and sunset show in the corner, with the minutes left to the first of them once it is within the
hour (a screen reader hears both).</li>
<li><strong>End roam</strong> is slid, like End ride, so a bump does not end it.</li>
<li>Your position stays on your phone, except when you search Nearby or ride to a place it finds (a typed search also sends your words, with the rounded position, to the place search), for the weather check every 5 minutes (rounded on the server to 0.01 degree, about 0.7 mi [1.1 km], before
anyone else is asked; our default) {c("rm_place_privacy")}, and while
you share live, when the server keeps it for 2 minutes.</li>
</ul>

"""

# The junctions' prices on the phone need a map built by v0.52.0 or later (`pipeline.offline_junctions`).
PHONE_JUNCTIONS = next_map(
    "0.52.0",
    ", and goes by each stretch's stress alone; from the next map update it counts hard junctions too",
    ", but it counts hard junctions",
)

PLAN = f"""<h2 id="plan">Plan</h2>
<p>Plan is the full planner: build the route point by point, choose how it should ride, and read its
directions, elevation and junctions before you go. On a phone it is a sheet with Go's handle: drag it down to
see the map.</p>
<p>On a phone, a drawn route shows its time, distance, climb and warnings first. Tap the route's title for its
points, or a button below it to change how it ends, the ride type or the settings.</p>
{fig.USE_PLAN}
<h3>Points</h3>
<ul>
<li><strong>How to start:</strong> <strong>Help</strong>, the (i) button by the map's credits on every
screen, opens one big <strong>Using RouteMaker</strong> button to this page, whose menu leads to the other guides, then
the app's version and the map's credits; a screen reader also hears where accessibility mode is. It starts closed. In Plan it also
has the <strong>Accessibility mode</strong> switch, <strong>Keyboard shortcuts</strong> on a computer, and
<strong>Tips</strong>, which opens short editing tips: taps and press-and-hold on a phone, the keys on a computer. With no points yet,
<strong>Use my location</strong>, beside the start box, sets your start where you are.</li>
<li>Type places into <strong>From</strong>, <strong>To</strong> and <strong>Add a stop</strong>, or tap
the map: in Plan, the first tap or search is the start (on a loop, the start and finish), then the end; what later
taps add is below. Up to 200 points in all (our default); on Walk, Walk + transit, both bike + transit types and Bikeshare, a start, up
to 3 stops and an end, with no via points, and on Rebalance Ride a start alone. Each shows its street or neighborhood under its name.</li>
<li>Once there is a start and an end, a tap or click on the map adds a <strong>via point</strong> (in a loop, a tap adds a stop), a small
hollow ring that only shapes the route: it has no number and is never a cue on the ride.
<strong>Ctrl+click</strong> (Cmd+click on a Mac), or <strong>Add as stop</strong> in the road panel, adds a
<strong>stop</strong>, a numbered blue pin, and asks for a name, which you can leave blank. Add as stop on a
food, water, station or place-to-see card names the stop after the place without asking, and a place you pick in
Add a stop is a stop too. Enter in an empty Add a stop box plans the route. A stop's menu has <strong>Edit stop</strong>, which opens the same dialog for its name, its icon and its
details (<strong>Save</strong> keeps them), and the menu of any point between the start and the end turns a via
point into a stop or back. A point Plan moves to a nearby bike way or street, off a sidewalk or an alley, shows an
<strong>Exact spot</strong> box on its row in Plan; tick it to keep the point where you put it.</li>
<li>The same dialog has <strong>+ Details</strong>, which opens a box of several lines for whatever you want at
that stop: a shopping list at the grocery store, the intervals to ride at the track. A stop that has details opens
with the box shown. It is optional and holds up to 500
characters. The details go with the stop in links, saved routes and GPX route points (as the point's description),
and in Ride they show on the stop's card, as plain text. A link holds about 2,400 characters of details in all
(a line break takes three); past that the dialog asks you to shorten them.</li>
<li>A stop's name, the one you gave it or the place's when you added it from a search, a card or a list, goes with it: in links and saved
routes, in GPX route points, in FIT and TCX course points, to Garmin and Wahoo, and in the ride's cues
("You have reached stop 2, Union Market.").</li>
<li>The stop naming dialog also offers an <strong>icon</strong> for the stop's pin, such as coffee, water or a
restroom; no icon unless you pick one.</li>
<li><strong>Route notes.</strong> In Plan, right-click or press and hold the map and choose <strong>Add note</strong>.
Pick <strong>Caution</strong> or <strong>Point of interest</strong>, an icon, and type a few words of your own. The note
shows on the map, the cue sheets and the phone images, and Ride says it as you reach it. Tap its sign to change or
remove it. Notes travel in the route's link.</li>
<li>Drag a stop's grip to move it, or use <strong>Best order</strong> to put the stops in the order that
rides best, weighing riding time, traffic stress and hills as the route does; the start and the finish stay where they are.</li>
<li>On most ride types, Plan starts as a <strong>loop</strong>: the first point, in the box that reads <strong>Start and finish
(loop)</strong>, is the start and finish, each later tap is a
stop, and the ride comes back. Three choices say how the ride ends: <strong>One way</strong>,
<strong>Loop</strong> (back a different way where there is one) and <strong>Out and back</strong> (back the same way;
not on Run). Choose One way for a ride that ends somewhere else, or
right-click the map (press and hold on a phone) and choose <strong>Set as end</strong>, choose
<strong>Make this the destination</strong> on a search result, or <strong>End here</strong> on a station's card.
Each ends the ride there and turns the loop off.
<strong>Swap</strong>, beside Points, rides the stops the other way round.</li>
<li><strong>Loop by distance:</strong> with Loop on and only the start placed, type a <strong>Distance</strong> (3 to
100 mi [5 to 160 km]; it starts at 20 mi [32 km] the first time, then at the last distance you used, both our
defaults) and press <strong>Find loops</strong>. RouteMaker
tries triangle-shaped loops in six directions and keeps up to three, each read as "Heads north" and so on with its
length, climb and how much of it is quiet (traffic stress 1 or 2). On Mountain Goat, with Hills right of the middle, the loops go over nearby
climbs instead, as hilly as the distance allows (<a href="/about/trails.html#goat">how</a>), or are triangles where it
finds none. This can take half a minute. The best is planned at once; pick another shape
to plan that one. Undo goes back to the start alone. The planned loop is an ordinary route with via points, so
it saves, shares and exports like any other. Plan only (owner's choice). The start, the distance and your
settings are sent to plan it; the server keeps nothing, and this device remembers the last distance. Not on Mass
Ride, Bikeshare, transit ride types or Run. While this box shows, Target distance is hidden.</li>
<li>While you plan, bold lines with arrows join your points in the order you'll ride them. A loop also
shows its way back to the start. Drag a line to add a via point in that leg, the same as on a planned
route.</li>
<li><strong>Undo</strong> and <strong>Redo</strong> cover every change to the points (Ctrl+Z, and
Ctrl+Shift+Z or Ctrl+Y). They, <strong>Route</strong> and <strong>Clear</strong> (the bin) are on the bar over
the map; <strong>Reset</strong> is the planner's own button.</li>
<li><strong>Keyboard shortcuts</strong>, on a computer: <strong>?</strong> lists them (also in the
map's <strong>Help</strong>). <strong>/</strong> goes to the search box, <strong>Enter</strong> routes, <strong>R</strong>
reverses the points, <strong>L</strong> steps through one way, loop and out and back, <strong>[</strong> and
<strong>]</strong> move to the previous or next point, <strong>Delete</strong> removes the point in focus,
<strong>S</strong> saves, <strong>E</strong> downloads the GPX, and <strong>1</strong> to <strong>5</strong> open
a fold of the route summary. None acts while you type in a box. The list's <strong>Use single-key
shortcuts</strong> switch turns the one-character keys off (kept on this device); see
<a href="/about/accessibility.html#screen-reader">Accessibility</a>.</li>
<li><strong>Manual mode</strong> draws straight lines between points you place, for a stretch the
router won't take; turning it on during a loop turns the loop off, and "Loop off." shows under the bar. See
<a href="/about/routing.html">Routing</a>.</li>
</ul>
<h3>How it rides</h3>
<ul>
<li><strong>Ride type</strong> and its <strong>traffic</strong> and <strong>hills</strong> sliders:
<a href="/about/ride-types.html">Ride types</a>. In Plan, a ride type's own settings, such as target distance or hardest trail, and <strong>Riding speed</strong> show under it; on a phone
with a route, they are in Ride settings. In Plan, <strong>Adjust</strong> on the Ride settings line (on a phone with a route, the button such as "Now, hills 6%"), and in Go <strong>Settings</strong> under <strong>Ride type</strong>, open
every ride setting on a screen of its own, titled with the ride type: on a computer a full-height panel beside the
sidebar, with the map and Route still in reach; on a phone the whole screen. Traffic, Hills, Surface and When come
first; Riding speed, Waiting at lights and stops, Turns at junctions, Sharp bends, Keep to roads and Share ride settings are
under <strong>Advanced</strong>, which opens by itself when one of them is set away from the ride type's own. Done
closes the screen, and in Go the Ride sheet behind it too, back to the route; in Plan on a phone, after a change, it is <strong>Update
route</strong> and plans the route too. Escape closes the screen alone. When is a dropdown, and
<strong>Riding speed</strong> a slider from 6 mph [10 km/h], for the slowest cargo bikes, to 30 mph [48 km/h].</li>
<li><strong>My ride types</strong>: <strong>Save as my own ride type</strong> at the foot of Ride settings, once a
slider is moved, keeps the ride type and every slider under a name you give; <strong>Create</strong>, under More rides, opens Ride settings with the name box first, its name selected to type over, and the settings under it;
its one <strong>Save</strong> keeps it and goes back to the route. Your own are listed under Mine in More rides;
picking one sets its ride type and every slider, and its bin removes it (Undo brings it back). Saving under a name you
used replaces that one; up to 20 are kept, and a full list says so rather than dropping one. They are kept on this device, and in your account when signed in. <strong>Share ride settings</strong>, at the foot of Advanced, copies
the settings as a short JSON text to send to someone, and loads one pasted in: only a ride type and its sliders,
never a place or a route.</li>
<li><strong>Go starts on</strong>, at the end of Plan's More rides and in Go's Ride settings, picks what Go starts on: Everyday, a ride
type, or one of your own. The ride summary offers <strong>Make Go's default</strong> too, for the ride type you rode,
where it is not Go's already. It is the same choice as Settings' Primary Go method.</li>
<li><strong>Waiting at lights and stops</strong>, <strong>Turns at junctions</strong> and <strong>Sharp bends</strong>, in the Ride settings, on every
ride type but those on foot, Run, the transit ride types and the share-bike types. Waiting at lights and stops is a slider shown as a multiple of the expected stop, from the ride type's own
weight to 5x: each second waiting at a signal, a stop sign or a gap in
traffic counts that many seconds of riding when routes are compared, so a route with fewer stops can win even if it
is a little longer. It starts at the ride type's own weight (Road Bike 3x; Group Ride, Cargo, Tandem,
Trailmaxxing, Gravel, Mountain Goat and Mountain Bike 2x; others 1x) and goes up to 5x (our default). The wait times shown stay the real ones.
Turns at junctions sets how many seconds of riding each turn counts as when routes are compared, from 0 to 60 (our
defaults), on roads and trails alike. It starts at 30 on Group Ride, Mass Ride, Road Bike and Tandem and 15 on others.
Sharp turns, U-turns, quick double turns and braking count more, and move in step. A link or saved ride made with the
older Fewer turns or Sharp turns settings keeps them until you move this slider.
<strong>Sharp bends</strong>, on the same ride types but Mass Ride, starts off. Turned up, each second lost slowing for a bend too tight to ride at
speed counts as up to 5 (our default), so a straighter route can win if it has no more busy road. Sweeping curves are free. All three are kept in the plan's link and its GPX
file, and Go plans with them too. See
<a href="/about/routing.html#junction-time">time lost at junctions</a>.</li>
<li><strong>Riding speed</strong>, under the ride type in Plan and under Advanced: your pace on the flat, 6 to 30 mph
[10 to 48 km/h]. It starts at the ride type's own; move it back there to follow the ride type again. The faster you
ride, the more each stop costs, so your route may have fewer. Times follow it too. Mass Ride and
share bikes keep their own pace. Moving it changes this trip only. Signed in, press <strong>Make default for this ride type</strong> under the slider to keep the
speed, in your account and on this device; never in a shared link (see
<a href="/about/routing.html#route-time">how a route's time is worked out</a>).</li>
<li><strong>When:</strong> <strong>Now</strong>, the default, which names the time it is, such as "Now
(Weekday rush)"; or Weekend, Weekday rush, Weekday off-hours, or Night, 9 PM to 7 AM. Rush
hour and night change how busy roads are taken to be; weekends open roads closed to cars at
weekends. Planning for now goes by the clock: a weekday federal holiday counts as Weekday off-hours, and so does
Sunday from 6 PM, so roads closed to cars at weekends are planned with cars then. In Plan only, and not on the
share-bike types, <strong>Leave at</strong> plans for a day and start time from now to a year ahead (the next whole
hour at first, our default): that moment's ride time, the closures in force then, transit times and daylight. Go,
Start ride, Best order and the nearest places always plan for now, and the time is never kept in a link or a saved
route.</li>
<li><strong>Surface</strong>, the roughest the route may use: <strong>Paved only</strong> keeps off gravel and dirt
wherever pavement runs near, <strong>Paved and gravel</strong> (at first) plans as the ride type does, <strong>Easy MTB trails</strong> also
uses mountain-bike trails rated Green and unrated ones (<a href="/about/trails.html#easy-mtb">Easy MTB trails</a>), and
<strong>MTB trails up to Level 2, 3 or 4</strong> uses any trail up to that level, planned on Mountain Bike's map. All
six are on Everyday, Trailmaxxing, Group Ride, Direct, Cargo, Calm, Tandem and Mountain Bike; Gravel, Mountain
Goat, E-bike and Mass Ride have Paved only and Paved and gravel. On Mountain Bike it is the hardest trail level (MTB trails up to
Level 2 at first), and Paved and gravel or Paved only rides no mountain-bike trail. Not on Road Bike, always paved; or on foot,
Run, the share-bike and transit ride types. Kept in the plan's link
and its GPX file.</li>
<li><strong>ATV trails</strong> (Plan, Mountain Bike, off unless you turn it on) lets a route use trails shared with ATVs and
dirt bikes; a permit may be required.{next_map("0.50.0", " It does nothing until the next map update.", "")} See
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</li>
<li><strong>Cargo</strong> asks what you carry: Carrying cargo, or Cargo with passengers.</li>
<li><strong>Rider and bike weight</strong> (Settings, Riding) makes climbs cost what they cost you;
it is kept private.</li>
<li><strong>Fallback map</strong> (Settings, Riding) says what is on this phone or computer; <strong>Manage</strong>
opens a map to tap: the areas, the long routes and what is on the phone, each to download, update or delete. Maps overlap; what two of them
share is downloaded once. The phone uses a downloaded map when there is no signal, a network too weak or crowded for anything to get
through (after about 8 seconds with no answer, or 20 where our server is there but does not plan; our defaults), a public Wi-Fi that blocks us, or our server is down. A ride then finds
its way back to the route, and Go plans on the phone, without closures or traffic lights{PHONE_JUNCTIONS}. <strong>Fallback mode</strong>
shows for as long as that lasts. The planner is asked again every minute, up to every 5 minutes while it fails (our defaults), and its
route then replaces the phone's by itself, but not while you walk to a pick-up dock. The phone plans only from place to place, by bike or Bikeshare, at the ride type's own
settings (not a loop, a set distance, or a moved stress slider or load). The search then finds
Home, Work, favorites and recent places (kept on the phone while signed in, cleared on sign-out) and the downloaded
maps' streets, named places, bikeshare docks and stops.</li>
<li><strong>Bikeshare and transit in fallback mode:</strong> bikeshare docks, rail stations, bus stops and ferry docks come with
a downloaded map, and show on it. A dock's card says "Bike and dock counts unknown". Go plans a Bikeshare trip for one
rider with no stops: the walk to a dock, the ride and the walk on. If that dock has no bike or no space, press
<strong>Dock not working</strong> for the next one. Train and bus times are never kept, because an old timetable could make you miss
the last train; with Own Bike + transit you can still plan the ride to a station.</li>
<li><strong>Along your rides</strong> is the map of the rides you plan. On a route of 10 miles [16 km] or more, a line above
Start offers what the phone lacks along it. With <strong>Download maps on Wi-Fi</strong> on (Settings; off at first), the
map where you are comes by itself, checked about twice a day, and so does a planned route's once it has been on screen for
15 seconds, or when you start or save it. An iPhone does not say when it is on Wi-Fi, so the switch is not there: use
Manage, or that line above Start. It keeps up to 250 MB, or the limit you choose; past that, the parts used
longest ago are deleted. Maps you downloaded yourself never are. These figures are our defaults.</li>
<li><strong>Maps update when the map does:</strong> with a signal, the phone checks
in the background about twice a day (our default), and downloads only what changed, on Wi-Fi or a computer.
On mobile data, a data saver or an iPhone, Go and Plan say <strong>Fallback map is out of date</strong>
instead, with Update; Close hides it until a newer map. Which parts your rides used, and when, stays on the phone.</li>
<li><strong>Avoid stairs on walks</strong> (Settings, Riding) keeps the walks of Walk, Run, Bikeshare and transit trips off
flights of steps where a step-free way, such as a ramp or an elevator, is near. Off unless you turn it on; kept on
this device.</li>
<li><strong>Show bike lanes on high-stress roads</strong> (Layers, Choose layers, Traffic stress) draws the painted
lanes on LTS 4 and Avoid roads and counts them in the route's totals. Off unless you turn it on.</li>
<li>When you are not signed in, a plan whose points are more than about 93 mi [150 km] apart asks
you to confirm before it is planned.</li>
</ul>
<h3>Reading the route</h3>
<p>After a change to the plan, press <strong>Update route</strong> at the top of the map; until then the route card is
dimmed, without GPX or Share. While Plan works, a popup shows each step, with <strong>Cancel</strong>.</p>
<p><strong>Compare</strong>, beside GPX and Share, keeps the route on the map, dashed. Change the plan and route again, and a table
sets the kept route beside the new one: time, distance, climb, busy roads, heavy traffic, stressful junctions,
turns, waiting at lights, unpaved, and paths and protected lanes (a row that is zero on both is left out), with
the better side marked. <strong>Use kept route</strong> brings it
back and keeps the other to compare; <strong>Stop comparing</strong> drops it. Nothing is sent: the kept route stays
on your device.</p>
<p><strong>Stress and facilities</strong> (not on a walk) gives each stress level's share and distance in one table, under the stress
bar, and the route's <strong>Turns</strong>, its <strong>Waiting at
lights and stops</strong> (part of the moving time) and its <strong>Surface</strong>: "All paved", or the paved,
gravel and dirt miles, from 0.05 mi [80 m] of unpaved riding, and the miles whose surface isn't mapped where they are
a tenth or more of the route (our defaults).</p>
<p>Under the route are its folds: <strong>Elevation and climbs</strong> (its key behind <strong>Key</strong>), <strong>Stress and
facilities</strong>, <strong>Directions</strong> (one line a step, with <strong>Full detail</strong> for the full sentences, a copy or
download as text, and the route's notices in one closed line before step 1, such as "8 alerts on this
route"), <strong>Junctions to watch</strong>, <strong>Other routes</strong> (up to three
more, planned at the top of the traffic slider or, for Fewer turns and All paved, at your own setting; each with
its turns, waiting at lights and stops, and unpaved miles; on a trip over about 19 mi [30 km], also up to two
other calm corridors found by the later look, each named for its way through the middle, such as "via W&amp;OD
Trail", Plan only, where they are also drawn on the map in their own colors) {c("rm_calmer_later")} and <strong>Water and restrooms</strong> along the way. Each
starts closed, and opening one of them closes the one that was open. On a phone, Other routes is an open list above the points. One line gives dawn and sunrise, or sunset and dusk, when the first of them still ahead
falls during the ride or within
about an hour of arriving (leaving at Plan's <strong>Leave at</strong> time when one is set), worked out on your device {c("noaa_solcalc")}.
</p>
<p>Dawn and dusk are civil dawn and civil dusk, when the sun's center is 6 degrees below the horizon:
about half an hour before sunrise and after sunset in the DC area.
</p>
<p>On a screen at least 1200 px wide, the route's results (its totals, GPX, Share, Compare and these folds)
sit in their own card on the right of the map, and the planner on the left keeps the points, the ride type,
its settings and the Route button. The card stays while Layers, Reports, Save &amp; load, Settings or a Find list
is open.</p>
<p>On the map, the route line carries the name of each street or path it follows, in Plan, Go and
rides. A white dot marks every mile along it (every kilometer in metric), and every fifth is a larger dot with its
number, counted as the turn list counts; the dots show as you zoom in, the numbered ones sooner. Small arrows show
which way the route runs, from zoom 11 (12 in metric), with more of them as you zoom in.</p>
<p><strong>The chart in Plan.</strong> Click the elevation chart (or press Enter on it) to center the map there.
Pick a stretch with the mouse, or Shift with the arrow keys, to see its miles, climb, steepest grade and worst
stress; Escape or <strong>Clear</strong> lets it go. On a busy stretch (LTS 3 or more) or a steep one (5% or more),
<strong>Try to avoid this stretch</strong> looks for a calmer or flatter way round, says what it adds, and shows it
on the map; <strong>Use this way</strong> takes it. On a screen at least 1200 px wide, Elevation and climbs docks
full width under the map while it is open. Not on Mass Ride or a transit trip.</p>
<p><strong>Weather.</strong> In Go and Plan, one weather line before Start names the most urgent weather on the
route while you would ride it, such as a thunderstorm, ice, heat, strong gusts or a National Weather Service alert, with
"+2" for two more, or just the temperature at the start when nothing is of note. Until it comes, the route's warnings
show any NWS alert in force along it, each with an <strong>NWS notice</strong> link, and a rain line such as "Rain
expected in about 20 min, near mile 5.0 (8.0 km)." with <strong>Forecast: Open-Meteo</strong> beside it {c("nws_api", "openmeteo")}.
Leaving now, or at a plan's start time up to 40 hours ahead (not when the plan's traffic is set to a time of week). "Weather alerts may be missing" means they could not be checked for
some or all of the route.</p>
<p>The line opens
<strong>Ride weather</strong>, which nearly fills the screen: <strong>Leaving</strong> (Now, or any half hour in the next
day); the most urgent issue and what it does to a rider; for heat, cold, wind, rain or a thunderstorm, its figure hour by
hour with the hours past its mark highlighted; when it eases ("Dry until 4:00 PM"); every other issue, each a line that
opens to one sentence on what it does; a <strong>Summary</strong> of temperature, wind chill at riding speed (at 50 °F
[10 °C] or colder), heat as WBGT (on a day reaching 70 °F [21 °C]), rain, rain in the last day, wind and, by tidal water,
the tide; <strong>Temperature by the hour</strong>, a chart from the hour you leave to the hour after you finish, with wind
chill and WBGT lines and the marks they come near; the sources; and <strong>Share image</strong>, a picture of the sheet
and its summary with no place on it but the route's own name, if it has one, and miles along the route. It gives no go or no-go verdict. Start ride never waits for this. See
<a href="/about/routing.html#weather">Weather</a> for which alerts are shown.</p>
<p id="winter"><strong>Snow and ice.</strong> On a day with possible ice or snow, the route steers round steep
descents, bridges and riders' reports, and a card before Start says so: <strong>Route adjusted for possible ice or
snow</strong>, how strongly (very light to strong) and up to three reasons, such as "Snow in the last 24
hours: 0.4 in". <strong>Full</strong>, <strong>Reduced</strong> (half as strong) or <strong>Off</strong> plans again. In Plan, if your
points are about 10 miles (16 km) or more apart in all, a popup asks before planning: <strong>Adjust the route</strong>,
<strong>Adjust less</strong> or <strong>Don't adjust</strong>. On a saved route, a fixed route, an opened GPX file, or a long route in Plan not adjusted, the card says
<strong>Possible ice or snow: route not adjusted</strong>, with Off pressed. Full or Reduced plans it again through
its own points, and Off brings back the route as loaded. Not on a shared group ride or during a ride. </p>
<p>In Ride,
a <strong>snowflake</strong> at the map's top left opens <strong>Report snow or ice</strong>: five levels, from "Some
snow or ice, easy to ride around" to "Impassable", and, near an earlier report, "No snow or ice now", which clears it.
Ride warns riders once as they come up to a reported spot.
Reports from the last week show on the map as numbered snowflakes, larger and darker the worse they are; a press says
the level and its age. In DC during a snow storm, the city's plow routes show on the map, with
their stress colors still showing: a soft gray shadow under every street DC tracks, white snowflakes scattered along a
street that is partly plowed, and dense snowflakes where plows have not started or a DDOT inspector saw snow or ice.
A neighborhood plowed as one area has a faint shade, darker the less it is plowed. While riders' reports or plow
marks are on the map, a small key in its lower corner says what they mean.
Details: <a href="/about/routing.html#ice">Ice and snow</a>.</p>

"""

RIDE = f"""<h2 id="ride">On the ride screen</h2><p>Start ride follows you with turn-by-turn cues, finds a new way if you leave the route, and keeps the map
in case you lose signal. It's built for a phone on your handlebars.</p>{fig.USE_RIDE}
<div class="table-wrap" tabindex="0" role="region" aria-label="The ride&#x27;s main thresholds">
<table>
<caption>The ride's main thresholds</caption>
<thead><tr><th scope="col">What</th><th scope="col">Value</th><th scope="col">Kind</th></tr></thead>
<tbody>
<tr><th scope="row">First good GPS fix</th><td>within 165 ft [50 m]</td><td>our default</td></tr>
<tr><th scope="row">Away from the start: asks</th><td>more than 650 ft [200 m] from the start, off the line</td><td>our default</td></tr>
<tr><th scope="row">Away from the start: closes by itself</th><td>650 ft [200 m] on; 0.5 mi [800 m] where you may be on the bus, train or ferry</td><td>our default</td></tr>
<tr><th scope="row">Stop reached on the way past</th><td>within about 165 ft [50 m]</td><td>our default</td></tr>
<tr><th scope="row">Via point reached on the way past</th><td>within about 0.25 mi [400 m]</td><td>our default</td></tr>
<tr><th scope="row">Via point dropped after a wrong turn</th><td>adds more than about 5 min (asked) or 15 min (automatic)</td><td>our default</td></tr>
<tr><th scope="row">Stop out of order counts</th><td>30 s within 165 ft [50 m], off the line</td><td>our default, unmeasured</td></tr>
<tr><th scope="row">Undo after Skip, Mark done or Make next</th><td>about 8 s</td><td>our default</td></tr>
<tr><th scope="row">Map left alone goes back to you</th><td>30 s</td><td>our default</td></tr>
<tr><th scope="row">Turns said together</th><td>each within 330 ft [100 m], up to three</td><td>our default</td></tr>
<tr><th scope="row">Map kept with a ride</th><td>about 1,000 ft [300 m] each side of the route</td><td>our default</td></tr>
<tr><th scope="row">Closures checked / asked about</th><td>every minute / within 10 mi [16 km]</td><td>our default / owner's choice</td></tr>
<tr><th scope="row">Weather checked</th><td>every 5 min</td><td>our default</td></tr>
<tr><th scope="row">Wind said at once</th><td>gusts 46 mph [74 km/h], wind 31 mph [50 km/h]</td><td>NWS Wind Advisory level</td></tr>
<tr><th scope="row">No off-route words or new route</th><td>within 800 ft [250 m] of the train stop you got off at</td><td>our default, unmeasured</td></tr>
<tr><th scope="row">Pause to save battery</th><td>10 min in one place</td><td>our default</td></tr>
<tr><th scope="row">Resume offered / without asking</th><td>within 12 h / within 2 h</td><td>our default</td></tr>
</tbody>
</table>
</div>
{fig.USE_OFFROUTE}
<p>In a computer's browser, <strong>Simulate ride</strong> takes the place of Start ride: it rides the route at 12 mph
[19 km/h] in a phone-size window, walks, waits, trains and docks included, at the plan's times.
<strong>Pause</strong> (P) stops it; <strong>Next step</strong> (N) skips to the next turn, dock, train or stop. Live train times stop once you skip.
Click once for the voice. Your location isn't used and nothing is saved. The installed app starts a real
ride, as does <strong>Share live</strong>, which asks first on a computer.</p>

<ul>
<li><strong>Start ride starts at once</strong>, in Plan as in Go, with the cues set in Settings,
Riding (App voice, saying every turn, until you change them); see
<a href="/about/accessibility.html#riding">Accessibility</a>. The screen is kept on while you
ride; where the browser can't, a line says "Screen may sleep: keep it on.", with the phone's own steps behind
<strong>How</strong>. Roam shows it too. In a browser, Start ride is for rides up to 30 miles [48 km]; for a longer one, use
the Android app or download a GPX for a bike computer.</li>
<li>The round buttons down the right edge each have a word under it: <strong>Everyone</strong> (first, while other riders' dots are on the map),
<strong>Locate</strong> (Where am I?), <strong>Share live</strong> (only while the ride is shared live), <strong>Detour</strong>,
<strong>Dock</strong> on a bikeshare ride, <strong>311</strong> and <strong>More</strong>. Where the words don't fit, as with Large text on,
each becomes a pill with its word beside the icon. Where even the pills don't fit, as on a Mass Ride with Large
text on a small phone, <strong>Share live</strong> moves into More, and More lights up, until
there is room. A screen reader hears each by its full name.</li>
<li>At a movement through a rated junction rated 3 or more, the turn card has a border in that level's stress
color, and a screen reader hears the level.</li>
<li>At an unusual junction, such as a five-way or a left onto a service road, the turn card draws the
junction instead of a plain arrow. Your way is solid with its arrowhead, the other roads are dashed,
and a service road's main road is drawn where it lies: behind the turn when you cross it first, ahead
when you turn short of it. At a traffic circle the card draws the ring with your exit's number in it,
and the cue counts the exits, for example "Take the 3rd exit onto P Street NW at Dupont Circle". Only
streets are counted, not slip lanes, service lanes or paths. Ordinary crossroads keep the plain
arrow.</li>
<li>A short path across a road between two turns is said as the crossing, with a straight-on arrow:
"Cross Redland Road, then left onto Redland Road bike lane". A trail fork whose branches both lean off
(a Y) gets its own cue, such as "Bear left to stay on Rock Creek Trail", and a hairpin, such as a ramp
curling up onto a bridge, is said on the side you actually turn.</li>
<li>Turns in quick succession, each within 330 ft [100 m] of the one before, are said together early, up to
three of them: "Right onto 6th Street, then immediately bear left onto Rhode Island Avenue". The turn card
draws them as one arrow, except through a U-turn or a traffic circle (which keeps its ring) or where the turns
wind back on themselves. Each turn still gets its own "now", said once you are past the turn before.</li>
<li>At a stop, the turn card shows the stop's icon, where you gave it one, in place of the flag. A named stop's card
gives its name large, with "Stop 2." under it.</li>
<li>On a route with stops, the map draws the way to the next stop at full strength and the rest of the route
faded (our default), with the next stop's pin ringed and the later ones faded. A ride to one place looks as
before.</li>
<li><strong>To go</strong>: under the turn, a line gives the distance and time to the next stop, if
there is one, and to the end, and the clock time you should get there, in the app's language, with your phone's own 12- or 24-hour
clock when the phone is set to that language (6:42 AM or 18:42): "Next: Union Market · 1.2 mi, 8 min · 6:42 AM" ("Next: Stop 2 of 5" for a stop
with no name), in your first unit only. A screen reader hears the Next line as "Next stop: Union Market, 1.2 mi. Open stop", then "about 8
min, arriving about 6:42 AM", and To the end in both units. Where a train or bus follows the ride, it is to
the station or stop instead, such as "To Union Station".
<p>Each stop's name, and the end's, shows beside its pin on the map in Plan, Go and a shared link. In a ride
the names of the stops still ahead show, in larger letters; the end's name does not. A long name is shortened, and
where it would cover a street name the street name gives way. In Go and on a shared link, a tap on a stop's pin opens
its card to read: its name, its details and how far along the route it is, with Close only. In a ride, within about
500 feet of the next stop its details open in full under the Next line, without covering more than a third of the
screen, and stay open until that stop is reached, marked done or skipped, or another stop is made next.</p>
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
there is no Make next.</p> With Large text, To the end may
give way on a crowded screen; a screen reader still reads it. The times start from the route's own time
(<a href="/about/routing.html#route-time">How a route's time is worked out</a>), taken where it falls along
the route: a climb or a run of traffic signals still ahead counts where it is, not spread over the whole
ride. A route saved before v0.12.4 and the way back to a route you left spread the time evenly instead.
From half a mile [800 m] they shift toward your own pace against the plan for the same stretch, so a climb
taken at the pace the plan expects is not counted against you, fully by 3.1 mi [5 km], and never more than
twice as fast or as slow. A stop counts as at most 90 seconds, so a long stop doesn't slow your estimate,
and time off the route, paused or walking is left out.</li>
<li><strong>Where am I?</strong> says where you are and centers the map on you again. It also says how far the next stop and the end are and when you should
reach them: "1.2 miles to stop 2, arriving about 6:42 AM." Waiting for a train or bus, it says the line and the stop
to get off; on board, also the stops and time left ("3 stops left, about 6 minutes, arriving about 10:24 PM"). It
never says you have arrived there.
<strong>Large text</strong> (Text, in More) makes the next turn as big as it fits.</li>
<li><strong>Everyone</strong>, a two-people button above Locate, shows on a ride or in Roam whenever other
riders' dots (Share live, Group Ride or Mass Ride) are on the map. A tap fits you and every dot on the map, and keeps
doing so as they move; the button is shown pressed while the view is on. Tap it again, or Where am I?, to follow you
again. Moving the map by hand, or Detour's Show on map, ends it too (30 seconds left alone then brings the map back
to you). While the view is on, being left alone keeps it, and Where am I? is not marked as the map having stopped
following you. It ends by itself when the last dot goes or the ride ends. A screen reader hears it as See everyone
on the ride.</li>
<li><strong>Share live</strong>, in More until the ride is shared, sends a <strong>Share ride</strong> link, as Share live in Share's list does
(with no share sheet, or where the sheet fails, it copies the link and says so, or says it could not), and once it has gone makes you the ride's leader; your ride carries on. Pressing it
again in the same ride sends the same link, and hold it, right-click it or press Shift+F10 to show that link as a QR code instead (see
<a href="#suggest">ride links</a>). Following a leader's Share ride or Share live link, it passes on the link you
opened, so whoever joins follows the same leader. It is not on Ride the rest, a Roam detour, a ride opened from
someone else's link that names no leader (a Share route link, say), or once you have arrived.</li>
<li>On a Share ride or Share live link, <strong>Share live</strong> also shows how many are on the ride, the leader
included, and a screen reader hears it, such as "3 riders on the route". You are counted only once the server has
your dot, so a count that leaves you out means your location is not going out yet. Someone who only
watches, with no dot of their own, sees the dots move every 15 seconds. <strong>More</strong> then has
<strong>Riders</strong>, which opens who is where, Show me as a dot and your role, with its own Close. Roam, Plan
while watching a ride, and rides without Share live keep the riders count as a button of its own: a person icon and the number, which
a screen reader hears in words.</li>
<li><strong>Detour</strong> has five buttons, <strong>Water</strong>, <strong>Restroom</strong>, <strong>Eat</strong>,
<strong>Repair</strong> (repair stands and bike shops) and <strong>Campsite</strong>, each listing the three nearest by bike, and a
<strong>Search</strong> box for anything else. Beside the five, <strong>Go round</strong> does what the Go round button at the top
does, for when you pressed Detour at a closure's sign. What you type there, at least 3 letters, is matched against the
Eat sheet's places to eat by cuisine or name ("pizza", "coffee"), and is also sent to the place search, as Where to? does,
for any kind of place, name or address ("pharmacy", "bike shop"), with your position rounded to a grid about 0.6 mile [1 km]
across. The matches from both are measured by bike together and the three nearest are listed. A word for one of the
buttons ("bathroom", "pump", "lunch") does that button's search instead. <strong>Campsite</strong> leaves out
groups-only sites. One that needs booking or a permit, or is closed for the season, counts as 10 miles [16 km] farther (our
default). Each place it lists leads with its name, how far it is, and whether it is ahead or behind; once you
have picked a kind, its buttons give way to the kind and <strong>Change</strong>. The places are lettered A, B, C
in the list and as pins on the map while the menu is open; a row's <strong>Show on map</strong> closes the menu,
keeping the list, and shows the place with you on the map, and <strong>Where am I?</strong> or 30 seconds left alone
goes back to following you. Roam's Nearby does the same. <strong>Detour here</strong> on a place it lists re-plans the ride through it and on along the rest of the route. With a stop ahead, except on a shared or fixed route, each place it
lists has <strong>Instead of stop 2</strong> (with that stop's number) to go there in its place, and a screen reader
hears the button as Detour with "or change stop 2" at the end.</li>
<li><strong>Go round</strong> (a screen reader hears "Go round: road closed ahead") plans a way round from where you are: "Road closed. Finding a way
round."</li>
<li><strong>End MTB</strong> shows beside Go round while a mountain-bike trail is on the route ahead,
except on a fixed route. It plans the rest of the ride again off mountain-bike trails, with Easy MTB trails off:
"Finding a way off the mountain-bike trails." If you are on a trail, the way off may ride that trail or an easier or
shorter one joined to it, never a harder one. To ride the trails again, plan a new ride.</li>
<li><strong>311</strong> logs a problem where you are, for reporting later; see
<a href="#suggest">below</a>.</li>
<li><strong>More</strong> opens a column of buttons beside it, each with its word.
<strong>Text</strong> (Large text) and <strong>Share live</strong> come first, and pressing one closes the column.
<strong>Less traffic</strong> (Calmer, a car with a down arrow) and <strong>Fewer hills</strong> (Flatter, a
mountain with a down arrow) plan again from where you are, with the
way ahead first. Less traffic moves the ride's traffic slider one step toward Calmest, Fewer hills its hills slider
one step toward avoiding hills. If the new route keeps to your line, you hear "Same route: no calmer way from
here." (or "no less steep way"). Press again for the next step; at the last one you hear "Already the calmest
route." or "Already the flattest route." (On a Mass Ride, whose traffic level is set, Less traffic always says so.)
The steps last for this ride only, Plan's sliders stay as they were, and a step that finds no route, or only one
leading back to the old line, is undone. These two are hidden on a shared or fixed route and once you have arrived, and pressing one closes
the column. </li>
<li><strong>More's graphs:</strong> after those comes one bubble for each graph of the next 2 mi [3.2 km] the route can draw: <strong>Stress</strong>
and <strong>Elevation</strong>, with <strong>Flow</strong> and <strong>Corkers</strong> first on a Mass Ride. Each
turns its graph on or off and says so; More stays open, and the graphs change once it closes. While you are on the route, the graphs that are on stack at the top of the bottom panel on
one distance axis, with a strip marking turns, stops (each its icon, or its number in a disc) and busy junctions; on a shared ride they reach back to the last rider,
each rider a dot. Stress is not a graph but a thin ribbon under the turns, in the map's stress colors, with no
numbers and half steps dashed as on the map, so it fits beside Elevation. On a mountain-bike trail it takes the trail's
map color (green, blue, black or red, and brown unrated) with stones along both edges, {next_map("0.46.0", "brown for now and in the trail's blaze color from the next map update", "in the trail's blaze color, or brown with no blaze")}. An Avoid stretch keeps its
magenta, and a stretch above LTS 3 shorter than 0.1 mi [160 m] is drawn the ribbon's full height, over the lane and
trail markings, so it stands out. Along its top and
bottom edges run the map's rails: solid purple (pale violet on the dark map) for a trail, teal (cyan there) blocks for a protected bike lane and dots for a painted
one (a painted lane on an LTS 4 road is left off, as on the map). Off unless you turn them on, and kept on this device. On a short screen or with Large text
there may not be room for every graph that is on: the graphs are then drawn as slim strips, each with a mark for its
name and no height axis, and where even the turns' strip has no room the turns are drawn on the ribbon itself. Where
the slim strips still do not fit, only the first ones in More's order are drawn, or none, and a line names the rest, or, with no room for that line either, the app says "No room on this screen for: Elevation." once.
With no room for a graph beside the ribbon, the ribbon is drawn alone, and with no room even for that it is said
instead. </li>
<li><strong>More's weather and settings buttons:</strong> <strong>Weather</strong> opens <strong>Ride weather</strong> (as
before Start) for the rest of the ride from where you are; it never opens by itself during a ride. The <strong>Settings</strong> gear opens <strong>Ride settings</strong> as a popup over the map:
<strong>Colors</strong>, <strong>High contrast</strong> and <strong>Units</strong>, the same as in Settings, Display;
<strong>Topo lines</strong>, the same switch as in Layers (it says so where the server has none or there is no signal);
<strong>Say cues with</strong> and <strong>How much to say</strong> (what each level says is behind its (i)); the
safety line, About Ride mode and <strong>Done</strong>. Each change shows at once. A new Units choice does not reload
the page in a ride: the ride carries on, and the screen, the cue list and the voice switch to the new units straight
away. The rest of the app follows with one reload when you press Done on the ride summary. Done, Escape, the back
gesture, or a tap on the map around the popup closes it (being left alone does not), and the focus goes back to the gear;
while it is open, cues are still said to a screen reader. Pressing More again, or Escape, closes the column. Opening
Detour, a dock list or 311 closes it too. </li>
<li>The round <strong>compass</strong> at the map's top left, under the turn
card, turns with the map, and a press switches between north up and the map turning to your heading, the default, kept
on this device. On a day with possible ice or snow, a <strong>snowflake</strong> there reports snow or ice
(<a href="#winter">Snow and ice</a>). Until GPS knows which way you are going, which needs you moving, the map turns to the way the phone
faces, from its compass; on an iPhone, Start ride or Roam asks for motion and orientation access first.
A screen reader hears More's buttons in full, such as "Less traffic: plan again from here",
the gear as "Ride settings", and the button as "More: large text, share live, change the route, and ride settings".</li>
<li>The stops still ahead are drawn on the ride's map with their numbers and names; via
points are not.</li>
<li><strong>Away from the start.</strong> When the ride's first good GPS fix (within 165 ft [50 m]) finds you more
than 650 ft [200 m] from the route's start and off the route line, it asks, aloud too: "Not near the start. Go to
the start first, or join the route from here?" <strong>Go to the start</strong> has the focus, and Escape picks it: "Not
near the start: going there first." The start becomes stop 1, named Start, the plan's stops follow as 2, 3 and so on,
and the route after the start is ridden as planned, whether a route you picked, a file followed exactly or a group's
shared line. On the way there, once you are within 650 ft [200 m] of the start, it says "You are at the start of the
ride." and the planned route takes over from where you are, so a big start with many entrances, such as Union Station,
needs no one spot reached. If you changed the ride on the way (Calmer, Go round, a stop skipped), the changed route stays instead, with
the start as its next stop. <strong>Mark done</strong> on the start's card (press the Next line) marks the start reached where you
are: Next moves on to stop 2, and once you leave the line the new route goes on from where you are without the
start; if no way is found, it says so
and the ride goes on as with Join from here. <strong>Join
from here</strong> rides on as any ride off its line does: it plans a way onto the route ahead, and Already done? asks
about the stops behind. If you press Start ride already on the trip's first bus, train or ferry, past its first stop, it also asks "Are you on the bus?" (or the train, or the ferry), with one answer more:
<strong>I'm on the bus</strong>. It is then followed from where you are to your stop, and you are not sent back.
Go 650 ft [200 m] on without answering and the question closes by itself, or 0.5 mi [800 m] where you may be on the bus, train or ferry: it goes to the start
if you went toward it and are still away from it and off the line, otherwise it joins from where you are. You are never put on a bus
without that answer: come within 650 ft [200 m] of the start or that first stop, or half the way back to it if that is nearer, and the
question closes as if you were not on it; the bus is then followed as you board. Nothing is asked at the start or
on the line part way along, on a resumed ride, after Undo, on Ride the rest or
on a Roam detour. A trip that begins with a walk to a dock or a stop, and Walk, ask only "Are you on the bus?" (train, ferry), where you
may be: <strong>I'm on the bus</strong> or <strong>No</strong>, which goes on as planned.</li>
<li><strong>Already done?</strong> If the ride finds you already past one of its stops, as when you
start again part way along or resume a ride, it lists the route's stops with the ones behind you checked ("Checked stops
are skipped."). <strong>Continue</strong> rides the rest. Uncheck a stop and the ride plans
a way back to it; check one ahead to skip it. Escape is Continue with the checks as they are. It is not asked after Keep riding
on the ride summary, on a Bikeshare or transit leg, or on a ride resumed within 2 hours of the app being put away.</li>
<li><strong>Resume your ride?</strong> Start ride keeps the ride's route and stops on this device only, never on the
server: no track, only what was planned and, once the app is put away mid-ride, the ride's distance, time and climb so far. Each new plan during the ride replaces it, and End ride
removes it. If the app closes during a ride, opening it again within 12 hours of the route's last change asks, for example,
"Resume your ride to Union Station?": <strong>Resume ride</strong> which starts the ride again from where you are, or <strong>Not now</strong>, which
forgets it; Escape only puts the question off until the app next opens. Back within 2 hours of switching away or
turning the screen off, as for lunch, Resume ride carries on without asking which stops are done, and keeps the ride's
distance, time and climb. A resumed ride rejoins the shared ride it
was on, followed or led, so dots and alerts carry on; a leader leads again only while the link and its key are the
same. Opening the app from a leader's link skips the question and joins that ride. Roam and a Roam detour cannot be resumed.
Ride the rest and Bikeshare, transit, Walk and Run trips resume whole, walks to the start or from the end included:
on a train or the walk after it, the trip carries on from there. On a train trip, from the wait for the train until an
hour after it is due at your stop (our default, unmeasured), opening the app again carries on without asking (not once you have arrived), also in a
browser that paused the ride out of sight; in a browser reopened this way the voice starts with your first tap.</li>
<li><strong>Walks and transit.</strong> On a Walk, Run, Bikeshare or transit trip, walks and runs are said turn by turn, as rides
are, and are never "off route". On a train or bus the screen lists the stops ahead and says "Next stop: Union Station.
Get off there." as you leave the stop before yours (on a bus, to press the stop button), with one long buzz, then "Get off here",
which stays on the card until you are off.
Where you change trains it names the next one: "Next stop: Metro Center. Change to the Red Line there." It also shows how many stops are left, the minutes to yours and each stop's clock time,
counted from the stop where the app first sees you on board, and, with more of the trip after the train or bus,
"Trip ends about 10:32 PM". The map draws the train or bus in its line's color (a Metro line's or MARC's Penn Line's
own, otherwise the map's transit color), along the line's track where the timetable has one and straight from stop to
stop otherwise, as for a bus, with a dot at each stop ahead and a larger filled one at yours. Trains and buses before
the bike ride, as on walk, Metro, then Bikeshare, are followed the same way; at the dock it says to take a
classic bike or an e-bike, as planned. While you wait for it or
ride it, no "GPS is weak" notes are given. With no location for
a while, underground, it goes by the live next trains at your station (it takes you to be on the first one after you have
had time to reach the platform) and, where the phone has a signal in the tunnel, at your stop too; else by the timetable,
and it says so. If you could be on the train after that one instead, "Get off at" your stop stays first on the card until that
train is due there too, and is said once more then. If you seem to have missed
your stop, it says so once and what you can do. Off the train with your own bike, it
says the way out, by the elevator, and about how long that takes. On Walk the button reads Start walk, and on Run, Start run.
A Bikeshare + transit option that takes no bike (a walk, the train, a walk) is followed as Walk + transit is, and its
button reads Start walk too. Start pressed at the station or stop, another
entrance, or GPS lost near a station (once there was time to walk in) counts as reaching it. Reaching the station does not end the ride: the train, and any walk, are followed next,
and once you are off the train the ride after it starts by itself (<strong>Ride the rest</strong> is pressed for you;
its button shows if the app could not plan it, for another try). It starts once GPS shows you are off, so after an underground station once GPS is back.
Off a bus or ferry, a wait at a light near your stop can look the same as getting off. So the card keeps "Get off here" first, with the
next ride's first turn under it. That ride starts, and its turns are said, as you move away at a rider's pace; "Get off here" goes once you are 130 ft [40 m]
along its route or 500 ft [150 m] from the stop, after about 2 minutes in one place, or a minute on where that ride is over or begins with a walk (our defaults,
unmeasured). Where the station, dock or destination is within 250 ft [75 m] of the stop, what comes next starts as the bus slows to a walk there.
With no GPS for about 5 minutes after a train, the button shows: press Ride the rest. A plan that
failed for lack of signal is tried again as the signal returns. A station has many ways out, so within 800 ft [250 m] of
the train's stop you are never told you are off the route and no new route is planned; <strong>Reroute</strong> is there if
you want one. If you leave by another side, one new route is planned as you pass that distance, without a word. Carried
past your stop, the same quiet lasts while the train runs fast and through its short stops. Open the app only at the last station and press Start
ride within 800 ft [250 m] of it, and just the last ride is planned, from there. A ride between two trains, such as Metro, a ride and
then MARC, follows the second train too. With stops, the trip is followed one leg at a time.
At each stop it says "You have reached your stop." and <strong>Start the next leg</strong> plans the rest again from where you are.</li>
<li><strong>Weather</strong> is checked once the ride knows where you are on the route, and every 5 minutes, along the rest of
the route. A new alert is said once ("Weather alert: Severe Thunderstorm Warning until 6:45 PM.", with "until" only where
the NWS gives the end time), and again only if the NWS changes its end time or severity, interrupting
for an Extreme alert or a Severe warning; rain is said when it is first forecast, when it comes within 15 minutes,
and when it turns heavy. A thunderstorm, or gusts of 46 mph [74 km/h] or wind of 31 mph [50 km/h] (the NWS
Wind Advisory level {c("nws_api")}), forecast where you will be is said at once ("Thunderstorm in about 30 min, near mile 9.0
(14.5 km). Find shelter."), and again when it comes within 15 minutes. They stay in the bottom panel until you press the big <strong>Dismiss</strong> button (an X) beside them; an alert you have not dismissed, or rain
coming within 15 minutes or turning heavy, brings them back.</li>
<li><strong>Sudden closures</strong>, such as police activity or a crash, are watched on a bike ride: each minute
(our default) the ride asks whether the closures in force changed, and only then checks the rest of the route. A new
closure within 10 mi [16 km] along the route (owner's choice) is said at once ("Road closed ahead, 2.1 miles:
Police activity: streets closed near 15th St &amp; P St NW") and a pop-up offers <strong>Reroute around it</strong>
(where the focus starts) or <strong>Keep going</strong>. One further away is said quietly, then asked about once it
is within 10 mi [16 km]. Escape is Keep going, and the pop-up closes as Keep going once you pass the closure or
ride about 650 ft [200 m] on. One left unanswered is said once more, about 500 ft [150 m] before it (our default, unmeasured).
Closures shown at Start ride are not asked about again; any others are. A closure at a turn, or just past one, is told with the turn, which stays on the card.</li>
<li><strong>Left alone.</strong> During a ride or Roam, if you have moved the map by hand, 30 seconds
with no touch, wheel, key or focus move and nothing open puts it back on you, following at the ride's zoom (<strong>Where am
I?</strong> does it at once). The same 30 seconds closes a map card (a stop, place, station, closure or climb), the
road info and the side menus (Detour, More, the dock, 311, Riders, Send alert), and the map then goes back to you. Kept
open: a menu you are typing or speaking in (a Detour search, Send alert while its box holds words or Speak listens) and anything asking you
something (Send alert's Send to everyone?, Already done?, a stop's name, Resume your ride?), a dialog with the focus in it, such as Ride settings or the join sheet, and a map card or side menu holding a
keyboard's or screen reader's focus (one a finger tapped still closes). The group's "Show me as a dot?" question still closes, as its No. In
accessibility mode nothing closes on its own. A map card's close button (X) is 44 px across.</li>
<li><strong>Off the route</strong>, RouteMaker plans again from where you are, and <strong>Reroute</strong>
and <strong>Keep going</strong> appear just under End ride and Go round, as big as they are. On a route you picked over the top-ranked
one (another line from the routes to choose from, or an option chosen in Go), it first looks for a way back to that route ahead and
shows (and, by your voice setting, says) "New route found. It rejoins your
route ahead."; only with no way back does it plan again to the end. </li>
<li><strong>What a new route keeps.</strong> Whenever the ride plans again (off the route,
Reroute, Go round, Less traffic, Fewer hills or a Detour), it keeps every stop and every via point still ahead, except the next one if you came within about
165 ft [50 m] of a stop, or about a quarter mile [400 m] of a via point (our default), and rode on: that counts as
reached, so you are never sent back to touch it. The route's own way to it has to be that short too, on the route,
or for a via point off it too, so a cafe across a creek that the route reaches later by a bridge is
kept. Each via point is sent
where your planned route passed it, so the new route keeps the trail you planned even with a road right beside it. If the next point ahead is a via point and reaching it would take more than about 5 minutes longer than the
planned route would have from where you are, on a re-route you asked for (Road closed or Reroute) or for a loop's
own shape point, or more than about 15 minutes on one the ride makes by itself after you leave the line (our
defaults), it is left out too, so a via point you placed to make the ride longer stays after a wrong turn and the ride shows (and,
by your voice setting, says) "Skipping via point. New route found." Only that one via point is ever left out this
way, never a later one or a stop, and not on a Detour, Less traffic, Fewer hills or when you start again part
way. <strong>Keep going</strong>
stops that until you are back on it, and shows the way back instead. </li>
<li><strong>Fixed route and weak GPS.</strong> On a fixed saved route, or a GPX file followed exactly, the ride never plans
again on its own: off the line it says and shows the way back to it, again every 650 ft [200 m] or so (our default, unmeasured), and
<strong>Reroute</strong> still plans again when you tap it. Ride any route backwards and it says "Wrong way on this
route." If the GPS is rough or stops while you are moving, it says "GPS is weak: turn cues paused." once, then lists
the turns from the last good place. Far from the line on rough GPS, it never plans again by itself, and shows Reroute.</li>
<li><strong>Legs drawn by hand</strong> have no directions: follow the line on the map.</li>
<li><strong>Steep downhills</strong> are said once ahead on a bike ride, "In 500 feet, steep downhill.", where the
route drops 10% or more over about 400 ft [120 m] (owner's choice). Not with Quiet, on long named trails, or in
fallback mode; routes over about 40 mi [60 km] can miss some.</li>
<li><strong>Hazards riders marked</strong> are said ahead on a Mass Ride.</li>
<li><strong>Stops out of order:</strong> stay about 30 seconds at a later stop and it counts; the rest go in the
quickest order. It counts within 165 ft [50 m] of the stop and off the route's line only (our default, unmeasured):
not riding past it, a rest on the line (an interval's rest, a red light), or a stop on the next 0.3 mi [500 m] of the
line. The route is planned again from there at once, the stops you jumped kept and the end kept last (not on Mass
Ride).</li>
<li><strong>A link opened during a ride</strong> asks "Leave your ride to open this link?" first; yes ends the
ride and opens the link. A link to a spot only moves the map.</li>
<li><strong>No signal:</strong> at Start ride, the map within about 1,000 ft [300 m] either side of the
route is kept on your device, so dead spots still show the stress lines. Its tiles are cleared by
another route's ride or after a day; the closed sites and places to eat near it stay. Only map data is kept, never
where you were. If none of it could be kept, a line in the panel at
the bottom of the screen says "Map not saved offline: it needs a signal." (shown, not said); the route line and the cues work
without it. Off the route with no signal to plan again, the ride says where the planned route is ("No connection: the
planned route is still shown. The planned route is 400 feet to the northeast.") and draws a dashed line from you to
its nearest point ahead (anywhere on it, until you first join it), as it does after Keep going and on a fixed route. The
roads within about a mile [1.6 km] of the route are fetched at Start ride too and kept for the ride only, so with no
signal, or our server down, the phone finds a rough way back with its turns ("Fallback mode: a rough way back to
your route."); it is planned again properly once the planner answers. After Go round, that way keeps off the road you marked
closed. If there is none, the ride says "No way round found." and asks again once the planner answers, if the closed road is
still ahead. The rough way back is drawn stretch by stretch
in each one's stress color, so a calm path stays calm up to a busy crossing, and a sidewalk ridden as one is drawn as gray concrete, as on a planned route. A map downloaded in
<strong>Fallback map</strong> (Settings, Riding) does the same beyond that mile.</li>
<li><strong>Pauses to save battery:</strong> a ride pauses after 10 minutes staying in one place once you
have arrived, and Roam after 10 minutes without moving; in a browser, either also pauses after 10 minutes out of
sight (a train trip then carries on when you look again). A pause stops the map and the cues following you and lets the screen sleep. After a stay, your location is
checked every 30 seconds instead; in the Android app, riding off more than about 100 ft [30 m] carries on by itself.
Otherwise <strong>Resume</strong> carries on.</li>
<li><strong>Back gesture:</strong> swiping back during a ride does nothing, so a glove or a bump
can't leave the ride.</li>
<li><strong>Screenshots in the beta</strong> show your GPS position in small print at the bottom left, so
a problem report says where it was taken. It is worked out on your phone and sent nowhere, but a
screenshot you post shows that spot.</li>
<li><strong>Bikeshare rides</strong> show about how long you have been undocked (Resume and Keep riding
keep it), and <strong>Ride to
the nearest dock</strong> finds the closest dock with room, or the one that adds least to the ride.
Stopping by a dock for a while marks the bike as docked; <strong>Restart the time</strong> starts the
count again. At the last dock the button stays until you have walked about
300 ft [90 m] away, for a dock found full. Where the bikeshare has live counts (Capital Bikeshare, Citi Bike, Bluebikes, Indego, POGOH, Reddy, Wolf Ride), the ride
also checks the planned docks about once a minute, and as you set off and near each dock. Elsewhere, press
<strong>Dock not working</strong> if there is no bike or no space. On the walk to the first
dock, the card shows how many bikes of your kind are left; if it runs out of your kind of bike, the trip is planned again from a dock that has one. On the way to the
last dock, if it fills up, the ride ends at the dock with room nearest to that one instead and the walk on starts from there.
Each is said and shown once.
Near the first dock, the top card has a button for the bikeshare's app, <strong>Dock not working</strong> (finds another dock with a bike) and
<strong>Got the bike</strong> (starts the turns; optional). The last dock has the first two.</li>
<li><strong>Waiting for a train or bus</strong>, the turn card becomes a short boarding card. First come the
trains or buses that will do, one row per end station, each line as a badge in its own color (Metro's lines and
MARC's Penn Line) before the station's name: Orange and Silver badges, then New Carrollton, on one row, and Blue
and Silver, then Downtown Largo, on the next. Below them are the
rows <strong>From</strong> (the bus's or ferry's stop), <strong>Get off</strong> (your stop), <strong>Next train</strong> or <strong>Next bus</strong> (its time and
the minutes to it, such as "6:27 pm, in 12 min", or how often it runs, such as "every 5 min") and <strong>After
that</strong> (the one after, in case you miss it). On a bus that takes the bike, a <strong>Bike</strong> row reads
"Front rack", and after a share bike the card first says where to dock it. A screen reader hears each line's full
name and "toward" before its end station. The ride also shows where the next one is and when it is
due. Times say whether they are live or scheduled. A timed departure is said again 5 and 2 minutes before it
leaves, and two minutes after its time (our default, unmeasured), if you still seem to be waiting, the ride says it
may have left and when the next one is. After a change of train or bus the card shows the next one to board, said
once as you get off.</li>
<li><strong>End ride</strong> is slid to the end ("Slide to end ››"); a tap on it says how. Once you arrive, the
turn card reads "Arrived:" and the place, and End ride becomes a filled <strong>Done</strong>. At a station
with a train still to follow, or a stop with a next leg, End ride stays a slide until the whole trip is done, its last walk or ride too, and no bike rack is offered there. When the route
ends at a bike rack with others within 1,000 ft [305 m], the card also says "Rack full? Next one:" with how far and
which way from you; <strong>Show on map</strong> pins that rack, then <strong>Next rack</strong> pins the one after,
nearest first, and back to the first after the last. End ride or Done shows the ride
summary, which leads with where, how far and how long, with the elevation chart and the stress under
<strong>Details</strong>; <strong>Keep riding</strong> picks the ride back up,
keeping the figures recorded so far. Signed in, the summary offers <strong>Save to Favorites</strong> for the ride's destination, unless it is Home or already saved.
Two lines under the figures help us learn from the ride. <strong>Anything feel different from its rating?</strong>
lists up to 6 streets you rode, longest first, each at least 0.1 mi [160 m] (our defaults, not measured), with its
level, and opens the short suggestion form on the one you pick. If you pressed Go round, "You marked a road closed."
comes with <strong>Send for review</strong>, which sends each road as a Closed report for a reviewer to confirm.
Only the road and the day are sent, and nothing leaves your phone until you press a button. See <a href="/about/routing.html#riding">While you
ride</a>.</li>
</ul>

"""

# Beside the wilderness areas' line. A quoted text in an f-string of the same quotes needs Python 3.12; CI has 3.11.
WILDERNESS_ROUTES = next_map("0.50.0", "\nUntil the next map update, a route can still use a trail inside one.", "")

MAP_LAYERS = f"""<h2 id="layers">Layers and the road panel</h2>
<p>Under <strong>Show on the map</strong>, pick your ride type, Simple, Trails, Training or Sightseeing.
<strong>Choose layers</strong> has every switch, each with its own key. Press and hold a road (or right-click it) to see why it got its stress
level.</p>
{fig.USE_LAYERS}<h3>Show on the map</h3>
<ul>
<li><strong>Your ride type</strong>: the <a href="/about/trails.html#layers">layers it starts with</a>, or your own.</li>
<li><strong>Simple</strong>: traffic stress alone.</li>
<li><strong>Trails</strong>: traffic stress, water, mountain-bike trails and topo lines.</li>
<li><strong>Training</strong>: traffic stress, water, climbs and interval stretches.</li>
<li><strong>Sightseeing</strong>: traffic stress, water, stations and places to see.</li>
<li><strong>My layers</strong>: change any switch and your own mix is kept here, on this device.</li>
</ul>
<p>In Plan, <strong>Save layer settings</strong> has <strong>Use for</strong> your ride type: these layers then come on
each time you pick it; <strong>Reset</strong> undoes that. It can also keep My layers under a name, up to 10;
<strong>Edit saved layers</strong> renames or deletes them. Go uses them too. Signed in, they are on every device you sign in on. A layer's own
settings, such as which climbs show, stay as you set them. The Mass Ride map has its switches alone.</p>
<h3>The map key</h3>
<p>In Go, Layers has a short <strong>Map key</strong> in plain words: the stress levels, from "Calm:
comfortable for everyone" to "Best avoided". From zoom 15 the right half of a level's swatch is its half step. Under
them, to read and not to tap, are an off-road path, a protected and a painted bike lane, and a Metro
station's dot, colored by its line. Tap a level
in the key to fade it on the map so the rest stand out; tap it again or <strong>Show all</strong> to bring it back.
In Plan, stress, surface and bike facilities are separate filters, each with its own <strong>Show all</strong>.
Hold a row (or Ctrl-click it) to show only that one. The mountain-bike trails' key in Layers works the same way.
It resets on reload or when a ride starts. Zoom levels below are the map's own: zoom 12 shows a whole town,
zoom 17 a couple of blocks.</p>

<h3>The layers</h3>
<ul>
<li><strong>Traffic stress</strong>: the stress map, Show bike lanes on high-stress roads, the
junction markers (a junction our raters rated, or our trained model estimated, is a small dot in its level's color, which opens a card of its movements; see
<a href="/about/stress.html#junctions">Junction warnings</a>) and the route's hazard marks. The levels: <a href="/about/stress.html">Stress
ratings</a>. Bike facilities are lines along both sides of the stress line: solid for a paved
path, blocks for a protected lane and dots for a painted lane. Sharrows count as no facility.
These edges start at zoom 13.5. Farther out, main paths are solid violet, protected lanes thinner solid blue-green,
and the rest thin. High contrast shows the edges at every zoom.
Zoomed out, a protected lane in the roadway shows with its street. At zoom 11 and further out, the stress map draws the long trails, such as
the Capital Crescent, the Metropolitan Branch Trail and the W&amp;OD, and roads closed to cars at set
times. {next_map("0.57.0", "They show", "The longest trails show")} from zoom 7, drawn above the main roads; further out, only the national bike routes do
(the East Coast Greenway and the US Bicycle Routes). {next_map("0.57.0", "The busiest bike corridors and long calm streets show there too", "At zoom 10 and 11 the busiest bike corridors and long calm streets show too")}, the long trails are named from zoom 10,
and the well-known corridors at zoom 10 and 11. In the country, long calm roads show from zoom 10
and the rest, fire roads too, from zoom 11. Further out than zoom 10, {next_map("0.57.0", "only named trails, the busiest corridors and roads closed to cars at set times are drawn", "only longer trails are drawn: 3 mi [5 km] at zoom 9, 6 mi [10 km] at zoom 8, 10 mi [16 km] at zoom 7")}. A busier bikeshare street that is not a path, a protected lane,
a named corridor or a road closed to cars at set times waits for zoom 12, so the opening view stays clear.{next_map("0.57.0", "", " Around DC, zoom 10 and 11 favor streets many commuters would ride.")} From zoom 12 all other paths and roads join them, with busy roads drawn faint until zoom 14 (one with its bike way mapped beside it waits for zoom 15 and stays faint).
In a city the map builds up as a road map does for cars. Off-road paths, protected lanes, the busier
<a href="/about/stress.html#popular">popular bike corridors</a> and long calm streets come first, at zoom 12.
Painted lanes and the other corridors follow at zoom 13. Every other street and busy road waits for
zoom 14 (most sidewalks show only on a route that rides them, but one that carries a trail's name, such as Key
Bridge's, is drawn), and the base map still shows the streets until then.
The network also joins up. At zoom 10 and 11 the calmest streets between the
trails, and the minor trails that join them, show with the long trails{next_map("0.54.0", "", " (a side path that reaches under a mile from them waits for zoom 12)")}, and stray bits under a mile long that
join nothing are left off at zoom 11 and below. From zoom 12 a short street or two (up to about 650 ft [200 m]) linking two bike
lanes or paths, a calm street joining a short bit of lane or path to the rest, and a single busy block (up to
about 820 ft [250 m]) in a street drawn at zoom 12 or 13 show from zoom 12, while a short bit that joins
nothing and a dead end such as a cul-de-sac wait for zoom 14. A calm dead end with no bike lane or path stays
thinner and paler until zoom 16 (not with High contrast). On- and off-ramps wait for zoom 14 everywhere
unless they have a bike lane or path or are a popular corridor.
Where lines cross, the calmer way is drawn on top.</li>
<li><strong>Steep grade marks</strong> (in the Traffic stress section): on Mass Ride, where this section is titled "Riders per minute at 6 to 8 mph (10 to 13 km/h)", and on Calm, Cargo, Tandem and E-bike, this section's key also has the route's <strong>steep grade</strong>
marks: a rounded orange square where the grade is over 5% and a red one over 8%, uphill or downhill (on E-bike,
downhill only), with a
ramp that rises left to right for uphill and falls for downhill in the direction you ride. From zoom 13 the
grade shows beside it, such as "+9%" or "-6%" (<a href="/about/routing.html#steep">Steep grades</a>).</li>
<li><strong>Water and restrooms</strong>: drinking fountains and taps (with untreated water marked),
restrooms, with the standard sign (a portable or pit toilet is a green box), and bike repair stands, from zoom 12; and bike racks, pink squares with
a U-shaped rack, from zoom 17 (a couple of blocks across); the three racks Go pins near an end you picked show at any zoom.
In DC the racks are DDOT's public bike racks, and in
Baltimore the Baltimore City Department of Transportation's (its installed racks, scooter corrals with bike racks and
its 2021 inventory of public racks), with OpenStreetMap's where the city lists none; elsewhere they are
OpenStreetMap's. OpenStreetMap's bike lockers and bike rooms are kept everywhere, even beside a city's rack. Racks within 50 ft [15 m] of each other
count as one place, with their racks added up. A rack's card says how many racks or spaces it has, whether it is
covered, that lockers may need a key, a card or a rental, and whose list it is from. Where they would crowd each other, as downtown, some wait until you zoom in. A drinking fountain
within 50 ft [15 m] of a restroom shows as part of that restroom, unless it has its own season or hours, and water
and restroom icons draw just over the route's line. Ones you couldn't just stop and use, as at schools or golf courses, are left out. The route's
list names all the water and restrooms near your route, and Repair, in Go's More, lists the nearest
stands.</li>
<li><strong>Rail stations</strong>: Metro, MARC, the other rail systems' stations from zoom 10, trolley stops from zoom 14 and bus stops from zoom 16, with closed stations struck through and elevator
outages on the station icons. A MARC station's card gives the next scheduled train each way, and names its line,
such as Penn Line. Other rail stations are diamonds and trolley stops a trolley, in their lines' colors; bus stops show a bus. Commuter bus stops are violet and show only fully zoomed in.
Tap one for its times and whether bikes may board (bus stops: with a transit ride type). Live arrivals show where the agency publishes them, marked live. Commuter rail cards, such as MARC, VRE and SEPTA Regional Rail, have a
<strong>Timetable</strong> of today's remaining trains.</li>
<li><strong>Bikeshare and e-bikes</strong>: docks, with the bikes, e-bikes and room at each, from each
system's live feed {c("cabi_gbfs")}: Capital Bikeshare, Citi Bike in New York, Bluebikes in Boston, Indego in Philadelphia, POGOH in
Pittsburgh, Reddy in Buffalo and Wolf Ride in Stony Brook. Other
cities' docks show without counts.</li>
<li><strong>Places to see</strong>: museums, gardens, viewpoints and more, as brown signs. Tap +5 to see 5
more. Tap a place for a brief description and links. Off by default.</li>
<li><strong>Campsites</strong> (off by default): hiker-biker sites and campgrounds, as tents {c("ridb")}. A tap
says if it is free, paid or needs a reservation, and its water, toilets and showers. Works offline once loaded.</li>
<li><strong>Trails and terrain</strong> (in Go and Plan, <strong>Trails, terrain and training</strong>, which adds
Interval stretches beside Climbs): trail ratings, climbs and topo lines; see
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a>.</li>
<li>In Plan, also <strong>Scenic</strong> and <strong>Potential closures</strong>, both off by default. Neither
changes the route.</li>
<li>In Go and Plan, <strong>Interval stretches</strong>, under Trails, terrain and training beside Climbs (off by
default, kept on this device), glows pink under the stress
line on stretches of 3 minutes or more at 18 mph on the flat (owner's choice; a climb slows the pace, so
it needs less ground) for an interval effort: no signal, stop or give-way sign, gate or railway crossing, no busy
road (LTS 3 or higher) crossing it, no sharp turn, and flat or uphill. Bollards and blocks are ridden through and
counted. A path or unpaved way that winds in a run of tight bends is left out (our default); a gentle curve, or a
paved road, is not. A stretch lying mostly along a longer one ridden the same way (a loop road's
sidepath) is left out, the longer kept. The pink deepens with the minutes, from pink through magenta to plum (pink to lavender on the dark map), in
five bands the key lists: 3 to 5, 5 to 8, 8 to 12, 12 to 20 and 20 or more. Arrows mark one that holds one way only. There are 184,638 stretches in all (measured on the map built January 1, 2027).
LTS 4 and Avoid roads are never one. With it on, <strong>Show intervals from</strong> picks 3, 5, 8, 12 or 20 minutes (our defaults),
kept on this device. With a mouse, resting on a stretch shows a card: its length, rise and grade, about how many
minutes, given as a rough guess with the speed it assumes (18 mph on the flat, slower up a climb; real speed
varies by rider), which way it holds, and any bollards, then its elevation profile. It changes no route.</li>
<li>In Go and Plan, <strong>Survey spots</strong> (off by default, kept on this device) marks with a sky-blue "?"
the road stretches whose rating was a close call, and stretches where the county's bike map shows a bike lane
that our map lacks, for you to check when you ride there. A tap opens its card:
<strong>When were you last here?</strong> (Today, This week, This month or Longer ago), then about what time of day,
as a range such as AM rush, 7 to 10 AM, then one to four questions about that road, such as its lanes or a bike
lane, each with Not sure. Only When must be answered, and you need to be signed in. Send keeps the answers and the
spot leaves your map; Cancel keeps nothing. The answers are evidence for the next rating of that road, never a
rating by themselves. An answer keeps the spot, the day, your answers and the time-of-day range, never the time and
not with your account. Which spots you have answered is kept on this device, so they leave your map; your account
keeps only two counts, the spots you answered and those you answered Today (your Freezing Saddles count), which Plan's Layers
shows. One answer per spot a day: a one-way code of your account and the spot, deleted within 2 days, stops a second
one. Plan's Layers also has <strong>List spots near the map's center</strong>. After a ride the summary offers
the spots you passed and have not answered, one at a time ("2 of 5"); <strong>Skip</strong> moves on
without sending. Each card maps its spot.</li>
<li>A long DDOT road-closure permit shows as a spot asking <strong>Is this road closed?</strong> ("Fully open", "Debris, no
delays", "Open, with delays" or "Fully closed"); an admin confirms a "Fully closed" before routes change.</li>
<li><strong>Closures</strong> in force now show on the map from zoom 12 even with no route (a route's own
closures show at any zoom): red where a road or path is closed, orange where a bike lane is blocked or construction can be ridden past. Signs that would
overlap join into one with a count, the most serious on top; tap it for the list, or zoom in to part them. Each leaves the map
once it ends. A violet clock and dashed line, with the day and any hour given, mark one that starts later today or tomorrow. A snowflake marks one closed only for winter; zoom in to see it. DDOT's (the District Department of Transportation's) permits and planned work by DDOT, DC Water and WSSC Water
(the Washington Suburban Sanitary Commission) {c("protrack")} show only with
Potential closures on, as a dashed line marked by a barrier on a dashed ring with a question mark. More:
<a href="/about/routing.html#closures">Closures</a>.</li>
<li><strong>Closed sites</strong>, such as military bases, secured federal compounds and the closed part of the
Patuxent Research Refuge, are shaded gray with a hatch and, zoomed in, named with "No public access". A
start, stop or end inside one goes to its nearest gate ("Restricted site. Route ends at the gate."). Gated
communities are shaded warm brown from zoom 14, and a start, stop or end inside one goes to its gate. A gated area with a shop or bike rack inside is no longer shaded, and a stop there is not
moved to its gate. Every named green place is named on
the map: big parks such as Rock Creek Park from further out, cemeteries, smaller parks and golf courses close in.</li>
<li><strong>Wilderness areas</strong> are tinted green-gray with a dashed edge and named with "No bikes". Federal law
bars bikes there, except on the few routes a national park opens, such as Old Ingraham Highway in the Everglades.{NEW_YORK_WILDERNESS}{WILDERNESS_ROUTES}</li>
<li><strong>Ferries</strong> are dashed lines, marked "No bikes" where OpenStreetMap says so. Routes use only some.
{next_map("0.54.0", "From the next map update, routes", "Routes")} may walk your bike along a dock's footpath. Tap one for its
landings, its website and, where bikes may board, <strong>Add to route</strong> (<strong>Ride here</strong> with no route
yet). Check the schedule. A route takes a ferry only where it saves at least 10 minutes and a tenth of the time by land, with
30 minutes counted for each boarding, and no crossing over 30 mi [48 km] unless you put a point on it or there is no other way
(our defaults). A seasonal ferry is left out on a day outside its season (May to October where we have no dates: our
default), unless there is no other way or a point is on it: the route then says it may not be running. Days of the week
and timetables are not checked. On a trip where one is possible, Plan shows <strong>Avoid ferries</strong>.</li>
<li><strong>Gray land</strong> has no routes.</li>
<li><strong>Ghost bikes</strong>: white bikes, close in, where cyclists were killed. An outline means the bike may be
gone. Tap for the name, a few words and any news; during a ride, only the name.</li>
<li><strong>DC's boundary stones</strong>: all 40, Virginia's too. Zoom in and tap one,
or search "SW 4 boundary stone". An outline means the stone is gone.</li>
</ul>
<h3>Finding things on the map</h3>
<ul>
<li><strong>State and county lines</strong> are always on the map, under the stress lines: a darker, wider
gray dash for a state line (the District of Columbia's too) and a lighter, thinner one for a county line
(an independent city's too, such as Alexandria or Baltimore). Other lines, such as town lines, keep the base
map's faint dash. All are kept thin, so they stay behind the stress lines. They come from
OpenStreetMap.</li>
<li>Plan's map has a <strong>Find</strong> button that opens <strong>Eat</strong>,
<strong>Water</strong> and <strong>Places to see</strong>. <strong>Eat</strong> has a search box and one sideways row
of Grocery, Crab, Coffee, Pizza, Tacos, Ice cream and Farm stands, near you; once you move the map, <strong>Search this
area</strong> looks there instead. Grocery lists the grocery stores nearest the route's start, small grocers and greengrocers
included, and the search box understands "grocery near me" and Spanish, such as "supermercado". Where a place's hours
are known, they read as "Open now · closes 10 PM", here and in the other lists of places. Each row in Eat and in the
Water, Restroom and Metro lists has <strong>Show on map</strong>; on a phone it closes the popup and keeps the
lettered pins, which stay until another sheet opens. In Eat, Water, Repair and Places to see, each row's first
button is a filled <strong>Ride here</strong>, then <strong>Show on map</strong>, which opens the place's card.</li>
<li><strong>Reach</strong>, the last of Plan's Find buttons, draws rings on the map of where you can get to in 15, 30,
45 and 60 minutes (our defaults) from the plan's points, by the plan's ride type and Ride settings (Walk and Run on foot; Bikeshare on the share bike, the classic at 8 mph
[13 km/h] or, on Bikeshare e-bike, the e-bike; the transit ride types have no rings yet). With the Traffic slider at Calm or Calmest the rings
are drawn at Low-stress, since they show where low-stress ways reach in the time, not a calm route's long detours.
Mountain Bike's rings take trails of every level, and say so; a plan keeps to yours. A point off the ride type's map
is left out, with a note. Choose <strong>From the point</strong> or <strong>To the point</strong>, and
which rings to draw; at least one stays on. With up to five points, <strong>Any of them</strong> shows where at least
one point reaches, <strong>All of them</strong> where every one does, such as a place to meet, and <strong>Side by
side</strong> a set for each, named as its marker is (Start, Stop 1, End). On a bike ride type that can go calmer, <strong>Low-stress streets</strong> adds the same
minutes on Low-stress streets only as dashed rings, so the gap shows what busy roads add. <strong>Ring by ring</strong> lists each
ring's area and the Metro stations, bike racks, places to eat and places to see inside it, and <strong>Share these
rings</strong> copies a link that opens Plan on the same rings, with a note when a point is your Home. The rings are
not stored or logged.</li>
<li><strong>Repair</strong> (in Go's More) lists the nearest repair stands and bike shops.</li>
<li>On towpaths and long trails, <strong>trail mile markers</strong> are shown on the map, in the road
panel and in Where am I?. A mile with no post is marked too.</li>
</ul>
<h3>The road panel</h3>
<ul>
<li><strong>Use this spot:</strong> <strong>Set as start</strong>, <strong>Add as stop</strong> (it asks for a name) or
<strong>Set as end</strong>.</li>
<li><strong>Next</strong>, anything that stops you: bikes not allowed (the rating then waits in Details and
sources), walk your bike, or what to watch for.</li>
<li><strong>The level and why</strong>, in one box: the level large and in the map's own color ("LTS 3, For experienced cyclists"), and under it why, in the raters' own words.</li>
<li><strong>Bike lane:</strong> protected, painted, separate or none. "None" means a source says so; "Not known" means
our sources don't say. {next_map("0.53.0", "From the next map update: None, buffers, one-side lanes, sharrows and shoulders too.", "Buffers, one-side lanes, sharrows and shoulders are named too.")}</li>
<li><strong>What the level rests on:</strong> one line per fact: lanes, speed limit and cars a day. An estimate says "estimated". {next_map("0.48.0", "From the next map update, a road nobody counted shows an estimate, marked as one.", "A road nobody counted shows an estimate, marked as one.")} Each line's (i) gives its source (and year, where the record has one).</li>
<li><strong>Hours:</strong> on a trail we know is shut at set hours, such as the Zoo Loop Trail: "Open 7 am to 5 pm".</li>
<li><strong>Bus lane</strong>, and whether bikes may use it; in DC, <strong>pavement</strong> from DDOT's survey. Neither
changes the level.</li>
<li><strong>Setting:</strong> how built up it is, such as "Suburban: about 1,600 people, 390 jobs within half a
mile" (from the 2020 Census and the Census Bureau's job counts). {next_map("0.47.0", "Outside the DC to Baltimore area the counts come with the next map update; until then the line there says just Urban or Rural.", "Where a road has no counts, the line says just Urban or Rural.")}
The band never changes the level, which reads just urban or rural here, from Census urban areas {c("census")}.</li>
<li><strong>How sure it is:</strong> "Strong evidence: 4 of 5 from records", or Some or Thin evidence, with a filled
mark for each fact from a record and a hollow one for each estimate (our defaults, unmeasured).</li>
<li><strong>Details and sources</strong> has the rest: whether bikes are allowed, shoulder, bike lane width and parking beside the lane. Paths and
trails have no facts.</li>
<li><strong>Photo:</strong> the newest Mapillary one facing along the road, where there is one {c("mapillary_api")}.</li>
<li><strong>Street View</strong> opens in a new tab; only then does Google get the spot. Also on junction cards.</li>
<li><strong>More</strong> has the rest:
<ul>
<li><strong>Add note</strong> in Plan and, signed in, <strong>Save to Favorites</strong>. Home is set from the Home sheet.</li>
<li><strong>Edit in OSM</strong> to fix OpenStreetMap, the map itself {c("osm")}.</li>
<li><strong>Suggest a change</strong> to a road's level, <strong>Suggest a junction change</strong>, or <strong>Mark a hazard</strong> on a Mass Ride.</li>
<li><strong>Log for 311</strong>.</li>
</ul></li>
</ul>

"""

SAVE = f"""<h2 id="save">Save, share and export</h2>
<p>Save &amp; load keeps your routes, shares them, sends them to a bike computer, and opens route files from
other apps. <strong>My routes</strong> lists what you have saved.</p>
{fig.USE_SAVE}
<h3>Keep</h3>
<ul>
<li><strong>Save route</strong> (signed in) puts the route in <strong>My routes</strong>, up to 200 (our default).
My routes is its own popup, opened by the <strong>My routes</strong> button in Save &amp; load: it
lists your saved routes, the routes kept on this device and, in Plan, your shared links. Each saved route's row
shows a small sketch of its line (the start a filled dot, the end a ring) and its miles, climb and
share quiet (LTS 1 or 2), such as "4.7 mi [7.6 km], 266 ft [81 m] climb, 78% quiet"; a figure not known is left
out. Each saved route has a
<strong>More</strong> button that opens its GPX, Rename, Versions and Tags (both in Plan) and Delete. A row
shows its tags, and Archived if it is. A search box finds a route by its name or tags. </li>
<li><strong>Saving in Plan:</strong> once the route is up to date, <strong>Start ride</strong> is at the top of the map, with <strong>Save
route</strong> beside it once you've picked a line, if there is more than one (on a phone, Start and Save). The GPX button on the route row downloads the file. Not
signed in, Save, in Plan and in Go, keeps the route on this device, as Keep for offline does, and says so with
<strong>Sign in to sync</strong> beside it. A route someone sent you by link can be saved the same way. Plan's Save form has an optional
<strong>Tags</strong> field (commas between tags; up to 8 a route, of up to 30 characters each), which offers the tags you
already use. Under it, <strong>Save and</strong> saves and shares the link, or sends the route to Garmin, or to Wahoo
once connected, in one press. Only Plan's Save has a <strong>Fixed route</strong> box, unticked unless you tick it (our default).
A fixed route keeps its exact line unless you press Reroute: off it, Ride shows the way back, and only a closure on
its line offers Update route. Each saved route records when it was last opened. </li>
<li><strong>When My routes is full:</strong> at 200 routes a save first deletes the route archived
longest and says which; with none archived, it asks whether to delete the route you have gone longest without opening
(counted from when it was saved, if never opened), with Cancel first. Any change to the plan brings
Update route back. </li>
<li><strong>Load route:</strong> with nothing planned yet, Plan's big button is <strong>Load route</strong>, which
opens a short list: your saved routes and the drafts an AI assistant planned for you that you
have not saved, the one opened or made most recently on top, then the routes kept on this device; one tap opens one.
A saved route's row has a small sketch, any closure, the miles, climb (↑), share quiet and the day it was last opened
or saved, plus the ride type if not Everyday, and GPX or Fixed where so.
In a list of more than six, three or more routes that start and end within a quarter mile (400 m, our default) of each
other share one row, the one opened or made last; <strong>3 more, same start and end</strong> shows the rest. Loops must
share a name too, apart from a mark such as v2 or words in brackets. A search or a tag lists every route.
Drafts an assistant made only to test the app are left out. A draft is marked "Draft, 5 days left" (each is kept a week, our default) and has a save icon and a delete icon;
Delete hides it at once, with <strong>Undo</strong> for 8 seconds. A ride on a draft you have not changed ends with
<strong>Save route</strong> on the summary card.
Once there are more than six, a search box finds a route by name, tag, ride type, distance ("20 mi" is within
10%, our default), the day ("Dec 20"), month or year it was saved or opened, "GPX", or a street or trail on it (not for a draft or a
file saved with Add GPX). A row of
tag chips (All, then each tag in use) filters the list in one tap. Each saved route has <strong>Archive</strong>, which
leaves <strong>Undo</strong> in its place for 8 seconds; <strong>Archived (n)</strong> under the list opens the archived
ones, each with <strong>Restore</strong>.</li>
<li><strong>Trips over 124 mi [200 km]</strong>, in straight lines, are planned on our server where this is switched on
and you are signed in. Only some ride types work so far: Everyday, Trailmaxxing, Group Ride, Direct, Cargo,
Tandem and Calm, without an electric motor. In Plan, set a start and an end and press <strong>Route</strong>. The start and the end must be places you
pick, your Home or a favorite, not your live location. Then there are three steps:
<ol>
<li><strong>Find ways:</strong> we look for whole ways there.</li>
<li><strong>Pick a way:</strong> compare their miles, climb and busy miles. Each has its own color on the map, with a boat on any ferry crossing.</li>
<li><strong>Plan it:</strong> it is planned stretch by stretch. You can close the page; Load route lists the trip.</li>
</ol>
<strong>Cancel trip</strong> deletes it. A finished trip is kept a week (our default): save it to keep it longer, or <strong>Delete</strong> it.</li>
<li><strong>Add GPX</strong>, in Load route, picks one or more files and asks the ride type and, in Plan,
<strong>Snap to roads</strong> (the default) or <strong>Exactly as drawn</strong>. <strong>Save</strong> lists each by
its track's name, or the file's; it is planned when opened. A RouteMaker file starts with its own ride type and settings, unless it is a loop or uses bikeshare or transit. Likely duplicates among several files are skipped, and if
they do not all fit, none is saved. One file can be opened without saving; signed out, <strong>Open GPX file</strong>
does that.</li>
<li><strong>Keep for offline</strong> (signed in; signed out, Save does it) keeps a planned route on this
device, up to 10 (our default), so it opens
from My routes without signal, in the installed app, the Android app or a browser tab. The last ride is kept too.</li>
<li>Before a route is exported or kept, RouteMaker warns if it goes through a closure.</li>
</ul>
<h3>Share</h3>
<ul>
<li><strong>Share</strong>, beside Start ride in Go and GPX in Plan, holds every way to share the route. In Go:
<strong>Send link</strong> and <strong>Share live</strong>. In Plan: <strong>Share route</strong>,
<strong>Share ride</strong>, <strong>Share live</strong>, <strong>Share as image</strong> and
<strong>Copy embed code</strong>.</li>
<li><strong>Send link</strong> and <strong>Share route</strong>: others can look the route over, change it, or ride
it their own way. <strong>Share ride</strong>: everyone rides this exact route, never re-routed, with you leading,
and each can choose to show where they are (see <a href="#suggest">ride links</a>). They open your device's share
sheet; with none, or where it fails, they copy the link and say "Link copied."; if the copy fails too, the link
shows in a box to select and copy.</li>
<li><strong>Keep shared link</strong>, under Plan's Share when signed in: 1 year after last opened (the
default), Permanently, or Until a date. Shared links are listed in My routes in Plan, where you
can turn one off. The site makes up to 500 signed-out links a day in all, and an account keeps up to 500
working links (our defaults): turn some off to share more.</li>
<li><strong>Share as image</strong> (Plan) draws the route as a picture: Square 1080 × 1080, Portrait 1080 ×
1350, Story 1080 × 1920 or Landscape 1200 × 630, with a QR code if you want one.</li>
<li><strong>Copy embed code</strong> (Plan) copies HTML that puts the route's map on your website, with the
stress, mountain-bike trail and topo layers on when you copy it. Visitors can open the route from it, with its name, stop names and notes. It lasts as long as the shared link, and each view counts
as an open. Turn the link off in My routes and the map goes within 5 minutes. Routes that start, end or stop at Home
can't be embedded.</li>
<li>A shared link shows a preview in text messages, Discord and other chat apps: the route's line
on a map of the streets, parks and water around it, with its distance and climb beside the RouteMaker
icon. Where the route starts, ends or stops near Home, the part of it inside Home's circle and any pin
there are left out, and the map stays.</li>
</ul>
<h3>Export</h3>
<ul>
<li><strong>GPX track</strong> {c("gpx11")}; <strong>FIT course</strong> and <strong>TCX course</strong>,
with turn cues {c("garmin_fit")}; <strong>PDF cue sheet</strong> and <strong>PDF handlebar strip</strong> to
print; and a <strong>cue sheet image</strong> for a phone's lock screen, with an arrow beside each turn. A dark
version suits a ride at night. When the cues don't fit on one image, a new one starts at each stop, and the
credits get a final image of their own.</li>
<li>Choose your bike computer (Any, Garmin Edge, Wahoo ELEMNT or Hammerhead Karoo) so the cues and the
course fit what it can hold. A route with more stops and warnings than the computer shows downloads in parts, a
file each, cut at a stop where one falls.</li>
<li><strong>Send to Garmin</strong> sends the course to Garmin Connect. With
<a href="#settings">Garmin connected in Settings, Account</a> it adds the course to Garmin Connect directly, under the
route's saved name (or its file name when it is not saved), and sending a saved route again updates that course
instead of adding a copy; your Garmin picks it up at its next sync {c("garmin_courses")}. Without a connection the course goes as a FIT
file, as before, and so it does if Garmin turns the course down or cannot be reached: the line under the button
gives the reason first.</li>
<li><strong>Send to Wahoo</strong> appears once you are signed in and <a href="#settings">Wahoo is connected
in Settings, Account</a>. It adds
the route to your Wahoo app as a FIT course with turn cues, fitted to a Wahoo ELEMNT, and the app sends it to
your ELEMNT {c("wahoo_api")}. Sending a saved route again updates it. If Wahoo turns it down, cannot be reached or is no longer
connected, the FIT course is saved instead, for the Wahoo app to open, and the line under the button gives the
reason first.</li>
</ul>
<h3>Open a file</h3>
<ul>
<li><strong>Open GPX…</strong> reads a file in your browser. Only its line is sent, to plan and check closures. Saving or sharing the
route uploads the file as it came, with any times or heart rate in it. Up to 20 MB and
100,000 points (our defaults). A file's points without a name, and the points added to fit a track,
become via points. Named points become stops and keep their names; a name that only says what the point is,
such as Stop 2 or Start, is dropped, and a point named Via point, as RouteMaker writes them, stays a via
point.</li>
<li>In Plan, <strong>Snap to the map's streets</strong> turns the track into a plan you can change, or
<strong>Follow the file exactly</strong> rides it as drawn, for a road closed for an event. Load route's <strong>Snap to roads</strong> and <strong>Exactly as drawn</strong> are the same choice, made as it is added.
Except with Follow the file exactly, which keeps them, a file that goes round a street corner on its crosswalks is
put back on the road at that corner, so a plain corner is not drawn as a road crossing.</li>
<li><strong>Busiest stretches</strong> (Plan, on a route that follows the opened file): up to three stretches of
LTS 3 or busier by our ratings, worst first, where busier and longer counts more (each half level up doubles a
mile's weight; busy sections within a tenth of a mile [160 m] are one stretch). Each line gives the street, its
length and its level at worst; press it to show the stretch and its calmer way on the map. Under it, a calmer
way round, planned on your ride type at the calmest traffic setting between points about 500 ft [150 m] outside
the stretch, drawn dashed green, with how much longer it is. None is offered where nothing nearby is calmer, or
where it would be more than twice as long as the stretch plus a mile [1.6 km]. <strong>Use this way</strong> (owner's choice) puts it into the route and plans it at once, and a download is then the route with it; Undo takes
it out, then press Update route. All these numbers are our defaults, not measured.</li>
</ul>

"""

SETTINGS = f"""<h2 id="settings">Settings and your account</h2>
<p>Settings is where you choose how routes ride, how the app looks and speaks, and your account. Sign in to
keep your settings and routes on every device.</p>
{fig.USE_SETTINGS}<ul>
<li><strong>My Go:</strong> <strong>Home</strong> (once set, one line with <strong>Change</strong>) and
<strong>Primary Go method</strong>, the ride type Go opens in (Bikeshare or Bikeshare + transit among them).
Both are kept with your account when you are signed in, otherwise on
this device. The app opens in Go on a phone and in Plan on a computer, a shared route
included; a tab keeps the view it was last in, and pressing Go or Plan counts for that tab only. Without a place in
the link, the map opens near where you last were, rounded to about 0.6 mi [1 km] and kept on this device only,
never sent; the first time, or with site data blocked, it opens on DC.</li>
<li><strong>Riding</strong> and <strong>Display:</strong> cues, large text, rider and bike weight, high
contrast and the rest, on <a href="/about/accessibility.html">Accessibility</a>.</li>
<li><strong>Language</strong> (Display): <strong>Phone default</strong>, the default, or one of 27 languages, each named in its own words:
English, Spanish (Español), and Amharic, Arabic, Bengali, Cantonese, Farsi, French, Gujarati, Haitian Creole, Hindi, Indonesian,
Italian, Japanese, Korean, Mandarin, Nepali, Pashto, Polish, Portuguese, Russian, Tagalog, Thai, Tigrinya, Turkish, Urdu and
Vietnamese. Kept on this device.
With Phone default, a phone set to any of them opens Go and Ride in that language, drafts included; a language you
choose here wins. Dates and times, such as when a route was saved, follow the app's language.
Every language but English is a first draft, waiting for a native speaker's check. Arabic, Farsi, Pashto and Urdu are
written right to left, and the page turns round for them.</li>
<li><strong>Phone emoji on map signs</strong> (Display): off, note and stop signs show the app's Noto pictures
(our default); on, your phone's own emoji. Kept on this device.</li>
<li><strong>Units</strong> (Display): <strong>Miles and feet</strong>, the default, or <strong>Kilometers and
meters</strong>. With kilometers, distances, heights and speeds show metric first with US units in brackets, such
as "7.6 km (4.7 mi)" (Ride's Next and To the end show your first unit only), and the voice and screen readers say meters and kilometers. The target distance is then typed in kilometers, and the
cue sheet, lock screen, charts, contour labels and run pace follow. Kept on this device, and with your account when you
are signed in; changing it reloads the app, as Language does. In a ride's settings it switches at once
instead and the ride carries on; the reload waits until you press Done on the ride summary.</li>
<li><strong>Spanish</strong> covers the whole app. It changes the app's words and the voice (Spanish cues are said
in US Spanish). The route's own sentences come in Spanish too, in Go and Plan: the <strong>Directions</strong>, hazard
and work-zone lines, steep grades, climbs, Calm walk-your-bike lines and Avoid-rated junction
notices. Street, trail and place names and agency notices stay as
written, and miles stay first. Go, Ride, Roam, Settings, the place search, Plan and the route's summary (the elevation chart and
its key, stress figures, junction lists and the directions' controls), Suggest, My routes and shared links are in
Spanish. The road and junction cards, closures, error messages and cue
sheets are in Spanish too, as are ride type names and descriptions. The reasons raters wrote for a road's level and
these guides are still in English. Choosing a different language reloads the page.</li>
<li><strong>The other 25 languages</strong> cover Go, Ride, Roam and Settings; Plan stays in English. The route's
own sentences from the server, such as the Directions and the hazard, work zone and steep grade lines, come in the
language too. Where the phone has no voice for the language (Amharic or Tigrinya on many phones), the cues are shown
in the language and spoken in English. Spot a wrong word? The note under the language picker links to our Discord.</li>
<li><strong>Install RouteMaker</strong> adds it to your home screen when the browser offers it. When a
new version is ready, a line says so with Reload; it never interrupts a ride.</li>
<li><strong>When something is down,</strong> a line at the top of Go and Plan says so, such as "Updating. Back in a
few minutes." or "Route planning is down right now." It is checked when the app opens or comes back to the front, or a
plan fails, and every minute while it shows (our default). It is not shown while you are offline. When the
planner is busy, a long trip planned in Plan waits its turn behind short ones: Plan says "Busy; long trips wait their
turn." and keeps asking for up to 3 minutes (our default, unmeasured) before it says it could not plan. Go's plans,
ridden right away, never wait their turn.</li>
<li><strong>About</strong> also says how old the data is, such as "Map data from Nov 10, 2026. Places and racks from
Oct 9, 2026." The places, water, food and mapped racks are refreshed after each map rebuild and reach the app with its
next update; the date is the oldest of them.</li>
<li><strong>Send feedback</strong> (under About, and in the Beta note): say what happened, in 3 to 2,000 characters,
with no account needed. It is posted to the RouteMaker team's Discord forum with the app version, browser, ride type, language, Go or
Plan, and web or Android app ("Sent with the app version, browser and ride type. Never where you are."); RouteMaker's server keeps no copy: the words pass through for the length of the request only {c("rm_feedback")}.</li>
<li><strong>Account:</strong> <strong>Sign in</strong> keeps My Go, starred ride types and
saved routes with your account. It opens a choice of Discord, Google or Apple, each where it is set up (in the
Android app, Discord only); with Discord alone the button reads <strong>Sign in with Discord</strong>. From Google
or Apple RouteMaker keeps only a keyed account number: no name, e-mail or token. Where there is a choice,
<strong>Sign-in methods</strong> links more of them to the same account, or unlinks one; an account always
keeps at least one. <strong>Sign out</strong> ends this session, and <strong>Sign out
everywhere</strong> ends every session of your account, this one too, and disconnects your AI assistant apps,
after asking once. <strong>Delete account</strong> says what is deleted and what is kept,
and asks once.</li>
<li><strong>Account &gt; AI assistants</strong> lists the assistant apps you connected, each with
Disconnect, and links to <a href="/about/assistants.html">AI assistants</a> for how to connect one.</li>
<li><strong>Garmin</strong> (signed in, where offered): <strong>Connect Garmin</strong> takes
you to Garmin's page to allow it and brings you back to Settings, which says whether it worked. RouteMaker only
sends the courses you choose and reads nothing from Garmin but your account number. It keeps Garmin's sign-in
token, encrypted on the server (AES-GCM, bound to your account), that number, which course each saved route was sent as, and when you connected and last sent
one. <strong>Disconnect</strong> asks first, and Send to Garmin then goes back to
the file. More: the <a href="/privacy">privacy page</a>.</li>
<li><strong>Wahoo</strong> (signed in, where offered): <strong>Connect Wahoo</strong> works as Connect Garmin
does, through Wahoo's page. RouteMaker only sends the routes you choose and reads nothing from Wahoo but your
account number. It keeps Wahoo's sign-in token, encrypted as Garmin's is (AES-GCM) {c("wahoo_api")}, that number, which routes it sent, and when you
connected and last sent one. <strong>Disconnect</strong> asks first, and the routes already sent stay in your
Wahoo app. Deleting your account also removes from Wahoo up to 100 routes sent through your current
connection; any it cannot reach stay in the Wahoo app.</li>
</ul>

"""

SUGGEST = f"""<h2 id="suggest">Reports and ride links</h2>
<p><strong>Reports</strong> keeps a list of street problems to report to the city's 311 service, and lets you
suggest a fix to the map. Ride links let a group see each other on the map; what they share is locked so
only the group can read it.</p>
{fig.USE_RIDELINK}<h3>Suggest a change</h3>
<ul>
<li>Press and hold a road (or right-click it), then <strong>More</strong> and what to suggest: a road's
traffic stress, a junction, or a hazard on a Mass Ride. <strong>The road at the map's center</strong>
in Reports does the same without the map.</li>
<li>Nothing changes until an admin reviews it. Admins work through suggestions, closures and hazards in
<strong>Review</strong>, beside Go and Plan.</li>
</ul>
<h3>311</h3>
<ul>
<li>During a ride, the <strong>311</strong> button shows all six problems at once: Pothole, Downed tree,
Vehicle parked in a bike lane, Roadway or bikeway obstructed, Streetlight out and Something else. One tap
logs it where you are, with no note to type. In Plan, right-click or long-press a road, then <strong>More</strong> and
<strong>Log for 311</strong>.</li>
<li>The log is a checklist in Reports, grouped by the 311 website for each place (DC 311 {c("dc311")},
Montgomery County, Prince George's County, Baltimore and others). Report each one there, then check it
off. Each entry says when it was logged, and once checked off, when it was reported. The log is kept with your account.</li>
{fig.USE_311}
<li>An entry left unchecked for 30 days (our default) moves to <strong>Archived</strong> by itself, marked not
reported. It is kept there, and checking it off there still records it as reported.</li>
<li>When you end a ride with problems still to report, the ride summary says how many and that Reports is
at the top of Go's Settings and on Plan's bottom bar, with an <strong>Open Reports</strong> button.</li>
</ul>
<h3>Group Ride and Mass Ride links</h3>
<ul>
<li><strong>Share live</strong>, a choice of <strong>Share</strong> (beside Start ride in Go and GPX in Plan), opens your phone's
share sheet with a link to the route. Once you send it, your ride starts and you are its leader. No account is needed, to lead or to follow. Where
there is no share sheet (some computer browsers, such as Firefox), or where the share sheet fails to open, it copies the link and
starts the ride all the same, with you leading, and the ride screen says &quot;Live link copied. Paste it to your riders: they follow you once they open it.&quot; If the route isn't ready, or neither the share nor the copy works, it says so beside the button and
nothing starts. Closing the share sheet without sending isn't a failure: nothing is copied, nothing starts and
nothing is said (in the Android app, backing out still counts as sent; see below). Share live and Share ride
send the link on its own, without the route's GPX file. On a phone, when the link starts a rider's ride, the
screen that opens offers Download GPX; anyone who opens the link can also save the route as GPX from Save. <strong>Share ride</strong> makes you the leader too; sharing the same route again, without
leaving the page, keeps you the leader of both links. A ride you lead ends when your ride ends: the next ride on the
same route shares nothing until you press Share ride or Broadcast again, which makes a new link. Undo after End ride
keeps leading the same ride.</li>
<li><strong>By QR code</strong>: hold it, right-click it or press Shift+F10 (in Share's list, on the ride screen or in Roam), and its link shows
as a big QR code, "Scan to follow", for riders nearby to scan with their phone's camera. Held beside Start, it
also has <strong>Start ride</strong>. It is the same link the share sheet sends: each press or hold during a
ride gives the same link.</li>
<li>Riders following a leader's Share ride or Share live link can pass it on: their Share live, or its QR code, sends the
link they opened, so everyone who joins follows the same leader.</li>
<li>Everyone who opens the same link is on the same ride, and sees the others as dots, with no names.</li>
<li>Opening a Share ride or Share live link <strong>follows the leader</strong>: the map moves with the
leader's dot, which has a wide ring round it. You see it at once, before you answer whether to show
yourself. On a phone, a link with its leader goes straight into Ride mode, or Roam for a link shared live from Roam, with the
leader's dot on the map from the start, and says "Following the leader live. If you hear no
directions, tap the screen once." (a phone may keep the voice quiet until the first tap). It doesn't start over
a ride already going; a kept ride's question about resuming is skipped and the link joins. On a computer the link opens so you can watch the
leader, and a link opened in Plan follows the leader too, so someone at home can watch the ride.</li>
<li>On a phone, once a leader's link has started your ride, one screen offers the shared route and asks
whether to <strong>show me as a dot</strong> (below). The route's name, distance and time come first, with
<strong>Download GPX</strong>, and <strong>Send to Garmin</strong> or <strong>Send to Wahoo</strong> where that
account is connected; the question sits under them, and Yes or No closes the whole screen (Close, Escape or a tap
outside count as No). The first route button has the focus, not Close. If you have already answered the question for
this ride, the route comes alone, with <strong>Just ride</strong> to close it. It is shown once for each ride you
join, never to the leader. What it sends is not checked for closures: those are the leader's to weigh.</li>
<li>Only the leader is asked about closures on the route. Riders following a leader's Share ride or Share live link are
not asked, on opening it or on Start ride.</li>
<li>While the leader rides with the app open, their phone sends the route it is riding (dashed, so a
re-route shows) and the path it has taken so far (solid), about every 2 minutes and whenever the route
changes, so someone who opens the link late sees where the ride has been. When the leader's route leaves yours, your ride says
"The leader changed route. It is on the map.", and your own directions stay as they were. The start of the path is left
out until it is 650 ft [200 m] from where it began, as rides often start at home.</li>
<li>Moving or zooming the map stops following. Tap the riders count (on a ride with Share live, More, then Riders) and turn on <strong>Follow the
leader</strong> to follow again. While you ride yourself, the map follows you instead.</li>
<li>As your ride starts (Start ride, Share live, or a leader's link), never while you plan, it asks once whether to <strong>show me
as a dot</strong> and, if you lead, your role:
<strong>Participant</strong>, <strong>Lead line</strong>, <strong>Sweep</strong> or
<strong>Corker</strong>. Your dot is sent only while the app is open, and only within 0.25 mi
[400 m] of the route. On a Share ride or Share live link, it is shown on or off the route
while your page is open and in front, riding or not, so the leader and riders who get separated can find each other. It stops when you turn it off
(tap the riders count, or on a ride with Share live, More, then Riders), close the app, are off the route for 10 minutes (not counted on a
Share ride or Share live link), or 12 hours after the start. Meetups and regroups stay on show: your dot
is held back only after more than an hour within 330 ft [100 m] of one spot, or while you are within 490 ft
[150 m] of your saved Home, and is sent again as soon as you move on.</li>
<li><strong>Send alert</strong>, a large yellow button shown while you ride (and on a computer watching the
ride), sends one tap to everyone on the link with your location. A Group Ride has
Rider off the back; Crash; Mechanical or flat, stopping; Wrong turn; Lost, separated from the group;
Wait up, regroup; and Other. A Mass Ride has Extensive rider spread; Emergency vehicle coming through;
Aggressive person; Medical emergency or crash; Rerouting, road closed; Lost, separated from the ride;
and Other. Crash and Medical ask first and offer to call 911. An alert from another rider is shown, buzzes
and, while you ride, is said by the ride voice after the sentence it is saying.</li>
<li><strong>Speak</strong>, the wide button at the top of Send alert, opens a box and listens in one press;
what you say fills the box, and Send sends it (pressed while it still listens, Send waits for your last words). The
box is not focused while it listens, so no keyboard covers your words. The quick alerts stay listed below, two to a
row and filled in Send alert's yellow, below a line that sets them off from Send and Cancel, so you can pick one
instead, which closes the box and drops the words. Closing the panel stops listening. The
panel's buttons are 56 px tall with 18 px text, and Speak and Send alert are 64 px. Speak shows on the website where
your browser supports it, and in the Android app, which uses the phone's own speech input (Google's on most phones)
and listens once. It needs a connection: your browser's maker
(such as Google for Chrome or Apple for Safari), or the phone's speech input in the app, turns the recording into
text.</li>
<li>Share ride, Share live (Roam's too), Group Ride and Mass Ride links shared from the app are end-to-end
encrypted. The link carries a secret after the #: the part of a link that browsers keep for themselves and leave out
of what they ask a server for {c("rfc9110")}. Each phone
locks its dot, its alerts and the leader's path with a key made from that secret (AES-256-GCM, the key derived with HKDF-SHA-256 in the browser's own Web
Crypto) {c("nist_gcm", "webcrypto", "rm_ride_seal")}, so the
server passes on sealed text it cannot read, and it refuses a position that is not sealed. Every ride link
carries a secret.</li>
<li><strong>Two exceptions:</strong> a Featured route post's Group or Mass Ride link and a ride link an AI assistant
planned also carry a secret, but the server keeps that secret, so it can read those rides' dots, paths and
alerts, for the same 2 minutes as any ride.</li>
<li> A link without a secret, such as an
old one, gets a new one when opened, so it starts a ride of its own. Each Group or Mass Ride plan has its own
secret. When you change a plan after its link went out, or its link went out more than 12 hours ago, copying or
sharing it again, Broadcast or Start ride first asks "Same ride or a new one?": Same ride keeps the link that went
out, so its riders see you on the changed route; New ride makes a new link, and those with the earlier link do not
see the new ride. The full method is on the <a href="/about/architecture.html#apps">architecture page</a>.</li>
<li>The server keeps dots, the leader's route and path, and alerts in memory only, for 2 minutes (our default,
<code>DOT_TTL_S = 120</code>) {c("rm_ride_seal")}. A
phone's random ride code and its alert counts are forgotten 2 minutes after it last checked in.</li>
<li>Planning a Mass Ride: <a href="/about/mass-ride.html">Mass Ride</a>.</li>
</ul>

"""

ANDROID = f"""<h2 id="android">The Android app</h2>
<p>The Android app is RouteMaker with cues that keep going when the screen is locked {c("rm_android")}.</p>
{fig.USE_ANDROID}<ul>
<li>The Play Store app opens RouteMaker straight away. A test build, which carries no address, asks for the
site's address once and checks it before keeping it; holding the app's icon offers <strong>Site address</strong> to
change it.</li>
<li>It runs on Android 7.0 and later. During a ride it keeps a location service running, with a "Riding with
RouteMaker" notification, so GPS and the phone's own text-to-speech go on with the screen locked; End ride stops
it. Leaving the app mid-ride shrinks the turn card to a small window (Android 8 and later).</li>
<li>A tapped link to RouteMaker's map, a ride type or a shared route, Share live links included, opens the app
from the Play Store instead of the browser. The privacy policy, these guides and Featured routes posts still open in
the browser. Android checks this when the app is installed, so it needs the Play Store build (a test build takes no tapped links).</li>
<li>RouteMaker links shared to the app open in it. Share live, Share route and
Share ride open Android's own share sheet. Android doesn't tell the app when you back out of that sheet, so
backing out still counts as sent: Share live starts sharing, and Share ride makes you its leader.</li>
<li><strong>Send to Garmin</strong> hands the course to the Garmin Connect app, or adds it to
Garmin Connect directly once Garmin is connected. Connecting works in the app, and a connection made on the website works in the app too.</li>
<li><strong>Send to Wahoo</strong> works the same way once Wahoo is connected; it connects in the app too.</li>
<li>At a Start ride, if the phone saves battery on RouteMaker and its maker is known
to stop apps mid-ride, a line says "Your phone may stop RouteMaker during a ride." Its button, <strong>Set battery to
Unrestricted</strong>, opens the app's settings, where you set its battery use to Unrestricted. Shown once (our
default).</li>
<li>Locked-screen cues, the ride notification and the buzzes: <a href="/about/accessibility.html#android">Accessibility</a>.</li>
</ul>
"""

html = page(
    "using",
    "Using RouteMaker",
    "How to use RouteMaker: Go, Plan, the ride screen, layers, saving, sharing and exporting routes, settings, reports and ride links.",
    "".join([
        INTRO,
        GO,
        PLAN,
        RIDE,
        MAP_LAYERS,
        SAVE,
        SETTINGS,
        SUGGEST,
        ANDROID,
    ]),
    REFS,
)
