"""The public data download: what each row says, and what the licences keep out of it.

The owner, 2026-11-05: "In our documentation is it possible to offer a link to download all
of our data in common formats that could be readable by gis and the like?", then, of where
the files live, "GitHub Releases" (one data release per map rebuild), and of every source
without a licence that lets us pass it on: "For anything we don't hava license on, just link
to it." `core.open_data_export` reads the live map tables and writes the files; this module
is the part with no database in it, so every licence rule below is tested on plain rows.

The download is an ODbL derivative database (PLAN.md, "Licensing"): it is built on
OpenStreetMap, so it goes out under ODbL 1.0 with the credits of every other source in it.

Every level is RouteMaker's own, as the map shows it. The owner, 2026-11-05: "For Maryland,
we have used our ratings and only consulted the state numbers for agreement. There's only
additional scrutiny if there's disagreement. We can cite all these agency data as fair use.",
then "In our why's" and "Same with arlington". So an agency's figures reach the download
only as the map's "Why" notes cite them, as written; no column carries a source we have no
licence for. Kept out of the columns, and linked instead (`LINKED_NOT_INCLUDED`):

- **Maryland's state layers**: MDOT SHA's traffic counts (`aadt` is blank where the count
  held is Maryland's, and `md_count_linked` says so), its Bicycle LTS (no column, as
  Montgomery's and DDOT's have) and its scenic byway names (left out of `scenic`).
- **PennDOT, DelDOT and WVDOH** (the owner, 2026-12-22: used and cited, a link only here): their
  traffic counts, speed limits and lanes (`speed_mph`, `lanes`, `lanes_fewer` and `aadt` are blank
  where theirs, and so is `rule`, which quotes them).
- **VDOT**, the same way (the owner, 2026-12-31: "Link only"): its disclaimer says the files are
  for the official business of Virginia.
- **Every other road agency not in `OPEN_ROAD_AGENCIES`**, New Jersey's counts among them, the same
  way: a new agency's figures stay out until its license is read and it is added there.
- **The state, county and city files in `linked_sources.csv`**, most read only by the raters (the
  owner, 2026-12-31: "Having links to them and also the included sources should be in the data
  releases"). Links only; a state's rows go out once the map covers it.
- **Arlington County's Bike Comfort Index**: cited in the Why notes only.
- **Capital Bikeshare** trip data (its licence agreement forbids handing it on as a
  dataset): the modelled trips and the popular-corridor class are not exported.
- Live closure feeds, which change by the hour; the app is the place for those.

Nothing here reads a ride, a rider or the server: the inputs are segment rows and the
rack file, and `core.open_data_export` reads nothing else.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Mapping
from pathlib import Path

from . import agency_lts
from .stress import ESTIMATED_RULE

# A level as a number a GIS can colour by: 1 to 4.5 in half steps, and 5 for Avoid.
AVOID_LEVEL = 5.0

# The agency whose layers stay out until Maryland's waiver (PLAN.md, "Licensing").
MARYLAND = "mdot-sha"

# The road agencies whose figures go out, by their names in `volume_source` and `attr_sources`:
# each has an open license or a public domain rule (docs/SOURCES.md),
# and a line in `INCLUDED`. Any other agency's are used and cited, and only linked here.
OPEN_ROAD_AGENCIES = frozenset(
    {
        "ddot",
        "dc-roadway-block",
        "baltimore-centerline",
        "alexandria-transport-streets",
        "fdot",
        "fdot-rci",
        "fl-lee",
        "fl-sarasota",
        "fl-hillsborough",
        "fl-miami-dade",
        "fl-palm-beach",
        "fl-orlando",
        "fl-st-pete",
        "hpms",
        "nps-ncr-roads",
    }
)
# What `attr_sources` says where no agency gave the value.
NOT_AN_AGENCY = frozenset({None, "osm", "default", "owner override"})

# The open agencies whose own levels the download carries beside ours.
AGENCY_COLUMNS = {"moco": "moco_lts", "ddot": "ddot_lts"}

# How `rated_by` names who set a way's level.
RATED_BY_WORDS = {
    agency_lts.OWNER: "owner (reviewed)",
    agency_lts.COMMUNITY: "community (reviewed)",
    agency_lts.FORMULA_USED: "formula",
    agency_lts.MODEL_USED: "trained model's estimate",
    "rural floor": "formula, rural floor",
    "service road": "formula, service-road step",
    agency_lts.PAINTED_LANE_USED: "formula, painted-lane rule",
}
# The owner, 2026-11-05: "Our map levels are described based on the best available evidence
# blinded to agency ratings and then compared to the local agency ratings. When they differ
# they are scruitinized more, when they match, then it's futher supported.", and "I had the
# whole map reviewed" (the region review of 2026-11-01, which wrote a row only where it
# changed a level). So every level here is the map's, and `rated_by` says, agency by agency,
# whether it agrees ("if our methodology agrees with MD SHA, we state our methodology and
# that it's in agreement").
AGREES = "agrees with {name}"
# A level the review kept where it matched an agency's (no row written).
REVIEWED = "reviewed"
DIFFERS = "{name} differs"


def level_of(tier: int | None, half: bool | None) -> float | None:
    """A tier and its half flag as one number: 2 and True is 2.5; 5 is Avoid."""
    if tier is None:
        return None
    return float(tier) + (0.5 if half and tier < 5 else 0.0)


def level_text(level: float | None) -> str:
    """'LTS 2.5', 'Avoid', or '' where there is no level."""
    if level is None:
        return ""
    if level >= AVOID_LEVEL:
        return "Avoid"
    return f"LTS {level:g}"


def public_note(note: str | None, display: str | None) -> str | None:
    """The approved "Why" note the map shows on a click, as written (its citations of an
    agency's figures included, the owner, 2026-11-05), when its display is `map`. A
    `route_only` note is shown on routes and on the road's own card, but stays out of the
    release."""
    if not note or display != "map":
        return None
    return note


def open_scenic(text: str | None) -> str | None:
    """The scenic designations without Maryland's byway names (`routemaker.scenic`: every
    "... Byway" is MDOT SHA's)."""
    if not text:
        return None
    kept = [part for part in text.split(" · ") if not part.rstrip().endswith("Byway")]
    return " · ".join(kept) or None


def formula_level(row: Mapping) -> float | None:
    """Our formula's own level for the way, before any agency's rating or reviewed row: the
    classifier's tier as `stress_ratings` records it, else as the reviewed row records it
    (`stress_computed_tier`), else the level itself (nothing replaced the formula's)."""
    ratings = row.get("stress_ratings")
    if isinstance(ratings, Mapping) and ratings.get("formula") is not None:
        return level_of(ratings["formula"], ratings.get("formula_half"))
    if row.get("stress_adjustment_id"):
        return level_of(row.get("stress_computed_tier"), False)
    if _estimated(row):
        return None
    return level_of(row.get("stress_tier"), row.get("stress_half"))


def _estimated(row: Mapping) -> bool:
    """Whether the level is our trained model's (`pipeline.street_estimates`)."""
    return ESTIMATED_RULE in str(row.get("stress_rule") or "")


def _source(row: Mapping) -> str | None:
    """Who set the map's level: an override row's source, else `stress_ratings.used`."""
    ratings = row.get("stress_ratings") or {}
    used = ratings.get("used") if isinstance(ratings, Mapping) else None
    adjustment = row.get("stress_adjustment_id")
    if not adjustment and _estimated(row):
        return agency_lts.MODEL_USED
    return agency_lts.adjustment_source(adjustment) if adjustment else used


def agency_used(row: Mapping) -> bool:
    """Whether the map's level on the way is an agency's level, kept by the review (the
    owner's region review of 2026-11-01 wrote a row only where it changed a level)."""
    return _source(row) in agency_lts.AGENCIES


def download_level(row: Mapping) -> float | None:
    """The level the download gives the way: the map's, which is the reviewed level (the
    owner, 2026-11-05: "I had the whole map reviewed")."""
    return level_of(row.get("stress_tier"), row.get("stress_half"))


def agency_agreement(row: Mapping, level: float | None) -> list[str]:
    """For each agency that rates the way (a ban aside), whether its published level, on our
    scale, matches ours."""
    ratings = row.get("stress_ratings")
    if level is None or not isinstance(ratings, Mapping):
        return []
    words = []
    for held in ratings.get("agencies", ()):
        agency, published = held.get("agency"), held.get("level")
        if agency not in agency_lts.AGENCIES or published is None:
            continue
        if agency_lts.PROHIBITING_LEVELS.get(agency) == float(published):
            continue
        same = agency_lts.map_level(agency, float(published)) == level
        words.append((AGREES if same else DIFFERS).format(name=agency_lts.source_name(agency)))
    return words


def rated_by(row: Mapping) -> str:
    """How the download's level was set, in words, and which agencies agree: "owner
    (reviewed); agrees with DDOT", "formula; MDOT SHA differs", "formula, rural floor"."""
    source = _source(row)
    if source in agency_lts.AGENCIES:
        base = REVIEWED
    else:
        base = RATED_BY_WORDS.get(source or "", RATED_BY_WORDS[agency_lts.FORMULA_USED])
    agreement = agency_agreement(row, download_level(row))
    return "; ".join([base, *agreement])


def agency_levels(row: Mapping) -> dict[str, float | None]:
    """The open agencies' own published levels on the way (never Maryland's)."""
    out: dict[str, float | None] = dict.fromkeys(AGENCY_COLUMNS.values())
    ratings = row.get("stress_ratings") or {}
    for held in ratings.get("agencies", ()) if isinstance(ratings, Mapping) else ():
        column = AGENCY_COLUMNS.get(held.get("agency"))
        if column is not None and held.get("level") is not None:
            out[column] = float(held["level"])
    return out


def access_words(code: str | None, words: Mapping[str, tuple[bool, str]]) -> str | None:
    """A way's bike-access code in words, as the road panel says it
    (`core.segment_info.ACCESS_WORDS`)."""
    if not code:
        return None
    known = words.get(code)
    return known[1] if known else code


# The road layer's columns, in order, with their GeoPackage types. The README documents
# each (`FIELD_NOTES`); a test holds the two lists together.
ROAD_FIELDS: tuple[tuple[str, str], ...] = (
    ("osm_way_id", "INTEGER"),
    ("ordinal", "INTEGER"),
    ("lts", "REAL"),
    ("lts_text", "TEXT"),
    ("rated_by", "TEXT"),
    ("formula_lts", "REAL"),
    ("why", "TEXT"),
    ("rule", "TEXT"),
    ("facility", "TEXT"),
    ("trail", "BOOLEAN"),
    ("unpaved", "BOOLEAN"),
    ("rough", "BOOLEAN"),
    ("lit", "BOOLEAN"),
    ("speed_mph", "INTEGER"),
    ("lanes", "INTEGER"),
    ("lanes_fewer", "INTEGER"),
    ("oneway", "BOOLEAN"),
    ("aadt", "INTEGER"),
    ("aadt_year", "INTEGER"),
    ("aadt_source", "TEXT"),
    ("moco_lts", "REAL"),
    ("ddot_lts", "REAL"),
    ("bike_access", "TEXT"),
    ("car_free_when", "TEXT"),
    ("map_class", "TEXT"),
    ("trail_name", "TEXT"),
    ("sidepath_name", "TEXT"),
    ("mtb_only", "BOOLEAN"),
    ("mtb_level", "INTEGER"),
    ("mtb_name", "TEXT"),
    ("walk_bike", "BOOLEAN"),
    ("hazard", "TEXT"),
    ("scenic", "TEXT"),
    ("md_count_linked", "BOOLEAN"),
    ("aadt_estimate", "INTEGER"),
    ("aadt_estimate_low", "INTEGER"),
    ("aadt_estimate_high", "INTEGER"),
    ("aadt_estimate_source", "TEXT"),
    ("aadt_estimate_average", "BOOLEAN"),
)


def traffic_estimate(row: Mapping) -> dict:
    """The traffic estimate of a road no agency counted (`pipeline.traffic_estimates`). Blank
    where Maryland's counts or its report to the federal data went into it, as its counts are
    until its waiver."""
    found = row.get("volume_estimate")
    found = json.loads(found) if isinstance(found, str) else found or {}
    if found.get("maryland") or row.get("volume_aadt") is not None:
        found = {}
    return {
        "aadt_estimate": found.get("aadt"),
        "aadt_estimate_low": found.get("low"),
        "aadt_estimate_high": found.get("high"),
        "aadt_estimate_source": found.get("source"),
        "aadt_estimate_average": bool(found.get("average")) if found else None,
    }


def linked_attributes(row: Mapping) -> frozenset[str]:
    """Which of `maxspeed`, `lanes` and `oneway` came from an agency that is only linked."""
    sources = row.get("attr_sources")
    sources = json.loads(sources) if isinstance(sources, str) else sources or {}
    return frozenset(
        key
        for key in ("maxspeed", "lanes", "oneway")
        if sources.get(key) not in OPEN_ROAD_AGENCIES | NOT_AN_AGENCY
    )


def road_row(row: Mapping, access: Mapping[str, tuple[bool, str]]) -> dict:
    """One segment row as the download carries it (`ROAD_FIELDS`, geometry aside)."""
    md_count = row.get("volume_source") == MARYLAND
    # A count with no source named is nobody's we can credit, so it stays out too.
    no_count = row.get("volume_source") not in OPEN_ROAD_AGENCIES
    linked = linked_attributes(row)
    level = download_level(row)
    out = {
        "osm_way_id": row["osm_way_id"],
        "ordinal": row["ordinal"],
        "lts": level,
        "lts_text": level_text(level),
        "rated_by": rated_by(row),
        "formula_lts": formula_level(row),
        "why": public_note(row.get("stress_adjustment_note"), row.get("stress_adjustment_display")),
        # Where the level is an agency's, kept by the review, the rule names the agency's
        # record (its level and counts), which goes out only as a cited Why note.
        # The rule also quotes the speed and lanes it read.
        "rule": None if agency_used(row) or linked else row.get("stress_rule"),
        "facility": row.get("facility"),
        "trail": row.get("is_trail_class"),
        "unpaved": row.get("is_unpaved"),
        "rough": row.get("is_rough"),
        "lit": row.get("lit"),
        "speed_mph": None if "maxspeed" in linked else row.get("road_speed_mph"),
        "lanes": None if "lanes" in linked else row.get("road_lanes"),
        "lanes_fewer": None if "lanes" in linked else row.get("road_lanes_fewer"),
        "oneway": None if "oneway" in linked else row.get("road_oneway"),
        "aadt": None if no_count else row.get("volume_aadt"),
        "aadt_year": None if no_count else row.get("volume_year"),
        "aadt_source": None if no_count else row.get("volume_source"),
        **agency_levels(row),
        "bike_access": access_words(row.get("bike_access_reason"), access),
        "car_free_when": ", ".join(row.get("car_free_when") or ()) or None,
        "map_class": row.get("map_class"),
        "trail_name": row.get("trail_name"),
        "sidepath_name": row.get("sidepath_name"),
        "mtb_only": row.get("mtb_only"),
        "mtb_level": row.get("mtb_level"),
        "mtb_name": row.get("mtb_name"),
        "walk_bike": row.get("walk_bike"),
        "hazard": row.get("hazard"),
        "scenic": open_scenic(row.get("scenic")),
        "md_count_linked": md_count,
        **traffic_estimate(row),
    }
    return out


OWNER_ROW_FIELDS: tuple[tuple[str, str], ...] = (
    ("row_id", "TEXT"),
    ("rated_by", "TEXT"),
    ("lts", "REAL"),
    ("lts_text", "TEXT"),
    ("formula_lts", "REAL"),
    ("change", "TEXT"),
    ("category", "TEXT"),
    ("why", "TEXT"),
    ("ways", "INTEGER"),
    ("length_mi", "REAL"),
)


def owner_row(row: Mapping) -> dict:
    """One rating row (every way it covers, collected). `formula` and `formula_half` are
    the formula's level on its ways (`stress_ratings`), where an agency rated them; the tier
    before the row (`computed_tier`) is the formula's only where none did."""
    way = {
        "stress_adjustment_id": row["row_id"],
        "stress_tier": row.get("tier"),
        "stress_half": row.get("half"),
        "stress_computed_tier": row.get("computed_tier"),
        "stress_ratings": None
        if row.get("formula") is None
        else {"formula": row["formula"], "formula_half": row.get("formula_half")},
    }
    level = download_level(way)
    return {
        "row_id": row["row_id"],
        "rated_by": rated_by(way),
        "lts": level,
        "lts_text": level_text(level),
        "formula_lts": formula_level(way),
        "change": row.get("direction"),
        "category": row.get("category"),
        "why": public_note(row.get("note"), row.get("display")),
        "ways": row.get("ways"),
        "length_mi": None if row.get("length_m") is None else round(row["length_m"] / 1609.344, 3),
    }


TRAIL_FIELDS: tuple[tuple[str, str], ...] = (
    ("name", "TEXT"),
    ("length_mi", "REAL"),
    ("length_km", "REAL"),
    ("unpaved_share", "REAL"),
    ("ways", "INTEGER"),
)


def trail_row(row: Mapping) -> dict:
    length_m = row.get("length_m") or 0.0
    return {
        "name": row["name"],
        "length_mi": round(length_m / 1609.344, 2),
        "length_km": round(length_m / 1000, 2),
        "unpaved_share": None
        if row.get("unpaved_share") is None
        else round(row["unpaved_share"], 3),
        "ways": row.get("ways"),
    }


# The raters' junction ratings (`core.models.JunctionRater`, the 2026-11-19 junction run): one
# point per OSM node of a rated junction (a divided road's carriageways share one junction id).
# The owner, 2026-11-20: "Add Junction pricing to the data release".
JUNCTION_FIELDS: tuple[tuple[str, str], ...] = (
    ("junction", "TEXT"),
    ("osm_node_id", "INTEGER"),
    ("control", "TEXT"),
    ("cross_lts", "REAL"),
    ("cross_delay_s", "REAL"),
    ("left_lts", "REAL"),
    ("left_delay_s", "REAL"),
    ("along_lts", "REAL"),
    ("along_delay_s", "REAL"),
    ("level_from", "TEXT"),
)


def _rounded(value: float | None, places: int) -> float | None:
    return None if value is None else round(value, places)


def junction_row(row: Mapping) -> dict:
    out = {
        "junction": row["junction"],
        "osm_node_id": row["node"],
        "control": row.get("control") or None,
    }
    for move in ("cross", "left", "along"):
        out[f"{move}_lts"] = _rounded(row.get(f"{move}_stress"), 1)
        out[f"{move}_delay_s"] = _rounded(row.get(f"{move}_delay_s"), 1)
    out["level_from"] = "trained model" if row.get("by_model") else "AI raters"
    return out


# The racks file (`scripts/build_bike_parking.py`): one layer a source, so each keeps its
# own licence. Ids are "dc<n>" (DDOT), "bc"/"bs"/"ba"<n> (Baltimore City DOT), and "n"/"w"
# plus an OSM id (OpenStreetMap).
RACK_LAYERS = ("racks_ddot", "racks_baltimore", "racks_osm")
RACK_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "racks_ddot": (("ddot_id", "TEXT"), ("racks", "INTEGER")),
    "racks_baltimore": (("bcdot_id", "TEXT"), ("racks", "INTEGER"), ("covered", "BOOLEAN")),
    "racks_osm": (
        ("osm_type", "TEXT"),
        ("osm_id", "INTEGER"),
        ("capacity", "INTEGER"),
        ("kind", "TEXT"),
        ("covered", "BOOLEAN"),
        ("name", "TEXT"),
    ),
}
_KIND = {"l": "lockers", "b": "building or room", "s": "stands"}
_OSM_TYPE = {"n": "node", "w": "way"}


