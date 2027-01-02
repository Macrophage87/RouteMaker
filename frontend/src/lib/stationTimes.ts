/**
 * A rail station's times, in its card (Stephen, 2026-10-12: "In the metro and marc icons on the map,
 * put either the headways for metro or in the case of MARC when the next train would be in each
 * direction"). Not drawn on the map: said in the station's card when it is tapped, clicked or opened
 * from the keyboard (the road info panel's nearby station), one line per transit line and way:
 *
 * - a frequent line (Metro, Light RailLink, Metro SubwayLink): "🔴 Red Line: every 8 min, scheduled";
 * - a commuter line (MARC, VRE): its next train each way, "🚆Penn to Baltimore 5:42 pm, scheduled";
 * - none left: "no more trains today" (that way), or "no trains today" for a line not running today.
 *
 * From v0.7.0 a Metro station also says WMATA's next trains, each line marked "live", an elevator out and
 * WMATA's incidents, credited "Data: WMATA" (`stationCardRows`); a line without live trains keeps its
 * timetable row, so the timetable is the fallback. From v0.46.0 any stop's or station's card also says its agency's
 * live arrivals where it publishes them ("🚌46 to Downtown now, 12 min · live", `arrivalRows`), credited as the
 * feed asks; a line's way without them keeps its timetable. Every other time is scheduled (the timetable, or
 * Metro's typical one), in Washington's time, as the API
 * gives it (GET /api/transit/station-times; core.transit.station_times). The marks are the shared
 * transitMarks.ts's, aria-hidden: a screen reader hears the words instead ("Red Line every 8
 * minutes, scheduled"). Where the server has no timetable, or does not answer, the card has no times.
 */
import { zoneNamed } from "./zones.ts";
import { language, t, tEs } from "./i18n.ts";
import type { LiveArrival, StationLineTime, StationLive, StationTimes } from "./api.ts";
import type { LonLat } from "./geo.ts";
import type { RailVisibility } from "./railStations.ts";
import { isPlainClick, rememberPlanForPage, tabSession } from "./signIn.ts";
import { serverSaid } from "./serverSaid.ts";
import { EN_WORDS, lineMark, type LegWords } from "./transitMarks.ts";

/** The station card's button that opens today's trains (lib/stationTimetable.ts, loaded on its first press). */
export const TIMETABLE_WORD = tEs("Timetable");

/** Whether a card offers its Timetable: a commuter line (MARC, VRE: mode "rail") or a ferry shown with a next departure. */
export function hasTimetable(times: StationTimes | null | undefined, visibility: RailVisibility): boolean {
  return Boolean(times && shownLines(times.lines, visibility).some((line) => line.kind === "next" && (line.mode === "rail" || line.mode === "ferry")));
}

/** A card's one row while its times are asked for: live ones can take a few seconds. */
const LOADING: TimesRow = { key: "loading", shown: tEs("Loading times…"), spoken: tEs("Loading times…") };

/** The word every timetable time carries. */
export const SCHEDULED_WORD = tEs("scheduled");
/** The word every live time carries (WMATA's next trains, v0.7.0). */
export const LIVE_WORD = tEs("live");
/** The list's name for a screen reader: a station's, a bus stop's or a ferry dock's. */
export function timesLabel(station: { bus?: boolean; ferry?: boolean }): string {
  return station.bus ? tEs("Buses") : station.ferry ? tEs("Ferries") : tEs("Trains");
}
/** How long an answer is kept: the server's own Cache-Control for live values (30 s). */
export const TIMES_TTL_MS = 30_000;
/** How long an answer with the agencies' live arrivals is kept: the server's Cache-Control for them (15 s). */
export const ARRIVALS_TTL_MS = 15_000;
/** An arrival this long past (ms) is still "now"; one further past is left out (core.live_arrivals PAST_S). */
const PAST_MS = 60_000;

/** One line of the card: what shows (aria-hidden, with its emoji) and what a screen reader says. */
export interface TimesRow {
  key: string;
  shown: string;
  spoken: string;
  /** A line's colour (the feed's, as the API gives it): a chip before `shown`, as Metro's line has its 🔴. */
  color?: string;
  /** The row's language where it is not the page's. */
  lang?: string;
  /** Our page of terms, which the whole row links to. */
  terms?: string;
}

