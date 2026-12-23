"""Review 2026-12-02, R5: what a route says of its closure sources is its own map area's.

Every work-zone feed read today is for the home area, DC to Baltimore. A Southwest Florida ride
said "Maryland's feed not available" when that feed was down. There the closure agent reads
FDOT District One's RoadWatch and local pages, so a route says its closures come from those
pages alone; an area with no source at all says closures are not checked."""

from __future__ import annotations

import pytest
from django.conf import settings

from core import reviewed_closures, workzones

HOME = tuple(settings.COVERAGE_BBOX)
FLORIDA = tuple(settings.SOUTHWEST_FLORIDA_BBOX)
BONITA = [[-81.7787, 26.3398], [-81.7948, 26.1420]]
DOWNTOWN = [[-77.0365, 38.8977], [-77.03, 38.90]]
DOWN = {"md": workzones.UNAVAILABLE, "va": workzones.CURRENT}


@pytest.fixture
def two_areas(settings, monkeypatch):
    settings.COVERAGE_AREAS = {"dc-baltimore": HOME, "southwest-florida": FLORIDA}
    monkeypatch.setattr(
        workzones, "snapshot", lambda now=None: workzones.Snapshot(status=dict(DOWN))
    )


def body(points) -> dict:
    return {
        "geometry": {"type": "LineString", "coordinates": points},
        "distance_m": 1000.0,
        "description": [{"kind": "stretch", "from_m": 0, "text": "Ride on."}],
        "description_overview": None,
    }


def said(points) -> str | None:
    plan = workzones.plan_zones(points, "weekday_offpeak")
    return workzones.with_work_zones(body(points), plan)["work_zones"]["unchecked"]


def test_a_ride_in_an_area_with_no_source_says_so_not_another_areas_feed(
    two_areas, monkeypatch
) -> None:
    monkeypatch.setattr(workzones, "agent_reads", lambda area: False)
    text = said(BONITA)
    assert text == workzones.no_source_text()
    assert "Maryland" not in text
    assert workzones.closures_on(BONITA)["unchecked"] == workzones.no_source_text()


def test_southwest_florida_says_its_closures_come_from_pages_alone(two_areas) -> None:
    """The closure agent reads FDOT District One's RoadWatch and local pages there
    (`core.closure_agent.SOURCES`): a route says what is read, not that nothing is."""
    from core import closure_agent

    assert any(
        s.map_area == "southwest-florida" and "swflroads.com/roadwatch" in s.page
        for s in closure_agent.SOURCES
    )
    assert workzones.agent_reads("southwest-florida")
    text = said(BONITA)
    assert text == workzones.pages_only_text()
    assert "not checked" not in text and "Maryland" not in text
    assert workzones.closures_on(BONITA)["unchecked"] == workzones.pages_only_text()
    assert not workzones.unsourced(BONITA) and workzones.pages_only(BONITA)
    assert not workzones.pages_only(DOWNTOWN)


def test_a_ride_at_home_still_names_its_feed_that_is_down(two_areas) -> None:
    assert said(DOWNTOWN) == (
        "Work zones could not be checked for this route: Maryland's feed not available."
    )


def test_only_the_rides_own_areas_sources_are_reported(two_areas) -> None:
    status = {**DOWN, reviewed_closures.SOURCE: workzones.CURRENT}
    assert workzones.status_for(status, BONITA) == {reviewed_closures.SOURCE: "current"}
    assert workzones.status_for(status, DOWNTOWN) == {"md": "unavailable", "reviewer": "current"}
    assert workzones.SOURCE_AREAS[reviewed_closures.SOURCE] == workzones.EVERY_AREA


PITTSBURGH = [[-79.9959, 40.4406], [-79.95, 40.44]]
MORGANTOWN = [[-79.955, 39.63], [-79.95, 39.60]]
MARTINSBURG = [[-77.9639, 39.4562], [-77.97, 39.46]]  # in the home box
CUMBERLAND = [[-78.7625, 39.6529], [-78.95, 39.66]]
HAGERSTOWN = [[-77.7200, 39.6418], [-77.73, 39.65]]


