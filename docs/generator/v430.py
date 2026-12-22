"""v0.43.0 docs changes.

v0.43.0: a trail way OSM gives no surface takes the hard one its Florida Office of
Greenways and Trails record names (routemaker.trail_uses FL_OGT_SURFACES; Lakes Regional Park's
paths drew as "surface unknown").

v0.43.0 (stale-docs audit, 2026-12-16): Virginia is a map area. Its boxes join the home map
(src/config/areas/virginia.json: Richmond, Charlottesville, Winchester, Luray), live on the beta
with map build 20261214T001441Z (#1735). The pages named only DC to Baltimore and Southwest
Florida. The connector keeps out only points in no known area; the site refuses the rest
(mcp/routemaker_mcp.py COVERAGE_AREAS). Map for no signal adds Central Virginia and the
Shenandoah Valley (core/offline_packs.py JOINED_REGIONS) and Southwest Florida (AREA_PACK_NAMES).
The home area's closure sources cover Virginia's boxes too (core/workzones.py SOURCE_AREAS).

v0.43.0: the survey card shows its spot on a small map; a permit spot's question has four answers (only
Fully closed is a Yes); a ride's spots come one after another with "2 of 5" and Skip (the owner,
2026-12-16).

v0.43.0: in a national park, a road's `bicycle=yes` no longer opens it (only designated
does), and a way leading into a park (an end inside) counts at 100 m inside, not only at half
(`pipeline.restricted_areas.nps_closures`; Shenandoah's Red Gate and Fork Mountain fire roads).
"""

import common

R_TRAIL_SURFACE = {
    "acknowledgements": [
        (
            """which trails are open to bikes, from its Existing Trails layer</td>""",
            """which trails are open to bikes, and, once the Florida map is rebuilt, paved surfaces
OpenStreetMap lacks, from its Existing Trails layer</td>""",
            1,
        ),
    ],
}

# The areas the site serves, in one phrase everywhere (pages, README, mcp/README.md, the connector).
# Virginia's box reaches Winchester, Front Royal and Luray only: the northern Shenandoah Valley.
AREAS = "from Baltimore to Richmond and the northern Shenandoah Valley, and in Southwest Florida"

R_VIRGINIA = {
    "welcome": [
        ("""RouteMaker plans calm bike routes from DC to Baltimore and in Southwest Florida, and talks you through
them.""",
         f"""RouteMaker plans calm bike routes {AREAS}. It talks you
through them.""", 1),
    ],
    "how-it-works": [
        ("""RouteMaker plans bike routes between Washington, DC and Baltimore, and in Southwest Florida, that keep you
away from heavy traffic.""",
         f"""RouteMaker plans bike routes {AREAS}. They keep
you away from heavy traffic.""", 1),
    ],
    "assistants": [
        ("""The planner covers DC to Baltimore and Southwest Florida (one area per route), and a long loop""",
         f"""The planner works {AREAS} (one area per route). A long loop""", 1),
        ("""Points outside the DC to Baltimore area and Southwest Florida are refused.""",
         """Points outside the areas the site serves are refused.""", 1),
    ],
    "using": [
        ("""(Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, Southern
Maryland)""",
         """(Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, Southern
Maryland, Central Virginia, Shenandoah Valley and Southwest Florida)""", 1),
    ],
    "routing": [
        ("""<p>These sources cover DC to Baltimore. Southwest Florida""",
         """<p>These sources cover DC to Baltimore and Virginia. Southwest Florida""", 1),
    ],
}


# The NPS rule's two fixes (`restricted_areas.NPS_ROAD_OPEN_BICYCLE`, `NPS_INSIDE_MIN_M`), said
# as the next map's until the 0.43.0 map is in service (mapnow.py).
_NPS_INSIDE = """A way leading into the park counts once 330 ft [100 m] of it is inside; a
public road mostly outside does not."""
_NPS_LEFT = """Paved roads, paths and sidewalks are
left as they were."""
R_NPS = {
    "routing": common.next_map(
        "0.43.0",
        [
            (
                _NPS_LEFT,
                _NPS_LEFT
                + """ From the next map update, a road opens only where the map designates
it for bikes, and a way leading into the park counts once 330 ft [100 m] of it is inside; a
public road mostly outside does not.""",
                1,
            ),
        ],
        [
            (
                """unless the map marks
it for bikes, it is part of a bike route""",
                """unless the map opens a
trail to bikes or designates a road for them, it is part of a bike route""",
                1,
            ),
            (_NPS_LEFT, _NPS_LEFT + " " + _NPS_INSIDE, 1),
        ],
    ),
}


