"""Raters' junction ratings in the planner (the owner, 2026-11-20: "Build, free below 2.5").

A junction node the raters rated sets the stress cost of the movement the route makes there:
nothing below 2.5, the model's own scale from 2.5 up, the ride time's factor on top. A
divided road's crossing rated at both carriageway nodes is charged once.
"""

from __future__ import annotations

import gzip
import io
from dataclasses import replace

import pytest
from django.core.management import call_command

from routemaker import intersections as m
from routemaker import ridetime
from routemaker.intersections import Control, Junction, Movement, RaterRating, Road

QUIET = Road(2, names=frozenset({"quiet st"}))
BUSY = Road(4, speed_mph=40.0, lanes=2, oneway=False, urban=True, names=frozenset({"big rd"}))


def rater(cross=None, left=None, along=None, lon=-77.0, lat=38.9) -> RaterRating:
    return RaterRating(lon, lat, (cross, left, along), (None, None, None))


def junction(**fields) -> Junction:
    base = {
        "m": 0.0,
        "lon": -77.0,
        "lat": 38.9,
        "movement": Movement.STRAIGHT,
        "incoming": QUIET,
        "outgoing": QUIET,
        "crossed": (BUSY,),
        "control": Control.STOP,
    }
    return Junction(**(base | fields))


def test_a_rated_crossing_below_two_and_a_half_costs_nothing() -> None:
    for level in (1.0, 1.5):
        assert m.assess(junction(rater=rater(cross=level))) is None
    # A give-way crossing rated 2 costs a little (test_intersections, TestRaterGiveWay).


def test_a_rated_crossing_costs_the_models_scale() -> None:
    for level, ft in ((2.5, 800.0), (3.0, 1600.0), (3.5, 2800.0), (4.0, 4000.0), (5.0, 10560.0)):
        event = m.assess(junction(rater=rater(cross=level)))
        assert event is not None and event.cost_ft == pytest.approx(ft), level
        assert event.rater_level == level
    assert m.rater_cost_ft(4.5) == pytest.approx((4000.0 + 10560.0) / 2)


def test_the_rating_replaces_the_models_cost() -> None:
    model = m.assess(junction())
    rated = m.assess(junction(rater=rater(cross=3.0)))
    assert model is not None and model.cost_ft > 1600.0
    assert rated is not None and rated.cost_ft == pytest.approx(1600.0)


def test_rush_hour_multiplies_a_rated_gap_wait() -> None:
    plain = m.assess(junction(rater=rater(cross=4.0)))
    rush = m.assess(junction(rater=rater(cross=4.0)), when=ridetime.WEEKDAY_RUSH)
    assert plain is not None and rush is not None
    assert rush.cost_ft == pytest.approx(4000.0 * m.UNSIGNALISED_RUSH_FACTOR)
    assert rush.untimed_ft == pytest.approx(4000.0)


def test_the_route_s_movement_picks_the_rating() -> None:
    r = rater(cross=4.0, left=5.0, along=1.0)
    left = m.assess(junction(movement=Movement.LEFT, crossed=(), outgoing=BUSY, rater=r))
    assert left is not None and left.rater_level == 5.0
    # Riding along the big road past a quiet side street: `along`, free.
    along = junction(incoming=BUSY, outgoing=BUSY, crossed=(QUIET,), continues=True, rater=r)
    assert m.rater_move(along) == "along"
    assert m.assess(along) is None


def test_a_right_turn_and_a_missing_movement_keep_the_models_cost() -> None:
    right = junction(movement=Movement.RIGHT, crossed=(), outgoing=BUSY)
    assert m.rater_move(right) is None
    assert m.assess(replace(right, rater=rater(cross=1.0))) == m.assess(right)
    # The loader drops a move the one-way check flags: no rating, the model's cost.
    assert m.assess(junction(rater=rater(left=2.0))) == m.assess(junction())


def test_a_rider_rating_still_comes_first() -> None:
    event = m.assess(junction(rating=2, rater=rater(cross=5.0)))
    assert event is not None and event.rating == 2 and event.rater_level is None


def test_a_mass_ride_keeps_its_own_reading() -> None:
    assert m.assess(junction(rater=rater(cross=1.0)), group=True) == m.assess(
        junction(), group=True
    )


def test_a_quiet_junction_the_raters_find_hard_costs_something() -> None:
    quiet = junction(crossed=(replace(QUIET, names=frozenset({"other st"})),))
    assert m.assess(quiet) is None
    event = m.assess(replace(quiet, rater=rater(cross=3.0)))
    assert event is not None and event.kind == "rated" and event.cost_ft == pytest.approx(1600.0)


