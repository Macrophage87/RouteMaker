"""v0.47.0 docs changes.

v0.47.0 (Beach Dr and Bingham Dr NW, 2026-12-22: the card said a left the planner makes was not
possible): a junction card no longer calls a movement the raters left unrated impossible; the
planner prices it all the same. Only one whose way in or out a one-way closes is drawn as not
possible, the gray dashed arrow and its cross (frontend/src/lib/junctionFacts.ts).

Corridor first (core/refine.py corridor_first; Stephen, 2026-12-22): on a trip over about 19 mi
[30 km] the later look first tries a few calm corridors through the trip's middle, and only while
the planner is free ("longer trips get lower priority during busy times"). Where more than one
works, Plan lists the others to choose from ("Possibly show the different corridors if they exist").
Such a trip always gets the later look, and under load waits its turn behind short plans (503
long_queued; Stephen, 2026-12-22: "Lower priority is only if there's competing load").

v0.47.0 (Stephen, 2026-12-22: "Can these images be made interactive as well, with the option to keep and see the
static image?"): a Network and advocacy figure can be drawn live from one of the post's data files, with an Image /
Interactive switch (core/network_posts.py clean_view; merged into release/v0.46.0 after its tag, #1859).
"""

import common

R_JUNCTION_MOVES = {
    "stress": [
        (
            "color; a movement that cannot be made there is a gray dashed arrow ending in a"
            " cross, and the list says it is not\npossible.",
            "color. A movement a one-way rules out is a gray dashed arrow ending in a cross; if no"
            " way in allows it, the list says it is not possible. An unrated movement is not"
            " drawn, but the planner still prices it.",
            1,
        )
    ],
}

R_CORRIDOR_FIRST = {
    "architecture": [
        (
            "found is offered with one button.",
            "found is offered with one button. On a trip over about 19 mi [30 km] it first tries a"
            " few calm corridors, such as long trails, and stops while others are planning. Plan"
            " lists any other corridor that works to choose from. Such a trip always gets this"
            " look while the planner is free; when it is busy, the trip waits its turn behind"
            " shorter ones.",
            1,
        )
    ],
}

R_LIVE_FIGURES = {
    "assistants": [
        (
            """dates and camera details in a picture are removed.</li>
""",
            """dates and camera details in a picture are removed.</li>
<li>A figure can also name one of the post's data files and a view of it (areas or points on a map, or bars), so
the page draws it live, with a switch back to the picture.</li>
""",
            1,
        )
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    for old, new, n in R_JUNCTION_MOVES.get(name, []) + R_CORRIDOR_FIRST.get(name, []) + R_LIVE_FIGURES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
