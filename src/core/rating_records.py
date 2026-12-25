"""Agency records set beside the roads to rate (`manage.py rating_records`), for the raters only.

Cities, counties and some states publish speeds, lanes and counts whose terms do not let the map
carry them. The raters may still read them as research, so they are joined to `rating_export`'s
output, away from the map: nothing here is written to a table, a popup or the data release.

A records file is one JSON object a line: `source`, where it is (`line`, [[lon, lat], ...], or
`point`), and any of `speed_mph`, `lanes` (words), `count` (a day), `year`, `one_direction` and
`street`.

- A `line` is a way's record where it runs along the way's middle.
- A `point` belongs to the nearest road within `POINT_M`, by its street's name where it has one.
  Without one it is dropped if two streets are that near: a count at a corner could be either's.

A group whose ways have different records is split, since a rater gives a group one level.
"""

from __future__ import annotations

import gzip
import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path

import numpy as np
import shapely

from .rating_export import GROUPS, WAYS, Refused, _dump, _Group, band

LINE_M, POINT_M, TURN_DEG = 15.0, 25.0, 25.0
CHUNK = 200_000
# Not the roadway itself: a record of the street is not theirs.
NOT_ROADS = frozenset(
    "footway cycleway path steps pedestrian bridleway track service corridor".split()
)
_KIND = {
    "STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN",
    "BOULEVARD": "BLVD", "PLACE": "PL", "COURT": "CT", "PARKWAY": "PKWY", "HIGHWAY": "HWY",
    "PIKE": "PIKE", "TURNPIKE": "TPKE", "TERRACE": "TER", "CIRCLE": "CIR", "NORTH": "N",
    "SOUTH": "S", "EAST": "E", "WEST": "W", "SAINT": "ST",
}  # fmt: skip
_PLAIN = frozenset(_KIND.values()) | {"WAY"}


def _words(name: str) -> frozenset[str]:
    """What tells one street's name from another's: `N 5th Street` and `5 ST` are both {5}."""
    words = re.sub(r"[^A-Z0-9 ]", "", name.upper().replace("-", " ")).split()
    words = [re.sub(r"^(\d+)(ST|ND|RD|TH)$", r"\1", _KIND.get(w, w)) for w in words]
    return frozenset(w for w in words if w not in _PLAIN) or frozenset(words)


def decode(line: str) -> list[tuple[float, float]]:
    """An encoded polyline (5 decimals) as (lon, lat)."""
    values, value, shift = [], 0, 0
    for char in line:
        bits = ord(char) - 63
        value |= (bits & 31) << shift
        shift += 5
        if bits < 32:
            values.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    lat = lon = 0
    found = []
    for i in range(0, len(values) - 1, 2):
        lat, lon = lat + values[i], lon + values[i + 1]
        found.append((lon / 1e5, lat / 1e5))
    return found


def _metres(points: Iterable[Sequence[float]]) -> list[tuple[float, float]]:
    """Metres on a plane: one scale for the whole map, a few percent out at its ends, which is
    nothing over the few metres compared here."""
    return [(p[0] * 82_700, p[1] * 110_950) for p in points]


def _bearing(lines: np.ndarray, at: np.ndarray) -> np.ndarray:
    a = shapely.line_interpolate_point(lines, np.maximum(at - 8, 0))
    b = shapely.line_interpolate_point(lines, at + 8)
    dy, dx = shapely.get_y(b) - shapely.get_y(a), shapely.get_x(b) - shapely.get_x(a)
    return np.degrees(np.arctan2(dy, dx)) % 180


