// The map's own cards (a water stop, a climb, federal land, an overlay's sign) open clear of the buttons over the map
// (app/mapOverlay.ts openMapCard). Against a stand-in map (the real one needs WebGL), with MapLibre's own popup; the DOM
// here has no layout, so each card is said to open at the map's very top. A closure's card is in MapView.test.tsx.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import * as maplibregl from "maplibre-gl";
import { act } from "react";
import { renderHtml } from "./testSupport/render.ts";
import { openMapCard, setStopCardFrame, tapCard } from "./app/mapOverlay.ts";
import { attachWaterInteraction } from "./waterInteraction.ts";
import { attachFederalInteraction } from "./federalInteraction.ts";
import { attachClimbInteraction } from "./climbInteraction.ts";

const rectOf = (top: number, height: number) => ({ left: 75, right: 315, width: 240, top, bottom: top + height, height }) as DOMRect;

/** A 390 px phone's map, with 64 px of buttons over its top; `tap` presses it where `props` is drawn. */
async function phone(props: Record<string, unknown> = {}) {
  const screen = await renderHtml('<div class="map"></div>');
  const container = screen.container.querySelector<HTMLElement>(".map")!;
  container.getBoundingClientRect = () => ({ ...rectOf(0, 844), left: 0, right: 390, width: 390 }) as DOMRect;
  const pans: [number, number][] = [];
  const drags = new Set<() => void>();
  const clicks: Array<(event: unknown) => void> = [];
  const map = {
    on: (type: string, layer: unknown, run?: (event: unknown) => void) => {
      if (type === "click") clicks.push(run ?? (layer as () => void));
      if (type === "dragstart") drags.add(layer as () => void);
      return map;
    },
    off: () => map,
    once: () => map,
    panBy: (by: [number, number]) => (pans.push(by), map),
    getLayer: () => ({}),
    queryRenderedFeatures: () => [{ properties: props }],
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project: () => new maplibregl.Point(195, 10),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 390, height: 844 } },
  };
  setStopCardFrame({ padding: () => ({ top: 80, left: 30, bottom: 90, right: 30 }), instant: () => true });
  const tap = () => clicks[0]({ point: { x: 195, y: 10 }, lngLat: new maplibregl.LngLat(-77, 38.9), originalEvent: { target: container }, features: [{ properties: props }] });
  return { map: map as unknown as maplibregl.Map, pans, drag: () => drags.forEach((run) => run()), tap, card: () => container.querySelector(".maplibregl-popup") };
}

afterEach(() => setStopCardFrame(null));

test("each kind of map card opened under the top buttons has the map moved until it is under them no longer", async () => {
  const attach: Record<string, (map: maplibregl.Map) => unknown> = {
    water: (map) => attachWaterInteraction(map, { visible: () => true, otherPopupOpen: () => false, point: () => ({ id: "n1", lon: -77, lat: 38.9, water: "fountain" }) as never }),
    federal: (map) => attachFederalInteraction(map, { visible: () => true, otherPopupOpen: () => false }),
    sign: (map) => tapCard(map, "signs", () => ["Mile 3"]),
  };
  for (const [kind, on] of Object.entries(attach)) {
    const p = await phone({ id: "n1", kind: "nps", name: "Rock Creek Park" });
    on(p.map);
    p.tap();
    assert.ok(p.card(), kind);
    // The card's box is 0 px from the top here, and the buttons end at 80 + 24.
    assert.equal(p.pans[0]?.[1], -104, kind);
  }
});

test("a climb's card is brought clear too, from the map or from the road panel", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("{}", { status: 404 }));
  const climb = { id: "c", category: "4", lengthM: 900, gainM: 40, gradePct: 4.4, lon: -77, lat: 38.9, line: [[-77, 38.89], [-77, 38.9]] } as never;
  for (const focus of [false, true]) {
    const p = await phone();
    const climbs = attachClimbInteraction(p.map, { visible: () => true, climb: () => climb, onRide: () => undefined });
    await act(async () => climbs.openCard(climb, focus));
    assert.equal(p.pans[0]?.[1], -104);
    await act(async () => climbs.detach());
  }
});

test("a card that grows, as a park notice is opened in it, is fitted again; not once the rider has moved the map", async (t) => {
  const seen: Array<{ run: () => void; on: boolean }> = [];
  t.mock.method(globalThis, "requestAnimationFrame", (run: () => void) => (run(), 1));
  const kept = globalThis.ResizeObserver;
  t.after(() => void (globalThis.ResizeObserver = kept));
  globalThis.ResizeObserver = class {
    entry = { run: () => undefined as void, on: false };
    constructor(run: () => void) {
      this.entry.run = run;
      seen.push(this.entry);
    }
    observe() {
      this.entry.on = true;
    }
    disconnect() {
      this.entry.on = false;
    }
  } as never;
  const p = await phone();
  const popup = openMapCard(p.map, [-77, 38.9], document.createElement("div"), { className: "closure-popup" });
  let box = rectOf(500, 100);
  popup.getElement().getBoundingClientRect = () => box;
  p.pans.length = 0;
  seen[0].run();
  assert.deepEqual(p.pans, [], "it fits");
  box = rectOf(500, 400);
  seen[0].run();
  // The room ends 30 px over the map's foot.
  assert.deepEqual(p.pans, [[0, 86]]);
  assert.equal(seen[0].on, true);
  p.drag();
  assert.equal(seen[0].on, false);
  popup.remove();
});

test("a short card stays under its place when the map brings it below the top buttons, and one opened again by the app moves nothing", async () => {
  const p = await phone();
  let y = 10;
  p.map.project = () => new maplibregl.Point(195, y);
  const open = (still = false) => openMapCard(p.map, [-77, 38.9], Object.assign(document.createElement("div"), { textContent: "Mile 3" }), { still });
  const popup = open();
  const element = popup.getElement();
  Object.defineProperty(element, "offsetHeight", { value: 60 });
  Object.defineProperty(element, "offsetWidth", { value: 200 });
  assert.ok(p.pans.length > 0);
  // The map moved it down: 60 px fit over the place now, but under the buttons (to 104).
  y = 104;
  popup.setLngLat([-77, 38.9]);
  assert.match(element.className, /anchor-top/);
  y = 300;
  popup.setLngLat([-77, 38.9]);
  assert.match(element.className, /anchor-bottom/);
  popup.remove();
  p.pans.length = 0;
  open(true).remove();
  assert.deepEqual(p.pans, []);
});
