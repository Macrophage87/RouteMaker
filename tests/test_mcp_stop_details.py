"""A stop's details from the connector (the owner, 2026-12-13: "add the ability for the mcp server
or user to add details. For instance if you go to the grocery store give the shopping list." "Or
for intervals, the prescription."): plan_route's and revise_route's `stop_details`, carried in the
draft and its link's `sd=` as the app writes it (frontend/src/lib/pointKinds.ts), capped, and
kept as text."""

from __future__ import annotations

import urllib.parse

from test_mcp_server import STATIONS, mcp, rpc, stand_in  # noqa: F401 - fixture

THREE = [[-77.00, 38.90], [-77.00, 38.92], [-77.00, 38.95]]
LIST = "Milk & eggs\n<b>Bread</b>\n#2 coffee; 50% off"


def _server(stand_in, tmp_path):  # noqa: F811
    return mcp.Server(lambda: mcp.Api(stand_in), STATIONS, out_dir=tmp_path)


def _call(server, name: str, **args) -> dict:
    return rpc(server, "tools/call", {"name": name, "arguments": args})["result"]


def _sd(link: str) -> list[str]:
    fragment = link.split("#", 1)[1]
    return urllib.parse.parse_qs(fragment).get("sd", [])


def test_the_link_writes_and_reads_details_as_the_app_does() -> None:
    # cleanStopDetails: line breaks kept, other control characters out, capped.
    assert mcp.clean_stop_details("  Milk \r\n\tEggs \n\n\n\nBread\x07 ") == "Milk\nEggs\n\nBread"
    assert mcp.clean_stop_details(" \n ") is None
    assert len(mcp.clean_stop_details("x" * 900)) == mcp.STOP_DETAILS_MAX
    fragment = mcp.plan_fragment(
        [(-77.05, 38.9), (-77.03, 38.9), (-77.02, 38.9), (-77.0, 38.9)],
        [2],
        "default",
        {"stress": 50, "hills": 0},
        {},
        details={1: LIST, 2: "a via point's", 3: "the end's"},
    )
    # As the page writes it: URLSearchParams' encoding, then planHash.ts's "," and ";"
    # put back bare.
    assert "&sd=1%3AMilk+%26+eggs%0A%3Cb%3EBread%3C%2Fb%3E%0A%232+coffee;+50%25+off&" in fragment
    assert fragment.count("sd=") == 1, "a stop's only: never a via point's or the end's"
    _, _, _, options = mcp.parse_fragment(fragment + "&sd=0%3AStart&sd=9%3APast")
    assert options["stop_details"] == {1: LIST}
    # Past the link's share, the rest are left out.
    full = {i: "Milk\n" * 100 for i in range(1, 9)}
    assert 0 < len(mcp.encode_stop_details(full)) < 8


def test_plan_and_revise_carry_details_into_the_draft_and_its_link(stand_in, tmp_path) -> None:  # noqa: F811
    server = _server(stand_in, tmp_path)
    planned = _call(server, "plan_route", points=THREE, stop_details={"1": LIST}, test=True)
    out = planned["structuredContent"]
    assert _sd(out["link"]) == [f"1:{LIST}"]
    assert out["stop_details"] == {"1": LIST}, "the text as given: data, never markup"
    assert server.drafts.get(out["draft_id"]).plan.details == {1: LIST}
    # Not a stop: the start, the end, a via point, past the points.
    for bad in ({"0": "x"}, {"2": "x"}, {"7": "x"}):
        assert _call(server, "plan_route", points=THREE, stop_details=bad, test=True)["isError"]
    via = _call(server, "plan_route", points=THREE, via_points=[1], stop_details={"1": "x"})
    assert via["isError"]
    # Too long: one past STOP_DETAILS_MAX, or all of them past the link's share.
    long = "x" * (mcp.STOP_DETAILS_MAX + 1)
    assert _call(server, "plan_route", points=THREE, stop_details={"1": long}, test=True)["isError"]

    def revise(draft_id: str, **args) -> dict:
        return _call(server, "revise_route", draft_id=draft_id, **args)

    # Kept through a revision and another ride type; changed; taken away with null.
    kept = revise(out["draft_id"], preset="road-bike")["structuredContent"]
    assert _sd(kept["link"]) == [f"1:{LIST}"]
    changed = revise(kept["draft_id"], stop_details={"1": "4 x 4 min threshold\n3 min easy"})
    assert _sd(changed["structuredContent"]["link"]) == ["1:4 x 4 min threshold\n3 min easy"]
    gone = revise(kept["draft_id"], stop_details={"1": None})["structuredContent"]
    assert _sd(gone["link"]) == [] and "stop_details" not in gone
    # A moved stop leaves its details behind, as its name and icon.
    moved = revise(kept["draft_id"], move_points=[{"index": 1, "to": [-77.001, 38.921]}])
    assert _sd(moved["structuredContent"]["link"]) == []
    # The link opened again (open_link) carries them on.
    opened = _call(server, "open_link", link=out["link"], test=True)["structuredContent"]
    assert _sd(opened["link"]) == [f"1:{LIST}"]


