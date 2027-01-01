"""Writing the pipeline's output into the staging schema.

Written with batched SQL rather than the ORM, because the segment table is
unmanaged and rebuilt whole each week: there is no model lifecycle to respect
and several million rows to insert. The segment rows go in with COPY
(`SegmentWriter`), streamed as the rebuild makes them.

Everything here targets a schema by name and never the live one, so a writer
cannot touch the schema currently being served. The swap is the only thing that
promotes staging, and it is a separate step for exactly that reason.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from django.db import connection

from routemaker.stress import StressResult

from . import stage_timing
from .schema import validate_schema_name

BATCH = 1_000


def _batched(rows: Sequence[tuple], size: int = BATCH) -> Iterable[Sequence[tuple]]:
    for start in range(0, len(rows), size):
        yield rows[start : start + size]


# The segment table's columns, in the order `_segment_values` gives them.
SEGMENT_COLUMNS = (
    "osm_way_id, ordinal, geometry, stress_tier, stress_rule, "
    "stress_assumed, volume_source, volume_aadt, volume_year, "
    "sinuosity, is_trail_class, is_unpaved, is_rough, lit, facility, "
    "car_free_when, map_class, separate_bikeway, "
    "mtb_only, walk_bike, road_speed_mph, road_lanes, road_oneway, "
    "road_default_speed_mph, road_urban, "
    "setting_people, setting_homes, setting_jobs, setting_sq_mi, "
    "stress_adjustment_id, stress_computed_tier, "
    "stress_adjustment_direction, stress_adjustment_category, "
    "stress_adjustment_note, stress_adjustment_display, attr_sources, "
    "trail_name, trail_route, trail_bridge, calm_run_m, roadside, "
    "stress_unsmoothed_tier, mass_usable_width_m, bike_access_reason, "
    "stress_half, mtb_level, mtb_name, stress_ratings, sidepath_name, "
    "scenic, hazard, "
    "facility_shown, trail_tags, stress_computed_half, button_operated, "
    "pavement_pci, pavement_surveyed, walkers, road_lanes_fewer, volume_check, ddot_bus_lane, "
    "trail_blaze, volume_estimate, bike_space, estimate_miss"
)


def write_segments(schema: str, rows: Iterable[dict]) -> int:
    """Insert segment rows into a staging schema.

    Each row carries the stress provenance alongside the tier, because a tier
    derived from assumed inputs and one derived from surveyed inputs are
    different claims, and the published derivative needs to know which segments
    a conditionally licensed source touched.

    Which it can now do, and could not while this docstring said it could:
    `volume_source` held the precedence *tier* the conflater ranks on, so every
    state layer wrote "state" and an MDOT SHA count was indistinguishable from a
    VDOT one in the one table the derivative is published from. It holds the
    publishing agency, and `volume_aadt` and `volume_year` the count and its
    vintage, so a query over this table can name the segments any one agency
    influenced, and the open data download (`routemaker.open_data`) leaves
    Maryland's counts out by that name.

    `rows` may be a generator: they are read one at a time and loaded in batches
    (`SegmentWriter`), so the region's rows are never held at once.
    """
    writer = SegmentWriter(schema)
    for row in rows:
        writer.add(row)
    return writer.close()


class SegmentWriter:
    """Streams segment rows (`segment_row`) into `{schema}.segment` with COPY, in batches, so
    the rebuild never holds the region's rows (build-speed audit, 2026-12-10). `add` each, in
    order, then `close`; returns the rows written.

    Rows go in in the order added, so `segment.id` (a bigserial) numbers them as the
    1,000-row INSERTs this replaces did, and each value reaches its column as it did: COPY
    reads the same text psycopg wrote into those INSERTs, through the column type's own
    input. A batch is copied only once it is whole, so a caller may write other tables
    (`OfflineWayWriter`) between `add`s on the same connection."""

    # Rows a COPY: our default (unmeasured). About 2.5 KB a row held while a batch fills.
    BATCH = 10_000

    def __init__(self, schema: str) -> None:
        validate_schema_name(schema)
        refuse_live_schema(schema)
        self.schema = schema
        self.pending: list[tuple] = []
        self.written = 0
        # The row last added, for a caller's own counts (the rebuild's hazard log line).
        self.last: dict | None = None

    def add(self, row: dict) -> None:
        values = _segment_values(row)
        self.pending.append(
            (
                *values[:2],
                # The INSERTs' ST_GeomFromText(wkt, 4326), as the column's own input reads it.
                "SRID=4326;" + values[2],
                *values[3:5],
                _json_list(values[5]),
                # The INSERTs wrote -0.0 as `-0.0`, a minus on the numeric 0.0, which
                # stored 0; COPY would keep the sign.
                *(0.0 if type(value) is float and value == 0.0 else value for value in values[6:]),
            )
        )
        self.last = row
        if len(self.pending) >= self.BATCH:
            self.flush()

    # Every COPY, summed into the stage (WRITE_SEGMENTS) as `writers.SegmentWriter.flush`:
    # the segment table's write, which `close` ends with.
    @stage_timing.step(quiet=True)
    def flush(self) -> None:
        if not self.pending:
            return
        # Django's own error classes, as the INSERTs raised (a CHECK broken is IntegrityError):
        # psycopg's `copy` is not wrapped by Django's cursor.
        with connection.cursor() as cursor, connection.wrap_database_errors:
            with cursor.copy(f"COPY {self.schema}.segment ({SEGMENT_COLUMNS}) FROM STDIN") as copy:
                for values in self.pending:
                    copy.write_row(values)
        self.written += len(self.pending)
        self.pending = []

    def close(self) -> int:
        self.flush()
        self.last = None
        return self.written


def _segment_values(row: dict) -> tuple:
    """One segment row's column values, in `SEGMENT_COLUMNS` order: the geometry as WKT and
    `stress_assumed` as a list, which the writer turns into the columns' text."""
    return (
        row["osm_way_id"],
        row["ordinal"],
        row["wkt"],
        int(row["stress"].tier),
        row["stress"].rule,
        list(row["stress"].assumed),
        row["stress"].volume_source,
        row["stress"].volume_aadt,
        row["stress"].volume_year,
        row.get("sinuosity"),
        row.get("is_trail_class", False),
        row.get("is_unpaved"),
        row.get("is_rough", False),
        row.get("lit"),
        row.get("facility", "none"),
        list(row.get("car_free_when", ())),
        row.get("map_class", "road"),
        row.get("separate_bikeway", False),
        row.get("mtb_only", False),
        row.get("walk_bike", False),
        row.get("road_speed_mph"),
        row.get("road_lanes"),
        row.get("road_oneway"),
        row.get("road_default_speed_mph"),
        row.get("road_urban"),
        row.get("setting_people"),
        row.get("setting_homes"),
        row.get("setting_jobs"),
        row.get("setting_sq_mi"),
        *_adjustment_columns(row["stress"]),
        _attr_sources_json(row["stress"]),
        row.get("trail_name"),
        row.get("trail_route", 0),
        row.get("trail_bridge", 0),
        row.get("calm_run_m"),
        row.get("roadside", False),
        _tier_or_none(getattr(row["stress"], "unsmoothed_tier", None)),
        row.get("mass_usable_width_m"),
        row.get("bike_access_reason"),
        _half(row["stress"]),
        row.get("mtb_level"),
        row.get("mtb_name"),
        _ratings_json(row["stress"]),
        row.get("sidepath_name"),
        row.get("scenic"),
        row.get("hazard"),
        row.get("facility_shown"),
        _json_or_none(row.get("trail_tags")),
        _computed_half(row["stress"]),
        row.get("button_operated", False),
        row.get("pavement_pci"),
        row.get("pavement_surveyed"),
        _walkers(row["stress"]),
        getattr(row["stress"], "lanes_fewer", None),
        row.get("volume_check"),
        _json_or_none(row.get("ddot_bus_lane")),
        row.get("trail_blaze"),
        _json_or_none(row.get("volume_estimate")),
        row.get("bike_space"),
        getattr(row["stress"], "estimate_miss", None),
    )


