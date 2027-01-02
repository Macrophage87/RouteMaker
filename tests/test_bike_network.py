"""The bike network's shape for the zoomed-out map (`pipeline.bike_network`): the owner,
2026-10-23, "If it doesn't connect to anything, don't include it" ... "Or try to see if you
can make a connection through <LTS3 roads", "all these cul-de-sacs. They aren't useful for
transportation", "These bits too" (zoom 10-11) and "make connections across from the MBT to
Rock Creek trail ... Include the minor trails and connections to them"."""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import connection

from core import stress_tiles
from pipeline import bike_network as bn
from pipeline import commuter_streets
from pipeline.schema import ROUTE_LONG_BICYCLE
from routemaker import sidewalks

LON, LAT = -77.03, 38.90
STEP = 0.001  # about 285 ft (87 m) east-west, 365 ft (111 m) north-south


def insert(schema, way, a, b, tier=2, **columns) -> None:
    names = "".join(f", {name}" for name in columns)
    marks = "".join(", %s" for _ in columns)
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            f"stress_rule{names}) VALUES (%s, 0, ST_SetSRID(ST_MakeLine(ST_MakePoint(%s, %s), "
            f"ST_MakePoint(%s, %s)), 4326), %s, 'x'{marks})",
            [way, LON + a[0] * STEP, LAT + a[1] * STEP, LON + b[0] * STEP, LAT + b[1] * STEP,
             tier, *columns.values()],
        )  # fmt: skip


def found(schema, column="overview") -> dict:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT osm_way_id, {column} FROM {schema}.segment")
        return dict(cursor.fetchall())


def lane(schema, way, a, b, tier=2) -> None:
    insert(schema, way, a, b, tier, facility="lane")


