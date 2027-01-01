"""Accessibility: the settings for seeing, hearing and using RouteMaker without the map, and how to use
them ("Add an accessibility setting for documentation and how to use those settings", the owner,
2026-10-20). Labels are the app's own, from frontend/src (accessibilitySwitch.ts, accessMode.ts,
announceLevel.ts, rideOutput.ts, navigate.ts, skipLink.ts, app/Sheets.tsx, stressStyle.js).
"""

from common import Refs, page
from figures import accessibility as fig

REFS = Refs([
    "rm_a11y_code",
    "w3c_mq5",
    "atkinson",
    "rm_android",
    "wcag22",
    "rm_stress_style",
    "machado2009",
    "sharma2005",
    "android_darktheme",
    "android_live_update",
    "android_pip",
    "rm_a11y_check",
])
c = REFS.c


INTRO = f"""
<p class="lead">RouteMaker is built to be used without seeing the map: with a screen reader, a keyboard,
large text or high contrast. This page lists every accessibility setting, where it is, and how to use
it.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_A11Y}
<ul>
<li>All the settings are in Settings: <a href="#where">where to find it</a>.</li>
<li><strong>Accessibility mode</strong> turns on three things at once: <strong>High contrast</strong>,
<strong>Large text during a ride</strong>, and map tools for keyboard and screen reader. You can then turn the
first two off on their own. It also shows one map scale, in your units, not two.</li>
<li><strong>Screen-reader detail</strong> sets how much a screen reader is told.</li>
<li>For rides: <strong>Say cues with</strong> and <strong>How much to say</strong>.</li>
<li>Every setting is kept on the device you set it on. Units also goes with your account when you are signed in.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> What the stress levels mean: <a href="/about/stress.html">Stress ratings</a>. Turn cues and leaving the route: <a href="/about/routing.html#riding">While you ride</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#where">Where the settings are</a></li>
<li><a href="#seeing">Seeing the map</a></li>
<li><a href="#screen-reader">With a screen reader or keyboard</a></li>
<li><a href="#riding">During a ride</a></li>
<li><a href="#android">In the Android app</a></li>
<li><a href="#standards">What RouteMaker aims for</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

"""

WHERE = f"""<h2 id="where">Where the settings are</h2>
<p>Open Settings: in Plan it is the last button in the bar at the bottom of the planner, and in Go it is
the Settings gear on the top bar. It has three tabs: the
riding settings are under Riding and the rest under Display, and Account has your account. Each is kept on the device you set it on,
so set them once on each phone or computer you use. Units also goes with your account when you are signed in {c("rm_a11y_code")}.</p>
{fig.A11Y_WHERE}
<div class="table-wrap" tabindex="0" role="region" aria-label="Every accessibility setting">
<table>
<caption>Every accessibility setting</caption>
<thead><tr><th scope="col">Setting</th><th scope="col">Where</th><th scope="col">What it does</th><th scope="col">Kept</th></tr></thead>
<tbody>
<tr><th scope="row">High contrast</th><td>Settings, Display, under Accessibility mode; More, then the Settings gear, during a ride</td><td>Bolder map lines, larger and stronger map names, stronger borders and text, and map colors that don't rely on red and green. Off unless your device asks for more contrast.</td><td>On this device</td></tr>
<tr><th scope="row">Accessibility mode</th><td>Settings, Display; also the first button on every page</td><td>Turns on High contrast, Large text during a ride and Map tools by the map's zoom buttons together (Map tools adds a point, sets a destination or gets road info at the map center); off turns all three off. High contrast and Large text can then be set on their own.</td><td>On this device</td></tr>
<tr><th scope="row">Screen-reader detail</th><td>Settings, Display</td><td>Brief: the route, guidance and errors. Full: also what the app is doing. Unset, Go is brief and Plan is full.</td><td>On this device</td></tr>
<tr><th scope="row">Language</th><td>Settings, Display</td><td>Phone default or one of 27 languages, all but English first drafts. Spanish: the whole app, the route's
sentences and the voice. The other 25: Go, Ride, Roam, Settings and the route's sentences, with Plan in English,
and the cues spoken in English where the phone has no voice for the language; Arabic, Farsi, Pashto and Urdu read right to
left. Street names and agency notices stay as written. Choosing a different language reloads the page. Phone default unless you choose: a phone set to any of the
27 opens Go and Ride in it, drafts included.</td><td>On this device</td></tr>
<tr><th scope="row">Units</th><td>Settings, Display; More, then the Settings gear, during a ride</td><td>Miles and feet, or Kilometers and meters: figures on screen metric first with US units in brackets (Ride's Next and To the end in the first unit
only, both said), and the voice and screen-reader figures say meters and kilometers. Miles and feet unless you choose. Changing it reloads the page, except during a ride: there it changes at once
and the ride carries on, and the page reloads when you press Done on the ride summary.</td><td>On this device; with your account when signed in</td></tr>
<tr><th scope="row">Colors</th><td>Settings, Display; More, then the Settings gear, during a ride</td><td>Sunrise and sunset (light by day, dark from sunset to sunrise), Phone's setting, Always light or Always dark. Sunrise and sunset unless you choose.</td><td>On this device</td></tr>
<tr><th scope="row">Phone emoji on map signs</th><td>Settings, Display</td><td>Off, note and stop signs show the app's Noto pictures; on, your phone's own emoji. Off unless you turn it on (our default).</td><td>On this device</td></tr>
<tr><th scope="row">Say cues with</th><td>Settings, Riding; More, then the Settings gear, during a ride</td><td>My screen reader, App voice, Screen reader + voice, or Neither (on screen only). App voice unless you choose.</td><td>On this device</td></tr>
<tr><th scope="row">How much to say</th><td>Settings, Riding; More, then the Settings gear, during a ride</td><td>Full, Turns only or Quiet (below). Full unless you choose.</td><td>On this device</td></tr>
<tr><th scope="row">Icons only on ride buttons</th><td>Settings, Display</td><td>The buttons beside the map in a ride show icons without words, for more map. Screen readers still say each name. Off unless you turn it on.</td><td>On this device</td></tr>
<tr><th scope="row">Large text during a ride</th><td>Settings, Display, under Accessibility mode; More, then Text, during a ride</td><td>The next turn as big as it fits on the top half of the screen, with the map below, for bright sun or near sight. Off unless you turn it on.</td><td>On this device</td></tr>
<tr><th scope="row">North up</th><td>The compass button at the map's top left, during a ride or Roam</td><td>Pressed, the map keeps north up. Not pressed, the map turns with you, from the phone's compass until GPS gives a heading. Not pressed unless you press it.</td><td>On this device</td></tr>
</tbody>
</table>
</div>

"""

