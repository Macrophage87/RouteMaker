/**
 * The Planet Walk on the B&A Trail, Glen Burnie to Severna Park (the owner, 2026-12-27: "as more of an easter egg"): a
 * sculpture of the Sun, one of Pluto, and a marker for each planet between, the solar system to scale. Loaded once the
 * map is close in on that trail (app/wildernessNear.ts).
 *
 * Both distances are the walk's own chart, friendsofaatrails.org/planet-walk (read 2026-12-27). The Sun and Pluto stand
 * where Maryland's aerial photos show them (MD iMAP, 3 in), 4.68 mi apart along OpenStreetMap's trail; the chart says 4.70.
 * No source maps the planets, so each is put at its chart distance along the trail from the Sun and marked approximate.
 */
import { both, formatDistance } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { locale, t } from "./i18n.ts";
import type { SpotRow } from "./spotNearby.ts";
import { hexToRgb, rasterise, type Raster, type Rgb } from "./stationIcons.ts";
import type { StopCardWords } from "./stopCard.ts";

const METRES_PER_MILE = 1609.344;
export const PLANET_WALK = t("Planet Walk, B&A Trail");

export interface WalkStop {
  id: string;
  name: string;
  at: LonLat;
  /** Miles from the Sun, in space and along the walk. */
  space: number;
  walk: number;
  /** Its page under science.nasa.gov. */
  page: string;
}

const stop = (id: string, name: string, at: LonLat, space: number, walk: number, page = id): WalkStop => ({ id, name, at, space, walk, page });

export const WALK_STOPS: readonly WalkStop[] = [
  stop("sun", t("The Sun"), [-76.61637, 39.150733], 0, 0),
  stop("mercury", t("Mercury"), [-76.615915, 39.150156], 36e6, 0.046),
  stop("venus", t("Venus"), [-76.615642, 39.149618], 67e6, 0.086),
  stop("earth", t("Earth"), [-76.615417, 39.149173], 93e6, 0.119),
  stop("mars", t("Mars"), [-76.614987, 39.148324], 142e6, 0.182),
  stop("jupiter", t("Jupiter"), [-76.609942, 39.143717], 484e6, 0.62),
  stop("saturn", t("Saturn"), [-76.608225, 39.137368], 886e6, 1.134),
  stop("uranus", t("Uranus"), [-76.593809, 39.126121], 1784e6, 2.284),
  stop("neptune", t("Neptune"), [-76.579072, 39.111851], 2795e6, 3.579),
  stop("pluto", t("Pluto"), [-76.569756, 39.097645], 3670e6, 4.699, "dwarf-planets/pluto"),
];
const PLUTO = WALK_STOPS[WALK_STOPS.length - 1];

/** "36 million mi (57.9 million km)". */
function spaceDistance(miles: number): string {
  // Pashto has no words for these in Intl ("2.8G"): all the digits.
  const words = locale().startsWith("ps") ? {} : ({ notation: "compact", compactDisplay: "long" } as const);
  const say = new Intl.NumberFormat(locale(), { ...words, maximumSignificantDigits: 3 });
  return both(`${say.format(miles)} mi`, `${say.format((miles * METRES_PER_MILE) / 1000)} km`);
}

/** `riding`: no link to read on the move. */
export function walkWords(s: WalkStop, riding = false): StopCardWords {
  const lines =
    s.id === "sun"
      ? [PLANET_WALK, t("To Pluto: {distance}", { distance: formatDistance(PLUTO.walk * METRES_PER_MILE) })]
      : [
          PLANET_WALK,
          t("From the Sun: {distance}", { distance: spaceDistance(s.space) }),
          t("From the walk's start: {distance}", { distance: formatDistance(s.walk * METRES_PER_MILE) }),
          ...(s.id === "pluto" ? [] : [t("Pin is approximate.")]),
        ];
  const link = { text: "NASA", label: t("Website: {place} (opens in a new tab)", { place: `NASA, ${s.name}` }), href: `https://science.nasa.gov/${s.page}/` };
  return { title: s.name, lines, links: riding ? [] : [link] };
}

/** The nearest two within a quarter mile of a tapped spot, as lib/ghostBikes.ts ghostSpotRows, for a screen reader and the keyboard. */
export function walkSpotRows(from: LonLat): SpotRow[] {
  return WALK_STOPS.map((s) => ({ s, metres: haversineM(from, s.at) }))
    .filter(({ metres }) => metres <= 400)
    .sort((a, b) => a.metres - b.metres)
    .slice(0, 2)
    .map(({ s, metres }) => ({
      id: `planet-${s.id}`,
      kind: "planet",
      point: s.at,
      name: s.name,
      kindText: PLANET_WALK,
      label: s.name,
      icon: "star",
      words: (far) => {
        const words = walkWords(s);
        return { ...words, lines: [...words.lines, far] };
      },
      metres,
    }));
}

