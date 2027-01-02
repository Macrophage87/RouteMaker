// How far the map may be moved: the middle of the part that shows stays within the bounds, so every edge of the map's
// areas can be brought to the middle at any zoom, clear of a panel (Stephen 2026-12-26: "It's hard to view the parts of
// the map along the edges"). MapLibre's own check, and ours until then, kept the whole map box inside the bounds: zoomed
// out, the west edge stopped under Plan's panel and the others against the screen's edge. On a phone the part that
// shows is the box above the sheet (Stephen 2026-10-24: "When zooming out, you can't easily see the edges, specifically
// the bottom"). The bounds follow whatever areas the site serves (lib/geo.ts coverageEnvelope).

export interface LngLatLike {
  lng: number;
  lat: number;
}

/** As MapLibre's getPadding gives it: a side missing is 0. */
export interface Padding {
  top?: number;
  bottom?: number;
}

export interface ConstrainView {
  /** West, south, east, north in degrees. */
  bounds: readonly [number, number, number, number];
  minZoom: number;
  maxZoom: number;
  /** The map's height on screen in CSS pixels. */
  height: number;
  /** How many pixels at the map's bottom a panel hides (0 for none). */
  covered: number;
  /** The map's padding, which puts its centre point off the middle (an easeTo with a frame leaves it set). */
  padding?: Padding;
  /** The map's bearing in degrees. */
  bearing?: number;
}

/** MapLibre's world size at zoom 0 (its tiles are 512 px). */
const TILE_SIZE = 512;
/** The map always keeps at least this much showing above a panel, whatever the panel's height. */
export const MIN_SHOWN_PX = 120;

export const mercX = (lng: number) => (180 + lng) / 360;
export const mercY = (lat: number) => (180 - (180 / Math.PI) * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))) / 360;
const lngOf = (x: number) => x * 360 - 180;
const latOf = (y: number) => (360 / Math.PI) * Math.atan(Math.exp(((180 - y * 360) * Math.PI) / 180)) - 90;

/** The pixels a panel hides, kept so some map always shows. */
export function shownCover(covered: number, height: number): number {
  if (!(covered > 0) || !(height > 0)) return 0;
  return Math.min(covered, Math.max(0, height - MIN_SHOWN_PX));
}

const clamp = (at: number, min: number, max: number) => Math.min(max, Math.max(min, at));

/** The centre and zoom to use for the asked ones, so the middle of the map that shows stays within the bounds. */
export function constrainAbovePanel(center: LngLatLike, zoom: number, view: ConstrainView): { center: LngLatLike; zoom: number } {
  const z = clamp(+zoom, view.minZoom, view.maxZoom);
  const world = TILE_SIZE * 2 ** z;
  // The map's centre point on screen, and how far above it the middle of the part over the panel is.
  const top = view.padding?.top ?? 0;
  const cy = top + (view.height - top - (view.padding?.bottom ?? 0)) / 2;
  const cover = shownCover(view.covered, view.height);
  const up = cover > 0 ? Math.max(0, cy - (view.height - cover) / 2) : 0;
  // Up the screen is the way the map faces.
  const bearing = ((view.bearing ?? 0) * Math.PI) / 180;
  const dx = (up * Math.sin(bearing)) / world;
  const dy = (-up * Math.cos(bearing)) / world;
  const [west, south, east, north] = view.bounds;
  const x = mercX(center.lng) + dx;
  const y = mercY(center.lat) + dy;
  const nx = clamp(x, mercX(west), mercX(east));
  const ny = clamp(y, mercY(north), mercY(south));
  return {
    center: { lng: nx === x ? center.lng : lngOf(nx - dx), lat: ny === y ? center.lat : latOf(ny - dy) },
    zoom: z,
  };
}
