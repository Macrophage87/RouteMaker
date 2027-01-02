"""The 311 log (core.report_log; Stephen, 2026-10-20): the account's copy (GET and POST
/api/me/report311-log), its checks, and which 311 website takes a point (POST
/api/report311/where): DC from its own boundary, elsewhere the county or city Photon names. The
log keeps each entry's day and exact spot, never the time of day.
"""

from __future__ import annotations

import json
from datetime import date

import pytest
from django.db import connection
from test_accounts import addr, send, signed_in

from core import geocode, report_log
from core.models import Report311Log

db = pytest.mark.django_db(transaction=True)


def entry(**changes) -> dict:
    return {
        "id": "1a2b3c4d5e6f7a8b",
        "kind": "pothole",
        "lat": 38.9566,
        "lon": -77.0275,
        "place": "on Georgia Avenue Northwest",
        "note": "",
        "at": "2026-10-20",
        "changed": "2026-10-20",
        "where": "dc",
        "reported": None,
        **changes,
    }


class TestLogChecks:
    def test_a_good_log(self) -> None:
        assert report_log.log_problem([entry(), entry(id="b", where=None)]) is None
        assert report_log.log_problem([]) is None

    @pytest.mark.parametrize(
        "bad",
        [
            entry(id="no spaces"),
            entry(kind="graffiti"),
            entry(lat="38.9"),
            entry(lat=float("nan")),
            entry(lon=-200),
            entry(place="x" * 201),
            entry(note="x" * 501),
            entry(at="yesterday"),
            entry(where="atlantis"),
            entry(reported="soon"),
            entry(rev=-1),
            entry(rev=1.5),
            entry(rev=True),
            {**entry(), "secret": 1},
        ],
    )
    def test_a_bad_entry_is_refused(self, bad) -> None:
        assert report_log.log_problem([bad])

    def test_the_size_is_counted_in_utf8_bytes(self) -> None:
        # A note in another script counts its bytes, not the six of an escaped \\u for each.
        notes = [entry(id=f"e{n}", note="é" * 500) for n in range(100)]
        assert report_log.log_bytes(notes) < report_log.LOG_MAX_BYTES
        assert report_log.log_problem(notes) is None

    def test_the_cap_drops_the_oldest_archived_first(self) -> None:
        old = entry(id="old", at="2026-10-01T00:00:00.000Z", reported="2026-10-02T00:00:00.000Z")
        new = [
            entry(id=f"e{n}", at=f"2026-10-20T{n // 60:02d}:{n % 60:02d}:00.000Z")
            for n in range(report_log.ENTRIES_MAX)
        ]
        kept = report_log.cap_log([*new, old])
        assert len(kept) == report_log.ENTRIES_MAX and "old" not in {e["id"] for e in kept}

    def test_the_merge_keeps_a_website_and_takes_an_entry_with_no_changed_time(self) -> None:
        stored = [entry(id="a", where="moco")]
        incoming = [entry(id="a", where=None, changed=None, reported="2026-10-20")]
        merged = report_log.merge_logs(stored, incoming)
        assert merged[0]["where"] == "moco" and merged[0]["reported"] == "2026-10-20"
        assert report_log.cap_log([entry(id="b", at="2026-10-20T16:00:00"), entry(id="c")])

    def test_the_log_keeps_the_day_and_the_exact_spot_never_the_time_of_day(self) -> None:
        # An older page's entry: times, and an id that begins with the time it was made. 02:30
        # UTC on the 21st is 10:30 PM on the 20th in Washington, so its day is the 20th.
        timed = entry(
            id="mh2k3l4p-1a2b3c4d",
            at="2026-10-21T02:30:00.000Z",
            changed="2026-10-21T02:31:00.000Z",
            reported="2026-10-21T03:00:00.000Z",
        )
        [kept] = report_log.merge_logs([], [timed])
        assert kept == entry(
            id="1a2b3c4d", at="2026-10-20", changed="2026-10-20", reported="2026-10-20"
        )
        assert (kept["lat"], kept["lon"]) == (38.9566, -77.0275), "the spot stays exact"
        # An account's copy kept from before is cut the same way as it is merged.
        [again] = report_log.merge_logs([timed], [])
        assert again == kept
        assert report_log.day_of("2026-10-20") == "2026-10-20"
        assert report_log.today().isoformat() == report_log.day_of(
            report_log.datetime.now(report_log.UTC).isoformat()
        )

    def test_two_changes_on_one_day_the_one_with_more_changes_wins(self) -> None:
        # Days alone tie, so `rev` (a count of the entry's changes) says which is newer.
        logged = entry(id="a")
        checked = entry(id="a", reported="2026-10-20", rev=1)
        assert report_log.merge_logs([checked], [logged])[0]["reported"] == "2026-10-20"
        assert report_log.merge_logs([logged], [checked])[0]["reported"] == "2026-10-20"
        # The day comes first: an earlier day with more changes loses to a later day with fewer.
        early = entry(id="a", changed="2026-10-20", rev=5, note="early")
        late = entry(id="a", changed="2026-10-21", rev=1, note="late")
        assert report_log.merge_logs([early], [late])[0]["note"] == "late"
        assert report_log.merge_logs([late], [early])[0]["note"] == "late"

    def test_a_tie_on_day_and_rev_keeps_the_reported_copy_else_the_device_s(self) -> None:
        checked = entry(id="a", reported="2026-10-20", rev=1)
        noted = entry(id="a", note="deep", rev=1)
        # A check-off is never lost to a tie, from either side.
        assert report_log.merge_logs([checked], [noted])[0]["reported"] == "2026-10-20"
        assert report_log.merge_logs([noted], [checked])[0]["reported"] == "2026-10-20"
        # Both reported, or neither: the device's, as before.
        other = entry(id="a", note="shallow", rev=1)
        assert report_log.merge_logs([noted], [other])[0]["note"] == "shallow"

    def test_served_days_read_as_the_right_day_on_either_build(self) -> None:
        # Noon in Washington with its offset: the release before shows the right day (it reads
        # a bare day as midnight UTC, the evening before), and this release reads only the day.
        [out] = report_log.served([entry(reported="2026-12-01")])
        assert out["at"] == "2026-10-20T12:00:00-04:00"
        assert out["reported"] == "2026-12-01T12:00:00-05:00", "the offset of that day"
        assert report_log.day_of(out["at"]) == "2026-10-20"
        assert report_log.merge_logs([], [out])[0] == entry(reported="2026-12-01")

    def test_within_a_day_the_device_s_order_is_kept(self) -> None:
        stored = [entry(id="older")]
        incoming = [entry(id="newest"), entry(id="older")]
        assert [e["id"] for e in report_log.merge_logs(stored, incoming)] == ["newest", "older"]
        yesterday = entry(id="yesterday", at="2026-10-19", changed="2026-10-19")
        merged = report_log.merge_logs([entry(id="today")], [yesterday])
        assert [e["id"] for e in merged] == ["today", "yesterday"], "newest day first"

    def test_the_whole_log(self) -> None:
        assert report_log.log_problem({"entries": []})
        assert report_log.log_problem([entry(), entry()]) == "Two entries have the same id."
        many = [entry(id=f"e{n}") for n in range(report_log.ENTRIES_MAX + 1)]
        assert "at most" in report_log.log_problem(many)


