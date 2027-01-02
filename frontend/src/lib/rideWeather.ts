/**
 * The ride weather sheet's issues (Stephen 2026-12-03): "anything weather related that affects the ride with the more
 * urgent stuff front and center. Go no go varies by a lot. Some people wouldn't ride with a chance of drizzle, others
 * bike in Antarctica." So: facts and what they do to a rider, ranked by urgency, never a verdict.
 *
 * The numbers come by the hour from the server (POST /api/weather/hours, core.ride_weather): Open-Meteo's forecast and
 * the NWS's Wet Bulb Globe Temperature, at a few points along the line, from yesterday to two days ahead. Each point is
 * read at the hour the rider gets there, leaving at `startMs`, so the sheet's Leaving time moves without asking again.
 *
 * Thresholds and their sources: /mnt/project-files/plans/weather-popup/research-thresholds.md and research-cold.md
 * (also the PR). Each is LITERATURE (agency or study), OUR DEFAULT (unmeasured), or the owner's own line; none is law.
 */

import { haversineM, type LonLat } from "./geo.ts";
import { formatMileRange, formatMilePost, formatSpeed, formatSpeedOneUnit, KMH_PER_MPH, METRES_PER_MILE } from "./format.ts";
import { t } from "./i18n.ts";
import { lightClock } from "./lightTimes.ts";
import { metricFirst } from "./units.ts";
import { distinctAlerts, type WeatherAlert } from "./weather.ts";
import { zoneAt } from "./zones.ts";

/** One cell's hours as the server answers them (core.ride_weather.HOURLY and GRID_FIELDS). */
export interface HourCell {
  time: number[];
  temp_f: (number | null)[];
  dew_f: (number | null)[];
  wind_mph: (number | null)[];
  gust_mph: (number | null)[];
  wind_from: (number | null)[];
  rain_in: (number | null)[];
  rain_pct: (number | null)[];
  snow_in: (number | null)[];
  /** New snow in each hour, inches (core.ride_weather); absent from an older server. */
  snowfall_in?: (number | null)[];
  code: (number | null)[];
  vis_mi: (number | null)[];
  wbgt_f: (number | null)[];
  thunder_pct: (number | null)[];
  /** The hour's drying (FAO-56 reference evapotranspiration), inches; absent from answers before v0.35.1. */
  et_in?: (number | null)[];
}

/** The tide station nearest the line (core.tides, Stephen 2026-12-05): its highs and lows, and where the line passes it. */
export interface TideReport {
  station: string;
  /** Metres along the line where it passes nearest the station. */
  alongM: number;
  /** Unix seconds; high or low. */
  events: { t: number; high: boolean }[];
}

export interface HoursReport {
  cells: HourCell[];
  /** Where the line runs by tidal water; absent or null elsewhere. */
  tide?: TideReport | null;
  /** Each point's cell, or null past the map's edge. */
  at: (number | null)[];
  /** Unix seconds the server asked. */
  checked: number;
  unchecked: string[];
}

/** A point along the line: where, how far along, the seconds from the start to it, and the way the line runs there. */
export interface LinePoint {
  lon: number;
  lat: number;
  alongM: number;
  seconds: number;
  bearing: number;
}

export type IssueKind = "alert" | "thunder" | "ice" | "heat" | "frostbite" | "coldwet" | "rain" | "wind" | "snow" | "cold" | "fog" | "body" | "tide" | "wet";

/** One issue: the lower the rank, the more urgent. `measure` is the value strip's figure for that issue. */
export interface Issue {
  kind: IssueKind;
  rank: number;
  /** The line shown: what, when, where. */
  text: string;
  /** What it does to a rider, for the top tiers only (Stephen's open question 2: kept for ice and top heat/cold). */
  effect?: string;
  /** A short description of what it does, for the folded rows (Stephen 2026-12-05): `effect` where there is one. */
  about?: string;
  /** Milliseconds when the rider first meets it. */
  at: number;
  /** An NWS alert merged in: our number, their link. */
  alert?: WeatherAlert;
  /** How likely this issue makes ice or snow under the wheels (`winterLevel`); absent on every other issue. */
  winter?: WinterLevel;
  /**
   * On "Ice possible": the moisture that makes it (`recentMoisture`) and the air then, for the ice card's reasons.
   * Absent after snow: the card says the line itself.
   */
  iceCause?: { cause: "rain" | "melt" | "frost"; temp: number };
}

/**
 * How likely ice or snow is on the ride, which scales what the route pays for steep descents and bridges (the owner,
 * 2026-12-06: "That penalty will change by probability of winter weather"; core RouteIn `ice`). OUR DEFAULT: "possible"
 * near freezing (33 to 34 °F) after rain, melt or frost; "likely" at or below 32 °F after them, or snow on the ground;
 * "expected" in freezing rain or under an NWS ice or winter storm alert.
 */
export type WinterLevel = "possible" | "likely" | "expected";
const WINTER_ORDER: readonly WinterLevel[] = ["possible", "likely", "expected"];
/**
 * NWS alerts that say ice or snow is on the ground or falling. Freezing rain, drizzle and fog ice the road; Freezing
 * Spray is a marine alert (ice on ships) and is not one (review 2026-12-06).
 */
const WINTER_ALERT = /Freezing (?:Rain|Drizzle|Fog)|Ice Storm|Winter Storm|Winter Weather|Blizzard|Snow Squall|Lake Effect Snow/;

/**
 * The ride's winter level: the highest any of its issues says, or riders' fresh reports on the route do (`reports`, the
 * plan's `winter_reports`; lib/rideWinter.ts), null where neither does.
 */
export function winterLevel(sheet: Pick<RideWeather, "issues">, reports?: WinterLevel | null): WinterLevel | null {
  let best = reports ? WINTER_ORDER.indexOf(reports) : -1;
  for (const issue of sheet.issues) if (issue.winter) best = Math.max(best, WINTER_ORDER.indexOf(issue.winter));
  return best < 0 ? null : WINTER_ORDER[best];
}

export interface StripCell {
  at: number;
  value: string;
  over: boolean;
}

/** One line of the summary of every weather part over the ride (Stephen 2026-12-05), hazard or not. */
export interface SummaryRow {
  kind: "temp" | "chill" | "heat" | "rain" | "past" | "wind" | "tide";
  label: string;
  value: string;
}

/** The air by the hour, read where the rider is at that hour (before and after the ride: at the start and the end). */
export interface TempPoint {
  at: number;
  f: number;
  /** Wind chill at riding speed, where the chart shows it (air at or below 50 °F on the ride); else null. */
  chill: number | null;
  /** The NWS's WBGT, where the chart shows it (a high of 70 °F or more); else null. */
  wbgt: number | null;
}

/** A break point drawn across the chart: one of the thresholds above, where the ride comes near it. */
export interface ChartBreak {
  f: number;
  series: "chill" | "wbgt";
  label: string;
}

export interface RideWeather {
  issues: Issue[];
  strip: { title: string; cells: StripCell[] } | null;
  /** Every part, as figures: the air, the feel, rain and wind (Stephen 2026-12-05: "all the others shown as a summary"). */
  summary: SummaryRow[];
  /** The temperature chart's hours, at least three; empty where the forecast has none. */
  temps: TempPoint[];
  /** The wind chill and WBGT break points the chart's lines come near (Stephen 2026-12-05). */
  breaks: ChartBreak[];
  window: string | null;
  /** When the ride starts and ends, milliseconds. */
  startMs: number;
  endMs: number;
  checked: number;
  /** Why the winter level is what it is (`winterWhy`), for the ice card; empty with no winter level. */
  winterWhy: string[];
}

/* --- thresholds ----------------------------------------------------------------------------------------------- */