class Records:
    def __init__(self, files: Sequence[Path]) -> None:
        self.said: list[dict] = []  # each different statement once
        known: dict[str, int] = {}
        shapes: dict[str, list] = {"line": [], "point": []}
        says: dict[str, list[int]] = {"line": [], "point": []}
        self.streets: list[str | None] = []
        for path in files:
            opener = gzip.open if path.suffix == ".gz" else open
            with opener(path, "rt", encoding="utf-8") as lines:
                for text in lines:
                    row = json.loads(text)
                    kind = "line" if "line" in row else "point"
                    where, street = row.pop(kind), row.pop("street", None)
                    if kind == "point":
                        shapes[kind].append(shapely.Point(_metres([where])[0]))
                        self.streets.append(street)
                    else:
                        shapes[kind].append(shapely.LineString(_metres(where)))
                    key = _dump(row)
                    if key not in known:
                        known[key] = len(self.said)
                        self.said.append(row)
                    says[kind].append(known[key])
        if not self.said:
            raise Refused("the records files are empty")
        self.lines, self.points = np.array(shapes["line"]), np.array(shapes["point"])
        self.line_says, self.point_says = says["line"], says["point"]
        self.line_tree = shapely.STRtree(self.lines)
        self.point_tree = shapely.STRtree(self.points)

    def along(self, ways: np.ndarray) -> list[tuple[int, ...]]:
        """For each way, the statements of the lines along its middle: the nearest of each
        source and kind of fact."""
        half = shapely.length(ways) / 2
        middle = shapely.line_interpolate_point(ways, half)
        w, r = self.line_tree.query(middle, predicate="dwithin", distance=LINE_M)
        there = shapely.line_locate_point(self.lines[r], middle[w])
        turn = np.abs(_bearing(ways[w], half[w]) - _bearing(self.lines[r], there))
        near = shapely.distance(self.lines[r], middle[w])
        best: list[dict] = [{} for _ in ways]
        for i in np.flatnonzero(np.minimum(turn, 180 - turn) <= TURN_DEG):
            says = self.line_says[r[i]]
            row = self.said[says]
            what = (row["source"], "count" in row, "speed_mph" in row, "lanes" in row)
            if what not in best[w[i]] or (near[i], says) < best[w[i]][what]:
                best[w[i]][what] = (near[i], says)
        return [tuple(sorted(s for _, s in found.values())) for found in best]


