/**
 * The PDF cue sheets (PLAN.md, Formats: "rider cue sheet as HTML and PDF; handlebar-format narrow cue sheet"), made
 * in the browser from the route shown, beside the GPX, FIT and TCX exports. This module is the rows and words; the
 * drawing, with the small tagged writer in pdf.ts, is cueSheetDocument.ts, loaded only when a sheet is made.
 *
 * - The rider sheet: US Letter, the route's name, its distance, climb and descent, its warnings, then every cue in
 *   a table, Miles (km) from the start, Turn, Road and Notes, and the credits.
 * - The handlebar strip: a page 3 by 11 inches to print at actual size and cut out, in large type, with the
 *   distance from the start, the turn and the road only, and the busier, calmer and unpaved notes left out.
 *
 * The cues are the FIT and TCX courses' (course.ts routeCues), so the sheet says what Ride says, in Ride's words. The
 * name is the GPX export's (gpxText.ts exportName), the ride type and the distance: no place is named, so a Home is
 * never written; the plan's own points are Start, Stop N and Finish. Credits are the GPX export's words in the
 * footer of every page (PLAN.md's per-format slot: "PDF a footer") and once at the end. Nothing depends on the
 * clock, so one route gives the same bytes.
 */
import { climbKnown } from "./climbKnown.ts";
import type { RouteResponse } from "./api.ts";
import { parkNoticesOf, noticeMarkerName } from "./closureMap.ts";
import { abbreviateStreet, creditLine, crossedRoad, routeCues, type CourseCueType, type RouteCue } from "./course.ts";
import type { CueArrow } from "./cueArrow.ts";
import { routeWarning } from "./dialsPanel.ts";
import { ordinal, ordinalEn, type TurnMovement } from "./navigate.ts";
import { formatClimb, formatDistance, formatDuration, formatMileMarker } from "./format.ts";
import { CREATOR } from "./gpx.ts";
import { language, tEs } from "./i18n.ts";
import { exportFileName, exportName } from "./gpxText.ts";

export type CueSheetKind = "sheet" | "strip";

type SheetRoute = Pick<RouteResponse, "preset" | "distance_m" | "duration_s" | "climb_m" | "descent_m" | "geometry" | "attribution"> &
  Partial<RouteResponse>;

/** One row of the sheet. */
export interface CueRow {
  type: CourseCueType;
  /** Ride's hazard: an Avoid-rated junction, a work zone or a flagged crossing (a crossing is a course's note). */
  hazard: boolean;
  /** Metres from the start along the line. */
  atM: number;
  /** "Left", "Right", "Start", "Stop 1", "Caution", "Walk", "Note", "Finish". */
  turn: string;
  /** A hazard's short reason ("Avoid-rated", "Work zone", "Crossing"), a circle's exit ("3rd exit") or the road crossed before the turn; "" otherwise. */
  reason: string;
  /** The street, in full as the API names it, or "" where it has none. */
  road: string;
  /** Ride's words where the turn and road do not say it all; "" for a plain turn. */
  notes: string;
  /** The picture of the cue for the phone images (lib/cueArrow.ts). */
  arrow: CueArrow;
  /** A jog's later turns, short ("then left onto Q St NW"), which have no row of their own; "" otherwise. */
  then: string;
  /** A route note's row: `road` holds the rider's own words, never abbreviated as a street's name is. */
  own?: boolean;
  /** The road's blaze where it is a blazed trail (Ride's cue's, BlazeChip.tsx): painted after the road's name. */
  blaze?: string;
}

const TURN_WORDS: Record<CourseCueType, () => string> = {
  start: () => tEs("Start"),
  finish: () => tEs("Finish"),
  stop: () => tEs("Stop"),
  left: () => tEs("Left"),
  right: () => tEs("Right"),
  slight_left: () => tEs("Bear left"),
  slight_right: () => tEs("Bear right"),
  danger: () => tEs("Caution"),
  walk: () => tEs("Walk"),
  note: () => tEs("Note"),
};

/** A hazard's short reason, for the strip and the lock-screen image, from the description entry it came from. */
const REASONS: Record<string, () => string> = { avoid: () => tEs("Avoid-rated"), workzone: () => tEs("Work zone"), junction: () => tEs("Crossing") };

/** A circle's exit by number: "3rd", "3.ª". English in the languages these sheets are not in. */
const nth = (n: number): string => (language() === "es" ? ordinal(n) : ordinalEn(n));

