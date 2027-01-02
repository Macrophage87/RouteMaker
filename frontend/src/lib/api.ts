/**
 * POST /api/route, and what each of its answers means to a rider.
 *
 * The request and response are the SHARED API CONTRACT's. PLAN.md wants these
 * types generated from the API's OpenAPI schema; until that step exists they
 * are written out here, against the contract rather than against a guess.
 */
import { encodePolyline6 } from "./polyline.ts";
import type { TripLeg } from "./transitMarks.ts";
import type { MtbReading } from "./mtbMode.ts";
import { formatRoughOneUnit, formatRoughDistance, formatSeconds, unitsFirstDeep } from "./format.ts";
import { noteArrived } from "./departure.ts";
import type { LonLat } from "./geo.ts";
import { runs, twoPointsOnly, type PresetId } from "./presets.ts";
import { VIA_MARKS, exactIndices } from "./pointKinds.ts";
import { readAvoidStairs } from "./avoidStairs.ts";
import { paceKmh, readRunPace } from "./runPace.ts";
import type { StressMetres } from "./stressBar.ts";
import type { FacilityMetres } from "./facilityBar.ts";
import type { NearbyStationsAnswer, StationAction } from "./stations.ts";
import { language, t } from "./i18n.ts";
import { OFFLINE_SAID } from "./appWorker.ts";
import type { WithClosures } from "./closureMap.ts";
import { closureFields, dialFields, type Bike, type Carrying, type Dials, type Ending, type When } from "./dials.ts";
import { serverSaid } from "./serverSaid.ts";

/**
 * One coloured section of the route, in whole metres along its traced length
 * (core.api.StressSpanOut; OWNER-DECISIONS item 81). `tier` 1-5 or null
 * (unknown), `facility` the class or null.
 */
export interface StressSpan {
  from_m: number;
  to_m: number;
  tier: number | null;
  facility: "path" | "protected" | "lane" | "none" | null;
  /**
   * Whether the section's segments are unpaved (OWNER-DECISIONS 302): true is drawn in
   * the unpaved brown, false paved, null (or absent: an older API) an unknown surface,
   * drawn as paved. Spans split where the surface changes.
   */
  unpaved?: boolean | null;
  /**
   * On an unpaved section: true on a natural or rough surface (dirt, grass, a rutted track),
   * drawn brown; false on gravel, drawn grey (2026-10-21); null or absent: not known, brown.
   */
  rough?: boolean | null;
  /**
   * A half step (OWNER-DECISIONS 461a): `tier` is its lower level and the section is 0.5 above it, drawn
   * in the half step's own colour (routeColours.ts). Absent on a whole level, and from an older API.
   */
  half?: boolean | null;
  /**
   * A Mass Ride's only (OWNER-DECISIONS 325-327, 387): the section's capacity in riders per
   * minute on the flat, the lowest along it (its narrowest point), or null where the table has
   * none for it. Absent on every other ride type, and from an older API or a table built before
   * the capacity column: the route is then drawn by stress, as it was. A Mass Ride's spans split
   * where the capacity changes band, so a section is one colour.
   */
  rpm?: number | null;
  /**
   * A Mass Ride's only: the section is outside the District (border roads count as inside,
   * OWNER-DECISIONS 420), where Mass Ride figures are not supported yet (427): `rpm` is null and
   * the line keeps its traffic-stress colour, not the no-figure grey.
   */
  outside_dc?: boolean;
  /**
   * A sidewalk or crosswalk ridden as one (core.routing.stress_spans; the owner, 2026-12-10): drawn as grey
   * concrete with dashes (routeColours.ts ROUTE_SIDEWALK), not in its level's colour. Absent elsewhere, and
   * from an older API.
   */
  sidewalk?: boolean | null;
}

/** One sustained climb of the profile (core.api.ProfileClimbOut; OWNER-DECISIONS 322, 328(c)). */
export interface ProfileClimb {
  from_m: number;
  to_m: number;
  gain_m: number;
  avg_grade_pct: number;
  max_grade_pct: number;
  /** The highest LTS tier (1-5) of the sections it rides; null: not known. */
  tier: number | null;
  /** Mass Ride only: the most the climb takes off a stretch's riders a minute, in percent. */
  capacity_drop_pct?: number | null;
  /** Mass Ride only: the least the climb carries, riders a minute. */
  min_riders_per_min?: number | null;
}

/**
 * A Mass Ride's major junction (core.api.ProfileCrossingOut; OWNER-DECISIONS 333, 396): one that
 * crosses or joins a road of LTS 3 or higher, whatever its control, or any junction with a stress
 * rating.
 */
export interface ProfileCrossing {
  m: number;
  /** The cross street as mapped; null if unnamed. */
  street: string | null;
  /** The planner's junction marker: orange (triangle), red (diamond); null: major only for its busy road (a dot). */
  severity: "orange" | "red" | null;
  control: "signal" | "stop" | "cross_stop" | "all_stop" | "none";
  lanes: number | null;
  crossed_tier: number | null;
  /** The road is a half step above `crossed_tier` (2.5, 3.5, 4.5); absent from an older API. */
  crossed_half?: boolean;
  /** Why it is major: flagged by the planner, a busy road crossed, or one joined; absent from an older API. */
  kind?: "flagged" | "crossing" | "joining";
  /** The crossed road is LTS 3 or worse (OWNER-DECISIONS 142). */
  corkers_needed: boolean;
  /** The crossed or joined road is one-way there (1 corker), two-way (false: 2), or not known (null, absent: 2). */
  oneway?: boolean | null;
  /** A divided road (two one-way carriageways counted as one): two approaches, so 2 corkers. */
  divided?: boolean | null;
  /** Through lanes on each approach of that road (per direction), if known; absent from an older API (PLAN item 139's per-lane rule, `corkersFor`). */
  approach_lanes?: number | null;
}

/** A stretch of the profile, metres along the route (core.api.ProfileRangeOut). */
export interface ProfileRange {
  from_m: number;
  to_m: number;
}

/**
 * The route's elevation along its distance (core.api.ProfileOut; OWNER-DECISIONS 322, 323), as
 * parallel arrays, one entry a router sample in the order ridden. On a Mass Ride it also has the
 * grade-adjusted riders a minute at each sample, the narrowest point and the major junctions
 * (328, 332, 333, 396). Absent from an older API, null where no leg had elevation. A route over
 * about 60 km is thinned to about 2,000 samples (each window keeps its steepest grade, its lowest
 * riders figure and its gaps).
 */
export interface RouteProfile {
  interval_m: number;
  /** Metres along the route to each sample (a joint between legs is two samples at one place; a leg with no elevation, a null at each end). */
  m: number[];
  /** Metres; null where the router had none. */
  elevation_m: (number | null)[];
  /** Percent, signed, positive uphill; read across four samples. */
  grade_pct: (number | null)[];
  climbs: ProfileClimb[];
  /** Mass Ride only: riders a minute, grade-adjusted; null where the width is not known or the stretch is marked Avoid. */
  riders_per_min?: (number | null)[] | null;
  /** Mass Ride only: the level riders a minute at each sample, from the width alone (the group's length is read from it, PLAN 128, 139); absent from an older API. */
  level_riders_per_min?: (number | null)[] | null;
  flow?: {
    narrowest_riders_per_min: number | null;
    narrowest_m: number | null;
    typical_riders_per_min: number | null;
    /** The group's cruising pace, m/s (routemaker.flow.CRUISE_PACE_MS, 7 mph); absent from an older API. */
    cruise_pace_ms?: number | null;
    /** The level figure of the road a group's length is read on where no width is known on the route (two 11 ft lanes). */
    default_level_riders_per_min?: number | null;
  } | null;
  /** Mass Ride only: the major junctions; null where they were not checked (never "none"), [] where there are none. */
  crossings?: ProfileCrossing[] | null;
  /** Mass Ride only: false where only the flagged junctions could be read, so `crossings` may be incomplete; null with `crossings` null. */
  crossings_complete?: boolean | null;
  /** Mass Ride only: the stretches marked Avoid (325: no carrying capacity). */
  avoid?: ProfileRange[] | null;
  /** Mass Ride only: the stretches of a leg that could not be traced: width and junctions not known. */
  unchecked?: ProfileRange[] | null;
  /** Mass Ride only: the stretches outside DC, with no riders a minute (OWNER-DECISIONS 427). */
  outside_dc?: ProfileRange[] | null;
  /** Every ride type but Mass Ride: the rolling stress score, calm miles per mile (OWNER-DECISIONS 460.12, 461d, 461e; core.api.ProfileCalmOut). */
  calm?: ProfileCalm | null;
}

/** The rolling stress score (routemaker.calm): calm (quiet-street) miles per actual mile over the mile around each sample, junctions included. */
export interface ProfileCalm {
  /** The window's length, metres (about a mile, 461e). */
  window_m: number;
  /** At each of `profile.m`; null where the window holds nothing rated. */
  ratio: (number | null)[];
  /** Each stretch at its own multiplier: the faint step line. */
  steps: { from_m: number; to_m: number; ratio: number | null; tier: number | null }[];
  /** Calm metres counted at one place: a junction's own cost, or Avoid's entry charge. */
  points: { m: number; calm_m: number; kind: "junction" | "avoid_entry"; severity: "orange" | "red" | null; rated_level?: number | null }[];
  total_calm_m: number;
  rated_m: number;
  /** False where the junctions could not be read, so none are counted. */
  junctions_counted: boolean;
  /** Where the words change: LTS 1-2 below the first, LTS 3 to the second, LTS 4 above. */
  bands: number[];
  /** True while each tier's cost is the middle of its modelled range. */
  estimate: boolean;
}

/**
 * One stressful junction of the route (core.api.IntersectionOut; OWNER-DECISIONS
 * item 172). Only flagged ones are listed: a neighbourhood stop sign never is.
 */
/** One movement at a rated junction (core.api.RatedMoveOut). */
export interface RatedMove {
  move: "cross" | "left" | "along";
  /** 1 to 5 in half steps. */
  level: number;
  /** The seconds the raters expect it to take; null or absent where not given. */
  wait_s?: number | null;
}

/** The raters' reading of a junction where it set the junction's cost (core.api.RatedJunctionOut). */
export interface RatedJunction {
  /** The movement the route makes there. */
  move: RatedMove["move"];
  /** That movement's level: the dot's colour. */
  level: number;
  /** Our trained model gave the levels, not the raters. */
  estimated?: boolean;
  /** Every movement that can be made there. */
  moves: RatedMove[];
}

export interface JunctionWarning {
  /** Metres along the route's traced length. */
  m: number;
  lon: number;
  lat: number;
  severity: "orange" | "red";
  /** US units first: "Left turn across a 4-lane 35 mph (56 km/h) road, no signal". */
  reason: string;
  /** The busy road's LTS, 3-5; null if unknown. */
  crossed_tier: number | null;
  /** The road is a half step above `crossed_tier`; absent from an older API. */
  crossed_half?: boolean;
  movement: "left" | "straight" | "right";
  control: "signal" | "stop" | "cross_stop" | "all_stop" | "none";
  kind: string;
  cost_ft: number;
  /** The same cost in calm miles, 2 places (OWNER-DECISIONS 467, 469b); absent from an older API. */
  calm_mi?: number | null;
  /** The metric of `calm_mi`. */
  calm_km?: number | null;
  /**
   * The ride time that changed this junction's cost (468a, 469c-469e): more at weekday
   * rush hours, less at the weekend or at night. Null or absent where the hour changed
   * nothing, so the planner says nothing about it.
   */
  time_band?: "weekday_rush" | "weekend" | "night" | null;
  /**
   * Mass Ride only (OWNER-DECISIONS 233, 234): the number, from 1, of the group of
   * signalized crossings this junction is one of (`RouteResponse.intersection_groups`);
   * null or absent if it is in none. The junction stays in the list and on the map.
   */
  group?: number | null;
  /** The raters' reading, where it set this junction's cost (marked from level 3 up); null or absent where the model priced it. */
  rated?: RatedJunction | null;
}

/**
 * A Mass Ride's run of signalized crossings, each within a quarter mile of the
 * one before (core.api.IntersectionGroupOut; OWNER-DECISIONS 233, 234): one row in
 * the junction list that opens onto its members.
 */
export interface JunctionGroupSummary {
  group: number;
  from_m: number;
  to_m: number;
  count: number;
  /** How many of the crossed roads are LTS 4 or Avoid. */
  lts4: number;
  /** The first three streets crossed, as mapped. */
  streets: string[];
  /** How many more streets than `streets` has. */
  more: number;
  /** The worst member's. */
  severity: "orange" | "red";
  /** Positions in `intersections` of its crossings, in route order. */
  members: number[];
  /** "1.0 to 1.6 mi (1.6 to 2.6 km): 6 crossings with traffic signals (...), 2 of them heavy-traffic roads (LTS 4)"; no severity. */
  text: string;
}

