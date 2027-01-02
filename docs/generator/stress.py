"""The stress ratings page. Its layout (its own head and style, each part a <section>) is held by
frontend/src/lib/stressPage.test.ts and the a11y suite.
"""

import agency_compare
from common import FOLD_CSS, GLANCE_CSS, VERSION, Refs, fold, nav_items, next_link, next_map
from figures import stress as fig

# Out here because Python 3.11, which CI runs, takes no nested quotes in an f-string.
PATH_CROSSINGS = next_map("0.56.0", """Until the next map
    update, it also goes up half a level for every 20 points a mile of crossings along it, each street, driveway or
    service road it crosses scoring that road's own level and a slip lane 2 more, and half a level more where it crosses
    a slip lane, never past 4.5. After that, crossings along it are not counted, as junctions are rated on their
    own.""", "Crossings along it are not counted, as junctions are rated on their own.")

REFS = Refs([
    "cabi_trips",
    "moco_lts",
    ("ddot_lts", "ddot_roadway_block"),
    ("mdot_lts", "mdot_lts_method"),
    "osm",
    "alexandria",
    ("ddot_volume", "vdot_volume", "mdot_aadt", "penndot_rms"),
    "tops",
    ("protrack", "dcwater", "wssc"),
    ("mpd", "alertdc", "nps_alerts"),
    "ddot_pci",
    "ddot20",
    ("md_wzdx", "vdot_wzdx", "wzdx_spec"),
    "mdclosures",
    "baltimore",
    "furth",
    "census",
    "capitolregs",
    "pa3508",
    "pa102",
    "balt_sidewalk",
    "phila_sidewalk",
    "namacomp",
    "furth2026",
    "md_speed_law",
    "va_speed_law",
    "wv_speed_law",
    "mekuria",
    "odot_apm",
    "moco_appd",
    "broach",
    "zimmermann",
    "skov",
    "caviedes",
    "rm_junctions",
    ("rm_flow_code", "rm_dcbp_counts"),
    "arlington_bci",
    "ddot_bus_lanes",
    "fhwa_hpms",
])
c = REFS.c


INTRO = f"""  <p class="lead">RouteMaker gives every road and path a traffic-stress rating. The
  rating is how stressful the traffic beside you is likely to feel on a bike. It
  colors the map, and it decides which roads a route prefers. This page explains
  where the ratings come from and how each ride type uses them.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_STRESS}
<ul>
<li>Six levels of traffic stress, on the Level of Traffic Stress (LTS) scale: LTS 1, which suits children, to LTS 4 for the most traffic-tolerant riders, then 4.5 and
Avoid for the worst roads, with half steps between.</li>
<li>A road's level is set by our raters from all its data, riders' input included. Roads not yet rated are estimated{next_map("0.56.0", " from the LTS tables", " by a trained model or the LTS tables")}. Agencies' ratings are shown for comparison only.</li>
<li>Every road in the region has been rated again from all the data RouteMaker holds;
where a new level differed from an agency's, a second reviewer checked it (<a href="#review">The 2026 review</a>).</li>
<li>The level colors the map and sets what a road costs a route. Hills, pavement and scenery never
change it.</li>
<li>Riders can suggest a level from the road panel; every suggestion is reviewed by hand.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How the levels become a route: <a href="/about/routing.html">Routing</a>. What each ride type accepts: <a href="/about/ride-types.html">Ride types</a>.</p>
</div>

  <nav aria-labelledby="contents-heading">
    <h2 id="contents-heading">On this page</h2>
    <ul>
      <li><a href="#levels">The levels</a></li>
      <li><a href="#popular">Popular corridors</a></li>
      <li><a href="#rating">How a road gets its rating</a></li>
      <li><a href="#which-rating">Which rating wins</a></li>
      <li><a href="#review">The 2026 review of every road</a></li>
      <li><a href="#places">What each place tells us</a></li>
      <li><a href="#formula">The starting tables in detail</a></li>
      <li><a href="#special">Special cases</a></li>
      <li><a href="#not-ratings">What never changes a rating</a></li>
      <li><a href="#avoid">Avoid, and roads closed to bikes</a></li>
      <li><a href="#hazards">Cobblestones and rails in the road</a></li>
      <li><a href="#corrections">Corrections</a></li>
      <li><a href="#routes">How ride types and the slider use the ratings</a></li>
      <li><a href="#junctions">Junction warnings</a></li>
      <li><a href="#stress-chart">The stress chart</a></li>
      <li><a href="#mass-ride">Mass Ride</a></li>
      <li><a href="#planned">Half steps</a></li>
      <li><a href="#why-differ">Why our ratings differ from the studies</a></li>
      <li><a href="#report">Reporting a wrong rating</a></li>
      <li><a href="#sources">Sources</a></li>
    </ul>
  </nav>

"""

LEVELS = f"""  <section>
    <h2 id="levels">The levels</h2>
<p>The scale is Level of Traffic Stress (LTS), a widely used four-level scale {c("mekuria", "furth")}, plus RouteMaker's own fifth level, Avoid. Below are the words
    the road panel and legend use. On the map each level also has its own line width and dash, so it reads without
    color. Zoomed out (below zoom 13.5), main paths are solid violet and protected lanes a thinner blue-green, whatever
    their level, and other LTS 1 and 2 lines lose their dashes and surface marks. High contrast keeps them at every
    zoom.</p>    
    <ul class="levels">
      <li>
        <svg width="64" height="14" viewBox="0 0 64 14" aria-hidden="true" focusable="false"><line x1="2" y1="7" x2="62" y2="7" stroke="#2f5d47" stroke-width="5.5"/><line x1="2" y1="7" x2="62" y2="7" stroke="#b3e6e0" stroke-width="3"/></svg>
        <span><strong>LTS 1: Comfortable for everyone.</strong> Trails and paths, and very quiet, slow streets. On the map: a thin, solid pale aqua line with a dark green edge.</span>
      </li>
      <li>
        <svg width="64" height="14" viewBox="0 0 64 14" aria-hidden="true" focusable="false"><line x1="2" y1="7" x2="62" y2="7" stroke="#1a2638" stroke-width="6"/><line x1="2" y1="7" x2="62" y2="7" stroke="#57a06c" stroke-width="3.5" stroke-dasharray="14 3.5"/></svg>
        <span><strong>LTS 2: Fine for adults.</strong> Quiet streets, and streets with a good bike lane. On the map: long green dashes with a dark blue edge.</span>
      </li>
      <li>
        <svg width="64" height="14" viewBox="0 0 64 14" aria-hidden="true" focusable="false"><line x1="2" y1="7" x2="62" y2="7" stroke="#1c1917" stroke-width="9"/><line x1="2" y1="7" x2="62" y2="7" stroke="#f28c28" stroke-width="7"/><line x1="2" y1="7" x2="62" y2="7" stroke="#f3c81a" stroke-width="4.5" stroke-dasharray="9 1.8"/></svg>
        <span><strong>LTS 3: For experienced cyclists.</strong> Busier or faster streets. On the map: short yellow dashes on orange, with a black edge.</span>
      </li>
      <li>
        <svg width="64" height="14" viewBox="0 0 64 14" aria-hidden="true" focusable="false"><line x1="2" y1="7" x2="62" y2="7" stroke="#560a0e" stroke-width="8"/><line x1="2" y1="7" x2="62" y2="7" stroke="#e3261c" stroke-width="5" stroke-dasharray="20 2.5"/></svg>
        <span><strong>LTS 4: High stress: busy, fast traffic.</strong> Wide or fast roads. On the map: very long red dashes on a dark red edge, in a wider line.</span>
      </li>
      <li>
        <svg width="64" height="14" viewBox="0 0 64 14" aria-hidden="true" focusable="false"><line x1="2" y1="7" x2="62" y2="7" stroke="#1c1917" stroke-width="12"/><line x1="2" y1="7" x2="62" y2="7" stroke="#ffffff" stroke-width="10"/><line x1="2" y1="7" x2="62" y2="7" stroke="#d6008f" stroke-width="6.5" stroke-dasharray="16 3 1.6 3"/></svg>
        <span><strong>Avoid.</strong> You may legally ride it, but it is not a place to send anyone, such as an expressway in a city or suburb. A fast expressway in the countryside is rated LTS 4.5 instead: high stress, but often there is no way around it. On the map: magenta dashes and dots on a white edge with a black ring, the widest line, so no red means Avoid.</span>
      </li>
    </ul>
    <p>The colors here are the map's default ones. The <strong>High contrast</strong>
    switch, in Settings, Display, changes the map to colors that don't rely
    on red and green, draws the lines a little bolder, and makes the map's names larger and stronger.
    The dash patterns stay the same.</p>
    <h3>Surfaces and sidewalks on the map</h3>
    <p>Gravel and other unpaved surfaces not mapped as rough are gray. Dirt, grass and other natural surfaces,
    and rutted tracks, are earth-toned. Both are darker when busier and have a dotted center line. The legend
    has a Gravel row and a Dirt row. Your route's line and its elevation chart use the same colors, and the
    route's sections say gravel or dirt in words.</p>
    <p>A paved path has a solid line along each side, and so does an unpaved trail long enough to be named on the
    zoomed-out map, such as the C&amp;O towpath; other unpaved trails have none. A trail with no surface mapped
    may be either: it has short dashes and no side lines, unless it runs beside a road or was built for bikes,
    which shows as paved. A short bridge is drawn like its trail; tap it for its own surface.</p>
    <p>Most sidewalks show only on a route that rides them, or where one is the only link between trails
    or carries a trail's name, as on Key Bridge; routes still count its level. On your route's line, a sidewalk ridden as a last resort, or one beside a
    street, is light gray with short dark breaks, like concrete slabs, not its level's color, and the route's
    legend lists it as Sidewalk.</p>
  </section>

"""

POPULAR = f"""  <section>
    <h2 id="popular">Popular corridors</h2>
<p>The busiest bike corridors, modeled from a year of Capital Bikeshare trips {c("cabi_trips")}, are drawn bolder
    than other streets, so the routes riders use most stand out. A corridor never changes a rating or a
    route.</p>    <h3>How "busiest" is set</h3>
    <p>Each pair of docks with trips between them is routed over the map's roads and paths with a plain bike
    cost: a meter costs 1.0 at LTS 1, 1.15 at LTS 2, 1.5 at LTS 3, 2.2 at LTS 4 and 4.0 at Avoid, and 0.9 on a
    traffic-free path. Every piece of road on the way takes that pair's trips a day. A dock is placed at the
    nearest junction within 820 ft [250 m]. A street's class is set by the most trips a day any piece of it
    carries: class 1 from 25, class 2 from 75 and class 3 from 200. All of these figures are our defaults, not
    measured. The year of trips has about 11,900 trips a day over 870 docks.</p>
    <h3>How they are drawn</h3>
    <p>In a city the map builds up as a road map does for cars: the busier corridors are among the first
    lines drawn, at zoom 12, the others join at zoom 13, and every corridor is drawn over the plain streets of
    its level. The well-known corridors, such as Q Street, R Street and Pennsylvania Avenue, are named at zoom
    10 and 11 as the long trails are (closer in, the base map names them).</p>
    
    <p>The corridors are modeled from a year of Capital Bikeshare trips {c("cabi_trips")}: each
    trip's two docks are joined by a route over RouteMaker's streets, so they are not traced from
    where riders went. Well-known routes, such as the Rock Creek Trail, the Capital Crescent, the
    Mount Vernon Trail, Q and R Streets and Pennsylvania Avenue, are added by hand and always count in the
    busiest class.{next_map("0.57.0", "", " Around DC, so do the streets the most commuters would ride, from Census home and work data.")}</p>
    <p>Where lines cross, the calmer road is drawn on top: LTS 1 over LTS 2, and both over the busy
    roads. Among lines at the same level, an off-road path goes on top, then a protected lane, a
    painted lane and a long calm street. In the city, bike lane markings on busy roads wait for
    zoom 14, except on the busier popular corridors. During a ride busy roads fade
    further, so your route and the calm streets beside it stand out. A busy road whose bike path or protected
    track is mapped as a line of its own beside it, such as 15th Street NW beside its cycle track, is not drawn until
    zoom 15 and is faint from there on, so the bike way is the main line. A road only tagged as having one, with none
    mapped beside it, is drawn as usual.</p>
  
</section>

"""

RATING = f"""  <section>
    <h2 id="rating">How a road gets its rating</h2>
<p>AI raters set each road's level by following our written guideline, which starts from the
published LTS tables {c("furth")}. They weigh speed, lanes, bike lanes, traffic and road type. The road panel's
Why line gives their reasons. Roads not yet rated are estimated{next_map("0.56.0", " from the same tables", " by our trained model or from the same tables")}. <a href="/about/rating-examples.html">Rating examples</a> shows why we use raters.</p>    <p>The raters use all the data held for a road: OpenStreetMap, traffic counts, speeds, lanes, bike
    facilities and riders' input. They may depart from the published criteria, saying why; big departures get a
    second, skeptical review. Montgomery County's, the District Department of Transportation's (DDOT) and the
    Maryland State Highway Administration's (SHA) ratings are shown beside ours on the road panel, never used as
    the level, and the raters don't see them. A road Maryland SHA rates 5 (bicycles prohibited) is still closed
    to bikes. <a href="#which-rating">Which rating wins</a> gives the order, with a diagram.</p>
    
    <p>The guideline starts from the published LTS method (Furth's definitions and tables {c("furth")}), the same
    on both sides of every county and state line. It weighs these, in this order:</p>
    <ol>
      <li><strong>Speed.</strong> The posted speed limit, and in the City of Alexandria
      the limit the city records for the street. Where none is mapped, it uses the
      legal default in the District, 20 mph [32 km/h] {c("ddot20")}. In Maryland's, Virginia's,
      West Virginia's, Delaware's, Pennsylvania's and New Jersey's towns and cities it uses Maryland DOT's estimates by road
      type {c("mdot_lts")}, 25 to 35 mph [40 to 56 km/h]. Virginia's, West Virginia's, Delaware's and New Jersey's minor through
      streets take those states' own law, 25 mph [40 km/h], where Maryland's estimate is 30 mph [48 km/h];
      Pennsylvania's local streets take 25 mph [40 km/h] and its other town streets 35 mph [56 km/h]; in
      Florida, homes and minor streets take 30 mph [48 km/h]. Outside towns it uses 50 to 55 mph [80 to 89 km/h] on through
      roads. Where in doubt it assumes the faster figure. Otherwise each state's legal default
      limits are used only for junction costs (see <a href="#junctions">Junction
      warnings</a>).</li>
      <li><strong>Lanes.</strong> More lanes in each direction means more stress.</li>
      <li><strong>Bike facilities.</strong> A protected bike lane, with a curb, parked
      cars or a barrier between rider and traffic, rates calmest. Our raters count a lane
      an agency calls separated, with only flexible posts and paint, as a buffered painted lane. A painted lane or a wide paved shoulder helps on slower roads, and less on fast
      ones.</li>
      <li><strong>Traffic volume.</strong> Vehicle counts from the District, Virginia
      and agency street records. On a two-lane road with no bike lane, very light
      traffic lowers the rating one level, and heavy traffic raises it one level;
      some busy streets and highways go up a half step or more (see the starting tables in detail).
      Sometimes one block's count is far above the rest of its street, often because
      traffic bunches at an intersection. Then the street's typical count is used for
      the road, and the higher count still counts at the intersection.</li>
      <li><strong>Road type.</strong> The estimate does not rate a main road below
      "For experienced cyclists" unless it has a bike facility, nor a
      minor through road below "Fine for adults". A rater can still depart from
      either (see <a href="#corrections">Corrections</a>).</li>
      <li><strong>Surface.</strong> A rough surface, such as dirt or grass, keeps a
      road out of the calmest level. </li>
    </ol>
    <p>In the District, the city's own street records (posted speed, lanes, bike lanes and
    parking) take priority over the map's tags. The city's record can make a street one-way, but a street the map
    shows as one-way stays one-way unless it has been confirmed two-way, and Mass Ride keeps it one-way
    either way. Roads a rater has rated take
    the rater's level (see <a href="#corrections">Corrections</a>).</p>
    <p>Ratings change in routes with each map update; re-rated roads change on the map overnight.</p>
      <p>{next_map("0.46.0", "From the next map update, DDOT's bus lanes in the District", "DDOT's bus lanes in the District")} {c("ddot_bus_lanes")} show on the road panel and go to the raters as
    information only; they never set a level by themselves.</p>
    <p>{next_map("0.48.0", "From the next map update, a road nobody counted shows an estimate,", "A road nobody counted shows an estimate,")}
    from federal highway data {c("fhwa_hpms")} or from similar counted roads. It never sets a level by itself; the raters may weigh it.</p>
</section>

"""

