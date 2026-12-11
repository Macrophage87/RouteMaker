"""Page changes for v0.16.0 (begun as 0.15.3), applied after v152fix."""
import common

FIXES = {
    "stress": [
        ("Where in doubt it assumes the faster figure. Each state's legal default\n      limits are used only for junction costs",
         "Where in doubt it assumes the faster figure. Otherwise each state's legal default\n      limits are used only for junction costs", 1),
        ('Speed limits where none is posted, used for junction costs: District',
         "Speed limits where none is posted, used for the rating in the District and on Virginia's and West Virginia's minor through streets, and for junction costs: District", 1),
        ('      traffic lowers the rating one level, and heavy traffic raises it one level.\n',
         '      traffic lowers the rating one level, and heavy traffic raises it one level;\n      some busy streets and highways go up a half step or more (see the formula in detail).\n', 1),
        # #791, #794: count steps and shared counts.
        ('Without a bike facility, trunk, primary and secondary roads are at least LTS 3, and tertiary roads\n    at least LTS 2.</p>',
         'Without a bike facility, trunk, primary and secondary roads are at least LTS 3, and tertiary roads\n    at least LTS 2. After those minimums, in a town, a two-way street rated LTS 3 with no bike facility and no\n    side path beside it is LTS 3.5 from 12,000 vehicles a day and LTS 4 from 20,000.</p>\n    <p>In Virginia, a street that no single VDOT count matches, because it bends or runs past several count\n    stretches, takes the highest of the VDOT counts along it, as long as they cover at least half of it and no\n    street beside it already took that stretch. On a divided road, the side with no count of its own takes the\n    count of the other side of the same street, from any agency.</p>', 1),
        ('the legal default limit of\n    the District, Maryland or Virginia (see',
         'the legal default limit of\n    the District, Maryland, Virginia or West Virginia (see', 1),
        ('      46.2-1300, from the Virginia Department of Transportation (VDOT). The web',
         '      46.2-1300, from the Virginia Department of Transportation (VDOT); W. Va. Code 17C-6-1, from the\n      West Virginia Legislature. The web', 1),
        # #789, #790: the same rules in every state.
        ("legal default in the District, 20 mph [32 km/h]. In Maryland's and\n      Virginia's towns and cities it uses Maryland DOT's estimates by road type, 25 to\n      35 mph [40 to 56 km/h], and outside them",
         "legal default in the District, 20 mph [32 km/h]. In Maryland's, Virginia's and\n      West Virginia's towns and cities it uses Maryland DOT's estimates by road type, 25 to\n      35 mph [40 to 56 km/h]. Virginia's and West Virginia's minor through streets take those states'\n      own law, 25 mph [40 km/h], where Maryland's estimate is 30 mph [48 km/h]. Outside towns it uses", 1),
        ('1,500 vehicles a day or fewer lowers it one level, and 8,000 or more raises it one level.',
         '1,500 vehicles a day or fewer lowers it one level, and 8,000 or more raises it one level.\n    Such a street left at LTS 2 (including one the 8,000 rule raised from LTS 1) that carries 5,000 or more vehicles a day is LTS 2.5. A painted\n    lane, or a shoulder read as one, on a street carrying 9,000 or more is never calmer than LTS 2.5.', 1),
        ('rural roads are never LTS 1, rural expressways are LTS 4.5,',
         'rural roads are never LTS 1, rural expressways, fast multilane highways and busy two-lane rural highways are LTS 4.5,', 1),
        ('      is Avoid.</li>\n      <li><strong>Motorways</strong>',
         "      is Avoid.</li>\n      <li><strong>Fast multilane highways are LTS 4.5.</strong> A trunk or primary road posted 55 mph\n      [89 km/h] or faster, with two or more lanes each way or divided, is LTS 4.5 in a town or out,\n      wherever RouteMaker's own formula rates the road (Maryland's highway agency rates its four-lane\n      55 mph [89 km/h] roads the same way). Ramps, roads tagged as expressways\n      (the rule above) and roads with a separated bike track on them or beside them keep their own\n      rating.</li>\n      <li><strong>Busy two-lane rural highways are LTS 4.5.</strong> Outside a town, a trunk or primary road\n      with one lane each way and no bike lane or shoulder, carrying 18,000 or more vehicles a day (where Maryland's highway agency\n      rates such a road 4, RouteMaker reads it as 4.5 too; the agency table above gives the exact\n      conditions).</li>\n      <li><strong>Motorways</strong>", 1),
        # #785: DDOT's painted-lane floor of 2.5 is gone.
        ('      But a painted lane on a road DDOT rated above LTS 2.5 is never rated calmer than LTS 2.5,\n      since paint on a busy road may still be stressful. The road panel says which rating is used\n      and why.</li>',
         "      On a painted lane, DDOT's rating is read again by the traffic beside the lane, since paint on\n      a busy road may still be stressful (the table below). The road panel says which rating is used\n      and why.</li>", 1),
        # #785: DDOT's 2020 level read through the owner's rules (ddot_rules.py).
        ('<tr><th scope="row">DDOT<sup class="cite"><a href="#ref-3" aria-label="source 3">[3]</a></sup></th><td>District of Columbia</td><td>1 to 4</td><td>The same level</td></tr>',
         """<tr><th scope="row">DDOT<sup class="cite"><a href="#ref-3" aria-label="source 3">[3]</a></sup></th><td>District of Columbia</td><td>1 to 4</td><td>The same level where RouteMaker's formula agrees, or where there is no traffic count and no painted bike lane. Otherwise the same level, except where a rule below reads DDOT's 2020 level again from DC's traffic count, the through lanes (both directions together) and the bike lane, from the next map update. A protected lane or path still sets a higher DDOT level aside for the formula's. Why: DDOT's ratings date from 2020 and DC's traffic has changed since, so each rule gives a block the level that similar DC streets have where DDOT and the formula agree. The rules were set on the formula's whole levels, so in the rows below a formula 2.5 counts as 2, 3.5 as 3, and so on, unless a row says otherwise. Where DDOT is the higher, the reading stays between the formula's level and DDOT's; where DDOT is calmer than a formula half step, the reading goes no higher than that half step, except on a painted bike lane (its own row below).</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>1 on a roadway with no bike lane mapped on it that the formula rates 3 or more (DDOT rated it with a path or lane beside it)</td><td>LTS 2.5 below 6,000 cars a day; 3 from 6,000; 3.5 from 15,000 on three or more lanes; 4 from 30,000</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>1 on a street with no bike lane that the formula rates 2</td><td>Below 3,000 cars a day, DDOT's 1; LTS 2 from 3,000; 2.5 from 9,000, or from 6,000 on three or more lanes</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>2 on a street with no bike lane that the formula rates above 2 (2.5 included)</td><td>Below 4,500 cars a day, DDOT's 2; LTS 2.5 from 4,500; 3 from 8,000; 3.5 on four or more lanes from 10,000</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>3 or 4 on a street with no bike lane that the formula rates 2 or less</td><td>LTS 2 below 3,000 cars a day; 2.5 from 3,000: halfway between a DDOT 3 and a formula 2, because the formula's 2 fits quiet streets but a busier one is harder to ride (1st Street NW, at about 5,000 to 7,500 a day, is one); 3 from 8,000</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>4 on a road with no bike lane that the formula rates 3</td><td>Four or five lanes: LTS 3 below 8,000 cars a day, 3.5 from 8,000, DDOT's 4 from 15,000. Six or more lanes: LTS 3 below 10,000, DDOT's 4 from 10,000. Up to three lanes: LTS 3; 3.5 from 15,000 on one or two lanes; DDOT's 4 from 20,000, or from 15,000 on three lanes. With no lane count, DDOT's 4</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>2 on a quiet street with no bike lane that the formula rates 1, counted at 1,200 cars a day or less</td><td>LTS 1.5 (quiet streets with no count keep DDOT's 2)</td></tr>
<tr><th scope="row">DDOT</th><td></td><td>1 to 4 on a street with a painted bike lane, where DDOT and the formula differ</td><td>By the traffic beside the lane: on one or two lanes (or with no lane count) LTS 2 below 9,000 cars a day (or with no count), 2.5 from 9,000; on three or more lanes 2.5, 3 from 9,000, 3.5 from 15,000. Kept between the two ratings where DDOT is the higher, and never below DDOT where DDOT is calmer</td></tr>""", 1),
        # #779: MDOT SHA's level read through the owner's rules (mdot_sha_rules.py).
        ('<tr><th scope="row">MDOT SHA<sup class="cite"><a href="#ref-4" aria-label="source 4">[4]</a></sup></th><td>Maryland state roads</td><td>1 to 4</td><td>The same level</td></tr>',
         """<tr><th scope="row">MDOT SHA<sup class="cite"><a href="#ref-4" aria-label="source 4">[4]</a></sup></th><td>Maryland state roads outside Montgomery County (inside it, the county's rating wins)</td><td>1 to 4</td><td>The same level, except where a rule below reads it again from SHA's own road type, speed, lanes, shoulders, bike lane and traffic count, and whether the road is urban, from the next map update. Urban means inside a Census urban area. Why: matched against Montgomery County's own ratings of the same roads, SHA's levels run high on some kinds of road and low on others; most rules below read those kinds of road the way the county rates them; the other-direction rule fixes a gap in SHA's records.</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>4 on an urban two-lane collector where SHA assumed 35 mph [56 km/h], up to 15,000 cars a day</td><td>LTS 3; 3.5 at 10,000 to 15,000 cars a day</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>4 on an urban two-lane street at 30 mph [48 km/h] or less, under 15,000 cars a day</td><td>LTS 2.5; 3 from 7,500 cars a day</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>3 or less on four or more lanes at 30 to 45 mph [48 to 72 km/h], or two lanes posted 40 to 45 mph [64 to 72 km/h], without a protected bike lane (a two-lane road with a painted bike lane at 40 mph [64 km/h] that SHA rates 3 keeps its 3)</td><td>LTS 4; 3.5 with a painted bike lane</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>2 on an urban two-lane 35 mph [56 km/h] road with shoulders 4 ft [1.2 m] or wider on both sides and no painted bike lane</td><td>LTS 3; 3.5 at 10,000 to 15,000 cars a day; 4 above 15,000</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>1 or 2 on an urban two-lane street at 25 mph [40 km/h] or less, carrying 5,000 to 15,000 cars a day, with no bike lane or other bike marking</td><td>LTS 2.5</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>2 or less on a rural minor collector carrying 1,500 or more cars a day, where SHA assumed the speed</td><td>LTS 3.5</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>4 on a highway of four or more lanes posted 55 mph [89 km/h] or more</td><td>LTS 4.5</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>4 on a rural principal arterial (an expressway or other main highway, not an Interstate) with two or three lanes, carrying 18,000 or more cars a day, with no bike lane or other bike marking</td><td>LTS 4.5, as RouteMaker's own formula rates a busy two-lane rural highway, so US 15 reads the same on both sides of the Potomac</td></tr>\n<tr><th scope="row">MDOT SHA</th><td></td><td>1 to 4, on SHA's record for a road's other direction, lying within 130 ft [40 m] of the first direction's record</td><td>The first direction's level, as read above: SHA rates that second record about 0.6 of a level calmer, though a rider meets the same road</td></tr>""", 1),
        # Gravel with tight bends or one lane (#782).
        ("""more than 30 mph [48 km/h], and a narrow or winding rural road with no traffic count at 25 mph
    [40 km/h].</p>""",
         """more than 30 mph [48 km/h], and a narrow or winding rural road with no traffic count, or one of
    1,500 vehicles a day or fewer, at 25 mph [40 km/h]. Gravel counts as winding with at least two bends tighter than a 330 ft [100 m] radius, at least
    one every half mile [800 m], since bends, not the surface, slow drivers on gravel; one-lane gravel counts as
    narrow. Other straight gravel stays at 30 mph [48 km/h].</p>""", 1),
        # Half steps' own colors (#780).
        ("""<line x1="2" y1="7" x2="62" y2="7" stroke="#1c1917" stroke-width="10"/><line x1="2" y1="7" x2="62" y2="7" stroke="#c81e1e" stroke-width="8"/><line x1="2" y1="7" x2="62" y2="7" stroke="#f28c28" stroke-width="5" stroke-dasharray="20 2.5"/>""",
         """<line x1="2" y1="7" x2="62" y2="7" stroke="#560a0e" stroke-width="8"/><line x1="2" y1="7" x2="62" y2="7" stroke="#e3261c" stroke-width="5" stroke-dasharray="20 2.5"/>""", 1),
        ("On the map: very long orange dashes on red, with a black edge, in a wider line.",
         "On the map: very long red dashes on a dark red edge, in a wider line.", 1),
        ("""<line x1="2" y1="7" x2="62" y2="7" stroke="#111111" stroke-width="10"/><line x1="2" y1="7" x2="62" y2="7" stroke="#d42020" stroke-width="6.5" stroke-dasharray="16 3 1.6 3"/>""",
         """<line x1="2" y1="7" x2="62" y2="7" stroke="#1c1917" stroke-width="12"/><line x1="2" y1="7" x2="62" y2="7" stroke="#ffffff" stroke-width="10"/><line x1="2" y1="7" x2="62" y2="7" stroke="#d6008f" stroke-width="6.5" stroke-dasharray="16 3 1.6 3"/>""", 1),
        ("On the map: red dashes and dots on black, the widest line.",
         "On the map: magenta dashes and dots on a white edge with a black ring, the widest line, so no red means Avoid.", 1),
        ("""On the
    map, a half step looks like the level below it. From zoom 15 it adds a dash
    in the color of the level above.</p>""",
         """On the
    map, a half step looks like the level below it until zoom 15. From zoom 15 a paved half step has colors of its
    own over the lower level's pattern: 1.5 a mid green, 2.5 a yellow green, 3.5 orange on red with a black edge
    (LTS 4's look before version 0.16.0) and 4.5 dark red on red with a black edge. An unpaved one keeps its
    level's brown or gray. A route and its legend show half steps in the same colors. With High contrast on, whose
    map colors don't rely on red and green, a half step keeps the level below's look with a dash in the next
    level's color, on the route too.</p>""", 1),
    ],
    "how-it-works": [
        ('<td>Multi-lane roads at 35 mph [56 km/h] and more</td>',
         '<td>Multi-lane roads at 35 to 50 mph [56 to 80 km/h]</td>', 1),
        # #790: fast multilane highways.
        ('<td>Rural expressways, where often there is no way around</td>',
         '<td>Rural expressways, where often there is no way around, multilane highways posted 55 mph [89 km/h] or more, and two-lane rural highways with no bike lane or shoulder carrying 18,000 vehicles a day or more</td>', 1),
        # #785: DDOT's painted-lane floor of 2.5 is gone.
        ('is mapped and DDOT rated the road busier (a painted lane there is never rated calmer than LTS 2.5).',
         'is mapped and DDOT rated the road busier (a painted lane there is read by the traffic beside it).', 1),
    ],
    "routing": [
        # #818: half-step junctions priced at the midpoint.
        ("movement and the control in words.</p>",
         """movement and the control in words.</p>
<p>Where the road you cross, join or turn across is at a half step, LTS 2.5 or 3.5 (on the map,
or by its traffic as below), the junction costs halfway between what it would cost with that road a level calmer and a level
busier, at every hour, rush hour included, just as a stretch of such a road costs halfway
between its two levels. So rush hour's doubling and its 1.86 calm mi [3.0 km] floor for giving
way to an LTS 4 road reach an LTS 3.5 road halfway. LTS 2 costs nothing at a junction, so a
2.5 road costs half of what an LTS 3 road would, even at an all-way stop. If your own road is
at the same half step, it is read the same way, so neither road gains the right of way. A 4.5
road is priced as LTS 4. The route description gives the road's half step on the map after its name, as in
"(LTS 3.5)". The time lost at the junction (see
<a href="#junction-time">Time lost at junctions</a>) is not split.</p>""", 1),
        ("ten minutes of riding;",
         "ten minutes of riding, and an LTS 3.5 road gets halfway to both;", 1),
        # #785: DDOT read through the owner's rules.
        ("RouteMaker keeps the agency's rating, since an agency's data outranks the formula and a\nrating is lowered only with a clear reason.</li>",
         'RouteMaker kept the agency\'s rating, since an agency\'s data outranks the formula and a\nrating is lowered only with a clear reason. From the next map update DDOT\'s 2020 levels are read again by\nDC\'s latest traffic count and lanes (see <a href="/about/stress.html#which-rating">which rating wins</a>),\nso this block\'s level may change.</li>', 1),
    ],
    "using": [
        # #822: Dawn and Dusk, and what they mean (Stephen, 2026-10-31).
        ("A line under the time gives sunrise or sunset when it falls during the ride or within\nabout an hour of arriving, worked out on your device<sup class=\"cite\"><a href=\"#ref-2\" aria-label=\"source 2\">[2]</a></sup>.",
         "A line under the time gives dawn and sunrise, or sunset and dusk, when the first of them still ahead\nfalls during the ride or within\nabout an hour of arriving, worked out on your device<sup class=\"cite\"><a href=\"#ref-2\" aria-label=\"source 2\">[2]</a></sup>.\nDawn and dusk are civil dawn and civil dusk, when the sun\'s center is 6 degrees below the horizon:\nabout half an hour before sunrise and after sunset in the DC area.", 1),
        # Say where to (#767).
        ("""straight line: "Dupont Circle, Washington · 0.3 mi (0.5 km)". An address keeps the order the search gives it.</li>""",
         """straight line: "Dupont Circle, Washington · 0.3 mi (0.5 km)". An address keeps the order the search gives it.</li>
<li><strong>Say where to:</strong> tap the microphone in Where to? and say a place to search for it. The places
found are lettered A, B, C: say a letter, its spelling-alphabet word (Alfa, Bravo) or the place's name to route there,
and anything else you say is searched instead (the website listens again by itself; in the Android app, tap the
microphone again). It shows only where speech input works, needs a connection, and is hidden in Haitian Creole,
Pashto and Tigrinya.</li>
<li><strong>A rough first location</strong>, such as one from Wi-Fi or a cell tower more than 0.6 mi [1 km] out, shows
a big circle around your dot. Go looks again every 20 seconds, up to six times, and moves the map to you once it is sure, if the rough dot is still on screen. It stops once you pick a destination.</li>""", 1),
    ],
}


# Final v0.16.0 docs audit (reports/release-v0.16.0/docs-consistency-final.md), applied last.
_LATE = {
    "stress": [
        # B1: #821/#825, every road at a junction read by its traffic.
        ("""    <p>A road you give way to (at a stop sign on your side, or where nothing is mapped and your road is
    no busier) with two or more through lanes each way, or three or more on a one-way, is priced by its
    traffic rather than its bike lane where that is higher: LTS 3 above 20 mph [32 km/h], and LTS 4 from 30
    mph [48 km/h] unless a count shows 8,000 vehicles a day or fewer and it is under 35 mph [56 km/h].""",
         """    <p>Every road at a junction, your own included, is priced by its traffic rather than its bike lane
    where that is busier than its level on the map, at every control, signals and all-way stops included: a
    bike lane does nothing for a rider waiting for a gap in the traffic beside it. A road with two or more
    through lanes each way (three or more on a one-way) is LTS 3 above 20 mph [32 km/h] and LTS 4 from 30 mph
    [48 km/h], unless a count shows 8,000 vehicles a day or fewer and it is under 35 mph [56 km/h]. A narrower
    road is read as riding in its traffic with no bike lane, from its posted speed and count, half steps
    included; one with no posted speed keeps its map level. The road's""", 1),
        ("The road's Its color on the map", "The road's color on the map", 1),
        # B5: #814, the stress bar's half steps.
        ("A route and its legend show half steps in the same colors.",
         "A route, its stress bar and its legend show half steps in the same colors, and a screen reader names\n    them, such as \"LTS 3.5\" (an older saved route's bar shows whole levels only).", 1),
        ("level's color, on the route too.</p>", "level's color, on the route and the bar too.</p>", 1),
    ],
    "using": [
        # B2: #810, letters only in English and Spanish; other words keep the list.
        ("""say a place to search for it. The places
found are lettered A, B, C: say a letter, its spelling-alphabet word (Alfa, Bravo) or the place's name to route there,
and anything else you say is searched instead (the website listens again by itself; in the Android app, tap the
microphone again).""",
         """say a place to search for it. In English
and Spanish the places found are lettered A, B, C: say a letter, its spelling-alphabet word (Alfa, Bravo) or the
place's name to route there (the website listens again by itself; in the Android app, tap the microphone again).
Anything else keeps the list and says no letter was heard. In other languages, tap a place.""", 1),
        # B4: #810, the rough start line.
        ("if the rough dot is still on screen. It stops once you pick a destination.</li>",
         "if the rough dot is still on screen. The start line says how rough, such as \"Start: your location,\nwithin about 2 mi (3 km)\", and a screen reader hears it. It stops once you pick a destination.</li>", 1),
        # B5: #814.
        ("over a bar of its\nstress levels and a slim strip", "over a bar of its\nstress levels, half steps ridden in their own colors, and a slim strip", 1),
        ("a screen reader hears every level's share.", "a screen reader hears every level's share, half steps included.", 1),
        # M2: #822, Dawn and Dusk in the ride screen diagram.
        ("Near sunrise or sunset, a line gives the time and how long until it.",
         "Near dawn or dusk, a line gives dawn and sunrise, or sunset and dusk, and how long until each.", 2),
    ],
    "accessibility": [
        # B3: #827/#829, the top row's words may shrink.
        ("""<li><strong>End ride</strong> and <strong>Go round</strong> have larger text, and stay on one line on
the narrowest phones; off the route,""",
         """<li><strong>End ride</strong> and <strong>Go round</strong> share the top row, with larger text. Where their
words do not fit on one line, they go onto two lines inside each button; where a single word is still too wide,
the words get smaller, to half size at most; only where even that does not fit does one go under the other, at
full size. Off the route,""", 1),
        ("sit just under them, as\nbig.", "sit just under them, at the\nsame full size.", 1),
    ],
    "routing": [
        # B6: #780, the screenshot predates the new palette.
        ("with the stress map underneath in its usual colours.",
         "with the stress map underneath in the colors it had then (before version 0.16.0, LTS 4 was drawn orange\non red, the look LTS 3.5 has now).", 1),
    ],
    "mass-ride": [
        # M1: #818, half-step junction markers, on the cautious side.
        ("A crossing of an LTS 3 road gets an orange marker. A crossing\nof an LTS 4 or Avoid road gets a red one.",
         "A crossing of an LTS 2.5 or 3 road gets an orange marker. A crossing\nof an LTS 3.5 or higher road, Avoid included, gets a red one.", 1),
    ],
}
for _k, _v in _LATE.items():
    FIXES.setdefault(_k, []).extend(_v)


