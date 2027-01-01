"""Saved settings and saved routes for signed-in riders (v0.7.0 plan, "Discord sign-in on, with
saved settings and routes", items 2 and 3).

The pure checks the API applies before anything is written: the settings document's shape and
size, and a saved route's line, inputs and answer. The models are `core.models.AccountSettings`
and `core.models.SavedRoute`; the endpoints are in `core.api` beside My Go.

Nothing here is shared between accounts, nothing is put in a log, and a route's line is kept as
it was sent: the point of a saved route is that it reopens unchanged.
"""

from __future__ import annotations

import json
import math
import re

from routemaker import coverage

# The settings document: one JSON object of the planning choices the device remembers
# (frontend/src/lib/accountSettings.ts). Only these keys are kept; anything else is refused, so
# the row cannot become a place to keep something the plan did not ask for.
SETTINGS_KEYS = frozenset(
    {
        "v",  # the document's version
        "plan",  # the ride type and dials, as a plan link's fragment with no points
        "water",  # the Water layer's switches
        "climbs",  # the Climbs layer on or off
        "climbsFrom",  # the smallest climb category shown
        "topo",  # contour lines on or off
        "sections",  # which Layers sections' switches were on
        "bikeshare",  # the bikeshare and micromobility service switches
        "favorites",  # the favorite ride types, listed first in the ride type pickers
        # the rider's own named ride types: [{id, name, plan}] (frontend lib/ownRideTypes.ts)
        "own",
        "goOwn",  # which of them Go starts on, or null
        # the rider's saved sets of map layers: [{id, name, layers}] (frontend lib/mapViews.ts)
        "maps",
        # the rider's own default layers by ride type: {"gravel": {"topo": true}} (the same file)
        "rideLayers",
        "weight",  # the rider and bike weight (frontend lib/weight.ts); personal, never logged
        # one riding speed for every ride type, whole mph or null, as kept before "speeds"
        "speed",
        # the rider's riding speed by ride type, null for the ride type's own: {"road-bike": 18}
        "speeds",
        "units",  # the units shown and said: "us" or "metric" (frontend lib/units.ts)
    }
)
SETTINGS_MAX_BYTES = 16 * 1024
SETTINGS_MAX_DEPTH = 4
# A list of short ride type names, each once; room for every ride type and some to come.
FAVORITES_MAX = 32
# The rider's own ride types (frontend lib/ownRideTypes.ts OWN_MAX, OWN_NAME_MAX): a short id, a
# name and the ride type and dials as a plan fragment with no points.
OWN_MAX = 20
OWN_NAME_MAX = 40
OWN_PLAN_MAX = 2048
OWN_ID_RE = re.compile(r"^[a-z0-9]{1,16}$")
# The rider's saved layers (frontend lib/mapViews.ts MAPS_MAX, MAP_NAME_MAX): a short id, a name and
# each layer on or off, by its short key. The keys are the app's: a new layer needs no change here.
MAPS_MAX = 10
MAP_LAYERS_MAX = 40
MAP_LAYER_RE = re.compile(r"^\w{1,24}$", re.ASCII)
# And their own default for a ride type: at most this many, each by its short id.
RIDE_LAYERS_MAX = 32
RIDE_TYPE_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
# The rider and bike weight's total, as the planner takes it (frontend lib/dials.ts
# SYSTEM_WEIGHT_MIN_KG and SYSTEM_WEIGHT_MAX_KG), and its parts' keys.
WEIGHT_MIN_KG = 25
WEIGHT_MAX_KG = 700
WEIGHT_PARTS = ("riderKg", "bikeKg", "cargoKg")
WEIGHT_KEYS = frozenset({"name", "totalKg", "parts", "setAt"})
# The riding speed picker's range, whole mph (frontend lib/ridingSpeed.ts SPEED_MIN_MPH and
# SPEED_MAX_MPH).
SPEED_MIN_MPH = 6
SPEED_MAX_MPH = 30
# A ride type as picked: "cargo", or "bike-transit:ebike" (frontend lib/presets.ts RideId).
SPEED_RIDE_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}(:[a-z]{1,16})?$")
# The units setting's values (frontend lib/units.ts UNITS).
UNITS = ("us", "metric")