WHICH_RATING = f"""  <section>
    <h2 id="which-rating">Which rating wins</h2><p>Several sources can rate the same road. RouteMaker uses the first one that does, in this
    order:</p>{fig.PRIORITY}
    
    
    <ol>
      <li><strong>The raters' call.</strong> A reasoned level from all the data held for the road, riders'
      input and corrections included, for reasons such as fast drivers, poor sightlines or a dangerous merge,
      with the reasons in the road panel's Why line. This includes the
      <a href="#review">2026 review of every road</a>, roads rated again when their facts change or riders
      answer a survey spot on them, and corrections made by hand.</li>
      <li><strong>An estimate.</strong> Where no rater has rated a road yet, its level is
      estimated from OpenStreetMap {c("osm")} and
      street facts with the published tables the raters start from, described below, the same way on both
      sides of every county and state line.{next_map("0.56.0", " From the next map update, most streets and side paths take our trained model's estimate instead.", " Most streets and side paths take our trained model's estimate instead, and the road panel says so.")}</li>
    </ol>
    <p>Montgomery County Planning's Bicycle Level of Traffic
    Stress {c("moco_lts")}, DDOT's Bicycle Level of Traffic Stress in the
    District {c("ddot_lts")} and Maryland DOT State Highway
    Administration's statewide ratings {c("mdot_lts")} are read and
    shown beside ours on the road panel, for comparison; none of them sets a road's level (since 13 November
    2026; some were badly off: Maryland SHA rated a 50 mph [80 km/h] road with 20,000 cars a day LTS 1). The one exception is
    Maryland SHA's 5, which says bicycles are prohibited: that is about access, not stress, and closes the road. The
    table shows how each agency's level is read for the panel.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="How each agency&#x27;s levels are read">
<table>
<caption>How each agency's levels are read</caption>
<thead><tr><th scope="col">Agency</th><th scope="col">Area</th><th scope="col">Their level</th><th scope="col">Shown on the road panel as</th></tr></thead>
<tbody>
<tr><th scope="row">Montgomery County Planning {c("moco_lts")}</th><td>Montgomery County</td><td>1 to 4, with half steps</td><td>The same level</td></tr>
<tr><th scope="row">Montgomery County Planning</th><td></td><td>5</td><td>LTS 4.5 (very high stress, but allowed)</td></tr>
<tr><th scope="row">DDOT {c("ddot_lts")}</th><td>District of Columbia</td><td>1 to 4</td><td>The same level where RouteMaker's estimate agrees, or where there is no traffic count and no painted bike lane. Otherwise the same level, except where a rule below reads DDOT's 2020 level again from DC's traffic count, the through lanes (both directions together) and the bike lane. A protected lane or path still sets a higher DDOT level aside for the estimate's. Why: DDOT's ratings date from 2020 and DC's traffic has changed since, so each rule gives a block the level that similar DC streets have where DDOT and the estimate agree. The rules were set on the estimate's whole levels, so in the rows below an estimate of 2.5 counts as 2, 3.5 as 3, and so on, unless a row says otherwise. Where DDOT is the higher, the reading stays between the estimate's level and DDOT's; where DDOT is calmer than an estimated half step, the reading goes no higher than that half step, except on a painted bike lane (its own row below).</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>1 on a roadway with no bike lane mapped on it that the estimate rates 3 or more (DDOT rated it with a path or lane beside it)</td><td>LTS 2.5 below 6,000 cars a day; 3 from 6,000; 3.5 from 15,000 on three or more lanes; 4 from 30,000</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>1 on a street with no bike lane that the estimate rates 2</td><td>Below 3,000 cars a day, DDOT's 1; LTS 2 from 3,000; 2.5 from 9,000, or from 6,000 on three or more lanes</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>2 on a street with no bike lane that the estimate rates above 2 (2.5 included)</td><td>Below 4,500 cars a day, DDOT's 2; LTS 2.5 from 4,500; 3 from 8,000; 3.5 on four or more lanes from 10,000</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>3 or 4 on a street with no bike lane that the estimate rates 2 or less</td><td>LTS 2 below 3,000 cars a day; 2.5 from 3,000: halfway between a DDOT 3 and an estimate of 2, because the estimate's 2 fits quiet streets but a busier one is harder to ride (1st Street NW, at about 5,000 to 7,500 a day, is one); 3 from 8,000</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>4 on a road with no bike lane that the estimate rates 3</td><td>Four or five lanes: LTS 3 below 8,000 cars a day, 3.5 from 8,000, DDOT's 4 from 15,000. Six or more lanes: LTS 3 below 10,000, DDOT's 4 from 10,000. Up to three lanes: LTS 3; 3.5 from 15,000 on one or two lanes; DDOT's 4 from 20,000, or from 15,000 on three lanes. With no lane count, DDOT's 4</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>2 on a quiet street with no bike lane that the estimate rates 1, counted at 1,200 cars a day or less</td><td>LTS 1.5 (quiet streets with no count keep DDOT's 2)</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>1 to 4 on a street with a painted bike lane, where DDOT and the estimate differ</td><td>By the traffic beside the lane: on one or two lanes (or with no lane count) LTS 2 below 9,000 cars a day (or with no count), 2.5 from 9,000; on three or more lanes 2.5, 3 from 9,000, 3.5 from 15,000. Kept between the two ratings where DDOT is the higher, and never below DDOT where DDOT is calmer</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>5</td><td>Avoid</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>100 (not rated)</td><td>Ignored: the estimate rates the road</td></tr>
<tr><th scope="row">MDOT SHA {c("mdot_lts")}</th><td>Maryland state roads</td><td>1 to 4</td><td>The same level, except where a rule below reads it again from SHA's own road type, speed, lanes, shoulders, bike lane and traffic count, and whether the road is urban. Urban means inside a Census urban area. Why: matched against Montgomery County's own ratings of the same roads, SHA's levels run high on some kinds of road and low on others; most rules below read those kinds of road the way the county rates them; the other-direction rule fixes a gap in SHA's records.</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>4 on an urban two-lane collector where SHA assumed 35 mph [56 km/h], up to 15,000 cars a day</td><td>LTS 3; 3.5 at 10,000 to 15,000 cars a day</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>4 on an urban two-lane street at 30 mph [48 km/h] or less, under 15,000 cars a day</td><td>LTS 2.5; 3 from 7,500 cars a day</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>3 or less on four or more lanes at 30 to 45 mph [48 to 72 km/h], or two lanes posted 40 to 45 mph [64 to 72 km/h], without a protected bike lane (a two-lane road with a painted bike lane at 40 mph [64 km/h] that SHA rates 3 keeps its 3; a two-lane road whose own posted speed is 35 mph [56 km/h] or less keeps SHA's level, because SHA's record can cover more road than the sign does)</td><td>LTS 4; 3.5 with a painted bike lane</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>2 on an urban two-lane 35 mph [56 km/h] road with shoulders 4 ft [1.2 m] or wider on both sides and no painted bike lane</td><td>LTS 3; 3.5 at 10,000 to 15,000 cars a day; 4 above 15,000</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>1 or 2 on an urban two-lane street at 25 mph [40 km/h] or less, carrying 5,000 to 15,000 cars a day, with no bike lane or other bike marking</td><td>LTS 2.5</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>2 or less on a rural minor collector carrying 1,500 or more cars a day, where SHA assumed the speed</td><td>LTS 3.5</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>4 on a highway of four or more lanes posted 55 mph [89 km/h] or more</td><td>LTS 4.5</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>4 on a rural principal arterial (an expressway or other main highway, not an Interstate) with two or three lanes, carrying 18,000 or more cars a day, with no bike lane or other bike marking</td><td>LTS 4.5, as the LTS tables rate a busy two-lane rural highway, so US 15 reads the same on both sides of the Potomac</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>1 to 4, on SHA's record for a road's other direction, lying within 130 ft [40 m] of the first direction's record</td><td>The first direction's level, as read above: SHA rates that second record about 0.6 of a level calmer, though a rider meets the same road</td></tr>
<tr><th scope="row">MDOT SHA</th><td></td><td>5 (bicycles prohibited)</td><td>Closed to bikes: not drawn or routed</td></tr>
</tbody>
</table>
</div>
    <h3 id="local-wins">Where the county and the state differ</h3>
    <p>Inside Montgomery County both the county and the state rate many of the same roads. They mostly
    agree, but where they differ the county is usually the stricter one, and usually closer to how the
    road feels. Neither sets the level; both show on the road panel:</p>
    <figure id="fig-compare" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 880 192" role="img" aria-labelledby="fig-compare-t fig-compare-d" focusable="false" style="min-width:600px">
<title id="fig-compare-t">Montgomery County and Maryland ratings compared</title>
<desc id="fig-compare-d">Horizontal bars over the 2,893 miles [4,656 km] of road in Montgomery County that both agencies rate. Montgomery rates 196 miles [315 km] two or more levels more stressful, 6.8 percent, and 510 miles [821 km] a half to one and a half levels more stressful, 17.6 percent. 1,988 miles [3,199 km], 68.7 percent, get the same level. Maryland rates 154 miles [248 km] a half to one and a half levels more stressful, 5.3 percent, and 45 miles [72 km] two or more levels more stressful, 1.6 percent.</desc>
<defs><marker id="ah-compare" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="t" x="330" y="30" text-anchor="end">Montgomery 2 or more levels stricter</text>
<rect class="fillacc" x="340" y="16" width="37.2" height="20" rx="2"/>
<text class="ts" x="383.24" y="31" text-anchor="start">196 mi [315 km], 6.8%</text>
<text class="t" x="330" y="64" text-anchor="end">Montgomery a half to 1.5 levels stricter</text>
<rect class="fillacc" x="340" y="50" width="96.9" height="20" rx="2"/>
<text class="ts" x="442.9" y="65" text-anchor="start">510 mi [821 km], 17.6%</text>
<text class="t" x="330" y="98" text-anchor="end">Same level</text>
<rect class="fillacc" x="340" y="84" width="377.7" height="20" rx="2"/>
<text class="ts" x="723.72" y="99" text-anchor="start">1,988 mi [3,199 km], 68.7%</text>
<text class="t" x="330" y="132" text-anchor="end">Maryland a half to 1.5 levels stricter</text>
<rect class="fillacc" x="340" y="118" width="29.3" height="20" rx="2"/>
<text class="ts" x="375.26" y="133" text-anchor="start">154 mi [248 km], 5.3%</text>
<text class="t" x="330" y="166" text-anchor="end">Maryland 2 or more levels stricter</text>
<rect class="fillacc" x="340" y="152" width="8.6" height="20" rx="2"/>
<text class="ts" x="354.55" y="167" text-anchor="start">45 mi [72 km], 1.6%</text>
<line class="axis" x1="340" y1="8" x2="340" y2="184"/>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 386" role="img" aria-labelledby="fig-compare-n-t fig-compare-n-d" focusable="false">
<title id="fig-compare-n-t">Montgomery County and Maryland ratings compared</title>
<desc id="fig-compare-n-d">Horizontal bars over the 2,893 miles [4,656 km] of road in Montgomery County that both agencies rate. Montgomery rates 196 miles [315 km] two or more levels more stressful, 6.8 percent, and 510 miles [821 km] a half to one and a half levels more stressful, 17.6 percent. 1,988 miles [3,199 km], 68.7 percent, get the same level. Maryland rates 154 miles [248 km] a half to one and a half levels more stressful, 5.3 percent, and 45 miles [72 km] two or more levels more stressful, 1.6 percent.</desc>
<defs><marker id="ah-compare-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="t" x="18" y="24" text-anchor="start">Montgomery 2 or more levels stricter</text>
<text class="ts" x="18" y="42" text-anchor="start">196 mi [315 km], 6.8%</text>
<rect class="fillacc" x="11" y="50" width="29.0" height="16" rx="2"/>
<text class="t" x="18" y="94" text-anchor="start">Montgomery a half to 1.5 levels</text>
<text class="t" x="18" y="114" text-anchor="start">stricter</text>
<text class="ts" x="18" y="132" text-anchor="start">510 mi [821 km], 17.6%</text>
<rect class="fillacc" x="11" y="140" width="75.5" height="16" rx="2"/>
<text class="t" x="18" y="184" text-anchor="start">Same level</text>
<text class="ts" x="18" y="202" text-anchor="start">1,988 mi [3,199 km], 68.7%</text>
<rect class="fillacc" x="11" y="210" width="294.2" height="16" rx="2"/>
<text class="t" x="18" y="254" text-anchor="start">Maryland a half to 1.5 levels stricter</text>
<text class="ts" x="18" y="272" text-anchor="start">154 mi [248 km], 5.3%</text>
<rect class="fillacc" x="11" y="280" width="22.8" height="16" rx="2"/>
<text class="t" x="18" y="324" text-anchor="start">Maryland 2 or more levels stricter</text>
<text class="ts" x="18" y="342" text-anchor="start">45 mi [72 km], 1.6%</text>
<rect class="fillacc" x="11" y="350" width="6.7" height="16" rx="2"/>
<line class="axis" x1="10" y1="4" x2="10" y2="378"/>
</svg>
</div>
<figcaption>RouteMaker's own comparison, October 2026, over 2,893 mi [4,656 km] of road both agencies rate {c("moco_lts", "mdot_lts")}. They give the same level on 69% of it, and are within one and a half levels on 92%.</figcaption>
</figure>
    <ul>
      <li><strong>Rural roads upcounty</strong> (about 120 mi [190 km]), such as Peach Tree, Sugarland and
      Comus Roads: Maryland's formula scores an unstriped, low-traffic road LTS 1; the county rates many
      of them LTS 3 or 4. RouteMaker's own rural floor would not call them LTS 1 either.</li>
      <li><strong>Busy arterials</strong> (about 72 mi [116 km]), such as Darnestown Road, Georgia Avenue
      and Great Seneca Highway: Maryland says LTS 4; the county says 5, which RouteMaker reads as
      4.5.</li>
      <li>Maryland is sometimes the stricter, as on Beach Drive (Maryland 4, the county 2).</li>
    </ul>
    {agency_compare.section(c)}<h3 id="test-cases">Test cases</h3>
    <p>The roads where the two agencies disagree most are kept as test cases. Whenever the ratings or
    the matching change, these are the roads checked first: a wide gap is either a real difference in
    method, which the table explains, or a sign that two different roads were matched. Only 5.6 mi
    [9.0 km] of road differ by three levels (Maryland 2, the county 5), and most of that is matching,
    not method. Neither agency's level is used on the map; the road panel shows both.
    The checks below date from when the county's level was used.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="The widest disagreements, kept as test cases">
<table>
<caption>The widest disagreements, kept as test cases</caption>
<thead><tr><th scope="col">Road</th><th scope="col">Maryland</th><th scope="col">County</th><th scope="col">Length</th><th scope="col">Why they differ, and what the case checks</th></tr></thead>
<tbody>
<tr><th scope="row">Comus Road, Sugarloaf Mountain to Old Hundred Road</th><td>LTS 2</td><td>LTS 5</td><td>1.8 mi [2.9 km]</td><td>The widest real split on the same pavement. Maryland's formula scores an unstriped, low-traffic road low; the county counts its speed and the missing shoulder. Checks that the county wins and its 5 becomes 4.5, not Avoid.</td></tr>
<tr><th scope="row">Peach Tree, Partnership, Sugarland, Slidell, Watkins, Elmer School and other upcounty roads</th><td>LTS 1</td><td>LTS 3 to 4</td><td>about 120 mi [190 km] in all</td><td>The same cause on many rural roads. Checks that the county wins; the rural floor would stop an LTS 1 here even if Maryland's rating were used.</td></tr>
<tr><th scope="row">Whites Ferry Road, near Poolesville</th><td>LTS 2</td><td>LTS 4</td><td>5.3 mi [8.5 km]</td><td>The longest rural stretch two levels apart, for the same reason.</td></tr>
<tr><th scope="row">River Road (upper); Great Seneca Highway</th><td>LTS 3</td><td>LTS 5</td><td>4.4 and 3.4 mi [7.1 and 5.5 km]</td><td>Arterials the county calls very high stress. Checks they become 4.5, not Avoid.</td></tr>
<tr><th scope="row">Beach Drive; Brookeville and Gainsborough Roads</th><td>LTS 4</td><td>LTS 2</td><td>3.9, 2.6 and 2.2 mi [6.3, 4.2 and 3.5 km]</td><td>Rare cases where Maryland is stricter. Checks that the county's lower level is still used: a rating is lowered only with a clear reason, and the county's own data is one.</td></tr>
<tr><th scope="row">Short pieces of Old Columbia Pike, Veirs Mill Road, Georgia Avenue, Frederick Road and New Hampshire Avenue</th><td>LTS 2</td><td>LTS 5</td><td>0.1 to 0.8 mi [0.2 to 1.3 km] each</td><td>Probably not real disagreements: Maryland's 2 likely belongs to a service road, ramp or side path within the 49 ft [15 m] matching window. Inferred, not yet checked. Checks that matching never moves a side facility's rating onto the main road.</td></tr>
<tr><th scope="row">Ramps and freeways Maryland closes to bikes</th><td>LTS 5</td><td>Mostly 5</td><td>16 mi [26 km] in all</td><td>The two 5s mean different things. Checks that roads Maryland closes to bikes stay closed, even though the county's 5 alone would give 4.5.</td></tr>
</tbody>
</table>
</div>
    <p>Arlington's Bike Comfort Index is cited, not copied: where our review rates an Arlington street
    differently, the road panel's Why note says what the index calls it and why ours differs, such as "Arlington's
    Bike Comfort Index calls this street Most Comfortable; we rate it 1.5: one lane each way, under 1,000 cars a
    day." Every Arlington street the index rates ends its Why line with the index's level,
    and its measured traffic where it has one; the index "agrees" only at the same level and "is close" half a level
    off. Where the two differed by a full level or more (286 stretches, 44 mi [71 km]), the street was checked again
    from measured counts, the web and dated street photos. Alexandria's map is used for comparison only. Alexandria's recorded speed
    limits {c("alexandria")} are among the street facts the raters weigh.</p>
  </section>

"""

