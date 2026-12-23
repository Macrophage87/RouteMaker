"""`manage.py load_access_overrides`, and the owner's file of 2026-09-26 it loads.

The owner's answers of 2026-09-26 correct OSM's `bicycle=no` on twelve ways -
Key Bridge's two Virginia approaches, and the 11th Street local span's south
landing with its run onto Martin Luther King Jr Avenue SE - and the plan's one
audited path for an access correction is an approved `Override` row. These
tests hold the file to what the owner said, and the command to what the admin
path writes: the row, approved, with an audit entry for the add and for the
approval, attributed to the instance admin named by `--actor`, and nothing at
all the second time.
"""

from __future__ import annotations

import collections
import io
import json
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from core.management.commands.load_access_overrides import ACTOR_NOTE

REPO = Path(__file__).resolve().parents[1]
OWNER_FILE = REPO / "fixtures" / "overrides" / "2026-09-26-owner-bicycle-access.json"

# Typed in by hand from the owner's answers, not read from the file.
KEY_BRIDGE_VIRGINIA_APPROACHES = {50426889, 116044202}
ELEVENTH_STREET_SOUTH_LANDING = {546095996, 546096006, 546095995, 546095994}
# The rest of that landing, which the owner ruled on in a second answer the
# same day: three more 11th Street SE ways and Martin Luther King Jr Avenue SE.
ELEVENTH_STREET_LANDING_ONWARD = {546095992, 546095991, 546095993, 589551026, 371431399, 589551027}
# Chain Bridge's District approach, which must never appear in an override file
# that opens ways: Canal Road NW (397297433, 469107787, 50773201), to which the
# owner said "No", and the Clara Barton Parkway (889043769), which was not part
# of that question and stays as OSM tags it, with no owner answer recorded.
CHAIN_BRIDGE_DC_APPROACH = {397297433, 469107787, 50773201, 889043769}


def owner_rows() -> list[dict]:
    return json.loads(OWNER_FILE.read_text())["rows"]


class TestTheOwnersFile:
    def test_it_opens_exactly_the_ways_the_owner_named(self) -> None:
        ways = {row["osm_way_id"] for row in owner_rows()}
        assert ways == (
            KEY_BRIDGE_VIRGINIA_APPROACHES
            | ELEVENTH_STREET_SOUTH_LANDING
            | ELEVENTH_STREET_LANDING_ONWARD
        )
        assert not ways & CHAIN_BRIDGE_DC_APPROACH

    def test_every_row_is_a_bicycle_grant_with_the_decision_and_its_date(self) -> None:
        for row in owner_rows():
            assert row["kind"] == "access"
            assert row["value"] == {"bicycle": "yes"}
            assert "2026-09-26" in row["reason"]
            assert row["evidence"].strip()

    def test_the_owners_words_are_quoted(self) -> None:
        by_way = {row["osm_way_id"]: row["reason"] for row in owner_rows()}
        for way in KEY_BRIDGE_VIRGINIA_APPROACHES:
            assert "Bikes are legal, but there's a side path" in by_way[way]
        for way in ELEVENTH_STREET_SOUTH_LANDING:
            assert "Yes, legal for all" in by_way[way]
        for way in ELEVENTH_STREET_LANDING_ONWARD:
            assert "Legal for all. It might be discouraged as it's a very busy road" in by_way[way]

    def test_a_road_that_might_be_discouraged_is_still_opened_not_barred(self) -> None:
        """ "Legal for all. It might be discouraged": the discouragement is not
        an access decision, so those rows grant exactly what the others do."""
        values = {row["osm_way_id"]: row["value"] for row in owner_rows()}
        for way in ELEVENTH_STREET_LANDING_ONWARD:
            assert values[way] == {"bicycle": "yes"}

    def test_a_second_load_after_the_file_grew_adds_only_the_new_rows(self, admin, tmp_path):
        """The file grew from six rows to twelve on 2026-09-26. A deployment
        that loaded the first six loads the grown file and gains six rows, not
        twelve, and audits only those."""
        from core.models import AuditLogEntry, Override

        document = json.loads(OWNER_FILE.read_text())
        first = tmp_path / "first.json"
        first.write_text(json.dumps({**document, "rows": document["rows"][:6]}))
        load(str(first), "--actor", str(admin.discord_user_id), "--confirm")
        assert Override.objects.count() == 6
        load(str(OWNER_FILE), "--actor", str(admin.discord_user_id), "--confirm")
        assert Override.objects.count() == len(owner_rows()) == 12
        assert AuditLogEntry.objects.count() == 2 * 12


CAPITOL_FILE = REPO / "fixtures" / "overrides" / "2026-09-30-owner-capitol-drives.json"
# Typed in from the survey of the AOC polygon, not read from the file.
CAPITOL_CIRCLE_DRIVE = {6054909, 6054780, 6061713, 297214549, 1013992304}
CAPITOL_PEDESTRIAN_DRIVES = {903994651, 903994652, 904481923, 904481924}
# A pedestrian area on the grounds (area=yes): upstream does not route it.
CAPITOL_PLAZA = 1263873629


EAST_FILE = REPO / "fixtures" / "overrides" / "2026-09-30-owner-arterials-east-of-anacostia.json"
STRESS_FILE = REPO / "fixtures" / "overrides" / "2026-09-27-owner-stress.json"
# Typed in from the survey, not read from the file (OWNER-DECISIONS 144).
EAST_STRUCK = {
    # "11th St SE"
    546095991,
    546095992,
    546095993,
    546095994,
    546095995,
    546095996,
    546096006,
    # "Ridge Rd SE"
    6054136,
    203010872,
    203010879,
    590581494,
    590581503,
    590581523,
    661646845,
    661647036,
    695842773,
    1111067879,
    1409720439,
    1526267910,
    1526267933,
    # "River bridges": Benning Road, the Douglass Bridge, Whitney Young Memorial Bridge
    135146249,
    910656491,
    50716085,
    130714970,
}
# Already approved in the 2026-09-27 file: MLK Jr Ave SE at 4 (a different
# tier, so left out) and Pennsylvania Ave SE at 5 (left to that file).
EAST_ALREADY_CURATED = {
    371431399,
    589551026,
    589551027,
    50715834,
    696737927,
    919160290,
    936339897,
    946400435,
    1120042712,
}


# OWNER-DECISIONS 445d: Benning Road NE's carriageways across the DC 295 interchange and its
# two primary_link ramps stay Avoid (the freeway and its motorway_link ramps are barred).
INTERCHANGE_445D = {962622875, 135146257, 135146261, 135146277, 926566914, 6056218}


