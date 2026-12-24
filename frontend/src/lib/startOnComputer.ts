/**
 * Rides on a computer. A device looks like a phone (or a tablet) when its main pointer is a finger. On a computer Start
 * ride simulates the ride (lib/simWindow.ts; Stephen, 2026-12-24: "I don't think people will be doing rides on a
 * computer"), but not in the installed app. Share live, which starts a real ride, asks first (the owner, 2026-10-21:
 * "send a warning ... that this might not make sense and let them go back, or continue"); Start anyway is remembered for
 * this tab only.
 */
import type { RouteResponse } from "./api.ts";
import { installedApp } from "./installedApp.ts";
import type { StorageLike } from "./signIn.ts";
import { t } from "./i18n.ts";

export const COMPUTER_HEADING = t("This looks like a computer");
export const COMPUTER_LEAD = t("Start ride gives turn-by-turn directions as you ride. It is made for a phone on your bike, not a computer.");
export const COMPUTER_BACK = t("Go back");
export const COMPUTER_ANYWAY = t("Start anyway");
export const COMPUTER_OK_KEY = "routemaker.start-on-computer";

/** Whether the device looks like a phone or tablet: a finger as its main pointer. */
export function looksLikePhone(match: ((query: string) => { matches: boolean }) | null = typeof matchMedia === "function" ? matchMedia : null): boolean {
  return !!match && match("(pointer: coarse)").matches;
}

export const SIMULATE_RIDE = t("Simulate ride");
/** Start ride's description on a computer. */
export const SIMULATE_HINT = t("Rides the route for you in a phone-size window.");
export const SIMULATE_BIKE_ONLY = t("Only bike routes can be simulated.");

/** Whether Start ride simulates the ride here: a computer's browser. */
export function simulatesRides(): boolean {
  return !looksLikePhone() && !installedApp();
}

/**
 * Whether the route can be simulated: a bike ride along its own line. Not a trip on foot, on transit or on a share bike,
 * whose walks, trains and docks no made-up rider follows.
 */
export function canSimulate(route: Pick<RouteResponse, "transit" | "bikeshare">): boolean {
  return !route.transit && !route.bikeshare;
}

/** Whether to ask before a real ride: not a phone, and Start anyway not chosen in this tab. */
export function askBeforeStart(phone: boolean, storage: StorageLike | null): boolean {
  if (phone) return false;
  try {
    return storage?.getItem(COMPUTER_OK_KEY) !== "yes";
  } catch {
    return true;
  }
}

/** Start anyway: not asked again in this tab. */
export function rememberStartAnyway(storage: StorageLike | null): void {
  try {
    storage?.setItem(COMPUTER_OK_KEY, "yes");
  } catch {
    // A refused storage asks again next time.
  }
}
