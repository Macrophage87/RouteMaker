/**
 * The Campsites layer (the owner, 2026-12-23: "they tend to be more spur of a moment for instance I would ride on the
 * C&O and camp when I feel tired. Maybe have campsites as a layer in our maps, typically off by default. Summarize them
 * as either hiker-biker, paid, requires reservation, amentities, etc."): one switch in Layers (lib/campsitesPref.ts),
 * drawn in Go, Plan, Ride and Roam alike.
 *
 * The data is amenity-data/campsites.json, built by scripts/build_campsites.py from OpenStreetMap, Recreation.gov and
 * the C&O Canal's and the Great Allegheny Passage's own pages. It is fetched when the layer is on, and when a ride or
 * Roam starts, and kept by the service worker from then (sw/swCore.mjs LAZY_ASSET), so a ride that started with a signal
 * has it when the signal is gone.
 *
 * A fact no source states is said to be unknown, never guessed: a rider who counts on it is out there at dusk.
 */
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { hexToRgb, inPolygon, nearPath, rasterise, type Pt, type Raster, type Rgb } from "./stationIcons.ts";
import type { NearestPlace } from "./nearest.ts";
import { openNowText, type StopCardWords } from "./stopCard.ts";
import { zoneAt } from "./zones.ts";
import { APPROXIMATE_SHORT } from "./waterRestrooms.ts";

/** The file's kinds: hiker-biker, free, paid and first come, reservation required, details unknown. */
export type CampsiteKind = "h" | "f" | "p" | "r" | "u";

/** One campsite, with the file's own short keys (scripts/build_campsites.py `document`); a missing one is not stated. */
export interface Campsite {
  id: string;
  /** Longitude and latitude. */
  x: number;
  y: number;
  k: CampsiteKind;
  /** The name. */
  n?: string;
  /** Hiker-biker. */
  hb?: 1;
  fee?: "y" | "n";
  /** Reservations: "y" required, "a" taken, "n" none (first come, first served). */
  r?: "y" | "a" | "n";
  /** Water: "p" drinking water, "t" treat it first, "n" none. */
  w?: "p" | "t" | "n";
  /** The water's season: "c" off mid-November to mid-April (the C&O Canal's), "s" in season only. */
  ws?: "c" | "s";
  /** Toilets, showers. */
  t?: "y" | "n";
  s?: "y" | "n";
  /** Groups only; a permit needed. */
  g?: 1;
  pm?: 1;
  /** The most nights a stay (one or two). */
  nt?: number;
  /** The trail's mile. */
  mi?: number;
  /** The months it is open, "Apr-Oct", from OpenStreetMap; never clock hours. */
  h?: string;
  web?: string;
  /** The point is a rounded one. */
  ap?: 1;
}

const KINDS = new Set<unknown>(["h", "f", "p", "r", "u"]);

/** The campsites in the file; null if it is not the file's shape. */
export function parseCampsites(value: unknown): Campsite[] | null {
  const points = (value as { points?: unknown } | null)?.points;
  if (!Array.isArray(points)) return null;
  return points.filter((p): p is Campsite => typeof p?.id === "string" && Number.isFinite(p.x) && Number.isFinite(p.y) && KINDS.has(p.k));
}

export async function loadCampsites(url: string, fetcher: (url: string) => Promise<Pick<Response, "ok" | "json">> = (u) => fetch(u)): Promise<Campsite[] | null> {
  try {
    const response = await fetcher(url);
    return response.ok ? parseCampsites(await response.json()) : null;
  } catch {
    return null;
  }
}

/** The first line: hiker-biker, the fee and reservations, what is not known said last. */
export function campsiteKindText(c: Campsite): string {
  const words = c.hb ? [t("Hiker-biker.")] : [];
  if (!c.fee && !c.r) return [...words, t("Details unknown.")].join(" ");
  if (c.fee) words.push(c.fee === "y" ? t("Paid.") : t("Free."));
  if (c.r) words.push(c.r === "y" ? t("Reservation required.") : c.r === "a" ? t("Takes reservations.") : t("First come."));
  if (!c.fee) words.push(t("Fee unknown."));
  // Of a free site it is not asked: there is nothing to book.
  if (!c.r && c.fee !== "n") words.push(t("Reservations unknown."));
  return words.join(" ");
}

