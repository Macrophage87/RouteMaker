"""The facts each junction rating was made on, and the nightly check that they still hold.

The 2026-12-10 hunt for bugs like K St NE's: some 760,000 junction ratings (`JunctionRater`, the
2026-11-19 run and the Florida run of 2026-11-26) stored no facts, and each replaces the model
outright. A junction whose road gained a lane, a bike lane or a new level kept its old rating,
and its raters had read the road levels of the 2026-11-14 export, which the ways run of
2026-11-15 and the re-rates since moved. The owner, 2026-12-10: "Let's fill in all of the no
fact ratings in a separate thread and fix the stale levels."

So each rated junction keeps what its raters were given about its roads (`JunctionRatedFacts`):
its control and, for each road meeting there, the way, its level, the through lanes a direction,
the speed, the count and the bike facility. `manage.py store_junction_facts` writes them from the
raters' own input files (the export the run rated, a re-rate's items). Each night, before the
re-rate agent, `check` compares them with the live segment table and marks the junctions whose
roads moved (`changed`, in words); `manage.py junction_facts_changed` lists them for a re-rate,
and `manage.py junction_rerate_items` writes those junctions' rater input from the live map.

What counts as a change (our defaults, unmeasured, as `pipeline.rated_facts` for roads): a road's
level moved by `LEVEL_STEP` or more; its speed is read where none was, or none where one was, or
moved by `rated_facts.SPEED_STEP_MPH`; its through lanes a direction differ (where both are
read); a count where there was none, or one more than `rated_facts.COUNT_MARGIN` away; its
facility differs. A road the live map no longer has (split or merged by OpenStreetMap since) is
not compared, and a junction none of whose roads is on the live map is not checked: both are
counted. Not compared: the control (the live map keeps no junction control; a newly mapped
signal reaches a junction at its next re-rate) and the class (not in the table).
"""

from __future__ import annotations

import gzip
import json
import logging
import math
from collections.abc import Iterable, Iterator
from pathlib import Path

from django.db import connection, transaction
from django.utils import timezone

from pipeline import rated_facts

from . import stress_edits
from .models import JunctionRatedFacts

log = logging.getLogger(__name__)

# The order of a stored leg (`JunctionRatedFacts.facts["legs"]`).
LEG_KEYS = ("way", "level", "lanes_each_way", "speed_mph", "count", "facility")
# A road's level moving this far is a change at the junction (our default, unmeasured): a half
# step on one road seldom moves a movement's rating, a whole one often does.
LEVEL_STEP = 1.0
CHUNK = 5000

# The raters' input files named the same fact differently from run to run (the 2026-11-14 DC
# export's `lanes` held the lanes a direction, the Florida run's `through_lanes_each_way`;
# fl-junction-run, 2026-11-26): each fact is read from the first of these an arm has.
ARM_KEYS = {
    "way": ("osm_way", "osm_way_id", "way"),
    "level": ("level", "stress", "road_level", "lts"),
    "lanes_each_way": ("through_lanes_each_way", "lanes_each_way", "lanes"),
    "speed_mph": ("speed_mph", "speed"),
    "count": ("count_per_day", "aadt", "count", "traffic"),
    "facility": ("bike_facility", "facility"),
}
FACILITIES = rated_facts.FACILITIES


def _first(arm: dict, keys: Iterable[str]):
    """The first of `keys` the arm has, null or not: a null there is the run's own "not read",
    never a cue to read another name (a total of lanes, a default speed)."""
    for key in keys:
        if key in arm:
            return arm[key]
    return None


def _number(value) -> float | None:
    if isinstance(value, dict):
        # A count given as a range ({"min": .., "max": ..}): its middle.
        low, high = _number(value.get("min")), _number(value.get("max"))
        return None if low is None or high is None else (low + high) / 2
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip().split(" ")[0].replace(",", "")
        if value.lower() in ("", "none", "null", "avoid"):
            return 5.0 if value.lower() == "avoid" else None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _facility(value) -> str | None:
    if value is None:
        return None
    word = str(value).strip().lower().split(" ")[0]
    return word if word in FACILITIES else "none"


def leg_of(arm: dict) -> list | None:
    """An input arm as a stored leg (`LEG_KEYS`), or None for one with no way."""
    way = _number(_first(arm, ARM_KEYS["way"]))
    if way is None:
        return None
    level = _number(_first(arm, ARM_KEYS["level"]))
    lanes = _number(_first(arm, ARM_KEYS["lanes_each_way"]))
    speed = _number(_first(arm, ARM_KEYS["speed_mph"]))
    count = _number(_first(arm, ARM_KEYS["count"]))
    return [
        int(way),
        level,
        None if lanes is None else int(lanes),
        None if speed is None else int(round(speed)),
        None if count is None else int(round(count)),
        _facility(_first(arm, ARM_KEYS["facility"])),
    ]


def control_of(item: dict) -> str:
    control = item.get("control")
    if isinstance(control, dict):
        if control.get("traffic_signals"):
            return "signal"
        return str(control.get("tagged") or control.get("kind") or "")[:24]
    return str(control or item.get("control_tagged") or "")[:24]


def facts_of(item: dict) -> dict:
    """A rater input item (one junction) as stored facts: its control and one leg a way."""
    legs: dict[int, list] = {}
    for leg in item.get("legs") or []:
        for arm in (leg.get("arms") if isinstance(leg, dict) and "arms" in leg else [leg]) or []:
            stored = leg_of(arm) if isinstance(arm, dict) else None
            if stored is not None:
                legs.setdefault(stored[0], stored)
    return {"control": control_of(item), "legs": [legs[w] for w in sorted(legs)]}


