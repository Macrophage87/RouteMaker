"""A labeled traffic estimate for each road no agency counted, for the road panel and the raters.

Stephen, 2026-12-23: "no traffic count roads should have estimated traffic counts from census
data and lookups". A road an agency counted keeps its count alone (`segment.volume_aadt`); any
other road, but not a path, service road, ramp or freeway, gets the first of these that speaks:

1. `hpms`: the figure its state reported to the Federal Highway Administration (`routemaker.hpms`),
   where the reported line runs along the road, no name disagrees, and the two are the same sort
   of road (`same_sort`: a freeway's figure never goes to a side street). `average` marks a
   figure that is probably one number for many roads.
2. `census`: what this build's own counted roads of the same kind carry (`Table`): the median, and
   the range eight in ten of them fall in. The kind is the road class, town or country, lanes,
   posted speed, and homes and jobs within half a mile (`routemaker.setting`), in the road's own
   state; where fewer than `MIN_ROADS` counted roads are that alike, a looser kind is asked
   (`LEVELS`), and where even the loosest has too few, the road gets no estimate.

Counted small roads are often the busier ones, so a Census estimate may run high on a quiet one.

Information only, and made after the levels are set (WRITE_SEGMENTS): no level, price, junction
charge, graph tag or evidence grade reads it. `segment.volume_estimate` holds `{"aadt", "low",
"high", "source", "year", "average", "maryland"}`, null-valued keys left out; `maryland` marks one
made from Maryland's counts, which the open data download leaves out as it does the counts.
"""

from __future__ import annotations

import gzip
import json
import logging
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from routemaker import agency_roads, divided, hpms, mdot_aadt
from routemaker.streets import street_key

from . import conflation
from .chunks import STATE_FIPS

logger = logging.getLogger(__name__)

HPMS = "hpms"
CENSUS = "census"
MARYLAND_FIPS = STATE_FIPS["MD"]

# The road classes that get an estimate. A freeway takes part in the matching, so its figure
# goes to it and not to a street beside it, but needs no estimate: bicycles are off it.
CLASSES = frozenset(
    {"trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street"}
)
SMALL = frozenset({"unclassified", "residential", "living_street"})
LARGE = frozenset({"trunk", "primary"})

# Our defaults, unmeasured but for the check in docs/SOURCES.md ("HPMS"): the fewest separate
# counted roads a Census estimate rests on, the share of them its range leaves out at each end,
# and the bands of homes and of jobs a square mile.
MIN_ROADS = 20
TAIL = 0.1
HOME_BANDS = (250, 1_000, 4_000, 10_000)
JOB_BANDS = (250, 1_000, 4_000, 10_000)


# --- the federal lookup ----------------------------------------------------------------------


@dataclass(frozen=True)
class HpmsFeature(conflation.AgencyFeature):
    """One HPMS line with what says how far to trust its figure."""

    functional_class: int | None = None
    average: bool = False
    state: int | None = None


def load(path: Path) -> list[HpmsFeature]:
    """The installed HPMS lines, or none (with a warning) where not installed."""
    if not path.exists():
        logger.warning(
            "%s is absent, so roads no agency counted get a Census estimate only. Install it "
            "with scripts/install_reference_data.py --hpms",
            path,
        )
        return []
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        return [feature(json.loads(line)) for line in lines]


def feature(row: Mapping) -> HpmsFeature:
    return HpmsFeature(
        feature_id=row["id"],
        coordinates=[tuple(c) for c in row["coordinates"]],
        aadt=int(row["aadt"]),
        source=HPMS,
        year=row.get("year"),
        agency=HPMS,
        name=row.get("name"),
        ref=row.get("ref"),
        functional_class=row.get("class"),
        average=bool(row.get("average")),
        state=row.get("state"),
    )


