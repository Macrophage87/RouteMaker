"""The stress page's charts of our ratings against each agency's, drawn from agency-comparison.json.

The owner, 2026-11-05: "Also put comparison charts for each if the agencies in the documentation".
The numbers come from `manage.py export_open_data` (its agency-comparison.json, copied beside this
module after a map update; docs/OPERATIONS.md): over the roads both rate, the agency's published
level against the map's level. Arlington's comfort categories read 1 to 4 (the owner, 2026-11-05:
"assuming that LTS1 is "most comfortable" to LTS4 being "Not Recommended"").
"""

import json
import pathlib
import textwrap

from common import figure, text

PATH = pathlib.Path(__file__).with_name("agency-comparison.json")
LABELS = (
    ("agency_much_higher", "{a} 2 or more levels more stressful"),
    ("agency_higher", "{a} a half to 1.5 levels more stressful"),
    ("same", "Same level"),
    ("ours_higher", "RouteMaker a half to 1.5 levels more stressful"),
    ("ours_much_higher", "RouteMaker 2 or more levels more stressful"),
)
# Each agency's key in the stress page's Refs.
CITES = {"moco": "moco_lts", "ddot": "ddot_lts", "mdot-sha": "mdot_lts"}
SHORT = {"moco": "Montgomery", "ddot": "DDOT", "mdot-sha": "Maryland SHA", "arlington": "Arlington"}
KM = 1.609344


def _nbars(items, top):
    """A bar chart for a narrow drawing: each item's label, its value, then its bar, full width."""
    n = []
    y = 8
    for lab, val, v in items:
        lines = textwrap.wrap(lab, max(8, int(294 / 7.6))) or [""]
        n.append("\n".join(text(18, y + 16 + i * 20, line, "t") for i, line in enumerate(lines)))
        y = y + 16 + len(lines) * 20
        n.append(text(18, y - 2, val, "ts"))
        n.append(f'<rect class="fillacc" x="11" y="{y + 6}" width="{max(v * 296 / top, 2):.1f}" height="16" rx="2"/>')
        y += 34
    n.append(f'<line class="axis" x1="10" y1="4" x2="10" y2="{y}"/>')
    return y + 8, "\n".join(n)


def _chart(key, a, built, c):
    short = SHORT.get(key, a["name"])
    if key in CITES:
        src = f"{a['name']}'s published levels {c(CITES[key])}"
        note = ""
    else:
        # Not linked: the index's method is cited in the page's Sources.
        src = "Arlington County's Bike Comfort Index ratings"
        note = (" Arlington rates comfort, not stress: Most Comfortable, Comfortable, Less Comfortable and"
                f" Not Recommended are read as 1 to 4, and its unrated streets and trails are left out {c('arlington_bci')}.")
    rows = [(lab.format(a=short), a["buckets"][k]["miles"], a["buckets"][k]["percent"]) for k, lab in LABELS]
    top = max(mi for _, mi, _ in rows) or 1
    scale = 380 / top
    cp = []
    for i, (lab, mi, pct) in enumerate(rows):
        y = 12 + i * 34
        cp.append(text(330, y + 18, lab, "t", "end"))
        w = max(mi * scale, 2)
        cp.append(f'<rect class="fillacc" x="340" y="{y + 4}" width="{w:.1f}" height="20" rx="2"/>')
        cp.append(text(346 + w, y + 19, f"{mi:,.0f} mi [{mi * KM:,.0f} km], {pct}%", "ts"))
    cp.append(f'<line class="axis" x1="340" y1="8" x2="340" y2="{14 + len(rows) * 34}"/>')
    same = a["buckets"]["same"]["percent"]
    near = round(same + a["buckets"]["agency_higher"]["percent"] + a["buckets"]["ours_higher"]["percent"], 1)
    desc = (
        f"Horizontal bars over the {a['miles']:,.0f} miles [{a['miles'] * KM:,.0f} km] of road that "
        f"{a['name']} and RouteMaker both rate. "
        + " ".join(f"{lab}: {mi:,.0f} miles [{mi * KM:,.0f} km], {pct} percent." for lab, mi, pct in rows)
    )
    return figure(
        "agency-" + key,
        f"RouteMaker's ratings and {a['name']}'s compared" if key in CITES
        else "RouteMaker's ratings and Arlington's comfort ratings compared", desc,
        880, 14 + len(rows) * 34 + 8, "\n".join(cp),
        f"{src} against RouteMaker's map levels, {built}, over {a['miles']:,.0f} mi "
        f"[{a['miles'] * KM:,.0f} km]. The same level on {same}%; within one and a half levels on {near}%."
        + note,
        narrow=_nbars([(lab, f"{mi:,.0f} mi [{mi * KM:,.0f} km], {pct}%", mi) for lab, mi, pct in rows], top),
    )


def section(c) -> str:
    """The "How our ratings compare with each agency's" part, or nothing without the file."""
    if not PATH.exists():
        return ""
    cmp = json.loads(PATH.read_text(encoding="utf-8"))
    figs = [_chart(k, a, cmp["built"], c) for k, a in cmp["agencies"].items() if a["miles"]]
    if not figs:
        return ""
    return (
        '<h3 id="agency-compare">How our ratings compare with each agency\'s</h3>\n'
        "    <p>Each chart sets an agency's own published levels beside the level RouteMaker's map gave the same\n"
        "    roads on the chart's date, and counts the miles both rate. On the charts' date the two were\n"
        "    not independent: where Montgomery County, DDOT or Maryland SHA rated a road, the map used the first of those that\n"
        "    did, unless a correction or one of the DDOT rules came first, so much of the agreement on those three charts is\n"
        "    the map using the agency's level, and where they differed, the map's level came from a correction, a DDOT rule or\n"
        "    the estimate. Since 13 November 2026 no agency's level is used (<a href=\"#which-rating\">Which rating wins</a>). Arlington's index is not in that order at all,\n"
        "    though some corrections there cite it, so its chart is the most independent of the four.\n"
        "    The first <a href=\"#review\">2026 review</a> weighed agency ratings as evidence. From the second, on\n"
        "    9 November 2026, each road is rated from its own evidence without looking at any agency's rating, the\n"
        "    estimate's or the map's, and only then compared: where they differ, our level needs a concrete fact to\n"
        "    stand, and where they agree, the match supports it.</p>\n"
        + "\n".join(figs) + "\n    "
    )
