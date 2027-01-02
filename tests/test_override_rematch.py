"""Re-matching an override whose way left the extract (OWNER-DECISIONS 282)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from pipeline import rematch
from pipeline.overrides import Override
from routemaker.stress import Stress, StressResult

OVERRIDES = Path(__file__).resolve().parents[1] / "fixtures" / "overrides"
M_PER_DEG = 111_195.0
LON0, LAT0 = -76.60, 39.30


@dataclass
class W:
    osm_id: int
    tags: dict
    coordinates: list = field(default_factory=list)


def line(east_m, north_m, length_m, bearing="n"):
    """Two points: from (east_m, north_m) of the origin, `length_m` north or east."""
    lon = LON0 + east_m / 86_000.0
    lat = LAT0 + north_m / M_PER_DEG
    if bearing == "n":
        return [[lon, lat], [lon, lat + length_m / M_PER_DEG]]
    return [[lon, lat], [lon + length_m / 86_000.0, lat]]


def way(osm_id, coords, name="Harford Road", highway="primary", **tags):
    out = {"highway": highway, **tags}
    if name:
        out["name"] = name
    return W(osm_id, out, coords)


def stress_row(way_id, tier=1, adjustment="harford-lts1"):
    return Override(
        "stress",
        way_id,
        {
            "tier": tier,
            "adjustment_id": adjustment,
            "category": "other",
            "visibility": "hidden",
            "annotation_status": "approved",
            "display": "route_only",
        },
    )


def old_way():
    return way(1, line(0, 0, 90))


def fingerprint():
    return rematch.fingerprint_of(old_way().tags, old_way().coordinates)


def by_id(*ways):
    return {w.osm_id: w for w in ways}


# --- Fingerprints -----------------------------------------------------------


def test_a_fingerprint_is_name_class_length_and_a_compact_line() -> None:
    fp = fingerprint()
    assert fp["name"] == "Harford Road" and fp["highway"] == "primary"
    assert fp["length_m"] == pytest.approx(90, abs=0.5)
    assert rematch.fingerprint_problem(fp) is None
    assert len(rematch.parse_line(fp["line"])) == 2


def test_a_fingerprint_simplifies_a_long_way_but_keeps_its_shape() -> None:
    coords = [[LON0 + i * 0.00002, LAT0 + (0.00001 if i % 7 == 0 else 0)] for i in range(200)]
    coords += [[coords[-1][0] + 0.0001 * k, LAT0 + 0.0001 * k] for k in range(1, 8)]
    fp = rematch.fingerprint_of({"highway": "secondary"}, coords)
    kept = rematch.parse_line(fp["line"])
    assert fp["name"] is None
    assert 3 <= len(kept) < len(coords) / 3, "the bend is kept"
    assert kept[0] == pytest.approx(tuple(coords[0]), abs=1e-6)
    assert kept[-1] == pytest.approx(tuple(coords[-1]), abs=1e-6)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "x",
        {"name": "A"},
        {"name": 1, "highway": "primary", "length_m": 1, "line": "0,0 1,1"},
        {"name": "A", "highway": "primary", "length_m": 0, "line": "0,0 1,1"},
        {"name": "A", "highway": "primary", "length_m": 5, "line": "0,0"},
        {"name": "A", "highway": "primary", "length_m": 5, "line": "0,0 1,x"},
        {"name": "A", "highway": "primary", "length_m": 5, "line": "0,0 1,95"},
        {"name": "A", "highway": "primary", "length_m": 5, "line": ["0,0", "1,1"]},
        {"name": "A", "highway": "primary", "length_m": 5, "line": "0,0 1,1", "extra": 1},
    ],
)
def test_a_malformed_fingerprint_is_refused(bad) -> None:
    assert rematch.fingerprint_problem(bad)


# --- find: when a re-match is applied ---------------------------------------


def test_a_way_split_in_three_matches_all_three_pieces() -> None:
    pieces = [
        way(11, line(0, 0, 30)),
        way(12, line(0, 30, 30)),
        way(13, line(0, 60, 30)),
    ]
    match = rematch.find(fingerprint(), pieces)
    assert match.way_ids == (11, 12, 13) and match.ok


def test_it_tolerates_the_nodes_having_moved_a_few_metres() -> None:
    moved = [way(11, line(3, 0, 45)), way(12, line(-3, 45, 45))]
    assert rematch.find(fingerprint(), moved).way_ids == (11, 12)
    too_far = [way(11, line(20, 0, 45)), way(12, line(20, 45, 45))]
    assert not rematch.find(fingerprint(), too_far).ok


def test_the_street_name_must_match_but_not_the_quadrant() -> None:
    assert rematch.find(fingerprint(), [way(11, line(0, 0, 90), name="Harford Road")]).ok
    renamed = rematch.find(fingerprint(), [way(11, line(0, 0, 90), name="Belair Road")])
    assert not renamed.ok and "name" in renamed.reason
    unnamed = rematch.find(fingerprint(), [way(11, line(0, 0, 90), name=None)])
    assert not unnamed.ok
    fp = rematch.fingerprint_of(
        {"highway": "primary", "name": "N Capitol Street Northwest"}, line(0, 0, 90)
    )
    assert rematch.find(fp, [way(11, line(0, 0, 90), name="N Capitol Street NW")]).ok


def test_an_unnamed_way_matches_only_unnamed_ways_of_its_class() -> None:
    footway = way(1, line(0, 0, 90), name=None, highway="footway")
    fp = rematch.fingerprint_of(footway.tags, footway.coordinates)
    assert fp["name"] is None
    assert rematch.find(fp, [way(11, line(0, 0, 90), name=None, highway="footway")]).ok
    assert not rematch.find(fp, [way(11, line(0, 0, 90), name=None, highway="path")]).ok
    assert not rematch.find(fp, [way(11, line(0, 0, 90), name="Trail", highway="footway")]).ok


def test_a_way_that_runs_on_beyond_the_line_is_not_a_match() -> None:
    """The old way was merged into a longer one: applying the row to all of it would
    reach further than was decided."""
    merged = way(11, line(0, -200, 400))
    match = rematch.find(fingerprint(), [merged])
    assert not match.ok and "11" in match.reason


def test_half_a_street_is_not_a_match() -> None:
    match = rematch.find(fingerprint(), [way(11, line(0, 0, 30)), way(12, line(0, 60, 30))])
    assert not match.ok


def test_two_ways_side_by_side_are_not_one_answer() -> None:
    """Two carriageways within tolerance of one centreline: two answers, so none."""
    pair = [way(11, line(-2, 0, 90)), way(12, line(2, 0, 90))]
    match = rematch.find(fingerprint(), pair)
    assert not match.ok and "side by side" in match.reason


def test_a_junction_stub_of_the_same_name_that_overlaps_the_line_is_ambiguous() -> None:
    """More than an end-on neighbour overlaps: the junction was redrawn, so applying
    the row to the rest would be a guess (the Harford Road case, way 1562097553)."""
    pieces = [way(11, line(0, 0, 90))]
    redrawn = way(12, line(0, 60, 50))
    match = rematch.find(fingerprint(), [*pieces, redrawn])
    assert not match.ok and "12" in match.reason


def test_an_end_on_neighbour_does_not_spoil_a_clean_split() -> None:
    pieces = [way(11, line(0, 0, 45)), way(12, line(0, 45, 45))]
    neighbour = way(13, line(0, 90, 120))
    before = way(14, line(0, -120, 120))
    assert rematch.find(fingerprint(), [*pieces, neighbour, before]).way_ids == (11, 12)


# --- find: the review's probes and each threshold's edge (ARTERIAL review r0, SF2-3)


def at(east_m, north_m):
    return [LON0 + east_m / 86_000.0, LAT0 + north_m / M_PER_DEG]


def footway(osm_id, *points):
    return way(osm_id, [at(*p) for p in points], name=None, highway="footway")


def footway_print(length_m=10.0):
    old = footway(1, (0, 0), (0, length_m))
    return rematch.fingerprint_of(old.tags, old.coordinates)


def test_a_footway_crossing_a_short_footway_is_not_taken_for_it() -> None:
    """The reviewer's probe: a short unnamed footway (here 33 ft, 10 m), and a
    perpendicular one as long across its middle. Every sample of each lies within the
    6 m tolerance of the other; only the direction tells them apart, and an unnamed
    row has only its geometry (decision 282: "geometry plus street name")."""
    match = rematch.find(footway_print(), [footway(11, (-5, 5), (5, 5))])
    assert not match.ok and "crosses" in match.reason
    # The same footway redrawn along the line is still found.
    assert rematch.find(footway_print(), [footway(11, (1, 0), (1, 10))]).ok


def test_a_way_45_degrees_off_is_refused_and_one_20_degrees_off_is_not() -> None:
    """Within 30 degrees of the stored line's direction."""
    match = rematch.find(footway_print(), [footway(11, (-2.5, 2.5), (2.5, 7.5))])
    assert not match.ok and "45 degrees" in match.reason
    assert rematch.find(footway_print(), [footway(11, (-1.71, 0.3), (1.71, 9.7))]).ok


