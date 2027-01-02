"""DDL for the tables the weekly rebuild owns.

These tables are rebuilt from scratch each week into a staging schema and
renamed into place, so their DDL lives here rather than in a Django migration.
A migration that owned them would fight the swap, and `migrate` deliberately
creates none of them: test and CI databases call `create_segment_schema`.

Nothing outside the swapped schema may hold a foreign key into it. Anchors -
comments, issues, closures, cue overrides, reviewer penalties - reference the
segment key as plain columns instead, because a cross-schema constraint would
make the rename impossible.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from django.db import connection

from routemaker.classes import (
    TRAIL_CLASS_HIGHWAY,
    TrailKind,
)
from routemaker.stress import trail_rule

# Schema names are interpolated into DDL, which no parameter placeholder can
# carry. They come from settings, which itself reads them straight from
# ROUTEMAKER_LIVE_SCHEMA and ROUTEMAKER_STAGING_SCHEMA - so this guard is not a
# defense against some hypothetical future change, it is what stands between
# whatever an operator's environment happens to set and arbitrary SQL running
# against production today, in the one module that runs DDL there.
_SCHEMA_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")

# PostgreSQL truncates an identifier at NAMEDATALEN-1 bytes, silently, and the
# swap derives the retired name by appending a suffix. So a live name of the
# full 63 bytes makes `<live>_old` truncate straight back to the live name, and
# the swap's `DROP SCHEMA IF EXISTS {retired} CASCADE` drops the very schema the
# rename on the next line is about to move - the served graph, deleted by the
# statement that exists to clear the way for it. Executed against a real server,
# not reasoned about.
#
# The bound is therefore on the name the suffix is appended to: at most 59, so
# that `<live>_old` is a name of its own. The one exception is a name that
# already carries the suffix, which is the derived retired name itself - nothing
# appends anything to that, so it only has to fit in an identifier. Without the
# exception a 59-character live name would pass every check the settings layer
# makes and then fail here, in the reconcile, on its own rollback target.
MAX_IDENTIFIER_LENGTH = 63
RETIRED_SUFFIX = "_old"
MAX_SCHEMA_NAME_LENGTH = MAX_IDENTIFIER_LENGTH - len(RETIRED_SUFFIX)

# Names that are not this deployment's to drop, whatever role a setting puts
# them in. `public` carries every migrated table - users, sessions, memberships,
# the audit log - and the other three are the system catalogs: `DROP SCHEMA
# information_schema CASCADE` takes out the view `schema_exists` itself reads,
# and `pg_catalog` is the database. They are listed here rather than only at the
# one call site that used to know about `public`, because the rebuild runs three
# different drops against three different settings-supplied names.
RESERVED_SCHEMAS = {
    "public": "the schema every migrated table lives in",
    "information_schema": "the catalog every schema query reads",
    "pg_catalog": "the system catalog",
    "pg_toast": "the system catalog's out-of-line storage",
}


def validate_schema_name(schema: str) -> str:
    if not _SCHEMA_NAME.match(schema):
        raise ValueError(f"refusing to interpolate {schema!r} into DDL")
    limit = MAX_IDENTIFIER_LENGTH if schema.endswith(RETIRED_SUFFIX) else MAX_SCHEMA_NAME_LENGTH
    if len(schema) > limit:
        raise ValueError(
            f"refusing to interpolate {schema!r} into DDL: it is {len(schema)} characters "
            f"and at most {limit} are allowed here. PostgreSQL truncates identifiers at "
            f"{MAX_IDENTIFIER_LENGTH} bytes, so a longer name makes {schema + RETIRED_SUFFIX!r} "
            "truncate back onto a schema that already exists - and the swap drops what it is "
            "about to rename."
        )
    return schema


def refuse_reserved_schema(schema: str) -> str:
    """Refuse a name that belongs to PostgreSQL or to every migration.

    Every destructive statement in the rebuild reaches this: the staging reset,
    the swap's drop of the retired schema, and the rollback's drop of a staging
    schema a failed rebuild left behind. Each of the three is handed a name that
    came from the environment by way of settings, and none of the three has any
    business dropping a catalog.
    """
    if schema in RESERVED_SCHEMAS:
        raise ValueError(
            f"refusing to drop {schema!r}: it is {RESERVED_SCHEMAS[schema]}, "
            "and no part of the rebuild may drop it."
        )
    return schema


def _text_list(values) -> str:
    """A SQL list of literals for the fixed strings below. They are this
    module's own constants, but they are pasted into DDL and into a query run
    with parameters, so a quote, a percent sign or a brace in one is refused
    rather than escaped."""
    items = sorted(values)
    for item in items:
        if any(c in item for c in "'%\\{}"):
            raise ValueError(f"not a plain rule string: {item!r}")
    return ", ".join(f"'{item}'" for item in items)


# What the stress tiles draw zoomed out (`core.stress_tiles.TRAILS`, below
# `core.stress_tiles.BUSY_ROADS_MIN_ZOOM`): the traffic-free paths and trails
# and nothing else. The owner, 2026-09-28: "It looks way too busy zoomed out
# though." and then "Zoomed out just show the trails." (OWNER-DECISIONS 64,
# 65); and 2026-09-29, "Show roadside trails (Recommended)" (66).
#
# - A path is what `routemaker.facility` calls one - the rule routing reads,
#   written by the rebuild to `segment.facility` - so a car-free road (Beach
#   Drive in DC) is on the zoomed-out map and a hiking trail barred to
#   bicycles is not.
# - A roadside trail is a way of its own - trail class, `is_trail_class` -
#   that `routemaker.facility` calls protected because it runs beside a road:
#   a sidewalk or path designated for bicycles, an `is_sidepath`, a cycleway
#   along a road whose own tags say its facility is mapped separately. The
#   Cross County Trail's sidewalk stretches, the Old Georgetown Road sidepath.
# - A protected lane tagged on the road way itself (`cycleway=track`, a lane
#   with posts) is not trail class, and waits for z13 with the roads.
#
# The segment table records no more than that: a cycle track in DC's roadway
# mapped as a way of its own (15th Street NW) is trail class too, and is drawn
# zoomed out like the trail beside a road.
#
# Written once because the partial index below is created with it and the tile
# query filters with it, and PostgreSQL uses a partial index only when it can
# prove the query's condition implies the index's - which it does for the same
# expression.
FACILITY_COLUMN = "facility"
# The class the map and the road panel show where it is not `facility`'s
# (`routemaker.facility.shown_facility`): a contraflow-only lane, which the rider
# with the traffic does not have, so `facility` (the tier and the routing price)
# says none. Null on every other way, and absent on a table built before it.
FACILITY_SHOWN_COLUMN = "facility_shown"
TRAIL_FACILITY = "path"
ROADSIDE_TRAIL_FACILITY = "protected"

# The ride times a road closed to motor traffic only at set times is car-free
# in (`routemaker.ridetime`, written by the rebuild beside the facility). The
# owner, 2026-09-29: "One note: Car-free roads should be regarded the same as
# an off-road path on a map." (OWNER-DECISIONS 67) - a road closed for good is
# a path already (`facility`); one closed on weekends is a path when the map's
# ride time is Weekend ("Path on weekends only"), so the zoomed-out tiles
# carry it too and the map's style decides (`core.stress_tiles`).
CAR_FREE_COLUMN = "car_free_when"

# A live table promoted before the facility column has no such column, and the
# tiles derive the facility from the rule the rebuild recorded
# (`routemaker.classes.trail_kind`, in the text of `stress_rule`), by the
# routing lane's rule for trails: a trail a bicycle may ride is a path, a
# sidepath is the protected facility, and nothing else is anything. On a table
# from before the kinds were recorded only a cycleway is a path; a plain
# "path" there may be a hiking trail barred to bicycles.
TRAILS = sorted(TRAIL_CLASS_HIGHWAY - {"steps"})
OPEN_TRAIL_RULES = frozenset(trail_rule(h, TrailKind.OPEN) for h in TRAILS)
SIDEPATH_RULES = frozenset(trail_rule(h, TrailKind.SIDEPATH) for h in TRAILS)
PATH_RULES = OPEN_TRAIL_RULES | {trail_rule("cycleway")}

TRAIL_NETWORK_FACILITY = (
    "CASE WHEN stress_rule IN ("
    + _text_list(PATH_RULES)
    + ") THEN 'path' WHEN stress_rule IN ("
    + _text_list(SIDEPATH_RULES)
    + ") THEN 'protected' END"
)


def trails_predicate(has_facility: bool, has_car_free: bool = False) -> str:
    """The zoomed-out tiles' condition on a table with or without the facility
    column: its paths, and the protected ways that are trails of their own.
    Also the overview index's predicate on that table. Without the column the
    recorded rule says it: a sidepath for bicycles is a trail-class way beside
    a road (`routemaker.classes.trail_kind`). With `has_car_free`, the roads
    closed to cars at set times as well, which are paths in those ride times."""
    if has_facility:
        trails = (
            f"({FACILITY_COLUMN} = '{TRAIL_FACILITY}' OR "
            f"({FACILITY_COLUMN} = '{ROADSIDE_TRAIL_FACILITY}' AND is_trail_class))"
        )
    else:
        trails = "stress_rule IN (" + _text_list(PATH_RULES | SIDEPATH_RULES) + ")"
    if has_car_free:
        return f"({trails} OR cardinality({CAR_FREE_COLUMN}) > 0)"
    return trails


# THE LONG TRAILS (OWNER-DECISIONS 375, 377, 378, 380 and 381, 2026-10-04):
# "Also zoomed out, can we stick to mostly the longer trails, it's getting
# messy." At z10-11 Columbia's pathways and Patapsco Valley State Park's
# singletrack tangles merged into solid blobs, so the zoomed-out tiles keep a
# path or trail only when it is part of something long. Two facts about a way
# say so, both written by the rebuild (`pipeline.trail_routes`) and read from
# OSM:
#
# - `trail_route`: the way is a member of an OSM route relation. 0 none; 1 a
#   bicycle route at a local network, or none (recorded, but it qualifies
#   nothing: 377); 2 a long-distance walking route
#   (US:NST, or a national, regional or international walking network), which
#   keeps a paved way only (378); 3 a bicycle route at a regional, national or
#   international network. A mountain-bike trail (a way in a route=mtb relation
#   or tagged `mtb:scale` 1 or more, `mtb=designated` or `mtb:type`, unless
#   paved, and unless on a national or international bicycle route, the C&O
#   towpath's USBR 50: `pipeline.trail_routes.is_mountain_bike`) has route 0 and
#   no `trail_name`: it never qualifies (378).
# - `trail_run_m`: the length in metres of the way's named run, the ways of that
#   name (case-insensitive) that chain end to end across the region, within
#   TRAIL_RUN_GAP_M of one another so a road crossing does not break a trail in
#   two. A name is not a trail ("Red Trail" is every park's), so the run is not
#   the name's whole length; and a connected network is not a run either, since
#   Columbia's paths are one network. Null on a way with no name.
#
# OWNER-DECISIONS 377: "Local trails only at higher zooms. Basically, at birds
# eye view I want to see a bicycle version of the interstate routes." So a local
# bicycle route (lcn) does not keep a way at z10 or z11 by itself; a regional,
# national or international one does. And "Car free roads stay. The point at
# this zoom is to see what would be a great long distance trip.": a road closed
# to cars at set times is kept whatever its length (long_trails_predicate). A road
# closed to cars for good is not exempt: it is a path, judged like any trail by
# its route and its named run, and otherwise shown from z12 (OWNER-DECISIONS 381,
# "I think off is fine here. Nobody routes around the tiny roads.").
#
# A way is kept at a level when its route level is at least the bar for its
# surface, or its run is at least that level's length. An unpaved way must clear
# a higher bar, which is what drops the Patapsco tangles; the C&O towpath stays,
# on a national bicycle route. An unpaved way needs a long bicycle route at
# either zoom: a walking route is mostly a park's own trail, and the Patapsco
# Traverse, a regional walking route, "appears to be a mountain bike trail"
# (OWNER-DECISIONS 378). An unknown surface is read as paved, as the map reads it.
TRAIL_NAME_COLUMN = "trail_name"
TRAIL_ROUTE_COLUMN = "trail_route"
TRAIL_RUN_COLUMN = "trail_run_m"
# A short bridge inside a kept trail is kept with it, whatever its surface
# (OWNER-DECISIONS 375; the orchestrator's decision, not the owner's, after the
# Grist Mill Trail's two wooden bridges, `surface=wood`, left holes in a paved
# trail at z11). A drawn trail way tagged bridge=* (not "no") is a candidate.
# Candidates whose ends meet (a bridge and its boardwalk, or one bridge OSM
# splits in two) are one chain, judged as one: no longer than TRAIL_BRIDGE_MAX_M
# (330 ft) in all, with a trail way at each of its outer ends. Each way of the
# chain takes the greater of its own route level and run and the lower of its
# ends' (an end on a route that keeps its trail sets no bar on the run), and is
# judged on its trail's surface: `trail_bridge` 1 between paved trail ways, 2
# where an end is unpaved, 0 for every other way, and 3 only transiently, a
# candidate the rebuild has not yet judged (`pipeline.trail_routes.judge_bridges`).
# It keeps no bridge on its own (every end must be a trail way) and lowers none.
TRAIL_BRIDGE_COLUMN = "trail_bridge"
TRAIL_BRIDGE_MAX_M = 100
ROUTE_ANY_BICYCLE = 1
ROUTE_LONG_WALK = 2
ROUTE_LONG_BICYCLE = 3
# The route level a paved way needs, at every zoom (OWNER-DECISIONS 375, 377:
# a long walking route or a regional-or-larger bicycle route, not a local one).
PAVED_ROUTE_MIN = ROUTE_LONG_WALK
# Same-named ways within this many metres (1,300 ft) chain into one run.
TRAIL_RUN_GAP_M = 400
METRES_PER_MILE = 1609.344
# A run the length of these, by surface, keeps a way that is not on a route
# (OWNER-DECISIONS 375; 377 and 378 left them as they were). z11 and z10 differ:
# the further out, the longer. An unpaved way needs a long bicycle route at both
# (378: a walking route no longer counts for it). 380: the z11 paved bar came down
# from 3 to 2.5 mi ("Yes, bring it in.") so the Grist Mill Trail, whose 2.54 mi is
# all OSM maps of it, shows at z11; every other bar is as 375 set it.
Z11_PAVED_RUN_MI = 2.5
Z11_UNPAVED_RUN_MI = 5.0
Z11_UNPAVED_ROUTE_MIN = ROUTE_LONG_BICYCLE
Z10_PAVED_RUN_MI = 5.0
Z10_UNPAVED_RUN_MI = 8.0
Z10_UNPAVED_ROUTE_MIN = ROUTE_LONG_BICYCLE


@dataclass(frozen=True)
class LongTrails:
    """One zoom's bars for a path to count as a long trail."""

    paved_run_mi: float
    unpaved_run_mi: float
    unpaved_route_min: int


