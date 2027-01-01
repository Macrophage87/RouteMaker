"""Streets no rater has read get the trained model's level (pipeline.street_estimates,
routemaker.street_model; the owner, 2026-12-31), and what the map's surfaces say of them."""

from __future__ import annotations

import gzip
import json
import lzma
from types import SimpleNamespace

import numpy as np
import pytest

from core import segment_info
from pipeline import street_estimates, writers
from routemaker import agency_lts, open_data, street_model
from routemaker.stress import (
    ESTIMATED_RULE,
    RURAL_FLOOR_RULE,
    Stress,
    StressAdjustment,
    beside_busy_road_step,
    classify,
    level_of,
)

QUIET = {"highway": "residential", "maxspeed": "25 mph", "lanes": "2"}
BUSY = {"highway": "secondary", "maxspeed": "45 mph", "lanes": "4"}


def way(way_id: int, tags: dict):
    line = [(-77.0, 39.0), (-77.0, 39.005)]
    return SimpleNamespace(osm_id=way_id, tags=tags, coordinates=line)


def estimate(rated: dict, tags: dict, urban=(1,), pinned=()) -> int:
    ways = [way(i, tags) for i in rated]
    return street_estimates.apply(ways, rated, {}, set(urban), {}, set(pinned))


def test_the_reader_gives_lightgbms_own_answers() -> None:
    lightgbm = pytest.importorskip("lightgbm")
    model = street_model.model()
    (text,) = json.loads(lzma.decompress(street_model.TREES.read_bytes()))
    booster = lightgbm.Booster(model_str=text)
    rng = np.random.default_rng(1)
    for highway in ("residential", "secondary", "tertiary", "primary_link", "unclassified"):
        for bare in (True, False):
            group = {
                "group": "1",
                "lon": -77.0,
                "lat": 39.0,
                "ways": 1,
                "miles": float(rng.uniform(0.05, 2)),
                "facts": {} if bare else {"speed_mph": 35, "lanes": 2, "town": True},
                "tags": {"highway": highway},
            }
            if not bare:
                group["count_per_day"] = {"median": int(rng.integers(200, 30000))}
            row = np.array([model.features.street(model.features.from_map(group))], dtype=float)
            assert model.chances(group) == pytest.approx(booster.predict(row)[0], abs=1e-9)


def test_a_street_the_formula_alone_rated_gets_the_models_level() -> None:
    rated = {1: classify(QUIET, urban=True), 2: classify(BUSY, urban=True)}
    assert estimate({1: rated[1]}, QUIET) == 1
    quiet, busy = {1: rated[1]}, {1: rated[2]}
    estimate(quiet, QUIET)
    estimate(busy, BUSY)
    for got in (quiet[1], busy[1]):
        assert got.rule.endswith(ESTIMATED_RULE)
        assert got.estimate_miss > 0
    assert int(quiet[1].tier) <= 2 < int(busy[1].tier)


def test_a_rated_street_a_path_and_a_rule_of_its_own_are_left_alone() -> None:
    from dataclasses import replace

    plain = classify(QUIET, urban=True)
    pinned = replace(
        plain,
        adjustment=StressAdjustment(
            computed_tier=Stress.LTS2,
            tier=Stress.LTS3,
            category="other",
            visibility="public",
            annotation_status="approved",
            adjustment_id="a1",
            public_note="Busy.",
        ),
    )
    closed = replace(plain, rule="closed to cars")
    for rated, tags in (
        (pinned, QUIET),
        (closed, QUIET),
        (plain, {"highway": "cycleway"}),
        (plain, {"highway": "service"}),
    ):
        got = {1: rated}
        assert estimate(got, tags) == 0
        assert got[1] is rated
    # A floor of ours that the formula already met leaves no mark on the result.
    assert estimate({1: plain}, QUIET, pinned=(1,)) == 0
    curated = replace(plain, rule="bike lane, narrow; curated lane at 3 lanes: LTS 4")
    assert estimate({1: curated}, QUIET) == 0


def test_a_way_whose_nodes_have_no_place_is_passed_over() -> None:
    got = {1: classify(QUIET, urban=True)}
    nowhere = SimpleNamespace(osm_id=1, tags=QUIET, coordinates=[])
    assert street_estimates.apply([nowhere], got, {}, {1}, {}) == 0


def test_a_traffic_estimate_changes_how_sure_the_model_is_and_never_the_level(monkeypatch) -> None:
    got = {1: classify(BUSY, urban=True)}
    estimate(got, BUSY)
    before = got[1]
    # A model sure of Avoid for a street with an estimate, whatever the trained one would say.
    monkeypatch.setattr(
        street_model.model(),
        "chances",
        lambda group, others=None: [0.0] * 8 + [float("count_estimate" in group)],
        raising=False,
    )
    traffic = {1: {"aadt": 24000, "low": 18000, "high": 30000}, 2: {"aadt": 5}}
    street_estimates.with_traffic([way(1, BUSY), way(2, BUSY)], got, {}, {1}, {}, traffic)
    assert (got[1].tier, got[1].half) == (before.tier, before.half)
    assert got[1].estimate_miss == 5 - (int(before.tier) + 0.5 * before.half)
    assert 2 not in got


@pytest.fixture
def read_with(monkeypatch):
    """What the model is told of each street's other stretches, whatever it makes of them: its
    answers move with each training."""
    told, features = [], street_model.model().features
    street = features.street
    monkeypatch.setattr(
        features, "street", lambda unit: told.append(unit.get("other_stretches")) or street(unit)
    )
    return told


