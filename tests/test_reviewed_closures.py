"""Closures a reviewer entered or confirmed (v0.7.0 closures; core.reviewed_closures), riders'
closure reports through the short Suggest form, and the alerts on saved routes
(core.saved_route_alerts)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone
from test_signed_out_suggestions import send
from test_stress_edits import LAT, LON, ME, WAY, addr, make_user, sign_in
from test_suggestions import live, router

from core import reviewed_closures, saved_route_alerts, stress_edits, suggestions, workzones
from core.models import AuditLogEntry, ReviewedClosure, SavedRoute, StressSuggestion
from routemaker import workzones as wz

FIXTURES = (live, router)
db = pytest.mark.django_db(transaction=True)

ENTER = "/api/closures/reviewed"
# A line along the road (way 5001 runs from LON to LON + 0.002 at LAT) and past both its ends.
ALONG = [[LON - 0.003 + i * 0.0005, LAT] for i in range(17)]
ELSEWHERE = [[LON - 0.003 + i * 0.0005, LAT + 0.01] for i in range(17)]


@pytest.fixture(autouse=True)
def _fresh_snapshot():
    workzones.forget()
    yield
    workzones.forget()


@pytest.fixture
def midday(monkeypatch):
    """The clock at noon in the region today. An agent closure with no last day entered in the
    last `AGENT_LATE_HOURS` of the region's day runs through tomorrow too, and a given-up page
    is asked again once the region's day turns, so a test that counts days from now holds the
    clock where neither happens (CI ran one at 21:20 in New York, 02:20 UTC)."""
    from datetime import datetime, time

    from routemaker import ridetime

    today = timezone.now().astimezone(ridetime.ZONE).date()
    noon = datetime.combine(today, time(12), ridetime.ZONE)
    monkeypatch.setattr(timezone, "now", lambda: noon)
    return noon


def days(n: int) -> str:
    from routemaker import ridetime

    return (timezone.now().astimezone(ridetime.ZONE).date() + timedelta(days=n)).isoformat()


def reviewer_client(user=None):
    client = Client(enforce_csrf_checks=True)
    sign_in(client, user or make_user())
    assert client.get(ME, **addr()).status_code == 200
    client.get("/api/me/routes", **addr())  # the security token, for anyone signed in
    return client, client.cookies["csrftoken"].value


def post(client, csrf, path, body):
    return client.post(
        path, json.dumps(body), content_type="application/json", HTTP_X_CSRFTOKEN=csrf, **addr()
    )


def test_who_may_review(monkeypatch) -> None:
    class Someone:
        is_authenticated = True
        is_active = True
        is_instance_admin = False
        _reviewer_guild_ids = frozenset()

    rider = Someone()
    assert not reviewed_closures.may_review(rider)
    # A guild reviewer role does not, for now (one club's reviewer would close roads map-wide)...
    rider._reviewer_guild_ids = frozenset({1234})
    assert not reviewed_closures.may_review(rider)
    # ...unless the switch is turned on.
    monkeypatch.setattr(reviewed_closures, "GUILD_REVIEWERS", True)
    assert reviewed_closures.may_review(rider)
    rider.is_banned = True
    assert not reviewed_closures.may_review(rider)
    admin = Someone()
    admin.is_instance_admin = True
    assert reviewed_closures.may_review(admin)
    assert not reviewed_closures.may_review(None)


def test_the_dates_are_the_regions_days_and_checked() -> None:
    start, end = reviewed_closures.window(days(1), days(3))
    assert (end - start) == timedelta(days=3)
    assert start.utcoffset() is not None
    with pytest.raises(stress_edits.Invalid) as error:
        reviewed_closures.window(days(3), days(1))
    assert error.value.field == "end"
    with pytest.raises(stress_edits.Invalid):
        reviewed_closures.window(days(-5), days(-2))  # over already
    with pytest.raises(stress_edits.Invalid):
        reviewed_closures.window("next week", None)
    assert reviewed_closures.window(None, None)[1] is None  # until a reviewer ends it


def test_a_source_link_must_be_a_web_address() -> None:
    assert reviewed_closures.clean_url(" https://example.org/notice ") == (
        "https://example.org/notice"
    )
    assert reviewed_closures.clean_url("") == ""
    for bad in ("javascript:alert(1)", "example.org", "ftp://example.org/x"):
        with pytest.raises(stress_edits.Invalid):
            reviewed_closures.clean_url(bad)


@db
class TestEntering:
    def test_a_reviewer_enters_a_closure_and_it_routes_and_checks_like_a_feeds(self, live) -> None:
        client, csrf = reviewer_client()
        answer = post(
            client,
            csrf,
            ENTER,
            {
                "osm_way_ids": [WAY],
                "reason": "Bridge deck replacement",
                "end": days(10),
                "url": "https://example.org/notice",
            },
        )
        assert answer.status_code == 201, answer.content
        assert answer.json()["message"].startswith("Closure confirmed: Oak Street, closed through ")
        row = ReviewedClosure.objects.get()
        assert row.osm_way_ids == [WAY] and row.road == "Oak Street"
        assert row.lines == [[[LON, LAT], [LON + 0.002, LAT]]]
        assert AuditLogEntry.objects.filter(action="closure_enter").count() == 1

        snap = workzones.snapshot()
        assert snap.status == {"reviewer": workzones.CURRENT}
        (zone,) = snap.zones
        assert (zone.source, zone.kind, zone.url) == (
            "reviewer",
            wz.CLOSED,
            "https://example.org/notice",
        )
        # The closure check names it by the website it links, the agency's word (2026-11-28).
        found = workzones.closures_on(ALONG)
        (closure,) = found["closures"]
        assert closure["source_name"] == "example.org"
        assert closure["title"] == "Oak Street: closed"
        assert workzones.closures_on(ELSEWHERE)["closures"] == []
        # A plan through it routes round it, as a feed's closure.
        from routemaker import ridetime

        plan = workzones.plan_zones([ALONG[0], ALONG[-1]], ridetime.when_at(timezone.now()))
        assert [z.zone_id for z in plan.excluded] == [zone.zone_id]
        assert wz.heads_up(zone) == "Oak Street marked closed ahead."

        # Listed for the reviewer, and ended early.
        listed = client.get(ENTER, **addr()).json()
        assert [c["id"] for c in listed["closures"]] == [row.pk]
        ended = post(client, csrf, f"{ENTER}/{row.pk}/end", {})
        assert ended.status_code == 200 and "open again" in ended.json()["message"]
        assert workzones.snapshot().zones == ()
        assert post(client, csrf, f"{ENTER}/{row.pk}/end", {}).status_code == 409

    def test_the_named_stretch_is_asked_of_the_reviewers_own_endpoint(self, live) -> None:
        client, _csrf = reviewer_client()
        answer = client.get(f"/api/closures/stretch/{WAY}", **addr())
        # Oak Street meets only other names at its ends: the piece is the whole stretch.
        assert answer.status_code == 200 and answer.json() == {"stretch": None}
        rider, _ = reviewer_client(make_user(admin=False))
        refused = rider.get(f"/api/closures/stretch/{WAY}", **addr())
        assert refused.status_code == 403
        assert refused.json()["error"] == "Only a RouteMaker reviewer can review closures."

    def test_a_guild_reviewer_may_not_write_only_an_instance_admin(self, live, monkeypatch) -> None:
        from core import auth_backend

        real = auth_backend.attach_standing

        def as_guild_reviewer(user, now=None):
            real(user, now)
            user._reviewer_guild_ids = frozenset({1234})

        # Standing is resolved on first read (`models._Standing`), through this name.
        monkeypatch.setattr(auth_backend, "attach_standing", as_guild_reviewer)
        closure = reviewed_closures.create(make_user(), [WAY], "Works")
        report = send(step=3, reasons=("closed",))
        client, csrf = reviewer_client(make_user(admin=False))
        assert client.get(ME, **addr()).json()["can_review_closures"] is False
        for path in (
            ENTER,
            f"{ENTER}/{closure.pk}/end",
            f"/api/closures/reports/{report.pk}/confirm",
            f"/api/closures/reports/{report.pk}/reject",
        ):
            body = {"osm_way_ids": [WAY], "reason": "x"} if path == ENTER else {}
            assert post(client, csrf, path, body).status_code == 403, path
        assert AuditLogEntry.objects.filter(outcome=AuditLogEntry.Outcome.REFUSED).count() == 4
        closure.refresh_from_db()
        assert closure.ended_at is None

    def test_a_rider_who_is_not_a_reviewer_cannot(self, live) -> None:
        client, csrf = reviewer_client(make_user(admin=False))
        answer = post(client, csrf, ENTER, {"osm_way_ids": [WAY], "reason": "Closed"})
        assert answer.status_code == 403
        assert client.get(ENTER, **addr()).status_code == 403
        assert ReviewedClosure.objects.count() == 0
        anonymous = Client()
        assert anonymous.get(ENTER, **addr()).status_code == 401

    def test_what_is_refused(self, live) -> None:
        client, csrf = reviewer_client()
        assert post(client, csrf, ENTER, {"osm_way_ids": [WAY], "reason": " "}).json()["field"] == (
            "reason"
        )
        assert post(client, csrf, ENTER, {"osm_way_ids": [99], "reason": "x"}).status_code == 404
        both = {"osm_way_ids": [WAY], "line": ALONG[:3], "reason": "x"}
        assert post(client, csrf, ENTER, both).status_code == 400
        # Without the security token.
        bare = client.post(
            ENTER, json.dumps({"osm_way_ids": [WAY], "reason": "x"}),
            content_type="application/json", **addr(),
        )  # fmt: skip
        assert bare.status_code == 403
        assert ReviewedClosure.objects.count() == 0

    def test_one_account_has_at_most_twenty_in_force_and_everyone_two_hundred(
        self, live, monkeypatch
    ) -> None:
        admin = make_user()
        for _ in range(reviewed_closures.OPEN_PER_ACCOUNT):
            reviewed_closures.create(admin, [WAY], "Works")
        with pytest.raises(reviewed_closures.Conflict):
            reviewed_closures.create(admin, [WAY], "Works")
        other = make_user()
        reviewed_closures.create(other, [WAY], "Works")  # another admin's own count
        monkeypatch.setattr(reviewed_closures, "OPEN_MAX", 21)
        with pytest.raises(reviewed_closures.Conflict) as error:
            reviewed_closures.create(other, [WAY], "Works")
        assert "21 closures are in force" in error.value.message
        # An ended one no longer counts.
        reviewed_closures.end_now(admin, ReviewedClosure.objects.filter(created_by=admin)[0].pk)
        reviewed_closures.create(admin, [WAY], "Works")

    def test_every_write_needs_the_token_and_this_site(self, live) -> None:
        client, csrf = reviewer_client()
        closure = reviewed_closures.create(make_user(), [WAY], "Works")
        report = send(step=3, reasons=("closed",))
        writes = [
            (ENTER, {"osm_way_ids": [WAY], "reason": "x"}),
            (f"{ENTER}/{closure.pk}/end", {}),
            (f"/api/closures/reports/{report.pk}/confirm", {}),
            (f"/api/closures/reports/{report.pk}/reject", {}),
        ]
        for path, body in writes:
            bare = client.post(path, json.dumps(body), content_type="application/json", **addr())
            assert bare.status_code == 403, path
            away = client.post(
                path, json.dumps(body), content_type="application/json", HTTP_X_CSRFTOKEN=csrf,
                HTTP_SEC_FETCH_SITE="cross-site", **addr(),
            )  # fmt: skip
            assert away.status_code == 403, path
        assert ReviewedClosure.objects.count() == 1
        closure.refresh_from_db()
        report.refresh_from_db()
        assert closure.ended_at is None and report.status == StressSuggestion.Status.PENDING

    def test_a_drawn_line_is_a_closure_too(self, live) -> None:
        closure = reviewed_closures.create(make_user(), line=ALONG[4:9], reason="Fenced off")
        assert closure.osm_way_ids == [] and closure.lines == [ALONG[4:9]]
        assert [c["title"] for c in workzones.closures_on(ALONG)["closures"]] == ["Closed"]

    def test_a_closed_trail_is_closed_to_runs_and_walks_too(self, live) -> None:
        # Routing hunt 4, C4-1: Run and Walk rode through Lake Frank's closed Lakeside Trail.
        from routemaker import ridetime

        when = ridetime.when_at(timezone.now())
        trail = reviewed_closures.create(make_user(), [WAY], "Bridge out", end=days(10))
        (zone,) = reviewed_closures.zones_of(trail)
        assert trail.on_foot is True and zone.on_foot is True
        plan = workzones.plan_zones([ALONG[0], ALONG[-1]], when, on_foot=True)
        assert [z.zone_id for z in plan.excluded] == [zone.zone_id] and plan.passable == []
        # A row from before the field (null) reads as closed on foot too.
        ReviewedClosure.objects.filter(pk=trail.pk).update(on_foot=None)
        assert reviewed_closures.zones_of(ReviewedClosure.objects.get(pk=trail.pk))[0].on_foot
        # A road closed to traffic whose sidewalk stays open lets people on foot through.
        client, csrf = reviewer_client()
        body = {"osm_way_ids": [WAY], "reason": "Repaving", "on_foot": False}
        assert post(client, csrf, ENTER, body).status_code == 201
        road = ReviewedClosure.objects.get(reason="Repaving")
        assert road.on_foot is False
        assert reviewed_closures.zones_of(road)[0].on_foot is False

    def test_one_with_no_end_holds_on_a_later_ride_until_a_reviewer_ends_it(self, live) -> None:
        reviewed_closures.create(make_user(), [WAY], "Bridge out")
        later = timezone.now() + timedelta(days=5)
        found = workzones.closures_on(ALONG, at=later)
        assert [c["may_still_apply"] for c in found["closures"]] == [False]

    def test_their_read_at_moves_only_when_one_is_entered_or_ended(self, live) -> None:
        first = reviewed_closures.create(make_user(), [WAY], "Bridge out")
        later = timezone.now() + timedelta(minutes=5)
        read = workzones._load(later).read_at["reviewer"]
        assert read == first.created_at.isoformat()
        assert workzones._load(later + timedelta(minutes=5)).read_at["reviewer"] == read
        second = reviewed_closures.create(make_user(), [WAY], "Crane on the deck")
        assert workzones._load(later).read_at["reviewer"] == second.created_at.isoformat()
        reviewed_closures.end_now(make_user(), first.pk)
        first.refresh_from_db()
        assert workzones._load(later).read_at["reviewer"] == first.ended_at.isoformat()

    def test_a_closure_that_starts_later_is_not_in_force_now(self, live) -> None:
        reviewed_closures.create(make_user(), [WAY], "Race", start=days(2), end=days(2))
        assert workzones.closures_on(ALONG)["closures"] == []
        assert len(workzones.snapshot().zones) == 1


@db
class TestAgentClosures:
    """The owner, 2026-11-28: "an agent that would check things periodically", and "downed trees
    usually last about a day, so it's important to people riding today, but maybe not a week
    into the future"."""

    KEY = "aacounty:64ce39415d29:1"

    def test_an_agents_closure_with_no_last_day_is_for_today_only(self, live, midday) -> None:
        client, csrf = reviewer_client()
        body = {"line": ALONG[4:9], "reason": "Downed trees", "agent_key": self.KEY}
        assert post(client, csrf, ENTER, body).status_code == 201
        row = ReviewedClosure.objects.get()
        assert row.agent_key == self.KEY and row.end is not None
        from routemaker import ridetime

        assert row.end.astimezone(ridetime.ZONE).date().isoformat() == days(1)
        assert [c["title"] for c in workzones.closures_on(ALONG)["closures"]] == ["Downed trees"]
        # A ride planned for tomorrow does not route round it...
        tomorrow = timezone.now() + timedelta(days=1)
        assert workzones.closures_on(ALONG, at=tomorrow)["closures"] == []
        # ...and the list says whose it is.
        (listed,) = client.get(ENTER, **addr()).json()["closures"]
        assert listed["agent_key"] == self.KEY
        # A second for the same alert is refused: the agent extends the one it has.
        assert post(client, csrf, ENTER, body).status_code == 409
        # A person's closure has no key, and its no-last-day meaning stays "until ended".
        person = reviewed_closures.create(make_user(), [WAY], "Bridge out")
        assert person.agent_key == "" and person.end is None

    def test_the_agent_moves_the_last_day_on_while_the_alert_stays(self, live) -> None:
        client, csrf = reviewer_client()
        body = {"line": ALONG[4:9], "reason": "Downed trees", "agent_key": self.KEY}
        closure_id = post(client, csrf, ENTER, body).json()["id"]
        before = workzones._load(timezone.now() + timedelta(minutes=5)).read_at["reviewer"]
        answer = post(client, csrf, f"{ENTER}/{closure_id}/extend", {"end": days(1)})
        assert answer.status_code == 200, answer.content
        row = ReviewedClosure.objects.get()
        from routemaker import ridetime

        assert row.end.astimezone(ridetime.ZONE).date().isoformat() == days(2)
        assert AuditLogEntry.objects.filter(action="closure_extend").count() == 1
        # Other processes reread: the read time moved.
        after = workzones._load(timezone.now() + timedelta(minutes=5)).read_at["reviewer"]
        assert after != before and after == row.extended_at.isoformat()
        tomorrow = timezone.now() + timedelta(days=1)
        assert len(workzones.closures_on(ALONG, at=tomorrow)["closures"]) == 1
        # Asking again (the next check) leaves it as it is; no end means the region's tomorrow.
        again = post(client, csrf, f"{ENTER}/{closure_id}/extend", {})
        assert again.status_code == 200 and again.json()["message"] == f"Closed through {days(1)}."
        assert AuditLogEntry.objects.filter(action="closure_extend").count() == 1
        assert post(client, csrf, f"{ENTER}/{closure_id}/end", {}).status_code == 200
        # An ended one is not extended: the agent enters it again.
        late = post(client, csrf, f"{ENTER}/{closure_id}/extend", {"end": days(3)})
        assert late.status_code == 409

    def test_one_entered_late_in_the_day_runs_through_tomorrow(self, live, monkeypatch) -> None:
        from datetime import datetime, time

        from routemaker import ridetime

        today = timezone.now().astimezone(ridetime.ZONE).date()
        evening = datetime.combine(today, time(22, 30), ridetime.ZONE)
        monkeypatch.setattr(timezone, "now", lambda: evening)
        late = reviewed_closures.create(
            make_user(), line=ALONG[4:9], reason="Downed trees", agent_key=self.KEY
        )
        assert late.end.astimezone(ridetime.ZONE).date() == today + timedelta(days=2)

    def test_an_admins_connector_marks_extends_lists_and_ends_only_its_own(self, live) -> None:
        from test_connector import call, mcp, tokens_for

        _user, tokens, _ = tokens_for(make_user(admin=True))
        token = tokens["access_token"]
        names = {t["name"] for t in mcp(token, "tools/list").json()["result"]["tools"]}
        assert {"mark_closed", "extend_closure", "end_closure", "agent_closures"} <= names
        out = call(
            token,
            "mark_closed",
            {
                "line": ALONG[4:9],
                "reason": "Downed trees on power lines",
                "url": "https://example.org/closings",
                "agent_key": self.KEY,
                "winter": True,
            },
        )
        assert not out["isError"], out
        closure_id = out["structuredContent"]["id"]
        (row,) = call(token, "agent_closures", {})["structuredContent"]["closures"]
        assert (row["id"], row["agent_key"], row["winter"]) == (closure_id, self.KEY, True)
        out = call(token, "extend_closure", {"closure_id": closure_id})
        assert not out["isError"], out
        assert out["structuredContent"]["message"] == f"Closed at least through {days(1)}."
        # The agency gives its last day, sooner than the one moved on: that day, read as a plain
        # "through" from then on.
        out = call(token, "extend_closure", {"closure_id": closure_id, "end": days(0)})
        assert out["structuredContent"]["message"] == f"Closed through {days(0)}.", out
        assert not ReviewedClosure.objects.get(pk=closure_id).open_ended
        # A person's closure is not the agent's: not listed, not extended, not ended.
        person = reviewed_closures.create(make_user(), [WAY], "Bridge out", end=days(5))
        assert len(call(token, "agent_closures", {})["structuredContent"]["closures"]) == 1
        assert call(token, "end_closure", {"closure_id": person.pk})["isError"]
        assert call(token, "extend_closure", {"closure_id": person.pk, "end": days(9)})["isError"]
        assert not call(token, "end_closure", {"closure_id": closure_id})["isError"]
        assert call(token, "agent_closures", {})["structuredContent"]["closures"] == []
        person.refresh_from_db()
        assert person.ended_at is None

    def test_a_riders_connector_is_not_offered_them(self, live) -> None:
        from test_connector import mcp, tokens_for

        _user, tokens, _ = tokens_for(make_user(admin=False))
        token = tokens["access_token"]
        names = {t["name"] for t in mcp(token, "tools/list").json()["result"]["tools"]}
        assert not names & {"mark_closed", "extend_closure", "end_closure", "agent_closures"}
        r = mcp(token, "tools/call", {"name": "mark_closed", "arguments": {}})
        assert r.json()["error"]["code"] == -32602
        assert not ReviewedClosure.objects.exists()

    def test_an_alert_key_is_short_and_plain(self) -> None:
        assert reviewed_closures.clean_agent_key(" nova:3983225cb0d9 ") == "nova:3983225cb0d9"
        for bad in ("a b", "x" * 101, "<script>"):
            with pytest.raises(stress_edits.Invalid):
                reviewed_closures.clean_agent_key(bad)


