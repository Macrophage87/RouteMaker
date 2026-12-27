"""Facts changed since rated, checked each night against the live map (core.rated_facts_live;
the owner, 2026-12-10, on K St NE: "If that data was fixed a month ago, why is it taking a month
to notice?" and "Yes, build that data fix in")."""

from __future__ import annotations

import pytest
from django.db import connection
from test_stress_edits import make_segment

from core import rated_facts_live as live_check
from core import rerate_agent, stress_review
from core.models import Override, ReviewItem, ReviewQueueState

db = pytest.mark.django_db(transaction=True)

K_ST, EDITED, TRAIL = 8101, 8103, 8105
ADJUSTMENT = "rerate-dc-r00520-2"
# K St NE (6th to 8th) as the 2026-11-13 re-rate was given it: two lanes each way, no lane.
STALE = {
    "highway": "secondary",
    "urban": True,
    "speed_mph": 20,
    "speed_source": "agency",
    "lanes_each_way": 2,
    "oneway": False,
    "count_band": [9000, 12974],
    "facility": "none",
}
QUEUE = ReviewItem.Queue.FACTS_CHANGED


def pin(way: int, adjustment: str = ADJUSTMENT) -> None:
    Override.objects.create(
        kind=Override.Kind.STRESS,
        osm_way_id=way,
        value={"tier": 3, "half": True, "adjustment_id": adjustment, "category": "other"},
        reason="re-rate",
        evidence="Secondary, 2 lanes, 20 mph: wider and busier.",
        approved=True,
    )


@pytest.fixture
def stored(monkeypatch):
    """The rater runs' facts files, by adjustment id (`fixtures/rated-facts/`)."""
    found: dict[str, dict] = {}
    monkeypatch.setattr(live_check, "_sidecars", lambda: found)
    return found


@pytest.fixture
def k_street(segment_schemas, stored):
    """The live map as the 2026-11-30 build left K St NE: one lane each way and a painted lane."""
    schema, _ = segment_schemas
    make_segment(
        schema,
        K_ST,
        3,
        road_speed_mph=20,
        road_lanes=1,
        volume_aadt=12974,
        facility="lane",
        stress_adjustment_id=ADJUSTMENT,
    )
    stored[ADJUSTMENT] = dict(STALE)
    pin(K_ST)
    return schema


@db
def test_a_road_rated_on_facts_since_corrected_is_listed_for_the_rerate_agent(k_street) -> None:
    line = live_check.check(k_street)
    item = ReviewItem.objects.get(queue=QUEUE, osm_way_id=K_ST)
    assert item.reason == (
        "Facts changed since rated: lanes each way 2 -> 1; bike facility none -> lane"
    )
    assert item.details["report"] == live_check.REPORT and item.kind == "secondary"
    assert "1 with facts changed" in line
    # The re-rate agent reads it that night, with what changed.
    roads = rerate_agent.changed_roads(k_street)
    assert [r.way for r in roads] == [K_ST]
    assert roads[0].changed == "lanes each way 2 -> 1; bike facility none -> lane"


@db
def test_only_while_the_row_rated_on_those_facts_is_the_one_applied(k_street, stored) -> None:
    make_segment(
        k_street, EDITED, 3, road_lanes=1, facility="lane", stress_adjustment_id="panel-edit-1"
    )
    stored["old"] = dict(STALE)
    pin(EDITED, adjustment="panel-edit-1")  # re-rated since, in the road panel: no facts stored
    live_check.check(k_street)
    assert set(ReviewItem.objects.filter(queue=QUEUE).values_list("osm_way_id", flat=True)) == {
        K_ST
    }


@db
def test_the_rebuilds_own_listing_stands_and_is_not_listed_twice(k_street) -> None:
    ReviewItem.objects.create(
        queue=QUEUE,
        osm_way_id=K_ST,
        reason="Facts changed since rated: lanes 4 -> 3",
        details={"report": "rated-facts-changed.csv"},
    )
    live_check.check(k_street)
    items = ReviewItem.objects.filter(queue=QUEUE, osm_way_id=K_ST)
    assert [i.details["report"] for i in items] == ["rated-facts-changed.csv"]