REVIEW = """  <section>
    <h2 id="review">The 2026 review of every road</h2>
<p>In November 2026 every road then on the map and open to bikes, about 78,900 miles [127,000 km], was rated again from all
    the data we hold. Where a new level differed from an agency's, the estimate or the map, a second reviewer
    checked it. Each state's results were approved before they were loaded.</p>    <p>The first review began on 1 November 2026. Each road was rated from everything RouteMaker holds about
    it: its posted or default speed, lanes, traffic count, bike lane or path, road type, and every agency rating
    that covers it. Roads with the same evidence were rated together, on the full scale with half steps.
    Skeptical reviewers checked every level that differed, looking for a fact that would put it higher or lower.
    AI agents did the rating and the checks, working to RouteMaker's written rules.</p>
    <p>Agency ratings were treated as evidence, not as the final word. Where ours disagreed with an agency's,
    that was a reason to check our own facts harder, not to defer: the agency's level was kept only where a
    reviewer could name a fact our rating had missed. Agency ratings date from different years (DDOT's from
    2020), and some were set from an assumed speed or with no traffic count.</p>
    <p>The results are in the map as <a href="#corrections">corrections</a>:
    19,802 roads in the District, 34,781 in Maryland, 8,998 in Virginia and 434 in West Virginia, counted as
    OpenStreetMap ways. Where we keep a level that differs from an agency's, the road panel's Why line gives the
    reason in a sentence. On one street it says that DDOT's 2020 layer gives 4, but the street is a 20 mph [32 km/h]
    two-lane residential street with no count showing through traffic, so it is LTS 2. Virginia and West Virginia publish no stress ratings RouteMaker uses, so
    roads there were checked against the estimate and the map. Quiet residential streets stay at LTS 1, and alleys and other service roads are LTS 1.5 (owner's choice; see <a href="#special">Special cases</a>).</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Notable departures from the agencies">
<table>
<caption>Notable departures from the agencies</caption>
<thead><tr><th scope="col">Road</th><th scope="col">Agency's level</th><th scope="col">Ours</th><th scope="col">Why</th></tr></thead>
<tbody>
<tr><th scope="row">Crittenden Street NW, Washington</th><td>DDOT 4</td><td>LTS 2</td><td>A 20 mph [32 km/h] residential street, one lane each way, with no traffic count showing through traffic. DDOT's 2020 level is out of date.</td></tr>
<tr><th scope="row">Southeast Boulevard, Washington</th><td>DDOT 2</td><td>LTS 4</td><td>Two lanes at 30 mph [48 km/h], with about 12,600 to 15,200 cars a day and no bike lane.</td></tr>
<tr><th scope="row">Old Joppa Road, Harford County</th><td>MDOT SHA 4</td><td>LTS 2.5</td><td>A two-lane road posted 30 mph [48 km/h], with about 4,300 cars a day: rated like other slow two-lane roads under 7,500 cars a day.</td></tr>
<tr><th scope="row">Baltimore Avenue (US 1) between Beltsville and Laurel, Prince George's County</th><td>MDOT SHA 2</td><td>LTS 4.5</td><td>Two or more lanes each way posted 50 mph [80 km/h], with about 31,600 cars a day and no bike lane.</td></tr>
<tr><th scope="row">Old Georgetown Road, North Bethesda</th><td>Montgomery County 4</td><td>LTS 2.5</td><td>A separated bike lane keeps riders out of the 40 mph [64 km/h] traffic, about 35,600 cars a day. Not 2, because of that traffic at the crossings.</td></tr>
<tr><th scope="row">River Road, western Montgomery County</th><td>Montgomery County 1</td><td>LTS 3.5</td><td>A rural road posted 40 mph [64 km/h] with no bike lane and a shoulder on only part of it. Roads like it
carry about 3,275 cars a day; that figure is for the group, not River Road's own count.</td></tr>
</tbody>
</table>
</div>
    <p>Each row is a stretch, not the whole road; elsewhere the same road may keep the agency's level.</p>
    <h3>The second review</h3>
    <p>A second review, on 9 November 2026, rates every road again without looking at any agency's rating,
    the estimate's or the map's: from its class, its speed and whether that speed is posted, its lanes, its
    traffic count, its shoulder and any bike facility. Only then is our level compared with the others. Where
    one differs, a skeptical reviewer tries to refute ours, and a change needs a concrete fact.</p>
    <p>This review
    writes a Why line on every road it rates, not only where it differs: our reasoning first, then that the
    agency agrees (for example "MDOT SHA agrees"), or, where it does not, the agency's level and the facts
    behind ours.</p>
    <p>A residential or minor street with no traffic count is judged by what is around it: homes
    and jobs per square mile within half a mile, from the 2020 Census and the Census jobs data for 2023,
    and its Why line quotes both. Many jobs nearby no longer
    raise a side street (owner's choice): the through streets linking two main roads were
    checked by hand instead, and those that carry more, such as buses, shops or a campus, keep the higher level with
    that evidence in the Why line. Sparse homes never take a street below LTS 2. The thresholds are our
    default and have not been measured.
    Country roads follow the rural table in
    <a href="#special">Special cases</a>.</p>
  
</section>

"""

PLACES = f"""  <section>
    <h2 id="places">What each place tells us</h2>
<p>Each place publishes different data, so the evidence behind a rating changes when you cross a line.
    The District publishes the most; Virginia, Pennsylvania, New Jersey, West Virginia and Delaware have no
    stress ratings we use.</p>    <p>The District publishes its own stress ratings, street-by-street records of speed, lanes and bike lanes,
    traffic counts, pavement condition and its own closure feeds. Montgomery County publishes its own ratings.
    The rest of Maryland has the state's ratings on state roads only. In Virginia, Pennsylvania, New Jersey, West
    Virginia and Delaware a road's level rests on OpenStreetMap, traffic counts and riders' input. In Pennsylvania,
    PennDOT's speed limits and lane counts win over the map's on state roads, and its shoulders and surfaces
    fill what the map leaves out; Delaware's and West Virginia's speeds, lanes and surfaces work the same way.</p>
    
    <div class="table-wrap" tabindex="0" role="region" aria-label="What each place&#x27;s data covers">
<table>
<caption>What each place's data covers</caption>
<thead><tr><th scope="col">Place</th><th scope="col">Stress rating</th><th scope="col">Street facts</th><th scope="col">Traffic counts</th><th scope="col">Closures</th><th scope="col">Also</th></tr></thead>
<tbody>
<tr><th scope="row">District of Columbia</th><td>DDOT's LTS {c("ddot_lts")}</td><td>DC's street records: speed, lanes, one-way, bike lanes, parking</td><td>DDOT {c("ddot_volume")}</td><td>DDOT permits and DDOT and DC Water planned work (Plan's Potential closures layer only), police and AlertDC closures, DDOT project advisories' closures, park notes {c("tops", "protrack", "mpd")}</td><td>Pavement condition {c("ddot_pci")}; 20 mph [32 km/h] default {c("ddot20")}</td></tr>
<tr><th scope="row">Montgomery County</th><td>The county's LTS {c("moco_lts")}; Maryland's on state roads, shown in the road panel</td><td>OpenStreetMap {c("osm")}</td><td>Maryland, state roads {c("ddot_volume")}</td><td>Maryland work zones {c("md_wzdx")}; Purple Line construction closures; WSSC Water planned work (Plan's Potential closures layer only)</td><td>Rustic Roads on the Scenic layer</td></tr>
<tr><th scope="row">Other Maryland counties, such as Prince George's, Howard and Anne Arundel</th><td>Maryland's LTS on state roads {c("mdot_lts")}; none elsewhere</td><td>OpenStreetMap</td><td>Maryland, state roads</td><td>Maryland work zones; Purple Line construction closures (Prince George's); county and town closures where the county posts them (not Howard) {c("mdclosures")}; WSSC Water planned work in Prince George's (Plan's Potential closures layer only)</td><td>Scenic Byways on the Scenic layer</td></tr>
<tr><th scope="row">Baltimore City</th><td>Maryland's LTS on state roads; none elsewhere</td><td>OpenStreetMap, with the city's speeds, one-way streets, bike lanes and trails {c("baltimore")}</td><td>Maryland, state roads</td><td>Maryland work zones</td><td></td></tr>
<tr><th scope="row">Virginia: Arlington, Fairfax and others</th><td>None</td><td>OpenStreetMap</td><td>VDOT</td><td>VDOT work zones</td><td>Arlington's Bike Comfort Index cited in our review notes; Fairfax's map for comparison only</td></tr>
<tr><th scope="row">City of Alexandria</th><td>None</td><td>OpenStreetMap, with the city's recorded speed limits {c("alexandria")}</td><td>VDOT</td><td>VDOT work zones</td><td></td></tr>
<tr><th scope="row">Pennsylvania</th><td>None</td><td>OpenStreetMap, with PennDOT's speeds and lanes on state roads, and its shoulders and surfaces where the map has none {c("ddot_volume")}</td><td>PennDOT</td><td>Trail alerts (such as the Great Allegheny Passage, Montour Trail and
Chester Valley Trail), PennDOT District 9 detours, and some county, town, park and state forest pages, read by the closure agent</td><td></td></tr>
<tr><th scope="row">New Jersey</th><td>None</td><td>OpenStreetMap, with federal speeds and lanes on main roads where the map has none</td><td>NJDOT</td><td>Some park, county and town pages, read by the closure agent</td><td></td></tr>
<tr><th scope="row">West Virginia</th><td>None</td><td>OpenStreetMap, with the state's speeds and lanes on state roads, and its surfaces where the map has none (not yet around Morgantown and the Eastern Panhandle)</td><td>The state's (the same)</td><td>WV511 travel delays, Monongahela National Forest alerts and some park, trail and city pages, read by the closure agent</td><td></td></tr>
<tr><th scope="row">Delaware</th><td>None we use</td><td>OpenStreetMap, with the state's speeds and lanes on state roads, and its surfaces where the map has none</td><td>The state's</td><td>Delaware work zones; some park and city pages, read by the closure agent</td><td></td></tr>
</tbody>
</table>
</div>
    <ul>
      <li>The source can change mid-street. On Connecticut Avenue, DDOT's rating stops at the District
      line and the county's starts; the road panel names the source of each piece.</li>
      <li>Where there is less agency data, ratings lean on OpenStreetMap tags and cautious defaults, so a
      rating there is likelier to be a little strict, and corrections from riders matter more.</li>
      <li>DC's records win over OpenStreetMap for the same fact in the District, because the District
      updates them, many weekly.</li>
    </ul>
  
</section>

"""

