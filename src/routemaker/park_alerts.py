"""Trail closures from the park agencies that run the trails (v0.26.0).

Backlog 2026-11-12, item 8, which the owner approved ("Let's get the top 12"): the owner's own
reported misses were trail closures (the Cross County Trail at Lake Accotink, the Met Branch
Trail), and a trail closure usually has no way round nearby, so it is learnt at the barrier. The
agencies post them only as words on their own pages, with no feed and no map:

- **NOVA Parks** (the W&OD Trail): one page an alert, each linked from the site's home page
  (`nova_links`, `nova_item`), e.g. "W&OD - November 17-24. Trail Detours Will be in Place for
  Construction in Falls Church at Grove Ave, N. West St, Park Ave."
- **NPS, C&O Canal**: the "Towpath and Park Conditions" page lists each place by its milepost
  ("Little Falls (MP 4.7)") and its state ("Open", "Closed", "Work Alert", "Detour")
  (`choh_items`). A closure that names mileposts is drawn along the towpath between them from
  the mile lines the app already has (`trail_lines`, from `trail-miles.json`), not as a
  park-wide notice (the NPS alerts feed, `dc_closures.parse_nps`, stays park-level).
- **Anne Arundel County Recreation and Parks** (the B&A Trail, the WB&A's county end): its
  "Closings, Cancellations, & Delays" list (`aacounty_items`).

Montgomery Parks, Arlington County and Prince George's parks are not read yet: none was found to
post trail closures on one public page a script can read (2026-11-12: Montgomery Parks posts
them as news items, Arlington's pages refuse scripts, Prince George's alerts page is filled by
script from Nixle). docs/OPERATIONS.md, "Park agency trail closures", has what was checked.

As for Fairfax's park alerts (`routemaker.fcpa`), a person reads each new item and a closure goes
in `src/core/geodata/park-closures.json` (the DDOT advisories' shape, `ddot_advisories.parse`;
each closure's `project` names its agency) only as the owner's rule for these says:
`scripts/park_alerts.py watch` lists the items not yet in the file's `seen` list, an agency at a
time, trail ones first. They are real closures (source "park_alert"), routed round, whole days,
gone after their last day.

Pure: no network, no database. `core.workzones.snapshot` adds `zones(now)` to the snapshot.
"""

from __future__ import annotations

import hashlib
import heapq
import html
import itertools
import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urljoin

from . import ddot_advisories
from . import workzones as wz

SOURCE = "park_alert"
GEODATA = Path(__file__).resolve().parents[1] / "core" / "geodata" / "park-closures.json"
TRAIL_MILES = (
    Path(__file__).resolve().parents[2] / "frontend" / "src" / "amenity-data" / "trail-miles.json"
)
MILE_M = 1609.344


@dataclass(frozen=True)
class Agency:
    key: str
    name: str
    page: str


NOVA = Agency("nova", "NOVA Parks", "https://www.novaparks.com/")
CHOH = Agency("choh", "NPS, C&O Canal", "https://www.nps.gov/choh/planyourvisit/conditions.htm")
AACOUNTY = Agency(
    "aacounty",
    "Anne Arundel County Recreation and Parks",
    "https://www.aacounty.org/recreation-parks/about-us/closings-cancellations",
)
AGENCIES = {a.key: a for a in (NOVA, CHOH, AACOUNTY)}


@lru_cache(maxsize=1)
def _loaded() -> tuple[tuple[ddot_advisories.Closure, ...], str]:
    closures, updated = ddot_advisories.parse(json.loads(GEODATA.read_text()))
    return tuple(closures), updated


def updated() -> str:
    """The day the file last changed: the source's "read at"."""
    return _loaded()[1]


def zones(now: datetime, closures=None) -> list[wz.Zone]:
    """The closures not yet past their last day: in force now or later."""
    found = _loaded()[0] if closures is None else closures
    return [z for c in found if c.end > now for z in ddot_advisories.zones_of(c, SOURCE)]


def check_due(today: date) -> list[str]:
    """What to check in the file: a guessed last day close by, or the file not read for a while
    (`ddot_advisories.reminders`)."""
    closures, read = _loaded()
    return ddot_advisories.reminders("Park agency trail alerts", closures, read, today)


# --- Finding new alerts (scripts/park_alerts.py watch) ----------------------------------------


