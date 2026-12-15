"""AI assistants: the MCP server and the site's /mcp connector ("Document the MCP server, towards the
end", the owner, 2026-10-20). Facts from mcp/README.md, mcp/routemaker_mcp.py and src/core/connector.py."""
import common
from common import NARROW_W, LazyRefs, arrow, box, figure, page, table, text
from content import nbox, nflow, ntext
import glance

GH = "https://github.com/Macrophage87/RouteMaker/blob/main"
R = LazyRefs([
    ("mcp", 'Model Context Protocol, an open standard for connecting AI assistants to tools. <a href="https://modelcontextprotocol.io/">modelcontextprotocol.io</a>'),
    ("readme", f'RouteMaker\'s MCP server and its README. <a href="{GH}/mcp/README.md">mcp/README.md</a>; <a href="{GH}/mcp/routemaker_mcp.py">mcp/routemaker_mcp.py</a>'),
    ("connector", f'RouteMaker\'s web connector, at /mcp on the site. <a href="{GH}/src/core/connector.py">src/core/connector.py</a>'),
    ("oauth", 'OAuth 2.1 with PKCE, and Dynamic Client Registration (RFC 7591). <a href="https://oauth.net/2.1/">oauth.net/2.1</a>; <a href="https://www.rfc-editor.org/rfc/rfc7591">rfc-editor.org/rfc/rfc7591</a>'),
    ("stations", 'Metro Station Entrances and Metro Stations, Open Data DC, CC BY 4.0. <a href="https://opendata.dc.gov/">opendata.dc.gov</a>'),
])
c = R.c
# v0.12.2 (#469): the save-only key is retired, so the server on your own computer plans and writes
# GPX files only; (#467) instance admins can draft Featured routes posts through the connector.
V122 = common.V122
# v0.12.3 (#482): plans list what the route rides; via spurs trimmed; names searched near the route.
V123 = common.V123
# v0.18.0 (#890): route_segments, ride_conditions, my_routes; avoid, alternatives, pace_mph, follow.
V180 = common.V180
LOCAL_SUB = "plans and writes GPX" if V122 else "with a save key"

# ---- Figure: the two ways in ---------------------------------------------------------------
F = "mcp-paths"
g = []
g.append(box(10, 20, 170, 56, ["Claude on the web", "or the phone apps"], "bxa"))
g.append(box(10, 120, 170, 56, ["Claude Desktop, Claude", "Code or another app"], "bxa"))
g.append(box(240, 20, 200, 56, ["The site's /mcp", "signed in, with your Allow"]))
g.append(box(240, 120, 200, 56, ["The server on your", "computer, plans and GPX" if V122 else "computer, with a save key"]))
g.append(arrow(F, 182, 48, 238, 48))
g.append(arrow(F, 182, 148, 238, 148))
g.append(box(500, 60, 250, 76, ["RouteMaker's route request", "the same one the app makes", "same planner, same ratings"], "bxa"))
g.append(arrow(F, 442, 48, 498, 86))
g.append(arrow(F, 442, 148, 498, 112))
# The phone layout: the two ways in side by side, each its own column, meeting at the route request.
pn = []
cols = [(("Claude on the web", ["or the phone apps"]), ("The site's /mcp", ["signed in, with your Allow"])),
        (("Claude Desktop, Claude Code or another app", []), ("The server on your computer", [LOCAL_SUB]))]
ha = max(nbox(0, 0, 145, a[0], a[1])[1] for a, _ in cols)
hb = max(nbox(0, 0, 145, b[0], b[1])[1] for _, b in cols)
for j, (a, b) in enumerate(cols):
    x = 10 + j * 155
    pn.append(nbox(x, 8, 145, a[0], a[1], "bxa", min_h=ha)[0])
    pn.append(arrow(F + "-n", x + 72.5, 8 + ha + 2, x + 72.5, 8 + ha + 25))
    pn.append(nbox(x, 8 + ha + 28, 145, b[0], b[1], min_h=hb)[0])
    pn.append(arrow(F + "-n", x + 72.5, 8 + ha + 28 + hb + 2, x + 72.5, 8 + ha + 28 + hb + 25))
