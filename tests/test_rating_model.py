"""The trained rating model kept as a check on the raters (docs/stress/rating-model.md)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

FOLDER = Path(__file__).resolve().parents[1] / "scripts" / "rating_model"
sys.path.insert(0, str(FOLDER))

import features  # noqa: E402
import rating_model  # noqa: E402


def street(id_: str = "D1", **facts) -> dict:
    return {
        "id": id_,
        "kind": "ordinary road (named)",
        "highway": "residential",
        "town_or_country": "town",
        "miles": 0.4,
        "ways": 2,
        "legal_default_mph": 25,
        **facts,
    }


BUSY = {
    "highway": "primary",
    "town_or_country": "country",
    "speed_mph": 55,
    "through_lanes_each_way": 2,
    "lanes_each_way_source": "osm",
    "aadt": 24000,
    "aadt_year": 2025,
}


def arm(way: int, highway: str, bearing: int, **facts) -> dict:
    return {"osm_way": way, "class": highway, "bearing": bearing, "direction": "both", **facts}


def junction(id_: str = "j1", **main) -> dict:
    road = {"level": 4.5, "speed_mph": 55, "aadt": 20000, "through_lanes_each_way": 2, **main}
    return {
        "id": id_,
        "control": {"traffic_signals": False, "node_tags": None},
        "flags": {"major_road": True},
        "legs": [
            {"leg": "elm", "divided": False, "arms": [arm(1, "residential", 0, level=1)]},
            {"leg": "elm 2", "divided": False, "arms": [arm(1, "residential", 180, level=1)]},
            {"leg": "main", "divided": True, "arms": [arm(2, "primary", 90, **road)]},
            {"leg": "main 2", "divided": True, "arms": [arm(2, "primary", 270, **road)]},
        ],
    }


def test_the_kept_model_calls_a_quiet_street_calm_and_a_highway_stressful() -> None:
    items = [street(aadt=300), street("D2", **BUSY)]
    ((levels, chance, risk),) = rating_model.predict(
        rating_model.load("streets"), rating_model.facts("streets", items)
    )
    assert levels[0] <= 1.5 and levels[1] >= 4
    assert ((chance > 0) & (chance <= 1)).all() and (risk >= 0).all()


def test_the_kept_junction_model_finds_a_highway_hard_to_cross() -> None:
    quiet = junction("j2", level=1, speed_mph=25, aadt=300, through_lanes_each_way=1)
    for leg in quiet["legs"]:
        leg["divided"] = False
    items = [junction(), quiet]
    cross, left = rating_model.predict(
        rating_model.load("junctions"), rating_model.facts("junctions", items)
    )
    assert cross[0][0] >= 3.5 > cross[0][1]
    assert left[0][0] > left[0][1]


def test_the_junction_facts_say_who_must_stop_and_how_many_lanes_there_are() -> None:
    before = rating_model.features.junction(junction())
    item = junction()
    item["legs"][0]["arms"][0]["approach_tags"] = {"highway": "stop"}
    after = rating_model.features.junction(item)
    assert len(before) == len(after) == 86
    changed = [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b and a == a]
    assert changed == [72]


def test_a_missing_count_or_speed_is_filled_from_the_local_records_and_never_overwritten() -> None:
    records = [{"count_per_day": 900, "one_direction": True}, {"speed_mph": 35}]
    filled = features.with_local_records(street(agency_records=records))
    assert (filled["aadt"], filled["speed_mph"]) == (1800, 35)
    known = features.with_local_records(street(aadt=50, speed_mph=20, agency_records=records))
    assert (known["aadt"], known["speed_mph"]) == (50, 20)


def test_a_stretch_with_no_count_is_judged_by_the_rest_of_its_road() -> None:
    road = {"name": "Main Street", "state": "PA", "highway": "secondary", "near": "41.2,-76.0"}
    bare = {**street("D1", **road), "miles": 0.05}
    busy = [
        street(f"D{n}", **{**road, "near": f"41.2,-76.0{n}"}, aadt=14000, speed_mph=40)
        for n in (2, 3)
    ]
    far = [{**unit, "near": "41.9,-76.0"} for unit in busy]

    def rated(units: list[dict]) -> float:
        """The bare stretch's expected level: the one given is rounded to a half step."""
        units = [dict(unit) for unit in units]
        features.add_other_stretches(units)
        facts = rating_model.facts("streets", units)
        chance = rating_model.load("streets")[0].predict(facts)[0][:9]
        return float((chance * rating_model.LEVELS[:9]).sum() / chance.sum())

    assert rated([bare, *busy]) > rated([bare, *far]) + 0.25


def test_the_states_traffic_figure_stands_in_unless_marked_as_an_areas_average() -> None:
    def traffic(aadt=None, **marks) -> float | None:
        state = {"aadt": 9000, "source": "hpms", **marks}
        return features._traffic(street(aadt=aadt, traffic_estimate=state))

    assert (traffic(), traffic(aadt=500)) == (9000, 500)
    for mark in ("average", "area_average", "maybe_one_figure_for_many_roads"):
        assert traffic(**{mark: True}) is None


