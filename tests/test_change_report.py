"""The change report the cloud box writes after a build: its facts from two real segment tables
(`core.change_report`), and its checks and page (`routemaker.change_report`).

What it may read is held to a list here: riders' suggestions, the pending agencies' ratings and
the reasons on our overrides are planted beside it and never reach it.
"""

from __future__ import annotations

import json
import re
import sys
from html import escape

import pytest
from django.core.management import CommandError, call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from test_stress_edits import make_segment

from core import change_report as facts_of
from core import stress_review
from core.models import Override, ReviewItem, StressSuggestion
from pipeline import spot_fixes
from routemaker import change_report, sidewalks

db = pytest.mark.django_db(transaction=True)

BUILD, OLD_BUILD = "20261223T060000Z", "20261218T060000Z"
CALMED, CLOSED, OPENED, BUSIER, SAME, SIDEWALK, SHUT, GONE, ADDED = range(7001, 7010)
# make_segment's line: 0.002 degrees of longitude at 38.9, about 173.5 m.
PIECE_MI = 0.1078
LAT = 38.9
SECRET = "planted-private-words"


def seg(schema, way, tier, **columns):
    make_segment(schema, way, tier, lon=-77.03 + (way - 7000) * 0.01, lat=LAT, **columns)


def named(schema, way, name):
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.offline_way (osm_way_id, node_ids, geometry, level2, name) "
            "VALUES (%s, '{1,2}', ST_GeomFromText('LINESTRING(-77 38.9, -77 38.91)', 4326), 4, %s)",
            [way, name],
        )


@pytest.fixture
def maps(segment_schemas, settings, tmp_path):
    """An old and a new map. `staging` stands for the old one, as after the box's swap the old
    map is in a schema of another name."""
    new, old = segment_schemas
    settings.REBUILD_REFERENCE_DIR = tmp_path / "reference"
    settings.TILES_DIR = tmp_path / "tiles"
    settings.COVERAGE_AREAS = {"dc-baltimore": (-78.05, 38.2, -76.02, 39.72)}
    settings.COVERAGE_JOINED = {}
    for way, before, after in (
        (CALMED, (4, "road"), (2, "road")),
        (CLOSED, (3, "road"), (3, "barred")),
        (OPENED, (4, "barred"), (4, "road")),
        (BUSIER, (1, "road"), (3, "road")),
        (SAME, (2, "road"), (2, "road")),
    ):
        seg(old, way, before[0], map_class=before[1])
        seg(new, way, after[0], map_class=after[1])
    # A ridden sidewalk follows its road: no change of its own, and not in the miles.
    seg(old, SIDEWALK, 1, map_class="road", rule=sidewalks.RULE)
    seg(new, SIDEWALK, 4, map_class="road", rule=sidewalks.RULE)
    # Closed to bicycles in both maps: a new level there is no rider's change.
    seg(old, SHUT, 4, map_class="barred")
    seg(new, SHUT, 2, map_class="barred")
    # In one map only: in the miles, and in no comparison of a road with itself.
    seg(old, GONE, 2, map_class="road")
    seg(new, ADDED, 2, map_class="road")
    named(new, CALMED, "Oak <b>Street</b>")
    named(old, CLOSED, "Closed Road")  # not in the new network: its name is the old map's
    return old, new


