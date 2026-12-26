"""The change report's checks and page: what a new map changed, in one HTML file to read on a
phone (docs/OPERATIONS.md, "The change report from the box").

    python3 -m routemaker.change_report --facts facts.json --out change-report.html \\
        [--routes new.json] [--old-routes old.json] [--trips fixtures/scorecard/trips.json] \\
        [--build ID] [--old-build ID] [--keep-routes whole.json]

Pure functions, no Django and no network. `--facts` is `manage.py change_report`'s, the routes
two runs of the route scorecard (scripts/route_scorecard.py, compared by
`routemaker.scorecard`). The page loads nothing from anywhere: its only addresses are links to
openstreetmap.org. No message from a router or a server is ever shown, as one may name a host.

Every limit below is OUR DEFAULT, UNMEASURED, and the page says so once, at its end. The report
never approves or refuses a map: the owner does. A part that was not finished is named as not
checked, and the page is then never worded as a pass.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from html import escape
from pathlib import Path

from routemaker import scorecard

# An area that lost this share of its road pieces.
AREA_LOSS = 0.02
# An area the old map had under this share of: new, not grown.
AREA_NEW = 0.05
# The map's miles in all, or a side table's rows, lost.
MILES_LOSS = 0.02
ROWS_LOSS = 0.02
# One level's miles lost: this share of them, and at least this many.
LEVEL_LOSS = 0.10
LEVEL_LOSS_MI = 10.0
# Miles that changed level, as a share of the old map's open miles.
CHANGED_SHARE = 0.05
# Miles newly closed, or newly open, to bicycles.
ACCESS_MI = 10.0
# An approved agency's rated pieces lost.
AGENCY_LOSS = 0.20
# Test trips past the scorecard's own lines.
TRIPS_SHARE = 0.25
# Answers that mean the api was busy, not that the trip has no route.
BUSY = (429, 503)
ROADS_SHOWN = 8
LINE_POINTS = 140

LEVELS = (
    ("1", "LTS 1, calmest"),
    ("2", "LTS 2"),
    ("3", "LTS 3"),
    ("4", "LTS 4"),
    ("5", "Avoid"),
    ("closed", "Closed to bikes"),
)
TABLES = {
    "offline_way": "Offline road network",
    "offline_place": "Offline places",
    "offline_barred": "Roads closed to bikes, for offline crossings",
    "offline_sign": "Signals and signs, for offline crossings",
    "border_crossing": "State line crossings",
}
PARTS = {
    "graphs": "the routing graphs",
    "miles": "miles by stress level",
    "changed": "the changed roads",
    "areas": "the areas",
    "tables": "the smaller tables",
    "agencies": "the agency ratings",
    "unpaired": "the roads in only one map",
    "stress_changes": "the county figures",
}
RIDES = {
    "default": "Everyday",
    "trailmaxxing": "Trailmaxxing",
    "fast": "Direct",
    "road-bike": "Road Bike",
    "gravel": "Gravel",
}


# --- checks ------------------------------------------------------------------------------


def _mi(value: float) -> str:
    return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.1f}"


def _check(state: str, text: str) -> dict:
    """`state`: look (abnormal), unknown (could not be checked) or ok."""
    return {"state": state, "text": text}


def _missing(facts: dict) -> list[str]:
    """The parts with nothing in them, whether or not the facts say so."""
    said = set(facts.get("missing") or [])
    return [k for k in PARTS if k in said or facts.get(k) in (None, [])]


def checks(facts: dict, trips: list[dict] | None) -> list[dict]:
    """Every check, the abnormal ones first, then what could not be checked."""
    out: list[dict] = []
    if not facts.get("old_is_home", True):
        out.append(
            _check(
                "look",
                "The old side could not be confirmed as the map this build was sent. It may be "
                "an earlier try of this build, which would hide changes.",
            )
        )
    missing = _missing(facts)
    if len(missing) == len(PARTS):
        out.append(
            _check(
                "unknown",
                f"The two maps were not compared. Missing: {', '.join(PARTS.values())}.",
            )
        )
    else:
        out += [_check("unknown", f"Could not read {PARTS[name]}.") for name in missing]

    if "spot_fixes" in facts:
        out.append(_spot_fixes(facts["spot_fixes"]))

    graphs = facts.get("graphs")
    if graphs is not None:
        absent = [name for name, there in graphs.items() if not there]
        if absent or not graphs:
            out.append(_check("look", f"Routing graphs missing: {', '.join(absent) or 'all'}."))
        else:
            out.append(_check("ok", f"All {len(graphs)} routing graphs are there."))

    for area in facts.get("areas") or []:
        old, new, label = area["old"], area["new"], area["label"]
        if new == 0:
            out.append(_check("look", f"{label} has no roads in the new map."))
        elif _is_new(area):
            out.append(_check("ok", f"{label} is new: {new:,} road pieces."))
        elif new < old * (1 - AREA_LOSS):
            out.append(_check("look", f"{label} lost {1 - new / old:.0%} of its road pieces."))
        else:
            out.append(_check("ok", f"{label}: {new:,} road pieces ({_pct(old, new)})."))

    if facts.get("miles"):
        out += _miles_checks(facts["miles"])

    for table in facts.get("tables") or []:
        old, new = table["old"] or 0, table["new"]
        name = TABLES.get(table["name"], table["name"])
        if not new:
            out.append(_check("look", f"{name}: empty in the new map."))
        elif new < old * (1 - ROWS_LOSS):
            out.append(_check("look", f"{name}: {1 - new / old:.0%} fewer rows."))
        else:
            out.append(_check("ok", f"{name}: {new:,} rows."))

    for agency in facts.get("agencies") or []:
        old, new = agency["old"], agency["new"]
        if not new:
            out.append(_check("look", f"No road carries {agency['name']}'s rating."))
        elif old and new < old * (1 - AGENCY_LOSS):
            out.append(
                _check(
                    "look",
                    f"{agency['name']}'s ratings are on {1 - new / old:.0%} fewer pieces.",
                )
            )
        else:
            out.append(_check("ok", f"{agency['name']}'s ratings: {new:,} road pieces."))

    totals = (facts.get("changed") or {}).get("totals")
    if totals is not None:
        for kind, words in (("reopened", "newly open"), ("closed", "newly closed")):
            miles = totals.get(kind, {}).get("miles", 0.0)
            out.append(
                _check(
                    "look" if miles >= ACCESS_MI else "ok",
                    f"{_mi(miles)} mi {words} to bikes.",
                )
            )
        if facts.get("miles"):
            base = sum(v for k, v in facts["miles"]["old"].items() if k != "closed")
            moved = sum(totals.get(k, {}).get("miles", 0.0) for k in ("calmer", "busier"))
            share = moved / base if base else 0.0
            out.append(
                _check(
                    "look" if share >= CHANGED_SHARE else "ok",
                    f"{_mi(moved)} mi on roads in both maps changed stress level "
                    f"({share:.1%} of the old map).",
                )
            )

    if trips is None:
        out.append(_check("unknown", "No test routes were planned."))
    else:
        broken = [t for t in trips if t["state"] == "broken"]
        late = [t for t in trips if t["state"] == "late"]
        planned = [t for t in trips if t["state"] == "planned"]
        paired = [t for t in planned if t["old"]]
        moved = [t for t in paired if t["findings"]]
        alone = len(planned) - len(paired)
        if broken:
            out.append(
                _check("look", f"Test routes that do not plan on the new map: {len(broken)}.")
            )
        elif planned:
            out.append(_check("ok", f"All {len(planned)} test routes tried on the new map plan."))
        if late:
            out.append(
                _check("unknown", f"{len(late)} of {len(trips)} test routes were not reached.")
            )
        if paired:
            out.append(
                _check(
                    "look" if len(moved) >= TRIPS_SHARE * len(paired) else "ok",
                    f"{len(moved)} of {len(paired)} test routes changed noticeably.",
                )
            )
        if alone:
            out.append(
                _check(
                    "unknown",
                    f"{alone} of {len(planned)} test routes have no old route to compare with.",
                )
            )
    order = {"look": 0, "unknown": 1, "ok": 2}
    return sorted(out, key=lambda c: order[c["state"]])


def _count(number: int, what: str) -> str:
    return f"{number:,} {what}{'' if number == 1 else 's'}"


def _spot_fixes(found: dict | None) -> dict:
    """What the build put right or listed instead of stopping (its spot-fixes.csv)."""
    if found is None:
        return _check("unknown", "Could not read the build's spot fixes.")
    fixed, listed = found["fixed"], found["listed"]
    if not fixed and not listed:
        return _check("ok", "No road needed a spot fix.")
    said = f"{_count(fixed, 'road')} spot fixed, {_count(listed, 'check road')} to look at"
    return _check("look", f"{said} (spot-fixes.csv in the build's reports).")


def _miles_checks(miles: dict) -> list[dict]:
    """The map's miles in all, then each level that lost many of its own."""
    old, new = sum(miles["old"].values()), sum(miles["new"].values())
    if new < old * (1 - MILES_LOSS):
        words = f"The new map has {1 - new / old:.0%} fewer miles in all."
        out = [_check("look", words)]
    else:
        out = [_check("ok", f"{_mi(new)} miles in all ({_pct(old, new)}).")]
    for key, name in LEVELS:
        lost = miles["old"][key] - miles["new"][key]
        if lost >= LEVEL_LOSS_MI and lost > LEVEL_LOSS * miles["old"][key]:
            share = lost / miles["old"][key]
            out.append(_check("look", f"{name}: {share:.0%} fewer miles than the old map."))
    return out


