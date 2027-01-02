/**
 * Load route's list (the owner, 2026-10-22: "Saved routes need a less cluttered and more intuitive interface"; the
 * design of 2026-12-24): one plain list of the rider's routes, saved ones and an assistant's drafts first, then the
 * ones kept on this device. A row is the route's name and one line of facts; a tap opens it. Three or more routes of one
 * trip (the same start and end) are drawn as one row, the others behind a button under it (foldTrips). The search finds what
 * a rider remembers of a route: its name, tags, ride type, miles, month, or a street or trail on it. Renaming, deleting
 * and a route's own earlier versions stay in Save & load.
 */
import { METRES_PER_MILE, formatClimb, formatDistanceOneUnit, formatRoughOneUnit } from "./format.ts";
import { haversineM } from "./geo.ts";
import { defaultRouteName, type Ends, type SavedFigures, type SavedSummary } from "./savedRoutes.ts";
import { daysLeft, draftLeft, type DraftSummary } from "./drafts.ts";
import type { LongTrip } from "./longTrips.ts";
import type { KeptRoute } from "./offlineRoutes.ts";
import type { ImportedPlan } from "./gpxPlan.ts";
import { DEFAULT_PRESET, PRESETS, PRESET_ALIASES, isTransit, presetSaid, twoPointsOnly, withMotor, type PresetId, type RideId } from "./presets.ts";
import { fold } from "./routeSearch.ts";
import { locale, t, tEs } from "./i18n.ts";
import { metricFirst } from "./units.ts";

export const LOAD_CLOSE = t("Close");
export const LOAD_NONE = t("No saved routes yet. Save one in Plan, or add a GPX.");
export const LOAD_SIGN_IN = t("Sign in to see your saved routes");
export const LOAD_FAILED = t("Your saved routes could not be read; try again shortly.");
export const LOAD_SEARCH = t("Search routes");
/** What can be typed there, shown in the empty box; the box itself is named LOAD_SEARCH. */
export function searchHint(): string {
  return metricFirst() ? t("Name, street or km") : t("Name, street or miles");
}
export const LOAD_ALL = t("All");
export const LOAD_ARCHIVE = t("Archive");
export const LOAD_RESTORE = t("Restore");
export const LOAD_UNDO = t("Undo");
export const LOAD_ARCHIVED_TITLE = t("Archived routes");
export const LOAD_BACK = t("Back");
/** Above the archived list (the owner, 2026-11-07: "Archived routes are deleted first, longest time in archive
 * first"). */
export const LOAD_ARCHIVED_WHY = t("When your account is full, the route archived longest is deleted first.");
/** "Archived (6)": the link under the list to the archived ones. */
export function archivedLink(n: number): string {
  return `${t("Archived")} (${n})`;
}
/** The same link while searching: how many of the archived ones match. */
export function archivedMatch(n: number): string {
  return t("{n} archived match", { n });
}
/** Said once a route is archived, with Undo beside it. */
export function archivedSaid(name: string): string {
  return t("Archived {name}.", { name });
}
/** Under a trip's row: how many more routes it has, always two or more; `name` is the row's, said to a screen reader.
 * Not "versions": in My routes those are a route's own earlier saves, and these are routes with names of their own. */
export function moreOfTrip(n: number, name?: string): string {
  return name === undefined ? t("{n} more, same start and end", { n }) : t("{n} more, same start and end as {name}", { n, name });
}
export function hideTrip(name?: string): string {
  return name === undefined ? t("Hide") : t("Hide routes with the same start and end as {name}", { name });
}
/** The search box shows, and the routes of a trip fold, only once the list is longer than this: a short list is read
 * at a glance. */
export const SEARCH_FROM = 6;

/** One fact of a row's line: as shown, and in full for a screen reader where that is short for more. */
export interface Fact {
  shown: string;
  said?: string;
}

