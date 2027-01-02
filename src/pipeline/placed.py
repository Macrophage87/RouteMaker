"""The extract's ways by place, for the rules that ask what each way lies in or beside.

`classify_facilities` was one thread for 7,938 s of the 2027-01-01 build. Two kinds of asking were
nearly half of it, and both are cut down here with the answers unchanged (tests/test_placed.py):

- Eight kinds of area (`pipeline.restricted_areas`) were asked about every way, and nearly all ways
  lie near no such area. `Placed` works out the ways' boxes once, and `near` gives the ways whose
  box may touch an area's.
- Which sidewalks run beside a road (`routemaker.sidewalks.beside` and `roadless`) was asked four
  times over every road there is. `beside_roads` leaves out the roads near no sidewalk asked about
  and shares the rest out, by place, to the rebuild's forked workers.
"""

from __future__ import annotations

import math
from array import array
from collections.abc import Callable, Iterable, Sequence
from itertools import chain

from routemaker.compact import Line

from . import conflation, forked

Points = Sequence[tuple[float, float]]
# The grid `touching` marks, in degrees: about a third of a mile. Our default.
CELL = 0.005
# Lines laid out at once.
CHUNK = 100_000
# How far round the sidewalks asked about roads are read, in degrees: at least 600 ft anywhere on
# the map, past the 420 ft or so that a road can lie from a point it is tested against
# (`sidewalks.ROADLESS_M`, in cells of that size and their neighbors).
MARGIN = 0.005


class Lines:
    """Lines' points in one flat array, which a forked worker reads without copying it, and each
    line's west, south, east and north (`boxes`), NaN for a line of no points."""

    def __init__(self, lines: Sequence[Points], keep: bool = True) -> None:
        """`keep`: hold the points too, for `of`."""
        import numpy as np  # here: the api image imports pipeline modules but has no numpy

        counts = np.fromiter(map(len, lines), dtype=np.int64, count=len(lines))
        self.starts = np.concatenate(([0], np.cumsum(counts)))
        self.boxes = np.full((len(lines), 4), math.nan)
        self.points = np.empty((int(self.starts[-1]), 2)) if keep else None
        for start in range(0, len(lines), CHUNK):
            points = np.frombuffer(
                b"".join(
                    line._xy if isinstance(line, Line) else array("d", chain.from_iterable(line))
                    for line in lines[start : start + CHUNK]
                )
            ).reshape(-1, 2)
            starts = self.starts[start : start + CHUNK + 1]
            if keep:
                self.points[starts[0] : starts[-1]] = points
            full = np.flatnonzero(np.diff(starts))
            if len(full):
                first = starts[full] - starts[0]
                self.boxes[start + full, :2] = np.minimum.reduceat(points, first)
                self.boxes[start + full, 2:] = np.maximum.reduceat(points, first)

    def of(self, i: int) -> list[tuple[float, float]]:
        return [(x, y) for x, y in self.points[self.starts[i] : self.starts[i + 1]].tolist()]


def touching(boxes, held):
    """Which of `boxes` may touch one of the boxes `held`, as a mask: read off a grid, so a few too
    many and never too few."""
    import numpy as np

    touch = np.zeros(len(boxes), dtype=bool)
    full = np.flatnonzero(~np.isnan(boxes[:, 0]))
    held = held[~np.isnan(held[:, 0])]
    if not len(held) or not len(full):
        return touch
    cells = np.floor(boxes[full] / CELL).astype(np.int64)
    low, high = cells[:, :2].min(axis=0), cells[:, 2:].max(axis=0)
    size = high - low + 1
    marks = np.floor(held / CELL).astype(np.int64)
    marks = marks[(marks[:, :2] <= high).all(axis=1) & (marks[:, 2:] >= low).all(axis=1)]
    west, south = (np.maximum(marks[:, :2], low) - low).T
    east, north = (np.minimum(marks[:, 2:], high) - low + 1).T
    # How many of `held` cover each cell, then how many covered cells lie south and west of each
    # corner, so each box is asked with four reads.
    cover = np.zeros(size + 1, dtype=np.int32)
    np.add.at(cover, (west, south), 1)
    np.add.at(cover, (east, north), 1)
    np.add.at(cover, (west, north), -1)
    np.add.at(cover, (east, south), -1)
    cover.cumsum(axis=0, out=cover).cumsum(axis=1, out=cover)
    covered = np.zeros(size + 1, dtype=np.int32)
    np.cumsum(cover[:-1, :-1] > 0, axis=0, out=covered[1:, 1:])
    covered.cumsum(axis=1, out=covered)
    (x0, y0), (x1, y1) = (cells[:, :2] - low).T, (cells[:, 2:] - low + 1).T
    inside = covered[x1, y1] - covered[x0, y1] - covered[x1, y0] + covered[x0, y0]
    touch[full] = inside > 0
    return touch


