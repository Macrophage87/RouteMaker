"""A ferry earns its place, and "Avoid ferries" (`core.ferries`; the owner, 2027-01-02: "There
should be an 'avoid ferries' check if it's a possibility").

The map here is a bay: the rider starts on its west shore and ends on its east, a boat crosses it,
and a road goes round. `Bay` answers as the router does: the boat unless it is told not to."""

from __future__ import annotations

from datetime import date

import pytest
from test_route_api import (
    FakeRouter,
    encode_polyline6,
    good_body,
    post,
    router,  # noqa: F401, F811 - a fixture, used by name
    segments,  # noqa: F401, F811 - a fixture, used by name
)

from core import ferries, routing
from core.ferries import METERS_PER_MILE, Stretch

MIN = 60
START, END = (-77.100, 38.900), (-77.000, 38.900)
WEST, EAST = (-77.090, 38.900), (-77.010, 38.900)
# Out in the bay, on the boat's line.
MID_BAY = (-77.050, 38.900)
ROUND = [(-77.090, 38.950), (-77.010, 38.950)]
# The boat's long way round, 43 miles over the water.
FAR = (-76.750, 38.700)


def trip(*parts) -> dict:
    """A one-leg trip of (vertices, miles, minutes, boat) parts; `boat` is its name, or None."""
    shape, maneuvers = [], []
    for vertices, miles, minutes, boat in parts:
        begin = max(0, len(shape) - 1)
        shape += vertices[1:] if shape else vertices
        maneuvers.append(
            {
                "type": ferries.FERRY_ENTER if boat else 8,
                "length": miles * METERS_PER_MILE / 1000,
                "time": minutes * MIN,
                "begin_shape_index": begin,
                "end_shape_index": len(shape) - 1,
                **({"street_names": [boat]} if boat else {}),
            }
        )
    km = sum(m["length"] for m in maneuvers)
    seconds = sum(m["time"] for m in maneuvers)
    return {
        "legs": [
            {
                "shape": encode_polyline6(shape),
                "maneuvers": maneuvers,
                "summary": {"length": km, "time": seconds},
                "elevation": [10.0] * len(shape),
                "elevation_interval": 30,
            }
        ],
        "summary": {"length": km, "time": seconds},
        "units": "kilometers",
    }


def by_boat(minutes: float, far: bool = False) -> dict:
    return trip(
        ([START, WEST], 0.5, 3, None),
        (
            [WEST, MID_BAY, *([FAR] if far else []), EAST],
            43.0 if far else 4.3,
            minutes,
            "Bay Ferry",
        ),
        ([EAST, END], 0.5, 3, None),
    )


def by_land(minutes: float) -> dict:
    return trip(
        ([START, WEST], 0.5, 3, None),
        ([WEST, *ROUND, EAST], 11.0, minutes, None),
        ([EAST, END], 0.5, 3, None),
    )


def by_boat_through_a_point(minutes: float) -> dict:
    """`by_boat` with a point of the rider's out in the bay, as the router says it: the leg
    before ends there, and the next starts aboard, a "start" and not a ferry."""
    half = ([WEST, MID_BAY], 2.15, minutes / 2, "Bay Ferry")
    first = trip(([START, WEST], 0.5, 3, None), half)["legs"][0]
    second = trip(([MID_BAY, EAST], 2.15, minutes / 2, "Bay Ferry"), ([EAST, END], 0.5, 3, None))[
        "legs"
    ][0]
    for one, kind in zip(second["maneuvers"], (1, 29), strict=True):  # start, ferry exit
        one["type"] = kind
    return {**by_boat(minutes), "legs": [first, second]}


class Bay:
    """The router: the boat, or the road where it may not sail; None where there is no road."""

    def __init__(self, boat: dict, land: dict | None) -> None:
        self.boat, self.land = boat, land
        self.asked: list[dict] = []

    def __call__(self, request: dict) -> dict | None:
        sent = ferries.sent("route", request)
        self.asked.append(sent)
        found = self.found(sent)
        return None if found is None else {"trip": found}

    def found(self, sent: dict):
        shut = sent["costing_options"]["bicycle"].get("exclude_ferries") or any(
            ferries._off((p["lon"], p["lat"]), one.line) < 50
            for one in ferries.crossings(self.boat)
            for p in sent.get("exclude_locations") or []
        )
        return self.land if shut else self.boat


