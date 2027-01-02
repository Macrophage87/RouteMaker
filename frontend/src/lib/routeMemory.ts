/**
 * The last few routes planned, in the page's memory only (gone when it closes, never sent or stored), so Undo, Redo or
 * any other way back to a plan shows its route at once instead of planning it again (5 to 35 s). Keyed by the request's
 * own text (lib/api.ts routeRequestBody, less `quick`), so any change a plan carries is another plan.
 *
 * What the request does not say: the setting of the moment and the day are part of the match here; the closures are
 * asked about each time one is shown (App's checkRemembered: cheap, no routing); road edits and riders' reports wait
 * for KEEP_MS at most.
 */
import type { RouteResponse } from "./api.ts";
import { runs, twoPointsOnly, type PresetId } from "./presets.ts";
import type { LonLat } from "./geo.ts";
import { whenAt } from "./rideTime.ts";
import { EASTERN, zoneAt, type Zone } from "./zones.ts";

/** How many routes, the one on screen included (our default): a long one is a few MB, and phones are the target. */
export const KEEP_ROUTES = 5;
/** How long one may be shown again (our default, unmeasured): an evening's planning, not a page left open all day. */
export const KEEP_MS = 30 * 60_000;

const CUT_SHORT = new Set<unknown>(["time", "timed_out", "table", "error", "unread", "no_index"]);
/** Whether a search in the answer stopped for time or a failed read (as core/route_cache.py keepable reads it). */
const cutShort = (part: object, depth = 2): boolean =>
  Object.entries(part).some(([key, value]) =>
    value && typeof value === "object" ? depth > 0 && !Array.isArray(value) && cutShort(value, depth - 1) : /^(limited|fallback|alternate)$/.test(key) && CUT_SHORT.has(value),
  );

/** The ride time and the day a plan made now is for, where its request names neither. */
const moment = (now: number, zone: Zone) => whenAt(new Date(now), zone) + new Date(now).toLocaleDateString("en-US", { timeZone: zone });
/** Where the route starts. */
const zoneOf = (route: RouteResponse): Zone => {
  const at = route.geometry?.coordinates[0] as LonLat | undefined;
  return at ? zoneAt(at) : EASTERN;
};

export class RouteMemory {
  private kept: { body: string; route: RouteResponse; at: number; moment: string }[] = [];

  /** A whole plan's answer. Not a first or phone's route, one cut short, a run's (dusk), nor a trip by live docks or trains. */
  keep(body: string, preset: PresetId, route: RouteResponse, now = Date.now()): void {
    this.kept = this.kept.filter((k) => k.body !== body);
    if (route.provisional || route.offline || twoPointsOnly(preset) || runs(preset) || (route as { unread_m?: number }).unread_m || cutShort(route)) return;
    this.kept = [...this.kept, { body, route, at: now, moment: moment(now, zoneOf(route)) }].slice(-KEEP_ROUTES);
  }

  /** The route planned for this very request, where it may still be shown; used, it is the last to go. */
  find(body: string | null, now = Date.now()): RouteResponse | undefined {
    this.kept = this.kept.filter((k) => now - k.at < KEEP_MS && k.moment === moment(now, zoneOf(k.route)));
    const found = this.kept.find((k) => k.body === body);
    if (found) this.kept = [...this.kept.filter((k) => k !== found), found];
    return found?.route;
  }

  forget(route?: RouteResponse): void {
    this.kept = route ? this.kept.filter((k) => k.route !== route) : [];
  }
}
