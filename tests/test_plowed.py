"""DC streets the city's plows have finished count as clear on a plan for ice
(`routemaker.plowed`, `core.plowed_streets`).

The owner, 2026-12-09, said "yes" to: streets DC's plow tracker shows plowed count as clear in
the ice pricing; trails and protected lanes stay with the riders' reports.
"""

from __future__ import annotations

import json
import threading
import urllib.parse
from types import SimpleNamespace

import pytest

from core import plowed_streets, route_cache, routing
from core.dedodge import encode_polyline6
from routemaker import ice_spots
from routemaker import plowed as rules

HOUR_MS = 3_600_000
NOW_S = 1_800_000_000.0
NOW_MS = NOW_S * 1000
# A street in DC running north, about 600 m (lon, lat).
STREET = ((-77.03, 38.90), (-77.03, 38.9054))
# A path 30 m east of it.
PATH = ((-77.02965, 38.90), (-77.02965, 38.9054))


def _storm(**row):
    return {"STORM_TYPE": "SNOW STORM", "EVENT_START": NOW_MS - 10 * HOUR_MS, "STATUS": "O", **row}


def _plowed(lines=(), clear=(), snowy=(), areas=()):
    return rules.Plowed(
        lines=rules.Lines.of(lines),
        areas=rules.Areas.of(areas),
        clear_blocks=rules.Lines.of(clear),
        snowy_blocks=rules.Lines.of(snowy),
        stamp="x",
    )


# --- when a storm's plowing counts


def test_an_open_storm_counts_and_a_drill_does_not():
    assert rules.storm_live([_storm()], NOW_MS)
    assert not rules.storm_live([_storm(STORM_TYPE="DRILL / DRY RUN")], NOW_MS)
    assert not rules.storm_live([], NOW_MS)


def test_training_and_salt_only_rows_are_not_storms():
    # DPW's rows are work orders (the review of 2026-12-09, from the live table).
    for kind in ("TRAINING", "TRAINING CLASS", "SNOWPLOW TRAINING", "AVALANCHE", "TRAINING-COST"):
        assert not rules.storm_live([_storm(STORM_TYPE=kind)], NOW_MS)
    for work in ("Prowl", "Expanded Prowl", "Brine", "Partial-Spreading", "Full Spreading"):
        assert not rules.storm_live([_storm(MOBILIZATION_TYPE=work)], NOW_MS)
    for work in ("Full Plow & Spreading", "Level 3 - Full", "--", None):
        assert rules.storm_live([_storm(MOBILIZATION_TYPE=work)], NOW_MS)
    assert rules.storm_live([_storm(STORM_TYPE="ICE STORM")], NOW_MS)
    assert rules.storm_live([_storm(STORM_TYPE="RAIN SLEET")], NOW_MS)
    assert rules.storm_live([_storm(STORM_TYPE="BLIZZARD")], NOW_MS)
    assert not rules.storm_live([_storm(STORM_TYPE="STORM TRAINING")], NOW_MS)


def test_a_storm_counts_two_days_after_it_ends_and_not_after():
    ended = NOW_MS - 47 * HOUR_MS
    assert rules.storm_live([_storm(STATUS="C", EVENT_END=ended)], NOW_MS)
    gone = NOW_MS - 49 * HOUR_MS
    assert not rules.storm_live([_storm(STATUS="C", EVENT_END=gone)], NOW_MS)
    # Left open by mistake long after its end: still over.
    assert not rules.storm_live([_storm(STATUS="O", EVENT_END=gone)], NOW_MS)


def test_a_storm_nobody_closed_stops_counting():
    old = NOW_MS - (rules.MAX_OPEN_DAYS + 1) * 24 * HOUR_MS
    assert not rules.storm_live([_storm(EVENT_START=old)], NOW_MS)
    # An end still ahead: the work goes on.
    assert rules.storm_live([_storm(STATUS="C", EVENT_END=NOW_MS + HOUR_MS)], NOW_MS)


def test_a_storm_not_started_does_not_count():
    assert not rules.storm_live([_storm(EVENT_START=NOW_MS + HOUR_MS)], NOW_MS)


def test_a_route_counts_once_nearly_done():
    rows = [
        {"ROUTENAME": "HP-1", "COMPLETIONPERCENTAGE": 96.0},
        {"ROUTENAME": "HP-2", "COMPLETIONPERCENTAGE": 80.0},
        {"ROUTENAME": "LP-201", "COMPLETIONPERCENTAGE": 100.0},
        {"ROUTENAME": "HP-3", "COMPLETIONPERCENTAGE": None},
    ]
    assert rules.done_routes(rows) == {"HP-1", "LP-201"}
    rows.append({"ROUTENAME": "HP-4", "COMPLETIONPERCENTAGE": 0})
    rows.append({"ROUTENAME": "HP-5", "COMPLETIONPERCENTAGE": rules.DONE_PCT})
    assert rules.routes_left(rows) == ({"HP-2"}, {"HP-4"})