# A saved route.
NAME_MAX = 120
# A planned route's line is a few thousand vertices; a long GPX track can be far more. The GPX
# import keeps at most 100,000 points (frontend lib/gpx.ts MAX_GPX_POINTS).
LINE_MAX_POINTS = 100_000
# The whole save, line and answer together. A day's ride with its full answer is a few hundred
# kilobytes; the cap keeps 200 of them per account within reason.
ROUTE_MAX_BYTES = 4 * 1024 * 1024
# A plan's points (the route API's MAX_POINTS, 200 since 2026-11-18) and its link, which carries
# them at about 20 characters each.
INPUT_POINTS_MAX = 200
HASH_MAX = 8192


def _depth(value, level: int = 0) -> int:
    if isinstance(value, dict):
        return max([level + 1, *(_depth(v, level + 1) for v in value.values())])
    if isinstance(value, list):
        return max([level + 1, *(_depth(v, level + 1) for v in value)])
    return level


# A plan's stops in either form: `q=` (the app's links since v0.15.0) or the older `p=`.
PLAN_POINTS_RE = re.compile(r"(^|[#&])[pq]=")
# An own ride type holds a ride type and its sliders only: no points, vias, a drawn line or notes
# (release review of #1385).
OWN_PLAN_PLACES_RE = re.compile(r"(^|[#&])(p|q|via|line|sn|nt)=")


def _own_ok(own) -> bool:
    if not isinstance(own, list) or len(own) > OWN_MAX:
        return False
    ids = set()
    for item in own:
        if not isinstance(item, dict) or set(item) != {"id", "name", "plan"}:
            return False
        ident, name, plan = item["id"], item["name"], item["plan"]
        if not (isinstance(ident, str) and OWN_ID_RE.fullmatch(ident)) or ident in ids:
            return False
        if not (isinstance(name, str) and name.strip() and len(name) <= OWN_NAME_MAX):
            return False
        # The ride type and dials only, as "plan" is: never a route's points.
        if not isinstance(plan, str) or len(plan) > OWN_PLAN_MAX or OWN_PLAN_PLACES_RE.search(plan):
            return False
        ids.add(ident)
    return True


def _layers_ok(layers) -> bool:
    return (
        isinstance(layers, dict)
        and 0 < len(layers) <= MAP_LAYERS_MAX
        and all(MAP_LAYER_RE.fullmatch(k) and isinstance(v, bool) for k, v in layers.items())
    )


def _ride_layers_ok(rides) -> bool:
    return (
        isinstance(rides, dict)
        and len(rides) <= RIDE_LAYERS_MAX
        and all(RIDE_TYPE_RE.fullmatch(k) and _layers_ok(v) for k, v in rides.items())
    )


def _maps_ok(maps) -> bool:
    if not isinstance(maps, list) or len(maps) > MAPS_MAX:
        return False
    ids = set()
    for item in maps:
        if not isinstance(item, dict) or set(item) != {"id", "name", "layers"}:
            return False
        ident, name = item["id"], item["name"]
        if not (isinstance(ident, str) and OWN_ID_RE.fullmatch(ident)) or ident in ids:
            return False
        if not (isinstance(name, str) and name.strip() and len(name) <= OWN_NAME_MAX):
            return False
        if not _layers_ok(item["layers"]):
            return False
        ids.add(ident)
    return True


