"""One route from a very long trip's stretches (`core.long_trips`), each the planner's own finished
answer: the same shape, so Save, GPX, the cue sheet and Ride read it as any route.

Totals are added up. What is placed along the route is moved to the joined line's own metres, each
stretch by its own scale: a stretch's marks are measured by the router and the line by its points,
and over hundreds of miles the two would drift apart. Words that say a place ("At 1.1 mi (1.8 km)")
are written again for the new one.

What a stretch says of its own search (the calm search, its detour, its routes to choose from) is
left out: it is not true of the whole."""

from __future__ import annotations

import functools
import json
import math
import re
from collections.abc import Callable, Iterable, Sequence
from itertools import accumulate

from routemaker import bends, describe, lang, profile
from routemaker.geo import haversine_lonlat as metres_between

from . import accounts

METRES_PER_MILE = describe.METRES_PER_MILE
# The most a trip's save may be, under `accounts.ROUTE_MAX_BYTES` with room for its name and plan.
# A save holds the line twice, in the answer and beside it.
SAVE_MAX_BYTES = 3_800_000
# What is done to a trip too large to save, one thing more each time, the least first: the
# directions' and the spans' empty fields left out, the line to `decimals` of a degree, the chart's
# samples about `sample_m` apart, points left out that are within `off_m` of the line, and the
# overview of the directions left out (the page shows the whole directions where there is none).
SMALLER = (
    {"bare": True},
    {"decimals": 5},
    {"sample_m": 100},
    {"off_m": 0.5},
    {"overview": False},
    {"off_m": 2.0},
)

SUMMED = ("duration_s", "junction_delay_s", "climb_m", "descent_m", "unrated_m", "unread_m")
SUMMED_BY_KEY = ("stress_m", "facility_m")
# Lists placed along the route, as its stretches are traced.
PLACED = (
    "stress_spans",
    "intersections",
    "road_hazards",
    "scenic_roads",
    "trail_levels",
    "trail_blazes",
    "steep_grades",
)
MARKS = ("from_m", "to_m", "m", "at_m")
# The entries of the description whose words say where they are.
SAYS_WHERE = ("junction", "walk", "avoid", "climb")
STATUS_RANK = ("current", "stale", "unavailable")

Move = Callable[[float], float]


def join(parts: Sequence[dict], nights: Sequence[bool]) -> dict:
    """The stretches `parts`, in order, as one route, small enough to save. `nights` says of each
    place two of them meet whether it is a night stop, which the route then stops at; the rest are
    not told to the rider. In the language in force (`lang.speaking`), which must be the parts'."""
    how: dict = {}
    out = _join(parts, nights)
    for more in SMALLER:
        if fits(out):
            break
        how |= more
        out = _join(parts, nights, **how)
    return out


def fits(answer: dict) -> bool:
    """Whether My routes takes the route (`api._add_saved_route`)."""
    line = answer["geometry"]["coordinates"]
    body = json.dumps({"line": line, "answer": answer}, separators=(",", ":"), ensure_ascii=False)
    return len(line) <= accounts.LINE_MAX_POINTS and len(body.encode()) <= SAVE_MAX_BYTES


