"""v0.42.1 docs changes.

v0.42.1: the map key's filters (the owner, 2026-12-16: "clicking on the 2.5 doesn't seem to work ... LTS, road surface,
bike infrastructure, etc. should all be separate filters, with a clear reset/show all button, not just a link text").
In Plan each half step is a toggle of its own, and traffic stress, surface and bike infrastructure are separate
filters, each with its own Show all button (frontend/src/stressStyle.js FILTER_KEYS).
"""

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


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 42, 1):
        return html
    for old, new, n in R_KEY_GROUPS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
