"""The road raters' input for named areas (`manage.py rating_export`): what there is to rate in a
new area, from the build itself, so no other machine has to hold the map first.

Each way of `{schema}.segment` that starts in one of the areas, that a bicycle may ride and that
has no rating of ours yet, with the facts docs/stress/briefs/RATER-BRIEF-LEAN.md asks for: from
the table, those of the way's longest piece, and its tags from the extract the map was built
from. The two are read side by side in way order, so memory holds the groups and never the map.

- `ways-to-rate.jsonl.gz`: one way a line, with the group it is rated in and the `line` of its
  longest piece (an encoded polyline), for `core.rating_records` to set agency records beside.
- `other-roads.jsonl.gz`: the `line` and names of the ways left out (closed to bikes, rated), so
  that a highway's record is not taken for the street's beside it.
- `groups-to-rate.jsonl.gz`: one group a line, the ways that share a name, a class, the tags and
  every fact within a tenth of a degree (0.03 without a name), as the 2026-12-24 sweep grouped
  them. Counts and estimates go in bands (`band`); a group says its counts' least, middle and
  most, and the first way's estimate.
- `to-rate-summary.json`: how many ways, groups and miles by area, and what was left out and why.

The raters work blind: nothing here says a level, the formula's or anyone's rating.

`export_rated` (`--rated`) writes the opposite list, for the rating model to learn from
(docs/stress/rating-model.md) and never for a rater: `rated-roads.jsonl.gz`, the groups of streets
our AI raters have rated, each with its `level`. Only their own levels (`RATERS`): never the
formula's, the owner's, or the model's.
Read only. The groups' order is the map's; whoever makes the batches shuffles them.
"""

from __future__ import annotations

import contextlib
import gzip
import json
import statistics
from array import array
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

from django.db import connection, transaction

from pipeline.schema import validate_schema_name
from routemaker import coverage

from . import segment_info as si

WAYS, GROUPS, SUMMARY = "ways-to-rate.jsonl.gz", "groups-to-rate.jsonl.gz", "to-rate-summary.json"
OTHERS = "other-roads.jsonl.gz"
RATED = "rated-roads.jsonl.gz"
# The ids of our AI raters' levels: the rating runs' (rate-, rerate-) and the nightly agent's.
RATERS = ("rate-", "rerate-")
# The model rates streets only.
STREETS = frozenset(
    "motorway motorway_link trunk trunk_link primary primary_link secondary secondary_link "
    "tertiary tertiary_link unclassified residential living_street road".split()
)
METRES_PER_MILE = 1609.344

# The tags the raters were given in the region sweep (2026-11), and later sweeps' additions.
TAGS = frozenset(
    "highway name ref maxspeed lanes oneway surface smoothness tracktype service access bicycle "
    "foot motor_vehicle lit width junction sidewalk bridge tunnel traffic_calming living_street "
    "lane_markings footway segregated crossing".split()
)
TAG_PREFIXES = ("cycleway", "shoulder", "parking", "lanes:", "sidewalk:", "maxspeed:")

FACT_COLUMNS = (
    "map_class", "is_trail_class", "is_unpaved", "facility", "facility_shown", "stress_assumed",
    "attr_sources", "stress_adjustment_id", "road_speed_mph", "road_default_speed_mph",
    "road_lanes", "road_lanes_fewer", "road_oneway", "road_urban", "volume_aadt",
    "volume_source", "volume_year", "volume_check", "volume_estimate", "setting_homes",
    "setting_jobs", "setting_sq_mi", "stress_tier", "stress_half",
)  # fmt: skip


class Refused(Exception):
    """Nothing was written."""


def boxes_of(areas: Sequence[str]) -> list[coverage.Box]:
    known = {**coverage.area_boxes(), **coverage.joined()}
    unknown = [a for a in areas if a not in known]
    if unknown or not areas:
        raise Refused(
            f"not an area of this map: {', '.join(unknown) or 'none named'}; it has "
            + ", ".join(sorted(known))
        )
    return [box for area in areas for box in known[area]]


def band(count: int | None) -> int | None:
    """Counts this near each other are rated alike: hundreds under 3,000, else five hundreds."""
    if count is None:
        return None
    return round(count, -2) if count < 3000 else round(count / 500) * 500


