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
  400 m (`pipeline.aadt_smoothing`'s window, `SmoothingReport.medians`).
"""

from __future__ import annotations

# Our defaults, unmeasured: a count this many times the older record (or that fraction of it)
# is worth a look; so is one this many times its street's median nearby.
OLDER_RATIO = 1.75
STREET_RATIO = 2.0
# Our defaults, unmeasured: the most cars a day a road of this many through lanes, both
# directions together, plausibly carries (one lane each way: 20,000). Past the table, nothing
# is flagged.
PLAUSIBLE_AADT = {1: 12_000, 2: 20_000, 3: 30_000, 4: 45_000, 5: 55_000, 6: 70_000}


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
) -> list[str]:
    """Why the way's count looks wrong, in a few words each; empty where nothing does.

    `older` is the older record of the same way's count (and its year), `street_median` the
    length-weighted median of its street's counts nearby; `lanes`, `lanes_fewer` and `oneway`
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
    return out


def check_text(found: list[str]) -> str | None:
    """The flags as `segment.volume_check` holds them, or None."""
    return "; ".join(found) or None
