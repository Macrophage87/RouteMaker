// A ferry pressed on the map (Stephen, 2027-01-01): its card's words, website and Add to route, and the crossing it adds.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { Point, type Map as MapLibreMap } from "maplibre-gl";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { FERRIES_LINE_LAYER } from "./app/FerriesOverlay.ts";
import { closeStopCard, stopCards } from "./app/mapOverlay.ts";
import { Ferries } from "./app/wildernessNear.ts";
import { addCrossing, ferryWords, takesFerry, type Crossing, type Ferry, type FerryActionFor } from "./lib/ferries.ts";
import { settleCoverage, type LonLat } from "./lib/geo.ts";
import { ADD_TO_ROUTE } from "./lib/stopCard.ts";

const CROSS: Crossing = [[-77.0383, 38.8051], [-77.0258, 38.7884], [-77.0174, 38.7863]];
const TAXI: Ferry = {
  properties: { zoom: 11, name: "Alexandria, VA - National Harbor, MD", by: "Potomac Water Taxi", web: "https://citycruises.com/washington-dc/water-taxis", seasonal: true, cross: CROSS },
  geometry: { coordinates: [...CROSS] },
};
const OTHER: Ferry = { properties: { zoom: 7, name: "Alexandria, VA - Georgetown, DC", by: "Potomac Water Taxi" }, geometry: { coordinates: [[-77.0611, 38.9015], [-77.0383, 38.8051]] } };

const realFetch = globalThis.fetch;
settleCoverage();
afterEach(() => {
  closeStopCard();
  globalThis.fetch = realFetch;
});

/** A map where the layers in `under` are under every press, the ferries `off` px from it. */
async function show(under: string[], actionFor: FerryActionFor, riding = false, off = 0, features = [TAXI, OTHER]) {
  globalThis.fetch = (async () => new Response(JSON.stringify({ type: "FeatureCollection", features }))) as typeof fetch;
  const container = document.createElement("div");
  document.body.appendChild(container);
  Object.defineProperties(container, { clientWidth: { value: 400 }, clientHeight: { value: 600 } });
  const layers: Array<{ id: string }> = ["water", "roads_tunnels_other_casing", "roads_bridges_major", "route-line", "roads_labels_minor"].map((id) => ({ id }));
  const handlers = new Set<(event: unknown) => void>();
  const map = {
    getSource: () => undefined,
    addSource: () => undefined,
    getStyle: () => ({ layers }),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    getLayoutProperty: () => "visible",
    getLayersOrder: () => layers.map((l) => l.id),
    addLayer: (layer: { id: string }) => void layers.push(layer),
    on: (type: string, f: unknown) => void (type === "click" && handlers.add(f as never)),
    off: (_: string, f: unknown) => void handlers.delete(f as never),
    once: () => undefined,
    queryRenderedFeatures: ([[left], [right]]: number[][], { layers: asked }: { layers: string[] }) =>
      asked.filter((id) => under.includes(id) && (id !== FERRIES_LINE_LAYER || (right - left) / 2 >= off)).flatMap((id) => (id === FERRIES_LINE_LAYER ? [{ properties: { id: 0 } }, { properties: { id: 1 } }] : [{ properties: {} }])),
    getContainer: () => container,
    getCanvas: () => container,
    getCanvasContainer: () => container,
    _canvasContainer: container,
    project: () => new Point(200, 300),
    _getUIString: () => "Close popup",
    _camera: { transform: { getCoveringTilesDetailsProvider: () => ({ allowWorldCopies: () => false }), width: 400, height: 600 } },
  } as unknown as MapLibreMap;
  await render(<Ferries getMap={() => map} riding={riding} actionFor={actionFor} />);
  await act(async () => void (await new Promise((done) => setTimeout(done, 80))));
  return {
    map,
    press: () => act(async () => [...handlers].forEach((f) => f({ point: new Point(200, 300), lngLat: { lng: -77.03, lat: 38.79 } }))),
    card: () => container.querySelector(".place-card"),
  };
}
const words = (card: Element | null) => [...(card?.querySelectorAll("strong, p, button, a") ?? [])].map((e) => e.textContent);

test("a press on a ferry opens its card: its landings, who runs it, its website and Add to route", async () => {
  const ran: string[] = [];
  const { press, card, map } = await show([FERRIES_LINE_LAYER], (ferry) => (ferry.properties.cross ? { text: ADD_TO_ROUTE, run: () => ran.push(ferry.properties.name!) } : null));
  assert.equal(stopCards(map).hits({ x: 200, y: 300 }), true, "the press is not also the map's");
  await press();
  assert.deepEqual(words(card()), ["Alexandria, VA - National Harbor, MD", "Potomac Water Taxi", "Seasonal.", "Check times, fare and bike rules.", "Also here:", "Alexandria, VA - Georgetown, DC", "Add to route", "Website"]);
  assert.equal(card()!.querySelector("a")!.href, "https://citycruises.com/washington-dc/water-taxis");
  // The other ferry in the same water, and back.
  await act(async () => card()!.querySelector<HTMLButtonElement>(".place-card-also button")!.click());
  assert.deepEqual(words(card()), ["Alexandria, VA - Georgetown, DC", "Potomac Water Taxi", "Bike rule unclear", "Also here:", "Alexandria, VA - National Harbor, MD"]);
  await act(async () => card()!.querySelector<HTMLButtonElement>(".place-card-also button")!.click());
  await act(async () => card()!.querySelector<HTMLButtonElement>(".place-card-actions button")!.click());
  assert.deepEqual(ran, ["Alexandria, VA - National Harbor, MD"]);
  assert.equal(card(), null);
});

