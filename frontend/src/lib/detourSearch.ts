/**
 * A ride's Detour menu (Ride mode and Roam): what a rider can detour to mid-ride. Stephen, 2026-10-24: "Detours should
 * include food too and anything that a user would search for", then "repair stands too". Before, Ride mode's Detour
 * offered water and restrooms (the owner, 2026-10-10) and Roam's water, restrooms and food.
 *
 * Five buttons, each the three nearest by bike from the rider: Water, Restroom, Food (Find food's places,
 * lib/food.ts), Repair (repair stands and bike shops, lib/repair.ts) and Campsite (lib/campsites.ts; the owner,
 * 2026-12-23: "I would ride on the C&O and camp when I feel tired", "Campsites should be it's own button"). Under them one search box takes anything
 * else: a cuisine or a food place's name ("pizza", "coffee"), which matches Find food's places as Find food does, and
 * any name or address, which goes to the place search (GET /api/geocode, as Where to? asks; "grocery" and "bike shop"
 * there find the nearest such shops, core/geocode.py TAG_SEARCHES). A word for one of the five ("water",
 * "bathroom", "pump") is that button. Both kinds of match are measured by bike together (POST /api/nearest) and the
 * three nearest offered, so a rider choosing a lunch stop sees the nearest by riding, not by name.
 *
 * Privacy (the owner, 2026-10-22: nothing kept on the server): the rider's point goes in the riding-distance
 * request, as it always has for water; the place search gets it rounded to about half a mile (geocode.ts
 * BIAS_ROUNDING_DEG), as Where to?'s does.
 *
 * Plain data in, plain data out, so node --test runs all of it; the menus are RideMode.tsx and RoamMode.tsx.
 */
import { foodTerms, matchesFood, normaliseQuery, type FoodPlace } from "./food.ts";
import { ASK_TIME_LIMIT_MS, withTimeLimit } from "./api.ts";
import { BIAS_ROUNDING_DEG, MIN_QUERY_CHARS, normalQuery, placeType, type GeoResult, type Place } from "./geocode.ts";
import { haversineM, insideCoverage, type LonLat } from "./geo.ts";
import { CAMPSITES_UNAVAILABLE } from "./campsitesPref.ts";
import { LOCATION_OUTSIDE } from "./geolocation.ts";
import {
  NEAREST_CANDIDATES,
  NEAREST_SHOWN,
  findingSaid,
  nearbyShort,
  rankNearest,
  rideLocate,
  searchNearest,
  type Nearby,
  type NearestPlace,
  type NearestResult,
} from "./nearest.ts";
import { letterPlaces, placeLetter, type LetteredPlace } from "./letteredPlaces.ts";
import { repairDetails, repairTitle, type RepairPlace } from "./repair.ts";
import { foodNearestPlaces } from "./roam.ts";
import type { WaterPoint } from "./waterRestrooms.ts";
import { t } from "./i18n.ts";

/** What a detour finds: one of the menu's five buttons. */
export type DetourKind = "water" | "restroom" | "food" | "repair" | "camp";

/** The menu's buttons, in order, with their icons (lib/iconPaths.ts). */
export const DETOUR_CHOICES: ReadonlyArray<{ kind: DetourKind; label: string; icon: "water" | "wc" | "food" | "wrench" | "tent" }> = [
  { kind: "water", label: t("Water"), icon: "water" },
  { kind: "restroom", label: t("Restroom"), icon: "wc" },
  // "Eat", as the map's chips say it (P12).
  { kind: "food", label: t("Eat"), icon: "food" },
  { kind: "repair", label: t("Repair"), icon: "wrench" },
  { kind: "camp", label: t("Campsite"), icon: "tent" },
];

/** The Detour button's summary (rideStops.detourButtonName lower-cases it). */
export const DETOUR_SUMMARY = t("Water, restroom, food, repair, campsite or search");
/** The search box's label and its example words. */
export const DETOUR_SEARCH_LABEL = t("Search");
export const DETOUR_SEARCH_HINT = t("Coffee, grocery, address");
export const DETOUR_SEARCH_BUTTON = t("Find");

/** What a found list is headed: "Nearest places to eat", "Nearest matches for “pizza”". */
export function detourHeading(kind: DetourKind | "search", query = ""): string {
  if (kind === "water") return t("Nearest water");
  if (kind === "restroom") return t("Nearest restrooms");
  if (kind === "food") return t("Nearest places to eat");
  if (kind === "repair") return t("Nearest repair stands and bike shops");
  if (kind === "camp") return t("Nearest campsites");
  return t("Nearest matches for “{query}”", { query: normalQuery(query) });
}

