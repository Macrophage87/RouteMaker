"""v0.42.0: the map key as a filter (beta feedback, 2026-12-15: a toggle for the LTS levels, to see only the protected
routes). Each level in Go's Map key and in Plan's Traffic stress key, and each bike facility in Plan's, hides or shows
that level (with its half step) or facility on the map; a hold or Ctrl-click shows only that one (the owner,
2026-12-15); Show all brings everything back. The mountain-bike trails' keys too (the owner, 2026-12-15: "Do this for
MTB trails"): each difficulty hides or shows its trails. For this visit only (frontend/src/stressStyle.js mapLevelFilter).
"""

import common

R_KEY_FILTER = {
    "using": [
        ("""comfortable for everyone" to "Best avoided", and a Metro station's dot, colored by its line.""",
         """comfortable for everyone" to "Best avoided", and a Metro station's dot, colored by its line. Tap a level in
the key, in Go or in Plan's Traffic stress key, to hide it on the map (in Plan, a bike facility too, such as
protected lanes) and tap it again or <strong>Show all</strong> to bring it back. Hold a row (or Ctrl-click it) to show
only that one, such as only the protected lanes, and do it again to show everything. The mountain-bike trails' key
works the same way, on the map and under their switch in Layers: tap a difficulty, such as Level 4 (red), to hide
those trails, or hold one to show only that difficulty. It all resets when you reload the page.""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 42, 0):
        return html
    for old, new, n in R_KEY_FILTER.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
