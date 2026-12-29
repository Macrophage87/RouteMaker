"""The work-zone feeds' shared copy and the planner's use of it (core.workzones,
FOLLOWUP-WORKZONES). The network is a fake; the database is real."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_route_api import segments  # noqa: F401 - the live segment table, a fixture

from core import workzones
from core.models import BikeshareFeedCache
from routemaker import workzones as wz

db = pytest.mark.django_db(transaction=True)

SAMPLE = (
    Path(__file__).resolve().parent / "data" / "workzones" / "wzdx-v4-sample.geojson"
).read_bytes()
NOW = datetime(2026, 10, 11, 14, 0, tzinfo=UTC)
KEY = "not-a-real-key-0123"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.delenv(workzones.TOKEN_ENV, raising=False)
    # No router here: a line given by its ends stays as the feed gave it (TestRoadLines fakes one).
    monkeypatch.setattr(workzones, "road_line", lambda a, b, roads: None)
    workzones.forget()
    yield
    workzones.forget()


class Feeds:
    """Answers each URL from `answers` (bytes, or an exception), recording the URLs."""

    def __init__(self, **answers) -> None:
        self.answers = answers
        self.urls: list[str] = []

    def __call__(self, url: str, timeout: float) -> bytes:
        self.urls.append(url)
        source = "va" if "iteriscloud" in url else "de" if "e-dot.com" in url else "md"
        answer = self.answers[source]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def no_sleep(_s: float) -> None:
    pass


@db
class TestRefresh:
    def test_maryland_is_read_without_a_key_and_virginia_not_at_all(self) -> None:
        feeds = Feeds(md=SAMPLE)
        line = workzones.refresh(feeds, no_sleep, lambda: NOW)
        assert feeds.urls == [workzones.FEEDS["md"]]
        assert line == "work zones: md 5 zones"
        stored = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]
        assert set(stored) == {"md"} and len(stored["md"]["zones"]) == 5

    def test_delaware_is_read_only_once_its_area_is_served(self, settings) -> None:
        from config import settings as config_settings

        assert "de" not in workzones.configured() and "de" not in workzones.public()
        assert "de" not in workzones.snapshot(NOW).status
        settings.COVERAGE_JOINED = {
            **(settings.COVERAGE_JOINED or {}),
            "maryland-delaware": config_settings._joined_area("maryland-delaware"),
        }
        assert workzones.configured()["de"] == workzones.FEEDS["de"]
        feeds = Feeds(md=SAMPLE, de=SAMPLE)
        line = workzones.refresh(feeds, no_sleep, lambda: NOW)
        assert feeds.urls == [workzones.FEEDS["md"], workzones.FEEDS["de"]]
        assert line == "work zones: md 5 zones, de 5 zones"

    def test_virginia_with_the_key_and_the_key_is_never_logged(self, monkeypatch, caplog) -> None:
        monkeypatch.setenv(workzones.TOKEN_ENV, KEY)
        feeds = Feeds(md=SAMPLE, va=[workzones.FeedError("HTTP 503")] * 3)
        # Virginia has never been read, so the run fails, with Maryland's zones saved (OPS-3).
        with pytest.raises(workzones.FeedError) as failed:
            workzones.refresh(feeds, no_sleep, lambda: NOW)
        line = str(failed.value)
        assert f"token={KEY}" in feeds.urls[-1]
        assert len([u for u in feeds.urls if "iteriscloud" in u]) == workzones.TRIES
        assert line == "work zones: md 5 zones, va failed; no good read in 20 minutes: va"
        assert KEY not in caplog.text and KEY not in line
        stored = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]
        assert len(stored["md"]["zones"]) == 5

    def test_a_failed_read_keeps_the_last_good_copy(self) -> None:
        workzones.refresh(Feeds(md=SAMPLE), no_sleep, lambda: NOW)
        later = NOW + timedelta(minutes=5)
        workzones.refresh(Feeds(md=[ValueError("bad json")] * 3), no_sleep, lambda: later)
        feed = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]["md"]
        assert feed["read_at"] == NOW.isoformat() and feed["failed_at"] == later.isoformat()
        assert len(feed["zones"]) == 5
        # Still failing past the twenty minutes: the copy is kept and the run fails (OPS-3).
        much_later = NOW + timedelta(minutes=21)
        with pytest.raises(workzones.FeedError, match="no good read in 20 minutes: md"):
            workzones.refresh(Feeds(md=[ValueError("bad json")] * 3), no_sleep, lambda: much_later)
        feed = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]["md"]
        assert feed["failed_at"] == much_later.isoformat() and len(feed["zones"]) == 5

    def test_a_retry_that_succeeds(self) -> None:
        feeds = Feeds(md=[workzones.FeedError("TimeoutError"), SAMPLE])
        assert workzones.refresh(feeds, no_sleep, lambda: NOW) == "work zones: md 5 zones"


def _sample_with(zones: int | None = None, updated: datetime | None = None) -> bytes:
    """The sample feed with its first zone repeated `zones` times, or its update date moved."""
    document = json.loads(SAMPLE)
    if zones is not None:
        first = document["features"][0]
        document["features"] = [{**first, "id": f"z{n}"} for n in range(zones)]
    if updated is not None:
        document["feed_info"]["update_date"] = updated.isoformat()
    return json.dumps(document).encode()


@db
class TestMakesSense:
    """Backlog 2026-11-12, data sources item 2: a feed that still answers but has stopped
    making sense fails the run (the operations page shows it) instead of a quiet success."""

    def test_a_usually_busy_feed_reading_none_keeps_its_copy_and_fails_the_run(self) -> None:
        times = [NOW + timedelta(minutes=5 * n) for n in range(4)]
        for when in times[:3]:
            workzones.refresh(Feeds(md=_sample_with(zones=8)), no_sleep, lambda w=when: w)
        with pytest.raises(workzones.FeedError) as failed:
            workzones.refresh(Feeds(md=_sample_with(zones=0)), no_sleep, lambda: times[3])
        assert "md read as nothing (usually 8 items)" in str(failed.value)
        assert "read did not make sense: md" in str(failed.value)
        feed = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]["md"]
        assert len(feed["zones"]) == 8, "the last good copy is kept"
        assert feed["read_at"] == times[2].isoformat()
        assert feed["counts"] == [8, 8, 8]

    def test_past_the_drop_age_the_read_is_taken(self) -> None:
        for n in range(3):
            when = NOW + timedelta(minutes=5 * n)
            workzones.refresh(Feeds(md=_sample_with(zones=8)), no_sleep, lambda w=when: w)
        late = NOW + timedelta(hours=3)
        line = workzones.refresh(
            Feeds(md=_sample_with(zones=0, updated=late)), no_sleep, lambda: late
        )
        assert line == "work zones: md 0 zones"
        stored = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]["md"]
        assert stored["counts"] == [0], "the counts start again from the read taken"

    def test_a_small_share_is_not_doubted_for_work_zones(self) -> None:
        """Zones in force now can fall a long way when a night's work ends."""
        for n in range(3):
            when = NOW + timedelta(minutes=5 * n)
            workzones.refresh(Feeds(md=_sample_with(zones=30)), no_sleep, lambda w=when: w)
        later = NOW + timedelta(minutes=15)
        line = workzones.refresh(Feeds(md=_sample_with(zones=2)), no_sleep, lambda: later)
        assert line == "work zones: md 2 zones"

    def test_a_feed_its_publisher_stopped_updating_is_taken_and_fails_the_run(self) -> None:
        later = NOW + timedelta(days=4)
        with pytest.raises(workzones.FeedError) as failed:
            workzones.refresh(Feeds(md=SAMPLE), no_sleep, lambda: later)
        assert "md not updated by its publisher since 2026-10-11" in str(failed.value)
        assert "read did not make sense: md" in str(failed.value)
        feed = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]["md"]
        assert len(feed["zones"]) == 5 and feed["read_at"] == later.isoformat()


