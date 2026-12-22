/**
 * Go and Plan (UI-CLEANUP, the owner's two ways of using the app, 2026-10-11): "The first is commuting.
 * Basically, I'd want to pull out my phone, type in the destination, and go ... For planning, there's a
 * lot more time and coordination available." Go is the phone's few-steps view (one Where to? box, the
 * best route, Start); Plan is the full panel. Both use the same engine, settings and link.
 *
 * Which view the app opens in (the owner's choices 1 and 2 of 2026-10-11, approving the mockup):
 * - a tab keeps the view it was in (a reload of a Go route stays in Go);
 * - a link with a plan in it (a shared route) opens in Plan on a wider screen;
 * - else a phone opens in Go and a wider screen in Plan. My Go's "Open in" was dropped (the owner, 2026-10-22:
 *   "It should open in plan on a computer and go on a phone"); a press of Go or Plan is kept for the tab only.
 *
 * Pure, so the order is tested without a browser; App reads and writes the two stores.
 */

import { coordinatesText } from "./geocode.ts";
import { LOCATE_MESSAGES, iosHomeScreenApp, type LocateFailure, type LocateResult } from "./geolocation.ts";
import { haversineM, insideCoverage, type LonLat } from "./geo.ts";
import { formatAboutRadius } from "./format.ts";
import { fullStop, t } from "./i18n.ts";
import { OLD_POINTS_PARAM, POINTS_PARAM } from "./planHash.ts";

/**
 * Review (the owner, 2026-10-16: "Basically we'd have 3 modes for people who have admin access go/plan/review") is
 * the third, offered to an instance admin only (a closures reviewer too): its queues of roads to rule on
 * (ReviewMode.tsx). Everyone else has exactly Go and Plan.
 */
export type AppMode = "go" | "plan" | "review";

/** My Go's old "Open in" (still in the saved shape, /api/me/go's open_in; no longer read to choose a view). */
export type OpenIn = "" | "go" | "plan";

/** The tab's own view (sessionStorage): kept across a reload, forgotten with the tab. */
export const TAB_MODE_KEY = "routemaker.tab-mode";

export const MODE_LABEL: Record<AppMode, string> = { go: "Go", plan: "Plan", review: "Review" };

/** What each view is for, said as the switch's description. */
export const MODE_SWITCH_HINT = t("Go: type a place and ride. Plan: every tool. Both keep the same route.");
/** The same with Review, for an admin. */
export const MODE_SWITCH_HINT_REVIEW = `${MODE_SWITCH_HINT} ${t("Review: roads waiting for your ruling.")}`;

/** The views the switch offers: Review only to someone who may review. */
export function switchModes(canReview: boolean): AppMode[] {
  return canReview ? ["go", "plan", "review"] : ["go", "plan"];
}

/** The switch's landmark-free group name. */
export const MODE_SWITCH_NAME = t("View");

export function isMode(value: unknown): value is AppMode {
  return value === "go" || value === "plan" || value === "review";
}

interface TabStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

function tabStore(): TabStore | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

/** The tab's own view, if it has one (a refused store has none). */
export function readTabMode(store: TabStore | null = tabStore()): AppMode | null {
  try {
    const value = store?.getItem(TAB_MODE_KEY);
    return isMode(value) ? value : null;
  } catch {
    return null;
  }
}

/** Keep the tab's view for a reload; not kept, the view still holds for this page. */
export function writeTabMode(mode: AppMode, store: TabStore | null = tabStore()): void {
  try {
    store?.setItem(TAB_MODE_KEY, mode);
  } catch {
    // Not kept.
  }
}

export function isOpenIn(value: unknown): value is OpenIn {
  return value === "" || value === "go" || value === "plan";
}

/** Whether this device last left the app in Review (localStorage; Review is not one of My Go's choices). */
export const LAST_REVIEW_KEY = "routemaker.last-review";

