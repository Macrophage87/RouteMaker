"""Agency records set beside the roads to rate (`manage.py rating_records`), for the raters only.

Cities, counties and some states publish speeds, lanes and counts whose terms do not let the map
carry them. The raters may still read them as research, so they are joined to `rating_export`'s
output: files in, files out, no table.

A records file is one JSON object a line: `source`, where it is (`line`, [[lon, lat], ...], or
`point`), and any of `speed_mph`, `speed_85th_mph` (measured), `lanes` (words), `width_ft` (curb to
curb), `calming` (words), `count` (a day), `year`, `one_direction` and `street`. A `line` may also
give `shoulder_left_ft` and `shoulder_right_ft`: the PAVED shoulder, on the line's own left and
right, 0 only where the survey found none. Leave out a side that is blank, or not known to be paved.

- A `line` is a way's record where it runs along the way's middle, unless another road is
  `CLOSER_M` nearer to it there (a highway beside its frontage road).
- A `point` belongs to the nearest road within `POINT_M`, by its street's name where it has one.
  Without one it is dropped if two streets are that near: a count at a corner could be either's.

A line of only `source` and `dated` (words: "signs surveyed 2024") says how old a source is, the
map's own sources included (`penndot`); it shows as the group's `dated`. Where posted speeds differ,
`speeds_differ` lists each with who gives it.

A way's shoulders become one `shoulder_ft`: the narrower side's, or on a one-way road the right-hand
one's. It is given on country roads over `SHOULDER_CARS` a day, or of unknown traffic: elsewhere it
hardly moves a level (the owner, 2026-12-26: "Probably only matters much for rural roads").

A group whose ways have different line records is split, since a rater gives a group one level.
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

from routemaker.tags import parse_maxspeed_mph, posted_maxspeed

from .rating_export import GROUPS, OTHERS, WAYS, Refused, _dump, _Group, band

LINE_M, POINT_M, CLOSER_M, TURN_DEG = 15.0, 25.0, 5.0, 25.0
CHUNK = 200_000
SIDES = ("shoulder_left_ft", "shoulder_right_ft")
FACTS = (
    "count", "speed_mph", "speed_85th_mph", "lanes", "width_ft", "calming", "shoulder_ft", *SIDES,
)  # fmt: skip
SHOULDER_CARS = 400  # Oregon's rural table gives a shoulder no weight below it
REAL_SHOULDER_FT = 4  # the raters' brief: a real shoulder
# Figures that differ from block to block: a group shows their range, and is not split by them.
RANGES = {
    "count": "count_per_day", "year": "years", "width_ft": "width_ft",
    "speed_85th_mph": "speed_85th_mph", "shoulder_ft": "shoulder_ft",
}  # fmt: skip
# Not the roadway itself: a record of the street is not theirs.
NOT_ROADS = frozenset(
    "footway cycleway path steps pedestrian bridleway track service corridor".split()
)
_KIND = {
    "STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN",
    "BOULEVARD": "BLVD", "PLACE": "PL", "COURT": "CT", "PARKWAY": "PKWY", "HIGHWAY": "HWY",
    "PIKE": "PIKE", "TURNPIKE": "TPKE", "TERRACE": "TER", "CIRCLE": "CIR", "NORTH": "N",
    "SOUTH": "S", "EAST": "E", "WEST": "W", "NORTHEAST": "NE", "NORTHWEST": "NW", "SOUTHEAST": "SE",
    "SOUTHWEST": "SW", "SAINT": "ST", "MOUNT": "MT", "FORT": "FT",
}  # fmt: skip
_PLAIN = (frozenset(_KIND.values()) | {"WAY"}) - {"MT", "FT"}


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


def _heading(lines: np.ndarray, at: np.ndarray) -> np.ndarray:
    a = shapely.line_interpolate_point(lines, np.maximum(at - 8, 0))
    b = shapely.line_interpolate_point(lines, at + 8)
    dy, dx = shapely.get_y(b) - shapely.get_y(a), shapely.get_x(b) - shapely.get_x(a)
    return np.degrees(np.arctan2(dy, dx)) % 360


def _bearing(lines: np.ndarray, at: np.ndarray) -> np.ndarray:
    return _heading(lines, at) % 180


def _turn(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    turn = np.abs(a - b)
    return np.minimum(turn, 180 - turn)


class Records:
    def __init__(self, files: Sequence[Path]) -> None:
        self.said: list[dict] = []  # each different statement once
        self.known: dict[str, int] = {}
        shapes: dict[str, list] = {"line": [], "point": []}
        says: dict[str, list[int]] = {"line": [], "point": []}
        self.streets: list[str | None] = []
        self.dated: dict[str, str] = {}
        for path in files:
            opener = gzip.open if path.suffix == ".gz" else open
            with opener(path, "rt", encoding="utf-8") as lines:
                for number, text in enumerate(lines, 1):
                    row = {k: v for k, v in json.loads(text).items() if v is not None}
                    if row.keys() == {"source", "dated"}:
                        self.dated[row["source"]] = row["dated"]
                        continue
                    kind = "line" if "line" in row else "point"
                    where, street = row.pop(kind, None), row.get("street")
                    if not where or "source" not in row or (kind == "line" and len(where) < 2):
                        raise Refused(f"{path}, line {number}: no source, or no line or point")
                    if kind == "point":
                        shapes[kind].append(shapely.Point(_metres([where])[0]))
                        self.streets.append(street)
                        says[kind].append(self.number(row))
                        continue
                    # Each side is a statement of its own, so the nearest of each is found.
                    rest = {k: v for k, v in row.items() if k not in SIDES}
                    parts = [
                        {k: row[k] for k in ("source", "year", side) if k in row}
                        for side in SIDES if side in row
                    ]  # fmt: skip
                    if not parts or any(fact in rest for fact in FACTS):
                        parts.append(rest)
                    shape = shapely.LineString(_metres(where))
                    for part in parts:
                        shapes[kind].append(shape)
                        says[kind].append(self.number(part))
        if not self.said:
            raise Refused("the records files are empty")
        self.shoulders = any(side in row for row in self.said for side in SIDES)
        self.lines, self.points = np.array(shapes["line"]), np.array(shapes["point"])
        self.line_says, self.point_says = says["line"], says["point"]
        self.line_tree = shapely.STRtree(self.lines)
        self.point_tree = shapely.STRtree(self.points)

    def number(self, row: dict) -> int:
        """The statement's place in `said`."""
        key = _dump(row)
        if key not in self.known:
            self.known[key] = len(self.said)
            self.said.append(row)
        return self.known[key]

    def turned(self, says: int) -> int:
        """The statement as read from the other end of its line: left is right."""
        row = self.said[says]
        if not any(side in row for side in SIDES):
            return says
        swap = dict(zip(SIDES, reversed(SIDES), strict=True))
        return self.number({swap.get(k, k): v for k, v in row.items()})

    def with_shoulder(self, says: Iterable[int], road: dict) -> tuple[int, ...]:
        """A way's statements with its two shoulders as the one a rider has (`shoulder_ft`)."""
        kept: set[int] = set()
        sides: dict[str, dict[str, dict]] = defaultdict(dict)
        for n in says:
            row = self.said[n]
            if side := next((side for side in SIDES if side in row), None):
                sides[row["source"]][side] = row
            else:
                kept.add(n)
        if not _shoulder_matters(road):
            return tuple(sorted(kept))
        one_way = road.get("facts", {}).get("oneway")
        ridden = SIDES[road["tags"].get("oneway") != "-1"]
        for source, rows in sides.items():
            if one_way:
                rows = {side: row for side, row in rows.items() if side == ridden}
                if not rows:
                    continue
            said = {"source": source, "shoulder_ft": min(r[s] for s, r in rows.items())}
            if not one_way and len(rows) == 1:
                said["shoulder_known"] = "one side only"
            if years := [row["year"] for row in rows.values() if "year" in row]:
                said["year"] = min(years)
            kept.add(self.number(said))
        return tuple(sorted(kept))

    def along(self, ways: np.ndarray, roads: shapely.STRtree) -> list[tuple[int, ...]]:
        """For each way, the statements of the lines along its middle: the nearest of each
        source and kind of fact, where no other road is plainly nearer to the line."""
        half = shapely.length(ways) / 2
        middle = shapely.line_interpolate_point(ways, half)
        w, r = self.line_tree.query(middle, predicate="dwithin", distance=LINE_M)
        there = shapely.line_locate_point(self.lines[r], middle[w])
        theirs, ours = _heading(self.lines[r], there), _heading(ways[w], half[w])
        along = _turn(ours % 180, theirs % 180) <= TURN_DEG
        against = (np.abs((ours - theirs + 180) % 360 - 180) > 90)[along]
        w, r, there, heading = w[along], r[along], there[along], theirs[along] % 180
        near = shapely.distance(self.lines[r], middle[w])
        at = shapely.line_interpolate_point(self.lines[r], there)
        i, o = roads.query(at, predicate="dwithin", distance=LINE_M)
        other = roads.geometries[o]
        nearer = shapely.distance(other, at[i]) < near[i] - CLOSER_M
        i, other = i[nearer], other[nearer]
        theirs = _bearing(other, shapely.line_locate_point(other, at[i]))
        lost = set(i[_turn(theirs, heading[i]) <= TURN_DEG].tolist())
        best: list[dict] = [{} for _ in ways]
        for k in range(len(w)):
            if k in lost:
                continue
            says = self.line_says[r[k]]
            if against[k]:
                says = self.turned(says)
            row = self.said[says]
            what = (row["source"], *(fact in row for fact in FACTS))
            if what not in best[w[k]] or (near[k], says) < best[w[k]][what]:
                best[w[k]][what] = (near[k], says)
        return [tuple(sorted(s for _, s in found.values())) for found in best]