@db
class TestSnapshot:
    def test_current_stale_and_unavailable(self) -> None:
        workzones.refresh(Feeds(md=SAMPLE), no_sleep, lambda: NOW)
        assert workzones._load(NOW + timedelta(minutes=10)).status == {"md": "current"}
        assert workzones._load(NOW + timedelta(minutes=30)).status == {"md": "stale"}
        late = workzones._load(NOW + timedelta(hours=3))
        assert late.status == {"md": "unavailable"} and late.zones == ()

    def test_never_refreshed_is_not_running_and_says_nothing(self) -> None:
        assert workzones._load(NOW).status == {}
        assert workzones.plan_zones([(-77.03, 38.95), (-77.03, 38.96)], "weekend") is None

    def test_a_feed_that_never_read_well_is_unavailable(self) -> None:
        with pytest.raises(workzones.FeedError):  # the run fails, the row is still written
            workzones.refresh(Feeds(md=[ValueError("bad")] * 3), no_sleep, lambda: NOW)
        assert workzones._load(NOW).status == {"md": "unavailable"}

    def test_the_api_goes_by_what_the_worker_stored_not_its_own_key(self, monkeypatch) -> None:
        monkeypatch.setenv(workzones.TOKEN_ENV, KEY)
        workzones.refresh(Feeds(md=SAMPLE, va=SAMPLE), no_sleep, lambda: NOW)
        monkeypatch.delenv(workzones.TOKEN_ENV)  # the API service holds no key
        found = workzones._load(NOW)
        assert found.status == {"md": "current", "va": "current"}
        assert len(found.zones) == 10


