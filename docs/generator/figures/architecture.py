"""The diagrams of architecture.html, each a <figure> as the page shows it."""

GLANCE_ARCH = """<figure id="fig-glance-arch" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 172" role="img" aria-labelledby="fig-glance-arch-t fig-glance-arch-d" focusable="false" style="min-width:547px">
<title id="fig-glance-arch-t">Architecture at a glance</title>
<desc id="fig-glance-arch-d">OpenStreetMap and agency data feed a map rebuild, which rates every road and builds the routing graphs and map tiles for one server. The server runs a web server, Django on PostgreSQL with PostGIS, Valhalla for routing and Photon for search, and reads live feeds for closures, bikeshare and transit. It serves the web app, the Android app and AI assistants through the MCP connector.</desc>
<defs><marker id="ah-glance-arch" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="20" width="220" height="50" rx="6"/>
<text class="tb" x="120.0" y="41.5" text-anchor="middle">OpenStreetMap</text>
<text class="ts" x="120.0" y="57.5" text-anchor="middle">and agency data</text>
<rect class="bx" x="10" y="90" width="220" height="50" rx="6"/>
<text class="tb" x="120.0" y="111.5" text-anchor="middle">Live feeds</text>
<text class="ts" x="120.0" y="127.5" text-anchor="middle">closures, bikeshare, transit</text>
<rect class="bxa" x="270" y="14" width="220" height="62" rx="6"/>
<text class="tb" x="380.0" y="33.5" text-anchor="middle">Map rebuild</text>
<text class="ts" x="380.0" y="49.5" text-anchor="middle">rates every road, builds</text>
<text class="ts" x="380.0" y="65.5" text-anchor="middle">routing graphs and tiles</text>
<rect class="bxa" x="270" y="96" width="220" height="62" rx="6"/>
<text class="tb" x="380.0" y="115.5" text-anchor="middle">One server</text>
<text class="ts" x="380.0" y="131.5" text-anchor="middle">Web server, Django, PostGIS,</text>
<text class="ts" x="380.0" y="147.5" text-anchor="middle">Valhalla, Photon</text>
<path class="ar" d="M232,45 L268,45" marker-end="url(#ah-glance-arch)"/>
<path class="ar" d="M232,115 L268,125" marker-end="url(#ah-glance-arch)"/>
<path class="ar" d="M380,78 L380,94" marker-end="url(#ah-glance-arch)"/>
<rect class="bx" x="540" y="8" width="210" height="46" rx="6"/>
<text class="tb" x="645.0" y="27.5" text-anchor="middle">Web app</text>
<text class="ts" x="645.0" y="43.5" text-anchor="middle">React and MapLibre</text>
<path class="ar" d="M492,127 L538,31" marker-end="url(#ah-glance-arch)"/>
<rect class="bx" x="540" y="62" width="210" height="46" rx="6"/>
<text class="tb" x="645.0" y="81.5" text-anchor="middle">Android app</text>
<text class="ts" x="645.0" y="97.5" text-anchor="middle">a thin shell</text>
<path class="ar" d="M492,127 L538,85" marker-end="url(#ah-glance-arch)"/>
<rect class="bx" x="540" y="116" width="210" height="46" rx="6"/>
<text class="tb" x="645.0" y="135.5" text-anchor="middle">AI assistants</text>
<text class="ts" x="645.0" y="151.5" text-anchor="middle">the MCP connector</text>
<path class="ar" d="M492,127 L538,139" marker-end="url(#ah-glance-arch)"/>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 578" role="img" aria-labelledby="fig-glance-arch-n-t fig-glance-arch-n-d" focusable="false">
<title id="fig-glance-arch-n-t">Architecture at a glance</title>
<desc id="fig-glance-arch-n-d">OpenStreetMap and agency data feed a map rebuild, which rates every road and builds the routing graphs and map tiles for one server. The server runs a web server, Django on PostgreSQL with PostGIS, Valhalla for routing and Photon for search, and reads live feeds for closures, bikeshare and transit. It serves the web app, the Android app and AI assistants through the MCP connector.</desc>
<defs><marker id="ah-glance-arch-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="8" width="300" height="54" rx="6"/>
<text class="tb" x="160.0" y="30.5" text-anchor="middle">OpenStreetMap</text>
<text class="ts" x="160.0" y="50.5" text-anchor="middle">and agency data</text>
<path class="ar" d="M160.0,64 L160.0,86" marker-end="url(#ah-glance-arch-n)"/>
<rect class="bxa" x="10" y="90" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="112.5" text-anchor="middle">Map rebuild</text>
<text class="ts" x="160.0" y="132.5" text-anchor="middle">rates every road, builds</text>
<text class="ts" x="160.0" y="152.5" text-anchor="middle">routing graphs and tiles</text>
<path class="ar" d="M70,166 L70,294" marker-end="url(#ah-glance-arch-n)"/>
<rect class="bx" x="130" y="184" width="180" height="94" rx="6"/>
<text class="tb" x="220.0" y="206.5" text-anchor="middle">Live feeds</text>
<text class="ts" x="220.0" y="226.5" text-anchor="middle">closures,</text>
<text class="ts" x="220.0" y="246.5" text-anchor="middle">bikeshare,</text>
<text class="ts" x="220.0" y="266.5" text-anchor="middle">transit</text>
<path class="ar" d="M220,280 L220,294" marker-end="url(#ah-glance-arch-n)"/>
<rect class="bxa" x="10" y="298" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="320.5" text-anchor="middle">One server</text>
<text class="ts" x="160.0" y="340.5" text-anchor="middle">Web server, Django, PostGIS,</text>
<text class="ts" x="160.0" y="360.5" text-anchor="middle">Valhalla, Photon</text>
<path class="ar" d="M24,374 L24,543"/>
<rect class="bx" x="42" y="392" width="268" height="54" rx="6"/>
<text class="tb" x="176.0" y="414.5" text-anchor="middle">Web app</text>
<text class="ts" x="176.0" y="434.5" text-anchor="middle">React and MapLibre</text>
<path class="ar" d="M24,419 L40,419" marker-end="url(#ah-glance-arch-n)"/>
<rect class="bx" x="42" y="454" width="268" height="54" rx="6"/>
<text class="tb" x="176.0" y="476.5" text-anchor="middle">Android app</text>
<text class="ts" x="176.0" y="496.5" text-anchor="middle">a thin shell</text>
<path class="ar" d="M24,481 L40,481" marker-end="url(#ah-glance-arch-n)"/>
<rect class="bx" x="42" y="516" width="268" height="54" rx="6"/>
<text class="tb" x="176.0" y="538.5" text-anchor="middle">AI assistants</text>
<text class="ts" x="176.0" y="558.5" text-anchor="middle">the MCP connector</text>
<path class="ar" d="M24,543 L40,543" marker-end="url(#ah-glance-arch-n)"/>
</svg>
</div>
<figcaption>Data in, one server, three ways to use it.</figcaption>
</figure>"""