BUSY_SAYS = {"aadt": 24000, "speed_mph": 45, "lanes": 2}


@pytest.mark.parametrize("again", [False, True], ids=["level", "with a traffic estimate"])
def test_a_piece_with_no_count_is_read_with_its_roads_other_stretches(read_with, again) -> None:
    """A short new piece of a busy road says little itself. Another road's count is not its."""
    from dataclasses import replace

    piece = {"highway": "tertiary", "name": "Oak Road"}
    for name, north, says in (
        ("Oak Road", 39.01, BUSY_SAYS),
        ("Elm Road", 39.01, None),
        ("Oak Road", 39.4, None),  # too far away
    ):
        tags = {1: piece, 2: {**BUSY, "highway": "tertiary", "name": name}}
        line = [(-77.0, north), (-77.0, north + 0.02)]
        ways = [way(1, piece), SimpleNamespace(osm_id=2, tags=tags[2], coordinates=line)]
        got = {i: classify(t, urban=True) for i, t in tags.items()}
        read_with.clear()
        if again:  # the busy stretch has the state's figure alone
            got[1] = replace(got[1], estimate_miss=0.1)
            traffic = {1: {"aadt": 3000}, 2: {"aadt": 24000, "source": "hpms"}}
            street_estimates.with_traffic(ways, got, tags, {1, 2}, {}, traffic)
        else:
            got[2] = replace(got[2], volume_aadt=24000)
            street_estimates.apply(ways, got, tags, {1, 2}, {}, {2})
        assert read_with == [says]


def test_the_rural_floor_stands_over_the_models_level(monkeypatch) -> None:
    monkeypatch.setattr(street_model, "best_level", lambda chances: 1.0)
    tags = {"highway": "secondary", "maxspeed": "50 mph", "lanes": "2"}
    got = {1: classify(tags, urban=False)}
    estimate(got, tags, urban=())
    assert RURAL_FLOOR_RULE in got[1].rule and ESTIMATED_RULE in got[1].rule
    assert int(got[1].tier) > 1


def test_the_panel_and_the_open_data_say_who_rated_it() -> None:
    row = {
        "stress_tier": 2,
        "stress_half": True,
        "stress_rule": f"mixed traffic, 25 mph, {ESTIMATED_RULE}",
        "stress_ratings": {"used": agency_lts.MODEL_USED},
        "stress_adjustment_id": None,
    }
    level, why = segment_info.stress_rows(row)[:2]
    assert level["source"] == why["source"] == segment_info.TRAINED_MODEL
    assert open_data.formula_level(row) is None
    assert open_data._source(row) == agency_lts.MODEL_USED
    assert open_data.RATED_BY_WORDS[agency_lts.MODEL_USED] == "trained model's estimate"
    # Once a rater reads it, it is the rater's.
    assert open_data._source({**row, "stress_adjustment_id": "rerate-facts-2027-01-01-5"}) != (
        agency_lts.MODEL_USED
    )


def test_the_writer_keeps_how_far_off_it_may_be() -> None:
    assert writers.SEGMENT_COLUMNS.endswith("estimate_miss")


PATH = {"highway": "cycleway"}


def first_pass(tmp_path, *lines: str) -> dict:
    with gzip.open(tmp_path / street_estimates.FIRST_PASS, "wt") as out:
        out.write("\n".join(["osm_way,highway,level", *lines]))
    return street_estimates.load_first_pass(tmp_path / street_estimates.FIRST_PASS)


def test_a_first_pass_level_is_used_while_the_way_keeps_its_class(tmp_path) -> None:
    levels = first_pass(tmp_path, "1,residential,3.5", "2,secondary,3.5", "3,residential,4.0")
    plain = classify(QUIET, urban=True)
    rated = {1: plain, 2: plain, 3: plain}
    ways = [way(i, QUIET) for i in rated]
    street_estimates.apply(ways, rated, {}, {1, 2, 3}, {}, {3}, levels)
    assert (rated[1].tier, rated[1].half) == (Stress.LTS3, True)
    assert rated[1].rule.endswith(ESTIMATED_RULE) and rated[1].estimate_miss > 0
    assert int(rated[2].tier) <= 2  # now another class: the model reads it afresh
    assert rated[3] is plain  # a rater's row


def test_a_side_path_keeps_its_first_pass_level_beside_a_busy_road(tmp_path) -> None:
    levels = first_pass(tmp_path, "1,cycleway,1.0", "2,cycleway,2.5")
    rated = {i: classify(PATH, urban=True) for i in (1, 2, 3)}
    ways = [way(i, PATH) for i in rated]
    assert street_estimates.apply(ways, rated, {}, set(), {}, (), levels) == 2
    beside = {i: level_of(beside_busy_road_step(rated[i], 4.0)) for i in rated}
    assert beside == {1: 1.0, 2: 2.5, 3: 2.0}
    words = "Path beside a street, estimated by our trained model"
    row = {"stress_tier": 2, "stress_half": True, "stress_rule": rated[2].rule}
    assert segment_info.rule_words(rated[2].rule) == words
    assert segment_info.narrative(row, []) == f"{words}."


def test_no_first_pass_file_is_fine_and_a_level_off_the_scale_is_not(tmp_path) -> None:
    assert street_estimates.load_first_pass(tmp_path / "none.csv.gz") == {}
    with pytest.raises(ValueError, match="way 1"):
        first_pass(tmp_path, "1,residential,2.3")
