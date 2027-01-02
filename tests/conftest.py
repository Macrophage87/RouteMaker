"""Test configuration.

Database tests run against a real PostgreSQL with PostGIS rather than a
stand-in, because the things most worth testing here - the schema swap's locking
and rename ordering, spatial predicates, unmanaged-model DDL - do not exist in a
substitute engine.
"""

from __future__ import annotations

import functools
import gc
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
# `config.test_settings` is the production settings plus the one secret they
# refuse to import without; see its docstring for why that default cannot live
# in this file.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_settings")


def pytest_configure(config) -> None:
    import django

    config.addinivalue_line(
        "markers", "why_plans: plan_route plans its direct route for `why` (see _no_why_plans)"
    )
    config.addinivalue_line(
        "markers", "street_fronts: plans read the street fronts of stops (see _no_street_fronts)"
    )

    django.setup()


# --- skips under CI -------------------------------------------------------------------------
# A test that skips under CI passes nothing: a runner that loses a tool (as 26.04 lost the
# Postgres client once) would leave a whole suite unrun under a green `test`. So under CI a
# skip must give a reason that tests/ci_skips.txt lists (one pattern per line, matched from
# the start of the reason); any other skip is a failure. CI also prints every skip (-rs).
CI_SKIPS = Path(__file__).resolve().parent / "ci_skips.txt"


@functools.cache
def ci_skip_patterns() -> tuple:
    import re

    lines = CI_SKIPS.read_text().splitlines()
    return tuple(re.compile(line) for line in lines if line.strip() and not line.startswith("#"))


def ci_skip_allowed(reason: str) -> bool:
    return any(pattern.match(reason) for pattern in ci_skip_patterns())


def _fail_an_unlisted_skip(report) -> None:
    if not report.skipped or os.environ.get("CI") != "true" or hasattr(report, "wasxfail"):
        return
    longrepr = report.longrepr
    reason = longrepr[2] if isinstance(longrepr, tuple) else str(longrepr)
    reason = reason.removeprefix("Skipped: ")
    if not ci_skip_allowed(reason):
        report.outcome = "failed"
        report.longrepr = (
            f"skipped under CI with a reason tests/ci_skips.txt does not list: {reason!r}. "
            "Give CI what the test needs, or list the reason there if skipping in CI is right."
        )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    _fail_an_unlisted_skip(outcome.get_result())


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    """A whole module skipped while it is collected (`pytest.importorskip`, or
    `pytest.skip(..., allow_module_level=True)`) is held to the same list."""
    outcome = yield
    _fail_an_unlisted_skip(outcome.get_result())


# --- shards ---------------------------------------------------------------------------------
# CI runs the suite on several runners at once (ci.yml, `pytest` matrix): `--shard I/N` keeps
# the tests whose id hashes to shard I of N and deselects the rest. The hash is of the test's
# id alone, so every xdist worker deselects the same tests, and the N shards together run every
# test exactly once (tests/test_ci_shards.py).
def pytest_addoption(parser) -> None:
    parser.addoption(
        "--shard",
        default="1/1",
        help="I/N: run only the tests in shard I of N (CI runs N shards on N runners)",
    )


def parse_shard(text: str) -> tuple[int, int]:
    index, _, count = text.partition("/")
    shard = (int(index), int(count))
    if not 1 <= shard[0] <= shard[1]:
        raise pytest.UsageError(f"--shard is I/N with 1 <= I <= N, not {text!r}")
    return shard


def shard_of(nodeid: str, count: int) -> int:
    import zlib

    return zlib.crc32(nodeid.encode()) % count + 1


