/**
 * The transit ride types on the page (TRANSIT-ASSIST; Stephen, 2026-10-12): Own Bike + 🚆🚌 and
 * Bikeshare + 🚶🚆🚌. The API answers each with its best combination (core.transit): the route's
 * line is the first ride leg, and the route's `transit` object is the whole trip, step by step, with
 * a scheduled total and the time of riding the whole way. These are the words, the map's lines and
 * markers and the credit, as plain functions so they can be tested without a browser.
 *
 * The times are scheduled (the systems' timetables) except where WMATA predicts a Metro or Metrobus
 * departure on a plan for now (v0.10.0): the words say "about" and "scheduled", or "live", wherever a
 * time is given.
 */
import type { ClosedStation, RouteResponse, StressSpan, TransitAlert, TransitOption, TransitPlan, TransitStep } from "./api.ts";
import type { Dials } from "./dials.ts";
import { formatDistance } from "./format.ts";
import type { LonLat } from "./geo.ts";
import { englishOf, language, t } from "./i18n.ts";
import { isTransit, presetSaid, rideIdOf, type PresetId } from "./presets.ts";
import { stressShares } from "./profileChart.ts";
import { routeSections, usableSpans, type RouteSection } from "./routeColours.ts";
import { legName, type LegWords } from "./transitMarks.ts";

/**
 * A trip's legs in the page's language (the v0.26.0 release review: Go's legs strip was English only). Read when
 * called, so a language picked later is used. A line's own name stays the agency's ("Red Line", "C53").
 */
export function legWords(): LegWords {
  return { bus: t("Bus"), train: t("Train"), or: (a, b) => t("{a} or {b}", { a, b }) };
}

export function transitOf(route: Pick<RouteResponse, "transit"> | null | undefined): TransitPlan | null {
  return route?.transit ?? null;
}

/** The route's door-to-door time as the totals show it: "about 28 min". */
export function transitTime(plan: TransitPlan): string {
  return t("about {minutes} min", { minutes: plan.minutes });
}

/** The total's name: live where a departure is WMATA's prediction, scheduled where the trip rides transit. */
export function transitTimeName(plan: Pick<TransitPlan, "scheduled" | "live_times">): string {
  if (plan.live_times) return t("Door-to-door time, with live departures");
  return plan.scheduled ? t("Door-to-door time, scheduled") : t("Door-to-door time");
}

/** The list's name, which a screen reader announces with the list. */
export const STEPS_LABEL = t("Steps, in order");
/**
 * The options' list's name (the owner, 2026-10-12: riding directly there always). Stephen, 2026-10-21: "order by time
 * to get there with a penalty for time taken on busy roads and intersections", each row saying its busy riding,
 * "which should explain why they might not be in complete order".
 */