Z11_LONG_TRAILS = LongTrails(Z11_PAVED_RUN_MI, Z11_UNPAVED_RUN_MI, Z11_UNPAVED_ROUTE_MIN)
Z10_LONG_TRAILS = LongTrails(Z10_PAVED_RUN_MI, Z10_UNPAVED_RUN_MI, Z10_UNPAVED_ROUTE_MIN)


def long_trails_predicate(rule: LongTrails, car_free: bool = False) -> str:
    """The long trails' condition, on a table with the route, run and bridge
    columns (`core.stress_tiles.LONG_TRAIL_COLUMNS`): a way on a route of a high
    enough level for its surface, or in a named run long enough for it; with
    `car_free`, also any road closed to cars at set times (OWNER-DECISIONS 377),
    but not one closed for good, which is judged like any trail (381). Written
    for the tile query alone; the overview index is built on the plain trails'
    predicate, which this implies when ANDed."""
    paved_m = round(rule.paved_run_mi * METRES_PER_MILE)
    unpaved_m = round(rule.unpaved_run_mi * METRES_PER_MILE)
    run = f"COALESCE({TRAIL_RUN_COLUMN}, 0)"
    # A bridge is judged on its trail's surface, not its own deck's.
    unpaved = (
        f"(CASE WHEN {TRAIL_BRIDGE_COLUMN} = 1 THEN false WHEN {TRAIL_BRIDGE_COLUMN} = 2 "
        "THEN true ELSE is_unpaved IS TRUE END)"
    )
    long = (
        f"(CASE WHEN {unpaved} "
        f"THEN ({TRAIL_ROUTE_COLUMN} >= {rule.unpaved_route_min} OR {run} >= {unpaved_m}) "
        f"ELSE ({TRAIL_ROUTE_COLUMN} >= {PAVED_ROUTE_MIN} OR {run} >= {paved_m}) END)"
    )
    if car_free:
        return f"({long} OR cardinality({CAR_FREE_COLUMN}) > 0)"
    return long


