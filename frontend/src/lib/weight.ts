/**
 * The rider and bike weight, kept private (OWNER-DECISIONS 313-318).
 *
 * - 313: "Have the rider and bike weight hidden behind a popup. Not everyone wants to
 *   share their weight. But if you're signed in, it will save it." The weight is never
 *   in a link, a download, the panel, the summary or what is announced: only the line
 *   saying whether one is set (weightLine), and the dialog where it is entered.
 * - 314: the line shows the state, never the value, with the date it was set.
 * - 315: kept in a shape ready for named loadouts ({name, totalKg, parts?, setAt});
 *   signed out there is one, named DEFAULT_NAME. The picker is the accounts work's.
 * - 316, 317: the dialog is a worksheet of Rider, Bike and Cargo, or a Total typed
 *   directly; blank parts take the ride type's defaults (defaultSplit). Saved values are
 *   never put back in the fields.
 * - 318: the two lines the dialog leads with (WEIGHT_PURPOSE, WEIGHT_ROUGH).
 * - 337-340, 352: every total is taken. One outside 25 to 700 kg (55 to 1,543 lb)
 *   is planned at the nearer limit, silently (352: "Just have a very heavy setting and
 *   include silently"): no note about a limit is shown anywhere.
 *
 * It is always kept in this browser (localStorage; for this visit only if storage
 * refuses): there is no "remember" choice (the owner, 2026-10-19: "no need to have the
 * remember"). Signed in it is also saved with the account's settings, so it follows the
 * rider to another device (lib/accountSettings.ts, "weight"), and Delete account erases
 * it with them. Only the total reaches the routing API, rounded to whole kilograms
 * (dials.ts dialFields); it is never logged, shared or given to an AI assistant.
 */
import type { Carrying, Dials } from "./dials.ts";
import { PASSENGERS_WEIGHT_KG, SYSTEM_WEIGHT_KG, SYSTEM_WEIGHT_MAX_KG, SYSTEM_WEIGHT_MIN_KG } from "./dials.ts";
import { t, tEs } from "./i18n.ts";

export const LB_PER_KG = 2.20462;

/** A weight as kept: the total that feeds the effort model, the parts it was made from (if any), and when it was set. */
export interface StoredWeight {
  name: string;
  totalKg: number;
  parts?: { riderKg: number; bikeKg: number; cargoKg: number };
  /** Milliseconds since the epoch. */
  setAt: number;
}

/** The one weight a signed-out rider has (315). */
// Not translated: it is the stored name, which weightLine compares with.
export const DEFAULT_NAME = "My weight";

/** Where the weight is kept in this browser. */
export const WEIGHT_STORAGE_KEY = "routemaker.weight";
/**
 * What the key holds once the rider pressed Clear: kept, not removed, so the account's settings carry
 * `weight: null` and another signed-in device clears its copy instead of putting its own back.
 */
export const WEIGHT_CLEARED = "cleared";

// ---- the ride panel's line (314, 315) ----------------------------------------

const DAY_MS = 24 * 60 * 60 * 1000;

/** Whole calendar days from `setAt` to `now`, in local time: 0 is today. */
export function daysSince(setAt: number, now: number = Date.now()): number {
  const day = (t: number) => {
    const d = new Date(t);
    return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / DAY_MS;
  };
  return Math.max(0, Math.round(day(now) - day(setAt)));
}

/** "set today", "set 1 day ago", "set 3 days ago". */
export function setAgo(setAt: number, now: number = Date.now()): string {
  const days = daysSince(setAt, now);
  if (days === 0) return t("set today");
  return days === 1 ? t("set 1 day ago") : t("set {days} days ago", { days });
}

/** The ride panel's line: whether a weight is set and when, never its value. The same words for a screen reader. */
export function weightLine(weight: StoredWeight | null, now: number = Date.now()): string {
  if (!weight) return t("Rider and bike weight: not set, defaults used");
  if (weight.name && weight.name !== DEFAULT_NAME) return t("Rider and bike: {name}, {ago}", { name: weight.name, ago: setAgo(weight.setAt, now) });
  return t("Rider and bike weight: {ago}", { ago: setAgo(weight.setAt, now) });
}

// ---- the dialog's words (317, 318) -------------------------------------------

export const WEIGHT_DIALOG_TITLE = t("Rider and bike weight");
// Short, so the dialog fits a phone without scrolling (the owner, 2026-10-19: "reduce the text. too much
// scrolling"); the meaning of 318 stays: used only for the route, never shown, a rough figure is fine.
export const WEIGHT_PURPOSE = t("Optional. Used only for how hard hills feel; never shown or shared.");
export const WEIGHT_ROUGH = t("A rough guess is fine.");

/** What the dialog says when a weight is saved: the date, never the numbers (317(b)), and never a limit (352). */
export function savedNotice(weight: StoredWeight, now: number = Date.now()): string {
  return tEs("A weight is saved ({ago}). Type new values to replace it.", { ago: setAgo(weight.setAt, now) });
}

