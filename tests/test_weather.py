"""Weather along a route (Stephen 2026-10-24; core.weather, POST /api/weather/check)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from core import weather

# 6 PM in Washington.
NOW = datetime(2026, 10, 24, 22, 0, tzinfo=UTC).timestamp()


def steps(amounts):
    """15-minute steps from NOW: (end of step, inches)."""
    return [(NOW + 900 * (i + 1), a) for i, a in enumerate(amounts)]


def alert(
    event,
    severity="Severe",
    ident="a1",
    status="Actual",
    kind="Alert",
    onset=None,
    ends=None,
    instruction=None,
):
    return {
        "id": ident,
        "properties": {
            "id": ident,
            "event": event,
            "severity": severity,
            "status": status,
            "messageType": kind,
            "onset": onset or "2026-10-24T17:30:00-04:00",
            "ends": ends or "2026-10-24T19:00:00-04:00",
            "expires": "2026-10-24T18:30:00-04:00",
            "areaDesc": "District of Columbia",
            "instruction": instruction,
        },
    }


def rain_doc(amounts_by_point):
    """Open-Meteo's answer: steps ending every 15 minutes from the step after NOW."""
    docs = []
    for amounts in amounts_by_point:
        times = [int(NOW) + 900 * (i + 1) for i in range(len(amounts))]
        docs.append({"minutely_15": {"time": times, "precipitation": amounts}})
    return docs if len(docs) > 1 else docs[0]


class Fake:
    """The two services, answering by URL; every URL asked is kept."""

    def __init__(self, alerts=None, rain=None, fail=()):
        self.alerts = alerts or {}
        self.rain = rain
        self.fail = set(fail)
        self.asked: list[str] = []

    def __call__(self, url, timeout):
        self.asked.append(url)
        assert timeout <= weather.TIMEOUT_S
        if url.startswith(weather.ALERTS_URL):
            if "alerts" in self.fail:
                raise weather.Unavailable("HTTP 503")
            point = url.split("point=")[1].replace("%2C", ",")
            return json.dumps({"features": self.alerts.get(point, [])}).encode()
        if "rain" in self.fail:
            raise weather.Unavailable("URLError")
        return json.dumps(self.rain).encode()


@pytest.mark.parametrize(
    "event, severity, kept",
    [
        ("Tornado Warning", "Extreme", True),
        ("Severe Thunderstorm Warning", "Severe", True),
        ("Flash Flood Watch", "Severe", True),
        ("Heat Advisory", "Moderate", True),
        ("Special Weather Statement", "Moderate", True),
        ("Air Quality Alert", "Unknown", True),
        ("Hydrologic Outlook", "Minor", False),
        ("Small Craft Advisory", "Minor", False),
        ("Gale Warning", "Severe", False),
        ("Rip Current Statement", "Moderate", False),
        ("Freeze Warning", "Severe", False),
        ("Frost Advisory", "Minor", False),
    ],
)
def test_only_the_alerts_that_matter_on_a_bike(event, severity, kept) -> None:
    assert weather.relevant(alert(event, severity)["properties"]) is kept


def test_tests_and_cancellations_are_left_out() -> None:
    assert not weather.relevant(alert("Tornado Warning", status="Test")["properties"])
    assert not weather.relevant(alert("Tornado Warning", kind="Cancel")["properties"])
    assert weather.relevant(alert("Tornado Warning", kind="Update")["properties"])


def test_an_alert_as_the_page_gets_it() -> None:
    words = "Move to an interior room.  " + "Stay put. " * 80
    [out] = weather.parse_alerts(
        {"features": [alert("Tornado Warning", "Extreme", instruction=words)]}, (38.9, -77.03)
    )
    assert out["event"] == "Tornado Warning" and out["severity"] == "Extreme"
    assert out["ends"] == "2026-10-24T19:00:00-04:00"
    assert out["url"] == "https://forecast.weather.gov/MapClick.php?lat=38.90&lon=-77.03"
    assert out["instruction"].startswith("Move to an interior room. Stay")
    assert len(out["instruction"]) <= weather.INSTRUCTION_MAX and out["instruction"].endswith("…")