# THE RIDE LAYER (OWNER-DECISIONS 391, 2026-10-05): "I'm more concerned with the
# places to ride than the places not to." At z12-13 the stress map is a "where to
# ride" view: no LTS 3, LTS 4 or Avoid road is drawn (they come in from z14, with
# the quiet streets), and what is drawn is
#
# - the long and connected traffic-free paths: a path whose connected network
#   (traffic-free paths within CALM_PATH_GAP_M of one another, so a road crossing
#   does not break a trail in two) or whose named run (`trail_run_m`) is at least
#   RIDE_PATH_RUN_MI; short isolated stubs and mountain-bike trails wait for z14;
# - the calm roads worth a long ride (402, 402a: "For calm streets, I'm thinking
#   more calm roads. Places someone would likely want to ride for a while. In the
#   cities that's just too dense." and "LTS2 counts. Suburban streets would rarely
#   qualify because they tend to have a lot of intersection stress rather than
#   roadway stress."): a continuous run of named LTS 1 and LTS 2 road, of any class
#   and across changes of name, that ends at every junction with a road at LTS 3 or
#   above, of at least RIDE_ROAD_RUN_MI (`pipeline.calm_roads`, which says how a run
#   goes through a junction); and
# - the roads closed to cars at set times, whatever their length (as 377 does).
#
# `calm_run_m` holds the length of that run or network, in metres, on the ways
# that are candidates (`pipeline.trail_routes.derive_calm_runs`): 0 on a candidate
# before it is derived, and null on every other way (a way that is not a path and
# not a road at LTS 1 or 2, or a mountain-bike trail). Written by the rebuild alone,
# so a live table from before it has no such column and draws today's z12-13.
#
# The thresholds are tunable and measured against the region before review
# (docs/OPERATIONS.md, "The ride layer (z12-13)").
CALM_RUN_COLUMN = "calm_run_m"
# Traffic-free paths within this many metres (100 ft) are one network: a road
# crossing, a trailhead's parking lot.
CALM_PATH_GAP_M = 30
# "short isolated stubs (under about 0.25 mi)".
RIDE_PATH_RUN_MI = 0.25
# The calmest tiers a calm road is made of: LTS 1 and LTS 2 ("LTS2 counts").
CALM_ROAD_MAX_TIER = 2
# A calm road is a long one at this run, in miles (3.2 km): the owner's proposed bar (402a,
# "2 mi (3.2 km) continuous as proposed, not yet confirmed"), the one setting to move. Measured
# on a copy of the live table's rows with names from the 2026-10-03 extract (docs/OPERATIONS.md,
# "The ride layer (z12-13)"): 1,642 mi in the region, nearly all of it rural (Montgomery County
# 38 mi, all in the Agricultural Reserve; DC and Baltimore none); at 1 mi, 4,831 mi (DC 33, MoCo
# 184, Baltimore 38).
RIDE_ROAD_RUN_MI = 2.0


# TRAILS BESIDE A ROAD (OWNER-DECISIONS 403, 2026-10-05): "Most trails near a road are paved.
# There are minor exceptions." 376 A draws a trail with no surface mapped as a dashed line of its
# own, with no path rails; a trail beside a road keeps the paved path's look instead, and only a
# trail away from roads (a park trail) is drawn surface-unknown. The exceptions are left to a
# surface tag in OSM or a surface override, not to the default. A drawn trail is beside a road
# (`roadside`) when its own tags say it is a sidepath or a sidewalk (`routemaker.facility.
# roadside_by_tags`: `footway`, `path` or `cycleway` = sidewalk, `is_sidepath=yes`, any
# `is_sidepath:of*`; `is_sidepath=no` says it is not, whatever the geometry), when its facility
# is already the protected one beside a road, or else when at least ROADSIDE_FRACTION of the
# points ROADSIDE_SAMPLE_M apart along it lie within ROADSIDE_M of a road (a way that is not a
# trail, drawn or barred: a motorway's own sidepath counts). Measured with the rule
# (docs/OPERATIONS.md, "Trails beside a road").
ROADSIDE_COLUMN = "roadside"
ROADSIDE_M = 25.0
ROADSIDE_FRACTION = 0.6
ROADSIDE_SAMPLE_M = 20.0


def ride_layer_predicate(has_facility: bool, has_car_free: bool = False) -> str:
    """The z12-13 ride layer's condition, on a table with the `calm_run_m`
    column (`core.stress_tiles.RIDE_LAYER`): a path or trail in a long enough
    connected network or named run, a road at LTS 1 or 2 in a long enough calm run,
    and with `has_car_free` any road closed to cars at set times. A way that is
    neither a path nor such a road has no run (null), so it is not in it."""
    path_m = round(RIDE_PATH_RUN_MI * METRES_PER_MILE)
    road_m = round(RIDE_ROAD_RUN_MI * METRES_PER_MILE)
    run = f"COALESCE({CALM_RUN_COLUMN}, 0)"
    paths = f"({trails_predicate(has_facility)} AND {run} >= {path_m})"
    roads = f"(stress_tier <= {CALM_ROAD_MAX_TIER} AND NOT is_trail_class AND {run} >= {road_m})"
    if has_car_free:
        return f"({paths} OR {roads} OR cardinality({CAR_FREE_COLUMN}) > 0)"
    return f"({paths} OR {roads})"


def ride_layer_mtb_predicate(has_facility: bool) -> str:
    """The mountain-bike trails the z12-13 ride layer carries as well, on a table
    with the `mtb_only` column (`core.stress_tiles.RIDE_LAYER`; v0.7.0, the plan:
    "MTB trails from zoom 12-13", the owner of 2026-10-12: "Mountain bike trails
    seem plotted but don't show up very well"). Every one, whatever its run: the
    map draws them only on their own layer, off until the rider turns it on, and
    in the Mountain Bike ride type (frontend/src/stressStyle.js, MTB_MIN_ZOOM)."""
    return f"({trails_predicate(has_facility)} AND {MTB_ONLY_COLUMN})"


# The ride layer's own index (SEGMENT_INDEX_DDL): a partial one holding only the rows a
# ride-layer tile can draw, which are well under a tenth of the table, so a z12
# tile's scan does not read every street in the box. The query's predicate implies
# it: each of its terms is a run at or above the shorter of the two bars, a timed
# closure, or a mountain-bike trail (`mtb_only`, MTB_ONLY_COLUMN below; v0.7.0). A
# table built before v0.7.0 has the index without the last term, and its z12-13
# tiles read the mountain-bike trails through the geometry index instead.
_RIDE_INDEX_MIN_M = round(min(RIDE_PATH_RUN_MI, RIDE_ROAD_RUN_MI) * METRES_PER_MILE)
RIDE_INDEX_PREDICATE = (
    f"COALESCE({CALM_RUN_COLUMN}, 0) >= {_RIDE_INDEX_MIN_M} OR cardinality({CAR_FREE_COLUMN}) > 0"
    " OR mtb_only"
)


# What they draw at busy-road zoom (`core.stress_tiles.BUSY`, from
# `core.stress_tiles.BUSY_ROADS_MIN_ZOOM`): the paths and trails, and the roads
# at LTS 3 and above - Avoid (tier 5) and the expressways included. The owner,
# 2026-09-29: "Zoom less than 12, show just bike paths and the metro/MARC. 12
# and 13, show LTS 3+, 14+ show show the quiet streets." (OWNER-DECISIONS 73).
BUSY_MIN_TIER = 3


def busy_predicate(has_facility: bool, has_car_free: bool = False) -> str:
    """The busy-road tiles' condition: the trails' (with the timed closures when
    `has_car_free`), or a road at LTS 3 and above. Also the overview index's
    predicate: the trails' condition implies it, so the one index serves both
    zoomed-out levels."""
    return f"({trails_predicate(has_facility, has_car_free)} OR stress_tier >= {BUSY_MIN_TIER})"


# The trail seek's corridors (`core.trailseek.corridor_segments`, OWNER-DECISIONS
# 194): the paths and protected ways at LTS 1 or 2, and the roads closed to cars
# at some time. The seek index (`segment_seek_geom_idx`) is built on it and the
# seek's query carries it word for word, so that the planner proves the one
# implies the other (review r1: no other index's predicate covers an on-road
# cycle track, and the scan fell back to the whole geometry index).
SEEK_INDEX_PREDICATE = (
    f"({FACILITY_COLUMN} IN ('{TRAIL_FACILITY}', '{ROADSIDE_TRAIL_FACILITY}') "
    f"AND stress_tier <= 2) OR cardinality({CAR_FREE_COLUMN}) > 0"
)

# The dirt seek's gravel (`core.dirtseek.query`; route-fitness residual C-1, 2026-12-10):
# the unpaved ways at LTS 1 or 2. Its read went through the whole geometry index over a
# band up to 6 mi (10 km) wide and ran past its statement timeout, so Gravel never looked
# for gravel. The gravel index (`segment_gravel_geom_idx`) holds only these rows, and the
# query carries the predicate word for word, as the trail seek's does. Mountain Bike's
# trails are read through the ride layer's index (RIDE_INDEX_PREDICATE, which holds every
# `mtb_only` row), so they need none of their own.
GRAVEL_INDEX_PREDICATE = "is_unpaved IS TRUE AND stress_tier <= 2"

