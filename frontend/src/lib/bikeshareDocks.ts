/**
 * Bikeshare docks and free e-bikes on the map (v0.7.0, "Bikeshare docks on the map"). The owner, 2026-10-13:
 * "If someone is on a bikeshare mode, show bikeshare docks (and free ebikes) on the map. The docks should show
 * with emojis a bike for regular, some sort of electric symbol for ebike, and the number of empty slots." And:
 * "Allow the other ebike services to also show up on the map, but only show cabi by default."
 *
 * Shown whenever its switch in Layers is on. The owner, 2026-10-17: "they only matter for rideshare modes and
 * should be turned off by default outside of it." So the switch is on by default in the Bikeshare, Bikeshare +
 * Transit and Rebalance ride types and off by default in the others, each choice kept on the device apart. From
 * GET /api/bikeshare/docks for the map's view (core.micromobility), about every minute while the page is in
 * front. Below zoom 12 each service is one label: name, stations, bikes (GET /api/bikeshare/systems). From 12 to 14 the docks are count bubbles and free e-bikes are hidden; from 14 each dock is labelled
 * 🚲 5 ⚡ 2 🅿️ 3 (classic bikes, e-bikes, open docks; 0 is shown as 0). The three signs are drawn here as small
 * images (a map label cannot draw colour emoji), so they look the same on every phone. A closed dock is grey,
 * labelled "Closed". Labels that would collide are left out by the map, not crowded.
 *
 * Free e-bikes: a ⚡ in the operator's colour with its initial beside it, so colour is never the only cue. The
 * services are Capital Bikeshare and, with its defaults, Pittsburgh's POGOH (v0.45.0), and from v0.53.0 every other
 * city's in KNOWN_OPERATORS, so the Layers sheet's bikeshare section keeps its one switch for them all
 * (lib/bikeshareSection.ts; a service with other defaults would get a switch of its own there). Lime and Veo were
 * left out (the owner 2026-10-15: neither has usable terms; docs/SOURCES.md). Each dock's dot and count bubble is
 * in its operator's colour, and its card names the operator in words ("Source: POGOH open data.", or a line of its own
 * where the source is not the operator, as Richmond's is not), so
 * colour is never the only cue there either.
 *
 * The owner, 2026-10-19: "Put a white bubble around the bikeshare docks so they pop out." From zoom 14 each dock
 * and its counts sit on one white, grey-edged bubble (a stretched image behind the label, wide enough on the left
 * to hold the dot), and every dot and count bubble has a thick white ring, so they stand out from the red and
 * orange stress lines. The bubble is part of the label, so it is thinned with it and a tap on it opens the card.
 *
 * Screen readers: the map's labels are decorative; a tap gives a card in words, and the route's station list
 * says the same counts ("5 classic, 2 e-bikes, 3 open docks", lib/stations.ts).
 *
 * Plain data in, plain data out, so node --test runs all of it.
 */
import { CLIMB_FONT } from "./climbs.ts";
import { arc, bikeGlyph, hexToRgb, inPolygon, nearPath, rasterise, signIcon, type Glyph, type Pt, type Raster, type Rgb } from "./stationIcons.ts";
import { locale, t, tEs, type Language } from "./i18n.ts";
import { unitsFirstDeep } from "./format.ts";
import { ASK_TIME_LIMIT_MS, withTimeLimit } from "./api.ts";
import { OUT, answerOrOut } from "./plannerOut.ts";

export interface DockInfo {
  /** The operator's id (core.api.DockOut); "cabi" where an older server gave none. */
  operator?: string;
  id: string;
  name: string;
  lon: number;
  lat: number;
  /** Null when the counts are unknown. */
  classic: number | null;
  ebikes: number | null;
  docks: number | null;
  /** Both kinds together, where a feed does not tell them apart (Reddy's). */
  bikes?: number | null;
  closed: boolean;
}

export interface FreeBike {
  operator: string;
  lon: number;
  lat: number;
}

export interface OperatorInfo {
  id: string;
  name: string;
  initial: string;
  colour: string;
  /** Its feed licence is recorded (docs/SOURCES.md): only then is it fetched and shown. */
  licensed: boolean;
  on_by_default: boolean;
  docked: boolean;
  /** Its own live map, a page to open where we may not show its counts; never framed or read by us. */
  live_map?: string | null;
}

/** The answer (core.api.DocksOut). */
export interface DocksAnswer {
  availability: "live" | "stale" | "unknown" | "unavailable";
  as_of: number | null;
  docks: DockInfo[];
  free_bikes: FreeBike[];
  operators: OperatorInfo[];
  credit: string[];
  /** The phone's own copy, our server out of reach (lib/offlinePlaces.ts): places, no counts. */
  kept?: true;
}

/**
 * The operators as core.micromobility.OPERATORS lists them, for the Layers section before the server has
 * answered; the server's word wins (mergeOperators). Their names, initials and colours are held to the same
 * values on both sides: tests/test_micromobility.py's test_the_endpoint_answers_the_view and this file's test.
 */
