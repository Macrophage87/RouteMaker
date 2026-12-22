"""v0.47.0 docs audit fixes (2026-12-22, Stephen: "Send a team to fix all of them"), area: other.

Accuracy fixes from the 2026-12-22 docs audit's reports and the owner's writing
standard: each section a short plain paragraph, a diagram where it helps, and an expand box with full
technical detail and numbered citations.

Pages: how-it-works, accessibility, acknowledgements, welcome, android-beta. Every figure checked against
the code on the release branch:
- Ratings: the re-rate agent applies agreed re-rates overnight (core/rerate_agent.py apply_agreed,
  APPLY_PER_NIGHT 150); the weekly rebuild is paused (settings.WEEKLY_REBUILD_PAUSED), so the pages say
  "map update"; anyone can suggest a level (core/signed_out_suggestions.py, DAILY_MAX 10).
- Closures: work zone feeds for Maryland and Virginia only where served (core/workzones.py FEEDS), read
  every 5 minutes (config/procrastinate.py WORK_ZONES_CRON); the closure agent reads its pages every hour
  (CLOSURE_AGENT_CRON) and places closures with OpenStreetMap's Nominatim (routemaker/osm_place.py).
- Sharing: AES-GCM 256 from a 128-bit secret through HKDF (frontend/src/lib/rideSeal.ts); kept in memory
  2 minutes (core/ride_presence.py DOT_TTL_S, KEEP_S).
- Feedback: posted to the project's Discord (core/feedback.py).
- Accessibility: TIER_SHAPES (frontend/src/stressStyle.js), the 3:1 and CIEDE2000 floors
  (stressContrast.test.ts), the 7:1 shield floor (darkMap.test.ts), IDLE_RECENTRE_MS 30 s, ESTIMATE_MS 30 s,
  COMPASS_GIVE_UP_MS 2 min, RIDE_LABEL_SCALE 20/15, the Live Update request (RideCuePlugin.java).
"""

import re

import common
import sources
from common import NARROW_LH, arrow, box, figure, lts_cell, path_arrow, text


def c(*nums: int) -> str:
    """An in-text citation in the pages' "(n)" form (v430 _parenthetical)."""
    links = ", ".join(f'<a href="#ref-{n}" aria-label="Source {n}">{n}</a>' for n in nums)
    return f'<span class="cite">({links})</span>'


def add_refs(html: str, first: int, keys: list) -> str:
    """Append numbered items, from `first`, to the page's Sources list."""
    m = re.search(r'(<h2 id="sources">Sources</h2>\n<ol class="refs">\n.*?)(\n</ol>)', html, re.S)
    assert m, "no Sources list"
    assert f'<li id="ref-{first - 1}">' in m.group(1) and f'<li id="ref-{first}">' not in m.group(1), first
    items = "".join(f'\n  <li id="ref-{first + i}">{sources.cite_all(k)}</li>' for i, k in enumerate(keys))
    return html[: m.end(1)] + items + html[m.end(1):]


def more(title: str, body: str) -> str:
    return f'<details class="more"><summary>More: {title}</summary>\n<div class="more-body">\n{body}\n</div></details>\n'


# ---- how-it-works: figures ---------------------------------------------------------------------