def settings_problem(data) -> str | None:
    """Why a settings document cannot be kept, or None."""
    if not isinstance(data, dict):
        return "Settings must be an object."
    unknown = sorted(set(data) - SETTINGS_KEYS)
    if unknown:
        return f"Not a setting this planner keeps: {unknown[0]}."
    if _depth(data) > SETTINGS_MAX_DEPTH:
        return "Settings are nested too deeply."
    if len(json.dumps(data, separators=(",", ":"))) > SETTINGS_MAX_BYTES:
        return f"Settings are larger than {SETTINGS_MAX_BYTES // 1024} KB."
    plan = data.get("plan")
    if plan is not None and (
        not isinstance(plan, str) or len(plan) > HASH_MAX or PLAN_POINTS_RE.search(plan)
    ):
        # The ride type and dials only: a plan's points are a route, not a setting.
        return "The saved ride type and dials are not in the expected form."
    favorites = data.get("favorites")
    if favorites is not None and (
        not isinstance(favorites, list)
        or len(favorites) > FAVORITES_MAX
        or not all(isinstance(f, str) and len(f) <= 40 for f in favorites)
        or len(set(favorites)) != len(favorites)
    ):
        return "The favorite ride types are not in the expected form."
    own = data.get("own")
    if own is not None and not _own_ok(own):
        return "Your own ride types are not in the expected form."
    maps = data.get("maps")
    if maps is not None and not _maps_ok(maps):
        return "Your saved layers are not in the expected form."
    ride_layers = data.get("rideLayers")
    if ride_layers is not None and not _ride_layers_ok(ride_layers):
        return "Your ride types' layers are not in the expected form."
    go_own = data.get("goOwn")
    if go_own is not None and not (isinstance(go_own, str) and OWN_ID_RE.fullmatch(go_own)):
        return "Go's own ride type is not in the expected form."
    weight = data.get("weight")
    if weight is not None and not _weight_ok(weight):
        # Never echo the value: the weight is personal.
        return "The saved weight is not in the expected form."
    speeds = data.get("speeds")
    if not _speed_ok(data.get("speed")) or not (speeds is None or _speeds_ok(speeds)):
        return "The saved riding speed is not in the expected form."
    units = data.get("units")
    if units is not None and units not in UNITS:
        return "The saved units are not in the expected form."
    return None


def _speed_ok(speed) -> bool:
    """A riding speed in whole mph, or None for the ride type's own."""
    return speed is None or (
        isinstance(speed, int)
        and not isinstance(speed, bool)
        and SPEED_MIN_MPH <= speed <= SPEED_MAX_MPH
    )


def _speeds_ok(speeds) -> bool:
    return (
        isinstance(speeds, dict)
        and len(speeds) <= RIDE_LAYERS_MAX
        and all(SPEED_RIDE_RE.fullmatch(k) and _speed_ok(v) for k, v in speeds.items())
    )


def _weight_ok(weight) -> bool:
    if not isinstance(weight, dict) or set(weight) - WEIGHT_KEYS:
        return False
    total = weight.get("totalKg")
    if not _finite(total) or not WEIGHT_MIN_KG <= total <= WEIGHT_MAX_KG:
        return False
    name = weight.get("name")
    if name is not None and (not isinstance(name, str) or len(name) > NAME_MAX):
        return False
    set_at = weight.get("setAt")
    if set_at is not None and not _finite(set_at):
        return False
    parts = weight.get("parts")
    if parts is not None and (
        not isinstance(parts, dict)
        or set(parts) != set(WEIGHT_PARTS)
        or not all(_finite(parts[k]) and 0 <= parts[k] <= WEIGHT_MAX_KG for k in WEIGHT_PARTS)
    ):
        return False
    return True


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _inside(lon: float, lat: float) -> bool:
    return coverage.inside(lon, lat)


def clean_tags(tags) -> tuple[list[str] | None, str | None]:
    """A saved route's tags as kept (core.models.SavedRoute.tags): each trimmed, with runs of
    spaces made one, the same tag twice (by case) kept once as first written, empty ones dropped.
    (tags, None), or (None, why) for a list that is not one."""
    from .models import SavedRoute

    if not isinstance(tags, list):
        return None, "Send the tags as a list of words."
    out: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        if not isinstance(tag, str):
            return None, "Each tag is a word or a few."
        tag = " ".join(tag.split())
        if not tag:
            continue
        if len(tag) > SavedRoute.TAG_MAX:
            return None, f"Keep each tag to {SavedRoute.TAG_MAX} characters."
        if tag.casefold() in seen:
            continue
        seen.add(tag.casefold())
        out.append(tag)
    if len(out) > SavedRoute.TAGS_MAX:
        return None, f"A route keeps at most {SavedRoute.TAGS_MAX} tags."
    return out, None


