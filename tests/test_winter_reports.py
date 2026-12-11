"""Riders' snow and ice reports: the rules (`routemaker.winter_reports`), the table
(`core.winter_reports`) and the API. The owner, 2026-12-06: "put a winter weather reporting tool
on the route, current and historic data should be factored in", "0 is only to correct another
report"."""

from datetime import date, timedelta

import pytest

from routemaker import ice_spots
from routemaker import winter_reports as rules

LINE = [(-77.05 + i * 0.001, 38.9) for i in range(20)]
ON = (-77.045, 38.9001)  # about 11 m off the line, 430 m along
OFF = (-77.045, 38.905)  # 550 m off it


class TestRules:
    def test_a_report_costs_more_the_worse_it_is_and_halves_each_day(self) -> None:
        assert [rules.fresh_s(n, 0) for n in rules.LEVELS] == [30, 120, 600, 1800, 3600]
        assert rules.fresh_s(3, 1) == 300
        assert rules.fresh_s(3, 2) == 150

    def test_one_report_alone_adds_at_most_two_minutes_until_a_second_agrees(self) -> None:
        """The owner, 2026-12-06: "Cap what one report adds"."""
        (alone,) = rules.weigh([rules.Report(*ON, 5, 0)], 1.0)
        assert alone.seconds == rules.SINGLE_MAX_S == 120
        (small,) = rules.weigh([rules.Report(*ON, 1, 0)], 1.0)
        assert small.seconds == 30, "under the cap, as it was"
        near = (ON[0] + 0.0002, ON[1])  # about 17 m away
        (both,) = rules.weigh([rules.Report(*ON, 5, 0), rules.Report(*near, 2, 1)], 1.0)
        assert both.seconds == 3600 and both.level == 5
        far = (ON[0] + 0.001, ON[1])  # about 87 m: another spot
        apart = rules.weigh([rules.Report(*ON, 5, 0), rules.Report(*far, 5, 0)], 1.0)
        assert [p.seconds for p in apart] == [120, 120]
        days_apart = rules.weigh([rules.Report(*ON, 5, 0), rules.Report(*near, 5, 3)], 1.0)
        assert days_apart[0].seconds == 120
        # A report of another level beside it agrees that there is snow or ice there.
        pair = [rules.Report(*near, 3, 0), rules.Report(*near, 3, 0)]
        (spot,) = rules.weigh([rules.Report(*ON, 5, 0), *pair], 1.0)
        assert spot.seconds == 3600 and spot.level == 5

    def test_a_spot_on_the_line_is_found_with_its_metres_along_and_one_off_it_is_not(self) -> None:
        priced = rules.weigh([rules.Report(*ON, 2, 0), rules.Report(*OFF, 5, 0)], 1.0)
        found = rules.on_route(LINE, priced)
        assert [p.level for _at, p in found] == [2]
        assert found[0][0] == pytest.approx(433, abs=5)

    def test_a_cleared_or_week_old_report_is_history_priced_by_its_days_and_the_ice(self) -> None:
        past = [rules.Report(*ON, 4, 20), rules.Report(*ON, 2, 30), rules.Report(*ON, 3, 2, True)]
        (spot,) = rules.weigh(past, 2.0)
        assert spot.level is None and spot.seconds == 3 * 30 * 2.0
        assert rules.weigh(past, 0.0) == []
        assert rules.weigh([rules.Report(*ON, 5, 800)], 1.0) == []

    def test_a_report_corrected_the_day_it_was_made_is_not_history(self) -> None:
        wrong = rules.Report(*ON, 4, 20, cleared=True, corrected=True)
        assert rules.weigh([wrong], 2.0) == []

    def test_a_city_of_reports_off_the_line_is_not_measured(self, monkeypatch) -> None:
        measured = []
        real = rules.along
        monkeypatch.setattr(rules, "along", lambda *a: measured.append(a) or real(*a))
        far = [
            rules.Priced(-77.04 + i * 1e-4, 38.91 + j * 1e-4, 60.0, 2, 0)
            for i in range(30)
            for j in range(30)
        ]
        near = rules.Priced(*ON, 60.0, 2, 0)
        assert [p for _at, p in rules.on_route(LINE, [*far, near])] == [near]
        assert len(measured) == 1

    def test_one_spot_reported_twice_today_counts_once_at_its_worst(self) -> None:
        (spot,) = rules.weigh([rules.Report(*ON, 1, 0), rules.Report(*ON, 3, 0)], 1.0)
        assert spot.level == 3

    def test_fresh_reports_read_a_level_by_themselves(self) -> None:
        def level(*reports):
            return rules.level_from(rules.on_route(LINE, rules.weigh(list(reports), 0.0)))

        assert level(rules.Report(*ON, 1, 0)) == "possible"
        assert level(rules.Report(*ON, 2, 1)) == "likely"
        assert level(rules.Report(*ON, 5, 3)) is None
        assert level(rules.Report(*OFF, 5, 0)) is None

    def test_reported_spots_join_the_ice_spots_with_their_price(self) -> None:
        found = ice_spots.reported(LINE, rules.weigh([rules.Report(*ON, 3, 1)], 1.0))
        # A level 3 a day old is 300 s, held to SINGLE_MAX_S while no second report agrees.
        assert ice_spots.report_s(found) == 120
        (out,) = ice_spots.public(found)
        assert out["kind"] == "report" and out["level"] == 3 and out["days_ago"] == 1


