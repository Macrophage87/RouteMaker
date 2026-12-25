/**
 * Bikeshare on the page (FOLLOWUP-BIKESHARE, OWNER-DECISIONS 243-245, 299-301): the words,
 * the map's walk legs and dock markers, and the credit, as plain functions so they can be
 * tested without a browser.
 *
 * The data comes from the API's `bikeshare` object, planned server side from the operator's
 * GBFS feeds; the page fetches nothing from the operator and keeps nothing of it. The
 * controls and the markers say "Bikeshare" and name no operator and show no mark; the one
 * place the operator is named is the plain source citation, `BIKESHARE_CREDIT`
 * (OWNER-DECISIONS 301), shown wherever bikeshare data is.
 */
import type { BikeshareEnding, BikesharePlan, BikeshareStop, RouteResponse } from "./api.ts";
import type { Bike, Ending } from "./dials.ts";
import { formatDistance, formatDuration } from "./format.ts";
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";

/**
 * The source citation (OWNER-DECISIONS 301: "Even if the license doesn't require crediting
 * them, sources need citing."), as the operator's name alone (OWNER-DECISIONS 304: "don't clog
 * up the map with extra words"): plain text, no logo, no brand styling, no wording of
 * affiliation. The fuller description is in docs/OPERATIONS.md. The same words as `core.gbfs.CREDIT`, which tests/test_bikeshare_api.py holds
 * this to. The owner confirms the wording.
 */
export const BIKESHARE_CREDIT = "Capital Bikeshare";

/** The operator's page on e-bike parking rules (OWNER-DECISIONS 305), shown as text and a link. */
export const EBIKE_PAGE = "https://capitalbikeshare.com/how-it-works/ebike";

/** A sentence as text and links: the e-bike page's address becomes a link, the rest stays text. */
export function linkParts(text: string): { text: string; href?: string }[] {
  const at = text.indexOf(EBIKE_PAGE);
  if (at < 0) return [{ text }];
  const parts: { text: string; href?: string }[] = [];
  if (at > 0) parts.push({ text: text.slice(0, at) });
  parts.push({ text: EBIKE_PAGE, href: EBIKE_PAGE });
  const rest = text.slice(at + EBIKE_PAGE.length);
  if (rest) parts.push({ text: rest });
  return parts;
}

export const BIKES: readonly { id: Bike; label: string; hint: string }[] = [
  {
    id: "classic",
    get label() {
      return t("Classic bike");
    },
    get hint() {
      return t("A few gears and heavy: slower, and hills count against a route.");
    },
  },
  {
    id: "ebike",
    get label() {
      return t("E-bike");
    },
    get hint() {
      return t("Assisted: hills barely count and the pace is faster. It may also start from an e-bike left outside a dock.");
    },
  },
];

/** The e-bike's words where every ride is dock to dock (Bikeshare + transit). */
export const ebikeDockHint = (): string => t("Assisted: hills barely count and the pace is faster.");

export function bikeLabel(bike: Bike): string {
  return BIKES.find((b) => b.id === bike)?.label ?? bike;
}

/** The plan's heading: "Bikeshare plan: classic bike", or on a Rebalance Ride "Rebalance Ride: classic bike". */
export function planHeading(plan: Pick<BikesharePlan, "bike" | "rebalance">): string {
  return `${plan.rebalance ? "Rebalance Ride" : "Bikeshare plan"}: ${bikeLabel(plan.bike).toLowerCase()}`;
}

export function bikeshareOf(route: Pick<RouteResponse, "bikeshare"> | null | undefined): BikesharePlan | null {
  return route?.bikeshare ?? null;
}

/** Whether bikeshare data is displayed with this route: its credit goes wherever it is. */
export function showsBikeshare(route: Pick<RouteResponse, "bikeshare"> | null | undefined): boolean {
  return bikeshareOf(route) !== null;
}

/** The route panel's credits: the route's own, and the bikeshare source citation wherever bikeshare data is shown. */
export function routeCredits(route: Pick<RouteResponse, "attribution" | "bikeshare" | "transit">): string[] {
  const credits = [...route.attribution];
  if (bikeshareOf(route) && !credits.includes(BIKESHARE_CREDIT)) credits.push(BIKESHARE_CREDIT);
  // A transit ride type's schedule sources (each system's, from systems.json), and the operator's wherever its docks are used.
  if (route.transit) {
    if (route.transit.mode === "bikeshare-transit" && !credits.includes(BIKESHARE_CREDIT)) credits.push(BIKESHARE_CREDIT);
    for (const credit of route.transit.credits) if (!credits.includes(credit)) credits.push(credit);
  }
  return credits;
}

// --- The map -------------------------------------------------------------------

/**
 * Walk legs are drawn dotted, in a dark neutral with a white casing, against the route's
 * solid line in its stress colours: told apart by pattern and width, never by colour alone,
 * and the panel's legend and steps name them.
 */
