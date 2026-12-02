"""The stress ratings page. Its levels list, cost table, stress chart and plain-text sources are held
by frontend/src/lib/stressPage.test.ts and the a11y suite, so the hand-written page is kept and the
ratings sections from How RouteMaker works are spliced into it."""
import re
from html import escape

import common
import glance
import content
import sources
from common import LazyRefs, PAGES

R = LazyRefs(sources.ENTRIES)
c = R.c
K = content.make(c)
BASE = open(__file__.replace("stress.py", "stress_base.html")).read()
# v0.12.3 (#484): the beta notice links the public Discord for reports.
if common.V123:
    _old = """person who gave you access to RouteMaker. If the beta notice shows a
      "Report a problem" link, use that."""
    assert _old in BASE
    BASE = BASE.replace(_old, """person who gave you access to RouteMaker, or use the Discord link in the beta
      notice (the "Beta" button in the map's corner).""")

# v0.10.2 (#318): the Capitol grounds' walks are open, as the circle parks' are.
# The 2026-10-22 map (20adec44) carries the Capitol grounds rule (#318).
_CAP_WHEN = " The walks" if common.V124 else " From the next map update, the walks"
CAPITOL = (_CAP_WHEN + ", paths and plazas on the US Capitol grounds, in the Senate\n"
           "      Parks and round Union Square are open to bikes too, as the Capitol Police Board's rules allow"
           + c("capitolregs") + ".\n      Steps, closed courtyards, dirt paths and the passages through and under the buildings stay\n"
           "      closed.") if common.RELEASE >= (0, 10, 2) else ""
# v0.12.4 (mallgrounds.py): the Washington Monument grounds' and Constitution Gardens' walks open.
MALL = (lambda: f""" From the next map update, the walks on the Washington Monument grounds and in
      Constitution Gardens, including the Vietnam Veterans Memorial grounds, are open to bikes too. The
      Monument's plaza, the Vietnam Veterans Memorial wall, the Three Soldiers, the Vietnam Women's
      Memorial, the 56 Signers' island, the Tidal Basin's shore walks and any walk that runs into a memorial
      stay closed, because the National Mall's rules have you walk your bike through the memorials and
      along the Tidal Basin{c('namacomp')}. A path that only ends at a memorial is open.""") \
    if common.V124 else (lambda: "")
# v0.12.5 (#538): a multi-lane road the rider gives way to is priced by its traffic.
if common.V125:
    _old = """    the District, Maryland or Virginia (see <a href="#sources">Sources</a>).</p>
"""
    assert _old in BASE
    BASE = BASE.replace(_old, _old + """    <p>A road you give way to (at a stop sign on your side, or where nothing is mapped and your road is
    no busier) with two or more through lanes each way, or three or more on a one-way, is priced by its
    traffic rather than its bike lane where that is higher: LTS 3 above 20 mph [32 km/h], and LTS 4 from 30
    mph [48 km/h] unless a count shows 8,000 vehicles a day or fewer and it is under 35 mph [56 km/h]. Its color on the map does not change,
    and the warning still names the map's level (see <a href="/about/routing.html#junctions">Routing</a>).</p>
""")
# v0.12.5 (#536, needs the next map update): trailhead parking aisles routed as links.
AISLE_LINKS = (""" From the next map update, a public parking aisle with no bicycle tag, at most 500 ft
      [150 m] long, that joins the dead end of a trail to a road or path within 260 ft [80 m] is routed the
      same way, so a trail that starts in a parking lot is joined to the road beside it.""" if common.V125 else "")
