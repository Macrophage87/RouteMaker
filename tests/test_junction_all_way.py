"""All-way stops on the map from its first dot zoom (the owner, 2026-12-11: "Rated 3+ plus
signals, all-way stops"): `manage.py mark_all_way_stops` asks the router once a stop-signed
junction (`core.junction_facts.all_way_at`) and stores the answer (`JunctionAllWay`); the map's
view shows the stored ones whatever their level (`core.junction_raters.in_box`), named an all-way
stop at once, and the card's facts fall back on it where the router is silent.

The router is a fake: `core.segment_info.locate_edges_many` (and `locate_edges`) replaced.
"""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.utils import timezone
from test_junction_facts import arriving
from test_segment_info_api import fresh_client

db = pytest.mark.django_db

A = (-77.0, 38.9)  # j1: four ways in, each stopping
B = (-77.003, 38.9)  # j2: a stop sign on the side street only
C = (-77.006, 38.9)  # j3: a signal and a stop sign
D = (-77.009, 38.9)  # j4: a yield sign


def four_way(at, stops=(True, True, True, True)):
    return [
        arriving(way, heading, stop=stop, at=at)
        for (way, heading), stop in zip(((1, 0), (1, 180), (2, 90), (2, 270)), stops, strict=True)
    ]


def rater(junction, node, at, control, level=2.0):
    from core.models import JunctionRater

    return JunctionRater.objects.create(
        junction=junction,
        node=node,
        location=Point(*at, srid=4326),
        control=control,
        cross_stress=level,
        cross_delay_s=10.0,
    )


def stored() -> dict[str, bool]:
    from core.models import JunctionAllWay

    return dict(JunctionAllWay.objects.values_list("junction", "all_way"))


@pytest.fixture
def router(monkeypatch):
    """The router's edges by spot; `down` fails every request, `silent_at` those asking a spot."""
    from core import segment_info
    from core.management.commands import mark_all_way_stops as command

    class Fake:
        edges: dict[tuple[float, float], list[dict]] = {}
        down = False
        silent_at: set = set()
        # Requests answered before `silent_at` applies (the checks' own probe).
        spare = 0
        asked: list[tuple[float, float]] = []

    def many(spots, costing, timeout_s=None):
        assert costing == "bicycle"
        assert len(spots) <= segment_info.LOCATE_MANY
        Fake.spare -= 1
        if Fake.down or (Fake.spare < 0 and Fake.silent_at & set(spots)):
            raise segment_info.RouterSilent("down")
        Fake.asked.extend(spots)
        return [Fake.edges.get(s, []) for s in spots]

    def one(lat, lon, costing, timeout_s=None):
        if Fake.down:
            raise segment_info.RouterSilent("down")
        return Fake.edges.get((lon, lat), [])

    Fake.edges = {A: four_way(A), B: four_way(B, (True, False, True, False))}
    monkeypatch.setattr(segment_info, "locate_edges_many", many)
    monkeypatch.setattr(segment_info, "locate_edges", one)
    monkeypatch.setattr(command, "BATCH", 2)
    monkeypatch.setattr(command, "RETRY_AFTER_S", 0.0)
    return Fake


def run(tmp_path, *args) -> tuple[str, str]:
    out, err = io.StringIO(), io.StringIO()
    call_command(
        "mark_all_way_stops", "--log", str(tmp_path / "run.log"), *args, stdout=out, stderr=err
    )
    return out.getvalue(), err.getvalue()


def junctions() -> None:
    rater("j1", 1, A, "stop")
    rater("j2", 2, B, "stop")
    rater("j3", 3, C, "signal")
    rater("j3", 4, (C[0] + 0.0001, C[1]), "stop")
    rater("j4", 5, D, "yield")