/** The link under live times that come with terms (Swiftly's, the only ones). */
export function termsSaid(): string {
  return t("Using these times means you agree to Swiftly's terms.");
}

/** The terms page opens in this tab: the plan is kept for its links back to the map, as for the other help pages. */
export function keepPlanForTerms(event: Parameters<typeof isPlainClick>[0]): void {
  if (isPlainClick(event)) rememberPlanForPage(tabSession(), window.location.hash);
}

/** The lines of the systems the map shows: Metro's with the Metro toggle, MARC's with the MARC one. */
export function shownLines(lines: readonly StationLineTime[], visibility: RailVisibility): StationLineTime[] {
  return lines.filter((line) => (line.system === "Metro" ? visibility.metro : line.system === "MARC" ? visibility.marc : true));
}

/** "Union Station MARC" is "Union Station" in a MARC line's card. */
export function place(toward: string, system: string): string {
  const suffix = ` ${system}`;
  return toward.endsWith(suffix) ? toward.slice(0, -suffix.length) : toward;
}

const toward = (name: string, system: string) => tEs("to {place}", { place: place(name, system) });

/** The words a line's mark is said with, in the page's language where it is Spanish. */
export const markWords = (): LegWords => ({ ...EN_WORDS, bus: tEs("bus"), train: tEs("train") });

function noneWords(line: StationLineTime): string {
  if (line.mode === "bus") return line.today ? tEs("no more buses today") : tEs("no buses today");
  if (line.mode === "ferry") return line.today ? tEs("no more ferries today") : tEs("no ferries today");
  return line.today ? tEs("no more trains today") : tEs("no trains today");
}

/** The card's lines, one per transit line and way, in the API's order (its systems, then its routes). */
export function stationTimeRows(lines: readonly StationLineTime[]): TimesRow[] {
  const groups = new Map<string, StationLineTime[]>();
  for (const line of lines) {
    const key = `${line.system}|${line.line}`;
    groups.set(key, [...(groups.get(key) ?? []), line]);
  }
  const rows: TimesRow[] = [];
  for (const [key, group] of groups) {
    const { system, line, mode, color } = group[0];
    const every = group.find((item) => item.kind === "every" && item.every_min !== null);
    if (every && every.every_min !== null) {
      const body = `${tEs("every {min} min", { min: every.every_min })}, ${SCHEDULED_WORD}`;
      rows.push(lineRow(key, system, line, mode, color, body, minutesSaid(body), "every"));
      continue;
    }
    for (const [i, item] of group.entries()) {
      const to = item.toward ? toward(item.toward, system) : "";
      const none = to ? `${to}: ${noneWords(item)}` : noneWords(item);
      const body = item.kind === "next" ? `${to && item.time ? `${to} ${item.time}${zoneNamed(item.at)}` : none}, ${SCHEDULED_WORD}` : none;
      rows.push(lineRow(`${key}|${i}`, system, line, mode, color, body, body, to ? "to" : undefined));
    }
  }
  return rows;
}

/** One line's row: its mark (or colour chip) and name, then `body` ("to Downtown 5:42 pm, scheduled"), which `lead` says starts "to" or "every". */
function lineRow(key: string, system: string, line: string, mode: string | undefined, color: string | null | undefined, body: string, said: string, lead?: "to" | "every"): TimesRow {
  // A line the agency gives a colour (the T's Red, Blue and Silver) is its colour's chip and its own name, "Red
  // Line", as Metro's is its 🔴: never the light rail's one 🚈 and the system's name before the line's.
  const chip = color && /^#[0-9a-f]{6}$/i.test(color) && mode !== "metro" && mode !== "bus" ? color : undefined;
  const mark = chip && mode !== "rail" && mode !== "ferry" ? { mark: "", spoken: line } : lineMark(system, line, mode, markWords());
  // "🚆Penn" and "🚌46" name their line in the mark; "🔴" does not, so the line's name follows it.
  const namedInMark = /[A-Za-z0-9]/.test(mark.mark);
  const shown = namedInMark ? `${mark.mark}${lead === "to" ? " " : ": "}${body}` : `${mark.mark} ${mark.spoken}: ${body}`.trim();
  const spoken = `${mark.spoken}${lead ? " " : ": "}${said}`;
  return chip ? { key, shown, spoken, color: chip } : { key, shown, spoken };
}