SEEING = f"""<h2 id="seeing">Seeing the map</h2>
<p>High contrast makes the map and the panels stronger. The stress map, which shows each road's Level of Traffic
Stress (LTS), does not rely on color alone close in: from zoom 13.5 each level has its own dash pattern and width.
Zoomed out further, LTS 1 and 2 are both solid lines, and main paths and protected lanes show no level; High contrast
keeps every pattern at every zoom.</p>
{fig.A11Y_DASHES}
<ul>
<li><strong>High contrast</strong> (Settings, Display) draws the stress lines and their outlines
bolder, makes the panel's borders and gray text stronger, makes the map's names darker and a third larger
(street names 20 px, not 15), restroom signs and the route's arrows larger, and woods, grass and the edge of the area
RouteMaker covers stand out more, and
switches the stress map to colors that don't rely on red and green. The dash patterns stay the same.
It turns on by itself when your device asks for more contrast {c("w3c_mq5")} and you haven't chosen,
and then says so; you can turn it off there. It is in Settings, Display, under Accessibility mode.</li>
<li><strong>Fonts.</strong> The app is set in Atkinson Hyperlegible, and the street names on the map in
Atkinson Hyperlegible Next, typefaces designed by the Braille Institute for low-vision
readers {c("atkinson")}. Vietnamese, Turkish and Polish use the device's own fonts, as
Atkinson Hyperlegible lacks some of their letters, and the other scripts (Arabic, Chinese, Ge'ez and the rest) take
the device's fonts for their letters. Street names sit on a white outline (a dark one on the dark map) so they stay readable over the colored
lines.</li>
<li><strong>Text size.</strong> Panels follow your browser's or phone's zoom. During a ride, the
<strong>Large text</strong> button (More, then Text) makes the next turn as big as it fits on the top half of the
screen, with no ride text under 16 pt.</li>
<li><strong>Light and dark colors</strong> follow the sun unless you choose otherwise: light by day and dark
from sunset to sunrise, the map included, which can save battery (below). Settings, Display, Colors can
instead follow your phone's setting, or stay always light or always dark. During a ride or Roam the map is also dark
from sunset to sunrise unless you chose Always light, and in a tunnel the whole screen turns dark, panels included, then goes
back to your Colors choice once you are out. The map's zoom buttons, scale and credits turn dark
whenever the map does. The stress colors stay the same; on the dark map, a line whose color would not stand out gets a light
edge (white, or pale red on LTS 4), and a path's side lines are pale violet. Windows' contrast themes are supported {c("w3c_mq5")}.</li>
<li><strong>Less motion.</strong> When your device asks for reduced motion, the turning section arrows
and the sliding of points as you reorder them are turned off. At the start of a ride, the map turns to the phone's compass in a jump, at most once
a second, rather than smoothly.</li>
</ul>
<h3>Line patterns, in detail</h3>
<div class="table-wrap" tabindex="0" role="region" aria-label="Each level's line on the map">
<table>
<caption>Each level's line on the map at zoom 14 and 15</caption>
<thead><tr><th scope="col">Level</th><th scope="col">Dash pattern (dash, gap, in line widths)</th><th scope="col" class="num">Width (px)</th></tr></thead>
<tbody>
<tr><th scope="row">LTS 1</th><td>solid</td><td class="num">2.5</td></tr>
<tr><th scope="row">LTS 2</th><td>4, 1</td><td class="num">3.25</td></tr>
<tr><th scope="row">LTS 3</th><td>2, 0.4</td><td class="num">4.25</td></tr>
<tr><th scope="row">LTS 4</th><td>8, 1</td><td class="num">5</td></tr>
<tr><th scope="row">Avoid</th><td>5, 1, 0.5, 1 (dash and dot)</td><td class="num">6.5</td></tr>
</tbody>
</table>
</div>
<ul>
<li>Zoomed out the lines are thinner: 0.7 of these widths at zoom 7, 0.8 at 10, 0.9 at 11 and full from 12. Below zoom 13.5 minor paths and streets are about half that, and a main path is one solid
line at least 1.4 times as wide as a protected lane's. High contrast keeps the edges and dashes. Closer in they are wider: 1.25
times at zoom 16, 1.5 at 17 and 1.8 at 18. High contrast adds 0.5 px, and its dark edge is 1.5 px a side, not 1 {c("rm_stress_style")}.</li>
<li>The share of the line that is inked, times its width, rises
from LTS 1 to Avoid, so a busier road looks heavier even without color (owner's choice) {c("rm_stress_style")}.</li>
<li>Half steps (1.5, 2.5, 3.5, 4.5) look like the level below until zoom 15, then have colors of their own. With High
contrast they add a dash of the next level's color instead, outlined in navy on 2.5 and in white on 4.5.</li>
<li>Each line has a casing, a solid edge under it, so every level is at least 3:1 against every surface of the base
map and the legend's panel: WCAG 1.4.11 Non-text Contrast {c("wcag22")}. A test measures this from the colors
(stressContrast.test.ts) {c("rm_stress_style")}. Below zoom 13.5, without High contrast, minor calm lines, and all calm lines on the dark map, have no edge and are 3:1 on the land alone.</li>
<li>High contrast switches to a color-blind-friendly palette. It is tested by simulating protan, deutan and tritan
vision at full severity (Machado and others' model) {c("machado2009")} and holding neighboring levels at least 20 apart in
CIEDE2000 color difference {c("sharma2005")}, and LTS 2 and 3 at least 35. Its colors also get darker level by level, by at
least 1.4:1 a step, so the order holds in grayscale (measured, in the same test). The default two-tone colors do not
keep the grayscale order.</li>
<li>Dark colors can save battery; how much depends on the phone's screen {c("android_darktheme")}.</li>
<li>Route numbers in shields: 7.6:1 on the light map and 8.3:1 on the dark map (measured from the colors; a test
holds them at 7:1 or more, darkMap.test.ts) {c("rm_stress_style")}.</li>
</ul>
<h3>Where map labels sit</h3>
<ul>
<li>Major trails are named along the line, from zoom 10: a
trail on a regional or longer bike route (or, if paved, a long walking route), or a named trail at least
2.5 mi [4 km] long (5 mi [8 km] if unpaved). A major trail's name is placed over the base map's own
labels: street names, route numbers, parks and neighborhoods give way to it, while station names, the route
and its stops stay on top. It can bend with a creek trail's curves.</li>
<li>Outside a ride, town and major-trail names are placed before the water, restroom and repair icons, which give way to
them; with a route drawn, only the repair icons do.</li>
<li>Street names are short everywhere (R St NW), so more of them fit; a major trail's name is written out, except in a ride or with High contrast.</li>
<li>Close in, every path is named too.</li>
<li>Metro and MARC station names are drawn larger than street names (18 px, 24 px while riding or with High contrast)
and on top of the map's pins and route, from city zoom in. Where names crowd, the station with the
most lines keeps its name. A town or neighborhood named like its station is named once, by the station, from zoom 12.
From zoom 14 other names keep clear of the station icons, and bus stop signs sit under the names.</li>
<li>Town names are in extra-bold type, and neighborhood names in
extra-bold small capitals, both on the same outline. A named spot or farm that is not a town waits for zoom 13.</li>
<li>Parks, nature reserves, woods, cemeteries and other green places, such as
Rock Creek Park, Druid Hill Park and Arlington National Cemetery, are named in green over the neighborhood names and
under the town names, the bigger ones from further out and the smaller only close in; golf courses only close in.</li>
<li>A closed site's name has "No public access" under it, and both show only zoomed in.</li>
<li>Every other name on the map (parks, water,
trails, scenic spots, route numbers) is in the street names' type and outline too.</li>
<li>National Airport's station is labeled National Airport (DCA), and the base map's own airport
names are left off near the airport stations.</li>
<li>Interstate names and shields wait for zoom 14, where every road is drawn at full strength;
US and state route numbers show from zoom 13, in their shields in a quiet gray, quieter than the street names but still
easy to read (contrasts above).</li>
</ul>

"""

