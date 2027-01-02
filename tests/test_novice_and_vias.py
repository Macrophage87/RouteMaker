# ruff: noqa: F811 (the route tests' fixtures, imported by name)
"""v0.7.0 routing UX on the server: the Novice and Nervous ride type (in Riding with kids'
place) and via points that only shape the route (v0.7.0 plan, "Novice and Nervous ride
type" and "Via points vs stops").

The router is the fake of tests/test_route_api.py, so these see exactly what is sent to
Valhalla and what the answer says."""

from __future__ import annotations

import pytest
from test_my_go import save, signed_in_client
from test_route_api import (  # noqa: F401 (fixtures)
    STANDARD_EDGES,
    VERTICES,
    FakeRouter,
    as_sent,
    good_body,
    post,
    route_answer,
    router,
    segments,
    standard_router,
    trace_answer,
)

from core import presets, routing
from core.models import MyGo

pytestmark = pytest.mark.usefixtures("weekday_clock")

db = pytest.mark.django_db(transaction=True)


def three_points() -> list[list[float]]:
    return [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]


@db
class TestNoviceAndNervous:
    def test_an_old_riding_with_kids_link_plans_as_novice_and_nervous(
        self, client, segments, router
    ) -> None:
        fake = router(standard_router())
        response = post(client, good_body("kids"))
        assert response.status_code == 200, response.content
        assert response.json()["preset"] == "novice"
        assert fake.calls[0][1]["costing_options"] == as_sent(presets.costing("novice"))

    def test_the_answer_says_how_much_busy_road_is_left_and_offers_transit(
        self, client, segments, router
    ) -> None:
        """The standard world rides 900 m of LTS 3 and 400 m of LTS 4: real LTS 3 and worse
        is left, so transit and bikeshare are offered beside the bike route (item 4)."""
        router(standard_router())
        body = post(client, good_body("novice")).json()
        note = body["novice"]
        assert note["busy_m"] == pytest.approx(1300.0)
        assert note["transit"] is True
        assert note["busiest"]["level"] in (3, 4)
        # The summary reads the real levels, not the shifted ones (item 6).
        assert body["stress_m"]["3"] == pytest.approx(900.0)
        assert body["stress_m"]["4"] == pytest.approx(400.0)

    def test_a_short_busy_stretch_with_a_sidewalk_is_walked(self, client, segments, router) -> None:
        """v0.11.0 (the owner, 2026-10-21, "Walk the bad stretch"): the standard world's
        400 m of LTS 4 has a sidewalk beside it, so the Novice walks it, at walking pace."""
        walk_s = 315.0

        def route(payload: dict) -> dict:
            if payload["costing"] != "pedestrian":
                return route_answer([(VERTICES, 2.2, [10.0, 20.0, 15.0, 30.0])])
            ends = [(p["lon"], p["lat"]) for p in payload["locations"]]
            answer = route_answer([(ends, 0.42, [])])
            answer["trip"]["legs"][0]["summary"]["time"] = walk_s
            return answer

        def trace(payload: dict) -> dict:
            if payload["costing"] == "pedestrian":
                return {
                    "edges": [{"use": "footway", "road_class": "service_other", "length": 0.42}]
                }
            return trace_answer(VERTICES, STANDARD_EDGES)

        fake = router(FakeRouter({"route": route, "trace_attributes": trace}))
        body = post(client, good_body("novice")).json()
        note = body["novice"]
        (walk,) = note["walks"]
        assert (walk["from_m"], walk["to_m"], walk["ride_m"]) == (1300, 1700, 400.0)
        assert walk["distance_m"] == 420.0 and walk["duration_s"] == walk_s
        assert walk["text"].startswith("At 0.8 mi (1.3 km): walk your bike on the sidewalk")
        # Walked, not ridden: the busy riding left is the LTS 3 alone, still offering transit.
        assert note["walked_m"] == 400.0
        assert note["busy_m"] == pytest.approx(900.0)
        assert note["busiest"]["level"] == 3
        # The directions say it in place (a "walk" entry, which the ride says ahead).
        walks = [e for e in body["description"] if e["kind"] == "walk"]
        assert [e["text"] for e in walks] == [walk["text"]]
        # The time: the walk's in place of riding the stretch (its share of the router's 220 s).
        moving = body["duration_s"] - body["junction_delay_s"]
        assert moving == pytest.approx(220.0 + walk_s - 40.0, abs=0.2)
        # The road stays as it is rated.
        assert body["stress_m"]["4"] == pytest.approx(400.0)
        on_foot = [p for _u, p in fake.calls if p["costing"] == "pedestrian"]
        assert [p["costing_options"]["pedestrian"]["sidewalk_factor"] for p in on_foot[:1]] == [
            routing.WALKWAY_PREFERENCE
        ]
        # Asked once a plan (residual review 2026-12-10, items 8 and 9): the walk and its
        # trace, which the unwalkable-stretch round found, are not asked again for the answer.
        assert len(on_foot) == 2

    def test_a_busy_stretch_without_a_sidewalk_is_ridden(self, client, segments, router) -> None:
        def trace(payload: dict) -> dict:
            if payload["costing"] == "pedestrian":
                return {"edges": [{"use": "road", "road_class": "primary", "length": 0.4}]}
            return trace_answer(VERTICES, STANDARD_EDGES)

        def route(payload: dict) -> dict:
            if payload["costing"] != "pedestrian":
                return route_answer([(VERTICES, 2.2, [10.0, 20.0, 15.0, 30.0])])
            return route_answer([([(p["lon"], p["lat"]) for p in payload["locations"]], 0.4, [])])

        router(FakeRouter({"route": route, "trace_attributes": trace}))
        body = post(client, good_body("novice")).json()
        assert body["novice"]["walks"] == [] and body["novice"]["walked_m"] == 0.0
        assert body["novice"]["busy_m"] == pytest.approx(1300.0)
        assert not [e for e in body["description"] if e["kind"] == "walk"]

    def test_other_ride_types_have_no_novice_block(self, client, segments, router) -> None:
        router(standard_router())
        assert post(client, good_body("default")).json()["novice"] is None

    def test_novice_legs_are_for_the_transit_ride_types_only(self, client, router) -> None:
        fake = router(standard_router())
        response = post(client, {**good_body("default"), "novice_legs": True})
        assert response.status_code == 400
        assert fake.calls == []

    def test_my_go_keeps_an_old_kids_ride_as_novice(self) -> None:
        client, user, csrf = signed_in_client()
        r = save(client, {"open_in": "go", "ride": "kids"}, csrf)
        assert r.status_code == 200, r.content
        assert r.json()["ride"] == "novice"
        assert MyGo.objects.get(user=user).ride == "novice"