@db
def test_the_command_stores_each_stop_signed_junctions_answer(tmp_path, router) -> None:
    junctions()
    out, err = run(tmp_path)
    lines = out.splitlines()
    assert lines[:4] == [
        f"Test 1 of 4: the log can be written ({tmp_path / 'run.log'}) ... PASS",
        "Test 2 of 4: the all-way table is in the database ... PASS",
        "Test 3 of 4: stop-signed junctions are loaded (2 stop-signed, 2 to ask) ... PASS",
        lines[3],
    ]
    assert lines[3].startswith("Test 4 of 4: the router answers (2 spots in ")
    assert lines[4] == "ALL 4 TESTS PASSED. You can walk away."
    assert "Asked 2 junctions in" in out and "1 all-way stops" in out
    assert lines[-1] == f"mark_all_way_stops: PASSED. Log: {tmp_path / 'run.log'}"
    assert err == ""
    # A signal is never asked about, nor a yield sign.
    assert stored() == {"j1": True, "j2": False}
    assert (tmp_path / "run.log").read_text().splitlines()[-1] == lines[-1]

    # Again: nothing left to ask (the probe asks the fallback spot only).
    router.asked.clear()
    out, _ = run(tmp_path)
    assert "(2 stop-signed, 0 to ask)" in out and "Asked 0 junctions" in out
    assert A not in router.asked and B not in router.asked

    # A reload of the ratings: its junctions are asked again, and the answer kept meanwhile.
    from core.models import JunctionRater

    JunctionRater.objects.filter(junction="j2").update(
        loaded_at=timezone.now() + timedelta(seconds=5)
    )
    router.edges[B] = four_way(B)
    out, _ = run(tmp_path)
    assert "(2 stop-signed, 1 to ask)" in out
    assert stored() == {"j1": True, "j2": True}

    # After a map rebuild, --again asks every one.
    router.edges[A] = four_way(A, (True, True, True, False))
    out, _ = run(tmp_path, "--again")
    assert "(2 stop-signed, 2 to ask)" in out
    assert stored() == {"j1": False, "j2": True}

    # A junction no longer stop-signed loses its row.
    JunctionRater.objects.filter(junction="j1").update(control="yield")
    out, _ = run(tmp_path)
    assert "1 rows of junctions no longer stop-signed removed" in out
    assert stored() == {"j2": True}


@db
def test_a_silent_router_leaves_the_junction_for_the_next_run(tmp_path, router) -> None:
    junctions()
    # j1 and j2 are one batch's request (BATCH 2): it fails twice, so neither is stored.
    router.silent_at, router.spare = {A}, 1
    with pytest.raises(SystemExit) as stop:
        run(tmp_path)
    assert stop.value.code == 1
    log = (tmp_path / "run.log").read_text()
    assert "The router did not answer for 2 junctions; run the same again" in log
    assert log.splitlines()[-1] == f"mark_all_way_stops: FAILED. Log: {tmp_path / 'run.log'}"
    assert stored() == {}
    router.silent_at = set()
    out, _ = run(tmp_path)
    assert "(2 stop-signed, 2 to ask)" in out and out.rstrip().endswith(
        "PASSED. Log: " + str(tmp_path / "run.log")
    )
    assert stored() == {"j1": True, "j2": False}


@db
def test_the_checks_stop_the_run_first(tmp_path, router) -> None:
    with pytest.raises(SystemExit):
        run(tmp_path)
    log = (tmp_path / "run.log").read_text()
    assert "Test 3 of 4: stop-signed junctions are loaded ... FAIL" in log
    assert "no stop-signed junction is loaded" in log
    assert "Test 4 of 4" not in log
    junctions()
    router.down = True
    with pytest.raises(SystemExit):
        run(tmp_path)
    log = (tmp_path / "run.log").read_text()
    assert "Test 4 of 4: the router answers ... FAIL" in log
    assert stored() == {}


@db
def test_a_stored_all_way_stop_shows_before_the_closest_zoom() -> None:
    from core import junction_raters
    from core.models import JunctionAllWay

    rater("j1", 1, A, "stop")
    rater("j2", 2, B, "stop")
    rater("j3", 3, C, "signal")
    rater("j3", 4, (C[0] + 0.0001, C[1]), "stop")
    JunctionAllWay.objects.create(junction="j1", all_way=True)
    JunctionAllWay.objects.create(junction="j2", all_way=False)
    JunctionAllWay.objects.create(junction="j3", all_way=True)
    box = (-77.02, 38.89, -76.99, 38.91)
    found = junction_raters.in_box(box)["junctions"]
    # j1 rated 2 shows, named an all-way stop at once; j2, asked and not one, waits for the
    # closest zoom; a signal stays a signal.
    assert sorted((j["lon"], j["control"]) for j in found) == [
        (C[0], "signal"),
        (A[0], "all_way_stop"),
    ]
    every = junction_raters.in_box(box, every=True)["junctions"]
    assert sorted(j["control"] for j in every) == ["all_way_stop", "signal", "stop"]
    assert junction_raters.control_key(["stop", junction_raters.ALL_WAY]) == "all_way_stop"
    assert junction_raters.control_key(["signal", junction_raters.ALL_WAY]) == "signal"


@db
def test_the_card_falls_back_on_the_stored_answer_where_the_router_is_silent(router) -> None:
    from core import junction_facts
    from core.models import JunctionAllWay

    rater("j2", 2, B, "stop")
    router.down = True
    assert junction_facts._all_way_at([B], ["stop"], {}, "j2") is False
    JunctionAllWay.objects.create(junction="j2", all_way=True)
    assert junction_facts._all_way_at([B], ["stop"], {}, "j2") is True
    # The router's own answer wins where it gives one.
    router.down = False
    assert junction_facts._all_way_at([B], ["stop"], {}, "j2") is False


