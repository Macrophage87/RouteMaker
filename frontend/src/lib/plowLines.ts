/**
 * DC's plow status on the map in a snow storm (the owner, 2026-12-09: "Show plow status on the map during a
 * snowstorm"; "We should mark unplowed, but tracked streets too"; "Unplowed is more relevant"; "have that sort of halo
 * that's typically used for closed streets on any tracked streets. If it's unplowed or partially plowed, show a higher
 * density of sprinkles in it"). The server answers (GET /api/plowed-streets, routemaker/plowed.py `shown`) only while a
 * DC storm counts: DC's tracked plow routes, streets and residential (light-plow) areas, as plowed (at least 95% done,
 * or a block a DDOT inspector saw clear), partly plowed, or not started (or a block an inspector saw snowy or icy).
 * Between storms, and away from DC, it answers `storm: false` and nothing is drawn.
 *
 * Every tracked street (and area's edge) has the closed streets' white halo (MapView.tsx closure-casing), with snow
 * sprinkles in it: few where plowed, more where partly plowed, dense where not started. The halo is white on both
 * flavours, as the closures' is, so the dark map needs no colours of its own (darkMap.test.ts). Told apart by
 * density, not colour. Drawn under Go's routes. They take no press: the lines cover whole streets, and a press there
 * stays the map's; the help page says what the sprinkles mean. Shown with the snow and ice reports
 * (app/WinterMarks.ts). No control. Widths and spacing are our default.
 */
export interface PlowStatus {
  storm: boolean;
  plowed: number[][][];
  areas: number[][][][];
  partial: number[][][];
  partial_areas: number[][][][];
  unplowed: number[][][];
  unplowed_areas: number[][][][];
  /** The box the server answered, [west, south, east, north]: narrower than the one asked when that was wide. */
  box?: number[];
}

export const PLOW_SOURCE = "plow-status";
export const PLOW_HALO_LAYER = "plow-status-halo";
export type PlowState = "plowed" | "partial" | "unplowed";
/** The sprinkles' layers by state, lowest first. */
export const PLOW_DOTS_LAYERS: Record<PlowState, string> = { plowed: "plow-status-dots-plowed", partial: "plow-status-dots-partial", unplowed: "plow-status-dots-unplowed" };
/** The sprinkles' colour: a dark slate, 7:1 on the white halo. */
export const PLOW_DOTS = "#334155";
/** The gap between sprinkles, in sprinkle widths: the fewer plowed, the closer. */
export const PLOW_GAP: Record<PlowState, number> = { plowed: 7, partial: 3, unplowed: 1.4 };

/** The answer as one GeoJSON collection, each street or area with its state (`state`). */
export function plowGeoJson(status: PlowStatus): object {
  const line = (state: PlowState) => (coordinates: number[][]) => ({ type: "Feature", properties: { state }, geometry: { type: "LineString", coordinates } });
  const area = (state: PlowState) => (rings: number[][][]) => ({ type: "Feature", properties: { state }, geometry: { type: "Polygon", coordinates: rings } });
  const long = (l: number[][]) => l.length >= 2;
  return {
    type: "FeatureCollection",
    features: [
      ...status.areas.map(area("plowed")),
      ...status.partial_areas.map(area("partial")),
      ...status.unplowed_areas.map(area("unplowed")),
      ...status.plowed.filter(long).map(line("plowed")),
      ...status.partial.filter(long).map(line("partial")),
      ...status.unplowed.filter(long).map(line("unplowed")),
    ],
  };
}

/** The map layers, lowest first: the white halo on every tracked street and area edge, then the sprinkles by state. */
export function plowLayers(): Record<string, unknown>[] {
  const width = (w: number) => ["interpolate", ["linear"], ["zoom"], 11, w * 0.5, 15, w, 18, w * 1.6];
  return [
    { id: PLOW_HALO_LAYER, type: "line", source: PLOW_SOURCE, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#ffffff", "line-width": width(9) } },
    ...(["plowed", "partial", "unplowed"] as const).map((state) => ({
      id: PLOW_DOTS_LAYERS[state],
      type: "line",
      source: PLOW_SOURCE,
      filter: ["==", ["get", "state"], state],
      layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": PLOW_DOTS, "line-width": width(2.5), "line-dasharray": [0, PLOW_GAP[state]] },
    })),
  ];
}

type Fetch = typeof fetch;

/** The plow status inside a box, or null where it cannot be asked. */
export async function loadPlowStatus(origin: string, box: { west: number; south: number; east: number; north: number }, get: Fetch = fetch): Promise<PlowStatus | null> {
  const q = new URLSearchParams(Object.entries(box).map(([k, v]) => [k, v.toFixed(3)]));
  try {
    const response = await get(`${origin}/api/plowed-streets?${q}`, { headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    const body = (await response.json()) as Partial<PlowStatus>;
    if (typeof body.storm !== "boolean") return null;
    return {
      storm: body.storm,
      plowed: Array.isArray(body.plowed) ? body.plowed : [],
      areas: Array.isArray(body.areas) ? body.areas : [],
      partial: Array.isArray(body.partial) ? body.partial : [],
      partial_areas: Array.isArray(body.partial_areas) ? body.partial_areas : [],
      unplowed: Array.isArray(body.unplowed) ? body.unplowed : [],
      unplowed_areas: Array.isArray(body.unplowed_areas) ? body.unplowed_areas : [],
      ...(Array.isArray(body.box) && body.box.length === 4 ? { box: body.box } : {}),
    };
  } catch {
    return null;
  }
}
