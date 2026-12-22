"""The help pages' sources.

REGISTRY (below) is the one source of citations for v0.43.0 and later, printed by `cite` and
`cite_all`. ENTRIES (the legacy list just after this) stays only so builds before v0.43.0 stay
byte-identical; do not add to it.
"""

ENTRIES = [
    ("mekuria", 'Mekuria, Furth and Nixon, "Low-Stress Bicycling and Network Connectivity", Mineta Transportation Institute Report 11-19 (2012). <a href="https://transweb.sjsu.edu/sites/default/files/1005-low-stress-bicycling-network-connectivity.pdf">transweb.sjsu.edu</a>'),
    ("furth", 'Peter G. Furth, Level of Traffic Stress criteria, version 2.0 (2017) and the tables of version 2.2 (2022). <a href="https://peterfurth.sites.northeastern.edu/level-of-traffic-stress/">peterfurth.sites.northeastern.edu</a>; <a href="https://bpb-us-e1.wpmucdn.com/sites.northeastern.edu/dist/e/618/files/2014/05/LTS-Tables-v2.2.pdf">LTS tables v2.2 (PDF)</a>'),
    ("moco", 'Montgomery County Planning Department, Bicycle Level of Traffic Stress (dataset, ArcGIS item fb903d1ffbc84b219bdb47629bd02b82), and Bicycle Master Plan, Appendix D. <a href="https://www.arcgis.com/home/item.html?id=fb903d1ffbc84b219bdb47629bd02b82">arcgis.com</a>; <a href="https://montgomeryplanning.org/wp-content/uploads/2017/11/Appendix-D.pdf">Appendix D (PDF)</a>'),
    ("ddot", 'District Department of Transportation, Bicycle Level of Traffic Stress (2020) and Roadway Block (item 6fcba8618ae744949630da3ea12d90eb), Open Data DC, CC BY 4.0. <a href="https://opendata.dc.gov/">opendata.dc.gov</a>'),
    ("mdot", 'Maryland Department of Transportation State Highway Administration, Maryland Bicycle Level of Traffic Stress (2022, ArcGIS item fc3c7b650076475ba9a4b0232f6d8655), and "Bicycle Level of Traffic Stress (LTS) Metadata and Methodology". <a href="https://www.arcgis.com/home/item.html?id=fc3c7b650076475ba9a4b0232f6d8655">arcgis.com</a>; <a href="https://www.mdot.maryland.gov/OPCP/MDOT_LTS_Metadata_Methodology_Full.pdf">methodology (PDF)</a>'),
    ("osm", 'OpenStreetMap contributors, map data under the Open Database License 1.0. <a href="https://www.openstreetmap.org/copyright">openstreetmap.org/copyright</a>'),
    ("valhalla", 'Valhalla, open source routing engine (MIT), bicycle costing. <a href="https://github.com/valhalla/valhalla">github.com/valhalla/valhalla</a>; <a href="https://valhalla.github.io/valhalla/api/turn-by-turn/api-reference/#bicycle-costing-options">bicycle costing options</a>'),
    ("census", 'U.S. Census Bureau, TIGER/Line Shapefiles, 2020 Urban Areas. <a href="https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html">census.gov</a>'),
    ("ddot20", 'District Department of Transportation, "20 MPH default speed limit: frequently asked questions". <a href="https://ddot.dc.gov/page/twenty-mph-20-mph-default-speed-limit-frequently-asked-questions">ddot.dc.gov</a>'),
    ("counts", 'Traffic counts: DDOT Traffic Volume 2024 (Open Data DC, CC BY 4.0); VDOT traffic volume (<a href="https://www.virginiaroads.org/">virginiaroads.org</a>); MDOT SHA Annual Average Daily Traffic (<a href="https://services.arcgis.com/njFNhDsUCentVYJW/arcgis/rest/services/MDOT_SHA_Annual_Average_Daily_Traffic/FeatureServer/1">Maryland iMAP</a>)'),
    ("odot", 'Oregon Department of Transportation, Analysis Procedures Manual, version 2, chapter 14 (crossings and left turns). <a href="https://www.oregon.gov/odot/Planning/Documents/APMv2_Ch14.pdf">oregon.gov (PDF)</a>'),
    ("broach", 'Broach, Dill and Gliebe, "Where do cyclists ride? A route choice model developed with revealed preference GPS data", Transportation Research Part A 46 (2012). <a href="https://ppms.trec.pdx.edu/media/1307553839HIVYEAW.pdf">trec.pdx.edu (PDF)</a>'),
    ("skov", 'Skov-Petersen, Barkow, Lundhede and Jacobsen, "How do cyclists make their way? A GPS-based revealed preference study in Copenhagen", International Journal of Geographical Information Science (2018). <a href="https://repository.up.ac.za/bitstream/handle/2263/65159/SkovPetersen_How_2018.pdf?sequence=1">PDF</a>'),
    ("zimmermann", 'Zimmermann, Mai and Frejinger, "Bike route choice modeling using GPS data without choice sets of paths", Transportation Research Part C 75 (2017). <a href="https://doi.org/10.1016/j.trc.2016.12.009">doi.org/10.1016/j.trc.2016.12.009</a>'),
    ("caviedes", 'Caviedes and Figliozzi, "Modeling the impact of traffic conditions and bicycle facilities on cyclists\' on-road stress levels", Transportation Research Part F 58 (2018). <a href="https://doi.org/10.1016/j.trf.2018.06.032">doi.org/10.1016/j.trf.2018.06.032</a>'),
    ("tops", 'District Department of Transportation, TOPS occupancy permits (CC BY 4.0). <a href="https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/TOPS/MapServer/1">DC GIS</a>; <a href="https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops">catalog.data.gov</a>'),
    ("plannedwork", 'Planned work, read every 6 hours: District Department of Transportation, ProTrack+ capital projects (CC BY 4.0, <a href="https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/ProTrackPlusViews/MapServer/1">DC GIS</a>); DC Water, active work zones (<a href="https://geo.dcwater.com/arcgis/rest/services/Viewer/ActiveWorkZonesPublic/MapServer/0">DC Water GIS</a>); WSSC Water, water main construction in Montgomery and Prince George\'s counties (<a href="https://gisportal.wsscwater.com/gis/rest/services/IYN/Water_Construction1/MapServer/0">WSSC Water GIS</a>)'),
    ("mdclosures", 'Maryland Department of Transportation State Highway Administration, Maryland Road Closure Reporter: closures posted by Maryland\'s counties and towns, read every 15 minutes (<a href="https://data.imap.maryland.gov/datasets/maryland-road-closures">MD iMAP</a>)'),
    ("wzdx", 'Work Zone Data Exchange feeds: Maryland DOT SHA (CC0, <a href="https://filter.ritis.org/wzdx_v4.1/mdot.geojson">RITIS</a>) and VDOT through SmarterRoads; specification at <a href="https://github.com/usdot-jpo-ode/wzdx">github.com/usdot-jpo-ode/wzdx</a>'),
    ("dcalerts", 'Metropolitan Police Department traffic advisories (<a href="https://mpdc.dc.gov/newsroom">mpdc.dc.gov/newsroom</a>), AlertDC from DC HSEMA, and the National Park Service alerts API (<a href="https://www.nps.gov/subjects/developer/api-documentation.htm">nps.gov developer</a>)'),
    ("pci", 'DDOT Pavement Condition Index, FY 2025. <a href="https://rh.dcgis.dc.gov/dcgis/rest/services/DDOT/PavementConditionIndex/FeatureServer/5">DC GIS</a>'),
    ("harvey", 'Harvey, Fang and Rodriguez, "Bicycle Level of Stress, Crowdsourced Route Satisfaction", Mineta Transportation Institute (2019), on why LTS is an ordinal scale. <a href="https://transweb.sjsu.edu/sites/default/files/1711-Fang-Bicycle-Level-of-Stress-Crowdsourced-Route-Satisfaction.pdf">transweb.sjsu.edu (PDF)</a>'),
    ("baltimore", 'City of Baltimore, Open Baltimore: Street Centerline, DOT BMC Bike Facilities and Multiuse Trails (open under Baltimore City Code Art. 1 §9-1(h)). <a href="https://data.baltimorecity.gov/">data.baltimorecity.gov</a>'),
    ("alexandria", 'City of Alexandria GIS, Transport Streets (CC0). <a href="https://cityofalexandria-alexgis.opendata.arcgis.com/">Alexandria OpenData</a>'),
    ("capitolregs", 'Capitol Police Board, US Capitol Grounds Traffic Regulations: no prohibition on riding a bicycle on the grounds\' walks so long as the rider creates no hazard. <a href="https://www.uscp.gov/sites/evo-subsites/www.uscp.gov/files/documents/Capitol%20Police%20Board%20US%20Capitol%20Grounds%20Traffic%20Regulations%20-%20For%20Public%20Release.pdf">uscp.gov (PDF)</a>'),
    ("namacomp", 'National Park Service, National Mall and Memorial Parks Superintendent\'s Compendium (approved September 11, 2026), 36 CFR 4.30: bicyclists walk their bicycles through the memorials and along the Tidal Basin walks. <a href="https://home.nps.gov/nama/learn/management/superintendent-s-compendium.htm">nps.gov</a>'),
    ("cabitrips", 'Capital Bikeshare, system trip history, October 2025 to September 2026, under the Capital Bikeshare Data License Agreement; trips between each pair of docks are routed over RouteMaker\'s streets, and only each street\'s corridor class is kept. Capital Bikeshare is named as the source only: it has not endorsed RouteMaker. <a href="https://capitalbikeshare.com/system-data">capitalbikeshare.com</a>'),
    ("sources", 'RouteMaker\'s full list of data sources with licenses and download records: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/SOURCES.md">docs/SOURCES.md</a>; developer notes on the stress method: <a href="https://github.com/Macrophage87/RouteMaker/tree/main/docs/stress">docs/stress</a>'),
    ("presets", 'RouteMaker\'s ride type settings, in the code: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/src/core/presets.py">src/core/presets.py</a>; the cost figures and how they are derived: <a href="https://github.com/Macrophage87/RouteMaker/blob/main/docs/stress/stress-number.md">docs/stress/stress-number.md</a>'),
]