@pytest.mark.parametrize(
    "snow, ice, seen",
    [
        ("1 - SNOW-Clear (Wet or Dry)", None, True),
        ("Green_Snow", "Green_Ice", True),
        ("Red_Snow", None, False),
        ("2 - SNOW-Snow and/or Slush Covered with Wheel Tracks Exposed", None, False),
        ("Green_Snow", "Red_Ice", False),
        (None, "2 - ICE-Yellow/Icy and Passable", False),
        (None, None, None),
    ],
)
def test_an_inspectors_block_reading(snow, ice, seen):
    assert rules.block_clear(snow, ice) is seen


# --- which spots are clear


def test_a_street_on_a_finished_route_is_plowed_and_a_path_beside_it_is_not():
    plowed = _plowed(lines=[STREET])
    assert plowed.at(-77.03, 38.902, rules.LINE_M)
    assert not plowed.at(*PATH[0], rules.LINE_M)


def test_an_inspector_seeing_snow_wins_over_the_route():
    plowed = _plowed(lines=[STREET], snowy=[STREET])
    assert not plowed.at(-77.03, 38.902, rules.LINE_M)


def test_a_block_seen_clear_is_plowed_off_any_route():
    assert _plowed(clear=[STREET]).at(-77.03, 38.902, rules.LINE_M)


def test_a_finished_light_plow_area_holds_its_streets():
    area = [((-77.04, 38.89), (-77.02, 38.89), (-77.02, 38.91), (-77.04, 38.91), (-77.04, 38.89))]
    plowed = _plowed(areas=[area])
    assert plowed.at(-77.03, 38.90, rules.LINE_M)
    assert not plowed.at(-77.01, 38.90, rules.LINE_M)
    # Areas are not read where the way's kind is not known.
    assert not plowed.at(-77.03, 38.90, rules.LINE_M, with_areas=False)


def test_nothing_outside_dc_is_plowed():
    far = ((-76.60, 39.29), (-76.60, 39.295))
    assert not _plowed(lines=[far]).at(-76.60, 39.292, rules.LINE_M)


def _pieces(use, line, n=6, cycle_lane="none"):
    """n pieces of `use` along a line, about 100 m each."""
    (x0, y0), (x1, y1) = line
    return [
        SimpleNamespace(
            metres=100.0,
            road=SimpleNamespace(cycle_lane=cycle_lane),
            use=use,
            bridge=False,
            lon=x0 + (x1 - x0) * i / n,
            lat=y0 + (y1 - y0) * i / n,
        )
        for i in range(n)
    ]


def test_a_descent_on_a_plowed_street_is_clear_and_on_a_trail_is_not():
    plowed = _plowed(lines=[STREET])
    assert rules.on_pieces(_pieces("road", STREET), plowed)(100.0, 300.0)
    # A protected lane or trail on the same line is never plowed by these crews.
    assert not rules.on_pieces(_pieces("cycleway", STREET), plowed)(100.0, 300.0)
    assert rules.on_pieces(_pieces("road", STREET), None) is None
    # A cycle track mapped on the road way itself is a protected lane: not plowed either.
    assert not rules.on_pieces(_pieces("road", STREET, cycle_lane="separated"), plowed)(100, 300)


def test_the_unplowed_price_is_held_until_a_storm_has_tested_the_feed():
    # The owner, 2026-12-09: "Hold the price, keep the map layer".
    assert rules.UNPLOWED_PRICED is False
    assert rules.unplowed_m(_pieces("road", PATH), _plowed(lines=[STREET])) == 0.0
    # The clearing of a plowed street's descents and bridges is not part of the hold.
    assert rules.on_pieces(_pieces("road", STREET), _plowed(lines=[STREET]))(100.0, 300.0)


def test_in_a_storm_ways_not_plowed_cost_and_plowed_streets_do_not(monkeypatch):
    # The rule as it comes back on.
    monkeypatch.setattr(rules, "UNPLOWED_PRICED", True)
    plowed = _plowed(lines=[STREET])
    assert rules.unplowed_m(_pieces("road", STREET), plowed) == 0.0
    assert rules.unplowed_m(_pieces("cycleway", STREET), plowed) == 600.0
    assert rules.unplowed_m(_pieces("road", PATH), plowed) == 600.0
    # Between storms, and outside DC, nothing.
    assert rules.unplowed_m(_pieces("road", PATH), None) == 0.0
    far = ((-76.60, 39.29), (-76.60, 39.295))
    assert rules.unplowed_m(_pieces("road", far), plowed) == 0.0


