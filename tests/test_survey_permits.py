"""Permit spots (core.survey_spots; the owner, 2026-12-14): a long DDOT permit that allows closing
the road asks "Is this road closed?". An admin's Yes closes it; anyone else's is a report."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_stress_edits import LAT, LON, WAY, addr, make_user, sign_in
from test_suggestions import live, router

from core import report_log, reviewed_closures, survey_spots, workzones
from core.models import ReviewedClosure, StressSuggestion, SurveyAnswer, SurveyDone
from routemaker import workzones as wz

FIXTURES = (live, router)
db = pytest.mark.django_db(transaction=True)
BOX = {"west": -77.1, "south": 38.8, "east": -76.9, "north": 39.0}
LINE = ((LON + 0.0005, LAT), (LON + 0.001, LAT), (LON + 0.0015, LAT))
URL = "https://maps2.dcgis.dc.gov/permit/TN1"


def permit(pid="TN1", days=60, kind=wz.CLOSED, source="dc", began=3, line=LINE) -> wz.Zone:
    now = datetime.now(UTC)
    return wz.Zone(
        zone_id=f"dc-{pid}",
        source=source,
        kind=kind,
        penalty_s=0.0,
        line=line,
        road="Oak Street",
        description=None,
        start=now - timedelta(days=began),
        end=now + timedelta(days=days),
        url=URL,
    )


@pytest.fixture
def permits(live, monkeypatch):
    zones = [permit(), permit("SHORT", days=10), permit("LANE", kind=wz.LANE)]
    monkeypatch.setattr(survey_spots, "_permit_zones", lambda now: list(zones))
    monkeypatch.setattr(survey_spots, "spots", dict)
    survey_spots._points.clear()
    workzones.forget()
    yield zones
    survey_spots._points.clear()
    workzones.forget()


def client_for(admin: bool):
    from django.test import Client

    client = Client(enforce_csrf_checks=True)
    sign_in(client, make_user(admin=admin))
    client.get("/api/me/settings", **addr())
    return client, client.cookies["csrftoken"].value


def answer(client, csrf, said: str, spot: str = "permit-TN1"):
    return client.post(
        "/api/survey/answer",
        json.dumps({"spot": spot, "answers": {"road_closed": said}}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=csrf,
        **addr(),
    )


def shown(client) -> list[str]:
    return [s["id"] for s in client.get("/api/survey/spots", BOX, **addr()).json()["spots"]]


@db
def test_only_long_road_closure_permits_are_spots(permits, client) -> None:
    assert shown(client) == ["permit-TN1"], "10 days and a blocked bike lane are left out"
    got = client.get("/api/survey/spots/permit-TN1/questions", **addr()).json()["questions"]
    assert [(q["key"], q["text"]) for q in got] == [("road_closed", "Is this road closed?")]
    assert [o["value"] for o in got[0]["options"]] == ["yes", "no"]
    near = client.get("/api/survey/near", {"lat": LAT, "lon": LON, "miles": 1}, **addr()).json()
    assert near["spots"][0]["permit"] == URL and near["spots"][0]["questions"] == ["road_closed"]


@db
def test_the_cut_is_the_permits_length_and_an_ended_permit_goes(permits, client) -> None:
    days = survey_spots.PERMIT_MIN_DAYS
    permits[:] = [permit(days=days - 2, began=1)]
    assert shown(client) == [], "29 days in all"
    permits[:] = [permit(days=days - 2, began=3)]
    assert shown(client) == ["permit-TN1"], "31 days in all: still a spot with 28 left"
    permits[:] = [permit(days=5, began=60)]
    assert shown(client) == ["permit-TN1"], "a long permit stays a spot to its last days"
    permits[:] = [permit(days=-1, began=60)]
    assert shown(client) == [], "a permit past its end is no spot"


@db
def test_a_two_point_block_is_asked_at_its_middle_not_a_corner(permits, client) -> None:
    permits[:] = [permit(line=((LON, LAT), (LON + 0.002, LAT)))]
    got = client.get("/api/survey/near", {"lat": LAT, "lon": LON, "miles": 1}, **addr()).json()
    assert got["spots"][0]["lon"] == pytest.approx(LON + 0.001, abs=1e-6)
    assert got["spots"][0]["lat"] == pytest.approx(LAT, abs=1e-6)


@db
def test_a_permit_on_several_blocks_is_a_spot_for_each(permits, client) -> None:
    other = ((LON + 0.003, LAT), (LON + 0.004, LAT))
    permits[:] = [permit(), permit(line=other)]
    assert shown(client) == ["permit-TN1-1", "permit-TN1-2"]


@db
def test_an_admins_yes_closes_the_road_through_the_permits_end(permits, client) -> None:
    admin, csrf = client_for(admin=True)
    got = answer(admin, csrf, "yes")
    assert got.status_code == 200 and got.json()["closed"] is True
    closure = ReviewedClosure.objects.get()
    assert closure.source_url == URL and "TN1" in closure.reason
    assert closure.end > datetime.now(UTC) + timedelta(days=58)
    assert [z.source for z in reviewed_closures.zones()] == [reviewed_closures.SOURCE]
    assert not StressSuggestion.objects.exists()
    assert shown(client) == [], "a closure on it: the spot no longer shows"


@db
def test_a_very_long_permit_closes_as_far_ahead_as_a_closure_may_go(permits, client) -> None:
    permits[:] = [permit(days=2000)]
    admin, csrf = client_for(admin=True)
    assert answer(admin, csrf, "yes").status_code == 200
    closure = ReviewedClosure.objects.get()
    assert closure.end <= datetime.now(UTC) + reviewed_closures.AHEAD_MAX
    assert closure.end > datetime.now(UTC) + reviewed_closures.AHEAD_MAX - timedelta(days=2)


@db
def test_a_riders_yes_is_a_report_for_an_admin(permits, client) -> None:
    rider, csrf = client_for(admin=False)
    assert answer(rider, csrf, "yes").status_code == 200
    assert not ReviewedClosure.objects.exists(), "one rider's Yes closes nothing"
    report = StressSuggestion.objects.get()
    assert report.kind == StressSuggestion.Kind.CLOSURE and report.osm_way_id == WAY
    assert report.suggester is None and "TN1" in report.reason
    assert reviewed_closures.open_reports() == [report]
    assert SurveyAnswer.objects.get().answers == {"road_closed": "yes"}
    assert shown(rider) == [] and shown(client) == ["permit-TN1"]
    other, other_csrf = client_for(admin=False)
    answer(other, other_csrf, "yes")
    assert StressSuggestion.objects.count() == 1, "one open report a road"


@db
def test_a_riders_no_hides_it_for_them_only(permits, client) -> None:
    rider, csrf = client_for(admin=False)
    assert answer(rider, csrf, "no").status_code == 200
    assert shown(rider) == [] and shown(client) == ["permit-TN1"]
    assert answer(rider, csrf, "no").status_code == 409
    assert not StressSuggestion.objects.exists() and not ReviewedClosure.objects.exists()


@db
def test_an_admins_no_hides_it_for_everyone_for_a_while(permits, client) -> None:
    admin, csrf = client_for(admin=True)
    assert answer(admin, csrf, "no").status_code == 200
    assert shown(client) == []
    assert not SurveyDone.objects.exists()
    # The hold counts Washington's days (`report_log.today`), not UTC's: a run in the evening
    # there would else still be inside it.
    SurveyAnswer.objects.update(
        day=report_log.today() - timedelta(days=survey_spots.PERMIT_NO_DAYS)
    )
    assert shown(client) == ["permit-TN1"], "asked again once the hold is over"


@db
def test_bad_permit_answers_are_refused(permits) -> None:
    rider, csrf = client_for(admin=False)
    assert answer(rider, csrf, "maybe").status_code == 400
    assert answer(rider, csrf, "yes", spot="permit-SHORT").status_code == 400
    extra = {"road_closed": "yes", "reviewer": "yes"}
    got = rider.post(
        "/api/survey/answer",
        json.dumps({"spot": "permit-TN1", "answers": extra}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=csrf,
        **addr(),
    )
    assert got.status_code == 400, "a rider cannot pass as a reviewer"
    assert not ReviewedClosure.objects.exists()
    assert not SurveyAnswer.objects.exists()
