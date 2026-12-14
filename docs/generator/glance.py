"""The "At a glance" panel each page opens with, before its contents: a short summary, a graphical
abstract and where to find the rest ("an overall abstract, maybe in a highlighted panel, with
graphics if possible for every page so people know where to find it", the owner, 2026-10-19)."""
import common
from common import LTS, NARROW_LH, NARROW_W, arrow, box, figure, lts_cell, path_arrow, text



def panel(fig: str, points: str, find: str) -> str:
    """fig: the graphical abstract; points: an HTML list or paragraph; find: links to the rest."""
    return f"""<div class="glance">
<h2 id="glance">At a glance</h2>
{fig}
{points}
<p class="find"><strong>Looking for something else?</strong> {find}</p>
</div>"""


# Who rates a road. Since 2026-11-13 the agencies' levels are shown beside ours, never used
# (agency_lts.COMPARISON_ONLY); the pages say so from v0.41.0.
STRESS_SOURCES = (
    [("1. Community input", "corrections, the 2026 review"), ("2. LTS formula", "OpenStreetMap, street facts"),
     ("Agency ratings", "shown beside ours, not used"), ("MDOT SHA's 5", "bikes banned: road closed")]
    if common.V410 else
    [("1. Community corrections", "approved by hand"), ("2. Local agency", "MoCo, DDOT"),
     ("3. State agency", "MDOT SHA"), ("4. LTS formula", "OpenStreetMap, street facts")]
)


def stress() -> str:
    F = "glance-stress"
    g = []
    g.append(text(10, 20, "Who rates the road" if common.V410 else "Who rates the road (first one wins)", "tb"))
    srcs = STRESS_SOURCES
    for i, (a, b) in enumerate(srcs):
        g.append(box(10, 32 + i * 50, 230, 42, [a, b], "bxa" if i == 0 else "bx"))
    g.append(arrow(F, 244, 128, 300, 128))
    g.append(text(310, 20, "One level per road", "tb"))
    for i, lv in enumerate((1, 2, 3, 4, 4.5, 5)):
        g.append(lts_cell(310, 32 + i * 32, 130, 28, lv))
    g.append(arrow(F, 444, 100, 500, 70))
    g.append(arrow(F, 444, 160, 500, 186))
    g.append(text(510, 20, "What it does", "tb"))
    g.append(box(510, 40, 240, 58, ["Colors the map", "one color and dash per level"]))
    g.append(box(510, 156, 240, 58, ["Sets routing costs", "busier roads count as longer"]))
    return figure(
        F, "Stress ratings at a glance",
        ("A road's level comes from community input, corrections approved by hand and the 2026 review of "
         "every road, and otherwise from RouteMaker's own LTS formula from OpenStreetMap and street facts. "
         "Montgomery County's, DDOT's and Maryland SHA's ratings are shown beside ours, never used as the "
         "level; Maryland SHA's 5 means bikes are banned, and closes the road. " if common.V410 else
         "Four sources can rate a road, and the first that does wins: community corrections approved by hand, "
         "a local agency (Montgomery County or DDOT), the state agency (Maryland's State Highway "
         "Administration), then RouteMaker's own LTS formula from OpenStreetMap and street facts. ")
        + "Each road gets one level: LTS 1, 2, 3, 4, 4.5 or Avoid. The level colors the map and sets what "
        "the road costs when a route is chosen.",
        760, 240, "\n".join(g),
        "Where a rating comes from, and what it is used for.",
        narrow=stress_narrow(),
    )


def routing() -> str:
    F = "glance-routing"
    g = []
    parts = [("Each stretch", "miles times its level's cost"), ("Each junction", "extra for busy crossings"),
             ("Hills, surface, turns", "as your ride type weighs them")]
    for i, (a, b) in enumerate(parts):
        g.append(box(10, 14 + i * 64, 230, 50, [a, b]))
        g.append(arrow(F, 244, 39 + i * 64, 296, 103))
    g.append(box(300, 70, 190, 66, ["Add it all up", "in calm miles"], "bxa"))
    g.append(arrow(F, 494, 103, 546, 103))
    g.append(box(550, 70, 200, 66, ["Cheapest route", "for your ride type", "and slider"], "bxa"))
    g.append(box(300, 170, 190, 44, ["Real closures", "blocked"]))
    g.append(arrow(F, 395, 168, 395, 140))
    return figure(
        F, "Routing at a glance",
        "A route's cost is the sum of three parts: each stretch costs its length times its stress level's "
        "cost, each busy junction adds extra, and hills, surface and turns count as your ride type weighs "
        "them. Real closures are blocked. Everything is added up in calm miles, and the router picks the "
        "cheapest route for your ride type and slider setting.",
        760, 226, "\n".join(g),
        "Every cost is in calm miles: a mile of quiet street counts as 1.",
        narrow=routing_narrow(),
    )


