"""The owner's reference LTS 4 road, read back at VALIDATE_SEGMENTS (OWNER-DECISIONS 408, 409).

The owner, 2026-10-05: "Most of Conn Ave is LTS4. It's the road I'd keep using as an
example of LTS4." and "I'd say it's LTS4 north of R." So a rebuild whose classifier, its
inputs (DC's Roadway Block: speeds, lanes, counts) or the named corridor that lifts R St to
Calvert St (fixtures/corridors/) came out different is refused before it is promoted, as
a lost column or a lost long trail is.

The street is found by the agency's own name (`ROUTENAME`, e.g. "CONNECTICUT AVE NW") on
the installed Roadway Block blocks, and its rows by the blocks the classifier matched
them to (`segment.attr_sources->'blocks'`), never by OSM way id, which drifts between
extracts. Lengths are of the segment rows, so a divided stretch counts both carriageways.
A row counts as LTS 4 at tier 4 or Avoid (5), except, south of `north_of_lat`, where its 4
came only from the very-busy-street count step (`stress.VERY_BUSY_STREET_RULE`, 20,000 a
day): Connecticut Ave carries about 30,000, so that step alone would make every block 4 and
the check would no longer catch a lost 30 mph speed (v0.16.0 test-strength review, S1).
North of it the owner's named corridor sets the 4, and it leaves a way already at 4 with
the classifier's rule, so a count-only 4 there still counts.

And the owner's rating rules read back over the whole table (review 2026-10-29), so a
regression in the order the rating steps run is refused before promotion. A few ways are put
right before the table is written (`pipeline.spot_fixes`, up to 25 a rule); any this still finds
refuse the build: no rural road open to cars at LTS 1 without an override (the rural
floor), no Montgomery 5 at a level other than 4.5, and no road MDOT SHA bans left open
for no listed reason.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from django.db import connection

from routemaker import agency_lts
from routemaker.stress import VERY_BUSY_STREET_RULE, Stress, level_of, rural_floor_applies

from .schema import validate_schema_name

_TIERS_SQL = """
SELECT COALESCE(sum(len), 0),
       COALESCE(sum(len) FILTER (WHERE lts4), 0),
       COALESCE(sum(len) FILTER (WHERE lat >= %s), 0),
       COALESCE(sum(len) FILTER (WHERE lat >= %s AND lts4), 0)
