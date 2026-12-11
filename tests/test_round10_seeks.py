"""Round 10, the seeks (r9 panel 2026-12-11: Mountain Bike, Mountain Goat, Gravel).

- Mountain Bike reads LTS 4 as ridden (past the start's pass rule's cut), credits the
  singletrack a seek's route adds, and ranks a seek's route that rides more LTS 4 than the
  router's own only after the router's own has been searched (`routing.dirt_choice`,
  `routing._mtb_contest`, the plan).
- Mountain Goat's seek asks a second round, the biggest climbs not yet asked, where the first
  came to nothing after a forfeit (`hillseek.seek_more`), and the answer says what the busy
  charge and the approach's LTS 4 are made of.
- A loop's way back by a private drive is weighed at the drive's price where the loop is
  otherwise the way out (`refine.make_loop`).
"""

# ruff: noqa: F811 (the fixtures imported from test_route_dials are named as arguments)
from __future__ import annotations

import dataclasses

import pytest
from test_loop import OUT, LoopWorld, loop_context, loop_read, readings, two_leg_trip
from test_route_dials import (
    FLAT,
    _profile_trip,
    _ramp,
    db,
    facility_segments,  # noqa: F401 (fixture)
    good_body,
    post,
    router,  # noqa: F401 (fixture)
    standard_router,
)

from core import fit_round, hillseek, mtb, refine, routing
from routemaker import mtbmode

# --- Mountain Bike: the ranking ---------------------------------------------------------


def reading(
    length_m: float,
    singletrack_m: float = 0.0,
    path_m: float = 0.0,
    lts4_m: float = 0.0,
    sought_m: float = 0.0,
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
        sought_m=sought_m,
    )


