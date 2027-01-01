/**
 * Via points and stops (v0.7.0 plan, "Via points vs stops"; Stephen 2026-10-14: "let's make a distinction
 * between waypoints (via points) that are mostly about adjusting the route to our preferences and actual stops").
 *
 * - A via point only shapes the route: a small hollow marker with no number, never announced, not listed as a
 *   stop, not a <wpt> in GPX, sent to the router as a point it passes without a U-turn or a stop.
 * - A stop is a real stop: numbered, announced, listed, a <wpt>, a "break" for the router.
 *
 * Defaults, so nobody has to choose: dragging the route line or tapping the map makes a via point; a searched
 * place, a chip (Home, Food, Water, Restroom), a Ctrl+click (Cmd+click on a Mac) or the road panel's Add as stop (a
 * long press) makes a stop. The point's menu switches them. A file's named points are stops, its unnamed ones vias.
 *
 * Stephen 2026-10-24: "via points the default", a stop asks for a name, a re-route treats "via points as guides and
 * stops as mandatory" (lib/navigate.ts replanKept), and stops show on the map while riding. A stop's own name, the
 * one the rider typed (or a file gave it), is kept on its pair as its kind is (`named`, `nameOf`).
 *
 * How a point's kind is kept: the plan's points are immutable [lon, lat] pairs, and the history (undo, redo,
 * Reset) keeps the same pair objects, so a kind is kept on the pair itself, by identity, in a WeakSet. A pair's
 * kind is set when it is made and never changed: switching a point's kind puts a new pair in its place
 * (`withKind`), so the switch is an edit that Undo takes back like any other. Moving a point keeps its kind
 * (`moved`). Only the points between the start and the end have a kind that matters; the ends are neither.
 */
import { addPoint, type LonLat } from "./geo.ts";
import { LOOP_START_NAME } from "./loop.ts";
import { t, tEs } from "./i18n.ts";
import { isNoteIcon, type NoteIcon } from "./routeNotes.ts";

export type PointKind = "stop" | "via";

/** The marks: which pairs are via points. One for the page (App.tsx); a test makes its own. */
export class ViaMarks {
  private readonly vias = new WeakSet<LonLat>();
  // Plan's manual mode (v0.9.1): the pairs the line to which was drawn, straight, not routed. Kept the same way.
  private readonly drawnTo = new WeakSet<LonLat>();
  // A stop's own name (the rider's, or a file's), on its pair; a via point has none.
  private readonly names = new WeakMap<LonLat, string>();
  // A stop's icon on the map (Stephen 2026-11-10: "Stops can have icons too"), the notes' set; none shows its number only.
  private readonly icons = new WeakMap<LonLat, NoteIcon>();
  // A stop's details (Stephen 2026-12-13: "if you go to the grocery store give the shopping list", "Or for intervals,
  // the prescription"): the rider's own words, shown on Ride's stop card; none for most stops.
  private readonly details = new WeakMap<LonLat, string>();
  // A point asked for exactly where it is (Stephen 2026-12-14: "We should prefer the bike infrastructure, but there
  // needs to be a mechanism to force a point"; for vias, "Exact spot to pin, given that there's now an override"):
  // Plan's "Exact spot", sent as `exact_points` by the points' places now (exactIndices), so it stays right however
  // points are added, removed or put in order.
  private readonly exacts = new WeakSet<LonLat>();
  // A pair picked this visit from a search result or on the map, never from a link, a saved or shared route, a file,
  // a ride or the location (App.tsx): the later look may keep five minutes only for these (lib/calmerLater.ts
  // typedPlaces; the owner, 2026-12-19). Kept through copies as a kind is.
  private readonly picks = new WeakSet<LonLat>();

  /** Whether this pair was picked this visit from a search result or on the map. */
  isPicked = (point: LonLat): boolean => this.picks.has(point);

  /** Marks a pair as picked from a search result or on the map, and gives it back. */
  picked(point: LonLat): LonLat {
    this.picks.add(point);
    return point;
  }

  /** Whether this pair is planned from or to exactly where it sits (Plan's "Exact spot"). */
  isExact = (point: LonLat): boolean => this.exacts.has(point);

  /** Marks a pair just made as exact, and gives it back. */
  exact(point: LonLat): LonLat {
    this.exacts.add(point);
    return point;
  }

  /** Marks the pairs at `indices` (a link's or a saved route's `ex` field) as exact; the list back. */
  markExact<T extends LonLat[]>(points: T, indices: readonly number[]): T {
    for (const i of indices) if (points[i]) this.exact(points[i]);
    return points;
  }

  /** A new pair at the same place, every mark kept, exact or not as `on` asks: one edit, so Undo takes it back. */
  withExact(point: LonLat, on: boolean): LonLat {
    const copy = this.moved(point, [point[0], point[1]]);
    if (on) this.exacts.add(copy);
    else this.exacts.delete(copy);
    return copy;
  }