/** WBGT, °F: NWS levels 2, 4 and 5 (also ACSM 2007, Army TB MED 507). LITERATURE. */
export const WBGT_ELEVATED = 82;
export const WBGT_HIGH = 88;
export const WBGT_EXTREME = 90;
/**
 * Wind chill at riding airspeed, °F (research-cold.md). Hands and face: 40 and 25 OUR DEFAULT (anchored to the ISO 11079
 * 15 °C finger limit and Kim 2026), 14 ECCC "moderate" (LITERATURE). Frostbite, air below freezing: 0 (NWS Sterling's
 * Cold Weather Advisory) and -18 (ECCC "high": skin freezes in 10 to 30 minutes), LITERATURE.
 */
export const HANDS_COOL = 40;
export const HANDS_NUMB = 25;
export const FACE_COVER = 14;
export const FROSTBITE = 0;
export const FROSTBITE_FAST = -18;
/** Ice possible: air at or below 34 °F after rain, melt or frost (the owner's line, 2026-10-29; fits FHWA and UW road-weather work). */
export const ICE_AIR_F = 34;
/** Rain, inches an hour: AMS moderate and heavy (LITERATURE); wet roads at 0.02 in or a 30% chance (OUR DEFAULT, NWS "chance"). */
export const RAIN_SOAKING = 0.1;
export const RAIN_HEAVY = 0.3;
export const RAIN_WET = 0.02;
export const RAIN_CHANCE = 30;
/**
 * Rain in the day before leaving (Stephen 2026-12-05: "rain over the last 24 hours or so matters, for fenders and of going
 * on natural trails ... or something to estimate standing water"). Water left = each hour's rain less that hour's drying
 * (ET0), never below none. Puddles likely from 0.1 in (2.5 mm) left; dirt trails soft from 0.1 in fallen: OUR DEFAULT
 * (unmeasured). Paved roads drain and dry before soil, so the second line names trails only.
 */
export const PAST_HOURS = 24;
export const PUDDLES_LEFT = 0.1;
export const TRAILS_SOFT = 0.1;
/** Thunder: NWS chance of thunder at 15% (OUR DEFAULT cut); WMO codes 95, 96, 99 are thunderstorms. */
export const THUNDER_PCT = 15;
const THUNDER_CODES = new Set([95, 96, 99]);
const FREEZING_CODES = new Set([56, 57, 66, 67]);
const SNOW_CODES = new Set([71, 73, 75, 77, 85, 86]);
/** Wind, mph: NWS Wind Advisory 31 sustained or 46 gusts (LITERATURE); strong 20 / 35 and gusty 25 OUR DEFAULT. */
export const WIND_ADVISORY = 31;
export const GUST_ADVISORY = 46;
export const WIND_STRONG = 20;
export const GUST_STRONG = 35;
export const GUST_BREEZY = 25;
/** A headwind from 12 mph (OUR DEFAULT: about Beaufort 3, where riders feel it as work). */
export const HEADWIND_BREEZY = 12;
/** Snow on the ground, inches (OUR DEFAULT); dense fog, miles (NWS Dense Fog Advisory). */
export const SNOW_DEPTH = 0.5;
export const FOG_MI = 0.25;
/** Cold and wet: air at or below 50 °F with rain on the ride (OUR DEFAULT; wet clothing loses heat fast). */
export const COLD_WET_F = 50;
/** A pace at or above this (mph) is sustained effort: the body warms once moving (OUR DEFAULT, Compendium of Physical Activities). */
export const EFFORT_MPH = 11;

/* --- numbers ------------------------------------------------------------------------------------------------- */

/** "24°F", or "-4°C" in metric mode: temperatures in the rider's units alone (a short line has no room for both). */
export function formatTemp(f: number): string {
  return metricFirst() ? `${Math.round(((f - 32) * 5) / 9)}°C` : `${Math.round(f)}°F`;
}

/** The temperature figure in a strip cell: "24°". */
export function formatTempShort(f: number): string {
  return metricFirst() ? `${Math.round(((f - 32) * 5) / 9)}°` : `${Math.round(f)}°`;
}

const mphText = (mph: number) => formatSpeed(mph * KMH_PER_MPH);

/** The NWS 2001 wind chill (°F, mph at 33 ft); the air itself where the formula does not apply. */
export function windChill(tempF: number, mph: number): number {
  if (tempF > 50 || mph <= 3) return tempF;
  const v = mph ** 0.16;
  return 35.74 + 0.6215 * tempF - 35.75 * v + 0.4275 * tempF * v;
}

/**
 * The wind a rider's face meets, as the 33 ft wind the NWS formula expects (research-cold.md, OUR DEFAULT): the rider's
 * own speed along `bearing` against two thirds of the forecast wind (its face-height share), scaled back by 1.5.
 */
export function ridingWind(paceMph: number, bearing: number, windMph: number, windFrom: number): number {
  const rad = (d: number) => (d * Math.PI) / 180;
  const riderX = paceMph * Math.sin(rad(bearing));
  const riderY = paceMph * Math.cos(rad(bearing));
  // The wind blows toward windFrom + 180.
  const windX = (2 / 3) * windMph * Math.sin(rad(windFrom + 180));
  const windY = (2 / 3) * windMph * Math.cos(rad(windFrom + 180));
  return Math.max(3, 1.5 * Math.hypot(riderX - windX, riderY - windY));
}

/** The forecast wind's part against the rider along `bearing`, mph (negative: behind). */
export function headwind(bearing: number, windMph: number, windFrom: number): number {
  return windMph * Math.cos(((windFrom - bearing) * Math.PI) / 180);
}

/* --- reading the hours ---------------------------------------------------------------------------------------- */

interface Moment {
  point: LinePoint;
  atMs: number;
  cell: HourCell;
  /** The nearest hour: temperature, wind, visibility, snow depth and WBGT hold at their time. */
  i: number;
  /**
   * The hour the moment falls in, by its end: Open-Meteo's rain, chance of rain, snowfall, gusts and storm or freezing
   * codes cover the hour before their time (open-meteo.com/en/docs). -1 past the forecast's end.
   */
  p: number;
}

/** The cell's hour nearest `ms`, or -1 where the forecast has none within an hour. */
function hourAt(cell: HourCell, ms: number): number {
  const s = ms / 1000;
  let best = -1;
  let gap = Infinity;
  for (let i = 0; i < cell.time.length; i++) {
    const d = Math.abs(cell.time[i] - s);
    if (d < gap) {
      gap = d;
      best = i;
    }
  }
  return gap <= 3600 ? best : -1;
}

const val = (xs: (number | null)[], i: number): number | null => (i >= 0 && i < xs.length && typeof xs[i] === "number" ? (xs[i] as number) : null);

/** New snow in an hour that holds 0.01 in of water, at Open-Meteo's 7 to 1. */
const SNOWFALL_WET_IN = 0.07;

/** Whether the forecast has snow falling in the moment's hour. */
const snowing = ({ cell, p }: Pick<Moment, "cell" | "p">): boolean => SNOW_CODES.has(val(cell.code, p) ?? -1) || (val(cell.snowfall_in ?? [], p) ?? 0) >= SNOWFALL_WET_IN;

/** The chance of snow in the moment's hour, where what may fall is snow: snow forecast, or none and the air at or below freezing. */
function snowChance(m: Moment): number | null {
  const chance = val(m.cell.rain_pct, m.p) ?? 0;
  const frozen = (val(m.cell.temp_f, m.i) ?? Infinity) <= 32 && (val(m.cell.rain_in, m.p) ?? 0) < 0.01 && !FREEZING_CODES.has(val(m.cell.code, m.p) ?? -1);
  return snowing(m) ? Math.max(1, chance) : frozen && chance >= RAIN_CHANCE ? chance : null;
}

/**
 * Rain or snow in the 24 hours up to the end of the moment's own hour, melt in the 24 before its nearest hour, or
 * frost in the 12 before it: what turns a freeze into ice. 24 hours (12 until the review of 2026-12-09), so an
 * afternoon's melt still counts at the next morning's refreeze; frost stays at 12, as it does not outlast its morning.
 * The hours, 0.01 in (the NWS's measurable rain) and the 2 °F frost spread are OUR DEFAULT, unmeasured.
 */
