"""A path mapped for ATVs and off-road motorcycles, with no bicycle tag that opens it, is open
to the Mountain Bike ride type alone, with a warning, and closed on every other graph.

On the 2026-12-24 trial map these are 508 ways, 853 mi, nearly all in southern West Virginia,
almost certainly the Hatfield-McCoy trails, which list mountain biking among their uses. Riding
is legal, but the owner, 2026-12-24: "Bikes and off road vehicles don't mix that well", then
"So maybe we could include them with a warning". The reason is the shared use, the owner's
choice, never "access unclear" or "banned". `atv=yes` alone is not enough: a community's
golf-cart paths in Caroline County, Maryland, carry it and stay open.
"""

from __future__ import annotations

import pytest

from pipeline import restricted_areas as ra
from pipeline import trail_closures as tc
from pipeline.extract import Way
from pipeline.variants import Variant

HILLS = [(-81.95, 37.62), (-81.94, 37.62)]
# The tags 508 of the trial map's ATV ways carry.
HATFIELD_MCCOY = {
    "highway": "path",
    "atv": "yes",
    "motorcycle": "yes",
    "motor_vehicle": "no",
}


def judged(tags, osm_id=1, **kwargs):
    found = ra.atv_closures([(osm_id, tags, HILLS)], **kwargs)
    return found[0] if found else None


@pytest.mark.parametrize(
    "tags",
    [
        HATFIELD_MCCOY,
        {"highway": "path", "atv": "yes", "motorcycle": "yes"},
        {"highway": "path", "atv": "designated", "motorcycle": "designated"},
        {**HATFIELD_MCCOY, "name": "Trail 12", "surface": "dirt"},
        {**HATFIELD_MCCOY, "ohv": "yes"},
        # A foot permission says nothing of bicycles.
        {**HATFIELD_MCCOY, "foot": "yes"},
        # A bicycle value the tag rules do not close is judged like none.
        {**HATFIELD_MCCOY, "bicycle": "unknown"},
    ],
)
def test_an_atv_trail_closes(tags):
    m = judged(tags)
    assert m.closed and m.why == ra.WHY_ATV
    assert "off-road vehicles" in m.why and "Mountain Bike" in m.why
    assert "unclear" not in m.why and "banned" not in m.why


@pytest.mark.parametrize("bicycle", ["yes", "designated", "permissive"])
def test_a_bicycle_tag_keeps_it_open(bicycle):
    m = judged({**HATFIELD_MCCOY, "bicycle": bicycle})
    assert not m.closed and m.why == ra.WHY_TRACK_TAGGED_OPEN


def test_a_bicycle_route_or_an_override_keeps_it_open():
    assert judged(HATFIELD_MCCOY, bicycle_routes={1}).why == ra.WHY_ATV_ROUTE
    m = judged({**HATFIELD_MCCOY, "bicycle": "yes"}, reopened={1})
    assert not m.closed and m.why == ra.WHY_OVERRIDE


@pytest.mark.parametrize(
    "tags",
    [
        # Caroline County, MD: a community's golf-cart paths with atv=yes and no motorcycle.
        {"highway": "path", "atv": "yes", "golf_cart": "yes"},
        {"highway": "path", "atv": "yes"},
        {"highway": "path", "motorcycle": "yes"},
        {"highway": "path", "atv": "no", "motorcycle": "yes"},
        # A track, service road or street with ATV tags is the other rules'.
        {"highway": "track", "atv": "yes", "motorcycle": "yes"},
        {"highway": "track", "atv": "yes", "motorcycle": "yes", "bicycle": "designated"},
        {"highway": "service", "atv": "yes", "motorcycle": "yes"},
        {"highway": "residential", "atv": "yes", "motorcycle": "yes"},
        # Already closed by its own tags: the tag rules' to judge.
        {**HATFIELD_MCCOY, "bicycle": "no"},
        {**HATFIELD_MCCOY, "access": "private"},
    ],
)
def test_ways_the_rule_does_not_judge(tags):
    assert judged(tags) is None


def test_a_way_an_area_rule_judged_is_skipped():
    assert ra.atv_closures([(1, HATFIELD_MCCOY, HILLS)], skip={1}) == []


