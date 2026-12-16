"""v0.42.1 docs changes.

v0.42.1: the map key's filters (the owner, 2026-12-16: "clicking on the 2.5 doesn't seem to work ... LTS, road surface,
bike infrastructure, etc. should all be separate filters, with a clear reset/show all button, not just a link text").
In Plan each half step is a toggle of its own, and traffic stress, surface and bike infrastructure are separate
filters, each with its own Show all button (frontend/src/stressStyle.js FILTER_KEYS). Each filter group sits in its
own box under its heading (the owner, 2026-12-16).

v0.42.1: how a road gets its level, said as it is (the owner, 2026-12-16: "Road rating documentation is still stale
It's saying that we're using an LTS formula, which we don't. We use inference considering a wide variety of data that
includes community input."; reports/stale-docs-2026-12-16 section 1). Each road's level is a reasoned call by the
raters (AI agents) from all the data held for it, rider input included, to one written guideline that starts from the
published LTS criteria (docs/stress/briefs/RATER-BRIEF-LEAN.md), with a second, skeptical look where it departs far or
calls a busy road calm. A way with no rater's row keeps the classifier's tier (routemaker.stress, Furth's tables;
pipeline.writers `used` "formula"): the pages call that an estimate from the LTS tables, and never say every road
has a rater's call (rater files may not cover all of Southwest Florida or Virginia).
"""

import re

import common

R_KEY_GROUPS = {
    "using": [
        ("""Tap a level
in the key (in Plan, a bike facility too) to fade it on the map so the rest stand out; tap it again or
<strong>Show all</strong> to bring it back.""",
         """Tap a level
in the key to fade it on the map so the rest stand out; tap it again or <strong>Show all</strong> to bring it back.
In Plan, traffic stress (each half step too), surface and bike infrastructure are separate filters, each with its own
<strong>Show all</strong>.""", 1),
    ],
    "accessibility": [
        ("<p>Each level in the map key is a button that fades or shows it;",
         "<p>Each row in the map key is a button that fades or shows it;", 1),
    ],
}


# The words for a road no rater has rated yet, and for the raters, said once here.
_RATERS = """Each road's level is a reasoned call by our raters, AI agents given all the data held for that
road: OpenStreetMap tags, agency traffic counts, speed limits, lanes, bike facility records, and riders' input and
corrections. They follow one written guideline, which starts from the published LTS criteria, and may depart from it
when the evidence supports it, saying why; a big departure, or one that makes a busy road calmer, gets a second,
skeptical review. The road panel's Why line shows the raters' reasons. A road no rater has rated yet is estimated
from the guideline's starting tables."""
_GLANCE_DESC = (
    "A road&#x27;s level is our raters&#x27; reasoned call from all the data held for it, riders&#x27; input "
    "included, or, where no rater has rated it yet, an estimate from the published LTS tables."
)
_PRIORITY_DESC = (
    "Two sources of a rating, in order. First, the raters&#x27; reasoned call from all the data held for the road, "
    "riders&#x27; input included. Second, an estimate from the published LTS tables the raters start from, used "
    "only where no rater has rated the road."
)
_OVERVIEW_DESC = (
    "OpenStreetMap map data and street facts such as speeds, lanes and traffic counts feed a weekly rebuild that "
    "gives every road a level, LTS 1 to 4, 4.5 or Avoid. Agency stress ratings are only shown beside ours, and say "
    "where bikes are banned. The raters&#x27; reasoned calls, from the same data and riders&#x27; input, feed the "
    "same rebuild and win over everything."
)

