"""v0.45.0 docs changes.

v0.45.0 (the owner, 2026-12-19: POGOH's feed "It's CC-BY 4.0"): Pittsburgh's POGOH docks can show
on the map with Capital Bikeshare's, each service with its own switch in Layers; POGOH's is off by
default (only Capital Bikeshare is on by default, the owner 2026-10-13). Map display only: the
Bikeshare ride types still plan with Capital Bikeshare alone (core.micromobility; docs/SOURCES.md,
"POGOH").
"""

import common
import sources

_POGOH = sources.REGISTRY["pogoh_gbfs"]
_CC_BY = "https://creativecommons.org/licenses/by/4.0/"
_CABI_ARCH = """<tr><th scope="row">Capital Bikeshare (GBFS) <span class="cite">(<a href="#ref-19" aria-label="Source 19">19</a>)</span></th><td>About every minute</td><td>Docks, bikes and e-bikes available</td></tr>"""

R_POGOH = {
    "acknowledgements": [
        (
            """<td><a href="https://capitalbikeshare.com/data-license-agreement">Data License Agreement</a></td></tr>""",
            f"""<td><a href="https://capitalbikeshare.com/data-license-agreement">Data License Agreement</a></td></tr>
<tr><th scope="row"><a href="https://pogoh.com/">POGOH</a></th><td>Live docks, bikes and e-bikes in Pittsburgh, on the
map (<a href="{_POGOH.url}">GBFS feed</a>)</td><td><a href="{_CC_BY}">CC BY 4.0</a></td></tr>""",
            1,
        ),
    ],
    "architecture": [
        (
            _CABI_ARCH,
            _CABI_ARCH
            + """
<tr><th scope="row">POGOH, Pittsburgh (GBFS) <span class="cite">(<a href="#ref-19" aria-label="Source 19">19</a>)</span></th><td>About every minute, while its docks are shown</td><td>Docks, bikes and e-bikes on the map</td></tr>""",
            1,
        ),
    ],
    "using": [
        (
            """<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each.</li>""",
            """<li><strong>Bikeshare and e-bikes</strong>: Capital Bikeshare docks, with the bikes, e-bikes and room
at each. In Pittsburgh, POGOH's docks too: switch POGOH on inside this section (off by default). The
Bikeshare ride types plan with Capital Bikeshare only.</li>""",
            1,
        ),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V450:
        return html
    for old, new, n in R_POGOH.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
