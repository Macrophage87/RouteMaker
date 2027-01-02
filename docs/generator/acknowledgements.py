"""Acknowledgements: every data source and open source project RouteMaker uses, with its license.
"""

import sources
from common import OPEN, VERSION, area_map, next_map, page
from figures import acknowledgements as fig

# Out here because Python 3.11, which CI runs, takes no nested quotes in an f-string.
MODELS_RATE = next_map("0.56.0", """They rate no street today. They estimate
junctions our raters have not reached. From the next map update they also estimate streets and side paths no rater has
read.""", "They estimate junctions, streets and side paths our raters have not reached.")

INTRO = f"""
<p class="lead">RouteMaker stands on other people's work: the volunteers who map the region in
OpenStreetMap, the public agencies that publish their data, the researchers whose methods it follows,
and the open source projects it is built from. Thank you.</p>

<div class="glance">
<h2 id="glance">At a glance</h2>
{fig.GLANCE_ACK}
<p>Every source below is listed with what RouteMaker uses it for and its license. The full record, with
dataset ids, download dates and checksums, is in
<a href="https://github.com/Macrophage87/RouteMaker/blob/v{VERSION}/docs/SOURCES.md">docs/SOURCES.md</a>.
The license texts of the software bundled into the app are in
<a href="/licenses.txt">Software licenses</a>.</p>
<p class="find"><strong>Looking for something else?</strong> How the data is used: <a href="/about/how-it-works.html">How RouteMaker works</a> and <a href="/about/architecture.html">Architecture</a>.</p>
</div>

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#data">Map and road data</a></li>
<li><a href="#download">Download our data</a></li>
<li><a href="#live">Live and transit data</a></li>
<li><a href="#swiftly">Terms for Swiftly's live times</a></li>
<li><a href="#software">Open source software</a></li>
<li><a href="#research">Research</a></li>
<li><a href="#notes">Notes</a></li>
</ul>
</nav>

"""

