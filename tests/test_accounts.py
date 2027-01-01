"""Saved settings and saved routes (v0.7.0 plan, "Discord sign-in on, with saved settings and
routes"): GET and POST /api/me/settings, and /api/me/routes (list, save, read, rename, delete).

The rider's own and nobody else's: signed out is 401, a write needs the CSRF token a read sets,
a saved route keeps its line exactly as sent, there are at most 200 per account, another
account's route is not found, and both go with the account.
"""

from __future__ import annotations

import json
from datetime import timedelta
from itertools import count
from pathlib import Path

import pytest
from django.test import Client
from django.utils import timezone

from core import accounts
from core.models import AccountSettings, SavedRoute, SavedRouteVersion, Session, User

db = pytest.mark.django_db
# A real planner answer (test_route_api's standard route): a kept answer is read as RouteOut.
ANSWER = json.loads((Path(__file__).parent / "data" / "route_answer.json").read_text())

_ids = count(93000)
_clients = count(10)

LINE = [[-77.03651, 38.89768, 12.5], [-77.03012, 38.90011, 14.0], [-77.02101, 38.90455, 16.25]]
INPUTS = {
    "hash": "#p=-77.03651,38.89768;-77.02101,38.90455&preset=default&v=2",
    "points": [[-77.03651, 38.89768], [-77.02101, 38.90455]],
    "preset": "default",
    "dials": {"stress": 70, "hills": 0},
}


def addr() -> dict:
    return {"HTTP_X_FORWARDED_FOR": f"198.51.100.{next(_clients) % 250}"}


def make_user(**fields) -> User:
    return User.objects.create(discord_user_id=next(_ids), **fields)


def signed_in(user: User | None = None) -> tuple[Client, User, str]:
    user = user or make_user()
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)
    now = timezone.now()
    Session.objects.create(
        session_key=client.session.session_key,
        user=user,
        issued_epoch=user.session_epoch,
        created_at=now,
        last_seen_at=now,
    )
    read = client.get("/api/me/settings", **addr())
    assert read.status_code == 200
    return client, user, client.cookies["csrftoken"].value


def send(client: Client, method: str, url: str, payload, csrf: str | None):
    extra = {"HTTP_X_CSRFTOKEN": csrf} if csrf else {}
    return getattr(client, method)(
        url, data=json.dumps(payload), content_type="application/json", **extra, **addr()
    )


def route_body(**changes) -> dict:
    return {
        "name": "Lincoln Memorial to Logan Circle",
        "source": "plan",
        "line": LINE,
        "distance_m": 1520.4,
        "inputs": INPUTS,
        "answer": {**ANSWER, "distance_m": 1520.4},
        **changes,
    }


