"""The ride weather sheet's hours (Stephen 2026-12-03; core.ride_weather, /api/weather/hours)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from core import ride_weather, weather

# 2 PM in Washington.
NOW = datetime(2026, 12, 3, 19, 0, tzinfo=UTC).timestamp()
HOUR0 = int(NOW) - 3600
GRID = "https://api.weather.gov/gridpoints/LWX/97,71"


def forecast_doc(count, hours=4):
    one = {
        "hourly": {
            "time": [HOUR0 + 3600 * i for i in range(hours)],
            "temperature_2m": [33.0] * hours,
            "dew_point_2m": [30.0] * hours,
            "wind_speed_10m": [12.0] * hours,
            "wind_gusts_10m": [25.0] * hours,
            "wind_direction_10m": [315] * hours,
            "rain": [0.0, 0.03, 0.0, None][:hours],
            "showers": [0.0, 0.02, None, None][:hours],
            "precipitation_probability": [10, 60, 20, 0][:hours],
            "snow_depth": [0.5] * hours,  # feet
            "snowfall": [0.2] * hours,  # inches (precipitation_unit=inch)
            "weather_code": [3, 61, 3, 0][:hours],
            "visibility": [52800.0] * hours,  # feet
            "et0_fao_evapotranspiration": [0.0042, 0.001, 0.0, 0.0][:hours],
        }
    }
    return [one] * count if count > 1 else one


def grid_doc():
    return {
        "properties": {
            # 30 °C for two hours from the hour before NOW, then 20 °C.
            "wetBulbGlobeTemperature": {
                "values": [
                    {"validTime": "2026-12-03T18:00:00+00:00/PT2H", "value": 30.0},
                    {"validTime": "2026-12-03T20:00:00+00:00/PT1H", "value": 20.0},
                ]
            },
            "probabilityOfThunder": {
                "values": [{"validTime": "2026-12-03T19:00:00+00:00/PT1H", "value": 15}]
            },
        }
    }


class Fake:
    def __init__(self, fail=()):
        self.fail = set(fail)
        self.asked: list[str] = []

    def __call__(self, url, timeout):
        self.asked.append(url)
        assert timeout <= weather.TIMEOUT_S
        if url.startswith(ride_weather.FORECAST_URL):
            if "forecast" in self.fail:
                raise weather.Unavailable("HTTP 503")
            count = url.split("latitude=")[1].split("&")[0].count("%2C") + 1
            return json.dumps(forecast_doc(count)).encode()
        if "grid" in self.fail:
            raise weather.Unavailable("HTTP 500")
        if url.startswith(ride_weather.POINTS_URL):
            return json.dumps({"properties": {"forecastGridData": GRID}}).encode()
        assert url == GRID
        return json.dumps(grid_doc()).encode()


def hours(fake, clock=lambda: NOW):
    return ride_weather.Hours(fetch=fake, clock=clock, later=lambda delay, run: None)


def test_hours_in_the_pages_names_and_units() -> None:
    out = hours(Fake()).check([(-77.031, 38.901)])
    [cell] = out["cells"]
    assert out["at"] == [0] and out["unchecked"] == [] and out["checked"] == round(NOW)
    assert cell["time"][:2] == [HOUR0, HOUR0 + 3600]
    assert cell["temp_f"][0] == 33.0 and cell["wind_from"][0] == 315
    assert cell["snow_in"][0] == 6.0  # 0.5 ft
    assert cell["snowfall_in"][0] == 0.2  # new snow, already inches
    assert cell["vis_mi"][0] == 10.0  # 52,800 ft
    # An hour's drying is thousandths of an inch: kept to three places, not rounded to nothing.
    assert cell["et_in"][:2] == [0.004, 0.001]
    assert cell["rain_pct"][1] == 60 and cell["code"][1] == 61
    # The NWS's WBGT in °F on each hour it covers; none where it has no value.
    assert cell["wbgt_f"] == [86.0, 86.0, 68.0, None]
    assert cell["thunder_pct"] == [None, 15, None, None]


def test_snow_is_not_counted_as_rain() -> None:
    """Open-Meteo's `precipitation` holds snow too, so rain is its rain and showers."""
    fake = Fake()
    [cell] = hours(fake).check([(-77.031, 38.901)])["cells"]
    assert cell["rain_in"] == [0.0, 0.05, 0.0, None]
    assert "showers_in" not in cell
    asked = next(u for u in fake.asked if u.startswith(ride_weather.FORECAST_URL))
    assert "precipitation%2C" not in asked and "%2Crain%2Cshowers%2C" in asked