# v0.43.0: topo lines at every zoom (the owner, 2026-12-17: "show topo lines at every map zoom, just
# reduce the frequency of the lines"): 1,000 ft at zoom 7, 500 ft at 8, 200 ft at 9
# (frontend/src/lib/topoLines.ts TOPO_BANDS, scripts/build_contours.py OVERVIEWS). The contours
# are redrawn with the next map update.
_TOPO_FROM = """They
show from zoom 10. The spacing follows the zoom:</p>"""
_TOPO_LOW = """<li>every 1,000 ft [305 m] at zoom 7, 500 ft [152 m] at zoom 8 and 200 ft [61 m] at zoom 9;</li>
<li>every 100 ft [30 m] from zoom 10 to 12;</li>"""
R_TOPO = {
    "trails": common.next_map(
        "0.43.0",
        [(_TOPO_FROM, _TOPO_FROM.replace("zoom 10.", "zoom 10 (from the next map update, every zoom)."), 1)],
        [
            (_TOPO_FROM, _TOPO_FROM.replace("show from zoom 10.", "show at every zoom."), 1),
            ("<li>every 100 ft [30 m] up to zoom 12;</li>", _TOPO_LOW, 1),
        ],
    ),
    "architecture": common.next_map(
        "0.43.0",
        [],
        [("drawn at 20, 40 and 100 ft [6, 12 and 30 m]", "drawn every 20 to 1,000 ft [6 to 305 m], by zoom,", 1)],
    ),
}


# The map key's detail v0.42.2 cut to a few words a row (lib/stressLegend.ts; the owner said yes
# to keeping it here). Path rails: stressStyle.js FACILITIES and stressFilters (none on an unpaved
# trail or an unknown surface); unknown surface: surfaceUnknown, UNKNOWN_SURFACE_DASH,
# routemaker.stress.inferred_unpaved; bridges: core.stress_tiles.BRIDGE_UNPAVED and the road
# panel's surface words (core.segment_info).
R_LEGEND = {
    "stress": [
        (
            """and the route's sections say gravel or dirt in words.""",
            """and the route's sections say gravel or dirt in words. A paved path has a solid
      line along each side; an unpaved trail has none. A trail with no surface mapped may be either:
      it has short dashes and no side lines, unless it runs beside a road or was built for bikes,
      which shows as paved. A short bridge is drawn like its trail; tap it for its own surface.""",
            1,
        ),
    ],
    "using": [
        (
            """The levels: <a href="/about/stress.html">Stress
ratings</a>.""",
            """The levels: <a href="/about/stress.html">Stress
ratings</a>. Bike facilities are lines along both sides of the stress line: solid for a paved
path, blocks for a protected lane and dots for a painted lane. Sharrows count as no facility.
Zoomed out, a protected lane in the roadway shows with its street.""",
            1,
        ),
    ],
}


# The survey card (the owner, 2026-12-16; frontend/src/SurveyCard.tsx, routemaker.survey ROAD_CLOSED): a small
# map of the spot, a permit's four answers (only Fully closed is a Yes), and a ride's spots one after another
# with "2 of 5" and Skip.
R_SURVEY_CARD = {
    "using": [
        (
            """the spots you passed and have not answered.</li>""",
            """the spots you passed and have not answered, one at a time ("2 of 5"); <strong>Skip</strong> moves on
without sending. Each card maps its spot.</li>""",
            1,
        ),
        (
            """asking <strong>Is this road closed?</strong> (Yes or No); an
admin confirms a Yes before routes change.</li>""",
            """asking <strong>Is this road closed?</strong> ("Fully open", "Debris, no
delays", "Open, with delays" or "Fully closed"); an admin confirms a "Fully closed" before routes change.</li>""",
            1,
        ),
    ],
    "routing": [
        (
            """A Yes from an admin makes it a reviewer closure until the permit ends, with the permit as its source; anyone
else's Yes is a closure report for an admin to confirm.</li>""",
            """It has four answers: "Fully open", "Debris, no delays", "Open, with delays" or "Fully closed". Only
"Fully closed" counts as closed: from an admin it makes a reviewer closure until the permit ends, with the permit as its
source; from anyone else it is a closure report for an admin to confirm.</li>""",
            1,
        ),
    ],
}


