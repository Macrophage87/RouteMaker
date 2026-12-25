"""The route description (`routemaker.describe`, OWNER-DECISIONS 220): stretches
merged from the traced pieces, the wording of each, the turns and junctions, the
via-point split, and the totals. Pure: no router, no database."""

from __future__ import annotations

from dataclasses import replace

import pytest

from routemaker import describe as d
from routemaker import geo
from routemaker.intersections import Control, Event, Movement
from routemaker.unnamed import UnnamedName

FT = 0.3048


def road(name, tier, metres, h_in=0.0, h_out=0.0, facility="none", use="road", names=None):
    """A stretch of one street, cut into pieces about 60 m long, as the trace's
    vertices cut it. `names` overrides `name` (a street with two names)."""
    count = max(1, round(metres / 60))
    listed = tuple(names) if names is not None else ((name,) if name else ())
    return [
        d.Atom(
            metres / count,
            str(tier),
            facility,
            listed,
            use,
            h_in,
            h_out,
        )
        for _ in range(count)
    ]


def event(
    m,
    movement="left",
    control=Control.SIGNAL,
    severity="orange",
    kind="left_onto",
    flagged=True,
    names=("wisconsin avenue",),
    tier=3,
):
    return Event(
        m=m,
        lon=-77.0,
        lat=38.9,
        kind=kind,
        movement=Movement(movement),
        control=control,
        cost_ft=1000.0,
        severity=severity,
        reason="x",
        crossed_tier=tier,
        flagged=flagged,
        road_names=frozenset(names),
    )


def flat(*parts):
    return [atom for part in parts for atom in part]


def texts(entries):
    return [e["text"] for e in entries]


# A realistic trip: a trail, a busy avenue, a quiet street, and a bike lane.
def bethesda():
    return flat(
        road("Capital Crescent Trail", 1, 1931, 90, 90, facility="path", use="cycleway"),
        # Left (90 -> 0 is anticlockwise) onto Bethesda Avenue, LTS 3.
        road("Bethesda Avenue", 3, 480, 0, 0),
        # Right onto a quiet street.
        road("Willow Lane", 1, 800, 90, 90),
        road("Woodmont Avenue", 2, 600, 90, 90, facility="lane"),
    )


class TestMerge:
    def test_one_street_one_tier_is_one_stretch(self):
        entries = d.describe([road("Capital Crescent Trail", 1, 1931, facility="path")])
        assert len(entries) == 1
        assert entries[0]["text"] == (
            "0.0 to 1.2 mi (0.0 to 1.9 km): Capital Crescent Trail, traffic-free path."
        )
        assert entries[0]["from_m"] == 0 and entries[0]["to_m"] == 1931

    def test_the_example_trip(self):
        entries = d.describe([bethesda()])
        assert texts(entries) == [
            "0.0 to 1.2 mi (0.0 to 1.9 km): Capital Crescent Trail, traffic-free path.",
            "1.2 to 1.5 mi (1.9 to 2.4 km): Left onto Bethesda Avenue, busy road (LTS 3).",
            "1.5 to 2.0 mi (2.4 to 3.2 km): Right onto Willow Lane, low stress (LTS 1).",
            "2.0 to 2.4 mi (3.2 to 3.8 km): Continue onto Woodmont Avenue, "
            "fairly low stress (LTS 2), painted bike lane.",
        ]

    def test_a_new_tier_on_the_same_street_is_a_new_stretch_without_a_turn(self):
        entries = d.describe(
            [flat(road("Old Georgetown Road", 2, 700), road("Old Georgetown Road", 4, 500))]
        )
        assert texts(entries) == [
            "0.0 to 0.4 mi (0.0 to 0.7 km): Old Georgetown Road, fairly low stress (LTS 2).",
            "0.4 to 0.7 mi (0.7 to 1.2 km): Continue on Old Georgetown Road, "
            "heavy traffic (LTS 4).",
        ]
        assert entries[1]["turn"] is None

    def test_a_new_facility_is_a_new_stretch(self):
        entries = d.describe(
            [
                flat(
                    road("Main St", 2, 700, facility="none"),
                    road("Main St", 2, 700, facility="lane"),
                )
            ]
        )
        # A known "none" is sent as such since round-2 D28 (was None, the same as unknown).
        assert [e["facility"] for e in entries] == ["none", "lane"]

    def test_no_facility_and_not_known_are_two_values(self):
        # Round-2 audit D28 (owner-approved 2026-10-27): Ride's "Bike lane ends" fires only
        # where the map says "none"; a way no segment matched stays None.
        entries = d.describe(
            [
                flat(
                    road("Main St", 2, 700, facility="lane"),
                    road("Main St", 2, 700, facility="unknown"),
                    road("Main St", 2, 700, facility="none"),
                )
            ]
        )
        assert [e["facility"] for e in entries] == ["lane", None, "none"]
        assert [d.entry_facility(f) for f in ("path", "protected", "lane", "none", "unknown")] == [
            "path",
            "protected",
            "lane",
            "none",
            None,
        ]
        # An overview stretch that merges different facilities claims none of them.
        merged, _then = d._group_run(
            [d._run_of(road("Main St", 2, 700, facility=f)[0], 0) for f in ("lane", "none")],
            [0, 1],
        )
        assert d.entry_facility(merged.facility) is None

    def test_a_street_with_two_names_is_one_street(self):
        entries = d.describe(
            [
                flat(
                    road(None, 3, 500, names=("Rockville Pike", "MD 355")),
                    road(None, 3, 500, names=("MD 355",)),
                )
            ]
        )
        assert len(entries) == 1
        assert entries[0]["street"] == "Rockville Pike"

    def test_a_ref_only_piece_between_two_named_ones_still_joins(self):
        entries = d.describe(
            [
                flat(
                    road(None, 3, 500, names=("Rockville Pike", "MD 355")),
                    road(None, 3, 200, names=("MD 355",)),
                    road(None, 3, 500, names=("MD 355", "Rockville Pike")),
                )
            ]
        )
        assert len(entries) == 1
        assert entries[0]["street"] == "Rockville Pike"

    def test_two_streets_sharing_only_a_route_number_are_two_streets(self):
        # US 29 turns off Georgia Avenue onto Colesville Road in Silver Spring: a turn
        # onto another street, not "Right to stay on Colesville Road".
        def us29(turn, choice):
            colesville = road(None, 3, 800, turn, turn, names=("US 29", "Colesville Road"))
            colesville[0] = replace(colesville[0], turn=float(turn), choice=choice)
            georgia = road(None, 3, 800, 0, 0, names=("US 29", "Georgia Avenue"))
            return d.describe([flat(georgia, colesville)])

        for choice in (False, True):
            entries = us29(90, choice)
            assert [e["street"] for e in entries] == ["Georgia Avenue", "Colesville Road"]
            assert "stay" not in entries[1]["turn"]
            assert entries[1]["text"].split(": ")[1].startswith("Right onto Colesville Road,")
        # A shallow bend keeps the name change.
        entries = us29(30, False)
        assert [e["street"] for e in entries] == ["Georgia Avenue", "Colesville Road"]
        assert entries[1]["text"].split(": ")[1].startswith("Bear right onto Colesville Road,")

    def test_a_route_number_is_not_preferred_to_a_name(self):
        assert d.street_label(("MD 355", "Rockville Pike")) == "Rockville Pike"
        assert d.street_label(("MD 355",)) == "MD 355"
        assert d.street_label(()) is None
        assert d.street_label(("US 1 Bus", "Washington Street")) == "Washington Street"
        assert d.street_label(("Route 7", "Leesburg Pike")) == "Leesburg Pike"
        assert d.street_label(("md 355", "rockville pike")) == "rockville pike"

    def test_a_mid_route_name_change_at_the_same_tier_is_a_turn_entry(self):
        entries = d.describe([flat(road("A St", 1, 500), road("B St", 1, 500, 0, 0))])
        assert len(entries) == 2 and entries[1]["turn"]["onto"] == "B St"


class TestTiny:
    def test_a_short_quiet_stretch_is_folded_into_the_longer_neighbour(self):
        entries = d.describe(
            [flat(road("A St", 1, 800), road("Alley", 1, 60), road("B St", 1, 400))]
        )
        # 60 m (197 ft) joins A St, the longer one.
        assert [e["street"] for e in entries] == ["A St", "B St"]
        assert entries[0]["to_m"] == 860

    def test_it_is_not_folded_when_it_is_300_ft_or_more(self):
        entries = d.describe(
            [flat(road("A St", 1, 800), road("Alley", 1, 92), road("B St", 1, 400))]
        )
        assert [e["street"] for e in entries] == ["A St", "Alley", "B St"]

    def test_a_short_lts3_stretch_goes_into_a_more_stressful_neighbour_only(self):
        # Into LTS 4, the worse side: it is not understated.
        entries = d.describe(
            [flat(road("A", 2, 800), road("Busy", 3, 30), road("Hwy", 4, 400), road("B", 2, 300))]
        )
        assert [(e["street"], e["tier"]) for e in entries] == [("A", 2), ("Hwy", 4), ("B", 2)]
        # Between two LTS 2 stretches it stays.
        entries = d.describe([flat(road("A", 2, 800), road("Busy", 3, 30), road("B", 2, 400))])
        assert [e["tier"] for e in entries] == [2, 3, 2]

    def test_a_short_stretch_prefers_the_neighbour_on_its_own_street(self):
        entries = d.describe(
            [flat(road("A St", 1, 900), road("B St", 2, 40, 90, 90), road("B St", 3, 300, 90, 90))]
        )
        # The 40 m LTS 2 stretch is B St's: it joins the B St stretch, not the longer A St.
        assert [e["street"] for e in entries] == ["A St", "B St"]
        assert entries[1]["from_m"] == 900

    def test_a_short_lts3_stretch_is_never_hidden(self):
        entries = d.describe(
            [flat(road("A St", 1, 800), road("Busy Rd", 3, 20), road("B St", 1, 400))]
        )
        assert "Busy Rd" in [e["street"] for e in entries]

    def test_a_short_avoid_stretch_is_never_hidden(self):
        entries = d.describe([flat(road("A St", 1, 800), road("Ramp", 5, 15), road("B", 1, 400))])
        assert any(e["tier"] == 5 for e in entries)

    def test_a_short_lts4_stretch_is_never_hidden(self):
        entries = d.describe([flat(road("A", 2, 800), road("Hwy", 4, 30), road("B", 2, 400))])
        assert any(e["tier"] == 4 for e in entries)

    def test_a_tiny_stretch_at_the_start_goes_to_the_next(self):
        entries = d.describe([flat(road("Drive", 1, 50), road("A St", 1, 700))])
        assert [e["street"] for e in entries] == ["A St"]
        assert entries[0]["from_m"] == 0 and entries[0]["to_m"] == 750

    def test_a_tiny_stretch_at_the_end_goes_to_the_previous(self):
        entries = d.describe([flat(road("A St", 1, 700), road("Drive", 1, 50))])
        assert [e["street"] for e in entries] == ["A St"]

    def test_folding_can_rejoin_the_neighbours(self):
        entries = d.describe(
            [flat(road("A St", 1, 400), road("Alley", 2, 40), road("A St", 1, 400))]
        )
        assert len(entries) == 1 and entries[0]["to_m"] == 840

    def test_folding_another_street_in_does_not_make_the_neighbours_one_street(self):
        # A 190 ft stretch of Water St folds into K St (the only neighbour as
        # stressful); K St is still a street to turn onto, from the earlier Water St.
        legs = [
            flat(
                road("Water St", 2, 600, 0, 0),
                road("Water St", 3, 50, 0, 0),
                road("K St", 4, 500, 90, 90),
            )
        ]
        entries = d.describe(legs)
        assert [e["street"] for e in entries] == ["Water St", "K St"]
        assert entries[1]["turn"]["onto"] == "K St"
        assert entries[1]["text"].split(": ")[1].startswith("Right onto K St,")
        assert entries[1]["from_m"] == 600

    def test_folding_back_into_another_street_does_not_take_its_names_either(self):
        # X's short LTS 3 stretch may only go back into the LTS 4 street before it (the
        # next X stretch is calmer); the X that follows is still a street to turn onto.
        legs = [
            flat(
                road("A", 4, 800, 0, 0),
                road("X", 3, 40, 90, 90),
                road("X", 1, 500, 90, 90),
            )
        ]
        entries = d.describe(legs)
        assert [(e["street"], e["tier"]) for e in entries] == [("A", 4), ("X", 1)]
        assert entries[1]["turn"]["movement"] == "right"

    def test_a_tie_between_neighbours_goes_to_the_earlier(self):
        entries = d.describe([flat(road("A", 1, 500), road("Mid", 1, 40), road("B", 1, 500))])
        assert [e["street"] for e in entries] == ["A", "B"]
        assert entries[0]["to_m"] == 540

    def test_a_folded_stretch_of_the_same_street_carries_the_heading_it_was_entered_on(self):
        # B's short LTS 1 start (heading 90) folds into B's longer LTS 2 stretch (heading
        # 180): A -> B is entered on 90, a right turn, not on 180 (which would read as a left).
        legs = [
            flat(
                road("A", 1, 800, 0, 0),
                road("B", 1, 40, 90, 90),
                road("B", 2, 900, 180, 180),
            )
        ]
        entries = d.describe(legs)
        assert [e["street"] for e in entries] == ["A", "B"]
        assert entries[1]["turn"]["movement"] == "right"

    def test_a_third_street_folded_in_leaves_the_turn_to_be_read_across_it(self):
        legs = [
            flat(road("A", 1, 800, 0, 0), road("Tiny", 1, 40, 90, 90), road("B", 1, 900, 90, 90))
        ]
        entries = d.describe(legs)
        assert [e["street"] for e in entries] == ["A", "B"]
        assert entries[1]["turn"]["movement"] == "right"

    def test_a_lone_short_stretch_is_kept(self):
        assert len(d.describe([road("A St", 1, 40)])) == 1

    def test_folding_does_not_cross_a_via_point(self):
        entries = d.describe([road("A St", 1, 700), road("Alley", 1, 40)])
        assert [e["kind"] for e in entries] == ["stretch", "via", "stretch"]

    def test_the_turn_after_a_folded_stretch_is_read_from_the_stretches_that_remain(self):
        entries = d.describe(
            [
                flat(
                    road("A St", 1, 800, 0, 0),
                    road("Tiny", 1, 40, 90, 90),
                    road("B St", 1, 800, 90, 90),
                )
            ]
        )
        # Tiny folds into A St (longer); B St is entered from A St's end heading 90.
        assert entries[1]["turn"]["movement"] in ("straight", "right")


class TestTurns:
    def test_left_right_and_straight(self):
        legs = [
            flat(
                road("A", 1, 500, 0, 0),
                road("B", 1, 500, 270, 270),
                road("C", 1, 500, 0, 0),
                road("D", 1, 500, 5, 5),
            )
        ]
        entries = d.describe(legs)
        assert [e["turn"]["movement"] for e in entries[1:]] == ["left", "right", "straight"]
        assert entries[1]["text"].split(": ")[1].startswith("Left onto B,")
        assert entries[2]["text"].split(": ")[1].startswith("Right onto C,")
        assert entries[3]["text"].split(": ")[1].startswith("Continue onto D,")

    def test_a_signal_is_said_where_the_model_read_one(self):
        legs = [flat(road("A", 1, 500, 0, 0), road("B", 1, 500, 270, 270))]
        entries = d.describe(
            legs, [event(500, "left", Control.SIGNAL, severity=None, flagged=False)]
        )
        assert entries[1]["text"] == (
            "0.3 to 0.6 mi (0.5 to 1.0 km): Left onto B at a signal, low stress (LTS 1)."
        )

    def test_nothing_is_said_of_a_junction_the_model_did_not_read(self):
        legs = [flat(road("A", 1, 500, 0, 0), road("B", 1, 500, 270, 270))]
        assert "signal" not in d.describe(legs)[1]["text"]

    def test_a_flagged_turn_carries_its_severity_words(self):
        legs = [flat(road("A", 3, 500, 0, 0), road("B", 3, 500, 270, 270))]
        text = d.describe(legs, [event(500, "left", Control.SIGNAL, "orange")])[1]["text"]
        assert text == (
            "0.3 to 0.6 mi (0.5 to 1.0 km): Left onto B at a signal "
            "(Higher stress junction), busy road (LTS 3)."
        )
        text = d.describe(legs, [event(500, "left", Control.NONE, "red")])[1]["text"]
        assert "no signal mapped (Very high stress junction)" in text

    @pytest.mark.parametrize(
        ("control", "words"),
        [
            (Control.STOP, " at a stop sign"),
            (Control.ALL_STOP, " at an all-way stop"),
            (Control.CROSS_STOP, " where cross traffic stops"),
        ],
    )
    def test_controls(self, control, words):
        legs = [flat(road("A", 3, 500, 0, 0), road("B", 3, 500, 270, 270))]
        text = d.describe(legs, [event(500, "left", control, "orange")])[1]["text"]
        assert f"Left onto B{words} (Higher" in text

    def test_an_event_near_the_turn_is_its_junction(self):
        legs = [flat(road("A", 3, 500, 0, 0), road("B", 3, 500, 270, 270))]
        entries = d.describe(legs, [event(520, "left", Control.SIGNAL, "orange")])
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]
        assert "at a signal (Higher stress junction)" in entries[1]["text"]
        assert entries[1]["severity"] == "orange"
        assert (
            entries[1]["turn"]["control"] == "signal" and entries[1]["turn"]["severity"] == "orange"
        )

    def test_an_unread_flagless_junction_with_nothing_mapped_says_nothing(self):
        legs = [flat(road("A", 1, 500, 0, 0), road("B", 1, 500, 270, 270))]
        quiet = event(500, "left", Control.NONE, severity=None, flagged=False)
        entries = d.describe(legs, [quiet])
        assert entries[1]["text"].endswith("Left onto B, low stress (LTS 1).")
        assert entries[1]["severity"] is None

    def test_a_flagged_turns_event_is_not_listed_again(self):
        legs = [flat(road("A", 3, 500, 0, 0), road("B", 3, 500, 270, 270))]
        entries = d.describe(legs, [event(500, "left", Control.SIGNAL, "red")])
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]

    def test_an_event_far_from_the_turn_is_not_its_junction(self):
        legs = [flat(road("A", 3, 500, 0, 0), road("B", 3, 500, 270, 270))]
        entries = d.describe(legs, [event(560, "left", Control.SIGNAL, "red")])
        assert "signal" not in entries[1]["text"]
        # ... and a flagged one is listed as a junction of its own.
        assert [e["kind"] for e in entries] == ["stretch", "stretch", "junction"]

    def test_the_turn_is_read_from_the_edge_ends_not_its_start(self):
        # A curving edge arrives heading 0 having begun at 270, and leaves on 90: a right.
        before = [d.Atom(500, "1", "none", ("A",), "road", 270.0, 0.0)]
        after = [d.Atom(500, "1", "none", ("B",), "road", 90.0, 90.0)]
        assert d.describe([before + after])[1]["turn"]["movement"] == "right"

    def test_missing_headings_still_name_the_street(self):
        a = [d.Atom(500, "1", "none", ("A",)), d.Atom(500, "1", "none", ("B",))]
        entries = d.describe([a])
        assert entries[1]["text"].endswith("Continue onto B, low stress (LTS 1).")

    def test_missing_headings_take_the_events_movement(self):
        a = [d.Atom(500, "3", "none", ("A",)), d.Atom(500, "3", "none", ("B",))]
        entries = d.describe([a], [event(500, "right", Control.SIGNAL, "orange")])
        assert "Right onto B at a signal" in entries[1]["text"]


class TestBearsAndJogs:
    """The owner, on Q Street NW in Shaw: "complex turns which
    aren't announced". A change of street 20 to 60 degrees off straight is a bear; a
    jog (a short named street entered and left by turns) is never folded away, but a
    divided road, an offset crossing, a sidewalk cut, a slip lane and a circle are."""

    @staticmethod
    def q_onto(heading, metres=1300):
        return d.describe(
            [
                flat(
                    road("Q Street Northwest", 2, 900, 90, 90),
                    road("Rhode Island Avenue Northwest", 2, metres, heading, heading),
                )
            ]
        )

    def test_a_lenfant_diagonal_off_q_street_is_a_bear(self):
        # East on Q St, then 22 or 45 degrees right onto a diagonal: a bear.
        for heading in (112, 135):
            entries = self.q_onto(heading)
            assert entries[1]["turn"]["movement"] == "bear_right", heading
            assert (
                entries[1]["text"]
                .split(": ")[1]
                .startswith("Bear right onto Rhode Island Avenue Northwest,")
            )

    def test_past_the_bear_band_is_a_turn_and_under_it_straight_on(self):
        assert self.q_onto(155)[1]["turn"]["movement"] == "right"
        assert self.q_onto(105)[1]["turn"]["movement"] == "straight"

    def test_a_fork_left_is_a_bear(self):
        legs = [flat(road("Main St", 1, 600, 0, 0), road("Fork Rd", 1, 600, 328, 328))]
        entries = d.describe(legs)
        assert entries[1]["turn"]["movement"] == "bear_left"
        assert "Bear left onto Fork Rd," in entries[1]["text"]

    def test_a_curving_road_that_keeps_its_name_is_no_turn(self):
        legs = [
            flat(
                road("Beach Dr", 1, 400, 0, 0),
                road("Beach Dr", 1, 400, 32, 32),
                road("Beach Dr", 1, 400, 70, 70),
            )
        ]
        entries = d.describe(legs)
        assert len(entries) == 1 and entries[0]["turn"] is None

    def test_a_jog_under_300_ft_is_kept_with_both_its_turns(self):
        # East on Q St, right onto 6th St (100 ft south), then bear left onto a
        # south-east diagonal: two turns, not one folded across them.
        legs = [
            flat(
                road("Q Street Northwest", 2, 900, 90, 90),
                road("6th Street Northwest", 2, 30, 180, 180),
                road("Rhode Island Avenue Northwest", 2, 1300, 145, 145),
            )
        ]
        entries = d.describe(legs)
        assert [e["street"] for e in entries] == [
            "Q Street Northwest",
            "6th Street Northwest",
            "Rhode Island Avenue Northwest",
        ]
        assert [e["turn"]["movement"] for e in entries[1:]] == ["right", "bear_left"]
        assert entries[1]["text"].split(": ")[1].startswith("Right onto 6th Street Northwest,")

    @staticmethod
    def across(middle):
        """Q St, a short middle, Q St again: what is said of it."""
        entries = d.describe(
            [
                flat(
                    road("Q Street Northwest", 2, 400, 90, 90),
                    middle,
                    road("Q Street Northwest", 2, 400, 90, 90),
                )
            ]
        )
        return [(e["street"], (e["turn"] or {}).get("movement")) for e in entries]

    def test_a_divided_road_crossed_is_no_jog(self):
        # 8 m of the avenue's far carriageway between the two halves of Q St.
        middle = road("Rhode Island Avenue Northwest", 2, 8, 180, 180)
        assert self.across(middle) == [("Q Street Northwest", None)]

    def test_a_median_piece_of_a_cross_street_is_no_jog(self):
        middle = road("New Jersey Avenue Northwest", 2, 3, 125, 125)
        assert self.across(middle) == [("Q Street Northwest", None)]

    def test_a_sidewalk_cut_through_is_no_jog(self):
        middle = road("", 1, 20, 180, 180, facility="path", use="footway")
        assert self.across(middle) == [("Q Street Northwest", None)]

    def test_an_offset_crossing_back_onto_the_same_street_is_no_jog(self):
        # 40 m south on 7th St, then on east on Q St: the turns cancel.
        middle = road("7th Street Northwest", 2, 40, 170, 170)
        assert self.across(middle) == [("Q Street Northwest", None)]

    def test_an_unnamed_slip_lane_is_no_jog(self):
        legs = [
            flat(
                road("Q Street Northwest", 2, 400, 90, 90),
                road("", 2, 40, 130, 150),
                road("14th Street Northwest", 2, 400, 180, 180),
            )
        ]
        entries = d.describe(legs)
        assert [(e["street"], (e["turn"] or {}).get("movement")) for e in entries] == [
            ("Q Street Northwest", None),
            ("14th Street Northwest", "right"),
        ]

    @staticmethod
    def through(middle):
        """Q St, a short unnamed middle heading south, then C St: what is said of it."""
        entries = d.describe(
            [
                flat(
                    road("Q Street Northwest", 2, 400, 90, 90),
                    middle,
                    road("C Street Northwest", 2, 400, 90, 90),
                )
            ]
        )
        return [(e["street"], (e["turn"] or {}).get("movement")) for e in entries]

    @pytest.mark.parametrize(
        "use, facility, said",
        [
            ("alley", "none", "alley"),
            ("service_road", "none", "service road"),
            ("footway", "path", "path"),
            ("cycleway", "path", "path"),
        ],
    )
    def test_a_jog_through_a_short_unnamed_alley_or_path_says_both_turns(self, use, facility, said):
        # Right into a 40 m alley (or path), then left onto C St: two turns, not
        # "Continue onto C Street".
        middle = road("", 2, 40, 180, 180, facility=facility, use=use)
        assert self.through(middle) == [
            ("Q Street Northwest", None),
            (said, "right"),
            ("C Street Northwest", "left"),
        ]

    def test_the_unnamed_jog_is_worded_as_two_turns(self):
        entries = d.describe(
            [
                flat(
                    road("Q Street Northwest", 2, 400, 90, 90),
                    road("", 2, 40, 180, 180, use="alley"),
                    road("C Street Northwest", 2, 400, 90, 90),
                )
            ]
        )
        assert entries[1]["text"].split(": ")[1].startswith("Right onto the alley,")
        assert entries[2]["text"].split(": ")[1].startswith("Left onto C Street Northwest,")

    def test_an_unnamed_middle_under_30_m_is_still_folded(self):
        middle = road("", 1, 20, 180, 180, facility="path", use="footway")
        assert self.through(middle) == [
            ("Q Street Northwest", None),
            ("C Street Northwest", "straight"),
        ]

    def test_an_unnamed_jog_of_bears_is_still_folded(self):
        middle = road("", 2, 40, 130, 130, use="alley")
        assert self.through(middle)[1:] == [("C Street Northwest", "straight")]

    def test_an_unnamed_middle_back_onto_the_same_street_is_still_folded(self):
        middle = road("", 1, 40, 180, 180, facility="path", use="footway")
        assert self.across(middle) == [("Q Street Northwest", None)]

    def test_a_circle_is_read_across_as_the_net_turn(self):
        # Mass Ave into Dupont Circle and out on P St: "Left onto P Street", by its
        # name or by the map's roundabout flag.
        for name, roundabout in (("Dupont Circle Northwest", False), ("Dupont Ring", True)):
            circle = [replace(atom, roundabout=roundabout) for atom in road(name, 3, 80, 95, 250)]
            legs = [
                flat(
                    road("Massachusetts Avenue Northwest", 3, 400, 60, 60),
                    circle,
                    road("P Street Northwest", 3, 400, 280, 280),
                )
            ]
            entries = d.describe(legs)
            assert [(e["street"], (e["turn"] or {}).get("movement")) for e in entries] == [
                ("Massachusetts Avenue Northwest", None),
                ("P Street Northwest", "left"),
            ], name

    def test_the_overview_names_a_bear(self):
        legs = [
            flat(
                road("Long St", 1, 900, 0, 0),
                road("B St", 1, 150, 35, 35),
                road("C St", 1, 150, 35, 35),
            )
        ]
        _full, short = d.describe_both(legs)
        assert "then bear right on B St" in short[0]["text"]


