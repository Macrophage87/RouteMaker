"""The rebuild's in-memory context (`pipeline.run.RebuildContext`) on disk, for the save
points before the segments are written (`pipeline.checkpoint`; the owner, 2026-12-24: "make
sure that we make these large builds spot capable, so we can redo if anything gets taken
back").

One gzip file of pickles, one after another. The ways and every other large mapping or list
go in chunks, each pickled on its own, because one pickle's memo of every object it has seen
would be gigabytes over a whole map. What a chunk's own memo cannot share with the next
chunk (a tag's strings, the snapshot ways with the same tags share) is shared again on
load, as `extract.WayCollector` shares it. Everything small goes in one pickle, so two
fields that hold the same object hold the same object afterwards.

A `Way` held by any field but `ways` is written as its id and read back as the way itself.

Unpickling runs code, so a file is read only once the caller has checked its sha256 and that
the code that wrote it is the code reading it (`checkpoint.save_point_problem`).
"""

from __future__ import annotations

import dataclasses
import gc
import gzip
import hashlib
import os
import pickle
from array import array
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime
from itertools import islice
from pathlib import Path

from . import checkpoint, extract, stage_timing

FORMAT = 1
PROTOCOL = 5
# gzip's fastest level: the disk and a copy to S3 are the slow parts, not the CPU.
LEVEL = 1
# Ways a chunk, and entries a chunk of any other large field: our defaults. Smaller holds less
# memory while saving; larger shares more between entries once loaded.
WAYS = 50_000
ENTRIES = 200_000

# Every `RebuildContext` field is in SAVED or NOT_SAVED (tests/test_context_store.py), and
# `save` refuses a context with a field in neither: a new field that was forgotten here would
# otherwise come back empty and give a different map.
SAVED = (
    "aadt_by_way",
    "aadt_raw_by_way",
    "agency_prohibited",
    "agency_prohibited_open",
    "aisle_links",
    "beach_node_list_ways",
    "beach_path_ids",
    "behind_gate_ways",
    "beside_separate",
    "bicycle_override_directions",
    "bicycle_override_ways",
    "bike_lanes_marked",
    "border_nodes_by_way",
    "bus_lane_by_way",
    "button_nodes",
    "calm_road_bike_sidewalks",
    "campus_ways",
    "capitol_ways",
    "car_free_by_way",
    "cbd_sidewalks",
    "cemetery_ways",
    "circle_park_ways",
    "class_tags_by_way",
    "corridor_report",
    "dc_report_rows",
    "destination_only",
    "drawn_singletracks",
    "facility_by_way",
    "facility_shown_by_way",
    "formula_by_way",
    "golf_ways",
    "hazard_inputs",
    "mall_ways",
    "military_through",
    "military_ways",
    "mountain_bike_ways",
    "mtb_only",
    "national_route_ways",
    "no_bicycle",
    "no_public_traffic_sidewalks",
    "nps_ways",
    "offroad_singletracks",
    "override_report",
    "overrides_read_at",
    "own_track",
    "pci_by_way",
    "platform_nodes",
    "platform_walks",
    "private_path_ways",
    "reference",
    "reviewer_surface_by_way",
    "road_attr_sources",
    "road_disagreements",
    "road_facts_by_way",
    "route_blazes",
    "route_names",
    "routing_tags_by_way",
    "scenic_routes",
    "secured_missing",
    "secured_through",
    "secured_ways",
    "separate_roads",
    "short_links",
    "short_links_mtb",
    "short_paths_declutter",
    "short_paths_hidden",
    "side_streets",
    "sidewalk_last_resort",
    "sidewalk_links",
    "sidewalk_rides",
    "sidewalk_sets",
    "sidewalk_sidepaths",
    "singletracks",
    "smoothing_report",
    "speed_corrected",
    "state_by_way",
    "station_ways_in",
    "street_links",
    "street_rails",
    "stress_by_way",
    "track_ways",
    "trail_link_sidewalks",
    "trail_routes",
    "trail_use_ways",
    "use_sidepath_paths",
    "volume_estimates",
    "walk_bike",
    "walk_links",
    "way_routes",
    "ways",
    "wet_closed",
    "wilderness_ways",
    "works_ways",
)

