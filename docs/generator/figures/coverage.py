"""The maps of coverage.html, drawn from coverage-map.json (scripts/areas/draw_coverage_map.py).

An area's color is its level (CSS variables, coverage.py's style), and its number is on it, so
color is never the only cue."""

import json
import pathlib

from common import NARROW_W, figure, text

MAPS = json.loads(
    (pathlib.Path(__file__).resolve().parents[1] / "coverage-map.json").read_text(encoding="utf-8")
)
SHORT = {
    4: "4: live updates",
    3: "3: rated junctions",
    2: "2: transit",
    1: "1: roads, trails",
    0: "0: planned",
}
# Where an area's number goes, off its middle where a city's name or a small area is in the way.
MOVED = {
    "dc-baltimore": (-22, -8),
    "virginia": (-18, -22),
    "western-md-pittsburgh": (6, 18),
    "virginia-rest": (-60, 4),
    "maryland-delaware": (4, -6),
    "west-virginia": (-6, -26),
    "southwest-florida": (14, -22),
    "florida": (0, 26),
}
# Only a strip of it shows at the map's foot, too thin for a number: its stripes say planned.
UNNUMBERED = ("carolinas",)
# On the phone map only these cities are named; the rest would crowd.
PHONE_CITIES = ("New York", "Boston", "Buffalo")
LEFT_NAMES = ("Washington", "Charleston")
# Numbers of small pieces, set out to sea or beside them on the long-term map.
SPREAD = {"5": (4, 0), "7": (4, 4), "10": (6, 2), "31": (2, 0)}


def _fill(level, fid):
    return f'fill="url(#next-{fid})"' if level == 0 else f'class="l{level}"'


def _hatch(fid, k):
    """The stripes of an area next or planned: one pattern for the legend, one for the map's own units."""
    grown = MAPS["us"]["scale"] / k
    return (
        "<defs>"
        + "".join(
            f'<pattern id="next-{i}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45){t}">'
            f'<rect class="l0" width="6" height="6"/><line class="hatch" x1="1.5" y1="0" x2="1.5" y2="6"/></pattern>'
            for i, t in ((fid, ""), (f"{fid}-m", f" scale({grown:.4g})"))
        )
        + "</defs>"
    )


def _shapes(m, areas, fid, x, y, k, name=""):
    """The map's land, areas and lines at (x, y), `k` times its drawn size."""
    out = [
        f'<g{name} transform="translate({x},{y}) scale({k / m["scale"]:.4g})">',
        f'<path class="land" d="{m["land"]}"/>',
    ]
    out += [
        f'<path {_fill(a["level"], fid + "-m")} d="{m["areas"][a["key"]]}"/>'
        for a in areas
        if a["key"] in m["areas"]
    ]
    if m["states"]:
        out.append(f'<path class="state" d="{m["states"]}"/>')
    if m.get("pieces"):
        out.append(f'<path class="piece" d="{m["pieces"]}"/>')
    return "\n".join([*out, "</g>"])


def _badge(x, y, level, r=11):
    return (
        f'<circle class="badge" cx="{x}" cy="{y}" r="{r}"/>'
        f'<text class="tb" x="{x}" y="{y + 5}" text-anchor="middle">{level}</text>'
    )


def _labels(m, areas, x, y, k, cities):
    out = []
    for name, (cx, cy) in m["cities"].items():
        if name not in cities:
            continue
        px, py = round(x + cx * k), round(y + cy * k)
        left = name in LEFT_NAMES
        out.append(f'<circle class="city" cx="{px}" cy="{py}" r="2.5"/>')
        out.append(
            text(px + (-6 if left else 6), py + 4, name, "place", "end" if left else "start")
        )
    for a in areas:
        if a["key"] in m["labels"] and a["key"] not in UNNUMBERED:
            lx, ly = m["labels"][a["key"]]
            dx, dy = MOVED.get(a["key"], (0, 0))
            out.append(_badge(round(x + (lx + dx) * k), round(y + (ly + dy) * k), a["level"]))
    return "\n".join(out)


def _legend(fid, areas, x, y, step):
    out = []
    for i, level in enumerate(sorted({a["level"] for a in areas}, reverse=True)):
        out.append(
            f'<rect {_fill(level, fid)} stroke="currentColor" stroke-width="0.8" x="{x}" y="{y + i * step}" width="22" height="14"/>'
        )
        out.append(text(x + 29, y + i * step + 12, SHORT[level]))
    return "\n".join(out)


def _names(areas, level):
    return "; ".join(a["name"] for a in areas if a["level"] == level)


def _soon(areas):
    """The areas at level 0 in words: those next, then those planned."""
    next_ = _names([a for a in areas if not a.get("planned")], 0)
    planned = _names([a for a in areas if a.get("planned")], 0)
    return " ".join(
        f"{word}: {names}." for word, names in (("Next", next_), ("Planned", planned)) if names
    )


