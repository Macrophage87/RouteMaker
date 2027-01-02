"""One route from a very long trip's stretches (`core.long_trip_join`). The stretches are the cue
bench's made-up trips (fixtures/cues), moved so that each begins where the one before it ends."""

from __future__ import annotations

import copy
import json
import math
from bisect import bisect_right
from pathlib import Path
from xml.etree import ElementTree

import pytest
from test_accounts import addr, send, signed_in

from core import (
    accounts,
    api,
    cue_cards,
    long_trip_join,
    route_posts,
    route_sketch,
    saved_route_alerts,
)
from routemaker import describe, lang
from routemaker.geo import haversine_lonlat as metres_between

ROOT = Path(__file__).resolve().parent.parent
CUES = ROOT / "fixtures" / "cues"
# What Ride reads of a joined route, for frontend/src/lib/longTripJoin.test.ts: `write_joined`.
JOINED = ROOT / "fixtures" / "long-trips" / "joined.json"
KINDS = ("rural-poolesville", "takoma-mbt-jog", "bethesda-to-rock-creek")
CUE_M = 30.0


def stretch(name: str, begin=None, **fields) -> dict:
    """A bench trip as the planner's whole answer, moved to begin at `begin`."""
    route = json.loads((CUES / f"{name}.json").read_text())["route"]
    line = route["geometry"]["coordinates"]
    if begin is not None:
        dx, dy = begin[0] - line[0][0], begin[1] - line[0][1]
        line = [[round(x + dx, 6), round(y + dy, 6)] for x, y in line]
    length = route["distance_m"]
    marks = [*range(0, int(length), 30), int(length)]
    answer, problem = api._clean_answer(
        {
            "variant": "standard",
            "climb_m": 40.0,
            "descent_m": 30.0,
            "stress_m": {"1": length - 300, "2": 0, "3": 200, "4": 100, "5": 0, "unknown": 0},
            "facility_m": {"path": 0, "protected": 0, "lane": 0, "none": length, "unknown": 0},
            "stress_adjustments": [],
            "dials": {
                "stress": 70,
                "hills": 0,
                "when": "weekday_offpeak",
                "carrying": None,
                "assist": False,
                "avoid_gravel": False,
            },
            "hills_seek": None,
            "hills_avoid": None,
            "attribution": ["OpenStreetMap contributors"],
            "intersections": [],
            "calm_search": None,
            "detour": None,
            "description_overview": route["description"],
            "profile": {
                "interval_m": 30,
                "m": marks,
                "elevation_m": [round(20 + 5 * math.sin(m / 400), 1) for m in marks],
                "grade_pct": [round(1.2 * math.cos(m / 400), 1) for m in marks],
                "climbs": [],
            },
            **route,
            "geometry": {"type": "LineString", "coordinates": line},
            **fields,
        }
    )
    assert problem is None, problem
    return answer


def chain(names, **fields) -> list[dict]:
    parts: list[dict] = []
    for name in names:
        begin = parts[-1]["geometry"]["coordinates"][-1] if parts else None
        parts.append(stretch(name, begin, **fields))
    return parts


def end_of(part) -> list[float]:
    return part["geometry"]["coordinates"][-1]


def joined(parts, nights=None) -> dict:
    """The join, which is an answer of the planner's own shape."""
    out = long_trip_join.join(parts, nights or [False] * (len(parts) - 1))
    answer, problem = api._clean_answer(out)
    assert problem is None, problem
    assert set(out) <= set(answer)
    return {**answer, **out}


def along(line) -> list[float]:
    out = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        out.append(out[-1] + metres_between(a, b))
    return out


def place(line, steps, m):
    i = min(max(bisect_right(steps, m), 1), len(line) - 1)
    (ax, ay), (bx, by), span = line[i - 1][:2], line[i][:2], steps[i] - steps[i - 1]
    f = min(max((m - steps[i - 1]) / span, 0.0), 1.0) if span else 0.0
    return ax + f * (bx - ax), ay + f * (by - ay)


def turns(answer) -> list[tuple]:
    """Each turn of the directions, and its place on the line as the cue cards put it."""
    line = answer["geometry"]["coordinates"]
    steps = along(line)
    to_line = cue_cards._to_line(answer, steps)
    return [
        (e["turn"]["movement"], e["turn"]["onto"], place(line, steps, to_line(e["from_m"])))
        for e in answer["description"]
        if e["turn"] is not None
    ]


