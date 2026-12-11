"""The Mountain Bike ride type's pure rules (routemaker.mtbmode; docs/MTB-TOPO-PLAN.md, slice 6)."""

from __future__ import annotations

import pytest

from routemaker import mtbmode
from routemaker.mtbmode import Stretch

MILE = 1609.344


def road(metres: float, tier: int) -> Stretch:
    return Stretch(metres=metres, tier=tier, trail=False, singletrack=False, level=None)


def single(metres: float, level: int | None = 2) -> Stretch:
    return Stretch(metres=metres, tier=1, trail=True, singletrack=True, level=level)


def gravel(metres: float) -> Stretch:
    return Stretch(metres=metres, tier=1, trail=True, singletrack=False, level=None)


def test_the_owners_defaults() -> None:
    """The defaults approved on 2026-10-11 (plan file, "Stephen's answers")."""
    assert mtbmode.DEFAULT_MAX_LEVEL == 2
    assert mtbmode.LEVELS == (1, 2, 3, 4)
    assert mtbmode.UNRATED_LEVEL == 2
    assert mtbmode.TRAIL_WEIGHT == 0.5
    assert mtbmode.CONNECTOR_MAX_TIER == 2 and mtbmode.GAP_TIER == 3
    assert mtbmode.GAP_MAX_M == pytest.approx(0.5 * MILE)
    assert mtbmode.SINGLETRACK_SPEED_KMH == pytest.approx(10.0)


@pytest.mark.parametrize(
    ("mtb_only", "level", "expected"),
    [(True, 3, 3), (True, None, 2), (False, None, None), (False, 4, 4), (True, 7, 2)],
)
def test_effective_level(mtb_only, level, expected) -> None:
    assert mtbmode.effective_level(mtb_only, level) == expected


def test_an_unrated_trail_is_over_a_level_1_choice_only() -> None:
    assert mtbmode.over_level(True, None, 1)
    assert not mtbmode.over_level(True, None, 2)
    # A road or an ordinary path is never over any level.
    assert not mtbmode.over_level(False, None, 1)


@pytest.mark.parametrize(("given", "held"), [(None, 2), (0, 1), (1, 1), (4, 4), (9, 4)])
def test_clamp_level(given, held) -> None:
    assert mtbmode.clamp_level(given) == held


@pytest.mark.parametrize(
    "tags",
    [
        {"bicycle:conditional": "no @ wet"},
        {"access:conditional": "no @ (wet)"},
        {"mtb:conditional": "no @ wet; yes @ (Sa,Su)"},
        {"vehicle:forward:conditional": "private @ (wet; Nov-Mar)"},
        {"bicycle:conditional": "yes @ (Sa,Su); dismount @ Wet"},
    ],
)
def test_a_wet_closure_is_read(tags) -> None:
    assert mtbmode.closed_when_wet(tags)


@pytest.mark.parametrize(
    "tags",
    [
        {},
        {"bicycle:conditional": "no @ (Nov-Mar)"},
        {"bicycle:conditional": "yes @ wet"},
        {"bicycle": "no", "note": "closed when wet"},
        {"bicycle:conditional": "no @ wetland_season"},
    ],
)
def test_no_wet_closure(tags) -> None:
    assert not mtbmode.closed_when_wet(tags)


def test_a_reading_counts_trail_singletrack_and_over_level() -> None:
    reading = mtbmode.read([road(500, 2), single(1000, 3), gravel(800), single(400, None)], 2)
    assert reading.length_m == 2700
    assert reading.trail_m == 2200
    assert reading.singletrack_m == 1400
    # Level 3 is over a level-2 choice; the unrated trail counts as 2.
    assert reading.over_level_m == 1000
    # Singletrack at half a road metre, the gravel path at PATH_TRAIL_WEIGHT (0.75).
    assert reading.path_trail_m == 800
    assert reading.weighted_m == pytest.approx(500 + 0.5 * 1400 + 0.75 * 800)


