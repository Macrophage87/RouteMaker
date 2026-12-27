"""What a rating's Why note says of the road's lanes and count, checked against its facts.

The 2026-12 look at Calvert St NW: the bridge was rated 3 on a rater note that said "2 lanes
each way", where DDOT and OSM record 2 lanes westbound and 1 eastbound, and nothing compared
the note's facts with the map's (the nightly skeptic checks the level only). This reads the
few forms raters write the facts in:

- lanes each way: "2 lanes each way", "two lanes in each direction", "one lane each way",
  "a lane each way", "2 lanes per direction";
- lanes in all: "4 lanes", "a two-lane road" (both directions together), and "4 lanes in both
  directions", which is read either way too (in all, or each way);
- lanes by direction: "one lane eastbound and two westbound", "2 lanes one way, 1 the other"
  (read as uneven lanes where it gives two figures; a note that ties lanes to a direction any
  other way is not read for lanes at all, never as "each way");
- a figure given as a floor: "at least two lanes this way", "3 or more lanes each way", "over 20,000
  cars a day", "one lane in at least one direction": more than it says is no disagreement, nor is a
  figure inside a range ("2 to 4 lanes" where the map has 3);
- a count: "9,000 cars a day", "about 12k vehicles/day", "8,000 to 15,000 cars a day". A count
  in a sentence or clause that speaks of another road ("the highway above carries 40,000 a
  day", `_OTHER_ROAD`) is not this road's and is not read; where the note gives several
  different counts, the one nearest "this street" (`_THIS_ROAD`) is read, and with no such
  words none is.

and says where they disagree with the way's facts: lanes each way that are not the lanes of
both directions (`lanes`, and `lanes_fewer` where the quieter one has fewer), lanes in all
that are neither the road's total nor its lanes a direction (a bare "2 lanes" is read either
way, and a note that may be read right is not called wrong; on a one-way way, which may be one
side of a divided road, the whole road's lanes are twice this side's unless the note calls the
road one-way), and a count more than
`COUNT_MARGIN` and more than `COUNT_FLOOR` cars a day outside the stated figure or range. Where
the note speaks of a turn lane, more lanes on the map than it says are not a disagreement: the
rater saw them and left them out. A
note that states none of these, or a way with no such fact, is not compared. Used by the
nightly rated-facts check (`core.rated_facts_live`) and
`scripts/analysis/note_fact_mismatches.py`.
"""

from __future__ import annotations

import re

# Our default, unmeasured: a count this far outside the note's figure or range disagrees.
COUNT_MARGIN = 0.2
# Our default, unmeasured: and this many cars a day, so a small count is not called wrong on the
# ratio alone (390 a day against a count of 203).
COUNT_FLOOR = 1000
# Counts below this are not a road's daily traffic (a "500 feet", a year, a route number).
MIN_COUNT = 300

_WORDS = {
    "a": 1,
    "a single": 1,
    "single": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
}
_N = r"(\d|a single|single|one|two|three|four|five|six|a)"
_OR_MORE = r"(?: or more|\+)?"
_KIND = r"(?:travel |through |traffic |general )?"
_EACH = (
    r"(?:each way|in each direction|each direction|per direction|a direction|in both directions)"
)
_RANGE = rf"(?:{_N}\s*(?:to|-|or)\s*)?"
# The note calls the road itself one-way ("two lanes one-way", "a one way street").
_ONE_WAY_ROAD = re.compile(r"\bone-way\b|\bone way (?:street|road|pair)\b", re.I)
_FIGURE = rf"{_RANGE}{_N}{_OR_MORE}[ -]{_KIND}lanes?"
_EACH_WAY = re.compile(rf"\b{_FIGURE} (?:of traffic )?{_EACH}", re.I)
# "N lanes" or "an N-lane road" not followed by a direction; not a bike, turn or parking lane.
_TOTAL = re.compile(rf"\b{_FIGURE}\b(?! (?:of traffic )?{_EACH})", re.I)
# A figure the note gives as the map's or a tag's, not as the road's ("map tags 4 lanes but the
# agency shows one"): not the rater's statement of the facts.
# Lanes tied to one direction of travel: "one lane eastbound", "two westbound lanes", "2 lanes
# one way, 1 the other". Not "one-way", the road's own one-wayness ("two lanes one-way").
_DIR = (
    r"(?:(?:north|south|east|west|in|out)[- ]?bound|(?:going|heading|toward|towards) "
    r"(?:north|south|east|west|downtown|the city)|(?:in |going )?the other(?: way| direction)?"
    r"|in (?:the )?(?:one|other) direction|one direction|one way)"
)
_BY_DIRECTION = re.compile(
    rf"\b{_N}[ -](?:(?:north|south|east|west|in|out)[- ]?bound)[ -]{_KIND}(lanes?)\b"
    rf"|\b{_N}[ -]{_KIND}(lanes?\s+)?(?:of traffic\s+)?{_DIR}\b",
    re.I,
)
# A sentence or clause that speaks of another road than this one: its count is not this road's.
_OTHER_ROAD = re.compile(
    r"\b(?:highway|freeway|interstate|expressway|beltway|turnpike|overpass|underpass|above|below"
    r"|parallel|nearby|next street|cross[- ]?street|side street|main road|other road"
    r"|unlike|compared (?:to|with)|versus|vs\.?|whereas|feeds?|feeding|merges?)\b",
    re.I,
)
# Words that point at this road, to pick among several counts.
_THIS_ROAD = re.compile(
    r"\bthis (?:street|road|block|stretch|segment|way|link|avenue|lane)\b|\bhere\b", re.I
)
# Where a clause ends: a semicolon, or a sentence's end (a full stop not inside a number).
_CLAUSE_END = re.compile(r";|[.!?](?=\s|$)")
_QUOTED = re.compile(r"\b(?:tags?|tagged|mapped as|map says|osm says)\b[^.;:]{0,12}$", re.I)
# A figure that is a floor: said before it ("at least two lanes"), after its number ("three or more
# lanes"), or of the directions ("one lane in at least one direction").
_FLOOR_BEFORE = re.compile(
    r"(?<!\bno )(?<!\bnot )(?<!\bnever )(?<!\brarely )"
    r"(?:\bat least|\bmore than|\bover|\babove)\s+(?:about\s+)?$",
    re.I,
)
_FLOOR_IN = re.compile(r"\bor more\b|\d\+", re.I)
_FLOOR_AFTER = re.compile(r"^[^,.;]{0,12}\bat least one (?:way|direction)\b", re.I)
_TURN_LANE = re.compile(
    r"(?<!\bno )(?<!\bwithout )(?<!\bwithout a )(?<!\bnot )\bturn(?:ing)?[ -]lanes?\b", re.I
)
_NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?k?)"
_COUNT = re.compile(
    rf"{_NUM}(?:\s*(?:to|-|–)\s*{_NUM})?(\+|\s*or more)?\s*"
    r"(?:cars|vehicles|vehicle trips)?\s*(?:a day|per day|/day|daily|a-day)",
    re.I,
)


