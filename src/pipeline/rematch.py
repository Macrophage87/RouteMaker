"""Re-matching an override whose way left the extract (OWNER-DECISIONS 282).

An override row names an OSM way by id, and OSM ids are not stable: a mapper
splits a way, merges two, or redraws a junction, and the way a row was written
for is gone from the next extract. `apply_stress` and `apply_access` then listed
the id as "matched no way" in a log line, and the owner's correction was not in
force. The Harford Road row (way 424993005, Baltimore) was the first to go this
way: the fresh extract redrew its 43 ft (13.2 m) as 213 ft (64.8 m) of new ways,
1562097553 and 1562097555 (the two carriageways of a short divided section) and
1562097556.

Each override therefore carries a fingerprint of the way it was written for -
its street name, its highway class, its length and its line - stored beside the
row in the reviewed file under `fixtures/overrides/` (the database row holds no
geometry, so the rebuild reads the fingerprint from its image by kind and way
id; a row typed into the admin has none and cannot be re-matched). When a row's
way is missing, `resolve` looks for the ways that now lie along the stored line.

A re-match is applied only when it is unambiguous, and a way is never guessed
at. Every one of these must hold:

- the candidates have the same street name (without its quadrant) and highway
  class as the fingerprint, and each lies along the stored line: at least 90% of
  its length within `tolerance_m` of it, so the way does not run on past it;
- together they cover at least 90% of the stored line, so a split is a match and
  half a street is not;
- each candidate runs the stored line's way (within 30 degrees, over the
  stretch it lies along), so a way across it is not taken for it;
- no two candidates run parallel to each other along the line (two
  carriageways within tolerance of one centreline are two answers, not one):
  their stretches of the line overlap by no more than 2.5 tolerances, nor half
  the shorter stretch, so this holds on a line shorter than 15 m too;
- the candidates add up to the stored length within a factor of 1.25, so a
  short line is not matched by whatever lies around it;
- no other way of that name and class overlaps the line by more than an end-on
  neighbour would (more than 1.25 tolerances: the old way was merged into a
  longer one, or the junction was redrawn, and applying the row to the rest
  would be a guess);
- no target way already carries a row of the same kind with a different value,
  and no two missing rows of one kind claim the same way with different values.

The row then applies to every candidate. A row that fails any test is left
exactly as it was, so the appliers still list its way id as unmatched, and the
failure is named with its reason in the rebuild report. Nothing is dropped
quietly: `RematchReport` has an entry for every row that was missing, and the
rebuild writes it to `<DATA_ROOT>/rebuild/reports/override-rematch.md`.
"""

from __future__ import annotations

import csv
import io
import json
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from routemaker.geo import EARTH_RADIUS_M
from routemaker.streets import street_key

OVERRIDES_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "overrides"
TOLERANCE_M = 6.0
MIN_CONTAINED = 0.9
MIN_COVERAGE = 0.9
SAMPLE_M = 2.0
# Two candidates whose stretches of the stored line (each projected onto it)
# overlap for longer than this many tolerances, or than PARALLEL_SHARE of the
# shorter stretch, are side by side, not end to end: pieces of one split meet at
# a node and their stretches only touch. The share is what makes it work on a
# line shorter than the tolerances alone (2.5 x 6 m = 15 m; ARTERIAL review r0,
# SF2: two 12 m carriageways passed).
PARALLEL_TOLERANCES = 2.5
PARALLEL_SHARE = 0.5
# Each candidate runs within this many degrees of the stored line's direction
# over the stretch it lies along, so a way crossing the line is not taken for it
# (a 12 m footway across a 12 m footway lies within 6 m of it everywhere).
MAX_BEARING_DEG = 30.0
# The candidates' total length is within this factor of the fingerprint's
# `length_m`, either way: a split adds up to the way it was, and a way that only
# shares a short line's surroundings does not.
MAX_LENGTH_RATIO = 1.25
# A candidate shorter than this has no direction worth comparing.
MIN_BEARING_CHORD_M = 2.0
# A way that is not along the line but overlaps it by more than this many
# tolerances is more than an end-on neighbour (which overlaps by about one).
NEIGHBOUR_TOLERANCES = 1.25
SIMPLIFY_M = 1.0
CELL_DEG = 0.005

OUTCOME_REMATCHED = "rematched"
OUTCOME_COVERED = "covered"
OUTCOME_FAILED = "failed"
OUTCOME_DRIFTED = "drifted"


