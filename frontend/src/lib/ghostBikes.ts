/**
 * Ghost bikes: white bikes where a cyclist was killed (the owner, 2026-12-26: "Don't drop the ghost bikes, but they
 * should be something other than siteseeing", then "Put the person's name if known. Many riders know the person"). A
 * small white bike on the map, the person's name beside it, in close only (GHOST_BIKES_MIN_ZOOM), in every mode, with no
 * switch, as the map's other signs of that kind. Never a place to see, in its lists or its counts.
 *
 * The file is amenity-data/ghost-bikes.json, from OpenStreetMap and our
 * hand list (amenity-data/README.md). Loaded with its first use (app/GhostBikesOverlay.ts).
 */
import { MTB_SIGN, ROAD_LABEL, accessibilityOn, darkMapOn } from "../stressStyle.js";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { MAP_LABEL_FONT } from "./mapGlyphs.ts";
import { hexToRgb, nearPath, rasterise, type Pt, type Raster } from "./stationIcons.ts";
import type { SpotRow } from "./spotNearby.ts";
import { aboutElement, safeWebsite, type StopCardWords } from "./stopCard.ts";

export interface GhostBike {
  id: string;
  /** Longitude and latitude. */
  x: number;
  y: number;
  /** The person's name, where known. */
  n?: string;
  /** Who the person was, in a sentence or two, from the articles below. */
  a?: string;
  /** News and memorial pages, at most three. */
  l?: GhostBikeLink[];
  /** Not standing: removed ("r"), or not confirmed to be there ("u"). Drawn as an outline. */
  g?: "r" | "u";
  /** The point is only near the spot: a corner or a block. */
  q?: 1;
}

export interface GhostBikeLink {
  u: string;
  /** Its title and publisher. */
  t: string;
  p: string;
  /** YYYY or YYYY-MM-DD. */
  d?: string;
}

export const GHOST_BIKE = t("Ghost bike memorial");
const GONE = { r: t("No longer here"), u: t("May no longer be here") };
const NEAR = t("Pin is approximate.");

/** The ghost bikes in the file; null if it is not the file's shape. */
export function parseGhostBikes(value: unknown): GhostBike[] | null {
  const points = (value as { points?: unknown } | null)?.points;
  if (!Array.isArray(points)) return null;
  return points.filter((p): p is GhostBike => typeof p?.id === "string" && Number.isFinite(p.x) && Number.isFinite(p.y));
}

/**
 * The card: the person's name, then what it is, then the summary and the links ("news articles, etc, maybe a short
 * summary", the owner, 2026-12-26). `riding`: the name and what it is only, nothing to read on the move.
 */
export function ghostBikeWords(g: GhostBike, riding = false): StopCardWords {
  const more = riding ? undefined : aboutAndLinks(g);
  const gone = g.g && GONE[g.g];
  const lines = [...(g.n ? [GHOST_BIKE] : []), ...(gone ? [gone] : []), ...(g.q ? [NEAR] : [])];
  return { title: g.n ?? GHOST_BIKE, lines, ...(more && { more }) };
}

/** The summary and links. The summary and a publisher's name are English, whatever the app's language. */
function aboutAndLinks(g: GhostBike): HTMLElement | undefined {
  const links = (Array.isArray(g.l) ? g.l : []).flatMap((link) => {
    const href = safeWebsite(link.u);
    return href && link.t && link.p ? [{ ...link, href }] : [];
  });
  if (!g.a && links.length === 0) return undefined;
  const more = document.createElement("div");
  if (g.a) more.appendChild(aboutElement(g.a));
  for (const link of links) {
    const row = document.createElement("div");
    row.className = "station-actions place-card-actions";
    const a = document.createElement("a");
    a.href = link.href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.className = "food-web";
    a.textContent = link.d ? `${link.p}, ${link.d.slice(0, 4)}` : link.p;
    a.setAttribute("aria-label", t("Website: {place} (opens in a new tab)", { place: `${a.textContent}: ${link.t}` }));
    row.appendChild(a);
    more.appendChild(row);
  }
  return more;
}

/**
 * The nearest ghost bikes to a tapped spot, as rows of its card (lib/spotNearby.ts), so a rider with a screen reader or
 * the keyboard reaches a name too: at most two, within a quarter mile (our defaults, unmeasured).
 */
export function ghostSpotRows(bikes: readonly GhostBike[], from: LonLat): SpotRow[] {
  return bikes
    .map((g) => ({ g, metres: haversineM(from, [g.x, g.y]) }))
    .filter(({ metres }) => metres <= 400)
    .sort((a, b) => a.metres - b.metres)
    .slice(0, 2)
    .map(({ g, metres }) => ({
      id: `ghost-${g.id}`,
      kind: "ghost",
      point: [g.x, g.y],
      name: g.n ?? GHOST_BIKE,
      kindText: g.n ? GHOST_BIKE : "",
      label: g.n ?? null,
      icon: "bike",
      noRide: true,
      words: (far) => {
        const words = ghostBikeWords(g);
        return { ...words, lines: [...words.lines, far] };
      },
      metres,
    }));
}