@dataclass(frozen=True)
class Item:
    agency: str  # `Agency.key`
    place: str  # "W&OD", "Little Falls (MP 4.7)", "B&A Trail Closure"
    text: str  # the item's words, white space made single
    link: str  # the item's own page, else the agency's
    key: str  # what `seen` keeps: a hash of the words, so an edited item is read again
    miles: tuple[float, float] | None = None  # C&O: the mileposts it names

    @property
    def trail(self) -> bool:
        """Whether it may close a way a bicycle uses: a trail, a towpath, a bridge, a path."""
        return _TRAIL.search(f"{self.place} {self.text}") is not None


_TRAIL = re.compile(
    r"\b(\w*trails?|towpath|w&od|b&a|wb&a|\w*bridges?|aqueducts?|boardwalks?|paths?|greenway"
    r"|underpass|tunnel|detour(?:ed|s)?|culverts?|crossings?)\b",
    re.I,
)


# A comment ends as a browser ends it: at "-->", "--!>" or an immediate ">", else with the page.
_NOT_SHOWN = re.compile(
    r"(?is)<!--(?:-?>|.*?(?:--!?>|\Z))|<(script|style|template|noscript|svg)\b.*?</\1>"
)


def shown(page: str) -> str:
    """A page without what its reader never sees: comments, scripts and templates. Agencies
    comment out an old notice and leave it in the page. One pass, so "<!--" in a script and a tag
    in a comment each stay with the one they are in."""
    return _NOT_SHOWN.sub(" ", page)


def _text(fragment: str) -> str:
    """An HTML fragment's words, tags dropped and white space made single."""
    words = html.unescape(re.sub(r"<[^>]+>", " ", shown(fragment)))
    return re.sub(r"\s+", " ", words).strip()


def _item(agency: str, place: str, text: str, link: str, miles=None) -> Item:
    key = hashlib.sha1(f"{place}\n{text}".encode()).hexdigest()[:12]
    return Item(agency, place, text, link, key, miles)


# NOVA Parks: the home page links each alert ("/alert/<slug>").
_NOVA_LINK = re.compile(r'href="(/alert/[^"#?]+)"')


def nova_links(home: str) -> list[str]:
    """The alerts' pages the home page links, in its order, each once."""
    out: list[str] = []
    for path in _NOVA_LINK.findall(home):
        url = urljoin(NOVA.page, path)
        if url not in out:
            out.append(url)
    return out


_NOVA_TITLE = re.compile(r'<h2 class="page-title">(.*?)</h2>', re.S | re.I)
_NOVA_BODY = re.compile(r"field--name-body[^>]*>(.*?)</article>", re.S | re.I)


def nova_item(url: str, page: str) -> Item | None:
    """An alert's page: its title (the trail and the days, "W&OD -November 17-24. Trail Detours
    ...") and its body's words (the page's own `<h1>` is only "Park Alerts")."""
    title = _NOVA_TITLE.search(page)
    if title is None or not _text(title.group(1)):
        return None
    body = _NOVA_BODY.search(page, title.end())
    return _item(NOVA.key, _text(title.group(1)), _text(body.group(1)) if body else "", url)


# NPS, C&O Canal: "<h4>Little Falls (MP 4.7)</h4> <ul><li><span>Work Alert</span>, ...</li>".
_CHOH_PLACE = re.compile(r"<h4>(.*?)</h4>", re.S | re.I)
# A state's line: a list item that opens with a coloured state ("<li><span ...>Closed</span>, ..."),
# in a paragraph of its own at some places ("<li><p><span ...>Towpath Detour</span>").
_CHOH_STATE = re.compile(r"<li\b[^>]*>\s*(?:<p\b[^>]*>\s*)?<span\b", re.I)
_NUMBER = r"(\d+(?:\.\d+)?)"
_MILES = re.compile(rf"\bMP\s*{_NUMBER}", re.I)
# A stretch in the words: "Miles 106 - 106.8", "between milepost 84.4 and milepost 89.1".
_STRETCH = re.compile(
    rf"\b(?:miles?|mileposts?|MP)\s*{_NUMBER}\s*(?:-|–|to|and)\s*(?:miles?|mileposts?|MP)?\s*"
    rf"{_NUMBER}",
    re.I,
)
OPEN = re.compile(r"^\s*open\b", re.I)


