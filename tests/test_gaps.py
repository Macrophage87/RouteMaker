"""Gaps near a spot through the API (the advocacy toolkit, 2026-12-04): the junction raters'
calm crossings join islands, and each gap carries the homes and jobs near it."""

from __future__ import annotations

import json

import pytest
from django.contrib.gis.geos import Point

from core import gaps, offline_network, segment_info
from pipeline.offline_network import OfflineWay

db = pytest.mark.django_db(transaction=True)


def _ways():
    """Two calm streets meeting at node 10, where Pike crosses."""
    step = 0.001
    return [
        OfflineWay(
            1, tuple(range(0, 11)), tuple((0.0, n * step) for n in range(0, 11)), 2, 0, 0, None
        ),
        OfflineWay(
            2, tuple(range(10, 31)), tuple((0.0, n * step) for n in range(10, 31)), 2, 0, 0, None
        ),
        OfflineWay(
            3, (100, 10, 101), ((-0.001, 0.01), (0.0, 0.01), (0.001, 0.01)), 8, 0, 0, "Pike"
        ),
    ]


@pytest.fixture
def network(monkeypatch):
    asked = {}

    def corridor_ways(line, width_m):
        asked["width_m"] = width_m
        return _ways()

    monkeypatch.setattr(offline_network, "corridor_ways", corridor_ways)
    monkeypatch.setattr(
        segment_info, "nearest_row", lambda lat, lon: {"setting_homes": 900, "setting_jobs": 40}
    )
    return asked


def _post(client, **body):
    return client.post(
        "/api/gaps",
        json.dumps({"point": [0.0, 0.01], **body}),
        content_type="application/json",
        HTTP_X_FORWARDED_FOR="198.51.100.90",
    )


@db
def test_a_crossing_gap_with_homes_and_jobs_near_it(client, network) -> None:
    got = _post(client, radius_mi=1)
    assert got.status_code == 200, got.content
    (gap,) = got.json()["gaps"]
    assert gap["kind"] == "crossing" and gap["names"] == ["Pike"]
    assert gap["homes"] == 900 and gap["jobs"] == 40
    assert gap["words"].startswith("A calm crossing at Pike (LTS 4, no crossing rating)")
    assert gap["junctions"] == [None]
    assert network["width_m"] == pytest.approx(1609.344)


@db
def test_a_crossing_the_raters_found_calm_is_no_gap(client, network) -> None:
    from core.models import JunctionRater

    JunctionRater.objects.create(junction="j10", node=10, location=Point(0, 0.01), cross_stress=2)
    assert _post(client).json()["gaps"] == []


@db
def test_too_far_and_unbuilt_are_refused(client, monkeypatch) -> None:
    assert _post(client, radius_mi=gaps.MAX_RADIUS_MI + 1).status_code in (400, 422)

    def unbuilt(line, width_m):
        raise offline_network.NotBuilt

    monkeypatch.setattr(offline_network, "corridor_ways", unbuilt)
    assert _post(client).status_code == 503


@db
def test_a_crossing_rated_hard_says_its_control_and_waits(client, network) -> None:
    from core.models import JunctionRater

    JunctionRater.objects.create(
        junction="j10",
        node=10,
        location=Point(0, 0.01),
        control="stop",
        cross_stress=4,
        cross_delay_s=41.4,
        left_stress=4.5,
    )
    (gap,) = _post(client).json()["gaps"]
    (junction,) = gap["junctions"]
    assert junction == {
        "control": "stop",
        "cross": {"level": 4, "wait_s": 41},
        "left": {"level": 4.5, "wait_s": None},
    }
    assert "rated LTS 4 to cross today" in gap["words"]
