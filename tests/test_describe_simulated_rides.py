"""What riding many planned routes in simulation showed the description said wrong
(2026-12-25): a side the line does not turn to, a circle ridden straight across, a way to
"stay on" that changes its name, a stub's turn, and a road crossed with no name. Made-up
lines; pure, no router, no database."""

from __future__ import annotations

from dataclasses import replace

import pytest

from routemaker import describe as d
from routemaker.intersections import Control, Event, Movement


def way(name, *pieces, use="cycleway", tier="1", facility="path", oneway=None):
    """One way drawn as (metres, compass bearing) pieces."""
    names = (name,) if name else ()
    return [
        d.Atom(m, tier, facility, names, use, b, b, bearing=b, oneway=oneway) for m, b in pieces
    ]


def street(name, *pieces, **more):
    return way(name, *pieces, **{"use": "road", "facility": "none", **more})


def begins(atoms, **first):
    return [replace(atoms[0], **first), *atoms[1:]]


def crossing(m, name=None, flagged=False, control=Control.NONE):
    return Event(
        m=m,
        lon=-77.0,
        lat=38.9,
        kind="crossing",
        movement=Movement("straight"),
        control=control,
        cost_ft=1000.0,
        severity="orange" if flagged else None,
        reason="x",
        crossed_tier=3,
        flagged=flagged,
        road_names=frozenset({name} if name else ()),
    )


def moves(entries):
    return [
        (round(e["from_m"]), e["turn"]["movement"], e["street"]) for e in entries if e.get("turn")
    ]


class TestTheLinesOwnSide:
    def test_a_side_the_line_does_not_turn_to_is_corrected(self):
        # Between cycle barriers: the line goes left for 15 m, then right. The router's heading
        # there was read past the second corner, so both were said "right".
        trail = "Long Trail"
        legs = [
            [
                *way(trail, (400, 90)),
                *begins(way(trail, (15, 0)), fork="right", heading_in=155.0),
                *begins(way(trail, (400, 90)), fork="right"),
            ]
        ]
        assert moves(d.describe(legs)) == [(400, "left", trail), (415, "right", trail)]

    def test_a_turn_said_where_the_line_runs_straight_is_dropped(self):
        legs = [
            [*way("Long Trail", (400, 90)), *begins(way("Long Trail", (400, 92)), fork="right")]
        ]
        assert moves(d.describe(legs)) == []

    def test_a_new_street_there_is_carried_on_onto(self):
        a, b = street("Oak Street", (400, 90)), street("Elm Street", (400, 91))
        entries = d.describe([[*a, *begins(b, fork="left")]])
        assert moves(entries) == [(400, "straight", "Elm Street")]
        assert "Continue onto Elm Street" in entries[1]["text"]

    def test_a_forks_bear_to_the_other_side_of_a_slight_bend_is_kept(self):
        # The right-hand branch of a Y whose both branches lean left.
        a, b = way("Long Trail", (400, 90)), way("Creek Trail", (400, 62))
        assert moves(d.describe([[*a, *begins(b, fork="bear_right")]])) == [
            (400, "bear_right", "Creek Trail")
        ]

    def test_a_bear_drawn_as_a_full_turn_is_a_turn(self):
        # 58 degrees at the node, and the rest within a few metres.
        a = street("Oak Street", (400, 0))
        b = begins(street("Elm Street", (3, 58), (400, 78)), turn=58.0)
        assert moves(d.describe([[*a, *b]])) == [(400, "right", "Elm Street")]

    def test_the_other_corner_of_a_step_aside_is_said_too(self):
        trail = "Bay Path"
        legs = [
            [
                *way(trail, (400, 90), (13, 180)),
                *begins(way(trail, (400, 90)), fork="left", turn=-90.0),
            ]
        ]
        assert moves(d.describe(legs)) == [(400, "right", trail), (413, "left", trail)]