def line_problem(line) -> str | None:
    """Why a line cannot be kept, or None. A vertex is [lon, lat] or [lon, lat, elevation]."""
    if not isinstance(line, list) or len(line) < 2:
        return "A saved route needs a line of at least two points."
    if len(line) > LINE_MAX_POINTS:
        return f"The line has more than {LINE_MAX_POINTS:,} points."
    for vertex in line:
        if not isinstance(vertex, list) or len(vertex) not in (2, 3):
            return "Each point of the line is [longitude, latitude] or with an elevation."
        if not all(_finite(v) for v in vertex):
            return "The line has a point that is not a number."
        lon, lat = vertex[0], vertex[1]
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            return "The line has a point off the globe."
    # The line is kept verbatim, so a GPX track may run outside the map's area; at least part of
    # it must be inside, or it is not a route this planner can reopen.
    if not any(_inside(v[0], v[1]) for v in line):
        return "The line is outside the area this map covers."
    return None


def inputs_problem(inputs) -> str | None:
    """Why a route's plan inputs cannot be kept, or None."""
    if not isinstance(inputs, dict):
        return "The plan's inputs must be an object."
    if set(inputs) - {"hash", "points", "preset", "dials"}:
        return "The plan's inputs hold something unexpected."
    hash_ = inputs.get("hash", "")
    if not isinstance(hash_, str) or len(hash_) > HASH_MAX:
        return "The plan's link is not in the expected form."
    points = inputs.get("points", [])
    if not isinstance(points, list) or len(points) > INPUT_POINTS_MAX:
        return f"A plan has at most {INPUT_POINTS_MAX} points."
    for p in points:
        if not (isinstance(p, list) and len(p) == 2 and all(_finite(v) for v in p)):
            return "Each of the plan's points is [longitude, latitude]."
    preset = inputs.get("preset", "")
    if not isinstance(preset, str) or len(preset) > 32:
        return "The plan's ride type is not in the expected form."
    dials = inputs.get("dials", {})
    if not isinstance(dials, dict) or len(json.dumps(dials)) > 4096:
        return "The plan's dials are not in the expected form."
    return None


# Saved-route versions (core.models.SavedRouteVersion): what changed from one version to the
# next, in a phrase. Read from the plan's inputs and the distance only, so the list never reads
# a line or an answer.
def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def change_phrase(older: dict, newer: dict) -> str:
    """What changed from `older` to `newer` (each with source, distance_m and inputs), in a
    phrase: "Stop added", "Ride type changed, start moved", "Line changed"."""
    if older.get("source") != newer.get("source"):
        return "From a GPX file" if newer.get("source") == "gpx" else "Planned in RouteMaker"
    if bool(older.get("fixed")) != bool(newer.get("fixed")):
        # A fixed route (the owner, 2026-11-10) or one by its via points again: said first.
        return "Made a fixed route" if newer.get("fixed") else "Back to via points"
    a = older.get("inputs") or {}
    b = newer.get("inputs") or {}
    parts: list[str] = []
    if a.get("preset") != b.get("preset"):
        parts.append("ride type changed")
    pa, pb = a.get("points") or [], b.get("points") or []
    if pa != pb:
        if len(pb) > len(pa):
            parts.append(_plural(len(pb) - len(pa), "stop added", "stops added"))
        elif len(pb) < len(pa):
            parts.append(_plural(len(pa) - len(pb), "stop removed", "stops removed"))
        elif pa[:1] != pb[:1]:
            parts.append("start moved")
        elif pa[-1:] != pb[-1:]:
            parts.append("end moved")
        else:
            parts.append("stops moved")
    elif a.get("dials") != b.get("dials"):
        parts.append("settings changed")
    if not parts:
        same = abs((older.get("distance_m") or 0) - (newer.get("distance_m") or 0)) < 1
        parts.append("same plan" if same else "line changed")
    phrase = ", ".join(parts[:2])
    return phrase[:1].upper() + phrase[1:]
