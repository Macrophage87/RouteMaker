"""Minor discrepancies a rebuild fixes or lists instead of stopping for (the owner, 2026-12-25:
"Is there a way to stop rejecting the maps if there's minor discrepancies and just spot fix").

A fix runs the correct rule again, the same function the classifier uses, on just the ways that
broke it, while the levels are still in memory: before the extracts and the segment rows are
written, so the graphs, the table and the derived columns agree. More than `MAX_WAYS` ways for
one rule means the rule or its data is broken, and the build stops. A fix never makes a way
calmer or opens one. The check of the built table (`pipeline.run.assert_rating_rules`) still runs.

A listed row is a check road that moved or was re-rated while its layer still holds.

Every fix and every listed row is kept on the rebuild's context, in its save points and in its
checkpoint, and written to `REPORT_NAME` with the build's other reports.
"""

from __future__ import annotations

import csv
import io
import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import astuple, dataclass, fields, replace

from routemaker import agency_lts
from routemaker.open_data import level_text
from routemaker.stress import level_of, rural_floor

from . import lts_sentinels

logger = logging.getLogger(__name__)

REPORT_NAME = "spot-fixes.csv"
FIXED, LISTED = "fixed", "listed"
# The most ways fixed for one rule: our default, unmeasured.
MAX_WAYS = 25
# The most of the owner's called roads (20 today) that may be lost at once and only listed: our
# default, unmeasured.
MAX_LOST_ROADS = 3

LONG_TRAILS, CALM_RUNS, KNOWN_ROADS = "long trails", "calm runs", "known roads"
# The checks of the staging schema, whose rows are found again each time those run.
STAGING_CHECKS = frozenset({LONG_TRAILS, CALM_RUNS, KNOWN_ROADS})


@dataclass(frozen=True)
class SpotFix:
    """One row of the report. `way` is an OSM way id, or a road's name where the check finds the
    road by its place."""

    kind: str
    check: str
    way: int | str
    before: str
    after: str
    why: str


def add(context, *rows: SpotFix) -> None:
    """Keep and log each row not already kept (a check may run again)."""
    kept = getattr(context, "spot_fixes", None)
    if kept is None:
        kept = context.spot_fixes = []
    for row in rows:
        if row in kept:
            continue
        kept.append(row)
        logger.warning(
            "spot %s (%s): %s: %s -> %s; %s",
            row.kind,
            row.check,
            row.way,
            row.before,
            row.after,
            row.why,
        )


def to_json(rows: Iterable[SpotFix]) -> list[list]:
    return [list(astuple(row)) for row in rows]


def from_json(rows: Iterable[Sequence]) -> list[SpotFix]:
    return [SpotFix(*row) for row in rows]


def report_csv(rows: Iterable[SpotFix]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([field.name for field in fields(SpotFix)])
    writer.writerows(astuple(row) for row in rows)
    return out.getvalue()


def too_many(problems: Sequence[str]) -> str:
    return (
        f"{'; '.join(problems)}. More than {MAX_WAYS} ways is too many to spot fix: the rule or "
        "its data is broken"
    )


def fix_rural_floor(
    stress_by_way: dict, broken: Sequence[int], tags_of: Mapping[int, Mapping[str, str]]
) -> tuple[list[SpotFix], str | None]:
    """The rural floor (`stress.rural_floor`) again on the ways that fell below it: the rows
    fixed, or why there are too many."""
    if len(broken) > MAX_WAYS:
        return [], too_many(lts_sentinels.rating_rule_problems(broken, [], []))
    rows = []
    for way_id in broken:
        old = stress_by_way[way_id]
        new = stress_by_way[way_id] = rural_floor(old, tags_of[way_id], urban=False)
        rows.append(_rated(way_id, "rural floor", old, new, "the owner's rural floor is LTS 2"))
    return rows, None


def fix_county_five(stress_by_way: dict, broken: Sequence[int]) -> tuple[list[SpotFix], str | None]:
    """Montgomery's 5 read as our 4.5 (`agency_lts.map_level`) again on the ways below it: the
    rows fixed, or why not. A way above 4.5 is not made calmer: it stops the build."""
    level = agency_lts.map_level("moco", 5.0)
    higher = [way_id for way_id in broken if level_of(stress_by_way[way_id]) > level]
    if higher:
        found = lts_sentinels.rating_rule_problems([], higher, [])
        return [], f"{'; '.join(found)}; a spot fix never makes a road calmer"
    if len(broken) > MAX_WAYS:
        return [], too_many(lts_sentinels.rating_rule_problems([], broken, []))
    tier, half = agency_lts.tier_of(level)
    rows = []
    for way_id in broken:
        old = stress_by_way[way_id]
        row = getattr(old, "adjustment", None)
        if row is not None:
            row = replace(row, tier=tier, half=half)
        new = stress_by_way[way_id] = replace(old, tier=tier, half=half, adjustment=row)
        rows.append(_rated(way_id, "Montgomery 5", old, new, "Montgomery's 5 is our LTS 4.5"))
    return rows, None


def closed_bans(closed: Sequence[int]) -> tuple[list[SpotFix], str | None]:
    """The rows for the banned roads the closure rule had missed and now closed, or why there
    are too many."""
    if len(closed) > MAX_WAYS:
        return [], too_many(lts_sentinels.rating_rule_problems([], [], closed))
    why = "MDOT SHA bans bicycles here"
    return [
        SpotFix(FIXED, "MDOT SHA ban", way_id, "open", "closed", why) for way_id in closed
    ], None


def _rated(way_id: int, check: str, old, new, why: str) -> SpotFix:
    return SpotFix(FIXED, check, way_id, level_text(level_of(old)), level_text(level_of(new)), why)