FORMULA = f"""  <section>
    <h2 id="formula">The starting tables in detail</h2><p>The raters' guideline starts from the published LTS
    tables {c("furth")}. Roads not yet rated are estimated with these steps; a rater may depart from any, saying why:</p>{fig.STEPS}
    
    
    <p>Where no speed limit is mapped, "town" means inside a 2020 Census urban area {c("census")}, and the
    District's default is its legal 20 mph [32 km/h] {c("ddot20")}. An unpaved rural road is read at no
    more than 30 mph [48 km/h], and a narrow or winding rural road with no traffic count, or one of
    1,500 vehicles a day or fewer, at 25 mph [40 km/h]. Gravel counts as winding with at least two bends tighter than a 330 ft [100 m] radius, at least
    one every half mile [800 m], since bends, not the surface, slow drivers on gravel; one-lane gravel counts as
    narrow. Other straight gravel stays at 30 mph [48 km/h].</p>
    <figure id="fig-mixed" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 570 250" role="img" aria-labelledby="fig-mixed-t fig-mixed-d" focusable="false" style="min-width:410px">
<title id="fig-mixed-t">Streets with no bike lane: speed and lanes</title>
<desc id="fig-mixed-d">A grid of the level for a street with no bike facility. At 20 mph [32 km/h] or less: LTS 1 with one lane each way, LTS 2 with more. At 25 mph [40 km/h]: LTS 2 and LTS 3. At 30 mph [48 km/h]: LTS 3 and LTS 4. At 35 mph [56 km/h] or more: LTS 4 either way.</desc>
<defs><marker id="ah-mixed" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="20" text-anchor="start">Table A. No bike lane: you ride in the traffic lane</text><g transform="translate(0,34)"><text class="tb" x="300" y="20" text-anchor="middle">One lane each way</text>
<text class="tb" x="470" y="20" text-anchor="middle">Two or more lanes each way</text>
<text class="t" x="210" y="58" text-anchor="end">20 mph [32 km/h] or less</text>
<rect x="220" y="32" width="160" height="40" fill="#b3e6e0" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="300.0" y="56.5" text-anchor="middle">LTS 1</text>
<rect x="390" y="32" width="160" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="470.0" y="56.5" text-anchor="middle">LTS 2</text>
<text class="t" x="210" y="102" text-anchor="end">25 mph [40 km/h]</text>
<rect x="220" y="76" width="160" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="300.0" y="100.5" text-anchor="middle">LTS 2</text>
<rect x="390" y="76" width="160" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="470.0" y="100.5" text-anchor="middle">LTS 3</text>
<text class="t" x="210" y="146" text-anchor="end">30 mph [48 km/h]</text>
<rect x="220" y="120" width="160" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="300.0" y="144.5" text-anchor="middle">LTS 3</text>
<rect x="390" y="120" width="160" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="470.0" y="144.5" text-anchor="middle">LTS 4</text>
<text class="t" x="210" y="190" text-anchor="end">35 mph [56 km/h] or more</text>
<rect x="220" y="164" width="160" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="300.0" y="188.5" text-anchor="middle">LTS 4</text>
<rect x="390" y="164" width="160" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="470.0" y="188.5" text-anchor="middle">LTS 4</text></g>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 412" role="img" aria-labelledby="fig-mixed-n-t fig-mixed-n-d" focusable="false">
<title id="fig-mixed-n-t">Streets with no bike lane: speed and lanes</title>
<desc id="fig-mixed-n-d">A grid of the level for a street with no bike facility. At 20 mph [32 km/h] or less: LTS 1 with one lane each way, LTS 2 with more. At 25 mph [40 km/h]: LTS 2 and LTS 3. At 30 mph [48 km/h]: LTS 3 and LTS 4. At 35 mph [56 km/h] or more: LTS 4 either way.</desc>
<defs><marker id="ah-mixed-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="22" text-anchor="start">Table A. No bike lane: you ride in</text>
<text class="tb" x="10" y="42" text-anchor="start">the traffic lane</text>
<text class="tb" x="85" y="68" text-anchor="middle">One lane</text>
<text class="tb" x="85" y="88" text-anchor="middle">each way</text>
<text class="tb" x="240" y="68" text-anchor="middle">Two or more</text>
<text class="tb" x="240" y="88" text-anchor="middle">lanes each way</text>
<text class="t" x="10" y="118" text-anchor="start">20 mph [32 km/h] or less</text>
<rect x="10" y="128" width="145" height="40" fill="#b3e6e0" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="82.5" y="152.5" text-anchor="middle">LTS 1</text>
<rect x="165" y="128" width="145" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="237.5" y="152.5" text-anchor="middle">LTS 2</text>
<text class="t" x="10" y="194" text-anchor="start">25 mph [40 km/h]</text>
<rect x="10" y="204" width="145" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="82.5" y="228.5" text-anchor="middle">LTS 2</text>
<rect x="165" y="204" width="145" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="237.5" y="228.5" text-anchor="middle">LTS 3</text>
<text class="t" x="10" y="270" text-anchor="start">30 mph [48 km/h]</text>
<rect x="10" y="280" width="145" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="82.5" y="304.5" text-anchor="middle">LTS 3</text>
<rect x="165" y="280" width="145" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="237.5" y="304.5" text-anchor="middle">LTS 4</text>
<text class="t" x="10" y="346" text-anchor="start">35 mph [56 km/h] or more</text>
<rect x="10" y="356" width="145" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="82.5" y="380.5" text-anchor="middle">LTS 4</text>
<rect x="165" y="356" width="145" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="237.5" y="380.5" text-anchor="middle">LTS 4</text>
</svg>
</div>
<figcaption>Table A is for a street where you share the lane with cars, from Furth's tables {c("furth")}. Traffic volume then moves a two-lane road one level (below). Inside an urban area a multi-lane street is read on the one-lane row, but never below LTS 3.</figcaption>
</figure>
    <figure id="fig-lane" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 605 294" role="img" aria-labelledby="fig-lane-t fig-lane-d" focusable="false" style="min-width:435px">
<title id="fig-lane-t">Streets with a painted bike lane</title>
<desc id="fig-lane-d">A grid of the level for a street with a painted bike lane. Under 30 mph [48 km/h] with one lane: LTS 1 if the lane is adequate, LTS 2 if narrow. At 30 mph [48 km/h], or with two or more lanes each way: LTS 2 and LTS 3. At 35 mph [56 km/h]: LTS 3 either way. At 40 mph [64 km/h], with fewer than three lanes each way: LTS 3 either way, unless the lane is mapped narrower than 5 ft [1.5 m]. At 45 mph [72 km/h] or more: LTS 4 either way.</desc>
<defs><marker id="ah-lane" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="20" text-anchor="start">Table B. A painted bike lane: you ride beside the traffic</text><g transform="translate(0,34)"><text class="tb" x="345" y="20" text-anchor="middle">Adequate lane</text>
<text class="tb" x="515" y="20" text-anchor="middle">Narrow lane</text>
<text class="t" x="255" y="58" text-anchor="end">Under 30 mph [48 km/h], one lane</text>
<rect x="265" y="32" width="160" height="40" fill="#b3e6e0" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="345.0" y="56.5" text-anchor="middle">LTS 1</text>
<rect x="435" y="32" width="160" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="515.0" y="56.5" text-anchor="middle">LTS 2</text>
<text class="t" x="255" y="102" text-anchor="end">30 mph [48 km/h], or 2+ lanes</text>
<rect x="265" y="76" width="160" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="345.0" y="100.5" text-anchor="middle">LTS 2</text>
<rect x="435" y="76" width="160" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="515.0" y="100.5" text-anchor="middle">LTS 3</text>
<text class="t" x="255" y="146" text-anchor="end">35 mph [56 km/h]</text>
<rect x="265" y="120" width="160" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="345.0" y="144.5" text-anchor="middle">LTS 3</text>
<rect x="435" y="120" width="160" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="515.0" y="144.5" text-anchor="middle">LTS 3</text>
<text class="t" x="255" y="190" text-anchor="end">40 mph [64 km/h]</text>
<rect x="265" y="164" width="160" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="345.0" y="188.5" text-anchor="middle">LTS 3</text>
<rect x="435" y="164" width="160" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="515.0" y="188.5" text-anchor="middle">LTS 3</text>
<text class="t" x="255" y="234" text-anchor="end">45 mph [72 km/h] or more</text>
<rect x="265" y="208" width="160" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="345.0" y="232.5" text-anchor="middle">LTS 4</text>
<rect x="435" y="208" width="160" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="515.0" y="232.5" text-anchor="middle">LTS 4</text></g>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 468" role="img" aria-labelledby="fig-lane-n-t fig-lane-n-d" focusable="false">
<title id="fig-lane-n-t">Streets with a painted bike lane</title>
<desc id="fig-lane-n-d">A grid of the level for a street with a painted bike lane. Under 30 mph [48 km/h] with one lane: LTS 1 if the lane is adequate, LTS 2 if narrow. At 30 mph [48 km/h], or with two or more lanes each way: LTS 2 and LTS 3. At 35 mph [56 km/h]: LTS 3 either way. At 40 mph [64 km/h], with fewer than three lanes each way: LTS 3 either way, unless the lane is mapped narrower than 5 ft [1.5 m]. At 45 mph [72 km/h] or more: LTS 4 either way.</desc>
<defs><marker id="ah-lane-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="22" text-anchor="start">Table B. A painted bike lane: you</text>
<text class="tb" x="10" y="42" text-anchor="start">ride beside the traffic</text>
<text class="tb" x="85" y="68" text-anchor="middle">Adequate lane</text>
<text class="tb" x="240" y="68" text-anchor="middle">Narrow lane</text>
<text class="t" x="10" y="98" text-anchor="start">Under 30 mph [48 km/h], one lane</text>
<rect x="10" y="108" width="145" height="40" fill="#b3e6e0" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="82.5" y="132.5" text-anchor="middle">LTS 1</text>
<rect x="165" y="108" width="145" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="237.5" y="132.5" text-anchor="middle">LTS 2</text>
<text class="t" x="10" y="174" text-anchor="start">30 mph [48 km/h], or 2+ lanes</text>
<rect x="10" y="184" width="145" height="40" fill="#57a06c" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="82.5" y="208.5" text-anchor="middle">LTS 2</text>
<rect x="165" y="184" width="145" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="237.5" y="208.5" text-anchor="middle">LTS 3</text>
<text class="t" x="10" y="250" text-anchor="start">35 mph [56 km/h]</text>
<rect x="10" y="260" width="145" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="82.5" y="284.5" text-anchor="middle">LTS 3</text>
<rect x="165" y="260" width="145" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="237.5" y="284.5" text-anchor="middle">LTS 3</text>
<text class="t" x="10" y="326" text-anchor="start">40 mph [64 km/h]</text>
<rect x="10" y="336" width="145" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="82.5" y="360.5" text-anchor="middle">LTS 3</text>
<rect x="165" y="336" width="145" height="40" fill="#f3c81a" stroke="#1c1917" stroke-width="0.8"/><text class="tk" x="237.5" y="360.5" text-anchor="middle">LTS 3</text>
<text class="t" x="10" y="402" text-anchor="start">45 mph [72 km/h] or more</text>
<rect x="10" y="412" width="145" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="82.5" y="436.5" text-anchor="middle">LTS 4</text>
<rect x="165" y="412" width="145" height="40" fill="#e3261c" stroke="#1c1917" stroke-width="0.8"/><text class="tw" x="237.5" y="436.5" text-anchor="middle">LTS 4</text>
</svg>
</div>
<figcaption>Table B is for a street with a painted bike lane {c("furth")}. The lane gives you your own space, so the same speed rates calmer than in Table A. Adequate means at least 15 ft [4.6 m] of lane and parking together beside parked cars, or at least 5.6 ft [1.7 m] with no parking. When the width or the parking is not mapped, RouteMaker assumes the worse case. A protected bike lane or a trail is LTS 1. At 40 mph [64 km/h] a lane earns LTS 3 only on a road with fewer than three through lanes each way, and only if it is buffered or not mapped narrower than 5 ft [1.5 m]; otherwise it is LTS 4. A paved shoulder at least 5 ft [1.5 m] wide earns the same LTS 3 at 40 mph [64 km/h] on a road with fewer than three through lanes each way. From 45 mph [72 km/h] a lane or shoulder earns nothing.</figcaption>
</figure>
    <p>A paved shoulder at least 4 ft [1.2 m] wide is read like a bike lane, and never worse than having
    none. On a road with one lane each way and no bike facility, traffic counts {c("ddot_volume")} move the
    level: 1,500 vehicles a day or fewer lowers it one level, and 8,000 or more raises it one level.
    Such a street left at LTS 2 (including one the 8,000 rule raised from LTS 1) that carries 5,000 or more vehicles a day is LTS 2.5. A painted
    lane, or a shoulder read as one, on a street carrying 9,000 or more is never calmer than LTS 2.5.
    Without a bike facility, trunk, primary and secondary roads are at least LTS 3, and tertiary roads
    at least LTS 2. After those minimums, in a town, a two-way street rated LTS 3 with no bike facility and no
    side path beside it is LTS 3.5 from 12,000 vehicles a day and LTS 4 from 20,000.</p>
    <p>An unnamed path or protected lane mapped as its own way beside a named street,
    once a flat LTS 1, takes a level from that street (owner's choice: fine for experienced riders, but not LTS 1): LTS
    1.5 beside a street at LTS 3 or 3.5, and LTS 2 beside one at LTS 4 or above. {PATH_CROSSINGS} A named trail
    is left alone. These are our defaults, not measured. They set the stress on the map, in the road panel and in a
    route's figures; the planner does not yet weigh these paths by them.</p>
    <p>In Virginia, a street that no single VDOT count matches, because it bends or runs past several count
    stretches, takes the highest of the VDOT counts along it, as long as they cover at least half of it and no
    street beside it already took that stretch. On a divided road, the side with no count of its own takes the
    count of the other side of the same street, from any agency.</p>
  </section>

"""