function recentMoisture({ cell, i, p }: Moment): "rain" | "snow" | "melt" | "frost" | null {
  for (let k = Math.max(0, i - 24); k <= Math.max(i, p); k++) {
    const rain = val(cell.rain_in, k) ?? 0;
    const snow = val(cell.snow_in, k) ?? 0;
    const temp = val(cell.temp_f, k);
    const dew = val(cell.dew_f, k);
    if (rain >= 0.01) return "rain";
    if ((val(cell.snowfall_in ?? [], k) ?? 0) >= SNOWFALL_WET_IN || (k === p && snowing({ cell, p }))) return "snow";
    if (k > i) break;
    if (snow > 0 && temp !== null && temp > 32) return "melt";
    if (k >= i - 12 && temp !== null && dew !== null && temp <= 32 && temp - dew <= 2) return "frost";
  }
  return null;
}

/** New snow under 0.1 in is not said (OUR DEFAULT): a dusting the forecast rounds to. */
const SNOWFALL_SAID_IN = 0.1;

/**
 * Why the ride's winter level is what it is, in plain lines (the owner, 2026-12-07: "Add more description as to why that
 * rating. Basically, there's been x inches of snow in the last 24h, conditions indicate black ice possible because y"):
 * the new snow of the 24 hours before the start, then each issue that set a winter level, the "Ice possible" one by its
 * cause, an NWS alert merged into one named after it. Open-Meteo's hourly `snowfall` is the hour ending at its time, so
 * the day before the start is the 24 hours that had ended by then. At most three lines.
 */
function winterWhy(ms: Moment[], issues: Issue[], startMs: number, checkedMs: number): string[] {
  const out: string[] = [];
  const first = ms[0];
  if (first?.cell.snowfall_in) {
    let fell = 0;
    for (let k = Math.max(0, first.p - 24); k < first.p; k++) fell += val(first.cell.snowfall_in, k) ?? 0;
    if (fell >= SNOWFALL_SAID_IN) {
      const amount = metricFirst() ? `${Math.round(fell * 25.4) / 10} cm` : `${Math.round(fell * 10) / 10} in`;
      // A start more than an hour off: the snow is forecast, not fallen.
      out.push(startMs - checkedMs > 3600_000 ? t("Snow in the 24 hours before the start: {amount}", { amount }) : t("Snow in the last 24 hours: {amount}", { amount }));
    }
  }
  for (const issue of issues) {
    if (!issue.winter) continue;
    const c = issue.iceCause;
    const said = { temp: c ? formatTemp(c.temp) : "" };
    const line = c ? (c.cause === "rain" ? t("Black ice possible: {temp} after rain in the last 24 hours", said) : c.cause === "melt" ? t("Black ice possible: {temp} after melting snow", said) : t("Black ice possible: {temp} with frost forming", said)) : issue.text;
    out.push(issue.alert && issue.kind !== "alert" ? `${line} (${issue.alert.event})` : line);
  }
  return out.slice(0, 3);
}

function moments(report: HoursReport, points: LinePoint[], startMs: number): Moment[] {
  const out: Moment[] = [];
  points.forEach((point, n) => {
    const c = report.at[n];
    const cell = c === null || c === undefined ? undefined : report.cells[c];
    if (!cell || cell.time.length === 0) return;
    const atMs = startMs + point.seconds * 1000;
    const i = hourAt(cell, atMs);
    const p = cell.time.findIndex((s) => s * 1000 > atMs && s * 1000 <= atMs + 3_600_000);
    if (i >= 0) out.push({ point, atMs, cell, i, p });
  });
  return out;
}

/** At the ride's own start, where "when" says it all: "from the start", not "from the start, at the start". */
const atStart = (m: Moment, first: Moment) => m.point.alongM - first.point.alongM < 160;
const where = (m: Moment, first: Moment, riding: boolean) => (atStart(m, first) ? (riding ? t("here") : t("at the start")) : t("near {mile}", { mile: formatMilePost(m.point.alongM) }));

const when = (m: Moment, startMs: number, riding: boolean) => (m.atMs - startMs < 10 * 60_000 ? (riding ? t("now") : t("from the start")) : t("from {time}", { time: lightClock(m.atMs, zoneAt([m.point.lon, m.point.lat])) }));

/** The rain in the day before leaving where it was wettest along the line: how much fell, how much is left undried, when it stopped. */
interface PastRain {
  fell: number;
  left: number;
  /** Milliseconds the last measurable hour of it ended; null when none fell. */
  endedMs: number | null;
}

function pastRain(ms: Moment[], startMs: number): PastRain | null {
  let worst: PastRain | null = null;
  for (const cell of new Set(ms.map((m) => m.cell))) {
    let fell = 0;
    let left = 0;
    let endedMs: number | null = null;
    let hours = 0;
    for (let k = 0; k < cell.time.length; k++) {
      // Open-Meteo's rain at an hour is the hour before it: the hours ending after a day before leaving, up to leaving.
      const endMs = cell.time[k] * 1000;
      if (endMs <= startMs - PAST_HOURS * 3_600_000 || endMs > startMs) continue;
      const rain = val(cell.rain_in, k);
      if (rain === null) continue;
      hours++;
      fell += rain;
      left = Math.max(0, left + rain - (cell.et_in ? (val(cell.et_in, k) ?? 0) : 0));
      if (rain >= 0.01) endedMs = endMs;
    }
    if (hours < PAST_HOURS / 2) continue; // too little of the day on record to say
    // The worst tier first (standing water, then soft trails), then the most fallen (re-check: a damp cell must not hide a soaked one).
    const tier = (x: { fell: number; left: number }) => (x.left >= PUDDLES_LEFT ? 2 : x.fell >= TRAILS_SOFT ? 1 : 0);
    const here = { fell, left, endedMs };
    if (worst === null || tier(here) > tier(worst) || (tier(here) === tier(worst) && fell > worst.fell)) worst = here;
  }
  return worst;
}

/* --- the issues ---------------------------------------------------------------------------------------------- */

interface Found {
  kind: IssueKind;
  rank: number;
  text: string;
  effect?: string;
  at: number;
  winter?: WinterLevel;
}