def _overview() -> str:
    F = "overview"
    w = []
    w.append(box(10, 20, 160, 54, ["Map data", "OpenStreetMap"]))
    w.append(box(10, 86, 160, 54, ["Street facts", "speeds, counts, lanes"]))
    w.append(box(10, 152, 160, 54, ["Riders' input", "suggestions, surveys"]))
    for y in (47, 113, 179):
        w.append(arrow(F, 172, y, 218, 95))
    w.append(box(220, 50, 180, 90, ["AI raters", "set each road's level;", "a second rater checks"], "bx"))
    w.append(arrow(F, 310, 142, 310, 188))
    w.append(box(220, 190, 180, 74, ["Map update", "every road: LTS 1 to 4,", "4.5 or Avoid"], "bxa"))
    w.append(box(450, 40, 170, 58, ["Stress map", "colors and dashes"]))
    w.append(box(450, 144, 170, 58, ["Route finder", "Valhalla"]))
    w.append(box(450, 248, 170, 58, ["Live closures", "work zones, alerts"]))
    w.append(arrow(F, 402, 212, 448, 72))
    w.append(arrow(F, 402, 232, 448, 172))
    w.append(box(670, 144, 160, 58, ["Your route", "Go, Plan, Ride"], "bxa"))
    w.append(arrow(F, 622, 173, 668, 173))
    w.append(path_arrow(F, "M622,277 L645,277 L645,190 L668,190"))
    w.append(box(10, 240, 160, 58, ["Agency ratings", "MoCo, DDOT, MDOT SHA"]))
    w.append(path_arrow(F, "M172,269 L190,269 L190,316 L436,316 L436,84 L448,84", dashed=True))
    w.append(text(312, 310, "shown beside ours, never used", "ts", "middle"))
    Fn = F + "-n"
    lh = NARROW_LH
    n = []
    for i, (a, b) in enumerate([("Map data", "OpenStreetMap"), ("Street facts", "speeds, counts, lanes"),
                                ("Riders' input", "suggestions, surveys")]):
        y = 8 + i * 58
        n.append(box(42, y, 268, 50, [a, b], lh=lh))
        n.append(f'<path class="ar" d="M42,{y + 25} L24,{y + 25}"/>')
    n.append(path_arrow(Fn, "M24,33 L24,180"))
    n.append(box(10, 184, 300, 74, ["AI raters", "set each road's level;", "a second rater checks"], lh=lh))
    n.append(arrow(Fn, 160, 260, 160, 280))
    n.append(box(10, 284, 300, 74, ["Map update", "every road: LTS 1 to 4,", "4.5 or Avoid"], "bxa", lh=lh))
    n.append(arrow(Fn, 82, 360, 82, 380))
    n.append(arrow(Fn, 237, 360, 237, 380))
    n.append(box(10, 384, 145, 54, ["Stress map", "colors, dashes"], lh=lh))
    n.append(box(165, 384, 145, 54, ["Route finder", "Valhalla"], lh=lh))
    n.append(box(10, 462, 145, 54, ["Live closures", "work zones"], lh=lh))
    n.append(arrow(Fn, 237, 440, 237, 540))
    n.append(arrow(Fn, 82, 518, 82, 540))
    n.append(box(10, 544, 300, 54, ["Your route", "Go, Plan, Ride"], "bxa", lh=lh))
    n.append(box(10, 618, 300, 54, ["Agency ratings", "shown beside ours, never used"], lh=lh))
    return figure(
        F, "From map data to your route",
        "Map data from OpenStreetMap, street facts such as speeds, lanes and traffic counts, and riders' input go "
        "to AI raters, who set each road's level; a second rater checks big changes. Each map update carries every "
        "road's level, LTS 1 to 4, 4.5 or Avoid, into the stress map and the route finder (Valhalla). The route "
        "finder and live closures give your route in Go, Plan or a ride. Agency stress ratings are shown beside "
        "ours but never used.",
        # Shown at about 0.8 of its size on a desktop page: small text at 13 so it stays readable.
        840, 330, "\n".join(w).replace('class="ts"', 'class="ts" style="font-size:13px"'),
        'The whole system in one picture. The <a href="/about/architecture.html">architecture page</a> has the detail.',
        narrow=(680, "\n".join(n)),
    )


def _calm_miles() -> str:
    F = "calm-miles"
    rows = [
        (1, "Quiet street: 1 mi", "costs 1 calm mile"),
        (4, "Busy LTS 4 road: 1 mi", "costs about 13 to 16 calm miles"),
    ]
    w, n = [], []
    for i, (lvl, lab, cost) in enumerate(rows):
        y = 20 + i * 54
        w.append(lts_cell(20, y, 300, 36, lvl, lab))
        w.append(arrow(F, 326, y + 18, 372, y + 18))
        w.append(text(380, y + 23, cost, "t"))
        ny = 10 + i * 84
        n.append(lts_cell(10, ny, 300, 40, lvl, lab))
        n.append(text(10, ny + 66, cost, "t"))
    y = 20 + 2 * 54
    w.append(box(20, y, 300, 36, ["Crossing an LTS 4 road at a stop sign"], text_cls="tb"))
    w.append(arrow(F, 326, y + 18, 372, y + 18))
    w.append(text(380, y + 23, "adds about 0.76 calm mile", "t"))
    n.append(box(10, 178, 300, 40, ["Crossing an LTS 4 road at a stop sign"], text_cls="tb", lh=NARROW_LH))
    n.append(text(10, 244, "adds about 0.76 calm mile", "t"))
    return figure(
        F, "Calm miles: how a route adds up its cost",
        "A mile of quiet street costs 1 calm mile. On the Default ride type a mile of busy LTS 4 road costs about "
        "13 to 16 calm miles, as if it were that much longer. Crossing an LTS 4 road from a stop sign adds about "
        "0.76 calm mile. The route with the fewest calm miles wins.",
        640, 180, "\n".join(w),
        "The Default ride type. Other ride types weigh busy roads more or less.",
        narrow=(260, "\n".join(n)),
    )


def _rating_flow() -> str:
    F = "rating-flow"
    w = [
        box(10, 30, 150, 70, ["All our data", "map, counts, speeds,", "riders' input"]),
        arrow(F, 162, 65, 196, 65),
        box(198, 30, 150, 70, ["AI rater", "starts from the", "LTS tables"]),
        arrow(F, 350, 65, 384, 65, label="big change", lx=367, ly=24),
        box(386, 30, 150, 70, ["Second rater", "checks it,", "skeptically"]),
        arrow(F, 538, 65, 572, 65),
        box(574, 30, 120, 70, ["The level", "with a Why line"], "bxa"),
        box(386, 120, 308, 46, ["Agency ratings: shown beside it, never used"]),
    ]
    lh = NARROW_LH
    n = [
        box(10, 8, 300, 54, ["All our data", "map, counts, speeds, riders"], lh=lh),
        arrow(F + "-n", 160, 64, 160, 84),
        box(10, 88, 300, 54, ["AI rater", "starts from the LTS tables"], lh=lh),
        arrow(F + "-n", 160, 144, 160, 164),
        text(170, 158, "big change", "ts"),
        box(10, 168, 300, 54, ["Second rater", "checks it, skeptically"], lh=lh),
        arrow(F + "-n", 160, 224, 160, 244),
        box(10, 248, 300, 54, ["The level", "with a Why line"], "bxa", lh=lh),
        box(10, 318, 300, 54, ["Agency ratings", "shown beside it, never used"], lh=lh),
    ]
    return figure(
        F, "How a road gets its level",
        "An AI rater reads all the data held for a road and sets its level, starting from the published LTS tables. "
        "A big change from the tables goes to a second, skeptical rater. The level carries a Why line. Agency "
        "ratings are shown beside it but never used.",
        704, 176, "\n".join(w),
        "The raters and the second check are Claude, an AI model made by Anthropic.",
        narrow=(380, "\n".join(n)),
    )


