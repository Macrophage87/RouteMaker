"""A party on share bikes (Stephen, 2026-12-12: "the number of people in the party ... so you won't
go to a dock with only 1 bike if you're in a party of 4"): a dock starts the ride only with a bike
of the kind for each rider, and ends it only with a free slot for each (core.bikeshare `party`)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_bikeshare import COLUMBUS, DUPONT, UNION, free, run, set_status, snapshot
from test_bikeshare_api import body, world  # noqa: F401
from test_route_api import db, post

from core import bikeshare, presets, transit
from core.bikeshare import ENDING_DOCK, NoBikeshare


def plan_for(party: int, snap=None, bike="classic", origin=UNION, **extra) -> dict:
    services = run(origin, DUPONT, bike=bike, snap=snap)[1]
    return bikeshare.plan(
        origin,
        DUPONT,
        bike,
        ENDING_DOCK,
        snap or snapshot(),
        services,
        presets.BIKESHARE_BIKES[bike].speed_kmh,
        party=party,
        **extra,
    )["bikeshare"]


def three_classics():
    return set_status(snapshot(), COLUMBUS, bikes=3, ebikes=0)


def test_a_dock_with_fewer_bikes_than_the_party_is_passed_over() -> None:
    # Three classic bikes at the nearest dock: enough for three, not for four.
    options = plan_for(3, three_classics())["options"]
    assert COLUMBUS.name in {o["pickup"]["name"] for o in options}
    plan = plan_for(4, three_classics())
    assert plan["start"]["name"] != COLUMBUS.name
    assert plan["start"]["bikes_available"] >= 4
    assert COLUMBUS.name not in {o["pickup"]["name"] for o in plan["options"]}
    assert any(
        n.startswith(f"The nearest dock, {COLUMBUS.name}")
        and "doesn't have a bike for everyone in your party" in n
        for n in plan["notes"]
    )
    assert any("The nearest dock with 4 classic bikes" in n for n in plan["notes"])


def test_a_party_of_one_is_planned_as_before() -> None:
    assert plan_for(1) == run(UNION, DUPONT)[0]["bikeshare"]


def test_a_dock_with_fewer_free_slots_than_the_party_is_passed_over() -> None:
    alone = plan_for(1)
    end_id = alone["end"]["station_id"]
    snap = snapshot()
    status = dict(snap.status)
    status[end_id] = replace(status[end_id], docks=2)
    snap = replace(snap, status=status)
    assert plan_for(2, snap)["end"]["station_id"] == end_id
    plan = plan_for(3, snap)
    assert plan["end"]["station_id"] != end_id
    assert plan["end"]["docks_available"] >= 3
    pick = bikeshare._dock_pick(next(s for s in snap.stations if s.station_id == end_id), snap)
    assert not bikeshare._can_end(pick, snap, 3)
    assert bikeshare._why_not_end(pick) == bikeshare.FEW_SLOTS_WORDS


def test_a_party_never_starts_at_a_free_floating_ebike() -> None:
    origin = [-77.0300, 38.9000]
    snap = snapshot(free_bikes=free(-77.0302, 38.9001))
    assert plan_for(1, snap, bike="ebike", origin=origin)["start"]["kind"] == "free_bike"
    assert plan_for(2, snap, bike="ebike", origin=origin)["start"]["kind"] == "dock"


def test_a_chosen_dock_without_a_bike_for_each_is_refused_saying_why() -> None:
    with pytest.raises(NoBikeshare) as refusal:
        plan_for(4, three_classics(), pickup_station=COLUMBUS.station_id)
    assert "doesn't have a bike for everyone in your party" in str(refusal.value)


def test_no_dock_with_enough_bikes_says_how_many() -> None:
    status = {k: replace(v, bikes=min(v.bikes, 1), ebikes=0) for k, v in snapshot().status.items()}
    with pytest.raises(NoBikeshare) as refusal:
        plan_for(2, snapshot(status=status))
    assert "has 2 classic bikes right now" in str(refusal.value)


def test_bikeshare_transit_wants_a_bike_and_a_slot_for_each() -> None:
    def docks(a, b, snap, party):
        return transit._docks(a, b, snap, 3000.0, 3000.0, party)

    # One dock with bikes, three of them: enough for three, not for four.
    none = {k: replace(v, bikes=0, ebikes=0) for k, v in snapshot().status.items()}
    three = set_status(snapshot(status=none), COLUMBUS, bikes=3)
    assert docks(UNION, DUPONT, three, 3)[0].name == COLUMBUS.name
    assert docks(UNION, DUPONT, three, 4) is None
    # One dock with room, a single slot: enough for one, not for two.
    full = {k: replace(v, docks=0) for k, v in snapshot().status.items()}
    slot = set_status(snapshot(status=full), COLUMBUS, docks=1)
    assert docks(DUPONT, UNION, slot, 1)[1].name == COLUMBUS.name
    assert docks(DUPONT, UNION, slot, 2) is None


def test_rebalance_wants_a_bike_for_each() -> None:
    snap = set_status(snapshot(), COLUMBUS, bikes=3, ebikes=0, docks=0)
    assert [p.name for _, p in bikeshare.rebalance_starts(UNION, None, "classic", snap)][:1] == [
        COLUMBUS.name
    ]
    names = [p.name for _, p in bikeshare.rebalance_starts(UNION, None, "classic", snap, party=4)]
    assert COLUMBUS.name not in names


@db
class TestPartyInTheRequest:
    @pytest.mark.parametrize("party", [0, 9, "4"])
    def test_a_party_out_of_range_is_refused(self, client, world, party) -> None:  # noqa: F811
        assert post(client, body(party=party)).status_code == 400

    def test_the_party_reaches_the_plan(self, client, world, monkeypatch) -> None:  # noqa: F811
        seen = []
        real = bikeshare.plan

        def spy(*args, **kwargs):
            seen.append(kwargs.get("party"))
            return real(*args, **kwargs)

        monkeypatch.setattr(bikeshare, "plan", spy)
        assert post(client, body(party=4)).status_code == 200
        assert post(client, body()).status_code == 200
        assert seen == [4, 1]

    def test_another_ride_type_ignores_it(self, client, world) -> None:  # noqa: F811
        response = post(client, {"points": [UNION, DUPONT], "preset": "default", "party": 3})
        assert response.status_code == 200, response.content