/** A categorised climb a route rides uphill (core.api.HillClimbOut; FOLLOWUP-HILL-SEEK). */
export interface HillClimb {
  id: string;
  category: "5" | "4" | "3" | "2" | "1" | "HC";
  length_m: number;
  gain_m: number;
  grade_pct: number;
  from_m: number;
  to_m: number;
  unpaved: boolean;
  name: string | null;
  /** "Category 4 climb, 0.8 miles (1.3 km) at 5.0%, 262 ft (80 m) gained". */
  text: string;
  /** Whether the hill seek asked the router for it. */
  sought: boolean;
}

/**
 * One entry of the route's description (core.api.DescriptionEntryOut;
 * OWNER-DECISIONS 220): a stretch of one street at one stress tier, a
 * junction that is not a turn, or a leg boundary (`via`: "Stop 1 at ..." or "Via point at ..."). `text` is the one plain
 * sentence to read aloud, US units first.
 */
export interface DescriptionEntry {
  /**
   * "avoid": an Avoid-rated junction ahead (OWNER-DECISIONS 307), at a point. "workzone": a live
   * work zone along the route (FOLLOWUP-WORKZONES), severity "red" for a closure, "orange" for a
   * penalty; or, at 0 with no severity, the work-zone disclaimer or the feeds not read. "climb": a
   * categorised climb the route rides uphill, from its foot to its summit, where Mountain Goat's hill
   * seek ran (FOLLOWUP-HILL-SEEK). "hazard": a known road hazard the route rides (v0.10.0;
   * core/route_hazards.py): cobblestones or rails in the road, a trail shared with ATVs and dirt bikes, or a ferry.
   */
  kind: "stretch" | "junction" | "via" | "walk" | "avoid" | "workzone" | "climb" | "hazard";
  from_m: number;
  to_m: number;
  from_mi: number;
  to_mi: number;
  street: string | null;
  tier: number | null;
  /** "none": the map says the way has no bike facility; null: not known (an older API sent null for both; round-2 D28). */
  facility: "path" | "protected" | "lane" | "none" | null;
  /** On a stretch: whether its road is one-way where it ends; null or absent where not known (round-2 D26). */
  oneway?: boolean | null;
  turn: {
    /** "bear_left" / "bear_right": a change of street 20 to 60 degrees off straight (describe.SLIGHT_MIN_DEG, BEAR_MAX_DEG). */
    /** "uturn": back the way the route came on the same way, at a dead end (describe.UTURN_DEG, round-3 audit D31). */
    movement: "left" | "straight" | "right" | "bear_left" | "bear_right" | "uturn" | null;
    onto: string | null;
    control: "signal" | "stop" | "cross_stop" | "all_stop" | "none" | null;
    severity: "orange" | "red" | null;
    /** A fork along one way (describe.fork_movement): "Bear right to stay on ...". */
    stay?: boolean | null;
    /**
     * An unusual junction's ways (v0.10.0, describe.junction_shape), in degrees from straight ahead, clockwise
     * positive: the ride card draws them in place of the plain arrow. Absent or null at a plain crossroads or T.
     */
    shape?: { out: number; others: number[]; main?: "before" | "after" | null; ring?: "right" | "left" | null } | null;
    /** The way off a circle (v0.10.0, describe.circle_exit): "Take the 3rd exit onto P Street Northwest at Dupont Circle Northwest". */
    exit?: { number: number; circle: string | null } | null;
    /**
     * A short path across a road between two turns (describe._crossing; the owner, 2026-10-20: "It should have told
     * me to cross the street and turn left"): the road crossed, said in place of the turn ("Cross Redland Road").
     */
    cross?: string | null;
    /**
     * A turn onto a path on the far side of a road the route goes straight across just before it (describe._far_side_turns;
     * the owner, 2026-10-24: "make it clear both from the arrow and directions to cross the road then turn right"): the
     * road, said before the turn ("Cross Saint Paul Street, then right onto ...").
     */
    across?: string | null;
    /**
     * With `across`: the turn made off a way alongside that road to cross it ("left" or "right"; the owner,
     * at West Basin Drive: "Left across road then right"), drawn on the ride card.
     */
    across_from?: "left" | "right" | null;
    /**
     * A turn off a path beside a road that takes the route over that road (the owner, 2026-11-11, off Kenyon Street's
     * left-side track right onto Warder Street: one turn, not "Cross Kenyon Street, then right"): the road, never said;
     * Ride draws it alongside with the turn over it. Absent elsewhere and from older APIs.
     */
    over?: string | null;
    /**
     * A turn onto an unnamed path that leads to a named one (describe._toward, round-2 D21): that one's name, said with
     * the path ("Right onto the path to Rock Creek Trail"). `onto` stays "path". Null elsewhere; absent from older APIs.
     */
    toward?: string | null;
    /** The raters' level for the movement made there (3 or more), where a rating priced the junction; absent elsewhere. */
    rated_level?: number | null;
  } | null;
  severity?: "orange" | "red" | "avoid" | null;
  via?: number | null;
  /**
   * On a stretch: its surface where the route's segments say it is unpaved
   * (OWNER-DECISIONS 280), as the text also says; null where paved or not known.
   * Absent from an older API.
   */
  surface?: "unpaved" | "partly unpaved" | null;
  /**
   * The text with painted lanes on LTS 4 and Avoid not called bike lanes (the
   * "Show bike lanes on high-stress roads" switch off, OWNER-DECISIONS 275);
   * null where that is `text` itself. Absent from an older API.
   */
  text_lanes_hidden?: string | null;
  /** On a "hazard": what it is, so Ride words it itself; absent from an older API. */
  kinds?: ("cobbles" | "rails" | "atv" | "ferry")[] | null;
  /**
   * On a work zone or closure (v0.8.2): its source and until when, "Source: DDOT permits, until Nov 14.",
   * shown in small text under `text` and never read out (the owner, 2026-10-17). Absent from an older API.
   */
  citation?: string | null;
  /**
   * On a stretch: `street` is only its trail's route relation's name (no way of it carries it), so the
   * ride never cues "Continue onto" it. Absent from an older API.
   */
  relation_name?: boolean;
  /**
   * On a stretch whose shown name (its turn's `onto`, else `street`) is a trail OpenStreetMap records a blaze for (core/trail_blazes.py): its color, one of
   * the map's BLAZE_LABEL words ("red"), shown as a painted blaze beside the name (BlazeChip.tsx). Null or absent
   * elsewhere, from an older API and in a saved route planned before it.
   */
  blaze?: string | null;
  /**
   * On a stretch on a path: the busy roads it crosses straight over that no turn or junction entry says (the owner,
   * 2026-11-03: "when the trail crosses the road ... announce that"), each where along the route (scaled as the
   * entries) and the road, "the road" where it has no name; Ride says "Cross Layhill Road." Absent from an older API.
   */
  crossings?: { at_m: number; road: string }[] | null;
  /**
   * On an "avoid": why the junction is rated Avoid ("no safe crossing"), as `street` is its name; Ride words its cue
   * from the two (round-2 audit R2). Absent from an older API.
   */
  reason?: string | null;
  /**
   * On a Mass Ride's entry for a group of signalized crossings (OWNER-DECISIONS 233, 234).
   * `crossings` lists each crossing in the full description (OWNER-DECISIONS 248) and is
   * null in the overview, which keeps one line per group.
   */
  group?: {
    number: number;
    count: number;
    lts4: number;
    streets: string[];
    more: number;
    crossings?: DescriptionCrossing[] | null;
  } | null;
  text: string;
}

/** One crossing of a group, as a sub-entry of the full description (core.api.DescriptionCrossingOut). */
export interface DescriptionCrossing {
  from_m: number;
  from_mi: number;
  street: string | null;
  severity?: "orange" | "red" | null;
  crossed_tier?: number | null;
  /** The road is a half step above `crossed_tier`; absent from an older API. */
  crossed_half?: boolean;
  /** "At 1.1 mi (1.8 km): Cross 17th Street Northwest (LTS 4) at a signal (Very high stress junction)." */
  text: string;
}

/** What the search over the router's routes did (core.api.CalmSearchOut). */
export interface CalmSearch {
  rate: number;
  rounds: number;
  excluded: number;
  /**
   * Why it stopped short or did not run; null when it ran to its end. Among them
   * "target_distance" (no route within the rider's target: `no_fit`) and "ceiling"
   * (the next routes it found were all past `ceiling_m`, so a calmer, longer route
   * may exist).
   */
  limited: string | null;
  /** Where it ran out of time or did not run on a trip this long: the token of the server's later look for a calmer route (GET /api/route/calmer/{token}). */
  later?: string | null;
  /**
   * True only when no route within the rider's target distance was found: the
   * answer is then the calmest route found (OWNER-DECISIONS 267, 298(2)), flagged
   * with `over_target_m`, and may be past `ceiling_m` too. Null or absent otherwise.
   */
  no_fit?: boolean | null;
  original_m?: number | null;
  extra_distance_m?: number | null;
  exposure_before_m?: number | null;
  exposure_after_m?: number | null;
  /** The top of the traffic slider (OWNER-DECISIONS 271): the rider's target distance (null: none), and whether they set it. */
  target_distance_m?: number | null;
  target_distance_set?: boolean | null;
  /** The longest the search would go: 1.25 times the target, or 1.6 times the router's own route with none. */
  ceiling_m?: number | null;
  /** Whether the route is within the target (null with none). */
  fits?: boolean | null;
  /** How far past the target the route is, metres (0 within it, null with none): always said. */
  over_target_m?: number | null;
  /** Where the router's own route was past the target: the traffic position the first route that fits was found at. */
  fitted_at?: number | null;
  /**
   * What the direct guard weighed below the top of the slider (core.routing `_worth_first`): the traffic position
   * kept (null: the ride type's own), the ratio, each route's figures and verdict, and the answered route's longest
   * unbroken runs of LTS 3 or worse and of LTS 4 or worse, metres.
   */
  direct_guard?: {
    kept_at: number | null;
    ratio: number;
    routes: Record<string, number | string | null>[];
    busy_run_m: number | null;
    lts4_run_m: number | null;
  } | null;
  /** A trip past the working span, planned leg by leg. */
  long?: { legs: number; searched: number; skipped: number; stops: number[]; answered?: string | null } | null;
}

/** How much longer the route is than the most direct legal one (core.api.DetourOut). */
export interface Detour {
  basis: "direct_route" | "straight_line";
  reference_m: number;
  ratio: number | null;
  extra_m: number;
  level: "note" | "warning" | "strong" | null;
  /** Metres of LTS 3 and worse the detour avoids, where known. */
  avoided_m?: number | null;
}

/** What a loop's way back shares with its way out (core.api.LoopOut). */
export interface LoopInfo {
  overlap_pct: number | null;
  shared_m: number | null;
  return_m: number | null;
  excluded?: number;
  tried?: number;
  /** `out_and_back` where the way back is the way out whatever is avoided. */
  fallback?: string | null;
  /** The rider chose Out and back (2026-11-13): the same way back on purpose, nothing avoided. */
  same_way?: boolean;
}

/** One side-street dodge the planner found (core.api.DodgeOut, OWNER-DECISIONS 272). */
export interface Dodge {
  street: string;
  via: string[];
  lon: number;
  lat: number;
  length_m: number;
  action: "removed" | "kept" | "skipped" | "unchecked" | null;
  reason: string | null;
  avoided_m: number | null;
  needed_m: number | null;
  turns_saved: number | null;
  extra_m: number | null;
}

/** What the planner's dodge pass did (core.api.DodgesOut); nothing displays it yet. */
export interface Dodges {
  found: number;
  removed: number;
  kept: number;
  skipped?: number;
  checked: number;
  saved_m: number;
  limited: string | null;
  items: Dodge[];
}

/** A dock, a free-floating e-bike or the destination, as a bikeshare plan uses it (core.api.BikeshareStopOut). */
export interface BikeshareStop {
  kind: "dock" | "free_bike" | "outside_dock";
  name: string;
  lon: number;
  lat: number;
  station_id?: string | null;
  availability: "known" | "unknown";
  /** Bikes of the chosen type at the dock; null: unknown, or not a dock. */
  bikes_available: number | null;
  classic_available?: number | null;
  ebikes_available?: number | null;
  /** Free slots; null: unknown, or not a dock. */
  docks_available: number | null;
}

/** A walk's turn (2026-11-02, core.walk_turns): said in the rider's language with a ride's turn words (lib/walkCues.ts). */
export interface WalkTurn {
  /** "cross": a crossing the walk says (core/walk_pricing.py, 2026-11-02), with its control. */
  movement: "left" | "right" | "bear_left" | "bear_right" | "uturn" | "cross";
  /** The street turned onto, or crossed; null: a path or sidewalk with no name, or a road not named. */
  street: string | null;
  point: LonLat;
  /** A crossing's: at a signal, at a crosswalk with no signal, or neither. */
  control?: "signal" | "crosswalk" | "none" | null;
  /** A crossing's: a busy road is crossed. */
  busy?: boolean | null;
  /** A crossing's: a slip lane is crossed. */
  slip?: boolean | null;
}

/** A walk leg (core.api.BikeshareWalkOut). */
export interface BikeshareWalk {
  geometry: { type: "LineString"; coordinates: LonLat[] };
  distance_m: number;
  duration_s: number;
  to: string;
  /** Its turns in order, for turn-by-turn on foot; absent from an older API. */
  turns?: WalkTurn[];
}