def _read(path: Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        yield from map(json.loads, lines)


def _shoulder_matters(road: dict) -> bool:
    cars = road.get("count")
    if cars is None:
        cars = (road.get("count_estimate") or {}).get("aadt")
    return not road.get("facts", {}).get("town") and (cars is None or cars > SHOULDER_CARS)


def _alike(row: dict) -> str:
    """What of a statement splits a group: of the `RANGES` only a count's band and whether the
    shoulder is a real one, and no name. Empty where nothing does."""
    names = ("street", "shoulder_known")
    kept = {k: v for k, v in row.items() if k not in RANGES and k not in names}
    if "count" in row:
        kept["count"] = band(row["count"])
    if "shoulder_ft" in row:
        kept["shoulder_ft"] = row["shoulder_ft"] >= REAL_SHOULDER_FT
    return _dump(kept) if len(kept) > 1 else ""


def _summed(said: dict[str, set[int]], ways: int) -> list[dict]:
    """A group's statements, one a source: `on_ways` where only some of its ways have them."""
    by_source: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for text in said:
        row = json.loads(text)
        shared = _dump({k: v for k, v in row.items() if k not in RANGES})
        by_source[shared, *(k for k in FACTS if k in row)].append(text)
    found = []
    for (shared, *_), texts in sorted(by_source.items()):
        row, rows = json.loads(shared), [json.loads(text) for text in texts]
        for key, name in RANGES.items():
            values = sorted(r[key] for r in rows if key in r)
            if values:
                row[name] = [values[0], values[-1]] if values[0] < values[-1] else values[0]
        having = len(set().union(*(said[text] for text in texts)))
        if having < ways:
            row["on_ways"] = having
        found.append(row)
    return found


def _speeds(group: dict) -> dict[str, list[str]]:
    """Who gives each posted speed; the law's default is no one's record."""
    facts, said = group.get("facts", {}), defaultdict(set)
    if (source := facts.get("speed_source")) not in (None, "posted", "legal default"):
        said[round(facts["speed_mph"])].add(source)
    if tagged := parse_maxspeed_mph(posted_maxspeed(group.get("tags", {}))):
        said[round(tagged)].add("OpenStreetMap")
    for record in group.get("agency_records", ()):
        if "speed_mph" in record:
            said[round(record["speed_mph"])].add(record["source"])
    return {str(mph): sorted(who) for mph, who in sorted(said.items())}


def _checked(group: dict, dated: dict[str, str]) -> dict:
    """What a rater needs to weigh a group's sources: where speeds differ, and their dates."""
    speeds = _speeds(group)
    if len(speeds) > 1:
        group["speeds_differ"] = speeds
    facts = group.get("facts", {})
    names = {facts.get("speed_source"), facts.get("count_source")}
    names |= {record["source"] for record in group.get("agency_records", ())}
    names |= set().union(*speeds.values())
    if known := {name: dated[name] for name in sorted(names & dated.keys())}:
        group["dated"] = known
    return group


def add(folder: Path, files: Sequence[Path], out: Path, say: Callable[[str], None] = print) -> dict:
    """`folder`'s two lists with the records beside each road, written to `out`."""
    if out.resolve() == folder.resolve():
        raise Refused("write to another folder: these two lists are the map's own")
    records = Records(files)
    say(f"  {len(records.lines):,} lines and {len(records.points):,} points read")
    others = folder / OTHERS
    if not others.is_file():
        raise Refused(f"no {others}: made by an older rating_export")
    # Every road, those not to rate too: a record is theirs where they are nearer to it.
    ids: list[int | None] = []
    names: list[frozenset[frozenset[str]]] = []
    ridden: dict[int, dict] = {}  # way -> what its shoulder depends on
    shapes = []
    seen = 0
    for name in (WAYS, OTHERS):
        for row in _read(folder / name):
            seen += name == WAYS
            tags = row["tags"]
            if row.get("facts", {}).get("path") or tags.get("highway") in NOT_ROADS:
                continue
            points = decode(row["line"])
            if len(points) > 1:
                ids.append(row.get("osm_way_id"))
                if name == WAYS and records.shoulders:
                    kept = ("facts", "tags", "count", "count_estimate")
                    ridden[row["osm_way_id"]] = {k: row[k] for k in kept if k in row}
                called = f"{tags.get('name', '')};{tags.get('ref', '')}".split(";")
                names.append(frozenset(_words(n) for n in called if n.strip()))
                shapes.append(shapely.LineString(_metres(points)))
    lines, roads = np.array(shapes), shapely.STRtree(shapes)
    to_rate = sum(way is not None for way in ids)  # they come first
    found: dict[int, tuple[int, ...]] = {}  # way -> statements
    for start in range(0, to_rate, CHUNK):
        chunk = lines[start : min(start + CHUNK, to_rate)]
        for n, says in enumerate(records.along(chunk, roads), start):
            if says and records.shoulders:
                says = records.with_shoulder(says, ridden[ids[n]])
            if says:
                found[ids[n]] = says

    near: dict[int, list[tuple[float, int]]] = defaultdict(list)  # point -> (metres, road)
    if len(records.points):
        p, n = roads.query(records.points, predicate="dwithin", distance=POINT_M)
        away = shapely.distance(records.points[p], lines[n])
        for point, road, metres in zip(p.tolist(), n.tolist(), away.tolist(), strict=True):
            near[point].append((metres, road))
    at_points: dict[int, list[int]] = defaultdict(list)
    for point, there in near.items():
        street = records.streets[point]
        if street:
            there = [(m, n) for m, n in there if _words(street) in names[n]]
        elif len({names[n] for _, n in there}) > 1:
            continue
        way = ids[min(there)[1]] if there else None
        if way is not None:
            at_points[way].append(records.point_says[point])

    # A group is split by what the lines say; its ways with none stay with the most common.
    says = [_alike(row) for row in records.said]
    splits = {w: tuple(sorted(says[s] for s in mine if says[s])) for w, mine in found.items()}
    kinds: dict[str, Counter] = defaultdict(Counter)
    for row in _read(folder / WAYS):
        if key := splits.get(row["osm_way_id"]):
            kinds[row["group"]][key] += 1
    order = {g: [k for k, _ in kind.most_common()] for g, kind in kinds.items()}

    out.mkdir(parents=True, exist_ok=True)
    parts = {name: out / f"{name}.part" for name in (WAYS, GROUPS)}
    split: dict[str, tuple[_Group, dict[str, set[int]]]] = {}
    with_records = 0
    try:
        with gzip.open(parts[WAYS], "wt", encoding="utf-8") as lines:
            for row in _read(folder / WAYS):
                way, group = row["osm_way_id"], row["group"]
                kind = order.get(group, [])
                mine = found.get(way, ())
                key = splits.get(way)
                n = kind.index(key) if key else 0
                name = f"{group}.{n + 1}" if len(kind) > 1 else group
                if name not in split:
                    split[name] = (_Group(name, row["lon"], row["lat"]), defaultdict(set))
                new, said = split[name]
                new.add(
                    way, row["length_m"], row.get("count"), row.get("count_estimate"),
                    row.get("homes_per_sq_mi"), row.get("jobs_per_sq_mi"),
                )  # fmt: skip
                mine = [records.said[s] for s in (*mine, *at_points.get(way, ()))]
                for statement in mine:
                    said[_dump(statement)].add(way)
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
                    lines.write(_dump(_checked(line, records.dated)) + "\n")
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