def test_the_ride_moment_is_now_when_the_dial_is_on_now() -> None:
    from routemaker import ridetime

    now = datetime(2026, 10, 13, 15, 0, tzinfo=UTC)  # a Tuesday, 11:00 in Washington
    assert workzones.ride_moment(ridetime.when_at(now), now) == now
    weekend = workzones.ride_moment(ridetime.WEEKEND, now)
    assert weekend.weekday() == 5 and weekend > now


def test_the_weekend_dial_on_saturday_night_matches_tomorrows_closures() -> None:
    """Hunt 3, T3-7: on Saturday night (or Sunday before 7 am) the Weekend dial means
    tomorrow; the closures were matched at next Saturday 09:00, six and a half days out. The
    router's `date_time` stays the representative time."""
    from routemaker import ridetime

    zone = ridetime.ZONE
    saturday_night = datetime(2026, 11, 7, 22, 0, tzinfo=zone)
    sunday_eleven = datetime(2026, 11, 8, 11, 0, tzinfo=zone)
    assert workzones.ride_moment(ridetime.WEEKEND, saturday_night) == sunday_eleven
    early_sunday = datetime(2026, 11, 8, 5, 0, tzinfo=zone)
    assert workzones.ride_moment(ridetime.WEEKEND, early_sunday) == sunday_eleven
    assert ridetime.representative_time(ridetime.WEEKEND, saturday_night) == "2026-11-14T09:00"
    # A Friday noon's Night dial is that night's 21:00, not next Tuesday's (nor, since
    # routing hunt 4, C4-2, Saturday's 22:00).
    friday = datetime(2026, 11, 6, 12, 0, tzinfo=zone)
    night = datetime(2026, 11, 6, 21, 0, tzinfo=zone)
    assert workzones.ride_moment(ridetime.NIGHT, friday) == night


def test_a_rush_or_night_dial_not_on_now_is_its_next_window_not_next_tuesday() -> None:
    """Routing hunt 4, C4-2: the rush, off-peak and night dials were matched at next
    Tuesday's instants, so on a Monday afternoon this evening's rush and tonight were never
    checked, and from Wednesday on rush was six days out."""
    from routemaker import ridetime

    zone = ridetime.ZONE

    def at(day: int, hour: int, minute: int = 0) -> datetime:
        return datetime(2026, 11, day, hour, minute, tzinfo=zone)

    monday = at(9, 15, 5)
    assert workzones.ride_moment(ridetime.WEEKDAY_RUSH, monday) == at(9, 16)
    assert workzones.ride_moment(ridetime.NIGHT, monday) == at(9, 21)
    # Wednesday Nov 11 is Veterans Day: off-peak all day, so rush is Thursday's 7:00.
    wednesday = at(11, 15)
    assert workzones.ride_moment(ridetime.WEEKDAY_RUSH, wednesday) == at(12, 7)
    thursday_rush = at(12, 8)
    assert workzones.ride_moment(ridetime.WEEKDAY_OFFPEAK, thursday_rush) == at(12, 10)
    friday = at(13, 15)
    assert workzones.ride_moment(ridetime.NIGHT, friday) == at(13, 21)
    assert workzones.ride_moment(ridetime.WEEKDAY_RUSH, friday) == at(13, 16)
    # Friday evening's rush is next Monday's, not Tuesday's.
    assert workzones.ride_moment(ridetime.WEEKDAY_RUSH, at(13, 19, 30)) == at(16, 7)
    # Sunday evening is off-peak (hunt M6), so off-peak asked on a Sunday morning is 18:00.
    assert workzones.ride_moment(ridetime.WEEKDAY_OFFPEAK, at(15, 9)) == at(15, 18)
    # The router's instant is unchanged.
    assert ridetime.representative_time(ridetime.WEEKDAY_RUSH, monday) == "2026-11-10T08:00"


