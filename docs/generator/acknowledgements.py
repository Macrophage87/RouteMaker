import common
from common import V11, page, table
import glance

# v0.11.0 (#352): the popular bike corridors are modeled from the trip history.
TRIPS = "; trip history (from the next map update), for the popular bike corridors on the map" if V11 else ""


def a(url, label=None):
    return f'<a href="{url}">{label or url.split("//", 1)[1].split("/", 1)[0]}</a>'


data = table(
    "Map and road data",
    ["Source", "What RouteMaker uses it for", "License"],
    [
        [a("https://www.openstreetmap.org/copyright", "OpenStreetMap contributors"), "Every road, path and place; the base of the whole map", a("https://opendatacommons.org/licenses/odbl/1-0/", "ODbL 1.0")],
        [a("https://download.geofabrik.de/", "Geofabrik"), "Daily OpenStreetMap extracts for DC, Maryland, Virginia and West Virginia", "ODbL (OpenStreetMap data)"],
        [a("https://protomaps.com/", "Protomaps"), "The base map, from OpenStreetMap and Natural Earth", "ODbL; Natural Earth public domain"],
        [a("https://opendata.dc.gov/", "Open Data DC") + " (DDOT, DC GIS)", "Bicycle LTS 2020, Roadway Block (speeds, lanes, bike lanes, parking), traffic volume, traffic signals, Central Business District, Capitol grounds, metro stations" + (", public bike racks" if common.V170 else ""), a("https://creativecommons.org/licenses/by/4.0/", "CC BY 4.0") + ", adapted"],
        [a("https://rh.dcgis.dc.gov/dcgis/rest/services/DDOT/PavementConditionIndex/FeatureServer/5", "DDOT Pavement Condition Index"), "A small extra cost on rough DC streets", "DC terms of use"],
        [a("https://www.arcgis.com/home/item.html?id=d6fda75b60964b36b3363f3a5858d6d5", "DDOT Bus Lanes") + " and " + a("https://buspriority.ddot.dc.gov/pages/buslanes", "DDOT's bus lane rules"), "Bus lanes on DC streets, and that bikes may use them, in the road panel; information only, not part of the stress level", "No license stated on the layer; used under the District's open data terms, pending confirmation"],
        [a("https://www.arcgis.com/home/item.html?id=fb903d1ffbc84b219bdb47629bd02b82", "Montgomery County Planning Department"), "Bicycle Level of Traffic Stress; Rustic Roads for the Scenic layer", "Open, with attribution"],
        [a("https://www.arcgis.com/home/item.html?id=fc3c7b650076475ba9a4b0232f6d8655", "Maryland DOT State Highway Administration"), "Bicycle LTS 2022, traffic counts, traffic signals and flashing beacons, Scenic Byways, work zones", "Maryland iMAP terms; work zones CC0"],
        [a("https://www.virginiaroads.org/", "Virginia DOT"), "Traffic counts; traffic signals (HMMS 2023 snapshot, for comparison only); work zones through SmarterRoads", "Open; signals as provided, without guarantee; SmarterRoads use agreement"],
        [a("https://www.alexandriava.gov/gis/open-data", "City of Alexandria"), "Recorded speed limits; signalised intersections and HAWK signals (Smart Mobility Data)", "CC0"],
        [a("https://data.baltimorecity.gov/", "Open Baltimore"), "Bike facilities in Baltimore", "Open under City Code"],
        [a("https://www.usgs.gov/3d-elevation-program", "USGS 3D Elevation Program"), "Elevation, climbs, the Hills slider, contour lines", "U.S. public domain"],
        [a("https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html", "U.S. Census Bureau TIGER/Line"), "Urban areas (for default speeds) and counties (for change reports)", "U.S. public domain"],
        [a("https://www.mapillary.com/", "Mapillary"), "Street photos in the road panel", "CC BY-SA 4.0"],
        [a("https://greenway.org/", "East Coast Greenway") + " and " + a("https://wiki.openstreetmap.org/wiki/WikiProject_U.S._Bicycle_Route_System", "U.S. Bicycle Route System"), "Scenic layer routes, as mapped in OpenStreetMap", "ODbL (OpenStreetMap data)"],
    ],
)

