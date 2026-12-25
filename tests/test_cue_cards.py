"""The phone cue images (core.cue_cards, the connector's cue_cards tool): the owner, 2026-11-10,
"some people perfer to just navigate by a static image can you make a series of turn cues that are
sized for a phone from the mcp and also exportable from plan. Basically show the arrows"; "make
sure stops are listed"."""

from __future__ import annotations

import base64
from itertools import pairwise

import pytest
from test_mcp_server import STATIONS, mcp, rpc, stand_in  # noqa: F401 - fixture

from core import cue_cards
from routemaker.geo import haversine_lonlat

MI = 1609.344


def _stretch(at_m: float, street: str, movement: str | None = None, **turn) -> dict:
    return {
        "kind": "stretch",
        "from_m": at_m,
        "to_m": at_m + 50,
        "street": street,
        "severity": None,
        "turn": None if movement is None else {"movement": movement, "onto": street, **turn},
    }


def _answer(entries: list[dict], distance_m: float = 5000.0) -> dict:
    return {"distance_m": distance_m, "climb_m": 30, "description": entries}


def test_rows_are_start_turns_stops_and_finish_in_order() -> None:
    answer = _answer(
        [
            _stretch(0, "North Capitol Street Northwest"),
            _stretch(400, "K Street Northwest", "right"),
            {"kind": "via", "from_m": 900, "to_m": 900, "via": 1},
            {"kind": "via", "from_m": 1500, "to_m": 1500, "via": 2},
            _stretch(1600, "Q Street Northwest", "left", across="16th Street Northwest"),
            {"kind": "avoid", "from_m": 2000, "to_m": 2000, "street": "New York Avenue"},
            {"kind": "walk", "from_m": 2500, "to_m": 2600, "street": None},
            _stretch(3000, "Rock Creek Trail", "uturn"),
        ]
    )
    rows = cue_cards.cue_rows(answer, vias=[1], names={2: "Dupont Circle"})
    assert [(r["turn"], r["road"]) for r in rows] == [
        ("Start", "North Capitol St NW"),
        ("Right", "K St NW"),
        # Point 1 is a through point, no cue; point 2 is the first stop, by its name.
        ("Dupont Circle", ""),
        ("Left", "Q St NW"),
        ("Caution", "New York Ave"),
        ("Walk", ""),
        ("U-turn", "Rock Creek Trl"),
        ("Finish", ""),
    ]
    stop = rows[2]
    assert stop["arrow"] == {"kind": "stop", "number": 1} and stop["reason"] == "Stop 1"
    assert rows[3]["arrow"] == {"kind": "turn", "moves": ["left"], "across": True}
    assert rows[4]["reason"] == "Avoid-rated"
    unnamed = cue_cards.cue_rows(answer, vias=[1])
    assert unnamed[2]["turn"] == "Stop 1" and unnamed[2]["reason"] == ""


def test_a_blazed_trail_with_no_name_is_named_unnamed_trail_and_an_unnamed_road_is_not() -> None:
    """Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road"."""
    rows = cue_cards.cue_rows(
        _answer(
            [
                _stretch(0, "K Street Northwest"),
                _stretch(400, "Unnamed Trail", "right"),
                _stretch(800, "unnamed road", "left"),
            ]
        )
    )
    assert [r["road"] for r in rows] == ["K St NW", "Unnamed Trl", "", ""]


def test_a_turn_across_a_road_and_a_circles_exit_say_so() -> None:
    """As the phone images from Plan (lib/cueSheetPdf.ts rowOf): the arrow alone does not."""
    circle = {"number": 3, "circle": "Dupont Circle Northwest"}
    rows = cue_cards.cue_rows(
        _answer(
            [
                _stretch(0, "K Street Northwest"),
                _stretch(400, "Q Street Northwest", "left", across="16th Street Northwest"),
                _stretch(900, "path", "right", across="the road"),
                _stretch(1500, "P Street Northwest", "left", exit=circle),
            ]
        )
    )
    assert [r["reason"] for r in rows] == [
        "",
        "Cross 16th St NW",
        "Cross the road",
        "3rd exit",
        "",
    ]


def test_a_circles_exit_keeps_its_number_as_a_later_turn() -> None:
    circle = {"number": 4, "circle": "Dupont Circle Northwest"}
    rows = cue_cards.cue_rows(
        _answer(
            [
                _stretch(0, "P Street"),
                _stretch(500, "18th Street Northwest", "right"),
                _stretch(540, "19th Street Northwest", "left", exit=circle),
            ]
        )
    )
    assert rows[1]["then"] == "then 4th exit onto 19th St NW"