def test_with_raters_matches_the_node_only() -> None:
    # A degree of longitude at 38.9 N is about 86.6 km: 0.00001 is about 0.9 m, 0.0001 9 m.
    same = rater(cross=4.0, lon=-77.00001)
    beside = rater(cross=4.0, lon=-77.0001)
    assert m.with_raters([junction()], [same])[0].rater == same
    # A sidepath's crossing of a side street 9 m from the arterial's rated junction is its
    # own junction: it never reads the arterial's crossing (review, 2026-11-20).
    assert m.with_raters([junction()], [beside])[0].rater is None


def test_a_raters_rating_comes_before_the_models_estimate() -> None:
    real = rater(cross=4.0)
    guess = m.replace(rater(left=2.0, lat=38.9001), by_model=True)
    near, far = junction(), junction(m=20.0, lat=38.9001)
    assert [j.rater for j in m.with_raters([near, far], [real, guess])] == [real, real]
    assert m.with_raters([near, far], [guess])[0].rater is None  # an estimate is not lent
    assert m.with_raters([far], [guess])[0].rater == guess
    here = m.replace(guess, lat=38.9)
    assert m.rater_at(-77.0, 38.9, [real, here]) == m.rater_at(-77.0, 38.9, [here, real]) == real


def test_a_divided_roads_far_carriageway_takes_the_near_nodes_rating() -> None:
    side = replace(BUSY, oneway=True, ways=frozenset({1}))
    other = replace(BUSY, oneway=True, ways=frozenset({2}))
    near = junction(crossed=(side,))
    far = junction(m=25.0, lon=-76.9997, crossed=(other,))
    for level, cost in ((1.5, None), (2.0, m.RATER_GIVE_WAY_FT), (4.0, 4000.0)):
        built = m.with_raters([near, far], [rater(cross=level)])
        assert all(j.rater is not None for j in built)
        events = m.merge_nearby([e for e in map(m.assess, built) if e is not None])
        if cost is None:
            assert events == []
        else:
            assert len(events) == 1 and events[0].cost_ft == pytest.approx(cost)


def test_riding_on_where_the_name_changes_is_riding_along() -> None:
    renamed = replace(BUSY, names=frozenset({"new rd"}))
    j = junction(incoming=BUSY, outgoing=renamed, crossed=(QUIET,), continues=False)
    assert m.rater_move(j) == "along"
    # Two roads alike, met from one onto the other's crossing: the crossing is rated.
    alike = junction(incoming=BUSY, outgoing=BUSY, crossed=(replace(BUSY, names=frozenset()),))
    assert m.rater_move(alike) == "cross"


def test_a_divided_road_rated_at_both_carriageways_is_charged_once() -> None:
    side = replace(BUSY, oneway=True, ways=frozenset({1}))
    other = replace(BUSY, oneway=True, ways=frozenset({2}))
    first = m.assess(junction(crossed=(side,), rater=rater(cross=4.0)))
    second = m.assess(junction(m=25.0, crossed=(other,), rater=rater(cross=4.0)))
    assert first is not None and second is not None
    merged = m.merge_nearby([first, second])
    assert len(merged) == 1 and merged[0].cost_ft == pytest.approx(4000.0)


# --- The raters' seconds scale the measured waits ---------------------------------------


def _raw(**fields):
    from routemaker import trace_junctions as t

    base = {
        "m": 100.0,
        "lon": -77.0,
        "lat": 38.9,
        "in_edge_id": None,
        "in_way": 1,
        "out_way": 1,
        "movement": Movement.STRAIGHT,
        "in_use": "road",
        "out_use": "road",
        "others": (("road", False), ("road", False)),
        "in_class": "residential",
        "out_class": "residential",
        "other_classes": ("primary", "primary"),
        "signal": True,
        "in_heading": 90.0,
        "other_headings": (0.0, 180.0),
    }
    return t.RawJunction(**(base | fields))


def _signal_rater(cross_s: float) -> RaterRating:
    return RaterRating(-77.0, 38.9, (2.0, 3.0, 1.0), (cross_s, 40.0, 6.0), "signal")


MEDIANS = {("signal", "cross"): 30.0, ("signal", "left"): 40.0, ("signal", "along"): 6.0}


def test_a_wait_is_scaled_by_its_rated_seconds_over_the_median() -> None:
    from routemaker import junction_delay as d

    raw = _raw()
    found = d.waits([raw])
    assert len(found) == 1
    model = found[0]
    # Rated at the median: the measured wait as it is.
    same = d.rater_scaled(found, [raw], [_signal_rater(30.0)], MEDIANS)
    assert same[0].seconds == pytest.approx(model.seconds)
    # Rated at 45 s against a 30 s median: half as long again, shown, ranked and red.
    longer = d.rater_scaled(found, [raw], [_signal_rater(45.0)], MEDIANS)[0]
    assert longer.seconds == pytest.approx(model.seconds * 1.5)
    assert longer.ranked_s == pytest.approx(model.ranked_s * 1.5)
    assert longer.red_s == pytest.approx(model.red_s * 1.5)