def _is_new(area: dict) -> bool:
    return area["old"] < AREA_NEW * area["new"]


def _pct(old: float, new: float) -> str:
    return "new" if not old else f"{(new - old) / old:+.1%}"


def verdict(found: list[dict]) -> tuple[str, str, str]:
    """(state, headline, one line under it)."""
    look = sum(c["state"] == "look" for c in found)
    unknown = sum(c["state"] == "unknown" for c in found)
    gaps = f"{unknown} could not be done."
    if look:
        under = f"{look} of {len(found)} checks look abnormal."
        return "look", "Look closer", f"{under} {gaps}" if unknown else under
    if unknown:
        return "unknown", "Not fully checked", f"Of {len(found)} checks, {gaps}"
    return "ok", "Nothing abnormal", f"All {len(found)} checks passed. Shipping it is your call."


# --- the test routes ---------------------------------------------------------------------


def _quiet(run: dict | None) -> dict:
    """A run with its error messages dropped: they may name a host."""
    rows = (run or {}).get("rows") or {}
    return {k: {**row, "error": ""} for k, row in rows.items()}


def reached(row: dict) -> bool:
    """Whether the api answered for this trip at all, with a route or without one."""
    return row.get("status") is not None and row["status"] not in BUSY


def whole(run: dict | None) -> bool:
    """Whether every trip of a run was reached: only such a run is kept to compare with."""
    rows = (run or {}).get("rows") or {}
    return bool(rows) and all(map(reached, rows.values()))