class TestJunctions:
    def test_a_crossing_of_a_busy_road_is_an_entry_of_its_own(self):
        legs = [road("Capital Crescent Trail", 1, 2000, facility="path")]
        crossing = event(1000, "straight", Control.SIGNAL, "orange", kind="crossing")
        entries = d.describe(legs, [crossing])
        assert [e["kind"] for e in entries] == ["stretch", "junction"]
        assert entries[1]["text"] == (
            "At 0.6 mi (1.0 km): Cross Wisconsin Avenue (LTS 3) at a signal "
            "(Higher stress junction)."
        )
        assert entries[1]["severity"] == "orange"
        assert entries[1]["from_m"] == entries[1]["to_m"] == 1000

    def test_an_unflagged_event_is_not_listed(self):
        legs = [road("A", 1, 2000)]
        flagged_no = event(1000, "straight", severity=None, flagged=False, kind="crossing")
        assert len(d.describe(legs, [flagged_no])) == 1

    def test_an_unnamed_crossed_road_is_a_busy_road(self):
        legs = [road("A", 1, 2000)]
        crossing = event(
            1000, "straight", Control.NONE, "red", kind="crossing", names=("way 123",), tier=4
        )
        text = d.describe(legs, [crossing])[1]["text"]
        assert text == (
            "At 0.6 mi (1.0 km): Cross a busy road (LTS 4), no signal mapped "
            "(Very high stress junction)."
        )

    def test_other_kinds_have_their_own_verbs(self):
        legs = [road("A", 1, 2000)]
        left = event(1000, "left", Control.NONE, "red", kind="left_across")
        assert "Left turn across Wisconsin Avenue (LTS 3)" in d.describe(legs, [left])[1]["text"]
        slip = event(1000, "straight", Control.NONE, "orange", kind="slip_lane")
        assert "Cross a slip lane off Wisconsin Avenue" in d.describe(legs, [slip])[1]["text"]

    def test_a_junction_sorts_between_the_stretches_by_distance(self):
        legs = [flat(road("A", 1, 1000), road("B", 1, 1000, 270, 270))]
        crossing = event(500, "straight", kind="crossing")
        entries = d.describe(legs, [crossing])
        assert [e["kind"] for e in entries] == ["stretch", "junction", "stretch"]

    def test_names_are_made_readable(self):
        assert d.readable("wisconsin avenue") == "Wisconsin Avenue"
        assert d.readable("14th street nw") == "14th Street NW"
        assert d.readable("Capital Crescent Trail") == "Capital Crescent Trail"

    @pytest.mark.parametrize(
        "mapped",
        [
            "MacArthur Boulevard",
            "I-395",
            "US 29",
            "MD 355;Rockville Pike",
            "Rockville Pike;MD 355",
            "O'Brien Way",
        ],
    )
    def test_a_crossed_road_is_named_as_mapped(self, mapped):
        """Item 230: the junction model's lower-case keys are for matching; the
        words use the name as mapped."""
        names = tuple(mapped.split(";"))
        crossing = replace(
            event(500, "straight", kind="crossing", names=tuple(n.lower() for n in names)),
            road_display=names,
        )
        legs = [flat(road("A", 1, 1000), road("B", 1, 1000, 270, 270))]
        entries = d.describe(legs, [crossing])
        junction = next(e for e in entries if e["kind"] == "junction")
        want = "Rockville Pike" if ";" in mapped else mapped
        assert f"Cross {want} (LTS 3)" in junction["text"]
        assert junction["street"] == want

    def test_an_event_without_mapped_names_falls_back_to_readable_keys(self):
        legs = [flat(road("A", 1, 1000), road("B", 1, 1000, 270, 270))]
        entries = d.describe(legs, [event(500, "straight", kind="crossing")])
        assert (
            "Cross Wisconsin Avenue" in next(e for e in entries if e["kind"] == "junction")["text"]
        )


class TestVias:
    def test_the_leg_boundary_is_an_entry_and_nothing_spans_it(self):
        first = road("Capital Crescent Trail", 1, 1500, facility="path")
        second = road("Capital Crescent Trail", 1, 1500, facility="path")
        entries = d.describe([first, second])
        assert texts(entries) == [
            "0.0 to 0.9 mi (0.0 to 1.5 km): Capital Crescent Trail, traffic-free path.",
            "Stop 1 at 0.9 mi (1.5 km).",
            "0.9 to 1.9 mi (1.5 to 3.0 km): Capital Crescent Trail, traffic-free path.",
        ]
        assert entries[1]["via"] == 1 and entries[1]["kind"] == "via"

    def test_two_vias_are_numbered(self):
        legs = [road("A", 1, 500), road("B", 1, 500), road("C", 1, 500)]
        vias = [e for e in d.describe(legs) if e["kind"] == "via"]
        assert [v["via"] for v in vias] == [1, 2]

    def test_no_turn_is_claimed_at_a_via_point(self):
        legs = [road("A", 1, 500, 0, 0), road("B", 1, 500, 270, 270)]
        entries = d.describe(legs)
        assert entries[2]["turn"] is None and entries[2]["text"].split(": ")[1].startswith("B,")

    def test_an_untraced_leg_is_said_and_not_hidden(self):
        entries = d.describe([road("A", 1, 500), 800.0, road("C", 1, 500)])
        assert [e["kind"] for e in entries] == ["stretch", "via", "stretch", "via", "stretch"]
        assert entries[2]["text"] == (
            "0.3 to 0.8 mi (0.5 to 1.3 km): no street details for this part of the route, "
            "stress not rated."
        )
        assert entries[2]["tier"] is None

    def test_the_junction_search_does_not_reach_across_a_via(self):
        legs = [road("A", 1, 500, 0, 0), road("B", 1, 500, 270, 270)]
        text = d.describe(legs, [event(500, "left", Control.SIGNAL, "red")])
        assert [e["kind"] for e in text] == ["stretch", "via", "stretch", "junction"]


class TestNamesAndKinds:
    def test_unnamed_pieces_longer_than_a_tiny_stretch_are_still_one_stretch(self):
        atoms = [d.Atom(300.0, "1", "path", (), "cycleway", 90.0, 90.0) for _ in range(4)]
        entries = d.describe([atoms])
        assert len(entries) == 1 and entries[0]["to_m"] == 1200

    def test_unnamed_stretches_around_a_folded_one_rejoin(self):
        def unnamed(metres, tier):
            return [d.Atom(metres, tier, "none", (), "road", 90.0, 90.0)]

        entries = d.describe([unnamed(300.0, "1") + unnamed(40.0, "2") + unnamed(300.0, "1")])
        assert len(entries) == 1 and entries[0]["to_m"] == 640

    def test_an_unnamed_trail_is_a_path(self):
        # The owner, 2026-10-15: "path", not "unnamed path".
        entries = d.describe([road(None, 1, 700, facility="path", use="cycleway")])
        assert len(entries) == 1  # its unnamed pieces are one stretch
        assert entries[0]["street"] == "path"
        assert entries[0]["text"].endswith(": Path, traffic-free.")
        assert "unnamed" not in entries[0]["text"]

    def test_an_unnamed_sidewalk_is_a_path_by_its_use(self):
        entries = d.describe([road(None, 2, 700, use="footway")])
        assert entries[0]["street"] == "path"

    def test_an_unnamed_path_is_not_called_a_path_twice(self):
        text = d.describe([road(None, 1, 700, facility="path", use="cycleway")])[0]["text"]
        assert text.endswith("Path, traffic-free.")

    def test_a_turn_onto_an_unnamed_path_is_onto_the_path(self):
        entries = d.describe(
            [
                [
                    d.Atom(400.0, "2", "none", ("A Street",), "road", 0.0, 0.0),
                    d.Atom(600.0, "1", "path", (), "cycleway", 270.0, 270.0),
                ]
            ]
        )
        assert entries[1]["street"] == "path"
        assert ": Left onto the path, traffic-free." in entries[1]["text"]

    def test_a_bike_lane_named_for_its_street_says_its_name_once(self):
        # An unnamed protected lane beside 9th Street NW, named at the rebuild
        # (`routemaker.facility.side_street_names`) and handed in as the piece's name.
        entries = d.describe(
            [
                [
                    d.Atom(400.0, "2", "none", ("R Street Northwest",), "road", 90.0, 90.0),
                    d.Atom(
                        600.0,
                        "1",
                        "protected",
                        ("9th Street Northwest protected bike lane",),
                        "cycleway",
                        0.0,
                        0.0,
                    ),
                ]
            ]
        )
        lane = entries[1]
        assert lane["street"] == "9th Street Northwest protected bike lane"
        assert lane["turn"]["onto"] == "9th Street Northwest protected bike lane"
        assert (
            ": Left onto 9th Street Northwest protected bike lane, low stress (LTS 1)."
            in lane["text"]
        )
        assert lane["text"].count("protected bike lane") == 1

    def test_an_unnamed_stretch_that_is_a_path_for_part_of_it_is_a_path(self):
        atoms = [
            d.Atom(300.0, "2", "none", (), "road", 90.0, 90.0),
            d.Atom(300.0, "2", "none", (), "footway", 90.0, 90.0),
        ]
        assert d.describe([atoms])[0]["street"] == "path"

    def test_an_unnamed_road_is_an_unnamed_road(self):
        entries = d.describe([road(None, 2, 700)])
        assert entries[0]["street"] == "unnamed road"

    def test_unrated_stress_is_said(self):
        entries = d.describe([road("A St", "unknown", 700, facility="unknown")])
        assert entries[0]["text"].endswith("A St, stress not rated.")
        assert entries[0]["tier"] is None and entries[0]["facility"] is None

    @pytest.mark.parametrize(
        ("tier", "words"),
        [
            (1, "low stress (LTS 1)"),
            (2, "fairly low stress (LTS 2)"),
            (3, "busy road (LTS 3)"),
            (4, "heavy traffic (LTS 4)"),
            (5, "Avoid (legal, but best avoided)"),
        ],
    )
    def test_tier_words(self, tier, words):
        assert d.tier_words(str(tier), "none") == words

    def test_a_path_is_traffic_free_whatever_its_tier(self):
        assert d.tier_words("3", "path") == "traffic-free path"

    def test_a_protected_lane_is_named(self):
        assert d.tier_words("1", "protected") == "low stress (LTS 1), protected bike lane"

    def test_a_short_stretch_says_its_length(self):
        entries = d.describe([flat(road("A", 1, 800), road("Ramp", 3, 40, 0, 0))])
        assert entries[1]["text"].startswith("0.5 mi (0.8 km), for 130 ft (40 m): ")


class TestTotals:
    def test_the_stretches_add_up_to_the_route(self):
        entries = d.describe([bethesda()])
        stretches = [e for e in entries if e["kind"] == "stretch"]
        assert stretches[0]["from_m"] == 0
        for a, b in zip(stretches, stretches[1:], strict=False):
            assert a["to_m"] == b["from_m"]
        assert stretches[-1]["to_m"] == round(1931 + 480 + 800 + 600)

    def test_distances_are_scaled_to_the_stated_length(self):
        entries = d.describe([bethesda()], total_m=3900.0)
        assert entries[-1]["to_m"] == 3900
        assert sum(e["to_m"] - e["from_m"] for e in entries) == 3900

    def test_the_sum_survives_via_points_and_folding(self):
        legs = [
            flat(road("A", 1, 700), road("x", 1, 30), road("B", 3, 900, 90, 90)),
            flat(road("B", 3, 400), road("C", 2, 650, 0, 0)),
        ]
        entries = d.describe(legs, total_m=2700.4)
        stretches = [e for e in entries if e["kind"] == "stretch"]
        assert stretches[-1]["to_m"] == round(2700.4)
        assert sum(e["to_m"] - e["from_m"] for e in stretches) in range(2699, 2703)

    def test_miles_are_consistent_with_the_text(self):
        entry = d.describe([road("A", 1, 1609.344 * 2)])[0]
        assert entry["to_mi"] == 2.0 and "0.0 to 2.0 mi (0.0 to 3.2 km)" in entry["text"]

    def test_empty_and_zero_length(self):
        assert d.describe([]) == []
        assert d.describe([[]]) == []
        assert d.describe([[d.Atom(0.0, "1", "none")]]) == []

    def test_the_plain_text_is_one_line_per_entry(self):
        entries = d.describe([bethesda()])
        assert d.plain_text(entries).count("\n") == len(entries) - 1


def both(*legs, events=None, total=None):
    return d.describe_both(list(legs), events, total)