@pytest.fixture
def with_the_west(settings, two_areas):
    settings.COVERAGE_JOINED = {
        "western-md-pittsburgh": settings_area("western-md-pittsburgh"),
    }


def settings_area(name: str) -> dict:
    from config.settings import _joined_area

    return _joined_area(name)


@pytest.mark.parametrize("points", [PITTSBURGH, MORGANTOWN, MARTINSBURG])
def test_a_ride_in_a_state_with_no_feed_says_its_closures_come_from_pages(
    with_the_west, points
) -> None:
    """Pennsylvania and West Virginia have no closure feed, though their map joins the home
    area's; Maryland's being down is nothing to a ride there."""
    assert said(points) == workzones.pages_only_text()
    assert workzones.closures_on(points)["unchecked"] == workzones.pages_only_text()
    status = {**DOWN, reviewed_closures.SOURCE: workzones.CURRENT}
    assert workzones.status_for(status, points) == {reviewed_closures.SOURCE: "current"}


def test_the_towpath_on_marylands_bank_of_the_potomac_is_marylands() -> None:
    """The outline of West Virginia, simplified, used to hold parts of it."""
    from routemaker import park_alerts

    pieces = park_alerts.trail_lines("choh", 55, 184.5)
    points = [p for piece in pieces for p in piece]
    assert len(points) > 300
    assert not [p for p in points if workzones.REST not in workzones._states([p])]


@pytest.mark.parametrize("points", [CUMBERLAND, HAGERSTOWN, [*PITTSBURGH, *CUMBERLAND]])
def test_a_ride_that_reaches_maryland_still_names_its_feed(with_the_west, points) -> None:
    assert "Maryland's feed not available" in said(points)


RICHMOND = [[-77.4776, 37.5363], [-77.4336, 37.5388]]
ROSSLYN = [[-77.0710, 38.8967], [-77.0850, 38.8900]]
# Beside the river on Maryland's bank, a street's width from the outline of the state across it.
TOWPATH = [[-77.2470, 39.0020], [-77.2480, 39.0060]]


@pytest.mark.parametrize("points", [RICHMOND, ROSSLYN])
def test_a_ride_within_virginia_is_not_told_of_marylands_feed(two_areas, settings, points) -> None:
    settings.COVERAGE_JOINED = {"virginia": settings_area("virginia")}
    assert said(points) is None
    assert workzones.closures_on(points)["unchecked"] is None


def test_a_virginia_ride_is_told_when_the_database_cannot_be_read(settings, monkeypatch) -> None:
    settings.COVERAGE_JOINED = {"virginia": settings_area("virginia")}
    monkeypatch.setattr(workzones, "_cached", None)
    monkeypatch.setattr(workzones, "_load", lambda now: 1 / 0)
    assert "Virginia" in workzones.closures_on(RICHMOND)["unchecked"]
    monkeypatch.setattr(workzones, "_cached", None)


def test_the_park_alerts_cover_delaware() -> None:
    assert workzones._covers("nps", {"DE"})


def test_a_ride_on_marylands_bank_is_told_of_marylands_feed(two_areas) -> None:
    assert "Maryland's feed not available" in said(TOWPATH)


def test_a_route_that_crosses_into_maryland_between_two_points_in_virginia_is_told(
    two_areas,
) -> None:
    """What is said goes by the route's line: the rider's own points are both in Virginia."""
    ends = [[-77.0710, 38.8967], [-77.0500, 38.8050]]
    plan = workzones.plan_zones(ends, "weekday_offpeak")
    line = [ends[0], [-77.0365, 38.8977], [-77.0070, 38.7900], ends[1]]
    text = workzones.with_work_zones(body(line), plan)["work_zones"]["unchecked"]
    assert "Maryland's feed not available" in text
