"""The fit round (`core.fit_round`, route-fitness review 2026-12-10), with the router and the
route's reading faked: a private drive ridden through, unknown surface under a road bike, and
rough unpaved path on an everyday ride.
"""

from __future__ import annotations

import pytest
from test_refine import BASE, context, event

from core import fit_round, refine, route_cache, routing

EVERY = fit_round.Rules(through=True, unknown_surface=True, rough=True)


def read_of(spec: list[tuple], cost_s: float) -> refine.Analysis:
    """A route read: one 100 m piece per (use, names, tier, unpaved, rough), east along BASE's
    latitude from 1 km out."""
    pieces = [
        routing.Piece(i + 1, BASE[0] + 0.012 + i * 1.15e-3, BASE[1], 100.0, names=names, use=use)
        for i, (use, names, _tier, _unpaved, _rough) in enumerate(spec)
    ]
    classes = [
        routing.PieceClass(tier, "none", unpaved, rough=rough)
        for _use, _names, tier, unpaved, rough in spec
    ]
    tiers = [row[2] for row in spec]
    return refine.Analysis(
        length_m=100.0 * len(spec),
        cost_s=cost_s,
        exposure_m=100.0 * (tiers.count("3") + 2 * tiers.count("4")),
        climb_m=0.0,
        pieces=pieces,
        classes=classes,
        events=[],
        lts4_m=100.0 * tiers.count("4"),
        lts3_m=100.0 * tiers.count("3"),
    )


STREET = ("road", ("Elm Street",), "2", False, False)
LTS3 = ("road", ("Main Street",), "3", False, False)
LTS4 = ("road", ("The Pike",), "4", False, False)
DRIVE = ("driveway", (), "1", None, False)
LANE = ("service_road", (), "1", None, False)
NAMED = ("service_road", ("Park Road",), "1", False, False)
DIRT = ("path", (), "1", True, True)
GRAVEL = ("path", (), "1", True, False)


def trip(name: str) -> dict:
    return {"legs": [{"shape": name}], "summary": {"length": 2.0}}


class Fake:
    """The router (answers `answers` in turn; an exception is raised) and the readings."""

    def __init__(self, monkeypatch, readings: dict, *answers):
        self.asked: list[dict] = []
        self.answers = list(answers)
        monkeypatch.setattr(
            refine,
            "analyse",
            lambda trip, ctx, deadline, with_events=True: readings[trip["legs"][0]["shape"]],
        )
        monkeypatch.setattr(routing, "_call", self.call)

    def call(self, variant, endpoint, payload, deadline):
        assert endpoint == "route"
        self.asked.append(payload)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}


def ctx_for():
    ctx = context()
    ctx.points = [[BASE[0], BASE[1]], [BASE[0] + 0.05, BASE[1]]]
    return ctx


def test_the_rules_by_ride_type() -> None:
    assert fit_round.rules_for("default") == fit_round.Rules(True, False, True)
    # Road Bike: every known unpaved metre, in place of the rough rule.
    assert fit_round.rules_for("road-bike") == fit_round.Rules(True, True, False, True)
    # Gravel, Mountain Goat and Mountain Bike ride dirt on purpose; so does Easy MTB trails.
    for name in ("gravel", "mountain-goat", "mountain-bike"):
        assert fit_round.rules_for(name) == fit_round.Rules(True, False, False)
    assert fit_round.rules_for("default", easy_mtb=True).rough is False


class TestThroughRuns:
    """Review 04, finding 3: OSM way 5965417 (`service=driveway`, 1.8 km from Peach Tree Road
    to Beallsville Road) ridden end to end."""

    def runs(self, spec, points=None):
        read = read_of(spec, 0.0)
        return fit_round.through_runs(read.pieces, read.classes, points or ctx_for().points)

    def test_a_long_driveway_or_unnamed_service_road_is_one(self) -> None:
        assert self.runs([STREET] * 3 + [DRIVE] * 4 + [STREET] * 3) == [[3, 4, 5, 6]]
        assert self.runs([STREET] * 3 + [LANE] * 4 + [STREET] * 3) == [[3, 4, 5, 6]]
        # The two together are one run.
        assert self.runs([STREET] + [LANE] * 2 + [DRIVE] * 2 + [STREET]) == [[1, 2, 3, 4]]

    def test_a_short_link_or_a_named_service_road_is_not(self) -> None:
        assert self.runs([STREET] * 3 + [DRIVE] * 3 + [STREET] * 3) == []
        assert self.runs([STREET] * 3 + [NAMED] * 8 + [STREET] * 3) == []

    def test_a_service_road_the_table_makes_a_path_is_not(self) -> None:
        read = read_of([STREET] * 3 + [LANE] * 4 + [STREET] * 3, 0.0)
        classes = [routing.PieceClass("1", "path") if 3 <= i <= 6 else c for i, c in
                   enumerate(read.classes)]  # fmt: skip
        assert fit_round.through_runs(read.pieces, classes, ctx_for().points) == []

    def test_one_a_point_of_the_plan_is_on_is_entered_to_stop_there(self) -> None:
        spec = [STREET] * 3 + [DRIVE] * 6 + [STREET] * 3
        read = read_of(spec, 0.0)
        stop = [read.pieces[5].lon, read.pieces[5].lat]
        assert self.runs(spec, [*ctx_for().points, stop]) == []

    def test_a_start_at_the_end_of_one_long_straight_piece_is_on_it(self) -> None:
        """A piece's place is its middle: a lane drawn as one 700 m stretch, the plan's start
        at its end, is 350 m from that middle and still the rider's own lane."""
        east = 1.15e-5  # degrees of longitude a metre at BASE's latitude, as `read_of`
        lane = routing.Piece(1, BASE[0] + 350 * east, BASE[1], 700.0, use="driveway")
        street = routing.Piece(2, BASE[0] + 750 * east, BASE[1], 100.0, use="road")
        classes = [routing.PieceClass("1", "none"), routing.PieceClass("2", "none")]
        far = [BASE[0] + 0.05, BASE[1]]
        assert fit_round.through_runs([lane, street], classes, [[BASE[0], BASE[1]], far]) == []
        # Ridden through from elsewhere, it is one.
        away = [BASE[0] - 0.05, BASE[1]]
        assert fit_round.through_runs([lane, street], classes, [away, far]) == [[0]]


ON_DRIVE = read_of([STREET] * 4 + [LANE] * 12 + [STREET] * 4, 2000.0)
ROUND_IT = read_of([STREET] * 26, 2400.0)


