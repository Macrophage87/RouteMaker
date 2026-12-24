"""Ratings sets (`core.ratings_set`): what may be public, and that a set survives a round trip.

A public release cannot be taken back, so the split is tested against the real tables: private
words are planted in every withheld column, and none may be in any public file."""

from __future__ import annotations

import gzip
import json
import time
from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone

from core import junction_rated_facts
from core import ratings_set as rs
from core.management.commands import import_cloud_build
from core.management.commands import load_access_overrides as lao
from core.models import (
    AuditLogEntry,
    AvoidJunction,
    FlashingSignal,
    JunctionAllWay,
    JunctionOverride,
    JunctionRatedFacts,
    JunctionRater,
    MassHazard,
    Override,
    User,
)

db = pytest.mark.django_db(transaction=True)

SECRET = "Planted Person"
ACCOUNT = 7_654_321
AT = Point(-77.0123456789, 38.9, srid=4326)
VALUE = {
    "tier": 2,
    "half": True,
    "adjustment_id": "test-1",
    "category": "speed",
    "visibility": "public",
    "annotation_status": "approved",
    "display": "map",
    "public_note": "Two lanes, 25 mph posted.",
}


def road(way: int, **fields) -> Override:
    User.objects.get_or_create(id=ACCOUNT, defaults={"discord_user_id": ACCOUNT * 10})
    row = {
        "kind": "stress",
        "osm_way_id": way,
        "value": VALUE,
        "reason": f"Rider suggestion 9, approved: {SECRET}",
        "evidence": f"{SECRET} rode it",
        "approved": True,
        "approved_at": timezone.now(),
        "created_by_id": ACCOUNT,
        "created_by_user_id": ACCOUNT,
        "approved_by_id": ACCOUNT,
        "approved_by_user_id": ACCOUNT,
    }
    return Override.objects.create(**(row | fields))


def note(text: str, **fields) -> dict:
    return {"value": VALUE | {"public_note": text} | fields}


@pytest.fixture
def ratings():
    """A row of every kind, with private words in every column that may hold them."""
    who = {"created_by_id": ACCOUNT, "created_by_user_id": ACCOUNT}
    live = road(10, source="panel")
    road(10, value=VALUE | {"tier": 4}, superseded_by=live, superseded_at=timezone.now())
    road(9, kind="access", value={"bicycle": "yes"}, source="review")
    road(9, kind="surface", value={"surface": "gravel"})
    road(9, kind="jurisdiction", value={"authorities": ["NPS"]})
    line = {
        "name": "Main St",
        "highway": "residential",
        "length_m": 9.5,
        "line": "-77.2025550188,38 -77,39",
    }
    facts = {"highway": "tertiary", "speed_mph": 25, "count": 31_337, "count_band": [31_000, None]}
    road(11, facts=facts, fingerprint=line)
    road(12, approved=False, value=VALUE | {"public_note": f"Proposed by {SECRET}"})
    JunctionRater.objects.create(
        junction="j5", node=5, location=AT, control="stop", cross_stress=2.5, cross_delay_s=0.1
    )
    JunctionRatedFacts.objects.create(
        junction="j5",
        facts={"control": "stop", "legs": [[10, 2.5, 1, 25, 31_337, "none"]]},
        source=f"{SECRET}.jsonl",
        changed=f"way 10: {SECRET}",
    )
    JunctionAllWay.objects.create(junction="j5", all_way=True)
    JunctionOverride.objects.create(name="A and B", location=AT, level=3, evidence=SECRET, **who)
    JunctionOverride.objects.create(name=SECRET, location=AT, level=4, active=False, **who)
    by = {"approved_by_id": ACCOUNT, "approved_by_user_id": ACCOUNT}
    avoid = {"location": AT, "reason": "Blind turn.", "evidence": SECRET, "suggestion_ref": SECRET}
    AvoidJunction.objects.create(name="C and D", approved=True, **by, **avoid, **who)
    AvoidJunction.objects.create(name=SECRET, approved=False, **avoid, **who)
    beacon = {"location": AT, "evidence": SECRET}
    FlashingSignal.objects.create(source="owner", source_id="a-b", name="A and B", **beacon)
    FlashingSignal.objects.create(source="mdot-sha", source_id="mdot-sha:1", name=SECRET, **beacon)
    MassHazard.objects.create(
        osm_way_id=ACCOUNT + 1, road_name=SECRET, reason=SECRET, level="caution", status="approved",
        reporter_id=ACCOUNT, reporter_user_id=ACCOUNT, decided_by_id=ACCOUNT,
    )  # fmt: skip


