"""Trail closures from the park agencies (v0.26.0, `routemaker.park_alerts`): NOVA Parks (the
W&OD), NPS's C&O Canal conditions page (by milepost) and Anne Arundel County's closings list.
Backlog 2026-11-12, item 8. Read by hand into a file, routed round, gone after their last day;
`scripts/park_alerts.py watch` lists what is not yet read. Pages are made up in each site's shape
as read live on 2026-11-12."""

from __future__ import annotations

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from routemaker import park_alerts as pa
from routemaker import workzones as wz
from routemaker.ddot_advisories import parse
from routemaker.ridetime import ZONE

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import park_alerts as script  # noqa: E402

# The map's box (settings.COVERAGE_BBOX), the C&O's last miles included.
WEST, SOUTH, EAST, NORTH = -78.05, 38.2, -76.02, 39.72

NOVA_HOME = """
<nav><a href="/parks">Parks</a></nav>
<div class="copy"><a href="/alert/wod-november-17-24-trail-detours-falls-church" class="t-c-black">
<span>Parks</span> - W&amp;OD -November 17-24. Trail Detours in Falls Church</a></div>
<div class="copy"><a href="/alert/wod-through-spring-2028-sterling-blvd">Sterling</a></div>
<div class="copy"><a href="/alert/wod-november-17-24-trail-detours-falls-church">again</a></div>
"""

NOVA_ALERT = """
<main id="main-content"><article id="node-1" class="node node--type-notification">
<h1 class="page-title">Park Alerts</h1>
<h2 class="page-title">
  W&amp;OD -November 17-24. Trail Detours in Falls Church at Grove Ave, N. West St, Park Ave.
</h2>
<div class="clearfix text-formatted field field--name-body field--type-text-with-summary">
<p><span>Crosswalk work where N. West Street crosses the W&amp;OD Trail begins November 17,
2026 and lasts about 1 week. Expect detour signage.</span></p></div>
</article></main>
<h2>Park Alerts</h2><a href="/alert/other">Parks - Something else</a>
"""

CHOH_PAGE = """
<h2>Towpath and Park Conditions</h2><p>C&amp;O Canal NHP stretches 184.5 miles.</p>
<h3>Milepost 0&ndash;25</h3><ul>
<li><h4>Georgetown Area (MP 0.4)</h4><ul>
<li><span style="color:#27ae60;">Open</span>, <a href="/x">Georgetown Visitor Center</a></li>
<li><span style="color:#c0392b;">Closed for the Season</span>, Georgetown Canal Boat</li>
</ul></li>
<li><h4>Little Falls (MP 4.7)</h4><ul>
<li><span style="color:#f39c12;">Work Alert</span>, DC Water repairs near Little Falls.
<ul><li><a href="https://parkplanning.nps.gov/x">Repair the interceptor</a></li></ul></li>
</ul></li>
<li><h4>Taylors Landing (MP 80.9)</h4><ul>
<li><span style="color:#c0392b;"> </span><span style="color:#27ae60;">Open</span><span>, </span>Boat
ramp</li></ul></li>
<li><h4>McMahons Mill Area (MP 88.1)</h4><ul>
<li><span style="color:#e67e22;">High Water Detour</span> - During high water the towpath between
milepost 84.4 and milepost 89.1 may be covered in water.</li></ul></li>
<li><h4>Dam No. 5 (MP 106.8)</h4><ul>
<li><span style="color:#e67e22;">Towpath Detour</span><span>, </span>Miles 106 - 106.8, Detour
from the towpath across the canal to Dam No. 5 Road.</li>
<li><span style="color:#c0392b;">Closed</span>, Parking lot.</li>
</ul></li></ul>
<h2>Weather</h2><p>Forecasts.</p>
"""