class TestSmallCircle:
    @staticmethod
    def ride(out=296, oneway=True):
        ring = street("", (4, 350), (4, 310), (4, 270), (4, 230), oneway=oneway)
        a, b = street("Floral Avenue", (600, 272)), street("Floral Avenue", (600, out))
        # The ring's other half at each node made both ends forks.
        ring, b = begins(ring, fork="left"), begins(b, fork="bear_right" if out else "right")
        return d.describe([[*a, *ring, *b]])

    def test_ridden_straight_across_nothing_is_said(self):
        assert moves(self.ride()) == []

    def test_turned_off_it_is_said(self):
        assert moves(self.ride(out=0))

    def test_a_two_way_jog_is_said(self):
        assert moves(self.ride(oneway=False))


class TestNames:
    def test_stay_on_only_where_the_name_said_is_the_same(self):
        a = street("US 29", (400, 118))
        b = street("", (900, 160))
        b = [replace(x, names=("US 29", "Long Bridge")) for x in b]
        [_, entry] = d.describe([[*a, *begins(b, fork="bear_right", turn=42.0)]])
        assert "stay" not in entry["turn"]
        assert "Bear right onto Long Bridge" in entry["text"]

    @pytest.mark.parametrize("use", ["cycleway", "road"])
    def test_a_stub_is_named_by_the_way_after_it(self, use):
        a = street("Tampa Avenue", (400, 90))
        stub = way("", (8, 0), use=use, facility="none")
        entries = d.describe(
            [[*a, *begins(stub, fork="left", turn=-90.0), *way("Bay Trail", (600, 0))]]
        )
        assert moves(entries) == [(400, "left", "Bay Trail")]

    def test_a_longer_one_keeps_its_own_turn(self):
        a = street("Tampa Avenue", (400, 90))
        entries = d.describe(
            [[*a, *begins(way("", (120, 0)), turn=-90.0), *way("Bay Trail", (600, 0))]]
        )
        assert moves(entries)[0] == (400, "left", "path")

    def test_a_state_bike_routes_number_gives_way_to_the_street(self):
        assert d.street_label(["MDBR 190", "River Road"]) == "River Road"
        assert d.street_label(["State Bike Route 190", "River Road"]) == "River Road"
        assert d.street_label(["Old Georgetown Road (MDBR 187)"]) == "Old Georgetown Road"
        # Alone it is all there is; other brackets are the name's own.
        assert d.street_label(["MDBR 190"]) == "MDBR 190"
        assert d.street_label(["Bay Trail (Extension)"]) == "Bay Trail (Extension)"


class TestTheRoadCrossed:
    @staticmethod
    def ride(events, crossed=None):
        walk = way("", (12, 0), use=d.CROSSING_USE)
        walk = [replace(walk[0], crossed=crossed)]
        return d.describe(
            [
                [
                    *way("Bay Trail", (400, 90)),
                    *begins(walk, fork="left", turn=-90.0),
                    *begins(way("Creek Trail", (400, 90)), fork="right", turn=90.0),
                ]
            ],
            events,
        )

    def test_the_plans_own_crossing_near_there_names_it_and_is_not_listed_again(self):
        entries = self.ride([crossing(428, "fourth street")])
        assert entries[1]["turn"]["cross"] == "Fourth Street"
        assert not any(e.get("crossings") for e in entries)

    def test_one_further_off_does_not(self):
        entries = self.ride([crossing(460, "fourth street")])
        assert entries[1]["turn"]["cross"] == "the road"
        assert entries[2]["crossings"] == [{"at_m": 460, "road": "Fourth Street"}]

    def test_the_crosswalks_own_road_comes_first(self):
        entries = self.ride([crossing(428, "fourth street")], crossed="M Street")
        assert entries[1]["turn"]["cross"] == "M Street"

    def test_a_busy_junction_said_with_the_crossing_is_not_said_again(self):
        entries = self.ride([crossing(419, "fourth street", True, Control.SIGNAL)])
        assert [e["kind"] for e in entries] == ["stretch"] * 3
        assert entries[1]["turn"]["cross"] == "Fourth Street"
        assert (entries[1]["turn"]["control"], entries[1]["severity"]) == ("signal", "orange")
