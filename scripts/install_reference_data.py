#!/usr/bin/env python3
"""Put the rebuild's reference data where `ReferenceData.load` reads it.

The weekly rebuild refuses to run without three files under
`<DATA_ROOT>/reference/`, because each one stood in for real data in an early
version and each produced a specific wrong map when empty:

    crossings.json     the Potomac and Anacostia crossings fixture, checked in
    urban-areas.json   OSM way ids inside a Census urban area
    volume.json        agency traffic counts, normalised to one AADT definition

Nothing populated the directory. The fixture was checked in and read by
nothing, and the other two had no producer at all. This installs the fixture
and, given the inputs, produces the other two:

    python scripts/install_reference_data.py --data-root /srv/routemaker/data \\
        --extract /srv/routemaker/data/extracts/source.osm.pbf \\
        --urban-areas tl_2024_us_uac20.geojson \\
        --volume vdot-aadt-2025.geojson --volume-source vdot --volume-year 2025 \\
            --aadt-property ADT \\
        --volume ddot-aadt-2024.geojson --volume-source ddot --volume-year 2024 \\
            --aadt-property AADT

(VDOT's export names its count `ADT`; without `--aadt-property ADT` it installs
0 Virginia count lines and still exits 0. docs/OPERATIONS.md, step 6.)

`--volume` and its companions repeat, and the lists are matched up in
order. The region has three count-publishing agencies and the conflation step
exists precisely to arbitrate between them on a road they both cover, so a
single-valued option could not express the input that makes the arbitration
mean anything: installing DDOT after VDOT overwrote the file and left one
agency, and the precedence rule had nothing to choose between.

People, homes and jobs within half a mile of every way go to `setting.json`,
optional, read by the rebuild for the road panel's Setting line, never by the
classifier (`routemaker.setting`). Both repeat, one file per state:

    --census-blocks tl_2020_11_tabblock20.zip   Census TIGER/Line 2020 blocks
    --lodes-wac dc_wac_S000_JT00_2023.csv.gz     LEHD LODES 8 jobs by block

(with --extract). Both are U.S. Census Bureau products, public domain.

Census county polygons go to `counties.geojson`, optional, read only by the cloud
import's stress change report (`core.stress_changes`: totals by county), and
filtered to the counties the coverage box reaches:

    --counties tl_2024_us_county.geojson

Three agency street layers go to `roadway.json`, optional, read by the rebuild's
volume-conflation stage (OWNER-DECISIONS 151, 159; PLAN.md item 183):

    --roadway-block dc-roadway-block.geojson          DDOT, CC BY 4.0
    --baltimore-centerline baltimore-street-centerline.geojson   Open Baltimore
    --alexandria-streets alexandria-transport-streets.geojson    City of Alexandria, CC0
    --fdot fdot-max-speed.geojson --fdot fdot-lanes.geojson
    --fdot fdot-bike-lanes.geojson                               FDOT RCI (TDA layers)
    --fl-county lee-road-centerlines.geojson --fl-county sarasota-streets.geojson
                                                      Lee and Sarasota counties, speeds only
    --vdot-speed vdot-speed-1.geojson --vdot-lanes vdot-lanes-1.geojson  VDOT, per box; repeat
    --penndot penndot-roadwaysegments.geojson --penndot penndot-roadwayadmin.geojson \\
        --penndot penndot-roadwayshoulder.geojson --penndot penndot-pennsylvanialocalroads.geojson
                                                      PennDOT RMS and local roads; repeat
    --deldot deldot-speed.geojson --deldot deldot-lanes.geojson    DelDOT FirstMap; repeat
    --wvdoh wvdoh-speed-1.geojson --wvdoh wvdoh-lanes-1.geojson --wvdoh wvdoh-surface-1.geojson
                                                      WVDOH Publication_LRS, per box; repeat

The states from Pennsylvania to Maine go through one option, for roads, counts and signals
alike, each file known by its layer's name (`routemaker.state_layers.ROADS`,
`pipeline.agency_signals.STATE_SIGNALS`; docs/OPERATIONS.md, "Road data, Virginia to Maine"):

    --state-layer ctdot-speed.geojson ctdot-aadt.geojson ctdot-intersections.geojson \\
        hpms-ct.jsonl.gz ...                          whole states, .gz or not

A layer whose terms the owner has not accepted is refused without `--accept-terms SLUG`.

FDOT's daily counts install as a --volume: `--volume fdot-aadt.geojson --volume-source fdot
--aadt-property AADT` (the `Annual_Average_Daily_Traffic_TDA` layer), and PennDOT's as
`--volume penndot-roadwaytraffic.geojson --volume-source penndot --aadt-property CUR_AADT`
(each row's year is its own `BASE_ADT_YR`; one carriageway's count is taken twice).
DelDOT's install as `--volume deldot-aadt.geojson --volume-source deldot --aadt-property
CURRENT_AADT` (both directions already; each row's year is its `YEAR_LAST_COUNTED`), and
WVDOH's as `--volume wvdoh-aadt-1.geojson --volume-source wvdoh --aadt-property AADT` (each
row's year its `AADT_YEAR`; a carriageway's count added to the other's, as PennDOT's).

Each is the layer exactly as `scripts/fetch_agency_layer.py` stored it; the
posted speed, lanes by direction, one-way, bike facility, parking and count are
parsed by `routemaker.agency_roads`.

DDOT's Pavement Condition Index goes to `pavement.json`, optional (DC-PCI):

    --dc-pci dc-pavement-pci-fy25.geojson   DDOT / DC GIS, FY-25 layer

parsed by `routemaker.pavement`; `--dc-pci-fiscal-year` names the layer's year
(default 2025) for the blocks whose survey date is empty.

DDOT's bus lanes go to `ddot-bus-lanes.json`, optional, read for the road panel's and
the raters' Bus lane facts and nothing else (`pipeline.bus_lanes`):

    --ddot-bus-lanes ddot-bus-lanes.geojson   DDOT / DC GIS, Bus Lanes layer

FHWA's HPMS traffic figures go to `hpms-traffic.jsonl.gz`, optional, read for the traffic
estimate on roads no agency counted and nothing else (`pipeline.traffic_estimates`):

    --hpms hpms-pa.jsonl.gz --hpms hpms-wv.jsonl.gz    one per state, all in one run

each as `scripts/fetch_hpms.py` stored it.

The Scenic layer's agency lines go to `scenic.json`, optional, read by the
rebuild's scenic stage (`pipeline.scenic_layer`; v0.8.0), never by the classifier:

    --rustic-roads moco-rustic-roads.geojson    Montgomery County Planning
    --scenic-byways md-scenic-byways.geojson    MDOT SHA (MD iMAP)

each as `scripts/fetch_agency_layer.py` stored it; `--byway-name-field` names the
byway layer's name field, and `--rustic-name-field` the rustic roads' road-name field,
where it is not one `routemaker.scenic` looks for (a layer with none is refused).

Florida's biking trails go to `trail-uses.json`, optional, read by the rebuild's
override stage (`pipeline.trail_uses`): a silent trail way along one opens to bicycles,
and an unsurfaced one takes the record's hard surface:

    --fl-trail-uses fl-ogt-existing-trails.geojson   FL DEP Office of Greenways and Trails

The NPS National Capital Region's road centerlines go to `nps-roads.json`, optional, read by
the 36 CFR 4.30 rule (`pipeline.nps_roads`): which park roads are open to the public's cars:

    --nps-ncr-roads nps-ncr-road-centerlines.geojson   NPS National Capital Region

as `scripts/fetch_agency_layer.py` stored it.

The agencies' traffic signal lists go to `signals.json`, optional, read by the
rebuild's tag stage (`pipeline.agency_signals`; v0.10.0) to mark the junctions at a
signal OSM does not map:

    --dc-signals dc-traffic-signals.geojson          DDOT / DC GIS, Traffic Signals
    --md-signals md-traffic-signals.geojson          MDOT SHA, Traffic Signals
    --va-signals va-traffic-signals.geojson          VDOT, HMMS Traffic Signals (2023)
    --arlington-signals arlington-intersections.geojson
                                                     Arlington, Intersection Points
    --alexandria-signals alexandria-signals.geojson  Alexandria, Smart Mobility layer 9
    --alexandria-hawks alexandria-hawks.geojson      Alexandria, layer 0, signal_type HAWK

each as `scripts/fetch_agency_layer.py` stored it, all in one file written whole: a
rerun with one flag replaces the others' rows, so give them all each time. A record
that is not a running signal is left out, and the count of each reason is printed.
With --md-signals it also writes `flashing-signals.json`: MDOT SHA's junction beacons
(flashing lights the map may have as signals), loaded into the api with
`manage.py load_flashing_signals` (docs/OPERATIONS.md, "Flashing beacons").

Run with only --data-root it installs the crossings and reports which of the
other two are still missing, exiting non-zero while any is. See
docs/DEVELOPMENT.md, "Reference data", for where each input comes from.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from pipeline import urban_areas  # noqa: E402 - needs the path above
from routemaker import mdot_aadt, setting  # noqa: E402 - needs the path above

CROSSINGS_FIXTURE = REPO / "fixtures" / "crossings" / "potomac-anacostia.json"
REQUIRED = ("crossings.json", "urban-areas.json", "volume.json")

# Agency to precedence tier. `conflation.SOURCE_PRECEDENCE` is
# ("locality", "state", "osm") - tiers, not agencies - and this script wrote the
# agency's own name into the `source` field the ranking reads. Every real source
# therefore fell off the end of the tuple to the lowest precedence, where
# `conflate` ranks them all equally and the locality-over-state rule could never
# fire: measured on one way covered by both a DDOT and a VDOT count, the two
# came out two tiers apart in the wrong direction and which one won was decided
# by overlap and distance instead.
#
# The tier is resolved here, at install time, rather than in `conflate`, for two
# reasons. This is the only place that knows which agency a file came from - by
# the time `conflate` sees a row there is no agency left to map - and it is the
# place an operator adding a fourth agency is already editing, so an unknown
# agency can be refused with a message naming the ones it knows instead of
# resolving to "no precedence" three stages later.
#
# The agency name is not lost: each row carries it in an `agency` field of its
# own, and in its feature id. The field is the one that travels - through
# `AgencyFeature`, `Match` and `StressResult` into the segment table's
# `volume_source` column - because two agencies at one tier are otherwise
# indistinguishable in the published derivative.
SOURCE_TIERS = {
    # A locality surveys its own streets more densely than the state does, which
    # is the whole reason the precedence rule prefers it.
    "ddot": "locality",
    "montgomery": "locality",
    "arlington": "locality",
    "alexandria": "locality",
    "fairfax": "locality",
    "loudoun": "locality",
    "prince-georges": "locality",
    # State DOTs.
    "vdot": "state",
    "fdot": "state",
    "penndot": "state",
    "deldot": "state",
    "wvdoh": "state",
    "mdot-sha": "state",
    "njdot": "state",
    "nysdot": "state",
    "ctdot": "state",
    "vtrans": "state",
    "nhdot": "state",
    "mainedot": "state",
    "ncdot": "state",
    "scdot": "state",
    "gdot": "state",
    # Derived from OSM's own tagging rather than surveyed by anyone.
    "osm": "osm",
}

# Other spellings of an agency in SOURCE_TIERS, accepted on the command line and
# written as the one name. Not a second key in SOURCE_TIERS: that ranked both
# spellings alike and then wrote whichever one was typed into the `agency`
# field, so one agency's counts reached the segment table's `volume_source` as
# two different strings and a query for the segments it influenced found half.
AGENCY_ALIASES = {"mdsha": "mdot-sha"}


def canonical_agency(source: str) -> str:
    """The one name an agency is recorded under, whatever the flag said.

    Casefolded and stripped as the tier lookup always was - the tier already
    came from `VDOT` and `vdot` alike while the `agency` field kept the raw
    argument, so the two spellings ranked the same and published as two
    agencies - and then put through the aliases. An agency this does not know
    is returned in the same normal form and left for `source_tier` to refuse.
    """
    folded = source.strip().casefold()
    return AGENCY_ALIASES.get(folded, folded)


# A way is graded urban only if a majority of its length lies inside a Census
# urban area (`pipeline.urban_areas.MIN_URBAN_FRACTION`, which says why).
MIN_URBAN_FRACTION = urban_areas.MIN_URBAN_FRACTION


def install_crossings(reference: Path) -> Path:
    destination = reference / "crossings.json"
    json.loads(CROSSINGS_FIXTURE.read_text())  # refuse to install a broken fixture
    shutil.copyfile(CROSSINGS_FIXTURE, destination)
    return destination


def _xy(coordinates):
    """GeoJSON coordinates at any depth with each position cut to its first two numbers."""
    if coordinates and isinstance(coordinates[0], (int, float)):
        return list(coordinates[:2])
    return [_xy(inner) for inner in coordinates]


def flat_geometry(geometry: dict) -> dict:
    """A GeoJSON geometry with every position (x, y) only.

    WVDOH's ArcGIS layers come down with four numbers a position (x, y, z, m), and shapely
    2 refuses a fourth ordinate outright ("should be 2 or 3, got 4"). Nothing here reads a
    height or a measure, so every reader drops them before shapely sees the geometry.
    """
    if geometry.get("type") == "GeometryCollection":
        return {**geometry, "geometries": [flat_geometry(g) for g in geometry["geometries"]]}
    return {**geometry, "coordinates": _xy(geometry.get("coordinates") or [])}


def _geometries(geojson: Path):
    from shapely.geometry import shape

    document = json.loads(geojson.read_text())
    features = document["features"] if document.get("type") == "FeatureCollection" else [document]
    for feature in features:
        geometry = feature.get("geometry") if "geometry" in feature else feature
        if geometry:
            yield shape(flat_geometry(geometry)), feature.get("properties") or {}


_small_pieces = urban_areas.small_pieces


def urban_way_ids(
    extract: Path, urban_polygons: Path, min_fraction: float = MIN_URBAN_FRACTION
) -> list[int]:
    """The extract's ways with at least `min_fraction` of their length inside an urban
    area (`pipeline.urban_areas.urban_way_ids`)."""
    from pipeline.extract import read_ways

    polygons = [geometry for geometry, _ in _geometries(urban_polygons)]
    if not polygons:
        raise SystemExit(f"{urban_polygons} holds no polygons")
    return urban_areas.urban_way_ids(read_ways(extract), polygons, min_fraction)


def install_urban_areas(urban_polygons: Path, target: Path) -> int:
    """The Census urban areas reaching the map's areas, written to `target` for the
    rebuild to place its own ways in (`pipeline.urban_areas`)."""
    polygons = [geometry for geometry, _ in _geometries(urban_polygons)]
    boxes = coverage_boxes()
    kept = urban_areas.clipped(polygons, boxes)
    if not kept:
        raise SystemExit(f"{urban_polygons} holds no urban area inside the coverage")
    urban_areas.write(kept, target, boxes)
    return len(kept)


# src/config/settings.py COVERAGE_BBOX (west, south, east, north), which this script
# cannot import without a configured Django; tests/test_reference_data_install.py holds
# the two the same.
COVERAGE_BBOX = (-78.05, 38.2, -76.02, 39.72)
# settings.SOUTHWEST_FLORIDA_BBOX, read too when RM_COVERAGE_AREAS names the area.
SOUTHWEST_FLORIDA_BBOX = (-82.75, 25.65, -80.70, 27.45)


def joined_boxes(names) -> list[tuple[float, float, float, float]]:
    """The boxes of the joined areas named (config.settings.COVERAGE_JOINED; Virginia), from
    their files in src/config/areas, which the settings read too."""
    areas = Path(__file__).resolve().parents[1] / "src" / "config" / "areas"
    found = []
    for name in names:
        path = areas / f"{name}.json"
        if path.is_file():
            found += [tuple(float(v) for v in b) for b in json.loads(path.read_text())["boxes"]]
    return found


# Agencies adapted for a joined area added after the ones already served publish more than
# that area: DelDOT and WVDOH their whole states, and a WVDOH box takes in
# western-md-pittsburgh's Morgantown and Davis. Their rows are clipped to their own area's
# outline (src/config/areas, drawn less every older area's ground), so installing them never
# writes facts onto roads already rated without them.
AGENCY_AREAS = {"deldot": "maryland-delaware", "wvdoh": "west-virginia"}
_grounds: dict[str, object] = {}


def own_ground(agency: str):
    """The outline an agency's rows are kept inside (`AGENCY_AREAS`), or None for an agency
    installed wherever its files reach."""
    area = AGENCY_AREAS.get(agency)
    if area is None:
        return None
    if area not in _grounds:
        from shapely.geometry import shape
        from shapely.prepared import prep

        areas = REPO / "src" / "config" / "areas"
        found = json.loads(
            (areas / json.loads((areas / f"{area}.json").read_text())["outline"]).read_text()
        )
        ground = shape(
            flat_geometry(found.get("geometry", found) if found.get("type") == "Feature" else found)
        )
        _grounds[area] = (ground, prep(ground))
    return _grounds[area]


def clip_to_own_ground(agency: str, coordinates) -> list[list[list[float]]]:
    """A line's pieces on its agency's own ground (`own_ground`): the line whole where it
    lies inside, none where it lies outside."""
    found = own_ground(agency)
    if found is None:
        return [coordinates]
    from shapely.geometry import LineString

    ground, prepared = found
    line = LineString([(x, y) for x, y, *_ in coordinates])
    if prepared.covers(line):
        return [coordinates]
    if not prepared.intersects(line):
        return []
    clipped = line.intersection(ground)
    pieces = getattr(clipped, "geoms", [clipped])
    return [
        [[x, y] for x, y, *_ in piece.coords]
        for piece in pieces
        if piece.geom_type == "LineString" and not piece.is_empty
    ]


def coverage_boxes() -> list[tuple[float, float, float, float]]:
    names = [n.strip() for n in os.environ.get("RM_COVERAGE_AREAS", "").split(",")]
    boxes = [COVERAGE_BBOX, *joined_boxes(names)]
    return boxes + ([SOUTHWEST_FLORIDA_BBOX] if "southwest-florida" in names else [])


def install_setting(
    extract: Path, census_blocks: list[Path], lodes_wac: list[Path], target: Path
) -> int:
    """People, homes and jobs within half a mile of every way (`routemaker.setting`), for
    the road panel's Setting line; never a stress input. Blocks outside the coverage box
    (with half a mile and more to spare) are dropped before counting."""
    from pipeline.extract import read_ways

    jobs: dict[str, int] = {}
    for path in lodes_wac:
        jobs.update(setting.wac_jobs(path))
    margin = 0.05
    boxes = coverage_boxes()
    blocks = []
    for path in census_blocks:
        rows = [
            row
            for row in setting.block_rows(path)
            if any(
                west - margin <= row[1] <= east + margin
                and south - margin <= row[2] <= north + margin
                for west, south, east, north in boxes
            )
        ]
        blocks.extend(setting.join_jobs(rows, jobs))
    if not blocks:
        raise SystemExit("the --census-blocks files hold no blocks inside the coverage box")
    # Roads only: a path or footway has no traffic facts, so no Setting line, and the
    # rebuild holds this file in memory.
    counts = setting.count_around(
        (
            (way.osm_id, way.coordinates)
            for way in read_ways(extract)
            if way.tags.get("highway") not in setting.NOT_ROADS
        ),
        blocks,
    )
    target.write_text(json.dumps({str(way_id): row for way_id, row in counts.items()}))
    return len(counts)


def install_counties(counties: Path, target: Path) -> int:
    """The counties in `counties` that reach the coverage box, written to `target`
    as a FeatureCollection with the properties the report names them by."""
    from shapely.geometry import box, mapping
    from shapely.ops import unary_union

    area = unary_union([box(*b) for b in coverage_boxes()])
    features = [
        {
            "type": "Feature",
            "properties": {
                key: properties[key]
                for key in ("NAME", "NAMELSAD", "STATEFP", "STUSPS", "GEOID")
                if key in properties
            },
            "geometry": mapping(geometry),
        }
        for geometry, properties in _geometries(counties)
        if geometry.intersects(area)
    ]
    if not features:
        raise SystemExit(f"{counties} holds no county inside the coverage box")
    target.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    return len(features)


# How far apart a divided road's two carriageways in PennDOT's traffic layer may run and
# still be read as one road (`penndot_opposite_counts`), and how much of a carriageway the
# other one must run beside.
PENNDOT_PAIR_M = 60.0
PENNDOT_PAIR_SHARE = 0.5


def _penndot_carriageway(properties) -> tuple[str, str, float] | None:
    from routemaker import agency_roads

    direction = agency_roads.penndot_carriageway(properties)
    if not direction or not agency_roads.penndot_count(properties):
        return None
    return (properties.get("ST_RT_NO") or "").strip(), direction, float(properties["CUR_AADT"])


def _wvdoh_carriageway(properties) -> tuple[str, str, tuple[int, int]] | None:
    """A WVDOH carriageway count's route, direction, and its count and year: both
    directions' records hold the road's count both ways, so what the other one tells
    `wvdoh_count` is the road's newer count, where it is newer."""
    from routemaker import agency_roads

    route = agency_roads.wvdoh_carriageway(properties)
    counted = agency_roads.wvdoh_count(properties)
    if route is None or not counted or counted[1] is None:
        return None
    return route[0], route[1], counted


