"""The worker's refresh of the transit timetables (core.transit_refresh), and which copy of the
schedule the api reads (core.transit._read).

The feeds are small invented ones. The build and the merge run as they do on the worker, as their
own processes; only the download is stood in for, by `Agencies`."""

from __future__ import annotations

import base64
import csv
import errno
import gzip
import importlib.util
import io
import json
import logging
import math
import re
import sys
import tracemalloc
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from django.db import DatabaseError
from django.utils import timezone

from core import transit, transit_refresh
from core.models import BikeshareFeedCache

REPO = Path(__file__).resolve().parents[1]
SYSTEMS = json.loads((REPO / "src/core/transitdata/systems.json").read_text())["systems"]
LISTED = [s for s in SYSTEMS if "area" not in s]  # on the map whatever the areas served
FILE_OF = {s["id"]: s["feed"]["file"] for s in SYSTEMS}
TODAY = date(2026, 12, 23)
FT_MYERS = (-81.87, 26.64)

db = pytest.mark.django_db


def _module(name: str):
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(REPO / "scripts"))


build = _module("build_transit_schedule")
merge = _module("merge_transit_schedule")
trim = _module("trim_gtfs")


def feed(
    first: date, last: date, route: str = "10", trips: int = 4, times: str = "", kind: int = 3
) -> bytes:
    """A GTFS zip of one bus route, two stops, every day from `first` to `last`."""

    def table(*rows) -> str:
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerows(rows)
        return out.getvalue()

    week = "monday tuesday wednesday thursday friday saturday sunday".split()
    ids = [f"t{n}" for n in range(trips)]
    stop_times = [
        row
        for n, trip in enumerate(ids)
        for row in ([trip, f"{8 + n}:00:00", "a", 1], [trip, f"{8 + n}:20:00", "b", 2])
    ]
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as out:
        out.writestr(
            "calendar.txt",
            table(
                ["service_id", *week, "start_date", "end_date"],
                ["ALL", *[1] * 7, f"{first:%Y%m%d}", f"{last:%Y%m%d}"],
            ),
        )
        out.writestr(
            "routes.txt", table(["route_id", "route_short_name", "route_type"], ["r", route, kind])
        )
        out.writestr(
            "stops.txt",
            table(
                ["stop_id", "stop_name", "stop_lat", "stop_lon"],
                ["a", "A St", FT_MYERS[1], FT_MYERS[0]],
                ["b", "B St", FT_MYERS[1] + 0.03, FT_MYERS[0]],
            ),
        )
        out.writestr(
            "trips.txt",
            table(["route_id", "service_id", "trip_id"], *(["r", "ALL", t] for t in ids)),
        )
        out.writestr(
            "stop_times.txt",
            times or table(["trip_id", "departure_time", "stop_id", "stop_sequence"], *stop_times),
        )
    return body.getvalue()


class Agencies:
    """The download: each system's zip by id, or why it fails (403 for any not named)."""

    def __init__(self, monkeypatch) -> None:
        self.zips: dict[str, bytes | str] = {}
        self.given: dict[str, dict] = {}
        self.real = transit_refresh._run
        monkeypatch.setattr(transit_refresh, "_run", self.run)

    def run(self, script, *args, timeout, extra=None):
        if script != transit_refresh.FETCH:
            assert not extra, "only a fetch is given a key"
            return self.real(script, *args, timeout=timeout)
        _only, system, _out, folder = args
        self.given[system] = extra
        body = self.zips.get(system, "HTTP 403")
        if isinstance(body, str):
            return body
        (Path(folder) / FILE_OF[system]).write_bytes(body)
        return None


@pytest.fixture
def agencies(monkeypatch, settings, tmp_path) -> Agencies:
    settings.TRANSIT_SCHEDULE_PATH = tmp_path / "transit-schedule.json"
    settings.TRANSIT_SAVED_DIR = tmp_path / "saved"
    monkeypatch.setattr(transit_refresh, "SEEDS", tmp_path / "no-seeds")
    for system in SYSTEMS:
        monkeypatch.delenv(system["feed"].get("key_env", "NONE"), raising=False)
    return Agencies(monkeypatch)


def on(monkeypatch, day: date) -> None:
    """The refresh runs on `day`, and the api asks again whether there is a new schedule."""
    now = datetime(day.year, day.month, day.day, 5, 17, tzinfo=UTC)
    # 05:17 UTC is just past midnight in Washington, so the same day there.
    monkeypatch.setattr(transit_refresh.timezone, "now", lambda: now)
    monkeypatch.setattr(transit, "_stored_seen", None)


def install(path: Path, zips: dict[str, bytes], start: date, days: int = 45, built=None) -> None:
    """A schedule file as the PC's build wrote it, with its old window of 45 days."""
    feeds = {}
    for system, body in zips.items():
        feeds[system] = path.parent / f"installed-{FILE_OF[system]}"
        feeds[system].write_bytes(body)
    doc, _report = build.build(feeds, start, days=days)
    doc["built"] = built or "2026-12-18T09:00:00-05:00"
    path.write_text(json.dumps(doc))


def ids(schedule) -> set[str]:
    return {s.id for s in schedule.systems}


def outcome(system: str) -> dict:
    return transit_refresh.status()["feeds"][system]


def runs_on(schedule, system: str, day: date) -> bool:
    index = next(s.index for s in schedule.systems if s.id == system)
    active = schedule.active(day)
    return any(p.system == index and active & p.trips.keys() for p in schedule.patterns)


# --- a system of an area not on the map yet ---