def trips_of(new: dict | None, old: dict | None, trips: dict) -> list[dict] | None:
    """Each planned trip, the ones that do not plan first, then those that moved; None where
    nothing was planned at all."""
    rows, before = _quiet(new), _quiet(old)
    if not any(r.get("status") is not None for r in rows.values()):
        return None
    ends = {t["id"]: f"{t['from']} to {t['to']}" for t in trips.get("trips", [])}
    out = []
    for key, row in rows.items():
        if row.get("variant") != "base":
            continue
        was = before.get(key)
        was = was if was and was.get("status") == 200 else None
        state = "planned" if row.get("status") == 200 else "broken" if reached(row) else "late"
        out.append(
            {
                "name": ends.get(row["trip"], row["trip"]),
                "ride": RIDES.get(row["preset"], row["preset"]),
                "state": state,
                "new": row,
                "old": was,
                "findings": scorecard.findings_for(was, row) if was and state == "planned" else [],
            }
        )
    order = {"broken": 0, "planned": 1, "late": 2}
    return sorted(out, key=lambda t: (order[t["state"]], -len(t["findings"])))


def in_words(found: str, old: dict, new: dict) -> str:
    """One of the scorecard's findings ("minutes 19 -> 21") as a rider would say it."""

    def by(key: str, places: int | None = None) -> float:
        """The change; with `places`, that of the figures as the table under it shows them."""
        if places is None:
            return new[key] - old[key]
        return round(new[key], places) - round(old[key], places)

    def count(key: str, thing: str) -> str:
        plural = "" if abs(by(key)) == 1 else "s"
        return f"{abs(by(key))} {'more' if by(key) > 0 else 'fewer'} {thing}{plural}"

    if found.startswith("miles "):
        return f"{abs(by('miles', 1)):.1f} mi {'longer' if by('miles') > 0 else 'shorter'}"
    if found.startswith("minutes "):
        return f"{abs(by('minutes', 0)):.0f} min {'slower' if by('minutes') > 0 else 'faster'}"
    if found.startswith("turns "):
        return count("turns", "turn")
    if found.startswith("red junctions "):
        return count("red", "red junction")
    if found.startswith("signals "):
        return count("signals", "signal")
    if found.startswith("LTS 3 mi "):
        return f"{by('lts3_mi'):.1f} mi more on LTS 3"
    if found.startswith("LTS 4+ mi "):
        return f"{by('lts4_mi'):.1f} mi more on LTS 4 or worse"
    if found.startswith("path "):
        return f"{'more' if by('path_share') > 0 else 'less'} of it on paths"
    if found.startswith("unpaved mi "):
        way = "more" if by("unpaved_mi") > 0 else "less"
        return f"{abs(by('unpaved_mi')):.1f} mi {way} unpaved"
    if found.startswith("calm search limited "):
        return (
            "the calm search was cut short" if new.get("limited") else "the calm search ran whole"
        )
    if found.startswith("changed corridor"):
        share = scorecard.overlap(new["line"], old["line"]) or 0.0
        return f"{'mostly' if share < 0.5 else 'partly'} a different way"
    return found.replace("->", "to")