def _walkers(stress: StressResult) -> str | None:
    """The walker load a rater's row recorded on the way (`StressResult.walkers`, set also
    where a floor row left the way's own tier; else `StressAdjustment.walkers`), or None."""
    walkers = getattr(stress, "walkers", None)
    if walkers is not None:
        return walkers
    adjustment = getattr(stress, "adjustment", None)
    return getattr(adjustment, "walkers", None) if adjustment is not None else None


def _half(stress: StressResult) -> bool:
    """Whether an owner's override rated the way a half step (`StressAdjustment.half`).
    The level is public whatever the adjustment's visibility: only its reason is not."""
    adjustment = getattr(stress, "adjustment", None)
    if adjustment is not None:
        return bool(getattr(adjustment, "half", False))
    # An agency's half step (`routemaker.agency_lts`), where no owner row set it.
    return bool(getattr(stress, "half", False))


def _ratings_json(stress: StressResult) -> str | None:
    """Every rating held for the way, for the road panel (`segment.stress_ratings`):
    the classifier's tier and each agency's level, and which one set the way's
    tier (`used`: `owner`, `community`, `rural floor`, `formula`, or the agency). None where
    no agency rated the way, which the panel reads as the classifier's tier
    standing alone.

    An approved override row on the way is recorded as `override`, with whose
    rating it is (`agency_lts.adjustment_source`: the owner's own, a reviewed
    community rating, or an agency's loaded as a row, like Montgomery's LTS 5 of
    2026-10-01) and its level; it set the tier, so it is `used`."""
    import json

    from routemaker.agency_lts import (
        FORMULA_USED,
        MODEL_USED,
        PAINTED_LANE_REASON,
        PAINTED_LANE_USED,
        adjustment_source,
        chosen,
        set_aside,
        source_name,
    )
    from routemaker.stress import ESTIMATED_RULE, RURAL_FLOOR_RULE, SERVICE_ROAD_RULE

    ratings = getattr(stress, "agency_ratings", ())
    if not ratings:
        return None
    adjustment = getattr(stress, "adjustment", None)
    override = None
    if adjustment is not None:
        used = adjustment_source(adjustment.adjustment_id)
        override = {
            "source": used,
            "name": source_name(used),
            "level": int(adjustment.tier) + (0.5 if getattr(adjustment, "half", False) else 0),
        }
    elif RURAL_FLOOR_RULE in (stress.rule or ""):
        used = "rural floor"
    elif ESTIMATED_RULE in (stress.rule or ""):
        used = MODEL_USED
    elif SERVICE_ROAD_RULE in (stress.rule or ""):
        used = "service road"
    elif PAINTED_LANE_REASON in (stress.rule or ""):
        used = PAINTED_LANE_USED
    else:
        # A rating set aside (DDOT's 2020 layer where a bike facility is mapped) is not used:
        # the next agency's is, or the formula's where none is left.
        aside = set_aside(stress.rule)
        pick = chosen([r for r in ratings if r.agency not in aside])
        used = pick.agency if pick is not None else FORMULA_USED
    formula = getattr(stress, "formula_tier", None)
    held = {
        "formula": None if formula is None else int(formula),
        "formula_rule": getattr(stress, "formula_rule", None),
        "formula_half": getattr(stress, "formula_half", False) is True,
        "agencies": [
            {"agency": r.agency, "name": r.name, "level": r.level}
            | ({"read_as": r.read_as, "note": r.note} if r.read_as is not None else {})
            for r in ratings
        ],
        "used": used,
    }
    if override is not None:
        held["override"] = override
    return json.dumps(held)