class FingerprintRefused(ValueError):
    """A fixture's fingerprint is malformed."""


# --- Fingerprints -----------------------------------------------------------


def _local(lat0: float):
    kx = math.radians(1.0) * EARTH_RADIUS_M * math.cos(math.radians(lat0))
    ky = math.radians(1.0) * EARTH_RADIUS_M

    def project(lon: float, lat: float) -> tuple[float, float]:
        return (lon * kx, lat * ky)

    return project


def _length_m(coords: Sequence[Sequence[float]]) -> float:
    if len(coords) < 2:
        return 0.0
    project = _local(coords[0][1])
    pts = [project(c[0], c[1]) for c in coords]
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:], strict=False))


def _simplify(pts: list[tuple[float, float]], tolerance: float) -> list[int]:
    """Indexes of the points Douglas-Peucker keeps."""
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        ax, ay = pts[lo]
        bx, by = pts[hi]
        far, far_d = lo, -1.0
        for i in range(lo + 1, hi):
            px, py = pts[i]
            dx, dy = bx - ax, by - ay
            seg2 = dx * dx + dy * dy
            t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > far_d:
                far, far_d = i, d
        if far_d > tolerance:
            keep.add(far)
            stack.extend([(lo, far), (far, hi)])
    return sorted(keep)


def format_line(coords: Iterable[Sequence[float]]) -> str:
    return " ".join(f"{c[0]:.6f},{c[1]:.6f}" for c in coords)


def parse_line(text: str) -> list[tuple[float, float]]:
    pts = []
    for part in text.split():
        lon, lat = part.split(",")
        pts.append((float(lon), float(lat)))
    return pts


def fingerprint_of(tags: Mapping[str, str], coordinates: Sequence[Sequence[float]]) -> dict:
    """The fingerprint of a way: what is needed to find it again."""
    coords = [(c[0], c[1]) for c in coordinates]
    project = _local(coords[0][1])
    keep = _simplify([project(*c) for c in coords], SIMPLIFY_M)
    return {
        "name": tags.get("name") or None,
        "highway": tags.get("highway") or None,
        "length_m": round(_length_m(coords), 1),
        "line": format_line(coords[i] for i in keep),
    }


def fingerprint_problem(value: object) -> str | None:
    """Why `value` is not a fingerprint, or None if it is."""
    if not isinstance(value, dict):
        return "a fingerprint is an object"
    if set(value) != {"name", "highway", "length_m", "line"}:
        return "a fingerprint has exactly name, highway, length_m and line"
    for key in ("name", "highway"):
        if value[key] is not None and (not isinstance(value[key], str) or not value[key].strip()):
            return f"fingerprint {key} is text or null"
    length = value["length_m"]
    if not isinstance(length, int | float) or isinstance(length, bool) or length <= 0:
        return "fingerprint length_m is a positive number"
    if not isinstance(value["line"], str):
        return "fingerprint line is a string of lon,lat pairs"
    try:
        pts = parse_line(value["line"])
    except ValueError:
        return "fingerprint line is a string of lon,lat pairs"
    if len(pts) < 2 or not all(-180 <= lon <= 180 and -90 <= lat <= 90 for lon, lat in pts):
        return "fingerprint line has two or more points on the earth"
    return None


def load_fingerprints(
    directory: Path | str | None = None, kind: str | None = None
) -> dict[tuple[str, int], dict]:
    """{(kind, way id): fingerprint} from every override file in `directory`:
    a row's own `fingerprint`, and the `superseded` list's entries for ways a
    file re-pointed (a row already loaded in the database still names them).
    `kind` is the kind of a folder whose rows name none (the curated speed limits
    and bike lanes, `resolve_keyed`)."""
    found: dict[tuple[str, int], dict] = {}
    for path in sorted(Path(directory or OVERRIDES_DIR).glob("*.json")):
        document = json.loads(path.read_text())
        if not isinstance(document, dict):
            continue
        from pipeline.overrides import file_rows

        entries = [*file_rows(document), *document.get("superseded", [])]
        for index, entry in enumerate(entries):
            fingerprint = entry.get("fingerprint") if isinstance(entry, dict) else None
            if fingerprint is None:
                continue
            where = f"{path.name} entry {index}"
            problem = fingerprint_problem(fingerprint)
            if problem:
                raise FingerprintRefused(f"{where}: {problem}")
            row_kind, way_id = entry.get("kind", kind), entry.get("osm_way_id")
            if (
                not isinstance(way_id, int)
                or isinstance(way_id, bool)
                or not isinstance(row_kind, str)
            ):
                raise FingerprintRefused(f"{where}: a fingerprint needs the row's kind and way id")
            found[(row_kind, way_id)] = fingerprint
    return found


