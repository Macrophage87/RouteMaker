"""Rating examples: real streets and junctions where a formula, a trained model or the AI raters got
the rating wrong, each on a live map (frontend/src/post/spotMaps.ts).

The owner, 2026-12-28: "Write up some clear examples of where machine learning and formulas fail ...
a separate page in the documentation that shows exactly the street or junction with an embedded map
... Also take a skeptical pass and see where there could be misses."

The ratings are those of a test in December 2026 and are not refreshed; the shapes are OpenStreetMap's,
in rating-examples.json. Never add a figure a county or planning commission gave us for rating only.
"""

import json
import pathlib
import re
from html import escape

from common import OPEN, Refs, next_map, page, table

REFS = Refs(["furth", "osm", "penndot_rms", "vdot_volume", "fdot_rci"])
c = REFS.c

SPOTS = json.loads(pathlib.Path(__file__).with_name("rating-examples.json").read_text(encoding="utf-8"))

STREET = ("Level",)
JUNCTION = ("Crossing", "Left turn")


def _center(spot: dict) -> tuple[float, float]:
    if "point" in spot:
        return tuple(spot["point"])
    line = max(spot["lines"], key=len)
    return tuple(line[len(line) // 2])


def example(key: str, name: str, where: str, osm: str, scores: dict, text: str, doubt: str) -> str:
    """One street or junction: its three ratings, what happened, the skeptic's point, and its map.
    `scores` is {who: (level, ...)}, one level for a street, crossing and left turn for a junction."""
    lon, lat = _center(SPOTS[key])
    moves = JUNCTION if len(next(iter(scores.values()))) == 2 else STREET
    rows = [[who, *("none" if v is None else f"{v:g}" for v in levels)] for who, levels in scores.items()]
    data = escape(json.dumps(SPOTS[key], separators=(",", ":")), quote=True)
    return f"""<section class="spot">
<h3 id="{key}">{name}</h3>
<p class="where">{where}</p>
<div class="spot-map" data-spot="{data}" hidden></div>
{table(f"Stress ratings, {name}", ["Rated by", *moves], rows, num_cols=range(1, len(moves) + 1))}
<p>{text}</p>
<p><strong>A skeptic would say:</strong> {doubt}</p>
<p class="see">See it in <a href="/#at={lon},{lat}" aria-label="RouteMaker: {name}">RouteMaker</a> or <a href="https://www.openstreetmap.org/{osm}" aria-label="OpenStreetMap: {name}">OpenStreetMap</a></p>
</section>
"""


def examples(first: str, *more: str) -> str:
    """A section's examples: the first in view, the rest behind an expandable, so the page stays short."""
    names = ", ".join(re.search(r"<h3[^>]*>(.*?)</h3>", m).group(1) for m in more)
    return f"""{first}<details class="more"><summary>{len(more)} more: {names}</summary>
<div class="more-body">
{"".join(more)}</div></details>
"""


def rated(formula, model, raters) -> dict:
    out = {"Formula": formula, "Trained model": model, "AI raters": raters}
    return {k: v if isinstance(v, tuple) else (v,) for k, v in out.items()}


INTRO = f"""<p class="lead">RouteMaker's AI raters read each road's facts, because facts are often wrong and a reader can notice.
A formula or a trained model takes them as given. Here is where each one fails, the raters included.</p>
<div class="short">
<p>We tested all three on 47,055 groups of streets in Pennsylvania and South Jersey that the trained model had never seen.
"Right" means within half a level of a second AI rater who had not seen the first one's answer.</p>
{table("How often each was right", ["Rated by", "Right", "Stressful streets called calm, of 17,182"],
       [["AI raters", "98.9%", "51"], ["Trained model", "97.8%", "115"], ["Formula", "64.6%", "86"]], num_cols=(1, 2))}
<p>The formula mostly errs the other way: it rated a third of the streets a level or more too stressful. The trained model comes close,
but it learned from the raters' own answers, so it can't replace them.</p>
</div>
<p>These examples were picked to show how each one fails, not how often. Nobody has checked them on the ground.
The raters also had help: their guideline warns about repeated counts, odd speeds and very quiet roads.
Levels run from 1, calm, to 5, Avoid (<a href="/about/stress.html">Stress ratings</a>).</p>
"""

WHY = f"""<h2 id="why">Why we use AI raters: road data is often wrong</h2>{OPEN}
<p>No public road record is complete or right. A formula or a trained model takes a wrong number as given. A rater can
notice that it doesn't fit, and write down why.</p>
{table("What goes wrong in road data, and what a rater can do", ["Problem", "What a rater can do"], [
    ["Missing: 47% of the miles we checked have no traffic count, and 76% no recorded speed limit", "Judge from the road type, homes nearby and what the road leads to"],
    ["Wrong: a truck limit listed as the speed limit", "See that it doesn't fit the road, and use the better source"],
    ["Borrowed: a side street with the main road's traffic count", "Notice the same count on several streets, and set it aside"],
    ["Conflicting: the state and the map disagree", "Weigh both and say which one it used"],
    ["Mislabeled: ferry lanes mapped as a highway", "Read the name"],
])}
<p>This lowers the harm from bad data; it doesn't remove it. When every fact agrees on something wrong, the raters are
<a href="#misses">fooled too</a>.</p>
<details class="more"><summary>More: the trade-offs, and how we use the trained model</summary>
<div class="more-body">
<p><strong>What raters cost.</strong> They are slower and use far more computing, and two raters can differ, usually by half a
level. So they start from the published tables {c("furth")} and must explain any departure.</p>
<p><strong>Why not clean the data instead?</strong> We do both. A fault we find is fixed for every road where we can, and that helps all
three methods. But new faults come with every new state, and a rule only catches the kind of fault someone has already seen.</p>
<p><strong>Where the figures come from.</strong> 274,000 miles [441,000 km] of streets rated in November and December 2026 in Maryland, Virginia,
West Virginia, Delaware, Pennsylvania, South Jersey and Southwest Florida. A road with no recorded limit still has a legal
default.</p>
<p><strong>How we use the trained models.</strong> They estimate {next_map("0.56.0", "junctions our raters have not reached, and streets too from the next map update.", "streets and junctions our raters have not reached.")} We also keep
them as a check. The code is
<a href="https://github.com/Macrophage87/RouteMaker/tree/main/scripts/rating_model">public</a>. It can list the roads where a model and
the raters are a level or more apart, so those can get a second, more skeptical rating. We have not used it that way yet.
Each night, the model also picks which changed roads our raters read first.</p>
</div></details>
"""

RULES = f"""<h2 id="rules">When the rule doesn't fit the road</h2>{OPEN}
<p>A formula applies the same few rules everywhere, even where the rest of the record says otherwise.</p>
""" + examples(example(
    "bearrun", "Bear Run Road", "Forest County, Pennsylvania", "way/11890600", rated(4, 2, 2),
    f"""It is a 45 mph [72 km/h] road, so the formula calls it stressful. But only about 32 cars a day use it {c("penndot_rms")}.
We tried counts from 1 to 1,500 cars a day, and the formula said 4 every time.""",
    "one more rule for very quiet roads would fix this, and the raters are given that rule. The trained model got it right.",
), example(
    "ferry", "Cape May-Lewes Ferry entrance", "Cape May County, New Jersey", "way/281893817", rated(4, 4.5, 2.5),
    f"""The map calls this a main highway {c("osm")}, so the formula rates it like one. Its 18 lanes are the lines of cars waiting for
the boat. Only the raters read the name.""",
    "it is a rare case, and 2.5 is a judgment: there is no speed or traffic count for these lanes.",
))

NUMBERS = f"""<h2 id="numbers">When one number is wrong</h2>{OPEN}
<p>Public records hold mistakes. A formula takes each number as true. A rater can see that it doesn't fit the others.</p>
""" + examples(example(
    "flinn", "William Flinn Highway (PA 8)", "Venango County, Pennsylvania", "way/465216935", rated(3, 2.5, 4),
    f"""The state's record says 20 mph [32 km/h] {c("penndot_rms")}; the map says 55 [89] {c("osm")}. The raters
said 20 doesn't fit a state highway with 4,235 cars a day. It is probably the limit for trucks, which the map also lists as 20.""",
    "we found the truck limit afterward; the raters never saw it. Trusting the map's speed would also fix the formula.",
), example(
    "estero", "Estero Boulevard", "Fort Myers Beach, Florida", "way/719594952", rated(4, 3.5, 2),
    f"""Here the state's record is the odd one: 55 mph [89 km/h] {c("fdot_rci")} on a beach town's main street, which the map has at 25 [40],
with painted bike lanes {c("osm")}. The raters went with 25.""",
    "at 25 mph the formula gives the same 2, so this is about picking the right number. We have not confirmed the sign.",
), example(
    "antonio", "Antonio Street", "Near Venice, Florida", "way/11348794", rated(4, 3.5, 1.5),
    f"""The record gives this side street 10,400 cars a day {c("fdot_rci")}. Several streets around it have exactly the same count,
so it was probably borrowed from a bigger road. The raters set it aside.""",
    "nobody knows the true count. The raters are told that repeated counts are suspect, and on some nearby streets they believed this one.",
), example(
    "susq", "Susquehanna Trail (US 11/15)", "Perry County, Pennsylvania", "way/490734253", rated(4.5, 3, 4.5),
    f"""One short piece of this highway is listed with 234 cars a day. The next piece has about 23,800 {c("penndot_rms")}.
The trained model rated the short piece a level and a half calmer than its neighbor.""",
    "the formula got this one right. Only the trained model was fooled.",
))

JUNCTIONS = f"""<h2 id="junctions">Junctions</h2>{OPEN}
<p>Junctions are harder: a rating depends on the signal, the gaps in traffic and the turn. Each has two ratings, for riding across and
for turning left. The formula had none for some of these. On the map, some may still show
an estimated level.</p>
""" + examples(example(
    "marys", "White Chapel Road at Mary Ball Road (VA 3)", "Lively, Virginia", "node/215770751",
    rated((None, None), (1.5, 2.5), (3, 3)),
    f"""The map has a signal here, so the model called it calm. But the map also says the signal only flashes {c("osm")}.
The raters read that and assumed riders must wait for a gap.""",
    "our own records dropped the word \"flashing\" for the model. If it flashes red every way, it works as an all-way stop and the calmer rating is about right.",
), example(
    "meigs", "Meigs Lane at John Wayland Highway (VA 42)", "Rockingham County, Virginia", "node/219625001",
    rated((None, None), (3.5, 3.5), (4, 4.5)),
    f"""A quiet lane meets a divided 55 mph [89 km/h] highway with no signal {c("osm")}. The raters said a left turn means
finding two gaps in very fast traffic.""",
    "this is a close call. Only the left turn differs by a full level.",
), example(
    "moores", "Shady Lane at Moores Corner Road", "Lawrence County, Pennsylvania", "node/200828604",
    rated((None, None), (None, 3), (None, 2)),
    f"""The model saw an estimated 55 mph [89 km/h]. The raters also weighed the count, 480 cars a day {c("penndot_rms")}:
the road is empty most of the time. The two roads form a T, so there is no crossing to rate.""",
    "the model had the count too and gave it too little weight. The raters were also handed a worked-out wait for a gap, 3 seconds; a formula could use that too.",
), example(
    "cr769", "Environmental Road at County Road 769", "DeSoto County, Florida", "way/136332615",
    rated((4.5, 4.5), (2.5, 2.5), (3.5, 3.5)),
    f"""The two methods missed in opposite directions. The road has one lane each way and 9,300 cars a day {c("fdot_rci")}: hard to cross,
but not like a multilane highway.""",
    "the 55 mph [89 km/h] the raters used is the state's default, not a posted limit. A later rater gave the left turn 4, within half a level of the formula.",
))

MISSES = f"""<h2 id="misses">Where the raters got it wrong</h2>{OPEN}
<p>The raters read a record, not the road. When they miss, it is often because they trusted it, or guessed past it.</p>
""" + examples(example(
    "flatcreek", "Flat Creek Road", "Campbell County, Virginia", "way/1113261874", rated(2, 2.5, 4),
    f"""The raters believed 4,400 cars a day {c("vdot_volume")}. That count probably belongs to the new road that replaced this one,
which now joins it at one end only {c("osm")}.""",
    "the raters were not shown what the road connects to. The formula was closer, by luck.",
), example(
    "pa66", "Johnetta Road at PA 66", "Armstrong County, Pennsylvania", "way/12080211",
    rated((None, None), (3, 5), (3.5, 3.5)),
    f"""Our record said four lanes. The state {c("penndot_rms")} and the map {c("osm")} both say two. The raters repeated the
mistake, and so did two more we asked later.""",
    "a bad record can fool every reader the same way, so raters agreeing is not proof.",
), example(
    "portch", "Port Charlotte Boulevard at Tamiami Trail", "Port Charlotte, Florida", "node/9783986800",
    rated((2.5, 2), (2, 2), (3, 3.5)),
    f"""This is the small frontage road beside the big highway {c("osm")}. The raters suspected that but weren't sure, and
rated it too high.""",
    "they did say it was a guess. Two more raters gave it 1.5 to 2.",
), example(
    "watkins", "Watkins Pond Boulevard", "Rockville, Maryland", "way/374783661",
    rated((3, 2), (2.5, 2.5), (3.5, 4)),
    """The rater called this road multilane. Nothing in the record says so.""",
    "this is the risk with AI: it can fill a gap with something made up. Two more raters gave it 2 to 2.5.",
))

UNSETTLED = f"""<h2 id="unsettled">Where we can't say who is right</h2>{OPEN}
<p>Some records leave out the one fact that matters.</p>
""" + examples(example(
    "delaware", "North Delaware Avenue", "Philadelphia, Pennsylvania", "way/859508259", rated(1, 4, 2.5),
    f"""The map says there is a protected bike lane, but not what protects it {c("osm")}. The formula trusted that. The
raters' guideline treats such a lane as paint until a barrier is confirmed.""",
    "if there is a curb or parked cars, the formula is closest. Someone needs to go and look.",
), example(
    "edna", "Edna Road at US 30", "Westmoreland County, Pennsylvania", "way/297481990",
    rated((None, None), (4, 4.5), (3, 3.5)),
    f"""US 30 passes over Edna Road on bridges {c("osm")}, but our record left the bridges out. The model, and two more raters we asked
later, rated a highway crossing that doesn't exist.""",
    "the first rater wrote \"layout uncertain\" and scored it lower, which was partly luck.",
))

LIMITS = f"""<h2 id="limits">How far to trust this</h2>
<p>The raters did best in our test, but AI raters were also the judges. The test shows which method agrees with careful reading,
not which one matches how a street feels to you.</p>
<ul>
<li><strong>Better data helps everyone.</strong> Fixing a speed, a count or a signal would have fixed many of these for the formula too.</li>
<li><strong>The raters disagree.</strong> At several of these junctions, two raters with the same record were one or two levels apart.</li>
</ul>
<h3>How the test was done</h3>
<p>The formula is the estimate in <a href="/about/stress.html#formula">Stress ratings</a>, built on the published LTS tables {c("furth")}.
The trained model is a set of gradient-boosted decision trees (LightGBM). It learned from the raters' levels in other areas and used most of the same facts, but not names:
speed, lanes, traffic, road type, bike lanes and surroundings. For each example its own state was hidden from the model;
Pennsylvania and New Jersey were hidden together.</p>
<p>Where the model and the raters were a level or more apart, new raters judged a sample without knowing which answer was whose.
On 110 street groups they sided with the raters 83 times and the model 9 times, with 18 ties. On 121 junction moves it was 60, 25 and 36. This check came before we gave the model extra local counts and speeds.</p>
<p>The first rater and the second are both Claude models, and so were the new ones, so they can share a blind spot.</p>
<p>Seen one we got wrong? <a href="/about/stress.html#report">Report it</a>.</p>
"""

STYLE = """<style>
  .spot { margin: 0 0 2.5rem; }
  .spot h3 { margin-bottom: 0; }
  .spot .where { margin: 0 0 0.5rem; color: var(--muted); }
  .spot table { width: auto; min-width: 60%; }
  .spot caption { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .spot-map { height: 16rem; border: 1px solid var(--line); border-radius: 6px; overflow: hidden; background: var(--panel); }
  @media print { .spot-map { display: none; } }
</style>
"""

html = page(
    "rating-examples",
    "Rating examples",
    "Real streets and junctions where a formula, a trained model or RouteMaker's AI raters got the stress rating wrong, each on a map.",
    "".join([INTRO, WHY, RULES, NUMBERS, JUNCTIONS, MISSES, UNSETTLED, LIMITS]),
    REFS,
).replace("</head>", STYLE + '<script type="module" src="/post.js"></script>\n</head>', 1)