@db
def test_the_facts_are_the_two_maps_figures(maps) -> None:
    old, new = maps
    found = facts_of.facts(old, new, BUILD, OLD_BUILD)

    assert found["missing"] == []
    totals = found["changed"]["totals"]
    assert {k: v["roads"] for k, v in totals.items()} == {
        "calmer": 1,
        "busier": 1,
        "closed": 1,
        "reopened": 1,
    }
    for part in totals.values():
        assert part["miles"] == pytest.approx(PIECE_MI, abs=0.001)
    miles = found["miles"]
    assert miles["old"]["4"] == pytest.approx(PIECE_MI, abs=0.001)
    assert miles["old"]["closed"] == pytest.approx(2 * PIECE_MI, abs=0.001)
    assert miles["new"]["3"] == pytest.approx(PIECE_MI, abs=0.001)
    assert sum(miles["old"].values()) == pytest.approx(7 * PIECE_MI, abs=0.005)
    only = found["unpaired"]
    assert (only["new"], only["gone"]) == (1, 1)
    assert only["new_miles"] == pytest.approx(PIECE_MI, abs=0.001)
    roads = {r["name"]: r for r in found["changed"]["roads"]}
    assert set(roads) == {"Oak <b>Street</b>", "Closed Road"}
    assert (roads["Closed Road"]["way"], roads["Closed Road"]["lat"]) == ("closed", LAT)
    assert found["changed"]["unnamed_miles"] == pytest.approx(2 * PIECE_MI, abs=0.002)
    assert found["areas"] == [
        {"name": "dc-baltimore", "label": "Washington, DC to Baltimore", "old": 8, "new": 8}
    ]
    tables = {t["name"]: (t["old"], t["new"]) for t in found["tables"]}
    assert tables["offline_way"] == (1, 1)
    # What the junction prices of the no-signal squares are worked out from; each has its name.
    assert tables["offline_barred"] == tables["offline_sign"] == (0, 0)
    assert set(tables) == set(change_report.TABLES)
    assert found["stress_changes"][0].startswith("stress changes, live -> staging: 4 segments")
    assert "1 staging segments" in found["stress_changes"][1]
    assert not any(found["graphs"].values()) and len(found["graphs"]) == 8
    assert not ReviewItem.objects.exists(), "Review's rows are rolled back"


@db
def test_a_part_that_fails_is_named_and_the_rest_stays(maps, monkeypatch, capsys) -> None:
    def broken(*_args):
        raise RuntimeError("could not reach db.internal.example")

    monkeypatch.setattr(facts_of, "areas", broken)
    found = facts_of.facts(*maps, BUILD)
    assert found["missing"] == ["areas"] and found["changed"]["totals"]
    assert "db.internal" not in json.dumps(found)
    page = change_report.page(found)
    assert "Could not read the areas." in page and "db.internal" not in page


@db
def test_it_reads_only_the_two_maps_and_the_counties(maps, settings, tmp_path) -> None:
    """Private by construction: the tables its SQL names and the files it opens."""
    old, new = maps
    StressSuggestion.objects.create(
        osm_way_id=SAME, tier=4, reason=SECRET, lat=LAT, lon=-77.0, current_tier=2
    )
    Override.objects.create(
        osm_way_id=CALMED, kind=Override.Kind.STRESS, value={"tier": 2}, reason=SECRET
    )
    private = tmp_path / "internal-only" / "review"
    private.mkdir(parents=True)
    (private / "arlington.csv").write_text(SECRET)
    settings.REVIEW_PENDING_DIR = private
    settings.REBUILD_REFERENCE_DIR.mkdir()
    (settings.REBUILD_REFERENCE_DIR / "counties.geojson").write_text('{"features": []}')

    opened: list[str] = []
    listening = [True]

    def hook(event, args):
        if event == "open" and listening[0] and isinstance(args[0], str):
            opened.append(args[0])

    sys.addaudithook(hook)
    with CaptureQueriesContext(
        connection,
    ) as ran:
        found = facts_of.facts(old, new, BUILD, OLD_BUILD)
    listening[0] = False

    named_tables = set()
    for query in ran.captured_queries:
        named_tables |= set(
            re.findall(
                r'\b(?:(?<!DISTINCT )FROM|JOIN|INTO|UPDATE)\s+"?([a-z_]+(?:\.[a-z_]+)?)"?',
                query["sql"],
            )
        )
    tables = {f"{s}.{t}" for s in maps for t in ("segment", *facts_of.SIDE_TABLES)}
    # Review's own rows (rolled back), the counties, and names inside the statements.
    working = {"review_item", "review_queue_state", "review_fact", "stress_change_county"}
    inner = {
        "a",
        "f",
        "moved",
        "pg_attribute",
        "information_schema.columns",
        "jsonb_array_elements",
    }
    assert named_tables <= tables | working | inner, named_tables - tables - working - inner
    assert {p for p in opened if p.startswith(str(tmp_path))} == {
        str(settings.REBUILD_REFERENCE_DIR / "counties.geojson")
    }
    page = change_report.page(found)
    assert SECRET not in json.dumps(found) and SECRET not in page