def test_the_ratio_is_held_in_range() -> None:
    from routemaker import junction_delay as d

    raw = _raw()
    found = d.waits([raw])
    long = d.rater_scaled(found, [raw], [_signal_rater(300.0)], MEDIANS)[0]
    short = d.rater_scaled(found, [raw], [_signal_rater(1.0)], MEDIANS)[0]
    assert long.seconds == pytest.approx(found[0].seconds * d.RATER_RATIO_MAX)
    assert short.seconds == pytest.approx(found[0].seconds * d.RATER_RATIO_MIN)


def test_an_unrated_wait_or_no_medians_keeps_the_model() -> None:
    from routemaker import junction_delay as d

    raw = _raw()
    found = d.waits([raw])
    far = replace(_signal_rater(60.0), lon=-77.01)
    assert d.rater_scaled(found, [raw], [far], MEDIANS) == found
    assert d.rater_scaled(found, [raw], [_signal_rater(60.0)], {}) == found


def test_a_run_reads_the_rated_node_past_its_first() -> None:
    from routemaker import junction_delay as d

    # The run starts at a stop line 10 m short of the rated signal node.
    stop_line = _raw(m=90.0, lon=-77.0002, others=(), other_classes=(), other_headings=())
    raw = _raw()
    found = d.waits([stop_line, raw])
    assert len(found) == 1
    scaled = d.rater_scaled(found, [stop_line, raw], [_signal_rater(45.0)], MEDIANS)
    assert scaled[0].seconds == pytest.approx(found[0].seconds * 1.5)


def test_a_left_reads_the_left_seconds() -> None:
    from routemaker import junction_delay as d

    raw = _raw(movement=Movement.LEFT)
    found = d.waits([raw])
    scaled = d.rater_scaled(found, [raw], [_signal_rater(60.0)], MEDIANS)
    # The left is rated 40 s against a 40 s median: as it was, whatever the crossing says.
    assert scaled[0].seconds == pytest.approx(found[0].seconds)


# --- Loading and reading the table ----------------------------------------------------

HEADER = "junction,control_tagged,movement,stress,delay_s,decided_by,oneway_flag"
CSV = "\n".join(
    [
        HEADER,
        "j1,signal,cross,3.5,30,first pass opus,",
        "j1,signal,left,4,45,opus review,",
        "j1,signal,along,1,6,first pass opus,",
        "j2,stop,cross,4.5,40,first pass sonnet,one-way main road (driveway or service road)",
        "j2,stop,left,,,cannot be made (opus review),",
        "j2,stop,along,1,0,first pass sonnet,",
        "j3,none,cross,2,5,first pass sonnet,",
    ]
)
NODES = "\n".join(
    [
        "junction\tnode\tlon\tlat",
        "j1\t1\t-77.0\t38.9",
        "j1\t5\t-76.9997\t38.9",
        "j2\t2\t-77.01\t38.9",
        "j2\t1\t-77.01\t38.9",
        "j9\t9\t-77.02\t38.9",
    ]
)


def _files(tmp_path):
    ratings = tmp_path / "ratings.csv.gz"
    with gzip.open(ratings, "wt", encoding="utf-8") as out:
        out.write(CSV + "\n")
    nodes = tmp_path / "junction-nodes.tsv"
    nodes.write_text(NODES + "\n")
    return str(ratings), str(nodes)


@pytest.mark.django_db
def test_the_loader_is_dry_unless_confirmed(tmp_path) -> None:
    from core.models import JunctionRater

    out = io.StringIO()
    call_command("load_junction_raters", *_files(tmp_path), stdout=out)
    text = out.getvalue()
    assert "2 junctions at 3 nodes, 5 movements rated" in text
    assert "dropped 1 movements: one-way flag" in text
    assert "dropped 1 movements: cannot be made" in text
    assert "dropped 1 junctions: no nodes" in text
    assert "skipped 1 nodes: duplicate node" in text
    assert "skipped 1 nodes: unrated node" in text
    assert JunctionRater.objects.count() == 0