/** A transit step's stop (2026-11-02): its name, where it is, and the scheduled seconds after leaving the step's first stop. */
export interface TransitStop {
  name: string;
  point: LonLat;
  after_s: number;
}

/** The operator's own price information (core.api.BikeshareFeeOut): information, not a quote. */
export interface BikeshareFee {
  name: string;
  price: string;
  currency: string;
  description: string;
}

/** One way to end an e-bike ride (core.api.BikeshareEndingOut, OWNER-DECISIONS 244). */
export interface BikeshareEnding {
  kind: Ending;
  offered: boolean;
  chosen: boolean;
  reason: "docks_only" | "far_from_docks" | "no_parking_zone" | "classic_bikes_end_at_docks" | null;
  reason_text: string | null;
  fee: BikeshareFee | null;
  fee_text: string | null;
  walk_m: number | null;
  text: string;
}

/**
 * The walks, docks, availability, fee and notes of a bikeshare plan (core.api.BikesharePlanOut,
 * FOLLOWUP-BIKESHARE). The route body around it is the ride leg between the docks.
 */
/** One step of a transit plan (core.transit, POST /api/route's `transit.steps`). */
export interface TransitStep {
  /** A transit leg's mode is its system's: `metro` (WMATA), `rail` (MARC), `light-rail`, `subway`, `bus`, `ferry`. */
  mode: "ride" | "take" | "bikeshare" | "walk" | "enter" | "exit" | "metro" | "rail" | "light-rail" | "subway" | "bus" | "ferry";
  /** The step in one sentence, US units first, as it is read aloud. */
  text: string;
  seconds: number;
  wait_s: number;
  to: string | null;
  lines: string[];
  /** A transit leg's system, by name: "Metro", "MARC". */
  system?: string | null;
  /** An infrequent service (over 15 min apart), or one WMATA predicts (`source` "live"): the departure taken, "7:42 am". */
  departs?: string | null;
  /** A frequent service: minutes between departures. */
  every_min?: number | null;
  /** Where a transit step's departure is from: "live" (WMATA's prediction, on a plan for now) or "scheduled". Null off transit. */
  source?: TimeSource | null;
  with_bike: boolean;
  /** A station's way in or out is by the elevator; null or absent: an older plan. */
  elevator?: boolean | null;
  /** Before the line opens: its first train, "5:12 am". */
  first_train?: string | null;
  /** Walking to a dock: the bike taken there. */
  bike?: Bike | null;
  /** Walking to a dock: its bikes are counted now, but taken later in the trip. */
  counted_now?: boolean;
  /** Your own bike is parked here and stays: a train or bus ahead takes none. Absent from an older API. */
  parks_bike?: boolean;
  /**
   * A Metro step's next trains its way now, from WMATA: "Live: Red Line toward Shady Grove in 3 min, 11 min."; a
   * Metrobus step's next buses (v0.9.0): "Live: bus 52 in 4 min, 13 min."
   */
  live?: { text: string; minutes: number[]; lines?: string[]; source: "live" } | null;
  /** The line of the departure taken, one of `lines`; null or absent where it has none of its own (an older API too). */
  line?: string | null;
  /** This step is the route's own line (drawn as the route); its coordinates are empty. */
  route_line: boolean;
  coordinates: LonLat[];
  /**
   * A ride after the route's own line (own bike or share bike), routed as that line is: its
   * sections by traffic stress along `coordinates`, in the form of the body's `stress_spans`, so
   * the map, its legend and the words colour and say it alike. Null or absent where it was not
   * routed in time (an older API too): the step is then drawn as a plain line.
   */
  stress_spans?: StressSpan[] | null;
  /** A transit step's stops in order, the one boarded and the one left included (stop by stop, 2026-11-02). */
  stops?: TransitStop[] | null;
  /** A transit step's way, by its last stop: "Shady Grove". */
  toward?: string | null;
  /** Every line that makes the ride and where its trains are signed to (Stephen, 2026-11-03: "Put the acceptable destination options"). */
  towards?: { line: string; toward: string }[] | null;
  /** A walk's turns in order, where it was routed in time (turn by turn on foot, 2026-11-02). */
  turns?: WalkTurn[] | null;
  /** A ride after the route line, routed: its length, climb and descent (metres) and elevation profile, so the
   * trip's totals and chart cover every ride (Stephen, 2026-10-21). Absent where it was not routed in time. */
  distance_m?: number | null;
  climb_m?: number | null;
  descent_m?: number | null;
  profile?: RouteProfile | null;
}

/** One way to make the trip (the owner, 2026-10-12): riding the whole way, walking it, or a transit trip. */
export interface TransitOption {
  /** Sent back as `transit_option` to plan this one. */
  key: string;
  /** "Ride, Metro to Federal Triangle (Orange Line), ride". */
  label: string;
  total_s: number;
  minutes: number;
  direct: boolean;
  /** Walking the whole way (Bikeshare + 🚶🚆🚌, where that is reasonable). */
  walk?: boolean;
  /** Novice and Nervous's hop past the busy stretch (v0.11.0, `novice_hop`): boards near it and gets off past it. */
  hop?: boolean;
  chosen: boolean;
  /**
   * Its rides' metres on busy roads (LTS 3 and up); null where a ride's roads are not known (absent from an older
   * API). The options are ranked by their time with that riding and their junction waits counted again (Stephen,
   * 2026-10-21), so this is what explains a slower trip listed above a quicker one.
   */
  busy_m?: number | null;
  /** Its rides' metres, an estimate where not routed. Absent from an older plan. */
  ride_m?: number | null;
  /**
   * It takes the rider's own bike through a Metro station whose elevators are all out: ranked 15 min down, its time
   * unchanged (Stephen, 2026-10-21); the row shows the elevator icon. Absent from an older API.
   */
  elevator_out?: boolean;
  /**
   * The station your own bike is parked at because a train or bus on the way takes none (the owner, 2026-12-24: "not to
   * outright remove things with the bike ban ... but should be flagged"), and that said: "No bikes on this train: park
   * yours at Paoli." Null where the bike comes along; absent from an older API.
   */
  parked_at?: string | null;
  parked_note?: string | null;
  /** Its legs compactly, for its row: "🚶 4 min · 🚲 12 min · 🔴 18 min" (lib/transitMarks.ts). */
  legs?: TripLeg[];
}

/**
 * The chosen trip's first infrequent departure (the owner, 2026-10-12: "make it clear when the next
 * departure would be and if cutting it close, put a timer"). Times are ISO 8601 with their offset.
 */
/** Where a transit time is from, said after it: "8:12 am scheduled" (the owner, 2026-10-12: "Make it clear whether it's a schedule or live."). */
export type TimeSource = "scheduled" | "live";

export interface TransitDeparture {
  /** Its index in `steps`. */
  step: number;
  system: string;
  /** "the MARC Penn Line". */
  vehicle: string;
  board_at: string | null;
  /** "7:42 am". */
  departs: string;
  departs_at: string;
  arrive_at: string;
  next: string | null;
  next_at: string | null;
  /** The next one's line, where it is another on the same tracks: "Silver Line". Absent from an older API. */
  next_line?: string | null;
  /** Time to spare at the stop, as planned. */
  spare_s: number;
  /** Under 5 minutes to spare: a countdown is shown. */
  close: boolean;
  /** The moment the plan is for. */
  planned_at: string;
  point: LonLat | null;
  /** The map's label: "MARC 7:42 am scheduled · 6 min spare". */
  label: string;
  /** Where its times are from (absent from older answers: scheduled). */
  source?: TimeSource;
}

/** A rail station with no service at all on a day (GET /api/transit/closures). */
export interface ClosedStation {
  name: string;
  system: string;
  lon: number;
  lat: number;
  /** "no MARC weekend service". */
  reason: string;
}

/** An open Metro station a WMATA incident names, or with an elevator out (GET /api/transit/closures). */
export interface StationAlert {
  name: string;
  lon: number;
  lat: number;
  alert: boolean;
  elevator_out: boolean;
}

/** One line's times at a station now (GET /api/transit/station-times; core.transit.station_times). */
export interface StationLineTime {
  /** "Metro", "MARC", "VRE", "Light RailLink". */
  system: string;
  /** The system's mode: "metro", "rail", "bus", ... (absent from an older server). */
  mode?: string;
  /** "Red Line", "Penn Line". */
  line: string;
  /** The stop's name in the timetable. */
  station: string;
  /** every: a frequent line's minutes between trains; next: the next train one way; none: no more today that way. */
  kind: "every" | "next" | "none";
  every_min: number | null;
  /** The train's last stop; null on a `none` for both ways. */
  toward: string | null;
  /** Local clock time: "5:42 pm". */
  time: string | null;
  at: string | null;
  /** Whether the line runs at all today (that way). */
  today: boolean;
  /** Asked with `all=1`: a commuter line's trains left today that way, the next first; null otherwise. */
  departures?: { time: string; at: string; toward: string }[] | null;
  /** The system's timetable credit, as its plans carry it; absent from an older server. */
  credit?: string;
  /** A rail line's colour, "#FB1303" (the feed's GTFS route_color); null or absent where none. */
  color?: string | null;
}

/** A Metro station's live values (core.transit_live.station; v0.7.0), credited "Data: WMATA". */
export interface StationLive {
  station: string;
  /** The next trains by line and way: minutes (0 arriving), and in words ("3 min, 11 min"; "arriving"). */
  trains: { line: string; toward: string; end?: [number, number] | null; track?: string | null; minutes: number[]; when: string }[];
  /** "Elevator out at Gallery Place: carry your bike on the stairs." */
  elevators: { words: string; where: string }[];
  /** WMATA's rail incidents on the station's lines. */
  alerts: string[];
  credit: string;
  as_of: string;
}

/** A line's next arrivals one way at a stop, from its agency's GTFS-realtime (core.live_arrivals; v0.46.0). */
export interface LiveArrival {
  system: string;
  mode?: string;
  /** The route, as `lines` names it. */
  line: string;
  /** The trip's last stop; null where the feed does not say. */
  toward: string | null;
  /** Each arrival as epoch seconds: the card counts its minutes from these when it draws them (absent from an older server). */
  at?: number[];
  /** Minutes until each arrival when the server answered (0: now): the fallback where `at` is absent. */
  minutes: number[];
  /** The same arrivals as clock times, "5:42 pm". */
  times: string[];
  color?: string | null;
  /** "Data: Pittsburgh Regional Transit". */
  credit: string;
  /** Our page of terms these times are used under, where the feed asks (Swiftly's). */
  rider_terms?: string | null;
}

export interface StationTimes {
  service_day: string;
  source: TimeSource;
  lines: StationLineTime[];
  /** Live values where the station is WMATA's and a reading is to hand; null or absent otherwise. */
  live?: StationLive | null;
  /** Live arrivals from the agencies' feeds: a line here is said live instead of its timetable; absent from an older server. */
  arrivals?: LiveArrival[];
}

/** A transit ride type's trip: scheduled times, with WMATA's predicted departures on a plan for now. */
export interface TransitPlan {
  mode: "bike-transit" | "bikeshare-transit" | "walk" | "walk-transit" | "run";
  /** The chosen option's key, and whether it is riding the whole way. */
  key: string;
  /** The trip asked for (`transit_option`) is no longer an option: the best is chosen in its place (absent from older answers). */
  asked_gone?: boolean;
  /**
   * A trip with stops (Stephen, 2026-11-03: "Each stop starts a new trip"): where each trip after a stop begins, by step.
   * Empty or absent: no stops. Ridden one trip at a time (lib/tripStops.ts).
   */
  stop_steps?: number[];
  direct: boolean;
  /** Quickest first; riding the whole way is always one. */
  options: TransitOption[];
  total_s: number;
  minutes: number;
  /** "About N min door to door, scheduled." */
  summary: string;
  bike_only_s: number | null;
  /** Riding the whole way, in words; null when it could not be timed. */
  comparison: string | null;
  riding_quicker: boolean;
  steps: TransitStep[];
  notes: string[];
  /** Each note's kind, in order: idle, rule, dock, times or warning (core.transit note_kind). Absent from an older plan. */
  note_kinds?: string[];
  day_type: "weekday" | "saturday" | "sunday";
  band: string | null;
  holiday: boolean;
  bike_blackout: boolean;
  scheduled: boolean;
  /** A departure on the chosen trip is WMATA's prediction (v0.10.0; absent from older answers). */
  live_times?: boolean;
  /** The schedules' sources, for the systems the chosen trip uses. */
  credits: string[];
  /** The first infrequent departure, or null (absent from older answers). */
  departure?: TransitDeparture | null;
  /**
   * WMATA's live values on this trip (v0.7.0): elevators out where the bike needs one (a warning, never an
   * avoidance), rail incidents on the lines used, the credit and when it was read. Null with none.
   */
  live?: TransitLive | null;
}

/**
 * Where the next train or bus is for a rider waiting to board (GET /api/transit/next-vehicle, v0.9.0;
 * lib/nextVehicle.ts), credited "Data: WMATA".
 */