def test_two_short_carriageways_side_by_side_are_not_one_answer() -> None:
    """The reviewer's probe: two 39 ft (12 m) same-named carriageways 13 ft (4 m) either
    side of the old line. 2.5 tolerances is 15 m, longer than the line, so the
    overlap is also held to half the shorter way."""
    old = way(1, line(0, 0, 12))
    fp = rematch.fingerprint_of(old.tags, old.coordinates)
    match = rematch.find(fp, [way(11, line(-4, 0, 12)), way(12, line(4, 0, 12))])
    assert not match.ok and "side by side" in match.reason
    # Split end to end instead, the two halves are one answer.
    assert rematch.find(fp, [way(11, line(0, 0, 6)), way(12, line(0, 6, 6))]).way_ids == (11, 12)


def test_carriageways_that_overlap_for_20_m_are_side_by_side() -> None:
    """Over 2.5 tolerances (15 m) and under half the shorter way (25 m): two ways of a
    short divided stretch, like Harford Road's 1562097553 and 1562097555."""
    pair = [way(11, line(-2, 0, 60)), way(12, line(2, 40, 50))]
    match = rematch.find(fingerprint(), pair)
    assert not match.ok and "side by side" in match.reason


def test_the_ways_must_add_up_to_the_stored_length() -> None:
    """Within a factor of 1.25 of `length_m`. A 22 m way centred on a 12 m line lies
    within 6 m of it everywhere and covers it, but is nearly twice what the row was
    written for; an 8 m way in its middle covers it too, within the tolerance at each
    end, and is two thirds of it."""
    old = way(1, line(0, 0, 12))
    fp = rematch.fingerprint_of(old.tags, old.coordinates)
    match = rematch.find(fp, [way(11, line(0, -5, 22))])
    assert not match.ok and "add up to 22 m" in match.reason
    match = rematch.find(fp, [way(11, line(0, 2, 8))])
    assert not match.ok and "add up to 8 m" in match.reason
    assert rematch.find(fp, [way(11, line(0, -1, 14))]).ok, "1.17 times"


def test_a_way_as_long_as_the_line_but_along_only_part_of_it_does_not_cover_it() -> None:
    """At least 90% of the stored line covered, on its own: a way that wanders 13 ft
    (4 m) either side over the first 180 ft (55 m) of the 295 ft (90 m) line is as long
    as the line and lies within the tolerance, but covers only about two thirds."""
    zigzag = way(11, [at(-4 if i % 2 else 4, i * 55 / 9) for i in range(10)])
    match = rematch.find(fingerprint(), [zigzag])
    assert not match.ok and "cover only" in match.reason


def test_ways_7_m_off_the_line_are_not_re_matched() -> None:
    """The tolerance is 6 m. Wider would start to take the next lane over; Harford
    Road's replacements sit 9.3 m from the City's line at their worst, which is why
    that row was re-pointed by hand, verified against record 634 (decision 282a),
    and not by widening the tolerance."""
    assert rematch.find(fingerprint(), [way(11, line(5, 0, 90))]).ok
    assert not rematch.find(fingerprint(), [way(11, line(7, 0, 90))]).ok


def test_a_piece_with_a_fifth_of_it_off_the_line_is_not_along_it() -> None:
    """At least 90% of a candidate within the tolerance: a piece that turns off for
    its last 12 m (83% along) means the way now goes somewhere the row did not."""
    turns_off = way(
        12,
        [[LON0, LAT0 + 60 / M_PER_DEG], [LON0, LAT0 + 84 / M_PER_DEG],
         [LON0 + 12 / 86_000.0, LAT0 + 84 / M_PER_DEG]],
    )  # fmt: skip
    match = rematch.find(fingerprint(), [way(11, line(0, 0, 60)), turns_off])
    assert not match.ok and "12" in match.reason


def test_a_same_name_way_overlapping_the_end_by_12_m_is_more_than_a_neighbour() -> None:
    """An end-on neighbour overlaps the line by about one tolerance (6 m); 12 m is past
    1.25 tolerances (7.5 m), so the junction was redrawn and the row is not applied."""
    over = way(12, line(0, 84, 50))
    match = rematch.find(fingerprint(), [way(11, line(0, 0, 90)), over])
    assert not match.ok and "12" in match.reason


def test_nothing_nearby_is_a_failure_with_a_reason() -> None:
    match = rematch.find(fingerprint(), [way(11, line(0, 5000, 90))])
    assert not match.ok and match.reason


# --- resolve: the rows of a rebuild -----------------------------------------