@pytest.mark.django_db
def test_a_confirmed_load_replaces_the_table_and_reads_near_a_route(tmp_path) -> None:
    from core import junction_raters
    from core.models import JunctionRater

    call_command("load_junction_raters", *_files(tmp_path), "--confirm", stdout=io.StringIO())
    call_command("load_junction_raters", *_files(tmp_path), "--confirm", stdout=io.StringIO())
    assert JunctionRater.objects.count() == 3
    # Both of j1's nodes carry its rating.
    assert len(junction_raters.near([(-76.9997, 38.9)])) == 1
    found = junction_raters.near([(-77.00002, 38.9)])
    assert len(found) == 1
    rated = found[0]
    assert rated.control == "signal"
    assert rated.stress == (3.5, 4.0, 1.0) and rated.delay_s == (30.0, 45.0, 6.0)
    # j2's crossing was flagged one-way and its left cannot be made: only riding along.
    (j2,) = junction_raters.near([(-77.01, 38.9)])
    assert j2.stress == (None, None, 1.0)
    assert junction_raters.near([(-76.9, 38.9)]) == ()
    # The map's view: j1 once, at its own node (1, not the middle of its two), coloured by its
    # hardest movement; j2 (only riding along, at 1) is below 3 and not shown.
    view = junction_raters.in_box((-77.02, 38.89, -76.99, 38.91))
    assert view["cut"] is False
    (dot,) = view["junctions"]
    assert (dot["lon"], dot["lat"]) == (-77.0, 38.9)
    assert dot["level"] == 4.0
    assert dot["control"] == "signal"
    assert [(m["move"], m["level"], m["wait_s"]) for m in dot["moves"]] == [
        ("cross", 3.5, 30),
        ("left", 4.0, 45),
        ("along", 1.0, 6),
    ]
    assert junction_raters.in_box((-76.95, 38.89, -76.92, 38.91)) == {"junctions": [], "cut": False}
    # At the very closest zoom the quiet ones too, j2 with its stop sign.
    found = junction_raters.in_box((-77.02, 38.89, -76.99, 38.91), every=True)["junctions"]
    assert sorted((j["level"], j["control"]) for j in found) == [(1.0, "stop"), (4.0, "signal")]
    medians = junction_raters.medians()
    assert medians[("signal", "cross")] == pytest.approx(30.0)
    assert junction_raters.digest()


def test_a_signal_rated_free_keeps_its_signal_for_the_delay_model() -> None:
    signal = junction(control=Control.SIGNAL, rater=rater(cross=2.0))
    (event,) = m.assess_route([signal])
    assert event.cost_ft == 0.0 and not event.flagged and event.rater_level == 2.0
    assert event.signals == ((-77.0, 38.9),)


def test_a_rated_signal_still_prices_the_stop_sign_by_the_model() -> None:
    plain = m.assess_route([junction(control=Control.SIGNAL)])[0]
    rated = m.assess_route([junction(control=Control.SIGNAL, rater=rater(cross=3.0))])[0]
    assert rated.stop_extra == plain.stop_extra and plain.stop_extra[0][1] > 0


def test_a_turn_onto_a_road_does_not_lend_its_rating_to_a_turn_off_it() -> None:
    onto = junction(movement=Movement.RIGHT, crossed=(), outgoing=BUSY, rater=rater(left=5.0))
    off = junction(m=40.0, lon=-76.9996, movement=Movement.LEFT, incoming=BUSY, crossed=())
    assert m.with_raters([onto, off], [rater(left=5.0)])[1].rater is None


def test_a_jog_across_a_two_way_road_does_not_share_a_rating() -> None:
    # Left onto Big Rd at A, left off it 40 m on at B: each lists Big Rd's other lanes as
    # crossed, but they are two junctions.
    onto = junction(movement=Movement.LEFT, outgoing=BUSY, crossed=(BUSY,))
    off = junction(m=40.0, lon=-76.9996, movement=Movement.LEFT, incoming=BUSY, crossed=(BUSY,))
    assert m.with_raters([onto, off], [rater(left=5.0)])[1].rater is None


# --- The marker and the junction's panel (the owner, 2026-11-15: a dot "at each crossing
# rated 3+", "The junction should be clickable") -------------------------------------


def test_a_rated_junction_is_marked_from_three_up() -> None:
    low = m.assess(junction(rater=rater(cross=2.5)))
    assert low is not None and low.cost_ft == pytest.approx(800.0), "a 2.5 still costs"
    assert not low.flagged and low.severity is None, "but is not marked"
    for level in (3.0, 3.5, 4.0, 5.0):
        event = m.assess(junction(rater=rater(cross=level)))
        assert event is not None and event.flagged, level


def test_a_rated_event_carries_its_movement_and_the_whole_reading() -> None:
    r = RaterRating(-77.0, 38.9, (4.0, 5.0, 1.5), (40.0, None, 3.0), "stop")
    event = m.assess(junction(rater=r))
    assert event is not None
    assert (event.rater_move, event.rater_level, event.rater) == ("cross", 4.0, r)


def test_the_route_answer_says_the_rated_movements() -> None:
    from core.routing import _intersection_rows

    r = RaterRating(-77.0, 38.9, (4.0, None, 1.5), (40.4, None, None), "stop")
    rated = m.assess(junction(rater=r))
    model = m.assess(junction())
    assert rated is not None and model is not None
    rows = _intersection_rows([rated, model])
    assert rows[0]["rated"] == {
        "move": "cross",
        "level": 4.0,
        "estimated": False,
        "moves": [
            {"move": "cross", "level": 4.0, "wait_s": 40},
            {"move": "along", "level": 1.5, "wait_s": None},
        ],
    }, "a movement that cannot be made (left) is left out"
    assert rows[1]["rated"] is None


