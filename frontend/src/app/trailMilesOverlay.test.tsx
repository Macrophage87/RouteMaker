// The trail miles on the map (TrailMilesOverlay), rendered with a stand-in map: the posts and each line's computed
// whole miles are drawn, and a tap's card says which is which.
import { test } from "node:test";
import assert from "node:assert/strict";
import { Point, type Map as MapLibreMap } from "maplibre-gl";
import { render } from "../testSupport/render.ts";
import { TrailMilesOverlay } from "./trailMilesOverlay.ts";
import { parseTrailMiles } from "../lib/trailMiles.ts";
import type { LonLat } from "../lib/geo.ts";

const north = (m: number): LonLat => [-77.1, 38.9 + m / 111_195];

/** A map that keeps what it is given, and taps a point by its id. */
function standInMap() {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const sources = new Map<string, { data: { features: Array<{ properties: { id: string; label: string } }> } }>();
  const clicks: Array<(event: unknown) => void> = [];
  const map = {
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, source: never) => void sources.set(id, source),
    getLayer: () => undefined,
    addLayer: () => undefined,
    // A layer's tap (the card's own map clicks, with no layer, are left out).
    on: (type: string, layers: unknown, handler?: (event: unknown) => void) => void (type === "click" && handler && layers && clicks.push(handler)),
    off: () => undefined,
    once: () => undefined,
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project: () => new Point(100, 100),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 800, height: 600 } },
  };
  const labels = () => [...sources.values()][0]?.data.features.map((f) => f.properties.label) ?? [];
  const tap = (id: string) => clicks.forEach((handler) => handler({ features: [{ properties: { id } }], lngLat: { lng: -77.1, lat: 38.9 }, point: { x: 0, y: 0 } }));
  return { map: map as unknown as MapLibreMap, labels, tap, container };
}

test("the map shows each post and a computed mark at each other whole mile; a tap says which is which", async () => {
  const data = parseTrailMiles({
    trails: [{ n: "Capital Crescent Trail", s: 0, l: [north(0), north(5000)] }],
    markers: [{ id: "n1", x: north(1609)[0], y: north(1609)[1], t: "Capital Crescent Trail", m: 1 }],
  });
  const stand = standInMap();
  await render(<TrailMilesOverlay getMap={() => stand.map} data={data} />);
  assert.deepEqual(stand.labels(), ["1", "0", "2", "3"]);
  stand.tap("n1");
  assert.match(stand.container.textContent ?? "", /Mile marker 1\.From OpenStreetMap\./);
  stand.tap("c1");
  assert.match(stand.container.textContent ?? "", /Capital Crescent TrailAbout mile 2, measured along the trail\./);
});