function findIssues(ms: Moment[], startMs: number, paceMph: number, riding = false): Found[] {
  if (ms.length === 0) return [];
  const first = ms[0];
  const out: Found[] = [];
  const firstWhere = <T,>(test: (m: Moment) => T | null | undefined | false): [Moment, T] | null => {
    for (const m of ms) {
      const got = test(m);
      if (got !== null && got !== undefined && got !== false) return [m, got as T];
    }
    return null;
  };

  // Thunder: a storm forecast where the rider is, or a chance of it.
  const storm = firstWhere((m) => THUNDER_CODES.has(val(m.cell.code, m.p) ?? -1));
  if (storm) {
    out.push({ kind: "thunder", rank: 0, at: storm[0].atMs, text: !riding && atStart(storm[0], first) ? t("Thunderstorm on the route {when}", { when: when(storm[0], startMs, riding) }) : t("Thunderstorm on the route {when}, {where}", { when: when(storm[0], startMs, riding), where: where(storm[0], first, riding) }), effect: t("Lightning can strike if you hear thunder. NWS: 30 min indoors after the last thunder.") });
  } else {
    const chance = firstWhere((m) => {
      // The NWS's chance is stamped at the hour's start.
      const p = val(m.cell.thunder_pct, m.p - 1) ?? 0;
      return p >= THUNDER_PCT ? p : null;
    });
    if (chance) out.push({ kind: "thunder", rank: 8, at: chance[0].atMs, text: t("Thunderstorms possible {when} ({pct}%)", { when: when(chance[0], startMs, riding), pct: Math.round(chance[1]) }) });
  }

  // Ice.
  const glaze = firstWhere((m) => FREEZING_CODES.has(val(m.cell.code, m.p) ?? -1));
  if (glaze) {
    out.push({ kind: "ice", rank: 1, at: glaze[0].atMs, text: !riding && atStart(glaze[0], first) ? t("Freezing rain {when}", { when: when(glaze[0], startMs, riding) }) : t("Freezing rain {when}, {where}", { when: when(glaze[0], startMs, riding), where: where(glaze[0], first, riding) }), effect: t("Ice coats every surface. Tires have almost no grip."), winter: "expected" });
  } else {
    const ice = firstWhere((m) => {
      const temp = val(m.cell.temp_f, m.i);
      return temp !== null && temp <= ICE_AIR_F && recentMoisture(m) ? temp : null;
    });
    const cause = ice ? recentMoisture(ice[0]) : null;
    if (ice) out.push({ kind: "ice", rank: 3, at: ice[0].atMs, text: cause === "snow" ? t("Ice possible {when}: {temp} after snow", { when: when(ice[0], startMs, riding), temp: formatTemp(ice[1]) }) : t("Ice possible {when}: {temp} after rain, melt or frost", { when: when(ice[0], startMs, riding), temp: formatTemp(ice[1]) }), effect: t("Black ice looks like wet pavement. Bridges, boardwalks and shade freeze first."), winter: ice[1] <= 32 ? "likely" : "possible", ...(cause && cause !== "snow" ? { iceCause: { cause, temp: ice[1] } } : {}) });
  }

  // Heat: the NWS's WBGT where the rider is.
  const hottest = ms.reduce<[Moment, number] | null>((best, m) => {
    const w = val(m.cell.wbgt_f, m.i);
    return w !== null && (best === null || w > best[1]) ? [m, w] : best;
  }, null);
  if (hottest && hottest[1] >= WBGT_ELEVATED) {
    const tier = hottest[1] >= WBGT_EXTREME ? "extreme" : hottest[1] >= WBGT_HIGH ? "high" : "elevated";
    const reach = firstWhere((m) => (val(m.cell.wbgt_f, m.i) ?? 0) >= WBGT_ELEVATED);
    const at = reach ? reach[0] : hottest[0];
    const word = tier === "extreme" ? t("extreme") : tier === "high" ? t("high") : t("elevated");
    out.push({
      kind: "heat",
      rank: tier === "extreme" ? 2 : tier === "high" ? 4 : 7,
      at: at.atMs,
      text: t("Heat: WBGT {temp} ({word}) {when}", { temp: formatTemp(hottest[1]), word, when: when(at, startMs, riding) }),
      effect: tier === "extreme" ? t("Your body cannot shed the heat; it keeps warming as you ride.") : tier === "high" ? t("Heat illness can start mid-ride, even if you are fit.") : undefined,
    });
  }

  // Cold at riding speed: frostbite, then cold and wet, then hands and face, then the body.
  const chills = ms.map((m) => {
    const temp = val(m.cell.temp_f, m.i);
    const wind = val(m.cell.wind_mph, m.i) ?? 0;
    const from = val(m.cell.wind_from, m.i) ?? 0;
    return temp === null ? null : { m, temp, chill: windChill(temp, ridingWind(paceMph, m.point.bearing, wind, from)) };
  });
  const coldest = chills.reduce<(typeof chills)[number]>((best, c) => (c && (!best || c.chill < best.chill) ? c : best), null);
  // Each line's time is the first moment over its own mark (the easier window's "until" counts from it); its figure is the worst.
  const firstChill = (over: (c: NonNullable<(typeof chills)[number]>) => boolean) => chills.find((c) => c !== null && over(c))?.m.atMs ?? startMs;
  if (coldest && coldest.temp < 32 && coldest.chill <= FROSTBITE) {
    const fast = coldest.chill <= FROSTBITE_FAST;
    out.push({ kind: "frostbite", rank: fast ? 2 : 4, at: firstChill((c) => c.temp < 32 && c.chill <= FROSTBITE), text: t("Frostbite possible: wind chill {temp} at riding speed, {where}", { temp: formatTemp(coldest.chill), where: where(coldest.m, first, riding) }), effect: fast ? t("Exposed skin can freeze in 10 to 30 minutes.") : t("Exposed skin gets dangerously cold on a long ride.") });
  }
  const coldWet = firstWhere((m) => {
    const temp = val(m.cell.temp_f, m.i);
    return temp !== null && temp <= COLD_WET_F && (val(m.cell.rain_in, m.p) ?? 0) >= 0.01 ? temp : null;
  });
  if (coldWet) out.push({ kind: "coldwet", rank: 6, at: coldWet[0].atMs, text: t("Cold and wet: {temp} in the rain {when}", { temp: formatTemp(coldWet[1]), when: when(coldWet[0], startMs, riding) }) });
  if (coldest && coldest.chill <= HANDS_COOL && !(coldest.temp < 32 && coldest.chill <= FROSTBITE)) {
    const tier = coldest.chill <= FACE_COVER ? 0 : coldest.chill <= HANDS_NUMB ? 1 : 2;
    const what = tier === 0 ? t("Cold on hands and face: exposed skin stings") : tier === 1 ? t("Cold on hands and face: fingers and toes go numb") : t("Cold on the hands: fingers cool");
    out.push({ kind: "cold", rank: tier === 0 ? 7 : tier === 1 ? 9 : 13, at: firstChill((c) => c.chill <= HANDS_COOL), text: what, effect: tier < 2 ? t("Wind chill at riding speed {temp}, {where}. Air {air}.", { temp: formatTemp(coldest.chill), where: where(coldest.m, first, riding), air: formatTemp(coldest.temp) }) : undefined });
  }
  // The body line: 45 °F and 20 °F are OUR DEFAULT (research-cold.md: riders at effort stay warm in the core above about 20 °F).
  if (coldest && coldest.temp <= 45) {
    const text = coldest.temp <= 20 ? t("Body: cold even at effort") : paceMph >= EFFORT_MPH ? t("Body warms once moving; stops and descents chill") : t("Body stays cool at an easy pace");
    out.push({ kind: "body", rank: 14, at: startMs, text });
  }

  // Rain.
  const wettest = ms.reduce<[Moment, number] | null>((best, m) => {
    const r = val(m.cell.rain_in, m.p) ?? 0;
    return best === null || r > best[1] ? [m, r] : best;
  }, null);
  if (wettest && wettest[1] >= RAIN_SOAKING) {
    const heavy = wettest[1] > RAIN_HEAVY;
    const start = firstWhere((m) => (val(m.cell.rain_in, m.p) ?? 0) >= RAIN_SOAKING)?.[0] ?? wettest[0];
    const amount = metricFirst() ? `${Math.round(wettest[1] * 25.4)} mm` : `${wettest[1].toFixed(1)} in`;
    out.push({ kind: "rain", rank: heavy ? 5 : 8, at: start.atMs, text: heavy ? !riding && atStart(start, first) ? t("Heavy rain {when}: {amount} an hour", { when: when(start, startMs, riding), amount }) : t("Heavy rain {when}, {where}: {amount} an hour", { when: when(start, startMs, riding), where: where(start, first, riding), amount }) : !riding && atStart(start, first) ? t("Soaking rain {when}: {amount} an hour", { when: when(start, startMs, riding), amount }) : t("Soaking rain {when}, {where}: {amount} an hour", { when: when(start, startMs, riding), where: where(start, first, riding), amount }) });
  } else {
    const wet = firstWhere((m) => {
      const r = val(m.cell.rain_in, m.p) ?? 0;
      const p = val(m.cell.rain_pct, m.p) ?? 0;
      return r >= RAIN_WET || (p >= RAIN_CHANCE && snowChance(m) === null) ? Math.max(1, p) : null;
    });
    if (wet) out.push({ kind: "rain", rank: 13, at: wet[0].atMs, text: t("Rain possible {when} ({pct}%): wet roads", { when: when(wet[0], startMs, riding), pct: Math.round(wet[1]) }) });
  }

  // Rain already fallen: standing water, soft dirt trails.
  const past = pastRain(ms, startMs);
  if (past && past.endedMs !== null) {
    const amount = rainAmount(past.fell);
    const ended = lightClock(past.endedMs);
    if (past.left >= PUDDLES_LEFT) out.push({ kind: "wet", rank: 12, at: startMs, text: t("Standing water likely: {amount} of rain in the last day, ended {time}", { amount, time: ended }) });
    else if (past.fell >= TRAILS_SOFT) out.push({ kind: "wet", rank: 14, at: startMs, text: t("Dirt trails may be soft: {amount} of rain in the last day, ended {time}", { amount, time: ended }) });
  }

  // Wind: gusts anywhere, and the headwind along the line.
  const gustiest = ms.reduce<[Moment, number, number] | null>((best, m) => {
    const g = val(m.cell.gust_mph, m.p) ?? 0;
    const w = val(m.cell.wind_mph, m.i) ?? 0;
    return best === null || g > best[1] ? [m, g, w] : best;
  }, null);
  if (gustiest) {
    const [m, gust, wind] = gustiest;
    const rank = wind >= WIND_ADVISORY || gust >= GUST_ADVISORY ? 6 : wind >= WIND_STRONG || gust >= GUST_STRONG ? 10 : gust >= GUST_BREEZY ? 12 : -1;
    const onset = firstWhere((x) => (val(x.cell.gust_mph, x.p) ?? 0) >= GUST_BREEZY || (val(x.cell.wind_mph, x.i) ?? 0) >= WIND_STRONG)?.[0] ?? m;
    if (rank >= 0) out.push({ kind: "wind", rank, at: onset.atMs, text: t("Gusts to {speed} {when}", { speed: mphText(gust), when: when(onset, startMs, riding) }), effect: rank === 6 ? t("Gusts can unbalance a bike. Branches fall on wooded trails.") : undefined });
  }
  const head = headwindStretch(ms);
  if (head) out.push({ kind: "wind", rank: 13, at: head.at, text: t("Headwind {speed}, {range}", { speed: mphText(head.mph), range: formatMileRange(head.fromM, head.toM) }) });

  // Snow falling, or a chance of it; snow on the ground; fog.
  const falls = firstWhere((m) => snowing(m));
  if (falls) out.push({ kind: "snow", rank: 8, at: falls[0].atMs, text: !riding && atStart(falls[0], first) ? t("Snow {when}", { when: when(falls[0], startMs, riding) }) : t("Snow {when}, {where}", { when: when(falls[0], startMs, riding), where: where(falls[0], first, riding) }) });
  else {
    const chance = firstWhere(snowChance);
    if (chance) out.push({ kind: "snow", rank: 13, at: chance[0].atMs, text: t("Snow possible {when} ({pct}%)", { when: when(chance[0], startMs, riding), pct: Math.round(chance[1]) }) });
  }
  const snow = firstWhere((m) => {
    const s = val(m.cell.snow_in, m.i) ?? 0;
    return s >= SNOW_DEPTH ? s : null;
  });
  if (snow) out.push({ kind: "snow", rank: 9, at: snow[0].atMs, text: t("Snow on the ground ({depth}): unplowed trails and shoulders", { depth: metricFirst() ? `${Math.round(snow[1] * 2.54)} cm` : `${Math.round(snow[1])} in` }), winter: "likely" });
  const fog = firstWhere((m) => {
    const v = val(m.cell.vis_mi, m.i);
    return v !== null && v <= FOG_MI ? v : null;
  });
  if (fog) out.push({ kind: "fog", rank: 11, at: fog[0].atMs, text: !riding && atStart(fog[0], first) ? t("Dense fog {when}", { when: when(fog[0], startMs, riding) }) : t("Dense fog {when}, {where}", { when: when(fog[0], startMs, riding), where: where(fog[0], first, riding) }) });
  return out;
}