  /** Whether this pair was made as a via point. */
  isVia = (point: LonLat): boolean => this.vias.has(point);

  /** Whether the leg that ends at this pair was drawn as a straight line (Plan's manual mode). */
  isDrawn = (point: LonLat): boolean => this.drawnTo.has(point);

  /** A stop's own name, or undefined: none given (the map's place name is shown then). */
  nameOf = (point: LonLat): string | undefined => this.names.get(point);

  /** A stop's icon, or undefined: none chosen. */
  iconOf = (point: LonLat): NoteIcon | undefined => this.icons.get(point);

  /** Gives the stop its icon in place (undefined takes it away): a label only, as `rename`. */
  setIcon(point: LonLat, icon: NoteIcon | undefined): void {
    if (icon) this.icons.set(point, icon);
    else this.icons.delete(point);
  }

  /** A stop's details, or undefined: none given. */
  detailsOf = (point: LonLat): string | undefined => this.details.get(point);

  /** Gives the stop its details in place (cleaned, cleanStopDetails; blank takes them away): a label only, as `rename`. */
  setDetails(point: LonLat, details: string | undefined): void {
    const clean = cleanStopDetails(details);
    if (clean) this.details.set(point, clean);
    else this.details.delete(point);
  }

  /** Gives the pairs a link or a saved route gives details to (`details`: index to text) theirs, and the list back. */
  detailsAt<T extends LonLat[]>(points: T, details: ReadonlyMap<number, string>): T {
    for (const [i, text] of details) if (points[i]) this.setDetails(points[i], text);
    return points;
  }

  /** Gives the pairs a link or a saved route gives icons to (`icons`: index to icon) theirs, and the list back. */
  iconAt<T extends LonLat[]>(points: T, icons: ReadonlyMap<number, NoteIcon>): T {
    for (const [i, icon] of icons) if (points[i]) this.icons.set(points[i], icon);
    return points;
  }

  // A new pair in an old one's place keeps its name and icon, and whether it is exact or picked.
  private keepLabels(from: LonLat, to: LonLat): void {
    if (this.isExact(from)) this.exact(to);
    if (this.isPicked(from)) this.picked(to);
    this.named(to, this.nameOf(from));
    this.setIcon(to, this.iconOf(from));
    this.setDetails(to, this.detailsOf(from));
  }

  /** Names a pair just made (trimmed, at most STOP_NAME_MAX; blank is no name), and gives it back. */
  named(point: LonLat, name: string | undefined): LonLat {
    const clean = cleanStopName(name);
    if (clean) this.names.set(point, clean);
    return point;
  }

  /** Marks a pair just made as a via point, and gives it back. */
  via(point: LonLat): LonLat {
    this.vias.add(point);
    return point;
  }

  // A ride's own via points, none the rider placed (lib/replanning.ts loopShapePoint, a loop's way home): never said,
  // and left out of the plan End ride leaves behind.
  private readonly shapes = new WeakSet<LonLat>();

  /** Whether this pair is a via point the ride made itself (`shape`), not one the rider placed. */
  isShape = (point: LonLat): boolean => this.shapes.has(point);

  /** Marks a pair just made as a via point the ride made itself, and gives it back. */
  shape(point: LonLat): LonLat {
    this.shapes.add(point);
    return this.via(point);
  }

  /** Marks a pair just made as the end of a drawn leg, and gives it back. */
  drawn(point: LonLat): LonLat {
    this.drawnTo.add(point);
    return point;
  }

  /** A new pair at the same place, of `kind` (the point menu's "Make this a stop / a via point"). */
  withKind(point: LonLat, kind: PointKind): LonLat {
    const copy: LonLat = [point[0], point[1]];
    if (this.isDrawn(point)) this.drawn(copy);
    // A stop made a via point and back keeps its name for the round trip; a via point never shows one.
    this.keepLabels(point, copy);
    return kind === "via" ? this.via(copy) : copy;
  }

  /**
   * Names the stop in place (blank takes its name away): only a label changes, so the plan's points stay the same
   * pairs and no new route is asked for.
   */
  rename(point: LonLat, name: string): void {
    const clean = cleanStopName(name);
    if (clean) this.names.set(point, clean);
    else this.names.delete(point);
  }

  /** Names the pairs a link or a saved route names (`names`: index to name), and gives the list back. */
  nameAt<T extends LonLat[]>(points: T, names: ReadonlyMap<number, string>): T {
    for (const [i, name] of names) if (points[i]) this.named(points[i], name);
    return points;
  }

  /** Marks the pairs at `indices` (a link's or a saved route's `via` field) as via points; the list back. */
  markAt<T extends LonLat[]>(points: T, indices: readonly number[]): T {
    for (const i of indices) if (points[i]) this.via(points[i]);
    return points;
  }