# ---- Sources: one registry (sources.REGISTRY), one format (sources.cite) ---------------------
# The owner, 2026-12-16: "Clean up the sources as well, make that proper citations with links".
# Each page's numbered list is rewritten from the registry, item for item, so the page's
# citation markers still point at the same source. Each slot is (keys, a word the old item holds), so a
# later change to a page's list stops the build instead of mislabeling a source.
import re  # noqa: E402

import sources  # noqa: E402

PAGE_SOURCES = {
    "accessibility": [
        ("rm_a11y_code", "accessibilitySwitch"), ("w3c_mq5", "prefers-contrast"), ("atkinson", "Atkinson"),
        ("rm_android", "Android"), ("wcag22", "WCAG22"),
    ],
    "architecture": [
        ("rm_repo", "source code"), ("valhalla", "Valhalla"), (("geofabrik", "osm"), "Geofabrik"),
        ("osmium", "Osmium"), ("usgs_3dep", "3d-elevation"), ("postgis_mvt", "ST_AsMVT"), ("mvt_spec", "Vector Tile"),
        ("pmtiles", "PMTiles"), ("maplibre", "MapLibre"), ("django", "Django"), ("procrastinate", "Procrastinate"),
        ("caddy", "Caddy"), ("photon", "Photon"), ("gdal", "GDAL"), ("capacitor", "Capacitor"),
        ("mcp", "Model Context"), ("wcag22", "WCAG22"), ("gtfs", "gtfs.org"), ("gbfs", "gbfs.org"),
    ],
    "assistants": [
        ("mcp", "Model Context"), ("rm_mcp_server", "mcp/README"), ("rm_connector", "connector.py"),
        ("dc_metro_entrances", "Metro Station Entrances"), ("oauth21", "OAuth"),
    ],
    "how-it-works": [
        ("mekuria", "Mekuria"), ("furth", "Furth"), ("cabi_trips", "trip history"), ("rm_sources", "SOURCES.md"),
    ],
    "mass-ride": [
        ("rm_whitepaper", "white paper"), ("rm_flow_calibration", "FLOW-CALIBRATION"),
        ("rm_dcbp_counts", "DC Bike Party"), ("rm_flow_code", "flow.py"), ("rm_mass_charts", "profileChart"),
        ("rm_presets", "presets.py"), ("ddot_roadway_block", "Roadway Block"), ("osm", "OpenStreetMap"),
        ("usgs_3dep", "3D Elevation"), ("nacto_lane_width", "Lane Width"), ("nchrp766", "766"),
        ("guo2021", "wide roads"), ("guo2024", "Bottlenecks"), ("wierbos2019", "Capacity Drop"),
        ("kaths2025", "Kaths"), ("buch_greibe2014", "Buch"), ("seriani2015", "Seriani"), ("yuan2019", "Headway"),
        ("fhwa98108", "FHWA-RD-98-108"), ("gavriilidou2019", "Large-Scale"), ("trenchard2012", "Pelotons"),
        ("mcdowell2009", "Corking"), ("auscycling2025", "AusCycling"), ("parkin2010", "Parkin"),
        ("attalla2015", "Attalla"),
    ],
    "ride-types": [
        ("valhalla_costing", "costing"), ("rm_presets", "presets.py"), ("cabi_gbfs", "GBFS"), ("wmata", "WMATA"),
        ("mta", "Maryland Transit"), ("vre", "Virginia Railway"), ("more", "MORE"),
        (("rm_flow_calibration", "nchrp766"), "Mass Ride capacity"), (("strava_climbs", "usgs_3dep"), "Climb categories"),
    ],
    "routing": [
        (("valhalla", "valhalla_costing"), "Valhalla, open source"), ("valhalla_bicyclecost", "bicyclecost.cc"),
        ("rm_presets", "presets.py"), ("ddot_pci", "Pavement Condition"), ("odot_apm", "Oregon"),
        ("mekuria", "Mekuria"), ("broach", "Broach"), ("zimmermann", "Zimmermann"), ("skov", "Skov-Petersen"),
        ("caviedes", "Caviedes"), ("furth", "Furth"), ("osm", "OpenStreetMap"), ("fajans", "Fajans"),
        ("dc_safer_streets", "Stop as Yield"), ("hcm6", "Highway Capacity"), ("martin1998", "Martin"),
        ("rm_hill_code", "effort.py"), ("usgs_3dep", "3D Elevation"), ("allen_coggan", "Power Meter"),
        ("ace_talk", "talk test"), ("skiba2012", "Skiba"), ("tobler1993", "Tobler"),
        (("ddot_lts", "ddot_roadway_block"), "Roadway Block"), (("md_wzdx", "vdot_wzdx", "wzdx_spec"), "Work Zone"),
        (("mpd", "alertdc", "nps_alerts"), "Metropolitan Police"), ("ddot_projects", "project traffic advisories"),
        ("tops", "TOPS"), (("protrack", "dcwater", "wssc"), "Planned work"), ("mdclosures", "Road Closure"),
        ("purpleline", "Purple Line"), ("deer_nps", "Record of Determination"), ("deer_mcp", "Deer Population"),
        ("namacomp", "Compendium"), ("capitolregs", "Capitol Police"), ("nws_api", "National Weather"),
        ("openmeteo", "Open-Meteo"), ("fcpa_alerts", "Fairfax"),
    ],
    "trails": [
        ("osm_mtb_scale", "Key:mtb:scale,"), ("osm_mtb_imba", "imba"), ("osm_trail_keys", "trail details"),
        ("osm_name_keys", "names climbs"), ("osm_conditional", "Conditional"), ("more", "MORE"),
        ("usgs_3dep", "3DEP"), ("strava_climbs", "Climb categories"), ("tdf_mountains", "Tour de France"),
        ("opentopomap", "OpenTopoMap"), ("valhalla_costing", "costing"), (("rm_mtb_plan", "rm_presets"), "MTB-TOPO-PLAN"),
    ],
    "using": [
        ("rm_screens", "Go.tsx"), ("noaa_solcalc", "Solar Calculator"), ("gpx11", "GPX"), ("garmin_fit", "FIT SDK"),
        ("dc311", "311"), ("rm_android", "Android"),
    ],
}