yb = 8 + ha + 28 + hb
sc, hc = nbox(10, yb + 28, 300, "RouteMaker's route request", ["the same one the app makes", "same planner, same ratings"], "bxa")
pn.append(sc)
fig_paths = figure(
    F, "Two ways to connect an assistant",
    "Claude on the web or the Claude phone apps connects to the site's own /mcp address, after you sign "
    "in to RouteMaker and allow it. Claude Desktop, Claude Code or another assistant app can instead run "
    "RouteMaker's server on your own computer, " + ("which plans routes and writes GPX files but cannot "
    "save to My routes" if V122 else "with a save-only key") + ". Both reach RouteMaker's route "
    "request, the same one the app makes, so a route has the same planner and the same ratings.",
    760, 196, "\n".join(g),
    "Either way, the assistant plans through the app's own route request.",
    narrow=(yb + 28 + hc + 8, "\n".join(pn)),
)

# ---- Figure: a draft's life ----------------------------------------------------------------
F = "mcp-drafts"
g = []
steps = [("You ask", "in your own words"), ("Draft 1", "with a link to open it"), ("You look", "in the app"),
         ("Draft 2", "revised; draft 1 kept"), ("You say save", "My routes or GPX")]
for i, (a, b) in enumerate(steps):
    x = 10 + i * 150
    g.append(box(x, 30, 136, 56, [a, b], "bxa" if i in (0, 4) else "bx"))
    if i < 4:
        g.append(arrow(F, x + 138, 58, x + 148, 58))
g.append(text(380, 118, "Or change the route in the app yourself and paste its address back: that becomes a draft too.", "ts", "middle"))
dn, ny = nflow(F + "-n", [(a, [b], "bxa" if i in (0, 4) else "bx") for i, (a, b) in enumerate(steps)], gap=24)
sb, ny = ntext(10, ny + 28, "Or change the route in the app yourself and paste its address back: that becomes a draft too.", "ts")
dn += sb
fig_drafts = figure(
    F, "How a route goes from a request to My routes",
    "You ask for a route in your own words. The assistant plans a first draft, with a link that opens it "
    "in the app. You look at it and ask for changes, and the assistant plans a second draft, keeping the "
    "first to go back to. When it is right, you say save, and the draft goes to My routes or a GPX file. "
    "You can also change the route in the app yourself and paste its address back, which makes a draft too.",
    760, 134, "\n".join(g),
    "Nothing is saved until you say so.",
    narrow=(ny, dn),
)

# ---- Figure: what the connection can and cannot do ----------------------------------------
F = "mcp-reach"
g = []
g.append(text(185, 20, "Can", "tb", "middle"))
g.append(text(575, 20, "Cannot", "tb", "middle"))
can = ["Search places and Metro stations", "Plan and revise routes, any ride type", "Open a RouteMaker link you paste",
       "Save to My routes on the web, when you ask" if V122 else "Add a route to My routes, when you ask", "Give a route as GPX"]
if V180:
    can.insert(3, "Read My routes on the web, when you ask")
cannot = ([] if V180 else ["Read your saved routes"]) + ["Change or delete any route", "Sign in to the site as you",
          "Change your account or settings", "See anything about other riders"]
for i, s in enumerate(can):
    g.append(box(10, 32 + i * 40, 350, 32, [s], "bxa", bold_first=False))
for i, s in enumerate(cannot):
    g.append(box(400, 32 + i * 40, 350, 32, [s], "bx", bold_first=False))
rn = []
ny = 8
for head, items, cls in (("Can", can, "bxa"), ("Cannot", cannot, "bx")):
    rn.append(text(10, ny + 18, head, "tb"))
    ny += 30
    for item in items:
        sb, h = nbox(10, ny, 300, None, [item], cls)
        rn.append(sb)
        ny += h + 6
    ny += 14
fig_reach = figure(
    F, "What an assistant can and cannot do",
    "An assistant connected to RouteMaker can search places and Metro stations, plan and revise routes on "
    "any ride type, open a RouteMaker link you paste, add a route to My routes when you ask"
    + (" (through the connector on the web; on your own computer it writes a GPX file instead)" if V122 else "")
    + (", read your saved routes on the web when you ask it to plan from one" if V180 else "")
    + ", and give a route as GPX. It cannot " + ("" if V180 else "read your saved routes, ") + "change or delete any route, sign in to "
    "the site as you, change your account or settings, or see anything about other riders."
    + (" For instance admins, the connector can also write a Featured routes post as a draft." if V122 else ""),
    760, 276 if V180 else 236, "\n".join(g),
    "For riders, the connection can add to My routes and read it, but never change it." if V180 else "For riders, the connection can only add." if V122 else "The connection, and the save-only key, can only add.",
    narrow=(ny - 12, "\n".join(rn)),
)