def rows(answer) -> list[tuple]:
    return [(r["turn"], r["road"], r["then"]) for r in cue_cards.cue_rows(answer)]


def test_the_join_is_the_sum_of_its_stretches():
    parts = chain(KINDS)
    whole = joined(parts)
    for key in ("distance_m", "duration_s", "climb_m", "descent_m"):
        assert whole[key] == pytest.approx(sum(p[key] for p in parts)), key
    for level in ("1", "3", "4"):
        assert whole["stress_m"][level] == pytest.approx(sum(p["stress_m"][level] for p in parts))
    line = whole["geometry"]["coordinates"]
    assert line[0] == parts[0]["geometry"]["coordinates"][0] and line[-1] == end_of(parts[-1])
    assert whole["leg_ends"] == [len(line) - 1]
    assert whole["arrival_side"] == parts[-1]["arrival_side"]
    # What is placed along it runs from its start to its end, with no gap.
    spans = whole["stress_spans"]
    assert spans[0]["from_m"] == 0
    assert spans[-1]["to_m"] == pytest.approx(whole["distance_m"], abs=2)
    assert all(a["to_m"] == b["from_m"] for a, b in zip(spans, spans[1:], strict=False))
    assert whole["profile"]["m"] == sorted(whole["profile"]["m"])
    assert whole["time_marks"] == sorted(whole["time_marks"])
    assert whole["time_marks"][-1] == [1.0, pytest.approx(whole["duration_s"], abs=1)]


def test_the_clock_never_goes_back_at_a_cut():
    """A plan's marks may run past its duration: the next stretch then began earlier."""
    parts = chain(KINDS)
    for part in parts:
        part["time_marks"] = [[share, s * 1.02] for share, s in part["time_marks"]]
    whole = joined(parts)
    seconds = [s for _, s in whole["time_marks"]]
    assert seconds == sorted(seconds)
    assert seconds[-1] == pytest.approx(whole["duration_s"], abs=0.1)


def test_every_turn_is_kept_in_order_and_where_it_was():
    parts = chain(KINDS)
    whole = joined(parts)
    before = [turn for part in parts for turn in turns(part)]
    after = turns(whole)
    assert [t[:2] for t in after] == [t[:2] for t in before]
    for (_, _, was), (_, onto, now) in zip(before, after, strict=True):
        assert metres_between(was, now) < 3, onto
    at = [e["from_m"] for e in whole["description"]]
    assert at == sorted(at)


def test_a_cut_is_not_told_to_the_rider():
    parts = chain(KINDS)
    whole = joined(parts)
    kinds = [e["kind"] for e in whole["description"]]
    assert "via" not in kinds
    # The cue sheet is the stretches' own, without the finish and start at each cut.
    each = [rows(part) for part in parts]
    assert rows(whole) == [*each[0][:-1], *each[1][1:-1], *each[2][1:]]


def test_the_words_say_the_new_miles():
    parts = chain(KINDS)
    for entry in joined(parts)["description"]:
        says = entry["text"]
        if entry["kind"] == "stretch":
            assert says.startswith(describe.range_words(entry["from_m"], entry["to_m"])[:3]), says
        else:
            assert f"At {describe.point_words(entry['from_m'])}:" in says, says


def test_a_climb_says_its_foot_and_its_summit():
    says = (
        "At 1.2 mi (2.0 km): Snider Lane, Category 4 climb, 0.8 miles (1.3 km) at 5.0%, 262 ft "
        "(80 m) gained, to the summit at 2.0 mi (3.3 km)."
    )
    assert long_trip_join._said_again("climb", says, 16093.44, 17702.784) == (
        "At 10.0 mi (16.1 km): Snider Lane, Category 4 climb, 0.8 miles (1.3 km) at 5.0%, 262 ft "
        "(80 m) gained, to the summit at 11.0 mi (17.7 km)."
    )


