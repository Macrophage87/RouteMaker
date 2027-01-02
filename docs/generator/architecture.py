"""Architecture: the app, the router, the weekly map build and the services behind them.
"""

from common import Refs, next_map, page
from figures import architecture as fig

REFS = Refs([
    "rm_repo",
    "valhalla",
    ("geofabrik", "osm"),
    "osmium",
    "usgs_3dep",
    "postgis_mvt",
    "mvt_spec",
    "pmtiles",
    "maplibre",
    "django",
    "procrastinate",
    "caddy",
    "photon",
    "gdal",
    "capacitor",
    "mcp",
    "wcag22",
    "gtfs",
    "gbfs",
    "pogoh_gbfs",
    "indego_gbfs",
    "nws_api",
    "openmeteo",
    "noaa_coops",
    "rfc5869",
    "nist_gcm",
    "webcrypto",
    "rfc3986",
    "age_spec",
    "rfc7748",
    "rfc2104",
    "oidc_core",
    "discord_oauth2",
    "wmata",
    "cabi_gbfs",
    ("md_wzdx", "vdot_wzdx", "wzdx_spec"),
    "mdclosures",
    ("mpd", "alertdc", "nps_alerts"),
    "ddot_projects",
    "purpleline",
    ("zoo_loop", "zoo_hours"),
    "fcpa_alerts",
    "tops",
    ("protrack", "dcwater", "wssc"),
    "rm_closure_agent",
    "rm_ride_seal",
    "rm_routing",
    "rm_scorecard",
])
c = REFS.c


INTRO = f"""
<p class="lead">RouteMaker is a web app on one server. A regular map rebuild turns OpenStreetMap
and agency data into rated roads and routing graphs; the server plans routes on them and adds live data such as
closures, bikeshare and transit. Roads are rated by Level of Traffic Stress (LTS): 1 is calmest, 4 busiest. It is all
open source {c("rm_repo")}.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_ARCH}
<ul>
<li><strong>Front end:</strong> React and MapLibre in the browser, installable as an app, plus a thin
Android shell.</li>
<li><strong>Back end:</strong> Django on PostgreSQL with PostGIS, Valhalla for routing and Photon for place
search, behind one web server.</li>
<li><strong>Data:</strong> a map rebuilt from OpenStreetMap and agency data, weekly when scheduled or by hand;
live feeds read every few minutes.</li>
<li><strong>Privacy:</strong> a plan made in the app is held in memory for 2 minutes, or 5 while it looks for a
calmer route between typed places, and never written to
disk unless you save or share it. Sign-in keeps no password or token. Live ride sharing is end-to-end encrypted
(<a href="#apps">how</a>). More: the <a href="/privacy">privacy page</a>.</li>
</ul>
<p class="find"><strong>Looking for something else?</strong> How roads are rated: <a href="/about/stress.html">Stress ratings</a>. Planning from Claude or another assistant: <a href="/about/assistants.html">AI assistants</a>. Every data source and license: <a href="/about/acknowledgements.html">Acknowledgements</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#runtime">The running system</a></li>
<li><a href="#rebuild">The map rebuild</a></li>
<li><a href="#request">Planning a route</a></li>
<li><a href="#map">Drawing the map</a></li>
<li><a href="#live">Live data</a></li>
<li><a href="#apps">Apps, accounts and AI assistants</a></li>
<li><a href="#quality">Accessibility and testing</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

"""