def test_dc_is_its_outline_not_the_box_around_it():
    assert rules.in_dc(-77.0365, 38.8977)  # downtown
    # Inside the box, outside the District: Rosslyn, Bethesda, Silver Spring, Old Town.
    outside = ((-77.0723, 38.8960), (-77.0947, 38.9847), (-77.0261, 38.9959), (-77.0430, 38.8048))
    for lon, lat in outside:
        assert not rules.in_dc(lon, lat)
    assert not rules.in_dc(-76.60, 39.29)


def test_a_stretch_half_on_an_unplowed_street_is_not_clear():
    plowed = _plowed(lines=[STREET[:1] + ((-77.03, 38.9027),)])
    cleared = rules.on_pieces(_pieces("road", STREET), plowed)
    assert cleared(0.0, 200.0)
    assert not cleared(200.0, 500.0)


def test_a_trip_line_reads_only_close_to_the_street():
    plowed = _plowed(lines=[STREET])
    assert rules.on_line([(list(STREET), 600.0)], plowed)(50.0, 400.0)
    assert not rules.on_line([(list(PATH), 600.0)], plowed)(50.0, 400.0)


def test_a_trip_line_is_measured_as_the_profile_is():
    # The street is only the first half of a leg the router says is 1,200 m long: a stretch
    # at 700-1,100 m of the profile is past the street, though the drawn line is shorter.
    plowed = _plowed(lines=[STREET])
    leg = (list(STREET) + [(-77.03, 38.9108)], 1200.0)
    cleared = rules.on_line([leg], plowed)
    assert cleared(50.0, 500.0)
    assert not cleared(700.0, 1100.0)


def test_ice_spots_leave_out_what_is_cleared():
    profile = [
        (i * 30.0, 100.0 - (3.0 if 5 <= i <= 12 else 0) * max(0, min(i, 12) - 4)) for i in range(20)
    ]
    assert ice_spots.descents(profile)
    assert ice_spots.descents(profile, lambda a, b: True) == []
    assert ice_spots.descent_s(profile, lambda a, b: True) == 0.0
    pieces = [
        SimpleNamespace(metres=m, bridge=b) for m, b in ((100, False), (60, True), (100, False))
    ]
    # A bridge keeps its price on a plowed street: plowed is not de-iced (review, 2026-12-09).
    assert ice_spots.bridges(pieces)
    assert ice_spots.bridge_s(pieces) == 60 * ice_spots.BRIDGE_S_PER_M


def test_the_route_choice_drops_a_plowed_descent():
    shape = encode_polyline6(list(STREET))
    heights = [100.0 - 2.0 * max(0, i - 3) for i in range(20)]
    trip = {"legs": [{"elevation": heights, "summary": {"length": 0.6}, "shape": shape}]}
    base = dict(mass_kg=90.0, flat_ms=5.0, hills=0, use_hills=0.5, ice=1.0)
    priced = routing.rider_hill_s(trip, routing.HillPrice(**base), 1.0)
    plowed = routing.rider_hill_s(
        trip, routing.HillPrice(**base, plowed=_plowed(lines=[STREET])), 1.0
    )
    unplowed = routing.rider_hill_s(trip, routing.HillPrice(**{**base, "ice": 0.0}), 1.0)
    assert priced > unplowed
    assert plowed == pytest.approx(unplowed)


# --- reading DC's feeds


def _server(events, done, blocks=()):
    """A fake map server: answers by layer URL, as the real one would."""
    asked = []

    def fetch(url: str, timeout: float) -> bytes:
        asked.append(url)
        base, _, query = url.partition("?")
        q = urllib.parse.parse_qs(query)
        assert q["outFields"][0] in {
            "STORM_TYPE,MOBILIZATION_TYPE,EVENT_START,EVENT_END,STATUS",
            "ROUTENAME,COMPLETIONPERCENTAGE",
            "ROUTEID",
            "SNOWAREA",
            "SNOW_CONDITION,ICE_CONDITION",
        }, "only the fields named; never crews' names or trucks"
        if base == plowed_streets.EVENTS_URL:
            rows = [{"attributes": e} for e in events]
        elif base == plowed_streets.DONE_URL:
            rows = [{"attributes": {"ROUTENAME": n, "COMPLETIONPERCENTAGE": p}} for n, p in done]
        elif base == plowed_streets.HEAVY_URL:
            rows = [{"attributes": {"ROUTEID": "HP-1"}, "geometry": {"paths": [list(STREET)]}}]
        elif base in (plowed_streets.NHS_URL, plowed_streets.LIGHT_URL):
            rows = []
        elif base == plowed_streets.BLOCKS_URL:
            rows = [
                {
                    "attributes": {"SNOW_CONDITION": s, "ICE_CONDITION": None},
                    "geometry": {"paths": [list(line)]},
                }
                for s, line in blocks
            ]
        else:
            raise AssertionError(base)
        return json.dumps({"features": rows}).encode()

    return fetch, asked