NOT_SAVED = frozenset(
    {
        # Given by the caller or the settings; those that change the map are in the
        # classification fingerprint, so they are what they were.
        "areas_by_name",
        "census_dir",
        "checked_in_crossings",
        "code_roots",
        "config_dir",
        "coverage_bbox",
        "coverage_polygon",
        "elevation_dir",
        "joined_areas",
        "joined_by_name",
        "joined_outlines",
        "min_volume_rows",
        "other_areas",
        "reference_dir",
        "require_agency_lts",
        "require_ncr_roads",
        "smooth_volume",
        "source_pbf",
        "staging_schema",
        "tiles_dir",
        "upstreams",
        "work_dir",
        # The attempt's own, not the map's.
        "checkpoints",
        "checkpoints_off",
        "checkpoints_written",
        "deadline",
        "graphs_built",
        "graphs_reused",
        "hasher",
        "job_id",
        "release_after_classification",
        "resume",
        "resume_note",
        "resume_refused",
        "resumed",
        "resumed_build_id",
        "resumed_from",
        "revalidate_staging",
        "run_key",
        # Set again on a resume: from the manifest, the disk, or the ways (`load`).
        "build_id",
        "merged_pbf",
        "start_fingerprint",
        "ways_by_id",
        # Made by the ELEVATION stage, which every attempt runs.
        "elevation_tiles",
        # Made after the last save point of this kind.
        "build_configs",
        "build_logs",
        "closure_probes",
        "derive_inputs",
        "disk_gate",
        "drift_report",
        "memory_failures",
        "override_summary",
        "swap_outcome",
    }
)


class ContextNotSaved(RuntimeError):
    """The context holds something this module does not know how to bring back."""


@contextmanager
def _no_cycle_collection() -> Iterator[None]:
    """Millions of small objects are made and none is garbage, so each pass of the cycle
    collector would only walk the whole map again."""
    was = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was:
            gc.enable()


def way_by_id(osm_id: int):
    """What a pickled `Way` names; `_Reader` answers it with the way itself."""
    raise ContextNotSaved(f"way {osm_id} was read outside a saved context")


class _Reader(pickle.Unpickler):
    def __init__(self, handle, ways: dict) -> None:
        super().__init__(handle)
        self._ways = ways

    def find_class(self, module: str, name: str):
        if name == "way_by_id" and module == __name__:
            return self._ways.__getitem__
        return super().find_class(module, name)


class _HashedFile:
    """A file being written, its size and sha256 counted as it goes. `room` is asked every
    64 MiB and raises to stop a save the disk has no room for."""

    STEP = 64 * 1024 * 1024

    def __init__(self, path: Path, room: Callable[[], None] | None) -> None:
        self._handle = open(path, "wb")
        self._digest = hashlib.sha256()
        self._room = room
        self._next = 0
        self.size = 0

    def write(self, data) -> int:
        if self._room is not None and self.size >= self._next:
            self._room()
            self._next = self.size + self.STEP
        self._digest.update(data)
        self.size += len(data)
        return self._handle.write(data)

    def flush(self) -> None:
        self._handle.flush()

    def commit(self) -> str:
        self._handle.flush()
        os.fsync(self._handle.fileno())
        return self._digest.hexdigest()

    def close(self) -> None:
        self._handle.close()


def _chunks(values: Iterable, size: int) -> Iterator[list]:
    values = iter(values)
    while chunk := list(islice(values, size)):
        yield chunk


def _way_rows(ways: Iterable[extract.Way]) -> list[tuple]:
    rows = []
    for way in ways:
        located = way.located
        whole = type(located) is list and located == list(range(len(way.node_ids)))
        same_source = list(way.source_tags.items()) == list(way.tags.items())
        rows.append(
            (
                way.osm_id,
                way.tags,
                array("q", way.node_ids) if type(way.node_ids) is list else way.node_ids,
                way.coordinates,
                None if whole else located,
                None if same_source else dict(way.source_tags),
                way.edited,
            )
        )
    return rows


class _WayBuilder:
    """Ways back from `_way_rows`, sharing what `extract.WayCollector` shares."""

    def __init__(self) -> None:
        self._strings: dict[str, str] = {}
        self._snapshots: dict[tuple, extract.SourceTags] = {}
        self._stamps: dict[tuple[datetime, object], datetime] = {}
        self._whole: dict[int, list[int]] = {}

    def __call__(self, row: tuple) -> extract.Way:
        osm_id, tags, node_ids, coordinates, located, source, edited = row
        share = self._strings.setdefault
        tags = {share(k, k): share(v, v) for k, v in tags.items()}
        if source is None:
            pairs = tuple(tags.items())
        else:
            pairs = tuple((share(k, k), share(v, v)) for k, v in source.items())
        snapshot = self._snapshots.get(pairs)
        if snapshot is None:
            snapshot = self._snapshots[pairs] = extract.SourceTags(pairs)
        if edited is not None:
            edited = self._stamps.setdefault((edited, edited.tzinfo), edited)
        if isinstance(node_ids, array):
            node_ids = node_ids.tolist()
        if located is None:
            located = self._whole.get(len(node_ids))
            if located is None:
                located = self._whole[len(node_ids)] = list(range(len(node_ids)))
        # Not through `Way(...)`, whose snapshot would be of the tags as they are now.
        way = extract.Way.__new__(extract.Way)
        way.osm_id = osm_id
        way.tags = tags
        way.node_ids = node_ids
        way.coordinates = coordinates
        way.located = located
        way.source_tags = snapshot
        way.edited = edited
        return way