@db
class TestSettings:
    def test_signed_out_is_401(self, client) -> None:
        assert client.get("/api/me/settings", **addr()).status_code == 401
        r = client.post("/api/me/settings", data="{}", content_type="application/json", **addr())
        assert r.status_code in (401, 403)

    def test_an_empty_account_has_none_and_a_save_is_read_back(self) -> None:
        client, user, csrf = signed_in()
        assert client.get("/api/me/settings", **addr()).json()["settings"] is None
        doc = {"v": 1, "plan": "#preset=group-ride&v=2&s=80", "topo": True, "climbs": False}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200 and r.json()["settings"] == doc
        assert r["Cache-Control"] == "no-store"
        assert AccountSettings.objects.get(user=user).data == doc

    def test_favorite_ride_types_are_kept(self) -> None:
        client, user, csrf = signed_in()
        doc = {"v": 1, "favorites": ["cargo", "gravel"]}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200
        assert AccountSettings.objects.get(user=user).data == doc

    def test_own_ride_types_are_kept_and_checked(self) -> None:
        # The owner, 2026-11-21: "Let people save and name their own configuration dials."
        client, user, csrf = signed_in()
        own = [{"id": "a1b2", "name": "Saturday coffee", "plan": "#preset=fast&s=40&waits=3"}]
        doc = {"v": 1, "own": own, "goOwn": "a1b2"}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200
        assert AccountSettings.objects.get(user=user).data == doc
        for bad in (
            [{"id": "a1", "name": "x", "plan": "#preset=fast&q=1,2"}],  # a route's points
            [{"id": "A!", "name": "x", "plan": "#preset=fast"}],
            # nothing that names a place (#1385 review)
            [{"id": "a1", "name": "x", "plan": "#preset=fast&via=1,2"}],
            [{"id": "a1", "name": "x", "plan": "#preset=fast&line=abc"}],
            [{"id": "a1", "name": "x", "plan": "#preset=fast&sn=Home"}],
            [{"id": "a1", "name": "x", "plan": "#preset=fast&nt=hi"}],
            [{"id": "a1", "name": "", "plan": "#preset=fast"}],
            [{"id": "a1", "name": "   ", "plan": "#preset=fast"}],
            [{"id": "a1", "name": "x", "plan": "#preset=fast", "extra": 1}],
            [{"id": "a1", "name": "x", "plan": "#preset=fast"}] * 2,
        ):
            r = send(client, "post", "/api/me/settings", {"settings": {"v": 1, "own": bad}}, csrf)
            assert r.status_code == 400, bad

    def test_saved_maps_are_kept_and_checked(self) -> None:
        # The owner, 2026-12-26: layer presets "with the options to set your own".
        client, user, csrf = signed_in()
        layers = {"stress": True, "water": False, "a_later_layer": True}
        doc = {"v": 1, "maps": [{"id": "a1b2", "name": "Sunday training", "layers": layers}]}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200
        assert AccountSettings.objects.get(user=user).data == doc
        good = {"id": "a1", "name": "x", "layers": layers}
        for bad in (
            {"id": "a1"},
            [{**good, "id": "A!"}],
            [{**good, "name": "  "}],
            [{**good, "name": "x" * 41}],
            [{**good, "layers": {}}],
            [{**good, "layers": ["stress"]}],
            [{**good, "layers": {"stress": 1}}],
            [{**good, "layers": {"a place, 38.9": True}}],
            [{**good, "layers": {f"l{i}": True for i in range(41)}}],
            [{**good, "extra": 1}],
            [good, good],
            [{**good, "id": f"a{i}"} for i in range(11)],
        ):
            r = send(client, "post", "/api/me/settings", {"settings": {"v": 1, "maps": bad}}, csrf)
            assert r.status_code == 400, bad

    def test_a_ride_types_own_layers_are_kept_and_checked(self) -> None:
        # The owner, 2026-12-27: "allow the user to save those defaults for the specific ride type".
        client, user, csrf = signed_in()
        gravel = {"topo": True, "water": False, "a_later_layer": True}
        for rides in ({"gravel": gravel, "walk-transit": gravel}, {}):
            doc = {"v": 1, "rideLayers": rides}
            r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
            assert r.status_code == 200
            assert AccountSettings.objects.get(user=user).data == doc
        for bad in (
            ["gravel"],
            {"gravel": True},
            {"gravel": {}},
            {"gravel": {"topo": 1}},
            {"gravel": {"a place, 38.9": True}},
            {"gravel": {f"l{i}": True for i in range(41)}},
            {"A place": gravel},
            {"x" * 33: gravel},
            {f"t{i}": gravel for i in range(33)},
        ):
            doc = {"v": 1, "rideLayers": bad}
            r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
            assert r.status_code == 400, bad

    def test_the_rider_and_bike_weight_is_kept(self) -> None:
        # The owner, 2026-10-19: "Weight should be retained for signed in users".
        client, user, csrf = signed_in()
        weight = {
            "name": "My weight",
            "totalKg": 93.4,
            "parts": {"riderKg": 78.4, "bikeKg": 15, "cargoKg": 0},
            "setAt": 1760000000000,
        }
        doc = {"v": 1, "weight": weight}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200
        assert AccountSettings.objects.get(user=user).data == doc
        assert client.get("/api/me/settings").json()["settings"]["weight"] == weight

    def test_a_refused_weight_is_not_echoed(self) -> None:
        client, _user, csrf = signed_in()
        doc = {"v": 1, "weight": {"totalKg": 4321}}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 400
        assert "4321" not in r.content.decode()

    @pytest.mark.parametrize("speed", [6, 18, None])
    def test_the_riding_speed_is_kept(self, speed) -> None:
        # The owner, 2026-10-27: fast riders "override the speed as an advanced feature".
        client, user, csrf = signed_in()
        doc = {"v": 1, "speed": speed}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200
        assert AccountSettings.objects.get(user=user).data == doc

    @pytest.mark.parametrize("speed", [5, 31, 18.5, "18", True])
    def test_a_riding_speed_off_the_picker_is_refused(self, speed) -> None:
        client, _user, csrf = signed_in()
        r = send(client, "post", "/api/me/settings", {"settings": {"v": 1, "speed": speed}}, csrf)
        assert r.status_code == 400

    def test_a_riding_speed_per_ride_type_is_kept(self) -> None:
        client, user, csrf = signed_in()
        doc = {
            "v": 1,
            "speed": 18,
            "speeds": {"road-bike": 20, "cargo": None, "bike-transit:ebike": 15},
        }
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200
        assert AccountSettings.objects.get(user=user).data == doc

    @pytest.mark.parametrize(
        "speeds", [{"cargo": 31}, {"cargo": True}, {"Road Bike": 18}, [18], 18]
    )
    def test_a_riding_speed_per_ride_type_out_of_form_is_refused(self, speeds) -> None:
        client, _user, csrf = signed_in()
        doc = {"v": 1, "speeds": speeds}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 400

    @pytest.mark.parametrize("units", ["us", "metric"])
    def test_the_units_choice_is_kept(self, units) -> None:
        # The owner, 2026-11-03: "have a metric mode in settings".
        client, user, csrf = signed_in()
        doc = {"v": 1, "units": units}
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 200
        assert AccountSettings.objects.get(user=user).data == doc

    @pytest.mark.parametrize("units", ["imperial", "km", 1, True, ["metric"]])
    def test_units_off_the_picker_are_refused(self, units) -> None:
        client, _user, csrf = signed_in()
        r = send(client, "post", "/api/me/settings", {"settings": {"v": 1, "units": units}}, csrf)
        assert r.status_code == 400

    def test_last_write_wins(self) -> None:
        client, user, csrf = signed_in()
        send(client, "post", "/api/me/settings", {"settings": {"v": 1, "topo": True}}, csrf)
        send(client, "post", "/api/me/settings", {"settings": {"v": 1, "topo": False}}, csrf)
        assert AccountSettings.objects.get(user=user).data == {"v": 1, "topo": False}
        assert AccountSettings.objects.filter(user=user).count() == 1

    def test_a_write_needs_the_csrf_token(self) -> None:
        client, _user, _csrf = signed_in()
        r = send(client, "post", "/api/me/settings", {"settings": {"v": 1}}, None)
        assert r.status_code == 403

    @pytest.mark.parametrize(
        "doc",
        [
            [],
            {"home": {"lon": -77.0, "lat": 38.9}},
            {"v": 1, "plan": "#p=-77.0,38.9;-77.1,38.8&preset=default"},
            {"v": 1, "plan": "#q=nmm2OwmttHqrFtwB&preset=default"},
            {"v": 1, "plan": "preset=default&q=nmm2OwmttHqrFtwB"},
            {"v": 1, "sections": {"a": {"b": {"c": {"d": 1}}}}},
            {"v": 1, "weight": {"total_kg": 80}},
            {"v": 1, "weight": 80},
            {"v": 1, "weight": {"totalKg": 10}},
            {"v": 1, "weight": {"totalKg": 701}},
            {"v": 1, "weight": {"totalKg": True}},
            {"v": 1, "weight": {"totalKg": 80, "parts": {"riderKg": 80}}},
            {"v": 1, "weight": {"totalKg": 80, "name": "x" * 500}},
            {"v": 1, "bikeshare": {"name": "x" * (accounts.SETTINGS_MAX_BYTES + 1)}},
            {"v": 1, "favorites": "cargo"},
            {"v": 1, "favorites": [{"id": "cargo"}]},
            {"v": 1, "favorites": ["cargo", "cargo"]},
            {"v": 1, "favorites": ["cargo"] * (accounts.FAVORITES_MAX + 1)},
        ],
    )
    def test_only_the_planner_s_own_settings_are_kept(self, doc) -> None:
        client, user, csrf = signed_in()
        r = send(client, "post", "/api/me/settings", {"settings": doc}, csrf)
        assert r.status_code == 400
        assert not AccountSettings.objects.filter(user=user).exists()

    @pytest.mark.parametrize(
        "raw",
        [
            '{"settings": {"v": 1, "dials": {"stress": NaN}}}',
            '{"settings": {"v": 1, "topo": true, "plan": "#p\\u0000"}}',
        ],
    )
    def test_nan_or_nul_in_the_body_is_a_400_not_a_500(self, raw) -> None:
        client, user, csrf = signed_in()
        r = client.post(
            "/api/me/settings",
            data=raw,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            **addr(),
        )
        assert r.status_code == 400, r.content
        assert not AccountSettings.objects.filter(user=user).exists()


