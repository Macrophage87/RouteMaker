"""A route planned for possible ice or snow (`routemaker.ice_spots`).

The owner, 2026-12-06: "Decents, bridges, etc should carry a penalty." and "That penalty will
change by probability of winter weather."
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from core import routing
from routemaker import ice_spots

STEP_M = 30.0
FLAT = [0.0] * 10


def _profile(grades, start_m=50.0):
    height = start_m
    out = [(0.0, height)]
    for i, grade in enumerate(grades):
        height += grade * STEP_M
        out.append(((i + 1) * STEP_M, height))
    return out


def _trip(grades, cost):
    heights = [h for _m, h in _profile(grades)]
    length_km = STEP_M * len(grades) / 1000.0
    return {
        "legs": [{"elevation": heights, "summary": {"length": length_km}}],
        "summary": {"cost": cost},
    }


def _price(level):
    return routing.HillPrice(
        mass_kg=90.0, flat_ms=5.0, hills=0, use_hills=0.5, ice=ice_spots.scale(level)
    )


def _pieces(*runs):
    """Pieces of (metres, on a bridge) in riding order."""
    return [SimpleNamespace(metres=m, bridge=b) for m, b in runs]


def test_a_steep_descent_is_a_spot_and_a_climb_is_not():
    (spot,) = ice_spots.descents(_profile(FLAT + [-0.07] * 10 + FLAT))
    assert (spot.kind, spot.very_steep) == (ice_spots.DESCENT, False)
    assert ice_spots.descents(_profile(FLAT + [0.07] * 10 + FLAT)) == []


def test_a_very_steep_descent_costs_much_more():
    steep = ice_spots.descent_s(_profile(FLAT + [-0.06] * 10 + FLAT))
    very = ice_spots.descent_s(_profile(FLAT + [-0.10] * 10 + FLAT))
    assert steep > 0
    assert very > 2 * steep


def test_a_descents_price_rises_smoothly_with_its_grade():
    # 1 s a metre at 5%, 4 at 11% and beyond, a straight line between: no step at 8%.
    per_m = ice_spots.descent_s_per_m
    assert per_m(0.05) == pytest.approx(ice_spots.DESCENT_S_PER_M)
    assert per_m(0.08) == pytest.approx(2.5)
    assert per_m(0.11) == per_m(0.20) == pytest.approx(ice_spots.VERY_STEEP_DESCENT_S_PER_M)
    grades = [0.05 + k * 0.002 for k in range(31)]
    steps = [per_m(b) - per_m(a) for a, b in zip(grades, grades[1:], strict=False)]
    assert all(0 <= step <= 0.11 for step in steps)


def test_a_bridge_mapped_in_parts_is_one_bridge():
    found = ice_spots.bridges(_pieces((200, False), (40, True), (60, True), (300, False)))
    assert [(s.from_m, s.to_m) for s in found] == [(200.0, 300.0)]


def test_a_plank_over_a_ditch_is_not_a_bridge_worth_a_warning():
    assert ice_spots.bridges(_pieces((200, False), (8, True), (300, False))) == []
    assert ice_spots.bridge_s(_pieces((200, False), (8, True), (300, False))) == 0.0


def test_a_creek_trails_footbridges_count():
    # The route review of 2026-12-10 (W7): Sligo Creek Trail's bridges of 11, 11, 16 and 18 m
    # were under the old 30 m and the route showed no spot.
    pieces = _pieces(
        (200, False), (11, True), (300, False), (11, True), (300, False), (16, True),
        (300, False), (18, True), (100, False),
    )  # fmt: skip
    assert [round(s.length_m) for s in ice_spots.bridges(pieces)] == [11, 11, 16, 18]
    assert ice_spots.bridge_s(pieces) == pytest.approx(56 * ice_spots.BRIDGE_S_PER_M)


def test_a_crossing_is_priced_once_however_long_its_deck():
    # The same review (W3): by the metre, 659 m of Memorial Bridge lost to Key Bridge's 553 m
    # and a dirt towpath. Past BRIDGE_PRICED_M a deck costs no more.
    memorial = ice_spots.bridge_s(_pieces((100, False), (659, True), (100, False)))
    key = ice_spots.bridge_s(_pieces((100, False), (553, True), (100, False)))
    assert memorial == key == ice_spots.BRIDGE_PRICED_M * ice_spots.BRIDGE_S_PER_M
    spot = ice_spots.Spot(ice_spots.BRIDGE, 0.0, 659.0)
    assert ice_spots.spots_s([spot], 2.0) == pytest.approx(2.0 * memorial)


def _class(facility, unpaved=None):
    return routing.PieceClass("1", facility, unpaved)


def test_snow_is_priced_by_who_clears_the_way_and_a_street_is_free():
    kinds = [
        ice_spots.snow_kind(c)
        for c in (
            _class("none"),
            _class("lane"),
            _class("protected"),
            _class("path"),
            _class("path", True),
            _class("none", True),
            ("1", "path"),
        )
    ]
    assert kinds == [None, None, "side", "trail", "unpaved", "unpaved", "trail"]
    pieces = _pieces((1000, False), (1000, False), (1000, False), (1000, False))
    classes = [_class("none"), _class("protected"), _class("path"), _class("path", True)]
    metres = ice_spots.snow_metres(pieces, classes)
    assert metres == {"unpaved": 1000.0, "trail": 1000.0, "side": 1000.0}
    per = ice_spots.SNOW_S_PER_M
    assert 0 < per["side"] < per["trail"] < per["unpaved"]
    assert ice_spots.snow_s(metres) == pytest.approx(1000 * sum(per.values()))


def test_snow_is_priced_only_from_likely_up():
    weights = {level: ice_spots.snow_weight(ice_spots.scale(level)) for level in ice_spots.LEVELS}
    assert weights == {"slight": 0.0, "possible": 0.0, "likely": 1.0, "expected": 2.0}
    assert ice_spots.snow_weight(0.0) == 0.0


def test_long_unpaved_and_trail_runs_are_found_and_never_listed_as_spots():
    pieces = _pieces((300, False), (250, False), (250, False), (100, False), (300, False))
    classes = [
        _class("none"),
        _class("path"),
        _class("path"),
        _class("protected"),
        _class("path", True),
    ]
    runs = ice_spots.snow_runs(pieces, classes)
    # 500 m of trail; the 300 m of dirt is under SNOW_RUN_MIN_M and a side path is not looked round.
    assert [(s.kind, s.from_m, s.to_m) for s in runs] == [("trail", 300.0, 800.0)]
    assert ice_spots.public(runs) == []
    assert ice_spots.spots_s(runs, 2.0) == 0.0


def test_two_bridges_apart_stay_two():
    found = ice_spots.bridges(_pieces((50, True), (400, False), (80, True)))
    assert [round(s.length_m) for s in found] == [50, 80]


def test_the_price_grows_with_how_likely_the_ice_is():
    assert ice_spots.scale(None) == 0.0
    assert ice_spots.scale("nonsense") == 0.0
    assert (
        0
        < ice_spots.scale(ice_spots.POSSIBLE)
        < ice_spots.scale(ice_spots.LIKELY)
        < ice_spots.scale(ice_spots.EXPECTED)
    )


def test_the_route_choice_prices_a_descent_by_the_level():
    trip = _trip(FLAT + [-0.10] * 10 + FLAT, 0.0)
    plain = routing.rider_hill_s(trip, _price(None), 1.0)
    full = ice_spots.descent_s(routing.grade_profile(trip)) * 5.0
    for level, weight in ice_spots.LEVELS.items():
        priced = routing.rider_hill_s(trip, _price(level), 1.0)
        assert priced - plain == pytest.approx(weight * full)


def test_the_choice_goes_round_a_steep_drop_when_ice_is_likely_and_not_otherwise():
    drop = _trip(FLAT + [-0.10] * 10 + FLAT, 600.0)
    level = _trip(FLAT * 4, 700.0)
    assert routing.choose_by_steep([drop, level], _price(None), 0.2) == 0
    assert routing.choose_by_steep([drop, level], _price(ice_spots.LIKELY), 0.2) == 1


def test_the_choice_and_the_search_read_one_ice_price(monkeypatch):
    """The all-types panel of 2026-12-10 (B2): the first choice priced descents only, the
    direct guard's reading descents, bridges and snow, the calm search nothing. The choice now
    asks the reading the search makes (`refine.read_ice`), from the trips' traces."""
    from dataclasses import replace

    from core import refine

    trip = _trip(FLAT + [-0.10] * 10 + FLAT, 600.0)
    trip["legs"][0]["shape"] = "x"
    pieces = [
        routing.Piece(1, -77.0, 38.9, 300.0),
        routing.Piece(2, -77.0, 38.9, 500.0),
        replace(routing.Piece(3, -77.0, 38.9, 100.0), bridge=True),
    ]
    classes = [
        routing.PieceClass("1", "none"),
        routing.PieceClass("1", "path"),
        routing.PieceClass("1", "none"),
    ]
    monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
    monkeypatch.setattr(routing, "trace_reading", lambda trace, *a, **k: (pieces, None))
    monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only=False: classes)
    monkeypatch.setattr(routing, "decode_polyline6", lambda s: [(-77.0, 38.9), (-77.0, 38.91)])
    deadline = routing.Deadline(routing.clock() + 100, 35)

    def whole(level, snow=True):
        read = routing.ice_reader(
            "standard", {}, "weekday_offpeak", deadline, {}, ice_spots.scale(level), snow
        )
        return read(trip), read

    profile = routing.grade_profile(trip)
    descent = ice_spots.descent_s(profile)
    bridge = ice_spots.bridge_spot_s(100.0)
    trail = ice_spots.SNOW_S_PER_M[ice_spots.TRAIL] * 500.0
    likely, read = whole(ice_spots.LIKELY)
    assert likely == pytest.approx(descent + bridge + trail)
    # The same figure the search's reading holds (`refine.Analysis.ice_m`, in seconds).
    assert likely == refine.read_ice(profile, pieces, classes, [], 1.0, True).seconds
    # Snow is priced from "likely" up, and never on Mountain Bike (fat bikes ride snow).
    assert whole(ice_spots.POSSIBLE)[0] == pytest.approx(0.5 * (descent + bridge))
    assert whole(ice_spots.LIKELY, snow=False)[0] == pytest.approx(descent + bridge)
    # In the choice: the whole price where it was read, else the descents alone.
    plain = routing.rider_hill_s(trip, _price(None), 1.0)
    alone = routing.rider_hill_s(trip, _price(ice_spots.LIKELY), 1.0)
    priced = routing.rider_hill_s(trip, replace(_price(ice_spots.LIKELY), ice_read=read), 1.0)
    assert alone - plain == pytest.approx(descent * 5.0)
    assert priced - plain == pytest.approx(likely * 5.0)
    # A trip that cannot be traced has no whole price.
    monkeypatch.setattr(routing, "_trace", lambda *a, **k: None)
    assert whole(ice_spots.LIKELY)[0] is None


