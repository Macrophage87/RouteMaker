/**
 * Which time zone a place keeps, and how a clock time there is written. Places in Central time (the Florida Panhandle
 * west of the Apalachicola River, and the map's states west of it) are read on their own clock, those in Eastern time
 * on Eastern.
 *
 * `zoneAt` reads the same line as the server (src/routemaker/zones.py says how near it a place is read right; both are
 * written by scripts/build_time_zone_line.py), held in the app, so it works with no signal. The trip in hand
 * (`setTrip`) is the zone for a time with no place of its own: its start's for leaving, its end's for arriving.
 *
 * A time is named ("3:10 PM CT") only where the rider could take it for another: the device keeps other time than the
 * place, or the trip crosses the line.
 */
import type { LonLat } from "./geo.ts";
import { clockLocale } from "./i18n.ts";
import LINE from "./zoneLine.json" with { type: "json" };

export const EASTERN = "America/New_York";
export const CENTRAL = "America/Chicago";
export type Zone = typeof EASTERN | typeof CENTRAL;
/** As the server writes them (zones.py LETTERS), in every language. */
const LETTERS: Readonly<Record<Zone, string>> = { [EASTERN]: "ET", [CENTRAL]: "CT" };

/** The line, north to south: Google's polyline encoding, latitude first, in ten-thousandths of a degree. */
function decode(text: string): LonLat[] {
  const points: LonLat[] = [];
  const at = [0, 0];
  let pair = 0;
  let step = 0;
  let shift = 0;
  for (let i = 0; i < text.length; i += 1) {
    const byte = text.charCodeAt(i) - 63;
    step |= (byte & 31) << shift;
    shift += 5;
    if (byte >= 32) continue;
    at[pair] += step & 1 ? ~(step >> 1) : step >> 1;
    if (pair) points.push([at[1] / 1e4, at[0] / 1e4]);
    [pair, step, shift] = [1 - pair, 0, 0];
  }
  return points;
}

let line: LonLat[] | null = null;
/** Each band of latitude's segments of the line, by their later point: the map's labels ask zoneAt a great many times. */
const BANDS_A_DEGREE = 50;
const bands = new Map<number, number[]>();
let westEnd = 0;
let eastEnd = 0;

function theLine(): LonLat[] {
  if (!line) {
    line = decode(LINE.line);
    for (let i = 1; i < line.length; i += 1) {
      const [south, north] = [line[i - 1][1], line[i][1]].sort((a, b) => a - b);
      for (let k = Math.floor(south * BANDS_A_DEGREE); k <= Math.floor(north * BANDS_A_DEGREE); k += 1) bands.set(k, [...(bands.get(k) ?? []), i]);
    }
    westEnd = Math.min(...line.map((p) => p[0]));
    eastEnd = Math.max(...line.map((p) => p[0]));
  }
  return line;
}

/** Each line between two zones, for the map (app/TimeZonesOverlay.ts): a Mountain line goes here too. */
export const zoneLines = (): { points: readonly LonLat[]; west: Zone; east: Zone }[] => [{ points: theLine(), west: CENTRAL, east: EASTERN }];

/** The time zone the place keeps. */
export function zoneAt([lon, lat]: LonLat): Zone {
  const line = theLine();
  if (lon > eastEnd) return EASTERN;
  if (lon < westEnd) return CENTRAL;
  // Past the line's ends (Canada, the Gulf) it runs on due north and south.
  const y = Math.min(Math.max(lat, line[line.length - 1][1] + 1e-9), line[0][1] - 1e-9);
  let west = false;
  for (const i of bands.get(Math.floor(y * BANDS_A_DEGREE)) ?? []) {
    const [x1, y1] = line[i - 1];
    const [x2, y2] = line[i];
    if (y1 > y !== y2 > y && lon < x1 + ((y - y1) * (x2 - x1)) / (y2 - y1)) west = !west;
  }
  return west ? CENTRAL : EASTERN;
}

/** A line is read at about this many points, evenly by its own points: a trip only clipping a corner between two may go unnamed. */
const SAMPLES = 200;

/** The device's own zone where it is Central (winter and summer), else Eastern: for a trip with no points yet. */
function deviceZone(): Zone {
  const keeps = (at: number) => offsetMin(at, CENTRAL) === -new Date(at).getTimezoneOffset();
  return keeps(Date.UTC(2027, 0, 1)) && keeps(Date.UTC(2027, 6, 1)) ? CENTRAL : EASTERN;
}