  /** Marks the legs at `legs` (a link's `line` field) as drawn: leg i ends at point i + 1. The list back. */
  markDrawn<T extends LonLat[]>(points: T, legs: readonly number[]): T {
    for (const i of legs) if (points[i + 1]) this.drawn(points[i + 1]);
    return points;
  }

  /**
   * `points` with exactly the legs at `legs` drawn: a pair whose mark must change is replaced by a new one at the same
   * place, of the same kind (Reverse, whose legs run the other way). The list back, the same pairs where none changes.
   */
  withLegs(points: readonly LonLat[], legs: readonly number[]): LonLat[] {
    const wanted = new Set(legs);
    return points.map((point, i) => {
      if (i === 0 || wanted.has(i - 1) === this.isDrawn(point)) return point;
      const copy: LonLat = [point[0], point[1]];
      if (this.isVia(point)) this.via(copy);
      this.keepLabels(point, copy);
      return wanted.has(i - 1) ? this.drawn(copy) : copy;
    });
  }

  /**
   * After an edit from `before` to `next` that adds one point (a tap, a stop, a dragged line): the new pair's leg is
   * drawn in manual mode, and otherwise where it splits a drawn leg (the leg on from it is drawn), so both halves stay
   * drawn. Any other edit (a move, a replacement, a new order) changes no mark. `next` back.
   */
  afterEdit<T extends readonly LonLat[]>(before: readonly LonLat[], next: T, manual: boolean): T {
    if (next.length !== before.length + 1) return next;
    const kept = new Set(before);
    next.forEach((point, i) => {
      if (i === 0 || kept.has(point)) return;
      const after = next[i + 1];
      if (manual || (after && this.isDrawn(after))) this.drawn(point);
    });
    return next;
  }

  /**
   * A pair moved to `to` (a dragged marker, or a re-route's via point put on the planned line): the same kind as the
   * one it replaces, its leg drawn as it was, a ride's own shape point still one.
   */
  moved(from: LonLat, to: LonLat): LonLat {
    if (this.isDrawn(from)) this.drawn(to);
    this.keepLabels(from, to);
    if (this.isShape(from)) return this.shape(to);
    return this.isVia(from) ? this.via(to) : to;
  }
}

/** The page's marks (App.tsx and the views it renders); a test makes its own. */
export const VIA_MARKS = new ViaMarks();

/** Whether point `index` of `count` is between the start and the end (a loop's last point too). */
export function isMiddle(index: number, count: number, loop: boolean): boolean {
  return index > 0 && (loop ? index < count : index < count - 1);
}

/**
 * The via points' indices, for the route request (`via_points`) and the link: points between the start and the
 * end only. A loop's last point is sent as a stop: the API counts its ends from the points it is sent.
 */
export function viaIndices(points: readonly LonLat[], isVia: (p: LonLat) => boolean): number[] {
  const out: number[] = [];
  for (let i = 1; i < points.length - 1; i += 1) if (isVia(points[i])) out.push(i);
  return out;
}

/**
 * The drawn legs' indices (Plan's manual mode), for the route request (`straight_legs`) and the link (`line`): leg i
 * runs from point i to point i + 1, and is drawn where point i + 1 is marked.
 */
export function drawnLegs(points: readonly LonLat[], isDrawn: (p: LonLat) => boolean = VIA_MARKS.isDrawn): number[] {
  const out: number[] = [];
  for (let i = 1; i < points.length; i += 1) if (isDrawn(points[i])) out.push(i - 1);
  return out;
}

/**
 * The exact points' indices, for the route request (`exact_points`) and the link (`ex`): every point, start, stop, via
 * or end, may be one (each one the server may move, core/street_front.py, can be pinned).
 */
export function exactIndices(points: readonly LonLat[], isExact: (p: LonLat) => boolean = VIA_MARKS.isExact): number[] {
  return points.flatMap((p, i) => (isExact(p) ? [i] : []));
}

/**
 * The link's `ex` field read back (`ex=0,2,3`, as the connector writes it, mcp/routemaker_mcp.py): the points of a plan
 * of `count` points only, in order, each once.
 */
export function decodeExact(value: string | null, count: number): number[] {
  const named = (value ?? "").split(",");
  return Array.from({ length: count }, (_, i) => i).filter((i) => named.includes(String(i)));
}

/** Plan's box on each point's row, its (i)'s name and the one sentence it opens. */
export const EXACT_LABEL = "Exact spot";
export const EXACT_INFO = "Route to this exact spot instead of the nearest bike lane or street.";