RUNTIME = f"""<h2 id="runtime">The running system</h2>
<p>RouteMaker runs on one computer. A web server answers your browser, an app server plans
routes, a database holds the map's ratings and your saved routes, and a background worker keeps closures and feeds up
to date.</p>
<figure id="fig-runtime" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 960 400" role="img" aria-labelledby="fig-runtime-t fig-runtime-d" focusable="false" style="min-width:600px">
<title id="fig-runtime-t">The parts of the running system</title>
<desc id="fig-runtime-d">Your browser or the Android app talks only to the web server. It serves the app&#x27;s files, the base map and the contours itself and passes everything else to the app server, Django. The app server asks the Valhalla routers for routes, Photon for place search and the PostGIS database for ratings and saved routes, and reads live data such as bikeshare and transit. A background worker keeps closures and feeds up to date in the database. A map rebuild writes a new database table and new router tiles.</desc>
<defs><marker id="ah-runtime" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="150" width="150" height="70" rx="6"/>
<text class="tb" x="85.0" y="181.5" text-anchor="middle">Your browser</text>
<text class="ts" x="85.0" y="197.5" text-anchor="middle">or the Android app</text>
<rect class="bx" x="220" y="150" width="140" height="70" rx="6"/>
<text class="tb" x="290.0" y="181.5" text-anchor="middle">Web server</text>
<text class="ts" x="290.0" y="197.5" text-anchor="middle">TLS, files</text>
<rect class="bxa" x="420" y="150" width="160" height="70" rx="6"/>
<text class="tb" x="500.0" y="181.5" text-anchor="middle">App server</text>
<text class="ts" x="500.0" y="197.5" text-anchor="middle">Django + Ninja</text>
<rect class="bx" x="420" y="20" width="160" height="60" rx="6"/>
<text class="tb" x="500.0" y="46.5" text-anchor="middle">Static files</text>
<text class="ts" x="500.0" y="62.5" text-anchor="middle">app, base map, contours</text>
<rect class="bx" x="660" y="20" width="190" height="60" rx="6"/>
<text class="tb" x="755.0" y="46.5" text-anchor="middle">Routers: Valhalla</text>
<text class="ts" x="755.0" y="62.5" text-anchor="middle">eight map variants</text>
<rect class="bx" x="660" y="100" width="190" height="50" rx="6"/>
<text class="tb" x="755.0" y="121.5" text-anchor="middle">Place search</text>
<text class="ts" x="755.0" y="137.5" text-anchor="middle">Photon</text>
<rect class="bx" x="660" y="170" width="190" height="60" rx="6"/>
<text class="tb" x="755.0" y="196.5" text-anchor="middle">Database</text>
<text class="ts" x="755.0" y="212.5" text-anchor="middle">PostgreSQL + PostGIS</text>
<rect class="bx" x="660" y="250" width="190" height="60" rx="6"/>
<text class="tb" x="755.0" y="276.5" text-anchor="middle">Background worker</text>
<text class="ts" x="755.0" y="292.5" text-anchor="middle">closures, feeds, backups</text>
<rect class="bx" x="420" y="280" width="160" height="60" rx="6"/>
<text class="tb" x="500.0" y="306.5" text-anchor="middle">Live data</text>
<text class="ts" x="500.0" y="322.5" text-anchor="middle">bikeshare, transit, alerts</text>
<rect class="bx" x="660" y="330" width="190" height="60" rx="6"/>
<text class="tb" x="755.0" y="356.5" text-anchor="middle">Map rebuild</text>
<text class="ts" x="755.0" y="372.5" text-anchor="middle">weekly, or by hand</text>
<path class="ar" d="M162,185 L218,185" marker-end="url(#ah-runtime)"/>
<path class="ar" d="M362,185 L418,185" marker-end="url(#ah-runtime)"/>
<path class="ar" d="M290,148 L290,50 L418,50" marker-end="url(#ah-runtime)"/>
<path class="ar" d="M582,165 L620,165 L620,50 L658,50" marker-end="url(#ah-runtime)"/>
<path class="ar" d="M582,175 L658,125" marker-end="url(#ah-runtime)"/>
<path class="ar" d="M582,195 L658,200" marker-end="url(#ah-runtime)"/>
<path class="ar" d="M500,222 L500,278" marker-end="url(#ah-runtime)"/>
<path class="ar" d="M755,248 L755,232" marker-end="url(#ah-runtime)"/>
<path class="ard" d="M852,360 L890,360 L890,50 L852,50" marker-end="url(#ah-runtime)"/>
<path class="ard" d="M890,200 L852,200" marker-end="url(#ah-runtime)"/>
<text class="ts" x="898" y="280" text-anchor="start">new map</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 694" role="img" aria-labelledby="fig-runtime-n-t fig-runtime-n-d" focusable="false">
<title id="fig-runtime-n-t">The parts of the running system</title>
<desc id="fig-runtime-n-d">Your browser or the Android app talks only to the web server. It serves the app&#x27;s files, the base map and the contours itself and passes everything else to the app server, Django. The app server asks the Valhalla routers for routes, Photon for place search and the PostGIS database for ratings and saved routes, and reads live data such as bikeshare and transit. A background worker keeps closures and feeds up to date in the database. A map rebuild writes a new database table and new router tiles.</desc>
<defs><marker id="ah-runtime-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="10" y="8" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="30.5" text-anchor="middle">Your browser</text>
<text class="ts" x="160.0" y="50.5" text-anchor="middle">or the Android app</text>
<path class="ar" d="M80,62 L80,86" marker-end="url(#ah-runtime-n)"/>
<rect class="bx" x="10" y="90" width="140" height="74" rx="6"/>
<text class="tb" x="80.0" y="112.5" text-anchor="middle">Web server</text>
<text class="ts" x="80.0" y="132.5" text-anchor="middle">TLS and</text>
<text class="ts" x="80.0" y="152.5" text-anchor="middle">files</text>
<rect class="bx" x="170" y="90" width="140" height="74" rx="6"/>
<text class="tb" x="240.0" y="112.5" text-anchor="middle">Static files</text>
<text class="ts" x="240.0" y="132.5" text-anchor="middle">app, base map,</text>
<text class="ts" x="240.0" y="152.5" text-anchor="middle">contours</text>
<path class="ar" d="M150,127 L168,127" marker-end="url(#ah-runtime-n)"/>
<path class="ar" d="M80,164 L80,188" marker-end="url(#ah-runtime-n)"/>
<rect class="bxa" x="10" y="192" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="214.5" text-anchor="middle">App server</text>
<text class="ts" x="160.0" y="234.5" text-anchor="middle">Django + Ninja</text>
<rect class="bx" x="40" y="266" width="250" height="54" rx="6"/>
<text class="tb" x="165.0" y="288.5" text-anchor="middle">Routers: Valhalla</text>
<text class="ts" x="165.0" y="308.5" text-anchor="middle">eight map variants</text>
<path class="ar" d="M22,293 L38,293" marker-end="url(#ah-runtime-n)"/>
<rect class="bx" x="40" y="332" width="250" height="54" rx="6"/>
<text class="tb" x="165.0" y="354.5" text-anchor="middle">Place search</text>
<text class="ts" x="165.0" y="374.5" text-anchor="middle">Photon</text>
<path class="ar" d="M22,359 L38,359" marker-end="url(#ah-runtime-n)"/>
<rect class="bx" x="40" y="398" width="250" height="54" rx="6"/>
<text class="tb" x="165.0" y="420.5" text-anchor="middle">Live data</text>
<text class="ts" x="165.0" y="440.5" text-anchor="middle">bikeshare, transit, alerts</text>
<path class="ar" d="M22,425 L38,425" marker-end="url(#ah-runtime-n)"/>
<rect class="bx" x="40" y="464" width="250" height="54" rx="6"/>
<text class="tb" x="165.0" y="486.5" text-anchor="middle">Database</text>
<text class="ts" x="165.0" y="506.5" text-anchor="middle">PostgreSQL + PostGIS</text>
<path class="ar" d="M22,491 L38,491" marker-end="url(#ah-runtime-n)"/>
<path class="ar" d="M22,246 L22,491"/>
<rect class="bx" x="40" y="544" width="250" height="54" rx="6"/>
<text class="tb" x="165.0" y="566.5" text-anchor="middle">Background worker</text>
<text class="ts" x="165.0" y="586.5" text-anchor="middle">closures, feeds, backups</text>
<path class="ar" d="M165,544 L165,520" marker-end="url(#ah-runtime-n)"/>
<rect class="bx" x="40" y="632" width="250" height="54" rx="6"/>
<text class="tb" x="165.0" y="654.5" text-anchor="middle">Map rebuild</text>
<text class="ts" x="165.0" y="674.5" text-anchor="middle">weekly, or by hand</text>
<path class="ard" d="M290,659 L306,659 L306,293 L292,293" marker-end="url(#ah-runtime-n)"/>
<path class="ard" d="M306,491 L292,491" marker-end="url(#ah-runtime-n)"/>
<text class="ts" x="298" y="622" text-anchor="end">new map</text>
</svg>
</div>
<figcaption>Everything runs as Docker containers on one machine. Only the web server is reachable from the internet. {c("rm_repo")}</figcaption>
</figure><ul>
<li><strong>Web server:</strong> Caddy {c("caddy")} (2.10) in the standard setup (the beta uses nginx). It handles encryption (TLS),
serves the app's files and the map archives, and passes everything else to the app server. It sends a strict
content security policy, and no page may be framed by another site except a shared route's embedded map
(<a href="#apps">Sharing</a>).</li>
<li><strong>App server:</strong> Django and Django Ninja {c("django")} under gunicorn: 7 worker processes unless set
(our default), each request ended at 100 seconds. It holds the planning API, accounts, saved and shared routes, and
the stress tiles.</li>
<li><strong>Routers:</strong> Valhalla 3.9.1 {c("valhalla")}, one process per graph (table below). Each graph is about
2.2 GB on disk.</li>
<li><strong>Database:</strong> PostgreSQL 16 with PostGIS 3.4 {c("postgis_mvt")}: every rated road segment, accounts,
saved routes, closures and the job queue.</li>
<li><strong>Background worker:</strong> Procrastinate {c("procrastinate")}, a job queue kept in the same database, for
closures, feeds, alerts on saved routes, nightly re-rating and backups (4 jobs at once; the rebuild has a worker of its own, one job
at a time).</li>
<li><strong>Place search:</strong> a self-hosted Photon {c("photon")} (2.4.0) index of the region, so searches never
leave the server.</li>
</ul>
<div class="table-wrap" tabindex="0" role="region" aria-label="The eight router graphs">
<table>
<caption>The eight router graphs (LTS: Level of Traffic Stress)</caption>
<thead><tr><th scope="col">Graph</th><th scope="col">What is different</th><th scope="col">Used by</th></tr></thead>
<tbody>
<tr><th scope="row">Standard</th><td>Every legal way, with stress written in</td><td>Most ride types</td></tr>
<tr><th scope="row">Roads only</th><td>No trails or paths</td><td>Mass Ride; Keep to roads, not trails</td></tr>
<tr><th scope="row">E-bike</th><td>Leaves out ways closed to e-bikes</td><td>E-bike; Cargo and Own Bike + transit with assist; share e-bikes</td></tr>
<tr><th scope="row">Weekend</th><td>Roads closed to cars at weekends count as paths</td><td>Weekend rides on the standard graph; weekend Gravel, Mountain Goat, Mountain Bike, Easy MTB trails and e-bike rides near a road closed to cars at weekends are planned on it too, and the better route is kept</td></tr>
<tr><th scope="row">Off-road</th><td>Unpaved roads and trails open</td><td>Gravel, Mountain Goat; Everyday and similar ride types when a point is on a dirt trail; Everyday and the other bikes of your own with Surface's Easy MTB trails</td></tr>
<tr><th scope="row">Mountain bike</th><td>Rated mountain-bike trails open by level</td><td>Mountain Bike; Surface's MTB trails up to Level 2, 3 or 4 on the other bikes of your own</td></tr>
<tr><th scope="row">Paved</th><td>Gravel, fine gravel and compacted priced as gravel; winding trails priced as an LTS 3 street</td><td>Road Bike</td></tr>
<tr><th scope="row">Paved weekend</th><td>The paved graph, with roads closed to cars at weekends counted as paths</td><td>Road Bike at the weekend; while it is down, the paved graph</td></tr>
</tbody>
</table>
</div>

"""

