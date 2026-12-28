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
    CAPITOL_HILL,
    DOWNTOWN,
    MALL,
    SHARE,
    SlowWalks,
    Straight,
    _dock,
    _missable,
    _shared,
    at,
    installed,
    plan_bike,
    post_transit,
    schedule,
    snapshot,
    stop_named,
)

from core import api, gbfs, presets, routing, transit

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


def test_a_routed_ride_between_two_trains_keeps_its_time(schedule) -> None:
    """Looking for passed stops searched the trip again, its middle ride timed from the straight
    line once more, and that "saved" minutes."""
    baltimore = [-76.6200, 39.3000]
    plan = transit.plan_bike(schedule, PAST, baltimore, at(2026, 9, 30, 7, 0), Straight(), 18.0)
    number, option = next(
        (i, o)
        for i, o in enumerate(plan.options)
        if sum(leg.transit for leg in o.legs) == 2
        and any(x.mode == transit.RIDE for x in o.legs[2:-2])
    )
    plan = replace(plan, chosen=number)
    middle = next(i for i, x in enumerate(option.legs) if i > 1 and x.mode == transit.RIDE)
    timed = transit.with_rides(plan, {0: 1200.0, middle: 900.0})
    ends = [leg.coordinates for leg in timed.legs]
    lines = {0: [ends[0][0], CAPITOL_SOUTH, ends[0][-1]], middle: list(ends[middle])}
    out = transit.at_passed_stops(timed, schedule, PAST, baltimore, lines, 18.0)
    for trip in out.options:
        assert trip.key != timed.option.key or trip.total_s == timed.option.total_s
        for leg in trip.legs:
            if leg.mode == transit.RIDE and leg.coordinates == ends[middle]:
                assert leg.seconds == 900.0


