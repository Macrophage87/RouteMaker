"""Approved override rows, applied during preprocessing.

The override table is the plan's sole path for access corrections. Until the
stage these tests cover existed, it was a table the admin could edit and no stage
ever read: a row could be written, reviewed and approved, and the graph was built
exactly as if it were not there.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from django.conf import settings
from rebuild_fixtures import write_reference_data

from pipeline.extract import close_writer
from pipeline.overrides import (
    Override,
    OverrideRefused,
    apply_access,
    apply_jurisdiction,
    apply_stress,
    load_approved,
)
from routemaker.stress import Stress, StressResult


class Way:
    def __init__(self, osm_id: int, **tags: str) -> None:
        self.osm_id = osm_id
        self.tags = dict(tags)
        self.coordinates = ()
        self.node_ids = ()


def test_an_access_override_rewrites_the_tag_before_the_transform() -> None:
    """Applied before the extract is written, so Valhalla derives its access
    attributes from the corrected value rather than from the original."""
    way = Way(1, highway="secondary", bicycle="no")
    applied, unmatched, superseding = apply_access(
        [way], [Override("access", 1, {"bicycle": "yes"})]
    )
    assert (applied, unmatched) == (1, [])
    assert way.tags["bicycle"] == "yes"
    assert superseding == {1: frozenset({"forward", "backward"})}, (
        "and the way is reported as one the crossings fixture loses in both directions"
    )


def test_an_access_override_may_not_write_outside_the_access_keys() -> None:
    """An override is a correction to what a rider may legally do, not a second
    tag editor. `highway` sets the hierarchy level an edge lands on, whether
    shortcuts are built over it, and whether a maneuver is emitted at all."""
    way = Way(1, highway="secondary")
    with pytest.raises(OverrideRefused, match="not an access key"):
        apply_access([way], [Override("access", 1, {"highway": "residential"})])
    assert way.tags["highway"] == "secondary", "and nothing was written"


def test_a_stress_override_replaces_the_tier_and_says_so() -> None:
    """After classification rather than before: there is no set of tags the rule
    "this road is LTS2, whatever the table says" corresponds to."""
    classified = {1: StressResult(Stress.LTS4, "mixed traffic, 35 mph or above", ("maxspeed",))}
    applied, unmatched = apply_stress(
        classified, [Override("stress", 1, {"tier": 2, "reason": "resurfaced with a shoulder"})]
    )
    assert (applied, unmatched) == (1, [])
    assert classified[1].tier is Stress.LTS2
    assert classified[1].rule == "override: stress adjustment way-1"
    # The reason is for the audit trail (the owner, 2026-09-27: the quoted
    # reason is never shown), so it does not travel into the segment's rule.
    assert "resurfaced" not in classified[1].rule
    assert classified[1].assumed == ("maxspeed",), "the provenance of the inputs survives"


def test_a_stress_override_keeps_the_statutory_default() -> None:
    """OWNER-DECISIONS 469: a road an override raises is still priced at the speed
    the law sets where nothing is posted, not at the 45 mph stopgap."""
    classified = {
        1: StressResult(Stress.LTS3, "mixed traffic, 30 mph", ("maxspeed",), default_speed_mph=30.0)
    }
    apply_stress(classified, [Override("stress", 1, {"tier": 4})])
    assert classified[1].tier is Stress.LTS4
    assert classified[1].default_speed_mph == 30.0


FLOOR = {
    "tier": 3,
    "at_least": True,
    "adjustment_id": "a-floor",
    "category": "driver_behaviour",
    "visibility": "hidden",
    "annotation_status": "approved",
    "display": "route_only",
}


@pytest.mark.parametrize(
    ("computed", "expected", "applied"),
    [
        (Stress.LTS1, Stress.LTS3, 1),
        (Stress.LTS2, Stress.LTS3, 1),
        (Stress.LTS3, Stress.LTS3, 0),
        (Stress.LTS4, Stress.LTS4, 0),
        (Stress.AVOID, Stress.AVOID, 0),
    ],
)
def test_a_floor_row_only_raises(computed, expected, applied) -> None:
    """OWNER-DECISIONS 445c: "at least an LTS3" - max(classifier, floor)."""
    classified = {1: StressResult(computed, "the classifier's reason")}
    assert apply_stress(classified, [Override("stress", 1, dict(FLOOR))]) == (applied, [])
    assert classified[1].tier is expected
    if applied:
        assert classified[1].rule == "override: stress adjustment a-floor"
        assert classified[1].adjustment.direction == "up"
    else:
        assert classified[1].rule == "the classifier's reason", "the classifier's tier stands"
        assert classified[1].adjustment is None


def test_a_row_without_at_least_still_sets_the_tier_down() -> None:
    value = {k: v for k, v in FLOOR.items() if k != "at_least"}
    classified = {1: StressResult(Stress.LTS4, "mixed traffic")}
    assert apply_stress(classified, [Override("stress", 1, value)]) == (1, [])
    assert classified[1].tier is Stress.LTS3
    assert classified[1].adjustment.direction == "down"


@pytest.mark.parametrize("bad", ["yes", 1, None])
def test_at_least_is_a_boolean(bad) -> None:
    from pipeline.overrides import stress_value_problem

    assert stress_value_problem(dict(FLOOR)) is None
    assert stress_value_problem({**FLOOR, "at_least": False}) is None
    assert "at_least" in stress_value_problem({**FLOOR, "at_least": bad})
    with pytest.raises(OverrideRefused, match="at_least"):
        apply_stress(
            {1: StressResult(Stress.LTS1, "x")},
            [Override("stress", 1, {**FLOOR, "at_least": bad})],
        )


def test_a_stress_override_keeps_the_agency_audit_of_the_inputs() -> None:
    """M42 (review r1): a curated row sets the tier, and the record of which agency,
    OSM or default supplied each input the classifier read stays on the segment."""
    audit = (("aadt", "ddot"), ("maxspeed", "dc-roadway-block"), ("blocks", "dc-1-0"))
    classified = {1: StressResult(Stress.LTS4, "x", attr_sources=audit)}
    apply_stress(classified, [Override("stress", 1, {"tier": 5})])
    assert classified[1].tier is Stress.AVOID
    assert classified[1].attr_sources == audit


def test_a_jurisdiction_override_replaces_the_authority_assignment() -> None:
    way = Way(1, highway="secondary")
    way.tags["_jurisdictions"] = "Fairfax County"
    applied, _unmatched = apply_jurisdiction(
        [way], [Override("jurisdiction", 1, {"authorities": ["National Park Service"]})]
    )
    assert applied == 1
    assert way.tags["_jurisdictions"] == "National Park Service"


def test_a_jurisdiction_override_naming_nothing_is_refused() -> None:
    """Silently clearing the authority would read as "no authority applies",
    which is the one answer the jurisdiction layer must never invent."""
    with pytest.raises(OverrideRefused, match="names no authorities"):
        apply_jurisdiction([Way(1)], [Override("jurisdiction", 1, {"authorities": []})])


def test_an_override_matching_no_way_is_reported_rather_than_dropped() -> None:
    """An approved correction that reaches nothing is a correction that is not in
    force. The clip moved, or the way was replaced upstream, and either way
    someone needs told."""
    applied, unmatched, superseding = apply_access(
        [Way(1)], [Override("access", 999, {"bicycle": "yes"})]
    )
    assert (applied, unmatched, superseding) == (0, [999], {})


def test_each_kind_only_applies_to_its_own_stage() -> None:
    """The three kinds correct three different things and land in three different
    places; a stress row reaching the access stage would be a tag written from a
    tier."""
    rows = [
        Override("access", 1, {"bicycle": "yes"}),
        Override("stress", 1, {"tier": 1}),
        Override("jurisdiction", 1, {"authorities": ["DDOT"]}),
    ]
    way = Way(1, highway="secondary")
    assert apply_access([way], rows)[0] == 1
    assert apply_stress({1: StressResult(Stress.LTS3, "x")}, rows)[0] == 1
    assert apply_jurisdiction([way], rows)[0] == 1


@pytest.mark.django_db
def test_only_approved_rows_reach_the_pipeline() -> None:
    """Approval crosses guilds - a correction to a Virginia parkway is not
    Arlington's to make alone - so an unapproved row is a proposal, and a
    proposal that changed the graph while it waited would make the review
    meaningless. Filtered in the query, so no later stage can decide to apply
    one."""
    from core.models import Override as OverrideRow

    OverrideRow.objects.create(
        kind="access",
        osm_way_id=1,
        value={"bicycle": "yes"},
        reason="r",
        evidence="e",
        approved=True,
    )
    OverrideRow.objects.create(
        kind="access",
        osm_way_id=2,
        value={"bicycle": "yes"},
        reason="r",
        evidence="e",
    )

    loaded = load_approved()
    assert [row.osm_way_id for row in loaded] == [1]


@pytest.mark.django_db
def test_the_rebuild_stage_applies_every_kind_and_reports_what_it_did(tmp_path) -> None:
    """The wiring, not the functions. The stage sits after jurisdiction tagging
    and before the extract is written, which is the one position that is late
    enough for all three kinds and early enough for the graph."""
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, build_handlers

    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
    )
    way = Way(1, highway="secondary", bicycle="no")
    context.ways = [way]
    context.stress_by_way = {1: StressResult(Stress.LTS4, "mixed traffic, 35 mph or above")}

    rows = [
        Override("access", 1, {"bicycle": "yes"}),
        Override("stress", 1, {"tier": 2, "reason": "reviewed"}),
        Override("jurisdiction", 1, {"authorities": ["DDOT"]}),
    ]
    handlers = build_handlers(context, load_overrides=lambda: rows)
    handlers[Stage.APPLY_OVERRIDES]()

    assert way.tags["bicycle"] == "yes"
    assert context.stress_by_way[1].tier is Stress.LTS2
    assert way.tags["_jurisdictions"] == "DDOT"
    assert context.override_report.total == 3
    assert context.override_report.unmatched_way_ids == ()


def test_the_stage_runs_after_jurisdiction_tagging_and_before_the_extract_is_written() -> None:
    from pipeline.rebuild import Stage

    order = list(Stage)
    assert order.index(Stage.TAG_JURISDICTIONS) < order.index(Stage.APPLY_OVERRIDES)
    assert order.index(Stage.CLASSIFY_STRESS) < order.index(Stage.APPLY_OVERRIDES)
    assert order.index(Stage.APPLY_OVERRIDES) < order.index(Stage.INJECT_TAGS)


# --- The corrected value reaching the graph -------------------------------------

# The way the source leaves open and the way the source bars.
OPEN_WAY = 100
BARRED_WAY = 200


def _write_access_extract(path: Path) -> None:
    """Two roads: one the source says nothing about, one the source bars.

    The two directions an access correction runs in. A row that bars a way the
    tags leave open has to add a key the source PBF does not carry, and a row
    that opens a way the tags bar has to overwrite one it does. Both are
    written from the source file by `write_extract`, so both are only in the
    variant extracts if `inject_tags` says so.
    """
    import osmium

    Path(path).unlink(missing_ok=True)  # osmium refuses to overwrite
    writer = osmium.SimpleWriter(str(path))
    try:
        for node_id, (lon, lat) in {
            1: (-77.02, 38.90),
            2: (-77.01, 38.90),
            3: (-77.02, 38.91),
            4: (-77.01, 38.91),
        }.items():
            writer.add_node(
                osmium.osm.mutable.Node(id=node_id, location=(lon, lat), tags={}, version=1)
            )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=OPEN_WAY,
                nodes=[1, 2],
                version=1,
                tags={"highway": "secondary", "name": "Open Road"},
            )
        )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=BARRED_WAY,
                nodes=[3, 4],
                version=1,
                tags={"highway": "residential", "name": "Barred Road", "bicycle": "no"},
            )
        )
    finally:
        close_writer(writer)


def _inject_through_the_real_stages(tmp_path, rows, legality=(), context_out=None):
    """APPLY_OVERRIDES then INJECT_TAGS, from the production handler set, and
    the variant extracts they leave on disk read back with the real reader."""
    from pipeline.extract import read_ways
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, ReferenceData, build_handlers
    from pipeline.variants import Variant

    source_pbf = tmp_path / "source.osm.pbf"
    _write_access_extract(source_pbf)
    reference_dir = write_reference_data(tmp_path, legality=legality)

    context = RebuildContext(
        source_pbf=source_pbf,
        work_dir=tmp_path / "work",
        reference_dir=reference_dir,
        tiles_dir=tmp_path / "tiles",
    )
    context.ways = read_ways(source_pbf)
    context.ways_by_id = {way.osm_id: way for way in context.ways}
    context.reference = ReferenceData.load(reference_dir, context.ways)

    handlers = build_handlers(context, load_overrides=lambda: rows)
    handlers[Stage.APPLY_OVERRIDES]()
    handlers[Stage.INJECT_TAGS]()

    if context_out is not None:
        context_out.append(context)
    return {
        variant: {way.osm_id: way.tags for way in read_ways(context.variant_pbf(variant))}
        for variant in Variant
    }


@pytest.mark.django_db
def test_an_approved_access_override_reaches_every_variants_extract(tmp_path) -> None:
    """The override table is the plan's sole audited path for access
    corrections, and until this passed it changed nothing about the graph.

    `apply_access` rewrote `Way.tags` in memory; `inject_tags` then wrote out
    only the keys where the variant's tags differed from `way.tags` - which is
    the object the override had just been written onto - so for the standard
    and no-trail variants, whose `inject` hands the same tags straight back, the
    correction diffed away against itself. `write_extract` rebuilds each way's
    tags from the source PBF, so a key that never reaches that diff never
    reaches the file, the transform, or Valhalla. A row could be written,
    reviewed and approved across guilds and the graph was built exactly as if
    it were not there.

    Both directions, because they fail differently: barring a way the source
    leaves open means adding a key the source PBF does not carry, and opening a
    way the source bars means overwriting one it does.
    """
    from pipeline.variants import Variant

    by_variant = _inject_through_the_real_stages(
        tmp_path,
        [
            Override("access", OPEN_WAY, {"bicycle": "no"}),
            Override("access", BARRED_WAY, {"bicycle": "yes"}),
        ],
    )

    assert set(by_variant) == set(Variant), "every variant is built from the same correction"
    for variant, tags in by_variant.items():
        assert tags[OPEN_WAY]["bicycle"] == "no", (
            f"the {variant.value} extract does not carry the approved bar on {OPEN_WAY}"
        )
        assert tags[BARRED_WAY]["bicycle"] == "yes", (
            f"the {variant.value} extract still carries the source's bar on {BARRED_WAY}"
        )
        assert tags[OPEN_WAY]["highway"] == "secondary", "and the rest of the way is untouched"
        assert tags[BARRED_WAY]["name"] == "Barred Road"


@pytest.mark.django_db
def test_an_extract_never_carries_an_underscore_key(tmp_path) -> None:
    """`_jurisdictions` is an annotation for this process, not an OSM key.

    It reaches `Way.tags` from two places - the jurisdiction stage and an
    approved jurisdiction override - and once the tag diff is taken against the
    source's tags rather than against the working copy, anything written onto
    that copy is a candidate for the file. An invented key on a real way in a
    PBF is a thing every later reader of that file has to trip over, so the
    whole prefix is filtered out of the diff.
    """
    by_variant = _inject_through_the_real_stages(
        tmp_path,
        [
            Override("access", OPEN_WAY, {"bicycle": "no"}),
            Override("jurisdiction", OPEN_WAY, {"authorities": ["DDOT", "National Park Service"]}),
        ],
    )

    for variant, tags in by_variant.items():
        written = sorted(key for way_tags in tags.values() for key in way_tags)
        assert not [key for key in written if key.startswith("_")], (
            f"the {variant.value} extract carries an internal key: {written}"
        )
        assert tags[OPEN_WAY]["bicycle"] == "no", (
            "and the filter has not swallowed the correction it sits next to"
        )


# --- The audited table against the checked-in fixture ------------------------------


def test_only_a_bicycle_key_is_reported_as_superseding_the_fixture() -> None:
    """The report is of a collision, not of an override.

    `rm:bridge_bicycle` decides the `bicycle` key and nothing else, and
    `bridge_may_be_granted` already refuses to widen over an `access`
    restriction, so a row writing only `access` collides with nothing and the
    fixture keeps its say. Reporting it anyway would withhold a checked-in
    legality row on the strength of a correction that never touched it.
    """
    ways = [Way(1, highway="secondary"), Way(2, highway="secondary"), Way(3, highway="secondary")]
    applied, _unmatched, superseding = apply_access(
        ways,
        [
            Override("access", 1, {"access": "no"}),
            Override("access", 2, {"bicycle:forward": "no", "oneway:bicycle": "yes"}),
            Override("access", 3, {"oneway:bicycle": "no"}),
        ],
    )
    assert applied == 3
    assert superseding == {2: frozenset({"forward"})}, (
        f"only the row that wrote a bicycle key, for the direction it wrote: {superseding}"
    )


@pytest.mark.django_db
def test_an_access_override_outranks_the_crossings_fixture_on_the_same_way(tmp_path) -> None:
    """Both directions of the collision the fixture used to win.

    `inject_tags` emitted `rm:bridge_bicycle` for every way the fixture has an
    opinion about, whatever the override table said, and the transform writes
    the `bicycle` key from that tag: `bicycle=no` (legality false) and, through
    `bridge_may_be_granted`, `bicycle=yes` (legality true). That guard reads
    `access` and `vehicle` and never the bicycle keys - correctly, because a
    legality row is itself a correction to OSM's `bicycle` tagging - so on all
    eighteen fixture rows the checked-in file overwrote the approved,
    cross-guild-reviewed row in whichever direction it ran. The audited table is
    the plan's sole path for an access correction (PLAN:18, :28), so the tag is
    withheld on exactly those ways, on every variant.
    """
    from pipeline.variants import Variant

    contexts: list = []
    by_variant = _inject_through_the_real_stages(
        tmp_path,
        [
            # Fixture-legal, reviewer bars it: without the fix the extract
            # carried bicycle=no *and* rm:bridge_bicycle=yes, and the transform
            # granted bicycle=yes back over the row.
            Override("access", OPEN_WAY, {"bicycle": "no"}),
            # Fixture-illegal, reviewer opens it: the `false` half writes
            # bicycle=no unconditionally, with no guard at all.
            Override("access", BARRED_WAY, {"bicycle": "yes"}),
        ],
        legality={OPEN_WAY: True, BARRED_WAY: False},
        context_out=contexts,
    )

    for variant, tags in by_variant.items():
        for way_id, expected in ((OPEN_WAY, "no"), (BARRED_WAY, "yes")):
            assert "rm:bridge_bicycle" not in tags[way_id], (
                f"the {variant.value} extract still hands the transform the fixture's "
                f"legality on way {way_id}, which is what overwrites the approved row"
            )
            assert tags[way_id]["bicycle"] == expected, (
                f"the {variant.value} extract does not carry the approved value on {way_id}"
            )
    assert set(by_variant) == set(Variant)

    report = contexts[0].override_report
    assert report.access == 2
    assert report.fixture_rows_superseded == 2, (
        "an operator reading the rebuild log is told a checked-in row was overruled"
    )
    both = frozenset({"forward", "backward"})
    assert contexts[0].bicycle_override_directions == {OPEN_WAY: both, BARRED_WAY: both}


@pytest.mark.django_db
def test_an_override_with_nothing_to_supersede_leaves_the_fixture_alone(tmp_path) -> None:
    """The withholding is scoped to the collision.

    A row writing only `access=no` says nothing about the bicycle key, and
    `bridge_may_be_granted` refuses to widen over an `access` restriction
    anyway, so the fixture's legality still reaches the transform; and a way the
    fixture has no opinion about was never a collision at all. Without this the
    fix would silently disable the crossings fixture on any bridge carrying any
    access row.
    """
    contexts: list = []
    by_variant = _inject_through_the_real_stages(
        tmp_path,
        [
            Override("access", OPEN_WAY, {"access": "no"}),
            Override("access", BARRED_WAY, {"bicycle": "yes"}),
        ],
        legality={OPEN_WAY: True},
        context_out=contexts,
    )

    for variant, tags in by_variant.items():
        assert tags[OPEN_WAY]["rm:bridge_bicycle"] == "yes", (
            f"the {variant.value} extract lost a legality row nothing overruled"
        )
        assert tags[OPEN_WAY]["access"] == "no", "and the correction itself is still there"
        assert "rm:bridge_bicycle" not in tags[BARRED_WAY], "the fixture has no opinion here"

    report = contexts[0].override_report
    assert report.fixture_rows_superseded == 0, (
        "a bicycle key on a way the fixture says nothing about supersedes nothing"
    )


@pytest.mark.django_db
def test_the_superseded_way_is_named_in_one_info_line(tmp_path, caplog) -> None:
    """A checked-in row being overruled is a thing an operator reading the
    rebuild log should be able to see per way, not only as a count."""
    import logging

    with caplog.at_level(logging.INFO, logger="pipeline.run"):
        _inject_through_the_real_stages(
            tmp_path,
            [Override("access", OPEN_WAY, {"bicycle": "no"})],
            legality={OPEN_WAY: True},
        )

    lines = [
        record.getMessage()
        for record in caplog.records
        if "crossings fixture" in record.getMessage()
    ]
    assert len(lines) == 1, lines
    assert str(OPEN_WAY) in lines[0] and "Open Road" in lines[0]


@pytest.mark.django_db
def test_an_approved_row_of_a_kind_no_applier_handles_is_refused(tmp_path) -> None:
    """A kind outside the four is a row that was written, reviewed and approved
    and then did nothing at all - the failure this stage exists to end, arriving
    a second way. The model's `Kind` choices are a form-level guard, not a column
    constraint, so a fourth kind added there without an applier here would be
    inert rather than refused. Terminal, not retried: a fifth attempt applies it
    no more than the first.
    """
    from config.procrastinate import terminal_causes
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, ValidationFailed, build_handlers

    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
    )
    context.ways = [Way(1, highway="secondary")]
    rows = [Override("lane", 1, {"lanes": 2})]
    handlers = build_handlers(context, load_overrides=lambda: rows)

    with pytest.raises(ValidationFailed, match="lane") as raised:
        handlers[Stage.APPLY_OVERRIDES]()
    assert "way 1" in str(raised.value), "the row is named, not only the kind"
    assert isinstance(raised.value, terminal_causes()), "and a retry cannot fix it"
    assert context.override_report is None, "nothing was applied on the way past it"


@pytest.mark.parametrize(
    "field",
    ["access", "stress", "jurisdiction", "surface", "fixture_rows_superseded", "unmatched_way_ids"],
)
def test_every_field_of_the_override_report_reaches_its_summary(field) -> None:
    """The summary is the report as anything outside the stage sees it, so a
    field it drops is a field nobody reads again. Each one, changed alone,
    changes the line."""
    from dataclasses import replace

    from pipeline.overrides import OverrideReport

    base = OverrideReport(access=2, stress=3, jurisdiction=4, surface=6, fixture_rows_superseded=5)
    changed = replace(
        base, **{field: (77,) if field == "unmatched_way_ids" else getattr(base, field) + 10}
    )
    assert changed.summary() != base.summary(), field


# Each count's label in the summary, as the pattern that reads it back.
SUMMARY_COUNT_LABELS = {
    "access": r"(\d+) access\b",
    "stress": r"(\d+) stress\b",
    "jurisdiction": r"(\d+) jurisdiction\b",
    "surface": r"(\d+) surface\b",
    "fixture_rows_superseded": r"(\d+) checked-in crossing rows superseded\b",
}


def summary_counts(text: str) -> dict[str, list[int]]:
    """Every number the summary puts in front of each count's label."""
    import re

    return {
        field: [int(n) for n in re.findall(pattern, text)]
        for field, pattern in SUMMARY_COUNT_LABELS.items()
    }