# Two facts about a way the map draws from, written by the rebuild beside the
# facility (routemaker.facility.map_class, and roads_with_bikeway_beside: a road
# that says `cycleway*=separate` and has a bike way mapped beside it). The
# owner, 2026-09-29: "there are several expressways shown as LTS4. just show
# them in white." and "there's several cases of a protected bike lane next to
# LTS3 or 4. In that case, don't show the road, perhaps hide it until zoom
# 15-16. The bike lane should show up as the main." (OWNER-DECISIONS 73), "Keep
# it faint if it parallels a protected bike path." (78), and "For some strange
# reason BWI has TLS 3 inside the terminal." (80).
MAP_CLASS_COLUMN = "map_class"
SEPARATE_BIKEWAY_COLUMN = "separate_bikeway"
MTB_ONLY_COLUMN = "mtb_only"
# The mountain-bike difficulty level, 1 to 4, of a mountain-bike-only way
# (`routemaker.singletrack.mtb_level`; OWNER-DECISIONS 456, 456a-c). Carried in a stress
# tile as `mtb_level` where the live table has the column (`core.stress_tiles`).
MTB_LEVEL_COLUMN = "mtb_level"
# And its name (`routemaker.singletrack.mtb_name`; the owner, 2026-10-10), carried as
# `name`. A column of its own, not `trail_name`: that one chains the long trails' runs,
# which a mountain-bike way must never join (OWNER-DECISIONS 378).
MTB_NAME_COLUMN = "mtb_name"
# The blaze color of a named trail (`pipeline.trail_routes.way_blaze`; Stephen, 2026-12-21:
# "the trails have names and blazes"): one of BLAZE_COLORS, from the way's own
# `trailblazed:colour`, `osmc:symbol` or `colour`, else its route relation's. Written only where
# the map labels a name (`trail_name` on a path, `mtb_name`) and on a way with no name, so a blaze
# with neither column set is an unnamed way's (`routemaker.unnamed`: "Unnamed Trail"); null where
# OSM records none or the relations disagree, unless most of the connected trail of that name
# records one color (`trail_routes.derive_blazes`). Carried in a stress tile as `blaze` beside the
# name, which the map colors.
TRAIL_BLAZE_COLUMN = "trail_blaze"
BLAZE_COLORS = (
    "red",
    "orange",
    "yellow",
    "green",
    "blue",
    "purple",
    "white",
    "black",
    "brown",
    "pink",
)
# And a few of its own OSM tags (surface, smoothness, width, trail_visibility,
# mtb:scale:uphill, sac_scale; `routemaker.trail_facts.facts`), which the road panel says
# in words when a trail is tapped (the owner, 2026-10-19). Not carried in a tile.
TRAIL_TAGS_COLUMN = "trail_tags"
# An unnamed bike way's name from the street beside it (`routemaker.facility.
# side_street_names`): read by the route description (`core.routing`) and the road panel.
SIDEPATH_NAME_COLUMN = "sidepath_name"
# The way's scenic designations in words (`routemaker.scenic`, `pipeline.scenic_layer`;
# v0.8.0): read by the road panel, and carried in a stress tile as `scenic` (true or left
# out) for the Scenic layer's casing. Never a stress or routing input.
SCENIC_COLUMN = "scenic"
# The way's known hazards (`routemaker.hazards`, `pipeline.hazard_layer`; v0.10.0):
# "cobbles", "rails", "atv", comma-separated, a hand-listed one marked "/list". Read by the
# road panel and by a route that rides it (`core.route_hazards`), never by the tiles. Never a
# stress input: the graph is told by `rm:hazard` and prices the way as LTS 4 (cobbles and
# rails on a road; a trail shared with ATVs is said, never priced).
HAZARD_COLUMN = "hazard"
WALK_BIKE_COLUMN = "walk_bike"
ROUGH_COLUMN = "is_rough"
ROAD_TRAIT_COLUMNS = ("road_speed_mph", "road_lanes", "road_oneway")
# What the junction model prices an unposted road at, and whether the road lies in
# a Census urban area (OWNER-DECISIONS 469, 469d-e); absent on a table built
# before them, where `routemaker.intersections` falls back as it says.
ROAD_URBAN_COLUMN = "road_urban"
ROAD_COST_COLUMNS = ("road_default_speed_mph", ROAD_URBAN_COLUMN)
# The square miles the people and jobs near a way were counted over (`setting_people`,
# `setting_jobs`; null where `setting.json` was not installed).
SETTING_AREA_COLUMN = "setting_sq_mi"
# The tier the junction model reads where AADT smoothing lowered the link's
# (SEGMENT_DDL); absent on a table built before it.
UNSMOOTHED_TIER_COLUMN = "stress_unsmoothed_tier"
# A half step (OWNER-DECISIONS 441i-441l, 461a): the way is half a level above
# `stress_tier` (1.5, 2.5, 3.5 or 4.5), so every reader of the integer tier keeps
# working and reads the lower level (SEGMENT_DDL). Only an owner's override row sets
# it; the classifier never does. Absent on a table built before it
# (`manage.py add_stress_half_column` adds it in place).
STRESS_HALF_COLUMN = "stress_half"
# A shared path's walker load (`few`, `steady`, `crowded`), from a rater's stress row
# (`pipeline.overrides`, `"walkers"`): a practical speed cap at plan time
# (`routemaker.walk_shared.shared_s`), never stress. Absent on a table built before it.
WALKERS_COLUMN = "walkers"

# The Mass Ride map's per-segment usable width, metres (riders a minute follow from it)
# (`routemaker.massflow`; OWNER-DECISIONS 325-327, 387). Carried in a stress tile
# as `rpm` where the live table has the column, and left out of one that has not
# (`core.stress_tiles.OPTIONAL_PROPERTIES`), so a table promoted before it draws the
# Mass Ride map as it was.
MASS_WIDTH_COLUMN = "mass_usable_width_m"

# THE POPULAR BIKE CORRIDORS (the owner, 2026-10-21: "use the Cabi heatmap if you can, and
# make those streets show more pronounced than other roads"): `bike_trips`, the Capital
# Bikeshare trips a day the rebuild's model routes along the way (`pipeline.
# bikeshare_corridors`), null where none does; and `bike_popular`, its class, 0 to 3, or 3 on
# a way of a corridor the owner named (`pipeline.major_corridors`). The stress tiles carry
# the class as `popular` and the map draws those streets wider.
BIKE_TRIPS_COLUMN = "bike_trips"
BIKE_POPULAR_COLUMN = "bike_popular"
# A slip road, an on- or off-ramp (`highway=*_link`; `routemaker.agency_roads.is_link`), which
# the map leaves out until the city ladder's street zoom (the owner, 2026-10-23: "the various
# onramps and offramps aren't needed at this level"). The stress tiles carry it as `link`.
ROAD_LINK_COLUMN = "road_link"
# A sidewalk run drawn because it is the only link between two pieces of the drawn trails
# (`routemaker.facility.trail_link_sidewalks`; the St. Elizabeths side path). The map keeps it
# when it leaves every other sidewalk to the route (the owner, 2026-11-30: "Sidewalks should
# generally only be shown when routed on"; core.stress_tiles.SIDEWALK_RULE).
TRAIL_LINK_COLUMN = "trail_link"
# What the zoomed-out map leaves out of the bike network and how it joins it up
# (`pipeline.bike_network`; the owner, 2026-10-23: "If it doesn't connect to anything, don't
# include it", "try to see if you can make a connection through <LTS3 roads", "all these
# cul-de-sacs. They aren't useful for transportation"): 0, or OVERVIEW_LINK (drawn with the
# network's main ways from z12), OVERVIEW_ORPHAN (left out until z14) or OVERVIEW_SPUR (a dead
# end, left out until z14). The stress tiles carry it as `overview`.
OVERVIEW_COLUMN = "overview"
OVERVIEW_LINK = 1
OVERVIEW_ORPHAN = 2
OVERVIEW_SPUR = 3
# A way that joins up the trails the zoomed-out tiles (z7-11) draw by their own rule: a minor
# trail on them, or the calmest way between two (`pipeline.bike_network.connect`). Those tiles
# keep it only where it is a main way (MAIN_ZOOM_COLUMN). The owner, 2026-10-23: "we'd want to make
# connections across from the MBT to Rock Creek trail and to the anactostia riverwalk trail system.
# Include the minor trails and connections to them." From z12 it is drawn as OVERVIEW_LINK is.
OVERVIEW_CONNECTOR = 4
# The zoomed-out tiles' stray bits (`pipeline.bike_network.mark_strays`; "These bits too"): the
# highest zoom, 7 to 11, whose tile leaves the way out: what that tile draws of it joins nothing
# longer than STRAY_MIN_M or, at 7 to 9, is on no long trail (LONG_TRAIL_MIN_MI); or 12 or 13,
# the highest zoom the map would draw it alone at in a city (`mark_street_strays`), whose tiles
# carry it as an OVERVIEW_ORPHAN; 0 for every other way. Read by the tile query, not carried.
STRAY_ZOOM_COLUMN = "stray_zoom"
# The main ways of the trail network (`pipeline.bike_network.mark_main`; the owner, 2026-12-27, of
# Columbia and Reston: "this keeps looking like a jumbled mess"): the smallest zoom, 11, 12 or 13,
# from which the way is a main one, 11 standing for every zoom further out too; 0 for a side path,
# and for every way that is not in that network. The zoomed-out tiles keep an OVERVIEW_CONNECTOR
# only where this is 11, and every tile carries it as `main`.
MAIN_ZOOM_COLUMN = "main_zoom"
# The zoomed-out tiles keep them beside the long trails, with the calm roads in a run as long
# as the long trails' paved bar ("Where it's out further, we can mostly focus on the longer
# low-stress routes too."; `core.stress_tiles.popular_and_calm`); this partial index holds
# just those rows, at the z11 bar (the z10 one is longer). `calm_run_m` bare, not COALESCEd,
# so the planner reads the column's statistics.
ZOOMED_OUT_INDEX_PREDICATE = (
    f"{BIKE_POPULAR_COLUMN} > 0 OR {CALM_RUN_COLUMN} >= {round(Z11_PAVED_RUN_MI * METRES_PER_MILE)}"
    f" OR {OVERVIEW_COLUMN} = {OVERVIEW_CONNECTOR}"
)

