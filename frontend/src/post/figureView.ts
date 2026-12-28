/**
 * A Network and advocacy post's figures drawn live from their data (core/network_posts.py `_figure`, `clean_view`; the
 * owner, 2026-12-22: "Can these images be made interactive as well, with the option to keep and see the static
 * image?"). A figure that names one of the post's data files and a view of it gets an Image / Interactive switch: the
 * live view shows by default once it is drawn, and the picture, which is all a reader without script sees, is the
 * Image choice. A tap or click (or Enter on a bar) puts the numbers in the line under the view; a map's numbers are
 * also in a folded Numbers list under it, for the keyboard and a screen reader.
 *
 *   areas   GeoJSON polygons colored by a numeric property in bins, on the site's base map (figureMap.ts)
 *   points  GeoJSON points as dots colored the same way, sized by another property
 *   bars    grouped horizontal bars from a CSV or JSON table, in plain SVG
 *
 * Maps load MapLibre only when a figure needs one, and each is drawn when it comes near the screen. Without WebGL, or
 * when the data does not load, the figure stays the picture it was.
 */
// The app's stylesheet too, whose colors and fonts this page is drawn with.
import "../styles.css";
import "../fonts/fonts.css";

export interface BinnedView {
  kind: "areas" | "points";
  name: string;
  value: string;
  bins: number[];
  colors: string[];
  labels?: string[];
  extra?: string[];
  unit?: string;
  size?: string;
}

export interface BarsView {
  kind: "bars";
  category: string;
  series: { key: string; label: string; color: string }[];
  unit?: string;
}

export type FigureView = BinnedView | BarsView;

export interface FigureData {
  view: FigureView;
  data: string;
}

type Properties = Record<string, unknown>;

export interface GeoFeature {
  type: "Feature";
  properties: Properties | null;
  geometry: { type: string; coordinates: unknown } | null;
}

export interface GeoCollection {
  type: "FeatureCollection";
  features: GeoFeature[];
}

/** Draws a map figure into `host`: what figureMap.ts does, passed in so this module needs no map library. */
export type DrawMap = (host: HTMLElement, data: GeoCollection, view: BinnedView, show: (text: string) => void) => { resize(): void };

const NO_VALUE = "#9ca3af";
const PROMPT: Record<FigureView["kind"], string> = {
  areas: "Tap an area for its numbers.",
  points: "Tap a dot for its numbers.",
  bars: "Tap a bar for its numbers.",
};

export function asNumber(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string" || !value.trim()) return null;
  const n = Number(value.replace(/,/g, ""));
  return Number.isFinite(n) ? n : null;
}

export function formatNumber(n: number): string {
  return n.toLocaleString("en-US", { maximumFractionDigits: Math.abs(n) < 10 ? 2 : 1 });
}

/** The color of the last bin whose lower edge `value` reaches; below the first, the first's; no number, grey. */
export function colorFor(value: unknown, bins: readonly number[], colors: readonly string[]): string {
  const n = asNumber(value);
  if (n === null) return NO_VALUE;
  let at = 0;
  bins.forEach((edge, i) => {
    if (n >= edge) at = i;
  });
  return colors[at] ?? NO_VALUE;
}

/** The legend's rows: the view's own words, else each bin's range ("1–2", the last "3+"). */
export function legendItems(view: BinnedView): { color: string; label: string }[] {
  const unit = view.unit ? ` ${view.unit}` : "";
  return view.bins.map((edge, i) => {
    const next = view.bins[i + 1];
    const label = view.labels?.[i] ?? (next === undefined ? `${formatNumber(edge)}+${unit}` : `${formatNumber(edge)}–${formatNumber(next)}${unit}`);
    return { color: view.colors[i], label };
  });
}

function shownValue(value: unknown, unit = ""): string {
  const n = asNumber(value);
  const text = n === null ? (value === null || value === undefined || value === "" ? "no data" : String(value)) : formatNumber(n);
  return unit && n !== null ? `${text} ${unit}` : text;
}