def trip(points, seconds) -> dict:
    """A router answer whose one leg runs through `points`."""
    from core.dedodge import encode_polyline6

    return {
        "trip": {
            "legs": [{"shape": encode_polyline6(points)}],
            "summary": {"time": seconds},
        }
    }


ZONES = {z.zone_id: z for z in wz.parse_feed(json.loads(SAMPLE), "md")}
FLAGGED = [(-77.0700, 38.9880), (-77.0700, 38.9950)]  # along the flagger zone (+180 s)


class TestPenalties:
    def plan(self) -> wz.PlanZones:
        return wz.PlanZones(status={"md": "current"}, passable=[ZONES["md-wz-flagger"]])

    def test_the_way_round_is_taken_when_it_costs_less_than_the_penalty(self) -> None:
        plan, request, asked = self.plan(), {"locations": []}, []

        def reroute(r):
            asked.append(r)
            return trip([(-77.0710, 38.9880), (-77.0710, 38.9950)], 400 + 170)

        chosen = workzones.settle_penalties(trip(FLAGGED, 400), request, plan, reroute, lambda: 30)
        assert chosen["trip"]["summary"]["time"] == 570
        (ring,) = asked[0]["exclude_polygons"]
        assert request["exclude_polygons"] == [ring]  # later searches leave it out too
        assert [z.zone_id for z in plan.avoided] == ["md-wz-flagger"]

    def test_the_zone_is_ridden_when_the_way_round_costs_more(self) -> None:
        plan, request = self.plan(), {"locations": []}
        first = trip(FLAGGED, 400)
        chosen = workzones.settle_penalties(
            first, request, plan, lambda r: trip(FLAGGED, 400 + 181), lambda: 30
        )
        assert chosen is first and "exclude_polygons" not in request and plan.avoided == []

    def test_no_reroute_when_the_route_misses_every_zone_or_time_is_short(self) -> None:
        def reroute(_r):
            raise AssertionError("not asked")

        away = trip([(-77.1, 38.9), (-77.1, 38.91)], 400)
        assert workzones.settle_penalties(away, {}, self.plan(), reroute, lambda: 30) is away
        near = trip(FLAGGED, 400)
        assert workzones.settle_penalties(near, {}, self.plan(), reroute, lambda: 1) is near

    def test_a_refusal_keeps_the_first_route(self) -> None:
        def reroute(_r):
            raise RuntimeError("no path")

        first = trip(FLAGGED, 400)
        assert workzones.settle_penalties(first, {}, self.plan(), reroute, lambda: 30) is first