@pytest.mark.django_db
class TestTable:
    DAY = date(2026, 12, 6)

    def test_a_report_keeps_a_spot_a_day_and_a_level_and_nothing_else(self) -> None:
        from core import winter_reports
        from core.models import WinterReport

        winter_reports.record(-77.0312345678, 38.9012345678, 3, self.DAY)
        (row,) = WinterReport.objects.all()
        assert (row.lon, row.lat, row.day, row.level) == (-77.03123, 38.90123, self.DAY, 3)
        assert {f.name for f in WinterReport._meta.get_fields()} == {
            "id",
            "lon",
            "lat",
            "day",
            "level",
            "cleared",
            "mark",
        }
        assert row.mark == "", "no token sent: nothing of the sender kept"

    def test_one_page_reporting_a_spot_twice_counts_once(self) -> None:
        """The owner, 2026-12-09: "a once per session anonymized token to mark a device"."""
        from core import winter_reports
        from core.models import WinterReport

        mine, other = "a" * 32, "b" * 32
        winter_reports.record(-77.03, 38.9, 5, self.DAY, token=mine)
        winter_reports.record(-77.0301, 38.9, 5, self.DAY, token=mine)
        (row,) = WinterReport.objects.all()
        # The token is not kept: a digest with the row's own key, so no two rows share one.
        assert row.mark and mine not in row.mark and row.mark == winter_reports._mark(mine, row.pk)
        (alone,) = rules.weigh(winter_reports.within([(-77.03, 38.9)], self.DAY), 1.0)
        assert alone.seconds == rules.SINGLE_MAX_S, "tapped twice: still one report"
        # The same page changing its mind corrects its own row.
        winter_reports.record(-77.03, 38.9, 3, self.DAY, token=mine)
        assert [r.level for r in WinterReport.objects.all()] == [3]
        # Another page's report is a second rider's, and agrees.
        winter_reports.record(-77.03, 38.9, 3, self.DAY, token=other)
        assert WinterReport.objects.count() == 2
        (spot,) = rules.weigh(winter_reports.within([(-77.03, 38.9)], self.DAY), 1.0)
        assert spot.seconds == rules.LEVEL_S[3]
        # Elsewhere, and on another day, the same page's report is its own row.
        winter_reports.record(-77.2, 38.9, 2, self.DAY, token=mine)
        winter_reports.record(-77.03, 38.9, 3, self.DAY + timedelta(days=1), token=mine)
        assert WinterReport.objects.count() == 4
        assert len({r.mark for r in WinterReport.objects.all()}) == 4

    def test_a_token_that_is_not_one_is_read_as_none(self) -> None:
        from core import winter_reports

        assert winter_reports.token_of("0123456789abcdef" * 2) == "0123456789abcdef" * 2
        for bad in (None, 7, "", "short", "G" * 32, "a" * 33, {"a": 1}):
            assert winter_reports.token_of(bad) is None

    def test_a_second_report_agrees_and_a_third_the_same_adds_nothing(self) -> None:
        from core import winter_reports
        from core.models import WinterReport

        winter_reports.record(-77.03, 38.9, 4, self.DAY)
        (alone,) = rules.weigh(winter_reports.within([(-77.03, 38.9)], self.DAY), 1.0)
        assert alone.seconds == rules.SINGLE_MAX_S
        winter_reports.record(-77.0301, 38.9, 4, self.DAY)
        winter_reports.record(-77.0302, 38.9, 4, self.DAY)
        assert WinterReport.objects.count() == winter_reports.SAME_MAX == 2
        (spot,) = rules.weigh(winter_reports.within([(-77.03, 38.9)], self.DAY), 1.0)
        assert spot.seconds == rules.LEVEL_S[4], "two reports agree: full price"

    def test_a_zero_clears_the_reports_near_it_and_keeps_them_as_history(self) -> None:
        from core import winter_reports
        from core.models import WinterReport

        winter_reports.record(-77.03, 38.9, 4, self.DAY - timedelta(days=1))
        winter_reports.record(-77.2, 38.9, 2, self.DAY)
        assert winter_reports.near_level(-77.0301, 38.9, self.DAY) == 4
        assert winter_reports.record(-77.0301, 38.9, 0, self.DAY) == {"saved": True, "cleared": 1}
        assert winter_reports.near_level(-77.0301, 38.9, self.DAY) is None
        assert WinterReport.objects.count() == 2
        found = winter_reports.within([(-77.03, 38.9)], self.DAY)
        assert [(r.level, r.cleared) for r in found] == [(4, True)]

    def test_a_zero_with_nothing_near_keeps_no_row(self) -> None:
        from core import winter_reports
        from core.models import WinterReport

        assert winter_reports.record(-77.03, 38.9, 0, self.DAY)["cleared"] == 0
        assert WinterReport.objects.count() == 0

    def test_the_stamp_changes_with_a_report_and_with_a_clearing(self) -> None:
        from core import winter_reports

        first = winter_reports.stamp()
        winter_reports.record(-77.03, 38.9, 2, self.DAY)
        second = winter_reports.stamp()
        winter_reports.record(-77.03, 38.9, 0, self.DAY)
        assert len({first, second, winter_reports.stamp()}) == 3

    def test_a_plan_not_for_ice_reads_and_keys_on_the_fresh_reports_alone(self) -> None:
        """Review 2026-12-06: every bike plan weighed two winters of reports, and any report
        anywhere cleared every cached plan."""
        from core import winter_reports

        winter_reports.record(-77.03, 38.9, 3, self.DAY - timedelta(days=5))
        winter_reports.record(-77.031, 38.9, 2, self.DAY - timedelta(days=1))
        winter_reports.record(-77.032, 38.9, 1, self.DAY)
        fresh = winter_reports.fresh_within([(-77.03, 38.9)], self.DAY)
        assert sorted(r.level for r in fresh) == [1, 2]
        before = winter_reports.stamp(fresh_only=True, day=self.DAY)
        winter_reports.record(-77.2, 38.9, 4, self.DAY - timedelta(days=3))
        assert winter_reports.stamp(fresh_only=True, day=self.DAY) == before
        winter_reports.record(-77.2, 38.9, 4, self.DAY)
        added = winter_reports.stamp(fresh_only=True, day=self.DAY)
        assert added != before
        winter_reports.record(-77.2, 38.9, 0, self.DAY)
        assert winter_reports.stamp(fresh_only=True, day=self.DAY) != added

    def test_the_cache_keys_a_plan_on_the_fresh_reports_or_all_of_them_for_ice(
        self, monkeypatch
    ) -> None:
        from core import route_cache, winter_reports

        asked = []
        monkeypatch.setattr(
            winter_reports, "stamp", lambda fresh_only=False: asked.append(fresh_only) or ""
        )
        route_cache.winter_stamp(ice=False)
        route_cache.winter_stamp(ice=True)
        assert asked == [True, False]

    def test_a_long_loop_reads_the_reports_as_far_as_it_may_go(self) -> None:
        """Review 2026-12-06: a 30 km loop from one start read only reports within 5.5 km."""
        from core import winter_reports

        winter_reports.record(-77.03, 38.99, 3, self.DAY)  # 10 km north of the start
        start = [(-77.03, 38.9)]
        assert winter_reports.within(start, self.DAY) == []
        assert [r.level for r in winter_reports.within(start, self.DAY, reach_m=30_000)] == [3]

    def test_reports_past_two_winters_are_deleted(self) -> None:
        from core import winter_reports
        from core.models import WinterReport

        winter_reports.record(-77.03, 38.9, 2, self.DAY - timedelta(days=rules.MEMORY_DAYS + 1))
        winter_reports.record(-77.03, 38.9, 3, self.DAY - timedelta(days=rules.MEMORY_DAYS))
        assert winter_reports.prune(self.DAY) == 1
        assert list(WinterReport.objects.values_list("level", flat=True)) == [3]


