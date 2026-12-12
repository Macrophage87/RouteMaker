"""Round 10, the seeks, bug fixes only (r9 panel 2026-12-11: Mountain Bike, Mountain Goat).

- Mountain Bike reads LTS 4 as ridden, past the start's pass rule's cut
  (`routing.dirt_choice`, `mtb.lts4_after`).
- Mountain Goat's answer says what the busy charge and the approach's LTS 4 are made of
  (`routing._exposure_read`, `routing.choose_climb`; reporting only).
"""

# ruff: noqa: F811 (the fixtures imported from test_route_dials are named as arguments)
from __future__ import annotations

import pytest
from test_route_dials import (
    FLAT,
    _profile_trip,
    _ramp,
    db,
    facility_segments,  # noqa: F401 (fixture)
    router,  # noqa: F401 (fixture)
    standard_router,
)

from core import mtb, routing
from routemaker import mtbmode

# --- Mountain Bike: LTS 4 as ridden -------------------------------------------------------


def reading(
    length_m: float,
    singletrack_m: float = 0.0,
    path_m: float = 0.0,
    lts4_m: float = 0.0,
) -> mtbmode.Reading:
    """A route's reading: its length, its singletrack (level 2, the preferred level) and
    unpaved path, its LTS 4."""
    return mtbmode.Reading(
        length_m=length_m,
        trail_m=singletrack_m + path_m,
        singletrack_m=singletrack_m,
        over_level_m=0.0,
        long_lts3_m=0.0,
        lts4_m=lts4_m,
        level_discount_m=mtbmode.LEVEL_STEP * mtbmode.LEVEL_REACH * singletrack_m,
        path_trail_m=path_m,
    )


def stretch(metres: float, tier: int = 1, trail: bool = False) -> mtbmode.Stretch:
    return mtbmode.Stretch(metres=metres, tier=tier, trail=trail, singletrack=trail, level=None)


class TestLts4AsRidden:
    def test_the_lts4_before_the_cut_is_not_ridden(self):
        # Cabin John: 97 m of LTS 4 in the first 1,874 m, 242 m after.
        route = [stretch(1000), stretch(97, 4), stretch(900), stretch(4000), stretch(242, 4)]
        assert mtb.lts4_after(route, 0.0) == 339.0
        assert mtb.lts4_after(route, 1874.0) == 242.0

    def test_a_stretch_the_cut_falls_in_counts_what_is_past_it(self):
        assert mtb.lts4_after([stretch(100), stretch(200, 4)], 150.0) == 150.0

    def test_a_trail_is_never_connecting_road(self):
        assert mtb.lts4_after([stretch(300, 4, trail=True)], 0.0) == 0.0


def flagged(name: str) -> dict:
    """A trip the fake readings know by name."""
    return {"name": name, "legs": [{"shape": name}], "summary": {"length": 1.0}}


@pytest.fixture
def read_by_name(monkeypatch):
    """`mtb.reading_of` answering each trip's reading by its name, with its stretches."""
    known: dict[str, tuple[mtbmode.Reading, list]] = {}

    def reading_of(trip, *args, **kwargs):
        if trip["name"] not in known:
            return None
        found, stretches = known[trip["name"]]
        return found, [], stretches

    monkeypatch.setattr(mtb, "reading_of", reading_of)
    monkeypatch.setattr(routing, "prefetch_traces", lambda *a, **k: None)
    return known


def choice(trips, **kwargs):
    return routing.dirt_choice(
        "trail", trips, 0, range(1, len(trips)), "mtb", {}, "weekend",
        routing.Deadline(routing.clock() + 30, 10), {}, None, 2, 2, **kwargs,
    )  # fmt: skip


class TestTheDirtChoice:
    """`routing.dirt_choice` itself, the readings of its routes given."""

    def test_lts4_is_read_as_ridden_past_the_start_cut(self, read_by_name):
        # The router's own rides its only LTS 4 in the stretch the start pass walks: it is
        # clear of it as ridden, and ranks first whatever the seek's route's trail.
        own_route = [stretch(500), stretch(97, 4), stretch(12000)]
        seek_route = [stretch(500), stretch(97, 4), stretch(5000), stretch(242, 4)]
        read_by_name["own"] = (reading(12742, 5955, lts4_m=97), own_route)
        read_by_name["seek"] = (reading(12071, 8626, lts4_m=339), seek_route)
        trips = [flagged("own"), flagged("seek")]
        chosen, info = choice(trips, start_cut=lambda trip: 1874.0)
        assert chosen == 0 and info["why"] == "not_better"
        own_row, seek_row = info["routes"]
        assert own_row["lts4_m"] == 0.0 and own_row["whole_lts4_m"] == 97.0
        assert seek_row["lts4_m"] == 242.0 and seek_row["start_cut_m"] == 1874
        assert seek_row["decided_by"] == "lts4"
        # Unread, as round 9 had it: both ride it, and the price takes the seek's route.
        chosen, info = choice(trips)
        assert chosen == 1 and info["routes"][1]["decided_by"] == "price"