HIW_START = '<h2 id="which-rating">Which rating wins</h2>'
HIW_END = '<h2 id="more">How it is built, and who made it possible</h2>'


def _hiw_body() -> str:
    return f"""<h2 id="which-rating">Which rating wins</h2>
<p>AI raters set each road's level from all the data we hold: the map, traffic counts, speeds, lanes, bike
lanes and riders' input. They start from the published LTS tables and explain any change. Big changes get a
second, skeptical review. County and state ratings are shown beside ours but never used.</p>
{_rating_flow()}
{more("Which rating wins", f'''<ul>
<li>The raters are Claude, an AI model made by Anthropic. The road panel's Why line gives each rater's reasons.
A road not yet rated takes the level the LTS tables give it {c(1, 2)}.</li>
<li>Montgomery County's, DDOT's and Maryland SHA's ratings (<a href="/about/acknowledgements.html#data">sources</a>)
are shown beside ours on the road panel, but never used as the level, and the raters don't see them. One
exception: a road Maryland SHA rates 5 (bicycles prohibited) stays closed to bikes.</li>
<li>Each night a rater looks again at up to 150 roads whose facts changed (our default, unmeasured), and a second rater
checks each answer. Where the two agree, the new level goes on the live map that night, with no map update, and the
change is logged. A road whose OpenStreetMap way was edited in the last 14 days waits, so a mistaken edit can be put
right first (our default, unmeasured) {c(7)}.</li>
<li>Every place publishes different data, so the evidence behind a rating changes when you cross a county or state line:
<a href="/about/stress.html#which-rating">which rating wins and why</a>,
<a href="/about/stress.html#places">what each place tells us</a>.</li>
</ul>
<p>From the next map update, every road in the region has also been rated again from all the data RouteMaker
holds, and each rating that differed from an agency's, the tables' estimate or the map was checked by skeptical
reviewers. Where an agency rates a road differently, the road panel shows both and says why: <a href="/about/stress.html#review">the 2026 review of every road</a>.</p>''')}
<h2 id="routing">From ratings to a route</h2>
<p>A route is chosen by adding up costs in "calm miles". A mile of quiet street counts as 1. A busier
mile counts as more, as if it were longer. Busy junctions cost extra too. The route with the fewest calm miles
wins.</p>
{_calm_miles()}
{more("From ratings to a route", f'''<ul>
<li><strong>Per mile, by level</strong> (Default ride type, at its starting slider): LTS 1 costs 1, LTS 3 about
2.9 to 5.8, LTS 4 about 13 to 16 calm miles. Faster and wider roads of a level cost more within its range. These are
our figures, set from route-choice studies, not measured on riders here {c(5)}.</li>
<li><strong>Junctions</strong>: each movement through a junction (across, a left, straight on along the busiest road)
is rated on the same scale. Below 2.5 it costs nothing (owner's choice), except a crossing or left rated 2 where you
give way to traffic that does not stop: about 0.08 calm mi [400 ft]. From 2.5: about 0.15 calm mi at 2.5, 0.30 at 3,
0.53 at 3.5, 0.76 at 4, 1.4 at 4.5 and 2 at 5 (our defaults, unmeasured). Rush hour multiplies these {c(6)}.</li>
<li><strong>Ice and snow</strong>: on icy days, descents, bridges and riders' snow and ice reports cost more
(<a href="/about/routing.html#ice">Ice and snow</a>).</li>
<li>More: <a href="/about/routing.html#costs">what each level costs</a>,
<a href="/about/routing.html#penalties">everything a route pays for</a>,
<a href="/about/routing.html#junctions">junctions</a> and
<a href="/about/routing.html#example">a worked example</a>.</li>
</ul>''')}
<h2 id="ride-types">Ride types</h2>
<p>Your ride type and the traffic slider decide how much extra distance a calmer road is worth, how fast
you are assumed to ride, and how hills and surfaces count. They change the costs, never the ratings.
More: <a href="/about/ride-types.html">every ride type compared</a>.</p>
{more("Ride types", f'''<ul>
<li>A mile of LTS 4 costs about 2.1 to 2.3 calm miles on Fast, 5.4 to 6.3 on Road Bike and Group Ride, 13 to 16 on
Default, Gravel and E-bike, and 16 to 19 on Tandem and Cargo Bike with passengers. The slider moves these up or
down {c(5)}.</li>
<li>Four ride types use methods of their own. <a href="/about/mass-ride.html">Mass Ride</a>, for a large group that
takes the lane, plans by how many riders a road can carry and where corkers are needed, not by traffic stress.
<a href="/about/trails.html">Mountain Bike, Mountain Goat and Gravel</a> seek trails, climbs or unpaved roads, using
trail ratings and elevation.</li>
</ul>''')}
<h2 id="closures">Closures</h2>
<p>Real closures move a route: Maryland and Virginia work zones, police and city alerts, county and town closures,
and road and trail alerts from parks and agencies. Closures a reviewer confirms count too. DC's planned-work
permits never move a route.</p>
{more("Closures", f'''<ul>
<li><strong>Feeds</strong>: Maryland's and Virginia's work zones, in the national Work Zone Data Exchange format,
read every 5 minutes {c(9)}; Maryland's county and town closures and Montgomery County's own road closures, every
15 minutes; DC police advisories and AlertDC; DDOT's project advisories and Purple Line construction updates, mapped
by a reviewer.</li>
<li><strong>Pages with no feed</strong>: an AI agent (Claude) reads park, county and state pages every hour, such as
the Fairfax County Park Authority's park alerts, county public works pages, FDOT District One RoadWatch in Southwest
Florida, WV511 and PennDOT District 9 detours. Only a page whose text changed is read again. Each closure it finds is
placed on the map with OpenStreetMap's place search; one it cannot place is left out, never guessed {c(8)}.</li>
<li><strong>Never move a route</strong>: DC's TOPS permits and planned work (Plan's Potential closures layer), and
National Park Service alerts, shown as park-wide notes. Where the hourly agent can place a closure an alert names,
that stretch is closed like any other.</li>
<li>Closed sites, such as military bases and secured federal compounds, are shaded on the map and marked "No public
access". A route to a point inside one goes to the site's nearest gate.</li>
<li>More: <a href="/about/routing.html#closures">closures</a>.</li>
</ul>''')}
<h2 id="riding">While you ride</h2>
<p>Turn cues come before each turn. If you leave the route, RouteMaker plans on from where you are, in the
direction you are heading. Sharing a ride live from the app is end-to-end encrypted: see
<a href="/privacy">Privacy</a>.</p>
{more("While you ride", f'''<ul>
<li><strong>Cues</strong>: the first about 27 seconds before a turn, the second about 10 seconds before, and "now" at
the turn. More: <a href="/about/routing.html#riding">while you ride</a>.</li>
<li><strong>Live sharing</strong> (Share ride, Share live, Group Ride and Mass Ride): the link carries a 128-bit
secret after the #, which a browser never sends to a server. Each phone derives an AES-GCM 256-bit key from it
(HKDF, SHA-256) and seals its position, alerts and the leader's path before sending. The server passes on only the
sealed text, keeps it in memory, never on disk or in a log, and drops it after 2 minutes {c(10)}.</li>
<li>A ride link from a ride post, or one an AI assistant planned or opened, has a key the server keeps, so the
server can read that ride: <a href="/privacy">Privacy</a> has the detail.</li>
</ul>''')}
<h2 id="corrections">Corrections and community input</h2>
<p>Map data is not always right. Anyone can suggest a level from the road panel, signed in or not. A person
reviews every suggestion before it changes the map. The 311 button helps you report a street problem to the city.</p>
{more("Corrections and community input", f'''<ul>
<li>A suggestion from someone not signed in keeps no account, address or location trail; each device may send
up to 10 a day and one per road, and e-mail addresses and phone numbers are taken out of its words {c(11)}. See
<a href="/privacy">Privacy</a>.</li>
<li>The nightly re-rates (above) change a level only where two AI raters agree, and each change is logged.</li>
<li>Each map update comes with a report of every rating that changed, by county, before the new map goes live.</li>
<li>The 311 button, and Log for 311 when you right-click a road, add a problem to your 311 checklist in Reports,
under the website that takes it.</li>
<li>More: <a href="/about/stress.html#corrections">corrections</a> and
<a href="/about/stress.html#report">reporting a wrong rating</a>.</li>
</ul>''')}
"""


