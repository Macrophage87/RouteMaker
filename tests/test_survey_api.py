"""Survey spots over the api (core.survey_spots): the layer, the questions, answers and the count.

Against a real live segment table (the `segment_schemas` fixture), with a two-spot list in place
of the committed file.
"""

from __future__ import annotations

import uuid

import pytest
from django.apps import apps
from django.test import Client
from test_accounts import addr, send, signed_in
from test_segment_info_api import insert

from core import survey_spots
from core.models import SurveyAnswer, SurveyAnswerCode, SurveyDaySalt, SurveyTally, User

db = pytest.mark.django_db

A = survey_spots.Spot(
    "s101",
    "Ohio Drive Southwest",
    "DC",
    "District of Columbia",
    ("traffic", "speed_sign"),
    101,
    (1.5, 2.5),
)
B = survey_spots.Spot(
    "s202",
    "4th Street Northeast",
    "DC",
    "District of Columbia",
    ("bike_lane", "traffic"),
    202,
    (2.0, 3.5),
)
BOX = {"west": -77.1, "south": 38.8, "east": -76.9, "north": 39.0}


@pytest.fixture
def spots(segment_schemas, monkeypatch):
    live, _ = segment_schemas
    insert(live, 101, [(-77.04, 38.87), (-77.02, 38.87)])
    insert(live, 202, [(-77.00, 38.92), (-77.00, 38.94)])
    monkeypatch.setattr(survey_spots, "spots", lambda: {A.id: A, B.id: B})
    survey_spots._points.clear()
    yield
    survey_spots._points.clear()


def answer(client, csrf, spot="s101", **answers):
    return send(client, "post", "/api/survey/answer", {"spot": spot, "answers": answers}, csrf)


@db
class TestLayer:
    def test_spots_in_view_at_the_middle_of_their_way(self, client, spots) -> None:
        got = client.get("/api/survey/spots", BOX, **addr()).json()["spots"]
        assert [s["id"] for s in got] == ["s101", "s202"]
        assert got[0]["lon"] == pytest.approx(-77.03) and got[0]["lat"] == pytest.approx(38.87)
        assert got[0]["road"] == "Ohio Drive Southwest"

    def test_a_spot_outside_the_view_is_left_out(self, client, spots) -> None:
        box = {**BOX, "north": 38.9}
        got = client.get("/api/survey/spots", box, **addr()).json()["spots"]
        assert [s["id"] for s in got] == ["s101"]

    def test_near_is_nearest_first(self, client, spots) -> None:
        got = client.get(
            "/api/survey/near", {"lat": 38.93, "lon": -77.0, "miles": 10}, **addr()
        ).json()
        assert [s["id"] for s in got["spots"]] == ["s202", "s101"]
        assert got["spots"][0]["away_mi"] < 0.1

    def test_questions_start_with_when(self, client, spots) -> None:
        got = client.get("/api/survey/spots/s202/questions", **addr()).json()["questions"]
        assert [q["key"] for q in got] == ["when", "time", "bike_lane", "traffic"]
        assert client.get("/api/survey/spots/nope/questions", **addr()).status_code == 404