class TestTheArterialsEastOfTheAnacostiaFile:
    """OWNER-DECISIONS 141 (b) and 144."""

    def rows(self) -> list[dict]:
        return json.loads(EAST_FILE.read_text())["rows"]

    def test_it_parses_as_approved_hidden_rows_with_the_decided_tiers(self) -> None:
        """OWNER-DECISIONS 445, 445d, 445f: 250 stay Avoid, 90 are floored at 4, 36 at 3."""
        from core.management.commands.load_access_overrides import parse_file

        rows = parse_file(EAST_FILE.read_text(), EAST_FILE.name)
        assert len(rows) == 376
        by_tier = {5: 0, 4: 0, 3: 0}
        for row in rows:
            assert row["kind"] == "stress"
            value = row["value"]
            by_tier[value["tier"]] += 1
            assert value["visibility"] == "hidden"
            assert value["annotation_status"] == "approved"
            assert "public_note" not in value
            assert value["adjustment_id"].startswith("east-anacostia-")
            # 445a-c are floors ("at least"), applied as max(classifier, tier).
            assert value.get("at_least", False) is (value["tier"] != 5)
            if value["tier"] != 5:
                assert value["adjustment_id"].endswith(f"-lts{value['tier']}")
                assert (
                    value["category"] == "driver_behaviour"
                    or "pennsylvania" in value["adjustment_id"]
                )
        assert by_tier == {5: 250, 4: 90, 3: 36}

    def test_the_avoid_rows_are_only_the_main_carriageways_of_the_highway_like_roads(self) -> None:
        """445, 445a-c: Avoid only on the named roads, none of their side lanes; Minnesota
        Ave and Pennsylvania Ave's non-trunk way are tier 4, Nannie Helen Burroughs tier 3."""
        roads = {
            "Suitland Parkway Southeast",
            "Pennsylvania Avenue Southeast",
            "Branch Avenue Southeast",
            "Kenilworth Avenue Northeast",
            "Indian Head Highway",
            "South Capitol Street",
            "South Capitol Street Southwest",
            "South Capitol Street Southeast",
            "East Capitol Street Northeast",
            "East Capitol Street Southeast",
            "Benning Road Northeast",  # 445d: the DC 295 interchange only, and its two ramps
            None,
        }
        for row in self.rows():
            fingerprint, tier = row["fingerprint"], row["value"]["tier"]
            name = fingerprint["name"]
            if tier == 5:
                assert name in roads, name
                if name is None or name == "Benning Road Northeast":
                    assert row["osm_way_id"] in INTERCHANGE_445D
                    assert "445d" in row["reason"] and "38.8976873,-76.9499615" in row["reason"]
                if name == "Pennsylvania Avenue Southeast":
                    assert fingerprint["highway"] == "trunk"
                if name == "Branch Avenue Southeast":
                    assert fingerprint["highway"] == "trunk"
                    assert row["osm_way_id"] != 468835493  # the 1-lane slip beside 1508430121
                if name == "Kenilworth Avenue Northeast":
                    assert fingerprint["highway"] == "primary"  # its secondary lanes are side lanes
                if name == "East Capitol Street Northeast":
                    assert fingerprint["highway"] == "primary"  # the secondary lane is a side lane
            elif tier == 4:
                assert name.startswith("Minnesota Avenue") or (
                    name == "Pennsylvania Avenue Southeast" and fingerprint["highway"] == "primary"
                )
            else:
                assert name == "Nannie Helen Burroughs Avenue Northeast"
                assert "classifier tier" in row["evidence"] or "tier now" in row["evidence"]

    def test_everything_else_is_retired_by_the_value_that_was_loaded(self) -> None:
        """The 524 rows of 445 and 445f and the 5 of 432 are under `retire`, tier 5, the old value;
        no row of the file is both kept at Avoid and retired."""
        document = json.loads(EAST_FILE.read_text())
        retire = document["retire"]
        assert len(retire) == 529
        assert all(r["value"]["tier"] == 5 for r in retire)
        assert all("OWNER-DECISIONS 4" in r["reason"] for r in retire)
        ways = {r["osm_way_id"] for r in retire}
        assert len(ways) == 529
        avoid = {r["osm_way_id"] for r in document["rows"] if r["value"]["tier"] == 5}
        assert not avoid & ways
        # a floor row replaces the Avoid row on the same way, which is retired first
        assert {r["osm_way_id"] for r in document["rows"] if r["value"]["tier"] != 5} <= ways
        names = {
            r["value"]["adjustment_id"]
            for r in retire
            if r["osm_way_id"] in {r2["osm_way_id"] for r2 in document["rows"]}
        }
        assert all(
            n.startswith(
                ("east-anacostia-minnesota", "east-anacostia-pennsylvania", "east-anacostia-nannie")
            )
            for n in names
        )
        # 445d keeps the four Benning ways (bridge 135146277 among them) and adds two ramps
        assert not ways & INTERCHANGE_445D
        assert len(avoid) - 2 + 522 + 2 == 772
        # 445f: Kenilworth Avenue NE's two main-road ways are retired, not kept
        assert {203015546, 130808357} <= ways
        assert not {203015546, 130808357} & avoid
        assert {135146277, 962622875, 135146257, 135146261} <= avoid
        assert {926566914, 6056218} <= avoid

    def test_the_floors_only_raise_at_the_rebuild(self) -> None:
        """445a-c are minimums: a way the classifier rates above its floor keeps its
        tier (Nannie Helen Burroughs way 892133099 was 4), one rated below is raised."""
        from pipeline.overrides import Override, apply_stress
        from routemaker.stress import Stress, StressResult

        rows = {r["osm_way_id"]: r for r in self.rows()}
        nhb = [w for w, r in rows.items() if r["value"]["tier"] == 3]
        minnesota = [w for w, r in rows.items() if r["value"]["tier"] == 4]
        assert 892133099 in nhb and 52050893 in nhb
        overrides = [
            Override("stress", w, rows[w]["value"]) for w in (892133099, 52050893, minnesota[0])
        ]
        classified = {
            892133099: StressResult(Stress.LTS4, "classifier"),
            52050893: StressResult(Stress.LTS2, "classifier"),
            minnesota[0]: StressResult(Stress.AVOID, "classifier"),
        }
        assert apply_stress(classified, overrides) == (1, [])
        assert classified[892133099].tier is Stress.LTS4
        assert classified[892133099].rule == "classifier"
        assert classified[52050893].tier is Stress.LTS3
        assert classified[minnesota[0]].tier is Stress.AVOID, "a floor never lowers"

    def test_the_struck_and_curated_ways_are_left_out(self) -> None:
        ways = {row["osm_way_id"] for row in self.rows()}
        assert not ways & EAST_STRUCK
        assert not ways & EAST_ALREADY_CURATED
        curated = {r["osm_way_id"] for r in json.loads(STRESS_FILE.read_text())["rows"]}
        assert not ways & curated

    def test_every_row_quotes_its_decision(self) -> None:
        document = json.loads(EAST_FILE.read_text())
        assert "PROPOSED" not in json.dumps(document)
        for row in self.rows():
            if row["osm_way_id"] in INTERCHANGE_445D:
                assert "OWNER-DECISIONS 445d" in row["reason"]
                assert "38.8961758,-76.9518693" in row["reason"]
            elif row["value"]["tier"] == 5:
                assert (
                    "I d put most of the Arterials east of the Anacostia river as avoid"
                    in row["reason"]
                )
                assert '"River bridges"' in row["reason"]
                assert "OWNER-DECISIONS 445" in row["reason"]
            else:
                assert any(f"OWNER-DECISIONS 445{x}" in row["reason"] for x in "abc")
        for text in (document["status"], document["annotations"]):
            assert "445" in text
        assert "North Capitol" in document["annotations"]

    def test_it_loads_beside_the_curated_tiers_without_a_conflict(self, admin) -> None:
        from core.models import Override

        load(str(STRESS_FILE), "--actor", str(admin.discord_user_id), "--confirm")
        before = Override.objects.count()
        out = load(str(EAST_FILE), "--actor", str(admin.discord_user_id))
        assert out.count("create: way ") == 376
        assert Override.objects.count() == before


class TestTheCapitolDrivesFile:
    """OWNER-DECISIONS 130, "Yes, open them"."""

    def rows(self) -> dict[int, dict]:
        return {r["osm_way_id"]: r for r in json.loads(CAPITOL_FILE.read_text())["rows"]}

    def test_the_private_drives_are_opened_through_not_only_to_bicycles(self) -> None:
        rows = self.rows()
        assert CAPITOL_CIRCLE_DRIVE <= set(rows)
        drives = [r for r in rows.values() if "access" in r["value"]]
        assert len(drives) == 25
        for r in drives:
            # bicycle=yes alone leaves upstream's destination-only flag on.
            assert r["value"] == {"access": "permissive", "bicycle": "yes", "motor_vehicle": "no"}

    def test_the_pedestrian_drives_get_bicycle_yes_and_the_plazas_nothing(self) -> None:
        rows = self.rows()
        pedestrian = {w for w, r in rows.items() if r["value"] == {"bicycle": "yes"}}
        assert pedestrian == CAPITOL_PEDESTRIAN_DRIVES
        assert CAPITOL_PLAZA not in rows
        assert len(rows) == 29

    def test_every_row_quotes_the_owner(self) -> None:
        for r in self.rows().values():
            assert r["kind"] == "access"
            assert '"Yes, open them"' in r["reason"]
            assert "2026-09-30" in r["reason"]

    def test_a_dry_run_would_create_every_row_and_writes_nothing(self, admin) -> None:
        from core.models import AuditLogEntry, Override

        out = load(str(CAPITOL_FILE), "--actor", str(admin.discord_user_id))
        assert out.count("create: way ") == 29
        assert "dry run: nothing written" in out
        assert Override.objects.count() == AuditLogEntry.objects.count() == 0


@pytest.fixture
def admin(db):
    from core.models import User

    return User.objects.create(discord_user_id=881001, is_instance_admin=True)


def load(*args: str, stdin: str | None = None) -> str:
    out = io.StringIO()
    if stdin is not None:
        import sys

        old, sys.stdin = sys.stdin, io.StringIO(stdin)
        try:
            call_command("load_access_overrides", *args, stdout=out)
        finally:
            sys.stdin = old
    else:
        call_command("load_access_overrides", *args, stdout=out)
    return out.getvalue()


# A stress row's adjustment fields (pipeline.overrides.stress_value_problem).
ADJUSTMENT = {
    "tier": 5,
    "adjustment_id": "a-stretch",
    "category": "sightlines",
    "visibility": "public",
    "annotation_status": "proposed",
    "display": "route_only",
    "public_note": "Off-ramp traffic merges in at a blind corner.",
}

ROW = {
    "kind": "access",
    "osm_way_id": 42,
    "value": {"bicycle": "yes"},
    "reason": "r",
    "evidence": "e",
}


def write_rows(tmp_path, rows) -> str:
    path = tmp_path / "rows.json"
    path.write_text(json.dumps({"version": 1, "rows": rows}))
    return str(path)


def counts() -> tuple[int, int]:
    from core.models import AuditLogEntry, Override

    return Override.objects.count(), AuditLogEntry.objects.count()