function rowOf(cue: RouteCue): CueRow {
  // A jog's first turn is not plain: its notes say the second turn, which has no row (`routeCues`).
  // A route note (lib/routeNotes.ts): "Caution" or "Note", the rider's own words on the road's line.
  if (cue.kind === "note" && cue.note) {
    const caution = cue.note.kind === "caution";
    return { type: cue.type, hazard: caution, atM: cue.atM, turn: caution ? tEs("Caution") : tEs("Note"), reason: "", road: cue.note.text, notes: "", arrow: { kind: caution ? "caution" : "note" }, then: "", own: true };
  }
  const plainTurn = (cue.type === "left" || cue.type === "right" || cue.type === "slight_left" || cue.type === "slight_right") && !cue.turnText && !cue.across && !cue.exit;
  const hazard = cue.kind === "hazard";
  // A crossing between two turns (Ride's `cross` turn): "Cross" and the road, as the connector's cue cards say it
  // (fixtures/cues/expected, the cue bench), not a note.
  const crossTurn = cue.kind === "turn" && cue.crossRoad !== undefined;
  return {
    type: cue.type,
    hazard,
    atM: cue.atM,
    // A flagged crossing is a note to a course (it can be dropped there) but a caution on paper, as Ride says it.
    // A U-turn is a left to a course (course.ts fromRide) but "U-turn" on paper, as its arrow draws it.
    turn: hazard ? tEs("Caution") : crossTurn ? tEs("Cross") : cue.kind === "turn" && cue.movement === "uturn" ? tEs("U-turn") : cue.type === "stop" ? cue.name : TURN_WORDS[cue.type](),
    reason: hazard ? (REASONS[cue.source ?? ""]?.() ?? "") : cue.exit ? tEs("{nth} exit", { nth: nth(cue.exit) }) : cue.acrossRoad ? tEs("Cross {road}", { road: abbreviateStreet(crossedRoad(cue.acrossRoad)) || tEs("the road") }) : "",
    road: crossTurn ? (cue.crossRoad ?? "") : (cue.street ?? ""),
    // A turn's words are the turn and the street, already in the row; "Start." and "Stop 1." say no more either.
    notes: plainTurn || cue.type === "start" || cue.type === "stop" ? "" : cue.text,
    arrow: arrowOf(cue, hazard),
    then: (cue.then ?? []).map(thenWords).join(", "),
    // Only where the road shown is the street the blaze is for (not a crossed road).
    ...(cue.blaze && !crossTurn && cue.street ? { blaze: cue.blaze } : {}),
  };
}

/** A jog's later turn, alone and onto a street. */
const THEN_WORDS: Record<TurnMovement, (street: string) => string> = {
  left: (street) => (street ? tEs("then left onto {street}", { street }) : tEs("then left")),
  right: (street) => (street ? tEs("then right onto {street}", { street }) : tEs("then right")),
  bear_left: (street) => (street ? tEs("then bear left onto {street}", { street }) : tEs("then bear left")),
  bear_right: (street) => (street ? tEs("then bear right onto {street}", { street }) : tEs("then bear right")),
  uturn: (street) => (street ? tEs("then U-turn onto {street}", { street }) : tEs("then U-turn")),
};

function thenWords(turn: NonNullable<RouteCue["then"]>[number]): string {
  const street = turn.street ? abbreviateStreet(turn.street) : "";
  if (!turn.exit) return THEN_WORDS[turn.movement](street);
  return street ? tEs("then {nth} exit onto {street}", { nth: nth(turn.exit), street }) : tEs("then {nth} exit", { nth: nth(turn.exit) });
}

function arrowOf(cue: RouteCue, hazard: boolean): CueArrow {
  if (hazard || cue.type === "danger") return { kind: "caution" };
  if (cue.type === "start" || cue.type === "finish" || cue.type === "walk") return { kind: cue.type };
  if (cue.type === "stop") return { kind: "stop", number: cue.stop ?? null };
  // A crossing then a jog's turn: the turn drawn across the road's edges, as a turn onto a path across one.
  if (cue.cross) return cue.then?.length ? { kind: "turn", moves: cue.then.map((t) => t.movement), across: true } : { kind: "cross" };
  if (cue.movement) return { kind: "turn", moves: [cue.movement, ...(cue.then ?? []).map((t) => t.movement)], across: cue.across === true };
  const turn = { left: "left", right: "right", slight_left: "bear_left", slight_right: "bear_right" } as const;
  if (cue.type in turn) return { kind: "turn", moves: [turn[cue.type as keyof typeof turn]], across: false };
  return { kind: "note" };
}