def test_the_trained_models_level_is_shown_as_estimated_at_the_same_cost() -> None:
    # The chart's key: "Filled: rated by riders. Hollow: estimated." Our trained model's level
    # sets the cost and the colour just as a rater's does, and is never shown as a rating.
    from core.routing import _intersection_rows
    from routemaker import calm
    from routemaker.describe import _rated_level

    spans = [{"from_m": 0, "to_m": 1000, "tier": 2, "facility": "none"}]
    pricing = calm.Pricing(use_roads=0.2, quiet_cost_s=0.44)
    for level in (2.5, 3.0, 3.5, 4.0, 5.0):
        for when in (None, *ridetime.WHENS):
            rated = m.assess(junction(m=300.0, rater=rater(cross=level)), when=when)
            by_model = replace(rater(cross=level), by_model=True)
            guess = m.assess(junction(m=300.0, rater=by_model), when=when)
            assert rated is not None and guess is not None
            assert "(rated LTS" in rated.reason and "rated" not in guess.reason
            kept = replace(guess, reason=rated.reason, rater=rated.rater)
            # Every other field, those left out of == too.
            assert vars(kept) == vars(rated), (level, when)
            assert _rated_level(guess) == {}
            scores = [calm.score(spans, [e], pricing, [0]) for e in (rated, guess)]
            assert scores[0]["total_calm_m"] == scores[1]["total_calm_m"]
            assert all("rated_level" not in p for p in scores[1]["points"])
            if guess.flagged:
                assert scores[0]["points"][0]["rated_level"] == level
                (was,), (row,) = _intersection_rows([rated]), _intersection_rows([guess])
                # The card keeps the levels, marked estimated.
                assert not was["rated"]["estimated"]
                assert row["rated"] == {**was["rated"], "estimated": True}
                assert {**row, "rated": 0, "reason": ""} == {**was, "rated": 0, "reason": ""}


def test_a_divided_road_the_model_estimated_is_still_charged_once() -> None:
    def crossing(at: float, by_model: bool) -> m.Event:
        road = replace(BUSY, oneway=True, ways=frozenset({int(at) + 1}))
        level = replace(rater(cross=4.0), by_model=by_model)
        event = m.assess(junction(m=at, crossed=(road,), rater=level))
        assert event is not None
        return event

    costs = [
        [e.cost_ft for e in m.merge_nearby([crossing(0.0, guess), crossing(15.0, guess)])]
        for guess in (False, True)
    ]
    assert costs[0] == costs[1] == [pytest.approx(4000.0)]


def test_a_rated_turns_description_carries_its_level() -> None:
    from routemaker.describe import _rated_level

    hard = m.assess(junction(rater=rater(cross=4.0)))
    mild = m.assess(junction(rater=rater(cross=2.5)))
    assert _rated_level(hard) == {"rated_level": 4.0}
    assert _rated_level(mild) == {}, "not marked below 3"
    assert _rated_level(None) == {}


def test_the_map_view_must_be_zoomed_in() -> None:
    from core import junction_raters

    assert junction_raters.parse_box("-77.02,38.89,-76.99,38.91") == (-77.02, 38.89, -76.99, 38.91)
    for bad in ("-77.2,38.89,-76.99,38.91", "1,2,3", "a,b,c,d", "-76.99,38.89,-77.02,38.91"):
        with pytest.raises(ValueError):
            junction_raters.parse_box(bad)


def test_a_map_junction_takes_its_hardest_movements_level() -> None:
    from core import junction_raters

    (row,) = junction_raters.box_rows(
        [("j1", -77.0, 38.9, 3.0, None, 4.5, 20.4, None, None, ["none", "yield"])]
    )
    assert row == {
        "lon": -77.0,
        "lat": 38.9,
        "level": 4.5,
        "moves": [
            {"move": "cross", "level": 3.0, "wait_s": 20},
            {"move": "along", "level": 4.5, "wait_s": None},
        ],
        "control": "yield",
    }


def test_a_junctions_control_is_its_nodes_strongest() -> None:
    """The card's one line of control (the owner, 2026-12-11: "intersections should list if
    it's all way stop, signalled, give way, etc."), carried in the map's rows."""
    from core.junction_raters import control_key

    assert control_key(["none", "stop", "signal"]) == "signal"
    assert control_key(["", "Stop"]) == "stop"
    assert control_key(["crosswalk only", "none"]) == "crosswalk"
    assert control_key(["", None, "something else"]) == "none"
    assert control_key([]) == "none"


