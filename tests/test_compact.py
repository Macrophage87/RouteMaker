"""routemaker.compact: lines and rows kept small, and lookups by place that miss nothing.

On the committed files each lookup is asked twice, of the rows with their squares and of the same
rows as a plain tuple (read whole, as before), and must answer the same.
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
import random
import tempfile
from types import SimpleNamespace

import pytest

from core import barriers, climbs_near, hillseek, intervals_near, reach
from routemaker import compact, restricted_sites
from routemaker.compact import Cells, Line, Rows
from routemaker.geo import haversine_lonlat

PAIRS = ((-77.1, 38.9), (-77.0, 39.0), (-76.9, 39.1), (-76.8, 39.0))


def test_a_line_reads_as_its_pairs() -> None:
    line = Line([list(p) for p in PAIRS])
    assert line == PAIRS and tuple(line) == PAIRS and len(line) == 4
    assert (line[0], line[-1], line[1:], line[::-1]) == (
        PAIRS[0], PAIRS[-1], PAIRS[1:], PAIRS[::-1],
    )  # fmt: skip
    assert hash(line) == hash(PAIRS) and line != PAIRS[:3] and Line(line) == line
    assert line.box == (-77.1, 38.9, -76.8, 39.1)
    for i in (4, -5):
        with pytest.raises(IndexError):
            line[i]
    for bad in ([[1, 2, 3]], [[1]], [1, 2], [["x", 1]], [[math.nan, 1]], [[1, math.inf]]):
        with pytest.raises((TypeError, ValueError)):
            Line(bad)


def test_a_file_is_read_with_its_lines_packed(tmp_path) -> None:
    path = tmp_path / "f.json"
    ring = [list(p) for p in PAIRS]
    rows = [
        {"line": ring}, {"line": [[1, 2, 3]]}, {"line": None}, {"line": []},
        {"coordinates": [1, 2]}, {"coordinates": [[ring], [ring, ring]]},
    ]  # fmt: skip
    path.write_text(json.dumps(rows))
    line, three, none, empty, point, multi = compact.read_json(path)
    assert isinstance(line["line"], Line) and line["line"] == PAIRS
    assert three["line"] == [[1, 2, 3]], "left for the reader to refuse, as before"
    assert (none["line"], empty["line"], point["coordinates"]) == (None, [], [1, 2])
    assert isinstance(multi["coordinates"][1][1], Line)


class Counted(tuple):
    """Rows that say which of them were read."""

    def __new__(cls, items):
        self = super().__new__(cls, items)
        self.read = []
        return self

    def __getitem__(self, i):
        self.read.append(i)
        return super().__getitem__(i)


def _boxes(rnd: random.Random, count: int) -> list[compact.Box]:
    out = []
    for _ in range(count):
        # Some on a square's side or corner, either side of zero.
        x, y = (round(rnd.uniform(-1, 1), rnd.choice((1, 4))) for _ in "xy")
        out.append((x, y, x + rnd.choice((0, 0.1, 0.33)), y + rnd.choice((0, 0.1, 0.57))))
    return out


def _meet(a: compact.Box, b: compact.Box) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def test_rows_near_are_every_row_that_touches_in_order_and_few_others() -> None:
    rnd = random.Random(7)
    boxes = _boxes(rnd, 400)
    items = Counted(boxes)
    rows = Rows(items, boxes)
    for one, two in zip(_boxes(rnd, 200), _boxes(rnd, 200), strict=True):
        found = rows.near(one)
        assert [b for b in found if _meet(b, one)] == [b for b in boxes if _meet(b, one)]
        both = [b for b in rows.near(one, two) if _meet(b, one) and _meet(b, two)]
        assert both == [b for b in boxes if _meet(b, one) and _meet(b, two)]
    items.read.clear()
    rows.near((0.01, 0.01, 0.02, 0.02))
    assert 0 < len(items.read) < 60, "rows far away are not read"
    assert compact.near(boxes, (0, 0, 0, 0)) is boxes


def test_rows_by_id_tell_two_ids_of_one_checksum_apart() -> None:
    def climb(name: str) -> hillseek.Climb:
        return hillseek.Climb(name, "4", 1.0, 1.0, 1.0, Line(PAIRS))

    # These two words have the same CRC-32.
    items = Counted(climb(i) for i in ("a", "plumless", "buckeroo", "b"))
    rows = Rows(items, (c.line.box for c in tuple(items)), ("a", "plumless", "buckeroo", "b"))
    assert [rows.by_id(i).id for i in ("buckeroo", "plumless", "b")] == [
        "buckeroo",
        "plumless",
        "b",
    ]
    assert 0 not in items.read, "the others are not read"
    assert rows.by_id("none") is None and compact.by_id((), "a") is None


def test_a_square_and_the_eight_about_it_come_in_the_old_order() -> None:
    """The barriers' ties are settled by it: by column, then up it, then the file's order."""
    rnd = random.Random(3)
    points = [(rnd.uniform(-0.005, 0.005), rnd.uniform(-0.005, 0.005)) for _ in range(500)]
    cells = Cells(0.001, ((x, y, x, y) for x, y in points))
    old: dict[tuple[int, int], list[int]] = {}
    for i, (x, y) in enumerate(points):
        old.setdefault((math.floor(x / 0.001), math.floor(y / 0.001)), []).append(i)
    for x, y in points:
        cx, cy = math.floor(x / 0.001), math.floor(y / 0.001)
        assert cells.around(x, y) == [
            i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in old.get((cx + dx, cy + dy), ())
        ]


def test_a_box_around_a_point_holds_everything_within_reach() -> None:
    rnd = random.Random(5)
    for _ in range(4000):
        a = (rnd.uniform(-180, 180), rnd.uniform(-90, 90))
        scale = rnd.choice((0.01, 1, 60))
        b = (
            (a[0] + rnd.uniform(-scale, scale) + 180) % 360 - 180,
            max(-90.0, min(90.0, a[1] + rnd.uniform(-scale, scale))),
        )
        west, south, east, north = compact.around(a, haversine_lonlat(a, b))
        assert west - 1e-9 <= b[0] <= east + 1e-9 and south - 1e-9 <= b[1] <= north + 1e-9
    assert compact.around((-77.0, 38.9), math.inf) == compact.WORLD
    west, south, east, north = compact.around((-77.0, 38.9), 1000.0)
    assert east - west < 0.03 and north - south < 0.02


# --- rows in a mapped file ------------------------------------------------------------------


def _climbs() -> Rows:
    climbs = tuple(
        hillseek.Climb(name, "4", 1.5, -0.0, 1e-9, Line(PAIRS[k:]), k == 1, label)
        for k, (name, label) in enumerate((("a", None), ("plumless", "Côte"), ("b", "")))
    )
    return Rows(climbs, (c.line.box for c in climbs), (c.id for c in climbs))


def test_mapped_rows_are_the_rows() -> None:
    plain, rows = _climbs(), _climbs().mapped()
    assert type(rows._items) is compact._Mapped
    assert rows == plain and repr(tuple(rows)) == repr(tuple(plain)), "types and signs too"
    assert hash(rows[1]) == hash(plain[1]) and type(rows[1].line) is Line
    assert (rows[-1], rows[1:], rows[::-1]) == (plain[-1], plain[1:], plain[::-1])
    with pytest.raises(IndexError):
        rows[3]
    assert rows.by_id("plumless") == plain[1] and rows.by_id("none") is None
    for box in ((-77.1, 38.9, -77.1, 38.9), (-77, 39, -76, 40), (0, 0, 1, 1)):
        assert rows.near(box) == plain.near(box)


def test_a_mapped_site_keeps_its_nested_lines() -> None:
    site = restricted_sites.Site(
        "s", "Base", ((Line(PAIRS), Line(PAIRS[1:])), (Line(PAIRS),)), (-77.1, 38.9, -76.8, 39.1),
        ((-77.0, 39.0),), (),
    )  # fmt: skip
    (got,) = Rows((site,), (site.box,)).mapped()
    assert got == site and repr(got) == repr(site)


def test_no_rows_are_left_as_they_are() -> None:
    rows = Rows((), ()).mapped()
    assert len(rows) == 0 and rows.near(compact.WORLD) == []


def test_rows_stay_in_memory_where_the_disk_is_full(monkeypatch, caplog) -> None:
    # The file opens and the write fails, as on a full disk.
    monkeypatch.setattr(tempfile, "TemporaryFile", lambda: open("/dev/full", "wb"))
    rows = _climbs().mapped()
    assert type(rows._items) is tuple and rows == _climbs()
    assert rows.by_id("b").id == "b" and "held in memory" in caplog.text


@pytest.mark.skipif(not hasattr(os, "fork"), reason="no fork")
def test_a_mapped_file_has_no_name_and_a_fork_reads_it(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    rows = _climbs().mapped()
    assert list(tmp_path.iterdir()) == []
    pid = os.fork()
    if pid == 0:
        os._exit(0 if rows == _climbs() and rows.by_id("b") else 1)
    assert os.waitpid(pid, 0)[1] == 0


@pytest.mark.parametrize("module", [hillseek, intervals_near])
def test_a_committed_file_mapped_is_the_file_parsed(module) -> None:
    path = module.CLIMBS_FILE if module is hillseek else module.INTERVALS_FILE
    plain, rows = module.parse(compact.read_json(path)), module.load()
    assert type(rows._items) is compact._Mapped and rows == plain


def test_the_committed_sites_and_barriers_mapped_are_the_files_parsed() -> None:
    sites = restricted_sites.sites()
    assert type(sites._items) is compact._Mapped
    assert sites == restricted_sites.parse(compact.read_json(restricted_sites.SITES_FILE))
    plain = barriers.index_of(json.loads(barriers.BARRIERS_PATH.read_text()))
    index = barriers.snapshot()
    assert type(index.barriers) is compact._Mapped and list(index.barriers) == plain.barriers
    for name in ("step_barrier", "step_vertex"):
        assert list(getattr(index, name)) == list(getattr(plain, name))
    for name in ("nodes", "steps"):
        one, two = getattr(index, name).found, getattr(plain, name).found
        assert (list(one.keys), list(one.rows)) == (list(two.keys), list(two.rows))


def test_a_route_s_box_loses_no_climb_it_rides() -> None:
    climbs = hillseek.load()
    for climb in climbs[:: len(climbs) // 20]:
        # Ridden about 65 ft beside its own line: the route's own box need not touch it.
        line = [(x + 2e-4, y + 1e-4) for x, y in climb.line]
        ends = line[0], line[-1], climb.length_m * 1.2
        every = hillseek.ridden(line, hillseek.candidates_for_naming(climbs, *ends))
        boxed = hillseek.candidates_for_naming(climbs, *ends, hillseek.route_box(line))
        assert climb in [r.climb for r in every] and hillseek.ridden(line, boxed) == every


# --- the committed files --------------------------------------------------------------------


@pytest.fixture(scope="module")
def spots() -> list[tuple[float, float]]:
    """Places in every area, on squares' sides and corners, and beyond the map's edges."""
    rnd = random.Random(11)
    lines = [s.line for s in intervals_near.load()]
    out = []
    for n in range(60):
        x, y = rnd.choice(rnd.choice(lines))
        out.append(((x, y), (round(x, 1), y), (round(x, 1), round(y, 1)), (x + 3, y - 2))[n % 4])
    florida = [line[0] for line in lines if line[0][1] < 30]
    return [*out, *rnd.sample(florida, 10)]


def test_the_files_lines_are_packed() -> None:
    assert all(type(c.line) is Line for c in hillseek.load())
    assert all(type(s.line) is Line for s in intervals_near.load())
    assert all(type(b.beside) is Line for b in barriers.snapshot().barriers)
    for site in restricted_sites.sites():
        assert all(type(ring) is Line for polygon in site.polygons for ring in polygon)
        assert all(type(line) is Line for line in site.open_lines)


def test_sites_answer_as_when_every_one_is_read(spots) -> None:
    sites = restricted_sites.sites()
    inside = [
        (sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring))
        for ring in (site.polygons[0][0] for site in sites[::25])
    ]
    found = [restricted_sites.redirect(*p) for p in (*inside, *spots)]
    assert sum(f is not None for f in found) > 20
    every = tuple(sites)  # once: a mapped row is made each time it is asked for
    assert found == [restricted_sites.redirect(*p, every) for p in (*inside, *spots)]


def test_the_hill_seek_answers_as_when_every_climb_is_read(spots) -> None:
    climbs = hillseek.load()
    whole, some = tuple(climbs), 0
    for n, start in enumerate(spots[:24]):
        end = (start[0] + 0.2 * (n % 3), start[1] - 0.1 * (n % 4))
        budget = hillseek._metres(start, end) * 1.3 + (3000, 20000)[n % 2]
        near = hillseek.in_corridor(climbs, start, end, budget, circuity=1.4)
        assert near == hillseek.in_corridor(whole, start, end, budget, circuity=1.4)
        named = hillseek.candidates_for_naming(climbs, start, end, budget)
        assert named == hillseek.candidates_for_naming(whole, start, end, budget)
        some += bool(near) and bool(named)
    assert some > 5


@pytest.mark.parametrize("module, loader", [(climbs_near, hillseek), (intervals_near,) * 2])
def test_near_answers_as_when_every_row_is_read(module, loader, spots, monkeypatch) -> None:
    rows = loader.load()
    found = [module.near(*p, miles) for p in spots[::2] for miles in (1, 15)]
    assert sum(map(bool, found)) > 10
    monkeypatch.setattr(loader, "load", lambda: tuple(rows))
    assert found == [module.near(*p, miles) for p in spots[::2] for miles in (1, 15)]


@pytest.mark.parametrize("module, name", [(hillseek, "climbs"), (intervals_near, "intervals")])
def test_a_point_that_is_not_finite_leaves_out_its_row_alone(module, name, tmp_path) -> None:
    good = {"id": "a", "c": "4", "l": 900, "r": 40, "g": 4.4, "line": [list(p) for p in PAIRS]}
    rows = [
        good,
        *({**good, "id": str(v), "line": [[v, 38.9], [-77, 39]]} for v in (math.nan, math.inf)),
    ]
    path = tmp_path / "f.json"
    path.write_text(json.dumps({"version": module.FORMAT_VERSION, "built": "x", name: rows}))
    assert [row.id for row in module.load(path)] == ["a"]


def test_barriers_are_met_as_when_every_one_is_read() -> None:
    index = barriers.snapshot()
    rnd = random.Random(13)
    flights = [b for b in index.barriers if b.kind == barriers.STEPS]
    nodes = [b for b in index.barriers if b.kind != barriers.STEPS]
    corners = [
        (i, j)
        for i, b in enumerate(index.barriers) if b.kind == barriers.STEPS
        for j in range(len(b.line))
    ]  # fmt: skip
    whole = dataclasses.replace(
        index,
        nodes=SimpleNamespace(around=lambda *_: range(len(nodes))),
        steps=SimpleNamespace(around=lambda *_: range(len(corners))),
        step_barrier=[i for i, _ in corners],
        step_vertex=[j for _, j in corners],
    )
    longest = max(
        flights, key=lambda b: max(b.line.box[2] - b.line.box[0], b.line.box[3] - b.line.box[1])
    )
    lines = [tuple(b.line)[::way] for b in (longest, *rnd.sample(flights, 8)) for way in (1, -1)]
    lines += [(b.beside[0], (b.lon, b.lat), b.beside[-1]) for b in rnd.sample(nodes, 12)]
    found = [barriers.crossings(line, index) for line in lines]
    assert sum(map(bool, found)) > len(lines) / 2
    assert found == [barriers.crossings(line, whole) for line in lines]


def test_reach_counts_as_when_every_place_is_read(spots, monkeypatch) -> None:
    from django.contrib.gis.geos import Polygon

    def rings(p):
        boxes = [(p[0] - r, p[1] - r, p[0] + r, p[1] + r) for r in (0.03, 0.1)]
        return [Polygon.from_bbox(box) for box in boxes]

    places = reach.places()
    found = [reach._count(rings(p)) for p in (*spots, (-77.03, 38.9))]
    assert found[-1][1], "the Metro stations are named"
    monkeypatch.setattr(reach, "places", lambda: {k: list(v) for k, v in places.items()})
    assert found == [reach._count(rings(p)) for p in (*spots, (-77.03, 38.9))]