def routing_narrow() -> tuple[int, str]:
    F = "glance-routing-n"
    W = NARROW_W - 20
    g = []
    y = 8
    for a, b in [("Each stretch", "miles times its level's cost"), ("Each junction", "extra for busy crossings"),
                 ("Hills, surface, turns", "as your ride type weighs them"), ("Real closures", "blocked")]:
        g.append(box(10, y, W, 54, [a, b], lh=NARROW_LH))
        y += 62
    g.append(arrow(F, NARROW_W / 2, y - 4, NARROW_W / 2, y + 20))
    y += 24
    g.append(box(10, y, W, 54, ["Add it all up", "in calm miles"], "bxa", lh=NARROW_LH))
    y += 58
    g.append(arrow(F, NARROW_W / 2, y, NARROW_W / 2, y + 22))
    y += 26
    g.append(box(10, y, W, 74, ["Cheapest route", "for your ride type", "and slider"], "bxa", lh=NARROW_LH))
    return y + 82, "\n".join(g)


def ride_types() -> str:
    F = "glance-ride-types"
    g = []
    groups = [
        ("Transportation", ["Default, Novice and Nervous", "E-bike, Cargo Bike", "Bikeshare, Rebalance Ride",
                            "Own Bike + transit", "Bikeshare + transit", "Walk, Walk + transit"] if common.V180 else
                           ["Default, Novice and Nervous", "E-bike, Cargo Bike, Bikeshare",
                            "Own Bike + transit", "Bikeshare + transit"]),
        ("Adventure", ["Fast, Road Bike", "Tandem, Trailmaxxing", "Gravel, Mountain Goat", "Mountain Bike, Run"] if common.V230 else
                      ["Fast, Road Bike", "Trailmaxxing, Gravel", "Mountain Goat", "Mountain Bike, Run"]
                      if common.V180 else ["Fast, Trailmaxxing", "Gravel, Mountain Goat", "Mountain Bike", "Rebalance Ride"]),
        ("Group", ["Group Ride", "Mass Ride"]),
    ]
    for i, (name, items) in enumerate(groups):
        x = 10 + i * 252
        g.append(box(x, 14, 236, 40, [name], "bxa"))
        g.append(box(x, 62, 236, 120 if common.V180 else 104, items, "bx", bold_first=False))
    g.append(text(380, 210 if common.V180 else 194, "Same ratings for all; each sets how much a calmer road is worth, hills, surfaces and pace.", "ts", "middle"))
    return figure(
        F, "Ride types at a glance",
        ("Twenty" if common.V230 else "Nineteen" if common.V180 else "Fifteen") + " ride types in three groups. Transportation: Default, Novice and Nervous, E-bike, Cargo "
        "Bike, Bikeshare, " + ("Rebalance Ride, Own Bike + transit, Bikeshare + transit, Walk and Walk + transit. Adventure: " if common.V180
                               else "Own Bike + transit and Bikeshare + transit. Adventure: ")
        + "Fast, " + ("Road Bike, " + ("Tandem, " if common.V230 else "") + "Trailmaxxing, Gravel, Mountain Goat, Mountain Bike and Run" if common.V180 else
                    "Trailmaxxing, Gravel, Mountain Goat, Mountain Bike and Rebalance Ride") + ". Group: Group Ride and "
        "Mass Ride. All use the same stress ratings; each sets how much a calmer road is worth, how it "
        "treats hills and surfaces, and the pace.",
        760, 222 if common.V180 else 206, "\n".join(g),
        "Every ride type, by group.",
        narrow=ride_types_narrow(),
    )