def _join(
    parts, nights, *, bare=False, decimals=None, sample_m=None, off_m=None, overview=True
) -> dict:
    line, ends = _line(parts, decimals, off_m)
    along = list(
        accumulate((metres_between(a, b) for a, b in zip(line, line[1:], strict=False)), initial=0)
    )
    distance_m = sum(p["distance_m"] for p in parts)
    scale = distance_m / along[-1] if along[-1] else 1.0
    begins = [along[i] * scale for i in (0, *ends[:-1])]
    lengths = [along[i] * scale - a for i, a in zip(ends, begins, strict=True)]
    # The stretches' moves, by the length each list of theirs is measured on.
    traced = [
        _move(a, m, _last(p.get("stress_spans")) or p["distance_m"])
        for p, a, m in zip(parts, begins, lengths, strict=True)
    ]
    routed = [_move(a, m, p["distance_m"]) for p, a, m in zip(parts, begins, lengths, strict=True)]
    # The stretch each of the rider's own points ends: the night stops, then the end.
    stops = [n for n, night in enumerate(nights) if night] + [len(parts) - 1]
    first, last = parts[0], parts[-1]
    out = {
        "preset": first["preset"],
        "variant": first["variant"],
        "dials": first["dials"],
        "geometry": {"type": "LineString", "coordinates": line},
        "distance_m": distance_m,
        **{key: sum(p.get(key) or 0.0 for p in parts) for key in SUMMED},
        **{key: _sum_by_key(p[key] for p in parts) for key in SUMMED_BY_KEY},
        "stress_adjustments": _adjustments(parts),
        "attribution": list(dict.fromkeys(a for p in parts for a in p["attribution"])),
        "dirt_trails": any(p.get("dirt_trails") for p in parts),
        "graph_fallback_from": next(
            filter(None, (p.get("graph_fallback_from") for p in parts)), None
        ),
        "leg_ends": [ends[n] for n in stops],
        "leg_arrival_sides": [parts[n].get("arrival_side") for n in stops],
        "arrival_side": last.get("arrival_side"),
        "time_marks": _time_marks(parts, begins, lengths, distance_m),
        "profile": _profile(parts, begins, lengths, sample_m),
        "avoid_junctions": _placed(parts, "avoid_junctions", routed) or [],
        "avoid_notice": " ".join(
            dict.fromkeys(p["avoid_notice"] for p in parts if p.get("avoid_notice"))
        )
        or None,
        "ferries": _ferries(parts),
        "barriers": _barriers(parts, traced),
        "work_zones": _work_zones(parts, routed),
        "novice": _novice(parts, traced),
        "held_busy": _held_busy(parts),
        "winter_reports": _worst(
            [p.get("winter_reports") for p in parts], (None, "possible", "likely")
        ),
        **_points(parts, stops),
        **_walks(first, last, distance_m, sum(p["duration_s"] for p in parts)),
        # Required of a route, and not true of the whole.
        "hills_seek": None,
        "hills_avoid": None,
        "calm_search": None,
        "detour": None,
    }
    for key in PLACED:
        out[key] = _placed(parts, key, traced)
    for key in ("description", "description_overview"):
        out[key] = _description(parts, key, begins, lengths, set(stops[:-1]))
    if not overview:
        out["description_overview"] = None
    if bare:
        _leave_out_empty(out)
    return out


def _leave_out_empty(out: dict) -> None:
    """Take out the empty fields an answer may leave out of its longest lists."""
    from .api import DescriptionEntryOut, DescriptionTurnOut, StressSpanOut

    def kept(row: dict, schema) -> dict:
        fields = schema.model_fields
        return {k: v for k, v in row.items() if v is not None or fields[k].is_required()}

    out["stress_spans"] = [kept(span, StressSpanOut) for span in out["stress_spans"]]
    for key in ("description", "description_overview"):
        if out[key] is None:
            continue
        out[key] = [kept(entry, DescriptionEntryOut) for entry in out[key]]
        for entry in out[key]:
            if entry["turn"] is not None:
                entry["turn"] = kept(entry["turn"], DescriptionTurnOut)


# --- The line, and places along it -------------------------------------------------------------


def _line(parts, decimals, off_m) -> tuple[list[list[float]], list[int]]:
    """The joined line, and where on it each stretch ends."""
    line: list[list[float]] = []
    ends = []
    for part in parts:
        points = part["geometry"]["coordinates"]
        if off_m is not None:
            shrink = math.cos(math.radians(points[0][1])) * 111_320.0
            plane = [(p[0] * shrink, p[1] * 110_540.0) for p in points]
            points = [points[i] for i in bends.simplify(plane, 0, len(plane) - 1, off_m)]
        for point in points:
            point = [float(v) if decimals is None else round(v, decimals) for v in point[:2]]
            if not line or point != line[-1]:
                line.append(point)
        ends.append(len(line) - 1)
    return line, ends