# Map build 20261223T101817Z, from its stage-timings.json: up to inject_tags, then segments written and
# checked; the third part is what is left of the 6 h 49 min total.
TIME = """<figure id="fig-time" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 860 95" role="img" aria-labelledby="fig-time-t fig-time-d" focusable="false" style="min-width:600px">
<title id="fig-time-t">How long a rebuild takes</title>
<desc id="fig-time-d">A stacked bar of about 6.8 hours: 2 hours 6 minutes preparing data and rating roads, 2 hours 46 minutes writing and checking road segments, 1 hour 57 minutes building router tiles, refreshing places and uploading.</desc>
<defs><marker id="ah-time" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="20.0" y="20" width="252.6" height="40"/>
<text class="tb" x="146.3" y="45" text-anchor="middle">2 h 6 min</text>
<text class="ts" x="24.0" y="80" text-anchor="start">Preparing data and rating roads</text>
<rect class="bx" x="272.6" y="20" width="332.8" height="40"/>
<text class="tb" x="439.0" y="45" text-anchor="middle">2 h 46 min</text>
<text class="ts" x="276.6" y="80" text-anchor="start">Writing and checking road segments</text>
<rect class="bx" x="605.4" y="20" width="234.6" height="40"/>
<text class="tb" x="722.7" y="45" text-anchor="middle">1 h 57 min</text>
<text class="ts" x="609.4" y="80" text-anchor="start">Router tiles, places and upload</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 206" role="img" aria-labelledby="fig-time-n-t fig-time-n-d" focusable="false">
<title id="fig-time-n-t">How long a rebuild takes</title>
<desc id="fig-time-n-d">A stacked bar of about 6.8 hours: 2 hours 6 minutes preparing data and rating roads, 2 hours 46 minutes writing and checking road segments, 1 hour 57 minutes building router tiles, refreshing places and uploading.</desc>
<defs><marker id="ah-time-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10.0" y="8" width="92.4" height="40"/>
<text class="tb" x="56.2" y="34" text-anchor="middle">1</text>
<rect class="bx" x="102.4" y="8" width="121.8" height="40"/>
<text class="tb" x="163.3" y="34" text-anchor="middle">2</text>
<rect class="bx" x="224.2" y="8" width="85.8" height="40"/>
<text class="tb" x="267.1" y="34" text-anchor="middle">3</text>
<text class="tb" x="10" y="80" text-anchor="start">1. 2 h 6 min</text>
<text class="ts" x="28" y="99" text-anchor="start">Preparing data and rating roads</text>
<text class="tb" x="10" y="128" text-anchor="start">2. 2 h 46 min</text>
<text class="ts" x="28" y="147" text-anchor="start">Writing and checking road segments</text>
<text class="tb" x="10" y="176" text-anchor="start">3. 1 h 57 min</text>
<text class="ts" x="28" y="195" text-anchor="start">Router tiles, places and upload</text>
</svg>
</div>
<figcaption>About 2.74 million road segments on 2.7 million OpenStreetMap ways (the December 23, 2026 map, a 6 h 49 min
rebuild). Each router graph is about 2.2 GB on disk, 17.2 GB for all eight.</figcaption>
</figure>"""