@db
def test_the_command_writes_the_facts_and_refuses_a_missing_map(maps, tmp_path) -> None:
    old, new = maps
    out = tmp_path / "report" / "facts.json"
    call_command(
        "change_report", build_id=BUILD, old_schema=old, new_schema=new, out=out, old_not_home=True
    )
    found = json.loads(out.read_text())
    assert (found["build"], found["old_is_home"]) == (BUILD, False)
    with pytest.raises(CommandError, match="does not exist"):
        call_command("change_report", build_id=BUILD, old_schema="nope", new_schema=new, out=out)


@db
def test_ungrouped_the_rebuild_list_is_the_same_roads(maps) -> None:
    old, new = maps
    count = stress_review.compute_rebuild(BUILD, old, new, stretches=False)
    assert count == ReviewItem.objects.filter(stretch__isnull=True).count() == 5


# --- the checks and the page ---------------------------------------------------------


def good() -> dict:
    return {
        "build": BUILD,
        "old_build": OLD_BUILD,
        "graphs": {"standard": True, "paved": True},
        "miles": {
            "old": {"1": 500, "2": 300, "3": 150, "4": 50, "5": 0, "closed": 20},
            "new": {"1": 510, "2": 300, "3": 145, "4": 45, "5": 0, "closed": 20},
        },
        "changed": {
            "totals": {"calmer": {"miles": 12.0}, "busier": {"miles": 3.0}},
            "roads": [
                {
                    "name": "Oak <b>Street</b>",
                    "area": "Kent County, MD",
                    "way": "calmer",
                    "old": 4.0,
                    "new": 2.5,
                    "miles": 4.2,
                    "lat": 38.9,
                    "lon": -77.0,
                }
            ],
            "unnamed_miles": 1.0,
        },
        "areas": [{"name": "home", "label": "Home", "old": 1000, "new": 1010}],
        "tables": [{"name": "offline_way", "old": 10, "new": 11}],
        "agencies": [{"name": "DDOT", "old": 100, "new": 100}],
        "unpaired": {"new": 9, "new_miles": 31.0, "gone": 4, "gone_miles": 12.5},
        "stress_changes": ["stress changes, live -> staging: 9 segments"],
        "missing": [],
    }


TRIPS = {
    "trips": [
        {"id": "mall", "from": "Union Station", "to": "The Mall", "points": [[-77.0, 38.9]]},
        {"id": "far", "from": "Here", "to": "There", "points": [[-77.1, 38.9]]},
    ]
}


def routes(**rows) -> dict:
    out = {}
    for trip, row in rows.items():
        base = {"trip": trip, "preset": "default", "variant": "base", "status": 200}
        figures = {"miles": 3.0, "minutes": 20.0, "lts3_mi": 0.5, "lts4_mi": 0.0}
        figures["line"] = [[-77.0, 38.9], [-77.01, 38.905], [-77.02, 38.9]]
        out[f"{trip}|default|base"] = {**base, **figures, **row}
    return {"rows": out}


def looks(facts, new=None, old=None) -> list[str]:
    trips = change_report.trips_of(new, old, TRIPS)
    return [c["text"] for c in change_report.checks(facts, trips) if c["state"] == "look"]


