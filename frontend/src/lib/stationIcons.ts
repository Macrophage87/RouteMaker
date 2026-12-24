/**
 * The station and elevator icons, drawn pixel by pixel into RGBA buffers for
 * map.addImage. No canvas, fonts or image files: the page loads nothing new
 * (the Content-Security-Policy is unchanged) and node --test can look at the
 * pixels.
 *
 * A station is a pie of its lines' colours, one equal wedge per line from
 * twelve o'clock clockwise, split by thin white lines and ringed in near
 * black. The ring is what keeps the pale wedges (Yellow, Silver) apart from
 * the light base map and from each other.
 */

export interface Raster {
  width: number;
  height: number;
  data: Uint8Array;
  pixelRatio: number;
}

export const OUTLINE = "#1f2937";
/** Rail station with no line color (our pick; the owner, 2026-12-20: "Pick a color for the other rail infrastructure"). */
export const OTHER_RAIL = "#8db600";
/**
 * The ring on the dark map (the owner, 2026-11-01: battery audit): the near-black ring is about 1.1:1 there, so it is
 * light, the dark theme's legend ring (styles.css --rail-ring); darkMap.test.ts holds it 3:1 on every dark surface.
 */
export const OUTLINE_DARK_MAP = "#e5e7eb";
const SEPARATOR = "#ffffff";
/** The station icon's diameter in CSS pixels at icon-size 1. */
export const STATION_ICON_PX = 20;
export const ELEVATOR_ICON_PX = 16;
const SAMPLES = 4; // per pixel side: 16 samples, for smooth edges

export type Rgb = [number, number, number];

export function hexToRgb(hex: string): Rgb {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) throw new Error(`not a #rrggbb colour: ${hex}`);
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** Fill a buffer by asking `colourAt` for each sub-sample; null is transparent. `size` wide, `height` tall (square by default). */
export function rasterise(
  size: number,
  pixelRatio: number,
  colourAt: (x: number, y: number) => Rgb | null,
  height: number = size,
): Raster {
  const data = new Uint8Array(size * height * 4);
  for (let py = 0; py < height; py += 1) {
    for (let px = 0; px < size; px += 1) {
      let r = 0;
      let g = 0;
      let b = 0;
      let hits = 0;
      for (let sy = 0; sy < SAMPLES; sy += 1) {
        for (let sx = 0; sx < SAMPLES; sx += 1) {
          const c = colourAt(px + (sx + 0.5) / SAMPLES, py + (sy + 0.5) / SAMPLES);
          if (!c) continue;
          r += c[0];
          g += c[1];
          b += c[2];
          hits += 1;
        }
      }
      if (hits === 0) continue;
      const i = (py * size + px) * 4;
      data[i] = Math.round(r / hits);
      data[i + 1] = Math.round(g / hits);
      data[i + 2] = Math.round(b / hits);
      data[i + 3] = Math.round((255 * hits) / (SAMPLES * SAMPLES));
    }
  }
  return { width: size, height, data, pixelRatio };
}

/**
 * A station's icon: a circle (Metro) or a square (a MARC-only station) cut
 * into one wedge per colour.
 */
export function stationIcon(
  colours: readonly string[],
  shape: "circle" | "square",
  pixelRatio = 2,
  cssSize = STATION_ICON_PX,
  outlineColour = OUTLINE,
): Raster {
  if (colours.length === 0) throw new Error("a station icon needs at least one colour");
  const rgb = colours.map(hexToRgb);
  const outline = hexToRgb(outlineColour);
  const separator = hexToRgb(SEPARATOR);
  const size = Math.round(cssSize * pixelRatio);
  const centre = size / 2;
  const radius = shape === "circle" ? size / 2 : size * 0.43;
  const ring = 1.5 * pixelRatio;
  const gap = 0.5 * pixelRatio; // half a separator's width
  const wedge = (2 * Math.PI) / rgb.length;
  return rasterise(size, pixelRatio, (x, y) => {
    const dx = x - centre;
    const dy = y - centre;
    const distance = shape === "circle" ? Math.hypot(dx, dy) : Math.max(Math.abs(dx), Math.abs(dy));
    if (distance > radius) return null;
    if (distance > radius - ring) return outline;
    if (rgb.length === 1) return rgb[0];
    // Clockwise from twelve o'clock (screen y points down).
    let angle = Math.atan2(dx, -dy);
    if (angle < 0) angle += 2 * Math.PI;
    for (let k = 0; k < rgb.length; k += 1) {
      const theta = k * wedge;
      const along = dx * Math.sin(theta) - dy * Math.cos(theta);
      const across = Math.abs(dx * Math.cos(theta) + dy * Math.sin(theta));
      if (along > 0 && across < gap) return separator;
    }
    return rgb[Math.min(rgb.length - 1, Math.floor(angle / wedge))];
  });
}

