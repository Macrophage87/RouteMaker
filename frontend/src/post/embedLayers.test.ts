import assert from "node:assert/strict";
import { test } from "node:test";
import { Window } from "happy-dom";
import type { Map as MapLibreMap } from "maplibre-gl";
import type { EmbedLayer } from "../lib/embedCode.ts";
import { TRAIL_LABEL_LAYER_ID } from "../stressStyle.js";
import type { EmbedData } from "./embedData.ts";
import { drawLook, stressKey } from "./embedLayers.ts";

// The layers' tile addresses start at the page's own.
Object.assign(globalThis, { window: new Window({ url: "https://example.org/embed/x" }) });

type Layer = { id: string; type?: string; source?: string; layout?: Record<string, unknown>; paint?: Record<string, unknown> };
type Shape = { features?: Array<{ properties: Record<string, unknown> }> };

/** What an embed draws, on a map that keeps what it is given. */
function drawn(route: EmbedData["route"], layers: EmbedLayer[]) {
  const stack: Layer[] = [{ id: "roads", type: "line", source: "protomaps" }, { id: "places", type: "symbol", source: "protomaps" }];
  const sources = new Map<string, { data?: Shape; setData(data: Shape): void }>();
  const layer = (id: string) => stack.find((one) => one.id === id);
  const map = {
    getStyle: () => ({ layers: stack }),
    addSource(id: string, { data }: { data?: Shape }) {
      sources.set(id, { data, setData(next) { this.data = next; } });
    },
    getSource: (id: string) => sources.get(id),
    addLayer(one: Layer, before?: string) {
      const at = stack.findIndex(({ id }) => id === before);
      stack.splice(at < 0 ? stack.length : at, 0, { ...one, paint: { ...one.paint } });
    },
    getLayer: layer,
    removeLayer() {},
    removeSource() {},
    moveLayer() {},
    setPaintProperty: (id: string, name: string, value: unknown) => void Object.assign((layer(id)!.paint ??= {}), { [name]: value }),
    setLayoutProperty: (id: string, name: string, value: unknown) => void Object.assign((layer(id)!.layout ??= {}), { [name]: value }),
    getLayoutProperty: (id: string, name: string) => layer(id)?.layout?.[name],
    getPaintProperty: (id: string, name: string) => layer(id)?.paint?.[name],
    setFilter() {},
    hasImage: () => true,
    addImage() {},
    removeImage() {},
    getZoom: () => 12,
    querySourceFeatures: () => [],
    on() {},
    off() {},
    triggerRepaint() {},
  };
  drawLook(map as unknown as MapLibreMap, { line: [[-77.05, 38.9], [-77.04, 38.91], [-77.03, 38.92]], stops: [], picture: "", route }, layers);
  return { stack, layer, sections: sources.get("route-stress")?.data?.features ?? [] };
}

const at = (from_m: number, to_m: number, tier: number) => ({ from_m, to_m, tier });
const RATED = { distance_m: 2800, stress_spans: [at(0, 1400, 1), at(1400, 2800, 4)] } as unknown as EmbedData["route"];

test("a rated route is drawn in its stress colors, not the plain line", () => {
  const { sections, layer } = drawn(RATED, []);
  assert.deepEqual(sections.map(({ properties }) => properties.key), ["1", "4"]);
  assert.equal(layer("route-line")?.paint?.["line-opacity"], 0);
  const plain = drawn({}, []);
  assert.equal(plain.sections.length, 0);
  assert.notEqual(plain.layer("route-line")?.paint?.["line-opacity"], 0);
});

test("only the layers asked for are drawn, under the route", () => {
  assert.equal(drawn(RATED, []).layer(TRAIL_LABEL_LAYER_ID), undefined);
  const { stack, layer } = drawn(RATED, ["stress"]);
  assert.equal(layer(TRAIL_LABEL_LAYER_ID)?.layout?.visibility, "visible");
  const places = (test: (one: Layer) => boolean) => stack.flatMap((one, i) => (test(one) ? [i] : []));
  assert.ok(Math.max(...places(({ source }) => source === "stress")) < Math.min(...places(({ id }) => id === "route-casing")));
});

test("the key says what each color on the map and the route means, calmest first", () => {
  const key = stressKey(new Window().document as unknown as Document);
  assert.deepEqual([...key.querySelectorAll("span")].map((item) => item.textContent), ["Off-road path", "1 calm", "2", "3", "4 busy", "Best avoided"]);
  const colors = [...key.querySelectorAll("i")].map((swatch) => swatch.style.backgroundColor);
  assert.equal(new Set(colors).size, 6);
});
