"""v0.14.0 (#608): the UI simplification's names and screens. HAND is the wording the UI thread hand-edited into
accessibility, routing and using on its branch, kept exactly; FIXES follows the rest of the renames and changes.
Applied to the built page after v131fix, as the other post-build fixes are."""
import common

HAND = {
    'accessibility': [
        ('<desc id="fig-glance-a11y-d">Settings by need. For seeing: High contrast, and Large text during a ride. For a screen reader and the keyboard: Accessibility mode and Announcements. For hearing cues while riding: Say cues with and How much to say. All are on the Settings page and kept on each device.</desc>\n', '<desc id="fig-glance-a11y-d">Settings by need. For seeing: High contrast, and Large text during a ride. For a screen reader and the keyboard: Accessibility mode and Screen-reader detail. For hearing cues while riding: Say cues with and How much to say. All are on the Settings page and kept on each device.</desc>\n', 1),
        ('<text class="ts" x="380.0" y="116.5" text-anchor="middle">Announcements</text>\n', '<text class="ts" x="380.0" y="116.5" text-anchor="middle">Screen-reader detail</text>\n', 1),
        ('<desc id="fig-glance-a11y-n-d">Settings by need. For seeing: High contrast, and Large text during a ride. For a screen reader and the keyboard: Accessibility mode and Announcements. For hearing cues while riding: Say cues with and How much to say. All are on the Settings page and kept on each device.</desc>\n', '<desc id="fig-glance-a11y-n-d">Settings by need. For seeing: High contrast, and Large text during a ride. For a screen reader and the keyboard: Accessibility mode and Screen-reader detail. For hearing cues while riding: Say cues with and How much to say. All are on the Settings page and kept on each device.</desc>\n', 1),
        ('<text class="ts" x="160.0" y="235.5" text-anchor="middle">Announcements</text>\n', '<text class="ts" x="160.0" y="235.5" text-anchor="middle">Screen-reader detail</text>\n', 1),
        ('<li><strong>High contrast</strong> for stronger lines, text and colors; <strong>Accessibility\nmode</strong> for keyboard and screen reader map tools; <strong>Announcements</strong> for how much a\n', '<li><strong>Accessibility mode</strong> turns on <strong>High contrast</strong> (stronger lines, text and\ncolors), <strong>Large text during a ride</strong> and the keyboard and screen reader map tools together; the\nfirst two, under it, can also be set on their own. <strong>Screen-reader detail</strong> sets how much a\n', 1),
        ('<li>For rides: <strong>Say cues with</strong>, <strong>How much to say</strong> and <strong>Large text\nduring a ride</strong>.</li>\n', '<li>For rides: <strong>Say cues with</strong> and <strong>How much to say</strong>.</li>\n', 1),
        ('<svg viewBox="0 0 760 196" role="img" aria-labelledby="fig-a11y-where-t fig-a11y-where-d" focusable="false" style="min-width:547px">\n', '<svg viewBox="0 0 760 232" role="img" aria-labelledby="fig-a11y-where-t fig-a11y-where-d" focusable="false" style="min-width:547px">\n', 1),
        ('<desc id="fig-a11y-where-d">In Plan, Settings is the last button in the bar at the bottom of the planner; in Go, it is the Menu. The Settings page has a Riding section with Say cues with, How much to say and Large text during a ride, and a Display section with High contrast, Accessibility mode and Announcements.</desc>\n', '<desc id="fig-a11y-where-d">In Plan, Settings is the last button in the bar at the bottom of the planner; in Go, it is the Menu. The Settings page has a Riding section with Say cues with and How much to say, and a Display section with Accessibility mode, High contrast and Large text during a ride under it, and Screen-reader detail.</desc>\n', 1),
        ('<rect class="bx" x="280" y="152" width="220" height="30" rx="6"/>\n<text class="ts" x="390.0" y="171.5" text-anchor="middle">Large text during a ride</text>\n', '', 1),
        ('<text class="ts" x="630.0" y="99.5" text-anchor="middle">High contrast</text>\n<rect class="bx" x="520" y="116" width="220" height="30" rx="6"/>\n<text class="ts" x="630.0" y="135.5" text-anchor="middle">Accessibility mode</text>\n<rect class="bx" x="520" y="152" width="220" height="30" rx="6"/>\n<text class="ts" x="630.0" y="171.5" text-anchor="middle">Announcements</text>\n', '<text class="ts" x="630.0" y="99.5" text-anchor="middle">Accessibility mode</text>\n<rect class="bx" x="540" y="116" width="200" height="30" rx="6"/>\n<text class="ts" x="640.0" y="135.5" text-anchor="middle">High contrast</text>\n<rect class="bx" x="540" y="152" width="200" height="30" rx="6"/>\n<text class="ts" x="640.0" y="171.5" text-anchor="middle">Large text during a ride</text>\n<rect class="bx" x="520" y="188" width="220" height="30" rx="6"/>\n<text class="ts" x="630.0" y="207.5" text-anchor="middle">Screen-reader detail</text>\n', 1),
        ('<desc id="fig-a11y-where-n-d">In Plan, Settings is the last button in the bar at the bottom of the planner; in Go, it is the Menu. The Settings page has a Riding section with Say cues with, How much to say and Large text during a ride, and a Display section with High contrast, Accessibility mode and Announcements.</desc>\n', '<desc id="fig-a11y-where-n-d">In Plan, Settings is the last button in the bar at the bottom of the planner; in Go, it is the Menu. The Settings page has a Riding section with Say cues with and How much to say, and a Display section with Accessibility mode, High contrast and Large text during a ride under it, and Screen-reader detail.</desc>\n', 1),
        ('<rect class="bx" x="10" y="286" width="300" height="34" rx="6"/>\n<text class="ts" x="160.0" y="308.5" text-anchor="middle">Large text during a ride</text>\n<text class="tb" x="10" y="354" text-anchor="start">Display</text>\n<rect class="bx" x="10" y="364" width="300" height="34" rx="6"/>\n<text class="ts" x="160.0" y="386.5" text-anchor="middle">High contrast</text>\n<rect class="bx" x="10" y="404" width="300" height="34" rx="6"/>\n<text class="ts" x="160.0" y="426.5" text-anchor="middle">Accessibility mode</text>\n', '<text class="tb" x="10" y="314" text-anchor="start">Display</text>\n<rect class="bx" x="10" y="324" width="300" height="34" rx="6"/>\n<text class="ts" x="160.0" y="346.5" text-anchor="middle">Accessibility mode</text>\n<rect class="bx" x="30" y="364" width="280" height="34" rx="6"/>\n<text class="ts" x="170.0" y="386.5" text-anchor="middle">High contrast</text>\n<rect class="bx" x="30" y="404" width="280" height="34" rx="6"/>\n<text class="ts" x="170.0" y="426.5" text-anchor="middle">Large text during a ride</text>\n', 1),
        ('<text class="ts" x="160.0" y="466.5" text-anchor="middle">Announcements</text>\n', '<text class="ts" x="160.0" y="466.5" text-anchor="middle">Screen-reader detail</text>\n', 1),
        ('<tr><th scope="row">High contrast</th><td>Settings, Display</td><td>Bolder map lines, stronger borders and text, darker street names, and map colors that don\'t rely on red and green. Off unless your device asks for more contrast.</td><td>On this device</td></tr>\n<tr><th scope="row">Accessibility mode</th><td>Settings, Display; also the first button on every page</td><td>Adds Map tools by the map\'s zoom buttons, to add a point, set a destination or get road info at the map center.</td><td>On this device</td></tr>\n<tr><th scope="row">Announcements</th><td>Settings, Display</td><td>Brief: the route, guidance and errors. Full: also what the app is doing. Unset, Go is brief and Plan is full.</td><td>On this device</td></tr>\n<tr><th scope="row">Language</th><td>Settings, Display</td><td>Phone\'s language, English or Español: the app\'s words, the route\'s sentences and the voice. Street names and agency notices stay as written. Choosing a different language reloads the page. Phone\'s language unless you choose.</td><td>On this device</td></tr>\n<tr><th scope="row">Say cues with</th><td>Settings, Riding; More, then the Settings gear, during a ride</td><td>My screen reader, RouteMaker\'s voice, Both, or Neither (on screen only). RouteMaker\'s voice unless you choose.</td><td>On this device</td></tr>\n<tr><th scope="row">How much to say</th><td>Settings, Riding; More, then the Settings gear, during a ride</td><td>Full, Stoker or Quiet (below). Full unless you choose.</td><td>On this device</td></tr>\n<tr><th scope="row">Large text during a ride</th><td>Settings, Riding; the Large text button during a ride</td><td>The next turn as big as it fits on the top half of the screen, with the map below and larger street names, for bright sun or near sight. Off unless you turn it on.</td><td>On this device</td></tr>\n', '<tr><th scope="row">High contrast</th><td>Settings, Display, under Accessibility mode</td><td>Bolder map lines, stronger borders and text, darker street names, and map colors that don\'t rely on red and green. Off unless your device asks for more contrast.</td><td>On this device</td></tr>\n<tr><th scope="row">Accessibility mode</th><td>Settings, Display; also the first button on every page</td><td>Turns on High contrast, Large text during a ride and Map tools by the map\'s zoom buttons together (Map tools adds a point, sets a destination or gets road info at the map center); off turns all three off. High contrast and Large text can then be set on their own.</td><td>On this device</td></tr>\n<tr><th scope="row">Screen-reader detail</th><td>Settings, Display</td><td>Brief: the route, guidance and errors. Full: also what the app is doing. Unset, Go is brief and Plan is full.</td><td>On this device</td></tr>\n<tr><th scope="row">Language</th><td>Settings, Display</td><td>Phone default, English or Español: the app\'s words, the route\'s sentences and the voice. Street names and agency notices stay as written. Choosing a different language reloads the page. Phone default unless you choose.</td><td>On this device</td></tr>\n<tr><th scope="row">Say cues with</th><td>Settings, Riding; More, then the Settings gear, during a ride</td><td>My screen reader, App voice, Both, or Neither (on screen only). App voice unless you choose.</td><td>On this device</td></tr>\n<tr><th scope="row">How much to say</th><td>Settings, Riding; More, then the Settings gear, during a ride</td><td>Full, Turns only or Quiet (below). Full unless you choose.</td><td>On this device</td></tr>\n<tr><th scope="row">Large text during a ride</th><td>Settings, Display, under Accessibility mode; the Large text button during a ride</td><td>The next turn as big as it fits on the top half of the screen, with the map below and larger street names, for bright sun or near sight. Off unless you turn it on.</td><td>On this device</td></tr>\n', 1),
        ('mode</strong> for Map tools, choose how much you are told with <strong>Announcements</strong>, and use\n', 'mode</strong> for Map tools, choose how much you are told with <strong>Screen-reader detail</strong>, and use\n', 1),
        ('<h3>Announcements</h3>\n<p>Announcements in Settings, Display, sets what screen readers are told. <strong>Brief</strong> says\n', '<h3>Screen-reader detail</h3>\n<p>Screen-reader detail, in Settings, Display, sets what screen readers are told. <strong>Brief</strong> says\n', 1),
        ("<p>Choose who says the cues and how much they say. Start ride starts at once, in Plan and Go, with RouteMaker's\n", "<p>Choose who says the cues and how much they say. Start ride starts at once, in Plan and Go, with the app's\n", 1),
        ('<desc id="fig-a11y-cues-d">On Full, a turn is said well before it, again close to it, and at the turn. On Stoker, each turn is said once ahead and as it happens, with busy crossings and stops. On Quiet, nothing is said until you arrive, and you can ask Where am I? at any time.</desc>\n', '<desc id="fig-a11y-cues-d">On Full, a turn is said well before it, again close to it, and at the turn. On Turns only, each turn is said once ahead and as it happens, with busy crossings and stops. On Quiet, nothing is said until you arrive, and you can ask Where am I? at any time.</desc>\n', 1),
        ('<text class="tb" x="10" y="101" text-anchor="start">Stoker</text>\n', '<text class="tb" x="10" y="101" text-anchor="start">Turns only</text>\n', 1),
        ('<desc id="fig-a11y-cues-n-d">On Full, a turn is said well before it, again close to it, and at the turn. On Stoker, each turn is said once ahead and as it happens, with busy crossings and stops. On Quiet, nothing is said until you arrive, and you can ask Where am I? at any time.</desc>\n', '<desc id="fig-a11y-cues-n-d">On Full, a turn is said well before it, again close to it, and at the turn. On Turns only, each turn is said once ahead and as it happens, with busy crossings and stops. On Quiet, nothing is said until you arrive, and you can ask Where am I? at any time.</desc>\n', 1),
        ('<text class="tb" x="10" y="174" text-anchor="start">Stoker</text>\n', '<text class="tb" x="10" y="174" text-anchor="start">Turns only</text>\n', 1),
        ("<li><strong>Say cues with</strong>: <strong>My screen reader</strong>, <strong>RouteMaker's\n", '<li><strong>Say cues with</strong>: <strong>My screen reader</strong>, <strong>App\n', 1),
        ('<strong>Stoker</strong>, each turn once ahead and as it happens, with busy crossings and stops, made for\n', '<strong>Turns only</strong>, each turn once ahead and as it happens, with busy crossings and stops, made for\n', 1),
    ],
    'routing': [
        ("reader, RouteMaker's voice, both or neither.</li>\n", 'reader, App voice, both or neither.</li>\n', 1),
    ],
    'using': [
        ("Riding (RouteMaker's voice, saying every turn, until you change them); see\n", 'Riding (App voice, saying every turn, until you change them); see\n', 1),
        ("<strong>Go's ride type</strong>. Kept with your account when you are signed in, otherwise on\n", '<strong>Default ride type</strong>. Kept with your account when you are signed in, otherwise on\n', 1),
        ("<li><strong>Language</strong> (Display): <strong>Phone's language</strong>, the default, <strong>English</strong>\n", '<li><strong>Language</strong> (Display): <strong>Phone default</strong>, the default, <strong>English</strong>\n', 1),
    ],
}