live = table(
    "Live and transit data",
    ["Source", "What RouteMaker uses it for", "License"],
    [
        [a("https://capitalbikeshare.com/system-data", "Capital Bikeshare"), "Live docks, bikes and e-bikes" + TRIPS, a("https://capitalbikeshare.com/data-license-agreement", "Data License Agreement")],
        [a("https://developer.wmata.com/", "WMATA"), "Metro and Metrobus timetables, arrivals, incidents, elevator outages", a("https://developer.wmata.com/license", "Transit Data Terms of Use")],
        [a("https://www.mta.maryland.gov/developer-resources", "Maryland Transit Administration"), "MARC, Light RailLink and Metro SubwayLink timetables", a("https://www.mta.maryland.gov/terms-conditions", "MTA terms")],
        [a("https://www.vre.org/", "Virginia Railway Express"), "VRE timetables", "VRE developer terms"],
        [a("https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops", "DDOT TOPS permits"), "Plan's Potential closures layer" if common.V170 else "Plan's DC permits layer", "CC BY 4.0"],
    ] + ([
        # v0.17.0 (#853): planned work for the Potential closures layer.
        [a("https://opendata.dc.gov/", "DDOT ProTrack+ capital projects"), "Plan's Potential closures layer", "CC BY 4.0"],
        [a("https://www.dcwater.com/projects", "DC Water active work zones"), "Plan's Potential closures layer", "Public map service, no license stated"],
        [a("https://www.wsscwater.com/what-we-do/constructionin-your-neighborhood-map", "WSSC Water main construction"), "Plan's Potential closures layer", "Public map service, no license stated"],
    ] if common.V170 else []) + [
    ] + ([
        # v0.17.0 (#857): county and town closures, routed round.
        [a("https://data.imap.maryland.gov/datasets/maryland-road-closures", "Maryland Road Closure Reporter (MDOT SHA)"), "Road closures posted by Maryland's counties and towns", "Public MD iMAP service, no license stated"],
    ] if common.V170 else []) + [
        [a("https://mpdc.dc.gov/newsroom", "Metropolitan Police Department"), "Traffic advisories and road closures", "Public notices"],
    # v0.12.4 (#500): DDOT's project advisories, read by hand.
    ] + ([[a("https://projects.ddot.dc.gov/", "DDOT project traffic advisories"), "Closures on DDOT's big projects, read by hand from each project's advisories", "Public notices"]] if common.DDOT_ADV else []) + ([
        # v0.13.0 (#570): the Purple Line's construction updates, read by hand.
        [a("https://purplelinemd.com/updates", "Purple Line construction updates"), "Closures for Purple Line construction, read by hand from its updates and notices", "Public notices"]] if common.PURPLE else []) + [
        [a("https://hsema.dc.gov/", "DC HSEMA (AlertDC)"), "Emergency road closures", "Public notices"],
        [a("https://www.nps.gov/subjects/developer/", "National Park Service"), "Park alerts, shown as notes", "Public domain"],
        ["311 websites (" + a("https://311.dc.gov/citizen/s/", "DC 311") + ", MC311, PGC311, Baltimore 311, My VDOT and others)", "Problems you log for 311 and choose to report", "Your report, pasted by you"],
        [a("https://more-mtb.org/", "Mid-Atlantic Off-Road Enthusiasts (MORE)"), "Links to trail conditions", "Links only"],
        ["Florida trail land managers (" + a("https://crewtrust.org/", "CREW Land &amp; Water Trust") + ", Florida State Parks, the Florida Forest Service, county and city parks, the National Park Service, FWC)", "Links to trail descriptions and bike rules, Southwest Florida", "Links only"],
    ] + ([[a("https://www.weather.gov/documentation/services-web-api", "National Weather Service API"), "Weather alerts along a route, each linked to the NWS page for the place", "U.S. government open data"],
          [a("https://open-meteo.com/", "Open-Meteo"), "Rain forecast along a route, in 15-minute steps from NOAA's HRRR model", a("https://creativecommons.org/licenses/by/4.0/", "CC BY 4.0")]] if common.V121 else []) + ([[a("https://developer.garmin.com/gc-developer-program/courses-api/", "Garmin Connect Developer Program, Courses API"), "Send to Garmin: courses you choose, sent to your Garmin Connect account", "Garmin Connect Developer Program agreement"]] if common.V12 else []) + ([[a("https://cloud-api.wahooligan.com/", "Wahoo Fitness Cloud API"), "Send to Wahoo: routes you choose, sent to your Wahoo app", "Wahoo API agreement"]] if common.WAHOO else []),
)