@db
def test_a_system_waits_for_its_area_and_comes_the_night_after_it_is_on(
    agencies, monkeypatch, settings
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    long = feed(date(2026, 1, 1), date(2027, 6, 1))
    # SEPTA's five in one zip are fetched once, in the name of the first.
    agencies.zips = {"mcat": long, "septa-metro-l": long}

    def night(days: int, *areas: str) -> tuple[str, set[str]]:
        settings.COVERAGE_AREAS = [*served, *areas]
        on(monkeypatch, TODAY + timedelta(days=days))
        said = transit_refresh.refresh_if_due()
        return said, ids(transit.load(path, TODAY + timedelta(days=days)))

    served = list(settings.COVERAGE_AREAS)
    said, shown = night(0)
    assert "septa" not in said and "septa-bus" not in shown
    assert not [s for s in (*agencies.given, *transit_refresh.status()["feeds"]) if "septa" in s]
    assert night(1)[0].startswith("not due")
    # On: fetched that night, not when three days are up.
    said, shown = night(1, "pennsylvania-south-jersey")
    assert not said.startswith("not due") and {"mcat", "septa-bus"} <= shown
    # Off again: gone at once though the stored schedule has it, with no alert, and then dropped.
    settings.COVERAGE_AREAS = served
    monkeypatch.setattr(transit, "_stored_seen", None)
    assert "septa-bus" not in ids(transit.load(path, TODAY + timedelta(days=1)))
    assert "septa" not in (transit.schedule_alert(path, date(2027, 5, 25)) or "").lower()
    assert "septa-bus" not in night(2)[1]


# --- a timetable the owner saves by hand ---

NJT = ("njt-rail", "njt-atlantic-city-line", "njt-river-line", "njt-bus")


@db
def test_a_timetable_saved_by_hand_is_read_from_its_folder_and_never_asked_for(
    agencies, monkeypatch, settings
) -> None:
    path, saved = settings.TRANSIT_SCHEDULE_PATH, settings.TRANSIT_SAVED_DIR
    settings.COVERAGE_AREAS = [*settings.COVERAGE_AREAS, "pennsylvania-south-jersey"]
    agencies.zips = {"mcat": feed(date(2026, 1, 1), date(2027, 6, 1))}

    def night(days: int) -> tuple[str, set[str]]:
        on(monkeypatch, TODAY + timedelta(days=days))
        said = transit_refresh.refresh()
        return said, ids(transit.load(path, TODAY + timedelta(days=days)))

    # No folder: left out, said in the run's detail, and no alert.
    said, shown = night(0)
    assert "njt-bus: no file saved by hand that can be read; left out" in said
    assert "mcat" in shown and not shown & set(NJT)
    assert "NJ TRANSIT" not in (transit.schedule_alert(path, TODAY) or "")

    # Saved: in, with the owner told three weeks before it ends, not one, to save another.
    saved.mkdir()
    file = saved / "njt-bus-gtfs.zip"
    file.write_bytes(feed(date(2026, 1, 1), date(2027, 1, 31), "551"))
    said, shown = night(1)
    assert "njt-bus" not in said and "njt-bus" in shown
    assert "NJ TRANSIT" not in (transit.schedule_alert(path, date(2027, 1, 10)) or "")
    alert = transit.schedule_alert(path, date(2027, 1, 12))
    assert "NJ TRANSIT Bus's timetable runs out on 2027-01-31, 20 day(s) left;" in alert
    assert "save a new njt-bus-gtfs.zip by hand once its agency has posted one" in alert

    # An older file, a broken one and none each keep what is held.
    older = feed(date(2026, 1, 1), date(2026, 12, 28), "551")
    for body, why in (
        (older, "sooner than the one held"),
        (b"<html>", "could not be built"),
        (None, "no file saved by hand"),
    ):
        file.write_bytes(body) if body else file.unlink()
        said, shown = night(2)
        line = next(s for s in said.split(" | ") if s.startswith("njt-bus:"))
        assert why in line and "kept the one held, to 2027-01-31" in line
        assert "njt-bus" in shown

    assert not [s for s in agencies.given if s.startswith("njt")], "never fetched"


@db
def test_one_file_saved_by_hand_gives_each_of_its_systems(agencies, monkeypatch, settings) -> None:
    settings.COVERAGE_AREAS = [*settings.COVERAGE_AREAS, "pennsylvania-south-jersey"]
    settings.TRANSIT_SAVED_DIR.mkdir()
    agencies.zips = {"mcat": feed(date(2026, 1, 1), date(2027, 6, 1))}
    # One light-rail route: the River LINE's, and neither railroad's.
    (settings.TRANSIT_SAVED_DIR / "njt-rail-gtfs.zip").write_bytes(
        feed(date(2026, 1, 1), date(2027, 6, 1), "Riverline Light Rail", kind=0)
    )
    on(monkeypatch, TODAY)
    transit_refresh.refresh()

    schedule = transit.load(settings.TRANSIT_SCHEDULE_PATH, TODAY)
    assert ids(schedule) & set(NJT) == {"njt-river-line"}
    # Its one line has its system's name, so a trip and its bike ban say it once.
    river = next(s for s in schedule.systems if s.id == "njt-river-line")
    assert {p.route for p in schedule.patterns if p.system == river.index} == {river.name}


@db
def test_a_rail_file_saved_under_the_bus_files_name_never_shows_as_buses(
    agencies, monkeypatch, settings
) -> None:
    settings.COVERAGE_AREAS = [*settings.COVERAGE_AREAS, "pennsylvania-south-jersey"]
    settings.TRANSIT_SAVED_DIR.mkdir()
    agencies.zips = {"mcat": feed(date(2026, 1, 1), date(2027, 6, 1))}
    (settings.TRANSIT_SAVED_DIR / "njt-bus-gtfs.zip").write_bytes(
        feed(date(2026, 1, 1), date(2027, 6, 1), "NEC", kind=2)
    )
    on(monkeypatch, TODAY)
    said = transit_refresh.refresh()

    assert "njt-bus: " in said
    assert not ids(transit.load(settings.TRANSIT_SCHEDULE_PATH, TODAY)) & set(NJT)


@db
def test_a_file_saved_by_hand_does_not_hide_that_nothing_could_be_fetched(
    agencies, monkeypatch, settings
) -> None:
    settings.COVERAGE_AREAS = [*settings.COVERAGE_AREAS, "pennsylvania-south-jersey"]
    settings.TRANSIT_SAVED_DIR.mkdir()
    (settings.TRANSIT_SAVED_DIR / "njt-bus-gtfs.zip").write_bytes(
        feed(date(2026, 1, 1), date(2027, 6, 1))
    )
    on(monkeypatch, TODAY)
    with pytest.raises(transit_refresh.NothingFetched, match="outbound"):
        transit_refresh.refresh()
    assert "njt-bus" in ids(transit.load(settings.TRANSIT_SCHEDULE_PATH, TODAY))


# --- the refresh ---------------------------------------------------------------------------


@db
def test_a_refresh_brings_in_a_new_agency_and_updates_the_old_ones(
    agencies, monkeypatch, settings
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    install(path, {"mcat": feed(date(2026, 1, 1), date(2027, 1, 20), "old")}, TODAY)
    agencies.zips = {
        "mcat": feed(date(2026, 1, 1), date(2027, 6, 1), "new"),
        "collier-cat": feed(date(2026, 1, 1), date(2027, 5, 1)),
    }
    on(monkeypatch, TODAY)
    detail = transit_refresh.refresh_if_due()
    assert detail.startswith(f"2 of {len(LISTED)} timetables fetched | ")

    schedule = transit.load(path, TODAY)
    assert ids(schedule) == {"mcat", "collier-cat", "wmata-rail"}  # Metro on its typical one
    assert {p.route for p in schedule.patterns if schedule.systems[p.system].id == "mcat"} == {
        "new"
    }
    assert runs_on(schedule, "collier-cat", date(2027, 5, 1))
    assert schedule.stop_by_id(0, "a").name == "A St"
    assert outcome("collier-cat") == {
        "from": "feed", "why": "", "fetched": True, "ends": "2027-05-01",
    }  # fmt: skip

    # Two nights later there is nothing to do; on the third it is fetched again.
    for days, due in ((1, False), (2, False), (3, True)):
        on(monkeypatch, TODAY + timedelta(days=days))
        assert transit_refresh.refresh_if_due().startswith("not due") is not due


GOOD = feed(date(2026, 1, 1), date(2027, 6, 1))
MANGLED = feed(date(2026, 1, 1), date(2027, 6, 1), times="trip_id,stop_id\nt0,a\n")
EMPTY = feed(date(2026, 1, 1), date(2027, 6, 1), trips=0)
ENDED = feed(date(2025, 1, 1), date(2026, 12, 1))


@db
@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ("HTTP 403", "HTTP 403"),
        ("not a zip (an error page?)", "not a zip (an error page?)"),
        (MANGLED, "it could not be built"),
        (EMPTY, "the feed has no trips"),
        (ENDED, "the feed has no trips"),
        (feed(date(2026, 1, 1), TODAY - timedelta(days=1)), "its feed has no trips"),
        (feed(date(2027, 1, 10), date(2027, 9, 1)), "its next timetable starts 2027-01-10"),
        (feed(date(2026, 1, 1), date(2026, 12, 30)), "its feed ends 2026-12-30"),
    ],
)
def test_an_agency_is_kept_when_its_feed_is_not_usable(
    agencies, monkeypatch, settings, answer, why
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    held = feed(date(2026, 1, 1), date(2027, 1, 20), "held")
    install(path, {"mcat": held, "marc": held}, date(2026, 12, 18))
    before = transit.load(path, TODAY)
    agencies.zips = {"mcat": answer, "breeze": GOOD}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()

    schedule = transit.load(path, TODAY)
    assert schedule is not before and schedule.start == TODAY - timedelta(days=1)
    assert ids(schedule) == ids(before) | {"breeze"}
    assert outcome("mcat")["from"] == "held" and why in outcome("mcat")["why"]
    mcat = next(s for s in schedule.systems if s.id == "mcat")
    assert mcat.last_day == date(2027, 1, 20)
    # The held days moved with the window: every day to its end, and none past it.
    for day in (TODAY, date(2027, 1, 20)):
        assert runs_on(schedule, "mcat", day)
    assert not runs_on(schedule, "mcat", date(2027, 1, 21))
    route = next(p for p in schedule.patterns if p.system == mcat.index)
    was = next(p for p in before.patterns if before.systems[p.system].id == "mcat")
    assert route.route == "held" and route.runs == was.runs
    assert list(route.trips.values()) == list(was.trips.values())
    assert [schedule.stops[i].name for i in route.stops] == ["A St", "B St"]


@db
def test_a_kept_agency_runs_to_its_feeds_end_and_is_never_closed_for_want_of_days(
    agencies, monkeypatch, settings
) -> None:
    """An agency fetched once and never again keeps its service for as long as its own feed ran;
    one known only from a file of 45 days is "not covered" after them, not "no service"."""
    path = settings.TRANSIT_SCHEDULE_PATH
    long = feed(date(2026, 1, 1), date(2027, 11, 1))
    install(path, {"marc": long}, date(2026, 12, 18))  # to 2027-01-31
    agencies.zips = {"mcat": long, "breeze": long}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    agencies.zips = {"breeze": long}
    for day in (date(2027, 1, 20), date(2027, 3, 1), date(2027, 10, 30)):
        on(monkeypatch, day)
        transit_refresh.refresh()
        schedule = transit.load(path, day)
        assert runs_on(schedule, "mcat", day), day
        if day > date(2027, 1, 31):
            assert "marc" not in ids(schedule)
            assert "ends January 31, 2027" in schedule.note
    assert outcome("mcat")["ends"] == "2027-11-01"


@db
def test_an_agency_only_the_older_copy_has_is_kept(agencies, monkeypatch, settings) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    agencies.zips = {"mcat": GOOD}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    # A file built by hand since, without it.
    install(path, {"marc": GOOD}, TODAY, built="2027-12-31T00:00:00+00:00")
    agencies.zips = {"breeze": GOOD}
    transit_refresh.refresh()
    assert {s["id"] for s in LISTED if outcome(s["id"])["from"] != "none"} == {
        "mcat",
        "marc",
        "breeze",
    }


@db
def test_the_committed_copy_is_used_where_the_site_refuses_and_it_runs_longer(
    agencies, monkeypatch, settings, tmp_path
) -> None:
    seeds = tmp_path / "seeds"
    seeds.mkdir()
    (seeds / FILE_OF["leetran"]).write_bytes(feed(date(2026, 1, 1), date(2027, 4, 21), "seed"))
    monkeypatch.setattr(transit_refresh, "SEEDS", seeds)
    agencies.zips = {"mcat": GOOD}
    on(monkeypatch, TODAY)

    def route() -> str:
        schedule = transit.load(settings.TRANSIT_SCHEDULE_PATH, TODAY)
        at = next(s.index for s in schedule.systems if s.id == "leetran")
        return next(p.route for p in schedule.patterns if p.system == at)

    transit_refresh.refresh()
    assert (outcome("leetran")["from"], outcome("leetran")["why"]) == ("seed", "HTTP 403")
    assert route() == "seed"
    # The site answers: its own feed. It refuses again: what was fetched runs longer, so it stays.
    agencies.zips["leetran"] = feed(date(2026, 1, 1), date(2027, 9, 1), "fetched")
    transit_refresh.refresh()
    del agencies.zips["leetran"]
    transit_refresh.refresh()
    monkeypatch.setattr(transit, "_stored_seen", None)
    assert outcome("leetran")["from"] == "held" and route() == "fetched"


@db
def test_a_night_with_nothing_fetched_keeps_everything_and_is_tried_again(
    agencies, monkeypatch, settings
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    install(path, {"mcat": GOOD}, date(2026, 12, 18))
    on(monkeypatch, TODAY)
    for _night in range(2):  # the second is due all the same
        with pytest.raises(transit_refresh.NothingFetched, match="outbound"):
            transit_refresh.refresh_if_due()
    assert runs_on(transit.load(path, TODAY), "mcat", TODAY)


@db
def test_the_feeds_a_refresh_had_no_time_for_go_first_in_the_next(
    agencies, monkeypatch, settings
) -> None:
    monkeypatch.setattr(transit_refresh, "FETCHES_AT_ONCE", 1)
    held = {"mcat": feed(date(2026, 1, 1), date(2027, 6, 1))}
    install(settings.TRANSIT_SCHEDULE_PATH, held, TODAY)
    on(monkeypatch, TODAY)
    with monkeypatch.context() as patch:
        patch.setattr(transit_refresh, "BUDGET_S", -1)
        with pytest.raises(transit_refresh.NothingFetched):
            transit_refresh.refresh()
    assert not agencies.given and outcome("mcat")["from"] == "held"
    # As if the last refresh had reached all but two.
    row = BikeshareFeedCache.objects.get(key=transit_refresh.STATUS_KEY)
    for system, was in row.payload["feeds"].items():
        assert was["why"] in (transit_refresh.NOT_REACHED, "no WMATA_API_KEY")
        if system not in ("mcat", "breeze"):
            was["why"] = "HTTP 403"
    row.save()
    with pytest.raises(transit_refresh.NothingFetched):
        transit_refresh.refresh()
    assert set(list(agencies.given)[:2]) == {"mcat", "breeze"}
    assert len(agencies.given) > 40


@db
def test_wmatas_key_goes_to_its_own_fetch_and_nowhere_else(
    agencies, monkeypatch, caplog, tmp_path
) -> None:
    on(monkeypatch, TODAY)
    agencies.zips = {"mcat": GOOD}
    transit_refresh.refresh()
    assert "wmata-bus" not in agencies.given and outcome("wmata-bus")["why"] == "no WMATA_API_KEY"

    secret = "0123456789abcdef-not-a-real-key"
    monkeypatch.setenv("WMATA_API_KEY", secret)
    monkeypatch.setenv("PGPASSWORD", "a-password")
    with caplog.at_level(logging.DEBUG):
        detail = transit_refresh.refresh()
    assert agencies.given["wmata-bus"] == {"WMATA_API_KEY": secret}
    assert not any(v for k, v in agencies.given.items() if not k.startswith("wmata"))
    kept = json.dumps(list(BikeshareFeedCache.objects.values_list("payload", flat=True)))
    assert secret not in kept + caplog.text + detail
    # And no script is given the worker's own environment.
    said = tmp_path / "environment"
    script = tmp_path / "script.py"
    script.write_text(f"import os; open({str(said)!r}, 'w').write(repr(dict(os.environ)))")
    assert agencies.real(script, timeout=20) is None
    assert secret not in said.read_text() and "a-password" not in said.read_text()


def test_why_a_script_failed_is_its_last_words(tmp_path, monkeypatch) -> None:
    script = tmp_path / "script.py"
    script.write_text(
        "import sys, time\nsys.stderr.write(sys.argv[1])\n"
        "time.sleep(float(sys.argv[2]))\nsys.exit(3)"
    )
    said = "leetran: https://example.test/GTFS-ZIP: HTTP 403\n"
    assert transit_refresh._run(script, said, 0, timeout=20) == "HTTP 403"
    assert transit_refresh._run(script, "", 9, timeout=0.5).startswith("no answer in")


# --- which copy is read --------------------------------------------------------------------


@pytest.fixture
def both(agencies, monkeypatch, settings) -> Path:
    """A schedule in the database (route "stored") and, not yet, a file."""
    agencies.zips = {"mcat": feed(date(2026, 1, 1), date(2027, 6, 1), "stored")}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    return settings.TRANSIT_SCHEDULE_PATH


def route_read(path: Path) -> str:
    return next(p.route for p in transit.load(path, TODAY).patterns)


@db
def test_the_later_built_copy_is_read(both, monkeypatch) -> None:
    assert route_read(both) == "stored"
    install(both, {"mcat": GOOD}, TODAY, built="2026-12-01T00:00:00-05:00")
    assert route_read(both) == "stored"
    install(both, {"mcat": GOOD}, TODAY, built="2099-12-01T00:00:00-05:00")
    assert route_read(both) == "10"


@db
def test_a_broken_stored_copy_gives_way_to_the_file(both, monkeypatch) -> None:
    for payload in ({"gzip": "bm90IGd6aXA="}, {"gzip": "%"}, {}, None):
        BikeshareFeedCache.objects.filter(key=transit_refresh.SCHEDULE_KEY).update(
            payload=payload, fetched_at=timezone.now()
        )
        monkeypatch.setattr(transit, "_stored_seen", None)
        monkeypatch.setattr(transit, "_broken", {})
        both.unlink(missing_ok=True)
        assert ids(transit.load(both, TODAY)) == {"wmata-rail"}  # no file: Metro's typical one
        assert "broken" in transit.schedule_alert(both, TODAY)
        install(both, {"mcat": GOOD}, TODAY)
        assert route_read(both) == "10"


@db
def test_a_request_asks_the_database_one_small_question_a_minute(
    both, monkeypatch, django_assert_num_queries
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(transit.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(transit, "_loaded", None)
    first = transit.load(both, TODAY)
    with django_assert_num_queries(0):
        assert transit.load(both, TODAY) is first
    clock[0] += transit.STORED_CHECK_S + 1
    with django_assert_num_queries(1) as asked:
        assert transit.load(both, TODAY) is first
    assert "payload" not in asked.captured_queries[0]["sql"]

    # The database stops answering: what is held stays.
    def down():
        raise DatabaseError("gone")

    monkeypatch.setattr(transit_refresh, "stored_built", down)
    clock[0] += transit.STORED_CHECK_S + 1
    assert transit.load(both, TODAY) is first


def stored_body() -> bytes:
    return transit_refresh.stored()[1].read()


def store(body: bytes, monkeypatch) -> None:
    """`body` in the stored row, and nothing known of the one before it."""
    store_gzip(gzip.compress(body))
    monkeypatch.setattr(transit, "_stored_seen", None)
    monkeypatch.setattr(transit, "_loaded", None)
    monkeypatch.setattr(transit, "_broken", {})


def store_gzip(zipped: bytes) -> None:
    BikeshareFeedCache.objects.filter(key=transit_refresh.SCHEDULE_KEY).update(
        payload={"gzip": base64.b64encode(zipped).decode()}, fetched_at=timezone.now()
    )


@db
def test_the_build_and_the_merge_write_stops_then_patterns_last(both) -> None:
    """The api reads the schedule in that order (core.transit._one_at_a_time): a key between them
    or after them would be skipped with no word."""
    docs = [json.loads(stored_body()), build.build({}, TODAY)[0]]
    assert [list(doc)[-2:] for doc in docs] == [["stops", "patterns"]] * 2


@db
def test_a_schedule_is_read_the_same_a_row_at_a_time_as_whole(both, monkeypatch) -> None:
    doc = json.loads(stored_body())
    assert len(doc["stops"]) == 2 and doc["patterns"]
    doc["stops"][0]["name"] = "patterns"
    doc["stops"][1]["name"] = '"patterns":'
    for written in (
        json.dumps(doc),
        json.dumps(doc, separators=(",", ":")),
        json.dumps(doc, indent=1),
    ):
        for piece in (7, 256 * 1024):
            monkeypatch.setattr(transit, "_PIECE", piece)
            assert transit.parse_json(io.BytesIO(written.encode())) == transit.parse(doc)


@db
def test_the_alert_reads_only_the_stored_schedules_dates(both, monkeypatch) -> None:
    store(stored_body(), monkeypatch)
    monkeypatch.setattr(transit, "Pattern", None)
    monkeypatch.setattr(transit, "Stop", None)
    assert transit.schedule_alert(both, TODAY) is None
    assert "MCAT" in transit.schedule_alert(both, date(2027, 5, 30))
    assert transit._loaded is None


@db
@pytest.mark.parametrize(
    ("name", "value"),
    [("schema", 1), ("bands", []), ("systems", None), ("start", "soon"), ("days", 3)],
)
def test_the_alert_says_when_the_stored_schedule_is_not_this_codes(
    both, monkeypatch, name, value
) -> None:
    store(json.dumps({**json.loads(stored_body()), name: value}).encode(), monkeypatch)
    assert "could not be read" in transit.schedule_alert(both, TODAY)
    # The file, where there is one, is what is read then: its own dates are the ones told.
    install(both, {"mcat": GOOD}, TODAY)
    assert transit.schedule_alert(both, TODAY) is None
    assert "runs out on" in transit.schedule_alert(both, TODAY + timedelta(days=40))


def damaged(body: bytes) -> bytes:
    """A schedule whose dates are fine and whose first pattern's run times are not."""
    doc = json.loads(body)
    doc["patterns"][0]["runs"] = [[0]] * len(transit.BANDS)
    return json.dumps(doc).encode()


@db
def test_an_installed_file_with_damaged_patterns_is_still_alerted(
    monkeypatch, settings, agencies
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    install(path, {"mcat": GOOD}, TODAY)
    monkeypatch.setattr(transit, "_stored_seen", None)
    assert transit.schedule_alert(path, TODAY) is None
    path.write_bytes(damaged(path.read_bytes()))
    assert "run times do not match" in transit.schedule_alert(path, TODAY)


@db
def test_a_schedule_the_api_could_not_read_is_never_stored(both, monkeypatch, tmp_path) -> None:
    kept = stored_body()
    joined = merge.joined

    def bad(*args):
        doc = json.loads(json.dumps(joined(*args)))
        return json.loads(damaged(json.dumps(doc).encode())) if doc["patterns"] else doc

    (tmp_path / "mcat.json").write_bytes(kept)
    args = [str(tmp_path), "--date", TODAY.isoformat()]
    monkeypatch.setattr(merge, "joined", bad)
    with pytest.raises(transit.Unavailable):
        merge.main(args)
    assert not (tmp_path / "schedule.json.gz").exists()
    monkeypatch.setattr(merge, "joined", joined)
    assert merge.main(args) == 0


@db
def test_a_damaged_held_schedule_is_replaced_by_the_next_refresh(both, monkeypatch) -> None:
    store(damaged(stored_body()), monkeypatch)
    transit_refresh.refresh()
    monkeypatch.setattr(transit, "_stored_seen", None)
    assert route_read(both) == "stored"


# --- a timetable posted before it starts -----------------------------------------------------


def with_nan(body: bytes, system: str) -> bytes:
    """A schedule with one of `system`'s stops at latitude NaN."""
    doc = json.loads(body)
    at = next(i for i, s in enumerate(doc["systems"]) if s["id"] == system)
    next(s for s in doc["stops"] if s["system"] == at)["point"][1] = math.nan
    return json.dumps(doc).encode()


@pytest.fixture
def three(agencies, monkeypatch, settings) -> Path:
    """MARC, MCAT and VRE stored; since then VRE's and MCAT's feeds are down."""
    agencies.zips = {"marc": GOOD, "mcat": GOOD, "vre": GOOD}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    agencies.zips = {"marc": GOOD}
    return settings.TRANSIT_SCHEDULE_PATH


@db
def test_one_damaged_held_timetable_costs_its_own_agency_alone(three, monkeypatch, caplog) -> None:
    store(with_nan(stored_body(), "mcat"), monkeypatch)
    detail = transit_refresh.refresh()
    monkeypatch.setattr(transit, "_stored_seen", None)
    assert ids(transit.load(three, TODAY)) == {"wmata-rail", "marc", "vre"}
    assert outcome("vre")["from"] == "held" and outcome("mcat")["from"] == "none"
    said = "held.json could not be read for mcat: ValueError"
    assert said in detail and said in caplog.text
    assert "read for vre" not in detail


@db
def test_a_damaged_held_timetable_gives_way_to_the_older_copys(three, monkeypatch) -> None:
    install(three, {"mcat": GOOD}, TODAY, built="2026-12-01T00:00:00-05:00")
    store(with_nan(stored_body(), "mcat"), monkeypatch)
    transit_refresh.refresh()
    monkeypatch.setattr(transit, "_stored_seen", None)
    assert ids(transit.load(three, TODAY)) == {"wmata-rail", "marc", "mcat", "vre"}


@db
def test_a_held_schedule_that_is_no_schedule_is_said(three, monkeypatch) -> None:
    store(b"[", monkeypatch)
    assert "held.json could not be read for every agency: " in transit_refresh.refresh()
    assert outcome("marc")["from"] == "feed" and outcome("vre")["from"] == "none"


@pytest.mark.parametrize(
    "error",
    [MemoryError(), OSError(errno.ENOSPC, "No space left on device")],
    ids=["memory", "disk"],
)
@pytest.mark.parametrize("name", ["read", "transit.parse", "spread", "gathered"])
def test_a_merge_out_of_memory_fails_and_drops_no_agency(
    tmp_path, monkeypatch, name, error
) -> None:
    install(tmp_path / "held.json", {"mcat": GOOD}, TODAY)

    def full(*args):
        raise error

    monkeypatch.setattr(f"merge_transit_schedule.{name}", full)
    with pytest.raises(type(error)):
        merge.main([str(tmp_path), "--date", TODAY.isoformat()])
    assert not (tmp_path / "schedule.json.gz").exists()


@db
def test_a_damaged_gzip_held_gives_way_to_the_older_copy(three, monkeypatch, caplog) -> None:
    """Damage in what is held is no failure of the run, though gzip's error for it is an OSError."""
    install(three, {"mcat": GOOD}, TODAY, built="2026-12-01T00:00:00-05:00")
    whole = gzip.compress(stored_body())
    for damaged in (b"PK" + whole[2:], whole[:-8] + bytes(8), whole[: len(whole) // 2]):
        store_gzip(damaged)
        monkeypatch.setattr(transit, "_stored_seen", None)
        caplog.clear()
        transit_refresh.refresh()
        assert "the stored transit schedule is broken" in caplog.text
        assert outcome("mcat")["from"] == "held" and outcome("marc")["from"] == "feed"


def test_a_held_file_that_is_still_zipped_is_said_and_the_others_are_kept(tmp_path) -> None:
    install(tmp_path / "held-older.json", {"mcat": GOOD}, TODAY)
    (tmp_path / "held.json").write_bytes(gzip.compress(b"{}"))
    assert merge.main([str(tmp_path), "--date", TODAY.isoformat()]) == 0
    said = json.loads((tmp_path / "outcome.json").read_text())
    assert said["feeds"]["mcat"]["from"] == "held"
    assert said["unread"][0].startswith("held.json could not be read for every agency: ")


def test_a_schedule_written_an_agency_at_a_time_is_the_whole_one(tmp_path) -> None:
    feeds = {"mcat": GOOD, "vre": feed(date(2026, 1, 1), date(2027, 1, 20), "V", trips=7)}
    pieces = []
    for system in feeds:
        install(tmp_path / f"{system}.json", {system: feeds[system]}, TODAY)
        pieces += [p for _id, p in merge.read(tmp_path / f"{system}.json", TODAY, tmp_path)]
    built = datetime.now(UTC)
    new = merge.Schedule(tmp_path, TODAY, built)
    for piece in pieces:
        new.add({**piece, "patterns": [dict(p) for p in piece["patterns"]]})
    new.finish(tmp_path / "new.gz")
    new.close()
    whole = json.dumps(merge.joined(pieces, TODAY, built), separators=(",", ":"))
    assert gzip.decompress((tmp_path / "new.gz").read_bytes()).decode() == whole
    assert len(json.loads(whole)["systems"]) == 2


@db
def test_a_stored_schedule_cut_short_is_not_used(both, monkeypatch) -> None:
    whole = gzip.compress(stored_body())
    # One whose rows end well before the file does, so its end is read for its sum alone.
    long = gzip.compress(stored_body() + b" " * 4 * transit._PIECE)
    install(both, {"mcat": GOOD}, TODAY, built="2026-12-01T00:00:00-05:00")
    # Cut in its rows, and in the sum at its end alone; and with another sum.
    for cut in (whole[: len(whole) // 2], whole[:-6], long[:-6], long[:-8] + bytes(8)):
        store(b"", monkeypatch)
        store_gzip(cut)
        monkeypatch.setattr(transit, "_loaded", None)
        monkeypatch.setattr(transit, "_stored_seen", None)
        assert transit._read(both) is not None
        assert transit._loaded[0][0] == "file"


def system_ids(schedule) -> list[str]:
    return [s.id for s in schedule.systems if s.id != "wmata-rail"]


def route_on(path: Path, system: str, day: date) -> str | None:
    """The route `system` runs on `day` as the api reads it; None where it is not covered."""
    schedule = transit.load(path, day)
    assert len(ids(schedule)) == len(schedule.systems), "one timetable a system"
    at = next((s.index for s in schedule.systems if s.id == system), None)
    if at is None:
        return None
    assert runs_on(schedule, system, day), f"{system} reads as closed on {day}"
    return next(p.route for p in schedule.patterns if p.system == at)


@db
@pytest.mark.parametrize("later", [1, 3, 12])
def test_a_timetable_posted_early_takes_over_on_its_first_day_with_no_gap(
    agencies, monkeypatch, settings, later
) -> None:
    """The held one ends the day before the next one starts, and no refresh runs between."""
    path = settings.TRANSIT_SCHEDULE_PATH
    starts = TODAY + timedelta(days=later)
    install(path, {"vre": feed(date(2026, 1, 1), starts - timedelta(days=1), "old")}, TODAY)
    agencies.zips = {"vre": feed(starts, date(2027, 9, 1), "new")}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    assert outcome("vre")["from"] == "held"
    assert outcome("vre")["ends"] == (starts - timedelta(days=1)).isoformat()
    # The site then stops answering: what was fetched once is enough.
    agencies.zips = {"breeze": GOOD}
    for refreshed in (0, 1, later, later + 1, later + 3):
        on(monkeypatch, TODAY + timedelta(days=refreshed))
        transit_refresh.refresh()
        for ahead in range(20):
            day = TODAY + timedelta(days=refreshed + ahead)
            assert route_on(path, "vre", day) == ("old" if day < starts else "new"), day
            assert transit.load(path, day).note == ""
        assert "VRE" not in (transit.schedule_alert(path, TODAY + timedelta(days=refreshed)) or "")


@db
def test_an_agency_whose_only_timetable_has_not_started_is_not_covered_until_it_does(
    agencies, monkeypatch, settings
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    starts = TODAY + timedelta(days=2)
    agencies.zips = {"vre": feed(starts, date(2027, 9, 1), "new"), "breeze": GOOD}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    assert route_on(path, "vre", TODAY) is None and "vre" in ids(transit.load(path, starts))
    assert route_on(path, "vre", starts) == "new"


@db
def test_a_feed_made_anew_each_day_is_taken_at_once(agencies, monkeypatch, settings) -> None:
    """Collier's starts on the day it is fetched: one timetable, not two, after every refresh."""
    for day in (TODAY, TODAY + timedelta(days=3)):
        agencies.zips = {"collier-cat": feed(day, day + timedelta(days=30))}
        on(monkeypatch, day)
        transit_refresh.refresh()
        assert outcome("collier-cat")["from"] == "feed"
        assert system_ids(transit._read(settings.TRANSIT_SCHEDULE_PATH)) == ["collier-cat"]


@db
def test_a_file_with_no_first_day_is_read_and_kept_as_before(
    agencies, monkeypatch, settings
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    install(path, {"vre": feed(date(2026, 1, 1), date(2027, 1, 20), "old")}, TODAY)
    doc = json.loads(path.read_text())
    del doc["systems"][0]["first_day"]
    path.write_text(json.dumps(doc))
    assert route_on(path, "vre", TODAY) == "old"
    agencies.zips = {"vre": feed(date(2027, 1, 10), date(2027, 9, 1), "new")}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    assert route_on(path, "vre", date(2027, 1, 9)) == "old"
    assert route_on(path, "vre", date(2027, 1, 10)) == "new"


def test_the_first_day_is_the_service_not_a_lone_special_day() -> None:
    weekdays = {
        day: 40 for n in range(60) if (day := date(2027, 1, 4) + timedelta(days=n)).weekday() < 5
    }
    assert build.first_service_day({date(2026, 11, 26): 2, **weekdays}) == date(2027, 1, 4)
    # A light first week is service all the same.
    light = {day: 2 if day < date(2027, 1, 18) else n for day, n in weekdays.items()}
    assert build.first_service_day(light) == date(2027, 1, 4)
    assert build.first_service_day({}) is None


# --- a feed with far fewer trips ---------------------------------------------------------------


@db
def test_a_feed_that_lost_most_of_its_trips_waits_and_is_then_taken(
    agencies, monkeypatch, settings
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    install(path, {"mcat": feed(date(2026, 1, 1), date(2027, 6, 1), "all", trips=12)}, TODAY)
    cut = feed(date(2026, 1, 1), date(2027, 6, 1), "cut", trips=5)
    for days, answer, came in (
        (0, cut, "held"), (3, cut, "held"), (6, cut, "feed"), (9, cut, "feed"),
    ):  # fmt: skip
        agencies.zips = {"mcat": answer, "breeze": GOOD}
        on(monkeypatch, TODAY + timedelta(days=days))
        transit_refresh.refresh()
        assert outcome("mcat")["from"] == came, days
        assert ("under half the trips" in outcome("mcat")["why"]) is (came == "held")
        day = TODAY + timedelta(days=days)
        assert route_on(path, "mcat", day) == ("all" if came == "held" else "cut")
    assert "fewer_since" not in outcome("mcat")


@db
def test_a_feed_that_recovers_starts_the_wait_again(agencies, monkeypatch, settings) -> None:
    span = date(2026, 1, 1), date(2027, 6, 1)
    install(settings.TRANSIT_SCHEDULE_PATH, {"mcat": feed(*span, trips=12)}, TODAY)
    cut, whole = feed(*span, trips=5), feed(*span, trips=12)
    for days, answer, came in ((0, cut, "held"), (3, whole, "feed"), (6, cut, "held")):
        agencies.zips = {"mcat": answer}
        on(monkeypatch, TODAY + timedelta(days=days))
        transit_refresh.refresh()
        assert outcome("mcat")["from"] == came, days


def piece(bits: str, count: int = 10, **system) -> dict:
    return {
        "system": system,
        "services": [bits.ljust(merge.DAYS, "0")],
        "stops": [],
        "patterns": [{"stops": [], "trips": {0: [0] * count}}],
    }


def test_holidays_and_a_held_timetable_about_to_end_are_not_a_cut() -> None:
    held = piece("1" * 60)
    few = piece("1" * 60, count=4)
    assert merge.far_fewer(few, [held], TODAY)
    assert not merge.far_fewer(piece("1" * 60, count=5), [held], TODAY)
    # Four of the days are holidays that only the new feed knows.
    assert not merge.far_fewer(piece("1" * 3 + "0011111" + "00" + "1" * 48), [held], TODAY)
    # The held one ends in nine days, so there is too little to compare.
    ends = (TODAY + timedelta(days=9)).isoformat()
    assert not merge.far_fewer(few, [piece("1" * 10, last_day=ends)], TODAY)


# --- limits --------------------------------------------------------------------------------------


@db
def test_a_feed_over_a_limit_costs_its_own_agency_alone(
    agencies, monkeypatch, settings, tmp_path
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    install(path, {"mcat": feed(date(2026, 1, 1), date(2027, 6, 1), "held")}, TODAY)
    big = io.BytesIO(GOOD)
    with zipfile.ZipFile(big, "a", zipfile.ZIP_DEFLATED) as out, out.open("shapes.txt", "w") as f:
        for _mb in range(build.MAX_UNZIPPED // 10**6 + 1):
            f.write(bytes(10**6))
    assert len(big.getvalue()) < 2_000_000
    agencies.zips = {"mcat": big.getvalue(), "breeze": GOOD}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    assert outcome("mcat")["why"].startswith("it could not be built: it unzips to 1001 MB")
    assert route_on(path, "mcat", TODAY) == "held" and outcome("breeze")["from"] == "feed"


def test_a_file_longer_than_its_header_says_is_not_read_past_it(tmp_path) -> None:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("stops.txt", b"x" * 5_000_000)
    true, said = (n.to_bytes(4, "little") for n in (5_000_000, 100))
    lying = tmp_path / "lying.zip"
    lying.write_bytes(body.getvalue().replace(true, said))
    with build.open_feed(lying) as opened, opened.open("stops.txt") as raw:
        with pytest.raises(zipfile.BadZipFile):
            while part := raw.read(1000):
                assert len(part) <= 100


def test_a_script_cannot_take_more_than_its_memory(tmp_path) -> None:
    script = tmp_path / "script.py"
    script.write_text("import sys\nbytearray(int(sys.argv[1]))\n")
    assert transit_refresh._run(script, 400 * 1024**2, timeout=20) is None
    assert transit_refresh._run(script, transit_refresh.MEMORY_BYTES, timeout=20) == "MemoryError"


def test_a_build_holds_its_stop_times_as_numbers(tmp_path) -> None:
    """Metrobus' 2.5 million stop times took 474 MB as Python objects, 178 MB as numbers."""
    trips, stops = 150, 200
    rows = [
        f"t{t},{6 + s // 60:02}:{s % 60:02}:{t % 60:02},{'ab'[s % 2]},{s},{s * 100.5}"
        for t in range(trips)
        for s in range(stops)
    ]
    head = "trip_id,departure_time,stop_id,stop_sequence,shape_dist_traveled"
    zipped = tmp_path / "feed.zip"
    span = date(2026, 1, 1), date(2027, 6, 1)
    zipped.write_bytes(feed(*span, trips=trips, times="\n".join([head, *rows])))
    tracemalloc.start()
    try:
        doc, _report = build.build({"mcat": zipped}, TODAY)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert len(doc["patterns"][0]["stops"]) == stops
    assert peak / len(rows) < 140, "bytes a stop time"


# --- the stored rows -----------------------------------------------------------------------------


@db
@pytest.mark.parametrize("lost", [transit_refresh.SCHEDULE_KEY, transit_refresh.STATUS_KEY])
def test_a_missing_row_as_after_a_restore_makes_the_refresh_due(
    agencies, monkeypatch, lost
) -> None:
    agencies.zips = {"mcat": GOOD}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()
    assert transit_refresh.refresh_if_due().startswith("not due")
    BikeshareFeedCache.objects.filter(key=lost).delete()
    assert not transit_refresh.refresh_if_due().startswith("not due")
    assert BikeshareFeedCache.objects.filter(key=lost).exists()


@db
def test_a_file_built_by_a_clock_that_is_ahead_does_not_hide_the_refresh(
    agencies, monkeypatch, settings
) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    span = date(2026, 1, 1), date(2027, 6, 1)
    install(path, {"mcat": feed(*span, "file")}, TODAY, built="2031-01-01T00:00:00-05:00")
    for route in ("first", "second"):
        agencies.zips = {"mcat": feed(*span, route)}
        on(monkeypatch, TODAY)
        transit_refresh.refresh()
        assert route_on(path, "mcat", TODAY) == route
    assert transit_refresh.stored_built().year == 2031


def test_a_calendar_to_the_year_9999_is_counted_for_a_few_years(tmp_path) -> None:
    zipped = tmp_path / "feed.zip"
    zipped.write_bytes(feed(date(1900, 1, 1), date(9999, 12, 31)))
    doc, _report = build.build({"mcat": zipped}, TODAY)
    (system,) = doc["systems"]
    assert system["first_day"] == (TODAY - build.COUNTED).isoformat()
    assert system["last_day"] == (TODAY + build.COUNTED).isoformat()


# --- the alert -----------------------------------------------------------------------------


@db
def test_the_alert_names_the_agency_its_end_and_why(agencies, monkeypatch, settings) -> None:
    path = settings.TRANSIT_SCHEDULE_PATH
    ends = feed(date(2026, 1, 1), date(2027, 1, 20))
    install(path, {"leetran": ends, "mcat": ends}, TODAY)
    agencies.zips = {"mcat": ends, "breeze": GOOD}
    on(monkeypatch, TODAY)
    transit_refresh.refresh()

    def lines(day: date) -> list[str]:
        return (transit.schedule_alert(path, day) or "").splitlines()

    end = date(2027, 1, 20)
    # Three weeks ahead where the feed cannot be fetched, a week where it can.
    assert lines(end - timedelta(days=21)) == []
    (refused,) = lines(end - timedelta(days=19))
    assert refused.startswith(
        "transit: LeeTran's timetable runs out on 2027-01-20, 20 day(s) left; its feed was not"
        " fetched: HTTP 403"
    )
    both_said = lines(end - timedelta(days=5))
    assert len(both_said) == 2
    assert any("MCAT" in x and "has not posted a newer one yet" in x for x in both_said)
    assert "ran out on 2027-01-20" in lines(end + timedelta(days=1))[0]
    assert lines(end + timedelta(days=30)) == []


# --- holidays the feed gets wrong ------------------------------------------------------------


def test_a_stop_time_short_or_long_of_its_columns_is_read_as_blank_or_cut(tmp_path) -> None:
    (tmp_path / "stop_times.txt").write_text("a,b,c\n1,2,3,4\n\n1\n 5, 6,7\n")
    found = build._columns(build.open_feed(tmp_path), "stop_times.txt", "c", "a", "d")
    assert list(found) == [("3", "1", None), (None, "1", None), ("7", "5", None)]
    assert list(build._columns(build.open_feed(tmp_path), "none.txt", "a", "b")) == []
    # A column named twice: the last, as `_rows` takes it.
    (tmp_path / "stop_times.txt").write_text("a,b,a\n1,2,3\n")
    assert list(build._columns(build.open_feed(tmp_path), "stop_times.txt", "a", "b")) == [
        ("3", "2")
    ]


def test_no_service_holidays_hold_every_year(tmp_path) -> None:
    zipped = tmp_path / "feed.zip"
    zipped.write_bytes(feed(date(2026, 1, 1), date(2030, 1, 1)))
    collier = next(s for s in SYSTEMS if s["id"] == "collier-cat")
    assert collier["no_service"]["source"].startswith("https://www.ridecat.com/")
    start = date(2026, 12, 22)
    with build.open_feed(zipped) as opened:
        bits = build.service_calendar(opened, start, 760, collier["no_service"]["days"])["ALL"]
        assert "0" not in build.service_calendar(opened, start, 760)["ALL"]
    closed = {start + timedelta(days=i) for i, bit in enumerate(bits) if bit == "0"}
    assert closed == {
        date(2026, 12, 25), date(2027, 1, 1), date(2027, 5, 31), date(2027, 7, 4),
        date(2027, 9, 6), date(2027, 11, 25), date(2027, 12, 25), date(2028, 1, 1),
        date(2028, 5, 29), date(2028, 7, 4), date(2028, 9, 4), date(2028, 11, 23),
        date(2028, 12, 25), date(2029, 1, 1),
    }  # fmt: skip


def test_every_no_service_day_is_one_the_build_knows() -> None:
    for system in SYSTEMS:
        assert set((system.get("no_service") or {}).get("days", ())) <= set(build.HOLIDAYS)


def test_run_times_are_this_seasons_where_the_feed_holds_the_next_too(tmp_path) -> None:
    folder = tmp_path / "feed"
    with zipfile.ZipFile(io.BytesIO(feed(date(2026, 1, 1), date(2027, 3, 1)))) as zipped:
        zipped.extractall(folder)
    row = "NEXT,1,1,1,1,1,1,1,20270302,20271231\n"
    (folder / "calendar.txt").write_text((folder / "calendar.txt").read_text() + row)
    trips, times = (folder / "trips.txt"), (folder / "stop_times.txt")
    trips.write_text(trips.read_text() + "".join(f"r,NEXT,n{i}\n" for i in range(9)))
    times.write_text(
        times.read_text() + "".join(f"n{i},10:00:00,a,1\nn{i},10:50:00,b,2\n" for i in range(9))
    )
    doc, _report = build.build({"mcat": folder}, TODAY)
    (pattern,) = doc["patterns"]
    assert {run[-1] for run in pattern["runs"] if run} == {20 * 60}


# --- what is committed ------------------------------------------------------------------------


def test_only_leetrans_timetable_is_committed_and_it_is_what_its_zip_builds_to(tmp_path) -> None:
    seeds = REPO / "src/core/transitdata/seeds"
    assert [p.name for p in seeds.iterdir()] == [FILE_OF["leetran"]]
    seed = seeds / FILE_OF["leetran"]
    with zipfile.ZipFile(seed) as zipped:
        assert set(zipped.namelist()) <= set(trim.KEPT) and "shapes.txt" not in zipped.namelist()
        assert b"LeeTran" in zipped.read("feed_info.txt")
    # Trimming changes nothing the build reads.
    whole, cut = tmp_path / "whole.zip", tmp_path / "cut.zip"
    whole.write_bytes(GOOD)
    assert trim.main([str(whole), str(cut)]) == 0
    docs = [build.build({"mcat": p}, TODAY)[0] for p in (whole, cut)]
    assert docs[0]["patterns"] == docs[1]["patterns"] and docs[0]["stops"] == docs[1]["stops"]


def test_the_refreshs_scripts_run_from_the_api_images_layout(tmp_path) -> None:
    from test_images import lay_out_the_api_image

    lay_out_the_api_image(tmp_path)
    seed = tmp_path / "src/core/transitdata/seeds" / FILE_OF["leetran"]
    work = tmp_path / "work"
    work.mkdir()
    scripts = tmp_path / "scripts"
    assert transit_refresh._run(scripts / "fetch_transit_gtfs.py", "--help", timeout=60) is None
    for args in (
        ("build_transit_schedule.py", "--feed", f"leetran={seed}", "--date", "2026-12-22",
         "--out", work / "leetran.json"),
        ("merge_transit_schedule.py", work, "--date", "2026-12-22"),
    ):  # fmt: skip
        assert transit_refresh._run(scripts / args[0], *args[1:], timeout=60) is None
    assert (work / "schedule.json.gz").stat().st_size > 10_000


def test_the_worker_is_given_the_apis_wmata_key() -> None:
    services = yaml.safe_load((REPO / "compose.yaml").read_text())["services"]
    keys = {name: services[name]["environment"]["WMATA_API_KEY"] for name in ("api", "worker")}
    assert keys["api"] == keys["worker"]


def test_the_runbook_lists_every_timetable_host() -> None:
    """The owner allows outbound hosts from docs/BETA-RUNBOOK.md: a new agency's goes in it."""
    runbook = (REPO / "docs/BETA-RUNBOOK.md").read_text()
    section = runbook[runbook.index("(`refresh_transit_schedule`") :]
    listed = set(re.findall(r"`([a-z0-9.-]+\.[a-z]+)`", section[: section.index("\n- **")]))
    fetched = [s["feed"] for s in SYSTEMS if not s["feed"].get("by_hand")]
    assert {f["url"].split("/")[2] for f in fetched} <= listed


def test_a_zip_that_holds_its_files_in_a_folder_is_read(tmp_path) -> None:
    # The Staten Island Ferry's: "siferry-gtfs_2026.1/stops.txt".
    zipped = tmp_path / "ferry.zip"
    with zipfile.ZipFile(zipped, "w") as out:
        out.writestr("siferry-gtfs_2026.1/stops.txt", "stop_id,stop_name\nsg,St. George\n")
    with build.open_feed(zipped) as opened:
        assert [r["stop_name"] for r in build._rows(opened, "stops.txt")] == ["St. George"]
