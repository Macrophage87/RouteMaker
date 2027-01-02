"""Where it works: the areas the map covers, each with its level of support, and the long-term map.

The levels are the owner's (2026-12-23). An area's level, and what it has beyond it, is kept in
AREAS below: change it there when a rating load, a feed or a map goes live, then rebuild. The
outlines are coverage-map.json, drawn by scripts/areas/draw_coverage_map.py.
"""

from common import OPEN, Refs, next_map, next_release, page
from figures import coverage as fig

REFS = Refs([
    "gtfs",
    ("cabi_gbfs", "pogoh_gbfs", "indego_gbfs"),
    "rm_junctions",
    "rm_closure_agent",
    "census_cb",
    "rm_pieces",
])
c = REFS.c

# The planned pieces' names in number order (docs/chunked-build/pieces.json, through the map's data).
PIECES = fig.MAPS["us"]["names"]

LEVELS = [
    (0, "Scheduled", "Planned, not on the map yet."),
    (1, "Roads and trails", "Roads and paths rated for traffic stress, trails included. Junctions are estimated. "
        "Links to local 311 sites."),
    (2, "Transit", f'Bus and train timetables {c("gtfs")}, and the local bikeshare where there is one {c("cabi_gbfs")}.'),
    (3, "Rated junctions", f'Junctions rated one move at a time, not estimated {c("rm_junctions")}.'),
    (4, "Live updates", f'Closures found automatically {c("rm_closure_agent")}, and live train and bus times.'),
]

# Their bus agencies, and the Tide, came with v0.53.0 (the owner, 2026-12-27: "add every transit
# system and bikeshare with the map").
_TRANSIT_IN = next_release("0.53.0", 1, 2)
_LIVE_SOON = next_release("0.48.0", "", " Live arrivals where the agency publishes them.")
_LIVE_TOO = next_release("0.53.0", "", " Live arrivals where the agency publishes them.")

# `also` is what an area has past its level; `gaps`, what is missing within it. At level 0, `planned`
# has no build of its map yet; the others are next.
AREAS = [
    {
        "key": "dc-baltimore", "level": 4, "name": "Washington, DC to Baltimore",
        "also": "",
        "gaps": next_release(
            "0.48.0",
            "Live times are Metro's trains and Metrobus only; every other system shows its timetable.",
            "Live arrivals show only where the agency publishes them; other systems show their timetable.",
        ),
    },
    {
        "key": "virginia", "level": 2, "name": "Virginia: Richmond, Charlottesville and the Shenandoah Valley",
        "also": f"Closures from trail, park and city pages.{_LIVE_SOON}",
        "gaps": next_release(
            "0.53.0",
            "Junctions are estimated. No bikeshare on the map.",
            "Junctions are estimated. No live counts for Richmond's bikeshare.",
        ),
    },
    {
        "key": "western-md-pittsburgh", "level": 2, "name": "Western Maryland and Pittsburgh",
        "also": f"Closures from trail, park and road agency pages.{_LIVE_SOON}",
        "gaps": next_release("0.53.0", "Junctions are estimated. No buses in Morgantown.", "Junctions are estimated. Few buses in Morgantown."),
    },
    {
        "key": "southwest-florida", "level": 3, "name": "Southwest Florida",
        "also": f"Closures from road and park agency pages.{_LIVE_SOON}",
        "gaps": "No live times for Fort Myers buses. No bikeshare on the map.",
    },
    # On the map since the 2026-12-25 build (v0.52.0).
    {
        "key": "virginia-rest", "level": _TRANSIT_IN, "name": "The rest of Virginia",
        "also": f"Closures from some park, trail and city pages.{_LIVE_TOO}",
        "gaps": "Junctions are estimated.",
    },
    {
        "key": "west-virginia", "level": _TRANSIT_IN, "name": "The rest of West Virginia",
        "also": f"Closures from some park, trail and city pages.{_LIVE_TOO}",
        "gaps": "Junctions are estimated." + next_release("0.53.0", "", " No buses in Wheeling, Weirton or Summersville."),
    },
    {
        "key": "maryland-delaware", "level": _TRANSIT_IN, "name": "Delaware, Maryland's Eastern Shore and southern St. Mary's County",
        "also": "Closures from some park and city pages, Maryland's and Delaware's work zones, and Maryland's Road Closure Reporter." + _LIVE_TOO,
        "gaps": "Junctions are estimated." + next_release("0.53.0", "", " No live times for DART buses."),
    },
    # Pennsylvania to Maine, each at level 2. The first came with v0.53.0's map; the other four
    # together with v0.56.0's (the owner, 2026-12-31).
    {
        "key": "pennsylvania-south-jersey", "level": next_map("0.53.0", 0, 2),
        "name": "Philadelphia, the rest of southern and western Pennsylvania, and South Jersey",
        "also": "Closures from some park, trail, city and county pages. Live arrivals where the agency publishes them.",
        "gaps": "Junctions are estimated. Live bikeshare counts only in Philadelphia.",
    },
    {
        "key": "northern-pennsylvania", "level": 2, "name": "Northern Pennsylvania",
        "also": "Closures from some park, forest, city and township pages. Live arrivals where the agency publishes them.",
        "gaps": "Junctions are estimated.",
    },
    {
        "key": "new-york-city", "level": 2, "name": "New York City, Long Island and North Jersey",
        "also": "Closures from some park and township pages. Live arrivals where the agency publishes them.",
        "gaps": "Junctions are estimated. Live bikeshare counts only for Citi Bike and Stony Brook.",
    },
    {
        "key": "new-england", "level": 2, "name": "New England and the lower Hudson Valley",
        "also": "Closures from some park, city and town pages, and from Rhode Island's DOT. Live arrivals where the agency publishes them.",
        "gaps": "Junctions are estimated. Live bikeshare counts only for Bluebikes around Boston.",
    },
    {
        "key": "upstate-new-york", "level": 2, "name": "Upstate New York",
        "also": "Closures from some trail, park and county pages. Live arrivals where the agency publishes them.",
        "gaps": "Junctions are estimated. Live bikeshare counts only in Buffalo.",
    },
    # North Carolina to Florida: no build of their map yet.
    {"key": "carolinas", "level": 0, "planned": True, "name": "North and South Carolina"},
    {"key": "georgia", "level": 0, "planned": True, "name": "Georgia"},
    {"key": "florida", "level": 0, "planned": True, "name": "The rest of Florida"},
]


