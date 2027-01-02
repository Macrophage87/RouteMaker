/**
 * The plan in the page's URL fragment, so a link opens the same route.
 *
 * The fragment and not the query string: a fragment never leaves the browser,
 * so the points a rider is looking at reach no server log - which matters when
 * some rides are unpermitted. Nothing here is saved; saving is for signed-in
 * riders (owner decision, 2026-09-26).
 */
import { MAX_POINTS, isPlace, knownOutside, type LonLat } from "./geo.ts";
import { AVOID_GRAVEL_BECOMES, PRESET_ALIASES, parsePreset, type PresetId } from "./presets.ts";
import { VIA_MARKS, decodeDrawn, decodeExact, exactIndices, decodeStopDetails, decodeStopIcons, decodeStopNames, decodeVias, drawnLegs, encodeStopDetails, encodeStopIcons, encodeStopNames, stopDetails, stopIcons, stopNames } from "./pointKinds.ts";
import { STRESS_DEFAULT_AT, fitDials, isBike, isCarrying, isWhen, type Dials } from "./dials.ts";
import { METRES_PER_MILE } from "./format.ts";
import { decodePoints, encodePoints } from "./linkCode.ts";
import { decodeNotes, encodeNotes, type NoteIcon, type RouteNote } from "./routeNotes.ts";

/**
 * The stops' field (2026-10-29, shorter ride links): `q=`, the points in lib/linkCode.ts's short form, about 8
 * characters a stop. `p=` is the older form, `lon,lat;lon,lat` to 5 decimals, which every link already shared and
 * every ride post the server writes still carry: it is read for ever, and written only where asked (`pointsForm`).
 */
export const POINTS_PARAM = "q";
export const OLD_POINTS_PARAM = "p";
export type PointsForm = "q" | "p";

/**
 * The points a link's fragment holds, in either form (`q=` first, the older `p=` when there is no `q=` or it holds no
 * point), before any check of where they are.
 */
export function linkPoints(params: URLSearchParams): LonLat[] {
  const short = decodePoints(params.get(POINTS_PARAM) ?? "");
  if (short.length) return short;
  const points: LonLat[] = [];
  for (const pair of (params.get(OLD_POINTS_PARAM) ?? "").split(";")) {
    const parts = pair.split(",");
    if (parts.length !== 2) continue;
    points.push([Number(parts[0]), Number(parts[1])]);
  }
  return points;
}

/**
 * The link's version. It stays 2 for the target distance (OWNER-DECISIONS 256, 271):
 * `targetmi` is a new field that an older link does not have and means none, and no
 * field a link already carried changes what it names. 2 is the traffic slider after its rescale of 2026-10-01
 * (OWNER-DECISIONS 163): the old 0-100 now sits at 0-80, the old 90 (Default)
 * at 70, and above 80 is the calm detour search. A link with no `v` is from
 * before, and its `stress` is mapped onto the new scale (`stressFromV1`), so an
 * old Default link still opens Default's route and an old Trailmaxxing link the
 * old top, not the new calm search (review r1, B4).
 */
export const PLAN_VERSION = "2";

/** The old slider's position on the new one: old x 70/90 up to 90, then 70 + (old - 90). */
export function stressFromV1(old: number): number {
  const OLD_DEFAULT = 90;
  if (old <= OLD_DEFAULT) return Math.round((old * STRESS_DEFAULT_AT) / OLD_DEFAULT);
  return STRESS_DEFAULT_AT + Math.round(old - OLD_DEFAULT);
}

export interface Plan {
  points: LonLat[];
  /**
   * The via points' indices (v0.7.0, "Via points vs stops": `via=1,3`); empty for an older link, where every
   * point is a stop, as it was.
   */
  vias: number[];
  /** The legs drawn in Plan's manual mode (`line=0,2`: leg i runs from point i to i + 1); empty for an older link. */
  drawn: number[];
  /**
   * The points asked for exactly where they are (`ex=0,3`, Stephen 2026-12-14: Plan's "Exact spot", the connector's
   * `exact_points`), by index: any point, a via's or a stop's too; empty for an older link.
   */
  exact: number[];
  /** The stops' own names by index (`sn=2:Union Market`, Stephen 2026-10-24); empty for an older link. */
  names: Map<number, string>;
  /** The route's notes (`nt=c,lon,lat,words`, lib/routeNotes.ts; 2026-11-10); empty for an older link. */
  notes: RouteNote[];
  /** The stops' icons by index (`si=2:coffee`, Stephen 2026-11-10); empty for an older link. */
  icons: Map<number, NoteIcon>;
  /** The stops' details by index (`sd=2:Milk%0AEggs`, Stephen 2026-12-13: a shopping list, an interval set); empty for an older link. */
  details: Map<number, string>;
  preset: PresetId;
  /** The sliders, the ride time and Cargo Bike's load (dials.ts). */
  dials: Dials;
}

