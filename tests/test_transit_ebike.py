"""An e-bike on a transit trip (the owner, 2026-12-25): the operator's on Bikeshare + transit
(`bike`), the rider's own on Own bike + transit (`assist`), and the agencies that ban or limit one
aboard (systems.json `bike.ebike`). The plans run on test_transit.py's fixture."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_route_api import router, segments, standard_router
from test_transit import (
    CAPITOL_HILL,
    DOWNTOWN,
    Straight,
    at,
    installed,
    plan_bike,
    post_transit,
    schedule,
    transit_legs,
)

from core import api, gbfs, presets, routing, transit

# The fixtures these tests take by name.
FIXTURES = (router, segments, installed, schedule)
db = pytest.mark.django_db(transaction=True)

SHARE_TYPE, OWN_TYPE = presets.BIKESHARE_TRANSIT, presets.BIKE_TRANSIT


def dock(station_id, name, lon, lat, classics, ebikes, docks):
    bikes = classics + ebikes  # every bike, as the feed counts them
    return (
        gbfs.Station(station_id, name, lon, lat, bikes + docks),
        gbfs.StationStatus(station_id, bikes, ebikes, docks, True, True, True),
    )


def snapshot(*docks) -> gbfs.Snapshot:
    return gbfs.Snapshot(
        fetched_at=0.0,
        stations=[d[0] for d in docks],
        status={d[0].station_id: d[1] for d in docks},
    )


# The nearest dock to the start has classic bikes only; the next has e-bikes only.
CLASSICS = dock("a", "8th & D St SE", -76.9945, 38.8836, 5, 0, 5)
EBIKES = dock("b", "7th & Pennsylvania Ave SE", -76.9963, 38.8848, 0, 5, 9)
FAR = dock("d", "14th & F St NW", -77.0310, 38.8968, 0, 0, 7)
SHARE = snapshot(CLASSICS, EBIKES, FAR)


def plan_share(schedule, snap=SHARE, **extra):
    when = at(2026, 9, 30, 8, 0)
    return transit.plan_bikeshare(schedule, CAPITOL_HILL, DOWNTOWN, when, Straight(), snap, **extra)


# --- Bikeshare + transit ----------------------------------------------------------------------


def test_no_bike_named_is_a_classic_bike_as_before(schedule) -> None:
    absent, classic = plan_share(schedule), plan_share(schedule, bike=presets.BIKE_CLASSIC)
    assert transit.block(absent, schedule) == transit.block(classic, schedule)
    take = absent.direct.legs[0]
    assert take.to == "8th & D St SE" and take.share_bike == "classic"
    assert take.words().endswith("take a classic bike.")


def test_an_e_bike_is_taken_from_a_dock_that_has_one_and_said_so(schedule) -> None:
    plan = plan_share(schedule, bike=presets.BIKE_EBIKE)
    take, ride, _walk = plan.direct.legs
    # The nearest dock's five classic bikes are no e-bike.
    assert take.to == "7th & Pennsylvania Ave SE"
    assert take.words().endswith(
        "to the bikeshare dock at 7th & Pennsylvania Ave SE and take an e-bike."
    )
    assert ride.share_bike == "ebike"
    steps = transit.block(transit.choose(plan, "direct"), schedule)["steps"]
    assert [s["bike"] for s in steps] == ["ebike", None, None]


def test_a_dock_counts_only_the_kind_of_bike_asked_for(schedule) -> None:
    classics_only, ebikes_only = snapshot(CLASSICS, FAR), snapshot(EBIKES, FAR)
    assert plan_share(schedule, classics_only).direct is not None
    assert plan_share(schedule, classics_only, bike="ebike").direct is None
    assert plan_share(schedule, ebikes_only).direct is None
    assert plan_share(schedule, ebikes_only, bike="ebike").direct is not None


def test_a_party_wants_an_e_bike_each(schedule) -> None:
    assert plan_share(schedule, bike="ebike", party=5).direct is not None
    assert plan_share(schedule, bike="ebike", party=6).direct is None


def test_the_candidates_are_ranked_at_the_e_bikes_pace(schedule) -> None:
    both = snapshot(dock("a", "8th & D St SE", -76.9945, 38.8836, 5, 5, 5), FAR)
    pick, drop = both.stations
    ends = (pick.lon, pick.lat), (drop.lon, drop.lat)

    class Down(Straight):
        def ride(self, a, b):
            return None  # The router has no answer: the search's own estimate stands.

    def ride_seconds(bike):
        plan = transit.plan_bikeshare(
            schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 8, 0), Down(), both, bike=bike
        )
        return plan.direct.legs[1].seconds

    assert ride_seconds("ebike") == pytest.approx(
        transit.ride_s(*ends, presets.BIKESHARE_EBIKE_SPEED_KMH)
    )
    assert ride_seconds("ebike") < ride_seconds("classic")


def test_no_e_bike_anywhere_and_no_transit_says_so_of_the_e_bike(schedule) -> None:
    far_off = [-78.9, 39.6]
    with pytest.raises(transit.NoTransit) as refusal:
        transit.plan_bikeshare(
            schedule,
            far_off,
            [-78.6, 39.65],
            at(2026, 9, 30, 8, 0),
            Straight(),
            SHARE,
            bike="ebike",
        )
    assert "No dock with an e-bike near the start" in str(refusal.value)


# --- The rules aboard -------------------------------------------------------------------------


def with_rule(monkeypatch, system: str, rule: str) -> None:
    monkeypatch.setattr(transit, "ebike_rules", lambda: {system: rule})


def test_an_own_e_bike_is_flagged_where_the_agency_limits_them(schedule, monkeypatch) -> None:
    """Flagged, never taken out: the same trips, with one line more."""
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 10, 0))
    metro = next(o for o in plan.options if not o.direct)
    chosen = transit.choose(plan, metro.key)
    (leg,) = transit_legs(metro)
    system = next(s.id for s in schedule.systems if s.name == leg.system)
    with_rule(monkeypatch, system, "No e-bikes.")
    plain, flagged = (transit.block(chosen, schedule, assist=a) for a in (False, True))
    said = f"{leg.system}: No e-bikes."
    assert said not in plain["notes"]
    assert flagged["notes"] == [said, *plain["notes"]]
    assert flagged["note_kinds"][0] == "warning"
    assert flagged["options"] == plain["options"]
    # Riding the whole way takes it aboard nothing.
    direct = transit.block(transit.choose(plan, "direct"), schedule, assist=True)
    assert said not in direct["notes"]


def test_nothing_is_said_where_the_agency_states_nothing(schedule) -> None:
    """Metrorail's page does not name e-bikes: neither does the app."""
    plan = plan_bike(schedule, CAPITOL_HILL, DOWNTOWN, at(2026, 9, 30, 10, 0))
    metro = transit.choose(plan, next(o for o in plan.options if not o.direct).key)
    assert transit.block(metro, schedule, assist=True) == transit.block(metro, schedule)


