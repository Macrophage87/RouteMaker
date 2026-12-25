"""A dock the rider found not working (Stephen, 2026-12-25: "to be used if that dock isn't working
and to route to the closest next one"): `avoid_stations` on POST /api/route."""

from __future__ import annotations

import pytest
from test_bikeshare import DUPONT, UNION, free, run, snapshot
from test_bikeshare_api import body, world  # noqa: F401
from test_route_api import db, post

from core import bikeshare, gbfs, presets, transit
from core.bikeshare import ENDING_DOCK


def plan(snap: gbfs.Snapshot, bike: str = "classic") -> dict:
    services = run(UNION, DUPONT, bike=bike, snap=snap)[1]
    return bikeshare.plan(
        UNION,
        DUPONT,
        bike,
        ENDING_DOCK,
        snap,
        services,
        presets.BIKESHARE_BIKES[bike].speed_kmh,
        closest_start=True,
    )["bikeshare"]


def nearest_with_bikes(snap: gbfs.Snapshot, bike: str = "classic") -> str:
    for _, station in bikeshare._nearest(snap, UNION):
        if bikeshare._can_start(bikeshare._dock_pick(station, snap), bike, snap, 1):
            return station.station_id
    raise AssertionError("no dock with a bike")


@pytest.mark.parametrize("bike", ["classic", "ebike"])
def test_the_plan_starts_at_the_next_closest_dock(bike: str) -> None:
    # A free e-bike beside the rider is not a dock.
    snap = snapshot(free_bikes=free(UNION[0], UNION[1]))
    gone: list[str] = []
    for _ in range(2):
        gone.append(nearest_with_bikes(gbfs.without_stations(snap, gone), bike))
        left = gbfs.without_stations(snap, gone)
        assert plan(left, bike)["start"]["station_id"] == nearest_with_bikes(left, bike)


def test_a_transit_trip_leaves_it_out_too() -> None:
    snap = snapshot()
    first = transit._docks(UNION, DUPONT, snap, 3000.0, 3000.0, 1)[0]
    left = gbfs.without_stations(snap, [first.station_id])
    assert transit._docks(UNION, DUPONT, left, 3000.0, 3000.0, 1)[0].station_id != first.station_id


@db
class TestAvoidStationsInTheRequest:
    def test_the_dock_is_not_used(self, client, world) -> None:  # noqa: F811
        first = post(client, body()).json()["bikeshare"]["start"]["station_id"]
        answer = post(client, body(avoid_stations=[first]))
        assert answer.status_code == 200, answer.content
        assert answer.json()["bikeshare"]["start"]["station_id"] != first

    def test_other_ride_types_refuse_it(self, client, world) -> None:  # noqa: F811
        asked = {"points": [UNION, DUPONT], "preset": "default", "avoid_stations": ["x"]}
        assert post(client, asked).status_code == 400

    def test_at_most_ten(self, client, world) -> None:  # noqa: F811
        ids = [str(i) for i in range(11)]
        assert post(client, body(avoid_stations=ids)).status_code == 400