def untested_areas(facts: dict, trips: dict, boxes: dict) -> list[str]:
    """The labels of the areas no test trip starts or ends in: `boxes` {area: [box, ...]}."""
    points = [p for t in trips.get("trips", []) for p in t["points"]]
    out = []
    for area in facts.get("areas") or []:
        inside = any(
            w <= x <= e and s <= y <= n
            for w, s, e, n in boxes.get(area["name"], ())
            for x, y in points
        )
        if area["name"] in boxes and not inside:
            out.append(area["label"])
    return out


def drawing(new: list | None, old: list | None) -> str:
    """Both lines in one small SVG, north up: the old one wide and dashed under the new one."""
    lines = [thin(line) for line in (old, new)]
    points = [p for line in lines for p in line]
    if not points:
        return ""
    squeeze = math.cos(math.radians(sum(p[1] for p in points) / len(points)))
    xs, ys = [p[0] * squeeze for p in points], [p[1] for p in points]
    span_x, span_y = max(max(xs) - min(xs), 1e-5), max(max(ys) - min(ys), 1e-5)
    width, height, pad = 320.0, 200.0, 12.0
    scale = min((width - 2 * pad) / span_x, (height - 2 * pad) / span_y)
    height = min(height, span_y * scale + 2 * pad)
    left = (width - span_x * scale) / 2

    def at(p) -> tuple[float, float]:
        return (left + (p[0] * squeeze - min(xs)) * scale, pad + (max(ys) - p[1]) * scale)

    out = [
        f'<svg viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
        'aria-label="The route on the old and the new map, north up">'
    ]
    for line, kind in zip(lines, ("was", "now"), strict=True):
        if line:
            path = " ".join(f"{x:.1f},{y:.1f}" for x, y in map(at, line))
            out.append(f'<polyline class="{kind}" points="{path}"/>')
    ends = lines[1] or lines[0]
    for p, letter in ((ends[0], "A"), (ends[-1], "B")):
        x, y = at(p)
        out.append(
            f'<circle class="end" cx="{x:.1f}" cy="{y:.1f}" r="7"/>'
            f'<text x="{x:.1f}" y="{y + 3.5:.1f}">{letter}</text>'
        )
    return "".join(out) + "</svg>"