def test_lts3_is_allowed_for_a_short_gap_only() -> None:
    short = mtbmode.read([single(1000), road(0.4 * MILE, 3), single(1000)], 2)
    assert short.long_lts3_m == 0
    long_ = mtbmode.read([single(1000), road(0.3 * MILE, 3), road(0.3 * MILE, 3), single(500)], 2)
    # The two LTS 3 pieces are one run of 0.6 mi: past the gap, its whole length counted.
    assert long_.long_lts3_m == pytest.approx(0.6 * MILE)
    # A run broken by a calmer road is two short gaps.
    broken = mtbmode.read([road(0.3 * MILE, 3), road(50, 2), road(0.3 * MILE, 3)], 2)
    assert broken.long_lts3_m == 0
    # A run at the end of the route is closed too.
    assert mtbmode.read([single(10), road(0.6 * MILE, 3)], 2).long_lts3_m > 0


def test_a_short_lts4_piece_does_not_split_a_busy_run() -> None:
    """Residual panel 2026-12-11, Mountain Bike 3: Seneca Road LTS 3 545 m, LTS 4 34 m, LTS 3
    521 m is one busy run of 1,100 m, past the 0.5 mi gap: its LTS 3 counts, and its LTS 4
    in `lts4_m` as before."""
    seneca = mtbmode.read([single(500), road(545, 3), road(34, 4), road(521, 3), single(500)], 2)
    assert seneca.long_lts3_m == pytest.approx(1066)
    assert seneca.lts4_m == pytest.approx(34)
    assert seneca.breach_m == pytest.approx(1100)
    # A busier piece in the middle no longer reads calmer than the same road all LTS 3.
    plain = mtbmode.read([single(500), road(1100, 3), single(500)], 2)
    assert not mtbmode.better(seneca, plain)
    # Trail still ends a run.
    split = mtbmode.read([road(545, 3), single(50), road(34, 4), road(521, 3)], 2)
    assert split.long_lts3_m == 0


def test_singletrack_at_the_level_weighs_less_than_a_gravel_path() -> None:
    """The owner's call of 2026-12-11: singletrack at the rider's level weighs less than a
    gravel path, so the seek can pay. Wakefield (residual panel): a gravel path on the line
    against a singletrack way round half again as long now loses."""
    assert mtbmode.PATH_TRAIL_WEIGHT == 0.75
    assert mtbmode.trail_weight(2, 2) < mtbmode.PATH_TRAIL_WEIGHT
    path = mtbmode.read([gravel(2000)], 2, 2)
    loop = mtbmode.read([single(3000, level=2)], 2, 2)
    assert loop.weighted_m == pytest.approx(1200) and path.weighted_m == pytest.approx(1500)
    assert mtbmode.better(loop, path)
    # Every level up to the hardest, however far from the preferred, still beats the path.
    for level in mtbmode.LEVELS:
        assert mtbmode.trail_weight(level, 1) < mtbmode.PATH_TRAIL_WEIGHT


def test_lts4_and_avoid_always_breach() -> None:
    reading = mtbmode.read([road(100, 4), road(30, 5), road(1000, 2)], 2)
    assert reading.lts4_m == 130 and reading.breach_m == 130


def test_over_level_ranks_first() -> None:
    easy_long = mtbmode.read([road(5000, 2), single(2000, 2)], 2)
    hard_short = mtbmode.read([single(1000, 4)], 2)
    assert mtbmode.better(easy_long, hard_short)
    assert not mtbmode.better(hard_short, easy_long)


def test_lts4_ranks_before_length_beyond_the_slack_and_a_crossing_costs_little() -> None:
    calm = mtbmode.read([road(3000, 2), single(1000)], 2)
    busy = mtbmode.read([road(500, 4), single(1000)], 2)
    assert mtbmode.better(calm, busy)
    # 40 m of LTS 4 (a crossing) is within the slack and costs 240 m more: the shorter
    # route still wins.
    crossing = mtbmode.read([road(40, 4), single(1000)], 2)
    assert mtbmode.better(crossing, calm)


def test_trail_seeking_a_trail_mile_counts_half() -> None:
    """1.8 mi of trail beats 1.0 mi of road: weighted 0.9 mi against 1.0."""
    trail = mtbmode.read([single(1.8 * MILE)], 2)
    roads = mtbmode.read([road(1.0 * MILE, 1)], 2)
    assert mtbmode.better(trail, roads)
    # but not 2.2 mi of trail (1.1 weighted)
    assert not mtbmode.better(mtbmode.read([single(2.2 * MILE)], 2), roads)
    assert mtbmode.best([roads, trail]) == 1