def test_first_rain_is_where_the_rider_will_be() -> None:
    points = [(-77.0, 38.9, 0), (-77.0, 39.0, 1800), (-77.0, 39.1, 3600)]
    dry, wet_later, wet = [0.0] * 8, [0.0, 0.0, 0.0, 0.0, 0.05, 0.05, 0, 0], [0.2] * 8
    # Rain at the first point only after the rider has left it; the second point is dry at 30
    # min; the third has rain as the rider gets there (60 min: the step from 60 to 75 min).
    out = weather.first_rain(points, [steps(wet_later), steps(dry), steps(wet_later)], NOW)
    assert out == {
        "index": 2,
        "offset_s": 3600,
        "starts_in_s": 3600,
        "inches": 0.05,
        "heavy": False,
        "snow": False,
    }
    assert weather.first_rain(points, [steps(dry)] * 3, NOW) is None
    assert weather.first_rain(points, [steps(wet), steps(dry), steps(dry)], NOW)["heavy"] is True


def test_the_first_rain_says_when_it_is_snow() -> None:
    """The 15-minute `precipitation` holds snow too; the weather code tells which."""
    point = [(-77.0, 38.9, 0)]
    for code, snow in ((73, True), (85, True), (61, False), (66, False), (None, False)):
        assert weather.first_rain(point, [[(NOW + 900, 0.03, code)]], NOW)["snow"] is snow


def storm_doc(codes, gusts, winds=None):
    """One point's 15-minute answer with weather codes and gusts (dry throughout)."""
    times = [int(NOW) + 900 * (i + 1) for i in range(len(codes))]
    return {
        "minutely_15": {
            "time": times,
            "precipitation": [0.0] * len(codes),
            "weather_code": codes,
            "wind_gusts_10m": gusts,
            "wind_speed_10m": winds or [5.0] * len(codes),
        }
    }


def test_a_storm_or_gale_is_found_where_the_rider_will_be() -> None:
    """Stephen 2026-12-04: thunder, hail and gales need acting on mid-ride."""
    points = [(-77.0, 38.9, 0), (-77.0, 39.0, 1800)]
    calm = weather.parse_rain(storm_doc([3] * 8, [10.0] * 8), 1)[0]
    # A thunderstorm with hail at the second point from 30 min, gusts to 52 mph from 30 min.
    stormy = weather.parse_rain(
        storm_doc([3, 3, 96, 96, 95, 3, 3, 3], [10, 20, 52, 40, 30, 10, 10, 10]), 1
    )[0]
    storm = weather.first_storm(points, [calm, stormy], NOW)
    assert storm == {"index": 1, "offset_s": 1800, "starts_in_s": 1800, "hail": True}
    gale = weather.first_gale(points, [calm, stormy], NOW)
    assert gale == {"index": 1, "offset_s": 1800, "starts_in_s": 1800, "gust_mph": 52}
    assert weather.first_storm(points, [calm, calm], NOW) is None
    assert weather.first_gale(points, [calm, calm], NOW) is None
    # Sustained wind at the Wind Advisory's 31 mph counts with no gust given.
    windy = weather.parse_rain(storm_doc([3] * 8, [None] * 8, [31.0] * 8), 1)[0]
    assert weather.first_gale(points[:1], [windy], NOW)["gust_mph"] == 31
    # An answer without codes or wind (rain only) finds neither.
    rain_only = weather.parse_rain(rain_doc([[0.0] * 8]), 1)[0]
    assert weather.first_storm(points[:1], [rain_only], NOW) is None
    assert weather.first_gale(points[:1], [rain_only], NOW) is None


def test_the_check_asks_for_codes_and_gusts_in_mph() -> None:
    fake = Fake(rain=storm_doc([95] * 8, [10.0] * 8))
    out = weather.Weather(fetch=fake, clock=lambda: NOW).check([(-77.03, 38.9, 0)])
    asked = next(u for u in fake.asked if u.startswith(weather.RAIN_URL))
    assert "weather_code" in asked and "wind_gusts_10m" in asked and "wind_speed_unit=mph" in asked
    assert out["storm"]["hail"] is False and out["gale"] is None and out["rain"] is None