class TestOverview:
    """OWNER-DECISIONS 226: the overview merges stretches under 0.25 mi and never
    hides a busy stretch or a flagged junction, nor spans a stop."""

    def test_the_limit_is_a_quarter_of_a_mile(self):
        assert d.OVERVIEW_M == pytest.approx(402.336)

    def test_long_stretches_are_the_same_in_both(self):
        full, short = both(bethesda())
        assert texts(short) == texts(full)

    def test_describe_is_the_full_list(self):
        assert d.describe([bethesda()]) == both(bethesda())[0]

    def test_a_turn_onto_an_unnamed_way_is_kept_in_the_overview(self):
        for kind, words in (
            ({}, "right on unnamed road"),
            ({"use": "service_road"}, "right on the service road"),
            ({"facility": "path", "use": "cycleway"}, "right on the path"),
        ):
            legs = [
                flat(
                    road("A St", 2, 1000, 0, 0),
                    road(None, 2, 350, 90, 90, **kind),
                    road("B St", 2, 1000, 0, 0),
                )
            ]
            _full, short = both(*legs)
            assert short[0]["text"].split(": ")[1].startswith(f"A St, then {words}, ")
            assert short[1]["text"].split(": ")[1].startswith("Left onto B St,")

    def test_two_unnamed_turns_are_two_and_straight_on_is_not_named(self):
        legs = [
            flat(
                road("A St", 2, 1000, 0, 0),
                road(None, 2, 150, 90, 90),
                road(None, 2, 150, 0, 0, use="service_road"),
                road(None, 2, 150, 270, 270, use="service_road", facility="lane"),
                road("B St", 2, 1000, 270, 270),
            )
        ]
        _full, short = both(*legs)
        assert (
            short[0]["text"]
            .split(": ")[1]
            .startswith("A St, then right on unnamed road and left on the service road, ")
        )

    def test_a_short_quiet_stretch_is_merged_into_its_neighbour(self):
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 1, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        full, short = both(flat(a, b, c))
        assert len(full) == 3
        assert texts(short) == [
            "0.0 to 0.8 mi (0.0 to 1.4 km): A St, then right on B St, low stress (LTS 1).",
            "0.8 to 1.5 mi (1.4 to 2.4 km): Left onto C St, low stress (LTS 1).",
        ]
        assert short[0]["street"] == "A St" and short[0]["to_m"] == 1350

    def test_a_calm_stretch_is_not_worded_as_busy_nor_a_busy_one_as_calm(self):
        a, b, c = (
            road("A St", 4, 1000, 0, 0),
            road("B St", 1, 350, 90, 90),
            road("C St", 4, 1000, 0, 0),
        )
        short = both(flat(a, b, c))[1]
        assert [e["tier"] for e in short] == [4, 1, 4]
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 4, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        assert [e["tier"] for e in both(flat(a, b, c))[1]] == [1, 4, 1]

    def test_a_short_lts4_stretch_is_not_worded_as_lts3(self):
        a, b, c = (
            road("A St", 3, 1000, 0, 0),
            road("B St", 4, 350, 90, 90),
            road("C St", 3, 1000, 0, 0),
        )
        assert [e["tier"] for e in both(flat(a, b, c))[1]] == [3, 4, 3]
        a, b, c = (
            road("A St", 4, 1000, 0, 0),
            road("B St", 5, 350, 90, 90),
            road("C St", 4, 1000, 0, 0),
        )
        assert [e["tier"] for e in both(flat(a, b, c))[1]] == [4, 5, 4]

    def test_the_neighbour_of_the_same_tier_is_preferred(self):
        a, b, c = (
            road("A St", 2, 1000, 0, 0),
            road("B St", 1, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        short = both(flat(a, b, c))[1]
        assert [e["tier"] for e in short] == [2, 1]
        assert short[0]["to_m"] == 1000 and short[1]["from_m"] == 1000

    def test_the_neighbour_on_its_own_street_is_preferred(self):
        a, b, c = (
            road("A St", 2, 1000, 0, 0),
            road("C St", 1, 350, 90, 90),
            road("C St", 2, 1000, 90, 90),
        )
        short = both(flat(a, b, c))[1]
        assert len(short) == 2
        assert short[0]["to_m"] == 1000 and short[1]["street"] == "C St"

    def test_the_street_it_begins_on_is_not_listed_as_another(self):
        a, b = road("A St", 1, 1000, 0, 0), road("A St", 2, 350, 0, 0)
        short = both(flat(a, b))[1]
        assert len(short) == 1
        assert short[0]["text"] == "0.0 to 0.8 mi (0.0 to 1.4 km): A St, fairly low stress (LTS 2)."

    def test_a_street_run_along_twice_is_listed_once(self):
        pieces = [road("Long St", 1, 1000, 0, 0), road("B St", 1, 100, 90, 90)]
        pieces += [
            road("C St", 1, 100, 0, 0),
            road("B St", 1, 100, 90, 90),
            road("Z St", 1, 1000, 0, 0),
        ]
        assert "Long St, then right on B St and left on C St," in both(flat(*pieces))[1][0]["text"]

    def test_three_other_streets_are_all_listed(self):
        pieces = [road("Long St", 1, 1000, 0, 0)]
        for name, heading in (("B St", 90), ("C St", 180), ("D St", 270)):
            pieces.append(road(name, 1, 100, heading, heading))
        pieces.append(road("Z St", 1, 1000, 0, 0))
        assert (
            "Long St, then right on B St, right on C St and right on D St,"
            in both(flat(*pieces))[1][0]["text"]
        )

    def test_a_stretch_exactly_at_the_limit_is_kept(self):
        atoms = [
            d.Atom(1000.0, "1", "none", ("A St",), "road", 0.0, 0.0),
            d.Atom(d.OVERVIEW_M, "1", "none", ("B St",), "road", 90.0, 90.0),
            d.Atom(1000.0, "1", "none", ("C St",), "road", 0.0, 0.0),
        ]
        assert len(both(atoms)[1]) == 3
        atoms[1] = d.Atom(d.OVERVIEW_M - 1, "1", "none", ("B St",), "road", 90.0, 90.0)
        assert len(both(atoms)[1]) == 2

    def test_a_stretch_at_a_quarter_mile_or_more_is_kept(self):
        a, b, c = road("A St", 1, 1000), road("B St", 1, 410, 90, 90), road("C St", 1, 1000, 0, 0)
        assert len(both(flat(a, b, c))[1]) == 3

    def test_a_short_lts3_stretch_between_quiet_ones_is_never_hidden(self):
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 3, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        short = both(flat(a, b, c))[1]
        assert [e["tier"] for e in short] == [1, 3, 1]

    @pytest.mark.parametrize("tier", [3, 4, 5])
    def test_a_short_busy_stretch_merges_only_into_one_at_least_as_stressful(self, tier):
        a = road("A St", tier, 1000, 0, 0)
        b = road("B St", tier, 350, 90, 90)
        c = road("C St", 1, 1000, 0, 0)
        short = both(flat(a, b, c))[1]
        assert [e["tier"] for e in short] == [tier, 1]
        assert "then right on B St" in short[0]["text"]

    def test_a_short_stretch_is_worded_at_the_worst_tier_it_covers(self):
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 2, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        short = both(flat(a, b, c))[1]
        assert short[0]["tier"] == 2
        assert "fairly low stress (LTS 2)" in short[0]["text"]

    def test_a_trail_with_a_short_road_bit_is_not_called_a_path(self):
        a = road("Trail", 1, 1000, 0, 0, facility="path", use="cycleway")
        b = road("Side St", 1, 350, 90, 90)
        short = both(flat(a, b))[1]
        assert len(short) == 1
        assert "traffic-free" not in short[0]["text"] and short[0]["facility"] is None

    def test_a_stretch_that_begins_at_a_flagged_junction_is_never_merged_away(self):
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 1, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        events = [event(1000, "right", Control.NONE, "red", flagged=True)]
        short = both(flat(a, b, c), events=events)[1]
        assert len(short) == 3
        assert "Very high stress junction" in short[1]["text"] and short[1]["severity"] == "red"

    def test_nothing_is_merged_in_front_of_a_flagged_turn(self):
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 1, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        events = [event(1350, "left", Control.SIGNAL, "orange")]
        short = both(flat(a, b, c), events=events)[1]
        assert "Higher stress junction" in short[-1]["text"]
        assert short[-1]["text"].split(": ")[1].startswith("Left onto C St")

    def test_a_flagged_junction_inside_a_merged_stretch_stays_an_entry(self):
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 1, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        events = [
            event(1100, "left", Control.NONE, "red", kind="crossing", names=("mass ave",), tier=4)
        ]
        full, short = both(flat(a, b, c), events=events)
        assert [e["kind"] for e in short] == ["stretch", "junction", "stretch"]
        assert [e["text"] for e in full if e["kind"] == "junction"] == [
            e["text"] for e in short if e["kind"] == "junction"
        ]

    def test_nothing_spans_a_stop(self):
        first = flat(road("A St", 1, 1000, 0, 0), road("B St", 1, 350, 90, 90))
        second = flat(road("B St", 1, 350, 90, 90), road("C St", 1, 1000, 0, 0))
        full, short = both(first, second)
        assert [e["kind"] for e in short] == ["stretch", "via", "stretch"]
        via = short[1]
        assert short[0]["to_m"] <= via["from_m"] <= short[2]["from_m"]
        assert [e["text"] for e in full if e["kind"] == "via"] == [via["text"]]

    def test_a_short_leg_of_its_own_is_kept_as_it_cannot_merge_across_a_stop(self):
        short = both(road("A St", 1, 1000), road("B St", 1, 300), road("C St", 1, 1000))[1]
        assert [e["kind"] for e in short] == ["stretch", "via", "stretch", "via", "stretch"]

    def test_an_untraced_leg_is_never_merged(self):
        short = both(road("A", 1, 500), 200.0, road("C", 1, 500))[1]
        assert any("no street details" in e["text"] for e in short)

    def test_rated_and_unrated_stretches_are_not_merged(self):
        rated = road("A St", 1, 1000, 0, 0)
        unrated = road("B St", "unknown", 350, 90, 90)
        short = both(flat(rated, unrated))[1]
        assert len(short) == 2 and short[1]["tier"] is None

    def test_many_streets_are_listed_three_and_a_count(self):
        pieces = [road("Long St", 1, 1000, 0, 0)]
        for i, name in enumerate(["B St", "C St", "D St", "E St", "F St"]):
            heading = 90 * (i + 1) % 360
            pieces.append(road(name, 1, 100, heading, heading))
        pieces.append(road("Z St", 1, 1000, 0, 0))
        short = both(flat(*pieces))[1]
        assert short[0]["text"].startswith(
            "0.0 to 0.9 mi (0.0 to 1.5 km): Long St, then right on B St, right on C St,"
            " right on D St and 2 more turns, low stress"
        )

    def test_two_other_streets_are_joined_with_and(self):
        pieces = [
            road("Long St", 1, 1000, 0, 0),
            road("B St", 1, 100, 90, 90),
            road("C St", 1, 100, 0, 0),
        ]
        pieces.append(road("Z St", 1, 1000, 90, 90))
        assert "Long St, then right on B St and left on C St," in both(flat(*pieces))[1][0]["text"]

    def test_the_turns_in_a_merged_entry_are_named_briefly(self):
        """Item 229: "Right onto Ramsey Avenue at a signal, then left on Ripley
        Street and right on Colonial Lane"; a street straight on has no turn word."""
        pieces = [
            road("Start St", 2, 1000, 0, 0),
            road("Ramsey Avenue", 2, 1000, 90, 90),
            road("Ripley Street", 2, 100, 0, 0),
            road("Colonial Lane", 2, 100, 90, 90),
            road("Zed Road", 2, 1000, 90, 90),
        ]
        entries = both(flat(*pieces), events=[event(1000, "right", flagged=False)])[1]
        text = next(e["text"] for e in entries if "Ramsey" in e["text"])
        assert (
            "Right onto Ramsey Avenue at a signal, then left on Ripley Street"
            " and right on Colonial Lane, fairly low stress (LTS 2)." in text
        )

    def test_a_street_straight_on_is_named_without_a_turn_word(self):
        pieces = [
            road("A St", 2, 1000, 0, 0),
            road("Ripley Street", 2, 100, 0, 0),
            road("Z St", 2, 1000, 0, 0),
        ]
        text = both(flat(*pieces))[1][0]["text"]
        assert ", then Ripley Street," in text
        assert "on Ripley" not in text and "onto Ripley" not in text

    @pytest.mark.parametrize(
        ("others", "tail"), [(3, ""), (4, " and 1 more turn"), (6, " and 3 more turns")]
    )
    def test_at_most_three_turns_are_named_then_a_count(self, others, tail):
        names = ["B St", "C St", "D St", "E St", "F St", "G St"][:others]
        pieces = [road("Long St", 1, 1000, 0, 0)]
        heading = 0
        for name in names:
            pieces.append(road(name, 1, 100, (heading + 90) % 360, (heading + 90) % 360))
            heading = (heading + 90) % 360
        pieces.append(road("Z St", 1, 1000, 0, 0))
        text = both(flat(*pieces))[1][0]["text"]
        named = [n for n in names if n in text]
        assert len(named) == min(others, d.MAX_NAMED_TURNS)
        assert (f"{tail.strip()}," in text) if tail else ("more turn" not in text)
        assert ", then" in text

    def test_the_overview_covers_the_route_end_to_end(self):
        a, b, c = (
            road("A St", 1, 1000, 0, 0),
            road("B St", 1, 350, 90, 90),
            road("C St", 1, 1000, 0, 0),
        )
        short = both(flat(a, b, c), total=2500.0)[1]
        stretches = [e for e in short if e["kind"] == "stretch"]
        assert stretches[0]["from_m"] == 0 and stretches[-1]["to_m"] == 2500
        assert all(x["to_m"] == y["from_m"] for x, y in zip(stretches, stretches[1:], strict=False))

    def test_random_routes_keep_the_promises(self):
        import random

        rng = random.Random(226)
        for _ in range(300):
            legs = []
            for _leg in range(rng.randint(1, 3)):
                parts = []
                for _k in range(rng.randint(1, 12)):
                    heading = rng.choice([0, 90, 180, 270])
                    parts.append(
                        road(
                            f"S{rng.randint(1, 5)}",
                            rng.choice([1, 1, 2, 3, 4, 5]),
                            rng.choice([40, 150, 250, 380, 500, 900, 1600]),
                            heading,
                            heading,
                            facility=rng.choice(["none", "none", "path", "lane"]),
                        )
                    )
                legs.append(flat(*parts))
            events = [
                event(
                    rng.uniform(0, 5000),
                    rng.choice(["left", "right", "straight"]),
                    rng.choice(list(Control)),
                    rng.choice(["orange", "red"]),
                    kind=rng.choice(["left_onto", "crossing"]),
                    flagged=rng.random() < 0.7,
                )
                for _ in range(rng.randint(0, 6))
            ]
            full, short = both(*legs, events=events)
            assert len(short) <= len(full)
            # Stops and separate junction entries are the full list's, unchanged.
            assert [e for e in short if e["kind"] != "stretch"] == [
                e for e in full if e["kind"] != "stretch"
            ]
            stretches = [e for e in short if e["kind"] == "stretch"]
            assert all(
                x["to_m"] == y["from_m"] for x, y in zip(stretches, stretches[1:], strict=False)
            )
            # Nothing spans a stop.
            vias = [e["from_m"] for e in short if e["kind"] == "via"]
            for e in stretches:
                assert not any(e["from_m"] < v < e["to_m"] for v in vias)
            # No busy metre is understated.
            for e in full:
                if e["kind"] == "stretch" and (e["tier"] or 0) >= 3:
                    holder = next(
                        s
                        for s in stretches
                        if s["from_m"] <= e["from_m"] < max(s["to_m"], s["from_m"] + 1)
                    )
                    assert (holder["tier"] or 0) >= e["tier"]

            # Every flagged junction's words survive.
            def flagged_words(entries):
                return sum(e["text"].count("stress junction") for e in entries)

            assert flagged_words(short) == flagged_words(full)


def surfaced(name, tier, metres, unpaved, facility="none", use="road"):
    """`road`, with each piece's surface set."""
    return [
        replace(atom, unpaved=unpaved)
        for atom in road(name, tier, metres, facility=facility, use=use)
    ]


def bridged(name, tier, metres, facility="none", use="road"):
    """`road`, every piece of it on a bridge."""
    return [
        replace(atom, bridge=True) for atom in road(name, tier, metres, facility=facility, use=use)
    ]


class TestBridges:
    """The owner, 2026-11-27, on the P Street bridge over Rock Creek: a short unnamed path
    over a bridge was read as one down to the creek. A stretch says its metres on bridges."""

    def test_an_unnamed_path_over_a_bridge_carries_its_bridge_metres(self):
        leg = flat(
            road("", 1, 120, facility="path", use="footway"),
            bridged("", 1, 180, facility="path", use="footway"),
        )
        full, short = d.describe_both([leg], None, 300.0)
        for entries in (full, short):
            (entry,) = [e for e in entries if e["kind"] == "stretch"]
            assert entry["street"] == "path" and entry["bridge_m"] == 180

    def test_a_named_road_keeps_its_name_and_says_its_bridge(self):
        leg = flat(road("P Street Northwest", 2, 300), bridged("P Street Northwest", 2, 150))
        (entry,) = d.describe([leg])
        assert entry["street"] == "P Street Northwest" and entry["bridge_m"] == 150

    def test_no_bridge_or_a_few_metres_of_one_sends_nothing(self):
        assert "bridge_m" not in d.describe([road("A St", 1, 600)])[0]
        tiny = [replace(road("A St", 1, 600)[0], metres=5.0, bridge=True)]
        assert "bridge_m" not in d.describe([flat(road("A St", 1, 600), tiny)])[0]


class TestSidewalks:
    """Stephen, 2026-11-29: an unnamed sidewalk beside a minor street is called "path", so a
    stretch says its metres on sidewalks for the connector to tell a via on one."""

    def test_an_unnamed_sidewalk_says_its_sidewalk_metres(self):
        leg = flat(road("A St", 2, 300), road("", 1, 240, facility="path", use="sidewalk"))
        full, short = d.describe_both([leg], None, 540.0)
        stretches = [e for e in full if e["kind"] == "stretch"]
        assert [(e["street"], e.get("sidewalk_m")) for e in stretches] == [
            ("A St", None),
            ("path", 240),
        ]
        # The overview merges the short sidewalk into A St and keeps its metres.
        assert sum(e.get("sidewalk_m") or 0 for e in short if e["kind"] == "stretch") == 240

    def test_a_footway_sends_no_sidewalk_metres(self):
        leg = road("", 1, 300, facility="path", use="footway")
        assert "sidewalk_m" not in d.describe([leg])[0]


class TestSurface:
    """OWNER-DECISIONS 280 (review SF5): the map's dotted mark is not all a
    screen-reader rider has; a stretch says it is unpaved."""

    def test_an_unpaved_stretch_says_so_in_its_text_and_its_field(self):
        entry = d.describe([surfaced("Gravel Trail", 1, 900, True, facility="path", use="path")])[0]
        assert entry["text"].endswith(", traffic-free path, unpaved.")
        assert entry["surface"] == "unpaved"

    def test_a_road_says_its_tier_then_its_surface(self):
        entry = d.describe([surfaced("Old Mill Road", 2, 900, True)])[0]
        assert entry["text"].endswith("Old Mill Road, fairly low stress (LTS 2), unpaved.")

    def test_a_paved_or_unknown_surface_says_nothing(self):
        for unpaved in (False, None):
            entry = d.describe([surfaced("A St", 1, 900, unpaved)])[0]
            assert "unpaved" not in entry["text"] and entry["surface"] is None

    def test_partly_unpaved_where_less_than_half_but_at_least_a_tenth_of_a_mile(self):
        leg = flat(
            surfaced("A Trail", 1, 1000, False, "path", "path"),
            surfaced("A Trail", 1, 200, True, "path", "path"),
        )
        entry = d.describe([leg])[0]
        assert entry["surface"] == "partly unpaved" and entry["text"].endswith(", partly unpaved.")
        # Under a tenth of a mile unpaved in a longer stretch is not said.
        leg = flat(
            surfaced("A Trail", 1, 1000, False, "path", "path"),
            surfaced("A Trail", 1, 120, True, "path", "path"),
        )
        assert d.describe([leg])[0]["surface"] is None
        # Half or more is unpaved, the boundary included.
        leg = flat(
            surfaced("A Trail", 1, 600, False, "path", "path"),
            surfaced("A Trail", 1, 600, True, "path", "path"),
        )
        assert d.describe([leg])[0]["surface"] == "unpaved"

    def test_a_change_of_surface_alone_does_not_start_a_stretch(self):
        leg = flat(
            surfaced("A Trail", 1, 600, False, "path", "path"),
            surfaced("A Trail", 1, 600, True, "path", "path"),
        )
        assert len(d.describe([leg])) == 1

    def test_a_folded_stretch_brings_its_unpaved_metres(self):
        # 60 m of unpaved side street folds into a 300 m unpaved trail: all of it is unpaved.
        leg = flat(
            surfaced("A Trail", 1, 300, True, "path", "path"),
            surfaced("x", 1, 60, True),
            surfaced("B St", 1, 900, False),
        )
        entries = d.describe([leg])
        assert entries[0]["surface"] == "unpaved" and entries[1]["surface"] is None

    def test_the_overview_merges_say_the_surface_of_the_whole(self):
        leg = flat(
            surfaced("A Trail", 1, 300, True, "path", "path"),
            surfaced("B Trail", 1, 300, True, "path", "path"),
            surfaced("C St", 1, 900, False),
        )
        full, short = both(leg)
        assert [e["surface"] for e in full] == ["unpaved", "unpaved", None]
        assert short[0]["surface"] == "unpaved" and short[0]["text"].endswith(", unpaved.")

    def test_an_untraced_leg_has_no_surface(self):
        assert d.describe([500.0])[0]["surface"] is None


class TestHighStressLanes:
    """OWNER-DECISIONS 275 (review SF3): a painted lane on LTS 4 or Avoid is worded
    both ways, so the client's switch never edits the wording."""

    def test_the_tiers_are_lts4_and_avoid(self):
        assert d.HIGH_STRESS_LANE_TIERS == frozenset({"4", "5"})

    @pytest.mark.parametrize("tier", [4, 5])
    def test_a_lane_on_a_high_stress_tier_has_its_text_without_the_lane(self, tier):
        entry = d.describe([road("Kenilworth Ave", tier, 900, facility="lane")])[0]
        assert entry["text"].endswith(", painted bike lane.")
        assert entry["text_lanes_hidden"] == entry["text"].replace(", painted bike lane", "")
        assert "bike lane" not in entry["text_lanes_hidden"]

    @pytest.mark.parametrize(
        ("tier", "facility"), [(3, "lane"), (1, "lane"), (4, "protected"), (4, "none"), (4, "path")]
    )
    def test_any_other_stretch_has_none(self, tier, facility):
        entry = d.describe([road("A St", tier, 900, facility=facility)])[0]
        assert entry["text_lanes_hidden"] is None

    def test_the_surface_stays_in_the_hidden_text(self):
        entry = d.describe([surfaced("A Rd", 4, 900, True, facility="lane")])[0]
        assert entry["text_lanes_hidden"].endswith("heavy traffic (LTS 4), unpaved.")

    def test_an_overview_merge_of_lts3_and_lts4_lanes_keeps_its_lane(self):
        # The facility bar counts the LTS 3 part as a lane, so the words stay.
        leg = flat(
            road("A Ave", 3, 200, facility="lane"),
            road("A Ave", 4, 150, facility="lane"),
            road("B St", 3, 900),
        )
        _full, short = both(leg)
        merged = short[0]
        assert (
            merged["tier"] == 4
            and merged["facility"] == "lane"
            and merged["text_lanes_hidden"] is None
        )

    def test_an_overview_merge_all_on_high_stress_tiers_hides_its_lane(self):
        leg = flat(
            road("A Ave", 4, 200, facility="lane"),
            road("A Ave", 5, 150, facility="lane"),
            road("B St", 4, 900),
        )
        _full, short = both(leg)
        merged = short[0]
        assert merged["facility"] == "lane" and merged["tier"] == 5
        assert merged["text_lanes_hidden"] == merged["text"].replace(", painted bike lane", "")

    def test_junctions_and_stops_have_none(self):
        entries = d.describe(
            [road("A", 4, 900, facility="lane"), road("B", 4, 900, facility="lane")]
        )
        via = [e for e in entries if e["kind"] == "via"]
        assert via and all(e["text_lanes_hidden"] is None and e["surface"] is None for e in via)


class TestFrontEndAgrees:
    """Review SF3: the planner takes ", painted bike lane" out of an older API's
    text itself (frontend/src/lib/routeDescription.ts PAINTED_LANE_WORDS), on the
    tiers from frontend/src/stressStyle.js HIGH_STRESS_LANE_MIN_TIER. Both are
    held to the words and tiers this module uses."""

    @staticmethod
    def source(*parts: str) -> str:
        from pathlib import Path

        return Path(__file__).resolve().parents[1].joinpath("frontend", "src", *parts).read_text()

    def test_the_stripped_phrase_is_what_tier_words_adds_for_a_painted_lane(self):
        import re

        match = re.search(
            r'export const PAINTED_LANE_WORDS = "([^"]*)";',
            self.source("lib", "routeDescription.ts"),
        )
        assert match, "routeDescription.ts declares PAINTED_LANE_WORDS"
        words = match.group(1)
        assert words == f", {d.FACILITY_WORDS['lane']}"
        for tier in d.HIGH_STRESS_LANE_TIERS:
            # What the API actually says on a lane stretch, and what is left once the phrase is out.
            assert d.tier_words(tier, "lane") == d.tier_words(tier, "none") + words
            entry = d.describe([road("Kenilworth Ave", int(tier), 900, facility="lane")])[0]
            assert entry["text"].replace(words, "") == entry["text_lanes_hidden"]

    def test_the_unnamed_street_words_are_the_federal_checks(self):
        """FOLLOWUP-FEDERAL-LAYER, item 239 (d): frontend/src/lib/federalStops.ts reads these
        street words as unnamed when it looks for a parkway by the NPS layer, so they must be
        the words this module gives a stretch with no name."""
        import re

        source = self.source("lib", "federalStops.ts")
        for name, value in (
            ("UNNAMED_ROAD", d.UNNAMED_ROAD),
            ("UNTRACED_STREET", d.UNTRACED_STREET),
            ("UNNAMED_PATH", d.UNNAMED_PATH),
        ):
            match = re.search(rf'export const {name} = "([^"]*)";', source)
            assert match, f"federalStops.ts declares {name}"
            assert match.group(1) == value
        # What describe actually puts in `street`.
        assert d.describe([road("", 2, 500)])[0]["street"] == d.UNNAMED_ROAD
        assert d.describe([road("", 1, 500, use="cycleway")])[0]["street"] == d.UNNAMED_PATH
        untraced = d.describe([road("A", 1, 500), 800.0, road("C", 1, 500)])[2]
        assert untraced["street"] == d.UNTRACED_STREET

    def test_the_streets_never_one_are_the_front_ends(self):
        """Round-1 D12: frontend/src/lib/navigate.ts sameSides keeps the same pairs (North and
        South Capitol Street) as two streets as `_side_change` does."""
        import re

        match = re.search(
            r"const NEVER_ONE_STEM = new Set\(\[([^\]]*)\]\);", self.source("lib", "navigate.ts")
        )
        assert match, "navigate.ts declares NEVER_ONE_STEM"
        assert frozenset(re.findall(r'"([^"]*)"', match.group(1))) == d._NEVER_ONE_STEM

    def test_the_tiers_are_the_front_ends(self):
        import re

        match = re.search(
            r"export const HIGH_STRESS_LANE_MIN_TIER = (\d+);", self.source("stressStyle.js")
        )
        assert match, "stressStyle.js declares HIGH_STRESS_LANE_MIN_TIER"
        at_least = int(match.group(1))
        assert d.HIGH_STRESS_LANE_TIERS == frozenset(str(t) for t in range(1, 6) if t >= at_least)


class TestSurfaceSums:
    """The unpaved metres travel with every join (mutation run, salience r1)."""

    def test_between_a_third_and_a_half_is_partly(self):
        leg = flat(
            surfaced("A Trail", 1, 1000, False, "path", "path"),
            surfaced("A Trail", 1, 600, True, "path", "path"),
        )
        assert d.describe([leg])[0]["surface"] == "partly unpaved"

    def test_a_stretch_joined_across_a_folded_one_keeps_both_parts_unpaved_metres(self):
        # A Trail, a 30 m bit of another way folded in, then A Trail again: one stretch,
        # 250 m of its 480 m unpaved.
        leg = flat(
            surfaced("A Trail", 1, 200, False, "path", "path"),
            surfaced("Spur", 1, 30, False, "path", "path"),
            surfaced("A Trail", 1, 250, True, "path", "path"),
        )
        entries = d.describe([leg])
        assert len(entries) == 1 and entries[0]["surface"] == "unpaved"

    def test_a_folded_bit_brings_its_unpaved_metres_into_the_next_stretch(self):
        # 80 m of unpaved side way folds into the longer C Trail after it (150 m, 70 m of
        # it unpaved): 150 of 230 m unpaved, where C Trail alone would be under half.
        leg = flat(
            surfaced("B St", 1, 100, False),
            surfaced("x", 1, 80, True),
            surfaced("C Trail", 1, 80, False),
            surfaced("C Trail", 1, 70, True),
        )
        entries = d.describe([leg])
        assert [e["street"] for e in entries] == ["B St", "C Trail"]
        assert entries[1]["surface"] == "unpaved"


class TestTheMergedGroupsCarryWhatTheirMembersDo:
    """Mutation review X22 and X30: an overview group's hidden-lanes text keeps its
    ", then ..." clause, and its surface is its members' together, not its first's."""

    def test_the_hidden_text_keeps_the_then_clause(self):
        leg = flat(
            road("A Ave", 4, 200, facility="lane"),
            road("B Ave", 4, 150, facility="lane"),
            road("C St", 4, 900, facility="lane"),
        )
        _full, short = both(leg)
        merged = short[0]
        assert ", then" in merged["text"], merged["text"]
        assert merged["text_lanes_hidden"] == merged["text"].replace(", painted bike lane", "")
        assert ", then" in merged["text_lanes_hidden"]

    def test_a_group_whose_first_member_is_paved_says_unpaved(self):
        leg = flat(
            surfaced("A Trail", 1, 100, False, "path", "path"),
            surfaced("B Trail", 1, 300, True, "path", "path"),
            surfaced("C Trail", 1, 900, True, "path", "path"),
        )
        _full, short = both(leg)
        assert short[0]["surface"] == "unpaved", [(e["text"], e["surface"]) for e in short]


def forked(atoms, movement):
    """`atoms` with the first marked as begun at a fork (`describe.fork_movement`)."""
    return [replace(atoms[0], fork=movement), *atoms[1:]]


class TestForks:
    """The owner, on the Paint Branch Trail in College Park: "still
    missing some important turns, especially when it seems straight is the default".
    Where another rideable way at a node is as near straight ahead as the route's, the
    route's way is said, even along one trail or straight on."""

    def test_a_branch_straight_ahead_while_the_route_bends_is_a_fork(self):
        # North on the trail, which turns left at a T; a path runs on north.
        assert d.fork_movement(0, 270, [(2, "cycleway", "both")]) == "left"

    def test_a_y_is_a_bear_to_the_route_s_side_of_the_other_branch(self):
        assert d.fork_movement(0, 20, [(340, "cycleway", "both")]) == "bear_right"
        assert d.fork_movement(0, 340, [(20, "footway", None)]) == "bear_left"
        # A little right of straight on, with a way straighter still: keep right.
        assert d.fork_movement(0, 10, [(2, "path", "both")]) == "bear_right"

    def test_plainly_straight_on_is_no_fork(self):
        # The branch is 30 degrees off, the route's way straight: nothing to choose.
        assert d.fork_movement(0, 0, [(30, "cycleway", "both")]) is None
        # Nor is a spur a little off a trail carried straight on.
        assert d.fork_movement(0, 0, [(15, "footway", "both")]) is None
        assert d.fork_movement(0, 5, [(350, "footway", "both")]) is None
        # A cross street at a right angle is not a way on.
        assert d.fork_movement(0, 0, [(90, "road", "both"), (270, "road", "both")]) is None

    def test_ways_that_are_no_choice_are_left_out(self):
        for use, cyclability in (
            ("driveway", "both"),
            ("steps", None),
            ("footway", "none"),
            ("road", "backward"),
            ("pedestrian_crossing", "both"),
        ):
            assert d.fork_movement(0, 270, [(0, use, cyclability)]) is None, use
        assert d.fork_movement(None, 270, [(0, "path", "both")]) is None

    def test_a_fork_along_one_trail_is_a_turn_to_stay_on_it(self):
        legs = [
            flat(
                road("Paint Branch Trail", 1, 600, 0, 0, facility="path", use="cycleway"),
                forked(
                    road("Paint Branch Trail", 1, 600, 270, 270, facility="path", use="cycleway"),
                    "left",
                ),
            )
        ]
        entries = d.describe(legs)
        assert len(entries) == 2
        assert entries[1]["turn"]["movement"] == "left"
        assert entries[1]["turn"]["stay"] is True
        assert "Left to stay on Paint Branch Trail," in entries[1]["text"]

    def test_a_new_name_straight_on_at_a_fork_is_a_bear(self):
        legs = [
            flat(
                road("Paint Branch Trail", 1, 600, 0, 0, facility="path", use="cycleway"),
                forked(
                    road(
                        "Rhode Island Avenue Trolley Trail",
                        1,
                        600,
                        5,
                        5,
                        facility="path",
                        use="cycleway",
                    ),
                    "bear_right",
                ),
            )
        ]
        entries = d.describe(legs)
        assert entries[1]["turn"]["movement"] == "bear_right"
        assert "stay" not in entries[1]["turn"]
        assert "Bear right onto Rhode Island Avenue Trolley Trail," in entries[1]["text"]

    def test_a_short_stretch_begun_at_a_fork_is_never_folded_away(self):
        legs = [
            flat(
                road(None, 1, 400, 0, 0, facility="path", use="footway"),
                forked(road(None, 1, 40, 300, 300, facility="path", use="footway"), "bear_left"),
                road("Lake Artemesia Trail", 1, 400, 300, 300, facility="path", use="cycleway"),
            )
        ]
        entries = d.describe(legs)
        assert [e["turn"]["movement"] if e["turn"] else None for e in entries] == [
            None,
            "bear_left",
            "straight",
        ]

    def test_without_a_fork_a_bend_along_one_trail_is_still_no_turn(self):
        legs = [
            flat(
                road("Paint Branch Trail", 1, 600, 0, 0, facility="path", use="cycleway"),
                road("Paint Branch Trail", 1, 600, 270, 270, facility="path", use="cycleway"),
            )
        ]
        assert len(d.describe(legs)) == 1


class TestTheLastTurn:
    """The owner, 2026-10-18: "Same with destinations". North on the trolley trail,
    then right onto Berwyn Road 50 m before the end: the turn is said, not folded into
    the trail."""

    def test_a_short_last_street_turned_onto_is_kept(self):
        legs = [
            flat(
                road(
                    "Rhode Island Avenue Trolley Trail",
                    1,
                    900,
                    0,
                    0,
                    facility="path",
                    use="cycleway",
                ),
                road("Berwyn Road", 1, 50, 90, 90),
            )
        ]
        entries = d.describe(legs)
        assert entries[-1]["street"] == "Berwyn Road"
        assert entries[-1]["turn"]["movement"] == "right"

    def test_before_a_stop_too(self):
        legs = [
            flat(road("Path A", 1, 900, 0, 0), road("Baltimore Avenue", 2, 60, 270, 270)),
            road("Path A", 1, 900, 90, 90),
        ]
        entries = d.describe(legs)
        streets = [e.get("street") for e in entries if e["kind"] == "stretch"]
        assert streets[:2] == ["Path A", "Baltimore Avenue"]

    def test_straight_on_or_a_few_metres_is_still_folded(self):
        straight = [flat(road("Main St", 1, 900, 0, 0), road("Oak St", 1, 50, 5, 5))]
        assert len(d.describe(straight)) == 1
        stub = [flat(road("Main St", 1, 900, 0, 0), road("Oak St", 1, 10, 90, 90))]
        assert len(d.describe(stub)) == 1


class TestTheFirstTurn:
    """`_last_turn`'s mirror: a start, or a stop, that snaps less than 300 ft short of a
    corner the route turns at. Folded forward, the turn went unsaid and the ride was
    silent at the first decision."""

    def test_a_turn_just_after_the_start_is_said(self):
        entries = d.describe(
            [flat(road("A Street", 1, 50, 0, 0), road("B Street", 1, 800, 270, 270))]
        )
        assert [e["street"] for e in entries] == ["A Street", "B Street"]
        assert entries[0]["turn"] is None
        assert (
            entries[0]["text"]
            == "0.0 mi (0.0 km), for 160 ft (50 m): A Street, low stress (LTS 1)."
        )
        assert entries[1]["turn"]["movement"] == "left"
        assert entries[1]["text"].split(": ")[1].startswith("Left onto B Street,")

    def test_a_turn_just_after_a_stop_is_said(self):
        legs = [
            road("Path A", 1, 900, 0, 0),
            flat(road("Path A", 1, 50, 0, 0), road("B Street", 1, 800, 90, 90)),
        ]
        entries = d.describe(legs)
        assert [e["kind"] for e in entries] == ["stretch", "via", "stretch", "stretch"]
        assert entries[3]["turn"]["movement"] == "right"
        assert entries[3]["text"].split(": ")[1].startswith("Right onto B Street,")

    def test_straight_on_a_few_metres_or_out_of_a_lot_is_still_folded(self):
        straight = [flat(road("A Street", 1, 50, 0, 0), road("B Street", 1, 800, 5, 5))]
        assert [e["street"] for e in d.describe(straight)] == ["B Street"]
        stub = [flat(road("A Street", 1, 20, 0, 0), road("B Street", 1, 800, 90, 90))]
        assert [e["street"] for e in d.describe(stub)] == ["B Street"]
        lot = [flat(road(None, 1, 50, 0, 0, use="parking_aisle"), road("B Street", 1, 800, 90, 90))]
        assert [e["street"] for e in d.describe(lot)] == ["B Street"]

    def test_a_turn_at_the_via_point_itself_is_still_not_claimed(self):
        legs = [
            road("A", 1, 500, 0, 0),
            flat(road("B", 1, 50, 270, 270), road("B", 1, 500, 270, 270)),
        ]
        entries = d.describe(legs)
        assert entries[2]["turn"] is None and entries[2]["text"].split(": ")[1].startswith("B,")


class TestForksAreKeptEverywhere:
    def test_a_tiny_start_before_a_fork_is_folded_into_it_with_the_fork_kept(self):
        legs = [
            flat(
                road("Driveway Lane", 1, 30, 0, 0),
                forked(
                    road("Paint Branch Trail", 1, 600, 0, 0, facility="path", use="cycleway"),
                    "bear_left",
                ),
                road("Other Rd", 1, 600, 90, 90),
            )
        ]
        entries = d.describe(legs)
        assert entries[0]["street"] == "Paint Branch Trail"
        assert entries[0]["from_m"] == 0

    def test_the_overview_never_merges_a_fork_away(self):
        legs = [
            flat(
                road("Paint Branch Trail", 1, 900, 0, 0, facility="path", use="cycleway"),
                forked(
                    road("Paint Branch Trail", 1, 150, 270, 270, facility="path", use="cycleway"),
                    "left",
                ),
                road("Paint Branch Trail", 1, 900, 270, 270, facility="path", use="cycleway"),
            )
        ]
        _full, overview = d.describe_both(legs)
        assert any(e["turn"] and e["turn"].get("stay") for e in overview)


class TestServiceRoads:
    """The owner, 2026-10-20, on a frontage road beside East-West Highway: "When going on a
    service road, especially next to a major road, say so"."""

    EW = "service road beside East-West Highway"

    def test_a_turn_onto_an_unnamed_service_road_names_it(self):
        entries = d.describe(
            [
                road("Grubb Road", 2, 400, 0.0, 0.0)
                + road(None, 2, 400, 270.0, 270.0, use="service_road")
            ]
        )
        assert entries[1]["street"] == "service road"
        assert entries[1]["turn"]["onto"] == "service road"
        assert ": Left onto the service road, fairly low stress" in entries[1]["text"]

    def test_one_beside_a_major_road_says_which(self):
        entries = d.describe(
            [
                road("Grubb Road", 2, 400, 0.0, 0.0)
                + road(self.EW, 2, 400, 270.0, 270.0, use="service_road")
            ]
        )
        assert entries[1]["turn"]["onto"] == "service road beside East-West Highway"
        assert f": Left onto the {self.EW}, fairly low stress" in entries[1]["text"]

    def test_leaving_the_highway_straight_on_for_its_service_road_is_said(self):
        entries = d.describe(
            [
                road("East-West Highway", 4, 400, 45.0, 45.0)
                + road(self.EW, 2, 400, 50.0, 50.0, use="service_road")
            ]
        )
        assert len(entries) == 2
        assert f": Continue onto the {self.EW}, fairly low stress" in entries[1]["text"]

    def test_an_unnamed_road_then_an_unnamed_service_road_is_a_turn(self):
        entries = d.describe(
            [road(None, 2, 400, 0.0, 0.0) + road(None, 2, 400, 90.0, 90.0, use="driveway")]
        )
        assert [e["street"] for e in entries] == ["unnamed road", "service road"]
        assert entries[1]["turn"]["movement"] == "right"

    def test_an_alley_and_a_parking_aisle_are_said_as_such(self):
        entries = d.describe(
            [
                road("A Street", 2, 400, 0.0, 0.0)
                + road(None, 2, 200, 90.0, 90.0, use="alley")
                + road(None, 2, 200, 0.0, 0.0, use="parking_aisle")
            ]
        )
        assert [e["street"] for e in entries] == ["A Street", "alley", "parking aisle"]
        assert ": Right onto the alley," in entries[1]["text"]

    def test_a_path_beside_a_major_road_is_not_called_a_path_twice(self):
        entries = d.describe(
            [
                road("Grubb Road", 2, 400, 0.0, 0.0)
                + road("path beside EW Hwy", 1, 400, 270.0, 270.0, facility="path", use="footway")
            ]
        )
        assert entries[1]["text"].endswith(": Left onto the path beside EW Hwy, traffic-free.")

    def test_beside_words(self):
        assert d.beside_words("service_road", "X Road") == "service road beside X Road"
        assert d.beside_words("driveway", "X Road") == "service road beside X Road"
        assert d.beside_words("sidewalk", "X Road") == "sidewalk beside X Road"
        assert d.beside_words("cycleway", "X Road") == "path beside X Road"
        assert d.beside_words("alley", "X Road") is None
        assert d.beside_words("road", "X Road") is None


def branched(atoms, others):
    """`atoms` with the first given the other ways at its node (`describe.junction_shape`)."""
    return [replace(atoms[0], others=tuple(others)), *atoms[1:]]


class TestJunctionShapes:
    """The owner, 2026-10-20: "Can arrows be made more clear when there's unusual
    intersections? For instance if there's a left turn on a service road show the
    non-picked intersections dashed. Likewise with 5 way intersections and the like."
    The ride card draws the junction where it is unusual; a plain crossroads or T keeps
    its plain arrow."""

    def test_a_plain_crossroads_or_t_keeps_the_plain_arrow(self):
        assert d.junction_shape(0, 270, [(0, "road"), (90, "road")]) is None
        assert d.junction_shape(0, 270, [(90, "road")]) is None
        # A little off square is still square.
        assert d.junction_shape(10, 275, [(5, "road"), (100, "road")]) is None

    def test_a_five_way_junction_is_drawn(self):
        # North into a five-way: the route takes the right-hand diagonal.
        shape = d.junction_shape(0, 45, [(270, "road"), (0, "road"), (90, "road")])
        assert shape == {"out": 45, "others": [-90, 0, 90]}

    def test_a_branch_off_square_is_drawn(self):
        assert d.junction_shape(0, 270, [(30, "road")]) == {"out": -90, "others": [30]}

    def test_two_ways_to_one_side_are_drawn(self):
        # A left and a sharp left: which one the plain arrow means is not plain.
        assert d.junction_shape(0, 270, [(225, "road")]) == {"out": -90, "others": [-135]}

    def test_a_left_onto_a_service_road_is_drawn_with_the_road_on(self):
        assert d.junction_shape(0, 270, [(0, "road")], service=True) == {
            "out": -90,
            "others": [0],
        }
        # With no other way it is only a bend: nothing to draw.
        assert d.junction_shape(0, 270, [], service=True) is None

    def test_driveways_crosswalks_and_sidewalks_are_not_drawn(self):
        others = [
            (0, "road"),
            (90, "road"),
            (30, "driveway"),
            (45, "sidewalk"),
            (60, "pedestrian_crossing"),
        ]
        assert d.junction_shape(0, 270, others) is None

    def test_ways_close_together_are_one_branch(self):
        # A divided road's two carriageways, and a way alongside the route's own.
        shape = d.junction_shape(0, 270, [(40, "road"), (48, "road"), (275, "road")])
        assert shape == {"out": -90, "others": [40]}

    def test_without_headings_nothing_is_drawn(self):
        assert d.junction_shape(None, 270, [(30, "road")]) is None
        assert d.junction_shape(0, 270, None) is None
        assert d.junction_shape(0, 270, [(None, "road")]) is None

    def test_the_turn_carries_its_shape_in_both_lists(self):
        legs = [
            flat(
                road("Grubb Road", 2, 600, 0.0, 0.0),
                branched(
                    road(None, 2, 600, 270.0, 270.0, use="service_road"),
                    [(0.0, "road"), (90.0, "road")],
                ),
            )
        ]
        full, short = d.describe_both(legs)
        assert full[1]["turn"]["shape"] == {"out": -90, "others": [0, 90]}
        assert short[1]["turn"]["shape"] == {"out": -90, "others": [0, 90]}
        # The words are as they were.
        assert ": Left onto the service road, fairly low stress" in full[1]["text"]

    def test_a_plain_turn_carries_no_shape(self):
        legs = [
            flat(
                road("A Street", 2, 400, 0.0, 0.0),
                branched(road("B Street", 2, 400, 270.0, 270.0), [(0.0, "road"), (90.0, "road")]),
            )
        ]
        assert "shape" not in d.describe(legs)[1]["turn"]

    def test_a_way_almost_back_the_way_in_is_not_drawn_over_it(self):
        assert d.junction_shape(0, 270, [(160, "road"), (0, "road"), (90, "road")]) is None

    def test_no_shape_across_a_short_street_folded_in(self):
        # An offset crossing: A Street, 10 m of B Street, then C Street. The heading in
        # is A Street's and the ways out are C Street's node: two nodes, so no picture.
        legs = [
            flat(
                road("A Street", 2, 600, 0.0, 0.0),
                road("B Street", 2, 10, 90.0, 90.0),
                branched(
                    road("C Street", 2, 600, 0.0, 0.0),
                    [(270.0, "road"), (45.0, "road"), (300.0, "road")],
                ),
            )
        ]
        for entry in d.describe(legs):
            assert not (entry["turn"] or {}).get("shape"), entry


class TestServiceRoadMainRoad:
    """The owner, 2026-10-20, on the service road diagram: "In the service road case
    you'd be going further than the main road ... If making a left ... or shorter if
    making a right". The main road beside the service road is drawn where it lies."""

    EW = "service road beside East-West Highway"

    def test_crossed_just_before_it_lies_across_the_way_in(self):
        # North on Grubb Road, across East-West Highway (east-west), then left (west).
        behind = [(90.0, "road", "primary"), (270.0, "road", "primary")]
        assert d.main_road_side(270.0, [(0.0, "road", "residential")], behind) == "before"

    def test_otherwise_it_lies_across_the_way_ahead(self):
        assert d.main_road_side(90.0, [(0.0, "road", "residential")], None) == "after"
        # A busy road behind that is not alongside is not the one.
        assert d.main_road_side(90.0, [], [(0.0, "road", "primary")]) == "after"

    def test_at_the_turn_s_own_junction_it_is_drawn_there_already(self):
        assert d.main_road_side(270.0, [(90.0, "road", "primary")], None) is None

    def test_a_right_short_of_the_main_road_draws_it_ahead(self):
        legs = [
            flat(
                road("Grubb Road", 2, 600, 0.0, 0.0),
                branched(
                    road(self.EW, 2, 600, 90.0, 90.0, use="service_road"),
                    [(0.0, "road", "residential"), (270.0, "service_road", "service_other")],
                ),
            )
        ]
        shape = d.describe(legs)[1]["turn"]["shape"]
        assert shape == {"out": 90, "others": [-90, 0], "main": "after"}

    def test_a_left_across_it_draws_it_behind(self):
        atoms = road(self.EW, 2, 600, 270.0, 270.0, use="service_road")
        atoms[0] = replace(
            atoms[0],
            others=((0.0, "road", "residential"),),
            prior=((90.0, "road", "primary"), (270.0, "road", "primary")),
        )
        shape = d.describe([flat(road("Grubb Road", 2, 600, 0.0, 0.0), atoms)])[1]["turn"]["shape"]
        assert shape == {"out": -90, "others": [0], "main": "before"}

    def test_not_when_riding_the_main_road_itself(self):
        legs = [
            flat(
                road("East-West Highway", 4, 600, 90.0, 90.0),
                branched(
                    road(self.EW, 2, 600, 45.0, 45.0, use="service_road"),
                    [(90.0, "road", "primary")],
                ),
            )
        ]
        assert "main" not in (d.describe(legs)[1]["turn"].get("shape") or {})


def ringed(atoms, *others):
    """Ring atoms, the start of each later ring edge given the ways off at its node."""
    out = [replace(atom, roundabout=True) for atom in atoms]
    for k, ways in enumerate(others, start=1):
        out[k] = replace(out[k], others=tuple(ways))
    return out


class TestCircleExits:
    """The owner, 2026-10-20, on traffic circles: a ring picture and the exit number
    ("Ring picture + exit number")."""

    def legs(self):
        # North on Massachusetts Avenue into the ring, bearing right (anticlockwise);
        # it passes 18th Street (east, two-way) and New Hampshire Avenue (north, only
        # into the ring), a slip lane and a footway, and leaves west on P Street.
        ring = ringed(
            road("Dupont Circle Northwest", 3, 240, 45, 300),
            [(80.0, "road", "secondary", "both"), (60.0, "turn_channel", "secondary", "both")],
            [(0.0, "road", "secondary", "backward"), (20.0, "footway", None, "none")],
            [(330.0, "road", "secondary", "forward")],
        )
        return [
            flat(
                road("Massachusetts Avenue Northwest", 3, 600, 0, 0),
                ring,
                road("P Street Northwest", 3, 600, 270, 270),
            )
        ]

    def test_the_way_off_says_its_exit(self):
        entries = d.describe(self.legs())
        off = entries[-1]
        assert off["turn"]["exit"] == {"number": 3, "circle": "Dupont Circle Northwest"}
        assert (
            ": Take the 3rd exit onto P Street Northwest at Dupont Circle Northwest,"
            in (off["text"])
        )
        assert off["turn"]["shape"] == {"out": -90, "others": [80, -30], "ring": "right"}

    def test_a_small_circle_folded_in_still_says_its_exit(self):
        legs = self.legs()
        small = [a for a in legs[0] if not a.roundabout]
        ring = [a for a in legs[0] if a.roundabout][:2]
        ring = [replace(a, metres=30.0) for a in ring]
        legs = [small[:10] + ring + small[10:]]
        entries = d.describe(legs)
        assert [e["street"] for e in entries] == [
            "Massachusetts Avenue Northwest",
            "P Street Northwest",
        ]
        assert entries[1]["turn"]["exit"]["number"] == 2
        assert entries[1]["turn"]["shape"]["ring"] == "right"

    def test_an_unnamed_roundabout_is_the_roundabout(self):
        ring = ringed(road(None, 2, 60, 300, 330))
        entries = d.describe(
            [flat(road("A Street", 2, 600, 0, 0), ring, road("B Street", 2, 600, 270, 270))]
        )
        assert ": Take the 1st exit onto B Street at the roundabout," in entries[-1]["text"]
        assert entries[-1]["turn"]["shape"]["ring"] == "left"

    @staticmethod
    def small_ring(out, passed):
        # An unnamed ring of 80 m (under TINY_M, so folded into the street before it),
        # the same street in and out.
        ring = ringed(
            [
                d.Atom(40.0, "2", "none", (), "road", 45, 0),
                d.Atom(40.0, "2", "none", (), "road", 0, 300),
            ],
            [(heading, "road", None, "both") for heading in passed],
        )
        legs = [
            flat(
                road("Grosvenor Lane", 2, 600, 0, 0), ring, road("Grosvenor Lane", 2, 600, out, out)
            )
        ]
        return d.describe_both(legs)

    def test_a_small_ring_on_one_street_still_says_its_exit(self):
        full, overview = self.small_ring(270, (90.0, 0.0))
        for entries in (full, overview):
            off = entries[-1]
            assert off["turn"]["exit"] == {"number": 3, "circle": None}
            assert off["turn"]["movement"] == "left"
            assert "stay" not in off["turn"]
            assert ": Take the 3rd exit onto Grosvenor Lane at the roundabout," in off["text"]

    def test_straight_across_a_small_ring_on_one_street_is_a_turn_the_ride_cues(self):
        full, _overview = self.small_ring(0, (90.0,))
        assert full[-1]["turn"]["exit"]["number"] == 2
        assert full[-1]["turn"]["movement"] in d.TURN_WORDS

    def test_ordinals(self):
        assert [d.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22)] == [
            "1st",
            "2nd",
            "3rd",
            "4th",
            "11th",
            "12th",
            "13th",
            "21st",
            "22nd",
        ]

    def test_a_loop_street_named_circle_is_not_a_ring(self):
        # "Oak Circle" by name only: a street, its turns said as turns, no exit counted.
        loop = branched(road("Oak Circle", 2, 60, 90, 0), [(0.0, "road", None, "both")])
        entries = d.describe(
            [flat(road("Elm Street", 2, 600, 0, 0), loop, road("Main Street", 2, 600, 270, 270))]
        )
        assert all("exit" not in (e["turn"] or {}) for e in entries)
        assert "exit" not in entries[-1]["text"]


def bent(atoms, bearing):
    """`atoms` with each piece's own unwrapped bearing (`Atom.bearing`)."""
    return [replace(atom, bearing=bearing) for atom in atoms]


class TestHairpins:
    """The owner, 2026-10-20, by Veirs Mill Road at Rock Creek: "This is a right turn up
    onto a bridge". Valhalla's headings, each over the first or last 30 m or so of an
    edge, put a ramp that curls round to the right a little past straight back: read
    alone, a left. Past HAIRPIN_DEG the side is the one the route's own line turns to."""

    @staticmethod
    def hairpin(line_turn, h_out=190.0):
        return d.describe(
            [
                flat(
                    bent(road("Veirs Mill Road bike lane", 1, 400, 0, 0, "path", "cycleway"), 0),
                    bent(
                        road("Rock Creek Trl", 1, 400, h_out, h_out, "path", "cycleway"),
                        line_turn,
                    ),
                )
            ]
        )

    def test_a_hairpin_right_that_the_headings_read_as_a_left_is_a_right(self):
        # Headings: north, then 190 (a turn of -170). The line set off east (+90).
        entries = self.hairpin(90.0)
        assert entries[1]["turn"]["movement"] == "right"
        assert "Right onto Rock Creek Trl," in entries[1]["text"]

    def test_never_a_turn_of_more_than_240(self):
        before = d.Atom(10, "1", "none", heading_out=0, bearing=0)
        # Headings -125, a line of +300: +235 is the most it may read.
        assert d.turn_between(
            before, d.Atom(10, "1", "none", heading_in=235, bearing=300)
        ) == pytest.approx(235)
        assert d.turn_between(
            before, d.Atom(10, "1", "none", heading_in=125, bearing=300)
        ) == pytest.approx(125)

    def test_a_hairpin_left_stays_a_left(self):
        entries = self.hairpin(-90.0)
        assert entries[1]["turn"]["movement"] == "left"

    def test_without_the_line_the_headings_decide(self):
        legs = [
            flat(
                road("A Trail", 1, 400, 0, 0, "path", "cycleway"),
                road("B Trail", 1, 400, 190, 190, "path", "cycleway"),
            )
        ]
        assert d.describe(legs)[1]["turn"]["movement"] == "left"

    def test_an_ordinary_turn_never_reads_the_line(self):
        # A right of 90 by the headings stays a right even where the line wobbles.
        assert d.turn_between(
            d.Atom(10, "1", "none", heading_out=0, bearing=0),
            d.Atom(10, "1", "none", heading_in=90, bearing=-80),
        ) == pytest.approx(90)

    def test_the_turn_is_read_on_the_lines_side(self):
        before = d.Atom(10, "1", "none", heading_out=0, bearing=0)
        assert d.turn_between(before, d.Atom(10, "1", "none", heading_in=190, bearing=90)) == (
            pytest.approx(190)
        )
        assert d.turn_between(before, d.Atom(10, "1", "none", heading_in=170, bearing=-90)) == (
            pytest.approx(-190)
        )

    def test_a_hairpin_at_a_fork_is_said_on_the_lines_side_too(self):
        legs = [
            flat(
                bent(road("Rock Creek Trail", 1, 400, 0, 0, "path", "cycleway"), 0),
                bent(
                    forked(road("Rock Creek Trail", 1, 400, 190, 190, "path", "cycleway"), "left"),
                    100,
                ),
            )
        ]
        entries = d.describe(legs)
        assert entries[1]["turn"]["movement"] == "right"
        assert "Right to stay on Rock Creek Trail," in entries[1]["text"]

    def test_a_hairpin_drawn_the_other_way_keeps_the_plain_arrow(self):
        legs = [
            flat(
                bent(road("A Trail", 1, 400, 0, 0, "path", "cycleway"), 0),
                [
                    replace(
                        atom,
                        bearing=90,
                        others=((60, "footway", "both"), (300, "footway", "both"))
                        if i == 0
                        else None,
                    )
                    for i, atom in enumerate(road("B Trail", 1, 400, 190, 190, "path", "cycleway"))
                ],
            )
        ]
        turn = d.describe(legs)[1]["turn"]
        assert turn["movement"] == "right"
        assert "shape" not in turn


class TestLeaningForks:
    """The owner, 2026-10-20, on Rock Creek Trail by Norbeck Road: "It missed a trail
    fork". A Y whose branches each lean well off straight is still a fork."""

    def test_a_y_of_two_leaning_branches_is_a_fork(self):
        assert d.fork_movement(0, 300, [(60, "path", "both")], trail=True) == "bear_left"
        assert d.fork_movement(0, 60, [(300, "cycleway", "both")], trail=True) == "bear_right"

    def test_a_branch_well_past_the_routes_own_bend_is_none(self):
        # The route bends 30 left, a branch 70 right: the route is plainly the way on.
        assert d.fork_movement(0, 330, [(70, "path", "both")], trail=True) is None

    def test_a_t_on_a_trail_is_a_turn_to_stay_on_it(self):
        assert d.fork_movement(0, 270, [(90, "path", "both")], trail=True) == "left"

    def test_a_sidewalk_or_a_road_is_no_leaning_choice(self):
        assert d.fork_movement(0, 300, [(60, "sidewalk", "both")], trail=True) is None
        assert d.fork_movement(0, 300, [(60, "road", "both")], trail=True) is None

    def test_off_a_trail_a_leaning_branch_is_no_fork(self):
        # A street curving 50 right with a side street 65 left: no question.
        assert d.fork_movement(0, 50, [(295, "road", "both")]) is None
        # A sidepath bending at a footway.
        assert d.fork_movement(0, 300, [(60, "footway", "both")]) is None

    def test_a_branch_behind_is_never_a_choice(self):
        assert d.fork_movement(0, 240, [(100, "path", "both")], trail=True) is None


class TestCrossings:
    """The owner, on the Needwood Road bike lane at Redland Road: "It
    should have told me to cross the street and turn left". A short path across a road
    between two turns is said as the crossing, not a bear to stay on the path."""

    @staticmethod
    def needwood(events=None, middle_use="cycleway", middle_m=25):
        legs = [
            flat(
                road("Needwood Road bike lane", 1, 400, 0, 0, "path", "cycleway"),
                forked(
                    road("Needwood Road bike lane", 1, middle_m, 30, 30, "path", middle_use),
                    "bear_right",
                ),
                road("Redland Road bike lane", 1, 400, 290, 290, "path", "cycleway"),
            )
        ]
        return d.describe(legs, events)

    def test_a_crossing_between_two_turns_is_said_as_the_crossing(self):
        crossing = event(410, "straight", kind="crossing", names=("redland road",), flagged=False)
        entries = self.needwood([crossing])
        assert entries[1]["turn"]["cross"] == "Redland Road"
        # The junction's control is the crossing's.
        assert "Cross Redland Road at a signal," in entries[1]["text"]
        assert entries[2]["turn"]["movement"] == "left"
        assert "Left onto Redland Road bike lane" in entries[2]["text"]

    def test_a_crosswalk_with_no_event_crosses_the_road(self):
        entries = self.needwood(middle_use="pedestrian_crossing")
        assert entries[1]["turn"]["cross"] == "the road"
        assert "Cross the road," in entries[1]["text"]

    def test_a_crosswalk_with_no_event_is_named_by_the_road_read_across_it(self):
        # The ride simulation, 2026-12-24: "Cross the road" where the router has the name.
        legs = [
            flat(
                road("Needwood Road bike lane", 1, 400, 0, 0, "path", "cycleway"),
                [
                    replace(atom, crossed="Redland Road")
                    for atom in forked(
                        road("", 1, 25, 30, 30, "none", "pedestrian_crossing"), "bear_right"
                    )
                ],
                road("Redland Road bike lane", 1, 400, 290, 290, "path", "cycleway"),
            )
        ]
        assert d.describe(legs, [])[1]["turn"]["cross"] == "Redland Road"

    def test_a_crosswalk_turned_onto_off_a_road_crosses_that_road_so_it_is_the_turns(self):
        # The owner, 2026-12-05, east on Arundel Road (Mount Rainier) onto the path on its
        # north side: "This is a left turn followed by an immediate right". It was "Cross
        # the road" with the straight-across arrow.
        def at_node(part, turn):
            part[0] = replace(part[0], turn=turn, choice=True)
            return part

        legs = [
            flat(
                road("Arundel Road", 2, 100, 62, 62),
                road("", 3, 10, 0, 0, "none", "pedestrian_crossing"),
                road("", 1, 12, 355, 355, "none", "sidewalk"),
                road("", 1, 13, 350, 350, "path", "cycleway"),
                at_node(road("", 1, 345, 62, 62, "path", "cycleway"), 72.0),
            )
        ]
        entries = d.describe(legs, [])
        assert "cross" not in entries[1]["turn"]
        assert entries[1]["turn"]["movement"] == "left"
        assert "Left onto the path" in entries[1]["text"]
        assert entries[2]["turn"]["movement"] == "right"
        assert not any("Cross the road" in text for text in texts(entries))

    def test_without_a_road_crossed_it_is_the_turn(self):
        entries = self.needwood()
        assert "cross" not in entries[1]["turn"]
        assert "Bear right to stay on Needwood Road bike lane," in entries[1]["text"]

    @staticmethod
    def east_west_highway(kink_out=324.0):
        """Rock Creek Trail north across East-West Highway: the map draws the trail 8 m
        east from the crossing's kerb to a sidewalk's corner, then back north-west."""

        def at_node(part, turn):
            part[0] = replace(part[0], turn=turn, choice=True)
            return part

        legs = [
            flat(
                road("Rock Creek Trail", 1, 300, 0, 0, "path", "cycleway"),
                at_node(road("Rock Creek Trail", 1, 20, 10, 10, "path", "cycleway"), 10.0),
                at_node(road("Rock Creek Trail", 1, 8, 70, 70, "path", "cycleway"), 58.0),
                at_node(
                    road("Rock Creek Trail", 1, 400, kink_out, kink_out, "path", "cycleway"),
                    kink_out - 70.0 - (360.0 if kink_out > 180 else 0.0),
                ),
            )
        ]
        crossing = event(
            310, "straight", kind="crossing", names=("east-west highway",), flagged=False
        )
        return d.describe(legs, [crossing])

    def test_a_kink_in_one_path_past_a_crossing_is_one_move(self):
        # The owner, 2026-11-11: "some weird turns". It was "Cross East-West Highway, then
        # bear right onto Rock Creek Trail" and "Left to stay on Rock Creek Trail" 8 m on.
        entries = self.east_west_highway()
        assert len(entries) == 2
        assert entries[1]["turn"]["across"] == "East-west Highway"
        assert entries[1]["turn"]["movement"] == "bear_left"
        assert "Cross East-west Highway at a signal, then bear left" in entries[1]["text"]
        assert not any("Left to stay on" in text for text in texts(entries))

    def test_a_kink_that_turns_past_a_bear_is_still_said(self):
        # Across the two turns a full left (70 -> 260 heading out): a turn the rider makes.
        entries = self.east_west_highway(kink_out=260.0)
        assert len(entries) == 3

    def test_a_dog_leg_whose_turns_cancel_is_still_said(self):
        # Review r1: 10 -> 70 -> 0 across the kink is straight on, as at a fork whose other
        # branch runs on: the crossing and the left are kept, not folded away.
        entries = self.east_west_highway(kink_out=0.0)
        assert len(entries) == 3
        assert "Cross East-west Highway at a signal" in entries[1]["text"]
        assert "Left to stay on Rock Creek Trail" in entries[2]["text"]

    def test_a_long_middle_is_no_crossing(self):
        crossing = event(420, "straight", kind="crossing", names=("redland road",), flagged=False)
        entries = self.needwood([crossing], middle_m=200)
        assert "cross" not in entries[1]["turn"]

    def test_a_left_across_a_road_is_a_crossing_and_the_nearest_event_names_it(self):
        far = event(395, "left", kind="left_across", names=("muncaster mill road",), flagged=False)
        near = event(412, "left", kind="left_across", names=("redland road",), flagged=False)
        assert self.needwood([far, near])[1]["turn"]["cross"] == "Redland Road"

    def test_an_unnamed_road_crossed_is_the_road(self):
        crossing = event(410, "straight", kind="crossing", names=(), flagged=False)
        assert self.needwood([crossing])[1]["turn"]["cross"] == "the road"

    def test_the_road_turned_onto_is_not_the_one_crossed(self):
        onto = event(424, "left", kind="crossing", names=("redland road bike lane",), flagged=False)
        assert "cross" not in self.needwood([onto])[1]["turn"]

    def test_the_road_the_route_was_on_is_not_the_one_crossed(self):
        crossing = event(
            410, "straight", kind="crossing", names=("needwood road bike lane",), flagged=False
        )
        assert "cross" not in self.needwood([crossing])[1]["turn"]


class TestEventsGoToTheirOwnTurn:
    """A junction event is matched to its nearest change of street, not taken by the first
    turn within MATCH_M; and a busy road crossed straight over beside a quiet turn is its
    own entry, not the turn's."""

    @staticmethod
    def q_street(names):
        legs = [
            flat(
                road("Q Street Northwest", 1, 900, 90, 90),
                road("6th Street Northwest", 1, 25, 180, 180),
                road("Rhode Island Avenue Northwest", 3, 600, 90, 90),
            )
        ]
        return d.describe(legs, [event(925, "left", kind="left_onto", names=names)])

    def test_a_jogs_busy_junction_stays_on_its_own_turn(self):
        for names in (("rhode island avenue northwest",), ()):
            entries = self.q_street(names)
            assert entries[1]["severity"] is None
            assert entries[1]["text"].split(": ")[1].startswith("Right onto 6th Street Northwest,")
            assert entries[2]["severity"] == "orange"
            assert (
                "Left onto Rhode Island Avenue Northwest at a signal (Higher stress"
                in (entries[2]["text"])
            )

    def test_a_busy_road_crossed_beside_a_quiet_turn_keeps_its_own_entry(self):
        legs = [flat(road("A Street", 1, 900, 0, 0), road("Elm Street", 1, 600, 90, 90))]
        for at in (880, 920):
            georgia = event(
                at, "straight", severity="red", kind="crossing", names=("georgia avenue",), tier=4
            )
            entries = d.describe(legs, [georgia])
            turn = next(e for e in entries if e["street"] == "Elm Street")
            assert turn["severity"] is None and turn["turn"]["control"] is None
            assert turn["text"].split(": ")[1].startswith("Right onto Elm Street, low stress")
            cross = [e for e in entries if e["kind"] == "junction"]
            assert len(cross) == 1 and cross[0]["severity"] == "red"
            assert "Cross Georgia Avenue (LTS 4) at a signal" in cross[0]["text"]

    def test_a_crossing_of_the_street_turned_onto_is_still_the_turns(self):
        legs = [flat(road("A Street", 1, 900, 0, 0), road("Elm Street", 1, 600, 90, 90))]
        elm = event(905, "straight", kind="crossing", names=("elm street",))
        entries = d.describe(legs, [elm])
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]
        assert entries[1]["turn"]["control"] == "signal"