def mass_ride() -> str:
    F = "glance-mass"
    g = []
    steps = [("Your group", "how many riders"), ("Each road", "riders per minute,", "about 100 a lane"),
             ("Each crossing", "how long to hold it,", "corkers needed"), ("The route", "that keeps the", "group flowing")]
    for i, lines in enumerate(steps):
        x = 10 + i * 190
        g.append(box(x, 30, 170, 74, list(lines), "bxa" if i in (0, 3) else "bx"))
        if i < 3:
            g.append(arrow(F, x + 172, 67, x + 188, 67))
    g.append(text(380, 134, "Not traffic stress: a mass ride takes the lane, so width and crossings decide it.", "ts", "middle"))
    return figure(
        F, "Mass Ride at a glance",
        "Mass Ride plans in four steps: the size of your group; how many riders each road can carry per "
        "minute, about 100 for each lane; how long each crossing must be held and how many corkers it needs; "
        "and from those, the route that keeps the group flowing. It does not plan by traffic stress, because "
        "a mass ride takes the lane.",
        760, 150, "\n".join(g),
        "A queueing problem, not a traffic-stress problem.",
        narrow=mass_ride_narrow(),
    )


ROLE = {"Mountain Bike": "#5b21b6", "Mountain Goat": "#9d174d", "Gravel": "#8a4b08"}


def trails() -> str:
    F = "glance-trails"
    g = []
    cols = [
        ("Mountain Bike", "Rides mountain-bike trails", ["Seeks trails, up to the", "hardest level you choose", "and links them with", "calm roads"], "Trails and topo"),
        ("Mountain Goat", "Rides climbs", ["Seeks categorized climbs,", "up to 1.5 times the", "direct distance; may use", "unrated and Green trails"], "Climbs and topo"),
        ("Gravel", "Rides mixed surfaces", ["Unpaved costs nothing", "extra, so gravel competes", "with pavement; may use", "unrated and Green trails"], "Trails and topo"),
    ]
    for i, (name, role, lines, layers) in enumerate(cols):
        x = 10 + i * 252
        colour = ROLE[name]
        g.append(f'<rect x="{x}" y="10" width="236" height="44" rx="6" fill="{colour}"/>')
        g.append(f'<text class="tw" x="{x + 118}" y="30" text-anchor="middle">{name}</text>')
        g.append(f'<text class="tw" x="{x + 118}" y="46" text-anchor="middle" style="font-weight:400">{role}</text>')
        g.append(box(x, 62, 236, 92, lines, "bx", bold_first=False))
        g.append(box(x, 162, 236, 40, ["Turns on: " + layers], "bx", bold_first=False))
    return figure(
        F, "The roles of Mountain Bike, Mountain Goat and Gravel",
        "Three off-road ride types with different jobs. Mountain Bike rides mountain-bike trails: it seeks "
        "them, up to the hardest level you choose, links them with calm roads, and turns on the trails and "
        "topo layers. Mountain Goat rides climbs: it seeks categorized climbs within 1.5 times the direct "
        "distance, may use unrated and Green trails, and turns on the climbs and topo layers. Gravel rides "
        "mixed surfaces: unpaved roads cost nothing extra, so gravel competes with pavement; it may use "
        "unrated and Green trails and turns on the trails and topo layers.",
        760, 212, "\n".join(g),
        "One job each: trails, climbs, or mixed surfaces.",
        narrow=trails_narrow(),
    )


def architecture() -> str:
    F = "glance-arch"
    g = []
    g.append(box(10, 20, 220, 50, ["OpenStreetMap", "and agency data"]))
    g.append(box(10, 90, 220, 50, ["Live feeds", "closures, bikeshare, transit"]))
    g.append(box(270, 14, 220, 62, ["Weekly rebuild", "rates every road, builds", "routing graphs and tiles"], "bxa"))
    g.append(box(270, 96, 220, 62, ["One server", "Caddy, Django, PostGIS,", "Valhalla, Photon"], "bxa"))
    g.append(arrow(F, 232, 45, 268, 45))
    g.append(arrow(F, 232, 115, 268, 125))
    g.append(arrow(F, 380, 78, 380, 94))
    for i, (a, b) in enumerate([("Web app", "React and MapLibre"), ("Android app", "a thin shell"), ("AI assistants", "the MCP connector")]):
        y = 8 + i * 54
        g.append(box(540, y, 210, 46, [a, b]))
        g.append(arrow(F, 492, 127, 538, y + 23))
    return figure(
        F, "Architecture at a glance",
        "OpenStreetMap and agency data feed a weekly rebuild, which rates every road and builds the routing "
        "graphs and map tiles for one server. The server runs Caddy, Django on PostgreSQL with PostGIS, "
        "Valhalla for routing and Photon for search, and reads live feeds for closures, bikeshare and "
        "transit. It serves the web app, the Android app and AI assistants through the MCP connector.",
        760, 172, "\n".join(g),
        "Data in, one server, three ways to use it.",
        narrow=architecture_narrow(),
    )