class TestWhichSite:
    @pytest.mark.parametrize(
        ("state", "county", "city", "expected"),
        [
            ("District of Columbia", "", "Washington", "dc"),
            ("Maryland", "Montgomery County", "Bethesda", "moco"),
            ("Maryland", "Prince George’s County", "", "pg"),
            ("Maryland", "Baltimore County", "Towson", "baltimore-county"),
            ("Maryland", "Baltimore", "Baltimore", "baltimore-city"),
            ("Maryland", "", "Baltimore", "baltimore-city"),
            ("Maryland", "Calvert County", "", "calvert-county-md"),
            ("Maryland", "Saint Mary's County", "", "st-marys-county-md"),
            ("Maryland", "Wicomico County", "", "md"),
            ("Virginia", "Arlington County", "", "arlington"),
            ("Virginia", "Fairfax County", "Annandale", "va"),
            ("Virginia", "City of Fairfax", "Fairfax", "fairfax-city"),
            ("Virginia", "Alexandria", "Alexandria", "alexandria"),
            ("Virginia", "Falls Church", "", "falls-church"),
            ("Virginia", "Loudoun County", "Leesburg", "va"),
            ("Virginia", "Manassas Park", "", "manassas-park"),
            ("Virginia", "Henrico County", "", "henrico"),
            ("Pennsylvania", "Allegheny County", "Plum", "allegheny-county"),
            ("Pennsylvania", "Somerset County", "", "pa"),
            ("West Virginia", "Mineral County", "", "wv"),
            ("Florida", "Lee County", "", "lee-county"),
            ("Florida", "DeSoto County", "", "fl"),
            ("Florida", "", "Naples", "fl"),
            ("New Jersey", "Monmouth County", "Howell", "monmouth-county-nj"),
            ("New Jersey", "Hunterdon County", "", "nj"),
            ("New York", "Erie County", "", "erie-county-ny"),
            ("Pennsylvania", "Erie County", "", "pa"),
            ("New York", "Hamilton County", "", "ny"),
            ("Connecticut", "Litchfield County", "", "ct"),
            ("Rhode Island", "Washington County", "", "ri"),
            ("Massachusetts", "Franklin County", "", "ma"),
            ("Vermont", "Essex County", "", "vt"),
            ("New Hampshire", "Coos County", "", "nh"),
            ("Maine", "Aroostook County", "", "me"),
            ("North Carolina", "Wake County", "Raleigh", "nc"),
            ("South Carolina", "Greenville County", "", "greenville-county-sc"),
            ("South Carolina", "Aiken County", "", "sc"),
            ("Georgia", "DeKalb County", "", "dekalb-county"),
            ("Georgia", "Fulton County", "", "ga"),
            ("Florida", "Saint Johns County", "", "st-johns-county"),
            ("Florida", "St. Lucie County", "", "st-lucie-county"),
            ("Florida", "Monroe County", "", "monroe-county-fl"),
            ("Ohio", "Columbiana County", "", None),
        ],
    )
    def test_photon_s_names(self, state, county, city, expected) -> None:
        assert report_log.jurisdiction(state, county, city) == expected

    def test_dc_by_its_own_boundary_without_photon(self, monkeypatch) -> None:
        def no_photon(*_args, **_kwargs):
            raise AssertionError("DC needs no lookup")

        monkeypatch.setattr(geocode, "area", no_photon)
        assert report_log.where(38.9566, -77.0275, lang="en") == "dc"

    def test_elsewhere_from_photon(self, monkeypatch) -> None:
        monkeypatch.setattr(
            geocode,
            "area",
            lambda lat, lon, lang: {"state": "Maryland", "county": "Montgomery County", "city": ""},
        )
        assert report_log.where(38.9851, -77.0957, lang="en") == "moco"
        monkeypatch.setattr(geocode, "area", lambda lat, lon, lang: None)
        assert report_log.where(38.9851, -77.0957, lang="en") is None

    @pytest.mark.parametrize(
        ("lat", "lon", "expected"),
        [
            (37.5407, -77.4360, "richmond"),
            (39.4143, -77.4105, "frederick-city-md"),
            (38.9012, -77.2653, "vienna"),
            (40.4406, -79.9959, "pittsburgh"),
            (39.6295, -79.9559, "morgantown"),
            (26.1420, -81.7948, "naples"),
            (39.9524, -75.1636, "philadelphia"),
            (40.7484, -73.9857, "nyc"),
            (42.3601, -71.0589, "boston"),
            (42.8864, -78.8784, "buffalo"),
            (35.5951, -82.5515, "asheville"),
            (32.7765, -79.9311, "charleston-sc"),
            (33.9519, -83.3576, "athens-ga"),
            (33.4735, -81.9748, "augusta-ga"),
            (32.8407, -83.6324, "macon-ga"),
            (30.3322, -81.6557, "jacksonville-fl"),
            (24.5551, -81.7800, "key-west"),
            # Levittown is in the Town of Hempstead; Garden City, a village, keeps its own streets.
            (40.7259, -73.5143, "hempstead-town"),
            (40.7265, -73.6340, None),
            # Tysons has Vienna mailing addresses, and North Naples has Naples ones.
            (38.9187, -77.2311, None),
            (26.2540, -81.7600, None),
        ],
    )
    def test_a_town_by_its_own_outline(self, lat, lon, expected) -> None:
        assert report_log.town(lon, lat) == expected

    def test_a_town_comes_before_its_county_without_photon(self, monkeypatch) -> None:
        def no_photon(*_args, **_kwargs):
            raise AssertionError("a town needs no lookup")

        monkeypatch.setattr(geocode, "area", no_photon)
        assert report_log.where(39.6295, -79.9559, lang="en") == "morgantown"

    def test_the_page_has_the_same_sites(self) -> None:
        import re
        from pathlib import Path

        page = (
            Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib" / "report311Sites.ts"
        ).read_text()
        ids = re.findall(r'^  "?([a-z-]+)"?: \{ name:', page, re.M)
        assert len(ids) == len(set(ids))
        assert set(ids) == report_log.JURISDICTION_IDS - {"none"}