/** Plan's map bar switch for manual mode, and what is said as it turns on and off. */
export const MANUAL_LABEL = t("Manual mode");
export const MANUAL_TITLE = t("Manual mode: each point you tap is joined by a straight line");
export const MANUAL_ON_SAID = t("Manual mode on. Each point you tap is the new end, joined by a straight line.");
export const MANUAL_OFF_SAID = t("Manual mode off. New points are routed.");
/** Manual mode turned on in a loop turns the loop off (each tap is the new end): said, and shown on the badge (P10). */
export const MANUAL_LOOP_OFF = t("Loop off.");
/** Said after a point's "added" when the line to it is drawn. */
export const DRAWN_SAID = t("Joined by a straight line.");

/** The link's `line` field read back: the drawn legs between `count` points, in order, each once. */
export function decodeDrawn(value: string | null, count: number): number[] {
  if (!value) return [];
  const out = new Set<number>();
  for (const part of value.split(",")) {
    const i = Number(part);
    if (Number.isInteger(i) && i >= 0 && i < count - 1) out.add(i);
  }
  return [...out].sort((a, b) => a - b);
}

/** A point's kind as the plan uses it: "start", "end", or between them "stop" or "via". */
export type PointRole = "start" | "end" | "stop" | "via";

export interface PointNaming {
  role: PointRole;
  /** "Start", "End", "Stop 2", "Via point". */
  name: string;
  /** A stop's number, counting stops only (via points are not numbered); null otherwise. */
  number: number | null;
}

/** Each point's role and name: stops numbered among themselves, via points unnumbered. */
export function namePoints(points: readonly LonLat[], isVia: (p: LonLat) => boolean, loop = false): PointNaming[] {
  let stops = 0;
  return points.map((point, index) => {
    if (index === 0) return { role: "start", name: loop ? LOOP_START_NAME : "Start", number: null };
    if (!isMiddle(index, points.length, loop)) return { role: "end", name: "End", number: null };
    // A loop's last point is always a stop: the API counts its ends from the points it is sent (viaIndices).
    if (index < points.length - 1 && isVia(point)) return { role: "via", name: "Via point", number: null };
    stops += 1;
    return { role: "stop", name: `Stop ${stops}`, number: stops };
  });
}

/** A point's name as the points list shows it, in the page's language (`name` stays English: GPX files carry it). */
export const namingShown = (n: PointNaming): string => (n.number === null ? t(n.name) : t("Stop {number}", { number: n.number }));

/** The same in English and Spanish only, where Plan shows or says it; "A point" where the list has none there. */
export const namingSaid = (n: PointNaming | undefined): string =>
  !n ? tEs("A point") : n.number === null ? tEs(n.name) : tEs("Stop {number}", { number: n.number });

/** "End: <note>", "Stop 2: <note>", "Start: <note>", in the app's language (the v0.15.0 end review). */
export function pointNoted(point: PointNaming | undefined, index: number, note: string): string {
  if (point?.role === "start") return t("Start: {note}", { note });
  if (point?.role === "end") return t("End: {note}", { note });
  if (point?.role === "via") return t("Via point: {note}", { note });
  return t("Stop {number}: {note}", { number: point?.number ?? index, note });
}

/**
 * The points between the ends counted by kind, for Go's route card (Stephen 2026-10-27: a saved commute read
 * "4 stops" when its middle points were via points, which are handled differently): "1 stop · 3 via points",
 * "4 via points", "2 stops"; empty with neither.
 */
export function middleCountSaid(points: readonly LonLat[], isVia: (p: LonLat) => boolean, loop = false): string {
  const roles = namePoints(points, isVia, loop).map((naming) => naming.role);
  const stops = roles.filter((role) => role === "stop").length;
  const vias = roles.filter((role) => role === "via").length;
  const parts: string[] = [];
  if (stops > 0) parts.push(stops === 1 ? t("1 stop") : t("{n} stops", { n: stops }));
  if (vias > 0) parts.push(viasSaid(vias));
  return parts.join(" · ");
}

/** What a marker or a list row is called by a screen reader: "Via point", "Stop 2, Union Market". */
export function pointSaid(naming: PointNaming, place: string | undefined): string {
  return place ? `${namingSaid(naming)}, ${place}` : namingSaid(naming);
}

/** The point menu's switch: what it says for a point of this role, or null on the start and the end. */
export function kindSwitchLabel(role: PointRole): string | null {
  if (role === "via") return tEs("Make this a stop");
  if (role === "stop") return tEs("Make this a via point");
  return null;
}

/** Said once the switch is made. */
export function kindSwitchedSaid(to: PointKind, place: string | undefined): string {
  if (to === "via") {
    return place ? tEs("Via point: {place}. It shapes the route; no stop there.", { place }) : tEs("Via point. It shapes the route; no stop there.");
  }
  return place ? tEs("Stop added back: {place}.", { place }) : tEs("Stop added back.");
}

/**
 * The stop-order request's points (Best order moves stops only): the start, the stops and the end, without the
 * via points. A stop dragged to a new place takes the via points that lead to it along (`withVias`); Best order keeps
 * each via point on the leg it shapes (`withViasOnLegs`).
 */