def rack_layer(point_id: str) -> str | None:
    if point_id.startswith("dc"):
        return "racks_ddot"
    if point_id[:2] in ("bc", "bs", "ba"):
        return "racks_baltimore"
    if point_id[:1] in _OSM_TYPE and point_id[1:].isdigit():
        return "racks_osm"
    return None


LAYER_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "roads": ROAD_FIELDS,
    "rating_rows": OWNER_ROW_FIELDS,
    "trails": TRAIL_FIELDS,
    "junctions": JUNCTION_FIELDS,
    **RACK_FIELDS,
}


def rack_rows(points: Iterable[Mapping]) -> dict[str, list[tuple[dict, float, float]]]:
    """The rack file's points by layer: (fields, lon, lat)."""
    out: dict[str, list[tuple[dict, float, float]]] = {name: [] for name in RACK_LAYERS}
    for p in points:
        layer = rack_layer(str(p.get("id", "")))
        if layer is None:
            continue
        pid = str(p["id"])
        if layer == "racks_ddot":
            fields = {"ddot_id": pid[2:], "racks": p.get("r")}
        elif layer == "racks_baltimore":
            fields = {"bcdot_id": pid, "racks": p.get("r"), "covered": p.get("cv") == 1}
        else:
            fields = {
                "osm_type": _OSM_TYPE[pid[0]],
                "osm_id": int(pid[1:]),
                "capacity": p.get("c"),
                "kind": _KIND.get(p.get("k") or "s"),
                "covered": p.get("cv") == 1,
                "name": p.get("n"),
            }
        out[layer].append((fields, float(p["x"]), float(p["y"])))
    return out


