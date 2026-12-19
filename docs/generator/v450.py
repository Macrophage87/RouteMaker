"""v0.45.0 docs changes.

v0.45.0 (the owner, 2026-12-19: POGOH's feed "It's CC-BY 4.0"): Pittsburgh's POGOH docks show on
the map with Capital Bikeshare's, under the Layers sheet's one Bikeshare and e-bikes switch and with
its defaults. Map display only: the Bikeshare ride types still plan with Capital Bikeshare alone
(core.micromobility; docs/SOURCES.md, "POGOH").

The acknowledgements row (R_CREDIT) is not gated on the release: it ships with the map's
"POGOH (CC BY 4.0)" credit (frontend/src/lib/credits.json), which the map shows at once.
"""

import common
import sources

_POGOH = sources.REGISTRY["pogoh_gbfs"]
_CC_BY = "https://creativecommons.org/licenses/by/4.0/"
_CABI_ARCH = """<tr><th scope="row">Capital Bikeshare (GBFS) <span class="cite">(<a href="#ref-19" aria-label="Source 19">19</a>)</span></th><td>About every minute</td><td>Docks, bikes and e-bikes available</td></tr>"""

# The CC BY credit: with the map's own (credits.json), whatever the release.
R_CREDIT = {
    "acknowledgements": [
        (
            """<td><a href="https://capitalbikeshare.com/data-license-agreement">Data License Agreement</a></td></tr>""",
            f"""<td><a href="https://capitalbikeshare.com/data-license-agreement">Data License Agreement</a></td></tr>
<tr><th scope="row"><a href="https://pogoh.com/">POGOH</a></th><td>Live docks and bikes in Pittsburgh
(<a href="{_POGOH.url}">GBFS feed</a>)</td><td><a href="{_CC_BY}">CC BY 4.0</a></td></tr>""",
            1,
        ),
    ],
}

R_POGOH = {
    "architecture": [
        (
            _CABI_ARCH,
            _CABI_ARCH
            + """
<tr><th scope="row">POGOH, Pittsburgh (GBFS) <span class="cite">(<a href="#ref-19" aria-label="Source 19">19</a>)</span></th><td>About every minute, when shown</td><td>Docks, bikes and e-bikes</td></tr>""",
            1,
        ),
    ],
    "using": [
        (
            """<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each.</li>""",
            """<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each, and POGOH's in Pittsburgh.</li>""",
            1,
        ),
    ],
}

# The calmer-route search's later look (core/calmer_later.py; the owner, 2026-12-19: "Keep looking after showing
# route"): its budget (calmer_later.BUDGET_S, 90 s) and the two minutes nothing of it outlives (KEEP_S).
R_CALMER = {
    "architecture": [
        (
            """long rides over 93 mi [150 km] included. A route can have""",
            """long rides over 93 mi [150 km] included. Where the calmer-route search
runs out of time, the route is shown at once and the search goes on for up to 90 seconds at the lowest priority,
giving way to any other plan; a calmer route it finds is offered with one button, and nothing of it is kept past
2 minutes. A route can have""",
            1,
        ),
    ],
}


def _replace(name: str, html: str, table: dict) -> str:
    for old, new, n in table.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html


def apply(name: str, html: str) -> str:
    html = _replace(name, html, R_CREDIT)
    if not common.V450:
        return html
    return _replace(name, _replace(name, html, R_POGOH), R_CALMER)
