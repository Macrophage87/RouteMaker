"""The rating model's estimates for junctions no rater has rated (docs/stress/rating-model.md)."""

from __future__ import annotations

import io
import json

import pytest
from django.contrib.gis.geos import Point
from django.core.management import CommandError, call_command

pytestmark = pytest.mark.django_db

SIGNAL = {"traffic_signals": True}


def rated(id_: str, cross=3.0, left=3.5, doubt=0.0, by="model") -> dict:
    return {"id": id_, "rated_by": by, "cross": cross, "cross_too_calm": doubt, "left": left}


def files(tmp_path, rows: list[dict]) -> list[str]:
    out = [tmp_path / n for n in ("model.jsonl", "items.jsonl", "nodes.tsv")]
    out[0].write_text("".join(json.dumps(r) + "\n" for r in rows))
    items = [{"id": r["id"], "control": SIGNAL, "legs": []} for r in rows]
    out[1].write_text("".join(json.dumps(i) + "\n" for i in items))
    # Each junction at two nodes: 1 and 101, 2 and 102...
    nodes = [f"{r['id']}\t{int(r['id'][1:]) + k}\t-77.0\t38.9" for r in rows for k in (0, 100)]
    out[2].write_text("junction\tnode\tlon\tlat\n" + "\n".join(nodes) + "\n")
    return [str(p) for p in out]


def load(tmp_path, rows: list[dict], *more) -> str:
    out = io.StringIO()
    call_command("load_model_junctions", *files(tmp_path, rows), *more, stdout=out)
    return out.getvalue()


def levels() -> dict:
    from core.models import JunctionRater

    found = JunctionRater.objects.order_by("node")
    return {r.node: (r.cross_stress, r.left_stress, r.by_model) for r in found}


def test_it_is_dry_unless_confirmed(tmp_path) -> None:
    assert "1 junctions at 2 nodes" in load(tmp_path, [rated("j1")])
    assert levels() == {}


def test_a_raters_junction_is_never_touched(tmp_path) -> None:
    from core.models import JunctionRater

    JunctionRater.objects.create(
        junction="j7", node=101, location=Point(-77.0, 38.9, srid=4326), cross_stress=4.5
    )
    said = load(tmp_path, [rated("j1"), rated("j2")], "--confirm")
    assert "1 junctions left alone" in said
    assert levels() == {
        2: (3.0, 3.5, True), 101: (4.5, None, False), 102: (3.0, 3.5, True)
    }  # fmt: skip


def test_a_second_load_replaces_only_the_models_rows(tmp_path) -> None:
    from core.models import JunctionRater

    load(tmp_path, [rated("j1"), rated("j2")], "--confirm")
    load(tmp_path, [rated("j2", cross=4.0)], "--confirm")
    assert levels() == {2: (4.0, 3.5, True), 102: (4.0, 3.5, True)}
    row = JunctionRater.objects.get(node=2)
    assert row.control == "signal" and row.cross_delay_s is None and row.along_stress is None


def test_a_doubtful_easy_crossing_is_left_to_the_formula(tmp_path) -> None:
    rows = [
        rated("j1", cross=2.0, doubt=0.1),
        rated("j2", cross=2.0, doubt=0.09),
        rated("j3", cross=3.0, doubt=0.4),
        rated("j4", cross=2.0, left=None, doubt=0.4),
    ]
    assert "2 doubtful easy crossings" in load(tmp_path, rows, "--confirm")
    assert {n: v[0] for n, v in levels().items() if n < 100} == {1: None, 2: 2.0, 3: 3.0}


def test_a_raters_file_or_another_exports_items_are_refused(tmp_path) -> None:
    with pytest.raises(CommandError, match="not rating_model.py"):
        load(tmp_path, [rated("j1", by="opus")], "--confirm")
    paths = files(tmp_path, [rated("j1")])
    (tmp_path / "items.jsonl").write_text("")
    with pytest.raises(CommandError, match="not the same export"):
        call_command("load_model_junctions", *paths, stdout=io.StringIO())