def turned(atoms, turn, choice=True):
    """`atoms` with the first beginning a traced edge whose line turns `turn` degrees
    there (`Atom.turn`), another rideable way meeting the node where `choice`."""
    return [replace(atoms[0], turn=turn, choice=choice), *atoms[1:]]


class TestClearTurns:
    """The owner, 2026-10-23, on one ride: north on the Metropolitan Branch Trail, where it
    turns left onto its side path along a road, "It missed a clear left turn"; in Takoma,
    a turnaround off the trail onto a short path, "Another sharp turnaround missed". A
    clear turn is said even where the street's name does not change."""

    def test_a_clear_turn_along_one_trail_is_said(self):
        legs = [
            flat(
                road("Metropolitan Branch Trail", 1, 600, 0, 0, "path", "cycleway"),
                turned(
                    road("Metropolitan Branch Trail", 1, 300, 270, 270, "path", "cycleway"),
                    -88,
                ),
            )
        ]
        entries = d.describe(legs)
        assert len(entries) == 2
        assert entries[1]["turn"]["movement"] == "left"
        assert entries[1]["turn"]["stay"] is True
        assert "Left to stay on Metropolitan Branch Trail," in entries[1]["text"]

    def test_a_clear_bear_along_one_trail_is_a_bear(self):
        legs = [
            flat(
                road("A Trail", 1, 600, 0, 0, "path", "cycleway"),
                turned(road("A Trail", 1, 300, 50, 50, "path", "cycleway"), 50),
            )
        ]
        assert d.describe(legs)[1]["turn"]["movement"] == "bear_right"

    def test_a_short_stretch_after_a_clear_turn_is_kept(self):
        legs = [
            flat(
                road("Metropolitan Branch Trail", 1, 600, 0, 0, "path", "cycleway"),
                turned(road("Metropolitan Branch Trail", 1, 60, 270, 270, "path", "cycleway"), -90),
                forked(
                    road("Metropolitan Branch Trail", 1, 400, 0, 0, "path", "cycleway"), "right"
                ),
            )
        ]
        movements = [e["turn"]["movement"] if e["turn"] else None for e in d.describe(legs)]
        assert movements == [None, "left", "right"]

    def test_a_gentle_bend_along_one_trail_is_not_said(self):
        legs = [
            flat(
                road("Sligo Creek Trail", 1, 600, 340, 340, "path", "cycleway"),
                turned(road("Sligo Creek Trail", 1, 300, 305, 305, "path", "cycleway"), -35),
            )
        ]
        assert len(d.describe(legs)) == 1

    def test_a_clear_bend_with_nothing_to_choose_is_not_said(self):
        legs = [
            flat(
                road("A Trail", 1, 600, 0, 0, "path", "cycleway"),
                turned(road("A Trail", 1, 300, 270, 270, "path", "cycleway"), -90, choice=False),
            )
        ]
        assert len(d.describe(legs)) == 1

    def test_a_turnaround_onto_a_short_path_is_said(self):
        # Off the trail, back sharply onto a short path, then right onto a service road.
        legs = [
            flat(
                road("Metropolitan Branch Trail", 1, 800, 225, 225, "path", "cycleway"),
                turned(road(None, 1, 40, 20, 20, "path", "footway"), 155, choice=False),
                road(None, 1, 100, 110, 110, use="service_road"),
                road("Maple Street Northwest", 1, 400, 20, 20),
            )
        ]
        entries = d.describe(legs)
        assert entries[1]["turn"]["movement"] == "right"
        assert entries[1]["street"] == "path"
        assert [e["street"] for e in entries[2:]] == ["service road", "Maple Street Northwest"]

    def test_a_turnaround_along_one_trail_is_said_without_another_way(self):
        legs = [
            flat(
                road("A Trail", 1, 600, 0, 0, "path", "cycleway"),
                turned(road("A Trail", 1, 300, 170, 170, "path", "cycleway"), -165, choice=False),
            )
        ]
        entries = d.describe(legs)
        assert entries[1]["turn"]["movement"] == "left"
        assert "Left to stay on A Trail," in entries[1]["text"]

    def test_a_turn_already_a_fork_keeps_its_movement(self):
        legs = [
            flat(
                road("A Trail", 1, 600, 0, 0, "path", "cycleway"),
                turned(
                    forked(road("A Trail", 1, 300, 330, 330, "path", "cycleway"), "bear_left"),
                    -50,
                ),
            )
        ]
        assert d.describe(legs)[1]["turn"]["movement"] == "bear_left"