def _opposite_beside(features: Sequence, carriageway) -> dict[int, list[tuple[float, object]]]:
    """For each carriageway record (`carriageway` gives a record's route, direction and
    value, or None), by its position in `features` ((geometry, properties) pairs), the
    records of the same route in the opposite direction within PENNDOT_PAIR_M, as (metres
    of this one each runs beside, its value); only where together they run beside at least
    PENNDOT_PAIR_SHARE of it."""
    from shapely import affinity

    opposite = {"N": "S", "S": "N", "E": "W", "W": "E"}
    lines: dict[int, tuple[str, str, object, object]] = {}
    for number, (geometry, properties) in enumerate(features):
        record = carriageway(properties)
        if record and not geometry.is_empty:
            route, direction, value = record
            lines[number] = (route, direction, geometry, value)
    if not lines:
        return {}
    # Metres, near enough over one region: degrees of longitude shrink with latitude.
    latitude = sum(g.centroid.y for _r, _d, g, _v in lines.values()) / len(lines)
    scale = math.cos(math.radians(latitude))
    for number, (route, direction, geometry, value) in lines.items():
        metres = affinity.scale(geometry, 111_320 * scale, 110_574, origin=(0, 0))
        lines[number] = (route, direction, metres, value)
    by_route: dict[tuple[str, str], list[int]] = {}
    for number, (route, direction, _g, _v) in lines.items():
        by_route.setdefault((route, direction), []).append(number)
    found = {}
    for number, (route, direction, line, _value) in lines.items():
        beside = [
            (line.intersection(other.buffer(PENNDOT_PAIR_M, cap_style="flat")).length, value)
            for other_number in by_route.get((route, opposite[direction]), ())
            for _r, _d, other, value in (lines[other_number],)
            if line.distance(other) <= PENNDOT_PAIR_M
        ]
        length = sum(share for share, _v in beside)
        if line.length and length >= PENNDOT_PAIR_SHARE * line.length:
            found[number] = [(share, value) for share, value in beside if share > 0]
    return found