@pytest.mark.parametrize(
    "counts",
    [
        {"access": 2, "stress": 3, "jurisdiction": 4, "surface": 6, "fixture_rows_superseded": 5},
        {"access": 0, "stress": 1, "jurisdiction": 0, "surface": 0, "fixture_rows_superseded": 0},
        {
            "access": 7,
            "stress": 0,
            "jurisdiction": 11,
            "surface": 17,
            "fixture_rows_superseded": 13,
        },
    ],
)
def test_each_count_in_the_summary_sits_under_its_own_label(counts) -> None:
    """Which kind was in force is one of the questions the line answers, so a
    count must be read back next to its own label: a stress override reported
    as an access one is a wrong answer that a changes-when-changed check still
    passes. The values are distinct so a swap or a total cannot match."""
    from pipeline.overrides import OverrideReport

    text = OverrideReport(**counts).summary()
    assert summary_counts(text) == {field: [n] for field, n in counts.items()}, text


def test_the_summary_names_the_rows_that_matched_nothing_and_bounds_the_list() -> None:
    from pipeline.overrides import OverrideReport

    few = OverrideReport(unmatched_way_ids=(11, 22))
    assert "11" in few.summary() and "22" in few.summary()

    limit = OverrideReport.SUMMARY_WAY_IDS
    many = OverrideReport(unmatched_way_ids=tuple(range(1000, 1000 + limit + 5)))
    text = many.summary()
    assert str(1000 + limit - 1) in text, "the first ones are named"
    assert str(1000 + limit) not in text, "and the list stops at the bound"
    assert "5 more" in text, "saying how many it left out"