# What each layer is, for the GeoPackage's contents table and the README.
LAYER_DESCRIPTIONS = {
    "roads": "Every way RouteMaker rates, one row per segment: traffic stress (LTS) and why.",
    "rating_rows": "The reviewed rating rows (raters and community), each with every way it "
    "covers.",
    "trails": "The named long trails the zoomed-out map draws, one row per trail name.",
    "junctions": "The junction ratings the router prices junctions by: for each movement, a "
    "stress level and the seconds a rider loses there, one row per OSM node of a rated junction.",
    "racks_ddot": "DDOT Public Bike Racks (DC Open Data, CC BY 4.0).",
    "racks_baltimore": "Baltimore City DOT bike racks and scooter corrals with racks "
    "(Baltimore City Code Art. 1 §9-1(h)).",
    "racks_osm": "Bike parking mapped in OpenStreetMap (ODbL 1.0).",
}

# Each field in words, for the README.
FIELD_NOTES = {
    "osm_way_id": "The OpenStreetMap way id (https://www.openstreetmap.org/way/<id>).",
    "ordinal": "The segment's place along its way, from 0 (ways are cut at junctions).",
    "lts": "Level of traffic stress: 1 (calmest) to 4.5 in half steps, 5 = Avoid.",
    "lts_text": "The level in words: 'LTS 2.5' or 'Avoid'.",
    "rated_by": "How the level was set (formula and its rules; our trained model's estimate; owner "
    "or community, a reviewed rating row; reviewed, a level the review kept), then whether each "
    "agency that rates the road agrees or differs.",
    "why": "The reviewed note the map shows for the road, where there is one; agency figures "
    "in it are cited.",
    "rule": "The formula's rule for the level, in words (blank where the review kept a level "
    "an agency also gives, or where it quotes a speed or lanes left out).",
    "facility": "Bike facility: path, protected, lane or none.",
    "trail": "True for a path or trail (no motor traffic).",
    "unpaved": "True where unpaved, false where paved, blank where not mapped.",
    "rough": "True where the surface is mapped as rough.",
    "lit": "Street lighting as mapped (blank where not mapped).",
    "speed_mph": "The speed limit read, mph (blank where none is on record, or where it is "
    "from an agency only linked in the README).",
    "lanes": "Through lanes as read: in the busier direction of a two-way road (the same each "
    "way unless lanes_fewer says otherwise), or in the one direction of a one-way road "
    "(blank where unknown, or from an agency only linked in the README).",
    "lanes_fewer": "Through lanes in the other direction of a two-way road, where it has fewer "
    "than lanes (blank where the two are the same, on a one-way road, or where lanes is left out).",
    "oneway": "True for a one-way road (blank where only a linked agency says).",
    "aadt": "Annual average daily traffic, both directions (blank where none, or where it is "
    "from an agency only linked in the README).",
    "aadt_year": "The year of that count.",
    "aadt_source": "Who published the count: ddot, dc-roadway-block (DDOT's too) or fdot.",
    "moco_lts": "Montgomery County Planning's own Bicycle LTS for the way, where it rates it.",
    "ddot_lts": "DDOT's 2020 Level of Traffic Stress for the way, where it rates it.",
    "bike_access": "Why bicycles may not use the way (or why it was reopened), in words.",
    "car_free_when": "The ride times when the road is closed to cars (weekends, for one).",
    "map_class": "How the map draws it: road, alley, barred (no bikes) or hidden (not drawn).",
    "trail_name": "The long trail the way is part of.",
    "sidepath_name": "An unnamed path's name from the street beside it.",
    "mtb_only": "A mountain-bike trail, routed only by the mountain-bike ride types.",
    "mtb_level": "Singletrack difficulty, 1 to 4 (from mtb:scale).",
    "mtb_name": "A mountain-bike trail's name.",
    "walk_bike": "A short connector where riders walk their bikes.",
    "hazard": "Known hazards: cobbles, rails, a trail shared with ATVs (atv).",
    "scenic": "Scenic designations (rustic roads, East Coast Greenway, US Bike Routes).",
    "md_count_linked": "True where the traffic count used is Maryland's (MDOT SHA), left out "
    "of aadt and linked in the README.",
    "aadt_estimate": "Daily traffic estimated for a road no agency counted. Not a count, and no "
    "level is set from it (blank where counted, where there is none, or where it rests on "
    "Maryland's data).",
    "aadt_estimate_low": "The low end of the usual range (census and roads estimates only).",
    "aadt_estimate_high": "The high end of the usual range (census and roads estimates only).",
    "aadt_estimate_source": "hpms (the state's figure in FHWA's Highway Performance Monitoring "
    "System 2024), census (typical of counted roads of the same type with about as many homes and "
    "jobs nearby) or roads (typical of counted roads of the same type).",
    "aadt_estimate_average": "True where the hpms figure looks like one average for many roads.",
    "row_id": "The reviewed row's id, stable across map rebuilds.",
    "formula_lts": "The starting estimate from the published LTS tables, before any rater's row.",
    "change": "Whether the row raised (up) or lowered (down) the formula's level.",
    "category": "What the row is about: speed, road conditions, driver behaviour, ...",
    "ways": "How many OSM ways it covers.",
    "length_mi": "Length in miles.",
    "length_km": "Length in kilometres.",
    "name": "The name.",
    "unpaved_share": "The share of its length that is unpaved, 0 to 1.",
    "junction": "The junction's id; a divided road's carriageway nodes share one.",
    "osm_node_id": "The OpenStreetMap node id (https://www.openstreetmap.org/node/<id>).",
    "control": "The traffic control OpenStreetMap tags there, as the raters read it.",
    "cross_lts": "Stress of riding straight across the busiest road, 1 to 4.5, 5 = Avoid "
    "(blank where the move can't be made).",
    "cross_delay_s": "Seconds a rider loses crossing it, as rated (the router scales its own "
    "measured waits by these).",
    "left_lts": "Stress of turning left off or onto the busiest road.",
    "left_delay_s": "Seconds a rider loses on that left, as rated.",
    "along_lts": "Stress of riding straight on along the busiest road past the junction.",
    "along_delay_s": "Seconds a rider loses riding along, as rated.",
    "level_from": "AI raters, or our trained model where no rater has rated the junction.",
    "ddot_id": "DDOT's rack id.",
    "bcdot_id": "Baltimore City's rack id (bc = installed rack, bs = corral, ba = 2021 inventory).",
    "racks": "Number of racks.",
    "covered": "True where covered.",
    "osm_type": "node or way.",
    "osm_id": "The OpenStreetMap id.",
    "capacity": "Bikes it holds, as mapped.",
    "kind": "stands, lockers, or a building or room.",
}