SCREEN_READER = f"""<h2 id="screen-reader">With a screen reader or keyboard</h2>
<p>Everything you can do on the map can also be done without it. Turn on <strong>Accessibility
mode</strong> for Map tools, choose how much you are told with <strong>Screen-reader detail</strong>, and use
the directions and junction lists to read a route.</p>
{fig.A11Y_KEYS}
<p>In Plan on a computer, <strong>?</strong> lists Plan's own shortcuts, and its <strong>Use single-key
shortcuts</strong> switch turns the one-character ones off, for speech input or stray presses.</p>
<details class="more"><summary>More: With a screen reader or keyboard</summary>
<div class="more-body">

<h3>Plan's shortcuts</h3>
<p>On a computer, <strong>?</strong> (or <strong>Keyboard shortcuts</strong> in the map's Help) opens the list:
<strong>/</strong> the search box, <strong>Enter</strong> route, <strong>R</strong> reverse the points,
<strong>L</strong> one way, loop or out and back, <strong>[</strong> and <strong>]</strong> previous or next point,
<strong>Delete</strong> remove the point in focus, <strong>S</strong> save, <strong>E</strong> download the GPX,
and <strong>1</strong> to <strong>5</strong> open a fold of the route summary. None acts in a text box, list,
select or slider, and Enter only with the focus on the map or the page. <strong>Use single-key shortcuts</strong>, in the list, turns
off the one-character keys (WCAG 2.1.4), kept on this device; Enter, Delete, Ctrl+Z and Ctrl+Enter still work. Escape
or Close shuts the list and puts the focus back where it was.</p>
<p>In a simulated ride, <strong>P</strong> pauses or plays and <strong>N</strong> skips to the next step (a turn, dock, train or stop); the same switch
applies.</p>


<h3>Getting started</h3>
<ol>
<li>Press Tab once: the first button on the page is <strong>Accessibility mode</strong>. Turn it on,
and focus moves to Map tools, by the map's zoom buttons. It is also in Settings, Display. With it on,
Plan's panel says how to use Map tools.</li>
<li>Press Tab again for <strong>Skip to the route planner</strong> (<strong>Skip to ride mode</strong>
during a ride). The planner is a landmark named Route planner.</li>
<li>Type places into From, To and Add a stop in the planner; Enter in an empty Add a stop box plans the
route. Stops can be put in another order with the
keyboard, or removed, there too, without the map. On a phone with a route drawn, the heading that names the route
opens them; Escape closes them.</li>
</ol>
<h3>Map tools</h3>
<p>With Accessibility mode on, <strong>Map tools</strong> by the zoom buttons offers <strong>Add point
at map center</strong> (in Go, <strong>Set destination at map center</strong>) and <strong>Road info at
map center</strong>. Move the map with the arrow keys, then choose one. Escape closes Map tools and
returns focus to its button. The keys above work whether Accessibility mode is on or off; with NVDA or
JAWS, the map's keys need focus mode. On a touch screen the zoom buttons are 44 px [about 0.3 in], and the map's
compass shows only while the map is turned away from north.</p>
<p>Each level, surface, bike facility and trail difficulty in Plan's map key, and each level in Go's, is a button that fades or shows it; Shift+Enter shows only that one.
Go's path and bike lane rows are only to read. A faded row is
dimmed and italic, not only recolored.</p>
<h3>Screen-reader detail</h3>
<p>Screen-reader detail, in Settings, Display, sets what screen readers are told. <strong>Brief</strong> says
the route, guidance and errors. <strong>Full</strong> also says what the app is doing, such as "Finding
your location" and "Planning a route". If you leave it unset, Go is brief and Plan is full. Routes,
guidance and errors are always said. While Plan works out a route, a dialog says each step; Escape or Cancel stops
it.</p>
<h3>Reading a route</h3>
<ul>
<li><strong>Directions</strong> is the route as a numbered list, with each road's stress level and each
warning in words, one line a step. <strong>Full detail</strong> gives the full sentences, and the list can be copied or downloaded as
text.</li>
<li><strong>The junction list</strong> in the route summary names each stressful junction and how far
along it is; each row opens the same card as the marker on the map.</li>
<li><strong>Junction dots</strong> on the map are buttons: Tab reaches each one, and it is named by its level, for
example "Junction rated LTS 4". Enter opens its card of movements; Escape closes the card and puts focus back on the
dot. Tab stays inside the card while it is open.</li>
<li><strong>Road info</strong> says a road's name, level and why, in words: street names on the map
itself are pictures a screen reader can't reach.</li>
<li><strong>Manual mode</strong> in Plan says when it turns on and off, and a label under the map's bar
says it is on.</li>
<li><strong>The elevation chart</strong>: arrow keys move along the route, Page Up and Page Down further, Home and
End to the ends, C and Shift+C to the next and previous climb. In Plan, Enter centers the map there, and Shift with
the arrow keys picks a stretch, said in words (miles, climb, steepest grade, worst stress); Escape lets it go. On a
busy or steep stretch, <strong>Try to avoid this stretch</strong> looks for a way round and says what it found.</li>
</ul>

</div></details>
"""

