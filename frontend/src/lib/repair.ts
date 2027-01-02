/**
 * Bike repair stands and bike shops (v0.7.0, "Bike repair stands in Go"). The owner, 2026-10-14: "Another thing
 * that would be useful to have in GO is for bike repair stands ... They could probably get their own icon too";
 * "If you need some quick work done, have it show the nearest couple repair stands/bike shops"; "just the stands"
 * on the map.
 *
 * Both are in amenity-data/water-restrooms.json (scripts/build_water_restrooms.py: `rs` a public repair stand
 * with its kit, `bs` a bike shop), so the Repair chip works offline once the map has loaded the file. Go's
 * Repair chip (behind More) lists the nearest REPAIR_STANDS stands and REPAIR_SHOPS shops together, nearest
 * first, lettered as the other chips' lists (with a route shown, those with the least detour off it, least first:
 * the owner, 2026-10-18, "if on a route we'd want to sort by miles of detour too", "Same for the other detour
 * types"); a stand says what it has ("Pump and tools"), a shop its hours in words ("Open now · closes 6 PM",
 * lib/openingHours.ts). Stands are drawn on the map with the Water and restrooms layer (a
 * wrench); shops never are.
 *
 * Plain data in, plain data out, so node --test runs all of it.
 */
import { detourOf, projector, type RouteForDetour } from "./food.ts";
import { formatDistance, formatExtra, milesFigure } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { nearPath, signIcon, type Glyph, type Raster } from "./stationIcons.ts";
import { WATER_ICON_PADDING } from "./waterRestrooms.ts";
import { t, tEs } from "./i18n.ts";
import { hoursText, openAt } from "./openingHours.ts";
import { zoneAt } from "./zones.ts";

export interface RepairPlace {
  /** The OSM element, "n123" or "w456". */
  id: string;
  kind: "stand" | "shop";
  lon: number;
  lat: number;
  name?: string;
  /** A stand's kit: "p" pump, "t" tools, "c" chain tool. */
  kit?: string;
  fee?: "yes" | "no";
  hours?: string;
  website?: string;
}

const text = (value: unknown): string | undefined => (typeof value === "string" && value.trim() ? value.trim() : undefined);

