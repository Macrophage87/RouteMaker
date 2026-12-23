"""Facts changed since rated, checked each night against the live map (the owner, 2026-12-10).

The rebuild lists the pinned roads whose facts moved since the row was rated
(`pipeline.rated_facts`), and the re-rate agent (`core.rerate_agent`) answers that list night
by night. But the list was made only by a rebuild, so a road waited for one rebuild to be
listed and a second to take the agent's draft. Rows loaded between builds, or given their
facts between builds, waited longest: K St NE (6th to 8th) was re-rated on 2026-11-13 on facts
the next day's data fixes corrected (#1241: a turn bay read as a second through lane, a
completed DDOT project's lane dropped). The 2026-11-30 map carried the corrected facts, the
re-rate's facts file came on 2026-12-02 (review 2026-12-02, R2), and no build compared them,
so the road kept the stale 3.5 for a month. The owner, 2026-12-10: "If that data was fixed a
month ago, why is it taking a month to notice?" and "Yes, build that data fix in".

So each night, before the re-rate agent, the stored facts of every pinned row still applied
are compared with the live segment table, and a road whose facts moved joins the
`facts_changed` Review queue, which the agent reads. Its draft is then ready for the next
rebuild rather than the one after.

What is compared: what the table holds of the rebuild's comparison (`rerate_agent.stored_facts`
reads the same columns): the speed and through lanes a direction the classifier read (null
where assumed), the count, and a road's facility. The class and the `lanes` tag are not in the
table and are left to the rebuild, as is a path's facility (the table's is the map's). A way's
own count when rated is compared where its re-rate draft stores one (a draft of one way:
`rerate_agent.stored_facts`), its group's band only where not. And the
row's public Why note is read for the lanes and count it states (`pipeline.note_facts`): one
that disagrees with the live facts is listed with the reason `NOTE_DISAGREES`.

Runs on the worker (`config.procrastinate.check_rated_facts`), where the re-rate agent runs and
where there is no rebuild container (the beta's is parked). The api image does not carry the
override files (some 430 MB), so the facts a row was rated from are read as the rebuild would
read them, from what the worker has: the applied rows in the database, then by each row's
adjustment id the rater runs' facts files (`fixtures/rated-facts/`, copied into the image for
this), then the re-rate agent's own draft for a row it wrote (`RerateDraft.facts`), then an
own-picks evidence sentence (`rated_facts.from_evidence`); a road panel or Review edit's own
facts, written at the change (`Override.facts`), come first. A row is compared only where the
live map applied it (`segment.stress_adjustment_id`), as the rebuild compares. Not done here,
and left to the rebuild: a way split or merged since it was rated (`rated_facts.follow_rematch`),
and the `facts` object of a row a file states (read from the file there). The live
table's facility is the one its build worked out, so a rule change reaches this check with the
rebuild that applies it. The rebuild's own list stays the
authority: a road it listed is never listed again here, and a rebuild that writes the queue
from its report clears this check's listings until the next night's.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

from django.db import connection, transaction

from pipeline import note_facts, rated_facts

from . import stress_edits, stress_review
from .models import Override, RerateDraft, ReviewItem, ReviewQueueState

log = logging.getLogger(__name__)

QUEUE = ReviewItem.Queue.FACTS_CHANGED
# The `details.report` of a listing this check made, as the rebuild's say their report's file.
REPORT = "live map check"
# The `build_id` of this check's listings, so filling their facts leaves the rebuild's alone.
BUILD_ID = "live-check"
REASON_PREFIX = "Facts changed since rated: "
CHUNK = 5000
# The rater runs' facts files, by adjustment id (`scripts/analysis/rerate_facts.py`).
RATED_FACTS_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "rated-facts"


def _sidecars(directory: Path = RATED_FACTS_DIR) -> dict[str, dict]:
    """{adjustment id: facts} from every facts file the image carries."""
    out: dict[str, dict] = {}
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        out.update(rated_facts.read_sidecar(path))
    return out


def _drafts() -> dict[str, dict]:
    """{adjustment id: facts} of the re-rate agent's exported drafts (`rerate_agent`'s file
    names each row `<ADJUSTMENT_PREFIX><day>-<draft id>`)."""
    from .rerate_agent import ADJUSTMENT_PREFIX

    by_id = {
        # The way's own count is one way's: a group of several is compared on its band, as
        # the export writes it (`rerate_agent`).
        pk: facts if len(ways or []) <= 1 else {k: v for k, v in facts.items() if k != "count"}
        for pk, facts, ways in RerateDraft.objects.exclude(facts={})
        .values_list("pk", "facts", "ways")
        .iterator(chunk_size=CHUNK)
    }
    out: dict[str, dict] = {}
    rows = Override.objects.filter(
        kind=Override.Kind.STRESS, value__adjustment_id__startswith=ADJUSTMENT_PREFIX
    ).values_list("value", flat=True)
    for value in rows.iterator(chunk_size=CHUNK):
        adjustment = str(value.get("adjustment_id") or "")
        try:
            draft = int(adjustment.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            continue
        if draft in by_id:
            out[adjustment] = by_id[draft]
    return out


def stored() -> Iterator[dict[int, rated_facts.Rated]]:
    """{way: Rated}, a batch of ways at a time, for the approved stress row applied on each way
    wherever its facts can be read (the module docstring). In batches, so the memory held does
    not grow with the map: held whole, the check was killed on the beta's worker on its first
    night (2026-12-23)."""
    sidecars = _sidecars()
    drafts = _drafts()
    rows = (
        Override.objects.filter(
            kind=Override.Kind.STRESS, approved=True, superseded_by__isnull=True
        )
        .order_by("osm_way_id")
        .values_list("osm_way_id", "value", "evidence", "facts")
    )
    last = None
    # Paged by way (one such row a way: `override_one_live_stress_row_per_way`), not one cursor
    # over them all: outside a transaction Postgres first writes a cursor's whole answer to its
    # temporary files (1 to 2 GB for the beta's 1.6 million rows, measured 2026-12-23).
    while page := list((rows if last is None else rows.filter(osm_way_id__gt=last))[:CHUNK]):
        last = page[-1][0]
        # One Rated a group in a page: its ways share its adjustment id, sentence and note. A
        # row with no stored facts but a public note is kept too, for the note-vs-facts check.
        by_group: dict[tuple[str, str, str], rated_facts.Rated | None] = {}
        out: dict[int, rated_facts.Rated] = {}
        for way, value, evidence, own in page:
            value = value if isinstance(value, dict) else {}
            adjustment = str(value.get("adjustment_id") or "")
            note = str(value.get("public_note") or "")
            if own and adjustment and not rated_facts.facts_problem(own):
                # The row's own facts (a road panel or Review edit, written at the change): each
                # way of a stretch has its own, so never shared through the group's.
                out[way] = rated_facts.Rated(own, "", "", "", adjustment, note)
                continue
            key = (adjustment, evidence or "", note)
            if key not in by_group:
                facts = sidecars.get(adjustment) or drafts.get(adjustment)
                if facts is None or rated_facts.facts_problem(facts):
                    facts = rated_facts.from_evidence(evidence or "")
                by_group[key] = (
                    rated_facts.Rated(facts or {}, "", "", "", adjustment, note)
                    if (facts or note) and adjustment
                    else None
                )
            if by_group[key] is not None:
                out[way] = by_group[key]
        yield out


def _live_facts(schema: str, ways: list[int]) -> dict[int, dict]:
    """{way: the facts the live table holds, in `rated_facts.current_facts`' form, and its
    name and whether it is a trail-class way}, from the piece the re-rate agent's rater is shown
    and stores the facts of (`rerate_agent.stored_facts`: the highest level, then the first)."""
    out: dict[int, dict] = {}
    columns = stress_review._columns(schema)
    step = stress_review._step_sql(columns)
    # Absent on a table built before it (`schema.SEGMENT_DDL`).
    fewer = "road_lanes_fewer" if "road_lanes_fewer" in columns else "NULL::smallint"
    with connection.cursor() as cursor:
        for start in range(0, len(ways), CHUNK):
            cursor.execute(
                "SELECT DISTINCT ON (osm_way_id) osm_way_id, road_speed_mph, road_lanes, "
                f"{fewer}, road_oneway, "
                "volume_aadt, facility, is_trail_class, stress_adjustment_id "
                f"FROM {schema}.segment "
                f"WHERE osm_way_id = ANY(%s) ORDER BY osm_way_id, {step} DESC NULLS LAST, ordinal",
                [ways[start : start + CHUNK]],
            )
            for row in cursor.fetchall():
                way, speed, lanes, lanes_fewer, oneway, count, facility, trail, applied = row
                out[way] = {
                    "speed_mph": None if speed is None else int(speed),
                    "lanes_each_way": None if lanes is None else int(lanes),
                    "lanes_fewer": None if lanes_fewer is None else int(lanes_fewer),
                    "oneway": oneway is True,
                    "count": None if count is None else int(count),
                    "facility": facility or "none",
                    "trail": bool(trail),
                    "applied": applied,
                }
    return out


def facts_now(schema: str, ways: list[int]) -> dict[int, dict]:
    """{way: the facts the live map holds now, in the stored form (`rated_facts.FACT_KEYS`)}:
    what a level set now is set on. The speed and lanes a direction the classifier read (null
    where assumed), the count (a band of that one count) and a road's facility (a path's is the
    map's, which the rebuild does not compare: left out). From the piece the rater or editor
    is shown (`_live_facts`). The class and the `lanes` tag are not in the table."""
    out: dict[int, dict] = {}
    for way, now in _live_facts(schema, sorted(set(ways))).items():
        facts = {
            "speed_mph": now["speed_mph"],
            "lanes_each_way": now["lanes_each_way"],
            "count_band": None if now["count"] is None else [now["count"], now["count"]],
            # The way's own count, compared before any band (`rated_facts.changes`).
            "count": now["count"],
        }
        if not now["trail"]:
            facts["facility"] = now["facility"]
        out[way] = facts
    return out


def comparable(stored: dict, trail: bool) -> dict:
    """The stored facts this check can compare: not the class or the `lanes` tag (not in the
    table), nor a path's facility."""
    drop = {"highway", "lanes"} | ({"facility"} if trail else set())
    return {k: v for k, v in stored.items() if k not in drop}


