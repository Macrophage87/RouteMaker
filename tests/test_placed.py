"""`classify_facilities`' ways by place, and its work on forked workers, give the answers that
asking about every way in one process gives (`pipeline.placed`, `pipeline.run.facility_kinds`)."""

from __future__ import annotations

import os
import random
import signal
from concurrent.futures.process import BrokenProcessPool
from types import SimpleNamespace

import pytest

from pipeline import conflation, forked, placed, run
from pipeline import restricted_areas as ra
from pipeline.rebuild import RebuildTimedOut
from routemaker import bike_space, facility, sidewalks
from routemaker.compact import Line

WEST, SOUTH, SIZE = -77.10, 38.90, 0.06
TAGS = [
    {"highway": "service"},
    {"highway": "service", "service": "parking_aisle"},
    {"highway": "service", "golf_cart": "designated"},
    {"highway": "path", "golf": "cartpath"},
    {"highway": "residential", "name": "Oak Street"},
    {"highway": "primary", "ref": "US 1", "cycleway:right": "track"},
    {"highway": "secondary", "cycleway": "lane", "motor_vehicle:conditional": "no @ (Sa,Su)"},
    {"highway": "living_street", "motor_vehicle": "no"},
    {"highway": "path", "surface": "ground", "name": "Ridge Trail"},
    {"highway": "track", "surface": "unpaved"},
    {"highway": "cycleway", "bicycle": "designated"},
    {"highway": "footway", "footway": "sidewalk"},
    {"highway": "footway", "footway": "sidewalk", "bicycle": "yes"},
    {"railway": "rail"},
]


class Text(str):
    """A tag value some reader made as its own kind of string."""


def line(rng: random.Random) -> list[tuple[float, float]]:
    x, y = WEST + rng.random() * SIZE, SOUTH + rng.random() * SIZE
    points = [(x, y)]
    for _ in range(rng.choice([0, 1, 1, 2, 5])):
        x, y = x + rng.uniform(-0.002, 0.002), y + rng.uniform(-0.002, 0.002)
        points.append((x, y))
    return points


@pytest.fixture(scope="module")
def ways() -> list[SimpleNamespace]:
    rng = random.Random(5)
    found = []
    for i in range(3000):
        points = [] if i % 500 == 7 else line(rng)
        # A rebuild holds `Line`s; a few lists too, as the tests' own ways are.
        found.append(
            SimpleNamespace(
                osm_id=10_000 - i,
                tags=dict(rng.choice(TAGS)),
                coordinates=points if i % 3 else Line(points),
            )
        )
    return found


@pytest.fixture(scope="module")
def areas() -> list:
    rng = random.Random(6)
    found = []
    for i in range(25):
        x, y = WEST + rng.random() * SIZE, SOUTH + rng.random() * SIZE
        w, h = rng.uniform(0.0003, 0.008), rng.uniform(0.0003, 0.008)
        ring = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
        name = "Shenandoah National Park" if i % 2 else "Woodmont"
        found.append(ra.named_area(((x, y, x + w, y + h), [ring], []), name, f"w{i}", nps=True))
    return found


@pytest.fixture
def workers(monkeypatch):
    monkeypatch.setattr(forked, "available_cores", lambda: 8)
    monkeypatch.setattr(forked, "MIN_PARALLEL_ITEMS", 2)
    monkeypatch.setattr(run, "KINDS_CHUNK", 170)
    return lambda count: monkeypatch.setattr(conflation, "WORKERS", count)


@pytest.mark.parametrize(
    "rule",
    [
        ra.cemetery_ways,
        ra.campus_ways,
        ra.parking_ways,
        ra.roads_inside,
        ra.military_closures,
        ra.secured_closures,
        ra.works_closures,
        ra.golf_closures,
        ra.nps_closures,
        ra.wilderness_closures,
    ],
)
def test_an_area_rule_asked_of_the_ways_near_it_alone_answers_as_of_all(rule, ways, areas) -> None:
    rows = [(way.osm_id, way.tags, way.coordinates) for way in ways]
    by_place = placed.Placed(rows)
    near = placed.near(by_place, areas)
    assert 0 < len(near) < 0.7 * len(rows)
    everywhere = rule(rows, areas)
    assert everywhere, "the fixture must reach the rule"
    assert rule(by_place, areas) == everywhere
    assert rule(by_place, areas[:0]) == rule(rows, areas[:0])