def test_a_jog_is_one_row_and_one_arrow_through_its_turns() -> None:
    answer = _answer(
        [
            _stretch(0, "P Street"),
            _stretch(500, "6th Street Northwest", "right"),
            _stretch(560, "Q Street Northwest", "bear_left"),
            # Too far after the last: a row of its own.
            _stretch(900, "7th Street Northwest", "left"),
        ]
    )
    rows = cue_cards.cue_rows(answer)
    assert [r["turn"] for r in rows] == ["Start", "Right", "Left", "Finish"]
    assert rows[1]["then"] == "then bear left onto Q St NW"
    assert rows[1]["arrow"]["moves"] == ["right", "bear_left"]


@pytest.mark.parametrize(
    ("before", "movement", "then"),
    [
        # Coming south, the line turns right (west) to cross: that, the crossing and one turn.
        ((-77.0, 38.901), "right", "then right onto A Trl"),
        # Coming west, it goes straight over: two turns still fit after the crossing.
        ((-76.999, 38.9), "right", "then right onto A Trl, then left onto B Trl"),
        # The line bends the other way from the turn said: no turn onto the crossing.
        ((-77.0, 38.901), "left", "then right onto A Trl, then left onto B Trl"),
    ],
)
def test_a_crossing_the_line_turns_onto_is_a_move_of_its_own(before, movement, then) -> None:
    line = [before, (-77.0, 38.9), (-77.0003, 38.9), (-77.0003, 38.9004), (-77.002, 38.9004)]
    ats = [0.0]
    for a, b in pairwise(line):
        ats.append(ats[-1] + haversine_lonlat(a, b))

    entries = [
        _stretch(ats[0], "Side Path"),
        _stretch(ats[1], "Crosswalk", movement, cross="Main Street"),
        _stretch(ats[2], "A Trail", "right"),
        _stretch(ats[3], "B Trail", "left"),
    ]
    entries[-1]["to_m"] = ats[-1]
    rows = cue_cards.cue_rows(_answer(entries, ats[-1]) | {"geometry": {"coordinates": line}})
    assert rows[1]["turn"] == "Cross" and rows[1]["then"] == then
    # Nothing is lost: a turn there is no room for has its own row.
    assert [r["turn"] for r in rows[2:]] == ([] if "B Trl" in then else ["Left"]) + ["Finish"]


def test_every_picture_fits_its_box_and_points_its_way() -> None:
    for arrow in (
        {"kind": "turn", "moves": ["left"], "across": False},
        {"kind": "turn", "moves": ["right", "left", "right"], "across": False},
        {"kind": "turn", "moves": ["uturn"], "across": False},
        {"kind": "turn", "moves": ["bear_right"], "across": True},
        {"kind": "cross"},
        {"kind": "walk"},
        {"kind": "start"},
        {"kind": "finish"},
        {"kind": "stop", "number": 3},
        {"kind": "caution"},
        {"kind": "note"},
    ):
        shape = cue_cards.arrow_shape(arrow)
        points = [
            p for group in ("strokes", "thin", "fills") for line in shape[group] for p in line
        ]
        assert all(0 <= x <= 100 and 0 <= y <= 100 for x, y in points), arrow
    left = cue_cards.arrow_shape({"kind": "turn", "moves": ["left"], "across": False})
    right = cue_cards.arrow_shape({"kind": "turn", "moves": ["right"], "across": False})
    # The head's tip is the arrow's leftmost point for a left, rightmost for a right.
    assert left["fills"][0][0][0] == min(x for x, _ in left["fills"][0] + left["strokes"][0])
    assert right["fills"][0][0][0] == max(x for x, _ in right["fills"][0] + right["strokes"][0])
    assert cue_cards.arrow_shape({"kind": "stop", "number": 3})["label"] == "3"
    # The same numbers as the browser's (frontend/src/lib/cueArrow.test.ts).
    head = [(round(x, 1), round(y, 1)) for x, y in left["fills"][0]]
    assert head == [(28, 35.3), (60.3, 6), (60.3, 64.7)]


def _size(png: bytes) -> tuple[int, int]:
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