@db
def test_each_night_replaces_the_last_nights_listings(k_street, stored) -> None:
    live_check.check(k_street)
    assert ReviewItem.objects.filter(queue=QUEUE).count() == 1
    # The row is re-rated on the facts the map holds now: nothing has moved under it.
    stored[ADJUSTMENT] = {**STALE, "lanes_each_way": 1, "facility": "lane"}
    live_check.check(k_street)
    assert not ReviewItem.objects.filter(queue=QUEUE).exists()


@db
def test_only_what_the_table_holds_is_compared(k_street, stored) -> None:
    """The class and the `lanes` tag are not in the table; a path's facility there is the
    map's, not the tags'. Neither lists a road."""
    make_segment(
        k_street, TRAIL, 1, facility="protected", is_trail_class=True, stress_adjustment_id="t"
    )
    stored["t"] = {
        **STALE,
        "highway": "footway",
        "lanes": 2,
        "lanes_each_way": None,
        "speed_mph": None,
        "count_band": None,
        "facility": "path",
    }
    pin(TRAIL, adjustment="t")
    found, checked = live_check.changed(k_street)
    assert TRAIL not in found and checked == 2
    assert found[K_ST][1] == "secondary"


@db
def test_a_row_the_live_map_does_not_apply_is_not_compared(k_street, stored) -> None:
    """A floor not in force, or a row the build could not re-match, leaves the way to the
    level the build gave it: its stored facts say nothing about that level."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {k_street}.segment SET stress_adjustment_id = NULL WHERE osm_way_id = %s",
            [K_ST],
        )
    assert live_check.changed(k_street) == ({}, 0)


@db
def test_a_queue_a_build_left_unwired_shows_the_listings(k_street) -> None:
    stress_review.write_state(QUEUE, "20261130T173941Z", note=stress_review.NO_REPORT)
    live_check.check(k_street)
    state = ReviewQueueState.objects.get(queue=QUEUE)
    assert state.note == "" and state.build_id == "20261130T173941Z"


@db
def test_the_facts_come_from_what_the_worker_has(k_street, stored, monkeypatch) -> None:
    """Without the override files: a facts file by adjustment id, an exported re-rate draft's
    facts, an own-picks evidence sentence; a hand-written row has none."""
    from core.models import RerateDraft
    from core.rerate_agent import ADJUSTMENT_PREFIX

    draft = RerateDraft.objects.create(
        key="f:1",
        source="facts_changed",
        osm_way_id=8106,
        level="2",
        status="exported",
        facts={"speed_mph": 25, "lanes_each_way": 1, "facility": "lane"},
    )
    pin(8106, adjustment=f"{ADJUSTMENT_PREFIX}2026-12-05-{draft.pk}")
    Override.objects.create(
        kind=Override.Kind.STRESS,
        osm_way_id=8107,
        approved=True,
        reason="own picks",
        value={"tier": 3, "adjustment_id": "own-picks-g1"},
        evidence="Own-picks review 2026-11-09, group G00001: secondary, urban, speed 35 posted, "
        "lanes 2, two way, 8,000-11,999, facility none; r",
    )
    pin(8108, adjustment="hand-written")
    # A draft of several ways: one way's count is not the group's, as the export leaves it out.
    group = RerateDraft.objects.create(
        key="f:2",
        source="facts_changed",
        osm_way_id=8109,
        ways=[8109, 8110],
        level="2",
        status="exported",
        facts={"speed_mph": 25, "count": 900},
    )
    pin(8109, adjustment=f"{ADJUSTMENT_PREFIX}2026-12-05-{group.pk}")
    monkeypatch.setattr(live_check, "CHUNK", 2)  # a batch at a time, nothing lost between two
    batches = list(live_check.stored())
    assert len(batches) > 1
    found = {way: rated for batch in batches for way, rated in batch.items()}
    assert sum(map(len, batches)) == len(found)  # no way in two batches
    assert found[8109].facts["speed_mph"] == 25 and "count" not in found[8109].facts
    assert found[K_ST].facts == STALE
    assert found[8106].facts["speed_mph"] == 25
    assert found[8107].facts["lanes"] == 2
    assert 8108 not in found


@db
def test_no_live_map_no_listing(segment_schemas, stored) -> None:
    assert live_check.check("nowhere") == "no live map"


@db
def test_stored_facts_that_cannot_be_compared_are_not_counted_as_checked(
    k_street, stored, monkeypatch
) -> None:
    """A row whose stored facts this check cannot read is said, not passed as checked."""
    said: list[str] = []
    monkeypatch.setattr(live_check.log, "warning", lambda msg, *a: said.append(msg % a))

    def unreadable(*_):
        raise TypeError("a stored fact of a shape the compare does not know")

    monkeypatch.setattr(live_check.rated_facts, "changes", unreadable)
    assert live_check.changed(k_street) == ({}, 0)
    assert len(said) == 1 and "could not be compared" in said[0] and str(K_ST) in said[0]


# --- A road panel or Review edit stores its facts (the 2026-12-10 hunt for bugs like K St NE's)


@db
def test_an_edit_stores_the_facts_it_was_made_on_and_is_checked_by_them(k_street) -> None:
    """An edit used to store no facts, so its road was never compared again: a lane gained
    after the edit left the edited level standing for good."""
    from test_stress_edits import make_user, spec, token

    from core import stress_edits

    stress_edits.apply(make_user(), [K_ST], spec(2), token(k_street, K_ST))
    row = Override.objects.get(osm_way_id=K_ST, superseded_by__isnull=True)
    assert row.facts == {
        "speed_mph": 20,
        "lanes_each_way": 1,
        "count_band": [12974, 12974],
        "count": 12974,
        "facility": "lane",
    }
    # Nothing has moved under the edit: not listed.
    live_check.check(k_street)
    assert not ReviewItem.objects.filter(queue=QUEUE).exists()
    # Then the painted lane goes: listed, from the edit's own facts.
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {k_street}.segment SET facility = 'none' WHERE osm_way_id = %s", [K_ST]
        )
    live_check.check(k_street)
    item = ReviewItem.objects.get(queue=QUEUE, osm_way_id=K_ST)
    assert item.reason == "Facts changed since rated: bike facility lane -> none"


@db
def test_a_ruling_in_facts_changed_stands_only_for_the_facts_it_was_made_on(k_street) -> None:
    """A level set in Review kept the road out of the re-rate agent for good; now any ruling
    stands only while the road is listed for the same inputs, as an Accept always did."""
    from core.models import ReviewRuling

    live_check.check(k_street)
    item = ReviewItem.objects.get(queue=QUEUE, osm_way_id=K_ST)
    ReviewRuling.objects.create(
        queue=QUEUE, osm_way_id=K_ST, decision="set", step=2, inputs=item.inputs
    )
    assert rerate_agent.changed_roads(k_street) == []
    assert stress_review.items_of(QUEUE).get(osm_way_id=K_ST).ruled
    # Listed again for other facts: a new question, for the agent and for Review.
    ReviewItem.objects.filter(pk=item.pk).update(inputs="moved-again")
    assert [r.way for r in rerate_agent.changed_roads(k_street)] == [K_ST]
    assert not stress_review.items_of(QUEUE).get(osm_way_id=K_ST).ruled


@db
def test_an_edits_facts_are_those_the_check_reads_after_the_change(k_street) -> None:
    """Review of #1611: read before the edit, the facts came from its highest piece; after it
    every piece has one level and the check reads the first, so a road whose pieces differ was
    listed again the next night."""
    from test_stress_edits import make_user, spec, token

    from core import stress_edits

    make_segment(k_street, EDITED, 2, ordinal=0, road_lanes=1, volume_aadt=3000, facility="none")
    make_segment(k_street, EDITED, 4, ordinal=1, road_lanes=1, volume_aadt=9000, facility="none")
    stress_edits.apply(make_user(), [EDITED], spec(3), token(k_street, EDITED))
    assert Override.objects.get(osm_way_id=EDITED).facts["count_band"] == [3000, 3000]
    live_check.check(k_street)
    assert not ReviewItem.objects.filter(queue=QUEUE, osm_way_id=EDITED).exists()


# -- the 2026-12 look at Calvert St NW: a note's facts, and a way's own count -----------------

CALVERT = 8107


def pin_noted(way: int, adjustment: str, note: str) -> None:
    Override.objects.create(
        kind=Override.Kind.STRESS,
        osm_way_id=way,
        value={"tier": 3, "adjustment_id": adjustment, "category": "other", "public_note": note},
        reason="re-rate",
        evidence=note,
        approved=True,
    )


@db
def test_a_note_that_disagrees_with_the_facts_is_listed(segment_schemas, stored) -> None:
    """The Calvert St bridge: rated on "2 lanes each way" where the map has 2 and 1."""
    schema, _ = segment_schemas
    make_segment(
        schema,
        CALVERT,
        3,
        road_lanes=2,
        road_lanes_fewer=1,
        volume_aadt=20000,
        facility="none",
        stress_adjustment_id="rerate-dc-calvert",
    )
    # No stored facts: the note alone is compared.
    pin_noted(CALVERT, "rerate-dc-calvert", "Bridge, 2 lanes each way, about 20,000 cars a day.")
    live_check.check(schema)
    item = ReviewItem.objects.get(queue=QUEUE, osm_way_id=CALVERT)
    assert item.reason == (
        "Facts changed since rated: note disagrees with facts (says 2 lanes each way, the map "
        "has 2 one way, 1 the other)"
    )
    roads = rerate_agent.changed_roads(schema)
    assert live_check.NOTE_DISAGREES in roads[0].changed
    assert "the earlier Why note disagrees with the facts" in rerate_agent.fact_risks(roads[0])


@db
def test_a_note_that_agrees_with_the_facts_is_not_listed(segment_schemas, stored) -> None:
    schema, _ = segment_schemas
    # A note-only row states no speed when rated, so the map's speed is no change (2026-12-23:
    # every such road with a speed would have been listed).
    make_segment(
        schema,
        CALVERT,
        3,
        road_speed_mph=25,
        road_lanes=1,
        volume_aadt=9000,
        stress_adjustment_id="a",
    )
    pin_noted(CALVERT, "a", "One lane each way, 25 mph, about 9,500 cars a day.")
    live_check.check(schema)
    assert not ReviewItem.objects.filter(queue=QUEUE).exists()


@db
def test_a_ways_own_count_is_compared_before_its_groups_band(segment_schemas, stored) -> None:
    """A band from a group of busy and quiet blocks hid the way's own count moving."""
    schema, _ = segment_schemas
    make_segment(schema, CALVERT, 3, road_lanes=1, volume_aadt=32676, stress_adjustment_id="g")
    stored["g"] = {**STALE, "lanes_each_way": 1, "count_band": [9000, 30000], "count": 10030}
    pin(CALVERT, adjustment="g")
    live_check.check(schema)
    item = ReviewItem.objects.get(queue=QUEUE, osm_way_id=CALVERT)
    assert "count 10,030 -> 32,676 a day" in item.reason