# The stress page: the cited sources keep their numbers; its plain credits follow them in the same
# numbered list, each from the registry, so a [n] marker's number is the one the reader sees.
STRESS_CITED = [
    ("cabi_trips", "trip history"), ("moco_lts", "fb903d1f"), (("ddot_lts", "ddot_roadway_block"), "Roadway Block"),
    (("mdot_lts", "mdot_lts_method"), "Maryland Bicycle"), ("osm", "OpenStreetMap"), ("alexandria", "Alexandria"),
    (("ddot_volume", "vdot_volume", "mdot_aadt", *(("penndot_rms",) if common.V440 else ())), "Traffic counts"), ("tops", "TOPS"),
    (("protrack", "dcwater", "wssc"), "Planned work"), (("mpd", "alertdc", "nps_alerts"), "Metropolitan Police"),
    ("ddot_pci", "Pavement Condition"), ("ddot20", "20 MPH"), (("md_wzdx", "vdot_wzdx", "wzdx_spec"), "Work Zone"),
    ("mdclosures", "Road Closure"), ("baltimore", "Baltimore"), ("furth", "Furth"), ("census", "TIGER"),
    ("capitolregs", "Capitol Police"), ("namacomp", "Compendium"),
]
# furth2026 first: it is cited in the text (R_GAP_WAIT), so the cited numbers run on unbroken.
STRESS_MORE = [
    "furth2026", "md_speed_law", "va_speed_law", "wv_speed_law", "mekuria", "odot_apm", "moco_appd", "broach", "zimmermann",
    "skov", "caviedes", "rm_junctions", ("rm_flow_code", "rm_dcbp_counts"), "arlington_bci", "ddot_bus_lanes",
]