def test_each_recorded_rule_has_the_agencys_own_page() -> None:
    systems = transit.json.loads(transit.SYSTEMS_PATH.read_text())["systems"]
    ruled = {s["id"]: s["bike"]["ebike"] for s in systems if "ebike" in s["bike"]}
    assert set(ruled) == set(transit.ebike_rules())
    assert all(
        r["source"].startswith("https://") and r["rule"].endswith(".") for r in ruled.values()
    )
    assert "wmata-rail" not in ruled and "wmata-bus" not in ruled


# --- The API ----------------------------------------------------------------------------------


@pytest.fixture
def docked(monkeypatch):
    monkeypatch.setattr(gbfs.client, "snapshot", lambda: SHARE)


@pytest.fixture
def lines(monkeypatch):
    """What each line is routed with: the ride type, the dials and the graph."""
    seen = []
    real = routing.plan

    def spy(points, preset_name, **kwargs):
        seen.append((preset_name, kwargs["dials"]))
        return real(points, preset_name, **kwargs)

    monkeypatch.setattr(routing, "plan", spy)
    return seen


@pytest.fixture
def searches(monkeypatch):
    """What the candidate rides are priced with, and their graph."""
    seen = []

    def services(until, leg_preset, costing=None, **options):
        seen.append((costing["bicycle"], options.get("variant")))
        return Straight()

    monkeypatch.setattr(transit, "RoutingServices", services)
    return seen


def bicycles(fake) -> list[dict]:
    options = [p.get("costing_options", {}).get("bicycle") for _u, p in fake.calls]
    return [b for b in options if b]