REBUILD = f"""<h2 id="rebuild">The map rebuild</h2>
<p>The map is rebuilt from a fresh copy of OpenStreetMap: every road is rated again and new routing maps are made. A
person checks what changed before the new map goes live, and the one before it is kept in case it must be put
back.</p>
<figure id="fig-rebuild" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 900 310" role="img" aria-labelledby="fig-rebuild-t fig-rebuild-d" focusable="false" style="min-width:600px">
<title id="fig-rebuild-t">The map rebuild</title>
<desc id="fig-rebuild-d">Nine stages in order. 1 Fetch OpenStreetMap for DC, Maryland, Delaware, Virginia, West Virginia, Pennsylvania, New Jersey, New York, the New England states and Florida. 2 Load reference data: traffic counts and agency ratings. 3 Elevation from USGS 3DEP. 4 Estimate every road from traffic counts and the LTS tables. 5 Apply the raters&#x27; levels, which win. 6 Tag the stress levels into the map data. 7 Write and check road segments. 8 Build tiles for eight Valhalla graphs. 9 Swap the new map live, keeping the old one. A change report by county is checked before the swap.</desc>
<defs><marker id="ah-rebuild" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="10" width="240" height="58" rx="6"/>
<text class="tb" x="130.0" y="35.5" text-anchor="middle">1. Fetch</text>
<text class="ts" x="130.0" y="51.5" text-anchor="middle">OpenStreetMap, state by state</text>
<path class="ar" d="M250,39 L308,39" marker-end="url(#ah-rebuild)"/>
<rect class="bx" x="310" y="10" width="240" height="58" rx="6"/>
<text class="tb" x="430.0" y="35.5" text-anchor="middle">2. Reference</text>
<text class="ts" x="430.0" y="51.5" text-anchor="middle">counts, agency ratings</text>
<path class="ar" d="M550,39 L608,39" marker-end="url(#ah-rebuild)"/>
<rect class="bx" x="610" y="10" width="240" height="58" rx="6"/>
<text class="tb" x="730.0" y="35.5" text-anchor="middle">3. Elevation</text>
<text class="ts" x="730.0" y="51.5" text-anchor="middle">USGS 3DEP heights</text>
<path class="ar" d="M730,68 L730,84 L130,84 L130,98" marker-end="url(#ah-rebuild)"/>
<rect class="bxa" x="10" y="100" width="240" height="58" rx="6"/>
<text class="tb" x="130.0" y="125.5" text-anchor="middle">4. Estimate</text>
<text class="ts" x="130.0" y="141.5" text-anchor="middle">counts, LTS tables</text>
<path class="ar" d="M250,129 L308,129" marker-end="url(#ah-rebuild)"/>
<rect class="bx" x="310" y="100" width="240" height="58" rx="6"/>
<text class="tb" x="430.0" y="125.5" text-anchor="middle">5. Raters&#x27; levels</text>
<text class="ts" x="430.0" y="141.5" text-anchor="middle">all the data, rider input</text>
<path class="ar" d="M550,129 L608,129" marker-end="url(#ah-rebuild)"/>
<rect class="bx" x="610" y="100" width="240" height="58" rx="6"/>
<text class="tb" x="730.0" y="125.5" text-anchor="middle">6. Tag</text>
<text class="ts" x="730.0" y="141.5" text-anchor="middle">stress into the map</text>
<path class="ar" d="M730,158 L730,174 L130,174 L130,188" marker-end="url(#ah-rebuild)"/>
<rect class="bx" x="10" y="190" width="240" height="58" rx="6"/>
<text class="tb" x="130.0" y="215.5" text-anchor="middle">7. Segments</text>
<text class="ts" x="130.0" y="231.5" text-anchor="middle">write and check</text>
<path class="ar" d="M250,219 L308,219" marker-end="url(#ah-rebuild)"/>
<rect class="bx" x="310" y="190" width="240" height="58" rx="6"/>
<text class="tb" x="430.0" y="215.5" text-anchor="middle">8. Router tiles</text>
<text class="ts" x="430.0" y="231.5" text-anchor="middle">eight Valhalla graphs</text>
<path class="ar" d="M550,219 L608,219" marker-end="url(#ah-rebuild)"/>
<rect class="bxa" x="610" y="190" width="240" height="58" rx="6"/>
<text class="tb" x="730.0" y="215.5" text-anchor="middle">9. Swap</text>
<text class="ts" x="730.0" y="231.5" text-anchor="middle">go live, keep the old</text>
<text class="ts" x="450" y="296" text-anchor="middle">A change report by county is checked before the swap; the previous map is kept for rollback.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 664" role="img" aria-labelledby="fig-rebuild-n-t fig-rebuild-n-d" focusable="false">
<title id="fig-rebuild-n-t">The map rebuild</title>
<desc id="fig-rebuild-n-d">Nine stages in order. 1 Fetch OpenStreetMap for DC, Maryland, Delaware, Virginia, West Virginia, Pennsylvania, New Jersey, New York, the New England states and Florida. 2 Load reference data: traffic counts and agency ratings. 3 Elevation from USGS 3DEP. 4 Estimate every road from traffic counts and the LTS tables. 5 Apply the raters&#x27; levels, which win. 6 Tag the stress levels into the map data. 7 Write and check road segments. 8 Build tiles for eight Valhalla graphs. 9 Swap the new map live, keeping the old one. A change report by county is checked before the swap.</desc>
<defs><marker id="ah-rebuild-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="8" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="28.5" text-anchor="middle">1. Fetch</text>
<text class="ts" x="160.0" y="48.5" text-anchor="middle">OpenStreetMap, state by state</text>
<path class="ar" d="M160,58 L160,72" marker-end="url(#ah-rebuild-n)"/>
<rect class="bx" x="10" y="74" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="94.5" text-anchor="middle">2. Reference</text>
<text class="ts" x="160.0" y="114.5" text-anchor="middle">counts, agency ratings</text>
<path class="ar" d="M160,124 L160,138" marker-end="url(#ah-rebuild-n)"/>
<rect class="bx" x="10" y="140" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="160.5" text-anchor="middle">3. Elevation</text>
<text class="ts" x="160.0" y="180.5" text-anchor="middle">USGS 3DEP heights</text>
<path class="ar" d="M160,190 L160,204" marker-end="url(#ah-rebuild-n)"/>
<rect class="bxa" x="10" y="206" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="226.5" text-anchor="middle">4. Estimate</text>
<text class="ts" x="160.0" y="246.5" text-anchor="middle">counts, LTS tables</text>
<path class="ar" d="M160,256 L160,270" marker-end="url(#ah-rebuild-n)"/>
<rect class="bx" x="10" y="272" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="292.5" text-anchor="middle">5. Raters&#x27; levels</text>
<text class="ts" x="160.0" y="312.5" text-anchor="middle">all the data, rider input</text>
<path class="ar" d="M160,322 L160,336" marker-end="url(#ah-rebuild-n)"/>
<rect class="bx" x="10" y="338" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="358.5" text-anchor="middle">6. Tag</text>
<text class="ts" x="160.0" y="378.5" text-anchor="middle">stress into the map</text>
<path class="ar" d="M160,388 L160,402" marker-end="url(#ah-rebuild-n)"/>
<rect class="bx" x="10" y="404" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="424.5" text-anchor="middle">7. Segments</text>
<text class="ts" x="160.0" y="444.5" text-anchor="middle">write and check</text>
<path class="ar" d="M160,454 L160,468" marker-end="url(#ah-rebuild-n)"/>
<rect class="bx" x="10" y="470" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="490.5" text-anchor="middle">8. Router tiles</text>
<text class="ts" x="160.0" y="510.5" text-anchor="middle">eight Valhalla graphs</text>
<path class="ar" d="M160,520 L160,534" marker-end="url(#ah-rebuild-n)"/>
<rect class="bxa" x="10" y="536" width="300" height="50" rx="6"/>
<text class="tb" x="160.0" y="556.5" text-anchor="middle">9. Swap</text>
<text class="ts" x="160.0" y="576.5" text-anchor="middle">go live, keep the old</text>
<text class="ts" x="160" y="616" text-anchor="middle">A change report by county is checked</text>
<text class="ts" x="160" y="635" text-anchor="middle">before the swap; the previous map is</text>
<text class="ts" x="160" y="654" text-anchor="middle">kept for rollback.</text>
</svg>
</div>
<figcaption>The rebuild runs weekly when scheduled, or by hand, for example on a rented cloud machine {c("rm_repo", "valhalla", "geofabrik", "osmium", "usgs_3dep")}.</figcaption>
</figure><p>The rebuild downloads OpenStreetMap extracts {c("geofabrik")}, merges and clips them to the coverage
area with Osmium {c("osmium")}, and converts USGS elevation {c("usgs_3dep")} into the height files Valhalla
reads. It then rates every road (see <a href="/about/stress.html#which-rating">Which rating
wins</a>), writes the levels into the map data with a Lua script that Valhalla's graph builder runs, and
builds each router graph.{next_map("0.56.0", " From the next map update, most streets and side paths no rater has read take our trained model's estimate.", " Most streets and side paths no rater has read take our trained model's estimate.")}</p>
<ul>
<li><strong>When.</strong> Scheduled, it runs each Tuesday at 08:00 UTC (our default). The schedule can be paused
and the rebuild run by hand instead, for example on a rented cloud machine, with the finished map copied in. While
RouteMaker is under active development the schedule is paused and the map is rebuilt by hand; the map in service
was built on January 1, 2027.</li>
<li><strong>On a rented cloud machine.</strong> The server sends the machine a copy of the map's database (no
accounts, and no names on the ratings) and its inputs, in parts, each file checked by its SHA-256. If the connection drops or the
computer sending them restarts, sending again carries on from the last part, and the machine starts only once
everything has arrived. The machine stops itself when idle: 45 minutes with no job since it started, or 30
minutes after its job ended (our defaults, unmeasured).</li>
<li><strong>Setting.</strong> When asked, the rebuild counts the people, homes and jobs near each road (the
Setting line) from U.S. Census blocks and jobs files, for every area it builds, from its own fresh copy of
OpenStreetMap. If that fails, the map is built with the setting file already installed.</li>
<li><strong>Memory.</strong> The rebuild's parallel steps read packed copies of the road data instead of each
copying it. On test data shaped like the rebuild's, two steps' extra memory fell from about 1.4 to 0.3 GB and from
2.3 to 0.35 KB a road; the map made is the same. On full builds, the stages that make the map peaked at about
23 GB on December 23, 2026, against about 28 GB on December 18.</li>
<li><strong>Ratings changed meanwhile.</strong> Before a map built on the rented machine goes live, a fingerprint
of every approved rating, hashed row by row and then in blocks of 10,000, is compared with the one taken when the
inputs were sent, so a rating changed at home in between is not lost.</li>
<li><strong>Checks that stop it.</strong> Before the swap, automatic checks fail the build if a reference busy
street no longer rates LTS 4, if roads closed to the public (military, secured, works) open, if the router tiles
cannot be read back, or if a rating rule is broken on more than a few roads. A few are put right by the same rule
and listed in the build's report. Then a report of every rating that changed, totaled by county,
is read by a person; that report has no automatic threshold.</li>
<li><strong>Rollback.</strong> Two full map sets are kept: the live one and the one before it (our default), so a
bad build can be put back.</li>
</ul>
{fig.TIME}
<p>The base map, contour lines and place search index are refreshed on their own, less often; transit
timetables, every three days. Contours are drawn every 20 to 1,000 ft [6 to 305 m], by zoom (our default), from USGS 1/3 arc-second
elevation with GDAL {c("gdal")}.</p>

"""