RIDING = f"""<h2 id="riding">During a ride</h2>
<p>Choose who says the cues and how much they say. Start ride starts at once, in Plan and Go, with the app's
voice saying every turn until you change them in Settings, Riding, or in More, then the Settings gear, during a ride.</p>
{fig.A11Y_CUES}<h3>Standards these follow</h3>
<div class="table-wrap" tabindex="0" role="region" aria-label="Ride behaviors and the WCAG 2.2 success criteria they meet">
<table>
<caption>Ride behaviors and the WCAG 2.2 success criteria they meet</caption>
<thead><tr><th scope="col">Behavior</th><th scope="col">WCAG 2.2 success criterion</th></tr></thead>
<tbody>
<tr><th scope="row">Nothing closes on its own in accessibility mode</th><td>2.2.1 Timing Adjustable (A)</td></tr>
<tr><th scope="row">The map's zoom buttons, 44 px on a touch screen</th><td>2.5.5 Target Size, Enhanced (AAA); 2.5.8 Target Size, Minimum (AA)</td></tr>
<tr><th scope="row">Less motion when the device asks</th><td>2.3.3 Animation from Interactions (AAA)</td></tr>
<tr><th scope="row">Single-key shortcuts can be turned off</th><td>2.1.4 Character Key Shortcuts (A)</td></tr>
<tr><th scope="row">Focus goes back to the button that opened a card</th><td>2.4.3 Focus Order (A)</td></tr>
<tr><th scope="row">A sentence in place of each graph</th><td>1.1.1 Non-text Content (A)</td></tr>
<tr><th scope="row">"Ride ended.", "Large text on" and other news said without moving focus</th><td>4.1.3 Status Messages (AA)</td></tr>
</tbody>
</table>
</div>
<p>News is said through ARIA live regions: polite for most (role status), assertive for errors and alerts
(role alert). A stop's card is a dialog named by its heading, and its details are a region. The End ride control is a
slider. Sources: WCAG 2.2 {c("wcag22")}.</p>
<p>Where each number comes from: 30 seconds for weak-GPS estimates (our default, unmeasured); 30 seconds for
auto-close and 2 minutes before the compass stops (owner's choices); up to a fifth smaller for End ride and Go round
(our default, unmeasured); the 16 pt floor of the ride summary (owner's choice) and the 20 px floor of the turn card (our default,
unmeasured); ride labels, and with High contrast every map name but the route numbers, grow by 20/15, the street
names' own step from 15 px to 20 px.</p>
<h3>Before you start</h3>
<ul>
<li>On a day with possible ice or snow, the ice card before Start is read as text: whether the route is adjusted, how
strongly, and why, including whether riders reported snow or ice on the route. The snowflake's report menu is a list
of buttons.</li>
<li>In a browser, RouteMaker asks to keep the screen on during a ride and says so if it can't.</li>
</ul>
<h3>Cues</h3>
<ul>
<li><strong>Say cues with</strong>: <strong>My screen reader</strong>, <strong>App
voice</strong>, <strong>Screen reader + voice</strong>, or <strong>Neither (on screen only)</strong>. Cues never move
focus.</li>
<li><strong>For a phone in a pocket</strong> (our defaults, no switch): the app voice plays one short beep before
a turn's cue and two lower ones before "off route" (in the Android app also for a screen reader with the phone
locked). At a turn the phone buzzes once, long, for left, bear left or a U-turn, and twice, short, for right or bear
right, and once, long, with a train or bus's "Next stop" (not with Neither; the Android app skips it on a phone set to silent; an iPhone browser cannot buzz). When GPS is weak while you
ride the line, turns are still said for up to 30 seconds as estimates, such as "In about 500 feet, turn left" and
"About here: turn left", then pause until a good fix.</li>
<li><strong>How much to say</strong>: <strong>Full</strong>, every turn, early and again close to it, and just past a turn onto a stretch of a
mile [1.6 km] or more, how far it goes on: "Continue on Washington and Old Dominion Trail for 2 miles.";
<strong>Turns only</strong>, each turn once ahead and as it happens, with busy crossings, steep downhills and stops, made for
a blind stoker (the rear rider) on a tandem; <strong>Quiet</strong>, only arrival.</li>
<li><strong>Walks and transit</strong> use the same voice and settings: a walk or run is said turn by turn, each crosswalk
and busy crossing included, and on a train or bus "Next stop" is said as you leave the stop before yours, then "Get off here"
(<a href="/about/using.html#ride">Ride</a>).</li>
</ul>
<h3>Graphs and Where am I?</h3>
<ul>
<li><strong>Graphs of the road ahead</strong> (More, during a ride) are pictures a screen reader skips. Each bubble
says its graph's name and whether it is on, and a screen reader hears each graph's heading and one sentence instead,
such as how much the next 2 mi [3.2 km] climbs and its steepest grade. Stress is a thin ribbon in the stress colors,
with no numbers, and its sentence says the main level and the worst ahead
("Mostly LTS 2, up to LTS 3 in 0.4 miles."), then the next two trails or bike lanes ("Trail in 0.2 miles, for 1.1
miles."), naming a mountain-bike trail by its level ("Blue trail (level 2) in 0.3 miles"), where the
ribbon shows the trail's color. A graph with no room on the screen, as can happen with Large text, is still in that sentence, and the app
says which ones it could not draw.</li>
<li><strong>Where am I?</strong> says where you are at any time and centers the map on you again, and how far the next stop and the end are and when you should reach them: "1.2 miles
to stop 2, arriving about 6:42 AM". On a train or bus it says the line and the stop to get off, and on board the stops
and time left ("3 stops left, about 6 minutes, arriving about 10:24 PM"); on a
keyboard, press W or C while focus is in the ride panel. The to-go line under the turn is read in full. Its Next line is a button, named "Next stop: Union Market,
1.2 mi. Open stop" and described by its time ("about 8 min, arriving about 6:42 AM"), and To the end is read in both
units ("To the end: 4.5 mi (7.2 km), about 25 min, arriving about 7:05 AM"), or "To" and the station or stop where a train
or bus follows.</li>
</ul>
<h3>Stop cards</h3>
<ul>
<li>A stop's pin on the map is a button named
"Stop 3, Botanic Garden. Open stop", described as "Press and hold, or double-tap and hold, for stop options"; a touch opens it by holding,
and Enter or Space on the focused pin, or a screen reader's own press (its double-tap), opens it too. Either opens the stop's card, a dialog
whose heading is the stop's name; the focus moves to that heading. In Go and on a shared link, a stop's
pin is a button named "Stop 2, Union Market. Open stop" that opens a read-only card the same way, with Close only;
Close puts the focus back on the pin. A stop's details follow it as a
region named "Stop details", read as plain text, and the Next line's name then ends "Open stop to see its details".
Plan's stop dialog has a Details text box of several lines, where Enter starts a new line. The card's map is a picture named "Map around the
stop", and the line under it says where you are from the stop, such as "You are 0.6 mi (1.0 km) southwest", whether the map
shows you as a dot or an arrow. Close, Escape or Back closes it and puts the focus back on the button or pin that
opened it; after Skip, Mark done or Make next (a later stop's card) the focus goes to the Next line, or to Where am I? when no stop is left. The note
after skipping or marking a stop holds its Undo button while the focus is on it; what is said ends "Undo is on the
note.", and Undo says the stop is back ("Union Market is back.").</li>
</ul>
<h3>How cues are worded</h3>
<ul>
<li>Cues say when the route goes onto a <strong>service road</strong>, alley or parking aisle, and name
the main road beside it: "Left onto the service road beside East-West Highway."</li>
<li>At a <strong>traffic circle</strong> the cue counts the exits: "Take the 3rd exit onto P Street NW
at Dupont Circle". Only streets are counted, not slip lanes, service lanes or paths. Where the turn card
draws an unusual junction as a picture, the cue says the same as it would with a plain arrow.</li>
<li>A short path across a road between two turns is said as the crossing, with a straight-on arrow:
"Cross Redland Road, then left onto Redland Road bike lane". A trail fork whose branches both lean off
(a Y) gets its own cue, such as "Bear left to stay on Rock Creek Trail", and a hairpin, such as a ramp
curling up onto a bridge, is said on the side you actually turn.</li>
<li>A trail's or climb's elevation profile names the compass direction at each end, and a screen reader
hears it, such as "Runs north to south."</li>
</ul>
<h3>The ride screen</h3>
<ul>
<li>The <strong>Large text</strong> button (T on a keyboard, or More, then Text) turns large text on and off; a screen
reader hears whether it is pressed, and each press says "Large text on" or "off".</li>
<li>With <strong>Say cues with</strong> set to <strong>My screen reader</strong>, the map is hidden from
the screen reader during a ride, so swiping goes from the next turn straight to the ride's buttons.</li>
</ul>
<h3>Compass</h3>
<ul>
<li>The <strong>compass</strong> button at the map's top left, during a ride or Roam, turns with the map and
switches north up on and off; a screen reader hears it as "North up" and whether it is pressed. With it not pressed,
the default, the map turns with you. At the start of a ride or Roam, before GPS gives a heading (it needs you moving), the map turns
to the way the phone faces, from its compass, and GPS takes over once you move. To save battery the compass also stops after 2 minutes without a GPS
heading, or when the page goes out of sight, and does not start again by itself. On an iPhone, pressing
Start ride or Roam asks for motion and orientation access; without it the map stays north up until you
move. The compass readings are never stored or sent.</li>
</ul>
<h3>Sharing a ride</h3>
<ul>
<li>A screen reader hears each <strong>Share live</strong> button with "Hold it, right-click it, or press
Shift+F10 for a QR code to scan instead.", and Shift+F10 is given as its keyboard shortcut. The code opens in a
dialog named "Scan to follow"; the code itself is an image named "QR code for the live link". The dialog has
Close, and Start ride when it was opened beside Start.</li>
<li>On a phone, a leader's Share ride or Share live link starts the ride (or Roam) by itself and says "Following the
leader live. If you hear no directions, tap the screen once.": a phone may keep the voice quiet until
your first tap, so the first tap lets it speak.</li>
</ul>
<h3>Text and labels in a ride</h3>
<ul>
<li>In a ride the map's street names are larger, and the turn card uses fewer
words (0.2 mi, not In 0.2 mi; 20 min, not about 20 min) so its type and arrow can be larger. A screen
reader still hears the whole sentence, including "about". The card's instruction never shrinks below
20 px, and the line under it and the weak-GPS turn list are at least 20 px. Steep grades, trail mile markers,
mountain-bike trail names and climb numbers grow with the street names (by 20/15) during a ride.</li>
<li>In a ride, street and major-trail names are placed before shop and neighborhood names and the water,
restroom and repair icons, which give way to them, and are drawn over the route, so the streets around you,
your route's own included, keep their names. Station names and hazard marks still come first.</li>
<li>The route line itself is named: each named street or path it follows is labeled along the line, in
the street names' type and outline (15 px, or 20 px in a ride or with High contrast), and darker with High contrast like the other names. A stretch with no
name is left unlabeled. In a ride the route's names come before the other street names, so the street
you are on keeps its name. The labels are drawn on the map only; <strong>Directions</strong> with
<strong>Full detail</strong> says every name in words, so a screen reader hears them there.</li>
</ul>
<h3>Auto-close</h3>
<ul>
<li>During a ride or Roam, map cards, the road info and the side menus close after 30 seconds with no touch, wheel,
key or focus move, and the map goes back to you. In accessibility mode nothing closes on its own, since a screen
reader's reading touches nothing. A dialog with the focus in it, such as Ride settings or the join sheet, stays
open, and so does a map card or side menu while it holds a keyboard's or screen reader's focus; one a finger tapped
still closes. The group's "Show me as a dot?" question still closes, as its No. A menu that closes with the focus in it hands the focus to its button; a map card hands
it to the map.</li>
</ul>
<h3>Buttons and the end of a ride</h3>
<ul>
<li><strong>End ride</strong> is a slider, so it isn't ended by a stray tap; the arrow keys or End move
it too.</li>
<li><strong>End ride</strong> and <strong>Go round</strong> share the top row, with larger text, and <strong>End MTB</strong> joins them while a mountain-bike trail is ahead. Where their
words do not fit on one line, they get up to a fifth smaller to stay on one line (our default, unmeasured); past
that they go onto two lines inside each button at full size; where a single word is still too wide, the words get
smaller, to half size at most; only where even that does not fit does End ride take a line of its own, the rest under it, at
full size. Off the route, <strong>Reroute</strong> and <strong>Keep going</strong> sit just under them, at the
same full size. The round buttons down the right edge have a word under each (Locate, Share live while the ride is shared, Dock on a bikeshare ride, Detour, 311, More, and Everyone above Locate while other riders' dots are on the map, shown pressed while its view is on) unless Icons only on ride buttons is on, and a
screen reader hears each by its full name, such as "Go round: road closed ahead".</li>
<li>When a ride ends, "Ride ended." is said and the focus goes to <strong>Done</strong>; the figures
follow on the <strong>ride summary</strong> card. The elevation chart and the stress bar, under <strong>Details</strong>, each have a text
version beside them. The summary stays until you choose Done or Keep riding. It is always in
large text, one figure to a line, with nothing smaller than 16 pt.</li>
</ul>

"""