@db
class TestRiderReports:
    def test_a_closed_report_needs_no_level_and_waits_with_the_closures(self, live) -> None:
        report = send(step=3, reasons=("closed",))  # the road's own level: no change asked
        assert report.kind == StressSuggestion.Kind.CLOSURE
        assert report.reason == "Closed (works, an event, fenced off)"
        # Not in the levels' review, and not approved as a level.
        assert suggestions.open_suggestions() == []
        with pytest.raises(suggestions.Conflict):
            suggestions.approve(make_user(), report.pk)
        assert [r.pk for r in reviewed_closures.open_reports()] == [report.pk]

    def test_a_reviewer_confirms_or_rejects_a_report(self, live) -> None:
        client, csrf = reviewer_client()
        report = send(step=3, reasons=("closed",))
        listed = client.get(ENTER, **addr()).json()
        assert [r["id"] for r in listed["reports"]] == [report.pk]
        answer = post(client, csrf, f"/api/closures/reports/{report.pk}/confirm", {"end": days(1)})
        assert answer.status_code == 201, answer.content
        closure = ReviewedClosure.objects.get()
        assert closure.report_id == report.pk
        assert closure.reason == "Closed (works, an event, fenced off)"
        report.refresh_from_db()
        assert report.status == StressSuggestion.Status.APPROVED
        again = post(client, csrf, f"/api/closures/reports/{report.pk}/confirm", {})
        assert again.status_code == 409

        other = send(address="203.0.113.5", step=3, reasons=("closed",))
        rejected = post(client, csrf, f"/api/closures/reports/{other.pk}/reject", {})
        assert rejected.status_code == 200
        other.refresh_from_db()
        assert other.status == StressSuggestion.Status.DELETED
        assert ReviewedClosure.objects.count() == 1

    def test_the_reason_starts_as_the_fixed_words_never_the_riders_own(self, live) -> None:
        report = send(step=3, reasons=("closed", "other"), other="my neighbour Jo says so")
        assert reviewed_closures.report_summary(report)["reason_fixed"] == (
            "Closed (works, an event, fenced off)"
        )
        closure = reviewed_closures.confirm_report(make_user(), report.pk)
        assert "Jo" not in closure.reason

    def test_a_level_suggestion_is_not_a_closure_report(self, live) -> None:
        level = send(step=2, reasons=("calmer",))
        with pytest.raises(stress_edits.NotFound):
            reviewed_closures.confirm_report(make_user(), level.pk)