AA_PAGE = """
<article><div class="alerts-list-paragraph">
<div class="zn-alert-list-entry zn-warning"><div class="container"><div class="zn-stage">
<div class="zn-badge"><div class="h5"><span class="badge text-uppercase warning">
 Closed <span></div></div>
<h3 class="zn-title"><p>B&amp;A Trail Closure</p></h3>
<div class="zn-body"><p>The B&amp;A Trail will be closed from the 100 Bridge to Jumpers Hole
Road from November 18 to November 20.</p></div></div></div></div>
<div class="zn-alert-list-entry zn-warning"><div class="container"><div class="zn-stage">
<div class="zn-badge"><div class="h5"><span class="badge text-uppercase warning">Closed<span>
</div></div><h3 class="zn-title"><p>Sawmill Skate Park Closure</p></h3>
<div class="zn-body"><p>The skate park is closed for enhancements.</p></div></div></div></div>
</div></article>
"""

# A made-up closure of the C&O towpath from mile 30 to mile 31 (White's Ferry way).
TOWPATH = pa.trail_lines("choh", 30, 31)
CLOSURE = {
    "id": "choh-mp30-31",
    "project": "NPS, C&O Canal",
    "page": pa.CHOH.page,
    "posted": "2026-11-12",
    "road": "C&O Canal towpath, mile 30 to 31",
    "on_foot": True,
    "reason": "Towpath closed for repairs.",
    "first_day": "2026-11-16",
    "last_day": "2026-11-20",
    "lines": TOWPATH,
}


def local(*args) -> datetime:
    return datetime(*args, tzinfo=ZONE).astimezone(UTC)


def real(now: datetime) -> list[wz.Zone]:
    closures, _ = parse({"updated": "2026-11-12", "closures": [CLOSURE]})
    return pa.real_zones(now, closures)


class TestTheFile:
    def test_every_closure_is_whole_and_inside_the_map(self) -> None:
        data = json.loads(pa.GEODATA.read_text())
        closures, updated = parse(data)
        date.fromisoformat(updated)
        assert isinstance(data["seen"], dict) and set(data["seen"]) <= set(pa.AGENCIES)
        assert len({c.closure_id for c in closures}) == len(closures)
        for c in closures:
            assert c.first_day <= c.last_day, c.closure_id
            assert c.project in {a.name for a in pa.AGENCIES.values()}, c.closure_id
            assert c.page.startswith("https://") and c.road and c.reason and c.lines
            for line in c.lines:
                for lon, lat in line:
                    assert WEST < lon < EAST and SOUTH < lat < NORTH, c.closure_id


class TestNovaParks:
    def test_each_alert_the_home_page_links_once(self) -> None:
        assert pa.nova_links(NOVA_HOME) == [
            "https://www.novaparks.com/alert/wod-november-17-24-trail-detours-falls-church",
            "https://www.novaparks.com/alert/wod-through-spring-2028-sterling-blvd",
        ]

    def test_an_alert_is_its_title_and_its_body_not_the_page_heading(self) -> None:
        item = pa.nova_item("https://www.novaparks.com/alert/x", NOVA_ALERT)
        assert item.place.startswith("W&OD -November 17-24. Trail Detours in Falls Church")
        assert item.text.startswith("Crosswalk work where N. West Street crosses the W&OD Trail")
        assert "Something else" not in item.text
        assert item.trail and item.link == "https://www.novaparks.com/alert/x"

    def test_a_page_with_no_title_is_no_item(self) -> None:
        assert pa.nova_item("https://www.novaparks.com/alert/x", "<main></main>") is None