def calm(found: dict) -> list[Stretch]:
    """Every part of a trip read as quiet."""
    return [
        Stretch(
            m["length"] * 1000,
            False,
            m["street_names"][0] if m["type"] == ferries.FERRY_ENTER else None,
        )
        for leg in found["legs"]
        for m in leg["maneuvers"]
    ]


REQUEST = {
    "costing": "bicycle",
    "costing_options": {"bicycle": {}},
    "locations": [{"lon": x, "lat": y} for x, y in (START, END)],
}


def settle(bay: Bay, *, avoid=False, points=(START, END), read=calm, day=None):
    rule = ferries.begin(avoid, day=day)
    first = bay(REQUEST)
    if first is None:  # `_plan` asks again with boats allowed
        rule.none = False
        first = bay(REQUEST)
    return ferries.settle(first, REQUEST, list(points), rule, bay, read), rule


@pytest.fixture(autouse=True)
def no_rule():
    token = ferries._rule.set(None)
    yield
    ferries._rule.reset(token)


def boats(answer: dict) -> int:
    return len(ferries.crossings(answer["trip"]))


class TestTheRule:
    def test_a_route_with_no_ferry_asks_nothing_more_and_then_none_may_come_in(self):
        bay = Bay(by_land(60), by_land(60))
        said, rule = settle(bay)
        assert len(bay.asked) == 1
        assert (said.needed, said.left_out) == (False, False)
        assert rule.none and rule.allowed == ()

    @pytest.mark.parametrize(
        ("land", "boat", "stays"),
        [
            (100, 50, True),
            (60, 51, False),  # 9 minutes: under ten
            (60, 50, True),
            (300, 275, False),  # 25 minutes of 300 by land: under a tenth
            (300, 265, True),
            (40, 70, False),  # slower than the land way
        ],
    )
    def test_a_ferry_stays_where_it_saves_ten_minutes_and_a_tenth(self, land, boat, stays):
        said, rule = settle(Bay(by_boat(boat), by_land(land)))
        assert boats(said.answer) == (1 if stays else 0)
        assert said.left_out is not stays and not said.needed
        assert rule.none is not stays

    def test_busy_miles_it_adds_count_ten_minutes_each(self):
        boat = by_boat(44)
        land = trip(([START, *ROUND, END], 12.0, 65, None))

        def busy_to_the_docks(found):
            by_sea = found is boat
            return [Stretch(s.metres, by_sea and s.boat is None, s.boat) for s in calm(found)]

        # It saves 15 minutes, and rides a mile of LTS 4 the land way does not: 5 are left.
        assert boats(settle(Bay(boat, land))[0].answer) == 1
        assert boats(settle(Bay(boat, land), read=busy_to_the_docks)[0].answer) == 0

    def test_with_no_way_by_land_the_ferry_is_ridden_and_said_to_be_needed(self):
        said, rule = settle(Bay(by_boat(200), None))
        assert boats(said.answer) == 1
        assert said.needed and not said.left_out and not rule.none

    def test_a_crossing_over_30_miles_is_left_out_however_much_it_saves(self):
        said, _ = settle(Bay(by_boat(60, far=True), by_land(900)))
        assert boats(said.answer) == 0 and said.left_out

    def test_unless_the_rider_put_a_point_on_it(self):
        bay = Bay(by_boat(60, far=True), by_land(900))
        said, _ = settle(bay, points=(START, MID_BAY, END))
        assert boats(said.answer) == 1 and not said.left_out

    def test_a_point_at_its_dock_asks_for_no_ferry(self):
        said, _ = settle(Bay(by_boat(60, far=True), by_land(900)), points=(WEST, END))
        assert boats(said.answer) == 0

    def test_or_there_is_no_other_way(self):
        said, _ = settle(Bay(by_boat(60, far=True), None))
        assert boats(said.answer) == 1 and said.needed

    def test_two_boats_said_as_one_crossing_are_measured_apart(self):
        """The router says Block Island to Newport to Bristol as one crossing of 41.5 miles."""
        found = by_boat(200, far=True)
        one = ferries.crossings(found)
        line = ferries._Along(found).metres
        half = (line[4] - line[1]) / 2

        def read(names):
            ashore = Stretch(line[1], False, None)
            return lambda _: [ashore, *(Stretch(half, False, name) for name in names)]

        assert ferries._cruises(found, one, [], read(["Newport", "Bristol"])) == []
        assert len(ferries._cruises(found, one, [], read(["Newport", "Newport"]))) == 1

    def test_a_point_on_an_unearned_ferry_keeps_it(self):
        said, _ = settle(Bay(by_boat(90), by_land(60)), points=(START, MID_BAY, END))
        assert boats(said.answer) == 1

    def test_a_boat_a_point_splits_over_two_legs_is_one_boat_and_stays(self):
        found = by_boat_through_a_point(90)
        (one,) = ferries.crossings(found)
        assert (one.line[0], one.line[-1]) == (WEST, EAST)
        assert one.metres == pytest.approx(4.3 * METERS_PER_MILE)
        assert one.seconds == pytest.approx(90 * MIN)
        said, rule = settle(Bay(found, by_land(60)), points=(START, MID_BAY, END))
        assert boats(said.answer) == 1 and not said.left_out and not rule.none

    def test_a_point_at_the_dock_joins_no_road_to_the_boat(self):
        found = trip(([START, WEST], 0.5, 3, None), ([WEST, EAST], 4.3, 50, "Bay Ferry"))
        ashore = trip(([EAST, END], 0.5, 3, None))["legs"][0]
        ashore["maneuvers"][0]["type"] = 1
        (one,) = ferries.crossings({"legs": [*found["legs"], ashore]})
        assert one.line == (WEST, EAST)


