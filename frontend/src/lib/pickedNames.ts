/**
 * The names the rider picked places by ("Whole Foods Market"), kept for a reload: the address carries the points and
 * not the ends' names, so a reload (Resume, a change of units or language) named an end for its street instead. Kept in
 * this tab only (sessionStorage) and never sent; signing out clears them (App.tsx, with the account's copies).
 */
import type { LonLat } from "./geo.ts";

const KEY = "routemaker.picked-names";
/** The newest picks kept: a plan holds at most 25 points. */
const MOST = 40;

export interface PickedName {
  point: LonLat;
  name: string;
  label: string;
}

function tab(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

/** As the address writes a point (lib/linkCode.ts), and so as a reload reads it back. */
const inAddress = ([lon, lat]: LonLat): LonLat => [Number(lon.toFixed(5)), Number(lat.toFixed(5))];

/** The names kept, the oldest first; none where the tab's storage cannot be read. */
export function pickedNames(): PickedName[] {
  try {
    const kept: unknown = JSON.parse(tab()?.getItem(KEY) ?? "[]");
    if (!Array.isArray(kept)) return [];
    return kept.filter((p): p is PickedName => Array.isArray(p?.point) && p.point.every(Number.isFinite) && typeof p.name === "string" && typeof p.label === "string");
  } catch {
    return [];
  }
}

export function keepPickedName(point: LonLat, name: string, label: string): void {
  const at = inAddress(point);
  const others = pickedNames().filter((p) => p.point[0] !== at[0] || p.point[1] !== at[1]);
  try {
    tab()?.setItem(KEY, JSON.stringify([...others, { point: at, name, label }].slice(-MOST)));
  } catch {
    // No room, or no storage: a reload names the point by its street, as before.
  }
}

export function forgetPickedNames(): void {
  try {
    tab()?.removeItem(KEY);
  } catch {
    // Nothing kept.
  }
}