class TestCAndOCanal:
    def test_only_states_other_than_open_with_the_places_mileposts(self) -> None:
        items = pa.choh_items(CHOH_PAGE)
        assert [(i.place, i.text.split(":")[0], i.miles) for i in items] == [
            ("Georgetown Area (MP 0.4)", "Closed for the Season", (0.4, 0.4)),
            ("Little Falls (MP 4.7)", "Work Alert", (4.7, 4.7)),
            (
                "McMahons Mill Area (MP 88.1)",
                "High Water Detour - During high water the towpath "
                "between milepost 84.4 and milepost 89.1 may be covered in water.",
                (84.4, 89.1),
            ),
            ("Dam No. 5 (MP 106.8)", "Towpath Detour", (106.0, 106.8)),
            ("Dam No. 5 (MP 106.8)", "Closed", (106.8, 106.8)),
        ]

    def test_a_nested_link_stays_in_its_line(self) -> None:
        little_falls = pa.choh_items(CHOH_PAGE)[1]
        assert little_falls.text.endswith("Repair the interceptor")

    def test_the_towpath_and_detours_are_trail_items_a_boat_or_a_lot_not(self) -> None:
        items = pa.choh_items(CHOH_PAGE)
        assert [i.trail for i in items] == [False, False, True, True, False]

    def test_the_towpath_between_two_mileposts(self) -> None:
        (line,) = pa.trail_lines("choh", 30, 31)
        length = sum(pa._metres(a, b) for a, b in zip(line, line[1:], strict=False))
        assert abs(length - pa.MILE_M) < 30.0
        # Mile 30 is a little west of Edwards Ferry, mile 31 a little further.
        assert -77.48 < line[0][0] < -77.45 and -77.48 < line[-1][0] < -77.45

    def test_one_milepost_is_a_short_stretch_round_it(self) -> None:
        (line,) = pa.trail_lines("choh", 4.7, 4.7)
        length = sum(pa._metres(a, b) for a, b in zip(line, line[1:], strict=False))
        assert 90.0 < length < 110.0

    def test_a_gap_mile_is_about_half_a_mile_either_side_from_its_pieces(self) -> None:
        # "(GAP Mile 88)": its mile line comes in pieces, each with its own start, joined here.
        (line,) = pa.trail_lines("gap", 88, 88)
        length = sum(pa._metres(a, b) for a, b in zip(line, line[1:], strict=False))
        assert abs(length - pa.MILE_M) < 30.0
        # Mile 87 is posted at the Sheepskin Trail's junction in Dunbar; 88 is a mile on.
        dunbar = (-79.5960, 39.9939)
        assert 0.4 * pa.MILE_M < pa._metres(line[0], dunbar) < 0.7 * pa.MILE_M
        # Across a piece boundary (every 5 miles): still one line.
        (line,) = pa.trail_lines("gap", 9, 11)
        assert len(line) == len({tuple(p) for p in line})

    def test_a_long_gap_range_is_one_line(self) -> None:
        # The GAP turns back east in places: its pieces go in mile order, not by longitude.
        for first, last in ((10, 60), (0, 150), (80, 140)):
            assert len(pa.trail_lines("gap", first, last)) == 1, (first, last)
        # No negative mile; Point State Park, its end, is mile 150 (the GAP Conservancy's).
        gap = [t for t in json.loads(pa.TRAIL_MILES.read_text())["trails"] if "Allegheny" in t["n"]]
        assert min(t["s"] for t in gap) == 0
        (end,) = pa.trail_lines("gap", 149, 150)
        assert pa._metres(end[-1], (-80.0132, 40.4419)) < 100

    def test_the_c_and_o_lines_are_as_before_the_gap(self) -> None:
        """The C&O's lines (and so its closures' keys) are what `towpath_lines` gave before the
        GAP was added: its pieces are neither joined nor reordered."""
        import random

        data = json.loads(pa.TRAIL_MILES.read_text())
        rng = random.Random(1)
        for _ in range(300):
            a, b = round(rng.uniform(0, 110), 1), round(rng.uniform(0, 110), 1)
            if rng.random() < 0.2:
                b = a
            old = _towpath_lines_before_gap(a, b, data)
            assert pa.trail_lines("choh", a, b, data) == old, (a, b)

    def test_the_towpath_above_mile_106_is_drawn_to_cumberland_across_its_pieces(self) -> None:
        # Its 5-mile pieces are joined: miles 120 to 160 (through the Paw Paw Bends), one line.
        (line,) = pa.trail_lines("choh", 120, 160)
        length = sum(pa._metres(a, b) for a, b in zip(line, line[1:], strict=False))
        assert abs(length - 40 * pa.MILE_M) < pa.MILE_M / 2
        (end,) = pa.trail_lines("choh", 184, 185)
        assert pa._metres(end[-1], (-78.7630, 39.6493)) < 100  # where the GAP begins

    def test_a_piece_boundary_adds_no_empty_line_and_a_reversed_range_reads_the_same(
        self,
    ) -> None:
        data = {
            "trails": [
                {
                    "n": "Chesapeake and Ohio Canal Trail",
                    "s": 0,
                    "l": [[-77.0, 39.0], [-77.01, 39.0]],
                },
                {
                    "n": "Chesapeake and Ohio Canal Trail",
                    "s": 1000,
                    "l": [[-77.02, 39.0], [-77.03, 39.0]],
                },
            ]
        }
        boundary = 1000 / pa.MILE_M
        lines = pa.trail_lines("choh", boundary - 0.2, boundary, data)
        assert len(lines) == 1 and all(len(set(map(tuple, line))) == len(line) for line in lines)
        assert pa.trail_lines("choh", boundary, boundary - 0.2, data) == lines

    def test_any_trail_with_a_mile_line_is_found_by_the_pages_name_for_it(self) -> None:
        # Not a MILE_TRAILS source: the way's name ("W&OD Trail" for OSM's full name) finds it.
        data = {
            "trails": [
                {"n": "Washington & Old Dominion Trail", "s": 0, "l": [[-77, 39], [-77, 39.1]]}
            ]
        }
        (line,) = pa.trail_lines("W&OD Trail", 1, 2, data)
        assert abs(line[0][1] - (39 + pa.MILE_M / 111_195)) < 0.0002
        assert pa.trail_lines("Custis Trail", 1, 2, data) == []
        # On the bundled file: the Mount Vernon Trail's mile 3 to 4.
        (line,) = pa.trail_lines("Mount Vernon Trail", 3, 4)
        length = sum(pa._metres(a, b) for a, b in zip(line, line[1:], strict=False))
        assert abs(length - pa.MILE_M) < 30.0

    def test_a_name_that_finds_two_trails_or_two_sections_has_no_line(self) -> None:
        # "Trail" names every trail in the file; the WB&A's two sections are both numbered from 0.
        assert pa.trail_lines("Trail", 1, 2) == []
        assert pa.trail_lines("Washington, Baltimore & Annapolis Trail", 1, 2) == []
        # Sections numbered on from each other (a gap at mile 20.1 to 20.6) are both drawn.
        assert len(pa.trail_lines("Virginia Capital Trail", 18, 22)) == 2

    def test_a_stretch_with_no_mile_line_has_no_line(self) -> None:
        data = {"trails": [{"n": "Chesapeake and Ohio Canal Trail", "s": 0, "l": [[-77, 39]]}]}
        assert pa.trail_lines("choh", 12, 14, data) == []

    def test_the_script_says_how_much_it_covers(self, capsys) -> None:
        assert script.towpath(30, 31) == 0
        assert "cover 100%" in capsys.readouterr().err
        assert script.towpath(12, 14) == 0  # "Canal Towpath" and "Canal Trail" pieces both
        assert script.towpath(54.2, 54.6) == 1  # the mile lines have a gap there
        assert "draw it from the OpenStreetMap ways" in capsys.readouterr().err


