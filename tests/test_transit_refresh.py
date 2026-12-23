"""The worker's refresh of the transit timetables (core.transit_refresh), and which copy of the
schedule the api reads (core.transit._read).

The feeds are small invented ones. The build and the merge run as they do on the worker, as their
own processes; only the download is stood in for, by `Agencies`."""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import logging
import re
import sys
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


def feed(first: date, last: date, route: str = "10", trips: int = 4, times: str = "") -> bytes:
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
        out.writestr("routes.txt", table(["route_id", "route_short_name"], ["r", route]))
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
    assert detail.startswith(f"2 of {len(SYSTEMS)} timetables fetched | ")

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
    assert {o for o in FILE_OF if outcome(o)["from"] != "none"} == {"mcat", "marc", "breeze"}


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
    assert {s["feed"]["url"].split("/")[2] for s in SYSTEMS} <= listed