moved = f"""
  <section>
    <h2 id="which-rating">Which rating wins</h2>
    <p>Several sources can rate the same road. RouteMaker uses the first one that does, in this
    order:</p>
    {K["fig_priority"]}
    <ol>
      <li><strong>Community input.</strong> Corrections from riders and from RouteMaker's owner, for
      reasons such as fast drivers, poor sightlines or a dangerous merge. Each one is approved by hand;
      none is applied automatically.</li>
      <li><strong>Local agency ratings.</strong> Montgomery County Planning's Bicycle Level of Traffic
      Stress{c('moco')} and DDOT's Bicycle Level of Traffic Stress in the District{c('ddot')}. A county
      knows its roads better than a state does.</li>
      <li><strong>State agency ratings.</strong> Maryland DOT State Highway Administration's statewide
      ratings{c('mdot')}, read from its adjusted score.</li>
      <li><strong>The LTS formula.</strong> RouteMaker's own rating from OpenStreetMap{c('osm')} and
      street facts, described below. It rates every road the same way on both sides of every county and
      state line.</li>
    </ol>
    {K["agency"]}
    <h3 id="local-wins">Why the local agency wins</h3>
    <p>Inside Montgomery County both the county and the state rate many of the same roads. They mostly
    agree, but where they differ the county is usually the stricter one, and usually closer to how the
    road feels:</p>
    {K["fig_compare"]}
    <ul>
      <li><strong>Rural roads upcounty</strong> (about 120 mi [190 km]), such as Peach Tree, Sugarland and
      Comus Roads: Maryland's formula scores an unstriped, low-traffic road LTS 1; the county rates many
      of them LTS 3 or 4. RouteMaker's own rural floor would not call them LTS 1 either.</li>
      <li><strong>Busy arterials</strong> (about 72 mi [116 km]), such as Darnestown Road, Georgia Avenue
      and Great Seneca Highway: Maryland says LTS 4; the county says 5, which RouteMaker reads as
      4.5 from the next map update.</li>
      <li>Where Maryland is stricter, as on Beach Drive (Maryland 4, the county 2), the county's rating
      still wins, and both show in the road panel.</li>
    </ul>
    {K["agency_compare_section"]}<h3 id="test-cases">Test cases</h3>
    <p>The roads where the two agencies disagree most are kept as test cases. Whenever the ratings or
    the matching change, these are the roads checked first: a wide gap is either a real difference in
    method, which the table explains, or a sign that two different roads were matched. Only 5.6 mi
    [9.0 km] of road differ by three levels (Maryland 2, the county 5), and most of that is matching,
    not method. Inside the county the county's level is used in every case.</p>
    {K["extremes"]}
    <p>Arlington's and Alexandria's maps are used for comparison only. Alexandria's recorded speed
    limits{c('alexandria')} feed the formula as street facts.</p>
  </section>

  <section>
    <h2 id="places">What each place tells us</h2>
    <p>Every jurisdiction publishes different data, so the evidence behind a rating changes when you
    cross a line. The District publishes the most: its own stress ratings, street-by-street records of
    speed, lanes and bike lanes, traffic counts, pavement condition and its own closure feeds.
    Montgomery County publishes its own ratings. The rest of Maryland has the state's ratings on state
    roads only. Virginia publishes no stress ratings RouteMaker can use, so every Virginia road is rated
    by the formula from OpenStreetMap and traffic counts.</p>
    {K["places"]}
    <ul>
      <li>The source can change mid-street. On Connecticut Avenue, DDOT's rating stops at the District
      line and the county's starts; the road panel names the source of each piece.</li>
      <li>Where there is less agency data, ratings lean on OpenStreetMap tags and cautious defaults, so a
      rating there is likelier to be a little strict, and corrections from riders matter more.</li>
      <li>DC's records win over OpenStreetMap for the same fact in the District, because the District
      updates them, many weekly.</li>
    </ul>
  </section>

  <section>
    <h2 id="formula">The formula in detail</h2>
    <p>Where no correction or agency rates a road, RouteMaker rates it from the published LTS
    tables{c('furth')}, written fresh from the tables rather than copied from another tool:</p>
    {K["fig_steps"]}
    <p>Where no speed limit is mapped, "town" means inside a 2020 Census urban area{c('census')}, and the
    District's default is its legal 20 mph [32 km/h]{c('ddot20')}. An unpaved rural road is read at no
    more than 30 mph [48 km/h], and a narrow or winding rural road with no traffic count at 25 mph
    [40 km/h].</p>
    {K["fig_mixed"]}
    {K["fig_lane"]}
    <p>A paved shoulder at least 4 ft [1.2 m] wide is read like a bike lane, and never worse than having
    none. On a road with one lane each way and no bike facility, traffic counts{c('counts')} move the
    level: 1,500 vehicles a day or fewer lowers it one level, and 8,000 or more raises it one level.
    Without a bike facility, trunk, primary and secondary roads are at least LTS 3, and tertiary roads
    at least LTS 2.</p>
  </section>

  <section>
    <h2 id="special">Special cases</h2>
    <p>A few kinds of road get a rule of their own: rural roads are never LTS 1, rural expressways are LTS 4.5, motorways and some side-path roads are Avoid, and some DC park paths are open to bikes.</p>
    <ul>
      <li><strong>Rural roads are at least LTS 2.</strong> LTS 1 is meant for children, and a rural road
      open to cars never qualifies, however quiet. Trails and roads closed to cars are not affected.</li>
      <li><strong>Quiet rural roads are not overrated.</strong> RouteMaker does not push a lightly used
      rural or gravel road to high stress on a default speed limit alone; it lowers a rating only for a
      clear reason, such as agency data or what riders report.</li>
      <li><strong>Rural expressways are LTS 4.5.</strong> A posted 50 mph [80 km/h] or faster expressway
      outside a town is very high stress, but often there is no way around it. The same road in a town
      is Avoid.</li>
      <li><strong>Motorways</strong> are closed to bikes unless signed open. One signed open to bikes is
      Avoid.</li>
      <li><strong>"Use the side path" roads</strong> (OpenStreetMap's <code>bicycle=use_sidepath</code>)
      are Avoid only where the side path is actually mapped beside them; otherwise they are rated like
      any other road.</li>
      <li><strong>Parking aisles and driveways open to bikes</strong> are treated as ordinary service
      roads and usable for routing. From the next map update they are drawn on the map too.{AISLE_LINKS}</li>
      <li><strong>DC park paths.</strong> Paths in DC's circle parks (Dupont, Logan and others) are open
      to bikes, and sidewalks on National Park Service land in the Central Business District and on the
      Capitol grounds are exempt from the District's sidewalk ban. At memorials where you must walk, such
      as the Martin Luther King Jr. and Franklin Delano Roosevelt memorials, routes take you there and
      you walk the last bit.{CAPITOL}{MALL()}</li>
    </ul>
  </section>

  <section>
    <h2 id="not-ratings">What never changes a rating</h2>
    <p>Scenery, pavement, hills, hazard reports and junction costs can change what a route costs, but never a road's stress level.</p>
    <ul>
      <li><strong>Scenic roads.</strong> The Scenic layer (Montgomery County Rustic Roads, Maryland
      Scenic Byways, the East Coast Greenway, U.S. Bicycle Routes, covered bridges) is off by default
      and never changes a rating or a route.</li>
      <li><strong>Pavement.</strong> DC's Pavement Condition Index{c('pci')} makes a rough DC street cost
      a little more to ride; it never changes the street's stress level.</li>
      <li><strong>Hills.</strong> The Hills slider and the climb layer change effort, not stress.</li>
      <li><strong>Hazard reports</strong> on Mass Ride appear only on the Mass Ride map, after
      review.</li>
      <li><strong>Junction costs</strong> are added when a route is planned (see
      <a href="/about/routing.html#junctions">Routing</a>); they never change a road's level.</li>
    </ul>
  </section>
"""

