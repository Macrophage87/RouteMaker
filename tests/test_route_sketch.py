"""A saved route's row figures (core.route_sketch; backlog 2026-11-12, Plan item 9): the sketch,
climb and quiet share Load route and My routes show, kept on the row and listed with it."""

from __future__ import annotations

import re
from datetime import date

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from test_accounts import ANSWER, LINE, addr, route_body, send, signed_in
from test_shared_routes import body as shared_body

from core import route_posts, route_sketch
from core.models import SavedRoute
from routemaker import unnamed
from routemaker.describe import SERVICE_WORDS, UNNAMED_PATH, UNNAMED_ROAD, UNTRACED_STREET

db = pytest.mark.django_db


def test_the_sketch_fits_the_box_north_up_and_keeps_its_ends() -> None:
    # A line running north-east: its start is bottom left, its end top right.
    out = route_sketch.sketch([[-77.05, 38.90], [-77.04, 38.905], [-77.03, 38.91]])
    assert out is not None
    assert all(0 <= v <= route_sketch.BOX for p in out for v in p)
    (sx, sy), (ex, ey) = out[0], out[-1]
    assert sx < ex and sy > ey
    # The longer side fills the box.
    assert max(p[0] for p in out) - min(p[0] for p in out) == route_sketch.BOX


def test_a_long_line_is_thinned_to_the_cap() -> None:
    import math

    # A 5,000-point wiggle (a GPX file): never more than MAX_POINTS, and no recursion limit.
    line = [[-77.0 + i * 1e-5, 38.9 + 0.002 * math.sin(i / 7)] for i in range(5000)]
    out = route_sketch.sketch(line)
    assert out is not None and 2 <= len(out) <= route_sketch.MAX_POINTS


def test_no_sketch_for_a_point_or_nothing() -> None:
    assert route_sketch.sketch(None) is None
    assert route_sketch.sketch([[-77.0, 38.9]]) is None
    assert route_sketch.sketch([[-77.0, 38.9], [-77.0, 38.9]]) is None


def test_quiet_is_levels_1_and_2_of_all_the_metres() -> None:
    answer = {
        "climb_m": 81.3,
        "stress_m": {"1": 300, "2": 480, "3": 120, "4": 0, "5": 0, "unknown": 100},
    }
    assert route_sketch.quiet_pct(answer) == 78
    assert route_sketch.climb_m(answer) == 81.3
    # A file's line has no answer: no climb or quiet share, said as unknown, never 0.
    assert route_sketch.figures(LINE, None)["climb_m"] is None
    assert route_sketch.figures(LINE, None)["quiet_pct"] is None
    assert route_sketch.figures(LINE, None)["streets"] == []


def test_a_climb_the_answer_does_not_know_is_not_a_figure() -> None:
    # Walk's line (`api._unrouted_line`) has 0 and 0 and no elevation profile.
    walk = {"climb_m": 0.0, "descent_m": 0.0, "distance_m": 900.0, "description": []}
    level = {**walk, "profile": {"m": [0, 900], "elevation_m": [5, 5]}}
    down = {**walk, "descent_m": 12.0}
    assert route_sketch.climb_m(walk) is None
    assert route_sketch.climb_m(level) == 0.0 and route_sketch.climb_m(down) == 0.0
    stats = route_posts.stats_of(walk, "transit", date(2026, 12, 23))
    assert stats["climb_m"] is None and stats["descent_m"] is None


def described(*stretches) -> dict:
    """An answer whose description rides these (street, metres) in order, a turn between."""
    like, entries, at = ANSWER["description"][0], [], 0
    for street, metres in stretches:
        entries.append({**like, "from_m": at, "to_m": at + metres, "street": street})
        at += metres
        crossed = {"kind": "junction", "from_m": at, "to_m": at, "street": "Crossed Road"}
        entries.append({**like, **crossed})
    return {**ANSWER, "description": entries}


def test_the_streets_are_each_once_the_longest_ridden_first() -> None:
    answer = described(
        ("Fern Street", 300),
        ("Rock Creek Trail", 250),
        ("Leland Street", 100),
        ("rock  creek trail", 200),
    )
    assert route_sketch.streets(answer) == ["Rock Creek Trail", "Fern Street", "Leland Street"]