def test_a_quiet_build_reads_as_nothing_abnormal() -> None:
    page = change_report.page(good(), routes(mall={}), routes(mall={}), TRIPS)
    assert "<h1>Nothing abnormal</h1>" in page and "Shipping it is your call" in page
    text = re.sub(r"<[^>]+>", " ", page)
    assert "On roads in both maps:  12.0 mi calmer, 3.0 mi more stressful" in text
    assert "Only in the new map:  31.0 mi" in text and "Only in the old map:  12.5 mi" in text
    assert "Oak &lt;b&gt;Street&lt;/b&gt;" in page and "LTS 4 to LTS 2.5" in page
    assert "?mlat=38.90000&amp;mlon=-77.00000#map=16/38.90000/-77.00000" in page


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda f: f["graphs"].update(paved=False), "Routing graphs missing: paved."),
        (lambda f: f["areas"][0].update(new=0), "Home has no roads in the new map."),
        (lambda f: f["areas"][0].update(new=900), "Home lost 10% of its road pieces."),
        (lambda f: f["tables"][0].update(new=0), "Offline road network: empty in the new map."),
        (lambda f: f["tables"][0].update(old=100, new=90), "Offline road network: 10% fewer rows."),
        (
            lambda f: f["miles"]["new"].update({"1": 460}),
            "The new map has 5% fewer miles in all.",
        ),
        # Another level gained them, so the total alone would not say it.
        (
            lambda f: f["miles"]["new"].update({"1": 400, "2": 410}),
            "LTS 1, calmest: 20% fewer miles than the old map.",
        ),
        (lambda f: f["agencies"][0].update(new=0), "No road carries DDOT's rating."),
        # 2026-11-28: about 47 miles of freeway opened to bikes by mistake.
        (
            lambda f: f["changed"]["totals"].update(reopened={"miles": 47.0}),
            "47.0 mi newly open to bikes.",
        ),
        (
            lambda f: f["changed"]["totals"].update(busier={"miles": 200.0}),
            "212 mi on roads in both maps changed stress level (21.2% of the old map).",
        ),
    ],
)
def test_what_looks_abnormal_leads_the_page(change, words) -> None:
    facts = good()
    change(facts)
    assert looks(facts) == [words]
    page = change_report.page(facts)
    assert "<h1>Look closer</h1>" in page
    assert page.index(escape(words, quote=True)) < page.index("<h2>Stress</h2>")


def test_the_page_says_once_at_its_end_that_our_limits_are_unmeasured() -> None:
    facts = good()
    facts["areas"][0]["new"] = 900
    page = change_report.page(facts, routes(mall={}), routes(mall={}), TRIPS)
    assert page.count("our default, unmeasured") == 1
    assert page.index("our default, unmeasured") > page.index("<h2>Details</h2>")


def test_a_new_area_is_new_and_says_it_has_no_test_route() -> None:
    facts = good()
    facts["areas"].append({"name": "wv", "label": "West Virginia", "old": 3, "new": 900})
    assert looks(facts) == []
    boxes = {"home": [[-78, 38, -76, 39.7]], "wv": [[-82, 37, -79, 40]]}
    page = change_report.page(facts, trips=TRIPS, boxes=boxes)
    assert "No test route starts or ends in: West Virginia." in page


def test_the_test_routes_old_beside_new() -> None:
    new = routes(
        mall={"minutes": 30.0}, far={"status": 502, "error": "http://router.internal:8002"}
    )
    page = change_report.page(good(), new, routes(mall={}, far={}), TRIPS)
    assert "Test routes that do not plan on the new map: 1." in page
    assert "<small>10 min slower</small>" in page
    assert "-&gt;" not in page[: page.index("<h2>Details</h2>")]
    assert "502" not in page
    assert "<td>Time</td><td>20 min</td><td>30 min</td>" in page
    assert page.count("<polyline") == 2, "both lines"
    assert "router.internal" not in page, "an answer's message may name a host"