# A place's heading, whatever its level or attributes.
_CHOH_HEADING = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1>", re.S | re.I)


# A list item that opens with other emphasis, where a state is expected.
_CHOH_OTHER_STATE = re.compile(r"<li\b[^>]*>\s*(?:<p\b[^>]*>\s*)?<(?:strong|b|em|i|u|font)\b", re.I)


def choh_unread(page: str) -> int:
    """How much of the page the reader below cannot see: places with a milepost that have no state
    or an unknown heading, and items whose state is marked up another way. None on 2026-12-23."""
    places = list(_CHOH_PLACE.finditer(page))
    ends = [*(m.start() for m in places), len(page)][1:]
    read = other = 0
    for m, end in zip(places, ends, strict=True):
        if _MILES.search(_text(m.group(1))):
            # To the next heading: the last place is followed by the page's other lists.
            block = re.split(r"<h[1-6]\b", page[m.end() : end], maxsplit=1, flags=re.I)[0]
            read += bool(_CHOH_STATE.search(block))
            other += len(_CHOH_OTHER_STATE.findall(block))
    named = sum(bool(_MILES.search(_text(m.group(2)))) for m in _CHOH_HEADING.finditer(page))
    return named - read + other


def choh_items(page: str) -> list[Item]:
    """The conditions page's states that are not plain "Open", one item each, with the place's
    mileposts: a closed parking lot is listed too (the trail ones come first in the watch)."""
    out = []
    places = list(_CHOH_PLACE.finditer(page))
    for n, match in enumerate(places):
        place = _text(match.group(1))
        end = places[n + 1].start() if n + 1 < len(places) else len(page)
        block = page[match.end() : end]
        cut = re.search(r"<h[1-3]\b", block, re.I)
        block = block[: cut.start()] if cut else block
        found = _MILES.search(place)
        states = [m.start() for m in _CHOH_STATE.finditer(block)]
        for k, start in enumerate(states):
            line = _text(block[start : states[k + 1] if k + 1 < len(states) else len(block)])
            label, _comma, words = line.partition(",")
            label, words = label.strip(), words.strip(" ,")
            if not label or OPEN.match(label):
                continue
            stretch = _STRETCH.search(line)
            if stretch:
                miles = (float(stretch.group(1)), float(stretch.group(2)))
            elif found:
                miles = (float(found.group(1)),) * 2
            else:
                miles = None
            out.append(_item(CHOH.key, place, f"{label}: {words}", CHOH.page, miles))
    return out


# Anne Arundel: "<div class="zn-alert-list-entry ..."> badge, "<h3 class="zn-title">", body.
_AA_ENTRY = re.compile(r'<div class="zn-alert-list-entry\b', re.I)
_AA_BADGE = re.compile(r'<span class="badge[^"]*">(.*?)<', re.S | re.I)
_AA_TITLE = re.compile(r'<h3 class="zn-title">(.*?)</h3>', re.S | re.I)
_AA_BODY = re.compile(r'<div class="zn-body">(.*?)</div>', re.S | re.I)


_AA_HEADING = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.S | re.I)


_AA_EMPTY = re.compile(r'class="alerts-list-paragraph">\s*</div>', re.I)


def aacounty_unread(page: str) -> int:
    """How many of the entries the reader below cannot see, by their boxes, titles or words."""
    starts = [m.start() for m in _AA_ENTRY.finditer(page)]
    ends = [*starts, len(page)][1:]
    entries = [page[a:b] for a, b in zip(starts, ends, strict=True)]
    whole = sum(bool(_AA_TITLE.search(e) and _AA_BODY.search(e)) for e in entries)
    return max(len(entries), len(_AA_TITLE.findall(page))) - whole


def aacounty_page(page: str) -> bool:
    """Whether `page` is the closings page with no entry: its own heading, and its list empty. Not
    seen live: that the list stays in the page when empty is assumed, and one without it is not
    read."""
    return _AA_EMPTY.search(page) is not None and any(
        _text(m.group(1)).lower().startswith("closings, cancellations")
        for m in _AA_HEADING.finditer(page)
    )