@pytest.mark.django_db
class TestTheCommand:
    def test_a_dry_run_writes_nothing(self, admin) -> None:
        output = load(str(OWNER_FILE), "--actor", str(admin.discord_user_id))
        assert counts() == (0, 0)
        assert "dry run" in output
        assert output.count("create:") == len(owner_rows())

    def test_confirm_writes_approved_rows_audited_to_the_actor(self, admin) -> None:
        from core.models import AuditLogEntry, Override

        load(str(OWNER_FILE), "--actor", str(admin.discord_user_id), "--confirm")

        rows = list(Override.objects.order_by("osm_way_id"))
        assert {row.osm_way_id for row in rows} == {r["osm_way_id"] for r in owner_rows()}
        by_way = {r["osm_way_id"]: r for r in owner_rows()}
        for row in rows:
            source = by_way[row.osm_way_id]
            assert row.kind == "access" and row.value == {"bicycle": "yes"}
            assert row.approved and row.approved_at is not None
            assert (row.reason, row.evidence) == (source["reason"], source["evidence"])
            entries = AuditLogEntry.objects.filter(model="override", object_id=str(row.pk))
            assert sorted(entries.values_list("action", flat=True)) == ["add", "approve"]
            for entry in entries:
                assert entry.outcome == AuditLogEntry.Outcome.ALLOWED
                assert (entry.actor_id, entry.actor_user_id) == (admin.pk, admin.pk)
                # Attributed to a name typed on the command line, and every
                # entry says that is all it is.
                assert ACTOR_NOTE in entry.detail
            # A row the loader created had no proposal before it, so its
            # approval claims to have replaced nothing.
            assert "were:" not in entries.get(action="approve").detail

    def test_the_actor_note_says_the_actor_is_unproven(self) -> None:
        """What the owner's decision needs each entry to say: the actor is the
        one named by `--actor`, and nothing authenticated it."""
        assert "--actor" in ACTOR_NOTE and "not authenticated" in ACTOR_NOTE

    def test_loading_twice_is_a_no_op(self, admin) -> None:
        load(str(OWNER_FILE), "--actor", str(admin.discord_user_id), "--confirm")
        after_first = counts()
        output = load(str(OWNER_FILE), "--actor", str(admin.discord_user_id), "--confirm")
        assert counts() == after_first
        assert output.count("present:") == len(owner_rows())

    def test_the_file_can_come_from_standard_input(self, admin) -> None:
        """The api image carries `src/` and not `fixtures/`."""
        load("-", "--actor", str(admin.discord_user_id), "--confirm", stdin=OWNER_FILE.read_text())
        assert counts()[0] == len(owner_rows())

    def test_an_unapproved_matching_row_is_approved_not_duplicated(self, admin) -> None:
        from core.models import AuditLogEntry, Override

        way = owner_rows()[0]["osm_way_id"]
        proposal = Override.objects.create(
            kind="access", osm_way_id=way, value={"bicycle": "yes"}, reason="r", evidence="e"
        )
        load(str(OWNER_FILE), "--actor", str(admin.discord_user_id), "--confirm")
        proposal.refresh_from_db()
        assert proposal.approved and proposal.approved_at is not None
        assert Override.objects.filter(osm_way_id=way).count() == 1
        actions = AuditLogEntry.objects.filter(object_id=str(proposal.pk))
        assert list(actions.values_list("action", flat=True)) == ["approve"]
        # What the row now says is why it was approved - the file's decision -
        # and what the proposer wrote is kept in the approval's audit entry.
        source = owner_rows()[0]
        assert (proposal.reason, proposal.evidence) == (source["reason"], source["evidence"])
        detail = actions.get().detail
        assert json.dumps("r") in detail and json.dumps("e") in detail
        assert ACTOR_NOTE in detail

    def test_a_pending_proposal_that_disagrees_is_left_pending(self, admin, tmp_path) -> None:
        """An unapproved row on the same way with another value is somebody's
        proposal, not a decision: the file's row is created beside it, and the
        proposal is neither approved nor a reason to refuse the file."""
        from core.models import Override

        proposal = Override.objects.create(
            kind="access", osm_way_id=42, value={"bicycle": "no"}, reason="r", evidence="e"
        )
        load(write_rows(tmp_path, [ROW]), "--actor", str(admin.discord_user_id), "--confirm")
        proposal.refresh_from_db()
        assert not proposal.approved and proposal.approved_at is None
        approved = Override.objects.filter(osm_way_id=42, approved=True)
        assert [row.value for row in approved] == [{"bicycle": "yes"}]

    @pytest.mark.parametrize(
        "other",
        [
            # Another access key on the same way: compatible, not a conflict.
            {"kind": "access", "value": {"foot": "yes"}},
            # The same key with the same answer, beside another key.
            {"kind": "access", "value": {"bicycle": "yes", "foot": "no"}},
            # Not an access row at all, whatever its value says.
            {"kind": "stress", "value": {"bicycle": "no"}},
            {"kind": "stress", "value": {"bicycle": "yes"}},
        ],
    )
    def test_an_approved_row_that_does_not_answer_the_same_key_differently(
        self, admin, tmp_path, other
    ) -> None:
        """Only an approved access row writing one of the file's keys to a
        different value is a conflict. Anything else on the way is left alone
        and the file's row is created beside it."""
        from core.models import Override

        Override.objects.create(osm_way_id=42, reason="r", evidence="e", approved=True, **other)
        output = load(
            write_rows(tmp_path, [ROW]), "--actor", str(admin.discord_user_id), "--confirm"
        )
        assert "create: way 42" in output
        assert Override.objects.filter(osm_way_id=42).count() == 2
        assert Override.objects.filter(
            kind="access", osm_way_id=42, value={"bicycle": "yes"}, approved=True
        ).exists()

    def test_the_pipeline_applies_what_was_loaded(self, admin, tmp_path) -> None:
        """Through the real APPLY_OVERRIDES stage, reading the database."""
        from pipeline.rebuild import Stage
        from pipeline.run import RebuildContext, build_handlers

        class Way:
            def __init__(self, osm_id: int) -> None:
                self.osm_id = osm_id
                self.tags = {"highway": "trunk", "bicycle": "no", "foot": "no"}
                self.coordinates = ()
                self.node_ids = ()

        load(str(OWNER_FILE), "--actor", str(admin.discord_user_id), "--confirm")
        context = RebuildContext(
            source_pbf=tmp_path / "source.osm.pbf",
            work_dir=tmp_path / "work",
            reference_dir=tmp_path / "reference",
        )
        context.ways = [Way(row["osm_way_id"]) for row in owner_rows()] + [Way(397297433)]
        build_handlers(context)[Stage.APPLY_OVERRIDES]()

        tags = {way.osm_id: way.tags for way in context.ways}
        for row in owner_rows():
            assert tags[row["osm_way_id"]]["bicycle"] == "yes"
        assert tags[397297433]["bicycle"] == "no", "Chain Bridge's DC approach stays barred"
        assert context.override_report.access == len(owner_rows())


@pytest.mark.django_db
class TestWhatTheCommandRefuses:
    ROW = ROW

    def write(self, tmp_path, rows) -> str:
        return write_rows(tmp_path, rows)

    @pytest.mark.parametrize(
        "flags",
        [
            {"is_instance_admin": False},
            {"is_instance_admin": True, "is_banned": True},
            {"is_instance_admin": True, "is_deleted": True},
        ],
    )
    def test_an_actor_who_is_not_an_active_instance_admin(self, tmp_path, flags) -> None:
        from core.models import AuditLogEntry, Override, User

        user = User.objects.create(discord_user_id=881002, **flags)
        with pytest.raises(CommandError, match="not an active instance admin"):
            load(self.write(tmp_path, [self.ROW]), "--actor", "881002", "--confirm")
        assert Override.objects.count() == 0
        refusal = AuditLogEntry.objects.get()
        assert refusal.outcome == AuditLogEntry.Outcome.REFUSED
        assert refusal.actor_user_id == user.pk
        assert ACTOR_NOTE in refusal.detail

    def test_a_refused_dry_run_writes_nothing(self, tmp_path) -> None:
        """A dry run is not an attempt, so even its refusal is not audited: it
        is what an operator runs to read the plan against a live database."""
        from core.models import User

        User.objects.create(discord_user_id=881003)
        with pytest.raises(CommandError, match="not an active instance admin"):
            load(self.write(tmp_path, [self.ROW]), "--actor", "881003")
        assert counts() == (0, 0)

    def test_an_actor_nobody_is(self, tmp_path) -> None:
        with pytest.raises(CommandError, match="no account"):
            load(self.write(tmp_path, [self.ROW]), "--actor", "881999", "--confirm")
        assert counts() == (0, 0)

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"value": {"highway": "cycleway"}}, "not an access key"),
            ({"kind": "jurisdiction"}, "kind must be one of"),
            ({"kind": "stress"}, "names its adjustment"),
            ({"kind": "stress", "value": {"tier": 5}}, "names its adjustment"),
            ({"kind": "stress", "value": {**ADJUSTMENT, "tier": 6}}, "tier must be 1 to 5"),
            ({"kind": "stress", "value": {**ADJUSTMENT, "tier": 0}}, "tier must be 1 to 5"),
            ({"kind": "stress", "value": {**ADJUSTMENT, "tier": "5"}}, "tier is an integer"),
            ({"kind": "stress", "value": {**ADJUSTMENT, "tier": True}}, "tier is an integer"),
            ({"kind": "stress", "value": {**ADJUSTMENT, "bicycle": "no"}}, "has no"),
            ({"kind": "stress", "value": {**ADJUSTMENT, "category": "x"}}, "category must be"),
            ({"kind": "stress", "value": {**ADJUSTMENT, "visibility": "x"}}, "visibility must"),
            (
                {"kind": "stress", "value": {**ADJUSTMENT, "annotation_status": "x"}},
                "annotation_status must",
            ),
            ({"kind": "stress", "value": {**ADJUSTMENT, "adjustment_id": "A b"}}, "adjustment_id"),
            (
                {"kind": "stress", "value": {**ADJUSTMENT, "public_note": "Locals speed here."}},
                "never a neighbourhood or its people",
            ),
            ({"osm_way_id": 0}, "positive integer"),
            # Only the two kinds the pipeline applies (mutation review r1, L6).
            ({"kind": "tier", "value": {"tier": 5}}, "kind must be one of"),
            ({"kind": "Access"}, "kind must be one of"),
            ({"reason": " "}, "reason is required"),
            ({"evidence": " "}, "evidence is required"),
            ({"evidence": None}, "evidence is required"),
            ({"value": {"bicycle": ""}}, "non-empty string"),
            ({"value": {"bicycle": 1}}, "non-empty string"),
            ({"value": {}}, "non-empty object"),
            ({"value": ["bicycle"]}, "non-empty object"),
            ({"osm_way_id": True}, "positive integer"),
            ({"osm_way_id": "42"}, "positive integer"),
            ({"osm_way_id": -42}, "positive integer"),
        ],
    )
    def test_a_malformed_row_refuses_the_whole_file(self, admin, tmp_path, change, message):
        good = dict(self.ROW, osm_way_id=41)
        bad = {**self.ROW, **change}
        with pytest.raises(CommandError, match=message):
            load(
                self.write(tmp_path, [good, bad]),
                "--actor",
                str(admin.discord_user_id),
                "--confirm",
            )
        assert counts() == (0, 0)

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("{not json", "is not JSON"),
            (json.dumps({"version": 2, "rows": [ROW]}), "not a version 1"),
            (json.dumps([ROW]), "not a version 1"),
            (json.dumps({"version": 1, "rows": []}), "has no rows"),
            (json.dumps({"version": 1}), "has no rows"),
            (json.dumps({"version": 1, "rows": ["x"]}), "is not an object"),
        ],
        ids=["not-json", "version-2", "a-bare-list", "no-rows", "rows-absent", "row-not-object"],
    )
    def test_a_malformed_file_is_refused_before_anything_is_written(
        self, admin, tmp_path, text, message
    ) -> None:
        path = tmp_path / "rows.json"
        path.write_text(text)
        with pytest.raises(CommandError, match=message):
            load(str(path), "--actor", str(admin.discord_user_id), "--confirm")
        assert counts() == (0, 0)

    def test_a_way_named_twice(self, admin, tmp_path) -> None:
        with pytest.raises(CommandError, match="twice"):
            load(self.write(tmp_path, [self.ROW, self.ROW]), "--actor", str(admin.discord_user_id))

    def test_an_approved_row_that_disagrees(self, admin, tmp_path) -> None:
        from core.models import Override

        Override.objects.create(
            kind="access",
            osm_way_id=42,
            value={"bicycle": "no"},
            reason="r",
            evidence="e",
            approved=True,
        )
        with pytest.raises(CommandError, match="disagrees"):
            load(
                self.write(tmp_path, [self.ROW]), "--actor", str(admin.discord_user_id), "--confirm"
            )
        assert Override.objects.count() == 1


