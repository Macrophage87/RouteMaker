"""The trained rating models' reading of one street or side path, in plain Python
(docs/stress/rating-model.md).

The model is kept in `scripts/rating_model/`, which trains and tests it with lightgbm. The map
build and the nightly job only ask it about one street at a time, so the decision trees are walked
here instead: neither image needs lightgbm. A test holds the two to the same answers.
"""

from __future__ import annotations

import importlib.util
import json
import lzma
import math
from collections import defaultdict
from collections.abc import Collection
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEATURES = ROOT / "scripts" / "rating_model" / "features.py"
TREES = ROOT / "scripts" / "rating_model" / "models" / "streets.json.xz"
PATH_TREES = TREES.with_name("paths.json.xz")
# Half steps from LTS 1 to 4.5, then 5, Avoid (`rating_model.LEVELS`).
LEVELS = (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0)
TOO_CALM = 2.0  # `rating_model.TOO_CALM`
_DEFAULT_LEFT, _NAN_IS_MISSING = 2, 8  # bits of lightgbm's decision_type


def _features():
    spec = importlib.util.spec_from_file_location("rating_model_features", FEATURES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _trees(text: str) -> list[tuple]:
    trees = []
    for block in text.split("\nTree=")[1:]:
        at = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)

        def numbers(name: str, kind, at=at) -> list:
            return [kind(v) for v in at.get(name, "").split()]

        kinds = numbers("decision_type", int)
        if any(kind & 1 or kind & 12 not in (0, _NAN_IS_MISSING) for kind in kinds):
            raise ValueError("the street model has a kind of split this reader does not know")
        trees.append(
            (
                numbers("split_feature", int),
                numbers("threshold", float),
                kinds,
                numbers("left_child", int),
                numbers("right_child", int),
                numbers("leaf_value", float),
            )
        )
    return trees


class _Model:
    def __init__(self, trees: Path) -> None:
        (text,) = json.loads(lzma.decompress(trees.read_bytes()))
        self.features = _features()
        self.trees = _trees(text)

    def _chances(self, facts: list) -> list[float]:
        row = [float(v) for v in facts]
        scores = [0.0] * len(LEVELS)
        for n, (split, threshold, kinds, left, right, leaves) in enumerate(self.trees):
            node = 0 if split else -1
            while node >= 0:
                value, kind = row[split[node]], kinds[node]
                if value != value:
                    # Missing where the split saw none missing is read as 0, as lightgbm does.
                    goes = kind & _DEFAULT_LEFT if kind & 12 else threshold[node] >= 0
                else:
                    goes = value <= threshold[node]
                node = left[node] if goes else right[node]
            scores[n % len(LEVELS)] += leaves[~node]
        top = max(scores)
        weights = [math.exp(s - top) for s in scores]
        total = sum(weights)
        return [w / total for w in weights]


class StreetModel(_Model):
    def reads(self, highway: str | None) -> bool:
        """Whether it learned from roads of this class: streets, never paths or service roads."""
        return (highway or "").removesuffix("_link") in self.features.ROAD_CLASS

    def chances(self, group: dict, others: list[dict] | None = None) -> list[float]:
        """How likely each of `LEVELS` is, for a street as the map's lists hold one
        (`core.rating_export`, `features.from_map`). `others`: the road's other stretches near it,
        as `features.from_map` gives them."""
        unit = self.features.from_map(group)
        if others:
            unit["other_stretches"] = self.features.what_they_say(others)
        return self._chances(self.features.street(unit))


class PathModel(_Model):
    """Side paths and protected lanes drawn apart from the street they run beside."""

    def chances(self, unit: dict) -> list[float]:
        """As `StreetModel.chances`, for a unit of `features.side_path_from_map`."""
        return self._chances(self.features.side_path(unit))


def _weighed(chances: list[float], level: float) -> float:
    return sum(
        c * (TOO_CALM * (other - level) if other > level else level - other)
        for c, other in zip(chances, LEVELS, strict=True)
    )


def expected_miss(chances: list[float], level: float) -> float:
    """How far the raters' level is likely to be from `level`."""
    return sum(c * abs(other - level) for c, other in zip(chances, LEVELS, strict=True))


def best_level(chances: list[float]) -> float:
    return min(LEVELS, key=lambda level: expected_miss(chances, level))


def best_path_level(chances: list[float]) -> float:
    """As `best_level`, but a level too calm counts `TOO_CALM` times."""
    return min(LEVELS, key=lambda level: _weighed(chances, level))


@lru_cache(maxsize=1)
def model() -> StreetModel:
    return StreetModel(TREES)


@lru_cache(maxsize=1)
def path_model() -> PathModel:
    return PathModel(PATH_TREES)


class Roads:
    """Each named road's stretches, to read each with the others within about 8 miles, as the model
    learned to (`features.add_other_stretches`)."""

    # What `features.what_they_say` reads: a new area has a great many stretches to hold.
    KEPT = ("aadt", "traffic_estimate", "speed_mph", "through_lanes_each_way", "miles")

    def __init__(self, names: Collection[str]) -> None:
        self.model, self.names, self.near = model(), names, defaultdict(list)
        self.features = self.model.features

    def add(self, way_id: int, group: dict) -> None:
        unit = self.features.from_map(group)
        # Quiet streets that are one of many alike have no name there: they are no road's stretch.
        if unit.get("name") in self.names:
            kept = {k: unit[k] for k in self.KEPT if k in unit}
            kept["way"], kept["at"] = way_id, (group["lat"], group["lon"])
            self.near[unit["name"], *self._cell(group)].append(kept)

    def _cell(self, group: dict) -> tuple[int, int]:
        reach = self.features.NEXT
        return int(group["lat"] // reach), int(group["lon"] // reach)

    def others(self, way_id: int, group: dict) -> list[dict]:
        name, (y, x) = self.features.from_map(group).get("name"), self._cell(group)
        return [
            unit
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
            for unit in self.near.get((name, y + dy, x + dx), ())
            if unit["way"] != way_id
            and abs(unit["at"][0] - group["lat"]) + abs(unit["at"][1] - group["lon"])
            < self.features.NEXT
        ]