/** The stands and shops in the water file; null if it is not the file's shape. Water and restrooms are skipped. */
export function parseRepair(value: unknown): RepairPlace[] | null {
  const body = value as { points?: unknown } | null;
  if (!body || !Array.isArray(body.points)) return null;
  const out: RepairPlace[] = [];
  for (const raw of body.points as Array<Record<string, unknown>>) {
    if (!raw || typeof raw.id !== "string") continue;
    const { x: lon, y: lat } = raw;
    if (typeof lon !== "number" || typeof lat !== "number" || !Number.isFinite(lon) || !Number.isFinite(lat)) continue;
    const stand = typeof raw.rs === "string";
    const shop = raw.bs === 1;
    if (!stand && !shop) continue;
    const place: RepairPlace = { id: raw.id, kind: stand ? "stand" : "shop", lon, lat };
    const name = text(raw.n);
    if (name) place.name = name;
    if (stand) place.kit = (raw.rs as string).replace(/[^ptc]/g, "");
    if (raw.fee === "yes" || raw.fee === "no") place.fee = raw.fee;
    const hours = text(raw.h);
    if (hours) place.hours = hours;
    const website = text(raw.web);
    if (website && /^https?:\/\//i.test(website)) place.website = website;
    out.push(place);
  }
  return out;
}

/** Fetch and parse the file; null if it cannot be had (an empty list is "none known yet"). */
export async function loadRepair(
  url: string,
  fetcher: (url: string) => Promise<{ ok: boolean; json(): Promise<unknown> }> = (u) => fetch(u),
): Promise<RepairPlace[] | null> {
  try {
    const response = await fetcher(url);
    if (!response.ok) return null;
    return parseRepair(await response.json());
  } catch {
    return null;
  }
}

// --- Opening hours -----------------------------------------------------------

/**
 * Whether OSM `opening_hours` says the place is open at `at`, on the region's clock: true, false, or null when the
 * hours use more than lib/openingHours.ts reads (months, sunrise, week numbers, comments), so nothing is claimed.
 */
export function openNow(hours: string, at: Date): boolean | null {
  return openAt(hours, at);
}

// --- Words -------------------------------------------------------------------

const KIT_WORDS: Record<string, string> = { p: tEs("pump"), t: tEs("tools"), c: tEs("chain tool") };

/** A stand's kit in words: "Pump and tools", "Pump, tools and chain tool"; "" when none is mapped. */
export function kitWords(kit: string | undefined): string {
  const parts = [...(kit ?? "")].map((k) => KIT_WORDS[k]).filter(Boolean);
  if (parts.length === 0) return "";
  const list = parts.length === 1 ? parts[0] : tEs("{list} and {last}", { list: parts.slice(0, -1).join(", "), last: parts[parts.length - 1] });
  return list.charAt(0).toUpperCase() + list.slice(1);
}

/** "Repair stand", "Repair stand, Union Station", "Bike shop, Spokes Etc". */
export function repairTitle(p: RepairPlace): string {
  const kind = p.kind === "stand" ? tEs("Repair stand") : tEs("Bike shop");
  return p.name ? `${kind}, ${p.name}` : kind;
}

/** A stand's kit and fee, or a shop's hours in words ("Open now · closes 6 PM.": lib/openingHours.ts). */
export function repairDetails(p: RepairPlace, at: Date): string[] {
  const out: string[] = [];
  if (p.kind === "stand") {
    const kit = kitWords(p.kit);
    out.push(kit ? `${kit}.` : tEs("Tools not listed."));
    if (p.fee === "no") out.push(tEs("Free."));
    if (p.fee === "yes") out.push(tEs("Fee to use."));
    return out;
  }
  if (!p.hours) return [tEs("Hours not listed.")];
  return [`${hoursText(p.hours, at, zoneAt([p.lon, p.lat]))}.`];
}

export const REPAIR_STANDS = 2;
export const REPAIR_SHOPS = 2;

export interface RepairNearby {
  place: RepairPlace;
  /** Straight line from where the search was from, metres. */
  metres: number;
  /** With a route: the estimated detour there and back (lib/food.ts), and where on the route to turn off. */
  detour?: { alongM: number; extraM: number };
}

/**
 * The nearest `stands` repair stands and `shops` bike shops to `from`, together, nearest first; with a route,
 * those with the least detour off it, least first (a tie, such as two on the route, nearest `from` first).
 */
export function nearestRepair(
  from: LonLat,
  places: readonly RepairPlace[],
  stands = REPAIR_STANDS,
  shops = REPAIR_SHOPS,
  route: RouteForDetour | null = null,
): RepairNearby[] {
  const project = route ? projector(route.line) : null;
  const order = (a: RepairNearby, b: RepairNearby) =>
    (a.detour && b.detour ? a.detour.extraM - b.detour.extraM : 0) || a.metres - b.metres || a.place.id.localeCompare(b.place.id);
  const ranked = places
    .map((place): RepairNearby => {
      const point: LonLat = [place.lon, place.lat];
      const item: RepairNearby = { place, metres: haversineM(from, point) };
      if (project && route) {
        const { offM, alongM } = project(point);
        item.detour = { alongM, extraM: detourOf(offM, route.speedMps).extraM };
      }
      return item;
    })
    .sort(order);
  const pick = (kind: RepairPlace["kind"], n: number) => ranked.filter((r) => r.place.kind === kind).slice(0, n);
  return [...pick("stand", stands), ...pick("shop", shops)].sort(order);
}

/** How far, short: "0.3 mi (0.5 km) away", or with a route "+0.4 mi (0.6 km) detour, turning off at …" or "on your route at …". */
export function repairHowFar(item: RepairNearby): string {
  const d = item.detour;
  if (!d) return tEs("{distance} away", { distance: formatDistance(item.metres) });
  if (d.extraM === 0 || milesFigure(d.extraM) === "0.0") return tEs("on your route at {distance}", { distance: formatDistance(d.alongM) });
  return tEs("{extra} detour, turning off at {distance}", { extra: formatExtra(d.extraM), distance: formatDistance(d.alongM) });
}

/** One line of the list: "Repair stand, Union Station: 0.3 mi (0.5 km) away. Pump and tools. Free." */
export function repairText(item: RepairNearby, at: Date): string {
  return [`${repairTitle(item.place)}: ${repairHowFar(item)}.`, ...repairDetails(item.place, at)].join(" ");
}

export const REPAIR_NONE = t("No repair stands or bike shops known yet: they arrive with the next map data update.");
export const REPAIR_UNAVAILABLE = t("Repair stands and bike shops are unavailable for now; try again shortly.");
export const REPAIR_NO_ORIGIN = t("Location unknown: press Locate, or move the map.");
export const REPAIR_NOTE = t("Estimates; check hours (OpenStreetMap).");

/** The status line once the list is in. */
export function repairFoundSaid(items: readonly RepairNearby[], fromHere: boolean): string {
  if (items.length === 0) return REPAIR_NONE;
  const place = repairTitle(items[0].place);
  if (items[0].detour) return tEs("Least detour off your route: {place}, {far}.", { place, far: repairHowFar(items[0]) });
  const said = { place, distance: formatDistance(items[0].metres) };
  return fromHere ? tEs("Nearest to you: {place}, {distance}.", said) : tEs("Nearest to the map's center: {place}, {distance}.", said);
}

// --- The map's icon (stands only) ---------------------------------------------

export const REPAIR_SOURCE_ID = "repair-stands";
export const REPAIR_LAYER = "repair-stands";
export const REPAIR_ICON_ID = "repair-stand";
export const REPAIR_COLOUR = "#334155";
export const REPAIR_ICON_PX = 18;

/** An open-ended wrench, corner to corner: `u` runs along it from the middle to the jaw at the top right, `v` across. */
const wrenchGlyph: Glyph = (x, y) => {
  const u = (x - y) / Math.SQRT2;
  const v = (x + y - 1) / Math.SQRT2;
  return (Math.hypot(u - 0.2, v) <= 0.205 && !(u > 0.18 && Math.abs(v) <= 0.075)) || nearPath(u, v, 0.16, [-0.33, 0], [0.08, 0]);
};

/** The stand's icon: a slate rounded square with a white edge and a white wrench. */
export const repairIcon = (pixelRatio = 2, cssSize = REPAIR_ICON_PX): Raster => signIcon(wrenchGlyph, REPAIR_COLOUR, pixelRatio, cssSize, 1.5);

export function repairGeoJson(places: readonly RepairPlace[]): object {
  return {
    type: "FeatureCollection",
    features: places
      .filter((p) => p.kind === "stand")
      .map((p) => ({ type: "Feature", properties: { id: p.id }, geometry: { type: "Point", coordinates: [p.lon, p.lat] } })),
  };
}

/** The stands' layer, from the water layer's zoom in. */
export function repairLayer(minzoom: number): Record<string, unknown> {
  return {
    id: REPAIR_LAYER,
    type: "symbol",
    source: REPAIR_SOURCE_ID,
    minzoom,
    layout: {
      "icon-image": REPAIR_ICON_ID,
      "icon-size": ["interpolate", ["linear"], ["zoom"], minzoom, 0.7, 15, 1, 18, 1.2],
      // Thinned where crowded, as the water layer is (waterRestrooms.ts WATER_ICON_PADDING).
      "icon-allow-overlap": false,
      "icon-padding": WATER_ICON_PADDING,
      "icon-ignore-placement": false,
    },
  };
}
