/**
 * A trip over 124 miles opened from Load route (app/LongTripCard.tsx), kept across the sign-in for its card to show
 * again: the trip's id alone, in this tab's sessionStorage, read once. No place is kept: the server names them.
 */
import type { StorageLike } from "./signIn.ts";

const TRIP_KEY = "routemaker.trip-before-sign-in";

export function rememberTripForSignIn(storage: StorageLike | null, id: string): void {
  try {
    storage?.setItem(TRIP_KEY, id);
  } catch {
    // Storage refused: Load route still lists it.
  }
}

/** That trip's id, once. */
export function tripToOpen(storage: StorageLike | null): string | null {
  try {
    const id = storage?.getItem(TRIP_KEY) ?? null;
    storage?.removeItem(TRIP_KEY);
    return id;
  } catch {
    return null;
  }
}