/** A closed station's fill, ring and strike: grey, so the lines' colours do not read as running. */
export const CLOSED_FILL = "#d1d5db";
export const CLOSED_RING = "#6b7280";
export const CLOSED_STRIKE = "#1f2937";
/**
 * A closed station's ring on the dark map (the owner, 2026-11-01: battery audit): the mid grey is under 2:1 on a dark
 * motorway, so a light grey there, still a grey (darkMap.test.ts).
 */
export const CLOSED_RING_DARK_MAP = "#9ca3af";

/**
 * A closed station: its usual shape in grey with a near-black stroke from corner to corner (top right
 * to bottom left) cased in white, so it reads as struck through on the light and dark base maps alike
 * and without colour.
 */
export function closedStationIcon(shape: "circle" | "square", pixelRatio = 2, cssSize = STATION_ICON_PX, ringColour = CLOSED_RING): Raster {
  const fill = hexToRgb(CLOSED_FILL);
  const ring = hexToRgb(ringColour);
  const strike = hexToRgb(CLOSED_STRIKE);
  const white = hexToRgb(SEPARATOR);
  const size = Math.round(cssSize * pixelRatio);
  const centre = size / 2;
  const radius = shape === "circle" ? size / 2 : size * 0.43;
  const ringWidth = 1.5 * pixelRatio;
  const half = 1.25 * pixelRatio;
  const casing = half + 1 * pixelRatio;
  return rasterise(size, pixelRatio, (x, y) => {
    const dx = x - centre;
    const dy = y - centre;
    const distance = shape === "circle" ? Math.hypot(dx, dy) : Math.max(Math.abs(dx), Math.abs(dy));
    // The stroke runs past the shape a little, to the icon's edge.
    const across = Math.abs(dx + dy) / Math.SQRT2;
    const along = Math.abs(dx - dy) / Math.SQRT2;
    if (along <= size / 2 - 0.5) {
      if (across <= half) return strike;
      if (across <= casing && distance <= radius) return white;
    }
    if (distance > radius) return null;
    if (distance > radius - ringWidth) return ring;
    return fill;
  });
}

export type Pt = readonly [number, number];
/** A unit-square glyph test, x and y from 0 to 1. */
export type Glyph = (x: number, y: number) => boolean;

/** On a round-ended stroke `width` wide along the points. */
export function nearPath(x: number, y: number, width: number, ...points: readonly Pt[]): boolean {
  // A plain loop, squared distances: run for every sample of a sign, several times over.
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i];
    const b = points[i + 1] ?? a;
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const t = Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy || 1)));
    if ((x - a[0] - t * dx) ** 2 + (y - a[1] - t * dy) ** 2 <= (width / 2) ** 2) return true;
  }
  return false;
}