s = BASE
# The version the page describes, as on every other page.
s = s.replace('<footer>\n  <p><a href="/">', f'<footer>\n  <p>Part of RouteMaker\'s documentation. It describes version {common.VERSION}.</p>\n  <p><a href="/">', 1)
if common.V11:
    # v0.11.0 (#308): starting on a dirt trail no longer opts in; riding one opens all of them.
    old = ("    one you are on, or put a stop or via point on, is routed along, with the dirt trails joined to it.\n")
    assert s.count(old) == 1
    s = s.replace(old, "    a stop, via point or end you put on one is routed to along it, and along the dirt trails joined\n"
                  "    to it. Starting on one is not enough, as whether it is rideable depends on the weather. Once you\n"
                  "    are riding a dirt trail, or your route takes you onto one, every re-route on that ride may use\n"
                  "    any dirt trail. Road closed on a dirt trail during a ride keeps the rest of that ride off dirt\n"
                  "    trails.\n")
if common.V11:
    # v0.11.0 (#330): gravel grey, dirt in an earth tone (the exact shade may still change).
    old = "      road out of the calmest level.</li>\n"
    assert s.count(old) == 1
    s = s.replace(old, "      road out of the calmest level. On the map, gravel and other unpaved surfaces not mapped\n"
                  "      as rough are grey. Dirt, grass and other natural surfaces, and rutted tracks, are\n"
                  "      earth-toned. Both are darker when busier and have a dotted center line. The legend has a\n"
                  "      Gravel row and a Dirt row. Your route's line and its elevation chart use the same colors,\n"
                  "      and the route's sections say gravel or dirt in words.</li>\n")
