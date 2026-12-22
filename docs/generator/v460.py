"""v0.46.0 docs changes.

v0.46.0 (the owner, 2026-12-20: "When pressing the bus stop, look up the live data"): a stop's or
station's card says the next arrivals from the agency's own live feed where it publishes one,
marked live; every other line keeps its scheduled times (core/live_arrivals.py; docs/SOURCES.md
lists the feeds and their terms).

v0.46.0 (the owner, 2026-12-20: "When zoomed out and mtb is shown, maybe put an icon where the trails are, so
people can zoom to them"; then "Given the sparsity, maybe something to indicate the number and difficulty of trails in
the area too"; then "Also make the bar wider if there's more trails. If the area is named, include that"): below zoom
12 a badge per trail area shows its park's name, its trail miles and a bar by difficulty, wider for more trail; a tap
zooms in.

v0.46.0 (the owner, 2026-12-21: "Can you add a bus icon at the bus stops instead of a circle, so it's not confused with
intersections"): close in, a bus stop is a small bus on a tile, not a ring.

v0.46.0 (Stephen, 2026-12-21: "make the text of the trail in the blaze color"): a trail's name is drawn in its blaze
color where OpenStreetMap records one (frontend/src/stressStyle.js BLAZE_LABEL), from the next map update.

v0.46.0 (Stephen, 2026-12-22: "a regionwide summary for all these gaps, with links to the jurisdiction levels"): a
Network and advocacy post's text can link to another post or an https page, written [text](target).

v0.46.0 (Stephen, 2026-12-22, of re-rates a second rater agrees with: "Let's have it change when that's the case, but
be logged"): the server applies them to the map that night (core/rerate_agent.py apply_agreed).
"""

import re

import common

_CARD = """Tap one for its times and whether bikes may board (bus stops: with a transit ride type)."""
_WMATA_ROW = """<td>Live departures in transit plans and in checks of a trip being ridden; next trains and buses, incidents, elevator outages</td></tr>"""

R_LIVE = {
    "using": [
        (
            _CARD,
            """Tap one for its times and whether bikes may board (bus stops: with a transit ride type). """
            + common.next_map(
                "0.46.0",
                "From the next map update, live arrivals show where the agency publishes them, marked live.",
                "Live arrivals show where the agency publishes them, marked live.",
            ),
            1,
        )
    ],
    "architecture": [
        (
            _WMATA_ROW,
            _WMATA_ROW
            + """
<tr><th scope="row">Transit agencies' live arrivals (GTFS-realtime)</th><td>At most every 30 seconds, only while a stop's card is open</td><td>Next arrivals on a stop's or station's card</td></tr>""",
            1,
        )
    ],
    # The live feeds are a new use of each agency's data (docs/releases/README.md: Acknowledgements).
    "acknowledgements": [
        (
            """<td>MARC, Light RailLink, Metro SubwayLink, LocalLink and Commuter Bus timetables</td>""",
            """<td>MARC, Light RailLink, Metro SubwayLink, LocalLink and Commuter Bus timetables; MARC's live arrivals</td>""",
            1,
        ),
        ("""<td>VRE timetables</td>""", """<td>VRE timetables and live arrivals</td>""", 1),
        (
            """and incline timetables and bike rules; each plan names its agency</td>""",
            """and incline timetables, live arrivals where the agency publishes them, and bike rules; each plan names its
agency</td>""",
            1,
        ),
    ],
}

R_MTB_AREAS = {
    "trails": [
        (
            """Trails show from zoom 12. In the Mountain Bike""",
            """Trails show from zoom 12; farther out, each trail area has a badge (park name, miles, a bar by difficulty): tap it to zoom in. In the Mountain Bike""",
            1,
        )
    ],
}


R_BUS_ICON = {
    "using": [
        (
            """close in, bus stops are rings.""",
            """close in, bus stops show a bus.""",
            1,
        )
    ],
}


_PURPLE = """zoom 10, and from zoom 15 every other path's name is purple too."""
_BLAZE = common.next_map(
    "0.46.0",
    "From the next map update, trail names show in their blaze color, and directions and cue sheets"
    " show the blaze beside the name."
    " Unnamed blazed ways show as Unnamed Trail, Path or Road.",
    "Trail names show in their blaze color, and directions and cue sheets show the blaze beside the"
    " name."
    " Unnamed blazed ways show as Unnamed Trail, Path or Road.",
)

# Trail names lost their purple (Stephen, 2026-12-21: "No blaze should get the standard black on white").
R_BLAZES = {
    "trails": [
        ("named along the line in purple from", "named along the line from", 1),
        (_PURPLE, "zoom 10, and from zoom 15 every other path too. " + _BLAZE, 1),
    ],
    "accessibility": [
        (", with paths in the\nmajor-trail names' purple, and darker", ", and darker", 1),
        ("named along the line in purple, from", "named along the line, from", 1),
        ("every path's name is purple too.", "every path is named too.", 1),
    ],
}


R_POST_LINKS = {
    "assistants": [
        (
            """starting <code>- </code> a bulleted list. Each section's link comes from its heading.</li>""",
            """starting <code>- </code> a bulleted list; <code>[text](/network/slug)</code> or
<code>[text](https://...)</code> is a link. Each section's link comes from its heading.</li>""",
            1,
        )
    ],
}


R_RERATE = {
    "stress": [
        (
            """<p>Changes show at a later map update.</p>""",
            """<p>Re-rated roads change on the map overnight, and in routes with the map's following update. Other
    changes show at a later map update.</p>""",
            1,
        )
    ],
}


# Census places and Pennsylvania's county subdivisions place the 311 log's towns (#1832; docs/SOURCES.md).
R_311_TOWNS = {
    "acknowledgements": [
        (
            """where signals take the cities' shorter waits</td>""",
            """where signals take the cities' shorter waits. Places and Pennsylvania's county subdivisions, 2023: the towns
whose own 311 website takes a problem you log</td>""",
            1,
        )
    ],
}


# DDOT's bus lanes in the road panel (#1822): a segment column, so from the next map update.
# Furth et al. (2026) also gives the raters' blind-entry flag (docs/stress/literature.md).
R_BUS_LANES = {
    "using": [
        (
            """; it does not change the level either.""",
            """; it does not change the level either."""
            + common.next_map(
                "0.46.0",
                " From the next map update, DDOT's bus lanes show too, and that bikes may use them; information only.",
                " DDOT's bus lanes show too, and that bikes may use them; information only.",
            ),
            1,
        )
    ],
    "acknowledgements": [
        (
            """The wait for a gap our junction raters are given</td>""",
            """The wait for a gap, and blind entry at side path crossings, for our junction raters</td>""",
            1,
        )
    ],
}


def _cite_live(html: str) -> str:
    """The live arrivals row cites GTFS as the WMATA row above it does (the same source number)."""
    m = re.search(r'<th scope="row">WMATA (<span class="cite">.*?</span>)</th>', html)
    assert m, "WMATA row's cite"
    old = "Transit agencies' live arrivals (GTFS-realtime)</th>"
    assert html.count(old) == 1
    return html.replace(old, "Transit agencies' live arrivals (GTFS-realtime) " + m.group(1) + "</th>")


def _replace(name: str, html: str, table: dict) -> str:
    for old, new, n in table.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html


def apply(name: str, html: str) -> str:
    if not common.V460:
        return html
    for table in (R_LIVE, R_MTB_AREAS, R_BUS_ICON, R_BLAZES, R_POST_LINKS, R_RERATE, R_311_TOWNS, R_BUS_LANES):
        html = _replace(name, html, table)
    if name == "architecture":
        html = _cite_live(html)
    return html