# ---- Figure: the Metro loop builder --------------------------------------------------------
F = "mcp-loop"
g = []
steps = [("Ring of points", "at or just past Metro", "stations, round DC"), ("Plan the loop", "on the ride type", "you asked for"),
         ("Rescale once", "if it is more than", "12% off the target"), ("Repair", "add the nearest station", "where it strays")]
for i, lines in enumerate(steps):
    x = 10 + i * 190
    g.append(box(x, 24, 170, 72, list(lines), "bxa" if i == 0 else "bx"))
    if i < 3:
        g.append(arrow(F, x + 172, 60, x + 188, 60))
g.append(text(380, 126, "Up to 4 plans by default (6 at most); the best loop found is the draft.", "ts", "middle"))
ln, ny = nflow(F + "-n", [(lines[0], [" ".join(lines[1:])], "bxa" if i == 0 else "bx") for i, lines in enumerate(steps)], gap=24)
sb, ny = ntext(10, ny + 28, "Up to 4 plans by default (6 at most); the best loop found is the draft.", "ts")
ln += sb
fig_loop = figure(
    F, "How a Metro loop is built",
    "The Metro loop tool places a ring of points at or just past Metro stations around DC, plans the loop on "
    "the ride type asked for, rescales the ring once if the loop is more than 12% off the target length, "
    "and repairs it by adding the nearest station where it strays past the Metro limit. It makes up to 4 "
    "plans by default, 6 at most, and the best loop found becomes the draft.",
    760, 140, "\n".join(g),
    "A loop of about the length you ask for that stays near Metro.",
    narrow=(ny, ln),
)

tools = table(
    "What an assistant can do",
    ["Tool", "What it does"],
    [
        ["<code>find_place</code>", "Searches RouteMaker's place search for a place, address or street" + (", around a point if given." if V123 else ".")],
        ["<code>metro_stations</code>", "Lists the 98 Metrorail stations, or those near a point, with miles and direction."],
    ] + ([
        ["<code>scenic_roads_near</code>", "Lists the Montgomery County Rustic Roads, scenic byways, East Coast Greenway and US Bicycle Routes within 5 mi [8 km] of a point, or up to 15 mi [24 km] if asked, nearest first and at most 25, each with its miles in reach, its miles on each stress level and a point on it to route through. So a ride on rustic roads can be asked for in words alone."],
        ["<code>climbs_near</code>", "Lists the categorised climbs near a point, with name, miles, gain, grade and surface. For interval training it keeps those long enough for one effort, steepest first, and plans up the first few to check that an effort fits with no stop, signal, busy crossing or sharp turn: hill repeats, up for the effort and down to recover."],
        ["<code>closures_near</code>", "Lists the trail and road closures and construction in force now near a point, nearest first: what is closed, until when, how far away, the source and its link. So an assistant can check a park or trail before suggesting a ride there."],
    ] if V123 else []) + [
        ["<code>plan_route</code>", "Plans through 2 to 25 points (places, station names or coordinates) on any ride type and setting, as a loop if asked. Reports distance, time, climbing and the share on each stress level, and the bikeshare or transit plan on those ride types. Can check the distance from Metro and add stations where the route strays." + (" Its answer, like every other plan's, also lists what the route rides: its roads in order with miles, stress level and any scenic designation, where it is on stress level 3 or above, its very-high-stress junctions, and small detours where it leaves a road and comes back to it. It also lists the closures on and around the route and warns whenever the route rides through one (a blocked bike lane is listed, not warned about), naming any stop or via point that sits on a closed stretch, and lists the notices to check before you go at the ride's time, such as park alerts and the parks' deer-management closures. For interval training it can check where efforts can run with no stop, signal, busy crossing, sharp turn, descent or stress level 4 road, how many sets fit in one session, and which climbs suit up-and-back repeats. For an alleycat or errands it can keep the start and finish and ride the checkpoints between in the quickest order." if V123 else "")],
        ["<code>revise_route</code>", "Changes a draft (add, move or remove points; another ride type or setting" + ("; roads to avoid, by name, by a stretch of miles or as a line" if V180 else "") + ") and plans it again as a new draft. The old one stays." + (" Its answer gives each figure before and after (miles, minutes, climb, miles on stress level 3 and up and on 4 and up, unpaved miles, junctions and junction waits), so the assistant can tell whether a change helped." if V180 else "")],
    ] + ([
        ["<code>route_segments</code>", "Reads a draft stretch by stretch: miles, road, stress level, bike facility, surface, average and steepest grade, climb, one-way and minutes, plus every higher- and very-high-stress junction with its reason, steep grades and hazards. A long ride is read a page at a time."],
        ["<code>ride_conditions</code>", "Says whether it is light or dark at the start and the finish of a ride at a given time (by civil dawn and dusk, as the app's Dawn and Dusk), when you arrive, and, within 48 hours, the National Weather Service alerts along the route and where rain is first forecast, through the site's own weather check (points rounded, nothing kept)."],
        ["<code>my_routes</code>", "Through the connector on the web: lists your saved routes, or opens one by name (\"my commute\") as a draft to read or revise. It never changes My routes. A connection allowed before this tool existed cannot read them until you disconnect and connect again. On your own computer the site refuses it."],
    ] if V180 else []) + [
        ["<code>open_link</code>", "Picks up a route from a RouteMaker link you paste: the app's address after you changed a route, a saved route opened in the app, or a shared route's link."],
        ["<code>save_route</code>", "On the web, saves a draft to My routes; on your own computer, writes it as a GPX file. Only when you say so." if V122 else "Saves a draft to My routes, or as a GPX file on your computer, only when you say so."],
        ["<code>gpx_route</code>", "Gives a draft as a GPX track: a file on your computer, or a download link on the web."],
    ] + ([
        ["<code>draft_route_post</code>", "Instance admins only, on the web: writes a Featured routes post as a draft around a draft route or a line to follow, for an admin to publish (see <a href=\"#mcp-posts\">below</a>)."],
    ] if V122 else []) + [
        ["<code>plan_metro_loop</code>", "Builds a loop of about a target length, 5 to 200 mi [8 to 322 km], that stays within a set distance of a Metro station, 5 mi [8 km] unless you say otherwise."],
    ],
)