if common.V320:
    # v0.32.0 (#1501; the owner, 2026-11-30): grey sidewalks, then "Sidewalks should generally only be shown when routed on".
    old = "      and the route's sections say gravel or dirt in words.</li>\n"
    assert s.count(old) == 1
    s = s.replace(old, "      and the route's sections say gravel or dirt in words. A sidewalk shows only on a route that\n"
                  "      rides it, or where it is the only link between trails; routes still count its level.</li>\n")
if not common.V11:
    s = s.replace('a dark circle with an amber "!" marks it', "an amber triangle marks it")
# The shared stylesheet, for the figures and tables, plus the rules only this page uses.
style = re.search(r"<style>(.*?)</style>", s, re.S).group(1)
own = "\n".join(l for l in style.split("\n") if re.match(r"\s*(\.levels|\.note|\.planned|nav ul|\.lead)", l))
s = s.replace(style, common.CSS + own + "\n")
# The documentation menu.
nav = common.nav_items("stress")
s = re.sub(r'(<nav class="docs" aria-label="RouteMaker documentation">\n  <ul>\n).*?(\n  </ul>)', lambda m: m.group(1) + nav + m.group(2), s, flags=re.S)
# The next page in reading order.
if common.V11:
    old = "    closed way can be reopened by hand when there is evidence that bikes may use it.</p>\n"
    assert old in s
    s = s.replace(old, old.replace("</p>\n", "") + "\n"
        "    From the next map update three more kinds are closed. A farm or forest track (OpenStreetMap's\n"
        "    <code>highway=track</code>) is closed when nothing shows it is public: no route number, no tag\n"
        "    opening it, no name, not on a bike or hiking route and not mostly inside a park. That is about\n"
        "    1,500 mi [2,500 km] of tracks, no longer drawn in stress colors. Golf course cart paths, walks and drives are\n"
        "    closed, as is a mapped cart path anywhere. Public streets, their sidewalks, numbered roads, ways on\n"
        "    a bike route or tagged open to bikes, and trails that run on beyond the course stay open.\n"
        "    Zip-line courses (<code>highway=via_ferrata</code>) were never routed and are no longer drawn\n"
        "    in stress colors either.</p>\n", 1)
if common.V12:
    # v0.12.0 (#383): airports closed like other working sites.
    old = "    in stress colors either.</p>\n"
    assert s.count(old) == 1
    s = s.replace(old, old.replace("</p>\n", "") + "\n"
        "    Airports are closed too, as working sites: their service roads, tracks and airfield paths are no longer\n"
        "    routed or drawn, while public streets and the trails past them, such as the Mount Vernon Trail,\n"
        "    stay open. Worn paths mapped as informal are usually closed, but from the next map update a short\n"
        "    one, 160 ft [50 m] or less, that links the dead end of a street or bike path to another way open\n"
        "    to bikes, at least one of them a path, and that nothing else closes, is walked instead: routes may use it and say to walk your bike there.</p>\n", 1)