@pytest.mark.django_db(transaction=True)
class TestMark:
    def main_lane(self, schema) -> None:
        """A bike lane of about 1,040 m (3,420 ft) along y = 0, cut at x = 3 and x = 6."""
        lane(schema, 1, (0, 0), (3, 0))
        lane(schema, 2, (3, 0), (6, 0))
        lane(schema, 3, (6, 0), (12, 0))

    def test_a_short_bit_joins_the_rest_through_a_calm_street(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.main_lane(staging)
        lane(staging, 10, (3, 3), (5, 3))  # 174 m of lane
        insert(staging, 11, (3, 0), (3, 3), tier=2)  # 333 m at LTS 2
        stats = bn.mark(staging)
        assert found(staging) == {1: 0, 2: 0, 3: 0, 10: 0, 11: bn.OVERVIEW_LINK}
        assert stats["links"] == 1 and stats["orphans"] == 0

    def test_a_short_bit_with_no_calm_way_to_the_rest_is_an_orphan(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.main_lane(staging)
        lane(staging, 10, (3, 3), (5, 3))
        insert(staging, 11, (3, 0), (3, 3), tier=3)  # "<LTS3": not this one
        bn.mark(staging)
        assert found(staging) == {1: 0, 2: 0, 3: 0, 10: bn.OVERVIEW_ORPHAN, 11: 0}

    def test_a_cul_de_sac_is_a_dead_end_and_one_with_a_path_through_is_not(
        self, segment_schemas
    ) -> None:
        _, staging = segment_schemas
        self.main_lane(staging)
        insert(staging, 20, (3, 0), (3, 2), tier=1)  # 222 m, then nothing
        insert(staging, 21, (6, 0), (6, 2), tier=1)  # 222 m, then a path on to a lane
        insert(staging, 22, (6, 2), (6, 5), tier=1, facility="path", is_trail_class=True)
        lane(staging, 23, (0, 5), (6, 5))
        lane(staging, 25, (6, 5), (12, 5))
        insert(staging, 24, (12, 0), (12, 2), tier=1)  # 222 m off a lane's end
        bn.mark(staging)
        marks = found(staging)
        assert marks[20] == bn.OVERVIEW_SPUR and marks[24] == bn.OVERVIEW_SPUR
        assert marks[21] == 0 and marks[22] == 0

    def test_a_sidewalk_does_not_close_a_cul_de_sac(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.main_lane(staging)
        insert(staging, 20, (3, 0), (3, 2), tier=1)
        # A sidewalk from the cul-de-sac's end back to the lane.
        insert(staging, 21, (3, 2), (6, 0), tier=1, is_trail_class=True, roadside=True)
        bn.mark(staging)
        assert found(staging)[20] == bn.OVERVIEW_SPUR

    def test_one_busy_block_on_a_drawn_street_is_bridged(self, segment_schemas) -> None:
        """The owner, 2026-10-23, near NoMa: "So much are broken up"."""
        _, staging = segment_schemas
        lane(staging, 1, (0, 0), (6, 0))
        insert(staging, 2, (6, 0), (8, 0), tier=3)  # 174 m at LTS 3, the street runs on
        lane(staging, 3, (8, 0), (14, 0))
        insert(staging, 4, (6, 0), (6, 2), tier=3)  # a busy cross street: no
        insert(staging, 5, (0, 3), (12, 3), tier=3)  # long and not between drawn ways: no
        stats = bn.mark(staging)
        marks = found(staging)
        assert marks[2] == bn.OVERVIEW_LINK and marks[5] == 0
        assert marks[4] != bn.OVERVIEW_LINK
        assert stats["busy blocks bridged"] == 1

    def test_two_busy_blocks_in_a_row_are_bridged_and_three_are_too_long(
        self, segment_schemas
    ) -> None:
        """8th Street NE and K Street NE broke at two busy blocks in a row."""
        _, staging = segment_schemas
        lane(staging, 1, (0, 0), (6, 0))
        insert(staging, 2, (6, 0), (7, 0), tier=3)  # 87 m each
        insert(staging, 3, (7, 0), (8, 0), tier=4)
        lane(staging, 4, (8, 0), (14, 0))
        lane(staging, 5, (0, 10), (6, 10))
        for way, x in ((6, 6), (7, 7), (8, 8)):  # 261 m in all: over BRIDGE_MAX_M
            insert(staging, way, (x, 10), (x + 1, 10), tier=3)
        lane(staging, 9, (9, 10), (15, 10))
        stats = bn.mark(staging)
        marks = found(staging)
        assert marks[2] == marks[3] == bn.OVERVIEW_LINK
        assert {marks[way] for way in (6, 7, 8)} == {0}
        assert stats["busy blocks bridged"] == 2

    def test_a_busy_block_into_a_t_and_across_an_offset_junction_is_bridged(
        self, segment_schemas
    ) -> None:
        """13th Street NE meets Florida Avenue in a T; E Street NE jogs at 9th Street."""
        _, staging = segment_schemas
        lane(staging, 1, (0, 0), (6, 0))
        insert(staging, 2, (6, 0), (8, 0), tier=3)
        lane(staging, 3, (8, -3), (8, 0))  # the cross street
        lane(staging, 10, (8, 0), (8, 3))
        lane(staging, 4, (-4, 10), (6, 10))  # each side long enough not to be an orphan
        insert(staging, 5, (6, 10), (8, 10), tier=3)
        lane(staging, 6, (8.2, 10.05), (20, 10))  # 18 m on across the junction
        lane(staging, 7, (0, 20), (6, 20))
        insert(staging, 8, (6, 20), (8, 20), tier=3)
        lane(staging, 9, (8, 20.18), (14, 20.18))  # 20 m to the side: a parallel street
        bn.mark(staging)
        marks = found(staging)
        assert marks[2] == marks[5] == bn.OVERVIEW_LINK
        assert marks[8] != bn.OVERVIEW_LINK

    def test_a_busy_street_carrying_on_past_a_crossing_is_not_bridged_and_no_turn_back(
        self, segment_schemas
    ) -> None:
        """The first busy block where a calm street becomes an arterial, crossing a lane, stays
        busy; a run never doubles back, and a loop is no run."""
        _, staging = segment_schemas
        lane(staging, 1, (0, 0), (6, 0))
        insert(staging, 2, (6, 0), (8, 0), tier=3)
        lane(staging, 3, (8, -3), (8, 0))  # a drawn cross street ...
        lane(staging, 4, (8, 0), (8, 3))
        insert(staging, 5, (8, 0), (20, 0), tier=3)  # ... and the busy road carrying on
        lane(staging, 6, (0, 10), (6, 10))
        insert(staging, 7, (6, 10), (8, 10), tier=3)
        insert(staging, 8, (8, 10), (6.5, 10.05), tier=3)  # back alongside: no
        lane(staging, 9, (6.5, 10.05), (0, 10.3))
        insert(staging, 10, (0, 20), (2, 20), tier=3)
        with connection.cursor() as cursor:  # a loop, its two ends on one point
            cursor.execute(
                f"UPDATE {staging}.segment SET geometry = ST_SetSRID(ST_MakeLine(ARRAY["
                f"ST_MakePoint(%s, %s), ST_MakePoint(%s, %s), ST_MakePoint(%s, %s)]), 4326) "
                f"WHERE osm_way_id = 10",
                [LON + 6 * STEP, LAT + 10 * STEP, LON + 6 * STEP, LAT + 11 * STEP,
                 LON + 6 * STEP, LAT + 10 * STEP],
            )  # fmt: skip
        bn.mark(staging)
        marks = found(staging)
        assert {marks[way] for way in (2, 5, 7, 8, 10)} <= {0, bn.OVERVIEW_ORPHAN, bn.OVERVIEW_SPUR}

    def test_a_join_inside_a_bit_that_joins_nothing_is_an_orphan(self, segment_schemas) -> None:
        _, staging = segment_schemas
        lane(staging, 1, (0, 0), (2, 0))
        insert(staging, 2, (2, 0), (3, 0), tier=2, overview=bn.OVERVIEW_LINK)  # from `tidy`
        lane(staging, 3, (3, 0), (5, 0))
        bn.mark(staging)
        assert found(staging) == {1: 2, 2: 2, 3: 2}

    def test_the_live_table_is_refused(self, segment_schemas) -> None:
        live, _ = segment_schemas
        with pytest.raises(Exception, match="live"):
            bn.mark(live)


@pytest.mark.django_db(transaction=True)
class TestStreetStrays:
    """The owner, 2026-12-27, of the city at zoom 12-13: "There's still these tiny little bits
    that show up on higher zooms. Can you take them out"."""

    def city(self, schema) -> None:
        """A grid of plain LTS 2 streets dense enough for the city ladder, which draws none."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {schema}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) SELECT 1000 + row_number() OVER (), 0, ST_SetSRID(ST_MakeLine("
                "ST_MakePoint(%(lon)s + (x + .5) * %(step)s, %(lat)s + (y + .5) * %(step)s), "
                "ST_MakePoint(%(lon)s + (x + .5 + d) * %(step)s, "
                "%(lat)s + (y + 1.5 - d) * %(step)s)), 4326), 2, 'x' "
                "FROM generate_series(-12, 24) AS x, generate_series(-12, 24) AS y, "
                "generate_series(0, 1) AS d",
                {"lon": LON, "lat": LAT, "step": STEP},
            )

    def test_a_bit_joined_only_through_streets_not_drawn_is_left_out(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.city(staging)
        insert(staging, 1, (0, 0), (12, 0), facility="protected")  # 1,040 m
        insert(staging, 2, (0, 5), (3, 5), facility="protected")  # 260 m on its own
        lane(staging, 3, (0, 9), (10, 9))  # 870 m, drawn from z13 ...
        insert(staging, 4, (10, 9), (12, 9), facility="protected")  # ... joining this from z13
        stats = bn.mark_street_strays(staging)
        marks = found(staging, "stray_zoom")
        assert {way: marks[way] for way in (1, 2, 3, 4)} == {1: 0, 2: 13, 3: 0, 4: 12}
        assert {marks[way] for way in marks if way >= 1000} == {0}
        assert stats == {13: 1, 12: 1}

    def test_a_join_to_a_lane_not_drawn_yet_is_left_out_with_it(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.city(staging)
        lane(staging, 1, (0, 0), (12, 0))
        insert(staging, 2, (6, 0), (6, 2), overview=bn.OVERVIEW_LINK)
        bn.mark_street_strays(staging)
        marks = found(staging, "stray_zoom")
        assert marks[1] == 0 and marks[2] == 12

    def test_a_small_gap_does_not_make_a_stray(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.city(staging)
        insert(staging, 1, (0, 0), (10, 0), facility="protected")
        insert(staging, 2, (10.2, 0), (12, 0), facility="protected")  # 17 m on
        insert(staging, 3, (0, 1), (2, 1), facility="protected")  # 111 m away
        bn.mark_street_strays(staging)
        marks = found(staging, "stray_zoom")
        assert (marks[1], marks[2], marks[3]) == (0, 0, 13)

    def test_a_country_street_keeps_the_roads_it_joins(self, segment_schemas) -> None:
        """Outside a city grid every road is drawn from z12, a busy one too."""
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (12, 0), tier=4)
        insert(staging, 2, (3, 0), (3, 2), tier=1)
        insert(staging, 3, (40, 40), (42, 40), tier=1)  # joins nothing
        bn.mark_street_strays(staging)
        assert found(staging, "stray_zoom") == {1: 0, 2: 0, 3: 13}

    def test_a_piece_across_two_boxes_is_judged_whole(self, segment_schemas) -> None:
        """The box edge is at -77.05, x = -20."""
        _, staging = segment_schemas
        insert(staging, 1, (-21, 0), (-15, 0), facility="path", is_trail_class=True)
        insert(staging, 2, (-15, 0), (-9, 0), facility="path", is_trail_class=True)
        insert(staging, 3, (-21, 9), (-19, 9), facility="path", is_trail_class=True)
        insert(staging, 4, (-19, 9), (-17, 9), facility="path", is_trail_class=True)
        bn.mark_street_strays(staging)
        assert found(staging, "stray_zoom") == {1: 0, 2: 0, 3: 13, 4: 13}

    @pytest.mark.parametrize(
        ("columns", "city", "country"),
        [
            ({}, None, 12),
            ({"tier": 4}, None, 12),
            ({"facility": "lane"}, 13, 12),
            ({"facility": "lane", "tier": 3}, None, 12),
            ({"facility": "lane", "facility_shown": "protected"}, 12, 12),
            ({"facility": "path"}, 12, 12),
            ({"bike_popular": 1}, 13, 12),
            ({"bike_popular": 1, "tier": 3}, None, 12),
            ({"bike_popular": 2, "tier": 4}, 12, 12),
            ({"calm_run_m": 90000}, 12, 12),
            ({"calm_run_m": 90000, "tier": 3}, None, 12),
            ({"car_free_when": ["weekend"], "tier": 4}, 12, 12),
            ({"road_link": True}, None, None),
            ({"road_link": True, "overview": 1}, None, None),
            ({"road_link": True, "bike_popular": 2}, 12, 12),
            ({"overview": 1, "tier": 4}, 12, 12),
            ({"overview": 4}, 12, 12),
            ({"overview": 2, "facility": "path"}, None, None),
            ({"overview": 3}, None, None),
            ({"overview": 3, "facility": "lane"}, 13, 13),
            ({"overview": 3, "calm_run_m": 90000}, None, None),
            ({"separate_bikeway": True, "tier": 3, "bike_popular": 3}, None, None),
            ({"separate_bikeway": True, "bike_popular": 3}, 12, 12),
            ({"mtb_only": True, "facility": "path"}, None, None),
            ({"stress_rule": sidewalks.LAST_RESORT_RULE, "facility": "path"}, None, None),
        ],
    )
    def test_the_first_zoom_a_way_is_drawn_at(self, segment_schemas, columns, city, country):
        """As `cityShown` and the layer filters have it (frontend/src/stressStyle.js)."""
        _, staging = segment_schemas
        rule = columns.get("stress_rule", "x")
        rest = {name: value for name, value in columns.items() if name != "stress_rule"}
        insert(staging, 1, (0, 0), (1, 0), **rest)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {staging}.segment SET stress_rule = %s", [rule])
            optional = bn._columns(cursor, staging)
            cursor.execute(
                f"SELECT {bn._drawn_from(optional, 'false')}, {bn._drawn_from(optional, 'true')} "
                f"FROM {staging}.segment AS s"
            )
            assert cursor.fetchone() == (city, country)

    def test_a_built_map_in_staging_is_marked_again(self, segment_schemas, monkeypatch) -> None:
        """`manage.py mark_stray_bits`, on a table whose check knows only 10 and 11."""
        _, staging = segment_schemas
        streets = commuter_streets.Streets({10: frozenset({4}), 11: frozenset()}, {10: [], 11: []})
        monkeypatch.setattr(commuter_streets, "load", lambda: streets)
        insert(staging, 1, (0, 0), (12, 0), stray_zoom=11)  # an old mark, no longer so
        insert(staging, 2, (40, 40), (42, 40), tier=1)
        # A trail of 4.3 miles, and a street on the commuter lists.
        trail = {"tier": 1, "facility": "path", "is_trail_class": True, "trail_run_m": 7000}
        trail["trail_route"] = ROUTE_LONG_BICYCLE
        insert(staging, 3, (0, 80), (80, 80), trail_name="A", **trail)
        insert(staging, 4, (0, 120), (30, 120), tier=1)
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {staging}.segment DROP CONSTRAINT segment_stray_zoom_check, "
                "ADD CONSTRAINT segment_stray_zoom_check CHECK (stray_zoom IN (0, 10, 11))"
            )
        for _ in range(2):
            out = StringIO()
            call_command("mark_stray_bits", stdout=out)
            assert out.getvalue().startswith("PASSED")
            assert found(staging, "stray_zoom") == {1: 0, 2: 13, 3: 8, 4: 9}
            assert found(staging, "bike_popular")[4] == 3

    def test_the_command_waits_for_a_rebuild(self, segment_schemas, monkeypatch) -> None:
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (2, 0))
        monkeypatch.setattr("core.management.commands.mark_stray_bits.rebuilds_going", lambda: [1])
        with pytest.raises(CommandError, match="FAILED: a rebuild"):
            call_command("mark_stray_bits")
        assert found(staging, "stray_zoom") == {1: 0}

    def test_the_command_says_when_no_map_waits(self, segment_schemas) -> None:
        with pytest.raises(CommandError, match="FAILED: there is no map waiting"):
            call_command("mark_stray_bits")

    def test_the_live_table_is_refused(self, segment_schemas) -> None:
        live, _ = segment_schemas
        for work in (bn.mark_street_strays, bn.remark_strays):
            with pytest.raises(Exception, match="live"):
                work(live)


@pytest.mark.django_db(transaction=True)
class TestZoomedOut:
    def test_a_short_bit_is_left_out_at_zoom_11_and_a_long_one_stays(self, segment_schemas) -> None:
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (2, 0), bike_popular=3)  # 174 m
        insert(staging, 2, (0, 5), (23, 5), bike_popular=3)  # 2,000 m
        stats = bn.mark_strays(staging)
        assert found(staging, "stray_zoom") == {1: 11, 2: 9}  # a street waits for zoom 10
        assert stats[11] == 1

    def test_the_widest_views_draw_only_the_longer_trails(self, segment_schemas) -> None:
        """Stephen, 2027-01-02, picked "Trails of 3+ miles" for zoom 9, then asked for "just the
        longer trails" further out: 6 miles at zoom 8 and 10 at zoom 7."""
        _, staging = segment_schemas
        # Each on a long bicycle route, as the zoomed-out tiles keep a run under 5 miles.
        path = {"tier": 1, "facility": "path", "is_trail_class": True, "trail_run_m": 2000}
        path["trail_route"] = ROUTE_LONG_BICYCLE
        # Trail A, 5,200 m in two parts with a gap of 690 m, filled by a bit with its own name.
        insert(staging, 1, (0, 0), (30, 0), trail_name="A Trail", **path)
        insert(staging, 2, (38, 0), (68, 0), trail_name="A Towpath", **path)
        insert(staging, 3, (30, 0), (38, 0), trail_name="B", **path)
        # Trail A's way on along a street, 870 m.
        insert(staging, 6, (68, 0), (78, 0), trail_name="A Trail", bike_popular=3)
        # A side trail of 2,000 m, and a street of 6,000 m.
        insert(staging, 4, (10, 0), (10, 18), trail_name="C", **path)
        insert(staging, 5, (0, 30), (70, 30), trail_name="K", bike_popular=3)
        # A downtown street from one end of trail A to the other, with 90 m of its own path.
        insert(staging, 7, (0, 0), (0, 10), trail_name="Q", bike_popular=3)
        insert(staging, 8, (0, 10), (1, 10), trail_name="Q", **path)
        insert(staging, 9, (1, 10), (60, 0), trail_name="Q", bike_popular=3)
        bn.mark_strays(staging)
        marks = {1: 8, 2: 8, 3: 8, 4: 9, 5: 9, 6: 8, 7: 9, 8: 9, 9: 9}
        assert found(staging, "stray_zoom") == marks

    @pytest.mark.parametrize(
        ("path_end", "road_end", "left_out_at"),
        [(50, 60, 8), (50, 50, 9), (20, 90, 9), (100, 120, 7), (170, 190, 0)],
        ids=["3.2 mi with its road", "2.7 mi", "mostly road", "6.5 mi", "10.3 mi"],
    )
    def test_a_trails_road_section_counts_toward_its_length(
        self, segment_schemas, path_end, road_end, left_out_at
    ) -> None:
        """Stephen, 2027-01-02: "Some have short road sections, but should still be counted"."""
        _, staging = segment_schemas
        path = {"tier": 1, "facility": "path", "is_trail_class": True, "trail_run_m": 2000}
        path["trail_route"] = ROUTE_LONG_BICYCLE
        insert(staging, 1, (0, 0), (path_end, 0), trail_name="A", **path)
        marks = {1: left_out_at}
        if road_end > path_end:
            insert(staging, 2, (path_end, 0), (road_end, 0), trail_name="A", bike_popular=3)
            marks[2] = left_out_at
        bn.mark_strays(staging)
        assert found(staging, "stray_zoom") == marks

    def test_a_road_section_the_map_does_not_draw_still_counts(self, segment_schemas) -> None:
        _, staging = segment_schemas
        path = {"tier": 1, "facility": "path", "is_trail_class": True, "trail_run_m": 2000}
        path["trail_route"] = ROUTE_LONG_BICYCLE
        insert(staging, 1, (0, 0), (50, 0), trail_name="A", **path)  # 2.7 miles
        insert(staging, 2, (50, 0), (60, 0), trail_name="A")
        bn.mark_strays(staging)
        assert found(staging, "stray_zoom") == {1: 8, 2: 0}

    def test_a_bit_left_out_at_zoom_10_but_joined_at_zoom_11(self, segment_schemas) -> None:
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (2, 0), bike_popular=3)  # 174 m of class 3 ...
        # ... on 2,000 m of protected class 2
        insert(staging, 2, (2, 0), (25, 0), bike_popular=2, facility="protected")
        bn.mark_strays(staging)
        assert found(staging, "stray_zoom") == {1: 10, 2: 0}

    def test_a_way_the_map_hides_there_joins_nothing(self, segment_schemas) -> None:
        """A busy road beside its own bikeway and a ramp are in the tile, but not drawn."""
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (2, 0), bike_popular=3)  # 174 m ...
        insert(staging, 2, (2, 0), (25, 0), tier=4, bike_popular=3, separate_bikeway=True)
        insert(staging, 3, (0, 9), (2, 9), bike_popular=3)
        insert(staging, 4, (2, 9), (25, 9), tier=4, road_link=True, overview=4)
        bn.mark_strays(staging)
        marks = found(staging, "stray_zoom")
        assert marks[1] == marks[3] == 11

    def test_a_trail_joined_by_its_named_sidewalk_stays(self, segment_schemas) -> None:
        """The map draws a named trail's sidewalk (Key Bridge)."""
        _, staging = segment_schemas
        trail = {
            "facility": "path",
            "is_trail_class": True,
            "trail_name": "T",
            "trail_run_m": 17000,
        }
        insert(staging, 1, (0, 0), (9, 0), tier=1, **trail)
        insert(staging, 2, (9, 0), (11, 0), tier=1, **trail)
        insert(staging, 3, (11, 0), (20, 0), tier=1, **trail)
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {staging}.segment SET stress_rule = %s WHERE osm_way_id = 2",
                [sidewalks.LAST_RESORT_RULE],
            )
        bn.mark_strays(staging)
        bn.mark_street_strays(staging)
        assert set(found(staging, "stray_zoom").values()) == {0}

    def test_a_street_the_opening_view_hides_joins_nothing(self, segment_schemas) -> None:
        """Below zoom 12 a class 2 street waits; below 10 so does an unnamed path."""
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (2, 0), bike_popular=3)  # 174 m, on 2,000 m of class 2
        insert(staging, 2, (2, 0), (25, 0), bike_popular=2)
        insert(staging, 3, (0, 9), (2, 9), bike_popular=3)  # and on 2,000 m of unnamed path
        path = {"facility": "path", "is_trail_class": True, "trail_run_m": 90000}
        insert(staging, 4, (2, 9), (25, 9), **path)
        bn.mark_strays(staging)
        marks = found(staging, "stray_zoom")
        assert (marks[1], marks[3], marks[4]) == (11, 9, 0)

    def test_a_connector_that_joins_nothing_drawn_is_left_out(self, segment_schemas) -> None:
        """A mile and more of connector alone, or touching only an orphan the map hides."""
        _, staging = segment_schemas
        connector = bn.OVERVIEW_CONNECTOR
        main = {"overview": connector, "main_zoom": 11}
        insert(staging, 1, (0, 0), (23, 0), tier=4, **main)  # 2,000 m
        insert(staging, 2, (0, 10), (23, 10), tier=3, **main)
        insert(staging, 3, (23, 10), (25, 10), bike_popular=3, overview=bn.OVERVIEW_ORPHAN)
        insert(staging, 4, (0, 20), (23, 20), tier=4, **main)  # joins a corridor
        insert(staging, 5, (23, 20), (46, 20), bike_popular=3)
        bn.mark_strays(staging)
        marks = found(staging, "stray_zoom")
        assert {way: marks[way] for way in (1, 2, 4, 5)} == {1: 11, 2: 11, 4: 0, 5: 9}

    def test_a_join_passes_through_a_small_piece_and_a_small_pair_is_not_joined(
        self, segment_schemas
    ) -> None:
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (20, 0), bike_popular=3)
        insert(staging, 2, (0, 10), (20, 10), bike_popular=3)
        insert(staging, 3, (0, 0), (0, 4), tier=2)
        insert(staging, 4, (0, 4), (0, 5), facility="path", is_trail_class=True)  # 111 m
        insert(staging, 5, (0, 5), (0, 10), tier=2)
        # Two scraps of path 222 m apart, far from the rest: joining them makes no mile.
        insert(staging, 6, (40, 40), (41, 40), facility="path", is_trail_class=True)
        insert(staging, 7, (41, 40), (41, 42), tier=1)
        insert(staging, 8, (41, 42), (42, 42), facility="path", is_trail_class=True)
        bn.connect(staging)
        marks = found(staging)
        assert {way: marks[way] for way in (3, 4, 5)} == {3: 4, 4: 4, 5: 4}
        assert {way: marks[way] for way in (6, 7, 8)} == {6: 0, 7: 0, 8: 0}

    def test_two_trails_in_different_boxes_join(self, segment_schemas) -> None:
        """Each trail's first point in its own box (BOX_DEG), the street between them
        crossing the edge."""
        _, staging = segment_schemas
        # x 0-20 and x 50-70: 30 steps (about 2,600 m) of street between them.
        insert(staging, 1, (0, 0), (20, 0), bike_popular=3)
        insert(staging, 2, (35, 0), (50, 0), tier=1)
        insert(staging, 3, (20, 0), (35, 0), tier=1)
        insert(staging, 4, (50, 0), (70, 0), bike_popular=3)
        bn.connect(staging)
        marks = found(staging)
        assert marks[2] == 4 and marks[3] == 4

    def test_two_trails_join_along_the_calmest_street_and_a_minor_trail_joins_them(
        self, segment_schemas
    ) -> None:
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (20, 0), bike_popular=3)  # 1,740 m
        insert(staging, 2, (0, 10), (20, 10), bike_popular=3)
        insert(staging, 3, (0, 0), (0, 10), tier=2)  # 1,110 m at LTS 2
        insert(staging, 4, (20, 0), (20, 10), tier=4)  # the same length at LTS 4
        insert(staging, 5, (10, 0), (10, -2), facility="path", is_trail_class=True)
        insert(staging, 6, (40, 40), (41, 40), facility="path", is_trail_class=True)
        stats = bn.connect(staging)
        assert found(staging) == {1: 0, 2: 0, 3: 4, 4: 0, 5: 4, 6: 0}
        assert stats == {"connecting ways": 1, "minor trails": 1}
        bn.mark_strays(staging)
        assert set(found(staging, "stray_zoom").values()) <= {0, 9}  # drawn from zoom 10

    def test_minor_trails_joined_by_a_street_stay_zoomed_out(self, segment_schemas) -> None:
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (10, 0), facility="path", is_trail_class=True)
        insert(staging, 2, (10, 0), (10, 4), tier=2)
        insert(staging, 3, (10, 4), (20, 4), facility="path", is_trail_class=True)
        bn.connect(staging)
        bn.mark_strays(staging)
        assert set(found(staging, "stray_zoom").values()) == {0}

    def test_the_live_table_is_refused(self, segment_schemas) -> None:
        live, _ = segment_schemas
        with pytest.raises(Exception, match="live"):
            bn.connect(live)