export function inPolygon(x: number, y: number, poly: readonly Pt[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i, i += 1) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Points along a circle, in degrees clockwise from three o'clock. */
export const arc = (cx: number, cy: number, r: number, from: number, to: number): Pt[] =>
  Array.from({ length: 19 }, (_, i) => {
    const a = ((from + ((to - from) * i) / 18) * Math.PI) / 180;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  });

/** A sign: a square in `fill`, its corners `round` of its size, with the glyph in white and a white edge (CSS pixels); `over` is drawn on top, in raster pixels. */
export function signIcon(glyph: Glyph, fill: string, pixelRatio = 2, cssSize = ELEVATOR_ICON_PX, edgePx = 0, round = 0.22, over?: (x: number, y: number) => Rgb | null): Raster {
  const size = Math.round(cssSize * pixelRatio);
  const edge = edgePx * pixelRatio;
  const field = hexToRgb(fill);
  const white = hexToRgb(SEPARATOR);
  const radius = size * round;
  return rasterise(size, pixelRatio, (x, y) => {
    const top = over?.(x, y);
    if (top) return top;
    // How far outside the square that the corners' centers make: `radius` is the sign's edge.
    const out = Math.hypot(Math.max(radius - x, x - size + radius, 0), Math.max(radius - y, y - size + radius, 0));
    if (out > radius) return null;
    const inner = Math.min(x, y, size - x, size - y) >= edge && out <= Math.max(radius - edge, 0);
    return inner && !glyph(x / size, y / size) ? field : white;
  });
}

/** A bicycle, side on: two wheels, the frame and the bars. No saddle: at 14 px it filled the gap between the wheels. */
export const bikeGlyph: Glyph = (x, y) => {
  const w = 0.09;
  const seat: Pt = [0.38, 0.36];
  const head: Pt = [0.66, 0.36];
  return (
    [0.24, 0.76].some((hub) => Math.abs(Math.hypot(x - hub, y - 0.64) - 0.17) <= w / 2) ||
    nearPath(x, y, w, [0.24, 0.64], seat, [0.5, 0.64], head, [0.76, 0.64]) ||
    nearPath(x, y, w, seat, head, [0.63, 0.25], [0.71, 0.25])
  );
};

/** The lift sign's drawing: up and down arrows. No person beside them: at 14 to 16 px, blurred, that sign kept only about half its contrast (measured 2026-12-24). */
const elevatorGlyph: Glyph = (x, y) => inPolygon(x, y, [[0.5, 0.13], [0.25, 0.45], [0.75, 0.45]]) || inPolygon(x, y, [[0.5, 0.87], [0.25, 0.55], [0.75, 0.55]]);

/** An elevator: the lift sign, white up and down arrows on a near-black square with a white edge. */
export function elevatorIcon(pixelRatio = 2, cssSize = ELEVATOR_ICON_PX): Raster {
  return signIcon(elevatorGlyph, OUTLINE, pixelRatio, cssSize, 1, 0);
}

/** The badges on a station with a WMATA alert or an elevator out (the owner, 2026-10-18), in CSS pixels. */
export const BADGE_ICON_PX = 13;
export const ALERT_FILL = "#f59e0b";
export const OUT_STRIKE = "#dc2626";

/**
 * A notice: a near-black "!" in an amber triangle with a near-black edge, the usual warning sign. A shape
 * as well as a colour; the station's card says the alert in words.
 */
export function alertBadgeIcon(pixelRatio = 2, cssSize = BADGE_ICON_PX): Raster {
  const size = Math.round(cssSize * pixelRatio);
  const dark = hexToRgb(OUTLINE);
  const amber = hexToRgb(ALERT_FILL);
  const edge = 1.2 * pixelRatio;
  const outer: Pt[] = [
    [size / 2, 0.5],
    [0.5, size - 0.5],
    [size - 0.5, size - 0.5],
  ];
  const inner: Pt[] = [
    [size / 2, edge * 2.2],
    [edge * 1.3, size - edge],
    [size - edge * 1.3, size - edge],
  ];
  const c = size / 2;
  const bar = size * 0.07;
  return rasterise(size, pixelRatio, (x, y) => {
    if (!inPolygon(x, y, outer)) return null;
    if (!inPolygon(x, y, inner)) return dark;
    if (Math.abs(x - c) <= bar && y >= size * 0.36 && y <= size * 0.68) return dark;
    if (Math.hypot(x - c, y - size * 0.8) <= bar * 1.2) return dark;
    return amber;
  });
}

/** An elevator out: the lift sign crossed out corner to corner in red, cased in white so it reads on the dark square. */
export function elevatorOutIcon(pixelRatio = 2, cssSize = BADGE_ICON_PX + 1): Raster {
  const red = hexToRgb(OUT_STRIKE);
  const white = hexToRgb(SEPARATOR);
  const half = 1.1 * pixelRatio;
  const casing = half + 0.8 * pixelRatio;
  return signIcon(elevatorGlyph, OUTLINE, pixelRatio, cssSize, 1, 0, (x, y) => {
    // From top right to bottom left, as a closed station's.
    const across = Math.abs(x + y - cssSize * pixelRatio) / Math.SQRT2;
    return across <= half ? red : across <= casing ? white : null;
  });
}