def thin(line: list | None) -> list:
    if not line:
        return []
    step = max(1, math.ceil(len(line) / LINE_POINTS))
    kept = line[::step]
    return kept if kept[-1] == line[-1] else [*kept, line[-1]]


# --- the page ----------------------------------------------------------------------------

STYLE = """
:root{color-scheme:light dark;--page:#f6f6f4;--card:#fff;--ink:#1a1a1a;--soft:#5c5c5c;
--rule:#dededa;--now:#257de0;--was:#f47230;--look:#a32020;--lookbg:#fdeaea;--unk:#7a5200;
--unkbg:#fff4d9;--ok:#0b6b1c;--okbg:#e6f5e8;--link:#1a5fb4}
@media(prefers-color-scheme:dark){:root{--page:#111;--card:#191919;--ink:#efefef;--soft:#ababab;
--rule:#333;--now:#338ced;--was:#e76624;--look:#ffb0b0;--lookbg:#3a1616;--unk:#ffd98a;
--unkbg:#33270a;--ok:#9be0a6;--okbg:#12301a;--link:#8cbcff}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.45 system-ui,Roboto,sans-serif}
main{max-width:640px;margin:0 auto;padding:12px}
h1{font-size:24px;line-height:1.2;margin:0}h2{font-size:18px;margin:22px 0 8px}
p{margin:6px 0}.soft{color:var(--soft);font-size:14px}
.verdict{border-radius:12px;padding:14px}
.look{background:var(--lookbg);color:var(--look)}.unknown{background:var(--unkbg);color:var(--unk)}
.ok{background:var(--okbg);color:var(--ok)}
.sample{background:#111;color:#fff;padding:10px;text-align:center;font-weight:700}
ul.checks{list-style:none;margin:10px 0 0;padding:0}
ul.checks li{border-radius:8px;padding:9px 11px;margin:6px 0}
ul.checks b{display:block;font-size:13px}
.card,details{background:var(--card);border:1px solid var(--rule);border-radius:10px;margin:8px 0;
padding:0 12px}
.card{padding:10px 12px}
summary{padding:12px 0;min-height:48px;cursor:pointer;font-weight:600}
summary small{display:block;font-weight:400;color:var(--soft);font-size:14px}
table{border-collapse:collapse;width:100%;margin:4px 0 10px}
th,td{text-align:right;padding:7px 4px;border-top:1px solid var(--rule);
font-variant-numeric:tabular-nums}
th:first-child,td:first-child{text-align:left}thead th{border:0;font-size:13px;color:var(--soft)}
a{color:var(--link)}.map{display:inline-block;padding:10px 0;min-height:44px}
.road{border-top:1px solid var(--rule);padding:8px 0;display:flex;gap:10px;align-items:center;
justify-content:space-between}.road:first-child{border:0}.road b{overflow-wrap:anywhere}
.road div{min-width:0}.road .map{flex:none}
svg{display:block;width:100%;height:auto;background:var(--page);border-radius:8px;margin:4px 0}
polyline{fill:none;stroke-linejoin:round;stroke-linecap:round}
polyline.was{stroke:var(--was);stroke-width:6;stroke-dasharray:1 9}
polyline.now{stroke:var(--now);stroke-width:2.5}
.end{fill:var(--ink)}svg text{fill:var(--card);font-size:10px;font-weight:700;text-anchor:middle}
.key span{display:inline-block;width:22px;height:0;vertical-align:middle;margin-right:5px;
border-top:3px solid var(--now)}.key span.was{border-top:5px dotted var(--was);margin-left:14px}
.lines{font-size:13px;overflow-wrap:anywhere;padding-bottom:10px}
"""