# v0.16.2: Share live copies the link when the share sheet fails, and sends the link without the GPX file.
_V162 = {
    "using": [
        # #840: a follower who said Yes is shown riding or not; the count includes you once your dot is in.
        ("On a Share ride or Share live link, while you ride, it is shown on or off the\nroute,",
         "On a Share ride or Share live link, it is shown on or off the route\nwhile your page is open and in front, riding or not,", 1),
        ("are off the route for 10 minutes (not counted while you ride a\nShare ride or Share live link)",
         "are off the route for 10 minutes (not counted on a\nShare ride or Share live link)", 1),
        ("and a screen reader hears it, such as \"3 riders on the route\".",
         "and a screen reader hears it, such as \"3 riders on the route\". You are counted only once the server has\nyour dot, so a count that leaves you out means your location is not going out yet.", 1),
        ("With no share sheet it\ncopies the link instead,", "With no share sheet, or where the sheet fails, it\ncopies the link instead,", 1),
        ("(with no share sheet it copies the link and says so, or says it could not)",
         "(with no share sheet, or where the sheet fails, it copies the link and says so, or says it could not)", 1),
        ("and the Android app until its next update), it copies the link and starts the\nride,",
         "and the Android app until its next update), or where the share sheet fails to open, it copies the link and\nstarts the ride all the same, with you leading,", 1),
        ("If the route isn't ready or the share or copy fails, it says so beside the button and nothing\nstarts.",
         "If the route isn't ready, or neither the share nor the copy works, it says so beside the button and\nnothing starts. Closing the share sheet without sending isn't a failure: nothing is copied, nothing starts and\nnothing is said (in the Android app, backing out still counts as sent; see below). Share live and Share ride\nsend the link on its own, without the route\'s GPX file. On a phone, when the link starts a rider\'s ride, the\nscreen that opens offers Download GPX; anyone who opens the link can also save the route as GPX from Save.", 1),
    ],
}
if common.RELEASE >= (0, 16, 2):
    for _k, _v in _V162.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.17.0 (#843): the place boxes read coordinates and plus codes on the phone (lib/sharedLocation.ts, lib/plusCode.ts).
_V170 = {
    "using": [
        # #867: Home, Work and favorites in Where to? (lib/savedPlaceSearch.ts, PlaceSearch.tsx).
        ("""An address keeps the order the search gives it.</li>""",
         """An address keeps the order the search gives it. Your Home, Work and favorites come before the places found when your
words name them; the start of a name ("Joe" for Joe's Bikes) is enough. Said into the microphone, "home", "work" or a
favorite's whole name routes there at once. They are never added to your recent places.</li>""", 1),
        ("RouteMaker as the destination.</li>\n",
         "RouteMaker as the destination.</li>\n<li><strong>Coordinates and plus codes:</strong> every place box (Where to?, the start and stops,\n"
         "Plan's From, To and Add a stop, Home and favorites) also takes coordinates (38.8893, -77.0023 or\n"
         "38°53'21.5\"N 77°00'08.3\"W) and plus codes (87C4VXQX+P3, or VXQX+P3 Washington). The app reads them itself;\n"
         "nothing is sent to a search. A short plus code is placed nearest the route's start, else your location or the\n"
         "map's view; the town after it is ignored, so use the full code for a place far away.</li>\n", 1),
        # #859 (battery): the pauses of a ride and Roam, and a watcher's slower reads.
        ("""<li><strong>In the background:</strong> after 10 minutes with the page out of sight, the ride pauses to
save battery and stops using your location; <strong>Resume</strong> carries on.</li>""",
         """<li><strong>Pauses to save battery:</strong> a ride pauses after 10 minutes staying in one place once you
have arrived, and Roam after 10 minutes without moving; in a browser, either also pauses after 10 minutes out of
sight. A pause stops the map and the cues following you and lets the screen sleep. After a stay, your location is
checked every 30 seconds instead; in the Android app, riding off more than about 100 ft [30 m] carries on by itself.
Otherwise <strong>Resume</strong> carries on.</li>""", 1),
        # #869 (bike racks): the spot card's rack pins and Ride to the bike rack, End at the bike rack, the racks layer.
        ("""never a route by itself. <strong>List</strong> shows the same places""",
         """never a route by itself. The three nearest bike racks within 500 ft [152 m] are pins too, and
<strong>Ride to the bike rack</strong>, under Ride here, says how far the nearest is and rides there instead; it is
not offered when the spot is already at a rack. <strong>List</strong> shows the same places""", 1),
        ("""and <strong>Best order</strong> appears with two or more stops. Undo takes a stop back out.</li>""",
         """and <strong>Best order</strong> appears with two or more stops. Undo takes a stop back out. With a route to
a place, the three nearest bike racks within 500 ft [152 m] of its end are pins. For a destination you picked or pressed in Go,
<strong>End at the bike rack</strong> under the card moves the end to the nearest in one change, so Undo puts it back; <strong>Ride here</strong> on a rack's card
does the same. When the end is already at a rack, the button reads <strong>Rack full? Next one</strong> instead,
with how far that rack is from the first: each press moves the end to the nearest rack not yet tried, within 1,000 ft
[305 m] of the first rack, and the button goes once none is left. A route opened from a link, a saved route, a
file or Plan shows the pins but not the button.</li>""", 1),
        # #871: the ride's arrival line for a full rack.
        ("""turn card reads "Arrived:" and the place, and End ride becomes a filled <strong>Done</strong>. Either shows the ride""",
         """turn card reads "Arrived:" and the place, and End ride becomes a filled <strong>Done</strong>. When the route
ends at a bike rack with others within 1,000 ft [305 m], the card also says "Rack full? Next one:" with how far and
which way from you; <strong>Show on map</strong> pins that rack, then <strong>Next rack</strong> pins the one after,
nearest first, and back to the first after the last. End ride or Done shows the ride""", 1),
        ("""flush and portable restrooms, and bike repair stands, from street zoom.""",
         """flush and portable restrooms, and bike repair stands, from street zoom; and bike racks, pink squares with
a U-shaped rack, from zoom 15 (a few blocks across). In DC the racks are DDOT's public bike racks, with
OpenStreetMap's where DDOT lists none; elsewhere they are OpenStreetMap's. Racks within 50 ft [15 m] of each other
count as one place, with their racks added up. A rack's card says how many racks or spaces it has, whether it is
covered, that lockers may need a key, a card or a rental, and whose list it is from.""", 1),
        ("""your dot, so a count that leaves you out means your location is not going out yet.""",
         """your dot, so a count that leaves you out means your location is not going out yet. Someone who only
watches, with no dot of their own, sees the dots move every 15 seconds.""", 1),
    ],
    "accessibility": [
        # #859 (battery): the base map turns dark with the dark theme, and on the bike at night and in tunnels.
        ("""<li><strong>Dark mode</strong> follows your device for the panels; the map stays light, so the stress
colors read the same.""",
         """<li><strong>Light and dark colors</strong> follow the sun unless you choose otherwise: light by day and dark
from sunset to sunrise, the map included, which also saves battery on most phones. Settings, Display, Colors can
instead follow your phone's setting, or stay always light or always dark. During a ride or Roam the map is also dark
from sunset to sunrise and in a tunnel, whichever you choose. The map's zoom buttons, scale and credits turn dark
whenever the map does. The stress colors stay the same; on the dark map, a line whose color would not stand out gets a white
edge.""", 1),
        # #861: the Colors setting in the settings table, and High contrast's names are stronger, not darker.
        ("""drafts included.</td><td>On this device</td></tr>""",
         """drafts included.</td><td>On this device</td></tr>
<tr><th scope="row">Colors</th><td>Settings, Display</td><td>Sunrise and sunset (light by day, dark from sunset to sunrise), Phone's setting, Always light or Always dark. Sunrise and sunset unless you choose.</td><td>On this device</td></tr>""", 1),
        ("stronger borders and text, darker street names,", "stronger borders and text, stronger street names,", 1),
        # #859: the compass stops after 2 minutes without a GPS heading, or when the page is hidden.
        ("""and GPS takes over once you move.""",
         """and GPS takes over once you move. To save battery the compass also stops after 2 minutes without a GPS
heading, or when the page goes out of sight, and does not start again by itself.""", 1),
        # #859: on the dark map the names' outline is dark, and High contrast strengthens them rather than darkening.
        ("darkens the street names on the map, and", "gives the street names on the map stronger contrast, and", 1),
        ("Street names sit on a white outline", "Street names sit on a white outline (a dark one on the dark map)", 1),
        ("both on the same white outline.", "both on the same outline.", 1),
        ("the street names' type and white outline", "the street names' type and outline", 1),
    ],
    "routing": [
        # 2026-11-01 review: the worked example's 18th St NW block (sweep-v016: DDOT 4 read as 3 at 10,014 a day; no review row).
        ("""RouteMaker kept the agency's rating, since an agency's data outranks the formula and a
rating is lowered only with a clear reason. From the next map update DDOT's 2020 levels are read again by
DC's latest traffic count and lanes (see <a href="/about/stress.html#which-rating">which rating wins</a>),
so this block's level may change.</li>""",
         """On that day RouteMaker kept the agency's rating. The map has since read DDOT's 4 there again as LTS 3,
by DC's latest count of about 10,000 cars a day on two through lanes, and the
<a href="/about/stress.html#review">2026 review of every road</a> kept that 3, so the same request may now
go the shorter way.</li>""", 1),
        # #877 (carried from its hand edit): all gravel is priced as compacted gravel.
        ("""(90%) and on any gravel.</li>""",
         """(90%) and on any gravel. Every way mapped plainly as gravel or fine gravel, road, track or path, counts as
compacted gravel. Loose gravel is pebbles, sand, plain unpaved, or a mixed value with gravel in it such as
gravel;dirt.</li>""", 1),
        # #866 (carried from its hand edit): a short hop between two turns is said as one move.
        ("""not "Blair Road Northwest bike lane". You choose screen""",
         """not "Blair Road Northwest bike lane". A hop of under 50 ft [15 m] between two turns, such as onto a
cycle track that begins just up a cross street, or across a corner's crosswalks, is said as the one move you make
there: straight on, or the one turn, not "Right, then left". A crosswalk onto a path is still said as the crossing.
You choose screen""", 1),
    ],
    "how-it-works": [
        ("""<a href="/about/stress.html#places">what each place tells us</a>.</p>""",
         """<a href="/about/stress.html#places">what each place tells us</a>.</p>
<p>From the next map update, every road in the region has also been rated again from all the data RouteMaker
holds, and each rating that differed from an agency's, the formula or the map was checked by skeptical
reviewers. Agency ratings are evidence, not the final word, and where we keep a different level the road panel
says why: <a href="/about/stress.html#review">the 2026 review of every road</a>.</p>""", 1),
    ],
    "stress": [
        # #864: DC's two-way record no longer opens a street the map shows one-way (agency_roads.ROW_TWO_WAY).
        ("""<p>In the District, the city's own street records (posted speed, lanes, one-way,
    bike lanes and parking) take priority over the map's tags.""",
         """<p>In the District, the city's own street records (posted speed, lanes, bike lanes and
    parking) take priority over the map's tags. The city's record can make a street one-way, but a street the map
    shows as one-way stays one-way unless the owner has confirmed it is two-way, and Mass Ride keeps it one-way
    either way.""", 1),
        # 2026-11-01 region rating review (#851/#865/#868; Stephen 2026-11-02: "make sure the new methodology for
        # picking LTS is reflected in the documentation", with notable departures from each agency).
        ("""<li>The first source that rates a road wins: community corrections, then a local agency, then the state
agency, then RouteMaker's own formula.</li>""",
         """<li>The first source that rates a road wins: community corrections, then a local agency, then the state
agency, then RouteMaker's own formula.</li>
<li>From the next map update, every road in the region has been rated again from all the data RouteMaker holds,
and checked by skeptical reviewers. An agency's rating is evidence, not the final word: where we keep a different
level, the road panel's Why line says why (<a href="#review">The 2026 review</a>).</li>""", 1),
        ("""      <li><a href="#which-rating">Which rating wins</a></li>
""",
         """      <li><a href="#which-rating">Which rating wins</a></li>
      <li><a href="#review">The 2026 review of every road</a></li>
""", 1),
        ("""reasons such as fast drivers, poor sightlines or a dangerous merge. Each one is approved by hand;
      none is applied automatically.</li>""",
         """reasons such as fast drivers, poor sightlines or a dangerous merge. Each one is approved by hand;
      none is applied automatically. From the next map update this includes the
      <a href="#review">2026 review of every road</a>, which outranks the agencies below.</li>""", 1),
        ("""  <section>
    <h2 id="places">""",
         """  <section>
    <h2 id="review">The 2026 review of every road</h2>
<p>On 1 November 2026 every road in the region open to bikes, about 78,900 miles [127,000 km], was rated
    again from everything RouteMaker holds about it: its posted or default speed, lanes, traffic count, bike
    lane or path, road type, and every agency rating that covers it. Roads with the same evidence
    were rated together, on the full scale with half steps. Wherever the new level differed from an agency's,
    from the formula or from the map, skeptical reviewers checked it again, looking for a fact that would put
    it higher or lower. AI agents did the rating and the checks, working
    to RouteMaker's written rules, and the owner approved each state's results before they were loaded.</p>
<details class="more"><summary>More: The 2026 review of every road</summary>
<div class="more-body">
    <p>Agency ratings were treated as evidence, not as the final word. Where ours disagreed with an agency's,
    that was a reason to check our own facts harder, not to defer: the agency's level was kept only where a
    reviewer could name a fact our rating had missed. Agency ratings date from different years (DDOT's from
    2020), and some were set from an assumed speed or with no traffic count.</p>
    <p>The results take effect from the next map update as <a href="#corrections">corrections</a>:
    19,802 roads in the District, 34,781 in Maryland, 8,998 in Virginia and 434 in West Virginia, counted as
    OpenStreetMap ways. Where we keep a level that differs from an agency's, the road panel's Why line gives the
    reason in a sentence. On one street it says that DDOT's 2020 layer gives 4, but the street is a 20 mph [32 km/h]
    two-lane residential street with no count showing through traffic, so it is LTS 2. Virginia and West Virginia publish no stress ratings RouteMaker uses, so
    roads there were checked against the formula and the map. Quiet residential streets stay at LTS 1, and the owner
    chose to rate alleys and other service roads at LTS 1.5 (see <a href="#special">Special cases</a>).</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Notable departures from the agencies">
<table>
<caption>Notable departures from the agencies</caption>
<thead><tr><th scope="col">Road</th><th scope="col">Agency's level</th><th scope="col">Ours</th><th scope="col">Why</th></tr></thead>
<tbody>
<tr><th scope="row">Crittenden Street NW, Washington</th><td>DDOT 4</td><td>LTS 2</td><td>A 20 mph [32 km/h] residential street, one lane each way, with no traffic count showing through traffic. DDOT's 2020 level is out of date.</td></tr>
<tr><th scope="row">Southeast Boulevard, Washington</th><td>DDOT 2</td><td>LTS 4</td><td>Two lanes at 30 mph [48 km/h], with about 12,600 to 15,200 cars a day and no bike lane.</td></tr>
<tr><th scope="row">Old Joppa Road, Harford County</th><td>MDOT SHA 4</td><td>LTS 2.5</td><td>A two-lane road posted 30 mph [48 km/h], with about 4,300 cars a day: rated like other slow two-lane roads under 7,500 cars a day.</td></tr>
<tr><th scope="row">Baltimore Avenue (US 1) between Beltsville and Laurel, Prince George's County</th><td>MDOT SHA 2</td><td>LTS 4.5</td><td>Two or more lanes each way posted 50 mph [80 km/h], with about 31,600 cars a day and no bike lane.</td></tr>
<tr><th scope="row">Old Georgetown Road, North Bethesda</th><td>Montgomery County 4</td><td>LTS 2.5</td><td>A separated bike lane keeps riders out of the 40 mph [64 km/h] traffic, about 35,600 cars a day. Not 2, because of that traffic at the crossings.</td></tr>
<tr><th scope="row">River Road, western Montgomery County</th><td>Montgomery County 1</td><td>LTS 3.5</td><td>A rural road with about 3,275 cars a day and no shoulder or bike lane.</td></tr>
</tbody>
</table>
</div>
    <p>Each row is a stretch, not the whole road; elsewhere the same road may keep the agency's level.</p>
  </div></details>
</section>

  <section>
    <h2 id="places">""", 1),
        ("""so a trail that starts in a parking lot is joined to the road beside it.</li>""",
         """so a trail that starts in a parking lot is joined to the road beside it.</li>
      <li><strong>Alleys, driveways, parking aisles and other service roads</strong> open to cars, which would
      otherwise rate LTS 1, are LTS 1.5 across the region from the next map update: they have delivery trucks,
      turning cars and blind exits. A correction can still set one differently.</li>""", 1),
        ("and makes the street names darker.", "and gives the street names stronger contrast.", 1),
    ],
}
# v0.18.0 (#884): Road Bike replaces the Avoid gravel box (core.presets ROAD_BIKE, Variant.PAVED).
_V180 = {
    # Release review (v0.18.0): walks and transit followed in a ride (#886, #888), Avoid stairs (#887),
    # live trip checks (#893), the connector's potential closures (#894).
    "using": [
        ("""Bikeshare or transit legs cannot be resumed yet.</li>""",
         """Bikeshare, transit, Walk or Run trips, or a ride with a walk to its start or from its end, cannot be resumed yet.</li>
<li><strong>Walks and transit.</strong> On a Walk, Run, Bikeshare or transit trip, walks and runs are said turn by turn, as rides
are, and are never "off route". On a train or bus the screen lists the stops ahead and says "Next stop: Union Station.
Get off there." one stop before yours (on a bus, to press the stop button), then "Get off here". With no location for
a while, underground, it follows the timetable and says so. On Walk the button reads Start walk, and on Run, Start run.</li>""", 1),
        ("""it is kept private.</li>""",
         """it is kept private.</li>
<li><strong>Avoid stairs on walks</strong> (Settings, Riding) keeps the walks of Walk, Run, Bikeshare and transit trips off
flights of steps where a step-free way, such as a ramp or an elevator, is near. Off unless you turn it on; kept on
this device.</li>""", 1),
    ],
    "accessibility": [
        ("""a blind stoker on a tandem; <strong>Quiet</strong>, only arrival.</li>""",
         """a blind stoker on a tandem; <strong>Quiet</strong>, only arrival.</li>
<li><strong>Walks and transit</strong> use the same voice and settings: a walk or run is said turn by turn, each crosswalk
and busy crossing included, and on a train or bus "Next stop" is said one stop before yours, then "Get off here"
(<a href="/about/using.html#ride">Ride</a>).</li>""", 1),
    ],
    "architecture": [
        ("Live departures in transit plans; next trains", "Live departures in transit plans and in checks of a trip being ridden; next trains", 1),
        ("""for Bikeshare or transit, whose answers are live), so asking""", """for Bikeshare or transit, whose answers are live, or Walk, planned as transit is, or Run, planned by its own planner), so asking""", 1),
    ],
    # #890: what plan_route adds for optimizing (mcp/README.md).
    "assistants": [
        ("""such as park alerts and the parks' deer-management closures.""",
         """such as park alerts and the parks' deer-management closures. It also lists the permits and planned work along the
route (DDOT permits, DDOT ProTrack+, DC Water, WSSC Water) that may close the road or bike lane in their window, with
their miles, source and link; they are never routed round.""", 1),
        ("""so an assistant can move a via point onto a wider street and plan again.</td></tr>""",
         """so an assistant can move a via point onto a wider street and plan again. To help an assistant improve a route,
it also gives the unpaved miles, the minutes spent waiting at signals and stop signs, the miles, minutes, climb and
busy miles between stops (for food, water or an overnight stop), and where the steep grades and road hazards such as
cobbles and rails are. It can time the route at your own pace, leave out a road, follow a line you already have, and
answer the other routes its search found at the same settings, each as its own draft with its extra miles and
minutes against the chosen route.</td></tr>""", 1),
    ],
    "routing": [
        ("""With Avoid
gravel on, the engine is asked for a road bike at the same pace, which is also slower on rough pavement
(90%) and on any gravel. Every way mapped plainly as gravel or fine gravel, road, track or path, counts as
compacted gravel.""",
         """Road Bike's
road bike, timed at 15.5 mph [25 km/h], is also slower on rough pavement (90%) and on any gravel. On every other
ride type, every way mapped plainly as gravel or fine gravel, road, track or path, counts as compacted gravel;
on Road Bike's own map, gravel, fine gravel and compacted all count as gravel.""", 1),
        # #895: Road Bike weighs junction waits three times when it ranks routes (presets.WAIT_WEIGHTS).
        ("""(<a href="#junctions">Junctions</a>).</li>
<li><strong>Gates.</strong>""",
         """(<a href="#junctions">Junctions</a>). When Road Bike chooses between routes, these waits count three times
over, because a road rider loses their pace at every stop; the time shown is still the real wait.</li>
<li><strong>Gates.</strong>""", 1),
        ("30 seconds, 2 minutes on Group Ride, and 5 minutes", "30 seconds, 2 minutes on Group Ride and Road Bike, and 5 minutes", 1),
        ("30 on Group Ride, Mass Ride and Fast.</li>", "30 on Group Ride, Mass Ride, Fast and Road Bike.</li>", 1),
        ("<td>Fast, Mountain Bike, Mountain Goat</td>", "<td>Fast, Road Bike, Mountain Bike, Mountain Goat</td>", 1),
    ],
    "stress": [
        ("""    This is not on E-bike or Mass Ride, with electric""", """    This is not on E-bike, Road Bike or Mass Ride, with electric""", 1),
        ("""      <li>On every ride type except Mass Ride, you can move the slider from where the
      ride type starts it.</li>""", """      <li>On every ride type except Mass Ride, Walk, Walk + transit and Run, you can move the slider
      from where the ride type starts it.</li>""", 1),
    ],
}
# v0.19.0: the Units setting (#919, lib/units.ts): metric first where chosen; reach as a decimal.
_V190 = {
    "using": [
        ("""written right to left, and the page turns round for them.</li>""",
         """written right to left, and the page turns round for them.</li>
<li><strong>Units</strong> (Display): <strong>Miles and feet</strong>, the default, or <strong>Kilometers and
meters</strong>. With kilometers, every distance, height and speed shows metric first with US units in brackets, such
as "7.6 km (4.7 mi)", and the voice and screen readers say meters and kilometers. The target distance is then typed in kilometers, and the
cue sheet, lock screen, charts, contour labels and run pace follow. Kept on this device, and with your account when you
are signed in; changing it reloads the app, as Language does.</li>""", 1),
        ("only within a quarter mile\n[400 m] of the route", "only within 0.25 mi\n[400 m] of the route", 1),
        ("""On Walk the button reads Start walk, and on Run, Start run.</li>""",
         """On Walk the button reads Start walk, and on Run, Start run. With stops, the trip is followed one leg at a time,
and at each stop <strong>Start the next leg</strong> plans the rest again from where you are.</li>""", 1),
        ("""These three are hidden on a shared or fixed route and once you have arrived, and pressing one closes
the column.""", """These three are hidden on a shared or fixed route and once you have arrived, and pressing one closes
the column. Then comes one bubble for each graph of the next 2 mi [3.2 km] the route can draw: <strong>Stress</strong>
and <strong>Elevation</strong>, with <strong>Flow</strong> and <strong>Corkers</strong> first on a Mass Ride. Each
turns its graph on or off and says so; More stays open, and the graphs change once it closes. While you are on the route, the graphs that are on stack at the top of the bottom panel on
one distance axis, with a strip marking turns and busy junctions; on a shared ride they reach back to the last rider,
each rider a dot. Off unless you turn them on, and kept on this device.""", 1),
        ("with busy roads drawn faint until zoom 14.", "with busy roads drawn faint until zoom 14 (one with its bike way mapped beside it waits for zoom 15 and stays faint).", 1),
        # #928: graphs drawn only where there is room; point limits by ride type (#927 review).
        ("""each rider a dot. Off unless you turn them on, and kept on this device.""",
         """each rider a dot. Off unless you turn them on, and kept on this device. On a short screen or with Large text
there may not be room for every graph that is on: only the first ones in More's order are drawn, or none, and a line
names the rest, or, with no room for that line either, the app says "No room on this screen for: Elevation." once.""", 1),
        ("<figcaption>Up to 25 points. Points can also be added by tapping the map.</figcaption>",
         "<figcaption>Up to 25 points (a start, up to 3 stops and an end on Walk and the transit ride types). Points can also be added by tapping the map.</figcaption>", 1),
        ("""taps add is below. Up to 25 points in all.""",
         """taps add is below. Up to 25 points in all; on Walk, Walk + transit and both bike + transit types, a start, up to 3
stops and an end, with no via points, and on Bikeshare and Rebalance Ride a start and an end.""", 1),
    ],
    "accessibility": [
        ("""21 opens Go and Ride in it, drafts included.</td><td>On this device</td></tr>""",
         """21 opens Go and Ride in it, drafts included.</td><td>On this device</td></tr>
<tr><th scope="row">Units</th><td>Settings, Display</td><td>Miles and feet, or Kilometers and meters: every figure on screen metric first with US units in brackets, and the voice and screen-reader figures say meters and kilometers. Miles and feet unless you choose. Changing it reloads the page.</td><td>On this device; with your account when signed in</td></tr>""", 1),
    ],
    "trails": [
        ("""Each end is marked with its compass direction (N ... S), and a screen reader hears it, such as "Runs north
to south."</li>""", """Each end is marked, on the map and on the chart, by a round marker with its compass point in it (N ... S); a
loop's ends stay plain dots. The profile reads from north to south, or from west to east, whichever way the trail
mostly runs, and a screen reader hears it, such as "Runs north to south." A one-way trail's profile runs the way it
is ridden instead, even south to north or east to west, and says so, such as "One way: ridden south to north."; its
panel has a One way line saying to ride it as the chart runs, left to right. A climb's profile still reads bottom to
top.</li>""", 1),
        ("labeled in feet with meters in brackets.", "labeled in feet with meters in brackets, or meters first with Units set to Kilometers and meters.", 1),
    ],
    "routing": [
        ("straight if under a quarter mile [400 m]", "straight if under 0.25 mi [400 m]", 1),
        ("(longer than a quarter mile [400 m];", "(longer than 0.25 mi [400 m];", 1),
    ],
    "mass-ride": [
        ("within about a quarter mile [402 m]", "within 0.25 mi [402 m]", 1),
        ("""<li>Three charts follow the route: riders per minute, corker load and elevation.</li>""",
         """<li>Three charts follow the route: riders per minute, corker load and elevation.</li>
<li>During the ride, More can show <strong>Flow</strong> and <strong>Corkers</strong> graphs of the next 2 mi
[3.2 km], beside the Stress and Elevation graphs (<a href="/about/using.html#ride">Ride</a>).</li>""", 1),
    ],
}
_V190B = {
    # Release review (v0.19.0, docs-consistency.md): stops on Walk and transit trips (#907),
    # Arlington's Bike Comfort Index cited in owner rows (#912), graphs of the road ahead
    # (#913/#918), straight-over crossings said (#916/#917), Run's target resize (#909), the
    # faint-road rule (#911), plan_route's points. The stress page's footer keeps no GitHub link:
    # stressPage.test.ts allows it one external link, the literature review.
    "ride-types": [
        ("""Both take a start and an end, and their
walks are said turn by turn""", """Both take a start, up to 3 stops and an end, and their
walks are said turn by turn""", 1),
        ("""to a station or stop and takes the train or bus the rest of the way.</p>""",
         """to a station or stop and takes the train or bus the rest of the way.</p>
<p>Walk, Walk + transit and both bike + transit ride types take up to 3 stops between the start and the end, and no
via points. Each leg is planned as a trip of its own, leaving as you reach the stop before it. At a stop, once that leg
is done, <strong>Start the next leg</strong> plans the rest again from where you are, leaving then. Bikeshare and
Rebalance Ride still take only a start and an end.</p>""", 1),
        ("""sized to the target. It keeps one within about 12% of the target where it can (sizing the best again once where
none is), preferring one that runs no way twice, then the one with the most trail and fewest lights for its length. The
target""", """sized to the target, each from how much longer than its straight sides the ones before it ran. It keeps one within
about 12% of the target, preferring one that runs no way twice, then the one with the most trail and fewest lights for
its length; where none is that near, it takes the nearest and sizes it again from what it ran, up to three times. The
target""", 1),
    ],
    "acknowledgements": [
        ("""<li>Data used only for comparison inside the project, such as Arlington's comfort map, is not listed
because it is not shown or used for routing.</li>""",
         """<li>Data we only compare against or cite is not listed, because none of it is copied in or published. Arlington's
Bike Comfort Index is cited, not credited: where the owner's review rates an Arlington street differently, the road
panel's Why note says what the index calls it and why ours differs.</li>""", 1),
    ],
    "stress": [
        ("""    <p>Arlington's and Alexandria's maps are used for comparison only. Alexandria's recorded speed""",
         """    <p>Arlington's Bike Comfort Index is cited, not copied: where the owner's review rates an Arlington street
    differently, the road panel's Why note says what the index calls it and why ours differs, such as "Arlington's
    Bike Comfort Index calls this street Most Comfortable; we rate it 1.5: one lane each way, under 1,000 cars a
    day." Alexandria's map is used for comparison only. Alexandria's recorded speed""", 1),
        ("<td>Arlington's and Fairfax's maps for comparison only</td>",
         "<td>Arlington's Bike Comfort Index cited in the owner's review notes; Fairfax's map for comparison only</td>", 1),
        ("""    further, so your route and the calm streets beside it stand out.</p>""",
         """    further, so your route and the calm streets beside it stand out. A busy road whose bike path or protected
    track is mapped as a line of its own beside it, such as 15th Street NW beside its cycle track, is not drawn until
    zoom 15 and is faint from there on, so the bike way is the main line. A road only tagged as having one, with none
    mapped beside it, is drawn as usual.</p>""", 1),
    ],
    "assistants": [
        ("Plans through 2 to 25 points (places, station names or coordinates) on any ride type and setting, as a loop if asked.",
         "Plans through 2 to 25 points (places, station names or coordinates; on Walk and the transit ride types a start, up to 3 stops and an end, with no via points, and on Bikeshare and Rebalance Ride a start and an end) on any ride type and setting, as a loop if asked (except on Bikeshare, Rebalance Ride, Mass Ride, Walk and the transit ride types).", 1),
    ],
    "routing": [
        ("""Where the path you turn onto starts on the far side of a road you go straight across just before, the
cue says the crossing first""", """Where you turn just past a busy road crossed straight over on a path, whatever the way turned onto, the
cue says the crossing first""", 1),
        ("""directions also name the crossing's control, such as "at a signal".""",
         """directions also name the crossing's control, such as "at a signal". A busy road a path crosses straight over with
no turn is said once at <strong>Full</strong>, about 10 seconds ahead: "In 150 feet, cross Layhill Road.", with a cross
arrow on the card within about 330 ft [100 m]; where another cue within 100 ft [30 m] names that road, that cue says it
instead. Along a trail, a turn of more than 45 degrees within about 115 ft [35 m] of a busy road it crosses is said
even where there is no other way to take, and a turn spread over two path junctions under 50 ft [15 m] apart, adding
up to more than 60 degrees, is said as one.""", 1),
    ],
    "accessibility": [
        ("""(<a href="/about/using.html#ride">Ride</a>).</li>
<li><strong>Where am I?</strong>""", """(<a href="/about/using.html#ride">Ride</a>).</li>
<li><strong>Graphs of the road ahead</strong> (More, during a ride) are pictures a screen reader skips. Each bubble
says its graph's name and whether it is on, and a screen reader hears each graph's heading and one sentence instead,
such as how much the next 2 mi [3.2 km] climbs and its steepest grade. A graph with no room on the screen, as can
happen with Large text, is still in that sentence, and the app says which ones it could not draw.</li>
<li><strong>Where am I?</strong>""", 1),
    ],
}
# v0.19.1 (patch cut from release/v0.20.0): Ride settings open as a popup over the map (#932, RideMode's settings dialog).
_V191 = {
    "using": [
        ("""The <strong>Settings</strong> gear opens the ride's settings under the top row: who says the cues and how
much, and <strong>Turn the map to my heading</strong>. Until GPS knows which way you are going, which needs you moving, the map turns to
the way the phone faces, from its compass; on an iPhone, Start ride or Roam asks for motion and orientation
access first. Pressing More again closes the column and the settings. Escape
in the settings closes just them; Escape on the column closes both. Opening Detour, a dock list or 311 closes them too.""",
         """The <strong>Settings</strong> gear opens <strong>Ride settings</strong> as a popup over the map:
<strong>Colors</strong>, <strong>High contrast</strong> and <strong>Units</strong>, the same as in Settings, Display;
<strong>Say cues with</strong> and <strong>How much to say</strong> (what each level says is behind its (i)); the
safety line, About Ride mode and <strong>Done</strong>. Each change shows at once. A new Units choice does not reload
the page in a ride: the ride carries on, and the screen, the cue list and the voice switch to the new units straight
away. The rest of the app follows with one reload when you press Done on the ride summary. Done, Escape, the back
gesture, a tap on the map around the popup or leaving the screen alone closes it, and the focus goes back to the gear;
while it is open, cues are still said to a screen reader. Pressing More again, or Escape, closes the column. Opening
Detour, a dock list or 311 closes it too. The round <strong>compass</strong> at the map's top left, under the turn
card, turns with the map, and a press switches between north up and the map turning to your heading, the default, kept
on this device. Until GPS knows which way you are going, which needs you moving, the map turns to the way the phone
faces, from its compass; on an iPhone, Start ride or Roam asks for motion and orientation access first.""", 1),
        ("""are signed in; changing it reloads the app, as Language does.</li>""",
         """are signed in; changing it reloads the app, as Language does. In a ride's settings it switches at once
instead and the ride carries on; the reload waits until you press Done on the ride summary.</li>""", 1),
    ],
    "accessibility": [
        ("""<tr><th scope="row">High contrast</th><td>Settings, Display, under Accessibility mode</td>""",
         """<tr><th scope="row">High contrast</th><td>Settings, Display, under Accessibility mode; More, then the Settings gear, during a ride</td>""", 1),
        ("""<tr><th scope="row">Units</th><td>Settings, Display</td>""",
         """<tr><th scope="row">Units</th><td>Settings, Display; More, then the Settings gear, during a ride</td>""", 1),
        ("""Miles and feet unless you choose. Changing it reloads the page.</td>""",
         """Miles and feet unless you choose. Changing it reloads the page, except during a ride: there it changes at once
and the ride carries on, and the page reloads when you press Done on the ride summary.</td>""", 1),
        ("""<tr><th scope="row">Colors</th><td>Settings, Display</td>""",
         """<tr><th scope="row">Colors</th><td>Settings, Display; More, then the Settings gear, during a ride</td>""", 1),
        ("""My screen reader, App voice, Both, or Neither (on screen only).""",
         """My screen reader, App voice, Screen reader + voice, or Neither (on screen only).""", 1),
        ("""<tr><th scope="row">Turn the map to my heading</th><td>More, then the Settings gear, during a ride</td><td>The map turns with you during a ride, from the phone's compass until GPS gives a heading. On unless you turn it off.</td>""",
         """<tr><th scope="row">North up</th><td>The compass button at the map's top left, during a ride or Roam</td><td>Pressed, the map keeps north up. Not pressed, the map turns with you, from the phone's compass until GPS gives a heading. Not pressed unless you press it.</td>""", 1),
        ("""voice</strong>, <strong>Both</strong>, or <strong>Neither (on screen only)</strong>.""",
         """voice</strong>, <strong>Screen reader + voice</strong>, or <strong>Neither (on screen only)</strong>.""", 1),
        ("""<li><strong>Turn the map to my heading</strong>, in More, then the Settings gear, during a ride, turns the map with you; turn it off
to keep north up.""",
         """<li>The <strong>compass</strong> button at the map's top left, during a ride or Roam, turns with the map and
switches north up on and off; a screen reader hears it as "North up" and whether it is pressed. With it not pressed,
the default, the map turns with you.""", 1),
    ],
}
# v0.19.1: the trip goes on at the station; Bikeshare + transit's walking option starts (#937).
_V191.setdefault("using", []).extend([
    ("""a while, underground, it follows the timetable and says so. On Walk the button reads Start walk, and on Run, Start run.""",
     """a while, underground, it follows the timetable and says so. On Walk the button reads Start walk, and on Run, Start run.
A Bikeshare + transit option that takes no bike (a walk, the train, a walk) is followed as Walk + transit is, and its
button reads Start walk too. Reaching the station does not end the ride: the train, and any walk, are followed next,
and once you are off the train the ride after it starts by itself (<strong>Ride the rest</strong> is pressed for you;
its button stays, for another try if the app could not plan it). A ride between two trains, such as Metro, a ride and
then MARC, follows the second train too.""", 1),
    ("""turn card reads "Arrived:" and the place, and End ride becomes a filled <strong>Done</strong>.""",
     """turn card reads "Arrived:" and the place, and End ride becomes a filled <strong>Done</strong>. At a station
with a train still to follow, End ride stays a slide until the whole trip is done, or until the ride after the
train cannot be planned, and no bike rack is offered there.""", 1),
])
# v0.19.1: the boarding card (#941).
_V191["using"].append(
    ("""<li><strong>Waiting for a train or bus</strong>, the ride shows where the next one is and when it is
due.""",
     """<li><strong>Waiting for a train or bus</strong>, the turn card becomes a short boarding card. First come the
trains or buses that will do, one row per end station, each line as a badge in its own color (Metro's lines and
MARC's Penn Line) before the station's name: Orange and Silver badges, then New Carrollton, on one row, and Blue
and Silver, then Downtown Largo, on the next. Below them are the
rows <strong>Get off</strong> (your stop), <strong>Next train</strong> or <strong>Next bus</strong> (its time and
the minutes to it, such as "6:27 pm, in 12 min", or how often it runs, such as "every 5 min") and <strong>After
that</strong> (the one after, in case you miss it). On a bus that takes the bike, a <strong>Bike</strong> row reads
"Front rack", and after a share bike the card first says where to dock it. A screen reader hears each line's full
name and "toward" before its end station. The ride also shows where the next one is and when it is
due.""", 1))
# v0.20.0: quiet route numbers; long-trail names from their own tile layer, over the base map's labels (#951).
_V200 = {
    "accessibility": [
        ("""2.5 mi [4 km] long (5 mi [8 km] if unpaved). Close in, every path's name is purple too.""",
         """2.5 mi [4 km] long (5 mi [8 km] if unpaved). A major trail's name is placed over the base map's own
labels: street names, route numbers, parks and neighborhoods give way to it, while station names, the route
and its stops stay on top. It can bend with a creek trail's curves. Close in, every path's name is purple too.""", 1),
        ("""US and state route numbers show as the base map has them.</li>""",
         """US and state route numbers show in their shields in a quiet grey, quieter than the street names but still
easy to read: 7.6:1 on the light map's white shields and 8.3:1 on the dark map's black ones.</li>""", 1),
    ],
    "architecture": [
        ("""made by PostGIS<sup class="cite"><a href="#ref-6" aria-label="source 6">[6]</a></sup> and cached.</figcaption>""",
         """made by PostGIS<sup class="cite"><a href="#ref-6" aria-label="source 6">[6]</a></sup> and cached. Each
stress tile also holds a second layer of the long trails' names, one joined and smoothed line per name, so a name
has room to fit along it.</figcaption>""", 1),
    ],
}
# v0.20.0: in a tunnel the whole page turns dark, not just the map (#957).
_V200["accessibility"].append(
    ("""During a ride or Roam the map is also dark
from sunset to sunrise and in a tunnel, whichever you choose.""",
     """During a ride or Roam the map is also dark
from sunset to sunrise, whichever you choose, and in a tunnel the whole screen turns dark, panels included, then goes
back to your Colors choice once you are out.""", 1))
# v0.20.0: the stress ribbon (#956, #960); racks from zoom 17; Ride the rest waits for a fix (#950). Review 2026-11-04.
_V200.setdefault("using", [])
_V200["accessibility"].append(
    ("""such as how much the next 2 mi [3.2 km] climbs and its steepest grade. A graph with no room on the screen, as can
happen with Large text, is still in that sentence, and the app says which ones it could not draw.</li>""",
     """such as how much the next 2 mi [3.2 km] climbs and its steepest grade. Stress is a ribbon with each stretch's
level written on it, so color is never the only cue, and its sentence says the main level and the worst ahead
("Mostly LTS 2, up to LTS 3 in 0.4 miles."), then the next two trails or bike lanes ("Trail in 0.2 miles, for 1.1
miles."). A graph with no room on the screen, as can happen with Large text, is still in that sentence, and the app
says which ones it could not draw.</li>""", 1))
_V200.setdefault("mass-ride", []).append(
    ("""beside the Stress and Elevation graphs""", """beside the stress ribbon and the Elevation graph""", 1))
# v0.20.0: first fix placed by direction of travel; riding backwards is off route; a leader's link ends with the ride (#964).
_V200.setdefault("routing", []).append(
    ("""accurate than 160 ft [50 m] are not used for cues.</li>""",
     """accurate than 160 ft [50 m] are not used for cues. Riding back along the route about 650 ft [200 m] behind
the farthest point you reached is off route too, said once, so the app plans again; three readings in a row going
forward along the route put you back on it.</li>
<li><strong>Starting part way along.</strong> A ride started away from its start (Resume, Undo after End ride, or Start
pressed part way along) on a route that passes the same spot twice, such as an out-and-back, waits quietly until it
knows which way you are going: your heading once you ride at 4.5 mph [2 m/s] or more, or the way you have moved
once you have gone 65 ft [20 m]. A loop started on its last street, riding toward the start, waits until the start. A
ride that starts within 330 ft [100 m] of its end arrives only after you ride on.</li>""", 1))
# v0.20.0 (#967): idle close spares a focused dialog; closures on foot; no assumed Rock Creek 2026-27 deer season.
_V200["accessibility"].append(
    ("""<li>During a ride or Roam, map cards, the road info and the side menus close after 30 seconds with no touch, wheel
or key, and the map goes back to you. In accessibility mode nothing closes on its own, since a screen reader's
reading touches nothing. A menu""",
     """<li>During a ride or Roam, map cards, the road info and the side menus close after 30 seconds with no touch, wheel,
key or focus move, and the map goes back to you. In accessibility mode nothing closes on its own, since a screen
reader's reading touches nothing. A dialog with the focus in it, such as Ride settings or the join sheet, stays
open (the group's "Show me as a dot?" question still closes, as its No). A menu""", 1))
_V200["routing"] += [
    ("""and a new plan opts back in. A road that only crosses a dirt trail does not count.</li>""",
     """and a new plan opts back in. A road that only crosses a dirt trail does not count.</li>
<li><strong>On foot</strong> (Run, Walk and Walk + transit), a route goes round the roads you marked closed and only
those closures whose source says the way is closed to people on foot too, such as a work zone whose sidewalk is
closed. A closure to traffic whose source says nothing of people on foot is a warning on the route instead ("closed
to traffic; the source does not say whether people on foot can pass"), and one that keeps a walkway open is left
out. Where there is no way round, the route goes through, with each closure warned of. DDOT permits and deer notices
are never routed round, as for a ride.</li>""", 1),
    ("""Beach Drive may be closed to bikes from 6:45 pm to 4 am, November 10 to March 31<sup class="cite"><a href="#ref-31" aria-label="source 31">[31]</a></sup>; the
2026-27 dates are taken to be the same and said as expected until the Park Service posts them.""",
     """Beach Drive were closed to bikes from 6:45 pm to 4 am, November 10, 2025 to March 31, 2026<sup class="cite"><a href="#ref-31" aria-label="source 31">[31]</a></sup>.
The Park Service has posted no 2026-27 dates, and a deer notice says a road may close, not that it will, so no
Rock Creek notice is given this winter; a season the Park Service posts later will be added.""", 1),
]
# v0.20.0: Reach rings in Plan > Find, and the reach and compare_places tools (#961, #962).
_V200["using"] += [
    ("""button is a filled <strong>Ride here</strong>, then <strong>Show on map</strong>, which opens the place's card.</li>""",
     """button is a filled <strong>Ride here</strong>, then <strong>Show on map</strong>, which opens the place's card.</li>
<li><strong>Reach</strong>, the last of Plan's Find buttons, draws rings on the map of where you can get to in 15, 30,
45 and 60 minutes from the plan's points, by the plan's ride type and Ride settings (Walk and Run on foot; the
transit ride types have no rings yet). Choose <strong>From the point</strong> or <strong>To the point</strong>, and
which rings to draw; at least one stays on. With up to five points, <strong>Any of them</strong> shows where at least
one point reaches, <strong>All of them</strong> where every one does, such as a place to meet, and <strong>Side by
side</strong> a set for each. On a bike ride type that can go calmer, <strong>Calm streets</strong> adds the same
minutes at Low-stress as dashed rings, so the gap shows what busy roads add. <strong>Ring by ring</strong> lists each
ring's area and the Metro stations, bike racks, places to eat and places to see inside it, and <strong>Share these
rings</strong> copies a link that opens Plan on the same rings, with a note when a point is your Home. The rings are
not stored or logged.</li>""", 1),
]
_V200.setdefault("assistants", []).extend([
    ("""fourteen tools, and instance admins get one more on the web""",
     """sixteen tools, and instance admins get one more on the web""", 1),
    ("""<tr><th scope="row"><code>revise_route</code></th>""",
     """<tr><th scope="row"><code>reach</code></th><td>Says where you can get to in 15, 30, 45 and 60 minutes (or other
minutes, 5 to 60) from or to one to five places, by a bike ride type, Walk or Run: each ring's area and the Metro
stations, bike racks, places to eat and places to see inside, by default the same at Low-stress too, and a link that
opens the rings in Plan's Reach. Several places combine as any, all (somewhere every one reaches, such as a place to
meet) or each. The transit ride types have no rings yet.</td></tr>
<tr><th scope="row"><code>compare_places</code></th><td>Compares 2 to 6 places to start from, such as a hotel or an
office, against 1 to 3 places you ride to, each with an optional limit in minutes: riding minutes and miles to each,
at your traffic setting and at Low-stress, and whether each limit is met, best first, each with a link to its
rings. The times are the router's, not full routes; plan_route plans the one you choose. Bike ride types
only.</td></tr>
<tr><th scope="row"><code>revise_route</code></th>""", 1),
])
# v0.20.0: Baltimore City DOT's bike racks in Go's rack data (#953).
_V200.setdefault("acknowledgements", []).append(
    ("""<td>Bike facilities in Baltimore</td>""",
     """<td>Bike facilities in Baltimore; the Baltimore City Department of Transportation's bike racks (installed
racks, scooter corrals with bike racks and its 2021 inventory of public racks)</td>""", 1))
_V200.setdefault("using", []).extend([
    ("""In DC the racks are DDOT's public bike racks, with
OpenStreetMap's where DDOT lists none; elsewhere they are OpenStreetMap's.""",
     """In DC the racks are DDOT's public bike racks, and in
Baltimore the Baltimore City Department of Transportation's (its installed racks, scooter corrals with bike racks and
its 2021 inventory of public racks), with OpenStreetMap's where the city lists none; elsewhere they are
OpenStreetMap's. OpenStreetMap's bike lockers and bike rooms are kept everywhere, even beside a city's rack.""", 1),
])
_V200["using"] += [
    ("""While you are on the route, the graphs that are on stack at the top of the bottom panel on
one distance axis, with a strip marking turns and busy junctions; on a shared ride they reach back to the last rider,
each rider a dot.""",
     """While you are on the route, the graphs that are on stack at the top of the bottom panel on
one distance axis, with a strip marking turns and busy junctions; on a shared ride they reach back to the last rider,
each rider a dot. Stress is not a graph but a thin ribbon under the turns, in the map's stress colors with each
stretch's level written on it and half steps dashed as on the map, so it fits beside Elevation. Along its top and
bottom edges run the map's rails: solid purple for a trail, posts for a protected bike lane and dots for a painted
one (a painted lane on an LTS 4 road is left off, as on the map).""", 1),
    ("""names the rest, or, with no room for that line either, the app says "No room on this screen for: Elevation." once.""",
     """names the rest, or, with no room for that line either, the app says "No room on this screen for: Elevation." once.
With no room for a graph beside the ribbon, the ribbon is drawn alone, and with no room even for that it is said
instead.""", 1),
    ("""from zoom 15 (a few blocks across). In DC the racks""",
     """from zoom 17 (a couple of blocks across); the three racks Go pins near an end you picked show at any zoom.
In DC the racks""", 1),
    ("""and once you are off the train the ride after it starts by itself (<strong>Ride the rest</strong> is pressed for you;
its button stays, for another try if the app could not plan it).""",
     """and once you are off the train the ride after it starts by itself (<strong>Ride the rest</strong> is pressed for you;
its button stays, for another try if the app could not plan it). It waits for a fresh GPS fix at your stop or past it,
never the timetable alone, so after an underground station it starts once GPS is back; with no fix after 20 seconds
it says once to press Ride the rest.""", 1),
    ("""<strong>Share ride</strong> makes you the leader too; sharing the same route again, without
leaving the page, keeps you the leader of both links.</li>""",
     """<strong>Share ride</strong> makes you the leader too; sharing the same route again, without
leaving the page, keeps you the leader of both links. A ride you lead ends when your ride ends: the next ride on the
same route shares nothing until you press Share ride or Broadcast again, which makes a new link. Undo after End ride
keeps leading the same ride.</li>""", 1),
]
# v0.20.0 docs-consistency review: #967 (weekend dirt-trail stops, Avoid gravel links, focus and idle close),
# BCDOT racks credited apart, #964 backups, #959 crosswalk corners.
for _page in ("trails", "stress"):
    _V200.setdefault(_page, []).append(
        (""" on, or yet on weekend rides.</p>""", """ on.</p>""", 1))
_V200.setdefault("ride-types", []).append(
    ("""an older link with that box ticked on Default, Fast, Trailmaxxing, Novice and Nervous, Gravel or Mountain Goat
opens as Road Bike.</p>""",
     """an older link with that box ticked on Default, Fast, Gravel or Mountain Goat
opens as Road Bike. On Novice and Nervous or Trailmaxxing it keeps its own ride type and drops the box.</p>""", 1))
_V200["using"] += [
    ("""a tap on the map around the popup or leaving the screen alone closes it""",
     """or a tap on the map around the popup closes it (being left alone does not)""", 1),
    ("""30 seconds
with no touch, wheel or key and nothing open puts it back on you""",
     """30 seconds
with no touch, wheel, key or focus move and nothing open puts it back on you""", 1),
    ("""a stop's name, the group's question, Resume your ride?). In
accessibility mode nothing closes on its own.""",
     """a stop's name, Resume your ride?), and a dialog with the focus in it, such as Ride settings or the join sheet.
The group's "Show me as a dot?" question still closes, as its No. In
accessibility mode nothing closes on its own.""", 1),
    ("""Load route's <strong>Snap to roads</strong> and <strong>Exactly as drawn</strong> are the same choice, made before the file opens.</li>""",
     """Load route's <strong>Snap to roads</strong> and <strong>Exactly as drawn</strong> are the same choice, made before the file opens.
Except with Follow the file exactly, which keeps them, a file that goes round a street corner on its crosswalks is
put back on the road at that corner, so a plain corner is not drawn as a road crossing.</li>""", 1),
]
_V200["acknowledgements"].append(
    ("""<tr><th scope="row"><a href="https://data.baltimorecity.gov/">Open Baltimore</a></th><td>Bike facilities in Baltimore; the Baltimore City Department of Transportation's bike racks (installed
racks, scooter corrals with bike racks and its 2021 inventory of public racks)</td><td>Open under City Code</td></tr>""",
     """<tr><th scope="row"><a href="https://data.baltimorecity.gov/">Open Baltimore</a></th><td>Bike facilities in Baltimore</td><td>Open under City Code</td></tr>
<tr><th scope="row"><a href="https://www.baltimorecity.gov/transportation/our-work/bike-baltimore/bike-and-scooter-parking">Baltimore City Department of Transportation</a></th><td>Bike racks in Baltimore (installed
racks, scooter corrals with bike racks and its 2021 inventory of public racks)</td><td>Public domain (Baltimore City Code)</td></tr>""", 1))
_V200.setdefault("architecture", []).append(
    ("""so the server can write a backup but never read
one.</li>""",
     """so the server can write a backup but never read
one. A copy of each encrypted backup is also kept on the owner's computer, the newest seven, as on the server. The
copies taken just before RouteMaker is updated are not encrypted; they stay on the server for at most 6.5 days.</li>""", 1))

# v0.21.0: transit in a ride (#976, #978, #979, #980), idle close and focus (#980), Detour's Go round (owner
# 2026-11-05), Reach on Bikeshare and Mountain Bike (#980), the 2026-11-05 review's docs findings.
_V210 = {}
_V210["using"] = [
    ("""Roam, Ride the rest, a Roam detour and
Bikeshare, transit, Walk or Run trips, or a ride with a walk to its start or from its end, cannot be resumed yet.</li>""",
     """Roam and a Roam detour cannot be resumed.
Ride the rest and Bikeshare, transit, Walk and Run trips resume whole, walks to the start or from the end included:
on a train or the walk after it, the trip carries on from there.</li>""", 1),
    ("""then "Get off here". With no location for
a while, underground, it follows the timetable and says so.""",
     """then "Get off here". It also shows how many stops are left, the minutes to yours and each stop's clock time,
counted from the stop where the app first sees you on board, and, with more of the trip after the train or bus,
"Trip ends about 10:32 PM". The map draws the train or bus in its line's color (a Metro line's or MARC's Penn Line's
own, otherwise the map's transit color), along the line's track where the timetable has one and straight from stop to
stop otherwise, as for a bus, with a dot at each stop ahead and a larger filled one at yours. While you wait for it or
ride it, no "GPS is weak" notes are given. With no location for
a while, underground, it follows the timetable and says so.""", 1),
    ("""reach them: "1.2 miles to stop 2, arriving about 6:42 AM."
""",
     """reach them: "1.2 miles to stop 2, arriving about 6:42 AM." Waiting for a train or bus, it says the line and the stop
to get off; on board, also the stops and time left ("3 stops left, about 6 minutes, arriving about 10:24 PM"). It
never says you have arrived there.
""", 1),
    ("""and a dialog with the focus in it, such as Ride settings or the join sheet.
The group's""",
     """a dialog with the focus in it, such as Ride settings or the join sheet, and a map card or side menu holding a
keyboard's or screen reader's focus (one a finger tapped still closes). The group's""", 1),
    ("""<strong>Detour</strong> has four buttons, <strong>Water</strong>, <strong>Restroom</strong>, <strong>Eat</strong> and
<strong>Repair</strong> (repair stands and bike shops), each listing the three nearest by bike, and a
<strong>Search</strong> box for anything else.""",
     """<strong>Detour</strong> has four buttons, <strong>Water</strong>, <strong>Restroom</strong>, <strong>Eat</strong> and
<strong>Repair</strong> (repair stands and bike shops), each listing the three nearest by bike, and a
<strong>Search</strong> box for anything else. Below them, <strong>Go round: road closed ahead</strong> does what Go
round does, for when you pressed Detour at a closure's sign.""", 1),
    ("""by the plan's ride type and Ride settings (Walk and Run on foot; the
transit ride types have no rings yet).""",
     """by the plan's ride type and Ride settings (Walk and Run on foot; Bikeshare on the share bike, the classic at 8 mph
[13 km/h] or the e-bike where you chose it; the transit ride types have no rings yet). At Calm and Calmest the rings
are drawn at Low-stress, since they show where low-stress ways reach in the time, not a calm route's long detours.
Mountain Bike's rings take trails of every level, and say so; a plan keeps to yours. A point off the ride type's map
is left out, with a note.""", 1),
    ("""side</strong> a set for each.""", """side</strong> a set for each, named as its marker is (Start, Stop 1, End).""", 1),
    ("""<strong>Calm streets</strong> adds the same
minutes at Low-stress as dashed rings""",
     """<strong>Low-stress streets</strong> adds the same
minutes on Low-stress streets only as dashed rings""", 1),
]
_V210["using"].append(
    ("""old one, gets a new one when opened, so it starts a ride of its own.""",
     """old one, gets a new one when opened, so it starts a ride of its own. Each Group or Mass Ride plan has its own
secret. When you change a plan after its link went out, or its link went out more than 12 hours ago, copying or
sharing it again, Broadcast or Start ride first asks "Same ride or a new one?": Same ride keeps the link that went
out, so its riders see you on the changed route; New ride makes a new link, and those with the earlier link do not
see the new ride.""", 1))
_V210["using"].append(
    ("""the route line carries the name of each street or path it follows, in Plan, Go and
rides.</p>""",
     """the route line carries the name of each street or path it follows, in Plan, Go and
rides. A white dot marks every mile along it (every kilometer in metric), and every fifth is a larger dot with its
number, counted as the turn list counts; the dots show as you zoom in, the numbered ones sooner.</p>""", 1))
_V210["accessibility"] = [
    ("""Stress is a ribbon with each stretch's
level written on it, so color is never the only cue, and its sentence""",
     """Stress is a ribbon with each stretch's
level written on it where there is room for the number (a very short stretch shows its color alone), and its sentence""", 1),
    ("""and when you should reach them: "1.2 miles
to stop 2, arriving about 6:42 AM"; on a""",
     """and when you should reach them: "1.2 miles
to stop 2, arriving about 6:42 AM". On a train or bus it says the line and the stop to get off, and on board the stops
and time left ("3 stops left, about 6 minutes, arriving about 10:24 PM"); on a""", 1),
    ("""A dialog with the focus in it, such as Ride settings or the join sheet, stays
open (the group's "Show me as a dot?" question still closes, as its No).""",
     """A dialog with the focus in it, such as Ride settings or the join sheet, stays
open, and so does a map card or side menu while it holds a keyboard's or screen reader's focus; one a finger tapped
still closes. The group's "Show me as a dot?" question still closes, as its No.""", 1),
]
_V210["architecture"] = [("""six map variants""", """seven map variants""", 2)]
# The 2026-11-04 Baltimore City review's layers (SOURCES.md, #980).
_V210["acknowledgements"] = [
    ("""<td>Bike facilities in Baltimore</td><td>Open under City Code</td>""",
     """<td>Bike facilities, truck and rush-hour routes, speed humps and planning stress ratings in Baltimore</td><td>Open under City Code</td>""", 1),
]

# The open data download (thread "Offer GIS data downloads in docs", owner 2026-11-05: "offer a link to
# download all of our data in common formats that could be readable by gis"; GitHub Releases; "For anything
# we don't hava license on, just link to it."). `manage.py export_open_data`, routemaker.open_data.
_V210.setdefault("acknowledgements", []).extend([
    ("""<li><a href="#data">Map and road data</a></li>""",
     """<li><a href="#data">Map and road data</a></li>
<li><a href="#download">Download our data</a></li>""", 1),
    ("""</div></details>
<h2 id="live">Live and transit data</h2>""",
     """</div></details>
<h2 id="download">Download our data</h2>
<p>Every road's stress rating and why, the reviewed rating rows, the long trails and bike parking, free for GIS:
<a href="https://github.com/Macrophage87/RouteMaker/releases?q=data-&amp;expanded=true">RouteMaker's data releases</a>
(GeoPackage, CSV and GeoJSON).</p>
<details class="more"><summary>More: Download our data</summary>
<div class="more-body">
<ul>
<li>A new set comes with each map update. The GeoPackage opens in QGIS and ArcGIS Pro; each CSV opens in a spreadsheet
(its first line is the licence, so skip one line); the GeoJSON files suit web maps (every layer but the roads, which
are too large for it). The README in each download explains every field.</li>
<li>Licence: <a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a>, as it is built on OpenStreetMap:
credit the sources and share what you derive from it under the same licence.</li>
<li>Every level is RouteMaker's own, reviewed across the whole map. Each road says how its level was set and
whether each agency that rates it agrees (Maryland's State Highway Administration among them), and its Why note cites
their figures where they differ.</li>
<li>Linked rather than included as data, because we have no licence to pass them on:
<a href="https://www.arcgis.com/home/item.html?id=77010abe7558425997b4fcdab02e2b64">Maryland's state traffic counts</a>,
<a href="https://www.arcgis.com/home/item.html?id=fc3c7b650076475ba9a4b0232f6d8655">Maryland's stress ratings</a> and
<a href="https://www.arcgis.com/home/item.html?id=dc571b56e48a4f4292986c97a119e88a">Maryland's scenic byways</a>, Arlington's
<a href="https://services1.arcgis.com/JrtUzVcH8S2wnzVH/arcgis/rest/services/Bike_Comfort_Index/FeatureServer/0">Bike
Comfort Index</a>, Capital Bikeshare's trip data
(<a href="https://capitalbikeshare.com/data-license-agreement">its licence</a> forbids it), and live closures, which
change by the hour.</li>
<li>Nothing from rides, riders or accounts is in it.</li>
</ul>
</div></details>
<h2 id="live">Live and transit data</h2>""", 1),
])

# v0.21.1: a ride started away from its start goes there first (#994).
_V211 = {"using": [
    ("""<li><strong>Already done?</strong> If the ride finds you""",
     """<li><strong>Away from the start.</strong> When the ride's first good GPS fix (within 165 ft [50 m]) finds you more
than 650 ft [200 m] from the route's start and off the route line, it asks, aloud too: "Not near the start. Go to
the start first, or join the route from here?" <strong>Go to the start</strong> has the focus, and Escape picks it: "Not
near the start: going there first." The start becomes stop 1, named Start, the plan's stops follow as 2, 3 and so on,
and the route after the start is ridden as planned, whether a route you picked, a file followed exactly or a group's
shared line. On the way there, once you are within 650 ft [200 m] of the start, it says "At the start of the ride. Ride
on." and the planned route takes over from where you are, so a big start with many entrances, such as Union Station,
needs no one spot reached. Skip this stop skips the start, and if no way there is found, it says so and the ride goes
on as with Join from here. <strong>Join
from here</strong> rides on as any ride off its line does: it plans a way onto the route ahead, and Already done? asks
about the stops behind. Ride 650 ft [200 m] on without answering and the question closes by itself, going to the start
if you rode toward it and are still away from it and off the line, otherwise joining from where you are. Nothing is asked at the start or
on the line part way along, or on a Bikeshare or transit trip, Walk, a resumed ride, after Undo, on Ride the rest or
on a Roam detour.</li>
<li><strong>Already done?</strong> If the ride finds you""", 1),
]}

# v0.21.2 (patch, also in v0.22.0): Help is one big Using RouteMaker button (#1006).
_V212 = {"using": [
    ("""opens two lines, "Where to? Search or tap a chip, then Start ride." and "Line colors: green calm → red busy."
(on a phone; a computer says to click the map, and adds a line on accessibility mode), then links to these pages, the map's credits and the app's version.""",
     """opens one big <strong>Using RouteMaker</strong> button to this page, whose menu leads to the other guides, then
the app's version and the map's credits; a screen reader also hears where accessibility mode is.""", 1),
]}

# v0.22.0: short of room even for pills, Text then Share live move into More (#1015, Stephen 2026-11-07).
_V220 = {"acknowledgements": [
    # FCPA park alerts (Cross County Trail closures), read by hand.
    ("""<td>Closures for Purple Line construction, read by hand from its updates and notices</td><td>Public notices</td></tr>""",
     """<td>Closures for Purple Line construction, read by hand from its updates and notices</td><td>Public notices</td></tr>
<tr><th scope="row"><a href="https://www.fairfaxcounty.gov/parks/park-alerts">Fairfax County Park Authority park alerts</a></th><td>Trail and bridge closures in Fairfax County's parks, read by hand from its alerts</td><td>Public notices</td></tr>""", 1),
], "architecture": [
    ("""<td>Closures for Purple Line construction</td></tr>""",
     """<td>Closures for Purple Line construction</td></tr>
<tr><th scope="row">Fairfax County Park Authority park alerts</th><td>By hand: a reviewer reads each alert, the owner confirms it, and its closures ship in the next release</td><td>Trail and bridge closures in Fairfax County's parks</td></tr>""", 1),
], "how-it-works": [
    ("""Purple Line construction updates, Maryland's""",
     """Purple Line construction updates, Fairfax County Park Authority park alerts, Maryland's""", 1),
], "trails": [
    # #1025: a route's mountain-bike trails drawn on its line and the ride's ribbon.
    ("""<p>In Mountain Bike, trails up to your hardest level are drawn as lines to ride. Harder ones keep
their level's look.</p>""",
     """<p>In Mountain Bike, trails up to your hardest level are drawn as lines to ride. Harder ones keep
their level's look.</p>
<p>On any ride type, where a route follows a mountain-bike trail its line takes the trail's map color (green, blue,
black or red, and brown for an unrated trail), with brown stones along both edges, in Plan and in Ride. The ride's
stress ribbon does the same. An Avoid stretch keeps its magenta.</p>""", 1),
], "assistants": [
    # #1030: the assistant sends a draft's photos itself through an upload link.
    ("""caption and the section it goes under, but cannot send the pictures. Each described photo waits on the
draft's page, under <strong>For admins</strong>, <strong>Photos</strong>, for an admin to add its
file.""",
     """caption and the section it goes under, and gets an upload link for each, where it can send the photo itself
as a JPEG (at most 2048 px a side and 900 KB), once, within 24 hours and only while the post is a draft, with the
spot it was taken when the file has none. A described photo it does not send waits on the draft's page, under
<strong>For admins</strong>, <strong>Photos</strong>, for an admin to add its file.""", 1),
    # #1023: Rebalance Ride takes the start alone.
    ("Plans through 2 to 25 points (places, station names or coordinates; on Walk and the transit ride types a start, up to 3 stops and an end, with no via points, and on Bikeshare and Rebalance Ride a start and an end)",
     "Plans through 2 to 25 points (places, station names or coordinates; on Rebalance Ride one, the start alone, from which it finds the crowded dock and one that needs bikes; on Walk and the transit ride types a start, up to 3 stops and an end, with no via points, and on Bikeshare a start and an end)", 1),
    # #1021: tags, Archive and a full account; organize_route; older grants reconnect.
    ("""<li>For riders, the connection on the web can add routes to My routes and read them when you ask, but never change or delete them.""",
     """<li>For riders, the connection on the web can add routes to My routes, read them, and tag, archive or restore them when you ask, but never rename them or delete one of its own accord.""", 1),
    ("""<p>The assistant has sixteen tools, and instance admins get one more on the web. Only <code>save_route</code> adds to My routes, and only when you ask it to save;""",
     """<p>The assistant has seventeen tools, and instance admins get one more on the web. Only <code>save_route</code> adds to My routes and only <code>organize_route</code> tags, archives or restores a saved route, each only when you ask;""", 1),
    ("""lists your saved routes, or opens one by name ("my commute") as a draft to read or revise. It never changes My routes.""",
     """lists your saved routes with their tags (narrowed by a tag or by words in the name or tags, or the archived ones instead), or opens one by name ("my commute") as a draft to read or revise; opening one counts as opening it in the app. It never changes My routes.""", 1),
    ("""<td>On the web, saves a draft to My routes; on your own computer, writes it as a GPX file. Only when you say so.</td></tr>""",
     """<td>On the web, saves a draft to My routes, with tags if you give them, and, when it replaces a saved route you name, archives that one once the new one is saved; on your own computer, writes it as a GPX file. Only when you say so. When your account is full, the save deletes the route archived longest and the assistant tells you which; with none archived, it offers to archive the route you have gone longest without opening, and deletes nothing itself.</td></tr>
<tr><th scope="row"><code>organize_route</code></th><td>Through the connector on the web: tags, archives or restores one of your saved routes. It never renames or deletes one. Only when you say so.</td></tr>""", 1),
    ("""<p>For riders, the connection on the web can add routes to My routes and read them, but never change
or delete them. It can plan routes, add the ones you ask it to save, and read your saved routes when you
ask it to plan from one; it cannot change anything else.""",
     """<p>For riders, the connection on the web can add routes to My routes, read them, and tag, archive or
restore them, but never rename them or delete one of its own accord. It can plan routes, add the ones you ask it
to save, read your saved routes when you ask it to plan from one, and tag, archive or restore the ones you name;
it cannot change anything else.""", 1),
    ("""routes cannot read them until you disconnect it and connect again.""",
     """routes cannot read them until you disconnect it and connect again. In the same way, one allowed before
version 0.22.0 cannot tag, archive or replace your routes until you connect it again, and until then a save
to a full account is refused rather than deleting an archived route.""", 1),
    ("""<figcaption>For riders, the connection can add to My routes and read it, but never change it.</figcaption>""",
     """<figcaption>For riders, the connection can add to My routes, read it, and tag or archive routes in it, but never rename or delete one of its own accord.</figcaption>""", 1),
], "ride-types": [
    # #1019: Bikeshare and Rebalance Ride take up to 3 stops; the bike is returned at each.
    ("""<p>Walk, Walk + transit and both bike + transit ride types take up to 3 stops between the start and the end, and no
via points.""",
     """<p>Walk, Walk + transit, both bike + transit ride types and Bikeshare take up to 3 stops between the
start and the end, and no via points.""", 1),
    ("""Bikeshare and
Rebalance Ride still take only a start and an end.</p>""",
     """On Bikeshare you
return the bike at each stop. The map and the route are the trip to stop 1; the Bikeshare panel
lists each later trip's steps under <strong>From stop 2</strong> and so on, planned again at that stop with the bikes and
docks free then, and its totals read <strong>To stop 1, not counting breaks</strong> and <strong>Whole trip, not counting
breaks</strong>. A later trip that can't be planned now is noted, to be planned at its stop. With stops there are no
pick-up and drop-off choices and no route options. AI assistants still plan Bikeshare from a start and an end only.
Rebalance Ride takes a start alone (below).</p>""", 1),
    # #1023: Rebalance Ride has no destination; the drop-off is chosen at the pick-up dock.
    ("""<p>Moves a bikeshare bike from a crowded station to one that needs bikes. Rides like this can earn
reward points (Bike Angels in the Capital Bikeshare app); the points show there, not in RouteMaker.</p>""",
     """<p>Moves a bikeshare bike from a crowded station to one that needs bikes. Rides like this can earn
reward points (Bike Angels in the Capital Bikeshare app); the points show there, not in RouteMaker.</p>
<p>It takes a start only, with no destination, stops or route options. The plan walks to the crowded dock (at least
three quarters full) with the quickest walk among the 3 nearest, which are its 3 pick-up options, and the station list
shows pick-up stations only. Its end is a guess: as you reach the dock, Ride holds and asks <strong>Where to dock?</strong>,
with up to 3 docks that need bikes (at most a quarter full) from the live counts, nearest first. The ride goes to the one
you pick and ends by itself there. With no list (no signal, or none needing bikes), <strong>Try again</strong> or ride to
the plan's own dock. The end screen shows <strong>Today's Rebalance Rides</strong>: trips, walking, riding and total time
since midnight, kept on this device only. <strong>Do another trip</strong> plans the next from where you are, and
<strong>Finish session</strong> ends.</p>""", 1),
], "routing": [
    ("""Spring, Ramsey Avenue to Georgia Avenue.</li>""",
     """Spring, Ramsey Avenue to Georgia Avenue.</li>
<li><strong>Fairfax County Park Authority park alerts</strong><sup class="cite"><a href="#ref-37" aria-label="source 37">[37]</a></sup>: the Park
Authority posts its trail and bridge closures, such as those on the Cross County Trail, only as words on its park
alerts page. A RouteMaker reviewer reads them and the owner confirms each one; what it closes is routed around for
whole days, from its first day to its last, then drops out by itself.</li>""", 1),
    ("""<a href="https://open-meteo.com/en/docs">open-meteo.com/en/docs</a></li>""",
     """<a href="https://open-meteo.com/en/docs">open-meteo.com/en/docs</a></li>
  <li id="ref-37">Fairfax County Park Authority, Park Alerts. <a href="https://www.fairfaxcounty.gov/parks/park-alerts">fairfaxcounty.gov/parks/park-alerts</a></li>""", 1),
    ("""<li><strong>On the map</strong>, from zoom 11, the closures""",
     """<li><strong>On the map</strong>, from zoom 12, the closures""", 1),
], "accessibility": [
    ("""Stress is a ribbon with each stretch's
level written on it where there is room for the number (a very short stretch shows its color alone), and its sentence""",
     """Stress is a thin ribbon in the stress colors,
with no numbers, and its sentence""", 1),
    ("""then the next two trails or bike lanes ("Trail in 0.2 miles, for 1.1
miles.").""",
     """then the next two trails or bike lanes ("Trail in 0.2 miles, for 1.1
miles."), naming a mountain-bike trail by its level ("Blue trail (level 2) in 0.3 miles"), where the
ribbon shows the trail's color.""", 1),
    # #1016: US and state route shields from zoom 13; an interstate's still at 14.
    ("""Interstate names and route shields wait for zoom 14, where every road is drawn at full strength;
US and state route numbers show in their shields in a quiet grey,""",
     """Interstate names and shields wait for zoom 14, where every road is drawn at full strength;
US and state route numbers show from zoom 13, in their shields in a quiet grey,""", 1),
], "using": [
    # #1030: photos keep where they were taken (not in the author's Home circle); signed-out draft links offer Sign in.
    ("""Only the site's admins write them. A link to a post""",
     """Only the site's admins write them, and a draft's link shows only to admins who are signed in: signed out, it
says there is no post there and offers <strong>Sign in</strong>. A link to a post""", 1),
    ("""again as a JPEG, so its location, date and camera details don't go with it; the site removes anything
that's left.""",
     """again as a JPEG, so its date and camera details don't go with it; the site removes anything that's left.
Where it was taken is kept: the caption gets a <strong>Where it was taken</strong> link to that spot on the map, and
the photo's file carries it too, except inside the author's or the sender's Home circle, where the spot is dropped and the photo
stays. An AI assistant can also send a draft's photos itself.""", 1),
    # #1025: thin ribbon without numbers, mountain-bike trails on it, slim graphs, turns on the ribbon; quiet Resume.
    ("""in the map's stress colors with each
stretch's level written on it and half steps dashed as on the map, so it fits beside Elevation.""",
     """in the map's stress colors, with no
numbers and half steps dashed as on the map, so it fits beside Elevation. On a mountain-bike trail it takes the trail's
map color (green, blue, black or red, and brown unrated) with brown stones along both edges. An Avoid stretch keeps its
magenta, and a stretch above LTS 3 shorter than 0.1 mi [160 m] is drawn the ribbon's full height, over the lane and
trail markings, so it stands out.""", 1),
    ("""there may not be room for every graph that is on: only the first ones in More's order are drawn, or none, and a line
names the rest,""",
     """there may not be room for every graph that is on: the graphs are then drawn as slim strips, each with a mark for its
name and no height axis, and where even the turns' strip has no room the turns are drawn on the ribbon itself. Where
the slim strips still do not fit, only the first ones in More's order are drawn, or none, and a line names the rest,""", 1),
    ("""It is not asked after Keep riding
on the ride summary or on a Bikeshare or transit leg.</li>""",
     """It is not asked after Keep riding
on the ride summary, on a Bikeshare or transit leg, or on a ride resumed within 2 hours of the app being put away.</li>""", 1),
    ("""server: no track, times or distances, only what was planned.""",
     """server: no track, only what was planned and, once the app is put away mid-ride, the ride's distance, time and climb so far.""", 1),
    ("""forgets it; Escape only puts the question off until the app next opens.""",
     """forgets it; Escape only puts the question off until the app next opens. Back within 2 hours of switching away or
turning the screen off, as for lunch, Resume ride carries on without asking which stops are done, and keeps the ride's
distance, time and climb.""", 1),
    ("""then your
saved routes and the routes kept on this device); one tap opens a route in Go,""",
     """then your
saved routes, with the same search, tag chips and Archive, and the routes kept on this device); one tap opens a route in Go,""", 1),
    ("""each with a <strong>More</strong> button that opens its GPX, Rename, Versions (in Plan) and Delete. A search box finds a route by name.""",
     """each with a <strong>More</strong> button that opens its GPX, Rename, Versions and Tags (both in Plan) and Delete. A row
shows its tags, and Archived if it is. A search box finds a route by its name or tags.""", 1),
    ("""A route someone sent you by link can be saved the same way.""",
     """A route someone sent you by link can be saved the same way. Plan's Save form has an optional
<strong>Tags</strong> field (commas between tags; up to 8 a route, of up to 30 characters each), which offers the tags you
already use. Each saved route records when it was last opened. At 200 routes a save first deletes the route archived
longest and says which; with none archived, it asks whether to delete the route you have gone longest without opening
(counted from when it was saved, if never opened), with Cancel first.""", 1),
    ("""Below are your saved routes, then the routes kept on this device; one tap opens one.
A search box appears once there are more than six.""",
     """Below are your saved routes, then the routes kept on this device; one tap opens one.
A search box over names and tags appears once there are more than six, and a row of tag chips (All, then each tag in
use) filters the list in one tap. Each saved route has <strong>Archive</strong>, which takes it out of the list, with
<strong>Undo</strong> for 8 seconds; <strong>Archived (n)</strong> under the list opens the archived ones, each with
<strong>Restore</strong>.""", 1),
    ("""Up to 25 points (a start, up to 3 stops and an end on Walk and the transit ride types).""",
     """Up to 25 points (a start, up to 3 stops and an end on Walk, the transit ride types and Bikeshare; a start alone on Rebalance Ride).""", 1),
    ("""on Walk, Walk + transit and both bike + transit types, a start, up to 3
stops and an end, with no via points, and on Bikeshare and Rebalance Ride a start and an end.""",
     """on Walk, Walk + transit, both bike + transit types and Bikeshare, a start, up
to 3 stops and an end, with no via points, and on Rebalance Ride a start alone.""", 1),
    ("""each becomes a pill with its word beside the icon. A screen reader hears each by its full name.</li>""",
     """each becomes a pill with its word beside the icon. Where even the pills don't fit, as on a Mass Ride with Large
text on a small phone, <strong>Text</strong> and then <strong>Share live</strong> move into More, and come back when
there is room. A screen reader hears each by its full name.</li>""", 1),
    # #1016: the view's closures from zoom 12; the lower popular class (busier bikeshare streets) waits for zoom 12.
    ("""<li><strong>Closures</strong> in force now show on the map from zoom 11 even""",
     """<li><strong>Closures</strong> in force now show on the map from zoom 12 even""", 1),
    ("""and the well-known corridors at zoom 10 and 11. From zoom 12""",
     """and the well-known corridors at zoom 10 and 11. A busier bikeshare street that is not a path, a protected lane,
a named corridor or a road closed to cars at set times waits for zoom 12, so the opening view stays clear. From zoom 12""", 1),
    ("""<strong>More</strong> opens a column of round buttons above it, each with a word under it.
""",
     """<strong>More</strong> opens a column of round buttons above it, each with a word under it.
Text or Share live, when moved there for want of room, come first, and pressing one closes the column.
""", 1),
]}

# v0.23.0: Featured routes photos on the post's maps (#1067).
# v0.22.2 patch: Featured routes photos on the post's maps (#1067, PR #1071).
_V222 = {"using": [
    ("""stays. An AI assistant can also send a draft's photos itself.""",
     """stays. Each photo with a spot is also a round thumbnail on the post's route map, which opens the photo and its
caption in a pop-out (Enter opens it, Escape closes it), and a small thumbnail pointing to the spot on any highlight
map that shows it. An AI assistant can also send a draft's photos itself.""", 1),
]}

_V230 = {
    "ride-types": [
    # #1070 (core.presets TANDEM): Tandem joins Adventure after Road Bike.
    ("Fast, Road Bike, Trailmaxxing", "Fast, Road Bike, Tandem, Trailmaxxing", 1),
    ("Road Bike for pavement, ", "Road Bike for pavement, Tandem for a bike built for two, ", 1),
    ("Cargo Bike with passengers, Bikeshare, Bikeshare plus transit, Rebalance Ride and Mountain Bike 80.",
     "Cargo Bike with passengers, Tandem, Bikeshare, Bikeshare plus transit, Rebalance Ride and Mountain Bike 80.", 2),
    ("Not in control, for Trailmaxxing and Cargo Bike with passengers:",
     "Not in control, for Trailmaxxing, Cargo Bike with passengers and Tandem:", 2),
    ("<h3>Trailmaxxing</h3>", """<h3>Tandem</h3>
<p>For a bicycle built for two. A tandem is long and cannot thread a narrow gap, so a gate, cycle barrier or
narrow bollard counts about 15 minutes when RouteMaker chooses a route, though only 30 seconds of it shows in the
time, and its routes keep out of them where there is another way. Each change of street costs 30 seconds, as on
Road Bike, because a long bike swings wide at every corner. Two riders are quick on the flat and slow up a climb,
so the hills slider starts at 5%, as on Group Ride, and descents steeper than 5% cost too, with two riders' weight
on one set of brakes. Rough surfaces cost as much as on Cargo Bike. The rider behind does not steer, so the
traffic slider starts at 80, as for Cargo Bike with passengers, and LTS 2 streets count a little, so routes lean
toward LTS 1. When it chooses between routes, a wait at a junction counts twice, because both riders stop and
start together, and a crossing that may need a button press for the light counts as 10 minutes, as on Road Bike; the
time shown is still the real wait. Times are at a tandem's pace, 13 mph [21 km/h] on the
flat.</p>
<h3>Trailmaxxing</h3>""", 1),
    # #1064 (presets GATE_COST_S, CARGO_GATE_PENALTY_S): every ride type pays 30 s at a gate; Cargo and
    # Tandem also pay 870 s of cost only, fifteen minutes in all.
    ("Gentle grades, few gates or barriers (each costs about 5 minutes, against 30\nseconds on Default)",
     "Gentle grades, few gates or barriers (each counts about 15 minutes when choosing a route, though only\n30 seconds of it shows in the time)", 1),
    ("and Group Ride, and it avoids gates and bollards as Group Ride does.", "and Group Ride.", 1),
    ("seconds, against 5 on Default) and fewer gates.</p>", "seconds, against 5 on Default).</p>", 1),
    # Release review, item 1 (#1069, #1081, #1101): Road Bike's waits stacked to 5x and its button crossings.
    ("""counts three times over, so a route with fewer lights can win; the time shown is still the
real wait. The
""", """counts three times over, at most five times the wait at a red (the owner's choice), and a crossing that may need a
button press for the light counts as 10 minutes, so a route with fewer lights can win; the time shown is still the
real wait. From the next map update, at the weekend it rides Beach Drive and the other parkways closed to cars as
paths; when that weekend map is down, Plan says "There is no weekend road bike map right now, so this route counts
parkways like Beach Drive as roads with cars." The
""", 1),
    # Items 3 and 7 (#1058, #1087, #1088, #1101): who plans on the weekend graph, and when the weekend is.
    ("""<li><strong>Weekend rides</strong> treat roads closed to cars at weekends as paths.</li>""",
     """<li><strong>Weekend rides</strong> treat roads closed to cars at weekends, such as Beach Drive, as paths. The
weekend is Saturday and Sunday by day, until 6 PM on Sunday; a weekday federal holiday plans as Weekday off-hours.
Road Bike does this on its own map from the next map update. A weekend Gravel, Mountain Goat, Mountain Bike, Easy
MTB trails or e-bike ride near such a road is planned both ways, and the better route is kept.</li>""", 1),
    # Item 4 (#1085): Easy MTB trails on Default and Trailmaxxing.
    ("""toward them.</p>
<h3>Novice and Nervous</h3>""", """toward them. With <strong>Easy MTB trails</strong> on (it starts off), routes may also use
mountain-bike trails rated Green (0 or 1) and unrated ones, timed at no more than 6.2 mph [10 km/h] there; see
<a href="/about/trails.html#easy-mtb">Easy MTB trails</a>.</p>
<h3>Novice and Nervous</h3>""", 1),
    ("""router's quickest route (and at least 1 mi [1.6 km] more).</p>
<h3>Gravel</h3>""", """router's quickest route (and at least 1 mi [1.6 km] more). Easy MTB trails, off at first, lets it use
Green and unrated mountain-bike trails too, as on Default.</p>
<h3>Gravel</h3>""", 1),
],
    "routing": [
    ("30 seconds, 2 minutes on Group Ride and Road Bike, and 5 minutes on Cargo Bike and the bikeshare ride types.</li>",
     """30 seconds on every ride type. On Cargo Bike and Tandem a gate, cycle barrier or narrow bollard counts about
15 minutes when choosing a route, though only the 30 seconds shows in the time, so their routes keep out of them
where there is another way.</li>""", 1),
    ("over, because a road rider loses their pace at every stop; the time shown is still the real wait.</li>",
     """over, because a road rider loses their pace at every stop, and on Tandem twice, because both riders stop and
start together; the time shown is still the real wait.</li>""", 1),
    ("30 on Group Ride, Mass Ride, Fast and Road Bike.</li>", "30 on Group Ride, Mass Ride, Fast, Road Bike and Tandem.</li>", 1),
    ('<tr><th scope="row">5%</th><td>Group Ride</td></tr>', '<tr><th scope="row">5%</th><td>Group Ride, Tandem</td></tr>', 2),
    (">Cargo with passengers</text>", ">Cargo with passengers, Tandem</text>", 2),
    ("Cargo Bike with passengers: 3.16", "Cargo Bike with passengers and Tandem: 3.16", 2),
    # Release review, item 1 (#1069, #1081, #1101): signal waits from the owner's rides.
    ("""ridden as a yield, 8 at other stops, 15 at a signal and 12 to 30 waiting for a gap in a busier road""",
     """ridden as a yield, 8 at other stops, 2 to 24 at a signal by place, road and ride time, and 12 to 30 waiting for a
gap in a busier road""", 1),
    ("""<tr><th scope="row">A traffic signal</th><td>15 seconds, an average wait plus half a stop; inferred</td></tr>""",
     """<tr><th scope="row">A traffic signal</th><td>The average wait per pass, green lights included, measured on the
project owner's rides. In the District, Baltimore City, Alexandria and Arlington: 12, 5 or 4 seconds where the
busiest road there is big, secondary or other; at night 9, 4 or 2, at weekday rush 15, 6 or 6, weekday off-hours
14, 6 or 4, and weekends 11, 4 or 4. Elsewhere: 24, 15 or 10, at any time</td></tr>""", 1),
    ("""<p>A route no longer U-turns round the end of a median.""",
     """<p>A big road is a trunk or primary road, or one with 4 or more lanes or a speed limit of 40 mph [64 km/h] or
more. The city limits come from the Census Bureau's county boundaries. When routes are compared, a signal counts
the wait at a red instead, also measured on the owner's rides: in the cities 30, 15 or 20 seconds at a big,
secondary or other road; outside them 45 seconds crossing or turning onto a big road and 30 at any other, counted
twice, because a long light is a pain (the owner's choice). A crossing where you may need to press a button for
the light (outside the cities, coming from a path or a quiet street onto a big or secondary road, or wherever
OpenStreetMap tags the crossing's button) counts as 2 minutes of waiting, kept below a stop sign across the same
road, and as 10 minutes on Road Bike and Tandem (the owner's choice), kept below two-thirds of that stop sign. On
Road Bike, which counts its waits three times, and Tandem, twice, a wait counts at most five times the wait at a
red (the owner's choice), and a signal never more than the stop sign across the same road (our default). At such
a crossing the turn card says "Light may need a button press".</p>
<p>A route no longer U-turns round the end of a median.""", 1),
    ("""rather than the 15 seconds of a signal.""", """rather than a signal's wait.""", 1),
],
    "stress": [
    # Release review, item 6 (#1078, #1099, #1101): the four use_sidepath cases.
    ("""are Avoid only where the side path is actually mapped beside them; otherwise they are rated like
      any other road.</li>""", """are Avoid where the side path is mapped beside them as its own way. From the next map update, where the
      road's own tags carry a track serving both directions, the road keeps the level its track earns; where they
      carry only a sidewalk open to bikes, or a track on one side of a two-way road, the road is LTS 4.5, as it may
      be the only way there; and a painted bike lane on the road is rated as the lane, as if the tag were not there,
      because bikes are plainly allowed on it (the owner's ruling: the tag is a mapping error). A lane only for
      riding against a one-way's traffic does not count (our default). With no side path mapped, the road is rated
      like any other road.</li>""", 1),
    ("except on Trailmaxxing, Cargo with passengers and Novice and", "except on Trailmaxxing, Cargo with passengers, Tandem and Novice and", 1),
    ("Cargo Bike with passengers</th>", "Cargo Bike with passengers, Tandem</th>", 1),
    ("Trailmaxxing, Cargo Bike with passengers and Novice and Nervous never pick a",
     "Trailmaxxing, Cargo Bike with passengers, Tandem and Novice and Nervous never pick a", 1),
    ("On Trailmaxxing and Cargo Bike with passengers, a mile of LTS 2", "On Trailmaxxing, Cargo Bike with passengers and Tandem, a mile of LTS 2", 1),
],
    "using": [
    # #1080: Ride's plain-English words.
    ("""it says "At the start of the ride. Ride
on." and""", """it says "You are at the start of the
ride." and""", 1),
    # Release review, item 7 (#1058, #1101).
    ("""weekends open roads closed to cars at
weekends.</li>""", """weekends open roads closed to cars at
weekends. Planning for now goes by the clock: a weekday federal holiday counts as Weekday off-hours, and so does
Sunday from 6 PM, so roads closed to cars at weekends are planned with cars then.</li>""", 1),
    # Item 4 (#1085).
    ("""<li><strong>Cargo Bike</strong> asks what you carry""",
     """<li><strong>Easy MTB trails</strong> (Default and Trailmaxxing, off at first) lets the route use mountain-bike
trails rated Green and unrated ones: <a href="/about/trails.html#easy-mtb">Easy MTB trails</a>.</li>
<li><strong>Cargo Bike</strong> asks what you carry""", 1),
    # Item 5 (#1089, #1090).
    ("""round."</li>
<li><strong>311</strong>""", """round."</li>
<li><strong>End mountain biking</strong> shows under Go round while a mountain-bike trail is on the route ahead,
except on a fixed route. It plans the rest of the ride again off mountain-bike trails, with Easy MTB trails off:
"Finding a way off the mountain-bike trails." If you are on a trail, the way off may ride that trail or an easier or
shorter one joined to it, never a harder one. To ride the trails again, plan a new ride.</li>
<li><strong>311</strong>""", 1),
    # Item 1 (#1069).
    ("""<li><strong>To go</strong>: under the turn""",
     """<li>At a light where you may need to press the crossing button, the turn card says "Light may need a button
press", and the first warning ends "Button for the light."</li>
<li><strong>To go</strong>: under the turn""", 1),
],
    "architecture": [
    # Item 2 (#1085, #1087, #1088, #1101): the eighth graph.
    ("seven Valhalla graphs", "eight Valhalla graphs", 4),
    ("The seven router graphs", "The eight router graphs", 2),
    ("seven map variants", "eight map variants", 2),
    ("""<td>Weekend rides on the standard graph</td>""",
     """<td>Weekend rides on the standard graph; weekend Gravel, Mountain Goat, Mountain Bike, Easy MTB trails and e-bike rides near a road closed to cars at weekends are planned on it too, and the better route is kept</td>""", 1),
    ("""Default and similar ride types when a point is on a dirt trail</td></tr>""",
     """Default and similar ride types when a point is on a dirt trail; Default and Trailmaxxing with Easy MTB trails on</td></tr>""", 1),
    ("""<td>Road Bike</td></tr>""",
     """<td>Road Bike</td></tr>
<tr><th scope="row">Paved weekend</th><td>The paved graph, with roads closed to cars at weekends counted as paths</td><td>Road Bike at the weekend, from the next map update; while it is down, the paved graph</td></tr>""", 1),
],
    "trails": [
    ("""Other
ride types never plan onto a trail, and most""", """So do Default and
Trailmaxxing with <a href="#easy-mtb">Easy MTB trails</a> on. Other ride types never plan onto a trail, and most""", 1),
    # Item 5 (#1089, #1090).
    ("""<li>One-way trails are ridden one way only.</li>""",
     """<li>One-way trails are ridden one way only.</li>
<li><strong>End mountain biking</strong>, under Go round during a ride, plans the rest of the ride off mountain-bike
trails. From on a trail, the way off may ride it or an easier or shorter trail joined to it, never a harder one.</li>""", 1),
    # Item 4 (#1085).
    ("""
</div></details>
<h2 id="tap">Tapping a trail</h2>""", """
<h3 id="easy-mtb">Easy MTB trails</h3>
<p>On Default and Trailmaxxing, the <strong>Easy MTB trails</strong> switch in Plan (off at first) opens
mountain-bike trails rated Green (0 or 1) and unrated ones. The route is planned on Gravel's map with the ride
type's own costs, and timed at no more than 6.2 mph [10 km/h] on those trails, as Mountain Bike times them. A
harder trail is kept out; where a route cannot avoid one, Plan says so. Links, saved routes and AI assistants
keep the switch, and "Keep to roads, not trails" overrides it.</p>

</div></details>
<h2 id="tap">Tapping a trail</h2>""", 1),
],
    "assistants": [
    ("""ride time, trails, rider weight, riding speed, cargo,""",
     """ride time, trails, Easy MTB trails (Default and Trailmaxxing), rider weight, riding speed, cargo,""", 1),
],
    "acknowledgements": [
    # Release review, sources (#1069): the city limits for signal waits.
    ("""<td>Urban areas (for default speeds) and counties (for change reports)</td><td>U.S. public domain</td></tr>""",
     """<td>Urban areas (for default speeds) and counties (for change reports)</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www2.census.gov/geo/tiger/GENZ2023/shp/">U.S. Census Bureau cartographic boundary file</a></th><td>Counties, 2023, 1:500,000: the city limits of Baltimore City, Alexandria and Arlington, where signals take the cities' shorter waits</td><td>U.S. public domain</td></tr>""", 1),
],
}

# v0.24.0 (#1114): assistant drafts kept a week and listed in Load route; my_drafts.
_V240 = {"assistants": [
    ("""<li>Every route is a draft with a link to open it in the app. Nothing is saved until you say so.</li>""",
     """<li>Every route is a draft with a link to open it in the app. Nothing is saved until you say so. On the web,
drafts are kept a week (our default) and listed in the app's Load route.</li>""", 1),
    ("The assistant has seventeen tools,", "The assistant has eighteen tools,", 1),
    ("""<tr><th scope="row"><code>open_link</code></th>""",
     """<tr><th scope="row"><code>my_drafts</code></th><td>Lists the routes the assistant planned for you and you have not saved, the newest version of each, newest first: name, miles, ride type, when it was made, days left and link, narrowed by words in the name if you ask. So a recent one-off ("the sandwich shop loop from Tuesday") can be found again. <code>plan_route</code>, <code>plan_metro_loop</code> and <code>revise_route</code> take an optional name for the draft, the name Load route shows.</td></tr>
<tr><th scope="row"><code>open_link</code></th>""", 1),
    ("""<tr><th scope="row">Drafts kept</th><td>A week</td>""",
     """<tr><th scope="row">Drafts kept</th><td>A week (our default), listed in the app's Load route</td>""", 1),
    ("""where it is on stress level 3 or above, its very-high-stress junctions,""",
     """where it is on stress level 3 or above (leaving out a busy bit of 0.1 mi [160 m] or less at a Metro station end, our default), its very-high-stress junctions,""", 1),
    ("""and the bikeshare or transit plan on those ride types.""",
     """and the bikeshare or transit plan on those ride types. A town typed by name, such as "Leesburg, VA", is found ahead of same-named streets and shops (our default).""", 1),
],
    "using": [
    ("""<strong>Choose file</strong>. Below are your saved routes, then the routes kept on this device; one tap opens one.""",
     """<strong>Choose file</strong>. Below are your saved routes and the drafts an AI assistant planned for you that you
have not saved, the one opened or made most recently on top, then the routes kept on this device; one tap opens one.
A draft is marked "Draft, 5 days left" (each is kept a week, our default) and has a save icon and a delete icon;
Delete hides it at once, with <strong>Undo</strong> for 8 seconds. A ride on a draft you have not changed ends with
<strong>Save route</strong> on the summary card.""", 1),
    ("""<li>At a light where you may need to press the crossing button, the turn card says "Light may need a button
press", and the first warning ends "Button for the light."</li>
""",
     """""", 1),
],
    "stress": [
    ("""<td>A rural road with about 3,275 cars a day and no shoulder or bike lane.</td>""",
     """<td>A rural road posted 40 mph [64 km/h] with no bike lane and a shoulder on only part of it. Roads like it
carry about 3,275 cars a day; that figure is for the group, not River Road's own count.</td>""", 1),
    # #1113: our own blind rating on every road, and the rural table (ODOT with half steps).
    # The owner, 2026-11-09: "Make the choice clear in documentation."
    ("""    The <a href="#review">2026 review</a> weighed agency ratings as evidence. RouteMaker's aim from
    here on is to set a road's level from the best evidence without looking at the agency's rating, then
    compare the two: a difference means a harder look, and a match supports the level.</p>""",
     """    The first <a href="#review">2026 review</a> weighed agency ratings as evidence. From the second, on
    9 November 2026, each road is rated from its own evidence without looking at any agency's rating, the
    formula's or the map's, and only then compared: where they differ, our level needs a concrete fact to
    stand, and where they agree, the match supports it.</p>""", 1),
    ("""    <p>Each row is a stretch, not the whole road; elsewhere the same road may keep the agency's level.</p>""",
     """    <p>Each row is a stretch, not the whole road; elsewhere the same road may keep the agency's level.</p>
    <p>A second review, on 9 November 2026, rates every road again without looking at any agency's rating,
    the formula's or the map's: from its class, its speed and whether that speed is posted, its lanes, its
    traffic count, its shoulder and any bike facility. Only then is our level compared with the others. Where
    one differs, a skeptical reviewer tries to refute ours, and a change needs a concrete fact. This review
    writes a Why line on every road it rates, not only where it differs: our reasoning first, then that the
    agency agrees (for example "MDOT SHA agrees"), or, where it does not, the agency's level and the facts
    behind ours. A residential or minor street with no traffic count is judged by what is around it: homes
    and jobs per square mile within half a mile, from the 2020 Census and the Census jobs data for 2023,
    and its Why line quotes both. Where there are many jobs, which stand in for destinations, the street
    is raised half a level, and sparse homes never take a street below LTS 2. The thresholds are our
    default and have not been measured. The review's results take effect as corrections from the next
    map update after the owner approves them. Country roads follow the rural table in
    <a href="#special">Special cases</a>.</p>""", 1),
    ("""      clear reason, such as agency data or what riders report.</li>""",
     """      clear reason, such as agency data or what riders report.</li>
      <li><strong>Country roads, by traffic and shoulder.</strong> In the November 2026 review, a rural
      two-lane road open to cars at 45 mph [72 km/h] or more, with a paved shoulder narrower than 4 ft
      [1.2 m], is LTS 2 under 400 cars a day, 2.5 at 400 to 1,500, 3 at 1,500 to 3,000, and 4 above 3,000.
      A paved shoulder of 4 ft [1.2 m] or more takes off one level, never below LTS 2, and busy two-lane
      rural highways stay LTS 4.5 (below). Where a road has no traffic count, the reviewer judges its likely
      band from its class and setting; a speed limit set by law or by default never makes a quiet country
      road high stress on its own. Slower country roads use the ordinary rules for the speed driven.
      The table is the Oregon Department of Transportation's rural one (Analysis Procedures Manual, chapter
      14, Exhibit 14-17) read a half step calmer, because the purposes differ. An agency rates country roads
      to find the ones that need a shoulder or a bike lane. RouteMaker chooses among the country roads a rider
      takes because they want to be out in the country, so it has to set the quietest apart from the busier
      ones. That choice is the owner's.</li>""", 1),
    ("""two lanes posted 40 to 45 mph [64 to 72 km/h], without a protected bike lane (a two-lane road with a painted bike lane at 40 mph [64 km/h] that SHA rates 3 keeps its 3)</td>""",
     """two lanes posted 40 to 45 mph [64 to 72 km/h], without a protected bike lane (a two-lane road with a painted bike lane at 40 mph [64 km/h] that SHA rates 3 keeps its 3; from the next map update, a two-lane road whose own posted speed is 35 mph [56 km/h] or less keeps SHA's level, because SHA's record can cover more road than the sign does)</td>""", 1),
],
    "trails": [
    ("""<p>The climbs data built on October 12, 2026 has 3,750 climbs.""",
     """<p>The climbs data built on November 9, 2026 has 3,820 climbs.""", 1),
    ("""<td class="num">54</td><td>Middlepoint Road, Catoctin Mountain: 1.45 mi [2.34 km] at 9.9%, 758 ft [231 m]; Snider Lane, Loudoun Heights: 0.99 mi [1.59 km] at 13.7%, 715 ft [218 m]</td>""",
     """<td class="num">55</td><td>Middlepoint Road, Catoctin Mountain: 1.45 mi [2.34 km] at 9.9%, 758 ft [231 m]; Morgans Mill Road up the Blue Ridge, Loudoun County, a gravel climb: 2.46 mi [3.96 km] at 7.6%, 988 ft [301 m]</td>""", 1),
    ("""<td class="num">367</td><td>Ilchester Road out of the Patapsco valley: 1.10 mi [1.77 km] at 6.8%, 397 ft [121 m]; Porter Street NW out of Rock Creek, DC: 1.29 mi [2.07 km] at 5.0%, 341 ft [104 m]</td>""",
     """<td class="num">385</td><td>Ilchester Road out of the Patapsco valley: 1.08 mi [1.74 km] at 6.8%, 390 ft [119 m]; Porter Street NW out of Rock Creek, DC: 1.23 mi [1.98 km] at 5.0%, 322 ft [98 m]</td>""", 1),
    ("""<td class="num">3,327</td>""",
     """<td class="num">3,378</td>""", 1),
    ("""All 54 Category 3 climbs""",
     """All 55 Category 3 climbs""", 1),
    ("""<tr><th scope="row">Pace for times</th><td>12.4 mph [20 km/h]</td><td>12.4 mph [20 km/h]</td>""",
     """<tr><th scope="row">Pace for times</th><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails (our default)</td><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails (our default)</td>""", 1),
],
    "routing": [
    ("""30 seconds on every ride type. On Cargo Bike and Tandem a gate, cycle barrier or narrow bollard counts about
15 minutes when choosing a route, though only the 30 seconds shows in the time, so their routes keep out of them
where there is another way.</li>""",
     """30 seconds on every ride type. On Cargo Bike and Tandem a gate, cycle barrier or narrow bollard counts about
15 minutes when choosing a route, though only the 30 seconds shows in the time, so their routes keep out of them
where there is another way. From the next map update, a plain gate costs nothing on any ride type (the owner's
choice) if it is open to bikes, has no tag for motor vehicles, is not locked, has no opening hours and is not mapped
narrower than 4.9 ft [1.5 m]. Cargo Bike and Tandem can then use trails such as the Riverwalk, and narrow gaps keep
their charge.</li>""", 1),
    ("""<li><strong>Singletrack.</strong> Mountain Bike times singletrack at no more than 6.2 mph [10 km/h].</li>""",
     """<li><strong>Singletrack.</strong> Mountain Bike times singletrack at no more than 6.2 mph [10 km/h], and Gravel and
Mountain Goat time mountain-bike trails the same way (our default, the same for every terrain).</li>""", 1),
    ("""those closures whose source says the way is closed to people on foot too,""",
     """those closures whose source says the way is closed to people on foot too (a reviewer's closure counts as closed
on foot unless the reviewer says otherwise, our default),""", 1),
    ("""A crossing where you may need to press a button for
the light (outside the cities, coming from a path or a quiet street onto a big or secondary road, or wherever
OpenStreetMap tags the crossing's button) counts as 2 minutes of waiting, kept below a stop sign across the same
road, and as 10 minutes on Road Bike and Tandem (the owner's choice), kept below two-thirds of that stop sign. On""",
     """A light where you may need to press a button is ranked
as an ordinary signal on every ride type (the owner's choice, as most of them run on a timer). On""", 1),
    (""" At such
a crossing the turn card says "Light may need a button press".</p>""",
     """</p>""", 1),
],
    "ride-types": [
    ("""<td>Strongly prefers pavement</td>""",
     """<td>Strongly prefers pavement; winding trails count as LTS 3</td>""", 1),
    ("""<tr><th scope="row">Group Ride</th><td>40</td><td>5%</td><td>Prefers pavement a little</td>""",
     """<tr><th scope="row">Group Ride</th><td>40</td><td>5%</td><td>Prefers pavement a little; winding trails count as LTS 3</td>""", 1),
    ("""<tr><th scope="row">Gravel</th><td>40</td><td>8%</td><td>Unpaved costs nothing extra</td><td>12.4 mph [20 km/h]</td>""",
     """<tr><th scope="row">Gravel</th><td>40</td><td>8%</td><td>Unpaved costs nothing extra</td><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails</td>""", 1),
    ("""<tr><th scope="row">Mountain Goat</th><td>40</td><td>Seeks climbs</td><td>Gravel is fine</td><td>12.4 mph [20 km/h]</td>""",
     """<tr><th scope="row">Mountain Goat</th><td>40</td><td>Seeks climbs</td><td>Gravel is fine</td><td>12.4 mph [20 km/h]; 6.2 mph [10 km/h] on mountain-bike trails</td>""", 1),
    ("""few gates or barriers (each counts about 15 minutes when choosing a route, though only
30 seconds of it shows in the time)""",
     """few gates or barriers (each counts about 15 minutes when choosing a route, though only
30 seconds of it shows in the time; from the next map update a plain, open gate not mapped narrower than 4.9 ft [1.5 m] costs nothing)""", 1),
    ("""narrow bollard counts about 15 minutes when RouteMaker chooses a route, though only 30 seconds of it shows in the
time, and its routes keep out of them where there is another way.""",
     """narrow bollard counts about 15 minutes when RouteMaker chooses a route, though only 30 seconds of it shows in the
time, and its routes keep out of them where there is another way. From the next map update a plain, open gate
not mapped narrower than 4.9 ft [1.5 m] costs nothing, so a tandem route can use a trail with one.""", 1),
    ("""of LTS 4 costs only about 2 calm miles.</p>""",
     """of LTS 4 costs only about 2 calm miles. Where the route rides 0.25 mi [400 m] or more of winding trail
(our default), that trail counts as an LTS 3 street, as on Road Bike. A winding trail bends through a total of
40 degrees or more per 330 ft [100 m]. The route is then planned once more without it, and the better of the
two is kept.</p>""", 1),
    ("""seconds, against 5 on Default).</p>""",
     """seconds, against 5 on Default). Winding trails count as an LTS 3 street, as on Fast (see Fast for the 0.25 mi [400 m]
minimum and the one re-plan).</p>""", 1),
    ("""<li>After dark, from civil dusk to civil dawn or with the Night ride time,""",
     """<li>After dark, from civil dusk to civil dawn or with the Night ride time, and on a run expected to finish
after dusk,""", 1),
    (""", and a crossing that may need a
button press for the light counts as 10 minutes, so a route with fewer lights can win; the time shown is still the
real wait.""",
     """; the time shown is still the
real wait.""", 1),
    (""", and a crossing that may need a button press for the light counts as 10 minutes, as on Road Bike; the
time shown""",
     """; the
time shown""", 1),
],
    "mass-ride": [
    ("""a one-way street the wrong way.</li>""",
     """a one-way street the wrong way.</li>
<li><strong>Off streetcar rails.</strong> Streets with rails in the roadway, such as H Street and Benning Road NE,
are left out, though the route may cross them at a cross street. A start, stop or end on one moves to the nearest
cross street. Only where there is no way without them does the route use them.</li>""", 1),
],
    "acknowledgements": [
    ("""<tr><th scope="row"><a href="https://www.mapillary.com/">Mapillary</a></th>""",
     """<tr><th scope="row"><a href="https://lehd.ces.census.gov/data/">U.S. Census Bureau LEHD Origin-Destination Employment Statistics (LODES)</a></th><td>Jobs per square mile, 2023, with homes per square mile from the 2020 Census: quoted in the Why line of a street with no traffic count</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www.mapillary.com/">Mapillary</a></th>""", 1),
]}

# v0.25.0 (#1146): fixed saved routes (the owner, 2026-11-10); saved answers settled.
_V250 = {"using": [
    ("""which offers the tags you
already use.""",
     """which offers the tags you
already use. Only Plan's Save has a <strong>Fixed route</strong> box, unticked unless you tick it (our default).
A fixed route keeps its exact line and is never re-routed: off it, Ride shows the way back, and only a closure on
its line offers Update route.""", 1),
    # v0.25.0 (#1154, #1155): route notes, stop icons, the emoji switch and the cue images.
    ("""("You have reached stop 2, Union Market.").</li>""",
     """("You have reached stop 2, Union Market.").</li>
<li>The stop naming dialog also offers an <strong>icon</strong> for the stop's pin, such as coffee, water or a
restroom; no icon unless you pick one.</li>
<li><strong>Route notes.</strong> In Plan, right-click or press and hold the map and choose <strong>Add note</strong>.
Pick <strong>Caution</strong> or <strong>Point of interest</strong>, an icon, and type a few words of your own. The note
shows on the map, the cue sheets and the phone images, and Ride says it as you reach it. Tap its sign to change or
remove it. Notes travel in the route's link.</li>""", 1),
    ("""print; and a <strong>cue sheet image</strong> for a phone's lock screen.</li>""",
     """print; and a <strong>cue sheet image</strong> for a phone's lock screen, with an arrow beside each turn. A dark
version suits a ride at night. When the cues don't fit on one image, a new one starts at each stop, and the
credits get a final image of their own.</li>""", 1),
    ("""<li><strong>Units</strong> (Display):""",
     """<li><strong>Phone emoji on map signs</strong> (Display): off, note and stop signs show the app's Noto pictures
(our default); on, your phone's own emoji. Kept on this device.</li>
<li><strong>Units</strong> (Display):""", 1),
    ("""have not saved, the one opened or made most recently on top,""",
     """have not saved (a fixed route's row says Fixed), the one opened or made most recently on top,""", 1),
    ("""<strong>Keep going</strong>
stops that until you are back on it, and shows the way back instead.</li>""",
     """<strong>Keep going</strong>
stops that until you are back on it, and shows the way back instead. On a fixed saved route the ride never plans
again on its own: off the line it shows the way back to it, and <strong>Reroute</strong> still plans again when you
tap it.</li>""", 1),
],
    "assistants": [
    ("""lists your saved routes with their tags""", """lists your saved routes with their tags and whether each is fixed""", 1),
    ("""or opens one by name ("my commute") as a draft to read or revise;""",
     """or opens one by name ("my commute") as a draft to read or revise (a fixed route with closures on its line comes
with the suggestion to plan it again around them);""", 1),
    ("""and deletes nothing itself.</td></tr>""",
     """and deletes nothing itself. Asked for a fixed route, it saves the exact line: never re-routed, though a closure
on its line offers Update route. Otherwise it saves the route by its via points (our default).</td></tr>""", 1),
    # v0.25.0 (#1154, #1155): route_notes, route_picture, cue_cards and the route view.
    ("The assistant has eighteen tools,", "The assistant has twenty-one tools,", 1),
    ("""writes a draft post that only admins see.</p>""",
     """writes a draft post that only admins see.</p>
<p>In an assistant app that shows MCP Apps (Claude does), a planned route appears under the answer: a map colored
by traffic stress, a stress ribbon over the elevation profile, and buttons to open it in the app, get its GPX file,
get a picture (on the web) or ask to save it. On a Mass Ride the map and graphs show rider flow and the corkers
needed, with the junctions to cork marked. Other assistant apps get the same answer as text.</p>""", 1),
    ("""<tr><th scope="row"><code>route_segments</code></th>""",
     """<tr><th scope="row"><code>route_notes</code></th><td>Puts notes on a draft's route: a caution (a dangerous intersection) or a point of interest, each at a spot, a place or a mile along, in a few of your words, with an icon if you like. A note within 200 ft [60 m] of the route (our default) is a cue on the app's cue sheets and phone images, and Ride says it; one up to 0.25 mi [400 m] off is moved onto the route. Notes travel in the link.</td></tr>
<tr><th scope="row"><code>route_segments</code></th>""", 1),
    ("""<tr><th scope="row"><code>draft_route_post</code></th>""",
     """<tr><th scope="row"><code>route_picture</code></th><td>Through the connector on the web, when you ask for a picture: the draft's map and graphs (on a Mass Ride, its flow and corkers too) as one image, with a link to share that works while the draft is kept.</td></tr>
<tr><th scope="row"><code>cue_cards</code></th><td>Through the connector on the web, when you ask for turn cues as images: phone-sized images, as Plan's cue sheet image, each row the miles, an arrow, the turn and the road, with stops by number or by the names you give. Dark images for a night ride if you ask. A long route takes several images, Part 1 of N; the last holds the credits.</td></tr>
<tr><th scope="row"><code>draft_route_post</code></th>""", 1),
],
    "mass-ride": [
    ("""marker on the map<sup class="cite"><a href="#ref-5" aria-label="source 5">[5]</a></sup>.</p>""",
     """marker on the map<sup class="cite"><a href="#ref-5" aria-label="source 5">[5]</a></sup>. An AI assistant's
connector shows the same flow and corkers in the chat; see <a href="/about/assistants.html#tools">AI assistants</a>.</p>""", 1),
],
    "architecture": [
    ("""server plans and writes GPX files only. See <a href="/about/assistants.html">AI
assistants</a>.</li>""",
     """server plans and writes GPX files only. The connector shows a route map and graphs in apps that support MCP
Apps, and draws route pictures and cue images. See <a href="/about/assistants.html">AI
assistants</a>.</li>""", 1),
],
    "acknowledgements": [
    ("""<td>The skull and crossbones marking Avoid-rated junctions</td>""",
     """<td>The skull and crossbones marking Avoid-rated junctions, and the icons for route notes and stops</td>""", 1),
],
    "accessibility": [
    ("""<tr><th scope="row">Say cues with</th>""",
     """<tr><th scope="row">Phone emoji on map signs</th><td>Settings, Display</td><td>Off, note and stop signs show the app's Noto pictures; on, your phone's own emoji. Off unless you turn it on (our default).</td><td>On this device</td></tr>
<tr><th scope="row">Say cues with</th>""", 1),
]}

if common.RELEASE >= (0, 17, 0):
    for _k, _v in _V170.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V180:
    for _k, _v in _V180.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V190:
    for _k, _v in _V190.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V190B.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V191:
    for _k, _v in _V191.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V200:
    for _k, _v in _V200.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V210:
    for _k, _v in _V210.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V211:
    for _k, _v in _V211.items():
        FIXES.setdefault(_k, []).extend(_v)
# v0.22.1 (#1047): the drop-off picked at the pick-up dock is kept through a reload.
_V221 = {"ride-types": [
    ("""you pick and ends by itself there. With no list""",
     """you pick and ends by itself there; if the page reloads on the way, Resume rides on to that dock. With no list""", 1),
]}


if common.V212:
    for _k, _v in _V212.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V220:
    for _k, _v in _V220.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V221:
    for _k, _v in _V221.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V222:
    for _k, _v in _V222.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V230:
    for _k, _v in _V230.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V240:
    for _k, _v in _V240.items():
        FIXES.setdefault(_k, []).extend(_v)
# v0.25.1 (#1165): a parallel way beside the route is followed, not re-routed.
_V251 = {"routing": [
    ("""forward along the route put you back on it.</li>""",
     """forward along the route put you back on it.</li>
<li><strong>A parallel way.</strong> Riding a path or road beside the route, within about 500 ft [150 m] of it and
going its way (within 30 degrees; both our defaults, not measured), is not off route: Ride never re-routes you
back. Turned onto from the route, it says "Off the planned route." once. Turns are not called while you ride
beside the route (one you pass is dropped); stops and the end still are. Turn cues pick up again where the two
ways meet.</li>""", 1),
]}
if common.V250:
    for _k, _v in _V250.items():
        FIXES.setdefault(_k, []).extend(_v)
if common.V251:
    for _k, _v in _V251.items():
        FIXES.setdefault(_k, []).extend(_v)
# v0.26.0: My routes is its own popup, opened from Save & load (#1168); archive_draft and test plans (#1169).
_V260 = {"using": [
    ("""keeps, shares and exports routes, and opens files from other apps.</p>""",
     """keeps, shares and exports routes, and opens files from other apps. Its <strong>My routes</strong> button, at
the bottom, opens your saved and kept routes in a popup of their own, with <strong>Back to Save &amp; load</strong>.</p>""", 1),
    ("""puts the route in <strong>My routes</strong>, up to 200,
each with a <strong>More</strong> button""",
     """puts the route in <strong>My routes</strong>, up to 200.
My routes is its own popup, opened by the <strong>My routes</strong> button at the bottom of Save &amp; load: it
lists your saved routes, the routes kept on this device and, in Plan, your shared links. Each saved route has a
<strong>More</strong> button""", 1),
    ("""up to 10, so it opens
without signal,""",
     """up to 10, so it opens
from My routes without signal,""", 1),
    ("""Shared links are listed in Save &amp; load, where you
can turn one off.""",
     """Shared links are listed in My routes in Plan, where you
can turn one off.""", 1),
],
    "assistants": [
    ("The assistant has twenty-one tools,", "The assistant has twenty-two tools,", 1),
    ("""a saved route, each only when you ask; an admin's""",
     """a saved route, each only when you ask, and <code>archive_draft</code> only hides the assistant's own drafts; an admin's""", 1),
    ("""drafts are kept a week (our default) and listed in the app's Load route.</li>""",
     """drafts are kept a week (our default) and listed in the app's Load route; an assistant's test plans are
archived and left out.</li>""", 1),
    ("""narrowed by words in the name if you ask.""",
     """narrowed by words in the name if you ask, or the archived ones instead.""", 1),
    ("""<tr><th scope="row"><code>open_link</code></th>""",
     """<tr><th scope="row"><code>archive_draft</code></th><td>Archives a draft and every revision of its route: it leaves the app's Load route and <code>my_drafts</code>, and still goes a week after it was made (our default). Asked with archived false, it restores one. It never touches My routes. <code>plan_route</code>, <code>plan_metro_loop</code> and <code>open_link</code> take <code>test: true</code> for a plan that only checks RouteMaker, not one you asked for: its draft is archived as it is made, and its revisions stay archived.</td></tr>
<tr><th scope="row"><code>open_link</code></th>""", 1),
]}
# v0.26.0, second pass: Patuxent (#1170, #1172), closed sites and park names (#1173), side streets, Arlington's
# index and side paths (#1174), sudden closures and AlertDC every minute (#1175).
_V260B = {"architecture": [
    ("""<tr><th scope="row">MPD and AlertDC</th><td>Every 15 minutes</td><td>Closures in the District</td></tr>""",
     """<tr><th scope="row">MPD</th><td>Every 15 minutes</td><td>Closures in the District</td></tr>
<tr><th scope="row">AlertDC</th><td>Every minute, read again only when the page changed (and at least every 15 minutes)</td><td>Closures in the District, police activity and crashes included</td></tr>""", 1),
],
    "routing": [
    ("""matched to the streets they name and routed around.</li>""",
     """matched to the streets they name and routed around. AlertDC is checked every minute. A road closure for police
activity is read for its closed streets only: nothing else of the alert is kept or shown, and the closure says, for
example, "Police activity: streets closed near 15th St &amp; P St NW". Routes keep about 1,000 ft [300 m] from all of
its corners (our default, not measured); a route that starts or ends inside that ring is warned instead, and still
goes round the closed junctions. One with no end of its own drops off after 3 hours (our default) or when an update
reopens the roads. A crash or fire that closes one junction closes the junction itself.</li>""", 1),
    ("""<p>Some roads are open to bikes only at certain times""",
     """<p>The map shades these sites grey, with a hatch and a dashed edge, and names each one of about 0.1 sq mi
[0.25 km²] or more with "No public access" (our default). A start, stop or end inside one, more than about 330 ft
[100 m] from a way in it that stays open (our default), goes to the site's nearest gate, where a closed road meets
one open to bikes, and the route says "Restricted site. Route ends at the gate." ("starts at" or "goes to" for a start
or a stop). Hand-drawn closed areas have no gates, so a point inside one is routed as before. From the next map
rebuild, the part of the Patuxent Research Refuge's North Tract that the refuge closed
on 7 June 2026 is closed and shaded too, and the southern stretch of Whip-poor-will Way, which the refuge's map marks
for biking, opens.</p>
<p>Some roads are open to bikes only at certain times""", 1),
],
    "accessibility": [
    ("""extra-bold small capitals, both on the same outline.""",
     """extra-bold small capitals, both on the same outline. Big parks and nature reserves, such as Rock Creek Park and
Greenbelt Park, are named in green over the neighborhood names and under the town names, from the zoom the map
first shows them. A closed site's name has "No public access" under it.""", 1),
],
    "using": [
    ("""coming within 15 minutes or turning heavy, brings them back.</li>""",
     """coming within 15 minutes or turning heavy, brings them back.</li>
<li><strong>Sudden closures</strong>, such as police activity or a crash, are watched on a bike ride: each minute
(our default) the ride asks whether the closures in force changed, and only then checks the rest of the route. A new
closure within 10 mi [16 km] along the route (the owner's choice) is said at once ("Road closed ahead, 2.1 miles:
Police activity: streets closed near 15th St &amp; P St NW") and a pop-up offers <strong>Reroute around it</strong>
(where the focus starts) or <strong>Keep going</strong>. One further away is said quietly, then asked about once it
is within 10 mi [16 km]. Closures already on the route when you pressed Start ride are not asked about again.</li>""", 1),
],
    "stress": [
    ("""Where there are many jobs, which stand in for destinations, the street
    is raised half a level, and sparse homes never take a street below LTS 2.""",
     """From the next map update, many jobs nearby no longer
    raise a side street (the owner's choice, 12 November 2026): the through streets linking two main roads were
    checked by hand instead, and those that carry more, such as buses, shops or a campus, keep the higher level with
    that evidence in the Why line. Sparse homes never take a street below LTS 2.""", 1),
    ("""day." Alexandria""",
     """day." From the next map update, every Arlington street the index rates ends its Why line with the index's level,
    and its measured traffic where it has one; the index "agrees" only at the same level and "is close" half a level
    off. Where the two differed by a full level or more (286 stretches, 44 mi [71 km]), the street was checked again
    from measured counts, the web and dated street photos. Alexandria""", 1),
    ("""side path beside it is LTS 3.5 from 12,000 vehicles a day and LTS 4 from 20,000.</p>""",
     """side path beside it is LTS 3.5 from 12,000 vehicles a day and LTS 4 from 20,000.</p>
    <p>From the next map update, an unnamed path or protected lane mapped as its own way beside a named street,
    once a flat LTS 1, takes a level from that street (the owner: fine for experienced riders, but not LTS 1): LTS
    1.5 beside a street at LTS 3 or 3.5, and LTS 2 beside one at LTS 4 or above. It goes up half a level for every
    20 points a mile of crossings along it, each street, driveway or service road it crosses scoring that road's own
    level and a slip lane 2 more, and half a level more where it crosses a slip lane, never past 4.5. A named trail
    is left alone. These are our defaults, not measured. They set the stress on the map, in the road panel and in a
    route's figures; the planner does not yet weigh these paths by them.</p>""", 1),
],
}
# v0.26.0, release review: test drafts left out, closed sites in Using and How it works, the side-path note by the
# formula's steps, and the sources.
_V260C = {"using": [
    ("""A draft is marked "Draft, 5 days left" (each""",
     """Drafts an assistant made only to test the app are left out. A draft is marked "Draft, 5 days left" (each""", 1),
    ("""<a href="/about/routing.html#closures">Closures</a>.</li>""",
     """<a href="/about/routing.html#closures">Closures</a>.</li>
<li><strong>Closed sites</strong>, such as military bases, secured federal compounds and the closed part of the
Patuxent Research Refuge, are shaded grey with a hatch, and the bigger ones are named with "No public access". A
start, stop or end inside one goes to its nearest gate ("Restricted site. Route ends at the gate."). Big parks, such as
Rock Creek Park and Greenbelt Park, are named on the map.</li>""", 1),
],
    "how-it-works": [
    ("""DC's planned-work permits never do. More: <a href="/about/routing.html#closures">closures</a>.</p>""",
     """DC's planned-work permits never do. More: <a href="/about/routing.html#closures">closures</a>.</p>
<p>Closed sites, such as military bases and secured federal compounds, are shaded on the map and marked "No public
access". A route to a point inside one goes to the site's nearest gate.</p>""", 1),
],
    "stress": [
    ("""<figcaption>Where a fact is missing, every step assumes the more stressful answer and records that it did.</figcaption>""",
     """<figcaption>Where a fact is missing, every step assumes the more stressful answer and records that it did. From
the next map update, step one has an exception: an unnamed path beside a busy named street takes a level from that
street, as set out under Table B.</figcaption>""", 1),
],
    "acknowledgements": [
    ("""<td>Emergency road closures</td>""",
     """<td>Emergency road closures, police activity and crash closures included</td>""", 1),
    ("""<tr><th scope="row"><a href="https://www.nps.gov/subjects/developer/">National Park Service</a></th>""",
     """<tr><th scope="row"><a href="https://www.fws.gov/refuge/patuxent-research">U.S. Fish and Wildlife Service, Patuxent Research Refuge</a></th><td>North Tract map, June 2026: evidence for the outline of the refuge's closed area, shaded on the map</td><td>Public domain</td></tr>
<tr><th scope="row"><a href="https://www.nps.gov/subjects/developer/">National Park Service</a></th>""", 1),
    ("""panel's Why note says what the index calls it and why ours differs.</li>""",
     """panel's Why note says what the index calls it and why ours differs. From the next map update, every Arlington
street the index rates ends its Why line with the index's level, where it agrees too. Arlington's terms are still
pending.</li>""", 1),
],
}
# v0.26.0, late PRs: Go's first screen (#1185), no-signal way back and the Android app's kept rides (#1180), the
# closure pop-up's close (#1186), and the stress summary's order of sources (backlog thread).
_V260D = {"using": [
    ("""Tapping the empty box lists the places you picked recently, once there are some.""",
     """Tapping the empty box lists your Home, Work and first 3 favorites (our default, not measured), then the places
you picked recently.""", 1),
    ("""It isn't shown for a transit or bikeshare trip, on Mass
Ride, or when""",
     """In Go a transit trip shows it too, door to door with the waits, from when the trip was planned. It isn't
shown for a bikeshare trip, or when""", 1),
    ("""Type a start, or allow location in site settings.\"""",
     """Type a start, or allow location in site settings." Once you have picked a destination, that line sits beside the
start box, which takes the focus.\"""".rstrip('"'), 1),
    ("""each naming the busy stretch it avoids.</li>""",
     """each naming the busy stretch it avoids.</li>
<li><strong>A transit trip in Go</strong> fits one screen: when you would arrive, the trip's legs as one strip of
icons and minutes, the next departure, and any live alerts or elevator warnings. <strong>Steps, in order</strong>
and the other trips are folded shut. Plan shows everything open.</li>""", 1),
    ("""kept at its bottom edge however far the sheet is pulled up; it is Go's only Start ride.""",
     """kept at its bottom edge however far the sheet is pulled up; it is Go's only Start ride. From the top, it shows the
time and distance, the stress bar, any warnings, the route card with <strong>Add a stop</strong> and the bike rack
button on one row under it, then the ride types.""", 1),
    ("""without signal, in the installed app or a browser tab.""",
     """without signal, in the installed app, the Android app or a browser tab.""", 1),
    ("""the bottom of the screen says "Map not saved offline: it needs a signal." (shown, not said); the route line and the cues work
without it.</li>""",
     """the bottom of the screen says "Map not saved offline: it needs a signal." (shown, not said); the route line and the cues work
without it. Off the route with no signal to plan again, the ride says where the planned route is ("No signal: the
planned route is still shown. The planned route is 400 feet to the northeast.") and draws a dashed line from you to
its nearest point ahead, as it does after Keep going and on a fixed route.</li>""", 1),
    ("""is within 10 mi [16 km]. Closures already on the route when you pressed Start ride are not asked about again.</li>""",
     """is within 10 mi [16 km]. Escape is Keep going, and the pop-up closes as Keep going once you pass the closure or
ride about 650 ft [200 m] on. Closures already on the route when you pressed Start ride are not asked about again.</li>""", 1),
],
    "stress": [
    ("""<li>The first source that rates a road wins: community corrections, then a local agency, then the state
agency, then RouteMaker's own formula.</li>""",
     """<li>The first source that rates a road wins: an approved correction, then a local agency, then the state
agency, then RouteMaker's own formula. Corrections include the owner's review's own reasoned ratings, so where one
is approved it outranks the agency's level.</li>""", 1),
],
}
# v0.26.0: learning from each ride (#1184); Montgomery County DOT closures and park agencies' trail alerts (#1189).
_V260E = {"using": [
    ("""Save to Favorites</strong> for the ride's destination, unless it is Home or already saved.""",
     """Save to Favorites</strong> for the ride's destination, unless it is Home or already saved.
Two lines under the figures help us learn from the ride. <strong>Anything feel different from its rating?</strong>
lists up to 6 streets you rode, longest first, each at least 0.1 mi [160 m] (our defaults, not measured), with its
level, and opens the short suggestion form on the one you pick. If you pressed Go round, "You marked a road closed."
comes with <strong>Send for review</strong>, which sends each road as a Closed report for a reviewer to confirm.
Only the road and the day are sent, and nothing leaves your phone until you press a button.""", 1),
],
    "routing": [
    ("""Montgomery County, Howard County and Baltimore
City do not post there.</li>""",
     """Howard County and Baltimore City do not post there.
Montgomery County keeps its own copy, with the same fields, which is read every 15 minutes and routed around the
same way.</li>""", 1),
    ("""whole days, from its first day to its last, then drops out by itself.</li>""",
     """whole days, from its first day to its last, then drops out by itself.</li>
<li><strong>Other park agencies' trail alerts</strong>: NOVA Parks (the W&amp;OD Trail), the C&amp;O Canal National
Historical Park (by towpath milepost) and Anne Arundel County Recreation and Parks (the B&amp;A Trail) post trail
closures only as words. A script lists new ones for a person to read, and a closure the owner's rule takes in is
routed around for whole days, from its first day to its last, naming its agency and linking its alert. Montgomery
Parks, Arlington and Prince George's have no page a script can read yet.</li>""", 1),
],
    "how-it-works": [
    ("""Fairfax County Park Authority park alerts, Maryland's county and town closures""",
     """Fairfax County Park Authority and other park agencies' trail alerts, Maryland's county and town closures,
Montgomery County's own road closures""", 1),
],
    "architecture": [
    ("""<tr><th scope="row">MPD</th><td>Every 15 minutes</td>""",
     """<tr><th scope="row">Montgomery County DOT road closures</th><td>Every 15 minutes</td><td>Closures on Montgomery County's roads, which it does not post to the state's Reporter</td></tr>
<tr><th scope="row">MPD</th><td>Every 15 minutes</td>""", 1),
    ("""<tr><th scope="row">DDOT TOPS permits</th>""",
     """<tr><th scope="row">NOVA Parks, the C&amp;O Canal and Anne Arundel trail alerts</th><td>By hand: a script lists new items, a reviewer reads each one, and closures the owner's rule takes in ship in the next release</td><td>Trail closures in those parks</td></tr>
<tr><th scope="row">DDOT TOPS permits</th>""", 1),
],
    "acknowledgements": [
    ("""<tr><th scope="row"><a href="https://hsema.dc.gov/">DC HSEMA (AlertDC)</a></th>""",
     """<tr><th scope="row">Montgomery County DOT road closures</th><td>Road closures on Montgomery County's roads</td><td>Public county map service, no licence stated</td></tr>
<tr><th scope="row">Park agency trail alerts: <a href="https://www.novaparks.com/">NOVA Parks</a>, <a href="https://www.nps.gov/choh/planyourvisit/conditions.htm">C&amp;O Canal towpath conditions</a> and <a href="https://www.aacounty.org/recreation-parks/about-us/closings-cancellations">Anne Arundel County Recreation and Parks</a></th><td>Trail closures, read by hand from their alerts</td><td>Public notices; the C&amp;O's are public domain</td></tr>
<tr><th scope="row"><a href="https://hsema.dc.gov/">DC HSEMA (AlertDC)</a></th>""", 1),
],
}
# v0.26.0, #1197 (Send feedback, the status line, the battery line) and #1192 (the offline way back).
_V260F = {
    "using": [
        ("new version is ready, a line says so with Reload; it never interrupts a ride.</li>\n",
         """new version is ready, a line says so with Reload; it never interrupts a ride.</li>
<li><strong>When something is down,</strong> a line at the top of Go and Plan says so, such as "Updating. Back in a
few minutes." or "Route planning is down right now." It is checked when the app opens or comes back to the front, or a
plan fails, and every minute while it shows (our default). It is not shown while you are offline.</li>
<li><strong>Send feedback</strong> (under About, and in the Beta note): say what happened, in 3 to 2,000 characters,
with no account needed. It goes to the owner on Discord with the app version, browser, ride type, language, Go or
Plan, and web or Android app ("Sent with the app version, browser and ride type. Never where you are."); RouteMaker's server keeps no copy.</li>
""", 1),
        ("<li>Locked-screen cues, the ride notification and the buzzes:",
         """<li>At a Start ride, if the phone saves battery on RouteMaker and its maker is known
to stop apps mid-ride, a line says "Your phone may stop RouteMaker during a ride." Its button, <strong>Set battery to
Unrestricted</strong>, opens the app's settings, where you set its battery use to Unrestricted. Shown once (our
default).</li>
<li>Locked-screen cues, the ride notification and the buzzes:""", 1),
        ("its nearest point ahead, as it does after Keep going and on a fixed route.</li>",
         """its nearest point ahead, as it does after Keep going and on a fixed route. From the next map rebuild, the
roads within about a mile [1.6 km] of the route are fetched at Start ride too and kept for the ride only, so with no
signal the phone finds a rough way back with its turns ("No signal: a rough way back to your route, found
offline."); it is planned again properly once the signal returns.</li>""", 1),
    ],
}


_V260G = {
    "routing": [
        ("""narrower than 4.9 ft [1.5 m]. Cargo Bike and Tandem can then use trails such as the Riverwalk, and narrow gaps keep
their charge.</li>""",
         """narrower than 4.9 ft [1.5 m]. Cargo Bike and Tandem can then use trails such as the Riverwalk, and narrow gaps keep
their charge.</li>
<li id="barriers"><strong>Barriers on Cargo Bike and Tandem.</strong> Once RouteMaker's list of barriers is filled in, a
Cargo Bike or Tandem route that crosses a stile, kissing gate, turnstile, steps or a gap mapped narrower than 3.3 ft
[1.0 m] is planned again round it, up to 4 times (our default), even where the way round is busier or longer. One
within about 80 ft [25 m] of the start, a stop or the end stays. If one is still in the way the route says so ("No way
round found: stile on this route. A cargo bike or tandem may not get through."); otherwise it lists the barriers it
crosses ("On this route: gate, bollard ×2 (width not mapped)."). A width that isn't mapped is said as not mapped, never
as clear. The map marks each with an octagon: red where a cargo bike or tandem cannot pass, amber otherwise. Only these
two ride types show the line and the marks (the owner's choice).</li>""", 1),
    ],
    "ride-types": [
        ("""so a tandem route can use a trail with one. Each change of street""",
         """so a tandem route can use a trail with one. Like Cargo Bike, it plans round stiles, kissing gates, turnstiles,
steps and gaps too narrow to pass, and marks them on the map, once the list of barriers is filled in
(<a href="/about/routing.html#barriers">Barriers</a>). Each change of street""", 1),
        ("""and stronger avoidance of rough surfaces. Choose carrying cargo""",
         """and stronger avoidance of rough surfaces. It plans round stiles, kissing gates, turnstiles, steps and gaps too
narrow to pass, and marks them on the map, once the list of barriers is filled in
(<a href="/about/routing.html#barriers">Barriers</a>). Choose carrying cargo""", 1),
    ],
}

# v0.26.0: the loop by distance (#1193, #1215), Fewer turns and All paved with each route's turn figures (#1200),
# the turn charge at every setting (#1207), Metro lines named beside their dots (#1214).
_V260H = {
    "using": [
        ("""<strong>Reverse</strong> rides the stops the other way round.</li>
""",
         """<strong>Reverse</strong> rides the stops the other way round.</li>
<li><strong>Loop by distance:</strong> with Loop on and only the start placed, type a <strong>Distance</strong> (3 to
100 mi [5 to 160 km]; it starts at 20 mi [32 km] the first time, then at the last distance you used, both our
defaults) and press <strong>Find loops</strong>. RouteMaker
tries triangle-shaped loops in six directions and keeps up to three, each read as "Heads north" and so on with its
length, climb and how much of it is quiet (traffic stress 1 or 2). The best is planned at once; pick another shape
to plan that one. Undo goes back to the start alone. The planned loop is an ordinary route with two via points, so
it saves, shares and exports like any other. Plan only (the owner's choice). The start, the distance and your
settings are sent to plan it; the server keeps nothing, and this device remembers the last distance. Not on Mass
Ride, Bikeshare, transit ride types or Run. While this box shows, Ride settings' Target distance is hidden.</li>
""", 1),
        ("""<li><strong>Route choice:</strong> beside your route, Go can draw <strong>More direct</strong> and
<strong>Trailmaxxed</strong>, each with how much time or busy riding it saves or adds.""",
         """<li><strong>Route choice:</strong> beside your route, Go can draw <strong>More direct</strong> and
<strong>Trailmaxxed</strong>, and after them <strong>Fewer turns</strong> and <strong>All paved</strong> (Plan shows
only these two, under Other routes), each with how much time or busy riding it saves or adds. Fewer turns is
looked for when a route has 6 or more turns and shown only when it has at least 3 and a quarter fewer; All paved is
shown only when it takes at least 0.1 mi [160 m] of unpaved riding off (both our defaults). Neither is offered on
transit ride types, Bikeshare, Mass Ride, Rebalance Ride or Run, nor Fewer turns where turns already count 30
seconds, nor All paved on Road Bike. Picking one keeps it for that ride's re-plans; it is never a setting or in a
link.""", 1),
        ("""<li><strong>A transit trip in Go</strong> fits one screen: when you would arrive, the trip's legs as one strip of
icons and minutes,""",
         """<li><strong>A transit trip in Go</strong> fits one screen: when you would arrive, the trip's legs as one strip of
icons and minutes (the words in the app's language; a Metro line keeps its own name, such as "Red Line", beside its
colored dot, so color is never the only cue),""", 1),
        ("""<strong>Other routes</strong> (up to three
more at the top of the traffic slider)""",
         """<strong>Other routes</strong> (up to three
more, planned at the top of the traffic slider or, for Fewer turns and All paved, at your own setting; each with
its turns, waiting at lights and stops, and unpaved miles)""", 1),
        ("""<p>Under the route are its folds: <strong>Elevation and climbs</strong>""",
         """<p><strong>Stress and facilities</strong> also gives the route's <strong>Turns</strong>, its <strong>Waiting at
lights and stops</strong> (part of the moving time) and, from 0.05 mi [80 m], <strong>Unpaved</strong>. These
figures and Other routes' lines are in English for now.</p>
<p>Under the route are its folds: <strong>Elevation and climbs</strong>""", 1),
    ],
    "routing": [
        ("""<li><strong>Turns</strong>: each change of street costs time, 5 seconds on most ride types and 30 on Group Ride, Mass Ride, Fast, Road Bike and Tandem.</li>""",
         """<li><strong>Turns</strong>: each change of street counts when choosing a route, though it adds nothing to the
time shown: 15 seconds on most ride types at every traffic setting (the owner's choice, 2026-11-12; the 15 seconds is
our default, unmeasured), and 30 on Group Ride, Mass Ride, Fast, Road Bike and Tandem, or with
<strong>Fewer turns</strong> picked. On the route scorecard's 38 test trips it cut turns by 4% at the Default setting with no
more LTS 4, and by 7% near the busy end of the slider (25, near where Fast starts) for 1.7 mi more LTS 4 in all.</li>""", 1),
    ],
    "ride-types": [
        ("""(each change of street costs 30
seconds, against 5 on Default)""",
         """(each change of street counts 30
seconds when choosing a route, against 15 on Default)""", 1),
    ],
}

if common.V260:
    for _k, _v in _V260C.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V260.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V260B.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V260D.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V260E.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V260F.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V260G.items():
        FIXES.setdefault(_k, []).extend(_v)
    for _k, _v in _V260H.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.26.1 (#1253, #1256): closed-site names only close in (zoom 13; "No public access" from 14), every piece of a
# site named, a small piece from zoom 15; every named green place named (cemeteries, golf courses from zoom 15).
_V261 = {"routing": [
    ("""and names each one of about 0.1 sq mi
[0.25 km²] or more with "No public access" (our default).""",
     """and, zoomed in, names each piece of
one: a piece of about 0.1 sq mi [0.25 km²] or more from about a neighborhood's view, with "No public access" under it
one step closer, and a smaller piece, such as the Marine Barracks' blocks, only close in (our defaults). Zoomed out
to the whole city, the hatch alone shows them.""", 1),
],
    "using": [
    ("""are shaded grey with a hatch, and the bigger ones are named with "No public access".""",
     """are shaded grey with a hatch and, zoomed in, named with "No public access".""", 1),
    ("""Big parks, such as
Rock Creek Park and Greenbelt Park, are named on the map.</li>""",
     """Every named green place is named on
the map: big parks such as Rock Creek Park from further out, cemeteries, smaller parks and golf courses close in.</li>""", 1),
],
    "accessibility": [
    ("""A closed site's name has "No public access" under it.""",
     """A closed site's name has "No public access" under it, and both show only zoomed in.""", 1),
    ("""Big parks and nature reserves, such as Rock Creek Park and
Greenbelt Park, are named in green over the neighborhood names and under the town names, from the zoom the map
first shows them.""",
     """Parks, nature reserves, woods, cemeteries and other green places, such as
Rock Creek Park, Druid Hill Park and Arlington National Cemetery, are named in green over the neighborhood names and
under the town names, the bigger ones from further out and the smaller only close in; golf courses only close in.""", 1),
]}
if common.V261:
    for _k, _v in _V261.items():
        FIXES.setdefault(_k, []).extend(_v)


def apply(name, html):
    if not common.V153:
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html

# v0.27.0: the road panel (#1258, #1259), the data's age in About (#1237), Keep to compare and the ride's ending
# (#1238), the connector's "why" and prompts (#1234), protest closures (#1252).
_V270 = {
    "using": [
        ("""<li><strong>Road info</strong>: the road's name, its stress level and why, in words, its speed and whether
bikes may ride it.</li>
<li><strong>Use this spot:</strong> <strong>Set as start</strong>, <strong>Add as stop</strong> (it asks for a name) or <strong>Set as end</strong>, or <strong>Set as Home</strong> and, signed in, <strong>Save to Favorites</strong>.</li>""",
         """<li><strong>The level</strong> leads, large and in the map's own color ("LTS 3, For experienced cyclists"), with
why in plain words under it, such as "Bikes share the lane with two lanes of traffic each way at 25 mph and about
24,100 vehicles a day."</li>
<li><strong>How sure it is:</strong> "Strong evidence: 4 of 5 from records", or Some or Thin evidence, with a filled
mark for each fact from a record and a hollow one for each estimate (our defaults, unmeasured).</li>
<li><strong>What the level rests on:</strong> one line per fact, each with its source (and year, where the record has
one) and an (i) note: speed
limit, traffic, through lanes, bike lane, shoulder, bike lane width, parking beside the lane, and the setting, such
as "Suburban: about 1,600 people and about 390 jobs within half a mile of a spot here" (from the 2020 Census and the
Census Bureau's job counts, once loaded). The band is a label only; whether the road is urban or rural, from Census
urban areas, is what the level reads, and until the counts are loaded the line says just Urban or Rural. In DC, pavement from DDOT's survey
shows too, from the next map rebuild; it does not change the level either. Paths and trails have no facts.</li>
<li><strong>Use this spot:</strong> <strong>Set as start</strong>, <strong>Add as stop</strong> (it asks for a name) or
<strong>Set as end</strong> and, signed in, <strong>Save to Favorites</strong>. Home is set from the Home sheet.</li>""", 1),
        ("""<li><strong>Send feedback</strong> (under About, and in the Beta note):""",
         """<li><strong>About</strong> also says how old the data is, such as "Map data from Nov 10, 2026. Places and racks from
Oct 9, 2026." The places, water, food and mapped racks are refreshed after each map rebuild and reach the app with its
next update; the date is the oldest of them.</li>
<li><strong>Send feedback</strong> (under About, and in the Beta note):""", 1),
        ("""stop, and the ride comes back. Untick <strong>Loop</strong> for a ride that ends somewhere else, or""",
         """stop, and the ride comes back. Three choices say how the ride ends: <strong>One way</strong>,
<strong>Loop</strong> (back a different way where there is one) and <strong>Out and back</strong> (back the same way;
not on Run). Choose One way for a ride that ends somewhere else, or""", 1),
        ("""<h3>Reading the route</h3>
""",
         """<h3>Reading the route</h3>
<p><strong>Keep to compare</strong> keeps the route on the map, dashed. Change the plan and route again, and a table
sets the kept route beside the new one: time, distance, climb, busy roads, heavy traffic, stressful junctions,
turns, waiting at lights, unpaved, and paths and protected lanes (a row that is zero on both is left out), with
the better side marked. <strong>Use kept route</strong> brings it
back and keeps the other to compare; <strong>Stop comparing</strong> drops it. Nothing is sent: the kept route stays
on your device.</p>
""", 1),
    ],
    "routing": [
        ("""A crash or fire that closes one junction closes the junction itself.</li>""",
         """A crash or fire that closes one junction closes the junction itself. A closure for a protest, march, rally or
vigil, with no word of violence, is an ordinary closure: its streets are avoided with no ring round it (the owner's
choice). Like a police item, one with no end of its own still drops off after 3 hours.</li>""", 1),
    ],
    "acknowledgements": [
        ("""quoted in the Why line of a street with no traffic count""",
         """quoted in the Why line of a street with no traffic count, and, with the 2020 Census's people, the road panel's
Setting line""", 1),
    ],
    "assistants": [
        ("""<li><strong>Changes in between.</strong>""",
         """<li><strong>Calls sent together.</strong> An assistant that sends several requests at once has their place
searches wait their turn, about 4 seconds in all per request (our default), and a busy route planner is waited out
once, up to 30 seconds; past that it is told to try again shortly.</li>
<li><strong>Changes in between.</strong>""", 1),
        ("""<p>Ask in your own words, look at the draft in the app, ask for changes, and say save when it is right.
The assistant chooses the ride type and settings that fit what you ask, and you can name them yourself.</p>""",
         """<p>Ask in your own words, look at the draft in the app, ask for changes, and say save when it is right.
The assistant chooses the ride type and settings that fit what you ask, and you can name them yourself.
Assistants that offer ready-made prompts list five: <strong>Plan a commute</strong>, <strong>Family trail
ride</strong>, <strong>Loop of N miles</strong>, <strong>Bike plus Metro</strong> and <strong>Plan a mass
ride</strong>. A one-way bike route of up to 25 mi between its points (in straight lines) also says why it goes the way it
does, when there is time for the extra plan: how much longer it is than Fast's route
through the same points, how many fewer busy miles, and up to three busy roads it leaves, such as "leaves Georgia
Avenue (LTS 4) for the Metropolitan Branch Trail". That plans the same points once more on the server.</p>""", 1),
    ],
}
if common.V270:
    for _k, _v in _V270.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.0: route surface at a glance (#1264).
_V270B = {
    "using": [
        ("""lights and stops</strong> (part of the moving time) and, from 0.05 mi [80 m], <strong>Unpaved</strong>. These
figures and Other routes' lines are in English for now.</p>""",
         """lights and stops</strong> (part of the moving time) and its <strong>Surface</strong>: "All paved", or the paved,
gravel and dirt miles, from 0.05 mi [80 m] of unpaved riding, and the miles whose surface isn't mapped where they are
a tenth or more of the route (our defaults). These figures and Other routes' lines are in English for now.</p>""", 1),
        ("""route rides, such as "Mostly calm · 1.1 mi on paths and protected lanes · busy road for 0.2 mi", over a bar of its""",
         """route rides, such as "Mostly calm · 1.1 mi on paths and protected lanes · busy road for 0.2 mi", with the gravel
and dirt miles added where it has 0.05 mi [80 m] or more of unpaved riding (Plan's line too), over a bar of its""", 1),
    ],
}
if common.V270:
    for _k, _v in _V270B.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.0: Check a route (#1233), Plan only, on a route that follows an opened file.
_V270C = {
    "using": [
        ("""put back on the road at that corner, so a plain corner is not drawn as a road crossing.</li>
</ul>""",
         """put back on the road at that corner, so a plain corner is not drawn as a road crossing.</li>
<li><strong>Busiest stretches</strong> (Plan, on a route that follows the opened file): up to three stretches of
LTS 3 or busier by our ratings, worst first, where busier and longer counts more (each half level up doubles a
mile's weight; busy sections within a tenth of a mile [160 m] are one stretch). Each line gives the street, its
length and its level at worst; press it to show the stretch and its calmer way on the map. Under it, a calmer
way round, planned on your ride type at the calmest traffic setting between points about 500 ft [150 m] outside
the stretch, drawn dashed green, with how much longer it is. None is offered where nothing nearby is calmer, or
where it would be more than twice as long as the stretch plus a mile [1.6 km]. <strong>Use this way</strong> (the
owner's choice) puts it into the route and plans it at once, and a download is then the route with it; Undo takes
it out, then press Update route. All these numbers are our defaults, not measured.</li>
</ul>""", 1),
    ],
}
if common.V270:
    for _k, _v in _V270C.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.0: Leave at, a day and start time in Plan's When (#1239). Go and rides plan for now.
_V270D = {
    "using": [
        ("""Sunday from 6 PM, so roads closed to cars at weekends are planned with cars then.</li>""",
         """Sunday from 6 PM, so roads closed to cars at weekends are planned with cars then. In Plan only, and not on the
share-bike types, <strong>Leave at</strong> plans for a day and start time from now to a year ahead (the next whole
hour at first, our default): that moment's ride time, the closures in force then, transit times and daylight. Go,
Start ride, Best order and the nearest places always plan for now, and the time is never kept in a link or a saved
route.</li>""", 1),
        ("""shown for a bikeshare trip, or when the <strong>When</strong> chosen isn't the time it is now, such as Weekend on a Tuesday
(<strong>Now</strong> always is).</li>""",
         """shown for a bikeshare trip, or when the <strong>When</strong> chosen isn't the time it is now, such as Weekend on a Tuesday
(<strong>Now</strong> always is). With Plan's <strong>Leave at</strong> it is for leaving then, and a screen reader
hears that day and time too.</li>""", 1),
        ("""about an hour of arriving, worked out on your device""",
         """about an hour of arriving (leaving at Plan's <strong>Leave at</strong> time when one is set), worked out on your device""", 1),
    ],
}
if common.V270:
    for _k, _v in _V270D.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.0: sign in with Discord, Google or Apple, linked to one account (#1270).
_V270E = {
    "using": [
        ("""(<strong>Sign in with Discord</strong> first when you are signed out, <strong>Open GPX file</strong>, then your""",
         """(<strong>Sign in</strong> first when you are signed out, <strong>Open GPX file</strong>, then your""", 1),
        ("""signed in it offers <strong>Sign in with Discord</strong> (where available; your plan is kept) or""",
         """signed in it offers <strong>Sign in</strong> (where available; your plan is kept) or""", 1),
        ("""opens a short list. Not signed in, <strong>Sign in with Discord</strong> comes first (where""",
         """opens a short list. Not signed in, <strong>Sign in</strong> comes first (where""", 1),
        ("""<li><strong>Account:</strong> <strong>Sign in with Discord</strong> keeps My Go, starred ride types and
saved routes with your account.""",
         """<li><strong>Account:</strong> <strong>Sign in</strong> keeps My Go, starred ride types and
saved routes with your account. It opens a choice of Discord, Google or Apple, each where it is set up (in the
Android app, Discord only); with Discord alone the button reads <strong>Sign in with Discord</strong>. From Google
or Apple RouteMaker keeps only a keyed account number: no name, e-mail or token. Where there is a choice,
<strong>Sign-in methods</strong> links more of them to the same account, or unlinks one; an account always
keeps at least one.""", 1),
    ],
    "assistants": [
        ("""itself, you sign in to RouteMaker with Discord as usual and choose Allow, and the app gets a token for""",
         """itself, you sign in to RouteMaker as usual and choose Allow, and the app gets a token for""", 1),
        ("""<li>Choose <strong>Connect</strong>. RouteMaker's sign-in opens: sign in with Discord as usual and""",
         """<li>Choose <strong>Connect</strong>. RouteMaker's sign-in opens: sign in as usual and""", 1),
    ],
}
if common.V270:
    for _k, _v in _V270E.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.0: tap a barrier's mark to go around it (#1271).
_V270F = {
    "routing": [
        ("""as clear. The map marks each with an octagon: red where a cargo bike or tandem cannot pass, amber otherwise. Only these
two ride types show the line and the marks (the owner's choice).</li>""",
         """as clear. The map marks each with an octagon: red where a cargo bike or tandem cannot pass, amber otherwise. Only these
two ride types show the line and the marks (the owner's choice). Tap an amber mark for its card ("Width not mapped: it
may be too narrow for your bike." or "Check it fits your bike.") and <strong>Go around</strong>, which plans the route
again round it (up to 20 a plan, our default). It then shows as a hollow octagon with <strong>Undo: go through
it</strong>, or stays red with "No way round found." The choice is for this plan only, never in a link.</li>""", 1),
    ],
}
if common.V270:
    for _k, _v in _V270F.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.0: the release review's consistency fixes (long calm search #1231, sign-in #1270, usage totals #1261/#1273,
# phone in a pocket #1236, map for no signal #1232/#1265, road panel sources #1258).
_V270G = {
    "architecture": [
        ("""slow everyone else. Trips over about 19 mi [30 km] are refined leg by leg.""",
         """slow everyone else. The calm search runs on a trip in one piece up to 37 mi [60 km]; only Trailmaxxing at the
top of the traffic slider is refined leg by leg past 19 mi [30 km].""", 1),
        ("""<li><strong>Privacy:</strong> signed-out plans are never stored; sign-in is through Discord and keeps no
Discord token.""",
         """<li><strong>Privacy:</strong> signed-out plans are never stored; sign-in is through Discord, Google or Apple
and keeps no token (from Google or Apple only a keyed account number). Usage is counted as anonymous daily
totals: a day, a tool's name and a number, with no route, place, account or address.""", 1),
        ("""has a thin Android shell for rides, signs in through Discord without keeping a token, and""",
         """has a thin Android shell for rides, signs in through Discord, Google or Apple without keeping a token, and""", 1),
        ("""<li><strong>Accounts.</strong> Sign-in uses Discord with the narrowest permission (your user id).
RouteMaker exchanges the sign-in code once and keeps no Discord token.</li>""",
         """<li><strong>Accounts.</strong> Sign-in uses Discord with the narrowest permission (your user id), or, where
they are set up, Google or Apple through OpenID Connect, asking for nothing past the sign-in itself (Google's
<code>openid</code> scope; no scope for Apple). RouteMaker exchanges the
sign-in code once (for Google at oauth2.googleapis.com, for Apple at appleid.apple.com) and keeps no token; from
Google or Apple it keeps only the account's subject, keyed with HMAC. Sign-in methods links them to one
account.</li>
<li><strong>Usage totals.</strong> The server adds one to a daily count per tool used (routes planned, searches,
rides started, connector tools): each row is a day, a tool's name and a number, with no route, place, account,
internet address or time of day. Connector calls marked as tests and ride links are not counted.</li>""", 1),
    ],
    "accessibility": [
        ("""voice</strong>, <strong>Screen reader + voice</strong>, or <strong>Neither (on screen only)</strong>. Cues never move
focus.</li>""",
         """voice</strong>, <strong>Screen reader + voice</strong>, or <strong>Neither (on screen only)</strong>. Cues never move
focus.</li>
<li><strong>For a phone in a pocket</strong> (our defaults, no switch): the app voice plays one short beep before
a turn's cue and two lower ones before "off route" (in the Android app also for a screen reader with the phone
locked). At a turn the phone buzzes once, long, for left, bear left or a U-turn, and twice, short, for right or bear
right (not with Neither; the Android app skips it on a phone set to silent; an iPhone browser cannot buzz). When GPS is weak while you
ride the line, turns are still said for up to 30 seconds as estimates, such as "In about 500 feet, turn left" and
"About here: turn left", then pause until a good fix.</li>""", 1),
        ("""<li>The latest cue is shown in a silent notification, so TalkBack doesn't say each cue twice.</li>""",
         """<li>The lock screen shows a turn card: the next turn's distance counting down, its street, and the turn after
it, such as "Then in 0.3 mi · Right". It makes no sound of its own, and TalkBack reads it once, not at each
update. Off route it says "Off the planned route."</li>""", 1),
    ],
    "using": [
        ("""<li><strong>Avoid stairs on walks</strong> (Settings, Riding) keeps""",
         """<li><strong>Map for no signal</strong> (Settings, Riding; from the next map rebuild) downloads the whole road network of one area
(Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, the rest of the map, or
everything), kept on this phone or computer, so with no signal a ride finds its way back to the route anywhere in it. One area
at a time (our default); it updates when the map does. Map data only, nothing about you.</li>
<li><strong>Avoid stairs on walks</strong> (Settings, Riding) keeps""", 1),
        ("""offline."); it is planned again properly once the signal returns.</li>""",
         """offline."); it is planned again properly once the signal returns. From the same rebuild, an area downloaded in
<strong>Map for no signal</strong> (Settings, Riding) does the same beyond that mile.</li>""", 1),
    ],
    "acknowledgements": [
        ("""<td>Urban areas (for default speeds) and counties (for change reports)</td>""",
         """<td>Urban areas (for default speeds), counties (for change reports), and 2020 blocks' people and homes
(for the road panel's Setting line)</td>""", 1),
        ("""<td>A small extra cost on rough DC streets</td>""",
         """<td>A small extra cost on rough DC streets, and the road panel's Pavement line</td>""", 1),
    ],
}
if common.V270:
    for _k, _v in _V270G.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: Map for no signal is a popout (download or delete one area or all, what is on the phone, a map of the
# areas), and the areas follow the Potomac and county lines (thread "Redesign offline map downloads", 2026-11-15).
_V280A = {
    "using": [
        ("""downloads the whole road network of one area
(Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, the rest of the map, or
everything), kept on this phone or computer, so with no signal a ride finds its way back to the route anywhere in it. One area
at a time (our default); it updates when the map does. Map data only, nothing about you.</li>""",
         """says what is on this phone or computer; <strong>Manage</strong>
opens a map of the areas (Inside the Beltway, Northern Virginia, Northwest exurbs, Baltimore and suburbs, Southern
Maryland), where you download or delete one area or all of them. With no signal, a ride finds its way back to the route
anywhere in a downloaded area. Each updates when the map does. Map data only, nothing about you.</li>""", 1),
    ],
    "acknowledgements": [
        ("""<td>Urban areas (for default speeds), counties (for change reports), and 2020 blocks' people and homes
(for the road panel's Setting line)</td>""",
         """<td>Urban areas (for default speeds), counties (for change reports), state and county lines (for the
areas of Map for no signal), and 2020 blocks' people and homes (for the road panel's Setting line)</td>""", 1),
    ],
}
if common.V271:  # shipped in the v0.27.1 patch
    for _k, _v in _V280A.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.1 (#1290): LTS 1, 1.5 and 2 as modest tiebreakers on every ride, at every calm rate.
_V271B = {
    "ride-types": [
        ("Standard, for most ride types: LTS 2 0, LTS 3 1", "Standard, for most ride types: LTS 2 0.03, LTS 3 1", 2),
        ("Mountain Bike: LTS 3 1, LTS 4 8, Avoid 16.", "Mountain Bike: LTS 2 0.03, LTS 3 1, LTS 4 8, Avoid 16.", 2),
    ],
    "stress": [
        ("""      Like LTS 3's extra cost, it fades to nothing at the slider's busiest end.</li>""",
         """      Like LTS 3's extra cost, it fades to nothing at the slider's busiest end.</li>
      <li>Every other ride but Novice and Nervous counts a mile of LTS 2 at 3% of what a
      mile of LTS 3 adds, and 1.5 at half that: enough to break a tie between routes
      that are otherwise alike (our default). It fades the same way.</li>""", 1),
    ],
}
if common.V271:
    for _k, _v in _V271B.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: Interval stretches, a Plan layer and the connector's intervals_near (#1304).
_V280C = {
    "using": [
        ("""<li>In Plan, also <strong>Scenic</strong> and <strong>Potential closures</strong>, both off by default. Neither
changes the route.</li>""",
         """<li>In Plan, also <strong>Scenic</strong> and <strong>Potential closures</strong>, both off by default. Neither
changes the route.</li>
<li>In Plan, <strong>Interval stretches</strong> (off by default, kept on this device) glows pink under the stress
line on stretches of a mile [1.6 km] or more (our default) for an interval effort: no signal, stop or give-way sign,
barrier or railway crossing, no busy road (LTS 3 or higher) crossing it, no sharp turn, and flat or uphill. Arrows
mark one that holds one way only. LTS 4 and Avoid roads are never one. It changes no route.</li>""", 1),
    ],
    "assistants": [
        ("""<p>The assistant has twenty-two tools,""", """<p>The assistant has twenty-three tools,""", 1),
        ("""<tr><th scope="row"><code>closures_near</code></th>""",
         """<tr><th scope="row"><code>intervals_near</code></th><td>Lists the Interval stretches near a point (3 mi [5 km]
unless asked, up to 15 mi [24 km]): unbroken stretches of a mile or more, flat or uphill, quiet and paved unless
asked otherwise, with each one's minutes at a pace (18 mph unless asked); with a length of effort, those long enough
for it, longest first.</td></tr>
<tr><th scope="row"><code>closures_near</code></th>""", 1),
    ],
}
if common.V272:  # shipped in the v0.27.2 patch
    for _k, _v in _V280C.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.27.3 (#1312, #1313): a re-route leaves out the next stop once passed within 50 m, and sends via points at the
# planned line's place; (#1314) Interval stretches beside Climbs, the section "Trails, terrain and training" in Plan;
# (#1310) a jog along one trail with no junction at its corners is said.
_V273A = {
    "using": [
        ("""it keeps every stop and every via point still ahead; a via point you
rode past beside the line counts as passed, so you are never sent back to touch it.""",
         """it keeps every stop and every via point still ahead, except the next one if you came within about
165 ft [50 m] of it and rode on: that counts as reached, so you are never sent back to touch it. Each via point is sent
where your planned route passed it, so the new route keeps the trail you planned even with a road right beside it.""", 1),
        ("""<li><strong>Trails and terrain</strong>: trail ratings, climbs and topo lines; see""",
         """<li><strong>Trails and terrain</strong> (in Plan, <strong>Trails, terrain and training</strong>, which adds
Interval stretches beside Climbs): trail ratings, climbs and topo lines; see""", 1),
        ("""<li>In Plan, <strong>Interval stretches</strong> (off by default, kept on this device) glows pink""",
         """<li>In Plan, <strong>Interval stretches</strong>, under Trails, terrain and training beside Climbs (off by
default, kept on this device), glows pink""", 1),
        ("""Places to see, and Trails and terrain. Plan also has Scenic and Potential closures,""",
         """Places to see, and Trails and terrain (in Plan, Trails, terrain and training, with interval stretches). Plan
also has Scenic and Potential closures,""", 2),
    ],
    "trails": [
        ("""<p>All three layers are under Layers, Trails and terrain, for every ride type.""",
         """<p>All three layers are under Layers, Trails and terrain (in Plan, Trails, terrain and training, where
Interval stretches sits beside Climbs), for every ride type.""", 1),
    ],
    "routing": [
        ("""adding
up to more than 60 degrees, is said as one.""",
         """adding
up to more than 60 degrees, is said as one. A sideways step along one trail, right then left within about 50 to 130 ft
[15 to 40 m], is said as its two turns even where no other way meets it (the Metropolitan Branch Trail at Aspen
Street).""", 1),
    ],
}
if common.V273:
    for _k, _v in _V273A.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: Interval stretches count by minutes, not miles; Plan's Show intervals from (#1322).
_V280I = {
    "using": [
        ("""line on stretches of a mile [1.6 km] or more (our default) for an interval effort: no signal, stop or give-way sign,
barrier or railway crossing, no busy road (LTS 3 or higher) crossing it, no sharp turn, and flat or uphill. Arrows
mark one that holds one way only. LTS 4 and Avoid roads are never one. It changes no route.</li>""",
         """line on stretches of 3 minutes or more at 18 mph on the flat (the owner's choice; a climb slows the pace, so
it needs less ground) for an interval effort: no signal, stop or give-way sign, gate or railway crossing, no busy
road (LTS 3 or higher) crossing it, no sharp turn, and flat or uphill. Bollards and blocks are ridden through and
counted. The pink deepens with the minutes, from pink through magenta to plum (pink to lavender on the dark map), in
five bands the key lists: 3 to 5, 5 to 8, 8 to 12, 12 to 20 and 20 or more. Arrows mark one that holds one way only.
LTS 4 and Avoid roads are never one. With it on, <strong>Show intervals from</strong> picks 3, 5, 8, 12 or 20 minutes,
kept on this device. With a mouse, resting on a stretch shows a card: its length, rise and grade, about how many
minutes at 18 mph, which way it holds, and any bollards, then its elevation profile. It changes no route.</li>""", 1),
    ],
    "assistants": [
        ("""unless asked, up to 15 mi [24 km]): unbroken stretches of a mile or more, flat or uphill, quiet and paved unless""",
         """unless asked, up to 15 mi [24 km]): unbroken stretches of 3 minutes or more at 18 mph (less ground up a climb), flat or uphill, quiet and paved unless""", 1),
    ],
}
if common.V280:
    for _k, _v in _V280I.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: intervals_near gives bollards; no_bollards (#1328).
_V280J = {
    "assistants": [
        ("""asked otherwise, with each one's minutes at a pace (18 mph unless asked); with a length of effort, those long enough
for it, longest first.</td></tr>""",
         """asked otherwise, with each one's minutes at a pace (18 mph unless asked) and the bollards it rides through
(<code>no_bollards</code> leaves those out); with a length of effort, those long enough for it, longest first.</td></tr>""", 1),
    ],
}
if common.V280:
    for _k, _v in _V280J.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: steep-grade marks on Cargo, Tandem and E-bike, marked only (#1331).
_V280K = {
    "routing": [
        ("""<h3 id="steep">Steep grades on Mass Ride and Novice and Nervous</h3>""",
         """<h3 id="steep">Steep grades</h3>""", 1),
        ("""The map marks each one (<a href="/about/using.html#layers">Layers</a>), and the route's announcement says how
many there are and names the steepest. No other ride type is changed.</p>""",
         """The map marks each one (<a href="/about/using.html#layers">Layers</a>), and the route's announcement says how
many there are and names the steepest. Cargo Bike and Tandem get the same marks, uphill and downhill, and E-bike
on descents only, but none of the three adds this price: their climbs and descents are already priced through
weight, assist and braking grade. Which ride types, and which way, are our defaults, unmeasured.</p>""", 1),
    ],
    "ride-types": [
        ("""<h3>E-bike</h3>
<p>Leaves out ways mapped as closed to e-bikes, starts the Hills slider at 12%, so a more direct route over a hill wins where it is quicker, and
times trips at an assisted 15 mph [24 km/h].</p>""",
         """<h3>E-bike</h3>
<p>Leaves out ways mapped as closed to e-bikes, starts the Hills slider at 12%, so a more direct route over a hill wins where it is quicker, and
times trips at an assisted 15 mph [24 km/h]. Descents past 5% are marked on the map, not avoided
(<a href="/about/routing.html#steep">Steep grades</a>).</p>""", 1),
        ("""<h3>Tandem</h3>
<p>For a bicycle built for two.""",
         """<h3>Tandem</h3>
<p>For a bicycle built for two. Grades past 5%, uphill or downhill, are marked on the map, not avoided, as on
Cargo Bike (<a href="/about/routing.html#steep">Steep grades</a>).""", 1),
        ("""<h3>Cargo Bike</h3>
<p>A long, heavy bike.""",
         """<h3>Cargo Bike</h3>
<p>A long, heavy bike. Grades past 5%, uphill or downhill, are marked on the map, not avoided
(<a href="/about/routing.html#steep">Steep grades</a>).""", 1),
    ],
    "using": [
        ("""and on Novice and Nervous, this section's key also has the route's <strong>steep grade</strong>
marks: a rounded orange square where the grade is over 5% and a red one over 8%, uphill or downhill,""",
         """and on Novice and Nervous, Cargo Bike, Tandem and E-bike, this section's key also has the route's <strong>steep grade</strong>
marks: a rounded orange square where the grade is over 5% and a red one over 8%, uphill or downhill (on E-bike,
downhill only),""", 1),
    ],
}
if common.V280:
    for _k, _v in _V280K.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: the 25-point ceiling lifted to 200 (Stephen, 2026-11-18: "remove this limit"), and a course whose cues
# it must keep are more than the device shows comes in parts (lib/course.ts courseParts).
_V280L = {
    "using": [
        ("Up to 25 points (a start, up to 3 stops and an end on Walk,", "Up to 200 points (a start, up to 3 stops and an end on Walk,", 1),
        ("taps add is below. Up to 25 points in all;", "taps add is below. Up to 200 points in all;", 1),
        ("""<li>Choose your bike computer (Any, Garmin Edge, Wahoo ELEMNT or Hammerhead Karoo) so the cues and the
course fit what it can hold.</li>""",
         """<li>Choose your bike computer (Any, Garmin Edge, Wahoo ELEMNT or Hammerhead Karoo) so the cues and the
course fit what it can hold. A route with more stops and warnings than the computer shows downloads in parts, a
file each, cut at a stop where one falls.</li>""", 1),
    ],
    "assistants": [
        ("Plans through 2 to 25 points (places,", "Plans through 2 to 200 points (places,", 1),
    ],
}
if common.V280:
    for _k, _v in _V280L.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0 (#1339): on the route, a stop the route reaches only later by a longer way (a cafe across a creek) is kept;
# a tight S-bend on a trail is not said as a jog.
_V280M = {
    "using": [
        ("""except the next one if you came within about
165 ft [50 m] of it and rode on: that counts as reached, so you are never sent back to touch it.""",
         """except the next one if you came within about
165 ft [50 m] of it and rode on: that counts as reached, so you are never sent back to touch it. On your route, the
route's own way to it has to be that short too, so a cafe across a creek that the route reaches later by a bridge is
kept.""", 1),
    ],
    "routing": [
        ("""is said as its two turns even where no other way meets it (the Metropolitan Branch Trail at Aspen
Street).""",
         """is said as its two turns even where no other way meets it (the Metropolitan Branch Trail at Aspen
Street). It needs a straight step between the two corners and the trail running on beside where it was, so a tight
S-bend is not said.""", 1),
    ],
}
if common.V280:
    for _k, _v in _V280M.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: the route's sentences (hazards, work zones, steep grades, climbs) in each of the 19 draft languages, and
# a Discord link under the language picker to report a wrong word (thread "Translate warnings and let natives fix
# phrases", 2026-11-18).
_V280L = {
    "using": [
        ("""The route's
own sentences from the server, such as the Directions and the hazard lines, stay in English, and where the phone
has no voice for the language (Amharic or Tigrinya on many phones) the cues are shown in the language and spoken in
English.</li>""",
         """The route's
own sentences from the server, such as the Directions and the hazard, work zone and steep grade lines, come in the
language too. Where the phone has no voice for the language (Amharic or Tigrinya on many phones), the cues are shown
in the language and spoken in English. Spot a wrong word? The note under the language picker links to our Discord.</li>""", 1),
    ],
    "accessibility": [
        ("""The other 19: Go, Ride, Roam and Settings, with Plan and the route's sentences in English,
and the cues spoken in English where the phone has no voice for the language;""",
         """The other 19: Go, Ride, Roam, Settings and the route's sentences, with Plan in English,
and the cues spoken in English where the phone has no voice for the language;""", 1),
    ],
}
if common.V280:
    for _k, _v in _V280L.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.28.0: Plan's keyboard shortcuts, the ? sheet and its off switch (#1336); Plan's chart docked under the map, click
# to center, pick a stretch and Try to avoid this stretch (#1338); saved routes' sketch and figures (#1337); Go's stress
# bar flies to the worst stretch (#1335); Ride mode's code on first use (#1333); winding paths left out of Interval
# stretches (#1343).
_V280N = {
    "using": [
        ("""Ctrl+Shift+Z or Ctrl+Y). They, <strong>Route</strong> and <strong>Clear</strong> (the bin) are on the bar over
the map; <strong>Reset</strong> is the planner's own button.</li>""",
         """Ctrl+Shift+Z or Ctrl+Y). They, <strong>Route</strong> and <strong>Clear</strong> (the bin) are on the bar over
the map; <strong>Reset</strong> is the planner's own button.</li>
<li><strong>Keyboard shortcuts</strong>, on a computer: <strong>?</strong> lists them (also under Points,
<strong>Tips</strong>). <strong>/</strong> goes to the search box, <strong>Enter</strong> routes, <strong>R</strong>
reverses the points, <strong>L</strong> steps through one way, loop and out and back, <strong>[</strong> and
<strong>]</strong> move to the previous or next point, <strong>Delete</strong> removes the point in focus,
<strong>S</strong> saves, <strong>E</strong> downloads the GPX, and <strong>1</strong> to <strong>5</strong> open
a fold of the route summary. None acts while you type in a box. The list's <strong>Use single-key
shortcuts</strong> switch turns the one-character keys off (kept on this device); see
<a href="/about/accessibility.html#screen-reader">Accessibility</a>.</li>""", 1),
        ("""<p><strong>Weather.</strong> In Go and Plan, the route's warnings""",
         """<p><strong>The chart in Plan.</strong> Click the elevation chart (or press Enter on it) to center the map there.
Pick a stretch with the mouse, or Shift with the arrow keys, to see its miles, climb, steepest grade and worst
stress; Escape or <strong>Clear</strong> lets it go. On a busy stretch (LTS 3 or more) or a steep one (5% or more),
<strong>Try to avoid this stretch</strong> looks for a calmer or flatter way round, says what it adds, and shows it
on the map; <strong>Use this way</strong> takes it. On a screen at least 1200 px wide, Elevation and climbs docks
full width under the map while it is open. Not on Mass Ride or a transit trip.</p>
<p><strong>Weather.</strong> In Go and Plan, the route's warnings""", 1),
        ("""lists your saved routes, the routes kept on this device and, in Plan, your shared links. Each saved route has a""",
         """lists your saved routes, the routes kept on this device and, in Plan, your shared links. Each saved route's row,
here and in Load route, shows a small sketch of its line (the start a filled dot, the end a ring) and its miles, climb and
share quiet (LTS 1 or 2), such as "4.7 mi [7.6 km], 266 ft [81 m] climb, 78% quiet"; a figure not known is left
out. Each saved route has a""", 1),
        ("""pressing them opens Layers at the
Traffic stress key, and a screen reader hears every level's share, half steps included.""",
         """a tap on the bar flies the map to the
route's worst stretch (LTS 3 or more), and the line names its street, as in "busy road for 0.2 mi, worst on K
Street". The color key is in Layers. A screen reader hears every level's share, half steps included.""", 1),
        ("""road (LTS 3 or higher) crossing it, no sharp turn, and flat or uphill. Bollards and blocks are ridden through and
counted.""",
         """road (LTS 3 or higher) crossing it, no sharp turn, and flat or uphill. Bollards and blocks are ridden through and
counted. A path or unpaved way that winds in a run of tight bends is left out (our default); a gentle curve, or a
paved road, is not.""", 1),
    ],
    "accessibility": [
        ("""<figcaption>These keys work whether Accessibility mode is on or off.</figcaption>
</figure>
<details class="more"><summary>More: With a screen reader or keyboard</summary>
<div class="more-body">
""",
         """<figcaption>These keys work whether Accessibility mode is on or off.</figcaption>
</figure>
<p>In Plan on a computer, <strong>?</strong> lists Plan's own shortcuts, and its <strong>Use single-key
shortcuts</strong> switch turns the one-character ones off, for speech input or stray presses.</p>
<details class="more"><summary>More: With a screen reader or keyboard</summary>
<div class="more-body">

<h3>Plan's shortcuts</h3>
<p>On a computer, <strong>?</strong> (or <strong>Keyboard shortcuts</strong> under Points, Tips) opens the list:
<strong>/</strong> the search box, <strong>Enter</strong> route, <strong>R</strong> reverse the points,
<strong>L</strong> one way, loop or out and back, <strong>[</strong> and <strong>]</strong> previous or next point,
<strong>Delete</strong> remove the point in focus, <strong>S</strong> save, <strong>E</strong> download the GPX,
and <strong>1</strong> to <strong>5</strong> open a fold of the route summary. None acts in a text box, list,
select or slider, and Enter only with the focus on the map or the page. <strong>Use single-key shortcuts</strong>, in the list, turns
off the one-character keys (WCAG 2.1.4), kept on this device; Enter, Delete, Ctrl+Z and Ctrl+Enter still work. Escape
or Close shuts the list and puts the focus back where it was.</p>
""", 1),
        ("""<li><strong>Manual mode</strong> in Plan says when it turns on and off, and a label under the map's bar
says it is on.</li>""",
         """<li><strong>Manual mode</strong> in Plan says when it turns on and off, and a label under the map's bar
says it is on.</li>
<li><strong>The elevation chart</strong>: arrow keys move along the route, Page Up and Page Down further, Home and
End to the ends, C and Shift+C to the next and previous climb. In Plan, Enter centers the map there, and Shift with
the arrow keys picks a stretch, said in words (miles, climb, steepest grade, worst stress); Escape lets it go. On a
busy or steep stretch, <strong>Try to avoid this stretch</strong> looks for a way round and says what it found.</li>""", 1),
    ],
    "architecture": [
        ("""<li><strong>Installable app.</strong> The site installs as an app. Its service worker keeps the app's
own files for offline starts but never caches routes, tiles or account data unless you choose Keep for
offline on a planned route (up to 10).</li>""",
         """<li><strong>Installable app.</strong> The site installs as an app. Its service worker keeps the app's
own files for offline starts but never caches routes, tiles or account data unless you choose Keep for
offline on a planned route (up to 10).</li>
<li><strong>Ride on first use.</strong> Ride mode's code is not in the first download: it loads when a ride starts,
or in the background once the page is idle. The service worker keeps it with the app's other files, so once the
app has opened with a signal, rides start offline as before. With neither, Start says the ride needs a connection,
and you stay where you were.</li>""", 1),
    ],
}
if common.V280:
    for _k, _v in _V280N.items():
        FIXES.setdefault(_k, []).extend(_v)


# v0.28.1 patch (#1347): overlapping interval stretches left out; the card's minutes said as a rough guess.
_V281A = {
    "using": [
        ("""paved road, is not.""",
         """paved road, is not. A stretch lying mostly along a longer one ridden the same way (a loop road's
sidepath) is left out, the longer kept.""", 1),
        ("""minutes at 18 mph, which way it holds, and any bollards, then its elevation profile.""",
         """minutes, given as a rough guess with the speed it assumes (18 mph on the flat, slower up a climb; real speed
varies by rider), which way it holds, and any bollards, then its elevation profile.""", 1),
    ],
}
if common.V281:
    for _k, _v in _V281A.items():
        FIXES.setdefault(_k, []).extend(_v)


# v0.29.0: stops in Ride's turns row and named on the cue card (#1352); Interval stretches in Go's Layers too (#1351).
_V290A = {
    "using": [
        ("""with a strip marking turns and busy junctions;""",
         """with a strip marking turns, stops (each its icon, or its number in a disc) and busy junctions;""", 1),
        ("""said once you are past the turn before.</li>""",
         """said once you are past the turn before.</li>
<li>At a stop, the turn card shows the stop's icon, where you gave it one, in place of the flag. A named stop's card
gives its name large, with "Stop 2." under it.</li>""", 1),
        ("""the same switch as Topo lines in Layers, Trails and terrain,""",
         """the same switch as Topo lines in Layers,""", 1),
        ("""<li><strong>Trails and terrain</strong> (in Plan, <strong>Trails""",
         """<li><strong>Trails and terrain</strong> (in Go and Plan, <strong>Trails""", 1),
        ("""<li>In Plan, <strong>Interval stretches</strong>, under""",
         """<li>In Go and Plan, <strong>Interval stretches</strong>, under""", 1),
        ("""and Trails and terrain (in Plan, Trails, terrain and training, with interval stretches)""",
         """and Trails and terrain (in Go and Plan, Trails, terrain and training, with interval stretches)""", 2),
    ],
    "trails": [
        ("""under Layers, Trails and terrain (in Plan, Trails, terrain and training, where""",
         """under Layers, Trails and terrain (in Go and Plan, Trails, terrain and training, where""", 1),
    ],
}
if common.V290:
    for _k, _v in _V290A.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.29.0: the raters' junction ratings price junctions (#1354, #1356; docs/stress/intersections.md 8a).
_V290R = {
    "routing": [
        ("""Quiet streets meeting quiet streets cost almost nothing.</p>
<figure id="fig-junction" class="has-narrow">""",
         """Quiet streets meeting quiet streets cost almost nothing.</p>
<p><strong>Rated junctions</strong> (from version 0.29.0). Every junction a bike rides through has also
been rated by hand from the evidence, movement by movement: straight across the busiest road, a left off or onto it,
and straight on along it. Each movement has a stress level on the road scale and the seconds a rider loses there.
The movement your route makes sets the junction's cost in place of the figures here; a right turn keeps them. A
movement rated below 2.5 costs nothing (the owner's choice). From 2.5 up it follows the same scale: about 0.15 calm
mi [800 ft] at 2.5, 0.30 at 3, 0.53 at 3.5, 0.76 at 4 and 2 calm mi at 5; 4.5 sits halfway, about 1.4 calm mi (our
default, unmeasured). Rush hour multiplies it as it does any junction. A divided road's crossing counts once, not at
each half. A junction rating a rider suggested and a reviewer approved still comes first, and Mass Ride keeps its
own junction reading.</p>
<figure id="fig-junction" class="has-narrow">""", 1),
        ("""<p>A big road is a trunk or primary road, or one with 4 or more lanes or a speed limit of 40 mph [64 km/h] or
more.""",
         """<p>At a rated junction the wait keeps these measured figures, scaled by how slow the raters found it against
others of its kind, from half to twice (our default, unmeasured): their raw seconds ran about twice the measured
ones, such as 30 seconds against 13.5 crossing at a signal, so the measured figures set the level and the ratings
rank junctions within it.</p>
<p>A big road is a trunk or primary road, or one with 4 or more lanes or a speed limit of 40 mph [64 km/h] or
more.""", 1),
    ],
    "stress": [
        ("""streets meeting quiet streets cost almost nothing.</p>
<details class="more"><summary>More: Junction warnings</summary>""",
         """streets meeting quiet streets cost almost nothing.</p>
<p><strong>Rated junctions</strong> (from version 0.29.0). Every junction a bike rides through has also
been rated by hand from the evidence, movement by movement: straight across the busiest road, a left off or onto it,
and straight on along it. Each movement has a stress level on the road scale and the seconds a rider loses there.
The movement your route makes sets the junction's cost in place of these figures; a right turn keeps them. A
movement rated below 2.5 costs nothing (the owner's choice). From 2.5 up it follows the same scale: about 0.15 calm
mi [800 ft] at 2.5, 0.30 at 3, 0.53 at 3.5, 0.76 at 4 and 2 calm mi at 5; 4.5 sits halfway, about 1.4 calm mi (our
default, unmeasured). Rush hour multiplies it as it does any junction. A divided road's crossing counts once, not at
each half. A junction rating a rider suggested and a reviewer approved still comes first, and Mass Ride keeps its
own junction reading.</p>
<details class="more"><summary>More: Junction warnings</summary>""", 1),
    ],
}
if common.V290:
    for _k, _v in _V290R.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.30.0: junction waits weigh twice on pleasure and training rides; the connector's wait_weight (#1364).
_V300A = {
    "routing": [
        ("""over, because a road rider loses their pace at every stop, and on Tandem twice, because both riders stop and
start together; the time shown is still the real wait.</li>""",
         """over, because a road rider loses their pace at every stop, and on Tandem twice, because both riders stop and
start together. On Trailmaxxing, Gravel, Mountain Goat, Mountain Bike and Fast they count twice too, because on a
pleasure or training ride the time is better spent riding than waiting at a light (the owner's ask; the 2 is our
default, unmeasured). The time shown is still the real wait. An AI assistant can raise a ride type's weight, up to
five times, never lower it.</li>""", 1),
        ("""Road Bike, which counts its waits three times, and Tandem, twice, a wait counts at most five times the wait at a""",
         """Road Bike, which counts its waits three times, and on the ride types that count them twice, a wait counts at most five times the wait at a""", 1),
    ],
    "ride-types": [
        ("""40 degrees or more per 330 ft [100 m]. The route is then planned once more without it, and the better of the
two is kept.</p>
<h3>Road Bike</h3>""",
         """40 degrees or more per 330 ft [100 m]. The route is then planned once more without it, and the better of the
two is kept. When it chooses between routes, a wait at a junction counts twice, as on Trailmaxxing, Gravel, Mountain
Goat and Mountain Bike (our default); the time shown is still the real wait
(<a href="/about/routing.html#route-time">How a route's time is worked out</a>).</p>
<h3>Road Bike</h3>""", 1),
    ],
    "assistants": [
        ("""cobbles and rails are. It can time the route at your own pace, leave out a road, follow a line you already have, and""",
         """cobbles and rails are. It can time the route at your own pace, weigh waits at lights and stop signs more than the
ride type does (up to five times), leave out a road, follow a line you already have, and""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300A.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.30.0: turns weighed by kind and by the speed they cost (#1363, #1366); with the map update that ships
# with it, trail crosswalks (#1353) and short footway gaps (#1362) priced as links, and short bike-open
# links between open paths kept open inside secured campuses (#1359).
_V300T = {
    "routing": [
        ("""more LTS 4, and by 7% near the busy end of the slider (25, near where Fast starts) for 1.7 mi more LTS 4 in all.</li>""",
         """more LTS 4, and by 7% near the busy end of the slider (25, near where Fast starts) for 1.7 mi more LTS 4 in all.
Some turns count for more: a sharp turn as two, a U-turn as three, and a turn within 330 ft [100 m] of the one
before as one more, so two sharp turns close together count as five, at a sharp-turn weight of 1 (the owner's ask, 2026-11-20; our defaults,
unmeasured). A turn also costs the time you lose slowing for it. Each kind of turn has a speed you can take it at,
about 20 mph [32 km/h] for a slight bend, 11.5 mph [18.5 km/h] for a plain turn, 8 mph [13 km/h] for a sharp one and
6 mph [9 km/h] for a U-turn (our defaults). Arriving faster, you
brake and speed up again: a sharp turn costs about 3 seconds at 20 mph [32 km/h] and almost nothing at 11 mph
[18 km/h]. Those seconds and the extra count for a sharp turn or U-turn are multiplied by a sharp-turn weight of their
own, 3 on Road Bike, 2 on Tandem and 1 on other ride types (our defaults, unmeasured), apart from the weight on waits
(the owner, 2026-11-20: "I find sharp turns pretty fun, but I hate standing at lights"). Plan's <strong>Sharp
turns</strong> slider sets it from 0 to 5; at 0 a sharp turn counts as a plain turn and braking costs nothing. A turn where you already
stop or wait loses no extra time, and a switchback on a climb, taken slowly anyway, counts as one plain turn. The
turns shown on the route are still a plain count.</li>""", 1),
        ("""numbered roads, bike routes and named trails through the course stay open.</p>""",
         """numbered roads, bike routes and named trails through the course stay open. From the next map update, a short
crossing that is open to bikes by its own tags and joins two open paths inside a secured compound stays open, up to
about 160 ft [50 m] long (our default), so a side path along a campus edge is not cut into pieces, as the Rockville
Pike side path at NIH, by the Medical Center Metro, was before (the owner's ask, 2026-11-20). A sidewalk leading into the
campus stays closed.</p>""", 1),
    ],
    "stress": [
        ("""hiking trails are left out. A crosswalk over a slip lane adds a wait to the route's""",
         """hiking trails are left out. From the next map update, a crosswalk that carries a trail across a road, up to
about 160 ft [50 m] long, counts as LTS 3 too, such as the Little Falls Trail's crossing of Arlington Road; the
crossing itself is priced as a junction. So does a run of footways with no bike tag, up to 160 ft [50 m] long,
joining a trail to another way open to bikes where riding round would take 1,000 ft [300 m] or more (our default,
unmeasured), such as the footway from a cycleway to the service road by the Bethesda Trolley Trail (the owner's
ask, 2026-11-20: "This happens a lot."). A crosswalk over a slip lane adds a wait to the route's""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300T.items():
        FIXES.setdefault(_k, []).extend(_v)

# Plan's Ride settings popup, with Waiting at lights and stops and Fewer turns (#1367).
_V300B = {
    "using": [
        ("""<li><strong>Ride type</strong> and its <strong>traffic</strong> and <strong>hills</strong> sliders:
<a href="/about/ride-types.html">Ride types</a>.</li>""",
         """<li><strong>Ride type</strong> and its <strong>traffic</strong> and <strong>hills</strong> sliders:
<a href="/about/ride-types.html">Ride types</a>. In Plan, <strong>Adjust</strong> on the Ride settings line opens
every ride setting in a popup over the map, titled with the ride type (a sheet from the bottom on a narrow screen).
The map and Route stay in reach while it is open, and Done or Escape closes it. In Go the settings open under the
line.</li>
<li><strong>Waiting at lights and stops</strong> and <strong>Fewer turns</strong>, in Plan's Ride settings, on every
ride type but those on foot, Run, the transit ride types and the share-bike types. Waiting at lights and stops is a slider from
<strong>Don't mind</strong> to <strong>Rather ride</strong>: each second waiting at a signal, a stop sign or a gap in
traffic counts that many seconds of riding when routes are compared, so a route with fewer stops can win even if it
is a little longer. It starts at the ride type's own weight (Road Bike 3x; Fast, Trailmaxxing, Gravel, Mountain Goat,
Mountain Bike and Tandem 2x; others 1x) and goes up to 5x (our default). The wait times shown stay the real ones.
Fewer turns counts each turn as 30 seconds of riding instead of 15 when routes are compared, on every ride type
that offers it. Both are kept in the plan's link and its GPX
file. Go has neither, so opening the plan in Go drops them. See
<a href="/about/routing.html#junction-time">time lost at junctions</a>.</li>""", 1),
    ],
    "routing": [
        ("""default, unmeasured). The time shown is still the real wait. An AI assistant can raise a ride type's weight, up to
five times, never lower it.</li>""",
         """default, unmeasured). The time shown is still the real wait. Plan's <strong>Waiting at lights and
stops</strong> slider, or an AI assistant, can raise a ride type's weight, up to five times, never lower it.</li>""", 1),
        ("""or with
<strong>Fewer turns</strong> picked. On the route""",
         """or with
<strong>Fewer turns</strong> picked (a switch in Plan's Ride settings). On the route""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300B.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.30.0: a "Sharp turns" slider of its own in Plan's Ride settings (#1374).
_V300S = {
    "using": [
        ("""<li><strong>Waiting at lights and stops</strong> and <strong>Fewer turns</strong>, in Plan's Ride settings, on every""",
         """<li><strong>Waiting at lights and stops</strong>, <strong>Sharp turns</strong> and <strong>Fewer turns</strong>, in Plan's Ride settings, on every""", 1),
        ("""Fewer turns counts each turn as 30 seconds of riding instead of 15 when routes are compared, on every ride type
that offers it. Both are kept in the plan's link and its GPX
file. Go has neither, so opening the plan in Go drops them.""",
         """Sharp turns, from 0 to 5, sets how much a sharp turn or U-turn and the time lost braking for a turn count: it
starts at 3 on Road Bike, 2 on Tandem and 1 on others (our defaults), and at 0 a sharp turn counts as a plain one.
Fewer turns counts each turn as 30 seconds of riding instead of 15 when routes are compared, on every ride type
that offers it. All three are kept in the plan's link and its GPX
file. Go has none of them, so opening the plan in Go drops them.""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300S.items():
        FIXES.setdefault(_k, []).extend(_v)

# Ride type defaults (#1378, 2026-11-20): Fast at real time (waits 1x, turns 15 s); Group Ride and Cargo Bike
# waits 2x; Cargo Bike sharp turns 2x; Gravel starts at 70; turns ranked at the ride type's own charge, so Plan
# hides Fewer turns where it is 30 s already.
_V300D = {
    "routing": [
        ("""start together. On Trailmaxxing, Gravel, Mountain Goat, Mountain Bike and Fast they count twice too, because on a
pleasure or training ride the time is better spent riding than waiting at a light (the owner's ask; the 2 is our
default, unmeasured).""",
         """start together. On Cargo Bike they count twice, because a heavy bike is slow back to speed, and on Group Ride
twice, because a red light splits the group, which then waits to regroup. On Trailmaxxing, Gravel, Mountain Goat
and Mountain Bike they count twice too, because on a pleasure ride the time is better spent riding than waiting at a
light (the owner's ask). Fast counts each wait as the real seconds it is, because a fast ride is about getting there
soonest (the owner's choice). The 2s are our defaults, unmeasured.""", 1),
        ("""our default, unmeasured), and 30 on Group Ride, Mass Ride, Fast, Road Bike and Tandem, or with
<strong>Fewer turns</strong> picked (a switch in Plan's Ride settings).""",
         """our default, unmeasured), and 30 on Group Ride, Mass Ride, Road Bike and Tandem, or with
<strong>Fewer turns</strong> picked (a switch in Plan's Ride settings, not shown on those four, which count 30
already).""", 1),
        ("""own, 3 on Road Bike, 2 on Tandem and 1 on other ride types (our defaults, unmeasured)""",
         """own, 3 on Road Bike, 2 on Tandem and Cargo Bike and 1 on other ride types (our defaults, unmeasured)""", 1),
        ("""Group Ride, Gravel and Mountain Goat: 1.93 to 2.85 and 5.38 to 6.25. Road Bike: the same. Default, E-bike and Cargo Bike carrying cargo:""",
         """Group Ride and Mountain Goat: 1.93 to 2.85 and 5.38 to 6.25. Road Bike: the same. Default, Gravel, E-bike and Cargo Bike carrying cargo:""", 2),
        (""">Group Ride, Gravel, Mountain Goat</text>""", """>Group Ride, Mountain Goat</text>""", 2),
        (""">Default, E-bike, Cargo (cargo)</text>""", """>Default, Gravel, E-bike, Cargo (cargo)</text>""", 2),
    ],
    "using": [
        ("""is a little longer. It starts at the ride type's own weight (Road Bike 3x; Fast, Trailmaxxing, Gravel, Mountain Goat,
Mountain Bike and Tandem 2x; others 1x)""",
         """is a little longer. It starts at the ride type's own weight (Road Bike 3x; Group Ride, Cargo Bike, Tandem,
Trailmaxxing, Gravel, Mountain Goat and Mountain Bike 2x; others 1x)""", 1),
        ("""starts at 3 on Road Bike, 2 on Tandem and 1 on others (our defaults)""",
         """starts at 3 on Road Bike, 2 on Tandem and Cargo Bike and 1 on others (our defaults)""", 1),
        ("""Fewer turns counts each turn as 30 seconds of riding instead of 15 when routes are compared, on every ride type
that offers it.""",
         """Fewer turns counts each turn as 30 seconds of riding instead of 15 when routes are compared. It is not shown on
Group Ride, Mass Ride, Road Bike and Tandem, which count 30 already.""", 1),
    ],
    "ride-types": [
        ("""Group Ride, Gravel, Mountain Goat and Road Bike 40. Default, E-bike,""",
         """Group Ride, Mountain Goat and Road Bike 40. Default, Gravel, E-bike,""", 2),
        ("""<tr><th scope="row">Gravel</th><td>40</td>""", """<tr><th scope="row">Gravel</th><td>70</td>""", 1),
        ("""<p>Direct roads, few turns and smooth pavement, whatever the traffic.""",
         """<p>Direct roads and smooth pavement, whatever the traffic.""", 1),
        ("""two is kept. When it chooses between routes, a wait at a junction counts twice, as on Trailmaxxing, Gravel, Mountain
Goat and Mountain Bike (our default); the time shown is still the real wait
(<a href="/about/routing.html#route-time">How a route's time is worked out</a>).</p>""",
         """two is kept. A wait at a junction counts as the real seconds it is, and each change of street 15 seconds, as on
Default, plus the time lost braking for it, so a fast ride is chosen as close to real time as it can be (the owner's
choice)
(<a href="/about/routing.html#route-time">How a route's time is worked out</a>).</p>""", 1),
        ("""Each change of street costs 30 seconds, as on Fast
and Group Ride.""",
         """Each change of street costs 30 seconds, as on Group Ride
and Tandem.""", 1),
        ("""With a strong motor, move the hills slider toward Fastest yourself.</p>""",
         """With a strong motor, move the hills slider toward Fastest yourself. When it chooses between routes, a wait at a
junction counts twice, and so do a sharp turn's extra and the time lost braking for a turn, because a heavy bike
swings wide and is slow back to speed (our defaults, unmeasured); the time shown is still the real wait.</p>""", 1),
        ("""seconds when choosing a route, against 15 on Default).""",
         """seconds when choosing a route, against 15 on Default). A wait at a junction counts twice when it chooses between
routes, because a red light splits the group, which then waits to regroup (our default, unmeasured).""", 1),
    ],
    "trails": [
        ("""The traffic slider starts at 40, so it accepts
busier roads than Default.</p>""",
         """The traffic slider starts at 70, as on Default.</p>""", 1),
        ("""Gravel 40, Mountain Goat 40, Mountain Bike 80.""", """Gravel 70, Mountain Goat 40, Mountain Bike 80.""", 2),
    ],
    "stress": [
        ("""<tr><th scope="row">Group Ride, Mountain Goat, Gravel</th>""", """<tr><th scope="row">Group Ride, Mountain Goat</th>""", 1),
        ("""<tr><th scope="row">Default, E-bike, Cargo Bike carrying cargo</th>""", """<tr><th scope="row">Default, Gravel, E-bike, Cargo Bike carrying cargo</th>""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300D.items():
        FIXES.setdefault(_k, []).extend(_v)

# Fast, as direct as possible (#1381, the owner, 2026-11-20: "Make fast faster").
_V300F = {
    "ride-types": [
        ("""Fast for direct roads,""", """Fast for the most direct route,""", 1),
        ("""<p>Direct roads and smooth pavement, whatever the traffic. The slider starts at 10, so a mile
of LTS 4 costs only about 2 calm miles.""",
         """<p>As direct as possible: the most direct route, whatever the traffic. The slider starts at 10, so a mile
of LTS 4 costs only about 2 calm miles. Left at 10, the ride is planned a second time at 0, the most direct end,
and that route is used where it is at least a minute quicker door to door, riding and waits together, and adds
no more than a quarter mile [0.4 km] of LTS 4 and Avoid (the owner's ask; the minute and the quarter mile are our
defaults, unmeasured). The slider still shows 10. A moved slider, Go's quick first route and a followed line are
planned once.""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300F.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.30.0 release review (docs consistency): ride-types names each ride type's own wait and sharp-turn
# weight, as routing and using already do; using says Go's route is locked until Edit route (#1360).
_V300R = {
    "ride-types": [
        ("""Green and unrated mountain-bike trails too, as on Default.</p>""",
         """Green and unrated mountain-bike trails too, as on Default. When it chooses between routes, a wait at a
junction counts twice, because on a pleasure ride the time is better spent riding than waiting at a light (the
owner's ask; the 2 is our default, unmeasured); the time shown is still the real wait.</p>""", 1),
        ("""It does not yet seek them out.</p>""",
         """It does not yet seek them out. A wait at a junction counts twice when it chooses between routes, as on
Trailmaxxing.</p>""", 1),
        ("""aria-label="source 9">[9]</a></sup>.</p>
<h3>Mountain Bike</h3>""",
         """aria-label="source 9">[9]</a></sup>. A wait at a junction counts twice when it chooses between routes, as
on Trailmaxxing.</p>
<h3>Mountain Bike</h3>""", 1),
        ("""aria-label="source 7">[7]</a></sup>.</p>
<p>Mountain Bike, Mountain Goat and Gravel""",
         """aria-label="source 7">[7]</a></sup>. A wait at a junction counts twice when it chooses between routes, as
on Trailmaxxing.</p>
<p>Mountain Bike, Mountain Goat and Gravel""", 1),
        ("""Each change of street costs 30 seconds, as on Group Ride
and Tandem.""",
         """Each change of street costs 30 seconds, as on Group Ride
and Tandem, and a sharp turn's extra and the time lost braking for a turn count three times over (our default,
unmeasured).""", 1),
        ("""start together; the
time shown is still the real wait.""",
         """start together, and a sharp turn's extra and the time lost braking for a turn count twice (our default,
unmeasured); the time shown is still the real wait.""", 1),
    ],
    "using": [
        ("""and the destination; Edit
opens the points.""",
         """and the destination; Edit
opens the points. In Go the line and pins stay put on the map until Edit is open, so a stray drag or tap
changes nothing (the owner's ask).""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300R.items():
        FIXES.setdefault(_k, []).extend(_v)

# The same Ride settings popup in Go (the owner, 2026-11-21: "just have the same control popout for both").
_V300G = {
    "using": [
        ("""<a href="/about/ride-types.html">Ride types</a>. In Plan, <strong>Adjust</strong> on the Ride settings line opens""",
         """<a href="/about/ride-types.html">Ride types</a>. In Plan and Go, <strong>Adjust</strong> on the Ride settings line opens""", 1),
        ("""The map and Route stay in reach while it is open, and Done or Escape closes it. In Go the settings open under the
line.</li>""",
         """The map and Route stay in reach while it is open, and Done or Escape closes it.</li>""", 1),
        ("""<strong>Fewer turns</strong>, in Plan's Ride settings, on every""",
         """<strong>Fewer turns</strong>, in the Ride settings, on every""", 1),
        ("""file. Go has none of them, so opening the plan in Go drops them. See""",
         """file, and Go plans with them too. See""", 1),
    ],
    "routing": [
        ("""(a switch in Plan's Ride settings, not shown""", """(a switch in the Ride settings, not shown""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300G.items():
        FIXES.setdefault(_k, []).extend(_v)

# The Surface picker (#1386; the owner, 2026-11-21: "a surface setting: paved only, gravel, easy MTB, and then MTB2-4
# as max"): Paved only, Gravel, Easy MTB trails, one picker in Ride settings, in place of the Easy MTB trails switch.
_V300SURF = {
    "using": [
        ("""<li><strong>Easy MTB trails</strong> (Default and Trailmaxxing, off at first) lets the route use mountain-bike
trails rated Green and unrated ones: <a href="/about/trails.html#easy-mtb">Easy MTB trails</a>.</li>""",
         """<li><strong>Surface</strong>, the roughest the route may use: <strong>Paved only</strong> keeps off gravel and dirt
wherever pavement runs near, <strong>Gravel</strong> (at first) plans as the ride type does, and on Default and
Trailmaxxing <strong>Easy MTB trails</strong> also uses mountain-bike trails rated Green and unrated ones
(<a href="/about/trails.html#easy-mtb">Easy MTB trails</a>). Not on Road Bike, always paved; Mountain Bike, whose
Hardest trail level is its surface; or on foot, Run, the share-bike and transit ride types. Kept in the plan's link
and its GPX file.</li>""", 1),
        ("""Picking one keeps it for that ride's re-plans; it is never a setting or in a
link.""", """Picking one keeps it for that ride's re-plans; the same two are also Ride settings (Fewer turns, and
Surface's Paved only), kept in a link.""", 1),
    ],
    "ride-types": [
        ("""toward them. With <strong>Easy MTB trails</strong> on (it starts off), routes may also use""",
         """toward them. With Surface set to <strong>Easy MTB trails</strong> (it starts at Gravel), routes may also use""", 1),
        ("""router's quickest route (and at least 1 mi [1.6 km] more). Easy MTB trails, off at first, lets it use
Green and unrated mountain-bike trails too, as on Default.""",
         """router's quickest route (and at least 1 mi [1.6 km] more). Surface set to Easy MTB trails lets it use
Green and unrated mountain-bike trails too, as on Default.""", 1),
    ],
    "trails": [
        ("""<p>On Default and Trailmaxxing, the <strong>Easy MTB trails</strong> switch in Plan (off at first) opens""",
         """<p>On Default and Trailmaxxing, <strong>Easy MTB trails</strong>, a choice of Ride settings' Surface (Gravel at
first), opens""", 1),
        ("""keep the switch, and "Keep to roads, not trails" overrides it.</p>""",
         """keep the choice, and "Keep to roads, not trails" overrides it.</p>""", 1),
    ],
    "assistants": [
        ("""trails, Easy MTB trails (Default and Trailmaxxing),""", """trails, Surface (Paved only, or Easy MTB trails on Default and Trailmaxxing),""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300SURF.items():
        FIXES.setdefault(_k, []).extend(_v)

# Own ride types, Go's default from the ride type list, settings shared as JSON, the scaled-down popup (#1385; the
# owner, 2026-11-21: "Let people save and name their own configuration dials", "make a button in the ride type list
# that will make it the default for go", "have a share and load mechanism ... via JSON", "When is better as a dropdown",
# "Maybe put speed on a slider too ... Start around 6", "make the multiple indicate ... The expected slowdown/stop").
_V300OWN = {
    "using": [
        ("""Waiting at lights and stops is a slider from
<strong>Don't mind</strong> to <strong>Rather ride</strong>: each second""",
         """Waiting at lights and stops is a slider shown as a multiple of the expected stop, from the ride type's own
weight to 5x: each second""", 1),
        ("""The map and Route stay in reach while it is open, and Done or Escape closes it.</li>""",
         """The map and Route stay in reach while it is open, and Done or Escape closes it. When is a dropdown, and
<strong>Riding speed</strong> a slider from the ride type's own speed to 30 mph [48 km/h], starting at 6 mph [10 km/h]
for the slowest cargo bikes.</li>
<li><strong>My ride types</strong>: <strong>Save as my own ride type</strong> at the foot of Ride settings, once a
slider is moved, keeps the ride type and every slider under a name you give; <strong>Create custom</strong> in the ride
type list opens Ride settings with the name box ready. Your own are listed after Favorites in the ride type list;
picking one sets its ride type and every slider, and its bin removes it (Undo brings it back). Saving under a name you
used replaces that one; up to 20 are kept, and a full list says so rather than dropping one. They are kept on this device, and in your account when signed in. Ride settings' <strong>Advanced</strong> copies
the settings as a short JSON text to send to someone, and loads one pasted in: only a ride type and its sliders,
never a place or a route.</li>
<li><strong>Go</strong> on a ride type's card, your own too, makes it what Go starts on (filled where it is);
pressed again, Go starts on Default. It is the same choice as Settings' Primary Go method.</li>""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300OWN.items():
        FIXES.setdefault(_k, []).extend(_v)

# Release review of #1385: the speed slider now starts at 6 mph.
_V300SPEED = {
    "using": [("own pace on the flat, 8 to 30 mph [13 to 48 km/h].", "own pace on the flat, 6 to 30 mph [10 to 48 km/h].", 1)],
    "ride-types": [("speed</strong> (the default) or 8 to 30 mph [13 to 48 km/h].", "speed</strong> (the default) or 6 to 30 mph [10 to 48 km/h].", 1)],
    "routing": [("from 8 to 30 mph [13 to 48 km/h]:", "from 6 to 30 mph [10 to 48 km/h]:", 1)],
}
if common.V300:
    for _k, _v in _V300SPEED.items():
        FIXES.setdefault(_k, []).extend(_v)

# Surface on every bike of the rider's own (#1388; the owner, 2026-11-21: "People here can and should be able to
# adjust to anything"): MTB trails up to Level 2 to 4, and Mountain Bike's hardest level is the picker now.
_V300SURF2 = {
    "using": [
        ("""plans as the ride type does, and on Default and
Trailmaxxing <strong>Easy MTB trails</strong> also uses mountain-bike trails rated Green and unrated ones
(<a href="/about/trails.html#easy-mtb">Easy MTB trails</a>). Not on Road Bike, always paved; Mountain Bike, whose
Hardest trail level is its surface; or on foot, Run, the share-bike and transit ride types.""",
         """plans as the ride type does, <strong>Easy MTB trails</strong> also
uses mountain-bike trails rated Green and unrated ones (<a href="/about/trails.html#easy-mtb">Easy MTB trails</a>), and
<strong>MTB trails up to Level 2, 3 or 4</strong> uses any trail up to that level, planned on Mountain Bike's map. All
six are on Default, Trailmaxxing, Group Ride, Fast, Cargo Bike, Novice, Tandem and Mountain Bike; Gravel, Mountain
Goat, E-bike and Mass Ride have Paved only and Gravel. On Mountain Bike it is the hardest trail level (MTB trails up to
Level 2 at first), and Gravel or Paved only rides no mountain-bike trail. Not on Road Bike, always paved; or on foot,
Run, the share-bike and transit ride types.""", 1),
    ],
    "trails": [
        ("""<p>On Default and Trailmaxxing, <strong>Easy MTB trails</strong>, a choice of Ride settings' Surface""",
         """<p>On Default, Trailmaxxing, Group Ride, Fast, Cargo Bike, Novice and Tandem,
<strong>Easy MTB trails</strong>, a choice of Ride settings' Surface""", 1),
        ("""So do Default and
Trailmaxxing with <a href="#easy-mtb">Easy MTB trails</a> on.""",
         """So do Default, Trailmaxxing and the other ride types with
Surface's <a href="#easy-mtb">Easy MTB trails</a>, and up to a harder level with MTB trails up to Level 2, 3 or 4.""", 1),
        ("""<li><strong>Preferred trail level:</strong> 1 to 4, default 2, never above the hardest level. Trails
near it are favored.""",
         """<li><strong>Preferred trail level:</strong> 1 to 4, default 2, never above the hardest level. Trails
near it are favored. Not shown with Gravel or Paved only.""", 1),
        ("""harder trail is kept out; where a route cannot avoid one, Plan says so.""",
         """harder trail is kept out; where a route cannot avoid one, Plan says so. <strong>MTB trails up to Level 2, 3 or
4</strong> plans on Mountain Bike's map instead and keeps out trails above that level.""", 1),
        ("""<li><strong>Hardest trail level:</strong> 1 to 4, default 2 (Blue).""",
         """<li><strong>Hardest trail level:</strong> Ride settings' Surface, Easy MTB trails (1) or MTB trails up to Level
2 (the default), 3 or 4; Gravel and Paved only ride no mountain-bike trail.""", 1),
    ],
    "assistants": [
        ("""Surface (Paved only, or Easy MTB trails on Default and Trailmaxxing),""",
         """Surface (Paved only, Gravel, Easy MTB trails or MTB trails up to a level),""", 1),
    ],
    "architecture": [
        ("""Default and Trailmaxxing with Easy MTB trails on</td>""",
         """Default and the other bikes of your own with Surface's Easy MTB trails</td>""", 1),
        ("""<td>Rated mountain-bike trails open by level</td><td>Mountain Bike</td>""",
         """<td>Rated mountain-bike trails open by level</td><td>Mountain Bike; Surface's MTB trails up to Level 2, 3 or 4 on the other bikes of your own</td>""", 1),
    ],
    "ride-types": [
        ("""mountain-bike trails rated Green (0 or 1) and unrated ones, timed at no more than 6.2 mph [10 km/h] there; see""",
         """mountain-bike trails rated Green (0 or 1) and unrated ones, timed at no more than 6.2 mph [10 km/h] there (MTB
trails up to Level 2, 3 or 4 any trail up to that level, on Mountain Bike's map); see""", 1),
        ("""Surface set to Easy MTB trails lets it use
Green and unrated mountain-bike trails too, as on Default.""",
         """Surface set to Easy MTB trails lets it use
Green and unrated mountain-bike trails too, as on Default, and MTB trails up to Level 2, 3 or 4 harder ones.""", 1),
    ],
}
if common.V300:
    for _k, _v in _V300SURF2.items():
        FIXES.setdefault(_k, []).extend(_v)

# The owner, 2026-11-21: "Don't do a popover"; "make it a full size new screen"; on a computer "a side panel".
_V300SCREEN = {
    "using": [("""every ride setting in a popup over the map, titled with the ride type (a sheet from the bottom on a narrow screen).
The map and Route stay in reach while it is open, and Done or Escape closes it.""", """every ride setting on a screen of its own, titled with the ride type: on a computer a full-height panel beside the
sidebar, with the map and Route still in reach; on a phone the whole screen. Done or Escape closes it.""", 1)],
}
if common.V300:
    for _k, _v in _V300SCREEN.items():
        FIXES.setdefault(_k, []).extend(_v)

# Intuitiveness review (#1393, #1395, #1398; 2026-11-21): ride type cards, Ride settings' Advanced fold, Create
# custom, Paved and gravel, Roam under More, Go's map key, Bike + Metro's first boarding, Plan's stale card,
# signed-out Save, one stress table, one-line directions.
_V300R2 = {
    'using': [
        ('titled with the ride type: on a computer a full-height panel beside the\nsidebar, with the map and Route still in reach; on a phone the whole screen. Done or Escape closes it.',
         "titled with the ride type: on a computer a full-height panel beside the\nsidebar, with the map and Route still in reach; on a phone the whole screen. Traffic, Hills, Surface and When come\nfirst; Riding speed, Waiting at lights and stops, Sharp turns, Fewer turns, Keep to roads and Share ride settings are\nunder <strong>Advanced</strong>, which opens by itself when one of them is set away from the ride type's own. Done\ncloses the screen, and in Go the Ride sheet behind it too, back to the route; Escape closes the screen alone.", 1),
        ('<strong>Create custom</strong> in the ride\ntype list opens Ride settings with the name box ready.',
         '<strong>Create custom</strong> in the ride\ntype list opens Ride settings with the name box first, its name selected to type over, and the settings under it;\nits one <strong>Save</strong> keeps it and goes back to the route.', 1),
        ("Ride settings' <strong>Advanced</strong> copies\n",
         '<strong>Share ride settings</strong>, at the foot of Advanced, copies\n', 1),
        ("<li><strong>Go</strong> on a ride type's card, your own too, makes it what Go starts on (filled where it is);\npressed again, Go starts on Default.",
         "<li><strong>Make Go's default</strong> under a ride type's card, your own too, makes it what Go starts on; the\nbutton then reads <strong>Go's default</strong>, and pressed again, Go starts on Default. The ride summary offers Make\nGo's default too, for the ride type you rode, where it is not Go's already.", 1),
        ('<li><strong>Riding speed</strong>, under the Hills slider:',
         '<li><strong>Riding speed</strong>, under Advanced:', 1),
        ('<strong>Gravel</strong> (at first) plans as the ride type does',
         '<strong>Paved and gravel</strong> (at first) plans as the ride type does', 1),
        ('have Paved only and Gravel.',
         'have Paved only and Paved and gravel.', 1),
        ('and Gravel or Paved only rides no mountain-bike trail',
         'and Paved and gravel or Paved only rides no mountain-bike trail', 1),
        ('on any ride type but Mass Ride, the big\nbutton is <strong>Roam</strong>: a ride with nowhere set.</p>',
         "on any ride type but Mass Ride,\n<strong>Roam</strong> is first under the place buttons' <strong>More</strong>: a ride with nowhere set.</p>", 1),
        ('<strong>More</strong> adds\n<strong>Metro</strong>',
         '<strong>More</strong> adds\n<strong>Roam</strong> (with nothing planned), <strong>Metro</strong>', 1),
        ("changes nothing (the owner's ask).",
         'changes nothing (the owner\'s ask); a tap on a pin then says "Route locked. Open Edit route to change it."', 1),
        ('fold behind <strong>New\ndestination</strong>.',
         'fold behind <strong>New\ndestination</strong>, which opens Where to? ready to type.', 1),
        ('The first press of Home asks where home is: search for it or\ntap the map.',
         'The first press of Home asks where home is: search for it or\ntap the map; once it is set, the route home is planned too.', 1),
        ("<p>Layers turns the map's extras on and off, one switch per section, with each section's key inside\nit.",
         '<p>Layers turns the map\'s extras on and off, one switch per section, with each section\'s key inside\nit. In Go it opens with a short <strong>Map key</strong> in plain words: the stress levels, from "Calm:\ncomfortable for everyone" to "Best avoided", and a Metro station\'s dot, colored by its line.', 1),
        ('<p><strong>Keep to compare</strong> keeps the route on the map',
         '<p>After a change to the plan, Plan\'s route card dims, says "The figures are for the route before your change." and\nshows <strong>Update route</strong> where Start ride was, with no GPX or Link until the route is planned again.</p>\n<p><strong>Keep to compare</strong> keeps the route on the map', 1),
        ("<p><strong>Stress and facilities</strong> also gives the route's",
         "<p><strong>Stress and facilities</strong> gives each stress level's share and distance in one table, under the stress\nbar, and the route's", 1),
        ('<strong>Directions</strong> (with <strong>Full detail</strong>, and a copy or',
         '<strong>Directions</strong> (one line a step, with <strong>Full detail</strong> for the full sentences, a copy or', 1),
        ('That Save also has <strong>Download GPX</strong>, and not\nsigned in it offers <strong>Sign in</strong> (where available; your plan is kept) or\nDownload GPX.',
         'The GPX button on the route row downloads the file. Not\nsigned in, Save keeps the route on this device, as Keep for offline does, and says so with <strong>Sign in to\nsync</strong> beside it.', 1),
    ],
    'ride-types': [
        ('(it starts at Gravel)',
         '(it starts at Paved and gravel)', 1),
        ('VRE are always scheduled. The plan\'s total reads "Door-to-door time, with live departures".</li>',
         'VRE are always scheduled. The plan\'s total reads "Door-to-door time, with live departures".</li>\n<li>In Go, the trip\'s first screen names the first boarding, such as "Board the Red Line at 10:29 AM", with WMATA\'s\nnext trains where it has them. How it compares with riding the whole way shows there only where riding is quicker.</li>', 1),
    ],
    'trails': [
        ('Surface (Gravel at\nfirst)',
         'Surface (Paved and gravel at\nfirst)', 1),
    ],
    'assistants': [
        ('Surface (Paved only, Gravel, Easy MTB trails',
         'Surface (Paved only, Paved and gravel, Easy MTB trails', 1),
    ],
    'accessibility': [
        ('warning in words. <strong>Full detail</strong> adds more,',
         'warning in words, one line a step. <strong>Full detail</strong> gives the full sentences,', 1),
    ],
}
if common.V300:
    for _k, _v in _V300R2.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.31.0: intuitiveness review, accessibility (#1401): Enter in an empty Add a stop plans, one map scale in
# accessibility mode, 44 px zoom buttons on touch and the map compass only while turned, the bar's Planner button.
_V310A = {
    "using": [
        ("""In Plan, all four are on the bottom bar.</li>""",
         """In Plan, all four are on the bottom bar, after <strong>Planner</strong>, which goes back to the planner.</li>""", 1),
        ("""Add a stop is a stop too. A stop's menu""",
         """Add a stop is a stop too. Enter in an empty Add a stop box plans the route. A stop's menu""", 1),
    ],
    "accessibility": [
        ("""<li>Type places into From, To and Add a stop in the planner. Stops""",
         """<li>Type places into From, To and Add a stop in the planner; Enter in an empty Add a stop box plans the
route. Stops""", 1),
        ("""the
first two, under it, can also be set on their own.""",
         """the
first two, under it, can also be set on their own. It also shows one map scale, in your units, instead of two.""", 1),
        ("""JAWS, the map's keys need focus mode.</p>""",
         """JAWS, the map's keys need focus mode. On a touch screen the zoom buttons are 44 px [about 0.3 in], and the map's
compass shows only while the map is turned away from north.</p>""", 1),
    ],
}
# Shipped first in the v0.30.1 patch (with what was on release/v0.31.0 then).
if common.V301:
    for _k, _v in _V310A.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.30.1: rated junctions as dots on the route, the map and the ride's turn card (#1291).
_V301J = {
    "stress": [
        ("""A junction rating a rider suggested and a reviewer approved still comes first, and Mass Ride keeps its
own junction reading.</p>""",
         """A junction rating a rider suggested and a reviewer approved still comes first, and Mass Ride keeps its
own junction reading.</p>
<p>From version 0.30.1 a rated junction shows as a small dot in its level's stress color. Along your route, each
junction the route marks is a dot in the color of the movement the route makes there, and the map's own dot for that
junction is hidden. Elsewhere on the map, the junctions rated 3 or more show from zoom 17, and every rated junction
only at the closest zoom. A tap on a dot opens a card
with each movement that can be made there, its level and its wait (the route's own movement marked). On a ride, the
turn card at a movement rated 3 or more has a border in that movement's color.</p>
<p>From version 0.37.0 the card also draws the junction: its roads at their real directions with their names, a
compass rose, and a dot on each way in. Tap a dot to see the movements from that way in, each an arrow in its level's
color; a movement that cannot be made there is a gray dashed arrow ending in a cross, and the list says it is not
possible. On a route, the card opens on the route's own way in with its maneuver drawn bold; elsewhere, on
the way in of its hardest movement. Each movement is rated
once, for its hardest approach, so the same movement has the same color from every direction. At the foot of the card, "What the rating
rests on" lists what the raters were given: the signal or sign mapped there and each road's speed limit, traffic and lanes, as
in a road's own panel. A value from a record shows its source; one inferred is marked "estimated". The card also says
what no map holds (signal timing, which approaches stop, sight lines), which the raters took as the ordinary
case.</p>""", 1),
        ("""Just
      above the stress chart, an orange triangle marks a higher stress junction and a
      red diamond a very high stress junction.""",
         """Just
      above the stress chart, a rated junction is a small dot in its level's stress color, as on the map. A junction
      no one has rated yet keeps the old marks: an orange triangle for a higher stress junction and a red diamond for a
      very high stress junction.""", 1),
    ],
    "accessibility": [
        ("""along it is; each row opens the same card as the marker on the map.</li>""",
         """along it is; each row opens the same card as the marker on the map.</li>
<li><strong>Junction dots</strong> on the map are buttons: Tab reaches each one, and it is named by its level, for
example "Junction rated LTS 4". Enter opens its card of movements; Escape closes the card and puts focus back on the
dot.</li>""", 1),
    ],
    "using": [
        ("""the stress map, Show bike lanes on high-stress roads, the
junction markers and the route's hazard marks.""",
         """the stress map, Show bike lanes on high-stress roads, the
junction markers (a rated junction is a small dot in its level's color, which opens a card of its movements; see
<a href="/about/stress.html#junctions">Junction warnings</a>) and the route's hazard marks.""", 1),
        ("""<li>At an unusual junction, such as a five-way or a left onto a service road, the turn card draws the""",
         """<li>At a movement through a rated junction rated 3 or more, the turn card has a border in that level's stress
color, and a screen reader hears the level.</li>
<li>At an unusual junction, such as a five-way or a left onto a service road, the turn card draws the""", 1),
    ],
}
if common.V301:
    for _k, _v in _V301J.items():
        FIXES.setdefault(_k, []).extend(_v)

# The v0.30.3 patch (everything in release/v0.31.0 since v0.30.2): Go's spot card with a route (#1420),
# map dots on the route (#1423), Capitol sidewalks priced as paths (#1422) and park walk webs drawn (#1427).
_V303 = {
    "using": [
        ("""behind the card, so another tap moves it, and Escape or Close closes it.</li>""",
         """behind the card, so another tap moves it, and Escape or Close closes it.</li>
<li>With a route on the map, the card asks about the route instead. It leads with <strong>On your route</strong>: how
far the spot is from the start and about how long it takes to get there, how far it is to the end, and the street
there with its level and bike lane or path. A tap off the route says how far from your route it is. Ride here moves
to the foot of the card as <strong>Ride here instead</strong>, Ride to the bike rack is not offered, and the card
opens with Close ready. A trip by Metro or bikeshare keeps the card as it is without a route.</li>""", 1),
    ],
    "stress": [
        ("""Along your route, each
junction the route marks is a dot in the color of the movement the route makes there, and the map's own dot for that
junction is hidden. Elsewhere on the map, the junctions rated 3 or more show from zoom 17, and every rated junction
only at the closest zoom.""",
         """Along your route, each
junction the route marks is a dot in the color of the movement the route makes there. On the map, the junctions
rated 3 or more show from zoom 17, and every rated junction only at the closest zoom, the route's own junctions
included. The map shows a junction only where a road meets: where only paths and sidewalks join, as in a park,
there is no dot. A junction on the route that the route does not mark keeps the map's dot, in the color of its hardest
movement.""", 1),
        ("""A path that only ends at a memorial is open.</li>""",
         """A path that only ends at a memorial is open. From the next map update, a sidewalk open to bikes beside a
      street that only authorized vehicles drive, as on the Capitol grounds, counts as a path, and the webs of short
      walks on the Capitol and Washington Monument grounds are drawn on the map.</li>""", 1),
    ],
}
if common.V310:
    for _k, _v in _V303.items():
        FIXES.setdefault(_k, []).extend(_v)

# #1431 (release/v0.31.0): Share route and Share ride everywhere, copying where there is no share sheet; Share after Save.
_V310S = {
    "using": [
        ("""Share route and Share ride show where your device has a
share sheet, as on phones, and in the Android app from its next update; Copy link is always there.</li>""",
         """Share route and Share ride open your device's share sheet, as on
phones. With no share sheet, or where the sheet fails, they copy the link and say "Link copied."; if the copy fails
too, the link shows in a box to select and copy. Copy link shows the same box when its copy fails.</li>""", 1),
        ("""says so with <strong>Sign in to
sync</strong> beside it.""",
         """says so with <strong>Sign in to
sync</strong> beside it. Once a save from Plan's Save or Go's Save chip has gone, the line that says
so offers <strong>Share route</strong>.""", 1),
    ],
}
if common.V310:
    for _k, _v in _V310S.items():
        FIXES.setdefault(_k, []).extend(_v)

# The v0.31.0 release review (2026-11-28): via points (#1461, #1463), survey spots (#1449, #1450, #1457),
# the park-closure agent (#1466), sidewalks (#1447, #1451, #1455, #1464), gated communities (#1453) and campus
# grounds (#1454), Florida and NOAA sources, restrooms (#1465), bridge miles (#1458).
_V310D = {
    "using": [
        ("""except the next one if you came within about
165 ft [50 m] of it and rode on: that counts as reached, so you are never sent back to touch it. On your route, the
route's own way to it has to be that short too,""",
         """except the next one if you came within about
165 ft [50 m] of a stop, or about a quarter mile [400 m] of a via point (our default), and rode on: that counts as
reached, so you are never sent back to touch it. The route's own way to it has to be that short too, on the route,
or for a via point off it too,""", 1),
        ("""reaching it would take more than about 5 minutes longer than the
planned route would have from where you are (past a closed road, say), it is left out too""",
         """reaching it would take more than about 5 minutes longer than the
planned route would have from where you are, on a re-route you asked for (Road closed or Reroute) or for a loop's
own shape point, or more than about 15 minutes on one the ride makes by itself after you leave the line (our
defaults), it is left out too, so a via point you placed to make the ride longer stays after a wrong turn""", 1),
        ("""varies by rider), which way it holds, and any bollards, then its elevation profile. It changes no route.</li>""",
         """varies by rider), which way it holds, and any bollards, then its elevation profile. It changes no route.</li>
<li>In Go and Plan, <strong>Survey spots</strong> (off by default, kept on this device) marks with a sky-blue "?"
the road stretches whose rating was a close call, for you to check when you ride there. A tap opens its card:
<strong>When were you last here?</strong> (Today, This week, This month or Longer ago), then about what time of day,
as a range such as AM rush, 7 to 10 AM, then one to four questions about that road, such as its lanes or a bike
lane, each with Not sure. Only When must be answered, and you need to be signed in. Send keeps the answers and the
spot leaves your map; Cancel keeps nothing. The answers are evidence for the next rating of that road, never a
rating by themselves. An answer keeps the spot, the day, your answers and the time-of-day range, never the time and
no account; your account keeps only which spots you answered and whether you said Today, for your count, which
Layers shows. Layers also has <strong>List spots near the map's centre</strong>, and after a ride the summary offers
the spots you passed and have not answered.</li>""", 1),
        ("""Where they would crowd each other, as downtown, some wait until you zoom in.""",
         """Where they would crowd each other, as downtown, some wait until you zoom in. A drinking fountain
within 50 ft [15 m] of a restroom shows as part of that restroom, unless it has its own season or hours, and water
and restroom icons draw just over the route's line.""", 1),
        ("""("Restricted site. Route ends at the gate.").""",
         """("Restricted site. Route ends at the gate."). From the next map update,
gated communities are shaded warm brown, and a start, stop or end inside one goes to its gate.""", 1),
    ],
    "assistants": [
        ("""The assistant has twenty-three tools, and instance admins get one more on the web.""",
         """The assistant has twenty-four tools, and instance admins get five more on the web.""", 1),
        ("""<tr><th scope="row"><code>closures_near</code></th>""",
         """<tr><th scope="row"><code>survey_spots_near</code></th><td>Lists the survey spots near a point, nearest first,
leaving out those you have answered: each one's road, county, its level now as a range, the questions it asks and how
far away it is. An assistant can plan a route through them as via points; you answer in the app, on the spot's
card.</td></tr>
<tr><th scope="row"><code>closures_near</code></th>""", 1),
        ("""<tr><th scope="row"><code>plan_metro_loop</code></th>""",
         """<tr><th scope="row"><code>mark_closed</code>, <code>extend_closure</code>, <code>end_closure</code> and
<code>agent_closures</code></th><td>Instance admins only, on the web, for the park-closure agent: close a stretch
named in a park agency's alert, extend it a day while the alert stays, end it once the alert is gone, and list the
agent's closures in force or to come. They extend, end and list only the agent's own closures.</td></tr>
<tr><th scope="row"><code>plan_metro_loop</code></th>""", 1),
        ("""surface, average and steepest grade, climb, one-way and minutes,""",
         """surface, average and steepest grade, climb, one-way, miles on bridges and minutes,""", 1),
    ],
    "architecture": [
        ("""<td>By hand: a script lists new items, a reviewer reads each one, and closures the owner's rule takes in ship in the next release</td>""",
         """<td>Every hour, day and night, a scheduled agent reads every item and closes on the live site the stretches it
can place, a day at a time, extended while the alert stays and ended when it goes; what it cannot place goes to the
owner</td>""", 1),
    ],
    "routing": [
        ("""A script lists new ones for a person to read, and a closure the owner's rule takes in is
routed around for whole days, from its first day to its last, naming its agency and linking its alert.""",
         """Every hour, day and night, a scheduled agent reads them and closes each stretch it can place on
the map. A closure with no last day lasts the day, is extended each day while the alert stays up (it says closed "at least
through" that day) and ends once it is
gone. It is routed around, naming its agency and linking its alert. What the agent cannot place, such as a whole park
or work that may leave the trail open, goes to the owner as before.""", 1),
        ("""do an airport's airfield roads; public streets and the trails past them stay open.""",
         """do an airport's airfield roads; public streets and the trails past them stay open. From the next map
update, the streets of a gated community behind a closed gate, and its private paths, close on every ride type
too, and a start, stop or end inside one goes to its gate.""", 1),
        ("""along a cemetery outside its grounds is not affected.</p>""",
         """along a cemetery outside its grounds is not affected.</p>
<p>From the next map update, the service roads of schools, hospitals, fire and police stations, places of worship
and filling stations are the same: a route uses them only to start, stop or pass a via point there, never as a
cut-through (the owner's decision). People do go to these places, so they stay open for that. Universities are not
included.</p>""", 1),
    ],
    "stress": [
        ("""military bases and secured government sites, and ways signed no bicycles.""",
         """military bases and secured government sites, from the next map update gated communities,
    and ways signed no bicycles.""", 1),
        ("""and is used only where nothing else
    connects.""",
         """and is used only where nothing else
    connects. From the next map update, a sidewalk beside an LTS 4 road posted or recorded at 45 mph [72 km/h] or
    more counts as LTS 3 too (a speed RouteMaker only assumes does not count), and so does a sidewalk beside no road,
    such as a walk joining two dead ends of a street. A sidewalk that a rater rates below LTS 3, where the law lets
    bikes ride it, is priced as a path.""", 1),
        ("""ask, 2026-11-20: "This happens a lot.").""",
         """ask, 2026-11-20: "This happens a lot."). From the next map update, a footway of up to 33 ft [10 m] that
joins a trail to a corner crosswalk, a sidewalk or another trail is ridden too, so a side path reaches the
crosswalk at its corner.""", 1),
    ],
    "acknowledgements": [
        ("""<tr><th scope="row"><a href="https://www.usgs.gov/3d-elevation-program">""",
         """<tr><th scope="row">Florida Department of Transportation</th><td>Southwest Florida, once it opens: posted
speed limits, lane counts and traffic counts on state roads, from its Roadway Characteristics Inventory</td><td>Florida
public records, public domain; published with FDOT's no warranties and disclaimer of liability notice</td></tr>
<tr><th scope="row"><a href="https://ca.dep.state.fl.us/arcgis/rest/services/OpenData/OGT/MapServer/3">Florida DEP, Office of Greenways and Trails</a></th><td>Southwest Florida,
once it opens: which trails are open to bikes, from its Existing Trails layer</td><td>Florida public records, public
domain</td></tr>
<tr><th scope="row"><a href="https://www.usgs.gov/3d-elevation-program">""", 1),
        ("""<td>Trail closures, read by hand from their alerts</td>""",
         """<td>Trail closures, read every hour from their alerts by a scheduled agent</td>""", 1),
        ("""<tr><th scope="row"><a href="https://www.weather.gov/documentation/services-web-api">""",
         """<tr><th scope="row"><a href="https://tidesandcurrents.noaa.gov/">NOAA tide predictions (CO-OPS)</a></th><td>Low tide
times, kept in the app</td><td>U.S. public domain</td></tr>
<tr><th scope="row"><a href="https://www.weather.gov/documentation/services-web-api">""", 1),
    ],
}
if common.V310:
    for _k, _v in _V310D.items():
        FIXES.setdefault(_k, []).extend(_v)

# #1499 (release/v0.32.0): Ride's To stop and To the end show the first unit only (both still said), and the light
# times show the minutes till the first event only (both still said), in Ride and Roam.
_V320A = {
    "using": [
        (""""To stop 2: 1.2 mi (1.9 km), 8 min · 6:42 AM". A screen reader
hears "To stop 2,""",
         """"To stop 2: 1.2 mi, 8 min · 6:42 AM", in your first unit only. A screen
reader hears both units: "To stop 2,""", 1),
        ("""and how long until each.""", """and how long until the first of them (a screen reader hears how long until each).""", 2),
        ("""with the minutes left once it is within the
hour.</li>""",
         """with the minutes left to the first of them once it is within the
hour (a screen reader hears both).</li>""", 1),
    ],
}
if common.V320:
    for _k, _v in _V320A.items():
        FIXES.setdefault(_k, []).extend(_v)

# v0.32.0 release review (docs lens): survey spots for missing bike lanes (#1495), sidewalks left to the route
# (#1502), the Ride top row's one-line fit (#1499), one-unit figures (#1499), where a via or stop sits (#1496/#1497),
# hourly redraw of unplaced closures (#1494), junction moves that meet the busiest road (#1476), the Fairfax bike map.
_V320B = {
    "using": [
        ("""the road stretches whose rating was a close call, for you to check when you ride there.""",
         """the road stretches whose rating was a close call, and stretches where the county's bike map shows a bike lane
that our map lacks, for you to check when you ride there.""", 1),
        ("""Every other street, sidewalk and busy road waits for
zoom 14,""",
         """Every other street and busy road waits for
zoom 14 (most sidewalks show only on a route that rides them),""", 1),
        ("""With kilometers, every distance, height and speed shows metric first with US units in brackets, such
as "7.6 km (4.7 mi)",""",
         """With kilometers, distances, heights and speeds show metric first with US units in brackets, such
as "7.6 km (4.7 mi)" (Ride's To stop and To the end show your first unit only),""", 1),
    ],
    "accessibility": [
        ("""every figure on screen metric first with US units in brackets,""",
         """figures on screen metric first with US units in brackets (Ride's To stop and To the end in the first unit
only, both said),""", 1),
        ("""Where their
words do not fit on one line, they go onto two lines inside each button; where a single word is still too wide,
the words get smaller, to half size at most;""",
         """Where their
words do not fit on one line, they get up to a fifth smaller to stay on one line (our default, unmeasured); past
that they go onto two lines inside each button at full size; where a single word is still too wide, the words get
smaller, to half size at most;""", 1),
    ],
    "stress": [
        ("""A sidewalk shows only on a route that
      rides it,""",
         """Most sidewalks show only on a route that
      rides them,""", 1),
    ],
    "assistants": [
        ("""When planning or revising
a route you can ask to keep the points where they are.</p>""",
         """When planning or revising
a route you can ask to keep the points where they are.</p>
<p>The answer also says where each via point, the start, each stop and the finish sits: the point as sent, where the
route reaches it and how far apart they are, and the way it rides there (sidewalk, path, road, road with a bike lane
or road with a protected bike lane) with its stress level. So an assistant can see a point that landed on the
sidewalk beside the trail it meant, and move it.</p>""", 1),
    ],
    "routing": [
        ("""goes to the owner as before.""",
         """goes to the owner as before. A page with a closure the agent could not place is read again each hour, so a
fix to the map shows within the hour, and a closure already drawn stays while the map is unclear.""", 1),
        ("""The movement your route makes sets the junction's cost in place of the figures here; a right turn keeps them.""",
         """The movement your route makes sets the junction's cost in place of the figures here; a right turn keeps them.
From the next map update, a left counts only where it turns off or onto the busiest road, and straight on counts as
crossing it only where it does: a left off a side path beside a busy road is not that road's left.""", 1),
    ],
    "acknowledgements": [
        ("""<tr><th scope="row"><a href="https://www.fairfaxcounty.gov/parks/park-alerts">""",
         """<tr><th scope="row"><a href="https://services1.arcgis.com/ioennV6PpG5Xodq0/arcgis/rest/services/Bicycle_Route_Classification/FeatureServer/0">Fairfax County bike map</a></th><td>Where to put survey spots: stretches where the county shows a bike lane and our map has none. Never a rating or map edit by itself</td><td>Linked; no licence published</td></tr>
<tr><th scope="row"><a href="https://www.fairfaxcounty.gov/parks/park-alerts">""", 1),
    ],
}
if common.V320:
    for _k, _v in _V320B.items():
        FIXES.setdefault(_k, []).extend(_v)