class Placed(list):
    """(way id, tags, coordinates) of every way; the coordinates must not change after."""

    def __init__(self, rows: Iterable[tuple]) -> None:
        super().__init__(rows)
        self.boxes = Lines([coordinates for _id, _tags, coordinates in self], keep=False).boxes


def near(ways, areas: Iterable, also: Callable[[dict[str, str]], bool] | None = None):
    """Of `Placed` ways, those whose box may touch the box of one of `areas`
    (`restricted_areas.Area`) and those whose tags `also` asks for, in order: none of the others has
    a point, or any of its length, inside an area. Any other `ways` are given back as they are."""
    if not isinstance(ways, Placed):
        return ways
    import numpy as np

    touch = touching(ways.boxes, np.array([area[0] for area in areas], dtype=float).reshape(-1, 4))
    if also is None:
        return [ways[i] for i in np.flatnonzero(touch).tolist()]
    return [row for row, asked in zip(ways, touch.tolist(), strict=True) if asked or also(row[1])]


def beside_roads(
    test: Callable[[list, list], set[int]],
    sidewalks: Sequence[tuple[int, Points]],
    roads: Sequence[tuple[int, Points]],
) -> set[int]:
    """`test(sidewalks, roads)`, `routemaker.sidewalks.beside` or `roadless`: each judges a sidewalk
    by the roads within `MARGIN` of it alone. In slices of the sidewalks by place on the rebuild's
    forked workers (`conflation.WORKERS`), each with the roads round its own."""
    if not forked.will_fork(len(sidewalks) + len(roads), conflation.WORKERS) or not sidewalks:
        return test(sidewalks, roads)
    import numpy as np

    asked = Lines([coordinates for _id, coordinates in sidewalks])
    round_them = asked.boxes + (-MARGIN, -MARGIN, MARGIN, MARGIN)
    beside = Lines([coordinates for _id, coordinates in roads])
    close = np.flatnonzero(touching(beside.boxes, round_them))
    boxes = beside.boxes[close]
    # South to north, so a slice is a band of the map.
    order = np.argsort(asked.boxes[:, 1], kind="stable")

    def judge(start: int, stop: int) -> list[int]:
        mine = order[start:stop]
        if np.isnan(round_them[mine, 0]).all():
            west, south, east, north = (math.nan,) * 4
        else:
            west, south = np.nanmin(round_them[mine, :2], axis=0)
            east, north = np.nanmax(round_them[mine, 2:], axis=0)
        by_them = close[
            (boxes[:, 0] <= east)
            & (boxes[:, 2] >= west)
            & (boxes[:, 1] <= north)
            & (boxes[:, 3] >= south)
        ]
        return list(
            test(
                [(i, asked.of(i)) for i in mine.tolist()],
                [(i, beside.of(i)) for i in by_them.tolist()],
            )
        )

    found: set[int] = set()
    for part in forked.map_slices(
        judge,
        len(sidewalks),
        conflation.WORKERS,
        min_items=1,
        deadline=conflation.DEADLINE,
        slices_per_worker=8,
    ):
        found.update(part)
    return {way_id for i, (way_id, _line) in enumerate(sidewalks) if i in found}
