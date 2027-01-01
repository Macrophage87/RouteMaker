// A press on a map sign that may stand close to others: the nearest one, within 44 px across. A press right on another
// sign, or just beside this one and on the route or another sign, is theirs. A ghost bike is over the places to see:
// where the two overlap it has the press, and its name beside it is no part of its sign. Loaded with the overlays that
// use it.
import type { MapGeoJSONFeature, Map as MapLibreMap, MapMouseEvent } from "maplibre-gl";
import { GHOST_BIKES_LAYER, offGhostBike } from "../lib/ghostBikes.ts";
import { PLACES_LAYER, PLACE_TAG_LAYER } from "../lib/placeSigns.ts";
import { RAIL_LAYERS, STOP_LAYERS } from "../lib/railLayer.ts";
import { ROUTE_LINE_LAYERS } from "../lib/routeTrailLayers.ts";
import { stopLayers, stopPresses } from "./mapOverlay.ts";

/** As lib/waterRestrooms.ts WATER_LAYER, not imported from there: that would split App's chunk (4 KB more on the first load); a test holds them equal. */
export const WATER_LAYER = "water-restrooms";
/** The Planet Walk's planets (app/PlanetWalkOverlay.ts). */
export const PLANETS_LAYER = "planet-walk";
/** DC's boundary stones (app/BoundaryStonesOverlay.ts). */
export const STONES_LAYER = "boundary-stones";
const PLACES = [PLACES_LAYER, PLACE_TAG_LAYER];
const RIVALS = [RAIL_LAYERS.stations, RAIL_LAYERS.entrances, RAIL_LAYERS.elevators, ...STOP_LAYERS, WATER_LAYER, PLANETS_LAYER, STONES_LAYER];
const LINES = [...ROUTE_LINE_LAYERS, "route-choice-line"];

export interface PressedSign {
  /** The sign's layer. */
  layer: string;
  /** What is part of the sign: its tag. */
  parts?: readonly string[];
  /** Its name's layer: a press on the name is the sign's where nothing else is. */
  names?: string;
  /** Px past the drawn sign that still count, for 44 px across. */
  slop: number;
  /** How far a press this far from the sign's point is outside it, in px; 0 on it. */
  off(dx: number, dy: number, properties: Record<string, unknown>): number;
}

type At = { x: number; y: number };

/** The id of the sign a press at `point` is for, or null. */
export function signAt(map: MapLibreMap, { x, y }: At, sign: PressedSign): string | null {
  const hit = (layers: readonly string[], pad: number) => {
    const there = layers.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
    return there.length > 0 ? map.queryRenderedFeatures([[x - pad, y - pad], [x + pad, y + pad]], { layers: there }) : [];
  };
  /** A ghost bike's sign within `pad`, whatever its name covers. */
  const ghostAt = (pad: number) =>
    hit([GHOST_BIKES_LAYER], pad).some((f) => {
      if (f.geometry.type !== "Point") return false;
      const at = map.project(f.geometry.coordinates as [number, number]);
      return offGhostBike(x - at.x, y - at.y) <= pad;
    });
  const ghost = sign.layer === GHOST_BIKES_LAYER;
  const rivals = [...RIVALS, ...stopLayers].filter((id) => id !== sign.layer);
  let best: { id: string; off: number; d: number } | null = null;
  for (const f of hit([sign.layer, ...(sign.parts ?? [])], sign.slop)) {
    const p = f.properties ?? {};
    if (typeof p.id !== "string" || f.geometry.type !== "Point") continue;
    const at = map.project(f.geometry.coordinates as [number, number]);
    const off = sign.off(x - at.x, y - at.y, p);
    const d = Math.hypot(x - at.x, y - at.y);
    if (off <= sign.slop && (!best || off < best.off || (off === best.off && d < best.d))) best = { id: p.id, off, d };
  }
  const name = best || !sign.names ? undefined : hit([sign.names], 0)[0]?.properties?.id;
  const id = best?.id ?? (typeof name === "string" ? name : null);
  if (id === null || hit(rivals, 0).length > 0) return null;
  if (best?.off === 0) return ghost || !ghostAt(0) ? id : null;
  if (ghost ? hit(PLACES, 0).length > 0 : ghostAt(sign.slop)) return null;
  return hit([...rivals, ...LINES], sign.slop).length === 0 ? id : null;
}

/** Px either side of a line with a card of its own (the ferries) that still count, for a finger. */
export const LINE_SLOP = 12;

/**
 * The features of a line layer a press at `point` is for, nearest first: none where the press is another sign's, right on a
 * road (a bridge, or the street at a dock), or on the route and off this line (a route over the ferry leaves it pressable).
 */
export function linesAt(map: MapLibreMap, { x, y }: At, layer: string, label: string): MapGeoJSONFeature[] {
  const there = (ids: readonly string[]) => ids.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
  const hit = (ids: readonly string[], pad: number) => (ids.length > 0 ? map.queryRenderedFeatures([[x - pad, y - pad], [x + pad, y + pad]], { layers: [...ids] }) : []);
  const own = there([layer, label]);
  // Wider each time, so the nearest come first.
  const found = new Map<unknown, MapGeoJSONFeature>();
  for (const pad of [0, 4, 8, LINE_SLOP]) for (const f of hit(own, pad)) if (!found.has(f.properties.id)) found.set(f.properties.id, f);
  if (found.size === 0) return [];
  const signs = there([...RIVALS, ...PLACES, GHOST_BIKES_LAYER, ...stopLayers]);
  const roads = map.getLayersOrder().filter((id) => id.startsWith("roads_") && !id.includes("label"));
  const route = hit(own, 4).length > 0 ? [] : there(LINES);
  return hit([...signs, ...route], 6).length > 0 || hit(there(roads), 1).length > 0 ? [] : [...found.values()];
}

/** Runs `run` with the sign a press is for, and keeps that press from the map (MapView's main click, stopCards). */
export function onSignPress(map: MapLibreMap, sign: PressedSign, run: (id: string) => void): () => void {
  const taken = (point: At) => signAt(map, point, sign) !== null;
  const onClick = (event: MapMouseEvent) => {
    const id = signAt(map, event.point, sign);
    if (id !== null) run(id);
  };
  map.on("click", onClick);
  stopPresses.add(taken);
  return () => {
    map.off("click", onClick);
    stopPresses.delete(taken);
  };
}