def drawn(name, segments, use="cycleway"):
    """One way drawn as its trace's vertices cut it: a piece per (metres, compass bearing),
    the bearings unwrapped along the line (`Atom.bearing`); no node, so no `turn`."""
    return [
        d.Atom(metres, "1", "path", (name,), use, bearing, bearing, bearing=bearing)
        for metres, bearing in segments
    ]


class TestJogAlongOneWay:
    """The owner, 2026-11-16, north on the Metropolitan Branch Trail beside Blair Road: the
    trail steps right then left at Aspen Street in the middle of one way, no node at either
    corner, and Ride said nothing ("This bend didn't show up on the app. It's a common place
    to miss")."""

    def blair(self, middle=23.5, back=-96.0, first=(12.0, 25.0, 31.0, 38.0)):
        # The trail's own vertices (OSM way 1425043937): north-north-west, a corner right
        # drawn over four vertices in 7 m, 23.5 m east, a corner left, then on north.
        bearing = -19.0
        segments = [(150.0, bearing)]
        for turn in first:
            bearing += turn
            segments.append((2.5, bearing))
        segments[-1] = (middle, bearing)
        bearing += back
        segments.append((13.0, bearing))
        segments.append((65.0, bearing - 13.0))
        segments.append((400.0, bearing - 13.0))
        return d.describe([drawn("Metropolitan Branch Trail", segments)])

    def moves(self, entries):
        return [e["turn"]["movement"] if e["turn"] else None for e in entries]

    # The trail's vertices north from Van Buren Street (OSM way 1425043937, as mapped
    # 2025-11-11): the step right is drawn along Aspen Street and back left along Sandy
    # Spring Road, joined to neither, so the router finds no junction at either corner.
    BLAIR_ROAD_MBT = (
        (-77.0148521, 38.9698616),
        (-77.0148969, 38.969941),
        (-77.0156541, 38.9712817),
        (-77.0162002, 38.9722601),
        (-77.016206, 38.9722919),
        (-77.0161962, 38.9723105),
        (-77.0161762, 38.9723202),
        (-77.0158276, 38.9723288),
        (-77.0158551, 38.9724443),
        (-77.0162053, 38.9730086),
        (-77.016216, 38.9730501),
        (-77.016206, 38.9731),
        (-77.0161297, 38.9731813),
    )

    def test_regression_the_blair_road_jog_as_mapped_is_said(self):
        # A regression test (the owner, 2026-11-16: "This was added before and now doesn't.
        # Make this a regression test."): the trail's own line, unwrapped as the trace's.
        points = self.BLAIR_ROAD_MBT
        segments, bearing = [], None
        for a, b in zip(points, points[1:], strict=False):
            compass = geo.bearing_lonlat(a, b)
            turn = 0.0 if bearing is None else (compass - bearing + 540) % 360 - 180
            bearing = compass if bearing is None else bearing + turn
            segments.append((geo.haversine_lonlat(a, b), bearing))
        segments.append((300.0, bearing))
        entries = d.describe([drawn("Metropolitan Branch Trail", segments)])
        assert self.moves(entries) == [None, "right", "left"]
        # Said where the trail turns along Aspen Street, about 0.2 mi on (Ride joins the two).
        assert 0.15 < entries[1]["from_mi"] < 0.25

    def test_a_jog_in_the_middle_of_one_trail_is_said_as_its_two_turns(self):
        entries = self.blair()
        assert self.moves(entries) == [None, "right", "left"]
        assert "Right to stay on Metropolitan Branch Trail" in entries[1]["text"]
        assert "Left to stay on Metropolitan Branch Trail" in entries[2]["text"]
        assert all(e["turn"]["stay"] for e in entries[1:])

    def test_a_single_sharp_bend_with_nothing_to_choose_is_still_not_said(self):
        entries = d.describe([drawn("A Trail", [(300.0, 0.0), (300.0, 90.0)])])
        assert self.moves(entries) == [None]

    def test_two_corners_to_the_same_side_are_not_a_jog(self):
        assert self.moves(self.blair(back=96.0)) == [None]

    def test_gentle_bends_either_way_are_not_a_jog(self):
        assert self.moves(self.blair(back=-40.0, first=(10.0, 15.0, 15.0))) == [None]

    def test_corners_far_apart_are_two_bends_not_a_jog(self):
        assert self.moves(self.blair(middle=80.0)) == [None]

    def test_a_wiggle_shorter_than_a_jog_is_not_said(self):
        assert self.moves(self.blair(middle=8.0)) == [None]

    def test_a_tight_s_bend_is_not_a_jog(self):
        # Two curves meeting, each drawn over vertices 3 m apart: right 90 then left 90 with
        # no straight between. Before: said as right, then left (the v0.27.3 review).
        segments = [(200.0, 0.0)] + [(3.0, 15.0 * k) for k in range(1, 7)]
        segments += [(3.0, 90.0 - 15.0 * k) for k in range(1, 7)] + [(300.0, 0.0)]
        assert self.moves(d.describe([drawn("A Trail", segments)])) == [None]

    def test_corners_that_do_not_come_back_beside_the_line_are_not_a_jog(self):
        # Right 100, a straight 20 m, then left only 65: the way on heads 35 degrees off.
        segments = [(200.0, 0.0), (20.0, 100.0), (300.0, 35.0)]
        assert self.moves(d.describe([drawn("A Trail", segments)])) == [None]

    def test_a_kink_in_the_drawn_line_is_no_corner(self):
        # Out 80 degrees and back over half a metre, then a single real bend 20 m on.
        segments = [(200.0, 0.0), (0.5, 80.0), (20.0, 0.0), (300.0, 70.0)]
        assert self.moves(d.describe([drawn("A Trail", segments)])) == [None]

    def test_a_road_s_bend_is_not_said(self):
        segments = [(200.0, 0.0), (25.0, 70.0), (300.0, 0.0)]
        entries = d.describe(
            [[replace(a, facility="none") for a in drawn("Oak Street", segments, "road")]]
        )
        assert self.moves(entries) == [None]

    def test_a_jog_right_after_a_said_turn_onto_the_trail_is_said(self):
        atoms = drawn("Metropolitan Branch Trail", [(200.0, 0.0), (23.0, 90.0), (300.0, 0.0)])
        atoms[0] = replace(atoms[0], fork="left")
        entries = d.describe([flat(path("Blair Road sidepath", 300, 90), atoms)])
        assert self.moves(entries)[-2:] == ["right", "left"]

    def test_a_long_curve_is_not_a_corner(self):
        # 100 degrees of curve at 10 degrees every 5 m, then back: a winding trail.
        segments = [(200.0, 0.0)]
        segments += [(5.0, 10.0 * (n + 1)) for n in range(10)]
        segments += [(5.0, 100.0 - 10.0 * (n + 1)) for n in range(10)]
        segments.append((300.0, 0.0))
        assert self.moves(d.describe([drawn("A Trail", segments)])) == [None]