def _lanes(text: str) -> int:
    text = text.lower()
    return int(text) if text.isdigit() else _WORDS[text]


def _count(text: str) -> int:
    text = text.lower().replace(",", "")
    if text.endswith("k"):
        return round(float(text[:-1]) * 1000)
    return round(float(text))


def _figures(found: re.Match) -> tuple[int, ...]:
    """The lane figures a match gives: one, or both ends of a range ("2 to 3 lanes")."""
    return tuple(sorted({_lanes(n) for n in found.group(1, 2) if n}))


def _floor(found: re.Match, note: str) -> bool:
    """Whether a match's figure is the least there is, not the figure itself."""
    return bool(
        _FLOOR_BEFORE.search(note[: found.start()])
        or _FLOOR_IN.search(found.group(0))
        or _FLOOR_AFTER.search(note[found.end() :])
    )


def _first(pattern: re.Pattern, note: str) -> re.Match | None:
    """The first match the note states as the road's own (not after "tags", `_QUOTED`)."""
    for found in pattern.finditer(note):
        if not _QUOTED.search(note[: found.start()]):
            return found
    return None


def _by_direction(note: str) -> tuple[int, ...] | None:
    """The lane figures the note ties to a direction of travel, in order ("one lane eastbound
    and two westbound": (1, 2)); None where it ties none. A match without the word "lane" is
    read only beside one with it ("two westbound" after "one lane eastbound"), and "one way"
    only with it (not "a one-way street")."""
    found = [m for m in _BY_DIRECTION.finditer(note) if not _QUOTED.search(note[: m.start()])]
    laned = [m for m in found if m.group(2) or m.group(4)]
    if not laned:
        return None
    figures = []
    for m in found:
        if not (m.group(2) or m.group(4)) and re.search(r"one way$", m.group(0), re.I):
            continue
        figures.append(_lanes(m.group(1) or m.group(3)))
    return tuple(figures)


def _clause(note: str, start: int, end: int) -> str:
    """The sentence or clause of `note` the span [start, end) lies in."""
    before = [m.end() for m in _CLAUSE_END.finditer(note, 0, start)]
    after = _CLAUSE_END.search(note, end)
    return note[before[-1] if before else 0 : after.start() if after else len(note)]


def _counts(note: str) -> list[tuple[int, int | None, tuple[int, int]]]:
    """(low, high, (start, end)) of each count the note gives as this road's (not in a clause that
    speaks of another road, `_OTHER_ROAD`)."""
    out = []
    for found in _COUNT.finditer(note):
        low = _count(found.group(1))
        high = _count(found.group(2)) if found.group(2) else low
        if found.group(2) and found.group(2).lower().endswith("k") and low < 1000:
            low = _count(found.group(1) + "k")  # "8-15k", "2.5 to 3k"
        if low < MIN_COUNT or _OTHER_ROAD.search(_clause(note, found.start(), found.end())):
            continue
        # "30,000+": no upper end.
        open_end = found.group(3) or _FLOOR_BEFORE.search(note[: found.start()])
        out.append((min(low, high), None if open_end else max(low, high), found.span()))
    return out