# Gap waits for the junction raters (src/routemaker/gap_wait.py): the wait for a gap where the busiest road
# does not stop, from Furth et al. 2026, cited by its number in the stress page's list.
_GAP_N = len(STRESS_CITED) + STRESS_MORE.index("furth2026") + 1
_GAP_CASE = """which the raters took as the ordinary
case.</p>"""
R_GAP_WAIT = {
    "stress": [
        (
            _GAP_CASE,
            _GAP_CASE[:-4]
            + f""" From v0.43.0, raters also get a computed wait for a gap where the busiest road does
not stop, after Furth et al.<sup class="cite"><a href="#ref-{_GAP_N}" aria-label="source {_GAP_N}">[{_GAP_N}]</a></sup>,
as a starting point for its seconds.</p>""",
            1,
        ),
    ],
}


def _items(name: str, html: str) -> tuple[re.Match, list[str]]:
    m = re.search(r'(<h2 id="sources">Sources</h2>\s*)<(ol class="refs"|ul)>\n(.*?)\n?\s*</(?:ol|ul)>', html, re.S)
    assert m, name
    return m, re.findall(r"<li[^>]*>(.*?)</li>", m.group(3), re.S)


def _check(name: str, slots, old: list[str]) -> None:
    assert len(slots) == len(old), (name, len(slots), len(old))
    for i, ((_, word), item) in enumerate(zip(slots, old, strict=True)):
        assert word in item, (name, i + 1, word, item[:80])


def _registry_sources(name: str, html: str) -> str:
    if name in PAGE_SOURCES:
        slots = PAGE_SOURCES[name]
        m, old = _items(name, html)
        _check(name, slots, old)
        items = [sources.cite_all(keys) for keys, _ in slots]
    elif name == "stress":
        m, old = _items(name, html)
        numbered = [i for i in re.findall(r"<li( id=\"ref-\d+\")?>", m.group(3))]
        cited = [item for item, has_id in zip(old, numbered, strict=True) if has_id]
        _check(name, STRESS_CITED, cited)
        items = [sources.cite_all(keys) for keys, _ in STRESS_CITED] + [sources.cite_all(k) for k in STRESS_MORE]
    else:
        return html
    lis = "\n".join(f'  <li id="ref-{n}">{text}</li>' for n, text in enumerate(items, 1))
    return html[: m.start()] + m.group(1) + f'<ol class="refs">\n{lis}\n</ol>' + html[m.end():]


# Acknowledgements reads the registry too: each Research row links its work's registry entry, matched
# by the link the row had, under the row's short label; Send to Garmin's dead Courses API page moves; the Arlington note cites the
# index's method (a link only: Arlington has released no data to us).
RESEARCH_ROWS = {
    "https://transweb.sjsu.edu/sites/default/files/1005-low-stress-bicycling-network-connectivity.pdf": "mekuria",
    "https://peterfurth.sites.northeastern.edu/level-of-traffic-stress/": "furth",
    "https://www.oregon.gov/odot/Planning/Documents/APMv2_Ch14.pdf": "odot_apm",
    "https://montgomeryplanning.org/wp-content/uploads/2017/11/Appendix-D.pdf": "moco_appd",
    "https://www.mdot.maryland.gov/OPCP/MDOT_LTS_Metadata_Methodology_Full.pdf": "mdot_lts_method",
    "https://ppms.trec.pdx.edu/media/1307553839HIVYEAW.pdf": "broach",
    "https://doi.org/10.1016/j.trc.2016.12.009": "zimmermann",
    "https://repository.up.ac.za/bitstream/handle/2263/65159/SkovPetersen_How_2018.pdf?sequence=1": "skov",
    "https://doi.org/10.1016/j.trf.2018.06.032": "caviedes",
    "https://www.accessmagazine.org/spring-2001/bicyclists-hate-stop-signs": "fajans",
    "https://www.trb.org/Main/Blurbs/175169.aspx": "hcm6",
    "https://transweb.sjsu.edu/sites/default/files/1711-Fang-Bicycle-Level-of-Stress-Crowdsourced-Route-Satisfaction.pdf": "harvey",
    "https://doi.org/10.17226/22350": "nchrp766",
}