def test_best_keeps_the_first_on_a_tie() -> None:
    same = mtbmode.read([road(1000, 1)], 2)
    assert mtbmode.best([same, same, same]) == 0


def test_the_time_on_singletrack() -> None:
    # 10 km of which 5 km singletrack; the router said 30 min (20 km/h): the trail half is
    # 30 min at 10 km/h, the road half keeps its 15 min.
    assert mtbmode.duration_s(1800, 10_000, 5_000) == pytest.approx(900 + 1800)
    # Never faster than the router: a trail it already times at 8 km/h keeps its time.
    assert mtbmode.duration_s(4500, 10_000, 10_000) == pytest.approx(4500)
    assert mtbmode.duration_s(1800, 10_000, 0) == 1800
    assert mtbmode.duration_s(1800, 0, 100) == 1800


def test_the_front_end_holds_the_same_numbers() -> None:
    """lib/mtbMode.ts and stressStyle.js repeat the level rules so the picker and the map can
    show them before a route comes back; they must say what the API does."""
    import re
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "frontend" / "src"
    mode = (src / "lib" / "mtbMode.ts").read_text()

    def number(name: str, text: str) -> float:
        found = re.search(rf"export const {name}(?:: \w+)? = (\d+(?:\.\d+)?);", text)
        assert found, name
        return float(found.group(1))

    assert number("DEFAULT_MTB_LEVEL", mode) == mtbmode.DEFAULT_MAX_LEVEL
    assert number("UNRATED_MTB_LEVEL", mode) == mtbmode.UNRATED_LEVEL
    assert number("SINGLETRACK_SPEED_KMH", mode) == mtbmode.SINGLETRACK_SPEED_KMH
    assert number("DEFAULT_MTB_PREFERRED", mode) == mtbmode.DEFAULT_PREFERRED_LEVEL
    style = (src / "stressStyle.js").read_text()
    assert number("MTB_UNRATED_LEVEL", style) == mtbmode.UNRATED_LEVEL


# --- the second pass: a preferred level beside the hardest (the owner, 2026-10-11) ----------


def test_the_preferred_level_defaults_to_2_and_never_passes_the_hardest() -> None:
    assert mtbmode.DEFAULT_PREFERRED_LEVEL == 2
    assert mtbmode.preferred_level(None, None) == 2
    assert mtbmode.preferred_level(3, 4) == 3
    # An old link with only the hardest level: min(2, it).
    assert mtbmode.preferred_level(None, 1) == 1
    assert mtbmode.preferred_level(None, 4) == 2
    # Never above the hardest; held to 1-4.
    assert mtbmode.preferred_level(4, 2) == 2
    assert mtbmode.preferred_level(0, 3) == 1
    assert mtbmode.preferred_level(9, None) == 2


def test_no_preference_reads_as_the_first_pass() -> None:
    stretches = [road(500, 1), single(1000, level=1), single(1000, level=2)]
    plain = mtbmode.read(stretches, 2)
    assert plain.easier_m == plain.harder_m == plain.level_discount_m == 0.0
    assert plain.weighted_m == pytest.approx(500 + 0.5 * 2000)


def test_the_weights_a_discount_never_a_surcharge() -> None:
    """0.4 at the preferred level, 0.45 one level off, 0.5 (a gravel path's, and the first
    pass's) two or more off; always above 0, never above TRAIL_WEIGHT."""
    assert (mtbmode.LEVEL_STEP, mtbmode.LEVEL_REACH) == (0.05, 2)
    weights = {d: mtbmode.trail_weight(1 + d, 1) for d in range(4)}
    assert weights == pytest.approx({0: 0.4, 1: 0.45, 2: 0.5, 3: 0.5})
    for preferred in mtbmode.LEVELS:
        for level in mtbmode.LEVELS:
            w = mtbmode.trail_weight(level, preferred)
            assert 0 < w <= mtbmode.TRAIL_WEIGHT
            assert w >= mtbmode.trail_weight(preferred, preferred)
    assert mtbmode.trail_weight(None, 3) == mtbmode.TRAIL_WEIGHT


