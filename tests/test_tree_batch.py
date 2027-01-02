"""The trained model's trees read for many rows at once (`pipeline.tree_batch`) give
`routemaker.street_model`'s own answers, to the last bit."""

from __future__ import annotations

import math
import random

import pytest

from pipeline import tree_batch
from routemaker import street_model


@pytest.mark.parametrize(
    ("model", "batch"),
    [(street_model.model, tree_batch.streets), (street_model.path_model, tree_batch.paths)],
)
def test_many_rows_at_once_are_answered_as_one_at_a_time(model, batch) -> None:
    trees = model().trees
    cuts: dict[int, set[float]] = {}
    for split, threshold, *_ in trees:
        for column, cut in zip(split, threshold, strict=True):
            cuts.setdefault(column, set()).add(cut)
    rng = random.Random(1)

    def value(column: int) -> float:
        # On a threshold, just either side of one, between, far out, or not recorded.
        cut = rng.choice(sorted(cuts.get(column, {0.0})))
        return rng.choice(
            [cut, math.nextafter(cut, math.inf), math.nextafter(cut, -math.inf), cut + 0.5]
            + [0.0, -1e9, 1e9, math.nan, math.nan]
        )

    rows = [[value(c) for c in range(max(cuts) + 1)] for _ in range(tree_batch.BATCH + 44)]
    found = list(batch().chances(rows))
    assert found == [model()._chances(row) for row in rows]
    assert len({tuple(f) for f in found}) > 100, "the rows must not all end on the same leaves"


def test_no_rows_no_answers() -> None:
    assert list(tree_batch.streets().chances([])) == []