@pytest.mark.django_db
def test_a_stress_row_loads_as_an_approved_stress_override(tmp_path) -> None:
    from core.models import Override, User

    admin = User.objects.create(discord_user_id=881111, is_instance_admin=True)
    row = {
        "kind": "stress",
        "osm_way_id": 42,
        "value": ADJUSTMENT,
        "reason": "r",
        "evidence": "e",
    }
    path = tmp_path / "stress.json"
    path.write_text(
        json.dumps(
            {"version": 1, "rows": [row, {**row, "kind": "access", "value": {"bicycle": "yes"}}]}
        )
    )
    call_command(
        "load_overrides",
        str(path),
        "--actor",
        str(admin.discord_user_id),
        "--confirm",
        stdout=io.StringIO(),
    )
    stress = Override.objects.get(kind="stress")
    assert (stress.osm_way_id, stress.value, stress.approved) == (42, ADJUSTMENT, True)
    assert Override.objects.filter(kind="access", osm_way_id=42).exists(), "one way, two kinds"
    # A second run is a no-op; a different tier on the same way is a conflict.
    call_command(
        "load_overrides",
        str(path),
        "--actor",
        str(admin.discord_user_id),
        "--confirm",
        stdout=io.StringIO(),
    )
    assert Override.objects.count() == 2
    path.write_text(
        json.dumps({"version": 1, "rows": [{**row, "value": {**ADJUSTMENT, "tier": 4}}]})
    )
    with pytest.raises(CommandError, match="disagrees"):
        call_command(
            "load_overrides", str(path), "--actor", str(admin.discord_user_id), "--confirm"
        )


@pytest.mark.django_db
class TestStressAdjustments:
    """The adjustment fields of a stress row (the owner, 2026-09-27: "something
    clickable as a link to why", "perhaps hidden")."""

    @pytest.fixture
    def admin(self):
        from core.models import User

        return User.objects.create(discord_user_id=881112, is_instance_admin=True)

    def rows(self, *values: dict) -> list[dict]:
        return [
            {"kind": "stress", "osm_way_id": 100 + i, "value": v, "reason": "r", "evidence": "e"}
            for i, v in enumerate(values)
        ]

    def test_the_ways_of_one_adjustment_must_agree(self, admin, tmp_path) -> None:
        rows = self.rows(ADJUSTMENT, {**ADJUSTMENT, "public_note": "Another note."})
        with pytest.raises(CommandError, match="also row 0"):
            load(write_rows(tmp_path, rows), "--actor", str(admin.discord_user_id))
        rows = self.rows(ADJUSTMENT, {**ADJUSTMENT, "tier": 4})
        with pytest.raises(CommandError, match="also row 0"):
            load(write_rows(tmp_path, rows), "--actor", str(admin.discord_user_id))

    def test_two_adjustments_may_differ(self, admin, tmp_path) -> None:
        rows = self.rows(ADJUSTMENT, {**ADJUSTMENT, "adjustment_id": "b", "tier": 2})
        load(write_rows(tmp_path, rows), "--actor", str(admin.discord_user_id), "--confirm")
        assert counts()[0] == 2

    def test_a_down_adjustment_loads(self, admin, tmp_path) -> None:
        from core.models import Override

        down = {**ADJUSTMENT, "tier": 1, "category": "better_among_alternatives"}
        load(
            write_rows(tmp_path, self.rows(down)),
            "--actor",
            str(admin.discord_user_id),
            "--confirm",
        )
        assert Override.objects.get().value["tier"] == 1

    def test_a_hidden_adjustment_may_have_no_note(self, admin, tmp_path) -> None:
        hidden = {k: v for k, v in ADJUSTMENT.items() if k != "public_note"}
        hidden["visibility"] = "hidden"
        load(write_rows(tmp_path, self.rows(hidden)), "--actor", str(admin.discord_user_id))

    def test_new_fields_on_the_same_tier_update_the_row_in_place(self, admin, tmp_path) -> None:
        from core.models import AuditLogEntry, Override

        path = write_rows(tmp_path, self.rows(ADJUSTMENT))
        load(path, "--actor", str(admin.discord_user_id), "--confirm")
        (row,) = Override.objects.all()
        Override.objects.update(source=Override.Source.AGENT)
        approved = {**ADJUSTMENT, "annotation_status": "approved"}
        # The owner's words and the evidence for the approval are the new
        # row's, not the old one's (L3).
        path = write_rows(
            tmp_path,
            [
                {**row, "reason": "Approved as written.", "evidence": "owner, 2026-09-28"}
                for row in self.rows(approved)
            ],
        )
        assert "update: way 100" in load(path, "--actor", str(admin.discord_user_id))
        assert Override.objects.get().value == ADJUSTMENT, "a dry run writes nothing"
        load(path, "--actor", str(admin.discord_user_id), "--confirm")
        (after,) = Override.objects.all()
        assert (after.pk, after.value, after.approved) == (row.pk, approved, True)
        assert (after.reason, after.evidence) == ("Approved as written.", "owner, 2026-09-28")
        assert after.source == Override.Source.FILE, "its words are the file's now"
        change = AuditLogEntry.objects.get(action="change")
        assert '"proposed"' in change.detail and '"approved"' in change.detail
        assert "update" not in load(path, "--actor", str(admin.discord_user_id)), "then present"

    def test_a_legacy_row_is_updated_to_the_adjustment(self, admin, tmp_path) -> None:
        from core.models import Override

        Override.objects.create(
            kind="stress",
            osm_way_id=100,
            value={"tier": 5},
            reason="r",
            evidence="e",
            approved=True,
        )
        load(
            write_rows(tmp_path, self.rows(ADJUSTMENT)),
            "--actor",
            str(admin.discord_user_id),
            "--confirm",
        )
        assert Override.objects.get().value == ADJUSTMENT

    def test_a_half_step_or_floor_change_is_said_where_the_tier_is_the_same(
        self, admin, tmp_path
    ) -> None:
        from core.models import AuditLogEntry, Override

        half = {**ADJUSTMENT, "tier": 3, "half": True, "at_least": True}
        plain = {**ADJUSTMENT, "tier": 3}
        Override.objects.create(
            kind="stress", osm_way_id=100, value=half, reason="r", evidence="e", approved=True
        )
        path = write_rows(tmp_path, self.rows(plain))
        assert "level at least 3.5 -> 3" in load(path, "--actor", str(admin.discord_user_id))
        load(path, "--actor", str(admin.discord_user_id), "--confirm")
        change = AuditLogEntry.objects.get(action="change")
        assert "level at least 3.5 -> 3" in change.detail and "unchanged" not in change.detail

    def test_a_different_tier_is_still_a_conflict(self, admin, tmp_path) -> None:
        from core.models import Override

        Override.objects.create(
            kind="stress",
            osm_way_id=100,
            value={**ADJUSTMENT, "tier": 4},
            reason="r",
            evidence="e",
            approved=True,
        )
        with pytest.raises(CommandError, match="disagrees"):
            load(
                write_rows(tmp_path, self.rows(ADJUSTMENT)),
                "--actor",
                str(admin.discord_user_id),
                "--confirm",
            )
        assert Override.objects.get().value["tier"] == 4


@pytest.mark.django_db
def test_a_file_of_block_corrections_only_has_nothing_to_load(admin, tmp_path) -> None:
    """OWNER-DECISIONS 197: the Canal Road and Whitehurst Freeway file withholds two
    DC blocks' speed, which the rebuild reads from the image (`agency_blocks`). The
    loader, given every file in fixtures/overrides/, writes nothing for it."""
    path = REPO / "fixtures" / "overrides" / "2026-10-02-owner-canal-whitehurst.json"
    output = load(str(path), "--actor", str(admin.discord_user_id), "--confirm")
    assert "has no rows to load" in output
    assert counts() == (0, 0)
    # A file with neither rows nor block corrections is still refused.
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"version": 1, "rows": [], "agency_blocks": []}))
    with pytest.raises(CommandError, match="has no rows"):
        load(str(empty), "--actor", str(admin.discord_user_id))


# --- Retiring rows a later decision withdraws (OWNER-DECISIONS 432, 433) ----------

DESIGNATED = {"kind": "access", "osm_way_id": 42, "value": {"bicycle": "designated"}}


def write_file(tmp_path, rows, retire, name="retire.json") -> str:
    path = tmp_path / name
    path.write_text(json.dumps({"version": 1, "rows": rows, "retire": retire}))
    return str(path)