def aacounty_items(page: str) -> list[Item]:
    """The closings list's entries: badge ("Closed"), title and words."""
    out = []
    starts = [m.start() for m in _AA_ENTRY.finditer(page)]
    for n, start in enumerate(starts):
        entry = page[start : starts[n + 1] if n + 1 < len(starts) else len(page)]
        title = _AA_TITLE.search(entry)
        if title is None:
            continue
        badge = _AA_BADGE.search(entry)
        body = _AA_BODY.search(entry)
        label = _text(badge.group(1)) if badge else ""
        words = _text(body.group(1)) if body else ""
        text = f"{label}: {words}" if label else words
        out.append(_item(AACOUNTY.key, _text(title.group(1)), text, AACOUNTY.page))
    return out


def unseen(items: list[Item], seen: set[str]) -> list[Item]:
    """The items not yet read, trail ones first, each kind in the page's order."""
    fresh = [i for i in items if i.key not in seen]
    return [i for i in fresh if i.trail] + [i for i in fresh if not i.trail]


# --- The C&O and the GAP by milepost (scripts/park_alerts.py towpath) --------------------------


def _metres(a, b) -> float:
    """Metres between two (lon, lat) points (haversine)."""
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_008.8 * math.asin(math.sqrt(h))


def _between(a, b, share: float) -> tuple[float, float]:
    return (round(a[0] + (b[0] - a[0]) * share, 5), round(a[1] + (b[1] - a[1]) * share, 5))


# The trails whose closures name mileposts, by closure source: the words their lines' names in
# `trail-miles.json` hold, how far either side of a closure at one milepost is closed, and whether
# its pieces are ordered and joined by their miles (the GAP's, cut every 5 miles; the C&O's only
# where two pieces of one name touch, so its older closures keep their keys). Any other trail with
# a mile line is found by the way's name (`trail_lines`), 50 m either side, joined.
MILE_TRAILS = {
    # The C&O's posts are tenths ("Little Falls (MP 4.7)"): 50 m either side, our default.
    "choh": ("chesapeake and ohio canal", 50.0, False),
    # A GAP alert names one whole mile ("GAP Mile 88"): about half a mile either side, our
    # default, unmeasured.
    "gap": ("great allegheny passage", MILE_M / 2, True),
}


def trail_lines(trail: str, first_mile: float, last_mile: float, data: dict | None = None) -> list:
    """A MILE_TRAILS trail's (or a trail named as the page names it, "W&OD Trail") lines between
    two mileposts, cut from `trail-miles.json`. Uncovered stretches get no line. The C&O, like the
    GAP, may now be drawn from one milepost. A trail found by the page's name gets no line when
    the name finds more than one trail, or more than one section numbered alike (the WB&A's)."""
    if trail in MILE_TRAILS:
        words, one_post_m, joined = MILE_TRAILS[trail]
    else:
        words, one_post_m, joined = None, 50.0, True  # 50 m: our default
    if not (words or trail.strip()):
        return []
    if data is None:
        data = json.loads(TRAIL_MILES.read_text())
    low, high = sorted((first_mile * MILE_M, last_mile * MILE_M))
    if high - low < 1.0:
        low, high = low - one_post_m, high + one_post_m
    out = []
    names = set()
    for piece in data.get("trails") or []:
        name = str(piece.get("n", ""))
        if not (words in name.lower() if words else _named({"name": name}, trail)):
            continue
        names.add(name)
        along = float(piece.get("s") or 0.0)
        points = [tuple(p) for p in piece.get("l") or []]
        cut: list[tuple[float, float]] = []
        cut_at = along
        for a, b in zip(points, points[1:], strict=False):
            length = _metres(a, b)
            start, end = along, along + length
            if end > low and start < high and length > 0:
                if not cut:
                    cut_at = max(start, low)
                    cut.append(_between(a, b, max(0.0, (low - start) / length)))
                point = _between(a, b, min(1.0, (high - start) / length))
                if point != cut[-1]:
                    cut.append(point)
            along = end
        if len(cut) >= 2:
            out.append((cut_at, min(along, high), name, [list(p) for p in cut]))
    out.sort(key=lambda o: o[0])  # from mile 0 on
    if not joined:
        runs = [
            line
            for _, pieces in itertools.groupby(out, key=lambda o: o[2])
            for line in _joined([line for *_, line in pieces])
        ]
        return sorted(runs, key=lambda line: -line[0][0])  # Georgetown westward
    lines = _joined([line for *_, line in out])
    alike = any(b[0] < a[1] and b[-1][0] != a[-1][-1] for a, b in itertools.pairwise(out))
    if not words and (len(names) > 1 or alike):
        return []  # which trail, or which section, the page means is not known
    return lines


