/**
 * THE GULF'S NAME. The owner, 2026-12-26: "The gulf of Mexico isn't marked on the map". The base map names a sea at one
 * point only, and the Gulf's is about 450 miles west of Florida, outside the tiles we keep, so it never drew. Here the
 * name follows the shore instead, at every zoom just far enough out to clear the beach, so a beach on screen has the
 * name beside it. Another sea is another row. The distances are our defaults, unmeasured.
 */
export const SEA_NAME_SOURCE_ID = "sea_names";
export const SEA_NAME_LAYER_ID = "sea_names";

type Point = readonly [number, number];

/** Each sea's name and its shore, [lon, lat], walked with the sea on the right (from the base map's land, 2026-12-25). */
export const SEAS: ReadonlyArray<{ name: string; shore: readonly Point[] }> = [
  {
    name: "Gulf of Mexico",
    // Sarasota to Sanibel, along its south shore, then Fort Myers Beach to the Ten Thousand Islands.
    shore: [
      [-82.65, 27.4], [-82.54, 27.25], [-82.46, 27.1], [-82.41, 27], [-82.28, 26.8], [-82.24, 26.65], [-82.19, 26.5], [-82.12, 26.43], [-82.04, 26.43],
      [-81.95, 26.45], [-81.88, 26.4], [-81.83, 26.3], [-81.81, 26.15], [-81.78, 26.05], [-81.75, 25.95], [-81.68, 25.85], [-81.46, 25.8], [-81.28, 25.65],
    ],
  },
];

/** The name's middle this far off the shore, and this far from the next one, in screen pixels at the whole zoom. The accessibility switch's larger name is about 80 px from middle to edge. */
const OFF_SHORE_PX = 90;
const APART_PX = 250;
/** The map's widest zoom (MapView's minZoom), and the last with its own points: past it a street view shows little sea. */
const ZOOMS = { min: 7, max: 13 } as const;

/** Where a sea's name goes at a whole zoom: points along its shore, each moved out to sea. */
export function seaNamePoints(shore: readonly Point[], zoom: number): Point[] {
  const degrees = 360 / (512 * 2 ** zoom); // of longitude, a pixel
  const out: Point[] = [];
  let next = APART_PX / 2;
  for (let i = 1; i < shore.length; i += 1) {
    const [lon, lat] = shore[i - 1];
    const squash = Math.cos((lat * Math.PI) / 180);
    const x = (shore[i][0] - lon) / degrees;
    const y = (shore[i][1] - lat) / degrees / squash;
    const length = Math.hypot(x, y);
    for (; next <= length; next += APART_PX) {
      const along = next / length;
      out.push([lon + (x * along + (y / length) * OFF_SHORE_PX) * degrees, lat + (y * along - (x / length) * OFF_SHORE_PX) * degrees * squash]);
    }
    next -= length;
  }
  return out;
}

/** The points, in the style itself: nothing to fetch, so they show with no signal too. */
export function seaNameSource() {
  const features = [];
  for (let zoom: number = ZOOMS.min; zoom <= ZOOMS.max; zoom += 1) {
    for (const { name, shore } of SEAS) {
      for (const at of seaNamePoints(shore, zoom)) {
        features.push({ type: "Feature" as const, properties: { name, zoom }, geometry: { type: "Point" as const, coordinates: [...at] } });
      }
    }
  }
  return { type: "geojson" as const, data: { type: "FeatureCollection" as const, features } };
}

/** The layer, drawn as the base map draws `ocean`, its own sea names' layer (as this app restyles it). */
export function seaNameLayer(ocean: Record<string, unknown>): Record<string, unknown> {
  const { "source-layer": _tiles, ...look } = ocean;
  return {
    ...look,
    id: SEA_NAME_LAYER_ID,
    source: SEA_NAME_SOURCE_ID,
    // Each whole zoom has its own points.
    filter: ["==", ["get", "zoom"], ["max", ZOOMS.min, ["min", ZOOMS.max, ["floor", ["zoom"]]]]],
    layout: { ...(ocean.layout as object), "text-field": ["get", "name"] },
  };
}