DATA = f"""<h2 id="data">Map and road data</h2>
<p>OpenStreetMap's volunteers draw the map; county, District and state agencies supply the ratings and street facts.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Map and road data">
<table>
<caption>Map and road data</caption>
<thead><tr><th scope="col">Source</th><th scope="col">What RouteMaker uses it for</th><th scope="col">License</th></tr></thead>
<tbody>
<tr><th scope="row"><a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a></th><td>Every road, path and place; the base of the whole map</td><td><a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a></td></tr>
<tr><th scope="row"><a href="https://download.geofabrik.de/">Geofabrik</a></th><td>Daily OpenStreetMap extracts for DC, Maryland, Delaware, Virginia, West Virginia, Pennsylvania, New Jersey, New York, the New England states and Florida</td><td>ODbL (OpenStreetMap data)</td></tr>
<tr><th scope="row"><a href="https://protomaps.com/">Protomaps</a></th><td>The base map, from OpenStreetMap and Natural Earth</td><td>ODbL; Natural Earth public domain</td></tr>
<tr><th scope="row"><a href="https://opendata.dc.gov/">Open Data DC</a> (DDOT, DC GIS)</th><td>Bicycle LTS 2020, Roadway Block (speeds, lanes, bike lanes, parking), traffic volume, traffic signals, Central Business District, Capitol grounds, metro stations, public bike racks, no-parking zones for shared e-bikes, the 2011 survey of the boundary stones, and the 2023 planimetric sidewalks and traffic barriers (widths and
railings for reviewed sidewalk ratings)</td><td><a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>, adapted</td></tr>
<tr><th scope="row"><a href="https://dcstones.org/">DC Stones</a> (Nation's Capital Boundary Stones Committee)</th><td>What stands at each DC boundary stone, and two stones' places</td><td>Facts, cited; each stone's card links its page</td></tr>
<tr><th scope="row"><a href="https://rh.dcgis.dc.gov/dcgis/rest/services/DDOT/PavementConditionIndex/FeatureServer/5">DDOT Pavement Condition Index</a></th><td>A small extra cost on rough DC streets, and the road panel's Pavement line</td><td>DC terms of use</td></tr>
<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=d6fda75b60964b36b3363f3a5858d6d5">DDOT Bus Lanes</a> and <a href="https://buspriority.ddot.dc.gov/pages/buslanes">DDOT's bus lane rules</a></th><td>{next_map("0.46.0", "From the next map update, bus lanes", "Bus lanes")} on DC streets, and that bikes may use them, in the road panel; information only, not part of the stress level</td><td>No license stated on the layer; used under the District's open data terms, pending confirmation</td></tr>
<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=fb903d1ffbc84b219bdb47629bd02b82">Montgomery County Planning Department</a></th><td>Bicycle Level of Traffic Stress; Rustic Roads for the Scenic layer</td><td>Open, with attribution</td></tr>
<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=fc3c7b650076475ba9a4b0232f6d8655">Maryland DOT State Highway Administration</a></th><td>Bicycle LTS 2022, traffic counts, traffic signals and flashing beacons, Scenic Byways, work zones</td><td>Maryland iMAP terms; work zones CC0</td></tr>
<tr><th scope="row"><a href="https://www.virginiaroads.org/">Virginia DOT</a></th><td>Speed limits, lane counts and traffic counts on state roads; traffic signals (a 2023 snapshot of its signal inventory, for comparison only); work zones through SmarterRoads</td><td>Provided for Virginia's official business; signals as provided, without guarantee; SmarterRoads use agreement</td></tr>
<tr><th scope="row"><a href="https://gis.penndot.gov/arcgis/rest/services/opendata">PennDOT</a></th><td>Speed limits, lanes, shoulders,
surfaces and traffic counts in Pennsylvania</td><td>PennDOT Open Data (no terms published)</td></tr>
<tr><th scope="row">New Jersey DOT (NJDOT)</th><td>Traffic counts in New Jersey</td><td>Provided without liability</td></tr>
<tr><th scope="row"><a href="https://catalog.dvrpc.org/">Delaware Valley Regional Planning Commission (DVRPC)</a></th><td>Speed
limits and traffic counts around Philadelphia and in South Jersey, read by our raters; linked, not included, in our data</td><td><a href="https://catalog.dvrpc.org/dvrpc_data_license.html">DVRPC's
data license</a>: credit required, no warranty</td></tr>
<tr><th scope="row"><a href="https://github.com/Macrophage87/RouteMaker/blob/v{VERSION}/src/routemaker/linked_sources.csv">City,
county and regional road records</a> in Pennsylvania and South Jersey</th><td>Speed limits, street widths, traffic counts
and speed humps, read by our raters; linked, not included, in our data</td><td>Each publisher's own; most state none</td></tr>
<tr><th scope="row"><a href="https://enterprise.firstmap.delaware.gov/arcgis/rest/services/Transportation">Delaware DOT (DelDOT)</a></th><td>Speed limits,
lanes, surfaces and traffic counts in Delaware; work zones</td><td>No license stated (<a href="https://opendatacouncil.delaware.gov/open-data-portal-terms-of-service/">Delaware's open data terms</a>); work zones CC0</td></tr>
<tr><th scope="row"><a href="https://gis.transportation.wv.gov/arcgis/rest/services/Roads_And_Highways/Publication_LRS/MapServer">West Virginia Division of Highways (WVDOH)</a></th><td>Speed limits,
lanes, surfaces and traffic counts in West Virginia</td><td>No license stated (<a href="https://transportation.wv.gov/disclaimers">disclaimer</a>)</td></tr>
<tr><th scope="row"><a href="https://www.alexandriava.gov/gis/open-data">City of Alexandria</a></th><td>Recorded speed limits; signalized intersections and HAWK signals (Smart Mobility Data)</td><td>CC0</td></tr>
<tr><th scope="row"><a href="https://data.baltimorecity.gov/">Open Baltimore</a></th><td>Bike facilities, truck and rush-hour routes, speed humps and planning stress ratings in Baltimore</td><td>Open under City Code</td></tr>
<tr><th scope="row"><a href="https://www.baltimorecity.gov/transportation/our-work/bike-baltimore/bike-and-scooter-parking">Baltimore City Department of Transportation</a></th><td>Bike racks in Baltimore (installed
racks, scooter corrals with bike racks and its 2021 inventory of public racks)</td><td>Public domain (Baltimore City Code)</td></tr>
<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=4a61f17ab4784202ae10d7d5fb3bf9de">Florida Department of Transportation</a></th><td>Southwest Florida: posted
speed limits, lane counts{next_map("0.53.0", "", ", bike lanes")} and traffic counts on state and larger county roads{next_map("0.53.0", " (and bike lanes, from the next map update)", "")}, from its Roadway Characteristics Inventory</td><td>Florida
public records, public domain; published with FDOT's no warranties and disclaimer of liability notice</td></tr>
<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=c0bbf975391043dc856b462088478f0e">Lee County</a> and
<a href="https://www.arcgis.com/home/item.html?id=aac0a6700a8f42398682e691de2f5348">Sarasota County</a>, Florida</th><td>{next_map("0.53.0", "From the next map update, speed", "Speed")}
limits where the state and OpenStreetMap have none</td><td>Florida public records, public domain</td></tr>
<tr><th scope="row"><a href="https://ca.dep.state.fl.us/arcgis/rest/services/OpenData/OGT/MapServer/3">Florida DEP, Office of Greenways and Trails</a></th><td>Southwest Florida:
which trails are open to bikes, and paved surfaces
OpenStreetMap lacks, from its Existing Trails layer</td><td>Florida public records, public
domain</td></tr>
<tr><th scope="row"><a href="https://www.arcgis.com/home/item.html?id=b7f8cb2a84ee42c4bab76549a5d6ec86">National
Park Service, National Capital Region</a></th><td>Which park roads in the Washington area are open to cars, for the
national park bike rule, from its NCR Road Centerlines layer</td><td>U.S. public domain (a federal work)</td></tr>
<tr><th scope="row"><a href="https://ridb.recreation.gov/">Recreation.gov</a></th><td>Federal campgrounds on the
Campsites layer. Data Source: Recreation.gov</td><td>Free with that credit</td></tr>
<tr><th scope="row"><a href="https://www.nps.gov/choh/planyourvisit/primitive-campsites.htm">National Park Service, C&amp;O
Canal</a>, <a href="https://gaptrail.org/amenities/">Great Allegheny Passage Conservancy</a> and
<a href="https://montourtrail.org/campsites/">Montour Trail Council</a></th><td>Fees, water and
limits of the trails' hiker-biker campsites</td><td>U.S. public domain (NPS); facts, linked (the others)</td></tr>
<tr><th scope="row"><a href="https://wilderness.net/">Wilderness Connect, University of Montana</a></th><td>Federal
Wilderness areas on the map</td><td>Free for any use; credit requested</td></tr>
<tr><th scope="row"><a href="https://doi.org/10.5066/P96WBCHS">U.S. Geological Survey, PAD-US 4.1</a></th><td>New York
State's wilderness in the Adirondacks and Catskills{area_map("upstate-new-york", ", once the map reaches upstate New York", "")}</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www.wikidata.org/">Wikidata</a></th><td>Which places to see show first, and the Wikipedia
link on a place's card</td><td>CC0</td></tr>
<tr><th scope="row"><a href="https://www.naturalearthdata.com/">Natural Earth</a></th><td>Shores outside the United States, past the
map's edge</td><td>Public domain</td></tr>
<tr><th scope="row"><a href="https://www.usgs.gov/3d-elevation-program">USGS 3D Elevation Program</a></th><td>Elevation, climbs, the Hills slider, contour lines</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www.fhwa.dot.gov/bridge/nbi.cfm">FHWA National Bridge Inventory</a></th><td>Sidewalk widths on bridges, for reviewed bridge sidewalk ratings</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://data.transportation.gov/d/42um-tgh5">Federal Highway Administration, HPMS 2024</a></th><td>{next_map("0.48.0", "From the next map update, traffic", "Traffic")} estimates on roads no agency counted, in the road panel; they never set a level by themselves, but the raters may weigh them; in New Jersey, speed limits and lanes too, where the map has none</td><td>U.S. government work, public domain</td></tr>
<tr><th scope="row"><a href="https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html">U.S. Census Bureau TIGER/Line</a></th><td>Urban areas (for default speeds), counties (for change reports), state and county lines (for the
areas of the fallback maps, the maps saved for offline use), and 2020 blocks' people and homes (for the road panel's Setting line, how built up a place is)</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www2.census.gov/geo/tiger/GENZ2023/shp/">U.S. Census Bureau cartographic boundary file</a></th><td>Places and counties, 2023, 1:500,000, with the 2020 population: the limits of the major cities, where signals take the cities' shorter waits. Places and Pennsylvania's county subdivisions, 2023: the towns
whose own 311 website takes a problem you log. Counties, 2023: the maps on <a href="/about/coverage.html">Where it works</a>. States, 2023: the shore past the map's edge. Counties, 2024: the metro areas our data download is split by{next_map("0.55.0", ", from the next map update", "")}</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://lehd.ces.census.gov/data/">U.S. Census Bureau LEHD Origin-Destination Employment Statistics (LODES)</a></th><td>Jobs per square mile, 2023, with homes per square mile from the 2020 Census: quoted in the Why line of a street with no traffic count, and, with the 2020 Census's people, the road panel's
Setting line</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www.mapillary.com/">Mapillary</a></th><td>Street photos in the road panel</td><td>CC BY-SA 4.0</td></tr>
<tr><th scope="row"><a href="https://greenway.org/">East Coast Greenway</a> and <a href="https://wiki.openstreetmap.org/wiki/WikiProject_U.S._Bicycle_Route_System">U.S. Bicycle Route System</a></th><td>Scenic layer routes, as mapped in OpenStreetMap</td><td>ODbL (OpenStreetMap data)</td></tr>
</tbody>
</table>
</div>

"""