def test_a_picked_trip_is_listed_beside_the_best_of_its_kind() -> None:
    train = transit.Leg(transit.METRO, 600.0, system="Metro")
    slow = transit.Option("a1>p1>e2", (train, transit.Leg(transit.WALK, 900.0)))
    quick = transit.Option("a1>p1>e3", (train, transit.Leg(transit.WALK, 300.0)))
    ranked = transit._ranked(None, [slow, quick], asked=lambda key: key == slow.key)
    assert ranked == [quick, slow]
    assert transit._ranked(None, [slow, quick]) == [quick]


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock")
@pytest.mark.parametrize("swapped", [False, True])
def test_past_the_last_trip_routed_in_turn_the_best_of_them_is_the_answer(
    client, segments, router, installed, monkeypatch, swapped
) -> None:
    """Six trips a minute apart on paper, each slower than the last as routed: the first is the
    best of those routed, never the last, nor one at its paper time."""
    router(standard_router())
    real, real_bike = routing.plan, transit.plan_bike
    seen: dict = {}

    def six(*args, **kwargs):
        found = real_bike(*args, **kwargs)
        trip = next(o for o in found.options if not o.direct)
        ride = trip.legs[0]
        x, y = ride.coordinates[0]
        rest = [leg for leg in trip.legs[1:] if leg.mode != transit.RIDE]
        return replace(
            found,
            options=[
                replace(
                    trip,
                    key=f"t{n}",
                    legs=(
                        replace(
                            ride,
                            seconds=300.0 + 60 * n,
                            coordinates=((x, y), (x + 0.02 + 0.002 * n, y)),
                            penalty_s=0.0,
                        ),
                        *rest,
                    ),
                )
                for n in range(6)
            ],
        )

    def plan(points, preset_name, **kwargs):
        answer = real(points, preset_name, **kwargs)
        number = seen.setdefault((tuple(points[0]), tuple(points[-1])), len(seen))
        answer["duration_s"] = 1200.0 + 300 * number
        return answer

    def at_another_stop(plan, *_args, **_kwargs):
        """The trip just routed, swapped for one at a stop it passed that looks no slower."""
        options = list(plan.options)
        options[plan.chosen] = replace(plan.option, key=plan.option.key + "x")
        return replace(plan, options=options)

    monkeypatch.setattr(transit, "plan_bike", six)
    stays = lambda plan, *_args, **_kwargs: plan  # noqa: E731
    monkeypatch.setattr(transit, "at_passed_stops", at_another_stop if swapped else stays)
    monkeypatch.setattr(routing, "plan", plan)
    body = post_transit(client, [DOWNTOWN, PAST]).json()
    trip = body["transit"]
    chosen = next(o for o in trip["options"] if o["chosen"])
    assert len(seen) <= api.BEST_LEFT_PASSES
    assert body["duration_s"] == 1200.0 and chosen["key"] == "t0"
    ride = next(s for s in trip["steps"] if s["mode"] == "ride")
    assert ride["seconds"] == 1200


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock")
def test_a_picked_trip_is_not_listed_under_one_at_its_straight_line_time(
    client, segments, router, installed, monkeypatch
) -> None:
    """The trip picked at NoMa took 64 min, and the one at Rhode Island Ave was offered above it at
    58 again: 85 when picked."""
    router(standard_router())
    real, real_bike = routing.plan, transit.plan_bike

    def two(*args, **kwargs):
        found = real_bike(*args, **kwargs)
        trip = next(o for o in found.options if not o.direct)
        (x, y), rest = trip.legs[0].coordinates[0], trip.legs[1:]
        rest = tuple(leg for leg in rest if leg.mode != transit.RIDE)

        def by(key: str, seconds: float, east: float) -> transit.Option:
            ends = ((x, y), (x + east, y))
            ride = replace(trip.legs[0], seconds=seconds, coordinates=ends, penalty_s=0.0)
            return replace(trip, key=key, legs=(ride, *rest))

        return replace(found, options=[by("short", 300.0, 0.03), by("picked", 600.0, 0.02)])

    def plan(points, preset_name, **kwargs):
        answer = real(points, preset_name, **kwargs)
        far = points[-1][0] - points[0][0] > 0.025
        answer["duration_s"] = 3000.0 if far else 900.0
        return answer

    monkeypatch.setattr(transit, "plan_bike", two)
    monkeypatch.setattr(transit, "at_passed_stops", lambda plan, *_args, **_kwargs: plan)
    monkeypatch.setattr(routing, "plan", plan)
    body = post_transit(client, [DOWNTOWN, PAST], transit_option="picked").json()
    trip = body["transit"]
    times = {o["key"]: o["total_s"] for o in trip["options"]}
    assert [o["key"] for o in trip["options"] if o["chosen"]] == ["picked"]
    assert body["duration_s"] == 900.0 and not trip["asked_gone"]
    assert [o["key"] for o in trip["options"]] == ["picked", "short"]
    assert times["short"] - times["picked"] >= 2000


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock")
def test_a_routed_trip_whose_walk_then_misses_its_bus_is_not_answered_with(
    client, segments, router, installed, monkeypatch
) -> None:
    """The bus trip rides well as routed, then its walk, drawn, misses the bus: it is gone, though
    the trips left route slower than it did."""
    router(standard_router())
    services = SlowWalks()
    monkeypatch.setattr(gbfs.client, "snapshot", lambda: snapshot())
    monkeypatch.setattr(transit, "RoutingServices", lambda *_args, **_kwargs: services)

    def by_dock(key: str, seconds: float, east: float) -> transit.Option:
        trip = _shared(seconds)
        walk, ride = trip.legs
        dock = (ride.coordinates[0][0] + east, ride.coordinates[0][1])
        walk = replace(walk, coordinates=(walk.coordinates[0], dock))
        return replace(
            trip,
            key=key,
            legs=(walk, replace(ride, coordinates=(dock, ride.coordinates[1]))),
        )

    def planned(_schedule, _a, _b, when, *_args, **_kwargs):
        moment = transit.moments_of(when)[0]
        trips = [_missable(moment, "share"), by_dock("A", 1800.0, 0.0), by_dock("B", 2200.0, 0.004)]
        return transit.Plan(presets.BIKESHARE_TRANSIT, trips, moment, [])

    monkeypatch.setattr(transit, "plan_bikeshare", planned)
    real, times = routing.plan, iter([200.0, 4000.0])

    def plan(points, preset_name, **kwargs):
        answer = real(points, preset_name, **kwargs)
        answer["duration_s"] = next(times, 5000.0)
        return answer

    monkeypatch.setattr(routing, "plan", plan)
    trip = post_transit(
        client,
        [CAPITOL_HILL, DOWNTOWN],
        presets.BIKESHARE_TRANSIT,
        depart_at="2026-09-30T08:00:00-04:00",
    ).json()["transit"]
    assert "bus-share" not in {o["key"] for o in trip["options"]}
    assert trip["key"] == "A" and trip["steps"][-1]["mode"] == "bikeshare"