# On a table from before those columns, the public roads a bicycle may not
# use are what the classifier recorded as motor-only: a motorway or its ramp.
MOTOR_ONLY_RULE = "starts_with(stress_rule, 'motor-only classification (')"

# Whether SEGMENT_DDL declares the facility column. Set it True in the change
# that adds the column, so the overview index is created with the predicate
# the tile query then uses; a test fails while the two disagree. True since
# the PUBLIC-DIALS merge, which added the column.
SEGMENT_HAS_FACILITY = True


def overview_index_predicate(has_facility: bool) -> str:
    """The overview index's predicate on a table with or without the facility
    column: the busy-road one, which the trails' implies, so both zoomed-out
    levels read through it. SEGMENT_DDL declares `car_free_when` with the
    facility, so the one flag says both."""
    return busy_predicate(has_facility, has_car_free=has_facility)


OVERVIEW_INDEX_PREDICATE = overview_index_predicate(SEGMENT_HAS_FACILITY)


SEGMENT_DDL = """
CREATE SCHEMA IF NOT EXISTS {schema};

CREATE TABLE {schema}.segment (
    id              bigserial PRIMARY KEY,
    osm_way_id      bigint      NOT NULL,
    ordinal         integer     NOT NULL,
    geometry        geometry(LineString, 4326) NOT NULL,
    stress_tier     smallint    NOT NULL CHECK (stress_tier BETWEEN 1 AND 5),
    stress_rule     text        NOT NULL,
    stress_assumed  jsonb       NOT NULL DEFAULT '[]'::jsonb,
    -- Volume provenance, three columns because three separate facts have to
    -- survive into the published derivative. `volume_source` is the publishing
    -- AGENCY (`ddot`, `vdot`, `mdot-sha`) and never the precedence tier it once
    -- held: with "state" in this column an MDOT SHA count and a VDOT count were
    -- the same row, and PLAN:31-34 asks the derivative to be able to name the
    -- segments a conditionally licensed source influenced. `volume_aadt` is the
    -- count and `volume_year` its vintage; a count nobody can date is a
    -- different claim from a current one, which is why the year is stored
    -- rather than assumed and is nullable rather than defaulted. All three are
    -- null on a way no count reached.
    --
    -- No migration accompanies these: the segment schema is created whole by
    -- `create_segment_schema` on every rebuild and promoted by rename, and
    -- `core.models.Segment` is unmanaged.
    volume_source   text,
    volume_aadt     integer,
    volume_year     smallint,
    sinuosity       double precision,
    is_trail_class  boolean     NOT NULL DEFAULT false,
    -- Nullable on purpose: absent `surface` is unknown, not paved. Untagged
    -- rural gravel is common in Loudoun, and reading absence as paved
    -- understates the unpaved share the rural ranking keys on.
    is_unpaved      boolean,
    is_rough        boolean     NOT NULL DEFAULT false,
    lit             boolean,
    -- The owner's facility class (`routemaker.facility`, 2026-09-27): path,
    -- protected, lane or none. The one source the route breakdown and the
    -- facility tiles read. `car_free_when` names the ride times
    -- (`routemaker.ridetime.WHENS`) in which a timed closure to motor traffic
    -- makes the way a path as well; empty on every other way.
    facility        text        NOT NULL DEFAULT 'none'
                    CHECK (facility IN ('path', 'protected', 'lane', 'none')),
    -- The class shown where it is not `facility` (FACILITY_SHOWN_COLUMN): a
    -- contraflow-only lane. Display only.
    facility_shown  text        CHECK (facility_shown IN ('protected', 'lane')),
    -- What a road has for bikes beyond its class, for the road card only
    -- (`routemaker.bike_space`): a buffer, a lane on one side, sharrows, a shoulder,
    -- or a tagged none. Null where nothing is said.
    bike_space      text,
    car_free_when   text[]      NOT NULL DEFAULT '{{}}',
    -- How the stress map draws the way (`routemaker.facility.map_class`):
    -- `road`; `barred`, a public road a bicycle may not use, and `hidden`, a
    -- way no typical rider could use (a terminal hallway, a sidewalk, a
    -- private road, a road inside a base, a cemetery or a parking lot), both
    -- not drawn; `alley`, drawn only close in and faint. And whether a road's
    -- own tags say its bike facility is mapped as a way of its own beside it
    -- (`routemaker.facility.has_separate_bikeway`), which the map draws faint
    -- and late so that facility is the main line (the owner, 2026-09-29;
    -- OWNER-DECISIONS 73, 78, 80, 82, 88, 89, 98, 99, 100).
    map_class       text        NOT NULL DEFAULT 'road'
                    CHECK (map_class IN ('road', 'barred', 'hidden', 'alley')),
    separate_bikeway boolean    NOT NULL DEFAULT false,
    -- NO-BIKE-PATHS (OWNER-DECISIONS 291): a way the standard graphs close for
    -- being mountain-bike class or rated singletrack
    -- (`routemaker.trailaccess.MTB`, `routemaker.singletrack`), kept for a
    -- future MTB mode, with tile property `mtb` for the map to draw it faint
    -- (290(b); not read by the front end yet). And a short
    -- `bicycle=dismount` connector routing keeps, which the route description
    -- flags "walk your bike here" (`walk_bike`).
    mtb_only        boolean     NOT NULL DEFAULT false,
    walk_bike       boolean     NOT NULL DEFAULT false,
    -- The difficulty level of rated singletrack (OWNER-DECISIONS 456, 456a-c;
    -- `pipeline.trail_closures.mtb_level`): the higher of `mtb:scale` and
    -- `mtb:scale:imba`, S1-S3 to 1-3 and S4-S6 (IMBA 4) to 4, so a level always means
    -- closed on every graph. Null on every other way (the mountain-bike class included),
    -- and on every row of a table built before the column existed. The tiles carry it as
    -- `mtb_level`.
    mtb_level       smallint    CHECK (mtb_level BETWEEN 1 AND 4),
    -- The name of a mountain-bike-only way (`routemaker.singletrack.mtb_name`: `name`,
    -- else `mtb:name`, else `ref`; the owner, 2026-10-10), which the mountain-bike layer
    -- labels it with and the road panel says. Null on every other way and where none is
    -- mapped. Not `trail_name`, which chains the long trails' runs (378).
    mtb_name        text,
    -- A mountain-bike-only way's own surface, smoothness, width, trail_visibility,
    -- mtb:scale:uphill and sac_scale tags, as mapped (`routemaker.trail_facts.facts`;
    -- the owner, 2026-10-19), which the road panel says in words. Null on every other
    -- way, where none is mapped, and on a table built before the column existed.
    trail_tags      jsonb,
    -- An unnamed cycleway or path's name from the named street it runs alongside
    -- (`routemaker.facility.side_street_names`; v0.7.0 "Go riding fixes" item 4):
    -- "9th Street Northwest bike lane", or "... protected bike lane" where tagged
    -- separated or segregated. The route description and the road panel say it where
    -- the way has no name of its own. Null on every other way, and on every row of a
    -- table built before the column existed (the way is then just "path").
    sidepath_name   text,
    -- The way's scenic designations in words (`routemaker.scenic`; v0.8.0, the owner,
    -- 2026-10-16: "Basically looking for a scenic layer in general"): "Rustic Road
    -- (Montgomery County)", "<name> Scenic Byway", "East Coast Greenway · USBR 50",
    -- "Roddy Road Covered Bridge", joined by " · ". The road panel says it and the
    -- Scenic layer draws a casing where it is set. Never read by the classifier or the
    -- graph. Null on every other way and on a table built before the column existed.
    scenic          text,
    -- The way's known hazards (`routemaker.hazards`; v0.10.0, the owner, 2026-10-19: "a
    -- symbol for roads with known other hazards"): "cobbles", "rails" or both, comma-
    -- separated, "/list" on a kind only the reviewed list (`fixtures/hazards/`) gives.
    -- A route that rides it marks and names it, and the road panel says it; the graph
    -- prices the way as LTS 4 (`rm:hazard`). Never read by the classifier. Null on every
    -- other way and on a table built before it.
    hazard          text,
    -- What the classifier read the road at, for the intersection model
    -- (`routemaker.intersections`; OWNER-DECISIONS 165-167, 172): the speed and
    -- through lanes a direction as read (tags, an agency's record, a curated
    -- speed; null where the classifier assumed them), and whether it is one-way.
    -- Null on a trail or a motor-only class, and on every row of a table built
    -- before this column existed (the route's intersection reasons then name
    -- the tier alone; `core.routing` checks for the columns).
    road_speed_mph  smallint,
    road_lanes      smallint,
    road_oneway     boolean,
    -- The speed the classifier assumed where none was posted: the
    -- jurisdiction's statutory default (`routemaker.stress`), null where a
    -- speed was read. For the junction model's cost only, never said to a
    -- rider (OWNER-DECISIONS 469). And whether the way lies in a Census urban
    -- area, which sets the night factor on its junctions (469d, 469e).
    road_default_speed_mph smallint,
    road_urban      boolean,
    -- People, homes and jobs within half a mile of the way, and the square miles
    -- they were counted over (`routemaker.setting`; 2020 Census blocks, LODES
    -- jobs), for the road panel's Setting line only. Null where `setting.json`
    -- was not installed.
    setting_people  integer,
    setting_homes   integer,
    setting_jobs    integer,
    setting_sq_mi   real,
    -- A curated stress adjustment (`routemaker.stress.StressAdjustment`; the
    -- owner, 2026-09-27, asking for a clickable "why", perhaps hidden).
    -- `stress_adjustment_id` is stable across rebuilds and shared by the ways
    -- of one stretch; null where no curated row set the tier. The rest is
    -- what a rider may read, and is null on an adjustment that is hidden or
    -- whose category and note the owner has not approved: such a row says
    -- only that the tier was adjusted. `stress_computed_tier` is the
    -- classifier's tier and `stress_adjustment_direction` follows from it.
    -- The owner's quoted reason is never here; it stays in the override row.
    stress_adjustment_id        text,
    stress_computed_tier        smallint CHECK (stress_computed_tier BETWEEN 1 AND 5),
    stress_adjustment_direction text CHECK (stress_adjustment_direction IN ('up', 'down', 'same')),
    stress_adjustment_category  text CHECK (stress_adjustment_category IN (
        'speed', 'road_conditions', 'driver_behaviour', 'intersection', 'sightlines',
        'better_among_alternatives', 'other')),
    stress_adjustment_note      text,
    -- `route_only`: the note is for the summary of a route over the stretch
    -- and nowhere else (the owner: "Only provide the warnings if the route
    -- goes over the road"); `map`: also on a click on the map.
    stress_adjustment_display   text CHECK (stress_adjustment_display IN ('route_only', 'map')),
    -- Whether the way stood half a level above `stress_computed_tier` before the
    -- adjustment (an agency's 2.5, the service-road step's 1.5), so the road panel's
    -- "before" reads the level it replaced. Null where `stress_computed_tier` is. No
    -- migration: the table is created whole on every rebuild, and the panel reads it
    -- only where the live table has it (`core.segment_info`).
    stress_computed_half        boolean,
    -- The tier on the agency's own count where same-street AADT smoothing
    -- lowered `stress_tier` (`pipeline.aadt_smoothing`, OWNER-DECISIONS 285,
    -- 303); null everywhere else. The junction model reads the greater of the
    -- two, so a count bunched at an intersection is still charged at the
    -- intersection after the link stops paying it ("we don't want to double
    -- count"). `volume_aadt` stays the agency's count, never the median. No
    -- migration: this table is created whole on every rebuild; `core.junctions`
    -- checks for the column on a table built before it.
    stress_unsmoothed_tier      smallint CHECK (stress_unsmoothed_tier BETWEEN 1 AND 5),
    -- A half step (OWNER-DECISIONS 441i-441l, 461a): true where an owner's override
    -- rated the way half a level above `stress_tier` (1.5, 2.5, 3.5, 4.5). Never on
    -- tier 5: there is no step above Avoid. Every integer reader reads the lower level;
    -- the rules that read the half take the midpoint (docs/stress/stress-number.md).
    stress_half                 boolean     NOT NULL DEFAULT false
                                CHECK (NOT stress_half OR stress_tier < 5),
    -- Every rating held for the way (`routemaker.agency_lts`; the owner,
    -- 2026-10-13: "put all the relevant information in the tab when viewing the
    -- road"): the classifier's tier, each agency's level, and which one set
    -- `stress_tier` (`used`). Null where no agency rated the way. No migration:
    -- the table is created whole on every rebuild, and the road panel reads it
    -- only where the live table has it (`core.segment_info`).
    stress_ratings              jsonb,
    CONSTRAINT segment_adjustment_shown CHECK (
        stress_adjustment_id IS NOT NULL
        OR (stress_computed_tier IS NULL AND stress_computed_half IS NULL
            AND stress_adjustment_direction IS NULL
            AND stress_adjustment_category IS NULL AND stress_adjustment_note IS NULL
            AND stress_adjustment_display IS NULL)),
    -- Where each input the classifier read came from, on a way an agency's
    -- street layer (DC's Roadway Block, Baltimore's street centerline) was
    -- matched to: an object of attribute to source (maxspeed, lanes, oneway,
    -- bike, parking, aadt), with `blocks` the matched block ids. An agency name
    -- means the agency's value took precedence over OSM's and over the
    -- project's defaults; `osm` that the way's own tag stood; `default` that
    -- nothing said and the classifier assumed. Null on a way no layer reached,
    -- which reads as `stress_assumed` already does.
    attr_sources    jsonb,
    -- The long trails (`trail_route`, `trail_run_m`, `trail_bridge`;
    -- OWNER-DECISIONS 375, 377, 378, 380, 381): what the zoomed-out tiles keep a
    -- path for. `trail_name` is the OSM name of a way the zoomed-out map draws
    -- (or of its long route), `trail_route` the level of the route relation it
    -- is in (0-3) and `trail_run_m` the length of its named run, set after the
    -- rows are written (`pipeline.trail_routes.derive_trail_runs`). A
    -- mountain-bike way is written with no name and route 0, so it can never
    -- qualify.
    trail_name      text,
    trail_route     smallint    NOT NULL DEFAULT 0 CHECK (trail_route BETWEEN 0 AND 3),
    trail_run_m     integer,
    -- A short bridge in a kept trail (`TRAIL_BRIDGE_MAX_M`): 1 between paved trail
    -- ways, 2 where an end is unpaved, 0 otherwise (3 only during the rebuild).
    trail_bridge    smallint    NOT NULL DEFAULT 0 CHECK (trail_bridge BETWEEN 0 AND 3),
    -- The ride layer (`calm_run_m`; OWNER-DECISIONS 391, 402a): the length in metres of
    -- the connected network or named run of a traffic-free path, or the calm run of a
    -- named road at LTS 1 or 2 (`pipeline.calm_roads`), which the z12-13 tiles keep it
    -- for. 0 on such a way until `pipeline.trail_routes.derive_calm_runs` sets it; null
    -- on every other way and on a mountain-bike trail.
    calm_run_m      integer,
    -- A drawn trail beside a road (OWNER-DECISIONS 403; `pipeline.trail_routes.
    -- derive_roadside`): a sidepath by its tags or by lying along a road. Such a trail
    -- with no surface mapped is drawn as the paved path it most likely is, not as a
    -- surface-unknown one. Null only during the rebuild; false on every other way.
    roadside        boolean,
    -- The width a mass-ride group has on the way, metres (`routemaker.massflow`;
    -- OWNER-DECISIONS 325-327, 387). Riders a minute is computed from it by
    -- `routemaker.flow` when tiles and routes are served (the stress tiles carry `rpm`),
    -- so tuning the flow constants needs no rebuild.
    -- Null on a table built before the column existed (the map then draws as it did).
    mass_usable_width_m real      CHECK (mass_usable_width_m BETWEEN 0 AND 60),
    -- Why a bicycle may not use the way, or why an owner override reopened it, as a
    -- short code (`routemaker.facility.bike_access_reason`), for the map's road panel
    -- (OWNER-DECISIONS 441a; `core.segment_info` words it and asks the router whether
    -- the graph lets a bicycle on). Null on a way with nothing to say, and on every row
    -- of a table built before the column existed (the panel then says the reason comes
    -- with the next data update).
    bike_access_reason text,
    -- The popular bike corridors (BIKE_TRIPS_COLUMN, BIKE_POPULAR_COLUMN): the modelled
    -- Capital Bikeshare trips a day along the way, null where none, and the class the map
    -- draws it wider for, 0 to 3. 0 on every row of a rebuild without the trip counts and
    -- off every named corridor.
    bike_trips      integer     CHECK (bike_trips >= 0),
    bike_popular    smallint    NOT NULL DEFAULT 0 CHECK (bike_popular BETWEEN 0 AND 3),
    -- A slip road (ROAD_LINK_COLUMN; `pipeline.writers.mark_links`). Display only.
    road_link       boolean     NOT NULL DEFAULT false,
    -- A sidewalk run that is the only link between two drawn trails (TRAIL_LINK_COLUMN;
    -- `pipeline.writers.mark_trail_links`). Display only.
    trail_link      boolean     NOT NULL DEFAULT false,
    -- A crossing, path or sidewalk whose signal is called with a push button: tagged
    -- `button_operated=yes` itself or through a node of it (`pipeline.signals.button_ways`;
    -- the owner, 2026-11-08). The junction-delay model reads a signal reached on it as
    -- needing its button (`core.routing.button_ways`). No migration: the table is created
    -- whole on every rebuild, and the route reads it only where the live table has it.
    button_operated boolean     NOT NULL DEFAULT false,
    -- The street's pavement survey for the road panel (`core.segment_info` "Pavement"):
    -- DDOT's Pavement Condition Index, 0 to 100, and the survey's date
    -- (`routemaker.pavement.Reading`). Shown whether or not the graph reads it, since a
    -- newer OSM `smoothness` or a correction may keep OSM's reading for routing. Null where
    -- no survey reaches the way (outside the District, alleys, paths, unpaved streets).
    -- Display only; no migration: the table is created whole on every rebuild.
    pavement_pci    real        CHECK (pavement_pci BETWEEN 0 AND 100),
    pavement_surveyed date,
    -- A shared path's walker load, as a rater's stress row records it (WALKERS_COLUMN;
    -- `routemaker.walk_shared.WALKER_LOADS`): not stress, a practical speed cap the route's
    -- time and ranking read (`core.routing.walkers_read`). Null where no row says. No
    -- migration: the table is created whole on every rebuild, and the route reads it only
    -- where the live table has it.
    walkers         text        CHECK (walkers IN ('few', 'steady', 'crowded')),
    -- The quieter direction's through lanes on a two-way road whose directions differ
    -- (`StressResult.lanes_fewer`; `road_lanes` is the busier one's), so the panel, the
    -- download and the raters say "2 one way, 1 the other" rather than "2 each way". And a
    -- count that looks wrong, in words (`pipeline.count_checks`: "3.3 times the 2020 count"),
    -- information only: the count is used as it stands. Null otherwise. No migration: the
    -- table is created whole on every rebuild, and every reader checks for the columns.
    road_lanes_fewer smallint,
    volume_check    text,
    -- DDOT's bus lane record for the way (`pipeline.bus_lanes.match`): each record's corridor,
    -- extents and hours (`lanes`), whether bikes may use it (`bikes`) and what OSM maps there
    -- (`osm`: shared, bus or none). The road panel and the raters read it
    -- (`core.segment_info`, "Bus lane"); information only, never a level or a price. Null off
    -- DDOT's bus lanes. No migration: the table is created whole on every rebuild, and every
    -- reader checks for the column.
    ddot_bus_lane   jsonb,
    -- An estimate of the traffic on a road no agency counted (`pipeline.traffic_estimates`):
    -- `aadt`, `low` and `high` (the usual range, not on an hpms one), `source` (hpms,
    -- census or roads), `year`, `average` (the number looks shared by many roads) and `maryland`
    -- (made from Maryland's counts, left out of the download). The road panel and the raters read
    -- it; information only, never a level or a price, and never in `volume_aadt`. Null on a counted
    -- road, a path, a service road and a ramp. No migration: the table is created whole on
    -- every rebuild, and every reader checks for the column.
    volume_estimate jsonb,
    -- Where the level is the trained model's (`pipeline.street_estimates`), how far from a
    -- rater's it is likely to be, in levels: the nightly agent reads the least sure first.
    -- Null elsewhere. No migration: the table is created whole on every rebuild, and every
    -- reader checks for the column.
    estimate_miss   real,
    -- A trail's blaze color (TRAIL_BLAZE_COLUMN; BLAZE_COLORS), for its label and directions.
    -- Null elsewhere. No migration: the table is created whole on every rebuild, and the tiles
    -- carry it only where the live table has it.
    trail_blaze     text,
    -- The zoomed-out map's network marks (OVERVIEW_COLUMN, STRAY_ZOOM_COLUMN, MAIN_ZOOM_COLUMN;
    -- `pipeline.bike_network`). Display only.
    overview        smallint    NOT NULL DEFAULT 0 CHECK (overview BETWEEN 0 AND 4),
    stray_zoom      smallint    NOT NULL DEFAULT 0
                    CHECK (stray_zoom = 0 OR stray_zoom BETWEEN 7 AND 13),
    main_zoom       smallint    NOT NULL DEFAULT 0 CHECK (main_zoom IN (0, 11, 12, 13)),
    CONSTRAINT segment_key UNIQUE (osm_way_id, ordinal)
);

-- What each synthetic border-control node means. The node ids are reassigned
-- every rebuild, so this table describes one particular graph and changes
-- hands in the same rename as the segment table. It used to be a managed table
-- in public, rewritten five stages before the swap, which left a failed rebuild
-- with a served graph whose node ids resolved against a table describing a
-- graph that never existed. Column names match core.models.BorderCrossing,
-- which reads it unqualified through the search path exactly as Segment does.
CREATE TABLE {schema}.border_crossing (
    id              bigserial PRIMARY KEY,
    node_id         bigint      NOT NULL UNIQUE,
    location        geometry(Point, 4326) NOT NULL,
    osm_way_id      bigint      NOT NULL,
    state_a         varchar(2)  NOT NULL,
    state_b         varchar(2)  NOT NULL
);

CREATE INDEX border_crossing_way_idx ON {schema}.border_crossing (osm_way_id);

-- The road network a phone searches with no signal (`pipeline.offline_network`; off-grid
-- riding, the owner, 2026-11-12): every way a bicycle may ride, with its located OSM node
-- ids (two ways meet where they share one), its stress level times 2, one-way for a bicycle
-- (`direction`: 1 along, -1 against, 0 both), the flags of frontend lib/offlineRouter.ts
-- (2 walk, 4 unpaved) and its name. The API cuts a route's corridor from it
-- (`core.offline_network`). Created whole on every rebuild with the segment table; a live
-- schema built before it has none, and the API then answers that it is not built yet.
CREATE TABLE {schema}.offline_way (
    osm_way_id      bigint      PRIMARY KEY,
    node_ids        bigint[]    NOT NULL,
    geometry        geometry(LineString, 4326) NOT NULL,
    level2          smallint    NOT NULL CHECK (level2 BETWEEN 2 AND 10),
    flags           smallint    NOT NULL DEFAULT 0,
    direction       smallint    NOT NULL DEFAULT 0 CHECK (direction IN (-1, 0, 1)),
    name            text
);

-- The named places a phone searches with no signal (`pipeline.offline_places`; Go with no signal,
-- Stephen, 2026-12-03): each place's name, kind (offline_places.KINDS) and point, carried in the
-- no-signal squares. Created whole on every rebuild; a live schema built before it has none, and
-- the squares then carry no places.
CREATE TABLE {schema}.offline_place (
    name            text        NOT NULL,
    kind            text        NOT NULL,
    geometry        geometry(Point, 4326) NOT NULL
);

-- What the no-signal squares' junction prices need beside the segments
-- (`pipeline.offline_junctions`; the owner, 2026-12-25): the public roads a bicycle may not ride,
-- which a rider still has to cross, and the signals and signs on the nodes, as the router reads
-- them (`direction`: the way's order it faces, 0 both; `minor`: only the lesser road stops). A
-- live schema built before them has none, and its squares then carry no prices.
CREATE TABLE {schema}.offline_barred (
    osm_way_id      bigint      PRIMARY KEY,
    node_ids        bigint[]    NOT NULL,
    geometry        geometry(LineString, 4326) NOT NULL,
    name            text
);
CREATE TABLE {schema}.offline_sign (
    node_id         bigint      PRIMARY KEY,
    kind            text        NOT NULL CHECK (kind IN ('signal', 'stop', 'yield')),
    direction       smallint    NOT NULL DEFAULT 0 CHECK (direction IN (-1, 0, 1)),
    minor           boolean     NOT NULL DEFAULT false,
    geometry        geometry(Point, 4326) NOT NULL
);
"""