# Sources we have no licence to pass on: linked, not included (the owner, 2026-11-05).
ARLINGTON_BCI_URL = (
    "https://services1.arcgis.com/JrtUzVcH8S2wnzVH/arcgis/rest/services/"
    "Bike_Comfort_Index/FeatureServer/0"
)
LINKED_ROADS_WHY = "Not included as data, blank where theirs; a Why note may cite a figure."
LINKED_NOT_INCLUDED: tuple[tuple[str, str, str], ...] = (
    (
        "MDOT SHA Annual Average Daily Traffic (Maryland traffic counts)",
        "https://www.arcgis.com/home/item.html?id=77010abe7558425997b4fcdab02e2b64",
        "Not included as data; a Why note may cite a count.",
    ),
    (
        "Maryland Bicycle Level of Traffic Stress (MDOT)",
        "https://www.arcgis.com/home/item.html?id=fc3c7b650076475ba9a4b0232f6d8655",
        "Consulted for agreement with our ratings; not included as data, cited in Why notes.",
    ),
    (
        "MDOT SHA Scenic Byways",
        "https://www.arcgis.com/home/item.html?id=dc571b56e48a4f4292986c97a119e88a",
        "Not included as data.",
    ),
    (
        "PennDOT road records (Pennsylvania speeds, lanes and traffic counts)",
        "https://gis.penndot.gov/arcgis/rest/services/opendata",
        LINKED_ROADS_WHY,
    ),
    (
        "DelDOT road inventory (Delaware speeds, lanes and traffic counts)",
        "https://enterprise.firstmap.delaware.gov/arcgis/rest/services/Transportation/",
        LINKED_ROADS_WHY,
    ),
    (
        "WVDOH road inventory (West Virginia speeds, lanes and traffic counts)",
        "https://gis.transportation.wv.gov/arcgis/rest/services/Roads_And_Highways/"
        "Publication_LRS/MapServer",
        LINKED_ROADS_WHY,
    ),
    (
        "VDOT road records (Virginia speeds, lanes and traffic counts)",
        "https://www.virginiaroads.org/",
        LINKED_ROADS_WHY,
    ),
    (
        "Arlington County Bike Comfort Index",
        ARLINGTON_BCI_URL,
        "Not included as data; our Arlington ratings are, their Why notes cite it, and the "
        "comparison counts miles only.",
    ),
    (
        "Capital Bikeshare system data",
        "https://capitalbikeshare.com/data-license-agreement",
        "Its licence agreement forbids handing the data on as a dataset.",
    ),
    (
        "Live closures (DDOT permits, MPD, AlertDC, work zones)",
        "https://opendata.dc.gov",
        "They change by the hour: the app shows them live, from each agency's own feed.",
    ),
)