if common.V124:
    # The 2026-10-22 map (20adec44) carries the track, golf and zip-line closures (#351, #355, #360);
    # the airport closures (#383) wait for the next one.
    for old, new in (("    From the next map update three more kinds are closed. A farm",
                      "    Three more kinds are closed. A farm"),
                     ("    Airports are closed too, as working sites:",
                      "    From the next map update, airports are closed too, as working sites:")):
        assert s.count(old) == 1
        s = s.replace(old, new)
s = s.replace("</main>", common.next_link("stress") + "\n</main>", 1)
# The contents.
s = s.replace(
    '      <li><a href="#rating">How a road gets its rating</a></li>\n',
    '      <li><a href="#rating">How a road gets its rating</a></li>\n'
    '      <li><a href="#which-rating">Which rating wins</a></li>\n'
    '      <li><a href="#places">What each place tells us</a></li>\n'
    '      <li><a href="#formula">The formula in detail</a></li>\n'
    '      <li><a href="#special">Special cases</a></li>\n'
    '      <li><a href="#not-ratings">What never changes a rating</a></li>\n',
)
s = s.replace(
    '<a href="/about/how-it-works.html#which-rating">How RouteMaker works</a> explains\n    the order, with a diagram.',
    '<a href="#which-rating">Which rating wins</a> explains\n    the order, with a diagram.',
)
s = s.replace(
    "      <li>A route will never get busier just because you asked it to avoid\n      hills.</li>\n    </ul>\n  </section>\n",
    "      <li>A route will never get busier just because you asked it to avoid\n      hills.</li>\n    </ul>\n"
    "    <p><a href=\"/about/routing.html\">Routing</a> lists everything else a route pays for, with a worked\n    example.</p>\n  </section>\n",
)
assert "routing.html\">Routing</a> lists" in s
# v0.11.0 (#352): the popular bike corridors' band and the drawing priority; DDOT's 2020 layer gives way
# where a bike facility is mapped.
if common.V11:
    old = "    The dash patterns stay the same.</p>\n  </section>\n"
    assert s.count(old) == 1
    s = s.replace(old, old + "\n  <section>\n"
                  '    <h2 id="popular">Popular corridors</h2>\n'
                  "    <p>From the next map update, the busiest bike corridors have a soft cyan band under them, wider\n"
                  "    for busier ones. The line inside keeps its own color, so the band shows where riders most likely\n"
                  "    go and the line still says how stressful it is. The band never changes a rating or a route.</p>\n"
                  "    <p>The corridors are modelled from a year of Capital Bikeshare trips" + c("cabitrips") + ": each\n"
                  "    trip's two docks are joined by a route over RouteMaker's streets, so they are not traced from\n"
                  "    where riders went. Well-known routes, such as the Rock Creek Trail, the Capital Crescent, the\n"
                  "    Mount Vernon Trail, Q and R Streets and Pennsylvania Avenue, are added by hand and always get the\n"
                  "    widest band. The legend has a <strong>Popular corridor</strong> row, and with High contrast the\n"
                  "    band is stronger.</p>\n"
                  "    <p>Where lines cross, the calmer road is drawn on top: LTS 1 over LTS 2, and both over the busy\n"
                  "    roads. Among lines at the same level, an off-road path goes on top, then a protected lane, a\n"
                  "    painted lane and a long calm street. In the city, bike lane markings on busy roads wait for\n"
                  "    zoom 14, except on the popular corridors. During a ride the band is hidden and busy roads fade\n"
                  "    further, so your route and the calm streets beside it stand out.</p>\n  </section>\n")
    if common.V12:
        # v0.12.0 (#383): no band; a corridor keeps its width in a city grid and is named like a long trail.
        for a, b in (
            ("    <p>From the next map update, the busiest bike corridors have a soft cyan band under them, wider\n"
             "    for busier ones. The line inside keeps its own color, so the band shows where riders most likely\n"
             "    go and the line still says how stressful it is. The band never changes a rating or a route.</p>\n",
             "    <p>The busiest bike corridors stand out in their own line. In a city the map builds up as a road\n"
             "    map does for cars: the busier corridors are among the first lines drawn, at zoom 12, the others\n"
             "    join at zoom 13, and every corridor is drawn over the plain streets of its level. The well-known corridors, such as Q Street, R Street and\n"
             "    Pennsylvania Avenue, are named at zoom 10 and 11 as the long trails are, from the next map update\n"
             "    (closer in, the base map names them). A\n"
             "    corridor never changes a rating or a route.</p>\n"),
            ("    widest band. The legend has a <strong>Popular corridor</strong> row, and with High contrast the\n"
             "    band is stronger.</p>\n",
             "    busiest class.</p>\n"),
            ("are added by hand and always get the\n", "are added by hand and always count in the\n"),
            ("    zoom 14, except on the popular corridors. During a ride the band is hidden and busy roads fade\n",
             "    zoom 14, except on the busier popular corridors. During a ride busy roads fade\n"),
        ):
            assert s.count(a) == 1, a
            s = s.replace(a, b)
    s = s.replace('      <li><a href="#rating">How a road gets its rating</a></li>\n',
                  '      <li><a href="#popular">Popular corridors</a></li>\n'
                  '      <li><a href="#rating">How a road gets its rating</a></li>\n', 1)
    old = "      knows its roads better than a state does.</li>\n"
    assert moved.count(old) == 1
    moved = moved.replace(old, "      knows its roads better than a state does. DDOT's ratings date from 2020, before many of\n"
                          "      the District's newer bike lanes, so from the next map update, where a bike lane or path is\n"
                          "      mapped and DDOT rated the road busier than the formula does, the formula's rating is used.\n"
                          "      But a painted lane on a road DDOT rated above LTS 2.5 is never rated calmer than LTS 2.5,\n"
                          "      since paint on a busy road may still be stressful. The road panel says which rating is used\n"
                          "      and why.</li>\n")