export const GHOST_BIKES_SOURCE_ID = "ghost-bikes";
export const GHOST_BIKES_LAYER = "ghost-bikes";
/** With their names, at a ride's own zoom (MapView.tsx FOLLOW_ZOOM). Stephen, 2026-12-31: "They are overpowering the map in many cases. Have them only show at the levels you'd see them labeled, like you would on a ride." */
export const GHOST_BIKES_MIN_ZOOM = 16;
/** The sign's size, in CSS px. */
export const GHOST_BIKE_PX = { width: 32, height: 24 };
/** How far a press `dx`, `dy` px from a ghost bike's point is outside its sign, not its name; 0 on it. */
export function offGhostBike(dx: number, dy: number, strong = accessibilityOn()): number {
  const scale = strong ? MTB_SIGN.strongScale : 1;
  return Math.max(Math.abs(dx) - (GHOST_BIKE_PX.width / 2) * scale, Math.abs(dy) - (GHOST_BIKE_PX.height / 2) * scale, 0);
}
export const ghostImage = (strong: boolean, gone = false) => `ghost-bike${gone ? "-gone" : ""}${strong ? "-strong" : ""}`;

const [SEAT, HEAD, CRANK, BACK, FRONT]: Pt[] = [[12.5, 7.5], [20.5, 7.5], [15.5, 16], [8.5, 16], [23.5, 16]];

/** A white bicycle in a dark line, no square round it: a rack's, a shop's and a dock's bike are white in a colored one.
 * `gone`: its outline only, see-through, for one that is not standing (the owner, 2026-12-26: "A ghost ghost bike"). */
export function ghostBikeIcon(pixelRatio: number, scale = 1, gone = false): Raster {
  const density = pixelRatio * scale;
  const white = hexToRgb("#ffffff");
  const dark = hexToRgb("#1f2937");
  const on = (x: number, y: number, pen: number) =>
    [BACK, FRONT].some(([cx, cy]) => Math.abs(Math.hypot(x - cx, y - cy) - 5) <= pen / 2) ||
    nearPath(x, y, pen, BACK, SEAT, CRANK, HEAD, FRONT) ||
    nearPath(x, y, pen, SEAT, HEAD, [19.8, 4.6], [22.4, 4.6]) ||
    nearPath(x, y, pen, BACK, CRANK) ||
    nearPath(x, y, pen, SEAT, [11.8, 5], [10.2, 5], [13.6, 5]);
  return rasterise(
    Math.round(GHOST_BIKE_PX.width * density),
    pixelRatio,
    (px, py) => {
      const x = px / density;
      const y = py / density;
      if (gone) return on(x, y, 2.2) ? null : on(x, y, 4) ? dark : on(x, y, 5.6) ? white : null;
      return on(x, y, 1.9) ? white : on(x, y, 4.9) ? dark : null;
    },
    Math.round(GHOST_BIKE_PX.height * density),
  );
}

export function ghostBikesGeoJson(bikes: readonly GhostBike[]): object {
  return {
    type: "FeatureCollection",
    features: bikes.map(({ id, x, y, n, g }) => ({ type: "Feature", properties: { id, ...(n ? { name: n } : {}), ...(g ? { gone: true } : {}) }, geometry: { type: "Point", coordinates: [x, y] } })),
  };
}

/** The sign, never left out, and the name beside it where it is clear of the other names. */
export function ghostBikesLayer(dark = darkMapOn(), strong = accessibilityOn()) {
  const size = strong ? 18 : 14;
  return {
    id: GHOST_BIKES_LAYER,
    type: "symbol",
    source: GHOST_BIKES_SOURCE_ID,
    minzoom: GHOST_BIKES_MIN_ZOOM,
    layout: {
      "icon-image": ["case", ["has", "gone"], ghostImage(strong, true), ghostImage(strong)],
      "icon-allow-overlap": true,
      "icon-padding": 0,
      "text-field": ["coalesce", ["get", "name"], ""],
      "text-font": [MAP_LABEL_FONT],
      "text-size": size,
      "text-max-width": 9,
      "text-variable-anchor": ["left", "right", "top", "bottom"],
      "text-radial-offset": ((GHOST_BIKE_PX.width / 2) * (strong ? MTB_SIGN.strongScale : 1) + 1) / size,
      "text-justify": "auto",
      "text-optional": true,
    },
    paint: { "text-color": dark ? "#ffffff" : "#1f2937", "text-halo-color": dark ? ROAD_LABEL.darkHalo : ROAD_LABEL.halo, "text-halo-width": strong ? 4 : 2.5 },
  };
}