def test_trails_nearer_the_preferred_level_cost_less() -> None:
    at = mtbmode.read([single(1000, level=3)], 4, 3)
    one_off = mtbmode.read([single(1000, level=2)], 4, 3)
    two_off = mtbmode.read([single(1000, level=1)], 4, 3)
    harder = mtbmode.read([single(1000, level=4)], 4, 3)
    assert at.weighted_m == pytest.approx(400)
    assert one_off.weighted_m == pytest.approx(450)
    assert two_off.weighted_m == pytest.approx(500)
    assert harder.weighted_m == pytest.approx(one_off.weighted_m)
    assert (one_off.easier_m, one_off.harder_m) == (1000, 0)
    assert (harder.easier_m, harder.harder_m) == (0, 1000)
    assert mtbmode.better(at, one_off) and mtbmode.better(one_off, two_off)


def test_at_preferred_3_a_level_2_trail_beats_equal_gravel() -> None:
    trail = mtbmode.read([single(1000, level=2)], 4, 3)
    path = mtbmode.read([gravel(1000)], 4, 3)
    assert trail.weighted_m == pytest.approx(450) and path.weighted_m == pytest.approx(750)
    assert mtbmode.better(trail, path)


def test_at_preferred_2_a_level_1_trail_beats_or_ties_gravel() -> None:
    """An old link at the default (max 2, preferred 2): a level-1 trail counts 0.45, under the
    0.5 it counted before, never over."""
    trail = mtbmode.read([single(1000, level=1)], 2, 2)
    path = mtbmode.read([gravel(1000)], 2, 2)
    assert trail.weighted_m <= path.weighted_m
    assert trail.weighted_m == pytest.approx(450)
    # Two levels off counts TRAIL_WEIGHT, still under a gravel path (PATH_TRAIL_WEIGHT).
    far = mtbmode.read([single(1000, level=1)], 4, 3)
    assert far.weighted_m == pytest.approx(500)
    assert far.weighted_m < mtbmode.read([gravel(1000)], 4, 3).weighted_m


def test_shorter_off_level_against_longer_at_preferred() -> None:
    """At preferred 3: 1,000 m of level 2 weighs 450; 1,100 m of level 3 weighs 440 and wins;
    1,150 m of level 3 weighs 460 and loses."""
    short_off = mtbmode.read([single(1000, level=2)], 4, 3)
    long_at = mtbmode.read([single(1100, level=3)], 4, 3)
    longer_at = mtbmode.read([single(1150, level=3)], 4, 3)
    assert short_off.weighted_m == pytest.approx(450)
    assert long_at.weighted_m == pytest.approx(440)
    assert longer_at.weighted_m == pytest.approx(460)
    assert mtbmode.better(long_at, short_off)
    assert mtbmode.better(short_off, longer_at)


def test_a_trail_however_far_from_preferred_still_beats_the_road() -> None:
    far = mtbmode.read([single(1000, level=4)], 4, 1)
    roads = mtbmode.read([road(1000, 1)], 4, 1)
    assert far.weighted_m < roads.weighted_m


def test_above_the_hardest_stays_the_hard_rule_not_a_discount() -> None:
    over = mtbmode.read([single(1000, level=4)], 2, 2)
    assert over.over_level_m == 1000 and over.harder_m == 0 and over.level_discount_m == 0
    # Fewer metres above the hardest still ranks first, whatever the preference.
    easy_long = mtbmode.read([road(3000, 1), single(3000, level=1)], 2, 2)
    assert mtbmode.better(easy_long, over)


def test_gravel_paths_and_roads_are_not_discounted() -> None:
    """A gravel path (rated 0 or unrated, no MTB level: 456b) and a road keep their weight."""
    for preferred in (1, 4):
        reading = mtbmode.read([gravel(1000), road(1000, 1)], 4, preferred)
        assert reading.level_discount_m == 0
        assert reading.weighted_m == pytest.approx(1000 + 750)


