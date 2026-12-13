"""The NPS National Capital Region's road centerlines, for the 36 CFR 4.30 rule
(`restricted_areas.nps_closures`).

The Service's own record of which park roads are open to the public's cars, read as data:
NCR Road Centerlines (Public View), item b7f8cb2a84ee42c4bab76549a5d6ec86, layer
<https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NCA_Road_Centerlines_(Public_View)/FeatureServer/0>,
a US federal work (17 USC 105), credited "National Park Service, National Capital Region"
(docs/SOURCES.md). It covers the region's park units (the C&O Canal, Rock Creek Park, the
GW Memorial Parkway, Catoctin, Prince William Forest, Manassas, Antietam ...), not
Shenandoah or Florida. Government data wins over OSM for this one attribute (the owner,
2026-12-13): `OPENTOPUBLIC`.

`<reference>/nps-roads.json`, one row per line part, `{"id", "open", "status", "surface",
"name", "unit", "coordinates"}`, written by `scripts/install_reference_data.py
--nps-ncr-roads`. Optional: without it the rule reads the OSM tags alone, and the load logs a
warning.

A judged way is matched to a line when most of its length (half or more) lies within
`MATCH_M` of lines with the same verdict, running the same rough bearing
(`conflation.conflate_blocks`, no name veto).
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from routemaker import agency_roads

from . import conflation
from .restricted_areas import NCR_BIKES, NCR_NOT_PUBLIC, NCR_PUBLIC

logger = logging.getLogger(__name__)

FILE_NAME = "nps-roads.json"
SOURCE = "nps-ncr-roads"
SOURCE_URL = (
    "https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/"
    "NCA_Road_Centerlines_(Public_View)/FeatureServer/0"
)
CREDIT = "National Park Service, National Capital Region"
# How far a way may lie from the line: the layer's lines are drawn to the road's middle.
MATCH_M = 15.0
# Of a way's length, how much one verdict's lines must cover.
MATCH_SHARE = 0.5
# `RDSTATUS` values that mean the road is not open now, whatever `OPENTOPUBLIC` says.
CLOSED_STATUS = frozenset({"temporarily closed", "decommissioned"})


class NpsRoadsInvalid(ValueError):
    """The installed file has a row without its id, its open value or its line."""


def verdict(open_to_public: str | None, status: str | None) -> str | None:
    """What one line says (`restricted_areas.NCR_*`), or None where the OSM tags decide
    ("Unknown", "Other", blank)."""
    value = (open_to_public or "").strip().lower()
    closed = (status or "").strip().lower() in CLOSED_STATUS
    if "yes pedestrians and bicycles" in value:
        return NCR_BIKES
    if value == "yes":
        return NCR_NOT_PUBLIC if closed else NCR_PUBLIC
    if value in ("no", "authorized vehicles only"):
        return NCR_NOT_PUBLIC
    return None


def rows(document: Mapping) -> list[dict]:
    """The layer's lines as installed rows, one per line part, from the GeoJSON as fetched."""
    out: list[dict] = []
    for index, feature in enumerate(document.get("features") or ()):
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        if geometry.get("type") == "LineString":
            parts = [geometry.get("coordinates") or []]
        elif geometry.get("type") == "MultiLineString":
            parts = geometry.get("coordinates") or []
        else:
            parts = []
        record = properties.get("OBJECTID", index)
        for n, part in enumerate(p for p in parts if len(p) >= 2):
            out.append(
                {
                    "id": f"{SOURCE}-{record}-{n}",
                    "open": properties.get("OPENTOPUBLIC"),
                    "status": properties.get("RDSTATUS"),
                    "surface": properties.get("RDSURFACE"),
                    "name": properties.get("RDNAME"),
                    "unit": properties.get("UNITCODE"),
                    "coordinates": [[round(x, 7), round(y, 7)] for x, y, *_ in part],
                }
            )
    return out


@dataclass(frozen=True)
class NpsRoads:
    features: tuple[conflation.RoadFeature, ...] = ()
    # Line id -> its verdict (`verdict`), None where the OSM tags decide.
    verdicts: Mapping[str, str | None] = field(default_factory=dict)


def load(path: Path) -> NpsRoads:
    if not path.exists():
        logger.warning(
            "%s is absent, so the NPS rule (36 CFR 4.30) reads only the OSM tags for whether "
            "a park road is open to the public's cars. Install it with "
            "scripts/install_reference_data.py --nps-ncr-roads",
            path,
        )
        return NpsRoads()
    return from_rows(json.loads(path.read_text()), str(path))


def from_rows(document: Sequence[Mapping], where: str = FILE_NAME) -> NpsRoads:
    features = []
    verdicts: dict[str, str | None] = {}
    for row in document:
        missing = [key for key in ("id", "coordinates") if key not in row]
        if missing:
            raise NpsRoadsInvalid(f"{where}: record {row.get('id')!r}: no {', '.join(missing)}")
        features.append(
            conflation.RoadFeature(
                feature_id=row["id"],
                coordinates=[tuple(c) for c in row["coordinates"]],
                facts=agency_roads.RoadFacts(agency=SOURCE, name=row.get("name")),
            )
        )
        verdicts[row["id"]] = verdict(row.get("open"), row.get("status"))
    return NpsRoads(tuple(features), verdicts)


def match(
    ways: Sequence[tuple[int, Sequence[tuple[float, float]]]], roads: NpsRoads
) -> dict[int, str]:
    """Way id -> the verdict (`restricted_areas.NCR_*`) of the lines it lies along, where
    one verdict's lines cover at least `MATCH_SHARE` of it within `MATCH_M`; a way the lines
    say nothing decisive of is left out."""
    if not roads.features or not ways:
        return {}
    entries = [
        (way_id, coordinates, False) for way_id, coordinates in ways if len(coordinates) >= 2
    ]
    result = conflation.conflate_blocks(
        entries, roads.features, None, max_separation_m=MATCH_M, min_coverage=MATCH_SHARE
    )
    found: dict[int, str] = {}
    for way_id, shares in result.matched.items():
        by_verdict: dict[str | None, float] = defaultdict(float)
        for share in shares:
            by_verdict[roads.verdicts.get(share.feature_id)] += share.share
        best, covered = max(by_verdict.items(), key=lambda item: item[1])
        if best is not None and covered >= MATCH_SHARE:
            found[way_id] = best
    logger.info(
        "NPS NCR road data: %d judged ways matched (%d public, %d bicycles, %d not public)",
        len(found),
        sum(1 for v in found.values() if v == NCR_PUBLIC),
        sum(1 for v in found.values() if v == NCR_BIKES),
        sum(1 for v in found.values() if v == NCR_NOT_PUBLIC),
    )
    return found