/** What a tap on an area or dot says: its name, then its value and each extra property, as "Ward 1 · stress: 3". */
export function readout(props: Properties | null, view: BinnedView): string {
  const p = props ?? {};
  const name = p[view.name];
  const parts = [name === undefined || name === null || name === "" ? "(no name)" : String(name), `${view.value}: ${shownValue(p[view.value], view.unit)}`];
  if (view.size && view.size !== view.value) parts.push(`${view.size}: ${shownValue(p[view.size])}`);
  for (const key of view.extra ?? []) if (key in p) parts.push(`${key}: ${shownValue(p[key])}`);
  return parts.join(" · ");
}

/** A dot's radius in px, smallest to largest by its size property: our default. */
const DOT_MIN = 5;
const DOT_MAX = 18;

/** A map figure's features (figureMap.ts) with what draws each (its color, a dot's radius by the square root of its size) and their index. */
export function paintedFeatures(data: GeoCollection, view: BinnedView): GeoCollection {
  // Features with no geometry go first, so each size (and index) is its own drawn feature's.
  const drawn = data.features.filter((f) => f.geometry);
  const sizes = view.size ? drawn.map((f) => Math.max(0, asNumber(f.properties?.[view.size!]) ?? 0)) : [];
  const top = Math.max(0, ...sizes);
  return {
    type: "FeatureCollection",
    features: drawn.map((f, i) => ({
      ...f,
      properties: {
        ...(f.properties ?? {}),
        __i: i,
        __color: colorFor(f.properties?.[view.value], view.bins, view.colors),
        __r: view.size && top > 0 ? DOT_MIN + (DOT_MAX - DOT_MIN) * Math.sqrt(sizes[i] / top) : 8,
      },
    })),
  };
}

/** A CSV document as rows keyed by its header row's names. Quoted fields may hold commas, quotes ("") and new lines. */
export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  const src = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (quoted) {
      if (c === '"' && src[i + 1] === '"') {
        field += '"';
        i++;
      } else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && src[i + 1] === "\n") i++;
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else field += c;
  }
  if (field || row.length) {
    row.push(field);
    rows.push(row);
  }
  const [head, ...body] = rows.filter((r) => r.some((cell) => cell.trim()));
  if (!head) return [];
  const names = head.map((h) => h.trim());
  return body.map((cells) => Object.fromEntries(names.map((name, i) => [name, (cells[i] ?? "").trim()])));
}

export interface BarRow {
  category: string;
  values: (number | null)[];
}

/** A bar chart's rows from its file's text: a CSV with a header row, or JSON, a list of objects. */
export function barRows(text: string, fileName: string, view: BarsView): BarRow[] {
  let rows: Properties[];
  if (fileName.endsWith(".csv")) rows = parseCsv(text);
  else {
    const parsed: unknown = JSON.parse(text);
    rows = Array.isArray(parsed) ? parsed.filter((r): r is Properties => typeof r === "object" && r !== null) : [];
  }
  return rows
    .filter((r) => r[view.category] !== undefined && r[view.category] !== null && String(r[view.category]).trim() !== "")
    .map((r) => ({ category: String(r[view.category]), values: view.series.map((s) => asNumber(r[s.key])) }));
}

/** What a tap on a bar's row says: "Florida Ave NW · Before: 12 · After: 30". */
export function barReadout(row: BarRow, view: BarsView): string {
  return [row.category, ...view.series.map((s, i) => `${s.label}: ${shownValue(row.values[i], view.unit)}`)].join(" · ");
}

const SVG = "http://www.w3.org/2000/svg";
/** The chart's narrowest width in px: below it the bars are drawn at this width and scaled down. */
const MIN_WIDTH = 300;
const LABEL_H = 22;
const BAR_H = 16;
const BAR_GAP = 3;
const ROW_GAP = 12;
const VALUE_W = 72;

function svg<K extends keyof SVGElementTagNameMap>(doc: Document, tag: K, attrs: Record<string, string | number>): SVGElementTagNameMap[K] {
  const el = doc.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
  return el;
}

/** Grouped horizontal bars, each category's name above its bars so a phone's width is the bars'. The drawing is as
 * wide as `host` (at least MIN_WIDTH), so its text stays its own size on a phone, and is drawn again when that width
 * changes. Each category is one stop for the keyboard, named with its numbers; a tap anywhere on its row, Enter or
 * Space puts them in the line under the chart (not focus or hover, which would announce them twice). */