# The search for where two streets cross ("14th and U"; core.street_corners) reads the ways by the
# start of their name, then by where they are, so it fetches from the table only the ways of a
# street so named near the rider: by the geometry index alone it fetched every road for miles.
# The start is the first word, with the word before it where that is a direction ("north 14th",
# "north capitol"): CORNER_SIDES. Where they are is the way's bounds in hundredths of a degree
# (about 1 km), rounded down: 8 bytes, and enough to leave out the rest of the region.
CORNER_SIDES = ("north", "south", "east", "west")


def corner_key(name: str) -> str:
    """The SQL for the start of a name, of the SQL text `name`. The search must use the very
    expression the index is on, and puts the words typed through it too."""
    words = f"regexp_replace(lower({name}), '[^[:alnum:]]+', ' ', 'g')"
    first = rf"'(?:(?:{'|'.join(CORNER_SIDES)}) )?[[:alnum:]]+'"
    return f"""(coalesce(substring({words} from {first}), '') COLLATE "C")"""


def corner_bound(edge: str, geometry: str) -> str:
    """The SQL for one of a way's bounds (`edge`: XMin, YMin, XMax or YMax), as the index has it."""
    return f"(floor(ST_{edge}({geometry}) * 100)::smallint)"


_CORNER_ON = ", ".join(
    [
        corner_key("name"),
        *(corner_bound(edge, "geometry") for edge in ("YMin", "YMax", "XMin", "XMax")),
    ]
)
# Each table's, by the index's name: the rebuild makes them with the rest (SEGMENT_INDEX_DDL), and
# `manage.py ensure_live_indexes` on a live table from before them.
CORNER_INDEXES = {
    f"{table}_corner_idx": (table, f"({_CORNER_ON}) WHERE name IS NOT NULL")
    for table in ("offline_way", "offline_barred")
}