def _read(path: Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        yield from map(json.loads, lines)


def _alike(row: dict) -> str:
    """What of a statement splits a group: a count's year and last digits do not."""
    row = {k: v for k, v in row.items() if k != "year"}
    return _dump(row | {"count": band(row["count"])} if "count" in row else row)


def _summed(rows: Counter[str], ways: int) -> list[dict]:
    """A group's statements, one a source: `ways` where only some of its ways have them."""
    found = []
    by_source: dict[str, list[tuple[dict, int]]] = defaultdict(list)
    for text, n in rows.items():
        row = json.loads(text)
        by_source[_dump({k: v for k, v in row.items() if k not in ("count", "year")})].append(
            (row, n)
        )
    for shared, said in sorted(by_source.items()):
        row = json.loads(shared)
        counts = sorted(r["count"] for r, _ in said if "count" in r)
        years = sorted(r["year"] for r, _ in said if "year" in r)
        if counts:
            row["count_per_day"] = [counts[0], counts[-1]] if counts[0] < counts[-1] else counts[0]
        if years:
            row["years"] = [years[0], years[-1]] if years[0] < years[-1] else years[0]
        having = sum(n for _, n in said)
        if having < ways:
            row["on_ways"] = having
        found.append(row)
    return found


def add(folder: Path, files: Sequence[Path], out: Path, say: Callable[[str], None] = print) -> dict:
    """`folder`'s two lists with the records beside each road, written to `out`."""
    if out.resolve() == folder.resolve():
        raise Refused("write to another folder: these two lists are the map's own")
    records = Records(files)
    say(f"  {len(records.lines):,} lines and {len(records.points):,} points read")
    found: dict[int, tuple[int, ...]] = {}  # way -> statements
    near: dict[int, list] = defaultdict(list)  # point -> (metres, way, its street's words)
    chunk: list[tuple[int, object, str]] = []

    def match() -> None:
        lines = np.array([line for _, line, _ in chunk])
        for (way, _, _), says in zip(chunk, records.along(lines), strict=True):
            if says:
                found[way] = says
        i, p = records.point_tree.query(lines, predicate="dwithin", distance=POINT_M)
        for k, point, metres in zip(
            i, p, shapely.distance(lines[i], records.points[p]), strict=True
        ):
            near[int(point)].append((float(metres), chunk[k][0], chunk[k][2]))
        chunk.clear()

    seen = 0
    for row in _read(folder / WAYS):
        seen += 1
        if row["facts"].get("path") or row["tags"].get("highway") in NOT_ROADS:
            continue
        if "line" not in row:
            raise Refused(f"{folder / WAYS} has no lines: made by an older rating_export")
        points = decode(row["line"])
        if len(points) > 1:
            names = "|".join(row["tags"][k] for k in ("name", "ref") if k in row["tags"])
            chunk.append((row["osm_way_id"], shapely.LineString(_metres(points)), names))
        if len(chunk) >= CHUNK:
            match()
    if chunk:
        match()

    at_points: dict[int, list[int]] = defaultdict(list)
    for point, roads in near.items():
        street = records.streets[point]
        named = [(m, way, {_words(n) for n in names.split("|") if n}) for m, way, names in roads]
        if street:
            named = [r for r in named if _words(street) in r[2]]
        elif len({frozenset(r[2]) for r in named}) > 1:
            continue
        if named:
            at_points[min(named, key=lambda r: r[:2])[1]].append(records.point_says[point])

    # A group is split by what the lines say; its ways with none stay with the most common.
    says = [_alike(row) for row in records.said]
    kinds: dict[str, Counter] = defaultdict(Counter)
    for row in _read(folder / WAYS):
        if row["osm_way_id"] in found:
            kinds[row["group"]][tuple(sorted(says[s] for s in found[row["osm_way_id"]]))] += 1
    order = {g: [k for k, _ in kind.most_common()] for g, kind in kinds.items()}

    out.mkdir(parents=True, exist_ok=True)
    parts = {name: out / f"{name}.part" for name in (WAYS, GROUPS)}
    split: dict[str, tuple[_Group, Counter]] = {}
    with_records = 0
    try:
        with gzip.open(parts[WAYS], "wt", encoding="utf-8") as lines:
            for row in _read(folder / WAYS):
                way, group = row["osm_way_id"], row["group"]
                kind = order.get(group, [])
                mine = found.get(way, ())
                n = kind.index(tuple(sorted(says[s] for s in mine))) if mine else 0
                name = f"{group}.{n + 1}" if len(kind) > 1 else group
                if name not in split:
                    split[name] = (_Group(name, row["lon"], row["lat"]), Counter())
                new, said = split[name]
                new.add(
                    way, row["length_m"], row.get("count"), row.get("count_estimate"),
                    row.get("homes_per_sq_mi"), row.get("jobs_per_sq_mi"),
                )  # fmt: skip
                mine = [records.said[s] for s in (*mine, *at_points.get(way, ()))]
                said.update(_dump(r) for r in mine)
                with_records += bool(mine)
                row = row | {"group": name}
                if mine:
                    row["agency_records"] = mine
                lines.write(_dump(row) + "\n")
        with gzip.open(parts[GROUPS], "wt", encoding="utf-8") as lines:
            for row in _read(folder / GROUPS):
                group = row["group"]
                kind = order.get(group, [])
                for n in range(max(1, len(kind))):
                    new, said = split[f"{group}.{n + 1}" if len(kind) > 1 else group]
                    line = new.line(row["area"], row["facts"], row["tags"])
                    if said:
                        line["agency_records"] = _summed(said, new.ways)
                    lines.write(_dump(line) + "\n")
        for name, part in parts.items():
            part.replace(out / name)
    finally:
        for part in parts.values():
            part.unlink(missing_ok=True)
    return {
        "ways": seen,
        "ways_with_records": with_records,
        "points_placed": sum(map(len, at_points.values())),
        "groups_before": len(split) - sum(len(k) - 1 for k in order.values() if len(k) > 1),
        "groups": len(split),
    }