def test_a_long_route_runs_to_numbered_phone_sized_images() -> None:
    turns = [_stretch(0, "Start Street")] + [
        _stretch(300 * k, f"Street {k}", "left" if k % 2 else "right") for k in range(1, 30)
    ]
    images = cue_cards.draw(_answer(turns, 9500), "Default route", credit="Route data: test.")
    assert len(images) >= 3
    assert all(png.startswith(b"\x89PNG") and _size(png) == (1179, 2556) for png in images)
    # A short route: its cues on one image, the credits on their own after it.
    assert len(cue_cards.draw(_answer(turns[:4], 1000), "Default route", credit="Data: x")) == 2
    assert len(cue_cards.draw(_answer(turns[:4], 1000), "Default route")) == 1


class _Cards:
    """A stand-in for core.cue_cards: five images, drawn only as asked."""

    def __init__(self) -> None:
        self.drawn: list = []

    def count(self, *args) -> int:
        return 5

    def draw(self, *args, only=None, dark=False) -> list[bytes]:
        self.drawn.append((args, list(only)))
        self.dark = dark
        return [f"\x89PNG-{n}".encode("latin-1") for n in only if n <= 5]

    def cue_rows(self, answer, vias, names, notes=None):
        return cue_cards.cue_rows(answer, vias, names, notes)


def _site(stand_in, tmp_path, cards):  # noqa: F811
    return mcp.Server(
        lambda: mcp.Api(stand_in),
        STATIONS,
        out_dir=tmp_path,
        cue_cards=cards,
        cue_cards_link=lambda draft_id, page, dark=False: (
            f"https://example.invalid/{draft_id}-cues-{'dark-' if dark else ''}{page}.png"
        ),
    )


def test_the_tool_sends_the_first_images_and_links_every_one(stand_in, tmp_path) -> None:  # noqa: F811
    cards = _Cards()
    server = _site(stand_in, tmp_path, cards)
    plain = mcp.Server(lambda: mcp.Api(stand_in), STATIONS, out_dir=tmp_path)
    assert "cue_cards" not in {t["name"] for t in plain.tools()}
    tool = next(t for t in server.tools() if t["name"] == "cue_cards")
    assert tool["description"].startswith("Only when the rider asks")
    planned = rpc(
        server,
        "tools/call",
        {"name": "plan_route", "arguments": {"points": ["Union Market", "Takoma"]}},
    )["result"]
    draft_id = planned["structuredContent"]["draft_id"]
    result = rpc(server, "tools/call", {"name": "cue_cards", "arguments": {"draft_id": draft_id}})[
        "result"
    ]
    assert not result["isError"]
    images = [c for c in result["content"] if c["type"] == "image"]
    # The first INLINE_CUE_IMAGES (our default) in the answer; all five linked.
    assert [base64.b64decode(c["data"]) for c in images] == [
        b"\x89PNG-1",
        b"\x89PNG-2",
        b"\x89PNG-3",
    ]
    out = result["structuredContent"]
    assert out["draft_id"] == draft_id and out["images"] == 5 and "revised" not in out
    assert out["links"] == [f"https://example.invalid/{draft_id}-cues-{n}.png" for n in range(1, 6)]
    assert "first 3 of 5" in out["shown"]
    # The cues as text too, Start to Finish.
    assert out["cues"][0]["cue"] == "Start" and out["cues"][-1]["cue"] == "Finish"
    (answer, _title, _vias, names, credit, notes), only = cards.drawn[0]
    assert answer is server.drafts.get(draft_id).plan.answer
    assert names == {} and credit.split("\n")[0] == "Route data:" and only == [1, 2, 3]
    assert notes == []
    gone = rpc(server, "tools/call", {"name": "cue_cards", "arguments": {"draft_id": "dnone"}})
    assert gone["result"]["isError"]


def test_stop_names_are_kept_on_a_new_draft(stand_in, tmp_path) -> None:  # noqa: F811
    cards = _Cards()
    server = _site(stand_in, tmp_path, cards)
    planned = rpc(
        server,
        "tools/call",
        {
            "name": "plan_route",
            "arguments": {"points": ["Union Market", "Dupont Circle", "Takoma"]},
        },
    )["result"]
    draft_id = planned["structuredContent"]["draft_id"]
    args = {"draft_id": draft_id, "stop_names": {"1": "  Coffee   stop ", "7": "No such stop"}}
    result = rpc(server, "tools/call", {"name": "cue_cards", "arguments": args})["result"]
    out = result["structuredContent"]
    assert out["draft_id"] != draft_id and "revised" in out
    kept = server.drafts.get(out["draft_id"])
    assert kept.plan.names == {1: "Coffee stop"} and kept.revises == draft_id
    assert cards.drawn[0][0][3] == {1: "Coffee stop"}
    assert server.drafts.get(draft_id).plan.names == {}
    # The same names again: no new draft.
    again = {"draft_id": out["draft_id"], "stop_names": {"1": "Coffee stop"}}
    second = rpc(server, "tools/call", {"name": "cue_cards", "arguments": again})["result"]
    assert second["structuredContent"]["draft_id"] == out["draft_id"]