export function drawBars(doc: Document, host: HTMLElement, rows: readonly BarRow[], view: BarsView, show: (text: string) => void): void {
  const top = Math.max(0, ...rows.flatMap((r) => r.values.map((v) => v ?? 0)));
  const rowH = LABEL_H + view.series.length * (BAR_H + BAR_GAP) + ROW_GAP;
  let chosen = -1;
  let drawnWidth = 0;
  const draw = () => {
    // Put away (the Image choice), the box has no width: keep the last drawing.
    if (drawnWidth && !host.clientWidth) return;
    const width = Math.max(MIN_WIDTH, Math.round(host.clientWidth || 0));
    if (width === drawnWidth) return;
    drawnWidth = width;
    const focused = [...host.querySelectorAll(".bar")].indexOf(doc.activeElement as Element);
    const scale = top > 0 ? (width - VALUE_W) / top : 0;
    const chart = svg(doc, "svg", { viewBox: `0 0 ${width} ${Math.max(rowH * rows.length, 1)}`, role: "group" });
    const groups = rows.map((row, r) => {
      const y0 = r * rowH;
      const words = barReadout(row, view);
      const group = svg(doc, "g", { class: r === chosen ? "bar on" : "bar", tabindex: 0, role: "button", "aria-label": words });
      // The whole row, blank space too, is the tap target.
      group.append(svg(doc, "rect", { class: "hit", x: 0, y: y0, width, height: rowH, fill: "#000", "fill-opacity": 0 }));
      const name = svg(doc, "text", { x: 0, y: y0 + 16, "font-size": 15, "font-weight": 700 });
      name.textContent = row.category;
      group.append(name);
      view.series.forEach((s, i) => {
        const v = row.values[i];
        const y = y0 + LABEL_H + i * (BAR_H + BAR_GAP);
        const w = Math.max(v && v > 0 ? v * scale : 0, v ? 2 : 0);
        group.append(svg(doc, "rect", { x: 0, y, width: w, height: BAR_H, rx: 2, fill: s.color }));
        const label = svg(doc, "text", { x: w + 6, y: y + BAR_H - 3, "font-size": 13 });
        label.textContent = v === null ? "–" : formatNumber(v);
        group.append(label);
      });
      const choose = () => {
        chart.querySelectorAll(".bar.on").forEach((el) => el.classList.remove("on"));
        group.classList.add("on");
        chosen = r;
        show(words);
      };
      group.addEventListener("click", choose);
      group.addEventListener("keydown", (event) => {
        if ((event as KeyboardEvent).key === "Enter" || (event as KeyboardEvent).key === " ") {
          event.preventDefault();
          choose();
        }
      });
      chart.append(group);
      return group;
    });
    host.replaceChildren(chart);
    if (focused >= 0) groups[focused]?.focus();
  };
  draw();
  const Resize = (doc.defaultView as (Window & typeof globalThis) | null)?.ResizeObserver;
  if (Resize) new Resize(() => draw()).observe(host);
}

/** A map's numbers as a folded list, one row an area or dot (the readout a tap shows), for the keyboard and a
 * screen reader: a tap on the map is all the map itself gives them. */
function numbersList(doc: Document, data: GeoCollection, view: BinnedView): HTMLElement {
  const details = doc.createElement("details");
  details.className = "figure-numbers";
  const summary = doc.createElement("summary");
  summary.textContent = "Numbers";
  const list = doc.createElement("ul");
  for (const feature of data.features) {
    if (!feature.geometry) continue;
    const li = doc.createElement("li");
    li.textContent = readout(feature.properties, view);
    list.append(li);
  }
  details.append(summary, list);
  return details;
}

function legend(doc: Document, items: { color: string; label: string }[]): HTMLElement {
  const list = doc.createElement("ul");
  list.className = "figure-legend";
  for (const item of items) {
    const li = doc.createElement("li");
    const swatch = doc.createElement("span");
    swatch.className = "swatch";
    swatch.style.background = item.color;
    swatch.setAttribute("aria-hidden", "true");
    li.append(swatch, item.label);
    list.append(li);
  }
  return list;
}

/** The page's view data for a figure (`json_script`), or null when it is missing or broken. */
export function readFigure(figure: HTMLElement): FigureData | null {
  const id = figure.dataset.view;
  const text = id ? figure.ownerDocument.getElementById(id)?.textContent : null;
  if (!text) return null;
  try {
    const parsed = JSON.parse(text) as FigureData;
    return parsed && typeof parsed.data === "string" && parsed.view && typeof parsed.view.kind === "string" ? parsed : null;
  } catch {
    return null;
  }
}