def read_items(path: Path) -> Iterator[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


# --- Comparing --------------------------------------------------------------------------------


def _step(level) -> str:
    if level is None:
        return "no level"
    return "Avoid" if level >= 5 else f"LTS {level:g}"


def changes(leg: list, now: dict) -> list[str]:
    """What moved on one road since the junction was rated, in words (the module docstring)."""
    stored = dict(zip(LEG_KEYS, leg, strict=False))
    out: list[str] = []
    was, is_ = stored["level"], now.get("level")
    if was is not None and is_ is not None and abs(is_ - was) >= LEVEL_STEP:
        out.append(f"level {_step(was)} -> {_step(is_)}")
    count, now_count = stored["count"], now.get("count")
    # A count a ratings set withheld (`core.ratings_set`) is not compared.
    if now_count is not None and count != rated_facts.UNSTATED:
        if count is None:
            out.append(f"count now {now_count:,} a day (none when rated)")
        elif abs(now_count - count) > rated_facts.COUNT_MARGIN * count:
            out.append(f"count {count:,} -> {now_count:,} a day")
    road = {"speed_mph": stored["speed_mph"], "facility": stored["facility"]}
    if now.get("facility") is None:
        del road["facility"]
    if stored["lanes_each_way"] is not None and now.get("lanes_each_way") is not None:
        road["lanes_each_way"] = stored["lanes_each_way"]
    out += rated_facts.changes(road, {k: v for k, v in now.items() if k != "count"})
    return out


def _step_sql(schema: str) -> str:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = %s "
            "AND table_name = 'segment' AND column_name = 'stress_half'",
            [schema],
        )
        half = cursor.fetchone() is not None
    return "(stress_tier + CASE WHEN stress_half THEN 0.5 ELSE 0 END)" if half else "stress_tier"


def _table_exists(schema: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", [f"{schema}.segment"])
        return cursor.fetchone()[0] is not None


def live_legs(schema: str, ways: list[int]) -> dict[int, list[dict]]:
    """{way: each of its pieces' level, speed, lanes a direction, count and facility on the live
    map, one dict a distinct piece}. Every piece, not one: the raters were given the road at the
    junction, which this table cannot place, so a road counts as moved only where no piece of it
    still matches (`junction_changes`)."""
    out: dict[int, list[dict]] = {}
    step = _step_sql(schema)
    with connection.cursor() as cursor:
        for start in range(0, len(ways), CHUNK):
            cursor.execute(
                f"SELECT DISTINCT osm_way_id, {step}, road_speed_mph, road_lanes, volume_aadt, "
                f"facility, is_trail_class FROM {schema}.segment WHERE osm_way_id = ANY(%s)",
                [ways[start : start + CHUNK]],
            )
            for way, level, speed, lanes, count, facility, trail in cursor.fetchall():
                out.setdefault(way, []).append(
                    {
                        "level": None if level is None else float(level),
                        "speed_mph": None if speed is None else int(speed),
                        "lanes_each_way": None if lanes is None else int(lanes),
                        "count": None if count is None else int(count),
                        # A path's facility in the table is the map's, not the input's class.
                        "facility": None if trail else (facility or "none"),
                    }
                )
    return out


def junction_changes(facts: dict, live: dict[int, list[dict]]) -> tuple[list[str], bool]:
    """(what moved at the junction, in words, each road's by its way; whether any of its roads
    is on the live map, so it could be checked). A road with a piece that still matches has not
    moved; otherwise it is said against the piece closest to what was rated."""
    out: list[str] = []
    found = False
    for leg in facts.get("legs") or []:
        pieces = live.get(leg[0])
        if not pieces:
            continue
        found = True
        what = min((changes(leg, piece) for piece in pieces), key=len)
        if what:
            out.append(f"way {leg[0]}: " + ", ".join(what))
    return out, found


def check(schema: str | None = None) -> str:
    """One nightly pass: mark each stored junction whose roads moved (`changed`), clear the mark
    where they no longer differ, and return the run line."""
    schema = schema or stress_edits.live_schema()
    if not _table_exists(schema):
        return "no live map"
    now = timezone.now()
    checked = unchecked = moved = 0
    rows = JunctionRatedFacts.objects.order_by("pk").values_list("pk", "facts", "changed")
    batch: list[tuple[int, dict, str]] = []

    def flush() -> None:
        nonlocal checked, unchecked, moved
        ways = sorted({leg[0] for _, facts, _ in batch for leg in facts.get("legs") or []})
        live = live_legs(schema, ways)
        updates = []
        for pk, facts, was in batch:
            what, found = junction_changes(facts, live)
            if not found:
                unchecked += 1
                continue
            checked += 1
            moved += bool(what)
            text = "; ".join(what)[:2000]
            if text != was:
                updates.append(JunctionRatedFacts(pk=pk, changed=text, checked_at=now))
        with transaction.atomic():
            JunctionRatedFacts.objects.bulk_update(updates, ["changed", "checked_at"], 2000)
        batch.clear()

    for row in rows.iterator(chunk_size=CHUNK):
        batch.append(row)
        if len(batch) >= CHUNK:
            flush()
    if batch:
        flush()
    return (
        f"{checked} rated junctions checked against the live map: {moved} with a road whose "
        f"facts moved since rated; {unchecked} not checked (none of their roads is on the map)"
    )