software = table(
    "Open source software",
    ["Project", "Role in RouteMaker", "License"],
    [
        [a("https://github.com/valhalla/valhalla", "Valhalla"), "Routing engine and graph builder", "MIT"],
        [a("https://www.postgresql.org/", "PostgreSQL") + " and " + a("https://postgis.net/", "PostGIS"), "Database, spatial queries, stress vector tiles", "PostgreSQL license; GPL 2"],
        [a("https://www.djangoproject.com/", "Django") + " and " + a("https://django-ninja.dev/", "Django Ninja"), "App server and API", "BSD-3-Clause; MIT"],
        [a("https://procrastinate.readthedocs.io/", "Procrastinate"), "Background jobs and the weekly rebuild", "MIT"],
        [a("https://www.psycopg.org/", "Psycopg"), "Database driver", "LGPL 3"],
        [a("https://osmcode.org/", "Osmium and PyOsmium"), "Reading, merging and clipping OpenStreetMap", "GPL 3 (tool); BSD-2-Clause (PyOsmium)"],
        [a("https://shapely.readthedocs.io/", "Shapely"), "Geometry in the rebuild", "BSD-3-Clause"],
        [a("https://gdal.org/", "GDAL"), "Elevation and contour lines", "MIT"],
        [a("https://github.com/komoot/photon", "Photon"), "Place search", "Apache 2.0"],
        [a("https://caddyserver.com/", "Caddy"), "Web server", "Apache 2.0"],
        [a("https://gunicorn.org/", "Gunicorn"), "Runs the app server", "MIT"],
        [a("https://react.dev/", "React"), "The app's interface", "MIT"],
        [a("https://maplibre.org/", "MapLibre GL JS"), "Draws the map", "BSD-3-Clause"],
        [a("https://github.com/protomaps/PMTiles", "PMTiles") + " and " + a("https://github.com/protomaps/basemaps", "Protomaps basemaps"), "Single-file map archives and the base map style", "BSD-3-Clause"],
        [a("https://vite.dev/", "Vite") + " and " + a("https://www.typescriptlang.org/", "TypeScript"), "Building the app", "MIT; Apache 2.0"],
        [a("https://github.com/kazuhikoarase/qrcode-generator", "qrcode-generator"), "QR codes for shared routes", "MIT"],
        [a("https://github.com/perezd/murmurhash-js", "murmurhash-js"), "Inside MapLibre", "MIT"],
        [a("https://capacitorjs.com/", "Capacitor"), "The Android app shell, with community plugins for background location and speech", "MIT"],
        [a("https://www.docker.com/", "Docker"), "Packaging and running every service", "Apache 2.0"],
        [a("https://www.brailleinstitute.org/freefont/", "Atkinson Hyperlegible"), "The app's font, designed for low-vision readers by the Braille Institute", "SIL Open Font License 1.1"],
        [a("https://github.com/googlefonts/atkinson-hyperlegible-next", "Atkinson Hyperlegible Next"), "The street names on the map, with Noto Sans from the Protomaps base map filling any letters it lacks", "SIL Open Font License 1.1"],
        [a("https://github.com/googlefonts/noto-emoji", "Noto Emoji"), "The skull and crossbones marking Avoid-rated junctions", "Apache 2.0"],
        [a("https://modelcontextprotocol.io/", "Model Context Protocol"), "How AI assistants talk to RouteMaker", "Open specification"],
    ],
)