def path(schema, way, a, b, **columns) -> None:
    insert(schema, way, a, b, tier=1, facility="path", is_trail_class=True, **columns)


def trail(schema, way, a, b) -> None:
    """A stretch of a long named trail: on a regional route."""
    path(schema, way, a, b, trail_name="Main Trail", trail_route=3)


@pytest.mark.django_db(transaction=True)
class TestMain:
    """The owner, 2026-12-27, of Columbia and Reston zoomed out: "this keeps looking like a
    jumbled mess"; "Other dense areas too". A step is 87 m east-west and 111 m north-south; the
    lengths are 1,609, 805 and 402 m."""

    def marks(self, schema) -> dict:
        bn.connect(schema)
        bn.mark(schema)
        stats = bn.mark_main(schema)
        marks = found(schema, "main_zoom")
        assert stats == {zoom: list(marks.values()).count(zoom) for zoom in (11, 12, 13)}
        return marks

    def test_side_paths_come_in_by_how_far_they_reach(self, segment_schemas) -> None:
        _, staging = segment_schemas
        for i in range(6):
            trail(staging, 1 + i, (i * 5, 0), (i * 5 + 5, 0))
        path(staging, 10, (5, 0), (5, 2))  # 222 m
        path(staging, 11, (10, 0), (10, 5))  # 556 m
        path(staging, 12, (15, 0), (15, 9))  # 1,001 m
        path(staging, 13, (20, 0), (20, 8))  # 1,779 m, in two ways, with a 222 m side path
        path(staging, 14, (20, 8), (20, 16))
        path(staging, 15, (20, 8), (22, 9.2))
        marks = self.marks(staging)
        assert {marks[way] for way in range(1, 7)} == {11}
        assert {way: marks[way] for way in range(10, 16)} == {
            10: 0, 11: 13, 12: 12, 13: 11, 14: 11, 15: 0,
        }  # fmt: skip
        assert found(staging)[10] == bn.OVERVIEW_CONNECTOR  # still in the network, from z12

    def test_a_branch_is_measured_from_the_ways_already_drawn(self, segment_schemas) -> None:
        """A fork near the end of a long side path is as short as it looks."""
        _, staging = segment_schemas
        trail(staging, 1, (0, 0), (30, 0))
        path(staging, 2, (30, 0), (30, 14))
        path(staging, 3, (30, 14), (30, 18))  # the longer fork: 444 m
        path(staging, 4, (30, 14), (33, 14))  # 260 m
        assert self.marks(staging) == {1: 11, 2: 11, 3: 11, 4: 0}

    def test_a_loop_keeps_its_far_side_only_where_going_round_is_much_longer(
        self, segment_schemas
    ) -> None:
        _, staging = segment_schemas
        for i in range(6):
            trail(staging, 1 + i, (i * 8, 0), (i * 8 + 8, 0))
        # Beside the trail, 1,140 m against its 697 m: its middle is 570 m off, so from 13.
        path(staging, 10, (8, 0), (8, 2))
        path(staging, 11, (8, 2), (16, 2))
        path(staging, 12, (16, 2), (16, 0))
        # A wide loop: once one side is drawn to the far corner, the other is 1,779 m against
        # 4,563 m round by it.
        path(staging, 20, (24, 0), (24, 16))
        path(staging, 21, (40, 0), (40, 16))
        path(staging, 22, (24, 16), (40, 16))
        marks = self.marks(staging)
        assert [marks[way] for way in (10, 11, 12)] == [13, 13, 13]
        assert [marks[way] for way in (20, 21, 22)] == [11, 11, 11]

    def test_a_ring_path_of_one_way_is_main_by_its_far_side(self, segment_schemas) -> None:
        _, staging = segment_schemas
        trail(staging, 1, (0, 0), (30, 0))
        path(staging, 2, (30, 0), (30, 1))
        path(staging, 3, (0, 0), (0, 1))
        with connection.cursor() as cursor:  # 4.4 km round a lake, and 444 m round a green
            for way, x, side in ((2, 30, 10), (3, 0, 1)):
                points = ", ".join(
                    f"ST_MakePoint({LON + (x + dx * side) * STEP}, {LAT + dy * side * STEP})"
                    for dx, dy in ((0, 0), (0, 1), (1.28, 1), (1.28, 0), (0, 0))
                )
                cursor.execute(
                    f"UPDATE {staging}.segment SET geometry = "
                    f"ST_SetSRID(ST_MakeLine(ARRAY[{points}]), 4326) WHERE osm_way_id = %s",
                    [way],
                )
        assert self.marks(staging) == {1: 11, 2: 11, 3: 0}

    def test_two_trails_keep_the_unnamed_way_that_joins_them(self, segment_schemas) -> None:
        """ "make connections across from the MBT to Rock Creek trail": a join shorter than a
        mile, by path and by street, and not the dead end off it."""
        _, staging = segment_schemas
        trail(staging, 1, (0, 0), (20, 0))
        trail(staging, 2, (0, 10), (20, 10))
        path(staging, 3, (20, 0), (20, 4))
        insert(staging, 4, (20, 4), (20, 10), tier=2)
        path(staging, 5, (20, 4), (22, 4))
        marks = self.marks(staging)
        assert found(staging)[4] == bn.OVERVIEW_CONNECTOR
        assert marks == {1: 11, 2: 11, 3: 11, 4: 11, 5: 0}

    def test_a_second_join_beside_the_first_waits(self, segment_schemas) -> None:
        _, staging = segment_schemas
        for y, way in ((0, 1), (3, 4)):
            trail(staging, way, (0, y), (8, y))
            trail(staging, way + 1, (8, y), (40, y))
        path(staging, 7, (0, 0), (0, 3))  # 333 m
        path(staging, 8, (8, 0), (8, 3))  # 1,725 m round by it: 1,392 m longer, under a mile
        path(staging, 9, (40, 0), (40, 3))  # 5,900 m round
        marks = self.marks(staging)
        assert [marks[way] for way in (7, 8, 9)] == [11, 12, 11]

    def test_a_piece_with_no_named_trail_starts_from_its_longest_way_through(
        self, segment_schemas
    ) -> None:
        _, staging = segment_schemas
        path(staging, 1, (0, 0), (10, 0))
        path(staging, 2, (10, 0), (25, 0))
        path(staging, 3, (10, 0), (10, 3))  # 333 m off its middle
        path(staging, 10, (0, 50), (7, 50))  # apart from it, 1,000 m: from zoom 12
        path(staging, 11, (7, 50), (11.5, 50))
        path(staging, 20, (0, 90), (1, 90))  # and 87 m
        marks = self.marks(staging)
        assert marks == {1: 11, 2: 11, 3: 0, 10: 12, 11: 12, 20: 0}
        bn.mark_strays(staging)
        assert found(staging, "stray_zoom")[1] == 0

    def test_the_batches_change_nothing(self, segment_schemas, monkeypatch) -> None:
        _, staging = segment_schemas
        for y in (0, 60, 120):
            trail(staging, y + 1, (0, y), (30, y))
            path(staging, y + 2, (30, y), (30, y + 5))
            path(staging, y + 3, (0, y), (0, y + 2))
        monkeypatch.setattr(bn, "MAIN_BATCH_WAYS", 1)
        marks = self.marks(staging)
        assert [marks[y + i] for y in (0, 60, 120) for i in (1, 2, 3)] == [11, 13, 0] * 3

    def test_the_live_table_is_refused(self, segment_schemas) -> None:
        live, _ = segment_schemas
        with pytest.raises(Exception, match="live"):
            bn.mark_main(live)