/** The longest stretch with a headwind of at least `HEADWIND_BREEZY` mph, if it is a quarter of the ride or more. */
function headwindStretch(ms: Moment[]): { mph: number; fromM: number; toM: number; at: number } | null {
  if (ms.length < 2) return null;
  const total = ms[ms.length - 1].point.alongM - ms[0].point.alongM;
  type Stretch = { mph: number; fromM: number; toM: number; at: number };
  let best = null as Stretch | null;
  let run = null as Stretch | null;
  for (let k = 0; k < ms.length - 1; k++) {
    const m = ms[k];
    const h = headwind(m.point.bearing, val(m.cell.wind_mph, m.i) ?? 0, val(m.cell.wind_from, m.i) ?? 0);
    if (h >= HEADWIND_BREEZY) {
      const prev: Stretch | null = run;
      run = prev ? { mph: Math.max(prev.mph, h), fromM: prev.fromM, toM: ms[k + 1].point.alongM, at: prev.at } : { mph: h, fromM: m.point.alongM, toM: ms[k + 1].point.alongM, at: m.atMs };
      if (!best || run.toM - run.fromM > best.toM - best.fromM) best = run;
    } else run = null;
  }
  return best && total > 0 && (best.toM - best.fromM) / total >= 0.25 ? best : null;
}

/** NWS alerts merged into our own line for the same hazard (our number, their link); the rest are issues of their own. */
const MERGES: [RegExp, IssueKind[]][] = [
  [/Heat/, ["heat"]],
  [/Wind Chill|Cold Weather|Extreme Cold/, ["frostbite", "cold"]],
  [/Wind Advisory|High Wind/, ["wind"]],
  [/Freezing (?:Rain|Drizzle|Fog)|Ice Storm|Winter Weather/, ["ice"]],
  [/Fog/, ["fog"]],
  [/Thunderstorm/, ["thunder"]],
];

function withAlerts(found: Found[], alerts: readonly WeatherAlert[], startMs: number): Issue[] {
  const issues: Issue[] = found.map((f) => ({ ...f }));
  for (const alert of distinctAlerts(alerts, startMs)) {
    const kinds = MERGES.find(([re]) => re.test(alert.event))?.[1];
    const ours = kinds ? issues.find((i) => kinds.includes(i.kind) && !i.alert) : undefined;
    const urgent = alert.severity === "Extreme" || alert.severity === "Severe";
    const winter = WINTER_ALERT.test(alert.event) ? ("expected" as const) : undefined;
    if (ours) {
      ours.alert = alert;
      if (winter) ours.winter = winter;
      // A Severe or Extreme warning leads, whatever our own line's rank; any other alert ranks at least as an alert of
      // its own would (11), so an NWS alert is never left off the line before Start (v0.34.0 review).
      ours.rank = Math.min(ours.rank, urgent ? -1 : 11);
      continue;
    }
    const onset = alert.onset ? Date.parse(alert.onset) : NaN;
    issues.push({ kind: "alert", rank: urgent ? -1 : 11, at: Number.isFinite(onset) ? Math.max(onset, startMs) : startMs, text: alert.event, alert, ...(winter ? { winter } : {}) });
  }
  return issues.sort((a, b) => a.rank - b.rank || a.at - b.at);
}

/* --- the strip and the window --------------------------------------------------------------------------------- */

/** The lead's own figure at four moments over the ride: start, two between, finish. */
function strip(lead: Issue | undefined, ms: Moment[], paceMph: number): RideWeather["strip"] {
  const kind = lead?.kind;
  // The air has its own chart (Stephen 2026-12-05), so a lead without a figure of its own has no strip.
  if (ms.length === 0 || !(kind === "heat" || kind === "cold" || kind === "frostbite" || kind === "wind" || kind === "rain" || kind === "thunder")) return null;
  const pick = [0, Math.round((ms.length - 1) / 3), Math.round((2 * (ms.length - 1)) / 3), ms.length - 1].filter((v, i, a) => a.indexOf(v) === i).map((k) => ms[k]);
  const figure = (m: Moment): [number | null, boolean] => {
    if (kind === "heat") {
      const w = val(m.cell.wbgt_f, m.i);
      return [w, w !== null && w >= WBGT_ELEVATED];
    }
    if (kind === "cold" || kind === "frostbite") {
      const temp = val(m.cell.temp_f, m.i);
      if (temp === null) return [null, false];
      const c = windChill(temp, ridingWind(paceMph, m.point.bearing, val(m.cell.wind_mph, m.i) ?? 0, val(m.cell.wind_from, m.i) ?? 0));
      return [c, c <= HANDS_NUMB];
    }
    if (kind === "wind") {
      const g = val(m.cell.gust_mph, m.p);
      return [g, g !== null && g >= GUST_BREEZY];
    }
    if (kind === "rain" || kind === "thunder") {
      const p = val(m.cell.rain_pct, m.p);
      return [p, p !== null && p >= RAIN_CHANCE];
    }
    return [null, false];
  };
  const cells = pick.flatMap((m) => {
    const [v, over] = figure(m);
    if (v === null) return [];
    const value = kind === "wind" ? String(Math.round(metricFirst() ? v * KMH_PER_MPH : v)) : kind === "rain" || kind === "thunder" ? `${Math.round(v)}%` : formatTempShort(v);
    return [{ at: m.atMs, value, over }];
  });
  if (cells.length === 0) return null;
  const title =
    kind === "heat"
      ? t("WBGT over the ride")
      : kind === "cold" || kind === "frostbite"
        ? t("Wind chill at riding speed")
        : kind === "wind"
          ? metricFirst()
            ? t("Gusts over the ride (km/h)")
            : t("Gusts over the ride (mph)")
          : t("Chance of rain over the ride");
  return { title, cells };
}