# The moved sections, after How a road gets its rating.
anchor = '    <p>Ratings are updated with each weekly map data update.</p>\n  </section>\n'
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + moved)
# The half-step table, and links to the new pages.
s = s.replace("    map, a half step looks like the level below it. From zoom 15 it adds a dash\n    in the color of the level above.</p>\n",
              "    map, a half step looks like the level below it. From zoom 15 it adds a dash\n    in the color of the level above.</p>\n    " + K["halfsteps"] + "\n")
s = s.replace("    elevation chart it shows riders per minute and the corker load instead of the stress chart.</p>\n",
              "    elevation chart it shows riders per minute and the corker load instead of the stress chart.\n    <a href=\"/about/mass-ride.html\">Mass Ride</a> explains its method.</p>\n")
anchor = '  <nav aria-labelledby="contents-heading">'
assert s.count(anchor) == 1
s = s.replace(anchor, glance.panel(glance.stress(), """<ul>
<li>Six levels: LTS 1, which suits children, to LTS 4 for the most traffic-tolerant riders, then 4.5 and
Avoid for the worst roads, with half steps between.</li>
<li>The first source that rates a road wins: community corrections, then a local agency, then the state
agency, then RouteMaker's own formula.</li>
<li>The level colors the map and sets what a road costs a route. Hills, pavement and scenery never
change it.</li>
<li>Riders can suggest a level from the road panel; every suggestion is reviewed by hand.</li>
</ul>""", 'How the levels become a route: <a href="/about/routing.html">Routing</a>. What each ride type '
    'accepts: <a href="/about/ride-types.html">Ride types</a>.') + "\n\n" + anchor)
s, refs = R.finish(s, plain=True)
# Numbered sources, plain text like the rest of the list.
items = "".join(f'      <li id="ref-{n}">{v}</li>\n' for n, v in refs)
src_list = re.search(r'(<h2 id="sources">Sources</h2>\s*<ul>\n)(.*?)(    </ul>)', s, re.S)
s = s[: src_list.end(2)] + items + s[src_list.end(2):]
s = s.replace("</style>", common.FOLD_CSS + common.GLANCE_CSS + "</style>", 1)
html = common.fold(s)