def today(areas):
    """The areas on the map and those next, by level: Virginia to Maine, and Southwest Florida beside it."""
    region, florida = MAPS["region"], MAPS["florida"]
    areas = [a for a in areas if a["key"] in region["areas"] or a["key"] in florida["areas"]]
    said = " ".join(
        f"Level {level}: {_names(areas, level)}." for level in (4, 3, 2, 1) if _names(areas, level)
    )
    desc = (
        f"Two maps, Virginia to Maine and Southwest Florida. On the map now: {said} {_soon(areas)}"
    )
    fid = "today"
    wide = "\n".join(
        [
            _hatch(fid, 1),
            _shapes(region, areas, fid, 0, 0, 1),
            _labels(region, areas, 0, 0, 1, region["cities"]),
            text(560, 16, "Southwest Florida", "tb"),
            _shapes(florida, areas, fid, 560, 22, 1),
            _labels(florida, areas, 560, 22, 1, florida["cities"]),
            text(560, 246, "Level", "tb"),
            _legend(fid, areas, 560, 256, 24),
        ]
    )
    k = NARROW_W / region["width"]
    top = round(region["height"] * k) + 24
    small = 0.8
    narrow = "\n".join(
        [
            _hatch(fid + "-n", k),
            _shapes(region, areas, fid + "-n", 0, 0, k),
            _labels(region, areas, 0, 0, k, PHONE_CITIES),
            text(4, top, "Southwest Florida", "tb"),
            _shapes(florida, areas, fid + "-n", 0, top + 6, small),
            _labels(florida, areas, 0, top + 6, small, florida["cities"]),
            text(172, top + 30, "Level", "tb"),
            _legend(fid + "-n", areas, 172, top + 40, 26),
        ]
    )
    return figure(
        fid,
        "The map's areas and their levels",
        desc,
        760,
        region["height"] + 4,
        wide,
        "Each area's number is its level. Striped areas are planned.",
        narrow=(top + round(florida["height"] * small) + 10, narrow),
    )


def long_term(areas, pieces):
    """The lower 48 in the planned pieces; on a phone the map is cut in two, west over east."""
    us = MAPS["us"]
    now = "; ".join(a["name"] for a in areas if a["level"])
    # One color for what is on the map: the numbers here are pieces, not levels.
    flat = [{**a, "level": 3 if a["level"] else 0} for a in areas]
    desc = (
        f"The lower 48 states divided into {len(pieces)} numbered pieces. Solid: on the map now, {now}. "
        f"{_soon(areas)} The pieces are listed by number under More, below."
    )
    fid = "pieces"

    def numbers(x, y, k, low, high):
        out = []
        for n, (px, py) in us["labels"].items():
            dx, dy = SPREAD.get(n, (0, 0))
            if low <= px < high:
                out.append(
                    text(round(x + px * k + dx), round(y + py * k + dy + 4), n, "num", "middle")
                )
        return "\n".join(out)

    wide = "\n".join(
        [_hatch(fid, 1), _shapes(us, flat, fid, 0, 0, 1), numbers(0, 0, 1, 0, us["width"])]
    )
    # Two windows on one drawing: the west's right edge and the east's left edge overlap a little.
    cut, k = 400, 0.78
    tall = round(us["height"] * k)
    west, east = round(cut * k), 760 - round(NARROW_W / k)
    n = fid + "-n"
    narrow = "\n".join(
        [
            _hatch(n, k),
            f'<defs><clipPath id="half-w"><rect x="0" y="0" width="{west}" height="{tall}"/></clipPath>'
            f'<clipPath id="half-e"><rect x="0" y="0" width="{NARROW_W}" height="{tall}"/></clipPath></defs>',
            text(4, 14, "West", "tb"),
            f'<g transform="translate(0,20)"><g clip-path="url(#half-w)">',
            _shapes(us, flat, n, 0, 0, k, ' id="lower-48"'),
            f"</g>{numbers(0, 0, k, 0, cut)}</g>",
            text(4, tall + 44, "East", "tb"),
            f'<g transform="translate(0,{tall + 50})"><g clip-path="url(#half-e)">'
            f'<use href="#lower-48" x="{-round(east * k)}"/></g>{numbers(-round(east * k), 0, k, cut, 760)}</g>',
        ]
    )
    return figure(
        fid,
        "The long-term map: the lower 48 in planned pieces",
        desc,
        760,
        us["height"] + 4,
        wide,
        "Solid: on the map today. Striped: planned. Numbers are pieces, not levels; their names are under More.",
        narrow=(2 * tall + 56, narrow),
    )