def test_the_atv_reason_comes_after_the_track_rule_and_opens_on_the_mountain_bike_graph_alone():
    assert tc.ORDER[:8] == (
        ra.MILITARY_NO_BICYCLE,
        ra.SECURED_NO_BICYCLE,
        ra.WORKS_NO_BICYCLE,
        ra.GOLF_NO_BICYCLE,
        ra.NPS_NO_BICYCLE,
        ra.WILDERNESS_NO_BICYCLE,
        ra.TRACK_NO_BICYCLE,
        ra.ATV_NO_BICYCLE,
    )
    assert ra.ATV_NO_BICYCLE not in tc.OFFROAD_KEEPS
    assert ra.ATV_NO_BICYCLE not in tc.SHORT_LINK_REOPENS
    ways = [
        Way(osm_id=i, tags=HATFIELD_MCCOY, node_ids=[1, 2], coordinates=HILLS) for i in (1, 2, 3)
    ]
    nobike = tc.closures(ways, {}, [], nps={1}, atv={1, 2})
    assert nobike.reasons[1] == ra.NPS_NO_BICYCLE
    assert nobike.reasons[2] == ra.ATV_NO_BICYCLE
    assert 3 not in nobike.reasons
    for variant in Variant:
        want = None if variant is Variant.MTB else ra.ATV_NO_BICYCLE
        assert tc.graph_reason(variant, nobike.reasons[2], 2, set(), set()) == want
    # Closed when wet is still closed on the Mountain Bike graph.
    assert tc.graph_reason(Variant.MTB, ra.ATV_NO_BICYCLE, 2, set(), {2}) == tc.WET
    # A Mountain Bike trail: drawn on the trail layer, no difficulty level (the trails'
    # colors rate them for ATVs, not bikes).
    assert nobike.mtb_only() == {2}
    assert tc.mtb_level(ra.ATV_NO_BICYCLE, {**HATFIELD_MCCOY, "mtb:scale": "2"}) is None


def test_the_map_panel_words_the_reason():
    from core import segment_info
    from routemaker import facility

    assert facility.bike_access_reason(HATFIELD_MCCOY, no_bicycle="atv") == "atv"
    is_open, words = segment_info.ACCESS_WORDS["atv"]
    assert not is_open and "shared with ATVs and dirt bikes" in words
    assert "Mountain Bike" in words and "ATV trails on" in words
    assert "permit may be required" in words
    assert "unclear" not in words and "banned" not in words
    assert segment_info.ACCESS_SHORT["atv"] == "shared with ATVs and dirt bikes"
    # The panel's Route through this trail: the Mountain Bike ride type alone, with its ATV
    # trails switch on, at no level of its own.
    row = {"bike_access_reason": "atv", "mtb_only": True, "map_class": "road"}
    assert segment_info.trail_routing(row)["trail_open"] == "atv"


def test_a_route_on_one_is_warned():
    from core import route_hazards
    from pipeline import hazard_layer
    from routemaker import hazards

    assert hazard_layer.piece_hazard(HATFIELD_MCCOY, False, (), HILLS, atv=True) == "atv"
    assert hazard_layer.piece_hazard(HATFIELD_MCCOY, False, (), HILLS) is None
    # Never priced: the warning is the whole of it.
    way = Way(osm_id=1, tags=HATFIELD_MCCOY, node_ids=[1, 2], coordinates=HILLS)
    assert not hazard_layer.way_has_hazard(way, False, ())
    assert hazards.words("atv") == (
        "Shared with ATVs and dirt bikes: a trail permit may be required"
    )
    entry = {"from_m": 1609, "to_m": 4828, "kinds": ["atv"], "road": "Trail 12"}
    assert route_hazards.line(entry) == (
        "Shared with ATVs and dirt bikes on Trail 12, 1.0 to 3.0 mi (1.6 to 4.8 km):"
        " a trail permit may be required."
    )
    both = {**entry, "kinds": ["cobbles", "rails"]}
    assert route_hazards.line(both).startswith("Cobblestones and rails in the road on Trail 12")


def test_a_closed_atv_trail_is_not_listed_twice_in_review():
    from routemaker import bike_bans

    assert bike_bans.reason(HATFIELD_MCCOY, "atv", False) is None


def test_the_report_lists_the_trail():
    found = ra.atv_closures(
        [
            (7, {**HATFIELD_MCCOY, "name": "Trail 12"}, HILLS),
            (8, {**HATFIELD_MCCOY, "bicycle": "yes"}, HILLS),
        ]
    )
    csv = ra.military_report_csv(found, "place")
    assert csv.splitlines()[0].startswith("way_id,place,")
    assert "Trail 12" in csv and ",closed," in csv and ",open," in csv
    assert "atv=yes motorcycle=yes" in csv


def test_atv_values_read_case_and_lists():
    from pipeline.restricted_areas import atv_trail

    assert atv_trail({"highway": "path", "atv": "Yes;designated", "motorcycle": "designated"})


def test_atv_path_open_to_the_public_stays_open():
    from pipeline.restricted_areas import CLOSED, atv_closures

    ways = [
        (
            1,
            {"highway": "path", "atv": "yes", "motorcycle": "yes", "access": "permissive"},
            [(-81.0, 37.5), (-81.0, 37.51)],
        )
    ]
    assert all(w.status != CLOSED for w in atv_closures(ways))


# --- The rider's "ATV trails" switch (the owner, 2026-12-24: "Have a switch, by default off to
# add atv trails too") --------------------------------------------------------------------------


def test_the_mountain_bike_graph_alone_marks_them_for_the_switch():
    for variant in Variant:
        on_graph = tc.graph_reason(variant, ra.ATV_NO_BICYCLE, 2, set(), set())
        assert tc.atv_switched(variant, ra.ATV_NO_BICYCLE, on_graph) is (variant is Variant.MTB)
    # Closed when wet is closed whatever the switch says; another reason is no ATV trail.
    assert not tc.atv_switched(Variant.MTB, ra.ATV_NO_BICYCLE, tc.WET)
    assert not tc.atv_switched(Variant.MTB, "mtb", None)
    assert not tc.atv_switched(Variant.MTB, None, None)