# The same sources in the same order, for `sources.csv`: (state, publisher, use, license).
LINKED_TERMS: tuple[tuple[str, str, str, str], ...] = (
    ("MD", "MDOT SHA", "counts", "Maryland iMAP terms"),
    ("MD", "MDOT SHA", "comparison with our ratings", "Maryland iMAP terms"),
    ("MD", "MDOT SHA", "scenic roads", "Maryland iMAP terms"),
    ("PA", "PennDOT", "speeds, lanes, counts", "none stated"),
    ("DE", "DelDOT", "speeds, lanes, counts", "none stated"),
    ("WV", "WVDOH", "speeds, lanes, counts", "disclaimer only"),
    ("VA", "VDOT", "speeds, lanes, counts", "for the official business of Virginia"),
    ("VA", "Arlington County", "comparison with our ratings", "not confirmed"),
    ("", "Capital Bikeshare", "popular corridors", "forbids handing the data on as a dataset"),
    ("", "Several agencies", "live closures in the app", "each agency's own"),
)

ODBL_URL = "https://opendatacommons.org/licenses/odbl/1-0/"
# Every source whose data is in the files: (publisher, what of it, license, link).
INCLUDED: tuple[tuple[str, str, str, str], ...] = (
    (
        "© OpenStreetMap contributors",
        "every road and path",
        "ODbL 1.0",
        "https://www.openstreetmap.org/copyright",
    ),
    (
        "DC Open Data: DDOT",
        "Roadway Block, 2024 Traffic Volume, Public Bike Racks, DDOT Level of Traffic Stress 2020",
        "CC BY 4.0, adapted",
        "https://opendata.dc.gov/",
    ),
    (
        "City of Baltimore, Department of Transportation",
        "street centerline, bike facilities, bike racks",
        "open, Baltimore City Code Art. 1 §9-1(h)",
        "https://data.baltimorecity.gov/",
    ),
    (
        "Montgomery County Planning Department",
        "Bicycle Level of Traffic Stress, Rustic Roads",
        "open, with attribution",
        "https://www.arcgis.com/home/item.html?id=fb903d1ffbc84b219bdb47629bd02b82",
    ),
    (
        "City of Alexandria, VA",
        "Transport Streets",
        "CC0",
        "https://www.alexandriava.gov/gis/open-data",
    ),
    (
        "FDOT",
        "posted speed limits, lanes and traffic volume",
        "Florida public records",
        "https://www.arcgis.com/home/item.html?id=4a61f17ab4784202ae10d7d5fb3bf9de",
    ),
    (
        "Lee County, Florida",
        "speed limits",
        "Florida public records",
        "https://www.arcgis.com/home/item.html?id=c0bbf975391043dc856b462088478f0e",
    ),
    (
        "Sarasota County, Florida",
        "speed limits",
        "Florida public records",
        "https://www.arcgis.com/home/item.html?id=aac0a6700a8f42398682e691de2f5348",
    ),
    (
        "Florida DEP, Office of Greenways and Trails",
        "which trails are paved and open to bikes",
        "Florida public records",
        "https://ca.dep.state.fl.us/arcgis/rest/services/OpenData/OGT/MapServer/3",
    ),
    (
        "Federal Highway Administration, HPMS 2024",
        "traffic estimates; speed limits and lanes in some states",
        "U.S. public domain",
        "https://data.transportation.gov/d/42um-tgh5",
    ),
    (
        "National Park Service, National Capital Region",
        "which park roads are open to cars",
        "U.S. public domain",
        "https://www.arcgis.com/home/item.html?id=b7f8cb2a84ee42c4bab76549a5d6ec86",
    ),
    (
        "Wilderness Connect, University of Montana",
        "federal wilderness, where bikes are not allowed",
        "free for any use, credit requested",
        "https://wilderness.net/",
    ),
    (
        "U.S. Geological Survey, PAD-US 4.1",
        "New York's wilderness, primitive and canoe areas, where bikes are not allowed on trails",
        "U.S. public domain",
        "https://doi.org/10.5066/P96WBCHS",
    ),
    (
        "U.S. Census Bureau",
        "urban areas and homes",
        "U.S. public domain",
        "https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html",
    ),
    (
        "U.S. Census Bureau, LODES",
        "jobs",
        "U.S. public domain",
        "https://lehd.ces.census.gov/data/",
    ),
    (
        "USGS 3DEP",
        "elevation",
        "U.S. public domain",
        "https://www.usgs.gov/3d-elevation-program",
    ),
)
CREDITS: tuple[str, ...] = tuple(
    f"{publisher}: {what} ({terms}), {url}" for publisher, what, terms, url in INCLUDED
)