def test_the_citys_street_width_parking_and_bike_lane_are_read() -> None:
    def last_facts(**record) -> list[float]:
        return features.street(street(agency_records=[record]))[-3:]

    assert last_facts(
        width_ft=[30, 40], sides_with_parking={"2": 5, "1": 3}, bike_lane="protected"
    ) == [35, 2, 3]
    assert last_facts(
        width_ft=[30, 60],
        middle_width_ft=34,
        sides_with_parking=0,
        bike_lane={"signs only": 1, "painted, buffered": 2},
    ) == [34, 0, 2]
    assert np.isnan(last_facts(speed_mph=25)).all()


def test_a_missing_fact_is_nan_not_zero() -> None:
    row = features.street(street())
    assert np.isnan(row[3]) and row[4] == 25  # no recorded speed, a legal default
    assert len(features.junction(junction())) == 86 and len(row) == 55


def write(path: Path, rows: list[dict]) -> str:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def test_the_check_lists_only_wide_gaps_and_hides_both_answers_from_the_second_rater(
    tmp_path,
) -> None:
    items = [street("D3", name="Elm Street", aadt=300), street("D2", **BUSY), street("D1", **BUSY)]
    # The first two are rated as the model would; the last is a highway someone called calm.
    ratings = [{"id": "D3", "final": 1}, {"id": "D2", "final": 4.5}, {"id": "D1", "final": 1}]
    pair = [write(tmp_path / "units.jsonl", items), write(tmp_path / "final.jsonl", ratings)]
    out = tmp_path / "out"
    assert rating_model.main(["differ", "streets", "--pair", *pair, "--out", str(out)]) == 0
    with (out / "differ.csv").open(encoding="utf-8") as file:
        (row,) = csv.DictReader(file)
    assert row["id"] == "D1" and row["raters"] == "1.0" and float(row["model"]) >= 4
    assert [json.loads(x) for x in (out / "blind.jsonl").read_text().splitlines()] == [items[2]]


def test_ratings_the_raters_called_too_calm_come_first() -> None:
    predicted = [(np.array([1.0, 4.0, 4.0, 2.0]), np.array([0.9, 0.5, 0.9, 0.9]))]
    found = rating_model.gaps("streets", [(4.0,), (2.0,), (2.0,), (2.5,)], predicted, 1.0)
    assert [gap["index"] for gap in found] == [2, 1, 0]


def test_a_closed_road_and_a_move_nobody_can_make_are_not_compared(tmp_path) -> None:
    path = write(tmp_path / "r.jsonl", [{"id": "D1", "final": "closed"}, {"id": "D2", "final": 2}])
    assert rating_model.raters("streets", path) == {"D2": (2.0,)}
    answer = {"cross": None, "left": {"stress": 3}}
    path = write(tmp_path / "j.jsonl", [{"id": "j1", "answer": answer}])
    assert rating_model.raters("junctions", path) == {"j1": (None, 3.0)}
    predicted = [(np.array([4.0]), np.array([0.9])), (np.array([np.nan]), np.array([0.9]))]
    assert rating_model.gaps("junctions", [(None, 3.0)], predicted, 1.0) == []


def test_a_junction_with_no_road_for_cars_is_left_out() -> None:
    paths = {"id": "j3", "legs": [{"leg": "p", "arms": [arm(5, "footway", 0)]}]}
    assert not rating_model.usable("junctions", paths)
    assert rating_model.usable("junctions", junction())


def spread(n: int = 600) -> list[dict]:
    """Streets over many squares, some of them hidden."""
    places = [f"{38 + i % 20 / 2 + 0.2:.3f},{-90 + i // 20 / 2 + 0.2:.3f}" for i in range(n)]
    return [street(f"D{i}", near=at, aadt=300 + 40 * i) for i, at in enumerate(places)]


def improve(tmp_path, items: list[dict], levels: list[float]) -> Path:
    ratings = [{"id": item["id"], "final": x} for item, x in zip(items, levels, strict=True)]
    pair = [write(tmp_path / "u.jsonl", items), write(tmp_path / "f.jsonl", ratings)]
    out = tmp_path / "new.json.xz"
    assert rating_model.main(["improve", "streets", "--pair", *pair, "--out", str(out)]) == 0
    return out


def test_a_new_model_is_kept_only_when_it_does_better_in_the_hidden_squares(
    tmp_path, capsys
) -> None:
    items = spread()
    assert 0 < sum(map(rating_model.hidden, items)) < len(items) / 4
    # Ratings the present model gives already: nothing can beat it.
    present = rating_model.predict(
        rating_model.load("streets"), rating_model.facts("streets", items)
    )[0][0]
    assert not improve(tmp_path, items, present.tolist()).exists()
    assert "no better" in capsys.readouterr().out
    # Raters who call every one of these streets stressful: the new model learns it.
    assert improve(tmp_path, items, [4.5] * len(items)).exists()


