"""The plan-speed hill climb of 2026-12-17: each kept change gives the answers it replaces.

The climb (reports/routing-speed-hill-climb-2026-12-17 in the project files) kept a change only
where every answer of a fixed battery of real plans stayed byte-identical; these tests hold each
change to the code it replaced on small worlds of their own.
"""

from __future__ import annotations

import dataclasses

from test_junctions import (
    approach_around,
    approach_node,
    approach_raw,
    crossroads,
    raw,
)

from core import junctions

# --- 1. A junction's node is read once a plan from the same answers ------------------------


def _stable_locate(answers_by_radius):
    """A `/locate` whose answers are the same objects each time they are asked, as the plan's
    `located` gives them (`refine.locator`), with the number of places asked."""
    asked = []

    def locate(payload: dict) -> list[dict]:
        asked.extend(payload["locations"])
        return [answers_by_radius[p["radius"]] for p in payload["locations"]]

    return locate, asked


def test_a_node_read_again_from_the_same_answers_is_the_node_read_before(monkeypatch) -> None:
    locate, _asked = _stable_locate(
        {junctions.LOCATE_RADIUS_M: approach_node(), junctions.APPROACH_RADIUS_M: approach_around()}
    )
    reads = []
    real = junctions.node_from_locate

    def counted(*args, **kwargs):
        reads.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(junctions, "node_from_locate", counted)
    memo: dict = {}
    first = junctions.nodes_at([approach_raw()], locate, memo=memo)
    read_once = len(reads)
    # The same junction on a detour of the route: further along it (`m`), the same arms.
    again = junctions.nodes_at([approach_raw(m=950.0)], locate, memo=memo)
    assert len(reads) == read_once, "read from the memo"
    assert again[0] is first[0]
    # And what is read is what is read without a memo.
    alone = junctions.nodes_at([approach_raw()], locate)
    assert alone == first
    assert junctions.control_of(first[0]) is junctions.Control.SIGNAL


def test_a_junction_left_another_way_is_read_again() -> None:
    locate, _ = _stable_locate(
        {junctions.LOCATE_RADIUS_M: crossroads(), junctions.APPROACH_RADIUS_M: crossroads()}
    )
    memo: dict = {}
    straight = junctions.nodes_at([raw()], locate, memo=memo)
    # Left onto way 20 north (edge 5): the way out differs, so the node is read again.
    left = junctions.nodes_at([raw(out_edge_id=5, out_way=20, out_heading=0.0)], locate, memo=memo)
    assert straight[0].out_arm.way_id == 10
    assert left[0].out_arm.way_id == 20
    assert left == junctions.nodes_at([raw(out_edge_id=5, out_way=20, out_heading=0.0)], locate)


def test_answers_asked_afresh_are_read_afresh() -> None:
    """New answer objects (no `located`) never match a kept node, even equal ones."""
    reads = []

    def locate(payload: dict) -> list[dict]:
        reads.append(1)
        return [crossroads(**{"in": {"stop": True}}) for _ in payload["locations"]]

    memo: dict = {}
    first = junctions.nodes_at([raw()], locate, memo=memo)
    nodes_kept = [k for k in memo if k[0] == "node"]
    second = junctions.nodes_at([raw()], locate, memo=memo)
    assert first == second
    assert len([k for k in memo if k[0] == "node"]) == 2 * len(nodes_kept)
    # Each kept node holds the answers it was read from, so their identities stay theirs.
    for key, value in memo.items():
        if key[0] == "node":
            assert id(value[0]) in key
        if key[0] == "merged":
            assert tuple(map(id, value[0])) == key[1:]


def test_the_node_reads_only_its_listed_fields_of_the_junction() -> None:
    """`_node_kept` keys a node on `NODE_RAW_FIELDS` alone: `node_from_locate` must read no
    other field of the junction, on any answer (with and without the approaches walked)."""
    read: set[str] = set()

    class Watched:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            read.add(name)
            return getattr(self._inner, name)

    cases = [
        (crossroads(), raw(), None),
        (approach_node(), approach_raw(), approach_around()),
        (
            approach_node(),
            approach_raw(back_edge_ids=(30,)),
            approach_around(flag=None, back=True, back_flag="signal"),
        ),
        (crossroads(), raw(out_edge_id=None, out_way=20, out_heading=0.0), None),
        (crossroads(), raw(in_edge_id=None), None),
    ]
    for answer, junction, around in cases:
        junctions.node_from_locate(answer, Watched(junction), around)
        junctions.node_from_locate(answer, Watched(junction), around, approaches=False)
    assert read <= set(junctions.NODE_RAW_FIELDS)
    fields = {f.name for f in dataclasses.fields(raw())}
    assert set(junctions.NODE_RAW_FIELDS) <= fields