class TestClearTurnsOffCircles:
    def test_a_marked_way_off_a_circle_keeps_its_exit(self):
        legs = [
            flat(
                road("A Street", 1, 300, 0, 0),
                [replace(a, roundabout=True) for a in road(None, 1, 40, 90, 270)],
                turned(road("B Street", 1, 300, 230, 230), -130),
            )
        ]
        turn = d.describe(legs)[-1]["turn"]
        assert turn["exit"]["number"] >= 1, turn


class TestCueCheckOnRealRoutes:
    """From the 2026-10-23 check of the clear-turn cues on real routes."""

    def test_a_clear_bend_is_a_bear_to_its_own_side_past_a_sharper_branch(self):
        # Capital Crescent Trail onto the Georgetown Branch Trail: the line bends 50
        # right, a footway goes off 65 right.
        assert d.fork_movement(0, 50, [(65, "footway", "both")], trail=True) == "bear_right"
        assert d.fork_movement(0, 310, [(295, "footway", "both")], trail=True) == "bear_left"
        # A gentler lean is still said against the other branch, and so is a clear one
        # beside a rideable leg further that side (a Y of two right-leaning legs).
        assert d.fork_movement(0, 25, [(40, "path", "both")], trail=True) == "bear_left"
        assert d.fork_movement(0, 50, [(58, "cycleway", "both")], trail=True) == "bear_left"


class TestFarSideTurns:
    """The owner, in Baltimore: "Sometimes the bike lane to turn on is on
    the other side of the road, make it clear both from the arrow and directions to cross
    the road then turn right". A turn onto a path that begins just across a road the route
    goes straight over is said with the crossing."""

    CROSS_ROAD = ((90.0, "road", "secondary", "both"), (270.0, "road", "secondary", "both"))

    @classmethod
    def route(
        cls,
        events=None,
        gap=20.0,
        onto="Saint Paul Street bike lane",
        turn=90.0,
        others=None,
        path_heading=None,
        use="road",
    ):
        heading = path_heading if path_heading is not None else turn % 360
        before = road("Guilford Avenue", 2, 400, 0, 0, use=use)
        across = replace(
            road("Guilford Avenue", 2, gap, 0, 0, use=use)[0],
            others=cls.CROSS_ROAD if others is None else others,
            turn=0.0,
        )
        after = road(onto, 1, 400, heading, heading, "protected", "cycleway")
        after[0] = replace(after[0], others=(), turn=turn)
        return d.describe([flat(before, [across], after)], events)

    def test_a_path_across_the_road_is_cross_then_turn(self):
        entries = self.route()
        turn = entries[1]["turn"]
        assert turn["movement"] == "right"
        assert turn["across"] == "Saint Paul Street"
        assert (
            "Cross Saint Paul Street, then right onto Saint Paul Street bike lane,"
            in entries[1]["text"]
        )
        assert "shape" not in turn

    def test_a_shared_path_across_the_road_is_crossed_by_its_street(self):
        """A path named for the street it is beside (`facility.sidepath_name`, 2026-11-03:
        "path beside Saint Paul Street") still names the street crossed."""
        entries = self.route(onto="path beside Saint Paul Street")
        assert entries[1]["turn"]["across"] == "Saint Paul Street"
        assert (
            "Cross Saint Paul Street, then right onto the path beside Saint Paul Street,"
            in entries[1]["text"]
        )

    def test_a_shared_sidewalk_across_the_road_is_crossed_by_its_street(self):
        entries = self.route(onto="sidewalk beside Saint Paul Street")
        assert entries[1]["turn"]["across"] == "Saint Paul Street"
        assert (
            "Cross Saint Paul Street, then right onto the sidewalk beside Saint Paul Street,"
            in entries[1]["text"]
        )

    def test_a_left_is_said_the_same_way(self):
        entries = self.route(onto="Saint Paul Street bike lane", turn=-90.0)
        assert entries[1]["turn"]["movement"] == "left"
        assert "Cross Saint Paul Street, then left onto" in entries[1]["text"]

    def test_the_crossing_event_names_the_road_and_is_said_with_the_turn(self):
        crossing = event(400, "straight", kind="crossing", names=("east mount royal avenue",))
        entries = self.route([crossing], onto="Maryland Avenue Cycle Track")
        assert entries[1]["turn"]["across"] == "East Mount Royal Avenue"
        said = entries[1]["text"].split(": ", 1)[1]
        assert said.startswith(
            "Cross East Mount Royal Avenue at a signal (Higher stress junction),"
        )
        assert ", then right onto Maryland Avenue Cycle Track," in said
        # No entry of its own for the crossing.
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]

    def test_a_path_with_no_street_name_crosses_the_road(self):
        assert self.route(onto="Jones Falls Trail")[1]["turn"]["across"] == "the road"
        # A track mapped with its street's name is on that street; a trail's name is no street.
        track = self.route(onto="G Street Northwest Cycletrack")[1]["turn"]
        assert track["across"] == "G Street Northwest"
        assert self.route(onto="Anacostia Cycleway")[1]["turn"]["across"] == "the road"

    def test_a_path_on_the_near_side_is_the_plain_turn(self):
        # The road is met at the turn itself, not crossed before it.
        entries = self.route(gap=2.0)
        assert "across" not in entries[1]["turn"]
        assert "Right onto Saint Paul Street bike lane" in entries[1]["text"]

    def test_too_far_past_the_road_is_the_plain_turn(self):
        assert "across" not in self.route(gap=60.0)[1]["turn"]

    def test_off_a_path_alongside_the_road_the_turn_in_is_kept_for_the_arrow(self):
        # The owner, at West Basin Drive: "Left across road then right". On
        # the path beside the road, left over it, right onto the far side's cycletrack.
        before = road("path beside West Basin Drive Southwest", 1, 400, 90, 90, "path", "cycleway")
        bend = replace(road("", 1, 8, 0, 0, "path", "cycleway")[0], others=(), turn=-90.0)
        across = replace(
            road("", 1, 12, 0, 0, "path", "cycleway")[0], others=self.CROSS_ROAD, turn=0.0
        )
        after = road("West Basin Drive SW Cycletrack", 1, 400, 90, 90, "protected", "cycleway")
        after[0] = replace(after[0], others=(), turn=90.0)
        entries = d.describe([flat(before, [bend, across], after)])
        turn = [e["turn"] for e in entries if (e.get("turn") or {}).get("across")][0]
        assert turn["movement"] == "right"
        assert turn["across_from"] == "left"

    def test_off_a_path_alongside_on_the_left_the_turn_in_is_a_right(self):
        # Mirrored: west on the path beside the road, right over it, left onto the far side.
        before = road("path beside A Road", 1, 400, 270, 270, "path", "cycleway")
        bend = replace(road("", 1, 8, 0, 0, "path", "cycleway")[0], others=(), turn=90.0)
        across = replace(
            road("", 1, 12, 0, 0, "path", "cycleway")[0], others=self.CROSS_ROAD, turn=0.0
        )
        after = road("A Road Cycletrack", 1, 400, 270, 270, "protected", "cycleway")
        after[0] = replace(after[0], others=(), turn=-90.0)
        entries = d.describe([flat(before, [bend, across], after)])
        turn = [e["turn"] for e in entries if (e.get("turn") or {}).get("across")][0]
        assert (turn["movement"], turn["across_from"]) == ("left", "right")

    def test_a_slight_bend_onto_the_crossing_is_no_turn_in(self):
        # 35 degrees off: past the straight run's limit, short of a turn off a way alongside.
        before = road("path beside A Road", 1, 400, 35, 35, "path", "cycleway")
        bend = replace(road("", 1, 8, 0, 0, "path", "cycleway")[0], others=(), turn=-35.0)
        across = replace(
            road("", 1, 12, 0, 0, "path", "cycleway")[0], others=self.CROSS_ROAD, turn=0.0
        )
        after = road("A Road Cycletrack", 1, 400, 90, 90, "protected", "cycleway")
        after[0] = replace(after[0], others=(), turn=90.0)
        entries = d.describe([flat(before, [bend, across], after)])
        turns = [e["turn"] for e in entries if (e.get("turn") or {}).get("across")]
        assert turns and "across_from" not in turns[0]

    def test_straight_over_the_road_has_no_turn_in(self):
        assert "across_from" not in self.route()[1]["turn"]

    def test_a_road_not_alongside_the_path_is_no_crossing(self):
        # A road crossed at a slant, the path square off the route: not the path's road.
        slant = ((50.0, "road", "secondary", "both"), (230.0, "road", "secondary", "both"))
        assert "across" not in self.route(others=slant)[1]["turn"]

    def test_a_footway_crossed_is_no_road(self):
        footway = ((90.0, "footway", None, "none"), (270.0, "footway", None, "none"))
        assert "across" not in self.route(others=footway)[1]["turn"]

    def test_a_turn_onto_a_road_is_not_changed(self):
        before = road("Guilford Avenue", 2, 400, 0, 0)
        across = replace(road("Guilford Avenue", 2, 20, 0, 0)[0], others=self.CROSS_ROAD, turn=0.0)
        after = road("Saint Paul Street", 2, 400, 90, 90)
        after[0] = replace(after[0], others=(), turn=90.0)
        entries = d.describe([flat(before, [across], after)])
        assert "across" not in entries[1]["turn"]

    def test_from_a_path_across_the_road(self):
        # On the avenue's own side path, over the crossing, then right onto the far one.
        entries = self.route(use="cycleway")
        assert entries[1]["turn"]["across"] == "Saint Paul Street"

    def test_over_a_crosswalk_folded_into_the_turn(self):
        # Off the avenue onto its crosswalk, over the road at its middle, then right onto the
        # far side path: the crosswalk is a stretch too short to say, folded either way.
        before = road("Guilford Avenue", 2, 400, 0, 0)
        walk_on = replace(
            d.Atom(10.0, "1", "none", (), "pedestrian_crossing", 0, 0), others=(), turn=0.0
        )
        middle = replace(walk_on, others=self.CROSS_ROAD)
        after = road("Saint Paul Street bike lane", 1, 600, 90, 90, "protected", "cycleway")
        after[0] = replace(after[0], others=(), turn=90.0)
        entries = d.describe([flat(before, [walk_on, middle], after)])
        turned = [e for e in entries if e.get("turn")]
        assert len(turned) == 1
        assert turned[0]["turn"]["across"] == "Saint Paul Street"
        assert turned[0]["turn"]["movement"] == "right"
        # Said where the route leaves the avenue or at the turn, never past it.
        assert 400 <= turned[0]["from_m"] <= 420

    def test_a_road_on_the_other_side_only_is_no_crossing(self):
        # A side street meets from the left; the path turned right onto is on the near side.
        left_only = ((270.0, "road", "residential", "both"),)
        assert "across" not in self.route(others=left_only)[1]["turn"]

    def test_a_turn_short_of_the_road_is_not_said_as_the_crossing(self):
        # Bear right onto a side path short of the road, over it, then right onto a path
        # that runs on as one stretch with it: the bear is not the far side turn.
        before = road("Guilford Avenue", 2, 400, 0, 0)
        side = road("", 1, 15, 40, 40, "path", "cycleway")
        side[0] = replace(side[0], others=(), turn=40.0)
        across = replace(
            road("", 1, 20, 0, 0, "path", "cycleway")[0], others=self.CROSS_ROAD, turn=-40.0
        )
        after = road("", 1, 400, 90, 90, "path", "cycleway")
        after[0] = replace(after[0], others=(), turn=90.0)
        entries = d.describe([flat(before, side, [across], after)])
        assert all("across" not in (e.get("turn") or {}) for e in entries)

    def test_a_curve_between_the_road_and_the_turn_is_no_crossing(self):
        before = road("Guilford Avenue", 2, 400, 0, 0)
        across = replace(
            road("Guilford Avenue", 2, 10, 0, 0)[0], others=self.CROSS_ROAD, turn=0.0, bearing=0.0
        )
        curve = replace(road("Guilford Avenue", 2, 10, 0, 0)[0], bearing=60.0)
        after = road("Saint Paul Street bike lane", 1, 400, 90, 90, "protected", "cycleway")
        after[0] = replace(after[0], others=(), turn=90.0, bearing=90.0)
        entries = d.describe([flat(before, [across, curve], after)])
        assert "across" not in entries[1]["turn"]

    def test_the_crossing_and_the_turn_each_say_their_own_control(self):
        crossing = event(400, "straight", kind="crossing", names=("east mount royal avenue",))
        at_turn = event(
            420, "right", Control.STOP, None, kind="right_onto", flagged=False, names=("x",)
        )
        entries = self.route([crossing, at_turn])
        said = entries[1]["text"].split(": ", 1)[1]
        assert said.startswith(
            "Cross East Mount Royal Avenue at a signal (Higher stress junction), then right onto"
        )
        assert "bike lane at a stop sign," in said
        # The crossing is not said again as an entry of its own.
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]


class TestOneStreetsTwoSides:
    """West Pratt Street becomes East Pratt Street, C Street Northwest becomes C Street
    Northeast, straight on: one street, so no "Continue onto" (round-1 D12). North and
    South Avenue, and North and South Capitol Street, are two streets."""

    @staticmethod
    def ride(a, b, events=None, b_tier=2):
        legs = [flat(road(a, 2, 600, 90, 90), road(b, b_tier, 600, 90, 90))]
        return d.describe(legs, events)

    @pytest.mark.parametrize(
        "a, b",
        [
            ("West Pratt Street", "East Pratt Street"),
            ("C Street Northwest", "C Street Northeast"),
            ("North Charles Street", "South Charles Street"),
            ("1st Street NW", "1st Street SW"),
        ],
    )
    def test_the_other_side_of_one_street_is_no_turn(self, a, b):
        entries = self.ride(a, b)
        assert [(e["street"], e["turn"]) for e in entries] == [(a, None), (b, None)]
        assert entries[1]["text"].split(": ")[1].startswith(f"Continue on {b},")

    @pytest.mark.parametrize(
        "a, b",
        [
            ("North Avenue", "South Avenue"),
            ("North Capitol Street", "South Capitol Street"),
            ("North Carolina Avenue Southeast", "South Carolina Avenue Southeast"),
            ("Light Street", "Charles Street"),
        ],
    )
    def test_two_streets_are_still_said(self, a, b):
        entries = self.ride(a, b)
        assert entries[1]["turn"]["movement"] == "straight"
        assert entries[1]["text"].split(": ")[1].startswith(f"Continue onto {b},")

    def test_a_turn_onto_the_other_side_is_still_said(self):
        legs = [
            flat(road("West Pratt Street", 2, 600, 90, 90), road("East Pratt Street", 2, 600, 0, 0))
        ]
        entries = d.describe(legs)
        assert entries[1]["turn"]["movement"] == "left"

    def test_a_flagged_junction_there_is_still_its_own_entry(self):
        crossing = event(600, "straight", kind="crossing", names=("charles street",))
        entries = self.ride("West Pratt Street", "East Pratt Street", [crossing])
        assert [e["kind"] for e in entries] == ["stretch", "stretch", "junction"]
        assert entries[1]["turn"] is None
        assert entries[2]["text"].startswith("At 0.4 mi (0.6 km): Cross Charles Street (LTS 3)")


class TestCrosswalkStubsOnASidePath:
    """r7, E-bike, Naples to Bonita Springs: 5 mi of the path beside Vanderbilt Drive read as
    about 60 entries, "Continue onto unnamed road, busy road (LTS 3)" for 13 to 35 m between
    each two stretches of the path."""

    PATH = "path beside Vanderbilt Drive"

    @classmethod
    def legs(cls, stub=None, stubs=3, after_tier=2):
        stub = stub or road("", 3, 15, 0, 0, "none", "pedestrian_crossing")
        atoms = road(cls.PATH, 2, 400, 0, 0, "path", "footway")
        for _ in range(stubs):
            atoms = atoms + stub + road(cls.PATH, after_tier, 400, 0, 0, "path", "footway")
        return [flat(atoms)]

    def test_the_stubs_are_said_with_the_path_and_counted(self):
        full, short = d.describe_both(self.legs())
        assert [e["street"] for e in full] == [self.PATH]
        assert [e["street"] for e in short] == [self.PATH]
        assert full[0]["to_m"] == 4 * 400 + 3 * 15
        assert full[0]["tier"] == 2 and full[0]["crossing_stubs"] == 3
        assert "unnamed road" not in full[0]["text"]

    def test_a_path_with_none_carries_no_count(self):
        full = d.describe([flat(road(self.PATH, 2, 400, 0, 0, "path", "footway"))])
        assert "crossing_stubs" not in full[0]

    def test_a_flagged_junction_on_one_keeps_it_apart(self):
        crossing = event(407, "straight", kind="crossing")
        full = d.describe(self.legs(stubs=1), [crossing])
        assert [e["street"] for e in full if e["kind"] == "stretch"] == [
            self.PATH,
            "unnamed road",
            self.PATH,
        ]

    def test_a_longer_piece_of_road_is_not_a_stub(self):
        longer = road("", 3, 80, 0, 0, "none", "pedestrian_crossing")
        full = d.describe(self.legs(stub=longer, stubs=1))
        assert [e["street"] for e in full] == [self.PATH, "unnamed road", self.PATH]

    def test_a_road_ridden_between_is_not_a_stub(self):
        ridden = road("", 3, 15, 0, 0, "none", "road")
        full = d.describe(self.legs(stub=ridden, stubs=1))
        assert [e["street"] for e in full] == [self.PATH, "unnamed road", self.PATH]

    def test_a_turn_through_one_keeps_it_apart(self):
        turned = road("", 3, 15, 90, 90, "none", "pedestrian_crossing")
        full = d.describe(self.legs(stub=turned, stubs=1))
        assert "unnamed road" in [e["street"] for e in full]

    def test_a_walk_on_one_keeps_it_apart(self):
        full = d.describe(self.legs(stubs=1), walks=[(395.0, 420.0)])
        assert "unnamed road" in [e["street"] for e in full if e["kind"] == "stretch"]

    def test_the_count_passes_the_response_schema(self):
        from core.api import DescriptionEntryOut

        entry = d.describe(self.legs())[0]
        assert DescriptionEntryOut.model_validate(entry).model_dump()["crossing_stubs"] == 3


class TestUnnamedBridgesOnATrail:
    """Round-1 D11: an unnamed 91-402 m bridge or underpass between two stretches of one
    trail read "Continue onto the path", then "Continue onto Capital Crescent Trail"."""

    TRAIL = "Capital Crescent Trail"

    @classmethod
    def legs(cls, metres=150, tier=1, middle=None, after=None):
        middle = middle or road("", tier, metres, 90, 90, "path", "cycleway")
        after = after or road(cls.TRAIL, 1, 800, 90, 90, "path", "cycleway")
        return [flat(road(cls.TRAIL, 1, 800, 90, 90, "path", "cycleway"), middle, after)]

    @pytest.mark.parametrize("metres", [150, 300])
    def test_a_short_unnamed_bridge_takes_the_trails_name(self, metres):
        full, short = d.describe_both(self.legs(metres))
        assert [e["street"] for e in full] == [self.TRAIL]
        assert [e["street"] for e in short] == [self.TRAIL]
        assert full[0]["to_m"] == 1600 + metres

    def test_a_name_from_the_trails_relation_stays_one(self):
        full, _short = d.describe_both(self.legs(), relation_names=frozenset({self.TRAIL.lower()}))
        assert [(e["street"], e["relation_name"]) for e in full] == [(self.TRAIL, True)]

    def test_a_quarter_mile_or_more_is_still_its_own_stretch(self):
        full = d.describe(self.legs(500))
        assert [e["street"] for e in full] == [self.TRAIL, "path", self.TRAIL]

    def test_a_flagged_crossing_on_it_keeps_it_apart(self):
        crossing = event(870, "straight", kind="crossing")
        full = d.describe(self.legs(), [crossing])
        assert [e["street"] for e in full if e["kind"] == "stretch"] == [
            self.TRAIL,
            "path",
            self.TRAIL,
        ]

    def test_a_walk_on_it_keeps_it_apart(self):
        full = d.describe(self.legs(), walks=[(850.0, 870.0)])
        assert [e["street"] for e in full if e["kind"] == "stretch"] == [
            self.TRAIL,
            "path",
            self.TRAIL,
        ]

    def test_a_fork_onto_it_keeps_it_apart(self):
        middle = forked(road("", 1, 150, 90, 90, "path", "cycleway"), "bear_right")
        full = d.describe(self.legs(middle=middle))
        assert [e["street"] for e in full] == [self.TRAIL, "path", self.TRAIL]

    def test_a_new_tier_on_it_keeps_it_apart(self):
        full = d.describe(self.legs(tier=2))
        assert [e["street"] for e in full] == [self.TRAIL, "path", self.TRAIL]

    def test_a_turn_onto_it_keeps_it_apart(self):
        middle = road("", 1, 150, 180, 180, "path", "cycleway")
        after = road(self.TRAIL, 1, 800, 180, 180, "path", "cycleway")
        full = d.describe(self.legs(middle=middle, after=after))
        assert [e["street"] for e in full] == [self.TRAIL, "path", self.TRAIL]

    def test_an_unnamed_road_or_service_way_is_never_named_so(self):
        for use in ("road", "service_road"):
            legs = [
                flat(
                    road("Beach Drive", 1, 800, 90, 90),
                    road("", 1, 150, 90, 90, use=use),
                    road("Beach Drive", 1, 800, 90, 90),
                )
            ]
            assert len(d.describe(legs)) == 3, use

    def test_another_trail_after_it_is_not_this_one(self):
        after = road("Rock Creek Trail", 1, 800, 90, 90, "path", "cycleway")
        full = d.describe(self.legs(after=after))
        assert [e["street"] for e in full] == [self.TRAIL, "path", "Rock Creek Trail"]


class TestThePathToATrail:
    """Round-2 D21: "Right onto the path" at a junction where several paths meet does not
    say which. An unnamed path that leads to another named trail is said with it; the
    path's own name (`street`, `onto`) stays "path"."""

    @staticmethod
    def legs(metres=150, after="Rock Creek Trail", before="Capital Crescent Trail"):
        return [
            flat(
                road(before, 1, 1500, 90, 90, "path", "cycleway"),
                road("", 1, metres, 180, 180, "path", "cycleway"),
                road(after, 1, 1500, 90, 90, "path", "cycleway"),
            )
        ]

    def test_the_turn_onto_the_path_names_the_trail_it_leads_to(self):
        full, short = d.describe_both(self.legs())
        turn = full[1]["turn"]
        assert (full[1]["street"], turn["onto"], turn["toward"]) == (
            "path",
            "path",
            "Rock Creek Trail",
        )
        assert (
            full[1]["text"]
            .split(": ")[1]
            .startswith("Right onto the path to Rock Creek Trail, traffic-free.")
        )
        assert full[2]["text"].split(": ")[1].startswith("Left onto Rock Creek Trail,")
        # The overview merges the path into the trail before, whose ", then ..." names it.
        assert all("toward" not in (e["turn"] or {}) for e in short)

    def test_a_path_of_its_own_in_the_overview_says_it_too(self):
        legs = [
            flat(
                road("Capital Crescent Trail", 1, 1500, 90, 90, "path", "cycleway"),
                road("", 3, 150, 180, 180, "path", "cycleway"),
                road("Rock Creek Trail", 1, 1500, 90, 90, "path", "cycleway"),
            )
        ]
        _full, short = d.describe_both(legs)
        said = [e for e in short if (e["turn"] or {}).get("toward")]
        assert len(said) == 1 and "Right onto the path to Rock Creek Trail" in said[0]["text"]

    def test_in_spanish(self):
        from routemaker.lang import speaking

        with speaking("es"):
            text = d.describe(self.legs())[1]["text"]
        assert "Gire a la derecha hacia el sendero que lleva a Rock Creek Trail, sin tráfico." in (
            text
        )

    @pytest.mark.parametrize("metres", [95, 500])
    def test_a_path_joined_as_a_jog_or_a_way_of_its_own_is_not(self, metres):
        entries = d.describe(self.legs(metres))
        assert all("toward" not in (e["turn"] or {}) for e in entries)
        assert "path to" not in " ".join(texts(entries))

    def test_back_onto_the_same_trail_is_not(self):
        entries = d.describe(self.legs(after="Capital Crescent Trail"))
        assert all("toward" not in (e["turn"] or {}) for e in entries)

    def test_onto_a_street_is_not(self):
        legs = [
            flat(
                road("Capital Crescent Trail", 1, 1500, 90, 90, "path", "cycleway"),
                road("", 1, 150, 180, 180, "path", "cycleway"),
                road("River Road", 2, 1500, 90, 90),
            )
        ]
        assert all("toward" not in (e["turn"] or {}) for e in d.describe(legs))


