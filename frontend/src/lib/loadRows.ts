/**
 * Load route's list (the owner, 2026-10-22: "Saved routes need a less cluttered and more intuitive interface"; the
 * design of 2026-12-24): one plain list of the rider's routes, saved ones and an assistant's drafts first, then the
 * ones kept on this device. A row is the route's name and one line of facts; a tap opens it. The search finds what a
 * rider remembers of a route: its name, tags, ride type, miles, month, or a street or trail on it. Renaming, deleting
 * and versions stay in Save & load.
 */
import { METRES_PER_MILE, formatClimb, formatDistanceOneUnit } from "./format.ts";
import type { SavedFigures, SavedSummary } from "./savedRoutes.ts";
import { draftLeft, type DraftSummary } from "./drafts.ts";
import type { KeptRoute } from "./offlineRoutes.ts";
import { DEFAULT_PRESET, PRESETS, PRESET_ALIASES, isTransit, presetSaid, type PresetId } from "./presets.ts";
import { fold } from "./routeSearch.ts";
import { locale, t } from "./i18n.ts";

export const LOAD_CLOSE = t("Close");
export const LOAD_NONE = t("No saved routes yet. Plan a route and press Save route.");
export const LOAD_SIGN_IN = t("Sign in to see your saved routes");
export const LOAD_FAILED = t("Your saved routes could not be read; try again shortly.");
export const LOAD_SEARCH = t("Search routes");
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
/** The search box shows only once the list is longer than this: a short list is read at a glance. */
export const SEARCH_FROM = 6;

/** What every row holds: its facts line in parts, and what the search reads. */
interface RowBase {
  key: string;
  name: string;
  /** "23.4 mi · 928 ft climb · 91% quiet · Gravel · GPX": all of the facts but the closure and the date. */
  detail: string;
  /** "Opened Dec 20" or "Saved Nov 3, 2025": the date that orders the list; "" for a draft or a kept route. */
  when: string;
  /** A closure in force on its line, as the server last checked. */
  closure: boolean;
  /** Found by the search beside the name: tags and ride type, whether or not the row shows them. */
  words: string;
  streets: readonly string[];
  distanceM: number;
  /** When it was saved and last opened. */
  dates: readonly Date[];
}
export type LoadRow = RowBase &
  (
    | { kind: "saved"; id: number; tags: string[]; archived: boolean; replacedBy: string | null; figures: SavedFigures | null }
    | { kind: "draft"; id: string }
    | { kind: "kept"; kept: KeptRoute }
  );

/** "4.7 mi · On this device": a kept route's line, shorter than the Save & load sheet's. */
export function keptLine(route: Pick<KeptRoute, "distanceM" | "lastRide">): string {
  return `${formatDistanceOneUnit(route.distanceM)} · ${route.lastRide ? "Last ride, on this device" : "On this device"}`;
}

const time = (iso: string | null | undefined): number => {
  const at = iso ? Date.parse(iso) : NaN;
  return Number.isNaN(at) ? 0 : at;
};

/** When a saved route or draft was last opened or made: the list's order. */
function lastUsed(r: { created_at: string; opened_at?: string | null }): number {
  return Math.max(time(r.created_at), time(r.opened_at));
}

/** The date that orders the list: "Opened Dec 20" once opened after it was saved, else "Saved Dec 20"; the year only
 * where it is not this one. */
export function dateSaid(r: { created_at: string; opened_at?: string | null }, now: number = Date.now()): string {
  const at = lastUsed(r);
  if (!at) return "";
  const day = new Date(at);
  const year = day.getFullYear() === new Date(now).getFullYear() ? {} : { year: "numeric" as const };
  const date = day.toLocaleDateString(locale(), { month: "short", day: "numeric", ...year });
  return time(r.opened_at) > time(r.created_at) ? t("Opened {date}", { date }) : t("Saved {date}", { date });
}