def _last(entries: Sequence[dict] | None) -> float:
    return max((e["to_m"] for e in entries or ()), default=0)


def _move(begin: float, length: float, measured: float) -> Move:
    """A stretch's own metres (0 to `measured`) as the joined route's."""
    scale = length / measured if measured else 1.0
    return lambda m: begin + min(max(m, 0), measured) * scale


def _moved(row: dict, move: Move) -> dict:
    row = dict(row)
    for key in MARKS:
        if row.get(key) is not None:
            row[key] = round(move(row[key]))
    return row


def _placed(parts, key: str, moves: Sequence[Move]) -> list[dict] | None:
    """A list placed along the route; None where no stretch has it. Where only one could not be
    read for it, the others' stay: no warning is dropped. Two spans alike but for their place that
    meet at a cut are one."""
    if all(p.get(key) is None for p in parts):
        return None
    out: list[dict] = []
    for part, move in zip(parts, moves, strict=True):
        for n, row in enumerate(part.get(key) or ()):
            row = _moved(row, move)
            if n == 0 and out and "to_m" in row and _touch(out[-1], row) and _alike(out[-1], row):
                out[-1]["to_m"] = row["to_m"]
            else:
                out.append(row)
    return out


def _touch(before: dict, after: dict) -> bool:
    return after["from_m"] - before["to_m"] <= 1


def _alike(a: dict, b: dict) -> bool:
    return all(a.get(k) == b.get(k) for k in a.keys() | b.keys() if k not in ("from_m", "to_m"))


def _time_marks(parts, begins, lengths, distance_m) -> list[list[float]] | None:
    if not any(p.get("time_marks") for p in parts):
        return None
    out: list[list[float]] = []
    before_s = 0.0
    for part, begin, length in zip(parts, begins, lengths, strict=True):
        marks = part.get("time_marks") or [[0.0, 0.0], [1.0, part["duration_s"]]]
        # A plan's marks may end up to a minute past its duration, and the page scales them to it
        # (navigate.ts `timelineOf`). Here each stretch's are: or the clock goes back at a cut.
        scale = part["duration_s"] / marks[-1][1] if marks[-1][1] else 1.0
        for share, seconds in marks:
            at_s = before_s + seconds * scale
            mark = [round((begin + share * length) / distance_m, 7), round(at_s, 1)]
            if not out or mark != out[-1]:
                out.append(mark)
        before_s += part["duration_s"]
    return out


def _profile(parts, begins, lengths, sample_m) -> dict | None:
    """The chart's samples, one joint two samples at one place as between legs. A stretch with no
    heights is a gap."""
    found = [p.get("profile") for p in parts]
    if not any(found):
        return None
    out: dict = {
        "interval_m": next(p["interval_m"] for p in found if p),
        "m": [],
        "elevation_m": [],
        "grade_pct": [],
        "climbs": [],
    }
    calms = [p.get("calm") if p else None for p in found]
    ratio: list = []
    steps: list = []
    points: list = []
    for part, calm, begin, length in zip(found, calms, begins, lengths, strict=True):
        if part is None:
            part = {"m": [0, 1], "elevation_m": [None] * 2, "grade_pct": [None] * 2, "climbs": []}
        move = _move(begin, length, part["m"][-1] if part["m"] else 0)
        out["m"] += [round(move(m)) for m in part["m"]]
        out["elevation_m"] += part["elevation_m"]
        out["grade_pct"] += part["grade_pct"]
        out["climbs"] += [_moved(climb, move) for climb in part["climbs"]]
        if calm is not None:
            ratio += calm["ratio"]
            steps += [_moved(step, move) for step in calm["steps"]]
            points += [_moved(point, move) for point in calm["points"]]
    if all(calms):
        out["calm"] = {
            **calms[0],
            "ratio": ratio,
            "steps": steps,
            "points": points,
            "total_calm_m": sum(c["total_calm_m"] for c in calms),
            "rated_m": sum(c["rated_m"] for c in calms),
            "junctions_counted": all(c["junctions_counted"] for c in calms),
            "estimate": any(c["estimate"] for c in calms),
        }
    if sample_m is not None:
        most = max(int(sum(lengths) / sample_m), 2)
        kept = profile.thin(out["elevation_m"], out["grade_pct"], limit=most)
        for row, keys in ((out, ("m", "elevation_m", "grade_pct")), (out.get("calm"), ("ratio",))):
            for key in keys if row else ():
                row[key] = [row[key][i] for i in kept]
    return out