def test_every_map_area_has_its_311_websites() -> None:
    """The owner, 2026-12-21: "make sure that 311 is expanded to the relevant jurisdictions each
    time we expand the map" (docs/OPERATIONS.md, "When the map grows to a new area")."""
    import json

    from config.settings import JOINED_AREAS_DIR, KNOWN_COVERAGE_AREAS, KNOWN_JOINED_AREAS

    areas = {
        name: (report_log.AREA_STATES.get(name, ()), [box])
        for name, box in KNOWN_COVERAGE_AREAS.items()
    }
    for name in KNOWN_JOINED_AREAS:
        found = json.loads((JOINED_AREAS_DIR / f"{name}.json").read_text())
        areas[name] = (found["states"], found["boxes"])
    for name, (states, boxes) in areas.items():
        assert states, f"{name}: list its states in report_log.AREA_STATES"
        for state in states:
            assert state in report_log.STATE_NAMES.values(), f"{name}: {state} has no 311"
            assert state == "DC" or state in report_log.STATE_FALLBACK, f"{name}: {state}"
        assert any(
            west <= (w + e) / 2 <= east and south <= (s + n) / 2 <= north
            for _, (w, s, e, n), _ in report_log._towns()
            for west, south, east, north in boxes
        ), f"{name}: no town of its own (scripts/build_report311_towns.py)"