HOW_IT_WORKS = [
    ("Southwest Florida. They keep\nyou away from heavy traffic.",
     "Southwest Florida. Its routes keep\nyou away from heavy traffic.", 1),
    # The 4.5 row's limits are RouteMaker's own (src/routemaker/stress.py BUSY_RURAL_HIGHWAY_AADT,
    # FAST_MULTILANE_MIN_MPH), not the literature's.
    ("""<p>More: <a href="/about/stress.html#levels">the levels and how they look on the map</a>,""",
     """<p>LTS 1 to 4 come from the research <span class="cite">(<a href="#ref-1" aria-label="Source 1">1</a>, <a href="#ref-2" aria-label="Source 2">2</a>)</span>. LTS 4.5, Avoid and the half steps are RouteMaker's own
(owner's choice), and so are the 4.5 limits of 55 mph and 18,000 vehicles a day.</p>
<p>More: <a href="/about/stress.html#levels">the levels and how they look on the map</a>,""", 1),
    ("""<a href="/about/architecture.html">Architecture</a> describes the app, the router and the weekly map
build.""",
     """<a href="/about/architecture.html">Architecture</a> describes the app, the router and how the map is
built.""", 1),
]


# ---- accessibility -----------------------------------------------------------------------------

LABELS_START = " Major trails are named along the line,"
LABELS_END = "8.3:1 on the dark map's black ones."