research = table(
    "Research the methods build on",
    ["Work", "What it informs"],
    [
        [a("https://transweb.sjsu.edu/sites/default/files/1005-low-stress-bicycling-network-connectivity.pdf", "Mekuria, Furth and Nixon (2012), Mineta Transportation Institute"), "The Level of Traffic Stress scale"],
        [a("https://peterfurth.sites.northeastern.edu/level-of-traffic-stress/", "Peter Furth, LTS criteria 2.0 and 2.2"), "The formula's tables"],
        [a("https://www.oregon.gov/odot/Planning/Documents/APMv2_Ch14.pdf", "Oregon DOT Analysis Procedures Manual, chapter 14"), "Crossings and left turns"],
        [a("https://montgomeryplanning.org/wp-content/uploads/2017/11/Appendix-D.pdf", "Montgomery County Bicycle Master Plan, Appendix D"), "Local LTS practice"],
        [a("https://www.mdot.maryland.gov/OPCP/MDOT_LTS_Metadata_Methodology_Full.pdf", "MDOT LTS methodology"), "Reading Maryland's ratings"],
        [a("https://ppms.trec.pdx.edu/media/1307553839HIVYEAW.pdf", "Broach, Dill and Gliebe (2012)"), "How riders trade distance for comfort; junction costs"],
        [a("https://doi.org/10.1016/j.trc.2016.12.009", "Zimmermann, Mai and Frejinger (2017)"), "Route choice and turn costs"],
        [a("https://repository.up.ac.za/bitstream/handle/2263/65159/SkovPetersen_How_2018.pdf?sequence=1", "Skov-Petersen and others (2018)"), "Turns and route choice in Copenhagen"],
        [a("https://doi.org/10.1016/j.trf.2018.06.032", "Caviedes and Figliozzi (2018)"), "Stress at rush hour"],
        [a("https://www.accessmagazine.org/spring-2001/bicyclists-hate-stop-signs", "Fajans and Curry (2001)"), "The time a stop sign costs a rider"],
        [a("https://www.trb.org/Main/Blurbs/175169.aspx", "Highway Capacity Manual, 6th edition (2016)"), "Waiting for a gap in a busier road"],
        [a("https://transweb.sjsu.edu/sites/default/files/1711-Fang-Bicycle-Level-of-Stress-Crowdsourced-Route-Satisfaction.pdf", "Harvey, Fang and Rodriguez (2019)"), "Why LTS levels are never averaged"],
        [a("https://doi.org/10.17226/22350", "NCHRP Report 766 and the bicycle-flow studies"), "Mass Ride capacity"],
    ],
)

body = f"""
<p class="lead">RouteMaker stands on other people's work: the volunteers who map the region in
OpenStreetMap, the public agencies that publish their data, the researchers whose methods it follows,
and the open source projects it is built from. Thank you.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{glance.acknowledgements()}
<p>Every source below is listed with what RouteMaker uses it for and its license. The full record, with
dataset ids, download dates and checksums, is in
<a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/SOURCES.md">docs/SOURCES.md</a>.
The license texts of the software bundled into the app are in
<a href="/licenses.txt">Software licenses</a>.</p>
<p class="find"><strong>Looking for something else?</strong> How the data is used: <a href="/about/how-it-works.html">How RouteMaker works</a> and <a href="/about/architecture.html">Architecture</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#data">Map and road data</a></li>
<li><a href="#live">Live and transit data</a></li>
<li><a href="#software">Open source software</a></li>
<li><a href="#research">Research</a></li>
<li><a href="#notes">Notes</a></li>
</ul>
</nav>

<h2 id="data">Map and road data</h2>
<p>OpenStreetMap's volunteers draw the map; county, District and state agencies supply the ratings and street facts.</p>
{data}

<h2 id="live">Live and transit data</h2>
<p>Live closures, bikeshare, transit and park alerts come from the agencies that run them.</p>
{live}

<h2 id="software">Open source software</h2>
<p>RouteMaker is built from open source projects: the router, the map library, the database and more.</p>
{software}
<p>RouteMaker itself is open source under the MIT license:
<a href="https://github.com/Macrophage87/RouteMaker">github.com/Macrophage87/RouteMaker</a>.</p>

<h2 id="research">Research</h2>
<p>The Level of Traffic Stress method and the bicycle flow studies RouteMaker builds on.</p>
{research}

<h2 id="notes">Notes</h2>
<ul>
<li>RouteMaker is an independent project. It is not affiliated with or endorsed by any agency,
transit system or bikeshare operator listed here.</li>
<li>Map data © OpenStreetMap contributors, available under the Open Database License. Where RouteMaker
adapts agency data (for example, matching DC's street records onto OpenStreetMap roads), the credit
says "adapted".</li>
<li>Data used only for comparison inside the project, such as Arlington's comfort map, is not listed
because it is not shown or used for routing.</li>
</ul>
"""

html = page(
    "acknowledgements", "Acknowledgements",
    "The data sources, open source projects and research RouteMaker is built on, with links and licenses.",
    body,
)