ANDROID = f"""<h2 id="android">In the Android app</h2>
<p>The Android app keeps cues going with the screen locked {c("rm_android")}.</p>
<ul>
<li>Cues are said with the phone's own text-to-speech engine, and location keeps working with the screen
locked through a location foreground service, shown by a "Riding with RouteMaker" notification. It never asks for
location all the time (no background location permission) {c("rm_android")}.</li>
<li>The lock screen shows a turn card: the next turn's distance counting down, its street, and the turn after
it, such as "Then in 0.3 mi · Right". It makes no sound of its own, and TalkBack reads it once, not at each
update. Off route it says "Off the planned route." On Android 16 it asks to be a Live Update, which can also show
on the lock screen and as a chip in the status bar, where the phone allows it {c("android_live_update")}.</li>
<li>With a ride going, leaving the app with Home (Android 8 or later, in an updated app) shrinks it to a small window
in a corner that shows the same next turn; tap it to come back. Android's Picture-in-picture setting for RouteMaker
turns it off. Android 12 and later start the window on their own; Android 8 to 11 start it when you leave the app
{c("rm_android", "android_pip")}.</li>
<li>On a train or bus trip, the lock screen's card and the corner window show the minutes to the next train or bus while
you wait, then the time and stops to the stop to get off, and "Get off at next stop". Once off the last one they show
the station and how far is left ("Ride 1.2 mi") until the ride or walk from it has its own turns.</li>
<li>A short buzz confirms when a long press picks up the route line, and Group Ride and Mass Ride alerts buzz and are
said at once. Riding, the ride voice says them too, after the sentence it is saying, in your language; in the phone
app they are said with the screen locked.</li>
</ul>

"""

