"""What a rating's Why note says of the road's lanes and count, checked against its facts.

The 2026-12 look at Calvert St NW: the bridge was rated 3 on a rater note that said "2 lanes
each way", where DDOT and OSM record 2 lanes westbound and 1 eastbound, and nothing compared
the note's facts with the map's (the nightly skeptic checks the level only). This reads the
few forms raters write the facts in:

- lanes each way: "2 lanes each way", "two lanes in each direction", "one lane each way",
  "a lane each way", "2 lanes per direction";
- lanes in all: "4 lanes", "a two-lane road" (both directions together);
- a count: "9,000 cars a day", "about 12k vehicles/day", "8,000 to 15,000 cars a day".

and says where they disagree with the way's facts: lanes each way that are not the lanes of
both directions (`lanes`, and `lanes_fewer` where the quieter one has fewer), lanes in all
that are neither the road's total nor its lanes a direction (a bare "2 lanes" is read either
way, and a note that may be read right is not called wrong), and a count more than
`COUNT_MARGIN` outside the stated figure or range. A note that states none of these, or a way
with no such fact, is not compared. Used by the nightly rated-facts check
(`core.rated_facts_live`) and `scripts/analysis/note_fact_mismatches.py`.
"""

from __future__ import annotations

import re

# Our default, unmeasured: a count this far outside the note's figure or range disagrees.
COUNT_MARGIN = 0.2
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
_KIND = r"(?:travel |through |traffic |general )?"
_EACH = (
    r"(?:each way|in each direction|each direction|per direction|a direction|in both directions)"
)
_RANGE = rf"(?:{_N}\s*(?:to|-|or)\s*)?"
_EACH_WAY = re.compile(rf"\b{_RANGE}{_N}[ -]{_KIND}lanes? (?:of traffic )?{_EACH}", re.I)
# "N lanes" or "an N-lane road" not followed by a direction; not a bike, turn or parking lane.
_TOTAL = re.compile(rf"\b{_RANGE}{_N}[ -]{_KIND}lanes?\b(?! (?:of traffic )?{_EACH})", re.I)
# A figure the note gives as the map's or a tag's, not as the road's ("map tags 4 lanes but the
# agency shows one"): not the rater's statement of the facts.
_QUOTED = re.compile(r"\b(?:tags?|tagged|mapped as|map says|osm says)\b[^.;:]{0,12}$", re.I)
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
    return int(text)


def _figures(found: re.Match) -> tuple[int, ...]:
    """The lane figures a match gives: one, or both ends of a range ("2 to 3 lanes")."""
    return tuple(sorted({_lanes(n) for n in found.group(1, 2) if n}))


def _first(pattern: re.Pattern, note: str) -> re.Match | None:
    """The first match the note states as the road's own (not after "tags", `_QUOTED`)."""
    for found in pattern.finditer(note):
        if not _QUOTED.search(note[: found.start()]):
            return found
    return None


def stated(note: str) -> dict:
    """{"lanes_each_way": (n, ...), "lanes_total": (n, ...), "count": (low, high)}: the facts
    the note states, each left out where it states none (lanes as the figures a range gives,
    "2 to 3 lanes"; high None: "30,000+")."""
    out: dict = {}
    note = note or ""
    each = _first(_EACH_WAY, note)
    if each:
        out["lanes_each_way"] = _figures(each)
    else:
        total = _first(_TOTAL, note)
        if total and total.group(2).lower() not in ("a", "single", "a single"):
            out["lanes_total"] = _figures(total)
    for found in _COUNT.finditer(note):
        low = _count(found.group(1))
        high = _count(found.group(2)) if found.group(2) else low
        if found.group(2) and found.group(2).lower().endswith("k") and low < 1000:
            low *= 1000  # "8-15k"
        if low >= MIN_COUNT:
            # "30,000+": no upper end.
            out["count"] = (min(low, high), None if found.group(3) else max(low, high))
            break
    return out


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
    if lanes and "lanes_each_way" in said and not oneway:
        figures = said["lanes_each_way"]
        if lanes not in figures or (fewer is not None and fewer not in figures):
            n = " to ".join(str(f) for f in figures)
            out.append(
                f"says {n} lane{'s' if figures[-1] > 1 else ''} each way, the map has "
                f"{_lanes_text(lanes, fewer)}"
            )
    if lanes and "lanes_total" in said:
        figures = said["lanes_total"]
        total = lanes if oneway else lanes + (fewer or lanes)
        if not {total, lanes} & set(figures):
            where = f"{lanes} in this direction" if oneway else _lanes_text(lanes, fewer)
            n = " to ".join(str(f) for f in figures)
            out.append(f"says {n} lanes, the map has {where}")
    if count and "count" in said:
        low, high = said["count"]
        if count < low * (1 - COUNT_MARGIN) or (
            high is not None and count > high * (1 + COUNT_MARGIN)
        ):
            figure = (
                f"{low:,}+"
                if high is None
                else f"{low:,}"
                if low == high
                else f"{low:,} to {high:,}"
            )
            out.append(f"says {figure} a day, the count is {count:,}")
    return out