def test_the_choice_leaves_a_trail_for_its_snow_only_for_a_street_about_as_calm(monkeypatch):
    """The round-3 retest of 2026-12-10 (Tenleytown to Georgetown at "likely"): the trail's
    snow was charged against a street whose own snow costs nothing, so the choice moved to a
    route with LTS 3 and LTS 4. A trip's snow over a busier trip is left out
    (`routing._snow_waived_s`, the rider's own weights); over one as calm it counts."""
    from dataclasses import replace

    from core import presets

    def trip(name, cost):
        made = _trip(FLAT * 4, cost)
        made["legs"][0]["shape"] = name
        return made

    def ways(tier, facility):
        return (
            [routing.Piece(1, -77.0, 38.9, 2000.0)],
            [routing.PieceClass(tier, facility)],
        )

    read_as = {
        "trail": ways("1", "path"),
        "quiet": ways("1", "none"),
        "busy": ways("4", "none"),
        "street": ways("3", "none"),
        "longer": ([routing.Piece(1, -77.0, 38.9, 2200.0)], [routing.PieceClass("3", "none")]),
    }
    monkeypatch.setattr(routing, "_trace", lambda variant, costing, shape, *a, **k: shape)
    monkeypatch.setattr(routing, "trace_reading", lambda trace, *a, **k: (read_as[trace][0], None))
    monkeypatch.setattr(
        routing,
        "classify",
        lambda pieces, when, roadway_only=False: next(
            c for p, c in read_as.values() if p[0] is pieces[0]
        ),
    )
    monkeypatch.setattr(routing, "decode_polyline6", lambda s: [(-77.0, 38.9), (-77.0, 38.91)])
    deadline = routing.Deadline(routing.clock() + 100, 35)

    def chosen(other, exposure=presets.EXPOSURE_STANDARD, snow=True, ride="default"):
        # The trail is the router's own; the other costs it 100 s more, less than the
        # trail's snow (2,000 m at 0.1 s: 200 s, 1,000 cost seconds at 5 m/s).
        trips = [trip("trail", 600.0), trip(other, 700.0)]
        read = routing.ice_reader(
            "standard", {}, "weekday_offpeak", deadline, {}, 1.0, snow, exposure=exposure,
            snow_scale=presets.snow_scale(ride),
            snow_path_exposure=presets.snow_path_exposure(ride),
        )  # fmt: skip
        assert all(read(one) is not None for one in trips)
        price = replace(_price(ice_spots.LIKELY), ice_read=read)
        return {choose(trips, price, 1.0) for choose in CHOICES}

    CHOICES = (routing.choose_by_steep, routing.choose_by_hills)
    assert chosen("quiet") == {1}
    assert chosen("busy") == {0}
    assert chosen("busy", presets.EXPOSURE_NOVICE) == {0}
    # Mountain Bike pays no snow, so nothing moves it; and without the ride's weights
    # (a reader made for a figure alone) the price is the plain one.
    assert chosen("quiet", snow=False) == {0}
    assert chosen("busy", exposure=None) == {1}
    # By tire (the round-7 panel of 2026-12-11, C): on a calm type a plowed LTS 3 street is
    # busier than the snowed trail and the snow is left out; on Road Bike the trail's metres
    # read as LTS 3 too, so the street is no busier and the snow, at twice the price, counts.
    # An LTS 4 road is still busier on any tire.
    assert chosen("street") == {0}
    assert chosen("street", ride=presets.ROAD_BIKE) == {1}
    assert chosen("busy", ride=presets.ROAD_BIKE) == {0}
    # A street a little busier than the snowed trail waives a little of its snow, not all of
    # it (the review of PR #1655): 2.2 km of LTS 3 against 2 km of trail is 200 m over, 40 s
    # at 5 m/s of the trail's 400 s; on a calm type the whole 200 s is waived, as before.
    for ride, waived_s in ((presets.ROAD_BIKE, 40.0), ("default", 200.0)):
        pair = [trip("trail", 600.0), trip("longer", 700.0)]
        read = routing.ice_reader(
            "standard", {}, "weekday_offpeak", deadline, {}, 1.0, True,
            exposure=presets.EXPOSURE_STANDARD,
            snow_scale=presets.snow_scale(ride),
            snow_path_exposure=presets.snow_path_exposure(ride),
        )  # fmt: skip
        assert all(read(one) is not None for one in pair)
        price = replace(_price(ice_spots.LIKELY), ice_read=read)
        assert routing._snow_waived_s(pair[0], pair[1], price) == pytest.approx(waived_s), ride

    # Three trips: a calm one in between never hands the choice to a busier one. The quiet
    # street beats the trail with its snow; the busy one is cheaper than the quiet one but
    # not than the trail, whose snow is left out against it, so the quiet street stays.
    trips = [trip("trail", 600.0), trip("quiet", 700.0), trip("busy", 650.0)]
    read = routing.ice_reader(
        "standard",
        {},
        "weekday_offpeak",
        deadline,
        {},
        1.0,
        True,
        exposure=presets.EXPOSURE_STANDARD,
    )
    price = replace(_price(ice_spots.LIKELY), ice_read=read)
    assert {choose(trips, price, 1.0) for choose in CHOICES} == {1}
    # In either order: the busy one never takes the trail's place.
    assert {choose([trips[0], trips[2], trips[1]], price, 1.0) for choose in CHOICES} == {2}
    assert {choose(trips[0::2], price, 1.0) for choose in CHOICES} == {0}