def _pieces(schema: str, boxes: Sequence[coverage.Box]) -> Iterator[dict]:
    schema = validate_schema_name(schema)
    have = si.live_columns(schema)
    if not have:
        raise Refused(f"there is no {schema}.segment")
    columns = ", ".join(c if c in have else f"NULL AS {c}" for c in FACT_COLUMNS)
    inside = " OR ".join(["geometry && ST_MakeEnvelope(%s, %s, %s, %s, 4326)"] * len(boxes))
    # A way's every piece, one that has left the areas too: where it starts says whose it is.
    sql = f"""
        SELECT osm_way_id, {columns}, ST_Length(geometry::geography) AS length_m,
               ST_X(ST_StartPoint(geometry)) AS lon, ST_Y(ST_StartPoint(geometry)) AS lat,
               ST_AsEncodedPolyline(ST_Simplify(geometry, 0.00003, true)) AS line
        FROM {schema}.segment
        WHERE osm_way_id IN (SELECT osm_way_id FROM {schema}.segment WHERE {inside})
        ORDER BY osm_way_id, ordinal
    """
    # A named (server-side) cursor streams the rows; it is allowed only in a transaction.
    with transaction.atomic(), connection.connection.cursor(name="rating_export") as cursor:
        cursor.itersize = 5000
        cursor.execute(sql, [float(v) for box in boxes for v in box])
        names = [d[0] for d in cursor.description]
        for row in cursor:
            yield dict(zip(names, row, strict=True))


def _ways(pieces: Iterator[dict]) -> Iterator[list[dict]]:
    way: list[dict] = []
    for piece in pieces:
        if way and piece["osm_way_id"] != way[0]["osm_way_id"]:
            yield way
            way = []
        way.append(piece)
    if way:
        yield way


def _tagged(pbf: Path) -> Iterator[tuple[int, dict[str, str]]]:
    """(way, its tags for the raters) in way order, as osmium writes an extract."""
    import osmium

    last = 0
    for way in osmium.FileProcessor(str(pbf), osmium.osm.WAY):
        if way.id <= last:
            raise Refused(f"{pbf} is not in way order at way {way.id}")
        last = way.id
        if "highway" in way.tags:
            yield (
                way.id,
                {t.k: t.v for t in way.tags if t.k in TAGS or t.k.startswith(TAG_PREFIXES)},
            )


def _per_sq_mi(row: dict, what: str) -> int | None:
    n, sq_mi = row[what], row["setting_sq_mi"]
    return None if n is None or not sq_mi else round(n / float(sq_mi))


def facts(row: dict, tags: dict[str, str]) -> dict:
    """What a rater may know of a way, from its row; never its level or a rating of it."""
    speed, default = row["road_speed_mph"], row["road_default_speed_mph"]
    source = si._attr(row, "maxspeed")
    if speed is not None and source in (None, "none", "default", "osm"):
        source = "posted" if "maxspeed" in tags else "legal default"
    found = {
        "path": bool(row["is_trail_class"]),
        "map_class": row["map_class"],
        "speed_mph": speed,
        "speed_source": source if speed is not None else None,
        "default_speed_mph": default,
        "lanes": row["road_lanes"],
        "lanes_fewer": row["road_lanes_fewer"],
        "oneway": row["road_oneway"],
        "town": row["road_urban"],
        "bike_facility": row["facility_shown"] or row["facility"],
        "unpaved": row["is_unpaved"],
        "count_source": row["volume_source"] if row["volume_aadt"] is not None else None,
        "count_year": row["volume_year"],
        "count_check": row["volume_check"],
        "assumed": sorted(str(a) for a in si._json(row["stress_assumed"]) or []),
    }
    return {k: v for k, v in found.items() if v is not None and v != []}


def one_street(row: dict, tags: dict[str, str]) -> dict:
    """A way alone as a line of `groups-to-rate.jsonl.gz`, for the rating model
    (`routemaker.street_model`)."""
    group = _Group(str(row["osm_way_id"]), float(row["lon"]), float(row["lat"]))
    estimate = si._json(row["volume_estimate"])
    homes, jobs = _per_sq_mi(row, "setting_homes"), _per_sq_mi(row, "setting_jobs")
    metres = float(row["length_m"] or 0.0)
    group.add(int(row["osm_way_id"]), metres, row["volume_aadt"], estimate, homes, jobs)
    return group.line("", facts(row, tags), tags)


def _area(row: dict) -> str | None:
    lon, lat = float(row["lon"]), float(row["lat"])
    return coverage.joined_area_of(lon, lat) or coverage.area_of(lon, lat)