// ---- the worksheet (316, 317) ------------------------------------------------

export interface Split {
  riderKg: number;
  bikeKg: number;
  cargoKg: number;
}

/**
 * The parts a blank field stands for, by what the bike carries: they sum to the ride
 * type's default total (dials.ts SYSTEM_WEIGHT_KG, PASSENGERS_WEIGHT_KG). A typical
 * rider 75 kg (165 lb) and bike 15 kg (33 lb) with no cargo; Cargo with passengers a
 * 30 kg (66 lb) cargo bike and 15 kg (33 lb) of passengers.
 */
export function defaultSplit(carrying: Carrying | null): Split {
  return carrying === "people" ? { riderKg: 75, bikeKg: 30, cargoKg: PASSENGERS_WEIGHT_KG - 105 } : { riderKg: 75, bikeKg: SYSTEM_WEIGHT_KG - 75, cargoKg: 0 };
}

/** What the rider has typed, in pounds; `mode` says whether the Total was typed or is the parts' sum. */
export interface Worksheet {
  rider: string;
  bike: string;
  cargo: string;
  total: string;
  mode: "parts" | "total";
}

/** Every open starts here: nothing filled in (317(b)). */
export const BLANK: Worksheet = { rider: "", bike: "", cargo: "", total: "", mode: "parts" };

/** Pounds typed as kilograms to a tenth; undefined for blank, null for an entry that is not a number. */
export function poundsToKg(text: string): number | undefined | null {
  const trimmed = text.trim().replace(/\s*(lb|lbs|pounds)$/i, "");
  if (trimmed === "") return undefined;
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return null;
  return Math.round((Number(trimmed) / LB_PER_KG) * 10) / 10;
}

/** Kilograms as whole pounds, as the fields show them. */
export const lbOf = (kg: number): number => Math.round(kg * LB_PER_KG);

/** "165 lb (75 kg)". */
export const formatLbKg = (kg: number): string => `${lbOf(kg)} lb (${Math.round(kg)} kg)`;

/** A part typed: the parts are what count again, and the Total is their sum (317(a)). */
export function editPart(sheet: Worksheet, part: "rider" | "bike" | "cargo", text: string, split: Split): Worksheet {
  const next: Worksheet = { ...sheet, [part]: text, mode: "parts" };
  const total = worksheetKg(next, split);
  return { ...next, total: typeof total === "number" ? String(lbOf(total)) : "" };
}

/** The Total typed: it replaces the parts (317(a)). */
export function editTotal(text: string): Worksheet {
  return { ...BLANK, total: text, mode: "total" };
}

/** The worksheet's parts in kilograms, blanks at their defaults; null where one is not a number. */
export function partsKg(sheet: Worksheet, split: Split): Split | null {
  const rider = poundsToKg(sheet.rider);
  const bike = poundsToKg(sheet.bike);
  const cargo = poundsToKg(sheet.cargo);
  if (rider === null || bike === null || cargo === null) return null;
  return { riderKg: rider ?? split.riderKg, bikeKg: bike ?? split.bikeKg, cargoKg: cargo ?? split.cargoKg };
}

/** The total the worksheet comes to (kg, to a tenth); undefined with nothing entered, null for an entry that is not a number. */
export function worksheetKg(sheet: Worksheet, split: Split): number | undefined | null {
  if (sheet.mode === "total") return poundsToKg(sheet.total);
  if (!sheet.rider.trim() && !sheet.bike.trim() && !sheet.cargo.trim()) return undefined;
  const parts = partsKg(sheet, split);
  if (!parts) return null;
  return Math.round((parts.riderKg + parts.bikeKg + parts.cargoKg) * 10) / 10;
}

export const WEIGHT_NOTHING = t("Enter your weight in at least one field, or Cancel.");
export const WEIGHT_NOT_A_NUMBER = t("Enter numbers only, in pounds, or Cancel.");

/**
 * What Save keeps, or the words for why it cannot (nothing entered, or not a number).
 * A total outside the range is kept as the nearer limit, silently (OWNER-DECISIONS 337,
 * 338, 352), and without its parts, which no longer make it; the parts are kept only
 * when they made the total.
 */
export function toStored(sheet: Worksheet, split: Split, now: number = Date.now(), name: string = DEFAULT_NAME): StoredWeight | { refused: string } {
  const total = worksheetKg(sheet, split);
  if (total === undefined) return { refused: WEIGHT_NOTHING };
  if (total === null) return { refused: WEIGHT_NOT_A_NUMBER };
  if (total < SYSTEM_WEIGHT_MIN_KG) return { name, totalKg: SYSTEM_WEIGHT_MIN_KG, setAt: now };
  if (total > SYSTEM_WEIGHT_MAX_KG) return { name, totalKg: SYSTEM_WEIGHT_MAX_KG, setAt: now };
  if (sheet.mode === "total") return { name, totalKg: total, setAt: now };
  return { name, totalKg: total, parts: partsKg(sheet, split)!, setAt: now };
}