def test_a_loop_s_last_point_is_a_stop_to_name() -> None:
    plan = mcp.Plan(
        points=[(0, 0), (1, 1), (2, 2), (0, 0)],
        vias=[1],
        preset="default",
        answer={"loop": {"miles": 3}},
        check=None,
        sent={},
    )
    assert mcp.cue_card_names(plan, {"1": "Park", "2": "Home again"}) == {
        2: "Park",
        3: "Home again",
    }


def test_long_routes_keep_every_cue_and_draw_only_the_page_asked() -> None:
    turns = [_stretch(0, "Start Street")] + [
        _stretch(150 * k, f"Street {k}", "left" if k % 2 else "right") for k in range(1, 200)
    ]
    answer = _answer(turns, 31_000)
    total = cue_cards.count(answer, "Default route", credit="Data: x")
    assert total > 12
    laid = cue_cards.pages(answer, "Default route", credit="Data: x")
    assert laid["rows"][laid["groups"][-2][-1]]["turn"] == "Finish" and laid["groups"][-1] == []
    one = cue_cards.draw(answer, "Default route", credit="Data: x", only=[total])
    assert len(one) == 1 and one[0].startswith(b"\x89PNG")


def test_a_long_mile_figure_is_one_line_and_names_are_folded_to_the_glyphs() -> None:
    lines, _height = cue_cards._row_layout(
        {
            "at_m": 123.4 * MI,
            "turn": "Café",
            "reason": "",
            "road": "Ben’s Road",
            "then": "",
            "arrow": {},
        }
    )
    texts = [t for _g, _x, _y, t in lines]
    assert "123.4" in texts and "Cafe" in texts and "Ben's Road" in texts


def test_splits_at_stops_only_where_the_cues_need_more_than_one_image() -> None:
    """The owner, 2026-11-10: "Have splits at stops ... Unless it would fit in one ... The stop on
    the first page will be repeated on the next"."""
    short = [
        _stretch(0, "Start Street"),
        _stretch(300, "First Street", "left"),
        {"kind": "via", "from_m": 600, "to_m": 600, "via": 1},
        _stretch(700, "Second Street", "right"),
    ]
    # Cues on one image (no split at the stop), the credits on their own.
    assert len(cue_cards.draw(_answer(short, 1000), "Default route", credit="Data: x")) == 2
    long = [_stretch(0, "Start Street")] + [
        _stretch(300 * k, f"Street {k}", "left" if k % 2 else "right") for k in range(1, 20)
    ]
    long.insert(9, {"kind": "via", "from_m": 2500, "to_m": 2500, "via": 1})
    laid = cue_cards.pages(_answer(long, 6500), "Default route", credit="Data: x")
    kinds = [[laid["rows"][i]["arrow"]["kind"] for i in g] for g in laid["groups"][:-1]]
    # The start to the stop on the first image, the stop heading the next; the finish last.
    assert kinds[0][0] == "start" and kinds[0][-1] == "stop"
    assert kinds[1][0] == "stop" and kinds[-1][-1] == "finish"
    assert sum(k.count("stop") for k in kinds) == 2


def test_the_credits_have_an_image_of_their_own_a_source_to_a_line() -> None:
    """The owner, 2026-11-10: "Have credits on the final image in the set, own set of lines";
    "let it go on an additional one ... or just make that the default, so they are readable"."""
    turns = [_stretch(0, "Start Street")] + [
        _stretch(150 * k, f"Street {k}", "left" if k % 2 else "right") for k in range(1, 40)
    ]
    credit = "Route data:\n© OpenStreetMap contributors (ODbL)\nUSGS 3DEP\nPlanned with RouteMaker."
    laid = cue_cards.pages(_answer(turns, 6500), "Default route", credit=credit)
    assert len(laid["groups"]) >= 3 and laid["groups"][-1] == []
    assert all(laid["groups"][:-1])
    assert laid["credit_lines"] == credit.split("\n")