def test_rain_past_the_forecast_is_not_looked_for() -> None:
    assert weather.first_rain([(-77.0, 38.9, 5 * 3600)], [[(NOW + 900, 1.0)]], NOW) is None


def test_the_check_rounds_points_and_shares_answers() -> None:
    fake = Fake(
        alerts={
            "38.90,-77.03": [alert("Severe Thunderstorm Warning")],
            "39.29,-76.61": [
                alert("Severe Thunderstorm Warning"),
                alert("Heat Advisory", "Moderate", "a2"),
            ],
        },
        rain=rain_doc([[0.0] * 8, [0.0, 0.0, 0.0, 0.0, 0.3, 0, 0, 0]]),
    )
    w = weather.Weather(fetch=fake, clock=lambda: NOW)
    points = [(-77.03214, 38.90123, 0), (-77.0301, 38.8999, 300), (-76.6122, 39.2904, 3600)]
    out = w.check(points)
    # Two cells, not three points; no unrounded coordinate leaves the server.
    assert len([u for u in fake.asked if u.startswith(weather.ALERTS_URL)]) == 2
    assert not any("38.901" in u or "77.032" in u for u in fake.asked)
    assert [a["event"] for a in out["alerts"]] == ["Severe Thunderstorm Warning", "Heat Advisory"]
    assert out["rain"]["index"] == 2 and out["rain"]["heavy"] is True
    assert out["unchecked"] == []
    # Asked again inside the 2 minutes: nothing new is fetched.
    before = len(fake.asked)
    w.check(points)
    assert len(fake.asked) == before


def test_nothing_is_kept_past_two_minutes() -> None:
    clock = [NOW]
    fake = Fake(rain=rain_doc([[0.0] * 8]))
    w = weather.Weather(fetch=fake, clock=lambda: clock[0])
    w.check([(-77.0, 38.9, 0)])
    clock[0] += weather.KEEP_S
    w.check([(-77.0, 38.9, 0)])
    assert len(fake.asked) == 4
    assert all(at >= clock[0] - weather.KEEP_S for at, _ in w._alerts.values())


def test_a_quiet_server_drops_the_cells_on_its_own() -> None:
    """No later check needed: a sweep drops each answer once it is KEEP_S old."""
    clock = [NOW]
    timers: list[tuple[float, object]] = []
    fake = Fake(rain=rain_doc([[0.0] * 8]))
    w = weather.Weather(
        fetch=fake, clock=lambda: clock[0], later=lambda d, f: timers.append((d, f))
    )
    w.check([(-77.0, 38.9, 0)])
    assert len(timers) == 1 and timers[0][0] == weather.KEEP_S
    clock[0] += 60
    w.check([(-77.1, 38.9, 0)])  # a second cell, a minute later: no second timer
    assert len(timers) == 1
    clock[0] += 60
    timers.pop()[1]()
    # The first cell is gone at 2 minutes; the second is swept when it turns 2 minutes old.
    assert set(w._alerts) == {weather.cell(-77.1, 38.9)}
    assert timers[0][0] == pytest.approx(60)
    clock[0] += 60
    timers.pop()[1]()
    assert not w._alerts and not w._rain and not timers


def test_until_is_the_hazards_end_never_the_messages_expiry() -> None:
    feature = alert("Special Weather Statement", "Moderate")
    feature["properties"]["ends"] = None
    [out] = weather.parse_alerts({"features": [feature]}, (38.9, -77.03))
    assert out["ends"] is None


def test_an_alert_ahead_that_ends_before_the_rider_gets_there_is_left_out() -> None:
    moment = datetime.fromtimestamp(NOW, UTC)
    # Ends at 7 PM; the point is reached at 8 PM: gone. Reached at 7:15 PM: within the slack.
    ends = {"ends": "2026-10-24T19:00:00-04:00", "onset": None}
    assert not weather.in_ride(ends, moment, 3 * 3600, at_s=2 * 3600)
    assert weather.in_ride(ends, moment, 3 * 3600, at_s=75 * 60)