DOWNLOAD = f"""<h2 id="download">Download our data</h2>
<p>Every road's stress rating and why, the reviewed rating rows, the long trails and bike parking, free for GIS:
<a href="https://github.com/Macrophage87/RouteMaker/releases?q=data-&amp;expanded=true">RouteMaker's data releases</a>
(GeoPackage, CSV and GeoJSON).</p><ul>
<li>A new set comes with each map update. The GeoPackage opens in QGIS and ArcGIS Pro; each CSV opens in a spreadsheet
(its first line is the license, so skip one line); the GeoJSON files suit web maps (every layer but the roads, which
are too large for it). The README in each download explains every field.</li>
<li>From the next data release, there is one set of files for each metro area and the
country around it.</li>
<li>From the next data release, each has a DOI on
<a href="https://zenodo.org/">Zenodo</a>, so you can cite the exact version. The release page links to it.</li>
<li>License: <a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a>, as it is built on OpenStreetMap:
credit the sources and share what you derive from it under the same license.</li>
<li>Each set also has our trained rating models. {MODELS_RATE}</li>
<li>Every level is RouteMaker's own, reviewed across the whole map. Each road says how its level was set and
whether each agency that rates it agrees (Maryland's State Highway Administration among them), and its Why note cites
their figures where they differ.</li>
<li>Linked rather than included as data, because we have no license to pass them on:
<a href="https://www.arcgis.com/home/item.html?id=77010abe7558425997b4fcdab02e2b64">Maryland's state traffic counts</a>,
<a href="https://www.arcgis.com/home/item.html?id=fc3c7b650076475ba9a4b0232f6d8655">Maryland's stress ratings</a> and
<a href="https://www.arcgis.com/home/item.html?id=dc571b56e48a4f4292986c97a119e88a">Maryland's scenic byways</a>, Arlington's
<a href="https://services1.arcgis.com/JrtUzVcH8S2wnzVH/arcgis/rest/services/Bike_Comfort_Index/FeatureServer/0">Bike
Comfort Index</a>{next_map("0.56.0", "", ", state and local road records with no open license (each release's sources.csv lists them)")}, Capital Bikeshare's trip data
(<a href="https://capitalbikeshare.com/data-license-agreement">its license</a> forbids it), and live closures, which
change by the hour.</li>
<li>Nothing from rides, riders or accounts is in it.</li>
</ul>
"""