@pytest.mark.parametrize("extra", [-20, -1, 0, 1, 5, 1000])
def test_the_summary_names_exactly_the_first_ids_and_counts_the_rest(extra) -> None:
    """Read back, the line gives the ids it names and the count it left out, and
    both are the report's own: no id past the bound, no "and 0 more" at exactly
    the bound, the true remainder past it, and no empty list when nothing was
    unmatched. A substring check could not tell "5 more" from "25 more"."""
    import re

    from pipeline.overrides import OverrideReport

    limit = OverrideReport.SUMMARY_WAY_IDS
    ids = tuple(range(9_000_000, 9_000_000 + limit + extra))
    text = OverrideReport(unmatched_way_ids=ids).summary()

    counts = [int(n) for n in re.findall(r"(\d+) approved rows matched no way", text)]
    assert counts == [len(ids)], text
    named = [int(n) for n in re.findall(r"\b9\d{6}\b", text)]
    assert named == list(ids[:limit]), text
    left_out = [int(n) for n in re.findall(r"\b(\d+) more\b", text)]
    assert left_out == ([len(ids) - limit] if len(ids) > limit else []), text
    assert ("(" in text) == bool(ids), text


@pytest.mark.django_db
def test_the_override_stage_logs_its_report(tmp_path, caplog) -> None:
    """The per-way lines were the whole trail; the report is logged whole too."""
    import logging

    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, build_handlers

    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
    )
    context.ways = [Way(1, highway="secondary", bicycle="no")]
    context.ways_by_id = {1: context.ways[0]}
    rows = [Override("access", 1, {"bicycle": "yes"}), Override("access", 9, {"bicycle": "no"})]
    handlers = build_handlers(context, load_overrides=lambda: rows)

    with caplog.at_level(logging.INFO, logger="pipeline.run"):
        handlers[Stage.APPLY_OVERRIDES]()

    report = context.override_report
    assert (report.access, report.unmatched_way_ids) == (1, (9,))
    assert report.summary() in caplog.messages, caplog.messages