/**
 * Words that ask for one of the buttons: typed in the box, they are that search (a "restroom" sent to the
 * place search would find places named Restroom, not the nearest one). Lower case, as normaliseQuery leaves them.
 */
const KIND_WORDS: Readonly<Record<string, DetourKind>> = {
  water: "water",
  "drinking water": "water",
  "water fountain": "water",
  "drinking fountain": "water",
  fountain: "water",
  "bottle filler": "water",
  "bottle refill": "water",
  refill: "water",
  restroom: "restroom",
  restrooms: "restroom",
  "rest room": "restroom",
  bathroom: "restroom",
  bathrooms: "restroom",
  toilet: "restroom",
  toilets: "restroom",
  wc: "restroom",
  loo: "restroom",
  "porta potty": "restroom",
  "porta-potty": "restroom",
  repair: "repair",
  "repair stand": "repair",
  "repair stands": "repair",
  "fix it stand": "repair",
  "fix-it stand": "repair",
  "bike repair": "repair",
  "bicycle repair": "repair",
  pump: "repair",
  "air pump": "repair",
  "bike pump": "repair",
  tools: "repair",
};

/** The whole of a search for a campsite, "near me" or "nearest" with it or not: never a name ("Camp Springs", "Camping World"). */
const CAMP_WORDS =
  /^((the )?(nearest|closest) )?(camp(ing|sites?|grounds?| sites?| grounds?)?|tents?|hiker[- ]biker( camp ?(sites?|grounds?))?)( near ?(me|by))?$/;

/** Find food's words for every place that mean more than food in a general search box: those go to the place search. */
const NOT_ONLY_FOOD = new Set(["all", "any", "anything", "everything"]);

/** The kind a typed word stands for, food's general words included ("lunch" is Food); null for anything else. */
export function kindForQuery(query: string): DetourKind | null {
  const q = normaliseQuery(query);
  if (!q) return null;
  if (KIND_WORDS[q]) return KIND_WORDS[q];
  if (CAMP_WORDS.test(q)) return "camp";
  return foodTerms(q).all && !NOT_ONLY_FOOD.has(q) ? "food" : null;
}

/** The repair stands and bike shops as places to ride to, each with its kit or its hours now. */
export function repairNearestPlaces(places: readonly RepairPlace[], at: Date): NearestPlace[] {
  return places.map((p) => ({
    id: p.id,
    // A stop on the way, as water is (nearest.ts stopsOnTheWay); the kind is only a label.
    kind: "water" as const,
    point: [p.lon, p.lat] as LonLat,
    title: repairTitle(p),
    ...(p.name ? { name: p.name } : {}),
    details: repairDetails(p, at),
  }));
}

/** The place search's answers inside the map's area as places to ride to: named, with their type ("Shop."). */
export function searchedPlaces(found: readonly Place[]): NearestPlace[] {
  return found
    .filter((p) => insideCoverage([p.lon, p.lat]))
    .map((p) => {
      const type = placeType(p);
      const where = p.label && p.label !== p.name ? p.label.replace(new RegExp(`^${escapeRegExp(p.name)},\\s*`), "") : "";
      return {
        id: p.osm_type && p.osm_id ? `geo-${p.osm_type}${p.osm_id}` : `geo-${p.lon.toFixed(5)},${p.lat.toFixed(5)}`,
        kind: "water" as const,
        point: [p.lon, p.lat] as LonLat,
        title: p.name,
        name: p.name,
        details: [`${type}.`, ...(where ? [`${where}.`] : [])],
      };
    });
}

const escapeRegExp = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Food matches and searched places together, one of each place: a searched place within 50 m (165 ft) of a food
 * place of the same name is that place, and Find food's own (with its cuisine and hours) is kept.
 */
export function mergeCandidates(food: readonly NearestPlace[], searched: readonly NearestPlace[]): NearestPlace[] {
  const same = (a: NearestPlace, b: NearestPlace) =>
    normaliseQuery(a.title) === normaliseQuery(b.title) && haversineM(a.point, b.point) < 50;
  return [...food, ...searched.filter((s) => !food.some((f) => same(f, s)))];
}