LIVE = f"""<h2 id="live">Live and transit data</h2>
<p>Live closures, bikeshare, transit and park alerts come from the agencies that run them.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Live and transit data">
<table>
<caption>Live and transit data</caption>
<thead><tr><th scope="col">Source</th><th scope="col">What RouteMaker uses it for</th><th scope="col">License</th></tr></thead>
<tbody>
<tr><th scope="row"><a href="https://capitalbikeshare.com/system-data">Capital Bikeshare</a></th><td>Live docks, bikes and e-bikes; the link that opens its app at a dock; trip history, for the popular bike corridors on the map</td><td><a href="https://capitalbikeshare.com/data-license-agreement">Data License Agreement</a></td></tr>
<tr><th scope="row"><a href="https://pogoh.com/">POGOH</a></th><td>Live docks and bikes in Pittsburgh
(<a href="https://pittsburgh.publicbikesystem.net/customer/gbfs/v2/gbfs.json">live bikeshare feed, GBFS</a>)</td><td><a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></td></tr>
<tr><th scope="row"><a href="https://www.rideindego.com/">Indego</a></th><td>Live docks and bikes in Philadelphia
(<a href="https://gbfs.bcycle.com/2/bcycle_indego/gbfs.json">live bikeshare feed, GBFS</a>)</td><td>Public feed; no license stated</td></tr>
<tr><th scope="row"><a href="https://citibikenyc.com/">Citi Bike</a></th><td>Live docks and bikes in New York City, Jersey City and Hoboken
(<a href="https://gbfs.citibikenyc.com/gbfs/2.3/gbfs.json">live bikeshare feed, GBFS</a>)</td><td><a href="https://citibikenyc.com/data-sharing-policy">Data Use Policy</a></td></tr>
<tr><th scope="row"><a href="https://www.bluebikes.com/">Bluebikes</a></th><td>Live docks and bikes in and around Boston
(<a href="https://gbfs.bluebikes.com/gbfs/2.3/gbfs.json">live bikeshare feed, GBFS</a>)</td><td><a href="https://www.bluebikes.com/data-license-agreement">Data License Agreement</a></td></tr>
<tr><th scope="row"><a href="https://reddybikeshare.com/">Reddy Bikeshare</a></th><td>Live docks and bikes in Buffalo and Niagara Falls
(<a href="https://reddybikeshare.socialbicycles.com/opendata/gbfs.json">live bikeshare feed, GBFS</a>)</td><td>Public feed; no license stated</td></tr>
<tr><th scope="row"><a href="https://www.stonybrook.edu/mobility-and-parking/transportation/sustainability/bike-share.html">Wolf Ride</a></th><td>Live docks and bikes in Stony Brook
(<a href="https://stonybrook.publicbikesystem.net/customer/gbfs/v2/gbfs.json">live bikeshare feed, GBFS</a>)</td><td>Public feed; no license stated</td></tr>
<tr><th scope="row"><a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a></th><td>Where RVA Bike Share's docks are in Richmond, without live counts</td><td><a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a></td></tr>
<tr><th scope="row"><a href="https://data.bts.gov/d/7m5x-ubud">Bureau of Transportation Statistics</a></th><td>Where the docks are, without live counts, of Danville Rides, Chestertown Bike Share, SusqueCycle, Hershey Bike Share, Bike It Lancaster, WYOways and Meadville Bikeshare</td><td>Public domain</td></tr>
<tr><th scope="row"><a href="https://developer.wmata.com/">WMATA</a></th><td>Metro and Metrobus timetables, arrivals, incidents, elevator outages</td><td><a href="https://developer.wmata.com/license">Transit Data Terms of Use</a></td></tr>
<tr><th scope="row"><a href="https://www.mta.maryland.gov/developer-resources">Maryland Transit Administration</a></th><td>MARC, Light RailLink, Metro SubwayLink, LocalLink and Commuter Bus timetables; MARC's live arrivals; the others' where <a href="#swiftly">Swiftly</a> gives them to us</td><td><a href="https://www.mta.maryland.gov/terms-conditions">MTA terms</a></td></tr>
<tr><th scope="row"><a href="https://www.vre.org/">Virginia Railway Express</a></th><td>VRE timetables and live arrivals</td><td>VRE developer terms</td></tr>
<tr><th scope="row"><a href="https://www3.septa.org/developer/">SEPTA</a></th><td>Subway, trolley, bus and Regional Rail timetables, with live arrivals except on the L and B{next_map("0.53.0", ", once the Philadelphia area is on the map", "")}</td><td><a href="https://www3.septa.org/developer/">SEPTA's developer terms</a></td></tr>
<tr><th scope="row"><a href="https://developer.njtransit.com/">NJ TRANSIT</a></th><td>Train, light rail and bus timetables, and live train and bus arrivals, obtained from NJ TRANSIT{next_map("0.53.0", ", once the Philadelphia area is on the map", "")}; may not be real time</td><td><a href="https://developer.njtransit.com/terms/">NJ TRANSIT's developer terms</a></td></tr>
<tr><th scope="row"><a href="https://www.mta.info/developers">Metropolitan Transportation Authority</a></th><td>New York's subway, bus, LIRR and Metro-North timetables and live arrivals{area_map("new-york-city", ", once the map reaches New York", "")}; may not be real time</td><td><a href="https://www.mta.info/developers/terms-and-conditions">MTA's developer terms</a></td></tr>
<tr><th scope="row"><a href="https://www.mass.gov/massdot-developers-data-sources">MassDOT</a></th><td>Timetables and live arrivals of the MBTA and most Massachusetts agencies{area_map("new-england", ", once the map reaches New England", "")}</td><td><a href="https://www.mass.gov/doc/developers-license-agreement-11132009/download">MassDOT Developers License Agreement</a></td></tr>
<tr><th scope="row"><a href="https://www.pvta.com/">PVTA</a></th><td>Springfield's bus timetables{area_map("new-england", ", once the map reaches New England", "")}</td><td><a href="https://www.pvta.com/bus_service/real_time_data.php">PVTA's agreement</a></td></tr>
<tr><th scope="row"><a href="https://www.cttransit.com/about/developers">CTtransit</a></th><td>Connecticut's state bus and train timetables, and live bus arrivals{area_map("new-england", ", once the map reaches New England", "")}</td><td><a href="https://www.cttransit.com/about/developers/terms-of-use">CTtransit's terms</a></td></tr>
<tr><th scope="row"><a href="https://www.cdta.org/">CDTA</a></th><td>Albany's bus timetables{area_map("upstate-new-york", ", once the map reaches upstate New York", "")}</td><td>CDTA's developer license</td></tr>
<tr><th scope="row"><a href="https://github.com/Macrophage87/RouteMaker/blob/v{VERSION}/docs/SOURCES.md#added-2026-12-18-the-bus-agencies-and-pittsburghs-rail">Bus agencies, Pittsburgh Regional Transit, Hampton Roads Transit{next_map("0.53.0", " and, once the Philadelphia area is on the map, PATCO", " and PATCO")}</a></th><td>Bus, light rail,
subway and incline timetables, live arrivals where the agency publishes them, and bike rules; each plan names its
agency</td><td>Each agency's own; not yet read one by one</td></tr>
<tr><th scope="row"><a href="https://snow.dc.gov/">DC DPW plow routes and DDOT snow conditions</a></th><td>Which
DC streets the plows have finished in a storm</td><td>Public map service, no license stated</td></tr>
<tr><th scope="row"><a href="https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops">DDOT TOPS permits</a></th><td>Plan's Potential closures layer; a long permit that may close a road is a survey spot (a question riders are asked there), "Is this road closed?"</td><td>CC BY 4.0</td></tr>
<tr><th scope="row"><a href="https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/ProTrackPlusViews/MapServer/1">DDOT ProTrack+ capital projects</a></th><td>Plan's Potential closures layer</td><td>CC BY 4.0</td></tr>
<tr><th scope="row"><a href="https://www.dcwater.com/projects">DC Water active work zones</a></th><td>Plan's Potential closures layer</td><td>Public map service, no license stated</td></tr>
<tr><th scope="row"><a href="https://www.wsscwater.com/what-we-do/constructionin-your-neighborhood-map">WSSC Water main construction</a></th><td>Plan's Potential closures layer</td><td>Public map service, no license stated</td></tr>
<tr><th scope="row"><a href="https://data.imap.maryland.gov/datasets/maryland-road-closures">Maryland Road Closure Reporter (MDOT SHA)</a></th><td>Road closures posted by Maryland's counties and towns</td><td>Public MD iMAP service, no license stated</td></tr>
<tr><th scope="row"><a href="https://mpdc.dc.gov/newsroom">Metropolitan Police Department</a></th><td>Traffic advisories and road closures</td><td>Public notices</td></tr>
<tr><th scope="row"><a href="https://projects.ddot.dc.gov/">DDOT project traffic advisories</a></th><td>Closures on DDOT's big projects, read by hand from each project's advisories</td><td>Public notices</td></tr>
<tr><th scope="row"><a href="https://purplelinemd.com/updates">Purple Line construction updates</a></th><td>Closures for Purple Line construction, read by hand from its updates and notices</td><td>Public notices</td></tr>
<tr><th scope="row">Posted trail hours: <a href="https://nationalzoo.si.edu/visit/parking-directions">Smithsonian's National Zoo</a></th><td>When the Zoo Loop Trail is open, read by hand</td><td>Public notices</td></tr>
<tr><th scope="row"><a href="https://services1.arcgis.com/ioennV6PpG5Xodq0/arcgis/rest/services/Bicycle_Route_Classification/FeatureServer/0">Fairfax County bike map</a></th><td>Where to put survey spots: stretches where the county shows a bike lane and our map has none. Never a rating or map edit by itself</td><td>Linked; no license published</td></tr>
<tr><th scope="row"><a href="https://www.fairfaxcounty.gov/parks/park-alerts">Fairfax County Park Authority park alerts</a></th><td>Trail and bridge closures in Fairfax County's parks, read every hour from its alerts by a scheduled agent</td><td>Public notices</td></tr>
<tr><th scope="row"><a href="https://www7.montgomerycountymd.gov/arcgis/rest/services/DOT/Road_Closure_lines/MapServer/0">Montgomery County DOT road closures</a></th><td>Road closures on Montgomery County's roads</td><td>Public county map service, no license stated</td></tr>
<tr><th scope="row">Park agency trail alerts: <a href="https://www.novaparks.com/">NOVA Parks</a>, <a href="https://www.nps.gov/choh/planyourvisit/conditions.htm">C&amp;O Canal towpath conditions</a>, <a href="https://www.aacounty.org/recreation-parks/about-us/closings-cancellations">Anne Arundel County Recreation and Parks</a> and <a href="https://www.montgomeryparks.org/parks-and-trails/">Montgomery Parks</a> (its trail status line and each stream valley park's page), and <a
href="https://github.com/Macrophage87/RouteMaker/blob/v{VERSION}/docs/SOURCES.md">dozens more county, state, trail,
forest and road pages</a>, each read once the map reaches it</th><td>Trail closures, read every hour from their alerts by a scheduled agent</td><td>Public notices; the C&amp;O's are public domain</td></tr>
<tr><th scope="row"><a href="https://hsema.dc.gov/">DC HSEMA (AlertDC)</a></th><td>Emergency road closures, police activity and crash closures included</td><td>Public notices</td></tr>
<tr><th scope="row"><a href="https://montgomeryparks.org/deer-population-management-schedule-locations/">Montgomery Parks deer management</a></th><td>Park closures on deer management days</td><td>Public notices</td></tr>
<tr><th scope="row">U.S. Fish and Wildlife Service: <a href="https://www.fws.gov/refuge/patuxent-research">Patuxent Research Refuge</a> and <a href="https://www.fws.gov/refuge/blackwater">Blackwater National Wildlife Refuge</a></th><td>Patuxent's North Tract map, June 2026: evidence for the outline of the refuge's closed area, shaded on the map. Blackwater's page: closures, such as of its Wildlife Drive, read every hour by the closure agent</td><td>Public domain</td></tr>
<tr><th scope="row"><a href="https://www.anthropic.com/">Anthropic</a> (Claude)</th><td>The AI raters, the nightly re-rate agent and the hourly closure agent</td><td>Anthropic's API terms</td></tr>
<tr><th scope="row"><a href="https://overpass-api.de/">Overpass API</a></th><td>What is along each road the nightly re-rate agent rates, at most 150 roads a night</td><td>ODbL (OpenStreetMap data)</td></tr>
<tr><th scope="row"><a href="https://nominatim.openstreetmap.org/">OpenStreetMap Nominatim</a></th><td>Finding the places a closure page names, for the closure agent, at most one search a second</td><td>ODbL (OpenStreetMap data); Nominatim usage policy</td></tr>
<tr><th scope="row"><a href="https://www.nps.gov/subjects/developer/">National Park Service</a></th><td>Park alerts, shown as notes; the closure agent also reads every park's alerts in the map's areas each hour</td><td>Public domain</td></tr>
<tr><th scope="row">311 websites (<a href="https://311.dc.gov/citizen/s/">DC 311</a>, MC311, PGC311, Baltimore 311, My VDOT and others)</th><td>Problems you log for 311 and choose to report</td><td>Your report, pasted by you</td></tr>
<tr><th scope="row"><a href="https://more-mtb.org/">Mid-Atlantic Off-Road Enthusiasts (MORE)</a></th><td>Links to trail conditions</td><td>Links only</td></tr>
<tr><th scope="row">Florida trail land managers (<a href="https://crewtrust.org/">CREW Land &amp; Water Trust</a>, Florida State Parks, the Florida Forest Service, county and city parks, the National Park Service, FWC)</th><td>Links to trail descriptions and bike rules, Southwest Florida</td><td>Links only</td></tr>
<tr><th scope="row">Virginia trail land managers (<a href="https://www.dcr.virginia.gov/state-parks/">Virginia State
Parks</a>, Friends of James River Park, Albemarle County, the City of Charlottesville, UVA Facilities, James City
County, Frederick County, the U.S. Forest Service, Massanutten Resort)</th><td>Links to trail descriptions, Virginia beyond the DC area</td><td>Links only</td></tr>
<tr><th scope="row">Western Maryland, Pittsburgh, West Virginia, Delmarva and more Virginia trail land managers</th><td>Links
to trail descriptions</td><td>Links only</td></tr>
<tr><th scope="row"><a href="https://tidesandcurrents.noaa.gov/">NOAA tide predictions (Center for Operational Oceanographic Products and Services, CO-OPS)</a></th><td>Low tide
times, kept in the app for beach paths, which are off the map for now; and high and low tides near a route, in the ride
weather sheet</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www.weather.gov/documentation/services-web-api">National Weather Service API</a></th><td>Weather alerts along a route, each linked to the NWS page for the place, and the forecast heat (wet-bulb globe temperature, WBGT) and
chance of thunder</td><td>U.S. government open data</td></tr>
<tr><th scope="row"><a href="https://open-meteo.com/">Open-Meteo</a></th><td>Rain, thunderstorm and wind forecast along a route, in 15-minute steps from NOAA's models, and the hourly
forecast (temperature, rain, snow, wind, drying) for the ride weather sheet</td><td><a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></td></tr>
<tr><th scope="row"><a href="https://developer.garmin.com/gc-developer-program/enterprise/courses-api/">Garmin Connect Developer Program, Courses API</a></th><td>Send to Garmin: courses you choose, sent to your Garmin Connect account</td><td>Garmin Connect Developer Program agreement</td></tr>
<tr><th scope="row"><a href="https://cloud-api.wahooligan.com/">Wahoo Fitness Cloud API</a></th><td>Send to Wahoo: routes you choose, sent to your Wahoo app</td><td>Wahoo API agreement</td></tr>
</tbody>
</table>
</div>

"""