def test_the_handled_kinds_are_the_four_the_appliers_implement_and_the_model_offers() -> None:
    """Enumerated, not only read by name.

    The refusal above pins what happens to a kind outside the set; it cannot see
    the set growing. A fourth member added here without an applier is the same
    inert row arriving through the other door - approved, accepted by the stage,
    and applied by nothing - and the refusal test stays green because its kind
    is still outside. So the set is asserted whole, against the model's own
    choices, which are what the admin lets a reviewer write.
    """
    from core.models import Override as OverrideRow
    from pipeline.overrides import HANDLED_KINDS

    assert HANDLED_KINDS == {"access", "stress", "jurisdiction", "surface"}
    assert set(OverrideRow.Kind.values) == HANDLED_KINDS, (
        "the admin offers a kind the stage does not handle, or the stage handles one "
        "nobody can write"
    )


@pytest.mark.django_db
def test_a_row_the_appliers_refuse_stops_the_rebuild_rather_than_retrying_it(tmp_path) -> None:
    """The other refusal, through the same door.

    An approved row that writes outside the access keys, or a jurisdiction row
    naming no authority, is answered by editing the row. `OverrideRefused` is a
    plain ValueError and nothing listed it as terminal, so each one was retried
    five times - five full rebuilds, hours apiece - before the alert said
    anything an operator could act on.
    """
    from config.procrastinate import terminal_causes
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, ValidationFailed, build_handlers

    context = RebuildContext(
        source_pbf=tmp_path / "source.osm.pbf",
        work_dir=tmp_path / "work",
        reference_dir=tmp_path / "reference",
    )
    context.ways = [Way(1, highway="secondary")]
    handlers = build_handlers(
        context, load_overrides=lambda: [Override("access", 1, {"highway": "residential"})]
    )

    with pytest.raises(ValidationFailed, match="not an access key") as raised:
        handlers[Stage.APPLY_OVERRIDES]()
    assert isinstance(raised.value, terminal_causes())
    assert context.ways[0].tags["highway"] == "secondary", "and nothing was written"


