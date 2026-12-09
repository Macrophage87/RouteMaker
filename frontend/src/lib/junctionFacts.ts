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
import { ratedDotFill } from "./ratedDot.ts";
import { t } from "./i18n.ts";

export interface JunctionRoad {
  name: string;
  level: string;
  step: number;
  path: boolean;
  facts: RoadFact[];
  /** The directions it leaves the junction by, degrees from north. */
  arms: number[];
}

export interface JunctionFacts {
  found: boolean;
  control: RoadFact | null;
  roads: JunctionRoad[];
  evidence: RoadEvidence | null;
  assumed: string;
  rated?: string | null;
}

export const FACTS_HEADING = t("What the rating rests on");
export const ONE_RATING_NOTE = t("Each movement is rated once, for its hardest approach.");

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

export interface JunctionArrow {
  move: RatedMove["move"];
  level: number;
  /** The way in and the way out, degrees from north (the arms'). */
  from: number;
  to: number;
  /** The SVG path of its shaft. */
  d: string;
}

const reach = (move: RatedMove["move"]) => (move === "left" ? TURN_R : ARROW_R);

function arrowPath(move: RatedMove["move"], from: number, to: number): string {
  const o = OFFSET[move];
  const r = reach(move);
  const centre: Point = [CX, CY];
  // In on the right of the way in (heading from+180, right is from-90); out on the right of the way out.
  const start = at(at(centre, from, r), from - 90, o);
  const end = at(at(centre, to, r - 10), to + 90, o);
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
 * Each rated movement from every approach where it can be made: riding along the busiest road from each of its arms
 * straight on; crossing it from each quieter arm straight over to the opposite arm (none at a T);
 * a left from each quieter arm onto it and from each of its arms off it, where an arm lies to the left.
 */
export function junctionArrows(roads: readonly JunctionRoad[], moves: readonly RatedMove[]): JunctionArrow[] {
  const { main, quiet } = junctionArms(roads);
  const level = (name: RatedMove["move"]) => moves.find((m) => m.move === name)?.level;
  const out: JunctionArrow[] = [];
  const add = (move: RatedMove["move"], from: number, to: number) => {
    const l = level(move);
    if (l !== undefined) out.push({ move, level: l, from, to, d: arrowPath(move, from, to) });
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
  const base = at(at([CX, CY], arrow.to, reach(arrow.move) - 10), arrow.to + 90, o);
  const tip = at(base, arrow.to, 11);
  return [tip, at(base, arrow.to + 90, 7), at(base, arrow.to - 90, 7)];
}

const CASING = "#1c1917";

/**
 * The drawing as SVG markup: the roads, then the arrows, the easiest first so the hardest lies on top; with
 * `highlight` (the route's own movement), that movement's arrows on top and bold, the rest faded.
 */
export function junctionDiagramSvg(roads: readonly JunctionRoad[], moves: readonly RatedMove[], highlight?: RatedMove["move"] | null): string {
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
  const arrows = junctionArrows(roads, moves).sort(
    (a, b) => Number(a.move === highlight) - Number(b.move === highlight) || a.level - b.level,
  );
  for (const arrow of arrows) {
    const bold = highlight ? arrow.move === highlight : false;
    const faded = highlight ? !bold : false;
    const width = bold ? 7 : 5;
    const fill = ratedDotFill(arrow.level);
    const tip = head(arrow).map(fmt).join(" ");
    parts.push(
      `<g class="junction-arrow junction-arrow-${arrow.move}"${faded ? ' opacity="0.35"' : ""}>` +
        `<path d="${arrow.d}" fill="none" stroke="${CASING}" stroke-width="${width + 3}" stroke-linecap="round"/>` +
        `<path d="${arrow.d}" fill="none" stroke="${fill}" stroke-width="${width}" stroke-linecap="round"/>` +
        `<polygon points="${tip}" fill="${fill}" stroke="${CASING}" stroke-width="1.5" stroke-linejoin="round"/></g>`,
    );
  }
  // North, as the map is drawn.
  parts.push(`<text x="${W - 12}" y="18" text-anchor="middle" font-size="12" font-weight="700" fill="#4b5260">N</text>`);
  parts.push(`<path d="M${W - 12} 22 l-4 8 h8 z" fill="#4b5260"/>`);
  return `<svg class="junction-diagram" viewBox="0 0 ${W} ${H}" aria-hidden="true" focusable="false">${parts.join("")}</svg>`;
}

// --- the facts ----------------------------------------------------------------------------------------------------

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
  const assumed = document.createElement("p");
  assumed.className = "hint";
  assumed.lang = "en";
  assumed.textContent = facts.assumed;
  details.append(...lists, assumed);
  return details;
}

/**
 * Ask what the card's junction rests on and add the drawing under its title and the facts at its end. Nothing is
 * added where none could be read: the card stays as it was. `highlight` is the route's own movement there.
 */
export async function attachJunctionFacts(
  body: HTMLElement,
  spot: { lon: number; lat: number },
  moves: readonly RatedMove[],
  highlight?: RatedMove["move"] | null,
  signal?: AbortSignal,
  fetcher?: Fetcher,
): Promise<boolean> {
  const facts = await loadJunctionFacts(spot.lon, spot.lat, signal, fetcher);
  if (!facts || signal?.aborted) return false;
  if (facts.roads.some((road) => road.arms.length)) {
    const figure = document.createElement("div");
    figure.className = "junction-diagram-box";
    figure.innerHTML = junctionDiagramSvg(facts.roads, moves, highlight);
    // The drawing says each movement's colour, so the dot's colour note gives way to how it is rated.
    body.querySelector(".rated-dot-hint")?.remove();
    const note = document.createElement("p");
    note.className = "hint";
    note.textContent = ONE_RATING_NOTE;
    const title = body.firstElementChild;
    if (title) title.after(figure);
    else body.prepend(figure);
    const list = body.querySelector(".junction-card-moves");
    (list ?? figure).after(note);
  }
  body.append(junctionFactsSection(facts));
  return true;
}