def same_sort(tags: Mapping[str, str], line: HpmsFeature) -> bool:
    """Whether a way and an HPMS line are the same sort of road: yes where a street name or a
    route number says so; otherwise a freeway's line (functional class 1 or 2) needs a trunk or
    primary road, a principal arterial's (3) more than a side street, and a local street's (7)
    no more than a tertiary road."""
    if agency_roads.names_agree(tags.get("name"), line.name) is True:
        return True
    if conflation._refs(tags.get("ref")) & conflation._refs(line.ref):
        return True
    highway, functional = tags.get("highway"), line.functional_class
    if functional in (1, 2):
        return highway in LARGE
    if functional == 3:
        return highway not in SMALL
    if functional == hpms.LOCAL:
        return highway in SMALL or highway == "tertiary"
    return True


def lookup(ways: Sequence, lines: Sequence[HpmsFeature], wanted: set[int]) -> dict[int, dict]:
    """The HPMS estimate of each wanted way a line runs along (`conflation.conflate`, the count
    lines' own matching). Every road takes part, counted or not, so a counted road's line is
    taken by that road and never by the uncounted street beside it; ramps and service roads
    take none."""
    roads = [
        way
        for way in ways
        if way.tags.get("highway") in CLASSES or way.tags.get("highway") == "motorway"
    ]
    if not lines or not roads:
        return {}
    names = {way.osm_id: (way.tags.get("name"), way.tags.get("ref")) for way in roads}
    result = conflation.conflate(
        [(way.osm_id, way.coordinates, False) for way in roads],
        lines,
        freeway={way.osm_id for way in roads if way.tags["highway"] == "motorway"},
        layers={way.osm_id: conflation.way_layer(way.tags) for way in roads},
        names=names,
    )
    matched = dict(result.matched)
    matched.update(
        conflation.share_with_carriageways(
            result,
            divided.carriageways(roads),
            {way_id: name for way_id, (name, _ref) in names.items()},
            {HPMS},
        )
    )
    by_id = {line.feature_id: line for line in lines}
    out = {}
    for way in roads:
        match = matched.get(way.osm_id)
        if match is None or way.osm_id not in wanted:
            continue
        line = by_id[match.feature_id]
        if same_sort(way.tags, line):
            out[way.osm_id] = _estimate(
                line.aadt,
                HPMS,
                year=line.year,
                average=line.average,
                maryland=line.state == MARYLAND_FIPS,
            )
    return out


def _estimate(aadt: int, source: str, **more) -> dict:
    """The stored record, null and false values left out."""
    return {"aadt": aadt, "source": source} | {k: v for k, v in more.items() if v}


# --- the Census estimate ---------------------------------------------------------------------


@dataclass(frozen=True)
class Road:
    """What the Census estimate reads of a road; None where not known."""

    state: str | None
    highway: str
    urban: bool
    lanes: int | None = None
    speed_mph: int | None = None
    homes: float | None = None  # a square mile, within half a mile
    jobs: float | None = None


def _band(value: float | None, edges: Sequence[int]) -> int | None:
    return None if value is None else sum(value >= edge for edge in edges)


def _highway(road: Road) -> str:
    return "residential" if road.highway == "living_street" else road.highway


def _lanes(road: Road) -> int:
    """One lane each way unless a record says more."""
    return min(road.lanes or 1, 3)