def drawn_at(schema, zoom) -> set[int]:
    """The ways of a zoom 7-11 tile, those the map then hides too."""
    level = stress_tiles.level_for(zoom)
    with connection.cursor() as cursor:
        where = stress_tiles.drawn_where(level, bn._columns(cursor, schema))
        cursor.execute(
            f"SELECT osm_way_id FROM {schema}.segment AS s "
            f"WHERE ({where}) AND s.stray_zoom < {zoom}"
        )
        return {way for (way,) in cursor.fetchall()}


@pytest.mark.django_db(transaction=True)
class TestMainThenStrays:
    """The stray passes judge what is left once the side paths are out."""

    def derive(self, schema) -> None:
        """The rebuild's last steps, in its order."""
        for step in (bn.connect, bn.mark, bn.mark_main, bn.mark_strays, bn.mark_street_strays):
            step(schema)

    def corridor(self, schema) -> None:
        """696 m of corridor with three side paths of 666 m: 2,694 m in all."""
        insert(schema, 1, (0, 0), (4, 0), bike_popular=3)
        insert(schema, 2, (4, 0), (8, 0), bike_popular=3)
        for way, x in ((3, 0), (4, 4), (5, 8)):
            path(schema, way, (x, 0), (x, 6))

    def drop_main_zoom(self, schema) -> None:
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {schema}.segment DROP COLUMN main_zoom")

    def test_a_scrap_left_by_its_side_paths_is_left_out_too(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.corridor(staging)
        self.derive(staging)
        assert found(staging, "main_zoom") == {1: 11, 2: 11, 3: 13, 4: 13, 5: 13}
        # Whole from zoom 12, where the side paths are drawn.
        assert found(staging, "stray_zoom") == {1: 11, 2: 11, 3: 0, 4: 0, 5: 0}
        assert [drawn_at(staging, zoom) for zoom in (7, 10, 11)] == [set()] * 3

    def test_a_main_way_is_no_stray_nor_what_it_joins(self, segment_schemas) -> None:
        _, staging = segment_schemas
        # Two corridors of 870 m, joined by 333 m of path in two ways; a side path of 222 m.
        insert(staging, 1, (0, 0), (10, 0), bike_popular=3)
        insert(staging, 2, (0, 3), (10, 3), bike_popular=3)
        path(staging, 3, (0, 0), (0, 1))
        path(staging, 4, (0, 1), (0, 3))
        path(staging, 5, (10, 3), (10, 5))
        # 348 m of corridor on a path of 1,779 m.
        insert(staging, 10, (0, 50), (4, 50), bike_popular=3)
        path(staging, 11, (4, 50), (4, 66))
        self.derive(staging)
        # Below zoom 10 the map hides unnamed paths, so there the corridors stand alone.
        assert found(staging, "stray_zoom") == {1: 9, 2: 9, 3: 0, 4: 0, 5: 0, 10: 9, 11: 0}
        for zoom in (10, 11):
            assert drawn_at(staging, zoom) == {1, 2, 3, 4, 10, 11}

    def test_a_scrap_of_path_that_carries_the_join_is_drawn(self, segment_schemas) -> None:
        """Two trails joined by streets, the middle of the way a path too short for `connect`,
        with a way round it by street that is a little longer."""
        _, staging = segment_schemas
        trail(staging, 1, (0, 0), (30, 0))
        trail(staging, 2, (0, 22), (30, 22))
        joins = {"tier": 1, "overview": bn.OVERVIEW_CONNECTOR}
        insert(staging, 3, (0, 0), (0, 8), **joins)
        insert(staging, 4, (0, 14), (0, 22), **joins)
        insert(staging, 5, (0, 8), (2, 11), **joins)
        insert(staging, 6, (2, 11), (0, 14), **joins)
        path(staging, 7, (0, 8), (0, 14))
        path(staging, 8, (0, 14), (-2, 14))  # a side path off it stays as it was
        bn.mark_main(staging)
        bn.mark_strays(staging)
        assert drawn_at(staging, 10) == drawn_at(staging, 11) == {1, 2, 3, 4, 7}
        assert found(staging)[7] == bn.OVERVIEW_CONNECTOR
        assert found(staging)[8] == 0
        columns = ("main_zoom", "overview", "stray_zoom")
        before = [found(staging, column) for column in columns]
        bn.mark_main(staging)
        bn.mark_strays(staging)
        assert [found(staging, column) for column in columns] == before

    def test_country_roads_join_up_a_trail_and_their_scraps_are_strays(
        self, segment_schemas
    ) -> None:
        _, staging = segment_schemas
        country = {"road_urban": False, "setting_people": 1, "setting_jobs": 0, "setting_sq_mi": 1}
        run = {"calm_run_m": 4000}
        # 870 m of named trail on 1,740 m of fire road; the same trail alone; 870 m of road alone.
        trail(staging, 1, (0, 0), (10, 0))
        insert(staging, 2, (10, 0), (30, 0), tier=1, **country, **run)
        trail(staging, 3, (0, 50), (10, 50))
        insert(staging, 4, (0, 90), (10, 90), tier=1, **country, **run)
        # A busy road joins one up at zoom 11, not at 10, where it is not drawn.
        trail(staging, 5, (0, 130), (10, 130))
        insert(staging, 6, (10, 130), (30, 130), tier=4, **country)
        bn.mark_strays(staging)
        assert found(staging, "stray_zoom") == {1: 9, 2: 0, 3: 11, 4: 11, 5: 10, 6: 0}

    def test_a_street_the_map_hides_does_not_stand_in_for_a_join(self, segment_schemas) -> None:
        """A class 2 painted-lane street is in the zoom 11 tiles, and the map hides it."""
        _, staging = segment_schemas
        for way, y in ((1, 0), (3, 8)):
            trail(staging, way, (0, y), (60, y))
            trail(staging, way + 1, (60, y), (120, y))
        path(staging, 5, (60, 0), (60, 8))
        hidden = {"facility": "lane", "bike_popular": 2}
        insert(staging, 6, (60, 0), (60.5, 4), **hidden)
        insert(staging, 7, (60.5, 4), (60, 8), **hidden)
        self.derive(staging)
        assert found(staging, "main_zoom")[5] == 11
        assert {1, 2, 3, 4, 5} <= drawn_at(staging, 11)
        assert drawn_at(staging, 10) == {1, 2, 3, 4, 5}

    def test_a_join_is_not_routed_over_a_street_the_map_hides(self, segment_schemas) -> None:
        """The shorter way between the trails is half hidden street: the path round is kept."""
        _, staging = segment_schemas
        trail(staging, 1, (0, 0), (30, 0))
        trail(staging, 2, (0, 8), (30, 8))
        path(staging, 3, (0, 0), (0, 4))
        insert(staging, 4, (0, 4), (0, 8), facility="lane", bike_popular=2)
        path(staging, 5, (0, 4), (2, 6))
        path(staging, 6, (2, 6), (0, 8))
        self.derive(staging)
        assert {1, 2, 3, 5, 6} <= drawn_at(staging, 11)

    def test_a_main_way_on_a_way_only_zoom_11_draws_waits_with_it(self, segment_schemas) -> None:
        """A protected class 2 street is in the zoom 11 tiles and not the zoom 10 ones."""
        _, staging = segment_schemas
        insert(staging, 1, (0, 0), (10, 0), bike_popular=3)  # 870 m
        insert(staging, 2, (10, 0), (20, 0), bike_popular=2, facility="protected")
        insert(staging, 3, (20, 0), (30, 0), bike_popular=3)
        path(staging, 4, (20, 0), (20, 2))
        self.derive(staging)
        assert drawn_at(staging, 11) == {1, 2, 3}
        assert drawn_at(staging, 10) == set()

    def test_the_command_reads_the_main_ways_and_leaves_them(self, segment_schemas) -> None:
        _, staging = segment_schemas
        self.corridor(staging)
        trail(staging, 20, (0, 50), (30, 50))
        path(staging, 21, (30, 50), (30, 52))
        self.derive(staging)
        columns = ("main_zoom", "stray_zoom", "overview")
        before = [found(staging, column) for column in columns]
        call_command("mark_stray_bits", stdout=StringIO())
        assert [found(staging, column) for column in columns] == before
        assert drawn_at(staging, 11) == {20}

    def test_the_command_on_a_map_from_before_the_main_ways(self, segment_schemas) -> None:
        """Its tiles still hold every side path, so the corridor is no scrap."""
        _, staging = segment_schemas
        self.corridor(staging)
        bn.connect(staging)
        bn.mark(staging)
        insert(staging, 6, (40, 40), (42, 40), bike_popular=3)  # 174 m alone
        self.drop_main_zoom(staging)
        out = StringIO()
        call_command("mark_stray_bits", stdout=out)
        assert out.getvalue().startswith("PASSED")
        assert found(staging, "stray_zoom") == {1: 9, 2: 9, 3: 0, 4: 0, 5: 0, 6: 13}
        assert drawn_at(staging, 11) == {1, 2, 3, 4, 5}