class TestAWalkAtATurn:
    """Round-3 audit D32: a walk that begins where a turn's stretch begins is listed (and so
    cued in Ride) before it, whichever way the float noise of the two sums falls."""

    @staticmethod
    def legs():
        return [
            flat(
                road("A Street", 1, 420, 0, 0),
                road("Georgia Avenue", 3, 150, 90, 90),
                road("B Street", 1, 400, 0, 0),
            )
        ]

    def kinds(self, walk_from):
        entries = d.describe(self.legs(), walks=[(walk_from, walk_from + 150.0)])
        return [(e["kind"], e["street"]) for e in entries]

    WALK_FIRST = [
        ("stretch", "A Street"),
        ("walk", None),
        ("stretch", "Georgia Avenue"),
        ("stretch", "B Street"),
    ]

    def test_an_exact_tie_puts_the_walk_first(self):
        assert self.kinds(420.0) == self.WALK_FIRST

    def test_a_walk_a_hair_after_the_turn_is_still_first(self):
        assert self.kinds(420.0 + 1e-9) == self.WALK_FIRST

    def test_a_walk_a_hair_before_the_turn_is_still_first(self):
        assert self.kinds(420.0 - 1e-9) == self.WALK_FIRST

    def test_a_walk_clearly_after_the_turn_stays_after_it(self):
        assert self.kinds(425.0) == [
            ("stretch", "A Street"),
            ("stretch", "Georgia Avenue"),
            ("walk", None),
            ("stretch", "B Street"),
        ]

    def test_a_stop_at_the_same_spot_is_still_said_before_the_walk(self):
        legs = [road("A Street", 1, 420, 0, 0), road("Georgia Avenue", 3, 150, 90, 90)]
        entries = d.describe(legs, walks=[(420.0 + 1e-9, 570.0)])
        assert [e["kind"] for e in entries] == ["stretch", "via", "walk", "stretch"]


class TestViaPointsRiddenThrough:
    """Round-3 audit D29: a via point (`through`) is ridden through, so a turn at it, or a
    few metres either side of it, is said as anywhere else; its entry says "Via point at";
    the stops are numbered among themselves. A stop keeps the old rules (`TestVias`)."""

    TURN = "0.3 to 0.6 mi (0.5 to 1.0 km): Right onto Georgia Avenue, busy road (LTS 3)."

    def test_a_via_on_the_corner_keeps_the_turn(self):
        legs = [road("A Street", 1, 500, 0, 0), road("Georgia Avenue", 3, 500, 90, 90)]
        assert texts(d.describe(legs, through={1})) == [
            "0.0 to 0.3 mi (0.0 to 0.5 km): A Street, low stress (LTS 1).",
            "Via point at 0.3 mi (0.5 km).",
            self.TURN,
        ]

    def test_a_via_20_m_before_the_corner_keeps_the_turn(self):
        legs = [
            road("A Street", 1, 480, 0, 0),
            flat(road("A Street", 1, 20, 0, 0), road("Georgia Avenue", 3, 500, 90, 90)),
        ]
        entries = d.describe(legs, through={1})
        assert self.TURN in texts(entries)
        assert [e["kind"] for e in entries] == ["stretch", "via", "stretch"]

    def test_a_via_10_m_after_the_corner_keeps_the_turn(self):
        legs = [
            flat(road("A Street", 1, 500, 0, 0), road("Georgia Avenue", 3, 10, 90, 90)),
            road("Georgia Avenue", 3, 490, 90, 90),
        ]
        entries = d.describe(legs, through={1})
        assert self.TURN in texts(entries)
        via = [e for e in entries if e["kind"] == "via"]
        assert [(v["via"], v["from_m"]) for v in via] == [(1, 510)]

    def test_a_stop_on_the_corner_still_claims_no_turn(self):
        legs = [road("A Street", 1, 500, 0, 0), road("Georgia Avenue", 3, 500, 90, 90)]
        entries = d.describe(legs)
        assert texts(entries)[1] == "Stop 1 at 0.3 mi (0.5 km)."
        assert entries[2]["turn"] is None

    def test_stops_are_numbered_among_stops_and_every_boundary_keeps_its_entry(self):
        legs = [road("A", 1, 500), road("B", 1, 500, 90, 90), road("C", 1, 500), road("D", 1, 500)]
        vias = [e for e in d.describe(legs, through={2}) if e["kind"] == "via"]
        assert [(v["via"], v["text"]) for v in vias] == [
            (1, "Stop 1 at 0.3 mi (0.5 km)."),
            (2, "Via point at 0.6 mi (1.0 km)."),
            (3, "Stop 2 at 0.9 mi (1.5 km)."),
        ]

    def test_the_overview_keeps_the_via_entry_too(self):
        legs = [road("A Street", 1, 500, 0, 0), road("Georgia Avenue", 3, 500, 90, 90)]
        full, overview = d.describe_both(legs, through={1})
        assert [e["via"] for e in overview if e["kind"] == "via"] == [1]
        assert self.TURN in texts(overview)

    def test_an_untraced_leg_after_a_via_is_still_its_own(self):
        entries = d.describe([road("A", 1, 500), 800.0, road("C", 1, 500)], through={1})
        assert [e["kind"] for e in entries] == ["stretch", "via", "stretch", "via", "stretch"]
        assert entries[1]["text"] == "Via point at 0.3 mi (0.5 km)."
        assert entries[3]["text"] == "Stop 1 at 0.8 mi (1.3 km)."

    def test_a_hairpin_across_a_via_reads_on_the_side_the_line_turns(self):
        # Each leg's bearings are unwrapped along its own trace, the first leg's wound once
        # round (460, compass 100) and the second's begun afresh (190): carried on from
        # the first's, the line turns +90 between them, so the hairpin is a right, as it
        # is read along one leg (550).
        first = road("A Street", 1, 500, 0, 0)
        first = [replace(a, bearing=360.0) for a in first[:-1]] + [
            replace(first[-1], bearing=460.0)
        ]
        second = road("B Street", 1, 500, 190, 190)
        one = d.describe([flat(first, [replace(a, bearing=550.0) for a in second])])
        two = d.describe([first, [replace(a, bearing=190.0) for a in second]], through={1})
        movements = [[e["turn"]["movement"] for e in x if e["turn"]] for x in (one, two)]
        assert movements == [["right"], ["right"]]

    def test_in_spanish(self):
        from routemaker.lang import speaking

        legs = [road("A Street", 1, 500, 0, 0), road("Georgia Avenue", 3, 500, 90, 90)]
        with speaking("es"):
            said = texts(d.describe(legs, through={1}))
        assert said[1] == "Punto de paso en 0.3 mi (0.5 km)."
        assert said[2].startswith("0.3 a 0.6 mi (0.5 a 1.0 km): Gire a la derecha hacia Georgia")


def retraced(atoms, turn=-180.0):
    """`atoms` with the first beginning back over the points the route came in on, on the
    same way (`Atom.retrace`), its line turning `turn` degrees there."""
    return [replace(atoms[0], turn=turn, retrace=True, choice=False), *atoms[1:]]


def sligo(metres=600, heading=0):
    return road("Sligo Creek Trail", 1, metres, heading, heading, "path", "cycleway")


class TestUTurns:
    """Round-3 audit D31: a true retrace on the way itself (a dead end, a via point on a spur)
    is "Make a U-turn on ...", and is said even right after a via point or a stop; a
    switchback stays "Left to stay on" (`TestClearTurns`)."""

    def test_a_dead_end_is_a_u_turn(self):
        entries = d.describe([flat(sligo(), retraced(sligo(600, 180)))])
        assert entries[1]["text"] == (
            "0.4 to 0.7 mi (0.6 to 1.2 km): Make a U-turn on Sligo Creek Trail, traffic-free path."
        )
        assert entries[1]["turn"]["movement"] == "uturn"
        assert "stay" not in entries[1]["turn"]

    def test_either_side_of_straight_back_is_one_u_turn(self):
        entries = d.describe([flat(sligo(), retraced(sligo(600, 180), turn=179.0))])
        assert entries[1]["turn"]["movement"] == "uturn"

    def test_a_sharp_turn_that_does_not_retrace_is_no_u_turn(self):
        # A hairpin as sharp, but on other points: the switchback's wording.
        back = road("A Trail", 1, 300, 180, 180, "path", "cycleway")
        back = [replace(back[0], turn=-179.0, choice=False), *back[1:]]
        entries = d.describe([flat(road("A Trail", 1, 600, 0, 0, "path", "cycleway"), back)])
        assert entries[1]["turn"]["movement"] == "left"
        assert "Left to stay on A Trail," in entries[1]["text"]

    def test_a_retrace_onto_another_way_is_no_u_turn(self):
        back = retraced(road("B Trail", 1, 600, 180, 180, "path", "cycleway"))
        entries = d.describe([flat(sligo(), back)])
        assert entries[1]["turn"]["movement"] in ("left", "right")

    def test_a_u_turn_40_m_past_a_via_point_is_said(self):
        legs = [sligo(560), flat(sligo(40), retraced(sligo(600, 180)))]
        entries = d.describe(legs, through={1})
        assert [e["turn"]["movement"] for e in entries if e["turn"]] == ["uturn"]
        vias = [e["text"] for e in entries if e["kind"] == "via"]
        assert vias == ["Via point at 0.3 mi (0.6 km)."]

    def test_a_u_turn_on_the_via_point_itself_is_said(self):
        # The owner, 2026-12-19: no U-turn cue at a via point at an out-and-back's turnaround.
        out = [replace(a, bearing=10.0) for a in sligo(600, 10)]
        back = [replace(a, bearing=190.0) for a in sligo(600, 190)]
        for entries in d.describe_both([out, back], through={1}):
            assert [e["turn"]["movement"] for e in entries if e["turn"]] == ["uturn"]
            assert [e["kind"] for e in entries] == ["stretch", "via", "stretch"]

    def test_a_u_turn_at_the_tip_of_a_short_spur_via_is_said(self):
        out = [replace(a, bearing=10.0) for a in sligo(40, 10)]
        back = [replace(a, bearing=190.0) for a in sligo(600, 190)]
        legs = [
            flat([replace(a, bearing=10.0) for a in road("A Street", 1, 500, 10, 10)], out),
            back,
        ]
        for entries in d.describe_both(legs, through={1}):
            assert "uturn" in [e["turn"]["movement"] for e in entries if e["turn"]]

    def test_a_stop_at_the_turnaround_is_left_as_a_stop(self):
        out = [replace(a, bearing=10.0) for a in sligo(600, 10)]
        back = [replace(a, bearing=190.0) for a in sligo(600, 190)]
        entries = d.describe([out, back])
        assert entries[1]["text"].startswith("Stop 1")
        assert "uturn" not in [e["turn"]["movement"] for e in entries if e["turn"]]

    def test_a_sharp_turn_at_a_via_point_onto_another_way_is_no_u_turn(self):
        out = [replace(a, bearing=10.0) for a in sligo(600, 10)]
        back = road("B Trail", 1, 600, 190, 190, "path", "cycleway")
        back = [replace(a, bearing=190.0) for a in back]
        entries = d.describe([out, back], through={1})
        assert "uturn" not in [e["turn"]["movement"] for e in entries if e["turn"]]

    def test_a_via_point_ridden_straight_through_adds_no_turn(self):
        out = [replace(a, bearing=10.0) for a in sligo(600, 10)]
        on = [replace(a, bearing=12.0) for a in sligo(600, 12)]
        entries = d.describe([out, on], through={1})
        assert [e["kind"] for e in entries] == ["stretch", "via"]
        assert not any(e["turn"] for e in entries)

    def test_a_u_turn_40_m_past_a_stop_is_said(self):
        legs = [sligo(560), flat(sligo(40), retraced(sligo(600, 180)))]
        for entries in d.describe_both(legs):
            assert [e["turn"]["movement"] for e in entries if e["turn"]] == ["uturn"]

    def test_in_spanish(self):
        from routemaker.lang import speaking

        with speaking("es"):
            said = d.describe([flat(sligo(), retraced(sligo(600, 180)))])[1]["text"]
        assert said == (
            "0.4 a 0.7 mi (0.6 a 1.2 km): Dé la vuelta en U en Sligo Creek Trail, "
            "sendero sin tráfico."
        )


class TestPhantomTurns:
    """The owner, 2026-11-01: "It keeps asking for phantom turns". South-west on West
    Virginia Avenue NE the route hops onto the cycle track where it begins, 6 m up 16th
    Street: "Right onto 16th St NE, then left onto West Virginia Avenue bike lane" while
    the rider carries straight on. At a corner, a crosswalk cut across it: "Right, then
    left, then right". Each end being a fork kept the few metres as a stretch."""

    @staticmethod
    def said(entries):
        return [(e["street"], (e["turn"] or {}).get("movement")) for e in entries]

    def test_a_few_metres_of_a_cross_street_onto_the_cycle_track_is_straight_on(self):
        legs = [
            flat(
                road("West Virginia Avenue Northeast", 2, 400, 221, 221, facility="lane"),
                forked(road("16th Street Northeast", 2, 6, 315, 315), "right"),
                forked(
                    road(
                        "West Virginia Avenue Northeast bike lane",
                        1,
                        400,
                        221,
                        221,
                        "path",
                        "cycleway",
                    ),
                    "left",
                ),
            )
        ]
        assert self.said(d.describe(legs)) == [
            ("West Virginia Avenue Northeast", None),
            ("West Virginia Avenue Northeast bike lane", "straight"),
        ]

    def test_a_crosswalk_cut_across_a_corner_is_the_one_right_turn(self):
        legs = [
            flat(
                road("K Street Southeast", 2, 400, 270, 270),
                forked(road("", 1, 7, 0, 0, "path", "pedestrian_crossing"), "right"),
                forked(road("", 1, 7, 270, 270, "path", "pedestrian_crossing"), "left"),
                forked(road("14th Street Southeast", 2, 400, 0, 0), "right"),
            )
        ]
        assert self.said(d.describe(legs)) == [
            ("K Street Southeast", None),
            ("14th Street Southeast", "right"),
        ]

    def test_a_short_unnamed_lead_in_onto_a_bike_lane_is_the_one_left(self):
        # The owner, at 13th Street SE and Pennsylvania Avenue SE: "It's
        # supposed to just be a left onto the bike lane, but there's this weird turn onto a
        # nonexistent service road": 16 m of an unnamed service way begun at a fork (a
        # left), then "Continue onto Pennsylvania Avenue Southeast bike lane".
        for lane_fork in (None, "straight"):
            lane = road(
                "Pennsylvania Avenue Southeast bike lane", 1, 600, 280, 280, "path", "cycleway"
            )
            if lane_fork:
                lane = forked(lane, lane_fork)
            legs = [
                flat(
                    road("13th Street Southeast", 1, 70, 0, 0),
                    forked(road("", 1, 16, 290, 285, "none", "service_road"), "left"),
                    lane,
                )
            ]
            assert self.said(d.describe(legs)) == [
                ("13th Street Southeast", None),
                ("Pennsylvania Avenue Southeast bike lane", "left"),
            ], lane_fork

    def test_a_lead_in_says_the_turn_made_at_the_street_not_one_read_across_it(self):
        # A left off the street onto a way that bends to meet an angled path: still "Left",
        # not a bear from the headings across both (#1036 review).
        bends = [
            flat(
                road("A Street", 1, 400, 0, 0),
                forked(road("", 1, 25, 270, 320, "none", "service_road"), "left"),
                road("B Trail", 1, 400, 320, 320, "path", "cycleway"),
            )
        ]
        assert self.said(d.describe(bends))[1] == ("B Trail", "left")
        # Bent back across the rider's heading, a left that ends up right of it: said as it was.
        across = [
            flat(
                road("A Street", 1, 400, 0, 0),
                forked(road("", 1, 25, 270, 20, "none", "service_road"), "left"),
                road("B Trail", 1, 400, 20, 20, "path", "cycleway"),
            )
        ]
        assert self.said(d.describe(across))[1] == ("service road", "left")

    def test_a_lead_in_of_30_m_or_more_is_a_way_ridden(self):
        legs = [
            flat(
                road("13th Street Southeast", 1, 70, 0, 0),
                forked(road("", 1, 40, 290, 285, "none", "service_road"), "left"),
                road(
                    "Pennsylvania Avenue Southeast bike lane", 1, 600, 280, 280, "path", "cycleway"
                ),
            )
        ]
        assert self.said(d.describe(legs))[1] == ("service road", "left")

    def test_a_turn_across_the_connector_keeps_its_side(self):
        # Right 6 m up a cross street, then right again onto the street beyond: one right.
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("B Street", 2, 6, 45, 45), "bear_right"),
                forked(road("C Street", 2, 400, 90, 90), "right"),
            )
        ]
        assert self.said(d.describe(legs))[1:] == [("C Street", "right")]

    def test_a_jog_of_15_m_or_more_keeps_both_turns(self):
        legs = [
            flat(
                road("Q Street Northwest", 2, 900, 90, 90),
                forked(road("6th Street Northwest", 2, 30, 180, 180), "right"),
                forked(road("Rhode Island Avenue Northwest", 2, 1300, 145, 145), "bear_left"),
            )
        ]
        assert [m for _s, m in self.said(d.describe(legs))[1:]] == ["right", "bear_left"]

    def test_a_short_crosswalk_onto_a_path_is_still_the_crossing(self):
        legs = [
            flat(
                road("Needwood Road", 2, 400, 0, 0),
                forked(road("", 1, 10, 90, 90, "path", "pedestrian_crossing"), "right"),
                forked(road("Redland Road bike lane", 1, 400, 0, 0, "path", "cycleway"), "left"),
            )
        ]
        entries = d.describe(legs)
        assert entries[1]["turn"]["cross"] == "the road"
        assert entries[2]["turn"]["movement"] == "left"

    def test_a_turnaround_through_a_short_crossover_keeps_both_turns(self):
        # Left across a 10 m median gap and left again: back the other way, two turns said.
        legs = [
            flat(
                road("Georgia Avenue", 2, 400, 0, 0),
                forked(road("", 2, 10, 270, 270), "left"),
                forked(road("Georgia Avenue", 2, 400, 180, 180), "left"),
            )
        ]
        moves = [m for _s, m in self.said(d.describe(legs))[1:]]
        assert moves == ["left", "left"]

    def test_a_busy_connector_is_never_hidden_in_a_calmer_stretch(self):
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("Big Road", 4, 8, 90, 90), "right"),
                forked(road("C Street", 2, 400, 0, 0), "left"),
            )
        ]
        assert "Big Road" in [s for s, _m in self.said(d.describe(legs))]

    def test_the_junctions_at_both_ends_are_the_one_turn_s_never_an_entry_left_over(self):
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("B Street", 2, 6, 90, 90), "right"),
                forked(road("C Street", 2, 400, 90, 90), "bear_right"),
            )
        ]
        quiet = event(400, "right", severity="orange", names=("b street",))
        busy = event(406, "right", severity="red", names=("c street",))
        entries = d.describe(legs, [quiet, busy])
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]
        assert entries[1]["turn"]["movement"] == "right"
        assert entries[1]["severity"] == "red"

    def test_a_short_street_after_the_connector_keeps_its_turn(self):
        # Right 6 m up B Street, then right onto 20 m of C Street where the leg ends.
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("B Street", 2, 6, 45, 45), "bear_right"),
                forked(road("C Street", 2, 20, 90, 90), "right"),
            )
        ]
        assert self.said(d.describe(legs))[1:] == [("C Street", "right")]

    @staticmethod
    def runs(*parts):
        """The three runs (before, the few metres, after) of one leg of `parts`."""
        runs = d._runs_of(flat(*parts), 0)
        assert len(runs) == 3
        return runs

    @staticmethod
    def cut():
        """Right 6 m up B Street, then right onto C Street: folded, one right (as above)."""
        return (
            road("A Street", 2, 400, 0, 0),
            forked(road("B Street", 2, 6, 45, 45), "bear_right"),
            forked(road("C Street", 2, 400, 90, 90), "right"),
        )

    def test_a_roundabout_at_either_end_of_a_few_metres_is_not_folded(self):
        a, b, c = self.cut()
        assert d._connector(*self.runs(a, b, c)), "the plain cut is folded"
        ring = [replace(atom, roundabout=True) for atom in b]
        assert not d._connector(*self.runs(a, ring, c)), "the few metres on a roundabout"
        ring = [replace(atom, roundabout=True) for atom in c]
        assert not d._connector(*self.runs(a, b, ring)), "the stretch after is a roundabout"

    def test_two_bears_that_cancel_on_a_few_metres_of_road_are_not_folded(self):
        # A Y on roads (not paths, so only the two-bears rule keeps it): bear left 30
        # degrees onto 6 m of B Street, bear right 30 degrees onto C Street.
        a = road("A Street", 2, 400, 0, 0)
        b = forked(road("B Street", 2, 6, 330, 330), "bear_left")
        c = forked(road("C Street", 2, 400, 0, 0), "bear_right")
        assert not d._connector(*self.runs(a, b, c))

    def test_an_untraced_stretch_on_either_side_is_not_folded(self):
        before, run, after = self.runs(*self.cut())
        assert d._connector(before, run, after)
        for untraced in (
            (replace(before, untraced=True), run, after),
            (before, replace(run, untraced=True), after),
            (before, run, replace(after, untraced=True)),
        ):
            assert not d._connector(*untraced)

    def test_a_y_taken_through_a_short_stub_is_still_said(self):
        # Two bears and no full turn: a choice of branches, kept as before.
        legs = [
            flat(
                road("A Trail", 1, 400, 0, 0, "path", "cycleway"),
                forked(road("B Trail", 1, 8, 330, 330, "path", "cycleway"), "bear_left"),
                forked(road("C Trail", 1, 400, 10, 10, "path", "cycleway"), "bear_right"),
            )
        ]
        moves = [m for _s, m in self.said(d.describe(legs))[1:]]
        assert moves == ["bear_left", "bear_right"]