# --- The directions ----------------------------------------------------------------------------


@functools.lru_cache
def _range_words(language: str) -> re.Pattern:
    """What `describe.range_words` writes, in the language in force (`language`)."""
    shown = (
        lang.t("{mi} mi ({km} km), for {ft} ft ({m} m)", mi="#", km="#", ft="#", m="#"),
        lang.t("{mi} to {mi_end} mi ({km} to {km_end} km)", mi="#", mi_end="#", km="#", km_end="#"),
    )
    return re.compile("|".join(re.escape(s).replace(r"\#", r"[\d.]+") for s in shown))


# What `describe.point_words` writes.
POINT_WORDS = re.compile(r"[\d.]+ mi \([\d.]+ km\)")


def _said_again(kind: str, text: str | None, begin: float, end: float) -> str | None:
    """A sentence of the directions, its place now `begin` to `end`."""
    if text is None:
        return None
    if kind == "stretch":
        return _range_words(lang.language()).sub(
            lambda _: describe.range_words(begin, end), text, count=1
        )
    if kind in SAYS_WHERE:
        places = list(POINT_WORDS.finditer(text))
        if kind == "climb" and len(places) > 1:
            # "At 3.2 mi (5.1 km): ..., to the summit at 4.0 mi (6.4 km)."
            a, b = places[-1].span()
            text = text[:a] + describe.point_words(end) + text[b:]
        if places:
            a, b = places[0].span()
            text = text[:a] + describe.point_words(begin) + text[b:]
    return text


def _entry_at(entry: dict, begin: float, end: float) -> dict:
    return {
        **entry,
        "from_m": round(begin),
        "to_m": round(end),
        "from_mi": round(begin / METRES_PER_MILE, 2),
        "to_mi": round(end / METRES_PER_MILE, 2),
        "text": _said_again(entry["kind"], entry["text"], begin, end),
        "text_lanes_hidden": _said_again(entry["kind"], entry.get("text_lanes_hidden"), begin, end),
    }


def _description(parts, key: str, begins, lengths, nights: set[int]) -> list[dict] | None:
    """The directions, in order: a street ridden across a cut is one entry, a night stop is a stop,
    and a closure feed's line at the top is said once."""
    if all(p.get(key) is None for p in parts):
        return None
    top: list[dict] = []
    out: list[dict] = []
    stop = 0
    for n, (part, begin, length) in enumerate(zip(parts, begins, lengths, strict=True)):
        entries = part.get(key)
        if entries is None:
            entries = [_no_details(part["distance_m"])]
        move = _move(begin, length, _last(entries) or part["distance_m"])
        # The stretch ridden into the cut, which the first one after it may carry on.
        before = next((e for e in reversed(out) if e["kind"] == "stretch"), None)
        if n - 1 in nights:
            stop += 1
            out.append(describe._point_entry(stop, begin, frozenset()))
            before = None
        begun = False
        for entry in entries:
            if entry["kind"] == "workzone" and entry["severity"] is None and not entry["to_m"]:
                if all(entry["text"] != said["text"] for said in top):
                    top.append(entry)
                continue
            entry = _entry_at(entry, move(entry["from_m"]), move(entry["to_m"]))
            if entry.get("crossings"):
                entry["crossings"] = [_moved(c, move) for c in entry["crossings"]]
            if entry["kind"] == "stretch" and not begun:
                begun = True
                if before is not None and _carries_on(before, entry):
                    _carry_on(before, entry)
                    continue
            out.append(entry)
    return top + out