/** What every row holds: its facts line in parts, and what the search reads. */
interface RowBase {
  key: string;
  name: string;
  /** Its distance, "91% quiet", "Gravel", "GPX", "Dec 20": all of the facts but the closure. The last is the date
   * that orders the list ("Opened Dec 20" in full); a draft and a kept route have none. */
  facts: Fact[];
  /** A closure in force on its line, as the server last checked. */
  closure: boolean;
  /** Found by the search beside the name: tags and ride type, whether or not the row shows them. */
  words: string;
  streets: readonly string[];
  distanceM: number;
  /** When it was saved and last opened. */
  dates: readonly Date[];
  /** Where it starts and ends; null where not known (a kept route, an older server). */
  ends: Ends | null;
}
export type LoadRow = RowBase &
  (
    | { kind: "saved"; id: number; tags: string[]; archived: boolean; replacedBy: string | null; figures: SavedFigures | null }
    | { kind: "draft"; id: string }
    | { kind: "trip"; id: string; done: boolean; names: readonly string[] }
    | { kind: "kept"; kept: KeptRoute }
  );

/** "4.7 mi", "On this device": a kept route's line, shorter than the Save & load sheet's. */
export function keptFacts(route: Pick<KeptRoute, "distanceM" | "lastRide">): Fact[] {
  return [{ shown: formatDistanceOneUnit(route.distanceM) }, { shown: route.lastRide ? tEs("Last ride, on this device") : tEs("On this device") }];
}

const time = (iso: string | null | undefined): number => {
  const at = iso ? Date.parse(iso) : NaN;
  return Number.isNaN(at) ? 0 : at;
};

/** When a saved route or draft was last opened or made: the list's order. */
function lastUsed(r: { created_at: string; opened_at?: string | null }): number {
  return Math.max(time(r.created_at), time(r.opened_at));
}

/** The date that orders the list, "Dec 20", said "Opened Dec 20" once opened after it was saved, else "Saved Dec 20";
 * the year only where it is not this one, in the language's own calendar. Null where there is none. */
export function dateFact(r: { created_at: string; opened_at?: string | null }, now: number = Date.now()): Fact | null {
  const at = lastUsed(r);
  if (!at) return null;
  const day = new Date(at);
  const year = yearOf(day) === yearOf(new Date(now)) ? {} : { year: "numeric" as const };
  const date = day.toLocaleDateString(locale(), { month: "short", day: "numeric", ...year });
  return { shown: date, said: time(r.opened_at) > time(r.created_at) ? t("Opened {date}", { date }) : t("Saved {date}", { date }) };
}

/** The rider's own unit of a climb: formatClimb without its brackets. */
const climbOneUnit = (metres: number): string => formatClimb(metres).replace(/ \(.*\)$/, "");

/** The ride type a route is on, named as it is called now (Riding with kids is Novice and Nervous). */
const rideOf = ({ preset, ebike }: { preset?: string; ebike?: boolean }): RideId | null => (preset ? withMotor((PRESET_ALIASES[preset] ?? preset) as PresetId, ebike === true) : null);

/** The facts: one unit system; the ride type only when it is not Everyday; GPX and Fixed as words; the date last. */
function savedFacts(r: SavedSummary, now: number): Fact[] {
  const facts: Fact[] = [{ shown: formatDistanceOneUnit(r.distance_m) }];
  // 0 is a route kept before its climb was known to be unknown (Walk): left out too.
  if (r.figures?.climb_m) {
    const climb = climbOneUnit(r.figures.climb_m);
    facts.push({ shown: `↑${climb}`, said: t("{climb} climb", { climb }) });
  }
  if (typeof r.figures?.quiet_pct === "number") facts.push({ shown: t("{percent}% quiet", { percent: r.figures.quiet_pct }) });
  const ride = rideOf(r);
  if (ride && ride !== DEFAULT_PRESET) facts.push({ shown: presetSaid(ride) });
  if (r.source === "gpx") facts.push({ shown: "GPX" });
  if (r.fixed) facts.push({ shown: t("Fixed") });
  const date = dateFact(r, now);
  if (date) facts.push(date);
  return facts;
}

/** Said in a row with a closure on it. */
export const LOAD_CLOSURE = t("Closure");

const datesOf = (...isos: (string | null | undefined)[]): Date[] => isos.map(time).filter(Boolean).map((at) => new Date(at));

/** The popup's rows: the saved routes and an assistant's drafts together, the one last opened or made on top (the
 * owner, 2026-11-09: "most recent on top"), then the kept ones. Archived routes are listed only with `archived` (and
 * then only they, with no drafts or kept ones). */