def accessibility() -> str:
    F = "glance-a11y"
    g = []
    cols = [("Seeing", ["High contrast", "Large text during a ride"]),
            ("Screen reader and keys", ["Accessibility mode", "Announcements"]),
            ("Hearing cues", ["Say cues with", "How much to say"])]
    for i, (need, settings) in enumerate(cols):
        x = 10 + i * 252
        g.append(box(x, 12, 236, 40, [need], "bxa"))
        g.append(arrow(F, x + 118, 54, x + 118, 70))
        g.append(box(x, 72, 236, 64, settings, "bx", bold_first=False))
    g.append(text(380, 160, "All on the Settings page, kept on each device.", "ts", "middle"))
    return figure(
        F, "Accessibility at a glance",
        "Settings by need. For seeing: High contrast, and Large text during a ride. For a screen reader and the "
        "keyboard: Accessibility mode and Announcements. For hearing cues while riding: Say cues with and How "
        "much to say. All are on the Settings page and kept on each device.",
        760, 172, "\n".join(g),
        "Which setting to reach for.",
        narrow=accessibility_narrow(),
    )


def assistants() -> str:
    F = "glance-assistants"
    g = []
    steps = [("You ask", "in your own words"), ("Your assistant", "plans with RouteMaker"),
             ("A draft", "with a link to the app"), ("You say save", "it goes to My routes")]
    for i, (a, b) in enumerate(steps):
        x = 10 + i * 190
        g.append(box(x, 20, 170, 56, [a, b], "bxa" if i in (0, 3) else "bx"))
        if i < 3:
            g.append(arrow(F, x + 172, 48, x + 188, 48))
    g.append(path_arrow(F, "M475,78 C475,112 285,112 285,80", dashed=True))
    g.append(text(380, 124, "Ask for changes as often as you like: each is a new draft.", "ts", "middle"))
    return figure(
        F, "AI assistants at a glance",
        "You ask for a route in your own words. Your assistant plans it with RouteMaker's own planner and "
        "gives you a draft with a link that opens it in the app. Ask for changes as often as you like, and "
        "each is a new draft. When you say save, the route goes to My routes.",
        760, 136, "\n".join(g),
        "Plan, look, change, save: nothing is kept until you say so.",
        narrow=assistants_narrow(),
    )


def acknowledgements() -> str:
    F = "glance-ack"
    g = []
    for i, (a, b) in enumerate([("Mappers", "OpenStreetMap volunteers"), ("Public agencies", "ratings, counts, closures"),
                                ("Researchers", "the LTS method, flow studies"), ("Open source", "the software it is built from")]):
        x = 10 + i * 188
        g.append(box(x, 14, 176, 54, [a, b]))
        g.append(arrow(F, x + 88, 70, 380, 106))
    g.append(box(290, 110, 180, 40, ["RouteMaker"], "bxa"))
    return figure(
        F, "Acknowledgements at a glance",
        "Four groups whose work RouteMaker is built on: the volunteers who map the region in OpenStreetMap, "
        "the public agencies that publish ratings, traffic counts and closures, the researchers whose "
        "methods it follows, and the open source projects it is built from.",
        760, 162, "\n".join(g),
        "Who made RouteMaker possible.",
        narrow=acknowledgements_narrow(),
    )



# ---- Phone layouts (NARROW_W wide): the same content restacked top to bottom. ----

W = NARROW_W - 20
CX = NARROW_W / 2


def _lines(x, y, rows, cls="ts", anchor="start", lh=NARROW_LH):
    return "\n".join(text(x, y + i * lh, r, cls, anchor) for i, r in enumerate(rows))


def stress_narrow() -> tuple[int, str]:
    F = "glance-stress-n"
    g = [_lines(10, 22, ["Who rates the road"] if common.V410 else ["Who rates the road", "(first one wins)"], "tb")]
    y = 54
    srcs = STRESS_SOURCES
    for i, (a, b) in enumerate(srcs):
        g.append(box(10, y, W, 54, [a, b], "bxa" if i == 0 else "bx", lh=NARROW_LH))
        y += 60
    g.append(arrow(F, CX, y, CX, y + 22))
    y += 46
    g.append(text(10, y, "One level per road", "tb"))
    y += 12
    for i, lv in enumerate((1, 2, 3, 4, 4.5, 5)):
        r, c = divmod(i, 3)
        g.append(lts_cell(10 + c * 100, y + r * 40, 100, 34, lv))
    y += 82
    g.append(arrow(F, CX, y, CX, y + 22))
    y += 46
    g.append(text(10, y, "What it does", "tb"))
    y += 12
    g.append(box(10, y, W, 54, ["Colors the map", "one color and dash per level"], lh=NARROW_LH))
    y += 62
    g.append(box(10, y, W, 54, ["Sets routing costs", "busier roads count as longer"], lh=NARROW_LH))
    return y + 62, "\n".join(g)