def _tier_or_none(tier) -> int | None:
    return int(tier) if tier is not None else None


def _adjustment_columns(stress: StressResult) -> tuple:
    """The adjustment's columns: none, its id alone, or all of what a rider may
    read (`StressAdjustment.exposed`), so a hidden or unapproved note never
    reaches the served table."""
    adjustment = getattr(stress, "adjustment", None)
    if adjustment is None:
        return (None, None, None, None, None, None)
    exposed = adjustment.exposed()
    return (
        exposed["adjustment_id"],
        exposed.get("computed_tier"),
        exposed.get("direction"),
        exposed.get("category"),
        exposed.get("public_note"),
        exposed.get("display"),
    )


def _computed_half(stress: StressResult) -> bool | None:
    """Whether the level an adjustment replaced was a half step, where the row may say
    what it replaced (`stress_computed_tier`); None everywhere else."""
    adjustment = getattr(stress, "adjustment", None)
    if adjustment is None or "computed_tier" not in adjustment.exposed():
        return None
    return bool(getattr(adjustment, "computed_half", False))


def _attr_sources_json(stress: StressResult) -> str | None:
    """The input provenance as a JSON object, or None where no agency layer
    reached the way (`StressResult.attr_sources`)."""
    import json

    pairs = getattr(stress, "attr_sources", ())
    if not pairs:
        return None
    sources: dict[str, object] = {}
    for key, value in pairs:
        # `blocks` is the one repeated key: a way can lie along several.
        if key == "blocks":
            sources.setdefault("blocks", []).append(value)
        else:
            sources[key] = value
    return json.dumps(sources, sort_keys=True)