class TestTheAnswer:
    def body(self) -> dict:
        return {
            "geometry": {"type": "LineString", "coordinates": [list(p) for p in FLAGGED]},
            "distance_m": 778.0,
            "description": [{"kind": "stretch", "from_m": 0, "text": "Ride north."}],
            "description_overview": None,
        }

    def test_a_heads_up_in_route_order_with_the_disclaimer(self) -> None:
        plan = wz.PlanZones(status={"md": "current"}, passable=[ZONES["md-wz-flagger"]])
        body = workzones.with_work_zones(self.body(), plan)
        texts = [e["text"] for e in body["description"]]
        assert texts[0] == wz.DISCLAIMER
        assert texts[1] == "Ride north."
        assert texts[2].startswith("Work zone ahead on Country Lane, ")
        assert body["description"][2]["citation"].startswith("Source: Maryland DOT SHA")
        assert body["description"][2]["severity"] == "orange"
        assert body["description_overview"] is None
        summary = body["work_zones"]
        assert [z["id"] for z in summary["on_route"]] == ["md-wz-flagger"]
        assert summary["on_route"][0]["penalty_s"] == 180 and not summary["on_route"][0]["warning"]
        assert summary["sources"] == ["Maryland DOT SHA work zones (WZDx, CC0)"]
        assert summary["unchecked"] is None

    def test_a_stale_feed_is_labelled_and_an_unavailable_one_said(self) -> None:
        plan = wz.PlanZones(
            status={"md": "stale", "sha": "unavailable"}, passable=[ZONES["md-wz-flagger"]]
        )
        body = workzones.with_work_zones(self.body(), plan)
        texts = [e["text"] for e in body["description"]]
        cited = [e.get("citation") or "" for e in body["description"]]
        assert any(c.endswith(workzones.STALE_NOTE) for c in cited)
        assert (
            "Work zones could not be checked for this route: Maryland's Road Closure Reporter"
            " not available." in texts
        )
        assert body["work_zones"]["stale"] == ["Maryland's feed"]

    def test_the_permits_feed_down_is_never_said(self) -> None:
        """v0.9.1 (owner): DDOT's permits give no warning or cue, so TOPS being down is
        not said either; another source down still is."""
        assert "dc" in wz.POSSIBLE_SOURCES
        assert workzones.unchecked_text({"dc": "unavailable", "md": "current"}) is None
        body = workzones.with_work_zones(
            self.body(), wz.PlanZones(status={"dc": "unavailable", "md": "current"})
        )
        assert not any("could not be checked" in e["text"] for e in body["description"])
        assert body["work_zones"]["unchecked"] is None
        assert workzones.unchecked_text({"dc": "unavailable", "mpd": "unavailable"}) == (
            "Work zones could not be checked for this route: "
            "MPD's traffic advisories not available."
        )

    def test_a_closure_the_route_still_runs_along_is_warned_of(self) -> None:
        """Audit 2026-10-29 (P2): a closure routed round whose strip missed part of the road
        is checked against the route, and warned of, not counted as routed round."""
        closed = replace(ZONES["md-wz-flagger"], zone_id="md-closed", kind=wz.CLOSED)
        plan = wz.PlanZones(status={"md": "current"}, excluded=[closed])
        summary = workzones.with_work_zones(self.body(), plan)["work_zones"]
        assert [z["id"] for z in summary["on_route"]] == ["md-closed"]
        assert summary["on_route"][0]["warning"]
        assert summary["routed_round"] == 0
        # The standard way through a closure that changed the route runs along it on purpose.
        plan.affecting = {"md-closed"}
        summary = workzones.with_work_zones(self.body(), plan)["work_zones"]
        assert summary["on_route"] == [] and summary["routed_round"] == 1

    def test_a_closure_ridden_in_two_stretches_warns_at_each_and_is_one_closure(self) -> None:
        line = [(-77.03, 38.90), (-77.03, 38.92)]
        zone = ZONES["md-wz-flagger"]
        closed = replace(zone, zone_id="md-long", kind=wz.CLOSED, line=tuple(line))
        body = self.body()
        body["geometry"]["coordinates"] = [
            [-77.05, 38.902], [-77.03, 38.902], [-77.03, 38.906], [-77.05, 38.906],
            [-77.05, 38.914], [-77.03, 38.914], [-77.03, 38.918], [-77.05, 38.918],
        ]  # fmt: skip
        plan = wz.PlanZones(status={"md": "current"}, excluded=[closed])
        summary = workzones.with_work_zones(body, plan)["work_zones"]
        first, second = summary["on_route"]
        assert first["to_m"] < second["from_m"] and summary["routed_round"] == 0
        (row,) = summary["closures"]
        assert row["from_m"] == first["from_m"]

    def test_no_zone_no_entry(self) -> None:
        body = workzones.with_work_zones(self.body(), wz.PlanZones(status={"md": "current"}))
        assert [e["text"] for e in body["description"]] == ["Ride north."]
        assert body["work_zones"]["on_route"] == []


# --- Through the route endpoint -------------------------------------------------


