"""The closed sites' build step (scripts/build_restricted_sites.py): shading, labels, gates."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("osmium")
pytest.importorskip("shapely")

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_restricted_sites.py"

spec = importlib.util.spec_from_file_location("build_restricted_sites", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["build_restricted_sites"] = mod
spec.loader.exec_module(mod)
ra = mod.ra
from routemaker import restricted_sites as mod_rs  # noqa: E402

W, S, E, N = -76.85, 39.0, -76.84, 39.01
SQUARE = [(W, S), (E, S), (E, N), (W, N), (W, S)]


def area(ring, osm, name):
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return ra.named_area(((min(xs), min(ys), max(xs), max(ys)), [ring], []), name, osm)


def areas(**extra):
    out = {kind: [] for kind in ra.KINDS}
    out[ra.SECURED] = [area(SQUARE, "w1", "Test Space Center")]
    for kind, found in extra.items():
        out[kind] = found
    return out


GATE = (-76.845, 38.999)
WAYS = [
    # The public road along the fence, with the gate's node on it.
    (
        10,
        {"highway": "secondary", "name": "Outer Rd"},
        [(-76.86, 38.999), (-76.848, 38.999), GATE, (-76.83, 38.999)],
    ),
    # The campus road the rule closes, from the gate in.
    (11, {"highway": "tertiary", "name": "Inner Rd"}, [GATE, (-76.845, 39.003), (-76.845, 39.008)]),
    # A numbered road through the campus: open.
    (12, {"highway": "primary", "ref": "MD 999"}, [(-76.849, 39.005), (-76.841, 39.005)]),
    # A campus footway meeting the public road: no gate while a road gate exists.
    (13, {"highway": "footway"}, [(-76.848, 38.999), (-76.848, 39.004), (-76.848, 39.008)]),
]


@pytest.fixture(autouse=True)
def no_hand_drawn_areas(tmp_path, monkeypatch):
    """The repo's own hand-drawn areas (`fixtures/restricted-sites/`, the Patuxent closed area)
    stay out of these synthetic sites; `drawn_features` has its own tests below."""
    monkeypatch.setattr(mod, "DRAWN", tmp_path / "no-drawn-areas")


def by(found, key):
    return [f for f in found["features"] if key in f["properties"]]


def test_a_site_is_shaded_labelled_and_gated():
    found = mod.collection(areas(), WAYS)
    (site,) = [f for f in by(found, "kind")]
    assert site["properties"] == {"site": "w1", "kind": "secured", "name": "Test Space Center"}
    assert site["geometry"]["type"] == "Polygon"
    (label,) = [f for f in by(found, "name") if "kind" not in f["properties"]]
    lon, lat = label["geometry"]["coordinates"]
    assert W < lon < E and S < lat < N
    assert [g["geometry"]["coordinates"] for g in by(found, "gate")] == [list(GATE)]
    (open_ways,) = by(found, "open")
    assert open_ways["properties"] == {"open": "w1"}
    assert open_ways["geometry"]["coordinates"][0][0] == [-76.849, 39.005]


def test_a_site_with_only_closed_paths_takes_their_gates():
    ways = [w for w in WAYS if w[0] != 11]
    gates = [g["geometry"]["coordinates"] for g in by(mod.collection(areas(), ways), "gate")]
    assert gates == [[-76.848, 38.999]]


def test_small_sites_and_the_pentagon_reservation_are_left_out():
    tiny = area([(W, S), (W + 0.0002, S), (W + 0.0002, S + 0.0002), (W, S)], "w2", "Armory")
    pentagon = area(SQUARE, "w916068128", "The Pentagon")
    sites = mod.sites_of(areas(military=[tiny, pentagon]))
    assert [mod.site_id(a) for _k, a in sites] == ["w1"]


def test_a_small_named_site_is_labelled_small_and_an_unnamed_one_not_at_all():
    small = [(W, S), (W + 0.003, S), (W + 0.003, S + 0.003), (W, S + 0.003), (W, S)]
    found = mod.collection(areas(secured=[area(small, "w3", "Small Lab")]), [])
    assert [f["properties"]["site"] for f in by(found, "kind")] == ["w3"]
    (label,) = [f for f in by(found, "name") if "kind" not in f["properties"]]
    assert label["properties"] == {"site": "w3", "name": "Small Lab", "small": True}
    found = mod.collection(areas(secured=[area(small, "w4", "")]), [])
    assert by(found, "name") == []


def test_each_piece_of_a_site_is_labelled_where_it_is():
    from shapely.geometry import MultiPolygon, box

    big, exclave = box(W, S, E, N), box(-76.80, 39.00, -76.798, 39.002)
    labels = mod.label_features("r1", "Test Base", MultiPolygon([big, exclave]))
    assert [f["properties"] for f in labels] == [
        {"site": "r1", "name": "Test Base"},
        {"site": "r1", "name": "Test Base", "small": True},
    ]
    lon, lat = labels[1]["geometry"]["coordinates"]
    assert -76.80 < lon < -76.798 and 39.00 < lat < 39.002


def test_area_in_square_metres():
    assert mod.ring_m2(SQUARE) == pytest.approx(0.01 * 0.01 * 111_320**2 * 0.7771, rel=0.01)


def test_only_ways_near_a_site_are_read():
    cells = mod.site_cells([(W, S, E, N)])
    assert mod.near_sites([(-76.845, 39.005)], cells)
    assert not mod.near_sites([(-77.5, 38.5)], cells)


def test_hand_drawn_closed_areas_are_shaded_and_labelled(tmp_path):
    ring = [[W, S], [E, S], [E, N], [W, S]]
    (tmp_path / "x.geojson").write_text(
        '{"type":"FeatureCollection","features":[{"type":"Feature","properties":'
        '{"site":"x-closed","name":"Refuge closed area","source":"https://example.org"},'
        '"geometry":{"type":"Polygon","coordinates":[' + str(ring) + "]}}]}"
    )
    found = mod.drawn_features(tmp_path)
    assert found[0]["properties"] == {
        "site": "x-closed",
        "kind": "closed",
        "name": "Refuge closed area",
    }
    assert found[1]["properties"] == {"site": "x-closed", "name": "Refuge closed area"}
    assert mod.drawn_features(tmp_path / "none") == []


def test_a_drawn_area_without_an_id_fails_the_build(tmp_path):
    (tmp_path / "x.geojson").write_text(
        '{"type":"FeatureCollection","features":[{"type":"Feature","properties":{},'
        '"geometry":{"type":"Polygon","coordinates":[[[0,0],[1,0],[1,1],[0,0]]]}}]}'
    )
    with pytest.raises(ValueError):
        mod.drawn_features(tmp_path)


def test_a_cemetery_drive_or_an_untagged_footway_is_no_way_in():
    # The campus road meets only a cemetery's drive and an untagged footway: no gate.
    cemetery = area(
        [(-76.86, 38.99), (-76.83, 38.99), (-76.83, 38.9995), (-76.86, 38.9995), (-76.86, 38.99)],
        "w9",
        "A Cemetery",
    )
    ways = [
        (20, {"highway": "service"}, [(-76.86, 38.995), GATE, (-76.83, 38.995)]),
        (21, {"highway": "footway"}, [GATE, (-76.845, 38.99)]),
        WAYS[1],
    ]
    found = mod.collection(areas(cemetery=[cemetery]), ways)
    assert by(found, "gate") == []
    # The same drive outside any cemetery is a way in.
    assert len(by(mod.collection(areas(), ways), "gate")) == 1


def test_a_small_unshaded_sites_gate_is_not_its_neighbours():
    # An armory yard under the shading floor, beside the campus, with its own gate.
    yard = [
        (E + 0.0002, S),
        (E + 0.0006, S),
        (E + 0.0006, S + 0.0004),
        (E + 0.0002, S + 0.0004),
        (E + 0.0002, S),
    ]
    ways = [
        (30, {"highway": "secondary"}, [(E + 0.0004, S - 0.001), (E + 0.0004, S - 0.0001)]),
        (
            31,
            {"highway": "service"},
            [(E + 0.0004, S - 0.0001), (E + 0.0004, S + 0.0002), (E + 0.0004, S + 0.0003)],
        ),
    ]
    found = mod.collection(areas(military=[area(yard, "w8", "Armory")]), ways)
    assert by(found, "gate") == []


def test_a_site_mapped_twice_is_shaded_and_gated_once():
    # An old base name mapped inside the joint base: one site, its gate the joint base's.
    inner = [
        (W + 0.001, S),
        (E - 0.001, S),
        (E - 0.001, N - 0.001),
        (W + 0.001, N - 0.001),
        (W + 0.001, S),
    ]
    found = mod.collection(areas(military=[area(inner, "w5", "Old Air Force Base")]), WAYS)
    assert [f["properties"]["site"] for f in by(found, "kind")] == ["w1"]
    assert [f["properties"]["gate"] for f in by(found, "gate")] == ["w1"]


def test_a_public_event_venue_is_not_a_closed_site():
    venue = area(SQUARE, "w298594982", "D.C. Armory")
    assert mod.sites_of({kind: [] for kind in ra.KINDS} | {ra.MILITARY: [venue]}) == []


def test_a_gated_community_is_shaded_in_its_own_kind_with_its_gate() -> None:
    # A county road (1-2-3), the entrance through a closed gate (node 10), and a loop behind
    # it (4-5-6-4), about 300 m across: the loop is shaded as kind "gated", gated at node 10.
    pos = {
        1: (-81.800, 26.300),
        2: (-81.797, 26.300),
        3: (-81.794, 26.300),
        10: (-81.797, 26.3005),
        4: (-81.797, 26.301),
        5: (-81.794, 26.303),
        6: (-81.800, 26.303),
    }

    def way(osm_id, highway, nodes):
        return (osm_id, {"highway": highway}, nodes, [pos[n] for n in nodes])

    ways = [
        way(100, "tertiary", [1, 2, 3]),
        way(101, "residential", [2, 10, 4]),
        way(102, "residential", [4, 5, 6, 4]),
    ]
    features = mod.gated_features(ways, {10: pos[10]})
    shaded = [f for f in features if "kind" in f["properties"]]
    assert [f["properties"] for f in shaded] == [{"site": "g102", "kind": "gated"}]
    gates = [f for f in features if "gate" in f["properties"]]
    assert [(f["properties"]["gate"], f["geometry"]["coordinates"]) for f in gates] == [
        ("g102", [-81.797, 26.3005])
    ]
    # The router reads it as any closed site: a point inside goes to the gate.
    sites = mod_rs.parse({"type": "FeatureCollection", "features": features})
    assert sites[0].gates == ((-81.797, 26.3005),)
    # No gate, no community.
    assert mod.gated_features(ways, {}) == []


def test_a_gate_where_the_community_meets_a_through_road_is_its_gate() -> None:
    pos = {
        1: (-81.800, 26.300),
        10: (-81.797, 26.300),
        3: (-81.794, 26.300),
        4: (-81.797, 26.301),
        5: (-81.794, 26.303),
        6: (-81.800, 26.303),
    }

    def way(osm_id, highway, nodes, coords=True):
        return (osm_id, {"highway": highway}, nodes, [pos[n] for n in nodes] if coords else [])

    ways = [
        way(100, "tertiary", [1, 10, 3], coords=False),  # as read_streets keeps a through road
        way(102, "residential", [10, 4, 5, 6, 4]),
    ]
    features = mod.gated_features(ways, {10: pos[10]})
    assert [f["properties"] for f in features if "gate" in f["properties"]] == [{"gate": "g102"}]


def _community():
    pos = {
        1: (-81.800, 26.300),
        2: (-81.797, 26.300),
        3: (-81.794, 26.300),
        10: (-81.797, 26.3005),
        4: (-81.797, 26.301),
        5: (-81.794, 26.303),
        6: (-81.800, 26.303),
    }

    def way(osm_id, highway, nodes):
        return (osm_id, {"highway": highway}, nodes, [pos[n] for n in nodes])

    ways = [
        way(100, "tertiary", [1, 2, 3]),
        way(101, "residential", [2, 10, 4]),
        way(102, "residential", [4, 5, 6, 4]),
    ]
    return ways, {10: pos[10]}


def test_a_gated_area_holding_a_public_place_is_not_gated() -> None:
    ways, gates = _community()
    # A rack on the loop's street: the area, its gate and its shading all go.
    assert mod.gated_features(ways, gates, [(-81.7985, 26.302)]) == []
    # A shop far from it leaves the area as it was.
    far = mod.gated_features(ways, gates, [(-81.700, 26.300)])
    assert far == mod.gated_features(ways, gates)
    assert [f["properties"]["site"] for f in far if "kind" in f["properties"]] == ["g102"]


def test_the_public_places_are_the_places_files_points(tmp_path) -> None:
    for name in mod.PUBLIC_PLACE_FILES:
        (tmp_path / name).write_text(
            '{"source":"x","points":[{"id":"n1","x":-81.5,"y":26.25}]}\n', encoding="utf-8"
        )
    assert mod.public_places(tmp_path) == [(-81.5, 26.25)] * len(mod.PUBLIC_PLACE_FILES)
    (tmp_path / "food.json").unlink()
    with pytest.raises(FileNotFoundError):
        mod.public_places(tmp_path)


def test_only_the_community_holding_a_place_is_dropped() -> None:
    # Two loops off one county road, each behind its own gate; a rack on the second's street.
    pos = {
        1: (-81.800, 26.300),
        2: (-81.797, 26.300),
        3: (-81.794, 26.300),
        10: (-81.797, 26.3005),
        4: (-81.797, 26.301),
        5: (-81.794, 26.303),
        6: (-81.800, 26.303),
        11: (-81.787, 26.3005),
        12: (-81.787, 26.301),
        13: (-81.784, 26.303),
        14: (-81.790, 26.303),
        15: (-81.790, 26.300),
        16: (-81.784, 26.300),
    }

    def way(osm_id, highway, nodes):
        return (osm_id, {"highway": highway}, nodes, [pos[n] for n in nodes])

    ways = [
        way(100, "tertiary", [1, 2, 3]),
        way(101, "residential", [2, 10, 4]),
        way(102, "residential", [4, 5, 6, 4]),
        way(200, "tertiary", [15, 11, 16]),
        way(201, "residential", [11, 12]),
        way(202, "residential", [12, 13, 14, 12]),
    ]
    gates = {10: pos[10], 11: pos[11]}
    rack = [(-81.7985, 26.302)]  # on the first loop's street
    features = mod.gated_features(ways, gates, rack)
    assert [f["properties"]["site"] for f in features if "kind" in f["properties"]] == ["g201"]
    assert [f["properties"]["gate"] for f in features if "gate" in f["properties"]] == ["g201"]
    # Without the rack both stay.
    both = mod.gated_features(ways, gates)
    assert sorted(f["properties"]["site"] for f in both if "kind" in f["properties"]) == [
        "g102",
        "g201",
    ]