def test_a_present_way_passes_through_untouched() -> None:
    row = replace(stress_row(1), fingerprint=fingerprint())
    rows, report = rematch.resolve([row], by_id(old_way()))
    assert rows == [row] and not report.rematched and not report.failed


def test_a_missing_way_is_repointed_at_every_piece() -> None:
    row = replace(stress_row(1), fingerprint=fingerprint())
    pieces = by_id(way(11, line(0, 0, 45)), way(12, line(0, 45, 45)))
    rows, report = rematch.resolve([row], pieces)
    assert [(r.osm_way_id, r.value) for r in rows] == [(11, row.value), (12, row.value)]
    (entry,) = report.rematched
    assert (entry.old_way_id, entry.new_way_ids, entry.kind) == (1, (11, 12), "stress")
    assert "1 re-matched" in report.summary()


def test_the_fingerprint_can_come_from_the_fixtures_by_kind_and_way() -> None:
    row = stress_row(1)
    pieces = by_id(way(11, line(0, 0, 90)))
    rows, _ = rematch.resolve([row], pieces, {("stress", 1): fingerprint()})
    assert [r.osm_way_id for r in rows] == [11]
    rows, report = rematch.resolve([row], pieces, {("access", 1): fingerprint()})
    assert rows == [row] and "no fingerprint" in report.failed[0].reason


def test_a_failed_row_is_left_exactly_as_it_was_and_named() -> None:
    row = replace(stress_row(1), fingerprint=fingerprint())
    ambiguous = by_id(way(11, line(-2, 0, 90)), way(12, line(2, 0, 90)))
    rows, report = rematch.resolve([row], ambiguous)
    assert rows == [row], "never silently dropped, never re-pointed on a guess"
    (entry,) = report.failed
    assert entry.old_way_id == 1 and entry.new_way_ids == () and entry.reason
    text = report.summary()
    assert "1 failed" in text and "stress 1" in text


def test_rows_with_no_fingerprint_fail_loudly_rather_than_vanish() -> None:
    rows, report = rematch.resolve([stress_row(1)], by_id(way(11, line(0, 0, 90))))
    assert rows[0].osm_way_id == 1
    assert report.failed[0].reason.startswith("no fingerprint")


def test_a_target_that_already_has_the_same_row_is_covered() -> None:
    """The re-pointed fixture row is already loaded on the new way: the stale row has
    nothing left to do."""
    stale = replace(stress_row(1), fingerprint=fingerprint())
    loaded = stress_row(11)
    pieces = by_id(way(11, line(0, 0, 90)))
    rows, report = rematch.resolve([stale, loaded], pieces)
    assert [r.osm_way_id for r in rows] == [11]
    assert [e.outcome for e in report.entries] == ["covered"]
    assert not report.failed


def test_a_target_with_a_different_row_is_a_conflict_not_an_overwrite() -> None:
    stale = replace(stress_row(1, tier=1), fingerprint=fingerprint())
    other = stress_row(11, tier=4, adjustment="other")
    rows, report = rematch.resolve([stale, other], by_id(way(11, line(0, 0, 90))))
    assert sorted(r.osm_way_id for r in rows) == [1, 11]
    assert "different value" in report.failed[0].reason


def test_two_missing_rows_claiming_one_way_with_different_values_both_fail() -> None:
    a = replace(stress_row(1, tier=1), fingerprint=fingerprint())
    b = replace(stress_row(2, tier=4, adjustment="b"), fingerprint=fingerprint())
    rows, report = rematch.resolve([a, b], by_id(way(11, line(0, 0, 90))))
    assert [r.osm_way_id for r in rows] == [1, 2]
    assert len(report.failed) == 2


def test_two_missing_rows_with_the_same_value_do_not_duplicate_the_target() -> None:
    a = replace(stress_row(1), fingerprint=fingerprint())
    b = replace(stress_row(2), fingerprint=fingerprint())
    rows, report = rematch.resolve([a, b], by_id(way(11, line(0, 0, 90))))
    assert [r.osm_way_id for r in rows] == [11]
    assert len(report.rematched) == 2


def test_kinds_are_re_matched_independently() -> None:
    access = Override("access", 1, {"bicycle": "yes"}, fingerprint=fingerprint())
    stress = replace(stress_row(1), fingerprint=fingerprint())
    rows, _ = rematch.resolve([access, stress], by_id(way(11, line(0, 0, 90))))
    assert sorted((r.kind, r.osm_way_id) for r in rows) == [("access", 11), ("stress", 11)]


def test_a_present_way_that_no_longer_looks_like_its_fingerprint_is_reported_drifted() -> None:
    # Since hunt D1 (2026-11-08) this holds only for a way redrawn at about its length, or
    # renamed: a split or a merge under the same id is handled by the two tests below.
    row = replace(stress_row(1), fingerprint=fingerprint())
    drifted = by_id(way(1, line(500, 0, 90)))
    rows, report = rematch.resolve([row], drifted)
    assert rows == [row], "it still applies where the id is"
    assert [e.outcome for e in report.entries] == ["drifted"]
    renamed = by_id(way(1, line(0, 0, 90), name="Belair Road"))
    assert rematch.resolve([row], renamed)[1].entries[0].outcome == "drifted"


def test_a_split_that_keeps_the_id_reaches_the_new_piece_too() -> None:
    # Hunt D1 (2026-11-08): OSM split a 400 m Avoid row's way, id 1 keeping 0-200 m and new
    # id 2 taking 200-400 m. Before: reported drifted and applied to way 1 alone.
    old = way(1, line(0, 0, 400))
    row = replace(
        stress_row(1, tier=5, adjustment="avoid-x"),
        fingerprint=rematch.fingerprint_of(old.tags, old.coordinates),
    )
    ways = by_id(way(1, line(0, 0, 200)), way(2, line(0, 200, 200)))
    assert rematch.drift(row.fingerprint, ways[1]) == rematch.DRIFT_SPLIT
    rows, report = rematch.resolve([row], ways)
    assert sorted(r.osm_way_id for r in rows) == [1, 2]
    assert [(e.outcome, e.new_way_ids) for e in report.entries] == [("rematched", (1, 2))]
    # Where the rest cannot be found (a different street now), the piece keeps it.
    alone = by_id(way(1, line(0, 0, 200)), way(2, line(0, 200, 200), name="Other Road"))
    rows, report = rematch.resolve([row], alone)
    assert rows == [row] and report.entries[0].outcome == "drifted"


