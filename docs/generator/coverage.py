"""Where it works: the areas the map covers, each with its level of support, and the long-term map.

The levels are the owner's (2026-12-23). An area's level, and what it has beyond it, is kept in
AREAS below: change it there when a rating load, a feed or a map goes live, then rebuild. The
outlines are coverage-map.json, drawn by scripts/areas/draw_coverage_map.py.
"""

from common import OPEN, Refs, next_map, page
from figures import coverage as fig

REFS = Refs([
    "gtfs",
    ("cabi_gbfs", "pogoh_gbfs"),
    "rm_junctions",
    "rm_closure_agent",
    "census_cb",
    "rm_pieces",
])
c = REFS.c

# The planned pieces' names in number order (docs/chunked-build/pieces.json, through the map's data).
PIECES = fig.MAPS["us"]["names"]

LEVELS = [
    (0, "Scheduled", "Planned. Nothing there on the map yet."),
    (1, "Roads and trails", "Roads and paths rated for traffic stress, trails included. Junctions are estimated."),
    (2, "Transit", f'Bus and train timetables {c("gtfs")}, and bikeshare where there is one {c("cabi_gbfs")}.'),
    (3, "Rated junctions", f'Junctions rated one move at a time, not estimated {c("rm_junctions")}.'),
    (4, "Live updates", f'Closures found automatically {c("rm_closure_agent")}, and live train and bus times.'),
]

# 311 links belong to no level yet (the owner's decision is pending): each area that has them
# lists them with this line. If they join a level, name them in LEVELS and drop it here.
LINKS_311 = "311 links."

_LIVE_SOON = next_map("0.46.0", "", " Live arrivals where the agency publishes them.")

# `also` is what an area has past its level; `gaps`, what is missing within it.
AREAS = [
    {
        "key": "dc-baltimore", "level": 4, "name": "Washington, DC to Baltimore",
        "also": LINKS_311,
        "gaps": next_map(
            "0.46.0",
            "Live times are Metro's trains and Metrobus only; every other system shows its timetable.",
            "Live arrivals show only where the agency publishes them; other systems show their timetable.",
        ),
    },
    {
        "key": "virginia", "level": 2, "name": "Virginia: Richmond, Charlottesville and the Shenandoah Valley",
        "also": f"Closures from trail, park and city pages.{_LIVE_SOON} {LINKS_311}",
        "gaps": "Junctions are estimated. No bikeshare on the map.",
    },
    {
        "key": "western-md-pittsburgh", "level": 2, "name": "Western Maryland and Pittsburgh",
        "also": f"Closures from trail, park and road agency pages.{_LIVE_SOON} {LINKS_311}",
        "gaps": "Junctions are estimated. Buses in Cumberland and Morgantown are missing.",
    },
    {
        "key": "southwest-florida", "level": 1, "name": "Southwest Florida",
        "also": f"Rated junctions. Closures from road and park agency pages.{_LIVE_SOON} {LINKS_311}",
        "gaps": "Buses are in for Sarasota and Manatee counties only, not Fort Myers or Naples, so it isn't level 2 yet.",
    },
    {"key": "virginia-rest", "level": 0, "name": "The rest of Virginia"},
    {"key": "west-virginia", "level": 0, "name": "The rest of West Virginia"},
    {"key": "maryland-delaware", "level": 0, "name": "Delaware and Maryland's Eastern Shore"},
]


def _level(n):
    return f'<span class="lvl k{n}">{n}</span>'


def _levels():
    return "\n".join(
        f'<tr><th scope="row">{_level(n)} {name}</th><td>{what}</td></tr>' for n, name, what in LEVELS
    )


def _areas():
    rows = [
        f'<tr><th scope="row">{_level(a["level"])} {a["name"]}</th>'
        f'<td><strong>Also:</strong> {a["also"]}<br><strong>Gaps:</strong> {a["gaps"]}</td></tr>'
        for a in AREAS if a["level"]
    ]
    rows += [
        f'<tr><th scope="row">{_level(0)} {a["name"]}</th><td>Next.</td></tr>' for a in AREAS if not a["level"]
    ]
    return "\n".join(rows)


INTRO = """
<p class="lead">RouteMaker's map covers Washington, DC to Baltimore, Virginia from Richmond to the Shenandoah
Valley, western Maryland and Pittsburgh, and Southwest Florida. Some areas have more than others: a level from 0 to 4
says how much.</p>

"""