def penndot_opposite_counts(
    features: Sequence, carriageway=_penndot_carriageway
) -> dict[int, float]:
    """For each PennDOT carriageway record (`agency_roads.penndot_carriageway`), by its
    position in `features` ((geometry, properties) pairs), the other carriageway's count:
    the records of the same route in the opposite direction within PENNDOT_PAIR_M,
    weighted by how much of this one each runs beside; none where they run beside less
    than PENNDOT_PAIR_SHARE of it (`penndot_count` then takes its own twice)."""
    return {
        number: sum(share * count for share, count in beside) / sum(share for share, _c in beside)
        for number, beside in _opposite_beside(features, carriageway).items()
    }


def wvdoh_opposite_counts(features: Sequence) -> dict[int, tuple[int, int]]:
    """For each WVDOH carriageway count record (`agency_roads.wvdoh_carriageway`), by its
    position in `features`, the other direction's count and year beside it, paired as
    PennDOT's are (`_opposite_beside`): of the records beside it, the newest, and of those
    the one running beside the most of it. `wvdoh_count` gives it to this record where it
    is newer, this record's own line kept, so no stretch of the road loses its count."""
    return {
        number: max(
            (pair for pair in beside if pair[0] >= max(share for share, _c in beside) / 2),
            key=lambda pair: (pair[1][1], pair[0]),
        )[1]
        for number, beside in _opposite_beside(features, _wvdoh_carriageway).items()
    }


