/**
 * DC's plow status on the map in a snow storm (the owner, 2026-12-09: "Show plow status on the map during a
 * snowstorm"). The server answers (GET /api/plowed-streets, routemaker/plowed.py `shown`) while DC's plowing counts:
 * the streets its plows have finished (a DPW plow route at least 95% done, or a block a DDOT inspector saw clear), the
 * finished residential (light-plow) areas, and the blocks an inspector saw snowy or icy. Between storms it answers
 * `storm: false` and nothing is drawn.
 *
 * Plowed is a solid line with a light casing, an inspector's "not clear" a dotted line, a finished area a pale wash
 * with a dashed edge: told apart by pattern, not by colour alone. Drawn under the route. They take no press: the
 * lines cover whole streets and areas, and a press there stays the map's (a point, a destination); the help page says
 * what each pattern means.
 * Shown with the snow and ice reports (app/WinterMarks.ts): when ice or snow is possible, before a ride and in Ride.
 * No control: it shows itself only in a storm. Colours and widths are our default.
 */
export interface PlowStatus {
  storm: boolean;
  plowed: number[][][];
  areas: number[][][][];
  snowy: number[][][];
}

export const PLOW_SOURCE = "plow-status";
export const PLOW_AREA_LAYER = "plow-status-areas";
export const PLOW_AREA_EDGE_LAYER = "plow-status-area-edges";
export const PLOW_CASING_LAYER = "plow-status-casing";
export const PLOW_LINE_LAYER = "plow-status-lines";
export const PLOW_SNOWY_LAYER = "plow-status-snowy";

export const PLOW_LOOK = {
  plowed: "#0369a1",
  casing: "#f8fafc",
  snowy: "#374151",
  area: "#0ea5e9",
} as const;

export type PlowKind = "plowed" | "area" | "snowy";

/** The answer as one GeoJSON collection, each feature with its kind (`kind`). */
export function plowGeoJson(status: PlowStatus): object {
  const line = (kind: PlowKind) => (coordinates: number[][]) => ({
    type: "Feature",
    properties: { kind },
    geometry: { type: "LineString", coordinates },
  });
  return {
    type: "FeatureCollection",
    features: [
      ...status.areas.map((rings) => ({
        type: "Feature",
        properties: { kind: "area" },
        geometry: { type: "Polygon", coordinates: rings },
      })),
      ...status.plowed.filter((l) => l.length >= 2).map(line("plowed")),
      ...status.snowy.filter((l) => l.length >= 2).map(line("snowy")),
    ],
  };
}

/** The map layers, lowest first: the areas' wash and edge, the plowed lines' casing and line, the not-clear dots. */
export function plowLayers(): Record<string, unknown>[] {
  const kind = (k: PlowKind) => ["==", ["get", "kind"], k];
  const width = (w: number) => [
    "interpolate",
    ["linear"],
    ["zoom"],
    11,
    w * 0.5,
    15,
    w,
    18,
    w * 1.6,
  ];
  return [
    {
      id: PLOW_AREA_LAYER,
      type: "fill",
      source: PLOW_SOURCE,
      filter: kind("area"),
      paint: { "fill-color": PLOW_LOOK.area, "fill-opacity": 0.1 },
    },
    {
      id: PLOW_AREA_EDGE_LAYER,
      type: "line",
      source: PLOW_SOURCE,
      filter: kind("area"),
      paint: {
        "line-color": PLOW_LOOK.plowed,
        "line-width": 1.5,
        "line-dasharray": [3, 2],
        "line-opacity": 0.6,
      },
    },
    {
      id: PLOW_CASING_LAYER,
      type: "line",
      source: PLOW_SOURCE,
      filter: kind("plowed"),
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": PLOW_LOOK.casing,
        "line-width": width(7),
        "line-opacity": 0.85,
      },
    },
    {
      id: PLOW_LINE_LAYER,
      type: "line",
      source: PLOW_SOURCE,
      filter: kind("plowed"),
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": PLOW_LOOK.plowed, "line-width": width(3.5) },
    },
    {
      id: PLOW_SNOWY_LAYER,
      type: "line",
      source: PLOW_SOURCE,
      filter: kind("snowy"),
      layout: { "line-cap": "round" },
      paint: {
        "line-color": PLOW_LOOK.snowy,
        "line-width": width(4),
        "line-dasharray": [0.5, 1.5],
      },
    },
  ];
}

type Fetch = typeof fetch;

/** The plow status inside a box, or null where it cannot be asked. */
export async function loadPlowStatus(
  origin: string,
  box: { west: number; south: number; east: number; north: number },
  get: Fetch = fetch,
): Promise<PlowStatus | null> {
  const q = new URLSearchParams(
    Object.entries(box).map(([k, v]) => [k, v.toFixed(3)]),
  );
  try {
    const response = await get(`${origin}/api/plowed-streets?${q}`, {
      headers: { Accept: "application/json" },
    });
    if (!response.ok) return null;
    const body = (await response.json()) as Partial<PlowStatus>;
    if (typeof body.storm !== "boolean") return null;
    return {
      storm: body.storm,
      plowed: Array.isArray(body.plowed) ? body.plowed : [],
      areas: Array.isArray(body.areas) ? body.areas : [],
      snowy: Array.isArray(body.snowy) ? body.snowy : [],
    };
  } catch {
    return null;
  }
}