export const KNOWN_OPERATORS: readonly OperatorInfo[] = [
  { id: "cabi", name: "Capital Bikeshare", initial: "C", colour: "#c8102e", licensed: true, on_by_default: true, docked: true },
  // On by default as Capital Bikeshare is (one switch for all); false gives it a switch of its own, off.
  { id: "pogoh", name: "POGOH", initial: "P", colour: "#00416b", licensed: true, on_by_default: true, docked: true },
  // Richmond's: its docks are places from OpenStreetMap, with no counts; its own live map has them.
  { id: "rva", name: "RVA Bike Share", initial: "R", colour: "#5b21b6", licensed: true, on_by_default: true, docked: true, live_map: "https://rvabikes.com/map" },
  { id: "indego", name: "Indego", initial: "I", colour: "#0b6b3a", licensed: true, on_by_default: true, docked: true },
  // Smaller systems (v0.53.0): places from the Bureau of Transportation Statistics, with no counts.
  { id: "danville", name: "Danville Rides", initial: "D", colour: "#1d4ed8", licensed: true, on_by_default: true, docked: true },
  { id: "chestertown", name: "Chestertown Bike Share", initial: "T", colour: "#9d174d", licensed: true, on_by_default: true, docked: true },
  { id: "susquecycle", name: "SusqueCycle", initial: "S", colour: "#0f766e", licensed: true, on_by_default: true, docked: true },
  { id: "hershey", name: "Hershey Bike Share", initial: "H", colour: "#78350f", licensed: true, on_by_default: true, docked: true },
  { id: "lancaster", name: "Bike It Lancaster", initial: "L", colour: "#9a3412", licensed: true, on_by_default: true, docked: true },
  { id: "wyoways", name: "WYOways", initial: "W", colour: "#3730a3", licensed: true, on_by_default: true, docked: true },
  { id: "meadville", name: "Meadville Bikeshare", initial: "M", colour: "#3f6212", licensed: true, on_by_default: true, docked: true },
  // New York and New England (v0.56.0): Citi Bike, Wolf Ride, Bluebikes and Reddy with counts.
  { id: "citibike", name: "Citi Bike", initial: "C", colour: "#003b70", licensed: true, on_by_default: true, docked: true },
  { id: "wolfride", name: "Wolf Ride", initial: "W", colour: "#990000", licensed: true, on_by_default: true, docked: true },
  { id: "mover", name: "Project MOVER", initial: "M", colour: "#0e7490", licensed: true, on_by_default: true, docked: true },
  { id: "bluebikes", name: "Bluebikes", initial: "B", colour: "#1d5fa8", licensed: true, on_by_default: true, docked: true },
  { id: "newhaven", name: "Ride New Haven", initial: "N", colour: "#4338ca", licensed: true, on_by_default: true, docked: true },
  { id: "valleybike", name: "ValleyBike", initial: "V", colour: "#166534", licensed: true, on_by_default: true, docked: true },
  { id: "minuteman", name: "Minuteman Bike Share", initial: "M", colour: "#7c2d12", licensed: true, on_by_default: true, docked: true },
  { id: "port", name: "Port Bikeshare", initial: "P", colour: "#155e75", licensed: true, on_by_default: true, docked: true },
  { id: "portland", name: "Portland Bikeshare", initial: "P", colour: "#1e40af", licensed: true, on_by_default: true, docked: true },
  { id: "cdphp", name: "CDPHP Cycle!", initial: "C", colour: "#b45309", licensed: true, on_by_default: true, docked: true },
  { id: "ithaca", name: "Ithaca Bikeshare", initial: "I", colour: "#6b21a8", licensed: true, on_by_default: true, docked: true },
  { id: "reddy", name: "Reddy Bikeshare", initial: "R", colour: "#b91c1c", licensed: true, on_by_default: true, docked: true },
];

/** Below it each service is one label. Our choice: under 12 a computer's view is wider than the server's largest for docks. */
export const DOCKS_MIN_ZOOM = 12;
export const DOCK_LABELS_ZOOM = 14;
export const DOCKS_POLL_MS = 60_000;
/** The largest view the server answers (core.micromobility.MAX_SPAN_*), a hair under. */
export const MAX_SPAN_LON = 0.249;
export const MAX_SPAN_LAT = 0.199;

// --- Asking --------------------------------------------------------------------------------

export interface Bounds {
  west: number;
  south: number;
  east: number;
  north: number;
}

/** The view to ask for: the map's, cut to the server's largest around its middle, to 4 decimals. */
export function docksBox(view: Bounds): Bounds {
  const cx = (view.west + view.east) / 2;
  const cy = (view.south + view.north) / 2;
  const halfLon = Math.min(view.east - view.west, MAX_SPAN_LON) / 2;
  const halfLat = Math.min(view.north - view.south, MAX_SPAN_LAT) / 2;
  const r = (v: number) => Math.round(v * 1e4) / 1e4;
  return { west: r(cx - halfLon), south: r(Math.max(-90, cy - halfLat)), east: r(cx + halfLon), north: r(Math.min(90, cy + halfLat)) };
}