@db
class TestSavedRouteAlerts:
    def saved(self, user, line=ALONG) -> SavedRoute:
        return SavedRoute.objects.create(
            user=user, name="Commute", line=line, distance_m=1200.0, inputs={}
        )

    def test_a_closure_on_a_saved_route_is_said_in_my_routes_until_it_ends(self, live) -> None:
        rider = make_user(admin=False)
        mine, other = self.saved(rider), self.saved(rider, ELSEWHERE)
        closure = reviewed_closures.create(make_user(), [WAY], "Bridge works", end=days(10))
        said = saved_route_alerts.refresh_all()
        assert said.startswith("saved routes: 2 checked, 1 with a closure on them")
        mine.refresh_from_db()
        other.refresh_from_db()
        (alert,) = mine.closure_alerts
        assert alert["text"].startswith("Closed on your route: Oak Street, through ")
        assert alert["source"] == "Confirmed by a RouteMaker reviewer"
        assert other.closure_alerts == []

        client = Client()
        sign_in(client, rider)
        listed = client.get("/api/me/routes", **addr()).json()["routes"]
        alerts = {r["name"] + str(r["id"]): r["closure_alerts"] for r in listed}
        assert alerts[f"Commute{mine.pk}"] == [alert]

        # Ended: gone from My routes at once, before the next check.
        reviewed_closures.end_now(make_user(), closure.pk)
        mine.refresh_from_db()
        assert mine.closure_alerts == []

    def test_a_route_is_checked_when_it_is_saved(self, live) -> None:
        reviewed_closures.create(make_user(), [WAY], "Bridge works")
        rider = make_user(admin=False)
        client = Client(enforce_csrf_checks=True)
        sign_in(client, rider)
        client.get("/api/me/routes", **addr())
        answer = client.post(
            "/api/me/routes",
            json.dumps({"name": "Loop", "line": ALONG, "distance_m": 1200.0, "inputs": {}}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            **addr(),
        )
        assert answer.status_code == 201, answer.content
        (alert,) = answer.json()["closure_alerts"]
        assert alert["text"] == "Closed on your route: Oak Street, until a reviewer ends it."
        route = SavedRoute.objects.get()
        assert (route.bbox_west, route.bbox_east) == (ALONG[0][0], ALONG[-1][0])

    def test_the_job_skips_an_unchanged_set_and_goes_on_from_where_it_stopped(self, live) -> None:
        rider = make_user(admin=False)
        first, second = self.saved(rider), self.saved(rider, ELSEWHERE)
        reviewed_closures.create(make_user(), [WAY], "Bridge works")
        said = saved_route_alerts.refresh_all(most=1)
        assert said.endswith(f"going on from route {first.pk} next run")
        first.refresh_from_db()
        second.refresh_from_db()
        assert len(first.closure_alerts) == 1 and second.closures_checked_at is None
        assert saved_route_alerts.refresh_all(most=1).endswith("pass finished")
        second.refresh_from_db()
        # Its box is filled in, and it was clear of the closure, so its line was never matched.
        assert second.closures_checked_at is not None and second.bbox_north is not None
        # The same closures: only a route never checked is read.
        third = self.saved(rider)
        said = saved_route_alerts.refresh_all()
        assert said == "saved routes: closures unchanged; 1 new checked, 1 closed"
        third.refresh_from_db()
        assert len(third.closure_alerts) == 1
        assert saved_route_alerts.refresh_all().startswith("saved routes: closures unchanged; 0")
        # A new closure is a new set: every route again.
        reviewed_closures.create(make_user(), line=ELSEWHERE[4:9], reason="Fenced off")
        assert saved_route_alerts.refresh_all().startswith("saved routes: 3 checked, 3 with")
        second.refresh_from_db()
        assert len(second.closure_alerts) == 1


def test_the_migrations_have_a_single_leaf() -> None:
    """One head: a second migration numbered beside another (0025 and 0026) must be chained."""
    from django.db.migrations.loader import MigrationLoader

    loader = MigrationLoader(None, ignore_no_migrations=True)
    leaves = loader.graph.leaf_nodes("core")
    assert len(leaves) == 1, leaves


@db
class TestRouteAnswer:
    def test_a_reviewers_closure_fits_the_route_answers_closure_rows(self, live) -> None:
        # A route near a reviewer's closure answered 500 (2026-10-21, Lake Frank): the answer's
        # source lists named only the feeds.
        from core import api
        from routemaker import ridetime

        reviewed_closures.create(make_user(), [WAY], "Trail construction", end=days(10))
        now = timezone.now()
        plan = workzones.plan_zones([ALONG[0], ALONG[-1]], ridetime.when_at(now))
        (row,) = workzones.map_rows(ALONG, plan, [], 1.0, now)
        assert row["source"] == "reviewer"
        api.ClosureOut(**row)
        (zone,) = plan.excluded
        assert (
            wz.when_text(zone, now, False)
            == f"Closed through {wz.date_text(zone.end - timedelta(days=1), now)}"
        )
        assert wz.citation(zone).endswith(
            f", through {wz.date_text(zone.end - timedelta(days=1))}."
        )
        on_route = {
            "id": zone.zone_id,
            "kind": zone.kind,
            "penalty_s": zone.penalty_s,
            "road": zone.road,
            "description": zone.description,
            "reason": zone.reason,
            "from_m": 0,
            "to_m": 10,
            "start": None,
            "end": zone.end.isoformat(),
            "source": zone.source,
            "warning": True,
            "text": wz.heads_up(zone),
        }
        api.WorkZoneOut(**on_route)

    def test_a_reviewers_closure_names_its_last_day_everywhere(self) -> None:
        from datetime import UTC, date, datetime, time

        from core import workzones as core_wz
        from routemaker import ridetime

        zone_of = ridetime.ZONE
        now = datetime(2026, 10, 21, 12, 0, tzinfo=zone_of)

        def closure(first: int, after_last: int, source: str = "reviewer") -> wz.Zone:
            start = datetime.combine(datetime(2026, 10, first).date(), time(0), zone_of)
            end = datetime.combine(datetime(2026, 10, after_last).date(), time(0), zone_of)
            return wz.Zone("z", source, wz.CLOSED, 0.0, (), None, None, start, end)

        one_day = closure(22, 23)
        assert wz.when_text(one_day, now, True) == "Closed tomorrow"
        assert wz.citation(one_day).endswith(", through Oct 22.")
        # On the day itself (the owner, 2026-12-31: "it's only for one day").
        assert wz.when_text(closure(21, 22), now, False) == "Closed today"
        later = closure(24, 31)
        assert wz.when_text(later, now, True) == "Closed from Oct 24 through Oct 30"
        assert wz.when_text(closure(1, 31), now, False) == "Closed through Oct 30"
        assert core_wz._until_words(closure(1, 31)) == "through Oct 30, 2026"
        assert saved_route_alerts._until(closure(1, 31).end.isoformat(), "reviewer") == (
            "through Oct 30, 2026"
        )
        # A last day on which daylight saving starts is still that day (end-review fix).
        spring = datetime.combine(datetime(2027, 3, 15).date(), time(0), zone_of)
        last = wz.last_day("reviewer", spring.astimezone(UTC))
        assert last.astimezone(zone_of).date() == date(2027, 3, 14)
        # A feed's end is said as it is given.
        assert wz.when_text(closure(1, 31, "md"), now, False) == "Closed until Oct 31"
        assert core_wz._until_words(closure(1, 31, "md")) == "until Oct 31, 2026"


@db
class TestAreaClosures:
    def test_the_map_shows_closures_with_no_route_until_they_end(self, live) -> None:
        # The owner, 2026-10-23 (Lake Frank): closures on the map with a red line, linked, gone
        # after the end date; DC permits off by default.
        reviewed_closures.create(
            make_user(), [WAY], "Trail construction", end=days(10), url="https://example.org/n"
        )
        box = f"{LON - 0.01},{LAT - 0.01},{LON + 0.01},{LAT + 0.01}"
        answer = Client().get(f"/api/closures/map?bbox={box}", **addr())
        assert answer.status_code == 200, answer.content
        (row,) = answer.json()["closures"]
        assert (row["source"], row["kind"], row["severity"]) == ("reviewer", "closed", "red")
        assert row["url"] == "https://example.org/n"
        assert row["effect"] == "none" and row["can_bypass"] is False
        assert row["effect_text"] == "Routes go round it."
        assert row["when_text"].startswith("Closed through ")
        # Elsewhere, nothing; a view too big is refused.
        far = f"{LON + 1},{LAT + 1},{LON + 1.01},{LAT + 1.01}"
        assert Client().get(f"/api/closures/map?bbox={far}", **addr()).json() == {"closures": []}
        huge = f"{LON - 1},{LAT - 1},{LON + 1},{LAT + 1}"
        assert Client().get(f"/api/closures/map?bbox={huge}", **addr()).status_code == 400
        # Past its end it is gone.
        later = timezone.now() + timedelta(days=12)
        assert (
            workzones.area_rows((LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01), now=later) == []
        )

    def test_a_winter_closure_says_so_and_is_routed_round_as_any(self, live) -> None:
        reviewed_closures.create(make_user(), [WAY], "Closed for winter", end=days(10), winter=True)
        reviewed_closures.create(make_user(), line=ALONG[4:9], reason="Bridge out", end=days(10))
        box = f"{LON - 0.01},{LAT - 0.01},{LON + 0.01},{LAT + 0.01}"
        rows = Client().get(f"/api/closures/map?bbox={box}", **addr()).json()["closures"]
        # After the others in force, so the most a view draws is not spent on them.
        assert [r["winter"] for r in rows] == [False, True]
        assert (rows[1]["severity"], rows[1]["effect_text"]) == ("red", "Routes go round it.")
        from routemaker import ridetime

        plan = workzones.plan_zones([ALONG[0], ALONG[-1]], ridetime.when_at(timezone.now()))
        assert {z.winter for z in plan.excluded} == {True, False}
        zone = next(z for z in plan.excluded if z.winter)
        assert wz.Zone.from_json(zone.to_json()).winter

    def test_closures_later_today_or_tomorrow_are_marked_and_only_when_asked(
        self, monkeypatch
    ) -> None:
        """The owner, 2026-12-31: "put a different icon and color for a closure that would be
        either later that day or the next one"."""
        from datetime import datetime

        from core import api
        from routemaker import ridetime

        def at(day: int, hour: int = 0) -> datetime:
            return datetime(2026, 10, day, hour, tzinfo=ridetime.ZONE)

        def zone(zone_id: str, start, end, kind=wz.CLOSED, source="reviewer", daily=None):
            line = ((LON, LAT), (LON + 0.002, LAT))
            return wz.Zone(
                zone_id, source, kind, 60.0, line, "Oak St", None, start, end, daily=daily
            )

        zones = (
            zone("on", at(22), at(24)),
            zone("tonight", at(23, 21), at(24, 5), source="mpd"),
            zone("nights", at(20, 21), at(30, 5), source="md", daily=(21, 0, 5, 0)),
            zone("event", at(24), at(25)),
            zone("lane", at(24), at(25), kind=wz.LANE),
            zone("later", at(25), at(26)),
            zone("over", at(20), at(21)),
            zone("works", at(24), at(25), kind=wz.PENALTY, source="md"),
            zone("permit", at(24), at(25), source="dc"),
        )
        monkeypatch.setattr(workzones, "snapshot", lambda: workzones.Snapshot(zones, {}))
        box = (LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01)
        assert [r["id"] for r in workzones.area_rows(box, now=at(23, 12))] == ["on"]
        rows = workzones.area_rows(box, now=at(23, 12), soon=True, permits=True)
        assert {r["id"]: r.get("soon") for r in rows} == {
            "on": None,
            "tonight": "today 9 pm",
            "nights": "today 9 pm",
            "event": "tomorrow",
            "lane": "tomorrow",
        }
        assert rows[0]["id"] == "on"  # those in force first
        event = next(r for r in rows if r["id"] == "event")
        assert (event["when_text"], event["effect_text"]) == ("Closed tomorrow", "Open until then.")
        assert api.ClosureOut(**event).soon == "tomorrow"
        # A week of nights: in force at night; on its last morning no more of it is to come.
        nights = zones[2]
        assert wz.soon(nights, at(23, 22)) is None
        assert wz.soon(nights, at(30, 6)) is None
        assert wz.soon(nights, at(19, 12)) == "tomorrow 9 pm"

    def test_an_agents_closure_names_its_street_and_a_one_day_event_its_hours(self, live) -> None:
        """The owner, 2026-12-31, of L Street NW: its card said "Road closed" and nothing more."""
        from core import closure_agent

        found = {"first_day": days(1), "last_day": days(1), "hours": "06:30-19:00"}
        assert closure_agent._hours(found) == "06:30-19:00"
        for odd in ({"hours": "6:30 am"}, {"hours": "19:00-06:30"}, {"last_day": days(2)}):
            assert closure_agent._hours({**found, **odd}) == "", odd
        row = reviewed_closures.create(
            reviewed_closures.WORKER,
            line=ALONG[4:9],
            reason="L Street NW closed: Swearing-In Ceremony (DC Metropolitan Police Department)",
            start=days(1),
            end=days(1),
            agent_key="a:mpd:1",
            hours="06:30-19:00",
        )
        box = (LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01)
        (sign,) = workzones.area_rows(box, soon=True)
        assert sign["title"] == "L Street NW: Swearing-In Ceremony"
        assert sign["soon"] == "tomorrow 6:30 am"
        assert sign["when_text"] == "Closed tomorrow 6:30 am to 7 pm"
        # Read again, it keeps them.
        again = reviewed_closures.extend(
            reviewed_closures.WORKER, row.pk, days(1), days(1), False, "06:30-19:00"
        )
        assert (again.start, again.end) == (row.start, row.end)
        assert not reviewed_closures.over(days(1), "06:30-19:00")
        assert reviewed_closures.over(days(-1), "06:30-19:00")

    def test_construction_is_orange_and_permits_only_when_asked(self, monkeypatch) -> None:
        from datetime import UTC, datetime

        now = datetime(2026, 10, 23, 12, tzinfo=UTC)

        def zone(zone_id: str, source: str, kind: str) -> wz.Zone:
            line = ((LON, LAT), (LON + 0.002, LAT))
            return wz.Zone(zone_id, source, kind, 60.0, line, "Oak Street", None, None, None)

        zones = (
            zone("md-1", "md", wz.PENALTY),
            zone("md-2", "md", wz.CLOSED),
            zone("dc-1", "dc", wz.CLOSED),
        )
        monkeypatch.setattr(workzones, "snapshot", lambda: workzones.Snapshot(zones, {}))
        box = (LON - 0.01, LAT - 0.01, LON + 0.01, LAT + 0.01)
        rows = workzones.area_rows(box, now=now)
        assert [(r["id"], r["severity"]) for r in rows] == [("md-2", "red"), ("md-1", "amber")]
        works = rows[1]
        assert works["title"] == "Oak Street: construction"
        assert works["effect_text"].startswith("Still rideable")
        assert works["when_text"].startswith("Construction"), works["when_text"]
        from core import api

        for row in rows:
            api.ClosureOut(**row)
        with_permits = workzones.area_rows(box, permits=True, now=now)
        assert [r["id"] for r in with_permits] == ["md-2", "md-1", "dc-1"]
        assert with_permits[2]["effect"] == "possible"
