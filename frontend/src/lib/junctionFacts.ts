/**
 * What a rated junction's rating rests on, in its card (the owner, 2026-12-09: "The junction dots should have the
 * known input data similar to how we show data on roadways and should state where things are inferred"; "show the
 * intersection and have arrows for each movement with each color"; mockups/junction-input-data). Under the card's
 * title, a small drawing of the junction: its roads at their real directions from the map, the busiest widest, and
 * each rated movement drawn from every approach where it can be made, in that movement's one colour (the owner's
 * pick, 2026-12-09: each movement is rated once, for its hardest approach). Then a closed "What the rating rests on":
 * the evidence line and the road panel's own fact rows (RoadFacts.tsx), the control and each road's, a record with a
 * filled mark and its source, an estimate hollow and marked "estimated"; and what no map holds, which the raters
 * assumed. Data from GET /api/junctions/facts (core/junction_facts.py), asked when the card opens.
 *
 * The drawing is a sketch: the arrows are the three rated movements, not lane paths. Each movement's shape says
 * which it is (straight along the wide road, straight across it, a turn), and the card's list says each level in
 * words, so colour is never the only cue; the drawing is hidden from screen readers, which hear the list.
 */
import type { RatedMove } from "./api.ts";
import { evidenceMarks, FACT_KIND_WORDS, factInfoLabel, factSourceLine, type RoadEvidence, type RoadFact } from "./roadInfo.ts";
import { ratedDotFill, ratedLevelText } from "./ratedDot.ts";
import { RATED_MOVE_WORDS } from "./intersectionMarkers.ts";
import type { JunctionControl } from "./ratedMap.ts";
import { t } from "./i18n.ts";

export interface JunctionRoad {
  name: string;
  level: string;
  step: number;
  path: boolean;
  facts: RoadFact[];
  /** The directions it leaves the junction by, degrees from north. */
  arms: number[];
  /** Its arms a bike may not ride in by, or out along (a one-way, from the router); absent from an older server. */
  no_entry?: number[];
  no_exit?: number[];
}

export interface JunctionFacts {
  found: boolean;
  control: RoadFact | null;
  /** The card's control line (junctionControlLine), an all-way stop told apart; absent from an older server. */
  control_key?: JunctionControl | null;
  roads: JunctionRoad[];
  evidence: RoadEvidence | null;
  assumed: string;
  rated?: string | null;
}

export const FACTS_HEADING = t("What the rating rests on");
export const ONE_RATING_NOTE = t("Tap a dot to see the movements from that way in.");
/** Said inside "What the rating rests on": the drill-down, not the card (simplicity review, v0.37.0). */
export const HARDEST_APPROACH_NOTE = t("Each is rated once, for its hardest approach.");

/** A way in's button, named by the way the rider is heading from it (the owner, 2026-12-09: "show dots at the starting
 * point and filter down to that location"). Eight points of the compass, north first. */
const HEADING_WORDS = [
  () => t("Heading north"),
  () => t("Heading northeast"),
  () => t("Heading east"),
  () => t("Heading southeast"),
  () => t("Heading south"),
  () => t("Heading southwest"),
  () => t("Heading west"),
  () => t("Heading northwest"),
];

/** The way a rider coming in by an arm is heading, in words: in from the south arm (180) is heading north. */
export function headingWords(arm: number): string {
  const heading = (((arm + 180) % 360) + 360) % 360;
  return HEADING_WORDS[Math.round(heading / 45) % 8]();
}

type Fetcher = (url: string, init?: RequestInit) => Promise<{ ok: boolean; json(): Promise<unknown> }>;

export function junctionFactsPath(lon: number, lat: number): string {
  return `/api/junctions/facts?lon=${lon.toFixed(6)}&lat=${lat.toFixed(6)}`;
}

/** GET what the junction at the spot rests on; null when it could not be asked or none is rated there. */
export async function loadJunctionFacts(
  lon: number,
  lat: number,
  signal?: AbortSignal,
  fetcher: Fetcher = (u, init) => fetch(u, init),
): Promise<JunctionFacts | null> {
  try {
    const response = await fetcher(junctionFactsPath(lon, lat), { signal });
    if (signal?.aborted || !response.ok) return null;
    const body = (await response.json()) as JunctionFacts | null;
    return body && body.found && Array.isArray(body.roads) ? body : null;
  } catch {
    return null;
  }
}

// --- the drawing ------------------------------------------------------------------------------------------------