def _no_details(length_m: float) -> dict:
    """The entry for a stretch whose directions could not be written."""
    said = lang.t(f"no street details for this part of the route, {describe.UNRATED_WORDS}.")
    text = f"{describe.range_words(0, length_m)}: {said}"
    return describe._entry("stretch", 0, length_m, text)


def _carries_on(before: dict, entry: dict) -> bool:
    """Whether a stretch is the one before it, cut: the same street and stress, and no more said of
    it than that (an overview's may go on to other streets)."""
    words = entry["text"].partition(": ")[2].casefold()
    return (
        entry["turn"] is None
        and all(
            before.get(k) == entry.get(k)
            for k in ("street", "tier", "facility", "surface", "blaze", "sidewalk")
        )
        and before["text"].casefold().endswith(words)
    )


def _carry_on(before: dict, entry: dict) -> None:
    for key in (
        "bridge_m",
        "sidewalk_m",
        "crossing_stubs",
        "surface_unmapped_m",
        "natural_trail_m",
    ):
        if entry.get(key):
            before[key] = (before.get(key) or 0) + entry[key]
    if entry.get("crossings"):
        before["crossings"] = [*(before.get("crossings") or ()), *entry["crossings"]]
    before.update(_entry_at(before, before["from_m"], entry["to_m"]))


# --- Totals and warnings -----------------------------------------------------------------------


def _sum_by_key(rows: Iterable[dict]) -> dict:
    out: dict = {}
    for row in rows:
        for key, value in row.items():
            out[key] = out.get(key, 0) + (value or 0)
    return out


def _worst(found: Sequence, order: Sequence):
    return max(found, key=order.index)


def _adjustments(parts) -> list[dict]:
    out: dict = {}
    for part in parts:
        for row in part["stress_adjustments"]:
            key = (row.get("adjustment_id", row.get("id")), row["tier"], row.get("direction"))
            if key in out:
                out[key]["length_m"] += row["length_m"]
            else:
                out[key] = dict(row)
    return list(out.values())


def _ferries(parts) -> dict | None:
    found = [p["ferries"] for p in parts if p.get("ferries")]
    if not found:
        return None
    return {
        "count": sum(f["count"] for f in found),
        "distance_m": sum(f["distance_m"] for f in found),
        "needed": any(f["needed"] for f in found),
        "left_out": any(f["left_out"] for f in found),
        "seasonal": list({s["name"]: s for f in found for s in f.get("seasonal") or []}.values()),
    }


def _barriers(parts, moves) -> dict | None:
    found = [
        (p["barriers"], move) for p, move in zip(parts, moves, strict=True) if p.get("barriers")
    ]
    if not found:
        return None
    return {
        "data": len(found) == len(parts) and all(b["data"] for b, _ in found),
        "built": found[0][0].get("built"),
        "counts": _sum_by_key(b["counts"] for b, _ in found),
        "impassable": sum(b["impassable"] for b, _ in found),
        "unmapped_width": sum(b["unmapped_width"] for b, _ in found),
        "items": [_moved(item, move) for b, move in found for item in b["items"]],
    }


def _work_zones(parts, moves) -> dict | None:
    """The closures read for each stretch; one that two stretches pass is listed once, over both."""
    found = [
        (p["work_zones"], move) for p, move in zip(parts, moves, strict=True) if p.get("work_zones")
    ]
    if not found:
        return None
    status: dict[str, str] = {}
    for zones, _ in found:
        for source, said in zones["status"].items():
            status[source] = _worst([status.get(source, said), said], STATUS_RANK)
    return {
        **found[0][0],
        "on_route": _once(
            (_moved(z, move) for zones, move in found for z in zones["on_route"]), True
        ),
        "closures": _once((_moved(z, move) for zones, move in found for z in zones["closures"])),
        "notices": _once((n for zones, _ in found for n in zones["notices"])),
        "routed_round": sum(zones["routed_round"] for zones, _ in found),
        "status": status,
        "stale": sorted({s for zones, _ in found for s in zones["stale"]}),
        "unchecked": " ".join(
            dict.fromkeys(zones["unchecked"] for zones, _ in found if zones["unchecked"])
        )
        or None,
        "sources": list(dict.fromkeys(s for zones, _ in found for s in zones["sources"])),
    }


