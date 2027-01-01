"""Where the bikeshare and transit ride types make sense (`core.ride_places`), as GET /api/coverage
sends it for the device to decide with (the owner, 2026-12-23: "Hide options that wouldn't make
sense like bikeshare where there isn't one")."""

from __future__ import annotations

import base64
import gzip
import json
from datetime import UTC, date, datetime

import pytest

from core import micromobility, ride_places, transit

DAY = date(2026, 12, 23)
SUMMER = date(2027, 6, 15)  # no system closed for its season

# Points in town, away from any station or stop by name.
DC = (-77.0365, 38.8977)
PITTSBURGH = (-79.9959, 40.4406)
FORT_MYERS = (-81.8723, 26.6406)
WINCHESTER = (-78.1633, 39.1857)
LURAY = (-78.4594, 38.6651)

RAIL, BUS, ENDED, NEXT = 0, 1, 2, 3


@pytest.fixture(autouse=True)
def nothing_stored(monkeypatch):
    monkeypatch.setattr(transit, "_stored_built", lambda: None)
    monkeypatch.setattr(transit, "_stored_seen", None)


def schedule(path, stops, start="2026-12-01", days=60):
    """A timetable file laid out as scripts/build_transit_schedule.py writes it."""
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "systems": [
                    {"id": "light", "name": "Light rail", "mode": "rail"},
                    {"id": "buses", "name": "Buses", "mode": transit.BUS},
                    {
                        "id": "old",
                        "name": "Old buses",
                        "mode": transit.BUS,
                        "last_day": "2026-12-20",
                    },
                    {
                        "id": "buses",
                        "name": "Buses",
                        "mode": transit.BUS,
                        "first_day": "2026-12-28",
                    },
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
        "bike": there(places["rail"]) or there(places["bus"]),
        "walk": there(places["walk"]),
    }


@pytest.fixture
def described(tmp_path):
    path = schedule(
        tmp_path / "schedule.json",
        [(DC, BUS), (PITTSBURGH, RAIL), (PITTSBURGH, BUS), (WINCHESTER, BUS)],
    )
    return ride_places.described(path, DAY)


@pytest.mark.usefixtures("every_area")
class TestPlaces:
    def test_dc_has_everything(self, described) -> None:
        assert at(described, DC) == {"bikeshare": True, "bike": True, "walk": True}

    def test_pittsburgh_has_transit_and_pogoh(self, described) -> None:
        assert at(described, PITTSBURGH) == {"bikeshare": True, "bike": True, "walk": True}

    def test_a_town_with_only_a_bus(self, described) -> None:
        assert at(described, WINCHESTER) == {"bikeshare": False, "bike": True, "walk": True}

    def test_fort_myers_has_neither_until_its_buses_are_loaded(self, tmp_path, described) -> None:
        assert at(described, FORT_MYERS) == {"bikeshare": False, "bike": False, "walk": False}
        loaded = schedule(tmp_path / "with-leetran.json", [(FORT_MYERS, BUS)])
        assert at(ride_places.described(loaded, DAY), FORT_MYERS) == {
            "bikeshare": False,
            "bike": True,
            "walk": True,
        }

    def test_a_town_with_none(self, described) -> None:
        assert not any(at(described, LURAY).values())

    def test_bikeshare_is_every_systems_area_and_rebalance_those_with_counts(
        self, tmp_path
    ) -> None:
        """Rebalance Ride needs counts, which we have not of Richmond's."""
        described = ride_places.described(tmp_path / "none.json", SUMMER)
        areas = {o.id: list(o.area) for o in micromobility.OPERATORS if o.licensed}
        assert described["bikeshare"] == list(areas.values())
        richmond = areas["rva"]
        assert described["rebalance"] == [
            areas[i]
            for i in ("cabi", "pogoh", "indego", "citibike", "wolfride", "bluebikes", "reddy")
        ]
        assert richmond[0] < -77.436 < richmond[2] and richmond[1] < 37.5407 < richmond[3]

    def test_a_system_closed_for_the_winter_is_not_offered_then(self, tmp_path) -> None:
        def offered(day: date) -> set[str]:
            boxes = ride_places.described(tmp_path / "none.json", day)["bikeshare"]
            return {o.id for o in micromobility.OPERATORS if list(o.area) in boxes}

        everything = {o.id for o in micromobility.OPERATORS if o.licensed}
        winter = {"chestertown", "susquecycle", "wyoways", "meadville", "wolfride", "mover"}
        winter |= {"valleybike", "minuteman", "port", "portland", "cdphp", "reddy"}
        assert offered(date(2027, 1, 15)) == everything - winter
        assert offered(date(2027, 3, 15)) == everything - (winter - {"chestertown", "reddy"})
        assert offered(date(2027, 4, 1)) == everything


def test_a_system_off_this_deployments_map_is_not_offered(tmp_path, settings) -> None:
    settings.COVERAGE_JOINED = {}
    boxes = ride_places.described(tmp_path / "none.json", SUMMER)["bikeshare"]
    # Chestertown is inside the home map.
    assert boxes == [list(micromobility.BY_ID[i].area) for i in ("cabi", "chestertown")]