def test_an_unrated_trail_counts_as_level_2_for_the_preference() -> None:
    unrated = mtbmode.read([single(1000, level=mtbmode.effective_level(True, None))], 4, 3)
    assert unrated.easier_m == 1000


# --- The connecting-road price (r7 panel 2026-12-11, Mountain Bike 2.3) ----------------------


def test_a_breach_is_a_price_not_a_rank_before_length() -> None:
    """Darnestown to Riley's Lock rode 11.05 mi for a 4.25 mi trip to stay off a 0.68 mi LTS 3
    run: any route clear of the breach won, whatever its length."""
    assert (mtbmode.LONG_LTS3_EXTRA, mtbmode.LTS4_EXTRA) == (3.0, 6.0)
    seneca = mtbmode.read([road(5700, 2), road(1100, tier=3)], 2)
    assert seneca.ranked_m == pytest.approx(6800 + 3 * 1100)
    # A way round on road within the price (3.3 km more) wins; one past it does not.
    assert mtbmode.better(mtbmode.read([road(10_000, 2)], 2), seneca)
    assert not mtbmode.better(mtbmode.read([road(10_200, 2)], 2), seneca)
    # A route a few metres shorter no longer wins with a breach it did not have before.
    assert not mtbmode.better(seneca, mtbmode.read([road(6900, 2)], 2))
    # The level rule is still first.
    over = mtbmode.read([single(500, level=4)], 2)
    assert mtbmode.better(seneca, over)


def test_lts4_and_avoid_are_never_ridden_where_a_route_without_them_exists() -> None:
    """The owner's criteria of 2026-10-11: LTS 4 and Avoid on connecting roads "only where no
    route without them exists". The price of the long LTS 3 run (above) is not theirs: a
    route clear of them wins whatever its length, as before 2026-12-11."""
    assert mtbmode.LTS4_SLACK_M == 50.0
    for tier in (4, 5):
        highway = mtbmode.read([road(3000, 2), road(300, tier=tier)], 2)
        # At 7 road metres a metre, 300 m would have bought 1.8 km of way round and no more.
        for way_round_m in (5000, 5200, 40_000):
            clear = mtbmode.read([road(way_round_m, 2)], 2)
            assert mtbmode.better(clear, highway) and not mtbmode.better(highway, clear)
        # Less of it, but not clear of it, is not "a route without": the price decides (the
        # test below). Here the way round is priced past the highway and stays behind it.
        less = mtbmode.read([road(9000, 2), road(1100, tier=3), road(100, tier=tier)], 2)
        assert mtbmode.decided_by(less, highway) == "price"
        assert mtbmode.better(highway, less) and not mtbmode.better(less, highway)
        # A crossing's worth of it is clear: that route ranks first whatever its length.
        crossing = mtbmode.read([road(40_000, 2), road(50, tier=tier)], 2)
        assert mtbmode.decided_by(crossing, highway) == "lts4"
        assert mtbmode.better(crossing, highway) and not mtbmode.better(highway, crossing)
    # The rider's level is still before it.
    over = mtbmode.read([single(500, level=4)], 2)
    assert mtbmode.better(mtbmode.read([road(3000, 2), road(300, tier=4)], 2), over)
    # Within the slack the ranked length decides, the LTS 4 at 7 road metres a metre.
    crossing = mtbmode.read([road(3000, 2), road(40, tier=4)], 2)
    assert crossing.ranked_m == pytest.approx(3040 + 6 * 40)
    assert mtbmode.better(crossing, mtbmode.read([road(3400, 2)], 2))
    assert mtbmode.better(mtbmode.read([road(3200, 2)], 2), crossing)