/**
 * The request's path, or null when there is nothing to ask (zoomed out, or every operator off). With no `operators`, the
 * server answers for whichever system serves the place.
 */
export function docksPath(view: Bounds, zoom: number, operators?: readonly string[]): string | null {
  if (zoom < DOCKS_MIN_ZOOM || operators?.length === 0) return null;
  const b = docksBox(view);
  const bbox = [b.west, b.south, b.east, b.north].join(",");
  return `/api/bikeshare/docks?bbox=${encodeURIComponent(bbox)}${operators ? `&operators=${encodeURIComponent(operators.join(","))}` : ""}`;
}

/** One service, zoomed out (core.api.SystemOut). */
export interface SystemInfo {
  operator: string;
  name: string;
  lon: number;
  lat: number;
  stations: number;
  /** Null when we have no counts of it. */
  bikes: number | null;
  /** Its bike counts: live, old, "none" with no live feed, or "out" when they cannot be had now. */
  counts: string;
  /** Closed for the winter. */
  closed: boolean;
}

/** The request for the services in a zoomed-out view, or null from the docks' own zoom in, or with every service off. */
export function systemsPath(view: Bounds, zoom: number, operators: readonly string[]): string | null {
  if (zoom >= DOCKS_MIN_ZOOM || operators.length === 0) return null;
  const r = (v: number, most: number) => Math.round(Math.min(most, Math.max(-most, v)) * 1e4) / 1e4;
  const bbox = [r(view.west, 180), r(view.south, 90), r(view.east, 180), r(view.north, 90)].join(",");
  return `/api/bikeshare/systems?bbox=${encodeURIComponent(bbox)}&operators=${encodeURIComponent(operators.join(","))}`;
}

/** The room a service's label needs around its place, in CSS pixels: it is about 190 wide and starts 24 under the place. */
const LABEL_ROOM = { x: 95, top: -20, bottom: 75 };

/** The part of a map, in its own pixels, where a service's label shows whole: clear of `covered` (the panel) and the edges. */
export function labelRoom(width: number, height: number, covered: { top: number; left: number; bottom: number; right: number }) {
  const room = { left: covered.left + LABEL_ROOM.x, right: width - covered.right - LABEL_ROOM.x, top: covered.top + LABEL_ROOM.top, bottom: height - covered.bottom - LABEL_ROOM.bottom };
  return room.right > room.left && room.bottom > room.top ? room : { left: 0, right: width, top: 0, bottom: height };
}

/** The services in the answer; null if it is not the answer's shape. */
export function parseSystems(value: unknown): SystemInfo[] | null {
  const list = (value as { systems?: unknown } | null)?.systems;
  if (!Array.isArray(list)) return null;
  return (list as Array<Record<string, unknown> | null>).flatMap((s) => {
    const stations = count(s?.stations);
    if (!s || typeof s.operator !== "string" || typeof s.name !== "string" || typeof s.lon !== "number" || typeof s.lat !== "number" || !stations) return [];
    return [{ operator: s.operator, name: s.name, lon: s.lon, lat: s.lat, stations, bikes: count(s.bikes), counts: String(s.counts), closed: s.closed === true }];
  });
}

const count = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.round(v) : null);

/** The answer, checked; null if it is not the answer's shape. */
export function parseDocks(value: unknown): DocksAnswer | null {
  const body = value as Partial<DocksAnswer> | null;
  if (!body || !Array.isArray(body.docks) || !Array.isArray(body.free_bikes) || !Array.isArray(body.operators)) return null;
  const availability = (["live", "stale", "unknown", "unavailable"] as const).find((a) => a === body.availability) ?? "unavailable";
  const docks: DockInfo[] = [];
  for (const d of body.docks as unknown as Array<Record<string, unknown>>) {
    if (!d || typeof d.id !== "string" || typeof d.lon !== "number" || typeof d.lat !== "number") continue;
    docks.push({
      operator: typeof d.operator === "string" ? d.operator : "cabi",
      id: d.id,
      name: typeof d.name === "string" && d.name.trim() ? d.name.trim() : tEs("Bikeshare dock"),
      lon: d.lon,
      lat: d.lat,
      classic: count(d.classic),
      ebikes: count(d.ebikes),
      docks: count(d.docks),
      bikes: count(d.bikes),
      closed: d.closed === true,
    });
  }
  const free = (body.free_bikes as unknown as Array<Record<string, unknown>>).filter(
    (f): f is Record<string, unknown> & FreeBike => !!f && typeof f.operator === "string" && typeof f.lon === "number" && typeof f.lat === "number",
  );
  const operators = (body.operators as unknown as Array<Record<string, unknown>>).filter(
    (o): o is Record<string, unknown> & OperatorInfo => !!o && typeof o.id === "string" && typeof o.name === "string" && /^#[0-9a-f]{6}$/i.test(String(o.colour)),
  );
  return {
    availability,
    as_of: typeof body.as_of === "number" ? body.as_of : null,
    docks,
    free_bikes: free.map((f) => ({ operator: f.operator, lon: f.lon, lat: f.lat })),
    operators: operators.map((o) => ({
      id: o.id,
      name: o.name,
      initial: String(o.initial ?? o.name.charAt(0)).slice(0, 1),
      colour: o.colour,
      licensed: o.licensed === true,
      on_by_default: o.on_by_default === true,
      docked: o.docked === true,
    })),
    credit: Array.isArray(body.credit) ? body.credit.filter((c): c is string => typeof c === "string") : [],
  };
}