export function encodePlan(
  points: readonly LonLat[],
  preset: PresetId,
  dials?: Dials,
  vias: readonly number[] = [],
  // The page's marks unless given, so every link, saved route and kept route's key carries the drawn legs.
  drawn: readonly number[] = drawnLegs(points),
  // The stops' own names, likewise from the page's marks unless given.
  names: ReadonlyMap<number, string> = stopNames(points, VIA_MARKS.nameOf, VIA_MARKS.isVia, dials?.loop === true),
  // The short `q=` unless asked for the older `p=` (a kept route's key, so the routes kept before still match).
  pointsForm: PointsForm = "q",
  // The route's notes (lib/routeNotes.ts), given only where the link is the page's plan (its address, Copy link, a
  // saved route): never in the account's settings or a kept route's key.
  notes: readonly RouteNote[] = [],
  // The stops' icons, from the page's marks unless given, as their names are.
  icons: ReadonlyMap<number, NoteIcon> = stopIcons(points, VIA_MARKS.iconOf, VIA_MARKS.isVia, dials?.loop === true),
  // The stops' details, likewise (2026-12-13).
  details: ReadonlyMap<number, string> = stopDetails(points, VIA_MARKS.detailsOf, VIA_MARKS.isVia, dials?.loop === true),
  // The points asked for exactly where they are, likewise (2026-12-14), so a link, a saved route and a kept route's key carry it.
  exact: readonly number[] = exactIndices(points, VIA_MARKS.isExact),
): string {
  const params = new URLSearchParams();
  if (points.length) {
    if (pointsForm === "q") params.set(POINTS_PARAM, encodePoints(points));
    else params.set(OLD_POINTS_PARAM, points.map(([lon, lat]) => `${lon.toFixed(5)},${lat.toFixed(5)}`).join(";"));
  }
  // Each point's kind (v0.7.0): the via points by index; a new field an older link does not have.
  if (vias.length) params.set("via", vias.join(","));
  // The legs drawn in Plan's manual mode (v0.9.1): a new field an older link does not have, and means none.
  if (drawn.length) params.set("line", drawn.join(","));
  // The points asked for exactly where they are (2026-12-14), as the connector writes it (`ex=0,3`); absent is none.
  if (exact.length) params.set("ex", exact.join(","));
  // The stops' own names (2026-10-24): a new field an older link does not have, and means none.
  for (const value of encodeStopNames(names)) params.append("sn", value);
  // The route's notes (2026-11-10): a new field an older link does not have, and means none.
  for (const value of encodeNotes(notes)) params.append("nt", value);
  // The stops' icons (2026-11-10): likewise new, and none when absent.
  for (const value of encodeStopIcons(icons)) params.append("si", value);
  // The stops' details (2026-12-13): likewise new, and none when absent; the rider's words, capped (DETAILS_LINK_MAX).
  for (const value of encodeStopDetails(details)) params.append("sd", value);
  params.set("preset", preset);
  if (dials) {
    params.set("v", PLAN_VERSION);
    params.set("stress", String(dials.stress));
    params.set("hills", String(dials.hills));
    if (dials.when) params.set("when", dials.when);
    if (dials.carrying) params.set("carrying", dials.carrying);
    if (dials.assist) params.set("assist", "1");
    // "Keep to roads, not trails" (OWNER-DECISIONS 463, 463b). Absent is trails on, except on Mass Ride, which is always off.
    if (dials.trailsOff) params.set("trailsoff", "1");
    // "Easy MTB trails" (2026-11-08), Default and Trailmaxxing only; absent is off.
    if (dials.easyMtb) params.set("easymtb", "1");
    // "Paved only" (the Surface setting, 2026-11-21), on the ride types that take it; absent is off.
    if (dials.paved) params.set("paved", "1");
    // "Avoid ferries" (2027-01-02); absent is off.
    if (dials.avoidFerries) params.set("noferry", "1");
    // Fewer turns and Waiting at lights and stops (2026-11-20, Plan's Ride settings); absent is off and the ride type's own.
    if (dials.fewerTurns) params.set("fewerturns", "1");
    // Turns (2027-01-01), in seconds: 0 included; absent is the ride type's own.
    if (typeof dials.turnSeconds === "number") params.set("turns", String(dials.turnSeconds));
    // Sharp bends (2027-01-01); absent is off.
    if (dials.bendWeight) params.set("bends", String(dials.bendWeight));
    if (typeof dials.waitWeight === "number" && dials.waitWeight > 1) params.set("waits", String(dials.waitWeight));
    // Sharp turns (2026-11-20): 0 included; absent is the ride type's own.
    if (typeof dials.sharpTurnWeight === "number") params.set("sharpturns", String(dials.sharpTurnWeight));
    // A novice rider's transit plan (v0.7.0): its bike legs as Novice and Nervous plans them.
    if (dials.noviceLegs) params.set("novice", "1");
    // The target distance in miles, to a tenth. Absent is none; an older link has none.
    if (dials.targetDistanceM) params.set("targetmi", (dials.targetDistanceM / METRES_PER_MILE).toFixed(1));
    // Never the rider and bike weight (OWNER-DECISIONS 313): it is private.
    // "Make it a loop" (OWNER-DECISIONS 266); absent is off.
    if (dials.loop) params.set("loop", "1");
    // Out and back (2026-11-13): on a loop, the same way back; absent is a different way back.
    if (dials.outAndBack) params.set("outback", "1");
    // Bikeshare (OWNER-DECISIONS 243, 244): the bike, and an e-bike's ending outside a dock. New
    // fields an older link does not have, so the link's version stays 2.
    if (dials.bike) params.set("bike", dials.bike);
    if (dials.bike === "ebike" && dials.ending === "outside_dock") params.set("ending", "outside");
    // Mass Ride's "Anticipated ride size" (PLAN items 128, 139), riders; absent is the default (500).
    if (dials.rideSize) params.set("riders", String(dials.rideSize));
    // A party on share bikes (Stephen, 2026-12-12); absent is 1.
    if (dials.party && dials.party > 1) params.set("party", String(dials.party));
    // Mountain Bike's hardest trail level (slice 6); absent is level 2. Its preferred level (the second
    // pass); absent is min(2, the hardest), so an older link with only `level` plans as it did.
    // 0 included: Mountain Bike with no mountain-bike trails (the Surface setting).
    if (typeof dials.mtbLevel === "number") params.set("level", String(dials.mtbLevel));
    if (dials.mtbPreferred) params.set("prefer", String(dials.mtbPreferred));
    // Mountain Bike's "ATV trails" (2026-12-24); absent is off.
    if (dials.atvTrails) params.set("atv", "1");
  }
  return `#${params.toString().replaceAll("%2C", ",").replaceAll("%3B", ";")}`;
}

