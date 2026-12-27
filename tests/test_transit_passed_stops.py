"""Bikeshare and own bike trips that rode back past a stop the train had called at, and trips
ranked on a ride's straight line (Stephen, 2026-12-27, Tenleytown to the Arboretum: "it passed an
obvious stop and then kept going. It should have stopped at NoMa"; "It also somehow expected us to
take the bus a block").

Here the Orange Line runs Federal Triangle, Smithsonian, L'Enfant Plaza, Federal Center SW,
Capitol South, Eastern Market, and the one station tried near `PAST` is Eastern Market, whose ride
there goes by Capitol South.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_route_api import router, segments, standard_router
from test_transit import (
    DOWNTOWN,
    SHARE,
    Straight,
    _dock,
    at,
    installed,
    plan_bike,
    post_transit,
    schedule,
    snapshot,
    stop_named,
)

from core import presets, routing, transit

FIXTURES = (router, segments, installed, schedule)

PAST = [-76.9990, 38.8905]
CAPITOL_SOUTH = [-77.00514, 38.88507]
WHEN = at(2026, 9, 30, 8, 0)


@pytest.fixture(autouse=True)
def one_station(monkeypatch):
    """Only the nearest station is tried, as NoMa was not."""
    monkeypatch.setattr(transit, "STATION_CANDIDATES", 1)
    monkeypatch.setattr(transit, "PER_SYSTEM", 1)


def metro(plan) -> int:
    """The trip on Metro alone."""
    return next(
        i
        for i, o in enumerate(plan.options)
        if [leg.system for leg in o.legs if leg.transit] == ["Metro"]
    )


def ridden(plan, index: int, seconds: float, line) -> tuple[transit.Plan, dict]:
    """The Metro trip with its ride `index` routed along `line`."""
    plan = replace(plan, chosen=metro(plan))
    index %= len(plan.legs)
    leg = plan.legs[index]
    ends = leg.coordinates[0], leg.coordinates[-1]
    return transit.with_rides(plan, {index: seconds}), {index: [ends[0], *line, ends[1]]}


def off_at(schedule, option) -> str:
    return schedule.stops[[leg for leg in option.legs if leg.transit][-1].hop.path[-1]].name


def on_at(schedule, option) -> str:
    return schedule.stops[[leg for leg in option.legs if leg.transit][0].hop.path[0]].name


def test_an_own_bike_trip_gets_off_at_the_stop_its_ride_passes(schedule) -> None:
    plan = plan_bike(schedule, DOWNTOWN, PAST, WHEN)
    timed, lines = ridden(plan, -1, 1200.0, [CAPITOL_SOUTH])
    assert off_at(schedule, timed.option) == "Eastern Market"
    out = transit.at_passed_stops(timed, schedule, DOWNTOWN, PAST, lines, 18.0)
    best = out.options[metro(out)]
    assert off_at(schedule, best) == "Capitol South"
    # Its ride is what was left of the ride that passed it, and the whole trip is quicker.
    assert best.legs[-1].seconds < 1200.0 * 0.6
    assert best.total_s < timed.option.total_s - 300
    # A ride that goes nowhere near it changes nothing.
    index = next(iter(lines))
    away = {index: [lines[index][0], [-76.99, 38.89], lines[index][-1]]}
    assert transit.at_passed_stops(timed, schedule, DOWNTOWN, PAST, away, 18.0) is timed


def test_an_own_bike_trip_gets_on_at_the_stop_its_ride_passes(schedule) -> None:
    plan = plan_bike(schedule, PAST, DOWNTOWN, WHEN)
    timed, lines = ridden(plan, 0, 1200.0, [CAPITOL_SOUTH])
    assert on_at(schedule, timed.option) == "Eastern Market"
    out = transit.at_passed_stops(timed, schedule, PAST, DOWNTOWN, lines, 18.0)
    best = out.options[metro(out)]
    assert on_at(schedule, best) == "Capitol South"
    assert best.total_s < timed.option.total_s - 300


def test_a_bikeshare_trip_gets_off_at_the_passed_stop_only_with_a_bike_there(
    schedule, monkeypatch
) -> None:
    # Bikes at both ends, never a walk: only the bikes are weighed here.
    monkeypatch.setattr(transit, "_walk_from", lambda *_args: None)
    by_market = _dock("b", "7th & Pennsylvania Ave SE", -76.9963, 38.8848, 5, 9)
    by_end = _dock("e", "2nd & A St NE", -76.9992, 38.8906, 1, 9)
    by_downtown = _dock("c", "14th & F St NW", -77.0310, 38.8968, 6, 3)

    def off(bikes: int) -> str:
        by_south = _dock("s", "1st & D St SE", -77.0050, 38.8848, bikes, 9)
        docks = snapshot(by_market, by_end, by_downtown, by_south)
        plan = transit.plan_bikeshare(schedule, DOWNTOWN, PAST, WHEN, Straight(), docks)
        share = [i for i, x in enumerate(plan.options[metro(plan)].legs) if x.mode == transit.SHARE]
        timed, lines = ridden(plan, share[-1], 1500.0, [CAPITOL_SOUTH])
        out = transit.at_passed_stops(
            timed, schedule, DOWNTOWN, PAST, lines, transit.BIKESHARE_SPEED_KMH, docks
        )
        return off_at(schedule, out.options[metro(out)])

    assert off(5) == "Capitol South"
    assert off(0) == "Eastern Market"


def test_a_trip_at_a_passed_stop_is_still_there_when_picked(schedule) -> None:
    plan = plan_bike(schedule, DOWNTOWN, PAST, WHEN)
    timed, lines = ridden(plan, -1, 1200.0, [CAPITOL_SOUTH])
    out = transit.at_passed_stops(timed, schedule, DOWNTOWN, PAST, lines, 18.0)
    key = out.options[metro(out)].key
    assert key not in {o.key for o in plan.options}
    again = transit.plan_bike(schedule, DOWNTOWN, PAST, WHEN, Straight(), 18.0, asked=key)
    picked = transit.choose(again, key, schedule)
    assert picked.picked and picked.asked is None
    assert off_at(schedule, picked.option) == "Capitol South"
    share = transit.plan_bikeshare(schedule, DOWNTOWN, PAST, WHEN, Straight(), SHARE, asked=key)
    assert transit.choose(share, key, schedule).asked is None
    # A key naming a stop that is not there, or is miles off, adds nothing.
    far = stop_named(schedule, "Baltimore Penn Station").index
    for gone in ("a1>p2>e999999", f"a1>p2>e{far}", "nonsense"):
        kept = transit.plan_bike(schedule, DOWNTOWN, PAST, WHEN, Straight(), 18.0, asked=gone)
        assert [o.key for o in kept.options] == [o.key for o in plan.options]


def test_every_option_with_the_same_ride_is_timed_as_it_was_routed() -> None:
    """A bus to the station he started beside, then the same train and the same ride: it kept the
    ride's straight line time and came out first."""
    last = transit.Leg(transit.SHARE, 1300.0, ((0.0, 0.0), (0.03, 0.0)), estimated=True)
    train = transit.Leg(transit.METRO, 1500.0, system="Metro")
    bus = transit.Leg(transit.BUS, 60.0, wait_s=400.0, system="Metrobus")
    other = replace(last, coordinates=((0.0, 0.0), (0.02, 0.0)))
    options = [
        transit.Option("train", (train, last)),
        transit.Option("bus", (bus, train, last)),
        transit.Option("elsewhere", (bus, bus, train, other)),
    ]
    plan = transit.Plan(presets.BIKESHARE_TRANSIT, options, transit.moment_of(WHEN), [])
    timed = transit.with_rides(plan, {1: 2500.0}, keep=False)
    seconds = {o.key: o.legs[-1].seconds for o in timed.options}
    assert seconds == {"train": 2500.0, "bus": 2500.0, "elsewhere": 1300.0}
    ranked = [o.key for o in timed.options]
    assert ranked.index("train") < ranked.index("bus")


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock")
def test_the_answer_gets_off_at_the_passed_stop_and_counts_its_ride_as_routed(
    client, segments, router, installed, monkeypatch
) -> None:
    router(standard_router())
    real = routing.plan

    def plan(points, preset_name, **kwargs):
        """From Eastern Market the calm way goes back by Capitol South; every ride is slower than
        its straight line, and riding the whole way slowest."""
        answer = real(points, preset_name, **kwargs)
        metres = transit._distance(points[0], points[-1])
        line = [points[0], points[-1]]
        answer["duration_s"] = metres / 3.0
        if points[-1] == PAST and transit._distance(points[0], [-76.996, 38.8846]) < 200:
            line = [points[0], CAPITOL_SOUTH, PAST]
            answer["duration_s"] = 1500.0
        elif metres > 2000:
            answer["duration_s"] = 6000.0
        answer["geometry"] = {"type": "LineString", "coordinates": line}
        return answer

    monkeypatch.setattr(routing, "plan", plan)
    body = post_transit(client, [DOWNTOWN, PAST]).json()["transit"]
    chosen = next(o for o in body["options"] if o["chosen"])
    assert "Capitol South" in chosen["label"], body["options"]
    last = body["steps"][-1]
    start = last["coordinates"][0]
    assert last["seconds"] == pytest.approx(transit._distance(start, PAST) / 3.0, abs=1)
    assert body["total_s"] == sum(s["seconds"] + s["wait_s"] for s in body["steps"])
    # Picked from the list, it is that trip again.
    again = post_transit(client, [DOWNTOWN, PAST], transit_option=chosen["key"]).json()["transit"]
    assert next(o for o in again["options"] if o["chosen"])["key"] == chosen["key"]
    assert not again["asked_gone"]