@pytest.fixture(autouse=True)
def reviewed(monkeypatch):
    """Texts that stand for those in fixtures/overrides/; a test adds its own."""
    texts = {rs._digest(VALUE["public_note"])}
    monkeypatch.setattr(rs, "published_texts", lambda: frozenset(texts))
    return lambda *more: texts.update(rs._digest(text) for text in more)


def export(tmp_path: Path, number: int = 1, schema: str = "public") -> tuple[Path, dict]:
    with rs.connect() as conn:
        manifest = rs.export(conn, tmp_path / "out", tmp_path / "private", number, None, schema)
    return tmp_path / "out" / f"ratings-{number}", manifest


def public_text(folder: Path) -> str:
    return "\n".join(
        gzip.open(p, "rt").read() if p.suffix == ".gz" else p.read_text() for p in folder.iterdir()
    )


def rows(folder: Path, table: str) -> list[dict]:
    with gzip.open(folder / f"{table}.jsonl.gz", "rt") as lines:
        return [json.loads(line) for line in lines]


def empty() -> None:
    with connection.cursor() as cursor:
        cursor.execute(f"TRUNCATE {', '.join(rs.TABLES)}, audit_log CASCADE")


def contents() -> dict[str, list]:
    """Every column of every rating table, a line a row."""
    with connection.cursor() as cursor:
        found = {}
        for name in rs.TABLES:
            cursor.execute(f"SELECT to_jsonb(t)::text, t::text FROM {name} t ORDER BY id")
            found[name] = cursor.fetchall()
        return found


