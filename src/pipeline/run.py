"""The weekly rebuild, wired.

`rebuild.run_rebuild` is the generic stage runner; this module supplies the
handlers, so the stage names mean something.

The shape of this module is a reaction to how its first version failed. Every
input had a default — an empty urban-area set, an empty sidepath list, an empty
volume table — so the rebuild ran to completion, reported every stage complete,
and produced a map that was plausible and wrong: the whole District graded with
rural statutory speeds, no volume anywhere, and the e-bike variant a byte-for-byte
copy of the standard one. Nothing raised. The tests passed, because they
exercised the functions rather than the pipeline.

So the reference data is a separate object with no defaults at all. A rebuild
that cannot find the urban-area layer, the crossings fixture or the volume layers
fails at the loading stage rather than quietly substituting nothing for them.
"""

from __future__ import annotations

import functools
import itertools
import json
import logging
import pickle
import re
import shlex
import sqlite3
import subprocess
import time
from array import array
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from routemaker import (
    agency_lts,
    agency_roads,
    bike_bans,
    bike_lanes,
    bike_space,
    capitolgrounds,
    cbd,
    circleparks,
    corridors,
    coverage,
    divided,
    facility,
    gated,
    hazards,
    hpms,
    lane_overrides,
    mallgrounds,
    massflow,
    mtbmode,
    pavement,
    ridetime,
    setting,
    sidewalks,
    singletrack,
    speed_corrections,
    state_parkways,
    surfaces,
    trail_facts,
    winding,
    zoo,
)
from routemaker.geo import Point
from routemaker.shape import sinuosity
from routemaker.stress import (
    Stress,
    bends_slow_traffic,
    classify,
    inferred_unpaved,
    is_rough,
    level_of,
    painted_lane_multilane,
    rural_floor,
    rural_floor_applies,
    service_road_step,
)

from . import (
    aadt_smoothing,
    agency_ratings,
    agency_signals,
    beaches,
    bike_network,
    bikeshare_corridors,
    borders,
    bus_lanes,
    business_districts,
    census_setting,
    checkpoint,
    chunks,
    commuter_streets,
    conflation,
    context_store,
    count_checks,
    dc_osm_newer,
    discrepancies,
    elevation,
    extract,
    forked,
    graph_pool,
    hazard_layer,
    known_roads,
    lts_sentinels,
    major_corridors,
    mass_capacity,
    nps_roads,
    offline_network,
    offline_places,
    overrides,
    promotion,
    rated_facts,
    reconcile,
    rematch,
    restricted_areas,
    retention,
    route_relations,
    scenic_layer,
    signals,
    source,
    source_read,
    spot_fixes,
    stage_timing,
    states,
    street_estimates,
    tiles,
    traffic_estimates,
    trail_closures,
    trail_routes,
    trail_uses,
    urban_areas,
    variants,
    writers,
)
from .placed import Placed, beside_roads
from .rebuild import RebuildTimedOut, Stage
from .schema import (
    METRES_PER_MILE,
    RIDE_PATH_RUN_MI,
    RIDE_ROAD_RUN_MI,
    ROUTE_LONG_BICYCLE,
    Z10_UNPAVED_RUN_MI,
    Z11_PAVED_RUN_MI,
)

logger = logging.getLogger(__name__)

# How many matched block ids are written to a segment's `attr_sources`.
MAX_RECORDED_BLOCKS = 12
# Where each rebuild writes the DC-against-OSM discrepancy report (OWNER-DECISIONS
# 191), under its work directory: `<DATA_ROOT>/rebuild/reports/` on the host.
DISCREPANCY_REPORT_DIR = "reports"
REMATCH_REPORT_NAME = "override-rematch"
# Beside it: each count the street's median replaced, and what the owner's named
# corridors did (ARTERIAL review r0, SF4).
SMOOTHING_REPORT_NAME = "aadt-smoothing.csv"
CORRIDOR_REPORT_NAME = "named-corridors.md"
# The `bicycle=use_sidepath` roads with no side path mapped beside them, rated on their
# own merits, for review as likely tagging errors (review RL-1; the owner, 2026-10-16).
USE_SIDEPATH_REPORT_NAME = "use-sidepath-no-path.csv"
# DDOT's PCI per District street it reached, and whether it was applied (DC-PCI).
PAVEMENT_REPORT_NAME = "dc-pavement-pci.csv"
# Each agency signal and what the rebuild did with it: added, already in OSM, or
# no junction in reach (`pipeline.agency_signals`).
AGENCY_SIGNALS_REPORT_NAME = "agency-signals.csv"
# Every way inside a military area, closed or left open, for the owner (owner report
# 2026-10-05; `restricted_areas.military_report_csv`).
MILITARY_REPORT_NAME = "military-closures.csv"
# And every way inside a secured federal compound (owner report 2026-10-06;
# `restricted_areas.secured_closures`), the same columns, `facility` for `installation`.
SECURED_REPORT_NAME = "secured-closures.csv"
# And every way inside a quarry, a landfill or an industrial area (owner report
# 2026-10-12; `restricted_areas.works_closures`), the same columns, `site` for `installation`.
WORKS_REPORT_NAME = "works-closures.csv"
# Every way inside a golf course, or tagged as a cart path (owner report 2026-10-21;
# `restricted_areas.golf_closures`), the same columns, `course` for `installation`.
GOLF_REPORT_NAME = "golf-closures.csv"
# Every farm or forest track the tag rules leave open, closed or left open (owner report
# 2026-10-21; `restricted_areas.track_closures`), the same columns, `place` for `installation`.
TRACK_REPORT_NAME = "track-closures.csv"
# Every ATV and off-road motorcycle trail the tag rules leave open, closed or left open (shared
# with off-road vehicles: Mountain Bike rides only; `restricted_areas.atv_closures`), `place`
# for `installation`.
ATV_REPORT_NAME = "atv-closures.csv"
# Every unpaved or trail-class way inside a National Park Service unit, closed or left open
# (36 CFR 4.30; `restricted_areas.nps_closures`), the same columns, `unit` for `installation`.
NPS_REPORT_NAME = "nps-closures.csv"
# Every trail or track inside a federal wilderness, closed or left open (16 U.S.C. 1133(c);
# `restricted_areas.wilderness_closures`), the same columns, `area` for `installation`.
WILDERNESS_REPORT_NAME = "wilderness-closures.csv"


# A save point's own files, under `rebuild/checkpoint/<save point>/`: the in-memory context,
# the named places written to the staging schema by then, and the segments' `derive_inputs`.
CONTEXT_FILE = "context.pickle.gz"
PLACES_FILE = "offline-place.copy"
STATE_FILE = "state.json"

# The last stage each checkpoint stands in for. INJECT_TAGS runs again from the facilities'
# (only its extracts are left to write), and WRITE_SEGMENTS from the segments' (only the
# derive steps not done).
LAST_STAGE_KEPT = {
    checkpoint.OVERRIDES: Stage.INSERT_BORDER_NODES,
    checkpoint.FACILITIES: Stage.INSERT_BORDER_NODES,
    checkpoint.SEGMENTS: Stage.INJECT_TAGS,
    checkpoint.CLASSIFIED: Stage.WRITE_SEGMENTS,
}


def shared_values() -> Callable:
    """`shared(value)`: the first value equal to `value` this table was given, so equal
    immutable values held per way (a classification's rule and its assumed and sourced
    inputs) are one object rather than one each (the standing-set lens, 2026-12-22: a
    rule built by concatenation is a new string on every way). Equal, so nothing that
    reads them can tell; local to one stage, so the table goes with it (`sys.intern`
    would keep every value for the worker's life)."""
    table: dict = {}
    return lambda value: table.setdefault(value, value)


def write_reports(work_dir: Path, files: dict[str, str], what: str) -> None:
    """Write report files under `<work_dir>/reports/` (`<DATA_ROOT>/rebuild/
    reports/` on the host), replacing last week's. A report, not a stage's
    output: a failure is logged and never fails the rebuild."""
    try:
        out_dir = work_dir / DISCREPANCY_REPORT_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (out_dir / name).write_text(text)
    except OSError:
        logger.exception("%s report could not be written", what)


# What one of the two validation reads answers with; see `_read_back`.
_Read = TypeVar("_Read")

LUA_LOADED_PATTERN = re.compile(r"Using LUA script:\s*(\S+)")

# How much of a failed command's output is carried out of `_run_command`.
#
# Bounded because these streams are not: a `valhalla_build_tiles` that dies six
# hours in has written hundreds of thousands of progress lines, and this text
# goes into an exception message, a WARNING record and the Procrastinate job
# row. Twenty because the thing being rescued is the diagnosis a tool prints
# just before it stops - osmium's "Could not detect file format for filename",
# curl's "The requested URL returned error: 404", the merge's multiple-version
# warning - and each of those is a line or two with a little context around it,
# while a hundred would put a screen of progress in front of every reader.
COMMAND_OUTPUT_TAIL_LINES = 20

# The prefix `lua/routemaker_remap.lua` writes a refused change under, and the
# thing the comments in that file and in `lua/graph.lua` have always said this
# stage greps the parse log for. It did not: `grep -rn ROUTEMAKER-VIOLATION src/`
# was empty, so a transform that refused a change - a write of `highway` or
# `maxspeed`, a remap that would have denied a bicycle at a border-control node
# - said so to stderr and the rebuild promoted the graph anyway.
#
# Kept as a literal here and pinned against the Lua declaration by a test, since
# the two files cannot share a constant.
VIOLATION_LOG_PREFIX = "ROUTEMAKER-VIOLATION"
# How many offending lines the failure quotes. A systematic violation produces
# one line per element and there is no sense putting a million of them in an
# exception; the count is always reported in full.
REPORTED_VIOLATIONS = 5

# How OSM's `lit` values map to true and false, which is not "yes" against
# everything else.
#
# This is upstream's own table, read out of lua/vendor/graph_upstream.lua:414-423
# rather than remembered, because it is the table that decides what reaches the
# graph: `ways_proc` sets `kv["lit"] = lit[kv["lit"]]` (:1480) and
# src/mjolnir/pbfgraphparser.cc:1909 reads the result. Four values - 24/7,
# automatic, dusk-dawn, sunset-sunrise - name a street that is lit, and
# `tags["lit"] == "yes"` called every one of them unlit. The same expression
# wrote the segment table's `lit` column, which is what the "Prefer lit streets"
# preference reads, so the two halves agreed with each other and disagreed with
# the map.
#
# A value that is not in this table maps to nil upstream, which drops the tag
# rather than asserting either way, so it is left out here too instead of being
# guessed at. `tests/test_lua_remap.py` re-extracts the table from the vendored
# file and compares, so a re-vendor that changes it fails there rather than
# diverging quietly.
LIT_BY_OSM_VALUE = {
    "yes": True,
    "no": False,
    "24/7": True,
    "automatic": True,
    "limited": False,
    "disused": False,
    "dusk-dawn": True,
    "sunset-sunrise": True,
}

# What the derived-tag sentinel must read back. The facility remap moves a
# painted lane (`cycleway=lane`, which upstream stores as a dedicated cycle
# lane) to upstream's shared class; nothing but this project's transform turns
# a plainly tagged painted lane into "shared".
DERIVED_SENTINEL_EXPECTED = "shared"

# The way the derived sentinel edge lies on, when a deployment knows it. The
# read is narrowed to that way, so that a neighboring way's own OSM-tagged
# sharrow cannot answer for a transform that derived nothing.
#
# North Pierce Street, Arlington, the way `settings.REBUILD_SENTINEL_DERIVED_EDGE`
# lies on (see the evidence there). If a later extract splits or replaces the
# way, the read finds no edge on it and VALIDATE_TILES refuses, naming this check -
# move the sentinel then, don't drop the id. With none,
# `tiles.sample_cycle_lane` still refuses a trace that spans more than one way.
DERIVED_SENTINEL_WAY_ID: int | None = 8795651

# The weekend graph's own sentinel (`settings.REBUILD_SENTINEL_WEEKEND_EDGE`):
# a road closed to cars at the weekend reads as a separated lane there and only
# there, so a weekend graph derived like the standard one is refused. Road Bike's
# weekend graph (`Variant.PAVED_WEEKEND`) is read at the same edge, so one derived
# like the paved graph is refused too.
WEEKEND_SENTINEL_WAY_ID: int = 696971684
WEEKEND_SENTINEL_EXPECTED = "separated"

# A way is tagged with an authority only if at least this share of its length
# lies inside it; the dominant authority on each layer is always kept. Below a
# tenth, the overlap is a polygon's edge crossing the way's end - a road that
# clips a park boundary by a few metres - and tagging it puts a park agency on
# the permit list of a ride that never entered the park. `assign_way` returns
# every fraction and says the caller decides; this is the decision.
MIN_JURISDICTION_FRACTION = 0.10

# The bicycle-closure gate (VALIDATE_TILES; SINGLETRACK-review-r0, finding 2a).
#
# Valhalla's C++ parser reopened 753 singletrack ways and 27 rated OSM closures
# after the transform had closed them, every Lua check passed, and the build was
# promoted. So VALIDATE_TILES reads a sample of them back from every staged graph,
# with a pedestrian `/locate` and each edge's `access.bicycle`, and a graph
# that leaves any of them open to bicycles is not swapped in.
#
# Bounded on purpose: at most this many probes of each kind, read in one
# one-shot `valhalla_service locate` per graph (four in all), each under its own
# timeout as well as the rebuild's deadline. That is a few seconds per rebuild.
CLOSURE_GATE_SINGLETRACKS = 40
CLOSURE_GATE_OSM_CLOSURES = 20
# And, for the NO-BIKE-PATHS rules (OWNER-DECISIONS 291), this many ways of each
# reason: every rule must reach the tiles, not only the singletrack one. A way
# whose reason the graph reopens on purpose (`trail_closures.OFFROAD_KEEPS`) is
# probed on the other graphs only.
CLOSURE_GATE_PER_REASON = 8
CLOSURE_GATE_READ_TIMEOUT_S = 120
# Written under the rebuild's reports directory for the post-swap probe
# (scripts/probe_bicycle_closures.py; docs/OPERATIONS.md, "Bicycle closures in
# the tiles"): the gate's own probe points, and every singletrack way id.
CLOSURE_PROBES_REPORT = "bicycle-closure-probes.csv"
SINGLETRACK_REPORT = "singletrack-ways.txt"
# Keys upstream's transform reads ahead of, or over, plain `bicycle=no`, so a
# rated OSM closure carrying one may be open by upstream's own reading and is
# not one the gate can hold the graph to. `service=driveway` with no `access`
# opens every mode over the bicycle tag, and any `cycleway*` key may set a
# direction or both. A conditional grant is resolved onto the directional keys
# by the remap itself (`M.remap_conditional_access`), so `bicycle=no` +
# `bicycle:conditional=yes @ (...)` is open in the tile by design.
_OPENS_OVER_BICYCLE_NO = (
    "bicycle:forward",
    "bicycle:backward",
    "bicycle:conditional",
    "bicycle:forward:conditional",
    "bicycle:backward:conditional",
    "vehicle:forward",
    "vehicle:backward",
    "oneway:bicycle",
    "bicycle_road",
    "cyclestreet",
)


def _smallint(value: float | None) -> int | None:
    """A road trait as the segment table's smallint: rounded, or null."""
    return None if value is None else round(value)


def median_restrictions(
    ways, chunk_slot: int = chunks.WHOLE_MAP_SLOT
) -> list[tuple[int, list[tuple[str, int, str]], dict[str, str]]]:
    """The no-U-turn restrictions at medians' ends among `ways` (one variant's, after
    its drops; `divided.median_uturns`), as `extract.write_extract`'s `new_relations`.
    Their ids are the chunk's share of the reserved range (`pipeline.chunks.id_range`);
    the whole map's, slot 0, starts at SYNTHETIC_RELATION_ID_FLOOR as before chunks."""
    ids = chunks.id_range(chunk_slot, extract.SYNTHETIC_RELATION_ID_FLOOR)
    uturns = divided.median_uturns(ways, variants.has_contraflow_tag)
    if len(uturns) > len(ids):
        raise ValueError(f"{len(uturns)} median U-turns overrun chunk slot {chunk_slot}'s ids")
    return [
        (
            ids[i],
            [("w", from_way, "from"), ("n", node, "via"), ("w", to_way, "to")],
            dict(divided.NO_UTURN_TAGS),
        )
        for i, (from_way, node, to_way) in enumerate(uturns)
    ]


def lit_value(tags: dict) -> bool | None:
    """Whether a way is lit, by upstream's own reading of its `lit` tag.

    None for an absent tag and for a value upstream does not carry, which is
    upstream's answer too: the tag is dropped rather than turned into a claim
    either way. One derivation for both consumers - the `rm:lit` tag the tile
    build reads and the segment table column the preference reads - so they
    cannot drift apart again.
    """
    return LIT_BY_OSM_VALUE.get(tags.get("lit"))


def new_build_id(now: datetime | None = None, tiles_dir: Path | str | None = None) -> str:
    """The dated tile directory's name. UTC, second resolution, sortable, and
    never one that is already taken under the tiles root: two fires in one
    second would otherwise share a directory (`write_build_config` refuses the
    second, but refusing is a failed rebuild and disambiguating is not).

    The root is the caller's when the caller has one. `RebuildContext` carries
    a `tiles_dir` that a test or a second deployment may have pointed
    elsewhere, and reading `settings.TILES_DIR` here meant the id was chosen
    against one directory and the build written into another: two rebuilds
    against the same real root could pick the same id, which is the collision
    this function exists to prevent.
    """
    root = Path(tiles_dir if tiles_dir is not None else _setting("TILES_DIR"))
    return retention.unique_build_id(now or datetime.now(UTC), retention.taken_build_ids(root))


def _setting(name: str):
    from django.conf import settings

    return getattr(settings, name)


AREAS_POLYGON_NAME = "coverage-areas.geojson"


def clip_region(context, extracts_dir: Path):
    """What the source extract is clipped to: the deployment's coverage polygon when it
    has one; else, for a map of more than one area, the areas as a MultiPolygon file
    beside the extracts (rewritten each time, so its hash in the extract's record follows
    the areas); else the home box."""
    if context.coverage_polygon is not None:
        return context.coverage_polygon
    areas = tuple(context.coverage_areas or ())
    outlines = tuple(getattr(context, "joined_outlines", ()) or ())
    if len(areas) <= 1 and not outlines:
        return context.coverage_bbox
    from routemaker import coverage

    path = Path(extracts_dir) / AREAS_POLYGON_NAME
    if outlines:
        # A joined area's roads are clipped to its outline, not its boxes, so a box's corner
        # of a neighboring state (West Virginia beside Virginia) brings in no roads.
        boxes = (tuple(context.coverage_bbox), *context.other_areas)
        text = coverage.polygon_geojson(boxes, [coverage.outline_geometry(o) for o in outlines])
    else:
        text = coverage.polygon_geojson(areas)
    if not path.is_file() or path.read_text() != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return path


class ValidationFailed(RuntimeError):
    """A pre-swap check did not pass, so the swap must not happen."""


class _Failures:
    """Runs a group of checks to the end and raises one ValidationFailed naming
    every check that failed: a rebuild costs hours, so it should not take one run
    per failing sentinel to find them all."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    def check(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValidationFailed as failed:
            self.messages.append(str(failed))
            return None

    def note_on(self, error: BaseException) -> None:
        """Another kind of error ended the group early: keep the failures already
        found on it, so they are not lost behind it."""
        for message in self.messages:
            error.add_note(f"an earlier check had also failed: {message}")

    def raise_if_any(self) -> None:
        if len(self.messages) == 1:
            raise ValidationFailed(self.messages[0])
        if self.messages:
            numbered = "\n".join(f"  {i}. {m}" for i, m in enumerate(self.messages, 1))
            raise ValidationFailed(f"{len(self.messages)} checks failed:\n{numbered}")


class CommandFailed(RuntimeError):
    """A binary the rebuild shells out to exited non-zero, with what it said.

    `subprocess.CalledProcessError` carries `.stdout` and `.stderr` on the
    exception object, and nothing read them: its `str()` is the argv and the
    exit status, so every failure of this pipeline's external commands was
    reported as "Command '[...]' returned non-zero exit status 1" and the
    reason was discarded with the object. That covered the first rebuild on a
    fresh deployment end to end - curl on a 404 from a mirror, `osmium merge`
    on "Could not detect file format for filename", gdalwarp on an HGT it could
    not read, and `valhalla_build_tiles` failing hours in - every one of
    which says why on a stream that was captured and thrown away.

    Deliberately not in `config.procrastinate.terminal_causes`, which keeps the
    behaviour a `CalledProcessError` had: a mirror that was briefly unreachable
    or a download that dropped is the failure a retry fixes.
    """

    def __init__(
        self,
        command: Sequence[str],
        returncode: int,
        output: tiles.CommandOutput,
    ) -> None:
        self.command = list(command)
        self.returncode = returncode
        self.output = output
        super().__init__(
            f"{Path(self.command[0]).name} exited {returncode}: "
            f"{shlex.join(self.command)}\n{output.tail(COMMAND_OUTPUT_TAIL_LINES)}"
        )


class ReferenceDataMissing(RuntimeError):
    """A required input is absent. Never substituted with an empty default."""


def check_volume_rows(rows: Sequence[Mapping], minimum: int, path: Path) -> None:
    """Refuse a `volume.json` with fewer than `minimum` rows placed in lon/lat.

    The file's existence was the only check: `[]`, or counts written in a
    projected system (metres), loaded without complaint and conflation matched
    nothing, so every road rated as if it had no traffic count. A row counts
    when its first point is a plausible longitude and latitude.
    """
    if minimum <= 0:
        return
    placed = 0
    for row in rows:
        try:
            lon, lat = row["coordinates"][0][:2]
            placed += -180 <= float(lon) <= 180 and -90 <= float(lat) <= 90
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    if placed < minimum:
        raise ReferenceDataMissing(
            f"{path} has {placed} traffic counts in longitude and latitude (of {len(rows)} "
            f"rows), under the {minimum} a full install has. Reinstall it with every "
            '--volume file (docs/OPERATIONS.md, "Maryland traffic counts (MDOT SHA)"); '
            "REBUILD_VOLUME_MIN_ROWS sets the floor."
        )


# How an operator makes the installed crossings match the image, named in the
# refusal below and in docs/OPERATIONS.md.
REINSTALL_CROSSINGS = (
    "docker compose exec -T rebuild python3 scripts/install_reference_data.py --data-root /data"
)


class InstalledCrossingsStale(ReferenceDataMissing):
    """`<DATA_ROOT>/reference/crossings.json` is not the image's checked-in fixture.

    The rebuild reads the installed copy, which only `install_reference_data.py`
    writes, so deploying a rebuild image with a changed fixture changed nothing
    until someone reinstalled - and nothing said so. The fixture of 2026-09-26
    (Key Bridge's roadway for mass rides only) ran against the older installed
    copy with the Key roadway open to every rider, and the approved access
    overrides for its Virginia approaches then routed ordinary riders onto it.
    A `ReferenceDataMissing`, so the task treats it as terminal: the retry would
    read the same file.
    """


@dataclass(frozen=True)
class ReferenceData:
    """Everything the rebuild needs besides the extract itself.

    No defaults, deliberately. Each of these fields stood in for real data in
    the first version and each produced a specific wrong map when empty.
    """

    # Ways inside a Census urban area. Without it every District street is
    # graded against rural statutory speeds and the road-exposure report becomes
    # a wall of top-tier segments on ordinary 25 mph streets.
    urban_way_ids: frozenset[int]
    # Bridge roadways a mass ride cannot use (`sidepath_only`), which the
    # no-trail variant drops.
    sidepath_bridge_ids: frozenset[int]
    # Bridge roadways for trails-off rides only (`roadway_mass_ride_only`, the
    # owner's rules of 2026-09-26 for Key Bridge and Memorial Bridge, opened to
    # every trails-off ride on 2026-09-26: "Every type, roadways ok"), which the
    # standard and e-bike variants bar and the no-trail variant keeps.
    mass_ride_only_bridge_ids: frozenset[int]
    # Agency volume lines, already normalised to one AADT definition.
    volume_features: tuple[conflation.AgencyFeature, ...]

    # Crossing names the fixture has an opinion about and the extract does not
    # carry, from both resolvers: a sidepath-only row nothing matched and a
    # legality row nothing matched. Empty on a healthy rebuild; anything here
    # means the sidepath rule or the bridge-legality column is inert on that
    # bridge and an operator needs told which.
    unmatched_crossings: tuple[str, ...]

    # Per-way roadway bicycle legality from the crossing fixture, for the ways it
    # has an opinion about. A legal fact rather than a routing preference, so
    # `inject_tags` emits it on every variant; a way absent from this mapping is
    # left to OSM's own tagging rather than being asserted either way.
    bridge_bicycle_legal: dict[int, bool]

    # Agency street blocks (DC's Roadway Block, Baltimore's street centerline,
    # Alexandria's Transport Streets),
    # from `roadway.json`: the posted speed, lanes, one-way, bike facility,
    # parking and count each agency records for a block, which take precedence
    # over OSM's tags where a way lies along them. The one reference file that
    # is optional: a rebuild without it classifies from OSM and the defaults,
    # which is what every rebuild did before the layers were approved, and it
    # logs a warning so the absence is seen. Only `install_reference_data.py
    # --roadway-block/--baltimore-centerline/--alexandria-streets` writes it.
    road_blocks: tuple[conflation.RoadFeature, ...] = ()
    # DDOT's Pavement Condition Index blocks (DC-PCI, `routemaker.pavement`), from
    # `pavement.json`. Optional like `roadway.json`: without it every street keeps
    # OSM's smoothness reading, as before, and the load logs that it is absent.
    pavement_blocks: tuple[pavement.Block, ...] = ()
    # DDOT's bus lanes (`pipeline.bus_lanes`), from `ddot-bus-lanes.json`: facts for the road
    # panel and the raters, never a classifier input. Optional; absent, it is logged.
    bus_lane_features: tuple[conflation.RoadFeature, ...] = ()
    # Agency bicycle stress layers (`pipeline.agency_ratings`, v0.7.0), from
    # `agency-lts.json`: each record's line and its level. Required by the weekly
    # rebuild (`RebuildContext.require_agency_lts`): v0.8.0 was built without it and
    # every way kept the classifier's tier unnoticed. Optional for other callers.
    agency_lts_features: tuple[conflation.RoadFeature, ...] = ()
    agency_lts_ratings: dict = field(default_factory=dict)
    # Scenic designations from agency lines (`pipeline.scenic_layer`, v0.8.0):
    # Montgomery County's Rustic Roads and Maryland's Scenic Byways, from
    # `scenic.json`, each record's line and its words. Optional like
    # `roadway.json`: without it the Scenic layer has the OSM routes and covered
    # bridges only. Never read by the classifier.
    scenic_features: tuple[conflation.RoadFeature, ...] = ()
    scenic_labels: dict[str, str] = field(default_factory=dict)
    # Agency traffic signal lists (`pipeline.agency_signals`, v0.10.0): DDOT's, MDOT
    # SHA's and Alexandria's (VDOT's for comparison only, and Arlington's once its
    # licence is confirmed), from `signals.json`. Optional like `roadway.json`: without it the map
    # keeps OSM's signals only, and the load logs that it is absent.
    agency_signal_list: tuple[agency_signals.Signal, ...] = ()
    # People, homes and jobs within half a mile of each way, with the area counted
    # (`routemaker.setting`), from `setting.json`, for the road panel's Setting line.
    # Optional like `roadway.json`: without it the line says urban or rural alone.
    # Never read by the classifier.
    setting_by_way: dict[int, list] = field(default_factory=dict)
    # Way id -> (highway, level) from the trained model's first pass over a new area
    # (`street_estimates.load_first_pass`); empty where none is installed.
    first_pass: dict[int, tuple[str, float]] = field(default_factory=dict)
    # The land managers' trail-use lines (`pipeline.trail_uses`), from `trail-uses.json`.
    # Optional like `roadway.json`: without it no trail is opened by a manager's record.
    trail_use_features: tuple[conflation.RoadFeature, ...] = ()
    # The NPS National Capital Region's road centerlines (`pipeline.nps_roads`), from
    # `nps-roads.json`, for the 36 CFR 4.30 rule. Required by the weekly rebuild unless
    # RM_ALLOW_NO_NCR is set (`RebuildContext.require_ncr_roads`); optional for other callers:
    # without it the rule reads the OSM tags alone, and the load warns.
    ncr_roads: nps_roads.NpsRoads = field(default_factory=nps_roads.NpsRoads)

    @classmethod
    def load(
        cls,
        directory: Path,
        ways: Sequence[extract.Way] = (),
        *,
        checked_in_crossings: Path | None = None,
        require_agency_lts: bool = False,
        min_volume_rows: int = 0,
        require_ncr_roads: bool = False,
        setting_by_way: dict[int, list] | None = None,
    ) -> ReferenceData:
        """Read the three files; with `checked_in_crossings`, refuse a stale copy.

        `checked_in_crossings` is the fixture the running code was written
        against (the image's `fixtures/crossings/potomac-anacostia.json`, from
        `settings.REBUILD_CROSSINGS_FIXTURE`, which the weekly task passes).
        The installed `crossings.json` must say the same thing - compared as
        parsed JSON, so re-indenting is not a difference and any value is - or
        the load is refused with the command that fixes it. None skips the
        check, for callers that install their own synthetic rows.

        `require_agency_lts` refuses an absent or empty `agency-lts.json`, or one
        lacking an approved agency (`agency_ratings.load`); the weekly task passes it
        unless `REBUILD_ALLOW_NO_AGENCY_LTS` is set.

        `min_volume_rows` refuses a `volume.json` with fewer counts than that
        (`check_volume_rows`); the weekly task passes `REBUILD_VOLUME_MIN_ROWS`.

        `require_ncr_roads` refuses an absent `nps-roads.json` (`pipeline.nps_roads`): without
        it the NPS rule reads only OSM's tags for which park roads are open to cars, and a
        road OSM shows gated closes. The weekly task passes it unless `RM_ALLOW_NO_NCR` is set
        (`settings.REBUILD_ALLOW_NO_NCR`).

        `setting_by_way`, the Census counts the rebuild made from its own ways
        (`pipeline.census_setting`), is taken in place of the installed `setting.json`.
        """
        urban = directory / urban_areas.FILE_NAME
        if not urban.exists():
            urban = directory / urban_areas.LEGACY_FILE_NAME
        crossings = directory / "crossings.json"
        volume = directory / "volume.json"
        ncr = directory / nps_roads.FILE_NAME
        if require_ncr_roads and not ncr.exists():
            raise ReferenceDataMissing(
                f"{ncr} is absent; the NPS rule (36 CFR 4.30) would read only OSM's tags for "
                "which park roads are open to cars. Install it with "
                "scripts/install_reference_data.py --nps-ncr-roads, or set RM_ALLOW_NO_NCR=1 "
                "to build without it"
            )
        for path in (urban, crossings, volume):
            if not path.exists():
                raise ReferenceDataMissing(
                    f"{path} is absent; a rebuild without it produces a plausible "
                    "wrong map rather than an error, so it is refused"
                )

        crossing_rows = json.loads(crossings.read_text())
        if checked_in_crossings is not None:
            if not checked_in_crossings.exists():
                raise ReferenceDataMissing(
                    f"{checked_in_crossings} is absent, so the installed {crossings} cannot "
                    "be checked against the fixture this code was written for"
                )
            if json.loads(checked_in_crossings.read_text()) != crossing_rows:
                raise InstalledCrossingsStale(
                    f"{crossings} differs from this image's {checked_in_crossings}: the "
                    "fixture changed and the installed copy was not reinstalled, and the "
                    "rebuild reads only the installed copy. Refused rather than built "
                    "against the old rows. Reinstall it, then rerun the rebuild: "
                    f"{REINSTALL_CROSSINGS}"
                )
        volume_rows = json.loads(volume.read_text())
        check_volume_rows(volume_rows, min_volume_rows, volume)
        features = tuple(
            conflation.AgencyFeature(
                feature_id=row["id"],
                coordinates=[tuple(c) for c in row["coordinates"]],
                aadt=int(row["aadt"]),
                source=row["source"],
                year=row.get("year"),
                # The precedence tier above and the publishing agency here are
                # two facts and the installer writes both. Only the tier was
                # read, so "state" was all the segment table ever learned about
                # a count and MDOT SHA and VDOT were one source in the published
                # derivative. Absent on a `volume.json` written before the
                # installer emitted it, and left absent rather than backfilled
                # from the tier: an unknown agency is a thing a reviewer can
                # see, a tier wearing an agency's name is not.
                agency=row.get("agency"),
                name=row.get("name"),
                ref=row.get("ref"),
                ramp=bool(row.get("ramp")),
            )
            for row in volume_rows
        )
        road_blocks = cls.load_road_blocks(directory / "roadway.json")
        bridge_ids, unmatched_sidepath = variants.resolve_sidepath_bridge_ids(crossing_rows, ways)
        legality, unmatched_legality = variants.resolve_bridge_bicycle_legality(crossing_rows, ways)
        mass_ride_ids, unmatched_mass_ride = variants.resolve_mass_ride_only_bridge_ids(
            crossing_rows, ways
        )
        variants.refuse_retired_columns(crossing_rows)
        # One warning over the union of the three resolvers, because a crossing the
        # extract does not carry is one fact about one bridge however many of
        # the fixture's columns it silences. It covers a row pinned to an
        # `osm_way_id` the extract no longer carries as well as a name that
        # matched nothing (owner decision, 2026-09-25): a warning, not a
        # refusal, so the rebuild still runs. Only the sidepath half used to
        # report, so the fourteen rows that carry a legality opinion and no
        # sidepath flag - every row the `rm:bridge_bicycle` tag exists for,
        # including the Theodore Roosevelt Bridge - could resolve against
        # nothing and reach no log at all.
        unmatched = sorted(
            set(unmatched_sidepath) | set(unmatched_legality) | set(unmatched_mass_ride)
        )
        if unmatched:
            logger.warning(
                "crossings not found in the extract, so the sidepath rule, the "
                "bridge-legality column and the mass-ride-only rule are inert on them: %s",
                ", ".join(unmatched),
            )
        # A second, deliberately separate warning. "Not found in the extract" and
        # "found, but nobody has confirmed the spelling" are different levels of
        # confidence and an operator cannot act on them the same way; folding
        # them into one line would hide the distinction the fixture's
        # `osm_names_verified` column exists to record.
        unverified = variants.unverified_crossing_names(crossing_rows)
        if unverified:
            logger.warning(
                "crossing names not yet verified against a real extract, so their match "
                "is believed rather than checked: %s",
                ", ".join(unverified),
            )
        return cls(
            urban_way_ids=cls.load_urban(urban, ways),
            sidepath_bridge_ids=bridge_ids,
            mass_ride_only_bridge_ids=mass_ride_ids,
            volume_features=features,
            unmatched_crossings=tuple(unmatched),
            bridge_bicycle_legal=legality,
            road_blocks=road_blocks,
            pavement_blocks=cls.load_pavement(directory / "pavement.json"),
            bus_lane_features=bus_lanes.load(directory / bus_lanes.FILE_NAME),
            **dict(
                zip(
                    ("agency_lts_features", "agency_lts_ratings"),
                    agency_ratings.load(
                        directory / agency_ratings.FILE_NAME, required=require_agency_lts
                    ),
                    strict=True,
                )
            ),
            agency_signal_list=agency_signals.load(directory / agency_signals.FILE_NAME),
            first_pass=street_estimates.load_first_pass(directory / street_estimates.FIRST_PASS),
            setting_by_way=(
                setting_by_way
                if setting_by_way is not None
                else cls.load_setting(directory / setting.FILE_NAME)
            ),
            **dict(
                zip(
                    ("scenic_features", "scenic_labels"),
                    scenic_layer.load(directory / scenic_layer.FILE_NAME),
                    strict=True,
                )
            ),
            trail_use_features=trail_uses.load(directory / trail_uses.FILE_NAME),
            ncr_roads=nps_roads.load(ncr),
        )

    @staticmethod
    def load_urban(path: Path, ways: Sequence[extract.Way]) -> frozenset[int]:
        """The ways in town (`pipeline.urban_areas`): placed in the installed Census
        polygons, or read from the old way-id list where only that is installed."""
        if path.name == urban_areas.LEGACY_FILE_NAME:
            logger.warning(
                "%s is absent, so town or country is read from %s, a list of the way ids of "
                "the extract it was made from: every way mapped or split since reads as "
                "country. Install the polygons with scripts/install_reference_data.py "
                "--urban-areas",
                path.with_name(urban_areas.FILE_NAME),
                path,
            )
            return frozenset(json.loads(path.read_text()))
        started = time.monotonic()
        found = frozenset(urban_areas.urban_way_ids(ways, urban_areas.load(path)))
        logger.info(
            "urban areas: %d of %d ways in town, %.1f s",
            len(found),
            len(ways),
            time.monotonic() - started,
        )
        return found

    @staticmethod
    def load_pavement(path: Path) -> tuple[pavement.Block, ...]:
        """DDOT's PCI blocks, or none (with a warning) where not installed."""
        if not path.exists():
            logger.warning(
                "%s is absent, so DDOT's Pavement Condition Index is not read: District "
                "streets keep OSM's smoothness. Install it with "
                "scripts/install_reference_data.py --dc-pci",
                path,
            )
            return ()
        if not pavement.LICENCE_CONFIRMED:
            logger.warning(
                "%s is installed but not read: %s. District streets keep OSM's smoothness.",
                path,
                pavement.LICENCE_PENDING,
            )
            return ()
        return tuple(pavement.Block.from_json(row) for row in json.loads(path.read_text()))

    @staticmethod
    def load_setting(path: Path) -> dict[int, list]:
        """People, homes and jobs around each way, or none (with a warning)."""
        if not path.exists():
            logger.warning(
                "%s is absent, so the road panel's Setting line says urban or rural alone. "
                "Install it with scripts/install_reference_data.py --census-blocks --lodes-wac",
                path,
            )
            return {}
        return {int(way_id): row for way_id, row in json.loads(path.read_text()).items()}

    @staticmethod
    def load_road_blocks(path: Path) -> tuple[conflation.RoadFeature, ...]:
        """The agency street blocks, or none (with a warning) where not installed."""
        if not path.exists():
            logger.warning(
                "%s is absent, so no agency street layer (DC Roadway Block, Baltimore street "
                "centerline, Alexandria Transport Streets) is conflated: posted speeds, lanes, "
                "one-way, bike lanes and parking come from OSM and the defaults. Install it "
                "with scripts/install_reference_data.py --roadway-block / "
                "--baltimore-centerline / --alexandria-streets",
                path,
            )
            return ()
        # Owner-known lane counts where the layer is stale (OWNER-DECISIONS 412).
        overrides = lane_overrides.load()
        return tuple(
            conflation.RoadFeature(
                feature_id=row["id"],
                coordinates=[tuple(c) for c in row["coordinates"]],
                facts=lane_overrides.apply(
                    agency_roads.RoadFacts.from_json(row["facts"]), row["coordinates"], overrides
                ),
                layer=row.get("layer"),
            )
            for row in json.loads(path.read_text())
        )


@dataclass
class RebuildContext:
    """State threaded between stages.

    Every path and name here defaults from settings rather than from a literal.
    `staging_schema` was the literal "staging" while the swap read
    settings.SEGMENT_SCHEMA_STAGING, so with the environment variables set the
    rebuild wrote its rows into one schema and the swap promoted another, empty
    one - a silent empty promotion rather than an error.
    """

    source_pbf: Path
    work_dir: Path
    reference_dir: Path
    # The checked-in crossings fixture the installed copy under `reference_dir`
    # must match (`ReferenceData.load`). None, the default, skips the check;
    # the weekly task passes `settings.REBUILD_CROSSINGS_FIXTURE`. Not a
    # settings default because every test context installs synthetic rows.
    checked_in_crossings: Path | None = None
    # Refuse the rebuild without every approved agency's ratings in
    # `agency-lts.json` (`agency_ratings.load`). False, the default, only warns; the
    # weekly task passes `not settings.REBUILD_ALLOW_NO_AGENCY_LTS`. Not a settings
    # default because every test context installs synthetic reference rows.
    require_agency_lts: bool = False
    # Refuse a `volume.json` with fewer traffic counts than this (`check_volume_rows`).
    # 0, the default, checks nothing; the weekly task passes REBUILD_VOLUME_MIN_ROWS.
    min_volume_rows: int = 0
    # Refuse the rebuild without the NPS NCR road data (`nps-roads.json`). False, the default,
    # only warns; the weekly task passes `not settings.REBUILD_ALLOW_NO_NCR` (RM_ALLOW_NO_NCR).
    require_ncr_roads: bool = False
    # The Census files the rebuild counts its roads' setting from (`pipeline.census_setting`,
    # `settings.REBUILD_CENSUS_DIR`); None reads the installed `setting.json`.
    census_dir: Path | None = field(default_factory=lambda: _setting("REBUILD_CENSUS_DIR"))
    staging_schema: str = field(default_factory=lambda: _setting("SEGMENT_SCHEMA_STAGING"))
    tiles_dir: Path = field(default_factory=lambda: _setting("TILES_DIR"))
    elevation_dir: Path = field(default_factory=lambda: _setting("ELEVATION_DIR"))
    config_dir: Path = field(default_factory=lambda: _setting("VALHALLA_CONFIG_DIR"))
    coverage_bbox: tuple[float, float, float, float] = field(
        default_factory=lambda: tuple(_setting("COVERAGE_BBOX"))
    )
    # The boxes of the map's later areas (`routemaker.coverage`), the home one being
    # coverage_bbox; with any, the clip is given all of them as a polygon file
    # (`clip_region`). `areas` is every box, home first, so an override of coverage_bbox
    # moves the home box everywhere it is read.
    other_areas: tuple[tuple[float, float, float, float], ...] = field(
        default_factory=lambda: tuple(
            tuple(b) for name, b in _setting("COVERAGE_AREAS").items() if name != "dc-baltimore"
        )
    )

    # The joined areas' boxes (`routemaker.coverage.joined`; Virginia), part of the home area,
    # and their outlines, which the clip takes in place of those boxes (`clip_region`).
    joined_areas: tuple[tuple[float, float, float, float], ...] = field(
        default_factory=lambda: tuple(
            tuple(b) for area in _setting("COVERAGE_JOINED").values() for b in area["boxes"]
        )
    )
    joined_outlines: tuple[Path, ...] = field(
        default_factory=lambda: tuple(
            Path(area["outline"]) for area in _setting("COVERAGE_JOINED").values()
        )
    )
    # The same areas by name, for the census setting's per-area report alone
    # (`pipeline.census_setting.area_shapes`).
    joined_by_name: dict = field(default_factory=lambda: dict(_setting("COVERAGE_JOINED")))
    areas_by_name: dict = field(default_factory=lambda: dict(_setting("COVERAGE_AREAS")))

    @property
    def coverage_areas(self) -> tuple[tuple[float, float, float, float], ...]:
        return (tuple(self.coverage_bbox), *self.joined_areas, *self.other_areas)

    # The coverage polygon the clip prefers over the box, when a deployment has
    # one. None everywhere today: the repository carries no polygon file, and
    # the box is what PLAN:13's clip is given until it does.
    coverage_polygon: Path | None = field(default_factory=lambda: _setting("COVERAGE_POLYGON"))
    upstreams: dict[str, str] = field(default_factory=lambda: dict(_setting("VALHALLA_UPSTREAMS")))
    # Empty means "choose one", which `__post_init__` does against this
    # context's own `tiles_dir`. A `default_factory` cannot see another field.
    build_id: str = ""
    # Monotonic-clock instant after which no further stage or binary starts.
    deadline: float | None = None

    # --- Checkpoints (pipeline.checkpoint; OWNER-DECISIONS 459) ------------------
    # The Procrastinate job this attempt belongs to, None outside the worker. A
    # checkpoint is resumed only inside the job that wrote it: the job's own retries
    # and an `unwedge_job` requeue keep the id, a new job gets a new one.
    job_id: int | None = None
    # The run this job belongs to (`run_rebuild_now --run-key`), or None. A job with
    # one may also resume a checkpoint an earlier job of the same run key wrote
    # (`checkpoint.same_run`); every input is still measured again.
    run_key: str | None = None
    # Off with REBUILD_CHECKPOINTS=0: nothing is written and nothing is resumed.
    checkpoints: bool = field(default_factory=lambda: bool(_setting("REBUILD_CHECKPOINTS")))
    # The classification manifest this attempt means to resume. FETCH_EXTRACT checks
    # it against the world as it is now and either adopts it (`resumed`) or
    # deletes it and starts fresh under a new build id.
    resume: dict | None = None
    resumed: bool = False
    # Which save point it adopted (`checkpoint.SAVE_POINTS`): what decides the stages kept.
    resumed_from: str | None = None
    # The build id the adopted manifest names, kept apart from `build_id` so the
    # guarded delete has a second source to check it against.
    resumed_build_id: str | None = None
    # A resume was offered and refused (an input moved): this attempt started fresh,
    # so what it checkpoints is not progress on an earlier attempt (459a's retry).
    resume_refused: bool = False
    # Drop the classification's in-memory data once VALIDATE_SEGMENTS has passed, so
    # the tile build has that memory: nothing after it reads them (a resumed attempt
    # never loads them). Set by the worker; off by default so a test can still read
    # a whole run's context afterwards.
    release_after_classification: bool = False
    # A resumed attempt whose staging-only validation numbers changed runs those
    # checks again; the rest of VALIDATE_SEGMENTS needs a context it does not load.
    revalidate_staging: bool = False
    # What the attempt did with its checkpoints, for the log and the run row.
    resume_note: str = ""
    checkpoints_written: int = 0
    # Why checkpoints were turned off part way through this attempt, for the run row.
    checkpoints_off: str = ""
    graphs_reused: list[str] = field(default_factory=list)
    graphs_built: list[str] = field(default_factory=list)
    hasher: checkpoint.Hasher = field(default_factory=checkpoint.Hasher)
    # The directories whose content the classification fingerprint digests.
    code_roots: dict[str, Path] = field(
        default_factory=lambda: {
            name: Path(_setting("BASE_DIR")) / name
            for name in ("src", "fixtures", "lua", "valhalla", "scripts/rating_model")
        }
    )
    # The inputs as they were when the extract was in place and nothing had been read:
    # the checkpoint is written only if they are still the same at the end.
    start_fingerprint: dict | None = None
    # The sample of closures the graphs must keep closed, and the singletrack ways
    # the post-swap probe reads. Computed by VALIDATE_SEGMENTS, which has the ways;
    # VALIDATE_TILES, which does not need them, reads these.
    closure_probes: list | None = None
    # What the steps after the segments' save point need of memory, worked out before it and
    # kept with it: `major`, the named corridors' ways with their names; `formula`, the
    # formula's own level of each way an override row pins.
    derive_inputs: dict[str, dict[int, object]] | None = None
    # What the VALIDATE_SEGMENTS checks that read memory found, where they ran before the
    # segments' save point (which is written only if they found nothing); None where not run.
    memory_failures: list[str] | None = None
    # The override report's text, when the report itself was not built in this process.
    override_summary: str | None = None
    # The minor discrepancies fixed or listed so far (`pipeline.spot_fixes`), in every save
    # point and the checkpoint: a resume writes the whole report.
    spot_fixes: list[spot_fixes.SpotFix] = field(default_factory=list)

    reference: ReferenceData | None = None
    # The merged, *unclipped* extract FETCH_EXTRACT produced or reused, which is
    # what `valhalla_build_admins` is given (PLAN:13). Not `source_pbf`: that one
    # is the clip, and an admin database built from it describes administrative
    # areas that stop at the coverage boundary.
    merged_pbf: Path | None = None
    ways: list[extract.Way] = field(default_factory=list)
    # The ways' nodes tagged `button_operated=yes` (`extract.read_ways`), for
    # `segment.button_operated`; empty where none were read.
    button_nodes: set[int] = field(default_factory=set)
    ways_by_id: dict[int, extract.Way] = field(default_factory=dict)
    # The whole `Match`, not `(aadt, tier)`. The stage that reads this is the
    # last one that could record where a count came from, and the pair dropped
    # the agency and the year on the floor.
    aadt_by_way: dict[int, conflation.Match] = field(default_factory=dict)
    # What the agency street blocks say about each way they were matched to
    # (`conflate_volume`), and the way's tags as the classifier reads them once
    # that is overlaid: a statement about the rider's stress. Only ways a block
    # reached are here.
    road_facts_by_way: dict[int, agency_roads.WayFacts] = field(default_factory=dict)
    # DDOT's PCI reading per District street it reached (`conflate_pavement`,
    # DC-PCI); `inject_tags` hands the applied band to the graph as `rm:pci`.
    pci_by_way: dict[int, pavement.Reading] = field(default_factory=dict)
    # DDOT's bus lane record per street it reached (`pipeline.bus_lanes.match`): the road
    # panel's and the raters' facts (`segment.ddot_bus_lane`), nothing the level reads.
    bus_lane_by_way: dict[int, dict] = field(default_factory=dict)
    # Each way's state (`states.way_states`), kept from CLASSIFY_STRESS for the traffic
    # estimates; and the estimate of each road no agency counted (`pipeline.traffic_estimates`,
    # `segment.volume_estimate`), made once the levels are set and read by none.
    state_by_way: dict[int, str] = field(default_factory=dict)
    volume_estimates: dict[int, dict] = field(default_factory=dict)
    class_tags_by_way: dict[int, dict[str, str]] = field(default_factory=dict)
    # The one thing of the overlay the graph takes too: the direction of
    # traffic the District's record decided (OWNER-DECISIONS 216, "Enforce on
    # all maps"), as the keys it changes in the way's OSM tags
    # (`variants.agency_routing_tags`), laid over them on every variant by
    # `inject_tags`. Only ways whose direction the record changed are here.
    routing_tags_by_way: dict[int, dict[str, str]] = field(default_factory=dict)
    road_attr_sources: dict[int, tuple[tuple[str, str], ...]] = field(default_factory=dict)
    road_disagreements: dict[int, tuple[str, ...]] = field(default_factory=dict)
    stress_by_way: dict[int, object] = field(default_factory=dict)
    # The classifier's result on each way an approved stress row pins, just before the row
    # replaced it (`apply_overrides`): the formula's own level, which the rating sentinels
    # read as well as the published one (review 2026-12-02, R11). Empty on a resumed run.
    formula_by_way: dict[int, object] = field(default_factory=dict)
    # Each unnamed bike way's named street alongside (`facility.side_streets`), found once
    # at the end of `classify_facilities`: for the side-path step and the side-path names.
    # None until then.
    side_streets: dict[int, object] | None = None
    # The `bicycle=use_sidepath` roads with a side path mapped beside them, to that
    # path's name (None where it has none), rated Avoid by `classify_stress` and said
    # "riders are asked to use the side path" in the road panel (review RL-1).
    use_sidepath_paths: dict[int, str | None] = field(default_factory=dict)
    # Whether a count is replaced by its street's median before classification
    # (`pipeline.aadt_smoothing`; OWNER-DECISIONS 285, 296: a data-quality fix
    # the owner can veto, which this is). To veto: set this default to False,
    # commit, and rebuild the pipeline image; the next rebuild classifies every
    # link on the agency's count (docs/OPERATIONS.md, "AADT smoothing, named
    # corridors and the override re-match").
    smooth_volume: bool = True
    # The counts as the agencies gave them, kept when smoothing replaced any, and
    # what smoothing and the named corridors did (for the rebuild report).
    aadt_raw_by_way: dict[int, conflation.Match] = field(default_factory=dict)
    smoothing_report: aadt_smoothing.SmoothingReport | None = None
    # How many streets share each way's one count, where that is worth saying
    # (`count_checks.shared_lines`, `volume_check`).
    count_streets: dict[int, int] = field(default_factory=dict)
    corridor_report: corridors.CorridorReport | None = None
    # The DC-against-OSM discrepancy report's rows (`discrepancies.row`), from the
    # classification, for the list of ways OSM edited after the record that
    # APPLY_OVERRIDES writes once the approved rows are known (`dc_osm_newer`).
    dc_report_rows: list[dict] = field(default_factory=list)
    # The owner's facility class per way (`routemaker.facility`), and the ride
    # times in which a timed closure makes a road car-free. Computed once, after
    # the access overrides, by the first stage that needs them.
    facility_by_way: dict[int, str] = field(default_factory=dict)
    # The trails beside a road that maps its bikeway separately (`facility.beside_separate_roads`),
    # worked out once after the overrides for the facts-changed report and the facility pass.
    beside_separate: set[int] | None = None
    # The roads taken to say `cycleway*=separate` and their own tracks
    # (`facility.roads_with_own_track`), worked out once after the overrides for both.
    own_track: tuple[set[int], set[int]] | None = None
    # The class the map shows where it is not `facility_by_way`'s: a contraflow-only
    # lane (`facility.shown_facility`; the review of 17f69082). Display only.
    facility_shown_by_way: dict[int, str] = field(default_factory=dict)
    # What a road has for bikes beyond its class (`bike_space.bike_space`). Display only.
    bike_space_by_way: dict[int, str] = field(default_factory=dict)
    # The roads that say `cycleway*=separate` AND have a bike way mapped beside
    # them (`facility.roads_with_bikeway_beside`): only these draw faint as "the road beside
    # its cycle track" (OWNER-DECISIONS 73, 78). A road whose tag says so with
    # nothing mapped beside it (Connecticut Avenue NW, Davenport to Everett) is
    # drawn as the busy road it is, not hidden behind a bikeway that is not there.
    separate_roads: set[int] = field(default_factory=set)
    car_free_by_way: dict[int, frozenset[str]] = field(default_factory=dict)
    # The route level of each way in an OSM route relation (`pipeline.trail_routes`).
    trail_routes: dict[int, int] = field(default_factory=dict)
    # Ways in a route=mtb relation (OWNER-DECISIONS 378).
    mountain_bike_ways: set[int] = field(default_factory=set)
    # Ways on a national or international bicycle route, which no mountain-bike marker
    # takes off the map (`pipeline.trail_routes.is_mountain_bike`).
    national_route_ways: frozenset[int] = frozenset()
    # The name of the route relation each way is in (`pipeline.trail_routes`).
    route_names: dict[int, str] = field(default_factory=dict)
    # The blazes of the route relations each way is in (`pipeline.trail_routes.way_blaze`).
    route_blazes: Mapping[int, tuple[tuple[str, str], ...]] = field(default_factory=dict)
    # The East Coast Greenway and US Bicycle Route designations of each way in one
    # (`pipeline.scenic_layer.read_routes`; v0.8.0's Scenic layer, never a stress input).
    scenic_routes: dict[int, set[str]] = field(default_factory=dict)
    # The street-running rail lines of the extract (`pipeline.hazard_layer.read_rails`;
    # v0.10.0's hazard symbols, never a stress input).
    street_rails: list = field(default_factory=list)
    # The ways into Metro and MARC stations (`pipeline.station_links.read_ways_in`): the
    # footways from them become walk-your-bike links (`routemaker.station_links`).
    station_ways_in: list = field(default_factory=list)
    # The node ids of the extract's rail platforms (`pipeline.station_links.read_platform_nodes`):
    # the `bicycle=yes` walkways at them are walked (`routemaker.station_links.platform_walks`).
    platform_nodes: set[int] = field(default_factory=set)
    # The ends of the ferries that take bicycles (`pipeline.station_links.read_docks`): the
    # footways from them are walked (`routemaker.station_links.dock_links`).
    ferry_docks: list = field(default_factory=list)
    # The ways in a hiking, bicycle or mountain-bike route relation
    # (`pipeline.route_relations.read_routes`), read in FETCH_EXTRACT's one pass
    # (`pipeline.source_read`) for the golf rule; None where that pass did not run.
    way_routes: dict | None = None
    # The beach paths (`pipeline.beaches`; the owner, 2026-11-23): the coastline ways cut
    # to the tide line beside a beach, and the beach accesses carried on to them. Their
    # node lists are written into every variant's extract.
    beach_path_ids: set[int] = field(default_factory=set)
    beach_node_list_ways: set[int] = field(default_factory=set)
    # (the roads they lie along, the reviewed list by way), worked out once
    # (`hazard_inputs`); None until then.
    hazard_inputs: tuple | None = None
    # The nodes marked as signals (`signal_marks`); None until then.
    signal_marks: dict | None = None
    # Sidewalks bicycles may not ride: the CBD rule (routemaker.cbd) and a state's or
    # city's law (pipeline.business_districts) (`BARRED_SIDEWALK_REASONS`).
    cbd_sidewalks: set[int] = field(default_factory=set)
    # Mountain-bike singletrack, which every ride type avoids (routemaker.singletrack).
    singletracks: set[int] = field(default_factory=set)
    # The singletracks only the rating closes, which the map draws on the mountain-bike
    # trail layer in their level's colour (pipeline.trail_closures.drawn_singletrack;
    # OWNER-DECISIONS 456); the rest stay hidden.
    drawn_singletracks: set[int] = field(default_factory=set)
    # Of those, the ones the off-road graph rides too (`trail_closures.offroad_graph_keeps`).
    offroad_singletracks: set[int] = field(default_factory=set)
    # Ways mapped closed when wet, which the Mountain Bike graph closes
    # (`routemaker.mtbmode.closed_when_wet`; docs/MTB-TOPO-PLAN.md, slice 6).
    wet_closed: set[int] = field(default_factory=set)
    # Every `rm:no_bicycle` reason of the NO-BIKE-PATHS rules (routemaker.trailaccess,
    # routemaker.zoo, pipeline.trail_closures), cbd_sidewalk and singletrack
    # included, by way; the short dismount connectors routing keeps and the route
    # description flags; the Zoo spur (destination-only); and the ways a future
    # mountain-bike mode would ride.
    no_bicycle: dict[int, str] = field(default_factory=dict)
    walk_bike: set[int] = field(default_factory=set)
    # The longer walks kept through a tunnel (`trail_closures.TrailClosures.tunnel_walks`).
    tunnel_walks: set[int] = field(default_factory=set)
    # Sidewalks, crosswalks and short footway links ridden as a last resort
    # (`routemaker.sidewalks`), rated `sidewalks.TIER`.
    sidewalk_rides: set[int] = field(default_factory=set)
    # Those of them priced above an LTS 4 road (`sidewalks.LAST_RESORT`), rated LTS 4.
    sidewalk_last_resort: set[int] = field(default_factory=set)
    # Those of them an override row rates below LTS 3, priced as paths (`sidewalks.SIDEPATH`).
    sidewalk_sidepaths: set[int] = field(default_factory=set)
    # The short links among them (`sidewalks.links`), which the graphs that ride no sidewalk
    # still walk (`sidewalk_derived`).
    sidewalk_links: set[int] = field(default_factory=set)
    # Sidewalks open to bicycles beside a street closed to public driving and beside none
    # the public drives, priced as a path (`sidewalks.no_public_traffic_sidewalks`).
    no_public_traffic_sidewalks: set[int] = field(default_factory=set)
    # Sidewalks a bicycle may use beside a calm road and beside no busier one, priced as
    # ridden sidewalks (`calm_road_bike_sidewalks`).
    calm_road_bike_sidewalks: set[int] = field(default_factory=set)
    # The whole sidewalk decision (`decide_sidewalks`), which each graph's tags read.
    sidewalk_sets: SidewalkSets | None = None
    # Footways into rail stations and from ferries opened as walk-your-bike links
    # (`routemaker.station_links`), all of them in `walk_bike` too.
    walk_links: set[int] = field(default_factory=set)
    # Walkways at rail platforms that `bicycle=yes` opens, walked and no facility
    # (`routemaker.station_links.platform_walks`), all of them in `walk_bike` too.
    platform_walks: set[int] = field(default_factory=set)
    # Short links the trail rules close, reopened (`routemaker.short_links`): way id ->
    # walked; and those of the mountain-bike class, walked on the standard graphs alone.
    short_links: dict[int, bool] = field(default_factory=dict)
    short_links_mtb: set[int] = field(default_factory=set)
    # Parking aisles where a trail ends, routed as plain service roads
    # (`routemaker.aisle_links`).
    aisle_links: set[int] = field(default_factory=set)
    destination_only: set[int] = field(default_factory=set)
    mtb_only: set[int] = field(default_factory=set)
    # Ways classified at a curated speed limit (`routemaker.speed_corrections`).
    speed_corrected: set[int] = field(default_factory=set)
    # Ways classified with a curated bike lane (`routemaker.bike_lanes`; OWNER-DECISIONS 433).
    bike_lanes_marked: set[int] = field(default_factory=set)
    # The ways the stress map leaves out by their length or their place
    # (pipeline.restricted_areas): the short unnamed paths
    # (facility.short_paths_to_hide), the roads inside a military base, every
    # way inside a cemetery, and a parking lot's own ways.
    short_paths_hidden: set[int] = field(default_factory=set)
    # The sidewalks and crosswalks open to bicycles the map draws after all, as the
    # only link between two pieces of the trail network (`facility.trail_link_sidewalks`).
    trail_link_sidewalks: set[int] = field(default_factory=set)
    # The ways the short-path declutter alone hides (`facility.short_paths_to_hide`), and
    # the footways bicycles may ride the map draws after all as links between two streets
    # (`sidewalks.street_links`).
    short_paths_declutter: set[int] = field(default_factory=set)
    street_links: set[int] = field(default_factory=set)
    # The ways inside a cemetery, routed only to or from a point inside one
    # (`rm:cemetery`; OWNER-DECISIONS 98).
    cemetery_ways: set[int] = field(default_factory=set)
    # A school's or a hospital's own service roads, destination-only for routing alike
    # (`rm:campus_grounds`; `restricted_areas.campus_ways`, the owner 2026-11-26).
    campus_ways: set[int] = field(default_factory=set)
    # Every way inside a military area, and whether the rule closed it
    # (`restricted_areas.military_closures`; the rebuild's military-closures.csv).
    military_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    # The ways an agency's rating says bicycles may not use (MDOT SHA's 5;
    # `agency_lts.PROHIBITING_LEVELS`), closed in `classify_facilities` unless a path or
    # an owner's access override (`agency_ratings.prohibited_closures`).
    agency_prohibited: set[int] = field(default_factory=set)
    # Those of them the closure left open and listed (a path or track, a bridge, an owner's
    # override; `agency_ratings.prohibited_closures`), for VALIDATE_SEGMENTS.
    agency_prohibited_open: set[int] = field(default_factory=set)
    # The ways an approved access override wrote a bicycle key on (APPLY_OVERRIDES):
    # inside a military area, only these reopen by evidence (OWNER-DECISIONS 330, 437).
    bicycle_override_ways: frozenset[int] = frozenset()
    # The ways with an approved level of ours (APPLY_OVERRIDES), a floor already met included.
    stress_override_ways: frozenset[int] = frozenset()
    # The streets behind a closed gate (`routemaker.gated`), closed but where an
    # override's bicycle key reopens one.
    behind_gate_ways: frozenset[int] = frozenset()
    # The paths inside a private community (`routemaker.gated.private_paths`), closed as
    # its streets are.
    private_path_ways: frozenset[int] = frozenset()
    # The silent trail ways a land manager's record opened (`pipeline.trail_uses`).
    trail_use_ways: frozenset[int] = frozenset()
    # The circle parks' walkways opened to bicycles (`routemaker.circleparks`).
    circle_park_ways: set[int] = field(default_factory=set)
    # The Capitol grounds' walks opened to bicycles (`routemaker.capitolgrounds`).
    capitol_ways: set[int] = field(default_factory=set)
    # The Washington Monument grounds' and Constitution Gardens' walks opened to
    # bicycles (`routemaker.mallgrounds`).
    mall_ways: set[int] = field(default_factory=set)
    # Open networks inside a base that meet the outside network at two or more points
    # for no listed reason (`restricted_areas.through_networks`); VALIDATE_SEGMENTS
    # refuses any.
    military_through: list[tuple[list[int], list[int]]] = field(default_factory=list)
    # The same for a secured federal compound (`restricted_areas.secured_closures`;
    # owner report 2026-10-06; the rebuild's secured-closures.csv), and its open
    # networks through; VALIDATE_SEGMENTS refuses any.
    secured_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    secured_through: list[tuple[list[int], list[int]]] = field(default_factory=list)
    # The curated compounds (`restricted_areas.SECURED_AREAS`) the extract has no area for.
    secured_missing: list[str] = field(default_factory=list)
    # The ways inside a quarry, a landfill or an industrial area, closed or left open
    # (`restricted_areas.works_closures`; owner report 2026-10-12; works-closures.csv).
    works_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    # Every way inside a golf course or tagged as a cart path, closed or left open
    # (`restricted_areas.golf_closures`; owner report 2026-10-21; golf-closures.csv).
    golf_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    # Every farm or forest track the tag rules leave open, closed or left open
    # (`restricted_areas.track_closures`; owner report 2026-10-21; track-closures.csv).
    track_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    # Every ATV and off-road motorcycle trail the tag rules leave open, closed or left open
    # (`restricted_areas.atv_closures`; shared with off-road vehicles, Mountain Bike rides only;
    # atv-closures.csv).
    atv_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    # Every unpaved or trail-class way inside a National Park Service unit, closed or left
    # open (36 CFR 4.30; `restricted_areas.nps_closures`; nps-closures.csv).
    nps_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    # Every trail or track inside a federal wilderness, closed or left open (16 U.S.C.
    # 1133(c); `restricted_areas.wilderness_closures`; wilderness-closures.csv).
    wilderness_ways: list[restricted_areas.MilitaryWay] = field(default_factory=list)
    border_nodes_by_way: dict[int, list[borders.BorderNode]] = field(default_factory=dict)
    override_report: overrides.OverrideReport | None = None
    # The fixture ways an approved access override wrote a `bicycle`,
    # `bicycle:forward` or `bicycle:backward` key onto, and the directions it
    # wrote them for, which `inject_tags` reads: the crossings fixture's
    # legality column is withheld where a row overruled it in both directions,
    # so the audited table outranks the checked-in file rather than the other
    # way round, and kept where a row overruled one, so the fixture still
    # decides the direction no reviewer spoke to. Set by the override stage and
    # empty until it runs.
    bicycle_override_directions: dict[int, frozenset[str]] = field(default_factory=dict)
    # The surface class an approved surface override asks the graph for, by way
    # (`overrides.apply_surface`), which `inject_tags` emits as `rm:reviewer_surface`.
    reviewer_surface_by_way: dict[int, str] = field(default_factory=dict)
    # Per variant, not one concatenation of the three. A single `.search` over
    # the three logs joined together is satisfied by whichever variant logged
    # the line first, so two variants could have fallen back to Valhalla's
    # built-in transform and the check would still pass.
    build_logs: dict[variants.Variant, str] = field(default_factory=dict)
    disk_gate: tiles.DiskGate | None = None
    elevation_tiles: list[Path] = field(default_factory=list)
    build_configs: dict[variants.Variant, Path] = field(default_factory=dict)
    swap_outcome: promotion.SwapOutcome | None = None
    # When the override stage read the approved rows. A road-panel edit (core.stress_edits)
    # made after this is not in the table this rebuild builds, so the promotion re-applies it.
    overrides_read_at: datetime | None = None
    drift_report: object | None = None

    def __post_init__(self) -> None:
        if not self.build_id:
            self.build_id = new_build_id(tiles_dir=self.tiles_dir)

    def variant_pbf(self, variant: variants.Variant) -> Path:
        return self.work_dir / f"{variant.value}.osm.pbf"

    def checkpoint_summary(self) -> str:
        """One sentence on what this attempt kept or reused, for the run row."""
        parts = []
        if self.checkpoints_off:
            parts.append(f"checkpoints off ({self.checkpoints_off})")
        if self.resume_note:
            parts.append(self.resume_note)
        if self.graphs_reused or self.graphs_built:
            parts.append(
                "graphs reused: "
                + (", ".join(self.graphs_reused) or "none")
                + "; built: "
                + (", ".join(self.graphs_built) or "none")
            )
        if self.hasher.seconds >= 1:
            parts.append(f"hashing took {self.hasher.seconds:.0f} s")
        return "; ".join(parts)

    def release_classification(self) -> None:
        """Let go of what only the classification stages and VALIDATE_SEGMENTS read.

        The staging schema and the variant extracts hold the result from here on;
        VALIDATE_TILES reads the closure probes and the singletracks, which stay.
        """
        import gc

        for name in (
            "ways",
            "button_nodes",
            "ways_by_id",
            "aadt_by_way",
            "aadt_raw_by_way",
            "road_facts_by_way",
            "pci_by_way",
            "bus_lane_by_way",
            "state_by_way",
            "volume_estimates",
            "class_tags_by_way",
            "routing_tags_by_way",
            "road_attr_sources",
            "road_disagreements",
            "stress_by_way",
            "side_streets",
            "count_streets",
            "use_sidepath_paths",
            "facility_by_way",
            "facility_shown_by_way",
            "bike_space_by_way",
            "separate_roads",
            "car_free_by_way",
            "trail_routes",
            "route_names",
            "route_blazes",
            "scenic_routes",
            "street_rails",
            "hazard_inputs",
            "signal_marks",
            "no_bicycle",
            "border_nodes_by_way",
            "reviewer_surface_by_way",
            "military_ways",
            "secured_ways",
            "works_ways",
            "golf_ways",
            "track_ways",
            "atv_ways",
            "nps_ways",
            "wilderness_ways",
            # Read last by VALIDATE_SEGMENTS (the rating sentinels) and APPLY_OVERRIDES.
            "formula_by_way",
            "dc_report_rows",
            "sidewalk_rides",
            "sidewalk_last_resort",
            "sidewalk_sidepaths",
            "sidewalk_links",
            "no_public_traffic_sidewalks",
            "calm_road_bike_sidewalks",
            "street_links",
            "short_paths_hidden",
            "short_paths_declutter",
            "trail_link_sidewalks",
        ):
            setattr(self, name, type(getattr(self, name))())
        self.reference = None
        self.sidewalk_sets = None
        gc.collect()

    def release_unread(self, *names: str) -> None:
        """Let go of `names` now, where no later stage reads them: only in the worker
        (`release_after_classification`), so a test can still read a whole run's context.
        Each is set to an empty value of its type, as `release_classification` does."""
        if not self.release_after_classification:
            return
        for name in names:
            setattr(self, name, type(getattr(self, name))())

    def require_reference(self) -> ReferenceData:
        if self.reference is None:
            raise ReferenceDataMissing("reference data was never loaded")
        return self.reference


def assert_lua_script_was_loaded(build_log: str, build_config: Path, where: str) -> None:
    """The guard for Valhalla's silent fallback.

    A key it cannot resolve leaves it using the compiled-in transform, dropping
    every derived tag while routing merely looks a little off.

    `where` names the variant, because this is asked once per variant against
    that variant's own log. Asked once against the three joined together, the
    first match satisfied all three and two variants could have fallen back
    without the check noticing.

    What the log is compared against is read out of `build_config` - the file
    this variant's `valhalla_build_tiles` was handed - rather than from a
    constant here. `mjolnir.graph_lua_name` in that file is the instruction
    Valhalla was given, so this asks the only question worth asking: did the
    build load the script its own config named. A second copy of the path in
    this module would be the copy that goes stale, and the failure it would
    hide is precise - a generator retargeted at another script would produce
    builds that loaded exactly what they were told to and failed validation
    against a path nothing had used since.
    """
    config = json.loads(Path(build_config).read_text())
    expected = config.get("mjolnir", {}).get("graph_lua_name")
    if not expected:
        raise ValidationFailed(
            f"the {where} build config {build_config} names no mjolnir.graph_lua_name, so "
            "the build was never told which transform to load and nothing can say whether "
            "it loaded the right one"
        )
    match = LUA_LOADED_PATTERN.search(build_log)
    if match is None:
        raise ValidationFailed(
            f"the {where} tile build never logged 'Using LUA script:', so Valhalla fell back "
            "to its built-in transform and every derived tag was dropped"
        )
    loaded = match.group(1)
    # Compared as full paths: Valhalla's own built-in script is also called
    # graph.lua, so a basename match would pass the very fallback this catches.
    if loaded != expected:
        raise ValidationFailed(
            f"the {where} tile build loaded {loaded!r}, not this project's {expected!r}"
        )


def assert_no_rule_violations(build_log: str, where: str) -> None:
    """The reader `ROUTEMAKER-VIOLATION` never had.

    The transform cannot refuse an element: `LuaTagTransform::Transform` runs
    each entry point under lua_pcall and hands back an empty tag map when it
    fails, so an `error()` guard deletes the element instead of refusing it.
    `lua/routemaker_remap.lua` therefore keeps the element, drops the offending
    change, and writes a line to stderr under a fixed prefix - and both that
    file and `lua/graph.lua` say in as many words that this stage asserts no
    such line appears in the parse log. Nothing did. A guard that fires is the
    remap having tried to write `highway` or `maxspeed`, or to deny a bicycle at
    a border-control node: a graph built around a rule this project states it
    does not break, promoted without anyone being told.

    Read off the build log, which is both streams of `valhalla_build_tiles`: the
    Lua writes to `io.stderr` while Valhalla's own lines go to stdout under
    the top-level `logging.type: std_out`.
    """
    offending = [line for line in build_log.splitlines() if VIOLATION_LOG_PREFIX in line]
    if not offending:
        return
    shown = "; ".join(line.strip() for line in offending[:REPORTED_VIOLATIONS])
    more = (
        ""
        if len(offending) <= REPORTED_VIOLATIONS
        else f" (and {len(offending) - REPORTED_VIOLATIONS} more)"
    )
    raise ValidationFailed(
        f"the {where} tile build logged {len(offending)} {VIOLATION_LOG_PREFIX} line(s), so the "
        f"transform refused a change it was asked to make and the graph is not the one this "
        f"project describes: {shown}{more}"
    )


# The table each database is read back through, and the only thing that tells a
# built database from a file of the right shape. Both names are upstream's:
# `valhalla_build_admins` creates `admins` (src/mjolnir/adminbuilder.cc) and
# `valhalla_build_timezones` ships the `tz_world` table its consumers query.
# NOT CONFIRMED AGAINST A REAL BUILD - no Valhalla binary has run here - which
# is why a table that cannot be read is reported with the error SQLite gave
# rather than swallowed.
ADMIN_AND_TIMEZONE_TABLES = {"admin": "admins", "timezone": tiles.TIMEZONE_TABLE}


def _sqlite_row_count(path: Path, table: str) -> int:
    """Rows in one table of a SQLite file, read directly.

    Python's own `sqlite3` rather than the `sqlite3` binary through the command
    runner: the pipeline image is not required to carry that binary, and a check
    that silently depends on one would fail for the wrong reason on a box
    without it.

    Opened read-only through a URI so that reading a database cannot create or
    journal one; a path that is not a database raises here and the caller
    reports it.
    """
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return int(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
    finally:
        connection.close()


def assert_admin_and_timezone_databases_were_built(
    build_configs: dict[variants.Variant, Path],
) -> None:
    """The other half of SF3: the commands ran, and they left something usable.

    `mjolnir.admin` and `mjolnir.timezone` are retargeted into the dated build
    directory, and Valhalla (3.5.1 to 3.9.1) does not fail a build that cannot
    find either - it logs "Admin db not found. Not saving admin information."
    and "Time zone db not found. Not saving time zone information." and carries
    on (src/mjolnir/graphbuilder.cc:431-444 at 3.5.1, 479-500 at 3.6.3). The
    result is a graph whose edges carry no timezone, which is invisible until a
    `date_time` request quietly evaluates every conditional restriction against
    nothing.

    Each database is queried rather than weighed. A non-empty file is a weak
    claim: `valhalla_build_timezones` redirects a shell script's stdout, so a
    script that failed after printing its first progress line leaves a file with
    bytes in it and no schema, and an admin build that parsed an extract with no
    boundary relations - which is exactly what building admins from the *clipped*
    extract tends toward - leaves a perfectly valid database with an empty
    `admins` table. Both read back as a graph with no admin or timezone
    information, and both used to pass this check.
    """
    missing: list[str] = []
    for variant in variants.Variant:
        config_path = build_configs.get(variant)
        if config_path is None:
            missing.append(f"{variant.value}: no build config")
            continue
        config = json.loads(Path(config_path).read_text())
        for key, table in ADMIN_AND_TIMEZONE_TABLES.items():
            path = Path(config["mjolnir"][key])
            if not path.is_file():
                missing.append(f"{variant.value}: mjolnir.{key} = {path} is absent")
                continue
            try:
                rows = _sqlite_row_count(path, table)
            except sqlite3.Error as error:
                missing.append(
                    f"{variant.value}: mjolnir.{key} = {path} is not a database with a "
                    f"{table} table in it ({error})"
                )
                continue
            if rows <= 0:
                missing.append(f"{variant.value}: mjolnir.{key} = {path} holds no {table} rows")
    if missing:
        raise ValidationFailed(
            "the tile build left no usable database at these configured paths, so the graph "
            "carries no admin or timezone information and every date_time request evaluates "
            "its conditional restrictions against nothing: " + "; ".join(missing)
        )


def assert_elevation_reached_the_tiles(max_grade_on_known_steep_edge: float) -> None:
    """Caching the HGT data is not the same as using it: with no elevation
    directory, use_hills is inert and the grade cap has no grade to read."""
    if max_grade_on_known_steep_edge <= 0.0:
        raise ValidationFailed(
            "a known steep edge reports zero grade, so the tile build ran without "
            "its elevation directory and every hills dial is inert"
        )


def assert_derived_tags_reached_the_tiles(sentinel_value: str | None, expected: str) -> None:
    """The other half of the plan's guard, which the first version omitted.

    The log line proves a script was loaded; it does not prove the script did
    anything. Reading a known edge back is what proves the derived tags survived
    into the graph.
    """
    if sentinel_value != expected:
        raise ValidationFailed(
            f"a known edge reports {sentinel_value!r} for its derived value, not "
            f"{expected!r}; the transform loaded but produced nothing usable"
        )


# The long trails' sentinel (operations review SF-1 of ZOOMED-TRAILS): each way in
# `settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS` must come out on a long bicycle route
# in a named run of at least this much (8 mi, the z10 unpaved bar), and the table
# must hold at least `settings.REBUILD_LONG_TRAIL_FLOORS` rows on a long route and
# in a run of LONG_TRAIL_FLOOR_RUN_M (the z11 paved bar, 2.5 mi).
LONG_TRAIL_SENTINEL_ROUTE = ROUTE_LONG_BICYCLE
LONG_TRAIL_SENTINEL_RUN_M = round(Z10_UNPAVED_RUN_MI * METRES_PER_MILE)
LONG_TRAIL_FLOOR_RUN_M = round(Z11_PAVED_RUN_MI * METRES_PER_MILE)


# The ride layer's sentinel and floors (OWNER-DECISIONS 391, 402a; the same idea as the
# long trails'): the path sentinels (the W&OD and the C&O, which are long trails too) must
# come out in a connected network or run of at least LONG_TRAIL_SENTINEL_RUN_M, the road
# sentinel in a calm run of at least the road bar, and the table must hold at least
# `settings.REBUILD_CALM_RUN_FLOORS` path rows in a run of the path bar and road rows in a
# calm run of the road bar.
CALM_PATH_RUN_M = round(RIDE_PATH_RUN_MI * METRES_PER_MILE)
CALM_ROAD_RUN_M = round(RIDE_ROAD_RUN_MI * METRES_PER_MILE)


def assert_calm_runs(
    summary,
    path_sentinels: Sequence[int],
    street_sentinels: Sequence[int],
    floors: Sequence[int],
    listed: list,
) -> None:
    """The z12-13 "where to ride" layer's runs came out of the rebuild: `calm_run_m`
    is written by this rebuild alone and the tiles filter on it silently, so a pass
    that lost the names or the geometry would promote a z12-13 map holding nothing
    but the roads closed to cars. A sentinel that moved or was re-rated while the floors and
    another sentinel hold goes in `listed` (`_sentinels_or_floors`)."""
    if summary.unset_named:
        raise ValidationFailed(
            f"{summary.unset_named} named ride-layer candidates are still at calm_run_m 0: "
            "the calm-run derive did not run to the end"
        )
    wanted = [(way, LONG_TRAIL_SENTINEL_RUN_M, "path") for way in path_sentinels]
    wanted += [(way, CALM_ROAD_RUN_M, "road") for way in street_sentinels]
    # Every sentinel and the floors are checked before raising, so one cloud run
    # names every one that fails rather than the first.
    gaps = []
    for way, minimum, kind in wanted:
        if way not in summary.sentinels:
            before = "not in the table"
            words = (
                f"the calm-run {kind} sentinel way {way} is not in the segment table; if the "
                "extract split or replaced it, move the sentinel "
                "(settings.REBUILD_SENTINEL_CALM_PATH_WAYS or _STREET_WAYS), don't drop it"
            )
        elif summary.sentinels[way] < minimum:
            before = f"a run of {summary.sentinels[way]} m"
            words = (
                f"the calm-run {kind} sentinel way {way} came out at a run of "
                f"{summary.sentinels[way]} m, not {minimum} m or more: the names or the "
                "geometry were lost, and z12-13 would drop the long paths and calm roads"
            )
        else:
            continue
        gaps.append((way, before, words))
    path_floor, street_floor = floors
    problems = []
    if summary.path_rows < path_floor or summary.street_rows < street_floor:
        problems.append(
            f"{summary.path_rows} path rows are in a run of {CALM_PATH_RUN_M} m or more and "
            f"{summary.street_rows} road rows in a calm run of {CALM_ROAD_RUN_M} m or more, under "
            f"the floors of {path_floor} and {street_floor} (settings.REBUILD_CALM_RUN_FLOORS): "
            "the ride layer did not come out of the rebuild"
        )
    _sentinels_or_floors(spot_fixes.CALM_RUNS, len(wanted), gaps, problems, listed)


def _sentinels_or_floors(
    check: str, sentinels: int, gaps: Sequence[tuple], floors: Sequence[str], listed: list
) -> None:
    """Refuse a layer below its floors, or with every one of its `sentinels` in `gaps` (way,
    what it is, the problem in words). Otherwise a gap is one road that moved or
    was re-rated (F06, F07 and F24 each cost a whole build): it goes in `listed`."""
    if floors or (gaps and len(gaps) >= sentinels):
        raise ValidationFailed("; ".join([*(words for *_, words in gaps), *floors]))
    listed.extend(
        spot_fixes.SpotFix(spot_fixes.LISTED, check, way, found, "not changed", words)
        for way, found, words in gaps
    )


def assert_long_trails(
    summary,
    sentinel_ways: Sequence[int],
    floors: Sequence[int],
    listed: list,
) -> None:
    """The zoomed-out map's long trails came out of the rebuild (OWNER-DECISIONS
    375): the columns are written by this rebuild alone and the tiles filter on
    them silently, so a pass that lost the route relations or the names would
    promote a z10-11 map holding little but the car-free roads. One sentinel of several
    goes in `listed`, as in `assert_calm_runs`."""
    if summary.unjudged_bridges:
        raise ValidationFailed(
            f"{summary.unjudged_bridges} bridge candidates are still at trail_bridge 3: "
            "the bridge judging did not run to the end"
        )
    # Every sentinel and the floors are checked before raising, as in assert_calm_runs.
    gaps = []
    for way in sentinel_ways:
        if way not in summary.sentinels:
            words = (
                f"the long-trail sentinel way {way} is not in the segment table; if the "
                "extract split or replaced it, move the sentinel "
                "(settings.REBUILD_SENTINEL_LONG_TRAIL_WAYS), don't drop it"
            )
            gaps.append((way, "not in the table", words))
            continue
        route, run = summary.sentinels[way]
        if route < LONG_TRAIL_SENTINEL_ROUTE or run < LONG_TRAIL_SENTINEL_RUN_M:
            words = (
                f"the long-trail sentinel way {way} came out at route level {route} and a "
                f"run of {run} m, not a long bicycle route ({LONG_TRAIL_SENTINEL_ROUTE}) in a "
                f"run of {LONG_TRAIL_SENTINEL_RUN_M} m or more: the route relations or the "
                "names were lost, and z10-11 would drop the long trails"
            )
            gaps.append((way, f"route level {route}, a run of {run} m", words))
    route_floor, run_floor = floors
    problems = []
    if summary.on_long_route < route_floor or summary.in_long_run < run_floor:
        problems.append(
            f"{summary.on_long_route} rows are on a long route and {summary.in_long_run} in "
            f"a run of {LONG_TRAIL_FLOOR_RUN_M} m or more, under the floors of {route_floor} "
            f"and {run_floor} (settings.REBUILD_LONG_TRAIL_FLOORS): the long trails did not "
            "come out of the rebuild"
        )
    _sentinels_or_floors(spot_fixes.LONG_TRAILS, len(sentinel_ways), gaps, problems, listed)


def is_rated_osm_closure(tags: dict[str, str]) -> bool:
    """A way OSM itself closes to bicycles that carries an `mtb:*` rating, read
    narrowly enough that upstream's transform certainly keeps it closed.

    The ratings are what the parser reopened such a way from. `bicycle=no` with
    `foot` not `no` (a `foot=no` way nothing else may use is dropped outright,
    so it has no edge to read), and none of the keys upstream lets open a
    direction over `bicycle=no`.
    """
    if tags.get("bicycle") != "no" or tags.get("foot") == "no":
        return False
    if not any(key.startswith("mtb:") for key in tags):
        return False
    if any(key in tags for key in _OPENS_OVER_BICYCLE_NO):
        return False
    if tags.get("service") == "driveway":
        return False
    return not any(key.startswith("cycleway") for key in tags)


def probe_point(coordinates: Sequence[tuple[float, float]]) -> tuple[float, float] | None:
    """The midpoint of a way's longest segment: on the way's own line, and as
    far from its end nodes, where other ways' edges meet it, as it can be."""
    best: tuple[float, tuple[float, float]] | None = None
    for (lon1, lat1), (lon2, lat2) in itertools.pairwise(coordinates):
        length = (lon2 - lon1) ** 2 + (lat2 - lat1) ** 2
        if length > 0 and (best is None or length > best[0]):
            best = (length, ((lon1 + lon2) / 2, (lat1 + lat2) / 2))
    return None if best is None else best[1]


def _spread(ids, limit: int) -> list[int]:
    """At most `limit` of `ids`, evenly spaced through them in id order, so the
    sample is the same for the same extract and reaches across the region."""
    ordered = sorted(ids)
    if len(ordered) <= limit:
        return ordered
    step = len(ordered) / limit
    return [ordered[int(index * step)] for index in range(limit)]


def closure_probes(context: RebuildContext) -> list[tiles.ClosureProbe]:
    """The gate's sample: singletrack (the rule's own ways) and rated OSM
    closures, each bounded, each with a point on its own line."""
    reference = context.require_reference()
    by_id = context.ways_by_id or {way.osm_id: way for way in context.ways}

    def walkable(osm_id: int) -> bool:
        way = by_id.get(osm_id)
        return way is not None and way.tags.get("foot") != "no"

    singles = [osm_id for osm_id in context.singletracks if walkable(osm_id)]
    osm = [
        way.osm_id
        for way in context.ways
        if way.osm_id not in context.singletracks
        and way.osm_id not in reference.bridge_bicycle_legal
        and is_rated_osm_closure(way.tags)
    ]
    probes = []
    single_ids = _spread(singles, CLOSURE_GATE_SINGLETRACKS)
    chosen = single_ids + _spread(osm, CLOSURE_GATE_OSM_CLOSURES)
    reasons = {osm_id: singletrack.NO_BICYCLE for osm_id in single_ids}
    # The new rules' ways, by reason: walkable, and not a bridge a fixture opens.
    by_reason: dict[str, list[int]] = {}
    no_bicycle = getattr(context, "no_bicycle", None) or {}
    destination_only = getattr(context, "destination_only", None) or set()
    for osm_id, reason in no_bicycle.items():
        if reason == singletrack.NO_BICYCLE or reason in BARRED_SIDEWALK_REASONS:
            continue
        if osm_id in chosen:
            continue
        if osm_id in reference.bridge_bicycle_legal or osm_id in destination_only:
            continue
        if walkable(osm_id):
            by_reason.setdefault(reason, []).append(osm_id)
    for reason, ids in sorted(by_reason.items()):
        for osm_id in _spread(ids, CLOSURE_GATE_PER_REASON):
            chosen.append(osm_id)
            reasons[osm_id] = reason
    for osm_id in chosen:
        point = probe_point(by_id[osm_id].coordinates)
        if point is not None:
            probes.append(tiles.ClosureProbe(osm_id, point[0], point[1], reasons.get(osm_id, "")))
    return probes


def write_closure_reports(
    out_dir: Path,
    probes,
    singletracks,
    drawn_singletracks: Collection[int] = frozenset(),
    offroad_singletracks: Collection[int] = frozenset(),
) -> None:
    """What the post-swap probe reads (scripts/probe_bicycle_closures.py).

    `mtb_graph_open` is 1 on a probe the Mountain Bike graph opens on purpose
    (`trail_closures.mtb_graph_keeps`: the mountain-bike class and the singletrack the
    layer draws), so the post-swap probe still holds that graph to the undrawn singletrack
    (bicycle=no, hiking-only, private and the rest), as the rebuild's own readback does."""
    out_dir.mkdir(parents=True, exist_ok=True)

    def mtb_open(p) -> str:
        return "1" if trail_closures.mtb_graph_keeps(p.reason, p.way_id, drawn_singletracks) else ""

    def offroad_open(p) -> str:
        return (
            "1"
            if trail_closures.offroad_graph_keeps(p.reason, p.way_id, offroad_singletracks)
            else ""
        )

    (out_dir / CLOSURE_PROBES_REPORT).write_text(
        "way_id,lon,lat,reason,mtb_graph_open,offroad_graph_open\n"
        + "".join(
            f"{p.way_id},{p.lon:.7f},{p.lat:.7f},{p.reason},{mtb_open(p)},{offroad_open(p)}\n"
            for p in probes
        )
    )
    (out_dir / SINGLETRACK_REPORT).write_text("".join(f"{w}\n" for w in sorted(singletracks)))


def assert_bicycle_closures_reached_the_tiles(readbacks: dict) -> None:
    """No staged graph may leave a sampled closure open to bicycles.

    And each graph that keeps trails must have found some of them: a read that
    finds no edge for any probe passes vacuously, which is what a locate in the
    wrong place or a changed response would look like. The no-trail graph drops
    every trail-class way, singletrack included, so it is held to the first
    rule only.
    """
    missing = [v.value for v in variants.Variant if v not in readbacks]
    if missing:
        raise ValidationFailed(
            f"no bicycle-closure read-back for {', '.join(missing)}, so nothing says "
            "those graphs keep singletrack closed"
        )
    for variant, readback in readbacks.items():
        if readback.open_to_bicycles:
            shown = ", ".join(str(w) for w in readback.open_to_bicycles[:REPORTED_VIOLATIONS])
            raise ValidationFailed(
                f"the {variant.value} graph is open to bicycles on "
                f"{len(readback.open_to_bicycles)} of {readback.probed} ways it must keep "
                f"closed (singletrack or OSM's own bicycle=no), e.g. way {shown}: "
                "something reopened them after the transform, as Valhalla's parser did "
                "from their mtb:* ratings (lua/graph.lua, remap.strip_ratings_if_closed)"
            )
        if variant is not variants.Variant.NO_TRAIL and readback.probed and not readback.found:
            raise ValidationFailed(
                f"the {variant.value} graph has no edge on any of the {readback.probed} "
                "bicycle-closure probes, so the read tested nothing"
            )
    logger.info(
        "bicycle closures held in every graph: %s",
        ", ".join(
            f"{variant.value} {readback.found}/{readback.probed} found"
            for variant, readback in readbacks.items()
        ),
    )


def assert_reference_lts4_street(
    context: RebuildContext,
    street: str,
    min_share: float,
    north_of_lat: float,
    north_min_share: float,
) -> lts_sentinels.StreetTiers | None:
    """The owner's reference LTS 4 road came out LTS 4 (OWNER-DECISIONS 408, 409;
    `pipeline.lts_sentinels`). Off with an empty street; skipped, with a warning, on a
    rebuild with no agency street layer installed (it classifies from OSM alone)."""
    if not street:
        return None
    reference = context.require_reference()
    if not reference.road_blocks:
        logger.warning(
            "no agency street layer is installed, so the reference LTS 4 road (%s) is not checked",
            street,
        )
        return None
    ids = lts_sentinels.block_ids(reference.road_blocks, street)
    if not ids:
        raise ValidationFailed(
            f"the installed Roadway Block has no block named {street}, so the owner's "
            "reference LTS 4 road (OWNER-DECISIONS 408) cannot be checked"
        )
    tiers = lts_sentinels.street_tiers(context.staging_schema, street, ids, north_of_lat)
    found = lts_sentinels.problems(tiers, min_share, north_min_share)
    # No rows read at all, or none north of the line: a data fault, refused either way.
    if tiers.total_m <= 0 or tiers.north_m <= 0:
        _owner_calls_found([], found)
    _owner_calls_found(found, [])
    logger.info(
        "%s: %.0f%% LTS 4, %.0f%% north of %.4f N",
        street,
        100 * tiers.share,
        100 * tiers.north_share,
        north_of_lat,
    )
    formula_by_way = getattr(context, "formula_by_way", None) or {}
    if formula_by_way:
        # The same reading on the formula's own level, where rows pin the street (R11):
        # listed, as a gap on the published level is.
        formula = {
            w: (int(r.tier), getattr(r, "rule", "") or "")
            for w, r in formula_by_way.items()
            if getattr(r, "tier", None) is not None
        }
        own = lts_sentinels.formula_street_tiers(
            street,
            lts_sentinels.street_rows(context.staging_schema, ids),
            north_of_lat,
            formula,
        )
        for gap in lts_sentinels.problems(own, min_share, north_min_share):
            logger.warning("the formula alone, before override rows: %s", gap)
        logger.info(
            "%s by the formula alone: %.0f%% LTS 4, %.0f%% north of %.4f N",
            street,
            100 * own.share,
            100 * own.north_share,
            north_of_lat,
        )
    return tiers


def reopen_links(
    context: RebuildContext,
    military: Sequence[restricted_areas.MilitaryWay],
    secured: Sequence[restricted_areas.MilitaryWay],
) -> tuple[list[restricted_areas.MilitaryWay], list[restricted_areas.MilitaryWay]]:
    """`restricted_areas.open_links` over the rebuild's ways, for both rules at once (a
    link can join a base's open path to a compound's): the open nodes are those of every
    way either rule left open and of every bicycle-open way neither judged."""
    found = [*military, *secured]
    if not any(m.closed for m in found):
        return list(military), list(secured)
    judged = {m.way_id: m for m in found}
    node_ids: dict[int, Sequence[int]] = {}
    open_nodes: set[int] = set()
    for way in context.ways:
        nodes = getattr(way, "node_ids", None) or ()
        m = judged.get(way.osm_id)
        if m is not None:
            node_ids[way.osm_id] = nodes
            if not m.closed:
                open_nodes.update(nodes)
        elif restricted_areas.open_to_bicycles(way.tags):
            open_nodes.update(nodes)
    links = restricted_areas.open_links(found, node_ids, open_nodes)
    if links:
        logger.info(
            "short links between open paths inside closed areas, left open "
            "(restricted_areas.WHY_LINK): %d ways %s",
            len(links),
            sorted(links)[:20],
        )
    return (
        restricted_areas.with_open_links(military, links),
        restricted_areas.with_open_links(secured, links),
    )


def military_through_networks(
    context: RebuildContext, found: Sequence[restricted_areas.MilitaryWay] | None = None
) -> list[tuple[list[int], list[int]]]:
    """`restricted_areas.through_networks` over the rebuild's ways: the outside
    ways it needs are only those that share a node with an open in-base way.
    `found` is the military rule's ways (the default) or the secured compounds'
    (`context.secured_ways`); outside is outside both."""
    if found is None:
        found = context.military_ways
    inside = {m.way_id for m in context.military_ways} | {
        m.way_id for m in getattr(context, "secured_ways", None) or ()
    }
    open_in = {m.way_id for m in found if not m.closed}
    by_id = context.ways_by_id or {way.osm_id: way for way in context.ways}
    open_nodes = {node for way_id in open_in for node in getattr(by_id.get(way_id), "node_ids", ())}
    node_ids = {}
    outside_open = set()
    for way in context.ways:
        if way.osm_id in open_in:
            node_ids[way.osm_id] = way.node_ids
        elif (
            way.osm_id not in inside
            and way.node_ids
            and not open_nodes.isdisjoint(way.node_ids)
            and restricted_areas.open_to_bicycles(way.tags)
        ):
            node_ids[way.osm_id] = way.node_ids
            outside_open.add(way.osm_id)
    return restricted_areas.through_networks(found, node_ids, outside_open)


def _list_gone(context: RebuildContext, check: str, ways: Sequence[int]) -> None:
    """List a closure check's ways the extract no longer has. The area's own rule still closes
    whatever way took their place, and its floor still stops the build."""
    why = "gone from OpenStreetMap or renumbered; replace it in the settings or the fixture"
    spot_fixes.add(
        context,
        *(
            spot_fixes.SpotFix(
                spot_fixes.LISTED, check, way_id, "not in the extract", "not changed", why
            )
            for way_id in ways
        ),
    )


def assert_military_closures(
    context: RebuildContext,
    sentinel_ways: Sequence[int],
    min_closed: Mapping[str, int] | None = None,
) -> int:
    """Ways inside a military area were closed (owner report 2026-10-05): each
    sentinel way, a Joint Base Anacostia-Bolling walkway or service road with no
    access tag of its own, carries `rm:no_bicycle=military` where the extract has
    it. A sentinel the extract no longer has is warned about, not refused (OSM
    renumbers ways); the closure gate reads a sample of the reason's ways back
    from every graph. Returns the number of ways closed."""
    closed = sum(1 for m in context.military_ways if m.closed)
    by_site = Counter(m.installation for m in context.military_ways if m.closed)
    # A floor's key is one installation's OSM name, or a tuple of names counted
    # together: overlapping outlines (Bolling's old outline inside JBAB) split their
    # ways by which area holds most of each, and that tie-break can move with any
    # OSM edit, so only their sum is held.
    short = {}
    for site, floor in (min_closed or {}).items():
        names = (site,) if isinstance(site, str) else tuple(site)
        count = sum(by_site.get(name, 0) for name in names)
        if count < floor:
            short[site] = (count, floor)
    if short:
        raise ValidationFailed(
            "military areas closed fewer ways than their floor (closed, floor): "
            f"{short}; an installation's outline was lost or renamed upstream, so its "
            "roads and paths could be routed again (OWNER-DECISIONS 437; "
            "REBUILD_SENTINEL_MILITARY_MIN_CLOSED)"
        )
    if context.military_through:
        named = [
            (ways[:5], len(ways), len(entries)) for ways, entries in context.military_through[:5]
        ]
        raise ValidationFailed(
            "open networks inside a military area meet the public network at two or more "
            f"points (first ways, ways, entries): {named}; a route could pass through a base "
            "(OWNER-DECISIONS 437)"
        )
    present = {way.osm_id for way in context.ways}
    wrong = [
        way_id
        for way_id in sentinel_ways
        if way_id in present
        and context.no_bicycle.get(way_id) != restricted_areas.MILITARY_NO_BICYCLE
    ]
    missing = [way_id for way_id in sentinel_ways if way_id not in present]
    if missing:
        logger.warning(
            "military-closure sentinel ways not in the extract (renumbered?): %s", missing
        )
        _list_gone(context, "military closures", missing)
    if wrong:
        raise ValidationFailed(
            f"ways {wrong} inside Joint Base Anacostia-Bolling are not closed to bicycles "
            "(rm:no_bicycle=military): the military-area rule did not run or lost its areas, "
            "so a route could run through a base again (owner report 2026-10-05)"
        )
    logger.info(
        "military areas: %d ways closed to bicycles, %d left open (military-closures.csv)",
        closed,
        len(context.military_ways) - closed,
    )
    return closed


def assert_secured_closures(
    context: RebuildContext,
    sentinel_ways: Sequence[int],
    min_closed: Mapping[str, int] | None = None,
) -> int:
    """Ways inside a secured federal compound were closed (owner report 2026-10-06):
    each sentinel way, a James J. Rowley Training Center road or path with no access
    tag of its own, carries `rm:no_bicycle=secured` where the extract has it; each
    floored compound (by its `SECURED_AREAS` name) closed at least its floor, so an
    outline deleted or renumbered upstream fails the build rather than reopening the
    compound; and no open network inside one meets the public network at two or
    more points. Returns the number of ways closed."""
    found = getattr(context, "secured_ways", None) or []
    closed = sum(1 for m in found if m.closed)
    by_site = Counter(m.installation for m in found if m.closed)
    short = {
        site: (by_site.get(site, 0), floor)
        for site, floor in (min_closed or {}).items()
        if by_site.get(site, 0) < floor
    }
    if short:
        missing = getattr(context, "secured_missing", None) or []
        raise ValidationFailed(
            "secured federal compounds closed fewer ways than their floor (closed, floor): "
            f"{short}; curated areas the extract no longer has: {missing or 'none'}. An "
            "outline was lost, renumbered or renamed upstream, so its roads and paths could "
            "be routed again (owner report 2026-10-06; restricted_areas.SECURED_AREAS, "
            "REBUILD_SENTINEL_SECURED_MIN_CLOSED)"
        )
    through = getattr(context, "secured_through", None) or []
    if through:
        named = [(ways[:5], len(ways), len(entries)) for ways, entries in through[:5]]
        raise ValidationFailed(
            "open networks inside a secured federal compound meet the public network at two "
            f"or more points (first ways, ways, entries): {named}; a route could pass through "
            "one (owner report 2026-10-06)"
        )
    present = {way.osm_id for way in context.ways}
    wrong = [
        way_id
        for way_id in sentinel_ways
        if way_id in present
        and context.no_bicycle.get(way_id) != restricted_areas.SECURED_NO_BICYCLE
    ]
    missing_ways = [way_id for way_id in sentinel_ways if way_id not in present]
    if missing_ways:
        logger.warning(
            "secured-closure sentinel ways not in the extract (renumbered?): %s", missing_ways
        )
        _list_gone(context, "secured closures", missing_ways)
    if wrong:
        raise ValidationFailed(
            f"ways {wrong} inside the James J. Rowley Training Center are not closed to "
            "bicycles (rm:no_bicycle=secured): the secured-compound rule did not run or lost "
            "its areas, so a route could run through the compound again (owner report "
            "2026-10-06)"
        )
    logger.info(
        "secured federal compounds: %d ways closed to bicycles, %d left open "
        "(secured-closures.csv)",
        closed,
        len(found) - closed,
    )
    return closed


def assert_works_closures(
    context: RebuildContext,
    id_range: Sequence[int] | None,
    min_present: int = 0,
) -> int:
    """The Travilah quarry's haul roads were closed (owner report 2026-10-12: a Cat 4 climb
    down into the pit, over ways tagged only `highway=track` inside `landuse=quarry`).
    Every highway way the extract has whose OSM id lies in `id_range` (first, last) must
    carry `rm:no_bicycle=works`; fewer than `min_present` of them in the extract is warned
    about (renumbered upstream?). Returns how many were checked."""
    found = getattr(context, "works_ways", None) or []
    closed = sum(1 for m in found if m.closed)
    checked = 0
    if id_range:
        first, last = id_range
        in_range = [
            way.osm_id
            for way in context.ways
            if first <= way.osm_id <= last and (getattr(way, "tags", None) or {}).get("highway")
        ]
        checked = len(in_range)
        wrong = [
            way_id
            for way_id in in_range
            if context.no_bicycle.get(way_id) != restricted_areas.WORKS_NO_BICYCLE
        ]
        if checked < min_present:
            logger.warning(
                "works-closure sentinel: %d of %d Travilah quarry ways (%d..%d) in the extract "
                "(renumbered upstream?)",
                checked,
                min_present,
                first,
                last,
            )
            spot_fixes.add(
                context,
                spot_fixes.SpotFix(
                    spot_fixes.LISTED,
                    "works closures",
                    f"Travilah quarry {first}..{last}",
                    f"{checked} ways of {min_present}",
                    "not changed",
                    "fewer of the quarry's ways than expected: renumbered upstream?",
                ),
            )
        if wrong:
            raise ValidationFailed(
                f"ways {wrong} in the Travilah quarry are not closed to bicycles "
                "(rm:no_bicycle=works): the works rule did not run or lost its areas, so a "
                "route or a climb could run through the quarry again (owner report 2026-10-12; "
                "REBUILD_SENTINEL_WORKS_CLOSED_RANGE)"
            )
    logger.info(
        "quarries, landfills and industrial areas: %d ways closed to bicycles, %d left open "
        "(works-closures.csv)",
        closed,
        len(found) - closed,
    )
    return checked


def sentinel_street_problems(reference: ReferenceData) -> list[str]:
    """The reference LTS 4 street and the owner's stretches each name a block the installed
    Roadway Block has. Read from the reference data alone, so checked when it is loaded
    and in `rebuild_preflight`, not first at VALIDATE_SEGMENTS (~4.8 h in). Nothing with
    no agency street layer installed: those sentinels are skipped then."""
    if not reference.road_blocks:
        return []
    streets = [_setting("REBUILD_SENTINEL_LTS4_STREET")] + [
        lts_sentinels.Stretch.of(row).street for row in _setting("REBUILD_SENTINEL_STRETCHES")
    ]
    return [
        f"the installed Roadway Block has no block named {street}, so its sentinel cannot be "
        "checked"
        for street in dict.fromkeys(s for s in streets if s)
        if not lts_sentinels.block_ids(reference.road_blocks, street)
    ]


def assert_closure_rules(context: RebuildContext) -> None:
    """The military, secured-compound, works and Zoo sentinels, together, as soon as the
    facility classes have made their data (INJECT_TAGS, ~1.5 h in) rather than at
    VALIDATE_SEGMENTS after the 2.5 h segment write: they read only the in-memory ways and
    closures, so a lost outline fails the build hours sooner."""
    failures = _Failures()
    failures.check(
        assert_military_closures,
        context,
        _setting("REBUILD_SENTINEL_MILITARY_CLOSED_WAYS"),
        _setting("REBUILD_SENTINEL_MILITARY_MIN_CLOSED"),
    )
    failures.check(
        assert_secured_closures,
        context,
        _setting("REBUILD_SENTINEL_SECURED_CLOSED_WAYS"),
        _setting("REBUILD_SENTINEL_SECURED_MIN_CLOSED"),
    )
    failures.check(
        assert_works_closures,
        context,
        _setting("REBUILD_SENTINEL_WORKS_CLOSED_RANGE"),
        _setting("REBUILD_SENTINEL_WORKS_MIN_IN_RANGE"),
    )
    failures.check(assert_zoo_rule, context)
    failures.raise_if_any()


def assert_zoo_rule(context: RebuildContext) -> None:
    """The Zoo rule (OWNER-DECISIONS 291(4); `routemaker.zoo`) still fits the extract:
    each of its seven hand-listed spur ways is there, a piece of the Rock Creek Trail
    inside the Zoo's outline is open, and so are at least the fixture's floor of trail
    ways there (`zoo.check`). An upstream retag fails the rebuild rather than cutting the
    trail on every graph (hunt A5, 2026-11-08). Some of the spur's ways gone is listed: the Zoo
    rule closes whatever took their place, so nothing opens, and a route to the Zoo may end
    short of the racks until the fixture is refreshed. All of them gone fails it. Nothing is
    checked on an extract with no way inside the Zoo (a test's)."""
    gone: list[int] = []
    problems = zoo.check(
        ((way.osm_id, way.tags, way.coordinates) for way in context.ways),
        getattr(context, "no_bicycle", None) or {},
        gone,
    )
    _list_gone(context, "Zoo spur", gone)
    if problems:
        raise ValidationFailed("the Zoo rule no longer fits the extract: " + "; ".join(problems))


def _owner_calls_found(found: list[str], blocking: list[str]) -> None:
    """A road the owner called that came out at another level: listed, and the build refused
    only with `REBUILD_OWNER_CALLS_REFUSE` on. The owner, 2026-11-13: his calls tune the
    method, never override it ("Ignore my own calls"; "If something is wrong the solution is
    more context or adjusting the prompt"), so a gap goes back to the raters. A stretch that
    could not be read at all (`blocking`) still refuses the build."""
    if found and _setting("REBUILD_OWNER_CALLS_REFUSE"):
        blocking = [*blocking, *found]
    else:
        for gap in found:
            logger.warning("owner's call not met (listed for the raters): %s", gap)
    if blocking:
        raise ValidationFailed("; ".join(blocking))


def assert_known_roads(
    schema: str,
    path,
    formula: Mapping[int, float] | None,
    listed: list,
) -> list:
    """Each road the owner has called (`REBUILD_KNOWN_ROADS`, `pipeline.known_roads`) came
    out at his level, read back from the staging schema by where it is, not by way id, so
    an override row a re-match lost is caught. Off with an empty path. With `formula` (way:
    its level before its override row), the formula's own level is read too, and a gap
    there is listed, never refused (review 2026-12-02, R11). A few roads whose rows are gone
    (moved or redrawn) go in `listed`; every one of them gone, or more than
    `spot_fixes.MAX_LOST_ROADS`, refuses the build."""
    roads = known_roads.load(path)
    if not roads:
        return []
    if formula:
        # Many of these roads were called because the formula disagreed, so one summary
        # line, not a warning per road every rebuild.
        short = [
            road.name
            for road in roads
            if known_roads.formula_problems(road, known_roads.read_rows(schema, road), formula)
        ]
        logger.info(
            "owner's calls the formula alone (before override rows) does not meet: %d of %d%s",
            len(short),
            len(roads),
            f" ({', '.join(short)})" if short else "",
        )
    _found, read = known_roads.check(schema, roads)
    gaps, lost = [], []
    for tiers in read:
        logger.info(
            "known road %s: %.0f%% at %s", tiers.road.name, 100 * tiers.share, tiers.road.wanted
        )
        problems = known_roads.problems(tiers)
        if known_roads.unread(tiers):
            lost.append((tiers.road.name, "too few road rows", "; ".join(problems)))
        else:
            gaps.extend(problems)
    refuse = (
        _setting("REBUILD_OWNER_CALLS_REFUSE")
        or len(lost) >= len(roads)
        or len(lost) > spot_fixes.MAX_LOST_ROADS
    )
    _owner_calls_found(gaps, [words for *_, words in lost] if refuse else [])
    listed.extend(
        spot_fixes.SpotFix(
            spot_fixes.LISTED, spot_fixes.KNOWN_ROADS, name, before, "not changed", words
        )
        for name, before, words in lost
    )
    return read


def assert_owner_stretches(context: RebuildContext, rows: Sequence) -> list:
    """Each owner-rated stretch (`REBUILD_SENTINEL_STRETCHES`; OWNER-DECISIONS 432) came
    out at the owner's tier. Off with no rows; skipped, with a warning, with no agency
    street layer installed, as the reference LTS 4 road is."""
    stretches = [lts_sentinels.Stretch.of(row) for row in rows]
    if not stretches:
        return []
    reference = context.require_reference()
    if not reference.road_blocks:
        logger.warning(
            "no agency street layer is installed, so the owner's stretches are not checked"
        )
        return []
    found, gaps, read = [], [], []
    for stretch in stretches:
        ids = lts_sentinels.block_ids(reference.road_blocks, stretch.street)
        if not ids:
            found.append(
                f"the installed Roadway Block has no block named {stretch.street}, so "
                f"{stretch.decision} cannot be checked"
            )
            continue
        tiers = lts_sentinels.stretch_tiers(context.staging_schema, stretch, ids)
        read.append(tiers)
        (gaps if tiers.total_m > 0 else found).extend(lts_sentinels.stretch_problems(tiers))
        logger.info(
            "%s %.4f-%.4f N: %.0f%% at tier %d (%s)",
            stretch.street,
            stretch.south_lat,
            stretch.north_lat,
            100 * tiers.share,
            stretch.tier,
            stretch.decision,
        )
    _owner_calls_found(gaps, found)
    return read


def agency_rated(result, ratings, tags: Mapping[str, str], *, urban: bool):
    """`result` with the agencies' own `ratings` over it, then the owner's rural floor and
    service-road step again, which rank above them (`apply_agency_ratings`)."""
    mapped = facility.facility(dict(tags))
    return service_road_step(
        rural_floor(
            agency_lts.apply(
                result,
                ratings,
                facility_mapped=mapped is not facility.Facility.NONE,
                painted_lane=mapped is facility.Facility.LANE,
            ),
            tags,
            urban=urban,
        ),
        tags,
    )


def osm_tags_tier(result, tags: Mapping[str, str], ratings, *, urban: bool, owner_lane=False):
    """The tier the rebuild would give a way on `tags`, from the classifier's `result` on
    them: the curated lane's owner tier where `owner_lane` (no agency rating then, as
    `apply_agency_ratings` skips such a way), the rural floor and service-road step, then
    the way's agency `ratings`, the chain the way's real tier goes through.

    For the DC-against-OSM reports' "tier OSM only" (hunt 3, stress 3): the bare formula
    there was set beside a "tier with DC" that has DDOT's rating and the owner's steps in
    it, so a way DDOT rates LTS 3 whose formula says LTS 2 was listed 3 against 2 and the
    suggested stress row would have dropped DDOT's rating, though the OSM edit changed no
    tier."""
    if owner_lane:
        result = bike_lanes.owner_tier(result, tags)
    result = service_road_step(rural_floor(result, tags, urban=urban), tags)
    if ratings and not owner_lane:
        result = agency_rated(result, ratings, tags, urban=urban)
    return result


def assert_rating_rules(context: RebuildContext) -> None:
    """The owner's rating rules hold over the whole built table (review 2026-10-29;
    `pipeline.lts_sentinels`): the rural floor, Montgomery's 5 as 4.5 (Avoid where our own
    formula says Avoid), and MDOT SHA's bans closed or listed. Read from the staging schema,
    so what is checked is what would be promoted; a rural candidate is dropped where its tags
    exempt it from the floor."""
    schema = context.staging_schema
    by_id = context.ways_by_id or {way.osm_id: way for way in context.ways}
    rural = []
    for way_id in lts_sentinels.rural_lts1_ways(schema):
        way = by_id.get(way_id)
        tags = context.class_tags_by_way.get(way_id, way.tags if way is not None else {})
        if rural_floor_applies(tags, urban=False):
            rural.append(way_id)
    # A `moco-lts5-*` row keeps Avoid where our own rules already said Avoid
    # (`overrides.stress_adjustment`'s `own_avoid`), as `agency_lts.apply` does for the layer.
    county_five = [
        way_id
        for way_id in lts_sentinels.county_five_ways(schema)
        if not lts_sentinels.own_avoid_kept(context.stress_by_way.get(way_id))
    ]
    open_bans = [
        way_id
        for way_id in lts_sentinels.open_ban_ways(schema)
        if way_id not in context.agency_prohibited_open
    ]
    # The same floor on the formula's own level where a row pins the way (R11): a rater's
    # row hides a lost floor from the published check. Listed, not refused.
    formula_rural = []
    formula_by_way = getattr(context, "formula_by_way", None) or {}
    for way_id in lts_sentinels.pinned_rural_road_ways(schema) if formula_by_way else ():
        own = formula_by_way.get(way_id)
        if own is None or own.tier is not Stress.LTS1 or getattr(own, "half", False):
            continue
        way = by_id.get(way_id)
        tags = context.class_tags_by_way.get(way_id, way.tags if way is not None else {})
        if rural_floor_applies(tags, urban=False):
            formula_rural.append(way_id)
    formula_gap = lts_sentinels.formula_rural_problem(formula_rural)
    if formula_gap:
        logger.warning("the formula alone, before override rows: %s", formula_gap)
    found = lts_sentinels.rating_rule_problems(rural, county_five, open_bans)
    if found:
        raise ValidationFailed("; ".join(found))
    logger.info(
        "rating rules hold: no rural road at LTS 1, every Montgomery 5 at 4.5, every MDOT SHA "
        "ban closed or listed"
    )


def assert_mass_capacity(
    summary, min_share: float | None = None, median_range: Sequence[float] | None = None
) -> None:
    """The Mass Ride capacity column came out of the rebuild (OWNER-DECISIONS 325-327,
    387): present on nearly every road and path row, in a plausible range
    (`pipeline.mass_capacity`). The map colours by it and falls back silently
    without it, so a pass that lost it would promote the old map unannounced."""
    found = mass_capacity.problems(
        summary,
        mass_capacity.MIN_SHARE if min_share is None else min_share,
        tuple(mass_capacity.MEDIAN_RANGE_RPM if median_range is None else median_range),
    )
    if found:
        raise ValidationFailed("; ".join(found))


def apply_beside_busy_road(stress_by_way: dict, side_streets: dict) -> int:
    """Rate each side path or protected lane from the street it runs beside
    (`stress.beside_busy_road_step`): the busiest level among the street's ways that carry at
    least `BESIDE_BUSY_ROAD_MIN_SHARE` of the path's length found beside it. Returns how many
    ways the step moved."""
    from routemaker.stress import BESIDE_BUSY_ROAD_MIN_SHARE, beside_busy_road_step

    moved = 0
    for path_id, found in side_streets.items():
        current = stress_by_way.get(path_id)
        if current is None:
            continue
        total = sum(found.metres_by_way.values())
        levels = [
            level_of(stress_by_way[street_id])
            for street_id, metres in found.metres_by_way.items()
            if street_id in stress_by_way
            and stress_by_way[street_id].tier is not None
            and total > 0
            and metres >= BESIDE_BUSY_ROAD_MIN_SHARE * total
        ]
        stepped = beside_busy_road_step(current, max(levels, default=None))
        if stepped is not current:
            stress_by_way[path_id] = stepped
            moved += 1
    return moved


def rate_side_paths(ways, stress_by_way: dict) -> tuple[dict, int]:
    """The side paths and protected lanes beside busy roads (`stress.BESIDE_BUSY_ROAD_RULE`;
    the owner, 2026-11-12): each unnamed bike way's named street alongside
    (`facility.side_streets`) and the level it takes from it (`apply_beside_busy_road`). Returns
    the streets found, kept for the side-path names (`write_segments`), and how many ways the
    step moved.

    Run once every street's level is final: after the rows (a row on the street sets the
    level the path reads, a row on the path stands), after the circle parks', Capitol
    grounds' and Mall's walks are opened, and after `car_free_tier_1` and
    `raise_ridden_sidewalks` (`classify_facilities`), so a road closed to cars for good,
    lowered to LTS 1 there, never lifts the path beside it."""
    side_streets = facility.side_streets([(way.osm_id, way.tags, way.coordinates) for way in ways])
    return side_streets, apply_beside_busy_road(stress_by_way, side_streets)


def volume_check(osm_id: int, stress, context) -> str | None:
    """A count that looks wrong on the way, in words (`pipeline.count_checks`), for the segment
    table's `volume_check`; None where nothing does. Information only: the count stands.

    The older record is the District block's own count (`context.road_facts_by_way`, 2020)
    beside a newer count line's (`context.aadt_by_way`, any source but the block inventory's
    own); the street's median nearby is the smoothing pass's (`context.smoothing_report`)."""
    count = getattr(stress, "volume_aadt", None)
    if not count:
        return None
    match = context.aadt_by_way.get(osm_id)
    facts = context.road_facts_by_way.get(osm_id)
    older = (
        facts
        if facts is not None and facts.aadt and match is not None and match.source != "inventory"
        else None
    )
    # A report from a checkpoint written before `medians` has none.
    medians = getattr(context.smoothing_report, "medians", None) or {}
    streets = (getattr(context, "count_streets", None) or {}).get(osm_id)
    found = count_checks.flags(
        count,
        lanes=getattr(stress, "lanes", None),
        lanes_fewer=getattr(stress, "lanes_fewer", None),
        oneway=getattr(stress, "oneway", None),
        older=older.aadt if older else None,
        older_year=older.aadt_year if older else None,
        street_median=medians.get(osm_id),
        line_streets=streets,
    )
    return count_checks.check_text(found)


def estimated_volumes(context, reference) -> dict:
    """`traffic_estimates.make`, or nothing where it fails: information for people, never a reason
    to fail. But a worker killed (out of memory) or the time budget spent fails the build."""
    try:
        return traffic_estimates.make(
            context.ways,
            context.stress_by_way,
            context.state_by_way,
            reference.urban_way_ids,
            reference.setting_by_way,
            context.reference_dir / hpms.FILE_NAME,
        )
    except (BrokenProcessPool, RebuildTimedOut):
        raise
    except Exception:  # noqa: BLE001
        logger.exception("traffic estimates: not made; uncounted roads say so alone")
        return {}


# Ways whose tags `facility_kinds` packs at once.
KINDS_CHUNK = 20_000


def facility_kinds(ways: Sequence, class_tags_by_way: Mapping, beside: Collection[int]):
    """What the facility rules read off each way's own tags, in order: its class, the class the map
    shows, its bike space, when it is closed to cars, and whether the tags OSM gives it make it an
    off-road path (`car_free_tier_1`). On the rebuild's forked workers (`conflation.WORKERS`), which
    read the tags packed: a worker reading the ways' own would copy most of their memory."""

    def asked(start: int) -> list[tuple]:
        # The tags the classifier read where an agency's street layer
        # corrected them, so the facility the map draws is the facility the
        # tier was scored on.
        return [
            (way.tags, class_tags_by_way.get(way.osm_id), way.osm_id in beside)
            for way in ways[start : start + KINDS_CHUNK]
        ]

    starts = range(0, len(ways), KINDS_CHUNK)
    fork = forked.will_fork(len(ways), conflation.WORKERS)
    packed = (
        [pickle.dumps(asked(start), pickle.HIGHEST_PROTOCOL) for start in starts] if fork else []
    )

    def read(chunk: int) -> tuple[list[tuple], array]:
        # A way's answer as its place among the few different ones.
        different: dict[tuple, int] = {}
        found = array("l")
        for own, corrected, by_road in (
            pickle.loads(packed[chunk]) if fork else asked(starts[chunk])
        ):
            tags = own if corrected is None else corrected
            shown = facility.shown_facility(tags, beside_separate_road=by_road)
            kind = (
                facility.facility(tags, beside_separate_road=by_road).value,
                None if shown is None else shown.value,
                bike_space.bike_space(tags),
                facility.car_free_when(own),
                facility.facility(own) is facility.Facility.PATH,
            )
            found.append(different.setdefault(kind, len(different)))
        return list(different), found

    for part in forked.map_slices(
        lambda start, stop: [read(chunk) for chunk in range(start, stop)],
        len(starts),
        conflation.WORKERS if fork else 1,
        min_items=1,
        deadline=conflation.DEADLINE,
    ):
        for different, found in part:
            for number in found:
                yield different[number]


def car_free_tier_1(way, stress_by_way: dict, off_road: bool | None = None) -> bool:
    """Make a road closed to motor traffic for good tier 1, as the weekend graph
    makes a weekend closure; True when it did.

    PLAN:354: "A road closed to motor vehicles outright is a path", and a path
    carries no motor traffic to be stressed by. The classifier rates the road
    from its class and speed as though cars used it (Beach Drive NW, corrected
    car-free by the owner, came out tier 3), so the segment table reported the
    road as LTS 3 and the transform put the stress penalty on it. Replaced
    after the overrides (an approved `motor_vehicle=no` row counts), and only
    where no curated stress row set the tier: the owner's word on a way wins.
    `off_road`: whether its tags make it an off-road path, where known (`facility_kinds`).
    """
    from routemaker.classes import TRAIL_CLASS_HIGHWAY
    from routemaker.stress import MOTOR_RESTRICTED_RULE, Stress, StressResult

    if way.tags.get("highway") in TRAIL_CLASS_HIGHWAY:
        return False
    # A road (not a trail, not a motor-only class) the facility rule reads as
    # an off-road path because it is closed to motor traffic.
    if off_road is None:
        off_road = facility.facility(way.tags) is facility.Facility.PATH
    if not off_road:
        return False
    current = stress_by_way.get(way.osm_id)
    if current is None or getattr(current, "adjustment", None) is not None:
        return False
    # Already tier 1 by the classifier's own reading, nothing to correct; but a tier 1
    # the motor-restriction cap set (OWNER-DECISIONS 444) is this rule's case, and gets
    # its reason and its count.
    if current.tier is Stress.LTS1 and not current.rule.startswith(MOTOR_RESTRICTED_RULE):
        return False
    stress_by_way[way.osm_id] = StressResult(
        tier=Stress.LTS1,
        rule=f"closed to motor traffic: an off-road path (was: {current.rule})",
        assumed=current.assumed,
        volume_source=current.volume_source,
        volume_aadt=current.volume_aadt,
        volume_year=current.volume_year,
        attr_sources=current.attr_sources,
        speed_mph=current.speed_mph,
        lanes=current.lanes,
        lanes_fewer=current.lanes_fewer,
        oneway=current.oneway,
        graph_oneway=current.graph_oneway,
        default_speed_mph=current.default_speed_mph,
    )
    return True


def very_stressful(stress) -> bool:
    """Rated 4.5 or Avoid."""
    if stress is None or stress.tier is None:
        return False
    tier = int(stress.tier)
    # An owner's half step is on the adjustment, an agency's on the rating (`writers._half`).
    return tier >= int(Stress.AVOID) or (tier == 4 and writers._half(stress))


# A road rated 4 whose traffic runs this fast is one a rider leaves for the sidewalk beside
# it, as a 4.5 or Avoid road is. The audit of the home area's rules against Southwest
# Florida (2026-11-25): the rule below was set where a level 4 road is a 30 to 35 mph city
# artery, which "a lot of people would still ride" (the owner, 2026-10-21); there, 1,557 mi
# are rated 4 and most are 45 mph multilane roads whose sidewalk is the place riders use
# (and may: Fla. Stat. 316.2065(9)). The figure is our default, unmeasured. The speed is
# the one read for the road (a tag or an agency's record): where the classifier only
# assumed a speed there is none (`StressResult.speed_mph`), and the road does not count.
FAST_ROAD_MPH = 45.0


def sidewalk_beats_road(stress) -> bool:
    """Whether a sidewalk beside a road rated so is priced as a link rather than a last
    resort: the road is rated 4.5 or Avoid, or rated 4 with traffic at FAST_ROAD_MPH or more."""
    if very_stressful(stress):
        return True
    if stress is None or stress.tier is None or int(stress.tier) != 4:
        return False
    speed = getattr(stress, "speed_mph", None)
    return speed is not None and speed >= FAST_ROAD_MPH


def last_resort_sidewalks(
    ways: Collection,
    stress_by_way: dict,
    ridden: Collection[int],
    links: Collection[int],
    roadless: Collection[int] | None = None,
) -> set[int]:
    """The ridden footways priced above an LTS 4 road (`sidewalks.LAST_RESORT`; the owner,
    2026-10-21, "Beside 4.5/Avoid only"): all but the links, the sidewalks running
    beside a road rated 4.5 or Avoid or a fast road rated 4 (`sidewalk_beats_road`,
    `sidewalks.beside`), and the sidewalks running beside no road at all.

    The last-resort price keeps a rider on the calmer road beside a sidewalk; with no road
    beside it there is none to keep to, and the "sidewalk" is a connector, priced as a link.
    The owner, of the walk joining the two ends of Briggs Road in Glenmont
    (OSM 656603494, `footway=sidewalk`, 410 ft, no road beside it): "a short connector path
    on briggs road that was open to bikes but not included"; routes rode 0.7 mi round."""
    from routemaker.classes import TRAIL_CLASS_HIGHWAY

    asked, roads, stressful = [], [], []
    for way in ways:
        if way.osm_id in ridden:
            if way.osm_id not in links and way.tags.get("footway") == "sidewalk":
                asked.append((way.osm_id, way.coordinates))
        elif way.tags.get("highway") not in TRAIL_CLASS_HIGHWAY:
            roads.append((way.osm_id, way.coordinates))
            if sidewalk_beats_road(stress_by_way.get(way.osm_id)):
                stressful.append((way.osm_id, way.coordinates))
    if roadless is None:
        roadless = beside_roads(sidewalks.roadless, asked, roads)
    return (
        set(ridden) - set(links) - beside_roads(sidewalks.beside, asked, stressful) - set(roadless)
    )


# A road whose sidewalk is worth riding: rated 3 or more (`sidewalks.TIER`). The owner,
# 2026-12-10: "don't bother showing or routing sidewalks on calm roads", then "Have the
# sidewalk rated when it's near a busy road (3+), but ignore it where it would be
# prohibited or on a calm road."
BUSY_ROAD_TIER = sidewalks.TIER
# The bicycle tags that send a rider off the road itself, onto what runs beside it.
OFF_ROAD_BICYCLE = frozenset({"use_sidepath", "optional_sidepath"})
# How many sidewalks, one after another, a trail end may be carried along to reach the open
# network when it lands on a calm road's sidewalk (`calm_road_sidewalks`). Our default,
# unmeasured; past it every sidewalk looked at stays ridden.
CALM_REACH_WAYS = 6


def keeps_its_sidewalk(stress, tags: dict[str, str], closed: bool) -> bool:
    """Whether a road's sidewalk stays ridden: the road is rated `BUSY_ROAD_TIER` or more,
    has no rating, is closed to bicycles (by RouteMaker's rules or its own tags), or is
    tagged to send riders to its side path."""
    if closed or not sidewalks.bicycle_open(tags):
        return True
    from routemaker.tags import narrow_access_lists

    bicycle = narrow_access_lists(tags).get("bicycle", "")
    if any(part.strip() in OFF_ROAD_BICYCLE for part in bicycle.split(";")):
        return True
    if stress is None or stress.tier is None:
        return True
    return int(stress.tier) >= BUSY_ROAD_TIER


def calm_road_sidewalks(
    ways: Collection,
    stress_by_way: dict,
    ridden: Collection[int],
    keep: Collection[int],
    closed: Collection[int] = frozenset(),
) -> set[int]:
    """The ridden sidewalks (`footway=sidewalk`; never a crosswalk) that run beside a calm
    road (rated below `BUSY_ROAD_TIER`) and beside no busier one (`keeps_its_sidewalk`): a
    rider keeps to the calm road. The owner, 2026-12-10: "we should discourage sidewalk riding
    unless the road is especially stressful, due to the increased chances of hooks"; "don't
    bother showing or routing sidewalks on calm roads". First closed; then, the same day,
    "Let's avoid hard and fast rules and focus on moderating based on penalties and reasonable
    numbers": `decide_sidewalks` prices them as last resorts (above an LTS 4 road), so a
    route rides one only where nothing else connects, and never in place of the calm road.

    `keep` holds the ones that stay open whatever runs beside them: the links where a bike
    way stops (`sidewalks.links`, cut-throughs, stubs, gap links), the sidewalks beside no
    road (`sidewalks.roadless`) and the side paths a rater rates
    (`rated_sidepath_sidewalks`). `closed` holds the roads RouteMaker's rules close.

    A trail or a kept link that ends on a calm road's sidewalk keeps that sidewalk, and the
    sidewalks after it up to the first that meets the open network (a crosswalk, a road, a
    ridden sidewalk), at most `CALM_REACH_WAYS` of them: a link reaches only 160 ft, and a
    trail ending mid-block must not be left stranded."""
    ways = list(ways)
    asked = [
        (way.osm_id, way.coordinates)
        for way in ways
        if way.osm_id in ridden and way.osm_id not in keep and way.tags.get("footway") == "sidewalk"
    ]
    found = _beside_calm_roads_only(ways, stress_by_way, asked, closed)
    return found - _calm_sidewalks_a_trail_needs(ways, found, ridden, keep, closed)


def _beside_calm_roads_only(
    ways: list, stress_by_way: dict, asked: list, closed: Collection[int]
) -> set[int]:
    """The `asked` ways (id, coordinates) beside a calm road and beside no busier one
    (`keeps_its_sidewalk`), as `sidewalks.beside` reads beside."""
    from routemaker.classes import TRAIL_CLASS_HIGHWAY

    if not asked:
        return set()
    sidewalk_ids = {osm_id for osm_id, _ in asked}
    calm, busy = [], []
    for way in ways:
        if way.osm_id in sidewalk_ids or way.tags.get("highway") in TRAIL_CLASS_HIGHWAY:
            continue
        if keeps_its_sidewalk(stress_by_way.get(way.osm_id), way.tags, way.osm_id in closed):
            busy.append((way.osm_id, way.coordinates))
        else:
            calm.append((way.osm_id, way.coordinates))
    return beside_roads(sidewalks.beside, asked, calm) - beside_roads(sidewalks.beside, asked, busy)


# The bicycle tags that let a bicycle use a sidewalk without signing it for bicycles
# (`bicycle=designated` is a signed side path, priced as one wherever it runs).
ALLOWING_BICYCLE = sidewalks.SIDEWALK_GRANTS - {"designated"}


def calm_road_bike_sidewalks(
    ways: Collection,
    stress_by_way: dict,
    closed: Collection[int] = frozenset(),
    skip: Collection[int] = frozenset(),
) -> set[int]:
    """The sidewalks a bicycle may use (`ALLOWING_BICYCLE`) beside a calm road (rated below
    `BUSY_ROAD_TIER`) and beside no busier one, which lua/routemaker_remap.lua prices as a
    ridden sidewalk (`rm:calm_road_sidewalk`): the calm road beside it wins.

    The owner, 2026-12-10, of routes riding the Mall's sidewalks beside Madison and Jefferson
    Drives (15 mph, LTS 2): "It tends to route me too much onto sidewalks along the mall ...
    The roads are often fine." Those walks carry `bicycle=yes` + `segregated=no`, which
    `M.priced_as_sidepath` priced as a shared path, below the drive. A tag letting a bicycle
    on a sidewalk says it is allowed, not that it is better than the street; the rule for
    untagged sidewalks (`calm_road_sidewalks`: "don't bother showing or routing sidewalks on
    calm roads") prices these too, though they stay open, since the tag opens them.

    Not a signed side path (`bicycle=designated`), a named one (a trail's stretch), a
    segregated one (`segregated=yes`: its own bicycle side), nor one in `skip` (a street closed
    to public driving). A rater's row below LTS 3 no longer keeps a path price here: beside
    calm roads only, the road is the reasonable way, as for `rated_sidepath_sidewalks`
    (2026-12-10); it is rated as a ridden sidewalk over the row (`raise_ridden_sidewalks`),
    so the level shown and the meters that rank routes agree with the price."""
    ways = list(ways)
    asked = []
    for way in ways:
        tags = way.tags
        if tags.get("highway") != "footway" or tags.get("footway") != "sidewalk":
            continue
        if tags.get("bicycle") not in ALLOWING_BICYCLE or way.osm_id in skip:
            continue
        if tags.get("name") or tags.get("segregated") == "yes":
            continue
        asked.append((way.osm_id, way.coordinates))
    return _beside_calm_roads_only(ways, stress_by_way, asked, closed)


def _calm_sidewalks_a_trail_needs(
    ways: list,
    calm: set[int],
    ridden: Collection[int],
    keep: Collection[int],
    closed,
) -> set[int]:
    """The calm road sidewalks a trail or kept link ends on, and those carrying it on to the
    open network (`calm_road_sidewalks`), at most CALM_REACH_WAYS ways."""
    from routemaker.classes import TRAIL_CLASS_HIGHWAY

    if not calm:
        return set()
    by_node: dict[int, list[int]] = {}
    nodes_of: dict[int, Sequence[int]] = {}
    anchors: set[int] = set(keep)
    network: set[int] = set()
    # Only a calm sidewalk is asked what touches it, so only their nodes are noted.
    asked = {node for way in ways if way.osm_id in calm for node in way.node_ids}
    for way in ways:
        osm_id = way.osm_id
        trail = (
            way.tags.get("highway") in TRAIL_CLASS_HIGHWAY
            and way.tags.get("footway") not in sidewalks.SIDEWALK_KINDS
            and osm_id not in closed
            and sidewalks.bicycle_open(way.tags)
        )
        if trail:
            anchors.add(osm_id)
        if osm_id in calm:
            pass
        elif osm_id in ridden or osm_id in keep or trail:
            network.add(osm_id)
        elif way.tags.get("highway") not in TRAIL_CLASS_HIGHWAY and sidewalks.bicycle_open(
            way.tags
        ):
            network.add(osm_id)
        else:
            continue
        if osm_id in calm:
            nodes_of[osm_id] = way.node_ids
        for node in way.node_ids:
            if node in asked:
                by_node.setdefault(node, []).append(osm_id)

    def touching(osm_id: int) -> set[int]:
        return {
            other
            for node in nodes_of.get(osm_id, ())
            for other in by_node.get(node, ())
            if other != osm_id
        }

    needed: set[int] = set()
    for start in calm:
        if not touching(start) & anchors:
            continue
        # Breadth first along calm sidewalks until one meets the open network (not the
        # anchor that led here); the path to it is kept, or all looked at past the reach.
        parent: dict[int, int | None] = {start: None}
        frontier, reached = [start], None
        for _step in range(CALM_REACH_WAYS):
            following = []
            for current in frontier:
                around = touching(current)
                if (around & network) - anchors - {start}:
                    reached = current
                    break
                for other in around & calm:
                    if other not in parent:
                        parent[other] = current
                        following.append(other)
            if reached is not None or not following:
                break
            frontier = following
        if reached is None:
            needed |= set(parent)
            continue
        while reached is not None:
            needed.add(reached)
            reached = parent[reached]
    return needed


def _sidewalks_only_a_trail_reaches(ways: list, nobike: trail_closures.TrailClosures) -> set[int]:
    """The ridden sidewalks that lead from a trail and, joined end to end, meet no open street:
    a closed sidewalk past them is the trail's way out."""
    from routemaker.classes import TRAIL_CLASS_HIGHWAY

    run_of: dict[int, Sequence[int]] = {}
    trails: set[int] = set()
    streets: set[int] = set()
    for way in ways:
        if way.osm_id in nobike.sidewalk_rides:
            if way.tags.get("footway") in sidewalks.CROSSWALK_KINDS:
                streets.update(way.node_ids)
            else:
                run_of[way.osm_id] = way.node_ids
        elif way.osm_id not in nobike.reasons and sidewalks.bicycle_open(way.tags):
            trail = way.tags.get("highway") in TRAIL_CLASS_HIGHWAY
            (trails if trail else streets).update(way.node_ids)
    at: dict[int, list[int]] = {}
    for osm_id, nodes in run_of.items():
        for node in nodes:
            at.setdefault(node, []).append(osm_id)
    found: set[int] = set()
    seen: set[int] = set()
    for start in run_of:
        if start in seen:
            continue
        seen.add(start)
        joined, nodes, left = {start}, set(), [start]
        while left:
            for node in run_of[left.pop()]:
                nodes.add(node)
                for other in at[node]:
                    if other not in seen:
                        seen.add(other)
                        joined.add(other)
                        left.append(other)
        if nodes & trails and not nodes & streets:
            found |= joined
    return found


def walk_barred_sidewalks(
    nobike: trail_closures.TrailClosures, ways: Collection, opened: Collection[int] = frozenset()
) -> None:
    """Walk the sidewalks the law bars riding on (`pipeline.business_districts`) that carry a trail,
    or a ridden link, on to the open network, so the law's closure strands no trail. A link
    reaches only 160 ft (`trail_closures.add_sidewalk_rides`); this is the further reach
    `calm_road_sidewalks` keeps, on foot. A sidewalk open to bicycles, by its tag or in `opened`
    (a signed bicycle route), counts as a trail here: many side paths are mapped as one."""
    ways = list(ways)
    barred = {w for w, r in nobike.reasons.items() if r in business_districts.WALKABLE}
    if not barred:
        return
    # A crosswalk already meets its road, so it needs no sidewalk to reach one.
    links = {
        way.osm_id
        for way in ways
        if way.tags.get("footway") not in sidewalks.CROSSWALK_KINDS
        and (
            way.osm_id in nobike.sidewalk_links
            or (
                way.osm_id not in nobike.reasons
                and way.tags.get("footway") == "sidewalk"
                and (way.osm_id in opened or sidewalks.bicycle_open(way.tags))
            )
        )
    } | _sidewalks_only_a_trail_reaches(ways, nobike)
    walked = _calm_sidewalks_a_trail_needs(
        ways, barred, nobike.sidewalk_rides | nobike.walk_links, links, set(nobike.reasons)
    )
    trail_closures.walk(nobike, walked)
    logger.info(
        "sidewalks closed by law: %d closed, %d more walked to reach the street from a trail",
        len(barred - walked),
        len(walked),
    )


def roadless_sidewalks(
    ways: Collection, ridden: Collection[int], links: Collection[int]
) -> set[int]:
    """The ridden sidewalks, links aside, that run beside no road (`sidewalks.roadless`)."""
    from routemaker.classes import TRAIL_CLASS_HIGHWAY

    asked, roads = [], []
    for way in ways:
        if way.osm_id in ridden:
            if way.osm_id not in links and way.tags.get("footway") == "sidewalk":
                asked.append((way.osm_id, way.coordinates))
        elif way.tags.get("highway") not in TRAIL_CLASS_HIGHWAY:
            roads.append((way.osm_id, way.coordinates))
    return beside_roads(sidewalks.roadless, asked, roads)


# The sidewalks the law bars bicycles from: left to the base map.
BARRED_SIDEWALK_REASONS = business_districts.WALKABLE | {cbd.NO_BICYCLE}

# The graphs that ride no sidewalk (the owner, 2026-11-14: "Novices might use them more and
# road bikes probably never. Ebikes are typically prohibited from sidewalks"): the e-bike
# graph and Road Bike's two. A short link where a bike way stops at a footway is walked on
# them, so the path it joins is no dead end; every other sidewalk stays closed.
NO_SIDEWALK_VARIANTS = frozenset(
    {variants.Variant.EBIKE, variants.Variant.PAVED, variants.Variant.PAVED_WEEKEND}
)


@dataclass(frozen=True)
class SidewalkSets:
    """Which sidewalks a rebuild rides, and at what price (`decide_sidewalks`)."""

    rides: frozenset[int] | set[int]
    links: frozenset[int] | set[int]
    sidepaths: frozenset[int] | set[int] = frozenset()
    last_resort: frozenset[int] | set[int] = frozenset()
    no_public_traffic: frozenset[int] | set[int] = frozenset()
    calm_road_bike: frozenset[int] | set[int] = frozenset()
    # The ridden sidewalks beside calm roads only (`calm_road_sidewalks`): priced as last
    # resorts, ridden only where nothing else connects.
    calm: frozenset[int] | set[int] = frozenset()
    roadless: frozenset[int] | set[int] = frozenset()
    # The ridden sidewalks and crosswalks a trail or link ends on, and those carrying it on to
    # the open network: walked on the graphs that ride no sidewalk (`sidewalk_derived`).
    walk_reach: frozenset[int] | set[int] = frozenset()


def decide_sidewalks(
    ways: Collection,
    stress_by_way: dict,
    rides: Collection[int],
    links: Collection[int],
    closed: Collection[int] = frozenset(),
) -> SidewalkSets:
    """The rebuild's whole sidewalk decision, in order, from the ridden footways
    (`sidewalks.rides`) and their links: the side paths a rater rates
    (`rated_sidepath_sidewalks`), the last resorts (`last_resort_sidewalks`), the sidewalks of
    streets closed to public driving, the calm roads' sidewalks priced as last resorts
    (`calm_road_sidewalks`) and the bicycle-open ones beside calm roads priced as sidewalks
    (`calm_road_bike_sidewalks`). `closed` holds the ways RouteMaker's rules close. Raises
    nothing and changes no rating: the caller raises the ridden ones
    (`raise_ridden_sidewalks`). One function, so the real-tile tests
    (tests/test_tile_build_sidewalk_routes.py) run the chain the rebuild runs."""
    ways = list(ways)
    rides = set(rides)
    links = set(links)
    closed = set(closed)
    roadless = roadless_sidewalks(ways, rides, links)
    sidepaths = rated_sidepath_sidewalks(ways, stress_by_way, rides, closed)
    last_resort = last_resort_sidewalks(ways, stress_by_way, rides, links, roadless) - sidepaths
    no_public = sidewalks.no_public_traffic_sidewalks(
        [(way.osm_id, way.tags, way.node_ids, way.coordinates) for way in ways]
    )
    calm = calm_road_sidewalks(
        ways, stress_by_way, rides, keep=links | set(roadless) | sidepaths, closed=closed
    )
    calm_bike = calm_road_bike_sidewalks(ways, stress_by_way, closed=closed, skip=no_public)
    # On a graph that rides no sidewalk, a trail ending mid-block on one is stranded unless the
    # way on to the street is walked, as a link is: the same reach as `calm_road_sidewalks`
    # keeps, over every ridden sidewalk and crosswalk. No distance cap: the walk is priced at
    # walking pace, so a long one costs what it should and is taken only where nothing better
    # goes ("avoid hard and fast rules", the owner, 2026-12-10).
    walk_reach = _calm_sidewalks_a_trail_needs(ways, rides - links, links, links, closed)
    return SidewalkSets(
        rides=rides,
        links=links,
        sidepaths=sidepaths,
        last_resort=last_resort | calm,
        no_public_traffic=no_public,
        calm_road_bike=calm_bike,
        calm=calm,
        roadless=set(roadless),
        walk_reach=walk_reach,
    )


def sidewalk_way_derived(
    variant: variants.Variant, way_id: int, sets: SidewalkSets
) -> dict[str, object]:
    """What one graph is told of a way by the sidewalk decision (`decide_sidewalks`), for
    lua/routemaker_remap.lua: `sidewalk_derived`, then a sidewalk of a street closed to
    public driving (priced as a path; never on Mass Ride's graph, a crowd on a sidewalk), then
    a bicycle-open sidewalk beside a calm road (priced as a ridden sidewalk)."""
    derived = sidewalk_derived(
        variant,
        way_id,
        sets.rides,
        sets.last_resort,
        sets.links,
        sets.sidepaths,
        sets.walk_reach,
        sets.roadless,
    )
    if way_id in sets.no_public_traffic and variant is not variants.Variant.NO_TRAIL:
        derived["no_public_traffic_sidewalk"] = True
    if way_id in sets.calm_road_bike:
        derived["calm_road_sidewalk"] = True
    return derived


def sidewalk_derived(
    variant: variants.Variant,
    way_id: int,
    ridden: Collection[int],
    last_resort: Collection[int],
    links: Collection[int],
    sidepaths: Collection[int] = frozenset(),
    walk_reach: Collection[int] = frozenset(),
    roadless: Collection[int] = frozenset(),
) -> dict[str, object]:
    """What a graph is told of a sidewalk ridden as a last resort (`routemaker.sidewalks`),
    which lua/routemaker_remap.lua prices: nothing on Mass Ride's graph (a crowd on a
    sidewalk), a walked link or connector beside no road (or the reach on from a trail's end,
    `walk_reach`) or nothing on the graphs of `NO_SIDEWALK_VARIANTS`; one a rater
    rates a side path (`sidepaths`) is marked `sidewalks.SIDEPATH`, priced as a path."""
    if way_id not in ridden or variant is variants.Variant.NO_TRAIL:
        return {}
    if variant in NO_SIDEWALK_VARIANTS:
        # A connector (a link, or a walk beside no road, such as between two cul-de-sacs) is
        # walked here too: the owner, 2026-12-11, "Road and ebikes can use connectors".
        return (
            {"link_walk": True}
            if way_id in links or way_id in walk_reach or way_id in roadless
            else {}
        )
    if way_id in sidepaths:
        return {"sidewalk": sidewalks.SIDEPATH}
    if way_id in links or way_id in roadless:
        return {"sidewalk": sidewalks.CONNECTOR}
    return {"sidewalk": sidewalks.LAST_RESORT if way_id in last_resort else True}


def rated_sidepath_sidewalks(
    ways: Collection,
    stress_by_way: dict,
    ridden: Collection[int],
    closed: Collection[int] = frozenset(),
) -> set[int]:
    """The ridden sidewalks an override row (a rater's) rates below LTS 3 (`sidewalks.TIER`):
    the side paths they are, priced as paths (`sidewalks.SIDEPATH`), never as a last resort.

    The rater brief ("Sidewalks where the law lets bikes ride them", 2026-11-26) rates a
    sidewalk from its own width, setback and driveways, and keeps "last resort" (level 4)
    where it is narrow, broken, crowded or signed against riding. Without a row the map's
    tag decides, as before. Only sidewalks (`footway=sidewalk`): a crosswalk, link or
    cut-through keeps its price, since the remap prices only a sidewalk as a path.

    Never one beside calm roads only (`_beside_calm_roads_only`; `closed` as there): the road
    beside it is the reasonable way, whatever the row says. The owner, 2026-12-10: "make sure
    not to put people onto sidewalks unless there isn't a reasonable alternative", and "don't
    bother showing or routing sidewalks on calm roads". A row from before the brief of
    2026-12-10 (#1595) rated an ordinary sidewalk about 2, below the calm street beside it,
    and the path price then beat the street; such a sidewalk takes the price of any other
    (`calm_road_sidewalks` prices it as a last resort), and is rated as one over the row
    (`raise_ridden_sidewalks`)."""
    sidewalk_ids = {
        way.osm_id for way in ways if way.osm_id in ridden and way.tags.get("footway") == "sidewalk"
    }
    found = set()
    for way_id in sidewalk_ids:
        current = stress_by_way.get(way_id)
        if current is None or getattr(current, "adjustment", None) is None:
            continue
        if current.tier is not None and int(current.tier) < sidewalks.TIER:
            found.add(way_id)
    if not found:
        return found
    ways = list(ways)
    asked = [(way.osm_id, way.coordinates) for way in ways if way.osm_id in found]
    return found - _beside_calm_roads_only(ways, stress_by_way, asked, closed)


def raise_ridden_sidewalks(
    stress_by_way: dict,
    ridden: Collection[int],
    last_resort: Collection[int] = frozenset(),
    over_rows: bool = False,
) -> None:
    """Rate a ridden sidewalk as the graph prices it (`sidewalks.TIER`, or
    `sidewalks.LAST_RESORT_TIER` for those in `last_resort`), never lower than a rating
    already says, and never over the owner's own (an override row) unless `over_rows`: the
    bicycle-open sidewalks beside calm roads, which the graph prices as sidewalks whatever a
    row says (`calm_road_bike_sidewalks`), so the meters that rank routes agree."""
    for way_id in ridden:
        current = stress_by_way.get(way_id)
        if current is None or (getattr(current, "adjustment", None) is not None and not over_rows):
            continue
        if way_id in last_resort:
            tier, rule = sidewalks.LAST_RESORT_TIER, sidewalks.LAST_RESORT_RULE
        else:
            tier, rule = sidewalks.TIER, sidewalks.RULE
        if int(current.tier) < tier:
            raised = replace(current, tier=Stress(tier), half=False, rule=rule)
            if over_rows:
                raised = replace(raised, adjustment=None)
            stress_by_way[way_id] = raised


def facility_derived(
    variant: variants.Variant,
    way_id: int,
    facility_by_way: dict[int, str],
    car_free_by_way: dict[int, frozenset[str]],
) -> dict[str, object]:
    """The facility values one variant's extract hands the transform for a way.

    - No-trail, Mass Ride's graph: the neutral marker and no class, since no
      facility makes a street cheaper for it (the owner, 2026-09-27: "Mass
      rides don't need to consider these. Even protected bike lanes aren't
      used.").
    - Weekend, and Road Bike's weekend twin (`variants.WEEKEND_GRAPHS`; the owner,
      2026-11-08, "New weekend graph"): a road closed to motor traffic for the whole
      weekend (`ridetime.closed_settings`) is on these graphs what a road closed for
      good is on every graph - an off-road path, at the lowest tier, so the stress
      penalty does not land on it either. Every other way as on the standard.
    - Standard, e-bike, off-road, mountain-bike and paved: the way's class.
    """
    if variant is variants.Variant.NO_TRAIL:
        return {"facility_neutral": True}
    if variant in variants.WEEKEND_GRAPHS and ridetime.WEEKEND in car_free_by_way.get(way_id, ()):
        return {"facility": facility.Facility.PATH.value, "stress_tier": 1}
    if way_id in facility_by_way:
        return {"facility": facility_by_way[way_id]}
    return {}


def build_handlers(
    context: RebuildContext,
    run: Callable[[Sequence[str]], str] | None = None,
    sample_grade: Callable[[], float] | None = None,
    sample_derived_tag: Callable[[], str | None] | None = None,
    state_at: Callable[[float, float], str | None] | None = None,
    sample_weekend_tag: Callable[[], str | None] | None = None,
    sample_paved_weekend_tag: Callable[[], str | None] | None = None,
    load_overrides: Callable[[], list[overrides.Override]] | None = None,
    disk_usage: Callable | None = None,
    fetch_elevation: Callable[[elevation.TileName, Path], Path] | None = None,
    sample_closures: Callable[[], dict] | None = None,
) -> dict[Stage, Callable[[], None]]:
    """The real handler set, one per stage, with the external dependencies
    injected so the wiring is testable without Valhalla.

    Every stage has a handler. The production call is `build_handlers(context)`
    with nothing injected, and that shape has to run: the first version
    returned eleven handlers for thirteen stages and required samplers that the
    production call never passed, so the weekly job raised on every fire. What
    is injectable here is exactly the set of things that touch a binary, a
    network or a disk - the command runner, the two tile readers, the state
    lookup, the override loader, the disk measurement and the 3DEP fetch - and
    each default is the production implementation.
    """
    # The closure gate's reads carry their own timeout on top of the deadline,
    # so a wedged read fails VALIDATE_TILES in minutes rather than at hour eight. Its
    # timeout is marked as not the budget's (`_run_command`), so the 459a progress
    # retry does not take it for an attempt that ran out of time.
    closure_run = run or functools.partial(
        _run_command, deadline=context.deadline, timeout=CLOSURE_GATE_READ_TIMEOUT_S
    )
    run = run or functools.partial(_run_command, deadline=context.deadline)
    state_at = state_at or _state_at
    load_overrides = load_overrides or overrides.load_approved
    disk_usage = disk_usage or tiles.shutil.disk_usage
    fetch_elevation = fetch_elevation or elevation.fetch_3dep
    sample_grade = sample_grade or (lambda: _least_grade_across_variants(context, run))
    sample_derived_tag = sample_derived_tag or (lambda: _standard_cycle_lane(context, run))
    sample_weekend_tag = sample_weekend_tag or (lambda: _weekend_cycle_lane(context, run))
    sample_paved_weekend_tag = sample_paved_weekend_tag or (
        lambda: _weekend_cycle_lane(context, run, variants.Variant.PAVED_WEEKEND)
    )
    sample_closures = sample_closures or (lambda: _closures_across_variants(context, closure_run))
    # The agency layers' matching on idle cores (`pipeline.forked`), the serial answer bit
    # for bit, the workers killed when this attempt's budget runs out.
    conflation.set_workers(_setting("REBUILD_CONFLATION_WORKERS"), deadline=context.deadline)

    def classification_value(name: str):
        """A classification-affecting setting as this attempt will use it: the
        context's own value where the context carries one (a test or a second
        deployment may point it elsewhere), else the setting."""
        if name == "COVERAGE_BBOX":
            return list(context.coverage_bbox)
        if name == "COVERAGE_AREAS":
            return [list(b) for b in context.other_areas]
        if name == "COVERAGE_JOINED":
            return [list(b) for b in context.joined_areas]
        if name == "COVERAGE_POLYGON":
            return None if context.coverage_polygon is None else str(context.coverage_polygon)
        if name == "SEGMENT_SCHEMA_STAGING":
            return context.staging_schema
        if name == "REBUILD_CENSUS_DIR":
            return None if context.census_dir is None else str(context.census_dir)
        if name == "REBUILD_CROSSINGS_FIXTURE":
            return (
                None if context.checked_in_crossings is None else str(context.checked_in_crossings)
            )
        return _setting(name)

    def bookkeeping_failed(what: str) -> None:
        """Checkpoints are best effort: an error while measuring or writing one is
        logged, and the attempt carries on with them off. Writing no checkpoint is
        always safe; failing a rebuild that would have promoted is not. (The guards,
        `checkpoint.CheckpointRefused`, are not bookkeeping and still raise.) The run
        row's summary says so, so a late failure that starts over is no surprise."""
        logger.exception(
            "checkpoint bookkeeping failed while %s; this attempt goes on and writes no "
            "further checkpoint",
            what,
        )
        context.checkpoints = False
        context.checkpoints_off = context.checkpoints_off or f"bookkeeping failed while {what}"

    def save_point_failed(name: str) -> None:
        """As `bookkeeping_failed`, but the later checkpoints are still tried: a full disk may
        stop a save point of gigabytes and not the classification's one page."""
        logger.exception("the %s save point was not written; the rebuild goes on", name)
        try:
            checkpoint.discard_save_point(context.work_dir, name)
        except OSError:
            logger.warning("could not delete the unfinished %s save point", name, exc_info=True)

    def measure_fingerprint(merged_pbf: Path) -> dict:
        """Every input the classification depends on, measured now."""
        return checkpoint.measure_classification_fingerprint(
            source_pbf=context.source_pbf,
            merged_pbf=merged_pbf,
            code_roots=context.code_roots,
            reference_dir=context.reference_dir,
            crossings_fixture=context.checked_in_crossings,
            coverage_polygon=context.coverage_polygon,
            classification_settings={
                name: classification_value(name)
                for name in checkpoint.SETTINGS_OF_KIND[checkpoint.CLASSIFICATION]
            },
            validation_settings={
                name: _setting(name) for name in checkpoint.SETTINGS_OF_KIND[checkpoint.VALIDATION]
            },
            override_rows=checkpoint.approved_override_rows(),
            jurisdictions=checkpoint.jurisdiction_digest(),
            smooth_volume=context.smooth_volume,
            hasher=context.hasher,
        )

    def resume_from_save_point() -> bool:
        """Adopt the furthest save point every part of which still holds (`context.resume`,
        then any earlier one still on disk). One that does not is deleted, manifest first;
        with none left the attempt starts fresh under a new build id: the old id's
        directories are pruned at the end of the run like any failed attempt's."""
        manifest, context.resume = context.resume, None
        problem = None
        while manifest is not None:
            name = checkpoint.save_point_of(manifest)
            problem = adopt(name, manifest)
            if problem is None:
                return True
            logger.warning("not resuming the %s checkpoint: %s", name, problem)
            refused = manifest
            checkpoint.discard_save_point(context.work_dir, name)
            _kept, manifest = checkpoint.find_resumable(
                context.work_dir, context.job_id, run_key=context.run_key
            )
        context.resume_note = f"fresh start: the checkpoint was not used ({problem})"
        context.resume_refused = True
        remove_abandoned_build(refused.get("build_id"))
        context.build_id = new_build_id(tiles_dir=context.tiles_dir)
        return False

    def own_file(name: str, file: str) -> Path:
        return checkpoint.save_point_file(context.work_dir, name, file)

    def adopt(name: str, manifest: Mapping) -> str | None:
        """Take up one save point, or say why not. The checks are
        `checkpoint.classification_problem`'s, cheapest first."""
        merged = context.source_pbf.parent / source.MERGED_NAME
        if not (context.source_pbf.is_file() and merged.is_file()):
            return "the source or merged extract is missing"
        if (stale := extract_refresh_reason(manifest)) is not None:
            return stale
        pbfs = {v: context.variant_pbf(v) for v in variants.Variant}
        needed = {
            checkpoint.CLASSIFIED: [],
            checkpoint.SEGMENTS: [own_file(name, STATE_FILE), *pbfs.values()],
        }.get(name, [own_file(name, CONTEXT_FILE), own_file(name, PLACES_FILE)])
        measured: dict = {}

        def measure() -> dict:
            measured.update(measure_fingerprint(merged))
            return measured

        def files() -> str | None:
            if name == checkpoint.CLASSIFIED:
                return None
            return checkpoint.files_problem(manifest, context.work_dir, needed, context.hasher)

        try:
            problem, validation_changed = checkpoint.classification_problem(
                manifest,
                job_id=context.job_id,
                run_key=context.run_key,
                tiles_dir=context.tiles_dir,
                measure_fingerprint=measure,
                variant_pbfs=pbfs if name == checkpoint.CLASSIFIED else {},
                hasher=context.hasher,
                files=files,
            )
            if problem is None and name == checkpoint.SEGMENTS:
                # Without its record, steps already done would be done again.
                if not checkpoint.has_step_table(context.staging_schema):
                    problem = "the staging schema has no record of the derive steps"
        except checkpoint.CheckpointRefused:
            raise
        except Exception as error:  # noqa: BLE001 - not usable means start fresh
            logger.exception("could not check the %s checkpoint", name)
            problem = f"it could not be checked ({type(error).__name__}: {error})"
        if problem is not None:
            return problem
        check_disk_for_resume(name, manifest, pbfs)
        if name in (checkpoint.OVERRIDES, checkpoint.FACILITIES):
            try:
                context_store.load(context, own_file(name, CONTEXT_FILE))
            except Exception as error:  # noqa: BLE001 - not usable means start fresh
                logger.exception("could not read the %s save point", name)
                return f"it could not be read ({type(error).__name__}: {error})"
            restore_staging(name)
        else:
            adopt_results(manifest)
        if name == checkpoint.SEGMENTS:
            state = json.loads(own_file(name, STATE_FILE).read_text(encoding="utf-8"))
            context.derive_inputs = {key: dict(pairs) for key, pairs in state.items()}
            context.memory_failures = []
        if name != checkpoint.CLASSIFIED:
            context.start_fingerprint = measured
        context.build_id = manifest["build_id"]
        context.resumed_build_id = manifest["build_id"]
        context.merged_pbf = merged
        context.resumed = True
        context.resumed_from = name
        context.revalidate_staging = validation_changed and name == checkpoint.CLASSIFIED
        # Left by an attempt that died between writing this one and deleting them.
        checkpoint.discard_save_points(context.work_dir, checkpoint.before(name))
        context.resume_note = (
            f"resumed job {context.job_id} build {context.build_id}: {name} from "
            f"{manifest.get('written_at')}"
            + (
                f" (written by job {manifest.get('job_id')} of run {context.run_key})"
                if manifest.get("job_id") != context.job_id
                else ""
            )
        )
        logger.info("%s", context.resume_note)
        return None

    def check_disk_for_resume(name: str, manifest: Mapping, pbfs: Mapping) -> None:
        """The gate, sized for what is left to do: the variant extracts are on disk already
        (and counted in what the volume uses), and so are the graphs this job finished, so a
        resume needs the room of the graphs still to build and scratch, and of the extracts
        where the save point is before them. Sizing it as a fresh run would refuse -
        terminally - the resume that needs one graph's room on exactly the volume that is
        tight."""
        to_build = [
            variant
            for variant in variants.Variant
            if not finished_graph(variant, manifest["build_id"])
        ]
        source_bytes = context.source_pbf.stat().st_size
        to_write = own_bytes = 0
        if name in (checkpoint.OVERRIDES, checkpoint.FACILITIES):
            to_write = sum(
                max(0, source_bytes - (path.stat().st_size if path.is_file() else 0))
                for path in pbfs.values()
            )
            own_bytes = tiles.directory_bytes(own_file(name, CONTEXT_FILE).parent)
        context.disk_gate = tiles.check_resume_disk_gate(
            context.tiles_dir,
            to_build,
            source_bytes,
            _setting("REBUILD_MIN_FREE_BYTES"),
            _setting("DISK_GATE_FRACTION"),
            disk_usage=disk_usage,
            still_to_write=to_write,
            freed_first=own_bytes,
        )

    def adopt_results(manifest: Mapping) -> None:
        """What the stages after VALIDATE_SEGMENTS read of memory, from the manifest
        (`results`)."""
        context.closure_probes = [
            tiles.ClosureProbe(
                int(entry["way_id"]), float(entry["lon"]), float(entry["lat"]), entry["reason"]
            )
            for entry in manifest.get("closure_probes", [])
        ]
        context.singletracks = {int(way_id) for way_id in manifest.get("singletracks", [])}
        context.drawn_singletracks = {int(w) for w in manifest.get("drawn_singletracks", [])}
        context.offroad_singletracks = {int(w) for w in manifest.get("offroad_singletracks", [])}
        context.override_summary = manifest.get("override_summary")
        context.spot_fixes = spot_fixes.from_json(manifest.get("spot_fixes", []))
        read_at = manifest.get("overrides_read_at")
        context.overrides_read_at = datetime.fromisoformat(read_at) if read_at else None

    def restore_staging(name: str) -> None:
        """The staging schema as it was at an in-memory save point: made again from nothing,
        whatever a later stage of the lost attempt had written, with the two tables written
        by then."""
        from .schema import reset_segment_schema

        writers.refuse_live_schema(context.staging_schema)
        reset_segment_schema(context.staging_schema)
        writers.read_offline_places(context.staging_schema, own_file(name, PLACES_FILE))
        writers.write_border_crossings(
            context.staging_schema,
            [node for nodes in context.border_nodes_by_way.values() for node in nodes],
        )

    def unmoved_fingerprint(name: str) -> dict | None:
        """The inputs measured now, or None (with a warning) where one changed since the
        start: what the rebuild made is then of neither state."""
        measured = measure_fingerprint(context.merged_pbf)
        moved = checkpoint.changed_inputs(context.start_fingerprint["inputs"], measured["inputs"])
        if moved:
            logger.warning(
                "no %s checkpoint: these inputs changed while the rebuild ran: %s",
                name,
                ", ".join(moved),
            )
            return None
        return measured

    def can_save() -> bool:
        """Whether a save point could ever be resumed: checkpoints on, the inputs measured at
        the start, and a job or a run to resume it (`checkpoint.same_run`)."""
        return (
            context.checkpoints
            and context.start_fingerprint is not None
            and context.merged_pbf is not None
            and (context.job_id is not None or checkpoint.is_run_key(context.run_key))
        )

    def write_manifest(name: str, fingerprint: Mapping, files: Mapping, staging, **more) -> None:
        """One checkpoint's manifest: last, atomically, with the save points it makes useless
        deleted after it."""
        checkpoint.atomic_write_json(
            checkpoint.save_point_path(context.work_dir, name),
            {
                "format": checkpoint.FORMAT,
                "save_point": name,
                "job_id": context.job_id,
                "run_key": context.run_key if checkpoint.is_run_key(context.run_key) else None,
                "build_id": context.build_id,
                "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "fingerprint": fingerprint,
                # Every file but the source and merged extracts, by its path from DATA_ROOT.
                "files": {
                    checkpoint.relative_name(context.work_dir, path): facts
                    for path, facts in files.items()
                },
                "staging": staging,
                # Every hash this attempt has read so far (both extracts, the code,
                # the reference data, the variant extracts), out of its budget.
                "hash_seconds": round(context.hasher.seconds, 1),
                **more,
            },
        )
        context.checkpoints_written += 1
        checkpoint.discard_save_points(context.work_dir, checkpoint.before(name))
        logger.info(
            "%s checkpoint written for job %s build %s", name, context.job_id, context.build_id
        )

    def census_file() -> dict:
        """The setting counts LOAD_REFERENCE_DATA made, where it did: no later stage reads the
        file, but the cloud box sends it home after the build."""
        path = context.work_dir / setting.FILE_NAME
        return {path: context.hasher.facts(path)} if path.is_file() else {}

    def results() -> dict:
        """What the stages after VALIDATE_SEGMENTS read of memory (`adopt_results`)."""
        report = context.override_report
        return {
            "closure_probes": [
                {"way_id": p.way_id, "lon": p.lon, "lat": p.lat, "reason": p.reason}
                for p in context.closure_probes or []
            ],
            "singletracks": sorted(context.singletracks),
            # The rated ones the mtb and off-road graphs keep open: a resume that
            # rebuilds those graphs must open the same trails the checks expect.
            "drawn_singletracks": sorted(context.drawn_singletracks),
            "offroad_singletracks": sorted(context.offroad_singletracks),
            "spot_fixes": spot_fixes.to_json(context.spot_fixes),
            "override_summary": report.summary() if report else context.override_summary,
            # When OVERRIDES read the override table, not when this was written: the
            # swap re-applies the road panel's edits made after it, and a resumed
            # attempt skips OVERRIDES, so without it the resume would replay none.
            "overrides_read_at": (
                context.overrides_read_at.isoformat() if context.overrides_read_at else None
            ),
        }

    def save_context(name: str) -> None:
        """Save the in-memory context as the save point `name`. Best effort."""
        if not can_save() or context.resumed_from == name:
            return
        try:
            fingerprint = unmoved_fingerprint(name)
            if fingerprint is None:
                return
            checkpoint.discard_save_point(context.work_dir, name)
            reserve = (len(variants.Variant) + 1) * context.source_pbf.stat().st_size

            def room() -> None:
                # It is deleted before the graphs are built, so it takes none of their room;
                # the variant extracts are written while it is there.
                if disk_usage(str(context.tiles_dir)).free < reserve:
                    raise OSError("the disk has no room for it beside the variant extracts")

            saved, places = own_file(name, CONTEXT_FILE), own_file(name, PLACES_FILE)
            files = {saved: context_store.save(context, saved, room)}
            writers.save_offline_places(context.staging_schema, places)
            for path in (places, places.parent):
                checkpoint.fsync_path(path)
            files[places] = context.hasher.facts(places)
            write_manifest(name, fingerprint, {**files, **census_file()}, None)
        except Exception:  # noqa: BLE001 - checkpoints are best effort
            save_point_failed(name)

    def staging_facts(token: str) -> dict | None:
        """The staging schema as a manifest records it, stamped with `token` (which makes its
        rows durable: `checkpoint.stamp_staging`), or None where there is none."""
        state = checkpoint.staging_state(context.staging_schema)
        if state is None or state["segment_rows"] is None:
            return None
        checkpoint.stamp_staging(context.staging_schema, token)
        return {
            "schema": context.staging_schema,
            "segment_rows": state["segment_rows"],
            "border_crossing_rows": state["border_crossing_rows"],
            "token": token,
        }

    def variant_files() -> dict | None:
        """Each variant extract and its facts, or None (with a warning) where one is missing."""
        pbfs = {variant: context.variant_pbf(variant) for variant in variants.Variant}
        absent = [str(path) for path in pbfs.values() if not path.is_file()]
        if absent:
            logger.warning("no checkpoint of the segments: %s not written", ", ".join(absent))
            return None
        return {path: context.hasher.facts(path) for path in pbfs.values()}

    def save_segments() -> None:
        """Save the segments as written: everything the steps after this need of memory is
        worked out here (`derive_inputs`, the checks, the closure probes), so a resume needs
        the staging schema alone. Best effort."""
        name = checkpoint.SEGMENTS
        if not can_save():
            return
        try:
            failures = _Failures()
            memory_checks(failures)
            context.memory_failures = failures.messages
            if failures.messages:
                # VALIDATE_SEGMENTS raises them, with whatever else it finds.
                logger.warning("no %s checkpoint: %d checks failed", name, len(failures.messages))
                return
            context.closure_probes = closure_probes(context)
            fingerprint = unmoved_fingerprint(name)
            files = variant_files() if fingerprint is not None else None
            if files is None:
                return
            checkpoint.discard_save_point(context.work_dir, name)
            state = own_file(name, STATE_FILE)
            checkpoint.atomic_write_json(
                state,
                {key: sorted(pairs.items()) for key, pairs in context.derive_inputs.items()},
            )
            checkpoint.create_step_table(context.staging_schema)
            staging = staging_facts(checkpoint.new_token())
            files = {**files, state: context.hasher.facts(state), **census_file()}
            write_manifest(name, fingerprint, files, staging, **results())
        except Exception:  # noqa: BLE001 - checkpoints are best effort
            save_point_failed(name)

    def extract_refresh_reason(manifest: Mapping) -> str | None:
        """For a checkpoint another job of the run wrote (a refire): why the fresh path
        would refresh the extract on disk, which is then a reason not to resume. A new
        job gets the extract age rule (`SOURCE_EXTRACT_MAX_AGE`) as a fresh one would,
        so a refire days after the failure does not build from last week's map. A retry
        of the same job keeps the extract it started with, as before."""
        if manifest.get("job_id") == context.job_id:
            return None
        extracts_dir = context.source_pbf.parent
        try:
            reason = source.refresh_reason(
                extracts_dir / source.MERGED_NAME,
                extracts_dir / source.CLIPPED_NAME,
                max_age=_setting("SOURCE_EXTRACT_MAX_AGE"),
                force=_setting("SOURCE_EXTRACT_FORCE_REFRESH"),
                urls=_setting("SOURCE_EXTRACT_URLS"),
                region=clip_region(context, extracts_dir),
            )
        except Exception as error:  # noqa: BLE001 - not checkable means start fresh
            logger.exception("could not check the extract's age for a refire")
            return f"the extract's age could not be checked ({type(error).__name__}: {error})"
        if reason is None:
            return None
        return f"a new job would refresh the extract ({reason})"

    def finished_graph(variant: variants.Variant, build_id: str) -> bool:
        """Whether this job left a manifest for the variant's graph in `build_id` (read
        only, not re-hashed: that is BUILD_TILES's check). For sizing the gate."""
        found = checkpoint.read_json(
            checkpoint.graph_manifest_path(tiles.build_dir(context.tiles_dir, variant, build_id))
        )
        return (
            found is not None
            and checkpoint.same_run(found, context.job_id, context.run_key)
            and found.get("build_id") == build_id
        )

    def remove_abandoned_build(build_id) -> None:
        """A refused checkpoint's graphs are of no further use: delete them before
        the fresh disk gate counts them. Only an unpromoted build id is touched, and
        through the same guarded delete as a partial graph."""
        if (
            not isinstance(build_id, str)
            or not checkpoint.BUILD_ID.match(build_id)
            or build_id in checkpoint.promoted_build_ids(context.tiles_dir)
        ):
            return
        for variant in variants.Variant:
            try:
                checkpoint.remove_partial_graph(
                    context.tiles_dir, variant, build_id, this_build=build_id
                )
            except checkpoint.CheckpointRefused:
                raise
            except OSError:
                logger.warning(
                    "could not delete the abandoned %s graph of build %s",
                    variant.value,
                    build_id,
                    exc_info=True,
                )

    def fetch_extract() -> None:
        if context.resume is not None and resume_from_save_point():
            return
        # The fresh path. The checkpoints are deleted first, before the extract can
        # be refreshed or the staging schema dropped: from here on they describe a
        # world that is about to change, and a manifest that outlived its schema
        # is the one thing the design must not leave.
        checkpoint.discard_save_points(context.work_dir)
        fetch_fresh_extract()
        if context.checkpoints:
            try:
                context.start_fingerprint = measure_fingerprint(context.merged_pbf)
            except Exception:  # noqa: BLE001 - checkpoints are best effort
                bookkeeping_failed("measuring the inputs at the start")
        reset_and_read()

    @stage_timing.step
    def fetch_fresh_extract() -> None:
        """Produce this week's extract, or reuse the one on disk.

        Produce: this stage used to check that `<DATA_ROOT>/extracts/source.osm.pbf`
        existed and fail when it did not, so the first rebuild on a fresh
        deployment stopped here and nothing anywhere made the file. Now the
        three Geofabrik state extracts are downloaded, merged and clipped
        (`pipeline.source`, PLAN:13) when what is on disk is missing or older
        than `SOURCE_EXTRACT_MAX_AGE`.

        Reuse: the freshness rule is what keeps a second run in the same week
        from pulling 1-2 GB again, and it is why a rebuild retried after a
        validation failure starts at the tile build's speed rather than the
        network's.
        """
        extracts_dir = context.source_pbf.parent
        # Asked here only to size the gate below, since what the gate has to
        # cover depends on whether an extract is about to be downloaded.
        # `ensure_extract` asks again and is what decides.
        refresh = source.refresh_reason(
            extracts_dir / source.MERGED_NAME,
            extracts_dir / source.CLIPPED_NAME,
            max_age=_setting("SOURCE_EXTRACT_MAX_AGE"),
            force=_setting("SOURCE_EXTRACT_FORCE_REFRESH"),
            urls=_setting("SOURCE_EXTRACT_URLS"),
            region=clip_region(context, extracts_dir),
        )

        # The disk gate, before anything is written *and before the download*.
        # The extract is the largest single thing this rebuild puts on the data
        # volume - three state files, the merge, then the clip, all under
        # <DATA_ROOT>/extracts, which is the volume the gate measures - so a gate
        # placed after the download would be a gate on a volume the rebuild had
        # already filled. With no extract on disk there is nothing to measure,
        # so it is sized from `source.estimated_bytes`; check_disk_gate already
        # reserves the source size once per variant extract (four) and once more
        # for scratch, which covers the production's files as well.
        context.disk_gate = tiles.check_disk_gate(
            context.tiles_dir,
            source.estimated_bytes(_setting("SOURCE_EXTRACT_URLS"))
            if refresh
            else context.source_pbf.stat().st_size,
            _setting("REBUILD_MIN_FREE_BYTES"),
            _setting("DISK_GATE_FRACTION"),
            disk_usage=disk_usage,
        )

        # Timed here, not in source.py: settings import that module before Django is
        # configured, so it imports nothing of ours (tests/test_source_is_stdlib_only.py).
        produced = stage_timing.step(source.ensure_extract)(
            extracts_dir,
            clip_region(context, extracts_dir),
            run,
            urls=_setting("SOURCE_EXTRACT_URLS"),
            max_age=_setting("SOURCE_EXTRACT_MAX_AGE"),
            force=_setting("SOURCE_EXTRACT_FORCE_REFRESH"),
        )
        # `valhalla_build_admins` reads this one, so its absence is a missing
        # input rather than a detail: PLAN:13 builds admin data from the merged
        # extract before clipping.
        if not produced.merged.is_file():
            raise ReferenceDataMissing(f"merged extract missing: {produced.merged}")
        context.merged_pbf = produced.merged
        if not context.source_pbf.exists():
            raise ReferenceDataMissing(
                f"source extract missing: {context.source_pbf}; the extract stage produced "
                f"{produced.clipped}, so this deployment is configured to read a file "
                "nothing writes"
            )

    @stage_timing.step
    def reset_and_read() -> None:
        # The staging schema is rebuilt from scratch every week, and it is reset
        # here rather than by the segment writer because the crossings are
        # written into it several stages before the segments are.
        from .schema import reset_segment_schema

        writers.refuse_live_schema(context.staging_schema)
        reset_segment_schema(context.staging_schema)

        # The ways' nodes tagged `button_operated=yes` are read in the same pass (the beg
        # buttons, `pipeline.signals.button_ways`; the owner, 2026-11-08).
        context.button_nodes = set()
        closed_gates: set[int] = set()
        # The named places a phone searches with no signal (`pipeline.offline_places`; Go with no
        # signal, Stephen, 2026-12-03), read in the same node pass and written to the staging schema
        # now, so nothing holds them through the later stages.
        places: list = []
        # One pass for the ways and the readers below (`pipeline.source_read`; build-speed
        # fix 10, 2026-12-10), each the same answer as its own pass; REBUILD_SHARED_READ=0
        # reads them one by one again.
        read = source_read.read_source(
            context.source_pbf,
            button_nodes=context.button_nodes,
            closed_gates=closed_gates,
            places=places,
            shared=_setting("REBUILD_SHARED_READ"),
        )
        context.ways = read.ways
        written = writers.write_offline_places(
            context.staging_schema, offline_places.deduplicated(places)
        )
        del places
        logger.info("named places for searching with no signal: %d", written)
        # The streets behind a closed gate (`routemaker.gated`; the owner, 2026-11-25, of
        # gated communities: "only open to people who are residents or guests"), closed
        # with the area rules below (2026-11-26: "like with restricted areas in dc").
        behind = gated.behind_gates(
            ((way.osm_id, way.tags, way.node_ids) for way in context.ways), closed_gates
        )
        context.behind_gate_ways = frozenset(behind)
        # And the community's own paths (the owner, 2026-11-26: "several bike trails on
        # places that are in private complexes, such as near bonita bay boulevard").
        context.private_path_ways = frozenset(
            gated.private_paths(
                ((way.osm_id, way.tags, way.node_ids) for way in context.ways), behind
            )
        )
        logger.info(
            "paths inside a private community: %d ways, %.0f mi",
            len(context.private_path_ways),
            sum(
                facility._length_m(w.coordinates)
                for w in context.ways
                if w.osm_id in context.private_path_ways
            )
            / 1609.344,
        )
        logger.info(
            "streets behind a closed gate: %d ways, %.0f mi (%d closed gates)",
            len(behind),
            sum(facility._length_m(w.coordinates) for w in context.ways if w.osm_id in behind)
            / 1609.344,
            len(closed_gates),
        )
        # The beach paths along the tide line, in the map areas whose beaches are ridden
        # (`pipeline.beaches`; the owner, 2026-11-23), joined to the beach accesses.
        area_boxes = {**coverage.area_boxes(), **coverage.joined()}
        beach_boxes = [b for name in beaches.BEACH_AREAS for b in area_boxes.get(name, ())]
        if beach_boxes:
            found = beaches.read(context.source_pbf, beach_boxes, context.ways)
            logger.info("beach paths: %s", beaches.summary(found))
            joined = beaches.apply_joins({w.osm_id: w for w in context.ways}, found.joins)
            context.ways.extend(found.paths)
            context.beach_path_ids = {way.osm_id for way in found.paths}
            context.beach_node_list_ways = context.beach_path_ids | joined
        # The OSM route relations the ways are in, for the zoomed-out long trails
        # (OWNER-DECISIONS 375).
        routes = read.trail_routes
        context.trail_routes = routes.levels
        context.mountain_bike_ways = routes.mountain_bike
        context.national_route_ways = routes.national
        context.route_names = routes.names
        context.route_blazes = routes.blazes
        # The scenic routes (v0.8.0), for the Scenic layer and the road panel alone.
        context.scenic_routes = read.scenic_routes
        # The street-running rails (v0.10.0), for the hazard symbols and the road panel alone.
        context.street_rails = read.street_rails
        # The stations' ways in (the owner, 2026-10-20), for the walk-your-bike links into them.
        context.station_ways_in = read.station_ways_in
        # And their platforms (the owner, 2026-10-27), for the walkways at them.
        context.platform_nodes = read.platform_nodes
        context.ferry_docks = read.ferry_docks
        # The hiking and bicycle route relations, for the golf rule (`classify_facilities`).
        context.way_routes = read.way_routes
        del read
        # Indexed once. The first version scanned the whole way list inside a
        # loop over every border node inside a loop over every variant.
        context.ways_by_id = {way.osm_id: way for way in context.ways}

    def census_setting_now() -> dict[int, list] | None:
        """People, homes and jobs around each road this rebuild read, from the Census files
        in `context.census_dir` (`pipeline.census_setting`): every area it builds, from its
        own fresh extract. None, with a warning on any failure, reads the installed file."""
        out = context.work_dir / setting.FILE_NAME
        failed = context.work_dir / "reports" / census_setting.FAILED_NAME
        # Never last run's: the box sends home what is here after the build.
        out.unlink(missing_ok=True)
        failed.unlink(missing_ok=True)
        if context.census_dir is None:
            return None
        # The areas are for the per-area report alone: an error there is a warning and the
        # counts are made without it, never thrown away.
        try:
            areas = census_setting.area_shapes(
                context.coverage_bbox, context.joined_by_name, context.areas_by_name
            )
        except Exception:  # noqa: BLE001 - a diagnostic, never a reason to lose the counts
            logger.warning("census setting: no per-area report, its shapes failed", exc_info=True)
            areas = ()
        required = states.required_states()
        try:
            counted = census_setting.make(
                context.ways, Path(context.census_dir), required, out, areas
            )
            _, missing = census_setting.state_files(Path(context.census_dir), required)
            reason = (
                f"{', '.join(missing)} missing from {context.census_dir}"
                if missing
                else "the rebuild read no roads"
            )
        except Exception as error:  # noqa: BLE001 - a label for riders, never a reason to fail
            logger.exception(
                "census setting: not made; the Setting line says urban or rural alone where "
                "the installed setting.json has no count"
            )
            out.unlink(missing_ok=True)
            counted, reason = None, f"{type(error).__name__}: {error}"
        if counted is None:
            # Asked for and not made: the build goes on (the owner's choice; Setting is a
            # label, never a stress input), and the box turns this file into a FAIL line.
            failed.parent.mkdir(parents=True, exist_ok=True)
            failed.write_text(f"census setting not made: {reason}\n")
        return counted

    def load_reference_data() -> None:
        counted = census_setting_now()
        # Given the ways, because the crossings fixture resolves by name against
        # the extract. FETCH_EXTRACT runs first for exactly this reason.
        context.reference = ReferenceData.load(
            context.reference_dir,
            context.ways,
            checked_in_crossings=context.checked_in_crossings,
            require_agency_lts=context.require_agency_lts,
            min_volume_rows=context.min_volume_rows,
            require_ncr_roads=context.require_ncr_roads,
            setting_by_way=counted,
        )
        problems = sentinel_street_problems(context.reference)
        if problems:
            raise ValidationFailed("; ".join(problems))

    def ensure_elevation() -> None:
        # Cached across rebuilds and re-validated on each: a truncated tile
        # reads as flat terrain rather than as an error, and the build stage
        # reads whatever is in this directory without complaint.
        context.elevation_tiles = [
            tile
            for box in context.coverage_areas
            for tile in elevation.ensure_tiles(context.elevation_dir, box, fetch_elevation, run)
        ]

    @stage_timing.step
    def conflate_road_blocks(entries: list) -> None:
        """Match the agency street blocks to the ways that lie along them."""
        reference = context.require_reference()
        if not reference.road_blocks:
            return
        # The owner's corrections to a block's record (OWNER-DECISIONS 197), by
        # the layer's own key; one that names no installed block withholds
        # nothing, and the agency's value is read against the owner's decision.
        withheld = agency_roads.resolve_withheld(
            agency_roads.withheld_blocks(),
            ((block.feature_id, block.facts) for block in reference.road_blocks),
        )
        for unmatched in withheld.unmatched:
            logger.warning(
                "owner's block correction not applied (fixtures/overrides agency_blocks): %s; "
                "reinstall the street blocks (scripts/install_reference_data.py "
                "--roadway-block) or correct the override file",
                unmatched,
            )
        by_way, result = conflation.road_facts_by_way(
            context.ways,
            entries,
            reference.road_blocks,
            withheld=withheld.by_block,
            directions=withheld.directions,
        )
        tags_of = {way.osm_id: way.tags for way in context.ways if way.osm_id in by_way}
        counted = set(context.aadt_by_way)
        # A side lane's block count is the main road's (`agency_roads.block_context`,
        # read as `conflation.overlay_road_facts` reads it).
        lines = {way.osm_id: way.coordinates for way in context.ways if way.osm_id in by_way}
        side_lanes = agency_roads.block_context(by_way, tags_of, (), lines).side_lane
        for way_id, facts in by_way.items():
            match = conflation.block_count(
                way_id, tags_of[way_id], facts, result, counted, side_lanes
            )
            if match is not None:
                context.aadt_by_way[way_id] = match
        context.road_facts_by_way = by_way
        per_agency = Counter(facts.agency for facts in by_way.values())
        logger.info(
            "agency street blocks: %d of %d blocks matched ways (%s), %d ways matched",
            len(reference.road_blocks) - len(result.unmatched_features),
            len(reference.road_blocks),
            ", ".join(f"{agency} {count}" for agency, count in sorted(per_agency.items())),
            len(by_way),
        )

    @stage_timing.step
    def conflate_pavement(entries) -> None:
        """DDOT's Pavement Condition Index onto the District's streets (DC-PCI).

        The blocks are matched as street blocks are (`conflation.conflate_blocks`:
        a block is shared by both carriageways, a service way needs an agreeing
        name, a differently named block is vetoed), and `routemaker.pavement.resolve`
        decides each way's reading: the PCI band, or OSM's where an approved
        correction or a newer OSM smoothness edit says so, and never on an alley or
        a trail. The per-way result is written to the reports folder."""
        reference = context.require_reference()
        context.pci_by_way = {}
        if not reference.pavement_blocks:
            return
        blocks = reference.pavement_blocks
        features = [
            conflation.RoadFeature(
                feature_id=block.feature_id,
                coordinates=block.coordinates,
                facts=agency_roads.RoadFacts(agency=pavement.AGENCY, name=block.name),
            )
            for block in blocks
        ]
        result = conflation.conflate_blocks(
            entries,
            features,
            {way.osm_id: way.name for way in context.ways},
            name_required={
                way.osm_id
                for way in context.ways
                if way.tags.get("highway") in agency_roads.NAME_REQUIRED_HIGHWAYS
            },
            name_free={
                way.osm_id
                for way in context.ways
                if way.tags.get("highway") in agency_roads.NAME_FREE_HIGHWAYS
            },
        )
        by_id = {block.feature_id: block for block in blocks}
        corrections = pavement.load_overrides()
        for way_id, shares in result.matched.items():
            way = context.ways_by_id[way_id]
            found = pavement.resolve(
                way_id,
                way.tags,
                [(by_id[share.feature_id], share.share) for share in shares],
                edited=way.edited,
                override=corrections.get(way_id),
            )
            if found is not None:
                context.pci_by_way[way_id] = found
        unused = sorted(set(corrections) - set(context.pci_by_way))
        if unused:
            logger.warning(
                "pavement corrections not applied (fixtures/pavement/overrides.json): the "
                "layer reached none of ways %s",
                unused,
            )
        why = Counter(item.why for item in context.pci_by_way.values())
        applied = Counter(item.applied for item in context.pci_by_way.values() if item.applied)
        logger.info(
            "DC pavement (PCI): %d of %d blocks matched ways, %d ways reached; applied %s; "
            "kept OSM's reading: %s",
            len(blocks) - len(result.unmatched_features),
            len(blocks),
            len(context.pci_by_way),
            ", ".join(f"{name} {applied[name]}" for name in pavement.BANDS),
            ", ".join(f"{name} {count}" for name, count in sorted(why.items()) if name != "pci"),
        )
        write_reports(
            context.work_dir,
            {PAVEMENT_REPORT_NAME: pavement.report_csv(context.pci_by_way.values())},
            "DC pavement",
        )

    def conflate_volume() -> None:
        reference = context.require_reference()
        # The third element is the trail-class flag, and it is what keeps a
        # motor-vehicle AADT off a shared-use path: the Mount Vernon Trail runs
        # 15 m from the GW Parkway, well inside `MAX_SEPARATION_M`, so a trail
        # left in the candidate set can out-rank the roadway on bearing and
        # overlap and then deny the count to both real roadway blocks by
        # exclusivity. `conflate` defaults it to False for the two-element
        # form, so until this call passed it the exclusion did not apply.
        entries = [
            (way.osm_id, way.coordinates, variants.is_trail_class(way.tags)) for way in context.ways
        ]
        # A service road or a track takes no count line: the lines carry no street name
        # for it to agree with, and the block matcher's rule is that such a way takes an
        # agency's line only where the names agree (hunt D3, 2026-11-08).
        nameless = {
            way.osm_id
            for way in context.ways
            if way.tags.get("highway") in agency_roads.NAME_REQUIRED_HIGHWAYS
        }
        # A freeway's count line goes to the freeway only (`conflation.conflate`'s `freeway`).
        freeway = {way.osm_id for way in context.ways if way.tags.get("highway") == "motorway"}
        result = conflation.conflate(
            entries,
            reference.volume_features,
            name_required=nameless,
            freeway=freeway,
            layers={way.osm_id: conflation.way_layer(way.tags) for way in context.ways},
            # A count line that names another street is not this way's (`conflate`'s `names`).
            names={way.osm_id: (way.name, way.tags.get("ref")) for way in context.ways},
            # A ramp's own count goes to a slip road first (`conflate`'s `links`).
            links={way.osm_id for way in context.ways if conflation.slip_road(way.tags)},
            main_roads={
                way.osm_id
                for way in context.ways
                if way.tags.get("highway") in conflation.IMPLAUSIBLE_CLASSES
            },
        )
        # A trunk or primary road counted at under 200 a day is read as uncounted
        # (`conflation.drop_implausible`), here before any carriageway shares the count.
        result, implausible = conflation.drop_implausible(
            result, {way.osm_id: way.tags.get("highway") for way in context.ways}
        )
        if implausible:
            logger.info(
                "%d counts under %d a day on trunk or primary ways not read",
                len(implausible),
                conflation.IMPLAUSIBLE_AADT,
            )
        # A minor street that only hangs off the bigger road the count line runs along did not
        # carry that count (`conflation.drop_side_pockets`).
        result, pockets = conflation.drop_side_pockets(
            result, context.ways, reference.volume_features
        )
        if pockets:
            logger.info("%d counts of a bigger road not read on its side pockets", len(pockets))
        context.aadt_by_way = dict(result.matched)
        # A count reaches both sides of a road drawn as two (FOLLOWUP-MDOT-AADT,
        # OWNER-DECISIONS 429; `share_with_carriageways`): MD 185 north of Chevy
        # Chase Circle was the first case. Every agency's, not only MDOT SHA's:
        # with VDOT's and DDOT's on one side only, the two halves of one road
        # could rate a level apart (the owner, 2026-10-31, the same rules in
        # every state).
        agencies = {f.agency for f in reference.volume_features}
        if agencies:
            shared = conflation.share_with_carriageways(
                result,
                divided.count_sides(context.ways),
                {way.osm_id: way.name for way in context.ways},
                agencies,
            )
            context.aadt_by_way.update(shared)
            logger.info(
                "counts shared with %d opposite carriageways (%s)",
                len(shared),
                ", ".join(sorted({m.agency for m in shared.values()})) or "none",
            )
        context.count_streets = count_checks.shared_lines(
            context.aadt_by_way, context.ways, conflation._length_m
        )
        # The agency street blocks next: their count (DC's Roadway Block AADT,
        # 2020) fills where no count layer reached the way and never replaces
        # one - DDOT's own 2024 counts are the newer survey.
        conflate_road_blocks(entries)
        # DDOT's pavement survey on the same entries (DC-PCI): a report and a
        # graph tag, nothing the classifier reads.
        conflate_pavement(entries)
        # DDOT's bus lanes: facts for the road panel and the raters, nothing more.
        context.bus_lane_by_way = bus_lanes.match(
            context.ways, context.require_reference().bus_lane_features
        )
        # Recorded rather than discarded: two agencies disagreeing about one
        # road, and a count that matched nothing, are both things a reviewer
        # needs to see.
        logger.info(
            "volume conflation: %d matched, %d rejected, %d unmatched",
            len(result.matched),
            len(result.rejected),
            len(result.unmatched_features),
        )

    @stage_timing.step
    def apply_agency_ratings(laned: set[int]) -> dict:
        """Agencies' own ratings over the classifier's tier, county over state
        (`routemaker.agency_lts`; the owner, 2026-10-13), then the owner's rural
        floor again, which ranks above them. A curated lane's owner tier stands.
        Returns each rated way's ratings, for the discrepancy report."""
        reference = context.require_reference()
        # A test's stand-in reference may predate the field.
        if not getattr(reference, "agency_lts_features", ()):
            return {}
        entries = [
            (way.osm_id, way.coordinates, variants.is_trail_class(way.tags)) for way in context.ways
        ]
        rated = agency_ratings.ratings_by_way(
            context.ways, entries, reference.agency_lts_features, reference.agency_lts_ratings
        )
        tags_of = {way.osm_id: way.tags for way in context.ways}
        # Access, not stress: closed later whatever level the map takes, a curated lane's
        # included (`classify_facilities`).
        context.agency_prohibited = agency_ratings.prohibited_ways(rated)
        changed = 0
        for way_id, ratings in rated.items():
            current = context.stress_by_way.get(way_id)
            if current is None or way_id in laned:
                continue
            # The tags the formula read (the District's street layer's lane included), so
            # the set-aside and the formula agree about what the road has.
            tags = context.class_tags_by_way.get(way_id, tags_of[way_id])
            result = agency_rated(current, ratings, tags, urban=way_id in reference.urban_way_ids)
            changed += result.tier != current.tier or result.half != current.half
            context.stress_by_way[way_id] = result
        logger.info("agency stress ratings: %d ways rated, %d changed tier", len(rated), changed)
        return rated

    def classify_stress() -> None:
        reference = context.require_reference()
        # Whose statutory speed default an unposted way takes (the District's
        # 20 mph, OWNER-DECISIONS 108): state polygons from this rebuild's own
        # merged extract (OWNER-DECISIONS 137), not the admin's jurisdiction
        # table, and a refusal when a required state is missing.
        try:
            polygons = states.state_polygons(context.merged_pbf or context.source_pbf)
            state_of = states.way_states(context.ways, polygons)
        except states.StatesMissing as missing:
            # Terminal, like a refused override: a fifth attempt reads the
            # same extract and finds the same boundaries.
            raise ValidationFailed(str(missing)) from missing
        context.state_by_way = state_of
        # A city whose law sets its own speed default is read at it, not the state's
        # (`state_law.PLACE_LAW`); everything else keeps the state.
        place_of = states.way_places(context.ways, state_of)
        # Every state of the areas being built is required (`states.required_states`), so
        # one whose boundary did not close has refused above. A placed state with no law
        # entry reads the generic tables; said out loud (`routemaker.state_law`).
        for state in states.lawless_states(state_of):
            logger.warning(
                "ways placed in %s, which has no entry in routemaker.state_law: they read "
                "the generic speed tables, not the state's own law",
                state,
            )
        # A state none of whose ways is in town was left out when the urban areas were
        # installed (its area's box was not configured then), and every town in it
        # would read as rural.
        unlisted = states.states_without_urban(state_of, reference.urban_way_ids)
        if unlisted:
            raise ValidationFailed(
                f"no way in {', '.join(unlisted)} is in an installed urban area, so its "
                "towns would read as rural: reinstall them with RM_COVERAGE_AREAS naming "
                "its area "
                '(docs/OPERATIONS.md, "Install the urban areas once, and again whenever the '
                'coverage grows")'
            )
        # A count file cut to an older, smaller map loads without complaint and leaves the
        # ground added since uncounted (VDOT's did): said out loud, not refused,
        # because an agency may publish no counts there.
        for state, squares in states.uncounted_squares(
            context.ways, state_of, context.aadt_by_way
        ).items():
            logger.warning(
                "no traffic count on any main road in %d map square(s) of %s, from %s: does its "
                'count file cover the whole map? (docs/OPERATIONS.md, "Traffic counts must '
                'cover the whole map")',
                len(squares),
                state,
                ", ".join(f"{lat:g},{lon:g}" for lat, lon in squares[:10]),
            )
        # Each count the volume gates read is its street's median where the street
        # disagrees (OWNER-DECISIONS 285, 296), after the states are known
        # because a street is smoothed within its own jurisdiction.
        smoothed_rule: set[int] = set()
        # Equal values each way's result holds, stored once (`shared_values`).
        shared = shared_values()

        def shared_parts(result):
            """`result` holding the table's objects for its rule and assumed inputs."""
            rule, assumed = shared(result.rule), shared(result.assumed)
            if rule is result.rule and assumed is result.assumed:
                return result
            return replace(result, rule=rule, assumed=assumed)

        if context.smooth_volume:
            context.aadt_raw_by_way = dict(context.aadt_by_way)
            context.aadt_by_way, context.smoothing_report = aadt_smoothing.smooth(
                context.ways, context.aadt_by_way, state_of.get
            )
            logger.info("%s", context.smoothing_report.summary())
            smoothed_rule = {
                item.way_id
                for item in context.smoothing_report.replaced
                if aadt_smoothing.crosses_volume_gate(item.raw, item.smoothed)
            }
        # One-way ways that are a carriageway of a divided road, which item
        # 109's one-way relief does not apply to.
        started = time.monotonic()
        divided_ways = divided.carriageways(context.ways)
        logger.info(
            "divided roads: %d carriageways in %.1f s",
            len(divided_ways),
            time.monotonic() - started,
        )
        # Roads whose bike facility is mapped as its own way and lies beside
        # them: bike infrastructure to the arterial floor (OWNER-DECISIONS 141).
        _trails, separate_roads = facility.separate_pairs(
            (way.osm_id, way.tags, way.coordinates) for way in context.ways
        )
        # The roads tagged `bicycle=use_sidepath`: Avoid where a side path is mapped
        # beside them, their own rating otherwise, listed for review (review RL-1).
        context.use_sidepath_paths, no_side_path = facility.use_sidepath_paths(
            [(way.osm_id, way.tags, way.coordinates) for way in context.ways]
        )
        logger.info(
            "bicycle=use_sidepath roads: %d with a side path beside them (Avoid), %d with none "
            "found (rated on their own merits, listed in %s)",
            len(context.use_sidepath_paths),
            len(no_side_path),
            USE_SIDEPATH_REPORT_NAME,
        )
        # The curated speed limits the map is missing (OWNER-DECISIONS 131),
        # read here because the tier is what they are for; a posted speed wins.
        speeds = speed_corrections.load()
        used: set[int] = set()
        # And the curated bike lanes (OWNER-DECISIONS 433, Veirs Mill Road): a painted
        # lane the map is missing, for the classifier and the facility class only.
        lanes = bike_lanes.load()
        laned: set[int] = set()

        def follow_splits(kind: str, values: dict, folder) -> dict:
            # A row with a stored fingerprint follows an OSM split onto the new piece and
            # is not spread by a merge (`rematch.resolve_keyed`; hunt D1, 2026-11-08); one
            # without applies by id, as before.
            prints = {
                way_id: fp
                for (_kind, way_id), fp in rematch.load_fingerprints(folder, kind).items()
            }
            if not prints:
                return values
            ways_by_id = {way.osm_id: way for way in context.ways}
            followed, report = rematch.resolve_keyed(kind, values, prints, ways_by_id)
            for entry in report.entries:
                if entry.old_way_id in prints and entry.outcome != rematch.OUTCOME_COVERED:
                    logger.warning(
                        "curated %s on way %s: %s %s %s",
                        kind,
                        entry.old_way_id,
                        entry.outcome,
                        list(entry.new_way_ids) or "",
                        entry.reason,
                    )
            return followed

        speeds = follow_splits("speed", speeds, speed_corrections.SPEED_DIR)
        lanes = follow_splits("bike_lane", lanes, bike_lanes.BIKE_LANES_DIR)
        # The agency's street layer, over the way's own tags: a posted speed,
        # lanes, one-way, bike lane and parking it records take precedence (in
        # the District over OSM's own tagging too, OWNER-DECISIONS 190), and the
        # curated speed below fills only what is still missing. A bike facility
        # OSM maps as its own way - this way's, or another way's on one of its
        # blocks - stays there, never written onto the road (reviews r1, r2).
        overlays = conflation.overlay_road_facts(
            context.ways,
            context.road_facts_by_way,
            divided_ways,
            separate_roads,
            urban_ways=reference.urban_way_ids,
        )
        precedence: Counter = Counter()
        # The District's matched ways, for the discrepancy report: (way, the
        # tags the classifier read, its count, its overlay).
        reported: list[tuple] = []
        for way in context.ways:
            match = context.aadt_by_way.get(way.osm_id)
            tags = way.tags
            facts = context.road_facts_by_way.get(way.osm_id)
            overlaid = overlays.get(way.osm_id)
            if facts is not None and overlaid is not None:
                precedence.update(overlaid.precedence)
                tags = overlaid.tags
                context.class_tags_by_way[way.osm_id] = tags
                # The direction the classifier reads is the graph's as well
                # (OWNER-DECISIONS 216), from the one decision.
                routed = variants.agency_routing_tags(way.tags, overlaid.routing)
                if routed:
                    context.routing_tags_by_way[way.osm_id] = routed
                # The count's source is the count the classifier reads below:
                # DDOT's or VDOT's where a count layer reached the way, the
                # block's only where none did.
                sources = {**overlaid.sources, "aadt": agency_roads.aadt_source(match)}
                context.road_attr_sources[way.osm_id] = shared(
                    tuple(
                        shared(pair)
                        for pair in (
                            *sorted(sources.items()),
                            *(("blocks", block) for block in facts.blocks[:MAX_RECORDED_BLOCKS]),
                        )
                    )
                )
                if overlaid.disagreements:
                    context.road_disagreements[way.osm_id] = overlaid.disagreements
            tags, applied = speed_corrections.corrected(tags, speeds.get(way.osm_id))
            if applied:
                used.add(way.osm_id)
            tags, lane_applied = bike_lanes.corrected(tags, lanes.get(way.osm_id))
            if lane_applied:
                laned.add(way.osm_id)
                context.class_tags_by_way[way.osm_id] = tags

            rural = way.osm_id not in reference.urban_way_ids
            # The owner's narrow-road rule reads the line only outside urban
            # areas (`stress.NARROW_RURAL_ROAD_MPH`).
            bends = rural and bends_slow_traffic(way.coordinates, tags)

            def classified(aadt, tags=tags, way=way, match=match, facts=facts, bends=bends):
                return classify(
                    tags,
                    aadt=aadt,
                    # The agency, not the precedence tier: the tier is what
                    # `conflate` ranked two counts with and says nothing about
                    # who published the winner.
                    aadt_source=match.agency if match else None,
                    aadt_year=match.year if match else None,
                    urban=way.osm_id in reference.urban_way_ids,
                    jurisdiction=place_of.get(way.osm_id) or state_of.get(way.osm_id),
                    divided=way.osm_id in divided_ways,
                    separate_facility=way.osm_id in separate_roads,
                    parking_width_m=facts.parking_reach_m if facts is not None else None,
                    winding=bends,
                    side_path=way.osm_id in context.use_sidepath_paths,
                )

            context.stress_by_way[way.osm_id] = classified(match.aadt if match else None)
            if match is not None and match.raw_aadt is not None:
                # Smoothed (OWNER-DECISIONS 285, 303): the link is classified on
                # the street's median, but the segment publishes what the agency
                # counted, and the tier on that count is kept for the junction
                # model, which charges the volume bunched at the intersection
                # (ARTERIAL review r0, SF1).
                unsmoothed = classified(match.raw_aadt)
                current = context.stress_by_way[way.osm_id]
                context.stress_by_way[way.osm_id] = replace(
                    current,
                    volume_aadt=match.raw_aadt,
                    unsmoothed_tier=unsmoothed.tier if unsmoothed.tier > current.tier else None,
                    rule=current.rule
                    + (", street volume (median)" if way.osm_id in smoothed_rule else ""),
                )
            if lane_applied:
                # The owner's reading of the curated lane (433, 437.4): LTS 4 on three
                # or more lanes a direction or at 45 mph and more.
                context.stress_by_way[way.osm_id] = bike_lanes.owner_tier(
                    context.stress_by_way[way.osm_id], tags
                )
            # The owner's rural floor (2026-10-13) and service-road step (2026-11-01), over
            # the classifier's tier and under the owner's own corridors and rows below.
            context.stress_by_way[way.osm_id] = service_road_step(
                rural_floor(context.stress_by_way[way.osm_id], tags, urban=not rural), tags
            )
            if overlaid is not None:
                context.stress_by_way[way.osm_id] = replace(
                    context.stress_by_way[way.osm_id],
                    attr_sources=context.road_attr_sources[way.osm_id],
                )
                if facts.agency == agency_roads.DC_AGENCY and state_of.get(way.osm_id) == "DC":
                    reported.append((way, tags, match, overlaid))
            context.stress_by_way[way.osm_id] = shared_parts(context.stress_by_way[way.osm_id])
        ratings_of = apply_agency_ratings(laned)
        # The RL-3 roads with the agency's level beside the formula's, for the owner
        # (`agency_lts.PAINTED_LANE_REPORT_NAME`), read before the corridors and rows.
        painted_lane_rows = []
        for way in context.ways:
            rated = context.stress_by_way.get(way.osm_id)
            # The lanes the classifier read (None where it assumed one).
            if rated is None or not painted_lane_multilane(
                context.class_tags_by_way.get(way.osm_id, way.tags),
                divided=way.osm_id in divided_ways,
                lanes=rated.lanes,
            ):
                continue
            row = agency_lts.painted_lane_row(
                way.osm_id, way.tags.get("name", ""), state_of.get(way.osm_id) or "", rated
            )
            if row is not None:
                painted_lane_rows.append(row)
        if context.road_facts_by_way:
            # Where an agency's record and the way's own tags disagree and the way
            # was left alone (an OSM lane the agency does not record; an OSM
            # one-way on a block the agency calls two-way): counted, for the
            # report, not decided here.
            kinds = Counter(kind for found in context.road_disagreements.values() for kind in found)
            logger.info(
                "agency street blocks classified %d ways; where they disagree with the way's "
                "own tags and it was left alone: %s; where the District's record overrode "
                "OSM's tag (OWNER-DECISIONS 190 rows): %s; ways whose routing direction the "
                "record set (OWNER-DECISIONS 216): %d",
                len(context.road_facts_by_way),
                dict(sorted(kinds.items())) or "none",
                dict(sorted(precedence.items())) or "none",
                len(context.routing_tags_by_way),
            )
        if reported:
            write_discrepancy_report(
                reported, speeds, lanes, ratings_of, divided_ways, separate_roads, state_of
            )
        # The owner's named corridors (OWNER-DECISIONS 286, 294-296), over the
        # classified tiers and under the override rows. A way's recorded bike
        # lane (the agency overlay) exempts it, as an OSM one does.
        context.corridor_report = corridors.apply(
            corridors.load(),
            context.ways,
            context.stress_by_way,
            tags_of=context.class_tags_by_way,
            separate_roads=separate_roads,
        )
        logger.info("%s", context.corridor_report.summary())
        # Per way, beside the re-match report; with the veto the smoothing file
        # is header-only, so last week's list does not stand in for this one.
        write_reports(
            context.work_dir,
            {
                SMOOTHING_REPORT_NAME: (
                    context.smoothing_report or aadt_smoothing.SmoothingReport()
                ).to_csv(context.stress_by_way),
                CORRIDOR_REPORT_NAME: context.corridor_report.to_markdown(),
                USE_SIDEPATH_REPORT_NAME: facility.use_sidepath_report_csv(
                    (
                        way.osm_id,
                        way.tags.get("name", ""),
                        way.tags.get("tiger:county", ""),
                        state_of.get(way.osm_id) or "",
                    )
                    for way in context.ways
                    if way.osm_id in no_side_path
                ),
                agency_lts.PAINTED_LANE_REPORT_NAME: agency_lts.painted_lane_report_csv(
                    painted_lane_rows
                ),
            },
            "AADT smoothing, named-corridor, use_sidepath and painted-lane",
        )
        if context.corridor_report.unmatched_entries:
            logger.warning(
                "owner's named-corridor entries matched no way (fixtures/corridors): %s; the "
                "extract's geometry has moved, or the file is wrong",
                ", ".join(context.corridor_report.unmatched_entries),
            )
        context.speed_corrected = used
        unused = sorted(set(speeds) - used)
        if unused:
            # Posted since, or gone from the extract: either way the row is no
            # longer what sets the way's speed, which a reviewer should know.
            logger.warning("curated speed limits not applied (posted, or no such way): %s", unused)
        context.bike_lanes_marked = laned
        logger.info("curated bike lanes (fixtures/bike_lanes): %d ways", len(laned))
        unused_lanes = sorted(set(lanes) - laned)
        if unused_lanes:
            # Mapped since (the owner's OSM edit), or gone from the extract.
            logger.warning(
                "curated bike lanes not applied (a cycleway tag now, or no such way): %s",
                unused_lanes,
            )
        # Read by nothing after this stage: the agency's counts before smoothing (each
        # smoothed `Match` carries its `raw_aadt`, and its result the count as
        # `volume_aadt`), the sources (each result holds its own), and the disagreements
        # (counted above).
        context.release_unread("aadt_raw_by_way", "road_attr_sources", "road_disagreements")

    @stage_timing.step
    def write_discrepancy_report(
        reported, speeds, lanes, ratings_of, divided_ways, separate_roads, state_of
    ) -> None:
        """The DC-against-OSM discrepancy report for the owner, each rebuild
        (OWNER-DECISIONS 191), from the overlay this rebuild classified with:
        `<DATA_ROOT>/rebuild/reports/dc-osm-discrepancies.md` and `.csv`. A
        report, not a stage's output: it never fails the rebuild. The tier with
        OSM's tags alone is `osm_tags_tier` on the way's own tags (a curated lane
        applied), with the count a count layer gave it (not a block's): the
        classifier, then the rural floor and service-road step, then the way's
        agency ratings, as its real tier goes (hunt 3, stress 3)."""
        reference = context.require_reference()
        try:
            # Each block's own key and street (DC's BLOCKKEY, ROUTENAME), for the
            # owner's block correction a flagged way would take (`dc_osm_newer`).
            keys_of = {
                block.feature_id: (block.facts.block_key, block.facts.name or "")
                for block in reference.road_blocks
                if block.facts.block_key
            }
            rows = []
            for way, tags, match, overlaid in reported:
                counted = match if match is not None and match.source != "inventory" else None
                osm_tags, _ = speed_corrections.corrected(way.tags, speeds.get(way.osm_id))
                if way.tags.get("highway") in discrepancies.NOT_ROADS:
                    continue
                # Through the chain the way's real tier went through (`osm_tags_tier`), on
                # OSM's tags: the curated lane, the owner's steps and the agency ratings.
                osm_tags, lane_applied = bike_lanes.corrected(osm_tags, lanes.get(way.osm_id))
                urban = way.osm_id in reference.urban_way_ids
                before = osm_tags_tier(
                    classify(
                        osm_tags,
                        aadt=counted.aadt if counted else None,
                        aadt_source=counted.agency if counted else None,
                        aadt_year=counted.year if counted else None,
                        urban=urban,
                        jurisdiction=state_of.get(way.osm_id),
                        divided=way.osm_id in divided_ways,
                        separate_facility=way.osm_id in separate_roads,
                        winding=not urban and bends_slow_traffic(way.coordinates, osm_tags),
                        side_path=way.osm_id in context.use_sidepath_paths,
                    ),
                    osm_tags,
                    ratings_of.get(way.osm_id, ()),
                    urban=urban,
                    owner_lane=lane_applied,
                )
                facts = context.road_facts_by_way[way.osm_id]
                rows.append(
                    discrepancies.row(
                        way=way.osm_id,
                        name=way.tags.get("name"),
                        highway=way.tags.get("highway", ""),
                        length_m=conflation._length_m(way.coordinates),
                        blocks=facts.blocks,
                        tier0=int(before.tier),
                        tier1=int(context.stress_by_way[way.osm_id].tier),
                        tier0_half=before.half,
                        tier1_half=context.stress_by_way[way.osm_id].half,
                        disagreements=overlaid.disagreements,
                        agreements=overlaid.agreements,
                        osm=way.tags,
                        after=tags,
                        facts=discrepancies.facts_summary(facts),
                        sources={**overlaid.sources, "aadt": agency_roads.aadt_source(match)},
                        osm_edited=way.edited.date() if way.edited else None,
                        block_keys=[keys_of[b] for b in facts.blocks if b in keys_of],
                    )
                )
            # Kept for the ways OSM edited after the record, written once the approved
            # override rows are read (`write_newer_osm_report`, APPLY_OVERRIDES).
            context.dc_report_rows = rows
            out_dir = context.work_dir / DISCREPANCY_REPORT_DIR
            found = discrepancies.write_report(rows, out_dir, discrepancies.REBUILD_SOURCE)
            logger.info(
                "DC-against-OSM discrepancy report: %d items on %d ways, written to %s",
                len(found),
                len(rows),
                out_dir,
            )
        except Exception:
            logger.warning("DC-against-OSM discrepancy report not written", exc_info=True)

    def tag_jurisdictions() -> None:
        """Annotate each way with the authorities its geometry falls under.

        In memory and no further, today. `_jurisdictions` is an underscore key,
        which is not an OSM key and must never be written into a PBF, so
        `inject_tags` filters the whole prefix out of the diff it writes; the
        tag transform therefore never sees it, and the segment table has no
        jurisdiction column for it either. Nothing downstream of this process
        can read what this stage computes.

        Kept, and kept here, because the assignment is the real work and the
        position is the one the override stage needs: `apply_jurisdiction` has
        to land after this and a consumer will read the same annotation. What
        is missing is that consumer - a column on the segment table, which the
        permit workflow reads without re-running a spatial query per route.
        Recorded in handoff.md section 7 against PLAN.md:28 and :151.
        """
        from django.contrib.gis.geos import LineString

        from .jurisdiction import assign_ways, has_polygons

        # With no polygon loaded every way's answer is known before asking:
        # the empty assignment. A fresh deployment has none until an instance
        # admin enters them (PLAN.md phase 3 is the layer work), and the first
        # rebuild on a real host spent 35 minutes here on 1.3 million queries
        # that could only return nothing - and said nothing about why every
        # way came out with no authority.
        loaded = has_polygons()
        if not loaded:
            logger.warning(
                "no jurisdiction polygons are loaded, so every way is assigned no police, "
                "right-of-way or park authority; enter them in the admin's Jurisdiction page"
            )

        # One statement per chunk of ways rather than one per way (`assign_ways`
        # returns, per way and in order, exactly what `assign_way` did).
        lines = [way for way in context.ways if len(way.coordinates) >= 2]
        assigned = (
            assign_ways(LineString(list(way.coordinates), srid=4326) for way in lines)
            if loaded
            else ([] for _ in lines)
        )
        for way, assignments in zip(lines, assigned, strict=True):
            # Assigned, not defaulted. `_jurisdictions` is this pipeline's own
            # key (`extract.INTERNAL_PREFIX`), and the only thing that can have
            # put one on a way before this stage runs is the source PBF: OSM
            # accepts any key, so a way tagged `_jurisdictions=...` upstream
            # would keep whatever string it carried and this stage's spatial
            # assignment would be discarded without a word. `apply_jurisdiction`
            # is the other writer and it runs after this stage, so it is not
            # what the guard was protecting.
            way.tags["_jurisdictions"] = ",".join(
                sorted(authorities_for(assignments, MIN_JURISDICTION_FRACTION))
            )

    def write_rematch_report(report) -> None:
        """`<DATA_ROOT>/rebuild/reports/override-rematch.md` and `.csv`: every
        override row whose way was missing, and what became of it. A report, not
        a stage's output: it never fails the rebuild."""
        write_reports(
            context.work_dir,
            {
                f"{REMATCH_REPORT_NAME}.md": report.to_markdown(),
                f"{REMATCH_REPORT_NAME}.csv": report.to_csv(),
            },
            "override re-match",
        )

    def write_rated_facts_report(before_rows: dict, rematch_report) -> None:
        """`reports/rated-facts-changed.{md,csv}`: the pinned roads whose facts (class, speed,
        lanes, count, bike facility) moved since the row was rated (`pipeline.rated_facts`).
        The road keeps our level (the owner, 2026-11-12: "Keep our level, queue it for you");
        the list feeds Review's "Facts changed since rated". A report, not the stage's output:
        it never fails the rebuild.

        The stored facts are read in a forked child (`forked.run_apart`), only the pinned
        ways' coming back: `rated_facts.load` parses every override file (~460 MB of JSON),
        and parsed here that memory stayed with the worker for the rest of the rebuild (the
        standing-set lens, 2026-12-22). The child reads no way, so it copies few pages."""
        try:
            pinned = before_rows.keys()
            stored = forked.run_apart(
                lambda: {
                    w: r
                    for w, r in rated_facts.follow_rematch(
                        rated_facts.load(), rematch_report.entries
                    ).items()
                    if w in pinned
                },
                deadline=context.deadline,
            )
            # Only while the row the facts came from is the one applied: a road re-rated in
            # the road panel or Review, or pinned by another file's row, is not compared with
            # facts it was never rated from (review of #1183).
            ours: dict[int, float] = {}
            for w, r in list(stored.items()):
                result = context.stress_by_way.get(w)
                adjustment = getattr(result, "adjustment", None) if w in before_rows else None
                if adjustment is None or adjustment.adjustment_id != r.adjustment_id:
                    del stored[w]
                    continue
                ours[w] = level_of(result)

            def formula_of(result) -> float | None:
                # The formula's own level where an agency's replaced it (`formula_tier`).
                tier = getattr(result, "formula_tier", None)
                if tier is not None:
                    return int(tier) + (0.5 if result.formula_half else 0.0)
                return level_of(result) if result.tier is not None else None

            # As the map's facility (`classify_facilities`, which the stored facts carry): a
            # side path beside a road that maps its bikeway separately reads protected.
            facility_of = rated_facts.map_facility(
                context.ways, context.class_tags_by_way, beside_separate
            )
            changed, checked, skipped = rated_facts.compare(
                stored, context.ways_by_id, before_rows, ours, facility_of, formula_of
            )
            write_reports(
                context.work_dir,
                {
                    f"{rated_facts.REPORT_NAME}.md": rated_facts.report_markdown(
                        changed, checked, len(before_rows), skipped=skipped
                    ),
                    f"{rated_facts.REPORT_NAME}.csv": rated_facts.report_csv(changed),
                },
                "facts changed since rated",
            )
            logger.info(
                "pinned roads whose facts changed since rated: %d of %d checked, in %s.md",
                len(changed),
                checked,
                rated_facts.REPORT_NAME,
            )
            unchecked = len(before_rows) - checked - skipped
            if before_rows and unchecked > rated_facts.MISSING_WARN_SHARE * len(before_rows):
                # A rater run whose rows state no facts (review 2026-12-02, R2): its roads
                # would never be listed, whatever changes under them.
                logger.warning(
                    "facts changed since rated: %d of %d pinned ways have no stored facts and "
                    "are not checked; give the rater file its facts (an override manifest "
                    "entry's `facts`, pipeline.rated_facts)",
                    unchecked,
                    len(before_rows),
                )
        except RebuildTimedOut:
            raise
        except Exception:
            logger.warning("facts changed since rated: report not written", exc_info=True)

    def write_newer_osm_report(rows) -> None:
        """The District ways OSM edited after DC's record that disagree with what it
        applied, for the owner's call (`pipeline.dc_osm_newer`; the owner, 2026-11-08:
        "If there's a newer OSM rating, then on a rebuild it should flag it and I can
        make the call."). DC's value still stands. Here, after the approved rows are
        read and re-matched, so a way the owner has set with a stress row, or kept DC's
        value on (`fixtures/dc_osm_kept.json`), is listed as decided and not asked about
        again. A report, not the stage's output: it never fails the rebuild."""
        # Last rebuild's list is removed first, so a rebuild that writes none leaves no stale
        # list to be read as current (review, 2026-11-08).
        for name in (dc_osm_newer.MD_NAME, dc_osm_newer.CSV_NAME):
            (context.work_dir / DISCREPANCY_REPORT_DIR / name).unlink(missing_ok=True)
        reported = context.dc_report_rows
        if not reported:
            return
        try:
            as_of = agency_roads.DC_RECORD_AS_OF
            try:
                kept = dc_osm_newer.load_kept()
            except dc_osm_newer.KeptRefused:
                logger.warning(
                    "the kept list (fixtures/dc_osm_kept.json) was refused; every way is "
                    "listed as open until it is corrected",
                    exc_info=True,
                )
                kept = {}

            def fingerprint_of(way_id: int) -> dict | None:
                way = context.ways_by_id.get(way_id)
                if way is None or len(way.coordinates) < 2:
                    return None
                return rematch.fingerprint_of(way.tags, way.coordinates)

            flagged = dc_osm_newer.newer_osm(
                reported,
                as_of,
                decided=dc_osm_newer.decided_ways(rows),
                kept=kept,
                fingerprint_of=fingerprint_of,
            )
            dc_osm_newer.write_report(
                flagged,
                context.work_dir / DISCREPANCY_REPORT_DIR,
                matched=len(reported),
                dated=sum(1 for r in reported if r.get("edited")),
                as_of=as_of,
            )
            opened = sum(1 for f in flagged if f["status"] == dc_osm_newer.OPEN)
            logger.info(
                "DC ways OSM edited after the record (%s) that disagree with it, for the "
                "owner's call: %d open, %d decided, in %s",
                as_of.isoformat(),
                opened,
                len(flagged) - opened,
                dc_osm_newer.MD_NAME,
            )
        except Exception:
            logger.warning("DC ways OSM edited after the record: report not written", exc_info=True)

    def apply_overrides() -> None:
        """The audited corrections, applied where each kind belongs.

        Until this stage existed the override table was one the admin could edit
        and no stage ever read: a row could be written, reviewed and approved,
        and the graph was built exactly as if it were not there.
        """
        context.overrides_read_at = datetime.now(UTC)
        rows = load_overrides()
        unhandled = sorted({row.kind for row in rows} - overrides.HANDLED_KINDS)
        if unhandled:
            # Refused rather than ignored, and terminal rather than retried: a
            # kind no applier handles is a row that was written, reviewed and
            # approved and then did nothing at all, which is the failure this
            # whole stage exists to end, and a fifth attempt applies it no more
            # than the first. The offending rows are named because the fix is to
            # the row or to the appliers, and neither is findable from the kind
            # alone.
            rows_named = ", ".join(
                f"{row.kind} on way {row.osm_way_id}"
                for row in rows
                if row.kind not in overrides.HANDLED_KINDS
            )
            raise ValidationFailed(
                f"approved override rows carry kinds no applier handles: {unhandled}; "
                f"the handled kinds are {sorted(overrides.HANDLED_KINDS)} ({rows_named})"
            )
        # A row whose way left the extract is re-pointed at the ways that now
        # stand for it, where that is unambiguous (OWNER-DECISIONS 282); every
        # row that was missing is in the report, and a failed one stays as it
        # was, so the appliers below still list its way as unmatched.
        started = time.monotonic()
        rows, rematch_report = rematch.resolve(rows, context.ways_by_id)
        logger.info("%s (%.1f s)", rematch_report.summary(), time.monotonic() - started)
        for entry in rematch_report.entries:
            level = logging.WARNING if entry.outcome in ("failed", "drifted") else logging.INFO
            logger.log(
                level,
                "override %s on way %s: %s %s %s",
                entry.kind,
                entry.old_way_id,
                entry.outcome,
                list(entry.new_way_ids) or "",
                entry.reason,
            )
        write_rematch_report(rematch_report)
        # The classifier's result on each way a stress row pins, before the row replaces it,
        # for the facts-changed report (`pipeline.rated_facts`).
        pinned = {row.osm_way_id for row in rows if row.kind == "stress"}
        before_rows = {w: context.stress_by_way[w] for w in pinned if w in context.stress_by_way}
        context.formula_by_way = before_rows
        try:
            access, access_missing, superseding = overrides.apply_access(context.ways, rows)
            stress, stress_missing = overrides.apply_stress(context.stress_by_way, rows)
            # Before anything reads a street's level: the paths beside it, the graph, the map.
            if context.reference is not None:
                street_estimates.apply(
                    context.ways,
                    context.stress_by_way,
                    context.class_tags_by_way,
                    context.reference.urban_way_ids,
                    context.reference.setting_by_way,
                    pinned,
                    context.reference.first_pass,
                )
            jurisdiction, jurisdiction_missing = overrides.apply_jurisdiction(context.ways, rows)
            surfaces, surface_missing = overrides.apply_surface(context.ways_by_id, rows)
            # The circle parks' walkways, after the overrides so a reviewed bicycle
            # value stands (`routemaker.circleparks`, owner 2026-10-17).
            context.circle_park_ways = circleparks.open_ways(context.ways)
            logger.info(
                "%d walkways and crossings of DC's circle parks opened to bicycles",
                len(context.circle_park_ways),
            )
            # The Capitol grounds' walks (`routemaker.capitolgrounds`, owner 2026-10-21).
            context.capitol_ways = capitolgrounds.open_ways(context.ways)
            logger.info(
                "%d walks and crossings of the Capitol grounds opened to bicycles",
                len(context.capitol_ways),
            )
            # The Monument grounds' and Constitution Gardens' walks, not the memorials
            # (`routemaker.mallgrounds`, owner 2026-10-25).
            context.mall_ways = mallgrounds.open_ways(context.ways)
            logger.info(
                "%d walks and crossings of the Monument grounds and Constitution Gardens "
                "opened to bicycles",
                len(context.mall_ways),
            )
        except overrides.OverrideRefused as refused:
            # The same door as the unhandled kind above and it has to close the
            # same way: an approved row asking for something an override may not
            # do - a write outside the access keys, an authority list with
            # nothing in it - is answered by editing the row, never by running
            # the rebuild again. `OverrideRefused` is a ValueError and nothing
            # made it terminal, so each one cost five full rebuilds before the
            # alert said anything an operator could act on.
            raise ValidationFailed(f"an approved override row was refused: {refused}") from refused

        write_newer_osm_report(rows)
        write_rated_facts_report(before_rows, rematch_report)
        context.reviewer_surface_by_way = surfaces
        missing = tuple(
            sorted({*access_missing, *stress_missing, *jurisdiction_missing, *surface_missing})
        )
        if missing:
            # An approved correction that reaches nothing is a correction that is
            # not in force, which is worth an operator's attention rather than a
            # silent no-op.
            logger.warning("approved overrides matched no way in the extract: %s", missing)
        reference = context.reference
        # Only the ways the fixture actually has an opinion about: a bicycle key
        # written on any other way supersedes nothing, and counting it would
        # turn an ordinary access correction into a report that a checked-in row
        # had been overruled.
        superseded = {
            way_id: directions
            for way_id, directions in superseding.items()
            if reference is not None and way_id in reference.bridge_bicycle_legal
        }
        context.bicycle_override_directions = superseded
        context.bicycle_override_ways = frozenset(superseding)
        context.stress_override_ways = frozenset(pinned)
        # The trails a land manager lists for biking (`pipeline.trail_uses`; the owner,
        # 2026-11-25), opened where OSM is silent, before the trail rules read the tags.
        # Kept apart from the override ways (it reopens no area closure and is no owner
        # override on the panel), but passed to the trail rules with them, so a
        # mountain-bike-class trail the record opens rides on every graph.
        listed = trail_uses.open_listed(
            context.ways, getattr(reference, "trail_use_features", ()) if reference else ()
        )
        context.trail_use_ways = frozenset(listed)
        for way_id in sorted(superseded):
            way = context.ways_by_id.get(way_id)
            directions = superseded[way_id]
            if directions == overrides.BOTH_DIRECTIONS:
                logger.info(
                    "way %s (%s) carries an approved bicycle access override in both "
                    "directions, so the crossings fixture's roadway legality is withheld on it "
                    "and the reviewed value is what the graph carries",
                    way_id,
                    getattr(way, "name", None) or "unnamed",
                )
            else:
                (direction,) = directions
                logger.info(
                    "way %s (%s) carries an approved bicycle access override for the %s "
                    "direction only, so the reviewed value overrules the crossings fixture's "
                    "roadway legality that way and the fixture still decides the other",
                    way_id,
                    getattr(way, "name", None) or "unnamed",
                    direction,
                )
        context.override_report = overrides.OverrideReport(
            access=access,
            stress=stress,
            jurisdiction=jurisdiction,
            surface=len(surfaces),
            unmatched_way_ids=missing,
            fixture_rows_superseded=len(superseded),
            rematched=len(rematch_report.rematched),
            rematch_failed=len(rematch_report.failed),
            rematch_report=rematch_report,
        )
        logger.info("%s", context.override_report.summary())
        # The DC-against-OSM rows' last reader is `write_newer_osm_report` above.
        context.release_unread("dc_report_rows")

    def insert_border_nodes() -> None:
        allocator = borders.SyntheticNodeIds.for_chunk(chunks.WHOLE_MAP_SLOT)
        found: list[borders.BorderNode] = []

        # The vertices' states in batches, not one query each (`borders.crossings_in_ways`).
        # An injected lookup is asked point by point, as before.
        def one_by_one(points):
            return [state_at(lon, lat) for lon, lat in points]

        batched = state_at is _state_at
        ways = context.ways
        if batched and not _has_state_rows():
            logger.warning(
                "no state polygon in the jurisdiction table, so no border nodes are inserted; "
                "enter the states in the admin's Jurisdiction page"
            )
            ways = ()
        for way_id, nodes in borders.crossings_in_ways(
            ways, state_at, _states_at if batched else one_by_one, allocator
        ):
            context.border_nodes_by_way[way_id] = nodes
            found.extend(nodes)
        # Into staging, to be promoted with the segments by the rename. This
        # used to rewrite the live table five stages before the swap.
        writers.write_border_crossings(context.staging_schema, found)
        save_context(checkpoint.OVERRIDES)

    def own_track() -> tuple[set[int], set[int]]:
        """`facility.roads_with_own_track` over the extract, once (after the overrides)."""
        if context.own_track is None:
            context.own_track = facility.roads_with_own_track(
                [(way.osm_id, way.tags, way.coordinates) for way in context.ways]
            )
        return context.own_track

    def beside_separate() -> set[int]:
        """`facility.beside_separate_roads` over the extract, once (after the overrides)."""
        if context.beside_separate is None:
            context.beside_separate = facility.beside_separate_roads(
                [(way.osm_id, way.tags, way.coordinates) for way in context.ways],
                implied=own_track(),
            )
        return context.beside_separate

    @stage_timing.step
    def classify_facilities() -> None:
        """Each way's facility class, once, from the tags the overrides left.

        After APPLY_OVERRIDES on purpose: whether a bicycle may ride a way is
        part of the class, and an approved access row is what corrects that.
        """
        if context.facility_by_way or not context.ways:
            return
        placed = Placed((way.osm_id, way.tags, way.coordinates) for way in context.ways)
        beside = beside_separate()
        context.separate_roads = facility.roads_with_bikeway_beside(placed, implied=own_track())
        context.short_paths_hidden = set()
        routes = context.way_routes
        if routes is None:
            routes = route_relations.read_routes(context.source_pbf)
        # The sidewalks a state's or city's law bars riding on: all of them (Baltimore, New
        # York City, Philadelphia, New Hampshire, Georgia, Charleston SC), or a
        # business district's (the rest of Pennsylvania, 75 Pa.C.S. 3508(b)), whose
        # shops, offices and business land are read with the areas below. A signed bicycle
        # route's sidewalk stays open.
        opened = (
            context.bicycle_override_ways
            | context.trail_use_ways
            | {w for w, route in routes.items() if route.bicycle_route}
        )
        banned_sidewalks = business_districts.banned(
            context.ways,
            context.state_by_way | states.way_places(context.ways, context.state_by_way),
            opened,
        )
        logger.info("sidewalks closed everywhere by law: %d", len(banned_sidewalks))
        frontages = business_districts.Frontages(
            business_districts.barred_candidates(
                context.ways,
                context.state_by_way,
                opened=opened | banned_sidewalks,
            )
        )
        # By their place: the roads inside a military base, many with no access
        # tag of their own (the Pentagon's; OWNER-DECISIONS 88), every way inside
        # a cemetery (98), and a parking lot's own ways (99). Map only, but for
        # the cemeteries, which are also destination-only for routing.
        areas = restricted_areas.restricted_areas(context.source_pbf, frontages)
        business_sidewalks = frontages.closed()
        logger.info(
            "business-district sidewalks, closed by state law: %d of %d sidewalks asked, from %d "
            "business buildings and areas",
            len(business_sidewalks),
            len(frontages.sidewalks),
            len(frontages.outlines),
        )
        del frontages
        context.cemetery_ways = restricted_areas.cemetery_ways(placed, areas["cemetery"])
        # A school's or a hospital's own service roads: no cut-through either (the owner,
        # 2026-11-26), but drawn as before.
        context.campus_ways = restricted_areas.campus_ways(placed, areas["campus"])
        logger.info(
            "school and hospital service roads (destination-only): %d", len(context.campus_ways)
        )
        # And closed to bicycles, everything inside a military area (by the share of
        # its length) but a numbered public road, a way signed for bicycles, the
        # Pentagon's listed ways and what an owner's override reopens (owner report
        # 2026-10-05, "err closed on bike access", OWNER-DECISIONS 330, 437); what is
        # left open is drawn, and a closed road is left off the map (88).
        context.military_ways = restricted_areas.military_closures(
            placed, areas["military"], reopened=context.bicycle_override_ways
        )
        # And a secured federal compound's, by the same rule (owner report 2026-10-06:
        # the Secret Service's Rowley Training Center), but for the ways the military
        # rule already judged.
        context.secured_ways = restricted_areas.secured_closures(
            placed,
            areas[restricted_areas.SECURED],
            reopened=context.bicycle_override_ways,
            skip={m.way_id for m in context.military_ways},
        )
        # A short bicycle-open link between two open paths (a crossing over a campus
        # entrance) stays open (the owner, 2026-11-20: the Rockville Pike side path at NIH).
        context.military_ways, context.secured_ways = reopen_links(
            context, context.military_ways, context.secured_ways
        )
        military_closed = {m.way_id for m in context.military_ways if m.closed}
        secured_closed = {m.way_id for m in context.secured_ways if m.closed}
        # And a working site's: a quarry, a landfill or an industrial area (owner report
        # 2026-10-12: the Travilah quarry's haul roads, `highway=track` and nothing else,
        # carried a Cat 4 climb), but for the ways the two rules above judged.
        context.works_ways = restricted_areas.works_closures(
            placed,
            areas.get(restricted_areas.WORKS, []),
            reopened=context.bicycle_override_ways,
            skip={m.way_id for m in (*context.military_ways, *context.secured_ways)},
            # A way DDOT's Roadway Block records hold is a public street, whatever OSM
            # says of it (DC data wins over OSM, OWNER-DECISIONS 190).
            dc_streets={
                way_id
                for way_id, facts in context.road_facts_by_way.items()
                if facts.agency == agency_roads.DC_AGENCY
            },
        )
        works_closed = {m.way_id for m in context.works_ways if m.closed}
        # And a golf course's cart paths, walks and drives (owner report 2026-10-21:
        # Woodmont Country Club's plain `highway=path` cart paths drawn as bike paths),
        # but for the ways the rules above judged. A bicycle or hiking route through a
        # course stays.
        context.golf_ways = restricted_areas.golf_closures(
            placed,
            areas.get(restricted_areas.GOLF, []),
            reopened=context.bicycle_override_ways,
            skip={
                m.way_id
                for m in (*context.military_ways, *context.secured_ways, *context.works_ways)
            },
            dc_streets={
                way_id
                for way_id, facts in context.road_facts_by_way.items()
                if facts.agency == agency_roads.DC_AGENCY
            },
            trail_routes={w for w, r in routes.items() if r.bicycle_route or r.hiking},
        )
        golf_closed = {m.way_id for m in context.golf_ways if m.closed}
        # And, inside a National Park Service unit, every unpaved way and every trail not
        # designated for bicycles: federal law, 36 CFR 4.30 (bicycles on park roads and
        # parking areas open to cars, and on routes designated for them), not a choice of
        # ours. Shenandoah's fire roads carried no bicycle=no and were open. But for the ways
        # the rules above judged; the curated grounds' walks (circle parks, the Capitol and
        # the Monument grounds) and a land manager's listed trails stay open.
        # The NPS National Capital Region's road data says which park roads are open to the
        # public's cars, and wins over OSM's tags for that (the owner, 2026-12-13); absent, the
        # tags decide (`nps_roads.load` warns).
        ncr_roads = getattr(context.reference, "ncr_roads", None) or nps_roads.NpsRoads()
        ncr = nps_roads.match(
            [
                (way_id, coordinates)
                for way_id, tags, coordinates in placed
                if restricted_areas.nps_candidate(tags)
            ],
            ncr_roads,
        )
        context.nps_ways = restricted_areas.nps_closures(
            placed,
            areas[restricted_areas.PARK],
            reopened=(
                context.bicycle_override_ways
                | context.trail_use_ways
                | context.circle_park_ways
                | context.capitol_ways
                | context.mall_ways
            ),
            skip={
                m.way_id
                for m in (
                    *context.military_ways,
                    *context.secured_ways,
                    *context.works_ways,
                    *context.golf_ways,
                )
            },
            bicycle_routes={w for w, r in routes.items() if r.bicycle_route},
            ncr=ncr,
            orv_routes={w for w, r in routes.items() if getattr(r, "orv", False)},
            hiking_names={
                w: r.hiking_names for w, r in routes.items() if getattr(r, "hiking_names", ())
            },
        )
        nps_closed = {m.way_id for m in context.nps_ways if m.closed}
        # A route a park designates (its table, a preserve's ORV trails, the NCR data's
        # "Yes Pedestrians and Bicycles") that OSM is silent about for bicycles is given
        # `bicycle=designated`, so the trail rules below ride it as the law allows.
        designated = restricted_areas.nps_designated(context.nps_ways)
        given = 0
        for way in context.ways:
            if way.osm_id in designated and "bicycle" not in way.tags:
                way.tags["bicycle"] = "designated"
                given += 1
        logger.info(
            "NPS designated routes: %d ways, %d given bicycle=designated", len(designated), given
        )
        # And, inside a federal wilderness, every trail and track, whatever its bicycle tag:
        # federal law, 16 U.S.C. 1133(c). After the NPS rule: a way it closed keeps its
        # reason, and what the park's own designation or data opened stays open. Only an
        # owner's override reopens one otherwise (no land manager's list outranks the Act).
        context.wilderness_ways = restricted_areas.wilderness_closures(
            placed,
            restricted_areas.wilderness_areas(),
            reopened=context.bicycle_override_ways,
            skip={
                m.way_id
                for m in (
                    *context.military_ways,
                    *context.secured_ways,
                    *context.works_ways,
                    *context.golf_ways,
                )
            }
            | nps_closed,
            park_opened=restricted_areas.wilderness_park_opened(context.nps_ways),
        )
        wilderness_closed = {m.way_id for m in context.wilderness_ways if m.closed}
        # And a farm or forest track with nothing that says the public may use it (owner
        # report 2026-10-21: rural tracks around Dickerson "likely private roads that we
        # can't legally use"), but for the ways the area rules judged. A track in a park,
        # a named one and one on a bicycle or hiking route stay.
        context.track_ways = restricted_areas.track_closures(
            placed,
            areas[restricted_areas.PARK],
            reopened=context.bicycle_override_ways,
            skip={
                m.way_id
                for m in (
                    *context.military_ways,
                    *context.secured_ways,
                    *context.works_ways,
                    *context.golf_ways,
                    *context.nps_ways,
                    *context.wilderness_ways,
                )
            },
            trail_routes={w for w, r in routes.items() if r.bicycle_route or r.hiking},
        )
        track_closed = {m.way_id for m in context.track_ways if m.closed}
        # And a path mapped for ATVs and off-road motorcycles with no bicycle tag that opens
        # it: almost all of them the Hatfield-McCoy trails, shared with off-road vehicles, so
        # ridden by the Mountain Bike ride type alone, with a warning (the owner, 2026-12-24;
        # `trail_closures.MTB_ONLY`). But for the ways the area rules judged; a bicycle route
        # keeps one open.
        context.atv_ways = restricted_areas.atv_closures(
            placed,
            reopened=context.bicycle_override_ways,
            skip={
                m.way_id
                for m in (
                    *context.military_ways,
                    *context.secured_ways,
                    *context.works_ways,
                    *context.golf_ways,
                    *context.nps_ways,
                    *context.wilderness_ways,
                    *context.track_ways,
                )
            },
            bicycle_routes={w for w, r in routes.items() if r.bicycle_route},
        )
        atv_closed = {m.way_id for m in context.atv_ways if m.closed}
        # And the streets behind a closed gate (`routemaker.gated`; the owner, 2026-11-26:
        # "Have them closed, like with restricted areas in dc, but with a different
        # color"), and the community's own paths, but where an override wrote a bicycle
        # key since they were read.
        gated_closed = {
            way.osm_id
            for way in context.ways
            if way.osm_id not in context.bicycle_override_ways
            and (
                way.osm_id in context.private_path_ways
                or (
                    way.osm_id in context.behind_gate_ways
                    and "bicycle" not in way.tags
                    and "access" not in way.tags
                )
            )
        }
        context.secured_missing = restricted_areas.secured_missing(areas[restricted_areas.SECURED])
        if context.secured_missing:
            logger.warning(
                "secured compounds listed by OSM id (restricted_areas.SECURED_AREAS) not in "
                "the extract, so not closed (renumbered upstream?): %s",
                context.secured_missing,
            )
        context.short_paths_hidden |= {
            m.way_id
            for m in (
                *context.military_ways,
                *context.secured_ways,
                *context.works_ways,
                *context.golf_ways,
                *context.nps_ways,
                *context.wilderness_ways,
                *context.track_ways,
            )
            if m.closed and m.highway not in restricted_areas.TRAIL_CLASS_HIGHWAY
        }
        # Their roads leave the map, as a base's do; the shading says why.
        context.short_paths_hidden |= gated_closed
        logger.info("%s", restricted_areas.military_summary(context.military_ways))
        logger.info(
            "%s",
            restricted_areas.military_summary(context.secured_ways, "secured federal compounds"),
        )
        logger.info(
            "%s",
            restricted_areas.military_summary(
                context.works_ways, "quarries, landfills and industrial areas"
            ),
        )
        logger.info("%s", restricted_areas.military_summary(context.golf_ways, "golf courses"))
        logger.info(
            "%s", restricted_areas.military_summary(context.track_ways, "farm and forest tracks")
        )
        logger.info(
            "%s",
            restricted_areas.military_summary(
                context.atv_ways, "ATV and off-road motorcycle trails"
            ),
        )
        logger.info(
            "%s",
            restricted_areas.military_summary(
                context.nps_ways, "National Park Service units (36 CFR 4.30)"
            ),
        )
        logger.info(
            "%s",
            restricted_areas.military_summary(
                context.wilderness_ways,
                "wilderness, federal (16 U.S.C. 1133(c)) and New York's (6 NYCRR 196.7)",
            ),
        )
        for unit, closed_n, closed_mi, open_n, open_mi in restricted_areas.nps_summary(
            context.nps_ways
        ):
            logger.info(
                "NPS unit %s: %d ways closed (%.1f mi), %d left open (%.1f mi)",
                unit,
                closed_n,
                closed_mi,
                open_n,
                open_mi,
            )
        for area, closed_n, closed_mi, open_n, open_mi in restricted_areas.nps_summary(
            context.wilderness_ways
        ):
            logger.info(
                "wilderness %s: %d ways closed (%.1f mi), %d left open (%.1f mi)",
                area,
                closed_n,
                closed_mi,
                open_n,
                open_mi,
            )
        named_tracks = [m for m in context.track_ways if m.why == restricted_areas.WHY_TRACK_NAMED]
        logger.info(
            "named tracks left open for the owner to check (track-closures.csv): %d (%.1f mi)",
            len(named_tracks),
            sum(m.length_m for m in named_tracks) / 1609.344,
        )
        missing_pentagon = restricted_areas.pentagon_open_missing(context.military_ways)
        if missing_pentagon:
            logger.warning(
                "Pentagon ways listed open (OWNER-DECISIONS 437.5) not found open in the "
                "reservation, so closed (renumbered upstream?): %s",
                missing_pentagon,
            )
        context.military_through = military_through_networks(context)
        context.secured_through = military_through_networks(context, context.secured_ways)
        # Paved ways with a mountain-bike rating: the remap removes the rating, which
        # Valhalla's parser would price as dirt (lua/routemaker_remap.lua,
        # strip_paved_ratings; the paved Rock Creek Trail in Montgomery County).
        # Paved is every hard surface, wooden bridges included (OWNER-DECISIONS 440).
        paved_rated = sum(
            1
            for way in context.ways
            if surfaces.is_paved(way.tags)
            and any(way.tags.get(key) is not None for key in singletrack.SCALE_KEYS)
        )
        logger.info(
            "paved ways with an mtb rating, priced paved in the graph (the remap drops the "
            "rating): %d",
            paved_rated,
        )
        write_reports(
            context.work_dir,
            {
                MILITARY_REPORT_NAME: restricted_areas.military_report_csv(context.military_ways),
                SECURED_REPORT_NAME: restricted_areas.military_report_csv(
                    context.secured_ways, "facility"
                ),
                WORKS_REPORT_NAME: restricted_areas.military_report_csv(context.works_ways, "site"),
                GOLF_REPORT_NAME: restricted_areas.military_report_csv(context.golf_ways, "course"),
                TRACK_REPORT_NAME: restricted_areas.military_report_csv(
                    context.track_ways, "place"
                ),
                ATV_REPORT_NAME: restricted_areas.military_report_csv(context.atv_ways, "place"),
                NPS_REPORT_NAME: restricted_areas.military_report_csv(context.nps_ways, "unit"),
                WILDERNESS_REPORT_NAME: restricted_areas.military_report_csv(
                    context.wilderness_ways, "area"
                ),
            },
            "military-closure",
        )
        context.short_paths_hidden |= context.cemetery_ways
        context.short_paths_hidden |= restricted_areas.parking_ways(placed, areas["parking"])
        # Last, so a way hidden by its place neither anchors a short link nor
        # leaves the rest of a link mapped in pieces drawn as a stub.
        short_hidden = facility.short_paths_to_hide(
            (way.osm_id, way.tags, way.node_ids, way.coordinates)
            for way in context.ways
            if way.osm_id not in context.short_paths_hidden
        )
        # A count to compare across rebuilds: #1427 draws webs of short walks anywhere.
        logger.info("short paths hidden from the map: %d ways", len(short_hidden))
        context.short_paths_hidden |= short_hidden
        context.short_paths_declutter = short_hidden
        nobike = trail_closures.closures(
            context.ways,
            routes,
            areas[restricted_areas.PARK],
            military=military_closed,
            secured=secured_closed,
            reopened=context.bicycle_override_ways | context.trail_use_ways,
            works=works_closed,
            golf=golf_closed,
            tracks=track_closed,
            atv=atv_closed,
            nps=nps_closed,
            wilderness=wilderness_closed,
            state_wilderness=restricted_areas.state_wilderness_closed(context.wilderness_ways),
            behind_gates=gated_closed,
            beach_paths=context.beach_path_ids,
            business=business_sidewalks,
            banned=banned_sidewalks,
        )
        # New York's state parkways (9 NYCRR 415.5 and 397.3), where nothing else closes them.
        parkways = state_parkways.closed_ways(context.ways, context.bicycle_override_ways)
        for way_id in parkways:
            nobike.reasons.setdefault(way_id, state_parkways.NO_BICYCLE)
        logger.info("state parkways closed to bicycles: %d ways", len(parkways))
        context.no_bicycle = nobike.reasons
        write_bike_bans(placed, areas[restricted_areas.PARK])
        # Read for the last time: a region's parking lots alone are gigabytes.
        del placed, areas
        # MDOT SHA's "bicycle access is prohibited" (its LTS 5): closed and left off the
        # stress map, as the owner ruled 2026-10-19, after the rules above so a way they
        # close keeps their reason, and after the DC Review list, which is the District's.
        reference = context.require_reference()
        # What stops the build, raised together at the end of this stage; a few ways that broke
        # a rating rule are put right here instead (`pipeline.spot_fixes`), each before
        # anything reads it.
        failures = _Failures()

        def spot_fix(rows: Sequence[spot_fixes.SpotFix], problem: str | None) -> None:
            spot_fixes.add(context, *rows)
            if problem:
                failures.messages.append(problem)

        # A ban on the way's own ratings that the list of banned ways lost.
        missed = lts_sentinels.banned_now(context.stress_by_way) - context.agency_prohibited
        context.agency_prohibited = context.agency_prohibited | missed
        prohibited, prohibited_rows = agency_ratings.prohibited_closures(
            context.ways,
            context.agency_prohibited,
            nobike.reasons,
            context.bicycle_override_ways,
            bridge_legal={
                w for w, legal in getattr(reference, "bridge_bicycle_legal", {}).items() if legal
            },
        )
        nobike.reasons.update(prohibited)
        spot_fix(*spot_fixes.closed_bans(sorted(missed & prohibited.keys())))
        context.agency_prohibited_open = {
            row.way_id
            for row in prohibited_rows
            if row.outcome not in agency_ratings.CLOSED_OUTCOMES
        }
        logger.info(
            "agency prohibitions: %d ways closed to bicycles, %d listed for review",
            len(prohibited),
            len(prohibited_rows) - len(prohibited),
        )
        for highway, (count, miles) in agency_ratings.closed_by_class(prohibited_rows).items():
            logger.info("agency prohibitions: %s, %d ways, %.1f mi closed", highway, count, miles)
        banning = agency_ratings.prohibiting_records(
            getattr(reference, "agency_lts_ratings", None) or {}
        )
        if banning and not prohibited:
            logger.warning(
                "agency prohibitions: %d installed records prohibit bicycles (MDOT SHA's 5) "
                "but no way was closed by them: the ratings did not match, or something "
                "else already closes every one; check reports/%s",
                banning,
                agency_ratings.PROHIBITED_REPORT_NAME,
            )
        write_reports(
            context.work_dir,
            {
                agency_ratings.PROHIBITED_REPORT_NAME: agency_ratings.prohibited_report_csv(
                    prohibited_rows
                )
            },
            "agency-prohibited",
        )
        # After the agency prohibitions, so a link never leads onto a road they close.
        trail_closures.add_short_links(nobike, context.ways)
        context.short_links = nobike.short_links
        context.short_links_mtb = nobike.short_links_mtb
        trail_closures.add_sidewalk_rides(nobike, context.ways)
        walk_barred_sidewalks(nobike, context.ways, opened)
        trail_closures.add_station_links(
            nobike, context.ways, context.station_ways_in, context.ferry_docks
        )
        trail_closures.add_platform_walks(nobike, context.ways, context.platform_nodes)
        trail_closures.add_aisle_links(nobike, context.ways)
        context.aisle_links = nobike.aisle_links
        context.walk_bike = nobike.walk_bike
        context.tunnel_walks = nobike.tunnel_walks
        context.sidewalk_rides = nobike.sidewalk_rides
        # Before the sidewalks, which read the level of the road they run beside.
        spot_fix(
            *spot_fixes.fix_county_five(
                context.stress_by_way, lts_sentinels.county_five_now(context.stress_by_way)
            )
        )
        decided = decide_sidewalks(
            context.ways,
            context.stress_by_way,
            nobike.sidewalk_rides,
            nobike.sidewalk_links,
            closed=set(nobike.reasons),
        )
        nobike.sidewalk_rides = decided.rides
        roadless = decided.roadless
        context.sidewalk_rides = decided.rides
        context.sidewalk_sidepaths = decided.sidepaths
        context.sidewalk_last_resort = decided.last_resort
        context.sidewalk_links = decided.links
        context.no_public_traffic_sidewalks = decided.no_public_traffic
        context.calm_road_bike_sidewalks = decided.calm_road_bike
        context.sidewalk_sets = decided
        logger.info(
            "sidewalks a rater rates as side paths, priced as paths: %d ways",
            len(decided.sidepaths),
        )
        logger.info(
            "sidewalks of streets closed to public driving priced as paths: %d ways",
            len(decided.no_public_traffic),
        )
        logger.info(
            "sidewalks beside a calm road (below LTS %d) priced as last resorts: %d ways",
            BUSY_ROAD_TIER,
            len(decided.calm),
        )
        logger.info(
            "sidewalks open to bicycles beside a calm road (below LTS %d) priced as "
            "sidewalks: %d ways",
            BUSY_ROAD_TIER,
            len(decided.calm_road_bike),
        )
        context.walk_links = nobike.walk_links
        context.platform_walks = nobike.platform_walks
        raise_ridden_sidewalks(
            context.stress_by_way, nobike.sidewalk_rides, context.sidewalk_last_resort
        )
        # And the sidewalks beside calm roads only, untagged (last resorts) or open to
        # bicycles, rated as the graph now prices them whatever a row says, so the rated
        # meters that rank routes agree with the price.
        raise_ridden_sidewalks(context.stress_by_way, decided.calm, decided.calm, over_rows=True)
        raise_ridden_sidewalks(
            context.stress_by_way, context.calm_road_bike_sidewalks, over_rows=True
        )
        context.destination_only = nobike.destination_only
        # A walked short link of the mountain-bike class stays on that layer, as it was.
        context.mtb_only = nobike.mtb_only() | nobike.short_links_mtb
        context.cbd_sidewalks = {
            w for w, r in nobike.reasons.items() if r in BARRED_SIDEWALK_REASONS
        }
        # Last, once every rule that closes a way or hides it has run: a sidewalk run
        # that is the only link between two drawn trails is drawn (owner report
        # 2026-11-15, the side path along Saint Elizabeths Rd SE).
        context.trail_link_sidewalks = facility.trail_link_sidewalks(
            ((way.osm_id, way.tags, way.node_ids, way.coordinates) for way in context.ways),
            hidden=context.short_paths_hidden | set(nobike.reasons) | nobike.platform_walks,
        )
        logger.info(
            "sidewalk runs drawn as the only link between two trails: %d ways",
            len(context.trail_link_sidewalks),
        )
        # And a footway bicycles may ride that joins two streets, which the map would leave
        # out as a sidewalk or a short path (the owner, of the walk joining the two ends of
        # Briggs Road in Glenmont): a ridden link or connector, or an open path the
        # declutter alone hid; never one hidden by its place or closed.
        place_hidden = context.short_paths_hidden - context.short_paths_declutter
        # Sidewalks and crosswalks only where they are links or beside no road: a sidewalk
        # along a busy road, and a crosswalk, stay off the map.
        candidates = {
            way.osm_id
            for way in context.ways
            if (
                way.osm_id in nobike.sidewalk_links
                or way.osm_id in roadless
                or (
                    way.osm_id in context.short_paths_declutter and sidewalks.bicycle_open(way.tags)
                )
            )
            and (way.tags.get("footway") not in sidewalks.SIDEWALK_KINDS or way.osm_id in roadless)
        }
        context.street_links = sidewalks.street_links(
            [(way.osm_id, way.tags, way.node_ids) for way in context.ways],
            candidates
            - place_hidden
            - set(nobike.reasons)
            - nobike.platform_walks
            - nobike.walk_links,
        )
        logger.info(
            "footways drawn as links between two streets: %d ways", len(context.street_links)
        )
        context.singletracks = {w for w, r in nobike.reasons.items() if r == singletrack.NO_BICYCLE}
        context.drawn_singletracks = nobike.drawn_singletrack
        context.offroad_singletracks = nobike.offroad_singletrack
        # Closed on the Mountain Bike graph alone (`routemaker.mtbmode.closed_when_wet`).
        context.wet_closed = {
            way.osm_id for way in context.ways if mtbmode.closed_when_wet(way.tags)
        }
        car_free_for_good = 0
        kinds = facility_kinds(context.ways, context.class_tags_by_way, beside)
        for way, (own, shown, space, closed, off_road) in zip(context.ways, kinds, strict=True):
            context.facility_by_way[way.osm_id] = own
            if shown is not None:
                context.facility_shown_by_way[way.osm_id] = shown
            if space is not None:
                context.bike_space_by_way[way.osm_id] = space
            if closed:
                context.car_free_by_way[way.osm_id] = closed
            if (
                nobike.reasons.get(way.osm_id) in trail_closures.MTB_ONLY
                or way.osm_id in nobike.short_links_mtb
            ):
                # No path rail on a trail only a mountain bike rides (the mountain-bike
                # class, and the rated singletrack the layer now draws, 456).
                context.facility_by_way[way.osm_id] = facility.Facility.NONE.value
            if way.osm_id in context.platform_walks:
                # A station's walkway, walked: no path rail (`station_links.platform_walks`).
                context.facility_by_way[way.osm_id] = facility.Facility.NONE.value
                context.facility_shown_by_way.pop(way.osm_id, None)
            if car_free_tier_1(way, context.stress_by_way, off_road):
                car_free_for_good += 1
        # The roads' levels are final but for this: `car_free_tier_1` above is what left fire
        # roads below the rural floor on 2026-10-31.
        by_id = context.ways_by_id or {way.osm_id: way for way in context.ways}

        def rating_tags(way) -> Mapping[str, str]:
            return context.class_tags_by_way.get(way.osm_id, way.tags)

        below = lts_sentinels.rural_lts1_now(
            context.ways, context.stress_by_way, rating_tags, reference.urban_way_ids, drawn_road
        )
        spot_fix(
            *spot_fixes.fix_rural_floor(
                context.stress_by_way, below, {w: rating_tags(by_id[w]) for w in below}
            )
        )
        # A ban still open here was reopened after it closed: other sets were worked out from
        # that, so closing the way alone would not be clean. It stops the build.
        still_open = sorted(
            way_id
            for way_id in lts_sentinels.banned_now(context.stress_by_way)
            - context.agency_prohibited_open
            if access_reason_of(by_id[way_id]) is None and drawn_road(by_id[way_id], trails=True)
        )
        failures.messages.extend(lts_sentinels.rating_rule_problems([], [], still_open))
        # Last, once every street's level is final (`rate_side_paths`).
        context.side_streets, stepped = rate_side_paths(context.ways, context.stress_by_way)
        logger.info("side paths and protected lanes beside a busy road, rated from it: %d", stepped)
        estimated, rated_paths = street_estimates.side_paths(
            context.ways,
            context.stress_by_way,
            context.side_streets,
            context.class_tags_by_way,
            reference.urban_way_ids,
            context.stress_override_ways,
        )
        logger.info(
            "side paths no rater has read, given the trained model's level: %d; %d rated ones "
            "listed for it to learn from",
            estimated,
            len(rated_paths),
        )
        write_reports(
            context.work_dir,
            {street_estimates.RATED_PATHS: "".join(f"{json.dumps(p)}\n" for p in rated_paths)},
            "rated side paths",
        )
        logger.info(
            "contraflow-only facilities shown on the map where the rider with the traffic "
            "has none: %s",
            dict(sorted(Counter(context.facility_shown_by_way.values()).items())) or "none",
        )
        logger.info(
            "facility classes: %s; %d ways car-free at set times, %d car-free for good "
            "(tier 1), %d beside a road that maps its facility separately, %d downtown sidewalks "
            "barred to bicycles, %d singletrack ways avoided; no-bicycle reasons %s, %d "
            "walk-your-bike connectors kept (%d through a longer tunnel), %d footways ridden as "
            "a last resort (sidewalks, crosswalks, links), %d destination-only, "
            "%d parking aisles routed as links where a trail ends, %d walkways at rail platforms "
            "walked, %d short links reopened (%d of them walked)",
            dict(sorted(Counter(context.facility_by_way.values()).items())),
            len(context.car_free_by_way),
            car_free_for_good,
            len(beside),
            len(context.cbd_sidewalks),
            len(context.singletracks),
            dict(sorted(nobike.counts().items())),
            len(nobike.walk_bike),
            len(nobike.tunnel_walks),
            len(nobike.sidewalk_rides),
            len(nobike.destination_only),
            len(nobike.aisle_links),
            len(nobike.platform_walks),
            len(nobike.short_links),
            sum(nobike.short_links.values()),
        )
        failures.check(assert_closure_rules, context)
        write_spot_fixes()
        failures.raise_if_any()

    def drawn_road(way, trails: bool = False) -> bool:
        """Whether the segment table will hold the way as a road or an alley, and, but with
        `trails`, not as a trail-class way."""
        ids = context.require_reference().sidepath_bridge_ids
        if not trails and variants.is_trail_class(way.tags, way.osm_id, ids):
            return False
        return map_class_of(way.osm_id, way.tags) in (
            facility.MapClass.ROAD,
            facility.MapClass.ALLEY,
        )

    def access_reason_of(way) -> str | None:
        """Why a bicycle may not use the way, or why an override reopened it, for the map's
        road panel (OWNER-DECISIONS 441a); the router says whether it may."""
        return facility.bike_access_reason(
            way.tags,
            no_bicycle=context.no_bicycle.get(way.osm_id),
            overridden=way.osm_id in context.bicycle_override_ways,
            side_path=way.osm_id in context.use_sidepath_paths,
        )

    def write_spot_fixes() -> None:
        write_reports(
            context.work_dir,
            {spot_fixes.REPORT_NAME: spot_fixes.report_csv(context.spot_fixes)},
            "spot fixes",
        )

    @stage_timing.step
    def write_bike_bans(placed, parks) -> None:
        """`dc-bike-bans.csv`, the ways in the District a bicycle is kept off, for
        Review's "DC no-bike ways" queue (`routemaker.bike_bans`; the owner, 2026-10-17)."""
        dc = bike_bans.dc_polygons()
        # The park outlines are the slow test, so only the ways it can decide are asked.
        ask = bike_bans.park_decides(context.ways, context.no_bicycle, dc)
        in_park = restricted_areas.ways_inside(
            (row for row in placed if row[0] in ask), parks, lambda tags: True
        )
        listed = []
        for way in context.ways:
            why = bike_bans.reason(
                way.tags, context.no_bicycle.get(way.osm_id), way.osm_id in in_park
            )
            if why is None or not bike_bans.inside(way.coordinates, dc):
                continue
            listed.append(
                bike_bans.Listed(
                    way.osm_id,
                    way.tags.get("highway", ""),
                    way.tags.get("name", ""),
                    facility._length_m(way.coordinates),
                    why,
                )
            )
        write_reports(
            context.work_dir,
            {bike_bans.REPORT_NAME: bike_bans.report_csv(listed)},
            "DC no-bike ways",
        )
        logger.info(
            "DC no-bike ways listed for Review: %d ways, %s",
            len(listed),
            dict(sorted(Counter(row.reason for row in listed).items())) or "none",
        )

    def routing_tags(way: extract.Way, variant: variants.Variant) -> dict[str, str]:
        """The way's tags for a variant to build from: its working tags
        (the source's, with the approved access overrides) and, where the
        District's record set its direction, that direction (OWNER-DECISIONS
        216, `routing_tags_by_way`), but for a two-way record over an OSM
        one-way on the no-trail graph, which stays one-way (item 246,
        `variants.routing_for`). An approved override that wrote one of
        the same keys is the reviewed value and stands; the no-trail graph's
        closure still runs after this (`variants.inject`, item 219)."""
        routed = context.routing_tags_by_way.get(way.osm_id)
        if routed:
            routed = variants.routing_for(variant, way.tags, routed)
        if not routed:
            return way.tags
        overridden = sorted(key for key in routed if way.tags.get(key) != way.source_tags.get(key))
        if overridden:
            # The reviewed row speaks for the reverse direction, so only the
            # direction itself is taken from the record: the closure's
            # `oneway:bicycle=yes` beside an approved `bicycle:backward=yes`
            # makes upstream close the with-flow direction instead.
            logger.info(
                "way %s: an approved override set %s, so the District's direction record "
                "sets only the way's one-way",
                way.osm_id,
                ", ".join(overridden),
            )
            routed = {
                key: routed[key] for key in ("oneway",) if key in routed and key not in overridden
            }
        return {**way.tags, **routed}

    def hazard_inputs() -> tuple[set[int], dict]:
        """The roads the street rails lie along and the reviewed list's ways (v0.10.0's
        hazards; `pipeline.hazard_layer`), worked out once for the graph and the segments."""
        if context.hazard_inputs is None:
            trail_ids = frozenset(w.osm_id for w in context.ways if variants.is_trail_class(w.tags))
            context.hazard_inputs = (
                hazard_layer.rail_ways(context.ways, context.street_rails, trail_ids),
                hazard_layer.listed_by_way(context.ways, hazards.load()),
            )
        return context.hazard_inputs

    def signal_marks() -> dict[int, dict[str, str]]:
        """The nodes the rebuild marks as signals, for the graphs and the offline junctions
        (`offline_junctions.read_signs`), worked out once."""
        if context.signal_marks is not None:
            return context.signal_marks
        reference = context.require_reference()
        # FOLLOWUP-SIGNAL-DERIVE: the nodes where a crossing way tagged as
        # signalised meets a road, marked so the transform makes them signals
        # (`pipeline.signals`). Every variant: the signal stands on the road
        # whether or not the variant keeps the trail that crosses it.
        signal_tags = signals.node_tags(signals.signal_nodes(context.ways))
        logger.info(
            "%d signalised trail crossings marked from their crossing ways", len(signal_tags)
        )
        # And the junctions at an agency's signal that OSM does not map as one
        # (`pipeline.agency_signals`; DC data beats OSM, the owner 2026-10-11).
        if reference.agency_signal_list:
            osm_signals = agency_signals.read_osm_signals(
                context.source_pbf, agency_signals.bounds(reference.agency_signal_list)
            )
            matched = agency_signals.match(reference.agency_signal_list, context.ways, osm_signals)
            logger.info(
                "agency signals: %s; %d nodes marked",
                agency_signals.summary(matched),
                len(matched.nodes),
            )
            for node, tags in agency_signals.node_tags(matched.nodes).items():
                signal_tags[node] = {**signal_tags.get(node, {}), **tags}
            write_reports(
                context.work_dir,
                {AGENCY_SIGNALS_REPORT_NAME: agency_signals.report_csv(matched)},
                "agency signals",
            )
        context.signal_marks = signal_tags
        return signal_tags

    def inject_tags() -> None:
        reference = context.require_reference()
        context.work_dir.mkdir(parents=True, exist_ok=True)
        classify_facilities()
        save_context(checkpoint.FACILITIES)
        # The sidewalk decision each graph's tags read (`decide_sidewalks`); built from the
        # stored sets where a resumed rebuild has no decision kept.
        sidewalk_sets = context.sidewalk_sets or SidewalkSets(
            rides=context.sidewalk_rides,
            links=context.sidewalk_links,
            sidepaths=context.sidewalk_sidepaths,
            last_resort=context.sidewalk_last_resort,
            no_public_traffic=context.no_public_traffic_sidewalks,
            calm_road_bike=context.calm_road_bike_sidewalks,
        )
        signal_tags = signal_marks()

        # Review RL-5: the ways whose posted speed every variant's extract carries as an
        # explicit mph (`variants.with_speed_units`), so the change shows in the
        # before/after; their edge speeds rise about 1.6 times.
        logger.info(
            "posted speeds written as explicit mph in the extracts (a bare number or "
            "upper-case MPH, read as km/h by the router before): %d ways",
            sum(1 for way in context.ways if variants.with_speed_units(way.tags) is not way.tags),
        )
        # The e-bike graph's one rule, which the weekend graph lacks: a weekend e-bike ride is
        # planned on the weekend graph too (`presets.weekend_too`, the owner's round 3 "Yes",
        # 2026-11-08), and its route is answered as it is only while no way in the coverage
        # bars e-bikes (none on 2026-10-09). Logged so a rebuild says when that changes
        # (docs/DEVELOPMENT.md, "Weekend e-bike rides").
        ebike_barred = sum(
            1
            for way in context.ways
            if variants.bars_electric_bicycle(routing_tags(way, variants.Variant.EBIKE))
        )
        (logger.warning if ebike_barred else logger.info)(
            "ways barred to e-bikes (electric_bicycle=no), open to a weekend e-bike ride's "
            "weekend plan: %d",
            ebike_barred,
        )
        rail_roads, listed_hazards = hazard_inputs()
        # Worked out once for the eight variants rather than once in each: none of these
        # depends on the variant (a hazard and a winding trail are the way's own; the
        # border nodes go into a way's node list the same wherever the way is kept), and
        # each variant reads them exactly as it computed them before.
        hazard_ids = {
            way.osm_id
            for way in context.ways
            if hazard_layer.way_has_hazard(
                way, way.osm_id in rail_roads, listed_hazards.get(way.osm_id, ())
            )
        }
        winding_trails = {
            way.osm_id
            for way in context.ways
            if variants.is_trail_class(way.tags) and winding.is_winding(way.coordinates)
        }
        border_node_lists: dict[int, list[int]] = {}
        # The id every minted node must be above, read once from the one source.
        highest_source_node = (
            extract.highest_node_id(context.source_pbf)
            if any(context.border_nodes_by_way.values())
            else None
        )

        # One shared dict for every way whose changes are the same, across the eight
        # variants (`extract.TagSets`): the same extracts, a fraction of the memory in
        # this process, in each pickled argument and in each writer process.
        tag_sets = extract.TagSets()

        def write_variant(variant: variants.Variant, writes: extract.ExtractWriters) -> None:
            hazard_ways = 0
            per_way_tags: dict[int, extract.SharedTags] = {}
            node_lists: dict[int, list[int]] = {}
            dropped: set[int] = set()

            for way in context.ways:
                injected = variants.inject(
                    variant,
                    routing_tags(way, variant),
                    way.osm_id,
                    reference.sidepath_bridge_ids,
                    reference.mass_ride_only_bridge_ids,
                )
                if injected is None:
                    dropped.add(way.osm_id)
                    continue

                # Everything this rebuild has to say about the way's own OSM
                # tags, which the first version computed and then threw away -
                # so the e-bike extract was identical to the standard one and
                # an e-bike route could run where e-bikes are barred.
                #
                # Diffed against the tags the *source* carried, not against
                # `way.tags`. `write_extract` rebuilds every way's tags from
                # the source PBF and applies this mapping over them, so a key
                # that is not in here is the source's value whatever
                # `way.tags` says - and `way.tags` is the working copy the
                # override stage has already corrected. Against it an approved
                # `access` override diffed away against itself on every
                # variant: `apply_access` wrote `bicycle=yes`, `variants.inject`
                # handed back those same tags for STANDARD and NO_TRAIL, the
                # comparison found no change, and the graph was built exactly
                # as if the row had never been approved.
                #
                # Internal keys are dropped here rather than at the writer,
                # because this diff is the only thing that puts a key the
                # source did not carry into a variant extract. `_jurisdictions`
                # is an annotation for this process, not a tag for a PBF.
                changes = {
                    key: value
                    for key, value in injected.items()
                    if way.source_tags.get(key) != value
                    and not key.startswith(extract.INTERNAL_PREFIX)
                }

                if way.osm_id in context.tunnel_walks:
                    # A long walk through a tunnel takes a sidewalk's price, about twice a
                    # path's, so a way to ride round it wins: at a path's, slower rides took the
                    # tunnel under the Zoo over its 0.5 mi loop trail.
                    changes["footway"] = "sidewalk"

                stress = context.stress_by_way.get(way.osm_id)
                derived = {
                    "trail_class": variants.is_trail_class(
                        way.tags, way.osm_id, reference.sidepath_bridge_ids
                    )
                }
                # On every variant, not only the no-trail one: whether OSM's
                # `bicycle` tag bars a bridge's roadway outright is a legal
                # fact, true or false everywhere, and access is not a
                # request-time dial. `graph.lua` already reads this tag
                # (`derived.bridge_bicycle_legal`); this is the emitter it
                # never had. Ways the fixture has no opinion about are left
                # out, so OSM's own tagging stands.
                #
                # Withheld in two cases, because this tag is not just another
                # derived value: the transform writes the `bicycle` key from
                # it, so wherever it is emitted it is the last word on that
                # key, and something else has already had the first.
                legal = reference.bridge_bicycle_legal.get(way.osm_id)
                overruled = context.bicycle_override_directions.get(way.osm_id, frozenset())
                if overruled == overrides.BOTH_DIRECTIONS:
                    # An approved access override wrote a bicycle key onto this
                    # way for both directions. `bridge_may_be_granted` reads
                    # `access` and `vehicle` and never the bicycle keys -
                    # correctly, since a legality row is itself a correction to
                    # OSM's `bicycle` tagging - so with the tag emitted the
                    # checked-in fixture overwrote the reviewed row in whichever
                    # direction it ran:
                    # `bicycle=no` over a legality of true came back as
                    # `bicycle=yes`, and `bicycle=yes` over a legality of false
                    # was flattened to `no`. The override table is the plan's
                    # sole audited path for an access correction (PLAN:18, :28)
                    # and the fixture is a checked-in file, so the fixture is
                    # what gives way - on every variant, since the row is a
                    # legal fact and not a variant's opinion.
                    #
                    # Only where the row overruled it both ways. The fixture
                    # writes the plain `bicycle` key, and Valhalla's transform
                    # lets `bicycle:forward`/`bicycle:backward` override that
                    # one direction at a time, so a row writing one of them
                    # already wins its own direction with the tag emitted.
                    # Withheld there too, the fixture's grant was lost in the
                    # direction the row never mentioned: `bicycle:forward=no`
                    # on a bridge the fixture opens over OSM's `bicycle=no`
                    # served it barred both ways.
                    legal = None
                elif variant is variants.Variant.EBIKE and variants.bars_electric_bicycle(way.tags):
                    # The e-bike variant bars this way by writing `bicycle=no`
                    # (`variants.inject`), and a legality of true would be
                    # granted straight back over it by the transform. Declined
                    # here rather than in the Lua because this loop knows which
                    # variant it is building and the transform does not: one
                    # script serves all three extracts, so the guard it can
                    # write reads the `electric_bicycle` tag and therefore
                    # declines the grant on the standard and no-trail variants
                    # too, where no e-bike rule applies and the fixture's row
                    # should stand.
                    legal = None
                elif (
                    variant is not variants.Variant.NO_TRAIL
                    and way.osm_id in reference.mass_ride_only_bridge_ids
                ):
                    # The same reason, for the owner's mass-ride-only roadways
                    # (2026-09-26): `variants.inject` bars them on this variant,
                    # and the row's legality of true would be granted straight
                    # back over the bar by the transform. The no-trail variant
                    # keeps the roadway and keeps the legality with it.
                    legal = None
                if legal is not None:
                    derived["bridge_bicycle"] = legal
                if stress is not None:
                    derived["stress_tier"] = int(stress.tier)
                    # A half step (`rm:stress_half`, 461a): lua/routemaker_remap.lua
                    # `half_step_marks` prices it between its two levels.
                    if writers._half(stress):
                        derived["stress_half"] = True
                derived.update(
                    facility_derived(
                        variant, way.osm_id, context.facility_by_way, context.car_free_by_way
                    )
                )
                # DDOT's pavement band for the street (DC-PCI; lua/routemaker_remap.lua).
                pci = context.pci_by_way.get(way.osm_id)
                if pci is not None and pci.applied:
                    derived["pci"] = pci.applied
                # A reviewer's surface penalty (v0.7.0 surface overrides): the remap reads it
                # as a rougher surface, bounded so the edge stays ridable (`bounded_surface`).
                penalty = context.reviewer_surface_by_way.get(way.osm_id)
                if penalty is not None:
                    derived["reviewer_surface"] = penalty
                if way.osm_id in context.cemetery_ways:
                    # No cut-through: reached only from or to a point inside.
                    derived["cemetery"] = True
                if way.osm_id in context.campus_ways:
                    # No cut-through: reached only to or from a point on it.
                    derived["campus_grounds"] = True
                lit = lit_value(way.tags)
                if lit is not None:
                    derived["lit"] = lit
                # The off-road and Mountain Bike graphs keep the mountain-bike class and drawn
                # singletrack open (the off-road graph the singletrack since 2026-10-19), and
                # close a trail mapped closed when wet (slice 6; `trail_closures.graph_reason`).
                reason = trail_closures.graph_reason(
                    variant,
                    context.no_bicycle.get(way.osm_id),
                    way.osm_id,
                    context.drawn_singletracks,
                    context.wet_closed,
                    context.offroad_singletracks,
                )
                if reason is not None:
                    derived["no_bicycle"] = reason
                # An ATV trail kept open behind the rider's "ATV trails" switch, off by
                # default (the owner, 2026-12-24): lua/graph.lua makes it a toll edge, which
                # the router's `exclude_tolls` keeps a ride off (`trail_closures.atv_switched`).
                if trail_closures.atv_switched(variant, context.no_bicycle.get(way.osm_id), reason):
                    derived["atv"] = True
                if way.osm_id in context.destination_only:
                    derived["destination_only"] = zoo.DESTINATION_ONLY
                # A footway into a rail station or from a ferry (`routemaker.station_links`):
                # lua/routemaker_remap.lua opens it as `bicycle=dismount`, walk your bike.
                if way.osm_id in context.walk_links:
                    derived["walk_link"] = True
                # A walkway at a rail platform that `bicycle=yes` opens
                # (`routemaker.station_links.platform_walks`): walked too.
                if way.osm_id in context.platform_walks:
                    derived["platform_walk"] = True
                # A short dirt link the trail rules closed (`routemaker.short_links`): walked,
                # but for one of the mountain-bike class on the graphs that already rode it.
                if context.short_links.get(way.osm_id) and not (
                    way.osm_id in context.short_links_mtb
                    and variant in (variants.Variant.OFFROAD, variants.Variant.MTB)
                ):
                    derived["link_walk"] = True
                # A parking aisle or driveway where a trail ends (`routemaker.aisle_links`):
                # lua/routemaker_remap.lua routes it as a plain service road.
                if way.osm_id in context.aisle_links:
                    derived["aisle_link"] = True
                # A ridden sidewalk, priced by lua/routemaker_remap.lua (`sidewalk_way_derived`).
                derived.update(sidewalk_way_derived(variant, way.osm_id, sidewalk_sets))
                # A known hazard (v0.10.0; the owner, 2026-10-19: "Roads with hazards like
                # this should get a major penalty"): cobbles or rails anywhere on the way,
                # which lua/routemaker_remap.lua prices as LTS 4 without changing its rating.
                if way.osm_id in hazard_ids:
                    derived["hazard"] = True
                    hazard_ways += 1
                # The road-bike graph prices gravel, fine gravel and compacted as gravel
                # (`variants.PAVED_GRAPHS`, its weekend twin too;
                # `routemaker_remap.ROUGH_UNPAVED`); every other graph prices gravel as
                # packed gravel.
                if variant in variants.PAVED_GRAPHS and way.tags.get("surface") in (
                    "gravel",
                    "fine_gravel",
                    "compacted",
                ):
                    derived["rough_unpaved"] = True
                # And a winding trail like a busy street (`routemaker.winding`; the owner,
                # 2026-11-02: road bikes "stay away from trails with lots of direction
                # changes ... For instance Sligo Creek Trail").
                if variant in variants.PAVED_GRAPHS and way.osm_id in winding_trails:
                    derived["winding"] = True

                per_way_tags[way.osm_id] = tag_sets({**changes, **extract.derived_tags(derived)})

            nodes_for_variant = [
                node
                for way_id, nodes in context.border_nodes_by_way.items()
                if way_id not in dropped
                for node in nodes
            ]
            for way_id, nodes in context.border_nodes_by_way.items():
                if way_id in dropped:
                    continue
                if way_id not in border_node_lists:
                    border_node_lists[way_id] = borders.insert_nodes_into_way(
                        context.ways_by_id[way_id].node_ids, nodes
                    )
                node_lists[way_id] = border_node_lists[way_id]
            # The beach paths, cut to the tide line, and the accesses carried on to them.
            for way_id in context.beach_node_list_ways - dropped:
                node_lists.setdefault(way_id, list(context.ways_by_id[way_id].node_ids))

            logger.info("%s: ways priced for a known hazard: %d", variant.value, hazard_ways)
            logger.info(
                "%s: %d ways' extract tags, %d distinct sets so far",
                variant.value,
                len(per_way_tags),
                len(tag_sets),
            )
            # No U-turn round the end of a median, from one carriageway of a divided
            # road onto the other (`divided.median_uturns`; the owner, 2026-10-24,
            # Frederick Road at the Beltway: "Which wasn't possible"), as a restriction
            # the router keeps for bicycles. Read on the ways this variant keeps, so a
            # nose whose only way on it drops stays a dead end with its U-turn.
            restrictions = median_restrictions(
                [way for way in context.ways if way.osm_id not in dropped]
            )
            logger.info("%s: U-turns at median ends closed: %d", variant.value, len(restrictions))
            writes.submit(
                context.source_pbf,
                context.variant_pbf(variant),
                extract.WayTagTable(per_way_tags),
                [(n.node_id, n.lon, n.lat, n.tags) for n in nodes_for_variant],
                node_lists,
                drop_ways=dropped,
                node_tags=signal_tags,
                new_relations=restrictions,
                highest_source_node_id=highest_source_node,
            )

        # Timed here, in the rebuild's own process: with more than one writer each
        # `write_extract` runs in a spawned process, where no stage recorder is active,
        # so its own `@stage_timing.step` records nothing; this step covers every write.
        @stage_timing.step
        def write_variant_extracts() -> None:
            # Written side by side, up to REBUILD_EXTRACT_WRITERS at a time
            # (docs/OPERATIONS.md, "Variant extract writers"); each file is the same
            # whatever the number. The wait for them ends at the rebuild's deadline.
            with extract.ExtractWriters(
                _setting("REBUILD_EXTRACT_WRITERS"), deadline=context.deadline
            ) as writes:
                for variant in variants.Variant:
                    write_variant(variant, writes)

        write_variant_extracts()

    def graph_outputs(build_dir: Path, config: dict) -> dict[str, Path]:
        """What a finished graph is made of, by name relative to its directory: the
        tile archive and the two databases (named by the build config), the build
        log and the build config itself."""
        mjolnir = config["mjolnir"]
        named = {
            str(Path(mjolnir[key]).relative_to(build_dir)): Path(mjolnir[key])
            for key in ("tile_extract", "admin", "timezone")
        }
        named[checkpoint.BUILD_LOG] = build_dir / checkpoint.BUILD_LOG
        named[checkpoint.BUILD_CONFIG] = build_dir / checkpoint.BUILD_CONFIG
        return named

    def graph_lua_dirs(config: dict) -> list[Path]:
        """The Lua the build reads: the image's copy and, where this container has
        it, the directory the build config names (compose bind-mounts the working
        tree at /conf/lua)."""
        found = [Path(_setting("BASE_DIR")) / "lua"]
        named = Path(config["mjolnir"].get("graph_lua_name", "")).parent
        if named.is_dir() and named not in found:
            found.append(named)
        return found

    def build_tiles() -> None:
        # Each variant builds into its own dated directory through a config
        # derived from its serving config: valhalla_build_tiles has no
        # tile-directory option, so the directory has to come from the file,
        # and the serving config names the graph being served.
        #
        # The admin and timezone databases are built here too, into the same
        # dated directory, because the retargeted config is what names them and
        # nothing else ever writes there. Neither is a function of the variant:
        # the timezone database is a function of the world, and the admin
        # database is a function of the merged extract, which is one file every
        # variant's admin build was handed. So the first variant builds each of
        # them and the rest copy the file - one ~100 MB download and one parse
        # of the 1-2 GB merged PBF per rebuild, rather than one and three.
        #
        # A resumed attempt finds the graphs an earlier attempt of this job
        # finished: each has a manifest (written last) naming what it was built
        # from and what it produced. A graph whose manifest is valid and whose
        # inputs and outputs all still match is kept - including as the source
        # of the admin and timezone copies - and any other directory of this
        # build is partial or stale and is deleted and built again.
        #
        # With REBUILD_GRAPH_PARALLELISM above 1 the graphs that need building are
        # built that many at a time (`pipeline.graph_pool`). Every graph is checked
        # for reuse first, in variant order; the admin and timezone databases are
        # then built once, by the first graph to build, before any other starts, so
        # every other graph's `cp` reads a finished file and writes into its own
        # directory alone. Each graph keeps its own build config, commands, log and
        # manifest, and all of the bookkeeping happens in this thread. At 1 the
        # loop below runs as it always has.
        if context.merged_pbf is None:
            raise ReferenceDataMissing(
                "no merged extract to build admin data from; FETCH_EXTRACT produces it"
            )
        admin_source: Path | None = None
        # Fetched before the rebuild (a cloud box's, `tiles.TIMEZONE_CACHE`): every graph copies it.
        timezone_source: Path | None = tiles.cached_timezone_db(context.work_dir)
        concurrency = _setting("REBUILD_TILE_CONCURRENCY")
        parallelism = _setting("REBUILD_GRAPH_PARALLELISM")

        @dataclass
        class GraphPlan:
            variant: variants.Variant
            build_dir: Path
            fingerprint: dict | None
            outputs: dict[str, Path]
            fingerprint_hashing: float
            started: float = 0.0
            commands: list[list[str]] = field(default_factory=list)
            admin_db: Path | None = None
            timezone_db: Path | None = None
            logs: list[str] = field(default_factory=list)

        def check_graph(variant: variants.Variant) -> GraphPlan | None:
            """Fingerprint a graph and, on a resumed attempt, keep it if it is
            finished and still matches (None) or delete what is there."""
            nonlocal admin_source, timezone_source
            build_dir = tiles.build_dir(context.tiles_dir, variant, context.build_id)
            fingerprint: dict | None = None
            outputs: dict[str, Path] = {}
            fingerprint_hashing = 0.0
            if context.checkpoints:
                hashing_from = context.hasher.seconds
                try:
                    config_path, serving = tiles.build_config(
                        context.config_dir, context.tiles_dir, variant, context.build_id
                    )
                    outputs = graph_outputs(build_dir, serving)
                    fingerprint = checkpoint.graph_fingerprint(
                        variant_pbf=context.variant_pbf(variant),
                        merged_pbf=context.merged_pbf,
                        config=serving,
                        build_dir=build_dir,
                        lua_dirs=graph_lua_dirs(serving),
                        elevation_tiles=context.elevation_tiles,
                        hasher=context.hasher,
                    )
                except Exception:  # noqa: BLE001 - checkpoints are best effort
                    bookkeeping_failed(f"fingerprinting the {variant.value} graph")
                    fingerprint, outputs = None, {}
                fingerprint_hashing = context.hasher.seconds - hashing_from
            if context.resumed and build_dir.exists():
                problem = "there is no fingerprint to check it against"
                if fingerprint is not None:
                    try:
                        problem = checkpoint.graph_problem(
                            build_dir,
                            variant=variant,
                            build_id=context.build_id,
                            job_id=context.job_id,
                            run_key=context.run_key,
                            fingerprint=fingerprint,
                            outputs=outputs,
                            hasher=context.hasher,
                        )
                    except Exception as error:  # noqa: BLE001 - not usable means rebuild it
                        logger.exception("could not check the %s graph", variant.value)
                        problem = f"it could not be checked ({type(error).__name__}: {error})"
                if problem is None:
                    context.build_configs[variant] = config_path
                    context.build_logs[variant] = (build_dir / checkpoint.BUILD_LOG).read_text(
                        encoding="utf-8"
                    )
                    mjolnir = serving["mjolnir"]
                    admin_source = admin_source or Path(mjolnir["admin"])
                    timezone_source = timezone_source or Path(mjolnir["timezone"])
                    context.graphs_reused.append(variant.value)
                    logger.info("reusing the %s graph from build %s", variant.value, build_dir)
                    return None
                logger.warning(
                    "rebuilding the %s graph in %s: %s", variant.value, build_dir, problem
                )
                # `this_build` is the adopted manifest's build id, not the context's:
                # two sources that must agree before anything is deleted.
                checkpoint.remove_partial_graph(
                    context.tiles_dir,
                    variant,
                    context.build_id,
                    this_build=context.resumed_build_id,
                )
            return GraphPlan(variant, build_dir, fingerprint, outputs, fingerprint_hashing)

        def start_graph(plan: GraphPlan) -> None:
            """Write the graph's build config and name its commands."""
            variant = plan.variant
            plan.started = time.monotonic()
            config_path = tiles.write_build_config(
                context.config_dir,
                context.tiles_dir,
                variant,
                context.build_id,
                concurrency=concurrency,
            )
            context.build_configs[variant] = config_path
            mjolnir = json.loads(config_path.read_text())["mjolnir"]
            plan.admin_db = Path(mjolnir["admin"])
            plan.timezone_db = Path(mjolnir["timezone"])
            plan.commands = tiles.tile_build_commands(
                config_path,
                context.variant_pbf(variant),
                admin_pbf=context.merged_pbf,
                admin_db=plan.admin_db,
                timezone_db=plan.timezone_db,
                admin_source=admin_source,
                timezone_source=timezone_source,
            )

        def run_graph(plan: GraphPlan) -> GraphPlan:
            """Run the graph's commands not yet run (a pool worker, when parallel)."""
            for command in plan.commands[len(plan.logs) :]:
                graph_pool.raise_if_stopped()
                plan.logs.append(run(command).log)
            return plan

        def finish_graph(plan: GraphPlan, _: object = None) -> None:
            nonlocal admin_source, timezone_source
            variant = plan.variant
            # Kept per variant: the Lua-fallback and violation checks are asked
            # of each variant's own log, and one joined string would let the
            # first match answer for all three.
            context.build_logs[variant] = "\n".join(plan.logs)
            admin_source = admin_source or plan.admin_db
            timezone_source = timezone_source or plan.timezone_db
            context.graphs_built.append(variant.value)
            # The log is kept beside the graph whatever the checkpoint setting says:
            # a resumed attempt's VALIDATE_TILES reads a reused graph's log from it.
            # It is written once all of the graph's commands have succeeded, so a
            # graph whose build failed has none; that failure's output is in the
            # exception (the run row) and the rebuild's own log.
            log_path = plan.build_dir / checkpoint.BUILD_LOG
            try:
                log_path.write_text(context.build_logs[variant], encoding="utf-8")
            except OSError:
                bookkeeping_failed(f"writing the {variant.value} graph's build log")
            if context.checkpoints and plan.fingerprint is not None:
                # And the manifest is the last thing written: a graph without one
                # is, by definition, not finished.
                try:
                    if checkpoint.write_graph_manifest(
                        plan.build_dir,
                        variant=variant,
                        build_id=context.build_id,
                        job_id=context.job_id,
                        run_key=context.run_key,
                        fingerprint=plan.fingerprint,
                        outputs=plan.outputs,
                        concurrency_used=concurrency,
                        seconds=time.monotonic() - plan.started,
                        hasher=context.hasher,
                        hash_seconds=plan.fingerprint_hashing,
                    ):
                        context.checkpoints_written += 1
                except Exception:  # noqa: BLE001 - checkpoints are best effort
                    bookkeeping_failed(f"writing the {variant.value} graph's manifest")

        if parallelism <= 1:
            for variant in variants.Variant:
                plan = check_graph(variant)
                if plan is None:
                    continue
                start_graph(plan)
                finish_graph(run_graph(plan))
            return

        plans = [plan for plan in map(check_graph, variants.Variant) if plan is not None]
        if not plans:
            return
        first = plans[0]
        start_graph(first)
        if admin_source is None or timezone_source is None:
            # Nothing reused to copy from: the first graph builds the two shared
            # databases (its first two commands) before any other graph starts,
            # and every other graph copies them.
            admin_source = admin_source or first.admin_db
            timezone_source = timezone_source or first.timezone_db
            for command in first.commands[:2]:
                first.logs.append(run(command).log)
        for later in plans[1:]:
            start_graph(later)

        def run_in_pool(plan: GraphPlan) -> GraphPlan:
            # A graph's manifest times its build, not its wait for a free worker
            # (the first graph's time includes the shared databases it built).
            if not plan.logs:
                plan.started = time.monotonic()
            return run_graph(plan)

        order = list(variants.Variant)
        try:
            graph_pool.build_all(
                plans,
                run_in_pool,
                finish_graph,
                parallelism,
                name=lambda plan: plan.variant.value,
                deadline=context.deadline,
            )
        finally:
            # Finished in whatever order they ended; reported in variant order, as
            # a serial build would have.
            context.graphs_built.sort(key=lambda value: order.index(variants.Variant(value)))
            for held in (context.build_logs, context.build_configs):
                ordered = {v: held[v] for v in order if v in held}
                held.clear()
                held.update(ordered)

    def map_class_of(osm_id: int, tags: dict[str, str]) -> facility.MapClass:
        """The map's class for a way, agreeing with what routing does with it.

        A sidewalk the CBD rule (OWNER-DECISIONS 104) or a state's law bars to bicycles is a way
        a bicycle may not use, left to the base map like any other (89); a
        singletrack every ride type avoids (90, 91, 111) is not drawn as a
        trail the router will never send anyone down: it is drawn only on the
        mountain-bike trail layer, in its level's colour (454, 456; the tile's
        `mtb` keeps it out of every routable layer), where nothing but its rating
        closes it (`drawn_singletracks`), and is hidden otherwise. The paved trails
        the singletrack rule exempts stay trails on both.
        """
        if osm_id in context.cbd_sidewalks:
            return facility.MapClass.BARRED
        if osm_id in context.street_links:
            # A footway bicycles may ride joining two streets (`sidewalks.street_links`).
            return facility.MapClass.ROAD
        if osm_id in context.short_paths_hidden:
            return facility.MapClass.HIDDEN
        if osm_id in context.platform_walks:
            # A station's walkway, walked: not drawn as a bike path
            # (`routemaker.station_links.platform_walks`), as a station link is not.
            return facility.MapClass.BARRED
        if osm_id in context.singletracks and osm_id not in context.drawn_singletracks:
            return facility.MapClass.HIDDEN
        base = facility.map_class(tags)
        if base is facility.MapClass.HIDDEN and osm_id in context.trail_link_sidewalks:
            # A sidewalk run that is the only link between two drawn trails
            # (`facility.trail_link_sidewalks`): drawn, so the trail does not stop dead.
            base = facility.MapClass.ROAD
        reason = context.no_bicycle.get(osm_id)
        if (
            reason is not None
            and reason not in trail_closures.MTB_ONLY
            and base is facility.MapClass.ROAD
        ):
            # A trail the NO-BIKE-PATHS rules close (the Zoo's, a hiking path, a
            # private golf-cart path) is not drawn as a bike facility; the base
            # map shows it as it is (OWNER-DECISIONS 278, 290(b)). The
            # mountain-bike class stays, with the tile's `mtb` property, which
            # the map reads to draw it as not for routes (452a, superseding
            # 452's hiding and 290(b)'s faint drawing); a future MTB mode would
            # draw it as routable.
            return facility.MapClass.BARRED
        return base

    def dc_blocks_of(osm_id: int) -> tuple:
        """The District Roadway Block records a way lies along, for its Mass Ride
        width (OWNER-DECISIONS 404); none outside DC or where no block reached it."""
        facts = context.road_facts_by_way.get(osm_id)
        if facts is None or facts.agency != agency_roads.DC_AGENCY:
            return ()
        return facts.block_facts

    def volume_check_of(osm_id: int, stress) -> str | None:
        return volume_check(osm_id, stress, context)

    @stage_timing.step
    def estimate_traffic() -> None:
        """An estimate for each road no agency counted, for the road panel and the raters
        (`pipeline.traffic_estimates`). Here, after every level is set, so none can read it;
        and never a reason to fail."""
        reference = context.require_reference()
        context.volume_estimates = estimated_volumes(context, reference)
        street_estimates.with_traffic(
            context.ways,
            context.stress_by_way,
            context.class_tags_by_way,
            reference.urban_way_ids,
            reference.setting_by_way,
            context.volume_estimates,
        )

    def write_segments() -> None:
        """The segment rows from memory, then the steps that derive columns from the rows
        alone. A save point between them: the steps took over half of a build
        (150 of 293 minutes, 2026-12-23), and each finished one is kept too."""
        if context.resumed_from != checkpoint.SEGMENTS:
            write_segment_rows()
            save_segments()
        derive_from_segments()

    @stage_timing.step
    def write_segment_rows() -> None:
        from .schema import create_segment_indexes, schema_exists

        if not schema_exists(context.staging_schema):
            raise RuntimeError(
                f"{context.staging_schema} does not exist; FETCH_EXTRACT resets it and "
                "must have run first"
            )

        reference = context.require_reference()
        classify_facilities()
        estimate_traffic()
        dc_rules = massflow.DcRules(
            wide_lane_ft=_setting("MASS_RIDE_DC_WIDE_LANE_FT"),
            wide_lane_cap_ft=_setting("MASS_RIDE_DC_WIDE_LANE_CAP_FT"),
            verified_reversible_blocks=frozenset(
                _setting("MASS_RIDE_DC_VERIFIED_REVERSIBLE_BLOCKS")
            ),
            ended_reversible_streets=frozenset(_setting("MASS_RIDE_DC_ENDED_REVERSIBLE_STREETS")),
        )
        # The segment rows, streamed into the staging table as they are made (`SegmentWriter`):
        # never held whole.
        segments = writers.SegmentWriter(context.staging_schema)
        # Imported here: it needs Django's models, which the graph tools importing this module lack.
        from . import offline_junctions

        # The road network a phone searches with no signal (`pipeline.offline_network`), streamed in
        # batches.
        offline_ways = writers.OfflineWayWriter(context.staging_schema)
        # The public roads a bicycle may not ride: crossed all the same (`offline_junctions`).
        barred: list[tuple] = []
        # An unnamed cycleway or path beside a named street is that street's bike lane
        # (v0.7.0 "Go riding fixes" item 4), or the path or sidewalk beside it where
        # people on foot share it (`facility.sidepath_name`), for the route description
        # and the road panel.
        sidepath_names = (
            {osm_id: found.name for osm_id, found in context.side_streets.items()}
            if context.side_streets is not None
            else facility.side_street_names(
                [(way.osm_id, way.tags, way.coordinates) for way in context.ways]
            )
        )
        logger.info("unnamed bike ways named for the street beside them: %d", len(sidepath_names))
        # The crossings, paths and sidewalks whose signal is called with a push button
        # (`button_operated=yes` on the way or a node of it; the owner, 2026-11-08), for the
        # junction-delay model's beg buttons (`core.routing.button_ways`).
        button_ways = signals.button_ways(context.ways, context.button_nodes)
        logger.info("ways at a button-operated signal: %d", len(button_ways))
        # The scenic designations (v0.8.0), in words: written beside the tier, never read by
        # the classifier or the graph, so a scenic road keeps its stress and gets no bonus.
        scenic_text = scenic_layer.scenic_by_way(
            context.ways,
            scenic_layer.labels_by_way(
                context.ways,
                getattr(reference, "scenic_features", ()),
                getattr(reference, "scenic_labels", {}),
                frozenset(w.osm_id for w in context.ways if variants.is_trail_class(w.tags)),
            ),
            context.scenic_routes,
        )
        logger.info(
            "scenic ways (designated, covered bridges, scenic routes): %d", len(scenic_text)
        )
        # The known hazards (v0.10.0): cobbles and rails, from the tags, the street rails
        # and the reviewed list, and a trail shared with ATVs (`restricted_areas.atv_trail`,
        # the owner, 2026-12-24), for the road panel and the route's hazard marks.
        rail_roads, listed_hazards = hazard_inputs()
        hazard_ways = 0
        for way in context.ways:
            stress = context.stress_by_way[way.osm_id]
            trail = variants.is_trail_class(way.tags, way.osm_id, reference.sidepath_bridge_ids)
            on_rails = way.osm_id in rail_roads
            way_listed = listed_hazards.get(way.osm_id, ())
            # A mountain-bike trail never qualifies as a long trail (OWNER-DECISIONS
            # 378): it has no route level and no name to chain a run by. A way on a
            # national bicycle route is never one (the C&O towpath, 2026-10-09).
            mountain_bike = trail_routes.is_mountain_bike(
                way.osm_id in context.mountain_bike_ways,
                way.tags,
                way.osm_id in context.national_route_ways,
            )
            way_facility = context.facility_by_way.get(way.osm_id, "none")
            car_free_when = sorted(context.car_free_by_way.get(way.osm_id, ()))
            # Only a way the zoomed-out map draws is named for a run or judged as
            # a bridge (operations review N-2: a street's name is never read).
            zoomed_out_trail = trail_routes.is_zoomed_out_trail(way_facility, trail, car_free_when)
            long_trail = not mountain_bike and zoomed_out_trail
            way_map_class = map_class_of(way.osm_id, way.tags).value
            # The z12-13 ride layer (OWNER-DECISIONS 391): a path or an LTS 1 street
            # that can be in a long enough run; its length is derived after the rows
            # are written (`trail_routes.derive_calm_runs`), from 0 here.
            calm_candidate = trail_routes.is_calm_candidate(
                zoomed_out_trail=zoomed_out_trail,
                mountain_bike=mountain_bike,
                mtb_only=way.osm_id in context.mtb_only,
                is_trail_class=trail,
                stress_tier=int(stress.tier),
                map_class=way_map_class,
                stress_half=writers._half(stress),
            )
            access_reason = access_reason_of(way)
            # On a `bicycle=use_sidepath` road, the side path it asks riders to use, for
            # the road panel (review RL-1); on a trail, the street it runs beside.
            side_name = (
                context.use_sidepath_paths.get(way.osm_id)
                if way.osm_id in context.use_sidepath_paths
                else sidepath_names.get(way.osm_id)
            )
            offline = offline_network.offline_way(
                way.osm_id,
                way.tags,
                way.node_ids,
                way.located,
                way.coordinates,
                tier=int(stress.tier),
                half=writers._half(stress),
                access_reason=access_reason,
                walk_bike=way.osm_id in context.walk_bike,
                unpaved=inferred_unpaved(way.tags),
                mtb_only=way.osm_id in context.mtb_only,
                opened=way.osm_id in context.sidewalk_rides
                or way.osm_id in context.walk_links
                or way.osm_id in context.platform_walks
                or way.osm_id in context.destination_only
                or bool(context.short_links.get(way.osm_id)),
                # Drawn as concrete on the phone, as the route line draws it (`sidewalk`).
                sidewalk=offline_network.ridden_sidewalk(
                    stress.rule, getattr(stress, "adjustment", None) is not None, side_name
                ),
            )
            if offline is not None:
                offline_ways.add(offline)
            elif way_map_class == "barred" and not trail and len(way.located) > 1:
                barred.append(
                    (
                        way.osm_id,
                        [way.node_ids[i] for i in way.located],
                        way.coordinates,
                        way.tags.get("name"),
                    )
                )
            for ordinal, piece in extract.iter_segments(way):
                segments.add(
                    writers.segment_row(
                        way.osm_id,
                        ordinal,
                        piece,
                        stress,
                        sinuosity=sinuosity([Point(lon, lat) for lon, lat in piece]),
                        is_trail_class=trail,
                        is_unpaved=inferred_unpaved(way.tags),
                        is_rough=is_rough(way.tags),
                        lit=lit_value(way.tags),
                        facility=way_facility,
                        facility_shown=context.facility_shown_by_way.get(way.osm_id),
                        bike_space=context.bike_space_by_way.get(way.osm_id),
                        car_free_when=car_free_when,
                        map_class=way_map_class,
                        separate_bikeway=way.osm_id in context.separate_roads,
                        mtb_only=way.osm_id in context.mtb_only,
                        # The difficulty level the mountain-bike layer draws it in (456),
                        # on rated singletrack alone: a level means closed on every graph.
                        mtb_level=trail_closures.mtb_level(
                            context.no_bicycle.get(way.osm_id), way.tags
                        ),
                        # And its name, for the layer's label and the road panel (the
                        # owner, 2026-10-10).
                        mtb_name=singletrack.mtb_name(way.tags)
                        if way.osm_id in context.mtb_only
                        else None,
                        # Its surface, width and the like, which the road panel says when
                        # the trail is tapped (the owner, 2026-10-19).
                        trail_tags=trail_facts.facts(way.tags)
                        if way.osm_id in context.mtb_only
                        else None,
                        walk_bike=way.osm_id in context.walk_bike,
                        button_operated=way.osm_id in button_ways,
                        # The pavement survey for the road panel (DC-PCI), on a street
                        # the layer speaks for; shown even where OSM's reading routes.
                        **pavement.panel_columns(context.pci_by_way.get(way.osm_id)),
                        # DDOT's bus lane record and what OSM maps there (information only).
                        ddot_bus_lane=context.bus_lane_by_way.get(way.osm_id),
                        volume_estimate=context.volume_estimates.get(way.osm_id),
                        road_speed_mph=_smallint(getattr(stress, "speed_mph", None)),
                        road_default_speed_mph=_smallint(
                            getattr(stress, "default_speed_mph", None)
                        ),
                        road_urban=way.osm_id in reference.urban_way_ids,
                        **setting.panel_columns(reference.setting_by_way.get(way.osm_id)),
                        road_lanes=_smallint(getattr(stress, "lanes", None)),
                        volume_check=volume_check_of(way.osm_id, stress),
                        mass_usable_width_m=massflow.usable_width_rounded(
                            way.tags,
                            getattr(stress, "lanes", None),
                            dc_blocks_of(way.osm_id),
                            dc_rules,
                        ),
                        # The graph's direction, not item 109's relief reading: a
                        # divided road's carriageway is one-way here.
                        road_oneway=getattr(stress, "graph_oneway", None),
                        trail_name=trail_routes.way_name(
                            way.tags, context.route_names.get(way.osm_id)
                        )
                        if long_trail or calm_candidate
                        else None,
                        # The blaze its name label is drawn in (Stephen, 2026-12-21), where
                        # the map labels one: a named path, or a mountain-bike trail; and that
                        # of a way with no name, shown as "Unnamed Trail" (2026-12-22).
                        trail_blaze=trail_routes.way_blaze(
                            way.tags,
                            singletrack.mtb_name(way.tags)
                            if way.osm_id in context.mtb_only
                            else trail_routes.way_name(
                                way.tags, context.route_names.get(way.osm_id)
                            )
                            if trail and (long_trail or calm_candidate)
                            else None,
                            context.route_blazes.get(way.osm_id, ()),
                        ),
                        calm_run_m=0 if calm_candidate else None,
                        roadside=facility.roadside_start(
                            way.tags, way_facility, drawn_trail=trail and way_map_class == "road"
                        ),
                        trail_route=0 if mountain_bike else context.trail_routes.get(way.osm_id, 0),
                        trail_bridge=3
                        if long_trail and trail_routes.is_bridge_way(way.tags)
                        else 0,
                        bike_access_reason=access_reason,
                        sidepath_name=side_name,
                        scenic=scenic_text.get(way.osm_id),
                        hazard=hazard_layer.piece_hazard(
                            way.tags,
                            on_rails,
                            way_listed,
                            piece,
                            atv=restricted_areas.atv_trail(way.tags),
                        ),
                    )
                )
                hazard_ways += segments.last["hazard"] is not None
        logger.info("segments marked with a hazard (cobbles, rails, ATVs): %d", hazard_ways)
        segments.close()
        logger.info("ways in the offline road network: %d", offline_ways.close())
        logger.info(
            "roads closed to bicycles and signs for its junctions: %d, %d",
            *writers.write_offline_junctions(
                context.staging_schema,
                barred,
                offline_junctions.read_signs(context.source_pbf, signal_marks()),
            ),
        )
        # The indexes the staging table was created without (`reset_segment_schema`),
        # now that its rows are in, and before anything below updates or joins them.
        create_segment_indexes(context.staging_schema)
        logger.info(
            "slip roads (ramps) marked for the map: %d",
            writers.mark_links(
                context.staging_schema,
                (way.osm_id for way in context.ways if agency_roads.is_link(way.tags)),
            ),
        )
        logger.info(
            "sidewalk runs marked as the only link between trails: %d",
            writers.mark_trail_links(context.staging_schema, context.trail_link_sidewalks),
        )
        # The popular bike corridors (the owner, 2026-10-21): the corridors the owner named
        # here, from the ways; the steps after the save point put them in the table.
        major_ids, major_counts = major_corridors.way_ids(
            ((way.osm_id, way.tags, way.coordinates) for way in context.ways),
            context.route_names,
            sidepath_names,
            major_corridors.load(),
        )
        logger.info("major bike corridors (ways a corridor): %s", major_counts)
        context.derive_inputs = {"major": major_ids, "formula": formula_levels()}

    def formula_levels() -> dict[int, float]:
        """The formula's own level of each way an override row pins (`formula_by_way`)."""
        return {
            w: level_of(r)
            for w, r in context.formula_by_way.items()
            if getattr(r, "tier", None) is not None
        }

    def derive_from_segments() -> None:
        """The columns worked out from the segment rows alone, in order. Where the save point
        made a record of them, each is one transaction with its record (`checkpoint.run_step`),
        so a resumed attempt runs only the ones not finished. A step added here may read only
        the staging schema, the reference files and `derive_inputs`."""
        schema = context.staging_schema
        major = context.derive_inputs["major"]
        trips = context.reference_dir / bikeshare_corridors.FILE_NAME
        steps = {
            "named trail runs": lambda: trail_routes.derive_trail_runs(schema),
            "trail blazes carried along": lambda: trail_routes.derive_blazes(schema),
            "calm runs (paths, roads)": lambda: trail_routes.derive_calm_runs(schema),
            "trails beside a road": lambda: trail_routes.derive_roadside(schema),
            "major bike corridors, rows set": lambda: major_corridors.apply(schema, major),
            # The Capital Bikeshare model, which never lowers a named corridor.
            "Capital Bikeshare corridors": lambda: (
                bikeshare_corridors.derive(schema, trips) or "no trip counts installed"
            ),
            "popular corridors joined up and trimmed": lambda: bikeshare_corridors.tidy(
                schema, major
            ),
            "trails joined up for the zoomed-out map": lambda: bike_network.connect(schema),
            "bike network for the zoomed-out map (links, orphans, dead ends)": lambda: (
                bike_network.mark(schema)
            ),
            "main ways of the trail network (rows by zoom)": lambda: bike_network.mark_main(schema),
            "commuter streets, rows raised": lambda: commuter_streets.show(schema),
            "zoomed-out stray bits left out (rows by zoom)": lambda: bike_network.mark_strays(
                schema
            ),
            "stray bits left out at zoom 12-13 (rows by zoom)": lambda: (
                bike_network.mark_street_strays(schema)
            ),
        }
        recorded = checkpoint.has_step_table(schema)
        for name, work in steps.items():
            result = checkpoint.run_step(schema, name, work) if recorded else work()
            logger.info("%s: %s", name, result)
        levels = trail_routes.mtb_level_counts(schema)
        named, mountain_bike_ways = trail_routes.mtb_name_counts(schema)
        logger.info(
            "mountain-bike levels (ways, mi, mi drawn): %s; %d of %d mountain-bike ways named",
            {
                level: (ways, round(mi, 1), round(drawn, 1))
                for level, (ways, mi, drawn) in levels.items()
            },
            named,
            mountain_bike_ways,
        )

    def memory_checks(failures: _Failures) -> None:
        """The VALIDATE_SEGMENTS checks that read the in-memory classification beside the
        segment rows' levels, which nothing after the rows are written changes."""
        failures.check(
            assert_reference_lts4_street,
            context,
            _setting("REBUILD_SENTINEL_LTS4_STREET"),
            _setting("REBUILD_SENTINEL_LTS4_MIN_SHARE"),
            _setting("REBUILD_SENTINEL_LTS4_NORTH_OF_LAT"),
            _setting("REBUILD_SENTINEL_LTS4_NORTH_MIN_SHARE"),
        )
        failures.check(assert_owner_stretches, context, _setting("REBUILD_SENTINEL_STRETCHES"))
        failures.check(assert_rating_rules, context)

    def staging_checks(failures: _Failures | None = None) -> None:
        """The VALIDATE_SEGMENTS checks that read the staging schema alone, which is
        why a resumed attempt can run them again. Each runs even when an earlier one
        failed; the failures are raised together at the end."""
        own = failures is None
        if own:
            failures = _Failures()
        # Found again below: a resumed attempt may run these with other numbers.
        context.spot_fixes = [
            row for row in context.spot_fixes if row.check not in spot_fixes.STAGING_CHECKS
        ]
        listed: list[spot_fixes.SpotFix] = []
        try:
            failures.check(
                assert_mass_capacity,
                mass_capacity.capacity_summary(context.staging_schema),
                median_range=_setting("REBUILD_MASS_CAPACITY_MEDIAN_RANGE"),
            )
            sentinel_ways = tuple(_setting("REBUILD_SENTINEL_LONG_TRAIL_WAYS"))
            failures.check(
                assert_long_trails,
                trail_routes.long_trail_summary(
                    context.staging_schema, sentinel_ways, LONG_TRAIL_FLOOR_RUN_M
                ),
                sentinel_ways,
                chunks.floors_for(_setting("REBUILD_LONG_TRAIL_FLOORS"), chunks.WHOLE_MAP_KEY),
                listed,
            )

            calm_path_sentinels = tuple(_setting("REBUILD_SENTINEL_CALM_PATH_WAYS"))
            calm_street_sentinels = tuple(_setting("REBUILD_SENTINEL_CALM_STREET_WAYS"))
            failures.check(
                assert_calm_runs,
                trail_routes.calm_run_summary(
                    context.staging_schema,
                    (*calm_path_sentinels, *calm_street_sentinels),
                    CALM_PATH_RUN_M,
                    CALM_ROAD_RUN_M,
                ),
                calm_path_sentinels,
                calm_street_sentinels,
                chunks.floors_for(_setting("REBUILD_CALM_RUN_FLOORS"), chunks.WHOLE_MAP_KEY),
                listed,
            )
            failures.check(
                assert_known_roads,
                context.staging_schema,
                _setting("REBUILD_KNOWN_ROADS"),
                context.derive_inputs["formula"] if context.derive_inputs else formula_levels(),
                listed,
            )
        except Exception as error:
            if own and not isinstance(error, ValidationFailed):
                failures.note_on(error)
            raise
        finally:
            spot_fixes.add(context, *listed)
            write_spot_fixes()
        if own:
            failures.raise_if_any()

    def validate_segments() -> None:
        """Everything that needs no graph: the segment rows and the in-memory
        classification, checked before the hours of tile building rather than after.

        When it passes, the classification checkpoint is written (last, and only
        if the inputs are still what they were at the start).
        """
        if context.resumed_from == checkpoint.CLASSIFIED:
            # The context was never loaded, so only the checks that read the
            # staging schema can run, and only when their numbers have changed.
            if context.revalidate_staging:
                staging_checks()
                try:
                    refresh_validation_fingerprint()
                except Exception:  # noqa: BLE001 - checkpoints are best effort
                    bookkeeping_failed("recording the new validation numbers")
            else:
                write_spot_fixes()
            return
        failures = _Failures()
        try:
            if context.memory_failures is None:
                memory_checks(failures)
            else:
                failures.messages.extend(context.memory_failures)
            # The military, secured, works and Zoo rules are checked where their data is
            # made, at the end of the facility classes (`assert_closure_rules`), hours sooner.
            staging_checks(failures)
        except Exception as error:
            if not isinstance(error, ValidationFailed):
                failures.note_on(error)
            raise
        failures.raise_if_any()
        # Computed here, where the ways are, and held (and checkpointed) for
        # VALIDATE_TILES, which reads the graphs and needs no ways.
        if context.resumed_from != checkpoint.SEGMENTS:
            context.closure_probes = closure_probes(context)
        if context.checkpoints:
            try:
                write_classification_checkpoint()
            except Exception:  # noqa: BLE001 - checkpoints are best effort
                bookkeeping_failed("writing the classification checkpoint")
        # Whatever became of the later checkpoints, the graphs need the room.
        checkpoint.discard_save_points(context.work_dir, checkpoint.before(checkpoint.SEGMENTS))
        if context.release_after_classification:
            context.release_classification()

    def write_classification_checkpoint() -> None:
        """Write the classification manifest: last, atomically, and only when what it
        would say is still true."""
        if context.start_fingerprint is None or context.merged_pbf is None:
            return
        name = checkpoint.CLASSIFIED
        measured = unmoved_fingerprint(name)
        files = variant_files() if measured is not None else None
        if files is None:
            return
        # The segments' save point keeps its token until this manifest replaces it: a new one
        # would leave neither usable if the machine went between the stamp and the manifest.
        earlier = checkpoint.read_save_point(context.work_dir, checkpoint.SEGMENTS) or {}
        token = (
            earlier["staging"]["token"]
            if earlier.get("build_id") == context.build_id
            else checkpoint.new_token()
        )
        staging = staging_facts(token)
        if staging is None:
            logger.warning("no classification checkpoint: no staging schema to describe")
            return
        # The token goes onto the schema first and the manifest second: the manifest
        # is the commit, and a token with no manifest beside it is inert.
        write_manifest(
            name,
            measured,
            {**files, **census_file()},
            staging,
            variant_pbfs={
                variant.value: {
                    key: files[context.variant_pbf(variant)][key] for key in ("size", "sha256")
                }
                for variant in variants.Variant
            },
            **results(),
        )

    def refresh_validation_fingerprint() -> None:
        """After the staging checks have passed against new numbers, record them, so
        the next attempt does not run them again."""
        manifest = checkpoint.read_classification(context.work_dir)
        if manifest is None or manifest.get("build_id") != context.build_id:
            return
        manifest["fingerprint"]["validation"] = measure_fingerprint(context.merged_pbf)[
            "validation"
        ]
        manifest["spot_fixes"] = spot_fixes.to_json(context.spot_fixes)
        checkpoint.atomic_write_json(checkpoint.classification_path(context.work_dir), manifest)

    def validate_tiles() -> None:
        if set(context.build_logs) != set(variants.Variant):
            raise ValidationFailed(
                "not every variant produced a build log, so there is nothing to check the "
                f"missing ones against: have {sorted(v.value for v in context.build_logs)}"
            )
        for variant, build_log in context.build_logs.items():
            build_config = context.build_configs.get(variant)
            if build_config is None:
                raise ValidationFailed(
                    f"the {variant.value} variant produced a build log and no build config, "
                    "so there is nothing to say which transform its build was told to load"
                )
            assert_lua_script_was_loaded(build_log, build_config, variant.value)
            assert_no_rule_violations(build_log, variant.value)
        assert_admin_and_timezone_databases_were_built(context.build_configs)
        assert_elevation_reached_the_tiles(sample_grade())
        assert_derived_tags_reached_the_tiles(sample_derived_tag(), DERIVED_SENTINEL_EXPECTED)
        weekend = sample_weekend_tag()
        if weekend != WEEKEND_SENTINEL_EXPECTED:
            raise ValidationFailed(
                f"the weekend graph reports {weekend!r} on Sligo Creek Parkway (way "
                f"{WEEKEND_SENTINEL_WAY_ID}), not {WEEKEND_SENTINEL_EXPECTED!r}: it was not "
                "derived as the weekend twin, so a weekend ride on it would not prefer the "
                "roads closed to cars"
            )
        paved_weekend = sample_paved_weekend_tag()
        if paved_weekend != WEEKEND_SENTINEL_EXPECTED:
            raise ValidationFailed(
                f"the paved-weekend graph reports {paved_weekend!r} on Sligo Creek Parkway (way "
                f"{WEEKEND_SENTINEL_WAY_ID}), not {WEEKEND_SENTINEL_EXPECTED!r}: it was not "
                "derived as the paved graph's weekend twin, so a weekend Road Bike ride on it "
                "would take the parkways closed to cars as roads"
            )
        assert_bicycle_closures_reached_the_tiles(sample_closures())

    def swap() -> None:
        # The classification checkpoint is deleted before the swap, never after: from
        # the first rename on, staging is the live schema and a resume into it would
        # be a resume into a promoted build. If the swap fails and undoes itself
        # completely - the one case where the staging schema is again exactly what
        # the manifest describes - the same manifest is put back, so the job's retry
        # re-runs VALIDATE_TILES and SWAP instead of the whole rebuild. It is
        # verified like any other on the way in. An undo that did not finish
        # (`SwapUndoIncomplete`), or a process that died, leaves it deleted.
        saved = checkpoint.read_classification(context.work_dir)
        checkpoint.discard_save_points(context.work_dir)
        try:
            # The derive steps' record is of no use to the served map.
            checkpoint.drop_step_table(context.staging_schema)
            context.swap_outcome = promotion.perform_swap(
                context.tiles_dir,
                context.build_id,
                context.upstreams,
                overrides_read_at=context.overrides_read_at,
                job_id=context.job_id,
            )
        except promotion.SwapUndoIncomplete:
            raise
        except Exception:
            if saved is not None and saved.get("build_id") == context.build_id:
                checkpoint.atomic_write_json(
                    checkpoint.classification_path(context.work_dir), saved
                )
            raise

    def reconcile_after_swap() -> None:
        # The no-signal squares (core.offline_packs), from the map now live. The map is live
        # whatever happens here, and the last squares stay listed (their manifest names the older
        # build), but a failure fails this stage once the drift report is written, so the build's
        # result names it. Before the drift report, so a failure there still leaves them built.
        from . import offline_packs  # as `offline_junctions`, which it reads

        not_built: Exception | None = None
        try:
            offline_packs.build_packs(
                _setting("SEGMENT_SCHEMA_LIVE"),
                Path(context.tiles_dir) / "offline-packs",
                context.build_id,
                deadline=context.deadline,
            )
        except Exception as error:  # noqa: BLE001 - raised below, after the drift report
            logger.exception("no-signal squares not built; the previous ones stay served")
            not_built = error
        context.drift_report = reconcile.drift_report(
            context.build_id,
            _setting("SEGMENT_SCHEMA_LIVE"),
            _setting("SEGMENT_SCHEMA_RETIRED"),
        )
        if not_built is not None:
            raise offline_packs.SquaresNotBuilt(
                f"no-signal squares not built ({type(not_built).__name__}: {not_built}); phones "
                "keep the last map's. Fix the cause, then run manage.py build_offline_packs, and "
                "manage.py predraw_stress_tiles, which this rebuild did not reach"
            ) from not_built

    order = list(Stage)

    def unless_resumed(stage: Stage, handler: Callable[[], None]) -> Callable[[], None]:
        """A stage a checkpoint stands in for. Whether this attempt resumes, and from which,
        is decided when FETCH_EXTRACT runs, after the stage list is fixed, so the stages are
        skipped here rather than named in `run_rebuild`'s `skip`."""

        @functools.wraps(handler)
        def maybe() -> None:
            last = LAST_STAGE_KEPT.get(context.resumed_from)
            if last is not None and order.index(stage) <= order.index(last):
                logger.info(
                    "%s: kept from the %s checkpoint", handler.__name__, context.resumed_from
                )
                return
            handler()

        return maybe

    handlers = {
        Stage.FETCH_EXTRACT: fetch_extract,
        Stage.LOAD_REFERENCE_DATA: unless_resumed(Stage.LOAD_REFERENCE_DATA, load_reference_data),
        Stage.ELEVATION: ensure_elevation,
        Stage.CONFLATE_VOLUME: unless_resumed(Stage.CONFLATE_VOLUME, conflate_volume),
        Stage.CLASSIFY_STRESS: unless_resumed(Stage.CLASSIFY_STRESS, classify_stress),
        Stage.TAG_JURISDICTIONS: unless_resumed(Stage.TAG_JURISDICTIONS, tag_jurisdictions),
        Stage.APPLY_OVERRIDES: unless_resumed(Stage.APPLY_OVERRIDES, apply_overrides),
        Stage.INSERT_BORDER_NODES: unless_resumed(Stage.INSERT_BORDER_NODES, insert_border_nodes),
        Stage.INJECT_TAGS: unless_resumed(Stage.INJECT_TAGS, inject_tags),
        Stage.WRITE_SEGMENTS: unless_resumed(Stage.WRITE_SEGMENTS, write_segments),
        Stage.VALIDATE_SEGMENTS: validate_segments,
        Stage.BUILD_TILES: build_tiles,
        Stage.VALIDATE_TILES: validate_tiles,
        Stage.SWAP: swap,
        Stage.RECONCILE: reconcile_after_swap,
    }
    # A stage added to the enum without a handler here is a rebuild that
    # raises on every fire. Asserted at construction, not at hour six.
    assert set(handlers) == set(Stage), set(Stage) - set(handlers)
    return handlers


def authorities_for(assignments, minimum_fraction: float) -> set[str]:
    """The authorities a way is tagged with: per layer, the largest share
    always, and any other that covers at least `minimum_fraction` of it."""
    by_layer: dict[str, list] = {}
    for assignment in assignments:
        by_layer.setdefault(assignment.layer, []).append(assignment)
    chosen: set[str] = set()
    for layer_assignments in by_layer.values():
        ranked = sorted(layer_assignments, key=lambda a: a.fraction, reverse=True)
        chosen.add(ranked[0].authority)
        chosen.update(a.authority for a in ranked[1:] if a.fraction >= minimum_fraction)
    return chosen


def _read_back(sample: Callable[[], _Read]) -> _Read:
    """Run one of the validation reads, with a refusal by the service told from
    a failure of the command.

    `valhalla_service` in one-shot mode answers a request it cannot satisfy by
    writing a `valhalla_exception_t` body to stdout and exiting 1 - "No suitable
    edges near location" is the one this pipeline will meet, because both
    sentinels are coordinates nobody has confirmed against a real extract. The
    exit status is all `_run_command` sees, so that arrived as `CommandFailed`,
    which is deliberately retryable, and the weekly job answered a sentinel that
    had moved by rebuilding every tile five times over.

    A refusal carrying an error code is terminal: the next attempt sends the
    same shape to the same graph. Everything else keeps the class it had - a
    mirror that dropped, a binary killed - because that is the failure a retry
    does fix.
    """
    try:
        return sample()
    except CommandFailed as failure:
        refusal = tiles.valhalla_exception(failure.output.stdout)
        if refusal is None:
            raise
        raise ValidationFailed(
            "valhalla_service refused a validation read of the built tiles: "
            f"error_code {refusal['error_code']}: {refusal.get('error', '(no message)')}. "
            "A refused request is answered no differently by a rebuilt graph, so this "
            "is not retried; the sentinel edges in settings are what to check first."
        ) from failure


def _least_grade_across_variants(context: RebuildContext, run) -> float:
    """Every variant's build must have baked elevation, so the check is the
    smallest grade any of them reports on the known steep edge."""
    steep = _setting("REBUILD_SENTINEL_STEEP_EDGE")
    grades = [
        _read_back(
            functools.partial(tiles.sample_grade, run, context.build_configs[variant], steep)
        )
        for variant in variants.Variant
        if variant in context.build_configs
    ]
    if len(grades) != len(variants.Variant):
        raise ValidationFailed("not every variant has a build config to read back")
    return min(grades)


def _standard_cycle_lane(context: RebuildContext, run) -> str | None:
    config_path = context.build_configs.get(variants.Variant.STANDARD)
    if config_path is None:
        raise ValidationFailed("the standard variant has no build config to read back")
    return _read_back(
        functools.partial(
            tiles.sample_cycle_lane,
            run,
            config_path,
            _setting("REBUILD_SENTINEL_DERIVED_EDGE"),
            DERIVED_SENTINEL_WAY_ID,
        )
    )


def _weekend_cycle_lane(
    context: RebuildContext, run, variant: variants.Variant = variants.Variant.WEEKEND
) -> str | None:
    config_path = context.build_configs.get(variant)
    if config_path is None:
        raise ValidationFailed(f"the {variant.value} variant has no build config to read back")
    return _read_back(
        functools.partial(
            tiles.sample_cycle_lane,
            run,
            config_path,
            _setting("REBUILD_SENTINEL_WEEKEND_EDGE"),
            WEEKEND_SENTINEL_WAY_ID,
        )
    )


def _closures_across_variants(context: RebuildContext, run) -> dict:
    """Read the gate's probes back from every variant's staged graph, after
    writing them where the post-swap probe will look for them."""
    held = getattr(context, "closure_probes", None)
    probes = held if held is not None else closure_probes(context)
    try:
        write_closure_reports(
            context.work_dir / DISCREPANCY_REPORT_DIR,
            probes,
            context.singletracks,
            getattr(context, "drawn_singletracks", None) or set(),
            getattr(context, "offroad_singletracks", None) or set(),
        )
    except OSError:
        logger.warning("bicycle-closure probe list not written", exc_info=True)
    readbacks = {}
    for variant in variants.Variant:
        config_path = context.build_configs.get(variant)
        if config_path is None:
            continue
        held = [
            probe
            for probe in probes
            if not (
                variant is variants.Variant.OFFROAD
                and trail_closures.offroad_graph_keeps(
                    probe.reason, probe.way_id, getattr(context, "offroad_singletracks", set())
                )
            )
            and not (
                variant is variants.Variant.MTB
                and trail_closures.mtb_graph_keeps(
                    probe.reason, probe.way_id, context.drawn_singletracks
                )
            )
        ]
        readbacks[variant] = _read_back(
            functools.partial(tiles.read_closures, run, config_path, held)
        )
    return readbacks


def _run_command(
    command: Sequence[str],
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    timeout: float | None = None,
) -> tiles.CommandOutput:
    """Run one of the pipeline's binaries, inside whatever time budget remains.

    The budget is the rebuild's own: a wedged valhalla_build_tiles is killed
    when the rebuild's deadline arrives rather than being left for the eight-day
    "nothing completed" alarm.

    The two streams come back separately. Returning `stdout + stderr` was a
    silent break of every validation read: valhalla_service in one-shot mode
    puts the response on stdout and its log on stderr
    (src/valhalla_service.cc:42-44), so the concatenation is JSON followed by
    log lines, and stderr is never empty - src/baldr/graphreader.cc:110 logs the
    loaded tile count and :121-159 warns twice about the traffic extract every
    generated config names and no deployment has. `sample_grade` is the first
    thing VALIDATE_TILES calls, so the rebuild died there every week and nothing could
    ever promote. See tiles.CommandOutput.

    A command that exits non-zero raises `CommandFailed` carrying the end of
    both streams, because `subprocess.run(check=True)` raises an error whose
    text is the argv and the exit status and whose captured output nothing was
    reading. See that class.
    """
    # Whether a timeout here would be the rebuild's budget running out, or only the
    # caller's own shorter limit on this one command (the closure gate's reads). The
    # worker retries the first kind when the attempt made progress (OWNER-DECISIONS
    # 459a) and never the second: a wedged read is not a slow rebuild.
    budget_bound = deadline is not None
    if deadline is not None:
        remaining = deadline - clock()
        if remaining <= 0:
            raise RebuildTimedOut(f"no time left to run {command[0]}")
        budget_bound = timeout is None or remaining <= timeout
        timeout = remaining if timeout is None else min(timeout, remaining)
    try:
        stops = graph_pool.current_signal()
        if stops is None:
            # `subprocess.run(capture_output=True, text=True, check=True)`, plus each
            # child's own peak memory for the stage timings.
            result = stage_timing.run(command, timeout=timeout)
        else:
            # In a graph build pool's worker the budget running out in another graph's
            # build must be able to kill this command (and its process group), so the
            # pool's own runner starts it; its child is a `MeasuredPopen` all the same,
            # recorded once reaped, so each parallel graph's peak memory is kept.
            result = _run_in_pool(stops, command, timeout)
    except subprocess.TimeoutExpired as error:
        error.budget_exhausted = budget_bound
        raise
    except subprocess.CalledProcessError as error:
        output = tiles.CommandOutput(error.stdout or "", error.stderr or "")
        failure = CommandFailed(command, error.returncode, output)
        # Logged as well as raised. The exception reaches an operator through
        # the job row and the alert, which is the right place for it and is not
        # where somebody reading the rebuild's own log at the moment it failed
        # is looking; and a handler that catches this - none does today - would
        # otherwise take the only copy of the diagnosis with it.
        logger.warning("%s", failure)
        raise failure from error
    return tiles.CommandOutput(result.stdout, result.stderr)


def _run_in_pool(
    stops: graph_pool.StopSignal, command: Sequence[str], timeout: float | None
) -> subprocess.CompletedProcess:
    """`graph_pool.stoppable_run` with a `stage_timing.MeasuredPopen` child, which is
    recorded into the stage timings once reaped, whatever the outcome (as
    `stage_timing.run` records it on the serial path)."""
    started: list[stage_timing.MeasuredPopen] = []

    def popen(*args, **kwargs) -> stage_timing.MeasuredPopen:
        process = stage_timing.MeasuredPopen(*args, **kwargs)
        started.append(process)
        return process

    begun = time.monotonic()
    try:
        return graph_pool.stoppable_run(
            stops,
            command,
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout,
            popen=popen,
        )
    finally:
        if started:
            stage_timing.record_command(command, started[0], time.monotonic() - begun)


def _has_state_rows() -> bool:
    """Whether `_state_at` can answer anything but None: with no state row in
    `jurisdiction` (empty on a fresh deployment, OPERATIONS) no vertex is in a
    state, so no way crosses a line and there is nothing to look up."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM jurisdiction WHERE layer = 'state' AND state IS NOT NULL)"
        )
        return bool(cursor.fetchone()[0])


def _states_at(points: Sequence[tuple[float, float]]) -> list[str | None]:
    """`_state_at` of each (lon, lat), in one query: the same predicate and the
    same lowest-id answer where two state rows contain a point."""
    from django.db import connection

    if not points:
        return []
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT DISTINCT ON (p.i) p.i, j.state
               FROM unnest(%s::float8[], %s::float8[]) WITH ORDINALITY AS p(lon, lat, i)
               JOIN jurisdiction AS j
                 ON j.layer = 'state' AND j.state IS NOT NULL
                AND ST_Contains(j.geometry, ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326))
               ORDER BY p.i, j.id""",
            [[lon for lon, _ in points], [lat for _, lat in points]],
        )
        found = dict(cursor.fetchall())
    return [found.get(i) for i in range(1, len(points) + 1)]


def _state_at(lon: float, lat: float) -> str | None:
    """Which state a coordinate is in.

    Restricted to the state layer and ordered, so the answer is deterministic.
    Querying every layer meant a park polygon lapping across the river could
    answer instead, and two rows could both contain the point with Postgres free
    to return either - which the bisection then called twenty-four times on the
    same stretch without necessarily converging.
    """
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT state FROM jurisdiction
               WHERE layer = 'state' AND state IS NOT NULL
                 AND ST_Contains(geometry, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
               ORDER BY id
               LIMIT 1""",
            [lon, lat],
        )
        row = cursor.fetchone()
    return row[0] if row else None
