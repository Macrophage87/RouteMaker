// The Campsites layer, rendered with a stand-in map: its file is asked for only once the switch is on, a press on a
// tent opens the site's card with the action the app gives (none in a ride), and a failed load is said and tried again.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { Point, type Map as MapLibreMap } from "maplibre-gl";
import { act } from "react";
import { click, render } from "../testSupport/render.ts";
import { ROUTE_LINE_LAYER } from "../lib/routeTrailLayers.ts";
import { WATER_LAYER } from "../lib/waterRestrooms.ts";
import { ROUTE_HERE, type StopActionFor } from "../lib/stopCard.ts";
import { CampsitesOverlay } from "./CampsitesOverlay.ts";
import { LayersSheet, type LayersSheetProps } from "./Sheets.tsx";

const FILE = { points: [{ id: "w1", x: -77.24, y: 39.03, k: "h", n: "Swains Lock", hb: 1, fee: "n", r: "n", w: "p", t: "y", web: "https://www.nps.gov/choh/x.htm" }] };
const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

/** Answers the file's address with `answers` in turn (null: no signal), and counts the asks. */
function serve(...answers: Array<object | null>) {
  let asked = 0;
  globalThis.fetch = (async () => {
    const body = answers[Math.min(asked, answers.length - 1)];
    asked += 1;
    if (body === null) throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(body));
  }) as typeof fetch;
  return () => asked;
}

function standInMap() {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const sources = new Set<string>();
  const layers: Array<{ id: string; visibility?: unknown }> = [{ id: "base" }, { id: ROUTE_LINE_LAYER }, { id: WATER_LAYER }, { id: "route-names" }];
  const taps = new Set<(event: unknown) => void>();
  const map = {
    getSource: (id: string) => (sources.has(id) ? {} : undefined),
    addSource: (id: string) => void sources.add(id),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    getLayersOrder: () => layers.map((l) => l.id),
    addLayer: (layer: { id: string }, before?: string) => void layers.splice(before ? layers.findIndex((l) => l.id === before) : layers.length, 0, layer),
    setLayoutProperty: (id: string, _: string, value: unknown) => void (layers.find((l) => l.id === id)!.visibility = value),
    hasImage: () => false,
    addImage: () => undefined,
    on: (type: string, layer: unknown, handler?: (event: unknown) => void) => void (type === "click" && layer === "campsites" && handler && taps.add(handler)),
    off: (_: string, __: unknown, handler?: (event: unknown) => void) => void (handler && taps.delete(handler)),
    once: () => undefined,
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project: () => new Point(100, 100),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 800, height: 600 } },
  };
  return {
    map: map as unknown as MapLibreMap,
    container,
    order: () => layers.map((l) => l.id),
    shown: () => layers.find((l) => l.id === "campsites")?.visibility === "visible",
    tap: (id: string) => taps.forEach((handler) => handler({ features: [{ properties: { id } }] })),
  };
}

const overlay = (stand: ReturnType<typeof standInMap>, on: boolean, actionFor: StopActionFor = () => null, onMissing: (missing: boolean) => void = () => undefined) => (
  <CampsitesOverlay getMap={() => stand.map} url="/assets/campsites-test.json" on={on} pixelRatio={1} actionFor={actionFor} onMissing={onMissing} />
);

test("nothing is fetched until the switch is on; then the tents are over the route's line and the water, and off hides them", async () => {
  const asked = serve(FILE);
  const stand = standInMap();
  const screen = await render(overlay(stand, false));
  assert.equal(asked(), 0);
  assert.deepEqual(stand.order(), ["base", ROUTE_LINE_LAYER, WATER_LAYER, "route-names"]);
  await screen.rerender(overlay(stand, true));
  assert.equal(asked(), 1);
  assert.deepEqual(stand.order(), ["base", ROUTE_LINE_LAYER, WATER_LAYER, "campsites", "route-names"]);
  assert.equal(stand.shown(), true);
  await screen.rerender(overlay(stand, false));
  assert.equal(stand.shown(), false);
  await screen.rerender(overlay(stand, true));
  assert.equal(asked(), 1, "kept for the visit");
});

test("a press on a tent opens its card, with Ride here and the agency's page", async () => {
  serve(FILE);
  const stand = standInMap();
  const went: string[] = [];
  await render(overlay(stand, true, (_, name) => ({ text: ROUTE_HERE, run: () => void went.push(name) })));
  stand.tap("w1");
  const card = stand.container.querySelector(".place-card")!;
  assert.deepEqual([...card.querySelectorAll("strong, p")].map((el) => el.textContent), ["Swains Lock", "Hiker-biker. Free. First come.", "Drinking water. Toilets."]);
  assert.equal(card.querySelector("a")!.getAttribute("href"), "https://www.nps.gov/choh/x.htm");
  await click(card.querySelector("button")!);
  assert.deepEqual(went, ["Swains Lock"]);
  assert.equal(stand.container.querySelector(".place-card"), null, "the card closes");
});

test("in a ride the card has the facts and the page, and no action", async () => {
  serve(FILE);
  const stand = standInMap();
  await render(overlay(stand, true, () => null));
  stand.tap("w1");
  const card = stand.container.querySelector(".place-card")!;
  assert.ok(card.querySelector("a"));
  assert.equal(card.querySelector("button"), null);
});

test("turned on with no signal, it says so and loads once the phone is back online", async () => {
  const asked = serve(null, FILE);
  const stand = standInMap();
  const missing: boolean[] = [];
  await render(overlay(stand, true, undefined, (m) => void missing.push(m)));
  assert.deepEqual(missing, [true]);
  assert.equal(stand.shown(), false);
  await act(async () => void window.dispatchEvent(new Event("online")));
  assert.equal(asked(), 2);
  assert.deepEqual(missing, [true, false]);
  assert.equal(stand.shown(), true);
});

test("Layers has one Campsites switch, off, that turns the layer on; its status line says when it is unavailable", async () => {
  const changes: boolean[] = [];
  const off = () => undefined;
  const props = {
    nav: { view: "layers", back: off, backLabel: () => "Back" },
    massMap: false, stress: "available", stressVisible: true, setStressVisible: off, showHighLanes: false, preset: "default",
    federalOn: false, setFederalOn: off, federalStatus: "idle", federalData: null, points: [],
    waterPrefs: { on: false, basic: true, untreated: true }, changeWaterPrefs: off, waterStatus: "ready",
    zoom: 12, facilitiesShown: new Set(), scenicDrawn: false,
    climbsOn: false, changeClimbsOn: off, climbsFrom: "4", changeClimbsFrom: off, climbsStatus: "idle", climbsAlong: null,
    rail: { metro: true, marc: true }, setRail: off, showMtbTrails: false, showTopoLines: false, topoReady: false,
    placesOn: false, changePlacesOn: off, placesStatus: "",
    campsites: { on: false, onChange: (on: boolean) => void changes.push(on), status: "" },
    bikeshare: { operators: [], choices: {}, onChange: off, status: "" }, scenic: null, permits: null,
  } as unknown as LayersSheetProps;
  const screen = await render(<LayersSheet {...props} />);
  const row = screen.all("checkbox", "Campsites");
  assert.equal(row.length, 1);
  assert.equal(row[0].getAttribute("aria-checked"), "false");
  await click(row[0]);
  assert.deepEqual(changes, [true]);
  await screen.rerender(<LayersSheet {...props} campsites={{ ...props.campsites, on: true, status: "Campsites are unavailable for now." }} />);
  assert.equal(screen.get("checkbox", "Campsites").getAttribute("aria-checked"), "true");
  assert.match(screen.text(), /Campsites are unavailable for now\./);
});