def test_a_left_that_never_meets_the_busiest_road_is_not_its_rated_left() -> None:
    """Pacific Blvd x Dresden St, Sterling (the owner, 2026-11-28): a side path joins the
    arterial's carriageway node, and a left off it onto Dresden St (LTS 3) read Pacific
    Blvd's rated left, 4.5. The raters rated the left off or onto the busiest road."""
    path = Road(2, names=frozenset({"path"}))
    # Read by its traffic at the junction (`by_traffic`) it is 4; the busiest road at the
    # node is still Pacific Blvd, which the move never meets.
    side = Road(
        3, speed_mph=35.0, lanes=2, oneway=False, aadt=1900, names=frozenset({"dresden st"})
    )
    r = rater(cross=4.5, left=4.5, along=1.5)
    left = junction(
        movement=Movement.LEFT, incoming=path, outgoing=side, crossed=(side,), meets_top=False
    )
    assert m.rater_move(left) is None
    event = m.assess(replace(left, rater=r))
    assert event is not None and event.rater_level is None
    assert event == m.assess(left)
    # Straight on along the path past the side street is riding past the arterial: `along`.
    on = junction(incoming=path, outgoing=path, crossed=(side,), continues=True, meets_top=False)
    assert m.rater_move(on) == "along"
    assert m.assess(replace(on, rater=r)) is None


def test_a_move_that_meets_the_busiest_road_keeps_its_rating() -> None:
    r = rater(cross=4.5, left=4.5, along=1.5)
    onto = junction(movement=Movement.LEFT, crossed=(), outgoing=BUSY, meets_top=True)
    assert m.rater_move(onto) == "left"
    across = junction(meets_top=True)
    assert m.rater_move(across) == "cross"
    assert m.assess(replace(across, rater=r)).rater_level == 4.5
    # Not read (the rider's own road unknown): the rating stands.
    unknown = junction(movement=Movement.LEFT, crossed=(), outgoing=Road(None), meets_top=None)
    assert m.rater_move(unknown) == "left"


def _way(schema: str, way: int, lon: float, lat: float, **columns) -> None:
    """A segment running east-west through (lon, lat)."""
    from django.db import connection

    names = "".join(f", {name}" for name in columns)
    marks = "".join(", %s" for _ in columns)
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            f"stress_rule{names}) VALUES (%s, 0, ST_SetSRID(ST_MakeLine(ST_MakePoint(%s, %s), "
            f"ST_MakePoint(%s, %s)), 4326), 2, 'x'{marks})",
            [way, lon - 0.0005, lat, lon + 0.0005, lat, *columns.values()],
        )  # fmt: skip


@pytest.mark.django_db(transaction=True)
def test_only_a_junction_a_road_meets_is_a_map_dot(tmp_path, segment_schemas) -> None:
    """The owner, 2026-12-09: "When zoomed in, there's a bunch of random connections that are
    marked as intersections": the joins of a park's walks. Where only paths meet, no dot."""
    from core import junction_raters

    live, _ = segment_schemas
    call_command("load_junction_raters", *_files(tmp_path), "--confirm", stdout=io.StringIO())
    box = (-77.02, 38.89, -76.99, 38.91)
    # j1 (at -77.0) on a street; j2 (at -77.01) where two walks join, a hidden service way by it.
    _way(live, 1, -77.0, 38.9, is_trail_class=False, map_class="road")
    _way(live, 2, -77.01, 38.9, is_trail_class=True, map_class="road")
    _way(live, 3, -77.01, 38.9, is_trail_class=False, map_class="hidden")
    assert [j["lon"] for j in junction_raters.in_box(box, every=True)["junctions"]] == [-77.0]
    # A street through the walks' join (a path crossing a road): its dot again.
    _way(live, 4, -77.01, 38.9, is_trail_class=False, map_class="road")
    found = junction_raters.in_box(box, every=True)["junctions"]
    assert sorted(j["lon"] for j in found) == [-77.01, -77.0]


def _line(schema: str, way: int, points, trail: bool = False) -> None:
    """A segment along `points` (lon, lat)."""
    from django.db import connection

    line = ", ".join(f"ST_MakePoint({x}, {y})" for x, y in points)
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            f"stress_rule, is_trail_class, map_class) VALUES (%s, 0, "
            f"ST_SetSRID(ST_MakeLine(ARRAY[{line}]), 4326), 2, 'x', %s, 'road')",
            [way, trail],
        )  # fmt: skip


@pytest.mark.django_db(transaction=True)
def test_a_dot_sits_where_the_most_roads_meet(tmp_path, segment_schemas) -> None:
    """The owner, 2026-12-11, at 15th St and K St NW: "The dots appear sporadically and not at
    major intersections". The junction's smallest node id was a crosswalk node on 15th St beside
    K St's service road; its dot belongs at the crossing, where the most road arms leave."""
    from core import junction_raters

    live, _ = segment_schemas
    call_command("load_junction_raters", *_files(tmp_path), "--confirm", stdout=io.StringIO())
    box = (-77.02, 38.89, -76.99, 38.91)
    # j1's node 1 (-77.0) is mid-block on one street (two arms) with a crosswalk across it;
    # its node 5 (-76.9997) is where that street crosses another (four arms).
    _line(live, 1, [(-77.001, 38.9), (-76.9997, 38.9)])
    _line(live, 2, [(-76.9997, 38.9), (-76.999, 38.9)])
    _line(live, 3, [(-76.9997, 38.899), (-76.9997, 38.901)])
    _line(live, 4, [(-77.0, 38.8995), (-77.0, 38.9005)], trail=True)
    (dot,) = junction_raters.in_box(box)["junctions"]
    assert (dot["lon"], dot["lat"]) == (-76.9997, 38.9)