@db
def test_note_only_listings_are_capped_a_night_and_kept_once_listed(
    segment_schemas, stored, monkeypatch
) -> None:
    """Review of PR #1730: some 1,000 note-only mismatches against a 150-a-night agent. At most
    `NOTE_ONLY_PER_NIGHT` are added a night; those listed stay listed; a way the rebuild lists
    is not added."""
    schema, _ = segment_schemas
    monkeypatch.setattr(live_check, "NOTE_ONLY_PER_NIGHT", 2)
    monkeypatch.setattr(live_check, "CHUNK", 1)  # listed over several batches too
    ways = [8201, 8202, 8203, 8204]
    for way in ways:
        make_segment(schema, way, 3, road_lanes=1, volume_aadt=9000, stress_adjustment_id="n")
        pin_noted(way, "n", "Bridge, 2 lanes each way.")
    # The rebuild already lists 8201.
    ReviewItem.objects.create(
        queue=QUEUE,
        osm_way_id=8201,
        build_id="b1",
        reason="r",
        details={"report": "b1.md"},
        inputs="i",
    )
    line = live_check.check(schema)
    listed = set(
        ReviewItem.objects.filter(queue=QUEUE, details__report=live_check.REPORT).values_list(
            "osm_way_id", flat=True
        )
    )
    assert listed == {8202, 8203}
    assert "1 held for the note-only cap of 2 a night" in line
    live_check.check(schema)
    listed = set(
        ReviewItem.objects.filter(queue=QUEUE, details__report=live_check.REPORT).values_list(
            "osm_way_id", flat=True
        )
    )
    assert listed == {8202, 8203, 8204}