def test_between_storms_only_the_events_are_asked():
    fetch, asked = _server([_storm(STORM_TYPE="DRILL")], [("HP-1", 100.0)])
    feed = plowed_streets.Feed(fetch, clock=lambda: NOW_S)
    assert feed.current(wait=True) is None
    assert [u.split("?")[0] for u in asked] == [plowed_streets.EVENTS_URL]


def test_in_a_storm_a_finished_route_reads_plowed():
    fetch, _ = _server([_storm()], [("HP-1", 99.0)])
    found = plowed_streets.Feed(fetch, clock=lambda: NOW_S).current(wait=True)
    assert found is not None and found.stamp
    assert found.unplowed_lines == ()
    assert found.at(-77.03, 38.902, rules.LINE_M)


def test_a_route_not_done_reads_nothing_and_a_new_block_changes_the_stamp():
    fetch, _ = _server([_storm()], [("HP-1", 40.0)])
    found = plowed_streets.Feed(fetch, clock=lambda: NOW_S).current(wait=True)
    assert found is not None and not found.at(-77.03, 38.902, rules.LINE_M)
    assert found.partial_lines == (STREET,) and not found.plowed_lines and not found.unplowed_lines
    fetch2, _ = _server([_storm()], [("HP-1", 40.0)], blocks=[("Green_Snow", STREET)])
    seen = plowed_streets.Feed(fetch2, clock=lambda: NOW_S).current(wait=True)
    assert seen.at(-77.03, 38.902, rules.LINE_M)
    assert seen.stamp != found.stamp


def test_a_server_that_pages_forever_is_given_up():
    def same_page(url, timeout):
        return json.dumps(
            {"features": [{"attributes": {}}], "exceededTransferLimit": True}
        ).encode()

    assert plowed_streets.Feed(same_page, clock=lambda: NOW_S).current(wait=True) is None


def test_a_failed_read_keeps_the_last_good_answer_an_hour():
    clock = [NOW_S]
    fetch, _ = _server([_storm()], [("HP-1", 99.0)])
    up = [True]

    def flaky(url, timeout):
        if not up[0]:
            raise OSError("down")
        return fetch(url, timeout)

    feed = plowed_streets.Feed(flaky, clock=lambda: clock[0])
    assert feed.current(wait=True) is not None
    up[0] = False
    clock[0] += plowed_streets.REFRESH_S
    assert feed.current(wait=True) is not None
    clock[0] += plowed_streets.KEEP_GOOD_S
    assert feed.current(wait=True) is None


def test_the_first_plan_after_a_gap_does_not_get_an_old_storms_streets(monkeypatch):
    clock = [NOW_S]
    fetch, _ = _server([_storm()], [("HP-1", 99.0)])
    feed = plowed_streets.Feed(fetch, clock=lambda: clock[0])
    assert feed.current(wait=True) is not None
    monkeypatch.setattr(threading.Thread, "start", lambda self: None)  # the read is on its way
    clock[0] += plowed_streets.REFRESH_S
    assert feed.current() is not None
    clock[0] += 5 * 86_400
    assert feed.current() is None


def test_the_blocks_failing_still_leaves_the_routes():
    fetch, _ = _server([_storm()], [("HP-1", 99.0)])

    def no_blocks(url, timeout):
        if url.startswith(plowed_streets.BLOCKS_URL):
            return b'{"error": {"code": 400}}'
        return fetch(url, timeout)

    found = plowed_streets.Feed(no_blocks, clock=lambda: NOW_S).current(wait=True)
    assert found is not None and found.at(-77.03, 38.902, rules.LINE_M)


def test_a_server_that_fails_prices_as_before():
    def broken(url, timeout):
        raise OSError("down")

    assert plowed_streets.Feed(broken, clock=lambda: NOW_S).current(wait=True) is None