export function stopsOnly(points: readonly LonLat[], isVia: (p: LonLat) => boolean, loop = false): { points: LonLat[]; leading: LonLat[][] } {
  const out: LonLat[] = [];
  const leading: LonLat[][] = [];
  let pending: LonLat[] = [];
  points.forEach((point, index) => {
    if (isMiddle(index, points.length, loop) && index < points.length - 1 && isVia(point)) {
      pending.push(point);
      return;
    }
    out.push(point);
    leading.push(pending);
    pending = [];
  });
  // A loop's via points after its last stop lead back to the start: they stay at the end.
  if (pending.length) leading.push(pending);
  return { points: out, leading };
}

/** The whole ride again from a new order of `stopsOnly`'s points: each stop with the via points that lead to it. */
export function withVias(order: readonly number[], split: { points: readonly LonLat[]; leading: readonly LonLat[][] }): LonLat[] {
  const out: LonLat[] = [];
  for (const i of order) out.push(...(split.leading[i] ?? []), split.points[i]);
  // Via points that led back to a loop's start.
  if (split.leading.length > split.points.length) out.push(...split.leading[split.points.length]);
  return out;
}

/**
 * Best order's new order with each via point kept on the leg it shapes (the hunt, 2026-11-08, V3): a via point between
 * two stops stays between those two, the other way round where the new order rides that leg backwards. Null where the
 * order splits a leg that has via points: the order is costed without them (core.stoporder), so a via point moved with
 * the stop it led to (`withVias`) was ridden from whatever stop came before it now, out of the way the saving was
 * worked out on. A loop's via points after its last stop shape the leg back to the start.
 */
export function withViasOnLegs(order: readonly number[], split: { points: readonly LonLat[]; leading: readonly LonLat[][] }): LonLat[] | null {
  const n = split.points.length;
  // Each leg with via points, by its two stops' indices ("a>b"): leg i - 1 to i, and a loop's last stop back to the start.
  const legs = new Map<string, readonly LonLat[]>();
  for (let i = 1; i < n; i += 1) if (split.leading[i]?.length) legs.set(`${i - 1}>${i}`, split.leading[i]);
  const closing = split.leading.length > n ? (split.leading[n] ?? []) : [];
  if (closing.length) legs.set(`${n - 1}>0`, closing);
  const used = new Set<string>();
  const between = (a: number, b: number): readonly LonLat[] => {
    const ahead = legs.get(`${a}>${b}`);
    if (ahead) {
      used.add(`${a}>${b}`);
      return ahead;
    }
    const back = legs.get(`${b}>${a}`);
    if (back) {
      used.add(`${b}>${a}`);
      return [...back].reverse();
    }
    return [];
  };
  const out: LonLat[] = [];
  order.forEach((i, k) => {
    if (k > 0) out.push(...between(order[k - 1], i));
    out.push(split.points[i]);
  });
  // A loop goes back to its start after its last stop.
  if (split.leading.length > n && order.length) out.push(...between(order[order.length - 1], 0));
  return used.size === legs.size ? out : null;
}

/** How many stops Best order may move once the via points are left out (Go and Plan show it from two). */
export function movableStops(points: readonly LonLat[], isVia: (p: LonLat) => boolean, loop = false): number {
  return namePoints(points, isVia, loop).filter((n) => n.role === "stop").length;
}

/**
 * A searched place added as a stop while a route has a start and an end (v0.7.0 plan, "Keep adding stops by
 * search"): where it adds the least distance (lib/geo.ts addPoint, the straight-line test the map's added points
 * already use). Its index in the new list, for what is said.
 */
export function addStopWhereShortest(points: readonly LonLat[], point: LonLat, loop = false): { points: LonLat[]; index: number } {
  const next = addPoint(points, point, loop);
  return { points: next, index: next.indexOf(point) };
}

/** Said when Go's "Add a stop" or a chip adds a stop: "Stop 2, Union Market, added. Undo removes it." */
export function stopAddedSaid(points: readonly LonLat[], index: number, isVia: (p: LonLat) => boolean, loop: boolean, place: string): string {
  const naming = namePoints(points, isVia, loop)[index];
  return tEs("{point}, {place}, added. Undo removes it.", { point: naming ? namingSaid(naming) : tEs("Stop"), place });
}

/** A via point's name: its markers, list rows and its route point in a GPX file (lib/gpx.ts planPointNames). */
// Not translated: GPX files carry it, and an import knows a via point by it (viaFromName).
export const VIA_POINT_NAME = "Via point";

/** How many via points: "1 via point", "12 via points". */
export function viasSaid(n: number): string {
  return n === 1 ? t("1 via point") : t("{n} via points", { n });
}

/** The link's field for the via points: "1,3", or null with none. Old links have none: every point is a stop. */
export function encodeVias(points: readonly LonLat[], isVia: (p: LonLat) => boolean): string | null {
  const vias = viaIndices(points, isVia);
  return vias.length ? vias.join(",") : null;
}