def volume_rows(
    volume: Path,
    source: str,
    year: int | None,
    aadt_property: str,
    seen: set | None = None,
) -> list[dict]:
    """Agency count lines in the shape `conflation.AgencyFeature` is built from.

    Bidirectional AADT is the one definition; an agency publishing directional
    counts has to be summed before it reaches here, which is why the property
    name is an argument rather than guessed.

    `source` is the agency; what lands in each row's `source` field is that
    agency's precedence tier, which is the vocabulary `conflation.conflate`
    ranks on. The agency itself is written to a field of its own, and to the
    feature id, so a reviewer looking at two rows that disagree about one road
    can see which agency published which count.

    The separate `agency` field is what reaches the published segment table,
    and it is not decoration on the feature id: VDOT and MDOT SHA both rank at
    "state", so while only the tier travelled past `ReferenceData.load` the
    derivative recorded one indistinguishable source for both - and PLAN:31-34
    asks it to be able to name the segments a conditionally licensed Maryland
    layer influenced.
    """
    from routemaker import agency_roads

    tier = source_tier(source)
    agency = canonical_agency(source)
    features = list(_geometries(volume))
    # MDOT SHA's layer (FOLLOWUP-MDOT-AADT, OWNER-DECISIONS 429; `routemaker.mdot_aadt`):
    # a row the agency flags as misplaced (`LOC_ERROR`) is not installed, and the
    # year `AADT` is for is read from the layer's dated fields where no
    # `--volume-year` was given, so an operator cannot file 2024's counts as 2023's.
    maryland = agency == mdot_aadt.AGENCY
    if maryland and year is None:
        year = mdot_aadt.current_year({key for _, properties in features for key in properties})
    skipped = 0
    rows = []
    this_file: set = set()
    # A Maryland section's line stops at the busy junctions either side of its station
    # (`mdot_aadt.cut_at_junctions`): past one, the station did not count that traffic.
    cut: dict[int, list[tuple[float, float]]] = {}
    if maryland:
        single = [
            (number, geometry, properties)
            for number, (geometry, properties) in enumerate(features)
            if geometry.geom_type == "LineString" and mdot_aadt.usable(properties)
        ]
        lines = mdot_aadt.cut_at_junctions(
            [([(x, y) for x, y, *_ in g.coords], p) for _n, g, p in single]
        )
        cut = {number: line for (number, _g, _p), line in zip(single, lines, strict=True)}
        shortened = sum(
            1
            for (_n, g, _p), line in zip(single, lines, strict=True)
            if line != [(x, y) for x, y, *_ in g.coords]
        )
        print(f"  {volume}: {shortened} Maryland sections cut at a busy junction")
    # Agencies whose rows carry their own count and year (`agency_roads`): PennDOT's a
    # carriageway's one direction, added to the other carriageway's (found by
    # `penndot_opposite_counts`); WVDOH's both ways already, a carriageway's taking the
    # count and year of the other direction's record beside it where that is newer
    # (`wvdoh_opposite_counts`, the same pairing); DelDOT's both ways already, grown from the
    # year last counted.
    counted = {
        "penndot": (agency_roads.penndot_count, penndot_opposite_counts),
        "wvdoh": (agency_roads.wvdoh_count, wvdoh_opposite_counts),
        "deldot": (lambda properties, _other: agency_roads.deldot_count(properties), None),
    }.get(agency)
    opposite = counted[1](features) if counted and counted[1] else {}
    for number, (geometry, properties) in enumerate(features):
        value = properties.get(aadt_property)
        if value in (None, ""):
            continue
        row_year = year
        if counted:
            count = counted[0](properties, opposite.get(number))
            if count is None:
                skipped += 1
                continue
            value = count[0]
            row_year = count[1] or year
        # A count of zero or less is a section the agency did not count, not a
        # road no car uses (installed as 0 it earned quiet-volume relief), for
        # every agency as for MDOT SHA (`mdot_aadt.usable`).
        try:
            if float(value) <= 0:
                skipped += 1
                continue
        except (TypeError, ValueError):
            skipped += 1
            continue
        if maryland and not mdot_aadt.usable(properties):
            skipped += 1
            continue
        # MDOT SHA is fetched once per box (the home box's file and the Eastern Shore's), and
        # a section touching two boxes is in both files: installed once, by its object id.
        # Only against earlier files: one file's rows are what they were before.
        if maryland and seen is not None and properties.get("OBJECTID") is not None:
            if properties["OBJECTID"] in seen:
                continue
            this_file.add(properties["OBJECTID"])
        lines = (
            [geometry]
            if geometry.geom_type == "LineString"
            else list(getattr(geometry, "geoms", []))
        )
        pieces = [
            piece
            for line in lines
            if line.geom_type == "LineString"
            for piece in clip_to_own_ground(
                agency,
                [[x, y] for x, y in cut[number]]
                if number in cut
                else [[x, y] for x, y, *_ in line.coords],
            )
        ]
        for part, coordinates in enumerate(pieces):
            rows.append(
                {
                    # Agency, then the file it came from, then the agency's own
                    # object id. The file is in there because `--volume`
                    # repeats: an agency that publishes one file per county
                    # restarts its object ids in each of them, and `conflate`
                    # keys exclusivity on this id, so two counties' counts
                    # sharing an id would have one claiming the other's span.
                    "id": f"{agency}-{volume.stem}-{properties.get('OBJECTID', number)}-{part}",
                    "coordinates": coordinates,
                    "aadt": int(float(value)),
                    "source": tier,
                    "agency": agency,
                    "year": row_year,
                    # A ramp's own count goes to a slip road first (`conflate`'s `links`).
                    **({"ramp": True} if agency_roads.ramp_count(agency, properties) else {}),
                    # The street and route the section is named for, so the matcher can
                    # refuse a line drawn on past its own road onto another one
                    # (`conflation.conflate`'s `names`): MDOT SHA's "THIRD AVE (CO 675),
                    # MD 97 TO OBRECHT RD (AHEAD)" runs on along Obrecht Road.
                    **(
                        {
                            "name": mdot_aadt.road_name(properties),
                            "ref": mdot_aadt.route_ref(properties),
                        }
                        if maryland
                        else {}
                    ),
                }
            )
    if skipped:
        print(f"  {volume}: {skipped} rows not installed (no count above zero, or LOC_ERROR set)")
    if seen is not None:
        seen |= this_file
    return rows