A11Y_SEEING_MORE = f"""<h3>Line patterns, in detail</h3>
<div class="table-wrap" tabindex="0" role="region" aria-label="Each level's line on the map">
<table>
<caption>Each level's line on the map</caption>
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
<li>The share of the line that is inked, times its width, rises
from LTS 1 to Avoid, so a busier road looks heavier even without color (owner's choice) {c(6)}.</li>
<li>Half steps (1.5, 2.5, 3.5, 4.5) look like the level below, with a dash of the next level's color from street
level.</li>
<li>Each line has a casing, a solid edge under it, so every level is at least 3:1 against every surface of the base
map and the legend's panel: WCAG 1.4.11 Non-text Contrast {c(5)}. A test measures this from the colors
(stressContrast.test.ts) {c(6)}.</li>
<li>High contrast switches to a color-blind-friendly palette. It is tested by simulating protan, deutan and tritan
vision at full severity (Machado and others' model) {c(7)} and holding neighboring levels at least 20 apart in
CIEDE2000 color difference {c(8)}, and LTS 2 and 3 at least 35. Its colors also get darker level by level, by at
least 1.4:1 a step, so the order holds in grayscale (measured, in the same test). The default two-tone colors do not
keep the grayscale order.</li>
<li>Dark colors can save battery; how much depends on the phone's screen {c(9)}.</li>
<li>Route numbers in shields: 7.6:1 on the light map and 8.3:1 on the dark map (measured from the colors; a test
holds them at 7:1 or more, darkMap.test.ts) {c(6)}.</li>
</ul>
<h3>Where map labels sit</h3>
<ul>
<li>"""


A11Y_RIDE_TOP = """<details class="more"><summary>More: During a ride</summary>
<div class="more-body">

<h3>Standards these follow</h3>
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
slider. Sources: WCAG 2.2 <span class="cite">(<a href="#ref-5" aria-label="Source 5">5</a>)</span>.</p>
<p>Where each number comes from: 30 seconds for weak-GPS estimates (our default, unmeasured); 30 seconds for
auto-close and 2 minutes before the compass stops (owner's choices); up to a fifth smaller for End ride and Go round
(our default, unmeasured); the 16 pt floor of the ride summary (owner's choice) and the 20 px floor of the turn card (our default,
unmeasured); ride labels grow by 20/15, the street
names' own step from 15 px to 20 px.</p>
<h3>Before you start</h3>
<ul>
<li>On a day with possible ice or snow, the ice card before Start is read as text: whether the route is adjusted, how
strongly, and why, including whether riders reported snow or ice on the route. The snowflake's report menu is a list
of buttons.</li>
<li>In a browser, RouteMaker asks to keep the screen on during a ride and says so if it can't.</li>
</ul>
<h3>Cues</h3>
<ul"""


def _ride_groups() -> list[tuple[str, str, int]]:
    def h3(before: str, title: str) -> tuple[str, str, int]:
        return (before, f"</ul>\n<h3>{title}</h3>\n<ul>\n{before}", 1)

    return [
        h3("<li><strong>Graphs of the road ahead</strong>", "Graphs and Where am I?"),
        ('about 7:05 AM"). A stop\'s pin on the map is a button named',
         'about 7:05 AM").</li>\n</ul>\n<h3>Stop cards</h3>\n<ul>\n<li>A stop\'s pin on the map is a button named', 1),
        h3("<li>Cues say when the route goes onto a <strong>service road</strong>", "How cues are worded"),
        h3("<li>The <strong>Large text</strong> button (T on a keyboard", "The ride screen"),
        h3("<li>The <strong>compass</strong> button at the map's top left", "Compass"),
        h3("<li>A screen reader hears each <strong>Share live</strong> button", "Sharing a ride"),
        h3("<li>In a ride the map's street names are larger and shortened", "Text and labels in a ride"),
        h3("<li>During a ride or Roam, map cards, the road info and the side menus close", "Auto-close"),
        h3("<li><strong>End ride</strong> is a slider", "Buttons and the end of a ride"),
        ("made for\na blind stoker on a tandem;", "made for\na blind stoker (the rear rider) on a tandem;", 1),
    ]