class _Group:
    __slots__ = ("id", "lon", "lat", "ways", "longest", "metres", "counts", "homes", "jobs", "est")

    def __init__(self, name: str, lon: float, lat: float) -> None:
        self.id, self.lon, self.lat = name, lon, lat
        self.ways, self.metres, self.longest = 0, 0.0, (0.0, 0)
        self.counts, self.homes, self.jobs = array("i"), array("i"), array("i")
        self.est: dict | None = None

    def add(self, way: int, metres: float, count, estimate, homes, jobs) -> None:
        self.ways += 1
        self.metres += metres
        self.longest = max(self.longest, (metres, way))
        if count is not None:
            self.counts.append(count)
        elif estimate and self.est is None:
            self.est = estimate
        if homes is not None:
            self.homes.append(homes)
        if jobs is not None:
            self.jobs.append(jobs)

    def line(self, area: str, known: dict, tags: dict) -> dict:
        """The group as a line of `groups-to-rate.jsonl.gz`."""
        found = {
            "group": self.id,
            "area": area,
            "lon": round(self.lon, 6),
            "lat": round(self.lat, 6),
            "ways": self.ways,
            "miles": round(self.metres / METRES_PER_MILE, 2),
            "longest_way_id": self.longest[1],
            "longest_way_mi": round(self.longest[0] / METRES_PER_MILE, 2),
            "facts": known,
            "tags": tags,
            "count_per_day": {
                "min": min(self.counts),
                "median": _middle(self.counts),
                "max": max(self.counts),
            }
            if self.counts
            else None,
            "count_estimate": self.est,
            "homes_per_sq_mi": _middle(self.homes),
            "jobs_per_sq_mi": _middle(self.jobs),
        }
        return {k: v for k, v in found.items() if v is not None}


def _middle(values: array) -> int | None:
    return round(statistics.median(values)) if values else None


