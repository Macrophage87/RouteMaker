"""Every plan setting survives everything the connector and the site carry a plan by. The plans
(tests/data/full_plans.json, every setting off its default) are the ones the page's own test sends
through its link, files and requests (frontend/src/planCarriers.test.tsx), whose requests are held
here to what the API takes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_connector import call, planner, tokens_for
from test_mcp_server import straight_answer

from core import api, connector
from core.models import ConnectorGrant

FILE = json.loads((Path(__file__).parent / "data" / "full_plans.json").read_text())
PLANS = {plan["preset"]: plan for plan in FILE["plans"]}
FIXTURES = (planner,)

# RouteIn's fields that are no setting of a plan, by why. Any other has to be in a plan of the file.
NOT_A_SETTING = {
    "how the answer is made": "confirm_long quick candidates corridors options lang"
    " debug_junctions debug_timing",
    "a ride's re-plan": "blocked_lines left_line heading ride_replan dirt_ridden ahead_only"
    " dirt_closed mtb_done",
    "an opened file's line": "follow follow_exact",
    "kept on the device, for every plan": "run_pace_kmh avoid_stairs",
    "retired": "avoid_gravel",
}
# The page's alone: no tool of the connector takes them and no link has them.
PAGE_ONLY = (
    "closure_bypass closures_now barrier_avoid ice pickup_station dropoff_station novice_hop"
)
# For one trip, or private: a link, a saved route and a shared one have none of them.
TRIP_ONLY = f"{PAGE_ONLY} depart_at system_weight_kg cycling_speed_kmh transit_option"
LINKED = ("a page's link", "a saved route", "a short link")
# What a carrier leaves out on purpose, by why ("setting on ride type": there alone). A row that is
# no longer true fails, as a loss with no row does.
DROPPED = {
    **{carrier: {"this trip's, or private": TRIP_ONLY} for carrier in LINKED},
    "a new ride type": {
        "the page's alone, never in a draft": PAGE_ONLY,
        "the old ride type's own, as the page has it": "stress hills carrying assist bike ending"
        " mtb_preferred ride_size target_distance_m novice_legs transit_option",
        "Mountain Bike's own level": "mtb_level on mountain-bike",
    },
}
# Losses nobody decided on. Fixed, a row has to go; decided, it moves to DROPPED.
KNOWN = {
    **{
        carrier: {
            "a link's are neither read nor written": "out_and_back party",
            "a link of one point is refused": "plan on rebalance",
        }
        for carrier in LINKED
    },
    "a new ride type": {"the rider's, as the pace it keeps is": "depart_at system_weight_kg"}
    | {"the loop and the share bike stay, these go": "out_and_back party"},
    "an alternative": {"its draft gets the stops' details and icons alone": "names"},
    "the page's requests": {
        "asked as Default with a transit ride's fields, which the API refuses": "nearest on"
        " bikeshare-transit"
    },
}
EVERY_DRAFT = {"the draft store does not keep them": "details"}


def wanted(plan: dict) -> dict:
    labels = {k: plan[k] for k in ("names", "icons", "details", "notes") if k in plan}
    return {**{k: v for k, v in plan["request"].items() if k != "preset"}, **labels}


class Refused(Exception):
    """A tool's error answer."""


class Connector:
    """The connector over HTTP, its drafts in the database, and the draft store beside it."""

    def __init__(self):
        user, tokens, _client = tokens_for()
        self.token = tokens["access_token"]
        self.store = connector.DatabaseDrafts(user, ConnectorGrant.objects.get(user=user))
        self.module = connector.mcp_module()

    def tool(self, tool: str, /, **args) -> dict:
        result = call(self.token, tool, args)
        if result["isError"]:
            raise Refused(result["content"][0]["text"])
        return result["structuredContent"]

    def draft(self, tool: str, /, **args) -> str:
        return self.tool(tool, **args)["draft_id"]

    def put(self, plan: dict) -> str:
        """The plan as a draft, its options what the request holds and the link's labels."""
        sent = plan["request"]
        labels = {k: {int(i): v for i, v in plan.get(k, {}).items()} for k in ("names", "details")}
        notes = [
            {"kind": n["kind"], "lon": n["at"][0], "lat": n["at"][1], "text": n["text"]}
            for n in plan.get("notes", [])
        ]
        own = ("points", "preset", "via_points")
        options = {k: v for k, v in sent.items() if k not in own} | {
            "stop_icons": {int(i): v for i, v in plan.get("icons", {}).items()} or None,
            "route_notes": notes or None,
            "stop_names": labels["names"] or None,
            "stop_details": labels["details"] or None,
        }
        points = [tuple(p) for p in sent["points"]]
        vias = sent.get("via_points", [])
        made = self.module.Plan(points, vias, plan["preset"], answer(sent), None, sent, **labels)
        return self.store.put(self.module.Draft(made, options, None, "x"))

    def read(self, draft_id: str) -> dict:
        """What a draft would be planned with next, and its labels."""
        draft = self.store.get(draft_id)
        plan, options = draft.plan, draft.options
        body = self.module.request_body(plan.points, plan.vias, plan.preset, options)
        text = {"names": plan.names, "details": plan.details, "icons": options.get("stop_icons")}
        notes = [
            {"at": [n["lon"], n["lat"]], "kind": n["kind"], "text": n["text"]}
            for n in options.get("route_notes") or []
        ]
        labels = {k: {str(i): v for i, v in (found or {}).items()} for k, found in text.items()}
        return {**body, **labels, "notes": notes}