ACCESSIBILITY = [
    ("""<p>High contrast makes the map and the panels stronger, and the stress map never relies on color
alone: each level has its own dash pattern and width.</p>""",
     """<p>High contrast makes the map and the panels stronger. The stress map, which shows each road's Level of Traffic
Stress (LTS), never relies on color alone: each level has its own dash pattern and width.</p>""", 1),
    ("""<li>All the settings are on the Settings page: in Plan, the last button in the bar at the bottom of the
planner; in Go, the Settings gear on the top bar.</li>
<li><strong>Accessibility mode</strong> turns on <strong>High contrast</strong> (stronger lines, text and
colors), <strong>Large text during a ride</strong> and the keyboard and screen reader map tools together; the
first two, under it, can also be set on their own. It also shows one map scale, in your units, instead of two. <strong>Screen-reader detail</strong> sets how much a
screen reader is told.</li>""",
     """<li>All the settings are in Settings: <a href="#where">where to find it</a>.</li>
<li><strong>Accessibility mode</strong> turns on three things at once: <strong>High contrast</strong>,
<strong>Large text during a ride</strong>, and map tools for keyboard and screen reader. You can then turn the
first two off on their own. It also shows one map scale, in your units, not two.</li>
<li><strong>Screen-reader detail</strong> sets how much a screen reader is told.</li>""", 1),
    ("""<figcaption>The map's own dash patterns, drawn larger here. Each road's level is also said in words in its road panel.</figcaption>""",
     """<figcaption>The map's own dash patterns, drawn larger here. Half steps look like the level below, with a dash of the
next level's color. Each road's level is also said in words in its road panel.</figcaption>""", 1),
    ("from sunset to sunrise, the map included, which also saves battery on most phones.",
     "from sunset to sunrise, the map included, which can save battery (below).", 1),
    ("""<li>In a browser, RouteMaker asks to keep the screen on during a ride and says so if it can't.</li>
<li>On a day with possible ice or snow, the ice card before Start is read as text: whether the route is adjusted, how
strongly, and why, including whether riders reported snow or ice on the route. The snowflake's report menu is a list
of buttons. Not yet: the map's snow and ice report badges cannot be reached with a screen reader.</li>
""", "", 1),
    ("""<li>Cues are said with the phone's own text-to-speech, and location keeps working with the screen
locked, shown by a "Riding with RouteMaker" notification. It never asks for location all the time.</li>""",
     """<li>Cues are said with the phone's own text-to-speech engine, and location keeps working with the screen
locked through a location foreground service, shown by a "Riding with RouteMaker" notification. It never asks for
location all the time (no background location permission) <span class="cite">(<a href="#ref-4" aria-label="Source 4">4</a>)</span>.</li>""", 1),
    ("""update. Off route it says "Off the planned route."</li>""",
     """update. Off route it says "Off the planned route." On Android 16 it asks to be a Live Update, which can also show
on the lock screen and as a chip in the status bar, where the phone allows it <span class="cite">(<a href="#ref-10" aria-label="Source 10">10</a>)</span>.</li>""", 1),
    ("""Android's Picture-in-picture setting for RouteMaker
turns it off.</li>""",
     """Android's Picture-in-picture setting for RouteMaker
turns it off. Android 12 and later start the window on their own; Android 8 to 11 start it when you leave the app
<span class="cite">(<a href="#ref-4" aria-label="Source 4">4</a>, <a href="#ref-11" aria-label="Source 11">11</a>)</span>.</li>""", 1),
    ("""part of the intended audience, and each release is checked in a real browser for focus order, contrast
and screen reader names.</p>""",
     """part of the intended audience. Each release is checked in a real browser.</p>
""" + more("What RouteMaker aims for", """<ul>
<li>The check runs in Chromium against the app with a test server: focus order, Escape, focus going back where it
came from, focus-ring contrast, accessible names, and the credits at 375 px wide, among others. It runs in five
parts in CI, and a release goes out only when the <code>a11y</code> check passes <span class="cite">(<a href="#ref-12" aria-label="Source 12">12</a>)</span>.</li>
<li>Known gaps: the map itself (street names on it are pictures; Road info and Directions say them in words), and the
map's snow and ice report badges, which a screen reader cannot reach yet.</li>
</ul>"""), 1),
]


# ---- acknowledgements ----------------------------------------------------------------------------