def _dump(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _grouped(
    groups: dict[str, _Group], pieces: list[dict], row: dict, shared: list, tags: dict
) -> tuple[_Group, float]:
    """The group of ways alike and near this one, with it added, and the way's length."""
    lon, lat = float(pieces[0]["lon"]), float(pieces[0]["lat"])
    size = 0.1 if tags.get("name") or tags.get("ref") else 0.03
    cell = (round(lon / size), round(lat / size))
    estimate = si._json(row["volume_estimate"])
    guess = estimate["aadt"] if estimate else None
    key = _dump([_dump(shared), cell, band(row["volume_aadt"]), band(guess)])
    group = groups.get(key)
    if group is None:
        group = groups[key] = _Group(f"G{len(groups) + 1:07d}", lon, lat)
    length = sum(float(p["length_m"] or 0.0) for p in pieces)
    homes, jobs = _per_sq_mi(row, "setting_homes"), _per_sq_mi(row, "setting_jobs")
    group.add(int(row["osm_way_id"]), length, row["volume_aadt"], estimate, homes, jobs)
    return group, length


def export_rated(
    out: Path, areas: Sequence[str], schema: str, pbf: Path, say: Callable[[str], None] = print
) -> int:
    """Write the streets our raters have rated, with their levels; returns how many groups. A way
    whose pieces differ by a level or more is left out: its facts can't say which is meant."""
    areas = list(dict.fromkeys(areas))
    out.mkdir(parents=True, exist_ok=True)
    groups: dict[str, _Group] = {}
    tagged, at, tags = _tagged(pbf), 0, {}
    with contextlib.closing(_pieces(schema, boxes_of(areas))) as rows:
        for seen, pieces in enumerate(_ways(rows), 1):
            if seen % 1_000_000 == 0:
                say(f"  {seen:,} ways read, {len(groups):,} groups")
            if not all((p["stress_adjustment_id"] or "").startswith(RATERS) for p in pieces):
                continue
            way, area = int(pieces[0]["osm_way_id"]), _area(pieces[0])
            while at < way:
                at, tags = next(tagged, (1 << 63, {}))
            levels = [p["stress_tier"] + (0.5 if p["stress_half"] else 0) for p in pieces]
            known_street = at == way and tags["highway"] in STREETS and area in areas
            if not known_street or max(levels) - min(levels) >= 1:
                continue
            row = max(pieces, key=lambda p: float(p["length_m"] or 0.0))
            level = row["stress_tier"] + (0.5 if row["stress_half"] else 0)
            _grouped(groups, pieces, row, [area, facts(row, tags), tags, level], tags)
    if not groups:
        raise Refused("the map has no street our raters have rated there")
    part = out / f"{RATED}.part"
    try:
        with gzip.open(part, "wt", encoding="utf-8") as lines:
            for key, group in groups.items():
                area, known, mine, level = json.loads(json.loads(key)[0])
                lines.write(_dump(group.line(area, known, mine) | {"level": level}) + "\n")
        part.replace(out / RATED)
    finally:
        part.unlink(missing_ok=True)
    return len(groups)


def export(
    out: Path, areas: Sequence[str], schema: str, pbf: Path, say: Callable[[str], None] = print
) -> dict:
    """Write the three files to `out`, or none of them; returns the summary."""
    areas = list(dict.fromkeys(areas))
    boxes = boxes_of(areas)
    out.mkdir(parents=True, exist_ok=True)
    counts = {
        a: Counter(on_map=0, to_rate=0, groups=0, already_rated=0, closed_to_bikes=0) for a in areas
    }
    metres: Counter[str] = Counter()
    groups: dict[str, _Group] = {}
    untagged = 0
    parts = {name: out / f"{name}.part" for name in (WAYS, OTHERS, GROUPS, SUMMARY)}
    tagged = _tagged(pbf)
    at, tags = 0, {}
    try:
        with (
            contextlib.closing(_pieces(schema, boxes)) as rows,
            gzip.open(parts[WAYS], "wt", encoding="utf-8") as lines,
            gzip.open(parts[OTHERS], "wt", encoding="utf-8") as others,
        ):
            for seen, pieces in enumerate(_ways(rows), 1):
                if seen % 1_000_000 == 0:
                    say(f"  {seen:,} ways read, {len(groups):,} groups")
                way, area = int(pieces[0]["osm_way_id"]), _area(pieces[0])
                if area not in counts:
                    continue
                count = counts[area]
                count["on_map"] += 1
                row = max(pieces, key=lambda p: float(p["length_m"] or 0.0))
                while at < way:
                    at, tags = next(tagged, (1 << 63, {}))
                mine = tags if at == way else {}
                rated = any(p["stress_adjustment_id"] for p in pieces)
                if rated or row["map_class"] == "barred":
                    count["already_rated" if rated else "closed_to_bikes"] += 1
                    names = {k: v for k, v in mine.items() if k in ("highway", "name", "ref")}
                    others.write(_dump({"tags": names, "line": row["line"]}) + "\n")
                    continue
                untagged += at != way
                known = facts(row, mine)
                lon, lat = float(pieces[0]["lon"]), float(pieces[0]["lat"])
                before = len(groups)
                group, length = _grouped(groups, pieces, row, [area, known, mine], mine)
                count["groups"] += len(groups) - before
                estimate = si._json(row["volume_estimate"])
                homes, jobs = _per_sq_mi(row, "setting_homes"), _per_sq_mi(row, "setting_jobs")
                line = {
                    "osm_way_id": way,
                    "group": group.id,
                    "area": area,
                    "lon": round(lon, 6),
                    "lat": round(lat, 6),
                    "length_m": round(length, 1),
                    "pieces": len(pieces),
                    "facts": known,
                    "tags": mine,
                    "count": row["volume_aadt"],
                    "count_estimate": estimate,
                    "homes_per_sq_mi": homes,
                    "jobs_per_sq_mi": jobs,
                    "line": row["line"],
                }
                lines.write(_dump({k: v for k, v in line.items() if v is not None}) + "\n")
                count["to_rate"] += 1
                metres[area] += length
        empty = [a for a, count in counts.items() if not count["on_map"]]
        if empty:
            raise Refused(f"the map has no road in {', '.join(empty)}")
        to_rate = sum(count["to_rate"] for count in counts.values())
        if untagged > to_rate / 100:
            raise Refused(
                f"{pbf} lacks {untagged:,} of the {to_rate:,} ways: not the map's own extract"
            )
        with gzip.open(parts[GROUPS], "wt", encoding="utf-8") as lines:
            for key, group in groups.items():
                area, known, mine = json.loads(json.loads(key)[0])
                lines.write(_dump(group.line(area, known, mine)) + "\n")
        summary = {
            "areas": {
                a: dict(count) | {"miles": round(metres[a] / METRES_PER_MILE, 1)}
                for a, count in counts.items()
            },
            "ways": to_rate,
            "groups": len(groups),
            "ways_without_tags": untagged,
        }
        parts[SUMMARY].write_text(json.dumps(summary, indent=1) + "\n")
        for name, part in parts.items():
            part.replace(out / name)
    finally:
        for part in parts.values():
            part.unlink(missing_ok=True)
    return summary