@db
def test_another_re_rates_row_is_never_read_as_a_draft_s(segment_schemas, stored) -> None:
    """The beta, 2026-12-27: the 2026-12-24 re-rate's `rerate-facts-changed-20261224-<n>` was
    taken for the agent's draft n, so 11th St NW was compared with another road's facts."""
    from core.models import RerateDraft

    schema, _ = segment_schemas
    draft = RerateDraft.objects.create(
        key="f:1:x",
        source="facts_changed",
        osm_way_id=1,
        ways=[1],
        level="3",
        status="applied",
        facts={"speed_mph": 30, "count_band": [7861, 7861], "count": 7861},
    )
    adjustment = f"rerate-facts-changed-20261224-{draft.pk}"
    make_segment(
        schema,
        CALVERT,
        3,
        road_speed_mph=25,
        road_lanes=1,
        volume_aadt=4071,
        facility="none",
        stress_adjustment_id=adjustment,
    )
    pin_noted(CALVERT, adjustment, "One lane each way at 25 mph with about 4,100 cars a day.")
    live_check.check(schema)
    assert not ReviewItem.objects.filter(queue=QUEUE).exists()
    # Its own facts, from the facts files, are what it is compared with.
    stored[adjustment] = {"speed_mph": 25, "count_band": [2000, 2000]}
    live_check.check(schema)
    assert "count 2,000-2,000 a day -> 4,071 a day" in ReviewItem.objects.get().reason