@db
@pytest.mark.usefixtures("weekday_clock", "docked")
class TestApi:
    ENDS = (CAPITOL_HILL, DOWNTOWN)

    def ask(self, client, preset, **extra):
        response = post_transit(client, list(self.ENDS), preset, transit_option="direct", **extra)
        assert response.status_code == 200, response.content
        return response.json()

    def test_a_request_with_neither_is_todays_plan(
        self, client, segments, router, installed, searches, lines
    ) -> None:
        fake = router(standard_router())
        absent = self.ask(client, SHARE_TYPE)
        before = [p for _u, p in fake.calls]
        fake = router(standard_router())
        classic = self.ask(client, SHARE_TYPE, bike="classic")
        assert absent["transit"] == classic["transit"]
        assert absent["dials"] == classic["dials"] and absent["dials"]["assist"] is False
        assert [p for _u, p in fake.calls] == before
        assert searches[0] == searches[-1]
        assert searches[0][0]["cycling_speed"] == presets.BIKESHARE_CLASSIC_SPEED_KMH
        self.ask(client, OWN_TYPE)
        assert lines[-1][1].assist is False and lines[-1][1].system_weight_kg is None

    def test_a_share_e_bike_is_searched_and_routed_as_bikeshares(
        self, client, segments, router, installed, searches, lines
    ) -> None:
        fake = router(standard_router())
        body = self.ask(client, SHARE_TYPE, bike="ebike")
        ebike = presets.BIKESHARE_BIKES["ebike"]
        assert body["dials"]["hills"] == ebike.hills and body["dials"]["assist"] is True
        assert body["variant"] == presets.variant_for_ride("ebike", "weekday_offpeak")
        assert {b["cycling_speed"] for b in bicycles(fake)} == {ebike.speed_kmh}
        priced, _variant = searches[0]
        assert priced["cycling_speed"] == ebike.speed_kmh
        assert lines[0][1].system_weight_kg == ebike.system_weight_kg
        take = body["transit"]["steps"][0]
        assert (take["bike"], take["to"]) == ("ebike", "7th & Pennsylvania Ave SE")

    def test_electric_assist_rides_as_the_e_bike_ride_type(
        self, client, segments, router, installed, searches, lines
    ) -> None:
        fake = router(standard_router())
        body = self.ask(client, OWN_TYPE, assist=True)
        assert body["variant"] == presets.variant_for_ride("ebike", "weekday_offpeak")
        assert body["dials"]["hills"] == presets.PRESETS["ebike"].hills
        pace = presets.EBIKE_PLANNING_SPEED_KMH
        assert {b["cycling_speed"] for b in bicycles(fake)} == {pace}
        assert searches[0][0]["cycling_speed"] == pace
        # The rider's own Riding speed wins, as on the E-bike ride type.
        fake = router(standard_router())
        self.ask(client, OWN_TYPE, assist=True, cycling_speed_kmh=30.0)
        assert {b["cycling_speed"] for b in bicycles(fake)} == {30.0}
        assert searches[-1][0]["cycling_speed"] == 30.0

    def test_keep_to_roads_follows_the_e_bikes_own_rule(
        self, client, segments, router, installed, searches
    ) -> None:
        router(standard_router())
        body = self.ask(client, OWN_TYPE, assist=True, trails_off=True)
        assert body["variant"] == presets.variant_for_ride(
            "ebike", "weekday_offpeak", trails_off=True
        )

    def test_novices_legs_take_the_pace_and_keep_novices_streets(
        self, client, segments, router, installed, searches
    ) -> None:
        fake = router(standard_router())
        body = self.ask(client, SHARE_TYPE, bike="ebike", novice_legs=True)
        assert body["variant"] == presets.variant_for_ride("novice", "weekday_offpeak")
        assert {b["cycling_speed"] for b in bicycles(fake)} == {presets.BIKESHARE_EBIKE_SPEED_KMH}
        # The answer keeps the motor: a ride's re-plan, its GPX and its link read it there.
        assert body["dials"]["assist"] is True
        router(standard_router())
        own = self.ask(client, OWN_TYPE, assist=True, novice_legs=True)
        assert own["dials"]["assist"] is True
        router(standard_router())
        assert self.ask(client, OWN_TYPE, novice_legs=True)["dials"]["assist"] is False

    @pytest.mark.parametrize(
        ("preset", "extra"),
        [
            (SHARE_TYPE, {"assist": True}),
            (SHARE_TYPE, {"bike": "ebike", "ending": "outside_dock"}),
            (OWN_TYPE, {"bike": "ebike"}),
            (presets.WALK_TRANSIT, {"assist": True}),
            (presets.WALK_TRANSIT, {"bike": "ebike"}),
        ],
    )
    def test_what_does_not_go_with_a_ride_type_is_refused(self, client, preset, extra) -> None:
        assert post_transit(client, list(self.ENDS), preset, **extra).status_code == 400


def test_a_share_bike_after_parking_an_own_e_bike_is_a_classic(monkeypatch) -> None:
    """The bike taken after parking is the operator's classic: its pace and hills, no motor."""
    seen = []

    def plan(points, preset_name, dials=None, **_kwargs):
        seen.append(dials)
        return {}

    monkeypatch.setattr(routing, "plan", plan)
    ride = transit.Leg(transit.RIDE, 300.0, (CAPITOL_HILL, DOWNTOWN), "A station")
    share = replace(ride, mode=transit.SHARE)
    parks = transit.Leg(transit.ENTER, 60.0, (), "A station", parks=True)
    option = transit.Option("p", (ride, parks, share))
    assert option.parked_at == "A station"
    moment = transit.moment_of(at(2026, 9, 30, 8))
    trip = transit.Plan(OWN_TYPE, [option], moment, [])
    dials = routing.Dials(assist=True, hills=presets.EBIKE_HILLS, cycling_speed_kmh=None)
    for later in api._later_rides(trip, OWN_TYPE, 0.0, dials).values():
        later() if callable(later) else later.result()
    (used,) = seen
    classic = presets.BIKESHARE_BIKES["classic"]
    assert (used.assist, used.hills, used.cycling_speed_kmh) == (
        False,
        classic.hills,
        classic.speed_kmh,
    )