type Fetcher = (url: string, init?: RequestInit) => Promise<{ ok: boolean; status?: number; json(): Promise<unknown> }>;

/** The docks kept with the fallback map (lib/offlinePlaces.ts keptDocks), set by App.tsx: imported from here, their chunk splits the first load's and makes it larger. */
let keptDocks: (path: string) => Promise<DocksAnswer | null> = async () => null;
export function setKeptDocks(from: typeof keptDocks): void {
  keptDocks = from;
}

export function loadDocks(path: string, fetcher: Fetcher = (u, init) => fetch(u, init), signal?: AbortSignal): Promise<DocksAnswer | null> {
  // A time limit, as every request a rider waits on has (lib/api.ts withTimeLimit): the ride's dock button among them.
  let refused = false;
  const ask = withTimeLimit(
    ASK_TIME_LIMIT_MS,
    (cut) => askOnce(path, (url, init) => fetcher(url, init).then((r) => ((refused = !r.ok && (r.status ?? 500) < 500), r)), cut, (body) => parseDocks(unitsFirstDeep(body))),
    () => null,
    signal,
  );
  return answerOrOut(ask).then(async (answer) => {
    if (signal?.aborted || (answer !== OUT && (refused || (answer && answer.availability !== "unavailable")))) return answer === OUT ? null : answer;
    // Out of reach, or the counts are: the docks kept with the fallback map, where there is one.
    const kept = await keptDocks(path).catch(() => null);
    return kept ?? (answer === OUT ? ask : answer);
  });
}

export function loadSystems(path: string, signal?: AbortSignal, fetcher: Fetcher = (u, init) => fetch(u, init)): Promise<SystemInfo[] | null> {
  return withTimeLimit(ASK_TIME_LIMIT_MS, (cut) => askOnce(path, fetcher, cut, parseSystems), () => null, signal);
}

async function askOnce<T>(path: string, fetcher: Fetcher, signal: AbortSignal, parse: (body: unknown) => T | null): Promise<T | null> {
  try {
    const response = await fetcher(path, { signal, credentials: "same-origin" });
    if (!response.ok) return null;
    return parse(await response.json());
  } catch {
    return null;
  }
}

// --- The rider's choices (one switch per service, kept on the device) -----------------------

/** The choice in the bikeshare ride types (on by default), and in every other ride type (off by default). */
export const OPERATORS_PREF_KEY = "routemaker.bikeshareOperators";
export const OTHER_RIDES_PREF_KEY = "routemaker.bikeshareOperators.otherRides";
type Store = Pick<Storage, "getItem" | "setItem">;

function defaultStore(): Store | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/**
 * Each operator on or off: what was kept, else its default. In a bikeshare ride type that is the operator's own
 * (all of KNOWN_OPERATORS on); in any other ride type every operator is off. A service added since the choice
 * was kept (POGOH, v0.45.0) follows the kept choice of a service with its defaults, since one switch shows them
 * both (lib/bikeshareSection.ts): a rider who switched bikeshare off does not find it on again.
 */
export function readOperatorChoices(
  operators: readonly OperatorInfo[] = KNOWN_OPERATORS,
  store: Store | null = defaultStore(),
  bikeshareRide = true,
): Record<string, boolean> {
  let kept: Record<string, unknown> = {};
  try {
    const raw = store?.getItem(bikeshareRide ? OPERATORS_PREF_KEY : OTHER_RIDES_PREF_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : {};
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) kept = parsed as Record<string, unknown>;
  } catch {
    kept = {};
  }
  const keptOf = (o: OperatorInfo) => (typeof kept[o.id] === "boolean" ? (kept[o.id] as boolean) : undefined);
  return Object.fromEntries(
    operators.map((o) => {
      const like = operators.find((other) => other.on_by_default === o.on_by_default && keptOf(other) !== undefined);
      return [o.id, keptOf(o) ?? (like ? keptOf(like)! : bikeshareRide && o.on_by_default)];
    }),
  );
}

export function saveOperatorChoices(choices: Record<string, boolean>, store: Store | null = defaultStore(), bikeshareRide = true): void {
  try {
    store?.setItem(bikeshareRide ? OPERATORS_PREF_KEY : OTHER_RIDES_PREF_KEY, JSON.stringify(choices));
  } catch {
    // Not kept: the switches still work for this visit.
  }
}