class TestTheSeeksCredit:
    """r8 and r9 panels, Mountain Bike 4: the trail route was found and lost on length."""

    # Wakefield to Lake Accotink and Schaeffer Farms to Black Hill, as round 9 read them.
    WAKEFIELD = (reading(6690, 22, 2596), reading(8036, 1356, 2224))
    SCHAEFFER = (reading(12103, 906, 412), reading(13774, 2945, 412))

    @pytest.mark.parametrize("pair", [WAKEFIELD, SCHAEFFER])
    def test_the_singletrack_a_sought_route_adds_earns_its_riding(self, pair):
        own, found = pair
        # As round 9 ranked them: the seek's route loses by under 650 ranked metres.
        assert 0 < found.ranked_m - own.ranked_m < 650
        assert not mtbmode.better(found, own)
        sought = dataclasses.replace(found, sought_m=found.singletrack_m - own.singletrack_m)
        assert mtbmode.better(sought, own)

    def test_the_credit_is_a_price_not_a_rule(self):
        own = reading(6000, 0)
        # 1 km of singletrack for 3 km more riding is still not worth it ...
        far = reading(9000, 1000, sought_m=1000)
        assert not mtbmode.better(far, own)
        # ... and a route clear of LTS 4 still ranks before one that is not, whatever the trail.
        busy = reading(6500, 3000, lts4_m=200, sought_m=3000)
        assert not mtbmode.better(busy, own) and mtbmode.decided_by(busy, own) == "lts4"

    def test_the_number_is_the_documented_one(self):
        assert mtbmode.SEEK_CREDIT == mtbmode.TRAIL_WEIGHT == 0.5
        assert reading(1000, 400, sought_m=400).ranked_m == pytest.approx(
            reading(1000, 400).ranked_m - 200.0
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

    def test_a_seek_route_with_more_lts4_than_the_routers_own_is_a_contest(self, read_by_name):
        # Cabin John as round 9 read it: neither clear of LTS 4, the seek's route cheaper.
        read_by_name["own"] = (reading(12742, 5955, lts4_m=167), [])
        read_by_name["seek"] = (reading(12071, 8626, lts4_m=339), [])
        said: dict = {}
        chosen, info = choice([flagged("own"), flagged("seek")], readings=said)
        assert chosen == 1 and info["chosen"] is True
        assert info["routes"][1]["decided_by"] == "price"
        assert info["contest"]["lts4_m"] == 339.0 and info["contest"]["own_lts4_m"] == 167.0
        # The reading the plan ranks again, with the singletrack it adds credited.
        assert said[1].sought_m == 8626 - 5955 and info["routes"][1]["sought_m"] == 2671.0

    def test_a_seek_route_no_busier_is_kept_outright(self, read_by_name):
        read_by_name["own"] = (reading(12742, 5955, lts4_m=167), [])
        read_by_name["seek"] = (reading(12071, 8626, lts4_m=160), [])
        chosen, info = choice([flagged("own"), flagged("seek")])
        assert chosen == 1 and "contest" not in info
        # Nor one within the slack, however it compares.
        read_by_name["own"] = (reading(12742, 5955, lts4_m=0), [])
        read_by_name["seek"] = (reading(12071, 8626, lts4_m=40), [])
        chosen, info = choice([flagged("own"), flagged("seek")])
        assert chosen == 1 and "contest" not in info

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

    def test_a_route_that_cannot_be_read_keeps_the_routers_own_and_says_so(self, read_by_name):
        chosen, info = choice([flagged("own"), flagged("seek")])
        assert chosen == 0 and info["why"] == "unread" and info["chosen"] is False


class TestTheContest:
    """`routing._mtb_contest`: the seek's route against the router's own once searched."""

    SEEK = reading(12071, 8626, lts4_m=242, sought_m=2671)

    def contest(self, searched: dict, theirs=SEEK, cut=lambda trip: 0.0, ice=None):
        return routing._mtb_contest(
            flagged("seek"), theirs, searched, "mtb", {}, "weekend",
            routing.Deadline(routing.clock() + 30, 10), {}, 2, 2, cut, ice,
        )  # fmt: skip

    def test_a_searched_route_clear_of_lts4_is_kept(self, read_by_name):
        # Round 8's answer: the search took the router's own to 97 m, all of it walked.
        route = [stretch(500), stretch(97, 4), stretch(13000)]
        read_by_name["searched"] = (reading(13764, 5955, lts4_m=97), route)
        taken, said = self.contest(flagged("searched"), cut=lambda trip: 1874.0)
        assert taken is False
        assert said["kept"] == "own" and said["decided_by"] == "lts4"
        assert said["searched_lts4_m"] == 0.0 and said["lts4_m"] == 242.0
        assert said["searched_start_cut_m"] == 1874

    def test_where_the_search_finds_none_clear_the_price_decides(self, read_by_name):
        read_by_name["searched"] = (reading(12742, 5955, lts4_m=167), [])
        taken, said = self.contest(flagged("searched"))
        assert taken is True
        assert said["kept"] == "seek" and said["decided_by"] == "price"
        assert said["ranked_m"] < said["searched_ranked_m"]

    def test_a_searched_route_that_cannot_be_read_stays(self, read_by_name):
        taken, said = self.contest(flagged("searched"))
        assert taken is False and said == {"kept": "own", "decided_by": None, "why": "unread"}

    def test_on_a_plan_for_ice_the_searched_route_carries_its_ice(self, read_by_name):
        read_by_name["searched"] = (reading(12742, 5955, lts4_m=167), [])
        # 3,000 s of ice on the searched route: more than the seek's route's price.
        taken, said = self.contest(flagged("searched"), ice=lambda trip: 3000.0)
        assert taken is True and said["searched_ranked_m"] > 20000
        # Unread ice: not compared by two prices.
        taken, said = self.contest(flagged("searched"), ice=lambda trip: None)
        assert taken is False and said["why"] == "unread"


@db
class TestThePlanRunsTheContest:
    """The plan itself (`routing._plan`), the seek's route and the readings given: the calm
    search runs on the router's own route before the seek's route is ranked on price."""

    @pytest.fixture
    def plan(self, client, facility_segments, router, monkeypatch):
        monkeypatch.setattr(routing, "weekend_closure_near", lambda points: False)
        router(standard_router())
        searched: list[dict] = []
        real_refine = refine.refine

        def seek(kind, trips, *args, **kwargs):
            return hillseek.Seek(trips=[{**trips[0], "sought": True}], legs=[(0,)])

        def search(trip, ctx):
            searched.append(trip)
            found, info = real_refine(trip, ctx)
            return {**found, "searched": True}, info

        def reading_of(trip, *args, **kwargs):
            if trip.get("sought"):
                return reading(12071, 8626, lts4_m=339), [], []
            # The search clears the router's own, or it does not (`clear`).
            lts4 = (0.0 if clear[0] else 167.0) if trip.get("searched") else 167.0
            return reading(12742, 5955, lts4_m=lts4), [], []

        clear = [True]
        monkeypatch.setattr(routing, "dirt_seek", seek)
        monkeypatch.setattr(refine, "refine", search)
        monkeypatch.setattr(mtb, "reading_of", reading_of)

        def run(found_clear: bool) -> tuple[dict, list]:
            clear[0] = found_clear
            del searched[:]
            body = post(client, {**good_body("mountain-bike"), "when": "weekend"}).json()
            return body, searched

        return run

    def test_a_route_clear_of_lts4_found_by_the_search_is_the_answer(self, plan):
        body, searched = plan(True)
        # The search ran, on the router's own route.
        assert len(searched) == 1 and not searched[0].get("sought")
        seek = body["dirt_seek"]
        assert seek["chosen"] is False and seek["why"] == "not_better"
        assert seek["contest"]["kept"] == "own" and seek["contest"]["decided_by"] == "lts4"
        assert seek["contest"]["searched_lts4_m"] == 0.0 and seek["contest"]["lts4_m"] == 339.0
        assert body["mtb"]["lts4_m"] == 0.0
        assert body["calm_search"] is not None

    def test_where_the_search_clears_nothing_the_seeks_route_is_kept_as_before(self, plan):
        body, searched = plan(False)
        assert len(searched) == 1
        seek = body["dirt_seek"]
        assert seek["chosen"] is True and seek["why"] is None
        assert seek["contest"]["kept"] == "seek" and seek["contest"]["decided_by"] == "price"
        # Answered as a kept seek's route is: its own reading, no fit round, no search said.
        assert body["mtb"]["lts4_m"] == 339.0 and body["mtb"]["singletrack_m"] == 8626.0
        assert body["fit_round"] is None and body["calm_search"] is None


# --- Mountain Goat: the second round ------------------------------------------------------

START, END = (-77.0, 38.9), (-77.0, 39.0)


def climb(name: str, lon: float, lat: float, gain_m: float, category: str = "5") -> hillseek.Climb:
    """A climb 600 m long running north from (lon, lat)."""
    line = ((lon, lat), (lon, lat + 0.0054))
    return hillseek.Climb(
        id=name, name=name, category=category, length_m=600.0, gain_m=gain_m,
        grade_pct=gain_m / 6.0, line=line,
    )  # fmt: skip


class TestTheSecondRound:
    """r9 panel, Mountain Goat 1: three short climbs on the line were asked, all came back,
    the winner forfeited, and Porter Street (Category 4, seventh in the list) was never
    asked."""

    # Three small climbs on the line and a big one off it, which `propose` ranks last.
    ON_LINE = [climb(f"small{i}", -77.0, 38.91 + 0.02 * i, 45.0 + i) for i in range(3)]
    # Category 4, 98 m, a kilometre long and running away from the end (Porter Street's
    # shape): ridden back down, so its estimated net is under the small ones'.
    BIG = hillseek.Climb(
        id="big", name="big", category="4", length_m=1000.0, gain_m=98.0, grade_pct=9.8,
        line=((-77.02, 38.96), (-77.02, 38.951)),
    )  # fmt: skip
    CLIMBS = [*ON_LINE, BIG]
    LEG = hillseek.Leg(0, START, END, 20_000.0)

    def seek(self, left=lambda: 30.0):
        asked: list = []

        def ask(by_leg):
            asked.append(by_leg[0])
            return {"legs": [{"shape": f"route{len(asked)}"}]}

        out = hillseek.seek_legs(self.CLIMBS, [self.LEG], ask, left)
        return out, asked, ask

    def test_the_first_round_stops_at_three_usable_routes(self):
        out, asked, _ask = self.seek()
        # The two best alone and then the pair of them: three usable routes, and it stops.
        assert out.asked == 3 and len(out.trips) == 3
        assert [[c.id for c in climbs] for climbs in out.asked_for] == [
            ["small2"], ["small1"], ["small1", "small2"],
        ]  # fmt: skip
        # Every proposal a call was started for is kept, for the second round.
        assert [[c.id for c in proposal[1]] for proposal in out.tried] == [
            ["small2"], ["small1"], ["small1", "small2"],
        ]  # fmt: skip

    def test_the_second_round_asks_the_biggest_climb_not_yet_asked(self):
        out, asked, ask = self.seek()
        more = hillseek.seek_more(out, self.CLIMBS, [self.LEG], ask, lambda: 30.0)
        # The big climb first, then the small one the first round never reached.
        assert len(more) == 2 and more == out.trips[-2:]
        assert out.asked_for[-2:] == [(self.BIG,), (self.ON_LINE[0],)]
        assert out.legs[-2:] == [(0,), (0,)] and len(out.legs) == len(out.trips)
        assert hillseek.vias_of((self.BIG,)) in asked[3:]
        assert out.second == {"asked": 2, "found": 2, "why": None}
        assert out.info()["second_round"] == {"asked": 2, "found": 2, "why": None}

    def test_the_biggest_first_by_category_then_height(self):
        behind = hillseek.propose_behind(
            [*self.ON_LINE, self.BIG], [frozenset(("small2",))], START, END, 20_000.0
        )
        assert [c.id for (c,) in behind] == ["big", "small1", "small0"]

    def test_with_nothing_left_or_no_time_it_says_why(self):
        out, _asked, ask = self.seek()
        hillseek.seek_more(out, self.CLIMBS, [self.LEG], ask, lambda: 30.0)
        # Everything asked now.
        assert hillseek.seek_more(out, self.CLIMBS, [self.LEG], ask, lambda: 30.0) == []
        assert out.second == {"asked": 0, "found": 0, "why": "none_left"}
        out, asked, ask = self.seek()
        calls = len(asked)
        assert hillseek.seek_more(out, self.CLIMBS, [self.LEG], ask, lambda: 0.5) == []
        assert out.second["why"] == "time" and len(asked) == calls
        assert hillseek.seek_more(out, None, [self.LEG], ask, lambda: 30.0) == []
        assert out.second["why"] == "no_climbs"

    def test_a_route_of_no_use_is_counted_and_not_added(self):
        out, _asked, ask = self.seek()
        more = hillseek.seek_more(
            out, self.CLIMBS, [self.LEG], ask, lambda: 30.0, usable=lambda trip, p: "retrace"
        )
        assert more == [] and out.second == {"asked": 2, "found": 0, "why": None}
        assert out.dropped["retrace"] == 2


@db
class TestThePlanAsksTheSecondRound:
    def test_after_a_forfeit_the_seek_asks_on_and_the_choice_is_made_again(
        self, client, facility_segments, router, monkeypatch
    ):
        router(standard_router())
        rounds: list[int] = []

        def seek(trips, *args, **kwargs):
            out = hillseek.Seek(trips=[dict(trips[0])], asked_for=[()], legs=[(0,)])

            def more():
                out.trips.append(dict(trips[0]))
                out.legs.append((0,))
                return [out.trips[-1]]

            out.more = more
            return out

        def choose(trips, *args, said=None, **kwargs):
            rounds.append(len(trips))
            said.clear()
            if len(rounds) == 1:
                # The first round: the winner forfeits, and the direct route stays.
                forfeited = [{"lts4_m": 305.0, "roller_m": 75.2, "net_m": -65.9}]
                said.update(why="not_worth", climb_m=43.4, needs_m=57.1, forfeited=forfeited)
                return 0
            said.update(why=None, climb_m=121.4, needs_m=95.0)
            return len(trips) - 1

        monkeypatch.setattr(routing, "hill_seek", seek)
        monkeypatch.setattr(routing, "choose_climb", choose)
        body = post(client, good_body("mountain-goat")).json()
        # Chosen again with the second round's route among them, and that route kept.
        assert len(rounds) == 2 and rounds[1] == rounds[0] + 1
        worth = body["hills_seek"]["worth"]
        assert body["hills_seek"]["chosen"] == rounds[1] - 1
        assert worth["why"] is None and worth["climb_m"] == 121.4
        assert worth["first_round"]["why"] == "not_worth"
        assert worth["first_round"]["forfeited"][0]["lts4_m"] == 305.0

    def test_with_no_forfeit_nothing_more_is_asked(
        self, client, facility_segments, router, monkeypatch
    ):
        router(standard_router())
        asked: list[int] = []

        def seek(trips, *args, **kwargs):
            out = hillseek.Seek(trips=[dict(trips[0])], asked_for=[()], legs=[(0,)])
            out.more = lambda: asked.append(1) or []
            return out

        def choose(trips, *args, said=None, **kwargs):
            said.clear()
            said.update(why="not_worth", climb_m=10.0, needs_m=57.1)
            return 0

        monkeypatch.setattr(routing, "hill_seek", seek)
        monkeypatch.setattr(routing, "choose_climb", choose)
        body = post(client, good_body("mountain-goat")).json()
        assert asked == [] and "first_round" not in body["hills_seek"]["worth"]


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


# --- A loop's way back by a private drive --------------------------------------------------


def with_drive(read: refine.Analysis, runs: int = 1) -> refine.Analysis:
    """`read` with `runs` private drives of 400 m ridden through on its way back, well clear
    of the plan's points."""
    for run in range(runs):
        for i in range(55 + 8 * run, 59 + 8 * run):
            read.pieces[i] = dataclasses.replace(read.pieces[i], use=fit_round.DRIVE_USE)
    return read


class TestALoopsWayBackByAPrivateDrive:
    """r7 to r9 panels, Gravel: Poolesville to Sugarloaf and back, `refused: {through: 4,
    spur: 2}`, 100% the way out."""

    @pytest.fixture(autouse=True)
    def in_turn(self, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 1

    def world(self, monkeypatch, km: float, runs: int = 1, back=None):
        found = readings(DRIVE=back or list(range(101, 141)))
        with_drive(found[("out", "DRIVE")], runs)
        return LoopWorld(monkeypatch, found, [("DRIVE", km)])

    def test_it_is_taken_where_the_repeat_it_saves_pays_the_drives_price(self, monkeypatch):
        self.world(monkeypatch, 4.0)
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "DRIVE"]
        assert info["fallback"] is None and info["overlap_pct"] == 0.0
        # One drive at 600 s, 0.5 s a quiet metre: 1,200 m, against half of 4,000 m saved.
        assert info["through"] == {
            "taken": True, "runs": 1, "charge_m": 1200.0, "longer_m": 0.0, "saved_m": 4000.0,
            "worth_m": 2000.0, "overlap_pct": 0.0,
        }  # fmt: skip
        assert "through" not in info["refused"]

    def test_two_drives_cost_more_than_the_repeat_is_worth(self, monkeypatch):
        self.world(monkeypatch, 4.0, runs=2)
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["fallback"] == "out_and_back"
        assert info["refused"]["through"] == 1
        assert info["through"]["taken"] is False and info["through"]["charge_m"] == 2400.0

    def test_its_extra_length_counts_with_the_charge(self, monkeypatch):
        # 900 m longer and one drive: 2,100 m against 2,000 m.
        self.world(monkeypatch, 4.9)
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["through"]["longer_m"] == pytest.approx(900.0)
        assert info["through"]["taken"] is False

    def test_another_way_back_that_is_a_loop_is_taken_before_it(self, monkeypatch):
        found = readings(DRIVE=list(range(101, 141)), CLEAN=list(range(201, 241)))
        with_drive(found[("out", "DRIVE")])
        LoopWorld(monkeypatch, found, [("DRIVE", 4.0), ("CLEAN", 4.4)])
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "CLEAN"]
        assert info["refused"]["through"] == 1 and "through" not in info

    def test_one_that_is_still_the_way_out_is_not(self, monkeypatch):
        # A drive, and then 95% of the way out again.
        back = [*range(101, 103), *reversed(OUT[:38])]
        self.world(monkeypatch, 4.0, back=back)
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["fallback"] == "out_and_back"

    def test_the_readings_are_the_ones_the_test_means(self):
        read = with_drive(loop_read(OUT, list(range(101, 141))))
        ctx = loop_context()
        assert len(fit_round.through_runs(read.pieces, read.rated_classes, ctx.points)) == 1
        assert fit_round.adds_through(read, loop_read(OUT, list(reversed(OUT))), ctx)