def ride_types_narrow() -> tuple[int, str]:
    g = []
    y = 8
    groups = [
        ("Transportation", ["Default, Novice and Nervous", "E-bike, Cargo Bike", "Bikeshare, Rebalance Ride",
                            "Own Bike + transit", "Bikeshare + transit", "Walk, Walk + transit"] if common.V180 else
                           ["Default, Novice and Nervous", "E-bike, Cargo Bike, Bikeshare",
                            "Own Bike + transit", "Bikeshare + transit"]),
        ("Adventure", ["Fast, Road Bike", "Tandem, Trailmaxxing", "Gravel, Mountain Goat", "Mountain Bike, Run"] if common.V230 else
                      ["Fast, Road Bike", "Trailmaxxing, Gravel", "Mountain Goat", "Mountain Bike, Run"]
                      if common.V180 else ["Fast, Trailmaxxing", "Gravel, Mountain Goat", "Mountain Bike", "Rebalance Ride"]),
        ("Group", ["Group Ride", "Mass Ride"]),
    ]
    for name, items in groups:
        g.append(box(10, y, W, 36, [name], "bxa", lh=NARROW_LH))
        y += 42
        h = len(items) * NARROW_LH + 16
        g.append(box(10, y, W, h, items, "bx", bold_first=False, lh=NARROW_LH))
        y += h + 16
    g.append(_lines(CX, y + 8, ["Same ratings for all; each sets how", "much a calmer road is worth, hills,",
                                "surfaces and pace."], "ts", "middle"))
    return y + 60, "\n".join(g)


def mass_ride_narrow() -> tuple[int, str]:
    F = "glance-mass-n"
    g = []
    y = 8
    steps = [("Your group", "how many riders"), ("Each road", "riders per minute,", "about 100 a lane"),
             ("Each crossing", "how long to hold it,", "corkers needed"), ("The route", "that keeps the", "group flowing")]
    for i, lines in enumerate(steps):
        h = len(lines) * NARROW_LH + 14
        g.append(box(10, y, W, h, list(lines), "bxa" if i in (0, 3) else "bx", lh=NARROW_LH))
        y += h
        if i < 3:
            g.append(arrow(F, CX, y + 2, CX, y + 22))
            y += 26
    g.append(_lines(CX, y + 26, ["Not traffic stress: a mass ride takes", "the lane, so width and crossings",
                                 "decide it."], "ts", "middle"))
    return y + 78, "\n".join(g)


def trails_narrow() -> tuple[int, str]:
    g = []
    y = 8
    cols = [
        ("Mountain Bike", "Rides mountain-bike trails", ["Seeks trails, up to the", "hardest level you choose", "and links them with", "calm roads"], "Trails and topo"),
        ("Mountain Goat", "Rides climbs", ["Seeks categorized climbs,", "up to 1.5 times the", "direct distance; may use", "unrated and Green trails"], "Climbs and topo"),
        ("Gravel", "Rides mixed surfaces", ["Unpaved costs nothing", "extra, so gravel competes", "with pavement; may use", "unrated and Green trails"], "Trails and topo"),
    ]
    for name, role, lines, layers in cols:
        g.append(f'<rect x="10" y="{y}" width="{W}" height="50" rx="6" fill="{ROLE[name]}"/>')
        g.append(f'<text class="tw" x="{CX}" y="{y + 21}" text-anchor="middle">{name}</text>')
        g.append(f'<text class="tw" x="{CX}" y="{y + 41}" text-anchor="middle" style="font-weight:400">{role}</text>')
        y += 56
        g.append(box(10, y, W, 94, lines, "bx", bold_first=False, lh=NARROW_LH))
        y += 100
        g.append(box(10, y, W, 36, ["Turns on: " + layers], "bx", bold_first=False, lh=NARROW_LH))
        y += 54
    return y - 10, "\n".join(g)