# ---------------------------------------------------------------------------------------------
# The citation registry (v0.43.0; the owner, 2026-12-16: "Clean up the sources as well, make that
# proper citations with links"). Every help page's Sources list is drawn from REGISTRY by key
# (v430.py PAGE_SOURCES) and written by one formatter, `cite`:
#     Author. <a href="url">Title</a> (version, id, year). Publisher. License.
# The accessed date is kept here (and in SOURCES.md) but not printed on the pages.
# tests/test_sources_registry.py: every entry has a title, a url (or is marked unpublished) and a
# year or an accessed date, and no url is listed twice.

import re
from dataclasses import dataclass, field
from html import escape as _esc

import common


@dataclass(frozen=True)
class Source:
    title: str
    url: str = ""
    author: str = ""
    year: str = ""
    version: str = ""
    publisher: str = ""
    id: str = ""
    license: str = ""
    accessed: str = ""
    # Other documents of the same source, (label, url), linked after the citation.
    also: tuple = field(default_factory=tuple)
    # Not published anywhere a link can reach (cited by name only).
    unpublished: bool = False


GH = "https://github.com/Macrophage87/RouteMaker"
# The year RouteMaker's v0.43.0 and later releases came out, for its own files' citations.
RELEASE_YEAR = "2026"


def repo(path: str) -> str:
    """A file in RouteMaker's repository at the tag of the release the pages describe."""
    kind = "tree" if path.endswith("/") else "blob"
    return f"{GH}/{kind}/v{common.VERSION}/{path.rstrip('/')}"


def _rm(title: str, path: str, also: tuple = ()) -> Source:
    return Source(title=title, url=repo(path), author="RouteMaker", version=f"v{common.VERSION}",
                  year=RELEASE_YEAR, license="MIT", also=tuple((label, repo(p)) for label, p in also))


T = "2026-12-16"  # links checked that day
CC_BY = "CC BY 4.0"
PD = "U.S. public domain"