def test_a_trip_with_more_very_steep_descent_is_priced_not_struck_out():
    """Round 8 (the r7 panel of 2026-12-11, B): until then a plan for ice never chose a trip
    with more 8% descent than the router's own (the all-types panel, B2), whatever each
    cost. The choice prices every descent by its grade and the level, and that decides:
    240 m at 7.8% costs less ice than 900 m at 6%, and a long 11% drop still loses."""
    from dataclasses import replace

    gentle = _trip(FLAT + [-0.06] * 30 + FLAT, 900.0)
    sharp = _trip(FLAT + [-0.078] * 8 + FLAT, 600.0)
    assert ice_spots.descent_s(_profile(FLAT + [-0.078] * 8 + FLAT)) < ice_spots.descent_s(
        _profile(FLAT + [-0.06] * 30 + FLAT)
    )
    likely = _price(ice_spots.LIKELY)
    held = replace(likely, ice_hold_steep=True)
    assert not hasattr(routing, "_ice_held")
    drop = _trip(FLAT + [-0.11] * 30 + FLAT, 600.0)
    for choose in (routing.choose_by_steep, routing.choose_by_hills):
        assert choose([gentle, sharp], likely, 0.2) == 1
        assert choose([gentle, sharp], held, 0.2) == 1
        assert choose([sharp, gentle], held, 0.2) == 0
        # 900 m at 11% pays 4 s a metre against 1.5: it is not chosen for its lower cost.
        assert choose([gentle, drop], held, 0.2) == 0