REQUEST = f"""<h2 id="request">Planning a route</h2>
<p>When you ask for a route, the server asks the router for a path, looks up how stressful
each road on it is, and, for a calm ride, tries again around the worst parts. The server holds the answer in memory for
a couple of minutes, and the page for up to half an hour, so Undo is instant.</p>
{fig.REQUEST}<p>Each request has a time budget, a rate limit and a cap on plans in flight, so one busy rider cannot slow
everyone else {c("rm_routing")}.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Planning limits">
<table>
<caption>Planning limits</caption>
<thead><tr><th scope="col">Limit</th><th scope="col">Value</th><th scope="col">Source of the number</th></tr></thead>
<tbody>
<tr><th scope="row">Points in a route</th><td>2 to 200 (Best order up to 25)</td><td>Our default: a guard against
abuse; what binds a rider is the span below</td></tr>
<tr><th scope="row">Span</th><td>124 mi [200 km] of straight lines between points; over 93 mi [150 km] asks to
confirm when signed out</td><td>Our default</td></tr>
<tr><th scope="row">Plan budget</th><td>40 s; 50 s past 93 mi [150 km] or for a calm ride searched leg by leg; 90 s for Trailmaxxing at the top of the
traffic slider past 93 mi. A route already found gets up to 15 s more to be rated, never past 90 s in all</td><td>40 s our default; 50 s
owner's choice; 90 s and the 15 s more our defaults, unmeasured</td></tr>
<tr><th scope="row">One router call</th><td>35 s at most (45 s on a long ride)</td><td>Measured: a loaded host's
longest calls took 21 to 44 s</td></tr>
<tr><th scope="row">Server's hard stop</th><td>100 s (gunicorn), ten seconds past the longest budget</td><td>Our
default</td></tr>
<tr><th scope="row">Calm search</th><td>Up to five rounds; on a trip in one piece up to 37 mi [60 km]; leg by leg
past 19 mi [30 km] only for Trailmaxxing at the top of the slider</td><td>Our default</td></tr>
<tr><th scope="row">Plans</th><td>60 a minute per account, or per address when signed out; a request of more than 25 points counts as one plan per 25;
one long ride at a time on the whole server</td><td>Our default</td></tr>
<tr><th scope="row">App's wait</th><td>105 s for a plan, then "The request did not get through. Check your
connection and try again.", or, with a fallback map on the phone, Go and Ride plan on it after about 8 s with no answer (20 s
where the server is up but does not plan); 20 s for a Detour, the dock list and search during a ride</td><td>Our default</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>Later look.</strong> If the calm search runs out of time or skips a long trip, and on every trip
over about 19 mi [30 km] in straight lines (not a loop, and not on Direct), the route shows at once and the search goes on when the planner is
free; a calmer route found is offered with one button. On such a long trip it first tries up to three calm
corridors, such as long trails, across the trip's middle, and stops while others are planning. Plan lists up to two
other corridors that work to choose from.</li>
<li><strong>Long trips wait their turn.</strong> When every planner is busy, a trip over about 19 mi [30 km] is
told to wait ("Busy; long trips wait their turn.") and the app asks again every 5 seconds, for up to 3 minutes;
after 90 seconds it is planned however busy the server is (our defaults, unmeasured). A plan in Go and a re-plan
during a ride never wait. An idle server plans long trips at once.</li>
<li><strong>What is kept, and where.</strong> A plan's answer is held in memory for 2 minutes (5 for the
 later look when every point is a searched or picked place, not your location or Home), so asking again (opening
 it again) is answered at once. The page itself keeps its last five routes for up to 30 minutes (our defaults,
 unmeasured) in its own memory, gone when it closes, so Undo and Redo show theirs at once; each one shown again is
 checked for closures since. Bikeshare, transit, Walk and Run answers are not kept at all. The workers
 share these answers through a small memory-only cache (48 MB); if it is down, the route is planned again. The
 router's own answers are kept there too: 30 minutes (our default, unmeasured) where every point was typed or
 picked and none is near your location or Home, else 2. Nothing of a plan is written to disk unless you save or share it.</li>
<li><strong>Reading the stress.</strong> The app server matches the router's line to road ids (Valhalla's
trace_attributes {c("valhalla")}) and reads each road's level from the database. A part it cannot match is said under the
route ("... not rated: its traffic stress could not be read").</li>
<li><strong>Cancel.</strong> When you change a plan in Go while its full plan is still being worked out, the app
cancels that plan (<code>/api/route/cancel</code>): the server stops it at its next call to the router.</li>
</ul>

"""