def test_a_way_with_no_name_is_not_a_street() -> None:
    nameless = [
        *(None, "", " ", UNNAMED_PATH, UNNAMED_ROAD, UNTRACED_STREET, "sidewalk"),
        *SERVICE_WORDS.values(),
        *unnamed.NAMES,
    ]
    beside = "path beside Beach Drive Northwest"
    answer = described(*((street, 900) for street in nameless), (beside, 40), ("Alley Street", 30))
    assert route_sketch.streets(answer) == [beside, "Alley Street"]


def test_the_streets_are_few_and_short_and_never_fail_a_save() -> None:
    many = described(*((f"{i} Street", 1000 - i) for i in range(60)), ("x" * 500, 5000))
    out = route_sketch.streets(many)
    assert len(out) == route_sketch.MAX_STREETS
    assert out[0] == "x" * route_sketch.STREET_MAX and out[1] == "0 Street"
    for answer in (None, {}, {"description": None}, {"description": "x"}, {"description": [1]}):
        assert route_sketch.streets(answer) == []
    # A stretch with no distances still names its street.
    bare = {"description": [{"kind": "stretch", "street": "Fern Street"}]}
    assert route_sketch.streets(bare) == ["Fern Street"]


def test_the_ends_are_the_line_s_own_to_4_decimals() -> None:
    line = [[-77.036512345, 38.897654321, 12.0], [-77.05, 38.9], [-77.009949, 38.910051]]
    want = [[-77.0365, 38.8977], [-77.0099, 38.9101]]
    assert route_sketch.ends(line[0], line[-1]) == want
    assert route_sketch.figures(line, None)["ends"] == want
    for bad in (None, [], [1], "ab", [None, 38.9], ["-77", "38"], [True, 38.9], {"lon": 1}):
        assert route_sketch.ends(bad, line[0]) is None and route_sketch.ends(line[0], bad) is None
    for nothing in (None, []):
        assert route_sketch.figures(nothing, None)["ends"] is None