def _acknowledgements(html: str) -> str:
    for url, key in RESEARCH_ROWS.items():
        old = re.search(r'<tr><th scope="row"><a href="' + re.escape(url) + r'">([^<]*)</a></th>', html)
        assert old, url
        # The row header keeps its short label ("Broach, Dill and Gliebe (2012)") as the link text.
        link = f'<a href="{sources.REGISTRY[key].url}">{old.group(1)}</a>'
        html = html.replace(old.group(0), f'<tr><th scope="row">{link}</th>', 1)
    old = '<a href="https://developer.garmin.com/gc-developer-program/courses-api/">'
    assert html.count(old) == 1
    html = html.replace(old, f'<a href="{sources.REGISTRY["garmin_courses"].url}">')
    old = "Waiting for a gap in a busier road</td></tr>"
    assert html.count(old) == 1
    furth = sources.REGISTRY["furth2026"].url
    html = html.replace(old, old + f"""
<tr><th scope="row"><a href="{furth}">Furth, Obeng-Amoako and others (2026), crossing stress (xLTS)</a></th><td>The wait for a gap our junction raters are given</td></tr>""")
    old = """Arlington's terms are still
pending.</li>"""
    assert html.count(old) == 1
    return html.replace(old, f"""Arlington's terms are still
pending. The index's method: {sources.cite("arlington_bci")}</li>""")


def _apply_sources(name: str, html: str) -> str:
    if name == "acknowledgements":
        return _acknowledgements(html)
    return _registry_sources(name, html)


# ---- In-text citations: parenthetical numbers ---------------------------------------------
# The owner, 2026-12-16: "The numbered list with parenthetical citations." Each superscript [n]
# marker (common.cite, Refs, LazyRefs and the layers' literal ones) becomes "(n)", and markers side
# by side become one "(n, m)", in number order; each number still links to its item in the numbered Sources list.
_SUP = re.compile(r'(?:<sup class="cite">(?:<a href="#ref-\d+" aria-label="source \d+">\[\d+\]</a>)+</sup>)+')
_NUM = re.compile(r'<a href="#ref-(\d+)" aria-label="source \1">\[\1\]</a>')
_CSS_OLD = "  sup.cite a { text-decoration: none; }\n"
_CSS_NEW = "  .cite { white-space: nowrap; }\n"


def _parenthetical(html: str) -> str:
    def one(m: re.Match) -> str:
        nums = _NUM.findall(m.group(0))
        assert len(nums) == m.group(0).count("<a "), m.group(0)
        links = ", ".join(f'<a href="#ref-{n}" aria-label="Source {n}">{n}</a>' for n in sorted(set(nums), key=int))
        space = "" if html[m.start() - 1].isspace() else " "
        return f'{space}<span class="cite">({links})</span>'

    html = _SUP.sub(one, html)
    assert '<sup class="cite">' not in html
    assert html.count(_CSS_OLD) == 1
    return html.replace(_CSS_OLD, _CSS_NEW)


# The slider figure's caption (content.py, shared with older builds) had its source marker inside
# a bracket: "(Valhalla's use_roads (1))". From v0.43.0 it reads "..., through Valhalla's use_roads (1)."
_USE_ROADS = re.compile(r"tunes the router itself \(Valhalla's <code>use_roads</code>(<sup class=\"cite\">.*?</sup>)\)\.")


def _use_roads(name: str, html: str) -> str:
    if name != "routing":
        return html
    html, n = _USE_ROADS.subn(r"tunes the router itself, through Valhalla's <code>use_roads</code>\1.", html)
    assert n == 1, n
    return html