SPECIAL = f"""  <section>
    <h2 id="special">Special cases</h2>
<p>A few kinds of road have a rule of their own: country roads, fast highways, motorways, roads with a
    side path, service roads and some DC park paths. Open the box for each rule.</p>    <p>In short: rural roads are never LTS 1; rural expressways, fast multilane highways and busy two-lane
    rural highways are LTS 4.5; motorways and some side-path roads are Avoid; and some DC park paths are open to
    bikes.</p>
    
    <ul>
      <li><strong>Rural roads are at least LTS 2.</strong> LTS 1 is meant for children, and a rural road
      open to cars never qualifies, however quiet. Trails and roads closed to cars are not affected.</li>
      <li><strong>Quiet rural roads are not overrated.</strong> RouteMaker does not push a lightly used
      rural or gravel road to high stress on a default speed limit alone; it lowers a rating only for a
      clear reason, such as agency data or what riders report.</li>
      <li><strong>Country roads, by traffic and shoulder.</strong> In the November 2026 review, a rural
      two-lane road open to cars at 45 mph [72 km/h] or more, with a paved shoulder narrower than 4 ft
      [1.2 m], is LTS 2 under 400 cars a day, 2.5 at 400 to 1,500, 3 at 1,500 to 3,000, and 4 above 3,000.
      A paved shoulder of 4 ft [1.2 m] or more takes off one level, never below LTS 2, and busy two-lane
      rural highways stay LTS 4.5 (below). Where a road has no traffic count, the reviewer judges its likely
      band from its class and setting; a speed limit set by law or by default never makes a quiet country
      road high stress on its own. Slower country roads use the ordinary rules for the speed driven.
      The bands start from the Oregon Department of Transportation's rural table (Analysis Procedures
      Manual, chapter 14, Exhibit 14-17) {c("odot_apm")} and are set calmer on purpose. For a shoulder under 4 ft
      [1.2 m], Oregon gives R2 under 400 cars a day, R3 at 400 to 1,500 and R4 above 1,500 (literature). Ours is
      the same under 400, a half step calmer at 400 to 1,500, a full step calmer at 1,500 to 3,000, and the same
      above 3,000. The 3,000 split is not in Oregon's table (owner's choice). Oregon takes one level off for a
      4 to 6 ft [1.2 to 1.8 m] shoulder and up to two for 6 ft [1.8 m] or more; we take one off for any shoulder
      of 4 ft or more (our default). Why calmer: an agency rates country roads to find the ones that need a
      shoulder or a bike lane. RouteMaker chooses among the country roads a rider takes because they want to be
      out in the country, so it has to set the quietest apart from the busier ones (owner's choice).</li>
      <li><strong>Rural expressways are LTS 4.5.</strong> A posted 50 mph [80 km/h] or faster expressway
      outside a town is very high stress, but often there is no way around it. The same road in a town
      is Avoid.</li>
      <li><strong>Fast multilane highways are LTS 4.5.</strong> A trunk or primary road posted 55 mph
      [89 km/h] or faster, with two or more lanes each way or divided, is LTS 4.5 in a town or out,
      wherever a road is estimated from the tables (Maryland's highway agency rates its four-lane
      55 mph [89 km/h] roads the same way). Ramps, roads tagged as expressways
      (the rule above) and roads with a separated bike track on them or beside them keep their own
      rating.</li>
      <li><strong>Busy two-lane rural highways are LTS 4.5.</strong> Outside a town, a trunk or primary road
      with one lane each way and no bike lane or shoulder, carrying 18,000 or more vehicles a day (where Maryland's highway agency
      rates such a road 4, RouteMaker reads it as 4.5 too; the agency table above gives the exact
      conditions).</li>
      <li><strong>Motorways</strong> are closed to bikes unless signed open. One signed open to bikes is
      Avoid.</li>
      <li><strong>"Use the side path" roads</strong> (OpenStreetMap's <code>bicycle=use_sidepath</code>)
      are Avoid where the side path is mapped beside them as its own way. Where the
      road's own tags carry a track serving both directions, the road keeps the level its track earns; where they
      carry only a sidewalk open to bikes, or a track on one side of a two-way road, the road is LTS 4.5, as it may
      be the only way there; and a painted bike lane on the road is rated as the lane, as if the tag were not there,
      because bikes are plainly allowed on it (owner's choice: the tag is then a mapping error). A lane only for
      riding against a one-way's traffic does not count (our default). With no side path mapped, the road is rated
      like any other road.</li>
      <li><strong>Parking aisles and driveways open to bikes</strong> are treated as ordinary service
      roads and usable for routing, and drawn on the map. A public parking aisle with no bicycle tag, at most 500 ft
      [150 m] long, that joins the dead end of a trail to a road or path within 260 ft [80 m] is routed the
      same way, so a trail that starts in a parking lot is joined to the road beside it.</li>
      <li><strong>Alleys, driveways, parking aisles and other service roads</strong> open to cars, which would
      otherwise rate LTS 1, are LTS 1.5 across the region: they have delivery trucks,
      turning cars and blind exits. A correction can still set one differently.</li>
      <li><strong>DC park paths.</strong> Paths in DC's circle parks (Dupont, Logan and others) are open
      to bikes, and sidewalks on National Park Service land in the Central Business District and on the
      Capitol grounds are exempt from the District's sidewalk ban. At memorials where you must walk, such
      as the Martin Luther King Jr. and Franklin Delano Roosevelt memorials, routes take you there and
      you walk the last bit. The walks, paths and plazas on the US Capitol grounds, in the Senate
      Parks and round Union Square are open to bikes too, as the Capitol Police Board's rules allow {c("capitolregs")}.
      Steps, closed courtyards, dirt paths and the passages through and under the buildings stay
      closed. The walks on the Washington Monument grounds and in
      Constitution Gardens, including the Vietnam Veterans Memorial grounds, are open to bikes too. The
      Monument's plaza, the Vietnam Veterans Memorial wall, the Three Soldiers, the Vietnam Women's
      Memorial, the 56 Signers' island, the Tidal Basin's shore walks and any walk that runs into a memorial
      stay closed, because the National Mall's rules have you walk your bike through the memorials and
      along the Tidal Basin {c("namacomp")}. A path that only ends at a memorial is open. A sidewalk open to bikes beside a
      street that only authorized vehicles drive, as on the Capitol grounds, counts as a path, and the webs of short
      walks on the Capitol and Washington Monument grounds are drawn on the map.</li>
    </ul>
  
</section>

"""

NOT_RATINGS = f"""  <section>
    <h2 id="not-ratings">What never changes a rating</h2>
<p>Scenery, pavement, hills, hazard reports and junction costs can change what a route costs, but never a road's stress level.</p>    
    <ul>
      <li><strong>Scenic roads.</strong> The Scenic layer (Montgomery County Rustic Roads, Maryland
      Scenic Byways, the East Coast Greenway, U.S. Bicycle Routes, covered bridges) is off by default
      and never changes a rating or a route.</li>
      <li><strong>Pavement.</strong> DC's Pavement Condition Index {c("ddot_pci")} makes a rough DC street cost
      a little more to ride; it never changes the street's stress level.</li>
      <li><strong>Hills.</strong> The Hills slider and the climb layer change effort, not stress.</li>
      <li><strong>Hazard reports</strong> on Mass Ride appear only on the Mass Ride map, after
      review.</li>
      <li><strong>Junction costs</strong> are added when a route is planned (see
      <a href="/about/routing.html#junctions">Routing</a>); they never change a road's level.</li>
    </ul>
  </section>

"""

AVOID = f"""  <section>
    <h2 id="avoid">Avoid, and roads closed to bikes</h2><p><strong>Avoid</strong> roads are legal for bikes. Routes stay off them unless
    there is no reasonable other way. Every ride type adds a charge each time a route
    enters an Avoid road. On Everyday, the charge is about as much as 2.5 extra miles
    [4 km] of quiet street. <strong>Closed</strong> ways are never routed.</p>{fig.AVOID_FLOW}
    <div class="table-wrap" tabindex="0" role="region" aria-label="How each kind of way is treated">
<table>
<caption>How each kind of way is treated</caption>
<thead><tr><th scope="col">Kind of way</th><th scope="col">Counted as</th><th scope="col">Limits</th></tr></thead>
<tbody>
<tr><th scope="row">Avoid road (legal, but no place to send anyone)</th><td>Avoid, with a charge on entry</td><td>Used only where there is no reasonable other way</td></tr>
<tr><th scope="row">Closed to bikes, or access unclear</th><td>Not routed</td><td>Reopened only with evidence that bikes may use it</td></tr>
<tr><th scope="row">Sidewalk with no bike tag, beside a 4.5 or Avoid road</th><td>LTS 3</td><td>Last resort; not on Road Bike, any e-bike ride or Mass Ride</td></tr>
<tr><th scope="row">Sidewalk with no bike tag, beside a calmer road</th><td>LTS 4</td><td>Only where nothing else connects</td></tr>
<tr><th scope="row">Sidewalk with no bike tag in a Pennsylvania business district</th><td>{next_map("0.50.0", "Closed from the next map update", "Closed")}</td><td>State law; walked where a trail needs it (below)</td></tr>
<tr><th scope="row">Sidewalk with no bike tag in Baltimore City or Philadelphia</th><td>{next_map("0.50.0", "Closed from the next map update", "Closed")}</td><td>City law; walked where a trail needs it (below)</td></tr>
<tr><th scope="row">Short footway, crosswalk or link joining bike ways</th><td>LTS 3</td><td>Up to 33 ft to 500 ft [10 to 150 m] by kind (below)</td></tr>
<tr><th scope="row">Footway signed walk your bike</th><td>Walked</td><td>Under 500 ft [150 m]{next_map("0.57.0", "; from the next map update, under 980 ft [300 m]", ", or 980 ft [300 m]")} through a tunnel (our defaults); longer ones are closed</td></tr>
<tr><th scope="row">Informal path of 160 ft [50 m] or less joining dead ends</th><td>Walked</td><td>Directions say to walk your bike</td></tr>
</tbody>
</table>
</div>
    <h3>Closed to bikes</h3>
    
    <p><strong>Closed to bikes</strong> is different. It means you may not ride
    there at all, and routes do not use it. Examples are roads and paths inside
    military bases and secured government sites, gated communities,
    and ways signed no bicycles. When
    it is unclear whether bikes are allowed, RouteMaker treats the way as closed. A
    closed way can be reopened by hand when there is evidence that bikes may use it, and an open one closed
    by hand when it is seen on the ground not to be a way to ride. Such a closure is loaded by hand
    and takes effect at the map update after that. The first is a 360 ft [110 m] dirt path between houses in
    Silver Spring, from Elkhart Street to the Grace Church Road crossing at 3rd Avenue, which OpenStreetMap maps
    only as a path: it is closed, and no longer drawn as a trail.
    Four more kinds are closed. A farm or forest track (OpenStreetMap's
    <code>highway=track</code>) is closed when nothing shows it is public: no route number, no tag
    opening it, no name, not on a bike or hiking route and not mostly inside a park. That is about
    1,500 mi [2,500 km] of tracks, no longer drawn in stress colors. Golf course cart paths, walks and drives are
    closed, as is a mapped cart path anywhere. Public streets, their sidewalks, numbered roads, ways on
    a bike route or tagged open to bikes, and trails that run on beyond the course stay open.
    {next_map("0.50.0", "From the next map update, trails", "Trails")} shared with ATVs and dirt bikes, with no tag that opens them to bikes, are used only by
    Mountain Bike routes with the ATV trails switch on. Most are in southern West Virginia{next_map("0.50.0", ", outside today's map", "")}, and are likely the
    Hatfield-McCoy trails, which list mountain biking among their uses. Riding there is legal, but they are shared
    with off-road vehicles, so the switch is off unless you turn it on, and every other ride type stays off them
    (owner's choice). A route on one warns you: "Shared with ATVs and dirt bikes. A trail permit may be required."
    They have no trail level of their own (they count as level 2): their trail colors rate them for ATVs, not bikes.
    Zip-line courses (OpenStreetMap tag <code>highway=via_ferrata</code>) were never routed and are no longer drawn
    in stress colors either.
    Airports are closed too, as working sites: their service roads, tracks and airfield paths are no longer
    routed or drawn, while public streets and the trails past them, such as the Mount Vernon Trail,
    stay open. Worn paths mapped as informal are usually closed, but a short
    one, 160 ft [50 m] or less, that links the dead end of a street or bike path to another way open
    to bikes, at least one of them a path, and that nothing else closes, is walked instead: routes may use it and say to walk your bike there.</p>
    <h3>Sidewalks and short links</h3>
    <p>Sidewalks are the exception. A sidewalk or crosswalk with no bike
    tag is ridden as a last resort. Beside a road rated 4.5 or Avoid it counts as LTS 3, and a route
    takes it over that road from the middle of the traffic slider toward Calm at any cost. Beside a calmer road, LTS 4
    included, the road is taken, and the sidewalk counts as LTS 4 and is used only where nothing else
    connects. A sidewalk beside an LTS 4 road posted or recorded at 45 mph [72 km/h] or
    more counts as LTS 3 too (a speed RouteMaker only assumes does not count), and so does a sidewalk beside no road,
    such as a walk joining two dead ends of a street. A sidewalk that a rater rates below LTS 3, where the law lets
    bikes ride it, is priced as a path. A sidewalk beside calm roads only, rated below LTS 3, is priced above an LTS 4 road: the route keeps to the calm
    road, where drivers turning at driveways look for traffic, and rides that sidewalk only where nothing else
    connects. That holds where a rating calls the sidewalk a side path; where the map lets bikes use it,
    it is priced as a sidewalk, and the calm road still wins.</p>
    <p>Connectors, such as a walk between two cul-de-sacs or where a trail meets a sidewalk, keep a link's price, not
    the last resort's. Road Bike and e-bike rides (Cargo with electric assist too) ride no sidewalk: where a trail ends on one, they walk it to the street,
    and they walk a connector. A route's time on a sidewalk is figured at 6 mph [10 km/h], and every ride type on a bike counts that time
    when choosing a route: a stretch of sidewalk longer than about 330 ft [100 m] costs the minutes it takes at 6 mph
    [10 km/h],
    so a route about as calm that gets there sooner wins, and a shorter connector costs nothing extra. Direct, Group Ride and any ride planned faster than
    15 mph [24 km/h] weigh a stretch of sidewalk longer than about 330 ft [100 m], crosswalks included, as they
    weigh an Avoid road when
    choosing a route, so they take one only where nothing better goes; shorter connectors are not counted. The sidewalk
    speed is the owner's choice; the length and the speed cut-off are our defaults, not measured.</p>
    <p>Where a bike path stops up to about 160 ft [50 m] short of a bike lane, side path or street, the
    short footway between them counts as LTS 3. So does a plain footway (paved or of
unknown surface, with no bike tag and no hiking marks) of up to 500 ft [150 m] from a street's dead end to a sidewalk,
crosswalk, street or bike path, such as the path from the end of Flack Street to the Glenmont Metro; dirt paths and
hiking trails are left out. A crosswalk that carries a trail across a road, up to
about 160 ft [50 m] long, counts as LTS 3 too, such as the Little Falls Trail's crossing of Arlington Road; the
crossing itself is priced as a junction. So does a run of footways with no bike tag, up to 160 ft [50 m] long,
joining a trail to another way open to bikes where riding round would take 1,000 ft [300 m] or more (our default,
unmeasured), such as the footway from a cycleway to the service road by the Bethesda Trolley Trail. A footway of up to 33 ft [10 m] that
joins a trail to a corner crosswalk, a sidewalk or another trail is ridden too, so a side path reaches the
crosswalk at its corner.</p>
    <p>A few feet of sidewalk with no bike tag (up to 33 ft
[10 m] in all) between a crosswalk and a trail or a sidewalk open to bikes is part of the trail's crossing, so it and
the crosswalk are rated LTS 3, not LTS 4. A longer sidewalk stays a last resort, but where a route
rides up to 33 ft [10 m] of it to reach a trail, those feet count as LTS 3. A traffic island between the two halves of a crosswalk is ridden as the crosswalk is, and a trail crossing
through an island counts as one crossing, so a side path can reach a trail across a split crossing (Powder Mill
Road at Ammendale Road). A crosswalk over a slip lane adds a wait to the route's
    time. Mass Ride rides no sidewalks, DC's downtown sidewalks stay closed, and escalators are closed to bikes, so routes take the
    elevator.</p>
    <p id="business-sidewalks">{next_map("0.50.0", "From the next map update, sidewalks in Pennsylvania's business districts are", "Sidewalks in Pennsylvania's business districts are")}
    closed to bikes by state law {c("pa3508")}: where businesses line at least 300 ft [91 m] of a 600 ft [183 m]
    stretch, both sides added {c("pa102")}. RouteMaker works this out from OpenStreetMap, so it can miss some.
    Crosswalks, sidewalks marked open to bikes and bike routes stay open. Where a trail ends on a closed sidewalk,
    walk your bike to the street. {next_map("0.50.0", "The same update closes Baltimore City's and Philadelphia's sidewalks", "Baltimore City's and Philadelphia's sidewalks are closed")}
    the same way, by city law {c("balt_sidewalk", "phila_sidewalk")}.</p>
    <h3>Mountain-bike and dirt trails</h3>
    <p>Mountain-bike trails are closed on most ride types. Mountain Bike rides them up to the hardest level you
    choose, and so do the everyday ride types with one of Surface's MTB trail choices. Gravel and Mountain Goat ride
    unrated and Green (level 1) ones. A trail signed no bicycles stays closed on every ride type. A stop, via point
    or end you put on an unrated dirt trail opens it on most other ride types: see
    <a href="/about/trails.html#dirt-default">A dirt trail on other ride types</a>.</p>
    <h3>Short links the trail rules close</h3>
    <p>A short link of 500 ft [150 m] or less that the trail rules alone close
    (a path kept for mountain bikes, a natural surface, an untagged park path, a footpath for walkers, a faint line,
    a hiking route or grade, a farm track or a work site) opens again where it joins ways open to bikes at
    both ends, one of them a trail or a public street. A paved or untagged one is ridden. A dirt, rough or
    hiking-rated one, or one kept for mountain bikes, is walked, and the directions say to walk your bike; Gravel,
    Mountain Goat and Mountain Bike still ride one kept for mountain bikes. Private, military, golf, zoo, informal and
    singletrack paths, and any signed no bicycles, stay closed.</p>
  
</section>

"""