const W = 300;
const H = 180;
const CX = W / 2;
const CY = H / 2;
/** How far an arm is drawn, and how far out an arrow starts and ends. */
const ARM_R = 160;
const ARROW_R = 80;
/** A turn is drawn shorter, so the straight arrows show past it. */
const TURN_R = 48;
/** How far right of the centre line each movement rides (right-hand traffic), so the arrows sit apart. */
const OFFSET: Record<RatedMove["move"], number> = { along: 15, cross: 9, left: 3 };
const ROAD_WIDTH = { main: 40, road: 24, path: 9 };
/** An exit at least this far round from the way in is straight on (our default). */
const STRAIGHT_DEG = 120;
/** A left's exit within this of a square left (our default). */
const LEFT_SLACK_DEG = 60;

type Point = [number, number];

function dir(bearing: number): Point {
  const r = (bearing * Math.PI) / 180;
  return [Math.sin(r), -Math.cos(r)];
}

function at(base: Point, bearing: number, length: number): Point {
  const [dx, dy] = dir(bearing);
  return [base[0] + dx * length, base[1] + dy * length];
}

function apart(a: number, b: number): number {
  const d = Math.abs((((a - b) % 360) + 360) % 360);
  return Math.min(d, 360 - d);
}

const fmt = (p: Point) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`;

/** The route's way into a junction and out of it, bearings from the junction (lib/ratedMap.ts routeArmsAt). */
export interface RouteArms {
  from: number;
  to: number;
}

/** A route's way in or out matches an arm within this (our default, unmeasured). */
const ROUTE_MATCH_DEG = 45;

function nearestWay(ways: readonly number[], bearing: number): number | null {
  let best: number | null = null;
  for (const way of ways) if (apart(way, bearing) <= ROUTE_MATCH_DEG && (best === null || apart(way, bearing) < apart(best, bearing))) best = way;
  return best;
}

export interface JunctionArrow {
  move: RatedMove["move"];
  /** Its rated level; null where it is unrated and its way in or out cannot be ridden that way (it cannot be made). */
  level: number | null;
  /** The way in and the way out, degrees from north (the arms'). */
  from: number;
  to: number;
  /** The SVG path of its shaft. */
  d: string;
}

/** An arrow stops this short of its reach, so its head clears the way-in dot across from it (our default). */
const END_GAP = 20;
const reach = (move: RatedMove["move"]) => (move === "left" ? TURN_R : ARROW_R);

function arrowPath(move: RatedMove["move"], from: number, to: number): string {
  const o = OFFSET[move];
  const r = reach(move);
  const centre: Point = [CX, CY];
  // In on the right of the way in (heading from+180, right is from-90); out on the right of the way out.
  const start = at(at(centre, from, r), from - 90, o);
  const end = at(at(centre, to, r - END_GAP), to + 90, o);
  if (apart(from, to) >= STRAIGHT_DEG) return `M${fmt(start)} L${fmt(end)}`;
  // A turn sweeps through the middle: straight on in its own lane, then round into the way out.
  const inner = at(centre, from - 90, o);
  const outer = at(centre, to + 90, o);
  return `M${fmt(start)} C${fmt(inner)} ${fmt(outer)} ${fmt(end)}`;
}

function nearest(arms: readonly number[], bearing: number, within: number): number | null {
  let best: number | null = null;
  for (const arm of arms) if (apart(arm, bearing) <= within && (best === null || apart(arm, bearing) < apart(best, bearing))) best = arm;
  return best;
}

function mostOpposite(arms: readonly number[], from: number): number | null {
  let best: number | null = null;
  for (const arm of arms) if (apart(arm, from) >= STRAIGHT_DEG && (best === null || apart(arm, from) > apart(best, from))) best = arm;
  return best;
}

/** Where a way in's dot sits: out along its arm, kept inside the drawing with room for the dot. */
function wayDot(arm: number): Point {
  const [ax, ay] = at([CX, CY], arm, ARROW_R + 6);
  return [Math.min(W - 14, Math.max(14, ax)), Math.min(H - 14, Math.max(14, ay))];
}

/**
 * Two ways in whose dots would sit closer than this share one dot, so each dot's 44 px tap area stays clear of the
 * next (measured in the drawing's 300 px; a card narrower than that squeezes them a little). The owner, 2026-12-13:
 * "The Junctions look doubled up"; "If they are close together, they are hard to click on".
 */
const DOT_GAP = 44;

/** The busiest road's arms (the first road's, and any other road of its name) and the rest. */
export function junctionArms(roads: readonly JunctionRoad[]): { main: number[]; quiet: number[] } {
  const first = roads[0];
  if (!first) return { main: [], quiet: [] };
  const main: number[] = [];
  const quiet: number[] = [];
  for (const road of roads) (road.name === first.name && road.path === first.path ? main : quiet).push(...road.arms);
  return { main, quiet };
}

/**
 * The ways in, each with a dot: ways whose dots would sit on top of each other (a street split into two ways with
 * different facts, a cycle track beside its street, a road meeting at a sharp angle) share the dot of the first,
 * the busier road's, and a tap on it shows the moves from all of them, so no rated move is lost.
 */
export function junctionWays(roads: readonly JunctionRoad[], froms: readonly number[]): { from: number; all: number[] }[] {
  const { main, quiet } = junctionArms(roads);
  const order = [...main, ...quiet];
  const rank = (from: number) => {
    const i = order.findIndex((arm) => apart(arm, from) < 1);
    return i < 0 ? order.length : i;
  };
  const out: { from: number; all: number[]; dot: Point }[] = [];
  for (const from of [...new Set(froms)].sort((a, b) => rank(a) - rank(b))) {
    const dot = wayDot(from);
    const near = out.find((way) => Math.hypot(way.dot[0] - dot[0], way.dot[1] - dot[1]) < DOT_GAP);
    if (near) near.all.push(from);
    else out.push({ from, all: [from], dot });
  }
  return out.map(({ from, all }) => ({ from, all }));
}

/**
 * Whether the raters filed a T's turn as a crossing: the shape has nothing across (a T, a trail ending at a road), yet
 * the rating has `cross` and no `left`. That rating is then the left.
 */
function crossIsLeft(roads: readonly JunctionRoad[], moves: readonly RatedMove[]): boolean {
  const { quiet } = junctionArms(roads);
  return (
    quiet.length > 0 &&
    quiet.every((q) => mostOpposite(quiet, q) === null) &&
    moves.some((m) => m.move === "cross") &&
    !moves.some((m) => m.move === "left")
  );
}

/** The moves as the card shows them: at a T, a rated `cross` is the left (crossIsLeft). */
export function readMoves(roads: readonly JunctionRoad[], moves: readonly RatedMove[]): RatedMove[] {
  return crossIsLeft(roads, moves) ? moves.map((m) => (m.move === "cross" ? { ...m, move: "left" } : m)) : [...moves];
}

/**
 * Each rated movement from every approach where it can be made: riding along the busiest road from each of its arms
 * straight on; crossing it from each quieter arm straight over to the opposite arm (none at a T);
 * a left from each quieter arm onto it and from each of its arms off it, where an arm lies to the left.
 */
export function junctionArrows(roads: readonly JunctionRoad[], rated: readonly RatedMove[]): JunctionArrow[] {
  return shapeArrows(roads, rated).filter((a): a is JunctionArrow => a.level !== undefined);
}

/** Every movement the shape allows, `level` undefined where it is unrated yet can be ridden (not drawn). */
function shapeArrows(
  roads: readonly JunctionRoad[],
  rated: readonly RatedMove[],
): (Omit<JunctionArrow, "level"> & { level: number | null | undefined })[] {
  const { main, quiet } = junctionArms(roads);
  const moves = readMoves(roads, rated);
  const level = (name: RatedMove["move"]) => moves.find((m) => m.move === name)?.level;
  const noEntry = roads.flatMap((r) => r.no_entry ?? []);
  const noExit = roads.flatMap((r) => r.no_exit ?? []);
  const blocked = (from: number, to: number) => noEntry.some((a) => apart(a, from) < 1) || noExit.some((a) => apart(a, to) < 1);
  const out: ReturnType<typeof shapeArrows> = [];
  const add = (move: RatedMove["move"], from: number, to: number) => {
    const rating = level(move);
    // Unrated is not impossible: the router prices it all the same. Only a way in or out a bike may not ride that way
    // (a one-way) makes it so, drawn and said (the owner, 2026-12-09: "make it clear when a particular manuver isn't
    // possible"); any other unrated movement is left out.
    out.push({ move, level: rating ?? (blocked(from, to) ? null : undefined), from, to, d: arrowPath(move, from, to) });
  };
  for (const a of main) {
    const to = mostOpposite(main, a);
    if (to !== null) add("along", a, to);
  }
  // Across only to a road on the far side: at a T the side street has nowhere to cross to.
  for (const q of quiet) {
    const to = mostOpposite(quiet, q);
    if (to !== null) add("cross", q, to);
  }
  for (const q of quiet) {
    const to = nearest(main, q + 90, LEFT_SLACK_DEG);
    if (to !== null) add("left", q, to);
  }
  for (const a of main) {
    const to = nearest(quiet, a + 90, LEFT_SLACK_DEG);
    if (to !== null) add("left", a, to);
  }
  return out;
}

function head(arrow: JunctionArrow): Point[] {
  const o = OFFSET[arrow.move];
  const base = at(at([CX, CY], arrow.to, reach(arrow.move) - END_GAP), arrow.to + 90, o);
  const tip = at(base, arrow.to, 11);
  return [tip, at(base, arrow.to + 90, 7), at(base, arrow.to - 90, 7)];
}

const CASING = "#1c1917";

/**
 * The drawing as SVG markup: the roads, then the arrows, the easiest first so the hardest lies on top; with
 * `highlight` (the route's own movement), that movement's arrows on top and bold, the rest faded.
 */
export function junctionDiagramSvg(
  roads: readonly JunctionRoad[],
  moves: readonly RatedMove[],
  highlight?: RatedMove["move"] | null,
  routeArrow?: JunctionArrow | null,
): string {
  const parts: string[] = [];
  const centre: Point = [CX, CY];
  const drawn = [...roads].reverse();
  for (const road of drawn) {
    const width = road.path ? ROAD_WIDTH.path : road === roads[0] ? ROAD_WIDTH.main : ROAD_WIDTH.road;
    const colour = road.path ? "#b5a58a" : "#c9ced6";
    for (const arm of road.arms) {
      const end = at(centre, arm, ARM_R);
      parts.push(`<line x1="${CX}" y1="${CY}" x2="${end[0].toFixed(1)}" y2="${end[1].toFixed(1)}" stroke="${colour}" stroke-width="${width}"/>`);
    }
  }
  if (roads[0]) parts.push(`<circle cx="${CX}" cy="${CY}" r="${ROAD_WIDTH.main / 2}" fill="#c9ced6"/>`);
  parts.push(...roadNames(roads));
  const isRoute = (a: JunctionArrow) => !!routeArrow && a.from === routeArrow.from && a.to === routeArrow.to && a.move === routeArrow.move;
  const lifted = (a: JunctionArrow) => (routeArrow ? isRoute(a) : !!highlight && a.move === highlight);
  const all = junctionArrows(roads, moves);
  // The route's way in and any sharing its dot (junctionWays): their other moves are faded.
  const routeWay = routeArrow ? (junctionWays(roads, all.map((a) => a.from)).find((w) => w.all.includes(routeArrow.from)) ?? null) : null;
  const arrows = all.sort(
    (a, b) => Number(lifted(a)) - Number(lifted(b)) || (a.level ?? 0) - (b.level ?? 0),
  );
  for (const arrow of arrows) {
    if (arrow.level === null) {
      // Not possible: a grey dashed line ending in a cross, no colour.
      const end = at(at([CX, CY], arrow.to, reach(arrow.move) - END_GAP), arrow.to + 90, OFFSET[arrow.move]);
      const k = 6;
      parts.push(
        `<g class="junction-arrow junction-arrow-${arrow.move} junction-arrow-impossible" data-from="${arrow.from}" display="none">` +
          `<path d="${arrow.d}" fill="none" stroke="#6b7280" stroke-width="3" stroke-dasharray="5 4" stroke-linecap="round"/>` +
          `<path d="M${fmt([end[0] - k, end[1] - k])} L${fmt([end[0] + k, end[1] + k])} M${fmt([end[0] + k, end[1] - k])} L${fmt([end[0] - k, end[1] + k])}" stroke="#ffffff" stroke-width="7" stroke-linecap="round"/>` +
          `<path d="M${fmt([end[0] - k, end[1] - k])} L${fmt([end[0] + k, end[1] + k])} M${fmt([end[0] + k, end[1] - k])} L${fmt([end[0] - k, end[1] + k])}" stroke="#b91c1c" stroke-width="3.5" stroke-linecap="round"/></g>`,
      );
      continue;
    }
    const bold = lifted(arrow);
    // Faded: the other moves from the route's own way in (another way in, tapped, shows in full), or without a route
    // every move but the highlighted one.
    const faded = !bold && (routeArrow ? !!routeWay?.all.includes(arrow.from) : !!highlight);
    const width = bold ? 7 : 5;
    const fill = ratedDotFill(arrow.level);
    const tip = head(arrow).map(fmt).join(" ");
    parts.push(
      `<g class="junction-arrow junction-arrow-${arrow.move}" data-from="${arrow.from}" display="none"${faded ? ' opacity="0.35"' : ""}>` +
        `<path d="${arrow.d}" fill="none" stroke="${CASING}" stroke-width="${width + 3}" stroke-linecap="round"/>` +
        `<path d="${arrow.d}" fill="none" stroke="${fill}" stroke-width="${width}" stroke-linecap="round"/>` +
        `<polygon points="${tip}" fill="${fill}" stroke="${CASING}" stroke-width="1.5" stroke-linejoin="round"/></g>`,
    );
  }
  parts.push(compassRose(W - 26, 28));
  return `<svg class="junction-diagram" viewBox="0 0 ${W} ${H}" aria-hidden="true" focusable="false">${parts.join("")}</svg>`;
}

/** Long words a street name shortens to, as a street sign does, so a name fits along its arm. */
const SHORT_WORDS: Record<string, string> = {
  Avenue: "Ave", Street: "St", Road: "Rd", Boulevard: "Blvd", Drive: "Dr", Parkway: "Pkwy", Place: "Pl", Court: "Ct",
  Lane: "Ln", Terrace: "Ter", Highway: "Hwy", Northwest: "NW", Northeast: "NE", Southwest: "SW", Southeast: "SE",
  North: "N", South: "S", East: "E", West: "W",
};

const DIRECTION_WORDS = new Set(["Northwest", "Northeast", "Southwest", "Southeast", "North", "South", "East", "West"]);

/** Only the street type and the quadrant at the end shorten, so "West Virginia Avenue" reads "West Virginia Ave". */
export function shortRoadName(name: string): string {
  const words = name.split(" ");
  let i = words.length - 1;
  while (i > 0 && DIRECTION_WORDS.has(words[i])) {
    words[i] = SHORT_WORDS[words[i]];
    i -= 1;
  }
  if (i > 0 && SHORT_WORDS[words[i]] && !DIRECTION_WORDS.has(words[i])) words[i] = SHORT_WORDS[words[i]];
  return words.join(" ");
}

const escapeXml = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

/**
 * Each road's name along one of its arms, out past the arrows, turned with the arm and kept upright, on a white halo
 * (the owner, 2026-12-09: "Make sure the road names are on it like before"). One label a name, on the arm furthest
 * from the compass rose.
 */
function roadNames(roads: readonly JunctionRoad[]): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const road of roads) {
    if (seen.has(road.name) || !road.arms.length) continue;
    seen.add(road.name);
    // The arm furthest from the compass rose in the top right corner.
    const arm = [...road.arms].sort((a, b) => apart(b, 45) - apart(a, 45))[0];
    const label = escapeXml(shortRoadName(road.name));
    // Beside the road, not on it, centred as far out along the arm as the drawing leaves room for the whole name.
    const [dx, dy] = dir(arm);
    const edge = Math.min(dx ? (dx > 0 ? W - CX : CX) / Math.abs(dx) : Infinity, dy ? (dy > 0 ? H - CY : CY) / Math.abs(dy) : Infinity);
    const width = road.path ? ROAD_WIDTH.path : road === roads[0] ? ROAD_WIDTH.main : ROAD_WIDTH.road;
    // A name longer than its arm has room for is set smaller, down to 10 px (our default; 8 was too small to read, a11y review).
    const room = edge - width - 6;
    const full = shortRoadName(road.name).length * 3.7;
    const size = Math.max(10, Math.min(11, (11 * room) / (2 * full)));
    const half = (full * size) / 11;
    const [x, y] = at(at([CX, CY], arm, Math.max(width, edge - half - 6)), arm + 90, width / 2 + 9);
    // Along the arm, read left to right.
    let angle = arm - 90;
    if (angle > 90) angle -= 180;
    if (angle < -90) angle += 180;
    out.push(
      `<text class="junction-road-name" x="${x.toFixed(1)}" y="${y.toFixed(1)}" transform="rotate(${angle.toFixed(0)} ${x.toFixed(1)} ${y.toFixed(1)})" ` +
        `text-anchor="middle" dominant-baseline="central" font-size="${size.toFixed(1)}" font-weight="700" fill="#16181d" ` +
        `stroke="#ffffff" stroke-width="3" paint-order="stroke">${label}</text>`,
    );
  }
  return out;
}

/** A small compass rose, north as the map is drawn (the owner, 2026-12-09: "Put a compass rose on the map"). */
function compassRose(x: number, y: number): string {
  const r = 13;
  const k = 3.5;
  const star = [
    [x, y - r], [x + k, y - k], [x + r, y], [x + k, y + k], [x, y + r], [x - k, y + k], [x - r, y], [x - k, y - k],
  ].map(([a, b]) => `${a} ${b}`).join(" ");
  const north = `${x - k} ${y - k} ${x} ${y - r} ${x + k} ${y - k} ${x} ${y}`;
  const letter = (s: string, lx: number, ly: number) =>
    `<text x="${lx}" y="${ly}" text-anchor="middle" dominant-baseline="central" font-size="${s === "N" ? 11 : 9}" font-weight="700" fill="#4b5260">${s}</text>`;
  return (
    `<g class="junction-compass"><circle cx="${x}" cy="${y}" r="${r + 9}" fill="#ffffff" fill-opacity="0.85"/>` +
    `<polygon points="${star}" fill="#ffffff" stroke="#4b5260" stroke-width="1.2" stroke-linejoin="round"/>` +
    `<polygon points="${north}" fill="#1c1917"/>` +
    letter("N", x, y - r - 5) + letter("E", x + r + 5, y) + letter("S", x, y + r + 5) + letter("W", x - r - 5, y) +
    `</g>`
  );
}

/**
 * The drawing with a dot at each way in: a tap on one shows only the arrows from it, another tap hides them again;
 * one at a time, so the drawing stays readable (the owner, 2026-12-09: "It's pretty busy"). The dots are buttons
 * named by the way the rider heads in, pressed or not.
 */
export function junctionDiagram(
  roads: readonly JunctionRoad[],
  moves: readonly RatedMove[],
  highlight?: RatedMove["move"] | null,
  route?: RouteArms | null,
): HTMLDivElement {
  const figure = document.createElement("div");
  figure.className = "junction-diagram-box";
  const arrows = junctionArrows(roads, moves);
  // At a T the route's `cross` is drawn as the left (readMoves).
  const lit = highlight === "cross" && crossIsLeft(roads, moves) ? "left" : highlight;
  // On a route (the owner, 2026-12-09: "A route drawn would show that manuver and starting point like before"): its
  // own way in is picked, and the arrow it rides from there drawn bold, the rest from that way faded.
  const routeFrom = route ? nearestWay(arrows.map((a) => a.from), route.from) : null;
  const routeArrow =
    route && routeFrom !== null
      ? (arrows.filter((a) => a.from === routeFrom && apart(a.to, route.to) <= ROUTE_MATCH_DEG).sort((a, b) => apart(a.to, route.to) - apart(b.to, route.to))[0] ?? null)
      : null;
  figure.innerHTML = junctionDiagramSvg(roads, moves, routeFrom !== null ? null : lit, routeArrow);
  const groups = [...figure.querySelectorAll<SVGGElement>(".junction-arrow")];
  const ways = junctionWays(roads, arrows.map((arrow) => arrow.from));
  const wayOf = (from: number) => ways.find((way) => way.all.includes(from)) ?? null;
  const buttons: HTMLButtonElement[] = [];
  const show = (from: number | null) => {
    const way = from === null ? null : wayOf(from);
    for (const group of groups) group.setAttribute("display", way && way.all.map(String).includes(group.dataset.from ?? "") ? "inline" : "none");
    for (const button of buttons) button.setAttribute("aria-pressed", String(!!way && button.dataset.from === String(way.from)));
  };
  for (const { from, all } of ways) {
    const [x, y] = wayDot(from);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "junction-way";
    button.dataset.from = String(from);
    button.style.left = `${((x / W) * 100).toFixed(2)}%`;
    button.style.top = `${((y / H) * 100).toFixed(2)}%`;
    // The drawing is hidden from screen readers, so the button says what it shows: the moves from this way in. Ways in
    // close together share one dot (junctionWays): each says its own heading, road and moves, "; " between them.
    const main = busiestRoad(roads);
    const words = (move: RatedMove["move"]) => (main ? movementWords(move, main) : t(RATED_MOVE_WORDS[move]));
    const said = (way: number) => {
      const name = roads.find((road) => road.arms.some((arm) => apart(arm, way) < 1))?.name;
      const heading = name ? `${headingWords(way)}, ${name}` : headingWords(way);
      const shown = [
        ...new Set(
          arrows
            .filter((arrow) => arrow.from === way)
            .map((arrow) =>
              arrow.level === null
                ? t("{move}: not possible here", { move: words(arrow.move) })
                : `${words(arrow.move)} ${ratedLevelText(arrow.level)}`,
            ),
        ),
      ];
      return shown.length ? `${heading}: ${shown.join(", ")}` : heading;
    };
    button.setAttribute("aria-label", (all.length > 1 ? all : [from]).map(said).join("; "));
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => show(button.getAttribute("aria-pressed") === "true" ? null : from));
    buttons.push(button);
  }
  const group = document.createElement("div");
  group.className = "junction-ways";
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", ONE_RATING_NOTE);
  group.append(...buttons);
  figure.append(group);
  // On a route, its own way in; else, with a movement to show, the first way in it can be made from.
  // With neither, the way in of the hardest movement, so the drawing never opens bare (simplicity review, v0.37.0).
  const hardest = arrows.filter((a) => a.level !== null).sort((a, b) => (b.level ?? 0) - (a.level ?? 0))[0]?.from ?? null;
  const highlighted = lit ? (arrows.find((a) => a.move === lit && a.level !== null)?.from ?? null) : null;
  const first = routeFrom ?? highlighted ?? hardest;
  if (first !== null) show(first);
  return figure;
}

// --- the facts ----------------------------------------------------------------------------------------------------

/** The control in a few words, as the card's line under its title says it. */
const CONTROL_WORDS: Record<JunctionControl, () => string> = {
  signal: () => t("Traffic signal"),
  all_way_stop: () => t("All-way stop"),
  stop: () => t("Stop sign"),
  yield: () => t("Yield sign"),
  crosswalk: () => t("Crosswalk, no signal or sign"),
  none: () => t("No signal or sign"),
};

/**
 * The card's one line of control, right under its title (the owner, 2026-12-11: "intersections should list if it's
 * all way stop, signalled, give way, etc."): "Traffic signal", "All-way stop". Where nothing is mapped the raters took
 * it as having no signal or sign, so that line is marked estimated, as "What the rating rests on" marks it.
 */
export function junctionControlLine(control: JunctionControl): HTMLParagraphElement {
  const line = document.createElement("p");
  line.className = "junction-control";
  line.textContent = (CONTROL_WORDS[control] ?? CONTROL_WORDS.none)();
  if (!(control in CONTROL_WORDS) || control === "none") {
    const est = document.createElement("span");
    est.className = "road-facts-estimated";
    est.textContent = t("estimated");
    line.append(" ", est);
  }
  return line;
}

/** Put the control line under the card's title, or in place of the one there. */
function setControlLine(body: HTMLElement, control: JunctionControl): void {
  const line = junctionControlLine(control);
  const had = body.querySelector(".junction-control");
  if (had) had.replaceWith(line);
  else if (body.firstElementChild) body.firstElementChild.after(line);
  else body.prepend(line);
}

function factRow(fact: RoadFact, uid: string): HTMLLIElement {
  const row = document.createElement("li");
  row.className = `road-facts-row road-facts-row-${fact.kind}`;
  const mark = document.createElement("span");
  mark.className = fact.kind === "record" ? "road-facts-mark road-facts-mark-on" : "road-facts-mark";
  mark.setAttribute("aria-hidden", "true");
  const text = document.createElement("span");
  text.className = "road-facts-text";
  const words = document.createElement("span");
  words.lang = "en";
  const label = document.createElement("span");
  label.className = "road-info-label";
  label.textContent = `${fact.label}:`;
  const value = document.createElement("span");
  value.className = "road-facts-value";
  value.textContent = fact.value;
  words.append(label, " ", value);
  text.append(words);
  if (fact.kind === "estimated") {
    const est = document.createElement("span");
    est.className = "road-facts-estimated";
    est.textContent = FACT_KIND_WORDS.estimated;
    text.append(" ", est);
  } else {
    const said = document.createElement("span");
    said.className = "visually-hidden";
    said.textContent = `, ${FACT_KIND_WORDS.record}`;
    text.append(said);
  }
  const source = factSourceLine(fact);
  if (source) {
    const line = document.createElement("span");
    line.className = "road-facts-source";
    line.lang = "en";
    const pause = document.createElement("span");
    pause.className = "visually-hidden";
    pause.textContent = ", ";
    line.append(pause, source);
    text.append(line);
  }
  row.append(mark, text);
  if (fact.detail) {
    const noteId = `${uid}-${fact.id}`;
    const note = document.createElement("span");
    note.className = "road-facts-detail";
    note.id = noteId;
    note.lang = "en";
    note.textContent = fact.detail;
    note.hidden = true;
    text.append(note);
    const info = document.createElement("button");
    info.type = "button";
    info.className = "road-facts-info";
    info.textContent = "i";
    info.setAttribute("aria-label", factInfoLabel(fact));
    info.setAttribute("aria-expanded", "false");
    info.setAttribute("aria-controls", noteId);
    info.addEventListener("click", () => {
      note.hidden = !note.hidden;
      info.setAttribute("aria-expanded", String(!note.hidden));
    });
    row.append(info);
  }
  return row;
}

let uidCount = 0;

/** The closed "What the rating rests on": the evidence line, the control, each road's facts, what was assumed. */
export function junctionFactsSection(facts: JunctionFacts): HTMLDetailsElement {
  const uid = `jf${(uidCount += 1)}`;
  const details = document.createElement("details");
  details.className = "junction-facts road-facts";
  const summary = document.createElement("summary");
  const heading = document.createElement("span");
  heading.className = "junction-facts-heading";
  heading.textContent = FACTS_HEADING;
  summary.append(heading);
  if (facts.evidence) {
    const line = document.createElement("span");
    line.className = `road-facts-evidence road-facts-evidence-${facts.evidence.strength}`;
    const marks = document.createElement("span");
    marks.className = "road-facts-marks";
    marks.setAttribute("aria-hidden", "true");
    for (const on of evidenceMarks(facts.evidence)) {
      const mark = document.createElement("span");
      mark.className = on ? "road-facts-mark road-facts-mark-on" : "road-facts-mark";
      marks.append(mark);
    }
    const words = document.createElement("span");
    words.lang = "en";
    words.textContent = facts.evidence.words;
    line.append(marks, words);
    summary.append(line);
  }
  details.append(summary);
  const lists: HTMLElement[] = [];
  if (facts.control) {
    const list = document.createElement("ul");
    list.className = "road-facts-list";
    list.append(factRow(facts.control, uid));
    lists.push(list);
  }
  facts.roads.forEach((road, n) => {
    const block = document.createElement("div");
    block.className = "junction-facts-road";
    const name = document.createElement("p");
    name.className = "junction-facts-road-name";
    name.lang = "en";
    name.textContent = `${road.name} · ${road.level}`;
    block.append(name);
    if (road.facts.length) {
      const list = document.createElement("ul");
      list.className = "road-facts-list";
      list.setAttribute("aria-label", road.name);
      for (const fact of road.facts) list.append(factRow(fact, `${uid}-${n}`));
      block.append(list);
    }
    lists.push(block);
  });
  const once = document.createElement("p");
  once.className = "hint";
  once.textContent = HARDEST_APPROACH_NOTE;
  const assumed = document.createElement("p");
  assumed.className = "hint";
  assumed.lang = "en";
  assumed.textContent = facts.assumed;
  details.append(once, ...lists, assumed);
  return details;
}

/**
 * Each movement named by the road it is rated against, the busiest one here (the owner, 2026-12-11: "crossing vs
 * riding along isn't clear"): "Straight across Rhode Island Ave NE".
 */
export function movementWords(move: RatedMove["move"], road: string): string {
  if (move === "cross") return t("Straight across {road}", { road });
  if (move === "left") return t("Left turn onto or off {road}", { road });
  return t("Straight on along {road}", { road });
}

/** The busiest road's short name, where it has one: the movements are rated against it. */
function busiestRoad(roads: readonly JunctionRoad[]): string | null {
  const main = roads[0];
  return main && !main.path && main.name && !/^Unnamed /.test(main.name) ? shortRoadName(main.name) : null;
}

/**
 * Ask what the card's junction rests on and add the drawing under its title and the facts at its end. Nothing is
 * added where none could be read: the card stays as it was. `highlight` is the route's own movement there.
 */
export async function attachJunctionFacts(
  body: HTMLElement,
  spot: { lon: number; lat: number; control?: JunctionControl },
  moves: readonly RatedMove[],
  highlight?: RatedMove["move"] | null,
  signal?: AbortSignal,
  fetcher?: Fetcher,
  route?: RouteArms | null,
): Promise<boolean> {
  // The control line under the title at once, from the map's row, before the facts are asked.
  if (spot.control) setControlLine(body, spot.control);
  const facts = await loadJunctionFacts(spot.lon, spot.lat, signal, fetcher);
  if (!facts || signal?.aborted) return false;
  // Then from the facts: added where the card had none (a route's own junction), made an all-way stop where the router
  // says every approach stops.
  if (facts.control_key) setControlLine(body, facts.control_key);
  if (facts.roads.some((road) => road.arms.length)) {
    const figure = junctionDiagram(facts.roads, moves, highlight, route);
    // The drawing says each movement's colour, so the dot's colour note gives way to how it is rated.
    body.querySelector(".rated-dot-hint")?.remove();
    const note = document.createElement("p");
    note.className = "hint";
    note.textContent = ONE_RATING_NOTE;
    // The ways-in group already carries this sentence as its name: read once, not twice.
    note.setAttribute("aria-hidden", "true");
    // Under the title and its control line.
    const above = body.querySelector(".junction-control") ?? body.firstElementChild;
    if (above) above.after(figure);
    else body.prepend(figure);
    const list = body.querySelector(".junction-card-moves");
    const main = busiestRoad(facts.roads);
    // The list's rows, one a movement in the raters' order, named by the road instead of "Crossing" and the like.
    // At a T, a rated `cross` is named as the left (readMoves).
    const read = readMoves(facts.roads, moves);
    if (list && main) {
      [...list.children].forEach((row, i) => {
        const move = moves[i]?.move;
        const plain = move ? t(RATED_MOVE_WORDS[move]) : "";
        if (move && row.textContent?.startsWith(plain)) row.textContent = movementWords(read[i].move, main) + row.textContent.slice(plain.length);
      });
    }
    // Each movement that cannot be made from any way in (a one-way's wrong way), said in the list too.
    const all = shapeArrows(facts.roads, moves);
    const shapes = new Set(all.filter((a) => a.level === null && all.every((b) => b.move !== a.move || b.level === null)).map((a) => a.move));
    if (list) {
      for (const move of ["cross", "left", "along"] as const) {
        if (!shapes.has(move)) continue;
        const row = document.createElement("li");
        row.className = "junction-card-impossible";
        row.textContent = t("{move}: not possible here", { move: main ? movementWords(move, main) : t(RATED_MOVE_WORDS[move]) });
        list.append(row);
      }
    }
    (list ?? figure).after(note);
  }
  body.append(junctionFactsSection(facts));
  return true;
}