# The segment table's indexes, apart from its unique key. Separate from SEGMENT_DDL so
# the rebuild can create them after its bulk insert (`create_segment_indexes`): building
# a GiST index over the loaded rows is much cheaper than maintaining nine of them row by
# row through a multi-million-row insert, and gives tighter trees.
SEGMENT_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS segment_way_idx ON {schema}.segment (osm_way_id);
CREATE INDEX IF NOT EXISTS offline_way_geom_idx ON {schema}.offline_way USING gist (geometry);
CREATE INDEX IF NOT EXISTS offline_place_geom_idx ON {schema}.offline_place USING gist (geometry);
CREATE INDEX IF NOT EXISTS offline_barred_geom_idx ON {schema}.offline_barred USING gist (geometry);
CREATE INDEX IF NOT EXISTS offline_sign_geom_idx ON {schema}.offline_sign USING gist (geometry);
CREATE INDEX IF NOT EXISTS segment_geom_idx ON {schema}.segment USING gist (geometry);
CREATE INDEX IF NOT EXISTS segment_stress_idx ON {schema}.segment (stress_tier);
-- The stress tiles' zoomed-out levels draw only the paths and trails
-- (trails_predicate) and then the busy roads (busy_predicate); this index
-- holds only the busy-road level's rows, which include the trails', so a z10 tile's scan
-- does not read the whole region's streets to find them.
CREATE INDEX IF NOT EXISTS segment_overview_geom_idx ON {schema}.segment USING gist (geometry)
    WHERE {overview};