@db
class TestWhatIsPublic:
    def test_nothing_planted_is_in_a_public_file(self, ratings, tmp_path):
        folder, manifest = export(tmp_path)
        text = public_text(folder)
        for private in (SECRET, "Rider suggestion", str(ACCOUNT), str(ACCOUNT + 1), "31337"):
            assert private not in text
        assert "31000" not in text and "mdot-sha:1" not in text
        # It is all in the private folder, beside the set and not in it.
        hidden = tmp_path / "private" / "ratings-1-private"
        assert hidden.stat().st_mode & 0o077 == 0
        for table in rs.TABLES.keys() - {"core_junctionrater", "core_junctionallway"}:
            assert SECRET in gzip.open(hidden / f"{table}.jsonl.gz", "rt").read()
        # And the public note says what was withheld, and why.
        said = {(w["table"], w["field"]) for w in manifest["withheld"]}
        assert {("override", "reason"), ("override", "facts.count")} <= said
        assert ("mass_hazard", "(whole row)") in said
        assert all(w["why"] and w["rows"] for w in manifest["withheld"])
        assert "| override | reason |" in (folder / "README.md").read_text()

    @pytest.mark.parametrize(
        "text",
        [
            "Jane Doe of 14 Elm St asked for this",
            "Past 1600 K St NW.",
            "(202) 555-0188",
            "Call 202-555-0188.",
            "Call 2025550188.",
            "example.org/jane",
            "See jane.example.com",
            "From a rider's suggestion",
            "Rider suggestion 4 said so.",
            "Capital Bikeshare: 1,204 trips",
            "Write to rider@example.org.",
        ],
    )
    def test_the_screen_covers_every_text(self, reviewed, tmp_path, text):
        """In a note, a reason, evidence, a road's or junction's name and an Avoid reason."""
        reviewed(text)
        line = {"name": text, "highway": "service", "length_m": 9.5, "line": "-77,38 -77,39"}
        road(1, **note(text), reason=text, evidence=text, fingerprint=line)
        JunctionOverride.objects.create(name=text, location=AT, level=3)
        AvoidJunction.objects.create(name=text, reason=text, location=AT, approved=True)
        FlashingSignal.objects.create(source="owner", source_id="a", name=text, location=AT)
        folder, manifest = export(tmp_path)
        assert text not in public_text(folder)
        assert sum(w["why"] == rs.SCREEN_WHY for w in manifest["withheld"]) == 8

    @pytest.mark.parametrize(
        "text",
        [
            "MD 140 Baltimore Boulevard, 25 mph posted, 21,001 to 24,500 cars a day.",
            "NJ 29 River Road, 25 mph posted.",
            "US 29 Lynn St roadway: traffic mixes with riders, and a rider meets slow cars.",
            "Way 1503790187 at 14th St NW; its class suggests light traffic.",
        ],
    )
    def test_the_screen_lets_road_facts_through(self, text):
        assert rs.text_problem(text) is None

    @pytest.mark.parametrize(
        "make",
        [
            lambda text: road(1, value=VALUE | {"adjustment_id": "rider-suggestion-9"}),
            lambda text: road(1, kind="jurisdiction", value={"authorities": [text]}),
            lambda text: JunctionRater.objects.create(
                junction="j5", node=5, location=AT, control=text
            ),
        ],
    )
    def test_the_screen_covers_ids_authorities_and_controls(self, tmp_path, make):
        make("Rider suggestion")
        try:
            folder, _ = export(tmp_path)
        except rs.Refused:
            assert not list((tmp_path / "out").iterdir())
        else:
            assert "suggestion" not in str(rows(folder, "override"))

    @pytest.mark.parametrize(
        "fields",
        [
            note("Shown on routes only.", display="route_only"),
            note("Hidden.", visibility="hidden"),
            note("Not approved yet.", annotation_status="proposed"),
        ],
    )
    def test_a_note_the_map_does_not_show_is_withheld(self, tmp_path, fields):
        road(1, **fields)
        folder, manifest = export(tmp_path)
        (row,) = rows(folder, "override")
        assert "public_note" not in row["value"] and row["value"]["tier"] == 2
        assert "value.public_note" in {w["field"] for w in manifest["withheld"]}

    def test_private_words_decide_nothing_that_is_public(self, tmp_path):
        """The same ratings give the same fingerprint whatever the private text says."""
        road(1, evidence="Arlington County shows 23 mph.", source="panel")
        AvoidJunction.objects.create(
            name="A and B", reason="Blind turn.", location=AT, approved=True, evidence="Arlington"
        )
        folder, first = export(tmp_path)
        assert rows(folder, "override")[0]["value"]["public_note"] == VALUE["public_note"]
        Override.objects.update(reason="", evidence="")
        AvoidJunction.objects.update(evidence="")
        _, second = export(tmp_path, 2)
        assert first["fingerprint"] == second["fingerprint"]

    def test_a_note_citing_an_agency_goes_out_as_written(self, tmp_path):
        """The owner, 2026-11-05: "In our why's", then "Same with arlington"."""
        text = "Arlington's Bike Comfort Index calls it Less Comfortable; MDOT SHA's rating says 2."
        road(1, **note(text))
        folder, _ = export(tmp_path)
        assert rows(folder, "override")[0]["value"]["public_note"] == text

    def test_a_reason_goes_out_only_from_a_reviewed_file(self, reviewed, tmp_path):
        reviewed("Posted 25 mph.", "Arlington's index: 2.", "mdot-sha published 3.0")
        road(1, reason="Posted 25 mph.", evidence="Arlington's index: 2.")
        road(2, reason="Posted 25 mph.", evidence="Typed by hand.", source="file")
        road(3, reason="Posted 25 mph.", evidence="mdot-sha published 3.0", source="panel")
        road(4, reason="Posted 25 mph.", value=VALUE | {"adjustment_id": "community-4"})
        folder, manifest = export(tmp_path)
        found = [(row["reason"], row["evidence"]) for row in rows(folder, "override")]
        assert found == [("Posted 25 mph.", None)] * 2 + [(None, None)] * 2
        why = {(w["field"], w["why"]): w["rows"] for w in manifest["withheld"]}
        assert why[("evidence", rs.AGENCY_WHY)] == why[("evidence", rs.FILE_WHY)] == 1
        assert why[("reason", rs.WORDS_WHY)] == 2

    def test_no_count_is_kept_as_no_count(self, tmp_path):
        road(1, facts={"speed_mph": 25, "count": None, "count_band": None})
        road(2, facts={"speed_mph": 25, "count": None, "count_band": [0, 499]})
        JunctionRatedFacts.objects.create(
            junction="j5",
            facts={"control": "", "legs": [[1, 2, 1, 25, n, None] for n in (None, 9)]},
        )
        folder, _ = export(tmp_path)
        facts = [row["facts"] for row in rows(folder, "override")]
        assert facts == [{"speed_mph": 25, "count": None, "count_band": None}, {"speed_mph": 25}]
        (junction,) = rows(folder, "core_junctionratedfacts")
        assert [leg[4] for leg in junction["facts"]["legs"]] == [None, "?"]
        # The nightly check does not compare a withheld count.
        now = {"level": 2.0, "speed_mph": 25, "lanes_each_way": 1, "count": 900, "facility": None}
        assert junction_rated_facts.changes(junction["facts"]["legs"][1], now) == []

    def test_what_a_person_must_read_is_listed(self, reviewed, tmp_path):
        """A plain name passes any screen: each text no reviewed file carries is listed."""
        road(1, **note("Jane Doe's street."), source="panel")
        road(2, **note("Typed in, marked file."))
        road(3)
        AvoidJunction.objects.create(name="E and F", reason="Jane.", location=AT, approved=True)
        folder, _ = export(tmp_path)
        assert "Jane Doe's street." in public_text(folder)
        listed = (tmp_path / "private" / "ratings-1-private" / rs.READ_FIRST).read_text()
        for text in ("Jane Doe's street.", "Typed in, marked file.", "E and F", "Jane."):
            assert text in listed
        assert VALUE["public_note"] not in listed

    def test_an_old_style_row_is_accepted(self, tmp_path):
        road(1, value={"tier": 4})
        road(2, value={"tier": 3, "at_least": True, "note": SECRET})
        folder, _ = export(tmp_path)
        found = [row["value"] for row in rows(folder, "override")]
        assert found == [{"tier": 4}, {"tier": 3, "at_least": True}]