class TestTransitSquares:
    def test_no_file_leaves_metro_alone(self, tmp_path) -> None:
        """As `transit.load`: Metro's typical timetable is always there."""
        out = ride_places.described(tmp_path / "none.json", DAY)
        assert at(out, DC) == {"bikeshare": True, "bike": True, "walk": True}
        assert not at(out, WINCHESTER)["bike"]

    @pytest.mark.parametrize("text", ["", "not json", "{}", '{"systems": []', "[]"])
    def test_an_unreadable_file_leaves_transit_unsaid(self, tmp_path, text) -> None:
        """Unknown hides nothing, and the coverage answer still stands."""
        path = tmp_path / "bad.json"
        path.write_text(text)
        assert set(ride_places.described(path, DAY)) == {"bikeshare", "rebalance"}

    def test_a_system_whose_area_is_off_the_map_is_not_counted(
        self, tmp_path, monkeypatch, settings
    ) -> None:
        path = schedule(tmp_path / "area.json", [(WINCHESTER, BUS)])
        name = json.loads(path.read_text())["systems"][BUS]["id"]
        monkeypatch.setattr(transit, "_areas_of", lambda: {name: "somewhere"})
        assert not at(ride_places.described(path, DAY), WINCHESTER)["bike"]
        settings.COVERAGE_JOINED = {"somewhere": {"boxes": ()}}
        assert at(ride_places.described(path, DAY), WINCHESTER)["bike"]

    def test_a_timetable_that_does_not_reach_the_day_is_not_counted(self, tmp_path) -> None:
        path = schedule(tmp_path / "old.json", [(WINCHESTER, BUS)], start="2026-01-01", days=30)
        assert not at(ride_places.described(path, DAY), WINCHESTER)["bike"]

    def test_a_system_that_has_ended_is_not_counted(self, tmp_path) -> None:
        path = schedule(tmp_path / "ended.json", [(WINCHESTER, ENDED), (LURAY, BUS)])
        out = ride_places.described(path, DAY)
        assert not at(out, WINCHESTER)["bike"]
        assert at(ride_places.described(path, date(2026, 12, 19)), WINCHESTER)["bike"]

    def test_a_stop_reaches_as_far_as_the_planner_goes_to_one(self, tmp_path) -> None:
        path = schedule(tmp_path / "one.json", [(WINCHESTER, BUS), (LURAY, RAIL)])
        out = ride_places.described(path, DAY)
        for (lon, lat), how, reach_m in (
            (WINCHESTER, "bike", transit.RIDE_TO_STOP_M),
            (WINCHESTER, "walk", transit.WALK_TO_STOP_M),
            (LURAY, "bike", ride_places.BIKE_REACH_M),
            (LURAY, "walk", transit.WALK_TO_STATION_M),
        ):
            reach = reach_m / 111_320
            assert at(out, (lon, lat - reach * 0.99))[how]
            # A square's rounding is all it adds.
            assert not at(out, (lon, lat - reach - 3 * ride_places.STEP))[how]

    def test_a_timetable_that_has_not_started_leaves_the_one_in_force(self, tmp_path) -> None:
        """As `transit.load`: an agency's next timetable waits for its first day."""
        path = schedule(tmp_path / "next.json", [(WINCHESTER, BUS), (LURAY, NEXT)])
        now = ride_places.described(path, DAY)
        assert at(now, WINCHESTER)["bike"] and not at(now, LURAY)["bike"]
        then = ride_places.described(path, date(2026, 12, 28))
        assert at(then, LURAY)["bike"] and not at(then, WINCHESTER)["bike"]

    @pytest.mark.django_db
    def test_the_timetable_the_worker_stored_counts(self, tmp_path, monkeypatch) -> None:
        """Agencies' new timetables go to the database (`core.transit_refresh`), not the file."""
        from core import transit_refresh
        from core.models import BikeshareFeedCache

        body = schedule(tmp_path / "x.json", [(FORT_MYERS, BUS)]).read_bytes()
        BikeshareFeedCache.objects.create(
            key=transit_refresh.SCHEDULE_KEY,
            payload={"gzip": base64.b64encode(gzip.compress(body)).decode()},
            fetched_at=datetime(2030, 1, 1, tzinfo=UTC),
        )
        monkeypatch.setattr(transit, "_stored_built", transit_refresh.stored_built)
        none = tmp_path / "none.json"
        assert at(ride_places.described(none, DAY), FORT_MYERS)["bike"]
        older = schedule(tmp_path / "older.json", [(WINCHESTER, BUS)])
        out = ride_places.described(older, DAY)
        assert at(out, FORT_MYERS)["bike"] and not at(out, WINCHESTER)["bike"]

    def test_neighbors_are_one_run(self) -> None:
        assert ride_places._rows({(1, 5), (2, 5), (3, 5), (7, 5), (-4, 6)}) == {
            "5": [1, 3, 7, 1],
            "6": [-4, 1],
        }

    def test_a_new_timetable_is_read(self, tmp_path) -> None:
        import os

        path = schedule(tmp_path / "s.json", [(LURAY, BUS)])
        assert not at(ride_places.described(path, DAY), WINCHESTER)["bike"]
        schedule(path, [(WINCHESTER, BUS)])
        os.utime(path, (1, 1))
        assert at(ride_places.described(path, DAY), WINCHESTER)["bike"]

    def test_the_schedule_is_not_loaded_for_it(self, tmp_path, monkeypatch) -> None:
        """`transit.load` keeps most of a worker's memory; the map's first GET must not."""
        monkeypatch.setattr(transit, "load", lambda *_: pytest.fail("loaded"))
        path = schedule(tmp_path / "s.json", [(DC, BUS)])
        assert "transit" in ride_places.described(path, DAY)