@db
@pytest.mark.usefixtures("weekday_clock", "segments")
def test_a_plan_leaves_out_a_closure_and_goes_round_a_penalty_zone_worth_it(
    client, monkeypatch
) -> None:
    """The stored zones reach the router's requests: the closure to bicycles as an
    `exclude_polygons` strip on the first request, the flagger zone the route runs along
    added on the second, kept because the way round costs less than its 180 s; and the
    answer says so."""
    from test_route_api import VERTICES, FakeRouter, good_body, post, route_answer, trace_answer

    from core import routing

    side = ((-77.045, 38.905), (-77.045, 38.910))
    main = ((-77.04, 38.9), (-77.035, 38.9))
    # An end date: a closure with none "may still apply" on a later ride and is not routed
    # round (v0.7.0), and the suite's clock may make this ride a later one.
    until = datetime.now(UTC) + timedelta(days=30)
    closed = wz.Zone("md-c", "md", wz.CLOSED, 0, side, "Side Road", None, None, until)
    flagger = wz.Zone("md-f", "md", wz.PENALTY, 180, main, "Main Road", None, None, None)
    BikeshareFeedCache.objects.create(
        key=workzones.KEY,
        payload={
            "feeds": {
                "md": {
                    # The real clock: the suite's `weekday_clock` moves Django's.
                    "read_at": datetime.now(UTC).isoformat(),
                    "zones": [closed.to_json(), flagger.to_json()],
                }
            }
        },
        fetched_at=datetime.now(UTC),
    )
    first = route_answer([(VERTICES, 2.2, [10.0] * 5)])
    round_it = route_answer([(VERTICES, 2.2, [10.0] * 5)])
    round_it["trip"]["summary"]["time"] = 220.0 + 170.0
    fake = FakeRouter(
        {
            # By what is asked, not by turn: two requests may go out side by side.
            "route": lambda asked: round_it if len(asked["exclude_polygons"]) == 2 else first,
            "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.2)]),
        }
    )
    sent: list[dict] = []

    def transport(url, payload, timeout):
        # As sent: the plan goes on to change its request in place.
        sent.append({"url": url, **json.loads(json.dumps(payload))})
        return fake(url, payload, timeout)

    monkeypatch.setattr(routing, "_transport", transport)
    response = post(client, good_body())
    assert response.status_code == 200, response.content
    # The plan's own two asks, which want alternates: the middle check's route is asked beside
    # the first (`_ask_middle_early`), and may be sent on either side of it.
    routes = [p for p in sent if p["url"].endswith("/route") and p.get("alternates")]
    assert [len(asked["exclude_polygons"]) for asked in routes] == [1, 2]
    # The middle check's early answer knew nothing of the flagger zone, so it is asked again.
    middle = [
        p
        for p in sent
        if p["url"].endswith("/route") and p["costing_options"]["bicycle"]["use_hills"] == 1.0
    ]
    assert [len(asked["exclude_polygons"]) for asked in middle] == [1, 2]
    body = response.json()
    assert body["work_zones"]["routed_round"] == 2
    assert body["work_zones"]["status"] == {"md": "current"}
    # The fake answers the same line, so the flagger zone is still under it, and said.
    assert [z["id"] for z in body["work_zones"]["on_route"]] == ["md-f"]
    assert any(e["kind"] == "workzone" and e["severity"] == "orange" for e in body["description"])