@pytest.mark.django_db
class TestRetire:
    def test_a_retired_row_is_deleted_audited_and_its_replacement_loaded(self, admin, tmp_path):
        """433: the north sidewalk's bicycle=designated row is withdrawn and the way
        closed in one load, which a plain file would refuse as a conflict."""
        from core.models import AuditLogEntry, Override

        actor = str(admin.discord_user_id)
        load(
            write_rows(tmp_path, [{**DESIGNATED, "reason": "r", "evidence": "e"}]),
            "--actor",
            actor,
            "--confirm",
        )
        (old,) = Override.objects.all()
        closing = {
            "kind": "access",
            "osm_way_id": 42,
            "value": {"bicycle": "no"},
            "reason": "433",
            "evidence": "e",
        }
        with pytest.raises(CommandError, match="disagrees"):
            load(write_rows(tmp_path, [closing]), "--actor", actor)
        path = write_file(tmp_path, [closing], [{**DESIGNATED, "reason": "OWNER-DECISIONS 433"}])
        dry = load(path, "--actor", actor)
        assert f"retire: way 42 {{'bicycle': 'designated'}} (override {old.pk})" in dry
        assert "create: way 42" in dry and Override.objects.count() == 1
        load(path, "--actor", actor, "--confirm")
        (new,) = Override.objects.all()
        assert new.value == {"bicycle": "no"} and new.approved and new.pk != old.pk
        deleted = AuditLogEntry.objects.get(action="delete", object_id=str(old.pk))
        assert "retired" in deleted.detail and "OWNER-DECISIONS 433" in deleted.detail
        assert ACTOR_NOTE in deleted.detail
        # Again: nothing to retire, the new row present.
        again = load(path, "--actor", actor, "--confirm")
        assert "absent: way 42" in again and "present: way 42" in again
        assert Override.objects.count() == 1

    def test_only_the_exact_value_is_retired(self, admin, tmp_path):
        from core.models import Override

        actor = str(admin.discord_user_id)
        load(
            write_rows(
                tmp_path,
                [{**DESIGNATED, "value": {"bicycle": "yes"}, "reason": "r", "evidence": "e"}],
            ),
            "--actor",
            actor,
            "--confirm",
        )
        load(
            write_file(tmp_path, [], [{**DESIGNATED, "reason": "x"}]), "--actor", actor, "--confirm"
        )
        assert [o.value for o in Override.objects.all()] == [{"bicycle": "yes"}]

    def test_a_stress_row_is_retired_and_a_retire_only_file_loads(self, admin, tmp_path):
        """433's 23 Montgomery Planning rows: retired, nothing new loaded."""
        from core.models import Override

        actor = str(admin.discord_user_id)
        value = {**ADJUSTMENT, "annotation_status": "approved"}
        stress = [
            {"kind": "stress", "osm_way_id": w, "value": value, "reason": "r", "evidence": "e"}
            for w in (7, 8)
        ]
        load(write_rows(tmp_path, stress), "--actor", actor, "--confirm")
        out = load(
            write_file(
                tmp_path, [], [{"kind": "stress", "osm_way_id": 7, "value": value, "reason": "433"}]
            ),
            "--actor",
            actor,
            "--confirm",
        )
        assert "retired 1 rows" in out
        assert [o.osm_way_id for o in Override.objects.all()] == [8]

    def test_a_way_retired_twice_in_one_file_is_refused(self, admin, tmp_path):
        from core.models import Override

        actor = str(admin.discord_user_id)
        load(
            write_rows(tmp_path, [{**DESIGNATED, "reason": "r", "evidence": "e"}]),
            "--actor",
            actor,
            "--confirm",
        )
        entry = {**DESIGNATED, "reason": "433"}
        with pytest.raises(CommandError, match="retired twice"):
            load(write_file(tmp_path, [], [entry, entry]), "--actor", actor, "--confirm")
        assert Override.objects.count() == 1, "nothing was retired"

    def test_every_matching_row_is_retired(self, admin, tmp_path):
        """Two approved rows with the same value on one way (loaded by hand, or from
        two files): the entry retires both, not only the first."""
        from core.models import Override

        for _ in range(2):
            Override.objects.create(
                kind="access",
                osm_way_id=42,
                value={"bicycle": "designated"},
                reason="r",
                evidence="e",
                approved=True,
            )
        Override.objects.create(
            kind="access", osm_way_id=43, value={"bicycle": "designated"}, reason="r", evidence="e"
        )
        out = load(
            write_file(tmp_path, [], [{**DESIGNATED, "reason": "433"}]),
            "--actor",
            str(admin.discord_user_id),
            "--confirm",
        )
        assert "retired 2 rows" in out
        assert [o.osm_way_id for o in Override.objects.all()] == [43]

    @pytest.mark.parametrize(
        "entry, problem",
        [
            ({"kind": "access", "osm_way_id": 1, "value": {"bicycle": "yes"}}, "reason"),
            (
                {"kind": "other", "osm_way_id": 1, "value": {"bicycle": "yes"}, "reason": "r"},
                "kind",
            ),
            (
                {"kind": "access", "osm_way_id": 0, "value": {"bicycle": "yes"}, "reason": "r"},
                "osm_way_id",
            ),
            ({"kind": "access", "osm_way_id": 1, "value": {}, "reason": "r"}, "value"),
        ],
    )
    def test_a_malformed_retire_entry_is_refused(self, admin, tmp_path, entry, problem):
        with pytest.raises(CommandError, match=problem):
            load(write_file(tmp_path, [], [entry]), "--actor", str(admin.discord_user_id))


def dated_file(tmp_path, name, decided, rows, retire=()) -> str:
    path = tmp_path / name
    path.write_text(
        json.dumps({"version": 1, "decided": decided, "rows": rows, "retire": list(retire)})
    )
    return str(path)


@pytest.mark.django_db
class TestFilesLoadInAnyOrder:
    """An older file loaded after the newer file that retires some of its rows: the rows
    the newer one withdrew are left alone, the rest load, and nothing newer is undone."""

    def files(self, tmp_path):
        value = {**ADJUSTMENT, "tier": 3, "annotation_status": "approved"}
        older_rows = [
            {"kind": "stress", "osm_way_id": w, "value": value, "reason": "r", "evidence": "e"}
            for w in (7, 8)
        ]
        newer_value = {**value, "tier": 4, "adjustment_id": "b-stretch"}
        newer_rows = [
            {
                "kind": "stress",
                "osm_way_id": 7,
                "value": newer_value,
                "reason": "r",
                "evidence": "e",
            }
        ]
        retire = [{"kind": "stress", "osm_way_id": 7, "value": value, "reason": "replaced"}]
        older = dated_file(tmp_path, "older.json", "2026-11-01", older_rows)
        newer = dated_file(tmp_path, "newer.json", "2026-11-04", newer_rows, retire)
        return older, newer, newer_value

    def test_the_older_file_loads_after_the_newer_one_without_undoing_it(
        self, admin, tmp_path
    ) -> None:
        from core.models import Override

        older, newer, newer_value = self.files(tmp_path)
        actor = str(admin.discord_user_id)
        load(newer, "--actor", actor, "--confirm")
        dry = load(older, "--actor", actor)
        assert "retired: way 7" in dry and "decided 2026-11-04" in dry
        assert "create: way 8" in dry
        load(older, "--actor", actor, "--confirm")
        by_way = {o.osm_way_id: o.value for o in Override.objects.filter(approved=True)}
        assert by_way[7] == newer_value and by_way[8]["tier"] == 3
        assert Override.objects.count() == 2

    def test_either_order_ends_the_same_and_a_second_run_of_both_is_a_no_op(
        self, admin, tmp_path
    ) -> None:
        from core.models import Override

        older, newer, newer_value = self.files(tmp_path)
        actor = str(admin.discord_user_id)
        load(older, "--actor", actor, "--confirm")
        load(newer, "--actor", actor, "--confirm")
        for path in (older, newer):
            out = load(path, "--actor", actor, "--confirm")
            assert "wrote 0 of" in out
        by_way = {o.osm_way_id: o.value for o in Override.objects.filter(approved=True)}
        assert by_way[7] == newer_value and Override.objects.count() == 2

    def test_reloading_the_newer_file_writes_its_retirement_once(self, admin, tmp_path) -> None:
        from core.models import AuditLogEntry

        _older, newer, _ = self.files(tmp_path)
        actor = str(admin.discord_user_id)
        load(newer, "--actor", actor, "--confirm")
        load(newer, "--actor", actor, "--confirm")
        assert AuditLogEntry.objects.filter(action="retire").count() == 1


