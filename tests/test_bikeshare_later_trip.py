"""A bikeshare trip with a stop whose own docks cannot be read (`core.api._bikeshare_body`). No
database: the planner and the feeds are stood in for."""

from __future__ import annotations

from core import api, bikeshare, gbfs, micromobility

START, STOP, END = [-77.03, 38.90], [-77.04, 38.91], [-77.05, 38.92]


def test_a_stop_whose_feed_cannot_be_read_does_not_refuse_the_first_trip(monkeypatch) -> None:
    def snapshot_for(point):
        if list(point) == STOP:
            raise gbfs.Unavailable("no feed")

    first = {"endings": [{"kind": bikeshare.ENDING_DOCK}], "options": [1, 2], "total_s": 600.0}
    monkeypatch.setattr(micromobility, "closed_here", lambda point: None)
    monkeypatch.setattr(micromobility, "snapshot_for", snapshot_for)
    monkeypatch.setattr(gbfs, "without_stations", lambda docks, left_out: docks)
    monkeypatch.setattr(bikeshare, "plan", lambda *args, **kwargs: {"bikeshare": dict(first)})
    trip = api.RouteIn(points=[START, STOP, END], preset="bikeshare")
    plan = api._bikeshare_body(trip, None)["bikeshare"]
    assert plan["later"] == [] and plan["trip_total_s"] is None
    assert "trip from stop 1 could not be planned just now" in plan["later_note"]