/**
 * Whether the words of `CLEAR` are true over these moments. "Dry", "No thunder" and the like need the hazard gone at
 * any rank; "Milder" and "Calmer" only compare with the lead's rank.
 */
function clearOver(kind: IssueKind, rank: number, ms: Moment[], startMs: number, paceMph: number, riding: boolean): boolean {
  // Freezing air with no moisture on record has no ice line, but is not "above 34°F".
  if (kind === "ice" && ms.some((m) => (val(m.cell.temp_f, m.i) ?? 0) <= ICE_AIR_F)) return false;
  // Rain that has turned to snow is not "dry".
  if ((kind === "rain" || kind === "coldwet") && ms.some((m) => snowChance(m) !== null)) return false;
  const kinds: IssueKind[] = kind === "rain" || kind === "coldwet" ? ["rain", "coldwet"] : kind === "cold" ? ["cold", "frostbite"] : [kind];
  return !findIssues(ms, startMs, paceMph, riding).some((f) => kinds.includes(f.kind) && ((kind !== "cold" && kind !== "wind") || f.rank <= rank));
}

const CLEAR: Partial<Record<IssueKind, () => string>> = {
  heat: () => (metricFirst() ? t("WBGT under 28°C") : t("WBGT under 82°F")),
  cold: () => t("Milder on the hands"),
  frostbite: () => t("No frostbite risk"),
  ice: () => (metricFirst() ? t("Above 1°C") : t("Above 34°F")),
  rain: () => t("Dry"),
  coldwet: () => t("Dry"),
  thunder: () => t("No thunder"),
  wind: () => t("Calmer wind"),
  fog: () => t("Clear of fog"),
};

/**
 * The easier window, as a fact (no verdict): "Dry until 5 PM" when the hazard starts after leaving; else the first later
 * hour, within 12, whose whole ride is clear of it: "WBGT under 82°F leaving at 6 PM".
 */
function easierWindow(lead: Issue | undefined, report: HoursReport, points: LinePoint[], startMs: number, paceMph: number, riding: boolean): string | null {
  // No window under a Severe or Extreme NWS warning: it runs to its own end, which the notice gives.
  if (!lead || lead.rank < 0 || lead.kind === "alert" || lead.kind === "snow" || lead.kind === "body") return null;
  const clearOf = CLEAR[lead.kind];
  if (!clearOf) return null;
  const clear = clearOf();
  const { kind, rank, at } = lead;
  const before = at - startMs >= 15 * 60_000 ? moments(report, points, startMs).filter((m) => m.atMs < at) : [];
  if (before.length > 0 && clearOver(kind, rank, before, startMs, paceMph, riding)) return t("{clear} until {time}", { clear, time: lightClock(at) });
  const hour = 3_600_000;
  // Up to 12 hours later (OUR DEFAULT: the same day's ride).
  for (let later = Math.ceil(startMs / hour) * hour; later <= startMs + 12 * hour; later += hour) {
    if (later <= startMs) continue;
    const ms = moments(report, points, later);
    if (ms.length < points.length || ms.some((m) => m.p < 0)) return null; // past the forecast's end
    if (clearOver(kind, rank, ms, later, paceMph, riding)) return t("{clear} leaving at {time}", { clear, time: lightClock(later) });
  }
  return null;
}

/* --- the summary and the chart --------------------------------------------------------------------------------- */

/** An hour's rain: "0.05 in", "0.3 in", or "2 mm". */
function rainAmount(inches: number): string {
  return metricFirst() ? `${Math.max(1, Math.round(inches * 25.4))} mm` : `${inches < 0.1 ? inches.toFixed(2) : inches.toFixed(1)} in`;
}

/**
 * Every part over the ride as figures, hazard or not: the air's range, the feel (wind chill at riding speed from 50 °F
 * down, WBGT from 70 °F up: OUR DEFAULT, where each starts to matter), rain and wind.
 */
function summarize(ms: Moment[], startMs: number, paceMph: number): SummaryRow[] {
  if (ms.length === 0) return [];
  const nums = (pick: (m: Moment) => number | null) => ms.map(pick).filter((v): v is number => v !== null);
  const rows: SummaryRow[] = [];
  const temps = nums((m) => val(m.cell.temp_f, m.i));
  if (temps.length > 0) {
    const low = Math.min(...temps);
    const high = Math.max(...temps);
    rows.push({ kind: "temp", label: t("Temperature"), value: formatTemp(low) === formatTemp(high) ? formatTemp(low) : t("{from} to {to}", { from: formatTemp(low), to: formatTemp(high) }) });
    if (low <= COLD_WET_F) {
      const chill = Math.min(...ms.map((m) => {
        const temp = val(m.cell.temp_f, m.i);
        return temp === null ? Infinity : windChill(temp, ridingWind(paceMph, m.point.bearing, val(m.cell.wind_mph, m.i) ?? 0, val(m.cell.wind_from, m.i) ?? 0));
      }));
      if (Number.isFinite(chill)) rows.push({ kind: "chill", label: t("Wind chill at riding speed"), value: formatTemp(chill) });
    }
    const wbgt = nums((m) => val(m.cell.wbgt_f, m.i));
    if (high >= 70 && wbgt.length > 0) rows.push({ kind: "heat", label: t("Heat (WBGT)"), value: formatTemp(Math.max(...wbgt)) });
  }
  const pct = Math.max(0, ...nums((m) => val(m.cell.rain_pct, m.p)));
  const rate = Math.max(0, ...nums((m) => val(m.cell.rain_in, m.p)));
  const snow = rate < 0.01 && ms.some((m) => snowChance(m) !== null);
  // Snow forecast with no chance given has no figure to show, and is never "Dry".
  if ((!snow || pct >= 10) && (nums((m) => val(m.cell.rain_pct, m.p)).length > 0 || nums((m) => val(m.cell.rain_in, m.p)).length > 0)) rows.push({
    kind: "rain",
    label: snow ? t("Snow") : t("Rain"),
    value: rate >= 0.01 ? t("{pct}% chance, up to {amount} an hour", { pct: Math.round(pct), amount: rainAmount(rate) }) : pct >= 10 ? t("{pct}% chance", { pct: Math.round(pct) }) : t("Dry"),
  });
  const past = pastRain(ms, startMs);
  if (past) rows.push({ kind: "past", label: t("Rain in the last day"), value: past.endedMs === null ? t("None") : t("{amount}, ended {time}", { amount: rainAmount(past.fell), time: lightClock(past.endedMs) }) });
  const winds = nums((m) => val(m.cell.wind_mph, m.i));
  if (winds.length > 0) {
    const mean = winds.reduce((a, b) => a + b, 0) / winds.length;
    const gust = Math.max(mean, ...nums((m) => val(m.cell.gust_mph, m.p)));
    const from = val(ms[0].cell.wind_from, ms[0].i);
    const compass = [t("north"), t("northeast"), t("east"), t("southeast"), t("south"), t("southwest"), t("west"), t("northwest")];
    // No direction on record: the speed alone, never a made-up "north".
    const speed = from === null ? formatSpeedOneUnit(mean) : t("{speed} from the {dir}", { speed: formatSpeedOneUnit(mean), dir: compass[Math.round((((from % 360) + 360) % 360) / 45) % 8] });
    // Gusts only where they stand out from the wind (5 mph: OUR DEFAULT).
    const value = gust >= mean + 5 ? t("{wind}, gusts to {gust}", { wind: speed, gust: formatSpeedOneUnit(gust) }) : speed;
    rows.push({ kind: "wind", label: t("Wind"), value });
  }
  return rows;
}