/** The day at `at` on the canal's calendar (all Eastern), as month and day: 1115 is November 15. */
function monthDay(at: Date): number {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", month: "numeric", day: "numeric" }).formatToParts(at);
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  return get("month") * 100 + get("day");
}

/** Whether the C&O Canal's pumps are off at `at`: mid-November to mid-April. */
export function canalWaterOff(at: Date): boolean {
  const day = monthDay(at);
  return day >= 1115 || day < 415;
}

/** Water, known or not. */
function campsiteWater(c: Campsite, at: Date): string {
  if (c.ws === "c" && canalWaterOff(at)) return t("Water off until mid-April.");
  return c.w === "p" ? t("Drinking water.") : c.w === "t" ? t("Treat the water.") : c.w === "n" ? t("No water.") : t("Water unknown.");
}

/** Water, then the toilets and showers that are known. */
export function campsiteAmenities(c: Campsite, at: Date): string {
  const words = [campsiteWater(c, at)];
  if (c.t) words.push(c.t === "y" ? t("Toilets.") : t("No toilets."));
  if (c.s) words.push(c.s === "y" ? t("Showers.") : t("No showers."));
  return words.join(" ");
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Whether the months it is open ("Apr-Oct", "Mar 30-Nov 30") leave `at` out; false when they cannot be read. */
function outOfSeason(hours: string | undefined, at: Date): boolean {
  const [, m1, d1 = "1", m2, d2 = "31"] = /^([A-Z][a-z]{2})(?: (\d+))?-([A-Z][a-z]{2})(?: (\d+))?$/.exec(hours ?? "") ?? [];
  const from = (MONTHS.indexOf(m1) + 1) * 100 + Number(d1);
  const to = (MONTHS.indexOf(m2) + 1) * 100 + Number(d2);
  if (from < 100 || to < from) return false;
  const day = monthDay(at);
  return day < from || day > to;
}

const closedNow = () => `${t("Closed now")}.`;

/** The months it is open, "Closed now." first when today is not in them. */
function campsiteSeason(c: Campsite, at: Date): string {
  const months = openNowText(c.h, at, zoneAt([c.x, c.y])) ?? "";
  return outOfSeason(c.h, at) ? `${closedNow()} ${months}` : months;
}

/** The card: what kind, what is there, when, and its limits, a short line each. */
export function campsiteWords(c: Campsite, at: Date): StopCardWords {
  const limits = [
    c.mi === undefined ? "" : t("Mile {mile}.", { mile: c.mi }),
    c.g ? t("Groups only.") : "",
    c.pm ? t("Permit needed.") : "",
    c.nt === 1 ? t("One night.") : c.nt === 2 ? t("Two nights.") : "",
  ].filter(Boolean);
  const bare = !c.fee && !c.r && !c.w && !c.t && !c.s;
  const lines = [
    campsiteKindText(c),
    bare ? "" : campsiteAmenities(c, at),
    c.ws === "c" ? (canalWaterOff(at) ? "" : t("Water off mid-Nov to mid-April.")) : c.ws === "s" ? t("Water in season only.") : "",
    campsiteSeason(c, at),
    limits.join(" "),
    c.ap ? APPROXIMATE_SHORT : "",
  ];
  return { title: c.n ?? t("Campsite"), lines: lines.filter(Boolean), website: c.web };
}

export const campsitePoint = (c: Campsite): LonLat => [c.x, c.y];

// --- A ride's Detour (lib/detourSearch.ts) ------------------------------------

/**
 * The campsites as places to ride to, groups-only ones left out, each with what kind it is and its water. One a tired
 * rider cannot simply stop at tonight (a reservation or permit needed, or closed for the season) has the reason in
 * `notTonight`, so Detour offers it after the others near it and says why.
 */
export function campsiteNearestPlaces(campsites: readonly Campsite[], at: Date): NearestPlace[] {
  return campsites.filter((c) => !c.g).map((c) => {
    const why = [c.r === "y" ? t("Reservation required.") : "", c.pm ? t("Permit needed.") : "", outOfSeason(c.h, at) ? closedNow() : ""];
    const notTonight = why.filter(Boolean).join(" ");
    return {
      id: c.id,
      kind: "water" as const,
      point: campsitePoint(c),
      title: c.n ?? t("Campsite"),
      details: [
        campsiteKindText(c),
        c.pm ? t("Permit needed.") : "",
        // Nothing known at all is said once, by the kind.
        !c.fee && !c.r && !c.w ? "" : campsiteWater(c, at),
        c.ws === "s" ? t("Water in season only.") : "",
        campsiteSeason(c, at),
      ].filter(Boolean),
      ...(c.hb ? { hikerBiker: true as const } : {}),
      ...(notTonight ? { notTonight } : {}),
    };
  });
}

/** The file as those places, for a ride or Roam that asks for a campsite; null if it cannot be had. */
export async function loadCampsitePlaces(url: string): Promise<NearestPlace[] | null> {
  const campsites = await loadCampsites(url);
  return campsites && campsiteNearestPlaces(campsites, new Date());
}

// --- The map ----------------------------------------------------------------

export const CAMPSITES_SOURCE_ID = "campsites";
export const CAMPSITES_LAYER = "campsites";
export const CAMPSITE_ICON_ID = "campsite";
/** From a day's ride across (as Places to see, from wide): the nights are planned, or missed, from there. */
export const CAMPSITES_MIN_ZOOM = 7;
export const CAMPSITE_COLOUR = "#14532d";
export const CAMPSITE_ICON_PX = 26;

/** Where they crowd, the ones to count on when tired are kept: hiker-biker first, a needed reservation last. */
const CROWD_ORDER: Record<CampsiteKind, number> = { h: 0, f: 1, p: 2, u: 3, r: 4 };

const TENT: readonly Pt[] = [[0.5, 0.25], [0.12, 0.84], [0.88, 0.84]];
const TENT_DOOR: readonly Pt[] = [[0.5, 0.45], [0.35, 0.89], [0.65, 0.89]];

/** The icon: a dark green tent, its poles crossed at the top and its door open, a white edge round it, so it reads on the light and the dark map. */
export function campsiteIcon(pixelRatio = 2, cssSize = CAMPSITE_ICON_PX): Raster {
  const size = Math.round(cssSize * pixelRatio);
  const white = hexToRgb("#ffffff");
  const fill = hexToRgb(CAMPSITE_COLOUR);
  /** On the tent, its outline drawn with a pen `pen` wide. */
  const inTent = (x: number, y: number, pen: number) =>
    inPolygon(x, y, TENT) || nearPath(x, y, pen, ...TENT, TENT[0]) || nearPath(x, y, pen, [0.43, 0.15], [0.5, 0.25], [0.57, 0.15]);
  return rasterise(size, pixelRatio, (px, py): Rgb | null => {
    const x = px / size;
    const y = py / size;
    if (inTent(x, y, 0.08)) return inPolygon(x, y, TENT_DOOR) ? white : fill;
    return inTent(x, y, 0.195) ? white : null;
  });
}

export function campsitesGeoJson(campsites: readonly Campsite[]): object {
  return {
    type: "FeatureCollection",
    features: campsites.map((c) => ({ type: "Feature", properties: { id: c.id, order: CROWD_ORDER[c.k] }, geometry: { type: "Point", coordinates: campsitePoint(c) } })),
  };
}

export function campsitesLayer(): Record<string, unknown> {
  return {
    id: CAMPSITES_LAYER,
    type: "symbol",
    source: CAMPSITES_SOURCE_ID,
    minzoom: CAMPSITES_MIN_ZOOM,
    layout: {
      "icon-image": CAMPSITE_ICON_ID,
      "icon-size": ["interpolate", ["linear"], ["zoom"], CAMPSITES_MIN_ZOOM, 0.6, 12, 1],
      // Closer together than the water's: the canal's sites are about 5 mi (8 km) apart, and each counts from wide.
      "icon-padding": 2,
      // Close in, never left out for a name (a ride lifts the trail's own over everything: lib/rideLabelOrder.ts).
      "icon-allow-overlap": ["step", ["zoom"], false, 13, true],
      "symbol-sort-key": ["get", "order"],
    },
  };
}