def test_a_merge_that_keeps_the_id_does_not_spread_the_row() -> None:
    # Hunt D1 (2026-11-08): a 100 m LTS 1 row whose id now covers a 900 m way. Before: the
    # whole 900 m became LTS 1. Now the row is not applied and is reported failed.
    old = way(1, line(0, 0, 100))
    fp = rematch.fingerprint_of(old.tags, old.coordinates)
    row = replace(stress_row(1, tier=1, adjustment="calm-x"), fingerprint=fp)
    merged = by_id(way(1, line(0, 0, 900)))
    assert rematch.drift(fp, merged[1]) == rematch.DRIFT_MERGED
    rows, report = rematch.resolve([row], merged)
    assert rows == [] and report.entries[0].outcome == "failed"
    assert "merged" in report.entries[0].reason
    # An access row closing the way to bicycles stays (err closed, OWNER-DECISIONS 330).
    closing = Override("access", 1, {"bicycle": "no"}, fingerprint=fp)
    rows, report = rematch.resolve([closing], merged)
    assert rows == [closing] and report.entries[0].outcome == "drifted"


@pytest.mark.parametrize(
    "tier,half,kept",
    [(4, False, True), (4, True, True), (5, False, True), (3, True, False), (2, False, False)],
)
def test_a_merge_keeps_an_owners_lts_4_or_avoid_row_and_drops_a_calmer_one(
    tier, half, kept
) -> None:
    # Review of hunt D1: the first fix dropped every stress row on a merged way, so an
    # owner's Avoid on a 100 m stretch vanished when OSM merged it into a 900 m way, and the
    # stretch went back to its computed tier (before: failed, not applied, for every tier).
    # A row at LTS 4 or Avoid warns of the road, as a closing access row does, and stays;
    # only a calmer one, which vouches for road it was not written for, stops spreading.
    old = way(1, line(0, 0, 100))
    fp = rematch.fingerprint_of(old.tags, old.coordinates)
    base = stress_row(1, tier=tier, adjustment="owner-x")
    value = {**base.value, "half": True} if half else base.value
    row = replace(base, value=value, fingerprint=fp)
    rows, report = rematch.resolve([row], by_id(way(1, line(0, 0, 900))))
    if kept:
        assert rows == [row] and report.entries[0].outcome == "drifted"
        assert "LTS 4 or Avoid" in report.entries[0].reason
    else:
        assert rows == [] and report.entries[0].outcome == "failed"


def test_a_curated_table_keyed_by_way_id_follows_a_split_and_drops_a_merge() -> None:
    # Hunt D1 (2026-11-08): the curated speed limits and bike lanes had no fingerprint and
    # were joined on the id alone; with one stored (`load_fingerprints(folder, kind)`) they
    # follow a split and are not spread by a merge. A row without one applies by id.
    old = way(1, line(0, 0, 400))
    fp = rematch.fingerprint_of(old.tags, old.coordinates)
    ways = by_id(way(1, line(0, 0, 200)), way(2, line(0, 200, 200)), way(9, line(900, 0, 900)))
    short = rematch.fingerprint_of(old.tags, line(900, 0, 100))
    values, report = rematch.resolve_keyed(
        "speed", {1: "25 mph", 9: "25 mph", 7: "25 mph"}, {1: fp, 9: short}, ways
    )
    assert values == {1: "25 mph", 2: "25 mph", 7: "25 mph"}
    assert {e.outcome for e in report.entries} == {"rematched", "failed"}


def test_a_folder_without_kinds_loads_its_fingerprints_under_one(tmp_path) -> None:
    fp = fingerprint()
    (tmp_path / "2026-01-01-speed.json").write_text(
        json.dumps({"version": 1, "rows": [{"osm_way_id": 5, "fingerprint": fp}]})
    )
    assert rematch.load_fingerprints(tmp_path, "speed") == {("speed", 5): fp}


def test_the_report_lists_every_missing_row_and_writes_markdown_and_csv() -> None:
    ok = replace(stress_row(1), fingerprint=fingerprint())
    gone = replace(
        stress_row(2),
        fingerprint=rematch.fingerprint_of(
            {"highway": "primary", "name": "Elsewhere"}, line(900, 0, 60)
        ),
    )
    rows, report = rematch.resolve([ok, gone], by_id(way(11, line(0, 0, 90))))
    assert [e.outcome for e in report.entries] == ["failed", "rematched"]
    md, csv_text = report.to_markdown(), report.to_csv()
    assert "| stress | 2 | failed |" in md and "| stress | 1 | rematched | 11 |" in md
    assert csv_text.splitlines()[0] == "kind,old_way_id,outcome,new_way_ids,name,reason"
    assert len(csv_text.splitlines()) == 3 and rows
    empty = rematch.resolve([replace(stress_row(1), fingerprint=fingerprint())], by_id(old_way()))[
        1
    ]
    assert "Every override row's way is in the extract" in empty.to_markdown()


# --- The fixtures -------------------------------------------------------------


def fixture_documents():
    return {p.name: json.loads(p.read_text()) for p in sorted(OVERRIDES.glob("20*.json"))}


def test_every_row_of_every_override_file_carries_a_valid_fingerprint() -> None:
    """Stored with each override so a re-match is possible later (decision 282b)."""
    documents = fixture_documents()
    # 1,785, and the Dupont Circle underpass's 10 access and 10 stress rows (decision 416),
    # less the rows moved to `retire`: South Capitol's 5 (432) and Veirs Mill's 23 (433).
    # And the military reopenings (437.6, 437a-c, 438.2, 439b): 80 access, 17 stress, less the
    # 2 Saint Elizabeths Rd SE Avoid rows the east-of-the-Anacostia file gave up (437c).
    # Plus the crosswalk links' 4 access rows (442), and less the 431 rows 445 took out of the
    # east-of-the-Anacostia file (772 Avoid rows became 341), plus the 6 rows 445d added back
    # (4 Benning ways, 2 ramps), plus the 31 Nannie Helen Burroughs floor rows (445c, all its
    # main carriageway ways at least LTS 3), less the 2 Kenilworth Avenue NE rows 445f retired.
    # Plus the Redland Road sidewalk link's 1 access row (the owner, 2026-10-21), and
    # Aspen Street NW's 5 stress rows (the owner, 2026-10-25), and the 3rd Avenue dirt
    # path's 1 access row (the owner, 2026-10-27), and the Glenmont path's 1 (2026-10-28).
    # Less Montgomery's 381 LTS 5 snapshot rows, retired for the live county layer (review
    # 2026-10-29). Plus R and 1st Streets NW's 24 stress rows (the owner, 2026-10-30), and
    # West Virginia's 309 county-road stress rows (the owner, 2026-10-30), and Northern
    # Virginia's 345 (the owner, 2026-10-31). Plus the whole-DC rating review's 19,802 stress
    # rows (the owner, 2026-11-01), and the region review's Maryland 34,781, Virginia 8,998
    # and West Virginia 434 (2026-11-01).
    assert (
        sum(len(d.get("rows", [])) for d in documents.values())
        == 1785
        + 20
        - 5
        - 23
        + 57
        + 40
        - 2
        + 4
        - 431
        + 6
        + 31
        - 2
        + 1
        + 5
        + 1
        + 1
        - 381
        + 24
        + 309
        + 345
        + 19802
        + 34781
        + 8998
        + 434
        - 1  # River Road 987375476, retired: OSM merged it (rebuild 2026-11-03)
        + 175  # Arlington Bike Comfort Index review (the owner, 2026-11-03)
        + 671  # Baltimore City rating review (the owner, 2026-11-04)
        + 9  # North Bethesda bike lanes, replacing the 9 rows it retires (the owner, 2026-11-10)
        + 1  # Whip-poor-will Way, Patuxent Research Refuge (the owner, 2026-11-12)
        + 2  # Water Street NW, open until the count fix reaches it (the owner, 2026-11-13)
        - 24  # R and 1st Streets NW file removed: retired, superseded by the DC review
        + 6  # three streets put back after the traffic-estimate re-rate (the owner, 2026-12-24)
    )
    for name, document in documents.items():
        if name == "2026-10-06-owner-crosswalk-links.json":
            continue  # 442: way ids only, no fingerprint (owner decision 442)
        for row in document.get("rows", []):
            assert rematch.fingerprint_problem(row.get("fingerprint")) is None, (
                name,
                row["osm_way_id"],
            )


