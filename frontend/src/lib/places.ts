/**
 * Places to see (v0.7.0, "Points of interest tab, and farm stands as food"). The owner, 2026-10-14: "Could a
 * points of interest tab be planned as well. Let's categorize by things like museums, lighthouses, gardens,
 * farmers markets, etc." Then 13:07 UTC: "Make sure that go stays clean, but they can find it there. Plan can
 * have more complexity."
 *
 * The places are amenity-data/places.json, built from the project's extract by scripts/build_places.py (what
 * counts, by category, is in its docstring). Plan's "Places to see" sheet filters by category and, along a
 * planned route, lists every place least detour first, each with its detour (the owner, 2026-10-18: "if on a
 * route we'd want to sort by miles of detour too", "Same for the other detour types"); with no route, nearest
 * the rider's location first, or the map's center without one ("The default for search should be the current
 * location"). Go's Sights (behind More) lists the first SIGHTS_SHOWN of the same order, no filters. The map layer is one switch in Layers, off by default.
 *
 * The detour is food's estimate (lib/food.ts: straight line off the route, there and back, times CIRCUITY).
 * Plain data in, plain data out, so node --test runs all of it.
 */
import { detourOf, projector, type RouteForDetour } from "./food.ts";
import { formatDistance, formatExtra, milesFigure } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t, tEs } from "./i18n.ts";
import { hoursText } from "./openingHours.ts";
import { zoneAt } from "./zones.ts";

export type PlaceCategory = "museum" | "historic" | "lighthouse" | "garden" | "viewpoint" | "market" | "zoo" | "nature" | "bridge" | "drink";

/**
 * The categories in the build's order: the filter's words, one place's words, and an emoji drawn beside the
 * words (decorative: hidden from screen readers, as the words say it).
 */
export const CATEGORIES: ReadonlyArray<{ id: PlaceCategory; label: string; one: string; emoji: string }> = [
  { id: "museum", label: tEs("Museums and galleries"), one: t("Museum"), emoji: "🖼️" },
  { id: "historic", label: tEs("Historic sites and monuments"), one: t("Historic site"), emoji: "🏛️" },
  { id: "lighthouse", label: tEs("Lighthouses"), one: t("Lighthouse"), emoji: "🗼" },
  { id: "garden", label: tEs("Gardens and arboretums"), one: t("Garden"), emoji: "🌷" },
  { id: "viewpoint", label: tEs("Viewpoints"), one: t("Viewpoint"), emoji: "🔭" },
  { id: "market", label: tEs("Farmers markets and farm stands"), one: t("Market"), emoji: "🍎" },
  { id: "zoo", label: tEs("Zoos, aquariums and nature centers"), one: t("Zoo or nature center"), emoji: "🦁" },
  { id: "nature", label: tEs("Waterfalls and peaks"), one: t("Waterfall"), emoji: "⛰️" },
  { id: "bridge", label: tEs("Covered and notable bridges"), one: t("Bridge"), emoji: "🌉" },
  { id: "drink", label: tEs("Breweries, wineries and cideries"), one: t("Brewery or winery"), emoji: "🍷" },
];
const BY_ID = new Map(CATEGORIES.map((c) => [c.id, c]));

/** What a place is, where that is not its category's `one` (the file's "t"; scripts/build_places.py KINDS). */
const KINDS: Readonly<Record<string, string>> = {
  gallery: t("Gallery"),
  farm: t("Farm stand"),
  peak: t("Peak"),
  memorial: t("Memorial"),
  war: t("War memorial"),
  statue: t("Statue"),
  monument: t("Monument"),
  ruins: t("Ruins"),
  battlefield: t("Battlefield"),
  fort: t("Fort"),
  botanical: t("Botanical garden"),
};