/** The services turned on together (those on by default) or all off, as the section's switch does; as they are where some are on already. */
export function docksOn(choices: Record<string, boolean>, operators: readonly OperatorInfo[], on: boolean): Record<string, boolean> {
  if (Object.values(choices).includes(true) === on) return choices;
  return Object.fromEntries(operators.map((o) => [o.id, on && o.on_by_default]));
}

/** The operators to ask for: switched on and licensed. */
export function operatorsToAsk(choices: Record<string, boolean>, operators: readonly OperatorInfo[]): string[] {
  return operators.filter((o) => o.licensed && choices[o.id] === true).map((o) => o.id);
}

/** The server's word on each operator over the list known here (a licence recorded since, or one more). */
export function mergeOperators(known: readonly OperatorInfo[], told: readonly OperatorInfo[] | undefined): OperatorInfo[] {
  if (!told || told.length === 0) return [...known];
  const byId = new Map(told.map((o) => [o.id, o]));
  const out = known.map((o) => byId.get(o.id) ?? o);
  for (const o of told) if (!known.some((k) => k.id === o.id)) out.push(o);
  return out;
}

// --- Words ---------------------------------------------------------------------------------

/** A line each: "5 classic", "2 e-bikes", "3 open docks"; "7 bikes" where the kinds are not told apart; or "Closed", or "Bike and dock counts unknown". */
export function dockCounts(dock: Pick<DockInfo, "classic" | "ebikes" | "docks" | "bikes" | "closed">): string[] {
  if (dock.closed) return [t("Closed")];
  const unsorted = dock.classic === null || dock.ebikes === null;
  if (dock.docks === null || (unsorted && typeof dock.bikes !== "number")) return [t("Bike and dock counts unknown")];
  const docks = dock.docks === 1 ? t("{n} open dock", { n: 1 }) : t("{n} open docks", { n: dock.docks });
  if (unsorted) return [dock.bikes === 1 ? t("{n} bike", { n: 1 }) : t("{n} bikes", { n: dock.bikes! }), docks];
  const classic = t("{n} classic", { n: dock.classic! });
  const ebikes = dock.ebikes === 1 ? t("{n} e-bike", { n: 1 }) : t("{n} e-bikes", { n: dock.ebikes! });
  return [classic, ebikes, docks];
}

/** "1:42 pm", the feed's time on this device's clock, written as the language in force writes a time. */
export function asOfTime(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleTimeString(locale(), { hour: "numeric", minute: "2-digit" }).toLowerCase();
}

function freshness(answer: Pick<DocksAnswer, "availability" | "as_of">): string[] {
  if (answer.as_of === null) return [];
  const at = asOfTime(answer.as_of);
  return [answer.availability === "stale" ? t("Counts may be out of date: as of {time}.", { time: at }) : t("As of {time}.", { time: at })];
}

const sourceLine = (credit: readonly string[]) => (credit.length ? [tEs("Source: {source} open data.", { source: credit.join(tEs(" and ")) })] : []);

/** A dock's card, in words; the operator's name on a line of its own where the source does not say it. */
export function dockCard(dock: DockInfo, answer: Pick<DocksAnswer, "availability" | "as_of" | "credit">, operators: readonly OperatorInfo[] = KNOWN_OPERATORS): string[] {
  const name = operators.find((o) => o.id === dock.operator)?.name;
  return [dock.name, ...(name && !answer.credit.includes(name) ? [name] : []), ...dockCounts(dock), ...freshness(answer), ...sourceLine(answer.credit)];
}

/** A free e-bike's card, in words: the operator's name, never only its colour. */
export function freeBikeCard(bike: FreeBike, operators: readonly OperatorInfo[], answer: Pick<DocksAnswer, "availability" | "as_of" | "credit">): string[] {
  const name = operators.find((o) => o.id === bike.operator)?.name;
  return [name ? tEs("{name} e-bike", { name }) : tEs("Shared e-bike"), tEs("Not at a dock."), tEs("Park only where the operator allows."), ...freshness(answer), ...sourceLine(answer.credit)];
}

export const DOCKS_UNAVAILABLE = t("Bikeshare docks are unavailable for now; the map tries again in a minute.");
export const DOCKS_ZOOM_IN = t("Zoom in to see bikeshare docks.");
export const DOCKS_ALL_OFF = t("Bikeshare docks are off: switch them on to see the bikes.");
export const DOCKS_HINT = t("On in the bikeshare ride types.");
export const DOCKS_SECTION_TITLE = t("Bikeshare and e-bikes");

/** The section's status line. */
export function docksStatus(answer: DocksAnswer | null, asked: boolean, zoom: number, anyOn: boolean): string {
  if (!anyOn) return DOCKS_ALL_OFF;
  if (zoom < DOCKS_MIN_ZOOM) return DOCKS_ZOOM_IN;
  if (asked && answer === null) return DOCKS_UNAVAILABLE;
  if (answer?.availability === "unavailable") return DOCKS_UNAVAILABLE;
  if (answer?.availability === "stale" && answer.as_of !== null) return t("Counts may be out of date: as of {time}.", { time: asOfTime(answer.as_of) });
  return "";
}

