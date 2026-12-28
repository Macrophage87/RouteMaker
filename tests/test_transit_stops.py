"""The map's transit layer: the stations and bus stops inside the map's view
(core.transit.map_stops, GET /api/transit/stops), and a bus stop's card
(GET /api/transit/station-times with `bus`), against the synthetic schedule of
tests/data/transit (test_transit.py says what is in it). The owner, 2026-12-18:
"Do all the busses too for the transit layer"."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from test_ratelimit import in_one_window
from test_transit import FIXTURES, at, installed, schedule_from  # noqa: F401

from core import ratelimit, transit

# The fixture's places: Capitol Hill and downtown DC (Metro, Metrobus B10, MARC at Union
# Station), and downtown Baltimore (MARC, Light RailLink).
DC = (-77.05, 38.87, -76.95, 38.92)
BALTIMORE = (-76.65, 39.27, -76.6, 39.32)
EVERYWHERE = (-77.5, 38.5, -76.5, 39.5)

db = pytest.mark.django_db


@pytest.fixture
def schedule():
    return schedule_from(date(2026, 9, 28))


def names(stops) -> list[tuple[str, str, bool]]:
    return [(s.system, s.name, s.bus) for s in stops]


def test_rail_from_mid_zoom_and_bus_stops_only_close_in(schedule) -> None:
    assert transit.map_stops(schedule, EVERYWHERE, 9.9) == ([], False)
    rail, cut = transit.map_stops(schedule, DC, 12)
    assert not cut
    # Metro is drawn from the map's own files: left out. MARC's DC station is here.
    assert names(rail) == [("MARC", "Union Station MARC", False)]
    close, _ = transit.map_stops(schedule, DC, 15)
    assert names(close) == [
        ("MARC", "Union Station MARC", False),
        ("Metrobus", "Lincoln Park", True),
        ("Metrobus", "Stanton Park", True),
        ("Metrobus", "Union Station Bus Bay", True),
    ]


def test_only_the_stops_inside_the_box(schedule) -> None:
    found, _ = transit.map_stops(schedule, BALTIMORE, 13)
    assert sorted(n for _system, n, _bus in names(found)) == [
        "Baltimore Penn Station",
        "Camden Station",
        "Camden Yards",
        "Convention Center",
        "Lexington Market",
        "Penn Station",
        "University Center/Baltimore St",
    ]
    assert all(BALTIMORE[0] <= s.point[0] <= BALTIMORE[2] for s in found)
    # The Far Away Loop (-76.9, 38.95) is outside DC's box, inside the wide one.
    assert "Far Away Loop" not in [s.name for s in transit.map_stops(schedule, DC, 16)[0]]
    wide = transit.map_stops(schedule, (-77.0, 38.9, -76.8, 39.0), 16)[0]
    assert "Far Away Loop" in [s.name for s in wide]


def test_a_stations_platforms_are_one_point_and_a_stop_with_no_bike_says_so(schedule) -> None:
    # The owner, 2026-12-18: "there's options that don't require bikes, like walk plus transit":
    # a station a bike may not use (the T's low platforms) is shown, said so.
    penn = next(s for s in schedule.stops if s.name == "Baltimore Penn Station")
    other_platform = replace(penn, index=len(schedule.stops), point=(-76.6158, 39.3076))
    no_bike = replace(
        penn, index=len(schedule.stops) + 1, name="Low Platform", point=(-76.62, 39.29), bike=False
    )
    grown = transit.Schedule(
        schedule.systems,
        [*schedule.stops, other_platform, no_bike],
        schedule.patterns,
        schedule.services,
        schedule.start,
        schedule.days,
    )
    found = {s.name: s.bike for s in transit.map_stops(grown, BALTIMORE, 12)[0]}
    assert [s.name for s in transit.map_stops(grown, BALTIMORE, 12)[0]].count(
        "Baltimore Penn Station"
    ) == 1
    assert found["Low Platform"] == transit.BIKE_NO
    assert found["Baltimore Penn Station"] == transit.BIKE_YES


def _with_bus_rule(schedule, **rule) -> transit.Schedule:
    systems = [replace(s, **rule) if s.id == "wmata-bus" else s for s in schedule.systems]
    return transit.Schedule(
        systems,
        schedule.stops,
        schedule.patterns,
        schedule.services,
        schedule.start,
        schedule.days,
    )


def test_a_bus_agency_that_bars_bikes_or_states_no_rule_is_shown_and_said_so(schedule) -> None:
    # The owner, 2026-12-18: Hagerstown "prohibits it", shown "still"; and "It's very rare to
    # have transit not include bikes": no stated rule is unclear, taken as yes.
    barred = _with_bus_rule(schedule, vehicle="none")
    unclear = _with_bus_rule(schedule, unclear=True)
    for grown, word in ((barred, transit.BIKE_NO), (unclear, transit.BIKE_UNCLEAR)):
        found = transit.map_stops(grown, DC, 15)[0]
        assert {s.name: s.bike for s in found if s.bus} == {
            "Lincoln Park": word,
            "Stanton Park": word,
            "Union Station Bus Bay": word,
        }
        assert [s.bike for s in found if not s.bus] == [transit.BIKE_YES]


def _bus_runs_only(schedule, bands) -> transit.Schedule:
    """The fixture with its Metrobus patterns running only in `bands` (BANDS indexes)."""
    bus = next(s.index for s in schedule.systems if s.id == "wmata-bus")
    patterns = []
    for p in schedule.patterns:
        if p.system == bus:
            some = next(r for r in p.runs if r is not None)
            p = replace(p, runs=tuple(some if i in bands else None for i in range(len(p.runs))))
        patterns.append(p)
    return transit.Schedule(
        schedule.systems,
        schedule.stops,
        patterns,
        schedule.services,
        schedule.start,
        schedule.days,
    )


def test_a_bus_stop_served_only_at_rush_hour_is_a_commuter_stop(schedule) -> None:
    # The owner, 2026-12-23: "Only show the commuter bus at full zoom, as they are way less
    # frequent": a stop whose buses all run at rush hour and none at midday.
    found = transit.map_stops(schedule, DC, 15)[0]
    assert not any(s.commuter for s in found)
    rush = transit.map_stops(_bus_runs_only(schedule, transit.RUSH_BANDS), DC, 15)[0]
    assert {s.name: s.commuter for s in rush} == {
        "Union Station MARC": False,
        "Lincoln Park": True,
        "Stanton Park": True,
        "Union Station Bus Bay": True,
    }
    # An owl's or an evening route's stop is not a commuter's: no rush-hour run.
    late = transit.map_stops(_bus_runs_only(schedule, (4, 5)), DC, 15)[0]
    assert not any(s.commuter for s in late)


def test_a_line_that_stops_every_few_blocks_has_street_stops_but_not_where_a_railway_calls(
    schedule,
) -> None:
    # The owner, 2026-12-27: "Reduce the zoom that the trolley stops are shown at in Philly".
    rail = next(p for p in schedule.patterns if schedule.systems[p.system].id == "mta-light-rail")
    first = schedule.stops[rail.stops[0]]

    def grown(gap_deg: float, count: int, also_far: bool = False) -> dict[str, bool]:
        """A line of `count` stops `gap_deg` of latitude apart; `also_far`: and one of long gaps
        that calls at its first stop."""
        at = len(schedule.stops)
        stops = [
            replace(first, index=at + i, name=f"Block {i}", point=(-76.0, 39.0 + i * gap_deg))
            for i in range(count)
        ]
        lines = [("Trolley", tuple(s.index for s in stops))]
        if also_far:
            far = [
                replace(first, index=at + count + i, name=f"Far {i}", point=(-76.0, 38.0 + i / 10))
                for i in range(4)
            ]
            stops += far
            lines.append(("Railway", (at, *(s.index for s in far))))
        patterns = [
            replace(
                rail,
                index=len(schedule.patterns) + n,
                route=route,
                stops=on,
                runs=tuple(None if r is None else tuple(range(len(on))) for r in rail.runs),
                shape=(),
                cuts=(),
            )
            for n, (route, on) in enumerate(lines)
        ]
        found = replace(
            schedule,
            stops=[*schedule.stops, *stops],
            patterns=[*schedule.patterns, *patterns],
        )
        shown = transit.map_stops(found, (-76.1, 37.9, -75.9, 39.2), 12)[0]
        return {s.name: s.street for s in shown}

    assert set(grown(0.002, 6).values()) == {True}  # 222 m apart
    assert set(grown(0.005, 6).values()) == {False}  # 555 m
    assert set(grown(0.002, 2).values()) == {False}, "an incline's two stations"
    both = grown(0.002, 6, also_far=True)
    assert [name for name, street in both.items() if not street] == [
        "Block 0",
        "Far 0",
        "Far 1",
        "Far 2",
        "Far 3",
    ]
    assert not any(s.street for s in transit.map_stops(schedule, DC, 16)[0]), "MARC, and buses"


def test_a_commuter_agencys_stops_are_commuter_stops(schedule, monkeypatch) -> None:
    # systems.json marks MTA's Commuter Bus `commuter`; here, as if it marked Metrobus.
    assert "mta-commuter-bus" in transit._commuter_systems()
    monkeypatch.setattr(transit, "_commuter_systems", lambda: frozenset({"wmata-bus"}))
    grown = _with_bus_rule(schedule)
    found = transit.map_stops(grown, DC, 15)[0]
    assert {s.name for s in found if s.commuter} == {
        "Lincoln Park",
        "Stanton Park",
        "Union Station Bus Bay",
    }
    # A rail station never is.
    assert not any(s.commuter for s in found if not s.bus)


def test_never_more_than_the_most_in_one_answer_rail_kept_first(schedule, monkeypatch) -> None:
    monkeypatch.setattr(transit, "MAP_STOPS_MAX", 2)
    found, cut = transit.map_stops(schedule, DC, 16)
    assert cut
    assert names(found) == [
        ("MARC", "Union Station MARC", False),
        ("Metrobus", "Lincoln Park", True),
    ]


def test_a_bus_stops_card_says_its_buses_and_a_stations_still_no_buses(schedule) -> None:
    stanton = (-76.9993, 38.8935)
    buses = transit.station_times(schedule, stanton, at(2026, 9, 30, 8, 0), bus=True)
    assert buses and {(t.system.name, t.route) for t in buses} == {("Metrobus", "B10")}
    assert all(t.stop.name == "Stanton Park" for t in buses)
    # A station's card: its trains only, as before.
    union = transit.station_times(schedule, (-77.0063, 38.8971), at(2026, 9, 30, 8, 0))
    assert union and all(t.stop.rail for t in union)
    # Not a bus stop's card 40 m off the stop.
    assert (
        transit.station_times(schedule, (-76.9993, 38.8939), at(2026, 9, 30, 8, 0), bus=True) == []
    )


@db
@pytest.mark.usefixtures("weekday_clock")
class TestTheEndpoint:
    def test_the_stops_in_the_box_cached_an_hour(self, client, installed) -> None:  # noqa: F811
        w, s, e, n = DC
        response = client.get("/api/transit/stops", {"w": w, "s": s, "e": e, "n": n, "zoom": 15})
        assert response.status_code == 200, response.content
        assert response["Cache-Control"] == "public, max-age=3600"
        body = response.json()
        assert body["truncated"] is False
        assert body["stops"][0] == {
            "system": "MARC",
            "name": "Union Station MARC",
            "lon": -77.0063,
            "lat": 38.8971,
            "bus": False,
            "bike": "yes",
            "colors": [],
            "commuter": False,
            "rule": None,
        }
        assert [stop["name"] for stop in body["stops"] if stop["bus"]] == [
            "Lincoln Park",
            "Stanton Park",
            "Union Station Bus Bay",
        ]
        mid = client.get("/api/transit/stops", {"w": w, "s": s, "e": e, "n": n, "zoom": 11})
        assert [stop["bus"] for stop in mid.json()["stops"]] == [False]
        far = client.get("/api/transit/stops", {"w": w, "s": s, "e": e, "n": n, "zoom": 8})
        assert far.json()["stops"] == []

    def test_a_lines_colour_is_on_its_stations_and_cards(self, client, installed) -> None:  # noqa: F811
        # The owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those
        # colors": the feed's route_color (the fixture's Light RailLink carries MDOT MTA's).
        w, s, e, n = BALTIMORE
        stops = client.get("/api/transit/stops", {"w": w, "s": s, "e": e, "n": n, "zoom": 13})
        colours = {stop["name"]: stop["colors"] for stop in stops.json()["stops"]}
        assert colours["Camden Yards"] == ["#007499"]
        # MARC's fixture gives its lines none.
        assert colours["Camden Station"] == []
        asked = {"lon": -76.6209, "lat": 39.285, "at": "2026-09-30T08:00:00"}
        lines = client.get("/api/transit/station-times", asked).json()["lines"]
        assert {(t["line"], t["color"]) for t in lines} == {
            ("Light RailLink", "#007499"),
            ("Camden Line", None),
        }
        bus = {"lon": -76.9993, "lat": 38.8935, "at": "2026-09-30T08:00:00", "bus": 1}
        assert {
            t["color"] for t in client.get("/api/transit/station-times", bus).json()["lines"]
        } == {None}

    def test_a_box_too_wide_for_its_zoom_or_inside_out_is_refused(self, client, installed) -> None:  # noqa: F811
        wide_bus = {"w": -77.2, "s": 38.8, "e": -76.8, "n": 39.0, "zoom": 15}
        assert client.get("/api/transit/stops", wide_bus).status_code == 400
        # The widest the page asks for is fine, whatever its floats' last digits.
        widest = {"w": -77.35, "s": 38.7, "e": -77.05, "n": 39.0, "zoom": 15}
        assert client.get("/api/transit/stops", widest).status_code == 200
        # The same box at a rail zoom is fine.
        assert client.get("/api/transit/stops", {**wide_bus, "zoom": 12}).status_code == 200
        huge = {"w": -84.0, "s": 36.0, "e": -75.0, "n": 40.0, "zoom": 10}
        assert "too wide" in client.get("/api/transit/stops", huge).json()["error"]
        inside_out = {"w": -76.9, "s": 38.8, "e": -77.0, "n": 38.9, "zoom": 12}
        assert client.get("/api/transit/stops", inside_out).status_code == 400
        assert client.get("/api/transit/stops", {"w": -77.0}).status_code in (400, 422)

    def test_no_schedule_installed_is_no_stops_and_an_unreadable_one_a_503(
        self, client, settings, tmp_path
    ) -> None:
        w, s, e, n = DC
        box = {"w": w, "s": s, "e": e, "n": n, "zoom": 15}
        # None installed: Metro's typical timetable alone, which the map draws itself.
        settings.TRANSIT_SCHEDULE_PATH = tmp_path / "none.json"
        response = client.get("/api/transit/stops", box)
        assert response.status_code == 200 and response.json()["stops"] == []
        settings.TRANSIT_SCHEDULE_PATH = tmp_path / "broken.json"
        settings.TRANSIT_SCHEDULE_PATH.write_text("{")
        response = client.get("/api/transit/stops", box)
        assert response.status_code == 503
        assert response.json()["code"] == "transit_unavailable"

    def test_a_bus_stops_times_are_its_buses(self, client, installed) -> None:  # noqa: F811
        asked = {"lon": -76.9993, "lat": 38.8935, "at": "2026-09-30T08:00:00"}
        body = client.get("/api/transit/station-times", {**asked, "bus": 1}).json()
        assert body["lines"] and {(t["system"], t["mode"], t["line"]) for t in body["lines"]} == {
            ("Metrobus", "bus", "B10")
        }
        assert body["live"] is None
        # Without `bus`, the same point is no station.
        assert client.get("/api/transit/station-times", asked).json()["lines"] == []

    def test_a_spent_minute_is_429_and_the_page_asks_again_later(self, client, installed) -> None:  # noqa: F811
        w, s, e, n = DC
        box = {"w": w, "s": s, "e": e, "n": n, "zoom": 15}

        def attempt(k):
            address = f"203.0.113.{70 + k}"
            key = ratelimit.client_key(address)
            for _ in range(ratelimit.TRANSIT_STOPS.requests):
                ratelimit.hit(ratelimit.TRANSIT_STOPS, key)
            return client.get("/api/transit/stops", box, HTTP_X_FORWARDED_FOR=address)

        refused = in_one_window(ratelimit.TRANSIT_STOPS.window_s, attempt)
        assert refused.status_code == 429
        assert refused.has_header("Retry-After")

    def test_the_layer_has_its_own_limit(self) -> None:
        limit = ratelimit.TRANSIT_STOPS
        assert limit.scope not in {ratelimit.STATION_TIMES.scope, ratelimit.TILES.scope}
        assert limit.requests >= 60


def test_a_name_a_feed_gives_in_capitals_is_said_as_it_is_written() -> None:
    # The owner, 2026-12-20: "Some of the new transit stations are shown way too big": PRT's T
    # stops came in capitals, on the map and on their cards.
    said = {
        "SOUTH HILLS JUNCTION STATION": "South Hills Junction Station",
        "FALLOWFIELD STATION": "Fallowfield Station",
        "BROADWAY AVE AT BELASCO": "Broadway Ave at Belasco",
        "MCKEES ROCKS": "McKees Rocks",
        "6TH ST AT PNC PARK": "6th St at PNC Park",
        "RT 66S + RT 366": "Rt 66S + Rt 366",
        "S GLEBE RD WB @ S MEADE ST FS": "S Glebe Rd WB @ S Meade St FS",
        "ST VINCENT'S VILLA": "St Vincent's Villa",
        "THE MALL": "The Mall",
        "OWINGS DASH-IN MD 2": "Owings Dash-In MD 2",
        "BWI AIRPORT": "BWI Airport",
        "KENSINGTON III": "Kensington III",
        "VIVA BLDG 4": "Viva Bldg 4",
        # A name the feed writes as names are written is left as it is.
        "Station Square": "Station Square",
        "Penn Station MARC": "Penn Station MARC",
        "123": "123",
    }
    assert {name: transit.plain_case(name) for name in said} == said


def test_a_bus_stop_named_with_a_plus_is_said_as_two_streets() -> None:
    # WMATA's bus feed; Ride said "Next stop: M St NW+31 St NW." as written.
    said = {
        "M St NW+31 St NW": "M St NW & 31st St NW",
        "Pennsylvania Av NW+22 St NW": "Pennsylvania Ave NW & 22nd St NW",
        "11 St NW+U St NW": "11th St NW & U St NW",
        "Friendship Heights+Bay C": "Friendship Heights, Bay C",
        "RT 66S + RT 366": "Rt 66S & Rt 366",
        "Charles St & 25 St": "Charles St & 25 St",
        # Maryland's feed: capitals, and the stop's codes after it.
        "OAK ST & ELM ST nb": "Oak St & Elm St",
        "OAK BLVD & ELM RD opp nb": "Oak Blvd & Elm Rd",
        "Oak Ave & Elm St fs sb": "Oak Ave & Elm St",
    }
    said["MAIN ST AT WHITE ST#"] = "Main St at White St"  # NJ TRANSIT's
    said["GATE #6 INSIDE THE WRTC"] = "Gate #6 Inside The WRTC"
    said["Clothier, call 304-824-2944 for a 3/4 mile deviation"] = "Clothier"  # Tri River's
    assert {name: transit.bus_stop_name(name) for name in said} == said


def test_a_departure_is_said_in_the_minute_it_is_in() -> None:
    # 7:10:52 pm was "7:11 pm" in the step and 7:10 on the card.
    assert transit.clock(19 * 60 + 10 + 52 / 60) == "7:10 pm"
    assert transit.clock(19 * 60 + 10 + 52 / 60, date(2026, 12, 3)) == "7:10 pm"
    # A whole minute with a rounding error in it is that minute.
    assert transit.clock(19 * 60 + 11 - 1e-9) == "7:11 pm"