# --- Matching ---------------------------------------------------------------


class _Line:
    """A polyline in local metres, with distance and sampling."""

    def __init__(self, coords: Sequence[Sequence[float]], lat0: float) -> None:
        project = _local(lat0)
        self.pts = [project(c[0], c[1]) for c in coords]
        self.segs = [(a, b) for a, b in zip(self.pts, self.pts[1:], strict=False)]

    def distance(self, p: tuple[float, float]) -> float:
        return self.locate(p)[1]

    @property
    def length(self) -> float:
        return sum(math.dist(a, b) for a, b in self.segs)

    def locate(self, p: tuple[float, float]) -> tuple[float, float]:
        """(how far along the line, how far from it) of the nearest point to `p`."""
        best, best_along, run = math.inf, 0.0, 0.0
        for (ax, ay), (bx, by) in self.segs:
            dx, dy = bx - ax, by - ay
            seg2 = dx * dx + dy * dy
            t = (
                0.0
                if seg2 == 0
                else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / seg2))
            )
            d = math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))
            if d < best:
                best, best_along = d, run + t * math.sqrt(seg2)
            run += math.sqrt(seg2)
        return best_along, best

    def point_at(self, along: float) -> tuple[float, float]:
        run = 0.0
        for (ax, ay), (bx, by) in self.segs:
            seg = math.dist((ax, ay), (bx, by))
            if seg > 0 and run + seg >= along:
                t = (along - run) / seg
                return (ax + (bx - ax) * t, ay + (by - ay) * t)
            run += seg
        return self.pts[-1]

    def samples(self, step: float = SAMPLE_M) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for (ax, ay), (bx, by) in self.segs:
            n = max(1, int(math.dist((ax, ay), (bx, by)) // step))
            out.extend((ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n))
        if self.pts:
            out.append(self.pts[-1])
        return out


def _share_within(samples: list[tuple[float, float]], line: _Line, tolerance: float) -> float:
    if not samples:
        return 0.0
    return sum(1 for s in samples if line.distance(s) <= tolerance) / len(samples)


def _bbox(coords: Sequence[Sequence[float]]) -> tuple[float, float, float, float]:
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    return min(lons), min(lats), max(lons), max(lats)


def _pad_deg(tolerance_m: float, lat: float) -> float:
    """The tolerance in degrees, as a bounding-box pad: a degree of longitude is
    shorter than one of latitude by cos(lat), so it is the longitude's, used for
    both (a prefilter may take too much, never too little)."""
    return tolerance_m / (111_000.0 * math.cos(math.radians(lat)))


def _cells(box: tuple[float, float, float, float], pad: float):
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    for i in range(int(x0 // CELL_DEG), int(x1 // CELL_DEG) + 1):
        for j in range(int(y0 // CELL_DEG), int(y1 // CELL_DEG) + 1):
            yield (i, j)


@dataclass(frozen=True)
class Match:
    """What `find` concluded for one fingerprint."""

    way_ids: tuple[int, ...]
    reason: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.way_ids)


def find(
    fingerprint: Mapping,
    nearby: Iterable,
    tolerance_m: float = TOLERANCE_M,
) -> Match:
    """The ways in `nearby` that now stand for the fingerprinted way, if that
    is unambiguous (see the module's rules). `nearby` is any iterable of ways
    with `osm_id`, `tags` and `coordinates`; it need not be pre-filtered."""
    points = parse_line(fingerprint["line"])
    lat0 = points[0][1]
    target = _Line(points, lat0)
    target_samples = target.samples()
    pad = _pad_deg(tolerance_m, lat0)
    box = _bbox(points)
    want_name = street_key(fingerprint["name"])
    want_highway = fingerprint["highway"]
    candidates: list[tuple[object, _Line, list[tuple[float, float]]]] = []
    overreach: list[int] = []
    for way in nearby:
        if len(way.coordinates) < 2:
            continue
        if street_key(way.tags.get("name")) != want_name:
            continue
        if want_highway is not None and way.tags.get("highway") != want_highway:
            continue
        wbox = _bbox(way.coordinates)
        if (
            wbox[2] < box[0] - pad
            or wbox[0] > box[2] + pad
            or wbox[3] < box[1] - pad
            or wbox[1] > box[3] + pad
        ):
            continue
        line = _Line(way.coordinates, lat0)
        samples = line.samples()
        near = sum(1 for s in samples if target.distance(s) <= tolerance_m)
        if near / len(samples) >= MIN_CONTAINED:
            candidates.append((way, line, samples))
        elif near * SAMPLE_M > NEIGHBOUR_TOLERANCES * tolerance_m:
            overreach.append(way.osm_id)
    if overreach:
        return Match(
            (),
            "way "
            + ", ".join(str(i) for i in sorted(overreach))
            + " of that name runs along part of it without lying along it (merged into a longer "
            "way, or redrawn); applying the row to the rest would guess",
        )
    if not candidates:
        return Match((), "no way of that name and highway class lies along the stored line")
    covered = sum(
        1
        for s in target_samples
        if any(line.distance(s) <= tolerance_m for _, line, _ in candidates)
    )
    if covered / len(target_samples) < MIN_COVERAGE:
        return Match(
            (),
            f"the ways along it cover only {covered / len(target_samples):.0%} of the stored line",
        )
    # Where along the stored line each candidate lies, and whether it runs the
    # line's way there rather than across it.
    spans: list[tuple[object, float, float]] = []
    for way, line, _ in candidates:
        lo, hi = sorted((target.locate(line.pts[0])[0], target.locate(line.pts[-1])[0]))
        chord = (line.pts[-1][0] - line.pts[0][0], line.pts[-1][1] - line.pts[0][1])
        if math.hypot(*chord) >= MIN_BEARING_CHORD_M:
            a, b = target.point_at(lo), target.point_at(hi)
            along = (b[0] - a[0], b[1] - a[1])
            span = math.hypot(*along)
            cosine = (
                abs(chord[0] * along[0] + chord[1] * along[1]) / (math.hypot(*chord) * span)
                if span > 0
                else 0.0
            )
            off = math.degrees(math.acos(min(1.0, cosine)))
            if off > MAX_BEARING_DEG:
                return Match(
                    (),
                    f"way {way.osm_id} crosses the stored line ({off:.0f} degrees off its "
                    "direction) rather than running along it",
                )
        spans.append((way, lo, hi))
    for i, (a, a_lo, a_hi) in enumerate(spans):
        for b, b_lo, b_hi in spans[i + 1 :]:
            overlap = min(a_hi, b_hi) - max(a_lo, b_lo)
            shorter = min(a_hi - a_lo, b_hi - b_lo)
            if overlap > min(PARALLEL_TOLERANCES * tolerance_m, PARALLEL_SHARE * shorter):
                return Match(
                    (),
                    f"ways {a.osm_id} and {b.osm_id} both lie along it, side by side, so it is "
                    "not one answer",
                )
    total = sum(line.length for _, line, _ in candidates)
    stored = float(fingerprint["length_m"])
    if not stored / MAX_LENGTH_RATIO <= total <= stored * MAX_LENGTH_RATIO:
        return Match(
            (),
            f"the ways along it add up to {total:.0f} m against the {stored:.0f} m the row was "
            "written for",
        )
    return Match(tuple(sorted(way.osm_id for way, _, _ in candidates)))


def still_matches(fingerprint: Mapping, way, tolerance_m: float = TOLERANCE_M) -> bool:
    """Whether a present way is still the fingerprinted one: same name and
    class, and its line and the stored line within tolerance of each other."""
    if street_key(way.tags.get("name")) != street_key(fingerprint["name"]):
        return False
    if fingerprint["highway"] not in (None, way.tags.get("highway")):
        return False
    if len(way.coordinates) < 2:
        return False
    points = parse_line(fingerprint["line"])
    target = _Line(points, points[0][1])
    line = _Line(way.coordinates, points[0][1])
    return (
        _share_within(line.samples(), target, tolerance_m) >= MIN_CONTAINED
        and _share_within(target.samples(), line, tolerance_m) >= MIN_COVERAGE
    )


# --- Resolving a rebuild's rows ---------------------------------------------


@dataclass(frozen=True)
class Entry:
    kind: str
    old_way_id: int
    outcome: str
    new_way_ids: tuple[int, ...] = ()
    reason: str = ""
    name: str | None = None


@dataclass(frozen=True)
class RematchReport:
    """One entry per override row whose way was missing, plus the rows whose way
    is present but no longer looks like the way they were written for."""

    entries: tuple[Entry, ...] = ()
    rows: int = 0
    with_fingerprint: int = 0

    def of(self, outcome: str) -> tuple[Entry, ...]:
        return tuple(e for e in self.entries if e.outcome == outcome)

    @property
    def rematched(self) -> tuple[Entry, ...]:
        return self.of(OUTCOME_REMATCHED)

    @property
    def failed(self) -> tuple[Entry, ...]:
        return self.of(OUTCOME_FAILED)

    def summary(self) -> str:
        failed = self.failed
        named = ", ".join(f"{e.kind} {e.old_way_id}" for e in failed[:20])
        if len(failed) > 20:
            named += f" and {len(failed) - 20} more"
        return (
            f"override re-match: {self.rows} rows, {self.with_fingerprint} with a fingerprint; "
            f"{len(self.rematched)} re-matched, {len(self.of(OUTCOME_COVERED))} already covered, "
            f"{len(failed)} failed"
            + (f" ({named})" if failed else "")
            + (
                f"; {len(self.of(OUTCOME_DRIFTED))} present rows drifted"
                if self.of(OUTCOME_DRIFTED)
                else ""
            )
        )

    def to_csv(self) -> str:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["kind", "old_way_id", "outcome", "new_way_ids", "name", "reason"])
        for e in self.entries:
            writer.writerow(
                [
                    e.kind,
                    e.old_way_id,
                    e.outcome,
                    " ".join(map(str, e.new_way_ids)),
                    e.name or "",
                    e.reason,
                ]
            )
        return out.getvalue()

    def to_markdown(self) -> str:
        lines = [
            "# Override re-match report",
            "",
            "Written by the rebuild (`pipeline.rematch`, OWNER-DECISIONS 282). An approved "
            "override row names a way by id; where the id is no longer in the extract, the row "
            "is re-matched by the stored geometry and street name, and only when that is "
            "unambiguous. Every row that was missing is listed; a failed row is left unapplied "
            "and still counted as unmatched.",
            "",
            f"- Rows read: {self.rows}; with a stored fingerprint: {self.with_fingerprint}",
            f"- Re-matched: {len(self.rematched)}; already covered by a row on the new way: "
            f"{len(self.of(OUTCOME_COVERED))}; failed: {len(self.failed)}; present but drifted: "
            f"{len(self.of(OUTCOME_DRIFTED))}",
            "",
        ]
        if not self.entries:
            lines.append("Every override row's way is in the extract.")
        else:
            lines += [
                "| Kind | Old way | Outcome | New ways | Street | Reason |",
                "|---|---|---|---|---|---|",
            ]
            for e in self.entries:
                lines.append(
                    f"| {e.kind} | {e.old_way_id} | {e.outcome} "
                    f"| {' '.join(map(str, e.new_way_ids))} | {e.name or ''} | {e.reason} |"
                )
        return "\n".join(lines) + "\n"


# What a present way's drift from its row's fingerprint is (`drift`).
DRIFT_TAGS = "tags"  # the same line, but its name or class changed
DRIFT_SPLIT = "split"  # a piece of the line: OSM split the way and gave the rest new ids
DRIFT_MERGED = "merged"  # it runs on past the line: OSM merged another way into it
DRIFT_REDRAWN = "redrawn"  # about as long, but its line moved (a realignment)


def drift(fingerprint: Mapping, way, tolerance_m: float = TOLERANCE_M) -> str | None:
    """How a way still under its row's id differs from the fingerprint the row was
    written for, or None where it is still that way (`still_matches`).

    By line first, then by length: a way whose line lies along the stored line and
    covers it has drifted in its tags only (`DRIFT_TAGS`); one shorter than the
    stored length by more than MAX_LENGTH_RATIO is a split (`DRIFT_SPLIT`), one
    longer by as much a merge (`DRIFT_MERGED`); anything else was redrawn
    (`DRIFT_REDRAWN`), which a re-surveyed alignment a few metres over also is.
    OSM keeps one of the ids in a split and in a merge, so until hunt D1
    (2026-11-08) such a row was only reported, and applied by id to whatever the id
    had become: half the road in a split, the absorbed road too in a merge."""
    if still_matches(fingerprint, way, tolerance_m):
        return None
    if len(way.coordinates) < 2:
        return DRIFT_REDRAWN
    points = parse_line(fingerprint["line"])
    target = _Line(points, points[0][1])
    line = _Line(way.coordinates, points[0][1])
    if (
        _share_within(line.samples(), target, tolerance_m) >= MIN_CONTAINED
        and _share_within(target.samples(), line, tolerance_m) >= MIN_COVERAGE
    ):
        return DRIFT_TAGS
    stored = float(fingerprint["length_m"])
    if line.length * MAX_LENGTH_RATIO < stored:
        return DRIFT_SPLIT
    if line.length > stored * MAX_LENGTH_RATIO:
        return DRIFT_MERGED
    return DRIFT_REDRAWN


# The keys and values of an access row that close the way to bicycles. Such a row
# stays on a merged way (it closes more of the road than it was written for): unclear
# bike access is closed (OWNER-DECISIONS 330), so a merge does not reopen it.
_CLOSING_KEYS = ("access", "vehicle", "bicycle")
_CLOSING_VALUES = frozenset({"no", "private", "dismount"})


def _closes(row) -> bool:
    value = getattr(row, "value", None)
    return (
        getattr(row, "kind", None) == "access"
        and isinstance(value, Mapping)
        and any(value.get(key) in _CLOSING_VALUES for key in _CLOSING_KEYS)
    )


# The lowest tier of an owner's stress row that stays on a merged way: LTS 4 and Avoid,
# like a closing access row, warn of more road than the row was written for rather than
# vouching for it. Only a calmer row stops spreading (review of hunt D1).
_KEPT_STRESS_TIER = 4


def _warns(row) -> bool:
    """Whether a row stays on a way OSM merged another way into: an access row that closes
    the way to bicycles (`_closes`), or a stress row at LTS 4 or Avoid."""
    if _closes(row):
        return True
    value = getattr(row, "value", None)
    if getattr(row, "kind", None) != "stress" or not isinstance(value, Mapping):
        return False
    tier = value.get("tier")
    return isinstance(tier, int) and not isinstance(tier, bool) and tier >= _KEPT_STRESS_TIER


def _nearby(
    lines: Mapping[int, Sequence[tuple[float, float]]],
    ways_by_id: Mapping[int, object],
    tolerance_m: float,
) -> dict[int, list]:
    """For each key's stored line, the extract's ways near it: one pass over the extract."""
    wanted: dict[tuple[int, int], list[int]] = defaultdict(list)
    for key, points in lines.items():
        for cell in _cells(_bbox(points), _pad_deg(tolerance_m, points[0][1])):
            wanted[cell].append(key)
    nearby: dict[int, list] = defaultdict(list)
    if wanted:
        for way in ways_by_id.values():
            if len(way.coordinates) < 2:
                continue
            hit: set[int] = set()
            for cell in _cells(_bbox(way.coordinates), 0.0):
                hit.update(wanted.get(cell, ()))
            for key in hit:
                nearby[key].append(way)
    return nearby


def resolve(
    rows: Sequence,
    ways_by_id: Mapping[int, object],
    fingerprints: Mapping[tuple[str, int], dict] | None = None,
    tolerance_m: float = TOLERANCE_M,
) -> tuple[list, RematchReport]:
    """`rows` with every row whose way is missing from the extract re-pointed at
    the ways that now stand for it, where that is unambiguous; and the report.
    Rows are `pipeline.overrides.Override` values (a `fingerprint` of their own
    wins over the fixtures'). A failed row is returned unchanged.

    A row whose way is present but has drifted from its fingerprint (`drift`; hunt
    D1, 2026-11-08):

    - its tags only, or its line redrawn at about its length: it still applies to
      the way, and is reported `drifted`;
    - split: it applies to the piece under its id and to the pieces that now lie
      along the rest of its line, found as for a missing row (`find`, which the
      piece itself passes), reported `rematched`; where they cannot be found
      unambiguously it applies to its own piece only, which lies on its line, and
      is reported `drifted` with the reason;
    - merged into a longer way: it is not applied, since it would cover road it was
      not written for, and is reported `failed` for the owner to re-point; an access
      row that closes the way to bicycles (OWNER-DECISIONS 330) and a stress row at LTS 4
      or Avoid still apply (`_warns`).

    A row set by hand that has only an older file's fingerprint (`fingerprint_is_older`)
    applies to its way as it is; the file's line serves only where the way is missing. One
    whose fingerprint has no class (`core.stress_edits.shapes_at_edit`: the live map keeps
    none) takes its way's own name and class, and any class where the way is missing. That row
    was set by hand too, so it stays on a merged way and is reported `drifted`.
    """
    fingerprints = fingerprints if fingerprints is not None else {}

    def fingerprint_for(row):
        own = getattr(row, "fingerprint", None)
        if own is not None:
            way = ways_by_id.get(row.osm_way_id)
            if own["highway"] is None and way is not None:
                return {
                    **own,
                    "name": way.tags.get("name") or None,
                    "highway": way.tags.get("highway") or None,
                }
            return own
        return fingerprints.get((row.kind, row.osm_way_id))

    entries: list[Entry] = []
    with_fingerprint = sum(1 for row in rows if fingerprint_for(row) is not None)
    missing = [row for row in rows if row.osm_way_id not in ways_by_id]
    # The present rows a split left on a piece, re-matched with the missing ones, and the
    # merged rows that are not applied, by the row's identity.
    split: list = []
    dropped: set[int] = set()

    for row in rows:
        fp = fingerprint_for(row)
        way = ways_by_id.get(row.osm_way_id)
        if way is None or fp is None:
            continue
        kind = drift(fp, way, tolerance_m)
        if kind is None:
            continue
        if getattr(row, "fingerprint_is_older", False):
            if kind in (DRIFT_SPLIT, DRIFT_MERGED):
                entries.append(
                    Entry(
                        row.kind,
                        row.osm_way_id,
                        OUTCOME_DRIFTED,
                        (row.osm_way_id,),
                        "OSM split or merged the way since a file rated it, and the row was set "
                        "by hand after the file: it applies to this way alone",
                        fp["name"],
                    )
                )
            continue
        if kind == DRIFT_SPLIT:
            split.append(row)
            continue
        own = getattr(row, "fingerprint", None)
        if kind == DRIFT_MERGED and own is not None and own["highway"] is None:
            entries.append(
                Entry(
                    row.kind,
                    row.osm_way_id,
                    OUTCOME_DRIFTED,
                    (row.osm_way_id,),
                    "OSM merged another way into this one since the row was set by hand: it "
                    "applies to the way as it is now",
                    fp["name"],
                )
            )
            continue
        if kind == DRIFT_MERGED and not _warns(row):
            dropped.add(id(row))
            entries.append(
                Entry(
                    row.kind,
                    row.osm_way_id,
                    OUTCOME_FAILED,
                    (),
                    "the way now runs on past the line the row was written for (OSM merged "
                    "another way into it), so the row is not applied: it would cover road it "
                    "was not written for; re-point it at the way it meant",
                    fp["name"],
                )
            )
            continue
        why = {
            DRIFT_TAGS: "its name or class no longer match the fingerprint",
            DRIFT_REDRAWN: "its line was redrawn at about the length the row was written for",
            DRIFT_MERGED: "it runs on past the stored line (a merge), and the row closes it "
            "to bicycles (OWNER-DECISIONS 330) or rates it LTS 4 or Avoid, so it stays",
        }[kind]
        entries.append(
            Entry(
                row.kind,
                row.osm_way_id,
                OUTCOME_DRIFTED,
                (row.osm_way_id,),
                f"the way is in the extract but {why}; the row still applies to it",
                fp["name"],
            )
        )

    pending = [*missing, *split]
    prints: dict[int, dict] = {}
    for index, row in enumerate(pending):
        fp = fingerprint_for(row)
        if fp is not None:
            prints[index] = fp
    nearby = _nearby(
        {index: parse_line(fp["line"]) for index, fp in prints.items()}, ways_by_id, tolerance_m
    )
    found: dict[int, Match] = {
        index: find(fp, nearby.get(index, ()), tolerance_m) for index, fp in prints.items()
    }
    for index in range(len(missing), len(pending)):
        # A split row's re-match must keep its own piece; one that does not is no answer.
        row = pending[index]
        if found[index].ok and row.osm_way_id not in found[index].way_ids:
            found[index] = Match((), f"the ways along the line leave out way {row.osm_way_id}")

    # Targets, to refuse a re-match that would collide with another row.
    present: dict[tuple[str, int], object] = {
        (row.kind, row.osm_way_id): row for row in rows if row.osm_way_id in ways_by_id
    }
    claims: dict[tuple[str, int], list[int]] = defaultdict(list)
    for index, match in found.items():
        for way_id in match.way_ids:
            claims[(pending[index].kind, way_id)].append(index)

    def fail(row, is_split: bool, name: str | None, reason: str) -> None:
        if is_split:
            entries.append(
                Entry(
                    row.kind,
                    row.osm_way_id,
                    OUTCOME_DRIFTED,
                    (row.osm_way_id,),
                    "the way is in the extract but is a piece of the line the row was "
                    "written for (OSM split it); the row applies to this piece only, as "
                    f"the rest was not re-matched: {reason}",
                    name,
                )
            )
        else:
            entries.append(Entry(row.kind, row.osm_way_id, OUTCOME_FAILED, (), reason, name))

    resolved: dict[int, list] = {}
    for index, row in enumerate(pending):
        is_split = index >= len(missing)
        fp = prints.get(index)
        name = fp["name"] if fp else None

        if fp is None:
            fail(
                row,
                is_split,
                name,
                "no fingerprint is stored for this row; it cannot be re-matched",
            )
            continue
        match = found[index]
        if not match.ok:
            fail(row, is_split, name, match.reason)
            continue
        problem = ""
        for way_id in match.way_ids:
            other = present.get((row.kind, way_id))
            if other is not None and other is not row and other.value != row.value:
                problem = f"way {way_id} already carries a {row.kind} row with a different value"
                break
            rivals = [i for i in claims[(row.kind, way_id)] if i != index]
            if any(pending[i].value != row.value for i in rivals):
                problem = (
                    f"way {way_id} is also claimed by another {row.kind} row with a different value"
                )
                break
        if problem:
            fail(row, is_split, name, problem)
            continue
        new_ids = tuple(way_id for way_id in match.way_ids if (row.kind, way_id) not in present)
        if not new_ids:
            entries.append(
                Entry(
                    row.kind,
                    row.osm_way_id,
                    OUTCOME_COVERED,
                    match.way_ids,
                    "every way along it already carries an identical row",
                    name,
                )
            )
            resolved[index] = [row] if is_split else []
            continue
        entries.append(
            Entry(
                row.kind,
                row.osm_way_id,
                OUTCOME_REMATCHED,
                match.way_ids,
                "OSM split the way; the row applies to every piece along its line"
                if is_split
                else "",
                name,
            )
        )
        resolved[index] = [
            *([row] if is_split else []),
            *(replace(row, osm_way_id=way_id) for way_id in new_ids),
        ]

    by_row = {id(row): index for index, row in enumerate(pending)}
    emitted: set[tuple[str, int]] = set()
    out: list = []
    for row in rows:
        if id(row) in dropped:
            continue
        index = by_row.get(id(row))
        if index is None or index not in resolved:
            out.append(row)
            continue
        for new in resolved[index]:
            key = (new.kind, new.osm_way_id)
            if new is row or key not in emitted:
                emitted.add(key)
                out.append(new)
    report = RematchReport(
        entries=tuple(sorted(entries, key=lambda e: (e.outcome, e.kind, e.old_way_id))),
        rows=len(rows),
        with_fingerprint=with_fingerprint,
    )
    return out, report


def resolve_keyed(
    kind: str,
    values: Mapping[int, object],
    fingerprints: Mapping[int, dict],
    ways_by_id: Mapping[int, object],
    tolerance_m: float = TOLERANCE_M,
) -> tuple[dict[int, object], RematchReport]:
    """`resolve` for a curated table keyed by way id with no row of its own: the
    curated speed limits (`routemaker.speed_corrections`) and bike lanes
    (`routemaker.bike_lanes`), each row's value by way id, with the fingerprints
    their files store (`load_fingerprints(directory, kind)`). The same rules: a
    missing or split way's value reaches the ways that now lie along its line where
    that is unambiguous, a merged way's is not applied, and a row with no
    fingerprint is applied by id as before. Hunt D1 (2026-11-08): these were joined
    on the id alone, so a split Sligo Creek Parkway way's new piece went back to the
    default speed and its LTS."""

    @dataclass(frozen=True)
    class _Row:
        kind: str
        osm_way_id: int
        value: object
        fingerprint: dict | None

    rows = [_Row(kind, way_id, value, fingerprints.get(way_id)) for way_id, value in values.items()]
    out, report = resolve(rows, ways_by_id, tolerance_m=tolerance_m)
    # A missing row nothing re-matched is kept under its id, as before, so the
    # caller's "not applied" warning still names it.
    return {row.osm_way_id: row.value for row in out}, report