def test_a_stress_override_keeps_the_counts_provenance_beside_the_agency():
    """The override replaces the tier and the rule; the count that reached the
    way, its year and its agency are facts about the way that the override does
    not change, and the published derivative asks which segments a source
    touched. Dropping any of the three here would make an overridden segment
    look untouched by the agency whose count it carries."""
    current = StressResult(
        Stress.LTS3, "x", (), volume_source="mdot-sha", volume_aadt=12_000, volume_year=2022
    )
    rows = [Override("stress", 1, {"tier": 1, "reason": "field check"})]
    stress_by_way = {1: current}
    assert apply_stress(stress_by_way, rows)[0] == 1
    result = stress_by_way[1]
    assert result.tier is Stress.LTS1
    assert (result.volume_source, result.volume_aadt, result.volume_year) == (
        "mdot-sha",
        12_000,
        2022,
    )


# --- what the variant extracts are diffed against -------------------------------


def _per_way_tags_for(tmp_path, monkeypatch, rows) -> dict:
    """The mapping `inject_tags` hands `write_extract`, for the standard variant.

    Captured rather than read back off the file, because the file cannot tell
    the two apart: `write_extract` rebuilds every way's tags from the source
    PBF and lays this mapping over them, so a mapping that restates a tag the
    source already carries produces a byte-identical way. The mapping is the
    diff, and whether it is a diff at all is what this checks.
    """
    from pipeline import extract as extract_module
    from pipeline.extract import read_ways
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, ReferenceData, build_handlers
    from pipeline.variants import Variant

    source_pbf = tmp_path / "source.osm.pbf"
    _write_access_extract(source_pbf)
    reference_dir = write_reference_data(tmp_path)

    context = RebuildContext(
        source_pbf=source_pbf,
        work_dir=tmp_path / "work",
        reference_dir=reference_dir,
        tiles_dir=tmp_path / "tiles",
    )
    context.ways = read_ways(source_pbf)
    context.ways_by_id = {way.osm_id: way for way in context.ways}
    context.reference = ReferenceData.load(reference_dir, context.ways)

    seen: dict = {}
    real = extract_module.write_extract

    def capture(source, destination, way_tags, *args, **kwargs):
        if destination == context.variant_pbf(Variant.STANDARD):
            seen.update({way_id: dict(tags) for way_id, tags in way_tags.items()})
        return real(source, destination, way_tags, *args, **kwargs)

    monkeypatch.setattr(extract_module, "write_extract", capture)
    # Written in this process, where the capture is (`ExtractWriters` of 1).
    monkeypatch.setattr(settings, "REBUILD_EXTRACT_WRITERS", 1)
    handlers = build_handlers(context, load_overrides=lambda: rows)
    handlers[Stage.APPLY_OVERRIDES]()
    handlers[Stage.INJECT_TAGS]()
    return seen


@pytest.mark.django_db
def test_a_way_nothing_corrected_contributes_no_osm_tags_to_the_diff(tmp_path, monkeypatch) -> None:
    """The diff is against the tags the source carried, so a way no stage wrote
    on has nothing to say about its own OSM keys.

    Diffed against an empty snapshot instead, every key the way carries reads as
    a change and the mapping becomes a restatement of the whole extract - which
    is byte-identical on the way out and so invisible in the file, but means the
    diff has stopped being a diff and an override is no longer distinguishable
    from the source's own tagging.
    """
    from pipeline.extract import DERIVED_PREFIX

    per_way = _per_way_tags_for(tmp_path, monkeypatch, rows=[])

    assert set(per_way) == {OPEN_WAY, BARRED_WAY}, per_way
    for way_id, tags in per_way.items():
        source_keys = {
            key: value for key, value in tags.items() if not key.startswith(DERIVED_PREFIX)
        }
        assert source_keys == {}, (
            f"way {way_id} is unchanged by every stage and still contributes "
            f"{source_keys} to the variant extract's tag diff"
        )


@pytest.mark.django_db
def test_an_approved_correction_is_the_only_osm_key_in_the_diff(tmp_path, monkeypatch) -> None:
    """And the other side of it: the one key a reviewer corrected is exactly
    what the diff carries, so what the extract gains over the source is the
    correction and nothing else."""
    from pipeline.extract import DERIVED_PREFIX

    per_way = _per_way_tags_for(
        tmp_path, monkeypatch, rows=[Override("access", OPEN_WAY, {"bicycle": "no"})]
    )

    corrected = {
        key: value for key, value in per_way[OPEN_WAY].items() if not key.startswith(DERIVED_PREFIX)
    }
    assert corrected == {"bicycle": "no"}, corrected
    untouched = {
        key: value
        for key, value in per_way[BARRED_WAY].items()
        if not key.startswith(DERIVED_PREFIX)
    }
    assert untouched == {}, untouched


def test_an_override_can_never_write_a_derived_key() -> None:
    """Why `inject_tags` can merge the derived tags over the corrections without
    choosing between them: the two key spaces do not meet.

    Every tag this pipeline derives is written under `rm:` (`extract.derived_tags`),
    and the only keys that reach the diff from the tag side are the ones a stage
    wrote - `apply_access`, which refuses anything outside `ACCESS_KEYS`, and
    `variants.inject`. A source key the source itself still carries is equal to
    the snapshot and never reaches the diff at all. So the merge order of
    `{**changes, **derived}` is unobservable, and it is unobservable because of
    this refusal rather than by luck - which is what makes it worth stating.
    """
    from pipeline.extract import DERIVED_PREFIX
    from pipeline.overrides import ACCESS_KEYS

    assert not any(key.startswith(DERIVED_PREFIX) for key in ACCESS_KEYS), (
        f"an access override may write a {DERIVED_PREFIX} key, so a correction and a "
        "derived value can now collide and the merge order in `inject_tags` decides "
        "which one the graph is built from"
    )
    way = Way(OPEN_WAY, highway="secondary")
    with pytest.raises(OverrideRefused, match="not an access key"):
        apply_access([way], [Override("access", OPEN_WAY, {f"{DERIVED_PREFIX}stress_tier": "1"})])
    assert way.tags == {"highway": "secondary"}, "and nothing was written"