def test_many_spots_are_asked_in_one_request(monkeypatch) -> None:
    from core import routing, segment_info

    sent = []

    def transport(url, payload, timeout):
        sent.append(payload)
        return [{"edges": [{"a": 1}, "junk"]}, {"edges": None}]

    monkeypatch.setattr(routing, "_transport", transport)
    assert segment_info.locate_edges_many([(-77.0, 38.9), (-77.1, 38.8)], "bicycle") == [
        [{"a": 1}],
        [],
    ]
    assert [(p["lon"], p["lat"]) for p in sent[0]["locations"]] == [(-77.0, 38.9), (-77.1, 38.8)]
    assert sent[0]["verbose"] is True
    # An answer that is not one a spot is a silent router.
    with pytest.raises(segment_info.RouterSilent):
        segment_info.locate_edges_many([(-77.0, 38.9)], "bicycle")
    with pytest.raises(ValueError):
        segment_info.locate_edges_many([(-77.0, 38.9)] * 51, "bicycle")
    assert segment_info.locate_edges_many([], "bicycle") == []


@db
def test_three_failed_requests_in_a_row_stop_the_run(tmp_path, router, monkeypatch) -> None:
    from core.management.commands import mark_all_way_stops as command

    # One junction a batch, one request a batch: k1 to k3 the router never answers, k4 it would.
    monkeypatch.setattr(command, "BATCH", 1)
    spots = [(-77.0 - 0.003 * n, 38.95) for n in range(4)]
    for n, spot in enumerate(spots, start=1):
        rater(f"k{n}", n, spot, "stop")
    router.silent_at, router.spare = set(spots[:3]), 1
    with pytest.raises(SystemExit) as stop:
        run(tmp_path)
    assert stop.value.code == 1
    log = (tmp_path / "run.log").read_text()
    assert log.count("the router did not answer 1 spots") == 3
    assert "The router failed 3 requests in a row; nothing more was asked: run the same again" in (
        log
    )
    assert log.splitlines()[-1] == f"mark_all_way_stops: FAILED. Log: {tmp_path / 'run.log'}"
    # k4 was never asked after the checks' probe (which asks every spot once), though the
    # router would have answered it.
    assert router.asked.count(spots[3]) == 1
    assert stored() == {}


@db
def test_a_stopped_again_run_goes_on_with_since(tmp_path, router, monkeypatch) -> None:
    import re

    from core.management.commands import mark_all_way_stops as command

    monkeypatch.setattr(command, "BATCH", 1)
    junctions()
    run(tmp_path)
    assert stored() == {"j1": True, "j2": False}

    # A map rebuild: --again asks j1, then the router falls silent at j2 and the run stops.
    router.edges[A] = four_way(A, (True, True, True, False))
    router.edges[B] = four_way(B)
    router.silent_at, router.spare = {B}, 1
    with pytest.raises(SystemExit):
        run(tmp_path, "--again")
    last = (tmp_path / "run.log").read_text().splitlines()[-1]
    found = re.fullmatch(
        r"mark_all_way_stops: FAILED\. Go on with: mark_all_way_stops --since (\S+)\. Log: .*",
        last,
    )
    assert found, last
    since = found.group(1)
    assert stored() == {"j1": False, "j2": False}

    # The --since line asks only what the stopped run had not: j2, not j1 again.
    router.silent_at = set()
    router.asked.clear()
    out, _ = run(tmp_path, "--since", since)
    assert "(2 stop-signed, 1 to ask)" in out
    assert A not in router.asked
    assert stored() == {"j1": False, "j2": True}
    assert out.rstrip().endswith("PASSED. Log: " + str(tmp_path / "run.log"))

    # --again again would start over.
    out, _ = run(tmp_path, "--again")
    assert "(2 stop-signed, 2 to ask)" in out


@db
def test_the_map_view_endpoint_names_a_stored_all_way_stop(client) -> None:
    from core.models import JunctionAllWay

    rater("j1", 1, A, "stop")
    JunctionAllWay.objects.create(junction="j1", all_way=True)
    answer = client.get(
        "/api/junctions/rated", {"bbox": "-77.02,38.89,-76.99,38.91"}, **fresh_client()
    )
    assert answer.status_code == 200, answer.content
    assert [(j["lon"], j["control"]) for j in answer.json()["junctions"]] == [
        (A[0], "all_way_stop")
    ]


@db
def test_a_stale_flag_is_not_read_once_the_stop_sign_is_gone() -> None:
    from core import junction_raters
    from core.models import JunctionAllWay

    # Reloaded as a yield sign, its old all-way answer not yet pruned.
    rater("j1", 1, A, "yield")
    JunctionAllWay.objects.create(junction="j1", all_way=True)
    box = (-77.02, 38.89, -76.99, 38.91)
    assert junction_raters.in_box(box)["junctions"] == []
    every = junction_raters.in_box(box, every=True)["junctions"]
    assert [j["control"] for j in every] == ["yield"]