def _e(value) -> str:
    return escape(str(value), quote=True)


def _day(build: str) -> str:
    try:
        when = dt.datetime.strptime(build[:16], "%Y%m%dT%H%M%SZ")
    except ValueError:
        return build or "unknown"
    return f"{when:%b} {when.day}, {when.year}"


def level(step: float | None) -> str:
    if step is None:
        return "unrated"
    return "Avoid" if step >= 5 else f"LTS {step:g}"


def _change(road: dict) -> str:
    if road["way"] == "closed":
        return f"{level(road['old'])}, now closed to bikes"
    if road["way"] == "reopened":
        return f"was closed to bikes, now {level(road['new'])}"
    return f"{level(road['old'])} to {level(road['new'])}"


def _map_link(lat, lon) -> str:
    if lat is None or lon is None:
        return ""
    lat, lon = f"{float(lat):.5f}", f"{float(lon):.5f}"
    return (
        f'<a class="map" rel="noreferrer" target="_blank" href="https://www.openstreetmap.org/'
        f'?mlat={lat}&amp;mlon={lon}#map=16/{lat}/{lon}">Map</a>'
    )


def _road(road: dict) -> str:
    where = f" · {_e(road['area'])}" if road.get("area") else ""
    return (
        f'<div class="road"><div><b>{_e(road["name"])}</b><br>{_e(_change(road))}'
        f'<br><span class="soft">{_mi(road["miles"])} mi{where}</span></div>'
        f"{_map_link(road['lat'], road['lon'])}</div>"
    )


def _checks_html(found: list[dict]) -> str:
    words = {"look": "Look at this", "unknown": "Not checked", "ok": "Fine"}
    items = [
        f'<li class="{c["state"]}"><b>{words[c["state"]]}</b>{_e(c["text"])}</li>' for c in found
    ]
    return f'<ul class="checks">{"".join(items)}</ul>'