ways = table(
    "The two ways to connect, compared",
    ["", "On the web (claude.ai and phone apps)", "On your own computer"],
    [
        ["What you need", "A RouteMaker account", "A copy of the code and Python 3.11 or later"],
        ["How it signs in", "RouteMaker's sign-in, then Allow", "It does not sign in" if V122 else "A save-only key from Settings, if you want to save"],
    ] + ([["Saving to My routes", "Yes, when you ask", "No: GPX files only. Open the route's link and press Save in the app"]] if V122 else []) + [
        ["Time per request", "About a minute; a long loop may stop after fewer plans", "As long as your assistant waits; a long loop can take a few minutes"],
        ["Drafts kept", "A week", "While the assistant's session lasts"],
        ["GPX", "A download link, while the draft is kept", "A file on your computer"],
        ["Turning it off", "Settings &gt; Account &gt; AI assistants &gt; Disconnect", "Remove the server from your assistant" if V122 else "Remove the key in Settings, or the server from your assistant"],
    ],
)

TOOLS_INTRO = ("<p>The assistant has " + ("fourteen tools, and instance admins get one more on the web" if V180 else "eleven tools, and instance admins get a twelfth" if V123 else "eight tools, and instance admins get a ninth") + ". Only <code>save_route</code> adds "
               "to My routes, and only when you ask it to save; an admin's <code>draft_route_post</code> writes a "
               "draft post that only admins see.</p>") if V122 else '<p>The assistant has eight tools. Only one writes anything, and only when you ask it to save.</p>'