def test_a_stress_rows_reason_never_reaches_the_tier() -> None:
    """The owner's quoted reason is audit-only (2026-09-27); the tier names its
    adjustment instead."""
    from pipeline.overrides import Override, apply_stress
    from routemaker.stress import Stress, StressResult

    classified = {7: StressResult(Stress.LTS4, "mixed traffic, 35 mph or above")}
    row = Override("stress", 7, {"tier": 5}, reason="Legal but avoid. The owner's words.")
    apply_stress(classified, [row])
    assert classified[7].tier is Stress.AVOID
    assert "owner" not in classified[7].rule
    assert classified[7].adjustment.adjustment_id == "way-7"


# --- Half steps beneath an owner's row ----------------------------------------------

PUBLIC_ROW = {
    "adjustment_id": "a-half",
    "category": "other",
    "visibility": "public",
    "annotation_status": "approved",
    "display": "map",
    "public_note": "Alley or service road, so 1.5",
}


def _owner_row(tier: int, half: bool = False) -> Override:
    return Override("stress", 1, {**PUBLIC_ROW, "tier": tier, **({"half": True} if half else {})})


def test_a_row_at_the_half_step_the_way_already_had_is_the_same_not_a_raise() -> None:
    """The service-road step puts an alley at 1.5; a row of 1.5 on it changes nothing, so
    the road panel must not say "Before the override: LTS 1"."""
    classified = {1: StressResult(Stress.LTS1, "service road", half=True)}
    apply_stress(classified, [_owner_row(1, half=True)])
    adjustment = classified[1].adjustment
    assert adjustment.direction == "same"
    assert (int(adjustment.computed_tier), adjustment.computed_half) == (1, True)


def test_a_whole_row_below_an_agencys_half_step_is_a_lowering() -> None:
    """An owner row of 2 on a way an agency rated 2.5 lowers it, and says from what."""
    classified = {1: StressResult(Stress.LTS2, "agency rating", half=True)}
    apply_stress(classified, [_owner_row(2)])
    adjustment = classified[1].adjustment
    assert adjustment.direction == "down"
    assert adjustment.computed_step == 2.5


def test_an_owner_row_keeps_the_formulas_half_step_for_the_panel() -> None:
    """A rural expressway's formula is 4.5; an agency rated it 4 and the owner's row says
    4.5. The panel's Formula line still reads 4.5."""
    classified = {
        1: StressResult(
            Stress.LTS4,
            "agency rating",
            formula_tier=Stress.LTS4,
            formula_rule="rural expressway",
            formula_half=True,
            agency_ratings=("mdot-sha",),
        )
    }
    apply_stress(classified, [_owner_row(4, half=True)])
    assert classified[1].formula_tier is Stress.LTS4
    assert classified[1].formula_half is True


# --- Car-free corrections (the owner, 2026-09-28: "Our own correction") ------

BEACH_DRIVE_NW = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "overrides"
    / "2026-09-28-owner-beach-drive-nw.json"
)
# Typed in from the extract: Beach Drive NW ways OSM tags open to cars on
# weekdays (destination-only or closed only at weekends), in the District.
BEACH_DRIVE_NW_WAYS = {
    130676633, 90291940, 90291938, 1248259617, 137999530, 958914394,
    435217294, 1110955925, 1110955926,
}  # fmt: skip


def test_a_car_free_correction_makes_the_road_a_path() -> None:
    from routemaker.facility import Facility, facility

    way = Way(1, highway="unclassified", bicycle="designated", motor_vehicle="yes")
    assert facility(way.tags) is Facility.NONE, "the control"
    apply_access([way], [Override("access", 1, {"motor_vehicle": "no"})])
    assert way.tags["motor_vehicle"] == "no"
    assert facility(way.tags) is Facility.PATH
    assert way.tags["bicycle"] == "designated", "who may ride is unchanged"


def test_a_car_free_correction_beats_osms_truck_and_car_tags() -> None:
    from routemaker.facility import Facility, facility

    way = Way(1, highway="unclassified", hgv="designated", motorcar="yes")
    apply_access([way], [Override("access", 1, {"motor_vehicle": "no"})])
    assert facility(way.tags) is Facility.PATH
    assert "taxi" not in way.tags, "only the keys the road carries"


def test_motor_vehicle_is_the_only_non_bicycle_key_an_override_may_write() -> None:
    from pipeline.overrides import ACCESS_KEYS, BICYCLE_ACCESS_KEYS

    assert "motor_vehicle" in ACCESS_KEYS
    assert "motor_vehicle" not in BICYCLE_ACCESS_KEYS, "it does not overrule the fixture"
    for key in ("motorcar", "vehicle", "hgv", "highway"):
        assert key not in ACCESS_KEYS


def test_the_beach_drive_nw_file_is_prepared_and_the_districts_only() -> None:
    import json

    from core.management.commands.load_access_overrides import parse_file

    document = json.loads(BEACH_DRIVE_NW.read_text())
    assert "Yes, load it" in document["status"]
    rows = parse_file(BEACH_DRIVE_NW.read_text(), BEACH_DRIVE_NW.name)
    assert {r["osm_way_id"] for r in rows} == BEACH_DRIVE_NW_WAYS
    for row in rows:
        assert row["value"] == {"motor_vehicle": "no"}
        assert "Beach Drive Northwest" in row["evidence"]
        assert "closed to car traffic permanantly" in row["reason"]
        assert "Our own correction (Recommended)" in row["reason"]


class TestACarFreeRoadIsTier1:
    """Correctness review, 2026-09-28: Beach Drive NW, corrected car-free,
    stayed LTS 3 in the segment table and under the stress penalty. A road
    closed to motor traffic for good is tier 1 on every graph, as a weekend
    closure is on the weekend graph."""

    def test_the_corrected_road_is_tier_1(self) -> None:
        from pipeline.run import car_free_tier_1

        way = Way(1, highway="unclassified", bicycle="designated", motor_vehicle="yes")
        stress = {
            1: StressResult(
                Stress.LTS3,
                "mixed traffic, 30 mph",
                ("maxspeed",),
                "ddot",
                oneway=False,
                graph_oneway=True,
                default_speed_mph=25.0,
            )
        }
        assert car_free_tier_1(way, stress) is False, "open to cars: untouched"
        apply_access([way], [Override("access", 1, {"motor_vehicle": "no"})])
        assert car_free_tier_1(way, stress) is True
        assert stress[1].tier is Stress.LTS1
        # The road is the same road: both readings of its direction travel.
        assert (stress[1].oneway, stress[1].graph_oneway) == (False, True)
        assert stress[1].default_speed_mph == 25.0
        assert stress[1].rule.startswith("closed to motor traffic")
        assert (stress[1].assumed, stress[1].volume_source) == (("maxspeed",), "ddot")

    def test_a_tier_1_from_the_motor_restriction_cap_still_takes_this_reason(self) -> None:
        # 444's cap rates a `motor_vehicle=no` road LTS 1 itself; the car-free rule
        # still states why (and counts it), and leaves a tier 1 of its own alone.
        from pipeline.run import car_free_tier_1
        from routemaker.stress import MOTOR_RESTRICTED_RULE

        way = Way(1, highway="residential", motor_vehicle="no")
        capped = f"{MOTOR_RESTRICTED_RULE} (motor_vehicle=no), LTS 1 at most"
        stress = {1: StressResult(Stress.LTS1, capped)}
        assert car_free_tier_1(way, stress) is True
        assert stress[1].tier is Stress.LTS1
        assert stress[1].rule.startswith("closed to motor traffic")
        assert capped in stress[1].rule
        assert car_free_tier_1(way, stress) is False, "already this rule's"
        quiet = {1: StressResult(Stress.LTS1, "mixed traffic, 20 mph")}
        assert car_free_tier_1(way, quiet) is False

    def test_a_curated_tier_wins(self) -> None:
        from pipeline.run import car_free_tier_1

        way = Way(1, highway="unclassified", motor_vehicle="no")
        stress = {1: StressResult(Stress.LTS4, "x")}
        apply_stress(stress, [Override("stress", 1, {"tier": 4})])
        assert car_free_tier_1(way, stress) is False
        assert stress[1].tier is Stress.LTS4

    @pytest.mark.parametrize(
        "tags",
        [
            {"highway": "cycleway", "motor_vehicle": "no"},
            {"highway": "unclassified", "motor_vehicle": "no", "bicycle": "no"},
            {"highway": "motorway", "motor_vehicle": "no"},
        ],
        ids=["trail-class", "closed-to-bicycles", "motor-only"],
    )
    def test_not_where_it_is_no_road_closed_to_cars(self, tags) -> None:
        from pipeline.run import car_free_tier_1

        stress = {1: StressResult(Stress.LTS3, "x")}
        assert car_free_tier_1(Way(1, **tags), stress) is False
        assert stress[1].tier is Stress.LTS3


