"""The docks and stops of a fallback map's square (core.offline_places, GET /api/offline/places),
against the sampled GBFS feeds and the synthetic schedule of tests/data/transit."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest
from test_gbfs import Clock as FeedClock
from test_gbfs import FakeNetwork, feed_wall
from test_ratelimit import in_one_window
from test_transit import installed, schedule_from  # noqa: F401

from core import gbfs, micromobility, offline_packs, offline_places, ratelimit, transit

DC = "-309_155"  # west of 77 W: downtown
CAPITOL_HILL = "-308_155"
DAY = date(2026, 9, 28)

pytestmark = pytest.mark.usefixtures("every_area")


@pytest.fixture
def feeds(monkeypatch):
    net = FakeNetwork()
    monkeypatch.setattr(gbfs, "client", gbfs.Gbfs(net, FeedClock(), wall=feed_wall))
    return net


@pytest.fixture
def no_database(monkeypatch):
    monkeypatch.setattr(transit, "_stored_built", lambda: None)
    monkeypatch.setattr(ratelimit, "hit", lambda *_a, **_k: ratelimit.Decision(True, 0))
    monkeypatch.setattr(transit, "moment_of", lambda _now: SimpleNamespace(service_day=DAY))


def ask(client, square: str, **headers):
    return client.get("/api/offline/places", {"square": square}, **headers)


@pytest.mark.parametrize(
    "bad", ["", "a_b", "1", "-309_155_2", "-0_1", "007_1", "720_0", "0_360", "-309.5_155", "٣_١"]
)
def test_only_a_square_of_the_maps_is_answered(bad) -> None:
    with pytest.raises(ValueError):
        offline_places.square_box(bad)


def test_every_square_of_the_maps_is_one() -> None:
    squares = {s for m in offline_packs.named_maps() for s in m.squares}
    assert all(offline_places.square_box(s) for s in squares)
    assert offline_places.square_box(DC) == (-77.25, 38.75, -77.0, 39.0)
    # Every map's squares in a minute.
    most = max(len(m.squares) for m in offline_packs.named_maps())
    assert ratelimit.OFFLINE_PLACES.requests > most


def test_the_docks_are_places_without_counts(feeds) -> None:
    systems, rows = offline_places.docks(offline_places.square_box(DC))
    assert systems == [{"id": "cabi", "name": "Capital Bikeshare", "ebikes": True, "classic": True}]
    stations = {s.station_id: s for s in gbfs.client.snapshot().stations}
    assert rows
    for at, dock, name, lon, lat in rows:
        assert at == 0 and stations[dock].name == name
        assert (lon, lat) == (round(stations[dock].lon, 5), round(stations[dock].lat, 5))


def test_no_dock_is_in_two_squares_or_left_out_past_the_maps_cap(monkeypatch) -> None:
    docks = [gbfs.Station(str(i), f"Dock {i}", -77.0, 38.8 + i / 1e5, 10) for i in range(600)]
    shot = gbfs.Snapshot(fetched_at=0.0, stations=docks)

    class Client:
        def snapshot(self):
            return shot

    monkeypatch.setattr(micromobility, "OPERATORS", (micromobility.BY_ID["cabi"],))
    monkeypatch.setattr(micromobility, "client_for", lambda _o: Client())
    monkeypatch.setattr(micromobility, "MAX_DOCKS", 500)
    west = offline_places.docks(offline_places.square_box(DC))
    east = offline_places.docks(offline_places.square_box(CAPITOL_HILL))
    assert west == ([], []) and len(east[1]) == 600 > micromobility.MAX_DOCKS


def test_a_system_closed_for_its_season_has_no_docks(monkeypatch) -> None:
    closing = next(o for o in micromobility.OPERATORS if o.closed_months and o.docks_file)
    dock = micromobility.client_for(closing).snapshot().stations[0]
    side = offline_packs.SQUARE_DEG
    square = offline_packs.square_id(int(dock.lon // side), int(dock.lat // side))
    box = offline_places.square_box(square)
    months = {True: min(closing.closed_months), False: 7}
    for closed, month in months.items():
        monkeypatch.setattr(micromobility, "_today", lambda month=month: date(2026, month, 15))
        systems, _rows = offline_places.docks(box)
        assert (closing.id in {s["id"] for s in systems}) is not closed


def test_a_feed_that_is_down_is_not_a_short_list(monkeypatch) -> None:
    class Down:
        def snapshot(self):
            raise gbfs.Unavailable("down")

    monkeypatch.setattr(micromobility, "client_for", lambda _o: Down())
    assert offline_places.docks(offline_places.square_box(DC)) is None
    # Where no system runs, none is asked: an empty list, whole.
    assert offline_places.docks(offline_places.square_box("-280_170")) == ([], [])


def test_the_stops_are_the_maps_and_no_schedule_is_not_none(
    installed,  # noqa: F811
    tmp_path,
    no_database,
) -> None:
    box = offline_places.square_box(DC)
    systems, rows = offline_places.stops(box, installed, DAY)
    assert "Metro" not in systems
    named = {(systems[at], name, kind, bike) for at, name, _lon, _lat, kind, bike in rows}
    assert ("MARC", "Union Station MARC", "rail", "yes") in named
    # None installed is Metro alone; one that cannot be read; one that has run out.
    assert offline_places.stops(box, tmp_path / "none.json", DAY) is None
    broken = tmp_path / "broken.json"
    broken.write_text("{")
    assert offline_places.stops(box, broken, DAY) is None
    assert offline_places.stops(box, installed, date(2028, 1, 1)) is None


def test_no_stop_is_cut_for_number(monkeypatch) -> None:
    schedule = schedule_from(DAY)
    box = (-77.5, 38.5, -76.5, 39.5)
    monkeypatch.setattr(transit, "MAP_STOPS_MAX", 1)
    whole, cut = transit.stops_in(schedule, box)
    assert len(whole) > 3 and not cut
    assert transit.map_stops(schedule, box, 15) == (whole[:1], True)


def test_the_answer_is_kept_a_day_and_one_with_a_gap_a_minute(
    client,
    feeds,
    installed,  # noqa: F811
    settings,
    tmp_path,
    no_database,
) -> None:
    answer = ask(client, DC)
    assert answer.status_code == 200, answer.content
    assert answer["Cache-Control"] == "public, max-age=86400"
    body = json.loads(answer.content)
    assert set(body) == {"square", "systems", "docks", "stop_systems", "stops"}
    assert body["square"] == DC and body["docks"] and body["stops"]
    settings.TRANSIT_SCHEDULE_PATH = tmp_path / "none.json"
    part = ask(client, DC)
    assert part["Cache-Control"] == "public, max-age=60"
    body = json.loads(part.content)
    assert body["stops"] is None and body["stop_systems"] == [] and body["docks"]


def test_a_bad_square_is_400_and_another_sites_page_403(client, no_database) -> None:
    assert ask(client, "-309").status_code == 400
    assert ask(client, "-309_155_99").status_code in (400, 422)
    assert ask(client, DC, HTTP_SEC_FETCH_SITE="cross-site").status_code == 403


@pytest.mark.django_db
def test_a_spent_minute_is_429(client) -> None:
    def attempt(k):
        address = f"203.0.113.{130 + k}"
        for _ in range(ratelimit.OFFLINE_PLACES.requests):
            ratelimit.hit(ratelimit.OFFLINE_PLACES, ratelimit.client_key(address))
        return client.get("/api/offline/places?square=x", HTTP_X_FORWARDED_FOR=address)

    refused = in_one_window(ratelimit.OFFLINE_PLACES.window_s, attempt)
    assert refused.status_code == 429 and refused.has_header("Retry-After")