LOCAL_LI = ("""<li><strong>On your own computer</strong>, the server does not sign in, so it cannot save to My
routes: it plans and writes GPX files. To keep a route, open its link and press Save in the app. The
save-only key it once used is retired.</li>""") if V122 else '<li><strong>On your own computer</strong>, the save-only key can only add routes to My routes. It is\nshown once, and you can remove or replace it in Settings at any time. Without a key the server plans\nbut cannot save.</li>'
ADMIN_LI = ("""
<li><strong>Instance admins</strong> can also have the connector write a Featured routes post, always as
a draft that only admins see. Publishing it is still an admin's choice in the admin, and the connector
cannot change a post once it has left draft.</li>""") if V122 else ""
CONNECT_INTRO = ("""<p>Most riders want the connector: on claude.ai or a Claude phone app, add RouteMaker as a
connector and sign in, and it plans routes and saves the ones you ask for to My routes. Running the
server on your own computer, from a copy of the code, plans the same routes but only writes GPX files.
The table compares the two.</p>""") if V122 else '<p>On claude.ai or a Claude phone app, add RouteMaker as a connector and sign in. On your own computer,\nrun the server from a copy of the code. The table compares the two.</p>'
# v0.12.4 (#511): the connector describes a post's photos; the files are added by an admin.
POST_PHOTOS = ("""<li>The assistant can describe up to 20 photos you showed it, each with alt text, an optional
caption and the section it goes under, but cannot send the pictures. Each described photo waits on the
draft's page, under <strong>For admins</strong>, <strong>Photos</strong>, for an admin to add its
file. Asking again with replace swaps the photos still waiting for their file for the new descriptions;
photos already added stay.</li>
""" if common.V124 else "")
POSTS = lambda: (f"""
<p>The assistant can then plan routes and save the ones you ask for to My routes.</p>
<h3 id="mcp-posts">Featured routes posts, for instance admins</h3>
<p>Signed in as an instance admin, the connector also lets you ask the assistant to write a Featured
routes post (title, about, who it is for, season, and highlighted sections with their miles) and send
it to the site{c('connector')}. The post always lands as a draft: only admins see its page, and you
publish it yourself in the admin under <strong>Status &gt; Published</strong>, where you can change
anything first.</p>
<ul>
<li>The route is a draft the assistant planned or opened from a link, or a line to follow, such as a
ride's GPX track, planned the way the app plans an opened file.</li>
<li>The admin's own checks apply: the route needs its planned figures, and one that starts, ends or
stops in your Home circle is refused.</li>
<li>Asking again with the same post address (the end of its <code>/routes/</code> link) and replace
rewrites that draft. Without replace, a draft
already there, such as one you started in the admin, is left alone. Once a post has left draft, the
connector cannot change it.</li>
{POST_PHOTOS}<li>Disconnecting the assistant in Settings ends it.</li>
</ul>""") if V122 else ""
KEY_P = "itself. Add the server to your assistant with these settings:</p>" if V122 else 'itself. To let it save, make a key on the site under <strong>Settings &gt; Account &gt; AI assistant key\n&gt; Make a key</strong>. Then add the server to your assistant with these settings:</p>'
KEY_LI = "" if V122 else '<li><code>ROUTEMAKER_SAVE_KEY</code>: the key (leave it out to plan without saving).</li>\n'
AUTH_LI = ("""
<li><code>ROUTEMAKER_BASIC_AUTH</code> (optional): <code>user:password</code> for a site behind a
password.</li>""") if V122 else ""
CMD_KEY = "" if V122 else '  -e ROUTEMAKER_SAVE_KEY=rmk_your_key_here \\\n'
GIVE_UP = "keeps nothing." if V122 else "saves nothing, unless the save was already under way."
LEAD_SAVE = ": to My routes on the web, or as a GPX file on your own computer" if V122 else ""
GLANCE_ADD = ("<li>For riders, the connection on the web can add routes to My routes and read them when you ask, "
              "but never change or delete them. Instance admins can also have it write draft Featured routes posts.</li>") if V180 else ("<li>For riders, the connection can only add routes to My routes. It cannot read or change anything else. "
              "Instance admins can also have it write draft Featured routes posts.</li>") if V122 else (
              "<li>The connection can only add routes to My routes. It cannot read or change anything else.</li>")
REACH_P = ("""<p>For riders, the connection on the web can add routes to My routes and read them, but never change
or delete them. It can plan routes, add the ones you ask it to save, and read your saved routes when you
ask it to plan from one; it cannot change anything else. A connection you allowed before it could read your
routes cannot read them until you disconnect it and connect again. The server on your own computer
cannot see My routes and saves nothing to the site at all.</p>""") if V180 else ("""<p>For riders, the connection can only add. It can plan routes and add the ones you ask it to save
to My routes; it cannot read your saved routes or change anything else. The server on your own
computer saves nothing to the site at all.</p>""") if V122 else ("""<p>The connection can only add. It can plan routes and add the ones you ask it to save to My routes;
it cannot read your saved routes or change anything else.</p>""")

