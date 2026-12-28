"""Counts that look wrong, flagged for the raters and the road panel (information only).

The 2026-12 look at Calvert St NW: west of Connecticut Ave the way carries DDOT's 32,676 cars a
day, up from 10,030 in 2020, on a street with one lane each way and a turn lane, and nothing
said so. These checks never change a count, a level or a rule: the count is used as it stands,
and the flag is said beside it (`segment.volume_check`) so a person or a rater weighs it against
the road. A way is flagged where its count is

- far from the older record on the same way: the District's Roadway Block count (2020) beside a
  newer count line, `OLDER_RATIO` apart either way;
- more than its through lanes plausibly carry (`PLAUSIBLE_AADT`, by the road's through lanes
  in both directions);
- more than `STREET_RATIO` times the length-weighted median of the same street's counts within
  400 m (`pipeline.aadt_smoothing`'s window, `SmoothingReport.medians`);
- one count an agency gives to a run of `LINE_STREETS` or more streets, on a small street that
  is a small part of it (`shared_lines`).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping

# Our defaults, unmeasured: a count this many times the older record (or that fraction of it)
# is worth a look; so is one this many times its street's median nearby.
OLDER_RATIO = 1.75
STREET_RATIO = 2.0
# Our defaults, unmeasured: the most cars a day a road of this many through lanes, both
# directions together, plausibly carries (one lane each way: 20,000). Past the table, nothing
# is flagged.
PLAUSIBLE_AADT = {1: 12_000, 2: 20_000, 3: 30_000, 4: 45_000, 5: 55_000, 6: 70_000}


# One count line this many named streets take is flagged on its small streets: a small street is
# of SMALL_HIGHWAYS with no route number, and holds at most LINE_SHARE of the named length. A
# street counts from LINE_STREET_M of it, and a count from LINE_AADT a day. Our defaults.
LINE_STREETS = 4
LINE_SHARE = 1 / 3
LINE_STREET_M = 60.0
LINE_AADT = 1_500
SMALL_HIGHWAYS = frozenset({"residential", "unclassified", "living_street"})


def shared_lines(matched: Mapping[int, object], ways: Iterable, length_m) -> dict[int, int]:
    """The ways whose count is one figure for a run of streets, to how many streets share it.

    FDOT gives one count, 10,400 a day, to a 3.2 mile run of six streets west of North Port;
    its counter is on South Biscayne Drive, the busiest, and Antonio Street takes the same
    figure. No line is matched wrongly, so the count stands and is flagged. Only where a bigger
    road is in the run: that is where the counter most likely is. `matched` is each way's
    `conflation.Match`; `length_m` measures a way's coordinates."""
    by_line: dict[str, list] = defaultdict(list)
    for way in ways:
        match = matched.get(way.osm_id)
        if match is not None and match.source != "inventory":
            by_line[match.feature_id].append(way)
    found: dict[int, int] = {}
    for line in by_line.values():
        metres: dict[str, float] = defaultdict(float)
        for way in line:
            if way.tags.get("name"):
                metres[way.tags["name"]] += length_m(way.coordinates)
        streets = {name for name, length in metres.items() if length >= LINE_STREET_M}
        if len(streets) < LINE_STREETS or all(
            way.tags.get("highway") in SMALL_HIGHWAYS for way in line
        ):
            continue
        most = LINE_SHARE * sum(metres.values())
        for way in line:
            if (
                way.tags.get("highway") in SMALL_HIGHWAYS
                and way.tags.get("name") in streets
                and not way.tags.get("ref")
                and metres[way.tags["name"]] <= most
                and matched[way.osm_id].aadt > LINE_AADT
            ):
                found[way.osm_id] = len(streets)
    return found


def _times(count: int, other: int) -> str:
    """ "3.3 times": in words, as a screen reader says it (not "3.3x")."""
    return f"{count / other:.1f} times"


def through_lanes(lanes: int | None, lanes_fewer: int | None, oneway: bool | None) -> int | None:
    """The road's through lanes in both directions: a one-way's own, a two-way road's two
    directions (`lanes_fewer` the quieter one's where they differ). A carriageway of a divided
    road counts as two-way: its count is the whole road's."""
    if not lanes:
        return None
    if oneway:
        return lanes
    return lanes + (lanes_fewer or lanes)


def flags(
    count: int | None,
    *,
    lanes: int | None = None,
    lanes_fewer: int | None = None,
    oneway: bool | None = None,
    older: int | None = None,
    older_year: int | None = None,
    street_median: int | None = None,
    line_streets: int | None = None,
) -> list[str]:
    """Why the way's count looks wrong, in a few words each; empty where nothing does.

    `older` is the older record of the same way's count (and its year), `street_median` the
    length-weighted median of its street's counts nearby, `line_streets` how many streets share
    this one count (`shared_lines`); `lanes`, `lanes_fewer` and `oneway`
    as the classifier read them (`oneway` false on a carriageway of a divided road)."""
    if not count or count <= 0:
        return []
    out = []
    if older and older > 0 and older != count:
        ratio = max(count, older) / min(count, older)
        if ratio > OLDER_RATIO:
            year = f"the {older_year} count" if older_year else "the older count"
            out.append(f"{_times(count, older)} {year} ({older:,})")
    total = through_lanes(lanes, lanes_fewer, oneway)
    most = PLAUSIBLE_AADT.get(total) if total else None
    if most is not None and count > most:
        out.append(f"over {most:,} a day on {total} through lane{'s' if total > 1 else ''}")
    if street_median and street_median > 0 and count > STREET_RATIO * street_median:
        out.append(f"{_times(count, street_median)} the street's counts nearby ({street_median:,})")
    if line_streets:
        out.append(f"one count for {line_streets} streets in a row")
    return out


def check_text(found: list[str]) -> str | None:
    """The flags as `segment.volume_check` holds them, or None."""
    return "; ".join(found) or None