/** The place search's point for a ride: the rider's, rounded as Where to?'s bias is (geocode.ts searchBiasPoint). */
export function roundedBias([lon, lat]: LonLat): LonLat | undefined {
  const round = (v: number) => Number((Math.round(v / BIAS_ROUNDING_DEG) * BIAS_ROUNDING_DEG).toFixed(2));
  const near: LonLat = [round(lon), round(lat)];
  // At the area's edge the rounded point can fall just outside it, where the API refuses a bias: then none, as Where to?.
  return insideCoverage(near) ? near : undefined;
}

/** What a detour search needs from the page; each is a function so a test runs it with stand-ins. */
export interface DetourDeps {
  /** Where the rider is (the ride's own fix). */
  here: LonLat;
  water: () => Promise<WaterPoint[] | null>;
  /** Find food's places nearest `from` that match the words (every place for ""), enough to rank. */
  food: (from: LonLat, query: string) => Promise<FoodPlace[] | null>;
  repair: () => Promise<RepairPlace[] | null>;
  /** The campsites as places (campsites.ts loadCampsitePlaces), fetched as the ride starts: that file is not in the first load. */
  campsites: () => Promise<NearestPlace[] | null>;
  /** The place search (through the page's one geocoding gate), near the rounded point given. */
  geocode: (query: string, near: LonLat | undefined) => Promise<GeoResult>;
  /** How far each place is to ride (requestNearest, on the ride's own settings). */
  request: (from: LonLat, places: readonly NearestPlace[]) => Promise<NearestResult>;
  now?: () => Date;
}

/** What a detour search asks for: a button's kind, or the box's words. */
export type DetourAsk = { kind: DetourKind } | { query: string };

export interface DetourFound {
  kind: DetourKind | "search";
  heading: string;
  items: Nearby[];
}

export interface DetourOutcome {
  said: string;
  /** The status line on screen where it is not `said`: a campsite list's leaves out what its rows say, so on a small phone they are not pushed out of sight. */
  shown?: string;
  found?: DetourFound;
}

export const FOOD_NOT_READY = t("The places to eat are unavailable for now; try again shortly.");
export const REPAIR_NOT_READY = t("Repair stands and bike shops are unavailable for now; try again shortly.");
const STRAIGHT_LINE_SHORT = t("Straight-line distances.");
export const SEARCH_TOO_SHORT = t("Type at least {count} letters to search.", { count: MIN_QUERY_CHARS });

/** Said as a search starts. */
export function detourFindingSaid(ask: DetourAsk): string {
  const kind = "kind" in ask ? ask.kind : kindForQuery(ask.query);
  if (kind === "water" || kind === "restroom") return findingSaid(kind);
  if (kind === "food") return t("Finding the nearest places to eat.");
  if (kind === "repair") return t("Finding the nearest repair stands and bike shops.");
  if (kind === "camp") return t("Finding campsites.");
  return t("Searching for “{query}”.", { query: normalQuery("query" in ask ? ask.query : "") });
}

type RankedKind = "food" | "repair" | "camp" | "search";

/** The status line once a list is in: how many, of what, and the list's rows, so a voice says them all. */
export function detourFoundSaid(kind: RankedKind, items: readonly Nearby[], query = ""): string {
  const q = { query: normalQuery(query), count: items.length };
  if (kind === "camp") {
    const said = items.map((i) => [nearbyShort(i), i.place.notTonight ?? ""].filter(Boolean).join(" "));
    // By straight line the hiker-biker ones come first, not the nearest.
    return (items[0]?.byBike ? [t("Campsites, nearest first."), ...said] : [`${t("Nearest campsites")}.`, ...said, STRAIGHT_LINE_SHORT]).join(" ");
  }
  const rows = items.map(nearbyShort).join(" ");
  const lead =
    kind === "food"
      ? items.length === 1
        ? t("The nearest place to eat by bike.")
        : t("The {count} nearest places to eat by bike, nearest first.", q)
      : kind === "repair"
        ? items.length === 1
          ? t("The nearest repair stand or bike shop by bike.")
          : t("The {count} nearest repair stands and bike shops by bike, nearest first.", q)
        : items.length === 1
          ? t("The nearest match for “{query}” by bike.", q)
          : t("The {count} nearest matches for “{query}” by bike, nearest first.", q);
  return `${lead} ${rows}`;
}

/** Nothing found for a kind, or the box's words. */
export function detourNoneSaid(kind: DetourKind | "search", query = ""): string {
  if (kind === "food") return t("No places to eat found nearby.");
  if (kind === "repair") return t("No repair stands or bike shops found nearby.");
  if (kind === "camp") return t("No campsites found nearby.");
  return t("Nothing near you matches “{query}”.", { query: normalQuery(query) });
}

