"""v0.47.0 docs changes.

v0.47.0 (Beach Dr and Bingham Dr NW, 2026-12-22: the card said a left the planner makes was not
possible): a junction card no longer calls a movement the raters left unrated impossible; the
planner prices it all the same. Only one whose way in or out a one-way closes is drawn as not
possible, the gray dashed arrow and its cross (frontend/src/lib/junctionFacts.ts).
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


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    for old, new, n in R_JUNCTION_MOVES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