-- The trail seek reads only its corridors (SEEK_INDEX_PREDICATE), a band at a
-- time; this index holds just those rows (core.trailseek.corridor_segments).
CREATE INDEX IF NOT EXISTS segment_seek_geom_idx ON {schema}.segment USING gist (geometry)
    WHERE {seek};
-- The dirt seek's gravel (GRAVEL_INDEX_PREDICATE; core.dirtseek.query).
CREATE INDEX IF NOT EXISTS segment_gravel_geom_idx ON {schema}.segment USING gist (geometry)
    WHERE {gravel};
-- The scenic roads near a point (core.scenic_near): only the designated ways.
CREATE INDEX IF NOT EXISTS segment_scenic_geom_idx ON {schema}.segment USING gist (geometry)
    WHERE scenic IS NOT NULL;
-- The z12-13 ride layer's tiles (RIDE_INDEX_PREDICATE).
CREATE INDEX IF NOT EXISTS segment_ride_geom_idx ON {schema}.segment USING gist (geometry)
    WHERE {ride};
-- The popular corridors and long calm roads the z10-11 tiles keep (ZOOMED_OUT_INDEX_PREDICATE).
CREATE INDEX IF NOT EXISTS segment_zoomed_out_geom_idx ON {schema}.segment USING gist (geometry)
    WHERE {zoomed_out};
""" + "".join(
    f"CREATE INDEX IF NOT EXISTS {name} ON {{schema}}.{table} {on};\n"
    for name, (table, on) in CORNER_INDEXES.items()
)


def create_segment_schema(schema: str, indexes: bool = True) -> None:
    """Build an empty segment schema. Idempotent only at the schema level.

    `indexes=False` leaves out SEGMENT_INDEX_DDL, for the rebuild's staging schema:
    `create_segment_indexes` adds them once the segments are written.
    """
    validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(SEGMENT_DDL.format(schema=schema))
    if indexes:
        create_segment_indexes(schema, analyze=False)


def create_segment_indexes(schema: str, analyze: bool = True) -> None:
    """Create the segment table's indexes and the offline tables', then (by default) ANALYZE
    the segments and what the crossing search reads (its indexes are on expressions, which the
    planner knows nothing of until then).

    The rebuild calls it straight after the bulk insert, before the steps that
    update and join the rows, so every one of those has the indexes it always had.
    """
    validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(
            SEGMENT_INDEX_DDL.format(
                schema=schema,
                overview=OVERVIEW_INDEX_PREDICATE,
                seek=SEEK_INDEX_PREDICATE,
                gravel=GRAVEL_INDEX_PREDICATE,
                ride=RIDE_INDEX_PREDICATE,
                zoomed_out=ZOOMED_OUT_INDEX_PREDICATE,
            )
        )
        if analyze:
            for table, _ in CORNER_INDEXES.values():
                cursor.execute(f"ANALYZE {schema}.{table}")
            cursor.execute(f"ANALYZE {schema}.segment")


def drop_segment_schema(schema: str) -> None:
    validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


def refuse_unswappable_schema(schema: str) -> str:
    """Refuse a staging name that names something the rebuild must never drop.

    `writers.refuse_live_schema` is the same rule for the additive writers, and
    it was the only one: this function runs `DROP SCHEMA ... CASCADE` as the
    very first thing the rebuild does, against whatever `ROUTEMAKER_STAGING_
    SCHEMA` happens to say. With staging set to the live name - a typo, a
    copied `.env`, a second deployment on one host - the first stage of the
    weekly rebuild deletes the served graph before it has fetched a single
    byte, and the rollback target goes the same way if it names that.

    `public` is here for a harder reason than either: it is where every
    migrated table lives - users, sessions, memberships, the audit log - and
    `DROP SCHEMA public CASCADE` is the whole deployment, not one week's tiles.
    It arrives with the rest of `RESERVED_SCHEMAS`, the catalogs included.

    Settings refuses these names at import as well. Both layers, because the
    settings check is what an operator meets on the next deploy and this one is
    what stands in front of the DDL however the name arrived.
    """
    from django.conf import settings

    validate_schema_name(schema)
    refuse_reserved_schema(schema)
    protected = {
        settings.SEGMENT_SCHEMA_LIVE: "the schema being served",
        settings.SEGMENT_SCHEMA_RETIRED: "the schema a rollback puts back",
    }
    if schema in protected:
        raise ValueError(
            f"refusing to drop and recreate {schema!r}: it is {protected[schema]}. "
            "The rebuild resets its staging schema only."
        )
    return schema


def refuse_undroppable_retired(retired: str, live: str, staging: str) -> str:
    """Refuse to drop a retired name that is really one of the other two.

    The swap's first statement is `DROP SCHEMA IF EXISTS {retired} CASCADE`, and
    `retired` is derived - `<live>_old` - rather than configured, which is
    exactly why nothing checked it. Two ways it stops being a name of its own:
    the identifier truncation `validate_schema_name` now bounds, which collapses
    `<live>_old` onto `<live>`; and a staging setting that happens to spell the
    retired name, which the settings layer refuses but which this function is
    the last stop for. Either way the statement deletes the graph being served
    or the one this rebuild just built, half a second before renaming it.

    Cheap, and it runs inside the swap's transaction on the one path where
    being wrong is unrecoverable.
    """
    refuse_reserved_schema(retired)
    if retired == live:
        raise ValueError(
            f"refusing to drop {retired!r}: it is also the live schema. The retired name is "
            f"{live!r} plus {RETIRED_SUFFIX!r}, so this means the identifier was truncated, "
            "and the drop would delete the graph the next statement renames."
        )
    if retired == staging:
        raise ValueError(
            f"refusing to drop {retired!r}: it is also the staging schema, which holds the "
            "build this swap is about to promote."
        )
    return retired


def reset_segment_schema(schema: str) -> None:
    """Drop and recreate a staging schema, empty.

    The first stage of every rebuild. Nothing created the schema before the
    first rebuild on a real box, so it failed on a missing relation, and every
    later one inserted into a schema still holding last week's rows. It runs
    first rather than in the segment writer because the crossings table is
    written several stages earlier than the segments and would otherwise be
    dropped along with the schema it had just been written into.

    Which is why the name is checked before anything is dropped: the first
    thing the first stage of the rebuild does is destructive, and the name it
    is handed comes from the environment.

    The segment table comes back without its indexes (`create_segment_indexes`).
    """
    refuse_unswappable_schema(schema)
    drop_segment_schema(schema)
    # Without the segment indexes: WRITE_SEGMENTS creates them after its insert.
    create_segment_schema(schema, indexes=False)


def schema_exists(schema: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM information_schema.schemata WHERE schema_name = %s", [schema])
        return cursor.fetchone() is not None
