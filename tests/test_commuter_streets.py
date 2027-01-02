"""The streets commuters would ride, shown first zoomed out (`pipeline.commuter_streets`):
Stephen, 2027-01-02, "it does give a good idea of what should be shown first in crowded" maps."""

from __future__ import annotations

import json

import pytest
from test_bike_network import found, insert

from pipeline import bike_network as bn
from pipeline import commuter_streets as cs


def streets(**lists) -> cs.Streets:
    def of(name):
        return {zoom: frozenset(lists.get(f"{name}_{zoom}", ())) for zoom in (10, 11)}

    return cs.Streets(show=of("show"), leave_out=of("hide"))


def test_the_checked_in_lists_load() -> None:
    loaded = cs.load()
    assert loaded.show[10] and loaded.leave_out[11]


def test_a_way_in_two_lists_is_refused(tmp_path) -> None:
    lists = {"show_from_10": [1], "show_from_11": [], "hide_to_10": [], "hide_to_11": [1]}
    (tmp_path / "x.json").write_text(json.dumps({"version": 1, **lists}))
    with pytest.raises(ValueError, match="way 1 is in two lists"):
        cs.load(tmp_path)


@pytest.mark.django_db(transaction=True)
class TestMarks:
    def run(self, schema, monkeypatch, **lists) -> dict:
        monkeypatch.setattr(cs, "load", lambda: streets(**lists))
        cs.apply(schema)
        bn.mark_strays(schema)
        return found(schema, "stray_zoom")

    def test_a_shown_street_is_a_top_corridor_from_its_zoom(
        self, segment_schemas, monkeypatch
    ) -> None:
        _, staging = segment_schemas
        for way in (1, 2, 3):  # 2,000 m each; one with a name
            name = {"trail_name": "T Street"} if way == 1 else {}
            insert(staging, way, (0, way * 9), (23, way * 9), **name)
        marks = self.run(staging, monkeypatch, show_10=[1], show_11=[2])
        assert found(staging, "bike_popular") == {1: 3, 2: 3, 3: 0}
        assert (marks[1], marks[2]) == (9, 10)  # the last zoom that leaves it out

    def test_a_little_used_line_is_left_out_but_not_a_trail_or_a_corridor(
        self, segment_schemas, monkeypatch
    ) -> None:
        _, staging = segment_schemas
        calm = {"tier": 1, "calm_run_m": 90000, "bike_popular": 1}
        insert(staging, 1, (0, 0), (23, 0), **calm)
        insert(staging, 2, (0, 9), (23, 9), **calm)
        insert(staging, 3, (0, 18), (23, 18), **calm)
        insert(staging, 4, (0, 27), (23, 27), trail_name="T", **calm)
        insert(staging, 5, (0, 36), (23, 36), bike_popular=3)
        marks = self.run(staging, monkeypatch, hide_10=[1], hide_11=[2, 4, 5])
        assert marks == {1: 10, 2: 11, 3: 0, 4: 0, 5: 9}

    def test_a_bit_joined_only_by_a_line_left_out_is_a_stray(
        self, segment_schemas, monkeypatch
    ) -> None:
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (2, 0), bike_popular=3)  # 174 m ...
        insert(staging, 2, (2, 0), (25, 0), tier=1, calm_run_m=90000)  # ... on 2,000 m
        assert self.run(staging, monkeypatch, hide_11=[2]) == {1: 11, 2: 11}