SOFTWARE = """<h2 id="software">Open source software</h2>
<p>RouteMaker is built from open source projects: the router, the map library, the database and more.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Open source software">
<table>
<caption>Open source software</caption>
<thead><tr><th scope="col">Project</th><th scope="col">Role in RouteMaker</th><th scope="col">License</th></tr></thead>
<tbody>
<tr><th scope="row"><a href="https://github.com/valhalla/valhalla">Valhalla</a></th><td>Routing engine and graph builder</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://www.postgresql.org/">PostgreSQL</a> and <a href="https://postgis.net/">PostGIS</a></th><td>Database, spatial queries, stress vector tiles</td><td>PostgreSQL license; GPL 2</td></tr>
<tr><th scope="row"><a href="https://www.djangoproject.com/">Django</a> and <a href="https://django-ninja.dev/">Django Ninja</a></th><td>App server and API</td><td>BSD-3-Clause; MIT</td></tr>
<tr><th scope="row"><a href="https://procrastinate.readthedocs.io/">Procrastinate</a></th><td>Background jobs, such as reading closures every hour</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://www.psycopg.org/">Psycopg</a></th><td>Database driver</td><td>LGPL 3</td></tr>
<tr><th scope="row"><a href="https://osmcode.org/">Osmium and PyOsmium</a></th><td>Reading, merging and clipping OpenStreetMap</td><td>GPL 3 (tool); BSD-2-Clause (PyOsmium)</td></tr>
<tr><th scope="row"><a href="https://shapely.readthedocs.io/">Shapely</a></th><td>Geometry in the rebuild</td><td>BSD-3-Clause</td></tr>
<tr><th scope="row"><a href="https://gdal.org/">GDAL</a></th><td>Elevation and contour lines</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://github.com/komoot/photon">Photon</a></th><td>Place search</td><td>Apache 2.0</td></tr>
<tr><th scope="row"><a href="https://github.com/openstreetmap/id-tagging-schema">iD tagging schema</a></th><td>Some of the words the search knows for kinds of place</td><td>ISC</td></tr>
<tr><th scope="row"><a href="https://memcached.org/">memcached</a></th><td>The shared route-answer cache on the beta server</td><td>BSD-3-Clause</td></tr>
<tr><th scope="row"><a href="https://caddyserver.com/">Caddy</a></th><td>Web server</td><td>Apache 2.0</td></tr>
<tr><th scope="row"><a href="https://github.com/microsoft/LightGBM">LightGBM</a></th><td>Training our rating models</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://gunicorn.org/">Gunicorn</a></th><td>Runs the app server</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://react.dev/">React</a></th><td>The app's interface</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://maplibre.org/">MapLibre GL JS</a></th><td>Draws the map</td><td>BSD-3-Clause</td></tr>
<tr><th scope="row"><a href="https://github.com/protomaps/PMTiles">PMTiles</a> and <a href="https://github.com/protomaps/basemaps">Protomaps basemaps</a></th><td>Single-file map archives and the base map style</td><td>BSD-3-Clause</td></tr>
<tr><th scope="row"><a href="https://vite.dev/">Vite</a> and <a href="https://www.typescriptlang.org/">TypeScript</a></th><td>Building the app</td><td>MIT; Apache 2.0</td></tr>
<tr><th scope="row"><a href="https://github.com/kazuhikoarase/qrcode-generator">qrcode-generator</a></th><td>QR codes for shared routes</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://github.com/perezd/murmurhash-js">murmurhash-js</a></th><td>Inside MapLibre</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://capacitorjs.com/">Capacitor</a></th><td>The Android app shell, with community plugins for background location and speech</td><td>MIT</td></tr>
<tr><th scope="row"><a href="https://www.docker.com/">Docker</a></th><td>Packaging and running every service</td><td>Apache 2.0</td></tr>
<tr><th scope="row"><a href="https://www.brailleinstitute.org/freefont/">Atkinson Hyperlegible</a></th><td>The app's font, designed for low-vision readers by the Braille Institute</td><td>SIL Open Font License 1.1</td></tr>
<tr><th scope="row"><a href="https://github.com/googlefonts/atkinson-hyperlegible-next">Atkinson Hyperlegible Next</a></th><td>The street names on the map, with Noto Sans from the Protomaps base map filling any letters it lacks</td><td>SIL Open Font License 1.1</td></tr>
<tr><th scope="row"><a href="https://github.com/googlefonts/noto-emoji">Noto Emoji</a></th><td>The skull and crossbones marking Avoid-rated junctions, and the icons for route notes and stops</td><td>Apache 2.0</td></tr>
<tr><th scope="row"><a href="https://modelcontextprotocol.io/">Model Context Protocol</a></th><td>How AI assistants talk to RouteMaker</td><td>Open specification</td></tr>
</tbody>
</table>
</div>
<p>RouteMaker itself is open source under the MIT license:
<a href="https://github.com/Macrophage87/RouteMaker">github.com/Macrophage87/RouteMaker</a>.</p>

"""