/** The rows of a sheet: every cue on the rider sheet; on the strip, all but the notes on the road's stress and surface. */
export function cueRows(route: SheetRoute, kind: CueSheetKind, vias: readonly number[] = [], names: ReadonlyMap<number, string> = new Map()): CueRow[] {
  // A crossing Ride says in the turn before it (navigate.ts joinCrossings) keeps its row: it, and a turn it leads, are in
  // no other.
  const cues = routeCues(route, vias, names).filter((cue) => !cue.joined || cue.cross);
  const rows = cues.map(rowOf);
  // The strip leaves out the notes on the road's stress and surface, never a route note of the rider's own, nor a
  // crossing between two turns (Ride's `cross` turn, a note to a course): the turn after it is in its row (the cue
  // bench found the lock-screen images missing "Cross the road, then right onto Bethesda Trolley Trail").
  return kind === "strip" ? rows.filter((r, i) => r.type !== "note" || r.hazard || cues[i].kind === "note" || cues[i].kind === "turn") : rows;
}

/** "12.4 mi (20.0 km)": the distance column's words. */
export function rowDistance(row: Pick<CueRow, "atM">): string {
  return formatMileMarker(row.atM);
}

/** The sheet's summary line: distance, climb and descent, and the moving time where the route has one. */
export function summaryLine(route: Pick<RouteResponse, "distance_m" | "climb_m" | "descent_m" | "duration_s"> & Partial<Pick<RouteResponse, "profile" | "offline">>): string {
  const time = route.duration_s > 0 ? ` ${tEs("Moving time about {time}.", { time: formatDuration(route.duration_s) })}` : "";
  const climb = climbKnown(route) ? ` ${tEs("Climb {climb}, descent {descent}.", { climb: formatClimb(route.climb_m), descent: formatClimb(route.descent_m) })}` : "";
  return `${tEs("Distance {distance}.", { distance: formatDistance(route.distance_m) })}${climb}${time}`;
}

/** The route's warnings, as the route's own notices word them: an Avoid-rated junction, the traffic-tolerant ride, parks to check. */
export function sheetWarnings(route: SheetRoute): string[] {
  const out: string[] = [];
  if (route.avoid_notice) out.push(route.avoid_notice);
  const traffic = routeWarning(route.preset, route.dials);
  if (traffic) out.push(traffic);
  for (const notice of parkNoticesOf(route as RouteResponse)) out.push(`${noticeMarkerName(notice)}.`);
  return out;
}

/** The credit for the footer: the route's credits as the GPX export words them, and the application. */
export function sheetCredit(route: Pick<RouteResponse, "attribution">): string {
  return `${creditLine(route.attribution)} ${tEs("Planned with {app}.", { app: CREATOR })}`;
}

/** The file's name: the GPX export's, "routemaker-default-1_9mi-cues.pdf" or "...-strip.pdf". */
export function cueSheetFileName(route: Pick<RouteResponse, "preset" | "distance_m">, kind: CueSheetKind): string {
  return exportFileName(route).replace(/\.gpx$/, kind === "sheet" ? "-cues.pdf" : "-strip.pdf");
}

/** "8 cues", "1 cue". */
export const cuesSaid = (cues: number): string => (cues === 1 ? tEs("1 cue") : tEs("{count} cues", { count: cues.toLocaleString("en-US") }));

/**
 * What the download made, for the GPX section's status line: "PDF cue sheet: 8 cues, on letter paper." (or "on 2
 * pages of letter paper"), "PDF handlebar strip: 7 cues, 3 by 11 inches (7.6 by 27.9 cm); print at actual size and
 * cut out." (or "on 3 strips, each 3 by 11 inches ...; print at actual size and cut them out.").
 */
export function cueSheetLine(route: SheetRoute, kind: CueSheetKind, vias: readonly number[] = [], pages = 1, names: ReadonlyMap<number, string> = new Map()): string {
  const rows = cueRows(route, kind, vias, names).length;
  const cues = cuesSaid(rows);
  if (kind === "sheet") return pages > 1 ? tEs("PDF cue sheet: {cues}, on {pages} pages of letter paper.", { cues, pages }) : tEs("PDF cue sheet: {cues}, on letter paper.", { cues });
  return pages > 1
    ? tEs("PDF handlebar strip: {cues}, on {pages} strips, each 3 by 11 inches (7.6 by 27.9 cm); print at actual size and cut them out.", { cues, pages })
    : tEs("PDF handlebar strip: {cues}, 3 by 11 inches (7.6 by 27.9 cm); print at actual size and cut out.", { cues });
}

/** The document's title: "Cue sheet, Everyday route, 1.9 mi (3.0 km)". */
export function cueSheetTitle(route: Pick<RouteResponse, "preset" | "distance_m">, kind: CueSheetKind): string {
  return kind === "sheet" ? tEs("Cue sheet, {route}", { route: exportName(route) }) : tEs("Handlebar cue strip, {route}", { route: exportName(route) });
}