class TestAvoidFerries:
    def test_no_ferry_where_there_is_a_way_by_land_and_one_ask(self):
        bay = Bay(by_boat(20), by_land(300))
        said, rule = settle(bay, avoid=True)
        assert boats(said.answer) == 0 and rule.none
        assert len(bay.asked) == 1

    def test_the_ferry_and_said_so_where_there_is_none(self):
        said, rule = settle(Bay(by_boat(20), None), avoid=True)
        assert boats(said.answer) == 1 and said.needed and not rule.none


JANUARY, JULY = date(2027, 1, 2), date(2027, 7, 10)


@pytest.fixture
def season(monkeypatch):
    """The Bay Ferry made seasonal, its days as given."""

    def made(days=((5, 22), (10, 12)), name="Bay Ferry (Seasonal)"):
        boat = ferries.Seasonal(name, (WEST, MID_BAY, EAST), days)
        monkeypatch.setattr(ferries, "seasonal_boats", lambda: (boat,))
        return boat

    return made


class TestSeasons:
    def test_out_of_season_the_way_by_land_is_taken_however_long(self, season):
        season()
        said, rule = settle(Bay(by_boat(20), by_land(600)), day=JANUARY)
        assert boats(said.answer) == 0 and said.left_out and rule.none
        said, _ = settle(Bay(by_boat(20), by_land(600)), day=JULY)
        assert boats(said.answer) == 1 and not said.left_out

    def test_as_the_only_way_it_is_ridden_and_said_not_to_be_running(self, season):
        season()
        said, _ = settle(Bay(by_boat(20), None), day=JANUARY)
        assert boats(said.answer) == 1 and said.needed
        trip = said.answer["trip"]
        assert ferries.seasonal_on(trip, JANUARY) == [{"name": "Bay Ferry", "running": False}]
        assert ferries.seasonal_on(trip, JULY) == [{"name": "Bay Ferry", "running": True}]
        assert ferries.seasonal_on(trip, None) == [{"name": "Bay Ferry", "running": None}]

    def test_a_point_on_it_keeps_it(self, season):
        season()
        said, _ = settle(Bay(by_boat(20), by_land(60)), points=(START, MID_BAY, END), day=JANUARY)
        assert boats(said.answer) == 1

    def test_a_point_on_a_short_one_keeps_it_and_one_by_its_dock_does_not(self):
        """The ferry card puts a point on the water, here 110 m from a landing."""
        boat = next(b for b in ferries.seasonal_boats() if b.name.startswith("Local Motion"))
        (x, y), (x2, y2) = boat.line[0], boat.line[-1]
        before, after = (x, y - 0.01), (x2, y2 + 0.01)
        sails = trip(
            ([before, boat.line[0]], 0.7, 4, None),
            (list(boat.line), 0.2, 32, boat.name),
            ([boat.line[-1], after], 0.7, 4, None),
        )
        land = trip(([before, (x - 0.1, y), after], 20.0, 100, None))
        on_it = (-73.31135, 44.59121)
        said, _ = settle(Bay(sails, land), points=(before, on_it, after), day=JANUARY)
        assert boats(said.answer) == 1 and not said.left_out
        for by_it in (boat.line[0], (x - 0.001, y), (x, y - 0.001)):
            said, _ = settle(Bay(sails, land), points=(by_it, after), day=JANUARY)
            assert boats(said.answer) == 0

    def test_with_no_day_no_season_is_checked(self, season):
        season()
        assert boats(settle(Bay(by_boat(20), by_land(600)))[0].answer) == 1

    def test_with_no_dates_known_it_runs_from_may_to_october(self, season):
        boat = season(days=None)
        runs = [month for month in range(1, 13) if boat.runs(date(2027, month, 15))]
        assert runs == [5, 6, 7, 8, 9, 10]

    def test_a_season_may_run_past_new_year(self, season):
        boat = season(days=((11, 15), (4, 1)))
        days = [(1, 2), (4, 1), (4, 2), (11, 14), (11, 15)]
        assert [boat.runs(date(2027, *day)) for day in days] == [True, True, False, False, True]

    def test_another_boat_on_the_same_water_is_not_it(self, season):
        season(name="Harbor Cruise")
        assert ferries.seasonal_on(by_boat(20), JANUARY) == []

    def test_a_boat_the_file_has_not_is_seasonal_by_its_name(self, monkeypatch):
        monkeypatch.setattr(ferries, "seasonal_boats", lambda: ())
        found = trip(([START, WEST], 0.5, 3, None), ([WEST, EAST], 4.3, 20, "Oar Boat (seasonal)"))
        assert ferries.seasonal_on(found, JANUARY) == [{"name": "Oar Boat", "running": False}]

    def test_one_boat_of_a_crossing_of_two_is_left_out_by_its_own_line(self, season):
        """The router says both as one crossing, under the first one's name."""
        boat = season()
        far = (-76.900, 38.900)
        both = trip(([WEST, MID_BAY, EAST, far], 10.0, 60, "Other Boat"))
        (crossing,) = ferries.crossings(both)
        (part,) = ferries._out_of_season([crossing], [], JANUARY)
        assert part.line == boat.line and part.end == crossing.end

    def test_the_shipped_file_has_burlington_to_south_heros_bike_ferry(self):
        boat = next(b for b in ferries.seasonal_boats() if b.name.startswith("Local Motion"))
        assert not boat.runs(JANUARY) and boat.runs(JULY)
        found = trip((list(boat.line), 0.1, 32, boat.name))
        assert ferries.seasonal_on(found, JANUARY) == [
            {"name": "Local Motion Bike Ferry", "running": False}
        ]