@db
class TestRoutes:
    def test_signed_out_is_401(self, client) -> None:
        assert client.get("/api/me/routes", **addr()).status_code == 401
        assert client.get("/api/me/routes/1", **addr()).status_code == 401

    def test_signed_out_says_so_and_not_my_go(self, client) -> None:
        """My routes shows the server's words as written, so a save after the sign-in ran out
        must not talk about My Go."""
        answer = client.get("/api/me/routes", **addr()).json()
        assert answer["code"] == "signed_out"
        assert answer["error"] == "You are signed out. Sign in, then try again."

    def test_a_route_is_kept_verbatim_and_read_back(self) -> None:
        client, user, csrf = signed_in()
        r = send(client, "post", "/api/me/routes", route_body(), csrf)
        assert r.status_code == 201
        rid = r.json()["id"]
        listed = client.get("/api/me/routes", **addr()).json()
        assert listed["max"] == 200
        assert [x["name"] for x in listed["routes"]] == ["Lincoln Memorial to Logan Circle"]
        assert "line" not in listed["routes"][0]
        full = client.get(f"/api/me/routes/{rid}", **addr()).json()
        # The exact line, elevations and all: nothing is rounded or re-planned.
        assert full["line"] == LINE
        assert full["inputs"] == INPUTS
        assert full["answer"]["distance_m"] == 1520.4
        assert full["preset"] == "default"

    def test_a_gpx_line_is_kept_verbatim_without_an_answer(self) -> None:
        client, _user, csrf = signed_in()
        # A GPX track may run outside the map's area in part; it is kept as the file had it.
        line = [[-80.5, 40.0], *LINE]
        text = '<?xml version="1.0"?>\n<gpx version="1.1"><trk><trkseg/></trk></gpx>\n'
        body = route_body(source="gpx", line=line, answer=None, name="Mass Ride", gpx=text)
        r = send(client, "post", "/api/me/routes", body, csrf)
        assert r.status_code == 201
        full = client.get(f"/api/me/routes/{r.json()['id']}", **addr()).json()
        assert full["line"] == line and full["source"] == "gpx" and full["answer"] is None
        # The file's own text, byte for byte, for a verbatim export.
        assert full["gpx"] == text
        refused = send(
            client, "post", "/api/me/routes", route_body(source="gpx", gpx=text, answer=[1]), csrf
        )
        assert refused.status_code == 400

    def test_the_list_leaves_the_heavy_fields_in_the_database(self) -> None:
        """A route's GPX may be 4 MB and an account keeps 200: listing names reads none of them."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        client, _user, csrf = signed_in()
        text = '<?xml version="1.0"?>\n<gpx version="1.1"><trk><trkseg/></trk></gpx>\n'
        send(
            client, "post", "/api/me/routes", route_body(source="gpx", gpx=text, answer=None), csrf
        )
        with CaptureQueriesContext(connection) as queries:
            listed = client.get("/api/me/routes", **addr()).json()["routes"]
        assert [r["source"] for r in listed] == ["gpx"]
        read = [q["sql"] for q in queries if '"saved_route"' in q["sql"]]
        assert read and not any(
            f'"saved_route"."{field}"' in sql for sql in read for field in ("gpx", "line", "answer")
        ), read

    @pytest.mark.parametrize(
        ("preset", "dials", "ebike"),
        [
            ("bike-transit", {"assist": True}, True),
            ("bikeshare-transit", {"bike": "ebike"}, True),
            ("bikeshare", {"bike": "classic"}, False),
            ("bike-transit", {"assist": False}, False),
        ],
    )
    def test_the_list_says_a_route_was_planned_on_an_ebike(self, preset, dials, ebike) -> None:
        client, _user, csrf = signed_in()
        inputs = {**INPUTS, "preset": preset, "dials": dials}
        r = send(client, "post", "/api/me/routes", route_body(inputs=inputs), csrf)
        assert r.status_code == 201, r.content
        [row] = client.get("/api/me/routes", **addr()).json()["routes"]
        assert (row["preset"], row["ebike"]) == (preset, ebike)

    def test_a_gpx_file_keeps_the_route_shown_for_it(self) -> None:
        # v0.9.0, "share the exact route": saved with the route shown for it, the file reopens
        # as that line (followed exactly here), not followed again.
        client, _user, csrf = signed_in()
        text = '<?xml version="1.0"?>\n<gpx version="1.1"><trk><trkseg/></trk></gpx>\n'
        body = route_body(source="gpx", name="Parade", gpx=text)
        body["answer"] = {**body["answer"], "follows_file": True, "follows_exactly": True}
        r = send(client, "post", "/api/me/routes", body, csrf)
        assert r.status_code == 201
        full = client.get(f"/api/me/routes/{r.json()['id']}", **addr()).json()
        assert full["gpx"] == text and full["answer"]["follows_exactly"] is True

    @pytest.mark.parametrize(
        "changes",
        [
            {"name": ""},
            {"name": "x" * 121},
            {"line": [[-77.0, 38.9]]},
            {"line": [[-80.5, 40.0], [-80.6, 40.1]]},
            {"line": [[-77.0, "38.9"], [-77.1, 38.8]]},
            {"distance_m": 0},
            {"inputs": {"points": [[-77.0, 38.9]] * 201}},
            {"inputs": {"secret": 1}},
            {"source": "strava"},
        ],
    )
    def test_a_bad_save_is_refused(self, changes) -> None:
        client, user, csrf = signed_in()
        r = send(client, "post", "/api/me/routes", route_body(**changes), csrf)
        assert r.status_code == 400 and r.json()["error"]
        assert not SavedRoute.objects.filter(user=user).exists()

    def test_at_most_200_per_account(self) -> None:
        client, user, csrf = signed_in()
        SavedRoute.objects.bulk_create(
            SavedRoute(user=user, name=f"r{i}", line=LINE, distance_m=1.0, inputs={})
            for i in range(SavedRoute.MAX_PER_ACCOUNT)
        )
        r = send(client, "post", "/api/me/routes", route_body(), csrf)
        assert r.status_code == 409 and r.json()["code"] == "full"
        assert "200" in r.json()["error"]
        assert SavedRoute.objects.filter(user=user).count() == SavedRoute.MAX_PER_ACCOUNT

    def test_a_file_added_from_load_route_never_deletes_an_archived_route(self) -> None:
        """Add GPX sends several files one by one: the account may fill up on another device."""
        client, user, csrf = signed_in()
        SavedRoute.objects.bulk_create(
            SavedRoute(
                user=user,
                name=f"r{i}",
                line=LINE,
                distance_m=1.0,
                inputs={},
                archived_at=timezone.now(),
            )
            for i in range(SavedRoute.MAX_PER_ACCOUNT)
        )
        before = set(SavedRoute.objects.values_list("pk", flat=True))
        body = route_body(keep_archived=True)
        r = send(client, "post", "/api/me/routes", body, csrf)
        assert r.status_code == 409 and r.json()["code"] == "full"
        assert set(SavedRoute.objects.values_list("pk", flat=True)) == before
        r = send(client, "post", "/api/me/routes", route_body(keep_archived="yes"), csrf)
        assert r.status_code == 400 and r.json()["field"] == "keep_archived"
        # Room again: saved, and nothing said to be deleted.
        SavedRoute.objects.filter(pk=min(before)).delete()
        r = send(client, "post", "/api/me/routes", body, csrf)
        assert r.status_code == 201 and "made_room" not in r.json()

    def test_a_full_account_makes_room_from_the_archive_longest_archived_first(self) -> None:
        """The owner, 2026-11-07: "Archived routes are deleted first, longest time in archive
        first." Before, a save at the cap was always refused."""
        client, user, csrf = signed_in()
        SavedRoute.objects.bulk_create(
            SavedRoute(user=user, name=f"r{i}", line=LINE, distance_m=1.0, inputs={})
            for i in range(SavedRoute.MAX_PER_ACCOUNT)
        )
        rows = list(SavedRoute.objects.filter(user=user).order_by("pk"))
        now = timezone.now()
        SavedRoute.objects.filter(pk=rows[5].pk).update(archived_at=now - timedelta(days=3))
        SavedRoute.objects.filter(pk=rows[9].pk).update(archived_at=now - timedelta(days=30))
        r = send(client, "post", "/api/me/routes", route_body(), csrf)
        assert r.status_code == 201, r.json()
        assert r.json()["made_room"] == {"id": rows[9].pk, "name": "r9"}
        assert SavedRoute.objects.filter(user=user).count() == SavedRoute.MAX_PER_ACCOUNT
        assert not SavedRoute.objects.filter(pk=rows[9].pk).exists()  # archived 30 days ago
        assert SavedRoute.objects.filter(pk=rows[5].pk).exists()
        # Nothing archived but the route just archived-for: refused as before, nothing deleted.
        SavedRoute.objects.filter(pk=rows[5].pk).update(archived_at=None)
        r = send(client, "post", "/api/me/routes", route_body(), csrf)
        assert r.status_code == 409 and r.json()["code"] == "full"
        assert "Archive or delete" in r.json()["error"]

    def test_a_full_account_with_nothing_archived_proposes_the_route_unopened_longest(
        self,
    ) -> None:
        """The owner, 2026-11-07: "at 200 routes, then propose deleting the route that has the
        longest time since last open or creation"; it goes only once the rider agrees."""
        client, user, csrf = signed_in()
        SavedRoute.objects.bulk_create(
            SavedRoute(user=user, name=f"r{i}", line=LINE, distance_m=1.0, inputs={})
            for i in range(SavedRoute.MAX_PER_ACCOUNT)
        )
        rows = list(SavedRoute.objects.filter(user=user).order_by("pk"))
        now = timezone.now()
        # Every route opened lately but two: one never opened, saved 40 days ago, and one last
        # opened 60 days ago, which is the longest.
        SavedRoute.objects.filter(user=user).update(opened_at=now)
        SavedRoute.objects.filter(pk=rows[3].pk).update(
            opened_at=None, created_at=now - timedelta(days=40)
        )
        SavedRoute.objects.filter(pk=rows[7].pk).update(opened_at=now - timedelta(days=60))
        r = send(client, "post", "/api/me/routes", route_body(), csrf)
        assert r.status_code == 409 and r.json()["code"] == "full"
        assert r.json()["propose"]["id"] == rows[7].pk
        assert SavedRoute.objects.filter(user=user).count() == SavedRoute.MAX_PER_ACCOUNT
        # Opening it makes the never-opened one the proposal.
        assert client.get(f"/api/me/routes/{rows[7].pk}", **addr()).status_code == 200
        assert SavedRoute.objects.get(pk=rows[7].pk).opened_at > now
        r = send(client, "post", "/api/me/routes", route_body(), csrf)
        assert r.json()["propose"]["id"] == rows[3].pk
        assert r.json()["propose"]["opened_at"] is None
        # Agreed: that route goes and this one is saved.
        r = send(client, "post", "/api/me/routes", route_body(make_room=rows[3].pk), csrf)
        assert r.status_code == 201
        assert not SavedRoute.objects.filter(pk=rows[3].pk).exists()
        # Another account's route makes no room.
        other, _o, other_csrf = signed_in()
        mine = SavedRoute.objects.filter(user=user).first().pk
        send(other, "post", "/api/me/routes", route_body(make_room=mine), other_csrf)
        assert SavedRoute.objects.filter(pk=mine).exists()

    def test_tags_are_kept_tidy_and_changed_alone(self) -> None:
        client, _user, csrf = signed_in()
        body = route_body(tags=[" Gravel  loop ", "gravel loop", "", "Commute"])
        r = send(client, "post", "/api/me/routes", body, csrf)
        assert r.status_code == 201 and r.json()["tags"] == ["Gravel loop", "Commute"]
        rid = r.json()["id"]
        r = send(client, "patch", f"/api/me/routes/{rid}", {"tags": ["Trail"]}, csrf)
        assert r.status_code == 200 and r.json()["tags"] == ["Trail"]
        assert r.json()["name"] == "Lincoln Memorial to Logan Circle"
        # Saved again without tags keeps them; with tags replaces them.
        assert saved_again(client, csrf, rid, distance_m=1700.0).json()["tags"] == ["Trail"]
        assert saved_again(client, csrf, rid, tags=["Loop"]).json()["tags"] == ["Loop"]

    @pytest.mark.parametrize(
        "tags", ["Loop", [1], ["x" * 31], [f"t{i}" for i in range(SavedRoute.TAGS_MAX + 1)]]
    )
    def test_bad_tags_are_refused(self, tags) -> None:
        client, user, csrf = signed_in()
        r = send(client, "post", "/api/me/routes", route_body(tags=tags), csrf)
        assert r.status_code == 400 and r.json()["field"] == "tags"
        assert not SavedRoute.objects.filter(user=user).exists()

    def test_archive_and_restore(self) -> None:
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        r = send(client, "patch", f"/api/me/routes/{rid}", {"archived": True}, csrf)
        assert r.status_code == 200 and r.json()["archived_at"]
        listed = client.get("/api/me/routes", **addr()).json()["routes"]
        assert listed[0]["archived_at"] == r.json()["archived_at"]
        r = send(client, "patch", f"/api/me/routes/{rid}", {"archived": False}, csrf)
        assert r.json()["archived_at"] is None
        for bad in ({"archived": "yes"}, {}, {"colour": "red"}):
            assert send(client, "patch", f"/api/me/routes/{rid}", bad, csrf).status_code == 400

    def test_a_route_saved_to_replace_another_archives_it(self) -> None:
        client, _user, csrf = signed_in()
        old = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        r = send(client, "post", "/api/me/routes", route_body(name="New", replaces=old), csrf)
        assert r.status_code == 201
        row = SavedRoute.objects.get(pk=old)
        assert row.archived_at is not None and row.replaced_by_id == r.json()["id"]
        # Restored, it forgets what replaced it; another account's route is not one to replace.
        send(client, "patch", f"/api/me/routes/{old}", {"archived": False}, csrf)
        assert SavedRoute.objects.get(pk=old).replaced_by_id is None
        other, _o, other_csrf = signed_in()
        r = send(other, "post", "/api/me/routes", route_body(replaces=old), other_csrf)
        assert r.status_code == 404 and SavedRoute.objects.get(pk=old).archived_at is None

    def test_a_route_another_replaced_can_be_deleted_by_sql_alone(self) -> None:
        """The release before knows nothing of replaced_by: its delete must not fail on it, so
        the database sets it null too (0057), not only Django."""
        from django.db import connection

        client, _user, csrf = signed_in()
        old = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        new = send(client, "post", "/api/me/routes", route_body(replaces=old), csrf).json()["id"]
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM saved_route WHERE id = %s", [new])
        assert SavedRoute.objects.get(pk=old).replaced_by_id is None

    def test_rename_and_delete(self) -> None:
        client, user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        r = send(client, "patch", f"/api/me/routes/{rid}", {"name": "  Commute  "}, csrf)
        assert r.status_code == 200 and r.json()["name"] == "Commute"
        assert SavedRoute.objects.get(pk=rid).line == LINE
        r = client.delete(f"/api/me/routes/{rid}", HTTP_X_CSRFTOKEN=csrf, **addr())
        assert r.status_code == 200
        assert not SavedRoute.objects.filter(user=user).exists()

    def test_another_account_s_route_is_not_found(self) -> None:
        owner, _u, csrf = signed_in()
        rid = send(owner, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        other, _o, other_csrf = signed_in()
        assert other.get(f"/api/me/routes/{rid}", **addr()).status_code == 404
        assert (
            send(other, "patch", f"/api/me/routes/{rid}", {"name": "x"}, other_csrf).status_code
            == 404
        )
        r = other.delete(f"/api/me/routes/{rid}", HTTP_X_CSRFTOKEN=other_csrf, **addr())
        assert r.status_code == 404
        assert other.get("/api/me/routes", **addr()).json()["routes"] == []
        assert SavedRoute.objects.filter(pk=rid).exists()


@db
def test_settings_and_routes_go_with_the_account() -> None:
    client, user, csrf = signed_in()
    send(client, "post", "/api/me/settings", {"settings": {"v": 1, "topo": True}}, csrf)
    send(client, "post", "/api/me/routes", route_body(), csrf)
    user.is_deleted = True
    user.save()
    assert not AccountSettings.objects.filter(user=user).exists()
    assert not SavedRoute.objects.filter(user=user).exists()


# Saved-route versions: a route saved again with changes (`version_of`) keeps what it was, up to
# 20 per route, and the owner lists them and restores one; another account cannot.
MOVED = {
    **INPUTS,
    "points": [[-77.03651, 38.89768], [-77.0300, 38.9000], [-77.02101, 38.90455]],
}


def saved_again(client, csrf, rid: int, **changes):
    return send(client, "post", "/api/me/routes", route_body(version_of=rid, **changes), csrf)


@db
class TestRouteVersions:
    def test_saving_again_with_changes_keeps_the_previous_version(self) -> None:
        client, user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        line = [*LINE, [-77.019, 38.905]]
        r = saved_again(client, csrf, rid, line=line, distance_m=1700.0, inputs=MOVED)
        assert r.status_code == 200 and r.json()["versioned"] is True and r.json()["id"] == rid
        # Still one saved route: a version is not counted toward the 200.
        assert SavedRoute.objects.filter(user=user).count() == 1
        assert client.get(f"/api/me/routes/{rid}", **addr()).json()["line"] == line
        versions = client.get(f"/api/me/routes/{rid}/versions", **addr()).json()
        assert versions["max"] == 20
        listed = versions["versions"]
        assert [v["distance_m"] for v in listed] == [1700.0, 1520.4]
        assert listed[0]["id"] is None and listed[0]["change"] == "Stop added"
        assert listed[1]["change"] == "First saved"
        assert SavedRouteVersion.objects.get(route_id=rid).line == LINE

    def test_saving_again_unchanged_keeps_no_version(self) -> None:
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        r = saved_again(client, csrf, rid)
        assert r.status_code == 200 and r.json()["versioned"] is False
        assert not SavedRouteVersion.objects.filter(route_id=rid).exists()

    def test_restoring_makes_a_new_latest_version(self) -> None:
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        saved_again(client, csrf, rid, line=LINE[:2], distance_m=900.0, inputs=MOVED)
        first = client.get(f"/api/me/routes/{rid}/versions", **addr()).json()["versions"][1]
        r = send(client, "post", f"/api/me/routes/{rid}/versions/{first['id']}/restore", {}, csrf)
        assert r.status_code == 200
        assert r.json()["line"] == LINE and r.json()["distance_m"] == 1520.4
        listed = client.get(f"/api/me/routes/{rid}/versions", **addr()).json()["versions"]
        # The restored one is the latest; the one it replaced and the original both stay.
        assert [v["distance_m"] for v in listed] == [1520.4, 900.0, 1520.4]
        assert listed[0]["change"] == "Stop removed"

    def test_a_fixed_route_is_kept_and_switching_it_is_a_version(self) -> None:
        """A fixed route (the owner, 2026-11-10): saved as one, listed as one; saved again by its
        via points is a new version that says so, and restoring brings fixed back."""
        client, _user, csrf = signed_in()
        made = send(client, "post", "/api/me/routes", route_body(fixed=True), csrf)
        assert made.status_code == 201 and made.json()["fixed"] is True
        rid = made.json()["id"]
        assert client.get("/api/me/routes", **addr()).json()["routes"][0]["fixed"] is True
        assert client.get(f"/api/me/routes/{rid}", **addr()).json()["fixed"] is True
        r = saved_again(client, csrf, rid, fixed=False)
        assert r.status_code == 200 and r.json()["versioned"] is True and r.json()["fixed"] is False
        listed = client.get(f"/api/me/routes/{rid}/versions", **addr()).json()["versions"]
        assert [v["fixed"] for v in listed] == [False, True]
        assert listed[0]["change"] == "Back to via points"
        r = send(
            client, "post", f"/api/me/routes/{rid}/versions/{listed[1]['id']}/restore", {}, csrf
        )
        assert r.json()["fixed"] is True
        listed = client.get(f"/api/me/routes/{rid}/versions", **addr()).json()["versions"]
        assert listed[0]["change"] == "Made a fixed route"

    def test_saved_again_without_fixed_a_fixed_route_stays_fixed(self) -> None:
        """An older page's save, which knows nothing of fixed, keeps the route as it was."""
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(fixed=True), csrf).json()["id"]
        r = saved_again(client, csrf, rid, line=LINE[:2], distance_m=900.0)
        assert r.status_code == 200 and r.json()["versioned"] is True and r.json()["fixed"] is True
        assert SavedRoute.objects.get(pk=rid).fixed is True

    def test_a_route_is_by_its_via_points_unless_fixed_is_said(self) -> None:
        client, _user, csrf = signed_in()
        r = send(client, "post", "/api/me/routes", route_body(), csrf)
        assert r.json()["fixed"] is False
        r = send(client, "post", "/api/me/routes", route_body(fixed="yes"), csrf)
        assert r.status_code == 400 and r.json()["field"] == "fixed"

    def test_at_most_20_versions_per_route_the_oldest_going_first(self) -> None:
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        for i in range(SavedRouteVersion.MAX_PER_ROUTE + 3):
            assert saved_again(client, csrf, rid, distance_m=2000.0 + i).json()["versioned"]
        kept = SavedRouteVersion.objects.filter(route_id=rid)
        assert kept.count() == SavedRouteVersion.MAX_PER_ROUTE
        assert 1520.4 not in set(kept.values_list("distance_m", flat=True))
        listed = client.get(f"/api/me/routes/{rid}/versions", **addr()).json()["versions"]
        assert len(listed) == SavedRouteVersion.MAX_PER_ROUTE + 1
        assert listed[0]["change"] == "Line changed"
        # Older versions went past the cap, so the oldest kept is not the first save.
        assert listed[-1]["change"] == ""

    def test_the_200_route_cap_is_unchanged_and_saving_again_passes_it(self) -> None:
        client, user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        SavedRoute.objects.bulk_create(
            SavedRoute(user=user, name=f"r{i}", line=LINE, distance_m=1.0, inputs={})
            for i in range(SavedRoute.MAX_PER_ACCOUNT - 1)
        )
        assert send(client, "post", "/api/me/routes", route_body(), csrf).status_code == 409
        assert saved_again(client, csrf, rid, distance_m=99.0).status_code == 200

    def test_another_account_cannot_see_save_over_or_restore_versions(self) -> None:
        owner, _u, csrf = signed_in()
        rid = send(owner, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        saved_again(owner, csrf, rid, distance_m=1700.0, inputs=MOVED)
        vid = SavedRouteVersion.objects.get(route_id=rid).pk
        other, _o, other_csrf = signed_in()
        assert other.get(f"/api/me/routes/{rid}/versions", **addr()).status_code == 404
        r = send(other, "post", f"/api/me/routes/{rid}/versions/{vid}/restore", {}, other_csrf)
        assert r.status_code == 404
        assert saved_again(other, other_csrf, rid, distance_m=5.0).status_code == 404
        # The other account's own route cannot reach the owner's version either.
        mine = send(other, "post", "/api/me/routes", route_body(), other_csrf).json()["id"]
        r = send(other, "post", f"/api/me/routes/{mine}/versions/{vid}/restore", {}, other_csrf)
        assert r.status_code == 404
        assert SavedRoute.objects.get(pk=rid).distance_m == 1700.0

    def test_signed_out_and_without_csrf_is_refused(self, client) -> None:
        assert client.get("/api/me/routes/1/versions", **addr()).status_code == 401
        owner, _u, csrf = signed_in()
        rid = send(owner, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        saved_again(owner, csrf, rid, distance_m=1700.0)
        vid = SavedRouteVersion.objects.get(route_id=rid).pk
        r = send(owner, "post", f"/api/me/routes/{rid}/versions/{vid}/restore", {}, None)
        assert r.status_code == 403

    def test_an_unchanged_file_is_kept_once_and_restored_whole(self) -> None:
        client, _user, csrf = signed_in()
        text = '<?xml version="1.0"?>\n<gpx version="1.1"><trk><trkseg/></trk></gpx>\n'
        other = text.replace("trkseg/", "trkseg></trkseg")
        body = {"source": "gpx", "answer": None, "gpx": text}
        rid = send(client, "post", "/api/me/routes", route_body(**body), csrf).json()["id"]
        # The same file, another plan (a snapped line, say): the version keeps no copy of it.
        saved_again(client, csrf, rid, **body, inputs=MOVED)
        first = SavedRouteVersion.objects.get(route_id=rid)
        assert first.gpx == "" and first.gpx_same_as_next and first.size_bytes > 0
        # Another file: that version keeps its own.
        saved_again(client, csrf, rid, **{**body, "gpx": other}, distance_m=99.0)
        second = SavedRouteVersion.objects.filter(route_id=rid).latest("replaced_at")
        assert second.gpx == text and not second.gpx_same_as_next
        r = send(client, "post", f"/api/me/routes/{rid}/versions/{first.pk}/restore", {}, csrf)
        assert r.status_code == 200 and r.json()["gpx"] == text
        r = send(client, "post", f"/api/me/routes/{rid}/versions/{second.pk}/restore", {}, csrf)
        assert r.json()["gpx"] == text

    def test_an_account_s_versions_are_capped_in_bytes_oldest_first(self, monkeypatch) -> None:
        client, _user, csrf = signed_in()
        a = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        b = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        saved_again(client, csrf, a, distance_m=2000.0)
        size = SavedRouteVersion.objects.get(route_id=a).size_bytes
        monkeypatch.setattr(SavedRouteVersion, "MAX_BYTES_PER_ACCOUNT", size * 2)
        saved_again(client, csrf, b, distance_m=3000.0)
        saved_again(client, csrf, b, distance_m=4000.0)
        # Three versions of the same size past a cap of two: the account's oldest, route a's, went.
        assert not SavedRouteVersion.objects.filter(route_id=a).exists()
        assert SavedRouteVersion.objects.filter(route_id=b).count() == 2

    def test_an_archived_route_s_versions_go_first_past_the_byte_cap(self, monkeypatch) -> None:
        """The owner, 2026-11-07: archived first, the longest archived first; then the oldest."""
        client, _user, csrf = signed_in()
        a = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        b = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        saved_again(client, csrf, a, distance_m=2000.0)
        saved_again(client, csrf, b, distance_m=3000.0)
        size = SavedRouteVersion.objects.get(route_id=a).size_bytes
        monkeypatch.setattr(SavedRouteVersion, "MAX_BYTES_PER_ACCOUNT", size * 2)
        send(client, "patch", f"/api/me/routes/{b}", {"archived": True}, csrf)
        saved_again(client, csrf, a, distance_m=4000.0)
        # Without the archive a's older version would have gone; b's, archived, went instead.
        assert not SavedRouteVersion.objects.filter(route_id=b).exists()
        assert SavedRouteVersion.objects.filter(route_id=a).count() == 2

    def test_versions_go_with_the_route(self) -> None:
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        saved_again(client, csrf, rid, distance_m=1700.0)
        client.delete(f"/api/me/routes/{rid}", HTTP_X_CSRFTOKEN=csrf, **addr())
        assert not SavedRouteVersion.objects.filter(route_id=rid).exists()


@pytest.mark.parametrize(
    ("older", "newer", "said"),
    [
        ({"preset": "default"}, {"preset": "group-ride"}, "Ride type changed"),
        ({"points": [[0, 0], [1, 1]]}, {"points": [[0, 1], [1, 1]]}, "Start moved"),
        ({"points": [[0, 0], [1, 1]]}, {"points": [[0, 0], [1, 2]]}, "End moved"),
        ({"points": [[0, 0], [5, 5], [1, 1]]}, {"points": [[0, 0], [1, 1]]}, "Stop removed"),
        ({"dials": {"stress": 1}}, {"dials": {"stress": 2}}, "Settings changed"),
        (
            {"preset": "a", "points": [[0, 0], [1, 1]]},
            {"preset": "b", "points": [[0, 0], [2, 2], [3, 3], [1, 1]]},
            "Ride type changed, stops added",
        ),
    ],
)
def test_change_phrase(older, newer, said) -> None:
    a = {"source": "plan", "distance_m": 10.0, "inputs": older}
    b = {"source": "plan", "distance_m": 10.0, "inputs": newer}
    assert accounts.change_phrase(a, b) == said


def test_change_phrase_of_a_source_or_line_change() -> None:
    a = {"source": "plan", "distance_m": 10.0, "inputs": {}}
    assert accounts.change_phrase(a, {**a, "source": "gpx"}) == "From a GPX file"
    assert accounts.change_phrase(a, {**a, "distance_m": 50.0}) == "Line changed"
    assert accounts.change_phrase(a, dict(a)) == "Same plan"