/**
 * The air by the hour from the hour of leaving to the hour after the finish (at least three hours), each hour read where
 * the rider is then: the point nearest in time, so before the start it is the start's and after the end the end's.
 */
function tempHours(ms: Moment[], startMs: number, endMs: number, paceMph: number): TempPoint[] {
  if (ms.length === 0) return [];
  const hour = 3_600_000;
  const first = Math.floor(startMs / hour) * hour;
  const last = Math.max(Math.ceil(endMs / hour) * hour, first + 2 * hour);
  const out: TempPoint[] = [];
  for (let at = first; at <= last; at += hour) {
    const m = ms.reduce((best, x) => (Math.abs(x.atMs - at) < Math.abs(best.atMs - at) ? x : best), ms[0]);
    const i = hourAt(m.cell, at);
    const f = val(m.cell.temp_f, i);
    if (f === null) continue;
    const chill = windChill(f, ridingWind(paceMph, m.point.bearing, val(m.cell.wind_mph, i) ?? 0, val(m.cell.wind_from, i) ?? 0));
    out.push({ at, f, chill, wbgt: val(m.cell.wbgt_f, i) });
  }
  if (out.length < 2) return [];
  // Wind chill from 50 °F down and WBGT from a 70 °F high up, as the summary's rows (OUR DEFAULT, where each matters):
  // cold decided on the ride's own moments, as the summary's row is, so the chart's line never shows without it.
  const cold = ms.some((m) => (val(m.cell.temp_f, m.i) ?? Infinity) <= COLD_WET_F);
  const hot = Math.max(...out.map((p) => p.f)) >= 70 && out.some((p) => p.wbgt !== null);
  return out.map((p) => ({ ...p, chill: cold ? p.chill : null, wbgt: hot ? p.wbgt : null }));
}

/**
 * The break points near the chart's lines: within 5 °F of the line's highest or lowest, or between them (OUR
 * DEFAULT: "with the various break points if they are relevant", Stephen 2026-12-05). The thresholds are the issues'.
 */
function chartBreaks(temps: TempPoint[]): ChartBreak[] {
  const out: ChartBreak[] = [];
  const near = (values: number[], f: number) => values.length > 0 && f >= Math.min(...values) - 5 && f <= Math.max(...values) + 5;
  const chills = temps.flatMap((p) => (p.chill === null ? [] : [p.chill]));
  const cold: [number, string][] = [
    [HANDS_COOL, t("Fingers cool")],
    [HANDS_NUMB, t("Numb fingers")],
    [FACE_COVER, t("Cover face")],
    [FROSTBITE, t("Frostbite")],
    [FROSTBITE_FAST, t("Skin freezes fast")],
  ];
  for (const [f, label] of cold) if (near(chills, f)) out.push({ f, series: "chill", label });
  const wbgts = temps.flatMap((p) => (p.wbgt === null ? [] : [p.wbgt]));
  const hot: [number, string][] = [
    [WBGT_ELEVATED, t("elevated")],
    [WBGT_HIGH, t("high")],
    [WBGT_EXTREME, t("extreme")],
  ];
  for (const [f, label] of hot) if (near(wbgts, f)) out.push({ f, series: "wbgt", label });
  // Two lines closer than 4 °F would print over each other (WBGT 88 high and 90 extreme): the most severe tier the
  // line reaches is kept, or, when it reaches neither, the nearer one (v0.35.1 review: 90 extreme was always dropped).
  const severity = (x: ChartBreak) => (x.series === "wbgt" ? x.f : -x.f);
  const reached = (x: ChartBreak) => (x.series === "wbgt" ? wbgts.some((v) => v >= x.f) : chills.some((v) => v <= x.f));
  const better = (a: ChartBreak, b: ChartBreak) => (reached(a) !== reached(b) ? reached(a) : reached(a) ? severity(a) > severity(b) : severity(a) < severity(b));
  return out.filter((b) => !out.some((a) => a !== b && a.series === b.series && Math.abs(a.f - b.f) < 4 && better(a, b)));
}

/* --- tides and the short descriptions ------------------------------------------------------------------------- */

/** A high tide within this long of the rider passing the station (OUR DEFAULT: low paths flood around the high). */
const TIDE_NEAR_MS = 90 * 60_000;

/** The server's tide answer as the sheet reads it: its events checked (the page took it as it came, kept out of the first load). */
function tideOf(raw: TideReport | null | undefined): TideReport | null {
  if (!raw || typeof raw.station !== "string" || typeof raw.alongM !== "number" || !Array.isArray(raw.events)) return null;
  return { station: raw.station, alongM: raw.alongM, events: raw.events.filter((e) => !!e && typeof e.t === "number" && typeof e.high === "boolean").map((e) => ({ t: e.t, high: e.high })) };
}

/**
 * High tide as the rider passes tidal water (Stephen 2026-12-05: "Add tides, which matters for some rides close to the
 * coast, but these are minor"): the last of the issues, rank 15.
 */
function tideIssue(tide: TideReport | null, points: LinePoint[], startMs: number, paceMs: number, riding: boolean): Found | null {
  if (!tide || points.length === 0 || !(paceMs > 0)) return null;
  const from = points[0].alongM;
  const to = points[points.length - 1].alongM;
  if (tide.alongM < from - 1 || tide.alongM > to + 1) return null;
  const passMs = startMs + Math.round(((tide.alongM - from) / paceMs) * 1000);
  const high = tide.events.find((e) => e.high && Math.abs(e.t * 1000 - passMs) <= TIDE_NEAR_MS);
  if (!high) return null;
  const where = tide.alongM - from < 160 ? (riding ? t("here") : t("at the start")) : t("near {mile}", { mile: formatMilePost(tide.alongM) });
  return { kind: "tide", rank: 15, at: passMs, text: t("High tide {time}, {where}", { time: lightClock(high.t * 1000), where }) };
}

/** The highs and lows from three hours before leaving to three hours after the finish, at most three. */
function tideSummary(tide: TideReport | null, startMs: number, endMs: number): SummaryRow | null {
  if (!tide) return null;
  const hours3 = 3 * 3_600_000;
  const events = tide.events.filter((e) => e.t * 1000 >= startMs - hours3 && e.t * 1000 <= endMs + hours3).slice(0, 3);
  if (events.length === 0) return null;
  const value = events.map((e) => (e.high ? t("High {time}", { time: lightClock(e.t * 1000) }) : t("Low {time}", { time: lightClock(e.t * 1000) }))).join(", ");
  return { kind: "tide", label: t("Tide"), value };
}

/** What an issue does to a rider, in a line, where it has no `effect` of its own: facts, never a verdict. */
function aboutOf(issue: Issue): string | undefined {
  switch (issue.kind) {
    case "thunder":
      return t("Storms build fast. Lightning can strike miles from the rain.");
    case "heat":
      return t("The same pace feels harder in humid heat.");
    case "coldwet":
      return t("Wet clothes lose heat far faster than dry.");
    case "cold":
      return t("Cold fingers are slower on brakes and shifters.");
    case "body":
      return t("Stops, descents and sweat cool you fast.");
    case "rain":
      return issue.rank < 13 ? t("Wet brakes stop slower. Puddles hide potholes.") : t("Wet paint, metal plates and leaves are slick.");
    case "wind":
      return issue.rank === 13 ? t("That stretch takes longer.") : t("Gusts push a bike sideways, most on bridges and between buildings.");
    case "snow":
      return t("Snow and slush hide ice, potholes and the road's edge.");
    case "fog":
      return t("Drivers see you later in fog. Lights help, front and back.");
    case "tide":
      return t("Low paths and roads can flood around high tide.");
    case "wet":
      return issue.rank < 13 ? t("Fenders keep off road spray. Dirt trails are soft and rut easily.") : t("Shaded dirt trails stay soft longest.");
    default:
      return undefined;
  }
}