@pytest.mark.django_db
class TestApi:
    HEADERS = {"HTTP_SEC_FETCH_SITE": "same-origin"}

    def send(self, client, body):
        return client.post(
            "/api/winter-reports", data=body, content_type="application/json", **self.HEADERS
        )

    def test_a_report_is_saved_then_seen_near_then_cleared_by_a_zero(self, client) -> None:
        from core.models import WinterReport

        spot = {"lon": -77.03, "lat": 38.9}
        assert self.send(client, {**spot, "level": 3}).json() == {"saved": True, "cleared": 0}
        near = client.get("/api/winter-reports/near", spot, **self.HEADERS)
        assert near.json() == {"level": 3}
        assert self.send(client, {**spot, "level": 0}).json() == {"saved": True, "cleared": 1}
        assert client.get("/api/winter-reports/near", spot, **self.HEADERS).json() == {
            "level": None
        }
        assert WinterReport.objects.count() == 1

    def test_the_same_page_sending_twice_keeps_one_row(self, client) -> None:
        from core.models import WinterReport

        body = {"lon": -77.03, "lat": 38.9, "level": 5, "token": "c" * 32}
        assert self.send(client, body).json() == {"saved": True, "cleared": 0}
        assert self.send(client, body).json() == {"saved": True, "cleared": 0}
        assert WinterReport.objects.count() == 1
        # A token that is not one is ignored, not refused: the report still counts.
        assert self.send(client, {**body, "token": "nope"}).status_code == 200
        assert WinterReport.objects.count() == 2

    def test_the_map_gets_the_current_reports_in_its_box_and_no_cleared_or_old_ones(
        self, client
    ) -> None:
        """The owner, 2026-12-06: "The community snow reports should show up on the map too"."""
        from core import report_log, winter_reports

        today = report_log.today()
        winter_reports.record(-77.03, 38.9, 2, today)
        winter_reports.record(-77.05, 38.92, 5, today - timedelta(days=2))
        winter_reports.record(-77.04, 38.91, 4, today - timedelta(days=30))
        winter_reports.record(-76.5, 39.3, 3, today)
        winter_reports.record(-77.06, 38.93, 3, today)
        winter_reports.record(-77.06, 38.93, 0, today)
        box = {"west": -77.2, "south": 38.8, "east": -76.9, "north": 39.0}
        found = client.get("/api/winter-reports", box, **self.HEADERS).json()["reports"]
        assert found == [
            {"lon": -77.05, "lat": 38.92, "level": 5, "days_ago": 2},
            {"lon": -77.03, "lat": 38.9, "level": 2, "days_ago": 0},
        ]
        upside_down = {**box, "west": -76.9, "east": -77.2}
        assert client.get("/api/winter-reports", upside_down, **self.HEADERS).json() == {
            "reports": []
        }

    @pytest.mark.parametrize(
        "body",
        [
            {"lon": -77.03, "lat": 38.9, "level": 6},
            {"lon": -77.03, "lat": 38.9, "level": "3"},
            {"lon": -77.03, "lat": 38.9},
            {"lon": 2.35, "lat": 48.85, "level": 2},
            {"lon": "x", "lat": 38.9, "level": 2},
        ],
    )
    def test_a_report_that_is_not_one_is_refused_and_nothing_kept(self, client, body) -> None:
        from core.models import WinterReport

        assert self.send(client, body).status_code == 400
        assert WinterReport.objects.count() == 0