R_RATING = {
    "stress": [
        ("A road&#x27;s level comes from community input, corrections approved by hand and the 2026 review of every "
         "road, and otherwise from RouteMaker&#x27;s own LTS formula from OpenStreetMap and street facts.",
         _GLANCE_DESC, 2),
        (">1. Community input</text>\n<text class=\"ts\" x=\"125.0\" y=\"65.5\" text-anchor=\"middle\">corrections, "
         "the 2026 review</text>",
         ">1. Raters&#x27; call</text>\n<text class=\"ts\" x=\"125.0\" y=\"65.5\" text-anchor=\"middle\">all the data, "
         "rider input</text>", 1),
        (">2. LTS formula</text>\n<text class=\"ts\" x=\"125.0\" y=\"115.5\" text-anchor=\"middle\">OpenStreetMap, "
         "street facts</text>",
         ">2. Not yet rated</text>\n<text class=\"ts\" x=\"125.0\" y=\"115.5\" text-anchor=\"middle\">estimated from "
         "LTS tables</text>", 1),
        (">1. Community input</text>\n<text class=\"ts\" x=\"160.0\" y=\"96.5\" text-anchor=\"middle\">corrections, "
         "the 2026 review</text>",
         ">1. Raters&#x27; call</text>\n<text class=\"ts\" x=\"160.0\" y=\"96.5\" text-anchor=\"middle\">all the data, "
         "rider input</text>", 1),
        (">2. LTS formula</text>\n<text class=\"ts\" x=\"160.0\" y=\"156.5\" text-anchor=\"middle\">OpenStreetMap, "
         "street facts</text>",
         ">2. Not yet rated</text>\n<text class=\"ts\" x=\"160.0\" y=\"156.5\" text-anchor=\"middle\">estimated from "
         "LTS tables</text>", 1),
        ("""<li>A road's level is an approved correction's, the 2026 review of every road included, or else RouteMaker's
own formula's.""",
         """<li>A road's level is our raters' reasoned call from all the data held for it, riders' input included, or,
where no rater has rated it yet, an estimate from the published LTS tables.""", 1),
        ("""<li><a href="#formula">The formula in detail</a></li>""",
         """<li><a href="#formula">The starting tables in detail</a></li>""", 1),
        ("""<p>A road's level comes from community input: an approved correction (see
    <a href="#corrections">Corrections</a>), the 2026 review of every road included. Where neither
    rates a road, RouteMaker's own formula does. Montgomery County's, DDOT's and Maryland SHA's
    ratings are read and shown beside ours on the road panel, never used as the level; a road""",
         f"""<p>{_RATERS} Montgomery County's, DDOT's and Maryland SHA's
    ratings are shown beside ours on the road panel, never used as the level, and the raters don't see them; a road""",
         1),
        ("""<p>The formula uses the published LTS method (Furth's tables). It rates the same
    way on both sides of every county and state line. It looks at these, in this
    order:</p>""",
         """<p>The guideline starts from the published LTS method (Furth's definitions and tables), the same
    on both sides of every county and state line. It weighs these, in this order:</p>""", 1),
        ("(see the formula in detail)", "(see the starting tables in detail)", 1),
        ("""<li><strong>Road type.</strong> The classifier does not rate a main road below""",
         """<li><strong>Road type.</strong> The estimate does not rate a main road below""", 1),
        ("""unless it has a bike facility. It does not rate a
      minor through road below "Fine for adults". A correction can still change
      either""",
         """unless it has a bike facility, nor a
      minor through road below "Fine for adults". A rater can still depart from
      either""", 1),
        ("Two sources of a rating, in order. First, community input: approved corrections, and "
         "the 2026 review of every road. Second, RouteMaker&#x27;s own formula from the published LTS tables, used "
         "only when no community input rates the road.", _PRIORITY_DESC, 2),
        (""">1. Community input</text>
<text class="ts" x="270.0" y="52.5" text-anchor="middle">Approved corrections, and the 2026 review of every road</text>""",
         """>1. The raters&#x27; call</text>
<text class="ts" x="270.0" y="52.5" text-anchor="middle">Reasoned from all the data, rider input included</text>""", 1),
        (""">2. The LTS formula</text>
<text class="ts" x="306.0" y="122.5" text-anchor="middle">RouteMaker&#x27;s own reading of the published LTS tables</text>""",
         """>2. Estimate from LTS tables</text>
<text class="ts" x="306.0" y="122.5" text-anchor="middle">The starting tables, for a road no rater has rated</text>""",
         1),
        (""">1. Community input</text>
<text class="ts" x="177.0" y="79" text-anchor="middle">Approved corrections, and the 2026</text>
<text class="ts" x="177.0" y="99" text-anchor="middle">review of every road</text>""",
         """>1. The raters&#x27; call</text>
<text class="ts" x="177.0" y="79" text-anchor="middle">Reasoned from all the data,</text>
<text class="ts" x="177.0" y="99" text-anchor="middle">rider input included</text>""", 1),
        (""">2. The LTS formula</text>
<text class="ts" x="177.0" y="187" text-anchor="middle">RouteMaker&#x27;s own reading of the</text>
<text class="ts" x="177.0" y="207" text-anchor="middle">published LTS tables</text>""",
         """>2. Estimate from LTS tables</text>
<text class="ts" x="177.0" y="187" text-anchor="middle">The starting tables, for a road</text>
<text class="ts" x="177.0" y="207" text-anchor="middle">no rater has rated</text>""", 1),
        ("Two rules sit above the formula:", "Two rules sit above the estimate:", 1),
        ("unless a correction for that road sets its level.</figcaption>",
         "unless a rater's call for that road sets its level.</figcaption>", 1),
        # mapnow.py, after this layer, says "This includes the" once the map is in, so that stays as it is.
        ("""<li><strong>Community input.</strong> Corrections from riders and from RouteMaker's owner, for
      reasons such as fast drivers, poor sightlines or a dangerous merge. Each one is approved by hand;
      none is applied automatically.""",
         """<li><strong>The raters' call.</strong> A reasoned level from all the data held for the road, riders'
      input and corrections included, for reasons such as fast drivers, poor sightlines or a dangerous merge,
      with the reasons in the road panel's Why line.""", 1),
        ("""<a href="#review">2026 review of every road</a>.</li>
      <li><strong>The LTS formula.</strong> RouteMaker's own rating from OpenStreetMap""",
         """<a href="#review">2026 review of every road</a>, roads rated again when their facts change or riders
      answer a survey spot on them, and the owner's own corrections.</li>
      <li><strong>An estimate from the LTS tables.</strong> Where no rater has rated a road yet, its level is
      estimated from OpenStreetMap""", 1),
        ("""street facts, described below. It rates every road the same way on both sides of every county and
      state line.</li>""",
         """street facts with the published tables the raters start from, described below, the same way on both
      sides of every county and state line.</li>""", 1),
        ("""roads only. Virginia publishes no stress ratings RouteMaker can use, so every Virginia road is rated
    by the formula from OpenStreetMap and traffic counts.</p>""",
         """roads only. Virginia publishes no stress ratings RouteMaker can use, so a Virginia road's level rests on
    OpenStreetMap, traffic counts and riders' input.</p>""", 1),
        ("; the formula elsewhere</td>", "; none elsewhere</td>", 2),
        ("<td>The formula</td>", "<td>None</td>", 2),
        ("""feed the formula as street facts.</p>""", """are among the street facts the raters weigh.</p>""", 1),
        ("""<h2 id="formula">The formula in detail</h2>
<p>Where no correction or agency rates a road, RouteMaker rates it from the published LTS
    tables""",
         """<h2 id="formula">The starting tables in detail</h2>
<p>The raters' guideline starts from the published LTS
    tables""", 1),
        (", written fresh from the tables rather than copied from another tool:</p>",
         ". A road no rater has rated yet is estimated from them in these steps, written fresh from the tables "
         "rather than copied from another tool; a rater may depart from any step, saying why:</p>", 1),
        ("The formula, step by step</title>", "The starting tables, step by step</title>", 2),
        ("<summary>More: The formula in detail</summary>", "<summary>More: The starting tables in detail</summary>", 1),
        ("""wherever RouteMaker's own formula rates the road""",
         """wherever a road is estimated from the tables""", 1),
        ("""<p>Corrections are never made automatically. Each one is reviewed and approved
    by the owner, and takes effect at the next map data update.</p>""",
         """<p>Corrections also come from the raters: a road is rated again when its facts change or
    riders answer a survey spot on it, and a second, skeptical rater checks the call. A correction takes
    effect at a later map data update.</p>""", 1),
        ("been rated by hand from the evidence, movement by movement:",
         "been rated by our raters from the evidence, movement by movement:", 1),
        ("""Nixon, 2012, and Furth's later versions), Montgomery County's own ratings, and
    studies""",
         """Nixon, 2012, and Furth's later versions), the starting point of our raters' guideline, and
    studies""", 1),
    ],
    "how-it-works": [
        ("""Three kinds of input, OpenStreetMap map data, agency stress ratings and street facts such as speeds and traffic counts, feed a weekly rebuild that rates every road LTS 1 to 4, 4.5 or Avoid. Community corrections, approved by hand, feed the same rebuild and win over everything.""",
         _OVERVIEW_DESC, 2),
        ("""<text class="ts" x="95.0" y="133.5" text-anchor="middle">MoCo, DDOT, MDOT SHA</text>""",
         """<text class="ts" x="95.0" y="133.5" text-anchor="middle">shown, bans only</text>""", 1),
        ("""<text class="ts" x="176.0" y="112.5" text-anchor="middle">MoCo, DDOT, MDOT SHA</text>""",
         """<text class="ts" x="176.0" y="112.5" text-anchor="middle">shown, bans only</text>""", 1),
        (""">Corrections</text>
<text class="ts" x="95.0" y="289.5" text-anchor="middle">approved by hand</text>""",
         """>Raters&#x27; calls</text>
<text class="ts" x="95.0" y="289.5" text-anchor="middle">all the data, rider input</text>""", 1),
        (""">Corrections</text>
<text class="ts" x="176.0" y="236.5" text-anchor="middle">approved by hand</text>""",
         """>Raters&#x27; calls</text>
<text class="ts" x="176.0" y="236.5" text-anchor="middle">all the data, rider input</text>""", 1),
        ("""<a href="/about/stress.html#formula">the formula in detail</a>""",
         """<a href="/about/stress.html#formula">the starting tables in detail</a>""", 1),
        ("""<p>A road's level comes from community input: corrections approved by hand, and the 2026 review of
every road. Where neither rates a road, RouteMaker's own formula does. Montgomery County's, DDOT's and Maryland SHA's
ratings are read and shown beside ours on the road panel, but never used as the level;""",
         f"""<p>{_RATERS} Montgomery County's, DDOT's and Maryland SHA's
ratings are shown beside ours on the road panel, but never used as the level, and the raters don't see them;""", 1),
        ("each rating that differed from an agency's, the formula or the map was checked by skeptical",
         "each rating that differed from an agency's, the tables' estimate or the map was checked by skeptical", 1),
    ],
    "architecture": [
        ("4 Rate every road: traffic counts, then LTS. 5 Apply approved corrections.",
         "4 Estimate every road from traffic counts and the LTS tables. 5 Apply the raters&#x27; levels, which win.",
         2),
        (""">4. Rate</text>
<text class="ts" x="130.0" y="141.5" text-anchor="middle">traffic counts, then LTS</text>""",
         """>4. Estimate</text>
<text class="ts" x="130.0" y="141.5" text-anchor="middle">counts, LTS tables</text>""", 1),
        (""">4. Rate</text>
<text class="ts" x="160.0" y="246.5" text-anchor="middle">traffic counts, then LTS</text>""",
         """>4. Estimate</text>
<text class="ts" x="160.0" y="246.5" text-anchor="middle">counts, LTS tables</text>""", 1),
        (""">5. Corrections</text>
<text class="ts" x="430.0" y="141.5" text-anchor="middle">approved overrides</text>""",
         """>5. Raters&#x27; levels</text>
<text class="ts" x="430.0" y="141.5" text-anchor="middle">reasoned calls, reviewed</text>""", 1),
        (""">5. Corrections</text>
<text class="ts" x="160.0" y="312.5" text-anchor="middle">approved overrides</text>""",
         """>5. Raters&#x27; levels</text>
<text class="ts" x="160.0" y="312.5" text-anchor="middle">reasoned calls, reviewed</text>""", 1),
    ],
    "acknowledgements": [
        ("<td>The formula's tables</td>", "<td>The guideline's starting tables</td>", 1),
    ],
    "routing": [
        ("been rated by hand from the evidence, movement by movement:",
         "been rated by our raters from the evidence, movement by movement:", 1),
    ],
}

# In the stress page's agency table and its history, "the formula" is the estimate from the LTS tables (the way's
# classifier tier, which the agency rules compare with). Maryland's own formula is Maryland's and stays.
_ESTIMATE = [
    ("as RouteMaker's own formula rates", "as the LTS tables rate"),
    ("a formula 2.5", "an estimate of 2.5"),
    ("a formula 2,", "an estimate of 2,"),
    ("a formula half step", "an estimated half step"),
    ("RouteMaker's formula", "RouteMaker's estimate"),
    (re.compile(r"the(\s+)formula"), r"the\1estimate"),
]


def _estimate_words(html: str) -> str:
    for old, new in _ESTIMATE:
        html = old.sub(new, html) if isinstance(old, re.Pattern) else html.replace(old, new)
    left = re.findall(r"[^.>]*\bformula\b[^.<]*", re.sub(r'id="[^"]*formula[^"]*"|#formula|ah-formula', "", html))
    assert all("Maryland's formula" in s for s in left), left
    return html

def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 42, 1):
        return html
    for old, new, n in R_KEY_GROUPS.get(name, []) + R_RATING.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    if name == "stress":
        html = _estimate_words(html)
    return html