# v0.14.0 (#608, the UI simplification): one name per thing, Settings in Go, Share live, Go round, the ride's
# labelled buttons, popups, and the Help text that moved here. Applied after the hand edits above (HAND).
FIXES = {
    "using": [
        # Go's Menu is Settings, the gear on Go's top bar; Save & load and Reports are at its top.
        ("Layers is on Go&#x27;s top bar; Save and load, Reports and Settings are in Go&#x27;s Menu. In Plan, all of them are on the bottom bar.",
         "Layers and Settings (the gear) are on Go&#x27;s top bar, with Save &amp; load and Reports at the top of Settings. In Plan, all of them are on the bottom bar.", 2),
        (">Bars and Menu</text>", ">Bars and Settings</text>", 2),
        (">Layers, Save and load</text>", ">Layers, Save &amp; load</text>", 2),
        ("""<li><strong>Layers</strong> is on Go's top bar, and <strong>Save and load</strong> is in Go's Menu. In Plan,
both are on the bottom bar.</li>""",
         """<li><strong>Layers</strong> and <strong>Settings</strong> (the gear) are on Go's top bar, and <strong>Save &amp;
load</strong> and <strong>Reports</strong> are at the top of Go's Settings. In Plan, all four are on the bottom bar.</li>
<li>On a phone, Settings, Ride type, Layers, Save &amp; load, Reports and the lists of the nearest places open as a
popup at most one screen high, with Close at the top; Escape, or a tap on the dimmed map, closes it. On a computer
they open in the side panel.</li>""", 1),
        ("Save and load, on Plan's bottom bar or in Go's Menu,", "Save &amp; load, on Plan's bottom bar or at the top of Go's Settings,", 1),
        ("in Go's Menu and Plan's bottom bar, with an", "at the top of Go's Settings and on Plan's bottom bar, with an", 1),
        ("Save and load", "Save &amp; load", 2),
        # Go's chips: Eat (it was Food), Places to see (Sights), Load route (Saved routes).
        ("or press Home, Food, Water or Restroom.", "or press Home, Eat, Water or Restroom.", 2),
        (">a place, or Home, Food,</text>", ">a place, or Home, Eat,</text>", 2),
        ("""<li><strong>Place buttons:</strong> <strong>Home</strong>, <strong>Food</strong>,""",
         """<li><strong>Place buttons:</strong> <strong>Home</strong>, <strong>Eat</strong>,""", 1),
        ("<strong>Sights</strong>, <strong>Saved routes</strong>, <strong>Featured routes</strong>",
         "<strong>Places to see</strong>, <strong>Load route</strong>, <strong>Featured routes</strong>", 1),
        ("<strong>Saved routes</strong> opens the same list as Plan's <strong>Load route</strong>",
         "<strong>Load route</strong> opens the same popup as Plan's <strong>Load route</strong>", 1),
        # Where to?: results nearest the start, a map tap's Route here, New destination.
        ("""Tapping the empty box lists the places you picked recently, once there are some.</li>""",
         """Tapping the empty box lists the places you picked recently, once there are some. Results come nearest the
route's start first (a place whose name matches your words before the rest), each with its area and how far it is in a
straight line: "Dupont Circle, Washington · 0.3 mi (0.5 km)". An address keeps the order the search gives it.</li>
<li><strong>A tap on the map</strong> opens a card for that spot: <strong>Route here</strong> at the top, which
plans a route there in place of any destination before it, then the spot's address, its area and how far away it is,
and a line such as "5 places nearby, shown on the map". A few places within a mile [1.6 km], the nearest of each kind
first (food, water, restrooms, repair, Metro and places to see), are pins on the map: a named place, such as a restaurant, bike shop, sight
or station, carries its name, and water, restrooms and repair stands an icon only. A pin opens the place's own card,
never a route by itself. <strong>List</strong> shows the same places as buttons, for a screen reader or the keyboard,
with <strong>Road info</strong> under them; pressing and holding the map still opens the road card. The map stays live
behind the card, so another tap moves it, and Escape or Close closes it.</li>
<li>With a route on screen, the route comes first and Where to? and the place buttons fold behind <strong>New
destination</strong>.</li>""", 1),
        # Go's route sheet (P1): one Start ride, the plain stress line, one-line weather alerts, Details.
        ("""<li><strong>Transit offer:</strong> on Novice and Nervous,""",
         """<li><strong>The route sheet</strong> ends with <strong>Start ride</strong> and <strong>Share live</strong>,
kept at its bottom edge however far the sheet is pulled up; it is Go's only Start ride. A plain line says how the
route rides, such as "Mostly calm · 1.1 mi on paths and protected lanes · busy road for 0.2 mi", over a bar of its
stress levels and a slim strip for its traffic-free paths and protected lanes; pressing them opens Layers at the
Traffic stress key, and a screen reader hears every level's share. A National Weather Service alert is one line under
the totals, red for a Severe or Extreme one. <strong>Details</strong> has the rest, with the sources behind
<strong>Data sources</strong>.</li>
<li><strong>Transit offer:</strong> on Novice and Nervous,""", 1),
        # Go's ride types (P3).
        ("""<li><strong>Ride types:</strong> Go shows the commuting types as buttons; <strong>More ride
types</strong> lists every type in groups, with a search box. A star puts a type you use first, and is
kept with your account when you are signed in.</li>""",
         """<li><strong>Ride types:</strong> Go shows them as one row of buttons that scrolls sideways: the one in use
first, then your default, the starred ones and the transit ones. A button whose sliders you moved says
"(changed)". <strong>Ride type &amp; settings</strong> lists every type in four groups, Common, Transportation,
Adventure and Group, with a search box, and closes once you pick one. A star puts a type you use first, and is kept
with your account when you are signed in. The route's climb figure opens the ride settings at the Hills slider. After
a change, a short line says what it did to the route, such as "Re-planned: flatter, 3 min less."</li>""", 1),
        # Errors (P13).
        ("""RouteMaker as the destination.</li>""",
         """RouteMaker as the destination.</li>
<li><strong>When something goes wrong</strong>, Go keeps the trip on screen and says what to do next: "No route to
Union Station with this ride type. Try another ride type." With location blocked, the start line says "Location off.
Type a start, or allow location in site settings." Offline, the last route stays, with "Offline: showing your last
route.", and is planned again once you are back online.</li>""", 1),
        # Roam: Nearby (the Detour button), roads ahead on one line, Large text and 311.
        ("""up to three roads ahead, within
about half a mile [800 m], each with how far it is in a straight line and its stress level.""",
         """up to three roads ahead, within
about half a mile [800 m], each on one line with how far it is in a straight line, such as "13th St NW · 0.1 mi
(0.2 km)", and its stress level as a color swatch (in words for a screen reader). Railways and tunnels are left
out.""", 1),
        ("""nothing is sent.</li>
<li><strong>Detour</strong> has four buttons,""",
         """nothing is sent.</li>
<li><strong>Nearby</strong> (the Detour button) has four buttons,""", 1),
        ("""<strong>Ride here</strong> starts an ordinary ride there, and
ending that ride brings you back to roaming.</li>""",
         """<strong>Ride here</strong> starts an ordinary ride there, and
ending that ride brings you back to roaming.</li>
<li><strong>Large text</strong> and <strong>311</strong> work as they do in a ride; Roam's 311 logs the road you are
on, the next one when it is close, and the spot.</li>""", 1),
        ("<li><strong>Broadcast</strong>, a round button, shares a link", "<li><strong>Share live</strong>, a round button, shares a link", 1),
        ("except when you search for a Detour or ride to one", "except when you search Nearby or ride to a place it finds", 1),
        ("<strong>Restroom</strong>, <strong>Food</strong> and", "<strong>Restroom</strong>, <strong>Eat</strong> and", 2),
        ("matched against Find\nfood's places to eat", "matched against the\nEat sheet's places to eat", 2),
        # Plan (P8, P10, P12): Help's two lines, Tips, the loop's box, points' streets, one Undo/Route/Clear set.
        ("""opens a short how-to, the four-line summary of how RouteMaker works, links to these pages, and the
map's credits. It starts closed.""",
         """opens two lines, "Where to? Search or tap a chip, then Start ride." and "Line colors: green calm → red busy."
(on a phone; a computer says to click the map, and adds a line on accessibility mode), then links to these pages, the map's credits and the app's version. It starts closed. Plan's <strong>Tips</strong>
has short editing tips: taps and press-and-hold on a phone, the keys on a computer.""", 1),
        ("the map. Up to 25 points in all.</li>",
         "the map: in Plan, the first tap or search is the start (on a loop, the start and finish), then the end; what later\ntaps add is below. Up to 25 points in all. Each shows its street or neighborhood under its name.</li>", 1),
        ("""<strong>Best order</strong> to put the stops in the order that
rides best;""",
         """<strong>Best order</strong> to put the stops in the order that
rides best, weighing riding time, traffic stress and hills as the route does;""", 1),
        ("Plan starts as a <strong>loop</strong>: the first point is the start and finish,",
         "Plan starts as a <strong>loop</strong>: the first point, in the box that reads <strong>Start and finish\n(loop)</strong>, is the start and finish,", 1),
        ("""Ctrl+Shift+Z or Ctrl+Y). <strong>More</strong> has Reset and Clear.</li>""",
         """Ctrl+Shift+Z or Ctrl+Y). They, <strong>Route</strong> and <strong>Clear</strong> (the bin) are on the bar over
the map; <strong>Reset</strong> is the planner's own button.</li>""", 1),
        ("turning it on during a loop turns the loop off. See", "turning it on during a loop turns the loop off, and \"Loop off.\" shows under the bar. See", 1),
        ("""directions, elevation and junctions before you go.</p>""",
         """directions, elevation and junctions before you go. On a phone it is a sheet with Go's handle: drag it down to
see the map.</p>""", 1),
        ("<strong>Elevation and climbs</strong>, <strong>Stress and",
         "<strong>Elevation and climbs</strong> (its key behind <strong>Key</strong>), <strong>Stress and", 1),
        ("""download as text),""",
         """download as text, and the route's notices in one closed line before step 1, such as "8 alerts on this
route"),""", 1),
        # The ride screen (P4): Go round, the labelled rail, Reroute and Keep going, Done, Keep riding.
        (">Road closed</text>", ">Go round</text>", 2),
        ("Start ride for turn cues, re-routes and the Road closed button.", "Start ride for turn cues, re-routes and the Go round button.", 2),
        ("End ride  |  Road closed", "End ride  |  Go round", 2),
        ("The ride screen has End ride and Road closed across the top;", "The ride screen has End ride and Go round across the top;", 2),
        ("Round buttons on the map&#x27;s right edge are Where am I?, Large text, Broadcast, Detour, 311 and More.",
         "Round buttons down the map&#x27;s right edge, each with a word under it: Locate (Where am I?), Text (Large text), Share live, Detour, 311 and More.", 2),
        (">Where am I?</text>", ">Locate</text>", 2),
        (">Large text</text>", ">Text</text>", 2),
        (">Broadcast</text>", ">Share live</text>", 2),
        ("""<figcaption>What each button does is in the list below.</figcaption>""",
         """<figcaption>Each button's word is under it; what each does is in the list below.</figcaption>""", 1),
        ("""The screen is kept on while you
ride.</li>""",
         """The screen is kept on while you
ride; where the browser can't, a line says "Screen may sleep: keep it on.", with the phone's own steps behind
<strong>How</strong>. Roam shows it too.</li>
<li>The round buttons down the right edge each have a word under it: <strong>Locate</strong> (Where am I?),
<strong>Text</strong> (Large text), <strong>Share live</strong>, <strong>Detour</strong>,
<strong>Dock</strong> on a bikeshare ride, <strong>311</strong> and <strong>More</strong>. Where the words don't fit, as with Large text on,
each becomes a pill with its word beside the icon. A screen reader hears each by its full name.</li>""", 1),
        ("<li><strong>Broadcast</strong> sends a <strong>Share ride</strong> link, as Broadcast beside Start does",
         "<li><strong>Share live</strong> sends a <strong>Share ride</strong> link, as Share live beside Start does", 1),
        ("""Roam, Plan
and rides without Broadcast keep the riders count as a button of its own""",
         """Roam, Plan
while watching a ride, and rides without Share live keep the riders count as a button of its own""", 1),
        ("""<strong>Detour here</strong> on a place it lists""",
         """Each place it lists leads with its name, how far it is, and whether it is ahead or behind; once you
have picked a kind, its buttons give way to the kind and <strong>Change</strong>. The places are lettered A, B, C
in the list and as pins on the map while the menu is open; a row's <strong>Show on map</strong> closes the menu,
keeping the list, and shows the place with you on the map, and <strong>Where am I?</strong> or 30 seconds left alone
goes back to following you. Roam's Nearby does the same. <strong>Detour here</strong> on a place it lists""", 1),
        ("""<li><strong>Road closed</strong> plans a way round from where you are: "Road closed. Finding a way""",
         """<li><strong>Go round</strong> (a screen reader hears "Go round: road closed ahead") plans a way round from where you are: "Road closed. Finding a way""", 1),
        ("""<strong>More</strong> opens a row of round buttons to its left. <strong>Less traffic</strong> (a car with a
down arrow) and <strong>Fewer hills</strong> (a mountain with a down arrow)""",
         """<strong>More</strong> opens a column of round buttons above it, each with a word under it.
<strong>Less traffic</strong> (Calmer, a car with a down arrow) and <strong>Fewer hills</strong> (Flatter, a
mountain with a down arrow)""", 1),
        ("the row", "the column", 4),
        ("""<li><strong>Off the route</strong>, RouteMaker plans again from where you are.""",
         """<li><strong>Off the route</strong>, RouteMaker plans again from where you are, and <strong>Reroute</strong>
and <strong>Keep going</strong> appear just under End ride and Go round, as big as they are.""", 1),
        ("""Re-plan from here, Road closed, Less traffic,""", """Reroute, Go round, Less traffic,""", 1),
        ("""<strong>Keep the planned
route</strong> stops that""", """<strong>Keep going</strong>
stops that""", 1),
        ("It is not asked after Undo\non the ride summary", "It is not asked after Keep riding\non the ride summary", 1),
        ("""within 12 hours of the route's last change offers
<strong>Resume ride</strong>,""",
         """within 12 hours of the route's last change asks, for example,
"Resume your ride to Union Station?": <strong>Resume ride</strong>""", 1),
        ("""<li><strong>End ride</strong> shows the ride summary; <strong>Undo</strong> picks the ride back up,""",
         """<li><strong>End ride</strong> is slid to the end ("Slide to end ››"); a tap on it says how. Once you arrive, the
turn card reads "Arrived:" and the place, and End ride becomes a filled <strong>Done</strong>. Either shows the ride
summary, which leads with where, how far and how long, with the elevation chart and the stress under
<strong>Details</strong>; <strong>Keep riding</strong> picks the ride back up,""", 1),
        # Share live (it was Broadcast) everywhere, and the group ride's question asked at the start.
        ("&quot;Broadcast link copied. Paste it to your riders:", "&quot;Live link copied. Paste it to your riders:", 1),
        ("""says "Following the leader's broadcast. If you hear no
directions,""", """says "Following the leader live. If you hear no
directions,""", 1),
        ("""backing out still counts as sent: Broadcast starts the broadcast,""", """backing out still counts as sent: Share live starts the broadcast,""", 1),
        ("""<li>When the link opens, it asks once whether to <strong>show me as a dot</strong>, and your role:""",
         """<li>As your ride starts (Start ride, Share live, or a leader's link), never while you plan, it asks once whether to <strong>show me
as a dot</strong> and, if you lead, your role:""", 1),
        ("""<li><strong>Send alert</strong>, a large yellow button, sends""",
         """<li><strong>Send alert</strong>, a large yellow button shown while you ride (and on a computer watching the
ride), sends""", 1),
        ("""<li>Only the leader is asked about closures on the route.""",
         """<li>On a phone, once a leader's link has started your ride, one big sheet offers the shared route:
<strong>Download GPX</strong>, <strong>Send to Garmin</strong> or <strong>Send to Wahoo</strong> where that
account is connected, and <strong>Just ride</strong>. It is shown once for each ride you join, never to the
leader. What it sends is not checked for closures: those are the leader's to weigh.</li>
<li>Only the leader is asked about closures on the route.""", 1),
        ("Once you send it, your ride starts and you are its leader.", "Once you send it, your ride starts and you are its leader. No account is needed, to lead or to follow.", 1),
        ("Broadcast", "Share live", 13),
        # Find food is the Eat sheet (P2, P7, P12); the road panel is Road info.
        ("""<li>Plan's map has a <strong>Find</strong> button that opens <strong>Food</strong>,
<strong>Water</strong> and <strong>Places to see</strong>. <strong>Find food</strong>
has Crab, Coffee, Pizza, Tacos, Ice cream and Farm stands, near you or in the map's view.</li>""",
         """<li>Plan's map has a <strong>Find</strong> button that opens <strong>Eat</strong>,
<strong>Water</strong> and <strong>Places to see</strong>. <strong>Eat</strong> has a search box and one sideways row
of Crab, Coffee, Pizza, Tacos, Ice cream, Farm stands and Grocery, near you; once you move the map, <strong>Search this
area</strong> looks there instead. Grocery lists the grocery stores nearest the route's start. Where a place's hours
are known, they read as "Open now · closes 10 PM", here and in the other lists of places. Each row in Eat and in the
Water, Restroom and Metro lists has <strong>Show on map</strong>; on a phone it closes the popup and keeps the
lettered pins, which stay until another sheet opens.</li>""", 1),
        ("""<li>The road's name, its stress level and why, in words.</li>""",
         """<li><strong>Road info</strong>: the road's name, its stress level and why, in words, its speed and whether
bikes may ride it.</li>""", 1),
        # P9: ride types' names and descriptions go through the translations too.
        ("Ride type names and descriptions and these guides are still in English.",
         "Ride type names and descriptions are in Spanish too; these guides are still in English.", 1),
        # v0.14.0 (#607): 21 languages; Spanish everywhere, the other 19 in Go, Ride, Roam and Settings.
        ("""<strong>Phone default</strong>, the default, <strong>English</strong>
or <strong>Español</strong>, kept on this device. It changes the app's words and the voice (Spanish cues are said
in US Spanish). The route's own sentences come in Spanish too, in Go and Plan:""",
         """<strong>Phone default</strong>, the default, or one of 21 languages, each named in its own words:
English, Spanish (Español), and Amharic, Arabic, Bengali, Cantonese, Farsi, French, Haitian Creole, Hindi, Indonesian,
Japanese, Korean, Mandarin, Pashto, Portuguese, Russian, Thai, Tigrinya, Turkish and Vietnamese. Kept on this device.
Every language but English is a first draft, waiting for a native speaker's check. Arabic, Farsi and Pashto are
written right to left, and the page turns round for them.</li>
<li><strong>Spanish</strong> covers the whole app. It changes the app's words and the voice (Spanish cues are said
in US Spanish). The route's own sentences come in Spanish too, in Go and Plan:""", 1),
        ("""Ride type names and descriptions are in Spanish too; these guides are still in English. Choosing a different language reloads the page.</li>""",
         """Ride type names and descriptions are in Spanish too; these guides are still in English. Choosing a different language reloads the page.</li>
<li><strong>The other 19 languages</strong> cover Go, Ride, Roam and Settings; Plan stays in English. The route's
own sentences from the server, such as the Directions and the hazard lines, stay in English, and where the phone
has no voice for the language (Amharic or Tigrinya on many phones) the cues are shown in the language and spoken in
English.</li>""", 1),
        # Map layers is Layers; High contrast is only in Settings.
        ("the same switch as Topo lines in Map layers,", "the same switch as Topo lines in Layers, Trails and terrain,", 1),
        # Place to see, not sight; Repair's line.
        ("bike shop, sight\nor station", "bike shop, place to see\nor station", 1),
        ("food, water, sight or station card", "food, water, station or place-to-see card", 1),
        ("<li><strong>Repair stands and bike shops</strong> (Go's More, Repair) lists the nearest.</li>",
         "<li><strong>Repair</strong> (in Go's More) lists the nearest repair stands and bike shops.</li>", 1),
        # Share live, not broadcast.
        ("Following someone's Roam broadcast, it passes on their link.", "Following someone's Share live link from Roam, it passes it on.", 1),
        ("while\nyou broadcast, when", "while\nyou share live, when", 1),
        ("or Roam for a Roam broadcast,", "or Roam for a link shared live from Roam,", 1),
        ("broadcast links included", "Share live links included", 1),
        ("Share live starts the broadcast,", "Share live starts sharing,", 1),
        # Garmin and Wahoo are connected in Settings' Account tab.
        ("Garmin connected in Settings</a>", "Garmin connected in Settings, Account</a>", 1),
        ("Wahoo is connected\nin Settings</a>", "Wahoo is connected\nin Settings, Account</a>", 1),
        # Settings' three tabs.
        ("""<p>Settings holds My Go, the riding and display settings, the app install, and your account.""",
         """<p>Settings has three tabs: <strong>Riding</strong> (My Go first), <strong>Display</strong> and
<strong>Account</strong> (the app install and About too).""", 1),
    ],
    "accessibility": [
        # Go's Menu is Settings, the gear; Settings has three tabs.
        ("planner; in Go, the Menu.</li>", "planner; in Go, the Settings gear on the top bar.</li>", 1),
        ("""the Menu. The
riding settings are under Riding and the rest under Display.""",
         """the Settings gear on the top bar. It has three tabs: the
riding settings are under Riding and the rest under Display, and Account has your account.""", 1),
        ("in Go, it is the Menu.", "in Go, it is the Settings gear.", 2),
        (">Go: Menu</text>", ">Go: Settings</text>", 2),
        # The ride's labelled buttons, Share live, Go round, Keep riding.
        ("<strong>Large text</strong> button (Aa)", "<strong>Large text</strong> button (Text)", 1),
        ("A screen reader hears each <strong>Broadcast</strong> button", "A screen reader hears each <strong>Share live</strong> button", 1),
        ('"QR code for the broadcast link"', '"QR code for the live link"', 1),
        ("a leader's Share ride or Broadcast link", "a leader's Share ride or Share live link", 1),
        ("""says "Following the
leader's broadcast. If you hear no directions,""", """says "Following the
leader live. If you hear no directions,""", 1),
        ("""<li><strong>End ride</strong> and <strong>Road closed</strong> have larger text, and stay on one line on
the narrowest phones.</li>""",
         """<li><strong>End ride</strong> and <strong>Go round</strong> have larger text, and stay on one line on
the narrowest phones; off the route, <strong>Reroute</strong> and <strong>Keep going</strong> sit just under them, as
big. The round buttons down the right edge have a word under each (Locate, Text, Share live, Detour, 311, More), and a
screen reader hears each by its full name, such as "Go round: road closed ahead".</li>""", 1),
        ("""The elevation chart and the stress bar each have a text
version beside them. The summary stays until you choose Done or Undo.""",
         """The elevation chart and the stress bar, under <strong>Details</strong>, each have a text
version beside them. The summary stays until you choose Done or Keep riding.""", 1),
        ("Six settings in two sections of one page.", "Six settings under two of Settings' three tabs, Riding and Display.", 1),
        ("and then says so; you can turn it off there. Map layers says where it is.</li>",
         "and then says so; you can turn it off there. It is in Settings, Display, under Accessibility mode.</li>", 1),
        ("""<td>Phone default, English or Español: the app's words, the route's sentences and the voice.""",
         """<td>Phone default or one of 21 languages, all but English first drafts. Spanish: the whole app, the route's
sentences and the voice. The other 19: Go, Ride, Roam and Settings, with Plan and the route's sentences in English,
and the cues spoken in English where the phone has no voice for the language; Arabic, Farsi and Pashto read right to
left.""", 1),
        ("""readers<sup class="cite"><a href="#ref-3" aria-label="source 3">[3]</a></sup>. Street names sit on a white outline""",
         """readers<sup class="cite"><a href="#ref-3" aria-label="source 3">[3]</a></sup>. Vietnamese and Turkish use the device's own fonts, as
Atkinson Hyperlegible lacks some of their letters, and the other scripts (Arabic, Chinese, Ge'ez and the rest) take
the device's fonts for their letters. Street names sit on a white outline""", 1),
    ],
    "routing": [
        ("Saved routes get an alert when one affects them.", "Routes saved to your account get an alert in My routes when one affects them.", 1),
        ("and the Road closed button during a ride.", "and the Go round button (road closed ahead) during a ride.", 2),
        (">Road closed (in a ride)</text>", ">Go round (in a ride)</text>", 2),
        ("<li><strong>Road closed</strong> in a ride marks the road ahead closed", "<li><strong>Go round</strong> in a ride marks the road ahead closed", 1),
        ("take. On ride types that skip dirt trails, Road closed on a dirt trail", "take. On ride types that skip dirt trails, Go round on a dirt trail", 1),
        ("Undo picks\nthe ride back up", "Keep riding picks\nthe ride back up", 1),
        ("Tapping a food, sight, repair or water stop, or a lettered stop,", "Tapping a stop for food, water, repair or a place to see, or a lettered stop,", 1),
    ],
    "stress": [
        ("any dirt trail. Road closed on a dirt trail", "any dirt trail. Go round on a dirt trail", 1),
        ("switch, in Map layers and in Settings, changes", "switch, in Settings, Display, changes", 1),
        # #622: short links the trail rules close are reopened, ridden or walked.
        ("""or yet on weekend rides.</p>""", """or yet on weekend rides.</p>
    <p>From the next map update, a short link of 500 ft [150 m] or less that the trail rules alone close
    (a path kept for mountain bikes, a natural surface, an untagged park path, a footpath for walkers, a faint line,
    a hiking route or grade, a farm track or a work site) opens again where it joins ways open to bikes at
    both ends, one of them a trail or a public street. A paved or untagged one is ridden. A dirt, rough or
    hiking-rated one, or one kept for mountain bikes, is walked, and the directions say to walk your bike; Gravel,
    Mountain Goat and Mountain Bike still ride one kept for mountain bikes. Private, military, golf, zoo, informal and
    singletrack paths, and any signed no bicycles, stay closed.</p>""", 1),
    ],
    "architecture": [
        ("When you connect Garmin or Wahoo in Settings, the server", "When you connect Garmin or Wahoo in Settings, Account, the server", 1),
        ("Settings lists each connected assistant", "Settings, Account, lists each connected assistant", 1),
    ],
    "trails": [
        # #620: Mountain Bike shows trails at every zoom; the panel and card say which scale set the level.
        ("Trails show from zoom 12. While they", """Trails show from zoom 12. In the Mountain Bike ride type
they show at every zoom: below zoom 12 each is one thin solid line in its level's color (Not rated in dark brown),
with no white edge or dashes. While they""", 1),
        ("""<li><strong>Difficulty:</strong> its level, or "Not rated: no difficulty is mapped for this trail."</li>""",
         """<li><strong>Difficulty:</strong> its level and the scale that set it, such as "S2", "IMBA 2", "S2 and IMBA 2
(rated on both scales)" or "IMBA 3 (also rated S2, easier)", or "Not rated: no difficulty is mapped for this trail."
Until the next map update it reads "S2 or IMBA 2".</li>""", 1),
        ("Pressing Road closed on a dirt trail", "Pressing Go round on a dirt trail", 1),
    ],
    "ride-types": [
        # The cargo assist note that Plan's slider (i) no longer shows in full (P8).
        ("""Electric assist
switches to the e-bike map and a faster pace, but hills still count.""",
         """Electric assist
switches to the e-bike map and a faster pace, but hills still count: a loaded cargo bike's motor rarely makes a climb
easy. With a strong motor, move the hills slider toward Fastest yourself.""", 1),
    ],
    "mass-ride": [
        # P6: Go's one capacity line, the two figures from one profile, the junction cards' corkers.
        ("""it twice: on the flat and with the hills. A dashed line""",
         """it twice: on the flat and with the hills, both read from the same samples, so the figure with the hills is never
above the flat one. Go's route sheet gives a Mass Ride one line, its narrowest point and corkers, adding "Figures cover
DC only." where part of the route is outside DC, and the figures under <strong>Details</strong>. A dashed line""", 1),
        ("""<li><strong>Corker load.</strong> How many corkers are holding junctions at once,""",
         """<li><strong>Corker load.</strong> Each junction's card, and the Junctions fold, says how many it takes:
"Cork this junction: 2 corkers". The chart shows how many corkers are holding junctions at once,""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V140:
        return html
    for old, new, n in HAND.get(name, []) + FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
