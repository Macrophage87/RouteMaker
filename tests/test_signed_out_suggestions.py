"""Signed-out LTS suggestions (v0.7.0; core.signed_out_suggestions): the short form's filters,
the per-device daily limits kept as a salted daily hash, and the review list's grouping."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from django.test import Client
from django.utils import timezone
from test_stress_edits import LAT, LON, WAY, make_user
from test_suggestions import live, router

from core import reviewed_closures as closures
from core import signed_out_suggestions as quick
from core import stress_edits, suggestions
from core.models import AuditLogEntry, SignedOutSend, StressSuggestion

# The road and its cross streets, and the router, by name (test_suggestions).
FIXTURES = (live, router)
db = pytest.mark.django_db(transaction=True)

TICKET = "/api/stress-suggestions/ticket"
SEND = "/api/stress-suggestions/signed-out"
ADDRESS = "203.0.113.77"
OTHER_ROAD = 6001  # Elm Street, LTS 2 (test_suggestions' cross street)


def send(
    address=ADDRESS,
    way=WAY,
    step=2,
    reasons=("calmer",),
    other="",
    honeypot="",
    ticket=None,
    from_ride=False,
):
    return quick.create(
        address,
        way,
        LAT,
        {WAY: LON + 0.001, OTHER_ROAD: LON, 6002: LON + 0.002}[way],
        step,
        list(reasons),
        other,
        quick.ticket(way) if ticket is None else ticket,
        honeypot,
        from_ride=from_ride,
    )


def anonymous():
    client = Client(enforce_csrf_checks=True)
    headers = {"HTTP_X_FORWARDED_FOR": ADDRESS}
    answer = client.get(TICKET, {"way": WAY}, **headers)
    assert answer.status_code == 200, answer.content
    return client, answer.json(), client.cookies["csrftoken"].value, headers


def test_emails_and_phone_numbers_are_taken_out_of_other() -> None:
    assert quick.screen("mail me at a.b+c@example.org or 301-555-0123 please") == (
        "mail me at [removed] or [removed] please"
    )
    assert quick.screen("(202) 555 0199") == "[removed]"
    # Speeds, lanes and years stay.
    assert (
        quick.screen("cars at 45 mph, 2 lanes, since 2021") == "cars at 45 mph, 2 lanes, since 2021"
    )


@pytest.mark.parametrize(
    "words",
    [
        "2019-2021",
        "the 1200-1300 14th St block",
        "closed 2019-2021, 2 lanes",
        "crashes 2019 - 2021 5 of them",
        "5600 to 5800, 2 of 3",
    ],
)
def test_years_and_block_ranges_stay(words) -> None:
    assert quick.screen(words) == words


@pytest.mark.parametrize(
    "number", ["555-0123", "2025550123", "202 5550-1234", "+65 6123-4567", "1-202-555-0123"]
)
def test_a_number_with_a_dash_is_still_a_phone_number(number) -> None:
    assert quick.screen(f"call {number} now") == "call [removed] now"


def test_a_device_is_a_salted_hash_of_its_address_and_the_day() -> None:
    today = quick.device_hash(ADDRESS, date(2026, 10, 15))
    assert len(today) == 64 and ADDRESS not in today
    assert today == quick.device_hash(ADDRESS, date(2026, 10, 15))
    assert today != quick.device_hash(ADDRESS, date(2026, 10, 16))
    assert today != quick.device_hash("203.0.113.78", date(2026, 10, 15))


def test_a_ticket_is_for_its_road_only() -> None:
    assert quick.ticket_ok(quick.ticket(WAY), WAY)
    assert not quick.ticket_ok(quick.ticket(WAY), OTHER_ROAD)
    assert not quick.ticket_ok("forged", WAY) and not quick.ticket_ok(None, WAY)


@db
class TestShortForm:
    def test_anyone_signed_out_sends_and_it_waits_for_review_with_no_account_or_address(
        self, live
    ) -> None:
        client, ticket, csrf, headers = anonymous()
        assert ticket["reasons"][0] == ["fast_traffic", "Fast traffic"]
        assert ticket["reasons"][-1] == ["other", "Other"]
        body = {
            "osm_way_id": WAY,
            "lat": LAT,
            "lon": LON + 0.001,
            "step": 2.0,
            "reasons": ["calmer", "other"],
            "other": "Quiet all day; call 301-555-0123",
            "ticket": ticket["ticket"],
            "website": "",
        }
        answer = client.post(
            SEND,
            json.dumps(body),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            **headers,
        )
        assert answer.status_code == 200, answer.content
        assert answer.json()["message"].startswith("Thanks.")
        row = StressSuggestion.objects.get()
        assert row.signed_out and row.suggester is None and row.suggester_user_id is None
        assert row.reasons == ["calmer", "other"]
        assert row.reason == "Feels calmer than rated; Other: Quiet all day; call [removed]"
        assert (row.tier, row.half, row.current_tier, row.status) == (2, False, 3, "pending")
        # The address is nowhere: only its salted daily hash, for a day.
        stored = [s.device for s in SignedOutSend.objects.all()]
        assert len(stored) == 1 and ADDRESS not in stored[0]
        assert AuditLogEntry.objects.filter(action="stress_suggest_signed_out").count() == 1
        # Without the security token: refused.
        again = client.post(SEND, json.dumps(body), content_type="application/json", **headers)
        assert again.status_code == 403

    def test_the_filters_drop_what_says_nothing(self, live) -> None:
        def refused(**change):
            with pytest.raises(stress_edits.EditRefused) as error:
                send(**change)
            return error.value

        assert refused(step=3).field == "step"  # no change
        assert refused(reasons=()).field == "reasons"  # a slider move with no reason
        assert refused(reasons=("bogus",)).field == "reasons"
        assert refused(reasons=("other",)).field == "other"
        assert refused(reasons=("other",), other="x" * 201).field == "other"
        assert refused(ticket="").code == "no_ticket"  # never opened on this road
        assert refused(ticket=quick.ticket(OTHER_ROAD)).code == "no_ticket"
        with pytest.raises(quick.Dropped):
            send(honeypot="https://spam.example")
        assert StressSuggestion.objects.count() == 0 and SignedOutSend.objects.count() == 0

    def test_one_a_road_and_ten_a_day_per_device(self, live, monkeypatch) -> None:
        send()
        with pytest.raises(quick.Again):
            send(step=4)
        # Another device may.
        send(address="203.0.113.99", step=4, reasons=("fast_traffic",))
        monkeypatch.setattr(quick, "DAILY_MAX", 2)
        send(way=OTHER_ROAD, step=3, reasons=("heavy_traffic",))
        SignedOutSend.objects.create(device=quick.device_hash(ADDRESS), osm_way_id=1)
        with pytest.raises(quick.Limited) as limited:
            send(way=6002, step=3, reasons=("heavy_traffic",), address=ADDRESS)
        assert limited.value.status == 429

    def test_counts_older_than_a_day_are_deleted(self, live) -> None:
        old = SignedOutSend.objects.create(
            device="x" * 64, osm_way_id=1, created_at=timezone.now() - timedelta(hours=25)
        )
        send()
        assert not SignedOutSend.objects.filter(pk=old.pk).exists()

    def test_half_steps_and_avoid_are_levels_too(self, live) -> None:
        avoid = send(step=5, reasons=("fast_traffic",))
        assert (avoid.tier, avoid.half) == (5, False)


@db
class TestReview:
    def test_sends_for_a_road_come_together_with_how_many_agree(self, live) -> None:
        send(address="203.0.113.1", step=2, reasons=("calmer",))
        send(address="203.0.113.2", step=2, reasons=("calmer",))
        send(address="203.0.113.3", step=4, reasons=("fast_traffic",))
        send(address="203.0.113.4", way=OTHER_ROAD, step=3, reasons=("heavy_traffic",))
        listed = suggestions.open_suggestions()
        assert [(s.osm_way_id, s.agree) for s in listed] == [
            (WAY, 2),
            (WAY, 2),
            (WAY, 1),
            (OTHER_ROAD, 1),
        ]
        row = suggestions.summary(listed[0])
        assert row["signed_out"] and row["reasons"] == ["calmer"] and row["agree"] == 2

    def test_the_two_agreeing_threshold_is_built_but_off(self, live, settings) -> None:
        send(address="203.0.113.1", step=2)
        assert len(suggestions.open_suggestions()) == 1
        settings.SUGGEST_SIGNED_OUT_MIN_AGREE = 2
        assert suggestions.open_suggestions() == []
        send(address="203.0.113.2", step=2)
        assert [s.agree for s in suggestions.open_suggestions()] == [2, 2]

    def test_hidden_signed_out_sends_do_not_fill_the_window(
        self, live, settings, monkeypatch
    ) -> None:
        """Under a raised minimum, old lone signed-out sends never show, so they must not use up
        the rows read before grouping and keep a newer signed-in suggestion out of the queue."""
        settings.SUGGEST_SIGNED_OUT_MIN_AGREE = 2
        monkeypatch.setattr(suggestions, "OPEN_READ", 2)
        send(address="203.0.113.1", step=2)
        send(address="203.0.113.2", way=OTHER_ROAD, step=3)
        rider = StressSuggestion.objects.create(
            suggester=make_user(),
            osm_way_id=OTHER_ROAD + 1,
            lat=38.9,
            lon=-77.0,
            current_tier=3,
            tier=2,
            reason="Quiet in the mornings.",
        )
        assert [s.pk for s in suggestions.open_suggestions()] == [rider.pk]

    def test_an_admin_approves_a_signed_out_suggestion_as_any_other(self, live) -> None:
        found = send(step=2)
        approved, _result = suggestions.approve(make_user(), found.pk)
        assert approved.status == StressSuggestion.Status.APPROVED


@db
class TestFromRide:
    """Sent from the ride summary (lib/rideFeedback.ts; backlog 2026-11-12 item 7): the day is
    kept, never the time; no road beside the device; the audit row names no suggestion."""

    def test_a_ride_send_keeps_the_day_never_the_time(self, live) -> None:
        before = timezone.now()
        row = send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        row.refresh_from_db()
        kept = row.created_at.astimezone(quick.DAY_ZONE)
        assert (kept.hour, kept.minute, kept.second, kept.microsecond) == (0, 0, 0, 0)
        assert kept.date() == before.astimezone(quick.DAY_ZONE).date()
        assert (
            row.kind == StressSuggestion.Kind.CLOSURE and row.signed_out and row.suggester is None
        )
        # The device's count keeps no road id (a one-way code), and the audit row no suggestion.
        kept = [s.osm_way_id for s in SignedOutSend.objects.all()]
        assert len(kept) == 1 and kept[0] < 0 and kept[0] != -WAY
        entry = AuditLogEntry.objects.get(action="stress_suggest_signed_out")
        assert entry.object_id == ""

    def test_a_road_panel_send_keeps_its_time_and_road_as_before(self, live) -> None:
        row = send()
        assert [s.osm_way_id for s in SignedOutSend.objects.all()] == [WAY]
        assert AuditLogEntry.objects.get(action="stress_suggest_signed_out").object_id == str(
            row.pk
        )
        assert abs((timezone.now() - row.created_at).total_seconds()) < 60

    def test_a_ride_sends_count_and_audit_rows_keep_the_day_not_the_time(self, live) -> None:
        # The release review: count rows, audit rows and suggestions are made one each per send,
        # so the nth count or audit row's exact time would date the nth suggestion.
        send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        row = SignedOutSend.objects.get()
        entry = AuditLogEntry.objects.get(action="stress_suggest_signed_out")
        for at in (row.created_at, entry.at):
            kept = at.astimezone(quick.DAY_ZONE)
            assert (kept.hour, kept.minute, kept.second, kept.microsecond) == (0, 0, 0, 0)
        # Dated by the day, it still counts toward today's limits, and is pruned within a day.
        assert quick.prune() == 0
        with pytest.raises(quick.Again):
            send(reasons=(quick.CLOSED,), step=3, from_ride=True)

    def test_one_a_road_holds_through_a_washington_evening(self, live, monkeypatch) -> None:
        # The release review: a ride's rows are dated by Washington's day, but the device's code
        # changed at UTC midnight (7 or 8 PM here), so the same road went again that evening.
        # timezone.now() is UTC, as Django's is.
        early = datetime(2026, 11, 12, 18, 0, tzinfo=quick.DAY_ZONE).astimezone(UTC)
        monkeypatch.setattr(timezone, "now", lambda: early)
        send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        monkeypatch.setattr(timezone, "now", lambda: early + timedelta(hours=5, minutes=30))
        with pytest.raises(quick.Again):
            send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        # A new Washington day: a new code, and a new day's count.
        monkeypatch.setattr(timezone, "now", lambda: early + timedelta(hours=6, minutes=30))
        send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        assert StressSuggestion.objects.count() == 2

    def test_one_a_road_holds_across_the_road_panel_and_a_ride(self, live) -> None:
        send()
        with pytest.raises(quick.Again):
            send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        send(way=OTHER_ROAD, reasons=(quick.CLOSED,), from_ride=True)
        with pytest.raises(quick.Again):
            send(way=OTHER_ROAD, step=3, reasons=("fast_traffic",))
        assert StressSuggestion.objects.count() == 2

    def test_a_ride_send_is_still_one_a_road(self, live) -> None:
        # A retry, or Keep riding then End ride again, or a forged from_ride: refused, not counted.
        send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        with pytest.raises(quick.Again):
            send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        assert StressSuggestion.objects.count() == 1

    def test_the_ride_road_code_is_one_way_and_per_device(self) -> None:
        a = quick.ride_road_code("d1", WAY)
        assert a == quick.ride_road_code("d1", WAY) and a < 0
        assert a != quick.ride_road_code("d2", WAY) and a != quick.ride_road_code("d1", OTHER_ROAD)

    def test_ride_sends_still_count_toward_ten_a_day(self, live, monkeypatch) -> None:
        monkeypatch.setattr(quick, "DAILY_MAX", 2)
        send(reasons=(quick.CLOSED,), step=3, from_ride=True)
        send(way=OTHER_ROAD, reasons=(quick.CLOSED,), from_ride=True)
        with pytest.raises(quick.Limited):
            send(way=6002, reasons=(quick.CLOSED,), from_ride=True)

    def test_the_api_takes_from_ride(self, live) -> None:
        client, ticket, csrf, headers = anonymous()
        body = {
            "osm_way_id": WAY,
            "lat": LAT,
            "lon": LON + 0.001,
            "step": 3.0,
            "reasons": ["closed"],
            "other": "",
            "ticket": ticket["ticket"],
            "website": "",
            "from_ride": True,
        }
        answer = client.post(
            SEND,
            json.dumps(body),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            **headers,
        )
        assert answer.status_code == 200, answer.content
        assert StressSuggestion.objects.get().created_at.astimezone(quick.DAY_ZONE).hour == 0
        # Not a boolean: refused.
        body["from_ride"] = "yes"
        bad = client.post(
            SEND,
            json.dumps(body),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            **headers,
        )
        assert bad.status_code in (400, 422)

    def test_a_ride_sends_rows_keep_no_order_of_sending(self, live) -> None:
        # Its suggestion and count row take random ids, not the next in line: their ids say
        # nothing of when they were sent, nor which count row went with which suggestion.
        first = send(address="203.0.113.1")
        rides = [
            send(address=f"203.0.113.{n}", reasons=(quick.CLOSED,), step=3, from_ride=True)
            for n in (2, 3, 4)
        ]
        last = send(address="203.0.113.5", way=OTHER_ROAD, step=3, reasons=("fast_traffic",))
        panel_counts = SignedOutSend.objects.filter(osm_way_id__gt=0).order_by("pk")
        ride_counts = SignedOutSend.objects.filter(osm_way_id__lt=0)
        assert len(panel_counts) == 2 and len(ride_counts) == 3
        for row in rides:
            assert not first.pk < row.pk < last.pk
            assert quick.RANDOM_ID_FLOOR <= row.pk < quick.RANDOM_ID_CEILING
        for row in ride_counts:
            assert not panel_counts[0].pk < row.pk < panel_counts[1].pk
            assert quick.RANDOM_ID_FLOOR <= row.pk < quick.RANDOM_ID_CEILING
        # Still in reach of a browser's numbers, and the road panel's sends as before.
        assert quick.RANDOM_ID_CEILING <= 2**53
        assert last.pk == first.pk + 1 and panel_counts[1].pk == panel_counts[0].pk + 1

    def test_lists_and_the_audit_keep_no_order_of_sending_either(self, live, monkeypatch) -> None:
        # A ride's rows share a date (midnight), so a list sorted by date breaks the tie by id,
        # never by when the row was written; and its audit row takes a random id too.
        draws = iter(range(10**6, 0, -1000))  # each id drawn lower than the one before
        monkeypatch.setattr(quick.secrets, "randbelow", lambda _n: next(draws))
        sent = [
            send(address=f"203.0.113.{n}", reasons=(quick.CLOSED,), step=3, from_ride=True)
            for n in (2, 3, 4)
        ]
        newest_id_first = sorted(sent, key=lambda r: r.pk)
        assert [r.pk for r in newest_id_first] == [r.pk for r in reversed(sent)]
        assert [r.pk for r in closures.open_reports()] == [r.pk for r in newest_id_first]
        # The default order, newest first: by id within the day, so the reverse of the above.
        assert [r.pk for r in StressSuggestion.objects.all()] == [r.pk for r in sent]
        entries = AuditLogEntry.objects.filter(action="stress_suggest_signed_out")
        assert entries.count() == 3
        assert all(quick.RANDOM_ID_FLOOR <= e.pk < quick.RANDOM_ID_CEILING for e in entries)

    def test_a_ride_send_leaves_no_gap_in_the_audit_ids(self, live) -> None:
        send(address="203.0.113.1")
        send(address="203.0.113.2", reasons=(quick.CLOSED,), step=3, from_ride=True)
        send(address="203.0.113.3", way=OTHER_ROAD, step=3, reasons=("fast_traffic",))
        ids = sorted(
            AuditLogEntry.objects.filter(action="stress_suggest_signed_out").values_list(
                "pk", flat=True
            )
        )
        assert ids[1] == ids[0] + 1 and ids[2] >= quick.RANDOM_ID_FLOOR