def roadway_rows(
    roadway_block: Path | None,
    baltimore: Path | None,
    alexandria: Path | None = None,
    fdot: Sequence[Path] = (),
    vdot_speed: Sequence[Path] = (),
    vdot_lanes: Sequence[Path] = (),
    penndot: Sequence[Path] = (),
    deldot: Sequence[Path] = (),
    wvdoh: Sequence[Path] = (),
    fl_county: Sequence[Path] = (),
) -> list[dict]:
    """Agency street blocks in the shape `ReferenceData.load_road_blocks` reads.

    Streamed one feature at a time: the Baltimore centerline is 152 MB of
    attribute columns that are mostly empty. A block carrying nothing the
    classifier uses (a Baltimore line with no speed and no one-way) is left out
    rather than stored to match nothing.
    """
    from routemaker import agency_roads

    rows: list[dict] = []

    def lines(geometry):
        if not geometry:
            return
        if geometry["type"] == "LineString":
            yield geometry["coordinates"]
        elif geometry["type"] == "MultiLineString":
            yield from geometry["coordinates"]

    def by_properties(parse):
        return lambda feature: parse(feature.get("properties") or {})

    def vdot_lanes_parser():
        # A first pass over the layers finds where each direction of a route has lanes
        # (one layer per box, so a route's other carriageway may be in the other file).
        carriageways = agency_roads.VdotCarriageways(
            feature for path in vdot_lanes for feature in agency_roads.iter_features(path)
        )

        def parse(feature):
            properties = feature.get("properties") or {}
            other = carriageways.other_recorded(properties, feature.get("geometry"))
            return agency_roads.parse_vdot_lanes(properties, other_recorded=other)

        return parse

    def deldot_parser():
        # As VDOT's: a first pass finds where each direction of a divided road has lanes.
        carriageways = agency_roads.DeldotCarriageways(
            feature
            for path in deldot
            for feature in agency_roads.iter_features(path)
            if agency_roads.deldot_layer(feature.get("properties") or {}) == "lanes"
        )

        def parse(feature):
            properties = feature.get("properties") or {}
            other = carriageways.other_recorded(properties, feature.get("geometry"))
            return agency_roads.parse_deldot(properties, other_recorded=other)

        return parse

    layers = (
        (roadway_block, "dc", by_properties(agency_roads.parse_dc_roadway_block)),
        (baltimore, "baltimore", by_properties(agency_roads.parse_baltimore_centerline)),
        (alexandria, "alexandria", by_properties(agency_roads.parse_alexandria_transport_streets)),
        # FDOT's speed, lane and bike lane layers, one prefix each so their row numbers stay apart.
        *((path, f"fdot-{path.stem}", by_properties(agency_roads.parse_fdot_rci)) for path in fdot),
        # VDOT's speed and lane layers, fetched once per box of the Virginia area.
        # Prefixes by position, so two files with one name never share row ids.
        *(
            (path, f"vdot-speed-{index}", by_properties(agency_roads.parse_vdot_speed))
            for index, path in enumerate(vdot_speed, 1)
        ),
        *((path, f"vdot-lanes-{index}", None) for index, path in enumerate(vdot_lanes, 1)),
        # PennDOT's road layers, each file read by its own fields (`penndot_layer`).
        *(
            (path, f"penndot-{index}", by_properties(agency_roads.parse_penndot))
            for index, path in enumerate(penndot, 1)
        ),
        # DelDOT's and WVDOH's layers, each file read by its own fields.
        *((path, f"deldot-{index}", "deldot") for index, path in enumerate(deldot, 1)),
        *(
            (path, f"wvdoh-{index}", by_properties(agency_roads.parse_wvdoh))
            for index, path in enumerate(wvdoh, 1)
        ),
        # Lee and Sarasota counties' street files, each known by its own fields.
        *(
            (path, f"flcounty-{index}", by_properties(agency_roads.parse_fl_county))
            for index, path in enumerate(fl_county, 1)
        ),
    )
    # A record touching two boxes is in both boxes' files: installed once.
    seen: set[tuple[str, object]] = set()
    lanes_parser = None
    deldot_parse = None
    for path, prefix, parse in layers:
        if path is None:
            continue
        # The internal-comparison layer (Arlington's Bike Comfort Index;
        # OWNER-DECISIONS 155) is never a rebuild input.
        agency_roads.refuse_internal_only(path)
        if parse is None:
            lanes_parser = lanes_parser or vdot_lanes_parser()
            parse = lanes_parser
        elif parse == "deldot":
            deldot_parse = deldot_parse or deldot_parser()
            parse = deldot_parse
        kept = 0
        for number, feature in enumerate(agency_roads.iter_features(path)):
            properties = feature.get("properties") or {}
            facts = parse(feature)
            if facts is None:
                continue
            useful = facts.speed_mph or facts.lanes or facts.way or facts.bike or facts.aadt
            useful = useful or facts.surface or facts.shoulder_ft
            if not useful and facts.parking_lanes is None:
                continue
            object_id = properties.get("OBJECTID", feature.get("id", number))
            # A record touching two boxes' files is installed once, by its layer and id.
            layer = None
            if prefix.startswith("vdot-"):
                layer = prefix.rsplit("-", 1)[0]
            elif prefix.startswith("penndot-"):
                layer = f"penndot-{agency_roads.penndot_layer(properties)}"
            elif prefix.startswith("deldot-"):
                layer = f"deldot-{agency_roads.deldot_layer(properties)}"
            elif prefix.startswith("wvdoh-"):
                layer = f"wvdoh-{agency_roads.wvdoh_layer(properties)}"
            if layer is not None:
                if (layer, object_id) in seen:
                    continue
                seen.add((layer, object_id))
            # PennDOT's layers share one centerline, and so do FDOT's: each layer, whatever
            # box's file it came in, and each side of a shoulder or bike lane is a contest of
            # its own (`conflation.road_facts_by_way`). The others keep the one they had.
            contest = None
            if prefix.startswith("penndot-"):
                contest = "-".join([layer, *sorted(facts.shoulder_ft)])
            elif prefix.startswith("fdot-"):
                contest = f"fdot-{agency_roads.fdot_layer(properties)}"
            elif prefix.startswith("flcounty-"):
                # Drawn on the state's roads too, whose record must not lose its probes to it.
                contest = facts.agency
            agency = prefix.split("-", 1)[0]
            pieces = [
                piece
                for line in lines(feature.get("geometry"))
                for piece in clip_to_own_ground(agency, line)
            ]
            for part, line in enumerate(pieces):
                if len(line) < 2:
                    continue
                rows.append(
                    {
                        "id": f"{prefix}-{object_id}-{part}",
                        "coordinates": [[round(x, 7), round(y, 7)] for x, y, *_ in line],
                        "facts": facts.to_json(),
                        **({"layer": contest} if contest else {}),
                    }
                )
                kept += 1
        print(f"  {path}: {kept} street blocks ({prefix})")
    return rows


def state_road_rows(path: Path):
    """`roadway.json` rows from one state layer (`routemaker.state_layers`), one at a time."""
    from routemaker import agency_roads, state_layers

    name = state_layers.slug(path)
    if name.startswith("hpms-"):
        yield from state_layers.hpms_blocks(name, state_layers.hpms_sections(path))
        return
    if state_layers.ROADS[name].place:
        yield from state_layers.joined_blocks(name, agency_roads.iter_features(path))
        return
    for number, feature in enumerate(agency_roads.iter_features(path)):
        properties = feature.get("properties") or {}
        facts = state_layers.road_facts(name, properties)
        if facts is None:
            continue
        for part, line in enumerate(agency_roads._feature_lines(feature.get("geometry"))):
            if len(line) >= 2:
                yield {
                    "id": f"{name}-{properties.get('OBJECTID', number)}-{part}",
                    "coordinates": [[round(x, 7), round(y, 7)] for x, y, *_ in line],
                    "facts": facts.to_json(),
                    "layer": state_layers.contest(name, properties, facts),
                }


# How near the other side of a divided road runs for a record that does not say which side it
# is to be left unread (`state_layers.both_ways`): wider than most medians. Our default,
# unmeasured.
STATE_OTHER_SIDE_M = 200.0


# How near two lines of one street under different road codes run to be its two sides. Our
# default: Russell Street in Lewiston is 10 m apart, and 45 m takes in a planted median.
STATE_SAME_STREET_M = 45.0


def beside_same_street(features: Sequence, street) -> set[int]:
    """The positions in `features` of the lines that run, for PENNDOT_PAIR_SHARE of their
    length, beside a line of the same street under another code (`state_layers.Layer.street`)."""
    from shapely import affinity

    streets: dict[str, list[tuple[int, str, object]]] = {}
    for number, (geometry, properties) in enumerate(features):
        named = street(properties)
        if named and not geometry.is_empty:
            streets.setdefault(named[0], []).append((number, named[1], geometry))
    found = set()
    for lines in streets.values():
        if len({code for _n, code, _g in lines}) < 2:
            continue
        scale = 111_320 * math.cos(math.radians(lines[0][2].centroid.y))
        lines = [
            (n, code, affinity.scale(g, scale, 110_574, origin=(0, 0))) for n, code, g in lines
        ]
        for number, code, line in lines:
            beside = sum(
                line.intersection(other.buffer(STATE_SAME_STREET_M, cap_style="flat")).length
                for _n, other_code, other in lines
                if other_code != code and line.distance(other) <= STATE_SAME_STREET_M
            )
            if beside >= PENNDOT_PAIR_SHARE * line.length:
                found.add(number)
    return found


def state_volume_rows(path: Path) -> list[dict]:
    """`volume.json` rows from one state layer that holds counts: both directions together,
    real counts only (`routemaker.state_layers.both_ways`)."""
    from shapely.geometry import shape

    from routemaker import agency_roads, state_layers

    name = state_layers.slug(path)
    layer = state_layers.ROADS[name]
    records = agency_roads.iter_features(path)
    if layer.place:
        records = state_layers.joined_counts(name, records)
    features = [
        (shape(flat_geometry(feature["geometry"])), feature["properties"])
        for feature in records
        if feature.get("geometry") and state_layers.count_of(name, feature["properties"])
    ]

    def carriageway(properties):
        side = layer.side(properties)
        if not side:
            return None
        named = layer.street(properties) if layer.alone(properties) != 2 else None
        route = f"{side[0]} {named[0]}" if named else side[0]
        return route, side[1], float(state_layers.count_of(name, properties))

    opposite = penndot_opposite_counts(features, carriageway) if layer.side else {}
    divided = beside_same_street(features, layer.street)
    counted_sides: dict[str, set] = {}
    for _geometry, properties in features if layer.station else ():
        side, station = layer.side(properties), properties.get(layer.station)
        if side and station:
            counted_sides.setdefault(station, set()).add(side[1])
    # The southbound and westbound lines by route, for a record in the main direction that has
    # none beside it: near one, it may still be one side.
    others: dict[str, list] = {}
    for geometry, properties in features if layer.side else ():
        side = layer.side(properties)
        if side and side[1] != "N" and not geometry.is_empty:
            others.setdefault(side[0], []).append(geometry)

    def near_other(geometry, properties) -> bool:
        line = max(getattr(geometry, "geoms", [geometry]), key=lambda part: part.length)
        middle = line.interpolate(0.5, normalized=True)
        here = agency_roads.Point(lat=middle.y, lon=middle.x)
        for other in others.get(layer.side(properties)[0], ()):
            if other.distance(middle) > 0.01:  # degrees: far past STATE_OTHER_SIDE_M
                continue
            near = other.interpolate(other.project(middle))
            there = agency_roads.Point(lat=near.y, lon=near.x)
            if agency_roads.haversine(here, there) <= STATE_OTHER_SIDE_M:
                return True
        return False

    rows, skipped = [], 0
    for number, (geometry, properties) in enumerate(features):
        # NHDOT's layer has no OBJECTID.
        object_id = properties.get("OBJECTID", properties.get("unique_id", number))
        known = opposite.get(number)
        shared = (
            layer.station
            and layer.side(properties)
            and len(counted_sides.get(properties.get(layer.station), ())) > 1
        )
        if shared or (known is None and number in divided):
            skipped += 1
            continue
        count = state_layers.both_ways(
            name,
            properties,
            known,
            near_other=known is None
            and layer.side is not None
            and layer.side(properties) is not None
            and layer.alone(properties) == 1
            and near_other(geometry, properties),
        )
        if count is None:
            skipped += 1
            continue
        for part, line in enumerate(getattr(geometry, "geoms", [geometry])):
            rows.append(
                {
                    "id": f"{name}-{object_id}-{part}",
                    "coordinates": [[x, y] for x, y, *_ in line.coords],
                    "aadt": count[0],
                    "source": source_tier(layer.agency),
                    "agency": layer.agency,
                    "year": count[1],
                    **({"ramp": True} if agency_roads.ramp_count(layer.agency, properties) else {}),
                }
            )
    print(f"  {path}: {len(rows)} count lines; {skipped} not read (no real count, or one side's)")
    return rows