SWIFTLY = f"""<h2 id="swiftly">Terms for Swiftly's live times</h2>{OPEN}
<p>Live times for Baltimore's Light RailLink, Metro SubwayLink, LocalLink and Commuter Bus, and for RTA Central
Maryland, show where Swiftly, Inc. gives them to us; otherwise you see the schedule. By using them you agree to these terms:</p><ul>
<li>Use them only in RouteMaker, for your own trips, and lawfully.</li>
<li>Don't sell, lease, share, transfer, sublicense, copy, download, scrape, translate, change or reverse-engineer them,
charge for them, remove their notices, combine them with Swiftly data from elsewhere, use them to compete with Swiftly,
or disrupt its service.</li>
<li>They come "as is" and may be wrong or late. There is no warranty of any kind, including of merchantability, fitness
for a particular purpose or non-infringement.</li>
<li>As far as the law allows, Swiftly, its licensors and RouteMaker are not liable for wrong or lost data, the cost of
a substitute, indirect losses such as lost profits, or anything beyond their control, nor for more than $500 in all.</li>
</ul>

"""

RESEARCH = f"""<h2 id="research">Research</h2>
<p>The Level of Traffic Stress method and the bicycle flow studies RouteMaker builds on.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Research the methods build on">
<table>
<caption>Research the methods build on</caption>
<thead><tr><th scope="col">Work</th><th scope="col">What it informs</th></tr></thead>
<tbody>
<tr><th scope="row">{sources.cite_all(("mekuria",))}</th><td>The Level of Traffic Stress scale</td></tr>
<tr><th scope="row">{sources.cite_all(("furth",))}</th><td>The guideline's starting tables</td></tr>
<tr><th scope="row">{sources.cite_all(("odot_apm",))}</th><td>Crossings and left turns</td></tr>
<tr><th scope="row">{sources.cite_all(("moco_appd",))}</th><td>Local LTS practice</td></tr>
<tr><th scope="row">{sources.cite("mdot_lts_method")}</th><td>Reading Maryland's ratings</td></tr>
<tr><th scope="row">{sources.cite_all(("broach",))}</th><td>How riders trade distance for comfort; junction costs</td></tr>
<tr><th scope="row">{sources.cite_all(("zimmermann",))}</th><td>Route choice and turn costs</td></tr>
<tr><th scope="row">{sources.cite_all(("skov",))}</th><td>Turns and route choice in Copenhagen</td></tr>
<tr><th scope="row">{sources.cite_all(("caviedes",))}</th><td>Stress at rush hour</td></tr>
<tr><th scope="row">{sources.cite_all(("fajans",))}</th><td>The time a stop sign costs a rider</td></tr>
<tr><th scope="row">{sources.cite_all(("hcm6",))}</th><td>Waiting for a gap in a busier road</td></tr>
<tr><th scope="row">{sources.cite_all(("furth2026",))} Submitted to the Journal of Transport Geography (manuscript JTRG-D-26-01066); not yet published.</th><td>The wait for a gap, and blind entry at side path crossings, for our junction raters</td></tr>
<tr><th scope="row">{sources.cite("harvey")}</th><td>Why LTS levels are never averaged</td></tr>
<tr><th scope="row">{sources.cite("nchrp766")}</th><td>Lane, parking and door-zone widths in the Mass Ride model. The bicycle-flow studies behind Mass Ride capacity are in <a href="/about/mass-ride.html#sources">Mass Ride's sources</a></td></tr>
</tbody>
</table>
</div>

"""

NOTES = f"""<h2 id="notes">Notes</h2>
<p>How credit is given, and why some data is cited but not credited.</p><ul>
<li>RouteMaker is an independent project. It is not affiliated with or endorsed by any agency,
transit system or bikeshare operator listed here.</li>
<li>Map data © OpenStreetMap contributors, available under the Open Database License. Where RouteMaker
adapts agency data (for example, matching DC's street records onto OpenStreetMap roads), the credit
says "adapted".</li>
<li>Data we only compare against or cite is not listed, because none of it is copied in or published. Arlington's
Bike Comfort Index is cited, not credited: where our review rates an Arlington street differently, the road
panel's Why note says what the index calls it and why ours differs. Every Arlington
street the index rates ends its Why line with the index's level, where it agrees too. Arlington's terms are still
pending. The index's method: {sources.cite_all(("arlington_bci",))}</li>
</ul>
"""

html = page(
    "acknowledgements",
    "Acknowledgements",
    "The data sources, open source projects and research RouteMaker is built on, with links and licenses.",
    "".join([
        INTRO,
        DATA,
        DOWNLOAD,
        LIVE,
        SWIFTLY,
        SOFTWARE,
        RESEARCH,
        NOTES,
    ]),
)