REQUEST = """<figure id="fig-request" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 880 475" role="img" aria-labelledby="fig-request-t fig-request-d" focusable="false" style="min-width:600px">
<title id="fig-request-t">What happens when you plan a route</title>
<desc id="fig-request-d">A sequence between you, the web server, the app server, Valhalla and the database. You ask for a route; the web server passes it to the app server. 1: the app server asks Valhalla for a route with this ride type&#x27;s costing and gets a line and alternatives. 2: it asks which roads were used and gets map-matched road ids. 3: it asks the database for those roads&#x27; stress, facilities and junctions. 4: the calm search asks Valhalla again, avoiding the worst stretches, up to five rounds. 5: it scores the candidates, picks one and writes cues. The route, its stress breakdown and cues go back to you. An ordinary plan has a 40-second budget (50 to 90 seconds for long rides), and its answer is held in memory for 2 minutes (5 for a calmer look between typed places, and the router&#x27;s own answers 30 there).</desc>
<defs><marker id="ah-request" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="60" y="22" text-anchor="middle">You</text>
<line class="grid" x1="60" y1="32" x2="60" y2="470"/>
<text class="tb" x="230" y="22" text-anchor="middle">Web server</text>
<line class="grid" x1="230" y1="32" x2="230" y2="470"/>
<text class="tb" x="420" y="22" text-anchor="middle">App server</text>
<line class="grid" x1="420" y1="32" x2="420" y2="470"/>
<text class="tb" x="620" y="22" text-anchor="middle">Valhalla</text>
<line class="grid" x1="620" y1="32" x2="620" y2="470"/>
<text class="tb" x="800" y="22" text-anchor="middle">Database</text>
<line class="grid" x1="800" y1="32" x2="800" y2="470"/>
<path class="ar" d="M60,55 L226,55" marker-end="url(#ah-request)"/><text class="ts" x="143.0" y="51.0" text-anchor="middle">Plan this route</text>
<path class="ar" d="M230,80 L416,80" marker-end="url(#ah-request)"/><text class="ts" x="323.0" y="76.0" text-anchor="middle">passes it on</text>
<path class="ar" d="M420,110 L616,110" marker-end="url(#ah-request)"/><text class="ts" x="518.0" y="106.0" text-anchor="middle">1. route, with this ride type&#x27;s costing</text>
<path class="ard" d="M620,135 L424,135" marker-end="url(#ah-request)"/><text class="ts" x="522.0" y="131.0" text-anchor="middle">a line and alternatives</text>
<path class="ar" d="M420,165 L616,165" marker-end="url(#ah-request)"/><text class="ts" x="518.0" y="161.0" text-anchor="middle">2. which roads did it use?</text>
<path class="ard" d="M620,190 L424,190" marker-end="url(#ah-request)"/><text class="ts" x="522.0" y="186.0" text-anchor="middle">map-matched road ids</text>
<path class="ar" d="M420,220 L796,220" marker-end="url(#ah-request)"/><text class="ts" x="608.0" y="216.0" text-anchor="middle">3. stress of those roads</text>
<path class="ard" d="M800,245 L424,245" marker-end="url(#ah-request)"/><text class="ts" x="612.0" y="241.0" text-anchor="middle">levels, facilities, junctions</text>
<path class="ar" d="M420,285 L616,285" marker-end="url(#ah-request)"/><text class="ts" x="518.0" y="281.0" text-anchor="middle">4. calm search: ask again, avoiding the worst</text>
<path class="ard" d="M620,310 L424,310" marker-end="url(#ah-request)"/><text class="ts" x="522.0" y="306.0" text-anchor="middle">up to five rounds</text>
<rect class="bxa" x="300" y="329" width="240" height="30" rx="6"/>
<text class="t" x="420.0" y="348.5" text-anchor="middle">5. score, pick, write cues</text>
<path class="ard" d="M420,395 L234,395" marker-end="url(#ah-request)"/><text class="ts" x="327.0" y="391.0" text-anchor="middle">route, stress breakdown, cues</text>
<path class="ard" d="M230,420 L64,420" marker-end="url(#ah-request)"/><text class="ts" x="147.0" y="416.0" text-anchor="middle">shown on the map</text>
<text class="ts" x="430" y="460" text-anchor="middle">A 40 s budget (up to 90 s on long rides); the route is held in memory 2 min.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 704" role="img" aria-labelledby="fig-request-n-t fig-request-n-d" focusable="false">
<title id="fig-request-n-t">What happens when you plan a route</title>
<desc id="fig-request-n-d">A sequence between you, the web server, the app server, Valhalla and the database. You ask for a route; the web server passes it to the app server. 1: the app server asks Valhalla for a route with this ride type&#x27;s costing and gets a line and alternatives. 2: it asks which roads were used and gets map-matched road ids. 3: it asks the database for those roads&#x27; stress, facilities and junctions. 4: the calm search asks Valhalla again, avoiding the worst stretches, up to five rounds. 5: it scores the candidates, picks one and writes cues. The route, its stress breakdown and cues go back to you. An ordinary plan has a 40-second budget (50 to 90 seconds for long rides), and its answer is held in memory for 2 minutes (5 for a calmer look between typed places, and the router&#x27;s own answers 30 there).</desc>
<defs><marker id="ah-request-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="26" y="18" text-anchor="middle">You</text>
<text class="tb" x="86" y="38" text-anchor="middle">Web server</text>
<text class="tb" x="150" y="18" text-anchor="middle">App server</text>
<text class="tb" x="214" y="38" text-anchor="middle">Valhalla</text>
<text class="tb" x="278" y="18" text-anchor="middle">Database</text>
<line class="grid" x1="26" y1="25" x2="26" y2="654"/>
<line class="grid" x1="86" y1="45" x2="86" y2="654"/>
<line class="grid" x1="150" y1="25" x2="150" y2="654"/>
<line class="grid" x1="214" y1="45" x2="214" y2="654"/>
<line class="grid" x1="278" y1="25" x2="278" y2="654"/>
<text class="ts" x="62.0" y="82" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">Plan this route</text>
<path class="ar" d="M26,94 L82,94" marker-end="url(#ah-request-n)"/>
<text class="ts" x="118.0" y="124" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">passes it on</text>
<path class="ar" d="M86,136 L146,136" marker-end="url(#ah-request-n)"/>
<text class="ts" x="182.0" y="166" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">1. route, with this ride type&#x27;s</text>
<text class="ts" x="182.0" y="184" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">costing</text>
<path class="ar" d="M150,196 L210,196" marker-end="url(#ah-request-n)"/>
<text class="ts" x="182.0" y="226" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">a line and alternatives</text>
<path class="ard" d="M214,238 L154,238" marker-end="url(#ah-request-n)"/>
<text class="ts" x="182.0" y="268" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">2. which roads did it use?</text>
<path class="ar" d="M150,280 L210,280" marker-end="url(#ah-request-n)"/>
<text class="ts" x="182.0" y="310" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">map-matched road ids</text>
<path class="ard" d="M214,322 L154,322" marker-end="url(#ah-request-n)"/>
<text class="ts" x="214.0" y="352" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">3. stress of those roads</text>
<path class="ar" d="M150,364 L274,364" marker-end="url(#ah-request-n)"/>
<text class="ts" x="207.6" y="394" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">levels, facilities, junctions</text>
<path class="ard" d="M278,406 L154,406" marker-end="url(#ah-request-n)"/>
<text class="ts" x="182.0" y="436" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">4. calm search: ask again,</text>
<text class="ts" x="182.0" y="454" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">avoiding the worst</text>
<path class="ar" d="M150,466 L210,466" marker-end="url(#ah-request-n)"/>
<text class="ts" x="182.0" y="496" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">up to five rounds</text>
<path class="ard" d="M214,508 L154,508" marker-end="url(#ah-request-n)"/>
<rect class="bxa" x="35" y="526" width="230" height="32" rx="6"/>
<text class="t" x="150" y="547" text-anchor="middle">5. score, pick, write cues</text>
<text class="ts" x="118.0" y="582" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">route, stress breakdown, cues</text>
<path class="ard" d="M150,594 L90,594" marker-end="url(#ah-request-n)"/>
<text class="ts" x="65.6" y="624" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:4px">shown on the map</text>
<path class="ard" d="M86,636 L30,636" marker-end="url(#ah-request-n)"/>
<text class="ts" x="160" y="674" text-anchor="middle">A 40 s budget (90 s for long rides);</text>
<text class="ts" x="160" y="693" text-anchor="middle">the route is held in memory 2 min.</text>
</svg>
</div>
<figcaption>Solid arrows are requests; dashed arrows are answers. A plan is held in memory for 2 minutes (5 for a calmer look between typed places, and the router&#x27;s own answers 30 there) and never written to disk unless you save or share it.</figcaption>
</figure>"""