MAP = f"""<h2 id="map">Drawing the map</h2>
<p>The map is drawn in your browser in layers: a base map, contour lines, roads colored by
stress, live closures and docks, and your route on top.</p>
<figure id="fig-layers" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 720 280" role="img" aria-labelledby="fig-layers-t fig-layers-d" focusable="false" style="min-width:518px">
<title id="fig-layers-t">How the map is layered</title>
<desc id="fig-layers-d">Five layers, bottom to top: the Protomaps base map, contour lines from USGS heights, traffic stress lines as vector tiles from PostGIS, live closures, docks, water and stations from the app server, and your route and its cues drawn by the app.</desc>
<defs><marker id="ah-layers" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="40" y="12" width="520" height="44" rx="6"/>
<text class="tb" x="300.0" y="30.5" text-anchor="middle">Your route and its cues</text>
<text class="ts" x="300.0" y="46.5" text-anchor="middle">drawn by the app</text>
<rect class="bx" x="60" y="64" width="520" height="44" rx="6"/>
<text class="tb" x="320.0" y="82.5" text-anchor="middle">Closures, docks, water, stations</text>
<text class="ts" x="320.0" y="98.5" text-anchor="middle">from the app server, live</text>
<rect class="bxa" x="80" y="116" width="520" height="44" rx="6"/>
<text class="tb" x="340.0" y="134.5" text-anchor="middle">Traffic stress lines</text>
<text class="ts" x="340.0" y="150.5" text-anchor="middle">vector tiles from PostGIS, cached</text>
<rect class="bx" x="100" y="168" width="520" height="44" rx="6"/>
<text class="tb" x="360.0" y="186.5" text-anchor="middle">Contour lines</text>
<text class="ts" x="360.0" y="202.5" text-anchor="middle">PMTiles archive from USGS heights</text>
<rect class="bx" x="120" y="220" width="520" height="44" rx="6"/>
<text class="tb" x="380.0" y="238.5" text-anchor="middle">Base map</text>
<text class="ts" x="380.0" y="254.5" text-anchor="middle">Protomaps PMTiles archive</text>
<text class="tb" x="640" y="40" text-anchor="start">Top</text>
<text class="tb" x="640" y="250" text-anchor="start">Bottom</text>
<path class="ar" d="M652,230 L652,60" marker-end="url(#ah-layers)"/>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 360" role="img" aria-labelledby="fig-layers-n-t fig-layers-n-d" focusable="false">
<title id="fig-layers-n-t">How the map is layered</title>
<desc id="fig-layers-n-d">Five layers, bottom to top: the Protomaps base map, contour lines from USGS heights, traffic stress lines as vector tiles from PostGIS, live closures, docks, water and stations from the app server, and your route and its cues drawn by the app.</desc>
<defs><marker id="ah-layers-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="310" y="18" text-anchor="end">Top</text>
<rect class="bxa" x="10" y="28" width="270" height="50" rx="6"/>
<text class="tb" x="145.0" y="48.5" text-anchor="middle">Your route and its cues</text>
<text class="ts" x="145.0" y="68.5" text-anchor="middle">drawn by the app</text>
<rect class="bx" x="10" y="86" width="270" height="70" rx="6"/>
<text class="tb" x="145.0" y="106.5" text-anchor="middle">Closures, docks,</text>
<text class="tb" x="145.0" y="126.5" text-anchor="middle">water, stations</text>
<text class="ts" x="145.0" y="146.5" text-anchor="middle">from the app server, live</text>
<rect class="bxa" x="10" y="164" width="270" height="50" rx="6"/>
<text class="tb" x="145.0" y="184.5" text-anchor="middle">Traffic stress lines</text>
<text class="ts" x="145.0" y="204.5" text-anchor="middle">vector tiles from PostGIS, cached</text>
<rect class="bx" x="10" y="222" width="270" height="50" rx="6"/>
<text class="tb" x="145.0" y="242.5" text-anchor="middle">Contour lines</text>
<text class="ts" x="145.0" y="262.5" text-anchor="middle">PMTiles archive from USGS heights</text>
<rect class="bx" x="10" y="280" width="270" height="50" rx="6"/>
<text class="tb" x="145.0" y="300.5" text-anchor="middle">Base map</text>
<text class="ts" x="145.0" y="320.5" text-anchor="middle">Protomaps PMTiles archive</text>
<path class="ar" d="M298,330 L298,30" marker-end="url(#ah-layers-n)"/>
<text class="tb" x="310" y="350" text-anchor="end">Bottom</text>
</svg>
</div>
<figcaption>MapLibre draws every layer in the browser {c("maplibre")}. The base map and contours are single files read a piece at a time with range requests {c("pmtiles")}; the stress lines are vector tiles {c("mvt_spec")} made by PostGIS {c("postgis_mvt")} and cached. Each
stress tile also holds a second layer of the long trails' names, one joined and smoothed line per name, so a name
has room to fit along it.</figcaption>
</figure>
<details class="more"><summary>More: Drawing the map</summary>
<div class="more-body">

<ul>
<li><strong>Stress tiles</strong> are Mapbox Vector Tiles {c("mvt_spec")}, drawn by PostGIS's ST_AsMVT
{c("postgis_mvt")} for zooms 2 to 16. Zooms 2 to 6 hold only the national bike routes. Zooms 7 to 11 hold the long traffic-free trails, the
busiest bike corridors, long calm roads and mountain-bike trails; from 12 every road is drawn, except short bits that join nothing until zoom 14,
merged one feature per class; from 14 one feature per segment (our defaults). The map asks for nothing past zoom
14 and draws 15 and 16 from it.</li>
<li><strong>Caching.</strong> A tile's ETag is the live road table's identity, which a rebuild replaces, so a
browser that has a tile gets "not modified" until the map is rebuilt or a road
is re-rated. Every tile from zoom 2 to 14 over the region is drawn
ahead after each new map and kept in the database; tiles past 14, asked for only by other clients, are drawn on
request and kept up to 256 MB, oldest out first (our default).</li>
<li><strong>Trail names.</strong> Each stress tile holds a second layer of the long trails' names, one joined and
smoothed line per name, so a name has room to fit along it.</li>
<li><strong>Base map and contours</strong> are single PMTiles archives {c("pmtiles")} read a piece at a time with HTTP range
requests, served by the web server.</li>
</ul>

</div></details>

"""