def test_no_model_learns_from_a_hidden_square(tmp_path, monkeypatch) -> None:
    items = spread()
    pair = [
        write(tmp_path / "u.jsonl", items),
        write(tmp_path / "f.jsonl", [{"id": i["id"], "final": 2} for i in items]),
    ]
    learned = []
    monkeypatch.setattr(rating_model, "train", lambda _k, x, _r, _m: learned.append(len(x)) or "")
    rating_model.learn("streets", [pair])
    assert learned == [sum(not rating_model.hidden(i) for i in items)]


def test_side_paths_are_learned_from_and_ordinary_sidewalks_are_not(tmp_path) -> None:
    def path(id_: str, tags: dict) -> dict:
        unit = features.side_path_from_map(1, tags, "38.700,-77.200", 0.4, True, {"aadt": 20000})
        return unit | {"id": id_, "level": 2}

    walk = {"highway": "footway", "footway": "sidewalk"}
    items = [
        path("A1", {"highway": "cycleway"}),
        path("A2", walk | {"bicycle": "designated"}),
        path("A3", walk | {"bicycle": "yes"}),
        path("A4", {"highway": "steps"}),
        street("D1", near="38.700,-77.200") | {"level": 2},
    ]
    file = write(tmp_path / "u.jsonl", items)
    found, _ = rating_model.load_pairs("paths", [[file, file]])
    assert [item["id"] for item in found] == ["A1", "A2"]
    levels = rating_model.predict(rating_model.load("paths"), rating_model.facts("paths", found))
    assert all(1 <= level <= 3 for level in levels[0][0])


def test_a_map_group_reaching_into_a_hidden_square_is_not_learned_from() -> None:
    inside = next(i for i in spread() if rating_model.hidden(i))
    lat, lon = map(float, inside["near"].split(","))
    # Squares start on whole halves: 0.25 south of its middle is the edge, 0.05 more is outside.
    beside = street("D1", near=f"{lat - 0.25:.3f},{lon:.3f}")
    assert not rating_model.hidden(beside) and rating_model.taught(beside)
    assert not rating_model.taught(beside | {"kind": rating_model.features.FROM_MAP})


def test_too_calm_costs_twice_too_harsh_and_half_a_level_nothing() -> None:
    rated = np.array([3.0, 3.0])
    assert rating_model.cost(rated, np.array([2.5, 3.5])).tolist() == [0, 0]
    assert rating_model.cost(rated, np.array([2.0, 4.0])).tolist() == [1, 0.5]


def test_calling_a_hard_crossing_one_nobody_can_make_is_a_miss() -> None:
    rated = np.array([4.0, np.nan, np.nan])
    assert rating_model.cost(rated, np.array([np.nan, 2, np.nan])).tolist() == [2, 2, 0]


def test_a_gain_no_bigger_than_chance_does_not_replace_the_model() -> None:
    present = np.array([1.0, 0.0] * 50)
    assert not rating_model.better(present, present)
    assert not rating_model.better(present, np.array([0.0, 1.0] * 49 + [0.0, 0.0]))
    assert rating_model.better(present, np.zeros(100))


def test_the_builds_rated_junctions_are_both_files_of_a_pair(tmp_path) -> None:
    row = junction() | {"answer": {"cross": 4.5, "left": None}}
    path = write(tmp_path / "rated-junctions.jsonl", [row])
    items, ratings = rating_model.load_pairs("junctions", [[path, path]])
    assert [i["id"] for i in items] == ["j1"] and ratings == [(4.5, None)]


def test_nothing_readable_fails_plainly(tmp_path) -> None:
    items = write(tmp_path / "units.jsonl", [street("A1")])
    with pytest.raises(SystemExit, match="FAILED"):
        rating_model.main(["rate", "streets", "--items", items, "--out", str(tmp_path / "o")])


def test_a_first_pass_says_who_rated_it_and_which_street_may_be_too_calm(tmp_path) -> None:
    thin = street("D2", highway="secondary", town_or_country="country", legal_default_mph=55)
    items = write(tmp_path / "units.jsonl", [street(aadt=300), thin])
    out = tmp_path / "first.jsonl"
    assert rating_model.main(["rate", "streets", "--items", items, "--out", str(out)]) == 0
    quiet, unsure = (json.loads(row) for row in out.read_text().splitlines())
    assert quiet["rated_by"] == "model"
    (risk,) = (key for key in quiet if key.endswith("_too_calm"))
    assert quiet[risk] < unsure[risk]


def test_a_flashing_light_is_not_read_as_a_signal() -> None:
    dark, lit = junction(), junction()
    lit["control"]["node_tags"] = {
        "1": {"highway": "traffic_signals", "traffic_signals": "blinker"}
    }
    dark["control"]["node_tags"] = {"1": {}}
    assert np.array_equal(features.junction(lit), features.junction(dark), equal_nan=True)