HAZARDS = f"""  <section>
    <h2 id="hazards">Cobblestones and rails in the road</h2>
<p>Some roads have cobblestones or old rails set in the road, such as Georgetown's O and P Streets NW
    or H Street NE. Routes price them like a busy LTS 4 road, so they use one only when the way around is as
    bad. The road keeps its own stress rating.</p>    <ul>
      <li><strong>What counts:</strong> cobbles are OpenStreetMap's <code>surface=sett</code>,
      <code>cobblestone</code>, <code>cobblestone:flattened</code> or <code>unhewn_cobblestone</code>. Rails are a
      street-running tram line (<code>railway=tram</code>, an embedded railway, or a disused tram line whose rails
      remain) along the road, or a road tagged <code>embedded_rails</code>.</li>
      <li><strong>The reviewed list</strong> adds what the map misses: O and P Streets NW from Wisconsin Avenue to
      35th Street (setts and old trolley tracks), and the old DC Streetcar rails on H Street NE and Benning Road
      NE.</li>
      <li><strong>The price:</strong> the road is priced as LTS 4 for every ride type, whatever its own level
      (owner's choice). A path is never priced this way: a path with a hazard is marked when a route uses it,
      not avoided.</li>
      <li><strong>Ferries</strong> are marked on a route too: check times, fare and bike rules.</li>
      <li><strong>Mass Ride</strong> counts every level alike, so it leaves the rail streets out instead: it
      crosses rails only square on, at a cross street, and moves a point on a rail street to the nearest cross
      street. Where no route exists without them, it rides them and marks them.</li>
    </ul>
    
    <p>When a route does ride one, a dark circle with an amber "!" marks it on the route,
    the directions name it, and Ride warns you ahead. The rest of the map does not show
    them. Hazards come from OpenStreetMap, plus a short reviewed list for ones it
    misses.</p>
    <p>{next_map("0.50.0", "From the next map update, a trail", "A trail")} shared with ATVs and dirt bikes is marked and named the same way, with "A trail permit may be
    required." Only Mountain Bike routes with ATV trails on use one, and it is not priced: see
    <a href="#avoid">roads closed to bikes</a>.</p>
  
</section>

"""

CORRECTIONS = """  <section>
    <h2 id="corrections">Corrections</h2>
<p>Map data is not always right. A road is rated again when its facts change or riders answer a
    survey spot on it, and its rating can also be corrected by hand. Where a correction has a published note, a
    route that uses that road says why.</p>    <ul>
      <li><strong>Survey spots</strong> are roads whose rating was a low-confidence call. The Survey spots layer
      shows them, and a rider can tap one, or answer the ones a ride passed, to say what it is like there.</li>
      <li><strong>A hand correction</strong> can move a road's level up or down, or set a minimum ("at least this
      level"). A minimum only raises: the road gets the higher of its own level and the minimum, so a 3.5 minimum
      raises a 3 road to 3.5 and leaves a 4 road as it is.</li>
      <li><strong>Reasons</strong> include fast drivers, poor sightlines, a dangerous merge, or one road being the
      better choice among similar ones. Most corrections are hidden. Notes describe the road and its traffic,
      never a neighborhood or its people.</li>
    </ul>
    
    <p>Re-rated roads change on the map overnight, and in routes with the map's following update. Other
    changes show at a later map update.</p>
    <p>Anyone, signed in or not, can suggest a rating from the road panel, with Suggest a
    change. A person reviews each suggestion; none is applied automatically.</p>
  
</section>

"""

ROUTES = f"""  <section>
    <h2 id="routes">How ride types and the slider use the ratings</h2>
<p>A route is chosen by adding up the cost of every stretch it rides. The
    yardstick is a quiet street: a mile of quiet street counts as 1 calm mile. A
    busier stretch costs more, as if it were longer.</p>
{fig.RIDE_COSTS}    
    <p>Their level adds nothing at LTS 1 or 2, except on Trailmaxxing, Cargo with passengers, Tandem and Calm, where low-stress streets (LTS 2) count a little extra.
    A quiet street counts as 1.
    Traffic-free paths and protected bike lanes count for less, and painted bike
    lanes a little less (except on Mass Ride), so routes lean toward them.</p>
    <p>The table shows how many calm miles one mile of each busier level counts as.
    Each figure is a range, because faster and wider roads of the same level cost
    more.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Cost table, scrolls sideways">
      <table>
        <caption>Calm miles per mile, at each ride type's starting slider</caption>
        <thead>
          <tr><th scope="col">Ride type</th><th scope="col">LTS 3</th><th scope="col">LTS 4</th><th scope="col">LTS 4.5</th><th scope="col">Avoid</th></tr>
        </thead>
        <tbody>
          <tr><th scope="row">Direct</th><td>1.2 to 1.4</td><td>2.1 to 2.3</td><td>7.8 to 8.0</td><td>LTS 4.5, plus entry charge</td></tr>
          <tr><th scope="row">Group Ride, Road Bike, Mountain Goat</th><td>1.9 to 2.8</td><td>5.4 to 6.3</td><td>11 to 12</td><td>LTS 4.5, plus entry charge</td></tr>
          <tr><th scope="row">Everyday, Gravel, E-bike, Cargo carrying cargo</th><td>2.9 to 5.8</td><td>13 to 16</td><td>19 to 21</td><td>LTS 4.5, plus entry charge</td></tr>
          <tr><th scope="row">Cargo with passengers, Tandem</th><td>3.2 to 6.8</td><td>16 to 19</td><td>21 to 25</td><td>LTS 4.5, plus entry charge</td></tr>
          <tr><th scope="row">Trailmaxxing</th><td>6</td><td>11, avoided before anything else</td><td>15, avoided before anything else</td><td>16, avoided before anything else</td></tr>
          <tr><th scope="row">Calm</th><td>11</td><td>16, as Avoid</td><td>16, as Avoid</td><td>16, plus entry charge, avoided before anything else</td></tr>
          <tr><th scope="row">Mass Ride</th><td>1</td><td>1</td><td>1</td><td>1, plus entry charge</td></tr>
        </tbody>
      </table>
    </div>
    <p>The traffic-stress slider changes these figures:</p>
    <ul>
      <li><strong>Toward calm:</strong> busy roads count for more.</li>
      <li><strong>Near the top:</strong> RouteMaker also searches for calmer routes
      itself, and will add real distance to avoid busy roads.</li>
      <li><strong>At the top:</strong> routes are ranked by the least LTS 4 and very
      high stress junctions first. Next comes the least LTS 3 and higher stress
      junctions, then distance. A longer route wins only when the extra miles buy a
      real cut in stress: about 1 mile [1.6 km] of LTS 3 avoided for each 5 miles
      [8 km] added. LTS 4 and Avoid count for more.</li>
    </ul>
    <ul>
      <li>Trailmaxxing, Cargo with passengers, Tandem, Calm, Bikeshare, Rebalance Ride,
      Bikeshare + transit and Mountain Bike never pick a route with more LTS 4, Avoid and very high stress crossings, counted together,
      than the router's own first route.</li>
      <li>On Trailmaxxing, Cargo with passengers and Tandem, a mile of LTS 2 also costs a
      quarter of what a mile of LTS 3 adds, so those routes lean toward LTS 1 streets.
      Like LTS 3's extra cost, it fades to nothing at the slider's busiest end.</li>
      <li>Every other ride but Calm counts a mile of LTS 2 at 3% of what a
      mile of LTS 3 adds, and 1.5 at half that: enough to break a tie between routes
      that are otherwise alike (our default). It fades the same way.</li>
      <li>Calm reads every road and junction one level busier than it
      is, so it strongly prefers paths and LTS 1 streets, and has no limit on how far
      it goes around a busy road (owner's choice). Heavy-traffic roads (LTS 4 and 4.5) count as
      Avoid: a way round them is always taken, however long; a way round an LTS 3 road must be worth its extra
      miles.</li>
      <li>On every ride type except Mass Ride, Walk, Walk + transit and Run, you can move the slider
      from where the ride type starts it.</li>
      <li>A route will never get busier just because you asked it to avoid
      hills.</li>
    </ul>
    <p><a href="/about/routing.html">Routing</a> lists everything else a route pays for, with a worked
    example.</p>
      <h3>What each slider position does</h3>
    <div class="table-wrap" tabindex="0" role="region" aria-label="The traffic slider's positions">
<table>
<caption>The traffic slider's positions</caption>
<thead><tr><th scope="col">Position</th><th scope="col">What changes</th></tr></thead>
<tbody>
<tr><th scope="row">0 to 70</th><td>The router's road weight (Valhalla's <code>use_roads</code>) falls in a straight line from 1.0 to 0.10, so busy roads cost more and more. Everyday starts at 70.</td></tr>
<tr><th scope="row">70 to 80</th><td><code>use_roads</code> falls on from 0.10 to 0, the router's strongest setting.</td></tr>
<tr><th scope="row">80 to 100</th><td>A calm search of RouteMaker's own adds distance to skip busy roads: the detour accepted for each mile of LTS 3 avoided rises from 0 to about 0.6 mi at 85, 1.8 at 90, 4.4 at 95 and 8.5 at 99. LTS 4 counts twice and Avoid three times. The route stays within 1.6 times the router's quickest route (and at least 1 mi [1.6 km] more), or, at 100 with a target distance, 1.25 times the target (1.6 on Trailmaxxing). Calm has no limit unless you set a target. The route says how much longer it is.</td></tr>
<tr><th scope="row">100</th><td>Routes are ranked by stress first, as described above.</td></tr>
</tbody>
</table>
</div>
    <p>The positions and rates are our defaults, not measured.</p>
</section>

"""