/**
 * How much farther a campsite a rider cannot simply stop at tonight (a reservation or permit needed, or closed for the
 * season) counts as being: 10 mi (16 km), about an hour's ride. So one is offered only where fewer than three others are
 * within that much of it. Our default, unmeasured.
 */
export const NOT_TONIGHT_M = 16_000;

/** The `n` least by `metres`, a place not for tonight counted as NOT_TONIGHT_M farther. */
function tonightFirst<T>(items: readonly T[], n: number, place: (item: T) => NearestPlace, metres: (item: T) => number): T[] {
  return items
    .map((item) => ({ item, counted: metres(item) + (place(item).notTonight ? NOT_TONIGHT_M : 0) }))
    .sort((a, b) => a.counted - b.counted)
    .slice(0, n)
    .map(({ item }) => item);
}

/**
 * The campsites with no riding distances to go by. A straight line crosses the Potomac where no bridge does (by the C&O
 * near mile 60, Harpers Ferry Campground is 1.8 mi [2.9 km] off and 24.6 mi [39.6 km] to ride), and the hiker-biker ones
 * are on the trails themselves: any other counts as NOT_TONIGHT_M farther, both to be chosen and in the list, so none far
 * off is put before a campground close by.
 */
function campsitesByStraightLine(here: LonLat, places: readonly NearestPlace[]): Nearby[] {
  const items = places.map((place) => ({ place, distanceM: haversineM(here, place.point), timeS: null, byBike: false }));
  const counted = (i: Nearby) => i.distanceM + (i.place.hikerBiker ? 0 : NOT_TONIGHT_M);
  return tonightFirst(items, NEAREST_SHOWN, (i) => i.place, counted).sort((a, b) => counted(a) - counted(b));
}

/** Measured by bike and ranked: the three nearest, or what went wrong. */
async function rank(deps: DetourDeps, kind: RankedKind, places: readonly NearestPlace[], query = ""): Promise<DetourOutcome> {
  if (places.length === 0) return { said: detourNoneSaid(kind, query) };
  const candidates = tonightFirst(places, NEAREST_CANDIDATES, (p) => p, (p) => haversineM(deps.here, p.point));
  const result = await deps.request(deps.here, candidates);
  // With no signal (much of the C&O) a tired rider still gets the campsites, by straight line, and is told so.
  const straight = kind === "camp" && (!result.ok || result.answer.by !== "riding");
  if (!result.ok && !straight) return { said: t("The search failed. {message}", { message: result.message }) };
  // Chosen with tonight's first, then listed nearest first.
  const items =
    straight || !result.ok
      ? campsitesByStraightLine(deps.here, places)
      : tonightFirst(rankNearest(candidates, result.answer, candidates.length), NEAREST_SHOWN, (i) => i.place, (i) => i.distanceM).sort((a, b) => a.distanceM - b.distanceM);
  if (items.length === 0) return { said: detourNoneSaid(kind, query) };
  const shown = kind === "camp" ? { shown: items[0].byBike ? "" : STRAIGHT_LINE_SHORT } : {};
  return { said: detourFoundSaid(kind, items, query), ...shown, found: { kind, heading: detourHeading(kind, query), items } };
}

/** Why the place search gave nothing to use. */
function geocodeFailed(result: GeoResult): string {
  if (result.ok) return "";
  if (result.status === 429) return t("The place search is busy; try again in a moment.");
  if (result.status === 0) return t("The search did not get through. Check your connection and try again.");
  return t("The place search is unavailable for now; try again shortly.");
}

/** A list of places, null where it stalls: a time limit, as every request a rider waits on has, or a load that never
 * ends would leave every later search waiting. */
function inTime<T>(load: () => Promise<T | null>): Promise<T | null> {
  return withTimeLimit(ASK_TIME_LIMIT_MS, load, () => null);
}