STANDARDS = f"""<h2 id="standards">What RouteMaker aims for</h2>
<p>The aim is WCAG 2.2 level AA {c("wcag22")} for everything outside the map itself, with nothing shown by
color alone and a non-map way to do every action. Screen reader users and blind stokers on tandems are
part of the intended audience. Each release is checked in a real browser.</p>
<details class="more"><summary>More: What RouteMaker aims for</summary>
<div class="more-body">
<ul>
<li>The check runs in Chromium against the app with a test server: focus order, Escape, focus going back where it
came from, focus-ring contrast, accessible names, and the credits at 375 px wide, among others. It runs in five
parts in CI, and a release goes out only when the <code>a11y</code> check passes {c("rm_a11y_check")}.</li>
<li>Known gaps: the map itself (street names on it are pictures; Road info and Directions say them in words), the
map's snow and ice report badges, which a screen reader cannot reach yet, and its campsite tents and ferry
lines, which open only by tap or click (during a ride, Detour's Campsite lists the three nearest).</li>
</ul>
</div></details>

"""

html = page(
    "accessibility",
    "Accessibility",
    "RouteMaker's accessibility settings, where they are and how to use them: high contrast, accessibility mode, announcements and ride cues.",
    "".join([
        INTRO,
        WHERE,
        SEEING,
        SCREEN_READER,
        RIDING,
        ANDROID,
        STANDARDS,
    ]),
    REFS,
)