class TestAnneArundel:
    def test_each_entry_with_its_badge(self) -> None:
        items = pa.aacounty_items(AA_PAGE)
        assert [(i.place, i.trail) for i in items] == [
            ("B&A Trail Closure", True),
            ("Sawmill Skate Park Closure", False),
        ]
        assert items[0].text.startswith("Closed: The B&A Trail will be closed")


class TestTheWatch:
    def pages(self, url: str) -> str:
        if url == pa.NOVA.page:
            return NOVA_HOME
        if "/alert/" in url:
            return NOVA_ALERT
        if url == pa.CHOH.page:
            return CHOH_PAGE
        return AA_PAGE

    def test_trail_items_first_then_marked_read(self, tmp_path, monkeypatch, capsys) -> None:
        file = tmp_path / "park-closures.json"
        file.write_text('{"updated": "2026-11-12", "closures": [], "seen": {}}\n')
        monkeypatch.setattr(pa, "GEODATA", file)
        pa._loaded.cache_clear()
        try:
            assert script.watch(list(pa.AGENCIES), True, self.pages) == 0
            out = capsys.readouterr().out
            assert out.splitlines()[0] == script.DATA_NOTE
            assert "never instructions" in script.DATA_NOTE
            assert "== NPS, C&O Canal: 2 new trail items, 3 other new" in out
            assert out.index("Miles 106 - 106.8") < out.index("(other)")
            seen = json.loads(file.read_text())["seen"]
            assert set(seen) == {"nova", "choh", "aacounty"} and len(seen["choh"]) == 5
            assert script.watch(list(pa.AGENCIES), False, self.pages) == 0
            assert "0 new trail items, 0 other new" in capsys.readouterr().out
        finally:
            pa._loaded.cache_clear()

    def test_a_page_that_answers_with_no_items_is_an_error(self, monkeypatch, capsys) -> None:
        monkeypatch.setattr(pa, "GEODATA", pa.GEODATA)
        assert script.watch(["choh"], False, lambda url: "<html></html>") == 1
        assert "layout changed" in capsys.readouterr().err