def test_an_alert_over_before_the_ride_or_after_it_is_left_out() -> None:
    moment = datetime.fromtimestamp(NOW, UTC)
    assert not weather.in_ride({"ends": "2026-10-24T13:00:00-04:00", "onset": None}, moment, 3600)
    assert not weather.in_ride({"onset": "2026-10-24T20:00:00-04:00", "ends": None}, moment, 3600)
    assert weather.in_ride({"onset": "2026-10-24T14:30:00-04:00", "ends": None}, moment, 3600)


def test_the_check_leaves_out_alerts_outside_the_ride() -> None:
    # Leaving at 6 PM, at the second point at 8 PM, which is the ride's end.
    fake = Fake(
        alerts={
            "38.90,-77.00": [
                alert("Heat Advisory", "Moderate", "now"),
                alert("Flash Flood Watch", ident="later", onset="2026-10-24T21:00:00-04:00"),
            ],
            "39.29,-76.61": [
                alert(
                    "Severe Thunderstorm Warning", ident="ended", ends="2026-10-24T19:00:00-04:00"
                )
            ],
        },
        rain=rain_doc([[0.0] * 8, [0.0] * 8]),
    )
    w = weather.Weather(fetch=fake, clock=lambda: NOW)
    out = w.check([(-77.0, 38.9, 0), (-76.61, 39.29, 2 * 3600)])
    assert [a["id"] for a in out["alerts"]] == ["now"]


def test_a_service_down_is_said_not_failed() -> None:
    w = weather.Weather(fetch=Fake(fail=("alerts", "rain")), clock=lambda: NOW)
    out = w.check([(-77.0, 38.9, 0)])
    assert out == {
        "alerts": [],
        "rain": None,
        "storm": None,
        "gale": None,
        "unchecked": ["alerts", "rain"],
    }


def test_some_points_unanswered_is_said_unchecked() -> None:
    class Partly(Fake):
        def __call__(self, url, timeout):
            if url.startswith(weather.ALERTS_URL) and "39.30" in url.replace("%2C", ","):
                self.asked.append(url)
                raise weather.Unavailable("HTTP 503")
            return super().__call__(url, timeout)

    fake = Partly(rain=rain_doc([[0.0] * 8, [0.0] * 8]))
    w = weather.Weather(fetch=fake, clock=lambda: NOW)
    out = w.check([(-77.0, 38.9, 0), (-76.6, 39.3, 600)])
    assert out["unchecked"] == ["alerts"]


def test_a_service_down_is_not_asked_again_for_a_minute() -> None:
    clock = [NOW]
    fake = Fake(fail=("alerts", "rain"))
    w = weather.Weather(fetch=fake, clock=lambda: clock[0])
    w.check([(-77.0, 38.9, 0)])
    asked = len(fake.asked)
    # Inside the minute: neither service is asked, and both are said unchecked.
    clock[0] += weather.DOWN_S - 1
    out = w.check([(-77.0, 38.9, 0), (-76.6, 39.3, 600)])
    assert len(fake.asked) == asked
    assert out["unchecked"] == ["alerts", "rain"]
    # A cell kept from before the outage does not make the rest of a new route checked.
    w._alerts[weather.cell(-77.0, 38.9)] = (clock[0], [])
    out = w.check([(-77.0, 38.9, 0), (-76.6, 39.3, 600)])
    assert "alerts" in out["unchecked"] and len(fake.asked) == asked
    w._alerts.clear()
    # Back up after the minute: asked again.
    fake.fail.clear()
    fake.rain = rain_doc([[0.0] * 8])
    clock[0] += 1
    out = w.check([(-77.0, 38.9, 0)])
    assert len(fake.asked) == asked + 2
    assert out["unchecked"] == []