def stated(note: str) -> dict:
    """{"lanes_each_way": (n, ...), "lanes_total": (n, ...), "lanes_split": (more, fewer),
    "count": (low, high), "lanes_floor": True}: the facts the note states, each left out where it
    states none (lanes as the figures a range gives, "2 to 3 lanes"; `lanes_floor` where they are
    the least there are; high None: "30,000+")."""
    out: dict = {}
    note = note or ""
    directional = _by_direction(note)
    if directional is not None:
        # Lanes by direction: two figures are the two directions' (equal: each way); any other
        # number of them is not read, rather than misread.
        if len(directional) == 2:
            more, fewer = max(directional), min(directional)
            if more == fewer:
                out["lanes_each_way"] = (more,)
            else:
                out["lanes_split"] = (more, fewer)
    else:
        each = _first(_EACH_WAY, note)
        if each and each.group(0).lower().endswith("both directions"):
            # "4 lanes in both directions": 4 in all or 4 each way, read either way as lanes in all.
            out["lanes_total"] = _figures(each)
        elif each:
            out["lanes_each_way"] = _figures(each)
        else:
            total = _first(_TOTAL, note)
            if total and total.group(2).lower() not in ("a", "single", "a single"):
                out["lanes_total"] = _figures(total)
        lanes = each or (total if "lanes_total" in out else None)
        if lanes and _floor(lanes, note):
            out["lanes_floor"] = True
    counts = _counts(note)
    if len({(low, high) for low, high, _ in counts}) == 1:
        out["count"] = counts[0][:2]
    elif counts:
        here = [m.span() for m in _THIS_ROAD.finditer(note)]

        def gap(count: tuple) -> int:
            (start, end) = count[2]
            return min(max(h_start - end, start - h_end, 0) for h_start, h_end in here)

        if here:
            ranked = sorted(counts, key=gap)
            # Two counts as near as each other: neither is read.
            if len(ranked) == 1 or gap(ranked[0]) < gap(ranked[1]):
                out["count"] = ranked[0][:2]
    return out


def _plural(n: int) -> str:
    return "lane" if n == 1 else "lanes"


def _lanes_text(lanes: int, fewer: int | None) -> str:
    return f"{lanes} one way, {fewer} the other" if fewer else f"{lanes} each way"


def disagreements(
    note: str,
    *,
    lanes: int | None,
    lanes_fewer: int | None = None,
    oneway: bool | None = None,
    count: int | None = None,
) -> list[str]:
    """Where the note's facts disagree with the way's, in words ("says 2 lanes each way, the
    map has 2 one way, 1 the other"); empty where they agree or cannot be compared.
    `lanes` is the busier direction's through lanes, `lanes_fewer` the quieter one's where it
    has fewer, `oneway` whether the way is one-way (or one side of a divided road)."""
    said = stated(note)
    out = []
    fewer = lanes_fewer if lanes_fewer and lanes and lanes_fewer < lanes else None
    # More lanes than the note says are no disagreement where it gives a floor or left out turn
    # lanes.
    more_ok = said.get("lanes_floor") or bool(_TURN_LANE.search(note or ""))

    def fits(n: int, figures: tuple[int, ...]) -> bool:
        return figures[0] <= n and (n <= figures[-1] or more_ok)

    if lanes and "lanes_each_way" in said and not oneway:
        figures = said["lanes_each_way"]
        if not fits(lanes, figures) or (fewer is not None and not fits(fewer, figures)):
            n = " to ".join(str(f) for f in figures)
            out.append(
                f"says {n} {_plural(figures[-1])} each way, the map has {_lanes_text(lanes, fewer)}"
            )
    if lanes and "lanes_split" in said and not oneway:
        more, less = said["lanes_split"]
        if (more, less) != (lanes, fewer or lanes):
            out.append(
                f"says {more} {_plural(more)} one way, {less} the other, the map has "
                f"{_lanes_text(lanes, fewer)}"
            )
    if lanes and "lanes_total" in said:
        figures = said["lanes_total"]
        total = lanes if oneway else lanes + (fewer or lanes)
        # A one-way way may be one carriageway of a divided road ("a 4-lane divided road" on a side
        # with 2), so the whole road's total is read too, unless the note calls the road one-way.
        whole = {lanes * 2} if oneway and not _ONE_WAY_ROAD.search(note) else set()
        if not any(fits(n, figures) for n in {total, lanes} | whole):
            where = f"{lanes} in this direction" if oneway else _lanes_text(lanes, fewer)
            n = " to ".join(str(f) for f in figures)
            out.append(f"says {n} {_plural(figures[-1])}, the map has {where}")
    if count and "count" in said:
        low, high = said["count"]
        under = count < low * (1 - COUNT_MARGIN) and low - count > COUNT_FLOOR
        over = high is not None and count > high * (1 + COUNT_MARGIN) and count - high > COUNT_FLOOR
        if under or over:
            figure = (
                f"{low:,}+"
                if high is None
                else f"{low:,}"
                if low == high
                else f"{low:,} to {high:,}"
            )
            out.append(f"says {figure} a day, the count is {count:,}")
    return out