# Go's Starts are its two options that change the most (the owner, 2026-12-16: "just show the 2 most
# consequential differences"), Less waiting among them, shown in the options' own order (lib/neighbours.ts
# keptNeighbours).
R_GO_STARTS = {
    "using": [
        (
            """In Go, <strong>More direct</strong> and <strong>Calmer</strong> sit above
<strong>Start ride</strong> with what each changes against your route, such as "−4 min, +0.6 mi busy"; one press
starts the ride on it. You can also press a line on the map to choose it, and Start ride then rides that line. Your
own setting doesn't change. Plan shows Fewer turns and All paved under Other routes, each with a longer line; Go's
routes chip lists the routes planned at the top of the traffic slider, and Fewer turns and All paved where they are
offered.</li>""",
            """In Go, the two options that gain the most for what they cost sit above <strong>Start ride</strong>,
with what each changes, such as "−4 min, +0.6 mi busy"; one press starts the ride on it. <strong>Less
waiting</strong> (Go only) avoids lights and stop signs where it can. You can also press a line on the map to choose
it, and Start ride then rides that line. Your own setting doesn't change. Plan shows Fewer turns and All paved under
Other routes; Go's routes chip lists the routes planned at the top of the traffic slider and the other
options.</li>""",
            1,
        ),
        ("Calmer in teal, each named", "Calmer in teal and any other option in gray, each named", 2),
        ("or Go's More direct or Calmer)", "or an option chosen in Go)", 1),
    ],
    "ride-types": [
        (
            """In Go, press <strong>More direct</strong> or <strong>Calmer</strong> above Start ride to ride one at
once;""",
            """In Go, press an option above Start ride, such as <strong>Calmer</strong> or <strong>Less
waiting</strong>, to ride it at once;""",
            1,
        ),
    ],
}

# Re-routing (#1750-#1752): on from the street the rider took, and to save distance on a busy road a U-turn only at a
# signal ahead (with no way ahead it may turn round anywhere).
R_REROUTE = {
    "routing": [
        (
            """A U-turn is offered only when it saves at least 0.5 mi [0.8 km] or there is no way ahead (after two ridden
past, only when there is no way ahead), and the cue says so plainly.""",
            """It turns you round only to save 0.5 mi [0.8 km] or when there is no way ahead; to save distance on a
busy road, it turns you round only at a signal ahead.""",
            1,
        ),
        (
            """<li><strong>Re-routing</strong> plans on from where you are, in the direction you are heading.</li>""",
            """<li><strong>Re-routing</strong> plans on the way you're heading, from the street you took. It sends you
back only to save about half a mile [800 m]; to save distance on a busy road, it turns you round only at a signal
ahead.</li>""",
            1,
        ),
    ],
}

# The closure agent reads MPD's traffic advisories too (#1748; worker closure agent, hourly).
_AGENT_LAST = """and Prince George's have no page the agent reads yet."""
R_MPD_AGENT = {
    "routing": [
        (
            _AGENT_LAST,
            _AGENT_LAST + """ It also reads MPD's traffic advisories hourly; a street open to local
traffic, or only posted no parking, is not closed.""",
            1,
        ),
    ],
    "architecture": [
        (
            """<tr><th scope="row">MPD</th><td>Every 15 minutes</td>""",
            """<tr><th scope="row">MPD</th><td>Every 15 minutes, and hourly by the scheduled agent</td>""",
            1,
        ),
    ],
}

# Long routes ask round busy (orange) crossings too (#1739, routemaker.red_crossings).
_RED_MARKED = """those costing at least 3,100 ft [945 m] are marked red."""
R_ORANGE = {
    "routing": [
        (
            _RED_MARKED,
            _RED_MARKED + """ On long routes, red then orange junctions are asked round; a way round
is kept if it adds no red and makes busy crossings cheaper.""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V430:
        return html
    html = _use_roads(name, html)
    layers = (
        R_TRAIL_SURFACE, R_VIRGINIA, R_NPS, R_LEGEND, R_TOPO, R_SURVEY_CARD, R_GO_STARTS, R_GAP_WAIT,
        R_REROUTE, R_MPD_AGENT, R_ORANGE,
    )
    for old, new, n in [r for layer in layers for r in layer.get(name, [])]:
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return _parenthetical(_apply_sources(name, html))
