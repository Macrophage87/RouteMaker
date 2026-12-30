"""The owner's four facility classes (routemaker.facility), and the ride times.

Properties, not sentences: which class a tagging lands in, in the owner's
order, and which ride times a timed closure covers.
"""

from datetime import UTC, datetime

import pytest

from routemaker import facility as facility_rules
from routemaker import ridetime
from routemaker.facility import (
    Facility,
    beside_separate_roads,
    car_free_when,
    closed_to_motor_traffic,
    facility,
)

P, PR, L, N = Facility.PATH, Facility.PROTECTED, Facility.LANE, Facility.NONE


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ({"highway": "cycleway"}, P),
        ({"highway": "cycleway", "bicycle": "designated"}, P),
        ({"highway": "path"}, P),
        ({"highway": "path", "bicycle": "yes", "foot": "designated"}, P),
        ({"highway": "footway", "bicycle": "designated"}, P),
        # A footway a bicycle may not ride is no facility for a bicycle.
        ({"highway": "footway"}, N),
        ({"highway": "path", "bicycle": "no"}, N),
        ({"highway": "cycleway", "bicycle": "dismount"}, N),
        ({"highway": "path", "access": "private"}, N),
        ({"highway": "steps", "bicycle": "yes"}, N),
        # Sidewalks: a signed sidepath is protected; a sidewalk a bike may use is not a facility.
        ({"highway": "footway", "footway": "sidewalk", "bicycle": "designated"}, PR),
        ({"highway": "footway", "footway": "sidewalk", "bicycle": "yes"}, N),
        # A crossing, or the island in one, is part of the street it crosses.
        ({"highway": "footway", "footway": "crossing", "bicycle": "yes"}, N),
        ({"highway": "footway", "footway": "traffic_island", "bicycle": "permissive"}, N),
        ({"highway": "path", "path": "crossing", "bicycle": "yes"}, N),
        ({"highway": "cycleway", "cycleway": "traffic_island"}, N),
        ({"highway": "footway", "footway": "traffic_island", "bicycle": "designated"}, N),
        # A crossing signed for bicycles carries its trail across the road.
        ({"highway": "cycleway", "cycleway": "crossing"}, P),
        ({"highway": "footway", "footway": "crossing", "bicycle": "designated"}, P),
        ({"highway": "path", "path": "crossing", "bicycle": "designated"}, P),
        ({"highway": "cycleway", "is_sidepath": "yes"}, PR),
        ({"highway": "cycleway", "separation:left": "flex_post;bump"}, PR),
        ({"highway": "cycleway", "separation:left": "no"}, P),
        # Roads.
        ({"highway": "residential"}, N),
        ({"highway": "residential", "cycleway": "shared_lane"}, N),
        ({"highway": "secondary", "cycleway:both": "share_busway"}, N),
        ({"highway": "tertiary", "cycleway:both": "lane"}, L),
        ({"highway": "tertiary", "cycleway:both": "lane", "cycleway:both:buffer": "yes"}, L),
        ({"highway": "tertiary", "cycleway:both": "lane", "cycleway:separation": "flex_post"}, PR),
        ({"highway": "tertiary", "cycleway:both": "lane", "cycleway:separation": "solid_line"}, L),
        # A divider protects only its own side's lane: posts on one side of a two-way
        # street leave the other direction on paint (K St NE, owner 2026-12-10).
        (
            {"highway": "secondary", "cycleway": "lane", "cycleway:left:separation": "flex_post"},
            L,
        ),
        (
            {
                "highway": "secondary",
                "cycleway": "lane",
                "cycleway:left:separation": "flex_post",
                "cycleway:right:separation": "kerb",
            },
            PR,
        ),
        (
            {
                "highway": "secondary",
                "cycleway:both": "lane",
                "cycleway:both:separation": "flex_post",
            },
            PR,
        ),
        # The side's own key wins over the general one.
        (
            {
                "highway": "secondary",
                "cycleway:both": "lane",
                "cycleway:separation": "flex_post",
                "cycleway:right:separation": "no",
            },
            L,
        ),
        # A one-way's one lane is its only direction: posts on that side protect it.
        (
            {
                "highway": "secondary",
                "oneway": "yes",
                "cycleway:right": "lane",
                "cycleway:right:separation": "flex_post",
            },
            PR,
        ),
        # Posts on the other side from the lane separate nothing.
        (
            {
                "highway": "secondary",
                "oneway": "yes",
                "cycleway:right": "lane",
                "cycleway:left:separation": "flex_post",
            },
            L,
        ),
        ({"highway": "primary", "cycleway:both": "track"}, PR),
        ({"highway": "primary", "oneway": "yes", "cycleway:left": "track"}, PR),
        # The worst direction: a lane one way only on a two-way street is none.
        ({"highway": "secondary", "cycleway:right": "lane"}, N),
        # A road that points at a separately mapped facility is scored as the roadway.
        ({"highway": "primary", "cycleway:both": "separate"}, N),
        ({"highway": "motorway", "cycleway": "track"}, N),
        # Closed to motor traffic outright.
        ({"highway": "living_street", "motor_vehicle": "no", "bicycle": "designated"}, P),
        ({"highway": "service", "motor_vehicle": "no", "bicycle": "yes"}, P),
        ({"highway": "service", "motor_vehicle": "no"}, P),
        ({"highway": "tertiary", "access": "no", "bicycle": "yes"}, P),
        ({"highway": "service", "access": "no"}, N),
        ({"highway": "service", "motor_vehicle": "no", "bicycle": "no"}, N),
        ({"highway": "service", "motor_vehicle": "no", "access": "private"}, N),
        ({"highway": "unclassified", "vehicle": "no"}, N),
        ({"highway": "unclassified", "vehicle": "no", "bicycle": "yes"}, P),
        # motorcar=no alone closes a road too: the C&O Canal towpath's service
        # road, way 1379394513 (mutation review r1, F4).
        ({"highway": "service", "motorcar": "no"}, P),
        # motor_vehicle=no with vehicle=no bars the bicycle as well (F23).
        ({"highway": "service", "motor_vehicle": "no", "vehicle": "no"}, N),
        ({"highway": "service", "motor_vehicle": "no", "vehicle": "no", "bicycle": "yes"}, P),
        # A sidewalk is one whichever key maps it (F9).
        ({"highway": "path", "path": "sidewalk", "bicycle": "designated"}, PR),
        ({"highway": "cycleway", "cycleway": "sidewalk"}, N),
        ({"highway": "path", "path": "sidewalk", "bicycle": "yes"}, N),
        # A kerb is physical separation; paint is not (F15).
        ({"highway": "cycleway", "separation": "kerb"}, PR),
        ({"highway": "cycleway", "separation:right": "solid_line;kerb"}, PR),
        ({"highway": "cycleway", "separation": "solid_line"}, P),
    ],
)
def test_facility_class(tags, expected):
    assert facility(tags) is expected


def test_the_classes_are_the_owners_four_in_his_order():
    assert [f.value for f in Facility] == ["path", "protected", "lane", "none"]


def test_a_timed_closure_is_not_a_path_on_its_own():
    beach = {
        "highway": "tertiary",
        "bicycle": "designated",
        "motor_vehicle:conditional": "no @ (Fr 09:00-Su 16:00)",
    }
    assert facility(beach) is N
    assert not closed_to_motor_traffic(beach)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # Beach Drive, Montgomery County (way 771171205).
        ("no @ (Fr 09:00-Su 16:00)", {"weekend"}),
        # Sligo Creek Parkway.
        ("no @ (Fr 09:00-24:00; Sa; Su 00:00-18:00)", {"weekend"}),
        # Beach Drive NW (way 435217294).
        ("no @ (PH 07:00-19:00; Sa 07:00-24:00; Su 00:00-19:00)", {"weekend"}),
        ("no @ (Sa-Su 00:00-24:00)", {"weekend"}),
        # Little Falls Parkway: Sunday 11:00 is inside, so the whole weekend is.
        ("no @ (Sa 07:00-Su 16:00)", {"weekend"}),
        # Closed only Sunday afternoon: a Saturday ride is on the open road.
        ("no @ (Su 12:00-18:00)", set()),
        # Evening rush only: not every rush instant, so not rush.
        ("no @ (Mo-Fr 16:00-19:00)", set()),
        ("no @ (Mo-Fr 07:00-10:00,16:00-19:00)", {"weekday_rush"}),
        ("no @ (Mo-Su 00:00-24:00)", {"weekend", "weekday_rush", "weekday_offpeak", "night"}),
        # Morning rush only: the evening instant is open (R21).
        ("no @ (Mo-Fr 07:00-10:00)", set()),
        # An interval's end is outside it: 08:00 and 17:30 are the rush
        # instants, and a closure ending at them does not cover them (R20).
        ("no @ (Mo-Fr 06:00-08:00,16:00-17:30)", set()),
        ("no @ (Mo-Fr 06:00-08:01,16:00-17:31)", {"weekday_rush"}),
        # Saturday alone is not the weekend: Sunday's instant is open (R11).
        ("no @ (Sa 00:00-24:00)", set()),
        ("no @ (Sa)", set()),
        # A span that wraps the week, Friday evening to Monday morning (R12).
        ("no @ (Fr 19:00-Mo 06:00)", {"weekend"}),
        # A day's times that end where they start run into the next day (R14).
        ("no @ (Sa-Su 07:00-07:00)", {"weekend"}),
        # A rule and the public holidays after it, as way 6053480 has it (R18).
        ("no @ (Sa 07:00-Su 19:00, PH)", {"weekend"}),
        # Times with no days are every day: Clark Place NW (the round-1
        # correctness note). Both rush instants are inside; Sunday 11:00 and
        # noon are not.
        ("no @ (06:00-10:15,14:45-19:15)", {"weekday_rush"}),
        ("no @ (08:00-20:00)", {"weekend", "weekday_rush"}),
        ("no @ (00:00-24:00)", {"weekend", "weekday_rush", "weekday_offpeak", "night"}),
        # Closed to cars overnight only: car-free at night alone (OWNER-DECISIONS 469c).
        ("no @ (22:00-06:00)", {"night"}),
        # Night is every night: weekday nights alone are not it.
        ("no @ (Mo-Fr 22:00-06:00)", set()),
        # Off-peak's evening instant is 20:30, before night begins at 21:00.
        ("no @ (Mo-Fr 07:00-21:00)", {"weekday_rush", "weekday_offpeak"}),
        # One unreadable branch makes the value unreadable, in either order
        # and whatever the readable one covers (correctness review, round 3, R19).
        ("no @ (Sa-Su); no @ (sunset-sunrise)", set()),
        ("no @ (sunset-sunrise); no @ (Sa-Su)", set()),
        ("no @ (Mo-Su 00:00-24:00); no @ (sunset-sunrise)", set()),
        # A setting closed by the second `no` branch alone: the branches are a
        # union (the re-check of 152261f, R2). The morning rush branch does not
        # cover 17:30, so rush is open.
        ("no @ (Mo-Fr 07:00-10:00); no @ (Sa-Su)", {"weekend"}),
        # Only the `no` branches are read.
        ("destination @ (sunset-sunrise); no @ (Sa-Su)", {"weekend"}),
        # Local traffic only is not car-free.
        ("destination @ (Sa 07:00-Su 19:00, PH)", set()),
        # A condition this reader cannot read closes nothing.
        ("no @ (Oct 1 - Jan 15)", set()),
        ("no @ (sunset-sunrise)", set()),
        (None, set()),
    ],
)
def test_car_free_when(value, expected):
    tags = {"highway": "tertiary", "bicycle": "designated"}
    if value:
        tags["motor_vehicle:conditional"] = value
    assert car_free_when(tags) == frozenset(expected)