def test_a_private_drive_ridden_through_pays_the_destination_only_charge(monkeypatch) -> None:
    fake = Fake(monkeypatch, {"drive": ON_DRIVE, "round": ROUND_IT}, trip("round"))
    ctx = ctx_for()
    # 400 cost seconds more by the router's own count: under the 600 s the graph charges a
    # destination-only way, so with the charge on the way round is the better route.
    assert 0 < ROUND_IT.score(ctx) - ON_DRIVE.score(ctx) < fit_round.THROUGH_S
    answered, info = fit_round.settle(trip("drive"), ctx, fit_round.rules_for("default"))
    assert answered["legs"][0]["shape"] == "round"
    # Both routes' figures are on the answer where a way round was taken (r8), with the worth
    # rule's two sides: 600 m more riding, all inside what the 600 s charge is worth.
    taken = info.pop("taken_routes")["through"]
    assert taken["replaced"]["through_m"] == 1200.0 and taken["taken"]["through_m"] == 0.0
    assert (taken["replaced"]["length_m"], taken["taken"]["length_m"]) == (2000.0, 2600.0)
    assert taken["worth"] == {"saved_m": 0.0, "charge_m": 0.0}
    assert info == {
        "through_m": 0.0,
        "unknown_surface_m": 0.0,
        "rough_m": 0.0,
        "unpaved_m": 0.0,
        "asked": 1,
        "taken": ["through"],
        "limited": None,
        "refused": {},
        # R12_D: a way round that rides no drive, and what the tests would have said (none
        # refused it: it is the better route with the charge on).
        "drive_closed": {
            "through_m": 1200.0,
            "lts4_m": 0.0,
            "lts3_m": 0.0,
            "added_m": 600.0,
            "overruled": None,
        },
    }
    (payload,) = fake.asked
    assert "alternates" not in payload
    excluded = payload["exclude_locations"]
    lons = [p.lon for p in ON_DRIVE.pieces[4:16]]
    assert excluded and all(min(lons) <= x["lon"] <= max(lons) for x in excluded)
    # And the later ways round keep off it too.
    assert ctx.level_excludes == excluded


def test_a_way_round_that_costs_more_than_the_charge_is_still_taken(monkeypatch) -> None:
    """R12_D (Stephen, 2026-12-11: "Closed when a way round exists"): a private drive is not
    ridden where a way without one exists, whatever the way round costs."""
    far = read_of([STREET] * 40, 2700.0)
    Fake(monkeypatch, {"drive": ON_DRIVE, "far": far}, trip("far"))
    answered, info = fit_round.settle(trip("drive"), ctx_for(), fit_round.rules_for("default"))
    assert answered["legs"][0]["shape"] == "far"
    assert info["asked"] == 1 and info["taken"] == ["through"] and info["through_m"] == 0.0
    assert info["refused"] == {}
    # The answer says what the score would have done, and the way round's figures.
    assert info["drive_closed"] == {
        "through_m": 1200.0,
        "lts4_m": 0.0,
        "lts3_m": 0.0,
        "added_m": 2000.0,
        "overruled": "score",
    }


def test_a_way_round_onto_a_busy_road_is_still_taken(monkeypatch) -> None:
    """R12_D: even a much busier way round (the fresh-trip judge, offroad pattern B:
    Dickerson, Cunningham, Lido and Meadowood kept their drives for a busier way round)."""
    busy = read_of([STREET] * 4 + [LTS4] * 13 + [STREET] * 4, 2010.0)
    Fake(monkeypatch, {"drive": ON_DRIVE, "busy": busy}, trip("busy"))
    answered, info = fit_round.settle(trip("drive"), ctx_for(), fit_round.rules_for("default"))
    assert answered["legs"][0]["shape"] == "busy" and info["taken"] == ["through"]
    closed = info["drive_closed"]
    assert closed["overruled"] == "busier" and closed["lts4_m"] == 1300.0
    assert closed["through_m"] == 1200.0 and closed["added_m"] == 100.0


def test_nothing_to_price_asks_nothing(monkeypatch) -> None:
    plain = read_of([STREET] * 10 + [DRIVE] * 2 + [GRAVEL] * 8 + [DIRT] * 3, 2000.0)
    fake = Fake(monkeypatch, {"plain": plain})
    answered, info = fit_round.settle(trip("plain"), ctx_for(), EVERY)
    assert answered["legs"][0]["shape"] == "plain" and not fake.asked
    # 300 m of rough path is under the least worth asking round; gravel is not rough.
    assert info["rough_m"] == 300.0 and info["asked"] == 0 and info["limited"] is None