LIVE_FLOW = """<figure id="fig-live-flow" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 160" role="img" aria-labelledby="fig-live-flow-t fig-live-flow-d" focusable="false" style="min-width:547px">
<title id="fig-live-flow-t">How live data reaches you</title>
<desc id="fig-live-flow-d">Agencies&#x27; feeds for closures, bikeshare docks, transit, park alerts and weather are read by the RouteMaker server, each on its own schedule from every 20 seconds to every 6 hours, and cached there with any API keys they need. Your browser asks only RouteMaker, never the agencies.</desc>
<defs><marker id="ah-live-flow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="30" width="220" height="92" rx="6"/>
<text class="tb" x="120.0" y="64.5" text-anchor="middle">Agencies&#x27; feeds</text>
<text class="ts" x="120.0" y="80.5" text-anchor="middle">closures, docks, transit,</text>
<text class="ts" x="120.0" y="96.5" text-anchor="middle">park alerts, weather</text>
<rect class="bxa" x="270" y="30" width="220" height="92" rx="6"/>
<text class="tb" x="380.0" y="64.5" text-anchor="middle">RouteMaker server</text>
<text class="ts" x="380.0" y="80.5" text-anchor="middle">reads each on its own clock,</text>
<text class="ts" x="380.0" y="96.5" text-anchor="middle">20 s to 6 h; keeps any keys</text>
<rect class="bx" x="530" y="30" width="220" height="92" rx="6"/>
<text class="tb" x="640.0" y="64.5" text-anchor="middle">Your browser</text>
<text class="ts" x="640.0" y="80.5" text-anchor="middle">asks RouteMaker only,</text>
<text class="ts" x="640.0" y="96.5" text-anchor="middle">never the agencies</text>
<path class="ar" d="M232,76 L266,76" marker-end="url(#ah-live-flow)"/>
<path class="ar" d="M492,76 L526,76" marker-end="url(#ah-live-flow)"/>
<text class="ts" x="380" y="146" text-anchor="middle">Keys stay on the server; your browser never contacts an agency.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 346" role="img" aria-labelledby="fig-live-flow-n-t fig-live-flow-n-d" focusable="false">
<title id="fig-live-flow-n-t">How live data reaches you</title>
<desc id="fig-live-flow-n-d">Agencies&#x27; feeds for closures, bikeshare docks, transit, park alerts and weather are read by the RouteMaker server, each on its own schedule from every 20 seconds to every 6 hours, and cached there with any API keys they need. Your browser asks only RouteMaker, never the agencies.</desc>
<defs><marker id="ah-live-flow-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bx" x="10" y="10" width="300" height="86" rx="6"/>
<text class="tb" x="160.0" y="38.5" text-anchor="middle">Agencies&#x27; feeds</text>
<text class="ts" x="160.0" y="58.5" text-anchor="middle">closures, docks, transit,</text>
<text class="ts" x="160.0" y="78.5" text-anchor="middle">park alerts, weather</text>
<rect class="bxa" x="10" y="130" width="300" height="86" rx="6"/>
<text class="tb" x="160.0" y="158.5" text-anchor="middle">RouteMaker server</text>
<text class="ts" x="160.0" y="178.5" text-anchor="middle">reads each on its own clock,</text>
<text class="ts" x="160.0" y="198.5" text-anchor="middle">20 s to 6 h; keeps any keys</text>
<rect class="bx" x="10" y="250" width="300" height="86" rx="6"/>
<text class="tb" x="160.0" y="278.5" text-anchor="middle">Your browser</text>
<text class="ts" x="160.0" y="298.5" text-anchor="middle">asks RouteMaker only,</text>
<text class="ts" x="160.0" y="318.5" text-anchor="middle">never the agencies</text>
<path class="ar" d="M160,98 L160,126" marker-end="url(#ah-live-flow-n)"/>
<path class="ar" d="M160,218 L160,246" marker-end="url(#ah-live-flow-n)"/>
</svg>
</div>
<figcaption>Your browser asks only RouteMaker; the server reads the agencies' feeds.</figcaption>
</figure>"""