export const OPTIONS_LABEL = t("Trips, best first, counting busy roads");
/** An older plan's notes come with no kind: the app's own, a system's bike rule and a dock's count, and a line's service. */
const OLD_KINDS: readonly [RegExp, string][] = [
  [/^Scheduled service: check for track work|^Departures marked live are WMATA's predictions/, "times"],
  [/^Metro: use the elevators|are counted now; check on arrival\.$/, "rule"],
  [/: no (?:weekend |holiday )?service\b/, "idle"],
];

/**
 * The plan's notes by where the panel says them (core/transit.py note_kind): `shown`, what changes the trip, never
 * folded; `steps`, a system's bike rule and why a line is not on the list, with the steps. A line not running is
 * listed only where the trip takes it, or takes none (P11). One that bars bikes is a warning on a trip that takes it,
 * else with the steps. A kind not known is shown.
 */
export function tripNotes(plan: Pick<TransitPlan, "notes" | "note_kinds" | "steps">): { shown: string[]; steps: string[] } {
  const used = [...new Set(plan.steps.flatMap((step) => step.lines ?? []).filter(Boolean))].map((line) => line.toLowerCase());
  const counted = plan.steps.some((step) => step.counted_now);
  const out = { shown: [] as string[], steps: [] as string[] };
  plan.notes.forEach((note, i) => {
    const kind = (plan.note_kinds ? plan.note_kinds[i] : OLD_KINDS.find(([words]) => words.test(note))?.[1]);
    if (kind === "times" || (kind === "dock" && counted)) return;
    const line = note.split(":")[0].toLowerCase();
    const takes = used.some((name) => line.endsWith(name));
    if (/: no bikes on board\b/.test(note)) out[takes ? "shown" : "steps"].push(note);
    else if (kind === "idle") {
      if (used.length === 0 || takes) out.steps.push(note);
    } else out[kind === "rule" || kind === "dock" ? "steps" : "shown"].push(note);
  });
  return out;
}

/** An alert's kinds in a headline, few and plain (core/alert_words.py KINDS). */
function alertKind(kind: string): string | null {
  switch (kind) {
    case "no_service":
      return t("no service");
    case "closed":
      return t("closure");
    case "shuttle_buses":
      return t("shuttle buses");
    case "single_tracking":
      return t("single tracking");
    case "delays":
      return t("delays");
    default:
      return null;
  }
}

/** "Red Line: single tracking, delays"; "Red Line: service alert" where its kind is not sure. */
export function alertHeadline(alert: Pick<TransitAlert, "lines" | "kinds">): string {
  const kinds = alert.kinds.map(alertKind).filter(Boolean).join(", ") || t("service alert");
  return alert.lines.length > 0 ? `${alert.lines.join(", ")}: ${kinds}` : kinds.charAt(0).toUpperCase() + kinds.slice(1);
}

/** A stop's name as a rider reads it: "M St NW+31 St NW" is "M St NW & 31 St NW"; a bus bay goes ("Friendship Heights, Bay C"). An older API joins them with a plus. */
export function stopName(name: string): string {
  return name.replace(/^the stop at /, "").replace(/\s*[+,]\s*Bay\b.*$/i, "").replace(/\s*\+\s*/g, " & ");
}

/** A station's way in or out is by the elevator. An older plan says it in its sentence alone, in the page's language. */
export function byElevator(step: Pick<TransitStep, "elevator" | "text">): boolean {
  return step.elevator ?? /\bby the elevator\b/.test(englishOf(step.text) ?? step.text);
}

/** The departure counted down to is a change's, after another train or bus: leaving sooner does not make it. */
export function atChange(plan: Pick<TransitPlan, "steps" | "departure">): boolean {
  return plan.steps.slice(0, plan.departure?.step ?? 0).some((step) => drawOf(step) === "transit");
}

/** The label of a time ridden: "Ride" is an outing in the other languages' catalogs, so they say their word for riding. */
export function rideWord(): string {
  return language() === "en" ? "Ride" : t("Riding");
}

/** Under a tenth of a mile is a crossing or a driveway: no busy roads to speak of. Our default, unmeasured. */
export const LITTLE_M = 160;

/** The transit legs an option takes, each named; none for riding or walking the whole way, or an older plan. */
export function optionLegs(option: Pick<TransitOption, "legs">): { shown: string; said: string }[] {
  return (option.legs ?? []).filter((leg) => !["walk", "ride", "bikeshare"].includes(leg.mode)).map((leg) => legName(leg, legWords()));
}

/**
 * An option's few figures, under its lines and time: on a share bike the ride's time and length, then the time on foot,
 * then its busy roads (Stephen, 2026-10-21: they explain a slower trip listed first), said to be unknown where they are.
 * `rideM`: the chosen trip's routed ride, over the list's estimate. Where your own bike is parked on the way, the ride is
 * both bikes': its length is.
 */
export function optionFigures(option: Pick<TransitOption, "legs" | "hop" | "busy_m" | "ride_m" | "walk">, rideM?: number | null): string[] {
  const minutes = (mode: string) => (option.legs ?? []).filter((leg) => leg.mode === mode).reduce((sum, leg) => sum + leg.minutes, 0);
  const share = minutes("bikeshare");
  const foot = option.walk ? 0 : minutes("walk");
  const metres = rideM ?? option.ride_m;
  const rides = share > 0 || minutes("ride") > 0;
  return [
    share > 0 && t("Ride {time}", { time: t("{min} min", { min: share + minutes("ride") }) }),
    share > 0 && metres ? formatDistance(metres) : "",
    foot > 0 && t("{time} on foot", { time: t("{min} min", { min: foot }) }),
    rides && option.busy_m === null && t("busy roads unknown"),
    option.busy_m != null && option.busy_m >= LITTLE_M && t("{distance} busy", { distance: formatDistance(option.busy_m) }),
    option.hop && t("Skips the busy stretch"),
  ].filter((words): words is string => !!words);
}

/** What is said when an option is chosen. */
export function optionChosenSaid(option: Pick<TransitOption, "label" | "minutes">): string {
  return t("Planning {option}, about {minutes} min.", { option: option.label, minutes: option.minutes });
}

/** The option the rider chose, held for one trip (its start and end), so a new trip starts from the quickest. */
export interface TransitPick {
  trip: string;
  key: string;
}

/** The request's dials with the chosen option, on a transit ride type and for the same trip only. */
export function withTransitOption(dials: Dials, preset: PresetId, pick: TransitPick | null, trip: string): Dials {
  const { transitOption: _old, ...rest } = dials;
  return isTransit(preset) && pick && pick.trip === trip ? { ...rest, transitOption: pick.key } : rest;
}

/** A station closed for the day, in words: "Camden Station, closed: no MARC weekend service". */
export function closedName(station: Pick<ClosedStation, "name" | "reason">): string {
  return t("{station}, closed: {reason}", { station: station.name, reason: station.reason });
}

/** What a screen reader hears when the plan arrives: the total, scheduled, and the comparison. Brief. */
export function transitSaid(route: Pick<RouteResponse, "transit" | "dials">): string | null {
  const plan = transitOf(route);
  if (!plan) return null;
  const parts = [t("{ride} planned: {summary}", { ride: presetSaid(rideIdOf(plan.mode, route.dials)), summary: plan.summary })];
  if (plan.comparison) parts.push(plan.comparison);
  const parked = plan.options.find((option) => option.chosen)?.parked_note;
  if (parked) parts.push(parked);
  else if (plan.bike_blackout) parts.push(t("Bikes aren't allowed on Metro today."));
  return parts.join(" ");
}

// --- The map -------------------------------------------------------------------

/**
 * How each step is drawn past the route's own line, told apart by pattern and never by colour
 * alone (the markers name Metro and the bus in text, and the panel lists every step):
 * Metro and bus dashed, walks dotted (as Bikeshare's), the far end's ride solid and thinner.
 */
export type TransitDraw = "transit" | "walk" | "ride";

export const TRANSIT_COLOUR = "#5b21b6";
export const TRANSIT_CASING = "#ffffff";
export const TRANSIT_LINE_WIDTH = 4;
export const TRANSIT_CASING_WIDTH = 8;

/** The ride map's train or bus path on the light map: cased dark, as WMATA's pale lines (Yellow, Silver) are on light ground. */
export const ONBOARD_CASING_LIGHT = "#1c1917";

/**
 * The on-board path's casing and its stops' rings for the map's flavour (MapView's onboard layers; the 2026-11-05
 * review: Yellow on a white casing was 1.1:1 on the light map). On the light map both are dark, so any line colour
 * is edged at 3:1 or more; on the dark map the white casing and the line-coloured rings stand out already.
 */
export function onBoardPaint(dark: boolean): { casing: string; stopRing: string | unknown[] } {
  if (!dark) return { casing: ONBOARD_CASING_LIGHT, stopRing: ONBOARD_CASING_LIGHT };
  return { casing: TRANSIT_CASING, stopRing: ["case", ["get", "off"], "#ffffff", ["get", "colour"]] };
}
/** In line widths: a long dash and a gap. */
export const TRANSIT_DASH: [number, number] = [2.5, 1.5];
export const RIDE_COLOUR = "#1d4ed8";
export const RIDE_LINE_WIDTH = 4;

export function drawOf(step: Pick<TransitStep, "mode">): TransitDraw | null {
  switch (step.mode) {
    case "metro":
    case "rail":
    case "light-rail":
    case "subway":
    case "bus":
    case "ferry":
      return "transit";
    case "walk":
    case "take":
      return "walk";
    case "ride":
    case "bikeshare":
      return "ride";
    default:
      return null;
  }
}

export interface TransitFeatureCollection {
  type: "FeatureCollection";
  features: { type: "Feature"; properties: { draw: TransitDraw }; geometry: { type: "LineString"; coordinates: LonLat[] } }[];
}

/**
 * A ride after the route's own line, cut into its coloured sections as the route is (its own bike
 * from the exit station, the far end's share bike; Stephen, v0.7.0: "it doesn't seem to include
 * the LTS of the section towards the destination"). Null for any other step, and for a ride the
 * API could not route in time, which is drawn as a plain line instead.
 */
export function rideSections(step: Pick<TransitStep, "mode" | "route_line" | "coordinates" | "stress_spans">): RouteSection[] | null {
  if (step.route_line || drawOf(step) !== "ride" || step.coordinates.length < 2) return null;
  return routeSections(step.coordinates, step.stress_spans ?? undefined);
}

/** Every later ride's coloured sections, in trip order, for the map's route sections beside the route's own. */
export function transitRideSections(plan: Pick<TransitPlan, "steps"> | null | undefined): RouteSection[] {
  return (plan?.steps ?? []).flatMap((step) => rideSections(step) ?? []);
}

/** The later rides drawn in the route's colours, as lines: the route's casing goes under them too. */
export function transitRideLines(plan: Pick<TransitPlan, "steps"> | null | undefined): LonLat[][] {
  return (plan?.steps ?? []).filter((step) => rideSections(step) !== null).map((step) => step.coordinates);
}

/**
 * The route's stress sections and every coloured later ride's after them, end to end, for the
 * legend's lengths: the legend names every colour on the map, the later rides' included. The
 * route's own where there are no coloured later rides.
 */
export function tripStressSpans(route: Pick<RouteResponse, "stress_spans"> & Partial<Pick<RouteResponse, "transit">>): StressSpan[] | undefined {
  const later = (route.transit?.steps ?? []).filter((step) => rideSections(step) !== null);
  if (later.length === 0) return route.stress_spans;
  const out: StressSpan[] = [];
  let at = 0;
  for (const spans of [route.stress_spans, ...later.map((step) => step.stress_spans)]) {
    if (!usableSpans(spans)) continue;
    for (const span of spans) out.push({ ...span, from_m: at + span.from_m, to_m: at + span.to_m });
    at += spans[spans.length - 1].to_m;
  }
  return out.length > 0 ? out : route.stress_spans;
}

/**
 * A ride step's traffic stress in words, as the route chart's summary says the route's
 * ("Traffic stress along it: 19% traffic-free path, 69% LTS 2, 12% LTS 3."), so a screen reader
 * hears every ride's stress the same way. `spans`: the route's own, for the route line's step.
 * Null where the step has none.
 */
export function stepStressSaid(step: Pick<TransitStep, "mode" | "route_line" | "coordinates" | "stress_spans">, routeSpans?: readonly StressSpan[]): string | null {
  if (drawOf(step) !== "ride") return null;
  const spans = step.route_line ? routeSpans : rideSections(step) ? step.stress_spans : null;
  if (!usableSpans(spans)) return null;
  const shares = stressShares(spans, 0);
  return shares ? t("Traffic stress along it: {shares}.", { shares }) : null;
}

/**
 * Whether the route's own line is the walk to the trip's first train or bus: one walk of several, so its length is not
 * the trip's, and it is drawn dotted as the others are. False on a walk the whole way.
 */
export function walkToTransit(route: Partial<Pick<RouteResponse, "transit">> | null | undefined): boolean {
  const steps = route?.transit?.steps ?? [];
  return steps.some((step) => step.route_line && drawOf(step) === "walk") && steps.some((step) => drawOf(step) === "transit");
}

/** The trip's lines beside the route's own; with `walk`, that line too, where it is the first walk (walkToTransit). */
export function transitFeatures(plan: TransitPlan | null, walk: LonLat[] | null = null): TransitFeatureCollection {
  const features: TransitFeatureCollection["features"] = walk ? [{ type: "Feature", properties: { draw: "walk" }, geometry: { type: "LineString", coordinates: walk } }] : [];
  for (const step of plan?.steps ?? []) {
    const draw = drawOf(step);
    // A ride routed with its stress is drawn in the route's own colours (`transitRideSections`).
    if (!draw || step.route_line || step.coordinates.length < 2 || rideSections(step)) continue;
    features.push({ type: "Feature", properties: { draw }, geometry: { type: "LineString", coordinates: step.coordinates } });
  }
  return { type: "FeatureCollection", features };
}

/** The map's attribution while a transit trip shows: the timetables it uses, from the plan's own credits. */
export function transitAttribution(plan: Pick<TransitPlan, "credits"> | null): string {
  return plan ? plan.credits.join("; ") : "";
}

export interface TransitMarker {
  lon: number;
  lat: number;
  /** On the marker: "Metro" or "Bus", in text, so colour is not the only cue. */
  badge: string;
  /** What a screen reader says: the marker's whole text equivalent. */
  label: string;
}

function middle(points: readonly LonLat[]): LonLat {
  return points[Math.floor((points.length - 1) / 2)];
}

/** One text marker on each transit step, at its middle stop: "Metro", "MARC", "Bus". */
export function transitMarkers(plan: TransitPlan | null): TransitMarker[] {
  const out: TransitMarker[] = [];
  for (const step of plan?.steps ?? []) {
    if (drawOf(step) !== "transit" || step.coordinates.length < 2) continue;
    // The middle stop where the step lists them (its line may be a track's many points), else the line's middle.
    const [lon, lat] = step.stops && step.stops.length >= 2 ? middle(step.stops.map((stop) => stop.point)) : middle(step.coordinates);
    const lines = step.lines.join(" or ");
    const bus = step.mode === "bus";
    const badge = bus ? t("Bus") : (step.system ?? t("Train"));
    const sameName = !bus && lines.toLowerCase() === badge.toLowerCase();
    const named = bus ? t("Bus {lines}", { lines }) : sameName ? badge : `${badge}, ${lines}`;
    out.push({ lon, lat, badge, label: step.to ? t("{named}, to {stop}", { named, stop: step.to }) : named });
  }
  return out;
}

type StepPlace = Pick<TransitStep, "mode" | "parks_bike">;

/** The mode a step is of: a way in or out is its train's, bus's or ferry's. */
function vehicleOf(steps: readonly StepPlace[], at: number): TransitStep["mode"] | undefined {
  const { mode } = steps[at];
  return mode === "enter" ? steps[at + 1]?.mode : mode === "exit" ? steps[at - 1]?.mode : mode;
}

/** Parking your own bike, as its row says it: at a station, the way in is in its time (core/transit.py `_parked`). */
export function parkWords(steps: readonly StepPlace[], at: number): string {
  const rides = vehicleOf(steps, at);
  return rides === "bus" || rides === "ferry" ? t("Park your bike") : t("Park your bike and go in");
}

/** A station's way in or out, as its row says it; a ferry's dock has none, only the time to get on or off. */
export function accessWords(steps: readonly TransitStep[], at: number): string {
  const step = steps[at];
  const enter = step.mode === "enter";
  if (step.parks_bike) return parkWords(steps, at);
  if (vehicleOf(steps, at) === "ferry") return enter ? t("Time to board") : t("Time to get off");
  if (byElevator(step)) return enter ? t("Into the station by elevator") : t("Out of the station by elevator");
  return enter ? t("Into the station") : t("Out of the station");
}

/** A step's icon in the list (lib/iconPaths.ts names); the time at a dock has its ferry's, parking your bike a rack. */
export function stepIcon(steps: readonly StepPlace[], at: number): "bike" | "bikeshare" | "walk" | "train" | "ferry" | "rack" | "routes" {
  const { mode, parks_bike } = steps[at];
  if (parks_bike) return "rack";
  const rides = vehicleOf(steps, at);
  if (rides === "ferry") return rides;
  switch (mode) {
    case "ride":
      return "bike";
    case "take":
    case "bikeshare":
      return "bikeshare";
    case "walk":
      return "walk";
    case "metro":
    case "rail":
    case "light-rail":
    case "subway":
    case "enter":
    case "exit":
      return "train";
    default:
      return "routes";
  }
}