export function loadRows(saved: readonly SavedSummary[], kept: readonly KeptRoute[], archived = false, drafts: readonly DraftSummary[] = [], now: number = Date.now()): LoadRow[] {
  const names = new Map(saved.map((r) => [r.id, r.name]));
  const dated: { at: number; row: LoadRow }[] = saved
    .filter((r) => Boolean(r.archived_at) === archived)
    .map((r) => {
      const ride = rideOf(r);
      const closure = (r.closure_alerts ?? []).length > 0;
      return {
        at: lastUsed(r),
        row: {
          kind: "saved",
          key: `s${r.id}`,
          name: r.name,
          facts: savedFacts(r, now),
          closure,
          words: [...(r.tags ?? []), ride ? presetSaid(ride) : "", r.source === "gpx" ? "GPX" : "", r.fixed ? t("Fixed") : "", closure ? LOAD_CLOSURE : ""].join(" "),
          streets: r.figures?.streets ?? [],
          distanceM: r.distance_m,
          dates: datesOf(r.created_at, r.opened_at),
          ends: r.figures?.ends ?? null,
          id: r.id,
          tags: r.tags ?? [],
          archived: Boolean(r.archived_at),
          replacedBy: (r.replaced_by != null && names.get(r.replaced_by)) || null,
          figures: r.figures ?? null,
        },
      };
    });
  if (archived) return dated.map((d) => d.row);
  for (const d of drafts) {
    const left = draftLeft(d.expires_at, now);
    const ride = rideOf(d);
    dated.push({
      at: lastUsed(d),
      row: {
        kind: "draft",
        key: `d${d.id}`,
        name: d.name,
        facts: [{ shown: formatDistanceOneUnit(d.distance_m) }, { shown: left }],
        closure: false,
        words: `${left} ${ride ? presetSaid(ride) : ""}`,
        streets: [],
        distanceM: d.distance_m,
        dates: datesOf(d.created_at, d.opened_at),
        ends: d.ends ?? null,
        id: d.id,
      },
    });
  }
  // Stable: two made at once keep the server's order.
  const rows = dated.map((d, i) => ({ ...d, i })).sort((a, b) => b.at - a.at || a.i - b.i).map((d) => d.row);
  return [
    ...rows,
    ...kept.map((k): LoadRow => ({
      kind: "kept", key: `k${k.id}`, name: k.title, facts: keptFacts(k), closure: false, words: "", streets: [], distanceM: k.distanceM, dates: k.savedAt ? [new Date(k.savedAt)] : [], ends: null, kept: k,
    })),
  ];
}

/** A trip over 124 mi (lib/longTrips.ts): where it is, or its length and the days it is kept. */
export function tripFacts(trip: LongTrip, now: number = Date.now()): Fact[] {
  if (trip.state === "done") {
    const days = trip.expires_at ? daysLeft(trip.expires_at, now) : 0;
    return [{ shown: formatRoughOneUnit(trip.totals.distance_m ?? 0) }, { shown: days <= 1 ? t("Last day") : t("{n} days left", { n: days }) }];
  }
  if (trip.state === "finding") return [{ shown: t("Finding ways") }];
  if (trip.state === "pick") return [{ shown: t("Pick a way") }];
  if (trip.state === "failed") return [{ shown: t("Planning stopped") }];
  return [{ shown: t("Stretch {n} of {of}", { n: Math.min(trip.done + 1, trip.of), of: trip.of }) }];
}

/** The trips' rows, above every other. */
export function tripRows(trips: readonly LongTrip[], now: number = Date.now()): LoadRow[] {
  return trips.map((trip) => ({
    kind: "trip",
    key: `t${trip.id}`,
    name: defaultRouteName(trip.names[0], trip.names[trip.names.length - 1]),
    facts: tripFacts(trip, now),
    closure: false,
    words: "",
    streets: [],
    distanceM: trip.totals.distance_m ?? 0,
    dates: [],
    ends: null,
    id: trip.id,
    done: trip.state === "done",
    names: trip.names,
  }));
}