def _joined(lines: list[list]) -> list[list]:
    """Lines where one ends where the next begins made one (the GAP's mile line comes in pieces,
    each with its own `s`)."""
    out: list[list] = []
    for line in lines:
        if out and out[-1][-1] == line[0]:
            out[-1] = out[-1] + line[1:]
        else:
            out.append(line)
    return out


# --- A trail between two cross streets (scripts/park_alerts.py between) -----------------------

# A cross street that does not share a node with the trail (a bridge, an underpass, a gap in the
# mapping) still meets it where it passes this close: our default, unmeasured.
CROSSING_NEAR_M = 60.0
# The most points a drawn closure takes (core.reviewed_closures.LINE_MAX_POINTS).
LINE_POINTS_MAX = 200


_FILLER = {"&", "and", "the", "of"}


def _initials(words: list[str]) -> str:
    return "".join(w[0] for w in words if w not in _FILLER)


ORDINALS = {
    word: f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    for n, word in enumerate(
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth"
        " thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth"
        " twentieth".split(),
        start=1,
    )
}


def _key(name: str) -> str:
    """A name as a page and the map must share it: "Fourth St." and "4th Street" alike."""
    from .dc_closures import street_key

    # The quadrant is kept: "Fourth Street NW" is not 4th Street Southwest.
    return " ".join(ORDINALS.get(w, w) for w in street_key(name).split())


def _named(tags: dict, name: str) -> bool:
    """Whether the way's name holds `name`, or `name` shortens it the agencies' way ("B&A
    Trail" for OpenStreetMap's "Baltimore & Annapolis Trail"; "Fourth St" for "4th Street")."""
    wanted = name.lower().split()
    wanted_key = f" {_key(name)} "
    short = re.fullmatch(r"([a-z]+)&([a-z]+)", wanted[0]) if wanted else None
    for key in ("name", "alt_name", "official_name", "old_name", "short_name"):
        have = str(tags.get(key, "")).lower().split()
        if not have:
            continue
        if " ".join(wanted) in " ".join(have):
            return True
        if wanted_key.strip() and wanted_key in f" {_key(str(tags[key]))} ":
            return True
        if short:
            tail = wanted[1:]  # "trail": the words after the initials, the same in both
            head = have[: len(have) - len(tail)]
            if have[len(head) :] == tail and _initials(head) == short.group(1) + short.group(2):
                return True
    return False


def _read_ways(elements: list[dict], trail: str) -> tuple[dict, list, list, dict]:
    """From OpenStreetMap's own elements: each node's place, the ways, those named `trail`, and
    the trail's nodes each with its neighbors' distances."""
    nodes = {
        e["id"]: (float(e["lon"]), float(e["lat"]))
        for e in elements
        if e.get("type") == "node" and "lat" in e
    }
    ways = [e for e in elements if e.get("type") == "way" and e.get("nodes")]
    trail_ways = [w for w in ways if _named(w.get("tags") or {}, trail)]
    graph: dict[int, dict[int, float]] = {}
    for way in trail_ways:
        ids = [n for n in way["nodes"] if n in nodes]
        for a, b in zip(ids, ids[1:], strict=False):
            length = _metres(nodes[a], nodes[b])
            graph.setdefault(a, {})[b] = length
            graph.setdefault(b, {})[a] = length
    return nodes, ways, trail_ways, graph