WHO_SEES = """<figure id="fig-who-sees" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 254" role="img" aria-labelledby="fig-who-sees-t fig-who-sees-d" focusable="false" style="min-width:547px">
<title id="fig-who-sees-t">Who sees what</title>
<desc id="fig-who-sees-d">Your phone or browser holds your settings, Home, kept routes and ride keys. The RouteMaker server sees the points you send while it plans, and holds its answers in memory for 2 minutes (5 for a calmer look between typed places, and the router&#x27;s own answers 30 there); it keeps saved and shared routes only when you ask, and sealed ride text for 2 minutes. Other services see only what the server sends: weather services get points rounded to about 0.7 mi, NOAA a tide station&#x27;s id, the street photo service a box around a road, Garmin or Wahoo the routes you choose to send, and Discord, Google or Apple your sign-in.</desc>
<defs><marker id="ah-who-sees" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="115" y="20" text-anchor="middle">Your phone or browser</text>
<text class="tb" x="380" y="20" text-anchor="middle">RouteMaker server</text>
<text class="tb" x="645" y="20" text-anchor="middle">Other services</text>
<rect class="bx" x="10" y="32" width="210" height="100" rx="6"/>
<text class="tb" x="115.0" y="70.5" text-anchor="middle">Holds</text>
<text class="ts" x="115.0" y="86.5" text-anchor="middle">your settings, Home,</text>
<text class="ts" x="115.0" y="102.5" text-anchor="middle">kept routes, ride keys</text>
<rect class="bxa" x="275" y="32" width="210" height="100" rx="6"/>
<text class="tb" x="380.0" y="70.5" text-anchor="middle">Sees while planning</text>
<text class="ts" x="380.0" y="86.5" text-anchor="middle">the points you send;</text>
<text class="ts" x="380.0" y="102.5" text-anchor="middle">answers in memory 2 min</text>
<rect class="bxa" x="275" y="142" width="210" height="100" rx="6"/>
<text class="tb" x="380.0" y="180.5" text-anchor="middle">Keeps when you ask</text>
<text class="ts" x="380.0" y="196.5" text-anchor="middle">saved and shared routes;</text>
<text class="ts" x="380.0" y="212.5" text-anchor="middle">sealed ride text 2 min</text>
<path class="ar" d="M222,82 L271,82" marker-end="url(#ah-who-sees)"/>
<rect class="bx" x="540" y="32" width="210" height="38" rx="6"/>
<text class="tb" x="645.0" y="48.0" text-anchor="middle">Weather services</text>
<text class="ts" x="645.0" y="63.0" text-anchor="middle">points rounded to 0.7 mi</text>
<path class="ar" d="M487,120 L536,51" marker-end="url(#ah-who-sees)"/>
<rect class="bx" x="540" y="76" width="210" height="38" rx="6"/>
<text class="tb" x="645.0" y="92.0" text-anchor="middle">NOAA tides</text>
<text class="ts" x="645.0" y="107.0" text-anchor="middle">a station id</text>
<path class="ar" d="M487,120 L536,95" marker-end="url(#ah-who-sees)"/>
<rect class="bx" x="540" y="120" width="210" height="38" rx="6"/>
<text class="tb" x="645.0" y="136.0" text-anchor="middle">Street photos</text>
<text class="ts" x="645.0" y="151.0" text-anchor="middle">a box around a road</text>
<path class="ar" d="M487,120 L536,139" marker-end="url(#ah-who-sees)"/>
<rect class="bx" x="540" y="164" width="210" height="38" rx="6"/>
<text class="tb" x="645.0" y="180.0" text-anchor="middle">Garmin or Wahoo</text>
<text class="ts" x="645.0" y="195.0" text-anchor="middle">routes you choose to send</text>
<path class="ar" d="M487,120 L536,183" marker-end="url(#ah-who-sees)"/>
<rect class="bx" x="540" y="208" width="210" height="38" rx="6"/>
<text class="tb" x="645.0" y="224.0" text-anchor="middle">Discord, Google, Apple</text>
<text class="ts" x="645.0" y="239.0" text-anchor="middle">your sign-in, once</text>
<path class="ar" d="M487,120 L536,227" marker-end="url(#ah-who-sees)"/>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 676" role="img" aria-labelledby="fig-who-sees-n-t fig-who-sees-n-d" focusable="false">
<title id="fig-who-sees-n-t">Who sees what</title>
<desc id="fig-who-sees-n-d">Your phone or browser holds your settings, Home, kept routes and ride keys. The RouteMaker server sees the points you send while it plans, and holds its answers in memory for 2 minutes (5 for a calmer look between typed places, and the router&#x27;s own answers 30 there); it keeps saved and shared routes only when you ask, and sealed ride text for 2 minutes. Other services see only what the server sends: weather services get points rounded to about 0.7 mi, NOAA a tide station&#x27;s id, the street photo service a box around a road, Garmin or Wahoo the routes you choose to send, and Discord, Google or Apple your sign-in.</desc>
<defs><marker id="ah-who-sees-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<text class="tb" x="10" y="22" text-anchor="start">Your phone or browser</text>
<rect class="bx" x="10" y="32" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="64.5" text-anchor="middle">Holds</text>
<text class="ts" x="160.0" y="84.5" text-anchor="middle">settings, Home, ride keys</text>
<path class="ar" d="M160,108 L160,128" marker-end="url(#ah-who-sees-n)"/>
<text class="tb" x="10" y="148" text-anchor="start">RouteMaker server</text>
<rect class="bxa" x="10" y="158" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="190.5" text-anchor="middle">Sees while planning</text>
<text class="ts" x="160.0" y="210.5" text-anchor="middle">points; in memory 2 min</text>
<rect class="bxa" x="10" y="240" width="300" height="74" rx="6"/>
<text class="tb" x="160.0" y="272.5" text-anchor="middle">Keeps when you ask</text>
<text class="ts" x="160.0" y="292.5" text-anchor="middle">saved and shared routes</text>
<path class="ar" d="M160,316 L160,336" marker-end="url(#ah-who-sees-n)"/>
<text class="tb" x="10" y="356" text-anchor="start">Other services</text>
<rect class="bx" x="10" y="366" width="300" height="56" rx="6"/>
<text class="tb" x="160.0" y="389.5" text-anchor="middle">Weather services</text>
<text class="ts" x="160.0" y="409.5" text-anchor="middle">points rounded to 0.7 mi</text>
<rect class="bx" x="10" y="428" width="300" height="56" rx="6"/>
<text class="tb" x="160.0" y="451.5" text-anchor="middle">NOAA tides</text>
<text class="ts" x="160.0" y="471.5" text-anchor="middle">a station id</text>
<rect class="bx" x="10" y="490" width="300" height="56" rx="6"/>
<text class="tb" x="160.0" y="513.5" text-anchor="middle">Street photos</text>
<text class="ts" x="160.0" y="533.5" text-anchor="middle">a box around a road</text>
<rect class="bx" x="10" y="552" width="300" height="56" rx="6"/>
<text class="tb" x="160.0" y="575.5" text-anchor="middle">Garmin or Wahoo</text>
<text class="ts" x="160.0" y="595.5" text-anchor="middle">routes you choose to send</text>
<rect class="bx" x="10" y="614" width="300" height="56" rx="6"/>
<text class="tb" x="160.0" y="637.5" text-anchor="middle">Discord, Google, Apple</text>
<text class="ts" x="160.0" y="657.5" text-anchor="middle">your sign-in, once</text>
</svg>
</div>
<figcaption>What each part sees. The other services see RouteMaker's server, not you, except for sign-in, which you do in their own page.</figcaption>
</figure>"""