export interface SightPlace {
  /** The OSM element: "n123", "w456" or "r789". */
  id: string;
  lon: number;
  lat: number;
  category: PlaceCategory;
  name: string;
  hours?: string;
  website?: string;
  /** A covered bridge (bridge=covered, the file's "cv"): the Scenic layer draws it by name (lib/scenicLayer.ts). */
  covered?: true;
  /** How many Wikipedias and sister wikis cover it (the file's "s"): the map's best known first. */
  wikis?: number;
  /** Its English Wikipedia article's title (the file's "w"). */
  article?: string;
  /** Its town (the file's "c"), for the card's first line and a web search. */
  town?: string;
  /** What it is, where the category's word is not exact (KINDS; the file's "t"). */
  kind?: string;
  /** A brief description, in English (the file's "d"; scripts/place_descriptions.py). */
  about?: string;
}

const text = (value: unknown): string | undefined => (typeof value === "string" && value.trim() ? value.trim() : undefined);

/** The file's places; an empty list for a file with none yet; null if it is not the file's shape. */
export function parsePlaces(value: unknown): SightPlace[] | null {
  const body = value as { points?: unknown } | null;
  if (!body || !Array.isArray(body.points)) return null;
  const out: SightPlace[] = [];
  for (const raw of body.points as Array<Record<string, unknown>>) {
    if (!raw || typeof raw.id !== "string") continue;
    const { x: lon, y: lat } = raw;
    if (typeof lon !== "number" || typeof lat !== "number" || !Number.isFinite(lon) || !Number.isFinite(lat)) continue;
    const category = BY_ID.get(raw.k as PlaceCategory)?.id;
    const name = text(raw.n);
    if (!category || !name) continue;
    const place: SightPlace = { id: raw.id, lon, lat, category, name };
    const hours = text(raw.h);
    if (hours) place.hours = hours;
    const website = text(raw.web);
    if (website && /^https?:\/\//i.test(website)) place.website = website;
    if (raw.cv === 1 && category === "bridge") place.covered = true;
    if (Number(raw.s) > 0) place.wikis = Number(raw.s);
    place.article = text(raw.w);
    place.town = text(raw.c);
    place.kind = text(raw.t);
    place.about = text(raw.d);
    out.push(place);
  }
  return out;
}

/** Fetch and parse the file; null if it cannot be had (an empty list is "none yet", not a failure). */
export async function loadPlaces(
  url: string,
  fetcher: (url: string) => Promise<{ ok: boolean; json(): Promise<unknown> }> = (u) => fetch(u),
): Promise<SightPlace[] | null> {
  try {
    const response = await fetcher(url);
    if (!response.ok) return null;
    return parsePlaces(await response.json());
  } catch {
    return null;
  }
}

// --- Which and in what order -------------------------------------------------

/** Go's Sights: how many. */
export const SIGHTS_SHOWN = 5;
export const PLACES_PAGE = 10;

export interface SightResult {
  place: SightPlace;
  /** Straight line from where the list is from, metres (no route). */
  metres: number;
  /** With a route: where it turns off and the detour there and back. */
  detour?: { alongM: number; offM: number; extraM: number };
}

export type PlaceFilter = PlaceCategory | "all";

/**
 * Plan's list: along a route, every place least detour first (then in riding order); with none, every place
 * nearest `from` first. `filter` keeps one category.
 */
export function placesToSee(places: readonly SightPlace[], from: LonLat, route: RouteForDetour | null, filter: PlaceFilter = "all"): SightResult[] {
  const kept = filter === "all" ? places : places.filter((p) => p.category === filter);
  if (route) {
    const project = projector(route.line);
    const out: SightResult[] = [];
    for (const place of kept) {
      const point: LonLat = [place.lon, place.lat];
      const { offM, alongM } = project(point);
      out.push({ place, metres: haversineM(from, point), detour: { alongM, offM, extraM: detourOf(offM, route.speedMps).extraM } });
    }
    // A tie (several on the route) nearest `from` first.
    return out.sort((a, b) => a.detour!.extraM - b.detour!.extraM || a.metres - b.metres || a.place.id.localeCompare(b.place.id));
  }
  return kept
    .map((place) => ({ place, metres: haversineM(from, [place.lon, place.lat]) }))
    .sort((a, b) => a.metres - b.metres || a.place.id.localeCompare(b.place.id));
}

/** Go's Sights: the SIGHTS_SHOWN with the least detour off the route, least first; or the nearest to `from`. */
export function sightsForGo(places: readonly SightPlace[], from: LonLat, route: RouteForDetour | null, n = SIGHTS_SHOWN): SightResult[] {
  return placesToSee(places, from, route).slice(0, n);
}

// --- Words -------------------------------------------------------------------

export const categoryOf = (place: SightPlace) => BY_ID.get(place.category)!;

/** What a place is: "Waterfall". */
export const kindText = (place: SightPlace): string => KINDS[place.kind ?? ""] ?? categoryOf(place).one;

const ON_ROUTE = tEs("On your route");

/** How far, short, as Go shows it: "+0.4 mi (0.6 km)" off the route, "On your route", or "0.6 mi (1.0 km) away". */
export function sightHowFar(result: SightResult): string {
  const d = result.detour;
  if (!d) return tEs("{distance} away", { distance: formatDistance(result.metres) });
  if (d.extraM === 0 || milesFigure(d.extraM) === "0.0") return ON_ROUTE;
  return formatExtra(d.extraM);
}

/** One place in words: "Point Light. Lighthouse. +0.4 mi (0.6 km) there and back, at 3.1 mi (5.0 km) on your route. Open now · closes 5 PM." */
export function sightText(result: SightResult, at: Date = new Date()): string {
  const { place, detour } = result;
  const where = detour
    ? sightHowFar(result) === ON_ROUTE
      ? tEs("On your route at {distance}.", { distance: formatDistance(detour.alongM) })
      : tEs("{extra} there and back, turning off at {distance} on your route.", { extra: sightHowFar(result), distance: formatDistance(detour.alongM) })
    : `${sightHowFar(result)}.`;
  const parts = [`${place.name}. ${kindText(place)}.`, where];
  if (place.hours) parts.push(`${hoursText(place.hours, at, zoneAt([place.lon, place.lat]))}.`);
  return parts.join(" ");
}

export const PLACES_NONE = tEs("No places to see yet: they arrive with the next map data update.");
export const PLACES_UNAVAILABLE = tEs("Places to see are unavailable for now; try again shortly.");
export const PLACES_NOTE = tEs("Detours are estimates; check hours (OpenStreetMap).");

/** The status line for Plan's list. */
export function placesSaid(count: number, filter: PlaceFilter, alongRoute: boolean, fromRider = false): string {
  const what = filter === "all" ? tEs("places to see") : CATEGORIES.find((c) => c.id === filter)!.label.toLowerCase();
  if (count === 0) return tEs("No {what} found.", { what });
  const n = count.toLocaleString("en-US");
  if (alongRoute) return tEs("{n} {what}, least detour off your route first.", { n, what });
  return fromRider ? tEs("{n} {what}, nearest you first.", { n, what }) : tEs("{n} {what}, nearest the map's center first.", { n, what });
}

// --- The map's layer (one switch, off by default) -------------------------------------------

export const PLACES_SOURCE_ID = "places-to-see";
export const PLACES_LAYER = "places-to-see";
/**
 * The owner, 2026-10-17: "For places to see, have these shown at a fairly wide zoom, probably as wide as possible."
 * So from zoom 7, the map's widest until 2027-01-02, as signs that split as the map zooms in (lib/placeSigns.ts).
 */
export const PLACES_MIN_ZOOM = 7;
export const PLACES_PREF_KEY = "routemaker.placesLayer";

type Store = Pick<Storage, "getItem" | "setItem">;

function defaultStore(): Store | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** The layer's switch as kept on this device; off when nothing is kept or storage is blocked. */
export function readPlacesLayer(store: Store | null = defaultStore()): boolean {
  try {
    return store?.getItem(PLACES_PREF_KEY) === "on";
  } catch {
    return false;
  }
}

export function savePlacesLayer(on: boolean, store: Store | null = defaultStore()): void {
  try {
    store?.setItem(PLACES_PREF_KEY, on ? "on" : "off");
  } catch {
    // Not kept: the switch still works for this visit.
  }
}