def _level(n):
    return f'<span class="lvl k{n}">{n}</span>'


def _levels():
    return "\n".join(
        f'<tr><th scope="row">{_level(n)} {name}</th><td>{what}</td></tr>' for n, name, what in LEVELS
    )


def _also(area):
    return f'<strong>Also:</strong> {area["also"]}<br>' if area["also"] else ""


def _areas():
    rows = [
        f'<tr><th scope="row">{_level(a["level"])} {a["name"]}</th>'
        f'<td>{_also(a)}<strong>Gaps:</strong> {a["gaps"]}</td></tr>'
        for a in AREAS if a["level"]
    ]
    rows += [
        f'<tr><th scope="row">{_level(0)} {a["name"]}</th><td>{"Planned" if a.get("planned") else "Next"}.</td></tr>'
        for a in AREAS if not a["level"]
    ]
    return "\n".join(rows)


INTRO = f"""
<p class="lead">RouteMaker covers Virginia and West Virginia to Maine, and Southwest Florida. Each area has a level, 0 to 4, for how much it has.</p>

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
<p class="note"><strong>Below level 4, closures aren't tracked</strong> unless the area's line below says so. No
closures shown doesn't mean nothing is closed.</p>
<p>These are not the <a href="/about/stress.html">stress ratings</a>, LTS 1 to 4, which say how a road feels to
ride.</p>

"""

NOW = f"""<h2 id="areas">Today and planned</h2>{OPEN}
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
<p>Closures from agency pages cover only what those agencies post.</p>

"""

LATER = f"""<h2 id="long-term">The long-term map</h2>{OPEN}
<p>The plan is the lower 48 states, in {len(PIECES)} pieces: level 2 in as many places as possible first, then more
where it's warranted. There are no dates, and no set order after the areas marked planned.</p>
{fig.long_term(AREAS, PIECES)}
<details class="more"><summary>More: how levels and pieces are decided</summary>
<div class="more-body">
<h3>How an area gets its level</h3>
<p>An area's level is the highest one it meets, with every level below it, across most of the area.</p>
<h3>How the pieces are drawn</h3>
<ul>
<li>Each is a group of whole counties {c("census_cb")}. Metro areas stay whole, even across state lines, and borders
run where few roads cross.</li>
<li>Each has about 1.4 to 1.6 million OpenStreetMap roads and paths, so any can be prepared on the same kind of machine
{c("rm_pieces")}. Routes would cross between them as normal.</li>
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