def _json_or_none(value: dict | None) -> str | None:
    """A dict as JSON for a jsonb column, or None (SQL null) for none."""
    import json

    return json.dumps(value, sort_keys=True) if value else None


def _json_list(values: Iterable[str]) -> str:
    import json

    return json.dumps(list(values))


class OfflineWayWriter:
    """Streams `pipeline.offline_network.OfflineWay`s into `{schema}.offline_way` in batches, so the
    rebuild never
    holds the region's ways twice (off-grid riding, 2026-11-12). `add` each, then `close`;
    returns the rows written."""

    BATCH = 5000

    def __init__(self, schema: str) -> None:
        validate_schema_name(schema)
        refuse_live_schema(schema)
        self.schema = schema
        self.pending: list = []
        self.written = 0

    def add(self, way) -> None:
        self.pending.append(way)
        if len(self.pending) >= self.BATCH:
            self.flush()

    def flush(self) -> None:
        if not self.pending:
            return
        with connection.cursor() as cursor:
            args = ",".join(
                cursor.mogrify(
                    "(%s,%s,ST_GeomFromText(%s,4326),%s,%s,%s,%s)",
                    (
                        way.osm_id,
                        list(way.node_ids),
                        "LINESTRING("
                        + ",".join(f"{lon} {lat}" for lon, lat in way.coordinates)
                        + ")",
                        way.level2,
                        way.flags,
                        way.direction,
                        way.name,
                    ),
                )
                for way in self.pending
            )
            cursor.execute(
                f"""INSERT INTO {self.schema}.offline_way
                    (osm_way_id, node_ids, geometry, level2, flags, direction, name)
                    VALUES {args} ON CONFLICT (osm_way_id) DO NOTHING"""
            )
            # Rows written, not offered: a way met twice (ON CONFLICT) is one row.
            self.written += max(cursor.rowcount, 0)
        self.pending = []

    def close(self) -> int:
        self.flush()
        return self.written


@stage_timing.step
def write_offline_places(schema: str, places: Sequence) -> int:
    """Write the named places a phone searches with no signal (`pipeline.offline_places`) into
    `{schema}.offline_place`, in batches; the rows written."""
    validate_schema_name(schema)
    refuse_live_schema(schema)
    written = 0
    with connection.cursor() as cursor:
        for start in range(0, len(places), 5000):
            batch = places[start : start + 5000]
            args = ",".join(
                cursor.mogrify(
                    "(%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                    (place.name, place.kind, place.lon, place.lat),
                )
                for place in batch
            )
            cursor.execute(
                f"INSERT INTO {schema}.offline_place (name, kind, geometry) VALUES {args}"
            )
            written += len(batch)
    return written


@stage_timing.step
def write_offline_junctions(schema: str, barred: Iterable, signs: Iterable) -> tuple[int, int]:
    """Write what the no-signal squares' junction prices need (`pipeline.offline_junctions`): the
    roads closed to bicycles (way id, node ids, points, name) and the nodes' signs (node id, lon,
    lat, `Sign`); the rows of each."""
    validate_schema_name(schema)
    refuse_live_schema(schema)
    counts = [0, 0]
    with connection.cursor() as cursor, connection.wrap_database_errors:
        with cursor.copy(
            f"COPY {schema}.offline_barred (osm_way_id, node_ids, geometry, name) FROM STDIN"
        ) as copy:
            for way_id, node_ids, points, name in barred:
                line = ",".join(f"{lon} {lat}" for lon, lat in points)
                copy.write_row((way_id, list(node_ids), f"SRID=4326;LINESTRING({line})", name))
                counts[0] += 1
        with cursor.copy(
            f"COPY {schema}.offline_sign (node_id, kind, direction, minor, geometry) FROM STDIN"
        ) as copy:
            for node, lon, lat, sign in signs:
                at = f"SRID=4326;POINT({lon} {lat})"
                copy.write_row((node, sign.kind, sign.direction, sign.minor, at))
                counts[1] += 1
    return counts[0], counts[1]