export const WALK_COLOUR = "#3d3d3d";
export const WALK_CASING = "#ffffff";
export const WALK_LINE_WIDTH = 4;
export const WALK_CASING_WIDTH = 8;
/** In line widths: a dot and a gap (line-dasharray, with round caps for dots). */
export const WALK_DASH: [number, number] = [0.1, 2];

export interface WalkFeatureCollection {
  type: "FeatureCollection";
  features: { type: "Feature"; properties: { leg: "start" | "end" | "past" }; geometry: { type: "LineString"; coordinates: LonLat[] } }[];
}

export function walkFeatures(plan: BikesharePlan | null): WalkFeatureCollection {
  const features: WalkFeatureCollection["features"] = [];
  if (plan?.walk_start && plan.walk_start.geometry.coordinates.length >= 2) {
    features.push({ type: "Feature", properties: { leg: "start" }, geometry: plan.walk_start.geometry });
  }
  if (plan?.walk_end && plan.walk_end.geometry.coordinates.length >= 2) {
    features.push({ type: "Feature", properties: { leg: "end" }, geometry: plan.walk_end.geometry });
  }
  return { type: "FeatureCollection", features };
}

/** The walk legs a route draws: a Bikeshare plan's, else the walks at its ends where the ride stops short (`walk_in`). */
export function routeWalkFeatures(route: RouteResponse | null): WalkFeatureCollection {
  const plan = bikeshareOf(route);
  if (plan) return walkFeatures(plan);
  const features: WalkFeatureCollection["features"] = [];
  for (const leg of ["start", "end"] as const) {
    const walk = route?.walk_in?.[leg];
    if (walk && walk.geometry.coordinates.length >= 2) features.push({ type: "Feature", properties: { leg }, geometry: walk.geometry });
  }
  // Novice and Nervous's walks past a short busy stretch, on the sidewalk beside it (v0.11.0; core.novice_walks).
  for (const walk of route?.novice?.walks ?? []) {
    if (walk.geometry.coordinates.length >= 2) features.push({ type: "Feature", properties: { leg: "past" }, geometry: walk.geometry });
  }
  return { type: "FeatureCollection", features };
}

export interface DockMarker {
  role: "take" | "return";
  lon: number;
  lat: number;
  /** The badge on the marker: 1 to take a bike, 2 to return it (shape and number, not colour); 3 and 4 for a transit trip's second share bike. */
  badge: string;
  /** What a screen reader says: the whole text equivalent of the marker. */
  label: string;
}

/** A dock's count in words: "5 classic bikes available" to take a bike, "3 free slots" to return one. */
export function dockCountWords(stop: BikeshareStop, bike: Bike, taking: boolean): string {
  // Whole phrases, so a language with its own plural and word order says them its own way (routing audit D30).
  if (stop.availability === "unknown") return t("availability unknown");
  if (taking) {
    const n = stop.bikes_available ?? 0;
    if (bike === "ebike") return n === 1 ? t("1 e-bike available") : t("{n} e-bikes available", { n });
    return n === 1 ? t("1 classic bike available") : t("{n} classic bikes available", { n });
  }
  const n = stop.docks_available ?? 0;
  return n === 1 ? t("1 free slot") : t("{n} free slots", { n });
}

/** Where a bike is taken and where it is returned, as markers; an out-of-dock end has no marker of its own (the End point is there). */
export function dockMarkers(plan: BikesharePlan | null): DockMarker[] {
  if (!plan) return [];
  const markers: DockMarker[] = [];
  const { start, end } = plan;
  markers.push({
    role: "take",
    lon: start.lon,
    lat: start.lat,
    badge: "1",
    label:
      start.kind === "free_bike"
        ? t("Step 1: take an e-bike parked outside a dock")
        : plan.bike === "ebike"
          ? t("Step 1: take an e-bike at the dock at {place}, {count}", { place: start.name, count: dockCountWords(start, plan.bike, true) })
          : t("Step 1: take a classic bike at the dock at {place}, {count}", { place: start.name, count: dockCountWords(start, plan.bike, true) }),
  });
  if (end.kind === "dock") {
    markers.push({
      role: "return",
      lon: end.lon,
      lat: end.lat,
      badge: "2",
      label: t("Step 2: return the bike at the dock at {place}, {count}", { place: end.name, count: dockCountWords(end, plan.bike, false) }),
    });
  }
  return markers;
}

// --- The words -------------------------------------------------------------------

/** What a screen reader hears when a bikeshare plan arrives: the plan in plain words, US units first. */
export function bikeshareSaid(route: Pick<RouteResponse, "bikeshare">): string | null {
  const plan = bikeshareOf(route);
  if (!plan) return null;
  const said = t("Bikeshare plan: {summary}", { summary: plan.summary });
  return plan.availability === "unknown" ? `${said} ${t("Availability is unknown.")}` : said;
}