def test_the_override_counts_the_owner_asked_about() -> None:
    kinds = [row["kind"] for d in fixture_documents().values() for row in d.get("rows", [])]
    # 232 access rows, the Dupont underpass's 10 (decision 416), and the 55 military
    # reopenings (437.6, 437a-c) and Pentagon Connector Road's 25 (438.2), and the
    # crosswalk links' 4 (442), and the Redland Road sidewalk link's 1 (the owner, 2026-10-21),
    # and the 3rd Avenue dirt path's 1 (the owner, 2026-10-27), and the Glenmont path's 1
    # (the owner, 2026-10-28), and Whip-poor-will Way's 1 (the owner, 2026-11-12).
    assert kinds.count("access") == 232 + 10 + 55 + 25 + 4 + 1 + 1 + 1 + 1
    # 1,551 stress rows, decision 282a turned one into three, and Dupont's 10 (416).
    # Less the 5 South Capitol (432) and 23 Veirs Mill (433) rows retired; 433's two
    # access rows were replaced, not removed. Saint Elizabeths Rd SE's 2 Avoid rows
    # became 2 tier-4 rows in the military reopenings file (437c), and Jeff Todd
    # Way's 15 carriageway ways have tier-4 rows there (439b). And 445 cut the
    # east-of-the-Anacostia file from 772 rows to 341, and 445d put 6 back (4 Benning ways,
    # 2 ramps), and 445c's floor took in 31 more Nannie Helen Burroughs ways, and 445f retired 2
    # Kenilworth Avenue NE rows. Plus Aspen Street NW's 5 (the owner, 2026-10-25). Less
    # Montgomery's 381 LTS 5 snapshot rows (review 2026-10-29). Plus R and 1st Streets NW's
    # 24 (the owner, 2026-10-30). Plus West Virginia's 309 county-road rows (2026-10-30).
    # Plus Northern Virginia's 345 (2026-10-31). Plus the whole-DC review's 19,802 (2026-11-01).
    # Plus the region review's 34,781 Maryland, 8,998 Virginia and 434 West Virginia rows.
    assert (
        kinds.count("stress")
        == 1551
        - 1
        + 3
        + 10
        - 5
        - 23
        + 15
        - 431
        + 6
        + 31
        - 2
        + 5
        - 381
        + 24
        + 309
        + 345
        + 19802
        + 34781
        + 8998
        + 434
        - 1  # River Road 987375476, retired: OSM merged it (rebuild 2026-11-03)
        + 175  # Arlington Bike Comfort Index review (the owner, 2026-11-03)
        + 671  # Baltimore City rating review (the owner, 2026-11-04)
        + 9  # North Bethesda bike lanes, replacing the 9 rows it retires (the owner, 2026-11-10)
        + 2  # Water Street NW, open until the count fix reaches it (the owner, 2026-11-13)
        - 24  # R and 1st Streets NW file removed: retired, superseded by the DC review
        + 6  # three streets put back after the traffic-estimate re-rate (the owner, 2026-12-24)
    )


def test_the_harford_road_row_is_repointed_at_the_three_ways() -> None:
    document = fixture_documents()["2026-10-01-owner-baltimore-facilities.json"]
    stress = {r["osm_way_id"]: r for r in document["rows"] if r["kind"] == "stress"}
    assert 424993005 not in stress
    new = {1562097553, 1562097555, 1562097556}
    assert new <= set(stress)
    values = {json.dumps(stress[i]["value"], sort_keys=True) for i in new}
    assert len(values) == 1
    assert stress[1562097553]["value"]["tier"] == 1
    assert stress[1562097553]["value"]["adjustment_id"] == "baltimore-track-harford-rd-lts1"
    for way_id in new:
        assert "record 634" in stress[way_id]["evidence"]
        assert "424993005" in stress[way_id]["evidence"]
    (moved,) = document["superseded"]
    assert moved["osm_way_id"] == 424993005 and sorted(moved["replaced_by"]) == sorted(new)
    assert rematch.fingerprint_problem(moved["fingerprint"]) is None
    assert rematch.load_fingerprints()[("stress", 424993005)] == moved["fingerprint"]
    # The row still loaded for the old way applied to nothing in the v0.7.0 staging
    # rebuild: loading the file retires it, by the value the three now carry.
    from core.management.commands.load_access_overrides import parse_retired

    (retired,) = parse_retired(json.dumps(document), "baltimore")
    assert retired["kind"] == "stress" and retired["osm_way_id"] == 424993005
    assert retired["value"] == stress[1562097553]["value"]


def test_the_harford_ways_lie_along_open_baltimore_record_634() -> None:
    """Decision 282a: verified against the City's geometry (the record's line, copied
    from the layer the owner approved, in tests/data)."""
    record = json.loads(
        (Path(__file__).parent / "data" / "open_baltimore_record_634.json").read_text()
    )
    target = rematch._Line(record["coordinates"], 39.35)
    document = fixture_documents()["2026-10-01-owner-baltimore-facilities.json"]
    for row in document["rows"]:
        if row["osm_way_id"] in (1562097553, 1562097555, 1562097556):
            pts = rematch.parse_line(row["fingerprint"]["line"])
            samples = rematch._Line(pts, 39.35).samples()
            assert max(target.distance(s) for s in samples) < 10.0, row["osm_way_id"]