def test_points_are_rounded_and_cells_shared() -> None:
    fake = Fake()
    out = hours(fake).check([(-77.031, 38.901), (-77.0312, 38.9013), (-76.61, 39.29)])
    assert out["at"] == [0, 0, 1] and len(out["cells"]) == 2
    [forecast] = [u for u in fake.asked if u.startswith(ride_weather.FORECAST_URL)]
    assert "latitude=38.90%2C39.29" in forecast and "past_days=1" in forecast
    assert f"{ride_weather.POINTS_URL}/38.90,-77.03" in fake.asked
    assert not any("38.901" in u or "-77.031" in u for u in fake.asked)


def test_answers_are_kept_two_minutes_only() -> None:
    fake, now = Fake(), [NOW]
    check = hours(fake, clock=lambda: now[0])
    check.check([(-77.031, 38.901)])
    asked = len(fake.asked)
    now[0] += 60
    check.check([(-77.031, 38.901)])
    assert len(fake.asked) == asked
    now[0] += weather.KEEP_S
    check.check([(-77.031, 38.901)])
    assert len(fake.asked) == asked * 2


def test_a_sweep_drops_the_cells_with_no_other_check() -> None:
    swept, now = [], [NOW]
    check = ride_weather.Hours(
        fetch=Fake(), clock=lambda: now[0], later=lambda delay, run: swept.append(run)
    )
    check.check([(-77.031, 38.901)])
    assert check._forecast and check._grid and len(swept) == 1
    now[0] += weather.KEEP_S
    swept[0]()
    assert not check._forecast and not check._grid


def test_without_the_nws_grid_the_heat_is_unchecked_not_guessed() -> None:
    out = hours(Fake(fail={"grid"})).check([(-77.031, 38.901)])
    assert out["unchecked"] == ["wbgt"]
    assert out["cells"][0]["wbgt_f"] == [None] * 4 and out["cells"][0]["temp_f"][0] == 33.0


def test_one_grid_cell_failing_leaves_the_nws_alone_for_a_while() -> None:
    """A slow or failing NWS must not hold the next route's request too (v0.34.0 review)."""

    class OneFails(Fake):
        def __call__(self, url, timeout):
            if url.startswith(f"{ride_weather.POINTS_URL}/39.29"):
                self.asked.append(url)
                raise weather.Unavailable("timed out")
            return super().__call__(url, timeout)

    fake = OneFails()
    check = hours(fake)
    out = check.check([(-77.031, 38.901), (-76.61, 39.29)])
    assert out["unchecked"] == []  # the cell that answered stands for both
    asked = len(fake.asked)
    check.check([(-76.9, 38.95)])
    assert not any(u.startswith(ride_weather.POINTS_URL) for u in fake.asked[asked:])


def test_without_the_forecast_it_says_so() -> None:
    out = hours(Fake(fail={"forecast"})).check([(-77.031, 38.901)])
    assert out["unchecked"] == ["forecast"] and out["cells"][0]["time"] == []


@pytest.mark.django_db
def test_the_endpoint(client, monkeypatch) -> None:
    monkeypatch.setattr(ride_weather, "_shared", hours(Fake()))
    headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.21"}
    r = client.post(
        "/api/weather/hours",
        data=json.dumps({"points": [[-77.031, 38.901], [-77.0, 40.5]]}),
        content_type="application/json",
        **headers,
    )
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    assert r.json()["at"] == [0, None]
    bad = client.post(
        "/api/weather/hours",
        data=json.dumps({"points": [[-77.0, 38.9, 0]]}),
        content_type="application/json",
        **headers,
    )
    assert bad.status_code == 400
    far = client.post(
        "/api/weather/hours",
        data=json.dumps({"points": [[2.35, 48.86]]}),
        content_type="application/json",
        **headers,
    )
    assert far.status_code == 400


def test_winter_storms_reach_the_rider() -> None:
    props = {"status": "Actual", "messageType": "Alert", "severity": "Moderate"}
    for event in ("Winter Storm Warning", "Ice Storm Warning", "Winter Storm Watch"):
        assert weather.relevant({**props, "event": event})