def where(client, lat: float, lon: float):
    return client.post(
        "/api/report311/where",
        data=json.dumps({"lat": lat, "lon": lon}),
        content_type="application/json",
        **addr(),
    )


@db
class TestWhereEndpoint:
    def test_an_id_and_nothing_kept(self, client, monkeypatch) -> None:
        monkeypatch.setattr(
            geocode,
            "area",
            lambda lat, lon, lang: {"state": "Virginia", "county": "Arlington County", "city": ""},
        )
        r = where(client, 38.88, -77.1)
        assert r.status_code == 200 and r.json() == {"where": "arlington"}
        r = where(client, 38.9566, -77.0275)
        assert r.json() == {"where": "dc"}
        # The point is never in the URL, where a server log would keep it.
        assert client.get("/api/report311/where?lat=38.88&lon=-77.1", **addr()).status_code == 405

    def test_outside_the_map_is_refused(self, client) -> None:
        assert where(client, 40.7, -74.0).status_code == 400

    def test_photon_down(self, client, monkeypatch) -> None:
        def down(*_args, **_kwargs):
            raise geocode.Unavailable("down")

        monkeypatch.setattr(geocode, "area", down)
        r = where(client, 38.98, -77.09)
        assert r.status_code == 502


@db
class TestAccountLog:
    def test_signed_out_is_refused(self, client) -> None:
        assert client.get("/api/me/report311-log", **addr()).status_code == 401

    def test_saved_and_read_back(self) -> None:
        client, user, csrf = signed_in()
        assert client.get("/api/me/report311-log", **addr()).json()["entries"] is None
        r = send(client, "post", "/api/me/report311-log", {"entries": [entry()]}, csrf)
        assert r.status_code == 200
        got = client.get("/api/me/report311-log", **addr()).json()["entries"]
        assert got == report_log.served([entry()])
        assert Report311Log.objects.get(user=user).entries == [entry()], "kept as days"

    def test_a_write_needs_the_csrf_token(self) -> None:
        client, user, _csrf = signed_in()
        r = send(client, "post", "/api/me/report311-log", {"entries": [entry()]}, None)
        assert r.status_code == 403
        assert not Report311Log.objects.filter(user=user).exists()

    def test_a_bad_log_is_refused(self) -> None:
        client, user, csrf = signed_in()
        r = send(client, "post", "/api/me/report311-log", {"entries": [entry(kind="x")]}, csrf)
        assert r.status_code == 400 and r.json()["error"]
        assert not Report311Log.objects.filter(user=user).exists()

    def test_another_account_sees_only_its_own(self) -> None:
        owner, _u, csrf = signed_in()
        send(owner, "post", "/api/me/report311-log", {"entries": [entry()]}, csrf)
        other, _o, _c = signed_in()
        assert other.get("/api/me/report311-log", **addr()).json()["entries"] is None

    def test_each_account_has_its_own_owner_tag(self) -> None:
        # The page keeps the tag with its copy, and never merges one account's copy into another's.
        one, _u, _c = signed_in()
        two, _o, _c2 = signed_in()
        a = one.get("/api/me/report311-log", **addr()).json()["owner"]
        assert a == one.get("/api/me/report311-log", **addr()).json()["owner"]
        assert a != two.get("/api/me/report311-log", **addr()).json()["owner"]
        assert len(a) == 24

    def test_a_save_merges_by_entry_so_an_old_copy_drops_nothing(self) -> None:
        client, user, csrf = signed_in()
        pothole = entry(id="pothole-1")
        five, six = "2026-10-21", "2026-10-22"
        tree = entry(id="tree-1", kind="tree", at=five, changed=five)
        send(client, "post", "/api/me/report311-log", {"entries": [pothole]}, csrf)
        # The phone logs a tree; then a desktop with only the pothole checks the pothole off.
        send(client, "post", "/api/me/report311-log", {"entries": [tree, pothole]}, csrf)
        done = entry(id="pothole-1", reported=six, changed=six, rev=1)
        r = send(client, "post", "/api/me/report311-log", {"entries": [done]}, csrf)
        assert r.status_code == 200
        kept = Report311Log.objects.get(user=user).entries
        assert [e["id"] for e in kept] == ["tree-1", "pothole-1"]
        assert kept[1]["reported"] == six
        assert r.json()["entries"] == report_log.served(kept)
        # An older change does not undo a newer one.
        send(client, "post", "/api/me/report311-log", {"entries": [pothole]}, csrf)
        assert Report311Log.objects.get(user=user).entries[1]["reported"] == six

    def test_a_save_keeps_days_only_whatever_the_page_sent(self) -> None:
        client, user, csrf = signed_in()
        timed = entry(id="mh2k3l4p-1a2b3c4d", at="2026-10-20T16:00:00.000Z")
        r = send(client, "post", "/api/me/report311-log", {"entries": [timed]}, csrf)
        assert r.status_code == 200
        row = Report311Log.objects.get(user=user)
        assert row.entries == [entry(id="1a2b3c4d")]
        assert row.updated_at == report_log.today(), "the row's last save is a day too"
        assert r.json()["updated_at"] == report_log.today().isoformat()

    def test_a_read_cuts_times_an_older_api_saved(self) -> None:
        client, user, _csrf = signed_in()
        timed = entry(id="mh2k3l4p-1a2b3c4d", at="2026-10-21T02:30:00.000Z")
        Report311Log.objects.create(user=user, entries=[timed])
        got = client.get("/api/me/report311-log", **addr()).json()["entries"]
        assert got == report_log.served([entry(id="1a2b3c4d")])
        assert Report311Log.objects.get(user=user).entries == [entry(id="1a2b3c4d")]

    def test_it_goes_with_the_account(self) -> None:
        client, user, csrf = signed_in()
        send(client, "post", "/api/me/report311-log", {"entries": [entry()]}, csrf)
        user.is_deleted = True
        user.save()
        assert not Report311Log.objects.filter(user=user).exists()


