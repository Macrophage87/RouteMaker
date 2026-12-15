"""The re-rate agent on the worker (v0.34.0, core.rerate_agent): pinned roads whose facts
changed, and survey spots riders answered, rated again by Claude and kept as drafts; the agreed
ones written as an override file. Claude and OpenStreetMap are stand-ins: nothing leaves the
test."""

from __future__ import annotations

import io
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.utils import timezone
from test_stress_edits import make_segment

from core import rerate_agent as agent
from core import survey_spots
from core.management.commands.load_access_overrides import parse_file, parse_retired
from core.models import (
    BikeshareFeedCache,
    Override,
    RerateDraft,
    ReviewItem,
    ReviewRuling,
    SurveyAnswer,
)

db = pytest.mark.django_db(transaction=True)

WAY = 7001
SETTLED = "2026-10-01T12:00:00Z"
NOW = timezone.make_aware(timezone.datetime(2026, 12, 2, 8, 0))  # a Wednesday
PINNED = {
    "tier": 2,
    "adjustment_id": "rerate-md-r00001-0",
    "category": "other",
    "visibility": "public",
    "annotation_status": "approved",
    "display": "map",
    "public_note": "Residential street, posted 25 mph, one lane each way, about 900 cars a day.",
}


class Claude:
    """Answers in turn: the rater's, then the skeptic's, and so on; an Exception is raised."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.asked: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.asked.append(kw)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        usage = SimpleNamespace(
            input_tokens=1000,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=5000,
            output_tokens=800,
        )
        text = SimpleNamespace(type="text", text=json.dumps(answer))
        return SimpleNamespace(stop_reason="end_turn", content=[text], usage=usage)


RATED = {"level": "3", "confidence": "medium", "why": "Now posted 35 mph with 4,200 cars a day."}
AGREE = {"agree": True, "level": "3", "why": "The count and speed fit 3."}


def osm(stamp=SETTLED):
    def get_json(url):
        assert url == agent.OSM_WAY.format(WAY)
        return {"elements": [{"timestamp": stamp}]}

    return get_json


@pytest.fixture
def changed(segment_schemas):
    schema, _ = segment_schemas
    make_segment(
        schema,
        WAY,
        3,
        road_speed_mph=35,
        road_lanes=1,
        volume_aadt=4200,
        volume_source="MDOT",
        facility="none",
    )
    Override.objects.create(
        kind=Override.Kind.STRESS,
        osm_way_id=WAY,
        value=PINNED,
        reason="re-rate",
        evidence=PINNED["public_note"],
        approved=True,
    )
    ReviewItem.objects.create(
        queue=ReviewItem.Queue.FACTS_CHANGED,
        build_id="b1",
        osm_way_id=WAY,
        name="Oak Street",
        new_step=2.0,
        inputs="abc",
        reason="Facts changed since rated: speed 25 -> 35 mph",
    )
    return schema


@db
def test_off_without_credentials(monkeypatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_FEDERATION_RULE_ID"):
        monkeypatch.delenv(name, raising=False)
    assert agent.run() == "off: the worker has no Claude credentials"


@db
def test_a_changed_road_is_rated_again_and_kept_as_an_agreed_draft(changed) -> None:
    claude = Claude(RATED, AGREE)
    line = agent.run(client=claude, get_json=osm(), now=NOW)
    draft = RerateDraft.objects.get()
    assert draft.status == RerateDraft.Status.AGREED
    assert (draft.osm_way_id, draft.level, draft.old_step) == (WAY, "3", 2.0)
    assert draft.old_adjustment == "rerate-md-r00001-0"
    assert draft.facts == {
        "speed_mph": 35,
        "lanes_each_way": 1,
        "count_band": [4200, 4200],
        "count": 4200,
        "facility": "none",
    }
    # The rater saw what changed, why the road had its level, and the live map's facts.
    asked = claude.asked[0]["messages"][0]["content"]
    assert "speed 25 -> 35 mph" in asked and PINNED["public_note"] in asked
    assert "<road>" in asked
    # The brief is the system prompt, cached; the skeptic reads the rater's answer.
    assert "lean brief" in claude.asked[0]["system"][0]["text"]
    assert claude.asked[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert '"level": "3"' in claude.asked[1]["messages"][0]["content"]
    assert draft.cost_usd > 0
    assert line.startswith("asked 1 of 1 roads: 1 agreed, 0 disputed")
    # Answered once: the next night asks nothing.
    assert agent.run(client=Claude(), get_json=osm(), now=NOW).startswith("asked 0 of 0")


@db
def test_the_skeptic_disagreeing_makes_a_disputed_draft(changed) -> None:
    agent.run(
        client=Claude(RATED, {"agree": False, "level": "2.5", "why": "Short and quiet."}),
        get_json=osm(),
        now=NOW,
    )
    draft = RerateDraft.objects.get()
    assert (draft.status, draft.skeptic_level) == (RerateDraft.Status.DISPUTED, "2.5")


@db
def test_a_fresh_or_unread_osm_edit_waits(changed) -> None:
    fresh = (NOW - timedelta(days=3)).isoformat()
    assert "1 waiting" in agent.run(client=Claude(), get_json=osm(fresh), now=NOW)

    def down(url):
        raise OSError("no map")

    assert "1 waiting" in agent.run(client=Claude(), get_json=down, now=NOW)
    assert not RerateDraft.objects.exists()


@db
def test_a_road_already_ruled_on_is_left_to_the_ruling(changed) -> None:
    ReviewRuling.objects.create(
        queue=ReviewItem.Queue.FACTS_CHANGED,
        build_id="b1",
        osm_way_id=WAY,
        decision="accept",
        inputs="abc",
    )
    assert agent.run(client=Claude(), get_json=osm(), now=NOW).startswith("asked 0 of 0")


@db
def test_failed_asks_are_tried_again_then_given_up(changed) -> None:
    for _ in range(agent.ASK_TRIES):
        line = agent.run(client=Claude(RuntimeError("down")), get_json=osm(), now=NOW)
        assert "1 failed" in line
    # Given up: no ask is made (the stand-in would raise IndexError on one).
    assert agent.run(client=Claude(), get_json=osm(), now=NOW).startswith("asked 0 of 1")


@db
def test_the_month_cap_holds_roads_back(changed) -> None:
    BikeshareFeedCache.objects.create(
        key=agent.KEY, payload={"month": "2026-12", "spent_usd": agent.MONTH_CAP_USD}
    )
    assert "1 held for the caps" in agent.run(client=Claude(), get_json=osm(), now=NOW)
    # A new month starts from nothing.
    later = NOW + timedelta(days=30)
    assert "1 agreed" in agent.run(client=Claude(RATED, AGREE), get_json=osm(), now=later)


@db
def test_a_survey_answer_sends_its_spot_to_the_rater(segment_schemas) -> None:
    spot = json.loads(survey_spots.SPOTS_FILE.read_text())["spots"][0]
    SurveyAnswer.objects.create(
        spot_id=spot["id"], day=NOW.date(), answers={"when": "today", "traffic": "steady"}
    )
    claude = Claude(RATED, AGREE)
    assert "1 agreed" in agent.run(client=claude, get_json=osm(), now=NOW)
    draft = RerateDraft.objects.get()
    assert draft.source == RerateDraft.Source.SURVEY
    assert draft.ways == spot["ways"]
    assert '"traffic": "steady"' in claude.asked[0]["messages"][0]["content"]
    # The same answers are not asked about again.
    assert agent.run(client=Claude(), get_json=osm(), now=NOW).startswith("asked 0 of 0")


@db
def test_the_export_is_an_override_file_the_loader_takes(changed, tmp_path) -> None:
    agent.run(client=Claude(RATED, AGREE), get_json=osm(), now=NOW)
    half = RerateDraft.objects.create(
        key="x",
        source="facts_changed",
        osm_way_id=7002,
        ways=[7002],
        level="2.5",
        why="w",
        status=RerateDraft.Status.AGREED,
    )
    RerateDraft.objects.create(
        key="y",
        source="facts_changed",
        osm_way_id=7003,
        ways=[7003],
        level="closed",
        why="w",
        status=RerateDraft.Status.AGREED,
    )
    out = io.StringIO()
    call_command("rerate_drafts", "--export", "--decided", "2026-12-03", stdout=out)
    text = out.getvalue()
    rows = parse_file(text, "export")
    assert {r["osm_way_id"]: r["value"]["tier"] for r in rows} == {WAY: 3, 7002: 2}
    assert next(r for r in rows if r["osm_way_id"] == 7002)["value"]["half"] is True
    # The row in force on the way is retired, and the facts the draft was rated from kept.
    assert [e["osm_way_id"] for e in parse_retired(text, "export")] == [WAY]
    document = json.loads(text)
    assert next(g for g in document["groups"] if g["ways"] == [WAY])["facts"]["speed_mph"] == 35
    assert f"rerate-facts-2026-12-03-{half.pk}" in text
    # Marking takes the file: only its drafts, so one agreed since stays for the next export.
    later = RerateDraft.objects.create(
        key="z",
        source="facts_changed",
        osm_way_id=7004,
        ways=[7004],
        level="2",
        why="w",
        status=RerateDraft.Status.AGREED,
    )
    # A newer agreed re-rate of a way the file holds (a later night's) is not thrown away either.
    newer = RerateDraft.objects.create(
        key="n",
        source="facts_changed",
        osm_way_id=7002,
        ways=[7002],
        level="3",
        why="w",
        status=RerateDraft.Status.AGREED,
    )
    path = tmp_path / "rerate.json"
    path.write_text(text)
    out = io.StringIO()
    call_command("rerate_drafts", "--mark", str(path), stdout=out)
    assert out.getvalue().strip() == "marked 2 of 2 drafts exported"
    again = io.StringIO()
    call_command("rerate_drafts", "--export", stdout=again)
    groups = json.loads(again.getvalue())["groups"]
    assert sorted(g["ways"] for g in groups) == [[newer.osm_way_id], [later.osm_way_id]]


@db
def test_the_week_line(changed) -> None:
    agent.run(client=Claude(RATED, AGREE), get_json=osm(), now=NOW)
    RerateDraft.objects.update(created=timezone.now())
    out = io.StringIO()
    call_command("rerate_drafts", stdout=out)
    first = out.getvalue().splitlines()[0]
    assert first.startswith("Re-rated 1 roads this week: 1 moved a level or more, 1 agreed")
    # Monday's run line carries it.
    monday = NOW + timedelta(days=5)
    assert "Re-rated" in agent.run(client=Claude(), get_json=osm(), now=monday)


def test_the_brief_is_in_the_worker_image() -> None:
    assert agent.BRIEF.is_file()
    dockerfile = (agent.BRIEF.parents[3] / "docker" / "api.Dockerfile").read_text()
    assert "docs/stress/briefs/RATER-BRIEF-LEAN.md" in dockerfile
    ignore = (agent.BRIEF.parents[3] / ".dockerignore").read_text()
    assert "!docs/stress/briefs/RATER-BRIEF-LEAN.md" in ignore


@db
def test_a_note_the_loader_would_refuse_is_held_for_a_person(changed) -> None:
    long = {**RATED, "why": "x" * 250}
    agent.run(client=Claude(long, AGREE), get_json=osm(), now=NOW)
    draft = RerateDraft.objects.get()
    assert draft.status == RerateDraft.Status.DISPUTED
    assert "[held: public_note is at most 200" in draft.skeptic_why
    out = io.StringIO()
    call_command("rerate_drafts", "--export", stdout=out)
    assert json.loads(out.getvalue())["groups"] == []


@db
def test_an_undone_ruling_or_an_old_accept_does_not_block_the_road(changed) -> None:
    ReviewRuling.objects.create(
        queue=ReviewItem.Queue.FACTS_CHANGED,
        osm_way_id=WAY,
        decision="set",
        step=2,
        undone_at=timezone.now(),
    )
    ReviewRuling.objects.create(
        queue=ReviewItem.Queue.FACTS_CHANGED, osm_way_id=WAY, decision="accept", inputs="old"
    )
    assert "1 agreed" in agent.run(client=Claude(RATED, AGREE), get_json=osm(), now=NOW)


@db
def test_an_unsettled_way_is_not_read_again_until_it_would_have_settled(changed) -> None:
    fresh = (NOW - timedelta(days=3)).isoformat()
    agent.run(client=Claude(), get_json=osm(fresh), now=NOW)

    def never(url):
        raise AssertionError("read again too soon")

    assert "1 waiting" in agent.run(client=Claude(), get_json=never, now=NOW + timedelta(days=5))
    later = NOW + timedelta(days=12)
    assert "1 agreed" in agent.run(client=Claude(RATED, AGREE), get_json=osm(fresh), now=later)


@db
def test_a_failed_survey_spot_is_asked_again(segment_schemas) -> None:
    spot = json.loads(survey_spots.SPOTS_FILE.read_text())["spots"][0]
    SurveyAnswer.objects.create(spot_id=spot["id"], day=NOW.date(), answers={"when": "today"})
    assert "1 failed" in agent.run(client=Claude(RuntimeError("down")), get_json=osm(), now=NOW)
    assert "1 agreed" in agent.run(client=Claude(RATED, AGREE), get_json=osm(), now=NOW)
    # A later answer on the same day is a new listing.
    SurveyAnswer.objects.create(spot_id=spot["id"], day=NOW.date(), answers={"when": "today"})
    assert "1 agreed" in agent.run(client=Claude(RATED, AGREE), get_json=osm(), now=NOW)
    first, second = RerateDraft.objects.order_by("created")
    first.refresh_from_db()
    assert first.status == RerateDraft.Status.SUPERSEDED
    assert second.status == RerateDraft.Status.AGREED


@db
def test_a_paths_facility_is_not_stored(segment_schemas) -> None:
    schema, _ = segment_schemas
    make_segment(schema, 7010, 1, facility="protected", is_trail_class=True)
    make_segment(schema, 7011, 2, facility="lane", road_speed_mph=25)
    assert "facility" not in agent.stored_facts(schema, 7010)
    assert agent.stored_facts(schema, 7011)["facility"] == "lane"


@db
def test_a_new_draft_supersedes_only_the_ways_it_answers(changed) -> None:
    """A survey draft on ways a..n is not wholly answered by a later draft on way a: it keeps
    b..n; a draft wholly covered by the new one is superseded."""
    common = {"source": "survey", "level": "2", "why": "w", "status": RerateDraft.Status.AGREED}
    wider = RerateDraft.objects.create(
        key="wide",
        osm_way_id=WAY,
        ways=[WAY, 7020, 7021],
        facts={"speed_mph": 99, "lanes_each_way": 9, "count_band": None},
        **common,
    )
    same = RerateDraft.objects.create(key="same", osm_way_id=WAY, ways=[WAY], **common)
    other = RerateDraft.objects.create(key="other", osm_way_id=7030, ways=[7030], **common)
    assert "1 agreed" in agent.run(client=Claude(RATED, AGREE), get_json=osm(), now=NOW)
    for draft in (wider, same, other):
        draft.refresh_from_db()
    assert (wider.status, wider.ways, wider.osm_way_id) == ("agreed", [7020, 7021], 7020)
    # Its facts were the answered way's: no longer kept for the way it now stands on.
    assert wider.facts.get("speed_mph") != 99
    assert same.status == RerateDraft.Status.SUPERSEDED
    assert (other.status, other.ways) == ("agreed", [7030])


@db
def test_the_facts_stored_are_the_piece_the_rater_was_shown(segment_schemas) -> None:
    """The rater is shown the way's highest-level piece (`stress_review._facts_of`); its facts
    are the ones stored, and the nightly live check reads the same piece."""
    from core import rated_facts_live

    schema, _ = segment_schemas
    make_segment(schema, 7040, 2, ordinal=0, road_speed_mph=25, road_lanes=1, volume_aadt=900)
    make_segment(schema, 7040, 4, ordinal=1, road_speed_mph=40, road_lanes=2, volume_aadt=9000)
    facts = agent.stored_facts(schema, 7040)
    assert (facts["speed_mph"], facts["lanes_each_way"], facts["count_band"]) == (
        40,
        2,
        [9000, 9000],
    )
    live = rated_facts_live._live_facts(schema, [7040])[7040]
    assert (live["speed_mph"], live["lanes_each_way"], live["count"]) == (40, 2, 9000)


def test_the_last_road_ends_inside_the_task_deadline() -> None:
    """A road started just before the budget runs out (two asks, each tried twice, each up to
    ASK_TIMEOUT_S) still ends before the task is killed, so its spend is saved (v0.34.0 review)."""
    from config.procrastinate import RERATE_AGENT_TIMEOUT_S

    assert agent.BUDGET_S + 2 * 2 * agent.ASK_TIMEOUT_S < RERATE_AGENT_TIMEOUT_S


def test_ways_of_unlike_counts_are_grouped_so_none_is_left_out() -> None:
    counts = {1: 10030, 2: 11000, 3: 32676, 4: None, 5: 33000}
    assert agent.count_groups(1, [1, 2, 3, 4, 5], counts) == [[1, 2], [3, 5], [4]]
    assert agent.count_groups(1, [1, 2], {1: 900, 2: 950}) == [[1, 2]]


@db
def test_a_survey_spot_s_ways_of_unlike_counts_are_rated_in_items_of_their_own(
    monkeypatch, tmp_path, caplog
) -> None:
    """Review of PR #1730: the ways `like_counts` leaves out of the spot's item are split off,
    each group keyed by its first way, and listed until each has its own draft."""
    from core import rated_facts_live, stress_review

    spots = tmp_path / "spots.json"
    spot = {"id": "s-1", "point_way": 11, "ways": [11, 12, 13], "road": "Calvert St NW"}
    spots.write_text(json.dumps({"spots": [spot]}))
    monkeypatch.setattr(survey_spots, "SPOTS_FILE", spots)
    monkeypatch.setattr(stress_review, "_table_exists", lambda schema: True)
    monkeypatch.setattr(stress_review, "_way_rows", lambda schema, where, params: [])
    counts = {11: 10030, 12: 32676, 13: 10500}
    monkeypatch.setattr(
        rated_facts_live, "facts_now", lambda schema, ways: {w: {"count": counts[w]} for w in ways}
    )
    SurveyAnswer.objects.create(spot_id="s-1", day=NOW.date(), answers={"traffic": "steady"})
    with caplog.at_level("INFO", logger=agent.__name__):
        roads = agent.survey_roads("live", NOW.date(), set())
    assert [(r.way, r.ways) for r in roads] == [(11, [11, 13]), (12, [12])]
    assert roads[1].key == f"{roads[0].key}:w12"
    assert roads[0].way_counts == {11: 10030, 13: 10500}
    assert "1 of its 3 ways split off by count" in caplog.text
    # The spot's own item rated: the split-off one is still listed, under its own key.
    again = agent.survey_roads("live", NOW.date(), {roads[0].key})
    assert [(r.key, r.ways) for r in again] == [(roads[1].key, [12])]
    assert agent.survey_roads("live", NOW.date(), {roads[0].key, roads[1].key}) == []