ANSWER_MORE = (""", the roads it takes in order (with miles, stress
level and designations such as Montgomery County Rustic Roads, scenic byways, the East Coast Greenway
and US Bicycle Routes), the busy stretches on stress level 3 and above, the very-high-stress junctions
and any small detours, so the assistant can tell you the busy parts before you open the route""" if V123 else "")
NAMES_NEAR = ("""
<p>A place you name is looked for near the route's points that are already known (coordinates, Metro
stations or places found before it), so "Moore Road" means the one near your ride. If a name matches
places far apart and none is near those points, the assistant asks you which one you mean; with
nothing yet to go by, it takes the search's first match and says what else the name could have been.
Where the route would reach a via point by riding out and back 0.2 mi [0.3 km] or more, the point is
moved to where that spur leaves the road and the route is planned again, and the new plan is kept if
it comes out shorter (and no farther from Metro when you set a Metro limit). When planning or revising
a route you can ask to keep the points where they are.</p>""" if V123 else "")

body = f"""
<p class="lead">RouteMaker can be used from an AI assistant such as Claude. You describe the ride you
want in your own words, and the assistant plans it with RouteMaker's own planner, shows you a link to
look at it in the app, changes it when you ask, and saves it when you say so{LEAD_SAVE}.</p>

{glance.panel(glance.assistants(), '''<ul>
<li>Ask for a route in your own words, for example a 100 mile loop round DC on low-stress roads that
never strays more than 5 miles from Metro.</li>
<li>The assistant plans through the same route request as the app, so the route is exactly what the app
would plan.</li>
<li>Every route is a draft with a link to open it in the app. Nothing is saved until you say so.</li>
''' + GLANCE_ADD + '''
</ul>''', 'How the planner works: <a href="/about/routing.html">Routing</a>. How the site is built: <a href="/about/architecture.html">Architecture</a>.')}

<nav class="toc" aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#what">What it is</a></li>
<li><a href="#asking">Asking for a route</a></li>
<li><a href="#tools">What an assistant can do</a></li>
<li><a href="#metro-loop">Loops near Metro</a></li>
<li><a href="#reach">What it can and cannot see</a></li>
<li><a href="#connect">Connecting an assistant</a></li>
<li><a href="#limits">Limits</a></li>
<li><a href="#sources">Sources</a></li>
</ul>
</nav>

<h2 id="what">What it is</h2>
<p>RouteMaker speaks the Model Context Protocol{c('mcp')}, an open standard that lets an AI assistant
use outside tools. Any assistant app that supports it can plan routes with RouteMaker, not only Claude.
There are two ways in: Claude on the web and the phone apps connect to the site itself, and assistant
apps on your own computer can run RouteMaker's server there{c('readme')}.</p>
{fig_paths}
<p>Either way, the assistant goes through the same route request the app makes{c('connector')}, so a
route has the same ratings, costs, closures and ride types as one planned in the app. On the web each
rider's requests count against their own limits, as in the app.</p>

<h2 id="asking">Asking for a route</h2>
<p>Ask in your own words, look at the draft in the app, ask for changes, and say save when it is right.
The assistant chooses the ride type and settings that fit what you ask, and you can name them yourself.</p>
{fig_drafts}
<p>Things you might ask:</p>
<ul>
<li>"Make me a 100 mile route that goes around DC using low-stress roads and doesn't stray more than 5
miles from a Metro station."</li>
<li>"Plan a calm ride from Union Station to the National Arboretum on a Capital Bikeshare e-bike."</li>
<li>"Go by the Capital Crescent Trail instead." "Make it calmer." "Save it as Metro century."</li>
</ul>
<p>Every ride type the app has is available, bikeshare and bike plus transit included, with every
setting: traffic stress, hills, target distance, ride time, {"trails, rider weight, riding speed" if V180 else "gravel and trails, rider weight"}, cargo,
trail levels, the bikeshare bike and where to end, and departure time. Each answer gives the distance,
time, climbing and how much of the route is on each stress level{ANSWER_MORE}, and a link, kept for a week, that opens
that exact route in the app. You can change the route in the app yourself and paste the
page's address back: the assistant picks it up as a new draft. On the traffic slider, 70 is the app's
Default and 80 keeps to low-stress ways unless avoiding them takes much longer; above 80 the calm
search runs, which is slower on a long ride.</p>{NAMES_NEAR}

<h2 id="tools">What an assistant can do</h2>
{TOOLS_INTRO}
{tools}

<h2 id="metro-loop">Loops near Metro</h2>
<p>One tool builds a loop of about the length you ask for that stays near Metro, so you can bail out
by train. Distances to Metro are in a straight line, from the same station file the map uses{c('stations')}.</p>
{fig_loop}
<ul>
<li>The loop is centered on DC unless you name another center or a start.</li>
<li>On Default it plans at traffic slider 80, low stress, unless you ask otherwise; other ride types
keep their own starting setting. Mass Ride and the two-point ride types do not plan loops.</li>
<li>The site plans at most 124 mi [200 km] of straight lines between points, so past about 150 mi
[241 km] the ring is kept smaller and the loop comes out short. The answer says so.</li>
<li>A point the loop reaches only by going out and back is moved to where the spur leaves the loop.</li>
</ul>

<h2 id="reach">What it can and cannot see</h2>
{REACH_P}
{fig_reach}
<ul>
<li><strong>On the web</strong>, the connection uses OAuth{c('oauth')}: your assistant app registers
itself, you sign in to RouteMaker with Discord as usual and choose Allow, and the app gets a token for
routes only. RouteMaker keeps only SHA-256 fingerprints of the tokens, never the tokens themselves. A
token lasts an hour and is renewed while you use it; a connection unused for 30 days has to be
connected again.</li>
{LOCAL_LI}{ADMIN_LI}
<li><strong>Your conversation</strong> is between you and your assistant app, under that app's own
terms. RouteMaker sees the routes it is asked to plan, as it does for the app.</li>
</ul>

<h2 id="connect">Connecting an assistant</h2>
{CONNECT_INTRO}
{ways}
<h3 id="mcp-web">On claude.ai and the Claude phone apps</h3>
<ol>
<li>In Claude, open <strong>Settings &gt; Connectors &gt; Add custom connector</strong>.</li>
<li>Name it RouteMaker and give the address you open RouteMaker at, followed by <code>/mcp</code>
(for example <code>https://routes.example.org/mcp</code>).</li>
<li>Choose <strong>Connect</strong>. RouteMaker's sign-in opens: sign in with Discord as usual and
choose <strong>Allow</strong>.</li>
</ol>
<p>Settings &gt; Account &gt; AI assistants lists each connected assistant with a Disconnect
button.</p>{POSTS()}
<h3 id="mcp-local">On your own computer (Claude Desktop, Claude Code and others)</h3>
<p>The server needs Python 3.11 or later and a copy of the repository; it uses nothing beyond Python
{KEY_P}
<ul>
<li><code>ROUTEMAKER_BASE_URL</code>: the address you open RouteMaker at. Route links are built from
it.</li>
{KEY_LI}<li><code>ROUTEMAKER_ROUTES_DIR</code> (optional): where GPX files go, <code>~/RouteMaker-routes</code>
unless set.</li>{AUTH_LI}
</ul>
<p>For Claude Code the command is:</p>
<pre><code>claude mcp add routemaker \\
  -e ROUTEMAKER_BASE_URL=https://routes.example.org \\
{CMD_KEY}  -- python3 /path/to/RouteMaker/mcp/routemaker_mcp.py</code></pre>
<p>Claude Desktop and other apps take the same command, path and settings in their own configuration.
The <a href="{GH}/mcp/README.md">server's README</a>{c('readme')} has a Claude Desktop example, including
Windows with the copy in WSL.</p>

<h2 id="limits">Limits</h2>
<p>The planner covers DC to Baltimore{" and Southwest Florida (one area per route)" if common.SWFL_OPEN else ""}, and a long loop can take a while: about a minute per request on
the web, a few minutes on your own computer.</p>
<ul>
<li><strong>Coverage.</strong> Points outside the DC to Baltimore area{" and Southwest Florida" if common.SWFL_OPEN else ""} are refused.</li>
<li><strong>Time.</strong> Each plan of a long ride can take up to a minute. On the web a request
answers within about a minute, so a long loop may be planned in fewer rounds; the answer says when it
stopped early, and asking for a revision can still fix it. On your own computer, if the assistant gives
up first, raise its tool timeout (Claude Code: <code>MCP_TOOL_TIMEOUT=600000</code>) or ask for fewer
plans. A request the assistant gives up on {GIVE_UP}</li>
<li><strong>Changes in between.</strong> If closures or the map change between planning and opening the
route in the app, a route planned again may differ a little. A saved route keeps the line exactly as
planned.</li>
</ul>
"""

body, refs = R.finish(body)
html = page(
    "assistants", "AI assistants",
    "How to plan, revise and save RouteMaker routes from an AI assistant such as Claude, through the Model Context Protocol.",
    body, refs,
)