def _once(rows: Iterable[dict], passes: bool = False) -> list[dict]:
    """The rows, each `id` once, over every stretch it is on across a cut; `passes`: once for each
    time the route comes to it."""
    out: list[dict] = []
    kept: dict[str, int] = {}
    for row in rows:
        at = kept.get(row["id"])
        placed = row.get("from_m") is not None
        if at is None:
            pass
        elif placed and out[at].get("from_m") is None:
            out[at] = row
            continue
        elif placed and _touch(out[at], row):
            out[at] = {**out[at], "to_m": row["to_m"]}
            continue
        elif not passes:
            continue
        kept[row["id"]] = len(out)
        out.append(row)
    return out


def _novice(parts, moves) -> dict | None:
    """Calm's reading of the busy road left."""
    found = [(p["novice"], move) for p, move in zip(parts, moves, strict=True) if p.get("novice")]
    if not found:
        return None
    return {
        "busy_m": sum(n["busy_m"] for n, _ in found),
        "busiest": max(
            (n["busiest"] for n, _ in found if n.get("busiest")),
            key=lambda b: b["metres"],
            default=None,
        ),
        "stretches": [s for n, _ in found for s in n.get("stretches") or ()],
        "over_ceiling": any(n["over_ceiling"] for n, _ in found),
        # Transit is not offered for a trip this long.
        "transit": False,
        "walked_m": sum(n["walked_m"] for n, _ in found),
        "walks": [_moved(w, move) for n, move in found for w in n.get("walks") or ()],
    }


def _held_busy(parts) -> dict | None:
    """Trailmaxxing's reading of the heavy traffic left."""
    found = [p["held_busy"] for p in parts if p.get("held_busy")]
    if not found:
        return None
    longest = max(found, key=lambda h: h["busiest"]["metres"])
    return {
        "lts4_m": sum(h["lts4_m"] for h in found),
        "busiest": longest["busiest"],
        "limited": longest.get("limited"),
        "over_ceiling": any(h["over_ceiling"] for h in found),
        "ceiling_m": None,
    }


def _points(parts, stops: Sequence[int]) -> dict:
    """What is said of the rider's own points, each by its place among them: the start, the night
    stops, the end. What is said of a cut is left out."""
    number = {(0, 0): 0}
    for k, n in enumerate(stops, 1):
        number[n, 1] = k
        number[n + 1, 0] = k
    out: dict = {"moved_points": {}, "point_notes": {}, "fronted_points": {}}
    for n, part in enumerate(parts):
        for key, kept in out.items():
            for row in part.get(key) or ():
                k = number.get((n, row if isinstance(row, int) else row["index"]))
                if k is not None:
                    kept.setdefault(k, k if isinstance(row, int) else {**row, "index": k})
    return {key: list(kept.values()) for key, kept in out.items()}


def _walks(first: dict, last: dict, distance_m: float, duration_s: float) -> dict:
    """The walks at the trip's own two ends."""
    start = (first.get("walk_in") or {}).get("start")
    end = (last.get("walk_in") or {}).get("end")
    if not start and not end:
        return {"walk_in": None, "door_to_door": None}
    walk_m = sum(w["distance_m"] for w in (start, end) if w)
    walk_s = sum(w["duration_s"] for w in (start, end) if w)
    return {
        "walk_in": {"start": start, "end": end},
        "door_to_door": {
            "distance_m": distance_m + walk_m,
            "duration_s": duration_s + walk_s,
            "walk_m": walk_m,
            "walk_s": walk_s,
        },
    }