BEFORE = "0051_connector_draft_grant"


def migrate_core(target: str | None) -> None:
    """Migrate `core` to `target`, or back to its head when `target` is None."""
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    if target is None:
        executor.migrate(executor.loader.graph.leaf_nodes("core"))
    else:
        executor.migrate([("core", target)])


@db
def test_the_logs_already_kept_are_cut_to_their_days_and_going_back_keeps_the_days() -> None:
    _client, user, _csrf = signed_in()
    timed = entry(
        id="mh2k3l4p-1a2b3c4d",
        at="2026-10-21T02:30:00.000Z",
        changed="2026-10-21T02:31:00.000Z",
        reported="2026-10-21T03:00:00.000Z",
    )
    days = entry(id="1a2b3c4d", at="2026-10-20", changed="2026-10-20", reported="2026-10-20")
    try:
        migrate_core(BEFORE)
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO report311_log (user_id, entries, updated_at)"
                " VALUES (%s, %s::jsonb, %s)",
                [user.pk, json.dumps([timed]), "2026-10-21T02:31:00+00:00"],
            )
        migrate_core(None)
        row = Report311Log.objects.get(user=user)
        assert row.entries == [days]
        assert row.updated_at == date(2026, 10, 20), "the day in Washington"
        # Back to the release before: the column is a time again, and the entries stay days.
        migrate_core(BEFORE)
        with connection.cursor() as cursor:
            cursor.execute("SELECT entries FROM report311_log WHERE user_id = %s", [user.pk])
            [(kept,)] = cursor.fetchall()
        assert (json.loads(kept) if isinstance(kept, str) else kept) == [days]
    finally:
        migrate_core(None)
