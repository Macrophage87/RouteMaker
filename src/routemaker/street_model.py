"""The trained rating model's reading of one street, in plain Python (docs/stress/rating-model.md).

The model is kept in `scripts/rating_model/`, which trains and tests it with lightgbm. The map
build and the nightly job only ask it about one street at a time, so the decision trees are walked
here instead: neither image needs lightgbm. A test holds the two to the same answers.
"""

from __future__ import annotations

import importlib.util
import json
import lzma
import math
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEATURES = ROOT / "scripts" / "rating_model" / "features.py"
TREES = ROOT / "scripts" / "rating_model" / "models" / "streets.json.xz"
# Half steps from LTS 1 to 4.5, then 5, Avoid (`rating_model.LEVELS`).
LEVELS = (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0)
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


class StreetModel:
    def __init__(self) -> None:
        (text,) = json.loads(lzma.decompress(TREES.read_bytes()))
        self.features = _features()
        self.trees = _trees(text)

    def reads(self, highway: str | None) -> bool:
        """Whether it learned from roads of this class: streets, never paths or service roads."""
        return (highway or "").removesuffix("_link") in self.features.ROAD_CLASS

    def chances(self, group: dict) -> list[float]:
        """How likely each of `LEVELS` is, for a street as the map's lists hold one
        (`core.rating_export`, `features.from_map`)."""
        row = [float(v) for v in self.features.street(self.features.from_map(group))]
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


def expected_miss(chances: list[float], level: float) -> float:
    """How far the raters' level is likely to be from `level`."""
    return sum(c * abs(other - level) for c, other in zip(chances, LEVELS, strict=True))


def best_level(chances: list[float]) -> float:
    return min(LEVELS, key=lambda level: expected_miss(chances, level))


@lru_cache(maxsize=1)
def model() -> StreetModel:
    return StreetModel()