def pytest_collection_modifyitems(config, items) -> None:
    index, count = parse_shard(config.getoption("shard"))
    if count == 1:
        return
    keep, drop = [], []
    for item in items:
        (keep if shard_of(item.nodeid, count) == index else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


def pytest_collection_finish(session) -> None:
    """Everything alive after collection (about 700k objects: modules, test items, their
    parameters) is moved out of the collector's reach. A full collection after a test then
    walks only what tests made since, so `_collect_osm_leftovers` costs milliseconds instead
    of about 0.4 s a test, which was ten minutes of CI over its 1,600 tests."""
    gc.collect()
    gc.freeze()


def _kept_while_unchanged(load, default_dir):
    """`load(directory=None, ...)`, its answer kept while the checked-in overrides folder is
    unchanged: the same files with the same sizes and times. Any other folder (a test's own
    tmp_path) is read every time, so a test that writes its files sees them.

    The overrides folder is about 430 MB of reviewed ratings. Every rebuild test read and
    checked all of it, two or three times per rebuild (about 28 s of a 31 s rebuild), which
    is most of what took CI's pytest step from 14 to 39 minutes. The first call in each test
    process still reads and checks every file, and a bad file still fails (an error is never
    kept)."""
    kept: dict[tuple, object] = {}
    # The checked-in folder, fixed now: a test that points the default elsewhere is not cached.
    home = Path(default_dir()).resolve()

    @functools.wraps(load)
    def kept_load(directory=None, *args, **kwargs):
        if Path(directory or default_dir()).resolve() != home:
            return load(directory, *args, **kwargs)
        stats = ((p.name, p.stat()) for p in sorted(home.glob("*.json")))
        files = tuple((name, st.st_mtime_ns, st.st_size) for name, st in stats)
        key = (files, args, tuple(sorted(kwargs.items())))
        if key not in kept:
            kept.clear()
            kept[key] = load(directory, *args, **kwargs)
        # A fresh outer dict, as a fresh load returns: a caller that adds or drops an entry
        # changes its own copy. The values are not changed by any caller (fingerprints are
        # read, a WithheldBlock is a tuple).
        return dict(kept[key])

    return kept_load


@pytest.fixture(scope="session", autouse=True)
def _overrides_read_once():
    from pipeline import forked, rematch
    from routemaker import agency_roads

    with pytest.MonkeyPatch.context() as mp:
        # The rebuild reads the override files in a forked child (`forked.run_apart`), whose
        # parse would not fill the answers kept here (nor `rated_facts`' own cache): read
        # here, as before, so each test process reads them once. tests/
        # test_conflation_parallel.py runs `run_apart` with its fork.
        mp.setattr(forked, "RUN_APART", False)
        mp.setattr(
            rematch,
            "load_fingerprints",
            _kept_while_unchanged(rematch.load_fingerprints, lambda: rematch.OVERRIDES_DIR),
        )
        mp.setattr(
            agency_roads,
            "withheld_blocks",
            _kept_while_unchanged(agency_roads.withheld_blocks, lambda: agency_roads.OVERRIDES_DIR),
        )
        yield


@pytest.fixture(autouse=True)
def _no_long_trail_sentinels(settings):
    """The rebuild's long-trail sentinels name real W&OD and C&O ways and
    region-sized floors (`settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS`,
    `REBUILD_LONG_TRAIL_FLOORS`), which no fixture extract holds. A test that is
    about them sets its own (tests/test_pipeline_end_to_end.py); the check that
    no bridge is left unjudged runs in every rebuild either way."""
    settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS = ()
    settings.REBUILD_LONG_TRAIL_FLOORS = (0, 0)
    # The ride layer's (OWNER-DECISIONS 391; `pipeline.run.assert_calm_runs`), likewise.
    settings.REBUILD_SENTINEL_CALM_PATH_WAYS = ()
    settings.REBUILD_SENTINEL_CALM_STREET_WAYS = ()
    settings.REBUILD_CALM_RUN_FLOORS = (0, 0)
    settings.REBUILD_KNOWN_ROADS = ""
    # And the Mass Ride capacity's median road is a region's, not a toy extract's
    # (the share and the plausible range of a road's figure are still checked).
    settings.REBUILD_MASS_CAPACITY_MEDIAN_RANGE = (0, 5000)
    # And the reference LTS 4 road (OWNER-DECISIONS 408) is the region's Connecticut Ave NW.
    settings.REBUILD_SENTINEL_LTS4_STREET = ""
    # And the owner's rated stretches (OWNER-DECISIONS 432) are the region's.
    settings.REBUILD_SENTINEL_STRETCHES = ()
    # And the military-closure sentinels (owner report 2026-10-05) are the region's ways.
    settings.REBUILD_SENTINEL_MILITARY_CLOSED_WAYS = ()
    settings.REBUILD_SENTINEL_MILITARY_MIN_CLOSED = {}
    # And the secured-compound sentinels (owner report 2026-10-06) are the region's.
    settings.REBUILD_SENTINEL_SECURED_CLOSED_WAYS = ()
    settings.REBUILD_SENTINEL_SECURED_MIN_CLOSED = {}
    # And the Travilah quarry's (owner report 2026-10-12).
    settings.REBUILD_SENTINEL_WORKS_CLOSED_RANGE = ()
    settings.REBUILD_SENTINEL_WORKS_MIN_IN_RANGE = 0
    # Sign-in is on whenever both Discord keys are set (core.auth_views.sign_in_available).
    # Placeholders, not keys: the exchange is always injected or patched in the suite, and a
    # test about sign-in being off clears them itself.
    settings.DISCORD_CLIENT_ID = "test-client-id"
    settings.DISCORD_CLIENT_SECRET = "test-client-secret"
    # Ride dots in this process's memory (core.ride_presence), a fresh store for each test.
    settings.RIDE_PRESENCE_DIR = ""
    from core import ride_presence

    ride_presence._store = None


@pytest.fixture
def segment_schemas():
    """A live/staging schema pair, torn down afterwards however the test ends.

    Named from settings rather than written out here, so that a run with
    ROUTEMAKER_LIVE_SCHEMA set does not reach into another run's schemas. Two
    concurrent runs used to drop each other's tables mid-test and leave failures
    that read as code defects rather than as contention: a stale database whose
    next run errors with "relation django_content_type does not exist" is not
    obviously a concurrency problem to whoever hits it.

    The fixture yields the names for that reason. Tests that still write "live"
    and "staging" as literals - most of tests/test_schema_swap.py - work on a
    default run and fail loudly rather than silently on a renamed one, which is
    the safe direction but is not the same as being isolated.
    """
    from django.conf import settings

    from pipeline.schema import create_segment_schema, drop_segment_schema

    live = settings.SEGMENT_SCHEMA_LIVE
    staging = settings.SEGMENT_SCHEMA_STAGING
    names = (live, staging, settings.SEGMENT_SCHEMA_RETIRED)

    for name in names:
        drop_segment_schema(name)
    create_segment_schema(live)
    create_segment_schema(staging)
    yield live, staging
    for name in names:
        drop_segment_schema(name)


@pytest.fixture(autouse=True)
def _no_why_plans(request, monkeypatch):
    """The connector's plan_route plans one more route, the Fast ride type's, for its `why`
    (mcp/routemaker_mcp.py WHY_PRESETS). Most connector tests count the plans sent and read the
    last one, so it is left out unless a test is marked `why_plans`
    (tests/test_mcp_connector_guidance.py tests it)."""
    if request.node.get_closest_marker("why_plans") is None:
        # A test file may load its own copy of the module (its global `mcp`), and the site's
        # connector keeps one of its own (core.connector.mcp_module, loaded once).
        copies = [sys.modules.get("routemaker_mcp"), getattr(request.module, "mcp", None)]
        if "core.connector" in sys.modules or "test_connector" in request.module.__name__:
            from core import connector

            copies.append(connector.mcp_module())
        for module in copies:
            if module is not None and hasattr(module, "WHY_PRESETS"):
                monkeypatch.setattr(module, "WHY_PRESETS", ())
    yield


@pytest.fixture(autouse=True)
def _no_street_fronts(request, monkeypatch):
    """A plan asks the router's `/locate` for the ways round its stops and end
    (`core.street_front`); most route tests count or answer every call the router gets, so it
    finds nothing unless a test is marked `street_fronts` (tests/test_street_front.py)."""
    if request.node.get_closest_marker("street_fronts") is not None:
        yield
        return
    try:
        from core import street_front
    except Exception:  # noqa: BLE001 - modules that never load Django
        yield
        return
    monkeypatch.setattr(street_front, "_locate", lambda points: [[] for _ in points])
    yield


@pytest.fixture(autouse=True)
def _no_remembered_roads_beside():
    """The roads beside roadside paths are remembered process-wide by way id
    (`core.beside_roads.classes_of`): each test starts with none, so none sees another's."""
    try:
        from core import beside_roads
    except Exception:  # noqa: BLE001 - modules that never load Django
        yield
        return
    beside_roads._class_cache.clear()
    yield
    beside_roads._class_cache.clear()


@pytest.fixture(autouse=True)
def _no_bikeshare_network(monkeypatch):
    """No test reaches the bikeshare operator's feeds: the process's cache is replaced by
    one whose fetch always fails, and a test that wants feeds installs its own `Gbfs`
    (tests/test_bikeshare_api.py). A suite run must never make a request to a third party."""
    try:
        from core import gbfs
    except Exception:  # noqa: BLE001 - modules that never load Django
        yield
        return

    def refuse(url: str, timeout: float) -> bytes:
        raise gbfs.Unavailable("no network in tests")

    monkeypatch.setattr(gbfs, "client", gbfs.Gbfs(refuse))
    yield


@pytest.fixture(autouse=True)
def _no_plow_network(monkeypatch):
    """No test reaches DC's plow feeds: the held feed reads nothing (no storm) and a test that
    wants plowed streets installs its own (tests/test_plowed.py)."""
    try:
        from core import plowed_streets
    except Exception:  # noqa: BLE001 - modules that never load Django
        yield
        return

    def no_storm(url: str, timeout: float) -> bytes:
        assert url.startswith(plowed_streets.EVENTS_URL), "only the storm events are asked"
        return b'{"features": []}'

    monkeypatch.setattr(plowed_streets, "_shared", plowed_streets.Feed(no_storm))
    yield


@pytest.fixture(autouse=True)
def _no_ddot_advisories(monkeypatch):
    """DDOT's project advisory closures (`routemaker.ddot_advisories`, v0.12.4) are real places
    in a checked-in file, in force by the clock: no test's snapshot holds them unless it asks
    for them. tests/test_ddot_advisories.py puts the real ones back (`real_zones`)."""
    from routemaker import ddot_advisories

    real = ddot_advisories.zones
    monkeypatch.setattr(ddot_advisories, "zones", lambda now, closures=None: [])
    monkeypatch.setattr(ddot_advisories, "real_zones", real, raising=False)
    # The Purple Line's closures (`routemaker.purple_line`, v0.13.0) likewise.
    from routemaker import purple_line

    real_pl = purple_line.zones
    monkeypatch.setattr(purple_line, "zones", lambda now, closures=None: [])
    monkeypatch.setattr(purple_line, "real_zones", real_pl, raising=False)
    # Fairfax's park alert closures (`routemaker.fcpa`, v0.22.0) likewise.
    from routemaker import fcpa

    real_fc = fcpa.zones
    monkeypatch.setattr(fcpa, "zones", lambda now, closures=None: [])
    monkeypatch.setattr(fcpa, "real_zones", real_fc, raising=False)
    # The park agencies' trail closures (`routemaker.park_alerts`, v0.26.0) likewise.
    from routemaker import park_alerts

    real_pa = park_alerts.zones
    monkeypatch.setattr(park_alerts, "zones", lambda now, closures=None: [])
    monkeypatch.setattr(park_alerts, "real_zones", real_pa, raising=False)
    # The trails' opening hours (`routemaker.trail_hours`, v0.57.0) likewise.
    from routemaker import trail_hours

    real_th = trail_hours.zones
    monkeypatch.setattr(trail_hours, "zones", lambda now, trails=None: [])
    monkeypatch.setattr(trail_hours, "real_zones", real_th, raising=False)


@pytest.fixture(autouse=True)
def _no_live_data_keys(settings):
    """No test reads WMATA's live API or Mapillary's (v0.7.0): their keys are never set in a
    test, so nothing is fetched. A test that wants live data installs its own fake
    (tests/test_wmata_live.py, tests/test_street_photo.py)."""
    settings.WMATA_API_KEY = ""
    settings.MAPILLARY_ACCESS_TOKEN = ""
    settings.SWIFTLY_API_KEY = ""
    settings.BIKESHARE_FEEDS = {}
    settings.MTA_BUS_API_KEY = ""
    settings.NJTRANSIT_USERNAME = settings.NJTRANSIT_PASSWORD = ""


@pytest.fixture(autouse=True)
def _no_transit_schedule_remembered(monkeypatch):
    """core.transit remembers for a minute whether the database holds a schedule; no test
    inherits another's answer."""
    try:
        from core import transit
    except Exception:  # noqa: BLE001 - modules that never load Django
        return
    monkeypatch.setattr(transit, "_stored_seen", None)


@pytest.fixture(autouse=True)
def _no_live_arrival_feeds(monkeypatch):
    """No test reads an agency's GTFS-realtime feed (core.live_arrivals, v0.46.0): a card's
    feeds answer nothing, so its times are the timetable's. tests/test_live_arrivals.py installs
    its own feeds."""
    try:
        from core import live_arrivals
    except Exception:  # noqa: BLE001 - modules that never load Django
        return

    def refused(url, headers, timeout):
        raise live_arrivals.Unavailable("no feeds in tests")

    monkeypatch.setattr(live_arrivals, "client", live_arrivals.Feeds(fetch=refused))


@pytest.fixture(autouse=True)
def _weekend_router_state(monkeypatch):
    """core.routing remembers a failed weekend router for a minute; no test
    inherits another's memory of one. And it plans a weekend ride on the
    weekend graph only once a weekend build has been promoted (a settings
    row), which a test database has none of: route tests take it as promoted,
    and `weekend_rows_read` gives a test the real check."""
    try:
        from core import routing
    except Exception:  # noqa: BLE001 - modules that never load Django
        yield
        return
    _REAL_WEEKEND_CHECK.setdefault("check", routing._weekend_is_promoted)
    _REAL_WEEKEND_CHECK.setdefault("offroad", routing._offroad_is_promoted)
    _REAL_WEEKEND_CHECK.setdefault("mtb", routing._mtb_is_promoted)
    _REAL_WEEKEND_CHECK.setdefault("paved", routing._paved_is_promoted)
    _REAL_WEEKEND_CHECK.setdefault("paved-weekend", routing._paved_weekend_is_promoted)
    monkeypatch.setattr(routing, "_weekend_is_promoted", lambda: True)
    monkeypatch.setattr(routing, "_offroad_is_promoted", lambda: True)
    monkeypatch.setattr(routing, "_mtb_is_promoted", lambda: True)
    monkeypatch.setattr(routing, "_paved_is_promoted", lambda: True)
    monkeypatch.setattr(routing, "_paved_weekend_is_promoted", lambda: True)
    routing._weekend_failed_at = None
    routing._offroad_failed_at = None
    routing._mtb_failed_at = None
    routing._paved_failed_at = None
    routing._paved_weekend_failed_at = None
    routing._twin_timeouts.clear()
    yield
    routing._twin_timeouts.clear()
    routing._weekend_failed_at = None
    routing._offroad_failed_at = None
    routing._mtb_failed_at = None
    routing._paved_failed_at = None
    routing._paved_weekend_failed_at = None


_REAL_WEEKEND_CHECK: dict = {}


def drain_router_pool() -> None:
    """The process-wide router pool (`core.parallel`) is put aside: tasks still queued on it
    are cancelled, those running are waited for, and the next submit starts a fresh pool."""
    parallel = sys.modules.get("core.parallel")
    if parallel is None:
        return
    with parallel._lock:
        pool, parallel._pool, parallel._pool_size = parallel._pool, None, 0
    if pool is not None:
        pool.shutdown(wait=True, cancel_futures=True)


@pytest.fixture(autouse=True)
def _router_pool_of_its_own(monkeypatch, settings):
    """Each test starts on an empty router pool and leaves none of its work on it. A task a
    test left running (an ask its plan abandoned, a trace still queued) would otherwise call
    `routing._call` during a later test, through whatever stub that test put there. The pool
    is drained before this test's own patches and settings are undone (this fixture asks for
    them first), so its tasks finish against the stubs they were started with."""
    drain_router_pool()
    yield
    drain_router_pool()


@pytest.fixture(autouse=True)
def _no_kept_routes(settings):
    """The answer cache (`core.route_cache`, v0.7.0) is off: route tests change the segment
    table, the fake router and the clock under a plan directly, which in a deployment only
    a promotion or an edit does (each a new cache key). tests/test_route_cache.py turns it
    on and tests the cache itself; nothing is kept from one test to the next either way."""
    settings.ROUTE_CACHE_TTL_S = 0
    try:
        from core import route_cache
    except Exception:  # noqa: BLE001 - modules that never load Django
        yield
        return
    route_cache.clear()
    yield
    route_cache.clear()


@pytest.fixture(autouse=True)
def _no_kept_columns():
    """The live table's columns are read afresh in each test (`segment_info.live_columns`
    keeps them for COLUMN_RECHECK_S): tests build, alter and drop segment tables under the
    same schema name, which in a deployment only a swap, a rollback or a migration does."""
    try:
        from core import segment_info
    except Exception:  # noqa: BLE001 - modules that never load Django
        yield
        return
    from core import dirtseek

    # And whether the dirt seek's index is there (`dirtseek.index_ready`), kept as long.
    segment_info.forget_columns()
    dirtseek.forget_indexes()
    yield
    segment_info.forget_columns()
    dirtseek.forget_indexes()


@functools.cache
def _opens_osm_files(path: str | None) -> bool:
    """Whether a test module uses pyosmium, itself or through the fixture builder."""
    if not path:
        return False
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return "osmium" in text or "rebuild_fixtures" in text


@pytest.fixture(autouse=True)
def _collect_osm_leftovers(request):
    """A collection after each test in a module that opens OSM files. CI has aborted inside
    pyosmium during garbage collection, partway through a run and in a module that opens no
    OSM file, so some earlier test left a reader or writer behind. Collecting here runs any
    such object's teardown inside the test that left it, so a crash there names that test
    (CI sets PYTHONFAULTHANDLER)."""
    yield
    if "osmium" in sys.modules and _opens_osm_files(getattr(request.module, "__file__", None)):
        gc.collect()


@pytest.fixture
def everyday_at_the_middle(monkeypatch):
    """Everyday's hills slider at the middle (8%) and not its own start (6%, 2026-12-28), for the
    tests that script or count the router's calls one by one: below the middle a plan also asks
    for the router's alternatives and the middle's route (`routing.no_busier_than_middle`)."""
    from dataclasses import replace
    from types import MappingProxyType

    from core import presets

    everyday = replace(presets.PRESETS["default"], hills=0)
    table = MappingProxyType({**presets.PRESETS, "default": everyday})
    monkeypatch.setattr(presets, "PRESETS", table)


@pytest.fixture
def weekday_clock(monkeypatch):
    """The ride time `core.routing` reads (`timezone.now`, behind `default_when`
    and `planning_time`) pinned to a Wednesday midday, so a route test plans a
    weekday ride on the standard graph whichever day the suite runs: the weekend
    router is chosen by the day, and on a Saturday or Sunday a test that counts
    the standard router's calls sees another's. Tests that mean a weekend say
    `when` in the request or pin their own clock."""
    from datetime import datetime

    from core import routing
    from routemaker import ridetime

    pinned = datetime(2026, 9, 30, 12, 0, tzinfo=ridetime.ZONE)
    assert ridetime.when_at(pinned) == ridetime.WEEKDAY_OFFPEAK
    monkeypatch.setattr(routing.timezone, "now", lambda: pinned)
    return pinned


@pytest.fixture
def every_area(settings):
    """Every joined area on the map, as a deployment that serves them all has it."""
    from config import settings as configured

    settings.COVERAGE_JOINED = {
        n: configured._joined_area(n) for n in configured.KNOWN_JOINED_AREAS
    }


# The production list, read before any test patches it (pinned in test_states).
try:
    from pipeline import states as _states

    REAL_REQUIRED_STATES = _states.REQUIRED_STATES
except Exception:  # noqa: BLE001 - a run that never loads the pipeline
    REAL_REQUIRED_STATES = None


@pytest.fixture(autouse=True)
def _toy_required_states(monkeypatch):
    """The rebuild refuses a region missing a required state's boundary, or
    whose boundary holds no way (pipeline.states). The toy extracts carry DC,
    Virginia and Maryland boundaries (rebuild_fixtures.STATE_BOXES), but their
    roads are all in the District and Virginia, so the toy region requires the
    District only; tests/test_states.py holds the refusal to the real list."""
    from pipeline import states

    monkeypatch.setattr(states, "REQUIRED_STATES", ("DC",))


@pytest.fixture
def weekend_rows_read(monkeypatch):
    """The real `_weekend_is_promoted`, reading the settings rows."""
    from core import routing

    monkeypatch.setattr(routing, "_weekend_is_promoted", _REAL_WEEKEND_CHECK["check"])
    monkeypatch.setattr(routing, "_offroad_is_promoted", _REAL_WEEKEND_CHECK["offroad"])
    monkeypatch.setattr(routing, "_mtb_is_promoted", _REAL_WEEKEND_CHECK["mtb"])


@pytest.fixture(autouse=True)
def _conflation_workers():
    """`build_handlers` sets `pipeline.conflation`'s worker count and deadline for the
    attempt it builds (`set_workers`), and they are module globals: every test starts and
    ends with one worker and no deadline, so no test forks because an earlier one built
    a rebuild, or times out against another test's clock."""
    from pipeline import conflation

    conflation.WORKERS, conflation.DEADLINE = 1, None
    yield
    conflation.WORKERS, conflation.DEADLINE = 1, None
