"""Every key the road panel's and the route chart's builders return reaches the browser: the API
drops, without a word, one its response schema does not declare."""

from __future__ import annotations

import pytest
from test_segment_info_api import (  # noqa: F401 - a fixture
    SPOT,
    east,
    edge,
    fresh_client,
    insert,
    north,
    router,
)

from core import api, routing, segment_info
from routemaker import calm, intersections, sidewalks

db = pytest.mark.django_db


def dropped(built, sent, at: str = "") -> list[str]:
    """The keys of `built`, at any depth, that `sent` has not."""
    if isinstance(built, dict):
        found = [f"{at}{key}" for key in built if key not in sent]
        for key in built.keys() & sent.keys():
            found += dropped(built[key], sent[key], f"{at}{key}.")
        return found
    if isinstance(built, (list, tuple)):
        pairs = zip(built, sent, strict=True)
        return [key for one, other in pairs for key in dropped(one, other, at)]
    return []


@db
@pytest.mark.parametrize(
    "columns",
    [
        {"volume_aadt": 18_400, "road_speed_mph": 30},
        {"stress_tier": 1, "stress_rule": "trail-class way", "is_trail_class": True},
        {"stress_tier": 1, "is_trail_class": True, "mtb_only": True},
        {"stress_tier": 4, "stress_rule": sidewalks.LAST_RESORT_RULE},
        None,
    ],
    ids=["road", "path", "mountain-bike trail", "last-resort sidewalk", "nothing there"],
)
def test_every_key_of_the_road_panels_answer_is_declared(
    client,
    segment_schemas,
    router,  # noqa: F811
    monkeypatch,
    columns,
) -> None:
    live, _ = segment_schemas
    if columns is not None:
        insert(live, 101, [north(SPOT, 5), east(north(SPOT, 5), 60)], **columns)
        router.answers = {"bicycle": [edge(101, "Main Street")]}
    real = segment_info.segment_info
    built: list[dict] = []

    def kept(*args):
        built.append(real(*args))
        return built[-1]

    monkeypatch.setattr(segment_info, "segment_info", kept)
    asked = {"lat": SPOT[1], "lon": SPOT[0]}
    answer = client.get("/api/segment-info", asked, **fresh_client())
    assert answer.status_code == 200, answer.content
    assert built[0]["found"] is (columns is not None)
    assert dropped(built[0], answer.json()) == []
    if columns and columns.get("stress_rule") == sidewalks.LAST_RESORT_RULE:
        assert answer.json()["last_resort"] is True


def test_every_key_of_the_route_charts_answer_is_declared() -> None:
    heights = [10.0] * 6 + [10.0 + 1.8 * i for i in range(14)] + [33.4] * 6
    total = (len(heights) - 1) * routing.ELEVATION_INTERVAL_M
    legs = [{"summary": {"length": total / 1000.0}, "elevation": heights}]
    spans = [{"from_m": 0, "to_m": total, "tier": 2}]
    signal = intersections.Control.SIGNAL
    major = intersections.Major(
        450.0, -77.0, 38.9, frozenset({"14th street"}), ("14th Street",), "orange", signal, 4, 3
    )
    stretches = [
        (300.0, 6.7, None),
        (100.0, None, routing.STRETCH_AVOID),
        (100.0, None, routing.STRETCH_UNTRACED),
        (total - 500.0, None, routing.STRETCH_OUTSIDE_DC),
    ]
    mass = routing.route_profile(legs, spans, stretches, [major])
    ride = routing.route_profile(legs, spans, calm_pricing=calm.Pricing(use_roads=0.1), events=[])
    assert mass["climbs"] and mass["crossings"] and mass["outside_dc"] and ride["calm"]["ratio"]
    for built in (mass, ride):
        assert dropped(built, api.ProfileOut(**built).model_dump()) == []