class TestNoviceNote:
    def test_a_quiet_route_offers_nothing(self) -> None:
        note = routing.novice_note({"1": 3000.0, "2": 500.0, "3": 40.0}, {}, None)
        assert note["transit"] is False
        assert note["busy_m"] == 40.0

    def test_a_route_held_at_the_ceiling_offers_transit(self) -> None:
        # A calm route held at the ceiling: transit is still offered, but nothing busy is
        # kept, so it is not over the ceiling (R5 Novice panel, low item: Ballston to
        # Shirlington at 0.99 times direct said it).
        note = routing.novice_note({"1": 3000.0, "3": 40.0}, {"limited": "ceiling"}, None)
        assert note["over_ceiling"] is False
        assert note["transit"] is True

    def test_a_busy_stretch_kept_at_the_ceiling_is_over_it(self) -> None:
        busiest = {"name": "16th St", "metres": 640.0, "level": 3}
        note = routing.novice_note({"1": 3000.0, "3": 640.0}, {"limited": "ceiling"}, busiest)
        assert note["over_ceiling"] is True
        assert note["transit"] is True
        # Walked past instead (v0.11.0), it is no longer ridden, and not over the ceiling.
        walked = routing.novice_note({"1": 3000.0, "4": 640.0}, {"limited": "ceiling"}, None, 640.0)
        assert walked["over_ceiling"] is False
        # Busy without the ceiling: no calmer way at all; transit offered, not over the ceiling.
        free = routing.novice_note({"1": 3000.0, "3": 640.0}, {}, busiest)
        assert free["over_ceiling"] is False and free["transit"] is True

    def test_the_busiest_stretch_is_the_longest_named_run_of_lts3_or_worse(self) -> None:
        def piece(name: str, metres: float, lon: float = -77.0) -> routing.Piece:
            return routing.Piece(1, lon, 38.9, metres, names=(name,) if name else ())

        pieces = [piece("Quiet St", 500), piece("16th St", 300, -77.01), piece("16th St", 200)]
        pieces += [piece("Calm Ave", 100), piece("Georgia Ave", 400)]
        classes = [("1", "none"), ("3", "none"), ("4", "none"), ("2", "none"), ("3", "none")]
        assert routing.busiest_stretch(pieces, classes) == {
            "name": "16th St",
            "metres": 500.0,
            "level": 4,
            "lts4_m": 200.0,
            # None of it on a carriageway the trace named (these pieces carry no `use`).
            "on_road_lts4_m": 0.0,
            # Its ends, for the transit hop past it (v0.11.0, `novice_hop`).
            "from": [-77.01, 38.9],
            "to": [-77.0, 38.9],
        }
        assert routing.busiest_stretch(pieces[:1], classes[:1]) is None

    def test_the_busiest_stretch_is_weighed_by_its_level(self) -> None:
        """R5 panel 2026-12-11, Novice finding 2: Columbia to Ellicott City named 1,229 m of
        LTS 3 on Frederick Road, not 520 m of unwalked LTS 4 on Columbia Road."""

        def piece(name: str, metres: float, lon: float) -> routing.Piece:
            return routing.Piece(1, lon, 39.2, metres, names=(name,))

        pieces = [piece("Columbia Rd", 520, -76.86), piece("Calm St", 300, -76.85)]
        pieces += [piece("Frederick Rd", 1229, -76.80)]
        classes = [("4", "none"), ("1", "none"), ("3", "none")]
        busiest = routing.busiest_stretch(pieces, classes)
        assert busiest["name"] == "Columbia Rd" and busiest["metres"] == 520.0
        assert busiest["level"] == 4

    def test_heavy_traffic_leads_and_a_stretch_takes_its_level_from_its_metres(self) -> None:
        """The r8 panel of 2026-12-11, Novice 4. Bowie to Jug Bay led with Croom Road (LTS 3)
        while White House Road and Old Crain Highway (LTS 4, ridden unwalked) came fourth and
        fifth; and Sarasota listed "LTS 4, 0.2 mi (316 m)" for a path with 47 m of LTS 4,
        `busy_lts4_m` 316 for 67 m ridden."""

        def piece(name: str | None, metres: float, lon: float) -> routing.Piece:
            return routing.Piece(1, lon, 38.8, metres, names=(name,) if name else ())

        # 8 km of LTS 3 outweighs 120 m of LTS 4 at any exposure weight: the level leads.
        pieces = [piece("Croom Rd", 8000, -76.70), piece("Calm St", 300, -76.71)]
        pieces += [piece("Old Crain Hwy", 120, -76.72), piece("Calm St", 300, -76.73)]
        # One road, 269 m of LTS 3 with 47 m of LTS 4 in it: under a crossing's length of it.
        pieces += [piece("Bay Path", 150, -76.74), piece("Bay Path", 47, -76.75)]
        pieces += [piece("Bay Path", 119, -76.76)]
        classes = [("3", "none"), ("1", "none"), ("4", "none"), ("1", "none")]
        classes += [("3", "none"), ("4", "none"), ("3", "none")]
        runs = routing.busy_stretches(pieces, classes)
        assert [(run["name"], run["level"], run["lts4_m"]) for run in runs] == [
            ("Old Crain Hwy", 4, 120.0),
            ("Croom Rd", 3, 0.0),
            ("Bay Path", 3, 47.0),
        ]
        assert runs[2]["metres"] == 316.0
        note = routing.novice_note({"3": 8269.0, "4": 167.0}, {}, runs[0], stretches=runs)
        assert note["busiest"]["name"] == "Old Crain Hwy"
        # The metres at LTS 4 themselves, not the whole of each run with a piece of it.
        assert note["busy_lts4_m"] == 167.0
        # More than a crossing's length of LTS 4 in a longer run does name it LTS 4, and a
        # short run takes the level most of it is at.
        pieces = [piece("Mixed Rd", 300, -76.70), piece("Mixed Rd", 200, -76.71)]
        pieces += [piece("Calm St", 300, -76.72), piece("Short Rd", 40, -76.73)]
        pieces += [piece("Short Rd", 20, -76.74)]
        classes = [("3", "none"), ("5", "none"), ("1", "none"), ("3", "none"), ("4", "none")]
        runs = routing.busy_stretches(pieces, classes)
        assert [(run["name"], run["level"]) for run in runs] == [("Mixed Rd", 5), ("Short Rd", 3)]

    def test_a_short_run_ridden_on_the_roads_own_carriageway_is_not_taken_for_a_crossing(
        self,
    ) -> None:
        """Round 10 (the r9 panel, Novice 3). Glenmont to Olney rode 9 m of Bel Pre Road at
        LTS 4, from a side path's end to the signal, with `novice.stretches` empty: under a
        crossing's length it was taken for one. On the road's own carriageway it is riding
        along the road, and the flag names it; a crosswalk over the same road is a crossing."""

        def piece(name: str | None, metres: float, lon: float, use: str) -> routing.Piece:
            return routing.Piece(1, lon, 39.08, metres, names=(name,) if name else (), use=use)

        pieces = [
            piece("Side Path", 400, -77.07, "cycleway"),
            piece("Bel Pre Rd", 9, -77.071, "road"),
        ]
        pieces += [piece("Homecrest Rd", 300, -77.072, "road")]
        pieces += [piece("Georgia Ave", 30, -77.073, "pedestrian_crossing")]
        classes = [("1", "none"), ("4", "none"), ("2", "none"), ("4", "none")]
        runs = routing.busy_stretches(pieces, classes)
        assert [(r["name"], r["on_road_lts4_m"]) for r in runs] == [
            ("Georgia Ave", 0.0),
            ("Bel Pre Rd", 9.0),
        ]
        note = routing.novice_note({"4": 39.0}, {}, runs[0], stretches=runs)
        assert [(r["name"], r["metres"], r["level"]) for r in note["stretches"]] == [
            ("Bel Pre Rd", 9.0, 4)
        ]
        assert note["busy_lts4_m"] == 9.0
        # Walked (read LTS 1 once walked, as the answer reads it): not named.
        walked = [*classes[:1], ("1", "none"), *classes[2:]]
        runs = routing.busy_stretches(pieces, walked)
        assert routing.novice_note({"4": 30.0}, {}, runs[0], stretches=runs)["stretches"] == []

    def test_every_busy_stretch_is_listed_and_a_crossing_piece_never_leads(self) -> None:
        """The R7 panel, Novice finding 2.4: the flag named one stretch (Bowie to Jug Bay,
        "Croom Road, 0.8 mi" of 4.9 mi busy on eight roads), and Fort Myers led with a 36 ft
        LTS 4 crossing piece while a road went unnamed. Every run longer than a crossing is
        on the note, the worst first; a crossing piece comes after them all."""

        def piece(name: str | None, metres: float, lon: float) -> routing.Piece:
            return routing.Piece(1, lon, 38.8, metres, names=(name,) if name else ())

        pieces = [piece(None, 11, -76.70), piece("Calm St", 300, -76.71)]
        pieces += [piece("Croom Rd", 1300, -76.72), piece("Calm St", 300, -76.73)]
        pieces += [piece("White House Rd", 233, -76.74), piece("Calm St", 50, -76.75)]
        pieces += [piece("University Dr", 266, -76.76)]
        classes = [("4", "none"), ("1", "none"), ("3", "none"), ("1", "none")]
        classes += [("4", "none"), ("1", "none"), ("3", "none")]
        runs = routing.busy_stretches(pieces, classes)
        # LTS 4 at Novice's 8 to 1 leads; then the LTS 3 runs by length; the 11 m piece last.
        assert [(run["name"], run["metres"]) for run in runs] == [
            ("White House Rd", 233.0),
            ("Croom Rd", 1300.0),
            ("University Dr", 266.0),
            (None, 11.0),
        ]
        assert routing.busiest_stretch(pieces, classes) == runs[0]
        # Alone, the crossing piece is still the busiest (the flag then reads the total).
        assert routing.busiest_stretch(pieces[:2], classes[:2])["metres"] == 11.0
        stress = {"1": 650.0, "3": 1566.0, "4": 244.0}
        note = routing.novice_note(stress, {}, runs[0], stretches=runs)
        assert [run["name"] for run in note["stretches"]] == [
            "White House Rd",
            "Croom Rd",
            "University Dr",
        ]
        assert note["busy_lts4_m"] == 233.0 and note["busy_m"] == 1810.0
        assert note["busiest"]["name"] == "White House Rd"
        # A note made without the list (an older caller) has none, not a failure.
        assert routing.novice_note(stress, {}, runs[0])["stretches"] == []


