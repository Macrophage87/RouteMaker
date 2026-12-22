"""v0.47.0 docs audit fixes (2026-12-22, Stephen: "Send a team to fix all of them"), area: stress_trails.

Accuracy fixes from /mnt/project-files/reports/docs-code-audit-2026-12-22/ and the owner's writing
standard: each section a short plain paragraph, a diagram where it helps, and an expand box with full
technical detail and numbered citations.
"""

import common

# page name -> [(old, new, count)], applied in order after v470.
PATCHES: dict[str, list[tuple[str, str, int]]] = {}


def apply(name: str, html: str) -> str:
    if not common.V470:
        return html
    for old, new, n in PATCHES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