class TestWhatIsSent:
    def test_every_search_counts_the_wait_and_a_trace_does_not(self):
        for endpoint in sorted(ferries.SEARCHES):
            assert ferries.sent(endpoint, REQUEST)["costing_options"]["bicycle"] == {
                "ferry_cost": ferries.WAIT_S
            }
        assert ferries.sent("trace_attributes", REQUEST) is REQUEST
        on_foot = {**REQUEST, "costing": "pedestrian"}
        assert ferries.sent("route", on_foot) is on_foot

    def test_with_no_boat_no_point_sits_on_one_but_a_rider_who_may_be_aboard(self):
        ferries.begin(True)
        sent = ferries.sent("route", REQUEST)
        assert sent["costing_options"]["bicycle"]["exclude_ferries"] is True
        assert [p["search_filter"] for p in sent["locations"]] == [{"exclude_ferry": True}] * 2
        assert "search_filter" not in REQUEST["locations"][0]
        ferries.begin(True, riding=True)
        first, last = ferries.sent("route", REQUEST)["locations"]
        assert "search_filter" not in first and last["search_filter"] == {"exclude_ferry": True}

    def test_a_request_that_drops_the_plans_exclusions_still_carries_the_boats_left_out(self):
        rule = ferries.begin(False)
        rule.left_out = (MID_BAY,)
        own = [{"lon": -77.2, "lat": 38.8}]
        for theirs in ([], own):
            sent = ferries.sent("route", {**REQUEST, "exclude_locations": theirs})
            assert sent["exclude_locations"] == [
                *theirs,
                {"lon": MID_BAY[0], "lat": MID_BAY[1]},
            ]

    def test_an_answer_on_a_boat_the_plan_did_not_keep_is_refused(self):
        rule = ferries.begin(False)
        boat, land = by_boat(50), by_land(60)
        assert ferries.kept({"trip": boat}) == {"trip": boat}, "not decided yet"
        rule.allowed = ()
        assert ferries.kept({"trip": boat}) is None
        both = {"trip": boat, "alternates": [{"trip": land}]}
        assert ferries.kept(both) == {"trip": land, "alternates": []}
        both = {"trip": land, "alternates": [{"trip": boat}]}
        assert ferries.kept(both) == {"trip": land, "alternates": []}
        rule.allowed = tuple(c.line for c in ferries.crossings(boat))
        assert ferries.kept({"trip": boat}) == {"trip": boat}