export interface NextVehicle {
  kind: "train" | "bus";
  /** "Next Red Line train is at Dupont Circle, 2 stations away."; "Bus 52 is 0.8 mi away (1.3 km), 3 stops back." */
  text: string;
  /** The map mark's name. */
  label: string;
  point: LonLat;
  /** Stations (or stops) before the rider's; null where not known. Said again only when it changes. */
  away: number | null;
  credit: string;
  source: "live";
  as_of: string;
}

/** An incident for a headline: WMATA's text whole, the trip's lines it is about, its kinds, and the sentences always shown. */
export interface TransitAlert {
  text: string;
  lines: string[];
  kinds: string[];
  keep: string[];
}

export interface TransitLive {
  warnings: string[];
  alerts: string[];
  /** The same alerts, for a headline (core.alert_words). Absent from an older plan. */
  alert_items?: TransitAlert[];
  credit: string;
  as_of: string;
}

export interface BikesharePlan {
  bike: Bike;
  ending: Ending;
  start: BikeshareStop;
  end: BikeshareStop;
  walk_start: BikeshareWalk | null;
  walk_end: BikeshareWalk | null;
  ride_m: number;
  ride_s: number;
  walk_m: number;
  walk_s: number;
  /** Taking and returning the bike, counted in total_s; absent from an older plan, whose total leaves it out. */
  dock_s?: number;
  total_s: number;
  availability: "live" | "stale" | "unknown";
  /** False: we have no live counts of the system (Richmond's), so `availability` is always unknown. Absent from an older plan. */
  counts_published?: boolean;
  /** The system's id (lib/bikeshareDocks.ts KNOWN_OPERATORS). Absent from an older plan. */
  operator?: string;
  endings: BikeshareEnding[];
  pricing: BikeshareFee[];
  pricing_note: string | null;
  steps: { kind: "walk" | "ride"; text: string }[];
  /** The plan in plain words, US units first, for reading aloud. */
  summary: string;
  notes: string[];
  /** Each note's kind, in order: counts, long_walk, walk_instead, operator, outside or detail. Absent from an older plan. */
  note_kinds?: string[];
  /** Walking the whole way, where it is as quick or quicker. */
  walk_instead?: { distance_m: number; duration_s: number } | null;
  /**
   * Up to three pick-up and drop-off pairs, from docks chosen by the walk plus the extra riding each adds (stations
   * on the rider's way first; the owner, 2026-10-11): this plan's own, then the others, quickest first, then one with
   * the other ending where an e-bike may be left outside a dock. To
   * plan another, send its `pickup_station`, `dropoff_station` and `ending`; that answer lists only
   * the pair asked for, so keep this list. Absent from an older server.
   */
  options?: BikeshareOption[];
  /** The plain source citation (OWNER-DECISIONS 301). */
  credit: string;
  /**
   * A Rebalance Ride (`preset: "rebalance"`): from a crowded station (at least 3/4 full) near the start to the
   * nearest one that needs bikes (at most 1/4 full), where it ends: no destination, no walk after (2026-11-07). False
   * on plain Bikeshare; absent from an older server.
   */
  rebalance?: boolean;
  /**
   * A trip with stops (v0.22.0; each stop starts a new trip): the trips after the first, one per stop. This plan, its
   * line and its walks are the first trip's, to the first stop; each later one is planned again at its stop. Empty or
   * absent: no stops.
   */
  later?: BikeshareLater[];
  /** A trip with stops: every trip's total_s together, without stops. Null or absent: none. */
  trip_total_s?: number | null;
  /** A trip with stops whose later trip could not be planned now: which one, planned again at that stop. Null: none. */
  later_note?: string | null;
}

/** One trip after a stop (core.api.BikeshareLaterOut), as planned now. */
export interface BikeshareLater {
  /** The stop it starts from, counted from 1. */
  stop: number;
  start: BikeshareStop;
  end: BikeshareStop;
  ride_m: number;
  walk_m: number;
  total_s: number;
  steps: { kind: "walk" | "ride"; text: string }[];
  summary: string;
}

/** One end of a route option (core.api.BikeshareOptionEndOut). */
export interface BikeshareOptionEnd extends BikeshareStop {
  /** The walk to (or from) it; 0 for an outside-dock ending. */
  walk_m: number;
  walk_s: number;
  /** The riding it adds, straight-line metres, never below 0. */
  extra_m: number;
  /** It adds under 165 ft (50 m) of riding. */
  on_the_way: boolean;
  /** "on your way", or "adds 0.2 mi (0.3 km) of riding": the reason, in words. */
  way_text: string;
}

/** One way to make a bikeshare trip (core.api.BikeshareOptionOut). */
export interface BikeshareOption {
  /** 1 is the best, and is the plan the answer routed. */
  rank: number;
  chosen: boolean;
  pickup: BikeshareOptionEnd;
  dropoff: BikeshareOptionEnd;
  pickup_station: string | null;
  dropoff_station: string | null;
  ending: Ending;
  /** The routed ride when chosen; otherwise an estimate. */
  ride_m: number;
  /** Walking and riding; an estimate unless chosen. */
  total_s: number;
  estimated: boolean;
  /** Both walks plus the extra riding (the station lists' rule); breaks ties. */
  cost_m: number;
  /** The option in plain words, US units first: a button's name, read aloud as it is shown. */
  text: string;
}

/**
 * An Avoid-rated junction the route passes (core.api.AvoidJunctionOut;
 * FOLLOWUP-ISECT-AVOID, OWNER-DECISIONS 307-310): rated by a person, never by the model.
 */
export interface AvoidJunctionPass {
  id: number;
  name: string;
  reason: string;
  lon: number;
  lat: number;
  /** Metres along the route. */
  m: number;
  /** The accessible name (309): "Avoid-rated junction: <name>, <reason>". */
  label: string;
}

/** What the plan did about Avoid-rated junctions (core.api.AvoidSearchOut, 308, 335). */
export interface AvoidSearch {
  passed: number;
  penalty_s: number;
  decision: "kept" | "avoided";
  alternate: "found" | "no_route" | "time" | null;
  avoided: number;
}

/** A rider-marked hazard on a Mass Ride's route (core.api.MassHazardSpanOut; 325, 326), in route metres. */
export interface MassHazardSpan {
  from_m: number;
  to_m: number;
  level: "caution" | "warning";
  level_name: string;
  words: string;
  reason: string;
  road: string;
}

/** A steep stretch on a Mass Ride, Novice and Nervous, Cargo or Tandem ride, or an E-bike's descent (v0.12.5, v0.28.0; core.api.SteepGradeOut), past 5% or 8%, in the riding direction; metres along the router's elevation profile. */
export interface SteepGradeSpan {
  from_m: number;
  to_m: number;
  direction: "up" | "down";
  level: "steep" | "very_steep";
  /** The steepest grade along it, a whole percent, unsigned. */
  grade_pct: number;
  /** One plain sentence, US units first with the metric once. */
  text: string;
}

/** core.api TrailLevelSpanOut: a mountain-bike trail the route rides (2026-11-07), in metres along the route as `stress_spans`: 1 green, 2 blue, 3 black, 4 red, 0 unrated. */
export interface TrailLevelSpan {
  from_m: number;
  to_m: number;
  level: number;
}

/** core.api TrailBlazeSpanOut: a blazed trail the route rides, measured as `trail_levels`; `blaze` one of stressStyle.js BLAZE_LABEL's. */
export interface TrailBlazeSpan {
  from_m: number;
  to_m: number;
  blaze: string;
}

/** core.api RoadHazardSpanOut: a known hazard the route rides (v0.10.0; core/route_hazards.py). */

export interface RoadHazardSpan {
  from_m: number;
  to_m: number;
  kinds: ("cobbles" | "rails" | "atv" | "ferry")[];
  road: string;
  /** One plain sentence, US units first with the metric once. */
  text: string;
}

/** core.api NoviceOut: what is left busy on a Novice and Nervous route. */
export interface NoviceNote {
  /** Metres on roads rated LTS 3 or above. */
  busy_m: number;
  /**
   * The longest named run of them, or null; `from` and `to` (v0.11.0) are where it begins and ends, sent as
   * `novice_hop` so the transit trips offered can hop past it.
   */
  busiest: { name: string | null; metres: number; level: number; from?: LonLat; to?: LonLat } | null;
  /**
   * Every busy run ridden that is longer than a crossing (about a block), the worst first; `busiest` is the first
   * (core.routing busy_stretches). What the flag names. Absent on an answer kept from before v0.38.0.
   */
  stretches?: { name: string | null; metres: number; level: number; from?: LonLat; to?: LonLat }[];
  /** Of `stretches`, the metres at LTS 4 or Avoid themselves (each run counts only its own; core.routing busy_stretches). */
  busy_lts4_m?: number;
  /** A busy stretch is kept because the calmer way passed the rider's target distance's ceiling (Novice has no cap of its own); false on a calm route. */
  over_ceiling: boolean;
  /** Only a busy road connects: offer transit or bikeshare. */
  transit: boolean;
  /** Metres of LTS 4 or worse walked past on the sidewalk instead of ridden (v0.11.0; core.novice_walks). */
  walked_m?: number;
  /** The short busy stretches walked on the sidewalk beside them, in order; each is also a "walk" entry of the directions. */
  walks?: NoviceWalk[];
}

/** The heavy-traffic road a Trailmaxxing route still rides (core.api.HeldBusyOut). */
export interface HeldBusyNote {
  /** Metres of LTS 4 and Avoid road ridden (a sidewalk beside one left out). */
  lts4_m: number;
  /** The longest run of it on one road. */
  busiest: { name: string | null; metres: number; level: number; from?: LonLat; to?: LonLat };
  /** Why the calm search stopped (`calm_search.limited`), or null. */
  limited?: string | null;
  /** It stopped because the ways round were past the ceiling. */
  over_ceiling: boolean;
  /** That ceiling, metres, or null. */
  ceiling_m?: number | null;
}

/** A short busy stretch a Novice walks the bike past (v0.11.0; core.api.NoviceWalkOut). */
export interface NoviceWalk {
  from_m: number;
  to_m: number;
  road: string | null;
  ride_m: number;
  geometry: { type: "LineString"; coordinates: LonLat[] };
  distance_m: number;
  duration_s: number;
  text: string;
}

export interface RunInfo {
  pace_kmh: number;
  dark: boolean;
  trail_m: number;
  signals: number;
  target_distance_m: number | null;
  /** Whether the run is at or under its target; null with no target. */
  fits?: boolean | null;
}

/** One barrier or flight of steps on a route (core/barriers.py `reading`). */
export interface BarrierItem {
  kind: string;
  word: "stile" | "kissing_gate" | "turnstile" | "steps" | "narrow_gap" | "bollard" | "cycle_barrier" | "gate" | "other";
  lon: number;
  lat: number;
  width_m: number | null;
  /** False for a bollard or cycle barrier whose gap no one has mapped: said as unmapped, never as clear. */
  width_mapped: boolean;
  /** A cargo bike or tandem cannot pass: lifted over or squeezed through, steps, or a gap mapped under 1.0 m. */
  impassable: boolean;
  at_m: number;
}

/** The barriers on a route (core/barriers.py `reading`). `data` false: no barrier list is loaded, so nothing is said. */
export interface BarrierReading {
  data: boolean;
  built?: string | null;
  counts: Record<string, number>;
  impassable: number;
  unmapped_width: number;
  items: BarrierItem[];
}

/** Cargo's and Tandem's round off impassable barriers (core/barriers.py `settle`); null on other ride types. */
export interface BarrierRound {
  rounds: number;
  impassable: number;
  limited: "time" | "no_way_round" | "at_stop" | "no_data" | "excludes_full" | null;
  in_the_way: { kind: string; word: BarrierItem["word"]; lon: number; lat: number }[];
}

/** The steep round (core.api.SteepRoundOut, core/steep_round.py): a way round a very steep climb or descent. */
export interface SteepRound {
  very_steep_m: number;
  rounds: number;
  taken: boolean;
  limited: string | null;
  left?: { from_m: number; to_m: number; direction: "up" | "down"; grade_pct: number } | null;
}

/** An Easy MTB trails plan's reading of its route (core.api.EasyMtbOut). */
export interface EasyMtbReading {
  /** The hardest level counted easy (1). */
  max_level: number;
  rounds?: number;
  /** Metres on mountain-bike trails rated 2 or harder; 0 where they were held off, null where not read. */
  harder_m: number | null;
  limited: "time" | "untraced" | "no_way_round" | "no_offroad_graph" | "electric_assist" | null;
}

