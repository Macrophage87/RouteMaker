"""Tide times near a route (Stephen 2026-12-05; core.tides, /api/weather/hours's `shore`)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from core import ride_weather, tides, weather

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC).timestamp()
STATIONS = {
    "stations": [
        {
            "id": "8594900",
            "name": "WASHINGTON, Washington Channel, D.C.",
            "lat": 38.8733,
            "lng": -77.0217,
        },
        {"id": "8574680", "name": "Baltimore", "lat": 39.2667, "lng": -76.5783},
        {"id": "bad", "name": "No id", "lat": 1, "lng": 1},
    ]
}
PREDICTIONS = {
    "predictions": [
        {"t": "2026-12-05 10:05", "v": "2.39", "type": "H"},
        {"t": "2026-12-05 16:48", "v": "-0.045", "type": "L"},
        {"t": "not a time", "v": "1", "type": "H"},
    ]
}


class Fake:
    def __init__(self, fail: bool = False):
        self.urls: list[str] = []
        self.fail = fail

    def __call__(self, url: str, timeout: float) -> bytes:
        self.urls.append(url)
        if self.fail:
            raise weather.Unavailable("TimeoutError")
        return json.dumps(STATIONS if "stations.json" in url else PREDICTIONS).encode()


def test_a_route_by_the_water_gets_the_nearest_station_and_its_highs_and_lows() -> None:
    fake = Fake()
    t = tides.Tides(fetch=fake, clock=lambda: NOW)
    # Rock Creek far from the water, then along the Washington Channel.
    found = t.near([(-77.05, 38.95), (-77.0230, 38.8740)])
    assert found == {
        "station": "WASHINGTON, Washington Channel, D.C.",
        "at": 1,
        "events": [
            {"t": round(datetime(2026, 12, 5, 10, 5, tzinfo=UTC).timestamp()), "high": True},
            {"t": round(datetime(2026, 12, 5, 16, 48, tzinfo=UTC).timestamp()), "high": False},
        ],
    }
    # NOAA is asked for the station's id only, never a place.
    assert "station=8594900" in fake.urls[1] and "38.87" not in fake.urls[1]
    # Both kept: a second route asks nothing.
    t.near([(-77.0230, 38.8740)])
    assert len(fake.urls) == 2


def test_a_route_away_from_the_water_has_no_tide() -> None:
    fake = Fake()
    assert tides.Tides(fetch=fake, clock=lambda: NOW).near([(-77.05, 38.95)]) is None
    assert len(fake.urls) == 1  # the station list only


def test_noaa_down_is_no_tide_and_left_alone_for_a_while() -> None:
    fake = Fake(fail=True)
    t = tides.Tides(fetch=fake, clock=lambda: NOW)
    assert t.near([(-77.0230, 38.8740)]) is None
    assert t.near([(-77.0230, 38.8740)]) is None
    assert len(fake.urls) == 1


def test_shore_samples_are_checked() -> None:
    assert tides.shore_problem([[-77.0, 38.9]]) is None
    assert tides.shore_problem([[-77.0, 38.9, 1]])
    assert tides.shore_problem([[True, 38.9]])
    assert tides.shore_problem([[-77.0, 38.9]] * (tides.MAX_SHORE + 1))
    assert tides.shore_problem("x")


@pytest.mark.django_db
def test_the_endpoint_adds_the_tide_only_when_shore_is_sent(client, monkeypatch) -> None:
    from test_ride_weather import Fake as WeatherFake
    from test_ride_weather import hours

    monkeypatch.setattr(ride_weather, "_shared", hours(WeatherFake()))
    monkeypatch.setattr(tides, "_shared", tides.Tides(fetch=Fake(), clock=lambda: NOW))
    headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.22"}
    plain = client.post(
        "/api/weather/hours",
        data=json.dumps({"points": [[-77.031, 38.901]]}),
        content_type="application/json",
        **headers,
    )
    assert plain.status_code == 200 and "tide" not in plain.json()
    shore = client.post(
        "/api/weather/hours",
        data=json.dumps(
            {"points": [[-77.031, 38.901]], "shore": [[-77.05, 38.95], [-77.023, 38.874]]}
        ),
        content_type="application/json",
        **headers,
    )
    assert shore.status_code == 200
    assert shore.json()["tide"]["at"] == 1


def test_a_slow_noaa_is_left_out_not_waited_for() -> None:
    import threading

    gate = threading.Event()

    def slow(url: str, timeout: float) -> bytes:
        gate.wait(5)
        return json.dumps(STATIONS if "stations.json" in url else PREDICTIONS).encode()

    t = tides.Tides(fetch=slow, clock=lambda: NOW)
    assert t.near_soon([(-77.0230, 38.8740)], wait=0.05) is None
    gate.set()
