"""v0.42.0: the closure agent reads Montgomery Parks' Rock Creek park pages (core.closure_agent SOURCES). Its
rainout line gives only weather status; a trail's construction closures are posted on the park's own page, so the
Rock Creek Trail bridge between Randolph Hills Park and Dewey Park (September to mid-December 2026) was missed.
"""

R_MCPARKS_PAGES = {
    "routing": [
        ("""<li><strong>Other park agencies' trail alerts</strong>: NOVA Parks (the W&amp;OD Trail), the C&amp;O Canal National
Historical Park (by towpath milepost) and Anne Arundel County Recreation and Parks (the B&amp;A Trail) post trail
closures only as words.""",
         """<li><strong>Other park agencies' trail alerts</strong>: NOVA Parks (the W&amp;OD Trail), the C&amp;O Canal National
Historical Park (by towpath milepost), Anne Arundel County Recreation and Parks (the B&amp;A Trail) and Montgomery
Parks (the Rock Creek Trail and Lakeside Trail, on the Rock Creek Stream Valley Park and Rock Creek Regional Park
pages) post trail closures only as words.""", 1),
        ("""fix to the map shows within the hour, and a closure already drawn stays while the map is unclear. Montgomery
Parks, Arlington and Prince George's have no page a script can read yet.</li>""",
         """fix to the map shows within the hour, and a closure already drawn stays while the map is unclear. Montgomery
Parks' other trails, Arlington and Prince George's have no page the agent reads yet.</li>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    for old, new, n in R_MCPARKS_PAGES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