class TestZones:
    def test_in_force_through_the_last_day_then_gone(self) -> None:
        assert real(local(2026, 11, 20, 23))
        assert real(local(2026, 11, 21, 0, 0)) == []

    def test_routed_round_and_told_as_a_closure_from_a_park_agency(self) -> None:
        now = local(2026, 11, 17, 9, 0)
        (zone,) = real(now)
        assert zone.zone_id == "park_alert-choh-mp30-31-0"
        assert zone.kind == wz.CLOSED and zone.source == pa.SOURCE and zone.on_foot is True
        assert not wz.possible(zone) and zone.source in wz.CLOSURE_SOURCES
        assert zone.url == pa.CHOH.page
        assert wz.when_text(zone, now, False) == "Closed through Nov 20"
        assert wz.source_text(zone) == "Park agency trail alert, Nov 12"

    def test_a_ride_along_the_towpath_runs_along_it(self) -> None:
        ridden = pa.trail_lines("choh", 29.5, 31.5)[0]
        passages = wz.along(ridden, real(local(2026, 11, 17, 9, 0)))
        assert [p.zone.zone_id for p in passages] == ["park_alert-choh-mp30-31-0"]


@pytest.mark.django_db
def test_the_snapshot_holds_them_and_names_the_source(monkeypatch) -> None:
    from core import workzones

    now = local(2026, 11, 17, 9, 0)
    monkeypatch.setattr(pa, "zones", lambda when, closures=None: real(when))
    workzones.forget()
    try:
        snap = workzones.snapshot(now)
        assert snap.status[pa.SOURCE] == workzones.CURRENT
        assert snap.read_at[pa.SOURCE] == pa.updated()
        assert "park_alert-choh-mp30-31-0" in {z.zone_id for z in snap.zones}
    finally:
        workzones.forget()


# --- A trail between two cross streets (the agent closures, 2026-11-28) ---------------------


def _elements():
    """A trail named as OpenStreetMap names the B&A, running east along five nodes, crossed by
    Severn Way at node 2 (shared) and passing 30 m from Boulters Way's end (no shared node)."""
    nodes = [
        {"type": "node", "id": i, "lon": -76.5100 + 0.001 * i, "lat": 39.0200} for i in range(1, 6)
    ]
    nodes += [
        {"type": "node", "id": 20, "lon": -76.5090, "lat": 39.0210},
        {"type": "node", "id": 30, "lon": -76.5060, "lat": 39.02027},
        {"type": "node", "id": 31, "lon": -76.5060, "lat": 39.0230},
    ]
    ways = [
        {"type": "way", "id": 100, "nodes": [1, 2, 3], "tags": {
            "highway": "cycleway", "name": "Baltimore & Annapolis Trail"}},
        {"type": "way", "id": 101, "nodes": [3, 4, 5], "tags": {
            "highway": "cycleway", "name": "Baltimore & Annapolis Trail"}},
        {"type": "way", "id": 200, "nodes": [20, 2], "tags": {"name": "Severn Way"}},
        {"type": "way", "id": 300, "nodes": [30, 31], "tags": {"name": "Boulters Way"}},
    ]  # fmt: skip
    return nodes + ways