# The reason a road whose Why note states other lanes or another count than its facts is listed
# under (the 2026-12 look at Calvert St NW: "2 lanes each way" on a 2-and-1 bridge).
NOTE_DISAGREES = "note disagrees with facts"
# Our default, unmeasured: the most roads listed a night for their Why note alone. The 2026-12-12
# export held some 1,000 such roads, against a re-rate agent that asks 150 a night
# (`rerate_agent.ROADS_PER_NIGHT`); the backlog is for a one-off batch re-rate, not this queue.
NOTE_ONLY_PER_NIGHT = 50


def note_disagrees(note: str, now: dict) -> list[str]:
    """`NOTE_DISAGREES` and how, where the row's Why note states lanes or a count the way's
    facts now do not (`pipeline.note_facts`); empty otherwise, and on a path."""
    if not note or now.get("trail"):
        return []
    found = note_facts.disagreements(
        note,
        lanes=now.get("lanes_each_way"),
        lanes_fewer=now.get("lanes_fewer"),
        oneway=now.get("oneway"),
        count=now.get("count"),
    )
    return [f"{NOTE_DISAGREES} ({'; '.join(found)})"] if found else []


def changed(schema: str) -> tuple[dict[int, tuple[str, str]], int]:
    """({way: (what changed, in words; its class as rated)}, pinned ways checked) for the
    pinned rows the live map applies."""
    out: dict[int, tuple[str, str]] = {}
    skipped: list[int] = []
    applied = 0
    for pinned in stored():
        live = _live_facts(schema, sorted(pinned))
        for way, rated in pinned.items():
            now = live.get(way)
            # Only while the row rated on these facts is the one the live map applied, as the
            # rebuild compares (a floor not in force, a row the build could not re-match: not).
            if now is None or now["applied"] != rated.adjustment_id:
                continue
            applied += 1
            try:
                what = rated_facts.changes(comparable(rated.facts, now["trail"]), now)
                what += note_disagrees(rated.note, now)
            except (TypeError, ValueError, AttributeError):
                # Stored facts this check cannot read: not checked, and said so (as the
                # rebuild's compare does), never counted as checked and silently passed.
                skipped.append(way)
                continue
            if what:
                out[way] = ("; ".join(what), str(rated.facts.get("highway") or ""))
    if skipped:
        log.warning(
            "facts-changed live check: %d pinned roads' stored facts could not be compared "
            "(not checked), e.g. ways %s",
            len(skipped),
            ", ".join(str(w) for w in skipped[:5]),
        )
    return out, applied - len(skipped)