/** A marker's label: its visible text (a stop's number; none otherwise), its spoken name, and its pin's style. */
export interface MarkerLabel {
  text: string;
  name: string;
  /** "via" is a numbered stop's pin (its older name); "through" is a via point's small hollow ring. */
  kind: "start" | "end" | "via" | "through";
}

/** Each marker's label (MapView): a via point is a hollow ring with no number, named "Via point". */
export function markerLabels(points: readonly LonLat[], isVia: (p: LonLat) => boolean, loop = false): MarkerLabel[] {
  return namePoints(points, isVia, loop).map((n): MarkerLabel => {
    const name = namingSaid(n);
    if (n.role === "start" || n.role === "end") return { text: "", name, kind: n.role };
    if (n.role === "via") return { text: "", name, kind: "through" };
    return { text: String(n.number), name, kind: "via" };
  });
}

/** Said when a point is added or removed, by its name in `points` ("Via point added.", "Stop 2 removed."). */
export function kindSaid(
  points: readonly LonLat[],
  index: number,
  isVia: (p: LonLat) => boolean,
  loop: boolean,
  what: "added" | "removed",
): string {
  const naming = namePoints(points, isVia, loop)[index];
  const point = naming ? namingSaid(naming) : tEs("Point");
  return what === "added" ? tEs("{point} added.", { point }) : tEs("{point} removed.", { point });
}

/** The via indices a link names, those that fit a plan of `count` points (between its ends). */
export function decodeVias(value: string | null, count: number): number[] {
  if (!value) return [];
  const out = new Set<number>();
  for (const part of value.split(",")) {
    const i = Number(part);
    if (Number.isInteger(i) && i > 0 && i < count - 1) out.add(i);
  }
  return [...out].sort((a, b) => a - b);
}

// ---- A stop's own name (Stephen 2026-10-24: a new stop "should also ask for a name") ----------------------

/** The longest name a stop keeps: a street sign's worth, so it fits a marker and a cue. */
export const STOP_NAME_MAX = 40;

/** A name as kept: spaces squeezed, trimmed, at most STOP_NAME_MAX; undefined when nothing is left. */
export function cleanStopName(name: string | undefined | null): string | undefined {
  const clean = (name ?? "").replace(/\s+/g, " ").trim().slice(0, STOP_NAME_MAX).trim();
  return clean || undefined;
}

/**
 * The stops' own names by index, for a link and a saved route (`sn`): stops between the ends only, a loop's last
 * point included (it is a stop: namePoints).
 */
export function stopNames(points: readonly LonLat[], nameOf: (p: LonLat) => string | undefined, isVia: (p: LonLat) => boolean, loop = false): Map<number, string> {
  const out = new Map<number, string>();
  points.forEach((point, i) => {
    const name = nameOf(point);
    const last = i === points.length - 1;
    if (name && isMiddle(i, points.length, loop) && (last || !isVia(point))) out.set(i, name);
  });
  return out;
}

/**
 * Each stop's number in the plan the ride began with (`planned`), by its place in `points`, the plan as it now stands
 * (a re-route's [here, ...the points left], the same pairs): the plan's stop 3 stays stop 3 after a re-route, as on the
 * plan, the cue sheet and a group's shared plan (navigate.ts rideModel). Stops are numbered among themselves, via
 * points left out, as rideModel numbers them. A point the plan did not have (a detour's place) takes the next number
 * after the plan's, so no two stops share one.
 */
export function plannedStopNumbers(points: readonly LonLat[], planned: readonly LonLat[], isVia: (p: LonLat) => boolean): Map<number, number> {
  const out = new Map<number, number>();
  const plannedVias = viaIndices(planned, isVia);
  // A loop's last point is a stop, so the plan's numbers run up to its point count less its via points.
  let next = planned.length - plannedVias.length;
  for (let i = 1; i < points.length; i += 1) {
    const at = planned.lastIndexOf(points[i]);
    if (at > 0) out.set(i, at - plannedVias.filter((v) => v < at).length);
    else if (!isVia(points[i])) out.set(i, next++);
  }
  return out;
}

/** The link's `sn` values: "2:Union Market", one per named stop. */
export function encodeStopNames(names: ReadonlyMap<number, string>): string[] {
  return [...names].sort(([a], [b]) => a - b).map(([i, name]) => `${i}:${name}`);
}

/** Each stop's icon by its index, as `stopNames` gives their names: a via point shows none. */
export function stopIcons(points: readonly LonLat[], iconOf: (p: LonLat) => NoteIcon | undefined, isVia: (p: LonLat) => boolean, loop = false): Map<number, NoteIcon> {
  const out = new Map<number, NoteIcon>();
  points.forEach((point, i) => {
    const icon = iconOf(point);
    const last = i === points.length - 1;
    if (icon && isMiddle(i, points.length, loop) && (last || !isVia(point))) out.set(i, icon);
  });
  return out;
}