# Files we have no license to pass on, by state: state,publisher,name,use,license,link.
LINKED_SOURCES = Path(__file__).with_name("linked_sources.csv")


def linked_sources(states: Iterable[str]) -> list[dict[str, str]]:
    """`linked_sources.csv`'s rows for these states ("PA"), in the file's order."""
    wanted = set(states)
    with LINKED_SOURCES.open(encoding="utf-8", newline="") as file:
        return [row for row in csv.DictReader(file) if row["state"] in wanted]


SOURCE_COLUMNS = ("included", "state", "publisher", "name", "use", "license", "link")


def source_rows(states: Iterable[str]) -> list[tuple[str, ...]]:
    """Every source as `SOURCE_COLUMNS`: those in the files, then those only linked."""
    rows = [("yes", "", who, what, "", terms, url) for who, what, terms, url in INCLUDED]
    rows += [
        ("no", state, publisher, name, use, terms, url)
        for (name, url, _), (state, publisher, use, terms) in zip(
            LINKED_NOT_INCLUDED, LINKED_TERMS, strict=True
        )
    ]
    rows += [("no", *(row[key] for key in SOURCE_COLUMNS[1:])) for row in linked_sources(states)]
    return rows


# FDOT's own words, kept beside its data (docs/SOURCES.md).
FDOT_DISCLAIMER = (
    "NO WARRANTIES: This site and its content is made available by the Florida Department of "
    'Transportation on an "as is", "as available" basis without warranties of any kind, express '
    "or implied. DISCLAIMER OF LIABILITY: The user of this application and data assumes all "
    "responsibility and risk for the use of both. Under no circumstances, including negligence, "
    "shall the Florida Department of Transportation, or its employees be liable for any DIRECT, "
    "INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY or CONSEQUENTIAL DAMAGES, or LOST PROFITS that "
    "result from the use, misuse or inability to use the application and data. Nor shall the "
    "Florida Department of Transportation, or its employees be liable for any damages resulting "
    "from or related to reliance; mistakes, omissions, interruptions, deletion of files, computer "
    "viruses, errors, defects, or any failure of performance, communications failure, theft, "
    "destruction or unauthorized access to the application and data."
)