ACK = [
    ('<a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/SOURCES.md">docs/SOURCES.md</a>.',
     f'<a href="{sources.repo("docs/SOURCES.md")}">docs/SOURCES.md</a>.', 1),
    ("<td>Traffic counts; traffic signals (HMMS 2023 snapshot, for comparison only); work zones through SmarterRoads</td>",
     "<td>Speed limits, lane counts and traffic counts on state roads; traffic signals (a 2023 snapshot of its signal "
     "inventory, for comparison only); work zones through SmarterRoads</td>", 1),
    ("signalised intersections", "signalized intersections", 1),
    ("which trails are open to bikes, and, once the Florida map is rebuilt, paved surfaces",
     "which trails are open to bikes, and paved surfaces", 1),
    ("30 more county, state, trail and\nforest pages</a>", "dozens more county, state, trail,\nforest and road pages</a>", 1),
    ("<td>Background jobs and the weekly rebuild</td>", "<td>Background jobs, such as reading closures every hour</td>", 1),
    ('<th scope="row">Florida Department of Transportation</th>',
     '<th scope="row"><a href="https://www.arcgis.com/home/item.html?id=4a61f17ab4784202ae10d7d5fb3bf9de">Florida '
     'Department of Transportation</a></th>', 1),
    ('<th scope="row">Montgomery County DOT road closures</th>',
     '<th scope="row"><a href="https://www7.montgomerycountymd.gov/arcgis/rest/services/DOT/Road_Closure_lines/MapServer/0">'
     'Montgomery County DOT road closures</a></th>', 1),
    ('<a href="https://opendata.dc.gov/">DDOT ProTrack+ capital projects</a>',
     f'<a href="{sources.REGISTRY["protrack"].url}">DDOT ProTrack+ capital projects</a>', 1),
    ("(<a href=\"https://pittsburgh.publicbikesystem.net/customer/gbfs/v2/gbfs.json\">GBFS feed</a>)",
     "(<a href=\"https://pittsburgh.publicbikesystem.net/customer/gbfs/v2/gbfs.json\">live bikeshare feed, GBFS</a>)", 1),
    ("NOAA tide predictions (CO-OPS)</a>",
     "NOAA tide predictions (Center for Operational Oceanographic Products and Services, CO-OPS)</a>", 1),
    ("the forecast heat (WBGT)", "the forecast heat (wet-bulb globe temperature, WBGT)", 1),
    ("(for the\nareas of Map for no signal)", "(for the\nareas of Map for no signal, the maps saved for offline use)", 1),
    ("the road panel's Setting line)</td>", "the road panel's Setting line, how built up a place is)</td>", 1),
    ("a long permit that may close a road is a survey spot,", "a long permit that may close a road is a survey spot (a question riders are asked there),", 1),
    # Who the AI agents are, and the place search the closure agent uses.
    ("""<tr><th scope="row"><a href="https://www.nps.gov/subjects/developer/">National Park Service</a></th>""",
     """<tr><th scope="row"><a href="https://www.anthropic.com/">Anthropic</a> (Claude)</th><td>The AI raters, the nightly re-rate agent and the hourly closure agent</td><td>Anthropic's API terms</td></tr>
<tr><th scope="row"><a href="https://nominatim.openstreetmap.org/">OpenStreetMap Nominatim</a></th><td>Finding the places a closure page names, for the closure agent, at most one search a second</td><td>ODbL (OpenStreetMap data); Nominatim usage policy</td></tr>
<tr><th scope="row"><a href="https://www.nps.gov/subjects/developer/">National Park Service</a></th>""", 1),
    ("""<h2 id="notes">Notes</h2>

<details class="more"><summary>Show: Notes</summary>""",
     """<h2 id="notes">Notes</h2>
<p>How credit is given, and why some data is cited but not credited.</p>
<details class="more"><summary>More: Notes</summary>""", 1),
    ("where the owner's review rates an Arlington street differently", "where our review rates an Arlington street differently", 1),
]


def _ack_research(html: str) -> str:
    """Each Research row names its work by a full citation (sources.cite), not a bare linked title."""
    for url, key in [
        ("https://transweb.sjsu.edu/sites/default/files/1005-low-stress-bicycling-network-connectivity.pdf", "mekuria"),
        ("https://peterfurth.sites.northeastern.edu/level-of-traffic-stress/", "furth"),
        ("https://www.oregon.gov/odot/Planning/Documents/APMv2_Ch14.pdf", "odot_apm"),
        ("https://montgomeryplanning.org/wp-content/uploads/2017/11/Appendix-D.pdf", "moco_appd"),
        ("https://www.mdot.maryland.gov/OPCP/MDOT_LTS_Metadata_Methodology_Full.pdf", "mdot_lts_method"),
        ("https://ppms.trec.pdx.edu/media/1307553839HIVYEAW.pdf", "broach"),
        ("https://doi.org/10.1016/j.trc.2016.12.009", "zimmermann"),
        ("https://repository.up.ac.za/bitstream/handle/2263/65159/SkovPetersen_How_2018.pdf?sequence=1", "skov"),
        ("https://doi.org/10.1016/j.trf.2018.06.032", "caviedes"),
        ("https://www.accessmagazine.org/spring-2001/bicyclists-hate-stop-signs", "fajans"),
        ("https://www.trb.org/Main/Blurbs/175169.aspx", "hcm6"),
        ("https://transweb.sjsu.edu/sites/default/files/1711-Fang-Bicycle-Level-of-Stress-Crowdsourced-Route-Satisfaction.pdf", "harvey"),
        (sources.REGISTRY["furth2026"].url, "furth2026"),
        ("https://doi.org/10.17226/22350", "nchrp766"),
    ]:
        m = re.search(r'<tr><th scope="row"><a href="' + re.escape(url) + r'">[^<]*</a></th>', html)
        assert m, url
        cite = sources.cite(key)
        if key == "furth2026":
            cite += " Submitted to the Journal of Transport Geography (manuscript JTRG-D-26-01066); not yet published."
        html = html.replace(m.group(0), f'<tr><th scope="row">{cite}</th>', 1)
    old = "<td>Mass Ride capacity</td>"
    assert html.count(old) == 1
    return html.replace(old, '<td>Lane, parking and door-zone widths in the Mass Ride model. The bicycle-flow studies '
                             'behind Mass Ride capacity are in <a href="/about/mass-ride.html#sources">Mass Ride\'s '
                             'sources</a></td>')


# ---- welcome and android-beta --------------------------------------------------------------------

WELCOME = [
    ("""<p>At your first ride the app may say your phone can stop it. Press""",
     """<p>Android can stop apps in the background to save battery, which silences cues. So at your first ride the
app may ask: press""", 1),
    ("""<li><strong>Something went wrong?</strong> Settings, About, <strong>Send feedback</strong>. No account
needed. Or tell us on <a href="https://discord.gg/Qwz6BEt6gc">Discord</a>.</li>""",
     """<li><strong>Something went wrong?</strong> Settings, About, <strong>Send feedback</strong>. No account
needed. What you write, with details such as the app version, browser and ride type, is posted to the project's
<a href="https://discord.gg/Qwz6BEt6gc">Discord</a>, and nothing is kept on our server: see
<a href="/privacy">Privacy</a>. Or tell us on Discord yourself.</li>""", 1),
]