def plan(client, router, settings, bay: Bay, shut=None, locate=None, **body):  # noqa: F811 - the fixture's own name
    """One plan through the API on a router that answers as `bay`."""
    settings.ROUTER_PARALLEL_CALLS = 1

    def route(payload):
        sent = payload["costing_options"]["bicycle"]
        assert sent["ferry_cost"] == ferries.WAIT_S
        found = bay.found(payload)
        if shut is not None and shut(payload):
            found = None
        bay.asked.append(payload)
        if isinstance(found, Exception):
            return found
        if found is None:
            return routing.RouterRefused(400, 442, "No path could be found for input")
        return {"trip": found}

    def trace(payload):
        shape = payload.get("encoded_polyline") or payload.get("shape")
        for found in (bay.boat, bay.land):
            if isinstance(found, dict) and found["legs"][0]["shape"] == shape:
                return {
                    "units": "kilometers",
                    "shape": shape,
                    "edges": [
                        {
                            "way_id": 900 + i,
                            "begin_shape_index": m["begin_shape_index"],
                            "end_shape_index": m["end_shape_index"],
                            "length": m["length"],
                            "names": m.get("street_names", []),
                            "use": "ferry" if m["type"] == ferries.FERRY_ENTER else "road",
                        }
                        for i, m in enumerate(found["legs"][0]["maneuvers"])
                    ],
                }
        raise AssertionError("a trace of no route of this bay")

    answers = {
        "route": route,
        "trace_attributes": trace,
        "height": lambda payload: {"height": [10.0] * len(payload["shape"])},
    }
    if locate is not None:
        answers["locate"] = lambda payload: locate
    router(FakeRouter(answers))
    return post(client, {**good_body(), "points": [list(START), list(END)], **body})


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock", "segments")
class TestThePlan:
    def test_an_unearned_ferry_is_left_out_and_never_comes_back(self, client, router, settings):  # noqa: F811
        bay = Bay(by_boat(70), by_land(60))
        # The top of the slider asks the most beside the first route.
        answer = plan(client, router, settings, bay, preset="trailmaxxing")
        body = answer.json()
        assert body["ferries"] == {
            "count": 0,
            "distance_m": 0,
            "needed": False,
            "left_out": True,
            "seasonal": [],
        }
        assert body["distance_m"] == pytest.approx(12 * METERS_PER_MILE, rel=0.01)
        first, *later = bay.asked
        assert "exclude_ferries" not in first["costing_options"]["bicycle"]
        assert later
        assert all(p["costing_options"]["bicycle"].get("exclude_ferries") for p in later)

    def test_an_earned_ferry_stays_with_its_miles_and_its_wait(self, client, router, settings):  # noqa: F811
        answer = plan(client, router, settings, Bay(by_boat(50), by_land(200)))
        body = answer.json()
        assert body["ferries"]["count"] == 1
        assert body["ferries"]["distance_m"] == pytest.approx(4.3 * METERS_PER_MILE, rel=0.01)
        assert not body["ferries"]["needed"] and not body["ferries"]["left_out"]
        assert body["duration_s"] >= 56 * MIN

    def test_a_trip_with_no_ferry_says_none(self, client, router, settings):  # noqa: F811
        bay = Bay(by_land(60), by_land(60))
        body = plan(client, router, settings, bay).json()
        assert body["ferries"] is None and body["dials"]["avoid_ferries"] is False

    def test_avoid_ferries_takes_the_road_however_long(self, client, router, settings):  # noqa: F811
        bay = Bay(by_boat(50), by_land(600))
        answer = plan(client, router, settings, bay, avoid_ferries=True)
        body = answer.json()
        assert body["ferries"] is None and body["dials"]["avoid_ferries"] is True
        assert all(p["costing_options"]["bicycle"]["exclude_ferries"] for p in bay.asked)

    def test_avoid_ferries_with_no_road_sails_and_says_it_is_needed(self, client, router, settings):  # noqa: F811
        answer = plan(client, router, settings, Bay(by_boat(50), None), avoid_ferries=True)
        assert answer.status_code == 200
        body = answer.json()
        assert body["ferries"]["count"] == 1 and body["ferries"]["needed"] is True
        assert body["dials"]["avoid_ferries"] is True

    def test_an_island_is_still_reached_without_the_check(self, client, router, settings):  # noqa: F811
        answer = plan(client, router, settings, Bay(by_boat(50), None))
        assert answer.status_code == 200 and answer.json()["ferries"]["needed"] is True

    def test_a_router_that_fails_as_the_ferry_is_weighed_keeps_the_first_route(
        self,
        client,
        router,  # noqa: F811
        settings,
    ):
        down = routing.RouterUnavailable("the router is away")
        answer = plan(client, router, settings, Bay(by_boat(50), down))
        assert answer.status_code == 200
        body = answer.json()
        assert body["ferries"]["count"] == 1 and not body["ferries"]["needed"]

    @pytest.mark.parametrize("road", [True, False])
    def test_a_closure_at_the_destination_lets_no_ferry_in_where_there_is_a_road(
        self,
        client,
        router,  # noqa: F811
        settings,
        road,
    ):
        """Nothing arrives while the closed road is left out, by land or by boat."""
        bay = Bay(by_boat(50), by_land(200) if road else None)
        settings.ROUTER_PARALLEL_CALLS = 1
        closed = [[-77.000, 38.901], [-77.000, 38.904]]

        def shut(payload):
            return bool(payload.get("exclude_polygons"))

        at_the_end = encode_polyline6([(-77.000, 38.899), (-77.000, 38.905)])
        answer = plan(
            client,
            router,
            settings,
            bay,
            shut=shut,
            locate=[{"edges": [{"edge_info": {"shape": at_the_end}}]}],
            avoid_ferries=True,
            blocked_lines=[closed],
        )
        assert answer.status_code == 200, answer.content
        said = answer.json()["ferries"]
        if road:
            assert said is None
        else:
            assert said["count"] == 1 and said["needed"] is True

    def test_beside_a_drawn_leg_a_needed_ferry_is_said_and_the_rest_take_none(
        self,
        client,
        router,  # noqa: F811
        settings,
    ):
        """The first run has a road, the one past the drawn leg only a boat."""
        bay = Bay(by_boat(50), by_land(200))
        again = (START[0] + 0.00005, START[1])  # the second run's start, 14 ft on
        runs = []

        def no_road(payload):
            no_boat = bool(payload["costing_options"]["bicycle"].get("exclude_ferries"))
            first = payload["locations"][0]["lon"]
            runs.append((first, no_boat))
            return no_boat and first == again[0]

        answer = plan(
            client,
            router,
            settings,
            bay,
            shut=no_road,
            avoid_ferries=True,
            points=[list(START), list(END), list(again), list(END)],
            straight_legs=[1],
        )
        assert answer.status_code == 200, answer.content
        assert answer.json()["ferries"]["needed"] is True
        assert runs[-3:] == [(START[0], True), (again[0], True), (again[0], False)]

    @pytest.mark.parametrize(
        ("leave", "road", "count", "running"),
        [
            ("2027-01-09T09:00:00-05:00", True, 0, None),
            ("2027-01-09T09:00:00-05:00", False, 1, False),
            ("2027-07-10T09:00:00-04:00", True, 1, True),
        ],
    )
    def test_the_plans_own_day_decides_a_seasonal_ferry(
        self,
        client,
        router,  # noqa: F811
        settings,
        season,
        monkeypatch,
        leave,
        road,
        count,
        running,
    ):
        monkeypatch.setattr("core.api.near_now", lambda value: value)
        season()
        bay = Bay(by_boat(50), by_land(200) if road else None)
        body = plan(client, router, settings, bay, depart_at=leave).json()
        assert body["ferries"]["count"] == count and body["ferries"]["left_out"] is (count == 0)
        said = [] if running is None else [{"name": "Bay Ferry", "running": running}]
        assert body["ferries"]["seasonal"] == said
