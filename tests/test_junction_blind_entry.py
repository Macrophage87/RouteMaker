"""`blind_entry`: a side path beside the road crossing a side street (Furth et al. 2026, Table 5;
routemaker.junction_items, core.junction_export.blind_entries)."""

from __future__ import annotations

import gzip
import json

import pytest
from django.db import connection

from core import junction_export as je
from routemaker import junction_items as ji
from tests.test_junction_export import LAT, LON, _offline, _segment, at

db = pytest.mark.django_db(transaction=True)

# Main Rd, two lanes (3.35 m half width), west to east through node 2; Elm St runs south from it
# through node 30, where a footway crossing beside Main Rd crosses it.
MAIN = 1
ELM = 2
PATH = 50


def way(wid, nodes, places, rideable=True, **tags):
    return ji.Way(wid, nodes, [at(*p) for p in places], tags, rideable)


def junction(back_m=5.0, elm_nodes=(2, 30, 4), path_ends=False, **elm_tags):
    """Main Rd, Elm St and a footway `back_m` south of Main Rd's centerline crossing Elm St."""
    elm_places = {2: (0, 0), 30: (0, -back_m), 4: (0, -100)}
    path = [(31, (-6, -back_m)), (30, (0, -back_m))]
    if not path_ends:
        path.append((32, (6, -back_m)))
    return [
        way(MAIN, [1, 2, 3], [(-100, 0), (0, 0), (100, 0)], highway="primary", name="Main Rd"),
        way(ELM, list(elm_nodes), [elm_places[n] for n in elm_nodes], highway="residential",
            name="Elm St", **elm_tags),
        way(PATH, [n for n, _ in path], [p for _, p in path], highway="footway",
            footway="crossing"),
        way(51, [41, 31], [(-60, -back_m), (-6, -back_m)], highway="footway", footway="sidewalk"),
    ]  # fmt: skip


def flagged(ways, tags=None, banned=()):
    tags = tags or {}
    found = ji.junction_nodes(ways)
    (item,) = [i for g in ji.group(found, tags) if (i := ji.item_of(g, found, tags,
               banned_turns=banned))["id"] == "j2"]  # fmt: skip
    return item["blind_entry"]


def test_a_path_right_beside_the_road_crossing_a_side_street_is_flagged():
    assert flagged(junction()) == [{"path_way": PATH, "crosses": "Elm St", "beside": "Main Rd"}]
    # One-way away from the main road: cars turn into it.
    assert flagged(junction(oneway="yes"))


def test_a_path_set_back_10_m_is_not():
    assert flagged(junction(back_m=13.4)) == []


def test_a_side_street_one_way_toward_the_main_road_is_not():
    assert flagged(junction(elm_nodes=(4, 30, 2), oneway="yes")) == []


def test_a_path_ending_at_the_side_street_is_not():
    assert flagged(junction(path_ends=True)) == []


def test_a_signalled_or_raised_crossing_is_not():
    signal = {30: {"highway": "crossing", "crossing": "traffic_signals"}}
    assert flagged(junction(), signal) == []
    assert flagged(junction(), {30: {"highway": "crossing", "traffic_calming": "table"}}) == []


def test_a_banned_turn_into_the_side_street_is_not():
    assert flagged(junction(), banned={(MAIN, ELM)}) == []


def test_parking_widens_the_road():
    ways = junction(back_m=7.5)
    assert flagged(ways) == []
    ways[0].tags["parking:both"] = "parallel"
    assert flagged(ways)


@db
def test_a_runs_flagged_junctions_are_listed(segment_schemas, tmp_path):
    schema, _ = segment_schemas
    for w in junction():
        _offline(schema, w.id, list(w.nodes), [_back(p) for p in w.coords], w.tags.get("name"))
        _segment(schema, w.id, [_back(p) for p in w.coords], 2)
    je.temp_tables()
    with connection.cursor() as cursor:
        for w in junction():
            cursor.execute("INSERT INTO je_way VALUES (%s, %s)", [w.id, json.dumps(w.tags)])
    items = tmp_path / "items.jsonl.gz"
    with gzip.open(items, "wt") as out:
        out.write(json.dumps({"id": "j2", "lon": LON, "lat": LAT}) + "\n")
    counts = je.blind_entries(items, tmp_path / "blind.tsv", say=lambda _: None)
    assert (counts["junctions"], counts["found"], counts["flagged"]) == (1, 1, 1)
    assert (tmp_path / "blind.tsv").read_text() == f"junction\tpaths\nj2\t{PATH}\n"
    with connection.cursor() as cursor:
        cursor.execute("INSERT INTO je_turn VALUES (%s, %s)", [MAIN, ELM])
    je.blind_entries(items, tmp_path / "blind.tsv", say=lambda _: None)
    assert (tmp_path / "blind.tsv").read_text() == "junction\tpaths\n"


def _back(place):
    """`at`'s metres from a place."""
    return ((place[0] - LON) * 86_500, (place[1] - LAT) * 110_540)
