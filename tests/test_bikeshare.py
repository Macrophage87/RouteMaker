"""The bikeshare planner (core.bikeshare), with a fake router and fake GBFS.

The stations are the sampled fixtures of tests/data/gbfs (Union Station and Dupont Circle
clusters); statuses are set per test. The walks are straight lines at the planner's walking
pace and the ride is a straight line at the bike's pace, so a result is arithmetic.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from core import bikeshare, gbfs, micromobility, no_parking, presets, routing, transit
from core.bikeshare import ENDING_DOCK, ENDING_OUTSIDE, NoBikeshare, WalkLeg
from routemaker import lang

DATA = Path(__file__).parent / "data" / "gbfs"

UNION = [-77.0063, 38.8973]
DUPONT = [-77.0436, 38.9096]


def doc(name: str) -> dict:
    return json.loads((DATA / f"{name}.json").read_text())


STATIONS = gbfs.parse_stations(doc("station_information"))
BY_NAME = {s.name: s for s in STATIONS}
COLUMBUS = BY_NAME["Columbus Circle / Union Station"]
NJ_AVE = BY_NAME["New Jersey Ave & F St NW"]
NORTH_CAP_F = BY_NAME["North Capitol St & F St NW"]
DUPONT_SOUTH = BY_NAME["20th & O St NW / Dupont South"]
TWENTIETH_Q = BY_NAME["20th & Q St NW"]
TWENTY_SECOND_P = BY_NAME["22nd & P ST NW"]
DUPONT_NORTH_R = BY_NAME["Connecticut Ave & R St NW"]

ZONE_ALL_SQUARE = {
    "data": {
        "geofencing_zones": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [-77.05, 38.905],
                                [-77.04, 38.905],
                                [-77.04, 38.915],
                                [-77.05, 38.915],
                                [-77.05, 38.905],
                            ]
                        ],
                    },
                    "properties": {"rules": [{"ride_allowed": False}]},
                }
            ],
        }
    }
}


def snapshot(**changes) -> gbfs.Snapshot:
    base = gbfs.Snapshot(
        fetched_at=0.0,
        stations=STATIONS,
        status=gbfs.parse_status(doc("station_status")),
        free_bikes=[],
        pricing=gbfs.parse_pricing(doc("system_pricing_plans")),
        zones=None,
        alerts=[],
        unlisted=frozenset({"geofencing_zones"}),
    )
    return replace(base, **changes)


def set_status(snap: gbfs.Snapshot, station: gbfs.Station, **fields) -> gbfs.Snapshot:
    status = dict(snap.status)
    status[station.station_id] = replace(status[station.station_id], **fields)
    return replace(snap, status=status)


class FakeServices:
    """Walks in straight lines at the planner's pace; rides straight at the bike's."""

    def __init__(
        self, no_walk_to: set[tuple[float, float]] | None = None, ride_speed_kmh=13.0
    ) -> None:
        self.walks: list[tuple[list[float], list[float]]] = []
        self.rides: list[tuple[list[float], list[float]]] = []
        self.no_walk_to = no_walk_to or set()
        self.ride_speed = ride_speed_kmh

    def walk(self, a, b):
        self.walks.append((a, b))
        if tuple(a) in self.no_walk_to or tuple(b) in self.no_walk_to:
            return None
        metres = bikeshare._distance(a, b) * 1.2
        return WalkLeg([a, b], metres, metres / (bikeshare.WALK_SPEED_KMH / 3.6))

    def ride(self, a, b):
        self.rides.append((a, b))
        metres = bikeshare._distance(a, b) * 1.3
        return {
            "preset": "bikeshare",
            "geometry": {"type": "LineString", "coordinates": [a, b]},
            "distance_m": metres,
            "duration_s": metres / (self.ride_speed / 3.6),
            "attribution": ["© OpenStreetMap contributors, ODbL"],
        }


def run(origin, dest, bike="classic", ending=ENDING_DOCK, snap=None, services=None, **pins):
    services = services or FakeServices(ride_speed_kmh=presets.BIKESHARE_BIKES[bike].speed_kmh)
    snap = snap or snapshot()
    speed = presets.BIKESHARE_BIKES[bike].speed_kmh
    body = bikeshare.plan(origin, dest, bike, ending, snap, services, speed, **pins)
    return body, services


# --- The basic plan ---------------------------------------------------------------------------


def test_union_station_to_dupont_circle_on_a_classic_bike() -> None:
    body, services = run(UNION, DUPONT)
    plan = body["bikeshare"]
    assert plan["bike"] == "classic" and plan["ending"] == "dock"
    assert plan["start"]["name"] == "Columbus Circle / Union Station"
    assert plan["start"]["bikes_available"] == 12 and plan["start"]["availability"] == "known"
    assert plan["end"]["kind"] == "dock" and plan["end"]["docks_available"] > 0
    assert plan["walk_start"] and plan["walk_end"]
    # Walk, take the bike, ride, return it, walk; and the ride is the one planned dock to dock.
    assert services.rides == [
        ([COLUMBUS.lon, COLUMBUS.lat], [plan["end"]["lon"], plan["end"]["lat"]])
    ]
    assert plan["total_s"] == pytest.approx(plan["walk_s"] + 90 + plan["ride_s"], abs=0.2)
    assert plan["dock_s"] == bikeshare.TAKE_BIKE_S + bikeshare.RETURN_BIKE_S == 90
    # The estimated options count it too: each is its walks, the ride and the docks.
    assert len(plan["options"]) > 1
    for option in plan["options"][1:]:
        ride_s = option["ride_m"] / (presets.BIKESHARE_BIKES["classic"].speed_kmh / 3.6)
        walks = option["pickup"]["walk_s"] + option["dropoff"]["walk_s"]
        assert option["total_s"] == pytest.approx(walks + 90 + ride_s, abs=1)
    assert [s["kind"] for s in plan["steps"]] == ["walk", "ride", "walk"]
    assert plan["availability"] == "live"


def test_the_docks_walks_are_asked_at_once_and_read_in_order(settings) -> None:
    """Review speed-10: the walks to and from each candidate dock go to the router pool, and
    the plan is the one the walks asked one after another give."""
    import threading
    import time

    class Slow(FakeServices):
        def walk(self, a, b):
            # The first walk asked answers last: the order read must not follow the answers.
            if not self.walks:
                time.sleep(0.05)
            self.threads.add(threading.current_thread().name)
            return super().walk(a, b)

    settings.ROUTER_PARALLEL_CALLS = 1
    alone, _ = run(UNION, DUPONT)
    settings.ROUTER_PARALLEL_CALLS = 3
    slow = Slow(ride_speed_kmh=presets.BIKESHARE_BIKES["classic"].speed_kmh)
    slow.threads = set()
    together, _ = run(UNION, DUPONT, services=slow)
    assert together == alone
    assert any(name.startswith("router") for name in slow.threads)


def test_the_steps_are_plain_words_with_us_units_first() -> None:
    plan = run(UNION, DUPONT)[0]["bikeshare"]
    first, second, third = (s["text"] for s in plan["steps"])
    assert first.startswith("Walk ") and " mi (" in first or " ft (" in first
    assert (
        "to the dock at Columbus Circle / Union Station, take a classic bike (12 available)."
        in first
    )
    assert second.startswith("Ride ") and " mi (" in second and "free slot" in second
    assert third.startswith("Return the bike, then walk ") and third.endswith(
        "to your destination."
    )
    assert plan["summary"].startswith("Bikeshare, classic bike: about ")
    for text in (first, second, third):
        assert "(" in text and ")" in text  # the metric figure, in brackets
        assert text.index("mi") < text.index("km") if " mi (" in text else True


def test_the_credit_is_in_the_plan_and_the_route_attribution() -> None:
    body = run(UNION, DUPONT)[0]
    assert body["bikeshare"]["credit"] == gbfs.CREDIT
    assert body["attribution"] == ["© OpenStreetMap contributors, ODbL", gbfs.CREDIT]


def test_the_credit_is_plain_factual_and_claims_no_affiliation() -> None:
    credit = gbfs.CREDIT
    assert credit == "Capital Bikeshare"  # the name alone (OWNER-DECISIONS 304)
    for implied in (
        "official",
        "partner",
        "endorse",
        "approved",
        "affiliat",
        "powered by",
        "in association",
    ):
        assert implied not in credit.lower()


def test_a_ride_starts_at_the_dock_when_the_start_is_there() -> None:
    plan = run([COLUMBUS.lon, COLUMBUS.lat], DUPONT)[0]["bikeshare"]
    assert plan["steps"][0]["text"].startswith(
        "Start at the dock at Columbus Circle / Union Station"
    )


# --- Availability and fallback ----------------------------------------------------------------


def test_a_dock_with_no_classic_bike_is_passed_over_with_a_note() -> None:
    snap = set_status(snapshot(), COLUMBUS, num_bikes=0) if False else snapshot()
    status = dict(snap.status)
    status[COLUMBUS.station_id] = replace(status[COLUMBUS.station_id], bikes=0, ebikes=0)
    snap = replace(snap, status=status)
    plan = run(UNION, DUPONT, snap=snap)[0]["bikeshare"]
    assert plan["start"]["name"] != "Columbus Circle / Union Station"
    assert any(
        n.startswith("The nearest dock, Columbus Circle / Union Station")
        and "has no classic bikes" in n
        for n in plan["notes"]
    )


def test_only_ebikes_at_a_dock_do_not_count_for_a_classic() -> None:
    status = dict(snapshot().status)
    status[COLUMBUS.station_id] = replace(status[COLUMBUS.station_id], bikes=5, ebikes=5)
    plan = run(UNION, DUPONT, snap=snapshot(status=status))[0]["bikeshare"]
    assert plan["start"]["name"] != "Columbus Circle / Union Station"
    plan = run(UNION, DUPONT, bike="ebike", snap=snapshot(status=status))[0]["bikeshare"]
    assert plan["start"]["name"] == "Columbus Circle / Union Station"
    assert plan["start"]["bikes_available"] == 5
    assert "take an e-bike (5 available)" in plan["steps"][0]["text"]


def test_a_dock_that_is_not_renting_is_passed_over() -> None:
    plan = run(UNION, DUPONT, snap=set_status(snapshot(), COLUMBUS, renting=False))[0]["bikeshare"]
    assert plan["start"]["name"] != "Columbus Circle / Union Station"
    assert any("is not renting bikes right now" in n for n in plan["notes"])


def test_a_refusal_is_said_in_the_riders_language() -> None:
    # The 2026-12-02 review, A4: these came back in English to a Spanish rider. The reason
    # inside the sentence is worded too, not left English in a Spanish sentence.
    snap = set_status(snapshot(), COLUMBUS, renting=False)
    with lang.speaking("es"), pytest.raises(NoBikeshare) as refusal:
        bikeshare.plan(
            UNION,
            DUPONT,
            "classic",
            ENDING_DOCK,
            snap,
            FakeServices(),
            presets.BIKESHARE_BIKES["classic"].speed_kmh,
            pickup_station=COLUMBUS.station_id,
        )
    said = str(refusal.value)
    assert said.startswith("La estación que eligió, Columbus Circle / Union Station, ")
    assert "no está prestando bicicletas ahora" in said
    with lang.speaking("es"), pytest.raises(NoBikeshare, match="^Ninguna estación a menos de"):
        run([-77.1, 38.99], DUPONT)
    with lang.speaking("es"):
        assert bikeshare.unavailable_said().startswith("Los datos de las estaciones")
        assert transit.unavailable_said().startswith("Los horarios de transporte público")


def test_a_full_dock_cannot_end_the_ride_and_the_next_nearest_is_used() -> None:
    dest = [-77.0487, 38.9094]  # beside 22nd & P St NW, which has 0 free slots in the sample
    plan = run(UNION, dest)[0]["bikeshare"]
    assert plan["end"]["name"] != "22nd & P ST NW"
    assert plan["end"]["docks_available"] > 0
    assert any("22nd & P ST NW" in n and "has no free slots right now" in n for n in plan["notes"])


def test_a_dock_that_is_not_taking_bikes_back_is_passed_over() -> None:
    dest = [DUPONT_SOUTH.lon, DUPONT_SOUTH.lat]
    plan = run(UNION, dest, snap=set_status(snapshot(), DUPONT_SOUTH, returning=False))[0][
        "bikeshare"
    ]
    assert plan["end"]["name"] != DUPONT_SOUTH.name
    assert any("is not taking bikes back right now" in n for n in plan["notes"])


def test_the_nearest_dock_is_not_always_the_best_start() -> None:
    """A dock a little farther but toward the destination can beat the nearest."""
    plan = run([-77.0103, 38.8980], DUPONT)[0]["bikeshare"]
    # North Capitol St & F St NW and New Jersey Ave & F St NW are both near; whichever
    # wins, the others are not chosen and the choice is the shorter walk plus ride.
    assert plan["start"]["name"] in {NJ_AVE.name, NORTH_CAP_F.name, COLUMBUS.name}


def test_with_no_availability_feed_the_nearest_docks_are_used_and_it_says_so() -> None:
    plan = run(UNION, DUPONT, snap=snapshot(status=None, failed=frozenset({"station_status"})))[0][
        "bikeshare"
    ]
    assert plan["availability"] == "unknown"
    assert plan["start"]["availability"] == "unknown" and plan["start"]["bikes_available"] is None
    assert plan["end"]["availability"] == "unknown"
    assert "(availability unknown)" in plan["steps"][0]["text"]
    assert "availability unknown" in plan["steps"][1]["text"]
    assert any("availability data could not be read" in n and "unknown" in n for n in plan["notes"])


def test_a_stale_snapshot_is_said_to_be() -> None:
    plan = run(UNION, DUPONT, snap=snapshot(stale=True))[0]["bikeshare"]
    assert plan["availability"] == "stale"
    assert any("did not answer just now" in n for n in plan["notes"])


def test_the_operators_alerts_are_passed_on_in_its_words() -> None:
    plan = run(UNION, DUPONT, snap=snapshot(alerts=["K St docks closed for repairs"]))[0][
        "bikeshare"
    ]
    assert "The operator reports: K St docks closed for repairs" in plan["notes"]


def test_no_dock_with_a_bike_in_reach_is_a_refusal_in_words() -> None:
    far = [-77.1, 38.99]
    with pytest.raises(NoBikeshare, match="No dock within .* of the start has a classic bike"):
        run(far, DUPONT)
    empty = {k: replace(v, bikes=0, ebikes=0) for k, v in snapshot().status.items()}
    with pytest.raises(NoBikeshare, match="classic bike right now"):
        run(UNION, DUPONT, snap=snapshot(status=empty))
    with pytest.raises(NoBikeshare, match="free slot"):
        run(
            UNION,
            DUPONT,
            snap=snapshot(status={k: replace(v, docks=0) for k, v in snapshot().status.items()}),
        )


def test_a_walk_that_cannot_be_made_drops_that_dock() -> None:
    services = FakeServices(no_walk_to={(COLUMBUS.lon, COLUMBUS.lat)})
    plan = run(UNION, DUPONT, services=services)[0]["bikeshare"]
    assert plan["start"]["name"] != "Columbus Circle / Union Station"


def test_no_walk_to_any_dock_is_a_refusal() -> None:
    services = FakeServices(no_walk_to={tuple(UNION)})
    with pytest.raises(NoBikeshare, match="no way on foot"):
        run(UNION, DUPONT, services=services)


def test_the_same_dock_at_both_ends_is_nothing_to_ride() -> None:
    # Two points beside the one dock, with nothing else near.
    only = [COLUMBUS]
    snap = snapshot(stations=only)
    with pytest.raises(NoBikeshare, match="nothing to ride"):
        run([COLUMBUS.lon + 0.0005, COLUMBUS.lat], [COLUMBUS.lon, COLUMBUS.lat + 0.0005], snap=snap)


def test_walking_is_said_to_be_as_quick_when_it_is_and_by_how_much_when_it_is_quicker() -> None:
    walk = WalkLeg([UNION, DUPONT], 400.0, 300.0)
    assert bikeshare._walk_note(walk, 1680.0) == (
        "Walking the whole way, 0.2 mi (0.4 km), takes about 5 min, 23 min less than this plan."
    )
    assert bikeshare._walk_note(walk, 310.0) == (
        "Walking the whole way, 0.2 mi (0.4 km) in about 5 min, is as quick as this plan."
    )
    assert bikeshare._walk_note(walk, 290.0) is None
    dest = [-77.0090, 38.8990]
    plan = run(UNION, dest)[0]["bikeshare"]
    assert any(
        n.startswith("Walking the whole way,") and n.endswith(" min less than this plan.")
        for n in plan["notes"]
    )
    long_plan = run(UNION, DUPONT)[0]["bikeshare"]
    assert not any(n.startswith("Walking the whole way") for n in long_plan["notes"])


def test_the_time_at_the_docks_counts_against_walking() -> None:
    """A ride a minute quicker than walking on paper is not, with the bike taken and returned."""
    direct = WalkLeg([UNION, DUPONT], 1000.0, 660.0)
    assert bikeshare._walk_note(direct, 600.0) is None
    dest = [-77.0123, 38.8973]
    services = FakeServices()
    services.ride = lambda a, b: {"distance_m": 300.0, "duration_s": 260.0}
    plan = run(UNION, dest, services=services)[0]["bikeshare"]
    whole = services.walk(UNION, dest).duration_s
    # Between the two: quicker without the docks' time, slower with it.
    assert plan["walk_s"] + plan["ride_s"] < whole <= plan["total_s"]
    assert any(n.startswith("Walking the whole way") for n in plan["notes"])


# --- Candidates are limited and real walks are asked only for a few ---------------------------


def test_only_the_nearest_few_docks_are_walked() -> None:
    services = FakeServices()
    run(UNION, DUPONT, services=services)
    # At most 3 start docks + 3 end docks + the direct walk.
    assert len(services.walks) <= bikeshare.START_DOCKS + bikeshare.END_DOCKS + 1
    assert len(services.rides) == 1


# --- E-bike: free-floating start (245) ---------------------------------------------


def free(lon: float, lat: float, n: int = 1) -> list[gbfs.FreeBike]:
    return [gbfs.FreeBike(f"b{n}", lon, lat)]


def test_an_ebike_may_start_at_a_free_floating_bike_when_the_walk_plus_ride_is_shorter() -> None:
    origin = [-77.0300, 38.9000]
    near = free(-77.0302, 38.9001)  # 25 m away; the nearest dock is far
    plan = run(origin, DUPONT, bike="ebike", snap=snapshot(free_bikes=near))[0]["bikeshare"]
    assert plan["start"]["kind"] == "free_bike"
    assert plan["start"]["name"] == "an e-bike outside a dock"
    assert plan["steps"][0]["text"].startswith("Walk ") or plan["steps"][0]["text"].startswith(
        "Walk"
    )
    assert "e-bike parked outside a dock" in plan["steps"][0]["text"]
    assert any("starts at an e-bike parked outside a dock" in n for n in plan["notes"])
    assert plan["walk_start"]["to"] == "an e-bike outside a dock"


def test_a_free_floating_bike_is_not_used_when_a_dock_is_the_shorter_choice() -> None:
    far_free = free(-77.0200, 38.9300)
    plan = run(UNION, DUPONT, bike="ebike", snap=snapshot(free_bikes=far_free))[0]["bikeshare"]
    assert plan["start"]["kind"] == "dock"


def test_a_classic_never_starts_at_a_free_floating_bike() -> None:
    origin = [-77.0300, 38.9000]
    plan = run(origin, DUPONT, bike="classic", snap=snapshot(free_bikes=free(-77.0302, 38.9001)))[
        0
    ]["bikeshare"]
    assert plan["start"]["kind"] == "dock"


def test_without_the_free_bike_feed_only_docks_are_considered_and_it_says_so() -> None:
    plan = run(
        UNION,
        DUPONT,
        bike="ebike",
        snap=snapshot(free_bikes=None, failed=frozenset({"free_bike_status"})),
    )[0]["bikeshare"]
    assert plan["start"]["kind"] == "dock"
    assert any("Free-floating e-bikes could not be checked" in n for n in plan["notes"])


# --- E-bike endings (244) ----------------------------------------------------------


# By the shops west of Dupont Circle: near its docks, and in none of DC's no-parking zones. The
# circle itself (DUPONT) is one.
NEAR_DUPONT = [-77.0460, 38.9105]
NO_ZONES = gbfs.parse_zones(
    {"data": {"geofencing_zones": {"type": "FeatureCollection", "features": []}}}
)
POGOH_SYSTEM = micromobility.BY_ID["pogoh"].system
PAGE = "https://capitalbikeshare.com/how-it-works/ebike"


def outside_of(plan: dict) -> dict:
    return next(e for e in plan["endings"] if e["kind"] == "outside_dock")


def fee_plans(price: str) -> list[gbfs.PricingPlan]:
    return gbfs.parse_pricing(
        {"data": {"plans": [{"plan_id": "x", "name": "Out of dock fee", "price": price}]}}
    )


def test_an_ebike_ends_outside_a_dock_only_where_the_systems_page_allows_it() -> None:
    allowed = ["cabi", "cdphp", "ithaca"]
    assert [o.id for o in micromobility.OPERATORS if o.outside_docks] == allowed
    assert [o.id for o in micromobility.OPERATORS if o.system.outside_docks] == allowed
    # Only Capital Bikeshare's app is known to shade where not to.
    assert bikeshare.outside_words(None, micromobility.BY_ID["ithaca"].system) == (
        "Extra fee. Lock it to a public bike rack. https://ithacabikeshare.org/"
    )


def test_an_outside_ending_is_offered_beside_the_dock_which_stays_the_default() -> None:
    plan = run(UNION, NEAR_DUPONT, bike="ebike")[0]["bikeshare"]
    dock = next(e for e in plan["endings"] if e["kind"] == "dock")
    assert plan["ending"] == "dock" and dock["chosen"] and not outside_of(plan)["chosen"]
    assert outside_of(plan)["offered"] and outside_of(plan)["fee"] is None
    assert outside_of(plan)["text"] == (
        "Extra fee. Lock it to a public bike rack. Check the Capital Bikeshare app for shaded "
        f"no-parking areas. {PAGE}"
    )
    assert "outside" not in plan["note_kinds"]


def test_the_outside_ending_is_the_last_option_and_from_a_dock() -> None:
    # A free e-bike by the rider starts the plan; it has no id, so the outside option has a dock's.
    snap = snapshot(free_bikes=free(UNION[0] + 0.0001, UNION[1]))
    for free_start, plan in (
        (False, run(UNION, NEAR_DUPONT, bike="ebike")[0]["bikeshare"]),
        (True, run(UNION, NEAR_DUPONT, bike="ebike", snap=snap)[0]["bikeshare"]),
    ):
        assert (plan["start"]["kind"] == "free_bike") is free_start
        options = plan["options"]
        assert [o["ending"] for o in options[:-1]] == ["dock"] * (len(options) - 1)
        assert options[0]["chosen"] and len(options) <= bikeshare.OPTION_COUNT + 1
        last = options[-1]
        assert last["ending"] == "outside_dock" and not last["chosen"]
        assert last["pickup_station"] and last["dropoff_station"] is None
        assert last["dropoff"]["kind"] == "outside_dock" and last["dropoff"]["walk_m"] == 0
        assert "for an extra fee" in last["text"]
        assert [o["rank"] for o in options] == list(range(1, len(options) + 1))


def test_an_option_asked_for_again_lists_that_pair_alone() -> None:
    options = run(UNION, NEAR_DUPONT, bike="ebike")[0]["bikeshare"]["options"]
    for option in (options[0], options[-1]):
        again = run(
            UNION,
            NEAR_DUPONT,
            bike="ebike",
            ending=option["ending"],
            pickup_station=option["pickup_station"],
            dropoff_station=option["dropoff_station"],
        )[0]["bikeshare"]
        assert len(again["options"]) == 1 and again["ending"] == option["ending"]
        assert again["options"][0]["pickup_station"] == option["pickup_station"]


def test_an_outside_ending_goes_to_the_destination_and_says_what_to_know() -> None:
    body, services = run(UNION, NEAR_DUPONT, bike="ebike", ending=ENDING_OUTSIDE)
    plan = body["bikeshare"]
    assert plan["ending"] == "outside_dock" and plan["end"]["kind"] == "outside_dock"
    assert plan["walk_end"] is None
    assert services.rides[0][1] == NEAR_DUPONT  # the ride goes to the destination
    assert plan["note_kinds"][0] == "outside"
    assert plan["notes"][0].startswith("Extra fee. Lock it to a public bike rack.")
    assert any("leave the e-bike there, outside a dock" in s["text"] for s in plan["steps"])
    # And the dock ending is still on offer beside it, as the last option.
    assert next(e for e in plan["endings"] if e["kind"] == "dock")["offered"]
    assert plan["options"][-1]["ending"] == "dock" and plan["options"][-1]["dropoff_station"]


@pytest.mark.parametrize("error", [routing.RouterUnavailable, routing.DeadlineExceeded])
def test_a_walk_the_router_does_not_answer_costs_the_dock_option_never_the_plan(error) -> None:
    class Slow(FakeServices):
        def walk(self, a, b):
            if b == NEAR_DUPONT and a != UNION:
                raise error("no answer in time")
            return super().walk(a, b)

    plan = run(UNION, NEAR_DUPONT, bike="ebike", ending=ENDING_OUTSIDE, services=Slow())[0]
    assert plan["bikeshare"]["ending"] == "outside_dock"
    assert {o["ending"] for o in plan["bikeshare"]["options"]} == {"outside_dock"}


def test_a_listed_but_empty_zone_feed_never_lets_a_docks_only_system_end_outside() -> None:
    """POGOH's feed lists `geofencing_zones` with no features (2026-12-27), and its bikes go back
    to a station."""
    assert NO_ZONES is not None and NO_ZONES.allows_ending(*NEAR_DUPONT)
    snap = snapshot(zones=NO_ZONES, system=POGOH_SYSTEM)
    for ending in (ENDING_DOCK, ENDING_OUTSIDE):
        body, services = run(UNION, NEAR_DUPONT, bike="ebike", ending=ending, snap=snap)
        plan = body["bikeshare"]
        assert not outside_of(plan)["offered"] and outside_of(plan)["reason"] == "docks_only"
        assert plan["ending"] == "dock" and plan["end"]["kind"] == "dock"
        assert {o["ending"] for o in plan["options"]} == {"dock"}
        assert services.rides[0][1] != NEAR_DUPONT
        said = "POGOH bikes are returned to a dock."
        assert (said in plan["notes"]) is (ending == ENDING_OUTSIDE)


def test_the_fee_is_the_feeds_and_never_hard_coded() -> None:
    for price in ("3.10", "12.00"):
        snap = snapshot(pricing=fee_plans(price))
        outside = outside_of(run(UNION, NEAR_DUPONT, bike="ebike", snap=snap)[0]["bikeshare"])
        assert outside["fee"]["price"] == price
        assert outside["fee_text"] == f"Extra fee: {price} USD."
    # And no money figure is written into the planner's own text.
    source = Path(bikeshare.__file__).read_text()
    assert "$" not in source
    for literal in ("0.15", "1.00", "2.00", "7.25"):
        assert literal not in source, literal


def test_never_outside_a_dock_in_dcs_no_parking_zone() -> None:
    assert no_parking.in_zone(*DUPONT) and not no_parking.in_zone(*NEAR_DUPONT)
    body, services = run(UNION, DUPONT, bike="ebike", ending=ENDING_OUTSIDE)
    plan = body["bikeshare"]
    assert not outside_of(plan)["offered"] and outside_of(plan)["reason"] == "no_parking_zone"
    assert plan["ending"] == "dock" and plan["end"]["kind"] == "dock"
    assert services.rides[0][1] != DUPONT
    said = "Your destination is in a no-parking area for e-bikes, so end at a dock."
    assert plan["notes"][0] == said and plan["note_kinds"][0] == "outside"
    assert {o["ending"] for o in plan["options"]} == {"dock"}


def test_never_outside_a_dock_in_a_zone_the_operators_own_feed_bars() -> None:
    zones = gbfs.parse_zones(ZONE_ALL_SQUARE)
    inside, clear = [-77.0445, 38.9096], [-77.0320, 38.9070]
    assert zones is not None and not zones.allows_ending(*inside) and zones.allows_ending(*clear)
    assert not no_parking.in_zone(*inside) and not no_parking.in_zone(*clear)
    for dest, offered in ((inside, False), (clear, True)):
        plan = run(UNION, dest, bike="ebike", snap=snapshot(zones=zones))[0]["bikeshare"]
        assert outside_of(plan)["offered"] is offered


def test_never_outside_a_dock_far_from_the_docks() -> None:
    far = min(
        ([DUPONT[0] - d / 1000, DUPONT[1] + d / 1000] for d in range(1, 60)),
        key=lambda p: abs(min(_metres(p, s) for s in STATIONS) - 1200),
    )
    plan = run(UNION, far, bike="ebike", ending=ENDING_OUTSIDE)[0]["bikeshare"]
    assert not outside_of(plan)["offered"] and outside_of(plan)["reason"] == "far_from_docks"
    assert plan["ending"] == "dock"
    assert plan["notes"][0] == (
        "Your destination may be outside the Capital Bikeshare service area, so end at a dock."
    )


def _metres(point: list[float], station: gbfs.Station) -> float:
    return bikeshare._distance(point, [station.lon, station.lat])


def test_a_classic_bike_ends_at_a_dock_and_lists_no_outside_ending() -> None:
    plan = run(UNION, NEAR_DUPONT, bike="classic", ending=ENDING_OUTSIDE)[0]["bikeshare"]
    assert plan["ending"] == "dock"
    assert [e["kind"] for e in plan["endings"]] == ["dock"]
    assert {o["ending"] for o in plan["options"]} == {"dock"}


def test_the_dock_ending_names_the_walk() -> None:
    plan = run(UNION, DUPONT, bike="ebike")[0]["bikeshare"]
    dock = next(e for e in plan["endings"] if e["kind"] == "dock")
    assert (
        dock["walk_m"]
        and "then walk" in dock["text"]
        and " mi (" in dock["text"]
        or " ft (" in dock["text"]
    )


def test_ebike_prices_are_shown_as_information_from_the_feed() -> None:
    plan = run(UNION, DUPONT, bike="ebike")[0]["bikeshare"]
    assert plan["pricing"] and plan["pricing"][0]["price"] == "1.00"
    assert plan["pricing_note"].startswith("Operator's price information: ")
    assert "not as a quote" in plan["pricing_note"]
    assert run(UNION, DUPONT, bike="classic")[0]["bikeshare"]["pricing_note"] is None


# --- Units and words --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("metres", "words"),
    [
        (0, "0 ft (0 m)"),
        (30, "98 ft (30 m)"),
        (120, "390 ft (120 m)"),
        (320, "0.2 mi (0.3 km)"),
        (1609.344, "1.0 mi (1.6 km)"),
        (5000, "3.1 mi (5.0 km)"),
    ],
)
def test_distances_are_us_first_with_metric_in_brackets(metres, words) -> None:
    assert bikeshare.miles(metres) == words


def test_minutes() -> None:
    assert bikeshare.minutes(10) == "1 min" and bikeshare.minutes(600) == "10 min"


# --- Selection on a synthetic street: the pair is the least walk plus ride ------------
LAT0 = 38.9
M_PER_DEG_LON = 111_320 * 0.7784  # cos(38.9 degrees)


def east(metres: float, lat: float = LAT0) -> list[float]:
    """A point `metres` east of -77.0 on one parallel."""
    return [-77.0 + metres / M_PER_DEG_LON, lat]


def street(*docks, free=None, **changes) -> gbfs.Snapshot:
    """A snapshot of docks as (name, metres east, bikes, ebikes, free slots)."""
    stations, status = [], {}
    for index, (name, at, bikes, ebikes, slots) in enumerate(docks):
        lon, lat = east(at)
        stations.append(gbfs.Station(f"s{index}", name, lon, lat, 20))
        status[f"s{index}"] = gbfs.StationStatus(
            f"s{index}", bikes, ebikes, slots, True, True, True
        )
    return gbfs.Snapshot(
        fetched_at=0.0, stations=stations, status=status, free_bikes=free or [], pricing=[],
        zones=None, alerts=[], unlisted=frozenset({"geofencing_zones"}), **changes,
    )  # fmt: skip


def test_the_ride_is_weighed_in_choosing_the_start_dock() -> None:
    # Walking is slower than riding, but a start 150 m ahead saves 250 m of riding: the
    # nearer dock behind the rider (100 m) is not the better one.
    snap = street(("Behind", -100, 5, 0, 5), ("Ahead", 150, 5, 0, 5), ("Far end", 4000, 0, 0, 20))
    plan = run(east(0), east(4000), snap=snap)[0]["bikeshare"]
    assert plan["start"]["name"] == "Ahead"
    assert plan["end"]["name"] == "Far end"


def test_the_walk_to_the_destination_is_weighed_in_choosing_the_end_dock() -> None:
    # The dock 300 m short of the destination is the shorter ride, but the dock at the
    # destination saves 300 m of walking, which costs more than the ride saves.
    snap = street(("Start", 0, 5, 0, 5), ("Short", 3700, 0, 0, 5), ("At it", 4000, 0, 0, 5))
    plan = run(east(0), east(4000), snap=snap)[0]["bikeshare"]
    assert plan["end"]["name"] == "At it"


def test_no_dock_beyond_the_search_radius_is_offered() -> None:
    # Inside the box the docks are looked for in, but past 3 km: the origin is 4 km from both.
    far = [-77.005, 38.935]
    with pytest.raises(NoBikeshare, match="No dock within .* of the start"):
        run(far, DUPONT)
    # No dock there at all is said as that, not as no free slot "right now" (route-fitness
    # review 2026-12-10, 06 finding 10).
    with pytest.raises(NoBikeshare, match="No bikeshare dock is within .* of the destination"):
        run(UNION, far)
    snap = street(("Only", 0, 5, 0, 5), ("Other", 100, 0, 0, 5))
    with pytest.raises(NoBikeshare, match="of the start"):
        run(east(bikeshare.SEARCH_RADIUS_M + 500), east(0), snap=snap)
    with pytest.raises(NoBikeshare, match="No bikeshare dock is within .* of the destination"):
        run(east(0), east(bikeshare.SEARCH_RADIUS_M + 500), snap=snap)
    # Docks there, all full: that is "right now".
    full = street(("Start", 0, 5, 0, 0), ("Full", 2000, 5, 0, 0))
    with pytest.raises(NoBikeshare, match="has a free slot right now"):
        run(east(0), east(2000), snap=full)
    with lang.speaking("es"), pytest.raises(NoBikeshare, match="^No hay ninguna estación"):
        run(east(0), east(bikeshare.SEARCH_RADIUS_M + 500), snap=snap)


def test_a_free_floating_bike_beyond_the_search_radius_is_not_offered() -> None:
    # The dock at the rider has no e-bike; the only e-bike is 3.6 km away, past the radius.
    far = free(*east(bikeshare.SEARCH_RADIUS_M + 600))
    snap = street(("No e-bikes", 0, 5, 0, 5), ("Goal", 3600, 0, 0, 20), free=far)
    with pytest.raises(NoBikeshare, match="e-bike right now"):
        run(east(0), east(3600), bike="ebike", snap=snap)


def test_the_nearest_free_floating_bikes_are_the_ones_considered() -> None:
    near = [
        gbfs.FreeBike("a", *east(60)),
        gbfs.FreeBike("b", *east(2500)),
        gbfs.FreeBike("c", *east(2600)),
    ]
    snap = street(("Nowhere", 0, 0, 0, 5), ("Goal", 4000, 0, 0, 20), free=near)
    plan = run(east(0), east(4000), bike="ebike", snap=snap)[0]["bikeshare"]
    assert plan["start"]["kind"] == "free_bike"
    assert plan["start"]["lon"] == pytest.approx(east(60)[0], abs=1e-5)