def test_car_free_when_needs_a_bicycle_and_a_road():
    closed = "no @ (Sa-Su)"
    assert car_free_when({"highway": "tertiary", "motor_vehicle:conditional": closed}) == {
        "weekend"
    }
    assert car_free_when({"highway": "tertiary", "motorcar:conditional": closed}) == {"weekend"}
    # A road bicycles may not use at all is never a path for them (F7).
    for highway in ("motorway", "motorway_link"):
        assert not car_free_when({"highway": highway, "motor_vehicle:conditional": closed})
    assert not car_free_when({"motor_vehicle:conditional": closed})
    assert not car_free_when(
        {"highway": "tertiary", "bicycle": "no", "motor_vehicle:conditional": closed}
    )
    assert not car_free_when({"highway": "cycleway", "motor_vehicle:conditional": closed})


@pytest.mark.parametrize(
    ("moment", "when"),
    [
        (datetime(2026, 9, 26, 10, 0, tzinfo=ridetime.ZONE), "weekend"),  # Saturday
        (datetime(2026, 9, 28, 7, 0, tzinfo=ridetime.ZONE), "weekday_rush"),  # Monday
        (datetime(2026, 9, 28, 9, 59, tzinfo=ridetime.ZONE), "weekday_rush"),
        (datetime(2026, 9, 28, 10, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        # Night is 21:00 to 07:00 on any day (OWNER-DECISIONS 469c).
        (datetime(2026, 9, 28, 6, 59, tzinfo=ridetime.ZONE), "night"),
        (datetime(2026, 9, 28, 20, 59, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        (datetime(2026, 9, 28, 21, 0, tzinfo=ridetime.ZONE), "night"),
        (datetime(2026, 9, 26, 23, 0, tzinfo=ridetime.ZONE), "night"),  # Saturday night
        (datetime(2026, 9, 26, 7, 0, tzinfo=ridetime.ZONE), "weekend"),
        (datetime(2026, 9, 28, 16, 0, tzinfo=ridetime.ZONE), "weekday_rush"),
        (datetime(2026, 9, 28, 19, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        # A weekday federal holiday is weekday off-peak all day, rush hours included
        # (the owner, 2026-11-08: "Holidays should use the weekday off-peak graph."); it
        # was the weekend (hunt M6). Labor Day 2026 is Monday 7 September; Thanksgiving
        # is 26 November.
        (datetime(2026, 9, 7, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        (datetime(2026, 11, 26, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        # Independence Day 2026 falls on a Saturday and is observed Friday 3 July.
        (datetime(2026, 7, 3, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        # Evening rush starts at 16:00, not before (mutation review r1, R2).
        (datetime(2026, 9, 28, 15, 30, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        (datetime(2026, 9, 28, 15, 59, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        # Juneteenth 2026 is Friday 19 June (R3).
        (datetime(2026, 6, 19, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        # A holiday on a Sunday is observed on the Monday: 4 July 2027 (R5).
        (datetime(2027, 7, 5, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        (datetime(2027, 7, 2, 8, 0, tzinfo=ridetime.ZONE), "weekday_rush"),
        # Memorial Day is the last Monday of May: 25 May 2026, 31 May 2027 (R7).
        (datetime(2026, 5, 25, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        (datetime(2026, 5, 18, 8, 0, tzinfo=ridetime.ZONE), "weekday_rush"),
        (datetime(2027, 5, 31, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        (datetime(2027, 5, 24, 8, 0, tzinfo=ridetime.ZONE), "weekday_rush"),
        # New Year's Day 2028 is a Saturday, observed Friday 31 December 2027 (TB-11).
        (datetime(2027, 12, 31, 8, 0, tzinfo=ridetime.ZONE), "weekday_offpeak"),
        (datetime(2027, 12, 30, 8, 0, tzinfo=ridetime.ZONE), "weekday_rush"),
    ],
)
def test_when_at(moment, when):
    assert ridetime.when_at(moment) == when


@pytest.mark.parametrize(
    ("moment", "when"),
    [
        # 12:30 UTC on Tuesday 29 September is 08:30 in Washington (R9).
        (datetime(2026, 9, 29, 12, 30, tzinfo=UTC), "weekday_rush"),
        # 02:00 UTC on Saturday 3 October is 22:00 on Friday there: night.
        (datetime(2026, 10, 3, 2, 0, tzinfo=UTC), "night"),
        # 00:30 UTC on Monday 28 September is still Sunday evening, 20:30: off-peak,
        # after the weekend car-free windows end (the owner, 2026-11-08; hunt M6).
        (datetime(2026, 9, 28, 0, 30, tzinfo=UTC), "weekday_offpeak"),
        # 21:30 UTC on Sunday 27 September is 17:30 there, still the weekend; 22:30, 18:30,
        # is off-peak (the owner, round 3, 2026-11-08: "Let's just go at 6 on Sunday.").
        (datetime(2026, 9, 27, 21, 30, tzinfo=UTC), "weekend"),
        (datetime(2026, 9, 27, 22, 30, tzinfo=UTC), "weekday_offpeak"),
        # And in winter, five hours behind: 13:30 UTC on 12 January is 08:30.
        (datetime(2027, 1, 12, 13, 30, tzinfo=UTC), "weekday_rush"),
        (datetime(2027, 1, 12, 11, 30, tzinfo=UTC), "night"),  # 06:30
        (datetime(2027, 1, 12, 15, 30, tzinfo=UTC), "weekday_offpeak"),  # 10:30
    ],
)
def test_when_at_reads_a_utc_moment_in_the_regions_time(moment, when):
    assert ridetime.when_at(moment) == when


def test_a_holiday_is_weekday_offpeak_unless_it_falls_on_a_weekend():
    """Hunt M6. The owner, 2026-11-08: "Holidays should use the weekday off-peak graph."
    "Unless it's a weekend." Before, Veterans Day and Columbus Day were the weekend all day,
    so Sligo Creek Parkway's closure, which names no `PH`, planned as car-free on them."""
    veterans_day = datetime(2026, 11, 11, 8, 0, tzinfo=ridetime.ZONE)  # Wednesday
    assert ridetime.when_at(veterans_day) == ridetime.WEEKDAY_OFFPEAK
    assert ridetime.when_at(veterans_day.replace(hour=17)) == ridetime.WEEKDAY_OFFPEAK
    assert ridetime.when_at(datetime(2026, 10, 12, 8, 0, tzinfo=ridetime.ZONE)) == "weekday_offpeak"
    sligo = "no @ (Fr 09:00-24:00; Sa; Su 00:00-18:00)"
    assert ridetime.when_at(veterans_day) not in ridetime.closed_settings(sligo)
    # Christmas 2027 falls on a Saturday: the day itself is still the weekend.
    assert ridetime.when_at(datetime(2027, 12, 25, 10, 0, tzinfo=ridetime.ZONE)) == "weekend"
    # And so the holiday takes the off-peak junction factor, not the weekend's.
    from routemaker import intersections

    assert intersections.TIME_FACTORS[ridetime.when_at(veterans_day)] == 1.0


def test_sunday_evening_after_the_car_free_windows_is_offpeak():
    """Hunt M6. The weekend graph holds Beach Drive (`Su 00:00-19:00`) car-free, but cars
    are back by Sunday evening. The owner, 2026-11-08: Sunday 7-9 PM plans as off-peak.
    Hunt 3, T3-5: Sligo Creek (`Su 00:00-18:00`) has cars back from 18:00; the owner, round
    3, 2026-11-08: "Let's just go at 6 on Sunday." So Sunday evening starts at 18:00."""
    assert ridetime.SUNDAY_EVENING_START == 18 * 60
    sunday = datetime(2026, 11, 8, 17, 59, tzinfo=ridetime.ZONE)
    assert ridetime.when_at(sunday) == ridetime.WEEKEND
    sligo = "no @ (Fr 09:00-24:00; Sa; Su 00:00-18:00)"
    beach = "no @ (PH 07:00-19:00; Sa 07:00-24:00; Su 00:00-19:00)"
    for hour, minute in ((18, 0), (18, 30), (19, 0), (19, 30), (20, 45)):
        moment = sunday.replace(hour=hour, minute=minute)
        assert ridetime.when_at(moment) == ridetime.WEEKDAY_OFFPEAK
        assert ridetime.when_at(moment) not in ridetime.closed_settings(sligo)
        # Beach Drive's last closed hour, 18:00-19:00, is planned as open to cars too.
        assert ridetime.when_at(moment) not in ridetime.closed_settings(beach)
    assert ridetime.when_at(sunday.replace(hour=21)) == ridetime.NIGHT
    # Saturday evening is still the weekend: the closures run to midnight.
    assert ridetime.when_at(datetime(2026, 11, 7, 20, 0, tzinfo=ridetime.ZONE)) == "weekend"


def test_representative_time_is_the_next_such_instant():
    now = datetime(2026, 9, 27, 8, 0, tzinfo=ridetime.ZONE)  # Sunday
    assert ridetime.representative_time("weekend", now) == "2026-10-03T09:00"
    assert ridetime.representative_time("weekday_rush", now) == "2026-09-29T08:00"
    assert ridetime.representative_time("weekday_offpeak", now) == "2026-09-29T12:00"
    for when in ridetime.WHENS:
        day, hour, minute = ridetime.REPRESENTATIVE_TIME[when]
        # The router's instant is one of the instants the setting stands for.
        assert (day, hour * 60 + minute) in ridetime.INSTANTS[when]
        # And it is in the setting it stands for.
        stamp = datetime.fromisoformat(ridetime.representative_time(when, now))
        assert ridetime.when_at(stamp.replace(tzinfo=ridetime.ZONE)) == when


def test_at_the_representative_instant_itself_the_next_is_a_week_on():
    """R10: the router is told the next such instant, never the present one."""
    saturday_nine = datetime(2026, 10, 3, 9, 0, tzinfo=ridetime.ZONE)
    assert ridetime.representative_time("weekend", saturday_nine) == "2026-10-10T09:00"
    a_minute_before = datetime(2026, 10, 3, 8, 59, tzinfo=ridetime.ZONE)
    assert ridetime.representative_time("weekend", a_minute_before) == "2026-10-03T09:00"


def _line(lon, lat, n=6, dlon=0.0002):
    return [(lon + i * dlon, lat) for i in range(n)]


def test_a_cycleway_along_a_road_that_says_separate_is_protected():
    road = (1, {"highway": "primary", "cycleway:right": "separate"}, _line(-77.03, 38.90))
    # 11 m north of the road's centreline.
    beside = (2, {"highway": "cycleway"}, _line(-77.03, 38.9001))
    # 110 m north: a trail, not the lane.
    away = (3, {"highway": "cycleway"}, _line(-77.03, 38.901))
    plain_road = (4, {"highway": "primary"}, _line(-77.03, 38.905))
    by_plain = (5, {"highway": "cycleway"}, _line(-77.03, 38.9051))
    found = beside_separate_roads([road, beside, away, plain_road, by_plain])
    assert found == {2}
    assert facility(beside[1], beside_separate_road=True) is PR


def test_the_road_a_separate_facility_lies_beside_is_named_too():
    """The arterial floor (OWNER-DECISIONS 141) reads the road's side of the
    pair: a road that says `separate` and has the facility along it."""
    from routemaker.facility import separate_pairs

    road = (1, {"highway": "primary", "cycleway:right": "separate"}, _line(-77.03, 38.90))
    beside = (2, {"highway": "cycleway"}, _line(-77.03, 38.9001))
    lonely = (3, {"highway": "primary", "cycleway:right": "separate"}, _line(-77.03, 38.91))
    assert separate_pairs([road, beside, lonely]) == ({2}, {1})
    assert separate_pairs([]) == (set(), set())


def test_a_road_that_says_separate_with_only_sidewalks_beside_it_is_not_drawn_faint():
    """Connecticut Avenue NW between Davenport and Everett Streets (OSM way 130908011,
    `cycleway:both=separate`, only sidewalks mapped beside it) faded out on the map
    with nothing in its place (owner report, 2026-11-03). The map draws a road faint
    only beside a bike way that is there (`roads_with_bikeway_beside`)."""
    from routemaker.facility import roads_with_bikeway_beside

    avenue = (
        130908011,
        {"highway": "primary", "name": "Connecticut Avenue Northwest",
         "cycleway:both": "separate", "sidewalk:both": "separate"},
        _line(-77.068, 38.953),
    )  # fmt: skip
    sidewalk = (2, {"highway": "footway", "footway": "sidewalk"}, _line(-77.068, 38.9531))
    assert roads_with_bikeway_beside([avenue, sidewalk]) == set()
    track = (3, {"highway": "cycleway"}, _line(-77.068, 38.9531))
    assert roads_with_bikeway_beside([avenue, sidewalk, track]) == {130908011}


@pytest.mark.parametrize(
    "track_tags",
    [
        {"highway": "cycleway"},
        {"highway": "cycleway", "separation:left": "flex_post"},  # protected by its own tags
        {"highway": "cycleway", "is_sidepath": "yes"},
        {"highway": "footway", "footway": "sidewalk", "bicycle": "designated"},
    ],
)
def test_a_cycle_track_keeps_its_road_drawn_faint_however_it_is_tagged(track_tags):
    """15th Street NW and the like stay faint beside their tracks (OWNER-DECISIONS 73,
    78) whether the track is a plain cycleway or protected by its own tags."""
    from routemaker.facility import roads_with_bikeway_beside

    road = (1, {"highway": "primary", "cycleway:left": "separate"}, _line(-77.03, 38.90))
    track = (2, track_tags, _line(-77.03, 38.9001))
    assert roads_with_bikeway_beside([road, track]) == {1}


def test_a_long_straight_track_of_two_points_meets_every_block_beside_it():
    """A track drawn as one long straight segment still flags each road block it runs
    beside, not only the blocks at its two ends."""
    from routemaker.facility import roads_with_bikeway_beside

    step = 0.0013  # about 110 m of longitude here
    blocks = [
        (10 + k, {"highway": "primary", "cycleway:right": "separate"},
         [(-77.03 + k * step, 38.90), (-77.03 + (k + 1) * step, 38.90)])
        for k in range(4)
    ]  # fmt: skip
    track = (2, {"highway": "cycleway"}, [(-77.03, 38.9001), (-77.03 + 4 * step, 38.9001)])
    assert roads_with_bikeway_beside([*blocks, track]) == {10, 11, 12, 13}


def test_a_named_trail_beside_a_parkway_that_says_separate_stays_a_path():
    """The owner, 2026-10-12: Rock Creek Trail (OSM way 1355215830, highway=cycleway)
    hugs Rock Creek and Potomac Parkway (cycleway:left=separate) between P and M
    Streets NW and was drawn as the parkway's protected lane. A trail named for
    itself is a path; the parkway still has its facility alongside."""
    from routemaker.facility import separate_pairs

    parkway = (
        435101942,
        {"highway": "secondary", "name": "Rock Creek and Potomac Parkway Northwest",
         "cycleway:left": "separate"},
        _line(-77.055, 38.907),
    )  # fmt: skip
    trail_tags = {"highway": "cycleway", "name": "Rock Creek Trail", "bicycle": "designated",
                  "foot": "designated"}  # fmt: skip
    trail = (1355215830, trail_tags, _line(-77.055, 38.9071))
    assert separate_pairs([parkway, trail]) == (set(), {435101942})


def test_an_unnamed_cycle_track_on_a_long_route_stays_protected():
    """Only the way's own name counts: an unnamed median lane on Pennsylvania Avenue NW
    is on the East Coast Greenway and USBR 50, and is still the avenue's protected lane."""
    avenue = (1, {"highway": "primary", "name": "Pennsylvania Avenue Northwest",
                  "cycleway:both": "separate"}, _line(-77.03, 38.894))  # fmt: skip
    median = (2, {"highway": "cycleway"}, _line(-77.03, 38.8941))
    assert beside_separate_roads([avenue, median]) == {2}


@pytest.mark.parametrize(
    ("track_name", "protected"),
    [
        (None, True),  # most of DC's cycle tracks carry no name
        ("15th Street Northwest", True),
        ("15th Street Cycle Track", True),
        ("15th St NW", True),
        ("15th St. Cycletrack", True),
        ("Metropolitan Branch Trail", False),
    ],
)
def test_a_cycle_track_named_for_its_street_stays_protected(track_name, protected):
    street = (1, {"highway": "secondary", "name": "15th Street Northwest",
                  "cycleway:left": "separate"}, _line(-77.0345, 38.905))  # fmt: skip
    tags = {"highway": "cycleway"} | ({"name": track_name} if track_name else {})
    track = (2, tags, _line(-77.0345, 38.9051))
    assert beside_separate_roads([street, track]) == ({2} if protected else set())


@pytest.mark.parametrize(
    ("trail", "roads", "own"),
    [
        ("Rock Creek Trail", ["Rock Creek and Potomac Parkway"], True),
        ("Mount Vernon Trail", ["George Washington Memorial Parkway"], True),
        ("L Street Northwest", ["L Street Northwest"], False),
        ("L Street Cycletrack", ["L Street NW"], False),
        ("Pennsylvania Avenue Bike Lanes", ["Pennsylvania Avenue Northwest"], False),
        ("Rock Creek Trail", [None], True),
        ("Penn Ave Cycletrack", ["Pennsylvania Avenue Northwest"], False),
        ("Eye Street Cycle Track", ["I Street Northwest"], False),
        ("Cycle Track", ["I Street Northwest"], False),
        ("Sidewalk", [None], False),
        ("Trail", ["Some Parkway"], False),
        ("Shared Use Path", ["Some Parkway"], False),
        ("Bike Lane", ["Some Road"], False),
        ("Clara Barton Sidepath", ["MacArthur Boulevard"], False),
        ("Avenue N Trail", ["Avenue M"], True),  # a single letter is not stripped
        ("Avenue N", ["Avenue N"], False),
        (None, ["Rock Creek and Potomac Parkway"], False),
        ("", [], False),
    ],
)
def test_named_for_itself(trail, roads, own):
    from routemaker.facility import named_for_itself

    assert named_for_itself(trail, roads) is own


# New Jersey Avenue NW between P and Q Streets (the owner, 2026-12-20): the road ways
# (1436863291, ...) carry no `cycleway*=separate`, and OSM maps the two one-way protected
# tracks beside them as ways of their own (1052356673, 1052366302).
NJ_AVENUE_TAGS = {"highway": "tertiary", "name": "New Jersey Avenue Northwest"}
NJ_TRACK_TAGS = {"highway": "cycleway", "bicycle": "designated", "foot": "no", "oneway": "yes"}


def _new_jersey_avenue():
    road = (1436863291, dict(NJ_AVENUE_TAGS), _line(-77.0165, 38.9105))
    # About 8 m either side of the centreline, each one way.
    east = (1052356673, dict(NJ_TRACK_TAGS), _line(-77.0165, 38.9105 + 8 / 111_195))
    west = (1052366302, dict(NJ_TRACK_TAGS), _line(-77.0165, 38.9105 - 8 / 111_195)[::-1])
    return road, east, west


def test_a_road_with_its_own_unnamed_tracks_beside_it_is_taken_to_say_separate():
    """The tracks read as protected (not off-road paths), and the road is one whose
    facility is mapped beside it, for the agency merge and the faint drawing."""
    from routemaker.facility import roads_with_bikeway_beside, roads_with_own_track, separate_pairs

    road, east, west = _new_jersey_avenue()
    assert roads_with_own_track([road, east, west]) == ({1436863291}, {1052356673, 1052366302})
    assert separate_pairs([road, east, west]) == ({1052356673, 1052366302}, {1436863291})
    assert roads_with_bikeway_beside([road, east, west]) == {1436863291}
    # One track on one side is enough: the tag, and this, speak for the whole way.
    assert separate_pairs([road, east]) == ({1052356673}, {1436863291})


@pytest.mark.parametrize(
    "tags",
    [
        # A sidewalk stays out, signed for bicycles or not (Connecticut Avenue's guard).
        {"highway": "footway", "footway": "sidewalk", "bicycle": "designated"},
        {"highway": "footway", "footway": "sidewalk"},
        # A path shared with people on foot is the off-road path it is.
        {"highway": "path", "bicycle": "designated", "foot": "designated"},
        {"highway": "cycleway", "foot": "designated"},
        # A footway a bicycle may merely use is no bike way.
        {"highway": "footway", "bicycle": "yes"},
        # A bare cycleway beside a suburban road, saying nothing of walkers, is a path.
        {"highway": "cycleway"},
        {"highway": "cycleway", "bicycle": "designated"},
        # A segregated path shared with walkers is a shared-use path, not a track.
        {"highway": "path", "bicycle": "designated", "foot": "designated", "segregated": "yes"},
        # A trail named for itself is its own.
        {"highway": "cycleway", "bicycle": "designated", "foot": "no",
         "name": "Metropolitan Branch Trail"},
    ],
)  # fmt: skip
def test_only_an_unnamed_bike_way_beside_a_road_makes_it_separate(tags):
    from routemaker.facility import roads_with_bikeway_beside, roads_with_own_track, separate_pairs

    road = (1, dict(NJ_AVENUE_TAGS), _line(-77.0165, 38.9105))
    beside = (2, tags, _line(-77.0165, 38.9105 + 8 / 111_195))
    assert roads_with_own_track([road, beside]) == (set(), set())
    assert separate_pairs([road, beside])[1] == set()
    assert roads_with_bikeway_beside([road, beside]) == set()


def test_a_track_must_run_along_most_of_the_road_way():
    """A track reaching a few metres past the corner does not take the next block's road
    way, and a road with no name is no street to run beside."""
    from routemaker.facility import roads_with_own_track

    road, east, _west = _new_jersey_avenue()
    # The next block: 110 m on, of which the track overlaps the first 10 m.
    onward = (2, dict(NJ_AVENUE_TAGS), _line(-77.0165 + 0.0010 - 0.000115, 38.9105, n=6))
    assert roads_with_own_track([road, onward, east])[0] == {1436863291}
    unnamed = (3, {"highway": "tertiary"}, _line(-77.0165, 38.9105))
    assert roads_with_own_track([unnamed, east]) == (set(), set())


@pytest.mark.parametrize(
    "tags",
    [
        {"highway": "cycleway", "is_sidepath": "yes"},
        {"highway": "path", "bicycle": "designated", "separation": "kerb"},
    ],
)
def test_a_sidepath_or_a_physically_separated_bike_way_is_a_track(tags):
    from routemaker.facility import roads_with_own_track

    road = (1, dict(NJ_AVENUE_TAGS), _line(-77.0165, 38.9105))
    beside = (2, tags, _line(-77.0165, 38.9105 + 8 / 111_195))
    assert roads_with_own_track([road, beside]) == ({1}, {2})


def test_a_road_taken_to_say_separate_speaks_only_for_its_own_tracks():
    """A shared path on the far side of the road stays the off-road path it is."""
    from routemaker.facility import separate_pairs

    road, east, _west = _new_jersey_avenue()
    shared = (9, {"highway": "path", "bicycle": "designated", "foot": "designated"},
              _line(-77.0165, 38.9105 - 8 / 111_195))  # fmt: skip
    assert separate_pairs([road, east, shared]) == ({1052356673}, {1436863291})


def test_two_tracks_over_the_same_short_stretch_do_not_add_up():
    """Two tracks beside the same 40% of the road way: 40%, not 80%."""
    from routemaker.facility import roads_with_own_track

    road = (1, dict(NJ_AVENUE_TAGS), _line(-77.0165, 38.9105, n=11))
    north = (2, dict(NJ_TRACK_TAGS), _line(-77.0165, 38.9105 + 8 / 111_195, n=5))
    south = (3, dict(NJ_TRACK_TAGS), _line(-77.0165, 38.9105 - 8 / 111_195, n=5)[::-1])
    assert roads_with_own_track([road, north, south]) == (set(), set())


def test_a_road_with_its_own_painted_lane_is_not_taken_to_say_separate():
    from routemaker.facility import roads_with_own_track, separate_pairs

    road, east, west = _new_jersey_avenue()
    painted = (road[0], {**road[1], "cycleway:right": "lane"}, road[2])
    assert roads_with_own_track([painted, east, west]) == (set(), set())
    assert separate_pairs([painted, east, west]) == (set(), set())


def test_beside_is_within_twenty_metres():
    """F17: 15 m is the lane; 30 m is the far side of a boulevard."""
    road = (1, {"highway": "primary", "cycleway:right": "separate"}, _line(-77.03, 38.90))
    near = (2, {"highway": "cycleway"}, _line(-77.03, 38.90 + 15 / 111_195))
    far = (3, {"highway": "cycleway"}, _line(-77.03, 38.90 + 30 / 111_195))
    assert beside_separate_roads([road, near, far]) == {2}


def test_beside_is_measured_to_the_road_not_its_line_beyond_its_end():
    """F21: a trail carrying straight on past the road's end lies on the
    road's line but is not beside it."""
    road = (1, {"highway": "primary", "cycleway:both": "separate"}, _line(-77.03, 38.90, n=3))
    # The road ends at -77.0296; the trail starts 50 m further east.
    onward = (2, {"highway": "cycleway"}, _line(-77.0290, 38.90))
    assert beside_separate_roads([road, onward]) == set()


@pytest.mark.parametrize(
    ("point", "metres"),
    [((30.0, 0.0), 20.0), ((-5.0, 0.0), 5.0), ((5.0, 3.0), 3.0), ((13.0, 4.0), 5.0)],
)
def test_the_distance_to_a_road_piece_stops_at_its_ends(point, metres):
    """F21, where the grid cannot hide it: past either end of a piece the
    distance is to that end, not to the piece's line."""
    from routemaker.facility import _point_segment_m

    assert _point_segment_m(point, (0.0, 0.0), (10.0, 0.0)) == pytest.approx(metres)


@pytest.mark.parametrize(("near", "beside"), [(5, False), (6, True)])
def test_beside_needs_six_tenths_of_the_way(near, beside):
    """F18: of ten vertices, six near the road is beside it, five is not."""
    road = (1, {"highway": "primary", "cycleway:both": "separate"}, _line(-77.03, 38.90, n=12))
    points = [(-77.03 + i * 0.0002, 38.9001 if i < near else 38.902) for i in range(10)]
    assert beside_separate_roads([road, (2, {"highway": "cycleway"}, points)]) == (
        {2} if beside else set()
    )


def test_only_a_road_is_the_road_a_lane_lies_beside():
    """F19: a trail-class way that carries a `cycleway*=separate` tag is not
    a road, and the path beside it stays a path."""
    odd = (1, {"highway": "footway", "cycleway:right": "separate"}, _line(-77.03, 38.90))
    beside = (2, {"highway": "cycleway"}, _line(-77.03, 38.9001))
    assert beside_separate_roads([odd, beside]) == set()


def test_beside_needs_most_of_the_way():
    road = (1, {"highway": "primary", "cycleway:both": "separate"}, _line(-77.03, 38.90, n=3))
    # Crosses the road and runs off: two of eight vertices near it.
    crossing = (2, {"highway": "cycleway"}, [(-77.0298, 38.8999 + i * 0.0003) for i in range(8)])
    assert beside_separate_roads([road, crossing]) == set()


# The owner, 2026-09-29 (OWNER-DECISIONS 73, 78, 80): how the stress map draws a way.
@pytest.mark.parametrize(
    ("tags", "drawn_as"),
    [
        ({"highway": "motorway"}, "barred"),
        ({"highway": "motorway_link"}, "barred"),
        ({"highway": "motorway", "bicycle": "yes"}, "road"),
        ({"highway": "trunk", "bicycle": "no"}, "barred"),  # the George Washington Parkway
        ({"highway": "trunk", "motorroad": "yes"}, "barred"),
        ({"highway": "trunk"}, "road"),  # US 1, US 50: bicycle-legal
        ({"highway": "trunk", "expressway": "yes", "maxspeed": "55 mph"}, "road"),  # US 340: Avoid
        ({"highway": "secondary", "bicycle": "no", "covered": "yes"}, "barred"),  # BWI arrivals
        # "Don't show roads that most typical people can't ride on" (88): the
        # public may not enter, so the road is hidden, not a barred public road.
        ({"highway": "service", "access": "private", "bicycle": "no"}, "hidden"),
        ({"highway": "service", "access": "private"}, "hidden"),  # BWI's 790013218
        ({"highway": "tertiary", "access": "private"}, "hidden"),  # Pentagon Access Road
        ({"highway": "unclassified", "access": "no", "foot": "private"}, "hidden"),
        ({"highway": "residential", "access": "military"}, "hidden"),
        ({"highway": "residential", "access": "restricted"}, "hidden"),
        ({"highway": "residential", "access": "permit"}, "hidden"),
        ({"highway": "residential", "vehicle": "private"}, "hidden"),
        # The access values the graph closes a way on are no one's to ride either.
        *(
            ({"highway": "service", "access": value}, "hidden")
            for value in sorted(facility_rules.ACCESS_CLOSES)
        ),
        ({"highway": "track", "vehicle": "agricultural"}, "hidden"),
        ({"highway": "service", "access": "emergency", "bicycle": "yes"}, "road"),
        ({"highway": "path", "vehicle": "restricted"}, "hidden"),
        ({"highway": "residential", "bicycle": "private"}, "hidden"),
        ({"highway": "service", "access": "private", "bicycle": "yes"}, "road"),
        ({"highway": "residential", "access": "no", "bicycle": "designated"}, "road"),  # car-free
        ({"highway": "tertiary", "access": "permissive"}, "road"),  # Patton Drive
        ({"highway": "residential", "access": "destination"}, "road"),
        # Legal, drawn and rated (review RL-1; the owner, 2026-10-16).
        ({"highway": "primary", "bicycle": "use_sidepath"}, "road"),
        ({"highway": "residential"}, "road"),
        ({"highway": "corridor", "indoor": "yes", "level": "1"}, "hidden"),  # BWI's terminal
        ({"highway": "corridor"}, "hidden"),
        ({"highway": "via_ferrata", "name": "Go Ape"}, "hidden"),  # a zip-line course (2026-10-22)
        ({"highway": "via_ferrata", "bicycle": "yes"}, "hidden"),
        ({"highway": "footway", "indoor": "yes"}, "hidden"),
        # A footway no bicycle tag opens is barred, not drawn as a bike path
        # (OWNER-DECISIONS 278, 290(b)).
        ({"highway": "footway", "indoor": "no"}, "barred"),
        ({"highway": "elevator"}, "hidden"),
        ({"highway": "construction"}, "hidden"),
        (
            {"highway": "footway", "bicycle": "no"},
            "barred",
        ),  # a public path a bicycle may not ride: left to the base map
        ({"highway": "path", "bicycle": "no"}, "barred"),
        ({"highway": "steps"}, "barred"),
        ({"highway": "footway", "bicycle": "dismount"}, "road"),  # kept, flagged: walk it
        ({"highway": "path"}, "road"),
        ({"highway": "path", "access": "private"}, "hidden"),  # inside the fence
        ({"highway": "footway", "access": "private", "foot": "yes"}, "barred"),
        ({"highway": "path", "access": "private", "foot": "yes"}, "barred"),
        ({"highway": "cycleway", "access": "no", "bicycle": "designated"}, "road"),
        ({"highway": "footway", "access": "private", "bicycle": "private"}, "hidden"),
        # Mapped as impassable: Valhalla closes it to every vehicle (3.6.0,
        # valhalla/valhalla#5023), unless a bicycle tag reopens it.
        ({"highway": "residential", "smoothness": "impassable"}, "barred"),
        ({"highway": "residential", "impassable": "yes"}, "barred"),
        ({"highway": "residential", "smoothness": "impassable", "bicycle": "yes"}, "road"),
        ({"highway": "path", "smoothness": "impassable"}, "barred"),
        ({"highway": "path", "smoothness": "impassable", "bicycle": "yes"}, "road"),
        ({"highway": "residential", "smoothness": "bad"}, "road"),
        # A bicycle is a vehicle: a public `vehicle` grant opens a footway
        # (Valhalla 3.6.2, valhalla/valhalla#5802); a restricted one does not.
        ({"highway": "footway", "vehicle": "yes"}, "road"),
        ({"highway": "footway", "vehicle": "yes;designated"}, "road"),
        ({"highway": "footway", "vehicle": "delivery"}, "barred"),
        ({"highway": "path", "vehicle": "delivery"}, "road"),
        ({"highway": "cycleway", "vehicle": "destination"}, "road"),
        ({"highway": "path", "access": "no", "foot": "yes", "vehicle": "delivery"}, "barred"),
        # Access lists are narrowed to their most restrictive part.
        ({"highway": "path", "bicycle": "no;yes"}, "barred"),
        ({"highway": "footway", "bicycle": "yes;designated"}, "road"),
    ],
)
def test_the_map_class_of_a_way(tags, drawn_as) -> None:
    assert facility_rules.map_class(tags).value == drawn_as


@pytest.mark.parametrize(
    ("tags", "beside"),
    [
        ({"highway": "primary", "cycleway:left": "separate"}, True),  # 15th Street NW
        ({"highway": "primary", "cycleway:both": "separate"}, True),
        ({"highway": "primary", "cycleway": "track"}, False),  # the lane is on the road way
        ({"highway": "primary"}, False),
        ({"highway": "cycleway", "cycleway": "separate"}, False),  # the facility itself
    ],
)
def test_a_road_with_its_bikeway_mapped_beside_it(tags, beside) -> None:
    assert facility_rules.has_separate_bikeway(tags) is beside


@pytest.mark.parametrize(
    ("tags", "drawn_as"),
    [
        # "There's a lot of side paths and parking lots that probably don't need
        # to show up." - "Sidewalks + small paths" (OWNER-DECISIONS 82).
        ({"highway": "footway", "footway": "sidewalk"}, "hidden"),
        ({"highway": "footway", "footway": "sidewalk", "bicycle": "yes"}, "hidden"),
        (
            {"highway": "footway", "footway": "sidewalk", "bicycle": "designated"},
            "road",
        ),  # a roadside trail
        ({"highway": "path", "path": "sidewalk"}, "hidden"),
        # The Anacostia Riverwalk Trail's sidewalk stretches (ways 1165002638, 1444409547).
        (
            {
                "highway": "footway",
                "footway": "sidewalk",
                "bicycle": "yes",
                "name": "Anacostia Riverwalk Trail",
            },
            "road",
        ),
        ({"highway": "footway", "footway": "sidewalk", "name": "K Street Northwest"}, "hidden"),
        # "Keep tagged sidepaths" (OWNER-DECISIONS 115): open to bicycles and segregated-tagged.
        (
            {"highway": "footway", "footway": "sidewalk", "bicycle": "yes", "segregated": "no"},
            "road",
        ),
        (
            {"highway": "footway", "footway": "sidewalk", "bicycle": "yes", "segregated": "yes"},
            "road",
        ),
        (
            {
                "highway": "footway",
                "footway": "sidewalk",
                "bicycle": "permissive",
                "segregated": "no",
            },
            "road",
        ),
        (
            {"highway": "footway", "footway": "sidewalk", "segregated": "no"},
            "hidden",
        ),  # no bicycle tag
        (
            {"highway": "footway", "footway": "sidewalk", "bicycle": "no", "segregated": "no"},
            "hidden",
        ),
        # The Veirs Mill Road sidepath once the owner's access row is applied.
        (
            {
                "highway": "footway",
                "footway": "sidewalk",
                "surface": "concrete",
                "bicycle": "designated",
            },
            "road",
        ),
        # A trail not yet built (the Mount Vernon Trail's 2030 section) is not drawn.
        (
            {"highway": "construction", "construction": "cycleway", "name": "Mount Vernon Trail"},
            "hidden",
        ),
        ({"highway": "cycleway", "cycleway": "sidewalk", "bicycle": "designated"}, "road"),
        ({"highway": "footway", "footway": "crossing"}, "hidden"),
        ({"highway": "footway", "footway": "crossing", "bicycle": "designated"}, "road"),
        ({"highway": "cycleway", "cycleway": "crossing"}, "road"),  # the trail's own crossing
        ({"highway": "footway", "footway": "traffic_island"}, "hidden"),
        ({"highway": "service", "service": "parking_aisle"}, "hidden"),
        ({"highway": "service", "service": "driveway"}, "hidden"),
        ({"highway": "service", "service": "drive-through"}, "hidden"),
        # Pennyfield Lock Road's last stretch to Lock 22 (way 137401070): open to
        # bicycles by its own tags, so drawn as the road routing makes it (#197).
        (
            {
                "highway": "service",
                "service": "driveway",
                "name": "Pennyfield Lock Road",
                "bicycle": "yes",
                "motor_vehicle": "yes",
            },
            "road",
        ),
        ({"highway": "service", "service": "parking_aisle", "bicycle": "designated"}, "road"),
        # A private lot's aisle stays off whatever its bicycle tag (the remap keeps
        # upstream's destination-only flag on it too).
        (
            {
                "highway": "service",
                "service": "parking_aisle",
                "bicycle": "yes",
                "access": "private",
            },
            "hidden",
        ),
        (
            {"highway": "service", "service": "driveway", "bicycle": "yes", "vehicle": "no"},
            "hidden",
        ),
        ({"highway": "service", "service": "driveway", "bicycle": "dismount"}, "hidden"),
        (
            {"highway": "service", "service": "drive-through", "bicycle": "yes", "vehicle": "yes"},
            "road",
        ),
        (
            {"highway": "service", "service": "driveway", "bicycle": "yes", "access": "permissive"},
            "road",
        ),
        # Destination-only by its own access: the remap keeps upstream's flag, so
        # the map keeps it off as well.
        (
            {
                "highway": "service",
                "service": "driveway",
                "bicycle": "yes",
                "access": "destination",
            },
            "hidden",
        ),
        ({"highway": "service", "service": "alley"}, "alley"),  # item 100: close in, faint
        ({"highway": "service"}, "road"),
        ({"highway": "path"}, "road"),  # its length and ends decide (short_paths_to_hide)
        ({"highway": "footway"}, "barred"),  # no bicycle tag: a bicycle may not ride it
    ],
)
def test_sidewalks_crossings_and_parking_lots_are_left_off_the_map(tags, drawn_as) -> None:
    assert facility_rules.map_class(tags).value == drawn_as


def _west_east(lon0, lat, metres):
    """A west-east line `metres` long at latitude `lat`."""
    import math

    return [(lon0, lat), (lon0 + metres / (111_320 * math.cos(math.radians(lat))), lat)]


def test_short_unnamed_paths_are_hidden_unless_they_join_two_kept_trails() -> None:
    trail = {"highway": "cycleway", "name": "Rock Creek Trail"}
    link = {"highway": "path"}
    ways = [
        (1, trail, [10, 11, 12], _west_east(-77.05, 38.95, 900)),
        (2, trail, [20, 21], _west_east(-77.04, 38.95, 900)),
        (3, link, [12, 20], _west_east(-77.045, 38.95, 60)),  # joins the two: kept
        (4, link, [12, 30], _west_east(-77.045, 38.951, 60)),  # a spur: hidden
        (5, link, [40, 41], _west_east(-77.03, 38.95, 140)),  # alone, short: hidden
        (6, link, [50, 51], _west_east(-77.02, 38.95, 400)),  # long: kept
        (
            7,
            {"highway": "path", "name": "Glover Trail"},
            [60, 61],
            _west_east(-77.01, 38.95, 50),
        ),  # named
        (
            8,
            {"highway": "footway", "bicycle": "designated"},
            [70, 71],
            _west_east(-77.0, 38.95, 50),
        ),
        (9, {"highway": "footway", "footway": "sidewalk"}, [12, 21], _west_east(-77.0, 38.96, 50)),
        (10, {"highway": "residential"}, [80, 81], _west_east(-76.99, 38.95, 50)),
    ]
    assert facility_rules.short_paths_to_hide(ways) == {4, 5}
    assert facility_rules.SHORT_PATH_M == 150
    # A sidewalk is not a kept trail for the joining rule: a link to one is a spur.
    assert facility_rules.short_paths_to_hide(
        [ways[0], ways[8], (11, link, [12, 21], _west_east(0, 0, 30))]
    ) == {11}


def test_a_short_link_mapped_in_pieces_is_kept_when_the_chain_joins_two_trails() -> None:
    """The owner, 2026-10-28: a link from Percheron Trail under Airpark Road to Tree Farm
    Trail (ways 971529119 and its tunnel 971529120) was hidden, each piece touching a trail
    at one end only. "see why this trail isn't marked, and others like it"."""
    trail = {"highway": "path", "name": "Percheron Trail", "bicycle": "designated"}
    other = {"highway": "path", "name": "Tree Farm Trail", "bicycle": "yes"}
    link = {"highway": "path", "bicycle": "yes", "surface": "unpaved"}
    tunnel = {**link, "tunnel": "yes", "layer": "-1"}
    ways = [
        (1, trail, [10, 11], _west_east(-77.14, 39.15, 900)),
        (2, other, [20, 21], _west_east(-77.15, 39.15, 900)),
        (3, link, [11, 30], _west_east(-77.141, 39.15, 130)),
        (4, tunnel, [30, 20], _west_east(-77.142, 39.15, 40)),
    ]
    assert facility_rules.short_paths_to_hide(ways) == set()
    # A spur in two pieces still goes: its chain touches one trail.
    spur = [
        ways[0],
        (5, link, [11, 40], _west_east(0, 0, 60)),
        (6, link, [40, 41], _west_east(0, 0, 60)),
    ]
    assert facility_rules.short_paths_to_hide(spur) == {5, 6}
    # A chain touching the same trail node twice is a loop off it, not a link.
    loop = [
        ways[0],
        (7, link, [11, 50], _west_east(0, 0, 60)),
        (8, link, [50, 11], _west_east(0, 0, 60)),
    ]
    assert facility_rules.short_paths_to_hide(loop) == {7, 8}
    # A web of more pieces than a split link has stays hidden, as before.
    web = (
        [ways[0], ways[1]]
        + [
            (100 + i, link, [n, n + 1], _west_east(0, 0, 30))
            for i, n in enumerate([11, 61, 62, 63])
        ]
        + [(110, link, [64, 20], _west_east(0, 0, 30))]
    )
    assert facility_rules.short_paths_to_hide(web) == {100, 101, 102, 103, 110}
    assert facility_rules.SHORT_LINK_PIECES == 3
    # A spur off the middle of a split link goes; the link stays. The link runs 170 m in
    # all, a path network by its length (`short_paths_to_hide`, 2026-11-22), so a ring
    # on it (round a fountain) is drawn with it.
    side = [(9, link, [30, 70], _west_east(0, 0, 40)), (12, link, [30, 30], _west_east(0, 0, 40))]
    assert facility_rules.short_paths_to_hide([*ways, *side]) == {9}
    branch = [
        (13, link, [30, 71], _west_east(0, 0, 40)),
        (14, link, [71, 72], _west_east(0, 0, 40)),
    ]
    assert facility_rules.short_paths_to_hide([*ways, *branch]) == {13, 14}
    # Pieces meeting at a kept trail's node are not one link: each stands alone.
    at_trail = [
        ways[0],
        ways[1],
        (15, link, [80, 11], _west_east(0, 0, 40)),
        (16, link, [11, 20], _west_east(0, 0, 40)),
    ]
    assert facility_rules.short_paths_to_hide(at_trail) == {15}


def test_a_web_of_short_walks_is_drawn_as_the_path_network_it_is() -> None:
    """The owner, 2026-11-22, of the Washington Monument grounds: "There are missing
    paths near the washington monument". The grounds' walks (opened by
    `routemaker.mallgrounds`) are mapped in pieces under 150 m, split at every junction
    and joined mid-way (ways 895025349, 895025342, 895025348 and the ring 895025344 round
    the Sylvan Theatre's marker), so each piece was hidden as a short path. A web that
    runs 150 m or more in all, less its true dead ends, is a path network and drawn."""
    walk = {"highway": "footway", "bicycle": "yes", "surface": "concrete:plates"}
    loop = {"highway": "footway", "bicycle": "yes"}  # the Monument's loop: long, kept
    sidewalk = {"highway": "footway", "footway": "sidewalk"}
    ways = [
        (1, loop, [10, 11, 12], _west_east(-77.036, 38.889, 600)),
        (2, sidewalk, [50, 51, 52], _west_east(-77.032, 38.888, 300)),
        # From the loop to a node in the middle of the next walk.
        (3, walk, [11, 20], _west_east(0, 0, 83)),
        (4, walk, [12, 20, 22], _west_east(0, 0, 109)),
        # The ring round the marker, and on to the street's sidewalk.
        (5, walk, [22, 23, 22], _west_east(0, 0, 44)),
        (6, walk, [22, 51], _west_east(0, 0, 33)),
        # A bench spur: an end nothing else meets.
        (7, walk, [23, 90], _west_east(0, 0, 12)),
    ]
    assert facility_rules.short_paths_to_hide(ways) == {7}
    # The same walks under 150 m in all are still a short path, hidden.
    small = [
        ways[0],
        ways[1],
        (3, walk, [11, 20], _west_east(0, 0, 40)),
        (6, walk, [20, 51], _west_east(0, 0, 40)),
    ]
    assert facility_rules.short_paths_to_hide(small) == {3, 6}
    # A loop of walks that meets nothing else is not a network on the map.
    island = [
        (20, walk, [60, 61], _west_east(0, 0, 60)),
        (21, walk, [61, 62], _west_east(0, 0, 60)),
        (22, walk, [62, 60], _west_east(0, 0, 60)),
    ]
    assert facility_rules.short_paths_to_hide([*ways, *island]) == {7, 20, 21, 22}
    # A spur whose only end beyond the web is a way already hidden upstream (left
    # out of `ways` by the caller) is a dead end.
    assert facility_rules.short_paths_to_hide([w for w in ways if w[0] != 2]) == {6, 7}


def test_a_sidewalk_run_that_is_the_only_link_between_two_trails_is_drawn() -> None:
    """The owner, 2026-11-15, of the side path along Saint Elizabeths Rd SE (OSM
    footway=sidewalk + bicycle=yes, ways 1001796647 and on) between the I-295 / Malcolm X
    path and the Anacostia Riverwalk Trail: "a connector and it isn't shown anymore"."""
    malcolm_x = {"highway": "cycleway", "name": "I-295 / Malcolm X Interchange Shared Use Path"}
    riverwalk = {"highway": "cycleway", "name": "Anacostia Riverwalk Trail"}
    side = {"highway": "footway", "footway": "sidewalk", "bicycle": "yes"}
    crossing = {"highway": "footway", "footway": "crossing", "bicycle": "yes"}
    plain = {"highway": "footway", "footway": "sidewalk"}
    ways = [
        (1, malcolm_x, [10, 11], _west_east(-77.01, 38.85, 900)),
        (2, riverwalk, [20, 21], _west_east(-77.00, 38.86, 900)),
        (3, side, [11, 30], _west_east(-77.0, 38.852, 500)),
        (4, crossing, [30, 31], _west_east(-77.0, 38.854, 20)),
        (5, side, [31, 20], _west_east(-77.0, 38.855, 300)),
        # A longer way round over the same sidewalks: only the shortest run is drawn.
        (6, side, [30, 40], _west_east(-77.0, 38.856, 300)),
        (7, side, [40, 20], _west_east(-77.0, 38.857, 300)),
        # A sidewalk spur off the run joins nothing.
        (8, side, [31, 50], _west_east(-77.0, 38.858, 100)),
    ]
    assert facility_rules.trail_link_sidewalks(ways) == {3, 4, 5}
    # A sidewalk not open to bicycles carries no link (routing would not ride it).
    assert (
        facility_rules.trail_link_sidewalks([*ways[:2], (3, plain, [11, 20], ways[2][3])]) == set()
    )
    # A way routing closes or the map hides neither carries nor anchors a link.
    assert facility_rules.trail_link_sidewalks(ways, hidden={4}) == {3, 6, 7}
    assert facility_rules.trail_link_sidewalks(ways, hidden={2}) == set()
    # Two trails a drawn trail already joins need no sidewalk between them.
    joined = [*ways, (9, riverwalk, [10, 21], _west_east(-77.02, 38.85, 900))]
    assert facility_rules.trail_link_sidewalks(joined) == set()
    # Too long a run is a walk along streets, not a link.
    far = [*ways[:2], (3, side, [11, 20], _west_east(-77.0, 38.852, 2500))]
    assert facility_rules.trail_link_sidewalks(far) == set()
    assert facility_rules.TRAIL_LINK_SIDEWALK_M == 1600
    # Three trails a web of sidewalks joins pairwise: one line per gap, shortest first.
    third = {"highway": "cycleway", "name": "Suitland Parkway Trail"}
    web = [
        *ways[:2],
        (10, third, [60, 61], _west_east(-76.99, 38.86, 900)),
        (11, side, [11, 20], _west_east(-77.0, 38.852, 300)),
        (12, side, [20, 60], _west_east(-77.0, 38.853, 400)),
        (13, side, [11, 60], _west_east(-77.0, 38.854, 500)),
    ]
    assert facility_rules.trail_link_sidewalks(web) == {11, 12}
    # An indoor crosswalk is no link.
    indoor = [*ways[:2], (3, {**side, "indoor": "yes"}, [11, 20], ways[2][3])]
    assert facility_rules.trail_link_sidewalks(indoor) == set()
    # By its tags alone a sidewalk stays off the map; the rebuild draws the run (`map_class_of`).
    assert facility_rules.map_class(side) is facility_rules.MapClass.HIDDEN


def test_roads_inside_a_military_base_are_found_and_trails_along_it_are_not() -> None:
    """ "Don't show roads that most typical people can't ride on, such as within
    military bases, or the pentagon" (OWNER-DECISIONS 88)."""
    from pipeline import restricted_areas as military

    square = [(-77.06, 38.866), (-77.05, 38.866), (-77.05, 38.876), (-77.06, 38.876)]
    hole = [(-77.057, 38.869), (-77.053, 38.869), (-77.053, 38.873), (-77.057, 38.873)]
    pentagon = ((-77.06, 38.866, -77.05, 38.876), [square], [hole])
    assert military.is_military_area({"landuse": "military", "name": "The Pentagon"})
    assert military.is_military_area({"military": "base"})
    assert not military.is_military_area({"military": "no"})
    assert not military.is_military_area({"landuse": "residential"})
    ways = [
        (
            1,
            {"highway": "tertiary", "name": "Connector Road"},
            [(-77.059, 38.867), (-77.058, 38.868)],
        ),
        (2, {"highway": "tertiary"}, [(-77.055, 38.871), (-77.054, 38.872)]),  # in the hole
        (
            3,
            {"highway": "secondary"},
            [(-77.059, 38.867), (-77.04, 38.867), (-77.03, 38.867)],
        ),  # mostly out
        (
            4,
            {"highway": "cycleway", "name": "Mount Vernon Trail"},
            [(-77.059, 38.867), (-77.058, 38.868)],
        ),
        (5, {"highway": "tertiary"}, [(-77.07, 38.86), (-77.069, 38.861)]),  # outside
        (6, {"building": "yes"}, [(-77.059, 38.867)]),
    ]
    assert military.roads_inside(ways, [pentagon]) == {1}
    assert military.roads_inside(ways, []) == set()


def test_the_riverwalk_through_the_navy_yard_stays_and_the_streets_beside_it() -> None:
    """The owner, 2026-09-29, of the Washington Navy Yard: "There's a trail that
    open near the water." (OWNER-DECISIONS 94). On the dials box extract the
    Anacostia Riverwalk Trail's two ways inside the Navy Yard's area are
    highway=cycleway, bicycle=designated, foot=designated, no access or
    opening_hours tag: a public trail, routable, and never area-tested."""
    from pipeline import restricted_areas as military

    riverwalk = {
        "highway": "cycleway",
        "name": "Anacostia Riverwalk Trail",
        "bicycle": "designated",
        "foot": "designated",
    }
    assert facility_rules.map_class(riverwalk).value == "road"
    yard = (
        (-77.0, 38.871, -76.991, 38.8765),
        [[(-77.0, 38.871), (-76.991, 38.871), (-76.991, 38.8765), (-77.0, 38.8765)]],
        [],
    )
    ways = [
        (1, riverwalk, [(-76.998, 38.8715), (-76.994, 38.8715)]),  # along the water, inside
        (
            2,
            {"highway": "service", "name": "Dahlgren Avenue Southeast"},
            [(-76.996, 38.874), (-76.995, 38.874)],
        ),
        (
            3,
            {"highway": "primary", "name": "M Street Southeast"},
            [(-77.0, 38.877), (-76.99, 38.877)],
        ),  # outside
        (
            4,
            {"highway": "unclassified", "name": "Water Street Southeast"},
            [(-77.003, 38.873), (-77.001, 38.873)],
        ),
    ]
    assert military.roads_inside(ways, [yard]) == {2}
    for tags in (ways[2][1], ways[3][1]):
        assert facility_rules.map_class(tags).value == "road"


@pytest.mark.parametrize(
    ("tags", "drawn_as"),
    [
        # "Alley cut throughs should only be used if the roads are very problematic
        # nearby. Cut down on showing them" (OWNER-DECISIONS 100).
        ({"highway": "service", "service": "alley"}, "alley"),
        ({"highway": "service", "service": "alley", "access": "private"}, "hidden"),
        # Routing prices an alley whatever its bicycle tag (is_real_alley), so
        # one open to bicycles is still drawn as an alley.
        ({"highway": "service", "service": "alley", "bicycle": "yes"}, "alley"),
        ({"highway": "service", "service": "alley", "bicycle": "designated"}, "alley"),
        ({"highway": "service", "bicycle": "yes"}, "road"),
        ({"highway": "service"}, "road"),
        ({"highway": "residential", "name": "Alley Street"}, "road"),
        # The Lua marks tier-5 roads service=alley in Valhalla's extract only; the
        # source road is what map_class reads.
        ({"highway": "trunk", "expressway": "yes", "maxspeed": "55 mph"}, "road"),
    ],
)
def test_an_alley_is_its_own_map_class(tags, drawn_as) -> None:
    assert facility_rules.map_class(tags).value == drawn_as


def _box(west, south, east, north):
    ring = [(west, south), (east, south), (east, north), (west, north)]
    return ((west, south, east, north), [ring], [])


def test_the_kinds_of_restricted_area() -> None:
    from pipeline import restricted_areas as areas

    assert areas.area_kind({"landuse": "military"}) == "military"
    assert (
        areas.area_kind({"landuse": "cemetery", "name": "Arlington National Cemetery"})
        == "cemetery"
    )
    assert (
        areas.area_kind({"amenity": "grave_yard", "name": "Congressional Cemetery"}) == "cemetery"
    )
    assert areas.area_kind({"amenity": "parking"}) == "parking"
    assert areas.area_kind({"parking": "surface"}) == "parking"
    assert areas.area_kind({"parking": "multi-storey"}) == "parking"
    assert areas.area_kind({"parking": "street_side"}) is None
    assert areas.area_kind({"landuse": "residential"}) is None


def test_every_way_inside_a_cemetery_is_found_but_a_signed_trail_and_a_trail_beside_it():
    """ "There's a lot of cemetary roads, such as arlington national cemetary. We
    shouldn't have these roads on here, even if some of them can be technically
    ridden. I don't want to encourage a cemetary cut through as it's
    disrespectful." (OWNER-DECISIONS 98)"""
    from pipeline import restricted_areas as areas

    arlington = _box(-77.08, 38.87, -77.06, 38.885)
    ways = [
        (
            1,
            {"highway": "service", "name": "Eisenhower Drive"},
            [(-77.07, 38.875), (-77.069, 38.876)],
        ),
        (2, {"highway": "footway"}, [(-77.075, 38.878), (-77.074, 38.879)]),
        (
            3,
            {"highway": "cycleway", "bicycle": "designated"},
            [(-77.075, 38.872), (-77.074, 38.873)],
        ),
        # The Mount Vernon Trail and Memorial Avenue run outside the boundary.
        (
            4,
            {"highway": "cycleway", "name": "Mount Vernon Trail"},
            [(-77.055, 38.875), (-77.054, 38.88)],
        ),
        (
            5,
            {"highway": "secondary", "name": "Memorial Avenue"},
            [(-77.059, 38.881), (-77.05, 38.882)],
        ),
        (6, {"building": "yes"}, [(-77.07, 38.875)]),
    ]
    assert areas.cemetery_ways(ways, [arlington]) == {1, 2}
    assert areas.cemetery_ways(ways, []) == set()


def test_a_cemetery_holds_a_way_by_its_length_inside_and_never_a_public_road():
    # Hunt A3 (2026-11-08): the cemetery rule counted vertices, so a street sharing the
    # outline's nodes on the south or west edge was "inside", and so was a long two-node
    # way with one end just inside; each became destination-only and left the map. It
    # now measures length inside, as the military rule does (OWNER-DECISIONS 437), and a
    # public road the outline takes in stays out of it.
    from pipeline import restricted_areas as areas

    cemetery = _box(-77.0, 38.9, -76.99, 38.91)
    drive = {"highway": "service"}
    ways = [
        # Along the south and west edges, on the outline's own nodes: before, inside.
        (1, drive, [(-77.0, 38.9), (-76.995, 38.9), (-76.99, 38.9)]),
        (2, drive, [(-77.0, 38.9), (-77.0, 38.905), (-77.0, 38.91)]),
        # 6 km long, one end 400 m inside: before, inside (one of two vertices).
        (3, drive, [(-76.995, 38.905), (-76.95, 38.95)]),
        # Well inside: still inside.
        (4, drive, [(-76.998, 38.902), (-76.992, 38.908)]),
        # Public roads across the middle: a numbered road and a residential street.
        (5, {"highway": "secondary", "ref": "MD 410"}, [(-77.001, 38.905), (-76.989, 38.905)]),
        (6, {"highway": "residential", "name": "Elm St"}, [(-76.995, 38.899), (-76.995, 38.911)]),
        # A residential-class drive the cemetery keeps private is its own.
        (
            7,
            {"highway": "residential", "access": "private"},
            [(-76.998, 38.908), (-76.992, 38.908)],
        ),
        # Review of hunt A3: a drive tagged residential, named or not, wholly inside the
        # outline is the cemetery's own (OWNER-DECISIONS 98; before this review: let out
        # by class alone). A named street of tertiary class or above stays a public street.
        (
            8,
            {"highway": "residential", "name": "Memorial Dr"},
            [(-76.998, 38.903), (-76.992, 38.903)],
        ),
        (9, {"highway": "unclassified"}, [(-76.998, 38.904), (-76.992, 38.904)]),
        (10, {"highway": "tertiary", "name": "Oak Ave"}, [(-76.998, 38.906), (-76.992, 38.906)]),
        # A residential street just poking past the outline (under CEMETERY_LEAVES_M) is held.
        (11, {"highway": "residential"}, [(-76.9955, 38.89995), (-76.9955, 38.909)]),
        # The owner, 2026-11-08: "Some are named, focus more on the area than street
        # names. When in doubt leave it open." The same tertiary street with no name is
        # the doubt case and stays open (before: held, as the name was the test).
        (12, {"highway": "tertiary"}, [(-76.998, 38.907), (-76.992, 38.907)]),
        # And a name does not let a drive out: a named unclassified drive is held.
        (
            13,
            {"highway": "unclassified", "name": "Grant Dr"},
            [(-76.998, 38.9015), (-76.992, 38.9015)],
        ),
    ]
    assert areas.cemetery_ways(ways, [cemetery]) == {4, 7, 8, 9, 11, 13}


def test_a_parking_lots_own_ways_are_found_and_the_street_past_it_is_not():
    """ "Also, no need to stripe through all the parking lots." (OWNER-DECISIONS 99)"""
    from pipeline import restricted_areas as areas

    lot = _box(-77.12, 39.05, -77.11, 39.056)
    ways = [
        (1, {"highway": "service"}, [(-77.118, 39.052), (-77.112, 39.052)]),  # an aisle, no tag
        (2, {"highway": "footway"}, [(-77.117, 39.053), (-77.116, 39.054)]),
        (
            3,
            {"highway": "footway", "name": "Bethesda Trolley Trail"},
            [(-77.117, 39.051), (-77.116, 39.052)],
        ),
        (
            4,
            {"highway": "footway", "bicycle": "designated"},
            [(-77.115, 39.051), (-77.114, 39.052)],
        ),
        (
            5,
            {"highway": "primary", "name": "Rockville Pike"},
            [(-77.119, 39.0505), (-77.105, 39.0505)],
        ),
        (6, {"highway": "residential"}, [(-77.119, 39.055), (-77.111, 39.055)]),  # a street through
        (
            7,
            {"highway": "service", "name": "Capitol Circle Drive"},
            [(-77.118, 39.054), (-77.113, 39.054)],
        ),
    ]
    assert areas.parking_ways(ways, [lot]) == {1, 2}


def test_the_index_finds_an_area_across_its_cells_and_misses_one_far_away():
    from pipeline import restricted_areas as areas

    big = _box(-77.2, 38.8, -76.9, 39.0)  # many grid cells
    far = _box(-76.0, 39.5, -75.99, 39.51)
    ways = [
        (1, {"highway": "service"}, [(-77.1, 38.9)]),
        (2, {"highway": "service"}, [(-76.5, 39.3)]),
    ]
    assert areas.parking_ways(ways, [big, far]) == {1}


# The car-free piece of Beach Drive (way 24976160) as the 2026-10-03 extract tags it.
BEACH_DRIVE_CAR_FREE = {
    "bicycle_road": "yes",
    "cycleway": "track",
    "foot": "yes",
    "highway": "pedestrian",
    "motor_vehicle": "no",
    "surface": "asphalt",
}


def test_a_signed_bicycle_road_stays_on_the_map() -> None:
    """OWNER-DECISIONS 442: routable, so drawn; for the map only."""
    assert facility_rules.map_class(BEACH_DRIVE_CAR_FREE).value == "road"
    assert facility_rules.map_class({**BEACH_DRIVE_CAR_FREE, "cyclestreet": "yes"}).value == "road"
    # A bicycle tag that says no still wins, and without the sign it is barred.
    assert facility_rules.map_class({**BEACH_DRIVE_CAR_FREE, "bicycle": "no"}).value == "barred"
    unsigned = {k: v for k, v in BEACH_DRIVE_CAR_FREE.items() if k != "bicycle_road"}
    assert facility_rules.map_class(unsigned).value == "barred"
    # The facility class, which routing reads, is unchanged by it.
    assert facility_rules.facility(BEACH_DRIVE_CAR_FREE) == facility_rules.facility(unsigned)
    # `cyclestreet=yes` alone signs it too; any other value of either key does not.
    assert facility_rules.map_class({**unsigned, "cyclestreet": "yes"}).value == "road"
    assert facility_rules.is_bicycle_road({**unsigned, "cyclestreet": "yes"})
    for key in ("bicycle_road", "cyclestreet"):
        for value in ("no", "designated", "planned"):
            assert not facility_rules.is_bicycle_road({**unsigned, key: value}), (key, value)
            assert facility_rules.map_class({**unsigned, key: value}).value == "barred"
    # A crosswalk signed so is still a crosswalk.
    crossing = {"highway": "footway", "footway": "crossing", "bicycle_road": "yes"}
    assert facility_rules.map_class(crossing).value == "hidden"


@pytest.mark.parametrize(
    ("tags", "reason"),
    [
        ({"highway": "residential", "smoothness": "impassable"}, "impassable"),
        ({"highway": "track", "impassable": "yes"}, "impassable"),
        ({"highway": "residential", "smoothness": "impassable", "bicycle": "yes"}, None),
        ({"highway": "residential", "smoothness": "impassable", "access": "private"}, "private"),
        ({"highway": "residential", "smoothness": "very_bad"}, None),
    ],
)
def test_the_panel_says_a_way_is_mapped_as_impassable(tags, reason) -> None:
    assert facility_rules.bike_access_reason(tags) == reason


def test_the_map_s_vehicle_tables_are_the_trail_models() -> None:
    from routemaker import trailaccess

    grants = {k for k, v in trailaccess.UPSTREAM_VEHICLE_ACCESS.items() if v}
    assert facility_rules.VEHICLE_GRANTS == grants


# --- Buses are motor traffic (FOLLOWUP-BUS-ROADS) ------------------------------

# Shaped as the review of wip/pre-rebuild (2026-10-06) describes Exchange Ave
# and Fayette St in Baltimore and Neabsco Stream Dr: closed to motor vehicles,
# open to buses. Not copied from the extract.
BUS_ROAD = {"highway": "tertiary", "motor_vehicle": "no", "bus": "yes"}


@pytest.mark.parametrize(
    "buses", [{"bus": "yes"}, {"bus": "designated"}, {"psv": "yes"}, {"psv": "designated"}]
)
def test_a_road_open_to_buses_is_not_car_free(buses):
    road = {"highway": "tertiary", "motor_vehicle": "no", **buses}
    assert not closed_to_motor_traffic(road)
    assert facility(road) is N
    # The bicycle tag that reopens a road closed to every vehicle does not make
    # a bus road car-free either.
    shut = {"highway": "service", "access": "no", "bicycle": "yes", **buses}
    assert not closed_to_motor_traffic(shut)
    assert facility(shut) is N


def test_the_control_without_buses_is_still_a_path():
    for buses in ({}, {"bus": "no"}, {"psv": "no"}, {"psv": "permit"}):
        road = {"highway": "tertiary", "motor_vehicle": "no", **buses}
        assert closed_to_motor_traffic(road), buses
        assert facility(road) is P


# --- So are trucks, and cars a more specific tag lets in (the owner, 2026-12-30) ---------

# The two found on the beta: US 219 Truck at Ridgway PA (OSM way 11881279) and US 60 in
# Huntington WV (way 120493845), both shown as traffic-free paths.
US_219_TRUCK = {
    "highway": "trunk",
    "expressway": "yes",
    "hgv": "designated",
    "lanes": "1",
    "maxspeed": "20 mph",
    "motor_vehicle": "no",
    "oneway": "yes",
}
US_60 = {"highway": "primary", "access": "no", "motor_vehicle": "yes", "bicycle": "yes"}


@pytest.mark.parametrize(
    "road",
    [
        US_219_TRUCK,
        US_60,
        {"highway": "service", "motorcar": "no", "hgv": "yes"},
        {"highway": "service", "motor_vehicle": "no", "goods": "yes"},
        {"highway": "service", "motor_vehicle": "no", "coach": "designated"},
        {"highway": "service", "motor_vehicle": "no", "taxi": "yes"},
        {"highway": "unclassified", "vehicle": "no", "motor_vehicle": "yes", "bicycle": "yes"},
        {"highway": "residential", "motor_vehicle": "no", "motorcar": "yes"},
        {"highway": "service", "access": "no", "vehicle": "yes", "bicycle": "yes"},
    ],
)
def test_a_road_a_more_specific_tag_keeps_traffic_on_is_not_a_path(road):
    assert not closed_to_motor_traffic(road)
    assert facility(road) is N


@pytest.mark.parametrize(
    "road",
    [
        {"highway": "tertiary", "motor_vehicle": "no", "hgv": "no"},
        {"highway": "tertiary", "motor_vehicle": "no", "hgv": "delivery"},
        # Authorized vehicles only, and a road whose most specific tag shuts cars out.
        {"highway": "track", "access": "no", "motor_vehicle": "official", "bicycle": "yes"},
        {"highway": "unclassified", "motor_vehicle": "yes", "motorcar": "no"},
    ],
)
def test_a_road_no_tag_keeps_traffic_on_is_still_a_path(road):
    assert closed_to_motor_traffic(road)
    assert facility(road) is P


def test_a_bus_road_keeps_its_lane_class():
    assert facility({**BUS_ROAD, "cycleway:both": "lane"}) is L


def test_a_timed_closure_buses_still_run_through_is_never_car_free():
    tags = {
        "highway": "tertiary",
        "bicycle": "designated",
        "motor_vehicle:conditional": "no @ (Mo-Su 00:00-24:00)",
        "bus": "designated",
    }
    assert car_free_when(tags) == frozenset()
    del tags["bus"]
    assert car_free_when(tags) == {"weekend", "weekday_rush", "weekday_offpeak", "night"}


# --- An unnamed bike lane beside a named street (v0.7.0 "Go riding fixes" item 4) ----------

# 9th Street NW runs north-south; a metre of longitude here is about 1/86,700 of a degree.
_LON_M = 1 / 86_700.0
NINTH = [(-77.0240, 38.9100), (-77.0240, 38.9140)]


def _east(points, metres):
    return [(lon + metres * _LON_M, lat) for lon, lat in points]


def test_an_unnamed_cycleway_beside_a_named_street_is_its_bike_lane() -> None:
    street = (1, {"highway": "secondary", "name": "9th Street Northwest"}, NINTH)
    lane = (2, {"highway": "cycleway"}, _east(NINTH, 8))
    names = facility_rules.side_street_names([street, lane])
    assert names == {2: "9th Street Northwest bike lane"}


@pytest.mark.parametrize(
    "tags",
    [
        {"highway": "cycleway", "segregated": "yes"},
        {"highway": "cycleway", "separation": "flex_post"},
        {"highway": "path", "bicycle": "designated", "separation:left": "kerb"},
    ],
)
def test_a_separated_or_segregated_one_is_a_protected_bike_lane(tags) -> None:
    street = (1, {"highway": "secondary", "name": "9th Street Northwest"}, NINTH)
    names = facility_rules.side_street_names([street, (2, tags, _east(NINTH, 6))])
    assert names == {2: "9th Street Northwest protected bike lane"}


def test_a_sidewalk_signed_for_bicycles_is_the_sidewalk_beside_the_street() -> None:
    """Kemp Mill Road (OSM way 886775743), a sidewalk tagged `bicycle=designated`. The
    owner, 2026-11-03: "Kemp Mill road doesn't have a bike lane" and "There's a narrow
    sidewalk which I wouldn't call a "path"."""
    street = (1, {"highway": "tertiary", "name": "Kemp Mill Road"}, NINTH)
    tags = {
        "highway": "footway",
        "footway": "sidewalk",
        "bicycle": "designated",
        "foot": "designated",
    }
    names = facility_rules.side_street_names([street, (2, tags, _east(NINTH, 6))])
    assert names == {2: "sidewalk beside Kemp Mill Road"}


@pytest.mark.parametrize(
    "tags",
    [
        {"highway": "cycleway", "foot": "designated", "segregated": "no"},
        {"highway": "path", "bicycle": "designated"},
    ],
)
def test_a_path_shared_with_walkers_is_the_path_beside_the_street_not_a_bike_lane(tags) -> None:
    street = (1, {"highway": "tertiary", "name": "Kemp Mill Road"}, NINTH)
    names = facility_rules.side_street_names([street, (2, tags, _east(NINTH, 6))])
    assert names == {2: "path beside Kemp Mill Road"}


@pytest.mark.parametrize(
    ("tags", "name"),
    [
        # A sidewalk is the sidewalk beside its street even behind a kerb.
        (
            {
                "highway": "footway",
                "footway": "sidewalk",
                "bicycle": "designated",
                "separation": "kerb",
            },
            "sidewalk beside Kemp Mill Road",
        ),
        # Split into a walking half and a riding half: a bike lane of its own.
        (
            {
                "highway": "footway",
                "footway": "sidewalk",
                "bicycle": "designated",
                "segregated": "yes",
            },
            "Kemp Mill Road protected bike lane",
        ),
        # Closed to people on foot: not shared.
        ({"highway": "path", "bicycle": "designated", "foot": "no"}, "Kemp Mill Road bike lane"),
    ],
)
def test_a_kerbed_segregated_or_foot_closed_side_way(tags, name) -> None:
    street = (1, {"highway": "tertiary", "name": "Kemp Mill Road"}, NINTH)
    names = facility_rules.side_street_names([street, (2, tags, _east(NINTH, 6))])
    assert names == {2: name}


@pytest.mark.parametrize(
    ("name", "street"),
    [
        ("path beside Kemp Mill Road", "Kemp Mill Road"),
        ("sidewalk beside Kemp Mill Road", "Kemp Mill Road"),
        ("K Street Northwest protected bike lane", "K Street Northwest"),
        ("K Street Northwest bike lane", "K Street Northwest"),
        ("path", None),
        ("Metropolitan Branch Trail", None),
        (None, None),
    ],
)
def test_sidepath_street_reads_the_street_back(name, street) -> None:
    assert facility_rules.sidepath_street(name) == street


def test_a_named_far_crossing_leaving_or_alley_side_way_is_not_named() -> None:
    street = (1, {"highway": "secondary", "name": "9th Street Northwest"}, NINTH)
    named = (2, {"highway": "cycleway", "name": "Metropolitan Branch Trail"}, _east(NINTH, 8))
    far = (3, {"highway": "cycleway"}, _east(NINTH, 40))
    # Crossing the street east-west: within 20 m only where it crosses, and not parallel.
    across = (4, {"highway": "cycleway"}, [(-77.0245, 38.9120), (-77.0235, 38.9120)])
    # Along it for only a short way, then off to the east.
    leaving = (
        5,
        {"highway": "cycleway"},
        [(-77.0240 + 8 * _LON_M, 38.9100), (-77.0240 + 8 * _LON_M, 38.9104), (-77.0180, 38.9112)],
    )
    # Beside an alley (a service road), which no rider knows by name.
    alley = (6, {"highway": "service", "name": "Blagden Alley"}, _east(NINTH, 200))
    by_alley = (7, {"highway": "cycleway"}, _east(NINTH, 208))
    ways = [street, named, far, across, leaving, alley, by_alley]
    assert facility_rules.side_street_names(ways) == {}


def test_a_sidewalk_a_bicycle_may_not_ride_is_not_a_bike_lane() -> None:
    street = (1, {"highway": "secondary", "name": "9th Street Northwest"}, NINTH)
    sidewalk = (2, {"highway": "footway", "footway": "sidewalk"}, _east(NINTH, 8))
    assert facility_rules.side_street_names([street, sidewalk]) == {}


def test_bicycle_link_service_matches_the_remap() -> None:
    """The map draws exactly the service ways the remap routes as roads (#197)."""
    import re
    from pathlib import Path

    lua = (Path(__file__).resolve().parents[1] / "lua" / "routemaker_remap.lua").read_text()

    def table(name: str) -> set[str]:
        body = re.search(rf"^M\.{name} = \{{(.*?)\}}", lua, re.M | re.S)
        assert body, name
        return set(re.findall(r'\[?"?([\w-]+)"?\]?\s*=\s*true', body.group(1)))

    assert table("BICYCLE_LINK_SERVICES") == set(facility_rules.HIDDEN_SERVICE)
    assert table("BICYCLE_LINK_GRANTS") == set(facility_rules.BICYCLE_LINK_GRANTS)
    assert table("PERMISSIVE_ACCESS") == set(facility_rules.PERMISSIVE_ACCESS)
    assert table("USE_SIDEPATH_CLOSING_ACCESS") == set(facility_rules.KEEPS_PUBLIC_OUT)


def test_a_schools_or_hospitals_own_service_roads_are_found_and_nothing_else():
    """The owner, after a route was sent round a school's bus loop:
    "keep it to service roads in front of a school. Allow with a destination, stop, or
    via.", then "some hospitals too". Those become destination-only (`rm:campus_grounds`);
    public streets, paths and a way signed for bicycles do not."""
    from pipeline import restricted_areas as areas

    assert areas.area_kind({"amenity": "school", "name": "Example Middle School"}) == "campus"
    for amenity in ("hospital", "fire_station", "police", "place_of_worship", "fuel"):
        assert areas.area_kind({"amenity": amenity}) == "campus"
    assert areas.area_kind({"amenity": "university"}) is None
    # A stricter kind the same area also is keeps its rule.
    assert areas.area_kind({"amenity": "fuel", "landuse": "industrial"}) == "works"
    assert areas.area_kind({"amenity": "school", "leisure": "park"}) == "park"
    school = _box(-77.05, 39.05, -77.048, 39.052)
    inside = [(-77.0495, 39.0505), (-77.0485, 39.0505), (-77.0485, 39.0512)]
    ways = [
        (1, {"highway": "service", "service": "drive-through"}, inside),  # the bus loop
        (2, {"highway": "service"}, inside),
        (3, {"highway": "residential", "name": "Middlevale Lane"}, inside),
        (4, {"highway": "footway"}, inside),
        (5, {"highway": "service", "bicycle": "designated"}, inside),
        # A service road outside the grounds.
        (6, {"highway": "service"}, [(-77.06, 39.06), (-77.059, 39.061)]),
        # A numbered public road mapped as service.
        (7, {"highway": "service", "ref": "MD 97"}, inside),
        # Mostly outside: about 70 m of its 1 km inside.
        (8, {"highway": "service"}, [(-77.0485, 39.0505), (-77.0365, 39.0505)]),
    ]
    assert areas.campus_ways(ways, [school]) == {1, 2}
    assert areas.campus_ways(ways, []) == set()