@db
class TestAnswers:
    def test_signed_out_cannot_answer(self, client, spots) -> None:
        r = client.post("/api/survey/answer", {}, content_type="application/json", **addr())
        assert r.status_code in (401, 403)
        assert not SurveyAnswer.objects.exists()

    def test_signed_out_with_a_token_is_401(self, spots) -> None:
        client = Client(enforce_csrf_checks=True)
        token = "a" * 32  # a CSRF secret, as the cookie and the header both carry it
        client.cookies["csrftoken"] = token
        r = answer(client, token, when="today")
        assert r.status_code == 401, "signed_in_only, not only the CSRF check, refuses it"
        assert not SurveyAnswer.objects.exists() and not SurveyTally.objects.exists()

    def test_an_answer_is_kept_without_the_account(self, spots) -> None:
        client, user, csrf = signed_in()
        r = answer(client, csrf, when="today", time="pm_rush", traffic="steady")
        assert r.status_code == 200
        assert r.json() == {"answered": 1, "count": 1, "done": []}
        row = SurveyAnswer.objects.get()
        assert row.answers == {"when": "today", "time": "pm_rush", "traffic": "steady"}
        assert not hasattr(row, "user_id"), "an answer keeps no account"
        assert isinstance(row.pk, uuid.UUID), "a random key: no matching by id order"
        # Everyone gets the same list: the page leaves out the spots answered on that device.
        got = client.get("/api/survey/spots", BOX, **addr()).json()["spots"]
        assert [s["id"] for s in got] == ["s101", "s202"]

    def test_no_row_keeps_an_account_with_a_spot(self, spots) -> None:
        client, user, csrf = signed_in()
        answer(client, csrf, when="today", traffic="steady")
        answer(client, csrf, spot="s202", when="month", bike_lane="painted")
        # Every table that points at an account: none holds a spot id beside it.
        for model in apps.get_app_config("core").get_models():
            to_user = [
                f.name
                for f in model._meta.concrete_fields
                if f.is_relation and f.related_model is User
            ]
            if not to_user:
                continue
            for row in model.objects.values():
                text = str(row)
                assert "s101" not in text and "s202" not in text, model.__name__
        assert SurveyTally.objects.filter(user=user).values("answered", "counted").get() == {
            "answered": 2,
            "counted": 1,
        }

    def test_only_today_counts(self, spots) -> None:
        client, user, csrf = signed_in()
        answer(client, csrf, when="month", traffic="quiet")
        r = answer(client, csrf, spot="s202", when="today", bike_lane="painted")
        assert r.json() == {"answered": 2, "count": 1, "done": []}
        assert client.get("/api/me/survey", **addr()).json()["count"] == 1

    def test_one_answer_per_spot_per_day(self, spots) -> None:
        client, user, csrf = signed_in()
        assert answer(client, csrf, when="today", traffic="quiet").status_code == 200
        r = answer(client, csrf, when="today", traffic="heavy")
        assert r.status_code == 409
        assert SurveyAnswer.objects.count() == 1
        assert SurveyTally.objects.values("answered", "counted").get() == {
            "answered": 1,
            "counted": 1,
        }
        # Another spot, and another rider at the same spot, are answered as usual.
        assert answer(client, csrf, spot="s202", when="today").status_code == 200
        other, _u, other_csrf = signed_in()
        assert answer(other, other_csrf, when="today").status_code == 200

    def test_the_day_s_code_names_no_account_or_spot(self, spots) -> None:
        client, user, csrf = signed_in()
        answer(client, csrf, when="today", traffic="quiet")
        (row,) = SurveyAnswerCode.objects.values()
        assert set(row) == {"code", "day"}, "a one-way code and its day, nothing else"
        assert "s101" not in row["code"] and str(user.pk) != row["code"]
        assert len(row["code"]) == 64

    def test_codes_and_salts_go_once_their_day_is_over(self, spots) -> None:
        from datetime import timedelta

        from core import report_log

        client, user, csrf = signed_in()
        answer(client, csrf, when="today", traffic="quiet")
        today = report_log.today()
        yesterday = today - timedelta(days=1)
        SurveyAnswerCode.objects.update(day=yesterday)
        SurveyDaySalt.objects.update(day=yesterday)
        assert survey_spots.prune(today) == 1
        assert not SurveyAnswerCode.objects.exists() and not SurveyDaySalt.objects.exists()
        # A new day, a new salt: the same rider may answer the spot again.
        assert answer(client, csrf, when="today", traffic="heavy").status_code == 200
        assert SurveyTally.objects.get().answered == 2
        assert SurveyDaySalt.objects.get().day == today

    @pytest.mark.parametrize(
        "answers",
        [
            {"traffic": "quiet"},
            {"when": "today", "lanes": "2"},
            {"when": "today", "traffic": "x"},
            {"when": "today", "time": "08:15"},
        ],
    )
    def test_bad_answers_are_refused(self, spots, answers) -> None:
        client, user, csrf = signed_in()
        r = send(client, "post", "/api/survey/answer", {"spot": "s101", "answers": answers}, csrf)
        assert r.status_code == 400
        assert not SurveyAnswer.objects.exists() and not SurveyTally.objects.exists()

    def test_an_unknown_spot_is_refused(self, spots) -> None:
        client, user, csrf = signed_in()
        assert answer(client, csrf, spot="s999", when="today").status_code == 400

    def test_a_write_needs_the_csrf_token(self, spots) -> None:
        client, user, _csrf = signed_in()
        assert answer(client, None, when="today").status_code == 403

    def test_the_count_goes_with_the_account(self, spots) -> None:
        client, user, csrf = signed_in()
        answer(client, csrf, when="today")
        user.delete()
        assert not SurveyTally.objects.exists()
        assert SurveyAnswer.objects.count() == 1, "the answer itself stays: it names no one"


@db
def test_a_host_without_spots_says_so(client, monkeypatch) -> None:
    def gone():
        raise survey_spots.Unavailable("no survey spot file")

    monkeypatch.setattr(survey_spots, "spots", gone)
    survey_spots._points.clear()
    assert client.get("/api/survey/spots", BOX, **addr()).status_code == 503
    near = {"lat": 38.9, "lon": -77.0, "miles": 1}
    assert client.get("/api/survey/near", near, **addr()).status_code == 503


@pytest.mark.django_db(transaction=True)
def test_the_kept_done_lists_become_counts() -> None:
    """The migration keeps each account's count and drops which spots it answered."""
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    def migrate(target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target or executor.loader.graph.leaf_nodes("core"))

    _client, user, _csrf = signed_in()
    try:
        migrate([("core", "0083_network_figure_views")])
        with connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO survey_done (user_id, spot_id, counted) VALUES (%s, %s, %s)",
                [(user.pk, "s101", True), (user.pk, "s202", False), (user.pk, "s303", True)],
            )
        migrate(None)
        row = SurveyTally.objects.get(user=user)
        assert (row.answered, row.counted) == (2 + 1, 2)
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('survey_done')")
            assert cursor.fetchone() == (None,), "the per-spot rows are gone"
    finally:
        migrate(None)