// --- The map ------------------------------------------------------------------------------

export const DOCKS_SOURCE = "bikeshare-docks";
export const FREE_SOURCE = "bikeshare-free";
export const SYSTEMS_SOURCE = "bikeshare-systems";
export const SYSTEM_LABELS = "bikeshare-system-labels";
export const DOCK_CLUSTERS = "bikeshare-dock-clusters";
export const DOCK_CLUSTER_COUNT = "bikeshare-dock-cluster-count";
export const DOCK_POINTS = "bikeshare-dock-points";
export const DOCK_LABELS = "bikeshare-dock-labels";
export const FREE_POINTS = "bikeshare-free-points";
export const DOCK_LAYERS = [SYSTEM_LABELS, DOCK_CLUSTERS, DOCK_CLUSTER_COUNT, DOCK_LABELS, DOCK_POINTS, FREE_POINTS] as const;

export const DOCK_COLOUR = "#c8102e";
export const CLOSED_COLOUR = "#6b7280";
export const BIKE_ICON = "dock-bike";
export const BOLT_ICON = "dock-bolt";
export const SPACE_ICON = "dock-space";
export const FREE_ICON_PREFIX = "free-bike-";
export const BUBBLE_ICON = "dock-bubble";
/** The bubble's edge, a mid grey that stands out from white roads and pale ground (WCAG 3:1 for graphics). */
export const BUBBLE_EDGE = "#6b7280";
export const DOCK_ICON_PX = 14;
export const FREE_ICON_PX = 16;
/** The label signs' fields: the bike in the dock red, the bolt amber, the open dock (P) blue. */
export const SIGN_COLOURS = { bike: DOCK_COLOUR, bolt: "#a14a00", space: "#1d4ed8" } as const;

const shown = (n: number | null) => (n === null ? "?" : String(n));

/** A dock's map feature id: its operator's and its own, since two operators' station ids can be the same. */
export const dockKey = (dock: Pick<DockInfo, "operator" | "id">): string => `${dock.operator ?? "cabi"}:${dock.id}`;

/** Each dock's operator as a number (its place in `operators`), so a count bubble keeps its docks' colour. */
/** A dock of a system we have no counts of: its dot alone, with no label of question marks. */
const uncounted = (d: DockInfo) => !d.closed && d.classic === null && d.ebikes === null && d.docks === null;

const operatorIndex = (operators: readonly OperatorInfo[], id: string | undefined) => Math.max(0, operators.findIndex((o) => o.id === (id ?? "cabi")));

export function docksGeoJson(docks: readonly DockInfo[], operators: readonly OperatorInfo[] = KNOWN_OPERATORS): object {
  return {
    type: "FeatureCollection",
    features: docks.map((d) => ({
      type: "Feature",
      properties: { id: dockKey(d), o: operatorIndex(operators, d.operator), c: shown(d.classic), e: shown(d.ebikes), d: shown(d.docks), closed: d.closed, uncounted: uncounted(d) },
      geometry: { type: "Point", coordinates: [d.lon, d.lat] },
    })),
  };
}

/** "802 stations · 4,912 bikes"; the stations alone where the bikes are not known; or that it is closed. */
export function systemCounts(system: SystemInfo, lang?: Language): string {
  if (system.closed) return t("Closed for the winter", undefined, lang);
  const n = (v: number) => v.toLocaleString(locale(lang));
  const stations = t("{n} stations", { n: n(system.stations) }, lang);
  if (system.bikes === null) return stations;
  return `${stations} · ${system.bikes === 1 ? t("{n} bike", { n: n(1) }, lang) : t("{n} bikes", { n: n(system.bikes) }, lang)}`;
}

/** The same on the map: in English where its font lacks the language's letters. */
function mapCounts(system: SystemInfo): string {
  const words = systemCounts(system);
  return mapCanWrite(words) ? words : systemCounts(system, "en");
}

export function systemsGeoJson(systems: readonly SystemInfo[], operators: readonly OperatorInfo[] = KNOWN_OPERATORS): object {
  return {
    type: "FeatureCollection",
    features: systems.map((s) => ({
      type: "Feature",
      properties: { operator: s.operator, o: operatorIndex(operators, s.operator), name: s.name, counts: mapCounts(s), stations: s.stations },
      geometry: { type: "Point", coordinates: [s.lon, s.lat] },
    })),
  };
}

/** Free e-bikes; `id` is their place in the answer (the feed's own ids are never sent). */
export function freeGeoJson(bikes: readonly FreeBike[], operators: readonly OperatorInfo[]): object {
  const initials = new Map(operators.map((o) => [o.id, o.initial]));
  return {
    type: "FeatureCollection",
    features: bikes.map((b, i) => ({
      type: "Feature",
      properties: { id: String(i), op: b.operator, initial: initials.get(b.operator) ?? "" },
      geometry: { type: "Point", coordinates: [b.lon, b.lat] },
    })),
  };
}