export interface RouteResponse {
  /**
   * Live work zones and DC's closures (FOLLOWUP-WORKZONES; v0.7.0 "DC closures source"): the closures to draw on
   * the map and their cards' words, and the "Check before you go" notices (lib/closureMap.ts). Null or absent where
   * none is running.
   */
  work_zones?: (NonNullable<WithClosures["work_zones"]> & { ride_at?: string | null; disclaimer?: string; sources?: string[] }) | null;
  /**
   * Novice and Nervous only (v0.7.0; core.routing novice_note): the busy riding left on the route and its longest
   * named busy stretch, and whether transit or bikeshare should be offered; null or absent elsewhere.
   */
  novice?: NoviceNote | null;
  /**
   * Trailmaxxing only (core.held_busy): the route still rides more than 100 m of heavy-traffic road (LTS 4 or Avoid),
   * flagged in one line (lib/heldBusy.ts); null or absent elsewhere.
   */
  held_busy?: HeldBusyNote | null;
  /**
   * v0.7.0, "Faster routing": true on a first route asked for with `quick` (Go): the router's own route with its
   * closures, stress and words, before the search. The full plan follows (lib/routeScheduler.ts `refine`) and is
   * swapped in before Start. Absent or false on a full plan.
   */
  provisional?: boolean;
  /**
   * Planned on the phone with no signal (lib/offlinePlan.ts), never by the API: Go shows it as "Fallback mode" and
   * asks the planner again once there is a signal; a ride on it is planned again on the server as the signal returns.
   */
  offline?: boolean;
  /**
   * Go planned the whole of it on the phone (lib/offlinePlan.ts). A way back joined to it keeps this; one found on the
   * phone to a route the server planned is `offline` without it.
   */
  phone_plan?: boolean;
  /**
   * True where the route is the router's match of an opened file's line sent as `follow` (core/follow.py): the file's
   * own ways, not a plan through its points. Absent or false otherwise, and where the line matched no way.
   */
  follows_file?: boolean;
  /** True where the route follows the file in the manual mode (`follow_exact`): against one-way traffic and on roads closed to bikes too. */
  follows_exactly?: boolean;
  /** The legs drawn in Plan's manual mode (`straight_legs`), by index; null on a route with none. */
  drawn_legs?: number[] | null;
  /** On a route that follows a file: where the file rides against one-way traffic, which the route goes round (or follows, `follows_exactly`). */
  against_traffic?: { name: string | null; distance_m: number }[] | null;
  /** A Mass Ride's rider-marked hazards it passes, in riding order (325); null or absent on other ride types. */
  mass_hazards?: MassHazardSpan[] | null;
  /** The known hazards it rides (v0.10.0: cobblestones, rails in the road, trails shared with ATVs), in riding order; empty or absent where none. */
  road_hazards?: RoadHazardSpan[] | null;
  /**
   * Its ferries; null or absent where it rides none and none was left out. `needed`: there is no way without one.
   * `seasonal`: those that run part of the year, `running` on the ride's day, null where it has none; absent from an older API.
   */
  ferries?: { count: number; distance_m: number; needed: boolean; left_out: boolean; seasonal?: { name: string | null; running: boolean | null }[] } | null;
  /** The rated mountain-bike trails it rides (2026-11-07), for the ride's stress ribbon; empty or absent where none. */
  trail_levels?: TrailLevelSpan[] | null;
  /** The blazed trails it rides, for the route line's band; empty or absent where none, or from an older API. */
  trail_blazes?: TrailBlazeSpan[] | null;
  /** Steep grades either way (v0.12.5), Mass Ride and Novice and Nervous only; null on other ride types or an older API. */
  steep_grades?: SteepGradeSpan[] | null;
  /** Planned for possible ice or snow (2026-12-06): the steep descents and bridges still on the route; null or absent where not asked. */
  /** `applied` false: asked for ice, but the route choice did not price it (a Mass Ride, a climb search, a plan out of time); absent on older answers, which read as applied. `snow_m`: the route's metres that paid the snow price at "likely" and up, by who clears the way (routemaker/ice_spots.py); null where snow is not priced. `snow_scale`: the ride type's multiple of the snow price, by tire (2 on Road Bike, Fast and Group Ride). */
  ice?: { level: "slight" | "possible" | "likely" | "expected"; applied?: boolean; snow_m?: { unpaved: number; trail: number; side: number } | null; snow_scale?: number | null; spots: { kind: "descent" | "bridge" | "report"; from_m: number; to_m: number; grade_pct: number | null; level?: number | null; days_ago?: number | null }[] | null } | null;
  /** What riders' snow and ice reports from today or yesterday on the route read by themselves (core.winter_reports); null with none. */
  winter_reports?: "possible" | "likely" | null;
  /** The Avoid-rated junctions it passes, in route order (307); empty or absent where none. */
  avoid_junctions?: AvoidJunctionPass[];
  /** "This route goes through an Avoid-rated junction: <name>, <reason>." (335); null where none. */
  avoid_notice?: string | null;
  /** On the answer: what the plan did about them; null where the route passed none. */
  avoid_search?: AvoidSearch | null;
  /** On the answer: the best route round them, however much longer (335); null otherwise. */
  avoid_alternate?: (RouteResponse & { extra_distance_m: number; extra_duration_s: number }) | null;
  /**
   * On the answer (v0.8.2): the standard way through the closures it goes round, since a closure marked may not
   * really be closed (the owner, 2026-10-17). Drawn beside the route; Ride follows it where the rider takes it.
   */
  closure_through?: (RouteResponse & { extra_distance_m: number; extra_duration_s: number; closure_ids: string[] }) | null;
  /** Bikeshare only: the walks, docks, availability, fee and notes around this ride leg; null elsewhere. */
  bikeshare?: BikesharePlan | null;
  /** The transit ride types only (core.transit): the whole trip in steps around this body, its first ride leg. */
  transit?: TransitPlan | null;
  /** Present on a loop (OWNER-DECISIONS 266). */
  loop?: LoopInfo | null;
  /** A Run's planning (core/run_plan.py): its pace, whether after dark, its trail metres and traffic lights. */
  run?: RunInfo | null;
  /** Mountain Bike only (docs/MTB-TOPO-PLAN.md, slice 6): the route's trail reading; null or absent elsewhere. */
  mtb?: MtbReading | null;
  /** "Easy MTB trails" on Default and Trailmaxxing (core/easy_mtb.py): what it could not hold; null or absent with it off. */
  easy_mtb?: EasyMtbReading | null;
  /** Side-street dodges found and what was done; null on a loop and on each candidate, absent from an older API. */
  dodges?: Dodges | null;
  /** The route's effort-equivalent distance in metres, where it was read (the top of the traffic slider). */
  effort_m?: number | null;
  /** 1 on an answer that has `candidates`. */
  rank?: number | null;
  /**
   * Up to three other routes to choose from (OWNER-DECISIONS 265), each a whole route
   * body with its `rank`; null or absent where there is one route.
   */
  candidates?: RouteResponse[] | null;
  /** On a candidate: how far past the rider's target distance it is (OWNER-DECISIONS 271). */
  over_target_m?: number | null;
  /** On a candidate of the later look's calmer route: another calm corridor, named for its way through the middle. */
  corridor?: { name: string | null } | null;
  /**
   * Set by the page, never by the API: a candidate that is one of the options (lib/neighbours.ts), the
   * traffic setting it was planned at and its tradeoff against the rider's own route in one line; `start` where Go
   * shows it as a Start button of its own (lib/neighbours.ts keptNeighbours).
   */
  neighbour?: { kind: NeighbourKind; stress: number; line: string; start?: boolean } | null;
  preset: PresetId;
  variant: "standard" | "no-trail" | "ebike" | "weekend" | "offroad" | "mtb" | "paved" | "paved-weekend";
  /** A ride type that skips dirt trails rides one here (a point on one opened it, core/trail_touch.py). A ride then opens them all to its re-plans. */
  dirt_trails?: boolean;
  /** A ride marked a dirt trail closed (bad conditions): no dirt trail is ridden, and the ride's re-plans say so after. */
  dirt_closed?: boolean;
  /** Trip points the planner moved: one inside the National Zoo goes to its bike racks; a Mass Ride's point on a street with rails in it goes to the nearest cross street (core/mass_rails.py). */
  moved_points?: { index: number; asked: LonLat; routed: LonLat; reason: "zoo_racks" | "rail_street" | "restricted_gate"; note: string }[];
  /** Points asked on the bike way or street beside where they were put (core/street_front.py): Plan's Exact spot shows on these. */
  fronted_points?: number[];
  /**
   * Notes on a stop or the end (core.api.PointNoteOut; the owner, 2026-10-29): one on a road not open to the public,
   * which the route still goes to. Shown and said as the moved points are (lib/summary.ts movedPointsNote).
   */
  point_notes?: { index: number; reason: "not_public"; note: string }[];
  /**
   * The walks at the route's ends where the ride stops short of the point asked (core.api.WalkInOut; the owner,
   * 2026-10-17: a stop at a memorial a bike is walked through). Null or absent where the ride reaches both.
   */
  walk_in?: { start: BikeshareWalk | null; end: BikeshareWalk | null } | null;
  geometry: { type: "LineString"; coordinates: LonLat[] };
  distance_m: number;
  duration_s: number;
  /**
   * Where along the line duration_s falls, as [fraction of the length, seconds], hills and junction waits in place
   * (routemaker.time_marks), for a ride's arrival times (lib/navigate.ts secondsAt). Null or absent: spread evenly.
   */
  time_marks?: number[][] | null;
  /** Every barrier and flight of steps on the line (core/barriers.py); absent from an older answer. */
  barriers?: BarrierReading | null;
  /** Cargo's and Tandem's round off impassable barriers; null on other ride types. */
  barrier_round?: BarrierRound | null;
  /** What the steep round did (core.api.SteepRoundOut); null where it did not run. `left`: the steepest very steep stretch still on the route. */
  steep_round?: SteepRound | null;
  climb_m: number;
  descent_m: number;
  stress_m: StressMetres;
  /** core.api: the metres of legs the router would not trace, so not rated for stress (in stress_m.unknown); 0 or absent where every leg was read. */
  unrated_m?: number;
  /** Metres per facility class. Absent from an API older than the sliders. */
  facility_m?: FacilityMetres;
  /**
   * The curated stress adjustments the route rides over, in route order; the
   * why only for a public one whose words the owner approved (shown in the
   * route's summary: "Only provide the warnings if the route goes over the
   * road"). Absent from an older API. The card that shows it is to come.
   */
  stress_adjustments?: {
    adjustment_id: string;
    tier: number;
    adjusted: true;
    length_m: number;
    direction: "up" | "down" | "same" | null;
    category: string | null;
    public_note: string | null;
    display: "route_only" | "map" | null;
  }[];
  /** The positions the route was planned with. Absent from an older API. */
  dials?: {
    stress: number;
    hills: number;
    when: When;
    carrying: Carrying | null;
    assist?: boolean;
    avoid_gravel?: boolean;
    /** "Fewer turns" and "All paved" (a named option chosen, then its ride's re-plans); absent from an older API. */
    fewer_turns?: boolean;
    /** "Turns", in seconds; null or absent is the ride type's own. */
    turn_cost_s?: number | null;
    /** "Sharp bends"; 0 or absent is off. */
    bend_weight?: number;
    wait_weight?: number;
    sharp_turn_weight?: number;
    paved?: boolean;
    /** "Avoid ferries" was on; absent from an older API. */
    avoid_ferries?: boolean;
    trails_off?: boolean;
    easy_mtb?: boolean;
    /** Mountain Bike's "ATV trails" was on; absent from an older API. */
    atv_trails?: boolean;
    /** The trail levels asked for (0: no MTB trails); null at the defaults. */
    mtb_level?: number | null;
    mtb_preferred?: number | null;
    target_distance_m?: number | null;
    system_weight_kg?: number | null;
    loop?: boolean;
    out_and_back?: boolean;
  };
  /**
   * Present when the hills slider was past its detent. "calm_first": at the top
   * of the traffic slider the stress order and the target still run, and seeking
   * climbs only breaks ties between equally calm routes (OWNER-DECISIONS 298(3)).
   */
  hills_seek?: {
    candidates: number;
    chosen: number;
    extra_climb_m: number;
    extra_distance_m: number;
    limited: "two_points" | "loop" | "long_ride" | "timed_out" | "calm_first" | null;
    /**
     * The categorised climbs the kept route rides uphill, in order (FOLLOWUP-HILL-SEEK, OWNER-DECISIONS
     * 205); `text` is the climb in words, US units first. Additive: older APIs leave it out.
     */
    climbs?: HillClimb[];
    /**
     * The hill seek: routes through the climbs near the line, compared with the router's own; null where
     * it did not run. "no_climbs": the server has no Climbs layer file, so only the router's own routes
     * were compared.
     */
    climb_seek?: { near: number; asked: number; found: number; limited: "no_climbs" | "time" | null } | null;
  } | null;
  /**
   * Present when the hills slider was past its middle on a ride type where that means "fine with
   * hills" (every one but Mountain Goat; FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242): the router's
   * routes compared with their climbing charge discounted by `weight`. Additive: older APIs leave it out.
   */
  hills_tolerate?: {
    candidates: number;
    chosen: number;
    weight: number;
    discount_s: number;
    extra_climb_m: number;
    extra_distance_m: number;
    limited: "two_points" | "loop" | "long_ride" | "timed_out" | "calm_first" | null;
  } | null;
  /** Present when the hills slider was below its middle: sustained climbs and
   * brake-riding descents weighed among the router's alternatives. */
  hills_avoid?: {
    candidates: number;
    chosen: number;
    weight: number;
    brake_grade: number | null;
    grade_cost_s: number;
    direct_grade_cost_s: number;
    extra_distance_m: number;
    limited: "two_points" | "loop" | "long_ride" | "timed_out" | null;
    /** The hills slider's middle route, kept because the hill-avoiding one was busier. */
    kept_middle?: boolean;
  } | null;
  attribution: string[];
  /**
   * Index in geometry.coordinates of each leg's last vertex (one per leg).
   * Additive to the contract, so an older API may leave it out; lineEdit.ts
   * checks it against the line before trusting it.
   */
  leg_ends?: number[];
  /**
   * Which side of the street the destination is on, from the router's destination maneuver (v0.7.0,
   * "Go riding fixes" item 5): Ride mode's last cue says "Destination on your right". Null where the
   * router does not say; absent from an older API.
   */
  arrival_side?: "left" | "right" | null;
  /**
   * Which side of the street each leg ends on, one per leg as `leg_ends` (round-2 audit D17): a stop's cue says
   * "Destination on your left". An entry is null where the router does not say; absent from an older API.
   */
  leg_arrival_sides?: ("left" | "right" | null)[] | null;
  /**
   * The route's sections by traffic stress, in route order, meeting end to
   * end from 0; one unknown section for a plan whose joins ran past the
   * budget. Absent from an older API, when the route is drawn in one colour.
   */
  stress_spans?: StressSpan[];
  /** The elevation along the route, for the route chart (OWNER-DECISIONS 322, 323); null or absent where there is none. */
  profile?: RouteProfile | null;
  /**
   * The route's stressful junctions, in route order; null where they could not
   * be read in time, absent from an older API.
   */
  intersections?: JunctionWarning[] | null;
  /** A Mass Ride's groups of signalized crossings; empty or null elsewhere, absent from an older API. */
  intersection_groups?: JunctionGroupSummary[] | null;
  /** The seconds the route waits at signals and stop signs (`routemaker.junction_delay`), inside `duration_s`; absent from an older API. */
  junction_delay_s?: number | null;
  /** A ride's re-route on a busy road that turns round at the signal ahead: the metres along the line to it (lib/replanning.ts uturnStep). */
  turns_at_m?: number | null;
  /** The route in words, stretch by stretch; null where it could not be built, absent from an older API. */
  description?: DescriptionEntry[] | null;
  /** The same route with stretches under a quarter of a mile merged (OWNER-DECISIONS 226); null where unbuilt. */
  description_overview?: DescriptionEntry[] | null;
  /** The calm detour search (null on a ride type that has none). Absent from an older API. */
  calm_search?: CalmSearch | null;
  /** Null within the allowance of the direct route; absent from an older API, which has the straight-line notice. */
  detour?: Detour | null;
}

