"""v0.47.0 docs changes.

v0.47.0 (Beach Dr and Bingham Dr NW, 2026-12-22: the card said the left off a trail was not possible,
though the planner makes it): a junction card no longer calls a movement the raters left unrated
impossible; the planner prices it all the same. Only one a one-way
rules out keeps the gray dashed arrow and its cross. At a T, a turn the raters filed as a crossing
shows as the left (frontend/src/lib/junctionFacts.ts).
"""

import common

R_JUNCTION_MOVES = {
    "stress": [
        (
            """color; a movement that cannot be made there is a gray dashed arrow ending in a cross, and the list says it is not
possible.""",
            """color. A movement a one-way rules out from that way in is a gray dashed arrow ending in a cross, and the list
says it is not possible where no way in allows it; one the raters did not rate is not drawn, and the planner still
prices it. At a T, a turn the raters rated as a crossing shows as the left.""",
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