LIVE = f"""<h2 id="live">Live data</h2>
<p>Closures, bikeshare docks, transit and park alerts are read by the server, from every 20 seconds to every 6 hours, and cached, so your browser talks only to RouteMaker.</p>
{fig.LIVE_FLOW}<div class="table-wrap" tabindex="0" role="region" aria-label="Live data and how often it is read">
<table>
<caption>Live data and how often it is read</caption>
<thead><tr><th scope="col">Feed</th><th scope="col">Read</th><th scope="col">Used for</th></tr></thead>
<tbody>
<tr><th scope="row">Capital Bikeshare (GBFS) {c("cabi_gbfs", "gbfs")}</th><td>About every minute</td><td>Docks, bikes and e-bikes available</td></tr>
<tr><th scope="row">POGOH, Pittsburgh (GBFS) {c("pogoh_gbfs")}</th><td>About every minute, when used</td><td>Docks, bikes and e-bikes</td></tr>
<tr><th scope="row">Indego, Philadelphia (GBFS) {c("indego_gbfs")}</th><td>About every minute, when used</td><td>Docks, bikes and e-bikes</td></tr>
<tr><th scope="row">Citi Bike, New York; Bluebikes, Boston; Reddy, Buffalo; Wolf Ride, Stony Brook (GBFS)</th><td>About every minute, when used</td><td>Docks, bikes and e-bikes</td></tr>
<tr><th scope="row">WMATA {c("wmata", "gtfs")}</th><td>Every 20 to 45 seconds, when asked</td><td>Live departures in transit plans and in checks of a trip being ridden; next trains and buses, incidents, elevator outages</td></tr>
<tr><th scope="row">Transit agencies' live arrivals (GTFS-realtime, or the agency's own) {c("gtfs")}</th><td>At most every 30 seconds, only while a stop's card is open or a ride is on a train trip</td><td>Next arrivals on a stop's or station's card; which train a rider is waiting for or on</td></tr>
<tr><th scope="row">Maryland, Virginia and Delaware work zones (WZDx) {c("md_wzdx")}</th><td>Every 5 minutes</td><td>Closures and lane closures</td></tr>
<tr><th scope="row">Maryland Road Closure Reporter {c("mdclosures")}</th><td>Every 15 minutes</td><td>Closures posted by Maryland's counties and towns</td></tr>
<tr><th scope="row">Montgomery County DOT road closures</th><td>Every 15 minutes</td><td>Closures on Montgomery County's roads, which it does not post to the state's Reporter</td></tr>
<tr><th scope="row">Metropolitan Police Department (MPD) {c("mpd")}</th><td>Every 15 minutes, and hourly by the scheduled agent</td><td>Closures in the District</td></tr>
<tr><th scope="row">AlertDC {c("mpd")}</th><td>Every minute, read again only when the page changed (and at least every 15 minutes)</td><td>Closures in the District, police activity and crashes included</td></tr>
<tr><th scope="row">DDOT project advisories {c("ddot_projects")}</th><td>By hand: each week a script lists new advisories, a reviewer reads each one, and its closures ship in the next release</td><td>Closures on DDOT's big projects</td></tr>
<tr><th scope="row">Purple Line construction updates {c("purpleline")}</th><td>By hand: a reviewer reads each update and notice, and its closures ship in the next release</td><td>Closures for Purple Line construction</td></tr>
<tr><th scope="row">Posted trail hours {c("zoo_loop")}</th><td>By hand: a reviewer reads each trail's page again every six months, and changes ship in the next release</td><td>Trails closed outside their hours, such as the Zoo Loop Trail</td></tr>
<tr><th scope="row">Fairfax County Park Authority park alerts {c("fcpa_alerts")}</th><td>Every hour, by the scheduled agent in the next row</td><td>Trail and bridge closures in Fairfax County's parks</td></tr>
<tr><th scope="row">About 110 park, trail, city and county alert pages {c("rm_closure_agent")}</th><td>Every
hour, day and night, a scheduled agent reads every item and closes on the live site the stretches it can place, a
day at a time, extended while the alert stays and ended when it goes; what it cannot place is posted to the
project's Discord for a person to check. It also reads closure notices the site's owner posts or forwards there, and the
pages they link to. A page
is read only while its area is served.</td><td>Trail and park closures, from NOVA Parks, the C&amp;O Canal and
Montgomery Parks to the Great Allegheny Passage and Southwest Florida's parks</td></tr>
<tr><th scope="row">DC plow routes (DPW) and block conditions (DDOT)</th><td>Every 10 minutes, only when
a plan for ice asks; between storms only the storm list</td><td>Descents on plowed DC streets count as
clear</td></tr>
<tr><th scope="row">DDOT TOPS permits {c("tops")}</th><td>Every hour</td><td>Plan's Potential closures layer only</td></tr>
<tr><th scope="row">DDOT ProTrack+ capital projects {c("protrack")}</th><td>Every 6 hours</td><td>Plan's Potential closures layer only</td></tr>
<tr><th scope="row">DC Water active work zones {c("protrack")}</th><td>Every 6 hours</td><td>Plan's Potential closures layer only</td></tr>
<tr><th scope="row">WSSC Water main construction {c("protrack")}</th><td>Every 6 hours</td><td>Plan's Potential closures layer only</td></tr>
<tr><th scope="row">National Park Service alerts {c("mpd")}</th><td>Every 30 minutes, and hourly by the closure agent</td><td>Park notes; closures the agent can place</td></tr>
<tr><th scope="row">Transit timetables (GTFS)</th><td>Every three days, at night</td><td>Scheduled transit times</td></tr>
</tbody>
</table>
</div>
<p>Feeds are read by the server and cached, so your browser contacts only RouteMaker. Feeds that need a
key keep it on the server. Street photos from Mapillary are fetched through the server too. "When asked" and "when
shown" mean the server reads the feed only while someone is looking at it.</p>

"""