/** "now" for 0, else "3 min". */
function arrivalWhen(minutes: number): string {
  return minutes <= 0 ? tEs("now") : `${minutes} min`;
}

/** A line's live arrival with its minutes counted now: from each arrival's own time where the server gives it. */
interface CountedArrival extends LiveArrival {
  minutes: number[];
}

/**
 * The arrivals with their minutes counted at `nowMs` (v0.46.0): the answer may have been kept a while, so a time is
 * counted when it is drawn, from its `at` (epoch seconds); an older server's `minutes` as they came. A time well past
 * is left out, and an arrival with none left with it.
 */
function counted(arrivals: readonly LiveArrival[], nowMs: number): CountedArrival[] {
  const out: CountedArrival[] = [];
  for (const arrival of arrivals) {
    const at = arrival.at;
    if (!at || at.length === 0) {
      out.push(arrival);
      continue;
    }
    const minutes = at.filter((s) => s * 1000 >= nowMs - PAST_MS).map((s) => Math.max(0, Math.floor((s * 1000 - nowMs) / 60_000)));
    if (minutes.length > 0) out.push({ ...arrival, minutes });
  }
  return out;
}

/** A way's name as the card compares it: "Union Station MARC" is "Union Station" in MARC's card. */
function wayKey(system: string, line: string, toward: string | null | undefined): string {
  return `${system}|${line}|${toward ? place(toward, system) : ""}`;
}

/**
 * A line's live arrivals by way, a way the feed does not name merged into the line's one way where it has only one
 * here (by the feed or the timetable): a stop on one side of the street, whose buses all go the same way.
 */
function mergeWays(arrivals: readonly CountedArrival[], scheduled: readonly StationLineTime[]): CountedArrival[] {
  const named = new Map<string, Set<string>>();
  const addWay = (system: string, line: string, toward: string | null | undefined) => {
    if (!toward) return;
    const key = `${system}|${line}`;
    named.set(key, (named.get(key) ?? new Set()).add(place(toward, system)));
  };
  for (const a of arrivals) addWay(a.system, a.line, a.toward);
  for (const l of scheduled) addWay(l.system, l.line, l.toward);
  const byWay = new Map<string, CountedArrival>();
  for (const a of arrivals) {
    const ways = named.get(`${a.system}|${a.line}`);
    const toward = a.toward ?? (ways && ways.size === 1 ? [...ways][0] : null);
    const key = wayKey(a.system, a.line, toward);
    const kept = byWay.get(key);
    if (kept) byWay.set(key, { ...kept, minutes: [...kept.minutes, ...a.minutes].sort((x, y) => x - y) });
    else byWay.set(key, { ...a, toward });
  }
  return [...byWay.values()];
}

/**
 * One system's live arrivals at a stop as the boarding card's trains (lib/liveBoarding.ts liveForBoarding): minutes as the
 * server counted them. One whose way the feed does not say is left out, but for a bus with one way here (mergeWays).
 */
export function arrivalTrains(times: StationTimes, system: string, bus: boolean): { line: string; toward: string; minutes: number[] }[] {
  const ours = (times.arrivals ?? []).filter((a) => a.system === system && (a.toward || bus));
  return mergeWays(ours, times.lines).flatMap((a) => (a.toward ? [{ line: a.line, toward: a.toward, minutes: a.minutes }] : []));
}

/**
 * The agencies' live arrivals as card rows (v0.46.0), one per line and way, marked live:
 * "🚌46 to Downtown now, 12 min · live". A way the feed does not name has no "to".
 */