interface DeviceStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function deviceStore(): DeviceStore | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function readLastReview(store: DeviceStore | null = deviceStore()): boolean {
  try {
    return store?.getItem(LAST_REVIEW_KEY) === "1";
  } catch {
    return false;
  }
}

export function writeLastReview(on: boolean, store: DeviceStore | null = deviceStore()): void {
  try {
    if (on) store?.setItem(LAST_REVIEW_KEY, "1");
    else store?.removeItem(LAST_REVIEW_KEY);
  } catch {
    // Not kept.
  }
}

/**
 * Whether the app, once it knows the account may review, moves to Review: the device was last left in it, and the
 * view opened was the screen's or My Go's guess (a tab's own view or a shared link wins), with no switch since.
 */
export function reopenReview(state: { lastReview: boolean; canReview: boolean; by: "tab" | "link" | "my-go" | "screen"; switched: boolean; mode: AppMode }): boolean {
  return state.lastReview && state.canReview && !state.switched && state.mode !== "review" && (state.by === "screen" || state.by === "my-go");
}

/** Whether the address carries a plan (a shared link): its points or its ride, not only a map position. */
export function hasPlanLink(hash: string): boolean {
  const body = hash.replace(/^#/, "");
  if (!body) return false;
  return body.split("&").some((part) => {
    const key = part.split("=")[0];
    // Its stops in either form (lib/planHash.ts: `q=` now, `p=` in an older link).
    return key === POINTS_PARAM || key === OLD_POINTS_PARAM || key === "preset" || key === "loop" || key === "gpx";
  });
}

export interface OpeningInputs {
  /** The tab's own view, if it has one. */
  tab: AppMode | null;
  /** The address carries a plan. */
  planLink: boolean;
  /** The screen is wide (not the phone layout). */
  wide: boolean;
}

/**
 * The view to open in, and why (the why decides whether a later My Go may still change it). A link opens
 * in Plan only on a wide screen: a phone opens in Go (the owner, 2026-10-19: "Have go open by default on
 * phones"), with the link's points, which Go shows and rides. The app writes its own ride type into the
 * address, so a phone that reloaded the app with it went to Plan. There is no Open in setting any more (the
 * owner, 2026-10-22: "It should open in plan on a computer and go on a phone"): a saved open_in is ignored.
 */
export function openingMode(inputs: OpeningInputs): { mode: AppMode; by: "tab" | "link" | "screen" } {
  if (inputs.tab) return { mode: inputs.tab, by: "tab" };
  if (inputs.planLink && inputs.wide) return { mode: "plan", by: "link" };
  return { mode: inputs.wide ? "plan" : "go", by: "screen" };
}

/**
 * Whether the account's My Go, arriving after the app opened, may still set Go's ride type: only when the
 * view was the screen's guess and the rider has not switched since.
 */
export function laterMyGoApplies(by: "tab" | "link" | "screen", switched: boolean): boolean {
  return !switched && by === "screen";
}

/** What a switch says, politely, once the view has changed. */
export function modeSaid(mode: AppMode): string {
  if (mode === "review") return t("Review: roads waiting for your ruling.");
  return mode === "go" ? t("Go: type a place, then Start.") : t("Plan: the full planner.");
}

// ---- Go's start (the owner, 2026-10-11 19:53 UTC: "in go, make the current location the starting location by default") ----

/**
 * Where Go's start stands: looking, the rider's location found, not available, or not asked yet. Not available
 * says why where it matters (P11): the location blocked ("denied"), or found outside the map ("outside").
 */
export type GoStart = { kind: "idle" } | { kind: "locating" } | { kind: "here"; point: [number, number]; at: number } | { kind: "none"; why?: GoStartMissing };
export type GoStartMissing = "denied" | "outside";

/** Go's start not available, and why (goStartLine): from a look-up's answer, the fix outside the map or a denial. */
export function goStartNone(result: LocateResult): GoStart {
  if (result.ok) return insideCoverage(result.fix.point) ? { kind: "none" } : { kind: "none", why: "outside" };
  return result.reason === "denied" ? { kind: "none", why: "denied" } : { kind: "none" };
}

/**
 * How long a found location stays Go's start (the owner, 2026-10-19: "Go mode sometimes picks a stale current
 * location"). Go looks the location up once when it opens, but a page or the phone app can stay open for hours (the
 * app kept in the background after a ride), so a fix older than this is looked up again before a destination is
 * routed from it, and when the page comes back into view.
 */
export const GO_START_MAX_AGE_MS = 2 * 60_000;

/** Go's start at the location just found, stamped with when it was found. */
export function goHereStart(point: [number, number], at: number = Date.now()): GoStart {
  return { kind: "here", point, at };
}

/** Whether Go's start is a location found longer ago than GO_START_MAX_AGE_MS (a clock set back counts as stale too). */
export function goStartStale(start: GoStart, now: number = Date.now()): boolean {
  if (start.kind !== "here") return false;
  const age = now - start.at;
  return !(age >= 0 && age <= GO_START_MAX_AGE_MS);
}

/**
 * A fix less sure than this is rough (the owner, 2026-10-30: Go's dot sat miles from where he was). A phone's first
 * answer can come from cell towers or Wi-Fi before the GPS has a lock, a mile or more out. Go still shows it, with its
 * accuracy circle, but looks again every GO_ROUGH_AGAIN_MS, without the browser's cached fix, up to GO_ROUGH_TRIES
 * times (two minutes; then the page coming back into view starts the count again).
 */
export const GO_ROUGH_M = 1_000;
export const GO_ROUGH_AGAIN_MS = 20_000;
export const GO_ROUGH_TRIES = 6;

/** Whether a fix's accuracy (the browser's radius, metres; 0 when it gave none) makes it rough. */
export function goRough(accuracyM: number): boolean {
  return accuracyM > GO_ROUGH_M;
}

/** Whether Go's start is a rough fix found GO_ROUGH_AGAIN_MS or more ago (a clock set back counts too, as goStartStale). */
export function goRoughDue(start: GoStart, accuracyM: number, now: number = Date.now()): boolean {
  if (start.kind !== "here" || !goRough(accuracyM)) return false;
  const age = now - start.at;
  return age < 0 || age >= GO_ROUGH_AGAIN_MS;
}

/**
 * Whether Go looks its rough start up again now: the fix is due (goRoughDue) and fewer than GO_ROUGH_TRIES look-ups
 * have been made since the count last started (a sure fix, or the page back in view), so a phone that never gets a
 * GPS lock stops after two minutes rather than looking every 20 s for as long as Go is open (test-strength S6).
 */
export function goRoughAgain(start: GoStart, accuracyM: number, tries: number, now: number = Date.now()): boolean {
  return tries < GO_ROUGH_TRIES && goRoughDue(start, accuracyM, now);
}

/** The look-ups counted once one again has given Go its fix: a sure fix starts the count again, a rough one keeps it. */
export function goRoughTriesAfter(tries: number, accuracyM: number): number {
  return goRough(accuracyM) ? tries : 0;
}

/** Said politely when the location becomes the start, and shown on Go's start line. */
export const GO_START_SAID = t("Start: your current location.");
/** Said politely (and shown) when the location could not be had: denied, unavailable or timed out. */
export const GO_START_UNAVAILABLE = t("Current location not available; type a start.");
/**
 * Go's start line with the location blocked (P11): the reason and both ways on, on the one line above the start box,
 * in place of a notice under the sheet. An iPhone Home Screen app has no site settings (geolocation.ts iosHomeScreenApp).
 */
export const GO_LOCATION_OFF = iosHomeScreenApp()
  ? t("Location off. Type a start, or allow location in iPhone Settings.")
  : t("Location off. Type a start, or allow location in site settings.");
/** Roam's press with the location blocked: Go stays, and says why in one line (P11). */
export const ROAM_LOCATION_OFF = iosHomeScreenApp()
  ? t("Roam needs your location. Allow location in iPhone Settings.")
  : t("Roam needs your location. Allow location in site settings.");

/**
 * Whether Go asks for the location now: only in Go (never in Plan), once per page, and only while the plan
 * has no point, so a start from the link (or one typed first) wins.
 */
export function shouldAskGoStart(state: { mode: AppMode; asked: boolean; pointCount: number }): boolean {
  return state.mode === "go" && !state.asked && state.pointCount === 0;
}

/**
 * Go's start line for a rough fix (goRough): how rough, miles first, since at Go's opening zoom the accuracy circle's
 * edge is off the screen and the map only takes a tint (the v0.16.0 a11y review, finding 4).
 */
export function goRoughStartLine(accuracyM: number): string {
  return t("Start: your location, within about {distance}", { distance: formatAboutRadius(accuracyM) });
}

/** Said politely when the location becomes Go's start: GO_START_SAID, or for a rough fix how rough. */
export function goStartSaid(accuracyM: number): string {
  return goRough(accuracyM) ? goRoughStartLine(accuracyM) + fullStop() : GO_START_SAID;
}

/**
 * Go's start line: the plan's own first point when there is one (from the link or typed: it replaces
 * the location), else the location (with how rough, when the fix's `accuracyM` is rough), else what is happening.
 */
export function goStartLine(start: GoStart, firstPointName: string | null, accuracyM: number = 0): string {
  if (firstPointName !== null) return t("Start: {place}", { place: firstPointName });
  if (start.kind === "here") return goRough(accuracyM) ? goRoughStartLine(accuracyM) : t("Start: your current location");
  if (start.kind === "locating") return t("Start: finding your location…");
  if (start.kind === "none" && start.why === "denied") return GO_LOCATION_OFF;
  return t("Start: none yet; type a start");
}

/** The start Go routes from: the plan's first point, else the location found recently (goStartStale); null when there is neither. */
export function goRouteStart(points: readonly [number, number][], start: GoStart, now: number = Date.now()): { point: [number, number]; located: boolean } | null {
  if (points.length > 0) return { point: points[0], located: false };
  if (start.kind === "here" && !goStartStale(start, now)) return { point: start.point, located: true };
  return null;
}

/**
 * What a destination picked in Go does (review of PR #95): route at once from the start Go has; wait while the
 * location is still being found (the pick is kept and routed when it comes, never dropped); or, with no
 * location, look it up once more and, failing that, keep the destination and ask for a start (the start box),
 * so the destination is never made the start. A location found too long ago is looked up again, as if there were none.
 */
export type GoPick = { kind: "route"; point: [number, number]; located: boolean } | { kind: "wait" } | { kind: "locate" };

export function goPickAction(points: readonly [number, number][], start: GoStart, now: number = Date.now()): GoPick {
  const known = goRouteStart(points, start, now);
  if (known !== null) return { kind: "route", ...known };
  return start.kind === "locating" ? { kind: "wait" } : { kind: "locate" };
}

/**
 * A destination set in Go when Go's start is the location (the owner, 2026-10-19: "update when setting a destination
 * too"): the location is looked up again, for at most GO_PICK_LOOK_MS, so the route starts where the rider is now.
 * A fix that came in time, inside the map and more than GO_PICK_MOVED_M from the start Go had is the start; otherwise
 * the start Go had (found within GO_START_MAX_AGE_MS, or the pick would have looked it up from scratch) stands, so a
 * rider who has not moved keeps the route asked for early (goEarly) and a slow GPS never holds the route up for long.
 */
export const GO_PICK_LOOK_MS = 3_000;
export const GO_PICK_MOVED_M = 25;

export function goPickStart(prior: [number, number], fix: { point: [number, number] } | null): { point: [number, number]; moved: boolean } {
  if (fix && insideCoverage(fix.point) && haversineM(prior, fix.point) > GO_PICK_MOVED_M) return { point: fix.point, moved: true };
  return { point: prior, moved: false };
}

/**
 * Go's dot follows the rider (the owner, 2026-11-21: "The current location doesn't update"): while Go shows the
 * location as its start, before a destination, with a sure fix, the location is looked up again every GO_FOLLOW_MS
 * (one look-up each time, as Locate's; no watch). Our default, unmeasured: often enough for a rider walking or
 * rolling about, rare enough for the battery; a ride or Roam has its own watch for riding.
 */
export const GO_FOLLOW_MS = 15_000;

/**
 * Where Go's start (and dot) moves after a follow look-up, or null to keep it: only a sure fix (a rough one is
 * goRoughAgain's) inside the map, more than GO_PICK_MOVED_M from the dot, so GPS jitter never asks for the early
 * route Home again.
 */
export function goFollowTo(start: GoStart, fix: { point: [number, number]; accuracyM: number }): [number, number] | null {
  if (start.kind !== "here" || goRough(fix.accuracyM)) return null;
  const next = goPickStart(start.point, fix);
  return next.moved ? next.point : null;
}

/**
 * Whether Go looks its start up again because the last fix was outside the map (the owner, 2026-12-21: "Says outside
 * the region when I'm in Florida", the first fix after a flight). It keeps looking, back in view and every
 * GO_FOLLOW_MS, so the start (and the notice) follow once the rider is inside an area.
 */
export function goOutsideLooksAgain(start: GoStart): boolean {
  return start.kind === "none" && start.why === "outside";
}

/**
 * Whether Go looks its start up again when the app comes back into view (the owner, 2026-12-18: "If you travel away from
 * the spot and close the app, it still keeps it"). The follow look-up (GO_FOLLOW_MS) keeps a start's time fresh while
 * Go is in view, so a start older than one follow interval means the app was away and the rider may have moved.
 * A clock set back counts too, as goStartStale.
 */
export function goBackInViewLooks(start: GoStart, now: number = Date.now()): boolean {
  if (start.kind !== "here") return false;
  const age = now - start.at;
  return age < 0 || age >= GO_FOLLOW_MS;
}

/**
 * Go's warm look-up (routing audit S28): while the rider is in Where to? (the box takes the focus, or an early start
 * fires), a location older than this is looked up again quietly, so the destination's own look-up (GO_PICK_LOOK_MS)
 * gets the browser's recent fix (LOCATE_OPTIONS.maximumAge, 30 s) at once instead of waiting on the GPS. At most one
 * warm look-up per this long, so a box focused again and again costs no more GPS.
 */
export const GO_WARM_AFTER_MS = 20_000;

/** Whether Go's start (the location) is old enough for a warm look-up, and the last one was long enough ago. */
export function goWarmDue(start: GoStart, lastWarm: number | null, now: number = Date.now()): boolean {
  if (start.kind !== "here") return false;
  if (lastWarm !== null && now - lastWarm >= 0 && now - lastWarm < GO_WARM_AFTER_MS) return false;
  const age = now - start.at;
  // A clock set back is not trusted, as goStartStale.
  return age < 0 || age >= GO_WARM_AFTER_MS;
}

/** Shown and said while a picked destination waits for the location. */
export function goDestinationLocating(name: string): string {
  return t("To {place}: finding your location for the start…", { place: name });
}

/** Shown and said when a picked destination has no start: the location is not available. */
export function goDestinationNeedsStart(name: string): string {
  return t("To {place}. {why}", { place: name, why: GO_START_UNAVAILABLE });
}

/**
 * What a map press does in Go (the owner, 2026-10-12: "When on Go mode, make it so the location you press is the
 * end"): a press on the open map (or the keyboard's Set destination at map center) is the destination, in place of
 * any destination before it, and is routed as a destination picked in the search is (goPickAction): from the start
 * Go has, else it waits for one. A press on a station, a place's letter or a water stop still opens its card. In
 * Plan a press adds a point as before. This replaces the tap that was the start of a waiting destination (PR #95's
 * follow-up review): with no location, the start is typed in the start box.
 *
 * Since 2026-10-28 (the owner: "Put the route here as a big button on top of the card") a tap on the open map in Go
 * opens the road card first, and its big Route here makes the spot the destination as the tap did (App's tapMap and
 * goRouteHere): two taps, so a stray tap never plans a ride. Map tools' Set destination at map center still routes at once.
 */
export function goTapSetsEnd(mode: AppMode): boolean {
  return mode === "go";
}

/**
 * Go keeps its route as it is on the map until Edit route is opened (Stephen 2026-11-20: "When loading a route, have
 * it locked unless you intentionally want to edit it, stray clicks change the route too often", and "Or offer a way to
 * lock a route in general"): a drag of the line or of a point, and a point's menu, change nothing then. Edit route, the
 * route card's own button, is the unlock, so Go gains no control; Plan, where routes are made, stays free.
 */
export function mapEditsLocked(mode: AppMode, editRouteOpen: boolean): boolean {
  return mode === "go" && !editRouteOpen;
}

/** A point that is the rider's location, as Go's route card and the points list name it (edit-route redesign). */
export const YOUR_LOCATION = t("Your location");

/**
 * Go's name for a destination, the same in what is said and on the sheet's "To …": its place name once known (a
 * pressed spot's is looked up after it is placed, and the sheet takes it when it comes), else its coordinates.
 */
export function goPlaceName(name: string | undefined, point: LonLat): string {
  return name ?? coordinatesText(point);
}

/** Said when a press on the map sets Go's destination: an essential, said at Brief and at Full. */
export function goDestinationSet(name: string): string {
  return t("Destination set: {place}.", { place: name });
}

/**
 * Said when a pressed destination has no start and must wait: "Destination set" and what it waits for, in one
 * announcement. Said apart, the second replaced the first in the live region a moment later (about 140 ms with
 * the location denied), so a screen reader could miss the essential part.
 */
export function goPressLocatingSaid(name: string): string {
  return `${goDestinationSet(name)} ${t("Finding your location for the start…")}`;
}

/**
 * Why Go's Locate could not find the rider, for a destination waiting on it: Locate's own reason (what to allow or
 * try), ending in typing a start, as the start box asks, in place of searching for a place.
 */
export function goStartFailedReason(reason: LocateFailure): string {
  return LOCATE_MESSAGES[reason].replace(/search for a place\.$/, "type a start.").replace(/Search for a place instead\.$/, "Type a start instead.")
    .replace(/busque un lugar\.$/, "escriba un inicio.")
    .replace(/Busque un lugar\.$/, "Escriba un inicio.");
}

/** Shown when a destination waited on Go's Locate and it failed: the destination and Locate's reason. */
export function goDestinationNeedsStartBecause(name: string, reason: LocateFailure): string {
  return t("To {place}. {why}", { place: name, why: goStartFailedReason(reason) });
}

/** Said when a pressed destination waited on Go's Locate and it failed: one announcement, as goPressNeedsStartSaid. */
export function goPressNeedsStartBecause(name: string, reason: LocateFailure): string {
  return `${goDestinationSet(name)} ${goStartFailedReason(reason)}`;
}

/**
 * How long Go's look-up for a pressed destination may take before the press is said with "Finding your location for
 * the start…": a denial answers well inside it and is said once ("Current location not available"); a slow fix or a
 * timeout (up to a minute) is not left silent.
 */
export const GO_PRESS_LOCATING_SAY_MS = 1000;

/** Said when a pressed destination has no start and the location is not available: one announcement, as above. */
export function goPressNeedsStartSaid(name: string): string {
  return `${goDestinationSet(name)} ${GO_START_UNAVAILABLE}`;
}

/**
 * What is said when a pressed destination is routed at once: at Full the extra "Planning a route" narration
 * follows it in the same sentence (one announcement, so neither is lost); at Brief only the destination.
 */
export function goTapRoutedSaid(name: string, located: boolean, full: boolean): string {
  const set = goDestinationSet(name);
  return full ? `${set} ${located ? t("Planning a route from your location.") : t("Planning a route from your start.")}` : set;
}