REGISTRY: dict[str, Source] = {
    # ---- RouteMaker's own repository ------------------------------------------------------
    "rm_repo": _rm("RouteMaker source code", "README.md",
                   (("PLAN.md", "PLAN.md"), ("docs/OPERATIONS.md", "docs/OPERATIONS.md"))),
    "rm_sources": _rm("Data sources, licenses and download records (docs/SOURCES.md)", "docs/SOURCES.md",
                      (("docs/stress", "docs/stress/"),)),
    "rm_presets": _rm("Ride type settings (src/core/presets.py)", "src/core/presets.py",
                      (("cost figures, docs/stress/stress-number.md", "docs/stress/stress-number.md"),)),
    "rm_a11y_code": _rm("Accessibility settings (frontend/src/lib/accessibilitySwitch.ts)",
                        "frontend/src/lib/accessibilitySwitch.ts",
                        (("accessMode.ts", "frontend/src/lib/accessMode.ts"),
                         ("announceLevel.ts", "frontend/src/lib/announceLevel.ts"),
                         ("rideOutput.ts", "frontend/src/lib/rideOutput.ts"))),
    "rm_android": _rm("The Android app (mobile/README.md)", "mobile/README.md"),
    "rm_mcp_server": _rm("MCP server and its README (mcp/README.md)", "mcp/README.md",
                         (("mcp/routemaker_mcp.py", "mcp/routemaker_mcp.py"),)),
    "rm_connector": _rm("Web connector, at /mcp on the site (src/core/connector.py)", "src/core/connector.py"),
    "rm_flow_calibration": _rm("The Mass Ride flow model against the literature (docs/FLOW-CALIBRATION.md)",
                               "docs/FLOW-CALIBRATION.md"),
    "rm_flow_code": _rm("Mass Ride model (src/routemaker/flow.py)", "src/routemaker/flow.py",
                        (("Mass Ride flow engine (src/routemaker/massflow.py)", "src/routemaker/massflow.py"),)),
    "rm_mass_charts": _rm("Mass Ride route charts (frontend/src/lib/profileChart.ts)", "frontend/src/lib/profileChart.ts",
                          (("docs/DEVELOPMENT.md", "docs/DEVELOPMENT.md"),)),
    "rm_dcbp_counts": Source(title="DC Bike Party rider counts from video (docs/SOURCES.md, the Mass Ride flow model)",
                             url=repo("docs/SOURCES.md") + "#the-mass-ride-flow-model-literature-checked-video-check-pending-followup-flow-calibration",
                             author="RouteMaker", year=RELEASE_YEAR, version=f"v{common.VERSION}"),
    "rm_whitepaper": Source(title="Group Riding Flow and Mass Ride Planning", author="RouteMaker",
                            year="2026", version="white paper, October", unpublished=True),
    "rm_hill_code": _rm("Hill costs (src/routemaker/effort.py)", "src/routemaker/effort.py",
                        (("climbs.py", "src/routemaker/climbs.py"), ("grade_stress.py", "src/routemaker/grade_stress.py"),
                         ("hill_cost.py", "src/routemaker/hill_cost.py"))),
    "rm_junctions": _rm("Junction costs (docs/stress/intersections.md)", "docs/stress/intersections.md"),
    "rm_mtb_plan": _rm("Mountain biking, topo and climbs plan (docs/MTB-TOPO-PLAN.md)", "docs/MTB-TOPO-PLAN.md"),
    "rm_screens": _rm("Screens (frontend/src/app/Go.tsx)", "frontend/src/app/Go.tsx",
                      (("Planner.tsx", "frontend/src/app/Planner.tsx"), ("RideMode.tsx", "frontend/src/RideMode.tsx"),
                       ("GpxPanel.tsx", "frontend/src/GpxPanel.tsx"), ("Sheets.tsx", "frontend/src/app/Sheets.tsx"))),

    # ---- Traffic stress research --------------------------------------------------------------
    "mekuria": Source(author="Mekuria, Furth and Nixon", title="Low-Stress Bicycling and Network Connectivity",
                      version="Report 11-19", year="2012", publisher="Mineta Transportation Institute",
                      url="https://transweb.sjsu.edu/sites/default/files/1005-low-stress-bicycling-network-connectivity.pdf"),
    "furth": Source(author="Peter G. Furth", title="Level of Traffic Stress criteria", version="version 2.0",
                    year="2017", publisher="Northeastern University",
                    url="https://peterfurth.sites.northeastern.edu/level-of-traffic-stress/",
                    also=(("LTS tables, version 2.2 (2022)",
                           "https://bpb-us-e1.wpmucdn.com/sites.northeastern.edu/dist/e/618/files/2014/05/LTS-Tables-v2.2.pdf"),)),
    "furth2026": Source(author="Furth, Obeng-Amoako and others", title="Intersections as Barriers to Low-Stress Cycling",
                        version="manuscript", year="2026",
                        url="https://bpb-us-e1.wpmucdn.com/sites.northeastern.edu/dist/e/618/files/2026/07/JTRG-D-26-01066.pdf"),
    "odot_apm": Source(author="Oregon Department of Transportation", title="Analysis Procedures Manual, chapter 14",
                       version="version 2", accessed=T,
                       url="https://www.oregon.gov/odot/Planning/Documents/APMv2_Ch14.pdf"),
    "harvey": Source(author="Harvey, Fang and Rodriguez", title="Bicycle Level of Stress, Crowdsourced Route Satisfaction",
                     year="2019", publisher="Mineta Transportation Institute",
                     url="https://transweb.sjsu.edu/sites/default/files/1711-Fang-Bicycle-Level-of-Stress-Crowdsourced-Route-Satisfaction.pdf"),
    "broach": Source(author="Broach, Dill and Gliebe",
                     title="Where do cyclists ride? A route choice model developed with revealed preference GPS data",
                     version="Transportation Research Part A 46", year="2012",
                     url="https://ppms.trec.pdx.edu/media/1307553839HIVYEAW.pdf"),
    "zimmermann": Source(author="Zimmermann, Mai and Frejinger",
                         title="Bike route choice modeling using GPS data without choice sets of paths",
                         version="Transportation Research Part C 75", year="2017",
                         url="https://doi.org/10.1016/j.trc.2016.12.009"),
    "skov": Source(author="Skov-Petersen, Barkow, Lundhede and Jacobsen",
                   title="How do cyclists make their way? A GPS-based revealed preference study in Copenhagen",
                   version="International Journal of Geographical Information Science", year="2018",
                   url="https://repository.up.ac.za/bitstream/handle/2263/65159/SkovPetersen_How_2018.pdf?sequence=1"),
    "caviedes": Source(author="Caviedes and Figliozzi",
                       title="Modeling the impact of traffic conditions and bicycle facilities on cyclists' on-road stress levels",
                       version="Transportation Research Part F 58", year="2018",
                       url="https://doi.org/10.1016/j.trf.2018.06.032"),
    "moco_appd": Source(author="Montgomery County Planning Department", title="Bicycle Master Plan, Appendix D",
                        accessed=T, url="https://montgomeryplanning.org/wp-content/uploads/2017/11/Appendix-D.pdf"),
    "mdot_lts_method": Source(author="Maryland Department of Transportation",
                              title="Bicycle Level of Traffic Stress (LTS) Metadata and Methodology", accessed=T,
                              url="https://www.mdot.maryland.gov/OPCP/MDOT_LTS_Metadata_Methodology_Full.pdf"),
    "arlington_bci": Source(author="Arlington County, BikeArlington",
                            title="Bicycle Comfort Level Map methodology", year="2024",
                            url="https://www.bikearlington.com/wp-content/uploads/2024/12/bikearlington-bicycle-comfort-level-map-methodolgy-2024.pdf"),

    # ---- Junctions, stops and hills ---------------------------------------------------------
    "fajans": Source(author="Fajans and Curry", title="Why Bicyclists Hate Stop Signs", version="ACCESS 18",
                     year="2001", url="https://www.accessmagazine.org/spring-2001/bicyclists-hate-stop-signs"),
    "dc_safer_streets": Source(author="Council of the District of Columbia",
                               title="D.C. Law 24-214, Safer Streets Amendment Act of 2022", year="2022",
                               publisher="D.C. Law Library",
                               url="https://code.dccouncil.gov/us/dc/council/laws/24-214"),
    "hcm6": Source(author="Transportation Research Board", title="Highway Capacity Manual, Exhibit 20-2",
                   version="6th edition", year="2016", url="https://www.trb.org/Main/Blurbs/175169.aspx"),
    "martin1998": Source(author="Martin, Milliken, Cobb, McCole and Coggan",
                         title="Validation of a mathematical model for road cycling power",
                         version="Journal of Applied Biomechanics 14", year="1998",
                         url="https://doi.org/10.1123/jab.14.3.276"),
    "allen_coggan": Source(author="Allen, Coggan and McGregor", title="Training and Racing with a Power Meter",
                           version="3rd edition", id="ISBN 978-1-948006-10-1", year="2019", publisher="VeloPress",
                           url="https://books.google.com/books?vid=ISBN9781948006101"),
    "ace_talk": Source(author="American Council on Exercise",
                       title="Validating the talk test as a measure of exercise intensity", accessed=T,
                       url="https://acefitness.org/certifiednewsarticle/888/ace-sponsored-research-validating-the-talk-test-as-a-measure-of-exercise-intensity"),
    "skiba2012": Source(author="Skiba, Chidnok, Vanhatalo and Jones",
                        title="Modeling the expenditure and reconstitution of work capacity above critical power",
                        version="Medicine and Science in Sports and Exercise 44", year="2012",
                        url="https://pubmed.ncbi.nlm.nih.gov/22382171/"),
    "tobler1993": Source(author="Waldo Tobler", title="Three Presentations on Geographical Analysis and Modeling",
                         version="NCGIA Technical Report 93-1", year="1993",
                         url="https://escholarship.org/uc/item/05r820mz"),
    "strava_climbs": Source(author="Strava", title="How does Strava categorize climbs?", accessed=T,
                            url="https://support.strava.com/en-us/articles/15402015-how-does-strava-categorize-climbs",
                            also=(("Garmin ClimbPro manual",
                                   "https://www8.garmin.com/manuals/webhelp/GUID-08ACA9FC-DEE6-4C8D-8A95-F62181C512E9/EN-US/GUID-EBAEC138-B55A-4730-8C10-DF21A40302A9.html"),)),
    "tdf_mountains": Source(author="Wikipedia", title="Mountains classification in the Tour de France", accessed=T,
                            license="CC BY-SA 4.0",
                            url="https://en.wikipedia.org/wiki/Mountains_classification_in_the_Tour_de_France",
                            also=(("Hors catégorie", "https://en.wikipedia.org/wiki/Hors_cat%C3%A9gorie"),)),

    # ---- Speed limits where none is posted --------------------------------------------------
    "ddot20": Source(author="District Department of Transportation",
                     title="20 MPH default speed limit: frequently asked questions", accessed=T,
                     url="https://ddot.dc.gov/page/twenty-mph-20-mph-default-speed-limit-frequently-asked-questions"),
    "md_speed_law": Source(author="Maryland General Assembly", title="Transportation Article § 21-801.1",
                           accessed=T,
                           url="https://mgaleg.maryland.gov/mgawebsite/Laws/StatuteText?article=gtr&section=21-801.1&enactments=false"),
    "va_speed_law": Source(author="Virginia General Assembly", title="Code of Virginia § 46.2-870", accessed=T,
                           url="https://law.lis.virginia.gov/vacode/title46.2/chapter8/section46.2-870/",
                           also=(("§ 46.2-1300", "https://law.lis.virginia.gov/vacode/title46.2/chapter13/section46.2-1300/"),)),
    "wv_speed_law": Source(author="West Virginia Legislature", title="W. Va. Code § 17C-6-1", accessed=T,
                           url="https://code.wvlegislature.gov/17C-6-1/"),

    # ---- Map, road and agency data ------------------------------------------------------------
    "osm": Source(author="OpenStreetMap contributors", title="OpenStreetMap", license="ODbL 1.0", accessed=T,
                  url="https://www.openstreetmap.org/copyright"),
    "geofabrik": Source(author="Geofabrik", title="OpenStreetMap extracts", license="ODbL 1.0", accessed=T,
                        url="https://download.geofabrik.de/"),
    "usgs_3dep": Source(author="U.S. Geological Survey", title="3D Elevation Program (3DEP)", license=PD, accessed=T,
                        url="https://www.usgs.gov/3d-elevation-program"),
    "census": Source(author="U.S. Census Bureau", title="TIGER/Line Shapefiles, 2020 Urban Areas", year="2024",
                     license=PD,
                     url="https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html"),
    "moco_lts": Source(author="Montgomery County Planning Department", title="Bicycle Level of Traffic Stress",
                       id="item fb903d1ffbc84b219bdb47629bd02b82", accessed=T,
                       url="https://www.arcgis.com/home/item.html?id=fb903d1ffbc84b219bdb47629bd02b82"),
    "ddot_lts": Source(author="District Department of Transportation", title="Bicycle Level of Traffic Stress (LTS)",
                       id="item 9c802555362e402c8cedfbcc26643824", year="2020", license=CC_BY,
                       url="https://www.arcgis.com/home/item.html?id=9c802555362e402c8cedfbcc26643824"),
    "ddot_roadway_block": Source(author="District Department of Transportation", title="Roadway Block",
                                 id="item 6fcba8618ae744949630da3ea12d90eb", publisher="DC Open Data",
                                 license=f"{CC_BY}, adapted", accessed=T,
                                 url="https://opendata.dc.gov/datasets/6fcba8618ae744949630da3ea12d90eb"),
    "ddot_volume": Source(author="District Department of Transportation", title="2024 Traffic Volume",
                          id="item 948099175f3a44cca2d6a633cf3ec35a", year="2024", publisher="DC Open Data",
                          license=f"{CC_BY}, adapted",
                          url="https://opendata.dc.gov/datasets/948099175f3a44cca2d6a633cf3ec35a"),
    "ddot_pci": Source(author="District Department of Transportation", title="Pavement Condition Index",
                       version="FY 2025", year="2025", publisher="DC GIS map service",
                       url="https://rh.dcgis.dc.gov/dcgis/rest/services/DDOT/PavementConditionIndex/FeatureServer/5"),
    "ddot_bus_lanes": Source(author="District Department of Transportation", title="Bus Lanes",
                             id="item d6fda75b60964b36b3363f3a5858d6d5", publisher="DC GIS",
                             license="No license stated on the layer; used under the District's open data terms, pending confirmation", accessed="2026-12-21",
                             url="https://www.arcgis.com/home/item.html?id=d6fda75b60964b36b3363f3a5858d6d5",
                             also=(("bus lane rules", "https://buspriority.ddot.dc.gov/pages/buslanes"),)),
    "mdot_lts": Source(author="Maryland Department of Transportation State Highway Administration",
                       title="Maryland Bicycle Level of Traffic Stress (LTS)", id="item fc3c7b650076475ba9a4b0232f6d8655",
                       year="2022", license="Maryland iMAP terms",
                       url="https://www.arcgis.com/home/item.html?id=fc3c7b650076475ba9a4b0232f6d8655"),
    "mdot_aadt": Source(author="Maryland Department of Transportation State Highway Administration",
                        title="MDOT SHA Annual Average Daily Traffic (AADT)", id="item 77010abe7558425997b4fcdab02e2b64",
                        accessed=T, license="Maryland iMAP terms",
                        url="https://www.arcgis.com/home/item.html?id=77010abe7558425997b4fcdab02e2b64"),
    "vdot_volume": Source(author="Virginia Department of Transportation", title="Traffic volume",
                          publisher="Virginia Roads", license="Open, no restrictions", accessed=T,
                          url="https://www.virginiaroads.org/"),
    "penndot_rms": Source(author="Pennsylvania Department of Transportation",
                          title="Roadway Management System: road segments, administration, shoulders and traffic",
                          publisher="PennDOT Open Data (ArcGIS Server)", license="No terms published (\"PennDOT Open Data\")", accessed="2026-12-17",
                          url="https://gis.penndot.gov/arcgis/rest/services/opendata/roadwaysegments/MapServer/0",
                          also=(("roadwayadmin", "https://gis.penndot.gov/arcgis/rest/services/opendata/roadwayadmin/MapServer/0"),
                                ("roadwayshoulder", "https://gis.penndot.gov/arcgis/rest/services/opendata/roadwayshoulder/MapServer/0"),
                                ("roadwaytraffic", "https://gis.penndot.gov/arcgis/rest/services/opendata/roadwaytraffic/MapServer/0"),
                                ("pennsylvanialocalroads", "https://gis.penndot.gov/arcgis/rest/services/opendata/pennsylvanialocalroads/MapServer/0"))),
    "baltimore": Source(author="City of Baltimore",
                        title="Open Baltimore: Street Centerline, DOT BMC Bike Facilities and Multiuse Trails",
                        license="Open under Baltimore City Code Art. 1 §9-1(h)", accessed=T,
                        url="https://data.baltimorecity.gov/"),
    "alexandria": Source(author="City of Alexandria GIS", title="Transport Streets",
                         id="item dccf9eda6b6c443b8133abf2542854b1", license="CC0", accessed=T,
                         url="https://www.arcgis.com/home/item.html?id=dccf9eda6b6c443b8133abf2542854b1"),
    "dc_metro_entrances": Source(author="DC GIS", title="Metro Station Entrances in DC",
                                 id="item ab5661e1a4d74a338ee51cd9533ac787", publisher="DC Open Data",
                                 license=CC_BY, accessed=T,
                                 url="https://opendata.dc.gov/datasets/ab5661e1a4d74a338ee51cd9533ac787"),
    "cabi_trips": Source(author="Capital Bikeshare", title="System trip history",
                         version="October 2025 to September 2026", year="2026",
                         license="Capital Bikeshare Data License Agreement; named as the source only, not an endorsement",
                         url="https://capitalbikeshare.com/system-data"),
    "cabi_gbfs": Source(author="Capital Bikeshare", title="Live station data (GBFS feed)", accessed=T,
                        license="Capital Bikeshare Data License Agreement",
                        url="https://gbfs.capitalbikeshare.com/gbfs/gbfs.json",
                        also=(("license", "https://capitalbikeshare.com/data-license-agreement"),)),
    # v0.45.0: POGOH's docks on the map (docs/SOURCES.md, "POGOH").
    "pogoh_gbfs": Source(author="POGOH (Bike Share Pittsburgh)", title="Live station data (GBFS feed)",
                         accessed="2026-12-19", license="CC BY 4.0",
                         url="https://pittsburgh.publicbikesystem.net/customer/gbfs/v2/gbfs.json",
                         also=(("license", "https://creativecommons.org/licenses/by/4.0/"),)),
    "wmata": Source(author="WMATA", title="Developer API and static GTFS", accessed=T,
                    license="WMATA Transit Data Terms of Use", url="https://developer.wmata.com/",
                    also=(("Bikes on Metrorail", "https://www.wmata.com/ride/guides/bikes/bikes-on-rail.html"),
                          ("Bikes on Metrobus", "https://www.wmata.com/ride/guides/bikes/bikes-on-bus.html"))),
    "mta": Source(author="Maryland Transit Administration", title="Developer resources: MARC, Light RailLink and Metro SubwayLink GTFS",
                  accessed=T, license="MTA terms", url="https://www.mta.maryland.gov/developer-resources",
                  also=(("MARC bikes", "https://www.mta.maryland.gov/MARCbikes"),)),
    "vre": Source(author="Virginia Railway Express", title="GTFS feed", accessed=T,
                  url="https://gtfs.vre.org/containercdngtfsupload/google_transit.zip",
                  also=(("onboard policies", "https://www.vre.org/about/onboard-policies/"),)),
    "more": Source(author="Mid-Atlantic Off-Road Enthusiasts (MORE)", title="Trail guide and trail conditions",
                   accessed=T, url="https://more-mtb.org/collections/trails"),
    "nps_alerts": Source(author="National Park Service", title="NPS API: alerts", license="Public domain", accessed=T,
                         url="https://www.nps.gov/subjects/developer/api-documentation.htm"),
    "capitolregs": Source(author="Capitol Police Board", title="US Capitol Grounds Traffic Regulations", accessed=T,
                          url="https://www.uscp.gov/sites/evo-subsites/www.uscp.gov/files/documents/Capitol%20Police%20Board%20US%20Capitol%20Grounds%20Traffic%20Regulations%20-%20For%20Public%20Release.pdf"),
    "namacomp": Source(author="National Park Service",
                       title="National Mall and Memorial Parks Superintendent's Compendium", year="2026",
                       version="approved September 11", accessed=T,
                       url="https://home.nps.gov/nama/learn/management/superintendent-s-compendium.htm"),

    # ---- Closures ---------------------------------------------------------------------------
    "wzdx_spec": Source(author="U.S. Department of Transportation", title="Work Zone Data Exchange (WZDx) specification",
                        accessed=T, url="https://github.com/usdot-jpo-ode/wzdx"),
    "md_wzdx": Source(author="Maryland DOT State Highway Administration", title="WZDx work zone feed",
                      version="v4.1", license="CC0", publisher="RITIS", accessed=T,
                      url="https://filter.ritis.org/wzdx_v4.1/mdot.geojson"),
    "vdot_wzdx": Source(author="Virginia Department of Transportation", title="SmarterRoads data portal",
                        license="SmarterRoads use agreement", accessed=T,
                        url="https://smarterroads.vdot.virginia.gov/"),
    "mpd": Source(author="Metropolitan Police Department", title="Newsroom: traffic advisories", accessed=T,
                  url="https://mpdc.dc.gov/newsroom"),
    "alertdc": Source(author="DC Homeland Security and Emergency Management Agency", title="AlertDC", accessed=T,
                      url="https://hsema.dc.gov/"),
    "ddot_projects": Source(author="District Department of Transportation",
                            title="Project sites: traffic advisories and construction updates", accessed=T,
                            url="https://projects.ddot.dc.gov/"),
    "tops": Source(author="District Department of Transportation", title="Occupancy permits via DDOT TOPS",
                   license=CC_BY, accessed=T,
                   url="https://catalog.data.gov/dataset/occupancy-permits-via-ddot-tops"),
    "protrack": Source(author="District Department of Transportation", title="ProTrack+ capital projects",
                       license=CC_BY, publisher="DC GIS map service", accessed=T,
                       url="https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/ProTrackPlusViews/MapServer/1"),
    "dcwater": Source(author="DC Water", title="Active work zones", publisher="DC Water GIS map service", accessed=T,
                      url="https://geo.dcwater.com/arcgis/rest/services/Viewer/ActiveWorkZonesPublic/MapServer/0"),
    "wssc": Source(author="WSSC Water", title="Water main construction", publisher="WSSC Water GIS map service",
                   accessed=T,
                   url="https://gisportal.wsscwater.com/gis/rest/services/IYN/Water_Construction1/MapServer/0"),
    "mdclosures": Source(author="Maryland DOT State Highway Administration", title="Maryland Road Closures",
                         publisher="MD iMAP", accessed=T,
                         url="https://data.imap.maryland.gov/datasets/maryland-road-closures"),
    "purpleline": Source(author="Maryland Transit Administration and Purple Line Transit Partners",
                         title="Purple Line construction updates", accessed=T, url="https://purplelinemd.com/updates"),
    "deer_nps": Source(author="National Park Service",
                       title="Record of Determination: temporary closures for the 2025-2026 Rock Creek Park deer management",
                       accessed="2026-10-25",
                       url="https://www.nps.gov/rocr/learn/management/record-of-determination-for-the-temporary-closure-of-certain-park-roads-and-park-areas-for-the-2025-2026-implementation-of-the-rock-creek-park-white-tailed-deer-management-plan.htm"),
    "deer_mcp": Source(author="Montgomery Parks", title="Deer Population Management Schedule &amp; Locations",
                       version="Fall 2026 to Winter 2027", accessed="2026-10-25",
                       url="https://montgomeryparks.org/deer-population-management-schedule-locations/"),
    "fcpa_alerts": Source(author="Fairfax County Park Authority", title="Park Alerts", accessed=T,
                          url="https://www.fairfaxcounty.gov/parks/park-alerts"),
    "nws_api": Source(author="National Weather Service", title="API Web Service", license=PD, accessed=T,
                      url="https://www.weather.gov/documentation/services-web-api"),
    "openmeteo": Source(author="Open-Meteo", title="Forecast API", license=CC_BY, accessed=T,
                        url="https://open-meteo.com/en/docs"),

    # ---- Software and standards ---------------------------------------------------------------
    "valhalla": Source(author="Valhalla contributors", title="Valhalla routing engine", version="3.9.1",
                       license="MIT", accessed=T, url="https://github.com/valhalla/valhalla",
                       also=(("documentation", "https://valhalla.github.io/valhalla/"),)),
    "valhalla_costing": Source(author="Valhalla contributors", title="Bicycle costing options", version="3.9.1",
                               license="MIT", accessed=T,
                               url="https://valhalla.github.io/valhalla/api/turn-by-turn/api-reference/#bicycle-costing-options"),
    "valhalla_bicyclecost": Source(author="Valhalla contributors", title="src/sif/bicyclecost.cc", version="3.9.1",
                                   license="MIT", accessed=T,
                                   url="https://github.com/valhalla/valhalla/blob/3.9.1/src/sif/bicyclecost.cc"),
    "osmium": Source(author="OSM Code", title="Osmium tool and PyOsmium", license="GPL 3; BSD-2-Clause", accessed=T,
                     url="https://osmcode.org/"),
    "postgis_mvt": Source(author="PostGIS Project", title="ST_AsMVT", license="GPL 2", accessed=T,
                          url="https://postgis.net/docs/ST_AsMVT.html"),
    "mvt_spec": Source(author="Mapbox", title="Vector Tile Specification", version="2.1", accessed=T,
                       url="https://github.com/mapbox/vector-tile-spec"),
    "pmtiles": Source(author="Protomaps", title="PMTiles", license="BSD-3-Clause", accessed=T,
                      url="https://docs.protomaps.com/pmtiles/",
                      also=(("Protomaps base map", "https://protomaps.com/"),)),
    "maplibre": Source(author="MapLibre", title="MapLibre GL JS", license="BSD-3-Clause", accessed=T,
                       url="https://maplibre.org/"),
    "django": Source(author="Django Software Foundation", title="Django", license="BSD-3-Clause", accessed=T,
                     url="https://www.djangoproject.com/",
                     also=(("Django Ninja", "https://django-ninja.dev/"),)),
    "procrastinate": Source(author="Procrastinate contributors", title="Procrastinate", license="MIT", accessed=T,
                            url="https://procrastinate.readthedocs.io/"),
    "caddy": Source(author="Caddy contributors", title="Caddy web server", license="Apache 2.0", accessed=T,
                    url="https://caddyserver.com/"),
    "photon": Source(author="komoot", title="Photon geocoder", license="Apache 2.0", accessed=T,
                     url="https://github.com/komoot/photon"),
    "gdal": Source(author="GDAL/OGR contributors", title="GDAL", license="MIT", accessed=T, url="https://gdal.org/"),
    "capacitor": Source(author="Ionic", title="Capacitor", license="MIT", accessed=T, url="https://capacitorjs.com/"),
    "mcp": Source(title="Model Context Protocol", accessed=T,
                  url="https://modelcontextprotocol.io/"),
    "oauth21": Source(title="OAuth 2.1", accessed=T, url="https://oauth.net/2.1/",
                      also=(("RFC 7591, Dynamic Client Registration", "https://www.rfc-editor.org/rfc/rfc7591"),)),
    "wcag22": Source(author="W3C", title="Web Content Accessibility Guidelines (WCAG) 2.2", year="2023",
                     url="https://www.w3.org/TR/WCAG22/"),
    "w3c_mq5": Source(author="W3C", title="Media Queries Level 5: prefers-contrast and forced-colors", accessed=T,
                      url="https://www.w3.org/TR/mediaqueries-5/#prefers-contrast"),
    "atkinson": Source(author="Braille Institute", title="Atkinson Hyperlegible", license="SIL Open Font License 1.1",
                       accessed=T, url="https://www.brailleinstitute.org/freefont/",
                       also=(("Atkinson Hyperlegible Next", "https://github.com/googlefonts/atkinson-hyperlegible-next"),)),
    "gtfs": Source(author="MobilityData", title="GTFS: static and realtime transit data", accessed=T,
                   url="https://gtfs.org/"),
    "gbfs": Source(author="MobilityData", title="General Bikeshare Feed Specification", accessed=T,
                   url="https://gbfs.org/"),
    "gpx11": Source(author="TopoGrafix", title="GPX 1.1 schema", version="1.1", year="2004",
                    url="https://www.topografix.com/GPX/1/1/"),
    "garmin_fit": Source(author="Garmin", title="FIT SDK: courses and course points", accessed=T,
                         url="https://developer.garmin.com/fit/"),
    "garmin_courses": Source(author="Garmin", title="Garmin Connect Developer Program: Courses API", accessed=T,
                             license="Garmin Connect Developer Program agreement",
                             url="https://developer.garmin.com/gc-developer-program/enterprise/courses-api/"),
    "noaa_solcalc": Source(author="NOAA Global Monitoring Laboratory", title="Solar Calculator", accessed=T,
                           license=PD, url="https://gml.noaa.gov/grad/solcalc/"),
    "dc311": Source(author="District of Columbia", title="DC 311 online", accessed=T, url="https://311.dc.gov/citizen/s/"),

    # ---- Trails -------------------------------------------------------------------------------
    "osm_mtb_scale": Source(author="OpenStreetMap wiki", title="Key:mtb:scale", license="CC BY-SA 2.0", accessed=T,
                            url="https://wiki.openstreetmap.org/wiki/Key:mtb:scale"),
    "osm_mtb_imba": Source(author="OpenStreetMap wiki", title="Key:mtb:scale:imba", license="CC BY-SA 2.0", accessed=T,
                           url="https://wiki.openstreetmap.org/wiki/Key:mtb:scale:imba",
                           also=(("IMBA", "https://www.imba.com/"),)),
    "osm_trail_keys": Source(author="OpenStreetMap wiki", title="Key:surface", license="CC BY-SA 2.0", accessed=T,
                             url="https://wiki.openstreetmap.org/wiki/Key:surface",
                             also=(("smoothness", "https://wiki.openstreetmap.org/wiki/Key:smoothness"),
                                   ("width", "https://wiki.openstreetmap.org/wiki/Key:width"),
                                   ("trail_visibility", "https://wiki.openstreetmap.org/wiki/Key:trail_visibility"),
                                   ("sac_scale", "https://wiki.openstreetmap.org/wiki/Key:sac_scale"))),
    "osm_name_keys": Source(author="OpenStreetMap wiki", title="Key:natural", license="CC BY-SA 2.0", accessed=T,
                            url="https://wiki.openstreetmap.org/wiki/Key:natural",
                            also=(("mountain_pass", "https://wiki.openstreetmap.org/wiki/Key:mountain_pass"),
                                  ("place", "https://wiki.openstreetmap.org/wiki/Key:place"))),
    "osm_conditional": Source(author="OpenStreetMap wiki", title="Conditional restrictions", license="CC BY-SA 2.0",
                              accessed=T, url="https://wiki.openstreetmap.org/wiki/Conditional_restrictions"),
    "opentopomap": Source(author="OpenTopoMap", title="OpenTopoMap (the look only; no style code copied)", accessed=T,
                          url="https://opentopomap.org/"),

    # ---- Mass Ride ----------------------------------------------------------------------------
    "nacto_lane_width": Source(author="National Association of City Transportation Officials",
                               title="Urban Street Design Guide: Lane Width", year="2013",
                               url="https://nacto.org/publication/urban-street-design-guide/street-design-elements/lane-width/"),
    "nchrp766": Source(author="National Cooperative Highway Research Program",
                       title="Recommended Bicycle Lane Widths for Various Roadway Characteristics",
                       version="NCHRP Report 766", year="2014", publisher="Transportation Research Board",
                       url="https://doi.org/10.17226/22350"),
    "guo2021": Source(author="Guo, Jiang, Wong, Hao, Xue and Hu",
                      title="Bicycle flow dynamics on wide roads: Experiments and simulation",
                      version="Transportation Research Part C 125", year="2021",
                      url="https://doi.org/10.1016/j.trc.2021.103012"),
    "guo2024": Source(author="Guo, Wong, Jiang, Wong, Hao and Wu",
                      title="Bicycle Flow Dynamics of Cyclist Loading and Unloading Processes at Bottlenecks",
                      version="Transportation Science 58(2)", year="2024", url="https://doi.org/10.1287/trsc.2023.0193"),
    "wierbos2019": Source(author="Wierbos, Knoop, Hänseler and Hoogendoorn",
                          title="Capacity, Capacity Drop, and Relation of Capacity to the Path Width in Bicycle Traffic",
                          version="Transportation Research Record 2673(5)", year="2019",
                          url="https://doi.org/10.1177/0361198119840347"),
    "kaths2025": Source(author="Kaths, Roosta, Fischer, Kathmann and Pušica",
                        title="Mapping Bicycle Traffic Flow Across the Width of a Bicycle Path to Inform Facility Design",
                        version="Transportation Research Record", year="2025",
                        url="https://doi.org/10.1177/03611981251353715"),
    "buch_greibe2014": Source(author="Buch and Greibe",
                              title="Bredde af cykelstier: Analyse af adfærd og kapacitet (Width of cycle tracks: analysis of behavior and capacity)",
                              year="2014", publisher="Trafitec",
                              url="https://trafitec.dk/wp-content/uploads/2023/05/183-Bredde-af-cykelstier-Analyse-af-adfaerd-og-kapacitet-Baggrundsrapport.pdf"),
    "seriani2015": Source(author="Seriani, Fernández and Hermosilla", title="Experimental study for estimating capacity of cycle lanes",
                          version="Transportation Research Procedia 8", year="2015",
                          url="https://doi.org/10.1016/j.trpro.2015.06.054"),
    "yuan2019": Source(author="Yuan, Goñi-Ros, Poppe, Daamen and Hoogendoorn",
                       title="Analysis of Bicycle Headway Distribution, Saturation Flow and Capacity at a Signalized Intersection using Empirical Trajectory Data",
                       version="Transportation Research Record 2673(6)", year="2019",
                       url="https://doi.org/10.1177/0361198119839976"),
    "fhwa98108": Source(author="Federal Highway Administration", title="Capacity Analysis of Pedestrian and Bicycle Facilities",
                        version="FHWA-RD-98-108", year="1998",
                        url="https://www.fhwa.dot.gov/publications/research/safety/pedbike/98108/chapter2.cfm"),
    "gavriilidou2019": Source(author="Gavriilidou, Wierbos, Daamen and others",
                              title="Large-Scale Bicycle Flow Experiment: Setup and Implementation",
                              version="Transportation Research Record 2673(5)", year="2019",
                              url="https://doi.org/10.1177/0361198119839974"),
    "trenchard2012": Source(author="Hugh Trenchard", title="The Complex Dynamics of Bicycle Pelotons", year="2012",
                            publisher="arXiv", url="https://doi.org/10.48550/arXiv.1206.0816"),
    "mcdowell2009": Source(author="McDowell", title="The Controversy of 'Corking' at Critical Mass", year="2009",
                           publisher="OnMilwaukee", url="https://onmilwaukee.com/articles/criticalmasscorking"),
    "auscycling2025": Source(author="AusCycling", title="Group Ride Guidelines", version="version 1.0, August",
                             year="2025",
                             url="https://admin.platform.auscycling.org.au/uploads/auscycling-group-rides-guide-august-2025.pdf"),
    "parkin2010": Source(author="Parkin and Rotheram",
                         title="Design speeds and acceleration characteristics of bicycle traffic for use in planning, design and appraisal",
                         version="Transport Policy 17(5)", year="2010",
                         url="https://uwe-repository.worktribe.com/OutputFile/987474"),
    "attalla2015": Source(author="Attalla, Robertson and Kodsi",
                          title="Cyclist's Choice of Speed, Radius and Lateral Acceleration While Negotiating a Curve: A Closed Course Pilot Study",
                          version="Accident Reconstruction Journal", year="2015",
                          url="https://jsheld.com/uploads/Cyclists-Choice-of-Speed-Radius-and-Lateral-Acceleration-While-Negotiating-a-Curve.pdf"),

    # v0.47.0 audit: using (each page below opened 2026-12-22)
    "olc_spec": Source(author="Google", title="Open Location Code Specification", accessed="2026-12-22",
                       url="https://github.com/google/open-location-code/blob/main/Documentation/Specification/specification.md"),
    "rfc9110": Source(author="Fielding, Nottingham and Reschke", title="HTTP Semantics",
                      version="RFC 9110, section 7.1", year="2022", publisher="IETF",
                      url="https://www.rfc-editor.org/rfc/rfc9110#section-7.1"),
    "nist_gcm": Source(author="Morris Dworkin",
                       title="Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC",
                       version="NIST SP 800-38D", year="2007", publisher="National Institute of Standards and Technology",
                       url="https://csrc.nist.gov/pubs/sp/800/38/d/final"),
    "webcrypto": Source(author="W3C Web Application Security Working Group", title="Web Cryptography API Level 2",
                        version="Working Draft, AES-GCM and HKDF", year="2026", publisher="W3C",
                        url="https://www.w3.org/TR/webcrypto/"),
    "wahoo_api": Source(author="Wahoo Fitness", title="Wahoo Fitness API Reference (routes and OAuth tokens)",
                        accessed="2026-12-22", url="https://cloud-api.wahooligan.com/"),
    "mapillary_api": Source(author="Mapillary", title="API Documentation (API v4, images)", accessed="2026-12-22",
                            url="https://www.mapillary.com/developer/api-documentation"),
    "rm_ride_seal": _rm("Ride link encryption (frontend/src/lib/rideSeal.ts)", "frontend/src/lib/rideSeal.ts",
                        (("server side, src/core/ride_presence.py", "src/core/ride_presence.py"),)),
    "rm_place_privacy": _rm("Search and weather rounding (frontend/src/lib/geocode.ts)", "frontend/src/lib/geocode.ts",
                            (("src/core/weather.py", "src/core/weather.py"),)),
    "rm_feedback": _rm("Send feedback (src/core/feedback.py)", "src/core/feedback.py"),
    "rm_calmer_later": _rm("The later calmer-route look and its corridors (src/core/calmer_later.py)",
                           "src/core/calmer_later.py"),
    # v0.47.0 audit: routing
    "rm_routing": _rm("Route planning and the calm search (src/core/routing.py)", "src/core/routing.py",
                      (("refine.py", "src/core/refine.py"), ("calmer_later.py", "src/core/calmer_later.py"))),
    "rm_closure_agent": _rm("Closure agent and its pages (src/core/closure_agent.py)", "src/core/closure_agent.py"),
    "rm_ice": _rm("Ice and snow prices (src/routemaker/ice_spots.py)", "src/routemaker/ice_spots.py",
                  (("plowed.py", "src/routemaker/plowed.py"), ("winterRoute.ts", "frontend/src/lib/winterRoute.ts"))),
    "rm_scorecard": _rm("Route scorecard: 38 test trips (docs/SCORECARD.md)", "docs/SCORECARD.md"),
    "cfr_4_30": Source(author="U.S. National Park Service", title="36 CFR 4.30, Bicycles",
                       publisher="Legal Information Institute, Cornell Law School", accessed="2026-12-22",
                       license=PD, url="https://www.law.cornell.edu/cfr/text/36/4.30"),
    "noaa_coops": Source(author="NOAA Center for Operational Oceanographic Products and Services",
                         title="CO-OPS Data Retrieval API (tide predictions)", accessed="2026-12-22", license=PD,
                         url="https://api.tidesandcurrents.noaa.gov/api/prod/"),
    "dc_dpw_snow": Source(author="DC Department of Public Works",
                          title="Snow dashboard: storm events and plow route completion (SnowDashboardProduction)",
                          publisher="DC GIS map service", accessed="2026-12-22",
                          url="https://maps2.dcgis.dc.gov/dcgis/rest/services/DPW/SnowDashboardProduction/FeatureServer"),
    "ddot_snow": Source(author="District Department of Transportation",
                        title="Snow and ice condition assessments (SnowData)", publisher="DC GIS map service",
                        accessed="2026-12-22",
                        url="https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/SnowData/FeatureServer"),
    "fdot_roadwatch": Source(author="Florida Department of Transportation, District One",
                             title="RoadWatch: lane and road closures by county", publisher="SWFLRoads",
                             accessed="2026-12-22", url="https://www.swflroads.com/roadwatch/County/Sarasota"),
    # v0.47.0 audit: stress_trails
    "imba_trail_solutions": Source(author="International Mountain Bicycling Association",
                                   title="Trail Solutions: IMBA's Guide to Building Sweet Singletrack", year="2004",
                                   version="Trail Difficulty Rating System, pages 72 to 75",
                                   url="https://www.imba.com/sites/default/files/resource_1/IMBA_Trail%20Solutions%20Book.pdf"),
    # v0.47.0 audit: ridetypes
    "cfr36_796": Source(author="National Park Service", title="36 CFR 7.96: National Capital Region, demonstrations and special events",
                        year="2023", publisher="Code of Federal Regulations, via GovInfo", license=PD, accessed="2026-12-22",
                        url="https://www.govinfo.gov/content/pkg/CFR-2023-title36-vol1/xml/CFR-2023-title36-vol1-sec7-96.xml"),
    # v0.47.0 audit: other (how-it-works, accessibility, acknowledgements, welcome, android-beta);
    # each outside link opened 2026-12-22.
    "rm_rerate_agent": _rm("The nightly re-rate agent (src/core/rerate_agent.py)", "src/core/rerate_agent.py"),
    "rm_closure_agent": _rm("The hourly closure agent (src/core/closure_agent.py)", "src/core/closure_agent.py",
                            (("work zone feeds, src/core/workzones.py", "src/core/workzones.py"),)),
    "rm_ride_seal": _rm("Sealing a shared ride (frontend/src/lib/rideSeal.ts)", "frontend/src/lib/rideSeal.ts",
                        (("the 2-minute relay, src/core/ride_presence.py", "src/core/ride_presence.py"),)),
    "rm_suggestions": _rm("Suggestions from anyone (src/core/signed_out_suggestions.py)",
                          "src/core/signed_out_suggestions.py"),
    "rm_a11y_check": _rm("The browser accessibility check (scripts/a11y/check.mjs)", "scripts/a11y/check.mjs",
                         (("the a11y run in CI, .github/workflows/ci.yml", ".github/workflows/ci.yml"),)),
    "rm_stress_style": _rm("Stress line patterns and colors (frontend/src/stressStyle.js)", "frontend/src/stressStyle.js",
                           (("contrast tests, stressContrast.test.ts", "frontend/src/stressContrast.test.ts"),
                            ("shield contrast test, darkMap.test.ts", "frontend/src/darkMap.test.ts"))),
    "machado2009": Source(author="Machado, Oliveira and Fernandes",
                          title="A Physiologically-based Model for Simulation of Color Vision Deficiency",
                          version="IEEE Transactions on Visualization and Computer Graphics 15(6), 1291-1298",
                          id="doi:10.1109/TVCG.2009.113", year="2009",
                          url="https://www.inf.ufrgs.br/~oliveira/pubs_files/CVD_Simulation/CVD_Simulation.html"),
    "sharma2005": Source(author="Sharma, Wu and Dalal",
                         title="The CIEDE2000 Color-Difference Formula: Implementation Notes, Supplementary Test Data, and Mathematical Observations",
                         version="Color Research and Application 30(1), 21-30", year="2005",
                         url="https://hajim.rochester.edu/ece/sites/gsharma/ciede2000/"),
    "android_darktheme": Source(author="Android Developers", title="Implement dark theme", accessed="2026-12-22",
                                url="https://developer.android.com/develop/ui/views/theming/darktheme"),
    "android_pip": Source(author="Android Developers", title="Use picture-in-picture (PiP)", accessed="2026-12-22",
                          url="https://developer.android.com/develop/ui/views/picture-in-picture"),
    "android_live_update": Source(author="Android Developers", title="Create live update notifications",
                                  accessed="2026-12-22",
                                  url="https://developer.android.com/develop/ui/views/notifications/live-update"),
    "gplay_testing": Source(author="Google", title="App testing requirements for new personal developer accounts",
                            publisher="Play Console Help", accessed="2026-12-22",
                            url="https://support.google.com/googleplay/android-developer/answer/14151465?hl=en"),
}