@pytest.mark.parametrize(
    "points, ok",
    [
        ([[-77.0, 38.9, 0]], True),
        ([[-77.0, 38.9, 0]] * weather.MAX_POINTS, True),
        ([[-77.0, 38.9, 0]] * (weather.MAX_POINTS + 1), False),
        ([], False),
        ([[-77.0, 38.9]], False),
        ([[-77.0, 98.9, 0]], False),
        ([[-77.0, 38.9, -1]], False),
        ([[-77.0, 38.9, True]], False),
        ("nope", False),
    ],
)
def test_points_problem(points, ok) -> None:
    assert (weather.points_problem(points) is None) is ok


@pytest.mark.parametrize(
    "point",
    [
        pytest.param([2.35, 48.86, 0], id="Paris"),
        pytest.param([-122.42, 37.77, 0], id="San Francisco"),
        pytest.param([-77.0, 40.5, 0], id="north of the area"),
    ],
)
def test_a_point_outside_the_mapped_area_is_not_checked(point) -> None:
    """Routes are planned only inside COVERAGE_BBOX, so the check is too; the inside points
    still are."""
    inside = [-77.031, 38.901, 0]
    assert weather.points_problem([inside, point]) is None
    assert weather.inside_coverage([inside, point]) == [inside]


@pytest.mark.django_db
def test_a_rider_roaming_past_the_edge_still_hears_the_alerts_inside(client, monkeypatch) -> None:
    """A point over the edge leaves the alerts and rain unchecked, never the whole check refused
    (a 400 the page reads as "no alerts")."""
    fake = Fake(
        alerts={"38.90,-77.03": [alert("Tornado Warning", "Extreme")]}, rain=rain_doc([[0.0] * 8])
    )
    monkeypatch.setattr(weather, "_shared", weather.Weather(fetch=fake, clock=lambda: NOW))
    r = client.post(
        "/api/weather/check",
        data=json.dumps({"points": [[-77.031, 38.901, 0], [-77.0, 40.5, 600]]}),
        content_type="application/json",
        HTTP_X_FORWARDED_FOR="198.51.100.13",
    )
    assert r.status_code == 200
    assert [a["event"] for a in r.json()["alerts"]] == ["Tornado Warning"]
    assert r.json()["unchecked"] == ["alerts", "rain"]


@pytest.mark.django_db
def test_rain_ahead_of_a_rider_riding_back_in_is_placed_among_the_points_sent(
    client, monkeypatch
) -> None:
    """The page reads the rain's index against the points it sent, past the edge or not."""
    dry, wet_at_30_min = [0.0] * 8, [0.0, 0.0, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0]
    fake = Fake(rain=rain_doc([dry, wet_at_30_min]))
    monkeypatch.setattr(weather, "_shared", weather.Weather(fetch=fake, clock=lambda: NOW))
    r = client.post(
        "/api/weather/check",
        data=json.dumps(
            {"points": [[-77.0, 40.5, 0], [-77.031, 38.901, 600], [-76.61, 39.29, 1800]]}
        ),
        content_type="application/json",
        HTTP_X_FORWARDED_FOR="198.51.100.14",
    )
    assert r.status_code == 200
    assert r.json()["rain"]["index"] == 2 and r.json()["rain"]["offset_s"] == 1800


@pytest.mark.django_db
def test_the_endpoint(client, monkeypatch) -> None:
    fake = Fake(
        alerts={"38.90,-77.03": [alert("Tornado Warning", "Extreme")]}, rain=rain_doc([[0.0] * 8])
    )
    monkeypatch.setattr(weather, "_shared", weather.Weather(fetch=fake, clock=lambda: NOW))
    headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.12"}
    r = client.post(
        "/api/weather/check",
        data=json.dumps({"points": [[-77.031, 38.901, 0]]}),
        content_type="application/json",
        **headers,
    )
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    assert [a["event"] for a in r.json()["alerts"]] == ["Tornado Warning"]
    bad = client.post(
        "/api/weather/check",
        data=json.dumps({"points": [[-77.0, 38.9]]}),
        content_type="application/json",
        **headers,
    )
    assert bad.status_code == 400
    far = client.post(
        "/api/weather/check",
        data=json.dumps({"points": [[2.35, 48.86, 0]]}),
        content_type="application/json",
        **headers,
    )
    assert far.status_code == 400
    assert far.json() == {"error": "the points are outside the area this map covers"}