# --- Mountain Goat: what the charges are made of ------------------------------------------


class TestWhatTheChargesAreMadeOf:
    """r8 and r9 panels, Mountain Goat: a busy charge of 6,989 m and an approach of 1,077 m of
    LTS 4 on a route whose answer says LTS 3 2,557 m and LTS 4 254 m."""

    def test_the_approach_and_the_busy_charge_say_their_parts(self):
        climb_up = _ramp(40.0, 800.0)
        down = [h + 32.0 for h in _ramp(8.0, 300.0)[-2::-1]]
        trips = [_profile_trip(8.0, FLAT), _profile_trip(9.0, climb_up + down)]
        # The same shape, a tenth the size: 23 m more LTS 4 and 170 m more LTS 3.5, which
        # the hold reads at half.
        lts4 = {0: 21.0, 1: 21.0 + 23.0 + 85.0}
        parts = {
            0: {"rated_m": 21.0, "half35_m": 0.0},
            1: {"rated_m": 44.0, "half35_m": 85.0},
        }
        busy = {
            0: {"lts3": (546.0, 1.0), "lts4": (21.0, 2.0), "lts25": (0.0, 0.5)},
            1: {"lts3": (578.0, 1.0), "lts35": (170.0, 1.5), "lts4": (44.0, 2.0),
                "lts25": (50.0, 0.5)},
        }  # fmt: skip
        prices = {0: (588.0, 0.0), 1: (588.0 + 32.0 + 255.0 + 46.0 + 25.0, 0.0)}
        said: dict = {}
        routing.choose_climb(
            trips, 1.5, prices=prices.get, lts4_m=lts4.get, said=said,
            lts4_parts=parts.get, busy_by=busy.get,
        )  # fmt: skip
        assert said["parts"]["busy_m"] == pytest.approx(358.0)
        by = said["parts"]["busy_by"]
        assert by == {"lts3": 32.0, "lts35": 255.0, "lts4": 46.0, "lts25": 25.0}
        assert sum(by.values()) == pytest.approx(said["parts"]["busy_m"])
        # The approach figure is the hold's: rated LTS 4 and half the LTS 3.5.
        approach = said["approach"]
        assert approach["lts4_m"] == 108.0
        assert approach["rated_m"] == 23.0 and approach["half35_m"] == 85.0

    def test_without_the_parts_the_answer_is_as_before(self):
        trips = [_profile_trip(8.0, FLAT), _profile_trip(9.0, _ramp(40.0, 800.0))]
        said: dict = {}
        routing.choose_climb(
            trips, 1.5, prices={0: (0.0, 0.0), 1: (0.0, 0.0)}.get,
            lts4_m={0: 0.0, 1: 72.0}.get, said=said,
        )  # fmt: skip
        assert said["approach"] == {"lts4_m": 72.0, "gave_way": False}
        assert "busy_by" not in said["parts"]

    def test_a_route_with_less_lts4_says_no_parts(self):
        # Less LTS 4 than the first: `lts4_m` is 0, and no parts that would sum to less.
        trips = [_profile_trip(8.0, FLAT), _profile_trip(9.0, _ramp(40.0, 800.0))]
        parts = {
            0: {"rated_m": 120.0, "half35_m": 0.0},
            1: {"rated_m": 40.0, "half35_m": 10.0},
        }
        said: dict = {}
        routing.choose_climb(
            trips, 1.5, prices={0: (0.0, 0.0), 1: (0.0, 0.0)}.get,
            lts4_m={0: 120.0, 1: 50.0}.get, said=said, lts4_parts=parts.get,
        )  # fmt: skip
        assert said["approach"] == {"lts4_m": 0.0, "gave_way": False}


@db
def test_an_exposure_reading_says_what_it_is_made_of(facility_segments, router):
    """`routing._exposure_read` on a traced route: the parts sum to the two figures."""
    from test_route_dials import VERTICES, _trip

    router(standard_router())
    trip = _trip(VERTICES, 2.0, FLAT)
    deadline = routing.Deadline(routing.clock() + 30, 10)
    read = routing._exposure_read("standard", {"bicycle": {}}, trip, "weekend", deadline, {})
    assert read is not None
    exposure, lts4_m, parts = read
    assert routing._exposure("standard", {"bicycle": {}}, trip, "weekend", deadline, {}) == (
        exposure,
        lts4_m,
    )
    assert sum(m * w for m, w in parts["busy"].values()) == pytest.approx(exposure)
    assert parts["lts4"]["rated_m"] + parts["lts4"]["half35_m"] == pytest.approx(lts4_m)