def answer(body: dict) -> dict:
    """The planner's stand-in: a straight line, its dials the request's own, so this does not see
    the API echoing one wrongly. A Rebalance Ride's one point goes to a dock beside it."""
    lon, lat = body["points"][0]
    points = body["points"] if len(body["points"]) > 1 else [[lon, lat], [lon, lat + 0.01]]
    echo = {"stress": 70, "hills": 0, "when": "weekend", "carrying": None, "assist": False}
    echo |= {k: body[k] for k in FILE["answered"] if k in body}
    dials = api.DialsOut(**echo).model_dump()
    found = {**straight_answer({**body, "points": points}), "dials": dials}
    return {**found, "candidates": [{**found, "rank": 2}] if body.get("candidates") else None}


def saved(site: Connector, plan: dict) -> str:
    kept = site.tool("save_route", draft_id=site.put(plan), name=plan["preset"])
    return site.draft("my_routes", route_id=kept["saved"]["id"])


def shared(site: Connector, plan: dict) -> str:
    link = site.tool("revise_route", draft_id=site.put(plan), name="x")["link"]
    return site.draft("open_link", link=link.split("#")[0])


def alternative(site: Connector, plan: dict) -> str:
    out = site.tool("revise_route", draft_id=site.put(plan), alternatives=True)
    return out["alternatives"]["routes"][0]["draft_id"]


def revised(site: Connector, plan: dict, **change) -> str:
    return site.draft("revise_route", draft_id=site.put(plan), **change)


# The ride type each changes to, near its own. A Rebalance Ride's one point is no other's plan.
NEXT = {"mountain-bike": "gravel", "cargo": "tandem", "trailmaxxing": "default"}
NEXT |= {"mass-ride": "group-ride", "bikeshare": "bikeshare-transit"}
NEXT |= {"bikeshare-transit": "bike-transit"}

CARRIERS = {
    "a page's link": lambda site, plan: site.draft("open_link", link="https://x/" + plan["link"]),
    "the draft store": Connector.put,
    "revise": lambda site, plan: revised(site, plan, name="x"),
    "a new ride type": lambda site, plan: revised(site, plan, preset=NEXT[plan["preset"]]),
    "an alternative": alternative,
    "a saved route": saved,
    "a short link": shared,
}


def check(carrier: str, had: dict, lost: dict, known: dict) -> None:
    """Fails unless what was lost is exactly what the two lists say."""
    found = {k for k in lost if lost[k] == had[k]}
    found |= {f"{k} on {preset}" for k in lost if lost[k] != had[k] for preset in lost[k]}
    rows = [*DROPPED.get(carrier, {}).values(), *known.values()]
    listed = {name for row in rows for name in ([row] if " on " in row else row.split())}
    news = sorted(found - listed)
    assert not news, f"{carrier} loses {news}: carry them, or say in DROPPED why not"
    # A setting only a refused plan has was not tried at all.
    stale = sorted(row for row in listed - found if row.split(" on ")[0] in had)
    assert not stale, f"{carrier} carries {stale} now: take their rows out"


@pytest.mark.django_db
@pytest.mark.parametrize("carrier", CARRIERS)
def test_every_setting_comes_back(carrier, planner, monkeypatch) -> None:
    monkeypatch.setattr(connector.InProcessApi, "route", lambda self, body, *_: answer(body))
    site = Connector()
    had, lost = {}, {}
    for preset, plan in PLANS.items():
        if carrier == "a new ride type" and preset not in NEXT:
            continue
        had.setdefault("plan", []).append(preset)
        try:
            got = site.read(CARRIERS[carrier](site, plan))
        except Refused as refused:
            print(f"{carrier}, {preset}: {refused}")
            lost.setdefault("plan", []).append(preset)
            continue
        for key, value in wanted(plan).items():
            had.setdefault(key, []).append(preset)
            if got.get(key) != value:
                lost.setdefault(key, []).append(preset)
    check(carrier, had, lost, KNOWN.get(carrier, {}) | EVERY_DRAFT)


def test_the_plans_have_every_setting_and_the_api_takes_the_page_s_requests(monkeypatch) -> None:
    # The file's start time is a fixed day, and the API takes one within a year of now.
    monkeypatch.setattr(api, "near_now", lambda value: value)
    outside = " ".join(NOT_A_SETTING.values()).split()
    asked = {key for plan in PLANS.values() for key in plan["request"]}
    missing = set(api.RouteIn.model_fields) - asked - set(outside)
    assert not missing, (
        f"{missing}: add it to a plan in tests/data/full_plans.json (or to NOT_A_SETTING)"
    )
    assert set(FILE["answered"]) == set(api.DialsOut.model_fields), "the file's `answered`"
    bodies = {"request": api.RouteIn, "nearest": api.NearestIn, "loop": api.LoopShapesIn}
    had, lost = {}, {}
    for preset, plan in PLANS.items():
        for name, schema in bodies.items():
            if name not in plan:
                continue
            had.setdefault(name, []).append(preset)
            try:
                schema(**plan[name])
            except ValueError as refused:
                print(f"{name}, {preset}: {refused}")
                lost.setdefault(name, []).append(preset)
    check("the page's requests", had, lost, KNOWN["the page's requests"])