APPS = f"""<h2 id="apps">Apps, accounts and AI assistants</h2>
<p>RouteMaker installs as an app, with a thin Android shell for rides. Sign-in goes through
Discord, Google or Apple and keeps no token. Your data is kept only when you ask, and other services see the server,
not you.</p>
<details class="more"><summary>More: Apps, accounts and AI assistants</summary>
<div class="more-body">

<h3 id="apps-app">The app</h3>
<ul>
<li><strong>Installable app.</strong> The site installs as an app. It keeps its own files for offline starts, and
the closed sites, Wilderness areas, climbs, intervals and places to eat where you have looked. It keeps a route and the
map along it when you choose Keep for offline (up to 10), and, once installed, your last ride's. Fallback maps keep
the roads, bikeshare docks and transit stops of the areas and long routes you download and, with Download maps on Wi-Fi on,
of where you are and the rides you plan, up to a limit. The service worker never caches account data.</li>
<li><strong>Ride on first use.</strong> Ride mode's code loads when a ride starts, or in the background once the map
has drawn, and is then kept with the app's other files, so rides start offline. With neither, Start says the ride
needs a connection.</li>
<li><strong>Android app.</strong> A thin Capacitor {c("capacitor")} shell around the site that adds background location, a
screen wake lock and spoken cues during a ride, a picture-in-picture ride view, a turn card on the lock screen, and
Android's own share sheet for sharing a route or ride.</li>
</ul>
<h3 id="apps-accounts">Accounts and sign-in</h3>
<ul>
<li><strong>Discord</strong> sign-in asks only for the <code>identify</code> scope, your user id
{c("discord_oauth2")}. <strong>Google or Apple</strong>, where set up, use OpenID Connect {c("oidc_core")},
asking for nothing past the sign-in itself (Google's <code>openid</code> scope; no scope for Apple).</li>
<li>RouteMaker trades the sign-in code once (for Google at oauth2.googleapis.com, for Apple at appleid.apple.com)
and keeps no token. From Google or Apple it keeps only the account's subject identifier, keyed with HMAC
{c("rfc2104")}, so the stored value is not the provider's id. Sign-in methods links them to one account.</li>
<li><strong>Usage totals.</strong> The server adds one to a daily count per tool used (routes planned, searches,
rides started, connector tools): each row is a day, a tool's name and a number, with no route, place, account,
internet address or time of day. Connector calls marked as tests and ride links are not counted.</li>
</ul>
<h3 id="apps-kept">What the server keeps, and for how long</h3>
{fig.WHO_SEES}
<div class="table-wrap" tabindex="0" role="region" aria-label="What the server keeps">
<table>
<caption>What the server keeps</caption>
<thead><tr><th scope="col">What</th><th scope="col">Where</th><th scope="col">How long</th><th scope="col">Source of the number</th></tr></thead>
<tbody>
<tr><th scope="row">A plan's answer</th><td>Memory only</td><td>2 min (5 for the later look between typed places, and 30 for the router's own answers there);
Bikeshare, transit, Walk and Run not at all</td><td>Owner's choice; the 30, our default</td></tr>
<tr><th scope="row">Weather and street-photo answers</th><td>Memory only, by rounded point or road</td><td>2 min</td><td>Owner's choice</td></tr>
<tr><th scope="row">Live ride dots, alerts and paths, sealed</th><td>Memory only</td><td>2 min</td><td>Owner's choice</td></tr>
<tr><th scope="row">Tide stations and tides</th><td>Memory, by station</td><td>Station list a day; tides 6 h</td><td>Our default</td></tr>
<tr><th scope="row">An AI assistant's drafts</th><td>Database</td><td>7 days</td><td>Our default</td></tr>
<tr><th scope="row">Shared route</th><td>Database</td><td>1 year after last opened, unless a signed-in sharer picks
Permanently or a date</td><td>Owner's choice</td></tr>
<tr><th scope="row">Saved routes and settings</th><td>Database</td><td>Until you delete them or your account</td><td>Your choice</td></tr>
<tr><th scope="row">Snow and ice reports</th><td>Database, no account</td><td>730 days</td><td>Our default</td></tr>
<tr><th scope="row">Nightly backups</th><td>Server, the operator's computer and Amazon S3, encrypted</td><td>At most the newest 7; 6 days in S3</td><td>Our default</td></tr>
<tr><th scope="row">Copies taken just before an update</th><td>Server, not encrypted</td><td>At most 6.5 days</td><td>Our default</td></tr>
</tbody>
</table>
</div>
<ul>
<li><strong>Snow and ice reports.</strong> A report from Ride (POST /api/winter-reports) is a row of spot (to 5
decimal places, about 3 ft), day and level, with no account, address or time; 30 an hour per address. The map reads
the last week's reports by box, spots to 4 places (about 36 ft); Ride does too, by the whole route's box, never your
place.</li>
<li><strong>Backups</strong> are encrypted with age {c("age_spec")} to the site operator's X25519
{c("rfc7748")} public key. The private key is kept off the server, so the server can write a backup but never
read one.</li>
</ul>
<h3 id="apps-others">Other services the server contacts</h3>
<ul>
<li><strong>Weather.</strong> For the weather along a route, your browser sends this server a few points on the line
still to ride or, in Roam, where you are. The server rounds each to 0.01 degree, about 0.7 mi [1.1 km], and asks the
National Weather Service {c("nws_api")} (api.weather.gov: alerts, and for Ride weather its point and gridpoint
forecasts for heat and thunder) and Open-Meteo {c("openmeteo")} (rain, thunderstorms and wind) about the rounded
points, so they see this server, never you. It holds the answers 2 minutes in memory, logs no point and writes
nothing. For Ride weather it also gets the line every 0.25 mi [400 m] and asks NOAA CO-OPS {c("noaa_coops")} for
the nearest station's tides by station id only, and leaves tides out if NOAA takes over 3 seconds.</li>
<li><strong>Garmin and Wahoo.</strong> When you connect one in Settings, Account, the server keeps that service's
sign-in token, encrypted under a key that is never in the database. It contacts Garmin (diauth.garmin.com to sign in
and renew the token, apis.garmin.com for the rest) or api.wahooligan.com only to send the routes you choose, read your
account number once, and end the connection when you disconnect or delete your account. Deleting your account also
removes from Wahoo up to 100 routes RouteMaker sent there.</li>
<li><strong>Street photos</strong> from Mapillary are fetched through the server by a box around the road, so
Mapillary sees the server, not you.</li>
<li><strong>Anthropic's Claude</strong> reads closure pages and forwarded closure notices each hour. Each night it rates
up to 150 roads, reading riders' survey answers on them, with no account.</li>
</ul>
<h3 id="apps-pages">Featured routes, Network and advocacy, sharing</h3>
<ul>
<li><strong>Featured routes.</strong> Each post, at /routes/ and its name, is a page the server makes whole, so it
reads without JavaScript and link previews see it; a script, /post.js, then draws the live map and charts and turns on
Send to Garmin and Send to Wahoo. A post's route is copied when it is written and kept permanently, owned by no
account; a route that starts, ends or stops near its author's Home is refused. For a post's link picture, an admin's
browser draws the post's map at 1200 by 630 pixels and sends it to the server. Nothing about the reader is kept: the
pages are the same for every reader.</li>
<li><strong>Network and advocacy.</strong> A second blog, at /network/, for analyses of the bike network grouped by
region, with an Atom feed at /network/feed.xml. Its pages are made whole by the server and read without JavaScript;
a script then draws the headline map and turns the places into cards. Each post's maps and charts are kept as PNG or
JPEG with only what draws the picture; a figure can also be drawn live from one of the post's data files, with a
switch back to the picture. Data files (CSV, GeoJSON or JSON) download as they were sent.</li>
<li><strong>Sharing.</strong> A shared route stores the exact line under a random link. Where the route starts, ends
or stops near Home, its preview image leaves out the route and pins inside Home's circle and keeps the map
there. <strong>Copy embed code</strong> shares it as a live map for another website, at /embed/ and the link's id: the one
page other sites may frame. It sets no cookie, and a route that starts, ends or stops at Home has none.</li>
</ul>
<h3 id="apps-ride">Live ride sharing</h3>
<p>Share ride, Share live, Group Ride and Mass Ride links from the app are end-to-end encrypted: the server passes on
sealed dots, alerts and the leader's path and, except where it keeps the key (below), cannot read them. Nothing about
the method is secret; only the key is {c("rm_ride_seal")}.</p>
{fig.RIDE_SEAL}
<ul>
<li><strong>The key</strong> is 16 random bytes from the browser's cryptographic random source
(<code>crypto.getRandomValues</code> {c("webcrypto")}), or from the server's (Python's <code>secrets</code>
module) for a ride post's link, written as 22 base64url characters in the link's fragment as <code>k=</code>. An
older link's 32-byte, 43-character key still works. A browser never sends the fragment, the part after #, to any
server {c("rfc3986")}.</li>
<li><strong>Derivation.</strong> HKDF with SHA-256 {c("rfc5869")} (salt "routemaker ride seal v1") derives two
things from the key: with info "ride id", 256 bits written as 64 hex digits, the name the server knows the live ride
by; with info "ride key", a 256-bit AES-GCM key that the browser keeps non-extractable (Web Crypto
{c("webcrypto")}). The ride id cannot be turned back into the key.</li>
<li><strong>Sealing.</strong> Each dot, alert and leader path is written as JSON and padded with spaces to a whole
number of 128 bytes (a dot), 512 bytes (an alert) or 4,096 bytes (a path), so its size gives away neither a role, an
alert's kind nor the length of its words. It is then encrypted with AES-256-GCM {c("nist_gcm")} under a fresh
random 12-byte nonce, with its kind and the ride id bound in as associated data, so a dot cannot pass as an alert,
nor one ride's data as another's. What is sent is the nonce, the ciphertext and GCM's 128-bit tag, in base64url.</li>
<li><strong>Positions.</strong> Each phone sends its position as its GPS measures it, to 6 decimal places of a degree
(about 4 in [0.1 m]), sealed, and an alert's spot the same way; a leader's route and ridden path go to 5 decimal
places (about 3 ft [1 m]), at most 600 points each. A phone sends nothing outside the map's area. The server refuses
a position or alert that is not sealed, and holds sealed text for 2 minutes, in memory only.</li>
<li><strong>Who is who.</strong> Each phone posts under its own random code for the ride (16 random bytes). A
leader's link also carries <code>lead=</code>, the first 16 bytes of the SHA-256 of the leader's code as 22 base64url
characters, so riders can tell which dot is the leader's; only the leader's phone, which holds the code, can post as
that dot.</li>
<li><strong>What the server still sees:</strong> the ride id, each phone's random code, when and how often phones
send and ask, the padded sizes, each dot's age and which one is the leader's, and the internet address a request
comes from, as for any page. It cannot read a dot, an alert or the leader's live path, except on a ride whose key it
made or was given and keeps: a ride post's Group or Mass Ride link, and a ride link an AI assistant app planned or
opened (kept with that app's draft). A Share ride link, or Share live from a ride (not from Roam), is also a shared
route, so its planned line is kept on the server like any shared link.</li>
</ul>
<h3 id="apps-ai">AI assistants</h3>
<p>RouteMaker has a Model Context Protocol {c("mcp")} server, so an AI assistant can find places and plan and revise
routes. Through the site's connector, after you sign in, it can save routes to your account, and Settings, Account,
lists each connected assistant with a Disconnect button; site admins can also have it draft posts. Run on your own
computer, the server plans and writes GPX files only. See <a href="/about/assistants.html">AI assistants</a>.</p>

</div></details>
"""

