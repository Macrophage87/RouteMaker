"""A long leg's trace asked in windows (`core.routing.trace_leg`): where its line is cut, and
how the windows' traces are put back together as one. Free of Django.

The router refuses a whole edge walk for one spot it cannot follow, so a long line is walked
about WINDOW_M at a time and only a refused window is asked again another way."""

from __future__ import annotations

from .geo import haversine_lonlat
from .trace_junctions import decode_polyline6, edge_id_of

# About 50 miles. On the Virginia-to-Maine graph (2027-01-02) windows of this length gave the
# edges the whole walk gave, and one window was refused on each trip whose whole walk was.
WINDOW_M = 80_000.0
# How far each way from a window's even share of the line the cut is looked for: at the middle
# of the longest straight stretch there. A node is always a vertex of the line, so such a cut
# is inside one edge and well off its nodes: a trace says nothing of the other roads at the
# node it ends on, and a map snap may end on any of them.
CUT_REACH_M = 1_000.0

Line = list[tuple[float, float]]


def windows(line: Line) -> list[Line]:
    """`line` (lon, lat) cut into windows of about WINDOW_M, each ending on the point the next
    begins at, a point added to the line there; the line itself where it is one window."""
    along = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        along.append(along[-1] + haversine_lonlat(a, b))
    count = max(1, round(along[-1] / WINDOW_M))
    out: list[Line] = []
    begin: Line = []
    used = 0
    step = along[-1] / count
    at = 0
    for number in range(1, count):
        low, high = number * step - CUT_REACH_M, number * step + CUT_REACH_M
        while along[at + 1] <= low:
            at += 1
        best, cut, segment = -1.0, low, at
        k = at
        while k < len(line) - 1 and along[k] < high:
            a, b = max(along[k], low), min(along[k + 1], high)
            if b - a > best:
                best, cut, segment = b - a, (a + b) / 2, k
            k += 1
        (x, y), (x2, y2) = line[segment], line[segment + 1]
        t = (cut - along[segment]) / (along[segment + 1] - along[segment])
        point = (round(x + (x2 - x) * t, 6), round(y + (y2 - y) * t, 6))
        out.append([*begin, *line[used : segment + 1], point])
        begin, used, at = [point], segment + 1, segment
    out.append([*begin, *line[used:]])
    return out


def _metres_per_unit(trace: dict) -> float:
    return 1609.344 if trace.get("units") == "miles" else 1000.0


def joined(parts: list[tuple[Line, dict | None]]) -> tuple[Line, dict] | None:
    """The windows' traces as one: its shape, and the trace with its edges counted in that
    shape (its `shape` is the caller's to encode). `parts` are each window's line and trace,
    None for a window the router refused, which becomes one edge of no way (way id 0, rated
    unknown) along its line; `unrated_m` is the metres of those, where there are any. The edge
    a cut went through, last in one window and first in the next, is one edge again, without
    the point the cut added. None where every window was refused."""
    first = next((trace for _line, trace in parts if trace is not None), None)
    if first is None:
        return None
    shape: Line = []
    edges: list[dict] = []
    unrated_m = 0.0
    for line, trace in parts:
        if trace is None:
            own = line
            metres = sum(haversine_lonlat(a, b) for a, b in zip(line, line[1:], strict=False))
            unrated_m += metres
            found = [
                {
                    "way_id": 0,
                    "length": metres / _metres_per_unit(first),
                    "begin_shape_index": 0,
                    "end_shape_index": len(line) - 1,
                }
            ]
        else:
            own = decode_polyline6(trace.get("shape") or "")
            found = trace.get("edges") or []
        last = edges[-1] if edges else None
        head = found[0] if found else None
        cut_edge = (
            last is not None
            and head is not None
            and edge_id_of(last) is not None
            and edge_id_of(last) == edge_id_of(head)
        )
        if (
            cut_edge
            and last["begin_shape_index"] < last["end_shape_index"] == len(shape) - 1
            and head["begin_shape_index"] == 0 < head["end_shape_index"]
        ):
            # The added point goes from both sides.
            shape.pop()
            offset = len(shape) - 1
            shape.extend(own[1:])
        elif shape and own and shape[-1] == own[0]:
            offset = len(shape) - 1
            shape.extend(own[1:])
        else:
            offset = len(shape)
            shape.extend(own)
        moved = [
            {
                **edge,
                **{
                    key: edge[key] + offset
                    for key in ("begin_shape_index", "end_shape_index")
                    if isinstance(edge.get(key), int)
                },
            }
            for edge in found
        ]
        if cut_edge:
            # As the next window has it (its end's heading and node), from where it began. The
            # router cuts each part's length down to a whole metre, so the sum is a metre short.
            whole = moved[0]
            whole["begin_shape_index"] = last["begin_shape_index"]
            whole["length"] = round(
                float(last.get("length") or 0.0) + float(whole.get("length") or 0.0), 6
            )
            for key in ("begin_heading", "source_percent_along"):
                whole.pop(key, None)
                if key in last:
                    whole[key] = last[key]
            edges.pop()
        edges.extend(moved)
    trace = {**first, "edges": edges}
    if unrated_m > 0:
        trace["unrated_m"] = unrated_m
    return shape, trace