def test_a_direct_bus_is_found_past_the_nearest_stops(schedule, monkeypatch) -> None:
    """Harrisburg's bus 9 and Richmond's Pulse stop within reach, past the 8 nearest stops."""
    bus = next(p for p in schedule.patterns if schedule.systems[p.system].mode == transit.BUS)
    start, end = (list(schedule.stops[bus.stops[i]].point) for i in (0, -1))
    start[0] += 0.002  # a short walk from the stop

    def buses(plan) -> set[str]:
        return {leg.lines[0] for o in plan.options for leg in o.legs if leg.mode == transit.BUS}

    near = transit.plan_walk_transit(schedule, start, end, WHEN, Straight())
    assert bus.route in buses(near)
    monkeypatch.setattr(transit, "BUS_STOPS_NEAR", 0)
    for plan in (
        transit.plan_walk_transit(schedule, start, end, WHEN, Straight()),
        transit.plan_bike(schedule, start, end, WHEN, Straight(), 18.0),
        transit.plan_bikeshare(schedule, start, end, WHEN, Straight(), SHARE),
    ):
        assert bus.route in buses(plan), plan.mode


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock")
def test_a_slow_router_still_draws_the_picked_trips_walk(
    client, segments, router, installed, monkeypatch
) -> None:
    """Routing the trips listed above the picked one took the time its walk had to be drawn in:
    the walk stayed 5 min on paper, not 15, and a bus it misses was promised."""
    router(standard_router())
    late = [0.0]
    now = routing.clock
    monkeypatch.setattr(routing, "clock", lambda: now() + late[0])

    class Timed(SlowWalks):
        def __init__(self, until, *_args, **_kwargs) -> None:
            super().__init__()
            self.until = until

        def walk(self, a, b):
            return super().walk(a, b) if routing.clock() < self.until else None

    def planned(_schedule, _a, _b, when, *_args, **_kwargs):
        moment = transit.moments_of(when)[0]
        quick = []
        for key, seconds, east in (("A", 700.0, 0.0), ("B", 800.0, 0.004)):
            trip = _shared(seconds)
            ride = trip.legs[1]
            dock = (ride.coordinates[0][0] + east, ride.coordinates[0][1])
            ride = replace(ride, coordinates=(dock, ride.coordinates[1]))
            quick.append(replace(trip, key=key, legs=(trip.legs[0], ride)))
        return transit.Plan(
            presets.BIKESHARE_TRANSIT, [*quick, _missable(moment, "share")], moment, []
        )

    real, routed = routing.plan, []

    def plan(points, preset_name, **kwargs):
        answer = real(points, preset_name, **kwargs)
        late[0] += 2.5
        routed.append(points)
        return answer

    monkeypatch.setattr(gbfs.client, "snapshot", lambda: snapshot())
    monkeypatch.setattr(transit, "RoutingServices", Timed)
    monkeypatch.setattr(transit, "plan_bikeshare", planned)
    monkeypatch.setattr(routing, "plan", plan)
    trip = post_transit(
        client,
        [CAPITOL_HILL, DOWNTOWN],
        presets.BIKESHARE_TRANSIT,
        depart_at="2026-09-30T08:00:00-04:00",
        transit_option="bus-share",
    ).json()["transit"]
    assert len(routed) >= 2
    assert "bus-share" not in {o["key"] for o in trip["options"]}
    assert any("You would miss" in note for note in trip["notes"]), trip["notes"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock")
def test_a_picked_trip_with_a_stop_routes_no_other_trip(
    client, segments, router, installed, monkeypatch
) -> None:
    router(standard_router())
    first = post_transit(client, [CAPITOL_HILL, MALL]).json()["transit"]["options"]
    assert len(first) > 1
    real, routed = routing.plan, []

    def plan(points, preset_name, **kwargs):
        routed.append(points)
        return real(points, preset_name, **kwargs)

    monkeypatch.setattr(routing, "plan", plan)

    def asked(points) -> int:
        routed.clear()
        key = first[-1]["key"]
        assert post_transit(client, points, transit_option=key).status_code == 200
        return len(routed)

    alone, stops = asked([CAPITOL_HILL, MALL]), asked([CAPITOL_HILL, MALL, DOWNTOWN])
    monkeypatch.setattr(api, "BEST_LEFT_PASSES", 1)
    assert alone > asked([CAPITOL_HILL, MALL])
    assert stops == asked([CAPITOL_HILL, MALL, DOWNTOWN])