def test_the_feed_is_read_again_only_after_its_refresh():
    clock = [NOW_S]
    fetch, asked = _server([], [])
    feed = plowed_streets.Feed(fetch, clock=lambda: clock[0])
    feed.current(wait=True)
    feed.current(wait=True)
    assert len(asked) == 1
    clock[0] += plowed_streets.REFRESH_S
    feed.current(wait=True)
    assert len(asked) == 2


def test_the_route_cache_key_reads_the_plows_only_on_a_plan_for_ice(monkeypatch):
    monkeypatch.setattr(plowed_streets, "current", lambda: _plowed(lines=[STREET]))
    assert route_cache.plowed_stamp(True) == "x"
    assert route_cache.plowed_stamp(False) == ""


# --- the map (the owner, 2026-12-09: "Show plow status on the map during a snowstorm")


def _shown_plowed():
    area = ((-77.04, 38.89), (-77.02, 38.89), (-77.02, 38.91), (-77.04, 38.89))
    far = ((-76.95, 38.95), (-76.95, 38.951))
    return rules.Plowed(
        lines=rules.Lines.of([STREET]),
        plowed_lines=(STREET, far),
        plowed_areas=((area,),),
        snowy_lines=(PATH,),
        stamp="x",
    )


def test_the_map_gets_whats_in_its_box_only():
    got = rules.shown(_shown_plowed(), -77.035, 38.895, -77.025, 38.91)
    assert got["storm"] is True
    assert got["plowed"] == [[[-77.03, 38.9], [-77.03, 38.9054]]]
    # Points that fall together at the places given are sent once.
    twice = rules.Plowed(plowed_lines=(((-77.03, 38.9), (-77.030001, 38.9), (-77.03, 38.91)),))
    assert rules.shown(twice, -77.035, 38.895, -77.025, 38.91)["plowed"] == [
        [[-77.03, 38.9], [-77.03, 38.91]]
    ]
    assert len(got["areas"]) == 1 and len(got["unplowed"]) == 1


def test_between_storms_the_map_gets_nothing():
    assert rules.shown(None, -77.1, 38.8, -76.9, 39.0) == {
        "storm": False,
        "plowed": [],
        "areas": [],
        "partial": [],
        "partial_areas": [],
        "unplowed": [],
        "unplowed_areas": [],
    }


def test_a_line_crossing_the_box_without_a_point_inside_it_is_shown():
    across = ((-77.05, 38.90), (-77.01, 38.90))
    plowed = rules.Plowed(plowed_lines=(across,))
    assert rules.shown(plowed, -77.032, 38.899, -77.028, 38.901)["plowed"]


@pytest.mark.django_db
def test_the_map_endpoint_answers_in_a_storm_and_between(client, monkeypatch):
    headers = {"HTTP_SEC_FETCH_SITE": "same-origin"}
    box = {"west": -77.035, "south": 38.895, "east": -77.025, "north": 38.91}
    between = client.get("/api/plowed-streets", box, **headers).json()
    assert between["storm"] is False
    monkeypatch.setattr(plowed_streets, "current", _shown_plowed)
    got = client.get("/api/plowed-streets", box, **headers)
    assert got["Cache-Control"] == "no-store"
    assert got.json()["storm"] is True and got.json()["plowed"]


def test_a_wide_box_is_narrowed_and_the_answer_says_which_box():
    got = rules.shown(_shown_plowed(), -78.0, 38.0, -76.0, 40.0)
    assert got["box"] == [-77.15, 38.85, -76.85, 39.15]


@pytest.mark.django_db
def test_a_box_away_from_dc_does_not_read_dcs_feeds(client, monkeypatch):
    def never():
        raise AssertionError("DC's feeds read for a box away from DC")

    monkeypatch.setattr(plowed_streets, "current", never)
    box = {"west": -76.7, "south": 39.2, "east": -76.5, "north": 39.4}
    got = client.get("/api/plowed-streets", box, HTTP_SEC_FETCH_SITE="same-origin").json()
    assert got["storm"] is False


def test_the_map_gets_the_tracked_streets_still_to_plow_partly_and_not_started():
    area = ((-77.04, 38.89), (-77.02, 38.89), (-77.02, 38.91), (-77.04, 38.89))
    plowed = rules.Plowed(partial_lines=(STREET,), unplowed_areas=((area,),), snowy_lines=(PATH,))
    got = rules.shown(plowed, -77.035, 38.895, -77.025, 38.91)
    assert got["partial"] == [[[-77.03, 38.9], [-77.03, 38.9054]]]
    assert len(got["unplowed_areas"]) == 1 and len(got["unplowed"]) == 1 and got["plowed"] == []