def _sent(monkeypatch, variant, endpoint, payload):
    from core import router_memo, routing

    sent = []

    def transport(url, asked, timeout):
        sent.append(asked)
        return {"trip": {"legs": []}}

    monkeypatch.setattr(routing, "_transport", transport)
    monkeypatch.setattr(router_memo, "get", lambda key: None)
    routing._call(variant, endpoint, payload, routing.Deadline(routing.clock() + 30, 30))
    return sent[0]


ASKED = {
    "locations": [{"lon": -81.95, "lat": 37.62}, {"lon": -81.94, "lat": 37.62}],
    "costing": "bicycle",
    "costing_options": {"bicycle": {"bicycle_type": "Mountain", "use_roads": 0.2}},
}


def test_off_every_path_search_on_the_mountain_bike_graph_keeps_off_them(monkeypatch):
    from core import routing

    for endpoint in sorted(routing.ATV_SEARCHES):
        sent = _sent(monkeypatch, "mtb", endpoint, ASKED)
        bicycle = sent["costing_options"]["bicycle"]
        assert bicycle == {"bicycle_type": "Mountain", "use_roads": 0.2, "exclude_tolls": True}
    # The caller's request is not changed in place.
    assert "exclude_tolls" not in ASKED["costing_options"]["bicycle"]
    # Another costing (a walk) is held to it too.
    walk = _sent(monkeypatch, "mtb", "route", {**ASKED, "costing": "pedestrian"})
    assert walk["costing_options"]["pedestrian"] == {"exclude_tolls": True}


def test_off_no_point_is_snapped_onto_one(monkeypatch):
    """Valhalla 3.9.1 checks `exclude_tolls` only on a move onto a toll edge from a toll-free
    one, so a point snapped onto an ATV trail could follow it: every point of a path search is
    kept off them (`search_filter.exclude_toll`), with any filter it already has."""
    from core import routing

    asked = {
        **ASKED,
        "locations": [
            {"lon": -81.95, "lat": 37.62, "search_filter": {"exclude_tunnel": True}},
            {"lon": -81.94, "lat": 37.62},
        ],
    }
    sent = _sent(monkeypatch, "mtb", "route", asked)
    assert [p["search_filter"] for p in sent["locations"]] == [
        {"exclude_tunnel": True, "exclude_toll": True},
        {"exclude_toll": True},
    ]
    assert asked["locations"][0]["search_filter"] == {"exclude_tunnel": True}
    assert "search_filter" not in asked["locations"][1]
    matrix = {
        "sources": [{"lon": -81.95, "lat": 37.62}],
        "targets": [{"lon": -81.94, "lat": 37.62}],
        "costing": "bicycle",
    }
    sent = _sent(monkeypatch, "mtb", "sources_to_targets", matrix)
    for key in ("sources", "targets"):
        assert sent[key] == [{**matrix[key][0], "search_filter": {"exclude_toll": True}}]
    with routing.atv_trails(True):
        assert "search_filter" not in _sent(monkeypatch, "mtb", "route", ASKED)["locations"][0]
    assert "search_filter" not in _sent(monkeypatch, "standard", "route", ASKED)["locations"][0]


def test_on_or_elsewhere_the_call_is_sent_as_asked(monkeypatch):
    from core import routing

    with routing.atv_trails(True):
        assert _sent(monkeypatch, "mtb", "route", ASKED) == ASKED
    # Every other graph closes them outright; a trace follows the line it is given.
    assert _sent(monkeypatch, "offroad", "route", ASKED) == ASKED
    assert _sent(monkeypatch, "standard", "route", ASKED) == ASKED
    assert _sent(monkeypatch, "mtb", "trace_attributes", ASKED) == ASKED
    # And off again once the plan is done.
    assert _sent(monkeypatch, "mtb", "route", ASKED) != ASKED


def test_the_switch_is_mountain_bike_s_alone_and_off_by_default(monkeypatch):
    from core import api, routing

    def body(**kw):
        return api.RouteIn(points=[[-77.03, 38.90], [-77.02, 38.91]], **kw)

    assert body(preset="mountain-bike").atv_trails is False
    assert api._atv_open(body(preset="mountain-bike", atv_trails=True))
    assert not api._atv_open(body(preset="mountain-bike"))
    assert not api._atv_open(body(preset="gravel", atv_trails=True))
    seen = []
    monkeypatch.setattr(
        api, "_planned_here", lambda *a, **k: seen.append(routing._atv_trails.get()) or {}
    )
    api._planned(body(preset="mountain-bike", atv_trails=True), None, None, False, False)
    api._planned(body(preset="gravel", atv_trails=True), None, None, False, False)
    api._planned(body(preset="mountain-bike"), None, None, False, False)
    assert seen == [True, False, False]
    assert routing._atv_trails.get() is False
    assert "atv_trails" in api.DialsOut.model_fields