# --- How our ratings compare with each agency's (the owner, 2026-11-05: "Also put comparison
# charts for each if the agencies in the documentation") --------------------------------------
#
# Over the roads both rate, the agency's published level (on our scale: Montgomery's 5 is our
# 4.5, `agency_lts.map_level`) against RouteMaker's own: a reviewed row's level where one is
# on the way, else the formula's. Never the level the map shows where the agency's own was
# used, which would agree with itself. Totals only, in miles: a summary that cites, not data.
COMPARE_BUCKETS = (
    ("agency_much_higher", "{agency} 2 or more levels more stressful"),
    ("agency_higher", "{agency} a half to 1.5 levels more stressful"),
    ("same", "Same level"),
    ("ours_higher", "RouteMaker a half to 1.5 levels more stressful"),
    ("ours_much_higher", "RouteMaker 2 or more levels more stressful"),
)
COMPARED_AGENCIES = ("moco", "ddot", MARYLAND)
ARLINGTON = "arlington"
ARLINGTON_NAME = "Arlington County (Bike Comfort Index)"
# Arlington rates comfort, not stress. The owner, 2026-11-05: "For arlington go for comfort
# rating, assuming that LTS1 is "most comfortable" to LTS4 being "Not Recommended"". Its
# other map codes (Background, the unrated local streets; Trail; Not Applicable) are not
# compared.
ARLINGTON_COMFORT = {
    "Most Comfortable": 1.0,
    "Comfortable": 2.0,
    "Less Comfortable": 3.0,
    "Not Recommended": 4.0,
}