/** The rows with this tag (null: all of them). A kept route has no tags, so a tag leaves it out. */
export function withTag(rows: readonly LoadRow[], tag: string | null): LoadRow[] {
  if (tag === null) return [...rows];
  const want = tag.toLocaleLowerCase();
  return rows.filter((r) => r.kind === "saved" && r.tags.some((x) => x.toLocaleLowerCase() === want));
}

// ---- The routes of one trip (the owner, 2026-12-24: "I like the version idea") -----------------------------------------

/** Two starts, or two ends, at most this far apart are one place (our default, unmeasured). */
const SAME_PLACE_M = 400;
/** A name's version marks: "v4", "version 2", and whatever is in brackets, "(copy)" or "(via Aspen St)". */
const BRACKETS = /[([{（［【][^)\]}）］】]*[)\]}）］】]/gu;
const VERSION = /\bv(?:er(?:sion)?)?\.?\s*\d+(?:\.\d+)*\b/gu;

/** A name without its version marks, folded; the whole name where it is nothing else. */
function withoutMarks(name: string): string {
  const words = (text: string) => text.replace(PUNCTUATION, " ").split(/\s+/).filter(Boolean).join(" ");
  const whole = fold(name);
  return words(whole.replace(BRACKETS, " ").replace(VERSION, " ")) || words(whole);
}

const samePlace = (a: Ends[number], b: Ends[number]): boolean => haversineM(a, b) <= SAME_PLACE_M;

/** This many routes of one trip share a row; two are two rows, each in its own place (our default, unmeasured). */
export const TRIP_FROM = 3;

/** One row of the list: a route, and the others of its trip, most recent first ([] for a route of its own). */
export interface Trip {
  top: LoadRow;
  rest: LoadRow[];
  /** All of its routes, with those that have left. */
  keys: string[];
}

/** The rows, most recent first as loadRows has them, with three or more routes of one trip together under the most
 * recent: routes that start and end where it does, the same way round. Each is compared with that one alone, so a trip
 * cannot creep across town. A loop goes only with a loop of the same start and name: two loops from home are two rides.
 *
 * `left` are rows archived or deleted since the popup opened. They hold their trip together and in its place, and are
 * not in what comes back: the next route has the place of the one that left. */
export function foldTrips(rows: readonly LoadRow[], left: ReadonlySet<string> = new Set()): Trip[] {
  const trips: { top: LoadRow; rest: LoadRow[]; loop: string | null }[] = [];
  for (const row of rows) {
    const ends = row.ends;
    const loop = ends && samePlace(ends[0], ends[1]) ? withoutMarks(row.name) : null;
    const trip = ends && trips.find(({ top, loop: its }) => top.ends && its === loop && samePlace(top.ends[0], ends[0]) && (loop !== null || samePlace(top.ends[1], ends[1])));
    if (trip) trip.rest.push(row);
    else trips.push({ top: row, rest: [], loop });
  }
  const order = new Map(rows.map((row, i) => [row.key, i]));
  return trips
    .flatMap(({ top, rest }) => {
      const all = [top, ...rest];
      return all.length < TRIP_FROM ? all.map((row) => [row]) : [all];
    })
    .sort(([a], [b]) => order.get(a.key)! - order.get(b.key)!)
    .flatMap((all) => {
      const [top, ...rest] = all.filter((row) => !left.has(row.key));
      return top ? [{ top, rest, keys: all.map((row) => row.key) }] : [];
    });
}

// ---- The search ------------------------------------------------------------------------------------------------------

const PUNCTUATION = /[^\p{L}\p{M}\p{N}\s]+/gu;
/** Folded with its punctuation gone, so "wod" finds "W&OD". */
const tight = (text: string): string => fold(text).replace(PUNCTUATION, "");
/** The same, and with a space in its place, so "rose ave" finds "(Rose-Ave)". */
const searchable = (text: string): string => `${tight(text)} ${fold(text).replace(PUNCTUATION, " ")}`;

/** "20 mi", "20 miles", "32 km": a distance, found within a tenth of it (our default). */
const DISTANCE = /(?<![\d.,])(\d+(?:[.,]\d+)?)[\s-]*(mi|miles?|km|kilomet(?:er|re)s?)(?![\p{L}\p{N}])/gu;
/** "23.4" with no unit: the figure a row shows. */
const FIGURE = /(?<![\p{L}\d.,])(\d+)[.,](\d+)(?![\p{L}\d]|[.,]\d)/gu;
const NEAR = 0.1;
const METRES: Record<string, number> = { m: METRES_PER_MILE, k: 1000 };