/** One detour search, start to end. */
export async function findDetour(deps: DetourDeps, ask: DetourAsk): Promise<DetourOutcome> {
  const query = "query" in ask ? normalQuery(ask.query) : "";
  const kind: DetourKind | null = "kind" in ask ? ask.kind : kindForQuery(query);
  if (kind === null && query.length < MIN_QUERY_CHARS) return { said: SEARCH_TOO_SHORT };
  if (!insideCoverage(deps.here)) return { said: LOCATION_OUTSIDE };
  if (kind === "water" || kind === "restroom") {
    const outcome = await searchNearest({
      kind,
      from: "location",
      locate: async () => rideLocate({ point: deps.here, accuracyM: 0 }),
      start: () => null,
      centre: () => null,
      inside: insideCoverage,
      water: () => inTime(deps.water),
      stations: [],
      request: deps.request,
    });
    return outcome.found
      ? { said: outcome.said, found: { kind, heading: detourHeading(kind), items: outcome.found.items } }
      : { said: outcome.said };
  }
  if (kind === "food") {
    const data = await inTime(() => deps.food(deps.here, ""));
    if (!data) return { said: FOOD_NOT_READY };
    return rank(deps, "food", foodNearestPlaces(data));
  }
  if (kind === "repair") {
    const data = await inTime(deps.repair);
    if (!data) return { said: REPAIR_NOT_READY };
    return rank(deps, "repair", repairNearestPlaces(data, deps.now?.() ?? new Date()));
  }
  if (kind === "camp") {
    const places = await inTime(deps.campsites);
    if (!places) return { said: CAMPSITES_UNAVAILABLE };
    return rank(deps, "camp", places);
  }
  // The box's own words: Find food's matches and the place search's answers, measured together.
  const terms = foodTerms(query);
  const [food, searched] = await Promise.all([
    // A word that means every place ("anything") is not a food search here: only the place search answers it.
    terms.all ? null : inTime(() => deps.food(deps.here, query)).catch(() => null),
    deps.geocode(query, roundedBias(deps.here)).catch((): GeoResult => ({ ok: false, status: 0 })),
  ]);
  const foodMatches = food ? foodNearestPlaces(food.filter((p) => matchesFood(p, terms))) : [];
  const found = searched.ok ? searchedPlaces(searched.places) : [];
  const places = mergeCandidates(foodMatches, found);
  // Neither answered: say why the place search did not, rather than that nothing matches.
  if (places.length === 0 && !searched.ok) return { said: geocodeFailed(searched) };
  // The place search's credit is in the map's Help, not under the list (the owner, 2026-11-12: "move credits to help").
  return rank(deps, "search", places, query);
}

/**
 * The places found, on the ride's map (the owner, 2026-10-28, of Food's lettered pins and its Show on map: "make sure
 * that happens in a ride too"): lettered A, B, C as their rows, each pin named as the planner's are
 * (lib/letteredPlaces.ts). Null with nothing found, so no pins.
 */
export function detourLettered(found: DetourFound | null): LetteredPlace[] | null {
  if (!found || found.items.length === 0) return null;
  return letterPlaces(found.items, (item) => ({ point: item.place.point, title: item.place.title, metres: item.distanceM }));
}

/** A row's Show on map, named as Find food's is: "Show on map: Drinking water, marker B". */
export function detourShowName(item: Nearby, index: number): string {
  return t("Show on map: {place}, marker {letter}", { place: item.place.title, letter: placeLetter(index) });
}

/** Said as Show on map frames the place. */
export function detourShownSaid(item: Nearby, index: number): string {
  return t("Showing {place} on the map, marker {letter}.", { place: item.place.title, letter: placeLetter(index) });
}

/** A box on the screen, in CSS pixels (a getBoundingClientRect). */
export interface ScreenBox {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

/**
 * Show on map's padding in a ride: the map between the ride's card and its bottom panel (`middle`) and left of its
 * side buttons (`rail`), with room above the place for its pin, which stands 40 px over its point. Where the screen is
 * short (Large text's card), the paddings shrink together so at least 120 px of map stays each way.
 */
export function rideOpenPadding(map: ScreenBox, middle: ScreenBox | null, rail: ScreenBox | null): ScreenBox {
  const top = Math.max(0, (middle?.top ?? map.top) - map.top) + 60;
  const bottom = Math.max(0, map.bottom - (middle?.bottom ?? map.bottom)) + 30;
  const right = Math.max(0, map.right - (rail?.left ?? map.right)) + 30;
  const left = 40;
  const fit = (a: number, b: number, size: number): [number, number] => {
    const room = Math.max(0, size - 120);
    if (a + b <= room) return [a, b];
    const k = room / (a + b);
    return [Math.floor(a * k), Math.floor(b * k)];
  };
  const [t1, b1] = fit(top, bottom, map.bottom - map.top);
  const [l1, r1] = fit(left, right, map.right - map.left);
  return { top: t1, bottom: b1, left: l1, right: r1 };
}

/** The box that frames the place and the rider together, [west, south] and [east, north]: Show on map's view. */
export function frameAround(points: readonly LonLat[]): [LonLat, LonLat] {
  const lons = points.map((p) => p[0]);
  const lats = points.map((p) => p[1]);
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
}