@db
class TestStops:
    @pytest.mark.parametrize("table", rs.PUBLIC_TABLES)
    def test_an_unknown_column_stops_the_export(self, tmp_path, table):
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN rider_email text")
        try:
            with pytest.raises(rs.Refused, match=f"{table} has columns not on the list.*rider_em"):
                export(tmp_path)
        finally:
            with connection.cursor() as cursor:
                cursor.execute(f"ALTER TABLE {table} DROP COLUMN rider_email")
        assert not (tmp_path / "out").exists()

    def test_an_unknown_ratings_table_stops_the_export(self, tmp_path):
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE junction_new (id int)")
        try:
            with pytest.raises(rs.Refused, match="junction_new"):
                export(tmp_path)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("DROP TABLE junction_new")

    @pytest.mark.parametrize(
        "fields",
        [
            {"value": VALUE | {"rider": SECRET}},
            {"facts": {"rider": SECRET}},
            {"facts": {"highway": SECRET}},
            {"fingerprint": {"rider": SECRET}},
            {"value": {"tier": 9}},
            {"kind": "access", "value": {"bicycle": SECRET}},
            {"kind": "access", "value": {"note": "yes"}},
            {"source": "rider"},
        ],
    )
    def test_an_unknown_value_stops_and_leaves_nothing(self, tmp_path, fields):
        road(77, **fields)
        with pytest.raises(rs.Refused, match="77"):
            export(tmp_path)
        assert not list((tmp_path / "out").iterdir())
        assert not list((tmp_path / "private").iterdir())

    def test_a_set_is_never_overwritten_or_kept_with_its_private_file(self, tmp_path):
        export(tmp_path)
        with pytest.raises(rs.Refused, match="never written twice"):
            export(tmp_path)
        with rs.connect() as conn, pytest.raises(rs.Refused, match="apart"):
            rs.export(conn, tmp_path / "x", tmp_path / "x" / "private", 2, 1)

    def test_a_kill_between_the_two_renames_is_recovered(self, ratings, tmp_path, monkeypatch):
        rename = Path.rename

        def killed(self, target):
            if self.parent == tmp_path / "out":
                raise SystemExit  # and nothing after it runs, as when the process is killed
            return rename(self, target)

        monkeypatch.setattr(Path, "rename", killed)
        monkeypatch.setattr(rs.shutil, "rmtree", lambda *a, **k: None)
        with pytest.raises(SystemExit):
            export(tmp_path)
        monkeypatch.undo()
        monkeypatch.setattr(rs, "published_texts", frozenset)
        assert (tmp_path / "private" / "ratings-1-private").exists()
        folder, manifest = export(tmp_path)
        assert rs.read_manifest(folder) == manifest
        assert not list(tmp_path.glob("*/*.partial"))
        # A public folder moved away is not a stopped export.
        folder.rename(tmp_path / "published")
        with pytest.raises(rs.Refused, match="never written twice"):
            export(tmp_path)


