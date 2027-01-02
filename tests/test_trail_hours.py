"""Trails shut at set hours every day (v0.57.0, `routemaker.trail_hours`): Stephen, 2027-01-02, of
the Zoo Loop Trail, "that trail is closed in the evening and night hours, which vary seasonally"."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from routemaker import lang, trail_hours
from routemaker import workzones as wz
from routemaker.ridetime import ZONE

TRAILS, UPDATED = trail_hours.parse(json.loads(trail_hours.GEODATA.read_text()))
ZOO = next(t for t in TRAILS if t.trail_id == "zoo-loop")
LOOP = [list(p) for p in ZOO.lines[0]]
WAY = 22942285
# On the Rock Creek Trail just south of the loop, and 3 and 10 mi south of it (a degree of
# latitude is 69 mi).
GATE = (-77.0485, 38.9235)
THREE_MI = (-77.0485, 38.9244 - 3 / 69.09)
TEN_MI = (-77.0485, 38.9244 - 10 / 69.09)
NORTH = (-77.0400, 38.9500)
BOX = (-77.06, 38.92, -77.04, 38.93)


def local(*args) -> datetime:
    return datetime(*args, tzinfo=ZONE).astimezone(UTC)


def real(now: datetime) -> list[wz.Zone]:
    return trail_hours.real_zones(now, TRAILS)


def shut(at: datetime, now: datetime | None = None) -> list[wz.Zone]:
    return [z for z in real(now or at) if wz.active(z, at)]


def planned(at: datetime, start, **kwargs) -> wz.PlanZones:
    return wz.for_plan(real(at), at, [start, NORTH], {"trail_hours": "current"}, now=at, **kwargs)


class TestTheFile:
    def test_every_trail_is_whole(self) -> None:
        date.fromisoformat(UPDATED)
        for trail in TRAILS:
            assert trail.page.startswith("https://") and trail.road and trail.ways and trail.lines
            assert all(s.opens < s.closes for s in trail.seasons), trail.trail_id
            # The seasons cover each day of a year once, a leap year's included.
            for day in (date(2027, 9, 1) + timedelta(days=n) for n in range(366)):
                held = [s for a, b, s in trail_hours._windows(trail, day) if a <= day <= b]
                assert len(held) == 1, (trail.trail_id, day)

    def test_the_zoo_loop_is_closed_between_its_gates_alone(self) -> None:
        assert LOOP[0] == [-77.04848, 38.92436] and LOOP[-1] == [-77.04611, 38.92588]


class TestTheHours:
    @pytest.mark.parametrize(
        ("moment", "closed"),
        [
            ((2027, 1, 4, 6, 59), True),
            ((2027, 1, 4, 7, 0), False),
            ((2027, 1, 4, 16, 59), False),
            ((2027, 1, 4, 17, 0), True),
            ((2026, 12, 31, 23, 59), True),
            ((2027, 1, 1, 0, 0), True),
            ((2027, 1, 1, 12, 0), False),
            # The last winter day and the first of summer's hours.
            ((2027, 3, 14, 17, 30), True),
            ((2027, 3, 15, 1, 0), True),
            ((2027, 3, 15, 17, 30), False),
            ((2027, 3, 15, 19, 0), True),
            ((2027, 9, 14, 18, 0), False),
            ((2027, 9, 15, 18, 0), True),
            # December 25, all day, and the days beside it.
            ((2026, 12, 24, 12, 0), False),
            ((2026, 12, 25, 12, 0), True),
            ((2026, 12, 26, 12, 0), False),
        ],
    )
    def test_shut_by_one_zone_at_a_time(self, moment, closed) -> None:
        at = local(*moment)
        assert len(shut(at)) == closed
        # And the same seen from months before: a plan for a later day.
        assert len(shut(at, at - timedelta(days=200))) == closed

    def test_the_zones_reach_a_year_ahead_and_keep_their_ids(self) -> None:
        now = local(2027, 1, 2, 12)
        ids = [z.zone_id for z in real(now)]
        assert len(set(ids)) == len(ids)
        assert shut(now + timedelta(days=365, hours=12), now)
        assert set(z.zone_id for z in real(now + timedelta(days=5))) >= set(ids)

    def test_the_words(self) -> None:
        now = local(2027, 1, 4, 20)
        (zone,) = shut(now)
        assert wz.when_text(zone, now, False) == "Closed 5 pm to 7 am each day"
        assert wz.source_text(zone, now) == "nationalzoo.si.edu"
        assert wz.citation(zone) == "Source: nationalzoo.si.edu."
        # Shut on foot too, so no "walk through".
        assert wz.on_it_words(zone) == "Zoo Loop Trail marked closed ahead."
        christmas = local(2026, 12, 25, 12)
        (zone,) = shut(christmas)
        assert wz.when_text(zone, christmas, False) == "Closed today"

    def test_the_road_cards_line(self) -> None:
        said = trail_hours.hours_words
        assert said(WAY, local(2027, 1, 4, 12)) == "Open 7 am to 5 pm"
        assert said(WAY, local(2027, 6, 4, 12)) == "Open 7 am to 7 pm"
        assert said(WAY, local(2027, 12, 25, 12)) == "Closed today"
        assert said(1, local(2027, 1, 4, 12)) is None

    def test_the_file_is_read_again_twice_a_year(self) -> None:
        read = date.fromisoformat(UPDATED)
        assert trail_hours.check_due(read + timedelta(days=trail_hours.STALE_DAYS)) == []
        assert trail_hours.check_due(read + timedelta(days=trail_hours.STALE_DAYS + 1))


class TestThePlan:
    def test_a_night_ride_goes_round_it_and_a_day_ride_does_not(self) -> None:
        assert [z.source for z in planned(local(2027, 1, 4, 20), GATE).excluded] == ["trail_hours"]
        assert not planned(local(2027, 1, 4, 12), GATE).any

    def test_it_is_judged_when_the_ride_gets_there(self) -> None:
        assert not planned(local(2027, 1, 4, 16, 30), GATE).any
        assert planned(local(2027, 1, 4, 16, 30), TEN_MI).excluded
        assert planned(local(2027, 1, 4, 16, 58), GATE).any  # shut before they are through
        assert planned(local(2027, 1, 4, 6, 50), GATE).any
        assert not planned(local(2027, 1, 4, 6, 50), THREE_MI).any

    def test_people_on_foot_are_shut_out_too(self) -> None:
        assert planned(local(2027, 1, 4, 20), GATE, on_foot=True).excluded

    def test_any_other_closure_is_judged_at_the_start(self) -> None:
        at = local(2027, 1, 4, 16, 30)
        (zone,) = shut(local(2027, 1, 4, 20))
        assert wz.reached(zone, at, TEN_MI) > at + timedelta(minutes=60)
        other = wz.Zone(**{**vars(zone), "source": "reviewer"})
        assert wz.reached(other, at, TEN_MI) == at


@pytest.mark.django_db
class TestTheSite:
    @pytest.fixture(autouse=True)
    def _real(self, monkeypatch):
        from core import workzones

        monkeypatch.setattr(trail_hours, "zones", trail_hours.real_zones)
        monkeypatch.setattr(workzones, "_now", lambda: local(2027, 1, 2, 12))
        workzones.forget()
        yield
        workzones.forget()

    def test_the_closure_check_asks_about_it_by_when_the_ride_gets_there(self) -> None:
        from core import workzones

        night = local(2027, 1, 4, 20)
        (row,) = workzones.closures_on(LOOP, at=night, now=night)["closures"]
        assert row["source_key"] == "trail_hours" and row["title"] == "Zoo Loop Trail: closed"
        assert row["text"].endswith("along the route, 5 pm to 7 am each day.")
        early, afternoon = local(2027, 1, 4, 6, 50), local(2027, 1, 4, 16, 30)
        assert workzones.closures_on(LOOP, at=early, now=early)["closures"]
        assert not workzones.closures_on([list(THREE_MI), *LOOP], at=early, now=early)["closures"]
        assert not workzones.closures_on(LOOP, at=afternoon, now=afternoon)["closures"]
        assert workzones.closures_on([list(TEN_MI), *LOOP], at=afternoon, now=afternoon)["closures"]

    def test_the_map_draws_it_shut_and_signs_it_in_the_last_hour(self) -> None:
        from core import workzones

        def drawn(*moment) -> list[tuple]:
            rows = workzones.area_rows(BOX, now=local(*moment), soon=True)
            return [(r["severity"], r.get("soon")) for r in rows]

        assert drawn(2027, 1, 4, 20) == [("red", None)]
        assert drawn(2027, 1, 4, 9) == drawn(2027, 1, 4, 15, 59) == []
        assert drawn(2027, 1, 4, 16, 0) == [("red", "today 5 pm")]
        # One sign, where a night runs into a closed day, the next season or out of either.
        for night in ((2027, 12, 24), (2027, 12, 25), (2027, 3, 14), (2027, 9, 14)):
            assert drawn(*night, 23, 30) == [("red", None)], night

    def test_the_stamp_and_the_route_cache_turn_over_at_opening_and_closing(self) -> None:
        from core import route_cache, workzones

        def stamp(hour, minute=0) -> str:
            return workzones.closures_stamp(local(2027, 1, 4, hour, minute))

        assert stamp(6, 59) != stamp(7) == stamp(16, 59) != stamp(17) == stamp(23)
        for now, edge in (((16, 30), 17), ((6, 30), 7)):
            upcoming = route_cache._closures_part(local(2027, 1, 4, *now))[1]
            assert upcoming == local(2027, 1, 4, edge)

    def test_a_saved_route_is_not_flagged_every_evening(self) -> None:
        from core import saved_route_alerts, workzones

        night = local(2027, 1, 4, 20)
        assert workzones.closures_on(LOOP, at=night, now=night)["closures"]
        assert saved_route_alerts.alerts_for(LOOP, night) == []
        assert saved_route_alerts._in_force(night) == []

    def test_a_spanish_reader(self) -> None:
        from core import cards_es, workzones

        night = local(2027, 1, 4, 20)
        with lang.speaking("es"):
            (row,) = workzones.closures_on(LOOP, at=night, now=night)["closures"]
            assert row["text"].endswith("de 5 pm a 7 am cada día.")
            assert cards_es.words("Hours") == "Horario"
            assert cards_es.words("Open 7 am to 5 pm") == "Abierto de 7 am a 5 pm"
            assert cards_es.words("Open 7:30 am to noon") == "Abierto de 7:30 am a mediodía"
            assert cards_es.words("Closed today") == "Cerrado hoy"


def test_the_road_card_has_the_hours() -> None:
    from test_cards_es import ROUTER, road

    from core import segment_info

    def line(way: int) -> list[str]:
        card = segment_info.describe(road(osm_way_id=way, is_trail_class=True), ROUTER)
        return [r["value"] for r in card["summary"] if r["label"] == "Hours"]

    assert line(WAY)[0].startswith(("Open 7 am to ", "Closed today"))
    assert line(1) == []


def test_the_closure_card_gives_the_tunnel_sidewalk_as_the_other_way() -> None:
    """Stephen, 2027-01-02: "Many people would still take the tunnel"."""
    from core import workzones

    night = datetime(2027, 1, 2, 20, tzinfo=ZONE)
    zone = next(z for z in trail_hours.real_zones(night) if wz.active(z, night))

    def words(effect: str, on_foot: bool = False) -> str:
        return workzones.closure_row(zone, effect, None, night, False, on_foot=on_foot)[
            "effect_text"
        ]

    said = "On your route: no way round found."
    assert words(wz.ON_ROUTE) == f"{said} Or walk your bike on the tunnel sidewalk."
    assert words(wz.ON_ROUTE, on_foot=True) == said
    # The route may be in the tunnel already.
    assert words(wz.ROUTED_ROUND) == "Your route goes round it."
    with lang.speaking("es"):
        assert words(wz.ON_ROUTE).endswith("O camine con su bici por la acera del túnel.")
