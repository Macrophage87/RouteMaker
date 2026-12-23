"""The same trip in every map area the settings know, served or not yet: a rule written with only
DC to Baltimore in mind fails here under the area's name. The trips are fixtures/test-places.json's
`areas`; frontend/src/lib/everyArea.test.ts runs the page's half on them."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest
from places import AREAS, OUTSIDE
from test_run_plan import db, fake_router, post  # noqa: F401 - fake_router is a fixture

from config import settings as config_settings
from core import closure_agent, geocode, report_log, run_plan, segment_info, workzones
from core.api import RouteIn
from pipeline.restricted_areas import public_route
from routemaker import coverage, deer_closures, describe

KNOWN_AREAS = (*config_settings.KNOWN_COVERAGE_AREAS, *config_settings.KNOWN_JOINED_AREAS)
# An area on purpose without a page for the closure agent to read, with why.
NO_CLOSURE_PAGES: dict[str, str] = {}
NEW_STATES = ("southwest-florida", "western-md-pittsburgh", "west-virginia", "maryland-delaware")
# {check: (what is wrong, the areas it is wrong in)}: each must fail until it is fixed, and then
# its area comes out of here.
KNOWN = {
    "tapped_road": ("a tapped road is named by its state's number, not its street", NEW_STATES),
    "road_on_a_base": ("a public state road through a base is closed", NEW_STATES),
    "no_feed_said": (
        "a ride no work-zone feed covers is not told so",
        ("western-md-pittsburgh", "west-virginia"),
    ),
    "feeds_down": (
        "a feed that does not cover the ride is named when it is down",
        tuple(a for a in KNOWN_AREAS if a != "southwest-florida"),
    ),
    "run_after_dark": (
        "a run's dusk is Washington's",
        ("southwest-florida", "western-md-pittsburgh", "virginia-rest", "west-virginia"),
    ),
}


def every_area(check: str):
    wrong, areas = KNOWN.get(check, ("", ()))
    return pytest.mark.parametrize(
        "area",
        [
            pytest.param(
                a,
                marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=wrong)
                if a in areas
                else (),
            )
            for a in KNOWN_AREAS
        ],
    )


@pytest.fixture(autouse=True)
def every_area_served(settings) -> None:
    settings.COVERAGE_AREAS = dict(config_settings.KNOWN_COVERAGE_AREAS)
    settings.COVERAGE_JOINED = {
        n: config_settings._joined_area(n) for n in config_settings.KNOWN_JOINED_AREAS
    }


def ends(area: str) -> list[list[float]]:
    return [[AREAS[area][end]["lon"], AREAS[area][end]["lat"]] for end in ("from", "to")]


def test_every_area_has_a_sample_trip() -> None:
    on_file = {p.stem for p in config_settings.JOINED_AREAS_DIR.glob("*.json")}
    assert on_file == set(config_settings.KNOWN_JOINED_AREAS)
    assert set(AREAS) == set(KNOWN_AREAS), "each area needs a trip in fixtures/test-places.json"
    for area, trip in AREAS.items():
        states = (
            report_log.AREA_STATES.get(area)
            or json.loads((config_settings.JOINED_AREAS_DIR / f"{area}.json").read_text())["states"]
        )
        assert trip["highway"][0][:2] in states, f"{area}: highway is not its state's"


@every_area("covered")
def test_the_trip_is_covered_by_its_own_area(area: str) -> None:
    joined = area in config_settings.KNOWN_JOINED_AREAS
    RouteIn(points=ends(area), preset="default")
    assert coverage.one_area(ends(area)) == (coverage.HOME if joined else area)
    for point in ends(area):
        assert coverage.joined_area_of(*point) == (area if joined else None)


def test_the_places_outside_are_outside_every_area() -> None:
    assert [p["name"] for p in OUTSIDE if coverage.inside(p["lon"], p["lat"])] == []


@every_area("cue_name")
def test_a_cue_says_the_street_not_the_number(area: str) -> None:
    assert describe.street_label(AREAS[area]["highway"]) == AREAS[area]["highway"][1]


@every_area("tapped_road")
def test_a_tapped_road_and_a_pin_say_the_street_not_the_number(area: str) -> None:
    names = AREAS[area]["highway"]
    # The router's own answer for a road with both; real ones carry far more.
    edge = {"distance": 1.0, "edge_info": {"way_id": 1, "names": names}}
    assert geocode.edge_name([{"edges": [edge]}])["name"] == names[1]
    assert segment_info.edge_facts([edge], 1)["name"] == names[1]


@every_area("road_on_a_base")
def test_a_numbered_state_road_is_public(area: str) -> None:
    assert public_route({"highway": "secondary", "ref": AREAS[area]["highway"][0]})


def closures_said(area: str, monkeypatch, state: str) -> str:
    """What the trip's route says of its closures with every state's feed in `state`."""
    found = workzones.Snapshot(status=dict.fromkeys(workzones.FEEDS, state))
    monkeypatch.setattr(workzones, "snapshot", lambda now=None: found)
    line = {"geometry": {"type": "LineString", "coordinates": ends(area)}, "distance_m": 9000.0}
    body = {**line, "description": [], "description_overview": None}
    plan = workzones.plan_zones(ends(area), "weekday_offpeak")
    return workzones.with_work_zones(body, plan)["work_zones"]["unchecked"] or ""


@every_area("no_feed_said")
def test_a_ride_with_no_feed_says_so(area: str, monkeypatch) -> None:
    said = closures_said(area, monkeypatch, workzones.CURRENT)
    assert said == ("" if AREAS[area]["feeds"] else workzones.pages_only_text())


@every_area("feeds_down")
def test_only_a_feed_that_covers_the_ride_is_named_when_down(area: str, monkeypatch) -> None:
    said = closures_said(area, monkeypatch, workzones.UNAVAILABLE)
    named = [feed for feed in workzones.FEEDS if workzones.NAMES[feed] in said]
    assert named == AREAS[area]["feeds"], said


@every_area("closure_pages")
def test_the_closure_agent_reads_pages_there(area: str) -> None:
    home = area == coverage.HOME
    pages = [s for s in closure_agent.SOURCES if s.map_area == (None if home else area)]
    assert bool(pages) != (area in NO_CLOSURE_PAGES), f"{area}: add its pages, or why it has none"


@every_area("311")
def test_a_problem_goes_to_the_places_own_311(area: str, monkeypatch) -> None:
    for place in (AREAS[area]["from"], AREAS[area]["to"]):
        monkeypatch.setattr(geocode, "area", lambda *a, _names=place["names"], **k: _names)
        found = report_log.where(place["lat"], place["lon"], lang="en")
        assert found == place["report311"], place["name"]


@every_area("search")
def test_search_keeps_to_the_riders_map(area: str, monkeypatch) -> None:
    places = [t["to"] for t in AREAS.values()] + OUTSIDE

    def photon(path: str, params: dict) -> dict:
        """Every place here, cut to the box asked for as Photon does; hides its ranking."""
        box = [float(v) for v in params["bbox"].split(",")]
        return {
            "features": [
                {
                    "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
                    "properties": {"name": p["name"], "osm_key": "leisure", "osm_value": "park"},
                }
                for p in places
                if coverage.in_box(box, p["lon"], p["lat"])
            ]
        }

    monkeypatch.setattr(geocode, "_get", photon)
    lon, lat = ends(area)[0]
    found = geocode.search("xyz", lat=lat, lon=lon, limit=20, lang="en")
    own = coverage.area_of(lon, lat)
    assert {row["name"] for row in found} == {
        AREAS[a]["to"]["name"] for a in KNOWN_AREAS if coverage.area_of(*ends(a)[1]) == own
    }


@every_area("sunset")
def test_sunset_is_the_areas_own(area: str) -> None:
    lon, lat = ends(area)[0]
    sunset = deer_closures.sun_times(date(2026, 12, 21), lat=lat, lon=lon)[1]
    said = datetime.fromisoformat(f"2026-12-21T{AREAS[area]['sunset']}")
    off = sunset.astimezone(deer_closures.ZONE).replace(tzinfo=None) - said
    assert abs(off) < timedelta(minutes=3), f"sunset {sunset.astimezone(deer_closures.ZONE)}"


@db
@every_area("run_after_dark")
def test_a_run_is_after_dark_by_the_areas_own_dusk(area: str, client, fake_router) -> None:  # noqa: F811
    lon, lat = ends(area)[0]
    today = datetime.now(deer_closures.ZONE).date()
    for month in (6, 12):
        day = date(today.year, month, 21)
        if day <= today:
            day = day.replace(year=today.year + 1)
        twilight = run_plan.CIVIL_TWILIGHT_DEG
        dusk = deer_closures.sun_times(day, lat=lat, lon=lon, altitude_deg=twilight)[1]
        # Ten minutes' grace; the stand-in router's run is 10 min, so it is done before dusk.
        for minutes, dark in ((-22, False), (10, True)):
            at = (dusk + timedelta(minutes=minutes)).isoformat()
            body = {"points": [[lon, lat], [lon + 0.005, lat]], "preset": "run", "depart_at": at}
            response = post(client, body)
            assert response.status_code == 200, response.content
            assert response.json()["run"]["dark"] is dark, f"{area}, leaving {at}"