def test_a_far_longer_way_round_is_not_taken():
    drop = _trip(FLAT + [-0.10] * 10 + FLAT, 600.0)
    level = _trip(FLAT * 4, 5000.0)
    assert routing.choose_by_steep([drop, level], _price(ice_spots.EXPECTED), 0.2) == 0


def test_the_answer_lists_them_in_riding_order():
    spots = ice_spots.bridges(_pieces((50, False), (90, True))) + ice_spots.descents(
        _profile([-0.10] * 10 + FLAT)
    )
    rows = ice_spots.public(spots)
    assert [row["kind"] for row in rows] == ["descent", "bridge"]
    assert rows[0]["grade_pct"] == 10
    assert rows[1] == {
        "kind": "bridge",
        "from_m": 50,
        "to_m": 140,
        "grade_pct": None,
        "level": None,
        "days_ago": None,
    }


def test_a_reduced_plan_where_ice_is_only_possible_is_priced_at_a_quarter():
    """The owner, 2026-12-06: "the opportunity to turn it off or reduce it": reduced asks one
    level down, and `slight` is what `possible` reduces to."""
    assert ice_spots.scale("slight") == ice_spots.scale("possible") / 2 == 0.25


def test_the_choice_never_waives_the_snow_of_an_unpaved_way(monkeypatch):
    """The residual panel of 2026-12-11 (r5, cross-cutting 1 and Group Ride 2): Rockville to
    Poolesville with ice "likely" kept 16 km of dirt towpath against a busier road route,
    all its snow waived (`routing._snow_waived_s`). The unpaved share is never waived, and the
    trail share only up to what the busier trip's extra exposure buys."""
    from dataclasses import replace

    from core import presets

    def trip(name, cost):
        made = _trip(FLAT * 4, cost)
        made["legs"][0]["shape"] = name
        return made

    def ways(tier, facility, unpaved=None):
        return (
            [routing.Piece(1, -77.0, 38.9, 2000.0)],
            [routing.PieceClass(tier, facility, unpaved)],
        )

    read_as = {
        "dirt": ways("1", "path", True),
        "trail": ways("1", "path"),
        "busy": ways("4", "none"),
        "lts3": ways("1", "none"),
    }
    # 100 m of LTS 3 on the last: a street a little busier than the trail.
    read_as["lts3"] = (
        [routing.Piece(1, -77.0, 38.9, 1900.0), routing.Piece(1, -77.0, 38.9, 100.0)],
        [routing.PieceClass("1", "none"), routing.PieceClass("3", "none")],
    )
    monkeypatch.setattr(routing, "_trace", lambda variant, costing, shape, *a, **k: shape)
    monkeypatch.setattr(routing, "trace_reading", lambda trace, *a, **k: (read_as[trace][0], None))
    monkeypatch.setattr(
        routing,
        "classify",
        lambda pieces, when, roadway_only=False: next(
            c for p, c in read_as.values() if p[0] is pieces[0]
        ),
    )
    monkeypatch.setattr(routing, "decode_polyline6", lambda s: [(-77.0, 38.9), (-77.0, 38.91)])
    deadline = routing.Deadline(routing.clock() + 100, 35)

    def chosen(own, other, own_cost=600.0, other_cost=700.0):
        trips = [trip(own, own_cost), trip(other, other_cost)]
        read = routing.ice_reader(
            "standard", {}, "weekday_offpeak", deadline, {}, 1.0, True,
            exposure=presets.EXPOSURE_STANDARD,
        )  # fmt: skip
        assert all(read(one) is not None for one in trips)
        price = replace(_price(ice_spots.LIKELY), ice_read=read)
        return {
            choose(trips, price, 1.0)
            for choose in (routing.choose_by_steep, routing.choose_by_hills)
        }

    # A paved trail keeps its place against a busy street (its snow waived)...
    assert chosen("trail", "busy") == {0}
    # ...dirt does not: 2,000 m at 0.2 s is 400 s, 2,000 cost seconds at 5 m/s.
    assert chosen("dirt", "busy") == {1}
    # A street busier by 100 m of LTS 3 waives 20 s of the trail's 200 s (100 m at 5 m/s),
    # not all of it, so it is taken for 100 cost seconds more.
    assert chosen("trail", "lts3") == {1}