JUNCTIONS = f"""  <section>
    <h2 id="junctions">Junction warnings</h2><p>Crossings and turns add to a route's cost. Crossing a busy road from a stop sign costs about as much
    as a third of a mile of quiet street; a signal makes it far cheaper. The hardest junctions cost up to 2
    miles [3.2 km]. Orange and red markers flag the hard ones; tap one to see each move there.</p><figure id="fig-junction-costs" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 640 276" role="img" aria-labelledby="fig-junction-costs-t fig-junction-costs-d" focusable="false" style="min-width:460px">
<title id="fig-junction-costs-t">What a crossing costs a route</title>
<desc id="fig-junction-costs-d">Bars of the base cost of crossing a road, in calm miles of quiet street: an LTS 3 road at a signal 0.03, an LTS 4 road at a signal 0.11, an LTS 3 road from a stop sign 0.30, an LTS 4 road from a stop sign 0.76, and the hardest junctions with no signal up to 2. Dashed lines mark the orange marker from 0.15 and the red marker from 0.59.</desc>
<defs><marker id="ah-junction-costs" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line x1="246.2" y1="22" x2="246.2" y2="226" stroke="#c2410c" stroke-width="2" stroke-dasharray="5 3"/>
<text class="ts" x="249.25" y="18" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">orange marker from 0.15</text>
<line x1="323.2" y1="38" x2="323.2" y2="226" stroke="#c81e1e" stroke-width="2" stroke-dasharray="5 3"/>
<text class="ts" x="326.25" y="34" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">red marker from 0.59</text>
<text class="t" x="210" y="69" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 3 road, signal</text>
<rect class="fillacc" x="220" y="56" width="5.2" height="16" rx="2"/>
<text class="tb" x="231.25" y="69" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.03</text>
<text class="t" x="210" y="103" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 4 road, signal</text>
<rect class="fillacc" x="220" y="90" width="19.2" height="16" rx="2"/>
<text class="tb" x="245.25" y="103" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.11</text>
<text class="t" x="210" y="137" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 3 road, stop sign</text>
<rect class="fillacc" x="220" y="124" width="52.5" height="16" rx="2"/>
<text class="tb" x="278.5" y="137" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.30</text>
<text class="t" x="210" y="171" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 4 road, stop sign</text>
<rect class="fillacc" x="220" y="158" width="133.0" height="16" rx="2"/>
<text class="tb" x="359.0" y="171" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.76</text>
<text class="t" x="210" y="205" text-anchor="end" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">Hardest, no signal (cap)</text>
<rect class="fillacc" x="220" y="192" width="350.0" height="16" rx="2"/>
<text class="tb" x="576.0" y="205" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">2.00</text>
<line class="axis" x1="220" y1="230" x2="570" y2="230"/>
<line class="axis" x1="220.0" y1="230" x2="220.0" y2="235"/>
<text class="ts" x="220.0" y="248" text-anchor="middle">0</text>
<line class="axis" x1="307.5" y1="230" x2="307.5" y2="235"/>
<text class="ts" x="307.5" y="248" text-anchor="middle">0.5</text>
<line class="axis" x1="395.0" y1="230" x2="395.0" y2="235"/>
<text class="ts" x="395.0" y="248" text-anchor="middle">1</text>
<line class="axis" x1="482.5" y1="230" x2="482.5" y2="235"/>
<text class="ts" x="482.5" y="248" text-anchor="middle">1.5</text>
<line class="axis" x1="570.0" y1="230" x2="570.0" y2="235"/>
<text class="ts" x="570.0" y="248" text-anchor="middle">2</text>
<text class="ts" x="395.0" y="266" text-anchor="middle">calm miles</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 350" role="img" aria-labelledby="fig-junction-costs-n-t fig-junction-costs-n-d" focusable="false">
<title id="fig-junction-costs-n-t">What a crossing costs a route</title>
<desc id="fig-junction-costs-n-d">Bars of the base cost of crossing a road, in calm miles of quiet street: an LTS 3 road at a signal 0.03, an LTS 4 road at a signal 0.11, an LTS 3 road from a stop sign 0.30, an LTS 4 road from a stop sign 0.76, and the hardest junctions with no signal up to 2. Dashed lines mark the orange marker from 0.15 and the red marker from 0.59.</desc>
<defs><marker id="ah-junction-costs-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<line x1="31.3" y1="26" x2="31.3" y2="290" stroke="#c2410c" stroke-width="2" stroke-dasharray="5 3"/>
<text class="ts" x="34.349999999999994" y="22" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">orange marker from 0.15</text>
<line x1="88.1" y1="42" x2="88.1" y2="290" stroke="#c81e1e" stroke-width="2" stroke-dasharray="5 3"/>
<text class="ts" x="91.11" y="38" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">red marker from 0.59</text>
<text class="t" x="12" y="60" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 3 road, signal</text>
<rect class="fillacc" x="12" y="66" width="3.9" height="16" rx="2"/>
<text class="tb" x="21.869999999999997" y="79" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.03</text>
<text class="t" x="12" y="106" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 4 road, signal</text>
<rect class="fillacc" x="12" y="112" width="14.2" height="16" rx="2"/>
<text class="tb" x="32.19" y="125" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.11</text>
<text class="t" x="12" y="152" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 3 road, stop sign</text>
<rect class="fillacc" x="12" y="158" width="38.7" height="16" rx="2"/>
<text class="tb" x="56.699999999999996" y="171" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.30</text>
<text class="t" x="12" y="198" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">LTS 4 road, stop sign</text>
<rect class="fillacc" x="12" y="204" width="98.0" height="16" rx="2"/>
<text class="tb" x="116.04" y="217" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">0.76</text>
<text class="t" x="12" y="244" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">Hardest, no signal (cap)</text>
<rect class="fillacc" x="12" y="250" width="258.0" height="16" rx="2"/>
<text class="tb" x="276.0" y="263" text-anchor="start" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round">2.00</text>
<line class="axis" x1="12" y1="294" x2="270" y2="294"/>
<line class="axis" x1="12.0" y1="294" x2="12.0" y2="299"/>
<text class="ts" x="12.0" y="312" text-anchor="middle">0</text>
<line class="axis" x1="76.5" y1="294" x2="76.5" y2="299"/>
<text class="ts" x="76.5" y="312" text-anchor="middle">0.5</text>
<line class="axis" x1="141.0" y1="294" x2="141.0" y2="299"/>
<text class="ts" x="141.0" y="312" text-anchor="middle">1</text>
<line class="axis" x1="205.5" y1="294" x2="205.5" y2="299"/>
<text class="ts" x="205.5" y="312" text-anchor="middle">1.5</text>
<line class="axis" x1="270.0" y1="294" x2="270.0" y2="299"/>
<text class="ts" x="270.0" y="312" text-anchor="middle">2</text>
<text class="ts" x="141.0" y="330" text-anchor="middle">calm miles</text>
</svg>
</div>
<figcaption>A signal makes a crossing far cheaper. Faster, wider and busier roads raise these base costs; markers turn orange from 0.15 and red from 0.59 calm miles [0.94 km; 3,100 ft] {c("rm_junctions")}.</figcaption>
</figure>
    <h3>The cost model</h3>
    <p>Each crossing and turn is priced in calm miles, the extra distance of quiet street it is worth. The base
    costs follow the published route-choice studies {c("broach", "zimmermann")}, set at the top of their ranges (owner's choice).
    Faster, wider or busier roads, and rural stop signs (x1.25), cost more again. The full model is in
    our junction notes {c("rm_junctions")}.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Base junction costs">
<table>
<caption>Base junction costs, before speed, lanes and traffic</caption>
<thead><tr><th scope="col">Movement</th><th scope="col" class="num">Calm miles</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Cross an LTS 3 road from a stop sign</th><td class="num">0.30 [0.49 km; 1,600 ft]</td><td>Literature (top of range)</td></tr>
<tr><th scope="row">Cross an LTS 4 road from a stop sign</th><td class="num">0.76 [1.22 km; 4,000 ft]</td><td>Owner's choice (a little above the range)</td></tr>
<tr><th scope="row">Cross at a signal</th><td class="num">0.03 to 0.11 [150 to 600 ft]</td><td>Our default</td></tr>
<tr><th scope="row">Left turn at a signal, at most</th><td class="num">0.14 [0.23 km; 750 ft]</td><td>Our default: a two-stage turn</td></tr>
<tr><th scope="row">Hardest junction, LTS 4, no signal, at most</th><td class="num">2.00 [3.22 km; 10,560 ft]</td><td>Owner's choice</td></tr>
<tr><th scope="row">Quiet street meets quiet street</th><td class="num">almost nothing</td><td>Owner's choice</td></tr>
</tbody>
</table>
</div>
    <p>Left turns cost more than right turns, and changing lanes to reach a left turn costs more on busier and
    faster roads.</p>
    <h3>Rated junctions</h3>
    <p>From DC to Baltimore and in Southwest Florida, our raters have also rated every junction a bike rides through,
    movement by movement: straight across the
    busiest road, a left off or onto it, and straight on along it. Each movement has a stress level on the road
    scale and the seconds a rider loses there. The movement your route makes sets the junction's cost in place of
    the formula's; a right turn keeps the formula's. Elsewhere junctions are estimated
    (<a href="/about/coverage.html">Where it works</a>): by a model trained on our raters'
    ratings where we have its estimate (crossings and left turns only, no seconds), otherwise by the formula. Raters also get a computed wait for a gap where the busiest road
    does not stop, after Furth et al. {c("furth2026")}, as a starting point for its seconds. A junction rating a rider
    suggested and a reviewer approved still comes first, and Mass Ride keeps its own junction reading. A divided
    road's crossing counts once, not at each half.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="What a rated movement costs">
<table>
<caption>What a rated movement costs</caption>
<thead><tr><th scope="col">Rated level</th><th scope="col" class="num">Calm miles</th><th scope="col">Label</th></tr></thead>
<tbody>
<tr><th scope="row">Below 2.5</th><td class="num">0</td><td>Owner's choice</td></tr>
<tr><th scope="row">2, giving way to traffic that does not stop</th><td class="num">0.08 [400 ft]</td><td>Our default, unmeasured (half a 2.5)</td></tr>
<tr><th scope="row">2.5</th><td class="num">0.15 [800 ft]</td><td>Our default (halfway)</td></tr>
<tr><th scope="row">3</th><td class="num">0.30</td><td>As the formula's LTS 3 crossing</td></tr>
<tr><th scope="row">3.5</th><td class="num">0.53</td><td>Our default (halfway)</td></tr>
<tr><th scope="row">4</th><td class="num">0.76</td><td>As the formula's LTS 4 crossing</td></tr>
<tr><th scope="row">4.5</th><td class="num">about 1.4</td><td>Our default, unmeasured (halfway)</td></tr>
<tr><th scope="row">5</th><td class="num">2</td><td>Owner's choice</td></tr>
</tbody>
</table>
</div>
    <p>"Giving way" means a stop sign or nothing on your side, a crosswalk alone included, so a signal or an
    all-way stop nearby can be worth a short way around.</p>
    <h3>Time of day</h3>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Junction costs by ride time">
<table>
<caption>Junction costs with a busy road, by ride time</caption>
<thead><tr><th scope="col">Ride time</th><th scope="col" class="num">Multiplier</th></tr></thead>
<tbody>
<tr><th scope="row">Weekday rush, 7 to 10 AM and 4 to 7 PM</th><td class="num">x1.25</td></tr>
<tr><th scope="row">Weekday rush, crossing or left onto an LTS 4 or Avoid road with no signal</th><td class="num">x2, at least 1.86 calm mi</td></tr>
<tr><th scope="row">Other weekday hours to 9 PM</th><td class="num">x1.0</td></tr>
<tr><th scope="row">Weekend daytime</th><td class="num">x0.85</td></tr>
<tr><th scope="row">Night, 9 PM to 7 AM, in a city or suburb</th><td class="num">x0.5</td></tr>
<tr><th scope="row">Night, outside them</th><td class="num">x0.85</td></tr>
</tbody>
</table>
</div>
    <p>The direction comes from a small sensor study {c("caviedes")}, which found peak stress about 1.75 times off-peak;
    the sizes are the owner's choice, milder because that sample is small. The night factors are our own
    judgment. Quiet-street stops are not scaled.</p>
    <h3>On the map and the junction card</h3>
    <p>A junction our raters rated, or our trained model estimated, shows as a small dot in its level's stress color. Along your route, each junction the
    route marks is a dot in the color of the movement the route makes there. On the map, the junctions at LTS 3
    or more, every junction with a traffic signal and every all-way stop show from zoom 17, and the
    rest only at the closest zoom. A junction shows only where a road meets: where only paths and sidewalks
    join, as in a park, there is no dot. A junction on the route that the route does not mark keeps the map's
    dot, in the color of its hardest movement. On a ride, the turn card at a movement rated 3 or more has a border
    in that movement's color.</p>
    <p>A tap on a dot opens a card in the middle of the screen, with the map dimmed; a tap beside it closes it.
    Under its title it says how the junction is controlled (a traffic signal, an all-way stop, a stop or yield
    sign, a crosswalk with neither, or none), marked "estimated" where the map has none, and it names each
    movement by its road, such as "Across Rhode Island Ave NE". It lists each movement that can be made
    there, with its level and, where our raters rated it, its wait. <strong>Street View</strong> shows it in Google,
    in a new tab. On a route's own marker the route's movement is in view, and the rest and what
    the junction costs open under "Other moves and cost".</p>
    <p>The card also draws the junction: its roads at their real directions with their names, a compass rose,
    and a dot on each way in; ways in that meet close together share one dot. Tap a dot to see the movements from
    that way in, each an arrow in its level's color. A movement a one-way rules out is a gray dashed arrow ending
    in a cross; if no way in allows it, the list says it is not possible. An unrated movement is not drawn, but
    the planner still prices it. On a route, the card opens on the route's own way in with its maneuver drawn
    bold; elsewhere, on the way in of its hardest movement. Each movement is rated once, for its hardest
    approach, so it has the same color from every direction.</p>
    <p>At the foot of the card, "What the rating rests on" lists what the raters were given: the signal or sign
    mapped there and each road's speed limit, traffic and lanes, as in a road's own panel. A value from a record
    shows its source; one inferred is marked "estimated". The card also says what no map holds (signal timing,
    which approaches stop, sight lines), which the raters assumed were ordinary. Where our trained model set the levels,
    it says "Estimated by our trained model".</p>
    <h3>Speeds and warnings</h3>
    
    <p>Where no speed limit is mapped, junction costs use the legal default limit of
    the District or the state, such as Maryland, Virginia or West Virginia {c("ddot20", "md_speed_law", "va_speed_law", "wv_speed_law")}.</p>
    <p>Every road at a junction, your own included, is priced by its traffic rather than its bike lane
    where that is busier than its level on the map, at every control, signals and all-way stops included: a
    bike lane does nothing for a rider waiting for a gap in the traffic beside it. A road with two or more
    through lanes each way (three or more on a one-way) is LTS 3 above 20 mph [32 km/h] and LTS 4 from 30 mph
    [48 km/h], unless a count shows 8,000 vehicles a day or fewer and it is under 35 mph [56 km/h]. A narrower
    road is read as riding in its traffic with no bike lane, from its posted speed and count, half steps
    included; one with no posted speed keeps its map level. The road's color on the map does not change,
    and the warning still names the map's level (see <a href="/about/routing.html#junctions">Routing</a>).</p>
    <ul>
      <li><strong>Higher stress junction</strong> (orange marker): a cost of 0.15 calm
      miles [0.24 km; 800 ft] or more.</li>
      <li><strong>Very high stress junction</strong> (red marker): 0.59 calm miles
      [0.94 km; 3,100 ft] or more.</li>
    </ul>
    <p>Each warning in the route description describes the road, the movement and
    the control, in words.</p>
    <p>Each warning in the route's junction list, and the card a marker opens, gives
    that junction's own cost in calm miles, for example "Costs 0.74 calm mi (1.19 calm
    km), more at rush hour". The words after the figure appear only where the ride time
    changed it.</p>
  
</section>

"""

STRESS_CHART = """  <section>
    <h2 id="stress-chart">The stress chart</h2>
<p>Under a route's elevation chart, a second chart shows how stressful the route
    is along its length, so short busy stretches and bad crossings stand out. It is on
    every ride type except Mass Ride.</p>    
    <p>The chart shows calm miles per mile (a calm mile is explained under
    <a href="#routes">How ride types and the slider use the ratings</a>). Each road counts
    what the routing charges for its traffic, by its own speed, lanes and bike lane. About
    1 means all quiet streets. Traffic-free paths and protected bike lanes count for less,
    painted bike lanes a little less, and busier and faster roads for more. Each point is worked
    out over the mile [1.6 km] around it, or less near the start and end. Crossings count too: a crossing's cost is added to every
    point within half a mile [0.8 km] of it. So a quiet street that crosses many busy
    roads can read higher than a straight, busier one.</p>
    <ul>
      <li>The scale is logarithmic, from 0.5 at the bottom (lower values sit on it) to a top of 2, 5,
      10, 20, 50 and so on: the first above the route's highest value and at least 1.15 times the LTS 4 line.
      So a stretch at 1.4 and a spike at 14 both show, and 1 to 2 takes as much height as 5 to 10.</li>
      <li>The area under the line is colored like the map: low stress, LTS 3 level,
      and LTS 4 level or higher, with the same patterns as the stress bar. Dotted
      lines mark where the color changes, for example "LTS 3 from 2.7" and "LTS 4 from
      9.3" on the Everyday ride type at its starting slider. These change with the ride
      type and the slider.</li>
      <li>A dashed line shows each stretch's own figure, so a short busy stretch still
      shows at its true level.</li>
      <li>Avoid stretches are magenta blocks marked "AVOID", or "A" where short. Just
      above the stress chart, each marked junction is drawn in its level's stress color: a triangle for LTS 3 to 3.5
      and a diamond for LTS 4 or more. It is filled where our raters rated it, and hollow where the
      planner estimated it. Ride's graph of the road ahead marks junctions the same way. Other crossings count in the line but
      have no marker.</li>
    </ul>
    <p>Without the picture: the chart is a slider named "Elevation and rolling stress
    along the route". Tab to it and use the arrow keys to move along the route. Page Up
    and Page Down move further, Home and End go to the ends, and C goes to the next
    climb. At each point it says the mile, the elevation and grade, the stress of the
    stretch you are on, and how the mile around reads, for example "1.4 calm miles per
    mile, LTS 1 to 2 level". It then gives the next junction to watch. The summary above
    the chart gives the route's total in calm miles (with calm kilometers), the average,
    and the most stressful mile and what is in it. Under the chart, a section you can
    open, "Climbs and rolling stress as tables", lists the figure every half mile
    [0.8 km] on shorter routes, and less often on longer ones.</p>
    <p>If the router could not give a road's speed and lanes, that road is priced by its
    stress level instead, and the chart's key then calls the figure an estimate.</p>
  </section>

"""

MASS_RIDE = f"""  <section>
    <h2 id="mass-ride">Mass Ride</h2>
<p>Mass Ride plans for a large group that takes the whole lane, so traffic stress hardly matters to it.
    Its map shows how many riders each road can carry instead. <a href="/about/mass-ride.html">Mass Ride</a>
    explains its method.</p>
<details class="more"><summary>More: Mass Ride</summary>
<div class="more-body">
    <ul>
      <li>Its traffic slider is fixed at the most direct end. LTS 3 and LTS 4 cost nothing extra, and only Avoid
      roads are charged.</li>
      <li>Its map shows riders per minute each road can carry, in the District only, instead of stress levels.
      Avoid roads show the word "AVOID".</li>
      <li>Its junction markers are orange for a crossing of an LTS 2.5 or 3 road and red for
      LTS 3.5 or higher, or Avoid.</li>
      <li>Above its elevation chart it shows riders per minute and the corker load (how many riders must hold
      cross traffic at the junctions ahead) instead of the stress chart {c("rm_flow_code")}.</li>
    </ul>

</div></details>

  </section>

"""