# --- New York Avenue NE (the owner, 2026-09-29, OWNER-DECISIONS 96) -------------

NY_AVE_NE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "overrides"
    / "2026-09-29-owner-ny-ave-ne.json"
)
# Every way named New York Avenue Northeast east of the Florida Avenue NE
# junction in the 2026-09-24 District extract, to the District line.
NY_AVE_NE_WAYS = {
    6062880, 50710311, 50710313, 50710314, 50710315, 50712448, 50712452, 50712455, 50712457,
    50712476, 50712477, 50712478, 50712479, 50712484, 50712485, 50712486, 50713040, 50713041,
    131446920, 164125733, 164125736, 367202615, 397295665, 397295666, 435273174, 468424387,
    468424390, 468424410, 468424413, 468424419, 468424432, 468428553, 468428566, 468428569,
    468441495, 468441498, 469090502, 469090503, 507284301, 507284302, 509327300, 581574255,
    589905587, 695997792, 870817865, 870817866, 871089760, 871089761, 939985258, 939985259,
    977620504, 1019882424, 1021865585, 1062845318, 1121987019, 1183327491, 1273812290,
    1317523593, 1317523594, 1445810670, 1445810671, 1445810672, 1445810673, 1503484324,
    1503484325, 1503484326, 1503484329, 1503623208, 1503623210, 1503623215, 1507377459,
}  # fmt: skip


def test_the_ny_ave_ne_file_is_tier_5_hidden_and_has_no_public_note() -> None:
    import json

    from core.management.commands.load_access_overrides import parse_file

    document = json.loads(NY_AVE_NE.read_text())
    quote = "I'd put all of NY Avenue NE that's north of florida avenue as AVOID."
    assert quote in document["annotations"]
    rows = parse_file(NY_AVE_NE.read_text(), NY_AVE_NE.name)
    assert {r["osm_way_id"] for r in rows} == NY_AVE_NE_WAYS
    assert len(rows) == 71
    for row in rows:
        assert row["kind"] == "stress"
        assert row["value"] == {
            "tier": 5,
            "adjustment_id": "new-york-ave-ne-florida-to-dc-line",
            "category": "speed",
            "visibility": "hidden",
            "annotation_status": "approved",
            "display": "route_only",
        }
        assert quote in row["reason"]
        assert "New York Avenue Northeast" in row["evidence"]


def test_the_montana_ave_ne_file_is_approved_at_tier_3() -> None:
    """Prepared, not loaded: the owner, 2026-09-29 (OWNER-DECISIONS 97), "However,
    montana avenue between bladensburg and NY ave is actually the better route to
    take"; asked, the owner confirmed "Yes, set it to LTS 3 (Recommended)"."""
    import json

    from core.management.commands.load_access_overrides import parse_file

    path = NY_AVE_NE.with_name("2026-09-29-owner-montana-ave-ne.json")
    document = json.loads(path.read_text())
    assert "status" not in document
    assert "Yes, set it to LTS 3 (Recommended)" in document["annotations"]
    rows = parse_file(path.read_text(), path.name)
    assert len(rows) == 12
    for row in rows:
        assert row["value"]["tier"] == 3
        assert row["value"]["category"] == "better_among_alternatives"
        assert row["value"]["annotation_status"] == "approved"
        assert "public_note" not in row["value"]


def test_the_veirs_mill_north_sidewalks_are_closed_and_the_designation_retired() -> None:
    """The owner, 2026-10-05 (OWNER-DECISIONS 433): "Drop the north side, it's a cliff.
    Does not appear to exist." The 2026-09-30 rows (114, 115: "Local override
    (Recommended)") made the north-side sidewalks a sidepath; the reported path is on
    the south side and not in OSM. So the rows are retired on load and the two ways
    closed to bicycles (err closed, 330)."""
    import json

    from core.management.commands.load_access_overrides import parse_file, parse_retired
    from routemaker.facility import Facility, facility

    path = BEACH_DRIVE_NW.with_name("2026-09-30-owner-veirs-mill-sidepath.json")
    text = path.read_text()
    document = json.loads(text)
    assert "Local override (Recommended)" in document["status"] and "433" in document["status"]
    rows = parse_file(text, path.name)
    assert {r["osm_way_id"] for r in rows} == {468762518, 791422825}
    for row in rows:
        assert row["kind"] == "access" and row["value"] == {"bicycle": "no"}
        assert "OWNER-DECISIONS 433" in row["reason"] and "cliff" in row["reason"]
    retired = parse_retired(text, path.name)
    assert {(r["osm_way_id"], json.dumps(r["value"])) for r in retired} == {
        (468762518, '{"bicycle": "designated"}'),
        (791422825, '{"bicycle": "designated"}'),
    }
    # As the rebuild reads the way once the row is applied: no sidepath, closed.
    way = Way(468762518, highway="footway", footway="sidewalk", surface="concrete")
    apply_access([way], [Override("access", 468762518, {"bicycle": "no"})])
    assert facility(way.tags) is not Facility.PROTECTED
    assert way.tags["bicycle"] == "no"


def test_a_bus_road_is_not_made_car_free_tier_1() -> None:
    """FOLLOWUP-BUS-ROADS: `motor_vehicle=no` + `bus=yes` (Exchange Ave and Fayette
    St in Baltimore, Neabsco Stream Dr) carries buses, so the car-free rule leaves
    the classifier's tier alone; the same road without buses is still its case."""
    from pipeline.run import car_free_tier_1

    for buses in ({"bus": "yes"}, {"psv": "designated"}):
        way = Way(1, highway="tertiary", motor_vehicle="no", **buses)
        stress = {1: StressResult(Stress.LTS3, "mixed traffic, 30 mph")}
        assert car_free_tier_1(way, stress) is False, buses
        assert stress[1].tier is Stress.LTS3
    way = Way(1, highway="tertiary", motor_vehicle="no", bus="no")
    stress = {1: StressResult(Stress.LTS3, "mixed traffic, 30 mph")}
    assert car_free_tier_1(way, stress) is True
    assert stress[1].tier is Stress.LTS1


