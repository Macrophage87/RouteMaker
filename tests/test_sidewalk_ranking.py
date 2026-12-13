"""A route's long sidewalk runs are ranked at the time the rider is shown (6 mph,
`routemaker.sidewalks.SIDEWALK_SPEED_KMH`) on every ride type, not only on Fast and Group Ride.

The owner, 2026-12-12: "Why doesn't default count that time, that's the point of making it
slower?". A run of sidewalk longer than a connector (`sidewalks.CONNECTOR_M`) adds its 6 mph
time to the score below the top of the slider and to the charged distance at it; a connector
is never priced. The real `refine.analyse`, with the router and the traces stubbed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import test_refine

from core import presets, refine, routing
from routemaker import sidewalks, trace_junctions

# The test context's flat speed: Valhalla's Hybrid default, 18 km/h (5 m/s).
FLAT_MS = 5.0


def analysed(
    monkeypatch,
    ctx: refine.Context,
    stretches: list[tuple[float, str]],
    router_s: float | None = None,
) -> refine.Analysis:
    """The real `refine.analyse` of a calm (LTS 1) route of (metres, use) stretches on the flat,
    timed by the router at `router_s` (its length at the flat speed where None)."""
    pieces = [SimpleNamespace(metres=m, use=use) for m, use in stretches]
    classes = [routing.PieceClass("1", "none") for _ in stretches]
    monkeypatch.setattr(routing, "_trace", lambda *args: {})
    monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
    monkeypatch.setattr(routing, "classify", lambda *args: classes)
    monkeypatch.setattr(routing, "decode_polyline6", lambda shape: [])
    monkeypatch.setattr(trace_junctions, "junctions_of_trace", lambda *args: [])
    monkeypatch.setattr(trace_junctions, "edge_midpoints", lambda *args: [])
    length = sum(m for m, _use in stretches)
    seconds = length / FLAT_MS if router_s is None else router_s
    trip = {
        "legs": [{"shape": "x", "summary": {"length": length / 1000.0}, "elevation": [100.0] * 4}],
        "summary": {
            "length": length / 1000.0,
            "time": seconds,
            "cost": refine.QUIET_COST_FACTOR * seconds,
        },
    }
    read = refine.analyse(trip, ctx, ctx.deadline, False)
    assert read is not None
    return read


def default_ctx() -> refine.Context:
    ctx = test_refine.context(rate=1.0)
    ctx.exposure = presets.exposure_for("default")
    return ctx


def trailmaxxing_ctx() -> refine.Context:
    ctx = test_refine.context(rate=10.0, maxcalm=True)
    ctx.exposure = presets.exposure_for("trailmaxxing")
    return ctx


# 3 km of calm riding; the sidewalk route rides 1 km of it in one run of sidewalk and
# crosswalks, the road route none.
ROAD = [(3000.0, "")]
SIDEWALK = [(1000.0, ""), (400.0, "sidewalk"), (20.0, "pedestrian_crossing"), (580.0, "sidewalk"),
            (1000.0, "")]  # fmt: skip
# The 1 km at 6 mph less the same at the ride's own 18 km/h, seconds.
SIDEWALK_EXTRA_S = 1000.0 * 3.6 / sidewalks.SIDEWALK_SPEED_KMH - 1000.0 / FLAT_MS


def test_both_ride_types_weigh_no_sidewalk_as_avoid():
    """The two rides here are not the fast ones: their own sidewalk weight is nothing, so any
    price below is the time."""
    for ctx in (default_ctx(), trailmaxxing_ctx()):
        assert presets.sidewalk_weight(ctx.exposure, FLAT_MS * 3.6) == 0.0


def test_a_long_sidewalk_run_is_timed_at_6_mph_in_the_reading(monkeypatch):
    read = analysed(monkeypatch, default_ctx(), SIDEWALK)
    assert read.sidewalk_s == pytest.approx(SIDEWALK_EXTRA_S)
    assert read.sidewalk_m == pytest.approx(SIDEWALK_EXTRA_S * FLAT_MS)
    assert refine.door_s(read) == pytest.approx(read.time_s + SIDEWALK_EXTRA_S)


def test_on_default_the_long_sidewalk_loses_to_an_otherwise_equal_road(monkeypatch):
    """The sidewalk route's router time is a minute less, as Valhalla prices a sidewalk at
    ordinary speed; its 6 mph time is about three minutes more, and the ranking now sees it."""
    ctx = default_ctx()
    road = analysed(monkeypatch, ctx, ROAD)
    side = analysed(monkeypatch, ctx, SIDEWALK, router_s=3000.0 / FLAT_MS - 60.0)
    assert side.score(ctx) > road.score(ctx)
    assert refine.better(road, side, ctx)
    assert not refine.better(side, road, ctx)


def test_on_trailmaxxing_the_long_sidewalk_loses_to_an_otherwise_equal_road(monkeypatch):
    """At the top of the slider the stress figures tie, and the third level, the charged
    distance, counts the 6 mph time as flat riding."""
    ctx = trailmaxxing_ctx()
    road = analysed(monkeypatch, ctx, ROAD)
    side = analysed(monkeypatch, ctx, SIDEWALK)
    assert side.key(ctx)[:2] == road.key(ctx)[:2]
    assert side.key(ctx)[2] - road.key(ctx)[2] == pytest.approx(SIDEWALK_EXTRA_S * FLAT_MS)
    assert refine.better(road, side, ctx)
    assert not refine.better(side, road, ctx)


@pytest.mark.parametrize("make_ctx", [default_ctx, trailmaxxing_ctx])
def test_a_connector_is_never_priced(monkeypatch, make_ctx):
    """A run of sidewalk no longer than CONNECTOR_M (a cut-through between cul-de-sacs) adds
    nothing, so the route with it ranks as the road does."""
    ctx = make_ctx()
    road = analysed(monkeypatch, ctx, ROAD)
    cut = [(1500.0, ""), (sidewalks.CONNECTOR_M, "sidewalk"), (1500.0 - sidewalks.CONNECTOR_M, "")]
    through = analysed(monkeypatch, ctx, cut)
    assert through.sidewalk_s == 0.0
    assert through.score(ctx) == pytest.approx(road.score(ctx))
    assert through.key(ctx) == pytest.approx(road.key(ctx))


def test_a_ride_on_foot_is_not_retimed(monkeypatch):
    ctx = default_ctx()
    ctx.costing = {"pedestrian": {}}
    assert refine.sidewalk_time_s({"summary": {"length": 3.0, "time": 600.0}}, [
        SimpleNamespace(metres=1000.0, use="sidewalk")], ctx) == 0.0  # fmt: skip