@pytest.mark.parametrize("status", [None, 429, 503])
def test_a_trip_the_api_was_too_busy_for_is_not_reached(status) -> None:
    new = routes(mall={}, far={"status": status})
    page = change_report.page(good(), new, routes(mall={}, far={}), TRIPS)
    assert "<h1>Not fully checked</h1>" in page and "Nothing abnormal" not in page
    assert "1 of 2 test routes were not reached." in page
    assert "do not plan" not in page and "does not plan" not in page


def test_trips_with_no_old_route_are_not_called_fine() -> None:
    page = change_report.page(good(), routes(mall={}, far={}), routes(mall={}), TRIPS)
    assert "<h1>Not fully checked</h1>" in page and "Nothing abnormal" not in page
    assert "1 of 2 test routes have no old route to compare with." in page
    assert "1 about the same" in page and "1 with no old route to compare" in page


def test_a_moved_route_is_told_in_words() -> None:
    line = [[-77.0, 38.95], [-77.01, 38.955], [-77.02, 38.95]]
    was = {"miles": 3.3, "minutes": 19.0, "turns": 4, "red": 0, "signals": 9}
    was |= {"path_share": 0.5, "unpaved_mi": 1.0, "limited": None}
    now = {"miles": 3.8, "minutes": 21.0, "turns": 9, "red": 1, "signals": 5}
    now |= {"path_share": 0.2, "unpaved_mi": 0.2, "limited": "time", "line": line}
    now |= {"lts3_mi": 0.9, "lts4_mi": 0.3}
    page = change_report.page(good(), routes(mall=now), routes(mall=was), TRIPS)
    assert (
        "<small>0.5 mi longer, 2 min slower, 5 more turns, 1 more red junction, "
        "0.4 mi more on LTS 3, 0.3 mi more on LTS 4 or worse, less of it on paths, "
        "0.8 mi less unpaved, 4 fewer signals, the calm search was cut short, "
        "mostly a different way</small>"
    ) in page


def test_the_words_agree_with_the_table_under_them() -> None:
    page = change_report.page(
        good(), routes(mall={"minutes": 17.5}), routes(mall={"minutes": 15.4}), TRIPS
    )
    assert "<small>3 min slower</small>" in page
    assert "<td>Time</td><td>15 min</td><td>18 min</td>" in page


def test_one_moved_route_is_open_and_the_rest_are_folded() -> None:
    old = routes(mall={}, far={}, here={}, there={})
    new = routes(
        mall={"status": 502}, far={"minutes": 40.0}, here={"minutes": 41.0}, there={"minutes": 42.0}
    )
    page = change_report.page(good(), new, old, TRIPS)
    assert page.count("<details open>") == 1


def test_facts_with_a_part_left_out_never_read_as_a_pass() -> None:
    facts = good()
    del facts["miles"]
    facts["areas"] = []
    page = change_report.page(facts, routes(mall={}), routes(mall={}), TRIPS)
    assert "<h1>Not fully checked</h1>" in page and "Nothing abnormal" not in page
    assert "Could not read miles by stress level." in page
    assert "Could not read the areas." in page


def test_the_approval_code_has_one_hidden_place_with_the_verdict_beside_it() -> None:
    def place(facts) -> str:
        page = change_report.page(facts, routes(mall={}), routes(mall={}), TRIPS)
        assert page.count("APPROVAL-CODE") == 2
        assert "Approval code" not in re.sub(r"<!--.*?-->", "", page, flags=re.S)
        # box-rebuild.sh's sed takes the one line that starts with it.
        return re.search(r"^<!--code (.*) code-->$", page, re.M).group(1)

    quiet = place(good())
    assert "--go APPROVAL-CODE --accept-later-overrides" in quiet
    assert "checked" not in quiet and "Look closer" not in quiet
    gap, bad = good(), good()
    del gap["miles"]
    bad["areas"][0]["new"] = 0
    assert "<b>Not fully checked. Of " in place(gap)
    assert "<b>Look closer. 1 of " in place(bad)