def test_the_big_figure_is_from_the_cue_before_and_the_total_is_on_the_right() -> None:
    """The owner, 2026-11-10: "put the total distance on the other side ... Distance since
    start"."""
    lines, _height = cue_cards._row_layout(
        {"at_m": 3.0 * MI, "turn": "Left", "reason": "", "road": "A St", "then": "", "arrow": {}},
        since_m=2.5 * MI,
    )
    by_text = {t: (g, x) for g, x, _y, t in lines}
    assert "0.5" in by_text and "3.0 mi" in by_text and "total" in by_text
    g, x = by_text["3.0 mi"]
    assert x + cue_cards._width("3.0 mi", g) == cue_cards.WIDTH - cue_cards.SIDE


def test_a_long_list_of_credits_still_fits_in_smaller_type() -> None:
    credit = "\n".join(f"Source {n}" for n in range(1, 31))
    laid = cue_cards.pages(_answer([_stretch(0, "A Street")], 500), "Default route", credit=credit)
    assert laid["credit_glyphs"] is cue_cards.cue_glyphs_small
    step = round(laid["credit_glyphs"].SIZE * 1.25)
    top = laid["header"]("Part 2 of 2")[1] + 24 + 8
    assert top + len(laid["credit_lines"]) * step <= cue_cards.HEIGHT - cue_cards.CLEAR_BOTTOM


def test_dark_images_are_light_type_on_black_with_their_own_links(stand_in, tmp_path) -> None:  # noqa: F811
    # The owner, 2026-11-10: "Let people export in either. They could be planning in the daytime
    # for a night ride."
    cards = _Cards()
    server = _site(stand_in, tmp_path, cards)
    planned = rpc(
        server,
        "tools/call",
        {"name": "plan_route", "arguments": {"points": ["Union Market", "Takoma"]}},
    )["result"]
    draft_id = planned["structuredContent"]["draft_id"]
    args = {"draft_id": draft_id, "dark": True}
    out = rpc(server, "tools/call", {"name": "cue_cards", "arguments": args})["result"]
    assert cards.dark is True
    links = out["structuredContent"]["links"]
    assert links[0] == f"https://example.invalid/{draft_id}-cues-dark-1.png"
    answer = _answer([_stretch(0, "A Street"), _stretch(400, "B Street", "left")])
    light = cue_cards.draw(answer, "Test", only=[1])[0]
    dark = cue_cards.draw(answer, "Test", only=[1], dark=True)[0]
    assert light != dark


def test_flagged_junctions_ridden_straight_are_cautions_as_in_ride() -> None:
    """navigate.ts cueKindOf: a flagged junction (or a stretch carried straight on over one) is a
    caution; an unnamed crossing between turns is "Cross" with no road (fixtures/cues)."""
    answer = _answer(
        [
            _stretch(0, "Elgin Road"),
            {
                "kind": "junction",
                "from_m": 300,
                "to_m": 300,
                "street": "Fisher Avenue",
                "severity": "orange",
                "turn": {"movement": "straight", "onto": None, "severity": "orange"},
            },
            _stretch(600, "Wootton Avenue", "straight", severity="red") | {"severity": "red"},
            _stretch(900, "unnamed road", "left", cross="the road"),
            _stretch(908, "Bethesda Trolley Trail", "right"),
            _stretch(1500, "path", "right"),
        ]
    )
    rows = cue_cards.cue_rows(answer)
    assert [(r["turn"], r["road"]) for r in rows] == [
        ("Start", "Elgin Rd"),
        ("Caution", "Fisher Ave"),
        ("Caution", "Wootton Ave"),
        ("Cross", ""),
        ("Right", "Path"),
        ("Finish", ""),
    ]
    assert rows[1]["reason"] == "Crossing"
    assert rows[3]["then"] == "then right onto Bethesda Trolley Trl"


def test_a_walks_climb_is_not_known_so_not_written() -> None:
    def small(answer: dict) -> str:
        header = cue_cards.pages(answer, "Walk")["header"](None)[0]
        return " ".join(
            text for glyphs, _x, _y, text in header if glyphs is cue_cards.cue_glyphs_small
        )

    walk = {**_answer([_stretch(0, "A Street")], 500), "climb_m": 0.0, "descent_m": 0.0}
    assert "0.3 mi" in small(walk) and "Climb" not in small(walk)
    assert "Climb 98 ft" in small({**walk, "climb_m": 30.0})