@pytest.mark.django_db
def test_a_full_box_keeps_its_middle_and_says_it_was_cut(tmp_path, monkeypatch) -> None:
    """The map asks a box twice its view: where it holds more than BOX_LIMIT, the dots furthest
    from its middle (the padding) are left out, never an arbitrary set, and the answer says so."""
    from core import junction_raters

    call_command("load_junction_raters", *_files(tmp_path), "--confirm", stdout=io.StringIO())
    monkeypatch.setattr(junction_raters, "BOX_LIMIT", 1)
    # j1 at -77.0 and j2 at -77.01: the box's middle is -77.0098, by j2.
    view = junction_raters.in_box((-77.03, 38.89, -76.9896, 38.91), every=True)
    assert view["cut"] is True
    assert [j["lon"] for j in view["junctions"]] == [-77.01]
    # Its middle by j1: j1 kept.
    view = junction_raters.in_box((-77.012, 38.89, -76.988, 38.91), every=True)
    assert [j["lon"] for j in view["junctions"]] == [-77.0]
    monkeypatch.setattr(junction_raters, "BOX_LIMIT", 2)
    assert junction_raters.in_box((-77.03, 38.89, -76.9896, 38.91), every=True)["cut"] is False


@pytest.mark.django_db(transaction=True)
def test_a_box_cut_after_dropping_walks_says_it_may_hold_more(
    tmp_path, segment_schemas, monkeypatch
) -> None:
    """The box's junctions are read nearest its middle first, a few over BOX_LIMIT, and those no
    road meets dropped after (the PR #1648 review: counting every node's road arms in a full box
    took 700 ms): where that read was full, the answer says cut, even with fewer than BOX_LIMIT
    left, as junctions beyond it were never looked at; where it was not, it does not."""
    from core import junction_raters

    live, _ = segment_schemas
    call_command("load_junction_raters", *_files(tmp_path), "--confirm", stdout=io.StringIO())
    box = (-77.02, 38.89, -76.99, 38.91)
    _way(live, 1, -77.0, 38.9, is_trail_class=False, map_class="road")
    _way(live, 2, -77.01, 38.9, is_trail_class=True, map_class="road")
    monkeypatch.setattr(junction_raters, "BOX_LIMIT", 1)  # reads 2: both, j2 dropped
    view = junction_raters.in_box(box, every=True)
    assert ([j["lon"] for j in view["junctions"]], view["cut"]) == ([-77.0], True)
    monkeypatch.setattr(junction_raters, "BOX_LIMIT", 2)  # reads up to 3: all there is
    view = junction_raters.in_box(box, every=True)
    assert ([j["lon"] for j in view["junctions"]], view["cut"]) == ([-77.0], False)
    # Only walks in the box: nothing, and nothing cut.
    walks = (-77.015, 38.89, -77.005, 38.91)
    assert junction_raters.in_box(walks, every=True) == {"junctions": [], "cut": False}


@pytest.mark.django_db
def test_a_signaled_junction_shows_before_the_closest_zoom_whatever_its_level() -> None:
    """The owner, 2026-12-11, amending 2026-11-20's "Anything less than 3 only show at the very
    closest zoom level": "Rated 3+ plus signals, all-way stops". A signal at any of a junction's
    nodes shows it, every node kept for its dot's spot; a quiet stop sign waits for the closest
    zoom (unless stored as an all-way stop: tests/test_junction_all_way.py)."""
    from django.contrib.gis.geos import Point

    from core import junction_raters
    from core.models import JunctionRater

    def row(junction: str, node: int, lon: float, control: str, level: float) -> None:
        JunctionRater.objects.create(
            junction=junction, node=node, location=Point(lon, 38.9, srid=4326),
            control=control, cross_stress=level, cross_delay_s=10.0,
        )  # fmt: skip

    # A quiet junction whose signal is mapped on its second node only.
    row("j10", 10, -77.0, "none", 2.0)
    row("j10", 11, -76.9999, "signal", 2.0)
    row("j20", 20, -77.005, "stop", 2.0)
    row("j30", 30, -77.01, "none", 3.5)
    box = (-77.02, 38.89, -76.99, 38.91)
    found = junction_raters.in_box(box)["junctions"]
    # j10's dot at its smallest node (no road to count arms by), so both its nodes were read.
    assert sorted((j["lon"], j["level"], j["control"]) for j in found) == [
        (-77.01, 3.5, "none"),
        (-77.0, 2.0, "signal"),
    ]
    every = junction_raters.in_box(box, every=True)["junctions"]
    assert sorted(j["control"] for j in every) == ["none", "signal", "stop"]