export type ErrorKind =
  | "bad-input"
  | "too-long"
  | "very-long"
  | "confirm-long"
  | "no-route"
  | "rate-limited"
  | "router-down"
  | "timed-out"
  | "bikeshare-unavailable"
  | "mass-outside-dc"
  | "server"
  | "network";

export interface RouteError {
  kind: ErrorKind;
  status: number;
  title: string;
  message: string;
  retryAfterS?: number;
  /** On "confirm-long": the straight-line span the API measured, in km. */
  spanKm?: number;
  /**
   * Shown at once, never resent by the scheduler after its Retry-After: a
   * long ride that used its whole time budget (the API's code
   * "long_ride_timed_out") would most likely use it again, holding the one
   * long slot each time. "Try again" still waits the Retry-After out.
   */
  noAutoResend?: true;
  /** A long trip waiting its turn while short plans go first (the API's "long_queued"): resent for longer. */
  queued?: true;
  /**
   * On "no-route": the API's plain refusal (no route joins these points), with any explanation it added after it
   * ("" with none); Go says it with the destination's name (routeErrorShown).
   */
  joins?: { detail: string };
}

/** The API's code on a long trip's 503 while it waits its turn under load. */
export const LONG_QUEUED = "long_queued";
/** The API's code on a long ride's 503 when its time budget ran out. */
export const LONG_RIDE_TIMED_OUT = "long_ride_timed_out";
/** The API's code on a trip over its limit that the server plans in the background (core/long_trips.py): only where it does. */
export const VERY_LONG = "very_long";
/** The longest trip planned at once (core.api.MAX_SPAN_M), named where a longer one is refused. */
export const LONGEST_M = 200_000;
/** The API's codes on a bikeshare plan's 503 (the operator's station list unavailable) and 422 (no dock to use). */
export const BIKESHARE_UNAVAILABLE = "bikeshare_unavailable";
export const NO_BIKESHARE = "no_bikeshare";
export const NO_TRANSIT = "no_transit";
export const TRANSIT_UNAVAILABLE = "transit_unavailable";

export type RouteResult = { ok: true; route: RouteResponse } | { ok: false; error: RouteError };

/** The API's sentence for a plan no route joins (core/api.py _router_refusal), before any explanation it adds. */
const NO_ROUTE_SAID = "No route joins these points on this preset.";

/** The error kinds a Try again can help: the planner busy or out of reach, or a refusal the rider may change. */
const RETRIED: readonly ErrorKind[] = ["bad-input", "router-down", "timed-out", "bikeshare-unavailable", "server", "network", "rate-limited"];

/** A route error as the Route section shows it: its title (none where the message says it all), message and Try again. */
export interface ErrorShown {
  title: string | null;
  message: string;
  retry: boolean;
}

/**
 * What the Route section shows for an error (P11). In Go, a plan no route joins names the destination and says the
 * one step Go offers, another ride type (its chips stay under the message); the message says it all, so no title.
 * `goPlace`: Go's destination's name, or null (Plan, or a loop back to the start). `offline`: the page is offline, and
 * the planner out of reach is said as that, where kept routes open, the one offline message (lib/appWorker.ts offlineLine).
 */
export function routeErrorShown(error: RouteError, goPlace: string | null, offline = false): ErrorShown {
  const retry = RETRIED.includes(error.kind);
  if (error.kind === "network" && offline) return { title: null, message: OFFLINE_SAID, retry };
  if (error.kind === "very-long") return { title: null, message: error.message, retry };
  if (error.joins && goPlace !== null) {
    const message = [t("No route to {place} with this ride type. Try another ride type.", { place: goPlace }), error.joins.detail].filter(Boolean).join(" ");
    return { title: null, message, retry };
  }
  return { title: error.title, message: error.message, retry };
}

/** Go's More direct and Calmer (core.presets stress_notches), and the named options at the rider's own setting. */
export type NeighbourKind = "direct" | "calmer" | "fewer_turns" | "paved" | "less_waiting";
const NEIGHBOUR_KINDS: readonly NeighbourKind[] = ["direct", "calmer", "fewer_turns", "paved", "less_waiting"];
export interface NeighbourOption {
  kind: NeighbourKind;
  stress: number;
  route: RouteResponse;
}
/** POST /api/route/neighbours: the options, or a refusal (its Retry-After still holds for the next request). */
export type NeighboursResult = { ok: true; options: NeighbourOption[] } | { ok: false; error: RouteError };

/** Retry-After as seconds from now: either delta-seconds or an HTTP date. */
export function parseRetryAfter(header: string | null | undefined, now: number = Date.now()): number | undefined {
  if (header == null) return undefined;
  const text = header.trim();
  if (/^\d+$/.test(text)) return Number(text);
  if (!/[a-z]/i.test(text)) return undefined;
  const when = Date.parse(text);
  if (Number.isNaN(when)) return undefined;
  return Math.max(0, Math.round((when - now) / 1000));
}

/** The API's own `{"error": "..."}` sentence, when the body really is one. */
function serverSentence(body: unknown): string | undefined {
  if (body && typeof body === "object" && "error" in body) {
    const text = (body as { error: unknown }).error;
    if (typeof text === "string" && text.trim()) return text.trim();
  }
  return undefined;
}

/**
 * A validator's sentence without the field path and "Value error," Ninja puts
 * before it. The API strips them itself now; this is for an API that does not.
 */
function withoutValidatorPrefix(said: string): string {
  return said
    .replace(/^[\w.]+:\s*/, "")
    .replace(/^Value error,\s*/i, "")
    .trim();
}

/**
 * The validator's reason in words a rider can use. Ninja's messages carry a
 * field path and "Value error," ("points: Value error, point 1 is outside the
 * area this map covers"), which is for a developer.
 */
export function friendlyInput(said: string | undefined): string {
  return inputRefusal(said)[0];
}

/** friendlyInput's sentence, and whether it names a step of its own (a refusal that does not gets one added). */
function inputRefusal(said: string | undefined): [string, boolean] {
  if (!said) return [t("The planner could not use these points."), false];
  if (/outside the area/i.test(said)) {
    return [t("One of the points is outside the area this map covers. Move it back inside."), true];
  }
  if (/at least 2|too short|min_length/i.test(said)) return [t("Set a start and an end first."), true];
  if (/at most|too long|max_length/i.test(said)) return [t("That is more points than one route can take."), true];
  // The validator's own reason, as the API words it (in Spanish where the catalog has it).
  const reason = serverSaid(withoutValidatorPrefix(said.split(";")[0]));
  return [reason ? t("The planner could not use these points: {reason}.", { reason }) : t("The planner could not use these points."), false];
}

/**
 * The longest Retry-After the planner honours. The API never asks for more
 * than a minute (src/core/ratelimit.py caps it at the limit's window); a
 * larger figure is a proxy's or a bug's, and taken as it stands it would hold
 * every plan for a day, or overflow the browser's timer and send at once.
 */
export const RETRY_AFTER_CAP_S = 60;

/** The API's sentence as a sentence: a capital first, a stop last. */
function asSentence(said: string): string {
  const text = said.charAt(0).toUpperCase() + said.slice(1);
  return /[.!?]$/.test(text) ? text : `${text}.`;
}

function wait(retryAfterS: number | undefined, fallback: string): string {
  if (retryAfterS === undefined) return fallback;
  return retryAfterS <= 1 ? t("Try again in a moment.") : t("Try again in {seconds} seconds.", { seconds: retryAfterS });
}

/** What the route panel says while a plan waits out a Retry-After: a long trip waiting its turn says so. */
export function waitingSaid(seconds: number, queued: boolean): string {
  if (queued) return t("Busy; long trips wait their turn.");
  return t("The planner is busy; trying again in {time}.", { time: formatSeconds(seconds) });
}

/** core.routing.mass_ride_outside_dc's refusal: a Mass Ride's start, stop or end outside DC. */
export const MASS_OUTSIDE_DC_CODE = "mass_ride_outside_dc";
export const MASS_OUTSIDE_DC_SAID = "Mass Ride is calibrated to road data only available inside DC, so its start, stops and end must be in the District. To ride outside DC, switch to Group Ride with trails off.";
/** Its one action (RouteErrorBox). */
export const GROUP_RIDE_NO_TRAILS = "Switch to Group Ride, trails off";