def write_rows(target: Path, rows) -> int:
    """`rows` as one JSON array, written as they come: a state's blocks are never all held."""
    part = target.with_name(target.name + ".part")
    seen: set[str] = set()
    with open(part, "w", encoding="utf-8") as out:
        out.write("[")
        for row in rows:
            if row["id"] in seen:
                raise ValueError(f"two rows share the id {row['id']}")
            out.write("," * bool(seen) + json.dumps(row, separators=(",", ":")))
            seen.add(row["id"])
        out.write("]")
    part.replace(target)
    return len(seen)


def source_tier(source: str) -> str:
    """The precedence tier an agency's counts rank at.

    Refused rather than defaulted. A tier chosen for an agency nobody has placed
    is a silent guess at which of two agencies should win on a road they both
    cover, which is the one decision this vocabulary exists to make.
    """
    try:
        return SOURCE_TIERS[canonical_agency(source)]
    except KeyError:
        known = ", ".join(sorted(SOURCE_TIERS))
        raise SystemExit(
            f"unknown --volume-source {source!r}: add it to SOURCE_TIERS with the precedence "
            f"tier its counts should rank at. Known agencies: {known}"
        ) from None


def _per_volume(parser, flag: str, values: list, volumes: list, default):
    """One value of `flag` per `--volume`, or one value shared by all of them.

    Repeating every companion flag for a single-agency install would be noise,
    and silently pairing three files with one agency name would be worse than
    noise, so the two readable shapes are allowed and anything else is refused
    with the counts named.
    """
    if not values:
        return [default] * len(volumes)
    if len(values) == 1:
        return values * len(volumes)
    if len(values) != len(volumes):
        parser.error(
            f"{flag} given {len(values)} times for {len(volumes)} --volume files; "
            f"give it once, or once per file in the same order"
        )
    return values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--data-root", type=Path, default=Path(os.environ.get("DATA_ROOT", REPO / "data"))
    )
    parser.add_argument("--extract", type=Path, help="the source OSM extract, for --urban-areas")
    parser.add_argument("--urban-areas", type=Path, help="Census urban-area polygons, GeoJSON")
    # Repeatable, and matched up in order with its two companions. The region
    # has three count-publishing agencies and the conflation step exists to
    # arbitrate between them on a road they all cover; a single-valued option
    # wrote the file once per flag, so installing DDOT after VDOT left one
    # agency in it and the precedence rule had nothing to choose between.
    parser.add_argument(
        "--volume", type=Path, action="append", default=[], help="agency count lines, GeoJSON"
    )
    parser.add_argument(
        "--volume-source",
        action="append",
        default=[],
        help=(
            "the publishing agency, required with --volume, once or one per file "
            f"({', '.join(sorted(SOURCE_TIERS))})"
        ),
    )
    parser.add_argument("--volume-year", type=int, action="append", default=[])
    parser.add_argument(
        "--counties", type=Path, help="Census county polygons (TIGER), GeoJSON, for reports"
    )
    parser.add_argument("--aadt-property", action="append", default=[])
    parser.add_argument(
        "--roadway-block", type=Path, help="DC DCGIS Roadway Block, GeoJSON as fetched"
    )
    parser.add_argument(
        "--baltimore-centerline", type=Path, help="Baltimore street centerline, GeoJSON as fetched"
    )
    parser.add_argument(
        "--fdot",
        type=Path,
        action="append",
        default=[],
        help=(
            "FDOT's Maximum_Speed_Limit_TDA, Number_Of_Lanes_TDA or Bike_Lane_TDA layer, "
            "GeoJSON as fetched; repeats"
        ),
    )
    parser.add_argument(
        "--fl-county",
        type=Path,
        action="append",
        default=[],
        help=(
            "Lee County's Road Centerlines with Address Ranges or Sarasota County's Street "
            "layer, GeoJSON as fetched; repeats"
        ),
    )
    parser.add_argument(
        "--vdot-speed",
        type=Path,
        action="append",
        default=[],
        help="VDOT's VDOT_Posted_Speed_Limits layer, GeoJSON as fetched; repeats (one per box)",
    )
    parser.add_argument(
        "--vdot-lanes",
        type=Path,
        action="append",
        default=[],
        help="VDOT's NUMOFLANES layer, GeoJSON as fetched; repeats (one per box)",
    )
    parser.add_argument(
        "--penndot",
        type=Path,
        action="append",
        default=[],
        help=(
            "PennDOT's roadwaysegments, roadwayadmin, roadwayshoulder or "
            "pennsylvanialocalroads layer, GeoJSON as fetched; repeats"
        ),
    )
    parser.add_argument(
        "--deldot",
        type=Path,
        action="append",
        default=[],
        help=(
            "DelDOT's FirstMap SPEED LIMIT or ROADWAY LANE SHOULDER MEDIAN layer, "
            "GeoJSON as fetched; repeats"
        ),
    )
    parser.add_argument(
        "--wvdoh",
        type=Path,
        action="append",
        default=[],
        help=(
            "WVDOH's Publication_LRS speed limit, through lanes or surface type layer, "
            "GeoJSON as fetched; repeats (one per box)"
        ),
    )
    parser.add_argument(
        "--state-layer",
        type=Path,
        action="extend",
        nargs="+",
        default=[],
        metavar="FILE",
        help=(
            "a layer of a state from Pennsylvania to Maine, as fetched and named "
            "(routemaker.state_layers, pipeline.agency_signals.STATE_SIGNALS); repeats"
        ),
    )
    parser.add_argument(
        "--accept-terms",
        action="append",
        default=[],
        metavar="SLUG",
        help="the owner has accepted this --state-layer's terms (routemaker.state_layers)",
    )
    parser.add_argument(
        "--alexandria-streets",
        type=Path,
        help="City of Alexandria Transport Streets (CC0), GeoJSON as fetched",
    )
    parser.add_argument(
        "--dc-pci", type=Path, help="DDOT Pavement Condition Index layer, GeoJSON as fetched"
    )
    parser.add_argument("--dc-pci-fiscal-year", type=int, default=None)
    parser.add_argument(
        "--ddot-bus-lanes", type=Path, help="DDOT Bus Lanes layer, GeoJSON as fetched"
    )
    parser.add_argument(
        "--hpms",
        type=Path,
        action="append",
        default=[],
        help="FHWA HPMS sections of one state (scripts/fetch_hpms.py); repeats, all states at once",
    )
    parser.add_argument(
        "--rustic-roads", type=Path, help="Montgomery County Rustic Roads, GeoJSON as fetched"
    )
    parser.add_argument(
        "--scenic-byways", type=Path, help="MDOT SHA Scenic Byways (MD iMAP), GeoJSON as fetched"
    )
    parser.add_argument(
        "--fl-trail-uses",
        type=Path,
        help="Florida Greenways and Trails, Existing Trails (FL DEP), GeoJSON as fetched",
    )
    parser.add_argument(
        "--nps-ncr-roads",
        type=Path,
        help="NPS NCR Road Centerlines (Public View), GeoJSON as fetched, for 36 CFR 4.30",
    )
    parser.add_argument(
        "--dc-signals", type=Path, help="DDOT Traffic Signals (DC GIS), GeoJSON as fetched"
    )
    parser.add_argument("--md-signals", type=Path, help="MDOT SHA Traffic Signals, GeoJSON")
    parser.add_argument(
        "--va-signals", type=Path, help="VDOT HMMS Traffic Signals (2023 Snapshot), GeoJSON"
    )
    parser.add_argument(
        "--arlington-signals", type=Path, help="Arlington Intersection Points, GeoJSON"
    )
    parser.add_argument(
        "--alexandria-signals", type=Path, help="Alexandria signalised intersections, GeoJSON"
    )
    parser.add_argument("--alexandria-hawks", type=Path, help="Alexandria HAWKs, GeoJSON")
    parser.add_argument(
        "--bikeshare-trips",
        type=Path,
        help="the dock-to-dock trip counts (scripts/build_bikeshare_trips.py), for the "
        "popular bike corridors; never published",
    )
    parser.add_argument(
        "--census-blocks",
        type=Path,
        action="append",
        default=[],
        help="Census TIGER/Line 2020 TABBLOCK20 zip, one per state, for the Setting line",
    )
    parser.add_argument(
        "--lodes-wac",
        type=Path,
        action="append",
        default=[],
        help="LEHD LODES 8 WAC file (S000 JT00, .csv.gz), one per state, for the Setting line",
    )
    parser.add_argument("--byway-name-field", default=None)
    parser.add_argument("--rustic-name-field", default=None)
    args = parser.parse_args(argv)
    if args.dc_pci:
        # Refused before anything is written while the licence is unconfirmed (DC-PCI).
        from routemaker import pavement

        if not pavement.LICENCE_CONFIRMED:
            parser.error(f"--dc-pci refused: {pavement.LICENCE_PENDING}")

    # The internal-comparison layer (Arlington's Bike Comfort Index;
    # OWNER-DECISIONS 155) is never a rebuild input. Refused before anything is
    # written (review r2: the crossings fixture was installed first, so a refused
    # run still changed the data root).
    from routemaker.agency_roads import InternalOnlySource, iter_features, refuse_internal_only

    inputs = (
        args.extract,
        args.urban_areas,
        args.roadway_block,
        args.baltimore_centerline,
        args.alexandria_streets,
        *args.fdot,
        *args.vdot_speed,
        *args.vdot_lanes,
        *args.penndot,
        *args.deldot,
        *args.wvdoh,
        *args.fl_county,
        *args.state_layer,
        args.dc_pci,
        args.ddot_bus_lanes,
        args.rustic_roads,
        args.scenic_byways,
        args.fl_trail_uses,
        args.nps_ncr_roads,
        args.dc_signals,
        args.md_signals,
        args.va_signals,
        args.arlington_signals,
        args.alexandria_signals,
        args.alexandria_hawks,
    )
    for path in (*inputs, *args.volume):
        if path is None:
            continue
        try:
            refuse_internal_only(path)
        except InternalOnlySource as refused:
            parser.error(str(refused))

    from pipeline import agency_signals
    from routemaker import state_layers

    state_roads, state_counts, state_signals = [], [], []
    slugs = [state_layers.slug(path) for path in args.state_layer]
    for name, path in zip(slugs, args.state_layer, strict=True):
        layer = state_layers.ROADS.get(name)
        if layer is None and name not in agency_signals.STATE_SIGNALS:
            known = ", ".join([*state_layers.ROADS, *agency_signals.STATE_SIGNALS])
            parser.error(f"--state-layer {path}: no layer is named {name}. Known: {known}")
        terms = layer.terms if layer else agency_signals.STATE_SIGNALS[name].terms
        if terms and name not in args.accept_terms:
            parser.error(f"--state-layer {path} needs --accept-terms {name}: {terms}")
        if layer is None:
            state_signals.append(path)
        elif layer.count:
            state_counts.append(path)
        if layer and (layer.speed or layer.lanes or layer.parse or name.startswith("hpms-")):
            state_roads.append(path)
    # Said before anything is written: a run with these names dozens of files.
    missing = [p for p in (*inputs, *args.volume, *args.hpms) if p and not p.exists()]
    if args.state_layer and missing:
        parser.error("no such file: " + ", ".join(map(str, missing)))
    if len(set(slugs)) != len(slugs):
        parser.error("a --state-layer is given twice")
    if any(name.startswith("penndot-road") for name in slugs) and (
        args.penndot or "penndot" in map(canonical_agency, args.volume_source)
    ):
        parser.error("PennDOT's whole-state --state-layer files replace --penndot and its --volume")

    reference = args.data_root / "reference"
    reference.mkdir(parents=True, exist_ok=True)

    print(f"installed {install_crossings(reference)}")

    if args.counties:
        target = reference / "counties.geojson"
        kept = install_counties(args.counties, target)
        print(f"wrote {target}: {kept} counties")

    if args.urban_areas:
        if not args.extract:
            parser.error("--urban-areas needs --extract")
        # The polygons, which each rebuild places its own ways in; the id list from this
        # extract too, read only by a rebuild image older than the polygons.
        target = reference / urban_areas.FILE_NAME
        kept = install_urban_areas(args.urban_areas, target)
        print(f"wrote {target}: {kept} urban areas")
        ids = urban_way_ids(args.extract, args.urban_areas)
        (reference / "urban-areas.json").write_text(json.dumps(ids))
        print(f"wrote {reference / 'urban-areas.json'}: {len(ids)} urban ways")

    if args.census_blocks or args.lodes_wac:
        if not (args.extract and args.census_blocks and args.lodes_wac):
            parser.error("--census-blocks and --lodes-wac go together, with --extract")
        target = reference / setting.FILE_NAME
        counted = install_setting(args.extract, args.census_blocks, args.lodes_wac, target)
        print(f"wrote {target}: people, homes and jobs around {counted} ways")

    if args.volume or state_counts:
        # Refused rather than defaulted, for the reason `source_tier` refuses an
        # agency it does not know: the agency name decides the precedence tier,
        # and the precedence tier decides which of two agencies wins on a road
        # they both cover. A default made that decision silently and made it
        # wrong in the common case - the default was `vdot`, so a DDOT file
        # installed without the flag was filed as state-tier counts and lost the
        # arbitration to VDOT on every District road, which is the exact
        # inversion the locality tier exists to prevent.
        if args.volume and not args.volume_source:
            parser.error(
                "--volume needs --volume-source: the agency decides the precedence tier, "
                f"and there is no safe default. Known agencies: {', '.join(sorted(SOURCE_TIERS))}"
            )
        sources = _per_volume(parser, "--volume-source", args.volume_source, args.volume, None)
        years = _per_volume(parser, "--volume-year", args.volume_year, args.volume, None)
        properties = _per_volume(parser, "--aadt-property", args.aadt_property, args.volume, "AADT")
        rows: list[dict] = []
        maryland_seen: set = set()
        for path, source, year, aadt_property in zip(
            args.volume, sources, years, properties, strict=True
        ):
            produced = volume_rows(path, source, year, aadt_property, maryland_seen)
            print(f"  {path}: {len(produced)} count lines from {source} ({source_tier(source)})")
            rows.extend(produced)
        for path in state_counts:
            rows.extend(state_volume_rows(path))
        if len({row["id"] for row in rows}) != len(rows):
            # The id is built to be unique, so this is a backstop rather than a
            # rule: it fires if the same file is given twice, which produces two
            # identical sets of counts and doubles nothing but the arbitration.
            parser.error(
                "two count lines share a feature id; `conflate` keys exclusivity on it, so "
                "one count would claim another's span. Was a --volume file given twice?"
            )
        (reference / "volume.json").write_text(json.dumps(rows))
        print(f"wrote {reference / 'volume.json'}: {len(rows)} count lines")

    street_layers = (
        args.roadway_block,
        args.baltimore_centerline,
        args.alexandria_streets,
        *args.fdot,
        *args.vdot_speed,
        *args.vdot_lanes,
        *args.penndot,
        *args.deldot,
        *args.wvdoh,
        *args.fl_county,
    )
    if any(street_layers) or state_roads:
        try:
            blocks = roadway_rows(
                args.roadway_block,
                args.baltimore_centerline,
                args.alexandria_streets,
                args.fdot,
                args.vdot_speed,
                args.vdot_lanes,
                args.penndot,
                args.deldot,
                args.wvdoh,
                args.fl_county,
            )
        except InternalOnlySource as refused:
            parser.error(str(refused))

        def road_blocks():
            yield from blocks
            for path in state_roads:
                kept = 0
                for row in state_road_rows(path):
                    kept += 1
                    yield row
                print(f"  {path}: {kept} street blocks ({state_layers.slug(path)})")

        try:
            written = write_rows(reference / "roadway.json", road_blocks())
        except ValueError as repeated:
            parser.error(f"two street blocks share an id: {repeated}")
        print(f"wrote {reference / 'roadway.json'}: {written} street blocks")

    if args.dc_pci:
        from routemaker import pavement

        year = args.dc_pci_fiscal_year or pavement.FISCAL_YEAR
        blocks = pavement.parse_layer(json.loads(args.dc_pci.read_text()), year)
        if len({block.feature_id for block in blocks}) != len(blocks):
            parser.error("two pavement blocks share an id")
        rows = [block.to_json() for block in blocks]
        (reference / "pavement.json").write_text(json.dumps(rows, separators=(",", ":")))
        print(f"wrote {reference / 'pavement.json'}: {len(rows)} pavement blocks (FY{year})")

    if args.ddot_bus_lanes:
        from pipeline import bus_lanes

        rows = bus_lanes.rows_from_layer(json.loads(args.ddot_bus_lanes.read_text()))
        if len({row["id"] for row in rows}) != len(rows):
            parser.error("two bus lane records share an id")
        for row in rows:
            bus_lanes.feature(row)  # refuses an incomplete record before anything is written
        target = reference / bus_lanes.FILE_NAME
        target.write_text(json.dumps(rows, separators=(",", ":")))
        print(f"wrote {target}: {len(rows)} bus lane records")

    if args.hpms:
        from routemaker import hpms

        def sections(paths):
            for path in paths:
                with gzip.open(path, "rt", encoding="utf-8") as lines:
                    yield from map(json.loads, lines)

        # One state in memory at a time: a whole state is up to a million sections.
        by_state: dict[str, list[Path]] = {}
        for path in args.hpms:
            first = next(sections([path]), None)
            if first is None:
                parser.error(f"{path} holds no section")
            by_state.setdefault(str(first["stateid"]), []).append(path)
        target = reference / hpms.FILE_NAME
        part = target.with_name(target.name + ".part")
        with gzip.open(part, "wt", encoding="utf-8") as out:
            for state, paths in sorted(by_state.items()):
                count = averages = 0
                for row in hpms.rows(sections(paths)):
                    out.write(json.dumps(row, separators=(",", ":")) + "\n")
                    count += 1
                    averages += row["average"]
                print(f"HPMS state {state}: {count} lines, {averages} look like area averages")
        part.replace(target)
        print(f"wrote {target}: {len(by_state)} states")

    if args.rustic_roads or args.scenic_byways:
        # Both sources in one file, written whole: a rerun with one flag replaces the
        # other's rows, so give both each time (docs/OPERATIONS.md, the Scenic layer).
        from routemaker import scenic

        rows = []
        try:
            for path, parse in (
                (args.rustic_roads, lambda doc: scenic.rustic_rows(doc, args.rustic_name_field)),
                (args.scenic_byways, lambda doc: scenic.byway_rows(doc, args.byway_name_field)),
            ):
                if path is None:
                    continue
                produced, dropped = parse(json.loads(path.read_text()))
                print(f"  {path}: {len(produced)} scenic lines, {dropped} records left out")
                rows.extend(produced)
        except scenic.LayerUnreadable as unreadable:
            parser.error(str(unreadable))
        if len({row["id"] for row in rows}) != len(rows):
            parser.error("two scenic lines share an id")
        (reference / "scenic.json").write_text(json.dumps(rows, separators=(",", ":")))
        print(f"wrote {reference / 'scenic.json'}: {len(rows)} scenic lines")

    if args.fl_trail_uses:
        # The trails Florida's Office of Greenways and Trails lists for biking
        # (`routemaker.trail_uses`; the owner, 2026-11-25), read by the rebuild's
        # override stage (`pipeline.trail_uses`).
        from routemaker import trail_uses

        rows, dropped = trail_uses.fl_ogt_rows(json.loads(args.fl_trail_uses.read_text()))
        if len({row["id"] for row in rows}) != len(rows):
            parser.error("two trail-use lines share an id")
        (reference / "trail-uses.json").write_text(json.dumps(rows, separators=(",", ":")))
        print(
            f"wrote {reference / 'trail-uses.json'}: {len(rows)} biking trail lines, "
            f"{dropped} records left out (not for bicycles)"
        )

    if args.nps_ncr_roads:
        # The NPS National Capital Region's road centerlines: which park roads are open to the
        # public's cars (`pipeline.nps_roads`; the owner, 2026-12-13), read by the rebuild's
        # 36 CFR 4.30 rule. A US federal work, public domain.
        from pipeline import nps_roads

        rows = nps_roads.rows(json.loads(args.nps_ncr_roads.read_text()))
        if len({row["id"] for row in rows}) != len(rows):
            parser.error("two NPS road lines share an id")
        target = reference / nps_roads.FILE_NAME
        target.write_text(json.dumps(rows, separators=(",", ":")))
        print(f"wrote {target}: {len(rows)} NPS road lines")

    signal_inputs = (
        (args.dc_signals, "ddot_rows", {}),
        (args.md_signals, "mdot_sha_rows", {}),
        (args.va_signals, "vdot_rows", {}),
        (args.arlington_signals, "arlington_rows", {}),
        (args.alexandria_signals, "alexandria_rows", {}),
        (args.alexandria_hawks, "alexandria_rows", {"kind": "hawk"}),
    )
    if state_signals or any(path for path, _parse, _options in signal_inputs):
        rows = []
        for path, parse, options in signal_inputs:
            if path is None:
                continue
            produced, dropped = getattr(agency_signals, parse)(
                json.loads(path.read_text()), **options
            )
            for reason, count in sorted(dropped.items()):
                print(f"  {path}: {count} records left out ({reason})")
            print(f"  {path}: {len(produced)} signals")
            rows.extend(produced)
        # In the table's order, a signal in two of an agency's lists read from the first.
        seen = {row["id"] for row in rows}
        order = list(agency_signals.STATE_SIGNALS)
        for path in sorted(state_signals, key=lambda p: order.index(state_layers.slug(p))):
            produced, dropped = agency_signals.STATE_SIGNALS[state_layers.slug(path)].rows(
                {"features": iter_features(path)}
            )
            for reason, count in sorted(dropped.items()):
                print(f"  {path}: {count} records left out ({reason})")
            new = [row for row in produced if row["id"] not in seen]
            seen.update(row["id"] for row in new)
            print(f"  {path}: {len(new)} signals, {len(produced) - len(new)} listed already")
            rows.extend(new)
        if len({row["id"] for row in rows}) != len(rows):
            parser.error("two signals share an id; was a signal file given twice?")
        hawks = sum(1 for row in rows if row["kind"] == "hawk")
        target = reference / agency_signals.FILE_NAME
        target.write_text(json.dumps(rows, separators=(",", ":")))
        print(f"wrote {target}: {len(rows)} signals ({hawks} HAWKs)")
        if args.md_signals is not None:
            # MDOT SHA's junction beacons, for `manage.py load_flashing_signals`.
            beacons = agency_signals.mdot_sha_beacons(json.loads(args.md_signals.read_text()), rows)
            for reason, count in sorted(beacons.pop("dropped").items()):
                print(f"  {args.md_signals}: {count} beacons left out ({reason})")
            target = reference / agency_signals.BEACONS_FILE_NAME
            target.write_text(json.dumps(beacons, separators=(",", ":")))
            print(f"wrote {target}: {len(beacons['rows'])} junction beacons")

    if args.bikeshare_trips is not None:
        # Capital Bikeshare's trips, routed into the popular corridors at the rebuild
        # (pipeline.bikeshare_corridors). Checked by the rebuild's own reader, so a bad
        # file is refused here, not after the segments are written.
        from pipeline import bikeshare_corridors

        try:
            trips = bikeshare_corridors.load(args.bikeshare_trips)
        except (ValueError, KeyError, TypeError) as error:
            parser.error(f"--bikeshare-trips: {args.bikeshare_trips}: {error}")
        if trips is None:
            parser.error(f"--bikeshare-trips: {args.bikeshare_trips} not found")
        target = reference / bikeshare_corridors.FILE_NAME
        shutil.copyfile(args.bikeshare_trips, target)
        print(f"wrote {target}: {len(trips.docks)} docks, {len(trips.pairs)} dock pairs")

    missing = [name for name in REQUIRED if not (reference / name).exists()]
    for name in missing:
        print(f"MISSING {reference / name}; the rebuild will refuse to run", file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