async function loadText(url: string): Promise<string> {
  const response = await fetch(url, { credentials: "same-origin" });
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response.text();
}

function asCollection(text: string): GeoCollection | null {
  const parsed = JSON.parse(text) as GeoCollection;
  return parsed && parsed.type === "FeatureCollection" && Array.isArray(parsed.features) ? parsed : null;
}

export interface FigureOptions {
  load?: (url: string) => Promise<string>;
  drawMap?: () => Promise<DrawMap>;
}

/**
 * Draws a figure's live view and turns its switch on: true once drawn, false (the picture stays, the switch hidden)
 * when its data does not load or cannot be drawn.
 */
export async function enhanceFigure(figure: HTMLElement, options: FigureOptions = {}): Promise<boolean> {
  const spec = readFigure(figure);
  const host = figure.querySelector<HTMLElement>(".figure-view");
  const switcher = figure.querySelector<HTMLElement>(".view-switch");
  const img = figure.querySelector("img");
  const picture = img?.closest<HTMLElement>("a");
  if (!spec || !host || !switcher || !picture) return false;
  const doc = figure.ownerDocument;
  const { view } = spec;
  const tip = doc.createElement("p");
  tip.className = "figure-tip";
  tip.setAttribute("aria-live", "polite");
  tip.textContent = PROMPT[view.kind] ?? "";
  const show = (text: string) => (tip.textContent = text);
  let resize = () => {};
  try {
    const text = await (options.load ?? loadText)(spec.data);
    host.hidden = false;
    if (view.kind === "bars") {
      const rows = barRows(text, spec.data, view);
      if (rows.length === 0) throw new Error("no rows");
      const box = doc.createElement("div");
      box.className = "figure-bars";
      box.setAttribute("role", "group");
      box.setAttribute("aria-label", img?.alt ?? "");
      // On the page before it is drawn, so the chart takes the box's width.
      host.append(legend(doc, view.series.map((s) => ({ color: s.color, label: s.label }))), box, tip);
      drawBars(doc, box, rows, view, show);
    } else if (view.kind === "areas" || view.kind === "points") {
      const data = asCollection(text);
      if (!data || data.features.length === 0) throw new Error("no features");
      const box = doc.createElement("div");
      box.className = "figure-map";
      // A group, not an image: it holds the map's own buttons (zoom, credits).
      box.setAttribute("role", "group");
      box.setAttribute("aria-label", img?.alt ?? "");
      host.append(box, legend(doc, legendItems(view)), tip, numbersList(doc, data, view));
      const draw = await (options.drawMap ?? (() => import("./figureMap.ts").then((m) => m.drawMap)))();
      resize = draw(box, data, view, show).resize;
    } else throw new Error("unknown view");
  } catch {
    host.replaceChildren();
    host.hidden = true;
    return false;
  }
  const [live, still] = [...switcher.querySelectorAll<HTMLButtonElement>("button")];
  const choose = (showLive: boolean) => {
    host.hidden = !showLive;
    picture.hidden = showLive;
    live.setAttribute("aria-pressed", String(showLive));
    still.setAttribute("aria-pressed", String(!showLive));
    if (showLive) resize();
  };
  live.addEventListener("click", () => choose(true));
  still.addEventListener("click", () => choose(false));
  choose(true);
  switcher.hidden = false;
  return true;
}

/** Each live figure on the page, drawn as it comes near the screen (all at once where that cannot be watched). */
export function start(doc: Document = document): void {
  const figures = [...doc.querySelectorAll<HTMLElement>("figure.live[data-view]")];
  if (figures.length === 0) return;
  const Observer = (doc.defaultView as (Window & typeof globalThis) | null)?.IntersectionObserver;
  if (!Observer) {
    for (const figure of figures) void enhanceFigure(figure);
    return;
  }
  const watch = new Observer(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        watch.unobserve(entry.target);
        void enhanceFigure(entry.target as HTMLElement);
      }
    },
    { rootMargin: "400px 0px" },
  );
  for (const figure of figures) watch.observe(figure);
}