def test_the_fixture_fingerprints_load_by_kind_and_way() -> None:
    found = rematch.load_fingerprints()
    # A retired row carries no fingerprint: it is deleted on load, never re-matched.
    # Plus Aspen Street NW's 5 stress rows (the owner, 2026-10-25), and the 3rd Avenue dirt
    # path's 1 access row (the owner, 2026-10-27), and the Glenmont path's 1 (2026-10-28).
    # Less Montgomery's 381 LTS 5 snapshot rows (review 2026-10-29). Plus R and 1st Streets
    # NW's 24 stress rows (the owner, 2026-10-30), and West Virginia's 309 county-road rows,
    # and Northern Virginia's 345 (2026-10-31).
    assert (
        len(found)
        == 1785
        + 20
        + 1
        - 5
        - 23
        + 57
        + 40
        - 2
        - 431
        + 6
        + 31
        - 2
        + 1
        + 5
        + 1
        + 1
        - 381
        + 24
        + 309
        + 345
        + 19802
        + 34781
        + 8998
        + 434
        - 1  # River Road 987375476, retired: OSM merged it (rebuild 2026-11-03)
        + 168  # Arlington Bike Comfort Index review's 175 rows (the owner, 2026-11-03), 7 on ways
        # that already had a row, which the file retires
        + 531  # Baltimore City rating review's 671 rows (the owner, 2026-11-04), 140 on ways
        # that already had a 2026-11-01 Maryland review row, which the file retires
        + 222842  # own picks (the owner, 2026-11-09): MD 135417, VA 81047 (2 ways not in the
        # 2026-11-02 extract stay by id), WV 6378
        + 1  # Whip-poor-will Way, Patuxent Research Refuge (the owner, 2026-11-12)
        + 72  # Patuxent Research Refuge closed area, one group (the owner, 2026-11-12)
        + 2  # Water Street NW, open until the count fix reaches it (the owner, 2026-11-13)
        + 26354  # the sidewalk re-rate (#1617, the owner's go 2026-12-10), each row fingerprinted
        + 133  # the bridge-sidewalk re-rate (#1682, loaded 2026-12-12): 139 ways, 6 of them
        # already fingerprinted by the 2026-12-10 file, which it retires
        + 1023  # the region bridge-sidewalk re-rate (#1709, loaded 2026-12-13): 1,440 ways,
        # 417 of them already fingerprinted by the 2026-12-10 file, which it retires
        + 14  # Baltimore separated-lane re-rate (loaded 2026-12-13): 232 ways, 218 of them
        # already fingerprinted by earlier files
        + 603  # DC note-fact re-rate (loaded 2026-12-20): 1,034 ways, 431 of them already
        # fingerprinted by earlier files
        + 114  # Baltimore shared-paths walkers (pending): 114 ways no other file names
        + 118  # traffic-estimate re-rate (loaded 2026-12-24): 204 ways, 86 of them already
        # fingerprinted by earlier files
        + 35  # traffic-estimate re-rate, lower (loaded 2026-12-24): 44 ways, 9 of them already
        # fingerprinted by earlier files
        + 1011  # facts-changed re-rate (#1972, loaded 2026-12-24): 33,336 ways, 32,325 of them
        # already fingerprinted by earlier files
        + 105  # Virginia roads re-rated on their own count (#2079, #2083, loaded 2026-12-27): 105
        # ways no earlier file fingerprints
        + 37  # new DC bike lanes, rated for the first time (#2200, #2213, 2026-12-31)
        + 117  # roads raters called closed, Pennsylvania to New England (pending, 2027-01-02)
    )
    closed = json.loads((OVERRIDES / "2027-01-02-closed-by-raters.json").read_text())["groups"]
    assert all(set(g["fingerprints"]) == {str(w) for w in g["ways"]} for g in closed)
    assert ("access", 50426889) in found and ("stress", 1562097556) in found


def test_a_malformed_fingerprint_in_a_file_refuses_the_load(tmp_path) -> None:
    (tmp_path / "2026-x.json").write_text(
        json.dumps({"rows": [{"kind": "stress", "osm_way_id": 5, "fingerprint": {"name": "A"}}]})
    )
    with pytest.raises(rematch.FingerprintRefused):
        rematch.load_fingerprints(tmp_path)


def test_load_approved_attaches_the_fixtures_fingerprints() -> None:
    from pipeline.overrides import load_approved

    class Row:
        def __init__(self, kind, way):
            self.kind, self.osm_way_id, self.value, self.reason = kind, way, {"tier": 1}, ""

    class Query:
        def __init__(self, rows):
            self.rows = rows

        def filter(self, **kwargs):
            return self

        def order_by(self, *args):
            return self

        def only(self, *fields):
            return self

        def iterator(self, chunk_size=None):
            return iter(self.rows)

    class Model:
        objects = Query([Row("stress", 424993005), Row("access", 50426889), Row("stress", 1)])

    loaded = load_approved(Model)
    assert loaded[0].fingerprint["name"] == "Harford Road"
    assert loaded[1].fingerprint["highway"] == "trunk"
    assert loaded[2].fingerprint is None


def test_a_row_set_by_hand_keeps_to_its_way_and_a_files_line_only_finds_a_missing_one() -> None:
    """A level set in the road panel is for the road as it is now, so an older file's shape of
    the way neither drops nor spreads it; it still finds the way where the id is gone."""
    from pipeline.overrides import load_approved

    class Row:
        kind, osm_way_id, reason, fingerprint = "stress", 1, "", None

        def __init__(self, source):
            self.source, self.value = source, stress_row(1, tier=2).value

    class Query(list):
        def filter(self, **kwargs):
            return self

        order_by = only = lambda self, *args: self

        def iterator(self, chunk_size=None):
            return iter(self)

    def rows(source):
        class Model:
            objects = Query([Row(source)])

        return load_approved(Model, fingerprints={("stress", 1): fingerprint()})

    merged = by_id(way(1, line(0, 0, 300)))
    split = by_id(way(1, line(0, 0, 45)), way(2, line(0, 45, 45)))
    gone = by_id(way(11, line(0, 0, 45)), way(12, line(0, 45, 45)))
    for source in ("panel", "agent", "review", "admin"):
        for ways in (merged, split):
            out, report = rematch.resolve(rows(source), ways)
            assert [r.osm_way_id for r in out] == [1], (source, report.entries)
            assert [e.outcome for e in report.entries] == [rematch.OUTCOME_DRIFTED]
        out, _ = rematch.resolve(rows(source), gone)
        assert sorted(r.osm_way_id for r in out) == [11, 12]
    assert rematch.resolve(rows("file"), merged)[0] == []
    assert sorted(r.osm_way_id for r in rematch.resolve(rows("file"), split)[0]) == [1, 2]