/** The link's `si` values: "2:coffee", one per stop with an icon (2026-11-10). */
export function encodeStopIcons(icons: ReadonlyMap<number, NoteIcon>): string[] {
  return [...icons].sort(([a], [b]) => a - b).map(([i, icon]) => `${i}:${icon}`);
}

/** The `si` values read back: an icon this app does not know (a newer one) is left out. */
export function decodeStopIcons(values: readonly string[], count: number): Map<number, NoteIcon> {
  const out = new Map<number, NoteIcon>();
  for (const value of values) {
    const at = value.indexOf(":");
    const i = Number(value.slice(0, at));
    const icon = value.slice(at + 1);
    if (at > 0 && Number.isInteger(i) && i > 0 && i < count && isNoteIcon(icon)) out.set(i, icon);
  }
  return out;
}

/** The `sn` values read back: the names of points that fit a plan of `count` points (after its start; a loop's last is a stop). */
export function decodeStopNames(values: readonly string[], count: number): Map<number, string> {
  const out = new Map<number, string>();
  for (const value of values) {
    const at = value.indexOf(":");
    const i = Number(value.slice(0, at));
    const name = cleanStopName(value.slice(at + 1));
    if (at > 0 && Number.isInteger(i) && i > 0 && i < count && name) out.set(i, name);
  }
  return out;
}

// ---- A stop's details (Stephen 2026-12-13: "add the ability for the mcp server or user to add details. For instance if
// you go to the grocery store give the shopping list." "Or for intervals, the prescription.") --------------------------

/** The longest details a stop keeps, in characters (our default, unmeasured: a shopping list or an interval set). */
export const STOP_DETAILS_MAX = 500;
/**
 * The details' share of the link, in characters as the address writes them (our default): with the most points and
 * notes the whole link stays under the server's 8192 for a saved or shared route (core/accounts.py HASH_MAX). A line
 * break takes three characters in the address, and a word in Chinese or Amharic nine a character.
 */
export const DETAILS_LINK_MAX = 2400;

/**
 * Details as kept: plain text, line breaks kept (at most one blank line in a row), each line's spaces squeezed, no other
 * control characters, at most STOP_DETAILS_MAX characters; undefined when nothing is left. Never HTML: shown as text.
 */
export function cleanStopDetails(text: string | undefined | null): string | undefined {
  const lines = String(text ?? "")
    .replace(/\r\n?/g, "\n")
    // Control characters other than the line break are what this takes out.
    .replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, " ")
    .split("\n")
    .map((line) => line.replace(/\s+/g, " ").trim());
  const clean = lines.join("\n").replace(/\n{3,}/g, "\n\n").trim();
  const cut = Array.from(clean).slice(0, STOP_DETAILS_MAX).join("").trim();
  return cut || undefined;
}

/** The stops' details by index, as `stopNames` gives their names: a via point has none. */
export function stopDetails(points: readonly LonLat[], detailsOf: (p: LonLat) => string | undefined, isVia: (p: LonLat) => boolean, loop = false): Map<number, string> {
  const out = new Map<number, string>();
  points.forEach((point, i) => {
    const text = detailsOf(point);
    const last = i === points.length - 1;
    if (text && isMiddle(i, points.length, loop) && (last || !isVia(point))) out.set(i, text);
  });
  return out;
}

/**
 * An `sd` value's length in the address: "&" and the part as the link is written (URLSearchParams' encoding, then
 * planHash.ts's commas and semicolons put back as "," and ";"). The connector counts the same way
 * (mcp/routemaker_mcp.py `encode_stop_details`), so it never keeps details the page drops.
 */
function detailsLinkLength(value: string): number {
  return 1 + new URLSearchParams({ sd: value }).toString().replaceAll("%2C", ",").replaceAll("%3B", ";").length;
}

/** The link's `sd` values: "2:Milk\nEggs", one per stop with details; those past the link's share (DETAILS_LINK_MAX) left out. */
export function encodeStopDetails(details: ReadonlyMap<number, string>): string[] {
  const out: string[] = [];
  let used = 0;
  for (const [i, text] of [...details].sort(([a], [b]) => a - b)) {
    const clean = cleanStopDetails(text);
    if (!clean) continue;
    const value = `${i}:${clean}`;
    used += detailsLinkLength(value);
    if (used > DETAILS_LINK_MAX) break;
    out.push(value);
  }
  return out;
}

/** Whether every stop's details fit the link (DETAILS_LINK_MAX): Plan's box asks for them shorter otherwise. */
export function stopDetailsFit(details: ReadonlyMap<number, string>): boolean {
  return encodeStopDetails(details).length === [...details.values()].filter((text) => cleanStopDetails(text)).length;
}