class TestJunctionTurn:
    """The owner, at Mount Vernon Memorial Highway and Richmond Highway: "This has
    to be the worst described intersection ever. I just made a left turn". The route steps
    over a 26 m crosswalk and 50 m of the side path (across Richmond Highway) before the path
    turns west: one left, said as a crossing, a right and a left within 75 m."""

    @staticmethod
    def junction(last=238, first="Mount Vernon Memorial Highway", kind="none", use="road"):
        return flat(
            road(first, 4, 400, 340, 340, kind, use),
            forked(road("", 4, 26, 226, 226, "path", "pedestrian_crossing"), "left"),
            forked(
                road("Richmond Highway bike lane", 1, 50, 276, 329, "path", "cycleway"), "right"
            ),
            forked(
                road("Richmond Highway bike lane", 1, 900, last, last, "path", "cycleway"), "left"
            ),
        )

    @staticmethod
    def said(entries):
        return [(e["street"], (e["turn"] or {}).get("movement")) for e in entries]

    @staticmethod
    def crossed(entries):
        return [e["turn"].get("cross") or e["turn"].get("across") for e in entries if e["turn"]]

    def test_a_left_made_through_the_crosswalk_is_one_left(self):
        entries = d.describe([self.junction()])
        assert self.said(entries)[1:] == [("Richmond Highway bike lane", "left")]
        assert self.crossed(entries) == [None]
        assert "Left onto Richmond Highway bike lane" in entries[1]["text"]

    def test_a_junction_inside_the_turn_is_the_turn_s(self):
        # The signal where the side path crosses Richmond Highway, mid-way through the turn.
        signal = event(
            450, "straight", severity="red", kind="crossing", names=("richmond highway",)
        )
        entries = d.describe([self.junction()], [signal])
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]
        assert entries[1]["turn"]["control"] == "signal"
        assert entries[1]["severity"] == "red"

    def test_back_on_the_heading_it_had_the_crossing_is_said(self):
        # Across the road and on the way it was going (a jog).
        entries = d.describe([self.junction(last=345)])
        assert self.crossed(entries)[0] == "the road"

    def test_doubling_back_after_the_crossing_the_crossing_is_said(self):
        # Left across the road and left again, back the way it came ("Cross West Basin Drive,
        # then left onto the path").
        entries = d.describe([self.junction(last=170)])
        assert self.crossed(entries)[0] == "the road"

    def test_off_a_path_the_crossing_is_the_rider_s_own_and_said(self):
        entries = d.describe(
            [
                self.junction(
                    first="Mount Vernon Memorial Highway bike lane", kind="path", use="cycleway"
                )
            ]
        )
        assert self.crossed(entries)[0] == "the road"

    def test_without_a_crosswalk_the_turns_are_said(self):
        legs = [
            flat(
                road("A Street", 2, 400, 340, 340),
                forked(road("", 1, 26, 226, 226, "path", "cycleway"), "left"),
                forked(road("B Trail", 1, 50, 276, 329, "path", "cycleway"), "right"),
                forked(road("B Trail", 1, 900, 238, 238, "path", "cycleway"), "left"),
            )
        ]
        assert [m for _s, m in self.said(d.describe(legs))[1:]] == ["left", "right", "left"]

    def test_a_longer_way_across_is_its_own_stretch(self):
        # 120 m of the side path is more than a junction: its own turn at its end is said.
        legs = [
            flat(
                road("Mount Vernon Memorial Highway", 4, 400, 340, 340),
                forked(road("", 4, 26, 226, 226, "path", "pedestrian_crossing"), "left"),
                forked(
                    road("Richmond Highway bike lane", 1, 120, 276, 329, "path", "cycleway"),
                    "right",
                ),
                forked(
                    road("Richmond Highway bike lane", 1, 900, 238, 238, "path", "cycleway"), "left"
                ),
            )
        ]
        assert [m for _s, m in self.said(d.describe(legs))[1:]] == ["left", "left"]

    def test_a_sidewalk_then_a_crosswalk_to_the_far_side_still_crosses(self):
        # Right onto the sidewalk, left over B Road, right onto the path on its far side:
        # a turn in the roadway would not reach it.
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("", 1, 20, 90, 90, "path", "sidewalk"), "right"),
                forked(road("", 4, 20, 0, 0, "path", "pedestrian_crossing"), "left"),
                forked(road("B Road path", 1, 900, 90, 90, "path", "cycleway"), "right"),
            )
        ]
        crossing = event(425, "straight", kind="crossing", names=("b road",), flagged=False)
        entries = d.describe(legs, [crossing])
        assert "B Road" in self.crossed(entries)

    def test_a_bear_onto_a_crosswalk_to_a_far_side_bike_lane_still_crosses(self):
        legs = [
            flat(
                road("Guilford Avenue", 2, 400, 0, 0),
                forked(road("", 3, 20, 30, 30, "path", "pedestrian_crossing"), "bear_right"),
                forked(
                    road("Saint Paul Street bike lane", 1, 900, 90, 90, "path", "cycleway"), "right"
                ),
            )
        ]
        crossing = event(
            410, "straight", kind="crossing", names=("saint paul street",), flagged=False
        )
        entries = d.describe(legs, [crossing])
        assert self.crossed(entries)[0] == "Saint Paul Street"

    def test_a_short_stretch_of_another_trail_is_a_way_ridden_and_said(self):
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("", 4, 20, 270, 270, "path", "pedestrian_crossing"), "left"),
                forked(road("X Trail", 1, 50, 0, 0, "path", "cycleway"), "right"),
                forked(road("Y Trail", 1, 900, 270, 270, "path", "cycleway"), "left"),
            )
        ]
        assert "X Trail" in [s for s, _m in self.said(d.describe(legs))]

    def test_a_second_crosswalk_across_another_road_still_crosses(self):
        # Right over A Street's side, left over B Road, right onto the path on B's far side.
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("", 4, 20, 90, 90, "path", "pedestrian_crossing"), "right"),
                forked(road("", 4, 20, 0, 0, "path", "pedestrian_crossing"), "left"),
                forked(road("B Road path", 1, 900, 90, 90, "path", "cycleway"), "right"),
            )
        ]
        crossing = event(430, "straight", kind="crossing", names=("b road",), flagged=False)
        assert "B Road" in self.crossed(d.describe(legs, [crossing]))

    def test_a_longer_unnamed_path_is_a_way_ridden_and_said(self):
        legs = [
            flat(
                road("A Street", 2, 400, 0, 0),
                forked(road("", 4, 20, 270, 270, "path", "pedestrian_crossing"), "left"),
                forked(road("", 1, 50, 0, 0, "path", "cycleway"), "right"),
                forked(road("Y Trail", 1, 900, 270, 270, "path", "cycleway"), "left"),
            )
        ]
        assert len(self.said(d.describe(legs))) > 2

    def test_a_busy_piece_that_is_not_the_crosswalk_is_never_hidden(self):
        legs = [
            flat(
                road("Mount Vernon Memorial Highway", 4, 400, 340, 340),
                forked(road("", 4, 26, 226, 226, "path", "pedestrian_crossing"), "left"),
                forked(road("", 4, 30, 276, 329), "right"),
                forked(
                    road("Richmond Highway bike lane", 1, 900, 238, 238, "path", "cycleway"), "left"
                ),
            )
        ]
        assert len(self.said(d.describe(legs))) > 2


def path(name, metres, heading, use="cycleway", tier=1):
    """A stretch of path, pieces about 60 m long, on one heading."""
    return road(name, tier, metres, heading, heading, "path", use)


def crossing(m, name="layhill road", flagged=False):
    """A busy road crossed straight over at `m`: unflagged (no junction entry) by default."""
    return event(
        m,
        "straight",
        control=Control.NONE,
        severity="orange" if flagged else None,
        kind="crossing",
        flagged=flagged,
        names=(name,),
    )


class TestRideTurnsMissed:
    """The owner, 2026-11-03, after a morning ride: "There are a number of routing calls where
    it's not announcing the turn. Also, when the trail crosses the road or you turn after
    crossing the road, announce that." Each case is a spot from that ride, read from the map."""

    def moves(self, entries):
        return [
            e["turn"]["movement"] if e["turn"] else None for e in entries if e["kind"] == "stretch"
        ]

    def test_a_short_trail_piece_turned_onto_before_a_fork_keeps_its_turn(self):
        # Off Veirs Mill Road's side path, left onto Twinbrook Connector Trail, and 36 m on
        # right where a path meets it: said only as the right before.
        legs = [
            flat(
                path("Veirs Mill Road bike lane", 300, 305),
                turned(path("Twinbrook Connector Trail", 36, 200), -95, choice=False),
                forked(path("Twinbrook Connector Trail", 800, 265), "right"),
            )
        ]
        entries = d.describe(legs)
        assert self.moves(entries) == [None, "left", "right"]
        assert "Left onto Twinbrook Connector Trail" in entries[1]["text"]

    def test_turns_either_side_of_a_road_crossing_on_one_trail_are_said(self):
        # Matthew Henson Trail west over Layhill Road: right onto its crosswalk, over the road,
        # right up the far side: one trail by name, and sidewalks the only other ways.
        crosswalk = turned(
            [d.Atom(30.0, "1", "path", ("Matthew Henson Trail",), "pedestrian_crossing", 270, 270)],
            100,
            choice=False,
        )
        legs = [
            flat(
                path("Matthew Henson Trail", 300, 170),
                crosswalk,
                turned(path("Matthew Henson Trail", 600, 0), 90, choice=False),
            )
        ]
        entries = d.describe(legs, [crossing(315)])
        assert self.moves(entries) == [None, "right", "right"]
        assert entries[1]["turn"]["cross"] == "Layhill Road"
        assert "Cross Layhill Road" in entries[1]["text"]

    def test_the_same_turns_away_from_a_road_are_not_said(self):
        crosswalk = turned(
            [d.Atom(30.0, "1", "path", ("Matthew Henson Trail",), "pedestrian_crossing", 270, 270)],
            100,
            choice=False,
        )
        legs = [
            flat(
                path("Matthew Henson Trail", 300, 170),
                crosswalk,
                turned(path("Matthew Henson Trail", 600, 0), 90, choice=False),
            )
        ]
        assert self.moves(d.describe(legs)) == [None]

    def test_a_turn_just_past_a_road_crossed_straight_over_is_said_with_it(self):
        legs = [
            flat(
                path("Sligo Creek Trail", 400, 0),
                turned(path("Long Branch Trail", 600, 90), 90),
            )
        ]
        entries = d.describe(legs, [crossing(385, "university boulevard west")])
        assert entries[1]["turn"]["across"] == "University Boulevard West"
        assert (
            "Cross University Boulevard West, then right onto Long Branch Trail"
            in entries[1]["text"]
        )
        assert "crossings" not in entries[0]

    def test_a_road_crossed_too_far_before_the_turn_is_its_own_crossing(self):
        legs = [
            flat(
                path("Sligo Creek Trail", 400, 0),
                turned(path("Long Branch Trail", 600, 90), 90),
            )
        ]
        entries = d.describe(legs, [crossing(300, "university boulevard west")])
        assert "across" not in entries[1]["turn"]
        assert entries[0]["crossings"] == [{"at_m": 300, "road": "University Boulevard West"}]

    def test_a_busy_road_crossed_straight_over_is_listed_for_ride(self):
        entries = d.describe([path("Matthew Henson Trail", 900, 90)], [crossing(400)])
        assert entries[0]["crossings"] == [{"at_m": 400, "road": "Layhill Road"}]
        # The sentence is unchanged: Plan's list says nothing more.
        assert (
            entries[0]["text"]
            == "0.0 to 0.6 mi (0.0 to 0.9 km): Matthew Henson Trail, traffic-free path."
        )

    def test_a_divided_road_is_one_crossing(self):
        entries = d.describe(
            [path("Matthew Henson Trail", 900, 90)], [crossing(400), crossing(420)]
        )
        assert entries[0]["crossings"] == [{"at_m": 400, "road": "Layhill Road"}]

    def test_a_flagged_crossing_is_its_own_entry_not_listed_again(self):
        entries = d.describe(
            [path("Sligo Creek Trail", 900, 90)], [crossing(400, "dennis avenue", True)]
        )
        assert "crossings" not in entries[0]
        assert [e["kind"] for e in entries] == ["stretch", "junction"]

    def test_a_road_crossed_from_a_road_is_not_listed(self):
        entries = d.describe([road("Elm Street", 1, 900, 90, 90)], [crossing(400)])
        assert "crossings" not in entries[0]

    def loop(self, second=38.0, gap=13.0, choice=True):
        # Round a little loop of paths at Colt Terrace Park: +32 at one node where the loop's
        # other side meets, +38 at the next, 13 m on, then on east to Kersey Road.
        return [
            flat(
                path("", 300, 15),
                turned([d.Atom(gap, "1", "path", (), "cycleway", 40, 40)], 32, choice=choice),
                turned(path("", 120, 85), second, choice=False),
                road("Kersey Road", 1, 400, 85, 85),
            )
        ]

    def test_a_turn_spread_over_two_close_nodes_is_said(self):
        entries = d.describe(self.loop())
        assert self.moves(entries)[:2] == [None, "right"]

    def test_two_close_bends_without_a_way_to_choose_are_not_said(self):
        assert self.moves(d.describe(self.loop(choice=False))) == [None, "straight"]

    def test_bends_further_apart_are_each_their_own(self):
        assert self.moves(d.describe(self.loop(gap=30.0))) == [None, "straight"]

    def test_bends_that_cancel_are_not_said(self):
        assert self.moves(d.describe(self.loop(second=-38.0))) == [None, "straight"]

    def sligo_turn(self, events):
        legs = [
            flat(path("Sligo Creek Trail", 400, 0), turned(path("Long Branch Trail", 600, 90), 90))
        ]
        return d.describe(legs, events)

    @pytest.mark.parametrize("m", [398, 400, 401])
    def test_a_road_crossed_at_the_turn_is_said_with_it_once(self, m):
        entries = self.sligo_turn([crossing(m, "university boulevard west")])
        assert entries[1]["turn"]["across"] == "University Boulevard West"
        assert all("crossings" not in e for e in entries)

    def kenyon_turn(self, m=403, lane="Kenyon Street Northwest bike lane", turn=90):
        # The owner, 2026-11-11: west on Kenyon Street's two-way track on its left (south)
        # side, then right onto Warder Street, over Kenyon's own lanes at its signal.
        legs = [
            flat(
                path(lane, 400, 270),
                turned(road("Warder Street Northwest", 1, 600, 270 + turn, 270 + turn), turn),
            )
        ]
        signal = event(
            m,
            "straight",
            kind="crossing",
            flagged=False,
            severity=None,
            names=("kenyon street northwest",),
        )
        return d.describe(legs, [signal])

    @pytest.mark.parametrize("m", [398, 403])
    def test_a_turn_over_the_road_a_lane_runs_beside_is_one_turn(self, m):
        entries = self.kenyon_turn(m)
        turn = entries[1]["turn"]
        assert turn["movement"] == "right"
        assert turn["over"] == "Kenyon Street Northwest"
        assert "across" not in turn and "cross" not in turn
        said = entries[1]["text"].split(": ", 1)[1]
        assert said.startswith("Right onto Warder Street Northwest at a signal")
        assert "Cross" not in said
        assert [e["kind"] for e in entries] == ["stretch", "stretch"]

    def test_its_own_road_crossed_well_before_the_turn_is_still_cross_then_turn(self):
        # A lane named for the road that goes straight over it 30 m short of the turn.
        entries = self.kenyon_turn(m=370)
        assert entries[1]["turn"]["across"] == "Kenyon Street Northwest"
        assert "over" not in entries[1]["turn"]

    def test_a_path_beside_the_road_is_read_by_its_street(self):
        entries = self.kenyon_turn(lane="path beside Kenyon Street Northwest", turn=-90)
        assert entries[1]["turn"]["movement"] == "left"
        assert entries[1]["turn"]["over"] == "Kenyon Street Northwest"

    def test_another_road_crossed_at_the_turn_is_still_cross_then_turn(self):
        entries = self.kenyon_turn(lane="Park Place Northwest bike lane")
        assert entries[1]["turn"]["across"] == "Kenyon Street Northwest"
        assert "over" not in entries[1]["turn"]

    def test_a_flagged_crossing_before_a_turn_keeps_its_own_entry(self):
        entries = self.sligo_turn([crossing(385, "university boulevard west", True)])
        assert "across" not in entries[1]["turn"]
        assert [e["kind"] for e in entries] == ["stretch", "junction", "stretch"]

    def test_turns_onto_and_off_an_unnamed_crosswalk_are_said(self):
        crosswalk = turned(
            [d.Atom(30.0, "1", "none", (), "pedestrian_crossing", 270, 270)], 100, choice=False
        )
        legs = [
            flat(
                path("Matthew Henson Trail", 300, 170),
                crosswalk,
                turned(path("Matthew Henson Trail", 600, 0), 90, choice=False),
            )
        ]
        entries = d.describe(legs, [crossing(315)])
        assert self.moves(entries) == [None, "right", "right"]
        assert entries[1]["turn"]["cross"] == "Layhill Road"

    def test_a_through_node_between_the_two_bends_is_passed_over(self):
        # As mapped at Colt Terrace Park: +24 and +43, 12 m apart, a node read straight on between.
        legs = [
            flat(
                path("", 300, 15),
                turned([d.Atom(6.0, "1", "path", (), "cycleway", 40, 40)], 24),
                turned([d.Atom(6.0, "1", "path", (), "cycleway", 40, 40)], 0.0, choice=False),
                turned(path("", 120, 85), 43, choice=False),
                road("Kersey Road", 1, 400, 85, 85),
            )
        ]
        assert self.moves(d.describe(legs))[:2] == [None, "right"]

    def test_a_sidewalk_then_its_crosswalk_cross_the_road_once_on_the_crosswalk(self):
        # Layhill Road westbound: right off the trail onto its sidewalk, right onto the
        # crosswalk, over the road, right up the far side. Both short pieces are near the
        # road; until 2026-11-03 each said "Cross Layhill Road".
        legs = [
            flat(
                path("Matthew Henson Trail", 284, 205),
                turned([d.Atom(16.0, "1", "none", (), "sidewalk", 270, 270)], 65),
                turned(
                    [d.Atom(30.0, "1", "none", (), "pedestrian_crossing", 340, 340)],
                    70,
                    choice=False,
                ),
                turned(path("Matthew Henson Trail", 600, 0), 90, choice=False),
            )
        ]
        entries = d.describe(legs, [crossing(306)])
        crossed = [e["turn"].get("cross") for e in entries if e["turn"]]
        assert crossed == [None, "Layhill Road", None]
        assert "Right onto the path" in entries[1]["text"]

    def test_a_piece_just_past_the_crosswalk_does_not_take_its_crossing(self):
        legs = [
            flat(
                path("Matthew Henson Trail", 300, 170),
                turned(
                    [d.Atom(30.0, "1", "none", (), "pedestrian_crossing", 270, 270)],
                    100,
                    choice=False,
                ),
                turned([d.Atom(8.0, "1", "none", (), "sidewalk", 0, 0)], 90),
                turned(path("Matthew Henson Trail", 600, 300), -60),
            )
        ]
        entries = d.describe(legs, [crossing(325)])
        crossed = [e["turn"].get("cross") for e in entries if e["turn"]]
        assert crossed[0] == "Layhill Road"
        assert crossed.count("Layhill Road") == 1

    def test_bends_by_a_divided_road_are_said_once_each_side(self):
        # Two carriageways 10 m apart and the trail bending at every node: the bend onto the
        # road and the one off it, not a chain of "to stay on".
        def bend(heading):
            return turned(
                [
                    d.Atom(
                        10.0, "1", "path", ("Matthew Henson Trail",), "cycleway", heading, heading
                    )
                ],
                50,
                choice=False,
            )

        legs = [
            flat(
                path("Matthew Henson Trail", 290, 90),
                bend(140),
                bend(190),
                bend(240),
                bend(290),
                turned(path("Matthew Henson Trail", 600, 340), 50, choice=False),
            )
        ]
        entries = d.describe(legs, [crossing(312), crossing(322)])
        turns = [e["turn"] for e in entries if e["turn"]]
        assert len(turns) <= 2
        assert [t.get("cross") for t in turns].count("Layhill Road") == 1

    def test_a_side_path_at_the_through_node_is_the_choice(self):
        legs = [
            flat(
                path("", 300, 15),
                turned([d.Atom(6.0, "1", "path", (), "cycleway", 40, 40)], 24, choice=False),
                turned([d.Atom(6.0, "1", "path", (), "cycleway", 40, 40)], 0.0),
                turned(path("", 120, 85), 43, choice=False),
                road("Kersey Road", 1, 400, 85, 85),
            )
        ]
        assert self.moves(d.describe(legs))[:2] == [None, "right"]


def test_the_api_keeps_the_crossing_words_for_ride():
    """`turn.cross` and `turn.across` reached the answer's schema only from 2026-11-03: Ride's
    "Cross Layhill Road" was worded in the text but never said."""
    from core import api

    turn = api.DescriptionTurnOut.model_validate(
        {
            "movement": "right",
            "onto": "x",
            "control": None,
            "severity": None,
            "cross": "Layhill Road",
            "across": "Elm Street",
        }
    )
    assert turn.cross == "Layhill Road" and turn.across == "Elm Street"


def test_every_key_describe_says_is_in_the_api_schema():
    """A key missing from the schema is dropped from the answer without a word (2026-10-16,
    2026-11-03): every key of an entry and its turn reaches Ride."""
    from core import api

    legs = [
        flat(
            path("Matthew Henson Trail", 300, 170),
            turned(
                [d.Atom(30.0, "1", "none", (), "pedestrian_crossing", 270, 270)], 100, choice=False
            ),
            turned(path("Matthew Henson Trail", 600, 0), 90, choice=False),
            turned(path("Long Branch Trail", 600, 90), 90),
        )
    ]
    entries = d.describe(
        legs, [crossing(315), crossing(700, "dennis avenue"), crossing(930, "piney branch road")]
    )
    entry_keys = set(api.DescriptionEntryOut.model_fields)
    turn_keys = set(api.DescriptionTurnOut.model_fields)
    for entry in entries:
        assert set(entry) <= entry_keys, set(entry) - entry_keys
        if entry.get("turn"):
            assert set(entry["turn"]) <= turn_keys, set(entry["turn"]) - turn_keys


class TestUnnamedBlazedWays:
    """Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road": a
    blazed way with no name is said by that name, one color never taken for another."""

    def said(self, *parts):
        entries = d.describe([flat(*parts)])
        return [e for e in entries if e["kind"] == "stretch"]

    def test_a_turn_onto_one_is_said_with_its_name(self):
        blue = UnnamedName("Unnamed Trail", "blue")
        said = self.said(road("Main Street", 2, 600), path(blue, 600, 90.0))
        assert [e["street"] for e in said] == ["Main Street", "Unnamed Trail"]
        assert said[1]["turn"]["onto"] == "Unnamed Trail" and said[1]["street"].blaze == "blue"
        assert "Right onto Unnamed Trail" in said[1]["text"]

    def test_two_colors_are_two_stretches_and_one_color_is_one(self):
        def two(color):
            names = (UnnamedName("Unnamed Trail", c) for c in ("blue", color))
            return [e["street"].blaze for e in self.said(*(path(n, 600, 0.0) for n in names))]

        assert two("red") == ["blue", "red"]
        assert two("blue") == ["blue"]

    def test_an_unblazed_one_is_the_path_as_before(self):
        said = self.said(road("Main Street", 2, 600), path(None, 600, 90.0))
        assert said[1]["street"] == "path"

    def test_one_that_leads_to_a_named_trail_says_so(self):
        blue = UnnamedName("Unnamed Trail", "blue")
        full, _short = d.describe_both(
            [
                flat(
                    road("Capital Crescent Trail", 1, 1500, 90, 90, "path", "cycleway"),
                    road(blue, 1, 150, 180, 180, "path", "path"),
                    road("Rock Creek Trail", 1, 1500, 90, 90, "path", "cycleway"),
                )
            ]
        )
        assert full[1]["turn"]["toward"] == "Rock Creek Trail"
        assert "Right onto Unnamed Trail to Rock Creek Trail" in full[1]["text"]

    @pytest.mark.parametrize("metres", [16, 20, 60])
    def test_a_short_cut_through_folds_as_an_unblazed_one_does(self, metres):
        def streets(name):
            said = self.said(
                road("Main Street", 2, 600, 90, 90),
                road(name, 1, metres, 180, 180, "path", "path"),
                road("Oak Street", 2, 600, 90, 90),
            )
            return [(e["street"], (e["turn"] or {}).get("movement")) for e in said]

        blazed = streets(UnnamedName("Unnamed Trail", "blue"))
        assert [("path" if s == "Unnamed Trail" else s, m) for s, m in blazed] == streets("")