@pytest.mark.parametrize(
    "kind,value",
    [
        ("stress", stress_row(1, tier=2).value),
        ("surface", {"surface": "gravel"}),
    ],
)
def test_a_row_set_by_hand_with_its_own_shape_stays_on_a_merged_way(kind, value) -> None:
    """The shape stored with a road-panel row (`core.stress_edits.shapes_at_edit`) has no road
    class. It carries the row onto both pieces of a split, and never drops it in a merge."""
    own = {**rematch.fingerprint_of({"name": "Harford Road"}, line(0, 0, 100)), "highway": None}
    row = Override(kind, 1, value, fingerprint=own)
    merged = by_id(way(1, line(0, 0, 900)))
    rows, report = rematch.resolve([row], merged)
    assert rows == [row]
    (entry,) = report.entries
    assert (entry.outcome, entry.new_way_ids) == ("drifted", (1,))
    assert "set by hand" in entry.reason and "bicycles" not in entry.reason

    split = by_id(way(1, line(0, 0, 50)), way(2, line(0, 50, 50)))
    rows, report = rematch.resolve([row], split)
    assert [(r.osm_way_id, r.value) for r in rows] == [(1, value), (2, value)]
    assert [e.outcome for e in report.entries] == ["rematched"]


# --- Through the rebuild stage --------------------------------------------------


def context_with(tmp_path, ways, stress):
    from pipeline.run import RebuildContext

    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
    )
    context.ways = ways
    context.ways_by_id = {w.osm_id: w for w in ways}
    context.stress_by_way = stress
    return context


@dataclass
class StageWay(W):
    source_tags: dict = field(default_factory=dict)


def test_the_stage_re_points_a_split_way_and_writes_the_report(tmp_path) -> None:
    from pipeline.rebuild import Stage
    from pipeline.run import build_handlers

    ways = [
        StageWay(11, {"highway": "primary", "name": "Harford Road"}, line(0, 0, 45)),
        StageWay(12, {"highway": "primary", "name": "Harford Road"}, line(0, 45, 45)),
        StageWay(20, {"highway": "primary", "name": "Elsewhere Road"}, line(3000, 0, 45)),
    ]
    stress = {w.osm_id: StressResult(Stress.LTS3, "x") for w in ways}
    context = context_with(tmp_path, ways, stress)
    gone = rematch.fingerprint_of({"highway": "primary", "name": "Lost Road"}, line(9000, 0, 60))
    rows = [
        replace(stress_row(1, tier=1), fingerprint=fingerprint()),
        replace(stress_row(2, tier=2, adjustment="lost"), fingerprint=gone),
        stress_row(20, tier=2, adjustment="elsewhere"),
    ]
    build_handlers(context, load_overrides=lambda: rows)[Stage.APPLY_OVERRIDES]()

    assert context.stress_by_way[11].tier is Stress.LTS1
    assert context.stress_by_way[12].tier is Stress.LTS1
    assert context.stress_by_way[20].tier is Stress.LTS2
    report = context.override_report
    assert (report.stress, report.rematched, report.rematch_failed) == (3, 1, 1)
    assert report.unmatched_way_ids == (2,), "the failed row is still listed as unmatched"
    assert "1 rows re-matched to new ways by geometry and name, 1 could not be" in report.summary()
    reports = tmp_path / "work" / "reports"
    assert "| stress | 1 | rematched | 11 12 |" in (reports / "override-rematch.md").read_text()
    assert "stress,2,failed" in (reports / "override-rematch.csv").read_text()


def test_the_stage_with_nothing_missing_still_writes_an_empty_report(tmp_path) -> None:
    from pipeline.rebuild import Stage
    from pipeline.run import build_handlers

    ways = [StageWay(1, {"highway": "primary", "name": "Harford Road"}, line(0, 0, 90))]
    context = context_with(tmp_path, ways, {1: StressResult(Stress.LTS3, "x")})
    rows = [replace(stress_row(1), fingerprint=fingerprint())]
    build_handlers(context, load_overrides=lambda: rows)[Stage.APPLY_OVERRIDES]()
    assert context.override_report.rematched == 0
    assert (
        "Every override row's way is in the extract"
        in (tmp_path / "work" / "reports" / "override-rematch.md").read_text()
    )


def test_the_loader_checks_a_rows_fingerprint(tmp_path) -> None:
    from django.core.management.base import CommandError

    from core.management.commands.load_access_overrides import parse_file

    row = {
        "kind": "access",
        "osm_way_id": 5,
        "value": {"bicycle": "yes"},
        "reason": "r",
        "evidence": "e",
        "fingerprint": fingerprint(),
    }
    assert parse_file(json.dumps({"version": 1, "rows": [row]}), "f") == [row]
    bad = {**row, "fingerprint": {"name": "x"}}
    with pytest.raises(CommandError, match="fingerprint"):
        parse_file(json.dumps({"version": 1, "rows": [bad]}), "f")
    plain = {k: v for k, v in row.items() if k != "fingerprint"}
    assert parse_file(json.dumps({"version": 1, "rows": [plain]}), "f")