// ---- keeping it ----------------------------------------------------------------

/** A stored value as this page now keeps it, from any shape an earlier version wrote: null if unusable. */
export function migrate(value: unknown, now: number = Date.now()): StoredWeight | null {
  let raw = value;
  if (typeof raw === "string") {
    try {
      raw = JSON.parse(raw);
    } catch {
      return null;
    }
  }
  const usable = (kg: unknown): kg is number => typeof kg === "number" && Number.isFinite(kg) && kg >= SYSTEM_WEIGHT_MIN_KG && kg <= SYSTEM_WEIGHT_MAX_KG;
  // The old single figure: kilograms, as the link's sysweight was.
  if (usable(raw)) return { name: DEFAULT_NAME, totalKg: Math.round(raw * 10) / 10, setAt: now };
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const total = r.totalKg ?? r.kg ?? r.systemWeightKg;
  if (!usable(total)) return null;
  const setAt = typeof r.setAt === "number" && Number.isFinite(r.setAt) ? r.setAt : typeof r.setAt === "string" && Number.isFinite(Date.parse(r.setAt)) ? Date.parse(r.setAt) : now;
  const p = r.parts as Record<string, unknown> | undefined;
  const parts =
    p && [p.riderKg, p.bikeKg, p.cargoKg].every((x) => typeof x === "number" && Number.isFinite(x) && x >= 0)
      ? { riderKg: p.riderKg as number, bikeKg: p.bikeKg as number, cargoKg: p.cargoKg as number }
      : undefined;
  // An earlier version's `limit` (338's note, gone since 352) is dropped.
  return { name: typeof r.name === "string" && r.name.trim() ? r.name : DEFAULT_NAME, totalKg: Math.round(total * 10) / 10, ...(parts ? { parts } : {}), setAt };
}

type Storage = Pick<globalThis.Storage, "getItem" | "setItem" | "removeItem">;

function browserStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

/** A stored value: the weight, null once cleared, undefined when never set (or unusable). */
export function storedSetting(raw: string | null, now: number = Date.now()): StoredWeight | null | undefined {
  if (raw === null) return undefined;
  if (raw === WEIGHT_CLEARED) return null;
  return migrate(raw, now) ?? undefined;
}

/**
 * Where the weight is kept: this browser, and for this visit as well in case the browser
 * refuses. Signed in, App passes `setting()` to lib/accountSettings.ts to sync it.
 */
export class WeightStore {
  /** This visit's: undefined until read or set, then the weight, or null once cleared. */
  private visit: StoredWeight | null | undefined = undefined;
  private readonly storage: Storage | null;
  constructor(storage: Storage | null = browserStorage()) {
    this.storage = storage;
  }

  /** The weight, null once cleared, undefined when never set; read once a visit, so a migrated shape keeps its date. */
  setting(now: number = Date.now()): StoredWeight | null | undefined {
    if (this.visit !== undefined) return this.visit;
    let raw: string | null = null;
    try {
      raw = this.storage?.getItem(WEIGHT_STORAGE_KEY) ?? null;
    } catch {
      return undefined;
    }
    const found = storedSetting(raw, now);
    if (found) {
      this.visit = found;
      // An earlier shape is written back as today's, so its date stays put.
      if (raw !== JSON.stringify(found)) this.save(found);
    }
    return found;
  }

  /** What is kept, for planning: the weight, or null (the defaults). */
  load(now: number = Date.now()): StoredWeight | null {
    return this.setting(now) ?? null;
  }

  /** Keep it, in this browser and for this visit: false when the browser refused (it lasts this visit). */
  save(weight: StoredWeight): boolean {
    this.visit = weight;
    try {
      this.storage?.setItem(WEIGHT_STORAGE_KEY, JSON.stringify(weight));
      return this.storage != null;
    } catch {
      return false;
    }
  }

  /** Forget it everywhere: the defaults are used, and a signed-in account clears it too. */
  clear(): void {
    this.visit = null;
    try {
      this.storage?.setItem(WEIGHT_STORAGE_KEY, WEIGHT_CLEARED);
    } catch {
      try {
        this.storage?.removeItem(WEIGHT_STORAGE_KEY);
      } catch {
        // Nothing kept that can be reached.
      }
    }
  }
}

/** The dials a plan is sent with: the weight's total added, or none (the ride type's default). Never in the link. */
export function withWeight(dials: Dials, weight: StoredWeight | null): Dials {
  const { systemWeightKg: _ignored, ...rest } = dials;
  return weight ? { ...rest, systemWeightKg: weight.totalKg } : rest;
}
