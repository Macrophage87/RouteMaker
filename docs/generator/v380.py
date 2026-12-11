"""v0.38.0: the seeks of the 2026-12-11 residual panel (round 6, group C). Mountain Goat ranks the climbs it asks
for by what they are worth for their extra distance, asks only those with room in the budget, replaces a route of
no use with the next climb, and seeks on a loop or a plan with stops leg by leg (`core.hillseek`). Mountain Bike
counts an unpaved path that is not a mountain-bike trail at 0.75 of a road mile (the owner's call of 2026-12-11:
singletrack at your level weighs less than a gravel path), seeks a loop's way back and on a plan for ice, and asks
a run cut back where its route came back too long (`routemaker.mtbmode`, `core.dirtseek`). Group Ride's path rule
asks the roads-only route too, prices unpaved above an LTS 3 street, and leaves street cycletracks at their rating
(`core.winding_round`)."""

import common

FIXES = {
    "trails": [
        (
            """<li><strong>Trail seeking:</strong> a mile of trail counts as half a mile of road when routes are
compared. A mile at your preferred level counts as 0.4, and one level away as 0.45. Between two points,
and on a loop's way out, it also asks for routes through the mountain-bike trails near the line, up to
your hardest level, and compares them the same way. It asks only for trail that could be worth its extra
distance by that count. Such a route may be up to half again as long as the direct one (1.5 times; our
default, not measured).</li>""",
            """<li><strong>Trail seeking:</strong> a mile of mountain-bike trail counts as half a mile of road when routes
are compared. A mile at your preferred level counts as 0.4, and one level away as 0.45. A mile of unpaved path that
is not a mountain-bike trail, such as a gravel towpath, counts as 0.75, so singletrack at your level wins over a
gravel path beside it (the owner's call; 0.75 is our default, not measured). Between two points, and on a loop's
way out and its way back, it also asks for routes through the mountain-bike trails near the line, up to your
hardest level, and compares them the same way, on a plan for ice too. It asks only for trail that could be worth
its extra distance by that count. Such a route may be up to half again as long as the direct one (1.5 times; our
default, not measured). A route through one stretch of trail that comes back too long is asked once more through
the stretch cut back by one and a half times the overshoot, and a route that rides back over its own way is
allowed a tenth of the trail it asks for more than the direct route does, for the shared way in and out of a
trail park's loops; a route of no use is replaced by the next stretch, up to six asks. These figures are our
defaults, not measured.</li>""",
            1,
        ),
        (
            """<li><strong>Connecting roads:</strong> LTS 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km].""",
            """<li><strong>Connecting roads:</strong> LTS 1 and 2 freely. LTS 3 only for gaps under 0.5 mi
[0.8 km]; a short LTS 4 stretch in the middle of a busy road does not split it into two gaps.""",
            1,
        ),
        (
            """you get the direct one. The 40 ft and the 79 ft a mile are our defaults, not measured.</p>""",
            """you get the direct one. The 40 ft and the 79 ft a mile are our defaults, not measured. It asks first for
the climbs worth most for their extra distance by that same rule, and for one that leads on toward your end
before one that turns back; it asks only for a climb whose estimated route leaves room in the budget (at most 85%
of it), single climbs before a pair, three at once, and replaces a route that comes back too long or doubling
back with the next climb, up to six asks. On a loop, or with stops, it looks along each leg between your points,
within that leg's share of the budget, and asks the best of each leg together too; a loop's way back that
rides a climb it went looking for is kept as it is. The 85% and the six asks are our defaults, not
measured.</p>""",
            1,
        ),
        (
            """<p>It does not add climb routes to a loop, which would only go up a climb and back down. Rough
surfaces cost very little.""",
            """<p>Start and end in one place with no stop between, and it adds no climb routes: they would only go up
a climb and back down. Rough surfaces cost very little.""",
            1,
        ),
    ],
    "ride-types": [
        (
            """On Group Ride so does every path shared with people on foot and every unpaved
stretch: a group riding two abreast does not fit a shared path, so the route moves to a road where one is no
busier than LTS 3.""",
            """On Group Ride so does every path shared with people on foot and every unpaved
stretch: a group riding two abreast does not fit a shared path, so the route moves to a road where one is no
busier than LTS 3. A street cycletrack, a bike way beside a road that people on foot do not share, keeps its own
rating. An unpaved stretch counts more than an LTS 3 street: half the step from LTS 3 to LTS 4 more, and a rough
one the whole step, since road tires do not fit dirt (our defaults, not measured). Beside its first ask it also
asks for the route that keeps to roads (as Keep to roads, not trails plans it) and takes it by the same
rules.""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 38, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