export function describeError(status: number, body: unknown, retryAfter: string | null): RouteError {
  const said = serverSentence(body);
  const parsed = parseRetryAfter(retryAfter);
  const retryAfterS = parsed === undefined ? undefined : Math.min(parsed, RETRY_AFTER_CAP_S);
  const base = { status, ...(retryAfterS === undefined ? {} : { retryAfterS }) };
  if (status === 400 && (body as { code?: unknown } | null)?.code === VERY_LONG) {
    // Go's whole line, with Open Plan (RouteErrorBox); Plan shows the trip's card in its place (app/LongTripCard.tsx).
    return { ...base, kind: "very-long", title: t("Too long to plan"), message: t("Over {distance} is planned in Plan, from a start you pick.", { distance: formatRoughOneUnit(LONGEST_M) }) };
  }
  if (status === 400 && said && /too long/i.test(said)) {
    return {
      ...base,
      kind: "too-long",
      title: t("Too long to plan"),
      // The API's own words: the ceiling is its to set, and it says what it is.
      message: asSentence(serverSaid(withoutValidatorPrefix(said))),
    };
  }
  const refusal = body && typeof body === "object" ? (body as { code?: unknown }).code : undefined;
  if (status === 400 && refusal === MASS_OUTSIDE_DC_CODE) {
    // The owner, 2026-10-29: "Don't leave DC on a mass ride", then: "Offer to switch to a no trail group ride if they
    // want to go outside DC. Mostly focus on the fact that it's calibrated to data that's only available inside DC."
    return { ...base, kind: "mass-outside-dc", title: t("Mass Ride stays in DC"), message: t(MASS_OUTSIDE_DC_SAID) };
  }
  if (status === 400) {
    const [message, ownStep] = inputRefusal(said);
    // A refusal that names no step of its own says the next one (P11), beside its Try again.
    const next = ownStep ? "" : ` ${t("Try another start or destination.")}`;
    return { ...base, kind: "bad-input", title: t("Can't plan that"), message: `${message}${next}` };
  }
  const code = body && typeof body === "object" ? (body as { code?: unknown }).code : undefined;
  if (status === 409 && code === "confirm_long") {
    const span = (body as { span_km?: unknown }).span_km;
    const spanKm = typeof span === "number" && Number.isFinite(span) && span > 0 ? Math.round(span) : undefined;
    return {
      ...base,
      kind: "confirm-long",
      title: t("A long ride"),
      message:
        spanKm === undefined
          ? t("This is a long ride. Planning it may take a little longer.")
          : t("This is a long ride: about {distance} in straight lines. Planning it may take a little longer.", { distance: formatRoughDistance(spanKm * 1000) }),
      ...(spanKm === undefined ? {} : { spanKm }),
    };
  }
  if (status === 422 && code === NO_BIKESHARE) {
    return {
      ...base,
      kind: "no-route",
      title: t("No bikeshare plan"),
      message: said ? asSentence(serverSaid(said)) : t("No dock can be used for this plan. Try the other bike type."),
    };
  }
  if (status === 422 && code === NO_TRANSIT) {
    return {
      ...base,
      kind: "no-route",
      title: t("No transit plan"),
      message: said ? asSentence(serverSaid(said)) : t("No Metro or bus combination can be planned here. Try riding the whole way."),
    };
  }
  if (status === 404 || status === 422) {
    // The API's plain refusal (core/api.py _router_refusal), or none: said in a rider's words, and in Go with the
    // destination's name (routeErrorShown). An explanation the API adds after it (a Mass Ride's roadways) is kept.
    const plain = !said || said.startsWith(NO_ROUTE_SAID);
    const detail = plain && said ? serverSaid(said.slice(NO_ROUTE_SAID.length).trim()) : "";
    return {
      ...base,
      kind: "no-route",
      title: t("No route found"),
      message: plain ? [t("No route joins these points. Try moving a point or another ride type."), detail].filter(Boolean).join(" ") : serverSaid(said ?? ""),
      ...(plain ? { joins: { detail } } : {}),
    };
  }
  if (status === 429) {
    return {
      ...base,
      kind: "rate-limited",
      title: t("Slow down"),
      message: `${t("Too many route requests from this connection.")} ${wait(retryAfterS, t("Try again in a minute."))}`,
    };
  }
  if (status === 502) {
    return {
      ...base,
      kind: "router-down",
      title: t("Router unavailable"),
      message: t("The routing engine is not answering right now. Try again shortly."),
    };
  }
  if (status === 503 && code === BIKESHARE_UNAVAILABLE) {
    return {
      ...base,
      kind: "bikeshare-unavailable",
      title: t("Bikeshare data unavailable"),
      message: `${t("Station data is not available right now, so no dock can be chosen.")} ${wait(retryAfterS, t("Try again shortly."))}`,
    };
  }
  if (status === 503 && code === TRANSIT_UNAVAILABLE) {
    return {
      ...base,
      kind: "timed-out",
      title: t("Transit times unavailable"),
      message: said ? asSentence(serverSaid(said)) : `${t("Transit times are not available right now.")} ${wait(retryAfterS, t("Try again shortly."))}`,
      noAutoResend: true,
    };
  }
  if (status === 503 && code === LONG_RIDE_TIMED_OUT) {
    return {
      ...base,
      kind: "timed-out",
      title: t("Long ride not planned"),
      message: said ? serverSaid(said) : `${t("Planning this long ride ran out of time.")} ${wait(retryAfterS, t("Try again shortly."))}`,
      noAutoResend: true,
    };
  }
  if (status === 503 && code === LONG_QUEUED) {
    return { ...base, kind: "timed-out", title: t("Planner busy"), message: wait(retryAfterS, t("Try again in a moment.")), queued: true };
  }
  if (status === 503 || status === 504) {
    // The title says busy, the message only what to do (P11: "Planner busy. Try again in a moment.").
    return {
      ...base,
      kind: "timed-out",
      title: t("Planner busy"),
      message: wait(retryAfterS, t("Try again in a moment.")),
    };
  }
  return {
    ...base,
    kind: "server",
    title: t("Something went wrong"),
    message: t("The planner hit an unexpected problem. Try again, or try a different route."),
  };
}

function looksLikeRoute(value: unknown): value is RouteResponse {
  if (!value || typeof value !== "object") return false;
  const r = value as Partial<RouteResponse>;
  return (
    typeof r.distance_m === "number" &&
    typeof r.duration_s === "number" &&
    r.geometry?.type === "LineString" &&
    Array.isArray(r.geometry.coordinates) &&
    typeof r.stress_m === "object" &&
    r.stress_m !== null &&
    Array.isArray(r.attribution)
  );
}

type FetchLike = (url: string, init: RequestInit) => Promise<Response>;

/**
 * How long a route request may take before the page gives it up (the 2026-12-02 review, PL-03 and Ride R6): one limit
 * for every route request, above the longest the server lets one run (gunicorn's 100 s worker timeout; the plan's own
 * budget is 40 s, or 50 s for a long ride or a long calm plan, which a signed-in rider gets without confirm_long, or 90 s
 * for a long ride at Trailmaxxing's top, planned leg by leg), so only a request that will never answer is cut. Without one, a phone that changed networks mid-plan kept the spinner,
 * the scheduler's one slot and a ride's busy buttons until a reload.
 */
export const ROUTE_TIME_LIMIT_MS = 105_000;
/** The same for the quick asks made during a ride (the nearest places, the docks), as the stress tiles' 20 s. */
export const ASK_TIME_LIMIT_MS = 20_000;

/** 32 random hex digits: a plan's id, unguessable, so no other page names it (the API scopes it per client too). */
export function newPlanId(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * One request with a time limit: `work` is given a signal that is aborted when the limit passes or `stop` is aborted,
 * and the answer is then `gaveUp()`'s, at once, whatever the request does after. The one rule for every request a
 * rider waits on, so a busy flag or a scheduler's slot is always let go.
 */
export function withTimeLimit<T>(
  ms: number,
  work: (signal: AbortSignal) => Promise<T>,
  gaveUp: () => T,
  stop?: AbortSignal,
): Promise<T> {
  const controller = new AbortController();
  return new Promise<T>((resolve, reject) => {
    let settled = false;
    const giveUp = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      stop?.removeEventListener("abort", giveUp);
      controller.abort();
      resolve(gaveUp());
    };
    const timer = setTimeout(giveUp, ms);
    if (stop?.aborted) giveUp();
    else stop?.addEventListener("abort", giveUp);
    work(controller.signal).then(
      (value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        stop?.removeEventListener("abort", giveUp);
        resolve(value);
      },
      (error: unknown) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        stop?.removeEventListener("abort", giveUp);
        reject(error);
      },
    );
  });
}

/** What the rider is told when a route request did not get through, or was given up on. */
export function unreached(): RouteError {
  return {
    kind: "network",
    status: 0,
    title: t("Can't reach the planner"),
    message: t("The request did not get through. Check your connection and try again."),
  };
}

/** What a route request is made from, besides its points and ride type (`requestRoute`, `routeRequestBody`). */
export interface RouteRequestOptions {
  confirmLong?: boolean;
  dials?: Dials;
  vias?: readonly number[];
  /** v0.7.0, "Faster routing": the first good route at once, marked `provisional` (Go only). */
  quick?: boolean;
  /** The route alone, with no routes to choose from looked for (Ride mode's re-plans, review speed-5). */
  routeOnly?: boolean;
  /** An opened file's line to follow exactly (core/follow.py), at most FOLLOW_MAX_POINTS points. Never on a two-point ride type. */
  follow?: readonly LonLat[];
  /** The manual mode of `follow` (core/follow.py EXACT): the line followed as ridden, rules or not. */
  followExact?: boolean;
  /** Plan's manual mode (v0.9.1): the legs drawn as straight lines, by index (lib/pointKinds.ts drawnLegs). */
  straight?: readonly number[];
  /** v0.8.2, Ride's Road closed: the stretches the rider found closed on this ride, left out of the plan. */
  blocked?: readonly (readonly LonLat[])[];
  /** A ride's re-route: the rider's heading at the first point (degrees), so a U-turn is taken only where it saves half a mile. */
  heading?: number | null;
  /** A ride's re-plan, whose first point is the rider: a dirt trail there opens them all (the API's `ride_replan`). */
  rideReplan?: boolean;
  /** With `rideReplan`: the rider has been on a dirt trail this ride, so the re-plan may ride any (`dirt_ridden`). */
  dirtRidden?: boolean;
  /** With `heading`: the rider rode on past two U-turns, so the route that sets off ahead is taken (lib/navigate.ts keepsAhead). */
  aheadOnly?: boolean;
  /** With `rideReplan`: the rider marked a dirt trail closed this ride, so the re-plan rides none (`dirt_closed`). */
  dirtClosed?: boolean;
  /** With `rideReplan`, an automatic re-route: the stretch of the planned line the rider just left (lib/rejoin.ts leftStretch; `left_line`). */
  left?: readonly LonLat[] | null;
  /** With `rideReplan`: the rider pressed End MTB this ride (lib/mtbDone.ts), so the re-plan keeps off mountain-bike trails (`mtb_done`). */
  mtbDone?: boolean;
  /** Own bike + transit: no trip that parks the bike (`keep_bike`), on the next leg of a trip with stops. */
  keepBike?: boolean;
  /** The next leg of a trip with stops: how many of the plan's stops are reached, so the next is named by its number there (`stops_done`). */
  stopsDone?: number;
  /** Settings' Avoid stairs (lib/avoidStairs.ts); unset, as this device keeps it. Sent on Bikeshare and transit only. */
  avoidStairs?: boolean;
  /** Run's pace in mph (lib/runPace.ts); absent, the one kept on this device. */
  runPaceMph?: number;
  /** Every point picked this visit, none the rider's location (lib/calmerLater.ts typedPlaces): the later look may keep five minutes. */
  typedPlaces?: boolean;
}

/** Most points of a line to follow (core/follow.py MAX_POINTS). */
export const FOLLOW_MAX_POINTS = 5000;

/** POST /api/route's body as JSON text: the same text for the same plan, so it also keys Go's early start. */
export function routeRequestBody(points: readonly LonLat[], preset: PresetId, options: RouteRequestOptions = {}): string {
  // A Rebalance Ride plans from its start alone (core/bikeshare.py): an end kept from another ride type is not sent.
  const sent = preset === "rebalance" ? points.slice(0, 1) : points;
  // The points asked for exactly where they are, by their places in what is sent.
  const exact = exactIndices(sent, VIA_MARKS.isExact);
  // confirm_long only when the rider said yes to a long plan (LONG-RIDE
  // contract); the API asks anonymous riders first with a 409.
  return JSON.stringify({
    points: sent,
    preset,
    // A Mass Ride keeps Make it a loop for the next ride type but has no
    // loop (OWNER-DECISIONS 374), so the flag is not sent; the API's
    // routing.loop_wanted ignores it there too. Bikeshare has no loop either, and
    // its API refuses one, so a loop kept from another ride type is not sent.
    ...(options.dials
      ? dialFields(preset === "mass-ride" || twoPointsOnly(preset) ? { ...options.dials, loop: false } : options.dials)
      : {}),
    ...(options.confirmLong ? { confirm_long: true } : {}),
    // "Route through anyway" and Go's closures in force (lib/dials.ts closureFields).
    ...(options.dials ? closureFields(options.dials) : {}),
    // Planned for possible ice or snow (lib/winterRoute.ts), on every ride type.
    ...(options.dials?.ice ? { ice: options.dials.ice } : {}),
    // Cargo and Tandem's "Go around" on a barrier's mark (lib/barriers.ts): this plan's only, never in a link.
    ...(options.dials?.barrierAvoid?.length ? { barrier_avoid: options.dials.barrierAvoid.map((p) => [p[0], p[1]]) } : {}),
    // The via points (v0.7.0, "Via points vs stops"): passed without a stop. Never on a two-point ride type.
    ...(options.vias?.length && !twoPointsOnly(preset) ? { via_points: [...options.vias] } : {}),
    // The first good route at once (v0.7.0, "Faster routing"); the API answers the full plan where it cannot.
    ...(options.quick ? { quick: true } : {}),
    // A ride's re-plan takes the first route only, so the API does not look for others to choose from.
    ...(options.routeOnly ? { candidates: false } : {}),
    ...(options.keepBike ? { keep_bike: true } : {}),
    ...(options.stopsDone ? { stops_done: options.stopsDone } : {}),
    // An opened file's line, followed rather than planned through its points.
    ...(options.follow && options.follow.length >= 2 && !twoPointsOnly(preset)
      ? { follow: encodePolyline6(options.follow), ...(options.followExact ? { follow_exact: true } : {}) }
      : {}),
    // The legs drawn in Plan's manual mode, straight between their points. Never on a two-point ride type.
    ...(options.straight?.length && !twoPointsOnly(preset) ? { straight_legs: [...options.straight] } : {}),
    // The points asked for exactly where they are: not moved onto the nearest bike way or street (core/street_front.py).
    ...(exact.length ? { exact_points: exact } : {}),
    // The roads the rider marked closed on this ride (Ride's Road closed): sent with its re-plans only.
    ...(options.blocked?.length ? { blocked_lines: options.blocked.map((line) => line.map((p) => [p[0], p[1]])) } : {}),
    // The way the rider is going, for a ride's re-route: the API weighs a U-turn against the way ahead.
    ...(options.heading != null && Number.isFinite(options.heading) ? { heading: ((options.heading % 360) + 360) % 360, ...(options.aheadOnly ? { ahead_only: true } : {}) } : {}),
    // A ride's re-plan starts at the rider: a dirt trail there, or one ridden earlier, opens them all.
    ...(options.rideReplan
      ? { ride_replan: true, ...(options.dirtRidden ? { dirt_ridden: true } : {}), ...(options.dirtClosed ? { dirt_closed: true } : {}), ...(options.mtbDone ? { mtb_done: true } : {}), ...(options.left && options.left.length > 1 ? { left_line: options.left.map((p) => [p[0], p[1]]) } : {}) }
      : {}),
    // Avoid stairs (Settings): the trip's walks keep off flights of steps. Only the ride types that walk on their own
    // send it; a walk beside the rider's own bike always keeps off them.
    ...((twoPointsOnly(preset) || runs(preset)) && (options.avoidStairs ?? readAvoidStairs()) ? { avoid_stairs: true } : {}),
    // Run's pace (lib/runPace.ts), kept on this device and sent with Run alone.
    ...(runs(preset) ? { run_pace_kmh: paceKmh(options.runPaceMph ?? readRunPace()) } : {}),
    // The language of the answer's sentences (lib/i18n.ts); English, the API's own, is not sent.
    ...(language() !== "en" ? { lang: language() } : {}),
  });
}

