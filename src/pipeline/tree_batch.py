"""The trained rating models' trees read for many streets at once (docs/stress/rating-model.md).

`routemaker.street_model` walks the 2,250 trees in plain Python, over a millisecond a street. A map
build asks about millions of streets: 3,400 s of the 2027-01-01 build. Here the trees are read for
a batch of them with numpy, about 17 times as fast, and the answers are the same to the last bit
(tests/test_tree_batch.py).

How: number each tree's leaves from left to right and give each split the set of leaves on its left
side, as bits. A street that a split sends right cannot end on those leaves, so the leaf it ends on
is the first one left when the sets of every such split are taken away. For one fact the splits
that send a street right depend only on how many of the trees' thresholds its value is above, so
what they leave is worked out once for each such count (`_Fact`).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Sequence
from functools import lru_cache
from itertools import islice
from typing import NamedTuple

from routemaker import street_model

# Streets read at once: their leaf sets (4 bytes a tree) stay in a processor's cache.
# Our default.
BATCH = 256


class _Fact(NamedTuple):
    column: int
    thresholds: object  # the trees' distinct ones for this fact, in order
    trees: object  # the trees with a split on it
    # The leaves left in each of `trees` (a row each), by the count of thresholds passed, then
    # for a fact nobody recorded.
    left: object


class TreeBatch:
    def __init__(self, trees: Sequence[tuple]) -> None:
        import numpy as np  # here: the api image imports pipeline modules but has no numpy

        most = max(len(leaves) for *_, leaves in trees)
        if most > 64:
            raise ValueError(f"a tree of {most} leaves, over the 64 this reader holds as bits")
        self.bits = np.uint32 if most <= 32 else np.uint64
        every = (1 << (32 if most <= 32 else 64)) - 1
        self.leaves = np.zeros((len(trees), most))
        splits: dict[int, list[tuple[float, int, int, bool]]] = {}
        for number, (split, threshold, kinds, left, right, leaves) in enumerate(trees):
            order: list[int] = []  # the tree's leaves, left to right
            held: dict[int, int] = {}  # each split's left side, as bits

            def below(node: int, left=left, right=right, order=order, held=held) -> None:
                if node < 0:
                    order.append(~node)
                    return
                start = len(order)
                below(left[node])
                held[node] = (1 << len(order)) - (1 << start)
                below(right[node])

            below(0 if split else -1)
            self.leaves[number, : len(order)] = [leaves[i] for i in order]
            for node, mask in held.items():
                kind = kinds[node]
                # As `street_model._chances` reads a missing fact.
                goes_left = kind & street_model._DEFAULT_LEFT if kind & 12 else threshold[node] >= 0
                splits.setdefault(split[node], []).append(
                    (threshold[node], number, every & ~mask, bool(goes_left))
                )
        self.facts = []
        for column, found in splits.items():
            cuts = sorted({cut for cut, *_ in found})
            at = {cut: i for i, cut in enumerate(cuts)}
            used = sorted({number for _, number, *_ in found})
            place = {number: i for i, number in enumerate(used)}
            left = np.full((len(cuts) + 2, len(used)), every, dtype=self.bits)
            for cut, number, mask, goes_left in found:
                # Passed by every value above it: each row from the next one on.
                left[at[cut] + 1, place[number]] &= self.bits(mask)
                if not goes_left:
                    left[-1, place[number]] &= self.bits(mask)
            np.bitwise_and.accumulate(left[:-1], axis=0, out=left[:-1])
            by_tree = np.ascontiguousarray(left.T)
            self.facts.append(_Fact(column, np.array(cuts), np.array(used), by_tree))

    def scores(self, rows: Sequence[Sequence[float]]) -> list[list[float]]:
        """Each row's sum of leaves for each level, the trees added in their order."""
        import numpy as np

        facts = np.array([[float(v) for v in row] for row in rows])
        ends = np.full((len(self.leaves), len(rows)), np.iinfo(self.bits).max, dtype=self.bits)
        for column, thresholds, trees, left in self.facts:
            values = facts[:, column]
            passed = np.searchsorted(thresholds, values, side="left")
            passed[np.isnan(values)] = left.shape[1] - 1
            ends[trees] &= left.take(passed, axis=1)
        first = np.bitwise_count((ends & -ends) - self.bits(1))
        found = np.take_along_axis(self.leaves, first.astype(np.intp), axis=1)
        levels = len(street_model.LEVELS)
        scores = np.zeros((levels, len(rows)))
        for start in range(0, len(found), levels):
            some = found[start : start + levels]
            scores[: len(some)] += some
        return scores.T.tolist()

    def chances(self, rows: Iterable[Sequence[float]]) -> Iterator[list[float]]:
        """`street_model._Model._chances` of each row, in order."""
        rows = iter(rows)
        while some := list(islice(rows, BATCH)):
            for scores in self.scores(some):
                top = max(scores)
                weights = [math.exp(s - top) for s in scores]
                total = sum(weights)
                yield [w / total for w in weights]


@lru_cache(maxsize=1)
def streets() -> TreeBatch:
    return TreeBatch(street_model.model().trees)


@lru_cache(maxsize=1)
def paths() -> TreeBatch:
    return TreeBatch(street_model.path_model().trees)