/** A figure typed: whether it is this route's, and whether a text holds it as typed. */
interface Figure {
  isRow: (row: LoadRow) => boolean;
  inText: RegExp;
}
/** The figure in a text, whole: "20 mi" is not in "120 mi epic", nor "5 mi" in "2.5 mi". "mi" finds "miles" too. */
const written = (n: string, unit = "") => new RegExp(`(?<!\\d|\\d[.,])${n.replace(/[.,]/, "[.,]")}${unit && `[\\s-]*${unit === "mi" ? "mi(?:les?)?" : unit === "mile" ? "miles?" : unit}`}(?![\\p{L}\\d])`, "u");

/** Each date's month and year as this language writes them, in its own calendar (Persian, Pashto, Thai), folded; and the
 * day and month as a row shows them. */
const datesWritten = new Map<string, { months: string[]; year: string; day: string }>();
/** Any script's digits as 0 to 9: "۱۴۰۵" is 1405. A script's ten digits stand together, zero first. */
const digits = (text: string): string =>
  text.replace(/\p{Nd}/gu, (d) => {
    let zero = d.codePointAt(0)!;
    const at = zero;
    while (/\p{Nd}/u.test(String.fromCodePoint(zero - 1)) && at - zero < 9) zero -= 1;
    return String(at - zero);
  });
/** The year of a date in the language's own calendar: "2569" in Thai for 2026. */
const yearOf = (date: Date): string => /\d{4}/.exec(digits(date.toLocaleDateString(locale(), { year: "numeric" })))?.[0] ?? "";
function writtenDate(date: Date): { months: string[]; year: string; day: string } {
  const key = `${locale()} ${date.toDateString()}`;
  let held = datesWritten.get(key);
  if (!held) {
    // Alone, and beside a day, as the row has it: "ноябрь" and "3 ноября".
    const months = (["long", "short"] as const).flatMap((month) => [
      date.toLocaleDateString(locale(), { month }),
      ...new Intl.DateTimeFormat(locale(), { month, day: "numeric" }).formatToParts(date).filter((p) => p.type === "month").map((p) => p.value),
    ]);
    held = { months: [...new Set(months.map(tight))], year: yearOf(date), day: digits(tight(date.toLocaleDateString(locale(), { month: "short", day: "numeric" }))) };
    datesWritten.set(key, held);
  }
  return held;
}

/** Whether a word is this date's month: "nov", "november", or a number that is a word of it ("tháng 11"). Two Latin
 * letters are too few to mean a month. */
const inMonth = (word: string, date: Date): boolean => {
  const { months } = writtenDate(date);
  return ((word.length > 2 || /[^a-z0-9]/.test(word)) && months.some((name) => name.startsWith(word))) || months.some((name) => name.split(" ").indexOf(word) > 0);
};
/** Whether a word is this date's month or year, or the rest of the day as a row shows it ("20" of "Dec 20"), which counts
 * only with its month among the `typed`. */
const inDate = (word: string, date: Date, typed: readonly string[]): boolean => {
  const { year, day } = writtenDate(date);
  if (/^\p{Nd}{4}$/u.test(word)) return digits(word) === year;
  return inMonth(word, date) || day === digits(word) || (day.split(" ").includes(digits(word)) && typed.some((other) => other !== word && inMonth(other, date)));
};

export interface Found {
  row: LoadRow;
  /** The street or trail it was found by, where nothing else of the route matched the word. */
  street: string | null;
}

/** The rows that hold every word typed, in any order: in the name, tags, ride type or kind, as a distance, in the month
 * and year it was saved or opened, or in a street or trail on it. All of them when nothing is typed. */