LEVELS_TEXT = f"""<h2 id="levels">The five levels</h2>{OPEN}
<p>Each level includes the ones below it.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="The five levels">
<table>
<caption>What each level gives you</caption>
<thead><tr><th scope="col">Level</th><th scope="col">What you get</th></tr></thead>
<tbody>
{_levels()}
</tbody>
</table>
</div>
<p class="note"><strong>At level 1, closures aren't tracked.</strong> No closure on the map there doesn't mean
nothing is closed, unless the area's own line below lists closures. Junctions are estimated from the roads that
meet.</p>
<p>These levels say how much the map has. They are not the <a href="/about/stress.html">stress ratings</a>, LTS 1 to
4, which say how a road feels to ride.</p>

"""

NOW = f"""<h2 id="areas">Today and next</h2>{OPEN}
{fig.today(AREAS)}
<div class="table-wrap" tabindex="0" role="region" aria-label="Each area and its level">
<table>
<caption>Each area and its level</caption>
<thead><tr><th scope="col">Level and area</th><th scope="col">What to know</th></tr></thead>
<tbody>
{_areas()}
</tbody>
</table>
</div>
<p><strong>311 links</strong>: Reports opens the right local website for a street problem you log. Closures read from
agency pages cover only what those agencies post.</p>

"""

LATER = f"""<h2 id="long-term">The long-term map</h2>{OPEN}
<p>The plan is all of the lower 48 states, in {len(PIECES)} pieces. The aim is level 1 in as many places as
possible first, then more where it's warranted. Past the areas marked next, there is no set order, and nothing here has
a date.</p>
{fig.long_term(AREAS, PIECES)}
<details class="more"><summary>More: how levels and pieces are decided</summary>
<div class="more-body">
<h3>How an area gets its level</h3>
<p>An area's level is the highest one it meets with every level below it, across most of the area. What it has past
that is listed beside it. So Southwest Florida, with rated junctions but few of its buses, is at level 1.</p>
<h3>How the pieces are drawn</h3>
<ul>
<li>Each is a group of whole counties {c("census_cb")}, and a metro area stays in one piece, across state lines. One
county, Queen Anne's in Maryland, goes with the Delmarva instead of Baltimore.</li>
<li>Borders run where few roads cross.</li>
<li>Pieces are similar in size, about 1.4 to 1.6 million OpenStreetMap roads and paths each, so any of them can be
prepared on the same kind of machine {c("rm_pieces")}.</li>
<li>They are only how the map gets built. A route would cross from one to the next as if the line weren't there.</li>
</ul>
<h3>The {len(PIECES)} pieces</h3>
<ol class="pieces">
{"".join(f"<li>{name}</li>" for name in PIECES)}
</ol>
</div></details>

"""

STYLE = """<style>
  :root { --l0: #ece9e6; --l1: #d9ccf0; --l2: #ab8edb; --l3: #7c52bd; --l4: #4c1d95; --i1: #1c1917; --i4: #ffffff; --hatch: #6b46a8; --land: #f5f5f4; }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) { --l0: #3b3633; --l1: #4b3a75; --l2: #7d5fc0; --l3: #a98be6; --l4: #ddd0ff; --i1: #ffffff; --i4: #1c1917; --hatch: #b9a0ee; --land: #292524; }
  }
  .l0 { fill: var(--l0); } .l1 { fill: var(--l1); } .l2 { fill: var(--l2); } .l3 { fill: var(--l3); } .l4 { fill: var(--l4); }
  .hatch { stroke: var(--hatch); stroke-width: 2; }
  .land { fill: var(--land); stroke: var(--muted); }
  .land, .state, .piece { stroke-width: 0.8; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
  .state, .piece { fill: none; }
  .state { stroke: var(--muted); opacity: 0.45; }
  .piece { stroke: var(--fg); stroke-width: 1.3; }
  .badge { fill: var(--bg); stroke: var(--fg); stroke-width: 1.5; }
  .city { fill: var(--fg); stroke: var(--bg); stroke-width: 1; }
  .place, .num { fill: var(--fg); stroke: var(--bg); stroke-width: 3px; stroke-linejoin: round; paint-order: stroke; font: 600 12.5px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; }
  .lvl { display: inline-block; min-width: 1.6em; padding: 0 0.3em; border: 1px solid var(--fg); border-radius: 1em; text-align: center; font-weight: 700; }
  .k0 { background: var(--l0); } .k1 { background: var(--l1); }
  .k1, .k2 { color: var(--i1); } .k3, .k4 { color: var(--i4); }
  .k2 { background: var(--l2); } .k3 { background: var(--l3); } .k4 { background: var(--l4); }
  ol.pieces { columns: 13rem; }
</style>
"""

html = page(
    "coverage",
    "Where it works",
    "The areas RouteMaker's map covers, what each has from level 0 to 4, and the long-term plan for the lower 48 states.",
    "".join([INTRO, LEVELS_TEXT, NOW, LATER]),
    REFS,
).replace("</head>", STYLE + "</head>", 1)