def _speed(road: Road) -> int | None:
    return None if road.speed_mph is None else min(max(road.speed_mph // 10, 2), 5)


# The kinds asked, closest first. Each keeps the road class, and town or country.
LEVELS: tuple[Callable[[Road], tuple], ...] = (
    lambda r: (
        r.state,
        _lanes(r),
        _speed(r),
        _band(r.homes, HOME_BANDS),
        _band(r.jobs, JOB_BANDS),
    ),
    lambda r: (r.state, _lanes(r), _band(r.homes, HOME_BANDS), _band(r.jobs, JOB_BANDS)),
    lambda r: (_lanes(r), _band(r.homes, HOME_BANDS), _band(r.jobs, JOB_BANDS)),
    lambda r: (r.state, _lanes(r)),
    lambda r: (_lanes(r),),
)


def _quantile(ordered: Sequence[int], share: float) -> int:
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def rounded(count: float) -> int:
    """To two figures, as an estimate should read: 1,234 is 1,200."""
    whole = int(round(count))
    step = 10 ** max(1, len(str(whole)) - 2)
    return max(10, int(round(whole / step)) * step)


class Table:
    """Counts by kind of road, from the roads this build has counts for."""

    def __init__(self, counted: Iterable[tuple[Road, int, object, bool]]) -> None:
        """`counted` is (road, count, the street it is, whether the count is Maryland's). Ways of
        one street with one count are one road, so a long street cut into forty ways does not
        speak forty times."""
        kinds: list[dict[tuple, dict[tuple, bool]]] = [defaultdict(dict) for _ in LEVELS]
        for road, count, street, maryland in counted:
            for kind, level in zip(kinds, LEVELS, strict=True):
                kind[(_highway(road), road.urban, *level(road))][(count, street)] = maryland
        self.kinds = [
            {
                key: (sorted(count for count, _street in roads), any(roads.values()))
                for key, roads in kind.items()
                if len(roads) >= MIN_ROADS
            }
            for kind in kinds
        ]

    def estimate(self, road: Road) -> dict | None:
        for kind, level in zip(self.kinds, LEVELS, strict=True):
            found = kind.get((_highway(road), road.urban, *level(road)))
            if found:
                counts, maryland = found
                return _estimate(
                    rounded(_quantile(counts, 0.5)),
                    CENSUS,
                    low=rounded(_quantile(counts, TAIL)),
                    high=rounded(_quantile(counts, 1 - TAIL)),
                    maryland=maryland,
                )
        return None


# --- both, for the rebuild -------------------------------------------------------------------


def road_of(way, stress, state: str | None, urban: bool, near: Sequence | None) -> Road:
    """The facts of a built way: the speed and lanes the classifier read where it knew them, and
    `near`, its Census row (`setting.count_around`: people, homes, jobs, square miles)."""
    homes = jobs = None
    if near and near[3]:
        homes, jobs = near[1] / near[3], near[2] / near[3]
    return Road(
        state=state,
        highway=way.tags["highway"],
        urban=urban,
        lanes=getattr(stress, "lanes", None),
        speed_mph=getattr(stress, "speed_mph", None),
        homes=homes,
        jobs=jobs,
    )


def make(
    ways: Sequence,
    stress_by_way: Mapping[int, object],
    state_of: Mapping[int, str],
    urban_way_ids: frozenset[int],
    setting_by_way: Mapping[int, Sequence],
    hpms_file: Path,
) -> dict[int, dict]:
    """{way id: estimate} for the roads with no agency count, logged by source."""
    started = time.monotonic()
    roads = [way for way in ways if way.tags.get("highway") in CLASSES]

    def count_of(way) -> int | None:
        return getattr(stress_by_way.get(way.osm_id), "volume_aadt", None)

    wanted = {way.osm_id for way in roads if count_of(way) is None}
    found = lookup(ways, load(hpms_file), wanted)

    def facts(way) -> Road:
        i = way.osm_id
        return road_of(
            way, stress_by_way.get(i), state_of.get(i), i in urban_way_ids, setting_by_way.get(i)
        )

    table = Table(
        (
            facts(way),
            count,
            (state_of.get(way.osm_id), street_key(way.tags.get("name")) or way.osm_id),
            getattr(stress_by_way[way.osm_id], "volume_source", None) == mdot_aadt.AGENCY,
        )
        for way in roads
        if (count := count_of(way))
    )
    for way in roads:
        if way.osm_id in wanted and way.osm_id not in found:
            guess = table.estimate(facts(way))
            if guess is not None:
                found[way.osm_id] = guess
    by = Counter(row["source"] for row in found.values())
    logger.info(
        "traffic estimates: %d roads with no count: %d from HPMS (%d of them look like area "
        "averages), %d from Census and like roads, %d with none; %.0f s",
        len(wanted),
        by[HPMS],
        sum(bool(row.get("average")) for row in found.values()),
        by[CENSUS],
        len(wanted) - len(found),
        time.monotonic() - started,
    )
    return found