class TestRoughPath:
    """Review 02, finding 4: Baltimore Penn Station to Linthicum at stress 80 rode 1.4 mi of
    rough unpaved path, longer and no calmer than the paved plan."""

    ON_DIRT = read_of([STREET] * 4 + [DIRT] * 12 + [STREET] * 4, 2000.0)
    PAVED = read_of([STREET] * 21, 2150.0)

    def test_an_everyday_ride_reads_it_at_about_lts_2_5(self, monkeypatch) -> None:
        Fake(monkeypatch, {"dirt": self.ON_DIRT, "paved": self.PAVED}, trip("paved"))
        ctx = ctx_for()
        assert self.ON_DIRT.score(ctx) < self.PAVED.score(ctx)
        found = fit_round.find(self.ON_DIRT, fit_round.rules_for("default"), ctx.points)
        # Half of what a metre of LTS 3 adds in the router's own cost, a metre.
        assert fit_round.charge_m(found, ctx) == pytest.approx(
            0.5 * refine.lts3_added_m(ctx) * 1200.0
        )
        answered, info = fit_round.settle(trip("dirt"), ctx, fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "paved"
        assert info["taken"] == ["rough"] and info["rough_m"] == 0.0

    def test_a_way_round_onto_lts_3_for_its_whole_length_is_not_taken(self, monkeypatch) -> None:
        # A rough metre counts half an LTS 3 metre: 1.3 km of LTS 3 for 1.2 km of dirt is busier.
        busy = read_of([STREET] * 4 + [LTS3] * 13 + [STREET] * 4, 2010.0)
        Fake(monkeypatch, {"dirt": self.ON_DIRT, "busy": busy}, trip("busy"))
        answered, info = fit_round.settle(trip("dirt"), ctx_for(), fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "dirt" and info["taken"] == []

    def test_a_shorter_calmer_way_round_with_a_red_junction_is_taken_by_the_worth_rule(
        self, monkeypatch
    ) -> None:
        """The r5 panel, Default 2: Penn Station to Linthicum at 80 went back onto 2,223 m of
        rough dirt. The paved way round was 1.0 mi shorter with 342 m less LTS 3, but a red
        junction on it weighed twice in the score (its cost, and RED_DETOUR_S again), so the
        round refused it on "score". The worth rule weighs the red once, at the LTS 4 weight."""
        on_dirt = read_of([STREET] * 4 + [LTS3] * 14 + [DIRT] * 22 + [STREET] * 4, 2000.0)
        paved = read_of([STREET] * 24 + [LTS3] * 3, 2000.0)
        paved.events = [event(1500.0, 3300.0)]
        ctx = ctx_for()
        rules = fit_round.rules_for("default")
        dirt_found = fit_round.find(on_dirt, rules, ctx.points)
        paved_found = fit_round.find(paved, rules, ctx.points)
        # The score alone refuses it.
        paved.cost_s += fit_round.priced_score(on_dirt, dirt_found, ctx) - paved.score(ctx) + 50
        assert fit_round.priced_score(paved, paved_found, ctx) > fit_round.priced_score(
            on_dirt, dirt_found, ctx
        )
        assert paved.red_m > 0
        Fake(monkeypatch, {"dirt": on_dirt, "paved": paved}, trip("paved"))
        answered, info = fit_round.settle(trip("dirt"), ctx, rules)
        assert answered["legs"][0]["shape"] == "paved"
        assert info["taken"] == ["rough"] and info["refused"] == {}

    def test_a_refused_way_round_says_its_figures(self, monkeypatch) -> None:
        busy = read_of([STREET] * 4 + [LTS3] * 13 + [STREET] * 4, 2010.0)
        Fake(monkeypatch, {"dirt": self.ON_DIRT, "busy": busy}, trip("busy"))
        _answered, info = fit_round.settle(trip("dirt"), ctx_for(), fit_round.rules_for("default"))
        figures = info["refused_routes"]["rough"]
        assert figures["kept"]["rough_m"] == 1200.0 and figures["kept"]["length_m"] == 2000.0
        assert figures["way_round"]["lts3_m"] == 1300.0 and figures["way_round"]["rough_m"] == 0

    @pytest.mark.parametrize("name", ["gravel", "mountain-goat", "mountain-bike"])
    def test_the_dirt_ride_types_do_not_pay(self, name, monkeypatch) -> None:
        fake = Fake(monkeypatch, {"dirt": self.ON_DIRT}, trip("paved"))
        answered, info = fit_round.settle(trip("dirt"), ctx_for(), fit_round.rules_for(name))
        assert answered["legs"][0]["shape"] == "dirt" and not fake.asked
        assert info["rough_m"] == 0.0


class TestUnknownSurface:
    """Review 01, finding 4: Road Bike rode a mile of farm lane the map knows no surface for
    as paved."""

    # A named service road, so it is no through run: the surface alone is priced.
    FARM = ("service_road", ("Farm Lane",), "1", None, False)
    ON_LANE = read_of([STREET] * 4 + [FARM] * 12 + [STREET] * 4, 2000.0)
    PAVED = read_of([STREET] * 24, 2300.0)

    def test_road_bike_pays_for_it_as_packed_gravel(self, monkeypatch) -> None:
        Fake(monkeypatch, {"lane": self.ON_LANE, "paved": self.PAVED}, trip("paved"))
        ctx = ctx_for()
        found = fit_round.find(self.ON_LANE, fit_round.rules_for("road-bike"), ctx.points)
        assert found.runs == [] and found.metres("unknown_surface") == 1200.0
        # Three times a paved metre, of which the router counted one.
        assert fit_round.charge_m(found, ctx) == pytest.approx(2.0 * 1200.0)
        answered, info = fit_round.settle(trip("lane"), ctx, fit_round.rules_for("road-bike"))
        assert answered["legs"][0]["shape"] == "paved" and info["taken"] == ["unknown_surface"]

    def test_other_ride_types_do_not(self, monkeypatch) -> None:
        fake = Fake(monkeypatch, {"lane": self.ON_LANE}, trip("paved"))
        answered, info = fit_round.settle(trip("lane"), ctx_for(), fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "lane" and not fake.asked

    def test_a_known_surface_or_a_short_link_is_not_priced(self) -> None:
        paved = ("service_road", ("Farm Lane",), "1", False, False)
        read = read_of([STREET] * 4 + [paved] * 12 + [self.FARM] * 3 + [STREET] * 4, 0.0)
        found = fit_round.find(read, fit_round.rules_for("road-bike"), ctx_for().points)
        assert found.unknown == []


class TestKnownUnpaved:
    """Residual review A, finding 5: Road Bike from Poolesville to Sugarloaf, planned on the
    standard graph, rode 2.1 mi of gravel road the map knows is unpaved and not rough."""

    ON_GRAVEL = read_of([STREET] * 4 + [GRAVEL] * 12 + [STREET] * 4, 2000.0)
    PAVED = read_of([STREET] * 24, 2300.0)

    def test_road_bike_pays_for_every_known_unpaved_metre(self, monkeypatch) -> None:
        Fake(monkeypatch, {"gravel": self.ON_GRAVEL, "paved": self.PAVED}, trip("paved"))
        ctx = ctx_for()
        found = fit_round.find(self.ON_GRAVEL, fit_round.rules_for("road-bike"), ctx.points)
        assert found.metres("unpaved") == 1200.0 and found.rough == []
        # As packed gravel: three times a paved metre, of which the router counted one.
        assert fit_round.charge_m(found, ctx) == pytest.approx(2.0 * 1200.0)
        answered, info = fit_round.settle(trip("gravel"), ctx, fit_round.rules_for("road-bike"))
        assert answered["legs"][0]["shape"] == "paved"
        assert info["taken"] == ["unpaved"] and info["asked"] == 1 and info["unpaved_m"] == 0.0

    def test_rough_dirt_is_priced_once_on_road_bike(self, monkeypatch) -> None:
        dirt = read_of([STREET] * 4 + [DIRT] * 12 + [STREET] * 4, 2000.0)
        fake = Fake(monkeypatch, {"dirt": dirt, "paved": self.PAVED}, trip("paved"))
        answered, info = fit_round.settle(trip("dirt"), ctx_for(), fit_round.rules_for("road-bike"))
        assert len(fake.asked) == 1 and info["rough_m"] == 0.0

    def test_other_ride_types_ride_smooth_gravel_unpriced(self, monkeypatch) -> None:
        fake = Fake(monkeypatch, {"gravel": self.ON_GRAVEL}, trip("paved"))
        answered, info = fit_round.settle(trip("gravel"), ctx_for(), fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "gravel" and not fake.asked
        assert info["unpaved_m"] == 0.0


class TestUnpavedPathAtSpeed:
    """R5 panel 2026-12-11, cross-cutting 5: E-bike from Baltimore Penn Station to Towson rode
    922 m of unpaved Stony Run Walking Path at 24 km/h, the all-paved plan 2.5 min quicker;
    Tandem rode 1,262 m of the Mall's gravel walks beside paved Madison Drive."""

    WALK = ("path", (), "1", True, False)
    PAVED = read_of([STREET] * 21, 2080.0)

    @staticmethod
    def on_walk(cost_s: float = 2000.0) -> refine.Analysis:
        read = read_of([STREET] * 4 + [TestUnpavedPathAtSpeed.WALK] * 10 + [STREET] * 4, cost_s)
        read.classes = [
            routing.PieceClass(c[0], "path", c.unpaved, rough=c.rough) if 4 <= i < 14 else c
            for i, c in enumerate(read.classes)
        ]
        return read

    @pytest.mark.parametrize("name", ["ebike", "tandem", "fast", "cargo"])
    def test_a_ride_at_speed_or_minding_its_surface_pays(self, name, monkeypatch) -> None:
        walk = self.on_walk()
        Fake(monkeypatch, {"walk": walk, "paved": self.PAVED}, trip("paved"))
        ctx = ctx_for()
        assert walk.score(ctx) < self.PAVED.score(ctx)
        rules = fit_round.rules_for(name)
        assert rules.unpaved_path and not rules.unpaved
        found = fit_round.find(walk, rules, ctx.points)
        # Two paved metres a metre, of which the router counted one.
        assert fit_round.charge_m(found, ctx) == pytest.approx(1.0 * 1000.0)
        answered, info = fit_round.settle(trip("walk"), ctx, rules)
        assert answered["legs"][0]["shape"] == "paved" and info["taken"] == ["unpaved"]

    @pytest.mark.parametrize("name", ["default", "novice", "group-ride", "gravel", "road-bike"])
    def test_not_on_an_everyday_pace_a_dirt_ride_or_road_bike(self, name) -> None:
        assert fit_round.rules_for(name).unpaved_path is False

    def test_the_riders_own_speed_and_all_paved_count(self) -> None:
        fast = {"bicycle": {"bicycle_type": "Hybrid", "cycling_speed": 26.0}}
        paved = {"bicycle": {"bicycle_type": "Hybrid", "avoid_bad_surfaces": 0.9}}
        slow = {"bicycle": {"bicycle_type": "Hybrid", "cycling_speed": 16.0}}
        assert fit_round.rules_for("default", costing_block=fast).unpaved_path
        assert fit_round.rules_for("default", costing_block=paved).unpaved_path
        assert not fit_round.rules_for("ebike", costing_block=slow).unpaved_path
        assert not fit_round.rules_for("default", True, fast).unpaved_path
        # Group Ride's winding round prices its unpaved metres (`winding_round.surface_s`):
        # not twice, even planned at speed.
        assert not fit_round.rules_for("group-ride", costing_block=fast).unpaved_path

    def test_an_unpaved_road_or_a_rough_path_is_not_priced_twice(self) -> None:
        road = read_of([STREET] * 4 + [GRAVEL] * 10 + [STREET] * 4, 0.0)
        assert fit_round.find(road, fit_round.rules_for("ebike"), ctx_for().points).unpaved == []
        dirt = self.on_walk()
        dirt.classes = [
            routing.PieceClass(c[0], c[1], c.unpaved, rough=True) if c.unpaved else c
            for c in dirt.classes
        ]
        found = fit_round.find(dirt, fit_round.rules_for("ebike"), ctx_for().points)
        assert found.unpaved == [] and found.metres("rough") == 1000.0

    def test_a_way_round_dearer_than_the_charge_is_not_taken(self, monkeypatch) -> None:
        # 1 km of walk is charged 1 km of quiet riding; a way round dearer than that is not.
        ctx = ctx_for()
        long_way = read_of([STREET] * 18, 2000.0 + 1500.0 * ctx.quiet_cost)
        Fake(monkeypatch, {"walk": self.on_walk(), "long": long_way}, trip("long"))
        answered, info = fit_round.settle(trip("walk"), ctx, fit_round.rules_for("ebike"))
        assert answered["legs"][0]["shape"] == "walk" and info["refused"] == {"unpaved": "score"}

    def test_the_worth_rule_round_rough_dirt_counts_the_charge_as_distance(self) -> None:
        # The integration of #1640 with #1642's `worth_round`: a way round 1 km of rough dirt
        # (worth 500 m of LTS 3) onto 1 km of walk, 300 m longer, adds 300 m and the walk's
        # charge, 1 km more of paved riding, so the worth rule does not take it; without the
        # charge it would.
        ctx = ctx_for()
        rules = fit_round.rules_for("ebike")
        dirt = read_of([STREET] * 4 + [DIRT] * 10 + [STREET] * 4, 2000.0)
        walk = read_of([STREET] * 4 + [TestUnpavedPathAtSpeed.WALK] * 10 + [STREET] * 7, 2000.0)
        walk.classes = [
            routing.PieceClass(c[0], "path", c.unpaved, rough=c.rough) if c.unpaved else c
            for c in walk.classes
        ]
        dirt_found = fit_round.find(dirt, rules, ctx.points)
        walk_found = fit_round.find(walk, rules, ctx.points)
        assert walk_found.metres("unpaved") == 1000.0 and dirt_found.metres("rough") == 1000.0
        assert not fit_round.worth_round(walk, walk_found, dirt, dirt_found, ctx)
        bare = fit_round.find(walk, fit_round.Rules(True, False, True), ctx.points)
        assert fit_round.worth_round(walk, bare, dirt, dirt_found, ctx)


def test_each_kind_is_asked_for_in_turn_and_judged_alone(monkeypatch) -> None:
    both = read_of([STREET] * 2 + [LANE] * 6 + [STREET] * 4 + [DIRT] * 8 + [STREET] * 2, 2000.0)
    no_drive = read_of([STREET] * 14 + [DIRT] * 8 + [STREET] * 2, 2300.0)
    Fake(
        monkeypatch,
        {"both": both, "no_drive": no_drive},
        trip("no_drive"),
        routing.RouterRefused(400, 442, "no path"),
    )
    answered, info = fit_round.settle(trip("both"), ctx_for(), fit_round.rules_for("default"))
    assert answered["legs"][0]["shape"] == "no_drive"
    assert info["asked"] == 2 and info["taken"] == ["through"]
    assert info["rough_m"] == 800.0 and info["limited"] == "no_way_round"


@pytest.mark.parametrize(
    ("failure", "limited"),
    [
        (routing.RouterRefused(400, 442, "no path"), "no_way_round"),
        (routing.DeadlineExceeded("late"), "time"),
    ],
)
def test_the_router_failing_keeps_the_route(monkeypatch, failure, limited) -> None:
    Fake(monkeypatch, {"drive": ON_DRIVE}, failure)
    answered, info = fit_round.settle(trip("drive"), ctx_for(), fit_round.rules_for("default"))
    assert answered["legs"][0]["shape"] == "drive" and info["limited"] == limited


def test_a_newer_plan_still_ends_the_plan(monkeypatch) -> None:
    Fake(monkeypatch, {"drive": ON_DRIVE}, routing.PlanCancelled("replaced"))
    with pytest.raises(routing.PlanCancelled):
        fit_round.settle(trip("drive"), ctx_for(), fit_round.rules_for("default"))


def test_a_round_cut_short_by_time_is_not_kept_in_the_cache() -> None:
    body = {"variant": "weekend", "fit_round": {"limited": "time"}}
    assert route_cache.keepable(body, "weekend", 0) is False
    assert route_cache.keepable({**body, "fit_round": {"limited": None}}, "weekend", 0) is True
    for name in ("steep_round", "novice_round"):
        assert (
            route_cache.keepable({"variant": "weekend", name: {"limited": "time"}}, "weekend", 0)
            is False
        )
        cut = {"variant": "weekend", name: {"limited": "no_way_round"}}
        assert route_cache.keepable(cut, "weekend", 0) is True


class TestSeekChoice:
    """Review 04, findings 2 and 3: Mountain Goat chose the candidate with 30 ft more climb,
    whose extra mile was the farm drive."""

    TRIPS = [{"name": "own"}, {"name": "by the drive"}, {"name": "by the road"}]

    def choose(self, order):
        """The seek: the first of `order` (most climb first) that is still a candidate."""
        return lambda kept: next(
            i for name in order for i, one in enumerate(kept) if one["name"] == name
        )

    def test_a_candidate_that_adds_a_through_run_is_passed_over(self) -> None:
        metres = {"own": 0.0, "by the drive": 1800.0, "by the road": 0.0}
        chosen = fit_round.seek_choice(
            self.TRIPS,
            self.choose(["by the drive", "by the road", "own"]),
            lambda one: metres[one["name"]],
        )
        assert chosen == 2

    def test_one_the_routers_own_route_rides_too_is_no_reason(self) -> None:
        chosen = fit_round.seek_choice(
            self.TRIPS, self.choose(["by the drive", "own"]), lambda one: 1800.0
        )
        assert chosen == 1

    def test_the_routers_own_is_kept_where_every_other_adds_one(self) -> None:
        metres = {"own": 0.0, "by the drive": 1800.0, "by the road": 400.0}
        chosen = fit_round.seek_choice(
            self.TRIPS,
            self.choose(["by the drive", "by the road", "own"]),
            lambda one: metres[one["name"]],
        )
        assert chosen == 0

    def test_a_route_that_cannot_be_read_keeps_the_seeks_choice(self) -> None:
        chosen = fit_round.seek_choice(
            self.TRIPS, self.choose(["by the drive", "own"]), lambda one: None
        )
        assert chosen == 1


def test_a_loops_way_back_by_a_private_drive_is_passed_over() -> None:
    ctx = ctx_for()
    own = read_of([STREET] * 20, 0.0)
    by_drive = read_of([STREET] * 4 + [DRIVE] * 12 + [STREET] * 4, 0.0)
    assert fit_round.adds_through(by_drive, own, ctx)
    assert not fit_round.adds_through(own, by_drive, ctx)
    assert not fit_round.adds_through(by_drive, by_drive, ctx)


class TestUnmappedSurfaceSaid:
    """R5 panel 2026-12-11, Road Bike finding 6: Purcellville to Harpers Ferry rode 1,621 m of
    unnamed service road the map knows no surface for, said only "service road, low stress
    (LTS 1)"; the fit round asked and was refused, and nothing told the rider."""

    FARM = ("service_road", ("Farm Lane",), "1", None, False)

    def entries(self) -> list[dict]:
        def stretch(start, end, text):
            return {"kind": "stretch", "from_m": start, "to_m": end, "text": text,
                    "text_lanes_hidden": None}  # fmt: skip

        return [
            stretch(0, 400, "At the start: Elm Street, low stress (LTS 2)."),
            stretch(
                400, 1600, "At 0.25 mi: Right onto Farm Lane, service road, low stress (LTS 1)."
            ),
            stretch(1600, 2000, "At 0.99 mi: Left onto Elm Street, low stress (LTS 2)."),
            {"kind": "junction", "from_m": 1600, "to_m": 1600, "text": "Cross."},
        ]

    def test_the_stretch_says_it(self) -> None:
        read = read_of([STREET] * 4 + [self.FARM] * 12 + [STREET] * 4, 0.0)
        out = fit_round.say_unmapped(self.entries(), [(0, 20)], read.pieces, read.classes, 2000.0)
        assert out[1]["text"].endswith("service road, low stress (LTS 1), surface not mapped.")
        assert out[1]["surface_unmapped_m"] == 1200
        assert [e["text"] for e in out[::2]] == [e["text"] for e in self.entries()[::2]]
        assert "surface_unmapped_m" not in out[0]

    def test_a_known_surface_or_a_short_run_says_nothing(self) -> None:
        paved = ("service_road", ("Farm Lane",), "1", False, False)
        for spec in ([STREET] * 4 + [paved] * 12 + [STREET] * 4,
                     [STREET] * 4 + [self.FARM] * 3 + [STREET] * 13):  # fmt: skip
            read = read_of(spec, 0.0)
            out = fit_round.say_unmapped(
                self.entries(), [(0, 20)], read.pieces, read.classes, 2000.0
            )
            assert out == self.entries()

    def test_in_spanish_from_the_catalog(self) -> None:
        from routemaker.lang import speaking

        read = read_of([STREET] * 4 + [self.FARM] * 12 + [STREET] * 4, 0.0)
        with speaking("es"):
            out = fit_round.say_unmapped(self.entries(), [(0, 20)], read.pieces, read.classes, None)
        assert out[1]["text"].endswith(", superficie sin mapear.")

    def test_only_a_ride_that_prices_unknown_surface(self) -> None:
        assert fit_round.rules_for("road-bike").unknown_surface
        assert not fit_round.rules_for("default").unknown_surface


def test_the_unmapped_metres_reach_the_response() -> None:
    from core.api import DescriptionEntryOut

    entry = {
        **{"kind": "stretch", "from_m": 0, "to_m": 1200, "from_mi": 0.0, "to_mi": 0.75},
        **{"street": "Farm Lane", "tier": 1, "facility": "none", "turn": None},
        "text": "At the start: Farm Lane, surface not mapped.",
        "surface_unmapped_m": 1200,
    }
    assert DescriptionEntryOut.model_validate(entry).surface_unmapped_m == 1200


class TestAWayRoundIsWorthItsMiles:
    """The r7 panel (2026-12-11), Gravel 2.1: Bowie to Jug Bay gained 7.2 mi (11.5 km) from
    one way round a 451 m private drive. The round took a route on its score and never asked
    whether it was worth its miles, as the search asks of every longer route."""

    def far(self, ctx, pieces: int = 80) -> refine.Analysis:
        # Cheaper by the router's count than the drive with its 600 s charge on, and 6 km longer.
        return read_of([STREET] * pieces, 2000.0 + fit_round.THROUGH_S - 100.0)

    def test_a_way_round_miles_longer_than_the_charge_is_worth_is_weighed_and_overruled(
        self, monkeypatch
    ) -> None:
        # Not worth its miles, but it rides no drive: since R12_D taken all the same, the
        # worth rule's two sides on the answer.
        ctx = ctx_for()
        far = self.far(ctx)
        Fake(monkeypatch, {"drive": ON_DRIVE, "far": far}, trip("far"))
        found = fit_round.find(ON_DRIVE, fit_round.rules_for("gravel"), ctx.points)
        # Better on the score with the charge on, and no busier: all the round asked before.
        assert fit_round.priced_score(far, fit_round.Found(far.pieces), ctx) < (
            fit_round.priced_score(ON_DRIVE, found, ctx) - refine.IMPROVEMENT_EPS_S
        )
        assert fit_round.kept(far, fit_round.Found(far.pieces), ON_DRIVE, found, ctx)
        answered, info = fit_round.settle(trip("drive"), ctx, fit_round.rules_for("gravel"))
        assert answered["legs"][0]["shape"] == "far" and info["taken"] == ["through"]
        assert info["refused"] == {} and info["drive_closed"]["overruled"] == "worth"
        # The deciding figures: 6 km added, less the 600 s the drive is charged as riding, at
        # a metre of LTS 3 saved a metre added (`refine.worth_ratio` at this slider position);
        # nothing saved.
        charge = 6000.0 - fit_round.THROUGH_S / ctx.quiet_cost
        assert charge > 0
        routes = info["taken_routes"]["through"]
        assert routes["worth"] == {"saved_m": 0.0, "charge_m": round(charge, 1)}
        assert routes["replaced"]["length_m"] == 2000.0 and routes["taken"]["length_m"] == 8000.0

    def test_one_that_saves_enough_busy_road_is_still_taken(self, monkeypatch) -> None:
        ctx = ctx_for()
        # 3 km added, 1.8 km of it past what the charge is worth: 900 m of LTS 4 saved pays
        # for it at the worth rule's weight of 2, and 1 km does with room.
        charge = 3000.0 - fit_round.THROUGH_S / ctx.quiet_cost
        drive = read_of([STREET] * 4 + [LANE] * 12 + [LTS4] * 10 + [STREET] * 2, 2000.0)
        drive.length_m = 2000.0
        Fake(monkeypatch, {"drive": drive, "far": self.far(ctx, 50)}, trip("far"))
        answered, info = fit_round.settle(trip("drive"), ctx, fit_round.rules_for("gravel"))
        assert answered["legs"][0]["shape"] == "far" and info["taken"] == ["through"]
        worth = info["taken_routes"]["through"]["worth"]
        assert worth == {"saved_m": 2000.0, "charge_m": round(charge, 1)}
        assert 0 < charge <= 2000.0

    def test_the_worth_rule_off_or_a_shorter_way_round_is_not_weighed(self) -> None:
        ctx = ctx_for()
        far = self.far(ctx)
        found = fit_round.find(ON_DRIVE, fit_round.rules_for("gravel"), ctx.points)
        none = fit_round.Found(far.pieces)
        assert not fit_round.worth_swap(far, none, ON_DRIVE, found, ctx)
        ctx.worth_rule = False
        assert fit_round.worth_swap(far, none, ON_DRIVE, found, ctx)
        short = read_of([STREET] * 19, 2500.0)
        assert fit_round.worth_swap(
            short, fit_round.Found(short.pieces), ON_DRIVE, found, ctx_for()
        )


class TestAWayRoundRidesLessOfTheKind:
    """The r7 panel (2026-12-11), Tandem 2.3: Union Station to Mount Vernon "took" a way round
    1,262 m of the Mall's gravel walks that rides 1,385 m of the next walk along."""

    WALK = TestUnpavedPathAtSpeed.WALK

    @staticmethod
    def walk(first: int, pieces: int, cost_s: float, total: int = 18) -> refine.Analysis:
        """A route with `pieces` of gravel walk from piece `first`."""
        spec = [STREET] * first + [TestAWayRoundRidesLessOfTheKind.WALK] * pieces
        read = read_of(spec + [STREET] * (total - len(spec)), cost_s)
        read.classes = [
            routing.PieceClass(c[0], "path", c.unpaved, rough=c.rough) if c.unpaved else c
            for c in read.classes
        ]
        return read

    def test_the_next_gravel_walk_along_is_not_taken_and_the_router_is_asked_again(
        self, monkeypatch
    ) -> None:
        ctx = ctx_for()
        rules = fit_round.rules_for("tandem")
        mall = self.walk(2, 6, 2000.0)
        # The next walk along: 100 m more gravel, cheaper by the router's count.
        next_walk = self.walk(9, 7, 1700.0)
        paved = read_of([STREET] * 19, 2050.0)
        fake = Fake(
            monkeypatch,
            {"mall": mall, "next": next_walk, "paved": paved},
            trip("next"),
            trip("paved"),
        )
        new_found = fit_round.find(next_walk, rules, ctx.points)
        found = fit_round.find(mall, rules, ctx.points)
        # The score took it before: it is the cheaper route even with more gravel charged.
        assert fit_round.priced_score(next_walk, new_found, ctx) < (
            fit_round.priced_score(mall, found, ctx) - refine.IMPROVEMENT_EPS_S
        )
        assert not fit_round.kind_fell("unpaved", found, new_found)
        answered, info = fit_round.settle(trip("mall"), ctx, rules)
        assert answered["legs"][0]["shape"] == "paved"
        assert info["asked"] == 2 and info["taken"] == ["unpaved"] and info["refused"] == {}
        assert "refused_routes" not in info
        routes = info["taken_routes"]["unpaved"]
        assert (routes["replaced"]["unpaved_m"], routes["taken"]["unpaved_m"]) == (600.0, 0.0)
        # The second ask keeps the first's points and adds the next walk's.
        first, second = (ask["exclude_locations"] for ask in fake.asked)
        assert second[: len(first)] == first and len(second) > len(first)
        lons = [p.lon for p in next_walk.pieces[9:16]]
        assert all(min(lons) <= x["lon"] <= max(lons) for x in second[len(first) :])

    def test_where_the_second_answer_rides_as_much_the_route_stays_and_says_why(
        self, monkeypatch
    ) -> None:
        mall = self.walk(2, 6, 2000.0)
        fake = Fake(
            monkeypatch,
            {"mall": mall, "next": self.walk(9, 7, 1700.0), "third": self.walk(10, 6, 1700.0)},
            trip("next"),
            trip("third"),
        )
        answered, info = fit_round.settle(trip("mall"), ctx_for(), fit_round.rules_for("tandem"))
        assert answered["legs"][0]["shape"] == "mall" and len(fake.asked) == 2
        assert info["taken"] == [] and info["refused"] == {"unpaved": "not_less"}
        routes = info["refused_routes"]["unpaved"]
        assert (routes["kept"]["unpaved_m"], routes["way_round"]["unpaved_m"]) == (600.0, 600.0)
        assert info["unpaved_m"] == 600.0

    def test_less_by_half_or_by_the_least_worth_asking_round_counts(self) -> None:
        ctx, rules = ctx_for(), fit_round.rules_for("tandem")

        def found(pieces: int) -> fit_round.Found:
            return fit_round.find(self.walk(2, pieces, 0.0, total=30), rules, ctx.points)

        assert fit_round.kind_fell("unpaved", found(6), found(3))
        assert not fit_round.kind_fell("unpaved", found(6), found(4))
        # 2 km of it: 400 m less is enough (FELL_MIN_M), 300 m is not.
        assert fit_round.kind_fell("unpaved", found(20), found(16))
        assert not fit_round.kind_fell("unpaved", found(20), found(17))


# Two private drives, 400 m and 800 m: a way round one of them still rides the other.
TWO_DRIVES = read_of([STREET] * 2 + [LANE] * 4 + [STREET] * 2 + [LANE] * 8 + [STREET] * 4, 2000.0)


def test_the_searched_test_counts_the_rounds_charges_on_the_searched_route(monkeypatch) -> None:
    """Round 9 (the r8 panel of 2026-12-11): the plan's further test (`refine.level_round_keeps`)
    read the searched route's private drive as the LTS 1 it is rated, so a way round by a
    short LTS 3 street that the round's own guard passes was refused "searched".

    The way round still rides one of the route's two drives, so it is weighed (R12_D takes a
    way round that rides none whatever the tests say) and, refused, asked for once more
    (KIND_ASKS)."""
    street = read_of([STREET] * 4 + [LTS3] * 2 + [LANE] * 4 + [STREET] * 10, 1900.0)
    Fake(monkeypatch, {"drive": TWO_DRIVES, "street": street}, trip("street"))
    ctx = ctx_for()
    searched = trip("drive")
    keeps = refine.level_round_keeps(searched, ctx)
    assert keeps(trip("street")) is False
    answered, info = fit_round.settle(searched, ctx, fit_round.rules_for("default"), keeps=keeps)
    assert answered["legs"][0]["shape"] == "street" and info["taken"] == ["through"]
    assert "drive_closed" not in info and info["through_m"] == 400.0
    # A test of the plan's own that carries no reading is asked as it is.
    fake = Fake(monkeypatch, {"drive": TWO_DRIVES, "street": street}, *[trip("street")] * 2)
    answered, info = fit_round.settle(
        trip("drive"), ctx_for(), fit_round.rules_for("default"), keeps=lambda again: False
    )
    assert answered["legs"][0]["shape"] == "drive" and info["refused"] == {"through": "searched"}
    assert len(fake.asked) == 2


def test_the_searched_test_still_counts_snow_on_the_way_round(monkeypatch) -> None:
    """Review of round 9 T: the further test counted each route's snow on its own side
    (`refine.level_round_refusal`); read at this round's charges it still does, so a way
    round a private drive onto snowed dirt is not taken on a plan with snow priced, where the
    way round still rides a drive (one that rides none is taken: R12_D)."""
    import dataclasses

    street = read_of([STREET] * 4 + [LTS3] * 2 + [LANE] * 4 + [STREET] * 10, 1900.0)
    snowed = dataclasses.replace(street, snow_unpaved_m=5000.0)
    for way_round, shape in ((street, "street"), (snowed, "drive")):
        Fake(monkeypatch, {"drive": TWO_DRIVES, "street": way_round}, *[trip("street")] * 2)
        ctx = ctx_for()
        ctx.snow, ctx.ice = True, 1.0
        searched = trip("drive")
        keeps = refine.level_round_keeps(searched, ctx)
        answered, info = fit_round.settle(
            searched, ctx, fit_round.rules_for("default"), keeps=keeps
        )
        assert answered["legs"][0]["shape"] == shape
    assert info["refused"] == {"through": "searched"}


class TestADriveIsClosedWhereAWayRoundExists:
    """R12_D (Stephen, 2026-12-11: "Closed when a way round exists"; the fresh-trip judge,
    offroad pattern B: Dickerson 5.8 km, Cunningham 3.3 km, Lido 938 m and Meadowood 626 m of
    drive kept because the way round was busier). A private drive is ridden only where the
    round's own asks find no way without one; a loop's way back already kept to this
    (`refine.make_loop`)."""

    BUSY = read_of([STREET] * 4 + [LTS4] * 13 + [STREET] * 8, 2600.0)
    # A way round that only slides to the next farm drive along.
    NEXT = read_of([STREET] * 8 + [LANE] * 12, 1500.0)

    def test_one_that_slides_to_the_next_drive_is_asked_again(self, monkeypatch) -> None:
        fake = Fake(
            monkeypatch,
            {"drive": ON_DRIVE, "next": self.NEXT, "busy": self.BUSY},
            trip("next"),
            trip("busy"),
        )
        answered, info = fit_round.settle(trip("drive"), ctx_for(), fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "busy" and info["taken"] == ["through"]
        assert info["asked"] == 2 and info["refused"] == {} and info["through_m"] == 0.0
        assert info["drive_closed"] == {
            "through_m": 1200.0,
            "lts4_m": 1300.0,
            "lts3_m": 0.0,
            "added_m": 500.0,
            "overruled": "score",
        }
        # The second ask keeps the first drive's points and adds the next one's.
        first, second = (ask["exclude_locations"] for ask in fake.asked)
        assert second[: len(first)] == first and len(second) > len(first)

    def test_where_every_ask_rides_a_drive_it_is_ridden_and_said(self, monkeypatch) -> None:
        fake = Fake(
            monkeypatch,
            {"drive": ON_DRIVE, "next": self.NEXT},
            trip("next"),
            trip("next"),
        )
        answered, info = fit_round.settle(trip("drive"), ctx_for(), fit_round.rules_for("default"))
        # Asked no more than the round's asks (KIND_ASKS), and the drive flagged as before.
        assert len(fake.asked) == fit_round.KIND_ASKS
        assert answered["legs"][0]["shape"] == "drive" and info["taken"] == []
        assert info["through_m"] == 1200.0 and info["refused"] == {"through": "not_less"}
        assert "drive_closed" not in info

    # A way round that rides a shorter drive and is better on every test.
    SHORTER = read_of([STREET] * 8 + [LANE] * 4 + [STREET] * 8, 1500.0)

    def test_one_taken_onto_a_shorter_drive_is_asked_again(self, monkeypatch) -> None:
        """A way round taken that still rides a drive is asked once more without both, as a
        refused one is: the drive-free way round found then is taken."""
        fake = Fake(
            monkeypatch,
            {"drive": ON_DRIVE, "shorter": self.SHORTER, "busy": self.BUSY},
            trip("shorter"),
            trip("busy"),
        )
        answered, info = fit_round.settle(trip("drive"), ctx_for(), fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "busy" and info["taken"] == ["through"]
        assert len(fake.asked) == 2 and info["refused"] == {} and info["through_m"] == 0.0
        # The drive the plan's route rode, and the way round against that route.
        assert info["drive_closed"]["through_m"] == 1200.0
        assert info["drive_closed"]["added_m"] == 500.0
        first, second = (ask["exclude_locations"] for ask in fake.asked)
        assert second[: len(first)] == first and len(second) > len(first)

    def test_where_the_second_ask_finds_nothing_better_the_first_stands(self, monkeypatch) -> None:
        Fake(
            monkeypatch,
            {"drive": ON_DRIVE, "shorter": self.SHORTER, "next": self.NEXT},
            trip("shorter"),
            trip("next"),
        )
        ctx = ctx_for()
        answered, info = fit_round.settle(trip("drive"), ctx, fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "shorter" and info["taken"] == ["through"]
        assert info["refused"] == {} and info["through_m"] == 400.0
        assert "drive_closed" not in info
        # The later passes take no way round riding more drive than this route.
        assert ctx.drives_closed

    def test_the_ceiling_still_holds(self, monkeypatch) -> None:
        Fake(monkeypatch, {"drive": ON_DRIVE, "busy": self.BUSY}, trip("busy"))
        ctx = ctx_for()
        ctx.ceiling_m = 2400.0
        answered, info = fit_round.settle(trip("drive"), ctx, fit_round.rules_for("default"))
        assert answered["legs"][0]["shape"] == "drive"
        assert info["refused"] == {"through": "ceiling"} and "drive_closed" not in info

    def test_the_loop_test_and_the_searched_test_do_not_bring_it_back(self, monkeypatch) -> None:
        Fake(monkeypatch, {"drive": ON_DRIVE, "busy": self.BUSY}, trip("busy"))
        ctx = ctx_for()
        monkeypatch.setattr(refine, "loop_refused", lambda read, ctx: True)
        answered, info = fit_round.settle(
            trip("drive"), ctx, fit_round.rules_for("default"), keeps=lambda again: False
        )
        assert answered["legs"][0]["shape"] == "busy" and info["taken"] == ["through"]

    def test_no_way_round_another_kind_brings_a_drive_back(self, monkeypatch) -> None:
        # Rough dirt on an everyday ride, and a way round it by a farm drive that is cheaper
        # with every charge on: a route without a drive exists (the route itself), so the
        # drive is not taken.
        on_dirt = read_of([STREET] * 4 + [DIRT] * 20 + [STREET] * 4, 3000.0)
        by_drive = read_of([STREET] * 4 + [LANE] * 12 + [STREET] * 12, 1000.0)
        ctx = ctx_for()
        rules = fit_round.rules_for("default")
        dirt_found = fit_round.find(on_dirt, rules, ctx.points)
        drive_found = fit_round.find(by_drive, rules, ctx.points)
        assert fit_round.kept(by_drive, drive_found, on_dirt, dirt_found, ctx)
        assert fit_round.priced_score(by_drive, drive_found, ctx) < fit_round.priced_score(
            on_dirt, dirt_found, ctx
        )
        Fake(monkeypatch, {"dirt": on_dirt, "drive": by_drive}, trip("drive"))
        answered, info = fit_round.settle(trip("dirt"), ctx, rules)
        assert answered["legs"][0]["shape"] == "dirt" and info["taken"] == []
        assert info["refused"] == {"rough": "through"} and info["through_m"] == 0.0
