// A press on a map sign that may stand close to others: the nearest one, within 44 px across. A press right on another
// sign, or just beside this one and on the route or another sign, is theirs. Loaded with the overlays that use it.
import type { Map as MapLibreMap, MapMouseEvent } from "maplibre-gl";
import { GHOST_BIKES_LAYER } from "../lib/ghostBikes.ts";
import { PLACES_LAYER } from "../lib/placeSigns.ts";
import { RAIL_LAYERS, STOP_LAYERS } from "../lib/railLayer.ts";
import { ROUTE_LINE_LAYERS } from "../lib/routeTrailLayers.ts";
import { stopLayers, stopPresses } from "./mapOverlay.ts";

/** As lib/waterRestrooms.ts WATER_LAYER, not imported from there: that would split App's chunk (4 KB more on the first load); a test holds them equal. */
export const WATER_LAYER = "water-restrooms";
const RIVALS = [GHOST_BIKES_LAYER, PLACES_LAYER, RAIL_LAYERS.stations, RAIL_LAYERS.entrances, RAIL_LAYERS.elevators, ...STOP_LAYERS, WATER_LAYER];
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
  return best?.off === 0 || hit([...rivals, ...LINES], sign.slop).length === 0 ? id : null;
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