/** The `sd` values read back: the details of points that fit a plan of `count` points, cleaned again. */
export function decodeStopDetails(values: readonly string[], count: number): Map<number, string> {
  const out = new Map<number, string>();
  for (const value of values) {
    const at = value.indexOf(":");
    const i = Number(value.slice(0, at));
    const text = cleanStopDetails(value.slice(at + 1));
    if (at > 0 && Number.isInteger(i) && i > 0 && i < count && text) out.set(i, text);
  }
  return out;
}

/** The name dialog's details box (StopNameDialog.tsx), and what is said. */
export const STOP_DETAILS_LABEL = t("Details (optional)");
/** The button that shows the box on a stop with none yet (the 2026-12-13 review: not on every Add stop). */
export const STOP_DETAILS_MORE = t("+ Details");
export const STOP_DETAILS_HINT = t("A shopping list, an interval set: shown on the stop's card in Ride.");
export const STOP_DETAILS_TOO_LONG = t("The stops' details are too long for the route's link. Shorten them.");
export function stopDetailsSaid(details: string | undefined): string {
  return details ? t("Stop details saved.") : t("Stop details removed.");
}

/** Said once a stop is named, or its name taken away. */
export function stopNamedSaid(name: string | undefined): string {
  return name ? tEs("Stop named {name}.", { name }) : tEs("Stop name removed.");
}

/**
 * The stop dialog's words (StopNameDialog.tsx). One "Edit stop" in a stop's point menu, for its name, icon and details
 * alike, and the dialog it opens (the 2026-12-13 review); a new stop's is "Name this stop".
 */
export const STOP_NAME_HEADING = t("Name this stop");
export const STOP_EDIT = t("Edit stop");
export const STOP_NAME_LABEL = t("Name (optional)");
export const STOP_NAME_ADD = t("Add stop");
export const STOP_NAME_SAVE = t("Save");
export const STOP_NAME_CANCEL = t("Cancel");

/** A stop drawn on the ride's map (2026-10-24: "Stops should appear on the map when riding"). */
export interface RideStopMark {
  point: LonLat;
  /** The stop's number among the stops. */
  number: number;
  /** Its own name, else the map's name for the spot; undefined with neither. */
  name?: string;
  /** Its details (a shopping list, an interval set), the rider's own words, shown on its card; undefined with none. */
  details?: string;
}

/** A stop's pin on the ride map, as a button that opens its card (RideStopCard.tsx): "Stop 2, Union Market. Open stop". */
export function stopPinName(said: string): string {
  return t("{stop}. Open stop", { stop: said });
}

/** What a ride stop's marker shows and says: "2" and "Stop 2, Union Market". */
export function rideStopLabel(stop: RideStopMark): { text: string; said: string } {
  return { text: String(stop.number), said: stop.name ? tEs("Stop {number}, {name}", { number: stop.number, name: stop.name }) : tEs("Stop {number}", { number: stop.number }) };
}

/**
 * An opened file's points, by Stephen's rule (2026-10-24: "When importing any waypoint without a name is a via, any
 * with one is assumed to be a stop"): between the ends, a point with no name (or a RouteMaker file's "Via point") is a
 * via point, and a named one a stop, its name its own unless it only says its role ("Stop 2", "Start"). A track's
 * points, which have no names, are via points.
 */
export function importedKinds(names: ReadonlyArray<string | undefined> | undefined, count: number): { vias: number[]; names: Map<number, string> } {
  const vias: number[] = [];
  const own = new Map<number, string>();
  for (let i = 1; i < count - 1; i += 1) {
    const name = cleanStopName(names?.[i]);
    if (!name || name === VIA_POINT_NAME || VIA_ROLE_NAME.test(name)) vias.push(i);
    else if (!ROLE_NAME.test(name)) own.set(i, name);
  }
  return { vias, names: own };
}

/** A name that only says a point's role, as a file of ours (or an older one) names its points. */
const ROLE_NAME = new RegExp(`^(?:Start|End|${LOOP_START_NAME}|(?:Stop|Point) \\d+)$`);
/** An older file's name for a via point ("Via 3"; lib/gpxEdit.ts isRoleName). */
const VIA_ROLE_NAME = /^Via \d+$/;

/** The tips' sentence on what a click makes (lib/pointText.ts editingTips). */
export const CLICK_KINDS_TIP = t("A click adds a via point; Ctrl+click (Cmd+click on a Mac) adds a named stop.");
/** The same on a phone (P8), and what a click or a tap on a point offers (MapView.tsx offerRemove). */
export const TAP_KINDS_TIP = t("A tap on the map adds a via point.");
export const TAP_POINT_TIP = t("Tap a stop or via point to remove it or change its kind.");
export const CLICK_POINT_TIP = t("Click a stop or via point to remove it or change its kind.");