/** Headers, not the body: a plan's id never keys Go's early start nor the API's answer cache. */
export interface PlanIds {
  /** The plan's id (X-Plan-Id), so `cancelRoute` can stop it (routing audit S7). */
  planId?: string;
  /** The id of the plan this one replaces, cancelled already (X-Plan-Replaces): the API lets it wait for its slot. */
  replaces?: string;
  /** A long trip resent while it waits its turn: the seconds it has waited (X-Queued-S), so the API plans it in time. */
  queuedS?: number;
  /** Go's plan (X-Go-Plan), ridden right away: never told to wait its turn behind shorter trips. */
  go?: boolean;
}

export function requestRoute(
  points: readonly LonLat[],
  preset: PresetId,
  // An abort in the browser does not free the API's in-flight slot (routeScheduler.ts): every request is named
  // (X-Plan-Id, its own `planId` or a new one), so one given up on (`timeLimitMs`) is cancelled
  // by that id (POST /api/route/cancel) as well as cut, and answers as one that did not get through.
  options: RouteRequestOptions & PlanIds & { fetchImpl?: FetchLike; timeLimitMs?: number } = {},
): Promise<RouteResult> {
  const planId = options.planId ?? newPlanId();
  const limit = options.timeLimitMs ?? ROUTE_TIME_LIMIT_MS;
  return withTimeLimit(
    limit,
    (signal) => sendRoute(points, preset, { ...options, planId }, signal),
    () => {
      cancelRoute(planId, { fetchImpl: options.fetchImpl });
      return { ok: false, error: unreached() };
    },
  );
}

/** Whether the planner was busy, failed or was not reached: it did not look, so this is never "there is none". */
export const unanswered = (error: Pick<RouteError, "status">): boolean => error.status === 0 || error.status === 429 || error.status >= 500;

/** Whether an answer with no JSON of ours is another's page: a Wi-Fi sign-in, a firewall. */
export const notOurs = (status: number, body: unknown): boolean => body === null && status < 500 && status !== 401 && status !== 429;

/** A request in the background: a busy planner is asked once more, after its own Retry-After (up to `mostS`), while `live`. */
export async function askTwice(ask: () => Promise<RouteResult>, live: () => boolean = () => true, mostS = Infinity): Promise<RouteResult> {
  const first = await ask();
  if (first.ok || !unanswered(first.error) || first.error.retryAfterS === undefined || first.error.retryAfterS > mostS || first.error.noAutoResend) return first;
  const waitMs = Math.max(1, first.error.retryAfterS) * 1000;
  await new Promise((resolve) => setTimeout(resolve, waitMs));
  return live() ? ask() : first;
}

async function sendRoute(
  points: readonly LonLat[],
  preset: PresetId,
  options: RouteRequestOptions & PlanIds & { fetchImpl?: FetchLike },
  signal: AbortSignal,
): Promise<RouteResult> {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  const askedAt = Date.now();
  let response: Response;
  try {
    response = await fetchImpl("/api/route", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...(options.planId ? { "X-Plan-Id": options.planId } : {}),
        ...(options.replaces ? { "X-Plan-Replaces": options.replaces } : {}),
        ...(options.queuedS ? { "X-Queued-S": String(Math.round(options.queuedS)) } : {}),
        ...(options.go ? { "X-Go-Plan": "1" } : {}),
        // A full plan whose calm search runs out of time goes on looking, at low priority (core/calmer_later.py): kept up
        // to five minutes where no point is the rider's location ("typed"), else two.
        ...(!options.quick && !options.routeOnly && !options.rideReplan ? { "X-Calmer-Later": options.typedPlaces ? "typed" : "1" } : {}),
      },
      body: routeRequestBody(points, preset, options),
      signal,
    });
  } catch {
    return { ok: false, error: unreached() };
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (response.ok && looksLikeRoute(body)) {
    // The server's sentences in the rider's units order (metric mode, lib/units.ts).
    const route = unitsFirstDeep(body);
    // A departure's countdown runs from this moment by the phone's clock, not the server's (review TB-6); a trip planned
    // to leave later (Plan's Leave at) has it run from then.
    if (route.transit?.departure && !options.dials?.startAt) noteArrived(route.transit.departure, Date.now(), askedAt);
    const later = route.calm_search?.later;
    if (later && options.planId) laterPlans.set(later, options.planId);
    return { ok: true, route };
  }
  // Not the planner's answer: cut off part way, or another's page (a Wi-Fi sign-in, a firewall). Not a 401, 429 or 5xx,
  // which our own web server words for it.
  if (notOurs(response.status, body)) return { ok: false, error: unreached() };
  if (response.status === 511) return { ok: false, error: unreached() };
  const status = response.ok ? 500 : response.status;
  const error = describeError(status, body, response.headers.get("Retry-After"));
  // A confirmed long plan can be refused because a long ride is already
  // being planned (one per client, one per deployment: LONG-RIDE contract).
  // The API's sentence says so; "too many requests" would not.
  const said = serverSentence(body);
  // A long ride that ran out of time already has its own title and words.
  if (options.confirmLong && (status === 429 || status === 503) && said && !error.noAutoResend) {
    return { ok: false, error: { ...error, title: t("Planner busy"), message: serverSaid(said) } };
  }
  return { ok: false, error };
}

/** The plan each later look follows up, by its token: its cancel (`cancelRoute`) stops the look too. */
const laterPlans = new Map<string, string>();

/** Stop the later look `token`, through the cancel of the plan it follows up (core/calmer_later.py). */
export function stopCalmerLater(token: string): void {
  const plan = laterPlans.get(token);
  laterPlans.delete(token);
  if (plan) cancelRoute(plan);
}

/** The steps of a plan, in order (core/plan_progress.py). */
export type PlanStep = "route" | "compare" | "calm" | "crossings" | "answer";

/** The step the plan `planId` is on (GET /api/route/progress/{plan_id}); null where the server does not say. */
export async function requestPlanStep(planId: string, options: { fetchImpl?: FetchLike } = {}): Promise<PlanStep | null> {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  try {
    const response = await fetchImpl(`/api/route/progress/${encodeURIComponent(planId)}`, { headers: { Accept: "application/json" } });
    const body = response.ok ? ((await response.json()) as { step?: PlanStep | null }) : null;
    return body?.step ?? null;
  } catch {
    return null;
  }
}

/** What the server's later look for a calmer route has found (GET /api/route/calmer/{token}). */
export type CalmerLater = { state: "looking" | "none" } | { state: "found"; route: RouteResponse };

/**
 * Ask once what the later look `token` has found; "none" on any failure (the route shown stays). A look that has
 * ended (found, none) has nothing left to stop: its plan is forgotten.
 */
export async function requestCalmerLater(token: string, options: { fetchImpl?: FetchLike } = {}): Promise<CalmerLater> {
  const said = await askCalmerLater(token, options);
  if (said.state !== "looking") laterPlans.delete(token);
  return said;
}

async function askCalmerLater(token: string, options: { fetchImpl?: FetchLike }): Promise<CalmerLater> {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  try {
    const response = await fetchImpl(`/api/route/calmer/${encodeURIComponent(token)}`, { headers: { Accept: "application/json" } });
    const body = (await response.json().catch(() => null)) as { state?: unknown; route?: unknown } | null;
    if (!response.ok || !body) return { state: "none" };
    if (body.state === "found" && looksLikeRoute(body.route)) return { state: "found", route: unitsFirstDeep(body.route) };
    return { state: body.state === "looking" ? "looking" : "none" };
  } catch {
    return { state: "none" };
  }
}

/**
 * Stop a full plan of this page's that a newer plan replaces (POST /api/route/cancel; routing audit S7, option B,
 * approved by the owner 2026-10-27). Fire and forget: nothing waits for it, and a cancel that fails only leaves the
 * old plan to run out, as before. `keepalive`, so it still goes when the page is closing.
 */
export function cancelRoute(planId: string, options: { fetchImpl?: FetchLike } = {}): void {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  try {
    fetchImpl("/api/route/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ plan_id: planId }),
      keepalive: true,
    }).catch(() => {});
  } catch {
    // Nothing to do: the old plan runs out.
  }
}

/** The request body with the options asked for (`options`, in order of want), or as it is: the API's default, direct and calmer. */
function withOptions(body: string, kinds: readonly NeighbourKind[] | undefined): string {
  if (!kinds) return body;
  return JSON.stringify({ ...(JSON.parse(body) as object), options: kinds });
}

/**
 * Go's "More direct" and "Calmer" for a plan (POST /api/route/neighbours): the same body as the plan's full request,
 * one request for both, and one count of the routing limit. Nothing is said on a failure: the options are left out.
 */
export async function requestNeighbours(
  points: readonly LonLat[],
  preset: PresetId,
  options: Pick<RouteRequestOptions, "dials" | "vias"> & { fetchImpl?: FetchLike; kinds?: readonly NeighbourKind[] } = {},
): Promise<NeighboursResult> {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  try {
    const response = await fetchImpl("/api/route/neighbours", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: withOptions(routeRequestBody(points, preset, { dials: options.dials, vias: options.vias }), options.kinds),
    });
    const body: unknown = await response.json().catch(() => null);
    const list = (body as { options?: unknown } | null)?.options;
    if (response.ok && Array.isArray(list)) {
      const kept = list.filter(
        (o): o is NeighbourOption =>
          !!o && NEIGHBOUR_KINDS.includes(o.kind) && typeof o.stress === "number" && looksLikeRoute(o.route),
      );
      return { ok: true, options: unitsFirstDeep(kept) };
    }
    return { ok: false, error: describeError(response.ok ? 500 : response.status, body, response.headers.get("Retry-After")) };
  } catch {
    return { ok: false, error: { kind: "network", status: 0, title: t("Can't reach the planner"), message: "" } };
  }
}

/** The nearest-stations list's answer, or a sentence for the rider (OWNER-DECISIONS 466a). */
export type StationsResult = { ok: true; answer: NearbyStationsAnswer } | { ok: false; message: string };

function looksLikeStations(body: unknown): body is NearbyStationsAnswer {
  if (typeof body !== "object" || body === null) return false;
  const r = body as Record<string, unknown>;
  return (
    (r.action === "pickup" || r.action === "dropoff") &&
    (r.availability === "live" || r.availability === "stale" || r.availability === "unknown") &&
    Array.isArray(r.stations)
  );
}

/**
 * Three stations near a point to take a bike from (at least 3/4 full) or return one to (at most 1/4
 * full), on the rider's way first when `toward` (the trip's other end) is given. A POST, so the
 * points are in the body and not in an address. Nothing about the rider goes with it but the
 * points, and the answer is kept nowhere.
 */
export function requestStations(
  point: LonLat,
  action: StationAction,
  options: { fetchImpl?: FetchLike; signal?: AbortSignal; toward?: LonLat | null } = {},
): Promise<StationsResult> {
  // A time limit, as every request a rider waits on has (withTimeLimit): a Rebalance Ride's dock list among them.
  return withTimeLimit(
    ASK_TIME_LIMIT_MS,
    (signal) => sendStations(point, action, { ...options, signal }),
    () => ({ ok: false, message: STATIONS_UNREACHED() }),
    options.signal,
  );
}

const STATIONS_UNREACHED = () => t("The station list did not load. Check your connection and try again.");

async function sendStations(
  point: LonLat,
  action: StationAction,
  options: { fetchImpl?: FetchLike; signal?: AbortSignal; toward?: LonLat | null },
): Promise<StationsResult> {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  let response: Response;
  try {
    response = await fetchImpl("/api/bikeshare/stations", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      // `toward`, the trip's other end, puts the stations on the rider's way first.
      body: JSON.stringify(options.toward ? { point, action, toward: options.toward } : { point, action }),
      signal: options.signal,
    });
  } catch {
    return { ok: false, message: STATIONS_UNREACHED() };
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (response.ok && looksLikeStations(body)) return { ok: true, answer: body };
  if (response.status === 429) return { ok: false, message: t("Too many requests just now. Try again in a minute.") };
  if (response.status === 503) {
    return { ok: false, message: t("Station availability is not available right now. Try again shortly.") };
  }
  return { ok: false, message: t("The station list is not available right now.") };
}