@db
class TestRoundTrip:
    def test_export_load_export_gives_the_same_set(self, ratings, tmp_path):
        folder, first = export(tmp_path)
        assert [t["rows"] for t in first["tables"].values()] == [6, 1, 1, 1, 1, 1, 1]
        with rs.connect() as conn:
            rs.load(conn, folder, "beside")
        try:
            _, beside = export(tmp_path, 2, "beside")
        finally:
            with connection.cursor() as cursor:
                cursor.execute("DROP SCHEMA beside CASCADE")
        empty()
        with rs.connect() as conn:
            rs.load(conn, folder)
        again, second = export(tmp_path, 3)
        assert first["fingerprint"] == beside["fingerprint"] == second["fingerprint"]
        for name in rs.PUBLIC_TABLES:
            file = f"{name}.jsonl.gz"
            assert (folder / file).read_bytes() == (again / file).read_bytes()
        # The app reads the loaded rows as ratings: one in force, the other replaced by it.
        live = Override.objects.get(osm_way_id=10, superseded_by=None)
        assert live.value == VALUE and live.approved
        assert live.approved_at.isoformat() == first["made"]
        assert Override.objects.get(osm_way_id=10, value__tier=4).superseded_by == live
        assert JunctionRater.objects.get().location.coords == AT.coords

    def test_with_the_private_folder_everything_comes_back(self, ratings, tmp_path):
        old = timezone.now() - timedelta(days=90)
        live = road(20)
        first = road(
            20, approved_at=old, reason="first", superseded_by=live, superseded_at=timezone.now()
        )
        road(20, approved_at=old, reason="second", superseded_by=first, superseded_at=old)
        gone = {"kind": "stress", "osm_way_id": 30, "value": VALUE}
        detail = lao.retirement_detail(gone, "2026-11-13") + "; a file"
        AuditLogEntry.objects.create(action="delete", model="override", detail=detail)
        before, retired = contents(), lao.retirements()
        assert retired
        folder, manifest = export(tmp_path)
        private = tmp_path / "private" / "ratings-1-private"
        empty()
        with rs.connect() as conn:
            rs.load(conn, folder, private=private)
        assert contents() == before
        assert lao.retirements() == retired
        # So a re-run of the older file leaves the withdrawn row alone, the import sees no later
        # approval, and a new row takes a new id.
        ((action, *_),) = lao.plan([gone], retired=lao.retirements(), decided="2026-11-01")
        assert action == "retired"
        assert first.pk not in import_cloud_build.later_overrides(old)
        assert road(40).pk > live.pk
        Override.objects.filter(osm_way_id=40).delete()
        again, third = export(tmp_path, 3)
        assert third["fingerprint"] == manifest["fingerprint"]
        # Beside a live copy too, where an account is gone, and only with its own set.
        with rs.connect() as conn:
            rs.load(conn, folder, "beside", private)
            with pytest.raises(rs.Refused, match="not the private folder"):
                (again / "manifest.json").write_text(json.dumps(manifest | {"fingerprint": ""}))
                rs.load(conn, folder, "other", again)
        with connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA beside CASCADE")

    def test_many_replaced_rows_load_without_rewriting_any(self, tmp_path):
        """287,253 replaced rows took nine minutes in an UPDATE after the COPY."""
        base = {"kind": "stress", "value": VALUE, "approved": True}
        ways = range(1, 3001)
        live = Override.objects.bulk_create(Override(osm_way_id=w, **base) for w in ways)
        Override.objects.bulk_create(
            Override(osm_way_id=w, superseded_by=by, **base)
            for w, by in zip(ways, live, strict=True)
        )
        folder, _ = export(tmp_path)
        empty()
        with rs.connect() as conn, conn.transaction():
            rs.load(conn, folder)
            (updated,) = conn.execute(
                "SELECT n_tup_upd FROM pg_stat_xact_user_tables WHERE relname = 'override'"
            ).fetchone()
        assert updated == 0
        replaced = Override.objects.filter(superseded_by__isnull=False).select_related(
            "superseded_by"
        )
        assert replaced.count() == 3000
        assert all(
            r.superseded_by.osm_way_id == r.osm_way_id and r.superseded_by.superseded_by_id is None
            for r in replaced
        )

    def test_the_fingerprint_ignores_order_people_and_dates_but_not_a_rating(self, tmp_path):
        road(1), road(2)
        _, first = export(tmp_path)
        empty()
        road(2, reason="other"), road(1, evidence="other")
        _, second = export(tmp_path, 2)
        Override.objects.filter(osm_way_id=2).update(value=VALUE | {"tier": 3})
        _, third = export(tmp_path, 3)
        assert first["fingerprint"] == second["fingerprint"] != third["fingerprint"]

    def test_load_refuses_a_database_with_ratings(self, ratings, tmp_path):
        folder, _ = export(tmp_path)
        before = Override.objects.count()
        with rs.connect() as conn, pytest.raises(rs.Refused, match="already holds rows"):
            rs.load(conn, folder)
        assert Override.objects.count() == before

    def test_load_refuses_when_only_one_table_has_a_row(self, ratings, tmp_path):
        folder, _ = export(tmp_path)
        empty()
        MassHazard.objects.create(osm_way_id=1, reason="x", level="caution")
        with rs.connect() as conn, pytest.raises(rs.Refused, match="mass_hazard already holds"):
            rs.load(conn, folder)
        assert not Override.objects.exists()

    def test_a_changed_file_loads_nothing(self, ratings, tmp_path):
        folder, _ = export(tmp_path)
        empty()
        path = folder / "core_junctionrater.jsonl.gz"
        text = gzip.open(path, "rt").read().replace("2.5", "1.5")
        with gzip.open(path, "wt") as file:
            file.write(text)
        with rs.connect() as conn, pytest.raises(rs.Refused, match="damaged or changed"):
            rs.load(conn, folder)
        assert not Override.objects.exists() and not JunctionRater.objects.exists()