@db
class TestListed:
    def test_a_save_lists_its_figures(self) -> None:
        client, _user, csrf = signed_in()
        assert send(client, "post", "/api/me/routes", route_body(), csrf).status_code == 201
        row = client.get("/api/me/routes", **addr()).json()["routes"][0]
        figures = row["figures"]
        assert figures == route_sketch.figures(LINE, ANSWER)
        assert len(figures["sketch"]) >= 2

    def test_an_older_route_gets_its_figures_when_listed_without_a_new_date(self) -> None:
        client, user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        SavedRoute.objects.filter(pk=rid).update(figures=None)
        before = SavedRoute.objects.get(pk=rid).updated_at
        row = client.get("/api/me/routes", **addr()).json()["routes"][0]
        assert row["figures"]["sketch"]
        kept = SavedRoute.objects.get(pk=rid)
        assert kept.figures == row["figures"]
        assert kept.updated_at == before

    def test_a_route_saved_before_the_streets_and_ends_gets_them_once(self) -> None:
        client, user, csrf = signed_in()
        answer = described(("Fern Street", 300), (UNNAMED_ROAD, 900))
        planned = send(client, "post", "/api/me/routes", route_body(answer=answer), csrf)
        assert planned.json()["figures"]["streets"] == ["Fern Street"]
        file = route_body(source="gpx", gpx="<gpx/>", name="A file")
        file.pop("answer")
        opened = send(client, "post", "/api/me/routes", file, csrf)
        assert opened.status_code == 201, opened.content
        ends = planned.json()["figures"]["ends"]
        assert ends == route_sketch.ends(LINE[0], LINE[-1]) and ends is not None
        # As the release before kept them: figures, but no streets or ends.
        for row in SavedRoute.objects.filter(user=user):
            old = {k: v for k, v in row.figures.items() if k not in ("streets", "ends")}
            SavedRoute.objects.filter(pk=row.pk).update(figures=old)
        dates = dict(SavedRoute.objects.values_list("pk", "updated_at"))

        def listed():
            with CaptureQueriesContext(connection) as asked:
                rows = client.get("/api/me/routes", **addr()).json()["routes"]
            heavy = [q["sql"] for q in asked if '"saved_route"."answer"' in q["sql"]]
            found = {r["id"]: (r["figures"]["streets"], r["figures"]["ends"]) for r in rows}
            return found, len(heavy)

        want = {planned.json()["id"]: (["Fern Street"], ends), opened.json()["id"]: ([], ends)}
        assert listed() == (want, 1)
        # Kept, the file's empty list too: no answer or line is read again, and no date moved.
        assert listed() == (want, 0)
        assert dict(SavedRoute.objects.values_list("pk", "updated_at")) == dates

    def test_adding_them_reads_no_whole_line_and_keeps_the_sketch(self, monkeypatch) -> None:
        """Drawing 200 sketches again took 19 s; the streets are in the answer alone, and the
        database takes the line's first and last vertex."""
        client, _user, csrf = signed_in()
        answer = described(("Fern Street", 300))
        ids = [
            send(client, "post", "/api/me/routes", route_body(answer=answer), csrf).json()["id"]
            for _ in range(2)
        ]
        old = {"sketch": [[1, 2], [3, 4]], "climb_m": 7.0, "quiet_pct": 8}
        SavedRoute.objects.filter(pk=ids[0]).update(figures=old)
        drawn = []
        real = route_sketch.sketch
        monkeypatch.setattr(route_sketch, "sketch", lambda line: drawn.append(1) or real(line))
        with CaptureQueriesContext(connection) as asked:
            rows = client.get("/api/me/routes", **addr()).json()["routes"]
        ends = route_sketch.ends(LINE[0], LINE[-1])
        full = {**old, "streets": ["Fern Street"], "ends": ends}
        assert {r["id"]: r["figures"] for r in rows}[ids[0]] == full
        assert SavedRoute.objects.get(pk=ids[0]).figures == full
        assert drawn == []
        whole = re.compile(r'"saved_route"\."line"(?! ->)')
        assert not [q["sql"] for q in asked if whole.search(q["sql"])]
        # One with no figures at all is still drawn, once.
        SavedRoute.objects.filter(pk=ids[1]).update(figures=None)
        client.get("/api/me/routes", **addr())
        client.get("/api/me/routes", **addr())
        assert drawn == [1]

    @pytest.mark.parametrize("old", [None, {"sketch": None, "climb_m": 7.0, "quiet_pct": 8}])
    def test_a_version_saved_while_the_list_is_read_keeps_its_figures(
        self, monkeypatch, old
    ) -> None:
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        SavedRoute.objects.filter(pk=rid).update(figures=old)
        # As the release before saves it, during a deploy: figures without streets.
        newer = {"sketch": [[0, 0], [9, 9]], "climb_m": 1.0, "quiet_pct": 2}
        real = route_sketch.streets

        def meanwhile(answer):
            SavedRoute.objects.filter(pk=rid).update(figures=newer)
            return real(answer)

        monkeypatch.setattr(route_sketch, "streets", meanwhile)
        client.get("/api/me/routes", **addr())
        assert SavedRoute.objects.get(pk=rid).figures == newer

    def test_a_shared_route_never_carries_the_figures(self) -> None:
        client, _user, csrf = signed_in()
        answer = described(("Fern Street", 300))
        saved = send(client, "post", "/api/me/routes", route_body(answer=answer), csrf).json()
        # A link refuses them, and what another rider is given for one has none.
        sent = shared_body(answer=answer)
        given = {**sent, "figures": saved["figures"]}
        assert send(client, "post", "/api/shared-routes", given, csrf).status_code == 400
        shared = send(client, "post", "/api/shared-routes", sent, csrf)
        assert shared.status_code == 201, shared.content
        read = Client().get(f"/api/shared-routes/{shared.json()['id']}", **addr())
        assert read.status_code == 200 and "figures" not in read.json()
        assert "ends" not in read.json()
        # Another account's list has only its own.
        other, _their, _csrf = signed_in()
        assert other.get("/api/me/routes", **addr()).json()["routes"] == []

    def test_a_new_version_makes_its_figures_again(self) -> None:
        client, _user, csrf = signed_in()
        rid = send(client, "post", "/api/me/routes", route_body(), csrf).json()["id"]
        longer = [*LINE, [-77.0101, 38.9101, 20.0]]
        r = send(client, "post", "/api/me/routes", route_body(line=longer, version_of=rid), csrf)
        assert r.status_code == 200, r.content
        figures = SavedRoute.objects.get(pk=rid).figures
        assert figures["sketch"] == route_sketch.sketch(longer)
        assert figures["ends"] == route_sketch.ends(LINE[0], longer[-1])
        assert figures["ends"] != route_sketch.ends(LINE[0], LINE[-1])