/** The rider's own unit of a climb: formatClimb without its brackets. */
const climbOneUnit = (metres: number): string => formatClimb(metres).replace(/ \(.*\)$/, "");

/** The ride type a route is on, named as it is called now (Riding with kids is Novice and Nervous). */
const rideOf = (preset: string | undefined): PresetId | null => (preset ? ((PRESET_ALIASES[preset] ?? preset) as PresetId) : null);

/** The facts line: one unit system; the ride type only when it is not Everyday; GPX and Fixed as words. */
export function factsLine(r: Pick<SavedSummary, "distance_m" | "figures" | "source" | "fixed"> & { preset?: string }): string {
  const parts = [formatDistanceOneUnit(r.distance_m)];
  // 0 is a route kept before its climb was known to be unknown (Walk): left out too.
  if (r.figures?.climb_m) parts.push(t("{climb} climb", { climb: climbOneUnit(r.figures.climb_m) }));
  if (typeof r.figures?.quiet_pct === "number") parts.push(t("{percent}% quiet", { percent: r.figures.quiet_pct }));
  const ride = rideOf(r.preset);
  if (ride && ride !== DEFAULT_PRESET) parts.push(presetSaid(ride));
  if (r.source === "gpx") parts.push("GPX");
  if (r.fixed) parts.push(t("Fixed"));
  return parts.join(" · ");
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
      const ride = rideOf(r.preset);
      const closure = (r.closure_alerts ?? []).length > 0;
      return {
        at: lastUsed(r),
        row: {
          kind: "saved",
          key: `s${r.id}`,
          name: r.name,
          detail: factsLine(r),
          when: dateSaid(r, now),
          closure,
          words: [...(r.tags ?? []), ride ? presetSaid(ride) : "", r.source === "gpx" ? "GPX" : "", r.fixed ? t("Fixed") : "", closure ? LOAD_CLOSURE : ""].join(" "),
          streets: r.figures?.streets ?? [],
          distanceM: r.distance_m,
          dates: datesOf(r.created_at, r.opened_at),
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
    const ride = rideOf(d.preset);
    dated.push({
      at: lastUsed(d),
      row: {
        kind: "draft",
        key: `d${d.id}`,
        name: d.name,
        detail: `${formatDistanceOneUnit(d.distance_m)} · ${left}`,
        when: "",
        closure: false,
        words: `${left} ${ride ? presetSaid(ride) : ""}`,
        streets: [],
        distanceM: d.distance_m,
        dates: datesOf(d.created_at, d.opened_at),
        id: d.id,
      },
    });
  }
  // Stable: two made at once keep the server's order.
  const rows = dated.map((d, i) => ({ ...d, i })).sort((a, b) => b.at - a.at || a.i - b.i).map((d) => d.row);
  return [
    ...rows,
    ...kept.map((k): LoadRow => ({
      kind: "kept", key: `k${k.id}`, name: k.title, detail: keptLine(k), when: "", closure: false, words: "", streets: [], distanceM: k.distanceM, dates: k.savedAt ? [new Date(k.savedAt)] : [], kept: k,
    })),
  ];
}

/** The rows with this tag (null: all of them). A kept route has no tags, so a tag leaves it out. */
export function withTag(rows: readonly LoadRow[], tag: string | null): LoadRow[] {
  if (tag === null) return [...rows];
  const want = tag.toLocaleLowerCase();
  return rows.filter((r) => r.kind === "saved" && r.tags.some((x) => x.toLocaleLowerCase() === want));
}

// ---- The search ------------------------------------------------------------------------------------------------------

const PUNCTUATION = /[^\p{L}\p{M}\p{N}\s]+/gu;
/** Folded with its punctuation gone, so "wod" finds "W&OD". */
const tight = (text: string): string => fold(text).replace(PUNCTUATION, "");
/** The same, and with a space in its place, so "rose ave" finds "(Rose-Ave)". */
const searchable = (text: string): string => `${tight(text)} ${fold(text).replace(PUNCTUATION, " ")}`;

/** "20 mi", "20 miles", "32 km": a distance, found within a tenth of it (our default). */
const DISTANCE = /(\d+(?:[.,]\d+)?)\s*(mi|miles?|km|kilomet(?:er|re)s?)(?![\p{L}\p{N}])/gu;
const NEAR = 0.1;
const METRES: Record<string, number> = { m: METRES_PER_MILE, k: 1000 };

/** Each month's names in the page's language, folded. */
const months = new Map<number, string[]>();
function monthNames(month: number): string[] {
  let names = months.get(month);
  if (!names) {
    const day = new Date(2026, month, 15);
    names = (["long", "short"] as const).map((form) => tight(day.toLocaleDateString(locale(), { month: form })));
    months.set(month, names);
  }
  return names;
}

/** Whether a word is this date's month ("nov", "november") or its year. Two Latin letters are too few to mean a month. */
const inDate = (word: string, date: Date): boolean =>
  /^\d{4}$/.test(word) ? Number(word) === date.getFullYear() : (word.length > 2 || /[^a-z0-9]/.test(word)) && monthNames(date.getMonth()).some((name) => name.startsWith(word));

export interface Found {
  row: LoadRow;
  /** The street or trail it was found by, where nothing else of the route matched the word. */
  street: string | null;
}

/** The rows that hold every word typed, in any order: in the name, tags, ride type or kind, as a distance, in the month
 * and year it was saved or opened, or in a street or trail on it. All of them when nothing is typed. */
export function findRows(rows: readonly LoadRow[], filter: string): Found[] {
  const far: { said: string; metres: number }[] = [];
  const rest = fold(filter).replace(DISTANCE, (said: string, n: string, unit: string) => {
    far.push({ said: said.replace(PUNCTUATION, " "), metres: Number(n.replace(",", ".")) * METRES[unit[0]] });
    return " ";
  });
  const words = tight(rest).split(/\s+/).filter(Boolean);
  const out: Found[] = [];
  for (const row of rows) {
    const own = searchable(`${row.name} ${row.words}`);
    if (!far.every((f) => own.includes(f.said) || Math.abs(row.distanceM - f.metres) <= f.metres * NEAR)) continue;
    const left = words.filter((word) => !own.includes(word));
    // A month and a year typed together are one date's.
    if (left.length === 0 || row.dates.some((date) => left.every((word) => inDate(word, date)))) {
      out.push({ row, street: null });
      continue;
    }
    const undated = left.filter((word) => !row.dates.some((date) => inDate(word, date)));
    const streets = row.streets.map((name) => ({ name, text: searchable(name) }));
    if (undated.length === 0 || !undated.every((word) => streets.some((s) => s.text.includes(word)))) continue;
    // The one that holds the most of what was typed; the longest first among equals, as the server lists them.
    const held = (text: string) => undated.filter((word) => text.includes(word)).length;
    out.push({ row, street: streets.reduce((best, s) => (held(s.text) > held(best.text) ? s : best)).name });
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
export const GPX_HOW = t("Follow the file");
export const GPX_SNAP = t("Snap to roads");
export const GPX_SNAP_HINT = t("On streets and paths bikes may ride.");
export const GPX_EXACT = t("Exactly as drawn");
export const GPX_EXACT_HINT = t("Even where bikes may not ride, such as a closed parade route.");
export const GPX_SAVE = t("Save to my routes");
export const GPX_OPEN_ONLY = t("Open without saving");
export const GPX_OPEN = t("Open");

/** The ride types a file can be opened on: a file is one ride along its track, so not the transit ones. */
export function gpxRideTypes(): { id: PresetId; name: string }[] {
  return PRESETS.filter((p) => !isTransit(p.id)).map((p) => ({ id: p.id, name: presetSaid(p.id) }));
}

/** The ride type offered first: the page's own, or Default on a transit one. */
export function gpxStartRide(now: PresetId): PresetId {
  return isTransit(now) ? DEFAULT_PRESET : now;
}