@db
def test_compare_puts_every_road_in_one_list(tmp_path):
    road(1), road(2), road(3)
    folder, _ = export(tmp_path)
    Override.objects.filter(osm_way_id=1).delete()
    Override.objects.filter(osm_way_id=2).update(value=VALUE | {"tier": 3})
    road(4)
    said = StringIO()
    lists = tmp_path / "lists"
    call_command("ratings_set", "compare", str(folder), "db", "--out", str(lists), stdout=said)
    assert "override: same 1, only-in-a 1, only-in-b 1, different 1" in said.getvalue()
    ways = {}
    for which in rs.LISTS:
        (record,) = [json.loads(li) for li in gzip.open(lists / f"{which}.jsonl.gz", "rt")]
        ways[which] = record["key"]["osm_way_id"]
    assert ways == {"same": 3, "only-in-a": 1, "only-in-b": 4, "different": 2}
    (record,) = [json.loads(li) for li in gzip.open(lists / "different.jsonl.gz", "rt")]
    assert (record["a"][0]["value"]["tier"], record["b"][0]["value"]["tier"]) == (2, 3)


@db
def test_the_command_exports_and_loads(ratings, tmp_path):
    said = StringIO()
    where = ["--out", str(tmp_path / "o"), "--private", str(tmp_path / "p")]
    call_command("ratings_set", "export", "--set", "2", "--from", "1", *where, stdout=said)
    folder = tmp_path / "o" / "ratings-2"
    assert json.loads((folder / "manifest.json").read_text())["from"] == 1
    with pytest.raises(CommandError, match="already holds rows"):
        call_command("ratings_set", "load", str(folder), stdout=said)
    empty()
    call_command("ratings_set", "load", str(folder), stdout=said)
    assert "Loaded and checked set 2" in said.getvalue()