@db
class TestViaPoints:
    def test_a_via_point_is_passed_without_a_stop(self, client, segments, router) -> None:
        fake = router(standard_router())
        response = post(client, {"points": three_points(), "preset": "default", "via_points": [1]})
        assert response.status_code == 200, response.content
        types = [loc["type"] for loc in fake.calls[0][1]["locations"]]
        assert types == ["break", routing.VIA_LOCATION_TYPE, "break"]

    def test_the_description_calls_a_via_point_so_and_numbers_only_stops(
        self, client, segments, router
    ) -> None:
        # Round-3 audit D29: never "Stop 1" for a point ridden through.
        def trace(payload: dict) -> dict:
            line = routing.decode_polyline6(payload["encoded_polyline"])
            return trace_answer(line, [(101, 0, len(line) - 1, 1.0)])

        router(
            FakeRouter(
                {
                    "route": route_answer(
                        [(VERTICES[0:3], 1.0, [10.0, 20.0]), (VERTICES[2:], 1.2, [20.0, 30.0])]
                    ),
                    "trace_attributes": trace,
                }
            )
        )
        body = post(
            client, {"points": three_points(), "preset": "default", "via_points": [1]}
        ).json()
        boundaries = [e for e in body["description"] if e["kind"] == "via"]
        assert len(boundaries) == len(body["leg_ends"]) - 1
        assert [e["via"] for e in boundaries] == [1]
        assert boundaries[0]["text"].startswith("Via point at ")

    def test_via_boundaries_are_the_middle_vias_where_legs_match_points(self) -> None:
        assert routing.via_boundaries(4, (2,), 3) == (2,)
        assert routing.via_boundaries(4, (0, 3, 1), 3) == (1,)
        # Legs that are not one per gap (a long plan's own legs): none is known to be a via.
        assert routing.via_boundaries(4, (2,), 5) == ()

    def test_without_via_points_every_point_is_a_stop(self, client, segments, router) -> None:
        fake = router(standard_router())
        post(client, {"points": three_points(), "preset": "default"})
        assert [loc["type"] for loc in fake.calls[0][1]["locations"]] == ["break"] * 3

    @pytest.mark.parametrize("vias", [[0], [2], [1, 1], [5]])
    def test_the_ends_and_unknown_points_cannot_be_via_points(self, client, router, vias) -> None:
        fake = router(standard_router())
        body = {"points": three_points(), "preset": "default", "via_points": vias}
        assert post(client, body).status_code == 400
        assert fake.calls == []


class TestLocationType:
    def test_only_a_middle_point_named_a_via_is_one(self) -> None:
        assert routing.location_type(0, 3, (0,)) == "break"
        assert routing.location_type(1, 3, (1,)) == routing.VIA_LOCATION_TYPE
        assert routing.location_type(1, 3, ()) == "break"
        assert routing.location_type(2, 3, (2,)) == "break"
        # Valhalla's through types: no U-turn at the point.
        assert routing.VIA_LOCATION_TYPE in ("through", "break_through")