def _miles_html(miles: dict) -> str:
    rows = [
        f"<tr><td>{name}</td><td>{_mi(miles['old'][k])}</td><td>{_mi(miles['new'][k])}</td>"
        f"<td>{miles['new'][k] - miles['old'][k]:+,.0f}</td></tr>"
        for k, name in LEVELS
    ]
    return (
        "<table><thead><tr><th>Miles</th><th>Old</th><th>New</th><th>Change</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


FIGURES = (
    ("Time", "minutes", lambda v: f"{v:.0f} min"),
    ("Distance", "miles", lambda v: f"{v:.1f} mi"),
    ("On LTS 3", "lts3_mi", lambda v: f"{v:.1f} mi"),
    ("On LTS 4 or worse", "lts4_mi", lambda v: f"{v:.1f} mi"),
)


def _trip_html(trip: dict, is_open: bool) -> str:
    new, old = trip["new"], trip["old"]
    name = f"{_e(trip['name'])} · {_e(trip['ride'])}"
    if trip["state"] != "planned":
        why = "does not plan on the new map" if trip["state"] == "broken" else "not reached"
        return f'<div class="card"><b>{name}</b><br>{why}</div>'
    brief = ", ".join(in_words(f, old, new) for f in trip["findings"]) or (
        "about the same" if old else f"{new['minutes']:.0f} min, {new['miles']:.1f} mi"
    )
    rows = "".join(
        f"<tr><td>{label}</td>"
        + (f"<td>{_cell(old, key, show)}</td>" if old else "")
        + f"<td>{_cell(new, key, show)}</td></tr>"
        for label, key, show in FIGURES
    )
    head = "<th></th>" + ("<th>Old</th>" if old else "") + "<th>New</th>"
    return (
        f"<details{' open' if is_open else ''}><summary>{name}<small>{_e(brief)}</small></summary>"
        f"{drawing(new.get('line'), (old or {}).get('line'))}"
        f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></details>"
    )


def _cell(row: dict, key: str, show) -> str:
    return "–" if row.get(key) is None else show(row[key])


def _code_place(state: str, headline: str, under: str) -> str:
    """The approval code's card, hidden in a comment and on one line: box-rebuild.sh takes it out of
    the comment, with the code, once the beta's bundle is final. With no bundle it stays hidden."""
    warn = "" if state == "ok" else f"<b>{headline}. {_e(under)}</b><br>"
    return (
        '<!--code <div class="card">Approval code: <b>APPROVAL-CODE</b><br>'
        f"{warn}To ship this map, add <code>--go APPROVAL-CODE --accept-later-overrides</code> to "
        "the ship-held line. Any ratings changed on the PC since this build started wait for the "
        "next map.</div> code-->"
    )


def page(
    facts: dict,
    new_routes: dict | None = None,
    old_routes: dict | None = None,
    trips: dict | None = None,
    boxes: dict | None = None,
    sample: bool = False,
    made: str = "",
) -> str:
    trips = trips or {}
    planned = trips_of(new_routes, old_routes, trips)
    found = checks(facts, planned)
    state, headline, under = verdict(found)
    build, old_build = facts.get("build", ""), facts.get("old_build", "")
    out = [
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex"><meta name="referrer" content="no-referrer">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f"<title>{'SAMPLE: ' if sample else ''}Map change report {_e(_day(build))}</title>"
        f"<style>{STYLE}</style></head><body>"
    ]
    if sample:
        out.append('<div class="sample">SAMPLE DATA. These numbers are made up.</div>')
    compared = (
        "Its roads were not compared with the old map's."
        if len(_missing(facts)) == len(PARTS)
        else f"Compared with the {_e(_day(old_build))} map this build was sent. If riders are on a "
        "different map, the change for them differs."
    )
    out.append(
        f'<main><section class="verdict {state}"><h1>{headline}</h1><p>{_e(under)}</p></section>'
        f'<p class="soft">New map {_e(_day(build))}. {compared}</p>'
        f"\n{_code_place(state, headline, under)}\n"
    )
    bad = [c for c in found if c["state"] != "ok"]
    if bad:
        out.append(_checks_html(bad))

    changed = facts.get("changed") or {}
    totals = changed.get("totals") or {}

    def total(kind: str) -> str:
        return _mi(totals.get(kind, {}).get("miles", 0.0))

    only = facts.get("unpaired")
    if facts.get("miles") or changed or only:
        out.append("<h2>Stress</h2>")
    if changed:
        out.append(
            f'<div class="card">On roads in both maps: <b>{total("calmer")} mi calmer, '
            f"{total('busier')} mi more stressful</b><br>{total('reopened')} mi newly open to "
            f"bikes, {total('closed')} mi newly closed</div>"
        )
    if only:
        out.append(
            f'<div class="card">Only in the new map: <b>{_mi(only["new_miles"])} mi</b><br>Only in '
            f"the old map: <b>{_mi(only['gone_miles'])} mi</b><br>"
            '<span class="soft">A road that was split or redrawn counts in both. Sidewalks count '
            "too.</span></div>"
        )
    if facts.get("miles"):
        out.append(f'<div class="card">{_miles_html(facts["miles"])}</div>')

    roads = changed.get("roads") or []
    if changed:
        out.append("<h2>Biggest changes</h2>")
        out.append(
            f'<div class="card">{"".join(map(_road, roads[:ROADS_SHOWN]))}</div>'
            if roads
            else '<div class="card">No named road changed.</div>'
        )
        if len(roads) > ROADS_SHOWN:
            rest = roads[ROADS_SHOWN:]
            out.append(
                f"<details><summary>{len(rest)} more</summary>{''.join(map(_road, rest))}</details>"
            )
        if changed.get("unnamed_miles"):
            out.append(
                f'<p class="soft">Another {_mi(changed["unnamed_miles"])} mi changed on roads and '
                "paths with no name.</p>"
            )

    out.append("<h2>Test routes</h2>")
    if planned is None:
        out.append('<div class="card">None were planned on this build.</div>')
    else:
        if any(t["old"] for t in planned):
            out.append(
                '<p class="soft key"><span></span>New<span class="was"></span>Old. All at weekday '
                "rush hour, each planned by its own map's app version.</p>"
            )
        out += [_trip_html(t, False) for t in planned if t["state"] == "broken"]
        ran = [t for t in planned if t["state"] == "planned"]
        out += [_trip_html(t, i == 0) for i, t in enumerate(t for t in ran if t["findings"])]
        for label, group in (
            ("about the same", [t for t in ran if t["old"] and not t["findings"]]),
            ("with no old route to compare", [t for t in ran if not t["old"]]),
            ("not reached", [t for t in planned if t["state"] == "late"]),
        ):
            if group:
                out.append(
                    f"<details><summary>{len(group)} {label}</summary>"
                    f"{''.join(_trip_html(t, False) for t in group)}</details>"
                )
    gaps = untested_areas(facts, trips, boxes or {})
    if gaps:
        out.append(f'<p class="soft">No test route starts or ends in: {_e(", ".join(gaps))}.</p>')

    out.append("<h2>Details</h2>")
    good = [c for c in found if c["state"] == "ok"]
    if good:
        out.append(
            f"<details><summary>{len(good)} checks passed</summary>{_checks_html(good)}</details>"
        )
    if facts.get("stress_changes"):
        lines = "<br>".join(_e(line.strip()) for line in facts["stress_changes"])
        out.append(
            "<details><summary>By county<small>The home PC's stress change report. It counts road "
            f"pieces, sidewalks too, so it differs from the miles above.</small></summary><div "
            f'class="lines">{lines}</div></details>'
        )
    out.append(
        '<p class="soft">This page approves nothing. Riders\' suggestions and ratings still '
        "waiting on an agency are not in it. The limits these checks use are our default, "
        f"unmeasured. Made {_e(made or 'by the build box')}.</p></main>"
        "</body></html>"
    )
    return "".join(out) + "\n"


def _load(path: str | None) -> dict | None:
    """A JSON file, or None where it is missing or cut short: the page is made without it."""
    try:
        found = json.loads(Path(path).read_text()) if path else None
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _write(path: Path, text: str) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(text)
    part.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--facts", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--routes", default=None)
    parser.add_argument("--old-routes", default=None)
    root = Path(__file__).resolve().parents[2]
    parser.add_argument("--trips", default=str(root / "fixtures/scorecard/trips.json"))
    parser.add_argument("--build", default="", help="the new map's, where the facts are missing")
    parser.add_argument("--old-build", default="")
    parser.add_argument(
        "--keep-routes", type=Path, help="copy --routes here, only if every trip was reached"
    )
    parser.add_argument("--sample", action="store_true", help="mark the page as sample data")
    args = parser.parse_args(argv)
    facts = _load(args.facts)
    if facts is None:
        print("change report: the maps were not compared; the page says so")
        facts = {"build": args.build, "old_build": args.old_build}
    routes = _load(args.routes)
    if args.keep_routes and whole(routes):
        _write(args.keep_routes, json.dumps(routes))
    text = page(
        facts,
        routes,
        _load(args.old_routes),
        _load(args.trips),
        facts.get("boxes"),
        sample=args.sample,
        made=dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC"),
    )
    _write(args.out, text)
    print(f"change report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