class TestTheRetiringFiles:
    """The checked-in files that retire rows (OWNER-DECISIONS 432, 433)."""

    def test_432_retires_the_five_south_capitol_avoid_rows(self):
        from core.management.commands.load_access_overrides import parse_retired

        text = EAST_FILE.read_text()
        retired = parse_retired(text, EAST_FILE.name)
        south_capitol = {468820704, 590525532, 455234174, 468820714, 1528642818}
        assert south_capitol <= {r["osm_way_id"] for r in retired}
        five = [r for r in retired if r["osm_way_id"] in south_capitol]
        assert all(r["value"]["tier"] == 5 and "432" in r["reason"] for r in five)
        assert not {r["osm_way_id"] for r in json.loads(text)["rows"]} & south_capitol

    def test_445_retires_the_rows_loaded_before_and_loads_the_floors(self, admin, tmp_path):
        """OWNER-DECISIONS 445-445c: the 772 Avoid rows (and the five of 432) are in the
        database; loading the file retires 529 and writes 376 (445d: the four Benning ways were
        loaded and stay, the two ramps are new), no conflict."""
        from core.management.commands.load_access_overrides import parse_retired
        from core.models import Override

        actor = str(admin.discord_user_id)
        retired = parse_retired(EAST_FILE.read_text(), EAST_FILE.name)
        loaded = [{**r, "reason": "141", "evidence": "e"} for r in retired]
        kept = [
            r
            for r in json.loads(EAST_FILE.read_text())["rows"]
            if r["value"]["tier"] == 5 and r["osm_way_id"] not in (926566914, 6056218)
        ]
        # the database holds the two 445f ways too (they are in `retire`)
        loaded += [{**r, "reason": "141", "evidence": "e"} for r in kept]
        load(write_rows(tmp_path, loaded), "--actor", actor, "--confirm")
        assert Override.objects.count() == 529 + 248
        dry = load(str(EAST_FILE), "--actor", actor)
        assert dry.count("retire: way ") == 529
        assert dry.count("create: way ") == 128
        assert "disagrees" not in dry
        load(str(EAST_FILE), "--actor", actor, "--confirm")
        tiers = collections.Counter(o.value["tier"] for o in Override.objects.all())
        assert tiers == {5: 250, 4: 90, 3: 36}

    def test_433_retires_the_23_veirs_mill_moco_rows_and_keeps_the_rest(self):
        from core.management.commands.load_access_overrides import parse_file, parse_retired

        moco = REPO / "fixtures" / "overrides" / "2026-10-01-owner-moco-lts5-avoid.json"
        text = moco.read_text()
        retired = parse_retired(text, moco.name)
        veirs = [r for r in retired if r["value"]["adjustment_id"] == "moco-lts5-veirs-mill-road"]
        assert len(veirs) == 23
        rows = parse_file(text, moco.name)
        # 386 since 433, 381 since the owner rated Darnestown Road LTS 4 (2026-10-14), and none
        # since the live county layer replaced the snapshot (review 2026-10-29).
        assert rows == []
        assert len(retired) == 23 + 5 + 381
        assert all("433" in r["reason"] for r in veirs)

    def test_darnestown_road_is_the_owners_lts_4_over_the_countys_avoid(self, admin, tmp_path):
        """The owner, 2026-10-14 ("LTS 4" on the card): the five Darnestown Road ways
        Montgomery rates LTS 5 become owner-rated LTS 4. Both files retire the county's
        Avoid rows on them, so either can be loaded first."""
        from core.management.commands.load_access_overrides import parse_file, parse_retired
        from core.models import Override

        ways = {5970658, 697630700, 222928109, 92183771, 92183773}
        moco = REPO / "fixtures" / "overrides" / "2026-10-01-owner-moco-lts5-avoid.json"
        path = REPO / "fixtures" / "overrides" / "2026-10-14-owner-darnestown-road.json"
        text = path.read_text()
        rows = parse_file(text, path.name)
        assert {r["osm_way_id"] for r in rows} == ways
        assert {r["value"]["tier"] for r in rows} == {4}
        assert {r["value"]["adjustment_id"] for r in rows} == {"darnestown-road-lts4"}
        assert all("LTS 4" in r["reason"] for r in rows)
        retired = parse_retired(text, path.name)
        assert {r["osm_way_id"] for r in retired} == ways
        assert {r["value"]["adjustment_id"] for r in retired} == {"moco-lts5-darnestown-road"}
        # The county file no longer loads them and retires them the same way.
        assert not ways & {r["osm_way_id"] for r in parse_file(moco.read_text(), moco.name)}
        moco_retired = {
            r["osm_way_id"]: r["value"] for r in parse_retired(moco.read_text(), moco.name)
        }
        assert all(moco_retired[r["osm_way_id"]] == r["value"] for r in retired)

        actor = str(admin.discord_user_id)
        # The five Avoid rows as the live database holds them since 2026-10-01.
        old = [{**r, "reason": "181", "evidence": "e"} for r in retired]
        load(write_rows(tmp_path, old), "--actor", actor, "--confirm")
        dry = load(str(path), "--actor", actor)
        assert dry.count("retire: way ") == 5 and dry.count("create: way ") == 5
        assert "disagrees" not in dry
        load(str(path), "--actor", actor, "--confirm")
        assert set(Override.objects.values_list("value__tier", flat=True)) == {4}
        assert Override.objects.count() == 5
        # And the county file loaded after it adds nothing on those ways.
        assert "disagrees" not in load(str(moco), "--actor", actor)

    def test_437_reopens_the_military_ways_and_retires_saint_elizabeths_avoid_rows(
        self, admin, tmp_path
    ):
        """OWNER-DECISIONS 437.6, 437a-c, 438.2: 80 bicycle=yes rows (Pentagon Connector
        Road's 25 among them) and Jeff Todd Way's roadway at
        tier 4 (439b, 15 rows) and Saint Elizabeths Rd SE
        at tier 4, which first withdraws the two Avoid rows the east-of-the-Anacostia
        file loaded on 2026-09-30 (that file no longer carries them)."""
        from core.management.commands.load_access_overrides import parse_retired
        from core.models import Override

        path = REPO / "fixtures" / "overrides" / "2026-10-06-owner-military-reopenings.json"
        text = path.read_text()
        retired = parse_retired(text, path.name)
        assert {r["osm_way_id"] for r in retired} == {316866053, 1181165198}
        actor = str(admin.discord_user_id)
        # The two rows as the live database holds them since the 2026-09-30 load.
        old = [{**r, "reason": "141", "evidence": "e"} for r in retired]
        load(write_rows(tmp_path, old), "--actor", actor, "--confirm")
        assert Override.objects.count() == 2
        dry = load(str(path), "--actor", actor)
        assert dry.count("retire: way ") == 2 and dry.count("create: way ") == 97
        assert "disagrees" not in dry and Override.objects.count() == 2
        load(str(path), "--actor", actor, "--confirm")
        assert Override.objects.count() == 97
        tiers = set(
            Override.objects.filter(
                kind="stress", osm_way_id__in=[316866053, 1181165198]
            ).values_list("value__tier", flat=True)
        )
        assert tiers == {4}
        jeff = Override.objects.filter(kind="stress", osm_way_id__in=[232308625, 232393907])
        assert set(jeff.values_list("value__tier", flat=True)) == {4}
        # Connector Road keeps the classifier's rating (439b corrects 439a).
        assert not Override.objects.filter(kind="stress", osm_way_id=32866298).exists()


CROSSWALK_LINKS = REPO / "fixtures" / "overrides" / "2026-10-06-owner-crosswalk-links.json"
CROSSWALK_WAYS = {1189857618, 1362344261, 1298593479, 1189857620}


@pytest.mark.django_db
class TestTheCrosswalkLinksFile:
    """OWNER-DECISIONS 442 (1): four crosswalk and traffic-island ways opened to
    bicycles with bicycle=yes (not designated), by way id only."""

    def test_it_opens_the_four_ways_and_nothing_else(self, admin):
        from core.models import Override

        actor = str(admin.discord_user_id)
        dry = load(str(CROSSWALK_LINKS), "--actor", actor)
        assert dry.count("create: way ") == 4
        assert "disagrees" not in dry and Override.objects.count() == 0
        load(str(CROSSWALK_LINKS), "--actor", actor, "--confirm")
        rows = Override.objects.filter(approved=True)
        assert {r.osm_way_id for r in rows} == CROSSWALK_WAYS
        assert {(r.kind, json.dumps(r.value, sort_keys=True)) for r in rows} == {
            ("access", '{"bicycle": "yes"}')
        }
        assert all("442" in r.reason for r in rows)

    def test_it_names_no_road_or_place(self):
        """Owner decision 442: way ids only, no road or place names, no fingerprint, and
        evidence that says only what was surveyed."""
        document = json.loads(CROSSWALK_LINKS.read_text())
        assert all("fingerprint" not in row for row in document["rows"])
        text = CROSSWALK_LINKS.read_text()
        names = (
            "Road",
            "Street",
            "Avenue",
            "Drive",
            "Parkway",
            "Creek",
            "Trail ",
            " Rd",
            " St ",
            " Ave",
        )
        for word in names:
            assert word not in text, word
        # Nothing about who rides it, or how often.
        for phrase in (" rides", "ride's", "privacy", "regularly", "private"):
            assert phrase not in text, phrase


REDLAND_SIDEWALK = REPO / "fixtures" / "overrides" / "2026-10-21-owner-redland-sidewalk.json"


class TestTheRedlandSidewalkFile:
    """The owner, 2026-10-21: the short sidewalk between the paved path and the side path
    "is intended to be ridden on and isn't illegal": opened with bicycle=yes, so it rides
    as a path, not as a last-resort sidewalk."""

    def test_it_opens_the_one_sidewalk(self, admin):
        from core.models import Override

        actor = str(admin.discord_user_id)
        dry = load(str(REDLAND_SIDEWALK), "--actor", actor)
        assert dry.count("create: way ") == 1 and "disagrees" not in dry
        load(str(REDLAND_SIDEWALK), "--actor", actor, "--confirm")
        (row,) = Override.objects.filter(approved=True)
        assert (row.kind, row.osm_way_id, row.value) == ("access", 448386707, {"bicycle": "yes"})


THIRD_AVE_DIRT_PATH = REPO / "fixtures" / "overrides" / "2026-10-27-owner-third-ave-dirt-path.json"


class TestTheThirdAveDirtPathFile:
    """The owner, 2026-10-27, of the path from Elkhart Street to 3rd Avenue: "basically a
    bunch of dirt between houses. It might eventually be a bike path but isn't now":
    closed with bicycle=no, so routing leaves it and the map does not draw it as a trail."""

    def test_it_closes_the_one_path(self, admin):
        from core.models import Override

        actor = str(admin.discord_user_id)
        dry = load(str(THIRD_AVE_DIRT_PATH), "--actor", actor)
        assert dry.count("create: way ") == 1 and "disagrees" not in dry
        load(str(THIRD_AVE_DIRT_PATH), "--actor", actor, "--confirm")
        (row,) = Override.objects.filter(approved=True)
        assert (row.kind, row.osm_way_id, row.value) == ("access", 187699941, {"bicycle": "no"})

    def test_the_closed_path_is_not_drawn_as_a_trail(self):
        from routemaker.facility import MapClass, map_class

        assert map_class({"highway": "path"}) is not MapClass.BARRED
        assert map_class({"highway": "path", "bicycle": "no"}) is MapClass.BARRED