# --- Surface penalties (v0.7.0): a routing price, not a level ---------------------------


def test_a_surface_row_asks_the_graph_for_its_class_and_a_null_one_for_nothing() -> None:
    from pipeline.overrides import apply_surface

    ways = {1: Way(1, highway="residential"), 2: Way(2, highway="residential")}
    rows = [
        Override("surface", 1, {"surface": "rough"}),
        Override("surface", 2, {"surface": None}),
        Override("surface", 9, {"surface": "sand"}),
        Override("stress", 1, {"tier": 3}),
    ]
    assert apply_surface(ways, rows) == ({1: "paved_rough"}, [9])


@pytest.mark.parametrize("value", [{"surface": "asphalt"}, {"surface": "rough", "x": 1}, "rough"])
def test_a_surface_row_with_a_value_it_may_not_have_is_refused(value) -> None:
    from pipeline.overrides import OverrideRefused, apply_surface

    with pytest.raises(OverrideRefused, match="way 1"):
        apply_surface({1: Way(1, highway="residential")}, [Override("surface", 1, value)])


def test_every_surface_penalty_names_a_class_the_remap_knows() -> None:
    """lua/routemaker_remap.lua SURFACE_ORDER: a class it does not know is read as no change."""
    import re

    from pipeline.overrides import SURFACE_PENALTIES

    lua = (Path(__file__).resolve().parents[1] / "lua" / "routemaker_remap.lua").read_text()
    order = re.search(r"M\.SURFACE_ORDER = \{(.*?)\}", lua, re.S).group(1)
    known = set(re.findall(r"([a-z_]+) = \d", order))
    assert {cls for cls, _ in SURFACE_PENALTIES.values()} <= known


@pytest.mark.django_db
@pytest.mark.parametrize("writers", [1, 2])
def test_the_variant_extract_writes_are_timed_in_the_rebuild(tmp_path, monkeypatch, writers):
    """INJECT_TAGS's writes are one `run.write_variant_extracts` step in the stage
    timings (#1587) whatever the number of writers: with more than one each write runs
    in a spawned process, where no recorder is active, so the step is the parent's."""
    from pipeline import stage_timing
    from pipeline.extract import read_ways
    from pipeline.rebuild import Stage
    from pipeline.run import RebuildContext, ReferenceData, build_handlers
    from pipeline.variants import Variant

    source_pbf = tmp_path / "source.osm.pbf"
    _write_access_extract(source_pbf)
    reference_dir = write_reference_data(tmp_path)
    context = RebuildContext(
        source_pbf=source_pbf,
        work_dir=tmp_path / "work",
        reference_dir=reference_dir,
        tiles_dir=tmp_path / "tiles",
    )
    context.ways = read_ways(source_pbf)
    context.ways_by_id = {way.osm_id: way for way in context.ways}
    context.reference = ReferenceData.load(reference_dir, context.ways)
    monkeypatch.setattr(settings, "REBUILD_EXTRACT_WRITERS", writers)
    handlers = build_handlers(context, load_overrides=lambda: [])
    handlers[Stage.APPLY_OVERRIDES]()

    recorder = stage_timing.Recorder(None)
    with recorder.active(), recorder.stage("inject_tags"):
        handlers[Stage.INJECT_TAGS]()
    steps = recorder.run["stages"][0]["steps"]
    assert steps["run.write_variant_extracts"]["calls"] == 1
    assert steps["run.write_variant_extracts"]["wall_s"] > 0
    # In this process (one writer) each write is also its own nested step.
    nested = steps.get("run.write_variant_extracts > extract.write_extract", {}).get("calls")
    assert nested == (len(Variant) if writers == 1 else None)
    for variant in Variant:
        assert context.variant_pbf(variant).stat().st_size > 0


def test_a_row_carries_a_shared_paths_walker_load_and_keeps_its_tier() -> None:
    """The rater brief's "Walkers on shared paths are not stress" (the owner, 2026-12-13): a
    walker load rides on the row's adjustment, for the segment table, and never moves the tier."""
    from pipeline import writers
    from pipeline.overrides import stress_value_problem

    value = {**PUBLIC_ROW, "tier": 1, "walkers": "crowded"}
    assert stress_value_problem(value) is None
    classified = {1: StressResult(Stress.LTS1, "path")}
    apply_stress(classified, [Override("stress", 1, value)])
    assert classified[1].tier is Stress.LTS1
    assert classified[1].adjustment.walkers == "crowded"
    assert writers._walkers(classified[1]) == "crowded"
    plain = {1: StressResult(Stress.LTS1, "path")}
    apply_stress(plain, [_owner_row(1)])
    assert writers._walkers(plain[1]) is None
    assert writers._walkers(StressResult(Stress.LTS1, "path")) is None


@pytest.mark.parametrize("bad", ["many", "", None, 3])
def test_a_walker_load_is_few_steady_or_crowded(bad) -> None:
    from pipeline.overrides import stress_value_problem

    for load in ("few", "steady", "crowded"):
        assert stress_value_problem({**PUBLIC_ROW, "tier": 1, "walkers": load}) is None
    assert "walkers" in stress_value_problem({**PUBLIC_ROW, "tier": 1, "walkers": bad})


def test_a_walkers_only_floor_row_keeps_the_ways_own_level_and_adds_its_walkers() -> None:
    """Walkers are not stress (the owner, 2026-12-13): a floor of 1 with `walkers` leaves the
    way's own level and rule (a side path beside a busy road at 2) and records the load."""
    from pipeline import writers

    value = {**PUBLIC_ROW, "tier": 1, "at_least": True, "walkers": "steady"}
    side_path = StressResult(Stress.LTS2, "side path beside a busy road")
    classified = {1: side_path}
    applied, missing = apply_stress(classified, [Override("stress", 1, value)])
    assert (applied, missing) == (0, [])
    assert classified[1].tier is Stress.LTS2
    assert classified[1].rule == "side path beside a busy road"
    assert classified[1].adjustment is None
    assert writers._walkers(classified[1]) == "steady"


def test_a_floor_row_that_raises_keeps_its_walkers_and_a_later_row_keeps_an_earlier_load() -> None:
    from pipeline import writers

    raising = {**PUBLIC_ROW, "tier": 3, "at_least": True, "walkers": "crowded"}
    classified = {1: StressResult(Stress.LTS1, "path")}
    apply_stress(classified, [Override("stress", 1, raising)])
    assert classified[1].tier is Stress.LTS3
    assert writers._walkers(classified[1]) == "crowded"

    walkers_only = {**PUBLIC_ROW, "tier": 1, "at_least": True, "walkers": "few"}
    later = {**PUBLIC_ROW, "tier": 2}
    classified = {1: StressResult(Stress.LTS1, "path")}
    apply_stress(classified, [Override("stress", 1, walkers_only), Override("stress", 1, later)])
    assert classified[1].tier is Stress.LTS2
    assert writers._walkers(classified[1]) == "few"