def compare_bucket(agency_level: float, ours: float) -> str:
    diff = agency_level - ours
    if diff >= 2:
        return "agency_much_higher"
    if diff > 0:
        return "agency_higher"
    if diff == 0:
        return "same"
    if diff > -2:
        return "ours_higher"
    return "ours_much_higher"


class Comparison:
    """Miles by agency and bucket, added one segment at a time."""

    def __init__(self) -> None:
        self.metres: dict[str, dict[str, float]] = {
            agency: dict.fromkeys((key for key, _ in COMPARE_BUCKETS), 0.0)
            for agency in (*COMPARED_AGENCIES, ARLINGTON)
        }

    def add(self, row: Mapping, length_m: float) -> None:
        if row.get("map_class") not in (None, "road", "alley"):
            return
        ours = download_level(row)
        ratings = row.get("stress_ratings")
        if ours is None or not isinstance(ratings, Mapping):
            return
        for held in ratings.get("agencies", ()):
            agency, level = held.get("agency"), held.get("level")
            if agency not in self.metres or level is None:
                continue
            if agency_lts.PROHIBITING_LEVELS.get(agency) == float(level):
                continue  # a ban is access, not a level
            mapped = agency_lts.map_level(agency, float(level))
            self.metres[agency][compare_bucket(mapped, ours)] += length_m

    def add_arlington(self, comfort: str, row: Mapping, length_m: float) -> None:
        """A segment matched to an Arlington comfort line (`ARLINGTON_COMFORT`)."""
        level = ARLINGTON_COMFORT.get(comfort)
        ours = download_level(row)
        if level is None or ours is None or row.get("map_class") not in (None, "road", "alley"):
            return
        self.metres[ARLINGTON][compare_bucket(level, ours)] += length_m

    def summary(self) -> dict:
        out = {}
        for agency, buckets in self.metres.items():
            total = sum(buckets.values())
            if agency == ARLINGTON and not total:
                continue  # not fetched this run
            out[agency] = {
                "name": ARLINGTON_NAME if agency == ARLINGTON else agency_lts.source_name(agency),
                "miles": round(total / 1609.344, 1),
                "buckets": {
                    key: {
                        "miles": round(m / 1609.344, 1),
                        "percent": round(100 * m / total, 1) if total else 0.0,
                    }
                    for key, m in buckets.items()
                },
            }
        return out