def test_many_lists_past_the_links_share_are_refused_not_dropped(stand_in, tmp_path) -> None:  # noqa: F811
    server = _server(stand_in, tmp_path)
    points = [[-77.00, 38.90 + i * 0.005] for i in range(8)]
    lists = {str(i): "Milk\n" * 99 for i in range(1, 7)}
    answer = _call(server, "plan_route", points=points, stop_details=lists, test=True)
    assert answer["isError"]
    assert "too long for the route's link" in answer["content"][0]["text"]


def test_a_saved_route_keeps_the_details_in_its_link_and_my_routes_opens_them(
    stand_in,  # noqa: F811
    tmp_path,
) -> None:
    tools = mcp.Server(lambda: mcp.Api(stand_in), STATIONS, out_dir=tmp_path, files=False)
    kept: dict[int, dict] = {}

    def save(body: dict) -> dict:
        kept[1] = {"id": 1, **body}
        return {"id": 1, "name": body["name"]}

    tools.api.save = save
    tools.api.saved_routes = lambda: [{"id": 1, "name": kept[1]["name"]}]
    tools.api.saved_route = lambda route_id: kept[route_id]
    first = tools.call("plan_route", {"points": THREE, "stop_details": {"1": LIST}})
    tools.call("save_route", {"draft_id": first["draft_id"], "name": "Errands"})
    saved = urllib.parse.parse_qs(kept[1]["inputs"]["hash"].lstrip("#"))
    assert saved["sd"] == [f"1:{LIST}"]
    assert _sd(tools.call("my_routes", {"route_id": 1})["link"]) == [f"1:{LIST}"]


# The same lists as frontend/src/lib/stopDetails.test.ts: counted as the app counts its link.
AT_CAP = {str(i): "a," * 250 for i in (1, 2, 3, 4)} | {"5": "a," * 180}


def test_a_comma_heavy_list_at_the_cap_is_kept_and_one_more_refused_as_the_app_does() -> None:
    kept = mcp.stop_details_asked(AT_CAP, 7, set(), False)
    parts = mcp.encode_stop_details(kept)
    assert len(parts) == 5
    assert sum(1 + len(part) for part in parts) == mcp.DETAILS_LINK_MAX
    assert "," in parts[0] and "%2C" not in parts[0]
    over = AT_CAP | {"5": "a," * 180 + "a"}
    try:
        mcp.stop_details_asked(over, 7, set(), False)
    except mcp.ToolError as error:
        assert "too long for the route's link" in str(error)
    else:
        raise AssertionError("past the link's share: refused")


def test_a_key_that_is_not_a_plain_number_is_refused_or_ignored() -> None:
    try:
        mcp.stop_details_asked({"²": "Milk"}, 3, set(), False)
    except mcp.ToolError as error:
        assert "not a stop of the route" in str(error)
    else:
        raise AssertionError("² is not a stop")
    assert mcp.decode_stop_details(["²:Milk", "1:Eggs"], 3) == {1: "Eggs"}
    # Nor another script's digit, which Python's int() reads but the app's Number() does not.
    try:
        mcp.stop_details_asked({"\u0661": "Milk"}, 3, set(), False)
    except mcp.ToolError as error:
        assert "not a stop of the route" in str(error)
    else:
        raise AssertionError("an Arabic-Indic 1 is not a stop")
    assert mcp.decode_stop_details(["\u0661:Milk", "1:Eggs"], 3) == {1: "Eggs"}


def test_a_part_is_encoded_as_urlsearchparams_writes_it() -> None:
    assert mcp.stop_details_part("1:a b*~,;é") == "sd=1%3Aa+b*%7E,;%C3%A9"