# v0.47.0 audit: arch (architecture.html, assistants.html). Each link opened on 2026-12-22.
_ARCH_T = "2026-12-22"
REGISTRY.update({
    "noaa_coops": Source(author="NOAA Center for Operational Oceanographic Products and Services",
                         title="CO-OPS Data Retrieval API", license=PD, accessed=_ARCH_T,
                         url="https://api.tidesandcurrents.noaa.gov/api/prod/"),
    "rfc5869": Source(author="Krawczyk and Eronen",
                      title="HMAC-based Extract-and-Expand Key Derivation Function (HKDF)", id="RFC 5869",
                      year="2010", publisher="IETF", url="https://www.rfc-editor.org/rfc/rfc5869"),
    "nist_gcm": Source(author="Dworkin",
                       title="Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC",
                       id="NIST SP 800-38D", year="2007", publisher="National Institute of Standards and Technology",
                       url="https://csrc.nist.gov/pubs/sp/800/38/d/final"),
    "webcrypto": Source(author="W3C", title="Web Cryptography API Level 2", version="Working Draft", year="2026",
                        url="https://www.w3.org/TR/WebCryptoAPI/"),
    "rfc3986": Source(author="Berners-Lee, Fielding and Masinter",
                      title="Uniform Resource Identifier (URI): Generic Syntax", id="RFC 3986, section 3.5",
                      year="2005", publisher="IETF", url="https://www.rfc-editor.org/rfc/rfc3986#section-3.5"),
    "age_spec": Source(author="C2SP", title="age: file encryption format", version="v1", accessed=_ARCH_T,
                       url="https://github.com/C2SP/C2SP/blob/main/age.md"),
    "rfc7748": Source(author="Langley, Hamburg and Turner", title="Elliptic Curves for Security", id="RFC 7748",
                      year="2016", publisher="IETF", url="https://www.rfc-editor.org/rfc/rfc7748"),
    "rfc2104": Source(author="Krawczyk, Bellare and Canetti", title="HMAC: Keyed-Hashing for Message Authentication",
                      id="RFC 2104", year="1997", publisher="IETF", url="https://www.rfc-editor.org/rfc/rfc2104"),
    "oidc_core": Source(author="Sakimura, Bradley, Jones, de Medeiros and Mortimore",
                        title="OpenID Connect Core 1.0 incorporating errata set 2", year="2023",
                        publisher="OpenID Foundation", url="https://openid.net/specs/openid-connect-core-1_0.html"),
    "discord_oauth2": Source(author="Discord", title="OAuth2: scopes", publisher="Discord Developer Documentation",
                             accessed=_ARCH_T, url="https://docs.discord.com/developers/topics/oauth2"),
    "oauth21_draft": Source(author="Parecki, Hardt and Lodderstedt", title="The OAuth 2.1 Authorization Framework",
                            version="Internet-Draft draft-ietf-oauth-v2-1-18, work in progress", year="2026",
                            publisher="IETF", url="https://datatracker.ietf.org/doc/draft-ietf-oauth-v2-1/"),
    "rfc7591_dt": Source(author="Richer, Jones, Bradley, Machulak and Hunt",
                         title="OAuth 2.0 Dynamic Client Registration Protocol", id="RFC 7591", year="2015",
                         publisher="IETF", url="https://datatracker.ietf.org/doc/html/rfc7591"),
    "rfc7636": Source(author="Sakimura, Bradley and Agarwal", title="Proof Key for Code Exchange by OAuth Public Clients",
                      id="RFC 7636", year="2015", publisher="IETF", url="https://www.rfc-editor.org/rfc/rfc7636"),
    "rfc8414": Source(author="Jones, Sakimura and Bradley", title="OAuth 2.0 Authorization Server Metadata",
                      id="RFC 8414", year="2018", publisher="IETF", url="https://www.rfc-editor.org/rfc/rfc8414"),
    "rfc9728": Source(author="Jones, Hunt and Parecki", title="OAuth 2.0 Protected Resource Metadata", id="RFC 9728",
                      year="2025", publisher="IETF", url="https://www.rfc-editor.org/rfc/rfc9728"),
    "mcp_transports": Source(title="Model Context Protocol specification: Transports", version="2025-06-18",
                             accessed=_ARCH_T,
                             url="https://modelcontextprotocol.io/specification/2025-06-18/basic/transports"),
    "mcp_apps": Source(title="MCP Apps", accessed=_ARCH_T, url="https://modelcontextprotocol.io/docs/extensions/apps"),
    "claude_connectors": Source(author="Anthropic", title="Get started with custom connectors using remote MCP",
                                publisher="Claude Help Center", accessed=_ARCH_T,
                                url="https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp"),
    "furth2016": Source(author="Furth, Mekuria and Nixon", title="Network Connectivity for Low-Stress Bicycling",
                        version="Transportation Research Record 2587(1), 41-49", year="2016",
                        url="https://doi.org/10.3141/2587-06"),
    "census_acs5": Source(author="U.S. Census Bureau", title="American Community Survey 5-Year Data (2009-2024)",
                          version="2020-2024 estimates; tables B01003, B08301, B25044 and B19013", license=PD,
                          accessed=_ARCH_T, url="https://www.census.gov/data/developers/data-sets/acs-5year.html"),
    "rm_closure_agent": _rm("The closure agent's pages (src/core/closure_agent.py)", "src/core/closure_agent.py"),
    "rm_ride_seal": _rm("Ride encryption (frontend/src/lib/rideSeal.ts)", "frontend/src/lib/rideSeal.ts"),
    "rm_routing_budgets": _rm("Plan time budgets (src/core/routing.py)", "src/core/routing.py"),
    "rm_scorecard": _rm("Route scorecard (docs/SCORECARD.md)", "docs/SCORECARD.md"),
    "rm_gap_list": _rm("Gaps in the calm network (src/pipeline/gap_list.py)", "src/pipeline/gap_list.py"),
})
# end v0.47.0 audit: arch

