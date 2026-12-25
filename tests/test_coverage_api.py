"""GET /api/coverage: the area the planner routes in, which the map greys out
the rest of (owner request of 2026-09-27, "grey out all the parts of the map
that don't have support").

The property that matters is that the shape served is the shape the route
endpoint enforces, so each edge is checked against the route validator from
both sides.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from test_ratelimit import in_one_window

from core import ratelimit
from core.api import RouteIn

db = pytest.mark.django_db

PATH = "/api/coverage"


def ring(client) -> list[list[float]]:
    response = client.get(PATH)
    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "Feature"
    assert body["geometry"]["type"] == "Polygon"
    (outer,) = body["geometry"]["coordinates"]
    return outer


def accepted(lon: float, lat: float) -> bool:
    """Whether POST /api/route's body model takes a short route from here."""
    try:
        RouteIn(points=[[lon, lat], [lon, lat]], preset="default")
    except ValidationError:
        return False
    return True


@db
class TestCoverage:
    def test_a_closed_ring_served_signed_out_and_cacheable(self, client) -> None:
        response = client.get(PATH)
        assert response.status_code == 200
        assert "public" in response["Cache-Control"]
        assert "max-age=" in response["Cache-Control"]
        outer = ring(client)
        assert outer[0] == outer[-1]
        assert len(outer) >= 4

    def test_counter_clockwise_as_rfc_7946_asks(self, client) -> None:
        outer = ring(client)
        area2 = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outer, outer[1:], strict=False))
        assert area2 > 0

    def test_its_edges_are_the_route_validators(self, client) -> None:
        """Just inside every edge is routable and just outside is refused."""
        outer = ring(client)
        lons = [p[0] for p in outer]
        lats = [p[1] for p in outer]
        west, east, south, north = min(lons), max(lons), min(lats), max(lats)
        mid_lon, mid_lat = (west + east) / 2, (south + north) / 2
        eps = 1e-4
        for inside, outside in [
            ((west + eps, mid_lat), (west - eps, mid_lat)),
            ((east - eps, mid_lat), (east + eps, mid_lat)),
            ((mid_lon, south + eps), (mid_lon, south - eps)),
            ((mid_lon, north - eps), (mid_lon, north + eps)),
        ]:
            assert accepted(*inside), inside
            assert not accepted(*outside), outside

    def test_only_get(self, client) -> None:
        assert client.post(PATH).status_code == 405

    def test_in_the_openapi_schema(self, client) -> None:
        assert PATH in client.get("/api/openapi.json").json()["paths"]

    def test_limited_per_address_apart_from_routing_and_the_tiles(self, client) -> None:
        limit = ratelimit.COVERAGE
        assert limit.scope not in {ratelimit.ROUTING.scope, ratelimit.TILES.scope}

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"198.51.100.{60 + 100 * n}"}
            statuses = {client.get(PATH, **headers).status_code for _ in range(limit.requests)}
            return statuses, client.get(PATH, **headers)

        statuses, refused = in_one_window(limit.window_s, attempt)
        assert statuses == {200}
        assert refused.status_code == 429
        assert refused["Retry-After"]
        assert refused.json()["error"]


@db
class TestRideTypes:
    """Where the bikeshare and transit ride types make sense (the owner, 2026-12-23)."""

    def test_the_same_for_everyone_and_asks_for_no_place(self, client) -> None:
        said = client.get(PATH).json()["properties"]["ride_types"]
        assert said["bikeshare"] and said["transit"]["rail"] and said["transit"]["walk"]
        elsewhere = client.get(PATH, {"lon": -81.87, "lat": 26.64}).json()["properties"]
        assert elsewhere["ride_types"] == said


@db
class TestMapDate:
    """The live map's date rides on the coverage answer, for Settings' About line (backlog item
    "Data that says how old it is", 2026-11-13)."""

    def test_the_standard_graphs_build_day(self, client) -> None:
        from core.models import ValhallaUpstream

        ValhallaUpstream.objects.create(
            variant="standard", url="u", build_id="20261110T170245Z", previous_build_id=""
        )
        ValhallaUpstream.objects.create(
            variant="weekend", url="u", build_id="20261201T000000Z", previous_build_id=""
        )
        assert client.get(PATH).json()["properties"]["map_data"] == "2026-11-10"

    def test_nothing_before_a_first_build_or_for_an_id_that_is_not_a_date(self, client) -> None:
        from core.models import ValhallaUpstream

        assert "map_data" not in client.get(PATH).json()["properties"]
        row = ValhallaUpstream.objects.create(
            variant="standard", url="u", build_id="", previous_build_id=""
        )
        assert "map_data" not in client.get(PATH).json()["properties"]
        row.build_id = "manual"
        row.save()
        assert "map_data" not in client.get(PATH).json()["properties"]


@db
class TestAtvTrails:
    """Whether the live map is new enough for the ATV trails switch, which says so while it is
    not (try-out of v0.50.0)."""

    def test_the_mountain_bike_graphs_build_says_and_a_swap_soon_shows(self, client) -> None:
        from core.models import ValhallaUpstream

        def answer():
            response = client.get(PATH)
            age = int(response["Cache-Control"].rpartition("=")[2])
            return response.json()["properties"].get("atv_trails"), age

        assert answer() == (None, 3600)
        ValhallaUpstream.objects.create(variant="standard", url="u", build_id="20261223T101817Z")
        assert answer() == (None, 3600)
        row = ValhallaUpstream.objects.create(variant="mtb", url="u", build_id="20261223T101817Z")
        assert answer() == (False, 300)
        row.build_id = "20261228T100000Z"
        row.save()
        assert answer() == (True, 3600)

    def test_unknown_where_the_build_cannot_be_read(self, client, monkeypatch) -> None:
        from core.models import ValhallaUpstream

        def broken(*_args, **_kwargs):
            raise RuntimeError("gone")

        monkeypatch.setattr(ValhallaUpstream.objects, "filter", broken)
        response = client.get(PATH)
        assert response.status_code == 200
        assert "atv_trails" not in response.json()["properties"]