PLANNED = f"""  <section>
    <h2 id="planned">Half steps</h2><p>Some roads fall between two levels, so they get a half step: 1.5, 2.5, 3.5 or 4.5. A half step counts
    as halfway between its two levels. On the map it gets its own color when you zoom in close.</p>{fig.HALF_STEPS}
    <p>Each road's level is a number, 1 to 5 (5 is Avoid). A half step costs halfway between its two levels,
    in routing and in the stress chart, and 4.5 costs more than that. 4.5 is never treated as Avoid. The idea follows Montgomery County's
    2.5 {c("moco_appd")}; the published LTS scale has no half steps.</p>
    <p>On the map, a half step looks like the level below it until zoom 15. From zoom 15 a paved half step has
    colors of its own over the lower level's pattern: 1.5 a bright mint green, 2.5 a yellow green, 3.5 orange on
    red with a black edge, and 4.5 dark red on red with a black edge. A calm dead end with no bike lane or path
    shows its half step from zoom 16. An unpaved one keeps its level's brown or
    gray. A route, its stress bar and its legend show half steps in the same colors, and a screen reader names
    them, such as "LTS 3.5" (an older saved route's bar shows whole levels only). With High contrast on, whose
    map colors don't rely on red and green, a half step keeps the level below's look with a dash in the next
    level's color (outlined in navy on 2.5 and in white on 4.5), on the route and the bar too.</p>
    
    <div class="table-wrap" tabindex="0" role="region" aria-label="Half steps">
<table>
<caption>Half steps</caption>
<thead><tr><th scope="col">Level</th><th scope="col">Words in the road panel</th></tr></thead>
<tbody>
<tr><th scope="row">1.5</th><td>Probably comfortable for older children</td></tr>
<tr><th scope="row">2.5</th><td>Fine for most confident adults</td></tr>
<tr><th scope="row">3.5</th><td>Stressful even for experienced cyclists</td></tr>
<tr><th scope="row">4.5</th><td>A very high-stress road</td></tr>
</tbody>
</table>
</div>
  
</section>

"""

WHY_DIFFER = f"""  <section>
    <h2 id="why-differ">Why our ratings differ from the studies</h2>
<p>Our levels come from the Level of Traffic Stress (LTS) method {c("mekuria", "furth")} and from studies of where riders choose to
    ride. We differ on purpose in a few places, mostly to steer people toward calmer streets.</p>
<details class="more"><summary>More: Why our ratings differ from the studies</summary>
<div class="more-body">
    <div class="table-wrap" tabindex="0" role="region" aria-label="Where we differ from the studies">
<table>
<caption>Where we differ from the studies</caption>
<thead><tr><th scope="col">Topic</th><th scope="col">The studies</th><th scope="col">RouteMaker</th><th scope="col">Why</th></tr></thead>
<tbody>
<tr><th scope="row">Levels</th><td>LTS 1 to 4 {c("mekuria", "furth")}</td><td>Adds Avoid and half steps</td><td>A legal road nobody should be sent onto needs its own level; half steps follow Montgomery County's 2.5 {c("moco_appd")} (owner's choice)</td></tr>
<tr><th scope="row">Unclear access</th><td>Not covered</td><td>Treated as closed</td><td>Never send a rider where bikes may be banned (owner's choice)</td></tr>
<tr><th scope="row">Busy roads</th><td>Riders in Portland weighed LTS 3 and 4 roads mildly {c("broach")}</td><td>At Everyday a mile of LTS 3 costs 2.9 to 5.8 calm miles [4.7 to 9.3 km], LTS 4 13 to 16</td><td>Most people should be sent on trails and calm streets (owner's choice)</td></tr>
<tr><th scope="row">Paths</th><td>A path felt 16% to 26% shorter {c("broach")}</td><td>A meter of path counts as about 0.55</td><td>A deeper discount, our own figure</td></tr>
<tr><th scope="row">Crossings</th><td>About 0.15 to 0.62 mi each {c("broach", "zimmermann")}</td><td>0.30 for LTS 3, 0.76 for LTS 4, up to 2 for the worst</td><td>Top of the range, and higher for the worst (owner's choice)</td></tr>
<tr><th scope="row">Left versus right</th><td>Alike in Eugene {c("zimmermann")}; a left about 2.5 times a right in Copenhagen {c("skov")}</td><td>A left onto a busy road x1.5, a right x0.1</td><td>Follows Copenhagen, widened for fast traffic</td></tr>
<tr><th scope="row">Refuge island</th><td>One level lower in Oregon {c("odot_apm")}</td><td>Cost x0.75</td><td>A milder credit, so a crossing of a divided LTS 4 road stays red (owner's choice)</td></tr>
<tr><th scope="row">Rush hour</th><td>Peak stress about 1.75 times off-peak, a small sample {c("caviedes")}</td><td>x1.25</td><td>Milder, because the sample is small (owner's choice)</td></tr>
<tr><th scope="row">Night</th><td>Not studied</td><td>x0.5 in cities, x0.85 outside</td><td>Our own judgment</td></tr>
</tbody>
</table>
</div>
    <p>The full list, with a link to each source and the reason for each difference, is in
    <a href="https://github.com/Macrophage87/RouteMaker/blob/v{VERSION}/docs/stress/literature.md">Traffic stress: our sources and where we differ</a> (on GitHub).</p>

</div></details>

  </section>

"""

REPORT = """  <section>
    <h2 id="report">Reporting a wrong rating</h2>
<p>If the map data is wrong, fix it in OpenStreetMap; if the data is right but the rating feels wrong, suggest a change from the road panel.</p>    
    <ul>
      <li><strong>The map data is wrong or missing</strong> (a speed limit, a bike
      lane, the number of lanes): use <strong>Edit in OSM</strong> under More in the road panel
      to fix it in OpenStreetMap. It needs a free OpenStreetMap account. Do not copy
      from Google Street View. The rating follows at a later map data update.</li>
      <li><strong>The data is right but the rating feels wrong</strong>: use
      <strong>Suggest a change</strong> under More in the road panel, signed in or not, or use the Discord link in the beta
      notice (the "Beta" button in the map's corner). Include the page's address (it holds your
      route), the road, and what you expected.</li>
    </ul>
  </section>

"""

SOURCES = f"""  <section>
    <h2 id="sources">Sources</h2>
    <ol class="refs">
{REFS.html()}
</ol>
    <p>Every source, with links and licenses, is on the
    <a href="/about/acknowledgements.html">Acknowledgements</a> page.</p>
  </section>
{next_link("stress")}
"""

BODY = "".join([
    INTRO,
    LEVELS,
    POPULAR,
    RATING,
    WHICH_RATING,
    REVIEW,
    PLACES,
    FORMULA,
    SPECIAL,
    NOT_RATINGS,
    AVOID,
    HAZARDS,
    CORRECTIONS,
    ROUTES,
    JUNCTIONS,
    STRESS_CHART,
    MASS_RIDE,
    PLANNED,
    WHY_DIFFER,
    REPORT,
    SOURCES,
])

# The page's own head and style (frontend/src/lib/stressPage.test.ts holds its layout).
HEAD = (
    """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="description" content="How RouteMaker rates roads for traffic stress, and how the ratings change the routes it plans.">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<title>How traffic stress ratings work - RouteMaker</title>
<style>
  :root {
    --bg: #ffffff; --fg: #1c1917; --muted: #4b5260; --line: #d6d3d1;
    --panel: #f5f5f4; --link: #1d4ed8; --focus: #1d4ed8; --accent: #1d4ed8; --accent-bg: #dbeafe;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #1c1917; --fg: #f5f5f4; --muted: #c4c7ce; --line: #57534e;
      --panel: #292524; --link: #93c5fd; --focus: #93c5fd; --accent: #93c5fd; --accent-bg: #1e3a5f;
    }
    /* Outline the stress colors in light ink so Avoid's black reads on the dark page. */
    :root:not([data-theme="light"]) svg rect[stroke="#1c1917"] { stroke: #d6d3d1; }
    :root:not([data-theme="light"]) svg line.halo { stroke: #d6d3d1; opacity: 0.9; }
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
  body {
    margin: 0; background: var(--bg); color: var(--fg);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
    font-size: 1.0625rem; line-height: 1.6; overflow-wrap: break-word;
  }
  .skip { position: absolute; left: -9999px; top: 0; }
  .skip:focus { left: 1rem; top: 1rem; background: var(--bg); padding: 0.5rem 0.75rem; border: 2px solid var(--focus); z-index: 1; }
  header, main, footer { max-width: 48rem; margin: 0 auto; padding: 0 1rem; }
  header { padding-top: 1.25rem; }
  footer { padding-bottom: 2rem; border-top: 1px solid var(--line); margin-top: 2.5rem; color: var(--muted); font-size: 0.95rem; }
  h1 { font-size: 1.75rem; line-height: 1.25; margin: 0.5rem 0 0.75rem; }
  h2 { font-size: 1.35rem; line-height: 1.3; margin: 2.5rem 0 0.5rem; padding-top: 0.5rem; border-top: 1px solid var(--line); }
  h3 { font-size: 1.1rem; margin: 1.5rem 0 0.4rem; }
  a { color: var(--link); text-underline-offset: 0.15em; }
  a:focus-visible, summary:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
  .back { display: inline-block; margin-bottom: 0.25rem; }
  .lead { font-size: 1.1rem; }
  .note { background: var(--panel); border-left: 4px solid var(--muted); padding: 0.6rem 0.9rem; margin: 1rem 0; }
  .short { background: var(--accent-bg); border-left: 4px solid var(--accent); padding: 0.6rem 0.9rem; margin: 1rem 0; }
  .short > :first-child { margin-top: 0; }
  .short > :last-child { margin-bottom: 0; }
  nav.docs > ul { list-style: none; padding: 0; margin: 0.25rem 0 0.75rem; display: grid; grid-template-columns: repeat(auto-fit, minmax(10.5rem, 1fr)); gap: 0.5rem 1.25rem; }
  nav.docs ul ul { list-style: none; padding: 0; margin: 0.1rem 0 0; }
  nav.docs ul ul li { margin: 0.1rem 0; }
  nav.docs .group { font-size: 0.85rem; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
  .next { margin-top: 2.5rem; padding-top: 1rem; border-top: 1px solid var(--line); font-weight: 600; }
  nav.docs a[aria-current="page"] { font-weight: 700; color: var(--fg); text-decoration: none; }
  nav.toc ul { padding-left: 1.25rem; margin: 0.25rem 0; }
  pre { overflow-x: auto; padding: 0.75rem; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); font-size: 0.9rem; }
  .table-wrap { overflow-x: auto; margin: 0.75rem 0; }
  .table-wrap:focus-visible { outline: 3px solid var(--focus); }
  table { border-collapse: collapse; width: 100%; font-size: 0.97rem; }
  caption { text-align: left; font-weight: 600; padding-bottom: 0.4rem; }
  th, td { border: 1px solid var(--line); padding: 0.4rem 0.5rem; text-align: left; vertical-align: top; }
  thead th { background: var(--panel); }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
  .sw { display: inline-block; width: 1.6em; height: 0.8em; border: 1px solid var(--fg); vertical-align: middle; margin-right: 0.35em; border-radius: 2px; }
  figure { margin: 1.25rem 0; padding: 0.75rem; border: 1px solid var(--line); border-radius: 6px; }
  .fig-scroll { overflow-x: auto; }
  .fig-scroll:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
  figure svg { display: block; width: 100%; height: auto; }
  figcaption { font-size: 0.95rem; color: var(--muted); margin-top: 0.5rem; }
  details { margin: 0.75rem 0; }
  summary { cursor: pointer; font-weight: 600; }
  .cite { white-space: nowrap; }
  ol.refs li { margin-bottom: 0.4rem; }
  .t { fill: var(--fg); font: 13px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .maplbl { fill: #111; stroke: #fff; stroke-width: 6px; stroke-linejoin: round; paint-order: stroke; font: 600 24px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .mapbig { font-size: 28px; font-weight: 700; }
  .mapbar { fill: #111; stroke: #fff; stroke-width: 2px; }
  .ts { fill: var(--muted); font: 11.5px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .tb { fill: var(--fg); font: 600 13px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .tk { fill: #1c1917; font: 600 12.5px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .tw { fill: #ffffff; font: 600 12.5px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .bx { fill: var(--panel); stroke: var(--line); stroke-width: 1.5; }
  .bxa { fill: var(--accent-bg); stroke: var(--accent); stroke-width: 1.5; }
  .ar { stroke: var(--muted); stroke-width: 1.6; fill: none; }
  .ard { stroke: var(--muted); stroke-width: 1.4; fill: none; stroke-dasharray: 5 4; }
  .ah { fill: var(--muted); }
  .grid { stroke: var(--line); stroke-width: 1; }
  .axis { stroke: var(--fg); stroke-width: 1.2; }
  .ln { stroke: var(--accent); stroke-width: 2.5; fill: none; }
  .ln2 { stroke: #c2410c; stroke-width: 2.5; fill: none; stroke-dasharray: 7 4; }
  .fillacc { fill: var(--accent); }
  .fig-narrow { display: none; }
  .fig-narrow .t, .fig-narrow .tb { font-size: 15.5px; }
  .fig-narrow .ts { font-size: 14px; }
  .fig-narrow .tk, .fig-narrow .tw { font-size: 14.5px; }
  @media (max-width: 37.5rem) {
    figure.has-narrow .fig-wide { display: none; }
    figure.has-narrow .fig-narrow { display: block; }
  }
  @media (max-width: 30rem) {
    body { font-size: 1rem; }
    h1 { font-size: 1.5rem; }
    th, td { padding: 0.35rem 0.4rem; }
    figure { padding: 0.25rem; }
    header, main, footer { padding-left: 0.75rem; padding-right: 0.75rem; }
  }
  .lead { font-size: 1.1rem; }
  .note { background: var(--panel); border-left: 4px solid var(--muted); padding: 0.6rem 0.9rem; margin: 1rem 0; }
  .planned { font-weight: 600; }
  nav ul { padding-left: 1.25rem; }
  .levels { list-style: none; padding: 0; margin: 0.5rem 0; }
  .levels li { display: flex; gap: 0.75rem; align-items: flex-start; padding: 0.55rem 0; border-bottom: 1px solid var(--line); }
  .levels svg { flex: 0 0 auto; margin-top: 0.35rem; }
  .levels strong { display: block; }
"""
    + FOLD_CSS
    + GLANCE_CSS
    + """</style>
</head>
<body>
<a class="skip" href="#main">Skip to the content</a>
<header>
  <p><a class="back" href="/">Back to the map</a></p>
  <nav class="docs" aria-label="RouteMaker documentation">
  <ul>
"""
    + nav_items("stress")
    + """
  </ul>
  </nav>
  <h1>How traffic stress ratings work</h1>
</header>
<main id="main">
"""
)

FOOT = f"""</main>
<footer>
  <p>Part of RouteMaker's documentation. It describes version {VERSION}.</p>
  <p><a href="/">Back to the map</a></p>
</footer>
</body>
</html>
"""

html = fold(HEAD + BODY + FOOT)