def _link(url: str, label: str) -> str:
    return f'<a href="{url}">{label}</a>'


def _own(s: Source) -> bool:
    """A file in RouteMaker's own repository: cited compactly, as "RouteMaker source: ... (v0.43.0)"."""
    return s.author == "RouteMaker" and s.url.startswith(GH + "/")


def _end(text: str) -> str:
    """A sentence's full stop, unless it already ends in "?" or "!" (inside a link or not)."""
    bare = re.sub(r"<[^>]+>", "", text).rstrip()
    return text if bare.endswith(("?", "!", ".")) else text + "."


def _work(s: Source, version: bool = True) -> str:
    """A source's linked title and its (version, id, year)."""
    title = _link(s.url, s.title) if s.url else f"<em>{s.title}</em>"
    paren = ", ".join(p for p in (s.version if version else "", s.id, s.year) if p)
    return f"{title} ({paren})." if paren else _end(title)


def _also(s: Source) -> list[str]:
    return ["Also: " + ", ".join(_link(u, label) for label, u in s.also) + "."] if s.also else []


def _named_link(url: str, label: str) -> str:
    """A link to one of RouteMaker's own files, named in words: a file path the label ends with,
    "Junction costs (docs/stress/intersections.md)", is printed after the link, not in it, so a
    screen reader reads the link's name and not a path (the a11y suite's stress page check)."""
    m = re.fullmatch(r"(.+?) (\([^()]*\))", label)
    return f"{_link(url, m.group(1))} {m.group(2)}" if m else _link(url, label)