function numberOrUndefined(value: string | null): number | undefined {
  if (value === null || value.trim() === "") return undefined;
  const n = Number(value);
  return Number.isFinite(n) ? n : undefined;
}

/** The zoom a spot link (`#at=lon,lat`) opens at: street level, where half steps show. */
export const AT_ZOOM = 16;

/**
 * A spot on the map to open at (`#at=lon,lat`), or null: the link a rider suggestion's Discord post
 * carries (core/suggestions.py `map_url`; OWNER-DECISIONS 2026-10-10). Only a spot inside the covered
 * area, once the areas are known (App checks again when they come); anything else opens the map as usual.
 */
export function atFromHash(hash: string): LonLat | null {
  const raw = new URLSearchParams(hash.replace(/^#/, "")).get("at");
  if (!raw) return null;
  const parts = raw.split(",");
  if (parts.length !== 2) return null;
  const point: LonLat = [Number(parts[0]), Number(parts[1])];
  if (!isPlace(point) || knownOutside(point)) return null;
  return point;
}

/**
 * What the page does with a fragment it did not write (a link pasted into the tab, Back, the phone app's link; the
 * 2026-12-02 review, PL-05 and Ride R5), read as a typed message: `#at=` moves the map and nothing else (`move`); a
 * fragment with no points and no ride type changes nothing (`keep`); on the bike (a ride or Roam) a plan never changes
 * under the ride: the rider is asked first (`ask`); otherwise the plan opens (`open`).
 */
export type HashAction =
  | { do: "move"; point: LonLat }
  | { do: "keep" }
  | { do: "ask" }
  | { do: "open"; plan: Plan };

export function hashAction(hash: string, onBike: boolean): HashAction {
  const at = atFromHash(hash);
  if (at) return { do: "move", point: at };
  const plan = decodePlan(hash);
  if (plan.points.length === 0 && !new URLSearchParams(hash.replace(/^#/, "")).has("preset")) return { do: "keep" };
  return onBike ? { do: "ask" } : { do: "open", plan };
}

/**
 * Every point the link names is kept, on this site's map or not: a plan planned between the points left would start,
 * end or stop somewhere else with nothing said, and `via`, `sn` and the rest count the points by place. The API
 * refuses a point it does not serve, in words.
 */
export function decodePlan(hash: string): Plan {
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  const points: LonLat[] = [];
  for (const point of linkPoints(params)) {
    if (!isPlace(point)) continue;
    points.push(point);
    if (points.length === MAX_POINTS) break;
  }
  const named = params.get("preset");
  // The retired "Avoid gravel" box (Stephen, 2026-11-02, "Replace the box"): a link with it ticked on a
  // rider's own-bike ride type opens as Road Bike, its sliders as linked; elsewhere the box is dropped.
  const linkedPreset = parsePreset(named);
  const preset: PresetId =
    params.get("avoidgravel") === "1" && AVOID_GRAVEL_BECOMES.includes(linkedPreset) ? "road-bike" : linkedPreset;
  // A link to a ride type since renamed (Riding with kids, now Novice and Nervous, v0.7.0) opens the new ride
  // type at its own starting sliders: the old ones were the old ride type's.
  const renamed = named !== null && Object.hasOwn(PRESET_ALIASES, named);
  const when = params.get("when");
  const carrying = params.get("carrying");
  const linked = renamed ? undefined : numberOrUndefined(params.get("stress"));
  const stress = linked === undefined || params.get("v") === PLAN_VERSION ? linked : stressFromV1(linked);
  const targetMiles = numberOrUndefined(params.get("targetmi"));
  const dials = fitDials(preset, {
    stress,
    targetDistanceM: targetMiles === undefined ? undefined : Math.round(targetMiles * METRES_PER_MILE),
    // An older link's "sysweight" is ignored (OWNER-DECISIONS 313).
    loop: params.get("loop") === "1",
    outAndBack: params.get("outback") === "1",
    hills: renamed ? undefined : numberOrUndefined(params.get("hills")),
    when: isWhen(when) ? when : null,
    carrying: isCarrying(carrying) ? carrying : null,
    assist: params.get("assist") === "1",
    trailsOff: params.get("trailsoff") === "1",
    easyMtb: params.get("easymtb") === "1",
    paved: params.get("paved") === "1",
    avoidFerries: params.get("noferry") === "1",
    fewerTurns: params.get("fewerturns") === "1",
    turnSeconds: numberOrUndefined(params.get("turns")),
    bendWeight: numberOrUndefined(params.get("bends")),
    waitWeight: numberOrUndefined(params.get("waits")),
    sharpTurnWeight: numberOrUndefined(params.get("sharpturns")),
    noviceLegs: params.get("novice") === "1",
    ...(isBike(params.get("bike")) ? { bike: params.get("bike") as "classic" | "ebike" } : {}),
    ...(params.get("ending") === "outside" ? { ending: "outside_dock" as const } : {}),
    rideSize: numberOrUndefined(params.get("riders")),
    party: numberOrUndefined(params.get("party")),
    mtbLevel: numberOrUndefined(params.get("level")),
    mtbPreferred: numberOrUndefined(params.get("prefer")),
    atvTrails: params.get("atv") === "1",
  });
  return { points, vias: decodeVias(params.get("via"), points.length), drawn: decodeDrawn(params.get("line"), points.length), exact: decodeExact(params.get("ex"), points.length), names: decodeStopNames(params.getAll("sn"), points.length), icons: decodeStopIcons(params.getAll("si"), points.length), details: decodeStopDetails(params.getAll("sd"), points.length), notes: decodeNotes(params.getAll("nt")).filter((note) => isPlace(note.at)), preset, dials };
}
