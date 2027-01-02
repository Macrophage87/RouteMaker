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
from pipeline import street_estimates, tree_batch, writers
from routemaker import agency_lts, facility, open_data, street_model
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
        street_model.model().features,
        "street",
        lambda unit: [float("traffic_estimate" in unit)],
    )
    monkeypatch.setattr(
        tree_batch.streets(), "chances", lambda rows: ([0.0] * 8 + row for row in rows)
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


# --- Side paths: the path model (the owner, 2027-01-01) ------------------------------------------


def side_path_map(street_level: int = 4, path_tags: dict | None = None, **path):
    """Way 2 runs beside way 1, a busy road."""
    from dataclasses import replace

    street = replace(classify(BUSY, urban=True), volume_aadt=24000)
    street = replace(street, tier=Stress(street_level), half=False)
    tags = path_tags or {"highway": "cycleway", "surface": "asphalt"}
    rated = {1: street, 2: replace(classify(tags, urban=True), **path)}
    found = {2: facility.SideStreet("Busy Road side path", {1: 500.0})}
    return [way(1, BUSY), way(2, tags)], rated, found


def sure_of(monkeypatch, level: float) -> None:
    chances = [float(x == level) for x in street_model.LEVELS]
    monkeypatch.setattr(tree_batch.paths(), "chances", lambda rows: (chances for _ in rows))


def test_the_path_reader_gives_lightgbms_own_answers() -> None:
    lightgbm = pytest.importorskip("lightgbm")
    model = street_model.path_model()
    (text,) = json.loads(lzma.decompress(street_model.PATH_TREES.read_bytes()))
    booster = lightgbm.Booster(model_str=text)
    for tags in (PATH, {"highway": "path", "width": "3", "foot": "no", "oneway": "yes"}):
        for street in ({}, {"highway": "primary", "aadt": 24000, "speed_mph": 40, "oneway": True}):
            unit = model.features.side_path_from_map(1, tags, "39,-77", 0.3, True, street)
            row = np.array([model.features.side_path(unit)], dtype=float)
            assert model.chances(unit) == pytest.approx(booster.predict(row)[0], abs=1e-9)


def test_an_unread_side_path_gets_the_path_models_level(monkeypatch) -> None:
    sure_of(monkeypatch, 2.5)
    ways, rated, found = side_path_map()
    rated[2] = beside_busy_road_step(rated[2], 4.0)
    done, rows = street_estimates.side_paths(ways, rated, found, {}, {1, 2})
    assert (done, rows) == (1, [])
    assert level_of(rated[2]) == 2.5 and rated[2].estimate_miss == 0
    words = "Path beside a busy road (LTS 4), estimated by our trained model"
    assert segment_info.rule_words(rated[2].rule) == words


def test_the_path_model_is_told_the_path_and_the_street_beside_it(monkeypatch) -> None:
    told = []
    features = street_model.path_model().features
    read = features.side_path
    monkeypatch.setattr(features, "side_path", lambda unit: told.append(unit) or read(unit))
    ways, rated, found = side_path_map()
    street_estimates.side_paths(ways, rated, found, {}, {1, 2})
    (unit,) = told
    (street,) = unit["beside_street_facts"]
    assert (street["highway"], street["aadt"], street["speed_mph"]) == ("secondary", 24000, 45)
    assert unit["tags"]["surface"] == {"asphalt": unit["miles"]}
    assert unit["town_or_country"] == "town"


def test_a_read_path_an_ordinary_sidewalk_and_a_higher_rule_keep_their_level(monkeypatch) -> None:
    sure_of(monkeypatch, 3.0)
    row = StressAdjustment(
        computed_tier=Stress.LTS1,
        tier=Stress.LTS2,
        category="other",
        visibility="public",
        annotation_status="approved",
        adjustment_id="rate-x-a1",
        public_note="Driveways.",
    )
    sidewalk = {"highway": "footway", "footway": "sidewalk", "bicycle": "yes"}
    for tags, path in (
        (None, {"adjustment": row, "tier": Stress.LTS2}),
        (sidewalk, {}),
        (None, {"tier": Stress.LTS4, "rule": "sidewalk ridden where nothing else connects"}),
    ):
        ways, rated, found = side_path_map(path_tags=tags, **path)
        before = rated[2]
        assert street_estimates.side_paths(ways, rated, found, {}, set())[0] == 0
        assert rated[2] is before
    # A floor of ours that the formula already met leaves no mark on the result.
    ways, rated, found = side_path_map()
    assert street_estimates.side_paths(ways, rated, found, {}, set(), {2})[0] == 0


def test_a_first_pass_side_path_keeps_its_level_and_learns_how_sure_it_is(monkeypatch) -> None:
    sure_of(monkeypatch, 2.5)
    rule = f"trail-class way (cycleway), {ESTIMATED_RULE}"
    ways, rated, found = side_path_map(tier=Stress.LTS1, half=True, rule=rule)
    assert street_estimates.side_paths(ways, rated, found, {}, set())[0] == 1
    assert level_of(rated[2]) == 1.5 and rated[2].estimate_miss == 1.0
    assert rated[2].rule == rule


@pytest.mark.parametrize(
    ("row_id", "listed"), [("rate-pasj-a1", True), ("rerate-ways-md-sidepaths-1", False)]
)
def test_the_build_lists_rated_side_paths_for_the_model_to_learn_from(row_id, listed) -> None:
    from types import SimpleNamespace as Row

    ways, rated, found = side_path_map(
        tier=Stress.LTS2, adjustment=Row(adjustment_id=row_id, half=True)
    )
    _, rows = street_estimates.side_paths(ways, rated, found, {}, set())
    assert [r["level"] for r in rows] == ([2.5] if listed else [])


def test_the_streets_read_many_at_once_get_what_the_model_says_of_each() -> None:
    """Of a street with other stretches by its name too, whose facts are averaged in, and with
    traffic estimates after: `StreetModel.chances` of each, to the last bit."""
    ways = []
    for i in range(300):
        tags = {**(BUSY if i % 3 == 0 else QUIET), "name": f"Street {i % 40}", "lanes": str(i % 5)}
        street = way(i, tags)
        street.coordinates = [(-77.0 + i * 1e-4, 39.0), (-77.0 + i * 1e-4, 39.005)]
        ways.append(street)
    urban = frozenset(range(0, 300, 2))
    rated = {w.osm_id: classify(w.tags, urban=w.osm_id in urban) for w in ways}
    model = street_model.model()

    def one_at_a_time(stress, traffic) -> dict[int, list[float]]:
        args = ({}, urban, {}, traffic)
        roads = street_estimates._roads(ways, ways, stress, *args)
        found = {}
        for w in ways:
            group = street_estimates._group(
                w, w.tags, stress[w.osm_id], w.osm_id in urban, None, traffic.get(w.osm_id)
            )
            found[w.osm_id] = model.chances(group, roads.others(w.osm_id, group))
        return found

    chances = one_at_a_time(rated, {})
    assert street_estimates.apply(ways, rated, {}, urban, {}, set()) == len(ways)
    for w in ways:
        level = street_model.best_level(chances[w.osm_id])
        miss = round(street_model.expected_miss(chances[w.osm_id], level), 3)
        assert rated[w.osm_id].estimate_miss == miss
    traffic = {w.osm_id: {"aadt": 500 + 90 * w.osm_id, "source": "hpms"} for w in ways}
    chances = one_at_a_time(rated, traffic)
    street_estimates.with_traffic(ways, rated, {}, urban, {}, traffic)
    for w in ways:
        level = level_of(rated[w.osm_id])
        miss = round(street_model.expected_miss(chances[w.osm_id], level), 3)
        assert rated[w.osm_id].estimate_miss == miss