def _own_links(s: Source) -> list[str]:
    return [_named_link(s.url, s.title)] + [_named_link(u, label) for label, u in s.also]


def _own_cite(group: list[Source]) -> str:
    links = ", ".join(link for s in group for link in _own_links(s))
    lead = "" if len(group) == 1 and group[0].title.startswith("RouteMaker") else "RouteMaker source: "
    return f"{lead}{links} ({group[0].version})."


def _cite_group(group: list[Source]) -> str:
    """Sources by one author, cited together: the author once, and a version, publisher or license
    they all share once."""
    if all(_own(s) for s in group) and len({s.version for s in group}) == 1:
        return _own_cite(group)

    def shared(field_name: str) -> str:
        values = {getattr(s, field_name) for s in group}
        return values.pop() if len(values) == 1 else ""

    version, publisher, license_ = shared("version"), shared("publisher"), shared("license")
    parts = [group[0].author.rstrip(".") + "."] if group[0].author else []
    for i, s in enumerate(group):
        parts.append(_work(s, version=not version or i == 0))
        if not publisher and s.publisher and s.publisher != s.author:
            parts.append(s.publisher + ".")
        if not license_ and s.license:
            parts.append(s.license + ".")
        if len(group) > 1:
            parts += _also(s)
    if publisher and publisher != group[0].author:
        parts.append(publisher + ".")
    if license_:
        parts.append(license_ + ".")
    if len(group) == 1:
        parts += _also(group[0])
    return " ".join(parts)


def cite(key: str) -> str:
    """One citation: Author. <a href=url>Title</a> (version, id, year). Publisher. License. Also: links.
    RouteMaker's own files: RouteMaker source: <a href=url>Title</a>, links (version).
    Titles may carry entities already (&amp;); nothing else in them is markup. The accessed date stays
    in the registry (and SOURCES.md) and is not printed on the pages."""
    return _cite_group([REGISTRY[key]])


def cite_all(keys) -> str:
    """One list item's text: one source, or several cited together; sources by the same author side
    by side name the author (and a shared version, publisher or license) once."""
    if isinstance(keys, str):
        keys = (keys,)
    groups: list[list[Source]] = []
    for k in keys:
        s = REGISTRY[k]
        if groups and s.author and groups[-1][-1].author == s.author:
            groups[-1].append(s)
        else:
            groups.append([s])
    return " ".join(_cite_group(g) for g in groups)