def test_a_page_without_the_comparison_names_what_is_missing(tmp_path) -> None:
    (tmp_path / "new.json").write_text(json.dumps(routes(mall={})))
    args = ["--facts", str(tmp_path / "none.json"), "--build", BUILD, "--old-build", OLD_BUILD]
    args += ["--routes", str(tmp_path / "new.json"), "--old-routes", str(tmp_path / "new.json")]
    assert change_report.main([*args, "--out", str(tmp_path / "o.html")]) == 0
    page = (tmp_path / "o.html").read_text()
    assert "<h1>Not fully checked</h1>" in page and "Nothing abnormal" not in page
    assert "The two maps were not compared. Missing: the routing graphs, miles by" in page
    assert "New map Dec 23, 2026." in page and "mi calmer" not in page


@pytest.mark.parametrize(
    ("far", "kept"),
    [({}, True), ({"status": 502}, True), ({"status": None}, False), ({"status": 503}, False)],
)
def test_only_a_run_that_reached_every_trip_is_kept(tmp_path, far, kept) -> None:
    (tmp_path / "new.json").write_text(json.dumps(routes(mall={}, far=far)))
    args = ["--facts", "none", "--routes", str(tmp_path / "new.json")]
    args += ["--keep-routes", str(tmp_path / "keep.json"), "--out", str(tmp_path / "o.html")]
    assert change_report.main(args) == 0
    assert (tmp_path / "keep.json").exists() is kept


def test_the_page_loads_nothing_and_runs_nothing(tmp_path) -> None:
    (tmp_path / "f.json").write_text(json.dumps(good()))
    (tmp_path / "r.json").write_text(json.dumps(routes(mall={}))[:-20])  # cut short
    args = ["--facts", str(tmp_path / "f.json"), "--routes", str(tmp_path / "r.json")]
    assert change_report.main([*args, "--out", str(tmp_path / "o.html"), "--sample"]) == 0
    page = (tmp_path / "o.html").read_text()
    assert "SAMPLE DATA" in page and "None were planned" in page
    assert "<script" not in page and " src=" not in page
    assert set(re.findall(r"https?://([^/\"]+)", page)) == {"www.openstreetmap.org"}


# --- the build's spot fixes (`pipeline.spot_fixes`) ----------------------------------------


@pytest.mark.parametrize(
    ("found", "state", "words"),
    [
        ({"fixed": 3, "listed": 1}, "look", "3 roads spot fixed, 1 check road to look at"),
        ({"fixed": 0, "listed": 0}, "ok", "No road needed a spot fix"),
        (None, "unknown", "Could not read the build's spot fixes"),
    ],
)
def test_the_spot_fixes_are_one_line(found, state, words) -> None:
    said = [
        c
        for c in change_report.checks({**good(), "spot_fixes": found}, None)
        if "spot fix" in c["text"]
    ]
    assert [c["state"] for c in said] == [state] and words in said[0]["text"]


def test_the_spot_fixes_are_counted_from_the_builds_report(settings, tmp_path) -> None:
    settings.REBUILD_WORK_DIR = tmp_path
    assert facts_of.spot_fixes() is None
    (tmp_path / "reports").mkdir()
    rows = [
        spot_fixes.SpotFix("fixed", "rural floor", 1, "LTS 1", "LTS 2", "x"),
        # One road two checks list is one road to look at.
        spot_fixes.SpotFix("listed", "long trails", 2, "gone", "not changed", "x"),
        spot_fixes.SpotFix("listed", "calm runs", 2, "gone", "not changed", "x"),
    ]
    (tmp_path / "reports" / spot_fixes.REPORT_NAME).write_text(spot_fixes.report_csv(rows))
    assert facts_of.spot_fixes() == {"fixed": 1, "listed": 1}