GLENMONT_FLACK_PATH = REPO / "fixtures" / "overrides" / "2026-10-28-owner-glenmont-flack-path.json"


class TestTheGlenmontFlackPathFile:
    """The owner, 2026-10-28: "This path was missed from the Glenmont metro". The paved,
    lit footway from Flack Street to the Metro garage crosswalk carries no bicycle tag and
    is neither a sidewalk nor a link, so it stayed closed: opened with bicycle=yes."""

    def test_it_opens_the_one_path(self, admin):
        from core.models import Override

        actor = str(admin.discord_user_id)
        dry = load(str(GLENMONT_FLACK_PATH), "--actor", actor)
        assert dry.count("create: way ") == 1 and "disagrees" not in dry
        load(str(GLENMONT_FLACK_PATH), "--actor", actor, "--confirm")
        (row,) = Override.objects.filter(approved=True)
        assert (row.kind, row.osm_way_id, row.value) == ("access", 656592016, {"bicycle": "yes"})

    def test_its_osm_tags_are_not_a_ridden_sidewalk(self):
        from routemaker import sidewalks

        tags = {"highway": "footway", "surface": "concrete", "lit": "yes"}
        assert not sidewalks.rideable(tags)
        assert sidewalks.is_link_candidate(tags)
        assert not sidewalks.is_link_candidate({**tags, "bicycle": "yes"})
        assert not sidewalks.bicycle_open(tags)
        assert sidewalks.bicycle_open({**tags, "bicycle": "yes"})


ASPEN_STREET = REPO / "fixtures" / "overrides" / "2026-10-25-owner-aspen-street-nw.json"


class TestTheAspenStreetFile:
    """The owner, 2026-10-25, of Aspen Street NW: "It's not a 4" and "Probably a 2.5":
    its five ways, 16th Street to Georgia Avenue, set to tier 2 with the half step."""

    def test_it_sets_the_five_ways_to_lts_2_5(self, admin):
        from core.models import Override

        actor = str(admin.discord_user_id)
        dry = load(str(ASPEN_STREET), "--actor", actor)
        assert dry.count("create: way ") == 5 and "disagrees" not in dry
        load(str(ASPEN_STREET), "--actor", actor, "--confirm")
        rows = Override.objects.filter(approved=True)
        assert {r.osm_way_id for r in rows} == {
            1212569754,
            120378962,
            1444493181,
            1481126430,
            346681298,
        }
        for row in rows:
            assert row.kind == "stress"
            assert (row.value["tier"], row.value["half"]) == (2, True)


@pytest.mark.parametrize(
    "path",
    sorted((REPO / "fixtures" / "overrides").glob("*.json")),
    ids=lambda path: path.name,
)
def test_every_override_file_passes_the_loaders_checks(path) -> None:
    """A file the rebuild will be loaded from is checked here, not first on the PC: the
    2026-10-31 Virginia file shared one adjustment id across two levels and the loader
    refused it at the dry run before the v0.16.0 rebuild."""
    from core.management.commands.load_access_overrides import parse_file, parse_retired

    text = path.read_text()
    parse_file(text, path.name)
    parse_retired(text, path.name)


def test_a_suggested_row_with_its_placeholders_is_refused_and_loads_once_filled() -> None:
    """The rebuild's list of District ways OSM edited after DC's record suggests a stress
    row with the reason and evidence left for the owner (`pipeline.dc_osm_newer`). Copied
    in unfilled it is refused, with a message saying what to write; filled, it loads."""
    from core.management.commands.load_access_overrides import parse_file
    from pipeline import dc_osm_newer
    from routemaker.agency_roads import EVIDENCE_PLACEHOLDER, REASON_PLACEHOLDER

    r = {"way": 7, "tier0": 2, "tier0_half": False, "tier1": 3, "tier1_half": False}
    fingerprint = {
        "name": "X St NW",
        "highway": "secondary",
        "length_m": 300.0,
        "line": "-77.0,38.9 -77.0,38.903",
    }
    _, suggested = dc_osm_newer.take_osm_override(r, ["lanes"], fingerprint)
    row = json.loads(suggested)
    assert (row["reason"], row["evidence"]) == (REASON_PLACEHOLDER, EVIDENCE_PLACEHOLDER)

    def document(row: dict) -> str:
        return json.dumps(
            {"version": 1, "decided": "2026-11-08", "decided_by": "owner", "rows": [row]}
        )

    with pytest.raises(CommandError, match="reason is still the suggested placeholder"):
        parse_file(document(row), "suggested.json")
    reasoned = {**row, "reason": "The owner: OSM is right."}
    with pytest.raises(CommandError, match="evidence is still the suggested placeholder"):
        parse_file(document(reasoned), "suggested.json")
    filled = {**reasoned, "evidence": "Two lanes and a painted lane, seen on the spot."}
    [loaded] = parse_file(document(filled), "suggested.json")
    assert loaded["value"]["tier"] == 2 and loaded["fingerprint"] == fingerprint


def test_a_group_loads_as_one_row_per_way(tmp_path) -> None:
    """The compact `groups` form (`pipeline.overrides.file_rows`): the 2026-11-09 own-picks
    files name ~180,000 ways, too many to write one row each. Each group is the rows of one
    adjustment, written once with its ways; the loader checks them as rows."""
    from core.management.commands.load_access_overrides import parse_file

    value = {**ADJUSTMENT, "annotation_status": "approved"}
    group = {"kind": "stress", "value": value, "reason": "r", "evidence": "e", "ways": [41, 42]}
    rows = parse_file(json.dumps({"version": 1, "groups": [group]}), "f")
    assert [(r["osm_way_id"], r["value"], r["reason"]) for r in rows] == [
        (41, value, "r"),
        (42, value, "r"),
    ]
    plain = {
        "kind": "access",
        "osm_way_id": 9,
        "value": {"bicycle": "yes"},
        "reason": "r",
        "evidence": "e",
    }
    rows = parse_file(json.dumps({"version": 1, "rows": [plain], "groups": [group]}), "f")
    assert [r["osm_way_id"] for r in rows] == [9, 41, 42], "rows first, then the groups'"


@pytest.mark.parametrize(
    ("groups", "message"),
    [
        ({}, "groups must be a list"),
        ([{"kind": "stress", "ways": []}], "ways must be a non-empty list"),
        ([{"kind": "stress", "ways": [1], "note": "x"}], "has no"),
        (
            [{"kind": "stress", "ways": [1], "fingerprints": {"2": {}}}],
            "fingerprints map its own ways",
        ),
    ],
)
def test_a_malformed_group_is_refused(groups, message) -> None:
    from core.management.commands.load_access_overrides import parse_file

    with pytest.raises(CommandError, match=message):
        parse_file(json.dumps({"version": 1, "groups": groups}), "f")


def test_a_way_in_two_groups_is_refused() -> None:
    from core.management.commands.load_access_overrides import parse_file

    value = {**ADJUSTMENT, "annotation_status": "approved"}
    one = {"kind": "stress", "value": value, "reason": "r", "evidence": "e", "ways": [41]}
    two = {**one, "value": {**value, "adjustment_id": "b-stretch"}}
    with pytest.raises(CommandError, match="appears twice"):
        parse_file(json.dumps({"version": 1, "groups": [one, two]}), "f")


WALKERS_FILE = REPO / "fixtures" / "overrides" / "2026-12-13-baltimore-shared-paths-walkers.json"
WALKERS_ONLY = {
    "tier": 1,
    "at_least": True,
    "walkers": "steady",
    "adjustment_id": "walkers-here",
    "category": "other",
    "visibility": "public",
    "annotation_status": "approved",
    "display": "map",
}
# Existing rows of the kinds a re-rate writes: set levels with and without a half step, a
# floor, and a floor on a half step.
EXISTING = [
    {**ADJUSTMENT, "tier": 1, "half": True, "adjustment_id": "rated-15"},
    {**ADJUSTMENT, "tier": 2, "half": True, "adjustment_id": "rated-25"},
    {**ADJUSTMENT, "tier": 3, "adjustment_id": "rated-3"},
    {**ADJUSTMENT, "tier": 2, "at_least": True, "adjustment_id": "rated-floor-2"},
    {**ADJUSTMENT, "tier": 1, "adjustment_id": "rated-1"},
]


def _applied(values: list[dict], computed) -> tuple[int, float, str | None]:
    """(tier, step, walkers) after applying `values` in order to a way the classifier rated
    `computed`."""
    from pipeline import writers
    from pipeline.overrides import Override as Row
    from pipeline.overrides import _step_now, apply_stress

    by_way = {1: computed}
    apply_stress(by_way, [Row("stress", 1, v) for v in values])
    return int(by_way[1].tier), _step_now(by_way[1]), writers._walkers(by_way[1])