def test_a_way_touching_an_areas_box_is_never_left_out(ways, areas) -> None:
    rows = [(way.osm_id, way.tags, way.coordinates) for way in ways]
    near = {row[0] for row in placed.near(placed.Placed(rows), areas)}
    for osm_id, _tags, points in rows:
        if not len(points):
            assert osm_id not in near
            continue
        xs, ys = [x for x, _y in points], [y for _x, y in points]
        for (west, south, east, north), _outer, _inner in areas:
            if min(xs) <= east and max(xs) >= west and min(ys) <= north and max(ys) >= south:
                assert osm_id in near


@pytest.mark.parametrize("count", [2, 3, 7])
@pytest.mark.parametrize("test", [sidewalks.beside, sidewalks.roadless])
def test_sidewalks_beside_roads_are_the_same_on_forked_workers(test, count, ways, workers) -> None:
    rng = random.Random(8)
    roads = [(w.osm_id, w.coordinates) for w in ways if w.osm_id % 3]
    asked = [(w.osm_id, w.coordinates) for w in ways if not w.osm_id % 3]
    for way_id, points in roads[::4]:  # some beside a road
        off = rng.uniform(0.00002, 0.002)
        asked.append((-way_id, [(x + off, y + off) for x, y in points]))
    serial = test(asked, roads)
    assert 0 < len(serial) < len(asked)
    assert placed.beside_roads(test, asked, roads) == serial
    workers(count)
    assert placed.beside_roads(test, asked, roads) == serial
    assert placed.beside_roads(test, asked, []) == test(asked, [])
    assert placed.beside_roads(test, [], roads) == set()


@pytest.mark.parametrize("count", [1, 2, 3])
def test_each_ways_facility_facts_are_the_same_on_forked_workers(count, ways, workers) -> None:
    corrected = {way.osm_id: {**way.tags, "cycleway": Text("track")} for way in ways[::9]}
    beside = {way.osm_id for way in ways[::5]}
    workers(count)
    found = list(run.facility_kinds(ways, corrected, beside))
    assert len(set(found)) > 6
    for way, (own, shown, space, closed, off_road) in zip(ways, found, strict=True):
        tags, by_road = corrected.get(way.osm_id, way.tags), way.osm_id in beside
        expected = facility.shown_facility(tags, beside_separate_road=by_road)
        assert own == facility.facility(tags, beside_separate_road=by_road).value
        assert shown == (None if expected is None else expected.value)
        assert space == bike_space.bike_space(tags)
        assert closed == facility.car_free_when(way.tags)
        assert off_road == (facility.facility(way.tags) is facility.Facility.PATH)
    assert list(run.facility_kinds([], {}, set())) == []


def test_a_worker_that_dies_fails_the_step(monkeypatch, ways, workers) -> None:
    parent = os.getpid()

    def dies(*_args, **_options):
        assert os.getpid() != parent
        os.kill(os.getpid(), signal.SIGKILL)

    workers(2)
    monkeypatch.setattr(facility, "shown_facility", dies)
    with pytest.raises(BrokenProcessPool):
        list(run.facility_kinds(ways, {}, set()))
    both = [(w.osm_id, w.coordinates) for w in ways]
    with pytest.raises(BrokenProcessPool):
        placed.beside_roads(dies, both, both)


@pytest.mark.parametrize(
    ("error", "fails"),
    [(BrokenProcessPool("killed"), True), (RebuildTimedOut("late"), True), (KeyError("x"), False)],
)
def test_only_a_lost_worker_or_the_budget_stops_the_build_at_the_traffic_estimates(
    monkeypatch, tmp_path, error, fails
) -> None:
    def make(*_args):
        raise error

    monkeypatch.setattr(run.traffic_estimates, "make", make)
    reference = SimpleNamespace(urban_way_ids=set(), setting_by_way={})
    context = SimpleNamespace(ways=[], stress_by_way={}, state_by_way={}, reference_dir=tmp_path)
    if fails:
        with pytest.raises(type(error)):
            run.estimated_volumes(context, reference)
    else:
        assert run.estimated_volumes(context, reference) == {}