def test_the_backfill_script_adds_fingerprints_and_keeps_each_files_indent(tmp_path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "backfill",
        OVERRIDES.parents[1] / "scripts" / "analysis" / "backfill_override_fingerprints.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ways = tmp_path / "ways.jsonl"
    coords = line(0, 0, 90)
    ways.write_text(
        json.dumps({"id": 7, "t": {"highway": "primary", "name": "Harford Road"}, "c": coords})
        + "\n"
    )
    files = tmp_path / "overrides"
    files.mkdir()
    rows = [
        {"kind": "stress", "osm_way_id": 7, "value": {"tier": 1}, "reason": "r", "evidence": "e"},
        {"kind": "stress", "osm_way_id": 8, "value": {"tier": 1}, "reason": "r", "evidence": "e"},
    ]
    path = files / "2026-x.json"
    path.write_text(json.dumps({"version": 1, "rows": rows}, indent=1) + "\n")
    import sys

    sys.argv = ["x", "--ways-jsonl", str(ways), "--overrides", str(files), "--write"]
    assert module.main() == 0
    raw = path.read_text()
    written = json.loads(raw)["rows"]
    assert written[0]["fingerprint"]["name"] == "Harford Road"
    assert "fingerprint" not in written[1], "a way missing from the extract is listed, not invented"
    assert raw == json.dumps(json.loads(raw), indent=1) + "\n", "the file's own indent is kept"


def test_the_west_virginia_county_road_rows_take_only_the_owners_levels() -> None:
    # The owner, 2026-10-30, "Filtered counts, 3 and 3.5": quiet counted county roads LTS 3,
    # the rest LTS 3.5; plus the busy county roads held at 4, one street held at 2, and the WV 9
    # bypass east of Charles Town held at 4.5 ("LTS 4.5").
    document = json.loads((OVERRIDES / "2026-10-30-owner-wv-county-roads.json").read_text())
    levels = {
        "wv-county-road-quiet-lts3": (3, False),
        "wv-county-road-lts3-5": (3, True),
        "wv-busy-county-road-lts4": (4, False),
        "wv-north-fairfax-blvd-lts2": (2, False),
        "wv-9-charles-town-bypass-lts4-5": (4, True),
    }
    for row in document["rows"]:
        value = row["value"]
        assert row["kind"] == "stress"
        assert (value["tier"], value.get("half", False)) == levels[value["adjustment_id"]]
        assert value["visibility"] == "hidden"


def test_the_virginia_rows_take_only_the_owners_levels() -> None:
    # The owner, 2026-10-31, "Let's go with all these" (P4, P8) and "Only the calmest to 1.5"
    # (R2); P3 and P6 withdrawn ("Let the formula decide").
    document = json.loads((OVERRIDES / "2026-10-31-owner-virginia-ratings.json").read_text())
    elsewhere = {
        (row["kind"], row["osm_way_id"])
        for path in OVERRIDES.glob("*.json")
        if path.name != "2026-10-31-owner-virginia-ratings.json"
        for row in json.loads(path.read_text()).get("rows", [])
    }
    ways = [row["osm_way_id"] for row in document["rows"]]
    assert len(ways) == len(set(ways)), "one row per way"
    assert not {("stress", way) for way in ways} & elsewhere, "no way rated in another file"
    count = {"two-lane": 0, "quiet": 0}
    p5 = 0
    # One adjustment id per level: the loader refuses rows of one id that disagree.
    ids: dict[str, set[float]] = {}
    for row in document["rows"]:
        value, evidence = row["value"], row["evidence"]
        level = value["tier"] + (0.5 if value.get("half") else 0.0)
        assert row["kind"] == "stress" and value["visibility"] == "hidden"
        assert row["fingerprint"]["length_m"] > 0
        if value["adjustment_id"] == "va-arl-calmest-uncounted-lts1-5":
            assert level == 1.5 and "Beta's road panel" in evidence and ": LTS 2," in evidence
            assert "under 1,000 vehicles a day" in evidence and "no VDOT count" in evidence
            continue
        if value["adjustment_id"] == "va-ffx-quiet-25-local-lts1-5":
            p5 += 1
            assert level == 1.5 and "This way (P5)" in row["reason"]
            assert "ActiveFairfax" not in evidence + row["reason"]
            assert ": 25 mph on " in evidence or "46.2-870" in evidence
            aadts = re.search(r"VDOT AADT on the blocks along it: ([0-9, ]+) \(", evidence)
            busiest = max(int(a.replace(",", "")) for a in aadts.group(1).split(", "))
            assert 1_000 < busiest <= 1_500, (row["osm_way_id"], busiest)
            assert "highway=tertiary" not in evidence, "the collector floor holds a tertiary at 2"
            assert "maxspeed=" not in evidence or "maxspeed=25 mph" in evidence
            continue
        ids.setdefault(value["adjustment_id"], set()).add(level)
        group = (
            "two-lane"
            if value["adjustment_id"].startswith("va-ffx-posted-35-two-lane-")
            else "quiet"
        )
        assert value["adjustment_id"].startswith(f"va-ffx-posted-35-{group}-lts")
        count[group] += 1
        assert "VDOT Posted Speed Limits" in evidence and ": 35 mph on " in evidence
        assert "ActiveFairfax" not in evidence + row["reason"] and "no maxspeed tag" in evidence
        aadts = re.search(r"VDOT AADT on the blocks along it: ([0-9, ]+) \(", evidence)
        busiest = max(int(a.replace(",", "")) for a in aadts.group(1).split(", "))
        expected = 4.0 if busiest >= 5_000 else 3.5 if busiest > 1_500 else 2.5
        assert level == expected, (row["osm_way_id"], busiest, level)
        was = 3 if group == "two-lane" else 2
        assert f": LTS {was}," in evidence
    assert count == {"two-lane": 26, "quiet": 6} and p5 == 252
    # Each row says why its level, not only that the owner chose it.
    assert all("This way (" in row["reason"] for row in document["rows"])
    assert all(len(levels) == 1 for levels in ids.values()), ids


def test_a_groups_fingerprints_are_read_by_way(tmp_path) -> None:
    """The compact `groups` form (the 2026-11-09 own-picks files) keeps fingerprints by way
    id, and the rebuild reads them as it reads a row's own."""
    print_ = fingerprint()
    group = {
        "kind": "stress",
        "value": {},
        "reason": "r",
        "evidence": "e",
        "ways": [7, 8],
        "fingerprints": {"7": print_},
    }
    (tmp_path / "a.json").write_text(json.dumps({"version": 1, "groups": [group]}))
    assert rematch.load_fingerprints(tmp_path) == {("stress", 7): print_}


def test_the_stage_lists_a_pinned_road_whose_facts_moved(tmp_path, monkeypatch) -> None:
    """Facts changed since rated (`pipeline.rated_facts`; the owner, 2026-11-12): a re-matched
    row's facts follow it to the new ways, the road keeps the row's level, and the report says
    what moved and the formula's level beside ours."""
    from pipeline import rated_facts
    from pipeline.rebuild import Stage
    from pipeline.run import build_handlers

    tags = {"highway": "primary", "name": "Harford Road", "lanes": "4"}
    ways = [StageWay(11, dict(tags), line(0, 0, 45)), StageWay(12, dict(tags), line(0, 45, 45))]
    stress = {w.osm_id: StressResult(Stress.LTS3, "x") for w in ways}
    context = context_with(tmp_path, ways, stress)
    facts = {"highway": "primary", "lanes": 2, "speed_mph": None, "facility": "none"}
    monkeypatch.setattr(
        rated_facts,
        "load",
        lambda: {
            1: rated_facts.Rated(facts, "x.json", "2026-11-09", adjustment_id="harford-lts1"),
            # Re-rated since: the applied row is another, so its old facts are not compared.
            20: rated_facts.Rated(facts, "x.json", "2026-11-09", adjustment_id="own-pick-20"),
        },
    )
    ways.append(StageWay(20, dict(tags, name="Elsewhere Road"), line(3000, 0, 45)))
    stress[20] = StressResult(Stress.LTS3, "x")
    context.ways_by_id[20] = ways[-1]
    rows = [
        replace(stress_row(1, tier=1), fingerprint=fingerprint()),
        stress_row(20, tier=2, adjustment="edit-7"),
    ]
    build_handlers(context, load_overrides=lambda: rows)[Stage.APPLY_OVERRIDES]()

    assert context.stress_by_way[11].tier is Stress.LTS1, "our level stands"
    reports = tmp_path / "work" / "reports"
    text = (reports / "rated-facts-changed.md").read_text()
    assert "Pinned roads with stored facts, in this extract: 2" in text
    assert "Elsewhere Road" not in text
    assert "| 11 | Harford Road | primary | 1.0 | 3.0 | 2026-11-09 | lanes 2 -> 4 |" in text
    assert "12,Harford Road" in (reports / "rated-facts-changed.csv").read_text()
