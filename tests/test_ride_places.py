"""Where the bikeshare and transit ride types make sense (`core.ride_places`), as GET /api/coverage
sends it for the device to decide with (the owner, 2026-12-23: "Hide options that wouldn't make
sense like bikeshare where there isn't one")."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from core import micromobility, ride_places, transit

DAY = date(2026, 12, 23)

# Points in town, away from any station or stop by name.
DC = (-77.0365, 38.8977)
PITTSBURGH = (-79.9959, 40.4406)
FORT_MYERS = (-81.8723, 26.6406)
WINCHESTER = (-78.1633, 39.1857)
LURAY = (-78.4594, 38.6651)

RAIL, BUS, ENDED = 0, 1, 2


def schedule(path, stops, start="2026-12-01", days=60):
    """A timetable file laid out as scripts/build_transit_schedule.py writes it."""
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "systems": [
                    {"name": "Light rail", "mode": "rail"},
                    {"name": "Buses", "mode": transit.BUS},
                    {"name": "Old buses", "mode": transit.BUS, "last_day": "2026-12-20"},
                ],
                "start": start,
                "days": days,
                "stops": [
                    {"name": f'Stop "{i}", [a] {{b}}', "system": system, "point": list(point)}
                    for i, (point, system) in enumerate(stops)
                ],
                "patterns": [{"stops": [0]}],
            }
        )
    )
    return path


def at(described: dict, point) -> dict:
    """What the device reads for a point (frontend/src/lib/ridePlaces.ts `whatIsAt`)."""
    places = described["transit"]
    x, y = ride_places.cell(point)

    def there(rows):
        row = rows.get(str(y), [])
        return any(s <= x < s + n for s, n in zip(row[::2], row[1::2], strict=True))

    return {
        "bikeshare": any(
            w <= point[0] <= e and s <= point[1] <= n for w, s, e, n in described["bikeshare"]
        ),
        "rail": there(places["rail"]),
        "bus": there(places["bus"]),
    }


@pytest.fixture
def described(tmp_path):
    path = schedule(
        tmp_path / "schedule.json",
        [(DC, BUS), (PITTSBURGH, RAIL), (PITTSBURGH, BUS), (WINCHESTER, BUS)],
    )
    return ride_places.described(path, DAY)


class TestPlaces:
    def test_dc_has_everything(self, described) -> None:
        assert at(described, DC) == {"bikeshare": True, "rail": True, "bus": True}

    def test_pittsburgh_has_transit_and_no_bikeshare_routing(self, described) -> None:
        """POGOH's docks are on the map, but no Bikeshare route is planned there."""
        assert at(described, PITTSBURGH) == {"bikeshare": False, "rail": True, "bus": True}

    def test_a_town_with_only_a_bus(self, described) -> None:
        assert at(described, WINCHESTER) == {"bikeshare": False, "rail": False, "bus": True}

    def test_fort_myers_has_neither_until_its_buses_are_loaded(self, tmp_path, described) -> None:
        assert at(described, FORT_MYERS) == {"bikeshare": False, "rail": False, "bus": False}
        loaded = schedule(tmp_path / "with-leetran.json", [(FORT_MYERS, BUS)])
        assert at(ride_places.described(loaded, DAY), FORT_MYERS) == {
            "bikeshare": False,
            "rail": False,
            "bus": True,
        }

    def test_a_town_with_none(self, described) -> None:
        assert not any(at(described, LURAY).values())

    def test_bikeshare_is_the_area_of_the_operator_routing_uses(self, described) -> None:
        assert described["bikeshare"] == [list(micromobility.ROUTING.area)]


class TestTransitSquares:
    def test_no_file_leaves_metro_alone(self, tmp_path) -> None:
        """As `transit.load`: Metro's typical timetable is always there."""
        out = ride_places.described(tmp_path / "none.json", DAY)
        assert at(out, DC) == {"bikeshare": True, "rail": True, "bus": False}
        assert out["transit"]["bus"] == {}

    @pytest.mark.parametrize("text", ["", "not json", "{}", '{"systems": []', "[]"])
    def test_an_unreadable_file_leaves_transit_unsaid(self, tmp_path, text) -> None:
        """Unknown hides nothing, and the coverage answer still stands."""
        path = tmp_path / "bad.json"
        path.write_text(text)
        assert set(ride_places.described(path, DAY)) == {"bikeshare"}

    def test_a_timetable_that_does_not_reach_the_day_is_not_counted(self, tmp_path) -> None:
        path = schedule(tmp_path / "old.json", [(WINCHESTER, BUS)], start="2026-01-01", days=30)
        assert not at(ride_places.described(path, DAY), WINCHESTER)["bus"]

    def test_a_system_that_has_ended_is_not_counted(self, tmp_path) -> None:
        path = schedule(tmp_path / "ended.json", [(WINCHESTER, ENDED), (LURAY, BUS)])
        out = ride_places.described(path, DAY)
        assert not at(out, WINCHESTER)["bus"]
        assert at(ride_places.described(path, date(2026, 12, 19)), WINCHESTER)["bus"]

    def test_a_stop_reaches_as_far_as_the_planner_goes_to_one(self, tmp_path) -> None:
        path = schedule(tmp_path / "one.json", [(WINCHESTER, BUS), (LURAY, RAIL)])
        out = ride_places.described(path, DAY)
        lon, lat = WINCHESTER
        reach = transit.RIDE_TO_STOP_M / 111_320
        assert at(out, (lon, lat + reach * 0.99))["bus"]
        # A square's rounding is all it adds.
        assert not at(out, (lon, lat + reach + 3 * ride_places.STEP))["bus"]
        lon, lat = LURAY
        reach = transit.BIKE_TO_STATION_M / 111_320
        assert at(out, (lon, lat - reach * 0.99))["rail"]
        assert not at(out, (lon, lat - reach - 3 * ride_places.STEP))["rail"]

    def test_neighbors_are_one_run(self) -> None:
        assert ride_places._rows({(1, 5), (2, 5), (3, 5), (7, 5), (-4, 6)}) == {
            "5": [1, 3, 7, 1],
            "6": [-4, 1],
        }

    def test_a_new_timetable_is_read(self, tmp_path) -> None:
        import os

        path = schedule(tmp_path / "s.json", [(LURAY, BUS)])
        assert not at(ride_places.described(path, DAY), WINCHESTER)["bus"]
        schedule(path, [(WINCHESTER, BUS)])
        os.utime(path, (1, 1))
        assert at(ride_places.described(path, DAY), WINCHESTER)["bus"]

    def test_the_schedule_is_not_loaded_for_it(self, tmp_path, monkeypatch) -> None:
        """`transit.load` keeps most of a worker's memory; the map's first GET must not."""
        monkeypatch.setattr(transit, "load", lambda *_: pytest.fail("loaded"))
        path = schedule(tmp_path / "s.json", [(DC, BUS)])
        assert "transit" in ride_places.described(path, DAY)


def test_no_area_known_leaves_bikeshare_unsaid(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(micromobility, "ROUTING", SimpleNamespace(area=None))
    assert "bikeshare" not in ride_places.described(tmp_path / "none.json", DAY)