/** The docks' source: grouped into count bubbles below zoom 14, each bubble keeping its operator's number. */
export function docksSource(data: object): Record<string, unknown> {
  return { type: "geojson", data, cluster: true, clusterMaxZoom: DOCK_LABELS_ZOOM - 1, clusterRadius: 44, clusterProperties: { o: ["max", ["get", "o"]] } };
}

/** A dot's or count bubble's colour: its operator's, by its number (Capital Bikeshare's red for any other). */
export function dockColour(operators: readonly OperatorInfo[] = KNOWN_OPERATORS): unknown {
  const pairs = operators.flatMap((o, i) => (i === 0 ? [] : [i, o.colour]));
  return pairs.length ? ["match", ["get", "o"], ...pairs, operators[0]?.colour ?? DOCK_COLOUR] : (operators[0]?.colour ?? DOCK_COLOUR);
}

const isCluster = ["has", "point_count"];
const notCluster = ["!", ["has", "point_count"]];
const HALO = { "text-halo-color": "#ffffff", "text-halo-width": 1.5 };
/**
 * Around the label's box: top, right, bottom, left in CSS pixels. The label starts 0.9em (about 11 px) right of
 * the dock; the left side reaches about 12 px past the dock's centre so the dot (7 px, 10 px with its ring) sits inside.
 */
export const BUBBLE_PADDING = [3, 4, 3, 23];

/** Whether the map's font (CLIMB_FONT) has the words' letters: Latin, Vietnamese's and Cyrillic, and the spaces numbers are grouped with. */
const mapCanWrite = (words: string) => /^[\u0000-\u052f\u1e00-\u1eff\s\u2019]*$/.test(words);

/**
 * A closed dock's words on the map ("Dock closed": named, so a language agrees "closed" with its word for a dock), in the language in force where the map's font (CLIMB_FONT) has its letters (Latin,
 * Vietnamese's and Cyrillic); in English where it has none (Ethiopic, Arabic, the CJK and Indic scripts), so the
 * label never draws as empty boxes.
 */
export function closedLabel(): string {
  const word = t("Dock closed");
  return mapCanWrite(word) ? word : "Dock closed";
}

/** The layers, bottom to top. */
export function docksLayers(operators: readonly OperatorInfo[] = KNOWN_OPERATORS): Array<Record<string, unknown>> {
  const colour = dockColour(operators);
  const sign = (icon: string, field: string) => [["image", icon], {}, ["concat", " ", ["get", field], "  "], {}];
  return [
    {
      // Zoomed out, each service's name and counts on a white bubble; where two collide, the one with more stations.
      id: SYSTEM_LABELS,
      type: "symbol",
      source: SYSTEMS_SOURCE,
      maxzoom: DOCKS_MIN_ZOOM,
      layout: {
        "text-field": ["format", ["get", "name"], { "text-color": colour }, "\n", {}, ["get", "counts"], { "font-scale": 0.85 }],
        "text-font": [CLIMB_FONT],
        "text-size": 15,
        "text-max-width": 30,
        // Off the city's own name, at about the same place: under it, or over it or to a side where two services meet.
        "text-variable-anchor": ["top", "bottom", "left", "right"],
        "text-radial-offset": 1.6,
        "text-justify": "center",
        "symbol-sort-key": ["-", ["get", "stations"]],
        "icon-image": BUBBLE_ICON,
        "icon-text-fit": "both",
        "icon-text-fit-padding": [4, 7, 4, 7],
      },
      paint: { "text-color": "#111827" },
    },
    {
      id: DOCK_CLUSTERS,
      type: "circle",
      source: DOCKS_SOURCE,
      minzoom: DOCKS_MIN_ZOOM,
      filter: isCluster,
      paint: {
        "circle-color": colour,
        "circle-radius": ["step", ["get", "point_count"], 12, 10, 15, 50, 19],
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 3,
      },
    },
    {
      id: DOCK_CLUSTER_COUNT,
      type: "symbol",
      source: DOCKS_SOURCE,
      minzoom: DOCKS_MIN_ZOOM,
      filter: isCluster,
      layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": [CLIMB_FONT], "text-size": 12, "text-allow-overlap": true },
      paint: { "text-color": "#ffffff" },
    },
    {
      id: DOCK_LABELS,
      type: "symbol",
      source: DOCKS_SOURCE,
      filter: ["all", notCluster, ["!", ["get", "uncounted"]]],
      minzoom: DOCK_LABELS_ZOOM,
      layout: {
        "text-field": ["case", ["get", "closed"], ["format", closedLabel(), {}], ["format", ...sign(BIKE_ICON, "c"), ...sign(BOLT_ICON, "e"), ...sign(SPACE_ICON, "d")]],
        "text-font": [CLIMB_FONT],
        "text-size": 12,
        "text-anchor": "left",
        "text-offset": [0.9, 0],
        // The white bubble behind the counts, reaching left under the dot (drawn above it).
        "icon-image": BUBBLE_ICON,
        "icon-text-fit": "both",
        "icon-text-fit-padding": BUBBLE_PADDING,
        // Colliding labels are left out with their bubble (the dot stays), so the map is never crowded.
        "text-allow-overlap": false,
        "icon-allow-overlap": false,
      },
      // No halo: the bubble behind the counts is white already.
      paint: { "text-color": ["case", ["get", "closed"], CLOSED_COLOUR, "#111827"] },
    },
    {
      id: DOCK_POINTS,
      type: "circle",
      source: DOCKS_SOURCE,
      minzoom: DOCKS_MIN_ZOOM,
      filter: notCluster,
      paint: {
        "circle-color": ["case", ["get", "closed"], CLOSED_COLOUR, colour],
        "circle-radius": ["interpolate", ["linear"], ["zoom"], DOCKS_MIN_ZOOM, 4, 16, 7],
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 3,
      },
    },
    {
      id: FREE_POINTS,
      type: "symbol",
      source: FREE_SOURCE,
      minzoom: DOCK_LABELS_ZOOM,
      layout: {
        "icon-image": ["concat", FREE_ICON_PREFIX, ["get", "op"]],
        "icon-allow-overlap": true,
        "text-field": ["get", "initial"],
        "text-font": [CLIMB_FONT],
        "text-size": 11,
        "text-anchor": "left",
        "text-offset": [0.8, 0],
        "text-optional": true,
      },
      paint: { "text-color": "#111827", ...HALO },
    },
  ];
}