def test_the_image_has_the_facts_of_every_group_that_states_them() -> None:
    """The server has the facts files only, not the override files (docker/api.Dockerfile)."""
    from scripts.analysis import group_facts

    assert group_facts.OUT.read_text() == group_facts.body(), (
        "run python scripts/analysis/group_facts.py"
    )
    facts = live_check._sidecars()["rerate-facts-changed-20261224-368"]
    assert facts["speed_mph"] == 25 and facts["count_band"] == [4071, 4071]


@db
def test_the_roads_likeliest_to_change_are_asked_about_first(segment_schemas) -> None:
    """The owner, 2026-12-27: "we should make a mechanism for triaging these roads"."""
    listed = {
        1: ("count now 9,000 a day (none when rated)", 4.0, 900),
        2: (f"{live_check.NOTE_DISAGREES} (says 2 lanes, the map has 3 in this direction)", 1, 900),
        3: ("count now 1,800 a day (none when rated)", 1.0, 400),
        4: ("speed 30 -> 40 mph; count 2,000 -> 9,000 a day", 2.0, 5000),
        5: ("speed 30 -> 35 mph", 4.5, 90000),
    }
    for way, (reason, step, length) in listed.items():
        ReviewItem.objects.create(
            queue=QUEUE,
            osm_way_id=way,
            new_step=step,
            length_m=length,
            score=length,
            inputs="x",
            reason=f"Facts changed since rated: {reason}",
        )
    roads = rerate_agent.changed_roads(segment_schemas[0])
    assert [r.way for r in roads] == [4, 3, 5, 2, 1]


@pytest.mark.parametrize(
    ("changed", "what"),
    [
        ("count now 1,100 a day (none when rated)", {"count new"}),
        ("count 5,900-7,800 a day -> 12,000 a day", {"count moved"}),
        ("speed now read: 30 mph (none when rated)", {"speed new"}),
        ("speed 50 mph when rated, none read now", {"speed lost"}),
        ("speed 30 -> 25 mph; count 60 -> 5,372 a day", {"speed moved", "count moved"}),
        ("lanes each way unmapped -> 2; class primary -> trunk", {"lanes unmapped", "class"}),
        ("lanes each way 1 -> 3; bike facility lane -> none", {"lanes moved", "facility"}),
        (
            "lanes each way 1 -> 3; note disagrees with facts (says 1 lane; says 900 a day)",
            {"lanes moved", "note"},
        ),
    ],
)
def test_what_changed_is_read_from_the_queues_words(changed, what) -> None:
    from core import rerate_triage

    assert rerate_triage.kinds(changed) == what