/**
 * The trip's time from door to door, walks included, as the server totals it: every trip's on one with stops. `whole`
 * is false where a later trip could not be planned now, so the time is to stop 1 alone.
 */
export function doorToDoor(plan: Pick<BikesharePlan, "total_s" | "trip_total_s" | "later" | "later_note">): { seconds: number; whole: boolean } {
  if (!plan.later?.length && !plan.later_note) return { seconds: plan.total_s, whole: true };
  return plan.trip_total_s != null ? { seconds: plan.trip_total_s, whole: true } : { seconds: plan.total_s, whole: false };
}

/** The totals, as dt/dd rows: walking, riding, the time at the docks, and all of it. */
export function totals(plan: BikesharePlan): { label: string; value: string }[] {
  const rows = [
    { label: t("Walking"), value: `${formatDistance(plan.walk_m)}, ${formatDuration(plan.walk_s)}` },
    { label: t("Riding"), value: `${formatDistance(plan.ride_m)}, ${formatDuration(plan.ride_s)}` },
  ];
  // Taking and returning the bike, in the total too; a plan saved before it was counted has neither.
  if (plan.dock_s) rows.push({ label: t("At the docks"), value: formatDuration(plan.dock_s) });
  // A trip with stops (v0.22.0): the rows above are the first trip's, to stop 1; the whole trip's time after them.
  // "Breaks", not "stops": a stop here is a place on the route (the 2026-11-07 review).
  if (plan.later?.length && plan.trip_total_s != null) {
    rows.push({ label: t("To stop 1, not counting breaks"), value: formatDuration(plan.total_s) });
    rows.push({ label: t("Whole trip, not counting breaks"), value: formatDuration(plan.trip_total_s) });
  } else rows.push({ label: t("Total time, without stops"), value: formatDuration(plan.total_s) });
  return rows;
}

/** A trip with stops: the map draws the first trip, and each later one is planned again at its stop (v0.22.0). */
export function laterTripsNote(): string {
  return t(
    "The map shows the trip to stop 1. At each stop you return the bike, and the next trip is planned again from there, with the bikes and docks free then.",
  );
}

/**
 * The plan's notes by where they are said (core/bikeshare.py note_kinds): `shown`, what changes the choice, one short
 * line each, never folded; `detail`, why the plan is as it is. An older plan's come with no kind: all shown, as written.
 */
export function bikeshareNotes(plan: BikesharePlan): { shown: string[]; detail: string[] } {
  const later = plan.later_note ? [plan.later_note] : [];
  if (!plan.note_kinds) return { shown: [...plan.notes, ...later], detail: [] };
  const shown: string[] = [];
  const detail: string[] = [];
  if (plan.availability !== "live") shown.push(plan.availability === "stale" ? t("Counts may be out of date") : t("Bike and dock counts unknown"));
  plan.notes.forEach((note, i) => {
    const kind = plan.note_kinds?.[i];
    if (kind === "counts") return;
    if (kind === "walk_instead" && plan.walk_instead) {
      const { duration_s } = plan.walk_instead;
      const time = formatDuration(duration_s);
      // The minutes as both are shown (core/bikeshare.py _walk_note).
      const minutes = (seconds: number) => Math.max(1, Math.round(seconds / 60));
      shown.push(minutes(plan.total_s) > minutes(duration_s) ? t("Walking is quicker: {time}", { time }) : t("Walking takes about as long: {time}", { time }));
    } else if (kind === "long_walk") {
      const first = note.includes("from the start");
      const walk = first ? plan.walk_start : plan.walk_end;
      const distance = formatDistance(walk?.distance_m ?? 0);
      shown.push(first ? t("Long walk to the bike: {distance}", { distance }) : t("Long walk from the bike: {distance}", { distance }));
    } else (kind === "detail" ? detail : shown).push(note);
  });
  return { shown: [...shown, ...later], detail };
}

/** The heading of a later trip's steps. */
export function laterHeading(stop: number): string {
  return t("From stop {n}", { n: stop });
}

/** The ending choices: only the offered ones can be chosen; the others say why not. */
export function endingChoices(plan: BikesharePlan): { offered: BikeshareEnding[]; declined: BikeshareEnding[] } {
  return {
    offered: plan.endings.filter((e) => e.offered),
    declined: plan.endings.filter((e) => !e.offered && e.reason !== "classic_bikes_end_at_docks"),
  };
}

export function endingLabel(kind: Ending): string {
  return kind === "outside_dock" ? t("At your destination, outside a dock") : t("At a dock, then walk");
}

/** Whether the choice of ending is a real one: more than the dock is offered. */
export function hasEndingChoice(plan: BikesharePlan): boolean {
  return endingChoices(plan).offered.length > 1;
}