let trip: { points: readonly LonLat[] | null; start: Zone; end: Zone; crosses: boolean } | null = null;
/** With no trip set yet, one with no points. */
function current(): NonNullable<typeof trip> {
  if (!trip) setTrip(null);
  return trip!;
}

/** The trip in hand: its route's line, or its points before there is one; null with none (the device's zone). The same one again costs nothing. */
export function setTrip(points: readonly LonLat[] | null): void {
  if (trip && points === trip.points) return;
  const start = points?.length ? zoneAt(points[0]) : deviceZone();
  const end = points?.length ? zoneAt(points[points.length - 1]) : start;
  const every = Math.max(1, Math.floor((points?.length ?? 0) / SAMPLES));
  trip = { points, start, end, crosses: start !== end || (points ?? []).some((p, i) => i % every === 0 && zoneAt(p) !== start) };
}

/** Where the trip starts: for leaving, and any time with no place of its own. */
export const startZone = (): Zone => current().start;
/** Where it ends: for arriving. */
export const endZone = (): Zone => current().end;

const PARTS = new Map<string, Intl.DateTimeFormat>();

/** The wall clock in `zone` at `ms`, as the epoch ms it would be in UTC, to the minute. */
export function wallMs(ms: number, zone: Zone): number {
  let format = PARTS.get(zone);
  if (!format) {
    format = new Intl.DateTimeFormat("en-US", { timeZone: zone, year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", hourCycle: "h23" });
    PARTS.set(zone, format);
  }
  const parts = Object.fromEntries(format.formatToParts(ms).map((p) => [p.type, Number(p.value)]));
  return Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute);
}

/** Whether two moments fall on one day where the trip starts. */
export const sameDayAtStart = (a: number, b: number): boolean => Math.floor(wallMs(a, startZone()) / 86_400_000) === Math.floor(wallMs(b, startZone()) / 86_400_000);

/** Minutes `zone` is ahead of UTC at `ms` (negative here). */
const offsetMin = (ms: number, zone: Zone): number => (wallMs(ms, zone) - Math.floor(ms / 60_000) * 60_000) / 60_000;

/** " CT" or " ET" after a time in `zone` at `ms`, where it could be taken for another; else "". */
export function zoneSuffix(ms: number, zone: Zone): string {
  return current().crosses || offsetMin(ms, zone) !== -new Date(ms).getTimezoneOffset() ? ` ${LETTERS[zone]}` : "";
}

/** A moment as the wall clock in `zone` with its offset: "2027-07-04T08:00-05:00". */
export function isoIn(ms: number, zone: Zone): string {
  const minutes = offsetMin(ms, zone);
  const two = (n: number) => String(Math.abs(n)).padStart(2, "0");
  return `${new Date(wallMs(ms, zone)).toISOString().slice(0, 16)}${minutes < 0 ? "-" : "+"}${two(Math.trunc(minutes / 60))}:${two(minutes % 60)}`;
}

/** The zone of an ISO time's own offset ("2027-07-04T08:00:00-05:00" is Central); null with none that is either's. */
export function zoneOfIso(iso: string): Zone | null {
  const m = /([+-])(\d{2}):?(\d{2})$/.exec(iso);
  const at = Date.parse(iso);
  if (!m || !Number.isFinite(at)) return null;
  const minutes = (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3]));
  return [current().start, EASTERN, CENTRAL].find((zone): zone is Zone => offsetMin(at, zone as Zone) === minutes) ?? null;
}

/** After a time the server wrote with no zone ("5:42 pm"), by the ISO time it came with. */
export function zoneNamed(iso: string | null | undefined): string {
  const zone = iso ? zoneOfIso(iso) : null;
  return iso && zone ? zoneSuffix(Date.parse(iso), zone) : "";
}

const CLOCKS = new Map<string, Intl.DateTimeFormat>();

/** A moment on `zone`'s clock, in the phone's own 12 or 24 hour form (lib/i18n.ts clockLocale), named where it must be: "7:36 AM", "19:36 CT". `locale` null is the phone's own. `named` false: never named, for all but the last of a list in one zone. */
export function clockIn(ms: number, zone: Zone = startZone(), locale: string | null | undefined = clockLocale(), named = true): string {
  const key = `${zone}|${locale ?? ""}`;
  let format = CLOCKS.get(key);
  if (!format) {
    format = new Intl.DateTimeFormat(locale ?? undefined, { timeZone: zone, hour: "numeric", minute: "2-digit" });
    CLOCKS.set(key, format);
  }
  return format.format(ms) + (named ? zoneSuffix(ms, zone) : "");
}