export function arrivalRows(arrivals: readonly LiveArrival[]): TimesRow[] {
  const groups = new Map<string, LiveArrival[]>();
  for (const arrival of arrivals) {
    const key = `${arrival.system}|${arrival.line}`;
    groups.set(key, [...(groups.get(key) ?? []), arrival]);
  }
  const rows: TimesRow[] = [];
  for (const [key, group] of groups) {
    const { system, line, mode, color } = group[0];
    for (const [i, a] of group.entries()) {
      const when = a.minutes.map(arrivalWhen).join(", ");
      const body = a.toward ? `${toward(a.toward, system)} ${when}` : when;
      rows.push(lineRow(`live|${key}|${i}`, system, line, mode, color, `${body} · ${LIVE_WORD}`, `${minutesSaid(body)}, ${LIVE_WORD}`, a.toward ? "to" : undefined));
    }
  }
  return rows;
}

/** "3 min, 11 min" said as "3 minutes, 11 minutes". */
function minutesSaid(when: string): string {
  return when.replace(/(\d+) min\b/g, (_match, n: string) => (n === "1" ? tEs("{n} minute", { n }) : tEs("{n} minutes", { n })));
}

/**
 * A Metro station's live values as card rows (v0.7.0): each line with live trains says them, a row a way,
 * marked live ("🔴 Red Line: to Shady Grove arriving, 9 min, live"); an elevator
 * out ("⚠️ Elevator out at Union Station: carry your bike on the stairs."), WMATA's incidents on its lines,
 * and the credit, "Data: WMATA". Empty where nothing is live.
 */
export function liveRows(live: StationLive | null | undefined): TimesRow[] {
  if (!live) return [];
  const rows: TimesRow[] = [];
  const byLine = new Map<string, StationLive["trains"]>();
  for (const train of live.trains) {
    const kept = byLine.get(train.line) ?? [];
    // One row per end: the same end from both tracks (a terminal, single-tracking) reads as one.
    const same = kept.find((k) => k.toward === train.toward);
    if (same) kept[kept.indexOf(same)] = { ...same, when: `${same.when}, ${train.when}` };
    else kept.push(train);
    byLine.set(train.line, kept);
  }
  for (const [line, trains] of byLine) {
    const mark = lineMark("Metro", line, null, markWords());
    for (const t of trains) {
      const body = `${tEs("to {place}", { place: t.toward })} ${t.when.split(", ").map(serverSaid).join(", ")}, ${LIVE_WORD}`;
      rows.push({ key: `live|${line}|${t.toward}`, shown: `${mark.mark} ${mark.spoken}: ${body}`, spoken: `${mark.spoken} ${minutesSaid(body)}` });
    }
  }
  for (const elevator of live.elevators) {
    const words = serverSaid(elevator.words);
    rows.push({ key: `elevator|${elevator.where}`, shown: `⚠️ ${words}`, spoken: words });
  }
  // WMATA's own words, in English.
  const english = language() === "es" ? { lang: "en" } : {};
  for (const alert of live.alerts) rows.push({ key: `alert|${alert}`, shown: `⚠️ ${alert}`, spoken: alert, ...english });
  if (rows.length > 0) rows.push({ key: "credit", shown: live.credit, spoken: live.credit });
  return rows;
}

/** An elevator out first (it changes how a rider with a bike gets in), then live lines, the timetable's, the alerts, and the credit last. */
function rowOrder(row: TimesRow): number {
  if (row.key.startsWith("elevator|")) return -1;
  if (row.key.startsWith("live|")) return 0;
  if (row.key.startsWith("alert|")) return 2;
  if (row.key.startsWith("credit")) return 3;
  return 1;
}

/**
 * A station card's rows: the timetable's lines of the systems shown, with a Metro line that has live trains
 * said live instead (the timetable is the fallback for every other line), then the live warnings and credit.
 * `times` undefined: still asked for; null: none to be had.
 */