@pytest.mark.django_db
class TestWalkersOnlyRows:
    """A walkers-only row (`"tier": 1, "at_least": true` with `walkers`) adds its walkers to
    the way's approved stress row and keeps that row's level, half step and everything else;
    before, the loader replaced a tier-1 row's value (dropping its half step) and refused the
    whole file on a way rated at any other tier."""

    def row(self, value: dict, way: int = 100) -> dict:
        return {
            "kind": "stress",
            "osm_way_id": way,
            "value": value,
            "reason": "w",
            "evidence": "we",
        }

    def existing(self, value: dict, way: int = 100, **fields):
        from core.models import Override

        return Override.objects.create(
            kind="stress",
            osm_way_id=way,
            value=value,
            reason="rated",
            evidence="facts",
            approved=True,
            **fields,
        )

    @pytest.mark.parametrize("before", EXISTING)
    def test_it_adds_walkers_to_the_existing_row_and_changes_nothing_else(
        self, admin, tmp_path, before
    ) -> None:
        from core.models import AuditLogEntry, Override

        old = self.existing(before)
        path = write_rows(tmp_path, [self.row(WALKERS_ONLY)])
        assert "walkers: way 100 " in load(path, "--actor", str(admin.discord_user_id))
        assert Override.objects.get().value == before, "a dry run writes nothing"
        load(path, "--actor", str(admin.discord_user_id), "--confirm")
        (after,) = Override.objects.all()
        assert (after.pk, after.value) == (old.pk, {**before, "walkers": "steady"})
        assert (after.reason, after.evidence, after.approved) == ("rated", "facts", True)
        change = AuditLogEntry.objects.get(action="change")
        assert "walkers only" in change.detail and "walkers: w" in change.detail
        assert "walkers:" not in load(path, "--actor", str(admin.discord_user_id)), "then present"
        assert "present: way 100" in load(path, "--actor", str(admin.discord_user_id))

    def test_a_way_with_no_row_gets_the_floor_row(self, admin, tmp_path) -> None:
        from core.models import Override

        load(write_rows(tmp_path, [self.row(WALKERS_ONLY)]), "--actor", "881001", "--confirm")
        assert Override.objects.get().value == WALKERS_ONLY

    def test_a_new_load_replaces_only_the_walkers(self, admin, tmp_path) -> None:
        from core.models import Override

        self.existing({**EXISTING[1], "walkers": "few"})
        load(write_rows(tmp_path, [self.row(WALKERS_ONLY)]), "--actor", "881001", "--confirm")
        assert Override.objects.get().value == {**EXISTING[1], "walkers": "steady"}

    def test_a_way_changed_in_the_road_panel_is_refused_as_before(self, admin, tmp_path) -> None:
        from django.utils import timezone

        self.existing(EXISTING[2], source="panel", approved_at=timezone.now())
        with pytest.raises(CommandError, match="road panel"):
            load(write_rows(tmp_path, [self.row(WALKERS_ONLY)]), "--actor", "881001")

    def retire(self, value: dict, way: int = 100) -> dict:
        return {"kind": "stress", "osm_way_id": way, "value": value, "reason": "withdrawn"}

    def test_retiring_the_walkers_takes_them_off_the_row_and_keeps_it(
        self, admin, tmp_path
    ) -> None:
        from core.models import AuditLogEntry, Override

        old = self.existing({**EXISTING[1], "walkers": "steady"})
        out = load(
            write_file(tmp_path, [], [self.retire(WALKERS_ONLY)]),
            "--actor",
            "881001",
            "--confirm",
        )
        assert "unwalk: way 100" in out and "absent" not in out
        (after,) = Override.objects.all()
        assert (after.pk, after.value, after.reason) == (old.pk, EXISTING[1], "rated")
        change = AuditLogEntry.objects.get(action="change")
        assert "walkers only" in change.detail and "withdrawn" in change.detail

    def test_retiring_other_walkers_leaves_the_row(self, admin, tmp_path) -> None:
        from core.models import Override

        self.existing({**EXISTING[1], "walkers": "few"})
        out = load(
            write_file(tmp_path, [], [self.retire(WALKERS_ONLY)]), "--actor", "881001", "--confirm"
        )
        assert "absent: way 100" in out
        assert Override.objects.get().value == {**EXISTING[1], "walkers": "few"}

    def test_retiring_the_walkers_only_floor_row_deletes_it(self, admin, tmp_path) -> None:
        from core.models import Override

        self.existing(WALKERS_ONLY)
        load(
            write_file(tmp_path, [], [self.retire(WALKERS_ONLY)]), "--actor", "881001", "--confirm"
        )
        assert not Override.objects.exists()

    def test_retiring_the_row_as_loaded_retires_it_with_its_walkers(self, admin, tmp_path) -> None:
        from core.models import Override

        self.existing({**EXISTING[2], "walkers": "steady"})
        out = load(
            write_file(tmp_path, [], [self.retire(EXISTING[2])]), "--actor", "881001", "--confirm"
        )
        assert "retired 1 rows" in out and "absent" not in out
        assert not Override.objects.exists()

    def test_a_re_rate_that_retires_the_row_is_not_refused_and_keeps_the_walkers(
        self, admin, tmp_path
    ) -> None:
        from core.models import Override

        self.existing({**EXISTING[2], "walkers": "crowded"})
        rerate = {**EXISTING[2], "tier": 2, "adjustment_id": "rerated-2"}
        load(
            write_file(tmp_path, [self.row(rerate)], [self.retire(EXISTING[2])]),
            "--actor",
            "881001",
            "--confirm",
        )
        assert Override.objects.get().value == {**rerate, "walkers": "crowded"}

    def test_reloading_the_original_rating_keeps_the_walkers(self, admin, tmp_path) -> None:
        from core.models import Override

        self.existing({**EXISTING[1], "walkers": "steady"})
        path = write_rows(tmp_path, [self.row(EXISTING[1])])
        assert "present: way 100" in load(path, "--actor", "881001", "--confirm")
        assert Override.objects.get().value == {**EXISTING[1], "walkers": "steady"}

    def test_a_same_tier_note_edit_keeps_the_walkers(self, admin, tmp_path) -> None:
        from core.models import Override

        self.existing({**EXISTING[1], "walkers": "steady"})
        edited = {**EXISTING[1], "public_note": "A narrow path by the water."}
        out = load(write_rows(tmp_path, [self.row(edited)]), "--actor", "881001", "--confirm")
        assert "update: way 100" in out
        assert Override.objects.get().value == {**edited, "walkers": "steady"}

    def test_an_update_that_names_walkers_sets_them(self, admin, tmp_path) -> None:
        from core.models import Override

        self.existing({**EXISTING[1], "walkers": "steady"})
        edited = {**EXISTING[1], "walkers": "few", "public_note": "A narrow path."}
        load(write_rows(tmp_path, [self.row(edited)]), "--actor", "881001", "--confirm")
        assert Override.objects.get().value == edited

    def test_a_half_step_floor_of_1_is_not_walkers_only(self) -> None:
        from pipeline.overrides import walkers_only

        assert walkers_only(WALKERS_ONLY)
        assert not walkers_only({**WALKERS_ONLY, "half": True})
        assert not walkers_only({**WALKERS_ONLY, "tier": 2})
        assert not walkers_only({k: v for k, v in WALKERS_ONLY.items() if k != "at_least"})
        assert not walkers_only({k: v for k, v in WALKERS_ONLY.items() if k != "walkers"})


@pytest.mark.django_db
class TestTheBaltimoreWalkersFile:
    """The 2026-12-13 Baltimore shared-paths file (the owner's pick "Next rebuild"; redone
    2026-12-22 so it adds walkers to the ways' rows): 114 walkers-only rows. Loaded over any
    existing row, every way keeps its level and half step and gains the file's walkers."""

    def rows(self) -> list[dict]:
        from pipeline.overrides import file_rows

        return file_rows(json.loads(WALKERS_FILE.read_text()))

    def test_it_is_114_walkers_only_rows_and_pending(self) -> None:
        from pipeline.overrides import walkers_only
        from routemaker import override_manifest

        rows = self.rows()
        assert len({r["osm_way_id"] for r in rows}) == len(rows) == 114
        assert all(walkers_only(r["value"]) for r in rows)
        loads = collections.Counter(r["value"]["walkers"] for r in rows)
        assert loads == {"crowded": 32, "steady": 78, "few": 4}
        entries = {e.file: e for e in override_manifest.read(REPO / "fixtures" / "overrides")}
        assert entries[WALKERS_FILE.name].state == "pending"
        assert WALKERS_FILE.name not in {
            e.file for e in override_manifest.live(REPO / "fixtures" / "overrides")
        }

    def test_over_existing_rows_every_way_keeps_its_level_and_gains_walkers(self, admin) -> None:
        from core.models import Override
        from routemaker.stress import Stress, StressResult

        rows = self.rows()
        before = {}
        for index, row in enumerate(rows):
            value = EXISTING[index % len(EXISTING)]
            before[row["osm_way_id"]] = value
            Override.objects.create(
                kind="stress",
                osm_way_id=row["osm_way_id"],
                value=value,
                reason="rated",
                evidence="facts",
                approved=True,
            )
        out = load("-", "--actor", "881001", "--confirm", stdin=WALKERS_FILE.read_text())
        assert out.count("\nwalkers: way ") + out.startswith("walkers: way ") == 114
        assert "create:" not in out and "update:" not in out
        after = {o.osm_way_id: o for o in Override.objects.all()}
        assert len(after) == 114
        walkers = {r["osm_way_id"]: r["value"]["walkers"] for r in rows}
        for way, value in before.items():
            assert after[way].value == {**value, "walkers": walkers[way]}
            assert (after[way].reason, after[way].evidence) == ("rated", "facts")
            for computed in (
                StressResult(Stress.LTS1, "path"),
                StressResult(Stress.LTS2, "side path beside a busy road"),
                StressResult(Stress.LTS3, "road"),
            ):
                old_tier, old_step, old_walkers = _applied([value], computed)
                tier, step, now = _applied([after[way].value], computed)
                assert (tier, step) == (old_tier, old_step), way
                assert old_walkers is None and now == walkers[way], way

    def test_with_no_rows_every_way_keeps_its_own_level_and_gains_walkers(self, admin) -> None:
        from core.models import Override
        from routemaker.stress import Stress, StressResult

        out = load("-", "--actor", "881001", "--confirm", stdin=WALKERS_FILE.read_text())
        assert out.count("create: way ") == 114
        for row in Override.objects.all():
            for computed in (StressResult(Stress.LTS1, "path"), StressResult(Stress.LTS2, "x")):
                tier, step, now = _applied([row.value], computed)
                assert (tier, step) == (int(computed.tier), float(int(computed.tier)))
                assert now == row.value["walkers"]