@pytest.mark.parametrize("language", ["es", "zh", "ar"])
def test_the_words_are_moved_in_the_riders_language(language):
    with lang.speaking(language):
        for begin, end in ((0, 4000), (900, 950)):
            says = f"{describe.range_words(begin, end)}: M"
            again = long_trip_join._said_again("stretch", says, begin + 50_000, end + 50_000)
            assert again == f"{describe.range_words(begin + 50_000, end + 50_000)}: M"


def test_a_street_ridden_across_a_cut_is_one_entry():
    """A route cut in the middle of a street, joined again, is the route."""
    parts = chain(["rural-poolesville", "rural-poolesville"])
    last = next(e for e in reversed(parts[0]["description"]) if e["kind"] == "stretch")
    first = parts[1]["description"][0]
    for key in ("street", "tier", "facility"):
        first[key] = last[key]
    first["text"] = first["text"].partition(": ")[0] + ": The service road, fairly low stress"
    first["text"] += " (LTS 2)."
    for part in parts:
        part["description_overview"] = copy.deepcopy(part["description"])
    whole = joined(parts)
    for key in ("description", "description_overview"):
        assert len(whole[key]) == 2 * len(parts[0][key]) - 1
        across = whole[key][len(parts[0][key]) - 1]
        assert across["from_m"] < parts[0]["distance_m"] < across["to_m"]
        assert across["turn"]["movement"] == "left"
        assert describe.range_words(across["from_m"], across["to_m"]) in across["text"]


def test_a_night_stop_is_a_stop():
    parts = chain(KINDS)
    whole = joined(parts, [True, False])
    line = whole["geometry"]["coordinates"]
    stops = [e for e in whole["description"] if e["kind"] == "via"]
    assert [(s["via"], s["text"]) for s in stops] == [(1, "Stop 1 at 5.3 mi (8.6 km).")]
    assert [line[i] for i in whole["leg_ends"]] == [end_of(parts[0]), end_of(parts[2])]
    assert whole["leg_arrival_sides"] == [parts[0]["arrival_side"], parts[2]["arrival_side"]]
    assert "stop" in [r["arrow"]["kind"] for r in cue_cards.cue_rows(whole)]


def zones(**fields) -> dict:
    zone = {
        "id": "z1",
        "kind": "closed",
        "penalty_s": 0.0,
        "road": "Oak Street",
        "description": None,
        "reason": "construction",
        "from_m": 0,
        "to_m": 0,
        "start": None,
        "end": None,
        "source": "reviewer",
        "warning": True,
        "text": "Oak Street is closed.",
        "bypassed": False,
        "may_still_apply": False,
    }
    return {
        "on_route": [{**zone, **row} for row in fields.pop("on_route", [])],
        "routed_round": 1,
        "status": {"reviewer": "current"},
        "stale": [],
        "unchecked": None,
        "sources": [],
        "disclaimer": "Check before you go.",
        "ride_at": None,
        "closures": [],
        "notices": [],
        **fields,
    }


def test_no_warning_is_lost_and_none_is_said_twice():
    """A closure across a cut is one, a later one is its own; a stretch whose junctions could not
    be read does not hide the others'."""
    parts = chain(["downtown-grid"] * 3)
    length = parts[0]["distance_m"]
    parts[0]["work_zones"] = zones(on_route=[{"from_m": length - 100, "to_m": length}])
    parts[1]["work_zones"] = zones(
        on_route=[{"from_m": 0, "to_m": 50}, {"id": "z2", "from_m": 500, "to_m": 600}],
        status={"reviewer": "stale"},
    )
    parts[2]["work_zones"] = zones(on_route=[{"from_m": 700, "to_m": 800}])
    parts[1]["intersections"] = None
    junction = {
        "m": 200,
        "lon": 0.0,
        "lat": 0.0,
        "severity": "red",
        "reason": "x",
        "crossed_tier": 4,
        "movement": "straight",
        "control": "none",
        "kind": "crossing",
        "cost_ft": 100,
    }
    parts[2]["intersections"] = [junction]
    for part in parts:
        part["description"].insert(
            0, {**describe._entry("workzone", 0, 0, "Check before you go."), "turn": None}
        )
        part["avoid_notice"] = "This route goes through an Avoid-rated junction."
    whole = joined(parts)
    assert [(z["id"], z["from_m"], z["to_m"]) for z in whole["work_zones"]["on_route"]] == [
        ("z1", round(length - 100), round(length + 50)),
        ("z2", round(length + 500), round(length + 600)),
        ("z1", round(2 * length + 700), round(2 * length + 800)),
    ]
    assert whole["work_zones"]["status"] == {"reviewer": "stale"}
    assert [j["m"] for j in whole["intersections"]] == [round(2 * length + 200)]
    assert [e["kind"] for e in whole["description"]].count("workzone") == 1
    assert whole["avoid_notice"] == "This route goes through an Avoid-rated junction."