class TestRedByTheHour:
    """`intersections.red_by_the_hour` (the 2026-12-10 route review, calm 2): a junction red
    only for rush hour's general x1.25 is told apart from one red by its own stress, so the
    planner's detour budget follows the stress. No cost or colour changes."""

    def test_a_rated_three_and_a_half_signal_is_red_only_for_rush_hour(self) -> None:
        # Deanwood to Stadium-Armory: a signalised left rated LTS 3.5, 2,800 ft.
        j = junction(control=Control.SIGNAL, rater=rater(cross=3.5))
        plain = m.assess(j)
        rush = m.assess(j, when=ridetime.WEEKDAY_RUSH)
        assert plain.severity == m.ORANGE and not m.red_by_the_hour(plain)
        assert rush.cost_ft == pytest.approx(3500.0) and rush.severity == m.RED
        assert m.red_by_the_hour(rush)

    def test_a_junction_red_at_any_hour_is_not(self) -> None:
        j = junction(control=Control.SIGNAL, rater=rater(cross=4.0))
        for when in (None, ridetime.WEEKDAY_RUSH, ridetime.WEEKEND):
            event = m.assess(j, when=when)
            assert event.severity == m.RED and not m.red_by_the_hour(event), when

    def test_the_owners_rush_hour_gap_wait_is_not(self) -> None:
        """2026-10-23, "essentially impassable": no signal against an LTS 4 road at rush hour
        is x2 and at least ten minutes' riding, whatever it costs off-peak."""
        gap = Junction(
            m=0.0, lon=-77.0, lat=38.9, movement=Movement.STRAIGHT, incoming=QUIET,
            outgoing=QUIET, crossed=(Road(4, speed_mph=30, lanes=1),), control=Control.STOP,
        )  # fmt: skip
        rush = m.assess(gap, when=ridetime.WEEKDAY_RUSH)
        assert rush.time_factor == m.UNSIGNALISED_RUSH_FACTOR and rush.severity == m.RED
        assert not m.red_by_the_hour(rush)

    def test_a_riders_rating_has_no_hour(self) -> None:
        event = m.assess(junction(rating=4), when=ridetime.WEEKDAY_RUSH)
        assert event.severity == m.RED and not m.red_by_the_hour(event)

    def test_a_merge_is_read_by_its_red_events_not_its_summed_cost(self) -> None:
        """The merged cost with no ride time can be red-level (2,800 ft and a share of its
        neighbour) though no event in it is red off-peak: the colour is the worst event's."""
        left = junction(control=Control.SIGNAL, rater=rater(cross=3.5))
        beside = junction(
            m=10.0, lon=-77.0001, control=Control.SIGNAL,
            crossed=(replace(BUSY, names=frozenset({"other rd"})),),
            rater=rater(cross=3.5, lon=-77.0001),
        )  # fmt: skip
        rush = [m.assess(j, when=ridetime.WEEKDAY_RUSH) for j in (left, beside)]
        (merged,) = m.merge_nearby(rush)
        assert merged.severity == m.RED and merged.untimed_ft >= m.RED_MIN_FT
        assert m.red_by_the_hour(merged)
        # Beside a junction red at any hour it is not.
        hard = m.assess(
            replace(beside, rater=rater(cross=4.0, lon=-77.0001)), when=ridetime.WEEKDAY_RUSH
        )
        (merged,) = m.merge_nearby([rush[0], hard])
        assert merged.severity == m.RED and not m.red_by_the_hour(merged)


def test_a_rating_two_levels_above_every_road_met_is_another_roads() -> None:
    """R5 panel 2026-12-11, Novice finding 1: Vienna to Tysons, a left from Howard Avenue
    (LTS 2) onto Watson Street (LTS 2) read the junction's rated left, 5.0, at a node of the
    junction where the busiest road met was that street itself; the turn was drawn red."""
    r = rater(cross=4.5, left=5.0, along=1.0)
    side = Road(2, names=frozenset({"watson st"}))
    left = junction(
        movement=Movement.LEFT,
        incoming=QUIET,
        outgoing=side,
        crossed=(side,),
        meets_top=True,
        met_level=2.0,
        rater=r,
    )
    assert m.rater_move(left) is None
    event = m.assess(left)
    assert event is None or event.rater_level is None
    assert event == m.assess(replace(left, rater=None))
    # One level above (the raters' "rate the harder") is still theirs.
    assert m.rater_move(replace(left, met_level=3.5)) == "left"
    # Straight across a road met at 2.5 under a crossing rated 4.5: not this crossing.
    across = junction(meets_top=True, met_level=2.5, rater=r)
    assert m.rater_move(across) is None
    assert m.rater_move(replace(across, met_level=4.0)) == "cross"
    # Not read: the rating stands, as before.
    assert m.rater_move(replace(left, met_level=None)) == "left"