@db
@pytest.mark.usefixtures("weekday_clock", "segments")
def test_no_way_round_a_closure_plans_through_it_with_a_red_warning(client, monkeypatch) -> None:
    """Where the router finds no route round a zone closed to bicycles, the plan goes
    through it, warned of in red, rather than answering no route."""
    from test_route_api import (
        VERTICES,
        FakeRouter,
        encode_polyline6,
        good_body,
        post,
        route_answer,
        trace_answer,
    )

    from core import routing

    across = ((-77.04, 38.9), (-77.035, 38.9))  # under the route itself
    until = datetime.now(UTC) + timedelta(days=30)
    closed = wz.Zone("md-c", "md", wz.CLOSED, 0, across, "Main Road", None, None, until)
    BikeshareFeedCache.objects.create(
        key=workzones.KEY,
        payload={"feeds": {"md": {"read_at": datetime.now(UTC).isoformat(),
                                  "zones": [closed.to_json()]}}},
    )  # fmt: skip
    fake = FakeRouter(
        {
            "route": [route_answer([(VERTICES, 2.2, [10.0] * 5)])] * 20,
            "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.2)]),
            # The destination's edge, which runs along the closure (hunt K2/Q3): the closure
            # meeting it is the one let in (`routing._stop_rings`).
            "locate": [
                {"edges": [{"edge_info": {"shape": encode_polyline6(
                    [(-77.039, 38.9), (-77.036, 38.9)]
                )}}]}
            ],
        }
    )  # fmt: skip
    sent: list[dict] = []

    def transport(url, payload, timeout):
        sent.append({"url": url, **json.loads(json.dumps(payload))})
        # No way round the closure, whichever request asks (the middle check's goes out beside
        # the first, `_ask_middle_early`).
        if url.endswith("/route") and payload.get("exclude_polygons"):
            raise routing.RouterRefused(400, 442, "No path could be found for input")
        return fake(url, payload, timeout)

    monkeypatch.setattr(routing, "_transport", transport)
    response = post(client, good_body())
    assert response.status_code == 200, response.content
    # The plan's own asks want alternates; the middle check's does not.
    routes = [p for p in sent if p["url"].endswith("/route") and p.get("alternates")]
    assert "exclude_polygons" in routes[0] and "exclude_polygons" not in routes[1]
    # The stops' edges were read before any closure was let in.
    (located,) = [p for p in sent if p["url"].endswith("/locate")]
    assert located["verbose"] is True and len(located["locations"]) == 1
    body = response.json()
    (zone,) = body["work_zones"]["on_route"]
    assert zone["kind"] == "closed" and zone["warning"]
    assert body["work_zones"]["routed_round"] == 0
    red = [e for e in body["description"] if e["kind"] == "workzone" and e["severity"] == "red"]
    assert red and red[0]["text"] == (
        "Main Road marked closed ahead. Walk through or choose another way."
    )
    assert red[0]["citation"].startswith("Source: Maryland DOT SHA work zones")


class TestTheRealFetchNeverRepeatsTheKey:
    """`http_get`, the real fetch: every failure is a FeedError naming only its kind,
    so the key in the URL never reaches a log or a run row (346: "the key stays
    server-side only"), and one feed's failure is never the whole refresh's."""

    def test_a_refused_connection(self) -> None:
        import socket

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with pytest.raises(workzones.FeedError) as caught:
            workzones.http_get(f"http://127.0.0.1:{port}/feed?token={KEY}", 2.0)
        assert KEY not in str(caught.value) and "127.0.0.1" not in str(caught.value)

    def test_a_url_http_client_refuses_names_no_part_of_it(self) -> None:
        # http.client.InvalidURL repeats the whole URL in its message.
        with pytest.raises(workzones.FeedError) as caught:
            workzones.http_get(f"http://127.0.0.1:1/feed?token={KEY} x", 2.0)
        assert KEY not in str(caught.value) and str(caught.value) == "InvalidURL"

    def test_an_http_error_is_its_status(self) -> None:
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class Down(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - the http.server name
                self.send_response(503)
                self.end_headers()

            def log_message(self, *args) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), Down)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with pytest.raises(workzones.FeedError) as caught:
                workzones.http_get(f"http://127.0.0.1:{server.server_port}/?token={KEY}", 5.0)
        finally:
            server.shutdown()
        assert str(caught.value) == "HTTP 503"


@db
def test_the_work_zones_row_and_the_bikeshare_row_share_the_table_apart() -> None:
    """The zones live in `bikeshare_feed_cache` under their own key (no migration): the
    GBFS store neither reads nor overwrites them, and they do not touch its row."""
    from core import gbfs

    assert workzones.KEY == BikeshareFeedCache.WORKZONES != BikeshareFeedCache.CURRENT
    workzones.refresh(Feeds(md=SAMPLE), no_sleep, lambda: NOW)
    store = gbfs.DatabaseStore()
    assert store.load() is None, "the bikeshare store sees no feed of its own yet"
    store.mark_failed(NOW.timestamp())
    keys = set(BikeshareFeedCache.objects.values_list("key", flat=True))
    assert keys == {BikeshareFeedCache.CURRENT, BikeshareFeedCache.WORKZONES}
    zones = BikeshareFeedCache.objects.get(key=workzones.KEY).payload["feeds"]["md"]["zones"]
    assert len(zones) == 5