export function stationCardRows(times: StationTimes | null | undefined, visibility: RailVisibility, nowMs = Date.now()): TimesRow[] {
  if (!times) return times === undefined ? [LOADING] : [];
  const live = visibility.metro ? times.live : null;
  const liveLines = new Set((live?.trains ?? []).map((t) => t.line));
  const shown = shownLines(times.lines, visibility);
  // The agencies' live arrivals (v0.46.0), of the systems shown, their minutes counted now: each way of a line said
  // live is not said by its timetable; a way with no live times keeps its timetable's (a headway, which names no
  // way, gives way to any live time of its line).
  const visible = (times.arrivals ?? []).filter((a) => (a.system === "Metro" ? visibility.metro : a.system === "MARC" ? visibility.marc : true));
  const arrivals = mergeWays(counted(visible, nowMs), shown);
  const liveWays = new Set(arrivals.filter((a) => a.toward).map((a) => wayKey(a.system, a.line, a.toward)));
  const liveLine = new Set(arrivals.map((a) => `${a.system}|${a.line}`));
  const scheduled = shown.filter(
    (l) =>
      !(l.system === "Metro" && liveLines.has(l.line)) &&
      !(l.toward ? liveWays.has(wayKey(l.system, l.line, l.toward)) : liveLine.has(`${l.system}|${l.line}`)),
  );
  // Each timetable's credit once, as a plan says it (an agency's terms can ask for its words: Fairfax Connector's
  // "Visit fairfaxconnector.com for more information"); Metro's card credits WMATA with its live values instead.
  // A system all of whose lines are live is credited by its feed alone.
  const credits = new Set([
    ...arrivals.map((a) => a.credit).filter(Boolean),
    ...scheduled.filter((l) => l.system !== "Metro" && l.credit).map((l) => l.credit as string),
  ]);
  const creditRows: TimesRow[] = [...credits].map((c) => ({ key: `credit|${c}`, shown: c, spoken: c }));
  const terms = arrivals.find((a) => a.rider_terms)?.rider_terms;
  if (terms) creditRows.push({ key: "credit-terms", shown: termsSaid(), spoken: termsSaid(), terms });
  return [...liveRows(live), ...arrivalRows(arrivals), ...stationTimeRows(scheduled), ...creditRows].sort((a, b) => rowOrder(a) - rowOrder(b));
}

type FetchLike = (url: string, init?: RequestInit) => Promise<Response>;

function looksLikeTimes(body: unknown): body is StationTimes {
  if (!body || typeof body !== "object") return false;
  const lines = (body as { lines?: unknown }).lines;
  return (
    Array.isArray(lines) &&
    lines.every(
      (l) =>
        l &&
        typeof l.system === "string" &&
        typeof l.line === "string" &&
        (l.kind === "every" || l.kind === "next" || l.kind === "none") &&
        (l.every_min === null || Number.isFinite(l.every_min)) &&
        (l.toward === null || typeof l.toward === "string") &&
        (l.time === null || typeof l.time === "string"),
    )
  );
}

function numbers(value: unknown): value is number[] {
  return Array.isArray(value) && value.length > 0 && value.every((m: unknown) => Number.isFinite(m));
}

/** The well-formed live arrivals of an answer (its `at` dropped where it is not times); an older server's none. */
function arrivalsOf(body: unknown): LiveArrival[] {
  const arrivals = (body as { arrivals?: unknown }).arrivals;
  if (!Array.isArray(arrivals)) return [];
  return arrivals
    .filter(
      (a): a is LiveArrival =>
        Boolean(a) &&
        typeof a.system === "string" &&
        typeof a.line === "string" &&
        (a.toward === null || typeof a.toward === "string") &&
        numbers(a.minutes) &&
        typeof a.credit === "string",
    )
    .map((a) => ({ ...a, at: numbers(a.at) ? a.at : undefined, rider_terms: a.rider_terms?.startsWith?.("/about/") ? a.rider_terms : null }));
}

const cache = new Map<string, { atMs: number; value: StationTimes | null }>();

/** The URL for a station's times now: the station's own point, so the browser's cache serves a second look; a bus stop's buses with `bus`, a dock's ferries with `ferry`. */
export function stationTimesUrl(point: LonLat, bus = false, ferry = false): string {
  const [lon, lat] = point.map((v) => v.toFixed(5));
  return `/api/transit/station-times?lon=${lon}&lat=${lat}${bus ? "&bus=1" : ferry ? "&ferry=1" : ""}`;
}