PLACE_COLUMNS = "name, kind, geometry"


def save_offline_places(schema: str, path: Path) -> None:
    """Copy `{schema}.offline_place`'s rows, in the order written, to a file
    `read_offline_places` reads back (a rebuild's save point)."""
    validate_schema_name(schema)
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection.cursor() as cursor, connection.wrap_database_errors, open(path, "wb") as out:
        with cursor.copy(
            f"COPY (SELECT {PLACE_COLUMNS} FROM {schema}.offline_place ORDER BY ctid) TO STDOUT"
        ) as copy:
            for data in copy:
                out.write(data)


def read_offline_places(schema: str, path: Path) -> None:
    validate_schema_name(schema)
    refuse_live_schema(schema)
    with connection.cursor() as cursor, connection.wrap_database_errors, open(path, "rb") as rows:
        with cursor.copy(f"COPY {schema}.offline_place ({PLACE_COLUMNS}) FROM STDIN") as copy:
            while data := rows.read(1 << 20):
                copy.write(data)


@stage_timing.step
def write_border_crossings(schema: str, nodes: Sequence) -> int:
    """Record what each synthetic border node means, into the staging schema.

    Valhalla keeps no custom node tags, so the two states a node separates live
    here and the application resolves crossing direction from this table. The
    table is written whole into the schema being built, because the node ids
    are reassigned each rebuild and are not persistent identity: the rows
    describe this build's graph and are promoted with it by the rename. The
    first version wrote them through the ORM into a managed table in public,
    which was the live table, five stages before the swap.
    """
    validate_schema_name(schema)
    refuse_live_schema(schema)

    written = 0
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {schema}.border_crossing")
        for batch in _batched(list(nodes)):
            args = ",".join(
                cursor.mogrify(
                    "(%s,ST_SetSRID(ST_MakePoint(%s,%s),4326),%s,%s,%s)",
                    (
                        node.node_id,
                        node.lon,
                        node.lat,
                        node.osm_way_id,
                        node.state_a,
                        node.state_b,
                    ),
                )
                for node in batch
            )
            cursor.execute(
                f"""INSERT INTO {schema}.border_crossing
                    (node_id, location, osm_way_id, state_a, state_b)
                    VALUES {args}"""
            )
            written += len(batch)
    return written


def refuse_live_schema(schema: str) -> None:
    """The one rule every writer shares: never the schema being served.

    Compared against the configured name, not the literal "live". With
    ROUTEMAKER_LIVE_SCHEMA set, the literal guarded a schema nothing was serving
    and let a writer into the one that was.
    """
    from django.conf import settings

    if schema == settings.SEGMENT_SCHEMA_LIVE:
        raise ValueError("writers never target the live schema; write to staging and swap")


def segment_row(
    way_id: int,
    ordinal: int,
    coordinates: Sequence[tuple[float, float]],
    stress: StressResult,
    **extra,
) -> dict:
    """Build one segment row from a piece of way geometry."""
    wkt = "LINESTRING(" + ",".join(f"{lon} {lat}" for lon, lat in coordinates) + ")"
    return {"osm_way_id": way_id, "ordinal": ordinal, "wkt": wkt, "stress": stress, **extra}


def mark_trail_links(schema: str, way_ids: Iterable[int]) -> int:
    """Mark the sidewalk runs that are the only link between two drawn trails (`trail_link`;
    `routemaker.facility.trail_link_sidewalks`), by their OSM way ids. Returns the rows marked."""
    validate_schema_name(schema)
    refuse_live_schema(schema)
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {schema}.segment SET trail_link = true WHERE osm_way_id = ANY(%s::bigint[])",
            [sorted(set(way_ids))],
        )
        return cursor.rowcount


def mark_links(schema: str, way_ids: Iterable[int]) -> int:
    """Mark the slip roads, on- and off-ramps (`road_link`; `routemaker.agency_roads.is_link`),
    by their OSM way ids. Returns the rows marked."""
    validate_schema_name(schema)
    refuse_live_schema(schema)
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {schema}.segment SET road_link = true WHERE osm_way_id = ANY(%s::bigint[])",
            [sorted(set(way_ids))],
        )
        return cursor.rowcount