def stretch_between(elements: list[dict], trail: str, first: str, second: str) -> list | None:
    """The trail's line from where it meets one cross street to where it meets the other, as
    [[lon, lat], ...] with at most `LINE_POINTS_MAX` points, from OpenStreetMap's own elements
    (the API's map call: nodes with lat/lon, ways with node lists and tags). The trail is every
    way whose name contains `trail`; a street meets it at a shared node, else at the trail node
    nearest the street within `CROSSING_NEAR_M`. None where the trail, either street or a path
    along the trail between them is not found: then the place is not clear, and a person decides.
    """
    nodes, ways, trail_ways, graph = _read_ways(elements, trail)
    if not graph:
        return None

    def meeting(street: str) -> int | None:
        street_ways = [
            w for w in ways if _named(w.get("tags") or {}, street) and w not in trail_ways
        ]
        street_nodes = [n for w in street_ways for n in w["nodes"] if n in nodes]
        shared = [n for n in street_nodes if n in graph]
        if shared:
            return shared[0]
        best = None
        for t in graph:
            for n in street_nodes:
                away = _metres(nodes[t], nodes[n])
                if away <= CROSSING_NEAR_M and (best is None or away < best[0]):
                    best = (away, t)
        return None if best is None else best[1]

    start, end = meeting(first), meeting(second)
    if start is None or end is None or start == end:
        return None
    # Shortest path along the trail (Dijkstra).
    done: dict[int, int | None] = {}
    queue = [(0.0, start, None)]
    while queue:
        far, node, came = heapq.heappop(queue)
        if node in done:
            continue
        done[node] = came
        if node == end:
            break
        for other, length in graph[node].items():
            if other not in done:
                heapq.heappush(queue, (far + length, other, node))
    if end not in done:
        return None
    path = [end]
    while done[path[-1]] is not None:
        path.append(done[path[-1]])
    path.reverse()
    points = [nodes[n] for n in path]
    if len(points) > LINE_POINTS_MAX:
        step = (len(points) - 1) / (LINE_POINTS_MAX - 1)
        points = [points[round(i * step)] for i in range(LINE_POINTS_MAX)]
    return [[round(lon, 7), round(lat, 7)] for lon, lat in points]


def stretch_near(
    elements: list[dict], trail: str, place: str, spots: list, reach_m: float, half_m: float
) -> list | None:
    """The trail's line `half_m` either way of where it meets the street `place`, or, where no
    street on the map has that name, of its point nearest `spots` (the place's search hits)
    within `reach_m`. None where there is none, or the street meets it at places more than
    `half_m` apart."""
    nodes, ways, trail_ways, graph = _read_ways(elements, trail)
    street = [
        w
        for w in ways
        if (w.get("tags") or {}).get("highway") and _named(w["tags"], place) and w not in trail_ways
    ]
    street_nodes = {n for w in street for n in w["nodes"] if n in nodes}
    met = [n for n in graph if n in street_nodes]
    if street and not met:
        near = [(min(_metres(nodes[t], nodes[n]) for n in street_nodes), t) for t in graph]
        met = [t for away, t in sorted(near) if away <= CROSSING_NEAR_M]
    elif not street and spots:
        near = [(min(_metres(nodes[t], s) for s in spots), t) for t in graph]
        met = [t for away, t in sorted(near)[:1] if away <= reach_m]
    if not met or any(_metres(nodes[met[0]], nodes[n]) > half_m for n in met):
        return None

    def run(points: list) -> float:
        return sum(_metres(a, b) for a, b in zip(points, points[1:], strict=False))

    def out(came: int, node: int, left: float) -> list:
        """The trail's points from `came` through `node`, `left` on in all."""
        length = _metres(nodes[came], nodes[node])
        if length >= left:
            return [_between(nodes[came], nodes[node], left / length)]
        ahead = [n for n in graph[node] if n != came and n not in passed]
        passed.update(ahead)
        tails = [out(node, n, left - length) for n in ahead]
        return [nodes[node], *max(tails, key=lambda t: run([nodes[node], *t]), default=[])]

    start = met[0]
    passed = {start, *graph[start]}
    arms = [out(start, n, half_m) for n in graph[start]]
    # The two that go on furthest: at a fork the third is another branch.
    arms.sort(key=lambda arm: -run([nodes[start], *arm]))
    line = [*reversed(arms[0]), nodes[start], *(arms[1] if len(arms) > 1 else [])]
    return [[round(lon, 7), round(lat, 7)] for lon, lat in line]


__all__ = [
    "AGENCIES",
    "SOURCE",
    "Item",
    "aacounty_items",
    "check_due",
    "choh_items",
    "nova_item",
    "nova_links",
    "stretch_between",
    "stretch_near",
    "trail_lines",
    "MILE_TRAILS",
    "unseen",
    "updated",
    "zones",
]
