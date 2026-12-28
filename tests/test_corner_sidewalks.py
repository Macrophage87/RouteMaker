"""A few metres of a long last-resort sidewalk, ridden at a corner, are read as a link."""

from types import SimpleNamespace

import pytest

from core import routing

WALK = ("4", "none", None, None, None, None, False, None, True, False)
TRAIL = ("1", "path", None, None, None, None, False, None, False, False)
ROAD = ("4", "none", None, None, None, None, False, None, False, False)


def tiers(*ridden: tuple[tuple, float]) -> list[str]:
    rows = [row for row, _ in ridden]
    pieces = [SimpleNamespace(metres=metres) for _, metres in ridden]
    return [row[0] for row in routing.corner_sidewalks_as_links(rows, pieces)]


def test_the_corner_between_a_trail_and_its_crosswalk_is_a_link() -> None:
    assert tiers((TRAIL, 900), (WALK, 6), (TRAIL, 400)) == ["1", "3", "1"]


@pytest.mark.parametrize(
    "ridden",
    [
        ((TRAIL, 900), (WALK, 60), (TRAIL, 400)),  # a sidewalk ridden along
        ((TRAIL, 900), (WALK, 6), (WALK, 6), (TRAIL, 400)),  # short pieces of a longer run
        ((TRAIL, 900), (ROAD, 6), (TRAIL, 400)),  # a busy road, however short
        ((ROAD, 900), (WALK, 6), (ROAD, 400)),  # no trail at either end
    ],
)
def test_anything_else_keeps_its_level(ridden) -> None:
    assert tiers(*ridden) == [row[0] for row, _ in ridden]


def test_a_run_at_the_routes_end_and_the_kept_reading() -> None:
    """The reading is memoized (`_stress_memo`), so it is never changed in place."""
    rows = [TRAIL, WALK]
    pieces = [SimpleNamespace(metres=100), SimpleNamespace(metres=8)]
    read = routing.corner_sidewalks_as_links(rows, pieces)
    assert [row[0] for row in read] == ["1", "3"]
    assert read[1][routing._ROW_SIDEWALK] is True
    assert rows == [TRAIL, WALK]


def test_a_raters_level_stands() -> None:
    rows, pieces = [TRAIL, WALK], [SimpleNamespace(metres=100), SimpleNamespace(metres=8)]
    assert routing.corner_sidewalks_as_links(rows, pieces, {1: ("a rater's row",)}) == rows