/** The times last fetched for a station within the minute, null for a fetch that failed, else undefined; never those from ahead of the clock (a simulated ride's). */
export function cachedStationTimes(point: LonLat, nowMs = Date.now(), bus = false, ferry = false): StationTimes | null | undefined {
  const hit = cache.get(stationTimesUrl(point, bus, ferry));
  // An answer with live arrivals is kept as long as the server lets the browser keep it (15 s), others 30 s.
  const ttl = hit?.value?.arrivals?.length ? ARRIVALS_TTL_MS : TIMES_TTL_MS;
  return hit && nowMs >= hit.atMs && nowMs - hit.atMs < ttl ? hit.value : undefined;
}

/** Those being fetched: the boarding card and the ride (lib/liveRide.ts) ask for the same ones at once, and wait no longer than TIMES_TTL_MS for one that hangs. */
const asking = new Map<string, { atMs: number; answer: Promise<StationTimes | null> }>();

/**
 * A station's times now, or null when the server has none (no timetable installed, or no answer):
 * the card then shows no times. Kept for a minute, a failure too, so a card opened again asks once.
 */
export async function requestStationTimes(
  point: LonLat,
  options: { fetchImpl?: FetchLike; signal?: AbortSignal; nowMs?: number; bus?: boolean; ferry?: boolean } = {},
): Promise<StationTimes | null> {
  const nowMs = options.nowMs ?? Date.now();
  const url = stationTimesUrl(point, options.bus, options.ferry);
  const cached = cachedStationTimes(point, nowMs, options.bus, options.ferry);
  if (cached !== undefined) return cached;
  if (options.signal) return fetchTimes(url, nowMs, options);
  const going = asking.get(url);
  if (going && Math.abs(nowMs - going.atMs) < TIMES_TTL_MS) return going.answer;
  const asked = { atMs: nowMs, answer: fetchTimes(url, nowMs, options) };
  asking.set(url, asked);
  void asked.answer.finally(() => asking.get(url) === asked && asking.delete(url));
  return asked.answer;
}

async function fetchTimes(url: string, nowMs: number, options: { fetchImpl?: FetchLike; signal?: AbortSignal }): Promise<StationTimes | null> {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  let value: StationTimes | null = null;
  try {
    const response = await fetchImpl(url, { headers: { Accept: "application/json" }, signal: options.signal });
    if (response.ok) {
      const body: unknown = await response.json();
      value = looksLikeTimes(body) ? { ...body, arrivals: arrivalsOf(body) } : null;
    }
  } catch {
    // An aborted request is not remembered: the next card asks again.
    if (options.signal?.aborted) return null;
  }
  cache.set(url, { atMs: nowMs, value });
  return value;
}

/** For tests: forget every answer. */
export function clearStationTimes(): void {
  cache.clear();
  asking.clear();
}

/**
 * A station card's times (railInteraction.ts), one line per transit line: the words shown with their emoji (or a line's
 * colour chip) are aria-hidden, and a screen reader reads the same line in words ("Red Line every 8 minutes,
 * scheduled"). Here, with the times' code, so the first load does not carry it.
 */
export function fillTimes(list: HTMLElement, rows: readonly TimesRow[]): void {
  list.replaceChildren(
    ...rows.map((row) => {
      const item = document.createElement("li");
      // A credit (WMATA's live one, an agency's timetable credit) in small text, last.
      if (row.key.startsWith("credit")) item.className = "station-credit";
      if (row.lang) item.lang = row.lang;
      if (row.terms) {
        const link = document.createElement("a");
        link.href = row.terms;
        link.textContent = row.shown;
        link.addEventListener("click", keepPlanForTerms);
        item.append(link);
        return item;
      }
      const shown = document.createElement("span");
      shown.setAttribute("aria-hidden", "true");
      shown.textContent = row.shown;
      // A line's colour as a chip, as Metro's line has its 🔴 (the T's Red, Blue and Silver).
      if (row.color) {
        const chip = document.createElement("span");
        chip.className = "station-swatch";
        chip.style.backgroundColor = row.color;
        shown.prepend(chip, " ");
      }
      const spoken = document.createElement("span");
      spoken.className = "visually-hidden";
      spoken.textContent = row.spoken;
      item.append(shown, spoken);
      return item;
    }),
  );
  list.hidden = rows.length === 0;
}
