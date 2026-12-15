"""v0.42.0: the default palette's LTS 1 a pale aqua (#b3e6e0, #9ed3ac before) and 1.5 a brighter
mint (#50d490), and the protected lane's rails dark teal blocks (#115e59, #22b8cf on the dark map; a violet-magenta before):
a beta tester, 2026-12-15, "the LTS 1 and LTS 1.5 are pretty dang similar. The purple dash on the
protected routes is not intuitive, either" (frontend/src/stressStyle.js PALETTES, HALF_PALETTES,
FACILITIES). common.LTS carries LTS 1's swatch.
"""

import common

R_STRESS_COLOURS = {
    "stress": [
        (
            'stroke="#9ed3ac" stroke-width="3"/></svg>',
            'stroke="#b3e6e0" stroke-width="3"/></svg>',
            1,
        ),
        (
            "On the map: a thin, solid light green line with a dark green edge.",
            "On the map: a thin, solid pale aqua line with a dark green edge.",
            1,
        ),
        ("1.5 a mid green, 2.5 a yellow green", "1.5 a bright mint green, 2.5 a yellow green", 1),
    ],
    "using": [
        (
            "solid purple for a trail, posts for a protected bike lane",
            "solid purple for a trail, teal blocks for a protected bike lane",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V420:
        return html
    for old, new, n in R_STRESS_COLOURS.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