def architecture_narrow() -> tuple[int, str]:
    F = "glance-arch-n"
    g = []
    g.append(box(10, 8, W, 54, ["OpenStreetMap", "and agency data"], lh=NARROW_LH))
    g.append(arrow(F, CX, 64, CX, 86))
    g.append(box(10, 90, W, 74, ["Weekly rebuild", "rates every road, builds", "routing graphs and tiles"], "bxa", lh=NARROW_LH))
    # Live feeds sit beside the rebuild's arrow; both lead into the server.
    g.append(arrow(F, 70, 166, 70, 294))
    g.append(box(130, 184, 180, 94, ["Live feeds", "closures,", "bikeshare,", "transit"], lh=NARROW_LH))
    g.append(arrow(F, 220, 280, 220, 294))
    g.append(box(10, 298, W, 74, ["One server", "Caddy, Django, PostGIS,", "Valhalla, Photon"], "bxa", lh=NARROW_LH))
    y = 392
    g.append(f'<path class="ar" d="M24,374 L24,{y + 2 * 62 + 27}"/>')
    for i, (a, b) in enumerate([("Web app", "React and MapLibre"), ("Android app", "a thin shell"), ("AI assistants", "the MCP connector")]):
        yy = y + i * 62
        g.append(box(42, yy, NARROW_W - 52, 54, [a, b], lh=NARROW_LH))
        g.append(arrow(F, 24, yy + 27, 40, yy + 27))
    return y + 3 * 62, "\n".join(g)


def accessibility_narrow() -> tuple[int, str]:
    F = "glance-a11y-n"
    g = []
    y = 8
    cols = [("Seeing", ["High contrast", "Large text during a ride"]),
            ("Screen reader and keys", ["Accessibility mode", "Announcements"]),
            ("Hearing cues", ["Say cues with", "How much to say"])]
    for need, settings in cols:
        g.append(box(10, y, W, 36, [need], "bxa", lh=NARROW_LH))
        g.append(arrow(F, CX, y + 38, CX, y + 54))
        g.append(box(10, y + 56, W, 56, settings, "bx", bold_first=False, lh=NARROW_LH))
        y += 128
    g.append(_lines(CX, y + 8, ["All on the Settings page, kept on", "each device."], "ts", "middle"))
    return y + 40, "\n".join(g)


def assistants_narrow() -> tuple[int, str]:
    F = "glance-assistants-n"
    g = []
    steps = [("You ask", "in your own words"), ("Your assistant", "plans with RouteMaker"),
             ("A draft", "with a link to the app"), ("You say save", "it goes to My routes")]
    y = 8
    BW = NARROW_W - 60
    mids = []
    for i, (a, b) in enumerate(steps):
        g.append(box(10, y, BW, 54, [a, b], "bxa" if i in (0, 3) else "bx", lh=NARROW_LH))
        mids.append(y + 27)
        y += 54
        if i < 3:
            g.append(arrow(F, 10 + BW / 2, y + 2, 10 + BW / 2, y + 22))
            y += 24
    # Changes loop back from the draft to the assistant.
    g.append(path_arrow(F, f"M{12 + BW},{mids[2]} C{BW + 52},{mids[2]} {BW + 52},{mids[1]} {14 + BW},{mids[1]}", dashed=True))
    g.append(_lines(CX, y + 26, ["Ask for changes as often as you like:", "each is a new draft."], "ts", "middle"))
    return y + 58, "\n".join(g)


def acknowledgements_narrow() -> tuple[int, str]:
    F = "glance-ack-n"
    g = []
    BW = NARROW_W - 58
    BX = NARROW_W - 24
    y = 8
    mids = []
    for a, b in [("Mappers", "OpenStreetMap volunteers"), ("Public agencies", "ratings, counts, closures"),
                 ("Researchers", "the LTS method, flow studies"), ("Open source", "the software it is built from")]:
        g.append(box(10, y, BW, 54, [a, b], lh=NARROW_LH))
        g.append(f'<path class="ar" d="M{10 + BW},{y + 27} L{BX},{y + 27}"/>')
        mids.append(y + 27)
        y += 62
    y += 8
    g.append(box(10, y, BW, 40, ["RouteMaker"], "bxa", lh=NARROW_LH))
    g.append(path_arrow(F, f"M{BX},{mids[0]} L{BX},{y + 20} L{12 + BW},{y + 20}"))
    return y + 48, "\n".join(g)