QUALITY = f"""<h2 id="quality">Accessibility and testing</h2>
<p>Accessibility is a requirement: WCAG 2.2 AA, the web's accessibility standard, outside the map, and a non-map way
to do everything. Thousands of automated tests guard each release.</p>
<ul>
<li><strong>Accessibility</strong> is a requirement, not an extra: WCAG 2.2 AA {c("wcag22")} for everything outside the
map canvas, nothing shown by color alone, and a non-map way to do every route-shaping action. Screen-reader users and
blind stokers on tandems are part of the intended audience. Accessibility mode adds keyboard map tools.</li>
<li><strong>Tests</strong> (counted on this release's code): about 16,800 Python tests, run against a real PostGIS
database, and about 6,800 front-end tests in some 630 files, run in Node. A browser check drives the app in Chromium
(through Playwright, offline, with the API mocked) for focus order, contrast and screen-reader names.</li>
<li><strong>Route quality.</strong> A route scorecard plans the same 38 trips between public landmarks at each
release and each map rebuild, scores them and compares them with the last run {c("rm_scorecard")}. It reports;
it does not block a release on its own.</li>
<li><strong>Releases</strong> ship on release branches, are tested as a whole, and are tagged. Each release has
short rider-facing notes.</li>
</ul>
"""

html = page(
    "architecture",
    "Architecture",
    "How RouteMaker is built: the running system, the map rebuild, how a route is planned and how the map is drawn.",
    "".join([
        INTRO,
        RUNTIME,
        REBUILD,
        REQUEST,
        MAP,
        LIVE,
        APPS,
        QUALITY,
    ]),
    REFS,
)