/** The icon's size, in CSS px. */
export const PLANET_PX = 30;
const INK = hexToRgb("#1f2937");
const WHITE = hexToRgb("#ffffff");
const c = (hex: string) => hexToRgb(hex);
const inside = (x: number, y: number, cx: number, cy: number, rx: number, ry = rx) => ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1;

/** Each one's disc: its radius and the color at x, y from its middle, y down. Drawn by eye from NASA's pictures, not to scale. */
const FACES: Record<string, { r: number; color: (x: number, y: number) => Rgb }> = {
  sun: { r: 8.5, color: (x, y) => (inside(x, y, 0, 0, 5.5) ? c("#ffd84a") : c("#ffb31a")) },
  mercury: { r: 8, color: (x, y) => (inside(x, y, -3, -2.5, 2) || inside(x, y, 3, 1, 2.4) || inside(x, y, -2, 4, 1.5) ? c("#6f6a66") : c("#a8a29c")) },
  venus: { r: 10, color: (x, y) => (Math.abs(y + 3 + x * 0.25) < 1.3 || Math.abs(y - 3.5 + x * 0.25) < 1.5 ? c("#c98f3c") : c("#efcf8b")) },
  earth: {
    r: 10,
    color: (x, y) =>
      Math.abs(y) > 8.4 ? WHITE : inside(x, y, -4, -3.5, 4, 3) || inside(x, y, -1.5, 3.5, 2.4, 4) || inside(x, y, 7, -1.5, 3, 5) ? c("#3c9a4c") : c("#2467c4"),
  },
  mars: { r: 9, color: (x, y) => (y < -6.8 ? WHITE : inside(x, y, 1, 1.5, 5, 1.8) || inside(x, y, -4, -2, 2.4, 1.3) ? c("#8e3a1c") : c("#d0603a")) },
  jupiter: {
    r: 12,
    color: (x, y) => (inside(x, y, 4, 4, 3.2, 2) ? c("#c2452d") : (y > -6.5 && y < -3.5) || (y > 0.5 && y < 3.5) || y > 8 ? c("#b07a4f") : c("#ead4b4")),
  },
  saturn: { r: 7.5, color: (_x, y) => (Math.abs(y + 2.5) < 1.2 ? c("#c9a25c") : c("#ecd08f")) },
  uranus: { r: 9, color: (_x, y) => (y < -4 ? c("#c9f0f2") : c("#8fd6dc")) },
  neptune: { r: 10, color: (x, y) => (inside(x, y, -2.5, 0, 3, 1.8) ? c("#16337f") : Math.abs(y - 5) < 0.8 && x > -3 && x < 6 ? WHITE : c("#3a66d6")) },
  pluto: {
    r: 8,
    // Its pale heart.
    color: (x, y) => (inside(x, y, -1.2, 0.5, 2.6) || inside(x, y, 3, 0.5, 2.6) || (y > 0.5 && y < 5.8 && Math.abs(x - 0.9) < (5.8 - y) * 0.85) ? c("#f7ead6") : c("#b08a68")),
  },
};

/** The color `x`, `y` px from the icon's middle; null outside it. */
function planetColor(id: string, x: number, y: number): Rgb | null {
  const { r, color } = FACES[id];
  const d = Math.hypot(x, y);
  if (id === "sun") {
    // Its rays, twelve points.
    const edge = 11.2 + 2.2 * Math.cos(12 * Math.atan2(y, x));
    if (d > r) return d <= edge ? c("#f58a07") : d <= edge + 1.2 ? INK : null;
  }
  const ring = id === "saturn" ? { rx: 13, ry: 4.2, tilt: -0.35, hex: "#d9b572" } : id === "uranus" ? { rx: 13, ry: 3, tilt: 1.35, hex: "#5f9aa3" } : null;
  if (ring) {
    const u = x * Math.cos(ring.tilt) + y * Math.sin(ring.tilt);
    const v = y * Math.cos(ring.tilt) - x * Math.sin(ring.tilt);
    // In front of the disc on its near side, behind it on the far one.
    if (d > r + 1.2 || v > 0) {
      const out = (dx: number) => inside(u, v, 0, 0, ring.rx + dx, ring.ry + dx);
      if (out(0) && !out(-1.8)) return c(ring.hex);
      if (out(1.1) && !out(-2.6)) return INK;
    }
  }
  return d <= r ? color(x, y) : d <= r + 1.2 ? INK : null;
}

export function planetIcon(id: string, pixelRatio: number, scale = 1): Raster {
  const density = pixelRatio * scale;
  return rasterise(Math.round(PLANET_PX * density), pixelRatio, (px, py) => planetColor(id, px / density - PLANET_PX / 2, py / density - PLANET_PX / 2));
}

/** `inner`: the four that stand so close to the Sun that they only have room close in. */
export function walkGeoJson(): object {
  return {
    type: "FeatureCollection",
    features: WALK_STOPS.map(({ id, name, at, walk }) => ({
      type: "Feature",
      properties: { id, icon: id, name, inner: walk > 0 && walk < 0.5 },
      geometry: { type: "Point", coordinates: at },
    })),
  };
}