def _items(schema: str, listed: dict[int, tuple[str, str]]) -> list[ReviewItem]:
    """The queue's rows for `listed` ({way: (what changed, its class as rated)})."""
    current = {
        r["way"]: r
        for r in stress_review._way_rows(schema, "WHERE osm_way_id = ANY(%s)", [list(listed)])
    }
    items = []
    for way, (what, highway) in listed.items():
        row = current.get(way)
        reason = (REASON_PREFIX + what)[:500]
        items.append(
            stress_review._item(
                QUEUE,
                way,
                build_id=BUILD_ID,
                kind=highway[:40],
                new_step=row["step"] if row else None,
                new_closed=bool(row and row["closed"]),
                details={"new": stress_review._raw(row), "report": REPORT},
                reason=reason,
                inputs=stress_review._digest(reason, row and row["step"], stress_review._raw(row)),
            )
        )
    return items


def check(schema: str | None = None) -> str:
    """One nightly pass: list the roads whose facts moved in the `facts_changed` queue (beside
    the rebuild's own listings) and return the run line."""
    schema = schema or stress_edits.live_schema()
    if not stress_review._table_exists(schema):
        return "no live map"
    found, checked = changed(schema)
    listed_by_build = set(
        ReviewItem.objects.filter(queue=QUEUE)
        .exclude(details__report=REPORT)
        .values_list("osm_way_id", flat=True)
    )
    new = {w: listed for w, listed in found.items() if w not in listed_by_build}
    # A road listed for its Why note alone (`NOTE_DISAGREES` its only reason): one this check
    # listed before is listed again, so it stays until ruled on or re-rated; at most
    # `NOTE_ONLY_PER_NIGHT` are added a night. A way the rebuild lists is not added (above).
    listed_before = set(
        ReviewItem.objects.filter(queue=QUEUE, details__report=REPORT).values_list(
            "osm_way_id", flat=True
        )
    )
    note_only = sorted(w for w, (what, _h) in new.items() if what.startswith(NOTE_DISAGREES))
    fresh = [w for w in note_only if w not in listed_before]
    held = set(fresh[NOTE_ONLY_PER_NIGHT:])
    new = {w: listed for w, listed in new.items() if w not in held}
    with transaction.atomic():
        ReviewItem.objects.filter(queue=QUEUE, details__report=REPORT).delete()
        # Read and written a batch at a time here, not all built first: thousands of rows held
        # would bring the memory back, for a second or two less in the transaction.
        ways = sorted(new)
        for start in range(0, len(ways), CHUNK):
            ReviewItem.objects.bulk_create(
                _items(schema, {w: new[w] for w in ways[start : start + CHUNK]}), batch_size=2000
            )
        if new:
            stress_review._fill_facts(QUEUE, schema, BUILD_ID)
            # A build with no report of its own left the queue unwired (`NO_REPORT`); this
            # check's listings are a list of their own, so Review shows them.
            state = ReviewQueueState.objects.filter(queue=QUEUE).first()
            if state is not None and state.note == stress_review.NO_REPORT:
                stress_review.write_state(QUEUE, state.build_id)
    on_build = len(found) - len(new) - len(held)
    return (
        f"{checked} pinned roads checked against the live map: {len(found)} with facts changed "
        f"since rated, {len(new)} listed here ({on_build} already on the rebuild's list"
        + (
            f", {len(held)} held for the note-only cap of {NOTE_ONLY_PER_NIGHT} a night"
            if held
            else ""
        )
        + ")"
    )
