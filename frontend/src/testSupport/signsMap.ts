// A stand-in map for the layers of app/stopSigns.ts: it keeps their order and points, and answers a press.
import { Point, type Map as MapLibreMap } from "maplibre-gl";
import { act } from "react";
import type { LonLat } from "../lib/geo.ts";
import { ROUTE_LINE_LAYER } from "../lib/routeTrailLayers.ts";
import { ROUTE_NAME_LAYER_ID } from "../lib/routeNames.ts";

/** A map 400 px across round `home`, with a route line along the trail. */
export function signsMap(layer: string, zoom: number, home: LonLat) {
  const container = document.createElement("div");
  document.body.appendChild(container);
  Object.defineProperties(container, { clientWidth: { value: 400 }, clientHeight: { value: 600 } });
  const layers: Array<{ id: string }> = [{ id: "roads" }, { id: ROUTE_LINE_LAYER }, { id: ROUTE_NAME_LAYER_ID }, { id: "pins" }];
  const handlers = new Map<string, Set<(event: unknown) => void>>();
  const project = (at: [number, number] | { lng: number; lat: number }) => {
    const [x, y] = Array.isArray(at) ? at : [at.lng, at.lat];
    const scale = (512 * 2 ** zoom) / 360;
    return new Point(200 + (x - home[0]) * scale, 300 - (y - home[1]) * scale);
  };
  let features: Array<{ properties: { id: string }; geometry: { type: string; coordinates: [number, number] } }> = [];
  const map = {
    getZoom: () => zoom,
    getBounds: () => ({ getWest: () => home[0] - 0.01, getEast: () => home[0] + 0.01, getSouth: () => home[1] - 0.01, getNorth: () => home[1] + 0.01 }),
    getSource: () => undefined,
    addSource: (_id: string, s: { data: { features: typeof features } }) => void (features = s.data.features),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    getLayoutProperty: () => "visible",
    getLayersOrder: () => layers.map((l) => l.id),
    addLayer: (layer: { id: string }, before?: string) => void layers.splice(before ? layers.findIndex((l) => l.id === before) : layers.length, 0, layer),
    moveLayer: (id: string, before?: string) => {
      const [moved] = layers.splice(layers.findIndex((l) => l.id === id), 1);
      layers.splice(before ? layers.findIndex((l) => l.id === before) : layers.length, 0, moved);
    },
    removeLayer: (id: string) => void layers.splice(layers.findIndex((l) => l.id === id), 1),
    hasImage: () => false,
    addImage: () => undefined,
    on: (type: string, f: unknown) => void (typeof f === "function" && handlers.set(type, (handlers.get(type) ?? new Set()).add(f as never))),
    off: (type: string, f: unknown) => void handlers.get(type)?.delete(f as never),
    once: () => undefined,
    queryRenderedFeatures: ([[x0, y0], [x1, y1]]: number[][], { layers: asked }: { layers: string[] }) =>
      asked.flatMap((id): unknown[] => {
        if (id === ROUTE_LINE_LAYER) return [{ properties: {}, geometry: { type: "LineString" } }];
        if (id !== layer) return [];
        return features.filter((f) => {
          const at = project(f.geometry.coordinates);
          return at.x + 15 >= x0 && at.x - 15 <= x1 && at.y + 15 >= y0 && at.y - 15 <= y1;
        });
      }),
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project,
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 400, height: 600 } },
  };
  return {
    map: map as unknown as MapLibreMap,
    order: () => layers.map((l) => l.id),
    settle: async () => {
      for (let i = 0; i < 50 && !layers.some((l) => l.id === layer); i += 1) await act(async () => void (await new Promise((done) => setTimeout(done, 20))));
    },
    press: (at: [number, number]) => act(async () => [...(handlers.get("click") ?? [])].forEach((f) => f({ point: project(at) }))),
    popup: () => container.querySelector(".maplibregl-popup"),
  };
}