test("a press on a bridge over the ferry is not the ferry's", async () => {
  const { press, card, map } = await show([FERRIES_LINE_LAYER, "roads_bridges_major"], () => null);
  await press();
  assert.equal(card(), null);
  assert.equal(stopCards(map).hits({ x: 200, y: 300 }), false);
});

test("a ferry the route rides still opens its card", async () => {
  const on = await show([FERRIES_LINE_LAYER, "route-line"], () => null);
  await on.press();
  assert.equal(words(on.card())[0], TAXI.properties.name);
});

test("a press on the route beside a ferry is the route's", async () => {
  const beside = await show([FERRIES_LINE_LAYER, "route-line"], () => null, false, 8);
  await beside.press();
  assert.equal(beside.card(), null);
});

const more = (by?: string): Ferry => ({ ...TAXI, properties: { ...TAXI.properties, by } });

test("two companies' ferries of one name are told apart", async () => {
  const { press, card } = await show([FERRIES_LINE_LAYER], () => null, false, 0, [TAXI, more("Other Boats")]);
  await press();
  assert.deepEqual([...card()!.querySelectorAll(".place-card-also button")].map((e) => e.textContent), ["Alexandria, VA - National Harbor, MD · Other Boats"]);
});

test("a piece of a ferry with no company is no other ferry", async () => {
  const piece = await show([FERRIES_LINE_LAYER], () => null, false, 0, [TAXI, more()]);
  await piece.press();
  assert.equal(piece.card()!.querySelector(".place-card-also"), null);
});

test("the card says No bikes where so, names the landings its name leaves out, and is short on a ride", () => {
  const ferry: Ferry = { ...TAXI, properties: { zoom: 9, name: "Island Belle", ends: ["Town", "Island"], no_bikes: true, by: "State Parks", web: "https://example.org/" } };
  assert.deepEqual(ferryWords(ferry, false).lines, ["Town – Island", "State Parks", "No bikes"]);
  assert.deepEqual(ferryWords(ferry, true), { title: "Island Belle", lines: ["Town – Island"] });
});

test("the crossing goes where it adds the least, boarding at the nearer landing", () => {
  const plain = (c: Crossing) => [...c];
  const [west, on, east] = CROSS;
  const home: LonLat = [-77.06, 38.81];
  const over: LonLat = [-77.0, 38.78];
  const mid: LonLat = [-77.05, 38.806];
  assert.deepEqual(addCrossing([home, over], CROSS, false, plain), { points: [home, west, on, east, over], index: 1 });
  assert.deepEqual(addCrossing([over, home], CROSS, false, plain), { points: [over, east, on, west, home], index: 1 });
  assert.deepEqual(addCrossing([home, mid, over], CROSS, false, plain).index, 2);
  assert.deepEqual(addCrossing([over], CROSS, false, plain).points, [over, east, on, west]);
  assert.deepEqual(addCrossing([], CROSS, false, plain).points, [west, on, east]);
  // A loop's way home is a place for it.
  assert.deepEqual(addCrossing([home, mid, over], CROSS, true, plain).points.length, 6);
  const wayOut = addCrossing([home, mid, over], CROSS, false, plain).points;
  assert.deepEqual(addCrossing(wayOut, CROSS, true, plain), { points: [...wayOut, east, on, west], index: 6 });
});

test("a second crossing leaves the first one whole", () => {
  const plain = (c: Crossing) => [...c];
  const [west, on, east] = CROSS;
  const points: LonLat[] = [[-77.06, 38.81], west, on, east, [-77.0, 38.78]];
  const added = addCrossing(points, CROSS, false, plain, (i) => i === 2);
  assert.notEqual(added.index, 2);
  assert.notEqual(added.index, 3);
  assert.ok(added.points.join(" ").includes([west, on, east].join(" ")));
});

test("a planned line takes the ferry only where it passes the ferry's own point", () => {
  assert.equal(takesFerry([CROSS[0], [-77.0257, 38.7883], CROSS[2]], CROSS), true);
  assert.equal(takesFerry([[-77.0383, 38.7884], [-77.01, 38.7884]], CROSS), true, "between its points too");
  assert.equal(takesFerry([CROSS[0], [-77.03, 38.7931], CROSS[2]], CROSS), false);
  const short: Crossing = [[-77, 38], [-76.999, 38], [-76.998, 38]];
  assert.equal(takesFerry([[-77.01, 38], short[0]], short), false, "a route to the dock of a short ferry is not on it");
  assert.equal(takesFerry(short, short), true);
});