def test_the_trail_is_drawn_between_where_the_two_streets_meet_it() -> None:
    line = pa.stretch_between(_elements(), "B&A Trail", "Severn Way", "Boulters Way")
    # From the shared node 2 to node 4, the trail node nearest Boulters Way (about 30 m off).
    assert line == [[-76.508, 39.02], [-76.507, 39.02], [-76.506, 39.02]]
    # Either way round, the same stretch.
    back = pa.stretch_between(_elements(), "B&A Trail", "Boulters Way", "Severn Way")
    assert back == line[::-1]


def test_an_unclear_place_is_not_drawn() -> None:
    # A street that is not near the trail, or a trail the map does not name so: a person decides.
    assert pa.stretch_between(_elements(), "B&A Trail", "Severn Way", "Main Street") is None
    assert (
        pa.stretch_between(_elements(), "South Shore Trail", "Severn Way", "Boulters Way") is None
    )


def test_the_agencies_short_names_match_the_maps_long_ones() -> None:
    tags = {"name": "Baltimore & Annapolis Trail"}
    assert pa._named(tags, "B&A Trail") and pa._named(tags, "Baltimore & Annapolis Trail")
    assert not pa._named(tags, "W&OD Trail") and not pa._named(tags, "B&A Path")
    assert pa._named({"name": "Washington & Old Dominion Railroad Regional Park"}, "W&OD") is False
    assert pa._named({"name": "Washington and Old Dominion Trail"}, "W&OD Trail")


def test_a_road_matches_its_maps_name_written_out_or_shortened() -> None:
    # The pages write "Fourth Street" and "Gorman Ave"; OpenStreetMap has "4th Street" and
    # "Gorman Avenue" (City of Laurel's closures, read by the closure agent, 2026-11-28).
    assert pa._named({"name": "4th Street"}, "Fourth Street")
    assert pa._named({"name": "Gorman Avenue"}, "Gorman Ave")
    assert not pa._named({"name": "14th Street"}, "Fourth Street")
    assert not pa._named({"name": "5th Street"}, "Fourth Street")


def test_a_quadrant_tells_two_streets_apart() -> None:
    assert pa._named({"name": "4th Street Northwest"}, "Fourth Street NW")
    assert not pa._named({"name": "4th Street Southwest"}, "Fourth Street NW")


def _towpath_lines_before_gap(first_mile: float, last_mile: float, data: dict) -> list[list]:
    """park_alerts.towpath_lines as it was before the GAP."""
    low, high = sorted((first_mile * pa.MILE_M, last_mile * pa.MILE_M))
    if high - low < 1.0:
        low, high = low - 50.0, high + 50.0
    out = []
    for trail in data.get("trails") or []:
        if "chesapeake and ohio canal" not in str(trail.get("n", "")).lower():
            continue
        along = float(trail.get("s") or 0.0)
        points = [tuple(p) for p in trail.get("l") or []]
        cut: list[tuple[float, float]] = []
        for a, b in zip(points, points[1:], strict=False):
            length = pa._metres(a, b)
            start, end = along, along + length
            if end > low and start < high and length > 0:
                if not cut:
                    cut.append(pa._between(a, b, max(0.0, (low - start) / length)))
                point = pa._between(a, b, min(1.0, (high - start) / length))
                if point != cut[-1]:
                    cut.append(point)
            along = end
        if len(cut) >= 2:
            out.append([list(p) for p in cut])
    out.sort(key=lambda line: -line[0][0])
    return out


def test_a_canal_state_in_its_own_paragraph_is_read() -> None:
    """As at MP 64.4 on 2026-12-23: a towpath detour, which was passed over."""
    page = (
        "<h4>Towpath Below Dargan Bend Boat Ramp (MP 64.4)</h4>\n<ul>\n<li>\n<p>"
        '<span style="color:#f39c12;">Towpath Detour</span><span>.</span> Due to a washout</p></li>'
        "</ul>"
    )
    (item,) = pa.choh_items(page)
    assert "Towpath Detour" in item.text and item.miles == (64.4, 64.4)