def _fields(context) -> list[str]:
    names = [f.name for f in dataclasses.fields(context)]
    unknown = sorted(set(names) - set(SAVED) - NOT_SAVED)
    if unknown:
        raise ContextNotSaved(
            f"RebuildContext.{', '.join(unknown)}: neither saved nor listed as not saved "
            "(pipeline.context_store)"
        )
    return [name for name in SAVED if name != "ways"]


def _values(context) -> Iterator[tuple[str, object]]:
    """Each saved field but the ways, the reference data by its own fields."""
    for name in _fields(context):
        value = getattr(context, name)
        if name == "reference" and value is not None:
            for part in dataclasses.fields(value):
                yield f"reference.{part.name}", getattr(value, part.name)
        else:
            yield name, value


@stage_timing.step
def save(context, path: Path, room: Callable[[], None] | None = None) -> dict:
    """Write the context's SAVED fields to `path` (durable when this returns) and give its
    size, sha256 and mtime. An error leaves no `path`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    raw = _HashedFile(temporary, room)
    try:
        with _no_cycle_collection():
            with gzip.GzipFile(
                filename="", mode="wb", fileobj=raw, compresslevel=LEVEL, mtime=0
            ) as out:
                _write(context, out)
        digest = raw.commit()
        raw.close()
        os.replace(temporary, path)
        checkpoint.fsync_path(path.parent)
    except BaseException:
        raw.close()
        temporary.unlink(missing_ok=True)
        raise
    stat = path.stat()
    return {"size": stat.st_size, "sha256": digest, "mtime_ns": stat.st_mtime_ns}


def _write(context, out) -> None:
    def reference_to(way: extract.Way):
        if context.ways_by_id.get(way.osm_id) is not way:
            raise ContextNotSaved(f"way {way.osm_id} is held outside the rebuild's ways")
        return way_by_id, (way.osm_id,)

    def put(record) -> None:
        # A pickler each, so its memo goes with the record.
        pickler = pickle.Pickler(out, PROTOCOL)
        pickler.dispatch_table = {extract.Way: reference_to}
        pickler.dump(record)

    names = _fields(context)
    # The classifier's tags are dicts of their own. One that was the way's working dict would
    # come back as a copy, and a later stage's change to the way would miss it.
    for osm_id, tags in context.class_tags_by_way.items():
        way = context.ways_by_id.get(osm_id)
        if way is not None and way.tags is tags:
            raise ContextNotSaved(f"way {osm_id}'s class tags are its working tags")
    put(("context", FORMAT, names))
    for chunk in _chunks(context.ways, WAYS):
        put(("ways", _way_rows(chunk)))
    small = {}
    for name, value in _values(context):
        if type(value) in (dict, list, tuple) and len(value) > ENTRIES:
            kind = type(value).__name__
            put(("start", name, kind))
            for chunk in _chunks(value.items() if kind == "dict" else value, ENTRIES):
                put(("more", chunk))
        else:
            small[name] = value
    put(("small", small))
    put(("end", len(context.ways)))


@stage_timing.step
def load(context, path: Path) -> None:
    """Set `context`'s SAVED fields (and `ways_by_id`) from `path`. Nothing is set unless the
    whole file was read."""
    with _no_cycle_collection(), gzip.open(path, "rb") as handle:
        found = _read(handle)
    ways, by_id, values = found
    from .run import ReferenceData

    reference = {
        name.partition(".")[2]: values.pop(name)
        for name in list(values)
        if name.startswith("reference.")
    }
    if reference:
        values["reference"] = ReferenceData(**reference)
    missing = sorted(set(_fields(context)) - set(values))
    if missing:
        raise ContextNotSaved(f"{path} has no {', '.join(missing)}")
    context.ways = ways
    context.ways_by_id = by_id
    for name, value in values.items():
        setattr(context, name, value)


def _read(handle) -> tuple[list, dict, dict]:
    ways: list[extract.Way] = []
    by_id: dict[int, extract.Way] = {}
    values: dict[str, object] = {}
    build = _WayBuilder()

    def take() -> tuple:
        return _Reader(handle, by_id).load()

    header = take()
    if header[:2] != ("context", FORMAT):
        raise ContextNotSaved("not a saved context of this format")
    tuples = []
    open_field = None
    while (record := take())[0] != "end":
        kind = record[0]
        if kind == "ways":
            for row in record[1]:
                way = build(row)
                ways.append(way)
                by_id[way.osm_id] = way
        elif kind == "start":
            _, name, container = record
            open_field = values[name] = {} if container == "dict" else []
            if container == "tuple":
                tuples.append(name)
        elif kind == "more":
            if isinstance(open_field, dict):
                open_field.update(record[1])
            else:
                open_field.extend(record[1])
        elif kind == "small":
            values.update(record[1])
        else:
            raise ContextNotSaved(f"unknown record {kind!r}")
    for name in tuples:
        values[name] = tuple(values[name])
    if record[1] != len(ways):
        raise ContextNotSaved(f"{len(ways)} ways read, {record[1]} written")
    return ways, by_id, values