def _beta_steps() -> str:
    F = "beta-steps"
    steps = [("1. Join", "the testers group"), ("2. Opt in", "on Google Play"), ("3. Install", "the app"),
             ("Stay 14 days", "keep it installed")]
    w, n = [], []
    for i, (a, b) in enumerate(steps):
        x = 10 + i * 160
        w.append(box(x, 20, 136, 58, [a, b], "bxa" if i == 3 else "bx"))
        if i < 3:
            w.append(arrow(F, x + 138, 49, x + 158, 49))
        y = 8 + i * 74
        n.append(box(10, y, 300, 54, [a, b], "bxa" if i == 3 else "bx", lh=NARROW_LH))
        if i < 3:
            n.append(arrow(F + "-n", 160, y + 56, 160, y + 72))
    return figure(
        F, "Joining the Android test",
        "Join the testers group, opt in on Google Play, install the app, then stay in for at least 14 days.",
        650, 98, "\n".join(w), "Three steps, then 14 days in the test.", narrow=(300, "\n".join(n)),
    )


BETA = [
    ("""<p class="lead">RouteMaker is a free, open source route planning and navigation tool for a wide variety of
cycling applications. The Android app is in testing on Google Play, and you can join in three steps.</p>""",
     """<p class="lead">RouteMaker is a free, open source app that plans calm bike routes and talks you through them.
The Android app is in testing on Google Play, and you can join in three steps.</p>""", 1),
    ("""<p class="short"><strong>Please stay in for at least 14 days.</strong> Google lets us release the app to
everyone only after 12 testers have stayed opted in for 14 days in a row, so keep the app installed and
stay in the group until then.</p>""",
     """<p class="short"><strong>Please stay in for at least 14 days.</strong> Google lets a new personal developer account
release an app to everyone only after at least 12 testers have stayed opted in for 14 days in a row
<span class="cite">(<a href="#ref-1" aria-label="Source 1">1</a>)</span>, so keep the app installed and stay in the
group until then.</p>""", 1),
    ("""app.</p>
""",
     """app.</p>

<h2 id="sources">Sources</h2>
<ol class="refs">
  <li id="ref-1">""" + sources.cite("gplay_testing") + """</li>
</ol>
""", 1),
]


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    patches = {
        "how-it-works": HOW_IT_WORKS, "accessibility": ACCESSIBILITY, "acknowledgements": ACK,
        "welcome": WELCOME, "android-beta": BETA,
    }.get(name, [])
    if name == "accessibility":
        patches = patches + _ride_groups()
    for old, new, n in patches:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    if name == "how-it-works":
        html, k = re.subn(r'<figure id="fig-overview".*?</figure>', lambda _: _overview(), html, count=1, flags=re.S)
        assert k == 1
        i, j = html.index(HIW_START), html.index(HIW_END)
        assert html.count(HIW_START) == 1
        html = html[:i] + _hiw_body() + "\n" + html[j:]
        html = add_refs(html, 5, ["rm_presets", "rm_junctions", "rm_rerate_agent", "rm_closure_agent",
                                  ("wzdx_spec", "md_wzdx", "vdot_wzdx"), "rm_ride_seal", "rm_suggestions"])
    elif name == "accessibility":
        # The Fonts bullet keeps the access facts; where labels sit moves to its own heading.
        i = html.index(LABELS_START)
        j = html.index(LABELS_END) + len(LABELS_END)
        labels = html[i + 1:j]
        html = html[:i] + "</li>" + html[j + len("</li>"):]
        old = "a second, rather than smoothly.</li>\n</ul>\n"
        assert html.count(old) == 1
        labels = labels.replace("easy to read: 7.6:1 on the light map's white shields and 8.3:1 on the dark map's black ones.",
                                "easy to read (contrasts above).")
        for start in ("Close in, every path", "Metro and MARC", "Town names", "Parks, nature reserves", "A closed site's",
                      "Every other name", "National Airport's station", "Interstate names"):
            assert labels.count(" " + start) == 1, start
            labels = labels.replace(" " + start, "</li>\n<li>" + start)
        html = html.replace(old, old + A11Y_SEEING_MORE + labels + "</li>\n</ul>\n")
        old = '<details class="more"><summary>More: During a ride</summary>\n<div class="more-body">\n\n\n<ul'
        assert html.count(old) == 1
        html = html.replace(old, A11Y_RIDE_TOP)
        html = add_refs(html, 6, ["rm_stress_style", "machado2009", "sharma2005", "android_darktheme",
                                  "android_live_update", "android_pip", "rm_a11y_check"])
    elif name == "acknowledgements":
        html = _ack_research(html)
    elif name == "android-beta":
        old = "</ol>\n\n<p class=\"short\">"
        assert html.count(old) == 1
        html = html.replace(old, "</ol>\n" + _beta_steps() + "\n<p class=\"short\">")
    return html