// --- The signs, drawn pixel by pixel (lib/stationIcons.ts) ------------------------------------

export const boltGlyph: Glyph = (x, y) =>
  inPolygon(x, y, [
    [0.62, 0.08],
    [0.22, 0.56],
    [0.45, 0.56],
    [0.37, 0.92],
    [0.78, 0.42],
    [0.55, 0.42],
  ]);

/** The parking "P". */
const P_STROKE: readonly Pt[] = [[0.36, 0.79], [0.36, 0.21], ...arc(0.52, 0.375, 0.165, -90, 90), [0.36, 0.54]];
export const spaceGlyph: Glyph = (x, y) => nearPath(x, y, 0.15, ...P_STROKE);

/** A free e-bike: a circle in the operator's colour, white-edged, with a white bolt. */
export function freeBikeIcon(colour: string, pixelRatio = 2, cssSize = FREE_ICON_PX): Raster {
  const size = Math.round(cssSize * pixelRatio);
  const field = hexToRgb(colour);
  const white = hexToRgb("#ffffff");
  const r = size / 2;
  const edge = 1.5 * pixelRatio;
  return rasterise(size, pixelRatio, (x, y): Rgb | null => {
    const d = Math.hypot(x - r, y - r);
    if (d > r) return null;
    if (d > r - edge) return white;
    const inner = (r - edge) * 2;
    const ox = (x - edge) / inner;
    const oy = (y - edge) / inner;
    return boltGlyph(0.5 + (ox - 0.5) * 1.15, 0.5 + (oy - 0.5) * 1.15) ? white : field;
  });
}

/** The dock's bubble: 4 px corners and a 1 px grey edge on white, stretched by the map along its middle. */
export const BUBBLE_PX = 12;
export function bubbleIcon(pixelRatio = 2): Raster & { stretchX: Array<[number, number]>; stretchY: Array<[number, number]> } {
  const size = Math.round(BUBBLE_PX * pixelRatio);
  const radius = 4 * pixelRatio;
  const edge = pixelRatio;
  const white = hexToRgb("#ffffff");
  const grey = hexToRgb(BUBBLE_EDGE);
  const raster = rasterise(size, pixelRatio, (x, y): Rgb | null => {
    const cx = Math.min(Math.max(x, radius), size - radius);
    const cy = Math.min(Math.max(y, radius), size - radius);
    const d = Math.hypot(x - cx, y - cy);
    if (d > radius) return null;
    return d > radius - edge || x < edge || y < edge || x > size - edge || y > size - edge ? grey : white;
  });
  const middle: Array<[number, number]> = [[radius, size - radius]];
  return { ...raster, stretchX: middle, stretchY: middle };
}

/** Every image the layers name, by id. */
export function docksImages(operators: readonly OperatorInfo[], pixelRatio = 2): Array<[string, Raster & Partial<Pick<ReturnType<typeof bubbleIcon>, "stretchX" | "stretchY">>]> {
  return [
    [BIKE_ICON, signIcon(bikeGlyph, SIGN_COLOURS.bike, pixelRatio, DOCK_ICON_PX)],
    [BOLT_ICON, signIcon(boltGlyph, SIGN_COLOURS.bolt, pixelRatio, DOCK_ICON_PX)],
    [SPACE_ICON, signIcon(spaceGlyph, SIGN_COLOURS.space, pixelRatio, DOCK_ICON_PX)],
    [BUBBLE_ICON, bubbleIcon(pixelRatio)],
    ...operators.map((o): [string, Raster] => [`${FREE_ICON_PREFIX}${o.id}`, freeBikeIcon(o.colour, pixelRatio)]),
  ];
}