def test_a_stretch_with_no_directions_says_so():
    parts = chain(KINDS)
    parts[1]["description"] = None
    whole = joined(parts)
    assert sum("no street details" in e["text"] for e in whole["description"]) == 1


@pytest.fixture(scope="module")
def farthest():
    """Made-up stretches of about 30 miles, 1,500 miles in all, and the route they make."""
    names = ["rural-poolesville"] * 4 + ["trolley-trail-north", "mount-vernon-paths"]
    parts, total = [], 0.0
    begin = None
    while total < 1500 * 1609.344:
        pieces = []
        for name in names:
            part = stretch(name, begin)
            pieces.append(part)
            begin = end_of(part)
        # Kept near where it began, so that a degree stays the same length.
        begin = [-77.0, 39.0]
        one = joined(pieces)
        parts.append(one)
        total += one["distance_m"]
    for before, after in zip(parts, parts[1:], strict=False):
        dx = end_of(before)[0] - after["geometry"]["coordinates"][0][0]
        dy = end_of(before)[1] - after["geometry"]["coordinates"][0][1]
        after["geometry"]["coordinates"] = [
            [round(x + dx, 6), round(y + dy, 6)] for x, y in after["geometry"]["coordinates"]
        ]
    return parts, joined(parts)


def test_fifteen_hundred_miles_can_be_saved_with_its_cues_in_place(farthest):
    parts, whole = farthest
    assert whole["distance_m"] >= 1500 * 1609.344
    assert long_trip_join.fits(whole)
    before = [turn for part in parts for turn in turns(part)]
    after = turns(whole)
    assert [t[:2] for t in after] == [t[:2] for t in before]
    off = [metres_between(a[2], b[2]) for a, b in zip(before, after, strict=True)]
    assert max(off) < CUE_M
    spans = sum(len(p["stress_spans"]) for p in parts)
    assert len(whole["stress_spans"]) >= spans - len(parts)


@pytest.mark.django_db
def test_it_is_saved_read_back_and_exported_as_any_route(farthest):
    _, whole = farthest
    line = whole["geometry"]["coordinates"]
    client, _user, csrf = signed_in()
    body = {
        "name": "A very long way",
        "source": "plan",
        "fixed": True,
        "line": line,
        "distance_m": whole["distance_m"],
        "inputs": {"points": [line[0], line[-1]], "preset": whole["preset"]},
        "answer": whole,
    }
    assert len(json.dumps(body, separators=(",", ":"))) < accounts.ROUTE_MAX_BYTES
    saved = send(client, "post", "/api/me/routes", body, csrf)
    assert saved.status_code in (200, 201), saved.content[:300]
    kept = client.get(f"/api/me/routes/{saved.json()['id']}", **addr()).json()
    assert kept["fixed"] is True and kept["line"] == line
    assert kept["answer"] == api._clean_answer(whole)[0]
    gpx = ElementTree.fromstring(route_posts.line_gpx("A very long way", line))
    assert len(list(gpx.iter("{http://www.topografix.com/GPX/1/1}trkpt"))) == len(line)
    figures = route_sketch.figures(line, whole)
    assert figures["sketch"] and figures["climb_m"]
    assert saved_route_alerts.alerts_for(line) == []


def for_ride() -> dict:
    """Two cuts, one of them a night stop, cut to what Ride reads."""
    whole = joined(chain(["downtown-grid", "takoma-mbt-jog", "kenyon-warder"]), [False, True])
    kept = json.loads((CUES / "downtown-grid.json").read_text())["route"]
    return {key: whole[key] for key in kept}


def test_rides_fixture_is_what_the_join_gives():
    assert json.loads(JOINED.read_text()) == for_ride()


def write_joined() -> None:
    JOINED.write_text(json.dumps(for_ride(), separators=(",", ":")) + "\n")