def test_between_two_routes_that_both_ride_lts4_the_price_decides() -> None:
    """r8 panel 2026-12-11, Mountain Bike 1: Loch Raven went from 5.18 mi to 15.14 mi for 52 m
    less LTS 4 (1,682 m to 1,630 m), ranked 45,387 against 23,548. The owner's rule is "only
    where no route without them exists" (2026-12-11: the rank applies only when a candidate is
    actually clear of them); the way round was not without."""
    kept = mtbmode.read([road(8335 - 3389, 2), road(1707, tier=3), road(1682, tier=4)], 2)
    found = mtbmode.read([road(24_354 - 5381, 2), road(3751, tier=3), road(1630, tier=4)], 2)
    assert (kept.lts4_m, found.lts4_m) == (1682, 1630)
    assert not mtbmode.lts4_decides(found, kept) and mtbmode.decided_by(found, kept) == "price"
    assert found.ranked_m > kept.ranked_m
    assert mtbmode.better(kept, found) and not mtbmode.better(found, kept)
    assert mtbmode.best([kept, found]) == 0 and mtbmode.best([found, kept]) == 1
    # Still a price: a way round with much less of it wins where it is not that much longer
    # (6 road metres more a metre: 1,000 m less buys 6 km), and not past that.
    less = mtbmode.read([road(13_000, 2), road(682, tier=4)], 2)
    assert mtbmode.better(less, mtbmode.read([road(8000, 2), road(1682, tier=4)], 2))
    assert not mtbmode.better(
        mtbmode.read([road(15_000, 2), road(682, tier=4)], 2),
        mtbmode.read([road(8000, 2), road(1682, tier=4)], 2),
    )
    # A route clear of it (a crossing or less) still ranks first at any length, either way
    # round, and is never ranked below one that rides it for being longer.
    clear = mtbmode.read([road(60_000, 2), road(30, tier=4)], 2)
    for other in (kept, found, less):
        assert mtbmode.lts4_decides(clear, other) and mtbmode.lts4_decides(other, clear)
        assert mtbmode.better(clear, other) and not mtbmode.better(other, clear)
    assert mtbmode.best([kept, found, clear]) == 2 and mtbmode.best([clear, found, kept]) == 0


def test_darnestown_to_rileys_lock_is_still_decided_by_the_lts3_price() -> None:
    """r7 panel 2026-12-11, Mountain Bike 2.3, with the LTS 4 rule back: the 7.16 mi route's
    busy run on Seneca Road is LTS 3 545 m, LTS 4 34 m, LTS 3 521 m. The 34 m is within the
    slack, so the 11.05 mi route (no LTS 4) does not win outright again: the two are compared
    by ranked length, the run's LTS 3 at its price."""
    seneca = mtbmode.read(
        [
            road(9590 - 1100, 2),
            road(545, tier=3),
            road(34, tier=4),
            road(521, tier=3),
            gravel(1937),
        ],
        2,
    )
    assert (seneca.lts4_m, seneca.long_lts3_m) == (34, 1066)
    assert seneca.ranked_m == pytest.approx(seneca.weighted_m + 3 * 1066 + 6 * 34)
    # A way round clear of both, within the price of the run: taken. Past it: not at any length.
    assert mtbmode.better(mtbmode.read([road(int(seneca.ranked_m) - 100, 2)], 2), seneca)
    assert not mtbmode.better(mtbmode.read([road(int(seneca.ranked_m) + 100, 2)], 2), seneca)
    assert not mtbmode.better(mtbmode.read([road(40_000, 2)], 2), seneca)


def test_what_else_the_plan_charges_is_in_the_ranked_length() -> None:
    import dataclasses

    trail = mtbmode.read([single(4000)], 2)
    roads = mtbmode.read([road(2500, 2)], 2)
    assert mtbmode.better(trail, roads)
    icy = dataclasses.replace(trail, priced_m=600.0)
    assert icy.ranked_m == pytest.approx(trail.ranked_m + 600.0)
    assert mtbmode.better(roads, icy)


def test_breach_flags_mark_the_road_past_the_rule() -> None:
    stretches = [
        road(300, 2),
        road(500, tier=3),  # a short gap: within the rule
        single(400),
        road(545, tier=3),
        road(34, tier=4),
        road(521, tier=3),  # one run of 1,100 m with the LTS 4 piece in it
        road(200, 2),
        road(60, tier=5),  # Avoid, however short
    ]
    assert mtbmode.breach_flags(stretches) == [
        False, False, False, True, True, True, False, True,
    ]  # fmt: skip
    flags = mtbmode.breach_flags(stretches)
    flagged = sum(s.metres for s, flag in zip(stretches, flags, strict=True) if flag)
    assert flagged == pytest.approx(mtbmode.read(stretches, 2).breach_m)