FROM (
    SELECT ST_Length(geometry::geography) AS len,
           ST_Y(ST_LineInterpolatePoint(geometry, 0.5)) AS lat,
           stress_tier >= 4 AND (
               ST_Y(ST_LineInterpolatePoint(geometry, 0.5)) >= %s
               OR strpos(COALESCE(stress_rule, ''), %s) = 0
           ) AS lts4
    FROM {schema}.segment
    WHERE attr_sources -> 'blocks' ?| %s::text[] AND map_class = 'road'
) AS rows
"""


@dataclass(frozen=True)
class StreetTiers:
    """A street's segment rows, metres: all of them and those at LTS 4 or Avoid, and the
    same north of `north_of_lat` (the latitude of a row's middle)."""

    street: str
    north_of_lat: float
    total_m: float
    lts4_m: float
    north_m: float
    north_lts4_m: float

    @property
    def share(self) -> float:
        return self.lts4_m / self.total_m if self.total_m else 0.0

    @property
    def north_share(self) -> float:
        return self.north_lts4_m / self.north_m if self.north_m else 0.0


def block_ids(road_blocks: Iterable, street: str) -> list[str]:
    """The installed agency blocks of `street` (the agency's name, any case)."""
    wanted = street.strip().upper()
    return sorted(
        block.feature_id
        for block in road_blocks
        if (getattr(block.facts, "name", None) or "").strip().upper() == wanted
    )


def street_tiers(schema: str, street: str, ids: Sequence[str], north_of_lat: float) -> StreetTiers:
    """Read the street's rows back from the built table."""
    schema = validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(
            _TIERS_SQL.format(schema=schema),
            [north_of_lat, north_of_lat, north_of_lat, VERY_BUSY_STREET_RULE, list(ids)],
        )
        total, lts4, north, north_lts4 = (float(value) for value in cursor.fetchone())
    return StreetTiers(street, north_of_lat, total, lts4, north, north_lts4)


def _mi(metres: float) -> str:
    return f"{metres / 1609.344:.2f} mi ({metres / 1000:.2f} km)"


# --- The formula's own level (review 2026-12-02, R11) ---------------------------------------
#
# Since 2026-11-13 nearly every road in DC, Maryland, Virginia and West Virginia carries a
# rater's row, so a sentinel that reads the published level reads the rows, and a lost
# speed column or a broken classifier step passes. Each rating sentinel is therefore also
# run on the level the way had before any override row (`pipeline.run`'s
# `context.formula_by_way`, the classifier's result just before the rows replace it), with
# warnings only: the published level is the one a rider gets, and a row on the way stands.

_STREET_ROWS_SQL = """
SELECT osm_way_id, ST_Length(geometry::geography),
       ST_Y(ST_LineInterpolatePoint(geometry, 0.5)), stress_tier, COALESCE(stress_rule, '')
FROM {schema}.segment
WHERE attr_sources -> 'blocks' ?| %s::text[] AND map_class = 'road'
"""


def street_rows(schema: str, ids: Sequence[str]) -> list[tuple[int, float, float, int, str]]:
    """The street's rows: (way, metres, middle latitude, published tier, rule)."""
    schema = validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(_STREET_ROWS_SQL.format(schema=schema), [list(ids)])
        return [(int(w), float(m), float(lat), int(t), str(r)) for w, m, lat, t, r in cursor]


def formula_street_tiers(
    street: str,
    rows: Iterable[tuple[int, float, float, int, str]],
    north_of_lat: float,
    formula: Mapping[int, tuple[int, str]],
) -> StreetTiers:
    """`StreetTiers` with each way an override row pinned read at the formula's tier and
    rule (`formula`: way -> (tier, rule)); every other way as published."""
    total = lts4 = north = north_lts4 = 0.0
    for way, metres, lat, tier, rule in rows:
        tier, rule = formula.get(way, (tier, rule))
        hit = tier >= 4 and (lat >= north_of_lat or VERY_BUSY_STREET_RULE not in rule)
        total += metres
        lts4 += metres if hit else 0.0
        if lat >= north_of_lat:
            north += metres
            north_lts4 += metres if hit else 0.0
    return StreetTiers(street, north_of_lat, total, lts4, north, north_lts4)


_PINNED_RURAL_SQL = """
SELECT DISTINCT osm_way_id FROM {schema}.segment
WHERE road_urban IS FALSE AND NOT is_trail_class
  AND stress_adjustment_id IS NOT NULL AND map_class IN ('road', 'alley')
ORDER BY osm_way_id
"""


def pinned_rural_road_ways(schema: str) -> list[int]:
    """The rural road ways an override row set, whose formula level the rural floor reads."""
    return _way_ids(_PINNED_RURAL_SQL, schema)


def problems(tiers: StreetTiers, min_share: float, north_min_share: float) -> list[str]:
    """What is wrong with the street's tiers, in words; empty when it holds."""
    if tiers.total_m <= 0:
        return [
            f"no segment row is matched to a Roadway Block block of {tiers.street}, so the "
            "owner's reference LTS 4 road (OWNER-DECISIONS 408) was not rated at all"
        ]
    found = []
    if tiers.share < min_share:
        found.append(
            f"only {tiers.share:.0%} of {tiers.street} ({_mi(tiers.lts4_m)} of "
            f"{_mi(tiers.total_m)}) is LTS 4, under {min_share:.0%}: the owner's reference "
            'LTS 4 road (OWNER-DECISIONS 408, "Most of Conn Ave is LTS4") came out calmer'
        )
    if tiers.north_m <= 0 or tiers.north_share < north_min_share:
        found.append(
            f"{tiers.north_share:.0%} of {tiers.street} north of {tiers.north_of_lat:.4f} N "
            f"({_mi(tiers.north_lts4_m)} of {_mi(tiers.north_m)}) is LTS 4, under "
            f"{north_min_share:.0%} (OWNER-DECISIONS 409, \"I'd say it's LTS4 north of R\")"
        )
    return found


# --- Owner-rated stretches (OWNER-DECISIONS 432) ------------------------------------

_STRETCH_SQL = """
SELECT COALESCE(sum(len), 0), COALESCE(sum(len) FILTER (WHERE stress_tier = %s), 0)
FROM (
    SELECT ST_Length(geometry::geography) AS len,
           ST_Y(ST_LineInterpolatePoint(geometry, 0.5)) AS lat,
           stress_tier
    FROM {schema}.segment
    WHERE attr_sources -> 'blocks' ?| %s::text[] AND map_class = 'road'
) AS rows
WHERE lat BETWEEN %s AND %s
"""


@dataclass(frozen=True)
class Stretch:
    """A stretch of a street the owner gave a tier: the agency's street name
    (`ROUTENAME`), the latitudes of its ends (a row counts by its middle), the tier,
    the share of the stretch's rows that must carry it, and the decision."""

    street: str
    south_lat: float
    north_lat: float
    tier: int
    min_share: float
    decision: str

    @classmethod
    def of(cls, row: Sequence) -> Stretch:
        street, south, north, tier, share, decision = row
        return cls(str(street), float(south), float(north), int(tier), float(share), str(decision))


@dataclass(frozen=True)
class StretchTiers:
    stretch: Stretch
    total_m: float
    at_tier_m: float

    @property
    def share(self) -> float:
        return self.at_tier_m / self.total_m if self.total_m else 0.0


def stretch_tiers(schema: str, stretch: Stretch, ids: Sequence[str]) -> StretchTiers:
    """Read the stretch's rows back from the built table."""
    schema = validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(
            _STRETCH_SQL.format(schema=schema),
            [stretch.tier, list(ids), stretch.south_lat, stretch.north_lat],
        )
        total, at_tier = (float(value) for value in cursor.fetchone())
    return StretchTiers(stretch, total, at_tier)


def stretch_problems(tiers: StretchTiers) -> list[str]:
    """What is wrong with the stretch's tiers, in words; empty when it holds. Exactly the
    owner's tier: a stretch left at Avoid by a row the decision replaced is a failure."""
    s = tiers.stretch
    where = f"{s.street} from {s.south_lat:.4f} N to {s.north_lat:.4f} N"
    if tiers.total_m <= 0:
        return [f"no segment row is matched to {where}, so {s.decision} was not checked"]
    if tiers.share < s.min_share:
        return [
            f"only {tiers.share:.0%} of {where} ({_mi(tiers.at_tier_m)} of "
            f"{_mi(tiers.total_m)}) is at tier {s.tier}, under {s.min_share:.0%} "
            f"({s.decision}); an approved stress override row on its ways outranks the "
            "named corridor; load the file that retires it before the rebuild"
        ]
    return []


# --- The owner's rating rules over the whole table (review 2026-10-29) ---------------------

# How many way ids a refusal names; the count is always given.
SAMPLE_WAYS = 10

# Rural road rows at LTS 1 that no override row set. The classifier's tier on a rural road
# open to cars is raised to LTS 2 after every agency rating (`stress.rural_floor`); the
# candidates are read back here, and the caller drops those its tags exempt (a road closed to
# cars, a separated track alongside), which the table does not record.
_RURAL_LTS1_SQL = """
SELECT DISTINCT osm_way_id FROM {schema}.segment
WHERE stress_tier = 1 AND road_urban IS FALSE AND NOT is_trail_class
  AND stress_adjustment_id IS NULL AND map_class IN ('road', 'alley')
ORDER BY osm_way_id
"""

# Montgomery's 5 is our 4.5 (`agency_lts.READ_AS`; the owner, 2026-10-19), from the live
# layer or from a 2026-10-01 row: a row the county's 5 set, at any other level.
_COUNTY_FIVE_SQL = """
SELECT DISTINCT osm_way_id FROM {schema}.segment
WHERE ((stress_adjustment_id IS NULL AND starts_with(stress_rule, %s))
       OR starts_with(stress_adjustment_id, %s))
  AND NOT (stress_tier = 4 AND stress_half)
ORDER BY osm_way_id
"""

# A way MDOT SHA's 5 bans (`agency_lts.PROHIBITING_LEVELS`) still drawn as a road and with no
# access reason at all: the closure did not reach it. The caller drops the ways the closure
# listed as left open (a path or track, a bridge, an owner's override).
_OPEN_BAN_SQL = """
SELECT DISTINCT osm_way_id FROM {schema}.segment
WHERE stress_ratings -> 'agencies' @> %s::jsonb
  AND map_class IN ('road', 'alley') AND bike_access_reason IS NULL
ORDER BY osm_way_id
"""


def _way_ids(sql: str, schema: str, params: Sequence = ()) -> list[int]:
    schema = validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(sql.format(schema=schema), list(params))
        return [int(row[0]) for row in cursor.fetchall()]


def rural_lts1_ways(schema: str) -> list[int]:
    """The rural road ways at LTS 1 with no override row (`_RURAL_LTS1_SQL`)."""
    return _way_ids(_RURAL_LTS1_SQL, schema)


def county_five_prefixes() -> tuple[str, str]:
    """The rule a Montgomery 5 sets (`agency_lts.apply`) and the ids of its 2026-10-01 rows."""
    name = agency_lts.AGENCIES["moco"][0]
    row_prefix = next(p for p, source in agency_lts.ADJUSTMENT_SOURCES if source == "moco")
    return f"{agency_lts.AGENCY_RULE}: {name} LTS 5", row_prefix


def county_five_ways(schema: str) -> list[int]:
    """The ways a Montgomery 5 set at a level other than 4.5 (`_COUNTY_FIVE_SQL`)."""
    return _way_ids(_COUNTY_FIVE_SQL, schema, county_five_prefixes())


def open_ban_ways(schema: str) -> list[int]:
    """The ways an MDOT SHA ban left drawn with no access reason (`_OPEN_BAN_SQL`)."""
    bans = [
        {"agency": agency, "level": level}
        for agency, level in agency_lts.PROHIBITING_LEVELS.items()
    ]
    found: set[int] = set()
    for ban in bans:
        found.update(_way_ids(_OPEN_BAN_SQL, schema, [json.dumps([ban])]))
    return sorted(found)


# --- The same three rules read from memory, before anything is written ----------------------
#
# Each finds what its query above would find in the table, while a few ways can still be put
# right (`pipeline.spot_fixes`).


def own_avoid_kept(stress) -> bool:
    """A way at Avoid that our own rules (the formula, before any agency's level or row) put
    at Avoid: an agency's 5 read as 4.5 does not lower it (`agency_lts.apply`,
    `overrides.stress_adjustment`)."""
    if stress is None or stress.tier is not Stress.AVOID:
        return False
    own = getattr(stress, "formula_tier", None)
    if own is None:
        adjustment = getattr(stress, "adjustment", None)
        own = getattr(adjustment, "computed_tier", None) if adjustment is not None else None
    return own is not None and int(own) == int(Stress.AVOID)


def rural_lts1_now(
    ways: Iterable,
    stress_by_way: Mapping[int, object],
    tags_of: Callable[[object], Mapping[str, str]],
    urban: Collection[int],
    drawn_road: Callable[[object], bool],
) -> list[int]:
    """`rural_lts1_ways`, less the ways whose tags exempt them. `drawn_road`: not a trail-class
    way, and drawn as a road or an alley."""
    found = []
    for way in ways:
        stress = stress_by_way.get(way.osm_id)
        if (
            stress is not None
            and stress.tier is Stress.LTS1
            and getattr(stress, "adjustment", None) is None
            and way.osm_id not in urban
            and rural_floor_applies(tags_of(way), urban=False)
            and drawn_road(way)
        ):
            found.append(way.osm_id)
    return sorted(found)


def county_five_now(stress_by_way: Mapping[int, object]) -> list[int]:
    """`county_five_ways`, less those our own rules put at Avoid (`own_avoid_kept`)."""
    rule_prefix, row_prefix = county_five_prefixes()
    level = agency_lts.map_level("moco", 5.0)
    found = []
    for way_id, stress in stress_by_way.items():
        row = getattr(stress, "adjustment", None)
        if row is None:
            five = (getattr(stress, "rule", None) or "").startswith(rule_prefix)
        else:
            five = row.adjustment_id.startswith(row_prefix)
        if five and level_of(stress) != level and not own_avoid_kept(stress):
            found.append(way_id)
    return sorted(found)


def banned_now(stress_by_way: Mapping[int, object]) -> set[int]:
    """Every way with a rating that bans bicycles (`agency_lts.prohibiting`), closed or not."""
    return {
        way_id
        for way_id, stress in stress_by_way.items()
        if (ratings := getattr(stress, "agency_ratings", ()))
        and agency_lts.prohibiting(ratings) is not None
    }


def _named(ways: Sequence[int]) -> str:
    shown = ", ".join(str(way) for way in ways[:SAMPLE_WAYS])
    more = len(ways) - SAMPLE_WAYS
    if more > 0:
        shown += f", +{more} more"
    return f"{len(ways)} way{'s' if len(ways) != 1 else ''} ({shown})"


def formula_rural_problem(ways: Sequence[int]) -> str | None:
    """The rural floor broken on the formula's own level, in words; None where it holds.
    Listed, not refused: a row on the way stands, and the formula is for its keepers to fix."""
    if not ways:
        return None
    return (
        f"{_named(ways)} on a rural road open to cars are LTS 1 by the formula itself, "
        "before their override rows: the owner's rural floor is LTS 2 (stress.rural_floor); "
        "a row on the way hides it from the published check"
    )


def rating_rule_problems(
    rural_lts1: Sequence[int], county_five: Sequence[int], open_bans: Sequence[int]
) -> list[str]:
    """What is wrong with the table's ratings, in words; empty when every rule holds."""
    found = []
    if rural_lts1:
        found.append(
            f"{_named(rural_lts1)} on a rural road open to cars came out LTS 1 with no "
            "override row: the owner's rural floor is LTS 2 (stress.rural_floor)"
        )
    if county_five:
        found.append(
            f"{_named(county_five)} rated 5 by Montgomery came out at a level other than "
            "4.5: the county's 5 is our 4.5 (agency_lts.READ_AS)"
        )
    if open_bans:
        found.append(
            f"{_named(open_bans)} MDOT SHA bans (its 5) are still drawn as roads with no "
            "access reason and are not listed as left open (reports/agency-prohibited.csv)"
        )
    return found