RIDE_SEAL = """<figure id="fig-ride-seal" class="has-narrow">
<div class="fig-scroll fig-wide" tabindex="0" role="group" aria-label="Diagram, scrolls sideways on a narrow screen">
<svg viewBox="0 0 760 528" role="img" aria-labelledby="fig-ride-seal-t fig-ride-seal-d" focusable="false" style="min-width:547px">
<title id="fig-ride-seal-t">How live ride sharing is encrypted</title>
<desc id="fig-ride-seal-d">Your phone, the RouteMaker server and riders&#x27; phones, in that order. The ride link carries a key after the #, which goes from your phone to riders by text or chat and is never sent to a server. Your phone: 1, makes a key of 16 random bytes (128 bits), except that the server makes the key for a ride post&#x27;s link and for one an AI assistant made; 2, derives from it, with HKDF, a ride id that the server knows the ride by and an AES-256 key that stays on phones unless the server made the key; 3, pads each position up to a whole multiple of its fixed size and encrypts it with AES-GCM and a fresh nonce, binding in the ride id and kind; 4, pauses after an hour in one spot or at your saved Home. The server holds the ride id and sealed text for 2 minutes. It can see the ride id, each phone&#x27;s random code, timing, the padded size and which dot is the leader&#x27;s. It cannot see the key, positions, alerts or the leader&#x27;s live path, and it refuses any position or alert that is not encrypted. Riders&#x27; phones: 5, read the same key from the link, giving the same ride id and AES key; 6, fetch the sealed dots by ride id; 7, open and check them, which fails if the text was changed or came from another ride or kind; 8, draw the dots, GPS-accurate, with merged alerts. Each is padded up to a whole multiple of its size: a dot 128 bytes, an alert 512, a path 4,096. Anyone holding the whole link can read a ride; a ride post&#x27;s link, and one an AI assistant made, keep their key on the server.</desc>
<defs><marker id="ah-ride-seal" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<path class="ard" d="M125,86 C125,50 160,30 200,30"/>
<path class="ard" d="M560,30 C600,30 635,50 635,84" marker-end="url(#ah-ride-seal)"/>
<rect class="bxa" x="200" y="8" width="360" height="46" rx="6"/>
<text class="tb" x="380.0" y="27.5" text-anchor="middle">Ride link …#k=22-character key</text>
<text class="ts" x="380.0" y="43.5" text-anchor="middle">Sent by text or chat. Browsers never send the part after #.</text>
<rect class="bxa" x="10" y="88" width="230" height="346" rx="6"/>
<text class="tb" x="125" y="110" text-anchor="middle">Your phone</text>
<rect class="bx" x="265" y="88" width="230" height="346" rx="6"/>
<text class="tb" x="380" y="110" text-anchor="middle">RouteMaker server</text>
<rect class="bxa" x="520" y="88" width="230" height="346" rx="6"/>
<text class="tb" x="635" y="110" text-anchor="middle">Riders&#x27; phones</text>
<text class="tb" x="22" y="138" text-anchor="start">1  Make a key</text>
<text class="ts" x="22" y="154" text-anchor="start">16 random bytes, in the link</text>
<text class="ts" x="22" y="170" text-anchor="start">after # (the server makes it</text>
<text class="ts" x="22" y="186" text-anchor="start">for ride posts, assistant links)</text>
<text class="tb" x="22" y="214.0" text-anchor="start">2  Derive two values (HKDF)</text>
<text class="ts" x="22" y="230.0" text-anchor="start">Ride id: the name the server</text>
<text class="ts" x="22" y="246.0" text-anchor="start">knows the ride by</text>
<text class="ts" x="22" y="262.0" text-anchor="start">AES-256 key: stays on phones,</text>
<text class="ts" x="22" y="278.0" text-anchor="start">unless the server made it</text>
<text class="tb" x="22" y="306.0" text-anchor="start">3  Seal each position</text>
<text class="ts" x="22" y="322.0" text-anchor="start">Pad up to a multiple of its</text>
<text class="ts" x="22" y="338.0" text-anchor="start">size, encrypt (AES-GCM, fresh</text>
<text class="ts" x="22" y="354.0" text-anchor="start">nonce), bind in ride id and kind</text>
<text class="tb" x="22" y="382.0" text-anchor="start">4  Pause when it matters</text>
<text class="ts" x="22" y="398.0" text-anchor="start">After an hour in one spot,</text>
<text class="ts" x="22" y="414.0" text-anchor="start">or at your saved Home</text>
<text class="tb" x="277" y="138" text-anchor="start">Holds for 2 minutes</text>
<text class="ts" x="277" y="154" text-anchor="start">Ride id and sealed text only</text>
<text class="tb" x="277" y="182.0" text-anchor="start">Can see</text>
<text class="ts" x="277" y="198.0" text-anchor="start">Ride id, each phone&#x27;s random</text>
<text class="ts" x="277" y="214.0" text-anchor="start">code, timing, padded size,</text>
<text class="ts" x="277" y="230.0" text-anchor="start">which dot is the leader&#x27;s</text>
<text class="tb" x="277" y="258.0" text-anchor="start">Cannot see</text>
<text class="ts" x="277" y="274.0" text-anchor="start">The key, positions, alerts,</text>
<text class="ts" x="277" y="290.0" text-anchor="start">the leader&#x27;s live path</text>
<text class="tb" x="277" y="318.0" text-anchor="start">Refuses</text>
<text class="ts" x="277" y="334.0" text-anchor="start">Any position or alert that</text>
<text class="ts" x="277" y="350.0" text-anchor="start">is not encrypted</text>
<text class="tb" x="532" y="138" text-anchor="start">5  Read the link&#x27;s key</text>
<text class="ts" x="532" y="154" text-anchor="start">Same key, same ride id,</text>
<text class="ts" x="532" y="170" text-anchor="start">same AES key</text>
<text class="tb" x="532" y="198.0" text-anchor="start">6  Fetch sealed dots</text>
<text class="ts" x="532" y="214.0" text-anchor="start">by ride id</text>
<text class="tb" x="532" y="242.0" text-anchor="start">7  Open and check</text>
<text class="ts" x="532" y="258.0" text-anchor="start">Fails if the text was changed,</text>
<text class="ts" x="532" y="274.0" text-anchor="start">or came from another ride or kind</text>
<text class="tb" x="532" y="302.0" text-anchor="start">8  Draw the dots</text>
<text class="ts" x="532" y="318.0" text-anchor="start">GPS-accurate, with merged</text>
<text class="ts" x="532" y="334.0" text-anchor="start">alerts, on the map</text>
<path class="ar" d="M241,330 L263,330" marker-end="url(#ah-ride-seal)"/>
<path class="ar" d="M496,330 L518,330" marker-end="url(#ah-ride-seal)"/>
<rect class="bx" x="10" y="448" width="740" height="72" rx="6"/>
<text class="tb" x="26" y="472" text-anchor="start">Padded to multiples of</text>
<text class="ts" x="26" y="490" text-anchor="start">dot 128 B · alert 512 B · path 4,096 B,</text>
<text class="ts" x="26" y="506" text-anchor="start">so size gives away no role or alert kind</text>
<text class="tb" x="390" y="472" text-anchor="start">Who can read a ride</text>
<text class="ts" x="390" y="490" text-anchor="start">Anyone holding the whole link. A ride post&#x27;s link, and</text>
<text class="ts" x="390" y="506" text-anchor="start">one an AI assistant made, keep their key on the server.</text>
</svg>
</div>
<div class="fig-narrow">
<svg viewBox="0 0 320 1428" role="img" aria-labelledby="fig-ride-seal-n-t fig-ride-seal-n-d" focusable="false">
<title id="fig-ride-seal-n-t">How live ride sharing is encrypted</title>
<desc id="fig-ride-seal-n-d">Your phone, the RouteMaker server and riders&#x27; phones, in that order. The ride link carries a key after the #, which goes from your phone to riders by text or chat and is never sent to a server. Your phone: 1, makes a key of 16 random bytes (128 bits), except that the server makes the key for a ride post&#x27;s link and for one an AI assistant made; 2, derives from it, with HKDF, a ride id that the server knows the ride by and an AES-256 key that stays on phones unless the server made the key; 3, pads each position up to a whole multiple of its fixed size and encrypts it with AES-GCM and a fresh nonce, binding in the ride id and kind; 4, pauses after an hour in one spot or at your saved Home. The server holds the ride id and sealed text for 2 minutes. It can see the ride id, each phone&#x27;s random code, timing, the padded size and which dot is the leader&#x27;s. It cannot see the key, positions, alerts or the leader&#x27;s live path, and it refuses any position or alert that is not encrypted. Riders&#x27; phones: 5, read the same key from the link, giving the same ride id and AES key; 6, fetch the sealed dots by ride id; 7, open and check them, which fails if the text was changed or came from another ride or kind; 8, draw the dots, GPS-accurate, with merged alerts. Each is padded up to a whole multiple of its size: a dot 128 bytes, an alert 512, a path 4,096. Anyone holding the whole link can read a ride; a ride post&#x27;s link, and one an AI assistant made, keep their key on the server.</desc>
<defs><marker id="ah-ride-seal-n" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0,0 L10,5 L0,10 z"/></marker></defs>
<rect class="bxa" x="8" y="8" width="304" height="64" rx="6"/>
<text class="tb" x="160.0" y="35.5" text-anchor="middle">Ride link …#k=22-character key</text>
<text class="ts" x="160.0" y="55.5" text-anchor="middle">Browsers never send the part after #.</text>
<rect class="bxa" x="8" y="88" width="304" height="412" rx="6"/>
<text class="tb" x="160" y="114" text-anchor="middle">Your phone</text>
<text class="tb" x="22" y="142" text-anchor="start">1  Make a key</text>
<text class="ts" x="22" y="162" text-anchor="start">16 random bytes, in the link</text>
<text class="ts" x="22" y="182" text-anchor="start">after # (the server makes it</text>
<text class="ts" x="22" y="202" text-anchor="start">for ride posts, assistant links)</text>
<text class="tb" x="22" y="237.0" text-anchor="start">2  Derive two values (HKDF)</text>
<text class="ts" x="22" y="257.0" text-anchor="start">Ride id: the name the server</text>
<text class="ts" x="22" y="277.0" text-anchor="start">knows the ride by</text>
<text class="ts" x="22" y="297.0" text-anchor="start">AES-256 key: stays on phones,</text>
<text class="ts" x="22" y="317.0" text-anchor="start">unless the server made it</text>
<text class="tb" x="22" y="352.0" text-anchor="start">3  Seal each position</text>
<text class="ts" x="22" y="372.0" text-anchor="start">Pad up to a multiple of its</text>
<text class="ts" x="22" y="392.0" text-anchor="start">size, encrypt (AES-GCM, fresh</text>
<text class="ts" x="22" y="412.0" text-anchor="start">nonce), bind in ride id and kind</text>
<text class="tb" x="22" y="447.0" text-anchor="start">4  Pause when it matters</text>
<text class="ts" x="22" y="467.0" text-anchor="start">After an hour in one spot,</text>
<text class="ts" x="22" y="487.0" text-anchor="start">or at your saved Home</text>
<path class="ar" d="M160,504 L160,528" marker-end="url(#ah-ride-seal-n)"/>
<rect class="bx" x="8" y="532" width="304" height="332" rx="6"/>
<text class="tb" x="160" y="558" text-anchor="middle">RouteMaker server</text>
<text class="tb" x="22" y="586" text-anchor="start">Holds for 2 minutes</text>
<text class="ts" x="22" y="606" text-anchor="start">Ride id and sealed text only</text>
<text class="tb" x="22" y="641.0" text-anchor="start">Can see</text>
<text class="ts" x="22" y="661.0" text-anchor="start">Ride id, each phone&#x27;s random</text>
<text class="ts" x="22" y="681.0" text-anchor="start">code, timing, padded size,</text>
<text class="ts" x="22" y="701.0" text-anchor="start">which dot is the leader&#x27;s</text>
<text class="tb" x="22" y="736.0" text-anchor="start">Cannot see</text>
<text class="ts" x="22" y="756.0" text-anchor="start">The key, positions, alerts,</text>
<text class="ts" x="22" y="776.0" text-anchor="start">the leader&#x27;s live path</text>
<text class="tb" x="22" y="811.0" text-anchor="start">Refuses</text>
<text class="ts" x="22" y="831.0" text-anchor="start">Any position or alert that</text>
<text class="ts" x="22" y="851.0" text-anchor="start">is not encrypted</text>
<path class="ar" d="M160,868 L160,892" marker-end="url(#ah-ride-seal-n)"/>
<rect class="bxa" x="8" y="896" width="304" height="312" rx="6"/>
<text class="tb" x="160" y="922" text-anchor="middle">Riders&#x27; phones</text>
<text class="tb" x="22" y="950" text-anchor="start">5  Read the link&#x27;s key</text>
<text class="ts" x="22" y="970" text-anchor="start">Same key, same ride id,</text>
<text class="ts" x="22" y="990" text-anchor="start">same AES key</text>
<text class="tb" x="22" y="1025.0" text-anchor="start">6  Fetch sealed dots</text>
<text class="ts" x="22" y="1045.0" text-anchor="start">by ride id</text>
<text class="tb" x="22" y="1080.0" text-anchor="start">7  Open and check</text>
<text class="ts" x="22" y="1100.0" text-anchor="start">Fails if the text was changed,</text>
<text class="ts" x="22" y="1120.0" text-anchor="start">or came from another ride or kind</text>
<text class="tb" x="22" y="1155.0" text-anchor="start">8  Draw the dots</text>
<text class="ts" x="22" y="1175.0" text-anchor="start">GPS-accurate, with merged</text>
<text class="ts" x="22" y="1195.0" text-anchor="start">alerts, on the map</text>
<rect class="bx" x="8" y="1224" width="304" height="196" rx="6"/>
<text class="tb" x="22" y="1250" text-anchor="start">Padded to multiples of</text>
<text class="ts" x="22" y="1270" text-anchor="start">dot 128 B · alert 512 B ·</text>
<text class="ts" x="22" y="1290" text-anchor="start">path 4,096 B, so size gives</text>
<text class="ts" x="22" y="1310" text-anchor="start">away no role or alert kind</text>
<text class="tb" x="22" y="1342" text-anchor="start">Who can read a ride</text>
<text class="ts" x="22" y="1362" text-anchor="start">Anyone with the whole link. Ride</text>
<text class="ts" x="22" y="1382" text-anchor="start">posts and assistant links keep</text>
<text class="ts" x="22" y="1402" text-anchor="start">their key on the server.</text>
</svg>
</div>
<figcaption>Phones seal every dot, alert and path before it leaves; the server passes on sealed text it cannot read.</figcaption>
</figure>"""