/* --- the whole sheet ------------------------------------------------------------------------------------------ */

/**
 * The sheet for a ride leaving at `startMs`: the issues most urgent first, the lead's figure over the ride, and the
 * easier window. `paceMs` is the route's pace in metres a second; `alerts` are the NWS alerts the route check found.
 */
export function rideWeather(report: HoursReport, points: LinePoint[], startMs: number, paceMs: number, alerts: readonly WeatherAlert[] = [], riding = false): RideWeather {
  const paceMph = (paceMs * 3600) / METRES_PER_MILE;
  const ms = moments(report, points, startMs);
  const endMs = startMs + (points.length > 0 ? points[points.length - 1].seconds * 1000 : 0);
  const found = findIssues(ms, startMs, paceMph, riding);
  const tide = tideOf(report.tide);
  const high = tideIssue(tide, points, startMs, paceMs, riding);
  if (high) found.push(high);
  const issues = withAlerts(found, alerts, startMs).map((issue) => ({ ...issue, about: issue.effect ?? aboutOf(issue) }));
  const lead = issues[0];
  const tideRow = tideSummary(tide, startMs, endMs);
  const temps = tempHours(ms, startMs, endMs, paceMph);
  return {
    issues,
    strip: strip(lead, ms, paceMph),
    summary: tideRow ? [...summarize(ms, startMs, paceMph), tideRow] : summarize(ms, startMs, paceMph),
    temps,
    breaks: chartBreaks(temps),
    window: easierWindow(lead, report, points, startMs, paceMph, riding),
    startMs,
    endMs,
    checked: report.checked * 1000,
    winterWhy: winterWhy(ms, issues, startMs, report.checked * 1000),
  };
}

/**
 * The issues worth a line before Start: rank below 13 (wet roads, a headwind, cool fingers and the body line wait in the
 * sheet, so the line does not warn on every winter ride: v0.34.0 review); "+N" counts only those.
 */
export function leadLine(sheet: RideWeather): { text: string; more: number } | null {
  const shown = sheet.issues.filter((i) => i.rank < 13);
  if (shown.length === 0) return null;
  return { text: shown[0].text, more: shown.length - 1 };
}

/* --- the points ---------------------------------------------------------------------------------------------- */

/**
 * Points along the line to ask about, from `fromM` (a ride under way: the rider's place) to the end, one every `stepM`
 * (at most `max`), each with the seconds to it from `fromM` and the line's bearing there.
 */
export function linePoints(line: readonly (readonly number[])[], paceMs: number, fromM = 0, stepM = 8_000, max = 10): LinePoint[] {
  if (line.length < 2 || !(paceMs > 0)) return line.length === 1 ? [{ lon: line[0][0], lat: line[0][1], alongM: 0, seconds: 0, bearing: 0 }] : [];
  const cum = [0];
  for (let i = 1; i < line.length; i++) cum.push(cum[i - 1] + haversineM(line[i - 1] as unknown as LonLat, line[i] as unknown as LonLat));
  const total = cum[cum.length - 1];
  const start = Math.min(Math.max(0, fromM), total);
  const step = Math.max(stepM, (total - start) / Math.max(1, max - 1));
  const wanted: number[] = [];
  for (let m = start; m < total && wanted.length < max - 1; m += step) wanted.push(m);
  if (wanted.length === 0 || total - wanted[wanted.length - 1] > 1) wanted.push(total);
  let i = 0;
  return wanted.map((m) => {
    while (i < cum.length - 2 && cum[i + 1] < m) i++;
    const span = cum[i + 1] - cum[i];
    const f = span > 0 ? Math.min(1, Math.max(0, (m - cum[i]) / span)) : 0;
    const a = line[i];
    const b = line[i + 1];
    // The bearing over about a kilometre around the point, so a jog at a corner does not set it.
    const back = pointAt(line, cum, Math.max(0, m - 500));
    const ahead = pointAt(line, cum, Math.min(total, m + 500));
    return {
      lon: Math.round((a[0] + (b[0] - a[0]) * f) * 1e5) / 1e5,
      lat: Math.round((a[1] + (b[1] - a[1]) * f) * 1e5) / 1e5,
      alongM: m,
      seconds: Math.round((m - start) / paceMs),
      bearing: bearingDeg(back, ahead),
    };
  });
}

/** A sample of the line for the tide check: where it runs, every `stepM` from `fromM` (at most `max`). */
export interface ShorePoint {
  lon: number;
  lat: number;
  alongM: number;
}

/**
 * The line every 400 m (more apart on a long ride, at most 300), for the tide station check (core.tides): the weather
 * points are 8 km apart, too far to tell a ride that runs along the water.
 */
export function shorePoints(line: readonly (readonly number[])[], fromM = 0, stepM = 400, max = 300): ShorePoint[] {
  if (line.length < 2) return [];
  const cum = [0];
  for (let i = 1; i < line.length; i++) cum.push(cum[i - 1] + haversineM(line[i - 1] as unknown as LonLat, line[i] as unknown as LonLat));
  const total = cum[cum.length - 1];
  const start = Math.min(Math.max(0, fromM), total);
  const step = Math.max(stepM, (total - start) / Math.max(1, max - 1));
  const out: ShorePoint[] = [];
  for (let m = start; m <= total + 0.5 && out.length < max; m += step) {
    const [lon, lat] = pointAt(line, cum, Math.min(m, total));
    out.push({ lon: Math.round(lon * 1e4) / 1e4, lat: Math.round(lat * 1e4) / 1e4, alongM: Math.min(m, total) });
  }
  return out;
}

function pointAt(line: readonly (readonly number[])[], cum: number[], m: number): [number, number] {
  let i = 0;
  while (i < cum.length - 2 && cum[i + 1] < m) i++;
  const span = cum[i + 1] - cum[i];
  const f = span > 0 ? Math.min(1, Math.max(0, (m - cum[i]) / span)) : 0;
  return [line[i][0] + (line[i + 1][0] - line[i][0]) * f, line[i][1] + (line[i + 1][1] - line[i][1]) * f];
}

function bearingDeg(a: [number, number], b: [number, number]): number {
  const rad = Math.PI / 180;
  const y = Math.sin((b[0] - a[0]) * rad) * Math.cos(b[1] * rad);
  const x = Math.cos(a[1] * rad) * Math.sin(b[1] * rad) - Math.sin(a[1] * rad) * Math.cos(b[1] * rad) * Math.cos((b[0] - a[0]) * rad);
  return ((Math.atan2(y, x) / rad) + 360) % 360;
}

/** The air at the start, °F, for the quiet line on a day with nothing of note; null where the forecast has none. */
export function startTemp(report: HoursReport, points: LinePoint[], startMs: number): number | null {
  const [first] = moments(report, points.slice(0, 1), startMs);
  return first ? val(first.cell.temp_f, first.i) : null;
}

/** The icon beside an issue. */
export function issueIcon(issue: Issue): "warn" | "rain" | "ice" | "sun" | "thermo" | "wind" | "water" {
  switch (issue.kind) {
    case "tide":
      return "water";
    case "thunder":
    case "rain":
    case "coldwet":
    case "wet":
      return "rain";
    case "ice":
    case "snow":
      return "ice";
    case "heat":
      return "sun";
    case "wind":
      return "wind";
    case "alert":
    case "fog":
      return "warn";
    default:
      return "thermo";
  }
}

/** Holding the level a plan is asked with (lib/winterHold.ts), handed on so it loads with this file. */
export { holdWinter } from "./winterHold.ts";