@db
class TestReplace:
    """A set in place of the ratings an older dump restored (box-rebuild.sh --ratings-set)."""

    def whole(self, tmp_path):
        time.sleep(1.1)  # a set says its time in whole seconds
        folder, _ = export(tmp_path)
        return folder, tmp_path / "private" / "ratings-1-private", tmp_path / "lacks.jsonl.gz"

    def lacking(self, path):
        return [json.loads(line) for line in gzip.open(path, "rt")]

    def test_a_newer_set_replaces_every_rating_and_changes_nothing_else(self, ratings, tmp_path):
        folder, private, lacks = self.whole(tmp_path)
        after = contents()
        # The older database: way 11 not rated yet, way 10's older level still in force, the
        # junction at another level.
        Override.objects.filter(osm_way_id=11).delete()
        older = Override.objects.filter(osm_way_id=10, value__tier=4)
        older.update(superseded_by=older.get().pk)
        Override.objects.filter(osm_way_id=10).exclude(value__tier=4).delete()
        older.update(superseded_by=None, superseded_at=None)
        JunctionRater.objects.update(cross_stress=4)

        with rs.connect() as conn:
            assert rs.replace(conn, folder, private, lacks)["lacked"] == 0

        assert contents() == after
        assert self.lacking(lacks) == []

    def test_a_rating_the_set_lacks_stops_it_and_is_listed(self, ratings, tmp_path):
        folder, private, lacks = self.whole(tmp_path)
        old = timezone.now() - timedelta(days=9)
        road(77, approved_at=old)
        before = contents()

        with rs.connect() as conn, pytest.raises(rs.Refused, match="lacks 1 ratings"):
            rs.replace(conn, folder, private, lacks)

        assert contents() == before
        assert [row["row"]["osm_way_id"] for row in self.lacking(lacks)] == [77]
        said = StringIO()
        call_command(
            "ratings_set", "replace", str(folder), "--private", str(private),
            "--lacks", str(lacks), "--may-lack", "1", stdout=said,
        )  # fmt: skip
        assert "WARNING: 1 ratings that were here are gone, as allowed" in said.getvalue()
        assert not Override.objects.filter(osm_way_id=77).exists()

    def test_a_rating_withdrawn_before_the_set_is_not_missed(self, tmp_path):
        old = timezone.now() - timedelta(days=9)
        road(1), road(30, approved_at=old)
        detail = lao.retirement_detail(
            {"kind": "stress", "osm_way_id": 30, "value": VALUE}, "2026-11-13"
        )
        AuditLogEntry.objects.create(action="delete", model="override", detail=detail + "; a file")
        Override.objects.filter(osm_way_id=30).delete()
        folder, private, lacks = self.whole(tmp_path)
        road(30, approved_at=old)

        with rs.connect() as conn:
            assert rs.replace(conn, folder, private, lacks)["lacked"] == 0
        assert [o.osm_way_id for o in Override.objects.all()] == [1]

    def test_an_older_set_never_replaces_newer_ratings(self, ratings, tmp_path):
        folder, private, lacks = self.whole(tmp_path)
        JunctionRater.objects.update(loaded_at=timezone.now() + timedelta(seconds=2))
        before = contents()

        with rs.connect() as conn, pytest.raises(rs.Refused, match="core_junctionrater has a chan"):
            rs.replace(conn, folder, private, lacks)

        assert contents() == before

    @pytest.mark.parametrize("which", ["out/ratings-1", "private/ratings-1-private"])
    def test_a_damaged_or_missing_file_changes_nothing(self, ratings, tmp_path, which):
        folder, private, lacks = self.whole(tmp_path)
        before = contents()
        path = tmp_path / which / "core_junctionrater.jsonl.gz"
        whole = path.read_bytes()
        for damage in (lambda: path.write_bytes(whole[: len(whole) // 2]), path.unlink):
            damage()
            with rs.connect() as conn, pytest.raises(rs.Refused):
                rs.replace(conn, folder, private, lacks)
            assert contents() == before