export function findRows(rows: readonly LoadRow[], filter: string): Found[] {
  const figures: Figure[] = [];
  const rest = fold(filter)
    .replace(DISTANCE, (_said: string, n: string, unit: string) => {
      const metres = Number(n.replace(",", ".")) * METRES[unit[0]];
      figures.push({ isRow: (row) => Math.abs(row.distanceM - metres) <= metres * NEAR, inText: written(n, unit) });
      return " ";
    })
    .replace(FIGURE, (said: string, whole: string, part: string) => {
      figures.push({ isRow: (row) => row.facts[0].shown.split(" ")[0] === `${whole}.${part}`, inText: written(said) });
      return " ";
    });
  const words = tight(rest).split(/\s+/).filter(Boolean);
  const out: Found[] = [];
  for (const row of rows) {
    const text = fold(`${row.name} ${row.words}`);
    const own = searchable(text);
    const unmet = figures.filter((f) => !f.isRow(row) && !f.inText.test(text));
    const left = words.filter((word) => !own.includes(word));
    // A month and a year typed together are one date's.
    if (unmet.length === 0 && (left.length === 0 || row.dates.some((date) => left.every((word) => inDate(word, date, words))))) {
      out.push({ row, street: null });
      continue;
    }
    const undated = left.filter((word) => !row.dates.some((date) => inDate(word, date, words)));
    if (undated.length + unmet.length === 0) continue;
    const streets = row.streets.map((name) => ({ name, text: fold(name), words: searchable(name) }));
    if (!undated.every((word) => streets.some((s) => s.words.includes(word))) || !unmet.every((f) => streets.some((s) => f.inText.test(s.text)))) continue;
    // The one that holds the most of what was typed ("12 mile road" is that road, on a 12 mile route too); the longest
    // first among equals, as the server lists them.
    const held = (s: (typeof streets)[number]) => undated.filter((word) => s.words.includes(word)).length + figures.filter((f) => f.inText.test(s.text)).length;
    out.push({ row, street: streets.reduce((best, s) => (held(s) > held(best) ? s : best)).name });
  }
  return out;
}

/** "On Matthew Henson Trail": begins the facts line of a route found by that street alone. */
export function onStreet(street: string): string {
  return t("On {street}", { street });
}

// ---- Add GPX: its two questions (the owner, 2026-10-22: "When opening gpx files, ask for ride type as well and if it
// should be identical or snap to road") ----------------------------------------------------------------------------------

export const GPX_ADD = t("Add GPX");
/** Signed out there is no list to add to: the file opens on the map. */
export const GPX_OPEN_FILE = t("Open GPX file");
export const GPX_RIDE = t("Ride type");
export const GPX_HOW = t("Route line");
export const GPX_SNAP = t("Snap to roads");
export const GPX_SNAP_HINT = t("Streets and paths bikes may ride.");
export const GPX_EXACT = t("Exactly as drawn");
export const GPX_EXACT_HINT = t("Even where bikes may not ride.");
export const GPX_SAVE = t("Save");
export const GPX_OPEN_ONLY = t("Open without saving");
export const GPX_OPEN = t("Open");

/** The ride types a file can be opened on: a file is one ride along its track, so not the transit ones. */
export function gpxRideTypes(): { id: PresetId; name: string }[] {
  return PRESETS.filter((p) => !isTransit(p.id)).map((p) => ({ id: p.id, name: presetSaid(p.id) }));
}

/** The ride type a file RouteMaker wrote names, where opening on it still follows the file's line. Null for a loop, a
 * share-bike or transit ride (planned through their points: App's `follow`, lib/gpxMatch.ts followLine), a ride type no
 * longer offered, and a file from elsewhere. */
function fileRide({ preset, dials, notes }: Pick<ImportedPlan, "preset" | "dials" | "notes">): PresetId | null {
  if (preset === null || twoPointsOnly(preset) || dials?.loop || notes.some((n) => n.kind === "preset-gone")) return null;
  return preset;
}

/** The ride type offered first: the files' own (fileRide; its settings go with it, lib/loadRoute.ts withGpxChoice), where
 * they all name the same one; else the page's. Default for a transit one. */
export function gpxStartRide(now: PresetId, files: readonly Pick<ImportedPlan, "preset" | "dials" | "notes">[] = []): PresetId {
  const [first = null, ...rest] = files.map(fileRide);
  const ride = first !== null && rest.every((id) => id === first) ? first : now;
  return isTransit(ride) ? DEFAULT_PRESET : ride;
}
